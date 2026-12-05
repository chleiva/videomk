"""POST /users/{user_id}/videos/brief: the request check, called by the app when the person taps Create, before `generate` (docs/CREATE_API.md).

Safety, 'can we make this' and 'is it clear enough' in one small-model call. Nothing is charged here, nothing is stored except a stop (common/safety.py).
Stateless: the answers carry all state, so calling again with the same input gives the same kind of result. The app treats any failure of this endpoint as 'ok'.
"""
import json
import logging
import os
import re
from typing import Any, Dict, Optional

from common import ai_consent, ask_effect, edit_fields, templates, first_video, i18n, intake, lang_names, look_choice, looks, safety, usage
from common.http import json_response
from common.identity import extract_cognito_sub

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_LIB_ID_RE = re.compile(r"^[0-9a-f]{16}$")   # common/library.ID_RE, kept here so counting what the app sent needs no table
DAILY_CALLS = int(os.environ.get("BRIEF_DAILY_LIMIT", "400"))   # generous: a person editing a prompt ten times a day is far below this


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    body = event.get("body")
    if isinstance(body, str):
        try:
            body = json.loads(body or "{}")
        except json.JSONDecodeError as e:
            raise intake.Invalid("Body must be valid JSON") from e
    if not isinstance(body, dict):
        raise intake.Invalid("Body must be a JSON object")
    return body


def _look(prompt: str, options: Dict[str, Any], media_count: int, lang: str, chk: Optional[intake.Check] = None) -> Dict[str, Any]:
    """The look part of an answer that lets the video go on (docs/CREATE_API.md "Looks"): `look` = what the person asked for and what the video gets, and `note` = one
    short friendly sentence when a wish was adapted ("Made as a narrated explainer with animated backgrounds; talking characters are coming soon."). Never a blocker."""
    r = looks.resolve(prompt, options.get("style"), lang, model=chk.look if chk else None, media_count=media_count, presenter=options.get("presenter"))
    out: Dict[str, Any] = {}
    if r["asked"] or r["note"]:
        out = {"look": {"style": r["style"], "asked": r["asked"], "adapted": r["adapted"], "presenter": r["presenter"]}}
        if r["note"]:
            out["note"] = r["note"]
    try:   # a CHOSEN look (`look`, `cast`, `extras` in `options`): what the video gets and, when it had to be adapted, why (docs/CREATE_API.md "Video look")
        out = look_choice.merge(out, look_choice.answer(options, lang, media_count=media_count))
    except Exception:   # noqa: BLE001 - never a blocker
        logger.exception("brief look choice failed")
    return out


UNREAD = {"lines": [], "summary": ""}   # a video that is attached but was not read yet (still uploading or being analysed, or a My media video under lazy analysis): it counts, it has no description


def _clips(user_id: str, body: Dict[str, Any]) -> list:
    """The attached video clips (`video_assets`: clip ids, as in generate; the videos of `library_media`; `videos_pending`: how many more are still uploading) with what each shows, so
    the check can see the person's own pictures. R314: a video counts from the moment it is attached, described or not: the gate must never be told "0 clips" about a video the person
    did attach (the record of a clip that is not ready yet; when the tables cannot be read, the well-formed ids the app sent). No model is called here. Never fails the request."""
    from common import vidup
    ids = body.get("video_assets")
    ids = [i for i in (ids if isinstance(ids, list) else []) if isinstance(i, str) and vidup.ID_RE.match(i)][:vidup.MAX_IDS_PER_VIDEO]
    lib_raw = body.get("library_media") if isinstance(body.get("library_media"), list) else []
    picks = {e["id"]: e for e in lib_raw if isinstance(e, dict) and isinstance(e.get("id"), str)}   # {id, start, sound}: the choices made in Create for a video of the library
    lib_ids = [e["id"] if isinstance(e, dict) else e for e in lib_raw if isinstance(e, (str, dict))]
    pending = [dict(UNREAD) for _ in range(min(intake.clean_media_count(body.get("videos_pending")), vidup.MAX_IDS_PER_VIDEO))]   # phone videos still on their way (no id yet): optional, sent by newer apps
    if not ids and not lib_ids:
        return pending
    try:
        out = []
        for cid in ids:
            rec = vidup.get_record(user_id, cid)
            if vidup.usable(rec):
                out.append({"lines": rec.get("lines") or [], "summary": rec.get("summary") or ""})
            elif rec and rec.get("status") in (vidup.PENDING, vidup.ANALYSING):   # this person's clip, not read yet
                out.append(dict(UNREAD))
        if lib_ids and os.environ.get("MEDIA_TABLE"):   # videos picked from My media: what each shows is stored on the library item (no model, no clip record read)
            from common import library
            ok = [i for i in lib_ids if isinstance(i, str) and library.ID_RE.match(i)][:vidup.MAX_IDS_PER_VIDEO]
            for it in library.batch_get(user_id, ok).values():
                if library.is_video(it) and len(out) < vidup.MAX_IDS_PER_VIDEO:
                    lines, summary = list(it.get("lines") or []), it.get("desc") or ""
                    if it.get("raw"):   # a video stored as it is: what the prepared clip shows for the chosen start and sound (nothing yet when it has not been prepared: no model is called here)
                        pk = picks.get(it["sk"][2:]) or {}
                        try:
                            tag = vidup.lib_tag(str(it.get("hash") or ""), float(pk.get("start") or 0), bool(pk.get("sound")) and bool(it.get("aud")))
                            rec = vidup.get_record(user_id, vidup.find_by_hash(user_id, tag) or "")
                        except (TypeError, ValueError):
                            rec = None
                        lines, summary = (list(rec.get("lines") or []), rec.get("summary") or "") if vidup.usable(rec) else ([], "")
                    out.append({"lines": lines, "summary": summary})
        return (out + pending)[:vidup.MAX_IDS_PER_VIDEO]
    except Exception:   # noqa: BLE001
        logger.exception("brief clips unavailable")
        sent = len(ids) + sum(1 for i, e in picks.items() if library_id(i) and ("start" in e or "sound" in e))   # what the app said is attached: clip ids and My media VIDEOS (a photo is a plain id)
        return ([dict(UNREAD) for _ in range(sent)] + pending)[:vidup.MAX_IDS_PER_VIDEO]


def _remember_answers(user_id: str, prompt: str, answers: list, base: Optional[Dict[str, Any]] = None) -> None:
    """R338: the answers to the recording questions become typed fields of the kept edit reading (`orientation`, `layout`, `captions`, `trim` ...), so Create and the quote use them. Never fails the request."""
    if not any(a.get("id") in ask_effect.IDS for a in answers):
        return
    try:
        from common import edit_memo
        if base is None:
            base = edit_memo.get(user_id, prompt)[1]
        edit_memo.put(user_id, prompt, ask_effect.patch_edit(base, answers), overwrite=True)
    except Exception:   # noqa: BLE001
        logger.exception("brief answers not kept")


def library_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_LIB_ID_RE.match(value))


def _template_extra(tpl: Optional[Dict[str, Any]], edit: Optional[Dict[str, Any]], loc: str) -> Optional[Dict[str, Any]]:
    """R393: the `template` block of the review answer: what was expanded and the plain notes (`template_hard_kept` when the words tried to change a setting the person set). Slice 2 adds `template_adapted`."""
    if not tpl:
        return None
    return {"template": {"id": tpl["id"], "version": tpl["version"], "touched": tpl["touched"], "experimental": tpl["experimental"], "notes": templates.notes(tpl, edit, loc), "adaptation": "planned"}}


_FORM_KEYS = ("music", "music_mood", "music_track", "voice", "captions", "style", "look", "cast", "extras", "ingredients", "sketch_style", "platform", "aspect", "language", "theme", "background", "documents", "script_mode")


def _understood(prompt: str, raw_opts: Dict[str, Any], raw_credits: Dict[str, Any], lang: str, app_lang: Optional[str], cfg: Any) -> Optional[list]:
    """Slice 5 of docs/AI_FLOW_REDESIGN.md (docs/UNDERSTOOD_LINES.md): the quiet "we understood" lines of an answer that lets the video go on. The brief is resolved from the
    SAME words, reading and form values Create will use; at most four typed lines. None with the knob `creative_brief_on` off, when nothing was understood in a non-default
    way, or when anything fails (a line is never worth a failed review)."""
    try:
        from common import creative_brief, sound_choice, understood
        if not creative_brief.enabled():
            return None
        form = {k: v for k, v in {**raw_credits, **raw_opts}.items() if k in _FORM_KEYS}
        from common import script_mode
        got = understood.lines(prompt, form, lang, app_locale=app_lang, voice_picker=sound_choice.enabled(cfg), script=script_mode.enabled(cfg),
                               **({"enumeration": True} if (cfg or {}).get("enumeration_check_on") is True else {}))   # A14: "6 companies: Amazon, Apple ..." (knob off: the call of before)   # slice 7: the script line comes from the price's own decision (`_done`)
        if got:
            logger.info("BRIEF_UNDERSTOOD n=%s codes=%s", len(got), ",".join(e["code"] for e in got))   # codes only, never the words
        return got or None
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_UNDERSTOOD_FAILED")
        return None


def _ok(brief: Dict[str, Any], look: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return json_response(200, {"status": "ok", "brief": brief, **(look or {})})


# ---- R340 hook: the credits come from this review. The app sends `credits_for` (the flat body it would send to the quote: target_minutes, resolution, media, library_media, video_assets, declared)
# and gets the FINAL credits with a price token Create accepts. Released apps do not send it and get exactly the answers they always got.
def _credits_event(event: Dict[str, Any], body: Dict[str, Any], prompt: str) -> Dict[str, Any]:
    spec = {k: v for k, v in (body.get("credits_for") or {}).items() if k != "prompt"}
    return {**event, "body": json.dumps({**spec, "prompt": prompt})}


def review_credits(event: Dict[str, Any], body: Dict[str, Any], prompt: str) -> Optional[Dict[str, Any]]:
    """The `credits` block of a reviewed request, or None (no `credits_for`, or the price cannot be worked out here: the app then goes on without a token, as Create always allowed).
    {credits, base_credits, extra_scenes: {credits, base_credits}|None, lines, breakdown, minutes, balance, enough, unlimited, price_token, price_token_expires_at, issues, allowed, edit_route?, auto?}"""
    if not isinstance(body.get("credits_for"), dict):
        return None
    try:
        import quote_api
        r = quote_api.handler(_credits_event(event, body, prompt), None, digest_estimate=False)   # R346: no digest call (the credits do not depend on the time estimate; this role may not invoke the digest service)
        if int(r.get("statusCode", 0)) != 200:
            return None
        q = json.loads(r["body"])
    except Exception:   # noqa: BLE001 - never a blocker: the review itself already passed
        logger.exception("BRIEF_CREDITS_FAILED")
        return None
    extra = q.get("edit_extra_scenes") or None
    out = {"credits": int(q["credits"]), "base_credits": int(extra["base_credits"]) if extra else int(q["credits"]), "extra_scenes": extra, "lines": q.get("credits_lines"), "breakdown": q.get("breakdown"),
           "minutes": q.get("minutes"), "balance": q.get("balance"), "enough": q.get("enough"), "unlimited": bool(q.get("unlimited")), "price_token": q.get("price_token"),
           "price_token_expires_at": q.get("price_token_expires_at"), "issues": q.get("issues") or [], "allowed": q.get("allowed", True)}
    for k in ("edit_route", "edit_note", "auto", "price_look", "script_mode"):
        if q.get(k) is not None:
            out[k] = q[k]
    return out


def _recording_led(user_id: str, prompt: str, edit: Optional[Dict[str, Any]] = None, choice: Optional[Dict[str, str]] = None, has_recording: bool = False) -> bool:
    """R346: does the reading of this request keep the person's recording as the video? (`edit` given, else the one kept for these words.) A recording-led video has no look: the look notes of the story
    route ("made as a narrated explainer ...") are never said for it."""
    try:
        from common import edit_intent, edit_memo
        if edit is None:
            edit = edit_memo.get(user_id, prompt)[1]
        if choice:   # R364: the person's explicit split layout keeps the recording as the video
            from common import edit_fields
            edit = edit_fields.overlay(edit, choice, has_recording)[0]
        return edit_intent.wants_recording(edit_intent.clean(edit))
    except Exception:   # noqa: BLE001
        return False


def _done(event: Dict[str, Any], body: Dict[str, Any], prompt: str, loc: str, brief: Dict[str, Any], look: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, Any]] = None,
          understood: Optional[list] = None, line_lang: Optional[str] = None):
    """The answer that lets the video go on. With the credits of the review when the app asked; `needs_credits` (nothing started, nothing charged) when the balance cannot pay them.
    `understood` (slice 5): the quiet "we understood" lines, only on the answer that goes on (`status: "ok"`). Slice 7: the script-mode line (as written, too long, or the one
    question) comes from the decision the credits were priced with, so the line and the number cannot disagree."""
    c = review_credits(event, body, prompt)
    if c is not None and c.get("script_mode") and (c.get("edit_route") or {}).get("route") != "recording":
        try:
            from common import understood as und
            sm = c["script_mode"]
            understood = und.with_script(understood, sm, line_lang or loc, sm.get("evidence")) or None
            logger.info("BRIEF_SCRIPT_MODE mode=%s source=%s too_long=%s", sm.get("mode"), sm.get("source"), sm.get("too_long"))
        except Exception:   # noqa: BLE001 - a line is never worth a failed review
            logger.exception("BRIEF_SCRIPT_LINE_FAILED")
    if c is not None and (c.get("edit_route") or {}).get("route") == "recording":
        look = None   # R346: a recording-led route has no look and no look note
        understood = None   # ... and no brief (docs/AI_FLOW_REDESIGN.md A7): its own typed edit intent and note say what was read
    if understood and not (c is not None and c["enough"] is False and not c["unlimited"]):
        extra = {**(extra or {}), "understood": understood}
    if c is None:
        return _ok(brief, {**(look or {}), **(extra or {})})
    if c["enough"] is False and not c["unlimited"]:
        balance = int(c["balance"] or 0)
        return json_response(200, {"status": "needs_credits", "message": i18n.t("create.credits_needed", loc, needed=c["credits"], balance=balance), "needed": c["credits"], "balance": balance,
                                   "credits": c, "brief": brief, **(look or {}), **(extra or {})})
    return json_response(200, {"status": "ok", "brief": brief, "credits": c, **(look or {}), **(extra or {})})


def _start_reading(user_id: str, prompt: str, cfg: Any) -> Any:
    try:
        from common import brief_reading
        return brief_reading.start(user_id, prompt, cfg)
    except Exception:   # noqa: BLE001 - never a blocker
        logger.exception("BRIEF_READING_START_FAILED")
        return None


def _settle_reading(pending: Any, prompt: str) -> None:
    if pending is None:
        return
    try:
        from common import brief_reading
        brief_reading.settle(pending, prompt)
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READING_SETTLE_FAILED")


class _ReaderRun:
    """R559: the brief reader's call, asked on a thread of its own BESIDE the request check (the creator waits no longer; the Lambda's 20 s still fit two checks of 7 s)."""

    def __init__(self, user_id: str, prompt: str, cfg: Any) -> None:
        import threading
        self.out: Any = None
        self._t = threading.Thread(target=self._run, args=(user_id, prompt, cfg), daemon=True)
        self._t.start()

    def _run(self, user_id: str, prompt: str, cfg: Any) -> None:
        try:
            from common import brief_reader
            self.out = brief_reader.get_or_read(user_id, prompt, cfg)
        except Exception:   # noqa: BLE001 - a reading can never stop a review
            logger.exception("BRIEF_READER_THREAD_FAILED")

    def result(self, timeout: float = 6.0) -> Any:
        self._t.join(timeout)
        return self.out


def _reader_questions(run: Any, prompt: str, lang: str, options: Dict[str, Any], model_questions: list) -> list:
    """R559 (owner rule: up to 3 clarifying questions whenever something needed is unclear, whatever the length of the request): the request check's own question plus the brief reader's (the
    split of instructions and narration is ambiguous, the text and the asked length contradict each other, the audience or tone is open and decisive), at most `intake.MAX_QUESTIONS_TOTAL`."""
    try:
        if run is None or options.get("script_mode") in ("as_written", "about"):
            return list(model_questions)
        from common import brief_reader
        qs = brief_reader.questions(prompt, run.result(), lang, language=options.get("language"))
        ids = {q["id"] for q in qs}
        return (qs + [q for q in model_questions if q.get("id") not in ids])[:intake.MAX_QUESTIONS_TOTAL]
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READER_QUESTIONS_FAILED")
        return list(model_questions)


def _keep_reader_answers(user_id: str, prompt: str, answers: list) -> None:
    try:
        from common import brief_reader
        brief_reader.apply_answers(user_id, prompt, answers)
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READER_ANSWERS_FAILED")


def _recall_reading(user_id: str, prompt: str, cfg: Any) -> None:
    """Round two with option taps only: no model call; the reading kept by round one (if any) answers for the look note."""
    try:
        from common import brief_reading, creative_brief
        if creative_brief.model_enabled():
            brief_reading.bind(prompt, brief_reading.get(user_id, prompt))
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READING_RECALL_FAILED")


def handler(event: Dict[str, Any], context: Any, *, ask: Optional[intake.Ask] = None):
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    user_id = extract_cognito_sub(event)
    loc = i18n.pick_locale(event)
    if not user_id:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user or path_user != user_id:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    held = ai_consent.refusal(user_id, loc)   # R351: the request text goes to an AI model here: the AI data consent is enforced on this path too (knob `ai_consent_required`, off by default; the apps ask before Create)
    if held:
        return held
    try:   # slice 2 of docs/AI_FLOW_REDESIGN.md (knob `creative_brief_on`): the look note before Create comes from the same reading of the words as the video (a note can no longer contradict it)
        from common import brief_reading, creative_brief, plans
        brief_cfg = plans.config()
        creative_brief.use(brief_cfg.get(creative_brief.KNOB) is True, model=brief_cfg.get(creative_brief.MODEL_KNOB) is True)   # slice 3 (knob `creative_brief_model_on`): the request reading call fills the brief
        from common import sound_choice as _sc   # slice 8 (docs/NARRATION_PACE.md): the knobs narration_off_on and pace_on for this request's brief
        _sc.use(brief_cfg)
        from common import lang_names as _ln
        _ln.use(brief_cfg)   # 4 Dec 2026: narration_cjk_on and voice_longform_on for this request
    except Exception:   # noqa: BLE001 - the knob can never stop a review
        logger.exception("CREATIVE_BRIEF_KNOB_FAILED")
        brief_cfg = None
    try:
        body = _body(event)
        prompt = intake.clean_prompt(body.get("prompt"))
        raw_opts = body.get("options") if isinstance(body.get("options"), dict) else {}
        raw_credits = body.get("credits_for") if isinstance(body.get("credits_for"), dict) else {}
        tpl = None
        if body.get("template") is not None or raw_credits.get("template") is not None:   # R393: the SAME expansion as the quote and Create; the price review (`credits_for`) gets the same template so the three agree
            tpl_raw = body.get("template") if body.get("template") is not None else raw_credits.get("template")
            merged, tpl = templates.expand({**raw_credits, **raw_opts, "template": tpl_raw})
            raw_opts = {k: v for k, v in merged.items()}
            ids = {**raw_opts, **raw_credits}   # R402: the slot check ALWAYS runs when a template is present (deck templates have no `credits_for`); same typed template_slot_* errors as the quote and Create, before any model call
            if not (not any(ids.get(k) for k in templates.MEDIA_KEYS + ("deck",)) and intake.clean_media_count(body.get("media_count"))):   # media named only by a count (no ids): kinds unknown, nothing to judge here
                templates.check_slots(tpl["id"], templates.counts_of(ids, raw_credits.get("declared") if isinstance(raw_credits.get("declared"), dict) else None))
            if raw_credits:
                body = {**body, "credits_for": {**raw_credits, "template": tpl_raw}}
        options = intake.clean_options(raw_opts)
        answers = intake.clean_answers(body.get("answers"))
        media_count = intake.clean_media_count(body.get("media_count"))
        choice = edit_fields.parse({**raw_opts, **({} if tpl else raw_credits)})   # R364: validated like Create (unknown value: 400)
    except templates.TemplateError as e:
        return json_response(400, e.body(loc))
    except edit_fields.Invalid as e:
        return json_response(400, {"message": str(e)})
    except intake.Invalid as e:
        return json_response(400, {"message": i18n.error_text(e, loc)})

    lang = i18n.explicit_locale(event) or safety.guess_language(prompt, options.get("language") if options.get("language") in ("en", "es") else None)
    note_lang = i18n.explicit_locale(event) or looks.guess_lang(prompt, options.get("language"))   # the app's language, else the language the request is written in
    stopped = intake.paused(user_id, lang)
    if stopped:
        return json_response(429, stopped, {"Retry-After": str(stopped["retry_after"])})

    clips = _clips(user_id, body)
    media_count += len(clips)   # the person's own video clips are media too
    brief = intake.apply_answers(answers)
    try:
        usage.consume(f"brief:{user_id}", limit=DAILY_CALLS)
    except usage.QuotaExceeded:
        # over the generous cap: no model call, only the free deterministic screen; generate checks the request again anyway
        fb = intake.fallback_check(prompt + " " + intake.free_text(answers))   # the screen (R509: and, with safety_judge_on, the judge on a hit)
        if fb.block:
            return json_response(200, intake.stop(user_id, fb, prompt, lang))
        return _done(event, body, prompt, loc, brief, _look(prompt, options, media_count, note_lang), _template_extra(tpl, None, note_lang), line_lang=note_lang)
    except Exception:
        logger.exception("brief rate limiter unavailable")

    # Round two with only option taps (no free text) changes nothing about the request that was already checked in round one: skip the model, build the brief.
    # (generate checks the request itself again, so skipping the first call cannot bypass anything.)
    if answers and not intake.free_text(answers):
        _keep_reader_answers(user_id, prompt, answers)   # R559: the answer to the script / length question travels with the reader's reading (the quote and Create decide the same way)
        _remember_answers(user_id, prompt, answers)
        _recall_reading(user_id, prompt, brief_cfg)
        led = _recording_led(user_id, prompt, None, choice, bool(clips))
        return _done(event, body, prompt, loc, brief, None if led else _look(prompt, options, media_count, note_lang), _template_extra(tpl, None, note_lang),
                     None if led else _understood(prompt, raw_opts, raw_credits, note_lang, i18n.explicit_locale(event), brief_cfg), line_lang=note_lang)

    app_lang = i18n.explicit_locale(event)
    if answers:
        _keep_reader_answers(user_id, prompt, answers)
    reader = _ReaderRun(user_id, prompt, brief_cfg) if (not answers and not clips and not media_count and (brief_cfg or {}).get("brief_reader_on") is True) else None   # R559: beside the check
    reading = _start_reading(user_id, prompt, brief_cfg)   # slice 3 of docs/AI_FLOW_REDESIGN.md: the request reading call, BESIDE the safety check (its own thread, its own small prompt; None while the knob is off)
    chk = intake.check(prompt, options=options, media_count=media_count, answers=answers, ask=ask, clips=clips, language=lang_names.name_of(app_lang) if app_lang else None, locale=note_lang,
                       decided=templates.decided_block(tpl) if tpl else None)   # R393: the decided-settings block goes in the USER part of the input (the system prompt is at its size guard)
    logger.info("BRIEF_CHECK ms=%s source=%s block=%s unsupported=%s questions=%s media=%s clips=%s unread=%s kind=%s", chk.ms, chk.source, bool(chk.block), bool(chk.unsupported), len(chk.questions),
                media_count, len(clips), sum(1 for c in clips if not c.get("lines") and not c.get("summary")), (chk.unsupported or {}).get("kind"))   # counts and flags only, never the words (R314: what the gate was told is attached)
    if chk.block:
        return json_response(200, intake.stop(user_id, chk, prompt, lang))
    _settle_reading(reading, prompt)   # the look note below and Create read the request through it (kept 30 minutes); a failed reading is the keyword rules, never a stop
    if answers and chk.source == "model" and any(a.get("id") in ask_effect.IDS for a in answers):   # R338: round two with free text: the model's reading of the words plus the typed effect of the taps
        _remember_answers(user_id, prompt, answers, base=chk.edit)
    elif chk.source == "model":   # R314: what the check read about the person's recording (typed; "nothing" too) is kept for these words for half an hour, so the quote and Create agree on the route (common/edit_memo.py)
        from common import edit_memo
        edit_memo.put(user_id, prompt, chk.edit, overwrite=True)   # R346: THIS review's reading replaces an older one for the same words (a first reading that was wrong must not survive; the credits of this review are priced from it right below)
    if chk.unsupported:
        # `reason` (R314, optional, only "needs_media" today): the request is about the person's own recording or photos and nothing is attached. Released apps ignore it and show `message`.
        reason = {"reason": "needs_media"} if chk.unsupported["kind"] == "needs_media" else {}
        return json_response(200, {"status": "not_supported", "message": chk.unsupported["message"], "suggestion": chk.unsupported["suggestion"], **reason})
    rec_led = _recording_led(user_id, prompt, chk.edit, choice, bool(clips)) or (bool(answers) and _recording_led(user_id, prompt, None, choice, bool(clips)))
    look = {} if rec_led else _look(prompt, options, media_count, note_lang, chk)   # R346: a recording-led request has no look and no look note
    if look.get("note"):
        logger.info("BRIEF_LOOK asked=%s adapted=%s style=%s", look["look"]["asked"], look["look"]["adapted"], look["look"]["style"])
    all_questions = _reader_questions(reader, prompt, note_lang, options, chk.questions) if reader is not None else chk.questions
    if all_questions and not (first_video.enabled() and first_video.plain_first_request(options, media_count) and first_video.is_first(user_id)):   # R196: never a question on a person's first video (the safety check above still ran)
        return json_response(200, {"status": "questions", "questions": all_questions, **look})
    return _done(event, body, prompt, loc, brief, look, _template_extra(tpl, chk.edit, note_lang),
                 None if rec_led else _understood(prompt, raw_opts, raw_credits, note_lang, app_lang, brief_cfg), line_lang=note_lang)
