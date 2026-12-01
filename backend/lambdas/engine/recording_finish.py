"""R326 (b) and (c): colour correction and overlay text for a recording-led video. Design and limits: docs/RECORDING_LED_FINISH_R326.md.

Everything here is deterministic and needs no model. engine/recording_render.py calls this module at four small marked hook points (`R326 hook`); a plan without `layers.grade` / `layers.overlays` and a
source that measures well gives the same timeline, the same chunk hashes and the same ffmpeg command as before.

  grade     `measure_source` (a few frames of the original through ffmpeg `signalstats`) -> `decide` (a conservative exposure and tint nudge, None when the footage already measures well) -> `grade_filter`
            (plain `lutyuv` expressions on the picture after it has been fitted to the frame, so the SPS and the stitch are untouched). Several clips: `decide(..., target=group)` pulls each one a little
            towards the group's median exposure and tint. Named looks (warm, cool, punchy, faded) are fixed filter chains; "none" switches all of it off.
  overlays  `OverlayArt`: lower thirds, titles and callouts drawn ONCE to a transparent image (Pillow, the engine's own fonts, Noto for Arabic and Hebrew), laid on the picture by ffmpeg `overlay`
            with a fade and a short slide in and out, in the same chunk command as the caption strip. Safe areas of every shape; a lower third sits above the caption zone.
"""
import contextlib
import glob
import hashlib
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from functools import lru_cache
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import edit_finish
from .frame import Frame
from .scenes import captions as cap_mod
from .theme import get_theme

log = logging.getLogger(__name__)

# ============================================================================= grade
# All numbers are 8-bit codes of LIMITED range video (Y 16..235, U and V 16..240, neutral 128), which is what the picture is at the point the grade is applied.
Y_DEAD = (84.0, 150.0)       # mean luma inside this: the exposure is left alone (a dark scene or a bright one are not mistakes)
Y_TARGET = 112.0             # the mean luma a correction aims at ...
Y_STRENGTH = 0.55            # ... and the share of the way it goes
GAMMA_CLAMP = (0.80, 1.30)   # the exposure nudge, as a mid-tone curve exponent (1.0 = unchanged); the black and white points never move
CHROMA_DEAD = 3.5            # mean U or V this close to 128: no tint correction
CHROMA_STRENGTH = 0.5
CAST_MAX = 18.0              # a mean chroma further than this from neutral is the content (a blue slide, a field, a sunset), not a colour cast: left alone
CHROMA_CLAMP = 6.0           # the tint nudge never moves a chroma plane by more than this many codes
GROUP_Y_DEAD, GROUP_C_DEAD = 8.0, 2.5   # several clips: a clip this close to the group's median is left alone
GROUP_STRENGTH = 0.6
GROUP_GAMMA_CLAMP = (0.90, 1.15)
GROUP_CHROMA_CLAMP = 5.0
SAMPLES = 6                  # frames measured per source
SAMPLE_W = 320

LOOK_CHAINS: Dict[str, Dict[str, float]] = {
    # y_gain: contrast about mid grey; y_lift: black level raised (share of the range); y_scale: white level scale; sat: chroma gain about 128; du, dv: chroma shifts
    "warm": {"du": -4.0, "dv": 5.0},
    "cool": {"du": 5.0, "dv": -4.0},
    "punchy": {"y_gain": 1.10, "sat": 1.15},
    "faded": {"y_lift": 0.07, "y_scale": 0.88, "sat": 0.80},
}


def _num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def _median(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return float(s[n // 2]) if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def parse_stats(text: str) -> List[Dict[str, float]]:
    """The frames of `metadata=print` output of `signalstats`: [{YAVG, YLOW, YHIGH, UAVG, VAVG, SATAVG}, ...]."""
    frames: List[Dict[str, float]] = []
    cur: Dict[str, float] = {}
    for ln in text.splitlines():
        if ln.startswith("frame:") and cur:
            frames.append(cur)
            cur = {}
        m = re.match(r"lavfi\.signalstats\.(YAVG|YLOW|YHIGH|UAVG|VAVG|SATAVG)=([-0-9.]+)", ln.strip())
        if m:
            cur[m.group(1)] = float(m.group(2))
    if cur:
        frames.append(cur)
    return [f for f in frames if "YAVG" in f and "UAVG" in f and "VAVG" in f]


def summarize(frames: Sequence[Dict[str, float]]) -> Optional[Dict[str, float]]:
    """The median of each statistic over the sampled frames (one odd frame, a flash or a black frame at a cut, does not decide)."""
    if not frames:
        return None
    return {k: round(_median([f[k] for f in frames if k in f]), 2) for k in ("YAVG", "YLOW", "YHIGH", "UAVG", "VAVG", "SATAVG") if any(k in f for f in frames)}


def decide(stats: Optional[Dict[str, float]], target: Optional[Dict[str, float]] = None) -> Optional[Dict[str, float]]:
    """The correction for footage that measures `stats`, or None when it measures well. {g: mid-tone exponent, du, dv: chroma shifts}.
    Alone (`target` None): the exposure is nudged only outside Y_DEAD, towards Y_TARGET, a share of the way, within GAMMA_CLAMP; the tint only when a chroma plane's mean is off 128 by more than
    CHROMA_DEAD and not more than CAST_MAX (grey-world, half the way, at most CHROMA_CLAMP codes). In a group (`target` = the group's median stats): the same, towards the group, with narrower limits."""
    if not stats or "YAVG" not in stats:
        return None
    grp = target is not None
    y_t, u_t, v_t = (float(target["YAVG"]), float(target["UAVG"]), float(target["VAVG"])) if grp else (Y_TARGET, 128.0, 128.0)
    g_lo, g_hi = GROUP_GAMMA_CLAMP if grp else GAMMA_CLAMP
    c_cl = GROUP_CHROMA_CLAMP if grp else CHROMA_CLAMP
    c_dead = GROUP_C_DEAD if grp else CHROMA_DEAD
    k_y, k_c = (GROUP_STRENGTH, GROUP_STRENGTH) if grp else (Y_STRENGTH, CHROMA_STRENGTH)
    y = float(stats["YAVG"])
    g = 1.0
    out_of_zone = abs(y - y_t) > GROUP_Y_DEAD if grp else (y < Y_DEAD[0] or y > Y_DEAD[1])
    if out_of_zone:
        m, mt = (y - 16.0) / 219.0, (y_t - 16.0) / 219.0
        if 0.02 < m < 0.98 and 0.02 < mt < 0.98:
            m_new = m + k_y * (mt - m)
            g = math.log(m) / math.log(m_new)           # out = m ** (1 / g): m -> m_new
            g = max(g_lo, min(g_hi, g))
    shifts = []
    for plane, tgt in (("UAVG", u_t), ("VAVG", v_t)):
        off = float(stats.get(plane, 128.0)) - tgt
        shifts.append(0.0 if abs(off) <= c_dead or (abs(off) > CAST_MAX and not grp) else max(-c_cl, min(c_cl, -k_c * off)))
    if abs(g - 1.0) < 0.02 and all(abs(s) < 0.75 for s in shifts):
        return None
    return {"g": round(g, 3), "du": round(shifts[0], 1), "dv": round(shifts[1], 1)}


def decide_group(per_source: Dict[str, Optional[Dict[str, float]]]) -> Dict[str, Optional[Dict[str, float]]]:
    """Corrections for several sources of one video: each is pulled a little towards the median exposure and tint of them all. A single source is decided alone."""
    have = {k: v for k, v in per_source.items() if v}
    if len(have) < 2:
        return {k: decide(v) for k, v in per_source.items()}
    tgt = {k: _median([v[k] for v in have.values()]) for k in ("YAVG", "UAVG", "VAVG")}
    return {k: (decide(v, tgt) if v else None) for k, v in per_source.items()}


def grade_filter(params: Optional[Dict[str, float]], look: Optional[str] = None) -> str:
    """The ffmpeg filter chain for a correction and a named look, '' for neither. Plain `lutyuv` on the limited-range picture: no colour conversion, black and white points kept."""
    parts: List[str] = []
    if params:
        g, du, dv = float(params.get("g", 1.0)), float(params.get("du", 0.0)), float(params.get("dv", 0.0))
        ex: List[str] = []
        if abs(g - 1.0) >= 0.005:
            ex.append(f"y='clip(16+219*pow(max(val-16,0)/219,{_num(1.0 / g)}),16,235)'")
        if abs(du) >= 0.05:
            ex.append(f"u='clip(val+({_num(du)}),16,240)'")
        if abs(dv) >= 0.05:
            ex.append(f"v='clip(val+({_num(dv)}),16,240)'")
        if ex:
            parts.append("lutyuv=" + ":".join(ex))
    L = LOOK_CHAINS.get(look or "")
    if L:
        ex = []
        y_gain, y_lift, y_scale = L.get("y_gain", 1.0), L.get("y_lift", 0.0), L.get("y_scale", 1.0)
        if y_gain != 1.0 or y_lift or y_scale != 1.0:
            ex.append(f"y='clip(16+219*({_num(y_lift)}+{_num(y_scale)}*(0.5+{_num(y_gain)}*((val-16)/219-0.5))),16,235)'")
        sat, du, dv = L.get("sat", 1.0), L.get("du", 0.0), L.get("dv", 0.0)
        for plane, shift in (("u", du), ("v", dv)):
            if sat != 1.0 or shift:
                ex.append(f"{plane}='clip(128+{_num(sat)}*(val-128)+({_num(shift)}),16,240)'")
        if ex:
            parts.append("lutyuv=" + ":".join(ex))
    return ",".join(parts)


# ----- measuring a source
def sample_times(spine: Sequence[Dict[str, Any]], sid: str, n: int = SAMPLES) -> List[float]:
    """Source times spread over the parts of source `sid` the video plays (the middle of n equal slices of its total playing time)."""
    ents = [e for e in spine if e.get("src") == sid and float(e.get("src_end", 0)) > float(e.get("src_start", 0))]
    total = sum(float(e["src_end"]) - float(e["src_start"]) for e in ents)
    out: List[float] = []
    for i in range(n):
        x = total * (i + 0.5) / n
        for e in ents:
            ln = float(e["src_end"]) - float(e["src_start"])
            if x < ln or e is ents[-1]:
                out.append(round(float(e["src_start"]) + min(x, max(ln - 0.05, 0.0)), 3))
                break
            x -= ln
    return out


def measure_source(src: str, times: Sequence[float], props: Dict[str, Any], *, ffmpeg: str, input_args: Callable[[str], List[str]], timeout: int = 25) -> Optional[Dict[str, float]]:
    """Median frame statistics of the picture as it will be graded (same range and matrix handling as the render: `recording_render._scale_opts`), from one frame per time. None when HDR (the
    statistics of PQ or HLG code values mean nothing here), or when no frame could be read. Never raises."""
    if props.get("hdr"):
        return None
    from . import recording_render as rr
    opts = rr._scale_opts(props)
    vf = f"scale={SAMPLE_W}:-2:flags=bilinear{opts},format=yuv420p,signalstats,metadata=mode=print:file=-"
    frames: List[Dict[str, float]] = []
    for t in times:
        cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", *input_args(src), "-ss", f"{max(0.0, float(t)):.3f}", "-i", src, "-frames:v", "1", "-an", "-vf", vf, "-f", "null", "-"]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except Exception:   # noqa: BLE001 - a measuring failure is never a reason to stop a video
            log.warning("RECORDING_GRADE_MEASURE_FAILED", exc_info=False)
            continue
        if proc.returncode == 0:
            frames.extend(parse_stats(proc.stdout.decode("utf-8", "replace")))
    return summarize(frames)


# ----- the same maths on a still (photos of a story video: Pillow in, Pillow out)
def measure_image(im: Image.Image) -> Dict[str, float]:
    """The statistics `measure_source` would give for a picture, in the same limited-range codes."""
    ycc = np.asarray(im.convert("RGB").resize((SAMPLE_W, max(2, int(SAMPLE_W * im.height / max(1, im.width)))), Image.BILINEAR).convert("YCbCr"), dtype=np.float32)
    y = 16.0 + ycc[..., 0] * 219.0 / 255.0
    return {"YAVG": float(y.mean()), "UAVG": float(128.0 + (ycc[..., 1] - 128.0).mean() * 224.0 / 255.0), "VAVG": float(128.0 + (ycc[..., 2] - 128.0).mean() * 224.0 / 255.0)}


def apply_image(im: Image.Image, params: Optional[Dict[str, float]], look: Optional[str] = None) -> Image.Image:
    """The grade (correction, then look) on a picture. The same curves as `grade_filter`, in full-range YCbCr; the picture is returned unchanged for no grade."""
    L = LOOK_CHAINS.get(look or "")
    if not params and not L:
        return im
    rgb = im.convert("RGB")
    a = np.asarray(rgb.convert("YCbCr"), dtype=np.float32)
    y, cb, cr = a[..., 0] / 255.0, a[..., 1], a[..., 2]
    if params:
        g = float(params.get("g", 1.0))
        if abs(g - 1.0) >= 0.005:
            y = np.power(np.clip(y, 0, 1), 1.0 / g)
        cb = cb + float(params.get("du", 0.0)) * 255.0 / 224.0
        cr = cr + float(params.get("dv", 0.0)) * 255.0 / 224.0
    if L:
        y = L.get("y_lift", 0.0) + L.get("y_scale", 1.0) * (0.5 + L.get("y_gain", 1.0) * (y - 0.5))
        s = L.get("sat", 1.0)
        cb = 128.0 + s * (cb - 128.0) + L.get("du", 0.0) * 255.0 / 224.0
        cr = 128.0 + s * (cr - 128.0) + L.get("dv", 0.0) * 255.0 / 224.0
    out = np.stack([np.clip(y, 0, 1) * 255.0, np.clip(cb, 0, 255), np.clip(cr, 0, 255)], axis=-1).astype(np.uint8)
    return Image.fromarray(out, "YCbCr").convert("RGB")


def grade_images(images: Sequence[Image.Image], grade: Optional[str] = None) -> List[Image.Image]:
    """Photos and stills of ONE story video: measured, matched to each other a little, corrected within the same clamps (`grade` "none" returns them untouched, a named look is added on top)."""
    if grade == "none":
        return list(images)
    stats = {str(i): measure_image(im) for i, im in enumerate(images)}
    params = decide_group(stats) if len(images) > 1 else {k: decide(v) for k, v in stats.items()}
    look = grade if grade in edit_finish.LOOKS else None
    return [apply_image(im, params.get(str(i)), look) for i, im in enumerate(images)]


# ============================================================================= overlays
ANIM_S = 0.35                 # fade and slide, in and out
SLIDE = 22.0                  # design px a panel slides
PANEL_RGBA = (16, 18, 24, 205)
TEXT_RGB = (245, 246, 248)
GAP_ABOVE_CAPTIONS = 28.0     # design px between a lower third and the caption box
SS = 2
FONT_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")
_BOLD = ("Inter-Bold.ttf", "NotoSansArabic-Bold.ttf", "NotoSansHebrew-Bold.ttf")
_SYSTEM_GLOBS = (
    "/usr/share/fonts/**/NotoSans*CJK*-Bold.*", "/usr/share/fonts/**/NotoSans*-Bold.ttf", "/usr/share/fonts/**/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
)


def accent_of(theme_name: Any) -> Tuple[int, int, int]:
    return tuple(int(c) for c in get_theme(str(theme_name or "midnight")).accent[:3])   # type: ignore[return-value]


def _lum(c: Sequence[int]) -> float:
    def f(v: float) -> float:
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contrast(a: Sequence[int], b: Sequence[int]) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def on_accent(c: Sequence[int]) -> Tuple[int, int, int]:
    """Text colour on a fill of the accent: the one of white and near-black with the better contrast."""
    return (245, 246, 248) if contrast((245, 246, 248), c) >= contrast((18, 20, 26), c) else (18, 20, 26)


def bar_colour(accent: Sequence[int]) -> Tuple[int, int, int]:
    """The accent bar on the dark panel: the accent itself, lifted when it is too dark to see on the panel (contrast under 3)."""
    c = [int(v) for v in accent[:3]]
    for _ in range(8):
        if contrast(c, PANEL_RGBA[:3]) >= 3.0:
            break
        c = [min(255, int(v + (255 - v) * 0.25)) for v in c]
    return (c[0], c[1], c[2])


def is_rtl(text: str) -> bool:
    """Base direction by the first strong character (UAX 9, rule P2)."""
    for ch in text:
        d = unicodedata.bidirectional(ch)
        if d in ("R", "AL"):
            return True
        if d == "L":
            return False
    return False


@lru_cache(maxsize=1)
def has_raqm() -> bool:
    try:
        from PIL import features
        return bool(features.check("raqm"))
    except Exception:   # noqa: BLE001
        return False


@lru_cache(maxsize=64)
def _font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.RAQM if has_raqm() else ImageFont.Layout.BASIC)


def _candidates() -> List[str]:
    out = [os.path.join(FONT_DIR, f) for f in _BOLD if os.path.exists(os.path.join(FONT_DIR, f))]
    extra = [p for d in os.environ.get("VMK_OVERLAY_FONT_DIRS", "").split(os.pathsep) if d for p in sorted(glob.glob(os.path.join(d, "*.[to]t[fc]")))]
    sysf = [p for g in _SYSTEM_GLOBS for p in sorted(glob.glob(g, recursive=True))]
    return out + extra + sysf


@lru_cache(maxsize=256)
def _notdef(path: str) -> Tuple[Tuple[int, int], bytes]:
    m = _font(path, 40).getmask("\U0010ffff")
    return m.size, bytes(m)


def _covers(path: str, text: str) -> bool:
    f = _font(path, 40)
    nd = _notdef(path)
    for ch in set(text):
        if ch.isspace() or unicodedata.category(ch) in ("Mn", "Me", "Cf"):
            continue
        m = f.getmask(ch)
        if m.size == (0, 0) or (m.size, bytes(m)) == nd:
            return False
    return True


@lru_cache(maxsize=512)
def font_for(text: str) -> Optional[str]:
    """The first bold font of the engine's set (Inter, Noto Sans Arabic, Noto Sans Hebrew), then the host's, that has a glyph for every character of `text`; None when none has (the overlay is then not
    drawn: never a row of empty boxes). Right-to-left text needs libraqm (Pillow's wheels ship it); without it such text has no font."""
    if is_rtl(text) and not has_raqm():
        return None
    for p in _candidates():
        try:
            if _covers(p, text):
                return p
        except Exception:   # noqa: BLE001 - a font that will not open is skipped
            continue
    return None


def can_draw(text: str) -> bool:
    return bool(text) and font_for(text) is not None


def _wrap(font: ImageFont.FreeTypeFont, text: str, max_w: float, rtl: bool) -> List[str]:
    direction = "rtl" if rtl else "ltr"

    def w(s: str) -> float:
        return font.getlength(s, direction=direction) if has_raqm() else font.getlength(s)

    toks = text.split(" ")
    if len(toks) == 1 or any(w(t) > max_w for t in toks):   # no spaces (CJK, Thai) or a word wider than the box: break between characters
        toks, glue = list(text.replace(" ", "")) if len(toks) == 1 else list(text), ""
    else:
        glue = " "
    lines: List[str] = []
    cur = ""
    for t in toks:
        trial = (cur + glue + t) if cur else t
        if w(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = t
    if cur:
        lines.append(cur)
    return lines


TITLE_FLOOR_SHARE = 0.42   # the smallest a title or headline is drawn, as a share of its normal size, before it would need a third line


def fit_text(text: str, path: str, px: float, max_w: float, max_lines: int, rtl: bool, min_share: float = 0.78, ellipsis: bool = True) -> Tuple[List[str], ImageFont.FreeTypeFont]:
    """Lines (at most max_lines) of `text` in at most max_w pixels: the size shrinks to min_share of px, then the text is cut with an ellipsis. With `ellipsis=False` (a title or headline) NO word is ever
    dropped: the size keeps shrinking, down to TITLE_FLOOR_SHARE of px, until the whole phrase wraps into max_lines; a phrase that still does not fit is returned whole at that smallest size (more lines)
    rather than losing the end of the sentence (R-eng-fixes: the old rule popped words from the end)."""
    shares = [1.0, 0.92, 0.85, min_share] + ([x for x in (0.6, 0.5, TITLE_FLOOR_SHARE) if x < min_share] if not ellipsis else [])
    for share in shares:
        f = _font(path, max(8, int(round(px * share))))
        lines = _wrap(f, text, max_w, rtl)
        if len(lines) <= max_lines:
            return lines, f
    if not ellipsis:
        return lines, f
    f = _font(path, max(8, int(round(px * min_share))))
    lines = _wrap(f, text, max_w, rtl)[:max_lines]
    last = lines[-1]
    while len(last) > 1 and (f.getlength(last + "…", direction="rtl" if rtl else "ltr") if has_raqm() else f.getlength(last + "…")) > max_w:
        last = last[:-1]
    lines[-1] = last.rstrip() + ("…" if ellipsis else "")
    return lines, f


def _caption_top(fr: Frame) -> float:
    cap = fr.caption
    pad_y = cap_mod.PAD_Y if fr.landscape else 20
    return float(cap["bottom"]) - (cap.get("max_lines", 2) * cap["size"] * 1.32 + 2 * pad_y)


def zone(fr: Frame, kind: str) -> Dict[str, float]:
    """The design-unit rectangle an overlay of `kind` may use: {x0, x1, y0, y1}. Lower third: above the caption box (with a gap), inside the side margins and clear of the platform button column.
    Title: the upper-middle band, under the shape's top margin, never reaching the lower third's zone. Callout: top right, under the top margin, clear of the corner mark on the left."""
    mx, mt, rr = float(fr.margin_x), float(fr.margin_top), float(fr.right_reserve)
    top_cap = _caption_top(fr)
    if kind == "lower_third":
        return {"x0": mx, "x1": float(fr.W) - max(mx, rr + 24.0), "y0": top_cap - 260.0, "y1": top_cap - GAP_ABOVE_CAPTIONS}
    if kind == "title":
        return {"x0": mx, "x1": float(fr.W) - mx, "y0": mt, "y1": min(mt + fr.H * 0.28, top_cap - 260.0 - 24.0)}   # the top band: a person talking to the camera fills the middle of the frame, a title there covers the face
    cy = mt + fr.H * 0.28 + 8.0                      # just under the title band, so a callout never lands on a title shown at the same time
    return {"x0": fr.W * 0.45, "x1": float(fr.W) - mx, "y0": cy, "y1": cy + 140.0}


class OverlayArt:
    """One overlay drawn to a transparent RGBA image at the output size, plus where it goes. `art(item)` -> (PIL RGBA, x, y) in output pixels, or None when it cannot be drawn."""

    def __init__(self, frame: Frame, out_size: Tuple[int, int], accent: Sequence[int]):
        self.fr = frame
        self.s = out_size[0] / float(frame.W)
        self.size = out_size
        self.accent = tuple(int(c) for c in accent[:3])

    def _spec(self, kind: str) -> Dict[str, float]:
        ts = self.fr.type_scale
        if kind == "title":
            return {"px": 68 * ts, "padx": 44, "pady": 30, "lines": 2, "radius": 22, "max_share": 0.86}
        if kind == "callout":
            return {"px": 34 * ts, "padx": 26, "pady": 14, "lines": 1, "radius": 0, "max_share": 0.5}
        return {"px": 42 * ts, "padx": 30, "pady": 20, "lines": 2, "radius": 16, "max_share": 0.85}

    def art(self, kind: str, text: str) -> Optional[Tuple[Image.Image, int, int, Dict[str, float]]]:
        path = font_for(text)
        if not text or path is None:
            return None
        fr, s = self.fr, self.s
        z = zone(fr, kind)
        sp = self._spec(kind)
        rtl = is_rtl(text)
        zone_w = z["x1"] - z["x0"]
        bar = 9.0 if kind == "lower_third" else 0.0
        max_text_w = min(zone_w * sp["max_share"] if kind != "title" else zone_w, zone_w) - 2 * sp["padx"] - bar
        lines, f_ss = fit_text(text, path, sp["px"] * s * SS, max_text_w * s * SS, int(sp["lines"]), rtl, min_share=0.7 if kind == "title" else 0.78, ellipsis=kind != "title")   # R339: a title card is never cut with an ellipsis
        direction = "rtl" if rtl else "ltr"
        widths = [(f_ss.getlength(ln, direction=direction) if has_raqm() else f_ss.getlength(ln)) for ln in lines]
        asc, desc = f_ss.getmetrics()
        lh = int((asc + desc) * 1.12)
        tw, th = int(math.ceil(max(widths))), lh * len(lines)
        padx, pady = int(sp["padx"] * s * SS), int(sp["pady"] * s * SS)
        barw = int(bar * s * SS)
        title_rule = int(7 * s * SS) if kind == "title" else 0
        W_ss, H_ss = tw + 2 * padx + barw, th + 2 * pady + title_rule
        w_px, h_px = int(math.ceil(W_ss / SS / 2)) * 2, int(math.ceil(H_ss / SS / 2)) * 2
        W_ss, H_ss = w_px * SS, h_px * SS
        img = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        rad = int(sp["radius"] * s * SS)
        accent = bar_colour(self.accent)
        if kind == "callout":
            fill = (*self.accent, 255)
            d.rounded_rectangle((0, 0, W_ss - 1, H_ss - 1), radius=H_ss // 2, fill=fill)
            ink = on_accent(self.accent)
        else:
            d.rounded_rectangle((0, 0, W_ss - 1, H_ss - 1), radius=rad, fill=PANEL_RGBA)
            ink = TEXT_RGB
            if kind == "lower_third":
                bx = W_ss - barw if rtl else 0
                d.rounded_rectangle((bx, 0, bx + barw - 1, H_ss - 1), radius=min(rad, barw), fill=(*accent, 255))
            else:
                rw = int(120 * s * SS)
                d.rounded_rectangle(((W_ss - rw) // 2, H_ss - pady // 2 - title_rule, (W_ss + rw) // 2, H_ss - pady // 2), radius=title_rule // 2, fill=(*accent, 255))
        txt = Image.new("RGBA", (W_ss, H_ss), (0, 0, 0, 0))
        td = ImageDraw.Draw(txt)
        inner_x0 = padx + (0 if rtl else barw)
        inner_w = W_ss - 2 * padx - barw
        y = pady
        for ln, wd in zip(lines, widths):
            if kind in ("title", "callout"):
                x = inner_x0 + (inner_w - wd) / 2.0
            else:
                x = inner_x0 + (inner_w - wd if rtl else 0)
            if has_raqm():
                td.text((x, y), ln, font=f_ss, fill=(*ink, 255), direction=direction)
            else:
                td.text((x, y), ln, font=f_ss, fill=(*ink, 255))
            y += lh
        img = Image.alpha_composite(img, txt).resize((w_px, h_px), Image.LANCZOS)
        # place (design units -> output pixels), inside the zone and the frame
        dw, dh = w_px / s, h_px / s
        if kind == "lower_third":
            x = z["x1"] - dw if rtl else z["x0"]
            yy = z["y1"] - dh
        elif kind == "title":
            x = (fr.W - dw) / 2.0
            yy = z["y0"]                                   # top-aligned: a short title stays at the top edge, clear of the face
        else:
            x = z["x1"] - dw
            yy = z["y0"]
        px_x, px_y = int(round(x * s / 2.0)) * 2, int(round(yy * s / 2.0)) * 2
        return img, px_x, px_y, {"x": x, "y": yy, "w": dw, "h": dh}


def title_fit(text: str, aspect: Any = None, resolution: Any = None) -> str:
    """R339: the longest start of `text` (whole words, no ellipsis) that the title card shows in its two lines at this frame, the text itself when all of it fits. Same geometry as OverlayArt.art."""
    t = " ".join(str(text or "").split())
    path = font_for(t)
    if not t or path is None:
        return t
    fr = Frame.parse(aspect, resolution)
    art = OverlayArt(fr, (fr.width, fr.height), (0, 0, 0))
    z, sp = zone(fr, "title"), art._spec("title")
    lines, _f = fit_text(t, path, sp["px"] * art.s * SS, ((z["x1"] - z["x0"]) - 2 * sp["padx"]) * art.s * SS, int(sp["lines"]), is_rtl(t), min_share=0.7, ellipsis=False)
    return " ".join(lines).strip()


# ----- the ffmpeg side
class Finish:
    """What one render chunk needs from this module: a grade chain, and overlay images with the filters that lay them on."""

    def __init__(self, grade: str, items: List[Dict[str, Any]], seconds: float, fps: int, cutaways: Optional[List[Dict[str, Any]]] = None):
        self.grade = grade
        self.cutaways = cutaways or []   # R333: {path, a, b, cin, cout, w, h}: a full-frame picture shown over the recording while its own sound keeps playing (the sound is a separate track)
        self.items = items          # {png, x, y, a, b, cin, cout, dy}
        self.seconds = seconds
        self.fps = fps

    @property
    def inputs(self) -> List[str]:
        out: List[str] = []
        for it in self.items:
            out += ["-loop", "1", "-framerate", str(self.fps), "-t", f"{self.seconds + 1.0:.3f}", "-i", it["png"]]
        for it in self.cutaways:
            out += ["-loop", "1", "-framerate", str(self.fps), "-t", f"{self.seconds + 1.0:.3f}", "-i", it["path"]]
        return out

    def overlay_graph(self, cur: str, first_input: int) -> Tuple[List[str], str]:
        """Filter-graph pieces that lay every overlay of the chunk on `[cur]`, the new label."""
        parts: List[str] = []
        for j, ct in enumerate(self.cutaways):   # R333: the pictures go on first (under the title text and the captions); crossfaded in and out over the speaker
            a, b = ct["a"], ct["b"]
            fades = ""
            if ct["cin"]:
                fades += f",fade=t=in:st={a:.3f}:d={CUT_FADE_S}:alpha=1"
            if ct["cout"]:
                fades += f",fade=t=out:st={b - CUT_FADE_S:.3f}:d={CUT_FADE_S}:alpha=1"
            parts.append(f"[{first_input + len(self.items) + j}:v]scale={ct['w']}:{ct['h']}:force_original_aspect_ratio=increase:flags=lanczos,crop={ct['w']}:{ct['h']},setsar=1,format=yuva420p{fades}[cut{j}]")
            parts.append(f"[{cur}][cut{j}]overlay=x=0:y=0:enable='between(t,{max(a, 0.0):.3f},{b:.3f})':format=yuv420:eof_action=repeat[cutd{j}]")
            cur = f"cutd{j}"
        for k, it in enumerate(self.items):
            a, b = it["a"], it["b"]
            fades = ""
            if it["cin"]:
                fades += f",fade=t=in:st={a:.3f}:d={ANIM_S}:alpha=1"
            if it["cout"]:
                fades += f",fade=t=out:st={b - ANIM_S:.3f}:d={ANIM_S}:alpha=1"
            parts.append(f"[{first_input + k}:v]format=yuva420p{fades}[ov{k}]")
            slide = ""
            if it["cin"]:
                slide += f"+{it['dy']:.2f}*pow(1-clip((t-{a:.3f})/{ANIM_S},0,1),3)"
            if it["cout"]:
                slide += f"+{it['dy']:.2f}*pow(clip((t-{b - ANIM_S:.3f})/{ANIM_S},0,1),2)"
            parts.append(f"[{cur}][ov{k}]overlay=x={it['x']}:y='{it['y']}{slide}':enable='between(t,{max(a, 0.0):.3f},{b:.3f})':format=yuv420:eof_action=repeat[ovd{k}]")
            cur = f"ovd{k}"
        return parts, cur


CUT_FADE_S = 0.25


def timeline_view(tl: Dict[str, Any], a: float, d: float, src: Optional[str]) -> Optional[Dict[str, Any]]:
    """What the chunk [a, a+d) of timeline `tl` takes from its `finish`: {grade: {look, p}, overlays: [{kind, text, a, b}]} (times local to the chunk), None when nothing."""
    fin = tl.get("finish")
    if not isinstance(fin, dict):
        return None
    out: Dict[str, Any] = {}
    g = fin.get("grade") or {}
    p = (g.get("sources") or {}).get(src) if src else None
    if p or g.get("look"):
        out["grade"] = {**({"look": g["look"]} if g.get("look") else {}), **({"p": p} if p else {})}
    ov = [{"kind": o["kind"], "text": o["text"], "a": round(float(o["start_s"]) - a, 3), "b": round(float(o["end_s"]) - a, 3)} for o in fin.get("overlays") or []
          if float(o["end_s"]) > a and float(o["start_s"]) < a + d]
    if ov:
        out["overlays"] = ov
    cu = [{"key": c["key"], "a": round(float(c["start_s"]) - a, 3), "b": round(float(c["end_s"]) - a, 3)} for c in fin.get("cutaways") or [] if float(c["end_s"]) > a and float(c["start_s"]) < a + d]
    if cu:
        out["cutaways"] = cu   # R333
    return out or None


def view_hash(view: Optional[Dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(view, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12] if view else ""


@contextlib.contextmanager
def chunk_finish(ct: Dict[str, Any], out_size: Tuple[int, int], fps: int, f0: int = 0, n_frames: Optional[int] = None) -> Iterator[Optional[Finish]]:
    """R326 hook of `recording_render.render_chunk`: the Finish of a chunk (overlay images written to a temporary folder that goes away afterwards), or None when the chunk has neither grade nor overlay."""
    view = ct.get("finish")
    if not isinstance(view, dict):
        yield None
        return
    grade = grade_filter((view.get("grade") or {}).get("p"), (view.get("grade") or {}).get("look"))
    shift = f0 / float(fps)
    seconds = (n_frames if n_frames is not None else int(ct["scenes"][0]["props"]["frames"])) / float(fps)
    with tempfile.TemporaryDirectory(prefix="vmk_ov_") as tmp:
        items: List[Dict[str, Any]] = []
        ov = view.get("overlays") or []
        if ov:
            fr = Frame.parse((ct.get("frame") or {}).get("aspect"), (ct.get("frame") or {}).get("resolution")) if isinstance(ct.get("frame"), dict) and (ct.get("frame") or {}).get("aspect") \
                else Frame.from_size(int(ct.get("width", 1920)), int(ct.get("height", 1080)))
            art = OverlayArt(fr, out_size, accent_of(ct.get("theme")))
            for i, o in enumerate(ov):
                a, b = float(o["a"]) - shift, float(o["b"]) - shift
                if b <= 0 or a >= seconds:
                    continue
                got = art.art(o["kind"], o["text"])
                if got is None:
                    log.warning("RECORDING_OVERLAY_SKIPPED kind=%s why=no_font_or_text", o["kind"])
                    continue
                im, x, y, _box = got
                path = os.path.join(tmp, f"ov{i}.png")
                im.save(path, "PNG")
                items.append({"png": path, "x": x, "y": y, "a": a, "b": b, "cin": a >= 0.0, "cout": b <= seconds, "dy": SLIDE * art.s})
        cuts: List[Dict[str, Any]] = []
        for i, c in enumerate(view.get("cutaways") or []):   # R333: the picture of a cutaway (only a file of THIS video's own assets), brought next to the overlay images
            a, b = float(c["a"]) - shift, float(c["b"]) - shift
            if b <= 0 or a >= seconds:
                continue
            path = os.path.join(tmp, f"cut{i}.jpg")
            try:
                fetch_cutaway(str(ct.get("video_id") or ""), str(c["key"]), path)
            except Exception:   # noqa: BLE001 - a picture that cannot be read is not shown; the speaker stays on screen
                log.warning("RECORDING_CUTAWAY_SKIPPED why=unreadable")
                continue
            cuts.append({"path": path, "a": a, "b": b, "cin": a >= 0.0, "cout": b <= seconds, "w": int(out_size[0]) // 2 * 2, "h": int(out_size[1]) // 2 * 2})
        yield Finish(grade, items, seconds, fps, cuts) if (grade or items or cuts) else None


def fetch_cutaway(video_id: str, key: str, path: str) -> None:
    """Downloads a cutaway picture; only a file under this video's own assets folder (no `..`) is read."""
    from . import awsio

    if not video_id or ".." in key or not key.startswith(awsio.prefix(video_id) + "assets/cutaway_"):
        raise ValueError("cutaway outside this video")
    awsio.download(key, path)


def attach(tl: Dict[str, Any], plan: Dict[str, Any], measure: Optional[Callable[[str, List[float], Dict[str, Any]], Optional[Dict[str, float]]]] = None) -> Dict[str, Any]:
    """R326 hook of the timeline step: puts `tl["finish"]` = {grade: {look?, sources: {sid: params|None}, stats}, overlays: [...], dropped: [...]} on a recording timeline from `plan["layers"]`.
    `measure(sid_source, times, props)` -> stats or None (the timeline step passes one that asks ffmpeg through the signed link); with none, only a named look applies. Nothing is added when there
    is nothing to do. Overlays are cut to the video's length and dropped when no font has their glyphs."""
    layers = plan.get("layers") if isinstance(plan.get("layers"), dict) else {}
    grade = layers.get("grade") if layers.get("grade") in ("none", *edit_finish.LOOKS) else None
    ovs = edit_finish.clean_overlays(layers.get("overlays")) or []
    fin: Dict[str, Any] = {}
    dur = float(tl.get("duration") or 0.0)
    keep, dropped = [], []
    for o in ovs:
        if float(o["start_s"]) >= dur - edit_finish.MIN_SHOWN_S:
            dropped.append({"text_len": len(o["text"]), "kind": o["kind"], "why": "after_end"})
        elif not can_draw(o["text"]):
            dropped.append({"text_len": len(o["text"]), "kind": o["kind"], "why": "glyphs"})
        else:
            keep.append({**o, "end_s": round(min(float(o["end_s"]), dur), 2)})
    cuts = []
    for c in layers.get("cutaways") or []:   # R333: pictures over the recording, inside the video, never overlapping, never in the last second
        try:
            t0, t1 = float(c["t0"]), min(float(c["t1"]), dur - 1.0)
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(c.get("key"), str) and t1 - t0 >= 1.0 and t0 >= (cuts[-1]["end_s"] if cuts else 0.0):
            cuts.append({"key": c["key"], "start_s": round(t0, 3), "end_s": round(t1, 3)})
    if cuts:
        fin["cutaways"] = cuts
    if keep:
        fin["overlays"] = keep
    if dropped:
        fin["dropped"] = dropped
    if grade != "none":
        rec = tl.get("recording") or {}
        stats: Dict[str, Optional[Dict[str, float]]] = {}
        if measure is not None:
            for sid, src in (rec.get("sources") or {}).items():
                props = next((sc["props"] for sc in tl.get("scenes", []) if (sc.get("props") or {}).get("src") == sid), {})
                stats[sid] = measure(sid, sample_times(rec.get("spine") or [], sid), props)
        params = decide_group(stats) if stats else {}
        look = grade if grade in edit_finish.LOOKS else None
        if look or any(params.values()):
            fin["grade"] = {**({"look": look} if look else {}), "sources": {k: v for k, v in params.items() if v}, "stats": {k: v for k, v in stats.items() if v}}
    if fin:
        tl["finish"] = fin
    return tl
