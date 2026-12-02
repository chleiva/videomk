"""R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md): ONE capture-time rule, ONE order, the groups ("moments") and the repeats of the person's own photos and videos.

Pure Python, no AWS, no model, no image library: the launcher, the library, the prepare step and the engine all import it, and every function is the same on every run (same input,
same output). Nothing here asks a model.

  stamp()     the capture time of ONE item from the best source it has: EXIF DateTimeOriginal (with its offset tag when there is one), then the phone gallery's date taken, then the video
              container's creation time (UTC), then a date in the file name, then NOTHING (the item keeps its place in the order it was attached). Each stamp says which source it came from and how far to
              trust it. The file's modified time and the upload time are never used while a better source exists, and a container time that is only the moment the phone cut or sent the clip is dropped.
  order()     a total, stable order of all items: dated items by time, undated items right after the dated item that was attached just before them.
  groups()    the ordered items cut into moments by day and part of day (morning, afternoon, evening, night: the item's local time), by a long gap and by a change of place; each has ONE header.
  clusters()  the same picture twice (exact) and burst shots (near): one cluster per moment, one representative, the rest are alternates of that same moment.
Times are local wall clock 'YYYY-MM-DDTHH:MM:SS' (the form the apps and the library have always used) and sort as text.
"""
import datetime
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

GAP_H = 3.0                 # two items this far apart (in one day part) are two moments
PLACE_GAP_MIN = 15.0        # a change of place starts a new moment only when the items are at least this far apart in time (a walk past two towns is one moment)
SUSPECT_UPLOAD_S = 3600     # a container time within this many seconds of the moment the file was sent is the time of the send or the cut, not of the filming (the phone's cut rewrites it)
DATED_SHARE = 0.7           # with this share of the items dated the order and the groups are decided in code (curate.DATED_SHARE)
NEAR_BITS = 6               # a burst shot: at most this many of the 64 bits of the picture's difference hash differ ...
NEAR_S = 120                # ... and the shots are at most this many seconds apart
EXACT_BITS = 2              # the same picture (two roads, a copy): at most this many bits differ, whenever it was taken
SOURCES = ("exif", "gallery", "container", "name")
CONFIDENCE = {"exif": "high", "gallery": "medium", "stored": "medium", "container": "medium", "name": "low", "order": "none"}

_FMT = "%Y-%m-%dT%H:%M:%S"
_ISO = re.compile(r"^\s*(\d{4})[-:](\d{2})[-:](\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?\s*$")
_NAME = re.compile(r"(?<!\d)(20\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?:[-_.T ]?([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d)\d{0,3})?(?!\d)")


# ----------------------------------------------------------------------------------------------- reading one time
def parse(value: Any) -> Optional[Tuple[datetime.datetime, Optional[int]]]:
    """'2026-04-12T14:32:00', '2026:04:12 14:32:00', '...Z' or '...+02:00' -> (naive datetime as written, offset in minutes when the text carries one). None when it is not a date."""
    m = _ISO.match(str(value or ""))
    if not m:
        return None
    y, mo, d, hh, mi, ss = (int(x) if x else 0 for x in m.groups()[:6])
    try:
        dt = datetime.datetime(y, mo, d, hh, mi, ss)
    except ValueError:
        return None
    off = None
    z = m.group(7)
    if z:
        off = 0 if z == "Z" else (1 if z[0] == "+" else -1) * (int(z[1:3]) * 60 + int(z[-2:]))
    return dt, off


def offset_minutes(value: Any) -> Optional[int]:
    """'+02:00' / '-0330' / 'Z' / 120 -> minutes east of UTC, or None. Within +-14 h."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = int(value)
        return v if -840 <= v <= 840 else None
    m = re.match(r"^\s*(Z|[+-]\d{2}:?\d{2})\s*$", str(value or ""))
    if not m:
        return None
    z = m.group(1)
    v = 0 if z == "Z" else (1 if z[0] == "+" else -1) * (int(z[1:3]) * 60 + int(z[-2:]))
    return v if -840 <= v <= 840 else None


def tz_text(minutes: Optional[int]) -> Optional[str]:
    if minutes is None:
        return None
    s = "+" if minutes >= 0 else "-"
    return f"{s}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def _sane(dt: datetime.datetime, now: Optional[float]) -> bool:
    """A believable capture time: not before 2000 (a phone with no clock: 1970, 1980, QuickTime's 1904) and not more than two days ahead."""
    ref = datetime.datetime.utcfromtimestamp(now) if now is not None else datetime.datetime.utcnow()
    return dt.year >= 2000 and dt <= ref + datetime.timedelta(days=2)


def name_time(name: Any) -> Optional[Tuple[str, str]]:
    """A date in a file name (IMG_20261130_143000.jpg, PXL_20261130_143000123.mp4, 2026-11-30 14.30.00.jpg, Screenshot_2026-11-30-14-30-00, IMG-20261130-WA0004.jpg) -> (time, precision):
    ('2026-11-30T14:30:00', 'second'), or only the day ('2026-11-30T12:00:00', 'day') when the name has no clock part. None when there is no date."""
    m = _NAME.search(str(name or ""))
    if not m:
        return None
    y, mo, d, hh, mi, ss = m.groups()
    try:
        if hh is None:
            return datetime.datetime(int(y), int(mo), int(d), 12, 0, 0).strftime(_FMT), "day"
        return datetime.datetime(int(y), int(mo), int(d), int(hh), int(mi), int(ss)).strftime(_FMT), "second"
    except ValueError:
        return None


def _added(value: Any) -> Optional[datetime.datetime]:
    """When the file was sent or added: an epoch (seconds) or an ISO text (UTC)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.datetime.utcfromtimestamp(float(value))
    p = parse(value)
    return p[0] if p else None


def _p(value: Any) -> Optional[Tuple[datetime.datetime, Optional[int], str]]:
    """`parse` that also says the precision: a date with no clock part ('2026-04-12', EXIF 'YYYY:MM:DD') is the DAY ('day', placed at noon), not midnight."""
    p = parse(value)
    if not p:
        return None
    m = _ISO.match(str(value or ""))
    if m and m.group(4) is None:
        return p[0].replace(hour=12, minute=0, second=0), p[1], "day"
    return p[0], p[1], "second"


def stamp(facts: Dict[str, Any], *, now: Optional[float] = None, fallback_tz: Optional[int] = None) -> Dict[str, Any]:
    """The capture time of ONE item. `facts` (every key optional):
         exif          'YYYY:MM:DD HH:MM:SS' (or ISO): EXIF DateTimeOriginal (else DateTime), local wall clock;  exif_offset  its OffsetTimeOriginal ('+02:00')
         gallery       the phone gallery's date taken, local wall clock
         container     the video container's creation time, UTC
         name          the file name (only a date in it is read, the name itself is never kept); name_taken, name_prec  that date already read (`photo_ids._time_facts`)
         taken, src    a time already settled upstream (the apps' `taken`, a library row's): `src` is one of exif / gallery / container / name when known, else it is 'stored'
         tz            the UTC offset the phone knew for this item ('+02:00' or minutes); added  when the file was sent or added (epoch or ISO, UTC)
       -> {"at": local time or None, "src": exif | gallery | stored | container | name | order, "conf": high | medium | low | none, "prec": second | day, "tz": '+02:00' | None, "utc": bool}.
       `utc` is True when the time is a container time that could not be moved to local time (no zone known): it can sit by the zone's offset away from local times (conf low).
       `fallback_tz`: the single zone every item with a known zone shares (`common_tz`): used for a container time that came with no zone of its own (conf medium).
       Order of trust: exif, gallery, stored, container, name, none. A time that is not believable (before 2000, in the future) is skipped, and so is a container time that is only the moment of the
       send or the cut."""
    tz = offset_minutes(facts.get("tz"))
    added = _added(facts.get("added"))

    def done(at: datetime.datetime, src: str, *, conf: Optional[str] = None, prec: str = "second", offset: Optional[int] = None, utc: bool = False) -> Dict[str, Any]:
        return {"at": at.strftime(_FMT), "src": src, "conf": conf or CONFIDENCE[src], "prec": prec, "tz": tz_text(offset if offset is not None else tz), "utc": utc}

    p = _p(facts.get("exif"))
    if p and _sane(p[0], now):
        return done(p[0], "exif", prec=p[2], offset=offset_minutes(facts.get("exif_offset")) if facts.get("exif_offset") is not None else (p[1] if p[1] is not None else tz))
    p = _p(facts.get("gallery"))
    if p and _sane(p[0], now):
        return done(p[0], "gallery", prec=p[2])
    stored_src = facts.get("src") if facts.get("src") in SOURCES else None
    p = _p(facts.get("taken"))
    if p and _sane(p[0], now) and stored_src != "container":
        return done(p[0], stored_src if stored_src in ("exif", "gallery", "name") else "stored", prec=p[2], offset=p[1])
    container = facts.get("container") if facts.get("container") else (facts.get("taken") if stored_src == "container" else None)
    p = parse(container)
    if p and _sane(p[0], now):
        utc = p[0]
        if added is not None and abs((utc - added).total_seconds()) <= SUSPECT_UPLOAD_S:
            pass   # the moment of the send or the cut, not of the filming: no time at all is better than a wrong one
        else:
            zone = p[1] if p[1] not in (None, 0) else tz   # a container time is UTC ('Z' or no suffix says so); only a real offset in the text makes it a local time
            if zone is not None:
                return done(utc + datetime.timedelta(minutes=zone), "container", offset=zone)
            if fallback_tz is not None:
                return done(utc + datetime.timedelta(minutes=fallback_tz), "container", offset=fallback_tz)
            return done(utc, "container", conf="low", utc=True)
    n = (str(facts["name_taken"]), str(facts.get("name_prec") or "second")) if facts.get("name_taken") else name_time(facts.get("name"))
    if n and _sane(datetime.datetime.strptime(n[0], _FMT), now):
        return done(datetime.datetime.strptime(n[0], _FMT), "name", prec=n[1])
    return {"at": None, "src": "order", "conf": "none", "prec": "second", "tz": None, "utc": False}


def common_tz(stamps: Iterable[Dict[str, Any]]) -> Optional[int]:
    """The one UTC offset (minutes) that every item with a known zone shares, or None when none is known or two differ (a trip across zones: no zone is guessed for the others)."""
    zones = {offset_minutes(s.get("tz")) for s in stamps if s.get("tz")}
    zones.discard(None)
    return next(iter(zones)) if len(zones) == 1 else None


# ----------------------------------------------------------------------------------------------- the order
def order(items: Sequence[Dict[str, Any]]) -> List[str]:
    """The ids of `items` (each {"id", "at": time or None, "idx": the place in the order the person attached them, "kind": photo | video (optional)}) as ONE total order. Dated items by time (ties: the attach
    order, then the id: the same items give the same order on every run). An item with no time keeps its attach order AMONG ITS OWN KIND (photos are attached in one list and videos in another: a video has no
    neighbour in the photos' list): it sits right after the dated item of its kind that was attached before it (before the first dated one of its kind when it was attached before all of them). An item whose
    kind has no dated item at all is an ORPHAN: it goes last, in its attach order, and `groups` puts it in a moment of its own."""
    by_attach = sorted(items, key=lambda i: (int(i.get("idx") or 0), str(i["id"])))
    dated = [i for i in by_attach if i.get("at")]
    kinds = {i.get("kind") for i in items}
    before: Dict[str, List[str]] = {}
    after: Dict[str, List[str]] = {}
    orphans: List[str] = []
    for kind in sorted(kinds, key=str):
        mine = [i for i in by_attach if i.get("kind") == kind]
        first = next((i["id"] for i in mine if i.get("at")), None)
        prev: Optional[str] = None
        for i in mine:
            if i.get("at"):
                prev = i["id"]
            elif first is None:
                orphans.append(i["id"])
            elif prev is None:
                before.setdefault(first, []).append(i["id"])
            else:
                after.setdefault(prev, []).append(i["id"])
    out: List[str] = []
    for i in sorted(dated, key=lambda i: (i["at"], int(i.get("idx") or 0), str(i["id"]))):
        out += before.get(i["id"], []) + [i["id"]] + after.get(i["id"], [])
    return out + orphans


# ----------------------------------------------------------------------------------------------- the groups
def part_of_day(hour: int) -> str:
    return "night" if hour < 5 or hour >= 22 else "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"


def _dt(at: Optional[str]) -> Optional[datetime.datetime]:
    try:
        return datetime.datetime.strptime(str(at)[:19], _FMT) if at else None
    except ValueError:
        return None


def day_key(t: datetime.datetime) -> str:
    """The calendar day an item belongs to: the small hours (before 05:00) are the night of the evening before, so a party that goes on past midnight is ONE moment on ONE date."""
    return (t - datetime.timedelta(days=1) if t.hour < 5 else t).strftime("%Y-%m-%d")


def _place(where: Any) -> str:
    return str(where or "").replace("near ", "").strip()


def groups(ordered: Sequence[Dict[str, Any]], *, gap_h: float = GAP_H) -> List[Dict[str, Any]]:
    """Cut the ordered items ({"id", "at", "prec"?, "where"?, "kind": photo | video}) into moments: a new one starts at another day or part of day (local time, the small hours belong to the evening before),
    after a gap of `gap_h` hours or more, and where the place changes (both known, and at least PLACE_GAP_MIN minutes apart). An item with no time stays in the moment of the item before it (the first
    moments' leading undated items join the first moment); an `orphan` (no dated item of its kind) goes to one last moment with no date.
    -> [{"id": "G1", "day": "2026-05-04" | None, "part": "afternoon" | None, "place": "...", "start": time | None, "end": time | None, "ids": [...], "photos": n, "videos": n, "undated": n}]."""
    out: List[Dict[str, Any]] = []
    lead: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    last_dated: Optional[datetime.datetime] = None
    last_place = ""
    tail: List[Dict[str, Any]] = []
    for it in ordered:
        t = _dt(it.get("at"))
        if t is None:
            if it.get("orphan"):
                tail.append(it)
            else:
                (cur["items"] if cur is not None else lead).append(it)
            continue
        part = None if it.get("prec") == "day" else part_of_day(t.hour)
        key = (day_key(t), part)
        place = _place(it.get("where"))
        split = cur is None
        if cur is not None and last_dated is not None:
            gap_min = (t - last_dated).total_seconds() / 60.0
            if key != cur["key"] or gap_min >= gap_h * 60.0 or (place and last_place and place != last_place and gap_min >= PLACE_GAP_MIN):
                split = True
        if split:
            cur = {"key": key, "items": []}
            if not out:   # undated items that came before the first dated one join the first moment
                cur["items"], lead = lead, []
            out.append(cur)
        cur["items"].append(it)
        last_dated = t
        if place:
            last_place = place
    if cur is None and lead:   # (never: undated items with no dated neighbour of their kind are orphans)
        out.append({"key": (None, None), "items": list(lead)})
    if tail:   # items of a kind that has no capture time at all: one moment of their own, last, in the order attached
        out.append({"key": (None, None), "items": tail})
    res: List[Dict[str, Any]] = []
    for n, g in enumerate(out, start=1):
        items = g["items"]
        dated = [i for i in items if i.get("at")]
        places = [_place(i.get("where")) for i in items if _place(i.get("where"))]
        top = max(sorted(set(places)), key=places.count) if places else ""
        res.append({"id": f"G{n}", "day": g["key"][0], "part": g["key"][1], "place": top, "start": dated[0]["at"] if dated else None, "end": dated[-1]["at"] if dated else None,
                    "ids": [i["id"] for i in items], "photos": sum(1 for i in items if i.get("kind") != "video"), "videos": sum(1 for i in items if i.get("kind") == "video"),
                    "undated": len(items) - len(dated)})
    return res


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def header(g: Dict[str, Any]) -> str:
    """ONE line for a moment, the only place its date is written: 'G3: Sat 04 May 2026, afternoon, Zermatt (12 photos, 2 videos)'. The part of the day is left out when no item had a time of day; a moment of
    the small hours says it is the night of the day before's evening by its date alone (the date is the evening's); a moment with no capture time at all says so."""
    if not g.get("day"):
        what = "no capture time, in the order attached"
    else:
        d = datetime.datetime.strptime(g["day"], "%Y-%m-%d")
        what = d.strftime("%a %d %b %Y") + (f", {g['part']}" if g.get("part") else "") + (f", {g['place']}" if g.get("place") else "")
    counts = ", ".join(x for x in (_count(g["photos"], "photo") if g.get("photos") else "", _count(g["videos"], "video") if g.get("videos") else "") if x)
    return f"{g['id']}: {what} ({counts})"


# ----------------------------------------------------------------------------------------------- the repeats
def hamming(a: Any, b: Any) -> int:
    return bin(int(a) ^ int(b)).count("1")


def dhash(gray: Sequence[int]) -> int:
    """The 64-bit difference hash of a picture from its 9 x 8 grey values (row by row: 72 numbers): bit k is 1 when a pixel is brighter than the one to its right. The caller reduces the picture
    (the prepare step does it from the 768 px thumbnail it already has: no extra read, no paid call)."""
    h = 0
    for r in range(8):
        for c in range(8):
            h = (h << 1) | (1 if gray[r * 9 + c] > gray[r * 9 + c + 1] else 0)
    return h


def clusters(items: Sequence[Dict[str, Any]]) -> List[List[str]]:
    """The items that show the SAME moment: [[ids]] for every cluster of two or more, each in time order (then attach order). `items`: {"id", "kind", "at", "idx", "ph" (difference hash, int), "hash" (the file's
    own hash, any text), "dur" (a video's seconds)}.
      exact   the same file hash; or two photos whose hash differs in at most EXACT_BITS bits (the same picture from two roads: the phone's copy and My media's, a re-sent file), whenever they were taken
      burst   two photos at most NEAR_S seconds apart whose hash differs in at most NEAR_BITS bits (burst shots, the same pose twice)
      video   two whole clips with the same file hash, or the same capture time and the same length within 0.3 s (a video attached twice)
    The moments of ONE long video are never the same moment as each other."""
    ids = [i["id"] for i in items]
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    photos = [i for i in items if i.get("kind") != "video" and i.get("ph") is not None]
    for n, a in enumerate(photos):
        for b in photos[n + 1:]:
            d = hamming(a["ph"], b["ph"])
            if d <= EXACT_BITS:
                join(a["id"], b["id"])
            elif d <= NEAR_BITS and a.get("at") and b.get("at"):
                ta, tb = _dt(a["at"]), _dt(b["at"])
                if ta and tb and abs((ta - tb).total_seconds()) <= NEAR_S:
                    join(a["id"], b["id"])
    seen_hash: Dict[str, str] = {}
    for i in items:
        h = str(i.get("hash") or "")
        if h:
            if h in seen_hash:
                join(seen_hash[h], i["id"])
            else:
                seen_hash[h] = i["id"]
    vids = [i for i in items if i.get("kind") == "video" and i.get("at") and i.get("dur") and not i.get("moment")]
    for n, a in enumerate(vids):
        for b in vids[n + 1:]:
            if a["at"] == b["at"] and abs(float(a["dur"]) - float(b["dur"])) <= 0.3:
                join(a["id"], b["id"])
    by: Dict[str, List[Dict[str, Any]]] = {}
    for i in items:
        by.setdefault(find(i["id"]), []).append(i)
    out = []
    for members in by.values():
        if len(members) > 1:
            members.sort(key=lambda i: (i.get("at") or "9", int(i.get("idx") or 0), str(i["id"])))
            out.append([i["id"] for i in members])
    out.sort(key=lambda ids_: min(next((i.get("at") or "9") for i in items if i["id"] == x) for x in ids_))
    return out


_STOP = frozenset("a an the of in on at to and with while is are as its his her their it by from up down into over near beside then".split())


def _words(text: Any) -> set:
    return {w[:5] for w in re.findall(r"[a-zà-ÿ]{3,}", str(text or "").lower()) if w not in _STOP}   # (first five letters: washes / washed, frowns / frowning)


def video_clusters(items: Sequence[Dict[str, Any]], *, near_s: float = NEAR_S, jaccard: float = 0.3) -> List[List[str]]:
    """R404 (the same bath twice): two short video clips that show the SAME moment although they are two files: filmed at most `near_s` seconds apart and described with overlapping words (a share of
    at least `jaccard` of the content words they use together). The moments of ONE long video are never each other's repeats (they are cut from one file), and an item with no time or no description
    is never matched (no evidence). Each cluster is [ids] in time order; only used to keep a plan from showing the same moment twice, never to hide a clip from the writer."""
    cands = [i for i in items if i.get("kind") == "video" and not i.get("moment") and i.get("at") and _words(i.get("desc"))]
    parent = {i["id"]: i["id"] for i in cands}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for n, a in enumerate(cands):
        ta, wa = _dt(a["at"]), _words(a["desc"])
        for b in cands[n + 1:]:
            tb = _dt(b["at"])
            if ta is None or tb is None or abs((ta - tb).total_seconds()) > near_s:
                continue
            wb = _words(b["desc"])
            if len(wa & wb) / float(len(wa | wb)) >= jaccard:
                ra, rb = find(a["id"]), find(b["id"])
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
    by: Dict[str, List[Dict[str, Any]]] = {}
    for i in cands:
        by.setdefault(find(i["id"]), []).append(i)
    out = [[m["id"] for m in sorted(ms, key=lambda m: (m["at"], int(m.get("idx") or 0), str(m["id"])))] for ms in by.values() if len(ms) > 1]
    return sorted(out)


QUALITY_RANK = {"good": 2, "ok": 1, "poor": 0}


def representative(members: Sequence[Dict[str, Any]]) -> str:
    """The one shown for its moment: the best quality the picture reading gave (good, ok, poor), then a photo the reading really saw, then the earliest, then the lowest number. Deterministic."""
    def key(i: Dict[str, Any]) -> Tuple[int, int, str, int, str]:
        return (-QUALITY_RANK.get(str(i.get("quality") or "ok"), 1), 0 if i.get("reviewed") is not False else 1, i.get("at") or "9", int(i.get("idx") or 0), str(i["id"]))
    return sorted(members, key=key)[0]["id"]


# ----------------------------------------------------------------------------------------------- the whole timeline of a request
def item_of(a: Dict[str, Any], *, kind: str, idx: int) -> Dict[str, Any]:
    """The timeline item of a photo (`P3`) or of a clip / video moment asset: reads what `stamp` settled (`taken`, `taken_src`, `taken_conf`, `taken_prec`) and the facts the repeats need (`ph`, `hash`)."""
    moment = a.get("moment") if isinstance(a.get("moment"), dict) else None
    at = (moment or {}).get("taken") or a.get("taken") or ((a.get("source_header") or {}).get("taken") if moment else None)
    src = (moment or {}).get("taken_src") or a.get("taken_src") or ("stored" if at else "order")
    tz = (moment or {}).get("taken_tz") or a.get("taken_tz")
    return {"id": a["id"], "kind": kind, "at": str(at)[:19] if at and _dt(at) else None, "idx": idx, "where": a.get("where"), "prec": a.get("taken_prec") or "second", "src": src, "tz": tz,
            "utc": bool(a.get("taken_utc")) or (src == "container" and not tz),
            "ph": int(a["ph"], 16) if isinstance(a.get("ph"), str) and a.get("ph") else None, "hash": a.get("hash") if kind == "video" else None, "quality": a.get("quality"), "reviewed": a.get("reviewed"),
            "dur": a.get("duration"), "moment": bool(moment), "src_video": (moment or {}).get("src"), "desc": (a.get("summary") or "") if kind == "video" else ""}


def build(photos: Sequence[Dict[str, Any]], clips: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The timeline of a request. Photos first (their `idx` is their number's place in the list: prepare already numbered them in time order) and then the video items. A long video is placed as ONE
    item (the time of its first moment) so its moments stay together in one group; the moments follow it in start order.
    -> {"order": [ids], "groups": [...], "by_id": {id: item}, "group_of": {id: index of its group}, "dated_share" (of the photos; of the videos when there are no photos), "n_dated", "n_items", "clusters": [[ids]]}"""
    items: List[Dict[str, Any]] = [item_of(p, kind="photo", idx=n) for n, p in enumerate(photos)]
    n0 = len(items)
    moments: Dict[Any, List[Dict[str, Any]]] = {}
    for n, a in enumerate(clips or []):
        it = item_of(a, kind="video", idx=n0 + n)
        if it["moment"]:
            moments.setdefault(it["src_video"], []).append(it)
        else:
            items.append(it)
    flat_all = [i for i in items] + [m for ms in moments.values() for m in ms]
    fb = common_tz(flat_all)
    if fb is not None:   # a container's UTC time with no zone of its own is moved to local time by the one zone every item that knows its zone shares (never guessed when two zones are in play)
        for it in flat_all:
            if it.get("utc") and not it.get("tz") and it.get("at"):
                it["at"] = (_dt(it["at"]) + datetime.timedelta(minutes=fb)).strftime(_FMT)
                it["utc"], it["tz"] = False, tz_text(fb)
    anchors = []
    for src, ms in moments.items():
        ms.sort(key=lambda i: (i["at"] or "9", i["idx"]))
        head = dict(ms[0])
        head["members"] = [m["id"] for m in ms]
        head["id"] = f"S{src}"
        anchors.append(head)
    items += anchors
    ids = order(items)
    head = {i["id"]: i for i in items}
    has_dated = {k: any(i.get("at") for i in items if i.get("kind") == k) for k in {i.get("kind") for i in items}}
    for i in items:   # an item of a kind with no capture time at all has no neighbour to sit by: it is an orphan
        i["orphan"] = not i.get("at") and not has_dated[i.get("kind")]
    gs = groups([head[i] for i in ids])
    for g in gs:   # a long video's moments sit with the video
        g["ids"] = [m for i in g["ids"] for m in (head[i].get("members") or [i])]
    group_of = {m: n for n, g in enumerate(gs) for m in g["ids"]}
    by_id = {i["id"]: i for i in items if not i.get("members")}
    by_id.update({m["id"]: m for ms in moments.values() for m in ms})
    cl = clusters([i for i in by_id.values() if not i.get("moment")])
    vcl = video_clusters(list(by_id.values()))
    dated = sum(1 for i in items if i.get("at"))
    main = [i for i in items if i.get("kind") == "photo"] or items   # the share of the photos that have a time (of the videos, for a request of videos only): undated videos do not make a dated trip undated
    return {"order": [m for i in ids for m in (head[i].get("members") or [i])], "groups": gs, "by_id": by_id, "group_of": group_of, "dated_share": (sum(1 for i in main if i.get("at")) / len(main)) if main else 0.0,
            "n_dated": dated, "n_items": len(items), "clusters": cl, "video_clusters": vcl}
