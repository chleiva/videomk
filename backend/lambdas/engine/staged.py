"""Long videos are written in stages (planner v3, engine/v3/stages.py `write_staged`): an outline of 3 to 8 sections, then each section on its own (its own research, word and beat budget).

This module keeps the three things the stages share: when a video is staged (`is_staged`), how many sections it has (`section_count`) and the outline made safe (`parse_outline`).
"""
import os
from typing import Any, Dict, List

from . import plan as plan_mod

STAGE_MIN_MINUTES = 4.0     # from this length on the script is built in stages
SECTION_MINUTES = 1.5       # about this long each
MIN_SECTIONS, MAX_SECTIONS = 3, 8


def is_staged(minutes: float, n_photos: int = 0) -> bool:
    return n_photos == 0 and float(minutes) >= STAGE_MIN_MINUTES and os.environ.get("STAGED_PLANS", "on") != "off"


def section_count(minutes: float) -> int:
    return max(MIN_SECTIONS, min(MAX_SECTIONS, round(float(minutes) / SECTION_MINUTES)))


def parse_outline(raw: Dict[str, Any], minutes: float, n_wanted: int) -> Dict[str, Any]:
    """The model's outline made safe: 2+ sections, text bounded, minutes scaled to the length asked for."""
    secs_in = raw.get("sections")
    if not isinstance(secs_in, list) or len([s for s in secs_in if isinstance(s, dict)]) < 2:
        raise ValueError("the outline needs at least 2 sections, each an object with title, goal, key_points, queries and minutes")
    secs: List[Dict[str, Any]] = []
    for s in [s for s in secs_in if isinstance(s, dict)][:MAX_SECTIONS]:
        title = plan_mod._s(s.get("title"), 60)
        if not title:
            continue
        try:
            m = max(0.5, float(s.get("minutes")))
        except (TypeError, ValueError):
            m = minutes / max(1, n_wanted)
        secs.append({"title": title, "goal": plan_mod._s(s.get("goal"), 200) or title,
                     "key_points": [plan_mod._s(k, 140) for k in (s.get("key_points") or []) if isinstance(k, str) and plan_mod._s(k, 140)][:6],
                     "queries": [plan_mod._s(q, 100) for q in (s.get("queries") or []) if isinstance(q, str) and plan_mod._s(q, 100)][:3] or [title],
                     "minutes": m, "music": s.get("music") if isinstance(s.get("music"), dict) else None})
    if len(secs) < 2:
        raise ValueError("the outline needs at least 2 sections with titles")
    total = sum(s["minutes"] for s in secs)
    for s in secs:
        s["minutes"] = round(s["minutes"] * minutes / total, 2)
    return {**raw, "sections": secs}
