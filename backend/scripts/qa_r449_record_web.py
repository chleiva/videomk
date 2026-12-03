"""R449: record the answers the free public APIs give to the picture searches of the R448 Apollo 11 QA video (a6ed796b), one request at a time, 1.5 s apart, no retry, a host that refuses is left alone.

It runs the REAL sourcing waterfall (engine/stock.scout_waterfall) for the picture beats of the saved plan with a reviewer that accepts nothing, so every stage asks its questions (Wikipedia, Commons, NASA Image and
Video Library, Library of Congress); Openverse and Unsplash are stubbed empty (anonymous Openverse has a small daily allowance). The answers are merged into tests/fixtures/qa_r448/web.json.gz; a request already
there is not asked again. Spend: USD 0 (free public APIs, no key, no model). Run it again after the query generation changes to record the new questions only.

    python backend/scripts/qa_r449_record_web.py [--dry]      (repository root, the repo's venv)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, HERE)

import qa_web_r449 as web  # noqa: E402
from common import ai_knobs  # noqa: E402
from engine import media_trace, stock  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "qa_r448", "apollo_r448.json")


def searches(plan):
    """(label, query, alt, narration) of every picture search of the saved plan: image beats, and the gallery slots that matter (the slot's alt is its query, the narration the beat's)."""
    out = []
    for b in plan["beats"]:
        sc = b["scene"]
        if sc["type"] == "image":
            out.append((b["id"], sc["props"]["image_query"], sc["props"].get("alt", ""), b["narration"]))
        elif sc["type"] == "gallery":
            for i, q in enumerate(sc["props"]["image_queries"]):
                if i in (0, 2):   # the Saturn V slot and the Buzz Aldrin slot: the portraits of the other two are the same route
                    out.append((f"{b['id']}g{i}", q, q, b["narration"]))
    return out


def main(argv):
    data = json.load(open(FIX))
    plan = data["plan"]
    topic = (str(plan.get("title") or "") + ". " + str(plan.get("description") or ""))[:400]
    ai_knobs.set(plan["ai"])
    store = web.load()
    for k in [k for k, v in store.items() if v.get("status") == 429 or int(v.get("status") or 0) >= 500]:   # a rate limit is not an answer: asked again on a later run (a refusal, 403, is kept: it is what the host said)
        del store[k]
    gap = float(next((a.split('=')[1] for a in argv if a.startswith('--gap=')), 1.5))
    rec = web.Recorder(store, gap=gap)
    stock.openverse_search = lambda *a, **k: []
    stock.unsplash_search = lambda *a, **k: []
    stock.track_download = lambda *a, **k: True
    for label, q, alt, narr in searches(plan):
        media_trace.begin()
        stock.scout_waterfall(q, narr, alt, fetch_json_fn=rec, fetch_bytes_fn=lambda u, **k: b"", review=lambda *a, **k: (None, "no", 0.0, []), aspect="16:9", topic=topic)
        tr = media_trace.end(False)
        print(label, q, "->", {k: v for k, v in (tr or {}).get("src", {}).items() if k in ("wiki", "nasa", "loc")}, "asked so far", rec.asked)
    if "--dry" not in argv:
        web.save(store)
    print("asked live:", rec.asked, "stopped hosts:", sorted(rec.stopped), "store size:", len(store))


if __name__ == "__main__":
    main(sys.argv[1:])
