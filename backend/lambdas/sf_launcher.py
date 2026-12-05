"""POST /users/{user_id}/videos/generate   (also POST .../videos/{video_id}/retry and DELETE .../videos/{video_id}: lambdas/video_retry.py)

Validates the caller, enforces the daily quota, registers the video item and
starts the Step Functions workflow. Only the minimum (user_id, video_id, prompt)
is passed to the state machine: never request headers (they carry the user's JWT
and would be stored in execution history).
"""
import hashlib
import math
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common.http import json_response
from common.identity import extract_cognito_sub
import plan_gate
import prepare_media
import understand_media   # R251: the long library videos are understood (a digest) before the plan and the moments the plan shows are cut after it (lambdas/understand_media.py)
import quote_api   # R248: POST .../videos/quote and the price rules Create shares with it
import video_retry
from common import prompt_limits
from common import creative_brief   # slice 2 of docs/AI_FLOW_REDESIGN.md: the Creative Brief (common/creative_brief.py), knob `creative_brief_on`
from common import documents   # R408: attached documents (role, mode, price, planner text): common/documents.py
from common import ai_consent, exec_input, consents, deck_limits, dictation, experimental, fanout, grace as grace_mod, i18n, own_media_only, price_floor, pricing, treatment_switch, recovery, understand, vidup, intake, library, look_choice, looks, music_choice, motion_style, style_choice, edit_fields, templates, ops_switches, plans, safety, usage, wallet, watermark_store
from engine import format_options, presenter_policy, watermark_spec
from common import library_video_raw
from common import presenter_humans   # R436: the hidden human presenters (common/presenter_humans.py)
from common import upload_optimise   # R435: the phone-side optimised copy of a video attached to one Create: support field only (common/upload_optimise.py)
from common import lv_credits   # R189: the three internal credit operations of long-video summarization (common/lv_credits.py), reachable only by a direct invoke without an API Gateway context
from common import first_video   # R196: the first-video experience (common/first_video.py); every hook below does nothing unless FIRST_VIDEO_POLICY=1
from common.photo_ids import MAX_PHOTOS, PhotoError, upload_key, valid_media_ids, valid_media_meta, video_media_id

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DEFAULT_DECK_PROMPT = "Explain this presentation clearly for a general audience."
MIN_PROMPT_CHARS = 10
MAX_PROMPT_CHARS = prompt_limits.DEFAULT_MAX_CHARS   # R407: kept for old imports; the check reads prompt_limits.max_chars() (server knob PROMPT_MAX_CHARS)
_NAMESPACE = uuid.UUID("6f1d2f0e-6c1b-4a53-9a57-5c1b8d7c2a11")

_sfn = boto3.client("stepfunctions")
_s3 = boto3.client("s3")
_dynamodb = boto3.resource("dynamodb")


TOO_MANY_CLIPS = {"code": "too_many_video_clips", "key": "vidup.too_many_clips"}   # R192 WP0: the hard backstop of 6 clips (vidup.MAX_IDS_PER_VIDEO) gets a machine code and a plain sentence


def too_many_clips_text() -> str:
    return f"'video_assets' must be a list of at most {vidup.MAX_IDS_PER_VIDEO} different clip ids"   # the text released apps match: unchanged


def _body_code(resp: Dict[str, Any]) -> str:
    """The machine code of one of our own JSON error responses (for the clip-refusal log line); '' when it has none."""
    try:
        return str(json.loads(resp.get("body") or "{}").get("code") or "")
    except Exception:   # noqa: BLE001
        return ""


def clips_retired_response(user_id: str, loc: str, where: str) -> Dict[str, Any]:
    """R227: the 5-second clip path is retired (knob `vidup_retired`, OFF by default): a Create request that carries clips answers the code and sentence released apps already show for a paused clip upload. Nothing is charged or copied."""
    e = vidup.retired_refusal(user=user_id, where=where)
    return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc)})


def too_many_clips_response(loc: str, picked: Optional[int] = None) -> Dict[str, Any]:
    return json_response(400, {"code": TOO_MANY_CLIPS["code"], "message": too_many_clips_text(), "user_message": i18n.t(TOO_MANY_CLIPS["key"], loc, max=vidup.MAX_IDS_PER_VIDEO), "max": vidup.MAX_IDS_PER_VIDEO,
                               **({"picked": int(picked)} if picked else {})})


class BadRequest(Exception):
    """A 400. A protocol problem keeps its English text; a `Localized` message (something a person can cause) is shown in their language."""

    def __init__(self, message: Any = "", code: str = "", key: str = ""):
        self.localized = message if isinstance(message, i18n.Localized) else None
        self.code, self.key = code, key   # a machine code (and the catalog key of its plain sentence) for the apps; the message text stays as it always was (released apps match it)
        super().__init__(str(message))


def parse_body(event: Dict[str, Any]) -> Dict[str, Any]:
    body = event.get("body")
    if isinstance(body, str):
        try:
            body = json.loads(body or "{}")
        except json.JSONDecodeError as e:
            raise BadRequest("Body must be valid JSON") from e
    if not isinstance(body, dict):
        raise BadRequest("Body must be a JSON object")
    return body


def _reuse_body(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """W3.2: the body when it is a JSON object (None otherwise: the usual path answers the error as before)."""
    try:
        return parse_body(event)
    except BadRequest:
        return None


def _quote_from_video(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The quote of something made from a finished video, or None (the usual quote): W3.2 `reuse_of` (docs/MAKE_ANOTHER.md: the same video in another shape or language,
    lambdas/video_reuse_api.py), W3.3 `shorts_of` (docs/CLIP_SHORTS.md: the moments of a recording-led video to make shorts from, lambdas/clip_shorts_api.py)."""
    body = _reuse_body(event)
    if body is not None and body.get("reuse_of") is not None:
        import video_reuse_api
        return video_reuse_api.quote_handler(event, body)
    if body is not None and body.get("shorts_of") is not None:
        import clip_shorts_api
        return clip_shorts_api.quote_handler(event, body)
    return None


def _has_own_media(body: Dict[str, Any]) -> bool:
    """True when the request carries at least one photo or video of the person's own (phone uploads, My media, clips)."""
    return any(isinstance(body.get(k), list) and body.get(k) for k in ("media", "library_media", "video_assets"))


def validate_prompt(body: Dict[str, Any]) -> str:
    prompt = body.get("prompt")
    if not isinstance(prompt, str):
        raise BadRequest("'prompt' is required")
    prompt = " ".join(prompt.split())  # collapse whitespace/control chars
    if len(prompt) < MIN_PROMPT_CHARS:
        raise BadRequest(i18n.Localized("create.prompt_min", min=MIN_PROMPT_CHARS))
    if len(prompt) > prompt_limits.max_chars():
        raise BadRequest(i18n.Localized("create.prompt_max", max=prompt_limits.max_chars()))
    return prompt


def request_region(event: Dict[str, Any]) -> Optional[str]:
    """Where the viewer is, as an ISO country code, for default voice accents only. The app sends its device region (the user's own setting);
    CloudFront's viewer country is used if the API is ever served through CloudFront. Never trusted for anything but voice choice."""
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    for name in ("x-region", "cloudfront-viewer-country"):
        value = str(headers.get(name) or "").strip().upper()
        if len(value) == 2 and value.isalpha():
            return value
    return None


THEMES = ("midnight", "paper", "sunrise")
PRESENTER_OPTIONS = presenter_policy.OPTIONS   # auto, none and the cast (docs/PRESENTERS.md)
MIN_MINUTES, MAX_MINUTES = 0.25, 12.0   # 15 seconds to 12 minutes; credits are still the started minutes, minimum 1 (common/wallet.py)
MAX_IMAGES_PER_MINUTE = 10.0   # the ceiling a request can ask for; the planner treats it as a maximum, never a target


def _narrated_languages() -> List[str]:
    """R454: the languages this stage narrates (server setting VIDEO_LANGUAGES, the engine's `voices.enabled()`); English and Spanish where nothing is set."""
    from common import look_choice
    return look_choice.stage_languages()


def validate_options(body: Dict[str, Any]) -> Dict[str, Any]:
    """Optional create options. Absent means the server default; present but invalid is a 400, never silently ignored."""
    out: Dict[str, Any] = {}
    if body.get("target_minutes") == "auto":   # R283: Auto length. The quote and Create turn it into a number of minutes with common/auto_length (`auto_length` is read by them and never stored); a client that never sends it is untouched
        out["auto_length"] = True
    elif "target_minutes" in body and body["target_minutes"] is not None:
        m = body["target_minutes"]
        if isinstance(m, bool) or not isinstance(m, (int, float)) or not (MIN_MINUTES <= m <= MAX_MINUTES):
            raise BadRequest(f"'target_minutes' must be a number from {MIN_MINUTES:g} to {MAX_MINUTES:g}")
        out["target_minutes"] = float(m)
    raw_count = sum(len(body[k]) for k in ("media", "library_media", "video_assets") if isinstance(body.get(k), list))   # photos and videos are ONE total (R230)
    if raw_count > MAX_PHOTOS:   # said in the person's language with the real numbers, before anything else is looked at (R230)
        raise BadRequest(i18n.Localized("plan.photos_max", max=MAX_PHOTOS, picked=raw_count), **(TOO_MANY_CLIPS if body.get("video_assets") else {}))   # with clips in it: the code released apps map (too_many_video_clips), with the count
    if body.get("media") is not None:
        try:
            out["media"] = valid_media_ids(body["media"])
            meta = valid_media_meta(body.get("media_meta"), out["media"])
            if meta:
                out["media_meta"] = meta   # capture time and approximate place of the photos, only when the person allowed it in Settings
        except PhotoError as e:
            raise BadRequest(str(e)) from e
    if body.get("library_media") is not None:   # photos and videos already in the person's own library: checked and copied in the handler
        try:
            ids, picks = split_library_media(body["library_media"])
            out["library_media"] = valid_media_ids(ids)
            if picks:
                out["library_media_opts"] = picks   # per-video choices ({id: {start, sound}}); consumed by split_library_videos, never reaches the engine
        except PhotoError as e:
            raise BadRequest(str(e).replace("'media'", "'library_media'")) from e
    picked = len(out.get("media", [])) + len(out.get("library_media", []))
    if picked > MAX_PHOTOS:
        raise BadRequest(i18n.Localized("plan.photos_max", max=MAX_PHOTOS, picked=picked))
    if set(out.get("media", [])) & set(out.get("library_media", [])):
        raise BadRequest("a photo cannot be in both 'media' and 'library_media'")
    if body.get("documents") is not None or body.get("web_address") is not None:   # R475: `web_address` (a link already read by POST .../decks {format: "web"}) is one more reference document   # R408: [{id, role, mode}] of prepared files (POST .../decks, then .../process); the role and mode are resolved in the handler (`resolve_documents`), the old `deck` id is one of them
        try:
            out["documents"] = documents.parse(body)
        except ValueError as e:
            raise BadRequest(str(e)) from e
    elif body.get("deck") is not None:   # a prepared deck (POST .../decks, then .../process): its id; checked in the handler. A deck and photos are different stories: not both.
        if not isinstance(body["deck"], str) or not deck_limits.ID_RE.match(body["deck"]):
            raise BadRequest("'deck' must be a deck id")
        if out.get("media") or out.get("library_media"):
            raise BadRequest(i18n.Localized("deck.with_photos"))
        out["deck"] = body["deck"]
    if body.get("dictation_ids") is not None:   # paid dictations used to write this request (POST .../dictation): ids only; their cost is charged to the video in the handler (c_stt)
        ids = body["dictation_ids"]
        if not isinstance(ids, list) or len(ids) > dictation.MAX_IDS_PER_VIDEO or not all(isinstance(i, str) and dictation.ID_RE.match(i) for i in ids):
            raise BadRequest(f"'dictation_ids' must be a list of at most {dictation.MAX_IDS_PER_VIDEO} dictation ids")
        out["dictation_ids"] = ids
    if body.get("video_assets") is not None:   # the person's own video clips (POST .../video-uploads, ready): ids only; resolved, copied and charged in the handler (docs/VIDEO_UPLOAD_2026-11-28.md)
        ids = body["video_assets"]
        if not isinstance(ids, list) or len(ids) > vidup.MAX_IDS_PER_VIDEO or not all(isinstance(i, str) and vidup.ID_RE.match(i) for i in ids) or len(set(ids)) != len(ids):
            over = isinstance(ids, list) and len(ids) > vidup.MAX_IDS_PER_VIDEO and all(isinstance(i, str) and vidup.ID_RE.match(i) for i in ids) and len(set(ids)) == len(ids)
            raise BadRequest(too_many_clips_text(), **(TOO_MANY_CLIPS if over else {}))
        if ids and os.environ.get("VIDUP_BUCKET", "") == "":
            raise BadRequest("video clips are not available yet")
        if ids and body.get("deck") is not None:
            raise BadRequest(i18n.Localized("deck.with_photos"))
        out["video_assets"] = ids
    if body.get("cold_open") is not None:   # R333: the Create form's "Start with the best moment" switch (apps send it only when on); read by settle_edit_route, never forwarded to the engine
        if not isinstance(body["cold_open"], bool):
            raise BadRequest("'cold_open' must be true or false")
        if body["cold_open"]:
            out["cold_open"] = True
    if "captions" in body and body["captions"] is not None:
        if not isinstance(body["captions"], bool):
            raise BadRequest("'captions' must be true or false")
        out["captions"] = body["captions"]
    for field, clean in (("transitions", format_options.clean_transitions), ("thumbnail", format_options.clean_thumbnail)):   # R460: the creator's choice of calm transitions and of the poster frame; absent, null or the default stores nothing
        try:
            picked = clean(body.get(field))
        except ValueError as e:
            raise BadRequest(str(e)) from e
        if picked is not None:
            out[field] = picked
    if "max_images_per_minute" in body and body["max_images_per_minute"] is not None:
        m = body["max_images_per_minute"]
        if isinstance(m, bool) or not isinstance(m, (int, float)) or not (0 <= m <= MAX_IMAGES_PER_MINUTE):
            raise BadRequest(f"'max_images_per_minute' must be a number from 0 to {MAX_IMAGES_PER_MINUTE:g}")
        out["max_images_per_minute"] = float(m)
    if "language" in body and body["language"] is not None:   # 'auto' (the default) keeps the detection from the description; an explicit language overrides it
        lang = body["language"]
        if not isinstance(lang, str) or (lang != "auto" and lang not in format_options.language_labels()):   # (ko, ja only with the knob `narration_cjk_on`)
            raise BadRequest("'language' must be 'auto' or one of: " + ", ".join(format_options.language_labels()))
        if lang != "auto" and (lang not in format_options.ready_languages() or lang not in _narrated_languages()):   # R454: a forced language must be offered by this stage AND be one it narrates (the engine would otherwise ignore the choice silently)
            raise BadRequest(i18n.Localized("create.language_unavailable"))
        out["language"] = lang
    for field, allowed in (("platform", format_options.PLATFORM_IDS), ("aspect", format_options.ASPECT_IDS), ("resolution", format_options.RESOLUTION_IDS)):
        if field in body and body[field] is not None:
            if not isinstance(body[field], str) or body[field] not in allowed:
                raise BadRequest(f"'{field}' must be one of: " + ", ".join(allowed))
            out[field] = body[field]
    if "style" in body and body["style"] is not None:   # the look of the scenes: 'auto' (the director decides, cartoon scenes only where the policy allows), 'cartoon' (illustrated), 'real' (photographs and footage only); docs/VECTOR_SCENE_POLICY.md
        if not isinstance(body["style"], str) or body["style"] not in ("auto", "cartoon", "real", "whiteboard"):
            raise BadRequest("'style' must be one of: auto, cartoon, real, whiteboard")
        if body["style"] != "auto":
            out["style"] = body["style"]
    if out.get("aspect", format_options.DEFAULT_ASPECT) not in format_options.ready_aspects():
        raise BadRequest(i18n.Localized("create.format_unavailable"))
    if out.get("resolution", format_options.DEFAULT_RESOLUTION) not in format_options.ready_resolutions():   # 4K is on only where the server says so (READY_RESOLUTIONS)
        raise BadRequest(i18n.Localized("create.resolution_unavailable"))
    if "theme" in body and body["theme"] is not None:
        if body["theme"] not in THEMES:
            raise BadRequest("'theme' must be one of: " + ", ".join(THEMES))
        out["theme"] = body["theme"]
    if "presenter" in body and body["presenter"] is not None:   # a presenter character (docs/PRESENTERS.md): 'auto' (only where it fits), 'none', or a character id from capabilities
        ok_ids = tuple(PRESENTER_OPTIONS) + tuple(presenter_humans.visible_ids(plans.config()))   # R436: the human presenters only while the knob `presenter_humans_on` is on (hidden until the owner approves)
        if not isinstance(body["presenter"], str) or body["presenter"] not in ok_ids:
            raise BadRequest("'presenter' must be one of: " + ", ".join(PRESENTER_OPTIONS))
        if body["presenter"] != "auto":
            out["presenter"] = body["presenter"]
    try:   # the chosen video look: `look`, `cast`, `extras` (docs/CREATE_API.md "Video look (chosen and enforced)"); enforced by the engine (engine/art_direction.py)
        out.update(look_choice.parse(body))   # (R436: the hidden human presenters are accepted in `cast` only while the knob `presenter_humans_on` is on: look_choice._human_allowed)
        if body.get("pictures") is not None and plans.config().get("pictures_choice_on") is True:   # R521: Pictures On / Off (auto is never stored); knob off: ignored as before
            out.update(look_choice.parse_pictures(body))
    except look_choice.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R485 (docs/BACKGROUND_PICKER_R485.md): the stage background, `backdrop`: Automatic (nothing stored), one of the five backdrops, or the creator's own picture (one of this request's pictures)
        from common import stage_background
        out.update(stage_background.parse(body, plans.config()))
    except stage_background.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R363: the background music, `auto` (nothing stored: today's behaviour) or `off` (docs/MUSIC_FLAG_R363.md)
        out.update(music_choice.parse(body))
    except music_choice.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R476 / R477: the Voice and Music pickers, `voice`, `music_mood`, `music_track` (docs/VOICE_MUSIC_PICKER.md); `auto` and absent store nothing, and Music = Off drops a mood or a track
        from common import sound_choice
        out.update(sound_choice.parse({**body, **({"music": out["music"]} if "music" in out else {})}))
    except sound_choice.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R341: the motion style, `calm` (nothing stored: today's video) or `dynamic` (only where the knob is on; reduced_motion forces calm)
        out.update(motion_style.parse(body))
    except motion_style.Unavailable as e:
        raise BadRequest(i18n.Localized("cap.motion.unavailable")) from e
    except motion_style.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R426: the Style row `visual_style` (auto | editorial | documentary | social; auto stores nothing) and the app's `reduced_motion` (docs/STYLE_ROW_R426.md); the engine applies it only where the knob `visual_style_on` is on
        out.update(style_choice.parse(body))
    except style_choice.Invalid as e:
        raise BadRequest(str(e)) from e
    try:   # R364: the person's explicit cut-out (key|person) and layout (split) for their own recording; `off`/`auto`/absent store nothing (docs/EDIT_FIELDS_R364.md). Read by settle_edit_route, never forwarded to the engine
        out.update(edit_fields.parse(body))
    except edit_fields.Invalid as e:
        raise BadRequest(str(e)) from e
    if "treatment" in body and body["treatment"] is not None:   # whether planner v3 writes a treatment before the beat sheet (docs/ENGINE_V3_TREATMENT.md): "on" or "off"; who may choose it is decided in the handler
        if not isinstance(body["treatment"], str) or body["treatment"] not in treatment_switch.VALUES:
            raise BadRequest("'treatment' must be one of: " + ", ".join(treatment_switch.VALUES))
        out["treatment"] = body["treatment"]
    if "own_media_only" in body and body["own_media_only"] is not None:   # only the person's own photos and clips: no stock photograph or footage (docs/OWN_MEDIA_ONLY.md); absent = the normal behaviour
        if not isinstance(body["own_media_only"], bool):
            raise BadRequest("'own_media_only' must be true or false")
        out["own_media_only"] = body["own_media_only"]
    if "brand" in body and body["brand"] is not None:   # the brand kit's switch for THIS video (docs/BRAND_KIT.md): true | false; absent = the saved brand applies when there is one. The brand itself is never sent with a request: it is read from the account, validated, in the handler
        if not isinstance(body["brand"], bool):
            raise BadRequest("'brand' must be true or false")
        out["brand"] = body["brand"]
    if body.get("script_mode") is not None:   # slice 7 (docs/SCRIPT_MODE.md): the creator's answer to "Use your text as written?" (as_written | about; auto = not answered). Read by the review, the quote and Create through common/script_mode.decide; never reaches the engine as given
        from common import script_mode
        if body["script_mode"] not in script_mode.FORM_VALUES:
            raise BadRequest("'script_mode' must be one of: " + ", ".join(script_mode.FORM_VALUES))
        out["script_answer"] = body["script_mode"]
    if body.get("watermark") is not None:   # {mode, position, opacity, size, style, end_card}: docs/WATERMARK.md; who may use which mode is decided in the handler (it needs the account)
        try:
            out["watermark"] = watermark_spec.parse(body["watermark"], strict=True)
        except watermark_spec.WatermarkError as e:
            raise BadRequest(f"'watermark': {e}") from e
    return out


def apply_brand(user_id: str, options: Dict[str, Any], watermark_asked: bool = False) -> None:
    """Settles the video's brand (docs/BRAND_KIT.md): the request's switch `brand` (true | false | absent) becomes `options['brand']` = the account's saved, validated brand,
    or nothing (no brand saved, the switch off, the feature off: the workflow input is then exactly what it always was). Never refuses and never fails a video: a brand that
    cannot be read is simply not used. The logo in the corner is the custom-logo watermark and nothing else: it is set only when the brand asks for it, the account has that
    right, a logo is stored, the request did not choose a watermark itself, and the video would otherwise carry NO mark (so it can never sit next to the VideoMK mark)."""
    asked = options.pop("brand", None)
    try:
        from common import brand_store
        prof = brand_store.for_video(user_id, asked if isinstance(asked, bool) else None)
    except Exception:   # noqa: BLE001
        logger.exception("BRAND_LOOKUP_FAILED")
        return
    if not prof:
        return
    if prof.pop("corner_logo", False) and prof.get("logo") and not watermark_asked and not options.get("watermark"):
        options["watermark"] = {"mode": "custom", "position": "auto", "opacity": watermark_spec.DEFAULT_OPACITY, "size": "small"}
    options["brand"] = prof


def apply_watermark(user_id: str, options: Dict[str, Any], loc: str) -> Optional[Dict[str, Any]]:
    """Settles the video's watermark (the request's own, else the person's saved default, else the stack policy) and puts the result in `options['watermark']`;
    nothing is added when the result is 'no watermark' (so a stack with the feature off sends exactly what it always sent). None, or the 4xx response to return."""
    if not watermark_store.enabled():
        options.pop("watermark", None)
        return None
    wr: Dict[str, Any] = {}
    try:
        wr = watermark_store.rights(user_id)   # by plan where plans are on (docs/PLANS.md), else the flags and the stack policy as before
        premium, forced = wr["premium"], wr["forced"]
        requested = options.get("watermark")
        profile = watermark_store.get_profile(user_id) if requested is None else None
        needs_logo = (requested or profile or {}).get("mode") == "custom"
        spec = watermark_store.resolve(requested, profile, premium=premium, forced=forced,
                                       has_logo=watermark_store.has_logo(user_id) if needs_logo else False, modes=wr.get("modes"), test=bool(wr.get("test")))
        if forced and wr.get("by_plan"):
            spec = watermark_store.forced_spec(spec)
    except watermark_store.WatermarkError as e:
        by_plan = {"plan": wr.get("plan"), "can_upgrade": plan_gate.plans.PURCHASES_LIVE} if wr.get("by_plan") and "requires_plan" in e.extra else {}   # a plan refusal says the same as the others (docs/PLANS.md section 4)
        return json_response(e.status, {"message": i18n.t(e.key, loc, **e.params), **({"code": e.code} if e.code else {}), **e.extra, **by_plan})
    except Exception:   # noqa: BLE001 - a watermark lookup problem must never stop a video: the policy default decides
        logger.exception("WATERMARK_RESOLVE_FAILED user=%s", user_id)
        from common import plans as _plans
        spec = watermark_store.forced_spec({}) if _plans.enabled() else (dict(watermark_store.FORCED_SPEC) if watermark_store.force_policy() else {"mode": "none"})
    if spec.get("mode") == "none":
        options.pop("watermark", None)
    else:
        options["watermark"] = spec
    return None


def split_library_media(raw: Any) -> Tuple[Any, Dict[str, Dict[str, Any]]]:
    """`library_media` entries are an id string (a photo, or a video with the defaults) or `{id, start?, sound?}` (a video's choices made in Create: where its 5 seconds start, default 0, and
    whether its sound is used, default false). -> (the plain id list, {id: {"start": s, "sound": b}} for the entries that were objects). Raises PhotoError for a wrong shape."""
    if not isinstance(raw, list):
        return raw, {}
    ids, picks = [], {}
    for e in raw:
        if isinstance(e, dict):
            mid = e.get("id")
            start, sound = e.get("start", 0), e.get("sound", False)
            if not isinstance(mid, str) or set(e) - {"id", "start", "sound"}:
                raise PhotoError("'library_media' entries must be an id or {id, start, sound}")
            if isinstance(start, bool) or not isinstance(start, (int, float)) or not 0 <= float(start) <= vidup.LIBRARY_MAX_SOURCE_SECONDS:
                raise PhotoError("'start' must be a number of seconds from 0 to the video's length")
            if not isinstance(sound, bool):
                raise PhotoError("'sound' must be true or false")
            picks[mid] = {"start": round(float(start), 1), "sound": sound}
            ids.append(mid)
        else:
            ids.append(e)
    return ids, picks


def drop_unconsented_meta(user_id: str, options: Dict[str, Any]) -> None:
    """R351 (docs/R351_CODE_NOTES.md): capture time and place are used only for an account that gave the photo time/place consent (common/consents.py). Whatever a client sent (an old build with the
    old default-on switch, a script) is dropped here; the library's stored times are not read either. Defense in depth: a client bug must not carry a place into a video."""
    if consents.photo_meta_allowed(user_id):
        return
    options.pop("media_meta", None)
    options["no_media_meta"] = True   # bring_photos reads this: no capture time or place name from the library either
    for e in options.get("understand_media") or []:
        for k in ("taken", "tsrc", "tz"):
            e.pop(k, None)


def understand_entry(item: Dict[str, Any], m: str, picks: Dict[str, Any]) -> Dict[str, Any]:
    """One entry of `understand_media` for a library video (what the understand steps read): the person's start and sound picks (what the clip path would use if the digest is not available), its length, whether its
    own sound is kept (a bare id: yes), and its capture time and where that came from (R296: a container's is UTC), which lets the story place its moments among dated photos."""
    pick = picks.get(m) or {}
    return {"id": m, "start": pick.get("start", 0.0), "sound": bool(pick.get("sound")), "dur": round(float(item.get("dur") or 0.0), 1), "hear": bool(pick["sound"]) if m in picks else True,
            **({"taken": str(item["taken"])[:19]} if item.get("taken") else {}), **({"tsrc": item["tsrc"]} if item.get("taken") and item.get("tsrc") else {}), **({"tz": item["tz"]} if item.get("taken") and item.get("tz") else {}), **({"where": str(item["pl"])[:80]} if item.get("pl") else {})}   # R352: a video's place, like a photo's


def send_to_understand(user_id: str, options: Dict[str, Any], sid: str, picks: Dict[str, Any]) -> bool:
    """R314: the recording of a recording-led video must be UNDERSTOOD (its digest keeps the spoken words), whatever its length. `split_library_videos` already sent a video longer than 20 s there; a shorter one went
    to the clip path, and is moved here: out of `prepare_media` (not prepared yet) or, when its clip exists already, its clip id out of `video_assets`. False when it cannot be placed (the request then stays today's)."""
    und = list(options.get("understand_media") or [])
    if any(x.get("id") == sid for x in und):
        return True
    item = library.batch_get(user_id, [sid]).get(sid)
    if not understand.wants(item, any_length=True):
        return False
    pend = [x for x in options.get("prepare_media") or [] if x.get("id") != sid]
    if len(pend) == len(options.get("prepare_media") or []):   # it was prepared before: the clip that carries it leaves the clips
        pick = picks.get(sid) or {}
        cid = vidup.find_by_hash(user_id, vidup.lib_tag(str(item.get("hash") or ""), pick.get("start", 0.0), bool(pick.get("sound")) and bool(item.get("aud"))))
        clips = [c for c in options.get("video_assets") or [] if c != cid]
        if not cid or len(clips) == len(options.get("video_assets") or []):
            return False
        if clips:
            options["video_assets"] = clips
        else:
            options.pop("video_assets", None)
    elif pend:
        options["prepare_media"] = pend
    else:
        options.pop("prepare_media", None)
    options["understand_media"] = und + [understand_entry(item, sid, picks)]
    return True


_gate_guard: Dict[str, float] = {"usd": 0.0}   # R523: what the guardrail calls of this invocation's request and document checks cost (inside c_intake); written as c_guard
_gate_edit: Dict[str, Any] = {}   # R314: what the LAST request check of this invocation read about the edit intent ({read: True, edit}); empty when it did not answer. The handler empties it before the gate.


def settle_edit_route(user_id: str, prompt: str, options: Dict[str, Any], pre: Dict[str, Any], picks: Dict[str, Any], cfg: Dict[str, Any], facts: Any, auto: Optional[Dict[str, Any]], first: bool,
                      defer: bool) -> Optional[Dict[str, Any]]:
    """R314 (docs/RECORDING_LED_SLICE1_PLAN.md): the route of this request, decided ONCE, here, from the typed edit intent (the reading kept for these words by the question step or the quote's last Create, else this
    Create's own gate: common/edit_memo) and the attachments as the person's records say (`pre`: the request's lists before library videos became clips). None when the request says nothing about editing.
    -> {row: what the video row keeps (`edit`, and for a request that asks to keep the recording `edit_route` and `rec_note`), recording: bool, auto, note: a note key or None}.
    Recording-led: the recording goes to the understand steps, `target_minutes` becomes the recording's own length (so the price is the price of that length), and `options["edit_route"]` carries the route to
    the understand and Plan steps. Asked but not possible: today's video, and the one line that says why."""
    from common import auto_length, edit_intent, edit_memo
    cold = options.pop("cold_open", None)   # R333: the form's switch: read by edit_route as the typed `cold_open`, never forwarded to the engine
    choice = {k: options.pop(k) for k in edit_fields.KEYS if k in options}   # R364: the person's typed choice (validated in validate_options); never forwarded to the engine
    e = edit_memo.settle(user_id, prompt, _gate_edit.get("read") is True, _gate_edit.get("edit"))
    ignored = None
    if choice:   # R364: laid over the request check's reading (the user's explicit value wins); only with a recording attached, else one plain note and nothing charged
        facts = facts or quote_api.collect_facts(user_id, pre, None, cfg)
        e, ignored = edit_fields.overlay(e, choice, bool(facts.videos))
    if e is None:
        return {"row": {}, "recording": False, "auto": auto, "note": ignored, "choice": choice} if ignored else None
    if music_choice.is_off(options.get("music")):   # R363: the typed Music = Off is a refusal of the music bed for a recording-led video too (edit.music False; the director reads it as a constraint)
        e = {**e, "music": False}
    out: Dict[str, Any] = {"row": {"edit": json.dumps(e, separators=(",", ":"))}, "recording": False, "auto": auto, "note": ignored, "choice": choice}
    if not edit_intent.wants_recording(e):
        return out
    facts = facts or quote_api.collect_facts(user_id, pre, None, cfg)
    fixed = None if (auto is not None and auto.get("reason") != "asked") else (float(options["target_minutes"]) * 60.0 if options.get("target_minutes") else None)
    r = quote_api.edit_route(e, facts, {**options, **({"cold_open": True} if cold else {})}, cfg, fixed_s=fixed, understands=understand_media.enabled(cfg) and defer, first_video=first)
    state = edit_intent.state_of(r)
    if r["route"] == edit_intent.ROUTE_RECORDING:
        kept = {k: (True, list(options[k])) if k in options else (False, None) for k in ("understand_media", "prepare_media", "video_assets")}
        if not all(send_to_understand(user_id, options, sid, picks) for sid in (r.get("source_ids") or [r["source_id"]])):   # R326: several recordings are joined: ALL of them are understood, or none is
            for k, (had, val) in kept.items():
                if had:
                    options[k] = val
                else:
                    options.pop(k, None)
            return out
        options["target_minutes"] = round(r["length_s"] / 60.0, 4)
        options["edit_route"] = state
        if quote_api.route_supplement(r):   # R333: the extra-scenes credits (shown as their own line in the quote) are charged with the video and kept on the row, so they can be returned if no picture is made (R346: or no board of a split layout)
            out["supplement"] = quote_api.route_supplement(r)
            out["row"]["edit_supplement"] = int(out["supplement"]) * plans.credit_scale(cfg)   # R361: LEDGER credits (whole app credits x the live scale, exactly what the charge took: quote_api.with_extra_scenes), the unit of the wallet's breakdown the return reads; at scale 1 it is the same number as before
        if quote_api.route_cutout(r):   # R360: the cut-out of the person is its own line; its credits are inside the supplement kept on the row (a split with no board returns both) and also kept apart (`edit_cutout`), so a cut-out that falls back to the plain panel returns just its own
            out["cutout_ref"] = quote_api.route_cutout(r)
            out["row"]["edit_cutout_mode"] = r.get("cutout")
            out["row"]["edit_cutout"] = quote_api.cutout_ledger(out["cutout_ref"], plans.credit_scale(cfg))   # ledger credits of the line (the unit of the wallet's breakdown), for the return
        if quote_api.route_dub(r):   # R365: the second voice is its own line, kept on the row (ledger credits) so it can be returned when the voice is not made
            out["dub_ref"] = quote_api.route_dub(r)
            out["row"]["edit_dub_language"] = (r.get("dub") or {}).get("language")
            out["row"]["edit_dub"] = quote_api.dub_ledger(out["dub_ref"], plans.credit_scale(cfg))
        if r.get("director"):
            out["row"]["edit_director"] = True
        out["price_class"] = price_floor.recording_class(r, cfg)   # R358: the own-audio class of the route (None unless the price table has a row for it), the same call the quote makes
        out["fields"] = edit_fields.price_key(choice, r)   # R364: binds the price to the person's explicit choice (the quote computes the same text)
        out.update(recording=True, auto=auto_length.for_recording(auto, r["length_s"]) if auto is not None else None)
    out["row"]["edit_route"] = json.loads(json.dumps(state), parse_float=Decimal)   # (R326: a cut carries `trim.target_s`, a float: DynamoDB takes Decimal only)
    if state.get("note"):
        out["row"]["rec_note"] = state["note"]
        out["note"] = state["note"]
    logger.info("EDIT_ROUTE route=%s why=%s note=%s seconds=%s", r["route"], r["why"], r["note"], r["length_s"])
    return out


def split_library_videos(user_id: str, options: Dict[str, Any], loc: str, defer: bool = False, opt_notes: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """`library_media` may name videos of the person's own library as well as photos (docs/MEDIA_VIDEOS_2026-11-28.md). The videos leave `library_media` and join `video_assets` as the clip
    ids that carry them (the clip record is kept while the library holds the video), so everything after this (plan caps, copy, planner, cost carrier) is the clip path: nothing is
    uploaded or analysed again. An id that is not a library item of this person stays where it is (the photo step answers 'no longer in your library'). None, or the 400 response.
    `defer` (R192: the request said `prepare_after_create`): a library video that is not prepared yet is NOT refused with 409; it goes to `options['prepare_media']` ({id, start, sound}) and
    the workflow prepares it after Create (prepare_media.py); the ready ones and the clips taken in Create stay in `video_assets` as ids and are brought by that step too."""
    picks = options.pop("library_media_opts", None) or {}   # (always removed: the engine's input never carries it)
    ids = options.get("library_media") or []
    if not ids:
        return None
    found = library.batch_get(user_id, ids)
    vids = [m for m in ids if m in found and library.is_video(found[m])]
    if not vids:
        return None
    for m in vids:   # R251: a transient video (a phone video of any length attached to this Create) starts its N days again
        if found[m].get("transient"):
            library_video_raw.touch_use(user_id, m, found[m])
        if opt_notes is not None and (n := upload_optimise.note_of(found[m])):   # R435: the phone sent a smaller copy of this one (support field `src_opt` of the video row; nothing else reads it)
            opt_notes.append(n)
    if vidup.retired():   # R227: a library video in Create IS the clip path
        return clips_retired_response(user_id, loc, "sf_launcher.split_library_videos")
    if os.environ.get("VIDUP_BUCKET", "") == "":
        return json_response(400, {"message": "video clips are not available yet"})
    clips, pending, understood = [], [], []
    cfg = plans.config() if defer else None
    for m in vids:
        if defer and understand_media.enabled(cfg) and understand.wants(found[m]):   # R251: a video longer than 20 s, stored as it is: the workflow understands it (a digest) and the producer picks its moments; a shorter one keeps the clip path below
            understood.append(understand_entry(found[m], m, picks))   # the video's capture time (R296: and where it came from: a container's is UTC) (from the library item) lets the story place its moments among dated photos   # `hear`: keep the video's own sound (a bare id: yes); start and sound are what the clip path would use if the digest is not available
            continue
        if library_video_raw.is_raw(found[m]):   # a video stored as it is: the clip made from it (prepared in Create, cached by hash + start + sound) is found, never made here
            pick = picks.get(m) or {}
            tag = vidup.lib_tag(str(found[m].get("hash") or ""), pick.get("start", 0.0), bool(pick.get("sound")) and bool(found[m].get("aud")))
            cid = vidup.find_by_hash(user_id, tag) if found[m].get("hash") else None
            rec = vidup.get_record(user_id, cid) if cid else None
            if not vidup.usable(rec) and defer and found[m].get("hash"):
                pending.append({"id": m, "start": pick.get("start", 0.0), "sound": bool(pick.get("sound"))})
                continue
            if not vidup.usable(rec):
                busy = bool(rec and rec.get("status") in (vidup.PENDING, vidup.ANALYSING))
                return json_response(409, {"code": "video_preparing" if busy else "video_not_prepared", "library_id": m, "message": i18n.t("library.video.preparing" if busy else "library.video.not_prepared", loc)})
            clips.append(cid)
            continue
        clip = found[m].get("clip")
        if not isinstance(clip, str) or not vidup.ID_RE.match(clip):
            return json_response(400, {"code": "clip_not_ready", "message": i18n.t("vidup.not_ready", loc)})
        clips.append(clip)
    merged = list(dict.fromkeys(list(options.get("video_assets") or []) + clips))
    if len(merged) + len(pending) + len(understood) > vidup.MAX_IDS_PER_VIDEO:
        return too_many_clips_response(loc)
    if pending or understood:   # the workflow prepares / understands these after Create; a clip taken in Create must still be ready now, as it always had to be
        if any(not vidup.usable(vidup.get_record(user_id, c)) for c in merged):
            return json_response(400, {"code": "clip_not_ready", "message": i18n.t("vidup.not_ready", loc)})
        if pending:
            options["prepare_media"] = pending
        if understood:
            options["understand_media"] = understood
    if merged:
        options["video_assets"] = merged
    rest = [m for m in ids if m not in vids]
    if rest:
        options["library_media"] = rest
    else:
        options.pop("library_media", None)
    return None


def all_uploaded(user_id: str, ids) -> bool:
    """True when every photo id really is in this user's own uploads folder (a HEAD each, in parallel)."""
    def head(mid: str) -> None:
        _s3.head_object(Bucket=os.environ["ASSETS_BUCKET"], Key=upload_key(user_id, mid))
    try:
        fanout.run(head, ids)   # 300 photos: a second or two instead of ten
    except ClientError:
        return False
    return True


class PhotosNotReady(Exception):
    """A photo of the request is not there (not uploaded, or no longer in the library); `key` is the i18n key of what the person is told."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def bring_photos(user_id: str, video_id: str, options: Dict[str, Any]) -> List[str]:
    """R255: gives THIS video its own copy of every photo it is made from, under an id that belongs to it alone (common/photo_ids.video_media_id), then points `options['media']` and
    `options['media_meta']` at those ids. Phone uploads (`media`) are COPIED to the video's ids and the shared original is deleted once the video has started (`drop_originals`: no longer kept than
    before); library photos (`library_media`) are copied from the library and given their capture time and place name (the library keeps only names, never
    coordinates). Why: both used to be ONE key per (person, photo) shared by every video that used it, and the first plan step to run deleted it under the others (30 Nov: a 5-minute
    video lost all its photos to a second video made 70 s later; docs/LOST_PHOTOS_AND_LENGTH_FAILURE_2026-11-30.md). Raises PhotosNotReady (nothing is changed: the originals stay where they
    were) or ClientError (storage trouble). Returns the phone uploads whose originals are to be dropped once the video has started (`drop_originals`)."""
    no_meta = bool(options.pop("no_media_meta", False))   # R351: the account has not agreed to the use of photo time and place
    phone = list(options.get("media") or [])
    lib = list(options.pop("library_media", None) or [])
    if not phone and not lib:
        return []
    found = library.batch_get(user_id, lib) if lib else {}
    if len(found) != len(lib):
        raise PhotosNotReady("create.photo_missing")
    meta_in = dict(options.get("media_meta") or {})
    mine = {m: video_media_id(video_id, m) for m in phone + lib}
    assets = os.environ["ASSETS_BUCKET"]

    def copy(mid: str) -> None:
        if mid in found:
            src = {"Bucket": os.environ["MEDIA_BUCKET"], "Key": library.orig_key(user_id, mid)}
        else:
            src = {"Bucket": assets, "Key": upload_key(user_id, mid)}
        _s3.copy_object(CopySource=src, Bucket=assets, Key=upload_key(user_id, mine[mid]), ContentType="image/jpeg", MetadataDirective="REPLACE")

    def copy_or_none(mid: str) -> Optional[str]:
        try:
            copy(mid)
            return None
        except ClientError as e:
            if mid not in found and e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound", "AccessDenied", "403"):   # the app's upload never finished (or another video took it)
                return "create.photo_unfinished"
            raise
    problems = [p for p in fanout.run(copy_or_none, phone + lib) if p]   # R230: 16 at a time
    if problems:
        for m in phone + lib:   # best effort: nothing half-made stays behind
            try:
                _s3.delete_object(Bucket=assets, Key=upload_key(user_id, mine[m]))
            except ClientError:
                pass
        raise PhotosNotReady(problems[0])
    meta: Dict[str, Any] = {} if no_meta else {mine[m]: v for m, v in meta_in.items() if m in mine}
    for mid in lib:
        it = found[mid]
        row = {} if no_meta else {k: v for k, v in (("taken", it.get("taken")), ("where", it.get("pl"))) if v}
        if row:
            meta[mine[mid]] = row
    options["media"] = [mine[m] for m in phone + lib]
    options.pop("media_meta", None)
    if meta:
        options["media_meta"] = meta
    return phone


def _bring_backdrop(user_id: str, video_id: str, options: Dict[str, Any]) -> List[str]:
    """R485 (docs/BACKGROUND_PICKER_R485.md, common/stage_background.bring): the copy of a creator's own background picture, with this function's storage."""
    from common import stage_background
    assets = os.environ["ASSETS_BUCKET"]

    def copy(source: str, mid: str, mine: str) -> None:
        src = {"Bucket": os.environ["MEDIA_BUCKET"], "Key": library.orig_key(user_id, mid)} if source == "library" else {"Bucket": assets, "Key": upload_key(user_id, mid)}
        _s3.copy_object(CopySource=src, Bucket=assets, Key=upload_key(user_id, mine), ContentType="image/jpeg", MetadataDirective="REPLACE")
    return stage_background.bring(options, user_id, video_id, copy=copy, library_item=lambda mid: library.batch_get(user_id, [mid]).get(mid))


def drop_originals(user_id: str, video_id: str, ids: List[str]) -> None:
    """The shared uploads of a video that has started: its own copies are the photos now, and the originals (with their metadata) are not kept a day longer than before. Called only after
    the workflow started (a Create that fails after the copies, for credits or a price change, leaves the originals for the person's next try). Best effort: the 2-day lifecycle rule is the net."""
    def drop(mid: str) -> None:
        try:
            _s3.delete_object(Bucket=os.environ["ASSETS_BUCKET"], Key=upload_key(user_id, mid))
        except ClientError:
            logger.warning("PHOTO_ORIGINAL_NOT_DELETED video=%s", video_id)
    try:
        fanout.run(drop, ids)
    except Exception:   # noqa: BLE001
        logger.warning("PHOTO_ORIGINALS_NOT_DROPPED video=%s", video_id)


def r_taken_known(recs: List[Dict[str, Any]]) -> bool:
    """True when every clip that came from My media already has a capture time."""
    return all(r.get("taken") for r in recs if r.get("src_lib"))


def bring_video_clips(user_id: str, video_id: str, options: Dict[str, Any], loc: str, prompt: str = "") -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """(an error response or None, the cost fields for the video record). Every id must be a READY clip of THIS account; its normalised copy (and sound, when it is used) is copied
    into the video's own assets, so the engine reads only its own bucket. `options['video_assets']` becomes what the planner is given (ids V1.., size, length, description). The
    clips' analysis cost (c_vidup) is charged to the first video that uses each clip."""
    if options.get("prepare_media") or options.get("understand_media"):   # R192: the clips are brought by the workflow's PrepareMedia step, after the library videos are prepared (prepare_media.py); R251: also when long videos are still to be understood (their fallbacks join the prepare step)
        return None, {}
    ids = options.pop("video_assets", None) or []
    if not ids:
        return None, {}
    recs = []
    for cid, rec in zip(ids, fanout.run(lambda c: vidup.get_record(user_id, c), ids)):   # R243: up to 500 records read 16 at a time (one after another about 3 s at 500: the launcher's 10 s)
        if not vidup.usable(rec):
            return json_response(400, {"code": "clip_not_ready", "message": i18n.t("vidup.not_ready", loc)}), {}
        recs.append({**rec, "clip_id": cid})
    pfx = f"generation/v2/{video_id}/assets/"
    usd = 0.0
    lib_ids = [r["src_lib"] for r in recs if r.get("src_lib")]
    if lib_ids and not r_taken_known(recs):   # R296: a clip cut from a video of My media has no capture time of its own (the cut has the cut's time): it gets the library's (docs/TIMELINE_AND_REPEATS_2026-11-30.md)
        try:
            rows = library.batch_get(user_id, list(dict.fromkeys(lib_ids)))
            for r in recs:
                row = rows.get(r.get("src_lib")) if r.get("src_lib") else None
                if row and row.get("taken") and not r.get("taken"):
                    r["taken"] = str(row["taken"])[:19]
                    for k_rec, k_row in (("tsrc", "tsrc"), ("tz", "tz")):
                        if row.get(k_row):
                            r[k_rec] = row[k_row]
        except Exception:   # noqa: BLE001 - the capture time is never worth a failed video
            logger.warning("CLIP_LIBRARY_TIME_NOT_READ video=%s", video_id)

    def copy_clip(item) -> None:
        n, rec = item
        src = os.environ["MEDIA_BUCKET"] if rec.get("src") == "media" and os.environ.get("MEDIA_BUCKET") else os.environ["VIDUP_BUCKET"]   # a clip kept in My media is read from the library copy
        _s3.copy_object(CopySource={"Bucket": src, "Key": rec["mezz_key"]}, Bucket=os.environ["ASSETS_BUCKET"], Key=f"{pfx}uclip_V{n}.mp4", ContentType="video/mp4", MetadataDirective="REPLACE")
        rec["asset_key"] = f"{pfx}uclip_V{n}.mp4"
        if rec.get("audio_used") and rec.get("audio_key"):
            _s3.copy_object(CopySource={"Bucket": src, "Key": rec["audio_key"]}, Bucket=os.environ["ASSETS_BUCKET"], Key=f"{pfx}uclip_V{n}.m4a", ContentType="audio/mp4", MetadataDirective="REPLACE")
            rec["asset_audio_key"] = f"{pfx}uclip_V{n}.m4a"
    try:
        fanout.run(copy_clip, list(enumerate(recs, start=1)))   # R230: many clips are copied in parallel (the launcher's 10 s)
    except ClientError:
        logger.exception("could not copy video clips")
        return json_response(400, {"code": "clip_not_ready", "message": i18n.t("vidup.not_ready", loc)}), {}
    claimed = fanout.run(lambda r: vidup.claim_cost(user_id, r["clip_id"], video_id), recs)   # each claim is one conditional write on its own clip: the cost goes to the first video that uses the clip (16 at a time, R243)
    for rec, won in zip(recs, claimed):
        if won:
            usd += vidup.clip_cost(rec)
    options["video_assets"] = vidup.assets_for_plan(recs, prompt)   # R380: the clip transcripts are corrected against the typed request here (the earliest step where clip and request meet)
    vidup.spill_assets(options, f"{pfx}video_assets.json", lambda key, text: _s3.put_object(Bucket=os.environ["ASSETS_BUCKET"], Key=key, Body=text.encode("utf-8"), ContentType="application/json"))   # many clips: the planner's data waits in S3 (workflow input and stored request stay small)
    return None, {"c_vidup": Decimal(str(round(usd, 6))), "vidup_ids": ids, "cost_usd": Decimal(str(round(usd, 6)))}


def deck_suggested_minutes(user_id: str, deck_id: str) -> Optional[float]:
    """R283: the length the deck's own rule suggests (`deck_limits.auto_minutes`), for a READY deck of this person; None when decks are off, the deck is not theirs, not ready or unreadable. Never raises."""
    if os.environ.get("DECKS_ENABLED") != "1":
        return None
    try:
        st = json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=deck_limits.status_key(user_id, deck_id))["Body"].read())
        return deck_limits.auto_minutes(int(st.get("slides") or 1), st.get("roles")) if st.get("status") == "ready" else None
    except Exception:   # noqa: BLE001 - a quote never fails for a deck
        return None


def deck_language(user_id: str, deck_id: str) -> Optional[str]:
    """R394: the language of a READY deck's own words by the free word-count heuristic (the same sample the planner reads: titles and first blocks of the first six slides); None when decks
    are off, the deck is not this person's, unreadable or the heuristic is unsure. Never raises. Used only to tell the person that the narration will differ from their slides."""
    if os.environ.get("DECKS_ENABLED") != "1":
        return None
    try:
        from engine import deckio, narration_language
        deck = json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=deckio.deck_dir(user_id, deck_id) + "deck.json")["Body"].read().decode("utf-8"))
        sample = " ".join(str(s.get("title") or "")[:80] + " " + " ".join(str(b.get("t") or "") for b in (s.get("blocks") or [])[:3]) for s in deck["slides"][:6])[:3000]
        return narration_language.material_language(sample)
    except Exception:   # noqa: BLE001 - a quote never fails for a note
        return None


def _doc_error(code: str, key: str, loc: str, status: int = 400) -> Dict[str, Any]:
    return json_response(status, {"code": code, "message": i18n.t(key, loc, max_mb=deck_limits.MAX_MB, max_slides=deck_limits.MAX_SLIDES, doc_mb=deck_limits.DOC_MAX_MB, doc_pages=deck_limits.DOC_MAX_PAGES)})


def resolve_documents(user_id: str, options: Dict[str, Any], prompt: str, loc: str) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """R408 (docs/REFERENCE_DOCUMENTS_R404.md): the role and the mode of every attached document, from what the converter read (status.json of the person's own prefix). Used by Create and by the quote:
    the SAME function, so the price they compute is the same. (resolved list, the 400/404/409 response or None). A deck becomes today's `options["deck"]` (its own price, length and checks stay as they were);
    a reference document stays in `options["documents"]` as [{id, mode}] for the planner. A document never blocks photos (only a deck does)."""
    entries = options.pop("documents", None)
    if not entries:
        return [], None
    if os.environ.get("DECKS_ENABLED") != "1":
        return [], json_response(404, {"code": "unavailable", "message": i18n.t("deck.unavailable", loc)})
    resolved: List[Dict[str, Any]] = []
    for e in entries:
        try:
            st = json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=deck_limits.status_key(user_id, e["id"]))["Body"].read())
        except Exception:   # noqa: BLE001 - not there, not theirs, unreadable: the same plain answer
            st = None
        try:
            resolved.append(documents.resolve(e, st, prompt))
        except documents.DocumentError as x:
            return [], _doc_error(x.code, x.key, loc, 409 if x.code == "deck_not_ready" else 400)
    decks = [r for r in resolved if r["role"] == "deck"]
    refs = [r for r in resolved if r["role"] == "reference"]
    if decks:
        if options.get("media") or options.get("library_media") or options.get("video_assets"):
            return [], json_response(400, {"message": i18n.t("deck.with_photos", loc)})
        options["deck"] = decks[0]["id"]
    if refs:
        options["documents"] = [{"id": r["id"], "mode": r["mode"], **({"kind": "web", "site": r["source"]["site"]} if r.get("source") else {})} for r in refs]   # R475: a web page carries its kind and site name (never the address or the title: those stay in the person's own files and video row)
    return resolved, None


def script_decision(user_id: str, prompt: str, answer: Any, doc_resolved: List[Dict[str, Any]], cfg: Dict[str, Any], language: Any = None) -> Any:
    """Slice 7 (docs/SCRIPT_MODE.md, knob `script_mode_on`): the script mode of this request, decided by the ONE function the review, the quote and Create share
    (common/script_mode.decide). The words of a document marked Script (or answered As written) are read from the person's own prefix here; a text that cannot be read is
    "no_text" (the video is then made as today, and the record says why). Never raises: on any trouble it is today's video."""
    from common import script_mode
    try:
        if not script_mode.enabled(cfg):
            return script_mode.Decision(reason="knob_off")
        doc_text = None
        refs = [d for d in doc_resolved if d.get("role") == "reference" and not d.get("source")]
        if refs and (answer == "as_written" or refs[0].get("mode") == "verbatim"):
            try:
                doc_text = documents.load_text(lambda k: _s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=k)["Body"].read(), user_id, refs[0]["id"])
            except Exception:   # noqa: BLE001 - expired or unreadable: decided as "no text"
                logger.warning("SCRIPT_MODE_DOC_UNREADABLE")
        reading = None
        try:   # R559 (knob `brief_reader_on`): the brief reader splits the request: the narration is the creator's own text only, the instructions around it are never spoken (the review's reading is reused: one payment)
            from common import brief_reader
            reading = brief_reader.get_or_read(user_id, prompt, cfg)
        except Exception:   # noqa: BLE001
            logger.exception("BRIEF_READER_FAILED_IN_DECISION")
        d = script_mode.decide(prompt, form=answer, documents=doc_resolved, document_text=doc_text, language=language, on=True, reading=reading)
        d.reader_usd = float(getattr(reading, "cost_usd", 0.0) or 0.0) if reading is not None else 0.0
        logger.info("SCRIPT_MODE mode=%s source=%s from=%s words=%s seconds=%s too_long=%s reason=%s", d.mode, d.source, d.text_from, d.words, d.seconds, d.too_long, d.reason)   # counts only, never the words
        return d
    except Exception:   # noqa: BLE001
        logger.exception("SCRIPT_MODE_DECIDE_FAILED")
        return script_mode.Decision(reason="failed")


def script_too_long(d: Any, loc: str) -> Dict[str, Any]:
    """The 400 of a text declared as written that is longer than the longest video: nothing is started or charged, and nothing is cut (owner decision: the text is never cut to a length)."""
    from common import script_mode
    return json_response(400, {"code": "script_too_long", "message": i18n.t("create.script_too_long", loc, minutes=max(1, int(math.ceil(d.minutes))), max=f"{script_mode.MAX_MINUTES:g}"),
                               "minutes": d.minutes, "max_minutes": script_mode.MAX_MINUTES})


def document_safety(user_id: str, resolved: List[Dict[str, Any]], prompt: str, lang: str) -> Tuple[Optional[Dict[str, Any]], float]:
    """R408: the safety gate on the words of an attached reference document (the whole text when short, else eight samples), before any charge. (the 400 response or None, the check's USD).
    The text is read from the person's own prefix and never logged or stored here; a stop is recorded with the person's own request text like any other."""
    if not safety.enabled():
        return None, 0.0
    cost = 0.0
    for r in resolved:
        if r["role"] != "reference":
            continue
        try:
            text = documents.load_text(lambda k: _s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=k)["Body"].read(), user_id, r["id"])
        except Exception:   # noqa: BLE001 - an unreadable text is reported by the planner step; the gate has nothing to read
            continue
        chk = intake.check(documents.safety_sample(documents.fence_clean(text)), options={}, attempts=1, scope="safety")
        cost += chk.cost_usd
        _gate_guard["usd"] += float(getattr(chk, "guard_usd", 0.0) or 0.0)
        if chk.block:
            return json_response(400, intake.stop(user_id, chk, prompt, lang)), cost
    return None, cost


def check_deck(user_id: str, options: Dict[str, Any], loc: str) -> Optional[Dict[str, Any]]:
    """None when the deck is ready and the length is set (the deck's suggested length unless the person chose one); else the 400 response. Only a deck under the
    caller's own prefix can be found, so another user's id is simply 'missing'."""
    if os.environ.get("DECKS_ENABLED") != "1":
        return json_response(404, {"code": "unavailable", "message": i18n.t("deck.unavailable", loc)})
    try:
        st = json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=deck_limits.status_key(user_id, options["deck"]))["Body"].read())
    except ClientError:
        return json_response(400, {"code": "deck_missing", "message": i18n.t("deck.missing", loc)})
    if st.get("status") == "failed":
        code = st.get("code") if st.get("code") in deck_limits.ERROR_CODES else "deck_corrupt"
        return json_response(400, {"code": code, "message": i18n.t(f"deck.err.{code}", loc, max_mb=deck_limits.MAX_MB, max_slides=deck_limits.MAX_SLIDES)})
    if st.get("status") != "ready":
        return json_response(409, {"code": "deck_not_ready", "message": i18n.t("deck.not_ready", loc)})
    if not options.get("target_minutes"):
        options["target_minutes"] = deck_limits.auto_minutes(int(st.get("slides") or 1), st.get("roles"))
    options["locale"] = loc
    return None


def video_id_for(user_id: str, body: Dict[str, Any]) -> Tuple[str, bool]:
    """Deterministic id when the client sends `client_request_id` (double-click safe)."""
    crid = body.get("client_request_id")
    if isinstance(crid, str) and 8 <= len(crid) <= 64:
        return str(uuid.uuid5(_NAMESPACE, f"{user_id}:{crid}")), True
    return str(uuid.uuid4()), False


def client_fields(event: Dict[str, Any]) -> Dict[str, Any]:
    """R257: which app made the request, from the headers every app sends (`X-Platform`, `X-App-Version`): written on the video row as `client` ("android 479408") and logged, so a report can be matched to a build.
    Only short plain tokens are kept; nothing else of the headers is read. {} when the app says nothing (a browser)."""
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}

    def token(name: str, n: int) -> str:
        v = str(headers.get(name) or "").strip()[:n]
        return v if v and all(ch.isalnum() or ch in "._-+" for ch in v) else ""
    platform, version = token("x-platform", 12).lower(), token("x-app-version", 24)
    if not (platform or version):
        return {}
    client = f"{platform or '?'} {version}".strip()
    logger.info("CREATE_CLIENT client=%s", client)
    return {"client": client}


def request_timezone(event: Dict[str, Any]) -> Optional[str]:
    """The user's IANA timezone (X-Timezone), only to decide where their local day ends for the daily free credits."""
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    tz = str(headers.get("x-timezone") or "").strip()
    return tz if 1 <= len(tz) <= 40 and all(ch.isalnum() or ch in "/_+-" for ch in tz) else None


def _register_intent(user_id: str, prompt: str, video_id: str, usage_day: str, *, idempotent: bool, credits: int = 0, charge: Any = None, resolution: Optional[str] = None,
                     request: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, Any]] = None) -> None:
    item = {
        "video_id": video_id,
        "user_id": user_id,
        "prompt": prompt,
        "prompt_preview": recovery.preview_of(prompt),   # what the card shows while there is no title yet (or ever: a plan that failed): the first words of the person's own request
        "status": "STARTED_PROCESSING",
        "usage_day": usage_day,
        "credits_charged": credits,
        "charge": json.dumps(charge or []),  # exactly which buckets were charged, so a failure refunds exactly those
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **(extra or {}),   # plans: which plan made it and how many of its credits were free ones (the free-usage reports read these)
    }
    if format_options.credits_multiplier(resolution) != 1:   # a 4K video: the record says why it cost more (the multiplier; other videos are recorded exactly as before)
        item.update({"resolution": resolution, "credits_multiplier": format_options.credits_multiplier(resolution)})
    if request is not None:   # what the workflow is started with, so "Try again" can run THIS video again (docs/CREATE_API.md, lambdas/video_retry.py); R353: also the only place the text and coordinates live (not in the execution input)
        item.update(exec_input.request_attrs(request))
        if request["options"].get("deck"):
            item["deck"] = True   # a presentation is used up when the video starts: its video cannot be retried
    kwargs: Dict[str, Any] = {"Item": item}
    if idempotent:
        kwargs["ConditionExpression"] = "attribute_not_exists(video_id)"
    _dynamodb.Table(os.environ.get("VIDEOS_TABLE", "Videos")).put_item(**kwargs)


def _start_brief_reading(user_id: str, prompt: str, cfg: Dict[str, Any]) -> Any:
    try:
        from common import brief_reading
        return brief_reading.start(user_id, prompt, cfg, at_create=True)
    except Exception:   # noqa: BLE001 - a reading can never stop a Create
        logger.exception("BRIEF_READING_START_FAILED")
        return None


def _settle_brief_reading(pending: Any, prompt: str, options: Dict[str, Any]) -> float:
    """Waits for the reading (at most its timeout), binds it for this request and writes it into the request for the plan step. -> its cost in USD (0.0: none was made)."""
    if pending is None:
        return 0.0
    try:
        from common import brief_reading
        r = brief_reading.settle(pending, prompt)
        if r is None:
            return 0.0
        options["brief_reading"] = r.packed()
        return float(r.cost_usd or 0.0)
    except Exception:   # noqa: BLE001
        logger.exception("BRIEF_READING_SETTLE_FAILED")
        return 0.0


def safety_gate(user_id: str, prompt: str, brief: Dict[str, Any], options: Dict[str, Any], locale: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return gate_and_look(user_id, prompt, brief, options, locale)[0]


def gate_and_look(user_id: str, prompt: str, brief: Dict[str, Any], options: Dict[str, Any], locale: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], float]:
    """(the response that stops the request or None, the check's reading of a look wish or None, what the check cost in USD: the video's `c_intake`). The check is the safety-only prompt plus the look reading (intake scope "safety_look"). None to go on; else the response: 429 `paused` for a paused or held account, 400 `blocked` (recorded) for a request that must be stopped.
    One attempt with a 4 s timeout, then the deterministic screen (no retry here: the function has a 10 s budget and a clear prompt must never wait on this)."""
    if not safety.enabled():
        return None, None, 0.0
    lang = locale or safety.guess_language(prompt, options.get("language"))   # the app's language (X-Locale) when it sends one, else the language of the request
    stopped = intake.paused(user_id, lang)
    if stopped:
        return json_response(429, stopped, {"Retry-After": str(stopped["retry_after"])}), None, 0.0
    chk = intake.check(prompt + " " + intake.brief_text(brief) if brief else prompt, options={}, attempts=1, scope="safety_look")
    _gate_guard["usd"] += float(getattr(chk, "guard_usd", 0.0) or 0.0)
    if chk.block:
        return json_response(400, intake.stop(user_id, chk, prompt, lang)), None, chk.cost_usd
    if chk.source == "model":   # R314: the typed edit intent of the request, read by the same call (None: nothing about editing); kept for `settle_edit_route`
        _gate_edit.update(read=True, edit=chk.edit)
    return None, chk.look, chk.cost_usd


def look_note(prompt: str, options: Dict[str, Any], loc: str, read: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`note` (and `look`) for the 202 answer when a look the person asked for was adapted (docs/CREATE_API.md "Looks"): the video is made in the closest look this
    stage has, never refused. Empty when nothing was asked. Reads the words, the `style` option and the server switches; no model call of its own."""
    try:
        r = looks.resolve(prompt, options.get("style"), loc, model=read, presenter=options.get("presenter"), media_count=len(options.get("media") or []) + len(options.get("library_media") or []), deck=bool(options.get("deck")))
    except Exception:   # a note must never stop a video
        logger.exception("look note failed")
        return {}
    out = {"look": {"style": r["style"], "asked": r["asked"], "adapted": r["adapted"], "presenter": r["presenter"]}, **({"note": r["note"]} if r["note"] else {})} if r["asked"] else {}
    try:   # a CHOSEN look (`look`, `cast`, `extras`): what the video gets and, when it had to be adapted, why; its fields are added to `look` and its note wins
        out = look_choice.merge(out, look_choice.answer(options, loc, media_count=len(options.get("media") or []) + len(options.get("library_media") or []), deck=bool(options.get("deck"))))
    except Exception:
        logger.exception("look choice note failed")
    return out


def pay_rules_row(grace_req: Optional[bool], credits: int, price_row: Dict[str, Any], facts: Any, minutes: float, resolution: Optional[str], cfg: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """R264: the row fields of the pay rules the person was shown and the grace window. ({}, None) for a request without `grace` (every released app: the row is exactly what it was). With `grace` (true or false):
    `pay_rules: "v3"` (staged cancel applies when the knob says so), `price_parts` (what staged cancel and the receipt split the charge by: always there on a v3 row), `price_sources` (credits of each long source, so a
    dropped one can be returned) and, for `grace: true` while the knob `grace_seconds` is above 0, the window itself (`grace {state counting, until, ...}`, stored once)."""
    if grace_req is None:
        return {}, None
    row: Dict[str, Any] = {"pay_rules": grace_mod.PAY_RULES, "price_parts": price_row.get("price_parts") or f"video={int(credits)}"}
    try:   # the credits of each long source (a source dropped by the engine returns its own line, common/stage_cancel.py return_dropped)
        if price_facts_has_sources(facts):
            res = quote_api.price_of(minutes, resolution, facts, cfg)
            factor = int(res["scale"]) / 10.0
            free_s = float(cfg.get("source_free_seconds", 20))
            longs = [v for v in facts.videos if float(v["source_s"]) > free_s + 1e-6]
            amounts = {str(v["id"]): round(float(x["units"]) * factor, 4) for v, x in zip(longs, res["breakdown"].get("sources") or [])}
            if amounts and len(amounts) <= 60:
                row["price_sources"] = json.dumps(amounts, separators=(",", ":"))
    except Exception:   # noqa: BLE001 - a missing split only means a dropped source is not returned separately
        logger.exception("PRICE_SOURCES_NOT_STORED")
    window = grace_mod.initial(time.time(), cfg) if grace_req and os.environ.get("GRACE_WORKFLOW") == "1" else None   # a stack whose workflow has no grace states never opens a window it could not close
    if window:
        row["grace"] = window
    return row, window


def price_facts_has_sources(facts: Any) -> bool:
    return bool(facts is not None and getattr(facts, "videos", None))


def handler(event: Dict[str, Any], context: Any):
    if lv_credits.internal(event):   # R189: lv_quote_check / lv_reserve / lv_settle, invoked by the `lv` stack's API function (identity policy there); never from API Gateway
        return lv_credits.handle(event)
    if isinstance(event, dict) and event.get("prepare_media_step"):   # R192: the generate workflow's own steps (only Step Functions can invoke this function this way): prepare the library videos AFTER Create
        return prepare_media.handle(event, context)
    if isinstance(event, dict) and event.get("plan_retry_step"):   # R257: the workflow's own step after the backoff of a temporary Plan failure: the Plan step's input again, the photos given back (video_retry.plan_retry_input); only Step Functions invokes this function so
        return video_retry.plan_retry_input(event, context)
    if isinstance(event, dict) and event.get("grace_step"):   # R264: the workflow's own check of the grace window (common/grace.check_step); only Step Functions invokes this function so
        return grace_mod.check_step(event, context)
    if isinstance(event, dict) and event.get("edit_op"):   # R264: the editor's own calls (limits, quote, charge, refund of an edit: common/edit_pricing.py), invoked by the engine's editor functions, never from API Gateway
        from common import edit_pricing
        return edit_pricing.handle(event)
    if isinstance(event, dict) and (event.get("understand_step") or event.get("cut_step")):   # R251: the workflow's UNDERSTAND steps (before the plan) and CUT steps (after it), same rule: only Step Functions invokes this function so
        return understand_media.handle(event, context)
    resource, method = str((event or {}).get("resource") or ""), str((event or {}).get("httpMethod") or "").upper()
    if resource.endswith("/videos/quote"):   # R248: POST /users/{user_id}/videos/quote, one price before Create (lambdas/quote_api.py). Read only: it keeps working while new videos are paused
        made_from = _quote_from_video(event)   # W3.2 / W3.3: an offer made from a finished video
        if made_from is not None:
            return made_from
        return quote_api.handler(event, context)
    if not resource.endswith("/{video_id}/cancel") and method != "DELETE":   # the owner's emergency switch "stop all new videos" (common/ops_switches.py): generate and retry answer 503 `maintenance`; cancel and delete keep working; fails open
        stopped = ops_switches.maintenance(event)
        if stopped:
            return stopped
    if method not in ("GET", "DELETE") and not resource.endswith("/{video_id}/cancel"):   # R269: generate, retry and resume send the person's content to AI providers: they need the AI data consent (knob `ai_consent_required`, off by default; docs/AI_CONSENT_AND_REPORT_2026-11-30.md)
        held = ai_consent.refusal_for_event(event)
        if held:
            return held
    if resource.endswith("/{video_id}/retry"):   # POST /users/{user_id}/videos/{video_id}/retry: the same video again (lambdas/video_retry.py)
        return video_retry.retry_handler(event, context)
    if resource.endswith("/{video_id}/resume"):   # POST /users/{user_id}/videos/{video_id}/resume: the same video from where it stopped, no charge (docs/VIDEO_RECOVERY_2026-11-29.md)
        return video_retry.resume_handler(event, context)
    if resource.endswith("/{video_id}/draft") and method == "GET":   # GET /users/{user_id}/videos/{video_id}/draft: what "Edit and send again" opens Create with (R257, docs/NO_HARD_STOPS_2026-11-30.md); read only, so it keeps working while new videos are paused
        return video_retry.draft_handler(event, context)
    if resource.endswith("/{video_id}/cancel"):   # POST /users/{user_id}/videos/{video_id}/cancel: stop a video that is being made, credits back
        return video_retry.cancel_handler(event, context)
    if resource.endswith("/{video_id}") and method == "DELETE":   # DELETE /users/{user_id}/videos/{video_id}: remove a video (finished, failed, cancelled or rejected) and its files
        return video_retry.delete_handler(event, context)
    path_user_id = ((event or {}).get("pathParameters") or {}).get("user_id")
    auth_user_id = extract_cognito_sub(event)
    loc = i18n.pick_locale(event)

    if not auth_user_id:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user_id or path_user_id != auth_user_id:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    user_id = auth_user_id
    reuse_body = _reuse_body(event)
    if reuse_body is not None and isinstance(reuse_body.get("reuse"), dict):   # W3.2 (docs/MAKE_ANOTHER.md): the same finished video in another shape or language, from its stored plan (lambdas/video_reuse_api.py)
        import video_reuse_api
        return video_reuse_api.start_handler(event, user_id, reuse_body, loc, tz=request_timezone(event))
    if reuse_body is not None and isinstance(reuse_body.get("shorts"), dict):   # W3.3 (docs/CLIP_SHORTS.md): the ticked moments of a recording-led video, each made as its own short (lambdas/clip_shorts_api.py)
        import clip_shorts_api
        return clip_shorts_api.start_handler(event, user_id, reuse_body, loc, tz=request_timezone(event))

    followup = None
    tpl = None
    doc_default_prompt = False
    try:
        body = parse_body(event)
        body, tpl = templates.expand(body)   # R393: the template laid under the person's touched values, ONCE, by the same function the quote and the brief call (a bad or hidden template is a 400 here, before anything is read or charged)
        if body.get("from_video") is not None:   # R196: the one-tap SECOND video, the same idea in the other look; its prompt, length and shape come from the first video's stored request
            if not first_video.enabled():
                raise BadRequest("'from_video' is not available")
            body, followup = first_video.followup_body(user_id, body)
        if body.get("deck") is not None and not body.get("prompt"):   # a deck needs no description: the request only steers audience and tone
            body = {**body, "prompt": DEFAULT_DECK_PROMPT}
        elif (body.get("documents") or body.get("web_address")) and len(" ".join(str(body.get("prompt") or "").split())) < MIN_PROMPT_CHARS:   # R408: a document (script or notes) needs no description either: the words only steer
            body = {**body, "prompt": i18n.t("intake.default_web_prompt" if body.get("web_address") else "intake.default_doc_prompt", loc)}
            doc_default_prompt = True
        elif _has_own_media(body) and len(" ".join(str(body.get("prompt") or "").split())) < MIN_PROMPT_CHARS:   # photos or videos need no description (owner, 30 Nov 2026): Create works with media alone, the media is the brief
            body = {**body, "prompt": i18n.t("intake.default_media_prompt", loc)}
        prompt = validate_prompt(body)
        from common import lang_names as _ln
        _ln.use_config()   # 4 Dec 2026: the knobs narration_cjk_on and voice_longform_on of this request, before the language and voice are validated
        options = validate_options(body)
        if tpl:   # R393: the media slots before anything is priced (plain code, never a silent drop)
            templates.check_slots(tpl["id"], templates.counts_of(body))
        brief = intake.clean_brief(body.get("brief"))   # the answers to the clarifying questions: known keys, short strings, at most 2 KB
        try:
            grace_req = grace_mod.requested(body)   # R264: true = the 10 second window and the v3 cancel rules; false = "Don't wait next time" (same rules, no window); absent (every released app) = nothing changes
        except ValueError as e:
            raise BadRequest(str(e)) from e
    except templates.TemplateError as e:
        return json_response(400, e.body(loc))
    except (BadRequest, intake.Invalid) as e:
        if getattr(e, "code", "") == TOO_MANY_CLIPS["code"]:
            plans.log_clip_refusal("sf_launcher.validate_options", TOO_MANY_CLIPS["code"], user=user_id, status=400)
            return too_many_clips_response(loc, (getattr(getattr(e, "localized", None), "params", None) or {}).get("picked"))
        return json_response(400, {"message": i18n.error_text(e, loc)})
    except first_video.FollowupError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc)})

    sm_arn = os.environ.get("STATE_MACHINE_ARN")
    if not sm_arn:
        logger.error("STATE_MACHINE_ARN is not configured")
        return json_response(500, {"message": i18n.t("err.server_config", loc)})

    dictation_ids = options.pop("dictation_ids", None)   # not part of the video's options (nothing downstream reads them): only the cost is kept
    stt_extra: Dict[str, Any] = {}
    if dictation_ids:
        try:
            stt_seconds, stt_usd, dictation_ids = dictation.totals(user_id, dictation_ids)
        except ValueError:
            return json_response(400, {"message": "'dictation_ids' must be your own recent dictations"})
        stt_extra = {"c_stt": Decimal(str(round(stt_usd, 6))), "stt_seconds": Decimal(str(round(stt_seconds, 3))), "cost_usd": Decimal(str(round(stt_usd, 6))), "dictation_ids": dictation_ids}
    region = request_region(event)
    if region:
        options["region"] = region
    video_id, idempotent = video_id_for(user_id, body)
    usage_day = time.strftime("%Y-%m-%d", time.gmtime())

    # Idempotent replay: the same client_request_id returns the existing job without re-billing.
    if idempotent:
        existing = _dynamodb.Table(os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}).get("Item")
        if existing:
            # R205: a phone that lost the first answer (or was killed before it read it) asks again with the same id: it must learn the same thing the first answer said
            return json_response(202, {"message": "workflow already started", "video_id": video_id, **({"first_video": True} if existing.get("first_video") is True else {}), **grace_mod.card_fields(existing)})   # R264: the window is the one stored with the row: a replay sees what is left, never a restart

    # R248: what the price may depend on, read BEFORE the library videos and clips are turned into clip ids. v1 (default) charges by length alone: no read, nothing changes for a released app. v2 reads the
    # person's own library items and clip records (16 at a time) to know their durations; the token the quote gave is checked at the charge below.
    pcfg = plans.config()
    creative_brief.use(pcfg.get(creative_brief.KNOB) is True, model=pcfg.get(creative_brief.MODEL_KNOB) is True)   # slice 2 of docs/AI_FLOW_REDESIGN.md: the look note, the price class and the first-video look read the request's words through the brief's one reading (off: the old readers)
    from common import sound_choice as _sc   # slice 8 (docs/NARRATION_PACE.md): the knobs narration_off_on and pace_on for this request's brief
    _sc.use(pcfg)
    doc_resolved, bad_doc = resolve_documents(user_id, options, prompt, loc)   # R408: a deck becomes options["deck"], a reference stays in options["documents"]; nothing is charged for any refusal
    if bad_doc:
        return bad_doc
    if doc_default_prompt and any(r["role"] == "deck" for r in doc_resolved):
        prompt = DEFAULT_DECK_PROMPT   # the words were only our default: a presentation gets the presentation's default
    doc_ref, doc_key = documents.total_credits(doc_resolved, pcfg), documents.price_key(doc_resolved)   # R408: the pages after the first 10 (reference credits) and the part of the price fingerprint that binds role, mode and pages
    script = script_decision(user_id, prompt, options.pop("script_answer", None), doc_resolved, pcfg, options.get("language"))   # slice 7 (docs/SCRIPT_MODE.md): the SAME decision the review showed and the quote priced
    if script.mode == "creator_text" and script.too_long:
        return script_too_long(script, loc)   # never cut to fit: nothing started, nothing charged
    price_token = body.get("price_token")
    n_attach = len(options.get("media") or []) + len(options.get("library_media") or []) + len(options.get("video_assets") or [])
    price_facts = quote_api.collect_facts(user_id, options, None, pcfg) if quote_api.wants_facts(pcfg) else None
    gate = plan_gate.begin(user_id, event)   # (read once, here: R283 Auto needs the plan's longest video before the length is settled; the checks and the charge below use the same gate)
    auto, auto_facts = None, None
    if options.pop("auto_length", False):   # R283 Auto length: resolved ONCE, here, with the quote's own function and facts (the attachments as the person's records say, before library videos become clips); from here on `target_minutes` is a plain number
        auto_facts = price_facts or quote_api.collect_facts(user_id, options, None, pcfg)
        bal, unl = quote_api._balance(user_id, event, gate)
        auto = quote_api.resolve_auto(auto_facts, prompt, pcfg, options.get("resolution"), plan_max_minutes=quote_api.plan_max_minutes(gate), balance=bal, unlimited=unl,
                                      deck_minutes=deck_suggested_minutes(user_id, options["deck"]) if options.get("deck") else None, look=price_floor.class_for_request(prompt, options, pcfg))   # (R321: the same price class the quote used) a presentation: Auto is the deck's own length rule (deck_limits.auto_minutes), shortened to the plan and the balance; an explicit length in the request still wins
        if auto["reason"] in ("asked", "media", "deck"):   # nothing attached and nothing asked (or the knob is off): the length stays unset, so the server default (and the first-video rules) apply exactly as for a request without a length
            options["target_minutes"] = auto["minutes"]
    options.pop("script_mode", None)   # never from the body as given (the body's `script_mode` is the creator's answer, read above as `script_answer`)
    if script.fixed:   # slice 7: the creator's text is narrated as written: the video is as long as the text (the form's length does not apply), priced for that length; the plan step reads the text again and checks its fingerprint
        options["target_minutes"] = script.minutes
        if auto is not None:
            auto = quote_api.auto_length.for_script(auto, script.seconds)
        options["script_mode"] = script.option()
    elif script.reason in ("rewrite_asked", "no_text") and script.source:   # declared, but there is nothing to read as written (or the words also ask for a rewrite): the video is written for the creator and the record says why
        options["script_mode"] = {"mode": "ours", "reason": script.reason}

    if options.get("video_assets") and vidup.retired():   # R227: clip ids in the request (the checks of validate_options above keep their texts)
        return clips_retired_response(user_id, loc, "sf_launcher.video_assets")
    pre_split = {k: list(options.get(k) or []) for k in ("media", "library_media", "video_assets")}   # R314: the attachments as the request names them (the route of a recording-led request is decided from these, with the quote's own function)
    lib_asked, lib_picks = list(options.get("library_media") or []), dict(options.get("library_media_opts") or {})   # R257: what the person chose from My media, kept for "Edit and send again" (the videos leave `library_media` below)
    opt_notes: List[Dict[str, Any]] = []   # R435: which attached phone videos were sent as a smaller copy (support only)
    bad_lib = split_library_videos(user_id, options, loc, defer=prepare_media.wants(body), opt_notes=opt_notes)   # library videos become clips (before the gate: the check sees what they show, the plan counts them as clips)
    if bad_lib:
        plans.log_clip_refusal("sf_launcher.split_library_videos", _body_code(bad_lib), user=user_id, status=bad_lib.get("statusCode"))
        return bad_lib
    fv = first_video.decide(user_id, video_id, prompt, options, followup=followup)   # R196: a person's first video (or the one-tap second) gets its length, look and engine settings here; None = nothing changes

    # R305, the audit's prompt tap (common/prompt_tap.py): never from the body. Only when the knob `prompt_tap_on` is true AND this account is in `prompt_tap_users` (both default to nobody) the
    # requests this video sends to a model are recorded (7 days, in the video's own folder); the answer is set for every request, so a warm function never keeps the last one.
    options.pop("prompt_tap", None)
    from common import prompt_tap
    if prompt_tap.arm(prompt_tap.allowed(user_id, pcfg), user_id=user_id, phase="intake"):
        options["prompt_tap"] = True
    options.pop("ai", None)   # R308, never from the body: the AI quick-win knobs that are on (common/ai_knobs.py, plans knobs `ai_*`); a request without the field runs exactly as before
    from common import ai_knobs
    ai_on = ai_knobs.from_config(pcfg)
    if ai_on:
        options["ai"] = ai_on
    # Safety gate: before any charge, copy or duplicate claim. The same check as POST .../videos/brief, so skipping `brief` skips nothing.
    options.pop("edit_route", None)   # R314, never from the body: the route is decided below, from the request check's typed reading
    options.pop("edit", None)
    _gate_edit.clear()
    _gate_guard["usd"] = 0.0
    options.pop("brief_reading", None)   # slice 3 of docs/AI_FLOW_REDESIGN.md, never from the body: the request reading (common/brief_reading.py), written below for the plan step
    brief_pending = _start_brief_reading(user_id, prompt, pcfg)   # the reading kept by the review (no second payment), else ONE call beside the gate; None while the knob `creative_brief_model_on` is off
    gated, look_read, intake_usd = gate_and_look(user_id, prompt, brief, options, i18n.explicit_locale(event))
    if gated:
        return gated
    brief_usd = _settle_brief_reading(brief_pending, prompt, options) + float(getattr(script, "reader_usd", 0.0) or 0.0)   # (R559: plus the brief reader's call, when Create made it) bound for the readers below (look note, price class); its cost is the video's `c_brief`
    gated_doc, doc_usd = document_safety(user_id, doc_resolved, prompt, i18n.explicit_locale(event) or safety.guess_language(prompt, options.get("language")))   # R408
    if gated_doc:
        return gated_doc
    intake_usd += doc_usd
    if i18n.explicit_locale(event) and not options.get("locale"):   # R225: the app's language reaches the plan step: the video's language when the text alone cannot tell (engine/language.settle)
        options["locale"] = i18n.explicit_locale(event)
    noted = look_note(prompt, options, i18n.explicit_locale(event) or looks.guess_lang(prompt, options.get("language")), look_read)   # a look wish that was adapted is said, never refused (docs/CREATE_API.md "Looks")
    edit_row: Dict[str, Any] = {}
    edit_extra = 0
    edit_cutout_ref = 0
    edit_dub_ref = 0
    edit_fields_key = ""
    recording_led = False
    edit_price_class = None   # R358: the own-audio price class of a recording-led route (None unless the price table has a row)
    try:   # R314: a request that asks to keep the person's recording as the video (docs/RECORDING_LED_SLICE1_PLAN.md). Never a reason to stop a request: on any trouble it is today's video
        routed = settle_edit_route(user_id, prompt, options, pre_split, lib_picks, pcfg, price_facts or auto_facts, auto, bool(fv), prepare_media.wants(body))
        if routed:
            edit_row, recording_led, auto = routed["row"], routed["recording"], routed["auto"]
            edit_price_class = routed.get("price_class") if routed["recording"] else None
            edit_extra = int(routed.get("supplement") or 0) if routed["recording"] else 0   # R333
            edit_cutout_ref = int(routed.get("cutout_ref") or 0) if routed["recording"] else 0   # R360
            edit_dub_ref = int(routed.get("dub_ref") or 0) if routed["recording"] else 0   # R365
            edit_fields_key = str(routed.get("fields") or "") if routed["recording"] else ""   # R364
            if routed["recording"]:   # R337b: a recording-led video is the person's own recording, never a story look: the 202 answer carries no `look` and no look note (a "sketchboard" wish read as the whiteboard look said "not used for news and real events" about a split layout)
                noted = {k: v for k, v in noted.items() if k not in ("look", "note")}
            if routed["note"]:   # the one line about what was done differently (the 202 answer; the row keeps its key for the finished video)
                from common import edit_intent
                noted = {**noted, "note": edit_intent.note_text(routed["note"], i18n.explicit_locale(event) or looks.guess_lang(prompt, options.get("language")))}
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_ROUTE_FAILED")
        options.pop("edit_route", None)
    for k in edit_fields.KEYS:   # R364 (+ `dub`, R365): typed choices read above; whatever happened, they never reach the engine's input
        options.pop(k, None)
    if tpl:   # R393: the price binds to the template id and version, the touched names and the expanded settings (the quote computed the same text); no credit change
        edit_fields_key = templates.join_key(edit_fields_key, tpl["key"])
        try:
            tpl_notes = templates.notes(tpl, _gate_edit.get("edit"), i18n.explicit_locale(event) or looks.guess_lang(prompt, options.get("language")))
        except Exception:   # noqa: BLE001
            tpl_notes = []
        noted = {**noted, "template": {"id": tpl["id"], "version": tpl["version"], "touched": tpl["touched"], "notes": tpl_notes, "adaptation": "planned"}}
    if brief:
        options["brief"] = brief
    options.pop("timeline_off", None)   # never from the body: R296 decides it here (plans knob `timeline_order_on`, default on): False sends the old photo order and no enforcement to the plan step
    if not pcfg.get("timeline_order_on", True):
        options["timeline_off"] = True
    options.pop("auto_hold", None)   # never from the body: R278 decides it here (common/experimental.auto_hold): the experimental looks Auto may not pick unless the request asks for them
    hold = experimental.auto_hold(prompt, options, pcfg, look_read)
    price_look = edit_price_class if recording_led else price_floor.class_for_request(prompt, options, pcfg, look_read, first_video=bool(fv))   # (R314: a recording-led video is the person's recording, not a look: no look floor, as the quote prices it)   # R321: the price class of this request (None = today's price; always None while the knob price_floor is off)
    hold = price_floor.hold(price_look, options, pcfg, hold, first_video=bool(fv))   # R321: Auto is not offered a look with a floor that this request was not priced as
    if hold:
        options["auto_hold"] = hold

    explicit_length = (options.get("target_minutes") is not None and auto is None) or recording_led or script.fixed   # (slice 7: the text's own length cannot be shortened either: the plan's limit answers as for a chosen length)   # an Auto length is the server's choice: shortened to the plan, never refused (R314: a recording-led video is as long as the recording: it cannot be shortened, so the plan's limit answers as for a chosen length)
    if options.get("deck"):
        bad = check_deck(user_id, options, loc)
        if bad:
            return bad
    # The plan's limits (docs/PLANS.md): length, resolution, photos per video. Before any charge, copy or duplicate claim; nothing happens where plans are off.
    prepare_media.count_pending(options)   # the library videos still to prepare count as clips of the video for the plan's limit
    refused = plan_gate.check(gate, options, loc, explicit_length=explicit_length, default_minutes=float(os.environ.get("DEFAULT_TARGET_MINUTES", "3")))
    prepare_media.uncount_pending(options)
    if refused:
        return refused
    lazy_cut = prepare_media.select_reads(user_id, options, prompt, lib_picks, pcfg)   # R285 (only under media_analysis_mode lazy): many unread videos read a shortlist, after the plan gate has counted them all
    wm_asked = options.get("watermark") is not None
    bad_wm = apply_watermark(user_id, options, loc)
    if bad_wm:
        return bad_wm
    apply_brand(user_id, options, wm_asked)

    lib_videos = [{"id": m, **{k: v for k, v in (lib_picks.get(m) or {}).items() if k in ("start", "sound")}} for m in lib_asked if m not in set(options.get("library_media") or [])]   # R257: the library VIDEOS of the request (their picks), for the draft of "Edit and send again"
    library_ids = list(options.get("library_media") or [])   # kept for a retry: the video's own copies can be made again from the library (video_retry.restore_media)

    # The same request twice within two minutes (a double tap, text that reappeared after sending) is one video: the second returns the first, charges nothing.
    fingerprint = hashlib.sha1(json.dumps([prompt.lower(), {k: options[k] for k in sorted(options) if k not in ("region", "locale")}], sort_keys=True).encode("utf-8")).hexdigest()
    first = usage.claim_recent(user_id, fingerprint, video_id, window_s=int(os.environ.get("DUPLICATE_WINDOW_S", "120")))
    if first and first != video_id:
        logger.warning("duplicate request from %s returned the video already started (%s)", user_id, first)
        return json_response(202, {"message": "workflow already started", "video_id": first})

    drop_unconsented_meta(user_id, options)   # R351
    try:   # R255: after the duplicate claim (a double tap must still find the first request's photos, not an empty folder): the video gets ITS OWN copy of every photo
        phone_originals = bring_photos(user_id, video_id, options)
        if options.get("backdrop"):   # R485: a creator's own background picture is copied to the video like its photos (never raises: without it the video gets the automatic background and says so)
            phone_originals = list(phone_originals) + _bring_backdrop(user_id, video_id, options)
    except PhotosNotReady as e:
        usage.release_recent(user_id, fingerprint)
        return json_response(400, {"message": i18n.t(e.key, loc)})
    except ClientError:
        logger.exception("could not copy photos")
        usage.release_recent(user_id, fingerprint)
        return json_response(500, {"message": i18n.t("create.photo_prepare", loc)})

    bad_clip, vid_extra = bring_video_clips(user_id, video_id, options, loc, prompt)   # after the duplicate claim: the copies' keys name this video
    if bad_clip:
        plans.log_clip_refusal("sf_launcher.bring_video_clips", _body_code(bad_clip), user=user_id, status=bad_clip.get("statusCode"))
        usage.release_recent(user_id, fingerprint)
        return bad_clip
    if vid_extra:   # one cost_usd on the record: dictation + clips
        stt_extra = {**stt_extra, **{k: v for k, v in vid_extra.items() if k != "cost_usd"}, "cost_usd": Decimal(str(stt_extra.get("cost_usd", 0))) + vid_extra["cost_usd"]}

    if brief_usd > 0:   # slice 3: the request reading call's cost (R358: its own line, `c_brief`, in the margin report), part of the video's cost_usd like c_intake
        stt_extra = {**stt_extra, "c_brief": Decimal(str(round(brief_usd, 6))), "cost_usd": Decimal(str(stt_extra.get("cost_usd", 0))) + Decimal(str(round(brief_usd, 6)))}
    if intake_usd > 0:   # the request check's own cost (R182): c_intake, and part of the video's cost_usd like the dictation and the clips
        stt_extra = {**stt_extra, "c_intake": Decimal(str(round(intake_usd, 6))), "cost_usd": Decimal(str(stt_extra.get("cost_usd", 0))) + Decimal(str(round(intake_usd, 6)))}
        if _gate_guard["usd"] > 0:   # R523: the guardrail's share of c_intake (already inside it and inside cost_usd: NOT added again); the plan step adds the OUTPUT check to it
            stt_extra = {**stt_extra, "c_guard": Decimal(str(round(_gate_guard["usd"], 6)))}

    # There is one planner (v3, since R210): a `planner` in the request is ignored, and none is written. The person's flags row is read once for the switches below.
    flags = treatment_switch.flags_item(user_id)
    # The treatment (docs/ENGINE_V3_TREATMENT.md): the same rules. off is what no value means, so only "on" is written.
    treatment = treatment_switch.resolve(user_id, options.pop("treatment", None), flags=flags)
    if treatment != treatment_switch.DEFAULT:
        options["treatment"] = treatment
    if fv:   # R196: no treatment, whatever the stack default says; the row says it is a first video (the quality gate reads it)
        first_video.engine_options(options)
        stt_extra = {**stt_extra, **first_video.record(fv)}

    # Own media only (docs/OWN_MEDIA_ONLY.md): the request's value, else the person's default when media is attached. Only True is written; nothing changes for a video without it.
    own_only = own_media_only.resolve(options.pop("own_media_only", None), flags, bool(options.get("media") or options.get("library_media") or options.get("video_assets")))
    if own_only:
        options["own_media_only"] = True
        stt_extra = {**stt_extra, "own_media_only": True}

    if pcfg.get("speech_variant_lock") is True:   # R297: the knob (off by default) that gives a Spanish video ONE variant for every speaker; only True is written, so a video made without it is exactly as before
        options["variant_lock"] = True
    if pcfg.get("cartoon_layout") == "v2":   # R306: the knob (v1 by default) that gives NEW cartoon videos the layout table and the motion v2; only "v2" is written, so a video made without it is exactly as before
        options["cartoon_layout"] = "v2"

    # Quote, then charge exactly the quote: the length that is billed is the length that is made.
    minutes = options.get("target_minutes") or float(os.environ.get("DEFAULT_TARGET_MINUTES", "3"))
    options["target_minutes"] = minutes
    auto_row: Dict[str, Any] = {}
    if auto is not None:   # R283: both numbers stay on the video: what Auto recommended and what was made (a plan, the first-video rule or the balance can make them differ); never changed after the charge
        auto_row = {"auto_length": True, "auto_minutes_recommended": Decimal(str(auto["recommended_minutes"])), "auto_minutes_resolved": Decimal(str(minutes)), "auto_reason": auto["reason"],
                    **({"auto_capped_by": auto["capped_by"]} if auto["capped_by"] else {})}
    resolution = options.get("resolution")
    lf_voice = None if recording_led else quote_api.longform_voice(options, prompt, options.get("region"), pcfg, loc)   # 4 Dec 2026: the SAME rule as the quote (None while the knob voice_longform_on is off)
    lf_ref = quote_api.longform_ref(minutes, lf_voice, pcfg)
    try:   # R248: the price comes from common/pricing.py (v1: the wallet's rule x the ledger scale; v2: + sources and attachments); with the quote's `price_token` it is never higher than the quote
        from common import pictures_choice   # R521: the illustrations line, by the SAME function the quote calls (0 while the knob is off)
        pictures_ref = pictures_choice.illustration_ref(prompt, options, pcfg, gate.plan if gate is not None else None, unlimited=bool(gate is not None and gate.ent.get("unlimited")),
                                                        media=bool((price_facts and (price_facts.photos or price_facts.videos)) or any(options.get(k) for k in ("media", "library_media", "video_assets"))))
        credits, price_row = quote_api.price_for_create(user_id, minutes, resolution, price_facts, price_token, pcfg, look=price_look, extra_credits=edit_extra, cutout_ref=edit_cutout_ref, fields=templates.join_key(templates.join_key(edit_fields_key, script.price_key()), doc_key, motion_style.price_key(options), style_choice.price_key(options)), dub_ref=edit_dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)
    except quote_api.PriceChanged as e:
        usage.release_recent(user_id, fingerprint)
        return json_response(409, {"code": "price_changed", "message": i18n.t("plan.price_changed", loc, credits=e.credits), "credits": e.credits, "quoted": e.quoted, "reason": e.reason})
    price_row = {k: (Decimal(str(v)) if isinstance(v, float) else v) for k, v in price_row.items()}
    if pictures_ref > 0:   # R533: the illustrations line in LEDGER credits (never more than what is charged), kept on the row: the finished video returns its unused part (common/illustrations_refund.py)
        price_row["illus_line"] = min(int(credits), quote_api.dub_ledger(pictures_ref, plans.credit_scale(pcfg)))
    extras_usd = pricing.extras_cost_estimate_usd(n_attach, price_facts.source_seconds if price_facts else (), free_seconds=float(pcfg.get("source_free_seconds", 20))) if pcfg.get("cost_alarm_counts_extras", True) else 0.0
    if extras_usd > 0:   # the R199 alarm gives a video with attachments or sources room for what they cost (engine/costs.py `est_extra_usd`); a plain video has none and its thresholds do not move
        price_row.update({"est_extra_usd": Decimal(str(extras_usd)), "n_attach": n_attach})
    multiplier = format_options.credits_multiplier(resolution)
    v3_row, window = pay_rules_row(grace_req, credits, price_row, price_facts, minutes, resolution, pcfg)   # R264: only a request that says `grace` is stamped pay_rules v3 and gets the window
    movement = quote_api.ledger_movement(user_id, minutes, resolution, price_facts, pcfg, video_id=video_id, credits=credits, client_request_id=body.get("client_request_id") if idempotent else None, look=price_look, extra_credits=edit_extra, cutout_ref=edit_cutout_ref, fields=templates.join_key(templates.join_key(edit_fields_key, script.price_key()), doc_key, motion_style.price_key(options), style_choice.price_key(options)), dub_ref=edit_dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)   # R262: None while the ledger is off
    try:
        if gate is not None:
            charged, refused = plan_gate.charge(gate, user_id, credits, loc, tz=request_timezone(event), first_video=first_video.uses_first_budget(fv), web_first=bool(fv and fv["kind"] == "first"), movement=movement)
            if refused:
                usage.release_recent(user_id, fingerprint)
                return refused
        else:
            charged = wallet.charge(user_id, credits, tz=request_timezone(event), **({"movement": movement} if movement is not None else {}))
        if credits and not charged:  # nothing was taken: an unlimited (test/staff) account. Keep a ceiling and a trail in case its token is ever stolen.
            logger.warning("UNLIMITED_ACCOUNT_USE user=%s credits=%s minutes=%s", user_id, credits, minutes)
            usage.consume(f"unlimited:{user_id}", limit=int(os.environ.get("UNLIMITED_DAILY_VIDEOS", "50")))
    except usage.QuotaExceeded:
        usage.release_recent(user_id, fingerprint)
        return json_response(429, {"message": i18n.t("create.test_limit", loc)}, {"Retry-After": "3600"})
    except wallet.InsufficientCredits as e:
        usage.release_recent(user_id, fingerprint)
        return json_response(402, {"message": i18n.t("create.credits_needed", loc, needed=e.needed, balance=e.balance),
                                   "code": "insufficient_credits", "balance": e.balance, "needed": e.needed,
                                   **({"plan": gate.plan, "can_upgrade": plan_gate.plans.PURCHASES_LIVE} if gate is not None else {}),
                                   **({"resolution": resolution, "credits_multiplier": multiplier} if multiplier != 1 else {})})

    try:
        _register_intent(user_id, prompt, video_id, usage_day, idempotent=idempotent, credits=credits, charge=charged, resolution=resolution,
                         request={"options": options, "library_media": library_ids, **({"library_videos": lib_videos} if lib_videos else {})},
                         extra={**plan_gate.record(gate, credits), **stt_extra, **price_row, **v3_row, **auto_row, **prepare_media.row_fields(options), **upload_optimise.row_fields(opt_notes), **({"lazy_unread": lazy_cut} if lazy_cut else {}), **edit_row, **templates.row_fields(tpl), **({"documents_used": [{k: d[k] for k in ("id", "role", "mode", "pages", "words")} | ({"source": d["source"]} if d.get("source") else {}) for d in doc_resolved]} if doc_resolved else {}), **client_fields(event)})
        resp = _sfn.start_execution(
            stateMachineArn=sm_arn,
            name=video_id,  # one execution per video; duplicate starts fail fast
            input=json.dumps(exec_input.strip({"user_id": user_id, "video_id": video_id, "prompt": prompt, "usage_day": usage_day, **options, **({"grace_s": int(window["seconds"])} if window else {})})),   # R353: no request text or coordinates in the input (common/exec_input.py)   # R264: `grace_s` sends the workflow through its grace states first
        )
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code")
        if code in ("ConditionalCheckFailedException", "ExecutionAlreadyExists"):
            wallet.refund(user_id, charged)
            plan_gate.give_back(gate)
            return json_response(202, {"message": "workflow already started", "video_id": video_id})
        logger.exception("Failed to start workflow")
        wallet.refund(user_id, charged)
        plan_gate.give_back(gate)
        usage.release_recent(user_id, fingerprint)
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})
    except Exception:
        logger.exception("Failed to start workflow")
        wallet.refund(user_id, charged)
        plan_gate.give_back(gate)
        usage.release_recent(user_id, fingerprint)
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})

    drop_originals(user_id, video_id, phone_originals)
    if tpl:   # R393: counts-only statistics (template id and version, touched names; test accounts excluded); best effort, never raises
        templates.record_stats(tpl, "create_started", video_id, user_id, locale=i18n.explicit_locale(event) or "", platform=(client_fields(event).get("client") or "").split(" ")[0])
    start_date = resp.get("startDate")
    return json_response(
        202,
        {
            "message": "workflow started",
            "video_id": video_id,
            "startDate": start_date.isoformat() if hasattr(start_date, "isoformat") else "",
            **({"first_video": True} if fv and fv["kind"] == "first" else {}),
            **grace_mod.card_fields({"credits_charged": credits, "charge": json.dumps(charged or []), "pay_rules": v3_row.get("pay_rules"), **({"grace": window} if window else {})}),   # R264: pay_rules, and the window with `server_now` so every device draws the same countdown
            **({"auto": {"minutes": minutes, "recommended_minutes": auto["recommended_minutes"], "reason": auto["reason"], "capped_by": auto["capped_by"]}} if auto is not None else {}),   # R283: the length Auto made this video
            **({"edit_route": {"route": "recording"}} if recording_led else {}),   # R314: the video keeps the person's recording (its length is the recording's own)
            **noted,   # optional `note` + `look`: a look the person asked for that was adapted (a line on the Making screen or a toast)
        },
    )
