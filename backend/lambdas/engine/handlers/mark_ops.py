"""The per-segment watermark steps (engine/segment_mark.py), run by the render chunk functions (`op` in the event; no new Lambda in the stack).

  mark_probe  one cached segment -> the brightness under the mark ({k, m: [[tick, mean]]})
  mark_plan   all the probes -> the plan (ink schedule, which segments show the mark), stored; answers {plan_key}
  mark        one cached segment -> the same segment with the mark drawn on it (stored, cached by the plan's hash), or the segment itself when no mark shows in it

Each answers `gbs` (wall time x the function's memory) like a render chunk, so the video's c_render counts it. Raises on a problem: the workflow's Catch then delivers the video without the mark
(docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md); a mark problem never fails a video.
"""
import os
import tempfile
import time
from typing import Any, Dict

from .. import awsio, costs, edit_progress, segment_mark as sm
from ..renderer import output_size


def _gbs(t0: float, context: Any) -> float:
    return costs.priced_gbs(time.time() - t0, context)   # R295: in x86 price units (the render functions run on arm64: 0.8)


def _seg_key(video_id: str, key: str) -> str:
    if not isinstance(key, str) or not key.startswith(awsio.prefix(video_id) + "segments/") or ".." in key:
        raise ValueError("bad segment key")
    return key


def _span(spans: list, k: int) -> Dict[str, Any]:
    for s in spans:
        if int(s["k"]) == k:
            return s
    raise ValueError(f"no segment {k} in the plan")


def run(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    op = event.get("op")
    t0 = time.time()
    video_id = str(event["video_id"])
    if op == "mark_plan":
        return plan(event, video_id, t0, context)
    k = int(event["k"])
    key = _seg_key(video_id, str(event["key"]))
    tl = awsio.get_json(event["timeline_key"])
    mode = event.get("mode", "final")
    if op == "mark_probe":
        return probe(event, video_id, k, key, tl, mode, t0, context)
    if op == "mark":
        return mark(event, video_id, k, key, tl, mode, t0, context)
    raise ValueError(f"unknown op {op!r}")


def probe(event: Dict[str, Any], video_id: str, k: int, key: str, tl: Dict[str, Any], mode: str, t0: float, context: Any) -> Dict[str, Any]:
    from .render_chunk_handler import make_image_loader
    spec = sm.fs.spec_of(tl)
    if spec is None:
        return {"k": k, "m": []}
    sp = sm.spans(tl, mode)
    span = _span(sp, k)
    size = output_size(tl, False)
    art = sm._art(tl, spec, size, make_image_loader(video_id))
    if art is None or art.layer_ink is None:   # no brightness-following ink (no mark, or a custom logo that keeps its colours): nothing to measure
        return {"k": k, "m": []}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "seg.ts")
        awsio.download(key, path)
        m = sm.probe(path, art.rect_px, size, span, int(tl.get("fps") or 30), sum(s["n"] for s in sp))
    return {"k": k, **sm.compact(m), "gbs": _gbs(t0, context)}


def plan(event: Dict[str, Any], video_id: str, t0: float, context: Any) -> Dict[str, Any]:
    from .render_chunk_handler import make_image_loader
    if int(event.get("rev", 1)) > 1:   # R276: the picture chunks of an edit are done and the watermark pass is the start of "finishing"
        edit_progress.set_phase(video_id, "finishing")
    tl = awsio.get_json(event["timeline_key"])
    p = sm.make_plan(tl, event.get("probe") or [], make_image_loader(video_id), event.get("mode", "final"))
    key = f"{awsio.prefix(video_id)}mark_plan_r{int(event.get('rev', 1))}_{sm.plan_hash(p)}.json"
    awsio.put_json(key, p)
    return {"plan_key": key, "mark": bool(p.get("mark")), "segments": len(p["spans"]), "shown": sum(1 for v in p["visible"] if v), "gbs": _gbs(t0, context)}


def mark(event: Dict[str, Any], video_id: str, k: int, key: str, tl: Dict[str, Any], mode: str, t0: float, context: Any) -> Dict[str, Any]:
    from .render_chunk_handler import make_image_loader
    pk = str(event["plan_key"])
    if not pk.startswith(awsio.prefix(video_id) + "mark_plan_") or ".." in pk:
        raise ValueError("bad plan key")
    p = awsio.get_json(pk)
    idx = [int(s["k"]) for s in p["spans"]].index(k)
    if not p.get("mark") or not p["visible"][idx]:
        return {"k": k, "key": key, "copied": True}   # nothing to draw in this segment: the cached segment itself goes on to the concatenation
    out_key = sm.marked_key(video_id, p, k, key)
    if awsio.head(out_key):
        return {"k": k, "key": out_key, "copied": False, "cached": True}
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "seg.ts")
        dst = os.path.join(tmp, "marked.ts")
        awsio.download(key, src)
        sm.mark_segment(src, dst, tl, p, _span(p["spans"], k), make_image_loader(video_id), tmp)
        awsio.upload(dst, out_key, "video/mp2t", working=True)
    return {"k": k, "key": out_key, "copied": False, "gbs": _gbs(t0, context)}
