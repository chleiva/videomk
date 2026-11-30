"""The plan-level rules for the person's own media placed INSIDE a scene (R246, docs/MEDIA_ANY_LOOK_M0_2026-11-30.md): a video moment on the cartoon board is a scene of type `presenter` that carries
`user_clip`, not a `clip` scene. Model-free and pure (no call, no network): the rules the full-frame `clip` scene gets from `plan.ensure_video_clips` / `plan.clips_missing`, applied to the slots.

  * `on_slots`       the ids of the clips shown inside another scene's slot;
  * `not_on_slots`   the attached clips that are NOT in a slot: the set `ensure_video_clips` and `clips_missing` still look after (a clip in a slot is shown, so it is neither added again nor reported lost);
  * `settle`         after the plan is final: an id the video does not have is dropped (the board keeps its heading), a moment shown twice is shown again as a still frame, and the SOUND RULE
                     (design 3.2): a moment with speech keeps its own sound and nobody narrates over it: the narration moves to the beat BEFORE it (the character says it while the board shows the
                     moment's first frame) and the moment's own beat is silent for its length (2.5 to 20 s, it plays once and never loops); a moment with only ambient sound keeps the narration over it (the
                     mixer ducks the clip under the voice); the counting guards of `scenes/media_slot.py` are applied per scene.
"""
import copy
from typing import Any, Dict, List, Sequence, Set

from . import own_media
from .scenes import media_slot as MS


ASSET_KEYS = ("id", "key", "audio_key", "w", "h", "duration", "audio")   # what the plan keeps of each attached clip (`plan.ensure_video_clips` writes the same record for the clips it handles)


def asset_records(assets: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: a.get(k) for k in ASSET_KEYS} for a in assets]


def _props(b: Dict[str, Any]) -> Dict[str, Any]:
    return (b.get("scene") or {}).get("props") or {}


def _slot_beat(b: Dict[str, Any]) -> bool:
    """A beat whose scene shows a video moment inside a slot (any type that is not the full-frame `clip`)."""
    sc = b.get("scene") or {}
    return sc.get("type") != "clip" and bool((sc.get("props") or {}).get("user_clip"))


def on_slots(plan: Dict[str, Any]) -> Set[str]:
    return {str(_props(b).get("user_clip")) for b in plan.get("beats") or [] if _slot_beat(b)}


def not_on_slots(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`assets` without the clips a slot scene already shows (order kept)."""
    shown = on_slots(plan)
    return [a for a in assets if a.get("id") not in shown]


def settle(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]]) -> List[str]:
    """Apply the slot rules to the final plan (in place). Returns warnings."""
    from . import plan as plan_mod

    by_id = {a["id"]: a for a in assets if a.get("id")}
    warns: List[str] = []
    beats = plan.get("beats") or []
    seen: Set[str] = set()
    out: List[Dict[str, Any]] = []
    taken = {b.get("id") for b in beats}
    for b in beats:
        if not _slot_beat(b):
            out.append(b)
            continue
        pr = _props(b)
        cid = str(pr["user_clip"])
        a = by_id.get(cid)
        if a is None:   # an id this video does not have: the screen is not drawn, the scene keeps its heading (never a hole)
            for k in ("user_clip", "clip_asset", "clip_audio", "start", "freeze"):
                pr.pop(k, None)
            if not (pr.get("heading") or pr.get("points") or pr.get("chart") or pr.get("board") or pr.get("photo") or pr.get("talk")):
                pr["heading"] = str(pr.get("alt") or b.get("narration") or "…")[:48]
            warns.append(f"beat {b.get('id')}: video {cid} is unknown, not shown on the board")
            out.append(b)
            continue
        if pr.get("held"):   # a line that keeps showing what the scene before showed: the LAST frame of the moment, held; it is not a second use and plays no sound
            for k in ("freeze", "start", "clip_audio"):
                pr.pop(k, None)
            out.append(b)
            continue
        if cid in seen:   # a moment is shown once: its next appearance is a still frame of it (never a second playback, never a loop)
            pr.update(own_media.reuse_effect(1, a.get("duration") or 0.0))
            pr.pop("clip_audio", None)
            warns.append(f"beat {b.get('id')}: video {cid} shown again as a still frame")
            out.append(b)
            continue
        seen.add(cid)
        mode = MS.sound_mode(a)
        spoken = bool(str(b.get("narration") or "").strip()) and not b.get("silent")
        if mode == "speech":   # nobody narrates over people who speak in the moment
            if spoken:
                bid = plan_mod.new_beat_id(None, taken)
                taken.add(bid)
                lead = copy.deepcopy(b)
                lead["id"] = bid
                lead["scene"]["props"]["freeze"] = 0.0   # the character says the line while the screen shows the moment's first frame
                for k in ("clip_asset", "clip_audio", "start"):
                    lead["scene"]["props"].pop(k, None)
                out.append(lead)
                b["narration"] = ""
                warns.append(f"beat {b.get('id')}: video {cid} has speech: the narration moved to the beat before it")
            b["silent"] = True
            b["hold"] = MS.moment_seconds(a.get("duration"))
            b.pop("pause", None)
        elif b.get("silent"):
            b["hold"] = MS.moment_seconds(max(float(b.get("hold") or 0.0), float(a.get("duration") or 0.0)))
        out.append(b)
    plan["beats"] = out
    return warns


def scrub_placed(plan: Dict[str, Any], assets: Sequence[Dict[str, Any]], user_text: str = "") -> List[str]:
    """The description of a clip is context for the planner, never narration: what `plan.ensure_video_clips` does for the clips it handles, for the clips shown inside slots."""
    from common import vidup

    shown = on_slots(plan)
    mine = [a for a in assets if a.get("id") in shown]
    warns: List[str] = []
    if not mine:
        return warns
    for b in plan.get("beats") or []:
        clean, dropped = vidup.scrub_narration(b.get("narration") or "", mine, user_text)
        if dropped:
            b["narration"] = clean
            warns.append(f"beat {b.get('id')}: narration copied the clip description, removed: " + " | ".join(d[:60] for d in dropped))
    return warns
