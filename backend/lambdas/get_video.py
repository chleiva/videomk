import json
import os
import logging
from functools import lru_cache
from typing import Any, Dict, Optional, Tuple

import boto3
from botocore.exceptions import ClientError
from botocore.config import Config

from common import delivery, eta, experimental, experimental_refund, grace, i18n, making, recovery

try:
    # Reuse validation semantics from generation flow
    from generate_video.auth import validate_user_id
except Exception:
    def validate_user_id(user_id: Optional[str]) -> None:
        if not user_id:
            raise ValueError("user_id is required")


def _parse_s3_uri(s3_uri: str) -> Tuple[str, str]:
    # s3://bucket/key
    if not (isinstance(s3_uri, str) and s3_uri.startswith("s3://")):
        raise ValueError("video_uri is not a valid s3 uri")
    rest = s3_uri[len("s3://") :]
    bucket, _, key = rest.partition("/")
    if not bucket or not key:
        raise ValueError("video_uri missing bucket or key")
    return bucket, key


@lru_cache(maxsize=8)
def _bucket_region(bucket: str) -> str:
    """Bucket region never changes: look it up once per container, not per request."""
    try:
        loc = boto3.client("s3", region_name="us-east-1").get_bucket_location(Bucket=bucket).get("LocationConstraint")
        return loc or "us-east-1"
    except Exception:
        return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"


def _plain(v: Any) -> Any:
    """A stored value as JSON can carry it (the table returns numbers as Decimal)."""
    from decimal import Decimal

    if isinstance(v, Decimal):
        return int(v) if v % 1 == 0 else float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_plain(x) for x in v]
    return v


def _json_response(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,OPTIONS",
        },
        "body": json.dumps(body),
    }


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    # Extract path params and Cognito identity
    path_params = (event or {}).get("pathParameters") or {}
    path_user_id = path_params.get("user_id")
    video_id = path_params.get("video_id")

    # Require auth and exact match with path user
    auth_user_id: Optional[str] = None
    try:
        rc = (event or {}).get("requestContext") or {}
        authz = rc.get("authorizer") or {}
        claims = authz.get("claims") or {}
        if isinstance(claims, dict):
            auth_user_id = (claims.get("sub") or claims.get("cognito:username"))
        if not auth_user_id:
            jwt = authz.get("jwt") or {}
            jwt_claims = jwt.get("claims") or {}
            if isinstance(jwt_claims, dict):
                auth_user_id = (jwt_claims.get("sub") or jwt_claims.get("cognito:username"))
    except Exception:
        auth_user_id = None

    logging.info("get_video identity: auth_user_id=%s path_user_id=%s", auth_user_id, path_user_id)

    if not path_user_id:
        return _json_response(400, {"message": "Missing required path parameter 'user_id'"})
    loc = i18n.pick_locale(event)
    if not auth_user_id:
        return _json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if auth_user_id != path_user_id:
        return _json_response(403, {"message": i18n.t("err.forbidden", loc)})

    user_id = path_user_id
    try:
        validate_user_id(user_id)
    except Exception as e:
        return _json_response(400, {"message": str(e)})

    if not video_id:
        return _json_response(400, {"message": "Missing required path parameter 'video_id'"})

    table_name = os.environ.get("VIDEOS_TABLE")
    if not table_name:
        return _json_response(500, {"message": "Server configuration error: VIDEOS_TABLE not set"})

    # Fetch the item
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)
    try:
        resp = table.get_item(Key={"video_id": video_id})
        item = resp.get("Item") or {}
    except ClientError:
        return _json_response(500, {"message": i18n.t("video.get_failed", loc)})

    if not item:
        return _json_response(404, {"message": i18n.t("video.not_found", loc)})

    # Ownership check
    owner = item.get("user_id")
    if owner and owner != user_id:
        return _json_response(403, {"message": i18n.t("err.forbidden", loc)})

    status = (item.get("status") or "").upper()
    video_uri = item.get("video_uri")
    if not video_uri:
        # If not complete yet, signal progress
        body: Dict[str, Any] = {"message": i18n.t("video.not_ready", loc), "status": status}
        mk = making.for_owner(item, user_id, loc)   # the same Making status the list carries, for a screen that follows one video (the owner only: checked above)
        if mk:
            body["making"] = mk
        body.update(making.prepare_view(item, loc))   # R192: phase "preparing", skipped_media
        body.update(eta.fields(item, loc, cfg=eta.runtime_cfg()))   # how long it is expected to take, by length and resolution (common/eta.py); {} when it is not being made
        body.update(grace.card_fields(item))   # R264: `grace` {state: counting | held | started, ends_at, hold_ends_at, credits, server_now, ...} and `phase: "grace"` while nothing paid has started; `pay_rules: "v3"` on rows made with `grace`
        body.update(recovery.card_fields(item, loc))   # FAILED: can_retry, retry_kind, user_message (R199), resumable, failed_stage, resumes_left (docs/VIDEO_RECOVERY_2026-11-29.md)
        if status == "FAILED" and item.get("failure_code") == "FirstVideoGateFailed":   # R196: the first-video gate refused it twice; the credit is back (MarkFailed refunded it)
            body.update({"message": i18n.t("plan.fv.gate_failed", loc), "gate_failed": True, "first_video": True})
        return _json_response(409, body)

    try:
        bucket, key = _parse_s3_uri(video_uri)
    except ValueError as e:
        return _json_response(500, {"message": str(e)})

    # Query params for response options
    qs = (event or {}).get("queryStringParameters") or {}
    download_flag = (qs.get("download") or "").lower() in ("1", "true", "yes")
    redirect_flag = (qs.get("redirect") or "").lower() in ("1", "true", "yes")

    bucket_region = _bucket_region(bucket)

    # Generate a presigned URL using the bucket's region and virtual-hosted-style addressing
    s3 = boto3.client(
        "s3",
        region_name=bucket_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )
    disposition = (
        f"attachment; filename=\"{video_id}.mp4\"" if download_flag else "inline"
    )
    # Default to mp4; the generator uses mp4
    params = {
        "Bucket": bucket,
        "Key": key,
        "ResponseContentType": "video/mp4",
        "ResponseContentDisposition": disposition,
    }
    try:
        url = s3.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=3600
        )
    except ClientError:
        return _json_response(500, {"message": i18n.t("video.sign_failed", loc)})

    if redirect_flag:
        return {
            "statusCode": 302,
            "headers": {
                "Location": url,
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "Content-Type",
                "Access-Control-Allow-Methods": "GET,OPTIONS",
            },
            "body": "",
        }

    return _json_response(
        200,
        {
            "user_id": user_id,
            "video_id": video_id,
            "status": status,
            "title": item.get("title"),
            "description": item.get("youtube_description"),  # chapters + image credits (linked) + sources, ready to paste
            "url": url,
            "download": download_flag,
            **({"look": _plain(item["look"])} if isinstance(item.get("look"), dict) else {}),   # which look the video got, who chose it and why (docs/CREATE_API.md "Video look")
            **experimental.of_item(item),   # R275: `experimental: true` when the look this video got is marked experimental (absent otherwise); the app shows a small "Experimental" tag in the video's details
            **experimental_refund.of_item(item, loc=loc),   # R277: `experimental_refund` {state: offer | refunded, credits, until | at} (only with the knob on, or once refunded); the app offers when the account has not used it either (capabilities.experimental.refund.used)
            **({"planner": item["planner"]} if item.get("planner") in ("v2", "v3", "v2-fallback", "deck") else {}),   # which planner made the video (docs/ENGINE_V3_SWITCH.md): v2, v3 or v2-fallback; absent on videos made before the stamp. The v3 stage ledger and the fallback reason stay on the item (v3_stages, v3_fallback_reason): never in this answer
            **({"own_media_only": True} if item.get("own_media_only") is True else {}),   # the video was made from the person's own photos and clips only, no stock pictures (docs/OWN_MEDIA_ONLY.md); absent = off
            **({"can_fix_word": True} if item.get("plan_key") and status == "COMPLETE" else {}),   # R406: a finished video with a saved plan can have a word or name fixed (docs/FIX_A_WORD_R406.md): the app offers "A word or name is wrong"
            **({"treatment": "on"} if item.get("treatment") == "on" else {}),   # planner v3 wrote a treatment before the beat sheet (docs/ENGINE_V3_TREATMENT.md); absent = off
            **making.prepare_view(item, loc),   # R192: skipped_media (library videos left out of this video: the app says "Made without 1 clip")
            **delivery.view(item, loc),   # docs/AI_FLOW_REDESIGN.md slice 1: `delivery` [{field, asked?, delivered?, status, reason?, source?, evidence?, scene?, n?, line?}]: what was asked, what the video got and why (absent: no record, the knob `delivery_record_on` is off)
            **making.used_view(item, loc),   # R243: used {photos, clips, total}, left_out {count} and the server text left_out_line (only when some were not used), shown once, after the video
        },
    )


