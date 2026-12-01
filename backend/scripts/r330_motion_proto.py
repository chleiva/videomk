#!/usr/bin/env python3
"""R330 throwaway prototype: the "Slice 0" living-object recipe on ONE invented cut-out, CPU only (Pillow + numpy + ffmpeg), USD 0.

Renders a 3 s 9:16 clip (720x1280, 30 fps) with: spring pop-in with overshoot, slow micro-rotation as a perspective warp (yaw/pitch/roll),
breathing scale, a soft contact shadow that follows the tilt, a specular sheen sweep clipped to the object, bubble pops (spring), a sticker caption pill
(white, black outline, heavy type), sparkles, a gradient background with a checker texture, light rays, bokeh depth and film grain, segmented story bars.
Also renders a plain Ken Burns of the same image for comparison and prints time per frame and peak memory.

Neutral invented content only (a glossy orb with a star drawn here). Not used by the product. Usage:
  python backend/scripts/r330_motion_proto.py OUT_DIR [--fps 30] [--seconds 3] [--no-video]
"""
import argparse
import math
import os
import resource
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "..", "lambdas", "engine", "assets", "fonts", "Inter-Bold.ttf")
W, H = 720, 1280


# ---------------------------------------------------------------- motion curves
def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def spring(t, zeta=0.45, freq=2.2):
    """Unit step response of a damped spring, t in seconds since the start: 0 -> 1 with overshoot (zeta 0.45 gives about 20 %, 0.6 about 10 %)."""
    if t <= 0:
        return 0.0
    wd = 2 * math.pi * freq * math.sqrt(1 - zeta * zeta)
    return 1.0 - math.exp(-zeta * 2 * math.pi * freq * t) * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta * zeta) * math.sin(wd * t))


def ease_out_cubic(p):
    p = clamp01(p)
    return 1 - (1 - p) ** 3


# ---------------------------------------------------------------- the invented object (a glossy orb with an embossed star)
def make_object(size=560):
    ss = 2
    n = size * ss
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    c = n / 2
    r = n * 0.46
    dx, dy = (xx - c) / r, (yy - c) / r
    d2 = dx * dx + dy * dy
    inside = d2 <= 1.0
    nz = np.sqrt(np.clip(1 - d2, 0, 1))
    lx, ly, lz = -0.45, -0.6, 0.66
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    diff = np.clip((dx * lx + dy * ly + nz * lz) / ln, 0, 1)
    base = np.array([30, 120, 255], np.float32)
    deep = np.array([8, 30, 120], np.float32)
    col = deep[None, None, :] + (base - deep)[None, None, :] * (0.25 + 0.9 * diff)[:, :, None]
    rim = (1 - nz) ** 3
    col += (np.array([120, 220, 255], np.float32) * rim[:, :, None]) * 0.55          # rim light
    spec = np.clip((dx * lx + dy * ly + nz * lz) / ln, 0, 1) ** 40                  # tight specular
    col += 255 * spec[:, :, None] * 0.9
    rgb = np.clip(col, 0, 255).astype(np.uint8)
    a = (inside * 255).astype(np.uint8)
    im = Image.fromarray(np.dstack([rgb, a]), "RGBA")
    # embossed gold star
    st = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(st)
    pts = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        rad = r * (0.5 if k % 2 == 0 else 0.22)
        pts.append((c + rad * math.cos(ang), c + rad * math.sin(ang) + r * 0.04))
    d.polygon([(x + 5 * ss, y + 7 * ss) for x, y in pts], fill=(0, 0, 40, 110))
    d.polygon(pts, fill=(255, 205, 60, 255), outline=(255, 245, 190, 255))
    st = st.filter(ImageFilter.GaussianBlur(1.2 * ss))
    hl = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(hl).ellipse([c - r * 0.62, c - r * 0.86, c + r * 0.05, c - r * 0.45], fill=(255, 255, 255, 120))   # window highlight
    hl = hl.filter(ImageFilter.GaussianBlur(10 * ss))
    im = Image.alpha_composite(im, st)
    mask = im.getchannel("A")
    over = Image.alpha_composite(im, hl)
    over.putalpha(mask)
    return over.resize((size, size), Image.LANCZOS)


def make_bubble(d=170):
    ss = 3
    n = d * ss
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    c = n / 2
    dx, dy = (xx - c) / (n * 0.48), (yy - c) / (n * 0.48)
    d2 = dx * dx + dy * dy
    nz = np.sqrt(np.clip(1 - d2, 0, 1))
    col = np.stack([255 * (0.55 + 0.45 * nz), 150 * (0.4 + 0.6 * nz) + 40, 190 * (0.5 + 0.5 * nz) + 30], -1)
    col += 255 * (np.clip((-dx * 0.5 - dy * 0.6 + nz * 0.6), 0, 1) ** 30)[:, :, None] * 0.8
    alpha = (d2 <= 1) * 235
    alpha = alpha + (d2 > 0.9) * (d2 <= 1) * 20
    im = Image.fromarray(np.dstack([np.clip(col, 0, 255), alpha]).astype(np.uint8), "RGBA")
    return im.resize((d, d), Image.LANCZOS)


def make_star(s=40):
    im = Image.new("RGBA", (s * 4, s * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = s * 2
    d.polygon([(c, 0), (c + s * 0.18, c - s * 0.18), (s * 4, c), (c + s * 0.18, c + s * 0.18), (c, s * 4), (c - s * 0.18, c + s * 0.18), (0, c), (c - s * 0.18, c - s * 0.18)], fill=(255, 255, 255, 255))
    return im.filter(ImageFilter.GaussianBlur(0.8)).resize((s * 2, s * 2), Image.LANCZOS)


def make_pill(text="Your best year"):
    f = ImageFont.truetype(FONT, 58)
    bb = f.getbbox(text)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + 90, th + 62
    ss = 2
    im = Image.new("RGBA", (pw * ss + 40, ph * ss + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box = [20, 20, 20 + pw * ss, 20 + ph * ss]
    d.rounded_rectangle([box[0] + 8 * ss, box[1] + 10 * ss, box[2] + 8 * ss, box[3] + 10 * ss], ph * ss // 2, fill=(0, 0, 0, 255))      # hard offset shadow, sticker style
    d.rounded_rectangle(box, ph * ss // 2, fill=(255, 255, 255, 255), outline=(10, 10, 10, 255), width=6 * ss)
    f2 = ImageFont.truetype(FONT, 58 * ss)
    d.text((box[0] + (pw * ss) / 2, box[1] + (ph * ss) / 2), text, font=f2, fill=(10, 10, 10, 255), anchor="mm")
    return im.resize((im.width // ss, im.height // ss), Image.LANCZOS)


# ---------------------------------------------------------------- background (built once)
def make_background():
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top, mid, bot = np.array([255, 120, 150], np.float32), np.array([160, 80, 230], np.float32), np.array([40, 60, 200], np.float32)
    t1 = (y / 0.5)[:, :, None]
    t2 = ((y - 0.5) / 0.5)[:, :, None]
    col = np.where(y[:, :, None] < 0.5, top + (mid - top) * t1, mid + (bot - mid) * t2)
    col = np.broadcast_to(col, (H, W, 3)).copy()
    yy, xx = np.mgrid[0:H, 0:W]
    cell = 90
    chk = ((xx // cell + yy // cell) % 2).astype(np.float32)
    col *= (1 - 0.07 * chk[:, :, None])                                              # checker texture, 7 % darker squares
    r = np.hypot(xx - W / 2, yy - H * 0.45) / (H * 0.7)
    col *= (1 - 0.35 * np.clip(r, 0, 1) ** 2)[:, :, None]                            # vignette
    return col.astype(np.float32)


def make_rays():
    a = np.zeros((H, W), np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    ang = np.arctan2(yy - H * 0.42, xx - W / 2)
    a = (np.sin(ang * 9) * 0.5 + 0.5) ** 3
    a *= np.clip(1 - np.hypot(xx - W / 2, yy - H * 0.42) / (H * 0.8), 0, 1)
    return a.astype(np.float32)


def make_bokeh():
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rng = np.random.default_rng(3)
    for _ in range(9):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(30, 80)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, int(rng.uniform(25, 55))))
    return im.filter(ImageFilter.GaussianBlur(14))


# ---------------------------------------------------------------- perspective warp
def persp_coeffs(src_quad, dst_quad):
    """PIL PERSPECTIVE coefficients mapping output (dst) pixels back to src pixels."""
    A, B = [], []
    for (x, y), (u, v) in zip(dst_quad, src_quad):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        B.append(v)
    return np.linalg.solve(np.array(A, np.float64), np.array(B, np.float64)).tolist()


def tilt_quad(w, h, cx, cy, scale, yaw, pitch, roll, f=1800.0):
    """Corners of a w x h card centred at (cx, cy) after yaw/pitch/roll (radians) seen through a pinhole camera of focal length f px."""
    pts = []
    cyw, syw, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y, z = sx * w / 2 * scale, sy * h / 2 * scale, 0.0
        x, y = x * cr - y * sr, x * sr + y * cr
        x, z = x * cyw + z * syw, -x * syw + z * cyw
        y, z = y * cp - z * sp, y * sp + z * cp
        k = f / (f + z)
        pts.append((cx + x * k, cy + y * k))
    return pts


def warp_sprite(sp, canvas_size, cx, cy, scale, yaw, pitch, roll):
    """Warp an RGBA sprite onto a transparent canvas-sized layer (only the bounding box is computed)."""
    w, h = sp.size
    if scale < 0.02:
        return None, (0, 0)
    quad = tilt_quad(w, h, cx, cy, scale, yaw, pitch, roll)
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    x0, y0, x1, y1 = int(max(0, min(xs) - 2)), int(max(0, min(ys) - 2)), int(min(canvas_size[0], max(xs) + 3)), int(min(canvas_size[1], max(ys) + 3))
    if x1 <= x0 or y1 <= y0:
        return None, (0, 0)
    dst = [(x - x0, y - y0) for x, y in quad]
    coeffs = persp_coeffs([(0, 0), (w, 0), (w, h), (0, h)], dst)
    out = sp.transform((x1 - x0, y1 - y0), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    return out, (x0, y0)


# ---------------------------------------------------------------- the scene
class Scene:
    def __init__(self):
        self.obj = make_object()
        self.bubble = make_bubble()
        self.star = make_star()
        self.pill = make_pill()
        self.bg = make_background()
        self.rays = make_rays()
        self.bokeh = make_bokeh()
        rng = np.random.default_rng(7)
        self.grain = [rng.normal(0, 5.0, (H, W, 1)).astype(np.float32) for _ in range(3)]
        shadow = Image.new("L", (520, 160), 0)
        ImageDraw.Draw(shadow).ellipse([40, 40, 480, 120], fill=255)
        self.shadow = shadow.filter(ImageFilter.GaussianBlur(26))
        # sheen: a soft diagonal band, built once, slid across the object by cropping
        band = Image.new("L", (self.obj.width * 3, self.obj.height), 0)
        bd = ImageDraw.Draw(band)
        bd.polygon([(self.obj.width * 2.0, 0), (self.obj.width * 2.3, 0), (self.obj.width * 2.3 - 160, self.obj.height), (self.obj.width * 2.0 - 160, self.obj.height)], fill=255)
        self.sheen_band = band.filter(ImageFilter.GaussianBlur(24))
        self.bubbles = [(0.55, 120, 330, 0.75, 130), (0.80, 610, 520, 0.9, 150), (1.05, 90, 770, 0.85, 110), (1.25, 640, 250, 0.7, 90)]   # t0, x, y, size scale, drift px
        self.sparkles = [(150, 400, 0.0), (570, 330, 0.4), (610, 760, 0.9), (110, 620, 1.3), (500, 190, 1.7)]

    def frame(self, t, dur):
        base = self.bg.copy()
        base += (self.rays * (70 + 25 * math.sin(t * 1.3)))[:, :, None] * np.array([1.0, 0.9, 0.8], np.float32)[None, None, :]
        img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        img = Image.alpha_composite(img, self.bokeh)

        # pop-in with overshoot, then breathing + micro-rotation
        p = spring(t - 0.15)
        pop = max(0.0, p)
        breath = 1.0 + 0.022 * math.sin(2 * math.pi * t / 2.4)
        yaw = math.radians(7.0) * math.sin(2 * math.pi * t / 3.0) * clamp01((t - 0.3) / 0.6)
        pitch = math.radians(3.5) * math.sin(2 * math.pi * t / 2.2 + 1.0) * clamp01((t - 0.3) / 0.6)
        roll = math.radians(-5.0 * (1 - pop) + 1.8 * math.sin(2 * math.pi * t / 2.6))     # lands from a small spin, then rocks
        cx, cy = W / 2, 560 + 6 * math.sin(2 * math.pi * t / 2.4 + 0.5)
        sc = 0.98 * pop * breath

        # soft shadow (grows/shrinks with the breath, slides with the yaw)
        if sc > 0.02:
            sh = self.shadow.resize((int(520 * sc * 1.05), int(160 * sc * 0.9)), Image.BILINEAR)
            lay = Image.new("RGBA", sh.size, (20, 10, 60, 0))
            lay.putalpha(sh.point(lambda v: int(v * 0.5 * clamp01(pop))))
            img.alpha_composite(lay, (int(cx - sh.width / 2 + math.degrees(yaw) * 3), int(cy + 270 * sc)))

        # the object
        warped, (ox, oy) = warp_sprite(self.obj, (W, H), cx, cy, sc, yaw, pitch, roll)
        if warped is not None:
            # sheen sweep, clipped to the object's alpha, from t = 1.15 to 1.85
            sp = clamp01((t - 1.15) / 0.7)
            if 0 < sp < 1:
                off = int(self.obj.width + (1 - sp * sp * (3 - 2 * sp)) * (self.obj.width * 1.3))
                band = self.sheen_band.crop((off, 0, off + self.obj.width, self.obj.height))
                band_w, _ = warp_sprite(band.convert("RGBA"), (W, H), cx, cy, sc, yaw, pitch, roll)
                if band_w is not None and band_w.size == warped.size:
                    m = band_w.getchannel("R").point(lambda v: int(v * 0.55))
                    a = warped.getchannel("A")
                    m = Image.fromarray((np.asarray(m, np.float32) * np.asarray(a, np.float32) / 255).astype(np.uint8), "L")
                    white = Image.new("RGBA", warped.size, (255, 255, 255, 255))
                    white.putalpha(m)
                    warped = Image.alpha_composite(warped, white)
            img.alpha_composite(warped, (ox, oy))

        # bubbles: pop with overshoot, drift
        for (t0, x, y, s, drift) in self.bubbles:
            pb = spring(t - t0, zeta=0.4, freq=2.6)
            if pb <= 0.01:
                continue
            d = int(self.bubble.width * s * pb)
            if d < 4:
                continue
            bs = self.bubble.resize((d, d), Image.BILINEAR)
            dy = -drift * ease_out_cubic((t - t0) / 2.5) + 8 * math.sin(2 * math.pi * (t - t0) / 1.8)
            img.alpha_composite(bs, (int(x - d / 2), int(y + dy - d / 2)))

        # sparkles (twinkle)
        for (x, y, ph) in self.sparkles:
            k = max(0.0, math.sin(2 * math.pi * (t + ph) / 1.6)) ** 2 * clamp01((t - 0.5) / 0.3)
            if k > 0.03:
                d = int(self.star.width * (0.3 + 0.9 * k))
                st = self.star.resize((d, d), Image.BILINEAR).rotate(20 * t, Image.BILINEAR)
                img.alpha_composite(st, (int(x - d / 2), int(y - d / 2)))

        # sticker pill: pops at 0.9 s with overshoot, rotated -3 deg, small settle wobble
        pp = spring(t - 0.9, zeta=0.5, freq=2.4)
        if pp > 0.02:
            ang = -3.0 + 4.0 * (1 - clamp01(pp)) + 0.6 * math.sin(2 * math.pi * t / 2.0)
            pl = self.pill.resize((max(2, int(self.pill.width * pp)), max(2, int(self.pill.height * pp))), Image.BILINEAR).rotate(ang, Image.BICUBIC, expand=True)
            img.alpha_composite(pl, (int(W / 2 - pl.width / 2), int(1010 - pl.height / 2)))

        # story bars
        d = ImageDraw.Draw(img, "RGBA")
        n = 5
        for i in range(n):
            x0 = 24 + i * ((W - 48) / n)
            x1 = x0 + (W - 48) / n - 8
            d.rounded_rectangle([x0, 34, x1, 40], 3, fill=(0, 0, 0, 70))
            fill = 1.0 if i < 1 else clamp01(t / dur) if i == 1 else 0.0
            if fill > 0:
                d.rounded_rectangle([x0, 34, x0 + (x1 - x0) * fill, 40], 3, fill=(255, 255, 255, 240))

        out = np.asarray(img.convert("RGB"), np.float32)
        out += self.grain[int(t * 30) % 3]                      # film grain: three tiles cycled (no per-frame random generation)
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def ken_burns(sc, t, dur, flat):
    """Plain Ken Burns of the same picture: the object flattened on the static background, 6 % ease-in-out zoom and a 20 px pan."""
    z = 1.0 + 0.06 * (t / dur)
    w, h = int(W * z), int(H * z)
    im = flat.resize((w, h), Image.BILINEAR)
    x0, y0 = int((w - W) / 2 + 20 * (t / dur)), int((h - H) / 2)
    return im.crop((x0, y0, x0 + W, y0 + H))


def peak_mb():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / (1024 * 1024) if sys.platform == "darwin" else r / 1024


def encode(frames_iter, path, fps):
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path], stdin=subprocess.PIPE)
    for f in frames_iter:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--seconds", type=float, default=3.0)
    ap.add_argument("--no-video", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    n = int(a.fps * a.seconds)

    t0 = time.perf_counter()
    sc = Scene()
    build = time.perf_counter() - t0
    m0 = peak_mb()

    # baseline first (its memory is the floor)
    flat = Image.fromarray(np.clip(sc.bg, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    flat.alpha_composite(sc.obj.resize((560, 560)), (W // 2 - 280, 280))
    flat = flat.convert("RGB")
    tk = time.perf_counter()
    kb_frames = [ken_burns(sc, i / a.fps, a.seconds, flat) for i in range(n)]
    kb_t = (time.perf_counter() - tk) / n
    if not a.no_video:
        encode(iter(kb_frames), os.path.join(a.out, "r330_kenburns.mp4"), a.fps)
    del kb_frames

    times, frames, stills = [], [], {}
    keep = {int(a.fps * s) for s in (0.1, 0.3, 0.5, 0.8, 1.2, 1.6, 2.2, 2.8)}
    for i in range(n):
        ts = time.perf_counter()
        f = sc.frame(i / a.fps, a.seconds)
        times.append(time.perf_counter() - ts)
        if i in keep:
            stills[i] = f.copy()
        if not a.no_video:
            frames.append(f.tobytes())
    if not a.no_video:
        class It:
            def __iter__(s):
                return iter([Image.frombytes("RGB", (W, H), b) for b in frames])
        encode(It(), os.path.join(a.out, "r330_slice0.mp4"), a.fps)
    # contact sheet
    ks = sorted(stills)
    thumb_w = 270
    th = int(thumb_w * H / W)
    sheet = Image.new("RGB", (thumb_w * 4, th * 2), (0, 0, 0))
    for j, k in enumerate(ks):
        sheet.paste(stills[k].resize((thumb_w, th), Image.LANCZOS), ((j % 4) * thumb_w, (j // 4) * th))
    sheet.save(os.path.join(a.out, "r330_contact_sheet.jpg"), quality=86)
    for k in (ks[2], ks[5]):
        stills[k].save(os.path.join(a.out, f"r330_still_{k:03d}.jpg"), quality=90)
    print(f"frames={n} size={W}x{H} fps={a.fps}")
    print(f"asset build once: {build:.2f}s")
    print(f"slice0   per frame: mean {1000*np.mean(times):.1f} ms, p95 {1000*np.percentile(times,95):.1f} ms, max {1000*max(times):.1f} ms  -> {np.mean(times)*30:.2f} s of CPU per second of video")
    print(f"kenburns per frame: mean {1000*kb_t:.1f} ms  -> {kb_t*30:.2f} s per second of video")
    print(f"peak RSS: {peak_mb():.0f} MB (after asset build {m0:.0f} MB; includes frame buffers kept for the encode)")


if __name__ == "__main__":
    main()
