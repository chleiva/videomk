"""R427 S6 (docs/SOURCING_V2_R427.md): pictures from PUBLIC-DOMAIN ARCHIVES, in the sourcing waterfall after Wikipedia/Commons and before Openverse (stock.scout_waterfall).

Three routes, each only for the subjects it is good at (`route`, a pure function of the scene's query and alt, no model, no network: an unrelated scene never touches these APIs):
  nasa         NASA Image and Video Library (images-api.nasa.gov, no key)      space, Earth seen from space, science and aerospace
  loc          Library of Congress photographs (www.loc.gov, JSON API, no key)  historical subjects (a year before 1990, a war, a treaty, a named historical person or place)
  smithsonian  Smithsonian Open Access (api.si.edu, api.data.gov key)          historical and cultural subjects (museum objects, art, costume, folk culture)
Licence: ONLY what the record itself says is public domain or CC0, read per item (`nasa_rights`, `loc_rights`, `si_rights`); anything unclear, third-party or restricted is dropped and counted in the trace
(`why`). The candidates go to the same reviewer as every other source; this module only decides that a picture MAY be used and is about the named thing, never that it is right.
  * NASA: generally not copyrighted, but every item is read: the credit (`secondary_creator`, `photographer`, a "Credit:" line of the description) must name only NASA and other US-government
    producers (NASA centres, JPL, USGS, NOAA ...; a person's name is fine behind a NASA unit: "NASA/Ben Smegelsky"); ESA, JAXA, METI, a university or any company means a third party and the item is
    dropped; so is an item whose text mentions copyright, permission, a licence, a logo, an insignia or a mission patch, or whose subject is a portrait of a person (NASA's guidelines reserve the
    likeness of astronauts and other people, and logos). No credit at all and a NASA centre code: NASA.
  * Library of Congress: only an item whose rights statement says "no known restrictions" (on publication) or "public domain"; a statement that also says anything restrictive, or no statement, drops it.
  * Smithsonian: only media whose `usage.access` is CC0 on a record whose own usage is CC0, from the museums of history, art and culture (not natural-history specimens, not the museum of the American Indian), and
    whose "Restrictions & Rights" text carries no copyright claim.
Rights record, attribution text, rank A (public domain or CC0), ledger entry, on-frame credit and the S0 trace are those of S5 (engine/wiki_media.py, stock.ledger_entry, stock.credit_line).
Etiquette: the descriptive User-Agent of netsafe (with the owner's contact), ONE request at a time with a gap, backoff on 429 and 5xx, an in-memory cache, at most two searches per route per picture, and a
host that answers 403 or 429 is left alone for ten minutes (the Library of Congress puts a bot challenge in front of its API: it is never tried to get around). A failure is a trace note and an empty list.
"""
import html
import logging
import re
import threading
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import media_trace, netsafe, query_rewrite as qr
from .netsafe import FetchError

NASA_SEARCH = "https://images-api.nasa.gov/search"
NASA_LANDING = "https://images.nasa.gov/details/"
NASA_GUIDELINES = "https://www.nasa.gov/nasa-brand-center/images-and-media/"
LOC_SEARCH = "https://www.loc.gov/photos/"
SI_SEARCH = "https://api.si.edu/openaccess/api/v1.0/search"
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
MIN_GAP_S = 0.5
TTL_S, TTL_NEG_S, PAUSE_S = 3600.0, 600.0, 600.0
CACHE_MAX = 200
MAX_SEARCHES = 2                  # per route per picture
RAW_ROWS = 20                     # results asked of NASA; rows asked of Smithsonian
PER_ROUTE = {"nasa": 5, "loc": 4, "smithsonian": 4}
MAX_CANDIDATES = 8                # the archive group shown to the reviewer


# ----------------------------------------------------------------------------- the router (pure)
_NASA_WORDS = frozenset("""nasa astronaut astronauts cosmonaut cosmonauts apollo artemis voyager hubble webb jwst satellite satellites orbit orbiter orbital spacecraft spaceship spacewalk rocket rockets iss
galaxy galaxies nebula supernova comet asteroid asteroids meteor planet planets exoplanet mars jupiter saturn venus neptune uranus pluto lunar moon cosmos cosmic universe aurora eclipse hurricane cyclone typhoon
wildfire wildfires glacier glaciers landsat modis viirs aerospace aeronautics spaceflight telescope telescopes astronomy astronomical""".split())
_NASA_PHRASES = ("space station", "space shuttle", "space telescope", "space exploration", "space race", "space program", "space agency", "outer space", "deep space", "from space", "in space", "of space",
                 "solar system", "milky way", "black hole", "ice sheet", "blue marble", "earth observation", "remote sensing", "mission control", "launch pad", "cape canaveral", "kennedy space",
                 "wind tunnel", "solar flare", "from orbit", "earth from")
_NASA_WEAK = frozenset("space earth sun star stars science scientific laboratory experiment physics climate".split())   # two of these together, never one alone ("open space", "down to earth")

_HIST_WORDS = frozenset("""history historical archival war wars wwi ww1 wwii ww2 battle battles battlefield treaty armistice pact tribunal revolution empire dynasty medieval ancient renaissance colonial
colony suffrage abolition slavery segregation prohibition pioneer pioneers assassination coup regiment infantry cavalry trench trenches blitz holocaust nazi nazis fascist fascists soviet ussr kaiser tsar czar
emperor hitler stalin churchill roosevelt truman mussolini lenin napoleon lincoln gandhi molotov ribbentrop eisenhower macarthur hirohito tojo hiroshima nagasaki normandy dunkirk stalingrad nuremberg auschwitz
titanic gettysburg""".split())
_HIST_PHRASES = ("world war", "great war", "cold war", "civil war", "civil rights", "great depression", "dust bowl", "gold rush", "industrial revolution", "world fair", "pearl harbor", "d day", "iwo jima",
                 "berlin wall", "third reich", "ellis island", "wright brothers", "boston tea party", "american revolution", "french revolution", "russian revolution")
_CULT_WORDS = frozenset("""culture cultural heritage folk folklore artifact artifacts museum sculpture sculptures pottery ceramics ceramic textile textiles quilt quilts costume costumes manuscript manuscripts
painting paintings jazz""".split())
_CULT_PHRASES = ("musical instrument", "musical instruments", "fine art", "folk art", "african american", "decorative arts")
LAST_HISTORIC_YEAR = 1989


def _hits(words: Sequence[str], text: str, singles: frozenset, phrases: Sequence[str]) -> bool:
    return any(w in singles for w in words) or any((" " + p + " ") in text for p in phrases)


def route(query: str, alt: str = "") -> List[str]:
    """Which archives may know this scene, in waterfall order (nasa, loc, smithsonian); [] for most scenes. Decided from the words of the QUERY and the ALT only (the narration never opens an
    archive): space and science cues -> nasa; a year before 1990 or a historical cue -> loc and smithsonian; a cultural or museum cue -> smithsonian."""
    text = " " + qr.norm(f"{query} {alt}") + " "
    words = text.split()
    yrs = [int(re.sub(r"\D", "", y)) for y in qr.years(query) + qr.years(alt)]
    out: List[str] = []
    if _hits(words, text, _NASA_WORDS, _NASA_PHRASES) or len({w for w in words if w in _NASA_WEAK}) >= 2:
        out.append("nasa")
    historic = any(y <= LAST_HISTORIC_YEAR for y in yrs) or _hits(words, text, _HIST_WORDS, _HIST_PHRASES)
    if historic:
        out.append("loc")
    if historic or _hits(words, text, _CULT_WORDS, _CULT_PHRASES):
        out.append("smithsonian")
    return out


# ----------------------------------------------------------------------------- one polite client (serial, spaced, retried, cached, a host that refuses is left alone)
class Client:
    def __init__(self, fetch: Optional[Callable[[str], Any]] = None, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep, gap: float = MIN_GAP_S):
        self.fetch = fetch or (lambda u: netsafe.fetch_json(u, timeout=15))
        self.clock, self.sleep, self.gap = clock, sleep, gap
        self.cache: Dict[str, Tuple[float, Any]] = {}
        self.paused: Dict[str, float] = {}
        self.lock = threading.Lock()
        self.last = -1e9
        self.calls = 0

    def get(self, url: str) -> Any:
        host = urllib.parse.urlsplit(url).hostname or ""
        with self.lock:
            hit = self.cache.get(url)
            if hit and hit[0] > self.clock():
                return hit[1]
            if self.paused.get(host, 0.0) > self.clock():
                raise FetchError("host paused", status=429)
            wait = self.gap - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
            try:
                data = netsafe.with_retry(self.fetch, url, sleep=self.sleep, max_tries=3, base_delay=1.0, max_wait=8.0, max_total_s=20.0)
            except FetchError as e:
                if int(getattr(e, "status", 0) or 0) in (403, 429):   # a refusal or a rate limit: no retry loop, and no more requests for a while
                    self.paused[host] = self.clock() + PAUSE_S
                raise
            except ValueError as e:   # a 200 that is not JSON (a challenge page): the same, the host rests
                self.paused[host] = self.clock() + PAUSE_S
                raise FetchError("not json", status=403) from e
            finally:
                self.last = self.clock()
                self.calls += 1
            if not isinstance(data, (dict, list)):
                raise FetchError("unexpected answer")
            if len(self.cache) >= CACHE_MAX:
                self.cache.pop(next(iter(self.cache)))
            self.cache[url] = (self.clock() + TTL_S, data)
            return data


_default = Client()


def client_for(fetch: Optional[Callable[..., Any]]) -> Client:
    """The shared client (one cache per container) unless a caller brings its own fetch (the recorded fixtures of the tests)."""
    return _default if fetch is None or fetch is netsafe.fetch_json else Client(fetch, gap=0.0)


# ----------------------------------------------------------------------------- shared helpers
def _plain(value: Any, limit: int = 300) -> str:
    t = re.sub(r"<[^>]*>", " ", str(value or ""))
    return re.sub(r"\s+", " ", html.unescape(t)).strip()[:limit]


def _flat(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(_flat(v) for v in value)
    if isinstance(value, dict):
        return " ".join(_flat(v) for v in value.values())
    return str(value or "")


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _words(text: str) -> set:
    return {_stem(w) for w in qr.norm(text).split()}


def says_it(text: str, query: str, names: Sequence[str]) -> bool:
    """The record's own text talks about what the scene asks for: every word of each NAME of the scene is in it; with no name, at least half of the query's content words."""
    have = _words(text)
    need = [_stem(w) for n in names for w in qr.norm(n).split() if w not in qr.STOP]
    if need:
        return all(w in have for w in need)
    cw = list(dict.fromkeys(_stem(w) for w in qr.content_words(query)))
    return bool(cw) and sum(1 for w in cw if w in have) * 2 >= len(cw)


def _fit(w: int, h: int, orient: str) -> bool:
    from . import stock
    return stock.relaxed_fits(w, h, orient)


def _attribution(title: str, creator: str, lic: str, lic_url: str, via: str, landing: str) -> str:
    who = f" by {creator}" if creator else ""
    return f'"{title}"{who}, {lic} ({lic_url}), via {via} {landing}'.strip()[:400]


# ----------------------------------------------------------------------------- NASA
_NASA_UNITS = frozenset("""nasa|jpl|jpl caltech|nasa jpl|nasa jpl caltech|gsfc|goddard|goddard space flight center|nasa goddard space flight center|nasas goddard space flight center|nasa gsfc|jsc|johnson space center|
nasa johnson space center|nasa jsc|ksc|kennedy space center|nasa kennedy space center|nasa ksc|msfc|marshall space flight center|nasa marshall space flight center|nasa msfc|ames|ames research center|
nasa ames research center|nasa ames|arc|larc|langley research center|nasa langley research center|nasa langley|grc|glenn research center|nasa glenn research center|afrc|armstrong flight research center|
nasa armstrong flight research center|ssc|stennis space center|nasa stennis space center|hq|nasa hq|nasa headquarters|headquarters|earth observatory|nasa earth observatory|nasas earth observatory|usgs|noaa|
landsat|modis|viirs|suomi npp|sdo|solar dynamics observatory|scientific visualization studio|nasa scientific visualization studio|nasas scientific visualization studio""".replace("\n", "").split("|"))
_CENTERS = frozenset("jsc ksc gsfc jpl msfc arc larc grc afrc ssc hq".split())
_ORG_WORDS = re.compile(r"\b(university|universit|institute|institut|agency|esa|jaxa|cnes|asi|dlr|csa|isro|roscosmos|inc|llc|ltd|corp|corporation|company|co|foundation|museum|college|society|team|laboratory|laboratories|"
                        r"observatory|boeing|lockheed|spacex|northrop|airbus|getty|reuters|associated press|ap)\b", re.I)
_PERSON = re.compile(r"^[A-ZÀ-Ý][\w.'’-]+(?: [A-ZÀ-Ý][\w.'’-]+){1,2}$")
_NASA_RED_FLAGS = re.compile(r"©|\(c\)\s*\d{4}|copyright|all rights reserved|used with permission|with permission|permission of|reproduced (by|with)|licen[cs]ed|courtesy of (?!nasa|jpl|goddard|the national aeronautics)|"
                             r"trademark|\blogos?\b|insignia|emblem|mission patch|crew patch|model release|release form|not for commercial|stock (photo|image)|getty|shutterstock|istock|alamy", re.I)
_NASA_PEOPLE = re.compile(r"\bportraits?\b|official (astronaut )?(photo|photograph)|crew photo|headshot|astronaut candidates? (class|group)", re.I)


def _credit_tokens(*fields: str) -> List[str]:
    toks: List[str] = []
    for f in fields:
        for part in re.split(r"[/;,]|<br\s*/?>|\band\b|&amp;|&", str(f or "")):
            p = _plain(part, 80).strip(" .")
            if p:
                toks.append(p)
    return toks


def nasa_rights(data: Dict[str, Any]) -> Tuple[Optional[str], str]:
    """-> (credit text, "") for an item that may be used, or (None, reason): third_party, flagged, people, not_image."""
    if str(data.get("media_type") or "") != "image":
        return None, "not_image"
    desc = str(data.get("description") or "")
    title = _plain(data.get("title"), 200)
    text = f"{title} {_plain(desc, 1500)}"
    if _NASA_RED_FLAGS.search(text):
        return None, "flagged"
    if _NASA_PEOPLE.search(title):
        return None, "people"
    m = re.search(r"credit\s*:\s*([^<\n]{2,160})", desc, re.I)
    fields = [str(data.get("secondary_creator") or ""), str(data.get("photographer") or ""), m.group(1) if m else ""]
    toks = _credit_tokens(*fields)
    if not toks:
        return ("NASA", "") if str(data.get("center") or "").lower() in _CENTERS else (None, "third_party")
    has_unit = any(qr.norm(t) in _NASA_UNITS for t in toks)
    for t in toks:
        n = qr.norm(t)
        if n in _NASA_UNITS or re.fullmatch(r"iss\d{2,3}", n):   # "ISS67": the station expedition whose crew took the picture
            continue
        if has_unit and _PERSON.match(t) and not _ORG_WORDS.search(t):   # "NASA/Ben Smegelsky": a person behind a NASA unit
            continue
        return None, "third_party"
    credit = "/".join(dict.fromkeys(toks))[:80]
    return (credit if has_unit else "NASA/" + credit), ""   # an expedition number alone ("ISS67") is credited as NASA's


def _nasa_links(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for lk in item.get("links") or []:
        href = str(lk.get("href") or "")
        if lk.get("render") == "image" and href.startswith("https://images-assets.nasa.gov/") and re.search(r"\.(jpe?g|png)$", href, re.I):
            out.append({"href": href, "w": int(lk.get("width") or 0), "h": int(lk.get("height") or 0), "size": int(lk.get("size") or 0), "rel": lk.get("rel")})
    return out


def _nasa_title(data: Dict[str, Any]) -> str:
    t = _plain(data.get("title"), 160)
    if not t or t == str(data.get("nasa_id")) or re.fullmatch(r"[\w\-~]+", t):   # a raw file number is not a title: the first sentence of the caption
        d = _plain(data.get("description_508") or data.get("description"), 400)
        d = re.sub(r"^[\w\-]+ \([^)]*\)\s*-+\s*", "", d)   # "iss068e036000 (Jan. 2, 2023) --- "
        t = re.split(r"(?<=[.!?])\s", d)[0] if d else t
    return t[:110]


def _guard_facts(data: Dict[str, Any]) -> Dict[str, str]:
    """R449: what the record says about WHEN and WHAT, read only by the mission guard (engine/qa_defects_r440.mismatch): the date it was created (a year check: a 1973 Skylab frame is not 1969) and the start of its caption (a
    title of "Saturn Apollo Program" says nothing; its caption says Apollo 10). Never shown, never stored in the editor's pool."""
    out: Dict[str, str] = {}
    d = str(data.get("date_created") or "")[:10]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
        out["taken"] = d
    desc = _plain(data.get("description_508") or data.get("description"), 320)
    if desc:
        out["desc"] = desc
    return out


def nasa_candidate(item: Dict[str, Any], entity: str, orient: str, big: bool) -> Tuple[Optional[Dict[str, Any]], str]:
    data = (item.get("data") or [{}])[0]
    credit, why = nasa_rights(data)
    if credit is None:
        return None, why
    links = _nasa_links(item)
    if not links:
        return None, "no_image"
    thumb = next((l for l in links if l["rel"] == "preview"), None) or min(links, key=lambda l: l["w"] or 10**6)
    usable = [l for l in links if "~orig" not in l["href"] or 0 < l["size"] <= 12_000_000]
    best = max(usable, key=lambda l: l["w"] * l["h"]) if usable else None
    if not best or not _fit(best["w"], best["h"], orient):
        return None, "size_or_shape"
    large = next((l for l in links if "~large" in l["href"] and _fit(l["w"], l["h"], orient)), None)
    orig = next((l for l in usable if "~orig" in l["href"]), None)
    default = large or best
    if big:   # a 4K video asks for the original first (when it is a bitmap that fits in memory), then the 1920 rendering
        first, second = (orig or default), (default if orig else None)
    else:
        first, second = default, (orig if orig and orig is not default else None)
    nid = str(data.get("nasa_id") or "")
    if not nid:
        return None, "no_id"
    title = _nasa_title(data)
    landing = NASA_LANDING + urllib.parse.quote(nid)
    lic = "Public domain"
    full = first["href"]
    alt_url = second["href"] if second and second["href"] != full else ""
    return {
        "provider": "nasa", "id": nid[:120], "thumb_url": thumb["href"], "full_url": full, "full_alt": alt_url, "width": first["w"], "height": first["h"], "creator": credit, "creator_url": "",
        "landing_url": landing, "license": lic, "license_url": NASA_GUIDELINES, "alt": title, "download_location": "",
        "attribution": _attribution(title, credit, lic, NASA_GUIDELINES, "NASA Image and Video Library", landing), "rank": "A", "entity": entity,
        **_guard_facts(data),
    }, ""


def nasa_search(cl: Client, phrase: str, names: Sequence[str], orient: str, big: bool, years: Optional[Tuple[int, int]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, int], int]:
    """`years` (R449): the library's own `year_start` / `year_end` filter: its free-text search ANDs every word, so the YEAR is asked as a filter, not as a word that the captions rarely contain."""
    params = {"q": phrase, "media_type": "image", "page_size": RAW_ROWS}
    if years:
        params.update({"year_start": int(years[0]), "year_end": int(years[1])})
    url = NASA_SEARCH + "?" + urllib.parse.urlencode(params)
    items = ((cl.get(url) or {}).get("collection") or {}).get("items") or []
    out: List[Dict[str, Any]] = []
    why: Dict[str, int] = {}
    seen = set()
    for it in items:
        data = (it.get("data") or [{}])[0]
        nid = str(data.get("nasa_id") or "")
        if not nid or nid in seen:
            continue
        seen.add(nid)
        text = " ".join([_plain(data.get("title"), 200), _plain(data.get("description_508") or data.get("description"), 1500), _flat(data.get("keywords"))])
        if not says_it(text, phrase, names):
            why["off_topic"] = why.get("off_topic", 0) + 1
            continue
        c, reason = nasa_candidate(it, phrase, orient, big)
        if c is None:
            why[reason] = why.get(reason, 0) + 1
            continue
        out.append(c)
        if len(out) >= PER_ROUTE["nasa"]:
            break
    return out, why, len(items)


# ----------------------------------------------------------------------------- Smithsonian Open Access
_SI_UNITS = ("NMAH", "NPG", "NASM", "NMAAHC", "SAAM", "CHNDM", "FSG", "NPM", "SIA", "HMSG", "ACM", "NMAFA", "AAA", "SAAMOA", "ACMA", "NMAAHCSC")
_SI_RIGHTS_OK = re.compile(r"no known copyright restrictions|public domain|proper usage is the responsibility of the user|cc0|no restrictions", re.I)
_SI_RIGHTS_NO = re.compile(r"copyright|©|rights reserved|permission|licen[cs]e|restrict|reproduc", re.I)


def si_rights(row: Dict[str, Any]) -> Tuple[bool, str]:
    """The record may be used: a museum of history, art or culture, a CC0 record, no copyright claim in its rights text."""
    unit = str(row.get("unitCode") or (row.get("content") or {}).get("descriptiveNonRepeating", {}).get("unit_code") or "").upper()
    if not unit.startswith(_SI_UNITS) or unit.startswith("NMAI"):
        return False, "unit"
    dn = (row.get("content") or {}).get("descriptiveNonRepeating") or {}
    if str((dn.get("metadata_usage") or {}).get("access") or "").upper() != "CC0":
        return False, "not_cc0"
    ft_rights = (((row.get("content") or {}).get("freetext") or {}).get("objectRights")) or []
    rights = _plain(" ".join(str(x.get("content") or "") for x in ft_rights if isinstance(x, dict)), 600)   # the label "Restrictions & Rights" is not part of the statement
    if _SI_RIGHTS_NO.search(_SI_RIGHTS_OK.sub(" ", rights)):
        return False, "rights_text"
    return True, ""


def _si_maker(freetext: Dict[str, Any]) -> str:
    for n in freetext.get("name") or []:
        if str(n.get("label") or "").lower() in ("artist", "photographer", "maker", "creator", "author", "designer", "publisher", "printer", "engraver"):
            return _plain(n.get("content"), 80)
    return ""


def si_candidate(row: Dict[str, Any], entity: str, orient: str) -> Tuple[Optional[Dict[str, Any]], str]:
    ok, why = si_rights(row)
    if not ok:
        return None, why
    content = row.get("content") or {}
    dn, ft = content.get("descriptiveNonRepeating") or {}, content.get("freetext") or {}
    media = (dn.get("online_media") or {}).get("media") or []
    pick = None
    for m in media:
        if str(m.get("type") or "") != "Images" or str((m.get("usage") or {}).get("access") or "").upper() != "CC0":
            continue
        ids = str(m.get("idsId") or "")
        if not ids or not re.fullmatch(r"[\w:./\-]+", ids) or not str(m.get("content") or "").startswith("https://ids.si.edu/"):
            continue
        if _fit(int(m.get("width") or 0), int(m.get("height") or 0), orient):
            pick = m
            break
    if not pick:
        return None, "size_or_shape" if media else "no_media"
    ids = str(pick["idsId"])
    base = "https://ids.si.edu/ids/deliveryService?id=" + urllib.parse.quote(ids, safe=":/.-_")
    title = _plain((dn.get("title") or {}).get("content") or row.get("title"), 140)
    museum = _plain(dn.get("data_source"), 80) or "Smithsonian Institution"
    maker = _si_maker(ft)
    landing = str(dn.get("record_link") or dn.get("guid") or "")
    if not landing.startswith("http"):
        return None, "no_landing"
    landing = landing.replace("http://", "https://", 1)
    w, h = int(pick.get("width") or 0), int(pick.get("height") or 0)
    return {
        "provider": "smithsonian", "id": (str(dn.get("record_ID") or row.get("id")) + "/" + ids)[:120], "thumb_url": base + "&max=500", "full_url": base + "&max=2000", "full_alt": "", "width": w, "height": h,
        "creator": museum, "creator_url": "", "landing_url": landing, "license": "CC0", "license_url": CC0_URL, "alt": title, "download_location": "",
        "attribution": _attribution(title + (f", {maker}" if maker else ""), museum, "CC0", CC0_URL, "Smithsonian Open Access", landing), "rank": "A", "entity": entity,
    }, ""


def si_search(cl: Client, phrase: str, names: Sequence[str], orient: str, key: str) -> Tuple[List[Dict[str, Any]], Dict[str, int], int]:
    text = qr.norm(phrase)
    parts: List[str] = []
    for n in names:   # a name of two words or more is searched as a phrase ("Pearl Harbor"), the other words each on their own
        nn = qr.norm(n)
        if len(nn.split()) > 1 and nn in text:
            parts.append('"' + nn + '"')
            text = text.replace(nn, " ")
    parts += [w for w in text.split() if w not in qr.STOP]
    q = " AND ".join(parts[:6] + ["online_visual_material:true"])
    url = SI_SEARCH + "?" + urllib.parse.urlencode({"q": q, "start": 0, "rows": RAW_ROWS, "api_key": key})
    rows = (((cl.get(url) or {}).get("response") or {}).get("rows")) or []
    out: List[Dict[str, Any]] = []
    why: Dict[str, int] = {}
    for row in rows:
        text = " ".join([_plain(row.get("title"), 200), _flat((row.get("content") or {}).get("freetext")), _flat((row.get("content") or {}).get("indexedStructured"))])
        if not says_it(text, phrase, names):
            why["off_topic"] = why.get("off_topic", 0) + 1
            continue
        c, reason = si_candidate(row, phrase, orient)
        if c is None:
            why[reason] = why.get(reason, 0) + 1
            continue
        out.append(c)
        if len(out) >= PER_ROUTE["smithsonian"]:
            break
    return out, why, len(rows)


# ----------------------------------------------------------------------------- Library of Congress
_LOC_OK = re.compile(r"no known (copyright )?restrictions?( on (publication|use|reproduction|distribution))?|public domain|no restrictions on", re.I)
_LOC_NO = re.compile(r"copyright|©|rights reserved|permission|licen[cs]e|restrict|privacy|publicity|trademark|may (be )?(protected|restricted)|not (in|a) public domain", re.I)


def loc_rights(rec: Dict[str, Any]) -> Tuple[bool, str]:
    """The rights statement of the record (any of the fields the API carries it in, on the result or on its `item`) says no known restrictions or public domain, and nothing restrictive besides."""
    parts: List[str] = []
    for src in (rec, rec.get("item") if isinstance(rec.get("item"), dict) else {}):
        for k in ("rights_advisory", "rights", "rights_information", "rights_statement"):
            if src.get(k):
                parts.append(_flat(src.get(k)))
    text = _plain(" ".join(parts), 800)
    if not text:
        return False, "no_rights"
    if not _LOC_OK.search(text):
        return False, "rights_text"
    rest = _LOC_OK.sub(" ", text)
    if _LOC_NO.search(rest):
        return False, "rights_text"
    return True, ""


def _loc_images(rec: Dict[str, Any]) -> List[str]:
    urls = [u for u in (rec.get("image_url") or []) if isinstance(u, str)]
    out = []
    for u in urls:
        u = u.split("#")[0]
        u = ("https:" + u) if u.startswith("//") else u.replace("http://", "https://", 1)
        if re.search(r"\.(jpe?g|png)(\?.*)?$", u, re.I) and urllib.parse.urlsplit(u).hostname in ("tile.loc.gov", "www.loc.gov", "cdn.loc.gov"):
            out.append(u)
    return out


def loc_candidate(rec: Dict[str, Any], entity: str) -> Tuple[Optional[Dict[str, Any]], str]:
    ok, why = loc_rights(rec)
    if not ok:
        return None, why
    imgs = _loc_images(rec)
    if not imgs:
        return None, "no_image"
    landing = str(rec.get("id") or rec.get("url") or "").replace("http://", "https://", 1)
    if not landing.startswith("https://www.loc.gov/"):
        return None, "no_landing"
    title = _plain(rec.get("title"), 140)
    contrib = rec.get("contributor") or (rec.get("item") or {}).get("contributor_names") or []
    maker = _plain(contrib[0] if isinstance(contrib, list) and contrib else contrib, 80) if contrib else ""
    maker = re.sub(r",?\s*(photographer|creator|artist|publisher|printer)s?\.?$", "", maker, flags=re.I).strip()
    creator = maker or "Library of Congress"
    lic = "No known restrictions on publication"
    return {
        "provider": "loc", "id": re.sub(r"\W+", "-", landing.rstrip("/").split("/")[-1])[:60] or "item", "thumb_url": imgs[0], "full_url": imgs[-1], "full_alt": "", "width": 0, "height": 0,
        "dims_unknown": True, "creator": creator, "creator_url": "", "landing_url": landing, "license": lic, "license_url": "https://www.loc.gov/rr/print/res/rights.html", "alt": title, "download_location": "",
        "attribution": _attribution(title, maker, lic, "https://www.loc.gov/rr/print/res/rights.html", "Library of Congress", landing), "rank": "A", "entity": entity,
    }, ""


def loc_search(cl: Client, phrase: str, names: Sequence[str]) -> Tuple[List[Dict[str, Any]], Dict[str, int], int]:
    url = LOC_SEARCH + "?" + urllib.parse.urlencode({"q": phrase, "fo": "json", "c": 12, "fa": "online-format:image"})
    recs = (cl.get(url) or {}).get("results") or []
    out: List[Dict[str, Any]] = []
    why: Dict[str, int] = {}
    for rec in recs:
        text = " ".join([_plain(rec.get("title"), 200), _flat(rec.get("description")), _flat(rec.get("subject")), _flat(rec.get("location"))])
        if not says_it(text, phrase, names):
            why["off_topic"] = why.get("off_topic", 0) + 1
            continue
        c, reason = loc_candidate(rec, phrase)
        if c is None:
            why[reason] = why.get(reason, 0) + 1
            continue
        out.append(c)
        if len(out) >= PER_ROUTE["loc"]:
            break
    return out, why, len(recs)


# ----------------------------------------------------------------------------- the route
def _name_in(phrase: str, ents: Sequence[qr.Entity]) -> List[str]:
    """The scene's main NAME as far as this search phrase carries it: the first entity (best first) all of whose words are in the phrase, with the word that follows it when the phrase has that too
    ("Indian subcontinent"); [] when the phrase carries no name (then the query's content words judge)."""
    have = set(qr.norm(phrase).split())
    for e in ents:
        if all(w in have for w in qr.norm(e.text).split()):
            ext = qr.norm(e.extended).split() if e.extended else []
            return [e.extended if ext and all(w in have for w in ext) else e.text]
    return []


def _space_topic(topic: str) -> bool:
    from . import qa_defects_r449 as q9
    return bool(q9.anchor(topic))


NASA_ENOUGH = 4   # R449: the NASA ladder stops asking when this many usable pictures were found


def nasa_plan(query: str, alt: str, narration: str, topic: str, ents: Sequence[qr.Entity]) -> Tuple[List[Tuple[str, List[str], Optional[Tuple[int, int]]]], str]:
    """R449: the questions to ask the NASA library for a beat: [(phrase, names the record must say, (year_start, year_end) or None)], and why ("mission", "year", "" for the R427 order).
      mission  the video is about a numbered mission (Apollo 11) and the beat is about it: the mission with the beat's own names and the library's word for the event, most specific first, the year of the video as the
               library's own filter ("Apollo 11 Saturn V", "Apollo 11 liftoff", "Apollo 11 lunar module", ...: what returns the photographs of THAT mission; a long query of every word of the beat found 2 records)
      year     the beat names a year ("Kennedy addressing Congress 1961"): its names and nouns, the year as the filter
    """
    from . import qa_defects_r449 as q9

    if not topic:   # (the beat step always passes the video's topic; a caller that does not gets the questions of R427)
        return [], ""
    anc = q9.anchor(topic)
    beat_text = f"{query} {alt} {narration}"
    if anc and q9.applies(anc, beat_text):
        yr = q9.year_range(anc)
        return [(r, [anc["name"]], yr) for r in q9.ladder(query, alt, narration, anc)], "mission"
    yrs = q9.beat_years(f"{query} {alt}")
    terms = q9.scene_terms(query, alt)
    if yrs and terms:
        names = _name_in(terms, ents)
        short = " ".join(terms.split()[:2])
        out = [(terms, names, yrs)] + ([(short, _name_in(short, ents), yrs)] if short != terms and len(short.split()) >= 2 else [])
        return out, "year"
    return [], ""


def candidates(query: str, alt: str, narration: str, *, aspect: str = "", big: bool = False, smithsonian_key: str = "", fetch: Optional[Callable[..., Any]] = None,
               client: Optional[Client] = None, limit: int = MAX_CANDIDATES, topic: str = "") -> List[Dict[str, Any]]:
    """The archive candidates of a picture beat (see the module's text): [] without a single request for a scene no route is for. Never raises; the trace gets one line per route.
    `topic` (R449): the video's title and description; a video about a numbered space mission opens the NASA route for every beat that is about it (the beat's own words may not say "NASA" or "Apollo")."""
    from . import stock

    try:
        routes = route(query, alt)
        ents = qr.entities(query, alt, narration)
        plan9, why9 = nasa_plan(query, alt, narration, topic, ents)
        if why9 and "nasa" not in routes and (why9 == "mission" or _space_topic(topic)):   # a space video asks the NASA library for its beats about a year too (Kennedy's 1961 speech)
            routes = ["nasa"] + routes
        if not routes:
            return []
        cl = client or client_for(fetch)
        orient = stock.frame_orientation(aspect)
        vs = qr.variants(query, alt, narration)
        order = ([vs[1]] if len(vs) > 1 else []) + [vs[0]] if vs else []   # the specific variant first, then the original
        per_route: Dict[str, List[Dict[str, Any]]] = {}
        for name in routes:
            if name == "smithsonian" and not smithsonian_key:
                media_trace.note("smithsonian", search=False, out="no_key", cands=0)
                continue
            got: List[Dict[str, Any]] = []
            why: Dict[str, int] = {}
            raw = 0
            out = "none"
            ladder_mode = name == "nasa" and bool(plan9)   # R449: the mission / year ladder of the NASA library; every other route is the R427 one
            steps: List[Tuple[str, List[str], Optional[Tuple[int, int]]]] = plan9 if ladder_mode else [(ph, _name_in(ph, ents), None) for ph in order[:MAX_SEARCHES]]
            seen_ids: set = set()
            for phrase, names, yrs in steps:
                try:
                    if name == "nasa":
                        g, w, r = nasa_search(cl, phrase, names, orient, big, yrs) if ladder_mode else nasa_search(cl, phrase, names, orient, big)
                    elif name == "smithsonian":
                        g, w, r = si_search(cl, phrase, names, orient, smithsonian_key)
                    else:
                        g, w, r = loc_search(cl, phrase, names)
                except (FetchError, ValueError, KeyError, TypeError, AttributeError) as e:
                    logging.warning("archive %s failed for %r: %s", name, phrase, type(e).__name__)   # never the URL: it can carry a key
                    out = "blocked" if int(getattr(e, "status", 0) or 0) in (403, 429) else "error"
                    got = []
                    break
                if ladder_mode:
                    raw += r
                    for k, v in w.items():
                        why[k] = why.get(k, 0) + v
                    media_trace.query(phrase)
                    got += [c for c in g if c["id"] not in seen_ids]
                    seen_ids.update(c["id"] for c in g)
                    if len(got) >= NASA_ENOUGH:
                        break
                else:
                    got, why, raw = g, w, r
                    if got:
                        break
            if got:
                out = "hit"
            if out == "none" and raw:
                out = "no_free_item"
            if got:
                per_route[name] = got[:PER_ROUTE.get(name, 5) + (3 if ladder_mode else 0)]
            media_trace.note(name, out=out, raw=raw, cands=len(got), **({"why": ",".join(sorted(why))[:40]} if why else {}), **({"ladder": why9} if ladder_mode else {}))
        merged: List[Dict[str, Any]] = []
        lists = [per_route[r] for r in routes if per_route.get(r)]
        for i in range(max((len(l) for l in lists), default=0)):   # one from each route in turn: a route does not crowd the others out of the reviewer's small pool
            for l in lists:
                if i < len(l) and len(merged) < limit:
                    merged.append(l[i])
        return merged
    except Exception:   # noqa: BLE001 - the picture search goes on without this route
        logging.exception("archive route crashed for %r", query)
        return []
