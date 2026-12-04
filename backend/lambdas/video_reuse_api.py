"""W3.2 (docs/MAKE_ANOTHER.md): "Make another" that REUSES a finished video. Served by the launcher function (sf_launcher.handler), no new route and no new permission:

  POST /users/{user}/videos/quote     {"reuse_of": "<video id>"}                                   -> 200 {"reuse": {...offer...}} (or {"reuse": null, "reason"}); read only
  POST /users/{user}/videos/generate  {"reuse": {"from": "<video id>", "kind": "shape", "aspect": "9:16"}, "credits": N, "client_request_id": "..."}
                                       {"reuse": {"from": "<video id>", "kind": "language", "language": "es"}, ...}    -> 202 {"video_id", "credits", ...} like Create

Rules: the knob `video_reuse_on` (off by default: the quote answers `reuse: null` and generate 409 `reuse_unavailable`); only the owner (another person's video is simply
not found); only a finished video whose stored plan is still there (the plan lives as long as the video: it is deleted with it and with the account); the price is
`common.video_reuse.price` and, when the app sends the `credits` it showed, never higher (409 `price_changed` with the new number). The new video is an ordinary video row
(own id, own folder, own credits, refunded by MarkFailed like any other) whose stored request carries `reuse`: the Plan step reads the first video's plan instead of planning.
"""
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common import exec_input, i18n, ledger, plans, safety, video_reuse, wallet
from common.http import json_response
from common.identity import extract_cognito_sub
from engine import format_options

logger = logging.getLogger()
_NS = uuid.UUID("6d1f3c3e-6a5b-4e0e-9b1f-7d0b7e5a2c11")   # client_request_id -> a stable new video id (a second tap starts nothing new)
_s3 = None
_sfn = None


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _get_plan(key: str) -> Optional[Dict[str, Any]]:
    global _s3
    _s3 = _s3 or boto3.client("s3")
    try:
        return json.loads(_s3.get_object(Bucket=os.environ["ASSETS_BUCKET"], Key=key)["Body"].read())
    except Exception:   # noqa: BLE001 - gone (deleted, cleared) or unreadable: nothing to reuse
        return None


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


def _plan_key_ok(item: Dict[str, Any]) -> Optional[str]:
    from engine import awsio
    key = str(item.get("plan_key") or "")
    return key if key.startswith(awsio.prefix(str(item["video_id"]))) and ".." not in key else None


def offer_for(item: Dict[str, Any], cfg: Dict[str, Any], plan: Optional[Dict[str, Any]] = None, *, read_plan: Any = None) -> Dict[str, Any]:
    if plan is None and not video_reuse.row_blockers(item):
        key = _plan_key_ok(item)
        plan = (read_plan or _get_plan)(key) if key else None
    aspects = [a for a in format_options.ready_aspects() if a in format_options.ASPECT_IDS]
    from common import look_choice
    from engine import reuse
    langs = [c for c in look_choice.stage_languages() if c in reuse.LANGUAGES]   # the stage's video languages that have a voice
    return video_reuse.offer(item, plan, cfg=cfg, aspects=aspects, languages=langs, labels=dict(format_options.LANGUAGE_LABELS),
                             aspect_labels={a["id"]: a["label"] for a in format_options.ASPECTS})


def quote_handler(event: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    user, bad = _auth(event, loc)
    if bad:
        return bad
    cfg = plans.config()
    if not video_reuse.enabled(cfg):
        return json_response(200, {"reuse": None, "reason": "off"})
    item = _source(user, body.get("reuse_of"))
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    off = offer_for(item, cfg)
    bal = wallet.balance(user)
    return json_response(200, {"reuse": {"video_id": item["video_id"], **off, "balance": int(bal.get("balance") or 0), "unlimited": bool(bal.get("unlimited"))}})


def _target(r: Dict[str, Any]) -> Tuple[str, str]:
    kind = str(r.get("kind") or "")
    to = str(r.get("aspect") if kind == "shape" else r.get("language") if kind == "language" else "")
    return kind, to


def start_handler(event: Dict[str, Any], user: str, body: Dict[str, Any], loc: str, *, tz: Optional[str] = None) -> Dict[str, Any]:
    """Create from a finished video. Auth, consent and the maintenance switch were checked by the launcher before this is called."""
    cfg = plans.config()
    r = body.get("reuse") if isinstance(body.get("reuse"), dict) else {}
    kind, to = _target(r)
    if not video_reuse.enabled(cfg):
        return json_response(409, {"code": "reuse_unavailable", "reason": "off", "message": i18n.t("reuse.unavailable", loc)})
    if kind not in ("shape", "language") or not to:
        return json_response(400, {"message": "'reuse' needs kind shape (with aspect) or language (with language)"})
    item = _source(user, r.get("from"))
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    st = safety.account_state(user)
    if st.stopped:
        return json_response(429 if st.status == "paused" else 403, st.body(loc))
    key = _plan_key_ok(item)
    plan = _get_plan(key) if key and not video_reuse.row_blockers(item) else None
    off = offer_for(item, cfg, plan)
    part = off.get(kind) or {}
    if not part.get("available") or to not in [o["id"] for o in part.get("options") or []]:
        return json_response(409, {"code": "reuse_unavailable", "reason": part.get("reason") or "not_offered", "message": i18n.t("reuse.unavailable", loc)})
    p = video_reuse.price(kind, off["seconds"], off["resolution"], cfg)
    credits = p["credits"]
    shown = body.get("credits")
    if isinstance(shown, int) and not isinstance(shown, bool) and shown < credits:
        return json_response(409, {"code": "price_changed", "message": i18n.t("plan.price_changed", loc, credits=credits), "credits": credits, "quoted": shown})
    crid = body.get("client_request_id")
    idem = isinstance(crid, str) and 8 <= len(crid) <= 64
    video_id = str(uuid.uuid5(_NS, f"{user}:{crid}")) if idem else str(uuid.uuid4())
    usage_day = time.strftime("%Y-%m-%d", time.gmtime())
    import plan_gate
    gate = plan_gate.begin(user, event)
    minutes = round(max(0.25, off["seconds"] / 60.0), 2)
    refused = plan_gate.check(gate, {"target_minutes": min(minutes, 12.0), "resolution": off["resolution"]}, loc, explicit_length=True, default_minutes=minutes)
    if refused:
        return refused
    mv = ledger.Movement("video", video_id=video_id, client_request_id=crid if idem else None, quoted=credits, minutes=p["minutes"], resolution=str(off["resolution"]),
                         lines=p["lines"], scale=plans.credit_scale(cfg), model="reuse") if ledger.enabled(cfg) else None
    try:
        if gate is not None:
            charged, refused = plan_gate.charge(gate, user, credits, loc, tz=tz, movement=mv)
            if refused:
                return refused
        else:
            charged = wallet.charge(user, credits, tz=tz, **({"movement": mv} if mv is not None else {}))
    except wallet.InsufficientCredits as e:
        return json_response(402, {"code": "insufficient_credits", "message": i18n.t("create.credits_needed", loc, needed=e.needed, balance=e.balance), "balance": e.balance, "needed": e.needed})
    src_req = exec_input.load_request(item)
    request = video_reuse.new_request(src_req, kind, to, src_id=str(item["video_id"]), plan_key=key or "", src_date=str(item.get("first_created_at") or item.get("created_at") or ""),
                                      seconds=off["seconds"], resolution=off["resolution"])
    row = {
        "video_id": video_id, "user_id": user, "prompt": str(item.get("prompt") or ""), "prompt_preview": str(item.get("prompt_preview") or item.get("title") or "")[:120],
        "status": "STARTED_PROCESSING", "usage_day": usage_day, "credits_charged": credits, "charge": json.dumps(charged or []), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "reuse_kind": kind, "reuse_of": str(item["video_id"]), "reuse_units": Decimal(str(p["units"])), "credit_scale": plans.credit_scale(cfg),
        **({"title": str(item["title"])} if kind == "shape" and item.get("title") else {}),
        **({"aspect": to} if kind == "shape" else ({"aspect": item["aspect"]} if item.get("aspect") else {})),
        **({"resolution": off["resolution"], "credits_multiplier": format_options.credits_multiplier(off["resolution"])} if format_options.credits_multiplier(off["resolution"]) != 1 else {}),
        **plan_gate.record(gate, credits), **exec_input.request_attrs(request),
    }
    global _sfn
    _sfn = _sfn or boto3.client("stepfunctions")
    try:
        _table().put_item(Item=row, **({"ConditionExpression": "attribute_not_exists(video_id)"} if idem else {}))
        _sfn.start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=video_id,
                             input=json.dumps(exec_input.strip({"user_id": user, "video_id": video_id, "usage_day": usage_day, "reuse": request["options"]["reuse"]})))   # ids only (R353); the plan keeps its own knobs
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code")
        wallet.refund(user, charged)
        plan_gate.give_back(gate)
        if code in ("ConditionalCheckFailedException", "ExecutionAlreadyExists"):
            return json_response(202, {"message": "workflow already started", "video_id": video_id})
        logger.exception("REUSE_START_FAILED video=%s", video_id)
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})
    except Exception:   # noqa: BLE001
        wallet.refund(user, charged)
        plan_gate.give_back(gate)
        logger.exception("REUSE_START_FAILED video=%s", video_id)
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})
    logger.info("REUSE_STARTED video=%s from=%s kind=%s to=%s credits=%s seconds=%s", video_id, item["video_id"], kind, to, credits, off["seconds"])
    return json_response(202, {"message": "workflow started", "video_id": video_id, "credits": credits, "reuse": {"from": item["video_id"], "kind": kind, "to": to}})
