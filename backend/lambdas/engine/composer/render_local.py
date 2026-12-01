"""A minimal LOCAL renderer for composed chunks (proof only, never on the live path). Needs ffmpeg and Pillow; no AWS, no model.

For each chunk of `chunks.plan`: the frames are drawn in Python (the person's recording decoded by ffmpeg and warped with the clip's zoom / rotation / pan; the board panel drawn item by item, each item
revealed so that it is COMPLETE on its `say_t`; a title overlay inside the safe area), then encoded with `media.encode_segment` (the encoder arguments every other segment has) and joined by stream copy
(`media.mux_final`) with the person's own voice cut from the same source.

This is deliberately small: the real board engine (engine/whiteboard) and the real caption strip would replace `BoardPanel` and `title_layer`; the CONTRACT (chunks, regions, animation progress, say_t) is what is proved.
"""
import math
import os
import subprocess
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .. import media
from . import geometry as geo

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
PAPER = (246, 241, 231)
INK = (28, 36, 62)
ACCENT = (200, 70, 52)
BG = {"paper": PAPER, "midnight": (14, 18, 34), "sunrise": (255, 236, 214), "white": (255, 255, 255), "black": (0, 0, 0)}


def _ease(name: str, u: float) -> float:
    u = min(1.0, max(0.0, u))
    if name == "ease_in":
        return u * u
    if name == "ease_out":
        return 1 - (1 - u) ** 2
    if name == "ease_in_out":
        return 3 * u * u - 2 * u ** 3
    return u


def anim_at(anim: Dict[str, Any], u: float) -> Tuple[float, float, float, float]:
    """(zoom, rotate degrees, pan x, pan y) at clip progress u (0..1)."""
    e = _ease(anim.get("ease", "linear"), u)
    z = anim.get("zoom") or [1.0, 1.0]
    r = anim.get("rotate") or [0.0, 0.0]
    p = anim.get("pan") or [[0.0, 0.0], [0.0, 0.0]]
    return (z[0] + (z[1] - z[0]) * e, r[0] + (r[1] - r[0]) * e, p[0][0] + (p[1][0] - p[0][0]) * e, p[0][1] + (p[1][1] - p[0][1]) * e)


def warp(img: Image.Image, pw: int, ph: int, zoom: float, rot: float, panx: float, pany: float) -> Image.Image:
    """The cover image seen through a pw x ph window at `zoom`, turned by `rot` degrees about the centre, moved by pan (fractions of the window)."""
    a = math.radians(rot)
    cos, sin = math.cos(a), math.sin(a)
    iw, ih = img.size
    k = 1.0 / zoom
    # output (x, y) -> input: centre, scale by 1/zoom, rotate, move
    cx, cy = pw / 2.0, ph / 2.0
    ox, oy = iw / 2.0 - panx * pw, ih / 2.0 - pany * ph
    ca, cb = k * cos, -k * sin
    cd, ce = k * sin, k * cos
    cc = ox - (ca * cx + cb * cy)
    cf = oy - (cd * cx + ce * cy)
    return img.transform((pw, ph), Image.AFFINE, (ca, cb, cc, cd, ce, cf), resample=Image.BICUBIC)


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(os.path.join(FONT_DIR, "Inter-Bold.ttf" if bold else "Inter-Regular.ttf"), size)


def _decode(path: str, src_start: float, seconds: float, w: int, h: int, fps: int) -> Iterator[np.ndarray]:
    cmd = [media.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-ss", f"{src_start:.4f}", "-t", f"{seconds + 0.2:.4f}", "-i", path, "-vf", f"fps={fps},scale={w}:{h}:flags=bicubic", "-pix_fmt", "rgb24", "-f", "rawvideo", "-an", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = w * h * 3
    try:
        assert p.stdout is not None
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        p.kill()
        p.wait()


class BoardPanel:
    """The sketchboard of one board clip at its panel size: every item pre-drawn, then shown by a reveal that finishes on its `say_t`."""

    REVEAL = {"heading": 0.9, "label": 0.7, "number": 0.5, "arrow": 0.45, "underline": 0.4, "box": 0.6}

    def __init__(self, items: Sequence[Dict[str, Any]], w: int, h: int, bg: Tuple[int, int, int] = PAPER):
        self.w, self.h, self.bg = w, h, bg
        self.items = [dict(i) for i in items]
        by_id = {i["id"]: i for i in self.items}
        self.layers: List[Tuple[Dict[str, Any], Image.Image, Tuple[int, int]]] = []
        for it in self.items:
            lay = self._draw(it, by_id)
            if lay is not None:
                self.layers.append((it, *lay))

    def _draw(self, it: Dict[str, Any], by_id: Dict[str, Dict[str, Any]]) -> Optional[Tuple[Image.Image, Tuple[int, int]]]:
        w, h = self.w, self.h
        ax, ay = it["at"][0] * w, it["at"][1] * h
        kind = it["kind"]
        if kind in ("heading", "label", "number"):
            size = int(h * (0.1 if kind == "heading" else 0.07))
            f = _font(size)
            while f.getlength(it["text"]) > w * 0.84 - ax + 0.08 * w and size > 12:
                size -= 2
                f = _font(size)
            tw = int(f.getlength(it["text"])) + 12
            lay = Image.new("RGBA", (tw, int(size * 1.5)), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            d.text((4, 2), it["text"], font=f, fill=(*(ACCENT if kind == "heading" else INK), 255))
            if kind == "heading":
                y = int(size * 1.28)
                d.line([(4, y), (tw - 6, y + 3)], fill=(*ACCENT, 255), width=max(3, size // 14))
            return lay, (int(ax), int(ay))
        if kind in ("arrow", "underline"):
            tgt = by_id.get(it.get("to", ""))
            x0, y0 = ax, ay
            x1, y1 = (tgt["at"][0] * w + 8, tgt["at"][1] * h - 4) if tgt else (ax + 0.2 * w, ay)
            lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            wd = max(3, h // 220)
            d.line([(x0 + 10, y0), (x1, y1)], fill=(*INK, 255), width=wd)
            ang = math.atan2(y1 - y0, x1 - x0 - 10)
            for s in (-0.5, 0.5):
                d.line([(x1, y1), (x1 - 16 * math.cos(ang + s), y1 - 16 * math.sin(ang + s))], fill=(*INK, 255), width=wd)
            return lay, (0, 0)
        return None

    def frame(self, t: float) -> Image.Image:
        im = Image.new("RGB", (self.w, self.h), self.bg)
        for it, lay, (x, y) in self.layers:
            dur = self.REVEAL.get(it["kind"], 0.6)
            u = (t - (it["say_t"] - dur)) / dur
            if u <= 0:
                continue
            if u >= 1:
                im.paste(lay, (x, y), lay)
                continue
            lw, lh = lay.size
            cut = max(1, int(lw * (3 * u * u - 2 * u ** 3)))
            part = lay.crop((0, 0, cut, lh))
            im.paste(part, (x, y), part)
        return im


def title_layer(text: str, size: Tuple[int, int], position: str, aspect: str) -> Image.Image:
    fw, fh = size
    sf = geo.safe_rect(aspect)
    lay = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    px = int(fh * 0.06)
    f = _font(px)
    while f.getlength(text) > sf.w * fw - 40 and px > 14:
        px -= 2
        f = _font(px)
    tw = int(f.getlength(text))
    x = int(sf.x * fw + (sf.w * fw - tw) / 2)
    y = {"top": int(sf.y * fh), "center": int(fh / 2 - px / 2), "bottom": int(sf.bottom() * fh - px * 1.4)}.get(position, int(sf.y * fh))
    d.rounded_rectangle([x - 20, y - 10, x + tw + 20, y + int(px * 1.3)], radius=14, fill=(0, 0, 0, 150))
    d.text((x, y), text, font=f, fill=(255, 255, 255, 255))
    return lay


def render_chunk(chunk: Dict[str, Any], size: Tuple[int, int], fps: int, aspect: str, bg: str, resolve: Callable[[str], str], out_path: str, t_global0: float) -> int:
    fw, fh = size
    n = chunk["frames"]
    bgc = BG.get(bg, PAPER)
    dec: Dict[str, Iterator[np.ndarray]] = {}
    state: Dict[str, Any] = {}
    boards: Dict[str, BoardPanel] = {}
    for c in chunk["clips"]:
        x, y, pw, ph = c["px"]
        if c["kind"] == "media":
            sw, sh = (c["src_h"], c["src_w"]) if c.get("src_rotation") in (90, 270) else (c["src_w"], c["src_h"])
            k = max(pw / sw, ph / sh)
            cw, ch = int(math.ceil(sw * k / 2) * 2), int(math.ceil(sh * k / 2) * 2)
            dec[c["id"]] = _decode(resolve(c["ref"]), c["src_start"], c["t1"] - c["t0"], cw, ch, fps)
            state[c["id"]] = (cw, ch)
        elif c["kind"] == "board":
            boards[c["id"]] = BoardPanel(c["items"], pw, ph, bgc)

    def frames() -> Iterator[bytes]:
        last: Dict[str, Image.Image] = {}
        for i in range(n):
            t = i / fps
            canvas = Image.new("RGB", (fw, fh), bgc)
            for c in chunk["clips"]:
                if not (c["t0"] - 1e-6 <= t < c["t1"] - 1e-6):
                    continue
                x, y, pw, ph = c["px"]
                if c["kind"] == "media":
                    try:
                        arr = next(dec[c["id"]])
                        last[c["id"]] = Image.fromarray(arr)
                    except StopIteration:
                        pass
                    img = last.get(c["id"])
                    if img is None:
                        continue
                    an = c.get("anim")
                    if an:
                        span = max(1e-6, (c["t1"] - c["t0"]))
                        # progress across the WHOLE clip, continuous over chunk cuts: p0 at the chunk's cut, p1 at the end of its part
                        u = an["p0"] + (an["p1"] - an["p0"]) * ((t - c["t0"]) / span)
                        z, r, px_, py_ = anim_at(an, u)
                    else:
                        z, r, px_, py_ = 1.0, 0.0, 0.0, 0.0
                    canvas.paste(warp(img, pw, ph, z, r, px_, py_), (x, y))
                elif c["kind"] == "board":
                    canvas.paste(boards[c["id"]].frame(t), (x, y))
                elif c["kind"] == "title":
                    lay = title_layer(c["props"]["text"], (fw, fh), c["props"].get("position", "top"), aspect)
                    canvas.paste(lay, (0, 0), lay)
            yield canvas.tobytes()

    enc = media.encode_settings(fw, fh, False)
    return media.encode_segment(frames(), out_path, width=fw, height=fh, fps=fps, start_time=chunk["f0"] / fps, gop=fps * 2, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"])


def voice_wav(entries: Sequence[Dict[str, Any]], resolve: Callable[[str], str], out_path: str, duration: float) -> Optional[str]:
    """The person's own voice for the whole video: each voice entry's source window placed at its output time (own audio is never retimed)."""
    if not entries:
        return None
    ins: List[str] = []
    parts: List[str] = []
    refs: Dict[str, int] = {}
    for e in entries:
        if e["ref"] not in refs:
            refs[e["ref"]] = len(refs)
            ins += ["-i", resolve(e["ref"])]
    labels = []
    for k, e in enumerate(entries):
        i = refs[e["ref"]]
        d = e["t1"] - e["t0"]
        parts.append(f"[{i}:a]atrim=start={e['src_in']:.4f}:end={e['src_in'] + d:.4f},asetpts=PTS-STARTPTS,adelay={int(round(e['t0'] * 1000))}|{int(round(e['t0'] * 1000))},volume={e.get('gain_db', 0.0)}dB[v{k}]")
        labels.append(f"[v{k}]")
    parts.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={duration:.3f}[a]")
    cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *ins, "-filter_complex", ";".join(parts), "-map", "[a]", "-t", f"{duration:.3f}", "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "128k", out_path]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("voice mix failed: " + p.stderr[-500:])
    return out_path


def render(plan: Dict[str, Any], aspect: str, bg: str, resolve: Callable[[str], str], workdir: str, out_mp4: str, only_chunks: Optional[Sequence[int]] = None) -> Dict[str, Any]:
    os.makedirs(workdir, exist_ok=True)
    size = tuple(plan["size"])
    segs = []
    for ch in plan["chunks"]:
        if only_chunks is not None and ch["k"] not in only_chunks:
            continue
        seg = os.path.join(workdir, f"seg{ch['k']:03d}.ts")
        render_chunk(ch, size, plan["fps"], aspect, bg, resolve, seg, 0.0)
        segs.append(seg)
    audio = voice_wav(plan["audio"]["voice"], resolve, os.path.join(workdir, "voice.m4a"), plan["duration"]) if only_chunks is None else None
    media.mux_final(segs, audio, out_mp4, fps=plan["fps"])
    return {"segments": segs, "audio": audio, "out": out_mp4}


def rebase_chunk(chunk: Dict[str, Any], dt: float, frames: int = 2) -> Dict[str, Any]:
    """The same chunk starting `dt` seconds later (for a still: the chunk's own independence makes this exact)."""
    out = {**chunk, "frames": frames, "f0": chunk["f0"] + int(round(dt * 30)), "clips": []}
    for c in chunk["clips"]:
        c2 = dict(c)
        span = max(1e-6, c["t1"] - c["t0"])
        skip = max(0.0, dt - c["t0"])
        c2["t0"], c2["t1"] = max(0.0, c["t0"] - dt), c["t1"] - dt
        if "src_start" in c:
            c2["src_start"] = c["src_start"] + skip * c.get("speed", 1.0)
        if c.get("anim"):
            a = dict(c["anim"])
            a["p0"] = a["p0"] + (a["p1"] - a["p0"]) * skip / span
            c2["anim"] = a
        if c["kind"] == "board":
            c2["items"] = [{**i, "say_t": i["say_t"] - dt} for i in c["items"]]
        if c2["t1"] > 0:
            out["clips"].append(c2)
    return out


def render_still(plan: Dict[str, Any], t: float, aspect: str, bg: str, resolve: Callable[[str], str], out_png: str, workdir: str) -> str:
    """One composed frame at output time `t` as a PNG, through the same chunk renderer (a 2-frame segment, then its first frame)."""
    ch = next(c for c in plan["chunks"] if c["f0"] / plan["fps"] <= t < c["f1"] / plan["fps"] - 1e-9)
    seg = os.path.join(workdir, f"still_{int(t * 1000)}.ts")
    render_chunk(rebase_chunk(ch, t - ch["f0"] / plan["fps"]), tuple(plan["size"]), plan["fps"], aspect, bg, resolve, seg, 0.0)
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", seg, "-frames:v", "1", out_png], check=True)
    return out_png
