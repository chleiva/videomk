#!/usr/bin/env python3
"""R341 throwaway prototype: a 'dynamic photo montage' (8 s, 120 BPM, 6 invented images) with the top EASY effects, CPU only (Pillow + numpy + ffmpeg), USD 0.

Effects on a beat grid (beat = 0.5 s): beat-synced hard cuts with a short flash, punch-in zoom settle (ease-out expo), a speed ramp of the camera move (slow crawl, fast push on a beat,
hold), a whip pan with directional motion blur, a zoom-through transition, a 2-frame RGB-split glitch on one cut, kinetic one-word captions with a spring pop and a yellow emphasis word,
film grain + vignette + a light grade, and a final floating sticker-border photo stack (white border, drop shadow, spring pop-in, bob). Also renders the CURRENT engine style
(engine/scenes/elements/_photo_frame.draw_frame, a calm 5 % zoom over each photo, 0.4 s crossfades) of the same images for comparison.

Neutral invented content only (scenes drawn here). Not used by the product. Usage:
  python backend/scripts/r341_dynamic_proto.py OUT_DIR [--fps 30] [--only 916|169|base916|base169]
"""
import argparse
import math
import os
import resource
import subprocess
import sys
import time
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = os.path.abspath(os.path.join(HERE, "..", "lambdas"))
FONT = os.path.join(LAMBDAS, "engine", "assets", "fonts", "Inter-Bold.ttf")
BPM = 120.0
BEAT = 60.0 / BPM
DUR = 8.0


# ---------------------------------------------------------------- curves
def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out_expo(p):
    p = clamp01(p)
    return 1.0 if p >= 1 else 1 - 2 ** (-10 * p)


def ease_in_out_cubic(p):
    p = clamp01(p)
    return 4 * p ** 3 if p < 0.5 else 1 - ((-2 * p + 2) ** 3) / 2


def ease_in_cubic(p):
    return clamp01(p) ** 3


def spring(t, zeta=0.5, freq=2.6):
    """Damped spring step response, 0 -> 1 with overshoot (zeta 0.5 about 16 %)."""
    if t <= 0:
        return 0.0
    wd = 2 * math.pi * freq * math.sqrt(1 - zeta * zeta)
    return 1.0 - math.exp(-zeta * 2 * math.pi * freq * t) * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta * zeta) * math.sin(wd * t))


# ---------------------------------------------------------------- six invented images (no people, no real places)
def scene_image(k, w=1600, h=1200):
    rng = np.random.default_rng(100 + k)
    pals = [((255, 170, 80), (70, 40, 120)), ((60, 190, 230), (20, 60, 140)), ((250, 120, 150), (90, 40, 110)),
            ((120, 220, 150), (20, 90, 80)), ((250, 220, 90), (200, 70, 60)), ((170, 140, 255), (20, 30, 90))]
    top, bot = pals[k % 6]
    yy = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top)[None, None, :] * (1 - yy) + np.array(bot)[None, None, :] * yy) * np.ones((1, w, 1))
    im = Image.fromarray(arr.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im, "RGBA")
    kind = k % 6
    if kind in (0, 4):       # sun and hills
        d.ellipse([w * 0.62, h * 0.12, w * 0.62 + 330, h * 0.12 + 330], fill=(255, 245, 200, 255))
        for i, c in enumerate([(40, 30, 90, 255), (25, 20, 70, 255)]):
            pts = [(0, h)] + [(x, h * (0.62 + 0.1 * i) + 70 * math.sin(x / 190.0 + i * 2 + k)) for x in range(0, w + 40, 40)] + [(w, h)]
            d.polygon(pts, fill=c)
    elif kind in (1, 3):     # city blocks
        for i in range(14):
            bw = int(rng.integers(90, 180)); bh = int(rng.integers(260, 820)); x = i * 115 - 30
            d.rectangle([x, h - bh, x + bw, h], fill=(15, 20, 50, 235))
            for wy in range(h - bh + 24, h - 20, 44):
                for wx in range(x + 14, x + bw - 14, 30):
                    if rng.random() > 0.45:
                        d.rectangle([wx, wy, wx + 14, wy + 22], fill=(255, 225, 140, 255))
    elif kind == 2:          # waves and a sail
        for i in range(6):
            pts = [(x, h * (0.55 + 0.07 * i) + 28 * math.sin(x / 90.0 + i)) for x in range(0, w + 20, 20)] + [(w, h), (0, h)]
            d.polygon(pts, fill=(255, 255, 255, 40 + 18 * i))
        d.polygon([(w * 0.5, h * 0.18), (w * 0.5, h * 0.62), (w * 0.72, h * 0.62)], fill=(255, 255, 255, 240))
        d.polygon([(w * 0.47, h * 0.22), (w * 0.47, h * 0.62), (w * 0.34, h * 0.62)], fill=(255, 235, 235, 240))
    else:                    # abstract shapes
        for i in range(16):
            x, y, r = rng.integers(0, w), rng.integers(0, h), int(rng.integers(60, 220))
            d.ellipse([x - r, y - r, x + r, y + r], fill=(int(rng.integers(120, 255)), int(rng.integers(80, 255)), int(rng.integers(80, 255)), 150))
    f = ImageFont.truetype(FONT, 90)
    d.text((60, 50), "IMG %d" % (k + 1), font=f, fill=(255, 255, 255, 200))   # marks the image so cuts are visible in stills
    return im


# ---------------------------------------------------------------- the render kit (the recipe a 'dynamic' mode would own)
class Kit:
    def __init__(self, W, H, seed=7):
        self.W, self.H = W, H
        self.imgs = [scene_image(k) for k in range(6)]
        self.cover = []                                  # each image enlarged to cover the frame with 1.5x headroom for zoom and pan
        self.ratio = []                                  # source pixels per output pixel at camera scale 1.0 (in cover pixels)
        for im in self.imgs:
            s = max(W / im.width, H / im.height) * 1.5
            self.cover.append(im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.BICUBIC))
            self.ratio.append(1.5)
        rng = np.random.default_rng(seed)
        self.grain = [rng.normal(0, 6.0, (H, W, 1)).astype(np.float32) for _ in range(3)]   # 3 cycled grain tiles
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        self.vig = (1.0 - 0.28 * np.clip(r - 0.55, 0, 1) ** 1.6)[:, :, None].astype(np.float32)
        lut = np.arange(256, dtype=np.float32) / 255.0
        lut = np.clip(0.5 + (lut - 0.5) * 1.10, 0, 1)    # light contrast
        self.lut = (lut * 255).astype(np.uint8)
        self.font_cache = {}
        self.sticker_cache = {}

    # -- one shot as a camera on a cover image: scale, rotation (degrees), pan in fractions of the frame
    def camera(self, k, scale, rot=0.0, px=0.0, py=0.0):
        c = self.cover[k]
        W, H = self.W, self.H
        base = float(W)                                           # the frame-sized window at scale 1.0 is W x H cover pixels (the cover is 1.5x the frame at least)
        vw = base / scale
        vh = vw * H / W
        cx = c.width / 2 + px * base
        cy = c.height / 2 + py * base
        th = math.radians(rot)
        a, b = math.cos(th) * vw / W, -math.sin(th) * vw / W
        cc, dd = math.sin(th) * vh / H, math.cos(th) * vh / H
        # affine maps output (x, y) to source: sx = a*(x-W/2) + cc*(y-H/2) + cx ; sy = b*(x-W/2) + dd*(y-H/2) + cy
        coeffs = (a, cc, cx - a * W / 2 - cc * H / 2, b, dd, cy - b * W / 2 - dd * H / 2)
        return c.transform((W, H), Image.AFFINE, coeffs, Image.BILINEAR)

    def blur_avg(self, frames, weights=None):
        acc = np.zeros((self.H, self.W, 3), np.float32)
        n = len(frames)
        for i, f in enumerate(frames):
            acc += np.asarray(f, np.float32) * (1.0 / n if weights is None else weights[i])
        return Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8))

    def font(self, px):
        if px not in self.font_cache:
            self.font_cache[px] = ImageFont.truetype(FONT, px)
        return self.font_cache[px]

    def word(self, text, t, emph, size):
        """Kinetic one-word caption layer with a spring pop (RGBA), t = seconds since the word appeared."""
        f = self.font(size)
        d0 = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
        bb = d0.textbbox((0, 0), text, font=f, stroke_width=int(size * 0.12))
        pad = int(size * 0.3)
        lay = Image.new("RGBA", (bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        col = (255, 214, 10, 255) if emph else (255, 255, 255, 255)
        d.text((pad - bb[0], pad - bb[1]), text, font=f, fill=col, stroke_width=int(size * 0.12), stroke_fill=(10, 10, 20, 255))
        s = spring(t, 0.45, 3.0) * (1.0 if not emph else 1.12)
        s = max(0.02, s)
        rot = (-4.0 if emph else 0.0) * (1 - clamp01(t / 0.25))
        lay = lay.resize((max(1, int(lay.width * s)), max(1, int(lay.height * s))), Image.BICUBIC)
        if rot:
            lay = lay.rotate(rot, Image.BICUBIC, expand=True)
        return lay

    def sticker(self, k, w):
        key = (k, w)
        if key not in self.sticker_cache:
            im = self.imgs[k]
            h = int(w * 0.8)
            ph = im.resize((w, h), Image.BICUBIC)
            bd = max(8, w // 24)
            card = Image.new("RGBA", (w + 2 * bd, h + 2 * bd), (0, 0, 0, 0))
            ImageDraw.Draw(card).rounded_rectangle([0, 0, card.width - 1, card.height - 1], radius=bd, fill=(255, 255, 255, 255))
            card.paste(ph, (bd, bd))
            self.sticker_cache[key] = card
        return self.sticker_cache[key]

    def finish(self, img, lt, flash=0.0):
        a = np.asarray(img, np.float32)
        a = a * self.vig + self.grain[int(lt * 30) % 3]
        if flash > 0:
            a = a + (255.0 - a) * flash
        out = np.clip(a, 0, 255).astype(np.uint8)
        return Image.fromarray(self.lut[out])


# ---------------------------------------------------------------- the timeline (beats at 120 BPM)
SHOTS = [  # (image, start beat, end beat)
    (0, 0, 2), (1, 2, 3), (2, 3, 5), (3, 5, 8), (4, 8, 10), (5, 10, 12)]
FINAL_BEAT = 12
WORDS = [(0.0, "SUMMER", True), (0.5, "RECAP", False), (1.5, "NON-STOP", False), (2.5, "SUN", False), (3.0, "SAND", False), (3.5, "SOUND", False),
         (4.0, "ZERO", False), (4.5, "PLANS", True), (5.0, "ALL", False), (5.5, "DAY", False), (6.0, "BEST", False), (6.5, "SUMMER", True), (7.0, "EVER", True)]


def shot_at(lt):
    for i, (k, b0, b1) in enumerate(SHOTS):
        if b0 * BEAT <= lt < b1 * BEAT:
            return i, k, b0 * BEAT, b1 * BEAT
    return None


def shot_view(kit, i, k, t0, t1, lt):
    """Camera for shot i at time lt: punch-in settle on the beat, plus the shot's own move."""
    t = lt - t0
    dur = t1 - t0
    punch = 0.16 * (1 - ease_out_expo(t / 0.40))              # lands on the beat 16 % too close and settles in 0.4 s
    if i == 3:                                                  # the speed ramp: slow crawl, a fast push on beat 7, hold
        p = t / dur
        # speed ramp as a time remap: u(p) is slow (0.25x) until 55 %, then 3x, then eases to a stop
        u = 0.2 * (p / 0.55) if p < 0.55 else 0.2 + 0.8 * ease_in_out_cubic((p - 0.55) / 0.45)
        sc = 1.05 + 0.40 * u
        return kit.camera(k, sc + punch * 0.5, rot=-2.0 * u, px=0.05 * u, py=0.0)
    drift = 0.06 * (t / dur)
    sign = 1 if i % 2 == 0 else -1
    rot = (2.5 if i == 1 else 0.0) * ease_out_expo(t / 0.5)
    return kit.camera(k, 1.06 + drift + punch, rot=rot * sign, px=sign * (0.05 * (t / dur) - 0.02), py=-0.02 * (t / dur))


def final_scene(kit, lt):
    """Floating sticker-border photos over a blurred, darkened copy of an image; spring pop on beats 12, 13, 14."""
    t = lt - FINAL_BEAT * BEAT
    W, H = kit.W, kit.H
    bgi = kit.camera(3, 1.0 + 0.08 * (t / 2.0), rot=0)
    bgi = bgi.filter(ImageFilter.GaussianBlur(14))
    bgi = Image.eval(bgi, lambda v: int(v * 0.5))
    land = W > H
    sw = int(min(W, H) * (0.46 if land else 0.62))
    spots = ([(0.28, 0.5, -7), (0.50, 0.42, 4), (0.72, 0.56, -3)] if land else [(0.42, 0.26, -7), (0.58, 0.45, 5), (0.44, 0.63, -4)])
    ks = (0, 2, 5)
    for n in range(3):
        tt = t - n * BEAT
        if tt <= 0:
            continue
        card = kit.sticker(ks[n], sw)
        s = max(0.02, spring(tt, 0.5, 2.6))
        bob = math.sin(2 * math.pi * (lt / 2.4 + n * 0.3)) * H * 0.008
        ang = spots[n][2] * (0.4 + 0.6 * s) + math.sin(2 * math.pi * (lt / 3.0 + n * 0.2)) * 1.2
        c2 = card.resize((max(1, int(card.width * s)), max(1, int(card.height * s))), Image.BICUBIC).rotate(ang, Image.BICUBIC, expand=True)
        sh = Image.new("RGBA", (c2.width + 80, c2.height + 80), (0, 0, 0, 0))
        sh.paste((0, 0, 0, 120), (40, 52, 40 + c2.width, 52 + c2.height), c2.getchannel("A"))
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        cx, cy = int(W * spots[n][0]), int(H * spots[n][1] + bob)
        bgi.paste(sh, (cx - sh.width // 2, cy - sh.height // 2), sh)
        bgi.paste(c2, (cx - c2.width // 2, cy - c2.height // 2), c2)
    return bgi


def frame_at(kit, lt):
    W, H = kit.W, kit.H
    # which cut did we just pass (flash), and transitions
    cuts = [b * BEAT for (_, b, _) in SHOTS[1:]] + [FINAL_BEAT * BEAT]
    since = min([lt - c for c in cuts if lt >= c] or [9.0])
    flash = 0.55 * (1 - clamp01(since / 0.16)) ** 2 if since < 0.16 else 0.0
    whip_t0, zoom_t0 = 8 * BEAT, 10 * BEAT
    img = None
    # whip pan from shot 3 to shot 4 (beat 8), 0.20 s: the outgoing slides left, the incoming arrives from the right, both with horizontal motion blur
    if whip_t0 - 0.10 <= lt < whip_t0 + 0.10:
        p = (lt - (whip_t0 - 0.10)) / 0.20
        off = ease_in_out_cubic(p)
        subs = []
        for j in range(11):
            q = clamp01(p + (j - 5) * 0.03)
            o = ease_in_out_cubic(q)
            a = shot_view(kit, 3, 3, 5 * BEAT, 8 * BEAT, min(lt, 8 * BEAT - 1e-3))
            b = shot_view(kit, 4, 4, 8 * BEAT, 10 * BEAT, max(lt, 8 * BEAT))
            comp = Image.new("RGB", (W, H))
            dx = int(o * W) if W > H else int(o * W)
            comp.paste(a, (-dx, 0))
            comp.paste(b, (W - dx, 0))
            subs.append(comp)
        img = kit.blur_avg(subs)
        flash = 0.0
    # zoom-through from shot 4 into shot 5 around beat 10: outgoing pushes in 2.4x with radial-ish blur, incoming starts 0.75 and settles
    elif zoom_t0 - 0.12 <= lt < zoom_t0 + 0.12:
        p = (lt - (zoom_t0 - 0.12)) / 0.24
        subs = []
        for j in range(5):
            q = clamp01(p + (j - 2) * 0.05)
            if q < 0.5:
                sc = 1.06 + 1.6 * ease_in_cubic(q / 0.5)
                subs.append(kit.camera(4, sc, rot=3 * q))
            else:
                sc = 1.9 - 0.84 * ease_out_expo((q - 0.5) / 0.5)
                subs.append(kit.camera(5, sc, rot=-3 * (1 - q)))
        img = kit.blur_avg(subs)
        flash = 0.35 * (1 - abs(p - 0.5) * 2) ** 2
    elif lt >= FINAL_BEAT * BEAT:
        img = final_scene(kit, lt)
    else:
        s = shot_at(lt)
        i, k, t0, t1 = s
        img = shot_view(kit, i, k, t0, t1, lt)
        # one 2-frame RGB-split glitch right after the cut into shot 2 (beat 3)
        if 3 * BEAT <= lt < 3 * BEAT + 2 / 30.0:
            a = np.asarray(img).copy()
            sh = int(W * 0.018)
            a[:, :, 0] = np.roll(a[:, :, 0], sh, axis=1)
            a[:, :, 2] = np.roll(a[:, :, 2], -sh, axis=1)
            img = Image.fromarray(a)
    img = kit.finish(img, lt, flash)
    # kinetic caption: one word at a time in the lower third, above the platform UI zone
    cur = None
    for n, (tw, w, em) in enumerate(WORDS):
        nxt = WORDS[n + 1][0] if n + 1 < len(WORDS) else DUR
        if tw <= lt < min(nxt, tw + 0.5) + 1e-9:
            cur = (tw, w, em)
    if cur:
        lay = kit.word(cur[1], lt - cur[0], cur[2], int(min(W, H) * (0.115 if W < H else 0.13)))
        cy = int(H * (0.72 if W < H else 0.80))
        img.paste(lay, (W // 2 - lay.width // 2, cy - lay.height // 2), lay)
    return img


# ---------------------------------------------------------------- the current engine style (baseline)
def baseline_frames(aspect, W, H, fps):
    sys.path.insert(0, LAMBDAS)
    from engine.canvas import Canvas
    from engine.frame import Frame
    from engine.scenes.base import SceneCtx
    from engine.scenes.elements._photo_frame import draw_frame
    from engine.theme import get_theme
    fr = Frame.parse(aspect, "720p")
    th = get_theme("midnight")
    imgs = [scene_image(k) for k in range(6)]
    ctx = SceneCtx(resolve_image=lambda key: imgs[int(key)], captions=True, frame=fr)
    styles = ["polaroid", "matte", "tilted", "polaroid", "matte", "pinned"]
    per = DUR / 6.0
    xfade = 0.4

    def draw(k, lt):
        cv = Canvas(fr.W, fr.H, ss=2)
        cv.background(th, 0.0, ambience=False)
        draw_frame(cv, {"asset": str(k), "style": styles[k], "ratio": 4 / 3, "title": ""}, max(0.0, lt), per, th, ctx)
        return cv.to_rgb(size=(W, H))
    return draw, per, xfade


def run_base(path, aspect, W, H, fps):
    draw, per, xfade = baseline_frames(aspect, W, H, fps)
    n = int(DUR * fps)
    enc = start_ffmpeg(path, W, H, fps, audio=False)
    times, t00 = [], time.time()
    for f in range(n):
        lt = f / fps
        t0 = time.time()
        k = min(5, int(lt / per))
        loc = lt - k * per
        im = draw(k, loc)
        if k < 5 and loc > per - xfade:
            im2 = draw(k + 1, 0.0)
            im = Image.blend(im, im2, (loc - (per - xfade)) / xfade)
        enc.stdin.write(im.tobytes())
        times.append(time.time() - t0)
    enc.stdin.close(); enc.wait()
    return times


# ---------------------------------------------------------------- audio (a plain 120 BPM click track so the sync can be heard; not product music)
def write_audio(path):
    sr = 44100
    n = int(DUR * sr)
    a = np.zeros(n, np.float32)
    t = np.arange(int(0.18 * sr)) / sr
    kick = np.sin(2 * math.pi * (45 * t + 60 * (1 - np.exp(-t * 30)) / 30.0 * 30)) * np.exp(-t * 18)
    hat = np.random.default_rng(1).normal(0, 1, int(0.05 * sr)).astype(np.float32) * np.exp(-np.arange(int(0.05 * sr)) / sr * 90)
    for b in range(int(DUR / BEAT)):
        i = int(b * BEAT * sr)
        a[i:i + len(kick)] += 0.7 * kick[:max(0, min(len(kick), n - i))]
        j = int((b + 0.5) * BEAT * sr)
        if j + len(hat) < n:
            a[j:j + len(hat)] += 0.12 * hat
    for tw in (4 * BEAT * 2, 10 * BEAT, 12 * BEAT):                      # whoosh at the whip, zoom-through and final stack
        i = int((tw - 0.15) * sr)
        m = int(0.3 * sr)
        env = np.sin(np.linspace(0, math.pi, m)) ** 2
        a[i:i + m] += 0.2 * env * np.random.default_rng(int(tw * 10)).normal(0, 1, m).astype(np.float32) * 0.5
    a = np.clip(a * 0.8, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def start_ffmpeg(path, W, H, fps, audio=True, wav=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-"]
    if audio and wav:
        cmd += ["-i", wav, "-c:a", "aac", "-b:a", "96k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def run_dyn(path, W, H, fps, wav):
    kit = Kit(W, H)
    n = int(DUR * fps)
    enc = start_ffmpeg(path, W, H, fps, audio=True, wav=wav)
    times = []
    stills = {}
    for f in range(n):
        lt = f / fps
        t0 = time.time()
        im = frame_at(kit, lt)
        enc.stdin.write(im.tobytes())
        times.append(time.time() - t0)
        if f % 6 == 0:
            stills[f] = im.copy()
    enc.stdin.close(); enc.wait()
    return times, stills


def summary(tag, times, fps):
    a = np.array(times) * 1000
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6   # bytes on macOS -> MB
    print("%s: %d frames, mean %.1f ms, p95 %.1f ms, max %.1f ms -> %.2f s CPU per video second; peak RSS so far %.0f MB" % (tag, len(a), a.mean(), np.percentile(a, 95), a.max(), a.mean() * fps / 1000.0, rss))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--only", default="")
    o = ap.parse_args()
    os.makedirs(o.out, exist_ok=True)
    wav = os.path.join(o.out, "click120.wav")
    write_audio(wav)
    shapes = {"916": ("9:16", 720, 1280), "169": ("16:9", 1280, 720)}
    for key, (asp, W, H) in shapes.items():
        if o.only and o.only not in (key, "all"):
            continue
        times, stills = run_dyn(os.path.join(o.out, "dyn_%s.mp4" % key), W, H, o.fps, wav)
        summary("dynamic %s" % asp, times, o.fps)
        import pickle
        os.makedirs(os.path.join(o.out, "stills_%s" % key), exist_ok=True)
        for f, im in stills.items():
            im.save(os.path.join(o.out, "stills_%s" % key, "f%03d.jpg" % f), quality=88)
    for key, (asp, W, H) in shapes.items():
        if o.only and o.only not in ("base" + key, "all"):
            continue
        times = run_base(os.path.join(o.out, "base_%s.mp4" % key), asp, W, H, o.fps)
        summary("baseline %s" % asp, times, o.fps)


if __name__ == "__main__":
    main()
