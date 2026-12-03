"""R449 (docs/QA_DEFECTS2_R449.md): the defects of the R448 verification video (Apollo 11, a6ed796b), replayed from the REAL live trace. R440's offline replays passed and the live video failed, so these tests do not invent the
world: they run the real beat code (`beat_handler.make_photo` / `make_gallery`, the sourcing waterfall, the wiki and archive routes, the timeline builder) on

  tests/fixtures/qa_r448/apollo_r448.json   the saved plan of the live video (its beats, `media[search]` traces, gallery shots, ledger) and the as-built timeline, sanitised
  tests/fixtures/qa_r448/web.json.gz        the answers Wikipedia, Wikimedia Commons and the NASA Image and Video Library gave to the live questions (what the OLD code asked, recorded from the old code) and to the questions of
                                            this code (recorded by scripts/qa_r449_record_web.py: one request at a time, 5 s apart for Wikimedia, no retry)

The reviewer is a stand-in (no model, USD 0): it takes the first picture shown whose title or caption shares a name with the beat. What the tests pin is what the CODE decides: the questions asked, the pictures that reach the reviewer, the
pictures that are never used, the notice, the gap, the labels, the chapter header. The first three tests are the live failure itself (they are red on the code of R440).
With the knobs off every one of these is what it was."""
import copy
import io
import json
import os
import sys

import pytest
from PIL import Image

from common import ai_knobs
from engine import backdrop_plan, media_trace, qa_defects_r440 as qd, qa_defects_r449 as q9, query_rewrite as qr, stock, style_plan, timeline as T
from engine.handlers import beat_handler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_web_r449 as web  # noqa: E402

FIX = json.load(open(os.path.join(HERE, "fixtures", "qa_r448", "apollo_r448.json")))
STORE = web.load()
VID = FIX["video_id"]
BEAT = {b["id"]: b for b in FIX["plan"]["beats"]}
LANDING, ALDRIN, SPLASH, KENNEDY, GALLERY = "0bf1380a", "6b7eb792", "f8b1bca0", "5b8bdef3", "044e688c"


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


def jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (90, 110, 140)).save(b, "JPEG")
    return b.getvalue()


JPEG = jpeg()


def review_stub(group, narration, alt, query, *, fetch_bytes_fn=None):
    """No model: the first picture shown whose title or caption shares a non-generic word with the beat's query."""
    words = {w for w in qr.content_words(query) if not qr.is_generic(w)}
    for i, c in enumerate(group):
        text = set(qr.content_words((c.get("alt") or "") + " " + (c.get("desc") or "")))
        if words & text:
            c["_verdict"] = {"fit": "exact", "kind": "photo"}
            return i, "stand-in", 0.0, list(range(len(group)))
    return None, "stand-in: nothing fits", 0.0, []


class Live:
    """The beat step of the live video on the recorded answers: no network, no S3, no model."""

    def __init__(self, monkeypatch, store=None, review=review_stub):
        self.replay = web.Replay(STORE if store is None else store)
        self.shown = []
        self.stored = {}
        orig = stock.scout_reviewed

        def rev(group, narration, alt, query, **kw):
            self.shown.append((query, [dict(provider=c["provider"], id=c["id"], alt=c.get("alt"), desc=c.get("desc"), taken=c.get("taken")) for c in group]))
            return review(group, narration, alt, query, **kw)

        def wrapped(query, narration, alt="", **kw):
            kw.update(fetch_json_fn=self.replay, fetch_bytes_fn=lambda u, **k: JPEG, review=rev)
            return orig(query, narration, alt, **kw)
        monkeypatch.setattr(stock, "scout_reviewed", wrapped)
        monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
        monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
        monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
        monkeypatch.setattr(beat_handler, "get_secret_param", lambda *a, **k: "")
        monkeypatch.setattr(beat_handler.catalog_pick.catalog, "enabled", lambda: False)
        monkeypatch.setattr(beat_handler.clip_config, "flag", lambda: False)
        monkeypatch.setattr(beat_handler.awsio, "prefix", lambda vid: f"generation/v2/{vid}/")
        monkeypatch.setattr(beat_handler.awsio, "put_bytes", lambda k, b, *a, **kw: self.stored.__setitem__(k, b))
        monkeypatch.setattr(beat_handler.awsio, "put_json", lambda k, d, *a, **kw: self.stored.__setitem__(k, d))
        monkeypatch.setattr(beat_handler.costs, "add_cost", lambda *a, **k: None)

    def beat(self, beat_id, knobs=True):
        plan = copy.deepcopy(FIX["plan"])
        ai_knobs.set(plan["ai"] if knobs else {})
        beat = next(b for b in plan["beats"] if b["id"] == beat_id)
        media_trace.begin()
        fn = beat_handler.make_gallery if beat["scene"]["type"] == "gallery" else beat_handler.make_photo
        out = fn(plan, beat, VID, "cost_usd")
        out["search"] = media_trace.end(bool(out.get("asset") or any(g.get("asset") for g in out.get("gallery") or [])))
        return out


def chosen_of(m):
    return m.get("chosen") or [g.get("chosen") for g in m.get("gallery") or []]


# ============================================================================= the live failures (red on R440)
def test_a_the_landing_beat_was_one_query_and_is_now_a_ladder_of_the_names_and_the_mission():
    b = BEAT[LANDING]
    q, alt, narr = b["scene"]["props"]["image_query"], b["scene"]["props"]["alt"], b["narration"]
    assert [m["search"]["q"] for m in [b["media"]]] == [["Lunar Module Eagle Tranquility Base"]]   # the live trace: ONE query on every source
    assert qr.variants(q, alt, narr, broaden=True) == ["Lunar Module Eagle Tranquility Base", "Lunar Module Eagle", "Tranquility Base"]
    topic = FIX["plan"]["title"] + ". " + FIX["plan"]["description"]
    anc = q9.anchor(topic)
    assert anc["name"] == "Apollo 11" and anc["years"] == [1969] and q9.applies(anc, " ".join([q, alt, narr]))
    assert q9.ladder(q, alt, narr, anc)[:2] == ["Apollo 11 Lunar Module Eagle", "Apollo 11 lunar module"]
    assert qr.variants(q, alt, narr, broaden=True, anchor_name="Apollo 11")[1] == "Apollo 11 Lunar Module Eagle"


def test_a_the_landing_beat_of_the_live_video_gets_a_picture_of_the_lunar_module(monkeypatch):
    lv = Live(monkeypatch)
    m = lv.beat(LANDING)
    tr = m["search"]
    assert m.get("asset") and not m.get("no_photo") and tr["out"] == "found"
    led = m["ledger"]
    assert "Apollo 11" in (led["title"] + " " + led["id"]) or led["id"].lower().startswith(("as11", "ksc-as11")), led
    assert any("lunar module" in q.lower() for q in tr["q"])
    assert lv.replay.misses == [], lv.replay.misses


def test_b_the_skylab_double_exposure_is_never_the_saturn_v_launch_and_the_gallery_says_what_it_shows(monkeypatch):
    lv = Live(monkeypatch)
    m = lv.beat(GALLERY)
    ids = [g["ledger"]["id"] for g in m["gallery"] if g.get("ledger")]
    assert "S73-25654" not in ids   # the live gallery showed it (and used it as the first scene's backdrop)
    first = m["gallery"][0]
    assert first["ledger"]["id"] != "S73-25654" and (first.get("pic_kind") in (None, "") or first["pic_kind"] == "illustrative")
    shown_for_launch = next(s for s in lv.shown if s[0].startswith("Saturn V launch"))[1]
    assert shown_for_launch and "S73-25654" not in [c["id"] for c in shown_for_launch[:1]]


def test_g_the_apollo_xiii_splashdown_is_never_used_for_apollo_11(monkeypatch):
    lv = Live(monkeypatch)
    m = lv.beat(SPLASH)
    assert m.get("chosen") != "nasa:s70-35652"
    shown = [c["id"] for _, grp in lv.shown for c in grp]
    assert "s70-35652" not in shown   # refused before the reviewer sees it (a wrong mission number is not a second choice)
    assert m.get("asset") and "XIII" not in m["ledger"]["title"] and "13" not in m["ledger"]["title"].replace("Apollo 11", "")
    assert lv.replay.misses == [], lv.replay.misses
