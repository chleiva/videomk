"""Shared auth/ownership checks for the editor API."""
import os
from typing import Any, Dict, Optional, Tuple

import boto3

from common import i18n
from common.http import json_response
from common.identity import extract_cognito_sub


def load_owned_video(event: Dict[str, Any], allow_recording: bool = False) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """-> (item, error_response). Auth, path match, ownership, and 'editable by the v2 engine' in one place."""
    path = (event or {}).get("pathParameters") or {}
    user_id, video_id = path.get("user_id"), path.get("video_id")
    sub = extract_cognito_sub(event)
    loc = i18n.pick_locale(event)
    if not sub:
        return None, json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not user_id or user_id != sub:
        return None, json_response(403, {"message": i18n.t("err.forbidden", loc)})
    if not video_id:
        return None, json_response(400, {"message": "Missing video_id"})
    item = boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}).get("Item")
    if not item:
        return None, json_response(404, {"message": i18n.t("video.not_found", loc)})
    if item.get("user_id") != sub:  # same answer as 'not found' would leak existence; 403 matches get_video
        return None, json_response(403, {"message": i18n.t("err.forbidden", loc)})
    if not item.get("plan_key"):
        return None, json_response(409, {"message": i18n.t("edit.not_editable", loc)})
    if item.get("plan_kind") == "recording" and not allow_recording:   # (R406: only the fix-a-word op passes `allow_recording`: it edits TEXT of the plan, not scenes) R314: a recording-led video has no beats; the editor does not open it yet (the list also says `editable: false`)
        return None, json_response(409, {"code": "not_editable", "message": i18n.t("rec.not_editable", loc)})
    return item, None
