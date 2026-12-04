"""W3.3 (docs/CLIP_SHORTS.md): "Make shorts" from a finished recording-led video. Served by the launcher function (sf_launcher.handler), no new route and no new permission:

  POST /users/{user}/videos/quote     {"shorts_of": "<video id>", "peek": true}  -> 200 {"shorts": {"status": "available" | "ready" | "none", ...}} (or {"shorts": null, "reason"}); no model call
  POST /users/{user}/videos/quote     {"shorts_of": "<video id>"}                -> 200 {"shorts": {"status": "ready", "clips": [...], "select_credits", "balance", ...}}: the moments
                                                                                    (ONE selection call the first time, kept on the video's row; every later ask reads it back)
  POST /users/{user}/videos/generate  {"shorts": {"from": "<video id>", "clips": ["c1", "c3"], "captions": true, "title_card": false, "brand": true|false|absent},
                                       "credits": N, "client_request_id": "..."}  -> 202 {"videos": [{"video_id", "clip"}], "credits"}

Rules: the knob `clip_shorts_on` (off by default: the quote answers `shorts: null`, generate 409 `shorts_unavailable`); only the owner (another person's video is not found); only a
finished recording-led video whose `recording.json` is still there (it lives as long as the video); the clips are ALWAYS the stored offer's (an app never sends times); the price is
`common.clip_shorts.price` and never higher than the `credits` the app showed (409 `price_changed`). Each short is an ordinary video row (own id, own folder, own credits, refunded by
MarkFailed like any other video) whose stored request carries `shorts`: the Plan step cuts the recording (engine/clip_shorts_plan.py), no planning call.
"""
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common import clip_shorts as C
from common import exec_input, i18n, ledger, plans, safety, wallet
from common.http import json_response
from common.identity import extract_cognito_sub

logger = logging.getLogger()
_NS = uuid.UUID("2a8e7f0c-5d1b-4c6e-9f3a-b7c1d0e4f512")   # (client_request_id, clip) -> a stable new video id (a second tap starts nothing new)
DONE = ("COMPLETE", "COMPLETED")
_s3 = None
_sfn = None


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _get_json(key: str) -> Optional[Dict[str, Any]]:
    global _s3
    _s3 = _s3 or boto3.client("s3")
    try:
        return json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=key)["Body"].read())
    except Exception:   # noqa: BLE001 - gone (deleted, cleared) or unreadable
        return None


def recording_key(video_id: str) -> str:
    return f"generation/v2/{video_id}/assets/recording.json"   # = understand_media.recording_key(video_id) (not imported: that module pulls the digest client)


def _auth(event: Dict[str, Any], loc: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    sub = extract_cognito_sub(event)
    path = ((event or {}).get("pathParameters") or {}).get("user_id")
    if not sub:
        return None, json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path or path != sub:
        return None, json_response(403, {"message": i18n.t("err.forbidden", loc)})
    return sub, None


def _source(user: str, vid: Any) -> Optional[Dict[str, Any]]:
    vid = str(vid or "")
    if not vid or "/" in vid or ".." in vid or len(vid) > 80:
        return None
    item = _table().get_item(Key={"video_id": vid}).get("Item")
    return item if item and str(item.get("user_id") or "") == user else None


def row_blockers(item: Dict[str, Any]) -> List[str]:
    """What the row alone says against shorts ([] = read the recording)."""
    out: List[str] = []
    if str(item.get("status") or "").upper() not in DONE or not item.get("video_uri"):
        out.append("not_finished")
    if item.get("shorts_of"):
        out.append("made_from_shorts")
    route = item.get("edit_route") if isinstance(item.get("edit_route"), dict) else {}
    if route.get("route") != "recording":
        out.append("not_recording")
    return out


def stored_offer(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        o = json.loads(item.get("shorts_offer") or "")
    except (TypeError, ValueError):
        return None
    return o if isinstance(o, dict) and o.get("version") == C.VERSION else None


def preview_times(item: Dict[str, Any], clips: List[Dict[str, Any]], read_json: Callable[[str], Optional[Dict[str, Any]]]) -> None:
    """`preview_t` of each clip: where its first second is in the FINISHED video (its plan's spine: a recording-led video may have been cut), None when it was cut out. Never raises."""
    try:
        from engine import awsio
        key = str(item.get("plan_key") or "")
        plan = read_json(key) if key.startswith(awsio.prefix(str(item["video_id"]))) and ".." not in key else None
        spine = (plan or {}).get("spine") or []
        for c in clips:
            t = C.to_output(spine, "R1", float(c["start_s"]) + 0.6) if spine else None
            c["preview_t"] = round(t, 2) if t is not None else None
    except Exception:   # noqa: BLE001 - a picture is a nicety
        for c in clips:
            c.setdefault("preview_t", None)


def ask_select(spent: Dict[str, float]) -> C.Ask:
    """The ONE selection call: the shorts role's model and effort, thinking off, the schema, the whole system prompt cached. Its cost goes to `spent['usd']`."""
    from common import model_roles
    from engine import llm

    def ask(system: str, user: str, max_tokens: int) -> str:
        model, effort = model_roles.shorts_model_and_effort()
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=model, effort=effort, thinking="off", output_format=C.SCHEMA, cache_whole_system=True)
        spent["usd"] = spent.get("usd", 0.0) + float(meta.get("cost_usd") or 0.0)
        logger.warning("SHORTS_SELECT model=%s tokens_in=%s tokens_out=%s usd=%.5f stop=%s", meta.get("model"), meta.get("tokens_in"), meta.get("tokens_out"), float(meta.get("cost_usd") or 0.0), meta.get("stop_reason"))
        return text
    return ask


def build_offer(item: Dict[str, Any], loc: str, *, read_json: Callable[[str], Optional[Dict[str, Any]]] = _get_json, ask: Optional[C.Ask] = None, spent: Optional[Dict[str, float]] = None
                ) -> Dict[str, Any]:
    """The stored offer of a source row, or a new one (the selection call through `ask`; None = the deterministic choice alone). The caller stores a new one."""
    rec = read_json(recording_key(str(item["video_id"])))
    if not isinstance(rec, dict) or rec.get("screened") is not True:   # the words were checked by the create flow's own text check when the recording was read (lv digest `whole`)
        return {"version": C.VERSION, "status": "none", "reason": "recording_gone", "clips": []}
    offer = C.propose(rec, ask=ask, ui_language=loc, screen=safety.screen)
    offer["cost_usd"] = round(float((spent or {}).get("usd") or 0.0), 6)
    preview_times(item, offer["clips"], read_json)
    offer["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return offer


def _save_offer(video_id: str, offer: Dict[str, Any]) -> None:
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET shorts_offer = :o, shorts_offer_usd = :c",
                             ExpressionAttributeValues={":o": json.dumps(offer, ensure_ascii=False, separators=(",", ":")), ":c": Decimal(str(offer.get("cost_usd") or 0))})
    except Exception:   # noqa: BLE001 - the offer is answered anyway; the next ask makes it again
        logger.exception("SHORTS_OFFER_SAVE_FAILED video=%s", video_id)


def _view(item: Dict[str, Any], offer: Dict[str, Any], cfg: Dict[str, Any], user: str) -> Dict[str, Any]:
    v = C.offer_view(offer, item.get("resolution"), cfg)
    pt = {c["id"]: c.get("preview_t") for c in offer.get("clips") or []}
    for c in v["clips"]:
        c["preview_t"] = pt.get(c["id"])
    bal = wallet.balance(user)
    return {"video_id": item["video_id"], **v, "captions": True, "balance": int(bal.get("balance") or 0), "unlimited": bool(bal.get("unlimited"))}


def quote_handler(event: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    user, bad = _auth(event, loc)
    if bad:
        return bad
    cfg = plans.config()
    if not C.enabled(cfg):
        return json_response(200, {"shorts": None, "reason": "off"})
    item = _source(user, body.get("shorts_of"))
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    blockers = row_blockers(item)
    if blockers:
        return json_response(200, {"shorts": None, "reason": blockers[0]})
    offer = stored_offer(item)
    if body.get("peek") is True:   # the watch page asks whether to show the entry: no model call, nothing written
        if offer:
            return json_response(200, {"shorts": _view(item, offer, cfg, user)})
        return json_response(200, {"shorts": {"video_id": item["video_id"], "status": "available"}})
    if offer is None:
        if safety.account_state(user).stopped:
            return json_response(200, {"shorts": None, "reason": "paused"})
        spent: Dict[str, float] = {}
        offer = build_offer(item, loc, ask=ask_select(spent), spent=spent)
        if offer.get("reason") != "recording_gone":
            _save_offer(str(item["video_id"]), offer)
        logger.warning("SHORTS_OFFER video=%s status=%s how=%s clips=%s dropped=%s usd=%.5f error=%s", item["video_id"], offer.get("status"), offer.get("how"), len(offer.get("clips") or []),
                       json.dumps(offer.get("dropped") or []), float(offer.get("cost_usd") or 0), offer.get("model_error") or "-")
    return json_response(200, {"shorts": _view(item, offer, cfg, user)})


def clean_request(raw: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    """The `shorts` object of a generate body -> ({from, clips, captions, title_card, brand}, '') or (None, what is wrong). Unknown keys are ignored."""
    if not isinstance(raw, dict):
        return None, "'shorts' must be an object"
    src = raw.get("from")
    clips = raw.get("clips")
    if not isinstance(src, str) or not src:
        return None, "'shorts.from' must be a video id"
    if not isinstance(clips, list) or not clips or len(clips) > C.MAX_CLIPS or not all(isinstance(c, str) and c.startswith("c") and c[1:].isdigit() for c in clips) or len(set(clips)) != len(clips):
        return None, f"'shorts.clips' must be 1 to {C.MAX_CLIPS} different clip ids"
    out = {"from": src, "clips": list(clips), "captions": raw.get("captions") is not False, "title_card": raw.get("title_card") is True}
    if "brand" in raw and raw["brand"] is not None:
        if not isinstance(raw["brand"], bool):
            return None, "'shorts.brand' must be true or false"
        out["brand"] = raw["brand"]
    return out, ""


def new_request(req: Dict[str, Any], clip: Dict[str, Any], *, src_id: str, src_date: str, resolution: Any) -> Dict[str, Any]:
    """The stored request of one short (what "Try again" repeats): the frame, the switches and `shorts` (where in the recording, from which video). No request text."""
    opts: Dict[str, Any] = {"aspect": "9:16", "platform": "other", "captions": bool(req["captions"]), "music": "off", "target_minutes": round(max(0.25, float(clip["seconds"]) / 60.0), 2),
                            "shorts": {"from": src_id, "clip": clip["id"], "start_s": float(clip["start_s"]), "end_s": float(clip["end_s"]), "title": clip["title"],
                                       "captions": bool(req["captions"]), "title_card": bool(req["title_card"]), "src_date": src_date[:10]}}
    if resolution:
        opts["resolution"] = str(resolution)
    return {"options": opts, "library_media": []}


def start_handler(event: Dict[str, Any], user: str, body: Dict[str, Any], loc: str, *, tz: Optional[str] = None) -> Dict[str, Any]:
    """Make the ticked shorts. Auth, consent and the maintenance switch were checked by the launcher before this is called."""
    cfg = plans.config()
    if not C.enabled(cfg):
        return json_response(409, {"code": "shorts_unavailable", "reason": "off", "message": i18n.t("shorts.unavailable", loc)})
    req, err = clean_request(body.get("shorts"))
    if not req:
        return json_response(400, {"message": err})
    item = _source(user, req["from"])
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    st = safety.account_state(user)
    if st.stopped:
        return json_response(429 if st.status == "paused" else 403, st.body(loc))
    offer = stored_offer(item) if not row_blockers(item) else None
    by_id = {c["id"]: c for c in (offer or {}).get("clips") or []}
    if not offer or any(c not in by_id for c in req["clips"]) or _get_json(recording_key(str(item["video_id"]))) is None:
        return json_response(409, {"code": "shorts_unavailable", "reason": "not_offered", "message": i18n.t("shorts.unavailable", loc)})
    chosen = [by_id[c] for c in req["clips"]]
    resolution = item.get("resolution")
    p = C.price([c["seconds"] for c in chosen], resolution, cfg)
    shown = body.get("credits")
    if isinstance(shown, int) and not isinstance(shown, bool) and shown < p["credits"]:
        return json_response(409, {"code": "price_changed", "message": i18n.t("plan.price_changed", loc, credits=p["credits"]), "credits": p["credits"], "quoted": shown})
    bal = wallet.balance(user)
    if not bal.get("unlimited") and int(bal.get("balance") or 0) < p["credits"]:
        return json_response(402, {"code": "insufficient_credits", "message": i18n.t("create.credits_needed", loc, needed=p["credits"], balance=int(bal.get("balance") or 0)),
                                   "balance": int(bal.get("balance") or 0), "needed": p["credits"]})
    crid = body.get("client_request_id")
    idem = isinstance(crid, str) and 8 <= len(crid) <= 64
    usage_day = time.strftime("%Y-%m-%d", time.gmtime())
    import plan_gate
    import sf_launcher
    src_date = str(item.get("first_created_at") or item.get("created_at") or "")
    started: List[Dict[str, str]] = []
    total = 0
    global _sfn
    _sfn = _sfn or boto3.client("stepfunctions")
    for n, (clip, credits) in enumerate(zip(chosen, p["per_clip"])):
        credits = credits + (p["select"] if n == 0 else 0)   # the selection call is paid once, by the first short of the make
        units = p["per_units"][n] + (p["select_units"] if n == 0 else 0.0)
        video_id = str(uuid.uuid5(_NS, f"{user}:{crid}:{clip['id']}")) if idem else str(uuid.uuid4())
        request = new_request(req, clip, src_id=str(item["video_id"]), src_date=src_date, resolution=resolution)
        options = request["options"]
        gate = plan_gate.begin(user, event)
        refused = plan_gate.check(gate, {"target_minutes": options["target_minutes"], "resolution": resolution}, loc, explicit_length=True, default_minutes=options["target_minutes"])
        if refused:
            return refused if not started else json_response(202, {"videos": started, "credits": total, "stopped": "plan_limit"})
        wm_asked = False
        bad_wm = sf_launcher.apply_watermark(user, options, loc)
        if bad_wm:
            return bad_wm if not started else json_response(202, {"videos": started, "credits": total, "stopped": "watermark"})
        if "brand" in req:
            options["brand"] = req["brand"]
        sf_launcher.apply_brand(user, options, wm_asked)
        mv = ledger.Movement("video", video_id=video_id, client_request_id=f"{crid}:{clip['id']}" if idem else None, quoted=credits, minutes=C.started_minutes(clip["seconds"]),
                             resolution=str(resolution or "1080p"), lines=p["lines"] if n == 0 else p["lines"][:1], scale=plans.credit_scale(cfg), model="shorts") if ledger.enabled(cfg) else None
        try:
            if gate is not None:
                charged, refused = plan_gate.charge(gate, user, credits, loc, tz=tz, movement=mv)
                if refused:
                    return refused if not started else json_response(202, {"videos": started, "credits": total, "stopped": "credits"})
            else:
                charged = wallet.charge(user, credits, tz=tz, **({"movement": mv} if mv is not None else {}))
        except wallet.InsufficientCredits as e:
            if started:
                return json_response(202, {"videos": started, "credits": total, "stopped": "credits"})
            return json_response(402, {"code": "insufficient_credits", "message": i18n.t("create.credits_needed", loc, needed=e.needed, balance=e.balance), "balance": e.balance, "needed": e.needed})
        sel_usd = float(offer.get("cost_usd") or 0.0) if n == 0 else 0.0
        row = {
            "video_id": video_id, "user_id": user, "prompt": "", "prompt_preview": str(clip["title"])[:120], "title": str(clip["title"]),
            "status": "STARTED_PROCESSING", "usage_day": usage_day, "credits_charged": credits, "charge": json.dumps(charged or []), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "aspect": "9:16", "shorts_of": str(item["video_id"]), "shorts_clip": clip["id"], "shorts_units": Decimal(str(round(units, 4))), "credit_scale": plans.credit_scale(cfg),
            "edit_route": {"route": "recording", "shorts": True},
            **({"cost_usd": Decimal(str(round(sel_usd, 6))), "c_shorts_select": Decimal(str(round(sel_usd, 6)))} if sel_usd > 0 else {}),
            **({"resolution": str(resolution)} if resolution else {}),
            **plan_gate.record(gate, credits), **exec_input.request_attrs(request),
        }
        try:
            _table().put_item(Item=row, **({"ConditionExpression": "attribute_not_exists(video_id)"} if idem else {}))
            _sfn.start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=video_id,
                                 input=json.dumps(exec_input.strip({"user_id": user, "video_id": video_id, "usage_day": usage_day, "locale": loc, **options})))   # ids and switches only (R353)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            wallet.refund(user, charged)
            plan_gate.give_back(gate)
            if code in ("ConditionalCheckFailedException", "ExecutionAlreadyExists"):
                started.append({"video_id": video_id, "clip": clip["id"]})
                continue
            logger.exception("SHORTS_START_FAILED video=%s", video_id)
            return json_response(500, {"message": i18n.t("create.start_failed", loc)}) if not started else json_response(202, {"videos": started, "credits": total, "stopped": "error"})
        except Exception:   # noqa: BLE001
            wallet.refund(user, charged)
            plan_gate.give_back(gate)
            logger.exception("SHORTS_START_FAILED video=%s", video_id)
            return json_response(500, {"message": i18n.t("create.start_failed", loc)}) if not started else json_response(202, {"videos": started, "credits": total, "stopped": "error"})
        total += credits
        started.append({"video_id": video_id, "clip": clip["id"]})
        logger.info("SHORTS_STARTED video=%s from=%s clip=%s credits=%s seconds=%s", video_id, item["video_id"], clip["id"], credits, clip["seconds"])
    try:
        _table().update_item(Key={"video_id": str(item["video_id"])}, UpdateExpression="ADD shorts_made :n", ExpressionAttributeValues={":n": len(started)})
    except Exception:   # noqa: BLE001 - a count for the margin report
        logger.exception("SHORTS_COUNT_FAILED video=%s", item["video_id"])
    return json_response(202, {"message": "workflow started", "videos": started, "credits": total})
