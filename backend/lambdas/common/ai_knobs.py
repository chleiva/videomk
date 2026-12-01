"""R308 (docs/AI_QUICK_WINS_2026-12-01.md): the switches of the AI quick wins of the audit (docs/AI_AUDIT_2026-12-01.md, section 13).

Each change that could alter what a model is sent or what the code does with its answer has ONE knob in common/plans.py (`plans_admin.py config set <knob> false` switches it off, no deploy).
The launcher reads the knobs once per request and writes the ones that are on into the request as `ai` (never taken from the body); the plan step sets them for its run and copies them
into the stored plan, where the beat step reads them. A request with no `ai` field (a video made before this change, an edit, a script, every test) runs with every knob OFF: the code
is then exactly what it was.

    ai_repair_as_new_request       F1: a beat-sheet repair and a board repair are small requests of their own (no first exchange sent again, no cache entry written)
    ai_thinking_off                F8: the Haiku pickers and describers answer without thinking first (stock pick, clip checks, catalogue pick, clip brief, pronounce)
    ai_thinking_off_photo_sheets   F24: the same for the photo contact sheets. OFF by default: that call also carries the photo safety flag, which needs its own check on pictures first
    ai_parallel_props              F6: the props groups and the board pass of one unit run at the same time
    ai_parallel_prep               F26: s0, the encyclopedia queries and the fetch start with the photo sheets
    ai_parallel_finish             F7: background, music and pronounce run at the same time
    ai_word_target_bias            F4: the share by which the word target GIVEN to the writer is lowered, for a topic video of about 1 to 1.5 minutes (a number; 0 = off). The checks keep the true target
    ai_sentence_trim               F4: a beat over the word limit is cut at a sentence end, not at word 70
    ai_schema_prose_off            F14: the beat-sheet prompt no longer spells out the JSON shape the schema already enforces. OFF by default: the saving is small and its effect on length is not settled
    ai_s1_cache_staged_only        F25: the beat-sheet prefix gets a cache checkpoint only when later sections of the same video will read it
    ai_skip_encyclopedia_personal  F23: no encyclopedia notes for a personal story made from the person's own photos and videos
    ai_describe_schema             F18: the clip description is asked for with an output schema (and thinking off), so a broken answer and its paid retry go away

R317 (docs/BOARD_SCENES_ANY_VIDEO_R317.md) rides on the same road (config -> request -> plan step), with its own name:
    board_scenes_in_any_video      a general (real-look) video may contain hand-drawn board scenes: the planner's scene menu has the board entry and the chosen beats go through the board step
"""
import threading
from typing import Any, Dict, Optional

BOOL = ("ai_repair_as_new_request", "ai_thinking_off", "ai_thinking_off_photo_sheets", "ai_parallel_props", "ai_parallel_prep", "ai_parallel_finish", "ai_sentence_trim",
        "ai_schema_prose_off", "ai_s1_cache_staged_only", "ai_skip_encyclopedia_personal", "ai_describe_schema", "board_scenes_in_any_video")
NUMBER = {"ai_word_target_bias": (0.0, 0.4)}   # name -> (lowest, highest)

_lock = threading.Lock()
_state: Dict[str, Any] = {}


def clean(values: Any) -> Dict[str, Any]:
    """Only known knobs, only values that switch something on: True for a switch, a number inside its range (and above 0) for a number. Anything else is dropped."""
    out: Dict[str, Any] = {}
    if not isinstance(values, dict):
        return out
    for name in BOOL:
        if values.get(name) is True:
            out[name] = True
    for name, (lo, hi) in NUMBER.items():
        v = values.get(name)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo < float(v) <= hi:
            out[name] = round(float(v), 4)
    return out


def from_config(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the launcher writes into a request: the knobs that are on in the plans config (common/plans.config())."""
    return clean(cfg or {})


def set(values: Any) -> Dict[str, Any]:   # noqa: A001 - reads as ai_knobs.set(...)
    """The knobs of THIS run (the start of every handler that calls a model): a warm function never keeps the last request's answer."""
    new = clean(values)
    with _lock:
        _state.clear()
        _state.update(new)
    return dict(new)


def current() -> Dict[str, Any]:
    with _lock:
        return dict(_state)


def on(name: str) -> bool:
    return _state.get(name) is True


def number(name: str) -> float:
    v = _state.get(name)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def thinking(default: Any = None, name: str = "ai_thinking_off") -> Any:
    """The `thinking` argument of a small call: "off" when the knob is on, else `default` (None = the request carries no thinking field, as before)."""
    return "off" if on(name) else default


def thinking_kw(name: str = "ai_thinking_off") -> Dict[str, Any]:
    """`**thinking_kw()` in a call to llm.complete: {"thinking": "off"} when the knob is on, nothing otherwise (the call is then exactly the call it was)."""
    return {"thinking": "off"} if on(name) else {}
