"""Timeline -> chunk render plan. Pure.

The chunked render of today (engine/timeline.py, engine/recording_render.py) renders independent pieces to MPEG-TS with identical encoder arguments and joins them by stream copy
(media.mux_final). This keeps that contract:

  * the video is cut on the 30 fps frame grid into chunks of about CHUNK_S seconds (a last sliver joins the chunk before it);
  * a chunk is SELF-CONTAINED: every clip that touches it is cut to the chunk (window, source start, regions in pixels, animation progress at the chunk's first and last frame, board items as times
    relative to the chunk, earlier ones already drawn), so any chunk can be rendered alone, in parallel, and re-rendered alone after a fix;
  * a chunk has a content HASH that does not include its position in the video (the same chunk on a retry or in another video is the same cache key);
  * `route` says how the chunk is rendered: "ffmpeg_single" (one full-frame source, no overlay: the recording fast path), or "compositor" (several regions, an animation, a board or an overlay:
    the Python frame compositor draws the frames and `media.encode_segment` encodes them with `media.segment_encoder_args`, the same arguments, so every chunk has the same SPS and PPS).

Audio is not chunked (as today): `audio` lists the voice, music and effect entries for one whole-video mix.
"""
import hashlib
import json
import math
from typing import Any, Dict, List, Tuple

from . import geometry as geo
from .schema import KINDS, Clip, Timeline

RENDER_VERSION = 1
CHUNK_S = 10.0
MIN_TAIL_S = 4.0
LUFS = -16.0


def frame_cuts(duration: float, fps: int = geo.FPS, chunk_s: float = CHUNK_S) -> List[Tuple[int, int]]:
    total = int(round(duration * fps))
    step = max(1, int(round(chunk_s * fps)))
    starts = list(range(0, total, step))
    if len(starts) > 1 and total - starts[-1] < MIN_TAIL_S * fps:
        starts.pop()
    return [(a, starts[i + 1] if i + 1 < len(starts) else total) for i, a in enumerate(starts)]


def _progress(t: float, c: Clip) -> float:
    d = c.t1 - c.t0
    return 0.0 if d <= 0 else min(1.0, max(0.0, (t - c.t0) / d))


def _local_clip(tl: Timeline, c: Clip, a: float, b: float, regs: Dict[str, geo.Rect], fw: int, fh: int) -> Dict[str, Any]:
    lo, hi = max(c.t0, a), min(c.t1, b)
    rect = regs.get(c.region, geo.FULL) if isinstance(c.region, str) else geo.Rect(*c.region)
    out: Dict[str, Any] = {"id": c.id, "kind": c.kind, "z": c.z, "px": list(rect.px(fw, fh)), "t0": round(lo - a, 4), "t1": round(hi - a, 4)}
    s = tl.sources.get(c.src) if c.src else None
    if s is not None:
        out.update(src=c.src, ref=s.ref, src_w=s.w, src_h=s.h, src_rotation=s.rotation, src_start=round(c.src_in + (lo - c.t0) * c.speed, 4), speed=c.speed)
    if c.anim:
        out["anim"] = {**c.anim, "p0": round(_progress(lo, c), 5), "p1": round(_progress(hi, c), 5)}
    if c.kind == "board":
        out["items"] = [{**it, "say_t": round(it["say_t"] - a, 4)} for it in c.props.get("items", [])]
    elif c.props:
        out["props"] = c.props
    if c.audio:
        out["audio"] = c.audio
    return out


def _route(clips: List[Dict[str, Any]], layout: str) -> str:
    visual = [c for c in clips if KINDS[c["kind"]]["track"] != "audio"]
    if len(visual) == 1 and visual[0]["kind"] == "media" and layout == "full" and not visual[0].get("anim") and visual[0]["px"][:2] == [0, 0]:
        return "ffmpeg_single"
    return "compositor"


def plan(tl: Timeline, chunk_s: float = CHUNK_S, draft: bool = False) -> Dict[str, Any]:
    """The render plan: {size, fps, encoder, chunks: [{k, f0, f1, frames, route, hash, clips}], audio}. The timeline is assumed valid (`validate`)."""
    fw, fh = geo.frame_size(tl.aspect, tl.resolution)
    regs = geo.regions(tl.layout, tl.aspect, tl.share, tl.gutter)
    cuts = frame_cuts(tl.duration, tl.fps, chunk_s)
    chunks: List[Dict[str, Any]] = []
    for k, (f0, f1) in enumerate(cuts):
        a, b = f0 / tl.fps, f1 / tl.fps
        local = [_local_clip(tl, c, a, b, regs, fw, fh) for c in tl.clips() if KINDS[c.kind]["track"] != "audio" and c.t0 < b - 1e-6 and c.t1 > a + 1e-6]
        local.sort(key=lambda c: (c["z"], c["t0"], c["id"]))
        body = {"v": RENDER_VERSION, "size": [fw, fh], "fps": tl.fps, "frames": f1 - f0, "bg": tl.background, "draft": draft, "last": k == len(cuts) - 1, "clips": local}
        h = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
        chunks.append({"k": k, "f0": f0, "f1": f1, "frames": f1 - f0, "route": _route(local, tl.layout), "hash": h, "clips": local})
    audio: Dict[str, List[Dict[str, Any]]] = {"voice": [], "music": [], "sfx": []}
    for c in tl.clips():
        if KINDS[c.kind]["track"] != "audio" and not (c.kind == "media" and c.audio.get("keep")):
            continue
        s = tl.sources.get(c.src)
        entry = {"id": c.id, "ref": s.ref if s else "", "src_in": round(c.src_in, 4), "t0": round(c.t0, 4), "t1": round(c.t1, 4), "speed": c.speed, "gain_db": c.audio.get("gain_db", 0.0 if c.kind != "music" else -20.0),
                 "duck_under": c.audio.get("duck_under")}
        if c.kind == "music":
            entry.update(mood=c.props.get("mood", ""), fade_in=c.props.get("fade_in", 1.0), fade_out=c.props.get("fade_out", 2.0))
            audio["music"].append(entry)
        elif c.kind == "sfx":
            audio["sfx"].append(entry)
        else:
            audio["voice"].append(entry)
    return {"size": [fw, fh], "fps": tl.fps, "duration": round(tl.duration, 4), "encoder": {"args": "media.segment_encoder_args", "gop": tl.fps * 2, "draft": draft, "join": "stream copy (media.mux_final)"},
            "chunks": chunks, "audio": {**audio, "lufs": LUFS}}
