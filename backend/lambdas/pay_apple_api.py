"""The pay API, Apple part (R282, docs/PAYMENTS_DESIGN_2026-11-30.md 3.4 and 3.9). Runs in the pay stack behind its own HTTP API with the main API's Cognito sign-in; only the owner may call it
(path user = token sub).

  POST /users/{user_id}/purchases/apple/prepare   -> {app_account_token, can_buy, managed_by, current, bundle_id}: the `appAccountToken` to pass to StoreKit (the account id itself); 409 `plan_managed_elsewhere`
                                                     when another channel runs the plan
  POST /users/{user_id}/purchases/apple/verify    {"signed_transaction": "<JWS>"} (or {"signed_transactions": ["<JWS>"]}, one) -> the transaction is checked, Apple is asked, the plan is granted. The app calls
                                                     `transaction.finish()` only after a 200
  POST /users/{user_id}/purchases/apple/restore   {"signed_transactions": ["<JWS>", ...]} (at most 10, from `Transaction.currentEntitlements`) -> one result per transaction, the same checks as verify

Everything answers 501 `purchases_unavailable` until the knob `purchases_apple_on` is true. Refusals have stable codes the app maps to text: verification_failed, belongs_to_another_account,
plan_managed_elsewhere, rate_limited, store_unavailable.
"""
import json
import logging
import time
from typing import Any, Dict, List

from common import i18n, pay_apple, pay_engine, pay_metrics, plans
from common.http import json_response
from common.identity import extract_cognito_sub
from common.pay_stripe import PayError

logger = logging.getLogger()
_HEADERS = {"Access-Control-Allow-Methods": "POST,OPTIONS", "Cache-Control": "no-store"}
_client = None
_decoder = None


def decoder():
    global _decoder
    if _decoder is None:
        _decoder = pay_apple.make_decoder(pay_apple.load_secrets())
    return _decoder


def client():
    global _client
    if _client is None:
        _client = pay_apple.AppleClient(pay_apple.load_secrets(), decoder())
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


def _transactions(body: Dict[str, Any]) -> List[str]:
    many = body.get("signed_transactions")
    if isinstance(many, list):
        return [str(t) for t in many if isinstance(t, str)]
    one = body.get("signed_transaction")
    return [one] if isinstance(one, str) else []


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
    if not cfg["purchases_apple_on"]:   # the switch is OFF: the answer is today's
        return json_response(501, {"code": "purchases_unavailable", "message": i18n.t("plan.purchases_unavailable", loc), "can_upgrade": plans.PURCHASES_LIVE}, _HEADERS)
    try:
        secrets = pay_apple.load_secrets()
        if action == "prepare":
            return json_response(200, pay_apple.prepare(user, secrets, now=now), _HEADERS)
        items = _transactions(_body(event))
        if action == "verify":
            items = items[:1]
        if not items or len(items) > pay_apple.MAX_RESTORE:
            raise PayError(400, "verification_failed", "plan.pay.verification_failed")
        if not pay_engine.rate_ok(user, "averify", pay_apple.VERIFY_PER_HOUR, now=now):
            pay_metrics.emit("RateLimited", dims={"channel": "apple"})
            raise PayError(429, "rate_limited", "plan.pay.rate_limited")
        results = []
        for jws in items:
            try:
                results.append({"ok": True, **pay_apple.verify_purchase(client(), decoder(), user, jws, now=now)})
            except PayError as e:
                if action == "verify":
                    raise
                results.append({"ok": False, "code": e.code, "message": i18n.t(e.key, loc)})   # a restore reports each transaction on its own
        return json_response(200, results[0] if action == "verify" else {"results": results}, _HEADERS)
    except PayError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc), **e.extra}, _HEADERS)
    except Exception:   # noqa: BLE001
        logger.exception("PAY_APPLE_API_FAILED action=%s", action)   # never the transaction: it names the account and the purchase
        return json_response(500, {"message": i18n.t("err.generic", loc)}, _HEADERS)
