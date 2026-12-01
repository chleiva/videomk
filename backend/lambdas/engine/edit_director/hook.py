"""R328, the OFF-BY-DEFAULT hook point. Nothing in the live path imports this module.

After merging with r326-cut and r326-finish, the Plan step of a recording-led video (engine/handlers/plan_handler._recording_result, after `rp.build`) can call `apply(plan, rec, wish, ask, renderers)`.
It does nothing unless the environment variable EDIT_DIRECTOR is "1" (or `enabled=True` is passed, for tests), so merging it changes no video.

What it does when on: runs `direct`, keeps only the operations whose renderer is ready, writes them into the plan's `layers` in the shape of docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md 4b
(`overlays`, `chapters`, `music`, `outro`, `spine`) and stores the whole EDL under `plan["edl"]` for the video row and the quote. Planned operations stay in the EDL only.
"""
import os
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

from . import director

ENV = "EDIT_DIRECTOR"


def enabled(explicit: Optional[bool] = None) -> bool:
    return bool(explicit) if explicit is not None else os.environ.get(ENV) == "1"


def to_layers(edl: Dict[str, Any]) -> Dict[str, Any]:
    layers: Dict[str, Any] = {"overlays": []}
    for o in edl["ops"]:
        if o["status"] != "ready":
            continue
        p = o["params"]
        if o["op"] == "cutaway":
            layers["overlays"].append({"t0": o["t0"], "t1": o["t1"], "mode": "cutaway", "scene": {"type": p["scene"], "props": {"subject": p["subject"]}}, "keep_original_audio": True})
        elif o["op"] in ("title_overlay", "lower_third", "chapter_title"):
            layers["overlays"].append({"t0": o["t0"], "t1": o["t1"], "mode": "title" if o["op"] != "lower_third" else "lower_third", "scene": {"type": "title", "props": dict(p)}})
        elif o["op"] == "chapter_markers":
            layers["chapters"] = p["chapters"]
        elif o["op"] == "music_bed":
            layers["music"] = {"level_db": p["level_under_voice_db"], "duck": "voice", "duck_db": p["duck_db"]}
        elif o["op"] == "end_card":
            layers["outro"] = {"seconds": p["duration_s"], "cta": p["cta"]}
        elif o["op"] == "colour_correct":
            layers["colour"] = p
        elif o["op"] == "pause_tighten":
            layers["cuts"] = p["cuts"]
    return layers


def apply(plan: Dict[str, Any], words: Any, wish: Any, source_info: Dict[str, Any], renderers: Sequence[str], ask: Optional[Callable[[str, str, int], str]] = None,
          screen: Optional[Callable[[str], Any]] = None, enabled_: Optional[bool] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """-> (plan, edl). Off: (plan unchanged, None). On: a copy of the plan with the ready layers merged (existing layers, captions first, are never overwritten) and the EDL under `edl`."""
    if not enabled(enabled_):
        return plan, None
    edl = director.direct(words, wish, source_info, renderers, ask=ask, screen=screen)
    new = {**plan, "edl": edl, "layers": {**to_layers(edl), **(plan.get("layers") or {})}}
    return new, edl
