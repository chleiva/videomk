"""The brand kit (docs/BRAND_KIT.md). The caller is the verified Cognito `sub` and nothing else; every field is validated here, whatever the app checked.

It is served on the watermark's routes with the query `kit=brand` (the stack is at its resource limit: no new route exists; `watermark_api.handler` hands the request over):

  GET    /users/{user_id}/watermark?kit=brand        the saved brand (+ whether a logo is stored and a 5 minute link to it, + what each theme draws from the colour) and what may be chosen
  PUT    /users/{user_id}/watermark?kit=brand        save it: {colour "#RRGGBB", font, closing_card, line, corner_logo}  (colour required; unknown fields refused)
  DELETE /users/{user_id}/watermark?kit=brand        remove the brand (and the logo, unless the saved watermark is the person's own logo, which needs the same file)
  PUT    /users/{user_id}/watermark/logo?kit=brand   {"data": "<base64 of a PNG, JPEG or SVG up to 2 MB>"}  every plan; the same checks and the same stored file as the watermark logo
  DELETE /users/{user_id}/watermark/logo?kit=brand   remove the logo (a saved 'own logo' watermark then falls back, as without the query)
"""
import base64
import binascii
import json
import logging
from typing import Any, Dict

from botocore.exceptions import ClientError

from common import brand_store as store, i18n, usage, watermark_store as wm_store
from common.http import json_response
from common.identity import extract_cognito_sub
from engine import brand_spec as bs

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_BODY = 3 * 1024 * 1024        # 2 MB of image is 2.8 MB as base64
MAX_SETTINGS_BODY = 4096          # the settings themselves are a few short fields
_HEADERS = {"Access-Control-Allow-Methods": "GET,PUT,DELETE,OPTIONS"}
_FIELD_KEYS = {"colour": "wm.brand.colour", "font": "wm.brand.font", "line": "wm.brand.line"}


def _body(event: Dict[str, Any], limit: int) -> Dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            raise store.BrandError(400, "wm.brand.invalid", "invalid") from None
    if len(raw.encode("utf-8", "ignore")) > limit:
        if limit == MAX_BODY:
            raise store.BrandError(400, "wm.logo_size", "logo_too_big", mb=2)
        raise store.BrandError(400, "wm.brand.invalid", "invalid")
    try:
        body = json.loads(raw or "{}")
    except (ValueError, TypeError):
        raise store.BrandError(400, "wm.brand.invalid", "invalid") from None
    if not isinstance(body, dict):
        raise store.BrandError(400, "wm.brand.invalid", "invalid")
    return body


def view(user: str, loc: str) -> Dict[str, Any]:
    return {"brand": store.public_profile(user), "capabilities": store.capabilities(user, loc, with_state=False)}


def route(event: Dict[str, Any], user: str, loc: str) -> Dict[str, Any]:
    res, method = event.get("resource") or "", event.get("httpMethod") or ""
    base = "/users/{user_id}/watermark"
    if res == base and method == "GET":
        return view(user, loc)
    if res == base and method == "PUT":
        try:
            prof = bs.parse(_body(event, MAX_SETTINGS_BODY), strict=True)
        except bs.BrandError as e:
            raise store.BrandError(400, _FIELD_KEYS.get(e.field, "wm.brand.invalid"), f"brand_{e.field}" if e.field in _FIELD_KEYS else "invalid", n=bs.LINE_MAX) from None
        if prof["corner_logo"] and not store.corner_logo_allowed(user):
            raise store.BrandError(403, "wm.brand.corner_plan", "brand_corner_plan")
        store.put_profile(user, prof)
        return view(user, loc)
    if res == base and method == "DELETE":
        store.delete_profile(user)
        if not store.logo_in_use_by_watermark(user):
            wm_store.delete_logo(user)
        return view(user, loc)
    if res == f"{base}/logo" and method == "PUT":
        try:
            usage.consume(f"wmlogo:{user}", limit=store.LOGO_UPLOADS_PER_DAY)
        except usage.QuotaExceeded:
            raise store.BrandError(429, "wm.rate_limited", "rate_limited") from None
        b64 = _body(event, MAX_BODY).get("data")
        if not isinstance(b64, str):
            raise store.BrandError(400, "wm.brand.invalid", "invalid")
        try:
            data = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raise store.BrandError(400, "wm.logo_type", "logo_type") from None
        try:
            wm_store.put_logo(user, data)   # type from the content, size and pixel limits, SVG refused if it can fetch or run anything, decoded and re-encoded: docs/WATERMARK.md section 7
        except wm_store.WatermarkError as e:
            raise store.BrandError(e.status, e.key, e.code, **e.params) from None
        return view(user, loc)
    if res == f"{base}/logo" and method == "DELETE":
        wm_store.delete_logo(user)
        try:
            wprof = wm_store.get_profile(user)
            if wprof.get("mode") == "custom":   # a saved 'own logo' watermark without a logo would be a dead setting (the same rule as DELETE /watermark/logo)
                wm_store.put_profile(user, {"mode": "videomk", **{k: v for k, v in wprof.items() if k in ("position", "opacity", "size")}})
        except ClientError:
            logger.exception("BRAND_LOGO_REMOVED_WATERMARK_NOT_RESET")
        return view(user, loc)
    raise store.BrandError(404, "err.not_found")


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    user = extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)}, _HEADERS)
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    if not path_user or path_user != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)}, _HEADERS)
    if not store.enabled():
        return json_response(404, {"message": i18n.t("err.not_found", loc)}, _HEADERS)
    try:
        wm_store.check_user(user)
        return json_response(200, route(event, user, loc), {**_HEADERS, "Cache-Control": "no-store"})
    except store.BrandError as e:
        return json_response(e.status, {"message": i18n.t(e.key, loc, **e.params), **({"code": e.code} if e.code else {})}, {**_HEADERS, **({"Retry-After": "3600"} if e.status == 429 else {})})
    except wm_store.WatermarkError as e:
        return json_response(e.status, {"message": i18n.t(e.key, loc, **e.params), **({"code": e.code} if e.code else {})}, _HEADERS)
    except ClientError:
        logger.exception("BRAND_FAILED (AWS)")
        return json_response(500, {"message": i18n.t("err.generic", loc)}, _HEADERS)
    except Exception:
        logger.exception("BRAND_FAILED")   # never the image or the settings in the log line
        return json_response(500, {"message": i18n.t("err.generic", loc)}, _HEADERS)
