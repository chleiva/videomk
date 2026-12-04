"""GET /users/{user_id}/capabilities : what the apps may offer when creating a video (formats, resolutions, platforms, languages, limits).

No data access: the answer comes from the server settings (READY_ASPECTS, BETA_ASPECTS, READY_LANGUAGES, INTAKE_ENABLED), see engine/format_options.py.
The path user must be the signed-in user, like every other route.
"""
from typing import Any, Dict

import logging
import os
import time

from common import ai_consent, consents, auto_length, experimental, experimental_refund, first_video, recovery, vidup, dictation, free_grants, i18n, look_choice, looks as look_flags, music_choice, motion_style, style_choice, upload_optimise, edit_fields, templates, lv_plan, ops_switches, plans, pricing, wallet, watermark_store
from common.http import json_response
from common.identity import extract_cognito_sub
from engine import background_wish, format_options   # NOT engine.background: it imports numpy, which this Lambda does not have (R217)

logger = logging.getLogger()


def add_plan(body: Dict[str, Any], user: str, event: Dict[str, Any], loc: str) -> None:
    """The plan part of the answer (docs/PLANS.md): which plan, its limits, what is locked and the plan that unlocks it, the three plans for a paywall, whether a plan can be
    bought yet, and what the Free plan offers this account right now (`free_creation`: none | welcome | daily; `free.available`, `free.reason`, `free.credits_left`,
    `free.budget_paused`). Read only: nothing is granted here. The existing lists keep every option and gain `available` / `requires_plan`, so a locked option shows its badge."""
    w = wallet._balance_plans(user, now=time.time(), tz=None, ctx=free_grants.context(event), grant=False)
    limits = w["plan"]["limits"]
    body["plan"] = {**w["plan"], "plans": plans.catalog()}
    body["free_creation"], body["free"], body["can_upgrade"] = w["free_creation"], w["free"], w["can_upgrade"]
    body["purchases"] = plans.purchases_view()   # R279: {apple, google, web[, api_base]}: all false until a channel is switched on (knobs purchases_*_on); the web shows its buy buttons only when web is true
    body["free"]["message"] = i18n.t(f"plan.free.{w['free']['reason']}", loc) if w["free"]["reason"] else None
    for r in body.get("resolutions", []):
        r["available"] = r["id"] in limits["resolutions"]
        r["requires_plan"] = None if r["available"] else plans.lowest_plan(lambda x, rid=r["id"]: rid in x["resolutions"])
    body["lengths"].update({"plan_max_seconds": limits["max_seconds"], "plan_max_minutes": limits["max_minutes"],
                            "locked": [x for x in w["plan"]["locked"] if x["feature"] == "length"]})
    body["video_recovery"] = recovery.capabilities()   # "Try again from where it stopped" (docs/VIDEO_RECOVERY_2026-11-29.md): {"available", "max_resumes"}
    body["video_upload"] = vidup.capabilities(user, limits)   # the person's own video clips (docs/VIDEO_UPLOAD_2026-11-28.md): show "Add a video" when `available`
    body["upload_allowance"] = vidup.allowance(user) if os.environ.get("VIDUP_BUCKET") else None   # R397: {cap_usd, used_usd, resets_at} of the account's daily video-reading allowance (null = no cap); apps ignore it for now
    body["dictation"] = dictation.capabilities(user, limits)   # paid "Better dictation": show it when `available`, explain with `premium`/`requires_plan`/`paused` (docs/CREATE_API.md "Paid dictation")
    body["long_video"] = long_video(w["plan"]["id"], bool(w["unlimited"]))   # R222: long-video summaries (docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md section 7): show the entry point when `available`; new optional field
    body["plan_max_photos"] = min(int(body.get("max_photos") or limits["photos_per_video"]), limits["photos_per_video"])


def pricing_info() -> Dict[str, Any]:
    """The `pricing` block (R248): everything an app needs to show nothing but the number. `model` v1 or v2, `credit_scale` (the ledger unit: 1 today's credits, 10 the x10 ledger), `quote_required` true when the
    phone's own 'one credit per started minute' would be wrong (v2, or a scaled ledger): the app must show the quote's `credits` and never work the price out itself. `token_ttl_s`: how long a `price_token` is good for."""
    cfg = plans.config()
    model, scale = plans.pricing_model(cfg), plans.credit_scale(cfg)
    return {"model": model, "credit_scale": scale, "quote_required": bool(model == "v2" or scale != 1), "quote_path": "videos/quote", "token_ttl_s": int(cfg.get("quote_token_ttl_s", 600)), "show": "credits",
            "grace": grace_info(cfg), "list": pricing.price_list(cfg)}   # R264: the window, the stop rule and edit pricing (grace_info); R262: the public price list (rates, free allowances, minimums, worked examples) from the same knobs and the same function that charges; `list.active` is false until the v2 model is on (an app shows it only when true)


def grace_info(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): what an app needs to draw the start window and the stop sheet without hard-coding a number. `enabled`: the window exists (seconds above 0) for a Create that
    sends `grace: true`; `seconds` its length; `hold_max_s` how long a held start waits before it ends as a free cancel; `staged_cancel`: a stop keeps the credits of work already started (rows made with `grace`);
    `edit`: whether a Publish costs credits and whether the editor enforces a total length (the numbers come per edit from the quote and from the editor's `limits.seconds`); `copy`: the words, English and Spanish, with their
    {placeholders} for the app to fill. Pure: no data access."""
    from common import i18n as _i
    keys = ("grace.title", "grace.sub", "grace.cancel", "grace.now", "grace.why", "grace.pref", "grace.hold.title", "grace.hold.sub", "grace.hold.start", "grace.hold.cancel", "grace.hold.expired", "grace.hold.retry",
            "grace.started", "grace.already", "cancel.sheet.title", "cancel.sheet.keep", "cancel.sheet.stop", "cancel.sheet.stop_none", "cancel.sheet.stop_free", "receipt.window", "receipt.stopped",
            "settings.grace.row", "settings.grace.sub")
    return {"enabled": int(cfg.get("grace_seconds", 10) or 0) > 0, "seconds": int(cfg.get("grace_seconds", 10) or 0), "hold_max_s": int(cfg.get("grace_hold_max_s", 600)), "request_field": "grace",
            "actions": {"route": "resume", "hold": {"grace": "hold"}, "start": {"grace": "start"}}, "staged_cancel": cfg.get("cancel_policy") == "staged", "cancel_preview": {"route": "cancel", "body": {"preview": True}},
            "edit": {"pricing_on": bool(cfg.get("edit_pricing_on")), "length_rule_on": bool(cfg.get("edit_length_rule_on")), "quote_field": "quote", "token_field": "price_token"},
            "copy": {"en": {k: _i.EN[k] for k in keys}, "es": {k: _i.CATALOG["es"][k] for k in keys},
                     **{l: {k: _i.CATALOG[l].get(k) or _i.EN[k] for k in keys} for l in ("ko", "ja") if l in _i.CATALOG}}}   # ko, ja once common/i18n.py carries them (English for a missing key)


def long_video(plan: str, unlimited: bool) -> Dict[str, Any]:
    """The `long_video` block: from the plans config (knobs lv_enabled_<plan>, lv_jobs_per_day_<plan>) and the owner's pause `stop_long_video`. Pure: no data access, no lv/ package, no numpy (R217, test_capabilities_no_numpy.py)."""
    try:
        paused = ops_switches.state().get(lv_plan.PAUSE_SWITCH) is True
    except Exception:   # noqa: BLE001 - fails open, like every switch
        paused = False
    return lv_plan.capabilities(plan, unlimited, paused)


def looks(loc: str) -> Dict[str, Any]:
    """The looks a video can have on THIS stage (docs/CREATE_API.md "Looks"): the scene style the person may choose (`style` in generate) and which moving
    backgrounds the director can use here (nothing to send: the director decides per video). From the server switches VECTOR_SCENES, BG_ANIMATED and BG_LOOPS."""
    f = look_flags.flags()   # the same switches the request check reads (common/looks.py), so the two can never disagree
    cartoon = f["cartoon"]
    return {
        "style": {"param": "style", "default": "auto", "options": [
            {"id": "auto", "label": i18n.t("cap.look.auto", loc), "note": i18n.t("cap.look.auto_note" if cartoon else "cap.look.auto_note_real", loc), "available": True},
            {"id": "cartoon", "label": i18n.t("cap.look.cartoon", loc), "note": i18n.t("cap.look.cartoon_note", loc), "available": cartoon},
            {"id": "real", "label": i18n.t("cap.look.real", loc), "note": i18n.t("cap.look.real_note", loc), "available": True},
            # the whiteboard look (docs/WHITEBOARD.md): a whole video drawn and written by a marker; server switch WHITEBOARD
            {"id": "whiteboard", "label": i18n.t("cap.look.whiteboard", loc), "note": i18n.t("cap.look.whiteboard_note", loc), "say": i18n.t("cap.look.whiteboard_say", loc), "available": f["whiteboard"]}]},
        "backgrounds": {"animated": f["bg_animated"], "loops_3d": f["bg_loops"], "chosen_by": "director", "note": i18n.t("cap.look.backgrounds_note", loc),
                        # what a person can write in the request to ask for one (engine/background.request_wish reads the words; there is no request field)
                        # `theme` (R197): the Colors this 3D look needs (engine/background.WISH_LOOKS); a client shows only the phrases that fit the chosen Colors. null: fits any
                        "ask": ([{"id": lid, "label": i18n.t(f"cap.look.bg.{key}", loc), "say": i18n.t(f"cap.look.bg.{key}_say", loc), "theme": background_wish.WISH_LOOKS[wish][2]}
                                 for lid, key, wish in (("gas-brand-dark", "purple", "brand"), ("gas-ember-dark", "warm", "ember"), ("gas-aurora-dark", "green", "aurora"), ("gas-brand-light", "light", "light")) if f["bg_loops"]]
                                + [{"id": k, "label": i18n.t(f"cap.look.bg.{k}", loc), "say": i18n.t(f"cap.look.bg.{k}_say", loc), "theme": None} for k in ("animated", "none") if f["bg_animated"] or f["bg_loops"]])},
    }


_THUMBS: Dict[str, str] = {}

# ko, ja role names of the first cast (engine/presenter_policy.CAST has en and es only; 4 Dec 2026, machine-translated, not yet reviewed). The human presenters' are common/presenter_humans.ROLE_KOJA.
CAST_ROLES_KOJA: Dict[str, Dict[str, str]] = {
    "ines": {"ko": "선생님", "ja": "先生"}, "david": {"ko": "엔지니어", "ja": "エンジニア"}, "priya": {"ko": "의사", "ja": "医師"}, "mateo": {"ko": "셰프", "ja": "シェフ"},
    "fox": {"ko": "어린이 가이드", "ja": "子ども向けガイド"}, "owl": {"ko": "부엉이 교수", "ja": "フクロウ教授"}, "bear": {"ko": "다정한 곰", "ja": "やさしいクマ"},
    "cat": {"ko": "호기심 많은 고양이", "ja": "好奇心旺盛なネコ"}, "parrot": {"ko": "여행하는 앵무새", "ja": "旅するオウム"}, "turtle": {"ko": "지혜로운 거북", "ja": "かしこいカメ"},
}


def role_of(cid: str, role: Dict[str, str], lang: str) -> str:
    """The role name in `lang` (en, es, ko, ja), English when that language has none."""
    from common import presenter_humans as ph
    return role.get(lang) or CAST_ROLES_KOJA.get(cid, {}).get(lang) or ph.ROLE_KOJA.get(cid, {}).get(lang) or role["en"]


_HUMAN_THUMBS: Dict[str, str] = {}


def _human_cast(lang: str, humans: Any) -> list:
    """R484: the human presenters a person may pick now (`humans` = common/presenter_humans.visible_ids: the five while the knob `presenter_humans_on` is on, none while it is off), listed after the
    ten of the first cast with their own face pictures (common/presenter_human_thumbs.json, scripts/presenter_thumbs.py --humans). Nothing casts them by itself: they are only picked."""
    import json
    import os

    from common import presenter_humans as ph

    ids = [cid for cid in (humans or ()) if ph.is_human(cid)]
    if ids and not _HUMAN_THUMBS:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(i18n.__file__)), "presenter_human_thumbs.json"), encoding="utf-8") as fh:
                _HUMAN_THUMBS.update(json.load(fh))
        except Exception:   # noqa: BLE001 - a missing picture never stops the creation options
            logger.exception("CAPABILITIES_PRESENTER_HUMAN_THUMBS_FAILED")
    return [{"id": cid, "name": ph.HUMANS[cid]["name"], "role": role_of(cid, ph.HUMANS[cid]["role"], lang), "thumbnail": _HUMAN_THUMBS.get(cid)} for cid in ph.IDS if cid in ids]


def presenter(loc: str, on: bool, humans: Any = ()) -> Dict[str, Any]:
    """The presenter characters (docs/PRESENTERS.md): the create option `presenter` (auto | none | a character id), the words that ask for one, and the cast with a
    small face picture each (a PNG data URI, 112 px). `available` follows the server switch PRESENTERS; where it is off the cast is still listed, for a "coming soon".
    `humans` (R484): the human presenters visible now (the knob `presenter_humans_on`); empty = the answer of before, byte for byte."""
    import json
    import os

    from engine import presenter_policy as pp

    if not _THUMBS:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(i18n.__file__)), "presenter_thumbs.json"), encoding="utf-8") as fh:
                _THUMBS.update(json.load(fh))
        except Exception:   # noqa: BLE001 - a missing picture never stops the creation options
            logger.exception("CAPABILITIES_PRESENTER_THUMBS_FAILED")
    lang = loc if loc in ("es", "ko", "ja") else "en"
    return {"param": "presenter", "default": "auto", "available": on,
            "options": [{"id": "auto", "label": i18n.t("cap.presenter.auto", loc), "note": i18n.t("cap.presenter.auto_note", loc)},
                        {"id": "none", "label": i18n.t("cap.presenter.none", loc), "note": i18n.t("cap.presenter.none_note", loc)}],
            "cast": [{"id": cid, "name": pp.CAST[cid]["name"], "role": role_of(cid, pp.CAST[cid]["role"], lang), "thumbnail": _THUMBS.get(cid)} for cid in pp.ORDER] + _human_cast(lang, humans),
            "say": i18n.t("cap.presenter.say", loc), "note": i18n.t("cap.presenter.note" if on else "cap.presenter.soon", loc)}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    loc = i18n.pick_locale(event)
    user = extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user or path_user != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    # the labels and notes follow the locale, so a cache must key on it (Vary) and the answer says which language it is in
    from common import lang_names as _ln
    _ln.use_config()   # 4 Dec 2026: `languages` lists Korean and Japanese, and the voice picker the long-form voices, only while their knob is on
    body = format_options.capabilities(loc)
    try:   # R283: the length choice "Auto" (knob `auto_length_on`, default on). An app shows it only when this is true; an older server has no field, so the app hides it. The quote answers it (`target_minutes: "auto"`)
        body["lengths"]["auto"] = bool(auto_length.enabled())
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_AUTO_LENGTH_FAILED")
        body["lengths"]["auto"] = False
    if watermark_store.enabled():   # what this account may use as a watermark (docs/WATERMARK.md); a read failure must never stop the creation options
        try:
            body["watermark"] = watermark_store.capabilities(user, loc)
        except Exception:   # noqa: BLE001
            pass
    try:   # the brand kit (docs/BRAND_KIT.md): the fonts and limits, and whether this account has a brand (Create's switch is shown only then, and is on by default); a read failure must never stop the creation options
        from common import brand_store
        if brand_store.enabled():
            body["brand"] = brand_store.capabilities(user, loc)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_BRAND_FAILED")
    body["looks"] = looks(loc)
    try:
        try:   # R484: the human presenters are listed only while the knob `presenter_humans_on` is on (a config that cannot be read lists none: hidden stays hidden)
            from common import presenter_humans
            humans = presenter_humans.visible_ids(plans.config())
        except Exception:   # noqa: BLE001
            logger.exception("CAPABILITIES_PRESENTER_HUMANS_FAILED")
            humans = []
        body["looks"]["presenter"] = presenter(loc, look_flags.flags()["presenters"], humans)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_PRESENTER_FAILED")
    plan_max_s = None
    if plans.enabled():   # a read failure must never stop the creation options: the launcher still enforces
        try:
            add_plan(body, user, event, loc)
        except Exception:   # noqa: BLE001
            logger.exception("CAPABILITIES_PLAN_FAILED")
    try:   # the look picker and the cast (docs/CREATE_API.md "Video look (chosen and enforced)"): after the plan, whose longest video decides `allowed`
        plan_max_s = (body.get("lengths") or {}).get("plan_max_seconds")
        body["looks"].update(look_choice.capabilities(loc, (body["looks"].get("presenter") or {}).get("cast") or [], aspects=[a["id"] for a in body.get("aspects", []) if a.get("ready")] or None,
                                                      plan_max_seconds=plan_max_s))
        body[look_choice.CAP_FLAG_LOOKS_WITH_MEDIA] = bool(body["looks"].get(look_choice.CAP_FLAG_LOOKS_WITH_MEDIA))   # also at the top level, where the Android client (R245) reads it
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_LOOK_PICKER_FAILED")
    try:   # R485 (docs/BACKGROUND_PICKER_R485.md): `looks.backdrop`, the Background choice beside the characters
        from common import plans as _plans, stage_background
        body["looks"]["backdrop"] = stage_background.capabilities(loc, _plans.config())
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_BACKDROP_FAILED")
    try:   # R538 (common/animation_sets.py): the two animation sets, Cartoon and Presenters (`looks.sets`, `looks.cast.sets`, `looks.backdrop.by_set`), only while the knob animation_sets_on is on
        from common import animation_sets, plans as _plans_cfg
        cfg_sets = _plans_cfg.config()
        if animation_sets.enabled(cfg_sets):
            animation_sets.decorate(body["looks"], loc, cfg_sets)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_ANIMATION_SETS_FAILED")
    body.update(upload_optimise.capabilities(loc))   # R435: `upload_optimise` {available, default, options, tuning} for the Create settings row 'Upload quality' (docs/UPLOAD_OPTIMISE_R435.md)
    body.update(style_choice.capabilities(loc))   # R426: `visual_style` {auto|editorial|documentary|social, available} for the Create settings sheet (docs/STYLE_ROW_R426.md)
    body.update(motion_style.capabilities(loc))   # R341: `motion_style` {calm|dynamic, available} for the Create settings sheet (docs/DYNAMIC_MODE_TRENDS_R341.md)
    body.update(music_choice.capabilities(loc))   # R363: `music` {auto|off} and `voice` {chosen_for_you} for the Create settings sheet (docs/MUSIC_FLAG_R363.md)
    body.update(edit_fields.capabilities(loc))   # R364: `cutout` {key|person|off, experimental per option} and `layout` {auto|split}: typed top-level request fields for a recording (docs/EDIT_FIELDS_R364.md)
    try:   # R393: the template gallery of this stage, from the catalog (S3 copy per stage, bundled fallback); hidden (gated, off) templates are absent. A failure only leaves the gallery out
        body["templates"] = templates.capabilities(loc)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_TEMPLATES_FAILED")
        body["templates"] = {"available": False, "enabled": False, "items": []}
    if first_video.enabled():   # R196: the five starter ideas, the first-video policy and whether THIS account is still eligible (only where the stack switches it on); a read failure never stops the creation options
        try:
            ctx = free_grants.context(event)
            body["first_video"] = first_video.capabilities(user, loc, platform=ctx["platform"], federated=bool(ctx.get("federated")))
        except Exception:   # noqa: BLE001
            logger.exception("CAPABILITIES_FIRST_VIDEO_FAILED")
    body["quote"] = True   # R248: POST .../videos/quote exists. A build that reads it shows ONE number (`credits` of the quote) before Create; a released build ignores this field and keeps computing the price on the phone
    try:
        body["pricing"] = pricing_info()
        body["usage"] = bool(plans.config().get("usage_api_on"))   # R262: GET .../usage/{activity,receipt/{id},summary} answer (false until the knob is on: an app shows Usage only when true)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_PRICING_FAILED")
    try:   # R269: the AI data consent (docs/AI_CONSENT_AND_REPORT_2026-11-30.md): `required` (the server refuses without it), the current `version`, whether THIS account `consented`, the provider list and the privacy page. Read only; a failure only leaves the block out
        body["ai_consent"] = ai_consent.status(user, loc)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_AI_CONSENT_FAILED")
    try:   # R351: photo time and place (default OFF), the Terms/age acceptance and marketing e-mail: the same block as GET .../consents. Read only
        body["consents"] = consents.status(user, loc)
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_CONSENTS_FAILED")
    try:   # R275: the looks that carry the small "Experimental" tag, the label and one calm line each (docs/EXPERIMENTAL_FEATURES_2026-11-30.md). Label only; an app without this field uses its own ["cartoon"]
        body["experimental"] = experimental.capabilities(loc)
        refund = experimental_refund.status(user)   # R277: absent while the knob is off; else {days, used: {at, credits} | null}: an app offers the refund only while `used` is null
        if refund is not None:
            body["experimental"]["refund"] = refund
    except Exception:   # noqa: BLE001
        logger.exception("CAPABILITIES_EXPERIMENTAL_FAILED")
    creation = ops_switches.creation_state(loc)   # the owner's switch "stop all new videos" (the launcher then answers 503 `maintenance`); fails open
    if creation["paused"]:   # only then: `creation: {"paused": true, "code": "maintenance", "message": ...}`, so the apps can say it before the tap (absent = running)
        body["creation"] = creation
    return json_response(200, body, {"Cache-Control": "private, max-age=60", "Content-Language": loc, **i18n.vary_headers()})
