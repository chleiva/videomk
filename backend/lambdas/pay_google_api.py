"""The pay API, Google Play part (R280, docs/PAYMENTS_DESIGN_2026-11-30.md 3.5 and 3.9). Runs in the pay stack behind its own HTTP API with the main API's Cognito sign-in; only the owner may call it
(path user = token sub).

  POST /users/{user_id}/purchases/google/prepare   -> {obfuscated_account_id, can_buy, managed_by, package_name}: what the app passes to `setObfuscatedAccountId`; 409 `plan_managed_elsewhere` when
                                                      another channel runs the plan
  POST /users/{user_id}/purchases/google/verify    {"purchase_token": "..."} -> the token is checked with Google, granted, acknowledged (the app never says what it bought: the product comes from Google)
  POST /users/{user_id}/purchases/google/restore   {"purchases": [{"purchase_token": "..."}, ...]} (at most 10, from `queryPurchasesAsync`) -> one result per token, the same checks as verify

Everything answers 501 `purchases_unavailable` until the knob `purchases_google_on` is true. Refusals have stable codes the app maps to text: verification_failed, belongs_to_another_account,
plan_managed_elsewhere, rate_limited, store_unavailable.
"""
import json
import logging
import time
from typing import Any, Dict

from common import i18n, pay_engine, pay_google, pay_metrics, plans
from common.http import json_response
from common.identity import extract_cognito_sub
from common.pay_stripe import PayError

logger = logging.getLogger()
_HEADERS = {"Access-Control-Allow-Methods": "POST,OPTIONS", "Cache-Control": "no-store"}
_client = None


def client():
    global _client
    if _client is None:
        _client = pay_google.GoogleClient(pay_google.load_secrets())
    return _client


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    raw = (event or {}).get("body")
    if not raw:
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    now = time.time()
    user = extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)}, _HEADERS)
    params = (event or {}).get("pathParameters") or {}
    if not params.get("user_id") or params["user_id"] != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)}, _HEADERS)
    action = str(params.get("action") or "")
    method = str(((event.get("requestContext") or {}).get("http") or {}).get("method") or event.get("httpMethod") or "POST").upper()
    if action not in ("prepare", "verify", "restore") or method != "POST":
        return json_response(404, {"message": i18n.t("err.not_found", loc)}, _HEADERS)
    cfg = plans.config()
    if not cfg["purchases_google_on"]:   # the switch is OFF: the answer is today's
        return json_response(501, {"code": "purchases_unavailable", "message": i18n.t("plan.purchases_unavailable", loc), "can_upgrade": plans.PURCHASES_LIVE}, _HEADERS)
    try:
        secrets = pay_google.load_secrets()
        if action == "prepare":
            return json_response(200, pay_google.prepare(user, secrets, now=now), _HEADERS)
        body = _body(event)
        if action == "verify":
            tokens = [str(body.get("purchase_token") or "")]
        else:
            items = body.get("purchases")
            tokens = [str((p or {}).get("purchase_token") or "") for p in items if isinstance(p, dict)] if isinstance(items, list) else []
            if not tokens or len(tokens) > pay_google.MAX_RESTORE:
                raise PayError(400, "verification_failed", "plan.pay.verification_failed")
        if not pay_engine.rate_ok(user, "gverify", pay_google.VERIFY_PER_HOUR, now=now):
            pay_metrics.emit("RateLimited", dims={"channel": "google"})
            raise PayError(429, "rate_limited", "plan.pay.rate_limited")
        results = []
        for token in tokens:
            try:
                results.append({"ok": True, **pay_google.verify_purchase(client(), user, token, secrets, now=now)})
            except PayError as e:
                if action == "verify":
                    raise
                results.append({"ok": False, "code": e.code, "message": i18n.t(e.key, loc)})   # a restore reports each purchase on its own
        return json_response(200, results[0] if action == "verify" else {"results": results}, _HEADERS)
    except PayError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc), **e.extra}, _HEADERS)
    except Exception:   # noqa: BLE001
        logger.exception("PAY_GOOGLE_API_FAILED action=%s", action)
        return json_response(500, {"message": i18n.t("err.generic", loc)}, _HEADERS)
