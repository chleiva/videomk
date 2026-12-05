"""The planner (v3; the only one since R210): from a request to a validated plan (docs/ENGINE_V3_REVIEW_2026-11-29.md section 4).

    S0   language, variant, producer, visual topic            ONE structured call, Haiku 5.5 low, thinking OFF           hooks.small_decisions
         research                                              unchanged (encyclopedia, or the web agent, its history cached)
         look (art direction, policies), polyglot request      Sonnet low (v2's decisions)                             hooks.art_direction / polyglot_extract
    S1   beat sheet  -> checks -> S1r patch of the failing beats only (cached conversation, at most 2 rounds)      stages.write_beat_sheet
    S2   scene props -> checks -> S2r patch of the failing scenes only                                            stages.write_props
    S3   assembly through plan.validate_plan, then every deterministic step around the model (policies, enforce_opening, length fit ...)
    S4   music from the catalogue                              hooks.music_choice

The plan that comes out is what the Beats, Timeline and Render steps, the editor and the edits read; `plan["planner"]` is "v3". When a stage cannot deliver (the answer is not a beat sheet, a hard check
still fails after the patch rounds, the API refuses a schema, any exception) the exception goes up and the Plan step fails: the video is refunded and can be resumed, and what was already paid for
(every answer, the research) is in the checkpoint (engine/v3/checkpoint.py), so the resume asks only what was never answered. What the failed calls cost is attached to the error as `v3_spend`.
"""
import copy
import dataclasses
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

import os

from .. import (art_direction, background, board_scenes, media_plan, own_media, length as length_mod, plan as plan_mod, polyglot as polyglot_mod, presenter_policy, research, researcher, staged as staged_mod, vector_policy,
                voices, whiteboard_policy)
from .. import language as lang_mod
from .. import quality as quality_mod   # slice 9: the knob of the every-scene check
from .. import brief_problems, degrade   # slice 6 of docs/AI_FLOW_REDESIGN.md: the degrade ladder and the brief checks (knob `degrade_ladder_on`; off: never called)
from common import ai_knobs, creative_brief, pictures_choice
from common.delivery import note as _note   # slice 1 of docs/AI_FLOW_REDESIGN.md: typed codes on the plan step's notes
from ..netsafe import quality_fixes
from . import checkpoint as checkpoint_mod, hooks, prompts, stages

PLANNER = "v3"

SHORT_PHOTO_INTRO_S, SHORT_PHOTO_OUTRO_S = 1.0, 1.5   # the same under a minute (15, 30, 45 s): the music-only frame is 2.5 s, not 6 (plan.SHORT_PHOTO_FRAME_S)
PHOTO_INTRO_S = 2.5   # seconds of music and pictures before the first word of a video made from the user's photos
PHOTO_OUTRO_S = 3.5   # seconds of music alone after the last word
SHORT_RESEARCH_BUDGET = researcher.Budget(max_iterations=3, max_searches=2, max_reads=1, max_seconds=30.0)   # a video under a minute: one or two searches, one page
SHORT_NOTES_CHARS = 2500   # grounding notes for a video under a minute (15 seconds is about 30 words)


def own_material(photos: Any, video_assets: Any) -> List[str]:
    """Slice 9: the creator's own material as text, for the fact check of a video made with their media: each photo's caption and place, each clip's summary and spoken words
    (what the plan step already read from them; no new reading, no model)."""
    out: List[str] = []
    for p in photos or []:
        if isinstance(p, dict):
            out.append(" ".join(str(p.get(k) or "") for k in ("caption", "where")).strip())
    for a in video_assets or []:
        if isinstance(a, dict):
            out.append(" ".join([str(a.get("summary") or "")] + [str(x.get("text") if isinstance(x, dict) else x) for x in (a.get("lines") or [])]).strip())
    return [t for t in out if t]


def fit_to_target() -> bool:
    """The deterministic length steps (engine/length.py) are on unless FIT_TO_TARGET=0."""
    return os.environ.get("FIT_TO_TARGET", "1") != "0"

_CODE_TOPIC = re.compile(r"\b(code|coding|programming|python|javascript|typescript|java|rust|golang|sql|html|css|git|api|function|algorithm|script|command line|terminal|bash|c\+\+|c#|código|programación|programar)\b", re.I)


def code_topic(prompt: str, skill_ids: List[str]) -> bool:
    """A coding topic: under a minute the menu still offers `code` for it (WP1 risk 3). The simplest mechanism: the producer's guide, or a code word in the request, adds `code` to the short-form menu
    (`Case.keep`); nothing else about the short-form rules changes."""
    return "coding-tutorial" in skill_ids or bool(_CODE_TOPIC.search(prompt or ""))


class Prefetch:
    """R308 (audit F26), knob `ai_parallel_prep`: the first small steps of the planner started EARLY, while the Plan step still reads the person's photos (the contact sheets and the story take
    5 to 15 s and none of these steps needs them): the S0 call, and, when no web research can run for this request, the encyclopedia queries and the fetch.

    Nothing about the calls changes: the same hook, the same arguments, the same checkpoint, and their cost goes to the ledger `direct` then uses as its own (so the video's cost record is the
    same). `direct` waits for it before anything else and uses each result only when it is for exactly the input it would have asked with (`s0_for`, `notes_for`); otherwise, and when the early
    work raised, it asks in line as it always did, so a failure is handled where and how it was."""

    def __init__(self, prompt: str, *, minutes: float, region: Optional[str], language: Optional[str], options: Optional[Dict[str, Any]], notes: bool,
                 chat: Optional[stages.Chat] = None, checkpoint: Optional[checkpoint_mod.Checkpoint] = None) -> None:
        self.ledger = stages.Ledger()
        self.calls = stages.Calls(chat, self.ledger, checkpoint)
        self.checkpoint = checkpoint
        self.key = (prompt, voices.clean_region(region), float(minutes), (options or {}).get("locale"))
        self.language_asked = language
        self.want_notes = bool(notes)
        self.s0: Any = None
        self.notes: Optional[Dict[str, Any]] = None
        self.error: Optional[BaseException] = None
        self.seconds = 0.0
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="v3-prefetch")
        self._future = self._pool.submit(self._work)
        self._pool.shutdown(wait=False)

    def _work(self) -> None:
        import time
        t0 = time.monotonic()
        try:
            prompt, region, minutes, locale = self.key
            self.s0 = hooks.small_decisions(prompt, region, minutes, self.calls.role_structured("s0", "s0"), fallback=locale)
            language = self.language_asked if self.language_asked in voices.enabled() else self.s0.language
            if self.want_notes and language in voices.enabled():
                ask_query = self.calls.small("research_queries")
                errors: List[Dict[str, Any]] = []
                if self.checkpoint is not None:
                    with self.checkpoint.research_cached():   # left before `direct` enters its own (it waits for this work first): the two never overlap
                        notes, sources = research.gather_notes(prompt, language=language, ask=lambda s, u: ask_query(s, u, 120), errors=errors)
                else:
                    notes, sources = research.gather_notes(prompt, language=language, ask=lambda s, u: ask_query(s, u, 120), errors=errors)
                self.notes = {"language": language, "notes": notes, "sources": sources, "errors": errors}
        except BaseException as e:   # noqa: BLE001 - kept, never raised here: `direct` then asks in line, where a failure is handled as it always was
            self.error = e
            logging.warning("V3_PREFETCH_FAILED %s: %s", type(e).__name__, str(e)[:200])
        finally:
            self.seconds = round(time.monotonic() - t0, 2)

    def wait(self) -> "Prefetch":
        self._future.result()
        return self

    def s0_for(self, prompt: str, region: Optional[str], minutes: float, locale: Any) -> Any:
        """The S0 answer when it was asked with exactly these arguments, else None."""
        self.wait()
        return self.s0 if self.s0 is not None and self.key == (prompt, region, float(minutes), locale) else None

    def notes_for(self, prompt: str, language: str) -> Optional[Dict[str, Any]]:
        """The encyclopedia notes when they were fetched for exactly this request and language, else None."""
        self.wait()
        return self.notes if self.notes is not None and self.error is None and self.key[0] == prompt and self.notes["language"] == language else None


def settle_fixed(plan: Dict[str, Any], fixed: List[str], restored: int = 0) -> Dict[str, Any]:
    """Slice 7 (docs/SCRIPT_MODE.md): after every step of the plan, the spoken words must be the creator's text, beat for beat. A narrated beat whose words differ from its
    fixed beat gets the creator's words back (when the beat count still matches); `verified` says whether the whole narration equals the text, word for word, in order.
    -> the plan's `script_mode` record {mode, beats, words, restored_beats, verified}."""
    from common import script_mode
    spoken = [b for b in plan.get("beats") or [] if not b.get("silent") and str(b.get("narration") or "").strip()]
    if len(spoken) == len(fixed):
        for b, text in zip(spoken, fixed):
            if not script_mode.same_words(b.get("narration"), text):
                b["narration"] = text
                restored += 1
    verified = script_mode.same_words(" ".join(str(b.get("narration") or "") for b in spoken), " ".join(fixed))
    if not verified:
        logging.error("SCRIPT_MODE_NOT_VERIFIED beats=%s fixed=%s", len(spoken), len(fixed))   # expected never: a step dropped or added a beat
    return {"mode": "creator_text", "beats": len(fixed), "words": len(" ".join(fixed).split()), "restored_beats": int(restored), "verified": bool(verified)}


def _spend(ledger: stages.Ledger) -> Dict[str, Any]:
    return {"parts": {"script": round(ledger.total, 6)} if ledger.total > 0 else {}, "tokens": ledger.tokens()}


def direct(prompt: str, *, minutes: float, ask_small: Callable[..., str], ask_big: Callable[..., str], language: Optional[str] = None, region: Optional[str] = None, theme: Optional[str] = None,
           web_provider: Any = None, ask_tools: Optional[researcher.AskTools] = None, today: Optional[str] = None, budget: Optional[researcher.Budget] = None,
           photos: Optional[List[Dict[str, Any]]] = None, max_images_per_minute: Optional[float] = None, music_tracks: Optional[List[Dict[str, Any]]] = None, story: Optional[Dict[str, Any]] = None,
           options: Optional[Dict[str, Any]] = None, vector_search: Optional[Callable[..., List[Dict[str, Any]]]] = None, ask_review: Optional[Callable[[str, str], str]] = None,
           video_assets: Optional[List[Dict[str, Any]]] = None, resolution: Optional[str] = None, chat: Optional[stages.Chat] = None, treatment: bool = False,
           checkpoint: Optional[checkpoint_mod.Checkpoint] = None, prefetch: Optional[Prefetch] = None, finish: Optional[Callable[[Dict[str, Any]], Any]] = None) -> Dict[str, Any]:
    """-> {"legit": False, "reason"} or {"legit": True, "plan", "warnings", "fetched", "research", "spend"}. `result["spend"] = {"parts": {"script": usd}, "tokens": {...}}` is what the model calls cost
    (to be added to the video) and `chat` the model call (replaced by recorded answers in tests). `treatment` (docs/ENGINE_V3_TREATMENT.md): write the producer's plan before the beat sheet.
    `checkpoint`: answers and research of an earlier run of this video (engine/v3/checkpoint.py); asked again only what is not in it. A failure raises, with `v3_spend`, `v3_stage` and `v3_checkpoint`
    (the stage that was running and the checkpoint's summary) attached. `ask_small` / `ask_big` / `ask_review` are the Plan step's callables for the steps that still use them (the whiteboard
    self-check, the length extension, the background and polyglot decisions); every other small call is a role (engine/v3/small.py, common/model_roles.V3_ROLES)."""
    # R308: `prefetch` is the early work of the first small steps (`Prefetch`; its ledger becomes this run's ledger, so the cost record is one); `finish(plan)` is a last step of the caller that
    # only needs the finished script (the Plan step's pronounce call): with the knob `ai_parallel_finish` it runs at the same time as the music and background choices.
    if prefetch is not None:
        prefetch.wait()   # before the checkpoint's research scope is entered below: the two scopes never overlap
    ledger = prefetch.ledger if prefetch is not None else stages.Ledger()
    calls = stages.Calls(chat, ledger, checkpoint)
    kwargs = dict(minutes=minutes, ask_small=ask_small, ask_big=ask_big, language=language, region=region, theme=theme, web_provider=web_provider, ask_tools=ask_tools, today=today, budget=budget,
                  photos=photos, max_images_per_minute=max_images_per_minute, music_tracks=music_tracks, story=story, options=options, vector_search=vector_search, ask_review=ask_review,
                  video_assets=video_assets, resolution=resolution)
    try:
        if checkpoint is not None:
            with checkpoint.research_cached():
                result = _direct_v3(prompt, calls=calls, treatment=treatment, prefetch=prefetch, finish=finish, **kwargs)
        else:
            result = _direct_v3(prompt, calls=calls, treatment=treatment, prefetch=prefetch, finish=finish, **kwargs)
    except Exception as e:   # noqa: BLE001 - the Plan step fails (refund, resume): keep what it cost and what it learned
        reason = f"{type(e).__name__}: {str(e)[:300]}"
        logging.warning("PLANNER_V3_FAILED %s (spent $%.4f on %s call(s), stage %s)", reason, ledger.total, sum(s["calls"] for s in ledger.stages.values()), ledger.current)
        e.v3_spend = _spend(ledger)   # the handler records it with the failed plan's costs
        e.v3_stage = ledger.current
        if checkpoint is not None:
            forgotten = checkpoint.forget(ledger.current)   # a failure that came from reading an answer is not read the same way again
            e.v3_checkpoint = {**checkpoint.summary(), "forgot": forgotten}
        raise
    if result.get("legit") and result.get("plan"):
        result["plan"]["planner"] = PLANNER
    info = result.setdefault("research", {})
    info["v3"] = {"planner": PLANNER, **ledger.summary(), **({"split_schema": True} if calls.split_schema else {}), **({"checkpoint": checkpoint.summary()} if checkpoint is not None and checkpoint.loaded else {})}
    result["spend"] = _spend(ledger)
    return result


def _direct_v3(prompt: str, *, calls: stages.Calls, minutes: float, ask_small: Callable[..., str], ask_big: Callable[..., str], language: Optional[str], region: Optional[str], theme: Optional[str],
               web_provider: Any, ask_tools: Optional[researcher.AskTools], today: Optional[str], budget: Optional[researcher.Budget], photos: Optional[List[Dict[str, Any]]],
               max_images_per_minute: Optional[float], music_tracks: Optional[List[Dict[str, Any]]], story: Optional[Dict[str, Any]], options: Optional[Dict[str, Any]],
               vector_search: Optional[Callable[..., List[Dict[str, Any]]]], ask_review: Optional[Callable[[str, str], str]], video_assets: Optional[List[Dict[str, Any]]],
               resolution: Optional[str], treatment: bool = False, prefetch: Optional[Prefetch] = None, finish: Optional[Callable[[Dict[str, Any]], Any]] = None) -> Dict[str, Any]:
    small = calls.small
    ask_tools = hooks.research_tools(ask_tools)   # v3 only: the research loop's history is cached (v2's director passes the same callable on unchanged)
    region = voices.clean_region(region)
    s0 = prefetch.s0_for(prompt, region, minutes, (options or {}).get("locale")) if prefetch is not None else None   # R308 (F26): asked while the photos were read, with these same arguments
    if s0 is None:
        s0 = hooks.small_decisions(prompt, region, minutes, calls.role_structured("s0", "s0"), fallback=(options or {}).get("locale"))   # ONE structured small call: the language, its variant, the craft guides and whether the topic is a visual one
    found, variant = s0.language, s0.variant
    language = language if language in voices.enabled() else found
    if language not in voices.enabled():
        return {"legit": False, "reason": lang_mod.unsupported_message(language)}
    device_region = region
    region = voices.variant_region(language, variant) or region

    today = today or date.today().isoformat()
    info: Dict[str, Any] = {"mode": "encyclopedia", **({"variant": variant} if variant else {}), **({"language_unsure": s0.settled_from} if s0.settled_from else {})}
    skill_ids = list(s0.skills)
    own = bool(photos or video_assets)
    if own and "photo-memories" not in skill_ids:
        skill_ids = ["photo-memories"] + skill_ids
    info["skills"] = skill_ids
    notes, sources = "", []
    skip_research = researcher.skip_reason(prompt, own=own, own_media_only=(options or {}).get("own_media_only") is True)   # R256: no decision call and no web agent where research cannot help (own media only, a personal story, a summary of the person's own video)
    if skip_research and web_provider is not None and ask_tools is not None:
        info["research_skipped"] = skip_research
        logging.warning("RESEARCH_SKIPPED reason=%s", skip_research)
        web_provider, ask_tools = None, None
    if web_provider is not None and ask_tools is not None:
        decide_ask = small("research_decide")
        decision = researcher.decide(prompt, language=language, region=device_region, today=today, ask=lambda s, u, n=260: decide_ask(s, u, n))
        info.update({"decided": decision.mode, "reason": decision.reason, "queries": decision.queries})
        if decision.mode == "web":
            r = researcher.research_web(prompt, decision=decision, language=language, region=device_region, today=today, provider=web_provider, ask_tools=ask_tools,
                                        budget=budget or (SHORT_RESEARCH_BUDGET if plan_mod.is_short(minutes) else None))
            info.update({"searches": r.searches, "reads": r.reads, "iterations": r.iterations, "seconds": round(r.seconds, 1), "cost_usd": r.cost_usd, "error": r.error})
            if r.sources:
                notes, sources, info["mode"] = r.notes, r.sources, "web"
            else:
                info["fallback"] = True
    fetch_errors: List[Dict[str, Any]] = []
    fixed = [str(t) for t in ((options or {}).get("fixed_beats") or []) if str(t).strip()] or None   # slice 7 (docs/SCRIPT_MODE.md): the creator's own text, cut into beats by code: the narration is fixed
    staged = staged_mod.is_staged(minutes, len(photos or [])) and not fixed   # (a fixed text is written in one call: its sections are the creator's paragraphs, not ours to plan)
    ask_query = small("research_queries")
    early = prefetch.notes_for(prompt, language) if prefetch is not None and info["mode"] != "web" else None
    no_notes = researcher.skip_notes_reason(prompt, own=own, own_media_only=(options or {}).get("own_media_only") is True) if ai_knobs.on("ai_skip_encyclopedia_personal") and info["mode"] != "web" else ""
    if no_notes:   # R308 (audit F23): a personal story made from the person's own photos and videos is written from them: no encyclopedia page, no query call, no fetch
        info["notes_skipped"] = no_notes
        logging.warning("NOTES_SKIPPED reason=%s", no_notes)
    elif info["mode"] != "web":
        if early is not None:   # R308 (F26): the same fetch, made while the photos were read
            notes, sources = early["notes"], list(early["sources"])
            fetch_errors.extend(early["errors"])
        else:
            notes, sources = research.gather_notes(prompt, language=language, ask=lambda s, u: ask_query(s, u, 120), errors=fetch_errors)
        if plan_mod.is_short(minutes):
            notes = notes[:SHORT_NOTES_CHARS]
        elif (quality_fixes() and web_provider is not None and ask_tools is not None and not staged and not own and not info.get("fallback")
                and (len(notes) < research.MIN_USEFUL_NOTES_CHARS or not sources)):
            dec = researcher.Decision(mode="web", queries=list(info.get("queries") or []), topic="general", reason="thin encyclopedia notes")
            r = researcher.research_web(prompt, decision=dec, language=language, region=device_region, today=today, provider=web_provider, ask_tools=ask_tools, budget=budget)
            info["searches"] = info.get("searches", 0) + r.searches
            info["escalated"] = {"from_chars": len(notes), "searches": r.searches, "reads": r.reads, "sources": len(r.sources), "seconds": round(r.seconds, 1), "cost_usd": r.cost_usd, "error": r.error}
            logging.warning("RESEARCH_ESCALATED from_chars=%s searches=%s sources=%s", len(notes), r.searches, len(r.sources))
            if r.sources:
                notes = (r.notes + ("\n\n" + notes if notes else ""))[:researcher.MAX_NOTES_CHARS + research.MAX_NOTES_CHARS]
                have = {s["title"] for s in r.sources}
                sources = r.sources + [s for s in sources if s["title"] not in have]
    if plan_mod.is_short(minutes):
        notes = notes[:SHORT_NOTES_CHARS]

    # the look: one for the whole video, decided before a word is written (v2's decision, behind the hook)
    n_expected = plan_mod.expected_beats(minutes, len(photos or []))
    poly, poly_options = None, options
    if polyglot_mod.enabled() and not photos and art_direction.cartoon_asked(prompt, options):   # R319: the polyglot step is the cartoon conversation's: no call (its prompt speaks of characters) unless the person asked for cartoon
        poly = hooks.polyglot_extract(prompt, options, main=language, ask=calls.role("polyglot", "polyglot_extract", 400))
        if poly is not None:
            poly_options, poly_note = polyglot_mod.shape_options(options, poly, prompt, skill_ids=skill_ids, language=language, minutes=minutes)
            if poly_note:
                poly.notes.append(poly_note)
    direction, vpolicy, wpolicy, ppolicy = hooks.art_direction(prompt, options=options, decide_options=poly_options, skill_ids=skill_ids, photos=photos or video_assets or None, research_mode=info["mode"],
                                                              minutes=minutes, language=language, expected_beats=n_expected, vector_search=vector_search, ask=calls.role("s0_look", "look", 400))
    info["look"] = direction.summary()
    if poly is not None:
        polyglot_mod.bind(poly, direction, minutes=minutes, photos=bool(photos))
    poly_notes = polyglot_mod.note_texts(poly) if poly is not None and not poly.speakers else []
    # R317 (docs/BOARD_SCENES_ANY_VIDEO_R317.md): a general video may have hand-drawn board scenes. The decision is data (the knob, the look, the length, no own media): the planner then reads
    # one more line in its scene menu, and the whiteboard policy of this video lets `whiteboard` scenes through without making it a whiteboard video (no paper theme, no board for every beat).
    boards_ok = board_scenes.offered(look=direction.look, minutes=minutes, own=own, deck=bool((options or {}).get("deck")) or "deck-explainer" in skill_ids, speakers=bool(poly is not None and poly.speakers), mix=direction.mix)   # R359: a MIX (sketch with real ingredients) offers the board whatever the knob says, with the person's own media too
    if boards_ok and creative_brief.enabled() and creative_brief.refuses(prompt, "board_scenes"):   # slice 2 of docs/AI_FLOW_REDESIGN.md: the words refuse hand-drawn boards: none is offered
        boards_ok = False
    if boards_ok:
        wpolicy = whiteboard_policy.Policy(False, wpolicy.reason, flag=wpolicy.flag, aspect=wpolicy.aspect, scenes=True)
    if wpolicy.allowed or boards_ok:
        from ..whiteboard import retrieval as wb_retrieval
        wb_retrieval.set_context(prompt, notes)
    visual = hooks.visual_topic(skill_ids, s0.visual)
    # R521 (common/pictures_choice.py, knob `pictures_choice_on`): the creator's picture choice decides; the planner's `visual` flag only chooses the density tier. None: everything as before
    pic = None
    if isinstance((options or {}).get("pictures_asked"), dict) and pictures_choice.enabled():
        pic = pictures_choice.settle(options["pictures_asked"], look=direction.look, visual=bool(visual), skill_ids=skill_ids, prompt=prompt, options=options, fixed=fixed, recipe=direction.recipe)
        info["pictures"] = {k: pic[k] for k in ("asked", "resolved", "tier", "why") if k in pic}
    clips_ok = info["mode"] != "web" or bool(pic and pic["resolved"] == "on")   # R521: a web-researched video with pictures On gets GENERIC footage again (labelled illustrative, never the event itself)

    written_from = [notes]
    aspect = (options or {}).get("aspect") or "16:9"
    rate = plan_mod.image_rate(max_images_per_minute)   # R359: the same number as before unless the stock_images_per_minute knob is on
    case = prompts.case_from_v2(direction=direction, vpolicy=vpolicy, options=options, minutes=minutes, allow_clips=clips_ok, max_images_per_minute=max_images_per_minute,
                                photos=photos, video_assets=video_assets, language=language)
    if pic is not None:   # R521: On = the floor and the pictures note; Off = no photograph, gallery or clip on the menu (the creator's own media stays)
        case = dataclasses.replace(case, pictures=pic["resolved"], picture_tier=pic.get("tier", ""), web=info["mode"] == "web")
        if pic["resolved"] == "off":
            case = dataclasses.replace(case, images=False, clips=False)
    if case.short and code_topic(prompt, skill_ids):
        case = dataclasses.replace(case, keep=("code",))
    if boards_ok:
        case = dataclasses.replace(case, board_scenes=True)
    run = stages.Run(calls=calls, case=case, language=language, region=region, today=today if info["mode"] == "web" else None, topic=prompt, photos=photos, story=story, video_assets=video_assets,
                     options=options, skill_ids=skill_ids, rate=rate, frame={"aspect": aspect, "resolution": resolution},
                     poly_speakers=dict(poly.speakers) if poly is not None and poly.speakers else None, poly_translation=poly is None or poly.translation != "off", visual_topic=visual,
                     allow_clips=clips_ok, vector_candidates=getattr(vpolicy, "candidates", None) if case.cartoon_scenes else None, minutes=minutes, own=own, fixed=fixed,
                     fixed_speakers=[(str(x) if x else None) for x in ((options or {}).get("fixed_speakers") or [])] if fixed else None)   # R559: the speaker of each beat of a dialogue the creator wrote
    treat = None
    if treatment:   # S1a: the producer's plan (docs/ENGINE_V3_TREATMENT.md); the stage is skipped for a very short video or with nothing to work from, and a failed call leaves the writer on the raw notes
        skip = stages.treatment_skip(minutes, notes, photos, video_assets)
        info["treatment"] = {"mode": "on", "ran": False, **({"skipped": skip} if skip else {})}
        if not skip:
            treat, tinfo = stages.write_treatment(run, notes, minutes, fixed_sections=stages.staged_sections(minutes) if staged else None)
            info["treatment"].update(tinfo, ran=treat is not None)
    with vector_policy.scope(vpolicy), whiteboard_policy.scope(wpolicy), presenter_policy.scope(ppolicy):
        if staged:
            lock = threading.Lock()

            def research_section(sec: Dict[str, Any]) -> Tuple[str, List[Dict[str, str]]]:
                brief = f"{prompt}: {sec['title']}. {sec['goal']}"
                if no_notes:   # R308 (F23): a personal story gets no encyclopedia page for its sections either
                    return "", []
                if web_provider is not None and ask_tools is not None:
                    dec = researcher.Decision(mode="web", queries=sec["queries"], topic="general", reason="research for one section of a long video")
                    r = researcher.research_web(brief, decision=dec, language=language, region=device_region, today=today, provider=web_provider, ask_tools=ask_tools, budget=budget)
                    with lock:
                        info["searches"] = info.get("searches", 0) + r.searches
                        info["section_searches"] = info.get("section_searches", 0) + r.searches
                    if r.sources:
                        return r.notes, r.sources
                sec_errors: List[Dict[str, Any]] = []
                out = research.gather_notes(f"{sec['title']} {prompt}", language=language, ask=lambda s, u: ask_query(s, u, 120), errors=sec_errors)
                if sec_errors:
                    with lock:
                        fetch_errors.extend(sec_errors)
                return out

            plan, warnings, sinfo = stages.write_staged(run, notes, minutes, research=research_section, treatment=treat)
            if plan.get("legit"):
                seen = {s["title"] for s in sources}
                sources = sources + [s for s in sinfo["sources"] if s["title"] not in seen and not seen.add(s["title"])]
                info["staged"] = {"sections": sinfo["sections"], "titles": sinfo["titles"]}
                written_from = [notes] + list(sinfo.get("notes") or [])
        else:
            plan, warnings, sinfo = stages.write_script(run, notes, minutes, treatment=treat)
    if not plan.get("legit"):
        return {"legit": False, "reason": plan.get("reason", "")}
    info["v3_stages"] = {k: v for k, v in sinfo.items() if k not in ("sources", "notes", "titles")}
    if treatment:
        plan["treatment"] = {k: v for k, v in info["treatment"].items() if k in ("mode", "ran", "skipped", "failed", "seconds", "sections", "voices", "dropped", "document")}   # kept with the plan: what the treatment did, and the treatment itself (a few kB)

    # everything below is what v2's director runs around the model, in the same order (deterministic steps and the small calls behind their hooks)
    own_only = (options or {}).get("own_media_only") is True   # docs/OWN_MEDIA_ONLY.md: no stock picture; what the beat sheet left as one becomes the person's own media (model-free)
    if own_only:
        warnings += own_media.convert(plan, video_assets or [], photos or [], aspect=aspect, resolution=resolution)
        plan["own_media_only"] = True
    if video_assets:
        # R246: a clip shown INSIDE another scene (a moment on the cartoon board) is shown: `ensure_video_clips` only looks after the clips that are not in a slot
        warnings += plan_mod.ensure_video_clips(plan, media_plan.not_on_slots(plan, video_assets), aspect, resolution, user_text=prompt, own_media_only=own_only, required=media_plan.required_ids(plan, video_assets))   # R251: required = every short clip and one moment per long video the producer did not use
        plan["video_assets"] = media_plan.asset_records(video_assets)
        warnings += media_plan.scrub_placed(plan, video_assets, prompt)
        if plan.get("legit") and not (options or {}).get("timeline_off"):
            # R404: the clips the rules add for every clip nobody placed were put by attach order, after the timeline had been enforced: the scenes are put in capture-time order again
            from common import vidup as vidup_mod
            warnings += stages.enforce_timeline(plan, run, final=True, fit_for=lambda a: vidup_mod.settle_fit(None, a["w"], a["h"], aspect, resolution))
    if region:
        plan["region"] = region
    warnings += vector_policy.enforce(plan, vpolicy)
    warnings += whiteboard_policy.enforce(plan, wpolicy)
    if ppolicy.flag:
        warnings += presenter_policy.enforce(plan, ppolicy)
    if direction.look == "cartoon":
        warnings = [w for w in warnings if "presenter twice in a row" not in w]
    warnings += art_direction.drop_unasked_cartoon(plan, direction, calls.ledger.note)   # R319
    warnings += art_direction.enforce(plan, direction, backdrops=vpolicy.backdrop_ids(), aspect=vpolicy.aspect, **({"boards": True} if boards_ok else {}))
    if degrade.on() and creative_brief.enabled():   # slice 6: an element the words refuse ("no charts") that the repair rounds left in the plan is shown another way, by code (the ladder's "another visual" rung)
        try:
            warnings += brief_problems.enforce_refusals(plan, prompt)
        except Exception:   # noqa: BLE001 - a pass that fails leaves the plan as it is: never a failed video
            logging.exception("BRIEF_REFUSALS_FAILED")
    polyglot_mod.prepare(plan, poly)
    plan.pop("_rejected_scenes", None)
    if fetch_errors:
        info["fetch_errors"] = fetch_errors[:20]
        info["fetch_errors_n"] = len(fetch_errors)
    s9 = quality_mod.all_beats_on()   # slice 9 (docs/FACT_CHECK_COVERAGE_R461.md): every scene, the own-media rule, the finder of every language. Off: exactly as before
    if quality_fixes() and (not own or s9):
        brief = options.get("brief") if isinstance((options or {}).get("brief"), dict) else {}
        more = {"s9": True, "language": language, "own": own, "material": own_material(photos, video_assets)} if s9 else {}
        g = hooks.grounding_check_and_rewrite(plan, written_from, calls.role_structured("grounding_flag", "ground_flag", 1200), calls.role_structured("grounding_rewrite", "ground_rewrite", 2000),
                                              request=prompt, brief=" ".join(str(v) for v in brief.values() if v), review_claims="product-marketing" in skill_ids,
                                              **({"flag_only": True} if fixed else {}), **more)   # slice 7: the creator's text is checked against the notes (not against itself) and a concern is a note, never a rewrite
        info["grounding"] = g
        if g["flagged"] and not fixed:   # (slice 7: nothing is rewritten in the creator's text; what is unsupported is listed below)
            warnings.append(_note("facts_rewritten", f"grounding: {g['flagged']} beats had unsupported specifics, {g['repaired']} rewritten", n=int(g['flagged'])))
        if g.get("unverified"):   # R461: what no rewrite removed is kept with the plan (a sentence dropped by code, or a specific that stays unverified): never shipped unseen
            plan["unverified_claims"] = g["unverified"]
            dropped = f"grounding: {g.get('softened', 0)} beat(s) had the unverified sentence dropped by code, {g.get('kept_unverified', 0)} unverified specific(s) stay in the narration (recorded in the plan)"
            softened = int(g.get("softened") or 0)
            # R498: typed at the source. A sentence really dropped by code is a change (slice 6: `fact_sentence_dropped`; with the ladder off the code it always had, `facts_rewritten`).
            # Nothing dropped (the creator's text in script mode, or specifics a rewrite left) is information only: the record's `facts.unverified` already says the specifics stay.
            # As an untyped sentence it read "stated more generally" on every video with a kept specific.
            warnings.append(_note("fact_sentence_dropped", dropped, n=softened) if degrade.on() and softened > 0 else _note("facts_rewritten", dropped) if softened > 0
                            else _note("facts_kept_unverified", dropped, n=int(g.get("kept_unverified") or 0)))
    if quality_fixes() and not own and direction.look == "real" and not (pic is not None and pic["resolved"] == "off"):   # (R521: Off never gets an opening photograph)
        opened = plan_mod.enforce_opening(plan["beats"], plan_mod.image_budget(minutes, rate))
        if opened:
            warnings += opened
            info["opening"] = opened[0].split(": ", 1)[-1]
    if pic is not None:   # R521: Off by code (a stock picture left in the plan becomes our own card), the illustrative notice on generic clips of a web video, and the record
        try:
            warnings += pictures_choice.settle_plan(plan, pic, look=direction.look, web=info["mode"] == "web", boards=bool(direction.mix), language=language, auto=direction.by == "auto")
        except Exception:   # noqa: BLE001 - the record is information; a failed pass leaves the plan as written
            logging.exception("PICTURES_CHOICE_SETTLE_FAILED")
    if theme in ("midnight", "paper", "sunrise"):
        plan["theme"] = theme
    if wpolicy.allowed:
        plan["theme"] = whiteboard_policy.THEME
    fetched: List[str] = [s["title"] for s in sources]
    used = plan.pop("sources_used", None)
    if used is not None:
        sources = [s for s in sources if s["title"] in set(used)]
    plan["skills"] = skill_ids
    together = ai_knobs.on("ai_parallel_finish")   # R308 (F7): the background and music choices and the caller's last step run at the same time, at the end
    late_background: Optional[Callable[[], Dict[str, Any]]] = None
    bg_wish = None if photos or wpolicy.allowed else background.request_wish(prompt)
    bg_theme = (background.wish_theme(bg_wish) or creative_brief.background_theme(bg_wish)) if bg_wish else None   # (slice 2, knob `creative_brief_on`: the wish may carry the brief's own colour, e.g. dark; without the knob it never does)
    if bg_wish and background.enabled() and theme not in ("midnight", "paper", "sunrise") and bg_theme:
        plan["theme"] = bg_theme
    bg_motion_asked = bool(bg_wish) and bg_wish.get("kind") != "colour"   # slice 2: a colour alone asks for no moving background (the kind `colour` exists only with the knob `creative_brief_on`)
    if background.enabled() and not photos and not wpolicy.allowed and (bg_wish or {}).get("kind") != "none" and (bg_motion_asked or not background.data_heavy(plan)):
        bg_menu = None
        if background.loops_enabled():
            from .. import bg_loops
            bg_menu = bg_loops.load_index()
        if together:   # R308 (F7): asked at the end, at the same time as the music, about the plan as it stands HERE (a copy: what is cut or lengthened below is not what the choice was ever shown)
            snapshot = copy.deepcopy(plan)
            ask_bg = calls.role("background", "background", 300)
            late_background = lambda: hooks.background_choice(prompt, snapshot, ask_bg, bg_menu, bg_wish)   # noqa: E731
        else:
            plan["background"] = hooks.background_choice(prompt, plan, calls.role("background", "background", 300), bg_menu, bg_wish)
            info["background"] = {k: plan["background"][k] for k in ("style", "palette", "by", "loop") if k in plan["background"]}
    elif bg_wish and background.enabled() and bg_wish.get("kind") != "colour":
        info["background"] = {"by": "request", "style": "none"}
    if photos and direction.look == "real":   # (R246: a cartoon or whiteboard video that shows the person's photos starts with its character, not with music over silence)
        plan["intro_s"], plan["outro_s"] = ((SHORT_PHOTO_INTRO_S, SHORT_PHOTO_OUTRO_S) if plan_mod.is_short(minutes)
                                            else (PHOTO_INTRO_S, PHOTO_OUTRO_S))
    if fit_to_target() and not own and not fixed:   # (slice 7: the creator's text is never lengthened ...)
        ext = hooks.length_extension(plan, minutes * 60.0, calls.role("length_extension", "length_extension", 4000), max_beat_words=plan_mod.MAX_BEAT_WORDS, notes="\n\n".join(str(n) for n in written_from if n),
                                     **({"n_photos": len(photos)} if photos else {}))   # R500: a photo video keeps the lengthening of the fast Spanish voices
        if ext["asked"]:
            info["length_extended"] = ext
            warnings.append(_note("length_extended", f"length: estimated {ext['before']:.0f} s for {ext['target']:.0f} s asked, {ext['extended']} of {ext['asked']} beats lengthened by {ext['added_words']} words to {ext['after']:.0f} s"))
    if fit_to_target() and not fixed:   # (... nor cut to a length: the length follows the text)
        fit = length_mod.fit_script(plan, minutes * 60.0, min_beat_words=plan_mod.MIN_BEAT_WORDS, min_beats=plan_mod.expected_beats(minutes, len(photos or [])), drop_beats=not photos)
        if fit["cut_words"] or not fit["fits"]:
            info["length"] = fit
        if fit["cut_words"]:
            warnings.append(_note("length_cut", f"length: estimated {fit['before']:.0f} s for {fit['target']:.0f} s asked, cut {fit['cut_sentences']} sentences and {fit['cut_beats']} beats ({fit['cut_words']} words) to {fit['after']:.0f} s"))
    if region:
        plan["region"] = region
    if photos:
        plan["media_items"] = [{**{k: p.get(k) for k in ("id", "key", "w", "h", "orientation", "caption")}, **{k: p[k] for k in ("taken", "where") if p.get(k)}} for p in photos]
        if story and story.get("chapters"):
            plan["photo_story"] = {"story": story.get("story", ""), "voice": story.get("voice"), "tone": story.get("tone", ""), "chapters": [{"title": c.get("title", ""), "summary": c.get("summary", "")} for c in story["chapters"]],
                                   "unused": story.get("unused", [])}
    plan["sources"] = sources
    if direction.look != "real":
        warnings += [w for w in art_direction.enforce(plan, direction, backdrops=vpolicy.backdrop_ids(), aspect=vpolicy.aspect) if w.startswith("look ")]
    if poly is not None and poly.speakers:
        warnings += hooks.polyglot_finish(plan, poly, calls.role("polyglot_finish", "polyglot_finish", 3000))
        info["polyglot"] = {**poly.summary(), "audit_ok": (plan.get("polyglot") or {}).get("audit", {}).get("ok")}
    elif poly_notes:
        warnings += [f"polyglot: {n}" for n in poly_notes]
        info["polyglot"] = {**poly.summary(), "notes": poly_notes}
    if direction.board:
        art_direction.settle_boards(plan)
    if wpolicy.allowed:
        warnings = [w for w in warnings if "whiteboard twice in a row" not in w] + whiteboard_policy.settle(plan, wpolicy)
        warnings += hooks.whiteboard_review(plan, wpolicy, ask_review or ask_big, language, calls=calls, sessions=run.board_sessions)
    elif boards_ok:   # R317: the board scenes of a general video: limits, layout, ties, the same score and repairs; a board that cannot be shown becomes a normal scene (never a failed video)
        warnings = [w for w in warnings if "whiteboard twice in a row" not in w]
        warnings += board_scenes.finish(plan, wpolicy, minutes, review=lambda: hooks.whiteboard_review(plan, wpolicy, ask_review or ask_big, language, calls=calls, sessions=run.board_sessions),
                                        mix=direction.mix, open_ok=direction.mix_open)
    if direction.sketch_style or direction.mix:   # R359: the sketch style (paper | night | neon) on every board of the video; paper is today's board, untouched
        n_styled = art_direction.apply_sketch_style(plan, direction.sketch_style)
        if direction.mix:
            plan.setdefault("look", {})["mix"] = art_direction.mix_report(plan)
    if photos:
        warnings += media_plan.fit_photo_sequences(plan)   # (a photo of a moment is on screen at least 1.2 s: what a scene is too short for is reported, not flashed)
    if photos:   # R246 hard guard: a request with the person's photos whose finished plan shows none of them (nor a clip) is a planning defect: repaired here, before the render, never shipped
        from .. import clip_capacity
        seen = clip_capacity.used_media(plan)
        if not seen["photos"] and not seen["clips"]:
            logging.warning("OWN_MEDIA_MISSING_REPAIRED look=%s photos=%d clips=%d beats=%d", direction.look, len(photos), len(video_assets or []), len(plan.get("beats") or []))
            warnings.append(_note("own_media_repaired", "own media missing from the plan: repaired before the render (OWN_MEDIA_MISSING_REPAIRED)"))
            warnings += stages.add_unused_photos(plan, run, force=True)
            if not clip_capacity.used_media(plan)["photos"]:
                logging.error("OWN_MEDIA_MISSING_UNREPAIRED look=%s photos=%d", direction.look, len(photos))
    if video_assets:
        warnings += media_plan.settle(plan, video_assets)   # R246: the rules for a moment inside a slot (speech: nobody narrates over it; a repeat is a still frame)
        from .. import clip_capacity
        warnings += media_plan.cap_own_sound(plan, video_assets, clip_capacity.own_sound_cap_s(minutes, bool(photos)))   # R256: the person's own sound takes at most 40 % (with photos) or 55 % (videos only) of the video
        lost = plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, video_assets), required=media_plan.required_ids(plan, video_assets))
        if lost and not (options or {}).get("timeline_off"):
            from .. import timeline_plan
            lost = timeline_plan.not_lost_by_twin(lost, plan, video_assets)   # R404: the second take of a moment the timeline pass showed once is not a lost clip
        if lost:
            raise plan_mod.ClipDropped("attached video clips are not in the plan: " + ", ".join(lost))
    if ai_knobs.on("media_invariant_on"):   # R430 (docs/SILKROAD_FINDINGS_R430.md): a timeline with one date twice is merged or becomes a title; a chain of places or empires is a route map, not pills (deterministic, offline names only)
        try:
            from .. import scene_checks_r430
            checks = scene_checks_r430.settle(plan["beats"], short=plan_mod.is_short(minutes), route=bool(ai_knobs.on("maps_v2_on") and direction.look == "real" and not photos and not video_assets and not own_only))
            if any(checks.values()):
                plan["scene_checks"] = {k: v for k, v in checks.items() if v}
            if degrade.on() and checks.get("timelines_retyped"):   # slice 6: a timeline that became a dated card is said in the delivery record (it was only a count in the plan)
                warnings.append(_note("timeline_as_dated_card", f"scene checks: {int(checks['timelines_retyped'])} timeline(s) with one date became a dated card", n=int(checks["timelines_retyped"])))
        except Exception:   # noqa: BLE001 - a pass that fails leaves the plan as it is: never a failed video
            logging.exception("SCENE_CHECKS_R430_FAILED")
    if ai_knobs.on("maps_v2_on") and direction.look == "real" and not photos and not video_assets and not own_only:   # R425 (slice S3): where the narration names a place, a map scene or a locator inset (deterministic, no model, offline names only)
        try:
            from .. import place_nouns
            plan["maps_v2"] = place_nouns.plan_places(plan["beats"], short=plan_mod.is_short(minutes), language=language)
        except Exception:   # noqa: BLE001 - a pass that fails leaves the plan as it is: never a failed video
            logging.exception("MAPS_V2_PASS_FAILED")
    if fixed:   # slice 7: the last word on the words: the finished plan says exactly the creator's text, checked by code (and put back by code if any step changed it)
        plan["script_mode"] = settle_fixed(plan, fixed, run.fixed_restored)
        if plan["script_mode"]["restored_beats"]:
            warnings.append(_note("script_words_restored", f"script mode: {plan['script_mode']['restored_beats']} beat(s) had other words than the creator's text; the creator's words were put back by code"))
    # S4: the music of the finished script (the beat numbers are final here), one small call from the catalogue
    ask_music = calls.role_structured("s4_music", "music", 400)
    if together:   # R308 (F7): independent of each other: none reads what another writes (the background was shown the plan as it stood at its place; `finish` writes `plan.say` only)
        tasks: List[Callable[[], Any]] = [lambda: hooks.music_choice(ask_music, music_tracks or [], plan, minutes, skill_ids)]
        if late_background is not None:
            tasks.append(late_background)
        if finish is not None:
            tasks.append(lambda: finish(plan))
        done = stages.run_side_by_side(calls, tasks, workers=3)
        music = done[0]
        if late_background is not None:
            plan["background"] = done[1]
            info["background"] = {k: plan["background"][k] for k in ("style", "palette", "by", "loop") if k in plan["background"]}
        if finish is not None:
            plan["_finished"] = True   # the caller's last step ran here: it does not run it again
    else:
        music = hooks.music_choice(ask_music, music_tracks or [], plan, minutes, skill_ids)
    if music:
        plan["music"] = music
    return {"legit": True, "plan": plan, "warnings": warnings, "fetched": fetched, "research": info}
