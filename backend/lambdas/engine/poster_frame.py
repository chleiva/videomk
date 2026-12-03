"""R379: the poster of a finished video is a frame of the FINISHED render (what the viewer will actually see), never of the source recording or of the plan.

Why: the old cover (engine/cover.py, and recording_render.cover_art for recording-led videos) took the raw recording picture (its real background plus a blurred enlarged
copy of it as the fill) and laid the title and the VideoMK mark over it, while the finished video is a board with the person cut out. The poster promised a different video.

Here the frame comes out of the stored final MP4 with ffmpeg (after composite, cut-out, board, look, captions, watermark): no model call, no re-render, no cost.
The moment is chosen by code, deterministically: about a fifth of the way in, kept between 2.5 s and 4 s when the video is long enough (the intro is over and the board holds
its first content); a frame that is blank (flat paper, flat black) is skipped for the next candidate, and when every candidate is blank the one with the most contrast wins.
The poster keeps the video's own aspect (long side at most 1280), with no blurred fill and no overlay: whatever overlay is in the picture is part of the video.
"""
import io
import subprocess
from typing import Any, Callable, List, Optional, Tuple

from PIL import Image, ImageStat

LONG_SIDE = 1280
MIN_T, MAX_T = 2.5, 4.0         # the target moment sits in this window when the video is long enough
SHARE = 0.20                    # ... and around this share of the duration
STEP_S = 0.75                   # the next candidate when one is blank
MAX_CANDIDATES = 8
BLANK_STD = 7.0                 # luminance standard deviation (0..255) below which a frame is flat
DARK_MEAN, DARK_STD = 10.0, 14.0   # a nearly black frame with hardly any content (a board that is still empty on black)


def target_time(duration: float) -> float:
    """The first moment tried: 20 % of the duration clamped to 2.5..4 s, never past 40 % of a short video (and never negative)."""
    d = max(0.0, float(duration))
    return round(max(0.0, min(max(SHARE * d, MIN_T), MAX_T, 0.4 * d)), 3)


def candidates(duration: float) -> List[float]:
    d = max(0.0, float(duration))
    t0 = target_time(d)
    last = max(0.0, d - 0.5)
    out: List[float] = []
    for i in range(MAX_CANDIDATES):
        t = round(t0 + i * STEP_S, 3)
        if t > last and out:
            break
        out.append(min(t, last))
    return out


def stats(im: Image.Image) -> Tuple[float, float]:
    """(mean, standard deviation) of the luminance of a small copy."""
    g = im.convert("L")
    g.thumbnail((96, 96))
    s = ImageStat.Stat(g)
    return float(s.mean[0]), float(s.stddev[0])


def is_blank(im: Image.Image) -> bool:
    mean, std = stats(im)
    return std < BLANK_STD or (mean < DARK_MEAN and std < DARK_STD)


def fit(im: Image.Image, long_side: int = LONG_SIDE) -> Image.Image:
    """The frame at its own aspect, long side at most `long_side`, even sides."""
    k = min(1.0, long_side / float(max(im.width, im.height)))
    w, h = max(2, int(round(im.width * k)) // 2 * 2), max(2, int(round(im.height * k)) // 2 * 2)
    return im.convert("RGB") if (w, h) == im.size else im.convert("RGB").resize((w, h), Image.LANCZOS)


SCENE_SHARE = 0.6   # R460: a scene the creator picked is shown at this share of its length (its entrance is over, a board or a list is mostly there)


def chosen_time(choice: Any, scenes: Any, duration: float) -> Optional[float]:
    """R460: the moment the creator asked for (timeline `thumbnail`: {"scene": n} from 1, or {"time_s": s}) as a time of the finished video, or None (no choice, an unknown shape, a scene
    the video does not have: the automatic poster). Kept at least 0.5 s before the end, as every candidate is."""
    if not isinstance(choice, dict):
        return None
    d = max(0.0, float(duration))
    last = max(0.0, d - 0.5)
    try:
        if "time_s" in choice:
            return round(min(max(0.0, float(choice["time_s"])), last), 3)
        n = int(choice["scene"])
        sc = list(scenes or [])[n - 1] if n >= 1 else None
        if not isinstance(sc, dict):
            return None
        return round(min(max(0.0, float(sc["start"]) + SCENE_SHARE * float(sc["duration"])), last), 3)
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def choose(duration: float, grab: Callable[[float], Optional[Image.Image]], first: Optional[float] = None) -> Optional[Tuple[Image.Image, float]]:
    """(frame, time) from `grab(t)` (the picture at t seconds, or None): the first candidate that is not blank, else the one with the most contrast. None when nothing could be read.
    `first` (R460): the creator's own moment (`chosen_time`), tried before the automatic candidates; a blank or unreadable frame there falls back to them."""
    best: Optional[Tuple[float, Image.Image, float]] = None
    for t in ([first] if first is not None else []) + candidates(duration):
        im = grab(t)
        if im is None:
            continue
        if not is_blank(im):
            return fit(im), t
        std = stats(im)[1]
        if best is None or std > best[0]:
            best = (std, im, t)
    return (fit(best[1]), best[2]) if best else None


def ffmpeg_grab(ffmpeg: str, source: str, timeout: int = 60) -> Callable[[float], Optional[Image.Image]]:
    """A `grab` over a video file or a (signed) link: one frame as PNG through a pipe; None when ffmpeg fails."""
    def grab(t: float) -> Optional[Image.Image]:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{t:.3f}", "-i", source, "-frames:v", "1", "-an", "-f", "image2pipe", "-vcodec", "png", "-"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout)
            if p.returncode != 0 or not p.stdout:
                return None
            return Image.open(io.BytesIO(p.stdout)).convert("RGB")
        except Exception:   # noqa: BLE001
            return None
    return grab


def from_video(ffmpeg: str, source: str, duration: float, first: Optional[float] = None) -> Optional[Tuple[Image.Image, float]]:
    return choose(duration, ffmpeg_grab(ffmpeg, source), first)


def build(frame: Image.Image, title: str, *, aspect: str, theme: str = "midnight", layout: str = "scrim", contrast: bool = False) -> dict:
    """{"own": jpeg of the frame itself (no overlay, no fill), "og": the 1200x630 link-preview card (title and mark belong on a card), ...}."""
    from . import cover
    return {"own": cover.to_jpeg(frame, cover.OWN_MAX_BYTES), "own_size": frame.size,
            "og": cover.to_jpeg(cover.og_card(frame, title, aspect=aspect, theme=theme, layout=layout, contrast=contrast), cover.OG_MAX_BYTES), "aspect": aspect}
