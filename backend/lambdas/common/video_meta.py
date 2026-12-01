"""R352: capture time and place of a VIDEO from its container tags (ffprobe `format.tags`, or the `Metadata:` block of `ffmpeg -i` text when the layer has no ffprobe).

Phones write them into the file: QuickTime/iPhone `com.apple.quicktime.creationdate` (local wall clock WITH its offset) and `com.apple.quicktime.location.ISO6709`; Android and ffmpeg
`location` / `location-eng` (ISO 6709) and `creation_time` (UTC). Pure functions, no I/O. The place is rounded to 2 decimals (about 1 km), exactly like a photo's (common/photo_ids.valid_media_meta),
and the coordinates go no further than `common.library.place_for`, which names the place and forgets them.
"""
import re
from typing import Any, Dict, Optional, Tuple

_ISO6709 = re.compile(r"^\s*([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)(?:[+-]\d+(?:\.\d+)?)?(?:CRS\w+)?/?\s*$")
LOCATION_KEYS = ("com.apple.quicktime.location.iso6709", "location", "location-eng")
LOCAL_TIME_KEY = "com.apple.quicktime.creationdate"


def parse_iso6709(value: Any) -> Optional[Tuple[float, float]]:
    """'+41.9028+012.4964/' or '+41.9028+012.4964+021.000/' -> (lat, lon) within range, else None. (The degrees-and-minutes forms phones do not write are not read.)"""
    m = _ISO6709.match(str(value or ""))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):   # 0,0 is "no fix"
        return None
    return lat, lon


def from_tags(tags: Any) -> Dict[str, Any]:
    """Container tags -> {"lat", "lon" (rounded), "local" (the phone's local wall-clock time with offset, as written), "created" (UTC creation_time)}; only the keys found. Tag names are case-insensitive."""
    low = {str(k).lower(): str(v) for k, v in (tags or {}).items() if isinstance(v, (str, int, float))}
    out: Dict[str, Any] = {}
    for k in LOCATION_KEYS:
        ll = parse_iso6709(low.get(k))
        if ll:
            out["lat"], out["lon"] = round(ll[0], 2), round(ll[1], 2)
            break
    if low.get(LOCAL_TIME_KEY):
        out["local"] = low[LOCAL_TIME_KEY].strip()
    if low.get("creation_time"):
        out["created"] = low["creation_time"].strip()
    return out


def tags_from_text(stderr: str) -> Dict[str, str]:
    """The container-level `Metadata:` block of `ffmpeg -i` text (the first one, before `Duration:`) as {tag: value}."""
    tags: Dict[str, str] = {}
    inside = False
    for ln in str(stderr or "").splitlines():
        if not inside:
            if re.match(r"^\s{2}Metadata:\s*$", ln):
                inside = True
            continue
        if ln.startswith("  Duration:") or re.match(r"^\s{2}\S", ln) and not re.match(r"^\s{4}", ln):
            break
        m = re.match(r"^\s{4}(\S+?)\s*:\s?(.*)$", ln)
        if m:
            tags[m.group(1)] = m.group(2).strip()
    return tags


def capture(meta: Dict[str, Any]) -> Dict[str, Any]:
    """`from_tags` output -> stamp facts in the library's container convention (a UTC time plus the zone, which common.timeline.stamp turns into local time):
    {"container": "YYYY-MM-DDTHH:MM:SS" (UTC), "tz": "+02:00"?}. The iPhone's local time with its offset gives BOTH (the zone is what a bare UTC creation_time lacks); else the UTC creation time alone."""
    import datetime
    from common import timeline
    p = timeline.parse(meta.get("local"))
    if p and p[1] is not None:
        utc = p[0] - datetime.timedelta(minutes=p[1])
        return {"container": utc.strftime("%Y-%m-%dT%H:%M:%S"), "tz": timeline.tz_text(p[1])}
    return {"container": meta["created"]} if meta.get("created") else {}


def allowed(user: str) -> bool:
    """R352 HOOK (coordinate with branch r351-consent-age): may this account's time and place be kept? Videos follow the SAME rule as photos. Until the consent module lands this is True (photos
    are not gated yet); r351 makes it read the time-and-place consent (default OFF). Server-side drop for accounts without consent = defense in depth."""
    try:
        from common import location_consent   # noqa: F401  (r351)
        return bool(location_consent.allowed(user))
    except ImportError:
        return True
