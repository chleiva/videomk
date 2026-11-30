"""Photo upload ids and keys, shared by the launcher, the upload endpoint and the engine (no image library here: the launcher has none)."""
import hashlib
import re
import datetime
from typing import Any, Dict, List

MAX_PHOTOS = 500   # R241 (owner, 30 Nov: "no restrictions, the maximum should be 500, photos and videos together"; R230 had 300, 100 before): the TECHNICAL ceiling per video (every account, unlimited ones included): what the engine handles in one plan step (docs/MANY_PHOTOS_2026-11-29.md). Was 100.
#                    The plan's own cap (Free 30, Pro 200, Max 500 by default) is below it and is a runtime knob (common/plans.py `photos_per_video_<plan>`); the engine catalogues photos
#                    on contact sheets of 10 (engine/curate.py), so the cost grows slowly with the count (about USD 0.0005 a photo before the script)
MAX_UPLOAD_BYTES = 10_000_000
ID_RE = re.compile(r"^[0-9a-f]{16}$")


class PhotoError(ValueError):
    pass


def upload_key(user_id: str, media_id: str) -> str:
    return f"uploads/{user_id}/{media_id}.jpg"


def video_media_id(video_id: str, source_id: str) -> str:
    """R255: the id a photo has INSIDE one video. Every photo a video uses is copied to `uploads/<user>/<this id>.jpg` when the video is created, so no other video, retry or resume
    can find, read or delete it (a library photo, or an upload the app sent twice, used to be ONE shared key: the first video's plan step deleted it under the second). Deterministic
    in (video, source): a retry of the same video re-derives the same ids, with no mapping to store. Always a valid photo id."""
    return hashlib.sha256(f"{video_id}:{source_id}".encode("utf-8")).hexdigest()[:16]


def valid_media_ids(ids: Any) -> List[str]:
    """The list as a clean list of unique ids, or raises PhotoError."""
    if not isinstance(ids, list) or not ids:
        raise PhotoError("'media' must be a non-empty list")
    if len(ids) > MAX_PHOTOS:
        raise PhotoError(f"at most {MAX_PHOTOS} photos per video")
    if not all(isinstance(i, str) and ID_RE.match(i) for i in ids) or len(set(ids)) != len(ids):
        raise PhotoError("'media' holds invalid or duplicate photo ids")
    return list(ids)


def _time_facts(m: Dict[str, Any]) -> Dict[str, Any]:
    """R296: the optional facts that tell WHERE a capture time came from (docs/TIMELINE_AND_REPEATS_2026-11-30.md), all checked and none required: `src` (exif | gallery | container | name: which source
    `taken` came from), `tz` (the UTC offset of `taken`, '+02:00'), `gallery` (the phone gallery's date taken, local wall clock) and `name` (a file name: only the DATE in it is kept, as `name_taken`; the name
    itself is never stored). A malformed one is dropped, never an error: an older app sends none of them."""
    from common import timeline as T
    out: Dict[str, Any] = {}
    if m.get("src") in T.SOURCES:
        out["src"] = m["src"]
    tz = T.offset_minutes(m.get("tz")) if m.get("tz") is not None else None
    if tz is not None:
        out["tz"] = T.tz_text(tz)
    g = T.parse(m.get("gallery"))
    if g:
        out["gallery"] = g[0].strftime("%Y-%m-%dT%H:%M:%S")
    n = T.name_time(m.get("name")) if isinstance(m.get("name"), str) else None
    if n:
        out["name_taken"], out["name_prec"] = n
    return out


def valid_media_meta(meta: Any, ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Optional per-photo facts read on the phone before the metadata was stripped: {media id: {"taken": "YYYY-MM-DDTHH:MM:SS", "lat": n, "lon": n}} and, since R296, `src`, `tz`, `gallery`, `name_taken` (see `_time_facts`).
    Only known ids, only these three fields, only well-formed values; coordinates are rounded to 2 decimals (about 1 km) here whatever the phone sent. Raises PhotoError for a wrong shape."""
    if meta is None:
        return {}
    if not isinstance(meta, dict) or len(meta) > MAX_PHOTOS:
        raise PhotoError("'media_meta' must be an object keyed by photo id")
    out: Dict[str, Dict[str, Any]] = {}
    for mid, m in meta.items():
        if mid not in ids:
            raise PhotoError("'media_meta' names a photo that is not in 'media'")
        if not isinstance(m, dict):
            raise PhotoError("'media_meta' values must be objects")
        row: Dict[str, Any] = {}
        t = m.get("taken")
        if isinstance(t, str):
            try:
                row["taken"] = datetime.datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S").strftime("%Y-%m-%dT%H:%M:%S")
            except ValueError:
                raise PhotoError("'taken' must look like 2026-04-12T14:32:00") from None
        row.update(_time_facts(m))
        lat, lon = m.get("lat"), m.get("lon")
        if lat is not None or lon is not None:
            ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon))
            if not ok or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise PhotoError("'lat' and 'lon' must be numbers within range")
            row["lat"], row["lon"] = round(float(lat), 2), round(float(lon), 2)
        if row:
            out[mid] = row
    return out
