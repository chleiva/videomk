"""R449: record and replay the answers of the free public APIs (Wikipedia, Wikimedia Commons, NASA Image and Video Library, Library of Congress) so a test can run the REAL search code of the sourcing waterfall on what
the live services said, offline, no network, USD 0.

  Recorder   a `fetch(url, headers=None)` that asks the live service (ONE request at a time, at least `gap` seconds apart, a descriptive User-Agent, never a retry, a host that answers 403/429/5xx is left alone for the
             rest of the run) and keeps every answer, trimmed to the fields the engine reads, in a gzip JSON store (`tests/fixtures/qa_r448/web.json.gz`, merged: a request already in the store is not asked again).
  Replay     the same `fetch` over the store: the recorded answer for the same host, path and query parameters; a request that was never recorded gets the service's own "nothing found" answer and is listed in
             `.misses` (a test that must not ask for anything new asserts that list is empty).
"""
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r448", "web.json.gz")
UA = "videomk/1.0 (sourcing research probe; low volume, one request at a time)"


def key(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    return u.netloc + u.path + "?" + urllib.parse.urlencode(sorted(urllib.parse.parse_qsl(u.query)))


def trim(host: str, body):
    """Keep what the engine reads: NASA items (data[0] fields, image links), Commons descriptions cut short."""
    if "nasa.gov" in host and isinstance(body, dict):
        items = []
        for it in ((body.get("collection") or {}).get("items") or []):
            d = (it.get("data") or [{}])[0]
            items.append({"data": [{k: (str(v)[:900] if k in ("description", "description_508") else v) for k, v in d.items()
                                    if k in ("nasa_id", "title", "description", "description_508", "keywords", "date_created", "center", "media_type", "photographer", "secondary_creator", "location")}],
                          "links": [{k: lk.get(k) for k in ("href", "rel", "render", "width", "height", "size")} for lk in (it.get("links") or []) if lk.get("render") == "image"]})
        return {"collection": {"items": items, "metadata": (body.get("collection") or {}).get("metadata")}}
    if "wikimedia" in host or "wikipedia" in host:
        for p in ((body or {}).get("query") or {}).get("pages") or []:
            for ii in p.get("imageinfo") or []:
                md = ii.get("extmetadata") or {}
                for f in ("ImageDescription", "Credit"):
                    if isinstance(md.get(f), dict) and md[f].get("value"):
                        md[f]["value"] = str(md[f]["value"])[:300]
    return body


def load(path: str = STORE) -> dict:
    if os.path.exists(path):
        return json.loads(gzip.open(path, "rt").read())
    return {}


def save(store: dict, path: str = STORE) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt", compresslevel=9) as f:
        json.dump(store, f, sort_keys=True, separators=(",", ":"))


class Stop(Exception):
    """Not a FetchError on purpose: the engine's own retry helper does not retry it."""


class Recorder:
    """`gap`: seconds between two requests to the same host (Wikipedia and Commons answer 429 to a faster pace from an unregistered client: `wiki_gap` for them)."""

    def __init__(self, store: dict, gap: float = 1.5, wiki_gap: float = 5.0):
        self.store, self.gap, self.wiki_gap, self.last, self.stopped, self.asked, self.log = store, gap, wiki_gap, {}, set(), 0, []

    def __call__(self, url: str, headers=None):
        k, host = key(url), urllib.parse.urlsplit(url).netloc
        if k in self.store:
            rec = self.store[k]
            if rec.get("status", 200) != 200:
                raise Stop(f"recorded status {rec['status']}")
            return rec["body"]
        if host in self.stopped:
            raise Stop(f"{host} stopped")
        gap = self.wiki_gap if ("wikipedia" in host or "wikimedia" in host) else self.gap
        wait = gap - (time.monotonic() - self.last.get(host, -1e9))
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
        self.last[host] = time.monotonic()
        self.asked += 1
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                body = json.loads(r.read())
        except urllib.error.HTTPError as e:
            self.store[k] = {"status": e.code, "body": None}
            self.log.append((host, e.code))
            if e.code in (403, 429) or e.code >= 500:
                self.stopped.add(host)
            raise Stop(f"HTTP {e.code}") from e
        except Exception as e:   # noqa: BLE001
            self.stopped.add(host)
            raise Stop(type(e).__name__) from e
        self.store[k] = {"status": 200, "body": trim(host, body)}
        self.log.append((host, 200))
        return self.store[k]["body"]


class Replay:
    EMPTY = {"images-api.nasa.gov": {"collection": {"items": []}}, "www.loc.gov": {"results": []}}

    def __init__(self, store: dict):
        self.store, self.misses, self.urls = store, [], []

    def __call__(self, url: str, headers=None):
        from engine.netsafe import FetchError   # lazy: the recorder script sets sys.path first

        self.urls.append(url)
        k, host = key(url), urllib.parse.urlsplit(url).netloc
        rec = self.store.get(k)
        if rec is None:
            self.misses.append(k)
            return self.EMPTY.get(host, {"batchcomplete": True})
        if rec.get("status", 200) != 200:
            raise FetchError("recorded refusal", status=int(rec["status"]))
        return rec["body"]
