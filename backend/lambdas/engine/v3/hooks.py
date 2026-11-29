"""Planner v3: the small calls, each behind ONE thin named wrapper (docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.1 and 5, work package 5).

The director never calls a small model itself: it asks a hook. WP5 (engine/v3/small.py) holds the v3 bodies of the small calls: ONE structured S0 call (language, variant, producer, visual topic),
art direction and the polyglot calls on Sonnet low, the grounding check as a Haiku FLAG then a Sonnet REWRITE of the flagged beats only, the music catalogue as a cached prefix, the research loop
with its history cached. The model and effort of each come from common/model_roles.V3_ROLES. The whiteboard functions at the bottom are the whiteboard package's (WP4).

The `ask` the director hands to a hook is made by `stages.Calls.role` (`ask(system, user, max_tokens=...) -> text`) or `Calls.role_structured` (`ask(system, user, schema, max_tokens=...) -> JSON text`):
thinking OFF, the model and effort of the hook's role, the cost recorded under the hook's stage. `ask_big` / `ask_review` are the Sonnet text callables of the Plan step (the v2 closures), used only
where the v2 code still wants them (the whiteboard self-check).

v3 rule (tests/test_planner_switch.py): this module uses v2's deterministic code and its small-model callers, never the v2 director prompt text.
"""
from typing import Any, Callable, Dict, List, Optional

from .. import whiteboard_policy as _wb
from .small import (art_direction, background_choice, grounding_check_and_rewrite, length_extension, music_choice, polyglot_extract, polyglot_finish, research_tools, small_decisions,  # noqa: F401
                    visual_topic)

Ask = Callable[..., str]   # (system, user, max_tokens=...) -> text


# ---------------------------------------------------------------------------------------------- the whiteboard look (WP4 replaces the board pass; v2's code does the rest)
def whiteboard_menu() -> str:
    """The drawing ids the board pass may use, by group: v2's retrieval (only the drawings that fit this video), else the whole list."""
    from ..whiteboard import library, retrieval
    items = library.index()["items"]
    menu = retrieval.menu(items)
    if menu is None:
        cats: Dict[str, List[str]] = {}
        for it in items:
            cats.setdefault(it.get("category") or "other", []).append(it["id"])
        menu = "\n".join(f"    {c}: {', '.join(v)}" for c, v in cats.items())[:_wb.MAX_MENU_CHARS]
    return menu


def new_drawings_allowed() -> int:
    return int(getattr(_wb, "_new_drawings", 0) or 0)


def whiteboard_parse(text: str) -> Any:
    """The tolerant JSON reading of the board answer (v2's)."""
    return _wb.loose_json(text)


def whiteboard_sanitize(items: Any, board: Any) -> Dict[str, Any]:
    """One beat's board through the whiteboard element's own sanitizer (inside the video's whiteboard policy scope)."""
    from ..scenes import ELEMENTS
    return ELEMENTS["whiteboard"].sanitize({"items": items, "board": board})


def whiteboard_review(plan: Dict[str, Any], policy: Any, ask: Callable[..., str], language: str) -> List[str]:
    """The self-check of the finished boards (v2's score and repair: boards that fail are written again once, with the complaint)."""
    return _wb.review(plan, policy, ask, language)
