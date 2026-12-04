"""Recording-led videos, the render half (R314 slice 1). Design: docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md (4b, 4c); the contract this module implements and every
decision below: docs/RECORDING_LED_SLICE1_RENDER.md.

A plan with `kind == "recording"` keeps a person's own recording as the video: the whole picture, their own voice, subtitles burned in, no narration. Nothing here is used for any other plan.

  timeline   `build_timeline(plan)`: the spine (which part of which source plays when) is cut into `recording` scenes of about 10 s, one scene = one render chunk; the caption cues become
             pages (what is on screen at once) with the engine's own pagination and a two-line limit.
  picture    `render_chunk`: ONE ffmpeg command per chunk, straight from the original (`source_local`: a copy in /tmp when it is small, else ranged S3 reads handed to ffmpeg over
             127.0.0.1; the static ffmpeg of the arm64 render functions cannot look a host name up, engine/recording_source.py): seek, rotation, fit to the frame, constant
             30 fps, HDR to SDR when the source is HDR, the caption strip on top, and the encoder arguments of every other segment (`media.segment_encoder_args`), so the final stage
             joins these segments with the Python-drawn ones by stream copy. The picture is never decoded into Python and is encoded once.
  subtitles  `CaptionStrip`: transparent frames of the caption band, drawn by the engine's own caption code (`scenes/captions.draw_captions`: same font, box, safe area and word highlight),
             piped to the same ffmpeg command and laid on the picture with `overlay`. The caption code draws on an opaque canvas, so each distinct state is drawn twice (on black and on
             white) and the alpha is worked out from the difference; only frames where the caption changes are drawn.
  sound      `make_audio`: one continuous cut of the source that follows the spine (no fades at chunk joins, no ducking, no narration, no music), levelled to the same loudness target,
             sample rate and bitrate as the final mix of every other video.
  cover      `cover_art`: a frame of the recording (never the "unknown scene" card the frame renderer would draw).

Pure functions take everything as arguments; the functions that run ffmpeg take the place the source is read from: `source_local` in the render functions (a local path or a
127.0.0.1 address, never a host name), `source_url` (a signed https link) in the x86 audio and timeline steps, a local path in tests. No error text or log line carries a signed link
(`recording_source.redact`).
"""
import dataclasses
import hashlib
import io
import json
import logging
import math
import os
import re
import subprocess
import tempfile
from functools import lru_cache
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from . import media
from .recording_source import excerpt, is_loopback, redact
from .canvas import Canvas
from .easing import ease_out_cubic, progress
from .frame import Frame
from .scenes import captions as cap_mod
from .theme import get_theme

log = logging.getLogger(__name__)

KIND = "recording"                 # plan["kind"] and timeline["kind"]
SCENE_TYPE = "recording"           # the type of a spine scene in the timeline (the frame renderer has no such scene: these chunks never reach it)
RECORDING_VERSION = "1"            # bump when a recording chunk's pixels change: every cached recording segment is then made again
FPS = 30
CHUNK_S = float(os.environ.get("RECORDING_CHUNK_SECONDS", "10"))        # one render chunk of the spine (the fan-out renders them in parallel)
CHUNK_S_4K = float(os.environ.get("RECORDING_CHUNK_SECONDS_4K", "6"))   # a 4K output: shorter chunks, like every other 4K video (docs/FOUR_K.md)
MIN_TAIL_S = 4.0                   # a last piece shorter than this joins the chunk before it (no sliver chunk)
OUTRO_FADE_S = 0.7                 # the picture leaves on the closing fade of every video (renderer.OUTRO_FADE_S; the watermark's envelope and the closing card count on it)
SOURCE_URL_S = 3600                # how long a signed link to the original is good for (one chunk takes well under a minute)
CHUNK_TIMEOUT_S = int(os.environ.get("RECORDING_CHUNK_TIMEOUT_S", "540"))   # under the render function's 10 minutes
AUDIO_TIMEOUT_S = int(os.environ.get("RECORDING_AUDIO_TIMEOUT_S", "270"))   # under the audio function's 5 minutes

# How the picture is fitted to the frame: the rule own clips follow today (common/vidup.placement_rule, lifted here because common/vidup imports the whole account layer).
MAX_UPSCALE = 1.5      # never enlarged more than this
MAX_CROP_LOSS = 0.03   # R459 (owner rule "never crop", 1 Dec 2026): by default the recording fills the frame only when it has the frame's shape (at most 3 % lost); else it is shown whole over a blurred copy of itself. It was 0.35. A crop the person ASKED for (framing "fill") is unchanged
FIT_BOX = (0.90, 0.94)  # the share of the frame a picture shown whole may take (scenes/viz_scenes._contained_image)
FIT_DARKEN = 0.45       # the blurred copy behind it is darkened to this (same place)

# Captions
APPEAR_LEAD_S = 0.08    # a caption page starts to appear this long before its first word (scenes/captions._active_page)
PAGE_HOLD_S = 0.35      # a page stays this long after its last word when nothing follows
PAGE_FADE_S = 0.12      # and leaves over this long (the engine's captions never had to leave: a scene change removed them)
MIN_PAGE_S = 0.7        # a page of a cue without word times is shown at least this long when the cue allows it
MAX_LINES = 2           # lines of a page on every shape (today's limit on 9:16; long cues are split in time)
MIN_SHRINK = 0.8        # a page is split in time before its type would go under this share of the normal size (today's own floor is 34 design px, 59 % on 9:16)
WRAP_SLACK = 0.97       # pages are fitted to a slightly narrower line than the drawer uses, so a draft (no supersampling) wraps the same way

_LIB_KEY = re.compile(r"^v/([A-Za-z0-9-]{1,64})/(?:[0-9a-f]{16}/original\.(?:mp4|mov|webm)|[0-9a-f]{16}\.mp4)$")   # a library original (lv/library_source.KEY)
_CTRL = re.compile(r"[\x00-\x1f\x7f​-‏ - ﻿]")


class RecordingError(ValueError):
    """A recording plan or timeline that cannot be rendered (bad source, empty spine)."""


def is_recording(doc: Any) -> bool:
    """A plan or a timeline of a recording-led video."""
    return isinstance(doc, dict) and doc.get("kind") == KIND


# ============================================================================= sources
def media_bucket() -> str:
    return os.environ.get("MEDIA_BUCKET", "")


def source_ref(src: Dict[str, Any], video_id: str = "", user_id: str = "") -> Tuple[str, str]:
    """(bucket, key) of a source, checked: the timeline is data we wrote, but a path is never trusted. Allowed: a library original (`v/<user>/<id>/original.<ext>` in MEDIA_BUCKET,
    the person's own prefix when `user_id` is known) and a file under the video's own working prefix in the assets bucket."""
    from . import awsio

    s3 = src.get("s3") if isinstance(src.get("s3"), dict) else {}
    bucket, key = str(s3.get("bucket") or ""), str(s3.get("key") or "")
    if not bucket or not key or ".." in key or key.startswith("/"):
        raise RecordingError("recording source without a valid place")
    m = _LIB_KEY.match(key)
    if media_bucket() and bucket == media_bucket() and m and (not user_id or m.group(1) == user_id):
        return bucket, key
    if video_id and bucket == awsio.bucket() and key.startswith(awsio.prefix(video_id)):
        return bucket, key
    raise RecordingError("recording source outside the allowed places")


def source_url(src: Dict[str, Any], video_id: str = "", user_id: str = "") -> str:
    """A signed link ffmpeg reads the original through (ranged requests; made with the function's own role)."""
    from . import awsio

    bucket, key = source_ref(src, video_id, user_id)
    return awsio.presign(key, bkt=bucket, expires=SOURCE_URL_S)


def source_local(src: Dict[str, Any], video_id: str = "", user_id: str = "") -> str:
    """Where ffmpeg reads the checked original in a function whose ffmpeg cannot look a host name up (the arm64 render functions): a copy in /tmp when the file is small enough, else an
    address on 127.0.0.1 behind which Python does ranged S3 reads (engine/recording_source.py). Read with the function's own role, like every other object."""
    from . import awsio, recording_source

    bucket, key = source_ref(src, video_id, user_id)
    got = recording_source.open_source(awsio.s3(), bucket, key)
    log.info("RECORDING_SOURCE how=%s mb=%.1f", got["how"], got["bytes"] / 1048576.0)
    return str(got["src"])


def is_url(src: Any) -> bool:
    return str(src).startswith("https://")


def _ca_file() -> Optional[str]:
    """The layer's static ffmpeg does not know where root certificates are: the bundle that ships with botocore is handed to it (the long-video package does the same, lv/media.py)."""
    env = os.environ.get("RECORDING_CA_FILE")
    if env and os.path.exists(env):
        return env
    try:
        import botocore

        p = os.path.join(os.path.dirname(botocore.__file__), "cacert.pem")
        return p if os.path.exists(p) else None
    except Exception:   # noqa: BLE001
        return None


def input_args(src: str) -> List[str]:
    """What goes in front of `-i <src>`: for a signed link, https only, a network timeout and the certificate bundle; for the window on 127.0.0.1 (recording_source.RangeServer), plain
    http only and the same timeout; nothing for a local file."""
    if is_loopback(src):
        return ["-protocol_whitelist", "http,tcp", "-rw_timeout", "30000000"]
    if not is_url(src):
        return []
    ca = _ca_file()
    return ["-protocol_whitelist", "https,tcp,tls,crypto", "-rw_timeout", "30000000", *(["-ca_file", ca] if ca else [])]


_STREAM = re.compile(r"Stream #\S+.*?Video:\s*[A-Za-z0-9_]+[^,]*,\s*([a-z0-9]+)\s*(?:\(([^)]*)\))?")
_NAMES = ("bt709", "bt470bg", "smpte170m", "bt2020nc", "bt2020c", "bt2020", "smpte2084", "arib-std-b67", "smpte240m", "bt470m", "gbr", "fcc", "ycgco", "iec61966-2-1", "smpte432", "unknown")


def parse_color(text: str) -> Dict[str, Any]:
    """{pix_fmt, range, matrix, primaries, transfer} of the first video stream, from the text `ffmpeg -i` prints (`yuv420p10le(tv, bt2020nc/bt2020/smpte2084, progressive)`).
    A part the text does not name is absent."""
    line = next((ln for ln in text.splitlines() if "Video:" in ln and "Stream #" in ln), "")
    m = _STREAM.search(line)
    if not m:
        return {}
    out: Dict[str, Any] = {"pix_fmt": m.group(1)}
    for part in [p.strip() for p in (m.group(2) or "").split(",")]:
        if part in ("tv", "pc"):
            out["range"] = part
        elif "/" in part:
            bits = part.split("/")
            if len(bits) == 3:
                out["matrix"], out["primaries"], out["transfer"] = bits
        elif part in _NAMES:   # one name: the three are the same
            out["matrix"] = out["primaries"] = out["transfer"] = part
    return out


def probe(src: str, timeout: int = 25) -> Optional[Dict[str, Any]]:
    """The facts of a source ffmpeg itself reports (the layer has no ffprobe): {w, h (as shown, after rotation), rotation, fps, duration, has_audio, color: parse_color}. None when it
    cannot be read: the caller then keeps the facts the plan carries. Never raises."""
    try:
        from common import ffmpeg_tools

        proc = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-nostdin", *input_args(src), "-i", src], capture_output=True, timeout=timeout)
        text = proc.stderr.decode("utf-8", "replace")
        facts = ffmpeg_tools.parse_ffmpeg_text(text)
        v = facts.get("video")
        if not v or not v.get("w") or not v.get("h"):
            return None
        return {"w": int(v["w"]), "h": int(v["h"]), "rotation": int(v.get("rotation") or 0), "fps": float(v.get("fps") or 0.0), "duration": float(facts.get("duration") or 0.0),
                "has_audio": bool(facts.get("audio")), "color": parse_color(text)}
    except Exception as e:   # noqa: BLE001
        log.warning("RECORDING_PROBE_FAILED %s: %s", type(e).__name__, redact(e)[:300])   # never the traceback: a timeout's own text holds the whole command, signed link included
        return None


def color_plan(color: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the picture needs before it is an 8-bit SDR BT.709 frame like every other segment: {"hdr": "pq" | "hlg" | None, "matrix": "bt601" | "bt2020" | None, "full": bool}.
      hdr     HDR10 / HDR10+ (smpte2084) or HLG, also Dolby Vision 8.4 from an iPhone (arib-std-b67): tone-mapped to SDR (`_sdr_chain`);
      matrix  an SDR picture coded with another matrix than BT.709 (many Android phones write BT.601): converted, or its colours would be read wrongly;
      full    full-range values (`pc`): brought to the limited range every other segment has."""
    c = color or {}
    tr = str(c.get("transfer") or "")
    hdr = "pq" if tr == "smpte2084" else "hlg" if tr == "arib-std-b67" else None
    mx = str(c.get("matrix") or "")
    matrix = None if hdr else "bt601" if mx in ("bt470bg", "smpte170m") else "bt2020" if mx.startswith("bt2020") else None
    return {"hdr": hdr, "matrix": matrix, "full": c.get("range") == "pc" or str(c.get("pix_fmt") or "").startswith("yuvj")}


def placement(cw: int, ch: int, fw: int, fh: int) -> str:
    """"fill" (the picture covers the frame, cropped to its shape) or "fit" (the whole picture over a blurred copy of itself): the rule of own clips (common/vidup.placement_rule).
    A picture too small to fill the frame within 1.5x is never blown up: it is shown whole, enlarged at most 1.5x (own clips call this case `card`; a recording has no scene behind it)."""
    if cw <= 0 or ch <= 0:
        return "fill"
    cover = max(fw / cw, fh / ch)
    loss = 1.0 - min((cw / ch) / (fw / fh), (fw / fh) / (cw / ch))
    return "fill" if cover <= MAX_UPSCALE and loss <= MAX_CROP_LOSS else "fit"


MAX_FILL_UPSCALE = 2.0  # a recording the person asked to be CROPPED into the frame (framing "fill", a landscape recording in a 9:16 video) may be enlarged up to this; past it the whole picture is shown over the blurred copy


def framing_for(framing: Optional[str], cw: int, ch: int, fw: int, fh: int) -> str:
    """How a recording fills the frame. `framing` (the plan's, from the typed edit intent): None = the rule above (`placement`); "fit" = the whole picture over a blurred copy of itself; "fill" = a CENTRED
    crop to the shape of the frame, whatever the share lost (the person asked for it), unless that would enlarge the picture more than MAX_FILL_UPSCALE (then it is shown whole, blurred fill)."""
    auto = placement(cw, ch, fw, fh)
    if framing == "fit":
        return "fit"
    if framing == "fill" and cw > 0 and ch > 0 and fw > 0 and fh > 0:
        return "fill" if max(fw / cw, fh / ch) <= MAX_FILL_UPSCALE + 1e-9 else "fit"
    return auto


# ============================================================================= the spine and its time mapping
def clean_sources(plan: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for s in plan.get("sources") or []:
        if not isinstance(s, dict) or not s.get("id"):
            raise RecordingError("recording source without an id")
        s3 = s.get("s3") if isinstance(s.get("s3"), dict) else {}
        out[str(s["id"])] = {"id": str(s["id"]), "s3": {"bucket": str(s3.get("bucket") or ""), "key": str(s3.get("key") or "")}, "duration": float(s.get("duration") or 0.0),
                             "w": int(s.get("w") or 0), "h": int(s.get("h") or 0), "rotation": int(s.get("rotation") or 0), "has_audio": bool(s.get("has_audio", True)),
                             **({"language": str(s["language"])} if s.get("language") else {}), **({"color": dict(s["color"])} if isinstance(s.get("color"), dict) else {})}   # (an old recording.json or plan may carry a `face` key: R354 never reads it, we do not detect or frame on heads)
    if not out:
        raise RecordingError("recording plan without sources")
    return out


def quantize_spine(spine: Sequence[Dict[str, Any]], sources: Dict[str, Dict[str, Any]], fps: int = FPS) -> List[Dict[str, Any]]:
    """The spine on the frame grid: every entry a whole number of frames (rounded DOWN, so nothing past its end is read), output times recomputed from the frame counts, so entries
    are contiguous and the video's frames sum exactly. An entry is clipped to its source's length. -> [{src, src_start, src_end, f0, frames, out_start, out_end}]"""
    out: List[Dict[str, Any]] = []
    f = 0
    for e in spine or []:
        sid = str(e.get("src") or "")
        if sid not in sources:
            raise RecordingError(f"spine entry of an unknown source {sid!r}")
        a, b = max(0.0, float(e["src_start"])), float(e["src_end"])
        length = float(sources[sid].get("duration") or 0.0)
        if length > 0:
            b = min(b, length)
        n = int((b - a) * fps + 1e-6)
        if n < 1:
            continue
        out.append({"src": sid, "src_start": round(a, 6), "src_end": round(a + n / fps, 6), "f0": f, "frames": n, "out_start": round(f / fps, 6), "out_end": round((f + n) / fps, 6)})
        f += n
    if not out:
        raise RecordingError("recording plan with an empty spine")
    return out


def src_time(spine: Sequence[Dict[str, Any]], t_out: float) -> Tuple[str, float]:
    """Output seconds -> (source id, seconds in that source). Before the start: the start; past the end: the end of the last entry."""
    for e in spine:
        if t_out < float(e["out_end"]):
            return str(e["src"]), float(e["src_start"]) + max(0.0, t_out - float(e["out_start"]))
    last = spine[-1]
    return str(last["src"]), float(last["src_end"])


def out_time(spine: Sequence[Dict[str, Any]], src: str, t_src: float) -> Optional[float]:
    """(source id, seconds in that source) -> output seconds, or None when that moment was cut away. A moment kept more than once: its first appearance."""
    for e in spine:
        if str(e["src"]) == src and float(e["src_start"]) <= t_src < float(e["src_end"]):
            return float(e["out_start"]) + (t_src - float(e["src_start"]))
    return None


def retime(t: float, planned: Sequence[Dict[str, Any]], spine: Sequence[Dict[str, Any]]) -> float:
    """An output time written against the plan's own spine (`planned`: its out_start / out_end as the plan half wrote them) on the frame-quantized `spine` this module renders.
    One entry that starts at 0 is the identity; with trims (later slices) every layer follows the cuts without knowing them."""
    if not planned:
        return float(t)
    k = len(planned) - 1
    for i, e in enumerate(planned):
        if t < float(e.get("out_end", 0.0)):
            k = i
            break
    if k >= len(spine):
        return float(spine[-1]["out_end"])
    off = max(0.0, float(t) - float(planned[k].get("out_start", 0.0)))
    return min(float(spine[k]["out_start"]) + off, float(spine[k]["out_end"]) if k < len(spine) - 1 else float(spine[k]["out_end"]) + 1e9)


# ============================================================================= caption pages
def _clean_text(s: Any) -> str:
    return " ".join(_CTRL.sub(" ", str(s or "")).split())


def _measure_canvas() -> Canvas:
    return Canvas(8, 8, ss=2)   # only measures: the size of the final render's supersampling, so pages wrap as they will be drawn


def _layout(cv: Canvas, frame: Frame, text: str) -> Tuple[List[str], float, float]:
    """(lines, type size, line width) exactly as `draw_captions` lays a page out (its own shrink loop included)."""
    cap = frame.caption
    width = (cap["max_w"] - 64 if not frame.landscape else cap["max_w"]) * WRAP_SLACK
    size = float(cap["size"])
    lines = cv.wrap(text, "semibold", size, width)
    while not frame.landscape and len(lines) > cap["max_lines"] and size > 34:
        size -= 2
        lines = cv.wrap(text, "semibold", size, width)
    return lines, size, width


def page_fits(cv: Canvas, frame: Frame, words: Sequence[Sequence[Any]]) -> bool:
    """A page fits when the drawer shows it in at most two lines, not under MIN_SHRINK of the normal size, and no line is wider than the caption box."""
    lines, size, width = _layout(cv, frame, " ".join(str(w[0]) for w in words))
    return len(lines) <= MAX_LINES and size >= float(frame.caption["size"]) * MIN_SHRINK and all(cv.measure(ln, "semibold", size) <= width for ln in lines)


def _split_token(cv: Canvas, frame: Frame, tok: str) -> List[str]:
    """A single word wider than the caption box (a link, a long compound) in pieces that fit: it can never push the box out of the safe area."""
    cap = frame.caption
    width = (cap["max_w"] - 64 if not frame.landscape else cap["max_w"]) * WRAP_SLACK
    size = float(cap["size"])   # the normal size: the drawer makes type smaller only for a third line, never for a wide one
    if cv.measure(tok, "semibold", size) <= width:
        return [tok]
    out, cur = [], ""
    for ch in tok:
        if cur and cv.measure(cur + ch, "semibold", size) > width:
            cut = cur.rfind("-", 0, len(cur) - 1) + 1   # after a hyphen when the piece has one, else where the line is full
            if cut > 1:
                out.append(cur[:cut])
                cur = cur[cut:] + ch
            else:
                out.append(cur)
                cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def _tokens(cv: Canvas, frame: Frame, words: Sequence[Sequence[Any]]) -> List[List[Any]]:
    """Clean [text, t0, t1] tokens: no empty ones, none with a space inside (the drawer pairs tokens and times by position), none wider than the box."""
    out: List[List[Any]] = []
    for w in words:
        text = _clean_text(w[0])
        if not text:
            continue
        t0, t1 = float(w[1]), float(w[2])
        bits = [p for tok in text.split() for p in _split_token(cv, frame, tok)]
        total = sum(len(b) for b in bits) or 1
        a = t0
        for b in bits:
            d = (t1 - t0) * len(b) / total
            out.append([b, round(a, 3), round(a + d, 3)])
            a += d
    return out


def _fit_pages(cv: Canvas, frame: Frame, page: List[List[Any]], max_words: int) -> List[List[List[Any]]]:
    """`page` as pages the drawer shows whole: each fits (`page_fits`) and is one page of the engine's own pagination, so `draw_captions` never pages it again. A page that does not
    fit is filled again word by word: each new page takes as many words as fit, so no page is left with a stray word."""
    if not page:
        return []
    if page_fits(cv, frame, page) or len(page) == 1:
        again = cap_mod.paginate(page, max_words)
        if len(again) <= 1:
            return [page]
        return [q for p in again for q in _fit_pages(cv, frame, list(p), max_words)]
    out: List[List[List[Any]]] = []
    cur: List[List[Any]] = []
    for w in page:
        if cur and not page_fits(cv, frame, cur + [w]):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    for i in range(len(out) - 1, 0, -1):   # a page left with one word (the end of a long one) takes the word before it, when both pages still fit: no page that flashes by
        while len(out[i]) == 1 and len(out[i - 1]) >= 2 and page_fits(cv, frame, [out[i - 1][-1]] + out[i]):
            out[i].insert(0, out[i - 1].pop())
    if len(out) <= 1:   # cannot happen (a page that does not fit has two words or more and each word fits alone); never loop
        return out
    return [q for p in out for q in _fit_pages(cv, frame, p, max_words)]


def caption_pages(captions: Optional[Dict[str, Any]], frame: Frame, duration: float, planned: Sequence[Dict[str, Any]] = (), spine: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The cues of `plan["layers"]["captions"]` as the pages the strip shows: [{t0, t1, words: [[text, start, end], ...]}] in OUTPUT seconds, in order, never overlapping.
      a cue with `words` (the spoken language): pages by the engine's own pagination, each word lit while it is spoken;
      a cue without (a translation): its text in pages that share the cue's time by their length, every word in the plain colour (words do not map across languages).
    A page never has more than two lines and never leaves the caption box: a long cue is split in time."""
    cues = [c for c in ((captions or {}).get("cues") or []) if isinstance(c, dict) and _clean_text(c.get("text"))]
    if not cues:
        return []
    cv = _measure_canvas()
    max_words = int(frame.caption["words"])
    fix = (lambda t: retime(float(t), planned, spine)) if planned and spine else (lambda t: float(t))
    cues = sorted(cues, key=lambda c: float(c.get("t0") or 0.0))
    raw: List[Dict[str, Any]] = []   # pages before their leaving times are settled: {t0, last (end of the last word), end (the cue's end when this is its last page), words}
    for i, c in enumerate(cues):
        c0, c1 = max(0.0, fix(c.get("t0") or 0.0)), min(float(duration), fix(c.get("t1") or 0.0))
        if i + 1 < len(cues):
            c1 = min(c1, max(c0, fix(cues[i + 1].get("t0") or 0.0)))   # cues never overlap: the next one wins
        if c1 - c0 < 0.05 or c0 >= duration:
            continue
        timed = [w for w in (c.get("words") or []) if isinstance(w, (list, tuple)) and len(w) >= 3] if (captions or {}).get("from") != "translation" else []
        if timed:
            toks = _tokens(cv, frame, [[w[0], min(max(fix(w[1]), c0), c1), min(max(fix(w[2]), c0), c1)] for w in timed])
            pages = [q for p in cap_mod.paginate(toks, max_words) for q in _fit_pages(cv, frame, list(p), max_words)]
            for j, pg in enumerate(pages):
                raw.append({"t0": float(pg[0][1]), "last": float(pg[-1][2]), "end": c1 if j == len(pages) - 1 else float(pg[-1][2]), "words": pg})
            continue
        toks = _tokens(cv, frame, [[t, 0.0, 0.0] for t in _clean_text(c.get("text")).split()])
        pages = [q for p in cap_mod.paginate(toks, max_words) for q in _fit_pages(cv, frame, list(p), max_words)]
        if not pages:
            continue
        weights = [sum(len(str(w[0])) + 1 for w in pg) for pg in pages]
        span, total = c1 - c0, float(sum(weights))
        floor = min(MIN_PAGE_S, span / len(pages))   # every page gets its minimum first; the rest of the cue is shared by length
        a = c0
        for pg, wt in zip(pages, weights):
            d = floor + (span - floor * len(pages)) * wt / total
            # a word of a page without word times is "already spoken" from the page's first frame: its end lies before its start, so the drawer gives it the plain colour at once
            raw.append({"t0": a, "last": a + d, "end": a + d, "words": [[w[0], round(a, 3), round(a - 1.0, 3)] for w in pg], "static": True})
            a += d
    raw.sort(key=lambda p: p["t0"])
    out: List[Dict[str, Any]] = []
    for i, p in enumerate(raw):
        nxt = raw[i + 1]["t0"] - APPEAR_LEAD_S if i + 1 < len(raw) else float("inf")
        t1 = p["end"] if p.get("static") else max(p["last"], p["end"]) + PAGE_HOLD_S
        t1 = min(t1, nxt, float(duration))
        if t1 - p["t0"] < 1.0 / FPS:   # no frame to show it on (two cues on top of each other): nothing shorter is ever dropped
            continue
        out.append({"t0": round(p["t0"], 3), "t1": round(t1, 3), "words": p["words"]})
    return out


# ============================================================================= the timeline of a recording plan
def build_timeline(plan: Dict[str, Any], *, video_id: str, fps: int = FPS, width: int = 1920, height: int = 1080, frame: Optional[Dict[str, Any]] = None,
                   probe_fn: Optional[Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """A recording plan -> its timeline. Same top-level keys as a beat timeline (the later stages read them), `kind: "recording"`, and `recording`: {sources, spine, captions}.
    The scenes are the spine cut into pieces of about CHUNK_S seconds (never across a cut): one scene is one render chunk. `probe_fn(source)` (optional): what ffmpeg itself says about
    a source (`probe`); it corrects the size, rotation and sound flag the plan carries and adds the colour facts (HDR, matrix, range) when the plan has none."""
    from .timeline import plan_watermark

    if not is_recording(plan):
        raise RecordingError("not a recording plan")
    if int(fps) != FPS:
        raise RecordingError("a recording timeline is 30 fps")
    sources = clean_sources(plan)
    for sid, s in sources.items():
        got = probe_fn(s) if probe_fn is not None and not s.get("color") else None
        if got:
            s.update({"w": got["w"], "h": got["h"], "rotation": got["rotation"], "has_audio": bool(got["has_audio"]), "color": got.get("color") or {}})
            if got.get("content"):   # R383: the live rectangle of a clip with flat static padding (engine/padding.py); absent = the whole picture
                s["content"] = got["content"]
            if got.get("duration"):
                s["duration"] = min(s["duration"], float(got["duration"])) if s["duration"] > 0 else float(got["duration"])
            s["probed"] = True
    planned = [e for e in (plan.get("spine") or []) if isinstance(e, dict)]
    spine = quantize_spine(planned, sources, fps)
    total_frames = spine[-1]["f0"] + spine[-1]["frames"]
    duration = total_frames / fps
    fr = Frame.parse((frame or {}).get("aspect"), (frame or {}).get("resolution")) if isinstance(frame, dict) and frame.get("aspect") else Frame.from_size(int(width), int(height))
    chunk_s = CHUNK_S_4K if fr.scale_factor > 1.0 else CHUNK_S
    scenes: List[Dict[str, Any]] = []
    for e in spine:
        src = sources[e["src"]]
        fit = framing_for(plan.get("framing"), src["w"], src["h"], int(width), int(height))
        cp = color_plan(src.get("color"))
        step = max(1, int(round(chunk_s * fps)))
        n = e["frames"]
        cuts = list(range(0, n, step))
        if len(cuts) > 1 and n - cuts[-1] < MIN_TAIL_S * fps:
            cuts.pop()   # the last piece is short: it joins the one before
        for j, a in enumerate(cuts):
            b = cuts[j + 1] if j + 1 < len(cuts) else n
            f0 = e["f0"] + a
            scenes.append({
                "id": f"rec{len(scenes) + 1:04d}", "type": SCENE_TYPE, "start": round(f0 / fps, 6), "duration": round((b - a) / fps, 6),
                "props": {"src": e["src"], "src_start": round(e["src_start"] + a / fps, 6), "frames": b - a, "fit": fit, **({"hdr": cp["hdr"]} if cp["hdr"] else {}),
                          **({"matrix": cp["matrix"]} if cp["matrix"] else {}), **({"full": True} if cp["full"] else {})},
                "words": [], "audio_key": None, "silent": True, "narration_offset": 0.0, "cues": [], "transition": "none",
            })
    layers = plan.get("layers") if isinstance(plan.get("layers"), dict) else {}
    caps = layers.get("captions") if isinstance(layers.get("captions"), dict) else None
    pages = caption_pages(caps, fr, duration, planned, spine)
    from . import recording_split   # R337 hook: a plan with a split layout (the recording on one side, a sketchboard on the other): geometry, boards, the captions under the panel
    split = recording_split.attach_timeline(plan, sources, int(width), int(height), duration, planned, spine, caps)
    if split:
        pages = split["pages"]
    wm = plan_watermark(plan, scenes, duration, split_geo=(split.get("view") or {}).get("geo") if split else None)   # the mark is a final layer (engine/final_stage.py): the timeline only carries the option through (R512: with the zones of a split layout)
    return {
        "music": None,   # slice 1: no music under a person's own voice (plan["layers"]["music"] is for a later slice)
        "version": 2, "kind": KIND, "video_id": video_id, "fps": fps, "width": int(width), "height": int(height),
        "theme": plan.get("theme", "midnight"), "mood": plan.get("mood", "calm"),
        "captions": bool(pages),
        "language": str(plan.get("language") or (caps or {}).get("language") or "en"),
        "sync": {"items": 0, "anchored": 0, "aligned_beats": 0},
        "duration": round(duration, 6), "intro_s": 0.0, "outro_s": 0.0,
        "scenes": scenes, "chapters": [], "title": plan.get("title", ""),
        "recording": {"sources": sources, "spine": spine,
                      "captions": {"language": str((caps or {}).get("language") or ""), "from": str((caps or {}).get("from") or ""), "pages": pages},
                      **({"dub": layers["dub"]} if isinstance(layers.get("dub"), dict) else {})},   # R365: the second voice (sound only: no picture chunk reads it, so no chunk hash changes)
        **({"note": str(plan["note"])} if plan.get("note") else {}),
        **({"watermark": wm} if wm else {}),
        **({"brand": br} if (br := _brand_card(plan, scenes)) else {}),   # docs/BRAND_KIT.md: a recording-led video takes the closing card from the brand (its picture is the creator's own recording: no brand colours or face are drawn over it)
        **({"split": split["view"]} if split else {}),   # R337 hook
        **({"motion_style": "dynamic"} if pop_captions(plan, pages, split) else {}),   # R530: the dynamic style on a recording-led video = pop captions only (absent for calm: every calm hash unchanged)
    }


def pop_captions(plan: Dict[str, Any], pages: Sequence[Dict[str, Any]], split: Any = None) -> bool:
    """R530: whether a recording-led plan gets the dynamic style's pop captions: Dynamic asked (and motion not reduced), captions on, no split layout (its caption column keeps the
    calm drawer). The picture, the sound and the cuts are never touched."""
    return plan.get("motion_style") == "dynamic" and not plan.get("reduced_motion") and bool(pages) and not split


def _pages_in(pages: Sequence[Dict[str, Any]], a: float, b: float) -> List[Dict[str, Any]]:
    """The pages that can be visible in [a, b) (a page starts to appear APPEAR_LEAD_S before its first word)."""
    return [p for p in pages if float(p["t0"]) - APPEAR_LEAD_S < b and float(p["t1"]) > a]


def chunk_plan(timeline: Dict[str, Any], draft: bool = False) -> List[Dict[str, Any]]:
    """The render chunks of a recording timeline: one per scene, in the shape `timeline.chunk_plan` gives ({k, lo, hi, frames, hash, draft}). The hash names the chunk by its content
    (the source, where it starts, how it is fitted, the caption pages over it, the look, whether it ends the video): position in the video is not part of it."""
    scenes = timeline["scenes"]
    rec = timeline.get("recording") or {}
    pages = (rec.get("captions") or {}).get("pages") or []
    out: List[Dict[str, Any]] = []
    for i, sc in enumerate(scenes):
        if sc.get("type") != SCENE_TYPE:
            raise RecordingError("a recording timeline holds recording scenes only (slice 1)")
        a, d = float(sc["start"]), float(sc["duration"])
        src = (rec.get("sources") or {}).get(sc["props"]["src"]) or {}
        over = [{"t0": round(float(p["t0"]) - a, 3), "t1": round(float(p["t1"]) - a, 3), "words": [[w[0], round(float(w[1]) - a, 3), round(float(w[2]) - a, 3)] for w in p["words"]]}
                for p in _pages_in(pages, a, a + d)]
        from . import recording_finish   # R326 hook: the chunk's grade and overlays are part of its identity (a key only when there is one: every other hash is unchanged)
        fin_view = recording_finish.timeline_view(timeline, a, d, sc["props"].get("src"))
        from . import recording_split   # R337 hook: the split layout (geometry, boards, panel crop) is part of the chunk's identity (a key only when there is one)
        split_view = recording_split.timeline_view(timeline, a, d, sc["props"].get("src"))
        h = hashlib.sha256(json.dumps({
            **({"finish": fin_view} if fin_view else {}), **({"split": split_view} if split_view else {}), **({"soften": rec["soften"]} if isinstance(rec.get("soften"), dict) and rec["soften"].get("on") is True and not draft else {}), "v": RECORDING_VERSION, "kind": KIND, "fps": int(timeline["fps"]), "w": timeline["width"], "h": timeline["height"], "theme": timeline.get("theme"), "draft": draft,
            "frame": {k: (timeline.get("frame") or {}).get(k) for k in ("aspect", "resolution")},
            "src": src.get("s3"), "props": sc["props"], "pages": over, "outro": i == len(scenes) - 1,
            **({"pop": 1} if timeline.get("motion_style") == "dynamic" and over else {}),   # R530: pop captions (a key only for a dynamic recording-led video)
        }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
        out.append({"k": i, "lo": i, "hi": i + 1, "frames": int(sc["props"]["frames"]), "hash": h, "draft": draft})
    return out


def _finish_view(timeline: Dict[str, Any], a: float, d: float, sc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from . import recording_finish   # R326 hook

    return recording_finish.timeline_view(timeline, a, d, sc["props"].get("src"))


def _brand_card(plan: Dict[str, Any], scenes: Any) -> Any:
    from .timeline import plan_brand

    return plan_brand(plan, [])


def chunk_timeline(timeline: Dict[str, Any], lo: int, hi: int) -> Dict[str, Any]:
    """What one recording chunk needs, self-contained: the scene, its source, the caption pages over it (in video time) and where the chunk sits in the video."""
    scenes = timeline["scenes"]
    if hi != lo + 1:
        raise RecordingError("a recording chunk is one scene")
    sc = scenes[lo]
    rec = timeline.get("recording") or {}
    a, d = float(sc["start"]), float(sc["duration"])
    from . import recording_split   # R337 hook
    return {
        "kind": KIND, "video_id": timeline.get("video_id"), "fps": timeline["fps"], "width": timeline["width"], "height": timeline["height"], "theme": timeline.get("theme", "midnight"),
        "captions": timeline.get("captions", True), "language": timeline.get("language", "en"), "scenes": [{**sc, "start": 0.0}], "lead": None,
        "t0": a, "outro": hi == len(scenes), "duration": d, "total": float(timeline["duration"]),
        "recording": {"sources": {sc["props"]["src"]: (rec.get("sources") or {}).get(sc["props"]["src"])}, "captions": {"pages": _pages_in((rec.get("captions") or {}).get("pages") or [], a, a + d)},
                      **({"soften": rec["soften"]} if isinstance(rec.get("soften"), dict) and rec["soften"].get("on") is True else {})},   # R392
        **({"frame": timeline["frame"]} if timeline.get("frame") else {}),
        **({"motion_style": "dynamic"} if timeline.get("motion_style") == "dynamic" else {}),   # R530: pop captions (CaptionStrip)
        **({"finish": fin_view} if (fin_view := _finish_view(timeline, a, d, sc)) else {}),   # R326 hook
        **({"split": split_view} if (split_view := recording_split.timeline_view(timeline, a, d, sc["props"].get("src"))) else {}),   # R337 hook
    }


def scene_source(tl: Dict[str, Any], scene: Dict[str, Any]) -> Dict[str, Any]:
    src = ((tl.get("recording") or {}).get("sources") or {}).get((scene.get("props") or {}).get("src"))
    if not isinstance(src, dict):
        raise RecordingError("recording scene without its source")
    return src


# ============================================================================= the caption strip
def _frame_of(tl: Dict[str, Any]) -> Frame:
    fr = tl.get("frame")
    return Frame.parse(fr.get("aspect"), fr.get("resolution")) if isinstance(fr, dict) and fr.get("aspect") else Frame.from_size(int(tl.get("width", 1920)), int(tl.get("height", 1080)))


def _even(v: float) -> int:
    return int(round(v)) // 2 * 2


class CaptionStrip:
    """Transparent frames of the caption band for one chunk, at the output size, drawn by `draw_captions` itself.

    The band is the part of the frame a caption can touch (its box at two lines, the 14 px it rises while it appears, a margin), across the whole width. `frame_bytes(n)` is the RGBA
    picture for frame `n` of the chunk; consecutive frames with the same caption state share one drawing (a state changes when a page appears, a word lights up, a page leaves).
    """

    def __init__(self, tl: Dict[str, Any], pages: Sequence[Dict[str, Any]], out_size: Tuple[int, int], *, t0: float = 0.0, draft: bool = False, frame: Optional[Frame] = None,
                 pop: Optional[bool] = None):
        self.frame = frame or _frame_of(tl)   # R337: a split layout's caption column is its own frame (engine/recording_split.caption_frame)
        self.fps = int(tl.get("fps") or FPS)
        self.theme = get_theme(tl.get("theme", "midnight"))
        self.t0 = float(t0)
        self.pages = [p for p in pages if p.get("words")]
        self.starts = [float(p["t0"]) for p in self.pages]
        # R530 (dynamic motion v2): a recording-led video in the dynamic style gets ONLY its captions changed: the bold pop captions of every other dynamic video
        # (engine/dynamic_render.pop_caption_layer), page by page, for pages in a Latin script (any other script keeps this calm drawer). Never for the split layout's column.
        # A calm timeline never sets `motion_style`, so `self.popped` is empty and nothing below changes: the calm strip is byte for byte what it was (no dynamic module imported).
        if pop is None:
            pop = tl.get("motion_style") == "dynamic" and not tl.get("reduced_motion") and frame is None
        self.popped: Dict[int, List[Dict[str, Any]]] = {}
        if pop:
            from . import dynamic_render as dr
            for i, p in enumerate(self.pages):
                if dr.latin(" ".join(str(w[0]) for w in p["words"])):
                    self.popped[i] = pop_chunks(p)
        fr, cap = self.frame, self.frame.caption
        pad_y = cap_mod.PAD_Y if fr.landscape else 20
        box_h = MAX_LINES * cap["size"] * 1.32 + 2 * pad_y
        # design rows [top, bottom): multiples of 12, so the band lands on even pixel rows at every output size (720p = 2/3, draft = 1/2, 4K = 2)
        self.top = int(math.floor((cap["bottom"] - box_h - 6) / 12.0)) * 12
        if self.popped:   # the pop captions' box is taller (engine/dynamic_render.caption_box): the band reaches it
            from . import dynamic_render as dr
            self.top = min(self.top, int(math.floor((cap["bottom"] - float(cap["size"]) * dr.CAPTION_SCALE * 2.3 - 6) / 12.0)) * 12)
        bottom = min(fr.H, int(math.ceil((cap["bottom"] + 14 + 4) / 12.0)) * 12)
        self.band_h = bottom - self.top
        self.band_frame = dataclasses.replace(fr, caption_bottom=int(cap["bottom"] - self.top))   # the same drawer, on a canvas that is only the band
        scale = out_size[0] / float(fr.W)
        self.w = int(out_size[0])
        self.h = max(2, _even(self.band_h * scale))
        self.y = max(0, min(_even(self.top * scale), int(out_size[1]) - self.h))
        self.x = 0
        self.ss = 1 if draft else (4 if fr.scale_factor > 1.0 else 2)   # as the frame renderer supersamples
        self.blank = bytes(self.w * self.h * 4)
        self._cache: Dict[Any, bytes] = {}
        self.drawn = 0
        cap_mod._pages_cache.clear()   # the drawer caches its pagination by the identity of the word list: lists of an earlier chunk must never answer for these

    # ----- which state a time is in
    def _page(self, t: float) -> Optional[int]:
        chosen = None
        for i, p in enumerate(self.pages):
            if t >= float(p["t0"]) - APPEAR_LEAD_S:
                chosen = i
            else:
                break
        if chosen is None or t >= float(self.pages[chosen]["t1"]):
            return None
        return chosen

    def state(self, t: float) -> Optional[Tuple[Any, ...]]:
        """What the band shows at video time `t`: None (nothing), else (page, how far it has appeared, the state of each word, how far it has left)."""
        i = self._page(t)
        if i is None:
            return None
        p = self.pages[i]
        if i in self.popped:   # R530: (page, chunk, how long it has been up: per frame while the spring moves, then one state, how far the page has left)
            cur = None
            for j, c in enumerate(self.popped[i]):
                if c["t0"] - 0.04 <= t < c["t1"]:
                    cur = j
            if cur is None:
                return None
            since = t - (self.popped[i][cur]["t0"] - 0.04)
            nxt = float(self.pages[i + 1]["t0"]) - APPEAR_LEAD_S if i + 1 < len(self.pages) else float("inf")
            leave = 1.0 if nxt - float(p["t1"]) < 0.05 else round(max(0.0, min(1.0, (float(p["t1"]) - t) / PAGE_FADE_S)), 3)
            if leave <= 0:
                return None
            return ("pop", i, cur, round(since, 3) if since < POP_SETTLE_S else -1.0, leave)
        appear = round(ease_out_cubic(progress(t, float(p["t0"]) - APPEAR_LEAD_S, 0.18)), 4)
        words = tuple(2 if t >= float(w[2]) else 1 if t >= float(w[1]) else 0 for w in p["words"])
        nxt = float(self.pages[i + 1]["t0"]) - APPEAR_LEAD_S if i + 1 < len(self.pages) else float("inf")
        leave = 1.0 if nxt - float(p["t1"]) < 0.05 else round(max(0.0, min(1.0, (float(p["t1"]) - t) / PAGE_FADE_S)), 3)   # a page that hands over to the next one does not fade
        if appear <= 0 or leave <= 0:
            return None
        return (i, appear, words, leave)

    # ----- drawing
    def _draw(self, i: int, t: float, white: bool) -> np.ndarray:
        cv = Canvas(self.frame.W, self.band_h, ss=self.ss)
        if white:
            cv.im.paste((255, 255, 255), (0, 0, cv.im.width, cv.im.height))
        cap_mod.draw_captions(cv, self.theme, self.pages[i]["words"], t, self.band_frame)
        if self.ss == 1:
            im = cv.im if (cv.im.width, cv.im.height) == (self.w, self.h) else cv.im.resize((self.w, self.h), Image.BILINEAR)
        elif self.frame.scale_factor > 1.0:
            im = cv.to_rgb((self.w, self.h))
        else:
            im = cv.to_rgb()
            if im.size != (self.w, self.h):
                im = im.resize((self.w, self.h), Image.LANCZOS)
        return np.asarray(im, dtype=np.int16)

    def rgba(self, t: float) -> Optional[np.ndarray]:
        """The band at video time `t` as an (h, w, 4) uint8 array with straight alpha, or None when it is empty. The caption code draws on an opaque canvas, so the page is drawn on
        black and on white: alpha = 1 - (white - black), colour = black / alpha."""
        st = self.state(t)
        if st is None:
            return None
        if st[0] == "pop":
            return self._pop_rgba(st)
        k, w = self._draw(st[0], t, False), self._draw(st[0], t, True)
        self.drawn += 1
        alpha = np.clip(255 - (w - k).mean(axis=2), 0, 255)
        if st[3] < 1.0:
            alpha = alpha * st[3]
        a = np.maximum(alpha, 1.0)[..., None]
        rgb = np.clip(k.astype(np.float32) * 255.0 / a, 0, 255)
        out = np.empty((self.h, self.w, 4), dtype=np.uint8)
        out[..., :3] = rgb.astype(np.uint8)
        out[..., 3] = np.rint(alpha).astype(np.uint8)
        return out

    def _pop_rgba(self, st: Tuple[Any, ...]) -> np.ndarray:
        """R530: the pop caption of state `st` on a transparent band (straight alpha), drawn by the dynamic style's own caption code at the output scale."""
        from . import dynamic_render as dr
        _, i, j, since, leave = st
        c = self.popped[i][j]
        band = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        out = dr.pop_caption_layer(c, POP_SETTLE_S if since < 0 else since, self.frame, self.w / float(self.frame.W),
                                   emphatic=dr.key_index(c["tokens"]) != len(c["tokens"]) - 1 or len(c["tokens"]) == 1)
        if out is not None:
            layer, (x, y) = out
            bx, by = int(x - self.x), int(y - self.y)
            cx, cy = max(0, -bx), max(0, -by)   # (never needed: the band reaches the pop box; kept so a rounding pixel can not raise)
            if cx or cy:
                layer = layer.crop((cx, cy, layer.width, layer.height))
            band.alpha_composite(layer, (bx + cx, by + cy))
        arr = np.asarray(band, dtype=np.uint8).copy()
        if leave < 1.0:
            arr[..., 3] = np.rint(arr[..., 3].astype(np.float32) * float(leave)).astype(np.uint8)
        return arr

    def frame_bytes(self, n: int) -> bytes:
        """Frame `n` of the chunk (video time t0 + n / fps) as raw RGBA bytes."""
        t = self.t0 + n / float(self.fps)
        st = self.state(t)
        if st is None:
            return self.blank
        got = self._cache.get(st)
        if got is None:
            arr = self.rgba(t)
            got = arr.tobytes() if arr is not None else self.blank
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[st] = got
        return got

    def frames(self, n_frames: int, first: int = 0) -> Iterator[bytes]:
        for n in range(first, first + n_frames):
            yield self.frame_bytes(n)

    def any_visible(self, n_frames: int, first: int = 0) -> bool:
        return any(self.state(self.t0 + n / float(self.fps)) is not None for n in range(first, first + n_frames))


POP_SETTLE_S = 0.6   # R530: after this long the pop caption's spring and tilt have settled (one drawing for the rest of the chunk of words)


def pop_chunks(page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """R530: one caption page (video seconds) -> the dynamic style's chunks of one to three words (engine/dynamic_render.chunk_words), each ending no later than the page.
    A function of the page alone, so every render chunk that shows the page cuts it the same way (chunk frames equal whole-video frames)."""
    from . import dynamic_render as dr
    out = []
    for c in dr.chunk_words([list(w) for w in page["words"]]):
        c = dict(c, t1=min(float(c["t1"]), float(page["t1"])))
        if c["t1"] > c["t0"] - 0.04:
            out.append(c)
    return out


# ============================================================================= the ffmpeg command of one chunk
@lru_cache(maxsize=1)
def reference_tags() -> Dict[str, str]:
    """The colour tags a segment of the Python frame renderer carries, read from THIS ffmpeg: two tiny frames go through `media.encode_segment` and the stream line is parsed.
    A recording segment sets exactly these (`setparams`) before the same encoder, so both kinds carry the same SPS whatever the build's defaults are. A build that leaves the tags
    unset (7.1 does) gives `unknown` everywhere; so does any failure here."""
    tags = {"range": "unknown", "colorspace": "unknown", "color_primaries": "unknown", "color_trc": "unknown"}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "ref.ts")
            media.encode_segment(iter([bytes(64 * 64 * 3)] * 2), p, width=64, height=64, fps=FPS, start_time=0.0, gop=60)
            text = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-nostdin", "-i", p], capture_output=True, timeout=30).stderr.decode("utf-8", "replace")
        c = parse_color(text)
        if c.get("range"):
            tags["range"] = c["range"]
        for mine, theirs in (("colorspace", "matrix"), ("color_primaries", "primaries"), ("color_trc", "transfer")):
            if c.get(theirs) and c[theirs] != "unknown":
                tags[mine] = c[theirs]
    except Exception:   # noqa: BLE001
        log.warning("RECORDING_REFERENCE_TAGS_FAILED", exc_info=True)
    return tags


def _sdr_chain(hdr: Optional[str]) -> str:
    """HDR -> SDR BT.709, after the picture is already at its output size (float maths on 2 million pixels, not 8): linear light, BT.709 primaries, Hable tone curve, 8-bit limited
    range. zscale (libzimg) and tonemap are in the layer's ffmpeg (johnvansickle 7.0.2: --enable-libzimg)."""
    trc = "smpte2084" if hdr == "pq" else "arib-std-b67"
    # the frames are labelled first with what the plan knows (a file whose stream carries only part of its colour description would leave zscale with "no path between colorspaces")
    return (f",setparams=color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc:range=tv,zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def _scale_opts(props: Dict[str, Any]) -> str:
    """The colour side of a scale: full range to limited, and BT.601 / BT.2020 SDR to BT.709 (in the same pass as the resize)."""
    if props.get("hdr"):
        return ""
    o = ":out_range=tv" + (":in_range=pc" if props.get("full") else "")
    if props.get("matrix") in ("bt601", "bt2020"):
        o += f":in_color_matrix={props['matrix']}:out_color_matrix=bt709"
    return o


def picture_graph(props: Dict[str, Any], out_w: int, out_h: int, fps: int = FPS, label: str = "pic", flags: str = "lanczos") -> str:
    """The filter graph from the source ([0:v], rotation already applied by ffmpeg) to the full output frame `[label]`: constant frame rate first (a 60 fps source is halved before
    anything is scaled), then the fit."""
    tail = _sdr_chain(props.get("hdr")) if props.get("hdr") else ""
    opts = _scale_opts(props)
    head = f"[0:v]fps={fps}:start_time=0"
    if props.get("fit") != "fit":
        return f"{head},scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags={flags}{opts},crop={out_w}:{out_h}{tail}[{label}]"
    bw, bh = _even(out_w / 4.0), _even(out_h / 4.0)
    box_w, box_h = _even(out_w * FIT_BOX[0]), _even(out_h * FIT_BOX[1])
    sigma = max(1.0, 28.0 * out_w / 1920.0 / 4.0)
    dark = f"lutyuv=y='16+(val-16)*{FIT_DARKEN}':u='128+(val-128)*{FIT_DARKEN}':v='128+(val-128)*{FIT_DARKEN}'"
    return (f"{head},split=2[rfg][rbg];"
            f"[rbg]scale={bw}:{bh}:force_original_aspect_ratio=increase:flags=bilinear{opts},crop={bw}:{bh}{tail},gblur=sigma={sigma:.2f}:steps=2,scale={out_w}:{out_h}:flags=bilinear,format=yuv420p,{dark}[bg];"
            f"[rfg]scale=w='min({box_w},iw*{MAX_UPSCALE})':h='min({box_h},ih*{MAX_UPSCALE})':force_original_aspect_ratio=decrease:force_divisible_by=2:flags={flags}{opts}{tail},format=yuv420p[fg];"
            f"[bg][fg]overlay=x='(W-w)/2':y='(H-h)/2':format=yuv420[{label}]")


def video_graph(props: Dict[str, Any], out_w: int, out_h: int, *, seconds: float, strip: Optional[Tuple[int, int]] = None, fade_at: Optional[float] = None,
                tags: Optional[Dict[str, str]] = None, fps: int = FPS, finish: Any = None) -> str:
    """The whole graph of a chunk, ending in `[v]`: the picture; held on its last frame if the source ends early (the chunk always has its planned frames); the colour tags and
    the pixel shape of every other segment (`reference_tags`: the picture's own values are already BT.709 limited range, only the labels change); the caption strip (`strip` = its
    (x, y) in the frame, input 1); the closing fade (`fade_at` seconds into the chunk, the last chunk only).
    The tags are set BEFORE the strip is laid on: the strip's RGB then becomes YUV exactly as the frames of the Python renderer do (same converter, same untagged target), so a caption has
    the same colours in both kinds of segment. (An explicit `scale=out_color_matrix=...` on the strip cost 13 CPU seconds per 300 frames, measured; the plain format change costs nothing.)"""
    tags = tags or reference_tags()
    g = [picture_graph(props, out_w, out_h, fps, "pic")]
    pic = "pic"
    if finish is not None and finish.grade:   # R326 hook: the grade (engine/recording_finish.py), on the fitted picture, before the colour tags are set
        g.append(f"[pic]{finish.grade}[graded]")
        pic = "graded"
    g += [f"[{pic}]tpad=stop_mode=clone:stop_duration={seconds + 1.0:.3f},setsar=0,setparams=range={tags['range']}:color_primaries={tags['color_primaries']}:color_trc={tags['color_trc']}:colorspace={tags['colorspace']}[held]"]
    cur = "held"
    if finish is not None and (finish.items or finish.cutaways):   # R326 hook (R333: and the cutaway pictures): overlay text (lower third, title, callout) under the captions; its inputs follow the caption strip's
        more, cur = finish.overlay_graph(cur, 2 if strip is not None else 1)
        g += more
    if strip is not None:
        g.append("[1:v]format=yuva420p[cap]")
        g.append(f"[{cur}][cap]overlay=x={int(strip[0])}:y={int(strip[1])}:format=yuv420:eof_action=pass[capd]")
        cur = "capd"
    if fade_at is not None:
        g.append(f"[{cur}]fade=t=out:st={max(0.0, fade_at):.3f}:d={OUTRO_FADE_S}[faded]")
        cur = "faded"
    g.append(f"[{cur}]format=yuv420p[v]")
    return ";".join(g)


def segment_command(src: str, out_path: str, props: Dict[str, Any], out_size: Tuple[int, int], *, draft: bool = False, strip: Optional[Tuple[int, int, int, int]] = None,
                    fade_at: Optional[float] = None, tags: Optional[Dict[str, str]] = None, fps: int = FPS, finish: Any = None) -> List[str]:
    """The ONE ffmpeg command of a recording chunk: seek in the original, `frames` frames at 30 fps through `video_graph`, encoded with `media.segment_encoder_args` (the arguments of
    every other segment, from `media.encode_settings` for this size). `strip` = (x, y, w, h) of the caption band, fed as raw RGBA frames on stdin."""
    n = int(props["frames"])
    enc = media.encode_settings(out_size[0], out_size[1], draft)
    cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *([] if strip is not None else ["-nostdin"]), *input_args(src), "-ss", f"{float(props['src_start']):.6f}", "-i", src]
    if strip is not None:
        cmd += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{int(strip[2])}x{int(strip[3])}", "-r", str(fps), "-i", "pipe:0"]
    if finish is not None:   # R326 hook: the overlay images are inputs after the caption strip's
        cmd += finish.inputs
    cmd += ["-filter_complex", video_graph(props, out_size[0], out_size[1], seconds=n / float(fps), strip=(strip[0], strip[1]) if strip else None, fade_at=fade_at, tags=tags, fps=fps, finish=finish),
            "-map", "[v]", "-an", "-sn", "-dn", "-frames:v", str(n),
            *media.segment_encoder_args(gop=fps * 2, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"], start_time=0.0), out_path]
    return cmd


def _run(cmd: Sequence[str], frames: Optional[Iterator[bytes]] = None, timeout: int = CHUNK_TIMEOUT_S, what: str = "recording segment") -> None:
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(list(cmd), stdin=subprocess.PIPE if frames is not None else subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        try:
            if frames is not None:
                assert proc.stdin is not None
                try:
                    for fr in frames:
                        proc.stdin.write(fr)
                    proc.stdin.close()
                except (BrokenPipeError, OSError):   # ffmpeg stopped reading: it has every frame it wanted, or it failed (the return code says which)
                    pass
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise RuntimeError(f"ffmpeg {what} ran past {timeout} s")
        finally:
            if proc.poll() is None:
                proc.kill()
        if rc != 0:
            err.seek(0)
            raise RuntimeError(f"ffmpeg {what} failed: {excerpt(err.read().decode('utf-8', 'replace'))}")


def out_size_of(tl: Dict[str, Any], draft: bool = False) -> Tuple[int, int]:
    from .renderer import output_size

    return output_size(tl, draft)


def render_chunk(ct: Dict[str, Any], f0: int, f1: int, out_path: str, *, source: str, draft: bool = False) -> Dict[str, Any]:
    """One recording chunk (`chunk_timeline`) -> an MPEG-TS segment whose timestamps start at 0, joinable with every other segment by stream copy. `source`: where ffmpeg reads the
    original (a signed link; a local path in tests). Frames [f0, f1) of the chunk (always the whole chunk today)."""
    if ct.get("split"):   # R337 hook: the split layout draws its own chunk (engine/recording_split.render_chunk)
        from . import recording_split
        return recording_split.render_chunk(ct, f0, f1, out_path, source=source, draft=draft)
    sc = ct["scenes"][0]
    props = dict(sc["props"])
    n_all = int(props["frames"])
    f0, f1 = max(0, int(f0)), min(int(f1), n_all)
    if f1 <= f0:
        raise RecordingError("empty frame range")
    fps = int(ct.get("fps") or FPS)
    if (f0, f1) != (0, n_all):   # a piece of a chunk: seek further in, fewer frames
        props.update({"src_start": float(props["src_start"]) + f0 / float(fps), "frames": f1 - f0})
    size = out_size_of(ct, draft)
    pages = ((ct.get("recording") or {}).get("captions") or {}).get("pages") or []
    t0 = float(ct.get("t0") or 0.0) + f0 / float(fps)
    strip = CaptionStrip(ct, pages, size, t0=t0, draft=draft) if pages else None
    if strip is not None and not strip.any_visible(f1 - f0):
        strip = None
    fade_at = None
    if ct.get("outro"):   # the closing fade of the video: the last OUTRO_FADE_S of the last chunk
        fade_at = (n_all - f0) / float(fps) - OUTRO_FADE_S
        if fade_at >= (f1 - f0) / float(fps):
            fade_at = None
    from . import recording_finish   # R326 hook: grade and overlay text of this chunk (None when it has neither)
    from . import soften   # R392 hook: "Soften skin" (a softened copy of this span replaces the original as the picture's source; fail-soft: the plain recording)
    with recording_finish.chunk_finish(ct, size, fps, f0, f1 - f0) as fin, tempfile.TemporaryDirectory() as stmp:
        sof = soften.prepare(ct, props, source, f1 - f0, fps, stmp, None, draft)
        src_in, props_in = (sof["source"], sof["props"]) if sof and sof.get("source") else (source, props)
        cmd = segment_command(src_in, out_path, props_in, size, draft=draft, strip=(strip.x, strip.y, strip.w, strip.h) if strip else None, fade_at=fade_at, fps=fps, finish=fin)
        _run(cmd, strip.frames(f1 - f0) if strip else None)
    return {"frames": f1 - f0, **({"caption_states": strip.drawn} if strip else {}), **((sof or {}).get("info") or {})}


# ============================================================================= the cover
def cover_time(tl: Dict[str, Any]) -> float:
    """The moment of the recording the cover shows: a second and a half in (a phone's first frames are often the hand leaving the button), never past a quarter of a short one."""
    return max(0.0, min(1.5, float(tl["duration"]) * 0.25))


def cover_art(tl: Dict[str, Any], source: str, timeout: int = 60) -> Image.Image:
    """A frame of the recording at the video's own size and fit (RGB): the art of the cover and of the share card."""
    sc = tl["scenes"][0]
    props = dict(sc["props"])
    w, h = int(tl["width"]), int(tl["height"])
    t = cover_time(tl)
    cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *input_args(source), "-ss", f"{float(props['src_start']) + t:.3f}", "-i", source,
           "-filter_complex", picture_graph(props, w, h, int(tl.get("fps") or FPS), "pic") + ";[pic]scale=in_color_matrix=bt709:in_range=tv,format=rgb24[v]", "-map", "[v]", "-an", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"ffmpeg cover frame ran past {timeout} s") from None   # the timeout's own text holds the whole command
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"ffmpeg cover frame failed: {excerpt(proc.stderr.decode('utf-8', 'replace'), 0, 400)}")
    return Image.open(io.BytesIO(proc.stdout)).convert("RGB")


def build_cover(tl: Dict[str, Any], source: str) -> Dict[str, Any]:
    """The cover pictures of a recording-led video (engine/cover.py's design over a frame of the recording): {"og": jpeg, "own": jpeg, ...}."""
    from . import cover

    art = cover_art(tl, source)
    return cover.build_from_art(art, str(tl.get("title") or ""), aspect=cover.aspect_of(tl), theme=str(tl.get("theme") or "midnight"), layout="scrim")


# ============================================================================= the sound
def audio_graph(spine: Sequence[Dict[str, Any]], src_id: str, duration: float) -> str:
    """The cut of ONE source's sound along the spine, as a filter graph from [0:a] to [cut]: every entry of that source is trimmed out and placed at its output time, in one pass over
    the source. One entry (slice 1) is one continuous piece: nothing is faded or joined inside it. Stereo, 44.1 kHz, exactly `duration` seconds."""
    mine = [e for e in spine if str(e["src"]) == src_id]
    fmt = f"aresample={media.MIX_SAMPLE_RATE}:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo"
    if not mine:
        raise RecordingError("no spine entry for this source")
    if len(mine) == 1:
        e = mine[0]
        d = float(e["out_end"]) - float(e["out_start"])
        delay = int(round(float(e["out_start"]) * 1000))
        return (f"[0:a]{fmt},atrim=start={float(e['src_start']):.6f}:end={float(e['src_end']):.6f},asetpts=PTS-STARTPTS,apad=whole_dur={d:.6f},atrim=duration={d:.6f}"
                + (f",adelay={delay}:all=1,asetpts=N/SR/TB" if delay > 0 else "") + f",apad=whole_dur={duration:.6f},atrim=duration={duration:.6f}[cut]")   # (R326: after an adelay the timestamps are put back on the sample count: without it this ffmpeg (7.1) pads by its own clock and the piece lands at the start; a source whose only piece starts later than 0, i.e. the 2nd recording of a joined video)
    parts = [f"[0:a]{fmt},asplit={len(mine)}" + "".join(f"[s{i}]" for i in range(len(mine)))]
    for i, e in enumerate(mine):
        d = float(e["out_end"]) - float(e["out_start"])
        f = min(0.02, d / 4)   # a cut inside speech clicks without a few milliseconds of fade (the long-video cut uses 0.1 s; the spine of slice 1 has no cut at all)
        parts.append(f"[s{i}]atrim=start={float(e['src_start']):.6f}:end={float(e['src_end']):.6f},asetpts=PTS-STARTPTS,apad=whole_dur={d:.6f},atrim=duration={d:.6f},"
                     f"afade=t=in:st=0:d={f:.3f},afade=t=out:st={max(0.0, d - f):.3f}:d={f:.3f},adelay={int(round(float(e['out_start']) * 1000))}:all=1[p{i}]")
    parts.append("".join(f"[p{i}]" for i in range(len(mine))) + f"amix=inputs={len(mine)}:duration=longest:normalize=0,apad=whole_dur={duration:.6f},atrim=duration={duration:.6f}[cut]")
    return ";".join(parts)


def _ff(cmd: Sequence[str], timeout: int, what: str) -> str:
    try:
        proc = subprocess.run(list(cmd), capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"ffmpeg {what} ran past {timeout} s") from None   # the timeout's own text holds the whole command (a signed link in the audio step)
    text = proc.stderr.decode("utf-8", "replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg {what} failed: {excerpt(text, 0, 600)}")
    return text


def measure_loudness(wav: str, lufs: float, timeout: int = 120) -> Optional[Dict[str, Any]]:
    """The first pass of the levelling: what the loudness filter measures on the whole cut ({input_i, input_tp, input_lra, input_thresh, target_offset}); None when it cannot be
    read or the cut is (nearly) silent: a recording with no voice is not turned up until its room noise is loud."""
    try:
        text = _ff([media.ffmpeg_bin(), "-hide_banner", "-nostdin", "-i", wav, "-af", f"loudnorm=I={lufs:g}:TP={media.LOUDNESS_TP:g}:LRA={media.LOUDNESS_LRA:g}:print_format=json", "-f", "null", "-"],
                   timeout, "loudness measure")
        blob = text[text.rindex("{"): text.rindex("}") + 1]
        m = json.loads(blob)
        vals = {k: float(m[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
        if not all(math.isfinite(v) for v in vals.values()):
            return None
        return vals
    except Exception as e:   # noqa: BLE001
        log.warning("RECORDING_LOUDNESS_MEASURE_FAILED %s: %s", type(e).__name__, redact(e)[:300])
        return None


SILENT_LUFS = -50.0   # a cut quieter than this has no voice to level


MUSIC_RATIO, MUSIC_THRESHOLD, MUSIC_ATTACK_MS, MUSIC_RELEASE_MS = 2.0, 0.03, 20, 450   # R333: the bed ducks under the person's voice by a sidechain keyed on the voice itself (the voice is already levelled, so the depth is predictable)


def music_graph(duration: float, gain_db: float, fade_in: float, fade_out: float) -> str:
    """The mix of a levelled voice (input 0) and a music bed (input 1): the bed at `gain_db`, faded in and out, ducked while the voice speaks, added under the voice (never over it), peaks limited."""
    fo = max(0.0, duration - fade_out)
    return (f"[0:a]aresample={media.MIX_SAMPLE_RATE},aformat=channel_layouts=stereo,asplit=2[v][vk];"
            f"[1:a]aresample={media.MIX_SAMPLE_RATE},aformat=channel_layouts=stereo,volume={gain_db:.2f}dB,apad=whole_dur={duration:.3f},atrim=0:{duration:.3f},afade=t=in:d={fade_in:.2f},afade=t=out:st={fo:.3f}:d={fade_out:.2f}[m];"
            f"[m][vk]sidechaincompress=threshold={MUSIC_THRESHOLD}:ratio={MUSIC_RATIO}:attack={MUSIC_ATTACK_MS}:release={MUSIC_RELEASE_MS}:makeup=1[md];"
            f"[v][md]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95,atrim=0:{duration:.3f}[out]")


def mix_music(voice_wav: str, music_wav: str, music: Dict[str, Any], duration: float, lufs: float, out_path: str, aac: Sequence[str]) -> Dict[str, Any]:
    """The bed's loudness is set from the voice's: it sits `level_db` under the voice WHILE the voice speaks (the duck), and `duck_db` louder in the pauses. Skipped for a video under 8 s."""
    level, duck = float(music.get("level_db", -22)), float(music.get("duck_db", 8))
    idle_lufs = lufs + level + duck                     # the bed's integrated loudness before the duck (voice at `lufs`)
    m = measure_loudness(music_wav, idle_lufs)
    if not m or m["input_i"] <= SILENT_LUFS:
        return {"music": "skipped_unreadable"}
    gain = idle_lufs - m["input_i"]
    fi, fo = min(float(music.get("fade_in_s", 1.5)), duration / 4), min(float(music.get("fade_out_s", 2.0)), duration / 4)
    stage = out_path + ".mix.wav"   # the bed adds energy to the levelled voice (about +0.5 to +1 LU): the finished mix is measured and levelled once more, so the video lands on `lufs`
    try:
        _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", voice_wav, "-i", music_wav, "-filter_complex", music_graph(duration, gain, fi, fo), "-map", "[out]", "-c:a", "pcm_s16le", stage], 300, "recording music mix")
        media.level_to_target(stage, out_path, lufs)
    finally:
        try:
            os.unlink(stage)
        except OSError:
            pass
    return {"music": "mixed", "music_gain_db": round(gain, 2), "music_idle_lufs": round(idle_lufs, 1)}


def make_audio(tl: Dict[str, Any], out_path: str, *, source_of: Callable[[Dict[str, Any]], str], lufs: Optional[float] = None, tmp: Optional[str] = None, music_wav: Optional[str] = None,
               music: Optional[Dict[str, Any]] = None, dub: Optional[Dict[str, Any]] = None, voice_polish: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The sound of a recording-led video -> AAC (44.1 kHz stereo, 192 kbit/s: the final mix's own format). One continuous cut of the source along the spine, then the final mix's
    levelling (same loudness target and true peak, `media.loudness_filter`) applied as ONE constant gain when the measured numbers allow it, the same limiter, and nothing else: no
    narration, no music, no ducking, no fade where two render chunks meet. A source without sound gives silence of the right length. `source_of(source)` -> where ffmpeg reads it."""
    from . import pipeline

    lufs = pipeline.TARGET_LUFS if lufs is None else float(lufs)
    rec = tl.get("recording") or {}
    spine, sources = rec.get("spine") or [], rec.get("sources") or {}
    voice_polish = voice_polish if voice_polish is not None else rec.get("voice_polish")   # R378
    duration = float(tl["duration"])
    own = tmp is None
    work = tempfile.mkdtemp(prefix="recaud_") if own else tmp
    info: Dict[str, Any] = {"duration": duration, "sources": 0, "levelled": "none"}
    try:
        cuts: List[str] = []
        for sid in dict.fromkeys(str(e["src"]) for e in spine):
            src = sources.get(sid) or {}
            if not src.get("has_audio", True):
                continue
            wav = os.path.join(work, f"cut_{len(cuts)}.wav")
            where = source_of(src)
            try:
                _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *input_args(where), "-i", where, "-vn", "-sn", "-dn",
                     "-filter_complex", audio_graph(spine, sid, duration), "-map", "[cut]", "-c:a", "pcm_s16le", wav], AUDIO_TIMEOUT_S, "recording audio cut")
            except RuntimeError as e:
                if "matches no streams" in str(e) or "does not contain any stream" in str(e):   # the plan said sound, the file has none: silence, not a lost video
                    log.warning("RECORDING_AUDIO_MISSING source=%s", sid)
                    continue
                raise
            cuts.append(wav)
        info["sources"] = len(cuts)
        aac = ["-c:a", "aac", "-b:a", media.MIX_BITRATE, "-ar", str(media.MIX_SAMPLE_RATE), "-ac", "2"]
        if not cuts:
            _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "lavfi", "-t", f"{duration:.6f}", "-i", f"anullsrc=r={media.MIX_SAMPLE_RATE}:cl=stereo", *aac, out_path],
                120, "recording silence")
            return info
        mixed = cuts[0]
        if len(cuts) > 1:   # several sources (later slices): their placed cuts are summed; they never overlap in time
            mixed = os.path.join(work, "cut_all.wav")
            _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", *[x for c in cuts for x in ("-i", c)], "-filter_complex",
                 "".join(f"[{i}:a]" for i in range(len(cuts))) + f"amix=inputs={len(cuts)}:duration=longest:normalize=0[a]", "-map", "[a]", "-c:a", "pcm_s16le", mixed], 180, "recording audio sum")
        vp_limit = 0.95
        if isinstance(voice_polish, dict) and voice_polish.get("on") is True:   # R378: "Polish my voice": the person's own sound is cleaned and evened BEFORE the levelling below (engine/voice_polish.py): one pass over the whole cut, so there is one gain and no step where chunks meet; any trouble = the unpolished cut and a reason
            from . import voice_polish as vp
            polished, got = vp.polish_or_none(mixed, os.path.join(work, "polished.wav"), duration, media.ffmpeg_bin())
            info.update(got)
            if polished:
                mixed = polished
                vp_limit = vp.PEAK_LIMIT
        measured = measure_loudness(mixed, lufs)
        chain: List[str] = []
        edge = min(0.03, duration / 4)
        chain.append(f"afade=t=in:st=0:d={edge:.3f},afade=t=out:st={max(0.0, duration - 0.25):.3f}:d=0.25")   # the two ends of the whole video only (no click into the closing card)
        if measured and measured["input_i"] > SILENT_LUFS:
            chain.append(media.loudness_filter(lufs, measured))
            info["levelled"] = "linear"
            info["input_lufs"] = round(measured["input_i"], 1)
        elif measured is None:
            chain.append(media.loudness_filter(lufs))   # no measurement: the one-pass filter of every other video
            info["levelled"] = "one_pass"
        else:
            info["input_lufs"] = round(measured["input_i"], 1)
        chain.append(f"alimiter=limit={vp_limit:g}" + (":level=disabled" if vp_limit != 0.95 else "") + f",atrim=0:{duration:.3f}")   # (R378: a polished voice is limited at -1.7 dBFS WITHOUT the filter's auto level, which would bring the peak back up to full scale; every other video keeps the filter exactly as it was)
        dub_on = bool(dub and dub.get("wav") and info["levelled"] != "none")   # R365: the second voice (a track already placed on the timeline: engine/recording_dub), mixed over the levelled original, which is ducked under it
        music_on = bool(music_wav and music and duration >= 8.0 and info["levelled"] != "none")
        if dub_on or music_on:   # R333: the voice is levelled first; the bed is added under it and the voice is not touched again (R365: the new voice is added first, the bed goes under both)
            voice = os.path.join(work, "voice_levelled.wav")
            _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", mixed, "-af", ",".join(chain), "-c:a", "pcm_s16le", voice], 240, "recording audio level")
            if dub_on:
                from . import recording_dub
                dubbed = os.path.join(work, "voice_dub.wav")
                try:
                    recording_dub.mix(voice, str(dub["wav"]), dub.get("items") or [], duration, dubbed, media.ffmpeg_bin(), keep_original=dub.get("keep_original", True) is not False)
                    voice = dubbed
                    info["dub"] = "mixed"
                except RuntimeError as e:   # the person's own voice rather than a lost video; the caller returns the dub's credits
                    log.warning("RECORDING_DUB_MIX_FAILED %s", redact(e)[:300])
                    info["dub"] = "failed"
            if music_on:
                try:
                    got = mix_music(voice, music_wav, music, duration, lufs, out_path, aac)
                except RuntimeError as e:   # no bed rather than a lost video
                    log.warning("RECORDING_MUSIC_FAILED %s", redact(e)[:300])
                    got = {"music": "failed"}
                info.update(got)
                if got.get("music") == "mixed":
                    return info
            if info.get("dub") == "mixed":   # the new voice without a bed (none asked, or it failed): the mix is levelled to the target once more and encoded
                media.level_to_target(voice, out_path, lufs)
                return info
        _ff([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", mixed, "-af", ",".join(chain), *aac, out_path], 240, "recording audio level")
        return info
    finally:
        if own:
            import shutil

            shutil.rmtree(work, ignore_errors=True)


# ============================================================================= a self check on the real function (no source in S3, nothing paid)
def selftest(seconds: float = 4.0, src_size: Tuple[int, int] = (1080, 1920), out: Tuple[str, str] = ("9:16", "1080p")) -> Dict[str, Any]:
    """Proves, on the ffmpeg of THIS function, what the recording path counts on: the filters and decoders it needs, that a recording segment carries the same SPS and PPS as a segment of
    the Python frame renderer, that the two join by stream copy, and how long a frame takes. Makes its own small test source in /tmp (a test pattern and a tone, H.264 and, when the
    build can encode it, 10-bit HEVC tagged HDR10): `{"op": "recording_selftest"}` to a render chunk function.
    `window`: the same chunk read through the address on 127.0.0.1 a large original is served on (engine/recording_source.py; the test source has its index at the END of the file, so
    ffmpeg must seek), with no S3 behind it: it must give the very same segment. `ffmpeg_dns`: whether THIS ffmpeg can look a host name up (information only: the render path no longer
    needs it; the arm64 functions say false, which is what broke the first live render)."""
    import time

    ff = media.ffmpeg_bin()
    res: Dict[str, Any] = {"ffmpeg": subprocess.run([ff, "-version"], capture_output=True, text=True).stdout.splitlines()[0][:80]}
    filters = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    decoders = subprocess.run([ff, "-hide_banner", "-decoders"], capture_output=True, text=True).stdout
    encoders = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    res["has"] = {**{n: f" {n} " in filters for n in ("zscale", "tonemap", "overlay", "gblur", "tpad", "setparams", "loudnorm", "lutyuv", "fps")},
                  "decode_hevc": " hevc " in decoders, "decode_h264": " h264 " in decoders, "libx264": "libx264" in encoders, "libx265": "libx265" in encoders}
    res["tags"] = reference_tags()
    frame = Frame.parse(*out)
    plan = {"kind": KIND, "title": "Self test", "theme": "midnight", "frame": {"aspect": frame.aspect, "resolution": frame.resolution},
            "sources": [{"id": "R1", "s3": {"bucket": "-", "key": "-"}, "duration": seconds, "w": src_size[0], "h": src_size[1], "rotation": 0, "has_audio": True}],
            "spine": [{"src": "R1", "src_start": 0.0, "src_end": seconds, "out_start": 0.0, "out_end": seconds}],
            "layers": {"captions": {"language": "en", "from": "translation", "cues": [{"t0": 0.2, "t1": seconds - 0.4, "text": "A neutral line of test words for the caption strip."}]}}}
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "src.mp4")
        _ff([ff, "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "lavfi", "-i", f"testsrc2=s={src_size[0]}x{src_size[1]}:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=f=330:d={seconds}",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", src], 120, "selftest source")
        tl = build_timeline(plan, video_id="selftest", width=frame.width, height=frame.height, frame=plan["frame"])
        tl["frame"] = plan["frame"]
        seg, py = os.path.join(tmp, "rec.ts"), os.path.join(tmp, "py.ts")
        t = time.time()
        info = render_chunk(chunk_timeline(tl, 0, 1), 0, int(tl["scenes"][0]["props"]["frames"]), seg, source=src)
        res["recording_ms_per_frame"] = round((time.time() - t) * 1000 / info["frames"], 1)
        res["window"] = _selftest_window(tl, src, seg, tmp)
        res["ffmpeg_dns"] = _selftest_dns()
        res["caption_states"] = info.get("caption_states", 0)
        media.encode_segment(iter([bytes(frame.width * frame.height * 3)] * 30), py, width=frame.width, height=frame.height, fps=FPS, start_time=0.0, gop=60)
        a, b = parameter_sets(seg), parameter_sets(py)
        res["sps_equal"], res["pps_equal"] = bool(a.get(7)) and a.get(7) == b.get(7), bool(a.get(8)) and a.get(8) == b.get(8)
        joined = os.path.join(tmp, "joined.mp4")
        media.mux_final([seg, py], None, joined, fps=FPS)
        res["joined_s"] = round(media.ffprobe_duration(joined), 3)
        res["expected_s"] = round(info["frames"] / FPS + 1.0, 3)
        if res["has"]["libx265"] and res["has"]["zscale"]:
            hdr = os.path.join(tmp, "hdr.mp4")
            try:
                _ff([ff, "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "lavfi", "-i", f"testsrc2=s={src_size[0]}x{src_size[1]}:r=30:d=1", "-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
                     "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc", "-tag:v", "hvc1", hdr], 180, "selftest hdr source")
                got = probe(hdr) or {}
                res["hdr_probe"] = (got.get("color") or {})
                props = {"src_start": 0.0, "frames": 15, "fit": "fill", **{k: v for k, v in color_plan(got.get("color")).items() if v}}
                t = time.time()
                _run(segment_command(hdr, os.path.join(tmp, "hdr.ts"), props, (frame.width, frame.height)))
                res["hdr_ms_per_frame"] = round((time.time() - t) * 1000 / 15, 1)
                res["hdr_sps_equal"] = parameter_sets(os.path.join(tmp, "hdr.ts")).get(7) == b.get(7)
            except Exception as e:   # noqa: BLE001
                res["hdr_error"] = str(e)[:300]
    res["ok"] = bool(res["sps_equal"] and res["pps_equal"] and abs(res["joined_s"] - res["expected_s"]) < 0.05 and res["has"]["decode_hevc"] and res["has"]["overlay"] and res["window"].get("ok"))
    return res


def _selftest_window(tl: Dict[str, Any], src: str, seg: str, tmp: str) -> Dict[str, Any]:
    """The chunk of the self check once more, read through the window on 127.0.0.1 (a local file behind it): {ok, same_segment, bytes read, of how many, ms}. Never raises."""
    import time

    from . import recording_source as rs

    out: Dict[str, Any] = {"ok": False}
    url = ""
    try:
        win = rs.window()
        before, size = win.served, os.path.getsize(src)
        url = win.add(rs.file_reader(src), size)
        seg2 = os.path.join(tmp, "rec_window.ts")
        t = time.time()
        render_chunk(chunk_timeline(tl, 0, 1), 0, int(tl["scenes"][0]["props"]["frames"]), seg2, source=url)
        with open(seg, "rb") as a, open(seg2, "rb") as b:
            same = hashlib.sha256(a.read()).digest() == hashlib.sha256(b.read()).digest()
        out.update({"ok": bool(same), "same_segment": bool(same), "bytes": win.served - before, "of": size, "ms": int((time.time() - t) * 1000), "errors": win.errors})
    except Exception as e:   # noqa: BLE001
        out["error"] = redact(e)[:300]
    finally:
        if url:
            rs.window().remove(url)
    return out


def _selftest_dns(timeout: int = 8) -> Optional[bool]:
    """Can this ffmpeg look a host name up? (The S3 endpoint of the function's own region, nothing signed, nothing read.) None when it could not be told."""
    try:
        host = f"s3.{os.environ.get('AWS_REGION') or 'eu-west-1'}.amazonaws.com"
        proc = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-nostdin", "-protocol_whitelist", "https,tcp,tls,crypto", "-rw_timeout", "5000000", "-i", f"https://{host}/"],
                              capture_output=True, timeout=timeout)
        return b"Failed to resolve hostname" not in proc.stderr
    except Exception:   # noqa: BLE001
        return None


def parameter_sets(ts_path: str) -> Dict[int, bytes]:
    """The first SPS (7) and PPS (8) of a segment's H.264 stream, as bytes: two segments join by stream copy without a decoder noticing when these are equal."""
    raw = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", ts_path, "-c:v", "copy", "-an", "-f", "h264", "-"], capture_output=True, timeout=120).stdout
    out: Dict[int, bytes] = {}
    for part in re.split(b"\x00\x00\x01", raw)[1:]:
        if not part:
            continue
        t = part[0] & 0x1F
        if t in (7, 8) and t not in out:
            out[t] = part.rstrip(b"\x00")
        if len(out) == 2:
            break
    return out
