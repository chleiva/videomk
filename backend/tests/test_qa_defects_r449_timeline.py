"""R449 (docs/QA_DEFECTS2_R449.md), the timeline half: the saved plan of the live Apollo 11 video (tests/fixtures/qa_r448) through the real timeline builder with `min_seconds` and `fit_seconds` of a first render (60 s asked), which
reproduces the live scene timings to the 0.1 s (a test pins that), so the 14.7 s gap, the labels cut mid-phrase, the missing notice on the gallery and the chapter header that came 4.9 s late are the live ones.
E3 pacing repair, E2 the gallery's notice, E7 lower thirds, E9 chapter header, and the knobs off. No network, no model, USD 0."""
import copy
import os
import sys

import pytest

from common import ai_knobs
from engine import media_trace, qa_defects_r449 as q9, timeline as T
from engine.handlers import beat_handler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_qa_defects_r449 import BEAT, FIX, GALLERY, KENNEDY, LANDING, SPLASH  # noqa: E402,F401


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


def build_tl(knobs=True, edit=None):
    plan = copy.deepcopy(FIX["plan"])
    if not knobs:
        plan["ai"] = {k: False for k in plan["ai"]}
    if edit:
        edit(plan)
    ai_knobs.set(plan["ai"])
    return T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080, min_seconds=60.0, fit_seconds=60.0)


# ----------------------------------------------------------------------------- E3: the gap of 14.7 s
def test_d_the_replay_of_the_saved_plan_is_the_live_timeline_and_the_live_gap_is_14_7_s(monkeypatch):
    monkeypatch.setattr(q9, "PACE_MAX_S", 1e9)   # the repair off: what R440 built
    live = FIX["timeline"]
    assert live["media_pacing"] == {"longest_s": 14.7, "at": "0bf1380a", "over": True}
    tl = build_tl()
    assert [(s["id"], round(s["start"], 1), round(s["duration"], 1)) for s in tl["scenes"]] == [(s["id"], round(s["start"], 1), round(s["duration"], 1)) for s in live["scenes"]]   # the replay IS the live video's timing
    assert tl["media_pacing"] == live["media_pacing"] and tl["duration"] == live["duration"]


def test_d_a_stretch_without_a_picture_is_no_longer_repaired_with_a_picture_another_scene_shows():
    """R487 (2): the reuse of R449 is off (one sharp use per file, whatever the repair): without a spare the two beats stay text scenes and the trace says the stretch is over the limit."""
    tl = build_tl()
    pz = tl["media_pacing"]
    assert pz["over"] is True and pz["longest_s"] == 14.7 and "repaired" not in pz
    by = {s["id"]: s for s in tl["scenes"]}
    assert by[LANDING]["type"] == "title" and by[KENNEDY]["type"] == "title" and all("reused" not in s["props"] for s in tl["scenes"])
    sharp = [a for s in tl["scenes"] for a in ([s["props"].get("asset")] if s["type"] == "image" else s["props"].get("assets") or []) if a]
    assert len(sharp) == len(set(sharp))


def _nothing_lost(plan):
    """R492: the live gallery showed two of the four pictures its narration names, without a label; such a gallery is now cut to the shots their own record can label (tests/test_qa_defects_r492.py). The tests
    below are about the reuse switch and the notice of a gallery, so here the beat asks for the two pictures it has."""
    b = next(b for b in plan["beats"] if b["id"] == GALLERY)
    b["scene"]["props"]["image_queries"] = [g["query"] for g in b["media"]["gallery"]]


def test_d_the_reuse_of_r449_is_still_there_behind_its_switch(monkeypatch):
    monkeypatch.setattr(q9, "REUSE", True)
    tl = build_tl(edit=_nothing_lost)
    pz = tl["media_pacing"]
    assert pz["before_s"] == 14.7 and sorted(pz["repaired"]) == sorted([KENNEDY, LANDING]) and sorted(pz["no_repeat"]) == sorted([KENNEDY, LANDING])   # and the last net of R487 turns the repeats back into text scenes
    assert all("reused" not in s["props"] for s in tl["scenes"])
    monkeypatch.setattr("engine.qa_defects_r487.no_repeat", lambda scenes, plan, **k: {"retyped": []})
    tl = build_tl(edit=_nothing_lost)
    pz = tl["media_pacing"]
    assert pz["over"] is False and pz["longest_s"] <= 10.0 and pz["before_s"] == 14.7 and sorted(pz["repaired"]) == sorted([KENNEDY, LANDING])
    by = {s["id"]: s for s in tl["scenes"]}
    gallery_assets = next(s for s in tl["scenes"] if s["type"] == "gallery")["props"]["assets"]
    for sid, label in ((LANDING, "Three days later"), (KENNEDY, "In 1961")):
        sc = by[sid]
        assert sc["type"] == "image" and sc["props"]["pic_kind"] == "illustrative" and sc["props"]["reused"] is True and sc["props"]["asset"]
        lt = sc["props"]["overlay"]["lt"]
        assert lt["a"] == label and lt["b"] == "Illustrative image"     # the beat's own words, and the honest notice
        assert sc["props"]["asset"] != gallery_assets[0]   # never the Skylab frame: it does not pass the guard for these beats
        assert "backdrop" not in sc["props"]
    assert by[LANDING]["props"]["ken_burns"] in ("left", "right") and by[LANDING]["props"]["ken_burns"] != by["6b7eb792"]["props"]["ken_burns"]   # not the same move as its source
    assert by[LANDING]["props"]["asset"] != by[KENNEDY]["props"]["asset"]   # two scenes, two pictures when the video has them


def test_d_without_a_title_scene_in_the_gap_nothing_is_invented_and_with_the_knobs_off_nothing_changes():
    def quotes(plan):
        plan["beats"][3]["scene"] = {"type": "quote", "props": {"text": "Three days later.", "attribution": "x"}}
        plan["beats"][1]["scene"] = {"type": "quote", "props": {"text": "In 1961.", "attribution": "x"}}
    tl = build_tl(edit=quotes)
    assert tl["media_pacing"]["over"] is True and "repaired" not in tl["media_pacing"]   # a quote carries its own words: it stays a quote
    off = build_tl(knobs=False)
    assert [s["type"] for s in off["scenes"]][1] == "title" and "media_pacing" not in off and all("reused" not in s["props"] for s in off["scenes"])


# ----------------------------------------------------------------------------- E2: the notice on a gallery that used a second choice
def _illustrative_first_shot(plan):
    _nothing_lost(plan)
    next(b for b in plan["beats"] if b["id"] == GALLERY)["media"]["gallery"][0]["pic_kind"] = "illustrative"


def test_e_a_gallery_that_shows_a_second_choice_says_so_and_the_picture_is_not_a_backdrop():
    tl = build_tl(edit=_illustrative_first_shot)
    gal = next(s for s in tl["scenes"] if s["type"] == "gallery")
    assert gal["props"]["pic_kinds"] == ["illustrative", ""]
    assert gal["props"]["overlay"]["lt"] == {"v": "plain", "a": "Illustrative image", "t0": 0.7}
    first = gal["props"]["assets"][0]
    assert all((s["props"].get("backdrop") or {}).get("asset") != first for s in tl["scenes"])   # the live video used it as the opening scene's backdrop
    off = build_tl(knobs=False, edit=_illustrative_first_shot)
    assert "pic_kinds" not in next(s for s in off["scenes"] if s["type"] == "gallery")["props"]


def test_e_the_gallery_keeps_the_kind_of_each_shot_and_drops_a_shot_the_guard_demoted_when_it_has_others(monkeypatch):
    shots = {"q1": {"asset": "k/a.jpg", "pic_kind": "illustrative", "guard": "mission:skylab", "chosen": "nasa:S73"}, "q2": {"asset": "k/b.jpg", "chosen": "wikimedia:b"},
             "q3": {"asset": "k/c.jpg", "pic_kind": "drawing", "chosen": "x:c"}}
    monkeypatch.setattr(beat_handler, "make_photo", lambda plan, still, vid, cf: dict(shots[still["scene"]["props"]["image_query"]]))
    plan = {"frame": {}, "beats": []}
    beat = {"id": "g", "narration": "n", "scene": {"type": "gallery", "props": {"image_queries": ["q1", "q2", "q3"], "alt": "x"}}}
    media_trace.begin()
    ai_knobs.set({"sourcing_v2_on": True})
    out = beat_handler.make_gallery(plan, beat, "v", "cost_usd")
    assert [g["asset"] for g in out["gallery"]] == ["k/b.jpg", "k/c.jpg"] and out["gallery"][1]["pic_kind"] == "drawing" and "guard" not in out["gallery"][0]
    beat["scene"]["props"]["image_queries"] = ["q1"]   # alone: kept, as a single image with the notice (never dropped to nothing)
    out = beat_handler.make_gallery(plan, beat, "v", "cost_usd")
    assert [g["asset"] for g in out["gallery"]] == ["k/a.jpg"] and out["gallery"][0]["pic_kind"] == "illustrative"
    ai_knobs.set({})   # knob off: the shots are what they were
    beat["scene"]["props"]["image_queries"] = ["q1", "q2", "q3"]
    out = beat_handler.make_gallery(plan, beat, "v", "cost_usd")
    assert all(set(g) == {"asset", "credit", "ledger", "chosen", "query"} for g in out["gallery"]) and len(out["gallery"]) == 3


# ----------------------------------------------------------------------------- E7 and E9
@pytest.mark.parametrize("text,words,want", [
    ("Buzz Aldrin standing on the lunar surface", 6, "Buzz Aldrin"),
    ("Columbia descending under parachutes into the Pacific", 6, "Columbia descending under parachutes"),
    ("Saturn V rocket stage separation over the Atlantic Ocean at dawn", 5, "Saturn V rocket stage separation"),
    ("Lunar Module Eagle on the Moon's surface", 6, "Lunar Module Eagle"),
    ("Lunar Module Eagle on the Moon", 6, "Lunar Module Eagle on the Moon"),
    ("Magnificent colourful mountains rivers valleys forests deserts", 4, "Magnificent colourful mountains rivers…"),
    ("Neil Armstrong", 6, "Neil Armstrong"),
])
def test_f_a_lower_third_is_a_whole_phrase_never_cut_in_the_middle(text, words, want):
    assert q9.short_label(text, words) == want


def test_f_the_lower_thirds_of_the_live_video_are_no_longer_cut_mid_phrase():
    tl = build_tl()
    labels = {s["id"]: s["props"]["overlay"]["lt"]["a"] for s in tl["scenes"] if (s["props"].get("overlay") or {}).get("lt")}
    assert labels["6b7eb792"] == "Buzz Aldrin" and labels[SPLASH] == "Illustrative image"   # R487 (1): the splashdown picture only illustrates and its record does not name Columbia: no name, the notice alone (before: "Columbia descending under parachutes")
    live = {s["id"]: s["props"]["overlay"]["lt"]["a"] for s in FIX["timeline"]["scenes"] if (s["props"].get("overlay") or {}).get("lt")}
    assert live["6b7eb792"] == "Buzz Aldrin standing on the lunar" and live[SPLASH] == "Columbia descending under parachutes into"   # what QA showed
    stop = {"the", "on", "in", "into", "of", "a", "an", "to", "under", "at", "and"}
    assert all(a.split()[-1].lower() not in stop for a in labels.values())
    off = build_tl(knobs=False)
    old = {s["id"]: s["props"]["overlay"]["lt"]["a"] for s in off["scenes"] if (s["props"].get("overlay") or {}).get("lt")}
    assert old["6b7eb792"] == "Buzz Aldrin standing on the lunar"   # the knob off: the label is the old one, byte for byte


def test_h_every_chapter_header_is_drawn_at_its_chapters_first_scene():
    live = FIX["timeline"]
    ch3 = next(c for c in live["chapters"] if c["title"] == "Coming home")
    late = next(s for s in live["scenes"] if (s["props"].get("overlay") or {}).get("ch", {}).get("n") == 3)
    assert round(late["start"] - ch3["start"], 1) == 4.9   # the live video: 4.9 s late, on the picture after the flow scene
    tl = build_tl()
    starts = [(c["start"], c["title"]) for c in tl["chapters"]]
    seen = 0
    for s in tl["scenes"]:
        ch = (s["props"].get("overlay") or {}).get("ch")
        if ch and ch["n"] >= 2:   # (chapter 1 opens the video: its header never sits on the opener and moves to the next scene, as before)
            seen += 1
            assert any(abs(s["start"] - t) < 0.01 and title == ch["t"] for t, title in starts), (s["id"], s["type"])   # on the scene that opens the chapter
    assert seen == 2
    flow = next(s for s in tl["scenes"] if s["type"] == "diagram")
    assert flow["props"]["overlay"]["ch"]["n"] == 3 and flow["props"]["overlay"]["ch"]["side"] == "r"
    off = build_tl(knobs=False)
    assert not (next(s for s in off["scenes"] if s["type"] == "diagram")["props"].get("overlay") or {}).get("ch")
