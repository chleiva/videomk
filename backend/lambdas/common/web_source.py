"""R475 (W1.2, docs/WEB_ADDRESS_INPUT.md): a web address as the source of a video. A creator pastes a link; the page's main text becomes an attached reference document.

The page is stored EXACTLY like an attached text document (`uploads/<user>/decks/<id>/status.json` + `text.json`, format "web"), so the price, the quote, the safety gate, the
planner's fenced block, the two-day expiry and account deletion are the ones attached documents already have (common/documents.py). Only the text is kept: never the HTML, never
the page's pictures.

  normalize(url)                  the address in one spelling, or WebError("web_bad_address"); syntax only
  doc_id(url)                     the document id of an address: 16 hex of a hash, so "the same link again" is the same document under the person's own prefix (the cache)
  read_page(url, ...)             robots.txt, then the page through the strict fetcher (engine/netsafe.fetch_page), then the extraction, then the judgement
                                  (blocked, sign-in, too little text, JavaScript only): the text and its facts, or WebError with a plain reason
  prepare(user, url, io, ...)     the cached answer when the same link was read in the last `CACHE_S` seconds, else `read_page` and two small writes
  source_of(status)               the cleaned `source` part of a status.json / text.json ({url, title, site, published, lang}) or None
Pure apart from the callables passed in (`io` for storage, `fetch` for the network): the tests run every case from recorded pages, with no network and no AWS.
Nothing here logs the address, the title or the text: codes and counts only.
"""
import hashlib
import json
import math
import re
import time
import urllib.robotparser
from typing import Any, Callable, Dict, List, Optional

from common import deck_limits, web_extract
from engine import netsafe

FORMAT = "web"
WORDS_PER_PAGE = 450            # the same page of text as a .txt or Word file (deck_converter/doc_extract.WORDS_PER_PAGE): the price of a page is the price of a document
MIN_WORDS = 80                  # fewer words than this is not a page we can make a video from (an error page, a teaser, a shell)
CACHE_S = 15 * 60               # the same link is not fetched twice within this time (the chip, the price and Create read the stored text)
DAILY_FETCHES = 40              # a person's own count of pages read per day (cache hits are free)
ROBOTS_MAX_BYTES = 500_000
ROBOTS_AGENT = "videomk"        # the token site owners can name in robots.txt (it is in our User-Agent)
TOTAL_S = 20.0                  # everything (robots.txt and the page) inside the API's 29 seconds
KNOB = "web_address_on"

# code -> HTTP status of the API answer (a site that fails is the SITE's failure: 422, never a 5xx of ours, so our own alarms stay quiet). Every code has a sentence in common/i18n.py (`web.err.<code>`).
ERRORS = {"web_bad_address": 400, "web_not_public": 400, "web_robots": 422, "web_blocked": 422, "web_sign_in": 422, "web_not_found": 422, "web_site_error": 422, "web_timeout": 422,
          "web_too_large": 422, "web_unsupported": 422, "web_is_file": 422, "web_thin": 422, "web_needs_js": 422, "web_too_many": 429, "web_unavailable": 404}
_FILE_TYPES = ("application/pdf", "application/msword", "application/vnd.openxmlformats-officedocument", "application/vnd.ms-", "application/rtf", "text/markdown")


class WebError(Exception):
    """A link we cannot use. `code` is one of ERRORS; nothing is charged for any of them."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """The runtime switch (`plans_admin.py config set web_address_on false`, no deploy). The stage must also have documents on (DECKS_ENABLED): the caller checks that."""
    if cfg is None:
        try:
            from common import plans
            cfg = plans.config()
        except Exception:   # noqa: BLE001
            cfg = {}
    return cfg.get(KNOB, True) is not False


def capabilities() -> Dict[str, Any]:
    """`capabilities.web_address`: the apps offer "paste a link" only when this is present."""
    return {"max_mb": netsafe.PAGE_MAX_BYTES // 1_000_000, "min_words": MIN_WORDS, "max_chars": deck_limits.DOC_MAX_CHARS, "per_day": DAILY_FETCHES, "types": ["html", "text"]}


def normalize(url: Any) -> str:
    if not isinstance(url, str):
        raise WebError("web_bad_address")
    try:
        return netsafe.clean_page_url(url.strip())
    except netsafe.PageRefused as e:
        raise WebError("web_not_public" if e.code == "not_public" else "web_bad_address", str(e)) from e


def doc_id(url: str) -> str:
    """16 hex characters (deck_limits.ID_RE) from the normalized address. It lives under the person's own prefix, so it names nothing of anyone else."""
    return hashlib.sha256(("web\n" + url).encode("utf-8")).hexdigest()[:16]


def pages_of(words: int) -> int:
    return max(1, int(math.ceil(max(0, int(words)) / float(WORDS_PER_PAGE))))


# ---------------------------------------------------------------------------------------------- robots.txt (RFC 9309)
def robots_allows(url: str, fetch: Callable[..., Dict[str, Any]], *, total_s: float = 4.0) -> bool:
    """May an automated reader fetch this page? No file, or a 4xx answer: yes. The site's robots.txt cannot be reached or answers 5xx: the page is NOT fetched (the RFC's
    rule: assume a full disallow) and the error says the site did not answer. Otherwise the file decides, for the agent `videomk` or `*`. The file is fetched through the same strict fetcher as the page."""
    scheme, host, _port, _path = netsafe.check_page_url(url)
    try:
        r = fetch(f"{scheme}://{host}/robots.txt", max_bytes=ROBOTS_MAX_BYTES, max_unpacked=ROBOTS_MAX_BYTES, types=("text/plain", "text/html", "application/octet-stream", ""),
                  timeout=3.0, total_s=total_s, any_status=True)
    except netsafe.PageRefused as e:
        if e.code in ("unsupported_type", "too_large", "too_many_redirects", "bad_address"):   # there is no readable robots.txt at this site: nothing is disallowed
            return True
        raise   # not public, no answer, too slow: the page is not fetched either, and the creator hears the true reason (the site did not answer), not "the site says no"
    st = int(r.get("status") or 0)
    if 400 <= st < 500:
        return True
    if st != 200:
        raise WebError("web_site_error", f"robots status {st}")
    if r.get("content_type") == "text/html":   # a "not found" page served with 200: not a robots file
        return True
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(web_extract.decode(r["body"], r.get("charset", "")).splitlines()[:5000])
    return bool(rp.can_fetch(ROBOTS_AGENT, url))


# ---------------------------------------------------------------------------------------------- one page
def _http_error(status: int) -> str:
    if status in (401, 402, 403, 407, 451):
        return "web_blocked"
    if status in (404, 410):
        return "web_not_found"
    return "web_site_error"


_FETCH_CODES = {"bad_address": "web_bad_address", "not_public": "web_not_public", "too_many_redirects": "web_site_error", "too_large": "web_too_large", "timeout": "web_timeout",
                "network": "web_site_error"}
_LOGIN_PATH = re.compile(r"/(log-?in|sign-?in|signin|sso|auth|account/login|users/sign_in|wp-login\.php|subscribe|paywall|register)(/|$|\?)", re.I)


def judge(page: Dict[str, Any], final_url: str = "", asked_url: str = "", min_words: int = MIN_WORDS) -> Optional[str]:
    """The reason this extraction is not a page to make a video from, or None. Order matters: the most specific true statement wins."""
    s, words = page.get("signals") or {}, int(page.get("words") or 0)
    if s.get("noai"):
        return "web_robots"
    moved_to_login = bool(final_url and _LOGIN_PATH.search(final_url) and not _LOGIN_PATH.search(asked_url or ""))
    if moved_to_login or (s.get("password_field") and words < 250):
        return "web_sign_in"
    if s.get("bot_wall") and words < 200:
        return "web_blocked"
    if (s.get("paywall_meta") or s.get("paywall_words")) and words < 300:   # a teaser and a "subscribe to keep reading" box: not the article
        return "web_blocked"
    if words < min_words:
        if s.get("noscript_js") or s.get("app_shell") or (int(s.get("scripts") or 0) >= 3 and int(s.get("visible_words") or 0) < 40):
            return "web_needs_js"
        return "web_thin"
    return None


def read_page(url: str, *, fetch: Optional[Callable[..., Dict[str, Any]]] = None, accept_language: str = "", clock: Callable[[], float] = time.monotonic,
              min_words: int = MIN_WORDS) -> Dict[str, Any]:
    """{"url", "final_url", "title", "site", "published", "lang", "text", "words", "chars", "pages", "headings"} of a normalized address, or WebError."""
    fetch = fetch or netsafe.fetch_page
    began = clock()
    try:
        if not robots_allows(url, fetch):
            raise WebError("web_robots")
        left = max(3.0, TOTAL_S - (clock() - began))
        r = fetch(url, accept_language=accept_language, total_s=min(12.0, left))
    except netsafe.PageRefused as e:
        if e.code == "http":
            raise WebError(_http_error(int(e.status or 0)), f"status {int(e.status or 0)}") from e
        if e.code == "unsupported_type":
            raise WebError("web_is_file" if any(t in str(e) for t in _FILE_TYPES) else "web_unsupported", str(e)) from e
        raise WebError(_FETCH_CODES.get(e.code, "web_site_error"), str(e)) from e
    if "noai" in str((r.get("headers") or {}).get("x-robots-tag", "")).lower():
        raise WebError("web_robots")
    raw = web_extract.decode(r["body"], r.get("charset", ""))
    page = web_extract.extract_plain(raw, r["url"]) if r.get("content_type") == "text/plain" else web_extract.extract(raw, r["url"])
    why = judge(page, r["url"], url, min_words)
    if why:
        raise WebError(why, f"words {page.get('words')}")
    return {"url": url, "final_url": r["url"], "title": page["title"] or page["site"], "site": page["site"], "published": page["published"], "lang": page["lang"],
            "text": page["text"], "words": page["words"], "chars": page["chars"], "pages": pages_of(page["words"]), "headings": page["headings"]}


# ---------------------------------------------------------------------------------------------- storage (the document shape)
def source_of(raw: Any) -> Optional[Dict[str, str]]:
    """The `source` object of a stored web document, forced to its types and lengths (stored by us, still treated as data). None when it is not a web document."""
    s = raw.get("source") if isinstance(raw, dict) else None
    if not isinstance(s, dict) or not isinstance(s.get("url"), str):
        return None
    try:
        url = netsafe.clean_page_url(s["url"])
    except netsafe.PageRefused:
        return None
    return {"url": url, "title": web_extract.one_line(s.get("title"), 200), "site": web_extract.one_line(s.get("site"), 80) or web_extract.host_of(url),
            "published": s["published"] if isinstance(s.get("published"), str) and re.match(r"^\d{4}-\d{2}-\d{2}$", s["published"]) else "",
            "lang": s["lang"] if isinstance(s.get("lang"), str) and re.match(r"^[a-z]{2,3}$", s["lang"]) else ""}


def view(doc_id_: str, status: Dict[str, Any], credits: int) -> Dict[str, Any]:
    """The API's answer for a ready web document: the same fields a prepared document has (GET .../decks/{id}), plus `source`."""
    doc = deck_limits.clean_doc(status.get("doc"))
    return {"id": doc_id_, "status": "ready", "format": FORMAT, "slides": 0, "kind": "document", "doc": {**doc, "credits": int(credits)}, "source": source_of(status)}


def prepare(user_id: str, url: str, *, read: Callable[[str], Optional[bytes]], write: Callable[[str, bytes], None], consume: Callable[[], None],
            fetch: Optional[Callable[..., Dict[str, Any]]] = None, now: Optional[float] = None, accept_language: str = "", cache_s: int = CACHE_S) -> Dict[str, Any]:
    """The status of the web document of `url` for this person: the stored one when it is fresh, else a new read. (status dict with "id" and "cached").
    `read(key)` returns the bytes or None; `write(key, bytes)`; `consume()` takes one unit of the daily count or raises WebError("web_too_many"). Raises WebError."""
    url = normalize(url)
    did = doc_id(url)
    now = time.time() if now is None else now
    try:
        st = json.loads(read(deck_limits.status_key(user_id, did)) or b"null")
    except (ValueError, TypeError):
        st = None
    src = source_of(st)
    if isinstance(st, dict) and st.get("status") == "ready" and st.get("format") == FORMAT and src and src["url"] == url and 0 <= now - float(st.get("created") or 0) < cache_s:
        return {**st, "id": did, "cached": True}
    consume()
    page = read_page(url, fetch=fetch, accept_language=accept_language)
    source = {"url": url, "final_url": page["final_url"], "title": page["title"], "site": page["site"], "published": page["published"], "lang": page["lang"], "fetched": int(now)}
    text = {"text": page["text"], "words": page["words"], "chars": page["chars"], "pages": page["pages"], "format": FORMAT, "headings": page["headings"], "source": source}
    status = {"status": "ready", "format": FORMAT, "kind": "document", "created": int(now), "slides": 0, "source": source,
              "doc": {"role_suggested": "reference", "pages": page["pages"], "words": page["words"], "chars": page["chars"], "has_text": True, "can_deck": False}}
    write(f"{deck_limits.deck_dir(user_id, did)}text.json", json.dumps(text, ensure_ascii=False).encode("utf-8"))   # the text first: a status that says "ready" always has its text
    write(deck_limits.status_key(user_id, did), json.dumps(status, ensure_ascii=False).encode("utf-8"))
    return {**status, "id": did, "cached": False}


# ---------------------------------------------------------------------------------------------- the planner's lines
def planner_facts(source: Optional[Dict[str, str]]) -> List[str]:
    """The page's own facts as plain lines that go INSIDE the fenced block (they come from the page: data like the rest). [] when there is no source."""
    if not source:
        return []
    out = [f"Page title: {source['title']}"] if source.get("title") else []
    if source.get("site"):
        out.append(f"Site: {source['site']}")
    if source.get("published"):
        out.append(f"Published: {source['published']}")
    out.append(f"Address: {source['url']}")
    return out
