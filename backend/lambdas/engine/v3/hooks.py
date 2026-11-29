"""Planner v3: the small calls, each behind ONE thin named wrapper (docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.1 and 5, work package 5).

WP3 (this file) puts every small call of the director here and delegates to the v2 implementations unchanged; the director never calls them directly. WP5 replaces the BODIES
(art direction and the grounding rewrite on Sonnet low, one structured S0 call with thinking off, the polyglot finish on Sonnet low ...) without touching the director.

The `ask` the director hands to a hook is `ask(system, user, max_tokens=...) -> text` on Haiku 5.5 at low effort with THINKING OFF (stages.Run.small): one-word answers inside a small
max_tokens no longer come back empty. `ask_big` / `ask_review` are the Sonnet text callables of the Plan step (the v2 closures), used only where the v2 code still wants them.

v3 rule (tests/test_planner_switch.py): this module uses v2's deterministic code and its small-model callers, never the v2 director prompt text.
"""
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .. import art_direction as _art, background as _background, language as _lang, length as _length, polyglot as _polyglot, quality as _quality, skills as _skills
from .. import vector_policy as _vector, whiteboard_policy as _wb

Ask = Callable[..., str]   # (system, user, max_tokens=...) -> text


# ---------------------------------------------------------------------------------------------- S0: the request
def language_and_variant(prompt: str, region: Optional[str], ask: Ask) -> Tuple[str, Optional[str]]:
    """(language code, variant tag like 'es-ES' or None): v2's detector (a sure word count keeps its language; one small reply otherwise)."""
    return _lang.detect_variant(prompt, lambda s, u: ask(s, u, 20), region)


def producer(prompt: str, minutes: float, ask: Ask) -> List[str]:
    """Which craft guides apply (at most two ids; the default guide when the answer is unusable): v2's producer."""
    return _skills.select(prompt, lambda s, u: ask(s, u, 120), minutes)


VISUAL_SYSTEM = ("You decide whether a video request is about things people mostly SEE as real pictures or footage: places, nature, animals, travel, food, history of how things looked, "
                 "a person's or a city's story, how something looks or moves. Ideas, numbers, processes, money, software, science of the invisible and arguments are not. "
                 "Reply with ONLY yes or no.")


def visual_topic(prompt: str, skill_ids: Sequence[str], ask: Ask) -> Optional[bool]:
    """The flag that drives the push towards photographs and clips (WP1 risk 1): True when the topic is a visual one, None when it is not or the call failed (the guide's own flag then decides).
    A guide that is itself a visual one needs no call."""
    from .prompts import genres
    known = genres.load()
    if any(known[i].visual_topic for i in skill_ids if i in known):
        return True
    try:
        answer = ask(VISUAL_SYSTEM, f"Request: {str(prompt or '')[:500]}", 5)
    except Exception:   # noqa: BLE001 - an improvement, never a requirement
        return None
    return True if re.match(r"\s*yes\b", str(answer or ""), re.I) else None


# ---------------------------------------------------------------------------------------------- the look
def polyglot_extract(prompt: str, options: Optional[Dict[str, Any]], *, main: str, ask: Ask) -> Any:
    """Characters that speak different languages (engine/polyglot.py): None unless the request asks for it."""
    return _polyglot.extract(prompt, options, main=main, ask=lambda s, u: ask(s, u, 400))


def art_direction(prompt: str, *, options: Optional[Dict[str, Any]], decide_options: Optional[Dict[str, Any]], skill_ids: List[str], photos: Any, research_mode: str, minutes: float,
                  language: str, expected_beats: int, vector_search: Any, ask: Ask) -> Tuple[Any, Any, Any, Any]:
    """(direction, cartoon-scene policy, whiteboard policy, presenter policy): ONE look for the whole video, decided before a word is written (v2's decision and policies).
    `decide_options` are the options the look is decided from (the polyglot request may have shaped them), `options` those the policies read."""
    direction = _art.decide(prompt, options=decide_options, skill_ids=skill_ids, photos=photos, research_mode=research_mode, minutes=minutes, language=language, ask=lambda s, u: ask(s, u, 320))
    vpolicy, wpolicy, ppolicy = _art.policies(direction, prompt, options=options, skill_ids=skill_ids, minutes=minutes, expected_beats=expected_beats, language=language,
                                              vector_search=vector_search, ask=(lambda s, u: ask(s, u, 160)) if _vector.enabled() else None)
    return direction, vpolicy, wpolicy, ppolicy


# ---------------------------------------------------------------------------------------------- after the script
def grounding_check_and_rewrite(plan: Dict[str, Any], written_from: Sequence[str], ask: Ask, *, request: str, brief: str, review_claims: bool) -> Dict[str, Any]:
    """Flags narration with specifics the notes do not support and rewrites those sentences (v2's check: one small call, fail-open)."""
    return _quality.ground_check(plan, written_from, lambda s, u, n=4500: ask(s, u, n), request=request, brief=brief, review_claims=review_claims)


def polyglot_finish(plan: Dict[str, Any], poly: Any, ask: Ask) -> List[str]:
    """Each line in its speaker's language, translations, the audit (v2's finish)."""
    return _polyglot.finish(plan, poly, lambda s, u: ask(s, u, 3000))


def background_choice(prompt: str, plan: Dict[str, Any], ask: Ask, loops: Any, wish: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The moving background (v2's choice: a stated wish wins, else one small call, else the mood)."""
    return _background.choose(prompt, plan, lambda s, u: ask(s, u, 300), loops=loops, wish=wish)


def length_extension(plan: Dict[str, Any], target_seconds: float, ask_big: Callable[..., str], *, max_beat_words: int, notes: str) -> Dict[str, Any]:
    """A script too short for the length asked is lengthened once, existing sentences kept (v2's step on the Plan step's script model)."""
    return _length.extend_script(plan, target_seconds, ask_big, max_beat_words=max_beat_words, notes=notes)


def music_choice(chat_text: Callable[..., str], tracks: Sequence[Dict[str, Any]], plan: Dict[str, Any], minutes: float, skill_ids: Sequence[str]) -> Optional[Dict[str, Any]]:
    """S4: the music of the finished script, one small structured call from the catalogue (the WP1 music prompt); None when there is no catalogue or no usable answer (a video without music,
    as in v2). `chat_text(system, user, schema)` is the director's Haiku call with thinking off and structured output."""
    from . import schemas
    from .prompts import genres, music as music_prompts
    if not tracks:
        return None
    beats = plan.get("beats") or []
    chapters = [{"beat": i + 1, "title": b["chapter"]} for i, b in enumerate(beats) if b.get("chapter")]
    pauses = [i + 1 for i, b in enumerate(beats) if b.get("silent")]
    opening = next((str(b.get("narration") or "") for b in beats if b.get("narration")), "")[:160]
    user = music_prompts.music_user(str(plan.get("title") or ""), str(plan.get("mood") or "calm"), minutes, chapters if len(chapters) > 1 else None, pauses=pauses,
                                    hint=genres.music_hint(list(skill_ids)), opening=opening)
    try:
        text = chat_text(music_prompts.music_system(tracks), user, schemas.music_schema([t["id"] for t in tracks]))
    except Exception:   # noqa: BLE001 - music is never worth a failed video
        return None
    return music_prompts.parse_music_answer(text, len(beats), {t["id"] for t in tracks})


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


def whiteboard_board_pass(run: Any, unit: Any, sheet: Dict[str, Any], idxs: List[int]) -> Tuple[Dict[int, Dict[str, Any]], List[Dict[str, Any]], int]:
    """S2 of a whiteboard video (engine/v3/whiteboard.py): the WP1 board prompt, the retrieved drawings, Sonnet 5.5 medium, free JSON read tolerantly. -> (props by beat number, problems, rounds)."""
    from . import whiteboard as v3_whiteboard
    return v3_whiteboard.board_pass(run, unit, sheet, idxs)


def whiteboard_review(plan: Dict[str, Any], policy: Any, ask: Callable[..., str], language: str, *, calls: Any = None, sessions: Any = None) -> List[str]:
    """The self-check of the finished boards. With `calls` (the v3 director's model seam) it is v3's score loop (engine/v3/whiteboard.py: v2's deterministic score and repairs, a patch of only the
    failing boards in the board-pass conversation, Sonnet medium, at most 2 rounds, v2's final repair for what still fails). Without `calls` it is v2's own review (one rewrite through `ask`)."""
    if calls is None:
        return _wb.review(plan, policy, ask, language)
    from . import whiteboard as v3_whiteboard
    return v3_whiteboard.review(plan, policy, calls, language, sessions)
