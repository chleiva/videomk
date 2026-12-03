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


def jpeg_of(url):
    """R451: one picture per address. The beat step names a stored picture by the hash of its bytes, and since R451 the same bytes are the same FILE (shown once per video); the one constant picture this replay
    used for every download made every photograph of the video one file."""
    import hashlib
    h = hashlib.sha1(str(url).encode()).digest()
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (40 + h[0] % 160, 40 + h[1] % 160, 40 + h[2] % 160)).save(b, "JPEG")
    return b.getvalue()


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
            kw.update(fetch_json_fn=self.replay, fetch_bytes_fn=lambda u, **k: jpeg_of(u), review=rev)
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


def test_a_the_landing_beat_of_the_live_video_gets_a_picture_of_the_lunar_module(monkeypatch):   # red on R440: the beat was lost
    lv = Live(monkeypatch)
    m = lv.beat(LANDING)
    tr = m["search"]
    assert m.get("asset") and not m.get("no_photo") and tr["out"] == "found"
    led = m["ledger"]
    assert "Apollo 11" in (led["title"] + " " + led["id"]) or led["id"].lower().startswith(("as11", "ksc-as11")), led
    assert any("lunar module" in q.lower() for q in tr["q"])
    assert lv.replay.misses == [], lv.replay.misses


def pool_waterfall(monkeypatch, slot, query, narration, alt):
    """The beat's search of the LIVE video, from the candidate pool the live search showed (cands_*.json: what Wikipedia, NASA, Openverse and Unsplash really answered), with the reviewer's own choice of that video
    (the saved plan's `chosen`: Skylab for the launch, Apollo XIII for the splashdown) taken whenever it is in the group shown, and a group without it rejected: what the live model did."""
    pool = FIX["pools"][slot]["candidates"]
    live_pick = {BEAT[SPLASH]["media"]["chosen"]} if slot == SPLASH else {BEAT[GALLERY]["media"]["gallery"][0]["chosen"]}   # the saved plan's `chosen` of this search
    by = lambda prov: [dict(c, rank=c.get("rank") or "A") for c in pool if c["provider"] == prov]   # noqa: E731
    ai_knobs.set(FIX["plan"]["ai"])
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: by("wikimedia"))
    monkeypatch.setattr(stock, "_archive_group", lambda *a, **k: by("nasa"))
    monkeypatch.setattr(stock, "_related_group", lambda *a, **k: [])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: by("openverse"))
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: by("unsplash"))
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
    shown = []

    def review(group, narr, alt_, q, *, fetch_bytes_fn=None):
        shown.append([stock.candidate_key(c) for c in group])
        for i, c in enumerate(group):
            if stock.candidate_key(c) in live_pick:
                c["_verdict"] = {"fit": "exact", "kind": "photo"}   # the live model called the Skylab frame and the Apollo XIII splashdown exact
                return i, "live pick", 0.0, list(range(len(group)))
        return None, "nothing fits", 0.0, []
    media_trace.begin()
    out = stock.scout_waterfall(query, narration, alt, review=review, fetch_bytes_fn=lambda u, **k: JPEG, aspect="16:9", topic=FIX["plan"]["title"] + ". " + FIX["plan"]["description"])
    return out, shown, media_trace.end(bool(out and out.get("jpeg")))


def test_b_the_skylab_double_exposure_is_a_marked_last_resort_the_gallery_drops_and_is_never_a_backdrop(monkeypatch):
    q = "Saturn V launch Kennedy Space Center"
    out, shown, tr = pool_waterfall(monkeypatch, "044e688cg0", q, BEAT[GALLERY]["narration"], q)
    assert out["chosen"] == "nasa:S73-25654" and out["pic_kind"] == "illustrative"   # the live result: nothing exact in the pool, the second choice is used
    assert out["guard"].startswith("mission:skylab")                              # R449: and it says WHY, so the gallery can drop it (a Saturn V launch is not a Skylab double exposure) and the timeline never makes it a backdrop
    live = FIX["timeline"]["scenes"]
    assert live[0]["props"]["backdrop"]["asset"] == live[2]["props"]["assets"][0]   # the live video: that picture was the stat scene's blurred backdrop and nobody said it was a second choice


def test_g_the_apollo_xiii_splashdown_is_refused_and_the_beat_falls_to_the_title_over_a_backdrop(monkeypatch):
    out, shown, tr = pool_waterfall(monkeypatch, SPLASH, "Apollo 11 capsule parachutes Pacific", BEAT[SPLASH]["narration"], BEAT[SPLASH]["scene"]["props"]["alt"])
    assert not out.get("jpeg") and out.get("rejected_all")                          # live: nasa:s70-35652 "Apollo XIII Spacecraft - Splashdown" was used for Apollo 11 (a second choice)
    assert all("nasa:s70-35652" not in grp for grp in shown) and tr["src"]["guard"]["refused"] >= 1   # refused before the reviewer sees it (the 2018 Orion recovery tests of the pool too: another year)
    assert BEAT[SPLASH]["media"]["chosen"] == "nasa:s70-35652"


def test_b_with_the_new_questions_the_launch_of_the_gallery_is_an_apollo_11_photograph(monkeypatch):
    lv = Live(monkeypatch)
    m = lv.beat(GALLERY)
    ids = [g["ledger"]["id"] for g in m["gallery"] if g.get("ledger")]
    assert "S73-25654" not in ids and len(m["gallery"]) == 4
    first = m["gallery"][0]
    assert not first.get("pic_kind") and not first.get("guard")
    seen = next(s for s in lv.shown if s[0].startswith("Saturn V launch"))[1]
    assert any("Apollo 11" in (c["alt"] or "") or (c.get("taken") or "").startswith("1969") for c in seen)   # Apollo 11 photographs reach the reviewer
    assert all(not (c.get("taken") or "1969").startswith(("1973", "2019")) for c in seen)
    assert lv.replay.misses == [], lv.replay.misses


def test_g_with_the_new_questions_the_splashdown_group_holds_apollo_11_recovery_photographs(monkeypatch):
    lv = Live(monkeypatch)
    m = lv.beat(SPLASH)
    shown = [c for _, grp in lv.shown for c in grp]
    assert "s70-35652" not in [c["id"] for c in shown]
    assert any("Apollo 11" in (c["alt"] or "") or (c.get("taken") or "").startswith("1969-07-24") for c in shown)
    assert m.get("asset") and "XIII" not in m["ledger"]["title"] and lv.replay.misses == [], lv.replay.misses


# ============================================================================= density (c): the five picture beats of the live video
def test_c_every_picture_beat_of_the_live_video_has_pictures_that_say_the_mission_or_the_event_in_its_first_group(monkeypatch):
    live_found = sum(1 for b in FIX["plan"]["beats"] if b["scene"]["type"] in ("image", "gallery") and (b["media"].get("asset") or b["media"].get("gallery")))
    assert live_found == 3 and sum(1 for b in FIX["plan"]["beats"] if b["scene"]["type"] in ("image", "gallery")) == 5   # live: found 3 of 5 (33 percent of the video's scenes)
    lv = Live(monkeypatch)
    got = {}
    for bid in (KENNEDY, GALLERY, LANDING, ALDRIN, SPLASH):
        m = lv.beat(bid)
        got[bid] = bool(m.get("asset") or [g for g in m.get("gallery") or [] if g.get("asset")])
    assert all(got.values()), got   # found 5 of 5 on the recorded answers with a reviewer that takes the first picture that shares a name (the live model may turn some down)
    mission = [c for _, grp in lv.shown for c in grp if (c.get("taken") or "").startswith("1969") or "Apollo 11" in (c["alt"] or "")]
    assert len(mission) >= 12   # the first groups are full of pictures of THAT mission
    assert lv.replay.misses == [], lv.replay.misses


# ============================================================================= the whole video: the live plan with the beat step of this code, then the timeline
def replay_whole_video(monkeypatch, stub=review_stub):
    lv = Live(monkeypatch, review=stub)
    plan = copy.deepcopy(FIX["plan"])
    for b in plan["beats"]:
        if b["scene"]["type"] in ("image", "gallery"):
            m = lv.beat(b["id"])
            keep = {"duration": b["media"]["duration"], "voice": b["media"].get("voice")}
            b["media"] = {**keep, **{k: v for k, v in m.items() if k != "search"}}
    ai_knobs.set(plan["ai"])
    tl = T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080, min_seconds=60.0, fit_seconds=60.0)
    return plan, tl, lv


def sharp_seconds(tl):
    return round(sum(s["duration"] for s in tl["scenes"] if s["type"] in ("image", "gallery", "clip", "map")), 1)


def test_the_whole_live_video_replayed_with_this_code_has_pictures_in_most_scenes_no_gap_over_10_s_and_no_wrong_photograph(monkeypatch):
    live = FIX["timeline"]
    live_pics = [s for s in live["scenes"] if s["type"] in ("image", "gallery")]
    assert (len(live_pics), sharp_seconds(live)) == (3, 20.8) and live["media_pacing"]["longest_s"] == 14.7   # the live video: 3 of 9 scenes, 20.8 s of 61 s sharp, 14.7 s without a picture
    plan, tl, lv = replay_whole_video(monkeypatch)
    pics = [s for s in tl["scenes"] if s["type"] in ("image", "gallery")]
    assert len(pics) >= 5 and sharp_seconds(tl) >= 35.0 and tl["media_pacing"]["longest_s"] <= 10.0 and tl["media_pacing"]["over"] is False
    ids = [(g.get("ledger") or {}).get("id") for b in plan["beats"] for g in [b["media"]] + list(b["media"].get("gallery") or [])]
    ledger_titles = " ".join(str((g.get("ledger") or {}).get("title")) for b in plan["beats"] for g in [b["media"]] + list(b["media"].get("gallery") or []))
    assert "S73-25654" not in ids and "s70-35652" not in ids and "XIII" not in ledger_titles and "Skylab" not in ledger_titles
    assert lv.replay.misses == [], lv.replay.misses
    for s in tl["scenes"]:   # a picture that only illustrates carries the notice (single image: lower third; gallery: lower third of the notice) and is never a backdrop
        p = s["props"]
        kinds = ([p.get("pic_kind")] if s["type"] == "image" else list(p.get("pic_kinds") or []))
        if "illustrative" in kinds:
            assert (p["overlay"]["lt"].get("b") == "Illustrative image" or p["overlay"]["lt"].get("a") == "Illustrative image"), s["id"]
    chapters = {round(c["start"], 1) for c in tl["chapters"]}
    assert all(round(s["start"], 1) in chapters for s in tl["scenes"] if (s["props"].get("overlay") or {}).get("ch", {}).get("n", 0) >= 2)


def test_a_reviewer_that_turns_down_every_group_leaves_the_beats_to_the_repair_not_to_a_wrong_photograph(monkeypatch):
    plan, tl, lv = replay_whole_video(monkeypatch, stub=lambda group, *a, **k: (None, "nothing fits", 0.0, []))
    assert [t for t in (b["media"].get("no_photo") for b in plan["beats"] if b["scene"]["type"] in ("image", "gallery"))] == [True] * 5
    assert tl["media_pacing"]["longest_s"] > 10.0 and "repaired" not in tl["media_pacing"]   # nothing to repair from: the video is what it is, never a wrong picture
