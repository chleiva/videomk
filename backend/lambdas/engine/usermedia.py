"""The user's own photos: prepare them (rotate, bound the size, strip all metadata, delete the original) and understand them (captions, safety).

Flow: the app uploads originals to `uploads/<user>/<id>.jpg` (presigned POST, size-capped). When the video is planned, `prepare` writes a clean copy
next to the video's other assets, keeps nothing but pixels (no EXIF, so no GPS), and deletes the original; `analyze` makes one batched call to a small
vision model for a caption of each photo and a safety verdict. The director then writes the script around the photos.
Photos only ever go to Bedrock inside our AWS account. The clean copies live with the video (the editor and later edits need them) and are deleted
with it.
"""
import io
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageOps

from common.photo_ids import ID_RE, MAX_PHOTOS, MAX_UPLOAD_BYTES, PhotoError, upload_key, valid_media_ids  # noqa: F401  (shared with the launcher)

MAX_PIXELS = 80_000_000      # a decompression-bomb guard well above any phone camera
MAX_SIDE = 2048
MAX_SIDE_4K = 4096           # a 4K video keeps the person's photo up to this size (the apps upload 2048 px today, so this only matters once they send more)
THUMB_SIDE = 768
PREPARE_CHUNK = 40           # photos read, cleaned and stored per round (bounds the memory of a 300-photo video, R230)
PHOTO_ID_RE = re.compile(r"^P\d{1,3}$")


class PhotosLost(Exception):
    """R255: every photo of the request was missing when the Plan step went to read it (none unreadable, none flagged: just not there). That is a fault on OUR side, never the person's: the step
    FAILS (resumable, refunded, "Try again" gives the photos back) instead of rejecting the request as if their photos were not allowed."""


def _exif_time(im: Image.Image) -> Tuple[Optional[str], Optional[str]]:
    """(EXIF capture time, its UTC offset) of an opened image: DateTimeOriginal else DateTime as 'YYYY-MM-DDTHH:MM:SS' local wall clock (the date alone, 'YYYY-MM-DD', when the EXIF has no clock part),
    and OffsetTimeOriginal / OffsetTime ('+02:00') when the camera wrote one. (None, None) when there is none or it is not a date. R296: the time of day is kept (it was the date only before)."""
    try:
        ex = im.getexif()
        ifd = ex.get_ifd(0x8769)
        raw = ifd.get(36867) or ex.get(306)
        m = re.match(r"(\d{4}):(\d{2}):(\d{2})(?:[ T](\d{2}):(\d{2}):(\d{2}))?", str(raw or ""))
        if not m:
            return None, None
        off = str(ifd.get(36881) or ifd.get(36880) or "").strip() or None
        day = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        return (f"{day}T{m.group(4)}:{m.group(5)}:{m.group(6)}" if m.group(4) else day), off
    except Exception:
        return None, None


def _taken(im: Image.Image) -> Optional[str]:
    return _exif_time(im)[0]


def dhash_hex(im: Image.Image) -> str:
    """R296: the 64-bit difference hash of a picture as 16 hex digits (common/timeline.dhash of its 9 x 8 grey reduction): the same picture from two roads, or a burst shot, differs in a few bits only."""
    from common import timeline
    return "%016x" % timeline.dhash(list(im.convert("L").resize((9, 8), Image.LANCZOS).tobytes()))


def normalize(raw: bytes, max_side: int = MAX_SIDE) -> Tuple[bytes, bytes, Dict[str, Any]]:
    """(clean full-size JPEG, 768 px JPEG for the vision model, facts). Raises PhotoError for anything that is not a usable photo."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise PhotoError("photo is too large")
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("JPEG", "PNG", "WEBP", "MPO"):
            raise PhotoError("unsupported photo format")
        if im.size[0] * im.size[1] > MAX_PIXELS or min(im.size) < 64:
            raise PhotoError("photo is too large or too small")
        taken, exif_offset = _exif_time(im)
        im = ImageOps.exif_transpose(im)
        im.load()
    except PhotoError:
        raise
    except Exception as e:
        raise PhotoError("not a readable photo") from e
    im = im.convert("RGB")
    if max(im.size) > max_side:
        s = max_side / max(im.size)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    full = io.BytesIO()
    im.save(full, "JPEG", quality=88, optimize=True)  # a fresh JPEG with no EXIF, ICC or GPS: only pixels are kept
    t = im.copy()
    t.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.LANCZOS)
    thumb = io.BytesIO()
    t.save(thumb, "JPEG", quality=80)
    shape = "portrait" if im.height > im.width * 1.1 else "landscape" if im.width > im.height * 1.1 else "square"
    facts = {"w": im.width, "h": im.height, "orientation": shape, "taken": taken, "ph": dhash_hex(t)}   # `ph`: the 64-bit difference hash of the picture (R296: near-repeats), from the thumbnail already made
    if exif_offset:
        facts["exif_offset"] = exif_offset
    return full.getvalue(), thumb.getvalue(), facts


def _stamp_facts(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: row.get(k) for k in ("taken", "src", "tz", "gallery", "name_taken", "name_prec") if row.get(k) is not None}


def order_media(media_ids: List[str], meta: Dict[str, Dict[str, Any]], *, head: Optional[Callable[[str], bytes]] = None, workers: int = 8, user_id: str = "") -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """R296: the ONE order of the person's photos (common/timeline): by the best capture time each has (what the phone read, else the file's own EXIF time read here, else a date in the file name), the
    photos with no time at the place where their neighbours in the order attached sit. `head(id)` -> the first bytes of an upload (for the EXIF of a photo no time was sent for); without it only what the phone sent
    counts. -> (ids in order, {id: stamp}) where a stamp is {"at", "src", "conf", "tz", "prec", "utc"}."""
    from common import timeline
    facts = {m: _stamp_facts(meta.get(m) or {}) for m in media_ids}
    stamps = {m: timeline.stamp(facts[m]) for m in media_ids}
    blank = [m for m in media_ids if not stamps[m]["at"]]
    if blank and head is not None:
        def read(mid: str) -> Optional[Tuple[str, Optional[str]]]:
            try:
                im = Image.open(io.BytesIO(head(mid)))
                t, off = _exif_time(im)
                return (t, off) if t else None
            except Exception:
                return None
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(blank)))) as ex:
            for mid, got in zip(blank, ex.map(read, blank)):
                if got:
                    facts[mid] = {**facts[mid], "exif": got[0], **({"exif_offset": got[1]} if got[1] else {})}
                    stamps[mid] = timeline.stamp(facts[mid])
    fb = timeline.common_tz(stamps.values())
    if fb is not None:   # a time that came without a zone of its own (a container's UTC one) is moved with the one zone every item that knows its zone shares
        stamps = {m: (timeline.stamp(facts[m], fallback_tz=fb) if stamps[m]["utc"] else stamps[m]) for m in media_ids}
    ids = timeline.order([{"id": m, "at": stamps[m]["at"], "idx": i} for i, m in enumerate(media_ids)])
    return ids, stamps


def prepare(video_id: str, user_id: str, media_ids: List[str], *, get: Callable[[str], bytes], put: Callable[[str, bytes], None],
            delete: Callable[[str], None], asset_prefix: str, workers: int = 8, meta: Optional[Dict[str, Dict[str, Any]]] = None, max_side: int = MAX_SIDE,
            head: Optional[Callable[[str], bytes]] = None, timeline_on: bool = True) -> Tuple[List[Dict[str, Any]], List[bytes], List[Dict[str, str]]]:
    """Returns (photos P1..Pn in capture-time order, their thumbnails, skipped [{id, reason}]). Originals are deleted whether or not they were usable.
    The photos are read, cleaned and stored in parallel (PREPARE_CHUNK at a time, any number up to MAX_PHOTOS). R296: they are numbered in time order by `order_media` (one rule for every source of a
    time; a photo with no time sits where its neighbours in the order attached sit) and each keeps `taken_src` (where its time came from). `timeline_on` False: the order the old rule gave (by the phone's
    time when at least half have one, the rest last)."""
    from concurrent.futures import ThreadPoolExecutor

    meta = meta or {}
    stamps: Dict[str, Dict[str, Any]] = {}
    if timeline_on and media_ids:
        media_ids, stamps = order_media(list(media_ids), meta, head=(lambda m: head(upload_key(user_id, m))) if head else None, workers=workers, user_id=user_id)
    else:
        stamped = [m for m in media_ids if (meta.get(m) or {}).get("taken")]
        if media_ids and len(stamped) * 2 >= len(media_ids):   # most photos carry a capture time: number them in the order they were taken (the rest keep their relative place, last)
            order = {m: i for i, m in enumerate(media_ids)}
            media_ids = sorted(media_ids, key=lambda m: ((meta.get(m) or {}).get("taken") is None, (meta.get(m) or {}).get("taken") or "", order[m]))

    def one(mid: str):
        key = upload_key(user_id, mid)
        try:
            full, thumb, facts = normalize(get(key)) if max_side == MAX_SIDE else normalize(get(key), max_side)
        except PhotoError as e:
            delete(key)
            return mid, None, str(e)
        except Exception:  # missing object or storage trouble
            return mid, None, "photo not found"
        return mid, (key, full, thumb, facts), ""

    def store(item) -> None:
        key, akey, full = item
        put(akey, full)
        delete(key)

    photos, thumbs, skipped = [], [], []
    # R230: in chunks of PREPARE_CHUNK, so the cleaned full-size copies (up to ~3 MB each in a 4K video) never all sit in memory together: 300 photos held at once would be ~1 GB.
    # Numbering stays P1..Pn in the order given (the chunks follow that order and the results of each keep it).
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(media_ids) or 1))) as ex:
        for lo in range(0, len(media_ids), PREPARE_CHUNK):
            pending = []
            for mid, ok, reason in ex.map(one, media_ids[lo:lo + PREPARE_CHUNK]):
                if ok is None:
                    skipped.append({"id": mid, "reason": reason})
                    continue
                key, full, thumb, facts = ok
                pid = f"P{len(photos) + 1}"
                akey = f"{asset_prefix}user_{pid}.jpg"
                extra = {k: v for k, v in (meta.get(mid) or {}).items() if k in ("taken", "lat", "lon", "where")}
                st = stamps.get(mid)
                if st is not None:   # R296: the settled time and where it came from (a time the file's own EXIF gave later than the order was made still counts: it is in `facts`)
                    if st["at"] is None and facts.get("taken"):
                        from common import timeline
                        st = timeline.stamp({"exif": facts["taken"], "exif_offset": facts.get("exif_offset")})
                    when = {"taken": st["at"], "taken_src": st["src"], **({"taken_tz": st["tz"]} if st["tz"] else {}), **({"taken_prec": st["prec"]} if st["prec"] != "second" else {}), **({"taken_utc": True} if st["utc"] else {})} if st["at"] else {}
                    photos.append({"id": pid, "key": akey, "src": mid, **{k: v for k, v in facts.items() if k not in ("taken", "exif_offset")}, **when, **({k: extra[k] for k in ("lat", "lon") if k in extra}), **({"where": str(extra["where"])[:80]} if extra.get("where") else {})})
                else:
                    photos.append({"id": pid, "key": akey, "src": mid, **facts, **({"taken": extra["taken"]} if extra.get("taken") else {}), **({k: extra[k] for k in ("lat", "lon") if k in extra}), **({"where": str(extra["where"])[:80]} if extra.get("where") else {})})
                thumbs.append(thumb)
                pending.append((key, akey, full))
            list(ex.map(store, pending))
            del pending
    return photos, thumbs, skipped


_REVIEW = (
    "You help make a video from a person's OWN photos. For each numbered image return a caption and a safety verdict. Return ONLY JSON: "
    '{"photos":[{"n":1,"caption":"<=12 words: the subject, activity or occasion and setting; no clothing, colours, poses or background detail unless they are the point","people":true|false,"exclude":false,"reason":""}]}.\n'
    "Set exclude=true (with a short reason) ONLY for: nudity or sexual content, graphic violence or gore, identity documents, bank cards or screens showing "
    "personal data, or hate symbols. Ordinary photos of people, children, family, pets, food, places and events are fine: exclude=false.\n"
    "Keep captions short and general; never guess names, ages or relationships."
)


def analyze(photos: List[Dict[str, Any]], thumbs: List[bytes], ask_vision: Callable[..., str], *, mode: Optional[str] = None) -> List[Dict[str, str]]:
    """Adds `caption` and `people` to each photo in place and returns the photos that must not be used [{id, reason}].
    mode (env PHOTO_REVIEW): on = drop flagged photos; log_only = report but keep; off = never drop. A failed review never blocks the video."""
    mode = (mode or os.environ.get("PHOTO_REVIEW", "on")).lower()
    if not photos:
        return []
    try:
        text = ask_vision(_REVIEW, f"There are {len(photos)} images, numbered in order. Return JSON for all of them.", thumbs)
        m = re.search(r"\{.*\}", text or "", flags=re.S)
        rows = (json.loads(m.group(0)).get("photos") if m else None) or []
    except Exception:
        rows = []
    by_n = {int(r.get("n")): r for r in rows if isinstance(r, dict) and str(r.get("n", "")).isdigit()}
    flagged: List[Dict[str, str]] = []
    for i, p in enumerate(photos, start=1):
        r = by_n.get(i) or {}
        p["caption"] = re.sub(r"\s+", " ", str(r.get("caption") or "")).strip()[:160] or "a photo"
        p["people"] = bool(r.get("people"))
        if r.get("exclude") is True and mode != "off":
            flagged.append({"id": p["id"], "reason": re.sub(r"\s+", " ", str(r.get("reason") or "not suitable")).strip()[:120]})
    if mode == "on":
        drop = {f["id"] for f in flagged}
        photos[:] = [p for p in photos if p["id"] not in drop]
    return flagged


def attach_places(photos: List[Dict[str, Any]]) -> int:
    """Names the place of every photo that has approximate coordinates ("where": "Paris, France") from the bundled data, then FORGETS the coordinates: only the
    place name and the capture time stay with the video. Returns how many photos got a place."""
    from . import geoname

    named = 0
    for p in photos:
        lat, lon = p.pop("lat", None), p.pop("lon", None)
        if lat is None or lon is None:
            continue
        try:
            where = geoname.place_for(float(lat), float(lon))
        except Exception:
            where = None
        if where:
            p["where"] = where
            named += 1
    return named
