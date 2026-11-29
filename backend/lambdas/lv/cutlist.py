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
MIN_OUT_SEGMENT_S = 2.5   # slice 4: no segment of the FINAL selection is shorter (the trim to the target used to leave 2.0 s pieces; a 2 s clip of a speaker reads as a glitch)
EXTEND_SNAP_S = 3.0       # a short segment is extended to the nearest sentence or scene end within this many seconds after the minimum
MERGE_GAP_S = 0.3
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
    merged = lengthen_short(merged, duration_s, starts, ends, notes)
    total = sum(s["end_s"] - s["start_s"] for s in merged)
    if target_s:
        hi = target_s * (1 + TARGET_TOLERANCE)
        if total > hi and mode in ("summary", "highlights") and len(merged) > 1:
            merged, total = _trim_all(merged, total, target_s, speech)
            merged = lengthen_short(merged, duration_s, starts, ends, notes)
            total = sum(s["end_s"] - s["start_s"] for s in merged)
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


def lengthen_short(segs: Sequence[Dict[str, Any]], duration_s: float, starts: Sequence[float], ends: Sequence[float], notes: Optional[List[str]] = None, min_s: Optional[float] = None) -> List[Dict[str, Any]]:
    """Slice 4, deterministic, no model: every segment shorter than `min_s` is made at least that long, never by dropping it (the total never goes down). In this order: (1) its end moves to the nearest sentence or scene end that
    gives the minimum, within EXTEND_SNAP_S of it, when there is room before the next segment; (2) else its end moves to exactly the minimum when there is room; (3) else it is merged with the next segment (the gap is
    too small to keep them apart); (4) else (the last one, no room after it) its start moves back over the room before the previous segment. Pure; segments stay sorted and apart."""
    min_s = MIN_OUT_SEGMENT_S if min_s is None else min_s
    out = [dict(s) for s in sorted(segs, key=lambda x: (x["start_s"], x["end_s"]))]
    i = 0
    while i < len(out):
        s = out[i]
        if s["end_s"] - s["start_s"] >= min_s - 1e-9:
            i += 1
            continue
        a, b = s["start_s"], s["end_s"]
        room_end = (out[i + 1]["start_s"] - MERGE_GAP_S) if i + 1 < len(out) else float(duration_s)
        want = a + min_s
        near = [e for e in ends if want - 1e-9 <= e <= want + EXTEND_SNAP_S and e <= room_end + 1e-9]
        if near:
            s["end_s"] = round(min(near), 2)
        elif want <= room_end + 1e-9:
            s["end_s"] = round(want, 2)
        elif i + 1 < len(out):   # no room: one segment with the next
            n = out.pop(i + 1)
            s["end_s"] = max(s["end_s"], n["end_s"])
            s["importance"] = max(s["importance"], n["importance"])
            s["reason"] = (s["reason"] + "; " + n["reason"]).strip("; ")[:240]
            if notes is not None:
                notes.append(f"merged {a:g}-{b:g} with the next segment: too short and no room to extend")
            continue   # the merged segment is checked again
        else:
            prev_end = out[i - 1]["end_s"] + MERGE_GAP_S if i > 0 else 0.0
            s["start_s"] = round(max(prev_end, b - min_s), 2)
        if notes is not None:
            notes.append(f"lengthened {a:g}-{b:g} to {s['start_s']:g}-{s['end_s']:g} (minimum {min_s:g} s)")
        i += 1
    return out


def _trim_at(segs: List[Dict[str, Any]], k: float, ends: Sequence[float]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for s in segs:
        a, b = s["start_s"], s["end_s"]
        e = a + max(min(MIN_OUT_SEGMENT_S, b - a), (b - a) * k)   # never trimmed below MIN_OUT_SEGMENT_S (a segment that was already shorter keeps its length)
        if e < b:
            near = [x for x in ends if abs(x - e) <= TRIM_SNAP_S and x - a >= MIN_OUT_SEGMENT_S and x <= b]
            e = min(near, key=lambda x: (abs(x - e), x)) if near else e
        out.append({**s, "end_s": round(min(e, b), 2)})
    return out


def _trim_all(segs: List[Dict[str, Any]], total: float, target_s: float, speech: Sequence[Dict[str, Any]]):
    """Every segment keeps its start and keeps the same share k of its length (at least MIN_SEGMENT_S stays); each new end moves to the nearest speech end within TRIM_SNAP_S so a sentence is not cut in half.
    Snapping moves the total up and down by a few seconds, so k is not simply target / total: 60 values of k are tried and the one whose snapped total is closest to the target wins (ties: the longer one). Deterministic."""
    ends = sorted(float(x["end"]) for x in speech)
    best, best_err = None, None
    for i in range(60, 0, -1):
        cand = _trim_at(segs, i / 60.0, ends)
        t = sum(x["end_s"] - x["start_s"] for x in cand)
        err = abs(t - target_s)
        if best is None or err < best_err - 1e-9:
            best, best_err = cand, err
    return best, sum(x["end_s"] - x["start_s"] for x in best)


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
    from common import vidup_media as VM
    if not VM.ffprobe_bin():   # the Lambda layer has no ffprobe: the container duration from `ffmpeg -i` (no per-stream lengths, so no A/V delta)
        f = media.probe_text(path)
        d = float(f["duration_s"])
        return {"duration_s": round(d, 3), "expected_s": round(expected_s, 3), "duration_error_s": round(abs(d - expected_s), 3), "video_s": None, "audio_s": None, "av_sync_delta_s": None,
                "has_audio": bool(f.get("has_audio")), "ok": abs(d - expected_s) < 0.25}
    proc = media.run([media.ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=60)
    doc = json.loads(proc.stdout.decode("utf-8") or "{}")
    dur = {s["codec_type"]: float(s.get("duration") or 0) for s in doc.get("streams", []) if s.get("codec_type") in ("video", "audio")}
    fmt = float((doc.get("format") or {}).get("duration") or 0)
    sync = abs(dur["video"] - dur["audio"]) if "audio" in dur and "video" in dur else None
    return {"duration_s": round(fmt, 3), "expected_s": round(expected_s, 3), "duration_error_s": round(abs(fmt - expected_s), 3), "video_s": dur.get("video"), "audio_s": dur.get("audio"),
            "av_sync_delta_s": None if sync is None else round(sync, 3), "has_audio": "audio" in dur, "ok": abs(fmt - expected_s) < 0.25 and (sync is None or sync < 0.15)}


# ------------------------------------------------------------------------------------------------ segmented render (slice 2)
# `render` above is ONE ffmpeg graph with trim/atrim: it decodes the source from 0 to the end of the LAST segment, so a cut near the end of a 2 h 4K file costs the decode of the whole file (measured: 84 s for a 30 s
# cut from a 3 min 4K HEVC 10-bit file, last segment at 168 s; 4K HEVC decodes at about 2x real time on the Mac: a 2 h source would be an hour). `render_segmented` is the shape of the Step Functions Map: every segment is its own
# ffmpeg run with an input seek (cost = the segment), video only, all with the same encode settings; the audio of the whole cut is ONE cheap audio-only graph (audio decodes at hundreds of times real time); the video segments are joined with
# the concat demuxer (stream copy) and muxed with the audio. Every segment is rounded to a whole number of frames at the output frame rate, and the audio uses the same lengths, so the sum of the parts is exact and picture
# and sound cannot drift apart however many cuts there are.

def render_fps(info: Dict[str, Any]) -> float:
    """The constant frame rate of the cut: the source rate, rounded to a whole number for a variable-rate or near-integer source."""
    fps = float(info.get("fps") or 30.0)
    return float(round(fps)) if (info.get("vfr") or abs(fps - round(fps)) < 0.01) else fps


def quantize_cut_list(cut_list: Sequence[Dict[str, Any]], fps: float) -> List[Dict[str, Any]]:
    """Segment lengths rounded to whole frames (at least 1 frame); out_start/out_end recomputed from them."""
    out: List[Dict[str, Any]] = []
    t = 0.0
    for c in cut_list:
        frames = max(1, int(round((c["src_end"] - c["src_start"]) * fps)))
        d = frames / fps
        out.append({**c, "frames": frames, "dur": d, "out_start": round(t, 6), "out_end": round(t + d, 6)})
        t += d
    return out


def segment_command(src: str, seg: Dict[str, Any], out: str, info: Dict[str, Any], fps: float, threads: Optional[int] = None) -> List[str]:
    long_edge = max(info.get("width") or 0, info.get("height") or 0)
    vf = []
    if long_edge > MAX_LONG_EDGE:
        vf.append(f"scale='if(gt(iw,ih),{MAX_LONG_EDGE},-2)':'if(gt(iw,ih),-2,{MAX_LONG_EDGE})'")
    vf.append(f"fps={fps:g}")
    cmd = [media.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{seg['src_start']:.3f}"] + (["-threads", str(int(threads))] if threads else []) + ["-i", src, "-an", "-vf", ",".join(vf),
           "-frames:v", str(seg["frames"]), "-c:v", "libx264", "-crf", str(CRF), "-preset", "medium", "-pix_fmt", "yuv420p", "-r", f"{fps:g}"] + (["-x264-params", f"threads={int(threads)}"] if threads else []) + [out]
    return cmd


def audio_graph(cut_list: Sequence[Dict[str, Any]], input_index: int = 1) -> str:
    parts = []
    for i, c in enumerate(cut_list):
        d = c["dur"]
        f = min(AUDIO_FADE_S, d / 2)
        parts.append(f"[{input_index}:a]atrim=start={c['src_start']:.3f}:end={c['src_start'] + d:.3f},asetpts=PTS-STARTPTS,apad=whole_dur={d:.6f},atrim=duration={d:.6f},afade=t=in:st=0:d={f:.3f},afade=t=out:st={max(0.0, d - f):.3f}:d={f:.3f}[a{i}]")
    parts.append("".join(f"[a{i}]" for i in range(len(cut_list))) + f"concat=n={len(cut_list)}:v=0:a=1[a]")
    return ";".join(parts)


def join_segments(files: Sequence[str], q: Sequence[Dict[str, Any]], src: str, out: str, workdir: str, info: Dict[str, Any], run: Any = None) -> None:
    """The second half of the segmented render, also the `render_join` step of the Step Functions Map: the video segments (already encoded, in order) are joined by stream copy, and the audio of the whole cut is ONE audio-only
    graph over the source (`q`: the quantized cut list, each with src_start and dur); the two are muxed into `out`. Needs no decoding of the picture."""
    run = run or (lambda cmd: media.run(cmd, timeout=3600))
    has_audio = bool(info.get("has_audio"))
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w") as f:
        f.write("".join(f"file '{p}'\n" for p in files))
    joined = os.path.join(workdir, "video.mp4")
    r = run([media.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    if r.returncode != 0:
        raise RuntimeError("join failed: " + r.stderr.decode("utf-8", "replace")[-300:])
    cmd = [media.ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", joined]
    if has_audio:
        cmd += ["-i", src, "-filter_complex", audio_graph(q), "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    else:
        cmd += ["-c", "copy"]
    cmd += ["-movflags", "+faststart", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError("mux failed: " + r.stderr.decode("utf-8", "replace")[-300:])


def render_segmented(src: str, cut_list: Sequence[Dict[str, Any]], out: str, workdir: str, info: Optional[Dict[str, Any]] = None, threads: Optional[int] = None,
                     run: Any = None) -> Dict[str, Any]:
    """Same result as `render` (same encode settings, 0.1 s audio fades, constant frame rate, long edge capped), built from independent per-segment runs. `run(cmd)` executes one command (default: media.run, one after the other;
    the `lv` stack runs the segment commands as a Map). Files in `workdir` are removed at the end. Returns check_output(...) plus {"segments": n}."""
    if not cut_list:
        raise ValueError("empty cut list")
    info = info or media.probe(src)
    run = run or (lambda cmd: media.run(cmd, timeout=3600))
    has_audio = bool(info.get("has_audio"))
    fps = render_fps(info)
    q = quantize_cut_list(cut_list, fps)
    os.makedirs(workdir, exist_ok=True)
    files: List[str] = []
    try:
        for i, seg in enumerate(q):
            p = os.path.join(workdir, f"seg{i:04d}.mp4")
            r = run(segment_command(src, seg, p, info, fps, threads))
            if r.returncode != 0 or not os.path.exists(p):
                raise RuntimeError(f"segment {i} failed: " + r.stderr.decode("utf-8", "replace")[-300:])
            files.append(p)
        join_segments(files, q, src, out, workdir, info, run)
    finally:
        for p in files + [os.path.join(workdir, "list.txt"), os.path.join(workdir, "video.mp4")]:
            if os.path.exists(p):
                os.remove(p)
    res = check_output(out, q[-1]["out_end"])
    res["segments"] = len(q)
    return res
