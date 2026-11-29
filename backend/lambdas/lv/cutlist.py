"""Selection -> validated segments -> cut list -> ffmpeg render of the final cut (deterministic, no model).

validate_selection (design section 6): inside the source, start before end, 2 s minimum, starts and ends snapped to the nearest scene cut or speech boundary within SNAP_S (never cut mid-sentence when a boundary
is near), overlaps merged, total within +-15 % of the target (the lowest-importance segments go first; a single over-long segment is trimmed at its end), at most 40 segments per output minute (else a note).
build_cut_list: pads each segment by PAD_S (clipped to the source, never into the neighbour) and returns the cut list [{src_start, src_end, out_start, out_end}].
render: ONE ffmpeg run from the ORIGINAL file: trim/atrim per segment, 0.1 s audio fade in and out at every cut (no overlap: the video cut stays a hard cut and the audio keeps exact sync, so the output length is
the exact sum of the segments), concat, H.264 CRF 18 at source resolution (long edge capped at 1920), constant frame rate (variable frame rate is normalised), AAC 192k, faststart. The source's audio is padded
with silence if it ends early, so audio and video never drift. A file without audio gives a video-only cut. (Stream copy is not used: the fades and the pads put every cut off the keyframes.)
"""
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from lv import media

SNAP_S = 1.5
MIN_SEGMENT_S = 2.0
TARGET_TOLERANCE = 0.15
MAX_SEGMENTS_PER_MIN = 40
TRIM_SNAP_S = 5.0   # a trimmed end moves to the nearest speech end within this many seconds (a spoken sentence is 5 to 9 s long)
PAD_S = 0.15
AUDIO_FADE_S = 0.10
CRF = 18
MAX_LONG_EDGE = 1920


def _nearest(t: float, cands: Sequence[float], within: float) -> float:
    best = min(cands, key=lambda c: abs(c - t), default=None)
    return best if best is not None and abs(best - t) <= within else t


def validate_selection(segments: Sequence[Dict[str, Any]], duration_s: float, target_s: Optional[float] = None, cuts: Sequence[float] = (), speech: Sequence[Dict[str, Any]] = (), mode: Optional[str] = None) -> Dict[str, Any]:
    """Returns {segments: [{start_s, end_s, importance, reason}], total_s, notes: [...]}. Pure function. `mode` summary/highlights: too long a selection is shortened by trimming every segment (the whole video stays
    covered); other modes drop the least important segments (an extraction keeps the parts that matter whole)."""
    notes: List[str] = []
    starts = sorted(set([float(c) for c in cuts] + [float(s["start"]) for s in speech] + [0.0]))
    ends = sorted(set([float(c) for c in cuts] + [float(s["end"]) for s in speech] + [float(duration_s)]))
    segs: List[Dict[str, Any]] = []
    for s in segments:
        try:
            a, b = float(s["start_s"]), float(s["end_s"])
        except (KeyError, TypeError, ValueError):
            notes.append("dropped a segment without times")
            continue
        a, b = max(0.0, min(a, duration_s)), max(0.0, min(b, duration_s))
        a, b = _nearest(a, starts, SNAP_S), _nearest(b, ends, SNAP_S)
        if b - a < MIN_SEGMENT_S:
            notes.append(f"dropped {a:g}-{b:g}: shorter than {MIN_SEGMENT_S:g} s")
            continue
        segs.append({"start_s": round(a, 2), "end_s": round(b, 2), "importance": max(1, min(5, int(s.get("importance") or 3))), "reason": str(s.get("reason") or "")[:240]})
    segs.sort(key=lambda x: (x["start_s"], x["end_s"]))
    merged: List[Dict[str, Any]] = []
    for s in segs:
        if merged and s["start_s"] <= merged[-1]["end_s"] + 0.3:
            m = merged[-1]
            m["end_s"] = max(m["end_s"], s["end_s"])
            m["importance"] = max(m["importance"], s["importance"])
            m["reason"] = (m["reason"] + "; " + s["reason"]).strip("; ")[:240]
        else:
            merged.append(dict(s))
    total = sum(s["end_s"] - s["start_s"] for s in merged)
    if target_s:
        hi = target_s * (1 + TARGET_TOLERANCE)
        if total > hi and mode in ("summary", "highlights") and len(merged) > 1:
            merged, total = _trim_all(merged, total, target_s, speech)
            notes.append(f"trimmed every segment to fit the target ({target_s:g} s)")
        while total > hi and len(merged) > 1:
            drop = min(range(len(merged)), key=lambda i: (merged[i]["importance"], merged[i]["end_s"] - merged[i]["start_s"], -i))
            notes.append(f"dropped {merged[drop]['start_s']:g}-{merged[drop]['end_s']:g} (importance {merged[drop]['importance']}) to fit the target")
            total -= merged[drop]["end_s"] - merged[drop]["start_s"]
            merged.pop(drop)
        if total > hi and merged:
            keep = max(MIN_SEGMENT_S, hi)
            merged[0]["end_s"] = round(merged[0]["start_s"] + keep, 2)
            notes.append("trimmed the only segment to the target")
        if sum(s["end_s"] - s["start_s"] for s in merged) < target_s * (1 - TARGET_TOLERANCE):
            notes.append(f"selection is {sum(s['end_s'] - s['start_s'] for s in merged):g} s, under the target {target_s:g} s")
    total = sum(s["end_s"] - s["start_s"] for s in merged)
    if merged and len(merged) / max(total / 60.0, 1e-9) > MAX_SEGMENTS_PER_MIN:
        notes.append("more than 40 segments per output minute (a jump-cut machine)")
    return {"segments": merged, "total_s": round(total, 2), "notes": notes}


def _trim_all(segs: List[Dict[str, Any]], total: float, target_s: float, speech: Sequence[Dict[str, Any]]):
    """Every segment keeps its start and loses the same share of its length (at least MIN_SEGMENT_S stays); the new end moves to the nearest speech end within TRIM_SNAP_S, so a sentence is not cut in half."""
    k = target_s / total
    out: List[Dict[str, Any]] = []
    ends = sorted(float(x["end"]) for x in speech)
    for s in segs:
        a, b = s["start_s"], s["end_s"]
        e = a + max(MIN_SEGMENT_S, (b - a) * k)
        if e < b:
            near = [x for x in ends if abs(x - e) <= TRIM_SNAP_S and x - a >= MIN_SEGMENT_S and x <= b]
            e = min(near, key=lambda x: (abs(x - e), x)) if near else e
        out.append({**s, "end_s": round(min(e, b), 2)})
    return out, sum(x["end_s"] - x["start_s"] for x in out)


def build_cut_list(segments: Sequence[Dict[str, Any]], duration_s: float, pad_s: float = PAD_S) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for s in segments:
        a = max(0.0, s["start_s"] - pad_s)
        b = min(duration_s, s["end_s"] + pad_s)
        if out:
            a = max(a, out[-1]["src_end"])   # a pad never reaches into the previous segment
        if b - a <= 0.1:
            continue
        t = out[-1]["out_end"] if out else 0.0
        out.append({"src_start": round(a, 3), "src_end": round(b, 3), "out_start": round(t, 3), "out_end": round(t + (b - a), 3), "reason": s.get("reason", "")})
    return out


def filter_graph(cut_list: Sequence[Dict[str, Any]], has_audio: bool, scale: Optional[str] = None, fps: Optional[float] = None) -> str:
    parts: List[str] = []
    n = len(cut_list)
    for i, c in enumerate(cut_list):
        d = c["src_end"] - c["src_start"]
        v = f"[0:v]trim=start={c['src_start']:.3f}:end={c['src_end']:.3f},setpts=PTS-STARTPTS"
        if fps:
            v += f",fps={fps:g}"
        if scale:
            v += f",{scale}"
        parts.append(v + f"[v{i}]")
        if has_audio:
            f = min(AUDIO_FADE_S, d / 2)
            parts.append(f"[0:a]atrim=start={c['src_start']:.3f}:end={c['src_end']:.3f},asetpts=PTS-STARTPTS,apad=whole_dur={d:.3f},atrim=duration={d:.3f},"
                         f"afade=t=in:st=0:d={f:.3f},afade=t=out:st={max(0.0, d - f):.3f}:d={f:.3f}[a{i}]")
    ins = "".join(f"[v{i}]" + (f"[a{i}]" if has_audio else "") for i in range(n))
    parts.append(f"{ins}concat=n={n}:v=1:a={1 if has_audio else 0}[v]" + ("[a]" if has_audio else ""))
    return ";".join(parts)


def render(src: str, cut_list: Sequence[Dict[str, Any]], out: str, info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not cut_list:
        raise ValueError("empty cut list")
    info = info or media.probe(src)
    has_audio = bool(info.get("has_audio"))
    fps = float(info.get("fps") or 30.0)
    fps_out = float(round(fps)) if (info.get("vfr") or abs(fps - round(fps)) < 0.01) else fps
    long_edge = max(info.get("width") or 0, info.get("height") or 0)
    scale = None
    if long_edge > MAX_LONG_EDGE:
        scale = f"scale='if(gt(iw,ih),{MAX_LONG_EDGE},-2)':'if(gt(iw,ih),-2,{MAX_LONG_EDGE})'"
    graph = filter_graph(cut_list, has_audio, scale, fps_out if info.get("vfr") else None)
    cmd = [media.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", src, "-filter_complex", graph, "-map", "[v]"]
    if has_audio:
        cmd += ["-map", "[a]"]
    cmd += ["-c:v", "libx264", "-crf", str(CRF), "-preset", "medium", "-pix_fmt", "yuv420p", "-r", f"{fps_out:g}"]
    if has_audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd += ["-movflags", "+faststart", out]
    proc = media.run(cmd, timeout=7200)
    if proc.returncode != 0 or not os.path.exists(out):
        raise RuntimeError("render failed: " + proc.stderr.decode("utf-8", "replace")[-300:])
    return check_output(out, cut_list[-1]["out_end"])


def check_output(path: str, expected_s: float) -> Dict[str, Any]:
    proc = media.run([media.ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=60)
    doc = json.loads(proc.stdout.decode("utf-8") or "{}")
    dur = {s["codec_type"]: float(s.get("duration") or 0) for s in doc.get("streams", []) if s.get("codec_type") in ("video", "audio")}
    fmt = float((doc.get("format") or {}).get("duration") or 0)
    sync = abs(dur["video"] - dur["audio"]) if "audio" in dur and "video" in dur else None
    return {"duration_s": round(fmt, 3), "expected_s": round(expected_s, 3), "duration_error_s": round(abs(fmt - expected_s), 3), "video_s": dur.get("video"), "audio_s": dur.get("audio"),
            "av_sync_delta_s": None if sync is None else round(sync, 3), "has_audio": "audio" in dur, "ok": abs(fmt - expected_s) < 0.25 and (sync is None or sync < 0.15)}
