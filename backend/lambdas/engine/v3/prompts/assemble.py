"""The beat-sheet call, assembled from the parts. No model call, no I/O: `beat_sheet_prompt` takes what `engine.director.direct` has when it writes the v2 prompt and returns the two
strings plus the size of each part (for the budget tests and for cost logs).

    system = core + menu + the look's rules          <- fixed for a look, format and set of pictures: the cached prefix
             CACHE_BREAK
             the look's details (this cast, this many lines)   <- only for the cartoon look
    user   = the request, the length, the pictures it may use, the format, the language, the voices, the genre guide,
             the brief, the person's photos and clips, the grounding notes."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import ai_knobs

from ...llm import CACHE_BREAK
from ...scenes import media_slot
from . import genres, menu as menu_mod, snippets
from .case import Case
from .core import core_prompt


@dataclass
class BeatSheetPrompt:
    system: str
    user: str
    parts: Dict[str, int]          # name -> characters, for budgets and logs
    scene_types: List[str]         # the menu's ids: the schema's `scene_type` enum is built from the same list

    @property
    def chars(self) -> int:
        return len(self.system) + len(self.user)


def _own_sound(video_assets: Optional[List[Dict[str, Any]]], minutes: float, has_photos: bool) -> Tuple[float, int]:
    """R256: (seconds, beats) of the person's own sound that plays alone (clips and moments with speech): the length line subtracts it from the narration. (0.0, 0) with no video."""
    if not video_assets:
        return 0.0, 0
    from ... import clip_capacity
    return clip_capacity.own_sound(video_assets, minutes, has_photos)


def _span(photos: Optional[List[Dict[str, Any]]], video_assets: Optional[List[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """R256: when the person's own pictures were captured (first and last date, calendar days): the true duration of the trip as data for the writer. None when fewer than half are dated."""
    from ... import curate
    return curate.capture_span(photos or [], video_assets)


def _timeline(photos: Optional[List[Dict[str, Any]]], video_assets: Optional[List[Dict[str, Any]]], options: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """R296: the moments of the person's photos and videos (common/timeline.build), when the knob is on and most items have a capture time (curate.DATED_SHARE); None otherwise (the catalogue is as it was)."""
    if not (photos or video_assets) or (options or {}).get("timeline_off"):   # R404: a request of videos only has its moments too (it had none: the clips were listed in the order they were attached)
        return None
    from ... import curate
    tl = curate.timeline_of(photos or [], video_assets)
    return tl if tl["dated_share"] >= curate.DATED_SHARE else None


def beat_sheet_prompt(topic: str, notes: str, minutes: float, case: Case, *, language: str = "en", region: Optional[str] = None, today: Optional[str] = None,
                      photos: Optional[List[Dict[str, Any]]] = None, story: Optional[Dict[str, Any]] = None, video_assets: Optional[List[Dict[str, Any]]] = None,
                      options: Optional[Dict[str, Any]] = None, skill_ids: Sequence[str] = (), max_images_per_minute: Optional[float] = None,
                      frame: Optional[Dict[str, Any]] = None, poly_speakers: Optional[Dict[str, str]] = None, poly_translation: bool = True,
                      dialogue: Optional[bool] = None, visual_topic: Optional[bool] = None, treatment: str = "") -> BeatSheetPrompt:
    """`skill_ids` are the producer's picks (`engine.skills.select`), `dialogue` whether the request asks for people talking (default: `snippets.wants_dialogue(topic)`), `visual_topic` the small
    decision step's flag (default: the guide's own). `treatment` (planner v3 with the treatment on, docs/ENGINE_V3_TREATMENT.md): the producer's plan as text, the writer's main input; the notes passed
    are then the pages it drew on, the angle is its own (no vague-request rule) and the notes are for exact numbers and names. Empty: the prompt is exactly what it was. Everything not listed is derived from `case`."""
    from ... import plan as plan_mod
    menu_text = menu_mod.scene_menu(case)
    look = snippets.look_snippet(case)
    core_text = core_prompt()   # (R308: without the JSON shape when the knob `ai_schema_prose_off` is on; otherwise the constant CORE_PROMPT)
    static = "\n\n".join(p for p in (core_text, menu_text, look) if p)
    details = snippets.look_details(case, minutes)
    system = static + CACHE_BREAK + (("\n\n" + details) if details else "")

    slots = plan_mod.photo_slots(photos, story)
    own_s, own_n = _own_sound(video_assets, minutes, bool(photos))
    own_look = case.look in ("whiteboard", "cartoon")
    wants_talk = (snippets.wants_dialogue(topic) if dialogue is None else dialogue) and not own_look and not poly_speakers
    pieces = [
        ("request", f"Topic: {topic}"),
        ("length", snippets.length_snippet(minutes, slots, language, own_s, own_n)),
        ("budget", snippets.photo_budget_snippet(minutes, max_images_per_minute, case)),
        ("today", snippets.today_snippet(today)),
        ("format", snippets.format_snippet(options, minutes, case)),
        ("style", snippets.style_snippet(options, case, skill_ids)),   # R426: empty unless the Style knob is on (the prompt is then what it was)
        ("language", "" if poly_speakers else snippets.language_snippet(language)),
        ("voices", "" if (own_look and case.conversation) or poly_speakers else snippets.voices_snippet(language, region)),
        ("dialogue", snippets.dialogue_snippet(language) if wants_talk else ""),
        ("polyglot", snippets.polyglot_snippet(poly_speakers, language, minutes, translation=poly_translation) if poly_speakers else ""),
        ("genre", genres.genre_guide(skill_ids, case, visual_topic=visual_topic)),
        ("vague", "" if treatment else snippets.vague_snippet(topic)),
        ("brief", snippets.brief_snippet(options)),
        ("photos", snippets.photos_snippet(photos, story, minutes, _span(photos, video_assets), _timeline(photos, video_assets, options),
                                           **({"words": snippets.given_words(minutes, slots, language, own_s, own_n)} if ai_knobs.number("ai_word_target_bias") > 0 else {})) if photos else ""),   # R308 (F4): each chapter's share of the words, as data
        ("clips", snippets.clips_snippet(video_assets or [], frame or {"aspect": case.aspect}, tl=_timeline(photos, video_assets, options), headers=not photos) if video_assets else ""),
        ("media_look", media_slot.look_note(menu_mod.allowed_scene_types(case), bool(photos), bool(video_assets)) if case.look == "cartoon" else ""),   # R246: where the person's media goes in a look without image/clip
        ("treatment", treatment),
        ("notes", snippets.notes_snippet(notes, treatment=bool(treatment))),
        ("go", "Return the JSON beat sheet now."),
    ]
    user = "\n\n".join(text for _, text in pieces if text)
    sizes = {"core": len(core_text), "menu": len(menu_text), "look": len(look) + len(details), **{name: len(text) for name, text in pieces if text}}
    return BeatSheetPrompt(system=system, user=user, parts=sizes, scene_types=menu_mod.allowed_scene_types(case))
