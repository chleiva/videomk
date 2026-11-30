"""A video that is already in My media as the footage of a long-video job (R237, owner 30 Nov 2026: "I have that very long video already stored in my media ... I cannot select it").

The job reads the library original IN PLACE (a signed link made with the lv function's own role, ranged reads, exactly like an uploaded original): nothing is copied, so a 10 GB video costs no second copy and no
upload. What this module owns:

  * `resolve(user, item_id)`      the facts of the item from the MAIN stack (the launcher operation `lv_library_item`, which looks the item up in the caller's own partition of the media table: another person's
                                  id, a deleted id and a failed one all look the same: not found). Raises `LibraryItemError(status, code)`.
  * `is_library_key(key)`         a key of the media bucket (`v/...`) as opposed to a work-bucket original (`orig/...`). The key tells the source: no new field in the state machine input.
  * `key_ok(user, key)`           defence in depth: before ANY read of the media bucket the key must be the person's own `v/<user>/...` original (checked again in every stage, never trusted from the execution input).
  * `own_original(user, key)`     a work-bucket original of this person (`orig/<user>/<id>`): the ONLY keys the job may ever delete ("delete the originals" never touches the library).

Library items outlive the job: the lifecycle of the media bucket is the person's, not the job's.
"""
import re
from typing import Any, Dict

from common import lv_plan
from lv import credits as lvcredits, pricing

ID = re.compile(r"^[0-9a-f]{16}$")
# the person's own original in the media bucket: a raw video `v/<user>/<id>/original.<ext>`, or a legacy kept clip `v/<user>/<id>.mp4` (never a poster, a thumbnail or another person's prefix)
KEY = re.compile(r"^v/([A-Za-z0-9-]{1,64})/(?:[0-9a-f]{16}/original\.(?:mp4|mov|webm)|[0-9a-f]{16}\.mp4)$")
OWN_ORIGINAL = re.compile(r"^orig/([A-Za-z0-9-]{1,64})/[0-9a-f]{32}\.(?:mp4|mov|mkv|webm|m4v)$")
RETRY_AFTER_S = 30
NOT_FOUND, NOT_VIDEO, NOT_READY = "library_item_not_found", "library_item_not_video", "library_item_not_ready"


class LibraryItemError(Exception):
    def __init__(self, status: int, code: str, retry_after_s: int = 0):
        super().__init__(code)
        self.status, self.code, self.retry_after_s = status, code, retry_after_s


def is_library_key(key: Any) -> bool:
    return isinstance(key, str) and key.startswith("v/")


def key_ok(user: str, key: Any) -> bool:
    m = KEY.match(key) if isinstance(key, str) else None
    return bool(m and user and m.group(1) == user)


def own_original(user: str, key: Any) -> bool:
    m = OWN_ORIGINAL.match(key) if isinstance(key, str) else None
    return bool(m and user and m.group(1) == user)


def resolve(user: str, item_id: Any, client: Any = None) -> Dict[str, Any]:
    """The facts of a library video for a quote or a start (the shape of `lv_api.probe_upload`, plus `library_item_id`). Raises `LibraryItemError` (404 not found, 400 not a video, 409 not ready, 400 unreadable) and
    `lvcredits.CreditsUnavailable` (the main stack cannot be reached or does not know the operation yet: the caller answers 503 not_ready)."""
    if not isinstance(item_id, str) or not ID.match(item_id):
        raise LibraryItemError(400, "bad_request")
    out = lvcredits.library_item(user, item_id, client)
    if not out.get("ok"):
        code = str(out.get("code") or "")
        if code == NOT_VIDEO:
            raise LibraryItemError(400, NOT_VIDEO)
        if code == NOT_READY:
            raise LibraryItemError(409, NOT_READY, int(out.get("retry_after_s") or RETRY_AFTER_S))
        raise LibraryItemError(404, NOT_FOUND)   # not there, not yours, deleted, failed or rejected: one answer, nothing leaks
    key = out.get("key")
    if not key_ok(user, key):   # whatever the main stack says, the job never reads a key outside the person's own `v/<user>/` originals
        raise LibraryItemError(404, NOT_FOUND)
    minutes = float(out.get("duration_s") or 0) / 60.0
    if minutes * 60.0 < lv_plan.MIN_SOURCE_SECONDS:
        raise LibraryItemError(400, "unreadable")
    w, h, codec, depth = int(out.get("width") or 0), int(out.get("height") or 0), str(out.get("codec") or "h264")[:16], int(out.get("bit_depth") or 8)
    return {"key": key, "size_bytes": int(out.get("bytes") or 0), "minutes": minutes, "has_audio": bool(out.get("has_audio")), "width": w, "height": h, "codec": codec, "bit_depth": depth,
            "cls": pricing.video_class(w, h, codec, depth), "library_item_id": item_id}
