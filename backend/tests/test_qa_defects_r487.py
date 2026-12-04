"""R487 (docs/QA_DEFECTS5_R487.md): the defects of the R464 live Apollo 11 QA video (6ed8337e, docs/QA_VERIFY_R464.md, FAIL), replayed OFFLINE from what that run saved (tests/fixtures/qa_r464/apollo_r464.json: its
plan, its as-built timeline and the nine candidate pools). No network, no model, no speech, no render service: USD 0.

The replay (scripts/qa_replay_r487.py, on top of the replays of R451 and R464) runs the REAL code: the timeline builder on the saved plan and the real beat step fed from the saved pools. The reviewer is a stand-in;
what the tests pin is what the CODE decides around it. The first test pins the live defects as saved; the file imports the new module, so none of it can run on the code before R487. With the knob off
(`sourcing_v2_on`) nothing here runs: the last tests pin that."""
import copy
import io
import os
import sys

import pytest
from PIL import Image

from common import ai_knobs
from engine import media_repair, media_trace, qa_defects_r449 as q9, qa_defects_r451 as q51, qa_defects_r464 as q64, qa_defects_r487 as q87, stock
from engine.handlers import beat_handler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_replay_r487 as R7  # noqa: E402

FX = R7.load()
LIVE = FX["timeline"]
S1, LAUNCH, S3, CREW, LM, QUOTE, MOON, HOME, KENNEDY = [b["id"] for b in FX["plan"]["beats"]]
LM_FILE = "85fc8e55"   # the lunar module photograph: sharp in scenes 5 and 7 of the live video
ON = {"sourcing_v2_on": True}
LAUNCH_TITLE = "KENNEDY SPACE CENTER, FLA (KSC-69PC-401)"
LAUNCH_CAPTION = ("KENNEDY SPACE CENTER, FLA. - Hundreds of news media representatives prepare for the big moment -- the liftoff of Apollo 11. That moment came at 9:32 a.m. EDT as Apollo 11 lifted off its launch "
                  "pad to begin the first manned lunar landing mis")
LBJ_TITLE = "man in black suit standing on red and white flag"


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


@pytest.fixture(scope="module")
def saved():
    """The saved plan (the pictures the live run chose; it holds no spare) through THIS timeline."""
    tl = R7.timeline(copy.deepcopy(FX["plan"]), FX)
    ai_knobs.set({})
    return tl


@pytest.fixture(scope="module")
def fresh():
    """The beat step of THIS code on the saved pools (reviewer as live), and its timeline."""
    plan = R7.Beats(FX).run()
    tl = R7.timeline(plan, FX)
    ai_knobs.set({})
    return plan, tl


@pytest.fixture(scope="module")
def spared():
    """The same with a reviewer that also names a second picture."""
    plan = R7.Beats(FX, also=True).run()
    tl = R7.timeline(plan, FX)
    ai_knobs.set({})
    return plan, tl


def by_id(tl):
    return {s["id"]: s for s in tl["scenes"]}


def media(plan, bid):
    return next(b for b in plan["beats"] if b["id"] == bid)["media"]


def lt(tl, sid):
    return ((by_id(tl)[sid]["props"].get("overlay") or {}).get("lt") or {})


def sharp_files(tl):
    return [q51.ident(a) for s in tl["scenes"] for a in ([s["props"].get("asset")] if s["type"] == "image" else s["props"].get("assets") or [] if s["type"] == "gallery" else []) if a]


def jpeg(w, h, seed=0):
    import random
    rnd = random.Random(seed)
    im = Image.new("L", (16, 9))
    im.putdata([rnd.randrange(256) for _ in range(144)])
    b = io.BytesIO()
    im.resize((w, h), Image.BILINEAR).convert("RGB").save(b, "JPEG", quality=80)
    return b.getvalue()


# ============================================================================= the live video, as saved
def test_the_saved_live_run_shows_the_defects():
    st = R7.stats(LIVE)
    assert st["repeats"] == {LM_FILE: 2} and (st["first_picture_s"], st["longest_gap_s"], st["picture_scenes"]) == (7.0, 9.1, 6)
    assert st["straps"][1] == "Saturn V launch" and st["straps"][8] == "President Kennedy / Illustrative image"
    assert st["straps"][6] == "Then Armstrong became the first human to walk… / Illustrative image" and by_id(LIVE)[MOON]["props"]["reused"] is True
    assert LIVE["media_pacing"]["repaired"] == [MOON]
    assert all("spare" not in (b.get("media") or {}) for b in FX["plan"]["beats"])   # no spare was stored: four of the five pictures were second choices
    assert "Saturn" not in LAUNCH_TITLE + LAUNCH_CAPTION and media(FX["plan"], LAUNCH)["caption"] == LAUNCH_CAPTION and media(FX["plan"], KENNEDY)["ledger"]["title"] == LBJ_TITLE


# ============================================================================= 1: a label names only what the record names
def test_1_saturn_v_over_the_press_site_is_the_place_and_the_year_the_record_names():
    assert q87.unsupported("Saturn V launch", f"{LAUNCH_TITLE}. {LAUNCH_CAPTION}") == ["saturn", "v"]
    assert q87.supported_label("Saturn V launch", LAUNCH_TITLE, LAUNCH_CAPTION, "Photo: NASA Kennedy Space Center (Public domain)", "Saturn V launch, Kennedy Space Center, 1969", 8) == "Kennedy Space Center, 1969"
    assert q87.supported_label("Saturn V launch", LAUNCH_TITLE, LAUNCH_CAPTION, "", "Saturn V launch", 8) == "Kennedy Space Center, 1969"   # nothing else in the alt: the record's own place and year


def test_1_a_named_person_needs_the_record_to_name_him():
    assert q87.supported_label("President Kennedy", LBJ_TITLE, "", "Photo: NOAA / Unsplash", "President Kennedy, Congress address, 1961", 8) == ""   # no name; the picture only illustrates: the notice alone
    assert q87.supported_label("President Kennedy", "President Kennedy addresses Congress, 25 May 1961", "", "", "President Kennedy, Congress address, 1961", 8) is None
    assert q87.supported_label("Buzz Aldrin", "Apollo 11 Aldrin in White Room", "", "", "", 8) == "Apollo 11 Aldrin in White Room"   # strict: every naming word; the record's own title says who it is
    assert q87.supported_label("Buzz Aldrin", "Buzz Aldrin on the Moon (AS11-40-5903)", "", "", "", 8) is None
    assert q87.supported_label("Neil Armstrong", "Apollo 11 Crew", "", "Photo: NASA (Public domain)", "Neil Armstrong portrait", 8) == "Apollo 11 Crew"   # the record's own title instead of a name it does not carry


@pytest.mark.parametrize("label,title,caption,alt,want", [
    ("Lunar Module Eagle", "Final checkout of Apollo 11 Lunar Module (48275159806)", "Final systems checkout for the Lunar Module (LM-5)", "Lunar Module Eagle, Sea of Tranquility, 1969", "Lunar Module"),
    ("Saturn V rollout", "Saturn V 9", "", "Saturn V launch, 1969", None),                                   # the record names it: untouched
    ("Saturn 5 rocket", "Saturn V on the pad", "", "", None),                                               # 5 and V are one number
    ("Rocket launch at night", "a rocket taking off", "", "", None),                                        # no name in the label: nothing to check
    ("Great Wall of China", "", "", "Great Wall of China", None),                                           # no record: not judged
    ("Columbia splashdown", "[Astronauts in Lifeboat After Apollo 11 Splashdown]", "", "Columbia splashdown, Pacific Ocean, 1969", "Astronauts in Lifeboat After Apollo 11 Splashdown"),
    ("Eiffel Tower", "brown metal tower under blue sky during daytime", "", "Eiffel Tower, Paris", ""),      # a stock description that names nothing: no label
    ("Astronauts on the Moon", "Apollo 11 astronaut on lunar surface", "", "", None),                        # kind-of-thing words and a generic word alone are not names
])
def test_1_supported_label(label, title, caption, alt, want):
    assert q87.supported_label(label, title, caption, "", alt, 8) == want


def test_1_the_records_own_title_as_a_label():
    assert q87.record_label(LAUNCH_TITLE) == "Kennedy Space Center" and q87.record_label("PATRICK AFB, Fla.") == "Patrick AFB"
    assert q87.record_label("Apollo 11 Recovery Area - GPN-2002-000051") == "Apollo 11 Recovery Area" and q87.record_label("Neil Armstrong with Jack Reeder.jpg") == "Neil Armstrong with Jack Reeder"
    assert q87.record_label(LBJ_TITLE) == "" and q87.record_label("IMG_20190712_0034") == "" and q87.record_label("") == ""


def test_1_the_saved_plan_no_longer_names_what_the_pictures_do_not_show(saved):
    assert lt(saved, LAUNCH) == {"v": "strap", "a": "Kennedy Space Center, 1969", "t0": 0.7}
    assert lt(saved, KENNEDY) == {"v": "strap", "a": "Illustrative image", "t0": 0.7}   # the notice alone, never "President Kennedy" over another man
    assert lt(saved, LM)["a"] == "Lunar Module"
    assert all("Kennedy" not in s or "Space Center" in s for s in R7.stats(saved)["straps"]) and all("Saturn" not in s and "Armstrong" not in s for s in R7.stats(saved)["straps"])


def test_1_a_second_choice_for_a_named_office_holder_must_name_him(monkeypatch, fresh):
    assert q87.missing_person("President Kennedy addressing Congress 1961", "President Kennedy, Congress address, 1961", LBJ_TITLE + " NOAA") == "Kennedy"
    assert q87.missing_person("President Kennedy addressing Congress 1961", "", "President John F. Kennedy speaks to Congress") == ""
    assert q87.missing_person("Saturn V launch Kennedy Space Center", "Saturn V launch, Kennedy Space Center, 1969", "press site") == ""   # no office and name: not a person
    plan, tl = fresh
    m = media(plan, KENNEDY)
    assert m.get("no_photo") is True and m["search"]["src"]["person"] == {"calls": 1, "refused": 1, "name": "Kennedy"} or m["search"]["src"]["person"]["refused"] == 1
    k = by_id(tl)[KENNEDY]
    assert k["type"] == "title" and k["props"]["title"] == "Kennedy's promise of a Moon landing by decade's end was kept" and k["props"]["backdrop"]["kind"] in ("photo", "loop", "gradient")


# ============================================================================= 2: no repair shows a picture twice
def test_2_the_saved_plan_shows_no_file_twice_and_the_moon_walk_is_a_text_scene(saved):
    files = sharp_files(saved)
    assert len(files) == len(set(files)) == 8 and R7.stats(saved)["repeats"] == {}
    moon = by_id(saved)[MOON]
    assert moon["type"] == "title" and "asset" not in moon["props"] and "repaired" not in saved["media_pacing"]
    assert saved["media_pacing"]["longest_s"] == 10.0 and saved["media_pacing"]["over"] is True   # honest: without a spare the stretch is the quote and this scene, 10.02 s, a hair over the 10 s limit (the live repeat made it 9.1 s)


def test_2_a_lost_picture_is_never_the_neighbours_found_picture_again():
    beats = [{"id": "a", "narration": "The rocket rose.", "scene": {"type": "image", "props": {"image_query": "rocket", "alt": "Rocket", "ken_burns": "in"}}},
             {"id": "b", "narration": "Then it flew on, far beyond the sky.", "scene": {"type": "image", "props": {"image_query": "sky", "alt": "Sky"}}}]
    infos = [{"asset": "v/assets/img_a_11111111.jpg"}, {"asset": None}]
    got = media_repair.repair_one(1, list(beats), [dict(x) for x in infos], {}, 9, 0)
    assert got["a"] == "merge"   # knob off: as before, the neighbour's picture runs on
    ai_knobs.set(ON)
    b2, i2 = list(beats), [dict(x) for x in infos]
    got = media_repair.repair_one(1, b2, i2, {}, 9, 0)
    assert got == {"a": "backdrop"} and b2[1]["scene"] == {"type": "title", "props": {"title": "It flew on, far beyond the sky", "subtitle": "", "backdrop": {"kind": "auto"}}} and i2[1]["asset"] is None
    own = [{**beats[0], "scene": {"type": "image", "props": {"photo": "m1", "alt": "x", "ken_burns": "in"}}}, beats[1]]
    assert media_repair.repair_one(1, own, [dict(x) for x in infos], {}, 9, 0)["a"] == "merge"   # the person's own photo may still run on: they chose it


def _scenes(*specs):
    out, t = [], 0.0
    for i, (typ, dur, props) in enumerate(specs):
        out.append({"id": f"b{i}", "type": typ, "start": t, "duration": dur, "props": dict(props)})
        t += dur
    return out


def _beats(n, **over):
    return {"title": "Apollo 11", "beats": [{"id": f"b{i}", "narration": "Then the crew came home, safe and well.", "scene": {"type": "image", "props": {}}, **over.get(f"b{i}", {})} for i in range(n)]}


def test_2_the_last_net_turns_a_repeat_into_a_text_scene_and_keeps_what_was_chosen_by_hand():
    a, b = "v/assets/img_b0_11111111.jpg", "v/assets/img_b2_11111111.jpg"   # one file (one content hash), stored for two beats
    sc = _scenes(("image", 6.0, {"asset": a, "reused": True}), ("quote", 4.0, {"text": "x"}), ("image", 6.0, {"asset": b}), ("image", 5.0, {"asset": "v/assets/img_b3_22222222.jpg"}))
    rec = q87.no_repeat(sc, _beats(4))
    assert rec == {"retyped": ["b0"]} and sc[0]["type"] == "title" and sc[0]["props"] == {"title": "The crew came home, safe and well", "subtitle": "", "backdrop": {"kind": "auto"}}   # the scene a repair made goes, the original stays
    assert sc[2]["props"]["asset"] == b and sc[3]["type"] == "image"
    sc = _scenes(("image", 6.0, {"asset": a}), ("image", 6.0, {"asset": b}))
    assert q87.no_repeat(sc, _beats(2)) == {"retyped": ["b1"]}   # nobody chose either: the first stays
    sc = _scenes(("image", 6.0, {"asset": a}), ("image", 6.0, {"asset": b}))
    assert q87.no_repeat(sc, _beats(2, b1={"pick": "wikimedia:x"})) == {"retyped": ["b0"]} and sc[1]["props"]["asset"] == b   # a picture chosen in the editor stays; the copy nobody chose goes
    sc = _scenes(("image", 6.0, {"asset": a}), ("image", 6.0, {"asset": b}))
    assert q87.no_repeat(sc, _beats(2, b0={"pick": "x"}, b1={"pick": "y"})) == {"retyped": []}   # chosen twice by hand: it stays twice
    sc = _scenes(("gallery", 6.0, {"assets": [a, "v/assets/img_b0g1_33333333.jpg"]}), ("image", 6.0, {"asset": b}))
    assert q87.no_repeat(sc, _beats(2)) == {"retyped": ["b1"]} and sc[0]["type"] == "gallery"
    sc = _scenes(("image", 6.0, {"asset": "media/own1.jpg", "photo": "m1"}), ("image", 6.0, {"asset": "media/own1.jpg", "photo": "m1"}))
    assert q87.no_repeat(sc, _beats(2)) == {"retyped": []}   # the person's own photo is never judged


def test_2_two_scans_of_one_photograph_are_one_file_for_the_net():
    s1 = q64.sig(jpeg(1920, 1280, 3))
    plan = _beats(2, b0={"media": {"asset": "v/assets/img_b0_aaaaaaaa.jpg", "sig": s1, "ledger": {"title": "Apollo 11 Crew"}}}, b1={"media": {"asset": "v/assets/img_b1_bbbbbbbb.jpg", "sig": s1, "ledger": {"title": "Apollo 11 Crew"}}})
    sc = _scenes(("image", 6.0, {"asset": "v/assets/img_b0_aaaaaaaa.jpg"}), ("image", 6.0, {"asset": "v/assets/img_b1_bbbbbbbb.jpg"}))
    assert q87.no_repeat(sc, plan) == {"retyped": ["b1"]}


# ============================================================================= 3: spare pictures, also beside a second choice
def _c(name, **more):
    return {"provider": "wikimedia", "id": name + ".jpg", "alt": name, **more}


def test_3_which_reviewed_pictures_may_be_a_spare():
    key = stock.candidate_key
    a, b, c, d = _c("Apollo 11 liftoff A"), _c("Apollo 11 liftoff B"), _c("Saturn V 1"), _c("Apollo 13 liftoff")
    genuine = lambda x: x["alt"].startswith("Apollo 11")   # noqa: E731
    guard = lambda x: "mission:13 vs 11" if "13" in x["alt"] else ""   # noqa: E731
    assert q87.spare_candidates([b, c, d], [], key(a), True, key, guard, genuine) == [b, c]      # beside an exact pick: what the reviewer named, as in R464 (never what the guard refuses)
    assert q87.spare_candidates([b, c, d], [], key(a), False, key, guard, genuine) == [b]        # beside a second choice: only a genuine picture of the video's own subject
    seconds = [{"c": a, "kind": "illustrative"}, {"c": b, "kind": "illustrative"}, {"c": c, "kind": "illustrative"}, {"c": _c("Apollo 11 diagram"), "kind": "diagram"}, {"c": _c("Apollo 11 x"), "kind": "illustrative", "guard": "year"}]
    assert q87.spare_candidates([], seconds, key(a), False, key, guard, genuine) == [b]          # a second choice that was not used: a photograph, genuine, nothing against it; never the beat's own picture
    assert q87.spare_candidates([{"provider": "unsplash", "id": "x", "alt": ""}], [], key(a), True, key, guard, lambda x: True) == []   # no record of its own: no label could be supported


CAND = {"provider": "wikimedia", "id": "Apollo 11 lunar surface (AS11-40-5875).jpg", "alt": "Apollo 11 lunar surface (AS11-40-5875)", "width": 4000, "height": 3000, "creator": "NASA", "license": "Public domain",
        "landing_url": "https://commons.wikimedia.org/wiki/File:x.jpg", "rank": "A", "entity": "Apollo 11 lunar surface", "full_url": "https://upload.wikimedia.org/a.jpg", "thumb_url": "https://upload.wikimedia.org/t.jpg"}


def _waterfall(monkeypatch, cands, review, raw=None, **kw):
    for name in ("_archive_group", "_related_group"):
        monkeypatch.setattr(stock, name, lambda *a, **k: [])
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [dict(c) for c in cands])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
    media_trace.begin()
    got = stock.scout_waterfall("astronaut on Moon surface Apollo 11", "Armstrong became the first human to walk on the Moon.", "Astronaut on Moon", fetch_json_fn=lambda *a, **k: {},
                                fetch_bytes_fn=raw or (lambda u, **k: jpeg(1920, 1440, 5 if u.endswith("a.jpg") else 6)), review=review, aspect="16:9", topic="Apollo 11: How Three Men Reached the Moon. The 1969 Apollo 11 mission.", **kw)
    return got, media_trace.end(bool(got and got.get("jpeg")))


def _second_choice_review(also):
    def review(group, *a, **k):
        group[0]["_verdict"] = {"fit": "illustrative", "kind": "photo"}
        for i in also:
            group[i]["_also"] = True
        return 0, "stand-in", 0.0, list(range(len(group)))
    return review


def test_3_a_spare_is_stored_beside_a_second_choice_when_it_is_a_genuine_picture_of_the_mission(monkeypatch):
    ai_knobs.set(ON)
    second = {**CAND, "id": "Apollo 11 lunar surface (AS11-40-5873).jpg", "alt": "Apollo 11 lunar surface (AS11-40-5873)", "full_url": "https://upload.wikimedia.org/b.jpg"}
    other = {**CAND, "id": "Moon rocks.jpg", "alt": "Moon rocks", "entity": "Moon", "full_url": "https://upload.wikimedia.org/c.jpg"}
    got, trace = _waterfall(monkeypatch, [CAND, second], _second_choice_review([1]))
    assert got["chosen"].endswith("5875).jpg") and trace["src"]["review"]["out"] == "picked_second"   # the beat's own picture is a second choice (as four of the five of the R464 video)
    assert got["spare"]["chosen"].endswith("5873).jpg") and got["spare"]["genuine"] is True and trace["src"]["spare"]["n"] == 1
    got, _ = _waterfall(monkeypatch, [CAND, other], _second_choice_review([1]))
    assert "spare" not in got   # its record does not name the mission: not beside a second choice
    got, _ = _waterfall(monkeypatch, [CAND, second], _second_choice_review([]))
    assert "spare" not in got   # the reviewer named nothing: nothing nobody reviewed is ever used
    got, _ = _waterfall(monkeypatch, [CAND, second], _second_choice_review([1]), raw=lambda u, **k: jpeg(1920, 1440, 5))
    assert "spare" not in got   # the same photograph again (the scan signature)
    got, _ = _waterfall(monkeypatch, [CAND, {**second, "width": 9000, "height": 900}], _second_choice_review([1]))
    assert "spare" not in got   # a strip
    got, _ = _waterfall(monkeypatch, [CAND, {**second, "id": "Apollo 13 lunar surface.jpg", "alt": "Apollo 13 lunar surface"}], _second_choice_review([1]))
    assert "spare" not in got   # another mission: the guard


def test_3_the_gallery_keeps_one_spare_of_its_shots(spared):
    plan, _ = spared
    m = media(plan, CREW)
    assert m["spare"]["chosen"] == "wikimedia:Neil Armstrong standing at Langley.jpg" and f"/assets/img_{CREW}g0x_" in m["spare"]["asset"] and all("spare" not in g for g in m["gallery"])
    assert media(plan, HOME)["spare"]["genuine"] is True and "genuine" not in m["spare"]   # "Neil Armstrong standing at Langley" names no mission: it would say "Illustrative image"
    assert media(plan, LAUNCH)["spare"]["genuine"] is True and media(plan, LAUNCH)["search"]["src"]["review"]["out"] == "picked_second"   # beside a second choice


def test_3_the_pacing_repair_fires_on_the_saved_pools(spared, fresh):
    plan, tl = spared
    st, live = R7.stats(tl), R7.stats(LIVE)
    assert (live["first_picture_s"], live["longest_gap_s"], live["picture_scenes"], live["repeats"]) == (7.0, 9.1, 6, {LM_FILE: 2})
    assert st["first_picture_s"] == 0.0 and st["longest_gap_s"] == 6.2 and st["picture_scenes"] == 7 and st["repeats"] == {}   # aims: first picture by 4 s, no stretch over 8 s, no repeat, more picture scenes
    files = sharp_files(tl)
    assert len(files) == len(set(files)) == 10 and st["sharp_s"] == 50.6
    assert tl["media_pacing"]["repaired"] == [S1, MOON, S3] and st["spares_shown"] == [S1, S3, MOON]
    s1, s3, moon = (by_id(tl)[x]["props"] for x in (S1, S3, MOON))
    assert s1["word"] == "650 million" and s1["word_at"] == "low" and s1["spare_of"] == LM and "pic_kind" not in s1         # the Earth over the lunar horizon: the spare whose record says most of "walk on the Moon"
    assert s3["word"] == "34.5 MN" and s3["spare_of"] == LAUNCH and "pic_kind" not in s3                                  # a launch-day picture under the thrust of the rocket
    assert moon["spare_of"] == HOME and lt(tl, MOON)["a"] == "Apollo 11 Command module Columbia" and "b" not in lt(tl, MOON)   # labelled by its OWN title: nothing is said that the record does not say
    assert media(plan, CREW)["spare"]["asset"] not in [s["props"].get("asset") for s in tl["scenes"]]   # the spare that only illustrates (Armstrong at Langley) was not needed: the genuine ones went first
    assert by_id(tl)[QUOTE]["type"] == "quote"   # its words are the scene: never converted
    plan0, tl0 = fresh
    st0 = R7.stats(tl0)
    assert all("spare" not in (b.get("media") or {}) for b in plan0["beats"]) and st0["first_picture_s"] == 7.0 and st0["longest_gap_s"] == 10.0 and st0["repeats"] == {}   # the reviewer named nothing: nothing is invented, and still no repeat


def test_3_a_genuine_spare_comes_before_one_that_only_illustrates_and_the_better_matching_record_first():
    beat = {"narration": "Then Armstrong became the first human to walk on the Moon.", "scene": {"type": "image", "props": {}}}
    earth = {"genuine": True, "ledger": {"title": "A view of the Earth over the lunar horizon", "entity": "Apollo 11 lunar surface"}}
    capsule = {"genuine": True, "ledger": {"title": "Apollo 11 Command module Columbia"}}
    langley = {"ledger": {"title": "Neil Armstrong standing at Langley"}}
    ranks = [q87.spare_rank(x, beat, {"title": "Armstrong became the first human to walk on the Moon"}) for x in (earth, capsule, langley)]
    assert ranks[0] < ranks[1] < ranks[2] and ranks[2][0] == 1


def test_3_the_reviewer_is_asked_for_pictures_as_good_as_its_choice():
    assert "fitting this moment as well as your choice does (exactly, when your choice is exact)" in stock.REVIEW_SYSTEM_V2 and q64.ALSO_RULE.strip() in stock.REVIEW_SYSTEM_V2


# ============================================================================= 4: the Moon walk without a picture is a clean text scene
def test_4_the_moon_walk_scene_is_a_whole_clause_over_a_backdrop_that_is_not_the_picture_before(saved, fresh):
    for tl in (saved, fresh[1]):
        moon, before = by_id(tl)[MOON], by_id(tl)[LM]
        assert moon["type"] == "title" and moon["props"]["title"] == "Armstrong became the first human to walk on the Moon" and moon["props"]["subtitle"] == ""
        bd = moon["props"]["backdrop"]
        assert bd["kind"] == "photo" and q51.ident(bd["asset"]) != q51.ident(before["props"]["asset"]) and "…" not in moon["props"]["title"]
        assert "lt" not in (moon["props"].get("overlay") or {})   # no label of a picture that is not there
    m = media(fresh[0], MOON)
    assert m["no_photo"] is True and m["search"]["src"]["review"]["out"] == "rejected_all"


@pytest.mark.parametrize("narration,want", [
    ("Then Armstrong became the first human to walk on the Moon, and Aldrin followed.", "Armstrong became the first human to walk on the Moon"),
    ("Kennedy's promise of a Moon landing by decade's end was kept.", "Kennedy's promise of a Moon landing by decade's end was kept"),
    ("And so the three men came home.", "The three men came home"),
    ("Paris is best on foot.", "Paris is best on foot"),
    ("", ""),
])
def test_4_card_line(narration, want):
    assert q87.card_line(narration) == want


def test_4_a_long_sentence_still_falls_back_to_the_short_card_text():
    long = "That rocket pushed with 34.5 meganewtons of thrust at liftoff and it was the second most powerful machine ever built to carry humans into space."
    from engine.plan import card_text
    assert q87.card_line(long) == card_text(long)


# ============================================================================= knob off
def test_knob_off_nothing_of_this_runs(monkeypatch):
    knobs = {k: v for k, v in FX["plan"]["ai"].items() if k != "sourcing_v2_on"}

    def boom(*a, **k):
        raise AssertionError("R487 code ran with the knob off")

    for name in ("supported_label", "no_repeat", "spare_candidates", "card_line", "missing_person", "spare_rank"):
        monkeypatch.setattr(q87, name, boom)
    tl = R7.timeline(copy.deepcopy(FX["plan"]), FX, knobs)
    assert lt(tl, LAUNCH)["a"] == "Saturn V launch" and lt(tl, KENNEDY)["a"] == "President Kennedy" and "media_pacing" not in tl   # the labels of before
    assert by_id(tl)[MOON]["type"] == "title" and by_id(tl)[MOON]["props"]["title"] == "Then Armstrong became the first human to walk…"
    plan = R7.Beats(FX, also=True).run(copy.deepcopy({**FX["plan"], "ai": knobs}))
    assert all("spare" not in (b.get("media") or {}) and "sig" not in (b.get("media") or {}) for b in plan["beats"])
    src = open(stock.__file__).read()
    for marker in ("q87.spare_candidates(", "q87.missing_person("):
        i = src.index(marker)
        assert 'ai_knobs.on("sourcing_v2_on")' in src[i - 900:i]
    assert q9.REUSE is False and beat_handler is not None
