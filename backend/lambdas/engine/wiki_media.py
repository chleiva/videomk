"""R427 S5 (docs/SOURCING_V2_R427.md): pictures of a NAMED thing from Wikipedia and Wikimedia Commons, with their licence read from the file's own machine-readable metadata.

The route, for one picture beat (`candidates`): the entities of the scene (engine/query_rewrite.py: capitalised names in the query and the alt) -> for each, the Wikipedia ARTICLE it names
(`resolve`) -> the article's lead image and the Commons files found for the article's title (`files`) -> only files whose licence is in the allowed set (`classify`). The candidates go to the
same reviewer as every other source (stock.scout_waterfall); this module never decides that a picture is right, only that it may be used and that it is about the named thing.

Entity matching must not accept look-alikes (`resolve`):
  * a disambiguation page ("USS Missouri", "Mercury") is never an article;
  * a title typed directly is taken (Wikipedia's own redirect is an editorial "same thing": "Hitler" is "Adolf Hitler") unless it is a single word whose article shares nothing with the scene's words
    ("Stalingrad" is "Volgograd", a modern city: not the picture of the ruins of 1942);
  * a search hit is taken only when its title says the entity (all its words, at least half of the title's words, the year of the scene when there is one) and, among several, only the one whose short
    description shares the most words with the scene, strictly more than the others;
  * a person who is alive (category "Living people", or a description that says "born" without a death) gets pictures only when the NARRATION names them, and the trace says so; a private
    individual has no article, so there is nothing to look up.
Licence: CC0, public domain (any `pd*` licence but logos and "ineligible"), CC BY (any version, any port); CC BY-SA only with the knob `sourcing_allow_by_sa`; never NC, ND, GFDL, "fair use" or
unknown; never a file with a `Restrictions` value (trademark, personality, insignia, ...) or `NonFree`; a CC BY file needs a named author (the credit is owed to someone). JPEG and PNG only.
Etiquette (mediawiki.org/wiki/API:Etiquette): the descriptive User-Agent of netsafe, ONE request at a time with a gap between them, backoff on 429 and 5xx, `maxlag` not needed (reads only), an
in-memory cache (answers stay valid for an hour; a "nothing" for ten minutes) so one entity named by three scenes costs one set of calls.
"""
import html
import logging
import re
import threading
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import assets, media_trace, netsafe, query_rewrite as qr
from .netsafe import FetchError

WIKI_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
MIN_GAP_S = 0.25                    # between two requests of this process (concurrency 1, "a total concurrency of at most 2" asked)
TTL_S, TTL_NEG_S = 3600.0, 600.0
CACHE_MAX = 400
MAX_ENTITIES = 2                    # entities looked up per picture
MAX_LOOKUPS = 3                     # phrases tried per picture (an entity has up to two: "Indian army", "Indian")
MAX_BROAD_LOOKUPS = 2               # R430: extra phrases tried (the sub-names of the best entity) when the full names found nothing
MAX_RELATED_LOOKUPS = 3             # R440: extra phrases tried (the scene's name with its own other words, the video's main named thing) when nothing else gave a picture
MAX_FILES = 8                       # Commons files read per article
MAX_CANDIDATES = 6
LIVING_CATEGORY = "Category:Living people"
EXT_FILTER = "LicenseShortName|License|LicenseUrl|Artist|Credit|AttributionRequired|Restrictions|NonFree|ObjectName|ImageDescription"
_ALLOWED_MIME = ("image/jpeg", "image/png")
_BORN = re.compile(r"\bborn\b|[–—-]\s*present\b", re.I)


class Client:
    """One polite HTTP client: serial, spaced, retried, cached. `fetch(url) -> parsed JSON` (default: netsafe.fetch_json with its User-Agent)."""

    def __init__(self, fetch: Optional[Callable[[str], Any]] = None, *, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep, gap: float = MIN_GAP_S):
        self.fetch = fetch or (lambda u: netsafe.fetch_json(u, timeout=15))
        self.clock, self.sleep, self.gap = clock, sleep, gap
        self.cache: Dict[str, Tuple[float, Any]] = {}
        self.lock = threading.Lock()
        self.last = -1e9
        self.calls = 0

    def get(self, api: str, params: Dict[str, Any]) -> Any:
        url = api + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": 2})
        with self.lock:
            hit = self.cache.get(url)
            if hit and hit[0] > self.clock():
                return hit[1]
            wait = self.gap - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
            try:
                data = netsafe.with_retry(self.fetch, url, sleep=self.sleep, max_tries=3, base_delay=1.0, max_wait=8.0, max_total_s=20.0)
            finally:
                self.last = self.clock()
                self.calls += 1
            if not isinstance(data, dict) or "error" in data:
                raise FetchError("wikimedia api error")
            if len(self.cache) >= CACHE_MAX:
                self.cache.pop(next(iter(self.cache)))
            self.cache[url] = (self.clock() + (TTL_S if _has_pages(data) else TTL_NEG_S), data)
            return data


def _has_pages(data: Dict[str, Any]) -> bool:
    return bool((data.get("query") or {}).get("pages"))


_default = Client()


def client_for(fetch: Optional[Callable[..., Any]]) -> Client:
    """The shared client (one cache per container) unless a caller brings its own fetch (the recorded fixtures of the tests)."""
    return _default if fetch is None or fetch is netsafe.fetch_json else Client(fetch, gap=0.0)


# ----------------------------------------------------------------------------- licence
def _plain(value: Any, limit: int = 200) -> str:
    """HTML of a metadata field as plain text."""
    t = re.sub(r"<[^>]*>", " ", str(value or ""))
    return re.sub(r"\s+", " ", html.unescape(t)).strip()[:limit]


def _field(meta: Dict[str, Any], name: str) -> str:
    v = (meta or {}).get(name)
    return str(v.get("value") if isinstance(v, dict) else (v or "")).strip()


def classify(meta: Dict[str, Any], *, allow_by_sa: bool = False) -> Tuple[Optional[Dict[str, str]], str]:
    """-> ({license, rank, url}, "") for a file that may be used, or (None, reason). Reads the `extmetadata` of imageinfo."""
    if _field(meta, "NonFree").lower() in ("true", "1", "yes"):
        return None, "non_free"
    if _plain(_field(meta, "Restrictions")):
        return None, "restricted"
    key = _field(meta, "License").lower().replace("_", "-").strip()
    short = _plain(_field(meta, "LicenseShortName"), 80)
    low = (key + " " + short.lower()).strip()
    if not low:
        return None, "no_licence"
    url = _plain(_field(meta, "LicenseUrl"), 200)
    if re.search(r"(?<![a-z])(nc|nd)(?![a-z])|non-?commercial|no-?derivs|gfdl|fair use|copyrighted|all rights", low):
        return None, "licence_not_allowed"
    if re.match(r"^(cc0|cc-zero)\b", key) or short.upper().startswith("CC0") or short.lower() in ("cc zero", "cc-zero"):
        return {"license": short or "CC0", "rank": "A", "url": url}, ""
    if re.match(r"^pd(?![a-z])", key) or "public domain" in short.lower() or short.upper() in ("PDM", "PD"):
        if re.search(r"ineligible|logo|textlogo|trademark", low):
            return None, "licence_not_allowed"
        return {"license": short or "Public domain", "rank": "A", "url": url}, ""
    if re.match(r"^cc-by-sa-\d", key):
        return ({"license": short or key.upper(), "rank": "S", "url": url}, "") if allow_by_sa else (None, "by_sa_off")
    if re.match(r"^cc-by-\d(\.\d)?(-[a-z]{2,3})?$", key):
        return {"license": short or key.upper(), "rank": "B", "url": url}, ""
    return None, "licence_not_allowed"


def attribution(title: str, author: str, lic: Dict[str, str], landing: str) -> str:
    """The credit line of the description: title, author, licence (with its page), where the file came from."""
    who = f" by {author}" if author else ""
    lic_txt = f"{lic['license']} ({lic['url']})" if lic.get("url") else lic["license"]
    return f'"{title}"{who}, {lic_txt}, via Wikimedia Commons {landing}'.strip()[:400]


# ----------------------------------------------------------------------------- entity -> article
def _context_words(entity_tokens: Sequence[str], *texts: str) -> List[str]:
    skip = {w for t in entity_tokens for w in qr.norm(t).split()}
    out: List[str] = []
    for t in texts:
        for w in qr.content_words(t):
            w = _stem(w)
            if w not in skip and w not in out:
                out.append(w)
    return out


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _overlap(article: Dict[str, Any], ctx: Sequence[str], entity_tokens: Sequence[str]) -> int:
    skip = {w for t in entity_tokens for w in qr.norm(t).split()}
    words = {_stem(w) for w in qr.content_words(str(article.get("description") or "") + " " + str(article.get("title") or "")) if w not in skip}
    return len(words & set(ctx))


def _page(p: Dict[str, Any]) -> Dict[str, Any]:
    props = p.get("pageprops") or {}
    cats = [str(c.get("title")) for c in (p.get("categories") or [])]
    desc = str(p.get("description") or "")
    return {"title": str(p.get("title") or ""), "description": desc, "lead": str(p.get("pageimage") or ""), "disambig": "disambiguation" in props,
            "living": LIVING_CATEGORY in cats or bool(_BORN.search(desc)), "missing": bool(p.get("missing")) or bool(p.get("invalid")), "qid": str(props.get("wikibase_item") or "")}


_PAGE_PROPS = {"prop": "pageimages|pageprops|description|categories", "piprop": "name", "ppprop": "disambiguation|wikibase_item", "clcategories": LIVING_CATEGORY}


def _direct(cl: Client, phrase: str) -> Optional[Dict[str, Any]]:
    data = cl.get(WIKI_API, {"action": "query", "titles": phrase, "redirects": 1, **_PAGE_PROPS})
    pages = (data.get("query") or {}).get("pages") or []
    return _page(pages[0]) if pages else None


def _search(cl: Client, phrase: str) -> List[Dict[str, Any]]:
    data = cl.get(WIKI_API, {"action": "query", "generator": "search", "gsrsearch": phrase, "gsrnamespace": 0, "gsrlimit": 6, **_PAGE_PROPS})
    pages = sorted((data.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))
    return [_page(p) for p in pages]


def _base(title: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", title).strip()


def title_matches(title: str, phrase: str, years: Sequence[str]) -> bool:
    """A search hit's title SAYS the entity: its base equals the phrase, or it holds every word of the phrase and the scene's year, and the phrase is at least half of the title's words."""
    b, p = qr.norm(_base(title)), qr.norm(phrase)
    if not p:
        return False
    if b == p:
        return True
    tw, pw = [w for w in qr.norm(title).split() if w not in qr.STOP and not w.isdigit()], [w for w in p.split() if w not in qr.STOP and not w.isdigit()]
    if not pw or not all(w in tw for w in pw):
        return False
    if not all(y.rstrip("s") in qr.norm(title) for y in years):
        return False
    return len(pw) / max(1, len(tw)) >= 0.5 and bool(years or len(pw) >= 2)


def resolve(cl: Client, phrase: str, entity_tokens: Sequence[str], ctx: Sequence[str], years: Sequence[str]) -> Tuple[Optional[Dict[str, Any]], str]:
    """-> (article, "") or (None, reason): reason is one of missing, disambig, lookalike, ambiguous."""
    direct = _direct(cl, phrase)
    reason = "missing"
    if direct and not direct["missing"]:
        if direct["disambig"]:
            reason = "disambig"
        elif len(entity_tokens) == 1 and qr.norm(direct["title"]) != qr.norm(phrase) and qr.norm(entity_tokens[0]) not in qr.norm(direct["title"]).split() and _overlap(direct, ctx, entity_tokens) == 0:
            reason = "lookalike"       # a single word that Wikipedia redirects to something else the scene says nothing about (Stalingrad -> Volgograd)
        else:
            return direct, ""
    hits = [h for h in _search(cl, phrase) if not h["missing"] and not h["disambig"] and title_matches(h["title"], phrase, years)]
    if not hits:
        return None, reason
    exact = [h for h in hits if qr.norm(_base(h["title"])) == qr.norm(phrase)]
    pool = exact or hits              # an article whose title IS the phrase beats one that merely contains it
    if len(pool) == 1 and (exact or _overlap(pool[0], ctx, entity_tokens) >= 1 or len(entity_tokens) >= 2):
        return pool[0], ""
    scored = sorted(((_overlap(h, ctx, entity_tokens), -i, h) for i, h in enumerate(pool)), key=lambda t: (t[0], t[1]), reverse=True)
    if scored[0][0] >= 1 and (len(scored) == 1 or scored[0][0] > scored[1][0]):   # several candidates: the scene's own words choose, and only a clear winner
        return scored[0][2], ""
    return None, "ambiguous"


def names_person(article: Dict[str, Any], narration: str) -> bool:
    """The narration names the person: the full name or the surname as whole words."""
    n = " " + qr.norm(narration) + " "
    base = qr.norm(_base(article["title"]))
    sur = base.split()[-1] if base.split() else ""
    return (" " + base + " ") in n or (len(sur) >= 3 and (" " + sur + " ") in n)


# ----------------------------------------------------------------------------- article -> files
def _info(cl: Client, titles: Sequence[str], width: int = 500) -> List[Dict[str, Any]]:
    if not titles:
        return []
    data = cl.get(COMMONS_API, {"action": "query", "titles": "|".join(titles), "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width, "iiextmetadatafilter": EXT_FILTER})
    pages = {p.get("title"): p for p in (data.get("query") or {}).get("pages") or [] if p.get("imageinfo")}
    return [pages[t] for t in titles if t in pages]


def _file_search(cl: Client, term: str, limit: int = MAX_FILES, width: int = 500) -> List[Dict[str, Any]]:
    data = cl.get(COMMONS_API, {"action": "query", "generator": "search", "gsrsearch": f"{term} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": limit, "prop": "imageinfo",
                                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width, "iiextmetadatafilter": EXT_FILTER})
    return sorted([p for p in (data.get("query") or {}).get("pages") or [] if p.get("imageinfo")], key=lambda p: p.get("index", 99))


def _file_text(p: Dict[str, Any]) -> str:
    m = (p.get("imageinfo") or [{}])[0].get("extmetadata") or {}
    return qr.norm(re.sub(r"\.\w{2,5}$", "", str(p.get("title") or "").replace("File:", "")) + " " + _plain(_field(m, "ObjectName")) + " " + _plain(_field(m, "ImageDescription"), 400))


def _candidate(p: Dict[str, Any], entity: str, orient: str, big: bool, allow_by_sa: bool) -> Tuple[Optional[Dict[str, Any]], str]:
    from . import stock   # the thumbnail and full-size renderings and the size bar are stock's (one place)
    ii = (p.get("imageinfo") or [{}])[0]
    meta = ii.get("extmetadata") or {}
    if str(ii.get("mime") or "").lower() not in _ALLOWED_MIME:
        return None, "not_bitmap"
    w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
    if not stock.relaxed_fits(w, h, orient):
        return None, "size_or_shape"
    lic, why = classify(meta, allow_by_sa=allow_by_sa)
    if lic is None:
        return None, why
    author = _plain(_field(meta, "Artist"), 80)
    if lic["rank"] in ("B", "S") and not author:
        return None, "no_author"
    url, landing = str(ii.get("url") or ""), str(ii.get("descriptionurl") or "")
    if not url.startswith("https://upload.wikimedia.org/") or not landing.startswith("https://commons.wikimedia.org/"):
        return None, "bad_url"
    name = str(p.get("title") or "").replace("File:", "")
    title = _plain(_field(meta, "ObjectName"), 100) or re.sub(r"\.\w+$", "", name)
    thumb = stock.wikimedia_step(url, stock.WIKIMEDIA_THUMB_PX, w) or str(ii.get("thumburl") or url)
    full_alt = url.split("?")[0]
    c: Dict[str, Any] = {
        "provider": "wikimedia", "id": name[:120], "thumb_url": thumb, "full_url": stock.wikimedia_step(url, stock.WIKIMEDIA_FULL_PX_4K if big else stock.WIKIMEDIA_FULL_PX, w) or full_alt,
        "full_alt": full_alt, "width": w, "height": h, "creator": author or "Unknown", "creator_url": "", "landing_url": landing, "license": lic["license"], "license_url": lic["url"],
        "alt": title[:160], "download_location": "", "attribution": attribution(title, author, lic, landing), "rank": lic["rank"], "entity": entity,
        **({"desc": _plain(_field(meta, "ImageDescription"), 320)} if _plain(_field(meta, "ImageDescription"), 320) else {}),   # R449: the file's own caption, read by the mission guard only
    }
    return c, ""


def files(cl: Client, article: Dict[str, Any], phrase: str, years: Sequence[str], quals: Sequence[str], *, orient: str, big: bool, allow_by_sa: bool, scene: str = "") -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """The article's lead image, then the Commons files found for its title, those that say the entity first and those that match the scene's other words next. -> (candidates, why-not counts)."""
    base = _base(article["title"])
    ent_words = [w for w in qr.norm(base).split() if w not in qr.STOP]
    found: List[Dict[str, Any]] = []
    lead = article.get("lead")
    if lead:
        found += _info(cl, ["File:" + lead.replace("_", " ")])
    term = " ".join([base] + [y for y in years if y not in base])
    found += _file_search(cl, term)
    scene_titles = set()
    if scene and qr.norm(scene) != qr.norm(term):   # R449: the scene's own words with the entity ("Kennedy Congress president 1961"): the file "Kennedy Giving Historic Speech to Congress" is not found by the entity's full name and the year
        try:
            more = _file_search(cl, scene + "".join(" " + y for y in years[:1] if y not in scene), limit=6)
        except FetchError:   # an addition: its failure never costs the entity's own files
            more = []
        scene_titles = {str(p.get("title")) for p in more}
        found += more
    seen, ranked = set(), []
    for i, p in enumerate(found):
        t = str(p.get("title"))
        if t in seen:
            continue
        seen.add(t)
        text = _file_text(p)
        is_lead = bool(lead) and t.replace("File:", "").replace(" ", "_") == lead.replace(" ", "_")
        need = ent_words[-1:] if t in scene_titles else ent_words   # (a file found by the scene's words says at least the entity's last word: its surname)
        if not is_lead and not all(w in text.split() for w in need):
            continue    # a hit of the text search that does not say the entity is a different subject
        words = {_stem(w) for w in text.split()}
        q = sum(1 for w in quals if w in words)
        ranked.append((0 if is_lead else 1, -q, i, p))
    ranked.sort(key=lambda t: t[:3])
    out: List[Dict[str, Any]] = []
    why: Dict[str, int] = {}
    for _, _, _, p in ranked:
        c, reason = _candidate(p, base, orient, big, allow_by_sa)
        if c is None:
            why[reason] = why.get(reason, 0) + 1
            continue
        out.append(c)
    return out, why


def category_files(cl: Client, article: Dict[str, Any], quals: Sequence[str], *, orient: str, big: bool, allow_by_sa: bool) -> List[Dict[str, Any]]:
    """R440 (D5): the files of the article's Commons category ("Category:Apollo 11"), those that say the scene's other words first. One request; [] when there is no such category."""
    data = cl.get(COMMONS_API, {"action": "query", "generator": "categorymembers", "gcmtitle": "Category:" + _base(article["title"]), "gcmtype": "file", "gcmlimit": MAX_FILES * 3, "prop": "imageinfo",
                                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 500, "iiextmetadatafilter": EXT_FILTER})
    pages = [p for p in (data.get("query") or {}).get("pages") or [] if p.get("imageinfo")]
    ranked = []
    for i, p in enumerate(pages):
        words = {_stem(w) for w in _file_text(p).split()}
        ranked.append((-sum(1 for w in quals if w in words), i, p))
    ranked.sort(key=lambda t: t[:2])
    out: List[Dict[str, Any]] = []
    for q, _, p in ranked:
        if q == 0 and quals:
            break    # a file of the category that says none of the scene's other words is not the lunar module of this beat
        c, _why = _candidate(p, _base(article["title"]), orient, big, allow_by_sa)
        if c is not None:
            out.append(c)
    return out


# ----------------------------------------------------------------------------- R449: the mission's own pictures, and the second chance
MAX_MISSION_FILES = 4


def _says_mission(p: Dict[str, Any], anc: Dict[str, Any]) -> bool:
    """The Commons file's title or caption names the mission ("Apollo 11", or its frame id "AS11-40-5903")."""
    words = _file_text(p).split()
    have = set(words)
    need = [w for w in qr.norm(anc["name"]).split() if w]
    return all(w in have for w in need) or (anc["prog"] == "apollo" and ("as%d" % anc["num"]) in have)


def mission_files(cl: Client, anc: Dict[str, Any], rungs: Sequence[str], *, orient: str, big: bool, allow_by_sa: bool, limit: int = MAX_MISSION_FILES) -> List[Dict[str, Any]]:
    """R449: the Commons files that say the video's mission ("Apollo 11 Saturn V liftoff": the NASA photographs of that launch) for the beat's questions (engine/qa_defects_r449.ladder), one text search per question, the files
    that say the question's other words first. Licence and size are the route's own. [] when the search finds nothing."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for rung in rungs:
        if len(out) >= limit:
            break
        extra = [w for w in qr.norm(rung).split() if w not in qr.norm(anc["name"]).split()]
        ranked = []
        for i, p in enumerate(_file_search(cl, rung)):
            t = str(p.get("title"))
            if t in seen or not _says_mission(p, anc):
                continue
            seen.add(t)
            words = {_stem(w) for w in _file_text(p).split()}
            ranked.append((-sum(1 for w in extra if _stem(w) in words), i, p))
        ranked.sort(key=lambda t: t[:2])
        for _, _, p in ranked:
            c, _why = _candidate(p, rung, orient, big, allow_by_sa)
            if c is not None:
                c["mission"] = True   # read by the waterfall (the mission's own pictures lead the group); never stored, never shown
                out.append(c)
                if len(out) >= limit:
                    break
    return out


def resolve_inside(cl: Client, phrase: str) -> Optional[Dict[str, Any]]:
    """R449: ONE Wikipedia search of a long name ("Lunar Module Eagle Tranquility Base"); the article whose title is made only of the phrase's own words, at least two ("Lunar Module Eagle"). None when there is none."""
    pw = [w for w in qr.norm(phrase).split() if w not in qr.STOP]
    for h in _search(cl, phrase):
        tw = [w for w in qr.norm(_base(h["title"])).split() if w not in qr.STOP]
        if not h["missing"] and not h["disambig"] and len(tw) >= 2 and all(w in pw for w in tw):
            return h
    return None


def related_candidates(query: str, alt: str, narration: str, *, aspect: str = "", big: bool = False, allow_by_sa: bool = False, fetch: Optional[Callable[..., Any]] = None, limit: int = MAX_CANDIDATES,
                       topic: str = "") -> List[Dict[str, Any]]:
    """R449: the SECOND CHANCE of a beat whose first group the reviewer turned down (the waterfall asks for it after the archives, before Openverse). The related route of R440 only ran when no article was found at all
    ("Moon's" was an article: Selenography; the lunar module of the scene was never asked). Here, in this order: the article inside a long name (one search: "Lunar Module Eagle"), the article of the video's mission
    ("Apollo 11") with its Commons category (the files that say the scene's words first), and the mission's own Commons files for the questions the first group did not ask. Never raises; [] without a topic that names a mission or
    a long name."""
    from . import qa_defects_r449 as q9, stock

    out: List[Dict[str, Any]] = []
    if not topic:   # (the beat step always passes the video's topic; a caller that does not gets the route of R427)
        return out
    try:
        cl = client_for(fetch)
        orient = stock.frame_orientation(aspect)
        ents = qr.entities(query, alt, narration, generic_last=True)
        names = [t for x in ents for ph in x.phrases for t in ph.split()]
        yrs = qr.years(query) or qr.years(alt)
        quals = _context_words(names, query, alt)[:4]
        seen_titles = set()
        for e in ents[:1]:
            if len(e.tokens) < 3:
                continue
            art = resolve_inside(cl, e.text)
            if art and not art["living"]:
                seen_titles.add(art["title"])
                got, _why = files(cl, art, art["title"], yrs, quals, orient=orient, big=big, allow_by_sa=allow_by_sa)
                media_trace.note("wiki", ent=art["title"], out="hit" if got else "no_free_file", cands=len(got), inside=1)
                out += got
        anc = q9.anchor(topic)
        if anc and q9.applies(anc, f"{query} {alt} {narration}"):
            try:
                art, _reason = resolve(cl, anc["name"], tuple(anc["name"].split()), _context_words(anc["name"].split(), query, alt, narration), yrs)
            except FetchError:
                art = None
            if art and art["title"] not in seen_titles:
                got, _why = files(cl, art, anc["name"], yrs, quals, orient=orient, big=big, allow_by_sa=allow_by_sa)
                cat = category_files(cl, art, quals, orient=orient, big=big, allow_by_sa=allow_by_sa)
                got = cat + [c for c in got if c["id"] not in {x["id"] for x in cat}]
                media_trace.note("wiki", ent=art["title"], out="hit" if got else "no_free_file", cands=len(got), related=1)
                out += got
            out += mission_files(cl, anc, q9.ladder(query, alt, narration, anc)[2:], orient=orient, big=big, allow_by_sa=allow_by_sa)
        seen, uniq = set(), []
        for c in out:
            if c["id"] not in seen:
                seen.add(c["id"])
                uniq.append(c)
        return uniq[:limit]
    except Exception:   # noqa: BLE001 - the picture search goes on without this route
        logging.exception("related route crashed for %r", query)
        return out[:limit]


# ----------------------------------------------------------------------------- the route
def candidates(query: str, alt: str, narration: str, *, aspect: str = "", big: bool = False, allow_by_sa: bool = False, fetch: Optional[Callable[..., Any]] = None,
               limit: int = MAX_CANDIDATES, topic: str = "") -> List[Dict[str, Any]]:
    """The Wikipedia and Commons candidates of a picture beat (see the module's text). Never raises; a failure of the API is a note in the trace and an empty list."""
    from . import stock

    out: List[Dict[str, Any]] = []
    try:
        cl = client_for(fetch)
        orient = stock.frame_orientation(aspect)
        all_ents = qr.entities(query, alt, narration, generic_last=True)   # R440: a generic name ("Moon") after the named things
        ents = all_ents[:MAX_ENTITIES]
        names = [t for x in all_ents for ph in x.phrases for t in ph.split()]   # every name of the scene: its words are not qualifiers
        yrs = qr.years(query) or qr.years(alt)
        lookups = 0
        done = set()
        from . import qa_defects_r449 as q9
        anc = q9.anchor(topic)
        n_mission = 0
        if anc and q9.applies(anc, f"{query} {alt} {narration}"):   # R449: a beat of the video's mission: the mission's own Commons files first ("Apollo 11 Saturn V liftoff"), then the route of every beat
            try:
                rungs = q9.ladder(query, alt, narration, anc)[:2]
                out += mission_files(cl, anc, rungs, orient=orient, big=big, allow_by_sa=allow_by_sa)[:MAX_MISSION_FILES]
                n_mission = len(out)
                media_trace.note("mission", out="hit" if out else "none", cands=len(out), q=(rungs[0] if rungs else "")[:40])
            except FetchError as err:
                logging.warning("commons mission search failed for %r: %s", anc["name"], err)

        def note(**kw: Any) -> None:   # one line per entity in the trace; after a hit the later entities only count (the summary keeps the hit)
            if len(out) > n_mission:   # (R449: the mission's own files, found first, are not an entity's hit)
                kw.pop("out", None)
                kw.pop("ent", None)
            media_trace.note("wiki", **kw)

        for e in ents:
            if len(out) >= limit or lookups >= MAX_LOOKUPS:
                break
            ctx = _context_words(e.tokens, query, alt, narration)
            quals = _context_words(names, query, alt)[:4]   # the scene's words that are not part of a name ("space", "satellite", "attack"): they rank the files, they never filter them
            article, reason = None, "missing"
            spec = qr.specific_phrase(e, query, alt)   # R440: "Apollo lunar module" for the ambiguous "Apollo" (the god): asked after the bare word's article turned out to say nothing of the scene
            parts = q9.split_run(e.tokens) if topic else []   # R449: a run of more than three capitalised words is two names ("Lunar Module Eagle", "Tranquility Base"): after the whole run, before the next entity (a stray "Moon's" took its place)
            for phrase in e.phrases + ([spec] if spec and spec not in e.phrases else []) + [x for x in parts[:2] if x not in e.phrases]:
                if lookups >= MAX_LOOKUPS:
                    break
                lookups += 1
                try:
                    article, reason = resolve(cl, phrase, e.tokens, ctx, yrs)
                except FetchError as err:
                    logging.warning("wikipedia lookup failed for %r: %s", phrase, err)
                    note(ent=e.text, out="error", err=1)
                    article, reason = None, "error"
                    break
                if article and phrase == e.text and spec and phrase != spec and qr.norm(article["title"]) == qr.norm(e.text) and _overlap(article, ctx, e.tokens) == 0:
                    article, reason = None, "lookalike"   # R440: a single word whose article (the Greek god Apollo) shares nothing with the scene: the scene's own phrase is asked next
                    continue
                if article:
                    break
            if not article:
                note(ent=e.text, out=reason, cands=0)
                continue
            if article["title"] in done:
                continue
            done.add(article["title"])
            living = article["living"]
            if living and not names_person(article, narration):
                note(ent=e.text, out="living_blocked", living=1, cands=0)
                continue
            try:
                got, why = files(cl, article, e.text, yrs, quals, orient=orient, big=big, allow_by_sa=allow_by_sa, scene=q9.scene_terms(query, alt) if topic else "")   # (R449: only with the video's topic, which the beat step always passes)
            except FetchError as err:
                logging.warning("commons lookup failed for %r: %s", article["title"], err)
                media_trace.note("commons", out="error", err=1)
                continue
            if living:   # a living person: portraits of that person only (the file names the surname), flagged
                sur = qr.norm(_base(article["title"])).split()[-1:]
                got = [c for c in got if all(s in qr.norm(c["id"]).split() for s in sur)]
            note(ent=article["title"], out="hit" if got else "no_free_file", cands=len(got), **({"living": 1} if living else {}), **({"why": ",".join(sorted(why))[:40]} if why else {}))
            out += got
        if not out and all_ents and lookups < MAX_LOOKUPS + MAX_BROAD_LOOKUPS:   # R430: nothing for the full names: the sub-names of the best run ("Han Great Wall Gansu" -> "Great Wall"), a few more lookups
            e0 = all_ents[0]
            for phrase in qr.broader(e0)[:MAX_BROAD_LOOKUPS]:
                if lookups >= MAX_LOOKUPS + MAX_BROAD_LOOKUPS:
                    break
                lookups += 1
                toks = tuple(phrase.split())
                try:
                    article, reason = resolve(cl, phrase, toks, _context_words(toks, query, alt, narration), yrs)
                except FetchError as err:
                    logging.warning("wikipedia lookup failed for %r: %s", phrase, err)
                    break
                if not article or article["title"] in done or article["living"]:
                    continue
                done.add(article["title"])
                try:
                    got, why = files(cl, article, phrase, yrs, _context_words(names, query, alt)[:4], orient=orient, big=big, allow_by_sa=allow_by_sa)
                except FetchError as err:
                    logging.warning("commons lookup failed for %r: %s", article["title"], err)
                    media_trace.note("commons", out="error", err=1)
                    continue
                note(ent=article["title"], out="hit" if got else "no_free_file", cands=len(got), broad=1)
                out += got
                if out:
                    break
        if not out and not done and lookups < MAX_LOOKUPS + MAX_BROAD_LOOKUPS + MAX_RELATED_LOOKUPS:   # R440 (D5): no article at all for the named things (the god Apollo was turned down, the name is not an article): the scene's name with its own other words ("Apollo lunar module"), then the video's main named thing ("Apollo 11") with its Commons category
            rel_quals = _context_words(names, query, alt)[:4]
            for phrase in qr.related_phrases(query, alt, narration, topic, MAX_RELATED_LOOKUPS):
                if lookups >= MAX_LOOKUPS + MAX_BROAD_LOOKUPS + MAX_RELATED_LOOKUPS:
                    break
                lookups += 1
                toks = tuple(phrase.split())
                try:
                    article, reason = resolve(cl, phrase, toks, _context_words(toks, query, alt, narration), yrs)
                except FetchError as err:
                    logging.warning("wikipedia lookup failed for %r: %s", phrase, err)
                    break
                if not article or article["title"] in done or article["living"]:
                    continue
                done.add(article["title"])
                try:
                    got, why = files(cl, article, phrase, yrs, rel_quals, orient=orient, big=big, allow_by_sa=allow_by_sa)
                    cat = category_files(cl, article, rel_quals, orient=orient, big=big, allow_by_sa=allow_by_sa)   # the files of the category that say the scene's words come first (the lead image of "Apollo 11" is its insignia)
                    got = cat + [c for c in got if c["id"] not in {x["id"] for x in cat}]
                except FetchError as err:
                    logging.warning("commons lookup failed for %r: %s", article["title"], err)
                    media_trace.note("commons", out="error", err=1)
                    continue
                note(ent=article["title"], out="hit" if got else "no_free_file", cands=len(got), related=1)
                out += got
                if out:
                    break
        return out[:limit]
    except Exception:   # noqa: BLE001 - the picture search goes on without this route
        logging.exception("wiki route crashed for %r", query)
        return out[:limit]
