"""The pay API (R279, docs/PAYMENTS_DESIGN_2026-11-30.md 3.9), web part: Stripe Checkout, the Customer Portal and the 14-day refund. Runs in the pay stack behind its own HTTP API with the main
API's Cognito sign-in; only the owner may call it (path user = token sub).

  GET  /users/{user_id}/purchases/web/options    what the plans page needs: the products on sale, the consent texts (versioned), who manages the plan, whether a withdrawal is open
  POST /users/{user_id}/purchases/web/checkout   {"sku": "pro_monthly", "consent": {"version": ..., "boxes": [true, true]}, "country"?: "GB"} -> {"url"} (Stripe Checkout, hosted)
  POST /users/{user_id}/purchases/web/portal     -> {"url"} (Stripe Customer Portal: card, invoices, switch plan, cancel)
  POST /users/{user_id}/purchases/web/withdraw   {"confirm": false} quotes; {"confirm": true, "order_id"?} refunds the unused share of a purchase made in the last 14 days and ends it

Everything answers 501 `purchases_unavailable` (as the main API's stub does today) until the knob `purchases_web_on` is true. The plan itself is never changed here: only Stripe's own
facts, arriving through the webhook and the worker, change a plan. This function reads, makes Stripe sessions, and moves money back on the person's own explicit request.
"""
import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from common import entitlements, i18n, pay_catalog, pay_consent, pay_engine, pay_stripe, plans
from common.http import json_response
from common.identity import extract_cognito_sub

logger = logging.getLogger()
_HEADERS = {"Access-Control-Allow-Methods": "GET,POST,OPTIONS", "Cache-Control": "no-store"}
_client = None


def client():
    global _client
    if _client is None:
        _client = pay_stripe.StripeClient(str(pay_stripe.load_secrets()["secret_key"]))
    return _client


def _iso(v: Optional[int]) -> Optional[str]:
    return None if v is None else datetime.fromtimestamp(int(v), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    raw = (event or {}).get("body")
    if not raw:
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def _claims(event: Dict[str, Any]) -> Dict[str, Any]:
    return (((event or {}).get("requestContext") or {}).get("authorizer") or {}).get("jwt", {}).get("claims") or {}


def options(user: str, loc: str, now: float, cfg: Dict[str, Any]) -> Dict[str, Any]:
    cat = pay_catalog.catalog()["skus"]
    ent = entitlements.effective(user, now=now, unlimited=False)
    q = pay_engine.withdraw_quote(user, now=now)
    return {"live": True, "tax_mode": cfg["pay_tax_mode"],
            "skus": [{"id": k, "kind": v["kind"], "plan": v.get("plan"), "interval": v.get("interval"), **({"prices": pay_catalog.sku_prices(v, cfg)} if v["kind"] == "plan" else {})} for k, v in cat.items() if v["active"]],
            "consent": pay_consent.texts(loc), "managed_by": ent["source"] if ent["plan"] != "free" and ent["state"] in ("active", "grace") else None,
            "can_manage": bool(pay_engine.customer_of(user)),
            "withdraw": {"eligible": bool(q.get("eligible")), "until": _iso(q.get("until")), "refund_minor": q.get("refund_minor"), "currency": q.get("currency"), "reason": q.get("reason")}}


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
    if action not in ("options", "checkout", "portal", "withdraw") or (action == "options") != (method == "GET"):
        return json_response(404, {"message": i18n.t("err.not_found", loc)}, _HEADERS)
    cfg = plans.config()
    if not cfg["purchases_web_on"]:   # the switch is OFF: the answer is today's
        return json_response(501, {"code": "purchases_unavailable", "message": i18n.t("plan.purchases_unavailable", loc), "can_upgrade": plans.PURCHASES_LIVE}, _HEADERS)
    try:
        if action == "options":
            return json_response(200, options(user, loc, now, cfg), _HEADERS)
        body = _body(event)
        if action == "checkout":
            country = str(body.get("country") or ((event.get("headers") or {}).get("cloudfront-viewer-country")) or "")[:2].upper()
            res = pay_stripe.create_checkout(client(), user, _claims(event).get("email"), str(body.get("sku") or ""), consent=body.get("consent"), locale=loc, currency=str(body.get("currency") or "")[:3] or None, country=country if len(country) == 2 else None,
                                             origin=os.environ["RETURN_ORIGIN"], now=now, cfg=cfg)
        elif action == "portal":
            res = pay_stripe.create_portal(client(), user, origin=os.environ["RETURN_ORIGIN"])
        else:
            order_id = str(body.get("order_id") or "") or None
            if body.get("confirm") is not True:
                q = pay_engine.quote_pack_withdrawal("web", order_id, now=now) if order_id else pay_engine.withdraw_quote(user, now=now)
                res = {"eligible": bool(q.get("eligible")), "until": _iso(q.get("until")), "refund_minor": q.get("refund_minor"), "currency": q.get("currency"), "reason": q.get("reason")}
            else:
                res = pay_stripe.withdraw(client(), user, order_id=order_id, now=now)
        return json_response(200, res, _HEADERS)
    except pay_stripe.PayError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc), **e.extra}, _HEADERS)
    except Exception:   # noqa: BLE001
        logger.exception("PAY_API_FAILED action=%s", action)
        return json_response(500, {"message": i18n.t("err.generic", loc)}, _HEADERS)
