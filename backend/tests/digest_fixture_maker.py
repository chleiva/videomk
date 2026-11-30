"""Builds the three golden example digests of docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md with the REAL planner functions (windows, pool, final selection, tokens, the document) and canned descriptions in place of the model:
    python -m tests.digest_fixture_maker          (from backend/: rewrites tests/fixtures/digest/*.json)
`tests/test_lv_digest_fixtures_r247.py` rebuilds them and compares: a change of the algorithm shows as a change of the golden files, on purpose. No model, no AWS, USD 0 (the costs in them are the contract's
estimates for these shapes, labelled `E` in the document)."""
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from lv import digest as D   # noqa: E402

NOW = 1_795_000_000
OUT = os.path.join(HERE, "fixtures", "digest")
USER = "11111111-aaaa-4bbb-8ccc-222222222222"

TRIP_SHOTS = ["a winding coastal road with the sea far below", "a small white village on a hillside at midday", "a ferry leaving a harbour with gulls behind it", "a market stall piled with oranges and lemons",
              "a narrow cobbled street with laundry hanging overhead", "a hiker on a ridge looking over a green valley", "a sunset over the water with sailing boats", "a cathedral square with pigeons and café tables",
              "a train crossing a stone viaduct", "a beach with turquoise water and a few swimmers", "a lighthouse on a rocky headland in wind", "a mountain lake with a wooden jetty at dawn",
              "a campfire with two people and a guitar", "a city skyline at night from a bridge", "a field of sunflowers from a moving car", "an old stone bridge over a clear river"]
TALK_SEEN = ["a speaker at a podium points at a chart of rising temperatures", "a close-up of the speaker with a slide behind about sea level", "the audience listening, a few taking notes", "the speaker walks across the stage with a clicker",
             "a slide with three bullet points about energy storage", "a panel of four people seated on a stage", "the speaker shows a map with coloured regions", "a close-up of a hand-drawn graph on a screen"]
TALK_LINES = ["so the second point is that the curve flattens only after the policy changes", "we measured the same thing in three different regions and the result was consistent",
              "the cost of storage has fallen by ninety percent in ten years", "and that is why the next decade matters more than the last five", "I want to be careful here because the data is still coming in",
              "if you take one thing from this talk let it be the difference between emissions and concentration", "the questions I get most often are about timing", "thank you all, that is where I will stop"]


def _full(did, ref, kind, dur, scenes, segs, pauses, seen, said_for, why_for, size, language, gist, cost, has_audio=True):
    cap = D.moments_cap(dur)
    wins = D.plan_windows(dur, scenes, segs, pauses)
    pool = D.select_pool(wins, D.pool_size(cap), dur)
    rnd = random.Random(7)
    for i, w in enumerate(pool, start=1):
        w.update(n=i, seen=seen(i), quality="good", similar=[], exclude=False, interest=rnd.choice([2, 3, 3, 4, 4, 5]))
    final = D.select_final(pool, cap, dur)
    ms = [D.to_moment(k, {**w, "why": why_for(w)}, segs, f"dg/{USER}/{did}/poster/m{k}.jpg") for k, w in enumerate(final, start=1)]
    return D.build(did, USER, D.source_ident(kind, ref, size, dur), {"duration_s": dur, "has_audio": has_audio, "width": 1920, "height": 1080}, gist=gist, language=language, has_speech=bool(segs), moments=ms, light=False, now=NOW, cost=cost, speech_s=D.speech_fraction(segs, 0.0, dur) * dur)


def trip():
    dur = 960.4
    rnd = random.Random(3)
    cuts = sorted(rnd.sample(range(15, 945), 37))
    edges = [0.0] + [float(c) for c in cuts] + [dur]
    scenes = [{"id": i, "t0": edges[i], "t1": edges[i + 1]} for i in range(len(edges) - 1) if edges[i + 1] - edges[i] > 1.0]
    segs = [{"start": 212.4, "end": 215.0, "text": "Look at that view.", "speaker": "S1"}, {"start": 640.2, "end": 646.8, "text": "Almost there, the ferry leaves in ten minutes.", "speaker": "S1"}]
    pauses = [[s["end"], round(s["end"] + 0.4, 2), 1] for s in segs]
    did = D.digest_id(USER, D.source_ident("library", "a1b2c3d4e5f60718", 2_400_000_000, dur))
    cost = {"c_digest_usd": 0.043, "transcribe_usd": 0.0, "bedrock_usd": 0.0344, "compute_usd": 0.0086, "transcribe_seconds": 0.0, "model_calls": 6, "images": 4, "tokens_in": 21000, "tokens_out": 5200}
    return _full(did, "a1b2c3d4e5f60718", "library", dur, scenes, segs, pauses, lambda i: TRIP_SHOTS[(i * 5) % len(TRIP_SHOTS)], None, lambda w: "a view worth showing" if w["interest"] >= 4 else "", 2_400_000_000, "en",
                 "A day trip along a Mediterranean coast: a coastal drive, a hillside village, a market, a ferry crossing and an evening by the water. Almost no one speaks.", cost)


def talk():
    dur = 7199.98
    rnd = random.Random(11)
    segs, t = [], 3.0
    while t < dur - 12:
        d = rnd.uniform(4, 11)
        segs.append({"start": round(t, 2), "end": round(t + d, 2), "text": TALK_LINES[len(segs) % len(TALK_LINES)] + ".", "speaker": "S1"})
        t += d + rnd.choice([0.2, 0.5, 1.1, 2.4])
    pauses = [[s["end"], round(s["end"] + 0.35, 2), 1] for s in segs]
    did = D.digest_id(USER, D.source_ident("upload", "ab" * 16 + ".mp4", 728_547_863, dur, "etag-talk"))
    cost = {"c_digest_usd": 0.79, "transcribe_usd": 0.7222, "bedrock_usd": 0.0242, "compute_usd": 0.0436, "transcribe_seconds": 7222.0, "model_calls": 12, "images": 9, "tokens_in": 52000, "tokens_out": 9800}
    return _full(did, "ab" * 16 + ".mp4", "upload", dur, [{"id": 0, "t0": 0.0, "t1": dur}], segs, pauses, lambda i: TALK_SEEN[(i * 3) % len(TALK_SEEN)], None,
                 lambda w: "the speaker's main claim" if w["interest"] == 5 else ("a supporting example" if w["interest"] == 4 else ""), 728_547_863, "en",
                 "A two-hour talk and panel on how fast emissions can fall: the speaker presents regional data and a chart of storage costs, then four panellists answer questions from the audience.", cost)


def clip():
    did = D.digest_id(USER, D.source_ident("upload", "cd" * 16 + ".mp4", 14_800_000, 12.4, "etag-clip"))
    seg = [{"start": 5.2, "end": 7.0, "text": "Make a wish!", "speaker": "S1"}]
    m = D.to_moment(1, {**D.light_window(12.4), "seen": "a child blows out one candle on a birthday cake while family claps around a table", "score": 0.8, "why": "the family moment", "speech_frac": 0.14}, seg, f"dg/{USER}/{did}/poster/m1.jpg")
    cost = {"c_digest_usd": 0.0041, "transcribe_usd": 0.0015, "bedrock_usd": 0.0019, "compute_usd": 0.0007, "transcribe_seconds": 15.0, "model_calls": 2, "images": 2, "tokens_in": 2100, "tokens_out": 260}
    return D.build(did, USER, D.source_ident("upload", "cd" * 16 + ".mp4", 14_800_000, 12.4, "etag-clip"), {"duration_s": 12.4, "has_audio": True, "width": 1080, "height": 1920}, gist="A child blows out the candle on a birthday cake at a family table.",
                   language="en", has_speech=True, moments=[m], light=True, now=NOW, cost=cost, speech={"chunks": 1, "chunks_without_speech": 0, "gate": []}, speech_s=1.8)


def build_all():
    return {"phone_clip_12s.json": clip(), "trip_16min_silent.json": trip(), "talk_2h.json": talk()}


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, d in build_all().items():
        assert D.validate(d) == [], (name, D.validate(d))
        with open(os.path.join(OUT, name), "w") as f:
            json.dump(d, f, indent=1, ensure_ascii=False)
            f.write("\n")
        print(name, len(d["moments"]), "moments", d["header"]["tokens"], "tokens")
