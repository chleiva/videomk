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

R424 (docs/MEDIA_INVARIANT_R424.md) rides on the same road, read by the timeline step (engine/timeline.py):
    media_invariant_on             a picture scene never renders as a bare text card: the pre-render check lists the ones without verified media and repairs them (map, merge, backdrop)
    text_backdrops_on              a real background under title-like scenes (engine/backdrop_plan.py, engine/backdrop.py)

R426 (docs/STYLE_ROW_R426.md) rides on the same road, read by the plan step (engine/visual_style.py `for_request`) and stored in the plan as `visual_style`:
    visual_style_on                the visual style of the video (Style row): overlays on pictures and text scenes, planner line; off = today's look

R432 (docs/TEXT_CONTRAST_R432.md) rides on the same road, read by the timeline step (engine/timeline.py, written into the timeline as `text_contrast`):
    text_contrast_on               text drawn over a picture (big word, credit line, dynamic pop word and captions) gets a contrast guarantee: a soft local scrim, a frosted blur where the picture is busy, the big word in the calmest third

R425 (docs/VISUAL_QUALITY_R423.md, slice S3) rides on the same road:
    maps_v2_on                     maps v2: `map` on the menu of short-form videos, caps of 5 (long) and 2 (short) map scenes, the place-noun pass (engine/place_nouns.py) that adds a map scene or a locator inset, and the map element's v2 look

R434 (docs/SKETCHBOARD_LAYOUT_R434.md) rides on the same road, read by the timeline step (engine/timeline.py), which writes `sketchboard_layout: "v3"` into the timeline of a sketchboard video:
    sketchboard_layout_v3_on       one stable, larger stage for sketchboard videos (characters of one size low on one baseline, a bigger board, front-facing shoes); off = today's layout

R436 (docs/PRESENTER_CHARACTERS_R436.md) rides on the same road, read by the launcher (which ids a request may name) and by the plan step (engine/presenter_policy.clean_option):
    presenter_humans_on            the five human presenters (amara, elena, daniel, kenji, samuel) may be named in `presenter` / `cast`; off = refused as unknown values, not listed (hidden until the owner approves)

R541 (docs/DIAGRAM_V3_R541.md) rides on the same road, read by the beat step (the planner rule) and the timeline step (engine/diagram_v3_plan.py):
    diagram_v3_on                  diagrams, versus, lists and icon rows are drawn as diagram v3 (hero, cards, thick tracks, frosted cards over a relevant picture); a weak diagram is converted; off = today's frames, byte for byte

R556 (docs/WATERMARK_MADE_WITH_R556.md) rides on the same road, read by the timeline step (engine/timeline.with_made_with), which writes the line into the timeline's watermark:
    watermark_made_with_on         the VideoMK lockup shows a small 'Made with' line (video language) over its word; none / custom untouched; off = today's frames, byte for byte

R431 (docs/FLOW_V2_R431.md) rides on the same road, read by the timeline step (engine/flow_plan.py):
    flow_v2_on                     flow scenes (the `diagram` scene) are drawn as a journey path, ribbon timeline, staircase, hub or loop, story cards or glass chips, chosen from the content, the frame and the style; off = today's diagram, byte for byte

R427 (docs/SOURCING_V2_R427.md) rides on the same road, read by the beat step (engine/stock.py):
    sourcing_v2_on                 picture sourcing waterfall: Wikipedia/Commons by named entity, Openverse relaxed with query variants, then the other stock sources
    sourcing_allow_by_sa           also CC BY-SA pictures (OFF everywhere pending counsel; only read with sourcing_v2_on)

R430 (docs/SILKROAD_FINDINGS_R430.md) adds no knob; it rides on the existing ones:
    sourcing_v2_on                 also: the backdrop reuse policy (engine/backdrop_plan.py), the reviewer's place/period/photograph-over-diagram rules and second choices (engine/stock.py), the name ladder
                                   (engine/query_rewrite.py, engine/wiki_media.py), 7 s beats and the density note of the visual-topic prompt (engine/plan.py, engine/v3/prompts/genres.py)
    maps_v2_on                     also: the gazetteer of places of history and the tolerant pins of a v2 map (engine/scenes/elements/_resolve.py, maps.py)
    media_invariant_on             also: the timeline and flow checks of a finished plan (engine/scene_checks_r430.py)

R437 (docs/PRESENTER_BACKDROPS_R437.md) rides on the same road, read by the plan step (common/vector_catalog.load_index lists the presenter backdrops only with it):
    presenter_backdrops_on         the catalog also offers the five business-casual presenter backdrops (open office, glass meeting room, home office, co-working loft, neutral studio), 4 shapes each; off = the catalog as it was

R447 (docs/SCENE_I18N_R447.md) rides on the same road, read by the timeline step (engine/timeline.py, written into the timeline as `scene_i18n`):
    scene_i18n_on                  the labels engine scenes draw (definition footer ORIGIN / EXAMPLE, chart, table, timeline, versus and other captions) are in the video's language (EN ES FR DE PT IT, English for the rest), and a definition's `example` / `origin` that is not one is shown under a neutral label ("Note") or dropped; off = today's frames, byte for byte

docs/AI_FLOW_REDESIGN.md (slices 1 and 2) rides on the same road, read by the plan step (engine/handlers/plan_handler.py):
    delivery_record_on             slice 1: the delivery record (asked, delivered, why) is built from what the plan step already did, stored with the plan and on the video row, returned by GET video. OFF by default
    creative_brief_on              slice 2: the Creative Brief (common/creative_brief.py): one negation-aware reading of the request's words, resolved with the form by code, read by every stage. OFF by default: the old readers
    creative_brief_model_on        slices 3 and 4: the request reading call (common/brief_reading.py): ONE small structured model call reads the whole request into the brief (the keyword rules are its fallback), the planner's first small call and the look classifiers are answered from it, and no small step cuts the request to its first characters. Needs creative_brief_on. OFF by default
    enumeration_check_on           A14: what the creator ENUMERATED ("six companies - Amazon, Apple, ..."): the reading call's typed `enumeration` field (and a keyword fallback), checked against the script inside the repair rounds (another count, a named item left out, an item added) and said in the delivery record and the review's lines. Needs creative_brief_on and degrade_ladder_on. OFF by default
    degrade_ladder_on              slice 6: the repair rounds also get "the brief asked for ..." problems (needs creative_brief_on); a chart, map, equation or diagram the checks refuse walks a ladder (simpler variant, another visual with the same information, text card last) and every rung is a typed note; a valid script within 10 % of its length is delivered with a note, beyond that ONE more repair round, then fail and refund. OFF by default

docs/NARRATION_PACE.md (AI flow slice 8) rides on the same road, read by the plan step (common/creative_brief.py, engine/handlers/plan_handler.py) and the beat step (engine/handlers/beat_handler.py):
    narration_off_on               "No narration" (`voice: "none"` or the words): no speech is made, the captions carry the words (forced on), the scene lengths are the reading time of the script. OFF by default
    pace_on                        Pace slower / faster (`pace` or the words): the speech is time-stretched by about 15 % (pitch kept) and everything after it is measured on the stretched audio. OFF by default

R428 (docs/SFX_LIBRARY_R428.md) rides on the same road, read by the timeline step (engine/handlers/timeline_handler.py) and the audio step (engine/pipeline.py):
    sfx_library_on                 the sparse sound-effects library (engine/sfx_library.py): a few clean effects at chapter starts and visible events, quiet and ducked under speech. OFF everywhere until the owner has listened

R500 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md) rides on the same road, read by the plan step (engine/plan.expected_words):
    short_budget_up_on             a short-form (under a minute) English or Spanish video with no uploaded photos is counted at the measured speaking rate (SHORT_WORDS_PER_S, SHORT_SPEECH_SHARE), so the speech fills about 0.8 of the asked length. OFF by default

R461 (docs/FACT_CHECK_COVERAGE_R461.md) rides on the same road, read by the plan step (engine/v3/small.py `grounding_check_and_rewrite`, engine/quality.py `ground_check`):
    grounding_all_beats_on         the grounding check covers EVERY beat, in batches of 14 (off = the 14 beats with the most candidates, as before). OFF everywhere: it adds paid calls on long videos and has no credit price yet (R358)

R521 (docs/PICTURES_CHOICE_BUILD_R521.md) rides on the same road, read by the launcher (the form field), the plan step (engine/v3/director.py, stages.sheet_problems) and the beat step:
    pictures_choice_on             Pictures On / Off / Auto: chosen pictures are delivered (a floor in the repair rounds), Off drops photographs, clips and generated pictures, Auto is On except a code list. ON on QA, OFF in production

R537 (docs/LANGUAGES.md "Numbers on screen") rides on the same road, read by the timeline step (engine/timeline.py, engine/number_localise.py):
    number_localise_on             every number the planner wrote as free text for the screen (stat card, big word, chart and table labels, dates, kickers) is drawn in the video's language
                                   format ('1.2 km³' -> '1,2 km³' in German; separators only, never a digit). ON on QA, OFF in production; off = the timeline byte for byte as before
R536 (docs/ANIMATION_SETS_R536.md) rides on the same road, read by the launcher (`cast_set`, the words that ask for animated characters), capabilities and the plan step (engine/art_direction.py):
    animation_sets_on              two animation sets, Cartoon (the old ten on drawn places) and Presenters (the five humans in the five rooms): the set is chosen, derived from the characters, or picked by a fixed rule; Automatic never mixes the two worlds. ON on QA, OFF in production
"""
import threading
from typing import Any, Dict, Optional

BOOL = ("ai_repair_as_new_request", "ai_thinking_off", "ai_thinking_off_photo_sheets", "ai_parallel_props", "ai_parallel_prep", "ai_parallel_finish", "ai_sentence_trim",
        "ai_schema_prose_off", "ai_s1_cache_staged_only", "ai_skip_encyclopedia_personal", "ai_describe_schema", "board_scenes_in_any_video", "media_invariant_on", "text_backdrops_on", "maps_v2_on", "visual_style_on")
BOOL += ("sourcing_v2_on", "sourcing_allow_by_sa")   # R427 (a separate statement: no overlap with the other slices' lines)
BOOL += ("text_contrast_on",)   # R432 (a separate statement, same reason)
BOOL += ("sketchboard_layout_v3_on",)   # R434 (a separate statement)
BOOL += ("presenter_humans_on",)   # R436 (a statement of its own)
BOOL += ("flow_v2_on",)   # R431 (a separate statement)
BOOL += ("diagram_v3_on",)   # R541 (a statement of its own)
BOOL += ("watermark_made_with_on",)   # R556 (a statement of its own)
BOOL += ("sfx_library_on",)   # R428 (a statement of its own)
BOOL += ("presenter_backdrops_on",)   # R437 (a statement of its own)
BOOL += ("scene_i18n_on",)   # R447 (a statement of its own)
BOOL += ("cutout_v2_on",)   # R491 (a statement of its own): the better person cut-out (docs/CUTOUT_QUALITY_R491.md); read by the plan step (engine/recording_split.attach_plan writes `matte: v2` into the split layer)
BOOL += ("grounding_all_beats_on",)   # R461 (a statement of its own)
BOOL += ("creative_brief_on",)   # slice 2 of docs/AI_FLOW_REDESIGN.md (a statement of its own): the Creative Brief (common/creative_brief.py)
BOOL += ("delivery_record_on",)   # slice 1 of docs/AI_FLOW_REDESIGN.md (a statement of its own): the plan step builds and stores the delivery record (common/delivery.py)
BOOL += ("degrade_ladder_on",)   # slice 6 of docs/AI_FLOW_REDESIGN.md (a statement of its own): brief problems in the repair rounds and the degrade ladder (engine/degrade.py, engine/brief_problems.py)
BOOL += ("narration_off_on", "pace_on")   # slice 8 of docs/AI_FLOW_REDESIGN.md (a statement of its own): No narration and Pace (docs/NARRATION_PACE.md)
BOOL += ("short_budget_up_on",)   # R500 (a statement of its own): the short-form English/Spanish word budget at the measured speaking rate (engine/plan.expected_words)
BOOL += ("enumeration_check_on",)   # A14 of docs/AI_FLOW_REDESIGN.md (a statement of its own): what the creator enumerated, read and checked (common/enumeration.py, engine/brief_problems.py)
BOOL += ("creative_brief_model_on",)   # slices 3 and 4 of docs/AI_FLOW_REDESIGN.md (a statement of its own): the request reading call fills the brief (common/brief_reading.py), the plan step's small decisions come from it, no small step cuts the request
BOOL += ("pictures_choice_on",)   # R521 (a statement of its own): the creator's picture choice, On / Off / Auto (common/pictures_choice.py); read by the launcher, the plan step and the beat step
BOOL += ("brief_reader_on",)   # R559 (a statement of its own): the brief reader's safety net after the script and the dialogue's short turns (common/brief_reader.py); the reading itself is made by the launcher and the review
BOOL += ("number_localise_on",)   # R537 (a statement of its own): numbers in drawn free text in the video's language (engine/number_localise.py)
BOOL += ("animation_sets_on",)   # R536 (a statement of its own): the two animation sets Cartoon and Presenters (common/animation_sets.py); read by the launcher (the form field), capabilities and the plan step (engine/art_direction.py)
BOOL += ("narration_cjk_on", "voice_longform_on")   # 4 Dec 2026 (owner order, a statement of its own): Korean and Japanese narration; every voice at Polly's best engine (engine/voices.cjk_on, longform_on)
NUMBER = {"ai_word_target_bias": (0.0, 0.4),
          # R359 (docs/MIX_LOOK_R359.md, "Generosity"): more and better stock candidates. 0 / absent = today's number. Every one is a runtime knob (common/plans.py), no deploy.
          "stock_clip_pool": (0.0, 24.0), "stock_clip_tries": (0.0, 6.0), "stock_verify_min_score": (0.0, 7.0), "stock_photo_pool": (0.0, 10.0), "stock_images_per_minute": (0.0, 16.0),
          # R377 (docs/VIDEO_MATTING_R344.md, section 8): the cut-out's edge. 0 / absent = the code default (1.0 px / 1.0); use 0.01 for "off"
          "cutout_edge_choke_px": (0.0, 4.0), "cutout_edge_decontam": (0.0, 1.0)}   # name -> (lowest, highest)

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


# ---- R359: the generosity knobs. Each returns today's number while its knob is off, so a run without the knobs is exactly what it was.
def stock_clip_pool(default: int = 12) -> int:
    """Footage candidates the reviewer sees (default 12): 12 to 24 when the knob is on."""
    n = int(number("stock_clip_pool"))
    return n if n >= default else default


def stock_clip_tries(default: int = 3) -> int:
    """Downloads and strict checks tried, best first, for one scene before it falls back to a photo (default 3): up to 6."""
    n = int(number("stock_clip_tries"))
    return n if n >= default else default


def stock_verify_min_score(default: int = 7) -> int:
    """The score (0-10) the strict footage check must give: 7 today; the knob may lower it to 5, 6 (never raises it, never below 5)."""
    n = int(number("stock_verify_min_score"))
    return n if 5 <= n < default else default


def stock_photo_pool(default: int = 6) -> int:
    """Photo candidates the reviewer is shown (default 6): up to 10."""
    n = int(number("stock_photo_pool"))
    return n if n >= default else default


def stock_images_per_minute(default: float = 10.0) -> float:
    """Stock photographs per video minute the planner may use (default 10): up to 16."""
    n = number("stock_images_per_minute")
    return n if n >= default else default
