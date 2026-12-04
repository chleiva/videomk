"""The watermark per cached render segment, in parallel (docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md).

Why: the decoupled final stage (engine/final_stage.py) draws the lockup over the WHOLE finished master in one ffmpeg pass: it decodes the whole video twice (the brightness probe and the
overlay) and re-encodes every frame. In one Lambda that is about 2 to 2.9 seconds per second of 4K picture (QA 29 Nov: 183 s of 4K took 360 s, 63 s of 4K took 181 s), so a 12-minute 4K video
needs 24 to 35 minutes and the function's limit is 15: it can never finish. The same work, cut per cached segment (about 4 s of 4K or 30 s of HD), runs in as many Lambdas as there are segments:

  1. probe   each master segment -> the brightness under the mark at SAMPLE_FPS (decode only, one Lambda per segment);
  2. plan    one small step joins the samples, works out the ink schedule exactly as the whole-master pass did (final_stage.ink_schedule), stores the plan;
  3. mark    each segment is re-encoded with the lockup drawn on it (same x264 settings, same expressions of the time, shifted by the segment's start): a segment with no visible mark in it
             (presence "moments" between two appearances) is NOT touched at all: no re-encode, no generation loss;
  4. finalize concatenates the marked segments with stream copy, muxes the audio and appends the closing card (the video track is never encoded in that Lambda).

Segments are independent MPEG-TS units that start on an IDR frame and on timestamp 0 (pipeline.render_chunk), so they concatenate with `-c copy` whether they were marked or not. Everything
here is a pure function of the timeline, the spec and the segments: same input, same output, cached by content (the marked key carries a hash of the plan).
"""
import hashlib
import json
import os
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import final_stage as fs
from . import media
from . import watermark as wm_mod
from . import watermark_spec as ws
from .renderer import output_size
from .timeline import GOP_SECONDS

SAMPLE_FPS = fs.SAMPLE_FPS
# a video is cut per segment when its final stage would take about this long or more in one function: seconds of picture x (pixels / 1080p). 4K: 25 s and up; 1080p: 100 s and up.
FANOUT_WORK = float(os.environ.get("MARK_FANOUT_WORK", "100"))
PLAN_VERSION = 1
CARD_S = float(ws.END_CARD_S)   # the closing card's length: the only duration the final stage adds


def fanout_wanted(tl: Dict[str, Any], mode: str = "final") -> bool:
    """Should the watermark of this timeline be drawn per segment (the timeline step stores the answer; the state machine reads it)? Only a final render that has a watermark."""
    if mode == "preview" or os.environ.get("MARK_FANOUT", "1") == "0":
        return False
    try:
        if fs.spec_of(tl) is None:
            return False
        w, h = float(tl.get("width") or 1920), float(tl.get("height") or 1080)
        return float(tl["duration"]) * (w * h / (1920.0 * 1080.0)) >= FANOUT_WORK
    except Exception:   # noqa: BLE001 - a doubt means the proven single pass
        return False


# ----------------------------------------------------------------------------- where the segments are
def spans(tl: Dict[str, Any], mode: str = "final") -> List[Dict[str, Any]]:
    """[{k, s (first frame), n (frames)}] of the render chunks, exactly as the timeline step planned them (the frame counts sum to the video's frames)."""
    from .handlers.timeline_handler import plan_chunks
    _, chunks = plan_chunks(tl, mode)
    out, f = [], 0
    for c in chunks:
        out.append({"k": int(c["k"]), "s": f, "n": int(c["frames"])})
        f += int(c["frames"])
    return out


def tick_frame(k: int, fps: float) -> int:
    """The master frame the brightness sample number `k` (at time k / SAMPLE_FPS) is taken from."""
    return int(k * fps / SAMPLE_FPS + 0.5)


def ticks_in(s: int, n: int, fps: float, total: int) -> List[Tuple[int, int]]:
    """[(tick k, frame index inside the segment)] of the samples whose frame lies in the segment [s, s + n)."""
    out: List[Tuple[int, int]] = []
    k = max(0, int(s * SAMPLE_FPS / fps) - 1)
    while True:
        g = tick_frame(k, fps)
        if g >= min(total, s + n):
            break
        if g >= s:
            out.append((k, g - s))
        k += 1
    return out


# ----------------------------------------------------------------------------- 1. probe
def probe(seg_path: str, rect: Tuple[int, int, int, int], size: Tuple[int, int], span: Dict[str, Any], fps: float, total: int) -> List[List[float]]:
    """The brightness (0..1) under the mark at the samples that fall in this segment: [[tick, mean]]. Decode only; the same crop and scale as the whole-master probe."""
    want = ticks_in(span["s"], span["n"], fps, total)
    if not want:
        return []
    x0, y0 = max(0, rect[0]), max(0, rect[1])
    x1, y1 = min(size[0], rect[2]), min(size[1], rect[3])
    w, h = max(2, (x1 - x0) // 2 * 2), max(2, (y1 - y0) // 2 * 2)
    pick = "+".join(f"eq(n\\,{i})" for _, i in want)
    cmd = [media.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-i", seg_path, "-an", "-vf", f"select='{pick}',crop={w}:{h}:{x0}:{y0},scale=16:8:flags=area,format=gray",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg segment probe failed: {proc.stderr[-400:].decode('utf-8', 'replace')}")
    nb = 16 * 8
    data = proc.stdout
    means = [sum(data[i:i + nb]) / (255.0 * nb) for i in range(0, len(data) - nb + 1, nb)]
    return [[want[j][0], round(means[j], 4)] for j in range(min(len(want), len(means)))]


# ----------------------------------------------------------------------------- 2. plan
def make_plan(tl: Dict[str, Any], probes: Sequence[Dict[str, Any]], image_loader: Any = None, mode: str = "final") -> Dict[str, Any]:
    """The plan every mark step follows: the spec, the ink schedule (from ALL the segments' samples, exactly as one pass over the master would), and per segment whether the mark shows in it."""
    spec = fs.spec_of(tl)
    sp = spans(tl, mode)
    fps = int(tl.get("fps") or 30)
    duration = float(tl["duration"])
    size = output_size(tl, False)
    plan: Dict[str, Any] = {"v": PLAN_VERSION, "spec": spec, "spans": sp, "fps": fps, "duration": duration, "ink": None, "card": False, "visible": [], "mark": bool(spec)}
    if not spec:
        return plan
    art = _art(tl, spec, size, image_loader)
    if art is None:   # a custom logo that cannot be read: no mark and no card, as the single pass does
        plan.update({"mark": False, "spec": None})
        return plan
    plan["card"] = fs.card_wanted(tl, spec)   # the watermark's own closing card, the brand's, or both as one (docs/BRAND_KIT.md)
    if art.layer_ink is not None:
        total = sum(s["n"] for s in sp)
        means: Dict[int, float] = {}
        for p in probes:
            for k, m in expand(p):
                means[k] = m
        n = max(means) + 1 if means else 0
        series = [means.get(k, means.get(k - 1, 0.0)) for k in range(n)]   # a tick nobody sampled repeats its neighbour (cannot happen when every segment was probed)
        start, flips = fs.ink_schedule(series, tl["scenes"], duration)
        plan["ink"] = {"start": start, "flips": [[round(t, 3), v] for t, v in flips]}
        plan["ticks"] = {"have": len(means), "want": len(ticks_in(0, total, fps, total))}
    wins = windows(spec, duration)
    plan["visible"] = [shows(wins, sp_["s"] / fps, (sp_["s"] + sp_["n"]) / fps) for sp_ in sp]
    return plan


def compact(m: List[List[float]]) -> Dict[str, Any]:
    """The samples of one segment as the workflow carries them (the state is limited to 256 KB): {t: first tick, m: [mean x 1000 as integers]}. Ticks inside a segment are consecutive."""
    return {"t": int(m[0][0]) if m else 0, "m": [int(round(v * 1000)) for _, v in m]}


def expand(p: Dict[str, Any]) -> List[Tuple[int, float]]:
    """[(tick, mean)] of one probe answer, in either form: `compact` ({t, m: [ints]}) or the pairs `probe` returns ({m: [[tick, mean]]})."""
    m = p.get("m") or []
    if "t" in p:
        return [(int(p["t"]) + i, float(v) / 1000.0) for i, v in enumerate(m)]
    return [(int(k), float(v)) for k, v in m]


def windows(spec: Dict[str, Any], duration: float) -> Optional[List[Tuple[float, float]]]:
    """The intervals the mark can be above zero in (None: the whole video, presence 'always')."""
    if spec.get("mode") == "videomk" and spec.get("presence") == "moments":
        return [(float(a), float(b)) for a, b in ws.clean_windows(spec.get("windows"))]
    return None


def shows(wins: Optional[List[Tuple[float, float]]], a: float, b: float) -> bool:
    """Is the mark above zero anywhere in [a, b)? (a window's eased fade is zero at both its ends, so a touching edge shows nothing)"""
    if wins is None:
        return True
    return any(wa < b - 1e-6 and wb > a + 1e-6 for wa, wb in wins)


def plan_hash(plan: Dict[str, Any]) -> str:
    keep = {k: plan.get(k) for k in ("v", "spec", "fps", "duration", "ink", "spans")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


def _art(tl: Dict[str, Any], spec: Dict[str, Any], size: Tuple[int, int], image_loader: Any):
    from .frame import Frame
    fr = tl.get("frame")
    frame = Frame.parse(fr.get("aspect"), fr.get("resolution")) if isinstance(fr, dict) and fr.get("aspect") else Frame.from_size(int(tl.get("width", 1920)), int(tl.get("height", 1080)))
    return wm_mod.build(spec, frame, size, bool(tl.get("captions", True)), image_loader)


# ----------------------------------------------------------------------------- 3. mark one segment
_T = re.compile(r"\bT\b")


def shift(expr: str, t0: float) -> str:
    """The expression of the time T of the whole video, as an expression of the time of a stream that starts at `t0` (a segment): T becomes (T+t0)."""
    return _T.sub(f"(T+{t0:.6f})", expr)


def mark_segment(seg_in: str, seg_out: str, tl: Dict[str, Any], plan: Dict[str, Any], span: Dict[str, Any], image_loader: Any, tmp: str, art: Any = None) -> None:
    """One cached master segment -> an MPEG-TS of the same frames with the lockup drawn on them (video re-encoded with the segments' x264 settings, no audio)."""
    spec = plan["spec"]
    fps = int(plan["fps"])
    duration = float(plan["duration"])
    size = output_size(tl, False)
    art = art or _art(tl, spec, size, image_loader)
    t0 = span["s"] / float(fps)
    seg_s = span["n"] / float(fps)
    env = shift(fs.envelope_expr(spec, duration), t0)
    ink = None
    if art.layer_ink is not None and plan.get("ink"):
        ink = shift(fs.ink_expr(int(plan["ink"]["start"]), [(float(t), int(v)) for t, v in plan["ink"]["flips"]]), t0)
    white = os.path.join(tmp, "wm_white.png")
    art.layer.save(white)
    inputs = ["-loop", "1", "-framerate", str(fps), "-t", f"{seg_s + 1:.3f}", "-i", white]
    if ink is not None:
        kp = os.path.join(tmp, "wm_ink.png")
        art.layer_ink.save(kp)
        inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{seg_s + 1:.3f}", "-i", kp]
    graph_path = os.path.join(tmp, "wm_graph.txt")
    with open(graph_path, "w") as fh:
        fh.write(fs._overlay_graph(art, env, ink).replace("[0:v]format=yuv420p[b0]", "[0:v]setpts=PTS-STARTPTS,format=yuv420p[b0]", 1))
    enc = media.encode_settings(size[0], size[1], False)
    gop = fps * GOP_SECONDS
    cmd = [media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", seg_in, *inputs, "-filter_complex_script", graph_path, "-map", "[v]", "-an",
           "-c:v", "libx264", "-preset", enc["preset"], "-crf", str(enc["crf"]), "-pix_fmt", "yuv420p", *enc["extra"],
           "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0", "-bf", "2", "-x264-params", "open-gop=0", "-threads", "0",
           "-output_ts_offset", "0", "-muxdelay", "0", "-muxpreload", "0", "-f", "mpegts", seg_out]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = proc.stderr or ""
        raise RuntimeError(f"ffmpeg segment watermark failed: {err[:300] + ' [...] ' + err[-300:] if len(err) > 700 else err}")


_EPS = 1e-3   # seconds of margin on every "does this part of the expression reach the segment" test: a doubt always means "it does" (a more specific key, never a stale file)


def segment_signature(plan: Dict[str, Any], k: int) -> str:
    """R276: what the mark drawn on segment `k` really depends on, as a short hash. The whole-plan hash changed with ANY change of the video's length or of one ink flip, so after an edit every
    marked segment missed its cache and all of them were re-encoded (QA 30 Nov: 68 of 68, USD 0.11 and 68 s for an edit that changed 8 scenes). The expressions the mark is drawn with are pure functions of T:
      envelope   `always`: ss(T/FADE_IN) x (1 - outro fade at the end of the video): equal to 1 over a segment that is past the fade-in and before the outro, whatever the length;
                 `moments`: the windows that overlap the segment (a window elsewhere is 0 here);
      ink        start + one smooth step per flip: a flip that is over before the segment adds a constant, one that starts after it adds nothing; only the flips that reach the segment matter.
    Where the expressions are constant over the segment the key carries the constant only, so the segment keeps its marked file when scenes before it change length (it moves in time, its pixels do not).
    Where they are not, it carries the segment's own start and the parameters in play (exactly the numbers the ffmpeg expressions are built from)."""
    span = next((s for s in plan.get("spans") or [] if int(s["k"]) == int(k)), None)
    if span is None:   # not a segment of this plan: the whole-plan hash, as before
        return plan_hash(plan)
    fps = float(plan.get("fps") or 30)
    t0, t1 = span["s"] / fps, (span["s"] + span["n"]) / fps
    spec = plan.get("spec") or {}
    if spec.get("mode") == "videomk" and spec.get("presence") == "moments":
        env: Any = ["m", [[round(float(a), 3), round(float(b), 3)] for a, b in ws.clean_windows(spec.get("windows")) if a < t1 + _EPS and b > t0 - _EPS]]
        moving = bool(env[1])
    else:
        duration = float(plan.get("duration") or 0.0)
        fade_in = t0 < ws.FADE_IN_S + _EPS
        outro = t1 > duration - fs.OUTRO_FADE_S - _EPS
        env = ["a", fade_in, round(duration, 3) if outro else None]
        moving = fade_in or outro
    ink = plan.get("ink")
    ink_part: Any = None
    if ink:
        level = prev = int(ink["start"])
        active: List[Any] = []
        half = fs.INK_FLIP_S / 2.0
        for t, v in ink.get("flips") or []:
            t, v = float(t), int(v)
            if t + half <= t0 + _EPS:
                level += v - prev   # over before the segment starts: a constant
            elif t - half < t1 + _EPS:
                active.append([round(t, 3), v - prev])
            prev = v
        ink_part = [level, active]
        moving = moving or bool(active)
    key = {"v": 2, "spec": spec, "fps": fps, "n": int(span["n"]), "env": env, "ink": ink_part, **({"t0": int(span["s"])} if moving else {})}
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


def marked_key(video_id: str, plan: Dict[str, Any], k: int, src_key: str = "") -> str:
    """Where a marked segment is kept: named by what the mark on THIS segment depends on (`segment_signature`) AND by the cached segment it was made from (its key carries the content hash), so an edit that
    changes a scene's picture never finds a stale marked segment, and an edit that only moves or lengthens other scenes does not re-draw this one. The position `k` is not in the name: an inserted scene
    shifts the numbers of every later segment, not their pixels."""
    from . import awsio
    src = hashlib.sha1(str(src_key).encode("utf-8")).hexdigest()[:12]
    return f"{awsio.prefix(video_id)}marked/{segment_signature(plan, k)}_{src}.ts"


# ----------------------------------------------------------------------------- 4. the end card and the concatenation (finalize)
def assemble(tl: Dict[str, Any], plan: Dict[str, Any], body: List[str], audio: Optional[str], out_mp4: str, *, image_loader: Any = None, tmp: str) -> Dict[str, Any]:
    """The marked segments (stream copy) + the audio (+ the closing card) -> the video to deliver. No video frame is encoded here, except the 2.4 s card."""
    info = {"watermark": plan.get("spec"), "end_card": False, "duration": float(tl["duration"])}
    fps = int(tl.get("fps") or 30)
    if not plan.get("card"):
        media.mux_final(body, audio, out_mp4, fps=fps)
        return info
    tail = os.path.join(tmp, "final_card.ts")
    fs.render_end_card(tl, tail, False, image_loader, spec=plan.get("spec"))
    padded = None
    if audio:
        padded = os.path.join(tmp, "final_audio.m4a")
        fs.pad_audio(audio, padded, ws.END_CARD_S)
    media.mux_final([*body, tail], padded, out_mp4, fps=fps)
    info["end_card"] = True
    return info
