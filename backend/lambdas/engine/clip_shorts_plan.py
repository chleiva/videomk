"""W3.3 (docs/CLIP_SHORTS.md): the Plan step of a short cut from a creator's recording. No model call: an edit decision list built by code (engine/recording_plan.build_many) with ONE spine
entry, the stored clip's source range (already on whole words and on the 30 fps grid: common/clip_shorts.snap).

The short is the recording itself: shown WHOLE at its own shape in a 9:16 frame (framing "fit": the whole picture over a blurred copy of itself; a 9:16 recording fills the frame exactly;
never a crop, never a face finder, owner rule R354), its own sound (no music bed, no narration), the captions of its own words (the creator can switch them off), an optional title card
(the clip's title for the first 2.6 s, drawn by engine/recording_finish like any overlay), and the brand's closing card when the creator has a brand (the plan step's `_brand`).
`recording.json` of the first video is copied into the short's own folder, so the short does not depend on the first video's files (an edit, a re-render, a deletion of the first video).
"""
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import recording_plan as rp

TITLE_CARD_S = 2.6
ASPECT = "9:16"


class ShortUnavailable(Exception):
    """The clip cannot be made: the first video's recording is gone, or the range is not inside it (the workflow's MarkFailed returns the credits)."""


def clip_of(event: Dict[str, Any]) -> Dict[str, Any]:
    s = event.get("shorts") if isinstance(event.get("shorts"), dict) else {}
    try:
        a, b = float(s.get("start_s")), float(s.get("end_s"))
    except (TypeError, ValueError):
        raise ShortUnavailable("the clip has no times")
    if not s.get("from") or "/" in str(s["from"]) or ".." in str(s["from"]):
        raise ShortUnavailable("the clip names no video")
    return {"from": str(s["from"]), "clip": str(s.get("clip") or ""), "start_s": a, "end_s": b, "title": str(s.get("title") or ""), "captions": s.get("captions") is not False,
            "title_card": s.get("title_card") is True, "src_date": str(s.get("src_date") or "")}


def framing_of(rec: Dict[str, Any]) -> Optional[str]:
    """None (the render's own rule: a recording of the frame's own shape fills it exactly, nothing lost) for a 9:16 recording; "fit" (the whole picture over a blurred copy) for
    every other shape, even one close to 9:16, so nothing of the picture is ever cut (owner rule R354). A source without its size: "fit"."""
    s = rec.get("source") or {}
    try:
        w, h = int(s.get("w") or 0), int(s.get("h") or 0)
    except (TypeError, ValueError):
        return "fit"
    return None if w > 0 and h > 0 and abs(w / h - 9 / 16) <= 0.005 else "fit"


def finish_layers(plan: Dict[str, Any], event: Dict[str, Any]) -> None:
    """The title card (an overlay of engine/recording_finish, checked by common/edit_finish, not by recording_plan.validate: added AFTER the plan's own rules, as the Plan step of a
    recording-led video adds the request's overlays)."""
    from common import edit_finish
    c = clip_of(event)
    if c["title_card"] and plan.get("title") and plan.get("shorts"):
        plan["layers"].update(edit_finish.layers_of({"overlays": [{"kind": "title", "text": plan["title"], "start_s": 0.0, "end_s": min(TITLE_CARD_S, plan["duration"] - 1.0)}]}))


def build(event: Dict[str, Any], video_id: str, *, read_json: Callable[[str], Any], write_json: Callable[[str, Any], None], recording_key: Callable[[str], str],
          locale: str = "en", default_title: str = "", ready_aspects=rp.ASPECTS) -> Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """-> (plan, info, delivery record). Raises ShortUnavailable or rp.RecordingUnavailable."""
    from common import clip_shorts as C
    c = clip_of(event)
    rec = None
    for key in (recording_key(video_id), recording_key(c["from"])):   # its own copy first ("Try again" after the first video was deleted), else the first video's
        try:
            rec = read_json(key)
        except Exception:   # noqa: BLE001 - not there
            rec = None
        if isinstance(rec, dict):
            break
    if not isinstance(rec, dict):
        raise ShortUnavailable("the first video's recording is gone")
    dur = float(((rec.get("source") or {}).get("duration")) or 0.0)
    a, b = c["start_s"], c["end_s"]
    if not (0.0 <= a < b <= dur + 1e-3) or b - a > C.MAX_S + 1.0 or b - a < 1.0:
        raise ShortUnavailable("the clip is not inside the recording")
    write_json(recording_key(video_id), rec)   # the short's own copy
    plan, info = rp.build_many([rec], captions="source" if c["captions"] else None, aspect=ASPECT, ready_aspects=ready_aspects, framing=framing_of(rec), locale=locale,
                               default_title=default_title, directed_spine=[{"src_start": a, "src_end": min(b + 1e-3, dur)}])   # (+1 ms: the grid end is kept whole by spine_of's floor)
    title = C.clean_line(c["title"], C.TITLE_CHARS)
    if title:
        plan["title"] = title
    plan["shorts"] = {"from": c["from"], "clip": c["clip"], "start_s": a, "end_s": b}
    plan.pop("note_key", None)   # "a cut was asked and nothing was cut" and the like are lines of the long video, not of a short
    record = [{"field": "made_from", "status": "applied", "reason": "shorts_clip", "delivered": f"{a:.1f}-{b:.1f}", "from_date": c["src_date"][:10], "source": "product"}]
    return plan, info, record
