"""POST /users/{user_id}/videos/quote : ONE price before Create (R248, docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md). Served by the launcher function (sf_launcher.handler routes `.../videos/quote` here),
so it reads the same library, clip records and wallet with the same permissions as Create and the price is worked out by the SAME function (common/pricing.py).

Request: the Create fields that matter for the price, all optional: `target_minutes`, `resolution`, `style` (the look, only for the time), `media` (uploaded photo ids), `library_media` (My media ids,
photos and videos), `video_assets` (clip ids), and `declared` {photos: n, videos: [seconds, ...]} for attachments that are not uploaded yet (the phone knows their count and duration). Same validation and
limits as Create (the same `validate_options`): the quote never says yes to what Create would refuse; a plan limit is reported in `issues` (200) instead of a 403 so the screen can still show a price.

R283 `target_minutes: "auto"` (and an optional `prompt`, the request text): the quote answers `auto` {minutes, seconds, recommended_minutes, reason, capped_by, nudge, asked_seconds, facts} and everything else for that length.

Response 200: {credits, credits_parts, breakdown, minutes, resolution, model, balance, enough, unlimited, eta_seconds {low, expected, high}, eta_parts [{phase, label, expected_s, low_s, high_s}], eta_model, capacity {fits_all, photos_fit, clips_fit, would_leave_out,
suggested_minutes, plan_cap, limited_by}, limits {max_total, plan, max_seconds, max_minutes, photos_per_video, resolutions}, attachments {photos, videos, sources}, allowed, issues, price_token, price_token_expires_at}.
The app shows ONE thing from it: `credits`. Refusals: 401, 403, 400 (same texts as Create), 404 `attachment_not_found` (an id that is not the caller's own, ready attachment: another person's id looks exactly like a missing one),
400 `quote_too_big` (v2 only: above quote_max_credits).

Create with `price_token` (see `price_for_create`): the price shown is the price charged, never higher.
"""
import logging
import math
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import understand_media   # R251: whether long sources are understood (the ETA then has a digest term)
from common import documents, edit_fields, motion_style, style_choice, edit_split, prompt_limits, templates, template_suggest
from common import auto_length, deletion, digest_client, entitlements, experimental, fanout, free_grants, i18n, library, media_state as MS, plans, price_floor, pricing, vidup, wallet
from common.http import json_response
from common.identity import extract_cognito_sub
from common.photo_ids import MAX_PHOTOS as TECHNICAL_MAX_PHOTOS
from engine import format_options, narration_language

logger = logging.getLogger()
MAX_DECLARED = TECHNICAL_MAX_PHOTOS


class Facts:
    """What the price needs to know about the attachments, read from the person's own records."""

    def __init__(self) -> None:
        self.photos = 0
        self.videos: List[Dict[str, Any]] = []     # {id, origin, source_s, used_s, speech, ready}
        self.not_found: List[str] = []
        self.not_ready: List[str] = []

    @property
    def source_seconds(self) -> List[float]:
        return [float(v["source_s"]) for v in self.videos]

    @property
    def total(self) -> int:
        return self.photos + len(self.videos)

    def assets(self, estimate_moments: bool = False) -> List[Dict[str, Any]]:
        """The videos as the planner and the capacity rule see them (engine.clip_capacity.decide): id, the part used, speech.
        R251 `estimate_moments` (the server understands long videos): a library or declared video longer than 20 s is counted as the moments its digest will have, ESTIMATED from its length (the digest's own
        count: `lv.digest.moments_cap`, 3 at 20 s, 8 at 5 minutes, 12 at 16 minutes, 29 at 2 hours), each as long as a typical moment (8 s, no speech assumed); the quote does not know what is cached.
        A long video counts once however many moments it has (`clip_capacity.quote_capacity`)."""
        from common import understand as U
        out: List[Dict[str, Any]] = []
        src = 0
        for v in self.videos:
            if estimate_moments and v.get("origin") in ("library", "declared") and float(v["source_s"]) > U.LIGHT_S:
                src += 1
                n = max(3, min(48, int(round(2.5 * (float(v["source_s"]) / 60.0) ** 0.5)) + 2))
                for k in range(n):
                    a = {"id": f"V{len(out) + 1}", "duration": 8.0, "speech": "", "moment": {"src": src, "start": k * float(v["source_s"]) / n, "end": k * float(v["source_s"]) / n + 8.0, "score": 0.5}}
                    if k == 0:
                        a["source_header"] = {"duration_s": float(v["source_s"])}
                    out.append(a)
            else:
                out.append({"id": f"V{len(out) + 1}", "duration": float(v["used_s"]), "speech": v.get("speech") or ""})
        return out


def _recall_reading(user: str, prompt: Any) -> None:
    """Slice 3 of docs/AI_FLOW_REDESIGN.md (knob `creative_brief_model_on`; nothing without it): binds the request reading the review kept for exactly these words, so the
    quote reads the request as Create will. One table read, NO model call (R182: the quote runs on every change of the form). Never raises."""
    try:
        from common import brief_reading, creative_brief
        if creative_brief.model_enabled() and isinstance(prompt, str) and prompt.strip():
            brief_reading.bind(prompt, brief_reading.get(user, prompt))
    except Exception:   # noqa: BLE001
        logging.getLogger().warning("BRIEF_READING_RECALL_FAILED", exc_info=True)


def collect_facts(user: str, options: Dict[str, Any], declared: Optional[Dict[str, Any]] = None, cfg: Optional[Dict[str, Any]] = None) -> Facts:
    """The attachments of a validated request (`options` as `sf_launcher.validate_options` returns them: media, library_media, video_assets) read from THIS user's records only: a library id or a clip id
    of another person is simply absent (`not_found`). Photo uploads (`media`) are counted, not read (their price part is a count; Create checks they finished). `declared` adds attachments that are
    not uploaded yet. Reads are 16 at a time (common/fanout)."""
    cfg = plans.config() if cfg is None else cfg
    used = float(vidup.used_seconds(cfg))
    lazy_on, want_v = MS.lazy(cfg), MS.safety_version(cfg)
    f = Facts()
    f.photos = len(options.get("media") or [])
    if options.get("backdrop"):   # R485: a creator's own background picture is priced as one attached picture (common/stage_background.attachments)
        from common import stage_background
        f.photos += stage_background.attachments(options)
    lib_ids = list(dict.fromkeys(options.get("library_media") or []))
    found = library.batch_get(user, lib_ids) if lib_ids else {}
    for mid in lib_ids:
        it = found.get(mid)
        if it is None:
            f.not_found.append(mid)
        elif library.is_video(it):
            src = float(it.get("dur") or 0.0)
            f.videos.append({"id": mid, "origin": "library", "source_s": src, "used_s": min(src, used) if src > 0 else vidup.CLIP_SLOT_S, "speech": "", "ready": True,
                             **({"whole": True, "aud": bool(it.get("aud"))} if it.get("raw") is True and it.get("hash") else {}),   # R314: stored whole, as it was recorded (what a recording-led video needs)
                             **({"unread": MS.needs_read(it, want_v)} if lazy_on else {})})   # R285: under lazy, whether using it will cost a first reading (the ETA counts those)
        else:
            f.photos += 1
    clip_ids = list(options.get("video_assets") or [])
    for cid, rec in zip(clip_ids, fanout.run(lambda c: vidup.get_record(user, c), clip_ids) if clip_ids else []):
        if not rec:
            f.not_found.append(cid)
            continue
        dur = float(rec.get("duration") or 0.0)
        src = float(rec.get("source_duration") or dur)
        ready = vidup.usable(rec)
        if not ready:
            f.not_ready.append(cid)
        f.videos.append({"id": cid, "origin": "clip", "source_s": src, "used_s": dur if dur > 0 else vidup.CLIP_SLOT_S, "ready": ready,
                         "speech": str(rec.get("transcript") or "") if rec.get("audio_used") else ""})
    for i, s in enumerate((declared or {}).get("videos") or []):
        s = float(s)
        f.videos.append({"id": f"declared{i + 1}", "origin": "declared", "source_s": s, "used_s": min(s, used) if s > 0 else vidup.CLIP_SLOT_S, "speech": "", "ready": True})
    f.photos += int((declared or {}).get("photos") or 0)
    return f


def parse_declared(body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`declared` {photos: int, videos: [seconds]}: attachments the phone knows but has not uploaded. Raises ValueError with a plain message for a wrong shape."""
    d = body.get("declared")
    if d is None:
        return None
    if not isinstance(d, dict) or set(d) - {"photos", "videos"}:
        raise ValueError("'declared' must be {photos, videos}")
    photos = d.get("photos", 0)
    vids = d.get("videos", [])
    if isinstance(photos, bool) or not isinstance(photos, int) or photos < 0 or not isinstance(vids, list):
        raise ValueError("'declared.photos' must be a whole number and 'declared.videos' a list of seconds")
    if any(isinstance(s, bool) or not isinstance(s, (int, float)) or not (0 <= s <= 24 * 3600) for s in vids):
        raise ValueError("'declared.videos' must be durations in seconds")
    if photos + len(vids) > MAX_DECLARED:
        raise ValueError(f"'declared' holds at most {MAX_DECLARED} items")
    return {"photos": photos, "videos": [float(s) for s in vids]}


def _mac(domain: str, value: str) -> str:
    return deletion.mac(domain, value)


def sign(user: str, result: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """(price_token, expires_at ISO) or (None, None) when the server key cannot be read: the quote still answers, Create then charges the price at that time (like a released app)."""
    ttl = int(cfg.get("quote_token_ttl_s", 600))
    try:
        return pricing.make_token(user, result, _mac, ttl_s=ttl), wallet._iso(time.time() + ttl)
    except Exception:   # noqa: BLE001 - a signing problem never stops a quote
        logger.exception("QUOTE_TOKEN_SIGN_FAILED")
        return None, None


def _multipliers(resolution: Optional[str], cfg: Dict[str, Any]) -> Tuple[float, float]:
    v1 = float(format_options.credits_multiplier(resolution))
    return v1, (float(cfg.get("credits_4k_multiplier", plans.KNOBS["credits_4k_multiplier"][0])) if v1 != 1 else 1.0)


def with_extra_scenes(result: Dict[str, Any], credits: int) -> Dict[str, Any]:
    """R333 (owner decision R332 #2): the extra-scenes supplement of an edit-director video as ITS OWN line on top of the price (credits are whole credits of the app; scaled by the ledger scale). 0: the result as it is."""
    n = int(credits) * int(result.get("scale") or 1)
    if n <= 0:
        return result
    line = {"key": "edit_scenes", "label_key": "credits.line.edit_scenes", "quantity": int(credits), "unit": "credit", "per": 1, "rate": float(result.get("scale") or 1), "credits": float(n)}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "edit_scenes", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "edit_scenes": int(credits)}}


def cutout_ledger(cutout_ref: int, scale: int) -> int:
    """R360: reference credits (the x10 ledger) of the cut-out -> ledger credits at the live scale, rounded up once."""
    return int(math.ceil(int(cutout_ref) * max(1, int(scale)) / float(pricing.REFERENCE_SCALE) - 1e-9)) if cutout_ref > 0 else 0


def with_cutout(result: Dict[str, Any], cutout_ref: int) -> Dict[str, Any]:
    """R360 (owner rule R358): the person cut-out of a split video as ITS OWN line on top of the price. `cutout_ref` = reference credits (x10 ledger) = started output minutes x the knob `cutout_credits_per_minute`;
    ledger credits = that x scale / 10. 0: the result as it is (every other charge stays exactly as it was)."""
    n = cutout_ledger(cutout_ref, int(result.get("scale") or 1))
    if n <= 0:
        return result
    scale = int(result.get("scale") or 1)
    line = {"key": "edit_cutout", "label_key": "credits.line.edit_cutout", "quantity": int(math.ceil(n / float(scale))) if scale else n, "unit": "credit", "per": 1, "rate": float(scale), "credits": float(n)}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "edit_cutout", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "edit_cutout": int(cutout_ref)}}


def add_cutout(route: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """R360: a split video whose route says `cutout` person or key (and whose layout can really be made: its split supplement is above 0) gets `cutout_ref`: reference credits = started output minutes x the knob
    `cutout_credits_per_minute` (default 10 = 1 credit-minute at scale 10), rounded up. THE one place the quote and Create share (through `edit_route`). Anything else is returned as it was."""
    mode = edit_split.clean_cutout(route.get("cutout"))
    if mode == "person" and cfg.get("cutout_person_enabled", plans.KNOBS["cutout_person_enabled"][0]) is not True:   # R374 safety switch: `person` is not made while its model cannot run: the plain panel, no cut-out line, one plain note
        from common import edit_intent
        return {**route, "cutout": "off", **({} if route.get("note") else {"note": edit_intent.NOTE_CUTOUT_OFF})}
    if mode == "off" or route.get("route") != "recording" or not edit_split.is_split(route.get("layout")) or not int((route.get("split") or {}).get("supplement") or 0):
        return route
    per_min = float(cfg.get("cutout_credits_per_minute", plans.KNOBS["cutout_credits_per_minute"][0]))
    ref = int(math.ceil(pricing.started_minutes(float(route["length_s"]) / 60.0) * per_min - 1e-9))
    return {**route, "cutout": mode, **({"cutout_ref": ref} if ref > 0 else {})}


def route_cutout(route: Dict[str, Any]) -> int:
    """R360: the reference credits of the cut-out of a resolved recording route, or 0: only a split video that can be made (`route["split"]["supplement"]` is set by the same rule) with `cutout` person or key, per STARTED
    output minute of the recording. `route["cutout_ref"]` is set by `edit_route`."""
    return int(route.get("cutout_ref") or 0)


def dub_ledger(dub_ref: int, scale: int) -> int:
    """R365: reference credits (the x10 ledger) of the second voice -> ledger credits at the live scale, rounded up once (same unit rule as the cut-out)."""
    return cutout_ledger(dub_ref, scale)


def with_dub(result: Dict[str, Any], dub_ref: int) -> Dict[str, Any]:
    """R365 (owner rule R358): the second voice as ITS OWN line on top of the price. `dub_ref` = reference credits = started minutes of the video x the knob `dub_credits_per_minute`; ledger credits = that x scale / 10.
    0: the result as it is (every other charge stays exactly as it was)."""
    n = dub_ledger(dub_ref, int(result.get("scale") or 1))
    if n <= 0:
        return result
    scale = int(result.get("scale") or 1)
    line = {"key": "edit_dub", "label_key": "credits.line.edit_dub", "quantity": int(math.ceil(n / float(scale))) if scale else n, "unit": "credit", "per": 1, "rate": float(scale), "credits": float(n)}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "edit_dub", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "edit_dub": int(dub_ref)}}


def with_documents(result: Dict[str, Any], doc_ref: int) -> Dict[str, Any]:
    """R408 (owner rule R358, docs/REFERENCE_DOCUMENTS_R404.md section 5): the pages of an attached text document as ITS OWN line on top of the price. `doc_ref` = reference credits = started tens of pages after the
    first free ones (common/documents.credits_for_pages); ledger credits = that x scale / 10 (like the cut-out and the second voice). 0: the result as it is (every other charge stays exactly as it was)."""
    n = dub_ledger(doc_ref, int(result.get("scale") or 1))
    if n <= 0:
        return result
    scale = int(result.get("scale") or 1)
    line = {"key": "documents", "label_key": "credits.line.documents", "quantity": int(math.ceil(n / float(scale))) if scale else n, "unit": "credit", "per": 1, "rate": float(scale), "credits": float(n)}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "documents", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "documents": int(doc_ref)}}


def add_dub(route: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """R365: a recording route that makes a second voice (`route["dub"]`, set by edit_intent.resolve only when the knob `dub_enabled` is on) gets `dub_ref`: reference credits = STARTED minutes of the video's length x the knob
    `dub_credits_per_minute`, rounded up. THE one place the quote and Create share (through `edit_route`)."""
    d = route.get("dub")
    if route.get("route") != "recording" or not isinstance(d, dict) or not d.get("language"):
        return route
    per_min = float(cfg.get("dub_credits_per_minute", plans.KNOBS["dub_credits_per_minute"][0]))
    ref = int(math.ceil(pricing.started_minutes(float(route["length_s"]) / 60.0) * per_min - 1e-9))
    return {**route, **({"dub_ref": ref} if ref > 0 else {})}


def route_dub(route: Dict[str, Any]) -> int:
    """R365: the reference credits of the second voice of a resolved recording route, or 0."""
    return int(route.get("dub_ref") or 0)


# ---- 4 Dec 2026 (owner order: every voice at the best Polly engine; R358): the long-form voice surcharge. Knob `voice_longform_on` OFF = nothing below runs (0, None): every quote and charge byte for byte as before.
LONGFORM_FALLBACK = frozenset({"Ruth", "Danielle", "Gregory", "Patrick", "Alba", "Raul"})   # Polly describe-voices --engine long-form, us-east-1, 4 Dec 2026 (used only when the catalogue cannot be read)


def longform_voices() -> frozenset:
    """The voices Polly offers in its long-form engine: the catalogue's `engines` (engine/voice_data.py), else the list of 4 Dec 2026."""
    try:
        from engine import voice_data
        found = frozenset(v["id"] for v in voice_data.VOICES if "long-form" in (v.get("engines") or ()))
        return found | (LONGFORM_FALLBACK if not found else frozenset())
    except Exception:   # noqa: BLE001
        return LONGFORM_FALLBACK


def longform_voice(options: Dict[str, Any], prompt: str, region: Optional[str], cfg: Dict[str, Any], locale: Optional[str] = None) -> Optional[str]:
    """The long-form voice this request is expected to narrate with, or None (no surcharge). THE rule the quote and Create share, free and deterministic (no model call):
      * knob `voice_longform_on` off, or "No narration" (`voice: none`): None;
      * a voice chosen in the picker: that voice when Polly has it in long-form, else None;
      * nothing chosen: the default voice of the narration language (the typed setting, else the words' own language by the free heuristic, else the app locale, else English:
        engine/narration_language.decide) for the viewer's region (engine/voices.default_voice, as it casts while the knob is on), when that voice is long-form.
    A plan that ends up long-form when this said None (a voice named in the words, the small model reading another language) is ABSORBED: not charged, counted in the margin report
    (`speech_engine` long-form without `price_longform`)."""
    if (cfg or {}).get("voice_longform_on") is not True:
        return None
    o = options if isinstance(options, dict) else {}
    picked = o.get("voice")
    if picked == "none":
        return None
    lf = longform_voices()
    if isinstance(picked, str) and picked not in ("", "auto"):
        return picked if picked in lf else None
    try:
        from engine import language as lang_mod, voices
        lang = narration_language.decide(o.get("language"), str(prompt or ""), lambda: lang_mod.heuristic(str(prompt or "")), locale)["language"]
        setter = getattr(voices, "set_longform", None)
        before = getattr(voices, "_longform", None)
        if setter:
            setter(True)   # the default AS CAST while the knob is on (a Spain viewer's default may be a long-form voice then)
        try:
            voice = voices.default_voice(lang, region)
        finally:
            if setter:
                setter(before)
    except Exception:   # noqa: BLE001 - the quote never fails for this: no surcharge
        logger.exception("QUOTE_LONGFORM_VOICE_FAILED")
        return None
    return voice if voice in lf else None


def longform_ref(minutes: Any, voice: Optional[str], cfg: Dict[str, Any]) -> int:
    """Reference credits (the x10 ledger) of the long-form surcharge: STARTED minutes of the video x the knob `longform_credits_per_minute`, rounded up once; 0 without a long-form voice."""
    if not voice:
        return 0
    per_min = float((cfg or {}).get("longform_credits_per_minute", plans.KNOBS["longform_credits_per_minute"][0]))
    return max(0, int(math.ceil(pricing.started_minutes(minutes) * per_min - 1e-9)))


def with_longform(result: Dict[str, Any], lf_ref: int, voice: Optional[str] = None) -> Dict[str, Any]:
    """The long-form voice as ITS OWN line on top of the price (like the second voice): ledger credits = `lf_ref` x scale / 10, rounded up. 0: the result as it is."""
    n = dub_ledger(lf_ref, int(result.get("scale") or 1))
    if n <= 0:
        return result
    scale = int(result.get("scale") or 1)
    mins = int((result.get("inputs") or {}).get("minutes") or 1)
    line = {"key": "voice_longform", "label_key": "credits.line.voice_longform", "quantity": mins, "unit": "minute", "per": 1, "rate": round(n / float(mins), 4), "credits": float(n),
            **({"detail": {"voice": voice}} if voice else {})}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "voice_longform", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "voice_longform": int(lf_ref), **({"longform_voice": voice} if voice else {})}}


def with_illustrations(result: Dict[str, Any], pictures_ref: int) -> Dict[str, Any]:
    """R521 (owner rule R358, docs/PICTURES_CHOICE_BUILD_R521.md): the generated illustrations a video with the creator's picture rule may get (at most 3, USD 0.05 each) as ITS OWN line on top of the price.
    `pictures_ref` = reference credits (common/pictures_choice.illustration_ref; 0 while the knob is off or the account cannot generate); ledger credits = that x scale / 10. 0: the result as it is."""
    n = dub_ledger(pictures_ref, int(result.get("scale") or 1))
    if n <= 0:
        return result
    scale = int(result.get("scale") or 1)
    line = {"key": "illustrations", "label_key": "credits.line.illustrations", "quantity": int(math.ceil(n / float(scale))) if scale else n, "unit": "credit", "per": 1, "rate": float(scale), "credits": float(n)}
    return {**result, "credits": int(result["credits"]) + n, "total": (result.get("total") or 0) + n, "parts": list(result["parts"]) + [{"kind": "illustrations", "credits": float(n)}],
            "lines": list(result.get("lines") or []) + [line], "inputs": {**result["inputs"], "illustrations": int(pictures_ref)}}


def price_of(minutes: float, resolution: Optional[str], facts: Optional[Facts], cfg: Dict[str, Any], model: Optional[str] = None, look: Optional[str] = None, extra_credits: int = 0, cutout_ref: int = 0, fields: str = "", dub_ref: int = 0, doc_ref: int = 0,
             pictures_ref: int = 0, lf_ref: int = 0, lf_voice: Optional[str] = None) -> Dict[str, Any]:
    """THE function both the quote and Create call: the price of this video with these attachments (common/pricing.price). R321 `look`: the request's price class (common/price_floor.class_for_request), None = today's price.
    R521 `pictures_ref`: the illustrations line (0 = today's price, today's fingerprint)."""
    v1m, v2m = _multipliers(resolution, cfg)
    r = with_illustrations(with_documents(with_dub(with_cutout(with_extra_scenes(pricing.price(minutes, multiplier=v2m, v1_multiplier=v1m, n_photos=facts.photos if facts else 0, source_seconds=facts.source_seconds if facts else (), cfg=cfg, model=model, look=look), extra_credits), cutout_ref), dub_ref), doc_ref), pictures_ref)
    r = with_longform(r, lf_ref, lf_voice) if lf_ref else r   # 4 Dec 2026: the long-form voice line (0 while the knob is off: the result of before)
    return {**r, "inputs": {**r["inputs"], "edit_fields": fields}} if fields else r   # R364: the person's explicit cut-out / layout choice binds the price token (a changed choice is re-reviewed); "" = today's fingerprint


def _balance(user: str, event: Dict[str, Any], gate: Any) -> Tuple[Optional[int], bool]:
    """(balance or None when unreadable, unlimited). Read only: nothing is granted by a quote."""
    try:
        if gate is not None:
            w = wallet._balance_plans(user, now=time.time(), tz=None, ctx=free_grants.context(event), grant=False)
            return int(w["balance"]), bool(w["unlimited"])
        unlimited = wallet.is_unlimited(user)
        return (wallet.UNLIMITED_DISPLAY if unlimited else sum(int(b["remaining"]) for b in wallet._live_buckets(user, time.time()))), unlimited
    except Exception:   # noqa: BLE001
        logger.exception("QUOTE_BALANCE_FAILED")
        return None, False


def make_afford(facts: Facts, cfg: Dict[str, Any], resolution: Optional[str], balance: Optional[int], unlimited: bool, look: Optional[str] = None) -> Callable[[float], Optional[str]]:
    """R283: `afford(minutes)` -> None when the length can be paid, else "price_limit" (above `quote_max_credits`) or "balance". Priced with `price_of`, the function Create charges with."""
    def afford(minutes: float) -> Optional[str]:
        r = price_of(minutes, resolution, facts, cfg, look=look)
        if r["too_big"]:
            return "price_limit"
        if not unlimited and balance is not None and balance < r["credits"]:
            return "balance"
        return None
    return afford


def resolve_auto(facts: Facts, prompt: str, cfg: Dict[str, Any], resolution: Optional[str], *, plan_max_minutes: Optional[float], balance: Optional[int], unlimited: bool,
                 deck_minutes: Optional[float] = None, look: Optional[str] = None) -> Dict[str, Any]:
    """R283 Auto length: the recommended length for these attachments and this request (common/auto_length.recommend), priced with THE function the quote and Create share (`price_of`), so a length the balance
    cannot pay is lowered to the longest it covers (`capped_by: "balance"`). The quote and the launcher both call this, with the same facts: the number the person saw is the number Create resolves.
    `deck_minutes`: the length the deck's own rule suggests (common/deck_limits.auto_minutes), for a request with a presentation."""
    afford = make_afford(facts, cfg, resolution, balance, unlimited, look)   # R321: a length the balance cannot pay AT THIS LOOK'S PRICE is lowered
    out = auto_length.recommend(photos=facts.photos, videos=facts.videos, text=str(prompt or "")[:prompt_limits.MAX_ALLOWED], plan_max_minutes=plan_max_minutes, default_minutes=float(os.environ.get("DEFAULT_TARGET_MINUTES", "3")),
                                cfg=cfg, understands=understand_media.enabled(cfg), afford=afford)
    if deck_minutes and out["enabled"]:
        out = auto_length.for_deck(out, deck_minutes, plan_max_minutes=plan_max_minutes, afford=afford)
    return out


def edit_route(edit: Any, facts: Facts, options: Dict[str, Any], cfg: Dict[str, Any], *, fixed_s: Optional[float], understands: Optional[bool] = None, first_video: bool = False) -> Optional[Dict[str, Any]]:
    """R314: the route of a request whose edit intent asks to keep the person's recording (`common/edit_intent.resolve` on the attachments as the person's records say), or None when it asks for nothing of the kind
    (the request is then exactly today's). THE function the quote and Create share, like `resolve_auto`. `fixed_s`: the length the person fixed (None for Auto); `understands`: the server can hear a recording."""
    from common import edit_intent
    e = edit_intent.clean(edit)
    if not edit_intent.wants_recording(e):
        return None
    media = {"videos": [{"id": v["id"], "duration": float(v["source_s"]), "has_audio": v.get("aud", True), "raw": v.get("whole") is True} for v in facts.videos], "photos": facts.photos,
             "understands": understand_media.enabled(cfg) if understands is None else bool(understands)}
    if options.get("cold_open") is True:   # R333: the Create form's switch is the typed `cold_open: true` of the request
        e = {**e, "cold_open": True}
    r = edit_intent.resolve(e, {"length_s": fixed_s, "captions": options.get("captions", True), "deck": options.get("deck"), "first_video": first_video,
                                "dub": cfg.get("dub_enabled", False) is True, "polish": cfg.get("voice_polish_enabled", plans.KNOBS["voice_polish_enabled"][0]) is True, "soften": cfg.get("soften_enabled", plans.KNOBS["soften_enabled"][0]) is True, "director": cfg.get("edit_director", True) is True, "director_cutaways": cfg.get("edit_director_cutaways", True) is True}, media)   # R333: the plans knobs
    return add_dub(add_cutout(add_supplement(r), cfg), cfg)


def add_supplement(route: Dict[str, Any]) -> Dict[str, Any]:
    """R333: the director block of a route gets its extra-scenes supplement (whole credits, from the length alone: engine/edit_director/pricing.supplement_credits), only while pictures may be shown over the recording. THE one place the quote and Create share."""
    block = route.get("director")
    sup = 0
    if route.get("route") == "recording" and edit_split.is_split(route.get("layout")):   # R346: the sketchboard side of a split layout is "extra scenes": the same supplement machinery (charged at Create, returned when no board is made)
        return {**route, "split": {"supplement": split_supplement(route)}}   # (with a director block its cutaways are off for a split layout: edit_intent.director_of)
    if route.get("route") != "recording" or not block:
        return route
    if block.get("cutaways"):
        try:
            from engine.edit_director import pricing as ed_pricing, wire
            sup = ed_pricing.supplement_credits(float(route["length_s"]), wire.quote_renderers(block))
        except Exception:   # noqa: BLE001 - a failure here prices today's video without the director's pictures, never a wrong charge
            logger.exception("EDIT_SUPPLEMENT_FAILED")
            block = {**block, "cutaways": False}
    return {**route, "director": {**block, **({"supplement": sup} if sup else {})}}


def route_supplement(route: Dict[str, Any]) -> int:
    """The extra-scenes credits of a resolved recording route: the director's, else the split layout's (never both: a split layout carries its own sketchboard)."""
    return int((route.get("director") or {}).get("supplement") or (route.get("split") or {}).get("supplement") or 0)


def split_supplement(route: Dict[str, Any]) -> int:
    """R346: the extra-scenes credits of a split layout, from the length alone (engine/recording_split.quote: 87 s -> 2, 1 min -> 2, 3 min -> 4), and 0 when the layout cannot be made on this server (the frame would not be
    landscape 16:9 or the recording is shorter than the layout needs): nothing is charged for a layout that will not be made."""
    try:
        from engine import split_rules as rs
        if rs.aspect_rule(None, route.get("layout"), route.get("orientation"), format_options.ready_aspects()) != "16:9" or float(route["length_s"]) < rs.MIN_SPLIT_S:
            return 0
        return int(rs.quote(float(route["length_s"]), 0)["supplement"])
    except Exception:   # noqa: BLE001 - a failure prices the video without the layout's extra scenes, never a wrong charge
        logger.exception("SPLIT_SUPPLEMENT_FAILED")
        return 0


def plan_max_minutes(gate: Any) -> Optional[float]:
    """The plan's longest video in minutes, or None where plans are off, not enforced, or the account is unlimited (staff and test accounts)."""
    if gate is None or not gate.cfg.get("enforce") or bool(gate.ent.get("unlimited")):
        return None
    return int(gate.rights["max_seconds"]) / 60.0


DIGEST_ESTIMATE_MAX = 20   # the most library sources one quote asks the digest service about (a quote stays quick; the rest count as not cached)


def digest_cached(user: str, longs: List[Dict[str, Any]], cfg: Dict[str, Any]) -> Optional[List[bool]]:
    """R254: for each long source of the request (same order), whether its digest is already cached (the digest service's `estimate`, `cached` per source). None when nothing can be known (the digest is off, no
    library source, the service unreachable): the ETA then keeps its optimistic reading. Only the person's own library videos are asked about; clips and declared videos are never cached. Never raises."""
    ask = [(i, v) for i, v in enumerate(longs) if v.get("origin") == "library"][:DIGEST_ESTIMATE_MAX]
    if not ask or not understand_media.enabled(cfg) or not digest_client.enabled():
        return None
    try:
        r = digest_client.estimate(user, [{"ref": v["id"], "library_item_id": v["id"], "duration_s": float(v["source_s"])} for _, v in ask])
        by = {x.get("ref"): bool(x.get("cached")) for x in r.get("results", []) if isinstance(x, dict)}
    except Exception:   # noqa: BLE001 - a quote never fails for the digest
        logger.warning("QUOTE_DIGEST_ESTIMATE_FAILED", exc_info=True)
        return None
    flags = [False] * len(longs)
    for i, v in ask:
        flags[i] = by.get(v["id"], False)
    return flags


def handler(event: Dict[str, Any], context: Any = None, *, digest_estimate: bool = True) -> Dict[str, Any]:
    """`digest_estimate=False` (the request check, R346): no call to the digest service for the time estimate (the credits do not depend on it; the check's role has no right to invoke it)."""
    import plan_gate
    import sf_launcher as sl   # the same validation as Create (imported here: sf_launcher routes to this module)

    loc = i18n.pick_locale(event)
    path_user, user = ((event or {}).get("pathParameters") or {}).get("user_id"), extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user or path_user != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    try:
        body = sl.parse_body(event)
        body, tpl = templates.expand(body)   # R393: the template (soft) under the person's touched values (hard); the SAME call Create and the brief make
        from common import lang_names as _ln
        _ln.use_config()   # 4 Dec 2026: the knobs narration_cjk_on and voice_longform_on of this request, before the language and voice are validated
        options = sl.validate_options(body)
        choice = {k: options.pop(k) for k in edit_fields.KEYS if k in options}   # R364: the person's typed choice; applied to the route below
        declared = parse_declared(body)
        if tpl:
            templates.check_slots(tpl["id"], templates.counts_of(body, declared))   # R393: before anything is priced
    except templates.TemplateError as e:
        return json_response(400, e.body(loc))
    except sl.BadRequest as e:
        return json_response(400, {"message": i18n.error_text(e, loc)})
    except ValueError as e:
        return json_response(400, {"message": str(e)})
    cfg = plans.config()
    sl.creative_brief.use(cfg.get(sl.creative_brief.KNOB) is True, model=cfg.get(sl.creative_brief.MODEL_KNOB) is True)
    from common import sound_choice as _sc   # slice 8 (docs/NARRATION_PACE.md): the knobs narration_off_on and pace_on for this request's brief
    _sc.use(cfg)
    _recall_reading(user, body.get("prompt"))   # slice 3: the reading the review kept for these words (no model call here, ever): the quote and Create read the request the same way   # slice 2 of docs/AI_FLOW_REDESIGN.md: the quote reads the words exactly as Create will (the price class must agree)
    doc_resolved, bad_doc = sl.resolve_documents(user, options, str(body.get("prompt") or ""), loc)   # R408: the SAME function Create calls: a deck becomes options["deck"], a reference stays in options["documents"]
    if bad_doc:
        return bad_doc
    doc_ref = documents.total_credits(doc_resolved, cfg)   # R408: the pages after the first 10, in reference credits (its own line on top of the price; Create adds the same number)
    gate = plan_gate.begin(user, event)
    total_declared = (declared["photos"] + len(declared["videos"])) if declared else 0
    if len(options.get("media") or []) + len(options.get("library_media") or []) + len(options.get("video_assets") or []) + total_declared > TECHNICAL_MAX_PHOTOS:
        return json_response(400, {"message": i18n.t("plan.photos_max", loc, max=TECHNICAL_MAX_PHOTOS, picked=len(options.get("media") or []) + len(options.get("library_media") or []) + len(options.get("video_assets") or []) + total_declared),
                                   "code": "too_many_attachments", "max": TECHNICAL_MAX_PHOTOS})
    facts = collect_facts(user, options, declared, cfg)
    if facts.not_found:
        return json_response(404, {"code": "attachment_not_found", "message": i18n.t("plan.quote_not_found", loc), "ids": facts.not_found[:20]})

    balance, unlimited = _balance(user, event, gate)
    # R321: the price class of the request (None = today's price), from the SAME function Create asks: the chosen look (`look`, `style`) or the words of `prompt` when the app sends it. A first video is
    # not known here; it is only ever a request with no look choice, which is priced as today on both sides.
    look = price_floor.class_for_request(str(body.get("prompt") or ""), options, cfg)
    script = sl.script_decision(user, str(body.get("prompt") or ""), options.pop("script_answer", None), doc_resolved, cfg, options.get("language"))   # slice 7 (docs/SCRIPT_MODE.md): the SAME decision the review shows and Create makes
    auto = None
    if options.pop("auto_length", False):   # R283: `target_minutes: "auto"`: the length is worked out here, from the attachments (counted, or declared while they upload) and the request text; the rest of the quote is the quote of THAT length
        auto = resolve_auto(facts, str(body.get("prompt") or ""), cfg, options.get("resolution"), plan_max_minutes=plan_max_minutes(gate), balance=balance, unlimited=unlimited,
                            deck_minutes=sl.deck_suggested_minutes(user, options["deck"]) if options.get("deck") else None, look=look)
        options["target_minutes"] = auto["minutes"]
    if script.fixed:   # slice 7: the creator's text is narrated as written: the length is the text's own (whatever length the form says) and the price is the price of that length
        options["target_minutes"] = script.minutes
        if auto is not None:
            auto = auto_length.for_script(auto, script.seconds)
    route_out: Dict[str, Any] = {}
    extra_scenes = 0
    cutout_ref = 0
    dub_ref = 0
    route = None
    fields_key = ""
    fields_note = None
    read_edit = None
    try:   # R314: a request that keeps the person's recording as the video is as long as the recording. The quote makes no model call: it uses the reading the request check kept for these words (common/edit_memo), if any
        from common import edit_intent, edit_memo
        kept, edit = edit_memo.get(user, body.get("prompt")) if body.get("prompt") else (False, None)
        read_edit = edit   # R393: the check's own reading of the words (before the person's choice is laid over it): what `template_hard_kept` compares with
        fixed = None if (auto is not None and auto.get("reason") != "asked") else (float(options["target_minutes"]) * 60.0 if options.get("target_minutes") else None)
        if choice:   # R364: the person's explicit choice wins over the reading kept for these words; only with a recording attached (else a plain note, nothing charged)
            edit, fields_note = edit_fields.overlay(edit, choice, bool(facts.videos))
            kept = kept or edit is not None
        route = edit_route(edit, facts, options, cfg, fixed_s=fixed) if kept else None
        if choice and route is not None:
            fields_key = edit_fields.price_key(choice, route)
        if route is not None:
            if route["route"] == edit_intent.ROUTE_RECORDING:
                options["target_minutes"] = round(route["length_s"] / 60.0, 4)
                if auto is not None:
                    auto = auto_length.for_recording(auto, route["length_s"])
                cutout_ref = route_cutout(route)   # R360: the person cut-out is its OWN line
                dub_ref = route_dub(route)   # R365: the second voice is its OWN line
                extra_scenes = route_supplement(route)   # R333: the extra-scenes line (the director's pictures, or R346 the split layout's boards)
                look = price_floor.recording_class(route, cfg)   # R321 + R314: a recording-led video is the person's own recording, never the sketch look: priced per started minute of the recording, with no look floor (Create does the same). R358: None unless the table has a row for `recording` / `recording_boards` (own audio, priced as its own class)
            route_out = {"edit_route": {"route": route["route"], **({"note": route["note"]} if route["note"] else {})}, **({"edit_note": edit_intent.note_text(route["note"], loc)} if route["note"] else {})}
        if fields_note and not route_out.get("edit_note"):   # R364: a choice that cannot apply: one plain line, never an error, never charged
            route_out = {**route_out, "edit_note": edit_intent.note_text(fields_note, loc), "edit_fields_ignored": fields_note}
    except Exception:   # noqa: BLE001 - the quote never fails for this: it prices today's video
        logger.exception("QUOTE_EDIT_ROUTE_FAILED")

    if tpl:   # R393: the price token binds to the template id and version, the touched names and the expanded settings; no credit change (the price is what the same settings priced before)
        fields_key = templates.join_key(fields_key, tpl["key"])
    fields_key = templates.join_key(fields_key, script.price_key())   # slice 7: the text (its words and their fingerprint) binds the price token: a changed text after the quote is re-reviewed
    fields_key = templates.join_key(fields_key, documents.price_key(doc_resolved), motion_style.price_key(options), style_choice.price_key(options))   # R426: a named visual style binds the price token too (no credit change)   # R341: motion_style dynamic binds the price token too (no credit change)   # R408: role, mode and pages of a reference document bind the price token (a changed role or mode is re-reviewed, `price_changed`)

    # the plan's limits, reported (never refused here): the same check Create runs, on a copy that has the right counts
    probe = {k: v for k, v in options.items() if k in ("target_minutes", "resolution")}
    probe["media"] = ["p"] * facts.photos
    probe["video_assets"] = ["v"] * len(facts.videos)
    issues: List[Dict[str, Any]] = []
    plan_id, unlimited_plan = (gate.plan, bool(gate.ent.get("unlimited"))) if gate is not None else (None, False)
    default_minutes = float(os.environ.get("DEFAULT_TARGET_MINUTES", "3"))
    if script.mode == "creator_text" and script.too_long:   # slice 7: longer than the longest video: never cut; Create refuses with the same words (`script_too_long`)
        from common import script_mode
        issues.append({"code": "script_too_long", "message": i18n.t("create.script_too_long", loc, minutes=max(1, int(math.ceil(script.minutes))), max=f"{script_mode.MAX_MINUTES:g}"),
                       "minutes": script.minutes, "max_minutes": script_mode.MAX_MINUTES})
        probe["target_minutes"] = min(float(probe.get("target_minutes") or script.minutes), script_mode.MAX_MINUTES)
        options["target_minutes"] = probe["target_minutes"]
    if gate is not None:   # R254: every limit the request breaks, in the plan gate's own order (length, resolution, video upload, items in total); a released app reads the first
        issues.extend(e.body(loc) for e in plans.violations(probe, gate.plan, gate.cfg, default_minutes=default_minutes, unlimited=unlimited_plan, user=user))
    minutes = float(options.get("target_minutes") or probe.get("target_minutes") or default_minutes)
    resolution = options.get("resolution") or probe.get("resolution")
    from common import pictures_choice   # R521: the illustrations line, by the SAME function Create calls (0 while the knob is off)
    pictures_ref = pictures_choice.illustration_ref(str(body.get("prompt") or ""), options, cfg, plan_id, unlimited=unlimited_plan, media=bool((facts and (facts.photos or facts.videos)) or any(options.get(k) for k in ("media", "library_media", "video_assets"))))
    lf_voice = longform_voice(options, str(body.get("prompt") or ""), sl.request_region(event), cfg, loc) if route is None or route.get("route") != "recording" else None   # a recording-led video keeps the person's own voice
    lf_ref = longform_ref(minutes, lf_voice, cfg)
    result = price_of(minutes, resolution, facts, cfg, look=look, extra_credits=extra_scenes, cutout_ref=cutout_ref, fields=fields_key, dub_ref=dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)
    if result["too_big"]:
        return json_response(400, {"code": "quote_too_big", "message": i18n.t("plan.quote_too_big", loc), "max_credits": result["breakdown"].get("max_credits")})
    enough = True if unlimited else (None if balance is None else balance >= result["credits"])
    r = gate.rights if gate is not None else None
    room = TECHNICAL_MAX_PHOTOS if (r is None or unlimited_plan) else int(r["photos_per_video"])
    plan_max_min = (int(r["max_seconds"]) / 60.0) if (r is not None and not unlimited_plan) else None
    cap = pricing.capacity(minutes, facts.photos, facts.assets(understand_media.enabled(cfg)), presets=format_options.LENGTH_PRESETS, plan_max_minutes=plan_max_min, max_items=room)   # R254: the plan's item cap counts
    free_s = float(cfg.get("source_free_seconds", 20))
    longs = [v for v in facts.videos if float(v["source_s"]) > free_s]
    long_minutes = [pricing.started_source_minutes(float(v["source_s"]), int(cfg.get("source_max_minutes", 240))) for v in longs]
    cached_flags = digest_cached(user, longs, cfg) if digest_estimate else None   # R254: which long sources already have a digest (their ETA term is about 0)
    shorts = [v for v in facts.videos if float(v["source_s"]) <= free_s]
    lazy_eta = {}
    if MS.lazy(cfg):   # R285: only the UNREAD short videos are read now, at most what the length can show times the knob (the shortlist of Create); a read or prepared one costs the analysis phase nothing, an unread one a first reading on top of the clip analysis
        lazy_eta = {"n_read_now": min(sum(1 for v in shorts if v.get("unread")), MS.read_budget(minutes, cfg)), "first_read_s": pricing.LAZY_FIRST_READ_S}
    est = pricing.eta(minutes, resolution=resolution or "1080p", look=options.get("style"), n_photos=facts.photos, n_short_videos=len(shorts),
                      **lazy_eta, source_minutes=long_minutes, concurrency=int(cfg.get("quote_analysis_concurrency", 5)), digest=understand_media.enabled(cfg), cached_flags=cached_flags,
                      watermark=not (isinstance(options.get("watermark"), dict) and options["watermark"].get("mode") == "none"), cfg=cfg)   # R251: with the digest the long sources take the digest's time (cached ones, when known, about 0) and the cut
    token, expires = sign(user, result, cfg)
    out = {"credits": result["credits"], "credits_parts": result["parts"], "credits_lines": result.get("lines"), "credits_rounding": result.get("rounding"), "rates_version": result.get("rates_version"), "breakdown": result["breakdown"], "minutes": minutes, "resolution": resolution or format_options.DEFAULT_RESOLUTION, "model": result["model"],
           "credit_scale": result["scale"], "balance": balance, "enough": enough, "unlimited": unlimited, "eta_seconds": {"low": est["low"], "expected": est["expected"], "shown": est["shown"], "high": est["high"]}, "eta_parts": eta_parts(est, loc), "eta_model": est["model"], "capacity": cap,
           "limits": {"max_total": room, "plan": plan_id, "max_seconds": int(r["max_seconds"]) if r is not None else None, "max_minutes": round(int(r["max_seconds"]) / 60.0, 4) if r is not None else None,
                      "photos_per_video": room, "resolutions": list(r["resolutions"]) if r is not None else None},
           "attachments": {"photos": facts.photos, "videos": len(facts.videos), "sources": len(long_minutes), **({"cached_sources": sum(1 for c in cached_flags if c)} if cached_flags is not None else {}), **({"not_ready": facts.not_ready[:20]} if facts.not_ready else {})},
           "allowed": not issues, "issues": issues, "price_token": token, "price_token_expires_at": expires}
    if tpl:   # R393: what the server expanded, for the apps' chip and notes (`template_hard_kept` when the words tried to change a setting the person set)
        out["template"] = {"id": tpl["id"], "version": tpl["version"], "touched": tpl["touched"], "experimental": tpl["experimental"], "notes": templates.notes(tpl, read_edit, loc), "adaptation": "planned"}
    else:
        try:   # R393: a quiet suggestion from the attachment facts (docs/TEMPLATES_R387.md g); only where templates are on, never when a template is chosen
            if cfg.get("templates_enabled") is True:
                sug = template_suggest.suggest_template({"photos": facts.photos, "decks": 1 if options.get("deck") else 0,
                                                         "videos": [{"duration_s": v["source_s"], "has_speech": (len(str(v.get("speech") or "").split()) >= template_suggest.SPEECH_WORDS) or None} for v in facts.videos]},
                                                        str(body.get("prompt") or ""), available=[t["id"] for t in templates.visible_templates(cfg)], uploading=bool(facts.not_ready))
                if sug:
                    out["template_suggestion"] = {"template": sug["template"], "rule": sug["rule"], "line": sug["line"]["es" if loc.startswith("es") else "en"]}
        except Exception:   # noqa: BLE001
            logger.exception("QUOTE_TEMPLATE_SUGGEST_FAILED")
    if result.get("floor"):
        out["price_look"] = result["floor"]["class"]   # R321: the look this price is for (absent = today's price); an app that shows it can say why the number is higher
    if script.reason != "knob_off" and (script.mode != "ours" or script.source):   # slice 7: what the review shows ("Your text, as written (1 min 40 s)", or the one question) and the apps can read
        out["script_mode"] = script.view()
    if doc_resolved:   # R408: what the server decided for each document (role and mode with their source, pages, words) and what its pages cost: the chip and the calculator line read these
        out["documents"] = documents.view(doc_resolved, cfg)
    if options.get("deck"):   # R394: free, no credit change: the language the narration will be in and, when it differs from the slides', one quiet typed line (EN/ES); the slides are never translated
        out["narration"] = narration_language.quote_view(options.get("language"), str(body.get("prompt") or ""), sl.deck_language(user, options["deck"]), loc)
    if cutout_ref:   # R360: the cut-out of the person, its own line (returned when it falls back to the plain panel)
        cr = cutout_ledger(cutout_ref, int(result["scale"]))
        out["edit_cutout"] = {"credits": cr, "mode": route.get("cutout"), "per_minute_reference": float(cfg.get("cutout_credits_per_minute", plans.KNOBS["cutout_credits_per_minute"][0])), "refund_if_unavailable": True,
                              "experimental": experimental.cutout_is(route.get("cutout"), cfg)}
    if dub_ref:   # R365: the second voice, its own line (returned when it cannot be made)
        out["edit_dub"] = {"credits": dub_ledger(dub_ref, int(result["scale"])), "language": (route.get("dub") or {}).get("language"), "per_minute_reference": float(cfg.get("dub_credits_per_minute", plans.KNOBS["dub_credits_per_minute"][0])),
                           "refund_if_unavailable": True, "experimental": cfg.get("dub_experimental", True) is True}
    if lf_ref:   # 4 Dec 2026: the long-form voice, its own line (absent while the knob is off)
        out["voice_longform"] = {"credits": dub_ledger(lf_ref, int(result["scale"])), "voice": lf_voice, "per_minute_reference": float(cfg.get("longform_credits_per_minute", plans.KNOBS["longform_credits_per_minute"][0]))}
    if choice.get("voice_polish") == "on" or choice.get("voice_polish_tighten") == "on":   # R378: free (no credits, no price change); says whether the route really makes them (only a video that keeps the person's recording has a voice to polish)
        out["voice_polish"] = {"requested": choice.get("voice_polish") == "on", "applied": bool(route and route.get("polish") is True), "credits": 0,
                               **({"tighten_applied": bool(route and (route.get("trim") or {}).get("mode") == "clean" and (route.get("trim") or {}).get("fillers") is True)} if choice.get("voice_polish_tighten") == "on" else {})}
    if choice.get("soften") == "on":   # R392: free (no credits, no price change); says whether the route really makes it (only a video that keeps the person's recording has skin to soften)
        out["soften"] = {"requested": True, "applied": bool(route and route.get("soften") is True), "credits": 0, "experimental": True}
    if extra_scenes:   # R333: the quote shows the base and the extra-scenes line apart
        out["edit_extra_scenes"] = {"credits": extra_scenes, "base_credits": int(result["credits"]) - extra_scenes * int(result["scale"]), "refund_if_none": True}
    out.update(route_out)   # R314: `edit_route` {route, note?} and the server's line `edit_note`, only for a request that asks to keep the person's recording (released apps ignore both)
    if auto is not None:
        out["auto"] = auto   # R283: {minutes, seconds, recommended_minutes, reason, capped_by, nudge, asked_seconds, facts}; `minutes` above is the same number
    return json_response(200, out, {"Cache-Control": "private, no-store", "Content-Language": loc, **i18n.vary_headers()})


def eta_parts(est: Dict[str, Any], locale: str) -> List[Dict[str, Any]]:
    """R259: the quote's time per phase, for a 'Why about N min?' screen: [{phase, label (in the app's language), expected_s, low_s, high_s}]. The phases that take nothing are left out."""
    return [{"phase": p["phase"], "label": i18n.t(f"eta.phase.{p['phase']}", locale), "expected_s": p["expected_s"], "low_s": p["low_s"], "high_s": p["high_s"]} for p in est.get("phases") or [] if p["expected_s"] >= 5]


# ------------------------------------------------------------------------------------------------ Create
class PriceChanged(Exception):
    """Create must not charge: the price now is above what the person was shown (`reason`: changed, expired, token_invalid)."""

    def __init__(self, credits: int, quoted: Optional[int], reason: str):
        super().__init__(reason)
        self.credits, self.quoted, self.reason = credits, quoted, reason


def wants_facts(cfg: Dict[str, Any]) -> bool:
    """Create reads the attachments' records only where the price depends on them (v2). v1 charges by length alone: no extra read, nothing a released app does changes."""
    return plans.pricing_model(cfg) == "v2"


SHOWN_PREFIX = "priceshown:"   # the usage table rows of `_note_shown`: {user_id: 'priceshown:<user>', day: <fingerprint>}


def _note_shown(user: str, result: Dict[str, Any], cfg: Dict[str, Any], now: Optional[float] = None) -> None:
    """R321: remember that THIS person was just told THIS price for THIS request (the 409 `price_changed` carries the number and every app shows "The price is now N credits. Tap Create to go on.").
    Kept for the life of a quote (knob quote_token_ttl_s) in the usage table. Best effort: when it cannot be written the next Create answers 409 again, never a silent charge."""
    try:
        from common import usage
        t = int(time.time() if now is None else now)
        ttl = int(cfg.get("quote_token_ttl_s", 600))
        usage._table().put_item(Item={"user_id": SHOWN_PREFIX + user, "day": pricing.fingerprint(result), "credits": int(result["credits"]), "until": t + ttl, "ttl": t + ttl + 3600})
    except Exception:   # noqa: BLE001
        logger.warning("PRICE_SHOWN_NOTE_FAILED", exc_info=True)


def _was_shown(user: str, result: Dict[str, Any], now: Optional[float] = None) -> bool:
    """R321: did a 409 show this person at least this price for this very request (same facts, same look) within the life of a quote? Used once (the row is removed). Any problem reads as no."""
    try:
        from common import usage
        key = {"user_id": SHOWN_PREFIX + user, "day": pricing.fingerprint(result)}
        item = usage._table().get_item(Key=key).get("Item") or {}
        ok = bool(item) and int(item.get("until") or 0) >= int(time.time() if now is None else now) and int(item.get("credits") or 0) >= int(result["credits"])
        if ok:
            usage._table().delete_item(Key=key)
        return ok
    except Exception:   # noqa: BLE001
        logger.warning("PRICE_SHOWN_READ_FAILED", exc_info=True)
        return False


def price_for_create(user: str, minutes: float, resolution: Optional[str], facts: Optional[Facts], token: Any, cfg: Dict[str, Any], *, now: Optional[float] = None,
                     look: Optional[str] = None, extra_credits: int = 0, cutout_ref: int = 0, fields: str = "", dub_ref: int = 0, doc_ref: int = 0, pictures_ref: int = 0, lf_ref: int = 0, lf_voice: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    """(the credits Create charges, the fields the video row keeps). Raises PriceChanged.
    The rules (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md section 3):
      * no token: the price now (released apps; they computed it on the phone and v1 gives them the same number);
      * a valid token and the same facts: at most the quoted credits (a knob raised after the quote cannot raise it; a price that fell is charged lower);
      * a valid token and other facts, or an EXPIRED token (signature still valid): the price now when it is not above the quoted credits, else PriceChanged (nothing is charged, the app shows the new number);
      * a token that is malformed, tampered or another account's: PriceChanged (the number the person saw cannot be trusted).
    R321 `look` (the request's price class, common/price_floor.class_for_request; None = today's price, nothing below runs): a price the FLOOR raised is only ever charged when the person saw it:
      * the quote was for the same look (same facts): the rules above;
      * the quote was for another look, or there is no token (the app priced it on the phone, or sent no look to the quote): 409 `price_changed` with the price (reason `changed`, or
        `quote_required` without a token), and the price is remembered as shown (`_note_shown`); the SAME request sent again within the life of a quote is charged that price (rule `shown`).
        Every app already answers the 409 with "The price is now N credits. Tap Create to go on." and keeps the request, so no app release is needed for the price to be honest."""
    result = price_of(minutes, resolution, facts, cfg, look=look, extra_credits=extra_credits, cutout_ref=cutout_ref, fields=fields, dub_ref=dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)
    row: Dict[str, Any] = {}
    floored = bool(result.get("floor"))
    if token not in (None, ""):
        body, why = pricing.read_token(token, user, _mac, now=now)
        if body is None:
            raise PriceChanged(result["credits"], None, "token_invalid")
        quoted = int(body["c"])
        credits, rule = pricing.charge_for(result, body)
        if why == "expired" and rule == "quoted":   # the signature is valid, only the time has passed: a stale quote no longer pins the price, it only caps what can be charged
            credits, rule = (result["credits"], "changed_lower") if result["credits"] <= quoted else (result["credits"], "changed_higher")
        if rule == "changed_higher" and floored and _was_shown(user, result, now):
            credits, rule = int(result["credits"]), "shown"
        if rule == "changed_higher":
            if floored:
                _note_shown(user, result, cfg, now)
            raise PriceChanged(result["credits"], quoted, "expired" if why == "expired" else "changed")
        row["quoted_credits"], row["price_rule"] = quoted, rule
    elif floored and result["credits"] > price_of(minutes, resolution, facts, cfg, extra_credits=extra_credits, cutout_ref=cutout_ref, fields=fields, dub_ref=dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)["credits"]:   # no token and the floor raised the price: the phone showed today's price, so nothing is charged until the person saw this one
        if not _was_shown(user, result, now):
            _note_shown(user, result, cfg, now)
            raise PriceChanged(result["credits"], None, "quote_required")
        credits = int(result["credits"])
        row["price_rule"] = "shown"
    else:
        credits = int(result["credits"])
    if floored:
        row.update({"price_look": result["floor"]["class"], "price_floor_by": result["floor"]["by"]})   # R321: the row says which price class it paid (compare with `look.applied`)
    if lf_ref:   # 4 Dec 2026: the row says it paid the long-form voice (the margin report compares it with the engine the speech really used, `speech_engine`)
        row.update({"price_longform": dub_ledger(lf_ref, int(result["scale"])), **({"price_longform_voice": lf_voice} if lf_voice else {})})
    if result["model"] == "v2" or token not in (None, "") or result["scale"] != 1 or floored:   # v1 without a token keeps its row exactly as it always was
        row.update({"pricing_model": result["model"], "credit_scale": result["scale"], "net_credit_usd": float(cfg.get("net_credit_value_usd", 0.354))})
        if result["model"] == "v2":
            row["price_parts"] = ",".join(f"{p['kind']}={p['credits']}" for p in result["parts"])
    return credits, row


def ledger_movement(user: str, minutes: float, resolution: Optional[str], facts: Optional[Facts], cfg: Dict[str, Any], *, video_id: str, credits: int, client_request_id: Optional[str] = None,
                    look: Optional[str] = None, extra_credits: int = 0, cutout_ref: int = 0, fields: str = "", dub_ref: int = 0, doc_ref: int = 0, pictures_ref: int = 0, lf_ref: int = 0, lf_voice: Optional[str] = None) -> Any:
    """R262: the ledger movement of a Create charge: the price lines of the SAME `price_of` the charge came from (so the receipt can say how the number was made), the video, the request id, `quoted` = the credits that
    were charged (a quoted price that fell is charged lower: the lines then add up to the price now, `committed` is what was taken). None while the ledger is off: Create is then exactly what it was."""
    from common import ledger
    if not ledger.enabled(cfg):
        return None
    result = price_of(minutes, resolution, facts, cfg, look=look, extra_credits=extra_credits, cutout_ref=cutout_ref, fields=fields, dub_ref=dub_ref, doc_ref=doc_ref, pictures_ref=pictures_ref, lf_ref=lf_ref, lf_voice=lf_voice)
    mv = ledger.Movement.from_price(result, "video", video_id=video_id, client_request_id=client_request_id)
    mv.resolution = str(resolution or format_options.DEFAULT_RESOLUTION)
    return mv


def ledger_movement_retry(video_id: str, attempt: int, minutes: float, credits: int) -> Any:
    """R262: the ledger movement of a "Try again" charge (a new attempt of the same video: `c-<video>-r<n>`). No price lines (what it paid before is charged again); None while the ledger is off."""
    from common import ledger
    if not ledger.enabled():
        return None
    return ledger.Movement("video", video_id=video_id, attempt=attempt, quoted=int(credits), minutes=int(pricing.started_minutes(minutes)), scale=plans.credit_scale())


def retry_credits(item: Dict[str, Any], minutes: float, resolution: Optional[str], cfg: Optional[Dict[str, Any]] = None) -> int:
    """What 'Try again' charges. v1 (and any row made under v1): the price of the length, as always. A row made under v2: what it paid, in today's ledger unit (the person accepted that price; a retry never costs more)."""
    cfg = plans.config() if cfg is None else cfg
    if (str(item.get("pricing_model") or "") == "v2" or item.get("price_look") or item.get("reuse_kind") or item.get("shorts_of")) and item.get("credits_charged"):   # W3.3: a short pays its own price again   # W3.2: a video made from another one pays its own price again, never a new video's   # R321: a row that paid a look's floor pays the same again, whatever the knob says now
        was = max(1, int(item.get("credit_scale") or 1))
        return max(1, int(round(float(item["credits_charged"]) * plans.credit_scale(cfg) / was)))
    return wallet.credits_for_minutes(minutes, resolution)
