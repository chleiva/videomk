"""ffprobe facts, audio extraction, chunk and window plans. ffmpeg/ffprobe are found the way the rest of the backend finds them (common.vidup_media: FFMPEG_BIN, the layer, PATH)."""
import json
import math
import os
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import vidup_media as VM

CHUNK_S = 600.0        # analysis chunk: 10 source minutes (design section 4)
CHUNK_OVERLAP_S = 2.0  # scene cuts and silences are merged at the joins
WINDOW_S = 1800.0      # one visual model call covers up to 30 minutes
WINDOW_OVERLAP_S = 60.0


def run(cmd: Sequence[str], timeout: int = 600, binary: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(list(cmd), capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)


def ffmpeg() -> str:
    return VM.ffmpeg_bin()


def ffprobe() -> str:
    p = VM.ffprobe_bin()
    if not p:
        raise RuntimeError("ffprobe not found (set FFPROBE_BIN or put it on PATH)")
    return p


def _fraction(s: Any) -> float:
    try:
        a, b = str(s).split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        try:
            return float(s)
        except (TypeError, ValueError):
            return 0.0


_PIX = re.compile(r"Video:\s*[A-Za-z0-9_]+[^,]*,\s*([a-z0-9]+)[(,]")
_FPS_TBR = re.compile(r"([\d.]+)\s*fps,\s*([\d.]+)\s*tbr")


def probe_text(path: str) -> Dict[str, Any]:
    """The same facts when there is NO ffprobe (the Lambda layer carries only the static ffmpeg): parsed from the text of `ffmpeg -i` (common.vidup_media.parse_ffmpeg_text plus pixel format, bit depth and VFR from the stream line)."""
    proc = run([ffmpeg(), "-hide_banner", "-nostdin", "-i", path], timeout=60)
    text = proc.stderr.decode("utf-8", "replace")
    if "Stream #" not in text or "Invalid data found" in text:
        raise ValueError("unreadable: " + text[-200:])
    f = VM.parse_ffmpeg_text(text)
    out: Dict[str, Any] = {"duration_s": float(f["duration"]), "has_audio": f["audio"] is not None, "has_video": f["video"] is not None, "size_bytes": os.path.getsize(path)}
    if f["video"]:
        v = f["video"]
        line = next((ln for ln in text.splitlines() if "Video:" in ln and "Stream #" in ln), "")
        pm = _PIX.search(line)
        pix = pm.group(1) if pm else None
        ft = _FPS_TBR.search(line)
        avg, nominal = (float(ft.group(1)), float(ft.group(2))) if ft else (v["fps"], v["fps"])
        out.update(width=v["w"], height=v["h"], fps=avg or nominal, vfr=bool(avg and nominal and abs(avg - nominal) / nominal > 0.02), codec=v["codec"], pix_fmt=pix,
                   bit_depth=10 if pix and "10" in pix else (12 if pix and "12" in pix else 8), rotation=v["rotation"])
    return out


def probe(path: str) -> Dict[str, Any]:
    """Facts of a local file: duration_s, width, height (after rotation is NOT applied: ffmpeg autorotates on decode, so these are the display size), fps (average), has_audio, vfr (average and nominal rates differ), size_bytes."""
    if not VM.ffprobe_bin():
        return probe_text(path)
    proc = run([ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=60)
    if proc.returncode != 0:
        raise ValueError("unreadable: " + proc.stderr.decode("utf-8", "replace")[-200:])
    doc = json.loads(proc.stdout.decode("utf-8") or "{}")
    streams = doc.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = doc.get("format") or {}
    dur = float(fmt.get("duration") or (v or {}).get("duration") or 0.0)
    out = {"duration_s": dur, "has_audio": a is not None, "has_video": v is not None, "size_bytes": int(fmt.get("size") or os.path.getsize(path))}
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(round(float(sd["rotation"]))) % 360
        rot = rot or int(str((v.get("tags") or {}).get("rotate") or 0) or 0) % 360
        if rot in (90, 270):
            w, h = h, w
        avg, nominal = _fraction(v.get("avg_frame_rate")), _fraction(v.get("r_frame_rate"))
        out.update(width=w, height=h, fps=avg or nominal, vfr=bool(avg and nominal and abs(avg - nominal) / nominal > 0.02), codec=v.get("codec_name"),
                   pix_fmt=v.get("pix_fmt"), bit_depth=int(v.get("bits_per_raw_sample") or (10 if "10" in str(v.get("pix_fmt") or "") else 8)), rotation=rot)
    return out


def extract_audio(src: str, out: str, start: float = 0.0, duration: Optional[float] = None) -> bool:
    """16 kHz mono FLAC (lossless, accepted by every speech service; about 0.4 MB per minute of speech). False when the file has no audio track."""
    cmd = [ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", src]
    if duration:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", out]
    proc = run(cmd, timeout=1800)
    return proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 100


def plan_spans(duration: float, size: float, overlap: float) -> List[Tuple[float, float]]:
    """Consecutive spans of `size` seconds, each (except the first) starting `overlap` seconds early; the last one ends at `duration`. A tail shorter than a fifth of `size` is merged into the previous span."""
    if duration <= 0:
        return []
    spans: List[Tuple[float, float]] = []
    t = 0.0
    while t < duration - 1e-6:
        end = min(duration, t + size)
        if duration - end < size * 0.2:
            end = duration
        spans.append((max(0.0, t - overlap) if t else 0.0, end))
        t = end
    return spans


def chunk_plan(duration: float) -> List[Tuple[float, float]]:
    return plan_spans(duration, CHUNK_S, CHUNK_OVERLAP_S)


def window_plan(duration: float) -> List[Tuple[float, float]]:
    return plan_spans(duration, WINDOW_S, WINDOW_OVERLAP_S)


def mmss(t: float) -> str:
    t = max(0.0, float(t))
    return f"{int(t // 60):02d}:{t % 60:04.1f}"
