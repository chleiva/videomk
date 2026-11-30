"""What an edit tells the editor while it runs (R276, docs/EDIT_PUBLISH_PROGRESS_2026-11-30.md).

The editor answer (`GET .../plan`, engine/handlers/editor_get.py) already carries `edit_state`. While it is RENDERING it now also carries `progress`, shaped by `view()` from two attributes of the video's row:

  edit_prog   a map {p: phase, t: when the phase began, n: scenes being re-made (voice + picture), ct: render chunks in all, cn: chunks that must really be rendered (the others are stored
              already), scope: "changed_only" | "whole_video", est: {r: seconds the render step is expected to take, f: the finishing step}}
  edit_rd     the set of chunk numbers this edit has rendered so far (a set that only grows: a retried chunk counts once)

Phases, in order: preparing (the edit was accepted) -> narration (the scenes whose words or picture changed are made: speech, photos) -> rendering (the picture chunks, then the watermark pass) ->
finishing (the pieces are joined into the file). Written by the steps that already run (apply, prep, timeline, the watermark plan, finalize): no new function, table or resource. Every write is one
UpdateItem on the existing row, conditional on `edit_state = RENDERING`, swallowed on failure: a progress note must never fail an edit. Per chunk: ONE write, only for a chunk that was really rendered
(a stored chunk finishes in 0.2 s and is not counted), at most about 25 for a typical edit.

`scope` is what the SERVER knows: "changed_only" when at most half of the render chunks had to be made again, "whole_video" when more than half did (a look change, or an edit that touches most scenes,
or segments that expired). The apps say "only the parts you changed" only for the first; they say nothing about scope while it is null (the first seconds, before the timeline exists).
"""
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3

from common import eta

PHASES = ("preparing", "narration", "rendering", "finishing")
WHOLE_VIDEO_ABOVE = 0.5   # more than this share of the render chunks made again: the whole video was re-made
ATTR, ATTR_DONE = "edit_prog", "edit_rd"
ATTRS = (ATTR, ATTR_DONE)   # removed from the row when the edit ends (ready or failed)


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _dec(v: Any) -> Any:
    if isinstance(v, float):
        return Decimal(str(round(v, 1)))
    if isinstance(v, dict):
        return {k: _dec(x) for k, x in v.items()}
    return v


def initial(now: Optional[float] = None) -> Dict[str, Any]:
    """The map the apply step stores with the state change (the first phase): the map must exist before the steps below set paths inside it."""
    return {"p": "preparing", "t": Decimal(str(int(now if now is not None else time.time())))}


def set_phase(video_id: str, phase: str, **fields: Any) -> None:
    """Moves the edit to `phase` (and stores `fields`: n, ct, cn, scope, est). One conditional update, no read; never raises."""
    try:
        if phase not in PHASES:
            return
        sets = {"p": phase, "t": int(time.time()), **{k: v for k, v in fields.items() if v is not None}}
        names = {"#s": "edit_state", "#m": ATTR}
        values: Dict[str, Any] = {":r": "RENDERING"}
        parts = []
        for i, (k, v) in enumerate(sets.items()):
            names[f"#k{i}"] = k
            values[f":v{i}"] = _dec(v) if not isinstance(v, bool) else v
            parts.append(f"#m.#k{i} = :v{i}")
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET " + ", ".join(parts), ConditionExpression="#s = :r AND attribute_exists(#m)",
                             ExpressionAttributeNames=names, ExpressionAttributeValues=values)
    except Exception:   # noqa: BLE001
        logging.warning("EDIT_PROGRESS_PHASE_FAILED video=%s phase=%s", video_id, phase)


def chunk_done(video_id: str, k: int) -> None:
    """Render chunk `k` of this edit was rendered (not found stored). A set that only grows. Never raises."""
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="ADD #d :k", ConditionExpression="#s = :r",
                             ExpressionAttributeNames={"#d": ATTR_DONE, "#s": "edit_state"}, ExpressionAttributeValues={":k": {int(k)}, ":r": "RENDERING"})
    except Exception:   # noqa: BLE001
        pass


def segment_key(video_id: str, h: str, draft: bool) -> str:
    """The same name render_chunk_handler.segment_key gives a chunk's stored segment (tested equal; not imported: that module loads the renderer)."""
    from . import awsio
    return f"{awsio.prefix(video_id)}segments/{'d' if draft else 'f'}_{h}.ts"


def count_new(video_id: str, chunks: List[Dict[str, Any]]) -> Optional[int]:
    """How many of these chunks are NOT stored yet (they will really be rendered). None when it cannot be told (then no counts are shown)."""
    from . import awsio
    try:
        def stored(c: Dict[str, Any]) -> bool:
            return bool(awsio.head(segment_key(video_id, str(c["hash"]), bool(c.get("draft")))))
        with ThreadPoolExecutor(max_workers=16) as pool:
            return sum(1 for ok in pool.map(stored, chunks) if not ok)
    except Exception:   # noqa: BLE001
        logging.warning("EDIT_PROGRESS_COUNT_FAILED video=%s", video_id)
        return None


def scope_of(total: int, new: Optional[int]) -> Optional[str]:
    if new is None or total <= 0:
        return None
    return "whole_video" if new > total * WHOLE_VIDEO_ABOVE else "changed_only"


def estimate(mode: str, resolution: Any, duration_s: float, new: Optional[int], watermark: bool) -> Optional[Dict[str, float]]:
    """{"r": render step seconds, "f": finishing seconds} (common/eta.edit_estimate), or None when the number of chunks to render is not known."""
    if new is None:
        return None
    est = eta.edit_estimate(mode, resolution, max(0.05, float(duration_s) / 60.0), int(new), watermark=watermark)
    return {"r": est["render"], "f": est["finish"]}


def _num(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def view(item: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The `progress` object of the editor answer while the edit renders, else None:
    {phase, scope, changed_only, scenes, done, total, eta_s, late}. `done`/`total` count the render chunks that really had to be made (null until the timeline exists, and outside rendering);
    `eta_s` is the seconds still to run (null where it cannot be told or when the run is `late`: past its own estimate, so no number is better than a stale one)."""
    if item.get("edit_state") != "RENDERING":
        return None
    now = time.time() if now is None else now
    prog = item.get(ATTR) if isinstance(item.get(ATTR), dict) else {}
    phase = str(prog.get("p") or "preparing")
    if phase not in PHASES:
        phase = "preparing"
    scope = prog.get("scope") if prog.get("scope") in ("changed_only", "whole_video") else None
    cn, ct = _num(prog.get("cn")), _num(prog.get("ct"))
    since = max(0.0, now - (_num(prog.get("t")) or _num(item.get("edit_started_at")) or now))
    done = total = None
    if phase in ("rendering", "finishing") and cn is not None:
        total = int(cn)
        done = total if phase == "finishing" else min(total, len(item.get(ATTR_DONE) or []))
    est = prog.get("est") if isinstance(prog.get("est"), dict) else None
    eta_s: Optional[int] = None
    late = False
    if est and _num(est.get("r")) is not None and _num(est.get("f")) is not None:
        r, f = float(est["r"]), float(est["f"])
        if phase == "rendering":
            all_done = total is not None and done is not None and done >= total
            late = (not all_done) and since > r
            left = f if all_done else max(0.0, r - since) + f
        elif phase == "finishing":
            late = since > f
            left = max(0.0, f - since)
        else:
            left = r + f
        eta_s = None if late else int(round(left / 5.0) * 5)
    return {"phase": phase, "scope": scope, "changed_only": (scope == "changed_only") if scope else None, "scenes": int(_num(prog.get("n")) or 0) if prog.get("n") is not None else None,
            "done": done, "total": total, "eta_s": eta_s, "late": late}


def dumps(v: Any) -> str:   # for logs and tests
    return json.dumps(v, sort_keys=True, default=str)
