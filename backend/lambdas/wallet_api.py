"""GET /users/{user_id}/wallet : the user's credits (and grants today's free credits if due).
R262: the same function also answers GET /users/{user_id}/usage/{proxy+} (activity, receipt/{id}, summary: lambdas/usage_api.py), so the usage API costs ONE API Gateway resource and no new function.
R269: and GET / PUT / DELETE /users/{user_id}/ai-consent (the AI data consent: common/ai_consent.py, docs/AI_CONSENT_AND_REPORT_2026-11-30.md)."""
import json
import logging
from typing import Any, Dict

from botocore.exceptions import ClientError

from common import ai_consent, consents, free_grants, i18n, plans, wallet
from common.http import json_response
from common.identity import extract_cognito_sub

logger = logging.getLogger()


NO_STORE = {"Cache-Control": "no-store"}


def consent_route(event: Dict[str, Any], user: str, loc: str) -> Dict[str, Any]:
    """GET: the status (what the apps also read in `capabilities.ai_consent`). PUT {version, platform, app_version?}: agree. DELETE: withdraw. The caller is the verified account of the path."""
    method = str((event or {}).get("httpMethod") or "").upper()
    try:
        if method == "GET":
            return json_response(200, ai_consent.status(user, loc), NO_STORE)
        if method == "PUT":
            try:
                body = json.loads((event or {}).get("body") or "null")
            except (ValueError, TypeError):
                raise ai_consent.ConsentError(400, "bad_request", "consent.invalid") from None
            return json_response(200, ai_consent.give(user, body, loc), NO_STORE)
        if method == "DELETE":
            return json_response(200, ai_consent.withdraw(user, loc), NO_STORE)
        return json_response(405, {"message": "method not allowed"})
    except ai_consent.ConsentError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc), **e.extra}, NO_STORE)
    except ClientError:
        logger.exception("AI_CONSENT_FAILED (AWS)")
        return json_response(500, {"message": i18n.t("err.generic", loc)})
    except Exception:
        logger.exception("AI_CONSENT_FAILED")
        return json_response(500, {"message": i18n.t("err.generic", loc)})


def _wants_consents(event: Dict[str, Any]) -> bool:
    if ((event or {}).get("queryStringParameters") or {}).get("kind"):
        return True
    try:
        b = json.loads((event or {}).get("body") or "null")
    except (ValueError, TypeError):
        return False
    return isinstance(b, dict) and "kind" in b


def consents_route(event: Dict[str, Any], user: str, loc: str) -> Dict[str, Any]:
    """R351: GET /users/{user_id}/ai-consent?kind=all (photo_meta, terms, marketing: the same block as `capabilities.consents`). PUT {kind, version, platform, app_version?, confirmed?}: give. DELETE ?kind=photo_meta|marketing: withdraw."""
    method = str((event or {}).get("httpMethod") or "").upper()
    try:
        if method == "GET":
            return json_response(200, consents.status(user, loc), NO_STORE)
        if method == "PUT":
            try:
                body = json.loads((event or {}).get("body") or "null")
            except (ValueError, TypeError):
                raise consents.ConsentError(400, "bad_request", "consent.invalid") from None
            return json_response(200, consents.give(user, body, loc, event), NO_STORE)
        if method == "DELETE":
            return json_response(200, consents.withdraw(user, ((event or {}).get("queryStringParameters") or {}).get("kind"), loc), NO_STORE)
        return json_response(405, {"message": "method not allowed"})
    except consents.ConsentError as e:
        return json_response(e.status, {"code": e.code, "message": i18n.t(e.key, loc), **e.extra}, NO_STORE)
    except Exception:
        logger.exception("CONSENTS_FAILED")
        return json_response(500, {"message": i18n.t("err.generic", loc)})


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    if str((event or {}).get("resource") or "").endswith("/usage/{proxy+}"):
        import usage_api
        return usage_api.handler(event, context)
    loc = i18n.pick_locale(event)
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    user = extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user or path_user != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    if str((event or {}).get("resource") or "").endswith("/ai-consent"):   # R269: served here to add no function
        if _wants_consents(event):   # R351: the same resource carries the other consents (no new API resource: the main stack is near its limit): ?kind=all|photo_meta|marketing, or {kind} in the body
            return consents_route(event, user, loc)
        return consent_route(event, user, loc)
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    tz = str(headers.get("x-timezone") or "").strip() or None
    try:
        if plans.enabled():   # docs/PLANS.md: the plan, its limits, what is locked, and whether this account can make a free video now (a free credit is granted only after the eligibility step)
            body = wallet.balance(user, tz=tz, ctx=free_grants.context(event))
            body["free"]["message"] = i18n.t(f"plan.free.{body['free']['reason']}", loc) if body["free"]["reason"] else None
            return json_response(200, body)
        return json_response(200, wallet.balance(user, tz=tz))
    except Exception:
        logger.exception("wallet read failed")
        return json_response(500, {"message": i18n.t("wallet.read_failed", loc)})
