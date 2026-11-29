"""Planner v3 prompt text (docs/ENGINE_V3_PROMPTS.md). Pure functions of plain inputs: no model call, no I/O, nothing from the v2 prompt text.

    core.CORE_PROMPT             the static beat-sheet prompt (<= 7,000 characters)
    menu.scene_menu(case)        one line for each scene type this video may use; menu.allowed_scene_types(case) is the same list as ids (the schema's enum)
    specs.scene_specs(types)     the props spec of the chosen types only (the props stage); registry-generated
    snippets.*                   look, format, language, voices, dialogue, own photos, own clips, vague request, length
    genres.genre_guide(ids)      one trimmed craft guide (<= 1,000 characters)
    music.*                      the small music call and its one answer shape
    whiteboard.board_pass_system the whiteboard board pass (whiteboard looks only)
    assemble.beat_sheet_prompt   all of the above for the beat-sheet call
"""
from .assemble import BeatSheetPrompt, beat_sheet_prompt
from .case import Case, case_from_v2
from .core import CORE_PROMPT, core_prompt
from .genres import craft_guide, genre_guide, genre_ids, music_hint
from .menu import allowed_scene_types, scene_menu
from .music import compact_catalogue, music_system, music_user, parse_music_answer
from .specs import props_system, scene_specs, type_spec
from .whiteboard import board_pass_system
from . import treatment
from .treatment import TREATMENT_PROMPT

__all__ = ["BeatSheetPrompt", "beat_sheet_prompt", "Case", "case_from_v2", "CORE_PROMPT", "core_prompt", "genre_guide", "genre_ids", "music_hint", "allowed_scene_types", "scene_menu",
           "compact_catalogue", "music_system", "music_user", "parse_music_answer", "props_system", "scene_specs", "type_spec", "board_pass_system"]
