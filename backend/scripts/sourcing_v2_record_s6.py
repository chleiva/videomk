#!/usr/bin/env python3
"""R427 S6: record the HTTP answers of the free public archive APIs (NASA Image and Video Library, Library of Congress, Smithsonian Open Access) for the picture scenes the R424 fixtures lose, so the archive
tests and the recovery replay run offline. A handful of polite, sequential GETs (1.5 s apart, descriptive User-Agent, no image download); run it by hand, never from a test.

    python backend/scripts/sourcing_v2_record_s6.py        # adds to tests/fixtures/sourcing_v2_r427/http_s6.json.gz (url -> parsed JSON, or {"__error__": status} for a refusal)

It runs the real code (`archive_media.candidates`) with a recording fetch, so the recorded URLs are exactly the ones the code asks for. The Smithsonian API needs an api.data.gov key: the public rate-limited
`DEMO_KEY` is used here (never in production, where the key is the owner's); at about 10 requests an hour it can stop the run: the script stops at the first 429 (no retry, no loop), saves what it has, and is
run again later (the answers already recorded are not asked again). The Library of Congress puts a Cloudflare bot challenge (HTTP 403) in front of its API: that refusal is recorded once and is NEVER worked around;
the client then leaves the host alone.
"""
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
sys.path.insert(0, ROOT)
os.environ["HTTP_USER_AGENT"] = "videomk/1.0 (hello@videomk.com)"

from engine import archive_media, netsafe   # noqa: E402

sys.path.insert(0, HERE)
import sourcing_v2_record_r427 as r427   # noqa: E402  (the lost picture scenes of the two fixtures)

GAP_S = 1.5
OUT = os.path.join(ROOT, "tests", "fixtures", "sourcing_v2_r427", "http_s6.json.gz")
KEY = "DEMO_KEY"


class Stop(BaseException):
    """A 429: stop the whole run (BaseException so that no `except Exception` of the code under record swallows it)."""


def main() -> None:
    rec = json.load(gzip.open(OUT, "rt")) if os.path.exists(OUT) else {}
    calls = {"n": 0}

    def fetch(url, headers=None):
        if url in rec:
            v = rec[url]
            if isinstance(v, dict) and "__error__" in v:
                raise netsafe.FetchError("recorded refusal", status=int(v["__error__"]))
            return v
        time.sleep(GAP_S)
        calls["n"] += 1
        try:
            data = netsafe.fetch_json(url, timeout=25)
        except netsafe.FetchError as e:
            st = int(getattr(e, "status", 0) or 0)
            if st == 429:
                raise Stop(url)
            if st == 403:
                rec[url] = {"__error__": 403}
            raise
        rec[url] = data
        return data

    client = archive_media.Client(fetch, gap=0.0)
    try:
        for name, bid, q, a, n, aspect in r427.lost_beats():
            got = archive_media.candidates(q, a, n, aspect=aspect, smithsonian_key=KEY, client=client)
            print(name, bid, q, "->", archive_media.route(q, a), [(c["provider"], c["id"]) for c in got], flush=True)
    except Stop as s:
        print("429 from the server: stopped (no retry). Run again later.", str(s).split("?")[0], flush=True)
    finally:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with gzip.GzipFile(OUT, "wb", mtime=0) as gz:
            gz.write(json.dumps(rec, sort_keys=True, separators=(",", ":")).encode())
        print("real requests this run:", calls["n"], "recorded urls:", len(rec), "bytes:", os.path.getsize(OUT), "paused hosts:", list(client.paused))


if __name__ == "__main__":
    main()
