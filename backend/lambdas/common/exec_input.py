"""What a Step Functions execution input may carry (R353, docs/gdpr/03_RETENTION_SCHEDULE.md 2.1).

AWS keeps an execution's input in the workflow history for 90 days and offers no call to delete it, so account deletion could not reach a request's text or a photo's capture time
and place from there. The rule now: the video's own record (the Videos table row: `prompt`, `request_json`) is the only home of the person's words and coordinates. The input holds
ids and switches only. `strip` takes the personal keys out of every input we start a generate workflow with; the Plan step (the first step that reads them) calls `hydrate` and
reads them back from the record. Nothing else in the workflow reads them (the Choice states look at `media`, `prepare_media`, `video_assets` ... ids, never at the text).

PERSONAL: `prompt` (the request text), `brief` (the typed brief, free text), `media_meta` (per-photo capture time and rounded place).
"""
import base64
import json
import zlib
from typing import Any, Dict, Optional

PERSONAL = ("prompt", "brief", "media_meta")
REQUEST_BYTES = 150_000      # a request kept as plain JSON on the record up to this size (the item limit is 400 KB)
REQUEST_Z_BYTES = 300_000    # ... else compressed (`request_z`, base64 of zlib) up to this size


def strip(payload: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of an execution input without the personal keys."""
    return {k: v for k, v in payload.items() if k not in PERSONAL}


def request_attrs(request: Dict[str, Any]) -> Dict[str, Any]:
    """The attributes that keep a request on the video's record: `request_json`, or `request_z` when it is large; {} when it does not fit (the video cannot then be retried)."""
    raw = json.dumps(request, sort_keys=True)
    if len(raw.encode("utf-8")) <= REQUEST_BYTES:
        return {"request_json": raw}
    z = base64.b64encode(zlib.compress(raw.encode("utf-8"), 6)).decode("ascii")
    return {"request_z": z} if len(z) <= REQUEST_Z_BYTES else {}


def load_request(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The stored request ({"options": {...}, ...}) of a video record, or None."""
    for key in ("request_json", "request_z"):
        raw = item.get(key)
        if not raw:
            continue
        try:
            text = zlib.decompress(base64.b64decode(raw)).decode("utf-8") if key == "request_z" else str(raw)
            req = json.loads(text)
        except (ValueError, zlib.error):
            continue
        if isinstance(req, dict) and isinstance(req.get("options"), dict):
            return req
    return None


def hydrate(event: Dict[str, Any], item: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The Plan step's input with the personal keys read back from the video record. A key the input still carries (an execution started before R353) wins."""
    out = dict(event)
    if not item:
        return out
    if "prompt" not in out and item.get("prompt") is not None:
        out["prompt"] = str(item["prompt"])
    options = (load_request(item) or {}).get("options") or {}
    for k in ("brief", "media_meta"):
        if k not in out and options.get(k) is not None:
            out[k] = options[k]
    return out
