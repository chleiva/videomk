"""Step 1: ground (Wikipedia) -> direct (LLM) -> validate -> store plan_r1.json. Rejects bad prompts here."""
import json
import logging
import math
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from generate_video.db import get_video_item, set_attributes, update_status

from common import ai_knobs, drawing_misses, exec_input, prompt_limits, prompt_tap, treatment_switch
from common import sound_choice   # R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice and Music pickers of Create (a form choice, honoured here)
from common import creative_brief   # slice 2 of docs/AI_FLOW_REDESIGN.md: the Creative Brief, knob `creative_brief_on`
from common import delivery   # slice 1 of docs/AI_FLOW_REDESIGN.md: the delivery record (asked, delivered, why), knob `delivery_record_on`
from common.secrets import get_secret_param

from .. import clip_capacity, curate, media_plan, deck_plan, deckio, first_gate, library, awsio, costs, format_options, llm, making_progress, plan as plan_mod, narration_language, pronounce, researcher, usermedia, visual_style, voices, websearch
from .. import stage_backdrop   # R485: the creator's Background choice (docs/BACKGROUND_PICKER_R485.md)
from ..v3 import checkpoint as v3_checkpoint, director as v3_director

logger = logging.getLogger(__name__)

DEFAULT_MINUTES = float(os.environ.get("DEFAULT_TARGET_MINUTES", "3"))
MAX_MINUTES = float(os.environ.get("MAX_TARGET_MINUTES", "12"))  # single-call planning limit; longer videos need chapter fan-out


WEB_SEARCH_COST_USD = float(os.environ.get("WEB_SEARCH_COST_USD", "0.008"))  # Tavily basic search, one credit; verify against your plan


def plan_max_tokens(minutes: float) -> int:
    return int(min(32000, 6000 + 2600 * float(minutes)))


def retry_max_tokens(minutes: float, cut: int = 0) -> int:
    """The output limit for the script: 1.5 times higher after each answer that was cut off (up to the model limit we use)."""
    return int(min(32000, plan_max_tokens(minutes) * 1.5 ** max(0, cut)))


def _web_tools(spent: Dict[str, float]):
    """The web research tools, or (None, None) when no search key is configured (the encyclopedia path is used)."""
    key = get_secret_param("/videomk/tavily_api_key", quiet=True)
    if not key or os.environ.get("WEB_RESEARCH", "on") == "off":
        return None, None

    def ask_tools(system, messages, tools, **kw):
        # the research agent runs on the script model at medium effort (not the small model): what it finds is what the video says. Thinking counts against max_tokens, hence the room.
        blocks, stop, meta = llm.complete_tools(system, messages, tools, model=llm.RESEARCH_MODEL, effort=llm.RESEARCH_EFFORT, max_tokens=4000, **kw)
        spent["research"] = spent.get("research", 0.0) + meta["cost_usd"]
        return blocks, stop, meta

    return websearch.TavilyProvider(key), ask_tools


def _remember_photos(video_id: str, photos: Any) -> None:
    """The cleaned photos in the order they were numbered (P1, P2, ...) with the original upload id and the capture time and place name each had, kept on the video record. Only
    the place NAME is kept (never coordinates). Without this a failed video could not be given its photos back once the originals were deleted (lambdas/video_retry.py)."""
    try:
        from generate_video.db import set_attributes
        rows = [{"s": p.get("src"), "t": p.get("taken") or None, "w": p.get("where") or None} for p in photos]
        set_attributes(video_id, {"photo_restore": json.dumps(rows, separators=(",", ":"))})
    except Exception:   # noqa: BLE001 - never stops a video
        logging.warning("PHOTO_RESTORE_NOT_SAVED video=%s", video_id)


def _user_photos(video_id: str, user_id: str, media_ids: Any, spent: Dict[str, float], prompt: str, minutes: float, media_meta: Any = None, big: bool = False, photo_cap: Optional[int] = None,
                 clips: Optional[Any] = None, pool_photos: Optional[int] = None, timeline_on: bool = True):
    """The user's uploads made safe and understood. Returns (usable photos, skipped [{id, reason}], story).
    Cheap by design (engine/curate.py): the photos are shown to a small model on contact sheets of 10, then one text-only call works out the story."""
    ids = usermedia.valid_media_ids(media_ids)
    photos, thumbs, skipped = usermedia.prepare(video_id, user_id, ids, get=lambda k: awsio.get_bytes(k), put=lambda k, b: awsio.put_bytes(k, b, "image/jpeg"),
                                                delete=awsio.delete, asset_prefix=awsio.prefix(video_id) + "assets/", meta=media_meta if isinstance(media_meta, dict) else None,
                                                head=awsio.get_head, timeline_on=timeline_on, **({"max_side": usermedia.MAX_SIDE_4K} if big else {}))   # a 4K video keeps the photos larger; everything else exactly as before
    named = usermedia.attach_places(photos)   # place names from the rounded coordinates; the coordinates are forgotten right here
    _remember_photos(video_id, photos)        # what "Try again" needs to give this video its photos back (the originals are gone from here on)

    def ask_vision(system: str, user: str, images: Any) -> str:
        text, meta = llm.complete(system, user, images=images, max_tokens=1800, model=llm.REVIEW_MODEL, effort="medium", **ai_knobs.thinking_kw("ai_thinking_off_photo_sheets"))   # R308 (F24): its own knob, OFF by default: this call also gives the photo safety flag
        spent["photos"] = spent.get("photos", 0.0) + meta["cost_usd"]   # (a dict update from several threads: add-and-store of floats, a lost update is a rounding error)
        return text

    story_tokens = curate.story_max_tokens(curate.pool_size(len(photos), minutes))   # the answer names every photo once: its room follows the count (R230: 4,500 flat cut a 300-photo story off and replaced it with the mechanical grouping)
    if clips:   # R251: the answer also names every video moment once: the room follows the items it is shown (photos in the pool + video items)
        story_tokens = curate.story_max_tokens(curate.story_items(len(photos) if pool_photos is None else min(len(photos), pool_photos), len(clips)))

    def ask_text(system: str, user: str) -> str:
        text, meta = llm.complete(system, user, max_tokens=story_tokens)
        spent["photos"] = spent.get("photos", 0.0) + meta["cost_usd"]
        if meta.get("stop_reason") == "max_tokens":
            logging.warning("PHOTO_STORY_CUT photos=%s max_tokens=%s (the story is replaced by the mechanical grouping)", len(photos), story_tokens)
        return text

    flagged, story = curate.curate(photos, thumbs, prompt, minutes, ask_vision=ask_vision, ask_text=ask_text, **({"cap": photo_cap} if photo_cap else {}), **({"clips": clips, "pool_photos": pool_photos} if clips else {}), **({} if timeline_on else {"timeline_on": False}))   # photo_cap: the person's clips take part of the video (clip_capacity); R251: with `clips` the story chooses among photos and video moments in ONE budget
    if flagged:
        logging.warning("photo review flagged %s of %s photos: %s", len(flagged), len(ids), [f["reason"] for f in flagged])
    if story.get("moments_bound"):
        logging.warning("STORY_MOMENTS_BOUND %s", json.dumps(story["moments_bound"], separators=(",", ":")))   # R256: the length can narrate `limit` moments; `merged` neighbours of one day were joined, `dropped` moments left out
    logging.warning("STORY_JSON %s", json.dumps(curate.story_ids(story), separators=(",", ":"), ensure_ascii=False))   # ids, layouts, chapter titles, what was left out and why: no notes, no captions (R251)
    logging.warning("photos: %s uploaded, %s usable (%s with a time, %s with a place), story of %s moments (%s photos used), cost so far $%.4f", len(ids), len(photos), sum(1 for p in photos if p.get("taken")), named, len(curate.moments(story)), len(curate.used_ids(story)), spent.get("photos", 0.0))
    return photos, skipped + flagged, story


def _deck_result(event: Dict[str, Any], video_id: str, user_id: str, prompt: str, minutes: float, spent: Dict[str, float], ask_small, ask_big, catalog) -> Dict[str, Any]:
    """The deck path (flag DECK_TO_VIDEO, docs/DECK_TO_VIDEO.md): the prepared slides -> a plan whose beats show them. Returns what director.direct returns."""
    from common import i18n, intake
    from generate_video.db import set_attributes

    loc = event.get("locale") or "en"
    set_attributes(video_id, {"stage": "deck_reading"})
    deck, images, asset_for = deckio.load(user_id, str(event["deck"]), awsio.prefix(video_id) + "assets/", get=awsio.get_bytes, put=lambda k, b, c: awsio.put_bytes(k, b, c), delete=awsio.delete)
    text = " ".join(deck_plan.slide_text(s, "", 600) for s in deck["slides"])[:6000]   # the safety gate sees the deck's own words too (a deck can be harmful content)
    chk = intake.check((prompt + " " + text)[:8000], options={}, attempts=1, scope="safety")
    spent["intake"] = spent.get("intake", 0.0) + chk.cost_usd   # the check's own cost, c_intake (R182)
    if chk.block:
        return {"legit": False, "reason": i18n.t("deck.blocked", loc), "blocked": chk.block}

    def ask_vision(system: str, user: str, images_: Any) -> str:
        out, meta = llm.complete(system, user, images=images_, max_tokens=2500, model=llm.REVIEW_MODEL, effort="medium")
        spent["deck"] = spent.get("deck", 0.0) + meta["cost_usd"]
        return out

    set_attributes(video_id, {"stage": "deck_writing"})
    result = deck_plan.direct_deck(deck, images, prompt=prompt, minutes=minutes, ask_small=ask_small, ask_big=ask_big, ask_vision=ask_vision, asset_for=asset_for,
                                   language=None if event.get("language") in (None, "auto") else event.get("language"), region=event.get("region"),
                                   options={k: event.get(k) for k in ("platform", "aspect", "brief", "locale")}, music_tracks=catalog, theme=event.get("theme"))
    if not result["legit"]:
        result["reason"] = i18n.t("deck.unusable", loc) if result.get("reason") in ("unsuitable", "no_story", "empty") else result.get("reason", "")
    logging.warning("deck: %s slides, %s beats, %s flagged, cost so far $%.4f", len(deck["slides"]), len((result.get("plan") or {}).get("beats", [])), len(result.get("flagged") or []), sum(spent.values()))
    return result


def _watermark(event: Dict[str, Any], video_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """The plan's `watermark` entry, or None. A custom logo is copied from the person's private store to `<video>/assets/watermark.png` (so every render of this video, and every edit,
    uses the logo as it was when the video was made); if it is gone the video gets the videomk mark when the stack forces one, else none: it never fails a video."""
    from .. import watermark_spec as ws
    spec = ws.parse(event.get("watermark"), strict=False)
    if not spec or spec["mode"] == "none":
        return None
    if spec["mode"] != "custom":
        return spec
    try:
        from common import watermark_store
        data = awsio.get_bytes(watermark_store.logo_key(user_id))
        key = awsio.prefix(video_id) + "assets/watermark.png"
        awsio.put_bytes(key, data, "image/png")
        from .. import watermark as wm_mod
        return {**spec, "asset": key, "hash": wm_mod.logo_hash(data)}
    except Exception:   # noqa: BLE001
        logging.warning("WATERMARK_LOGO_COPY_FAILED video=%s", video_id)
        return {"mode": "videomk"} if os.environ.get("FORCE_WATERMARK", "0") == "1" else None


def _brand(event: Dict[str, Any], video_id: str, user_id: str, wm: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The plan's `brand` entry (docs/BRAND_KIT.md), or None: the profile the launcher settled for this video, and the logo copied from the person's private store into the
    video's own folder (the SAME file a custom-logo watermark uses: one copy per video, so an edit or a re-render draws the logo as it was). A logo that cannot be read is
    left out (the closing card then shows the line alone): it never fails a video."""
    from .. import brand_spec
    raw = event.get("brand")
    prof = brand_spec.parse({k: v for k, v in raw.items() if k in brand_spec.KEYS}, strict=False) if isinstance(raw, dict) else None
    if not prof:
        return None
    out = {k: prof[k] for k in ("colour", "font", "closing_card", "line")}
    if raw.get("logo") is True and prof["closing_card"]:
        try:
            if wm and wm.get("mode") == "custom" and wm.get("asset"):
                out["logo"] = {"asset": wm["asset"], "hash": wm.get("hash")}
            else:
                from common import watermark_store
                from .. import watermark as wm_mod
                data = awsio.get_bytes(watermark_store.logo_key(user_id))
                key = awsio.prefix(video_id) + "assets/watermark.png"
                awsio.put_bytes(key, data, "image/png")
                out["logo"] = {"asset": key, "hash": wm_mod.logo_hash(data)}
        except Exception:   # noqa: BLE001
            logging.warning("BRAND_LOGO_COPY_FAILED video=%s", video_id)
    return out


def _prefetch(event: Dict[str, Any], video_id: str, prompt: str, minutes: float, web: bool) -> Optional[Any]:
    """R308 (audit F26), knob `ai_parallel_prep`: for a request with photos the planner's first small steps (S0; the encyclopedia queries and fetch when no web research can run) start NOW,
    while the photos are read, instead of after them. None when the knob is off, the request has no photos or is a deck. Never raises: without it the planner asks in line as it always did."""
    if not ai_knobs.on("ai_parallel_prep") or not event.get("media") or (event.get("deck") and os.environ.get("DECK_TO_VIDEO") == "1"):
        return None
    try:
        skip = researcher.skip_reason(prompt, own=True, own_media_only=event.get("own_media_only") is True)   # the same rule the planner applies (a request with photos is `own`)
        notes = (not web and not skip) or (bool(skip) and not ai_knobs.on("ai_skip_encyclopedia_personal"))   # the encyclopedia is fetched early only when the planner is certain to fetch it
        ckpt = v3_checkpoint.Checkpoint(v3_checkpoint.key_of(awsio.prefix(video_id)), load=awsio.get_json, save=awsio.put_json)
        return v3_director.Prefetch(prompt, minutes=minutes, region=event.get("region"), language=narration_language.requested(event.get("language"), prompt),
                                    options={"locale": event.get("locale")}, notes=notes, checkpoint=ckpt)
    except Exception:   # noqa: BLE001
        logging.exception("V3_PREFETCH_NOT_STARTED")
        return None


def _settle_prefetch(video_id: str, prep: Optional[Any]) -> None:
    """The Plan step ends before the planner ran (no usable photo, a failure while reading them): what the early steps cost is still recorded on the video."""
    if prep is None:
        return
    try:
        usd = prep.wait().ledger.total
        if usd > 0:
            costs.add_cost(video_id, usd, part="script")
    except Exception:   # noqa: BLE001 - bookkeeping never hides the real result
        logging.exception("V3_PREFETCH_COST_NOT_RECORDED")


def _v3_attributes(research: Dict[str, Any], steps: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """What the video item keeps of the planner's calls (scripts/v3_fallback_report.py, docs/ENGINE_V3_SWITCH.md): `v3_stages`, a compact JSON string: stage -> [calls, usd, tokens in, tokens out,
    cache read, cache write]; never returned by get_video. Since R210 there is no fallback: `v3_fallback_reason` and `v3_fallback_cost` of older rows are still readable and never written. Never raises.
    R308 (audit F20): `v3_calls`, a second compact JSON string, so the next audit needs no prompt tap for these: {"t": stage -> [seconds, thinking share in percent (an estimate, null when
    unknown), stop reason when a call did not end normally], "len": beat-sheet stage -> [true word target, count given to the writer, words first written, words after repairs],
    "step": seconds of the parts of the Plan step (photos, planner)}. Numbers and stage names only; never returned by get_video."""
    try:
        v3 = (research or {}).get("v3") or {}
        stages = {k: [int(v.get("calls", 0)), round(float(v.get("cost_usd", 0.0)), 4), int(v.get("tokens_in", 0)), int(v.get("tokens_out", 0)), int(v.get("cache_read_tokens", 0)), int(v.get("cache_write_tokens", 0))]
                  for k, v in (v3.get("stages") or {}).items()}
        calls = {**({"t": v3["calls"]} if v3.get("calls") else {}), **({"len": v3["lengths"]} if v3.get("lengths") else {}), **({"step": {k: round(float(s), 1) for k, s in steps.items()}} if steps else {})}
        if stages and calls and len(json.dumps(calls, separators=(",", ":"))) <= 6000:   # (a long video in sections is about 2 kB; never a row that grows without bound)
            return {"v3_stages": json.dumps(stages, separators=(",", ":"), sort_keys=True), "v3_calls": json.dumps(calls, separators=(",", ":"), sort_keys=True)}
        return {"v3_stages": json.dumps(stages, separators=(",", ":"), sort_keys=True)} if stages else {}
    except Exception:   # noqa: BLE001 - bookkeeping never fails the plan
        logger.exception("V3_ATTRIBUTES_FAILED")
        return {}


def _sound_run(event: Dict[str, Any]) -> Dict[str, Any]:
    """Slice 8 (docs/NARRATION_PACE.md): {"voiceless": bool, "pace": "slower" | "faster" | None} for this video, from the typed fields (the form, or the words through
    `creative_brief.apply`), each only while its knob is on; and the length module is told, so every speech estimate of this run (the writer's budget, the cut to length,
    the first-video gate's length check) follows it. Knobs off or nothing asked: {voiceless False, pace None} and every estimate is what it was."""
    from .. import length as length_mod
    sound_choice.use(None)
    picked = sound_choice.chosen(event)
    voiceless = picked.get("voice") == sound_choice.NONE and sound_choice.knob(sound_choice.NARRATION_KNOB)
    pace = picked.get("pace") if (picked.get("pace") and not voiceless and sound_choice.knob(sound_choice.PACE_KNOB)) else None
    length_mod.set_run(sound_choice.TEMPO.get(pace) if pace else None, voiceless)
    return {"voiceless": voiceless, "pace": pace}


def _creative_brief(event: Dict[str, Any], own_prompt: str, full_prompt: str) -> Optional[Dict[str, Any]]:
    """Slice 2 of docs/AI_FLOW_REDESIGN.md: the resolved Creative Brief of this request (common/creative_brief.py), or None while the knob `creative_brief_on` is off. The plan
    step's longer text (the request plus an attached document) is bound to the creator's own words, so every reader of this run answers from the one reading. Never fails a plan."""
    creative_brief.use(None)   # this run's `ai` knobs decide (a warm function never keeps another request's answer)
    sound_choice.use(None)     # slice 8: the same for `narration_off_on` and `pace_on`
    from common import lang_names as _ln
    _ln.use(None)              # 4 Dec 2026: narration_cjk_on and voice_longform_on come from this run's `ai` knobs
    if not creative_brief.enabled():
        return None
    try:
        from common import brief_reading
        brief_reading.bind_packed(own_prompt, event.get("brief_reading"))   # slice 3 (knob `creative_brief_model_on`): the request reading the launcher wrote into the request answers for these words; none: the keyword rules
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READING_BIND_FAILED")
    try:
        return creative_brief.for_event(event, own_prompt, full_prompt)
    except Exception:   # noqa: BLE001
        logger.exception("CREATIVE_BRIEF_FAILED")
        return None


def _ladder_record(record: list, plan: Dict[str, Any], cbrief: Optional[Dict[str, Any]], own_prompt: Any, video_id: Optional[str]) -> list:
    """Slice 6 of docs/AI_FLOW_REDESIGN.md (knob `degrade_ladder_on`): the record also says what became of the wishes the checks know (the list size, an element asked for or refused),
    measured on the finished plan, and a PRICED item that was asked and not delivered is returned through the existing mechanism (engine/degrade.refund_hook -> common/edit_refund.py).
    No element of the ladder has a price of its own, so a swap alone never reads the row and never returns anything."""
    from .. import brief_problems, degrade
    if cbrief:
        record = delivery.compact(brief_problems.merge(record, brief_problems.record_entries(own_prompt, plan, record)))   # R493: an `unmapped` wish a check answers is listed once
        for v in brief_problems.plan_violations(cbrief, plan):
            logger.warning("BRIEF_VIOLATION %s", v)   # expected: never (the typed switches are enforced by code)
    if video_id and any(e.get("item") in degrade.PRICED and e.get("status") in degrade.NOT_DELIVERED for e in record):
        back = degrade.refund_hook(video_id, record, get_video_item(video_id) or {})
        if back:
            logger.warning("LADDER_REFUND video=%s %s", video_id, back)
    return record


def _delivery_record(event: Dict[str, Any], plan: Dict[str, Any], result: Dict[str, Any], info: Dict[str, Any], cbrief: Optional[Dict[str, Any]] = None, own_prompt: Any = None,
                     video_id: Optional[str] = None) -> Optional[list]:
    """Slice 1 of docs/AI_FLOW_REDESIGN.md: the delivery record of this plan (common/delivery.py), or None while the knob `delivery_record_on` is off. Information only: any
    trouble leaves the video without a record, never without a plan."""
    if not ai_knobs.on(delivery.KNOB):
        return None
    try:
        if ai_knobs.on("degrade_ladder_on"):   # slice 6: the same record, plus the lines of the checked wishes and the refund hook
            return _ladder_record(delivery.build(event=event, plan=plan, warnings=result.get("warnings"), info=info, brief_entries=creative_brief.delivery_entries(cbrief, plan) if cbrief else None), plan, cbrief, own_prompt, video_id) or None
        return delivery.build(event=event, plan=plan, warnings=result.get("warnings"), info=info, brief_entries=creative_brief.delivery_entries(cbrief, plan) if cbrief else None) or None
    except Exception:   # noqa: BLE001
        logger.exception("DELIVERY_RECORD_FAILED")
        return None


def _look_attribute(plan: Dict[str, Any]) -> Dict[str, Any]:
    """The video record's `look` (docs/CREATE_API.md "Video look"): which look the video got, who chose it and why, the share of its time in the look."""
    try:
        from decimal import Decimal

        from .. import art_direction
        rec = art_direction.record(plan)
        if not rec:
            return {}
        return {"look": {k: (Decimal(str(v)) if isinstance(v, float) else v) for k, v in rec.items() if v is not None}}
    except Exception:  # noqa: BLE001 - the record is information, never a reason to fail a plan
        logger.exception("LOOK_ATTRIBUTE_FAILED")
        return {}


def _director_ask(system: str, user: str, max_tokens: int, spent: Dict[str, float]) -> str:
    """R333: the director's ONE small model call (cutaway choice and chapter titles), a typed answer checked in code (edit_director/cutaways.py); its cost stays on the video."""
    from common import model_roles

    from ..edit_director import cutaways as cw
    text, meta = llm.complete(system, user, max_tokens=max_tokens, model=model_roles.sonnet(), effort="low", thinking="off", output_format=cw.SCHEMA)
    spent["script"] = spent.get("script", 0.0) + float(meta.get("cost_usd") or 0.0)
    logging.warning("EDIT_DIRECTOR_CALL model=%s tokens_in=%s tokens_out=%s usd=%.5f", meta.get("model"), meta.get("tokens_in"), meta.get("tokens_out"), float(meta.get("cost_usd") or 0.0))
    return text


def _director_decide(recs, route, event, ask_director):
    """R333: (director block, EDL, music catalogue) for a request the edit director makes, else (None, None, []). Any trouble: the earlier path (no director), never a failed video."""
    block = route.get("director") if len(recs) == 1 and not route.get("trim") else None
    if not block or event.get("edit_route", {}).get("route") != "recording":
        return None, None, []
    try:
        from ..edit_director import wire
        try:
            catalog = library.load_catalog(awsio.get_json)
            picked = sound_choice.narrow(catalog, event)   # R477: the mood or the track the creator chose narrows the bed the edit director may add
            catalog = [t for t in catalog if t["id"] == picked["track"]] if picked["track"] else picked["catalog"]
        except Exception:   # noqa: BLE001
            catalog = []
        return block, wire.decide(recs[0], route, block, ask=ask_director, catalog=catalog), catalog
    except Exception:   # noqa: BLE001
        logging.exception("EDIT_DIRECTOR_FAILED (the video is made without it)")
        return None, None, []


def _director_apply(plan, edl, route, block, catalog, video_id, loc):
    """R333: the director's layers on the checked plan, the pictures of its cutaways, and what is returned to the person. -> {summary, row} or None (the plan is then as built before)."""
    import copy

    from common import edit_note, edit_refund

    from .. import stock, costs as costs_mod
    from ..edit_director import wire
    saved = copy.deepcopy(plan["layers"])

    def fetch_picture(query, narration):
        unsplash_key = get_secret_param("/videomk/unsplash_access_key", quiet=True)
        openverse_key = stock.optional_secret(stock.OPENVERSE_KEY_PARAM, get_secret_param)
        r = stock.scout_reviewed(query, narration, "", unsplash_key=unsplash_key, **({"openverse_key": openverse_key} if openverse_key else {}))
        return {"jpeg": (r or {}).get("jpeg"), "entry": (r or {}).get("entry"), "cost_usd": float(((r or {}).get("review") or {}).get("cost_usd", 0.0))} if r else None
    try:
        sm = wire.apply(plan, edl, route, block, catalog=catalog, seed=video_id, fetch_picture=fetch_picture, put_bytes=lambda k, b: awsio.put_bytes(k, b, "image/jpeg"), key_prefix=awsio.prefix(video_id) + "assets/")
    except Exception:   # noqa: BLE001
        logging.exception("EDIT_DIRECTOR_APPLY_FAILED (the plan keeps what the request check typed)")
        plan["layers"] = saved
        plan.pop("edl", None)
        return None
    if sm["cost_usd"]:
        try:
            costs_mod.add_cost(video_id, sm["cost_usd"], part="stock")
        except Exception:   # noqa: BLE001
            logging.exception("could not record the cost of the cutaway pictures")
    refunded = False
    free = sm["free"]
    if free == "nothing":
        if edit_refund.everything(video_id)["failed"]:
            free = None   # R339: the wallet did not give the charge back: neither the note nor the row may say the video was free (the failure is logged at ERROR and flagged on the row)
    elif sm["refund_supplement"]:
        r = edit_refund.supplement(video_id)
        refunded = bool(r["credits"]) and not r["failed"]   # the note says "returned" only when the wallet really gave them back
    logging.warning("EDIT_DIRECTOR video=%s done=%s missing=%s cutaways=%s free=%s refund_supplement=%s", video_id, sm["done"], sm["missing"], sm["cutaways"], sm["free"], sm["refund_supplement"])
    if not plan.get("note_key"):
        plan["note"] = edit_note.compose(sm["done"], sm["missing"], loc, refunded_scenes=refunded, free=free)
    row = {"edit_done": json.dumps(sm["done"]), "edit_missing": json.dumps(sm["missing"]), **({"edit_free": free} if free else {}), "edit_cutaways": sm["cutaways"]}
    return {"summary": sm, "row": row}


def _board_ask(route: Dict[str, Any], spent: Dict[str, float]):
    """R337b: the ONE typed model call of a split layout (the content of the boards: title, kind, 3 to 6 things the speaker named), ON by default for a request that asked for the layout; `SPLIT_BOARD_MODEL=0`
    switches it off (the keyword boards then, no cost). One call per video, its ceiling is engine/split_boards.MODEL_CEILING_USD (USD 0.10, estimated before the call from its size) and its answer is checked in
    code (split_boards.checked_board). Its cost is added to the video's like every other model call."""
    from common import edit_split
    if not edit_split.is_split(route.get("layout")) or os.environ.get("SPLIT_BOARD_MODEL") == "0":
        return None
    from .. import split_boards as sb
    from common import model_roles

    def ask(system: str, user: str, max_tokens: int) -> str:
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=model_roles.sonnet(), effort="low", thinking="off", output_format=sb.BOARD_SCHEMA)
        spent["script"] = spent.get("script", 0.0) + float(meta.get("cost_usd") or 0.0)
        logging.warning("REC_SPLIT_BOARDS model=%s tokens_in=%s tokens_out=%s usd=%.5f", meta.get("model"), meta.get("tokens_in"), meta.get("tokens_out"), float(meta.get("cost_usd") or 0.0))
        return text
    return ask


def _dub_refund(plan: Dict[str, Any], route: Dict[str, Any], info: Dict[str, Any], video_id: str, loc: str) -> bool:
    """R365: the person asked for a second voice (the route's `dub`), it was charged as its own line (row `edit_dub`) and the plan holds no dub layer: the line is returned (common/edit_refund.dub, once, retryable) and
    the one line says so ONLY when the wallet really gave the credits back. -> True when returned."""
    if not route.get("dub") or (plan.get("layers") or {}).get("dub"):
        return False
    logging.warning("REC_DUB_NOT_MADE video=%s language=%s reason=%s", video_id, route.get("dub"), info.get("dub_error") or "-")
    from common import edit_intent, edit_refund
    r = edit_refund.dub(video_id)
    if r["failed"] or not r["credits"]:
        return False
    plan["note"] = " ".join(x for x in (plan.get("note"), edit_intent.note_text(edit_intent.NOTE_DUB_NOT_MADE, loc)) if x)
    return True


def _split_refund(plan: Dict[str, Any], route: Dict[str, Any], video_id: str, loc: str) -> bool:
    """R346: a split layout was asked and charged (its boards are the extra scenes, row `edit_supplement`), but the plan holds no board (not landscape, too short, no speech): the extra credits are returned
    through the same machinery as the director's pictures (common/edit_refund.supplement, once, retryable) and the one line says so ONLY when the wallet really gave them back. -> True when returned."""
    from common import edit_refund, edit_split
    if not edit_split.is_split(route.get("layout")) or (plan.get("layers") or {}).get("split"):
        return False
    r = edit_refund.supplement(video_id)
    if r["failed"] or not r["credits"]:
        return False
    from common import i18n
    plan["note"] = " ".join(x for x in (plan.get("note"), i18n.t("rec.edit.no_scenes_refund", loc)) if x)
    return True


def _split_note(plan: Dict[str, Any], loc: str, directed: bool = False) -> Dict[str, Any]:
    """R337b: a split-layout plan with boards gets its plain line (en / es), only what is really in it: the boards (number and side), the headline, the subtitles column, the panel motion. It is the plan's `note` (the
    202 of the retry path and the editor) and `description` (the watch page), and the row keeps the counts, from which the finished video's line is composed (common/edit_note.split_from_row). {} when there is no split."""
    sp = (plan.get("layers") or {}).get("split")
    if not sp or not sp.get("boards"):
        return {}
    from common import edit_note
    caps = bool(plan.get("captions"))
    line = edit_note.split_line(len(sp["boards"]), sp["side"], True, caps, bool(sp.get("motion")), plan.get("note_key") or "", loc)
    plan["note"] = line
    plan["description"] = line
    row = {"split_boards": len(sp["boards"]), "split_side": sp["side"], "split_headline": True, "split_captions": caps, "split_motion": bool(sp.get("motion")), "split_note": plan.get("note_key") or ""}
    return {**row, **({} if (plan.get("note_key") or directed) else {"rec_note": "split_done"})}


def _recording_result(event: Dict[str, Any], video_id: str, user_id: str, prompt: str, base: Dict[str, Any]) -> Dict[str, Any]:
    """R314, a recording-led video (docs/RECORDING_LED_SLICE1_PLAN.md): the plan is an edit decision list built by code (engine/recording_plan.py) from `recording.json`, which the understand step kept in the
    video's assets (the recording's facts, where the original lies, its spoken words, already screened). No script planner, no research, no photos, no stock, no narration, no music: nothing of the beat
    plan's path runs. The ONE model call is the translation of the subtitle cues, when another language was asked; its answer is checked in code and a rejected one leaves the subtitles in the spoken language.
    Returns what the Plan step returns: no beats to make (`beat_ids` is empty), the plan's key, the revision."""
    from common import edit_intent, i18n, model_roles, safety

    from .. import recording_plan as rp
    route = edit_intent.route_of(event)
    ref = event.get("recording") if isinstance(event.get("recording"), dict) else {}
    began = time.monotonic()
    if not ref.get("key"):
        raise rp.RecordingUnavailable("the understand step kept no recording for this video")
    recs = [awsio.get_json(str(k)) for k in (ref.get("keys") if isinstance(ref.get("keys"), list) and ref.get("keys") else [ref["key"]])]   # R326: one recording.json per recording, in the order attached
    spent: Dict[str, float] = {}
    loc = str(event.get("locale") or "en")

    def ask(system: str, user: str, max_tokens: int) -> str:
        model, effort = model_roles.rec_translate_model_and_effort()
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=model, effort=effort, thinking="off", output_format=rp.TRANSLATE_SCHEMA)
        spent["script"] = spent.get("script", 0.0) + float(meta.get("cost_usd") or 0.0)
        if meta.get("stop_reason") == "max_tokens":
            logging.warning("REC_TRANSLATE_CUT tokens_out=%s", meta.get("tokens_out"))
        logging.warning("REC_TRANSLATE model=%s tokens_in=%s tokens_out=%s usd=%.5f", meta.get("model"), meta.get("tokens_in"), meta.get("tokens_out"), float(meta.get("cost_usd") or 0.0))
        return text

    block, edl, catalog = _director_decide(recs, route, event, ask_director=lambda system, user, n: _director_ask(system, user, n, spent))
    try:
        plan, info = rp.build_many(recs, captions=route.get("captions"), directed_spine=edl["spine"] if edl else None, aspect=event.get("aspect"), ready_aspects=format_options.ready_aspects(), ask=ask, screen=safety.screen, prompt=prompt, locale=loc,
                                   note=route.get("note"), default_title=i18n.t("rec.title_default", loc), trim=route.get("trim"), framing=route.get("crop"),   # R326: the typed cut and crop of the request (never a prompt)
                                   layout=route.get("layout"), orientation=route.get("orientation"), motion=route.get("motion"), look=route.get("look"), cutout=route.get("cutout"), board_ask=_board_ask(route, spent), dub=route.get("dub"))   # R365: dub = the typed language (state_of/route_of); its translation uses the same `ask` (own prompt: engine/recording_dub.TRANSLATE_SYSTEM)   # R337 hook: the split layout, the format wish and the panel motion (typed); the board-content call is off unless SPLIT_BOARD_MODEL=1
    finally:
        for part, usd in spent.items():   # what the translation cost is kept on the video even when the plan then fails
            try:
                costs.add_cost(video_id, usd, part=part)
            except Exception:   # noqa: BLE001 - bookkeeping never hides the real result
                logging.exception("could not record the cost of a recording plan")
    plan["frame"] = format_options.frame_dict(plan["aspect"], event.get("resolution"), event.get("platform"))   # the picture size: the timeline, the renderer read it back
    plan["target_seconds"] = int(math.ceil(plan["duration"] - 1e-6))   # the length made (and billed at Create: the recording's own length)
    if plan.get("note_key"):
        plan["note"] = edit_intent.note_text(plan["note_key"], loc)   # one line for the person, composed here (en / es)
    wm = _watermark(event, video_id, user_id)
    if wm:
        plan["watermark"] = wm
    br = _brand(event, video_id, user_id, wm)   # docs/BRAND_KIT.md (a recording-led video takes the closing card only)
    if br:
        plan["brand"] = br
    if prompt_tap.armed():
        plan["prompt_tap"] = True
    errs = rp.validate(plan)
    if errs:
        raise RuntimeError("the recording plan failed its own rules: " + "; ".join(errs[:5]))
    from common import edit_finish   # R326 hook: the request's grade and overlay text travel with the plan (after the plan's own rules: they are checked by edit_finish, not by recording_plan.validate)
    plan["layers"].update(edit_finish.layers_of(route))
    if route.get("polish") is True:   # R378: "Polish my voice" (the typed `voice_polish` on, free): the timeline carries it to the audio step (engine/voice_polish.py); sound only
        plan["layers"]["voice_polish"] = {"on": True}
    if route.get("soften") is True:   # R392: "Soften skin" (the typed `soften` on, free, Experimental): the timeline carries it to the picture step (engine/soften.py); the strength is fixed at natural
        plan["layers"]["soften"] = {"on": True, "strength": "natural"}
    _dub_refund(plan, route, info, video_id, loc)   # R365: a second voice that was asked and charged but has no layer (no speech, same language, translation rejected): its own credits come back
    _split_refund(plan, route, video_id, loc)   # R346: the extra scenes of a split layout come back when no board was made
    directed = _director_apply(plan, edl, route, block, catalog, video_id, loc) if edl else None   # R333: the edit director's layers, pictures, charge returns and the one line
    if event.get("music") == "off":   # R363: Music = Off wins over any bed the director added (the typed edit.music False already stops it; this is the backstop)
        (plan.get("layers") or {}).pop("music", None)
    if event.get("motion_style") == "dynamic" and not event.get("reduced_motion"):   # R530: Dynamic on a recording-led video = its captions pop (engine/recording_render.pop_captions); the film itself is never touched
        plan["motion_style"] = "dynamic"
    split_row = _split_note(plan, loc, bool(directed))   # R337b: what the split layout really made, said plainly (the plan's note and description, the row's counts)
    key = awsio.prefix(video_id) + "plan_r1.json"
    awsio.put_json(key, plan)
    if info.get("cut", {}).get("mode"):
        logging.warning("REC_CUT video=%s %s", video_id, json.dumps(info["cut"], sort_keys=True))
    logging.warning("REC_PLAN video=%s seconds=%s aspect=%s words=%s cues=%s captions=%s from=%s translated=%s translation_error=%s note=%s stats=%s", video_id, plan["duration"], plan["aspect"], info["words"], info["cues"],
                    (plan["layers"].get("captions") or {}).get("language"), (plan["layers"].get("captions") or {}).get("from"), info["translated"], info["translation_error"] or "-", info.get("note") or "-", json.dumps(info.get("stats") or {}))
    update_status(video_id, "ASSETS_CREATION", extra_attributes={"title": plan["title"], "n_beats": 0, **making_progress.plan_attributes(plan), "planner": rp.PLANNER, "plan_kind": rp.KIND,
                                                                        **({"rec_note": plan["note_key"]} if plan.get("note_key") else ({"rec_note": "directed", **directed["row"]} if directed else {})), **split_row})
    steps = json.dumps({"step": {"plan": round(time.monotonic() - began, 1)}}, separators=(",", ":"))
    set_attributes(video_id, {"plan_key": key, "rev": 1, "v3_calls": steps},
                   remove=["v3_stages", "v3_fallback_reason", "v3_fallback_cost", "v3_research_reused_usd", "plan_checkpoint", "plan_failed_stage", "media_used"] + ([] if (plan.get("note_key") or directed or split_row.get("rec_note")) else ["rec_note"]))
    return {**base, "plot": {"legit": True}, "plan_key": key, "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": []}


def _guardrail_output(plan: Dict[str, Any], video_id: str, event: Dict[str, Any], script_mode: bool, call=None, rewrite=None) -> Optional[str]:
    """R523 (docs/GUARDRAILS_DESIGN.md section 5): everything the finished plan will say or show, read by the guardrail (source OUTPUT) before speech, search and
    render are paid. Knobs `guardrails_output_on` (act) and `guardrails_output_shadow_on` (log only); off or no guardrail configured: nothing happens.
    -> None to go on, or the polite refusal (the video fails as refused and MarkFailed refunds it). Never a strike, never a hold. Never raises."""
    try:
        from common import guardrails
        m = guardrails.mode("output")
        if m == guardrails.OFF:
            return None
        r = guardrails.output_check(plan, script_mode=script_mode, rewrite=(rewrite or guardrails.bedrock_rewrite) if m == guardrails.ON else None, call=call) if m == guardrails.ON else \
            guardrails.output_check(json.loads(json.dumps(plan, default=str)), script_mode=True, call=call)   # shadow: a copy, no rewrite
        guardrails.log_output(m, r, video_id)
        if r.cost_usd > 0:
            try:
                costs.add_cost(video_id, r.cost_usd, part="guard")
            except Exception:   # noqa: BLE001 - bookkeeping never stops a video
                logging.exception("GUARDRAIL_COST_NOT_RECORDED")
        if m == guardrails.ON and r.action == "refuse":
            from common import safety_judge
            return safety_judge.soft_message("es" if str(event.get("locale") or "").startswith("es") else "en")
        return None
    except Exception:   # noqa: BLE001 - the request was checked on the way in; a bug here never fails a video
        logging.exception("GUARDRAIL_OUTPUT_HOOK_FAILED")
        return None


def attach_documents(prompt: str, event: Dict[str, Any], user_id: str, read=None) -> str:
    """R408: the text of an attached reference document (script or notes) goes to the planner as ONE fenced `<document_data>` block after the person's own words (common/documents.planner_text): content
    to speak from, never instructions. Characters beyond the knob `doc_planner_max_chars` are not used (the long-document slice adds map and reduce). A text that cannot be read (expired after its two
    days, deleted) leaves the request as it was: the video is made from the words and the photos, and the log says so (a code, never the text)."""
    docs = event.get("documents")
    if not isinstance(docs, list) or not docs:
        return prompt
    from common import documents, plans
    try:
        cap = int(plans.config().get("doc_planner_max_chars", documents.PLANNER_MAX_CHARS))
    except Exception:   # noqa: BLE001
        cap = documents.PLANNER_MAX_CHARS
    for d in docs[:documents.MAX_DOCUMENTS]:
        if not isinstance(d, dict):
            continue
        try:
            stored = documents.load_doc(read or awsio.get_bytes, user_id, str(d.get("id")))
            text = str(stored.get("text") or "")
        except Exception as e:   # noqa: BLE001
            logging.warning("DOCUMENT_TEXT_UNAVAILABLE %s", type(e).__name__)
            continue
        if not text.strip():
            continue
        mode = d.get("mode") if d.get("mode") in ("verbatim", "brief") else "brief"
        source = None
        if stored.get("format") == "web":   # R475 (docs/WEB_ADDRESS_INPUT.md): a web page is retold with its source named; its title, site, date and address are data inside the fence
            from common import web_source
            source, mode = web_source.source_of(stored), "brief"
        prompt = documents.planner_text(prompt, {"id": str(d.get("id")), "mode": mode, "words": len(text.split())}, text, cap, source=source)
    return prompt


def script_beats(event: Dict[str, Any], own_prompt: str, user_id: str, read=None) -> Tuple[Optional[List[str]], Optional[Dict[str, Any]]]:
    """Slice 7 (docs/SCRIPT_MODE.md): the creator's text, cut into beats by code, when Create decided script mode (`script_mode` {mode: creator_text, from, words, fingerprint}).
    The text is read again from where it came from (the request, or the document under the person's own prefix) and must have the fingerprint Create priced: anything else
    is today's video, with `verified: False` in the plan's record (never a failed plan). -> (beats or None, the record or None)."""
    sm = event.get("script_mode")
    if not isinstance(sm, dict) or sm.get("mode") != "creator_text":
        return None, None
    from common import documents, script_mode
    doc = None
    if sm.get("from") == "document":
        ids = [str(d.get("id")) for d in (event.get("documents") or []) if isinstance(d, dict)]
        try:
            doc = documents.load_text(read or awsio.get_bytes, user_id, ids[0])
        except Exception as e:   # noqa: BLE001 - expired or deleted: the video is made from the words as today, and the record says so
            logging.warning("SCRIPT_MODE_TEXT_UNAVAILABLE %s", type(e).__name__)
            return None, {**sm, "verified": False, "reason": "text_unavailable"}
    text = script_mode.creator_text_span(own_prompt, sm.get("span")) if sm.get("span") and doc is None else None   # R559: the brief reader's span (offsets the launcher decided; the instructions around the narration are never read)
    if text is None:
        text, _ = script_mode.creator_text(own_prompt, doc)
    if script_mode.fingerprint(text) != sm.get("fingerprint"):
        logging.error("SCRIPT_MODE_FINGERPRINT_MISMATCH words=%s priced=%s", len(text.split()), sm.get("words"))   # expected never: the launcher and this step read the same text with the same function
        return None, {**sm, "verified": False, "reason": "fingerprint"}
    beats, who = script_mode.split_turns(text)   # R559: a labelled dialogue ("Narrator 1: ...") is one beat per turn with its speaker; the labels are names, never spoken
    if not beats:
        beats, who = script_mode.split_beats(text), []
    logging.warning("SCRIPT_MODE beats=%s words=%s from=%s speakers=%s", len(beats), len(text.split()), sm.get("from"), len(set(who)))   # counts only
    return beats, {**sm, "beats": len(beats), **({"speakers": who} if who else {})}


def _reuse_result(event: Dict[str, Any], video_id: str, base: Dict[str, Any]) -> Dict[str, Any]:
    """W3.2: the Plan step of a video made from another finished video (engine/reuse_run.py). A plan that cannot be reused after all (its files are gone, a board does
    not fit the new shape, the translation could not be used) FAILS the video with its reason: the workflow's MarkFailed gives every credit back."""
    from .. import reuse_run
    update_status(video_id, "PLOT_CREATION")
    making_progress.begin(video_id)
    out = reuse_run.run(event, video_id, reuse_run.real_deps(video_id))
    if out.get("rejected"):
        return {**base, "plot": {"legit": False, "reason": "The translated words did not pass the safety check."}}
    if out.get("blocked"):
        logging.warning("REUSE_BLOCKED video=%s reason=%s", video_id, out["blocked"])
        raise RuntimeError(f"reuse not possible: {out['blocked']}")
    plan, rec, st = out["plan"], out["record"], out["stats"]
    logging.info("REUSE_PLAN video=%s kind=%s from=%s to=%s beats=%s remake=%s copied=%s clips_copied=%s missing=%s usd=%.5f calls=%s",
                 video_id, st.get("kind"), (plan.get("reuse") or {}).get("from"), (plan.get("reuse") or {}).get("to"), len(plan.get("beats") or []), len(out["beat_ids"]),
                 st.get("copied"), st.get("clips_copied"), st.get("missing"), float(out["spend"].get("usd") or 0.0), out["spend"].get("calls"))
    update_status(video_id, "ASSETS_CREATION", extra_attributes={"title": plan.get("title") or "", "n_beats": len(plan["beats"]), **making_progress.plan_attributes(plan), **_look_attribute(plan)})
    set_attributes(video_id, {"plan_key": out["plan_key"], "rev": 1, "delivery": delivery.dumps(rec)})
    return {**base, "plot": {"legit": True}, "plan_key": out["plan_key"], "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": out["beat_ids"]}


def _shorts_result(event: Dict[str, Any], video_id: str, user_id: str, base: Dict[str, Any]) -> Dict[str, Any]:
    """W3.3: the Plan step of a short (engine/clip_shorts_plan.py): the recording's range as the only spine entry, 9:16, whole picture, captions of its own words, the brand's closing card.
    A short that cannot be made (the first video's recording is gone) FAILS with its reason: the workflow's MarkFailed gives the credits back."""
    from common import i18n
    from .. import clip_shorts_plan as csp
    from .. import recording_plan as rp
    update_status(video_id, "PLOT_CREATION")
    making_progress.begin(video_id)
    loc = str(event.get("locale") or "en")
    began = time.monotonic()
    try:
        plan, info, record = csp.build(event, video_id, read_json=awsio.get_json, write_json=awsio.put_json, recording_key=lambda v: awsio.prefix(v) + "assets/recording.json",
                                       locale=loc, default_title=i18n.t("shorts.title_default", loc), ready_aspects=format_options.ready_aspects())
    except (csp.ShortUnavailable, rp.RecordingUnavailable) as e:
        logging.warning("SHORTS_UNAVAILABLE video=%s reason=%s", video_id, e)
        raise RuntimeError(f"short not possible: {e}")
    plan["frame"] = format_options.frame_dict(plan["aspect"], event.get("resolution"), event.get("platform"))
    plan["target_seconds"] = int(math.ceil(plan["duration"] - 1e-6))
    wm = _watermark(event, video_id, user_id)
    if wm:
        plan["watermark"] = wm
    br = _brand(event, video_id, user_id, wm)   # docs/BRAND_KIT.md: the closing card only (the recording keeps its picture)
    if br:
        plan["brand"] = br
    errs = rp.validate(plan)
    if errs:
        raise RuntimeError("the short's plan failed its own rules: " + "; ".join(errs[:5]))
    csp.finish_layers(plan, event)   # the optional title card (an overlay: edit_finish's rules, after the plan's own)
    key = awsio.prefix(video_id) + "plan_r1.json"
    awsio.put_json(key, plan)
    logging.warning("SHORTS_PLAN video=%s from=%s seconds=%s words=%s cues=%s captions=%s", video_id, plan["shorts"]["from"], plan["duration"], info["words"], info["cues"], bool(plan.get("captions")))
    update_status(video_id, "ASSETS_CREATION", extra_attributes={"title": plan["title"], "n_beats": 0, **making_progress.plan_attributes(plan), "planner": rp.PLANNER, "plan_kind": rp.KIND})
    steps = json.dumps({"step": {"plan": round(time.monotonic() - began, 1)}}, separators=(",", ":"))
    set_attributes(video_id, {"plan_key": key, "rev": 1, "v3_calls": steps, "delivery": delivery.dumps(record)})
    return {**base, "plot": {"legit": True}, "plan_key": key, "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": []}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    video_id = str(event["video_id"])
    if any(k not in event for k in exec_input.PERSONAL):   # R353: the workflow input carries no request text or coordinates (they would stay in AWS history 90 days): read them from the video's own record
        event = exec_input.hydrate(event, get_video_item(video_id))
    user_id = str(event.get("user_id", ""))
    if isinstance(event.get("shorts"), dict):   # W3.3 (docs/CLIP_SHORTS.md): a short cut from the recording of a finished recording-led video: no planning call
        return _shorts_result(event, video_id, user_id, {"video_id": video_id, "user_id": user_id, "usage_day": event.get("usage_day")})
    if isinstance(event.get("reuse"), dict):   # W3.2 (docs/MAKE_ANOTHER.md): the same finished video in another shape or language, from its stored plan: no planning call
        ai_knobs.set(event.get("ai"))
        return _reuse_result(event, video_id, {"video_id": video_id, "user_id": user_id, "usage_day": event.get("usage_day")})
    prompt = str(event.get("prompt", ""))[:prompt_limits.MAX_ALLOWED]   # R407: whole (the launcher enforced the server knob); only a hard backstop here
    own_prompt = prompt   # the creator's own words: what the Creative Brief reads (an attached document asks for nothing)
    prompt = attach_documents(prompt, event, user_id)   # R408: an attached text document, fenced, after the person's own words
    fixed_beats, script_rec = script_beats(event, own_prompt, user_id)   # slice 7: the creator's own text, narrated as written (None: the writer writes the script, as always)
    minutes = min(MAX_MINUTES, max(0.25, float(event.get("target_minutes") or DEFAULT_MINUTES)))
    base = {"video_id": video_id, "user_id": user_id, "usage_day": event.get("usage_day")}
    prompt_tap.arm(event.get("prompt_tap") is True, video_id=video_id, user_id=user_id, phase="plan")   # R305: only True as the launcher wrote it (an allow-listed test account); anything else switches the tap off
    ai_knobs.set(event.get("ai"))   # R308: the AI quick-win knobs as the launcher wrote them into this video's request (none: everything as before)
    try:   # R559: the instruction sentences of the request, for the safety net after the script (an instruction is never narrated or captioned); empty (nothing checked) with the knob off
        from common import brief_reader
        sm_span = (event.get("script_mode") or {}).get("span") if isinstance(event.get("script_mode"), dict) else None
        brief_reader.set_context(brief_reader.instruction_sentences(own_prompt, tuple(sm_span) if sm_span else None) if ai_knobs.on("brief_reader_on") else [])
    except Exception:   # noqa: BLE001 - a check that fails checks nothing
        logging.exception("BRIEF_READER_CONTEXT_FAILED")
    voices.set_variant_lock(True if event.get("variant_lock") is True else None)   # R297: the stack knob `speech_variant_lock` (off by default) as the launcher wrote it into this video's request
    planner = v3_director.PLANNER
    direct = v3_director.direct
    treatment = treatment_switch.of_event(event) == treatment_switch.ON   # a treatment before the beat sheet, fixed when the video was created (docs/ENGINE_V3_TREATMENT.md)
    extra_kw = {"treatment": True} if treatment else {}   # nothing is passed when it is off: the call is exactly what it was

    fv_gate = first_gate.applies(event)   # a first video (R196): checked before render and, in Finalize, after it
    attempt = int(event.get("fv_attempt") or 1) if fv_gate else 1
    gate_rec: Dict[str, Any] = {}
    update_status(video_id, "PLOT_CREATION")
    making_progress.begin(video_id)   # the Making status of an earlier attempt is forgotten (docs/CREATE_API.md "Making status")
    from common import edit_intent
    if edit_intent.is_recording(event):   # R314: the request keeps the person's recording as the video (the route Create stored in `edit_route`): an edit decision list, not a script
        return _recording_result(event, video_id, user_id, prompt, base)
    from common import pictures_choice
    pictures_choice.use(None)   # R521: this run's `ai` knobs decide (a warm function never keeps another request's answer)
    pic_asked = pictures_choice.asked(event, own_prompt) if pictures_choice.enabled() else None   # R521: what the creator asked about pictures (form, words, media); None while the knob is off: everything as before
    cbrief = _creative_brief(event, own_prompt, prompt)   # slice 2 of docs/AI_FLOW_REDESIGN.md: the request's wishes read ONCE and resolved with the form by code (None: the knob `creative_brief_on` is off, everything as before)
    if cbrief:
        event = creative_brief.apply(event, cbrief)   # a sure "no music" / "no captions" in words takes the path of the typed switches below (`music: off`, `captions: false`)
    sound = _sound_run(event)   # slice 8 (docs/NARRATION_PACE.md): no narration and the pace of THIS video (form or words), behind their knobs; the length estimates follow from here
    spent: Dict[str, float] = {}   # what was spent, by what it paid for (costs.PARTS)
    event, stage_bg = stage_backdrop.resolve(event, cbrief, video_id, user_id, spent)   # R485 (docs/BACKGROUND_PICKER_R485.md): the Background the creator chose, as ONE scene of the video's shape (None: Automatic, nothing changes)
    tokens: Dict[str, int] = {}    # prompt-cache tokens read and written by the script calls

    def ask_small(system: str, user: str, max_tokens: int = 120, **kw: Any) -> str:
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=llm.REVIEW_MODEL, effort="medium", **kw)
        spent["script"] = spent.get("script", 0.0) + meta["cost_usd"]
        return text

    def note_tokens(meta: Dict[str, Any]) -> None:
        for k in ("cache_read_tokens", "cache_write_tokens"):   # prompt caching (docs/COST_LEVERS_2026-11-28.md): kept on the video next to its cost
            if meta.get(k):
                tokens[k] = tokens.get(k, 0) + int(meta[k])

    cut = [0]   # how many script answers were cut off at the output limit so far: the next one gets more room and less thinking, never the same call again

    def ask_big(system: str, user: str, effort: Optional[str] = None) -> str:
        # room for the whole script: a long video is about 100 tokens per spoken beat plus its scene, and the model's own thinking counts against the limit too
        # (QA 27-29 Nov: three answers in a row cut off at 11,200 tokens by the thinking alone, each paid for, then "no JSON object": docs/VIDEO_RECOVERY_2026-11-29.md)
        text, meta = llm.complete(system, user, max_tokens=retry_max_tokens(minutes, cut[0]), effort=effort or ("low" if cut[0] else None))
        if meta.get("stop_reason") == "max_tokens":
            cut[0] += 1
            logging.warning("the plan was cut off at the output limit (%s tokens) for a %s-minute video", meta.get("tokens_out"), minutes)
        spent["script"] = spent.get("script", 0.0) + meta["cost_usd"]
        note_tokens(meta)
        return text

    def ask_review(system: str, user: str, max_tokens: Optional[int] = None) -> str:
        # the whiteboard self-check's rewrite of failing boards: the model and effort are settings (llm.WB_REVIEW_MODEL / WB_REVIEW_EFFORT). The output limit is the
        # script's own or the director's (whiteboard_policy.director_budget, by number of boards sent), whichever is higher: the thinking of 5 boards took 14k+ tokens on QA
        text, meta = llm.complete(system, user, max_tokens=min(32000, max(plan_max_tokens(minutes), max_tokens or 0)), model=llm.WB_REVIEW_MODEL or None, effort=llm.WB_REVIEW_EFFORT)
        if meta.get("stop_reason") == "max_tokens":
            logging.warning("WB_REVIEW_CUT_OFF tokens_out=%s", meta.get("tokens_out"))
        spent["script"] = spent.get("script", 0.0) + meta["cost_usd"]
        note_tokens(meta)
        return text

    photos, skipped, story = [], [], None
    from common import vidup
    clip_assets = vidup.load_assets(event, awsio.get_json)   # every ready clip of the request (many clips: read back from the file the launcher kept in S3, vidup.spill_assets)
    sees = bool(clip_assets and event.get("media") and os.environ.get("STORY_SEES_CLIPS", "1") != "0")   # R251: the story call is shown the person's videos too (short clips and moments of long videos), as items of the same catalogue as the photos
    if sees:
        pool = clip_capacity.decide_pool(minutes, len(event.get("media") or []), clip_assets)   # ONE pool of picture seconds: what the story is SHOWN; the story decides inside the one budget
        logging.warning("STORY_POOL items=%s clips_shown=%s of %s photos=%s photo_pool=%s pool_s=%s total_s=%s clip_need_s=%s photo_need_s=%s left_out=%s clip_tokens=%s own_sound_cap_s=%s", len(clip_assets), len(pool["clip_ids"]), len(clip_assets), len(event.get("media") or []),
                        pool["photo_pool"], pool["pool_s"], pool["total_s"], pool["clip_need_s"], pool["photo_need_s"], len(pool["left_out"]), pool["clip_tokens"], pool["own_sound_cap_s"])
        capacity = None
    else:
        pool = None
        capacity = clip_capacity.decide(minutes, len(event.get("media") or []), clip_assets) if clip_assets else None   # R243: the clips and photos that fit this length (everything, when everything fits)
    if capacity and not capacity["fits_all"]:
        logging.warning("CLIP_CAPACITY clips=%s used=%s left_out=%s photos=%s photo_cap=%s total_s=%s clip_budget_s=%s", len(clip_assets), len(capacity["clip_ids"]), len(capacity["left_out"]), len(event.get("media") or []),
                        capacity["photo_cap"], capacity["total_s"], capacity["clip_budget_s"])
    used_clip_ids = set(capacity["clip_ids"]) if capacity else set()
    video_assets = [a for a in clip_assets if a["id"] in used_clip_ids] if capacity and not capacity["fits_all"] else clip_assets   # what the planner is given
    if sees:
        shown = set(pool["clip_ids"])
        from common import understand
        video_assets = understand.chosen_view(clip_assets, shown, flag=False)   # the pool, each long video's header (length, sound, what it is about) on its first SHOWN moment
    provider, ask_tools = (None, None) if event.get("no_web_research") is True else _web_tools(spent)   # a first video reads the encyclopedia only (R196): no web agent, no search cost
    prep = _prefetch(event, video_id, prompt, minutes, web=provider is not None and ask_tools is not None)   # R308 (F26): S0 and the encyclopedia start while the photos are read (None: as before)
    steps: Dict[str, float] = {}   # R308 (F20): seconds of the parts of this step, kept on the video with the planner's own per-call record
    began = time.monotonic()
    if event.get("media"):
        try:
            photos, skipped, story = _user_photos(video_id, user_id, event["media"], spent, prompt, minutes, event.get("media_meta"), big=format_options.is_4k(event.get("resolution")),
                                                  photo_cap=capacity["photo_cap"] if capacity else None, **({"timeline_on": False} if event.get("timeline_off") else {}), **({"clips": video_assets, "pool_photos": pool["photo_pool"]} if sees else {}))
        except Exception:
            _settle_prefetch(video_id, prep)
            raise
        if sees and story and story.get("clips_seen"):   # the story SAW the videos: the director is given exactly the video items it chose (each used once, the clips' own rule); what it left out is left out
            chosen = set(curate.used_clip_ids(story))
            tu = story.get("clips_topped_up") or {}
            logging.warning("STORY_CLIPS seen=%s chosen=%s unused=%s sources_chosen=%s topped_up=%s topped_up_speech=%s", len(story["clips_seen"]), len(chosen), len(story.get("clips_unused") or []),
                            len({a["moment"]["src"] for a in video_assets if a["id"] in chosen and a.get("moment")}), int(tu.get("n") or 0), int(tu.get("speech") or 0))   # R256: how many of the chosen clips the share brought back (ids are in story_ids)
            from common import understand
            video_assets = understand.chosen_view(video_assets, chosen)
        elif sees:
            logging.warning("STORY_CLIPS the story did not see the videos (no usable answer): the engine's own rules place them")
            capacity = clip_capacity.decide(minutes, len(event.get("media") or []), clip_assets)   # R256: the story now SHOWS every clip, so the candidates of the engine's own rules are cut to what fits the length (the old pool was cut before the story; this is the same arithmetic as for a request with no photos)
            if not capacity["fits_all"]:
                logging.warning("CLIP_CAPACITY clips=%s used=%s left_out=%s photos=%s photo_cap=%s total_s=%s clip_budget_s=%s (the story did not see the videos)", len(clip_assets), len(capacity["clip_ids"]), len(capacity["left_out"]),
                                len(event.get("media") or []), capacity["photo_cap"], capacity["total_s"], capacity["clip_budget_s"])
                from common import understand
                video_assets = understand.chosen_view(clip_assets, set(capacity["clip_ids"]), flag=False)
        if not photos and skipped and all(x.get("reason") == "photo not found" for x in skipped):
            logging.error("PHOTOS_LOST video=%s photos=%s (every photo was missing when the plan step read it)", video_id, len(skipped))   # R255: our fault, not the person's (docs/LOST_PHOTOS_AND_LENGTH_FAILURE_2026-11-30.md)
            _settle_prefetch(video_id, prep)
            raise usermedia.PhotosLost(f"all {len(skipped)} photos were missing")
        steps["photos"] = time.monotonic() - began
        if not photos:
            _settle_prefetch(video_id, prep)
            return {**base, "plot": {"legit": False, "reason": "None of your photos could be used" + (f" ({skipped[0]['reason']})" if skipped else "") + ". Try different photos."}}
    music_off = event.get("music") == "off"   # R363: typed Music = Off: no catalogue is shown to the planner (no music call is made) and the plan carries no music
    library_tracks = [] if music_off else library.load_catalog(awsio.get_json)
    music_pick_ = sound_choice.narrow(library_tracks, event)   # R477 (docs/VOICE_MUSIC_PICKER.md): a chosen mood narrows the library the music choice sees; a chosen track plays and no music call is made; nothing chosen: the library as it is
    catalog = music_pick_["catalog"]
    if os.environ.get("CLIPS_ON_DEMAND") == "1":   # whiteboard drawings made on demand so far are part of the library the director may draw from (docs/LIBRARY_ON_DEMAND.md part B)
        from .. import clip_ondemand, object_ondemand, whiteboard_policy
        object_ondemand.load_dynamic()
        new_names = object_ondemand.offer(clip_ondemand.context(video_id))   # may THIS video have missing drawings made? Then the director may name a few (0: the list only, as before)
        whiteboard_policy.allow_new_drawings(new_names)                      # set for every video: a warm function never keeps the last video's answer
    polly = os.environ.get("TTS_PROVIDER", "polly") == "polly"

    def say(plan: Dict[str, Any]) -> None:
        pronounce.settle(plan, lambda system, user: ask_small(system, user, 2000, **ai_knobs.thinking_kw()))   # R297: ONE small call: a foreign name inside a line is written the way the video's language says it (plan.say); no answer, no change

    try:   # what a failed plan cost is kept on the video too (it was spent, and the money wasted by a failure must be visible)
        if event.get("deck") and os.environ.get("DECK_TO_VIDEO") == "1":
            planner = "deck"   # the deck path has its own planner (deck_plan)
            result = _deck_result(event, video_id, user_id, prompt, minutes, spent, ask_small, ask_big, catalog)
        else:
            prep_left = [prep] if prep is not None else []   # R308: the early steps belong to the FIRST plan only (a second plan of the first-video gate is a new plan, asked from the start)
            plan_once = lambda ckpt: direct(prompt, minutes=minutes, ask_small=ask_small, ask_big=ask_big, ask_review=ask_review, video_assets=video_assets or None, resolution=event.get("resolution"), language=narration_language.requested(event.get("language"), prompt),   # auto: detected from the description
                                     options={**{k: event.get(k) for k in ("platform", "aspect", "brief", "style", "presenter", "look", "cast", "extras", "ingredients", "sketch_style", "music", "theme", "locale", "auto_hold", "fv_look") + (("backdrop",) if stage_bg else ())}, **({"own_media_only": True} if event.get("own_media_only") is True else {}), **({"fixed_beats": fixed_beats} if fixed_beats else {}), **({"fixed_speakers": script_rec["speakers"]} if fixed_beats and script_rec and script_rec.get("speakers") else {}), **({"pictures_asked": pic_asked} if pic_asked else {})},   # (slice 7: `fixed_beats`, the creator's text cut into beats: the narration is fixed)   # own media only: docs/OWN_MEDIA_ONLY.md; auto_hold (R278): the experimental looks Auto may not pick for this request (art_direction.candidates)
                                     region=event.get("region"), theme=event.get("theme"), web_provider=provider, ask_tools=ask_tools, photos=photos, story=story,
                                     max_images_per_minute=event.get("max_images_per_minute", float(os.environ.get("MAX_IMAGES_PER_MINUTE", "10"))),
                                     music_tracks=catalog, checkpoint=ckpt, **extra_kw,
                                     **({"prefetch": prep_left.pop()} if prep_left and ckpt is not None and prep_left[0].checkpoint is ckpt else {}),
                                     **({"finish": say} if polly and ai_knobs.on("ai_parallel_finish") else {}))   # R308 (F7): pronounce runs with the music and background choices, on the finished script
            ckpt_left = [prep.checkpoint if prep is not None else v3_checkpoint.Checkpoint(v3_checkpoint.key_of(awsio.prefix(video_id)), load=awsio.get_json, save=awsio.put_json)]   # answers and research of an earlier run of this video (a resume); the early steps read and wrote the same one

            try:   # from now on a failure of this step can be resumed from what the planner was answered (a timeout leaves no exception to say so)
                set_attributes(video_id, {"plan_checkpoint": v3_checkpoint.key_of(awsio.prefix(video_id))})
            except Exception:   # noqa: BLE001 - bookkeeping never stops a video
                logging.exception("PLAN_CHECKPOINT_NOT_RECORDED")

            auto_retry = [1]   # R255: ONE automatic fresh attempt per video of the stage that failed (a planner stage that ended with V3Failure); then the failure is resumable as before

            def run_direct():
                ckpt = ckpt_left.pop() if ckpt_left else None   # only the FIRST plan reads and writes it: the first-video gate's second plan must be a new plan, not the same answers again
                try:
                    return plan_once(ckpt)
                except Exception as e:   # noqa: BLE001
                    if ckpt is None or not auto_retry[0] or type(e).__name__ != "V3Failure" or getattr(e, "v3_ladder", None):   # (slice 6: a script the degrade ladder gave up on had its one extra repair round: no fresh attempt, the video fails and is refunded)   # a refusal is a result, not an error; the cost caps, a rejected schema and a timeout are other errors
                        raise
                    auto_retry[0] = 0
                    logging.warning("V3_AUTO_RETRY stage=%s reason=%s", str(getattr(e, "v3_stage", ""))[:40], str(e)[:300])   # the failed stage's answers were forgotten by the director: this asks it again, everything before it is read back from the checkpoint at no cost
                    for part, usd in ((getattr(e, "v3_spend", None) or {}).get("parts") or {}).items():   # what the failed attempt cost is recorded (the second attempt's cost comes with its own result)
                        spent[part] = spent.get(part, 0.0) + float(usd)
                    try:
                        set_attributes(video_id, {"v3_auto_retry": str(getattr(e, "v3_stage", ""))[:40] or "plan"})
                    except Exception:   # noqa: BLE001
                        logging.exception("V3_AUTO_RETRY_NOT_RECORDED")
                    return plan_once(ckpt)
            result = run_direct()
            if fv_gate and result.get("legit") and result.get("plan"):   # the first-video gate before any speech or render money is spent (engine/first_gate.py): at most one more plan
                prev_gate = first_gate.loads((get_video_item(video_id) or {}).get("first_video_gate")) if attempt > 1 else None
                result, gate_rec, attempt = first_gate.pre_render(result, run_direct, attempt=attempt, target_seconds=minutes * 60, aspect=event.get("aspect") or "16:9",
                                                                  cost_fn=lambda r: sum(spent.values()) + sum(((r.get("spend") or {}).get("parts") or {}).values()), prev=prev_gate)
    except Exception as e:
        if isinstance(e, first_gate.GateFailed):   # refused: the record stays on the row for the admin console; MarkFailed refunds the credit
            try:
                set_attributes(video_id, {"first_video_gate": first_gate.dumps(e.record), "fv_attempts": e.record.get("attempt", attempt)})
            except Exception:   # noqa: BLE001
                logging.exception("FIRST_GATE_RECORD_FAILED")
        if getattr(e, "v3_checkpoint", None) is not None:   # the planner kept what it was answered: the video can be resumed from it ("Try again from where it stopped")
            try:
                set_attributes(video_id, {"plan_checkpoint": v3_checkpoint.key_of(awsio.prefix(video_id)), "plan_failed_stage": str(getattr(e, "v3_stage", ""))[:40]})
            except Exception:   # noqa: BLE001
                logging.exception("PLAN_CHECKPOINT_NOT_RECORDED")
        if getattr(e, "v3_ladder", None):   # slice 6: the degrade ladder ran out (a script beyond 10 % of its length after the extra repair round): the typed reason stays on the row; MarkFailed refunds
            try:
                set_attributes(video_id, {"plan_failed_code": str(e.v3_ladder.get("code") or "")[:40]})
            except Exception:   # noqa: BLE001
                logging.exception("PLAN_FAILED_CODE_NOT_RECORDED")
        for part, usd in ((getattr(e, "v3_spend", None) or {}).get("parts") or {}).items():   # planner v3: what its calls cost before the request failed
            spent[part] = spent.get(part, 0.0) + float(usd)
        for part, usd in spent.items():
            try:
                costs.add_cost(video_id, usd, part=part)
            except Exception:   # noqa: BLE001 - bookkeeping never hides the real failure
                logging.exception("could not record the cost of a failed plan")
        raise
    for part, usd in ((result.get("spend") or {}).get("parts") or {}).items():   # planner v3 returns what its own model calls cost 
        spent[part] = spent.get(part, 0.0) + float(usd)
    for k, n in ((result.get("spend") or {}).get("tokens") or {}).items():
        tokens[k] = tokens.get(k, 0) + int(n)
    r = result.get("research") or {}
    spent["research"] = spent.get("research", 0.0) + float(r.get("searches", 0)) * WEB_SEARCH_COST_USD  # the search provider's own price per search
    for part, usd in spent.items():
        costs.add_cost(video_id, usd, part=part)
    if tokens:
        costs.add_tokens(video_id, tokens)
    if r.get("mode") == "web" or r.get("fallback") or r.get("escalated") or r.get("fetch_errors_n"):
        logging.warning("research: %s", {k: r.get(k) for k in ("mode", "decided", "searches", "reads", "iterations", "seconds", "error", "fallback", "escalated", "fetch_errors_n", "grounding")})
    if result.get("warnings"):
        logging.warning("plan warnings: %s", result["warnings"][:10])  # WARNING level: Lambda drops INFO by default
        logging.warning("PLAN_NOTE_CODES %s", sorted({c["code"] for c in delivery.codes(result["warnings"])}))   # the same notes as typed codes (common/delivery.py): countable, no request text
    if not result["legit"]:
        return {**base, "plot": {"legit": False, "reason": result.get("reason", "")}}
    refused = _guardrail_output(result["plan"], video_id, event, bool(fixed_beats))   # R523: the OUTPUT check point, before any speech, search or render money
    if refused:
        return {**base, "plot": {"legit": False, "reason": refused}}
    plan, region = result["plan"], result["plan"].get("region")
    mismatch = narration_language.guard(plan)   # R394: the guard before any speech: the language the script is written in is the video's language (voices, subtitles and the row follow it)
    if mismatch:
        logging.warning("SCRIPT_LANGUAGE_GUARD video=%s from=%s to=%s", video_id, mismatch["from"], mismatch["to"])
    language = plan["language"]
    planner = plan.get("planner") if plan.get("planner") in ("v3", "deck") else planner
    own_only = event.get("own_media_only") is True and not event.get("deck")
    if own_only:   # no stock picture in this video, ever: the beat stage reads this and searches nothing (docs/OWN_MEDIA_ONLY.md); 
        plan["own_media_only"] = True
    if event.get("cartoon_layout") == "v2":   # R306: the stack knob `cartoon_layout` as the launcher wrote it into this video's request; stored in the plan, so the timeline, every render and every edit of THIS video use it (engine/cartoon_layout.py)
        plan["cartoon_layout"] = "v2"
    if prompt_tap.armed():
        plan["prompt_tap"] = True   # R305: the beat step reads its switch from the plan (its input carries no options)
    if ai_knobs.current():
        plan["ai"] = ai_knobs.current()   # R308: the beat step reads its knobs from the plan (its input carries no options)
    if os.environ.get("TTS_PROVIDER", "polly") != "polly":
        plan.pop("_finished", None)
    plan["planner"] = planner   # stamped in the stored plan: edits copy the plan, so an edited video keeps the planner it was made with
    if treatment:   # the setting is kept with the plan too (what the treatment did is in plan["treatment"], written by the director)
        plan["treatment"] = {**(plan.get("treatment") or {}), "mode": "on"}
    miss_found = drawing_misses.collect(plan)   # R385: the words with no confident drawing, noted BEFORE on-demand drawings change the boards (counts only, free: common/drawing_misses.py)
    if os.environ.get("CLIPS_ON_DEMAND") == "1":   # the boards' missing drawings: made once for OUR library (one call, bounded in time), then drawn in this video; anything else stays a written label
        from .. import clip_ondemand, object_ondemand
        got = object_ondemand.fill(plan, video_id=video_id, ctx=clip_ondemand.context(video_id))
        written = object_ondemand.settle(plan) if new_names else 0            # a new name that was not made is written, never left as an unsure stand-in
        if got.get("asked") or written:
            logging.warning("whiteboard objects on demand: %s", {**{k: got[k] for k in ("asked", "made", "reason")}, "written": written})

    known = {t["id"] for t in catalog}
    chosen = plan_mod.sanitize_music(plan.get("music"), len(plan["beats"]), known)   # only recordings that really exist; no catalogue, no music
    plan.pop("music", None)
    if chosen:
        plan["music"] = chosen
    sound_choice.settle_music(plan, event, music_pick_, library_tracks)   # R477: the track the creator chose is the plan's music (a form choice: the planner and the request's words do not change it), and the plan remembers what was asked
    if music_off:   # stored with the plan: the timeline, every render and every later edit of THIS video keep it off (engine/timeline.py)
        plan.pop("music", None)
        plan["music_mode"] = "off"
    if event.get("motion_style") == "dynamic" and not event.get("reduced_motion"):   # R341: the dynamic motion style is stored with the plan (timeline, every render and later edit keep it); its music is a fast track with a beat grid when the catalogue has one (engine/music_pick.py)
        plan["motion_style"] = "dynamic"
        if not music_off and catalog and not music_pick_["track"]:   # (R477: a track the creator chose stays, fast or not)
            try:
                from engine import music_pick
                music_pick.apply_to_plan(plan, "dynamic", video_id, catalog, mood=plan.get("mood"), duration_s=float(minutes) * 60.0)
            except Exception:   # noqa: BLE001 - the music choice never fails a plan: the planner's own choice stays
                logging.exception("DYNAMIC_MUSIC_PICK_FAILED")
    vs = visual_style.for_request(event, minutes, plan.get("skills")) if plan.get("kind") != "recording" else ""   # R426: the visual style (the person's choice, or what auto means here); "" = knob off or a look that draws its own sheet: nothing is stored and the video is what it was
    if vs:
        plan["visual_style"] = vs
        if event.get("reduced_motion") is True:
            plan["reduced_motion"] = True   # reduced motion keeps the style and removes its motion (engine/overlays.py `calm`)
    plan["target_seconds"] = round(minutes * 60)   # the length asked and billed: the timeline never comes out shorter
    if script_rec is not None:   # slice 7: the creator's text: the length follows the measured narration (the timeline neither stretches it to nor cuts it at `target_seconds`); the director's check is the record
        plan["script_mode"] = {**{k: script_rec[k] for k in ("mode", "from", "source", "words", "seconds", "beats") if k in script_rec}, **(plan.get("script_mode") or {"verified": False, "reason": script_rec.get("reason")})}
    plan["frame"] = format_options.frame_dict(event.get("aspect"), event.get("resolution"), event.get("platform"))   # the picture size: the timeline, the renderer and every edit read it back
    stage_backdrop.stamp(plan, stage_bg, aspect=event.get("aspect"), prefix=awsio.prefix(video_id), put=lambda k, b: awsio.put_bytes(k, b, "image/jpeg"))   # R485: the plan's record of the chosen background (nothing without one)
    plan["captions"] = bool(event.get("captions", True))   # the creator's choice: subtitles on (default) or off
    if sound["voiceless"]:   # slice 8: NO narration: nothing is spoken, the captions carry the words (owner rule: forced on, and said when the creator also asked for none)
        plan["narration"] = "none"
        if not plan["captions"]:
            plan["captions"], plan["captions_forced"] = True, True
    if sound["pace"]:   # slice 8: the speech of every beat is time-stretched by this tempo (engine/handlers/beat_handler.apply_pace); the plan keeps it for every later edit
        plan["pace_choice"] = {"pace": sound["pace"], "tempo": sound_choice.TEMPO[sound["pace"]]}
    for field, clean in (("transitions", format_options.clean_transitions), ("thumbnail", format_options.clean_thumbnail)):   # R460: stored with the plan only when chosen (absent = the crossfade and the automatic poster)
        try:
            if clean(event.get(field)) is not None:
                plan[field] = clean(event.get(field))
        except ValueError:
            logging.warning("CREATE_OPTION_IGNORED field=%s", field)
    wm = _watermark(event, video_id, user_id)   # the watermark the launcher settled (docs/WATERMARK.md); a custom logo is copied into this video's own folder
    if wm:
        plan["watermark"] = wm
    br = _brand(event, video_id, user_id, wm)   # docs/BRAND_KIT.md: the brand the launcher settled for this video (colour, face, closing card); absent = no brand, nothing is written
    if br:
        plan["brand"] = br
    plan["tts"] = {"provider": os.environ.get("TTS_PROVIDER", "polly"), "voice": os.environ.get("TTS_VOICE", ""), "style": os.environ.get("TTS_STYLE", "Say in a clear, warm, engaging explainer voice")}
    forced = os.environ.get("TTS_VOICE", "")
    if forced:  # an operator-forced voice overrides the director's casting: one voice, no dialogue
        plan["voices"] = {"narrator": voices.canonical(forced, language) or voices.default_voice(language, region)}
        for b in plan["beats"]:
            b.pop("speaker", None)
    if not forced:   # R476 (docs/VOICE_MUSIC_PICKER.md): the voice the creator chose in the form is the narrator's (a voice of another language: the closest of the video's language, by `voices.safe_voice`); the guard below still runs
        try:
            sound_choice.settle_voice(plan, event, language, safe_voice=lambda v, lang, taken: voices.safe_voice(v, lang, region, taken), language_of=voices.language_of,
                                      speaker_language=(lambda sp: voices.beat_language(plan, {"speaker": sp})) if plan.get("polyglot") else None)
        except Exception:   # noqa: BLE001 - a voice choice never fails a plan: the director's casting stays
            logging.exception("VOICE_CHOICE_FAILED")
        if isinstance(event.get("voice_wish"), dict) and not sound_choice.chosen(event).get("voice") and not sound["voiceless"]:   # slice 8: a voice asked in WORDS (gender, accent of the catalogue); a form choice beat it
            try:
                sound_choice.settle_voice_wish(plan, event["voice_wish"], language, resolve=lambda want, taken: voices.resolve(want, language, region, taken), language_of=voices.language_of)
            except Exception:   # noqa: BLE001
                logging.exception("VOICE_WISH_FAILED")
    if plan["tts"]["provider"] == "polly":  # recorded in the plan so edits months later still use the same voice
        before_script = spent.get("script", 0.0)
        if plan.pop("_finished", None) is not True and not sound["voiceless"]:   # (R308: with `ai_parallel_finish` the planner already ran it, beside the music choice, and its cost is in the planner's part above; slice 8: no narration, nothing to pronounce)
            say(plan)
        if spent.get("script", 0.0) > before_script:
            costs.add_cost(video_id, spent["script"] - before_script, part="script")
        voices.settle(plan)   # R297: the guard before any speech is made: every line of every speaker has a voice of the video's ONE language and variant (repaired and counted otherwise)
        # `rate` 24000: the engine's own sample rate (as MP3); raw PCM stops at 16 kHz and loses everything above 8 kHz (engine/tts.PollyTTS)
        plan["tts"].update({"engine": os.environ.get("POLLY_ENGINE", "generative"), "region": os.environ.get("POLLY_REGION", "us-east-1"),
                            "rate": int(os.environ.get("POLLY_SAMPLE_RATE", "24000"))})
        engines = voices.engines_for(plan, plan["tts"]["engine"])   # 4 Dec 2026: a voice that speaks with another engine (long-form while `voice_longform_on` is on; Japanese neural); {} = nothing written, as before
        if engines:
            plan["tts"]["engines"] = engines
            plan["speech_engine"] = "long-form" if "long-form" in engines.values() else next(iter(engines.values()))
    media_plan.annotate_moments(plan, clip_assets)   # R251: the plan remembers where each moment comes from (the CUT step needs nothing else)
    cut_ids = media_plan.moments_to_cut(plan)   # the moments the plan SHOWS: the only ones ever cut from an original
    if story:
        plan["story_ids"] = curate.story_ids(story)   # the story the planner was given, as ids only (a check judges it from here)
        if story.get("moments_bound"):
            plan["story_ids"]["moments_bound"] = story["moments_bound"]   # R256: how many moments the story had to lose for the length (counts only)
    if cbrief:
        plan["creative_brief"] = cbrief   # kept with the plan: what the creator asked, field by field, with its source and evidence (a later version or edit knows what was theirs)
    record = _delivery_record(event, plan, result, r, cbrief, own_prompt, video_id)   # slice 1: what was asked, what was delivered and why, from what this step already did (None: the knob is off, or nothing to say)
    if record:
        plan["delivery"] = record   # kept with the plan (edits copy the plan) and, compact, on the video row for the API
    key = awsio.prefix(video_id) + "plan_r1.json"
    awsio.put_json(key, plan)
    drawing_misses.record(plan, video_id, user_id, found=miss_found)   # R385: ONE small write per video, best effort (never raises); test accounts and personal wording are left out
    steps["plan"] = time.monotonic() - began
    if prep is not None:
        steps["early"] = prep.seconds
    v3_attrs = _v3_attributes(r, steps)
    if ai_knobs.on("degrade_ladder_on"):   # slice 6 (R358): what the ladder's own repair rounds cost on this video, as its own line (inside cost_usd; scripts/margin_report.py `c_ladder`)
        from .. import degrade
        from decimal import Decimal
        c_ladder = degrade.ladder_cost(((r.get("v3") or {}).get("stages")) or {})
        if c_ladder > 0:
            v3_attrs = {**v3_attrs, "c_ladder": Decimal(str(c_ladder))}
    if ai_knobs.on("grounding_all_beats_on"):   # slice 9 (R358): what the fact check on every scene cost on this video, as its own line (inside cost_usd; scripts/margin_report.py `c_ground`)
        from .. import quality as _quality
        from decimal import Decimal
        c_ground = _quality.ground_cost(((r.get("v3") or {}).get("stages")) or {})
        if c_ground > 0:
            v3_attrs = {**v3_attrs, "c_ground": Decimal(str(c_ground))}
    update_status(video_id, "ASSETS_CREATION", extra_attributes={"title": plan["title"], "n_beats": len(plan["beats"]), **making_progress.plan_attributes(plan), **_look_attribute(plan), "planner": planner, **({"treatment": "on"} if treatment else {}), **({"own_media_only": True} if own_only else {}), **({"script_mode": "creator_text"} if fixed_beats else {}), **({"narration": "none"} if sound["voiceless"] else {}), **({"pace": sound["pace"]} if sound["pace"] else {}), **({"speech_engine": plan["speech_engine"]} if plan.get("speech_engine") else {}), **v3_attrs,
                                                                        **({"first_video_gate": first_gate.dumps(gate_rec), "fv_attempts": attempt} if fv_gate and gate_rec else {})})   # + the planned scenes for the Making screen
    used_rec = {k: v for k, v in clip_capacity.accounting(plan, [p["id"] for p in photos], [a["id"] for a in clip_assets], clip_assets).items() if k in ("photos_used", "clips_used", "total", "moments_used", "sources_total")} if (photos or clip_assets) else None   # R243: what the video used of what it could use (shown once, after the video: common/making.used_view)
    set_attributes(video_id, {"plan_key": key, "rev": 1, **({"photos_skipped": len(skipped)} if skipped else {}), **({"media_used": used_rec} if used_rec and used_rec["total"] else {}), **({"cut_phase": {"n": 0, "of": len(cut_ids)}} if cut_ids else {}), **({"delivery": delivery.dumps(record)} if record else {})},
                   remove=[k for k in ("v3_stages", "v3_calls", "v3_fallback_reason", "v3_fallback_cost", "v3_research_reused_usd", "plan_checkpoint", "plan_failed_stage") if k not in v3_attrs] + ([] if used_rec and used_rec["total"] else ["media_used"]) + ([] if record else ["delivery"]) + (["plan_failed_code"] if ai_knobs.on("degrade_ladder_on") else []))   # a re-plan (Try again) leaves no stale v3 record
    return {**base, "plot": {"legit": True}, "plan_key": key, "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": [b["id"] for b in plan["beats"]], **({"cut_moments": cut_ids} if cut_ids else {})}
