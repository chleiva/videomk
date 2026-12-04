"""R451 (docs/QA_DEFECTS3_R451.md): the visible defects of the R449 live Apollo 11 QA video (173d98c2, docs/QA_VERIFY_R449.md, N1 to N6), replayed OFFLINE from what that run saved
(tests/fixtures/qa_r449/apollo_r449.json: its plan, its as-built timeline, the candidate pools its searches stored). No network, no model, no speech, no render service: USD 0.

The replay (scripts/qa_replay_r451.py) runs the REAL code: the timeline builder on the saved plan (on the code of R449 it reproduces the live timeline scene for scene), and the real beat step
(`beat_handler.make_photo` / `make_gallery`, the sourcing waterfall, the guard) fed from the saved pools. The reviewer is a stand-in that repeats what the live reviewer chose and said.
What the tests pin is what the CODE decides around it. The first test pins the live defect itself, so every other test is red on the code of R449 for the reason it names.
With the knobs off (`sourcing_v2_on`) nothing here runs: the last tests pin that."""
import copy
import inspect
import os
import sys

import pytest

from common import ai_knobs
from engine import backdrop_plan, media_trace, overlays, qa_defects_r440 as qd, qa_defects_r449 as q9, qa_defects_r451 as q51, scene_i18n, stock, text_contrast as tcn
from engine.handlers import timeline_handler
from engine.renderer import Renderer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_replay_r451 as R  # noqa: E402

FX = R.load()
LIVE = FX["timeline"]
S1, LAUNCH, GALLERY, LM, QUOTE, ALDRIN, FLOW, SPLASH, CLOSE = [b["id"] for b in FX["plan"]["beats"]]
CREW = "1515a9a5"   # the content hash of Commons "Apollo 11 Crew.jpg" as the live run stored it (four times)
TOPIC = FX["plan"]["title"] + ". " + FX["plan"]["description"]


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


@pytest.fixture(scope="module")
def fresh():
    """The beat step of THIS code on the saved pools (stand-in reviewer), and its timeline."""
    plan = R.Beats(FX).run()
    tl = R.timeline(plan, FX)
    ai_knobs.set({})
    return plan, tl


def by_id(tl):
    return {s["id"]: s for s in tl["scenes"]}


def sharp_files(tl):
    out = {}
    for i, sc in enumerate(tl["scenes"]):
        p = sc["props"]
        for a in ([p.get("asset")] if sc["type"] == "image" else list(p.get("assets") or []) if sc["type"] == "gallery" else []):
            if a:
                out.setdefault(q51.ident(a), []).append(i)
    return out


# ============================================================================= the live defect, as saved
def test_the_saved_live_timeline_shows_the_defects_n1_n2_n3():
    st = R.stats(LIVE)
    assert st["repeats"] == {CREW: 4} and st["top_file_first_20s"] == 14.5 and st["backdrop_after_sharp"] == [QUOTE]   # N1: the crew portrait 4 times sharp, 14.5 s of the first 20, then blurred behind the quote
    s1 = by_id(LIVE)[S1]
    assert s1["props"]["pic_kind"] == "illustrative" and s1["props"]["word"] == "650 million" and "overlay" not in s1["props"]   # N2: only an illustration, and no notice; N3: nothing says where the number may not go
    assert [(by_id(LIVE)[i]["props"]["overlay"]["lt"]["a"], by_id(LIVE)[i]["props"]["overlay"]["lt"].get("b")) for i in (LAUNCH, LM, SPLASH)] == [
        ("Saturn V liftoff", "Illustrative image"), ("Lunar module Eagle", "Illustrative image"), ("Apollo 11 splashdown", "Illustrative image")]   # N4 and N5


# ============================================================================= N1: one sharp use per file
def test_n1_the_saved_plan_through_this_timeline_shows_no_file_twice():
    tl = R.timeline(copy.deepcopy(FX["plan"]), FX)
    assert all(len(v) == 1 for v in sharp_files(tl).values()), sharp_files(tl)
    rec = tl["media_dedupe"]
    assert rec["dropped"] == 3 and {d["file"] for d in rec["at"]} == {CREW}
    sc = by_id(tl)
    g = sc[GALLERY]   # the gallery of three copies is ONE picture of the crew, under its own words (it is the exact picture there)
    assert g["type"] == "image" and q51.file_id(g["props"]["asset"]) == CREW and g["props"]["alt"] == "Armstrong, Aldrin and Collins, 1969"
    s1 = sc[S1]       # the opening, where the portrait only illustrated "astronaut on lunar surface", is a calm text scene: never a neighbour's picture again
    assert s1["type"] == "title" and "650 million" in s1["props"]["title"] and s1["props"]["backdrop"]["kind"] in ("photo", "loop", "gradient")
    assert tl["media_contract"]["actions"] == [{"id": S1, "from": "image", "a": "backdrop"}]
    assert R.stats(tl)["top_file_first_20s"] <= 7.2    # was 14.5 s of the first 20.3 s
    assert [(s["id"], round(s["start"], 1), round(s["duration"], 1)) for s in tl["scenes"]] == [(s["id"], round(s["start"], 1), round(s["duration"], 1)) for s in LIVE["scenes"]]   # the narration and the timing are untouched


def test_n1_a_file_shown_sharp_is_not_the_blurred_backdrop_of_the_next_two_scenes(fresh):
    for tl in (R.timeline(copy.deepcopy(FX["plan"]), FX), fresh[1]):
        assert R.stats(tl)["backdrop_after_sharp"] == []
        bd = by_id(tl)[QUOTE]["props"]["backdrop"]
        assert bd.get("kind") != "photo" or q51.ident(bd["asset"]) not in {f for f, at in sharp_files(tl).items() if any(0 < 4 - k <= 2 for k in at)}


def test_n1_backdrop_rule_alone_a_picture_two_scenes_back_is_not_blurred_but_three_back_is():
    plan = {"visual_style": "documentary", "look": {"applied": "real"}, "beats": [{"id": f"b{i}"} for i in range(5)]}
    assert backdrop_plan.applies(plan)

    def img(i, h):
        return {"id": f"b{i}", "type": "image", "duration": 5.0, "start": 5.0 * i, "props": {"asset": f"v/assets/img_b{i}_{h * 8}.jpg"}}

    def other(i, typ="diagram"):
        return {"id": f"b{i}", "type": typ, "duration": 5.0, "start": 5.0 * i, "props": {"title": "t"}}

    near = [other(0), img(1, "c"), img(2, "d"), other(3, "title"), img(4, "e")]   # the title's neighbours are out (next to it); picture c was sharp TWO scenes before it
    far = [img(0, "c"), other(1), img(2, "d"), other(3, "title"), img(4, "e")]    # the same, picture c THREE scenes before
    backdrop_plan.assign(near, plan, all_text=True, spread=True)
    backdrop_plan.assign(far, plan, all_text=True, spread=True)
    assert near[3]["props"]["backdrop"]["kind"] != "photo"                         # R449 code: the blur of picture c
    assert far[3]["props"]["backdrop"] == {"kind": "photo", "asset": "v/assets/img_b0_cccccccc.jpg", "x": 1}
    twice = [img(0, "c"), other(1), other(2), other(3, "title"), img(4, "e"), img(5, "f")]
    twice[2] = {**img(2, "c"), "id": "b2"}                                         # the SAME file under a second key, one scene before the title: its first use three scenes back does not make it free
    backdrop_plan.assign(twice, {**plan, "beats": [{"id": f"b{i}"} for i in range(6)]}, all_text=True, spread=True)
    assert twice[3]["props"]["backdrop"].get("asset") not in ("v/assets/img_b0_cccccccc.jpg", "v/assets/img_b2_cccccccc.jpg")


def test_n1_the_gallery_of_the_live_pools_shows_no_file_twice_and_each_astronaut_by_name():
    lv = R.Beats(FX)
    m = lv.beat(copy.deepcopy(FX["plan"]), GALLERY)
    chosen = [g["chosen"] for g in m["gallery"]]
    assert len(chosen) == len(set(chosen)) and len({q51.file_id(g["asset"]) for g in m["gallery"]}) == len(chosen)   # live: the crew portrait three times
    assert "Neil Armstrong" in chosen[0] and "Aldrin" in chosen[1]
    assert chosen.count("wikimedia:Apollo 11 Crew.jpg") <= 1          # only the group portrait exists for Collins in the pool: it is used once
    first = {slot: keys for slot, keys in lv.shown}
    assert "Neil Armstrong" in first[GALLERY + "g0"][0] and "Aldrin" in first[GALLERY + "g1"][0]   # what the REVIEWER is shown first: the pictures that name the shot's person, not the portrait that led every shot
    assert first[GALLERY + "g2"][0] == "wikimedia:Apollo 11 Crew.jpg"                               # nothing in the pool names Collins: the group portrait leads, as before
    assert m["search"]["src"]["own_first"]["n"] >= 2


def test_n1_dedupe_shots_and_names_subject_units():
    shots = [{"chosen": "wikimedia:A.jpg", "asset": "x/assets/img_b1g0_aaaaaaaa.jpg"}, {"chosen": "wikimedia:A.jpg", "asset": "x/assets/img_b1g1_aaaaaaaa.jpg"},
             {"chosen": "nasa:1", "asset": "x/assets/img_b1g2_aaaaaaaa.jpg"}, {"chosen": "nasa:2", "asset": "x/assets/img_b1g3_bbbbbbbb.jpg"}]
    assert [g["chosen"] for g in q51.dedupe_shots(shots)] == ["wikimedia:A.jpg", "nasa:2"]   # the same candidate, or the same bytes under another name
    assert q51.file_id("generation/v2/v/assets/img_f94fe563g0_1515a9a5.jpg") == "1515a9a5" and q51.file_id("users/u/photo.jpg") == "" and q51.ident("users/u/photo.jpg") == "users/u/photo.jpg"
    assert q51.names_subject(["Neil Armstrong"], "Neil Armstrong standing at Langley") and q51.names_subject(["Buzz Aldrin"], "Apollo 11 Aldrin in White Room")
    assert not q51.names_subject(["Michael Collins"], "Apollo 11 Crew") and not q51.names_subject(["Saturn V"], "Apollo V rocket")   # a last word of fewer than five letters proves nothing


def test_n1_the_whole_video_from_the_saved_pools_shows_every_file_once(fresh):
    plan, tl = fresh
    st = R.stats(tl)
    assert st["repeats"] == {} and st["picture_scenes"] == 6 and st["sharp_s"] == 39.9 and st["longest_gap_s"] == 8.4   # nothing is lost: the density and the pacing of the live video
    assert st["top_file_first_20s"] <= 7.5 and st["files"] == 7                                                         # 7 different pictures (live: 5), the crew portrait once (live: 14.5 s of the first 20)
    g = by_id(tl)[GALLERY]
    assert g["type"] == "gallery" and len(g["props"]["assets"]) == 2      # Armstrong, Aldrin; the group portrait stays with the opening scene, which has nothing else
    assert tl["media_dedupe"]["at"] == [{"id": GALLERY, "file": q51.file_id(by_id(tl)[S1]["props"]["asset"]), "shot": 2}]
    assert by_id(tl)[S1]["type"] == "image"


def test_n1_the_persons_own_photos_and_unhashed_keys_are_never_deduped():
    plan = {"beats": [{"id": "a", "scene": {"type": "image", "props": {"photo": "p1"}}}, {"id": "b", "scene": {"type": "image", "props": {"photo": "p1"}}},
                      {"id": "c", "scene": {"type": "image", "props": {}}}, {"id": "d", "scene": {"type": "image", "props": {}}}]}
    infos = [{"asset": "v/assets/img_a_aaaaaaaa.jpg"}, {"asset": "v/assets/img_b_aaaaaaaa.jpg"}, {"asset": "lib/picture.jpg"}, {"asset": "lib/picture.jpg"}]
    out, rec = q51.dedupe_infos(plan, infos)
    assert rec == {"dropped": 0} and [x["asset"] for x in out] == [x["asset"] for x in infos]


def test_n1_an_exact_picture_keeps_the_file_before_an_illustration_and_the_loser_is_never_merged():
    plan = {"beats": [{"id": "a", "scene": {"type": "image", "props": {}}}, {"id": "b", "scene": {"type": "image", "props": {}}}]}
    infos = [{"asset": "v/assets/img_a_aaaaaaaa.jpg", "pic_kind": "illustrative", "credit": "c"}, {"asset": "v/assets/img_b_aaaaaaaa.jpg", "credit": "c"}]
    out, rec = q51.dedupe_infos(plan, infos)
    assert out[0]["asset"] is None and out[0]["no_repeat"] is True and "pic_kind" not in out[0] and out[1]["asset"] and rec["at"] == [{"id": "a", "file": "aaaaaaaa"}]
    assert infos[0]["asset"]   # the caller's media are not changed


def test_n1_a_picture_a_person_chose_in_the_editor_is_never_taken_away():
    plan = {"beats": [{"id": "a", "scene": {"type": "image", "props": {}}}, {"id": "b", "pick": "wikimedia:A.jpg", "scene": {"type": "image", "props": {}}}, {"id": "c", "pick": "wikimedia:A.jpg", "scene": {"type": "image", "props": {}}}]}
    infos = [{"asset": f"v/assets/img_{k}_aaaaaaaa.jpg"} for k in "abc"]
    out, rec = q51.dedupe_infos(plan, infos)
    assert [bool(x["asset"]) for x in out] == [False, True, True] and rec["dropped"] == 1   # the automatic copy goes, both chosen ones stay


# ============================================================================= N2: the notice on a picture under a big number
def test_n2_a_stat_over_an_illustrative_picture_says_illustrative_image(fresh):
    plan = copy.deepcopy(fresh[0])
    plan["beats"][0]["media"]["pic_kind"] = "illustrative"   # the live verdict on the opening picture
    tl = R.timeline(plan, FX)
    lt = by_id(tl)[S1]["props"]["overlay"]["lt"]
    assert lt["a"] == "Illustrative image" and lt["sm"] is True and "b" not in lt
    assert "overlay" not in by_id(fresh[1])[S1]["props"]     # the same scene without that verdict: no notice (N4)


@pytest.mark.parametrize("lang,i18n,text", [("nl", True, "Illustratieve afbeelding"), ("pl", True, "Zdjęcie poglądowe"), ("fi", True, "Kuvituskuva"), ("de", True, "Symbolbild"), ("de", False, "Symbolbild"),
                                            ("nl", False, "Illustrative image"), ("es-MX", True, "Imagen ilustrativa"), ("ja", True, "Illustrative image")])
def test_n2_the_notice_is_in_the_videos_language_through_scene_i18n(lang, i18n, text):
    assert q51.notice(lang, i18n) == text


def test_n2_the_words_of_r440_and_of_scene_i18n_are_the_same_words():
    for lang, text in qd.ILLUSTRATIVE.items():
        assert scene_i18n.text("illustrative", lang) == text
    assert set(scene_i18n.WORDS["illustrative"]) == set(scene_i18n.LANGS)


def test_n2_the_small_notice_is_a_slim_strap_in_the_second_lines_type_and_it_is_drawn(fresh):
    import numpy as np
    from PIL import Image
    from engine.frame import Frame
    fr = Frame.parse("16:9", "1080p")
    mb = lambda t, z: len(t) * z * 0.55   # noqa: E731
    small = overlays.layout_lower_third(mb, mb, fr, True, "Illustrative image", "", "strap", small=True)
    big = overlays.layout_lower_third(mb, mb, fr, True, "Illustrative image", "", "strap")
    assert small["small"] is True and "small" not in big and small["l1"][1] < 0.7 * big["l1"][1] and (small["rect"][3] - small["rect"][1]) < 0.7 * (big["rect"][3] - big["rect"][1])
    assert small["rect"][0] == big["rect"][0] and small["rect"][3] == big["rect"][3]   # the same corner as every lower third
    plan = copy.deepcopy(fresh[0])
    plan["beats"][0]["media"]["pic_kind"] = "illustrative"
    tl = R.timeline(plan, FX)
    sc = by_id(tl)[S1]
    tl2 = copy.deepcopy(tl)
    by_id(tl2)[S1]["props"].pop("overlay")
    flat = lambda k: Image.new("RGB", (1920, 1080), (60, 60, 70))   # noqa: E731
    a, b = (Renderer(t, image_loader=flat, clip_loader=lambda k: None).frame_at(sc["start"] + 3.0) for t in (tl, tl2))
    x0, y0, x1, y1 = (int(v) for v in small["rect"])
    d = np.abs(np.asarray(a.convert("L"), dtype=np.int16) - np.asarray(b.convert("L"), dtype=np.int16))
    assert d[y0:y1, x0:x0 + 200].max() > 60, "the notice is not on the frame"


# ============================================================================= N3: the number is not drawn across the faces
def _word_box(tl, sid, loader):
    """Where the big word is drawn: the rows and columns that differ between the frame with the word and the same frame without it (above the caption band)."""
    import numpy as np
    sc = by_id(tl)[sid]
    a = Renderer(tl, image_loader=loader, clip_loader=lambda k: None).frame_at(sc["start"] + 3.0)
    tl2 = copy.deepcopy(tl)
    by_id(tl2)[sid]["props"].pop("word")
    b = Renderer(tl2, image_loader=loader, clip_loader=lambda k: None).frame_at(sc["start"] + 3.0)
    d = np.abs(np.asarray(a.convert("L"), dtype=np.int16) - np.asarray(b.convert("L"), dtype=np.int16)) > 60
    ys, xs = np.where(d)
    return int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())


def _flat(_key):
    from PIL import Image
    return Image.new("RGB", (1920, 1080), (60, 64, 72))


def test_n3_the_number_over_a_picture_of_people_sits_in_the_lower_band(fresh):
    plan, tl = fresh
    s1 = by_id(tl)[S1]
    assert s1["props"]["word"] == "650 million" and s1["props"]["word_at"] == "low"   # the picture's own title says "Crew"
    top, bottom, left, right = _word_box(tl, S1, _flat)
    assert top >= 0.50 * 1080, (top, bottom)          # live: the number sat across the top of the frame, on Michael Collins's face (rows 60 to 190 of 1080)
    assert bottom <= 0.86 * 1080                      # above the caption band


def test_n3_live_placement_was_the_upper_band_and_other_pictures_keep_their_place(fresh):
    plan = copy.deepcopy(fresh[0])
    tl = R.timeline(plan, FX)
    by_id(tl)[S1]["props"].pop("word_at")             # what the code of R449 drew: the calmest band of the picture, wherever the faces are
    top, bottom, _l, _r = _word_box(tl, S1, _flat)
    assert top < 0.50 * 1080                          # on a flat picture: the rule's centre
    assert not q51.people_picture("Saturn V 9", "The Apollo 11 Saturn V moves down the crawlerway", "Saturn V liftoff", "Saturn V rocket liftoff flames")
    assert q51.people_picture("Apollo 11 Crew") and q51.people_picture("", "", "Astronaut on the Moon, 1969") and q51.people_picture("Kennedy Giving Historic Speech to Congress")


def test_n3_the_low_word_clears_the_notice_sideways_and_never_climbs_to_the_faces():
    class Fr:
        W, H = 1920.0, 1080.0
    box = (96.0, 60.0, 1824.0, 880.0)
    cx, y = tcn.low_place(Fr, box, 960.0, 1150.0, 250.0, [], 600.0)
    assert (cx, y) == (960.0, 880.0 - 24.0 - 125.0)
    note = (96.0, 800.0, 400.0, 850.0)                                   # the small notice, bottom left
    cx2, y2 = tcn.low_place(Fr, box, 960.0, 1150.0, 250.0, [note], 600.0)
    assert y2 == y and 0 < cx2 - 960.0 <= 0.12 * 1920 and cx2 - 575.0 >= note[2] + 12.0
    wide = (96.0, 800.0, 1400.0, 850.0)                                  # a full lower third cannot be cleared sideways: the word moves up, not above the floor
    cx3, y3 = tcn.low_place(Fr, box, 960.0, 1150.0, 250.0, [wide], 600.0)
    assert cx3 == 960.0 and 600.0 <= y3 < y


# ============================================================================= N4: genuine pictures of the mission carry no notice
def test_n4_second_choices_that_are_the_missions_own_pictures_carry_no_notice(fresh):
    plan, tl = fresh
    media = {b["id"]: b["media"] for b in plan["beats"]}
    for bid, file in ((LAUNCH, "wikimedia:Saturn V 9.jpg"), (LM, "wikimedia:Final checkout of Apollo 11 Lunar Module (48275159806).jpg"), (SPLASH, "nasa:6900604"), (S1, "wikimedia:Apollo 11 Crew.jpg")):
        m = media[bid]
        assert m["chosen"] == file and "pic_kind" not in m, bid                    # the same pictures as live, where each was marked `illustrative`
        assert m["search"]["src"]["review"]["out"] == "picked_second" and m["search"]["src"]["review"]["kind"] == "same_mission"   # still a second choice (the exact moment was looked for first), and the trace says why it carries no notice
    assert R.stats(tl)["notices"] == 0 and R.stats(LIVE)["notices"] == 3
    assert "pic_kind" not in by_id(tl)[LM]["props"] and by_id(tl)[LM]["props"]["overlay"]["lt"] == {"v": "strap", "a": "Lunar module", "t0": 0.7}   # (R487: the record says "Lunar Module", not "Eagle")


def test_n4_a_second_choice_whose_record_does_not_name_the_mission_stays_illustrative():
    fx = copy.deepcopy(FX)
    for c in fx["pools"][LAUNCH]["candidates"]:
        if c["id"] == "Saturn V 9.jpg":
            c.pop("desc")   # the file's title alone ("Saturn V 9", found for the article "Saturn V") says nothing of Apollo 11
    m = R.Beats(fx).beat(copy.deepcopy(fx["plan"]), LAUNCH)
    assert m["chosen"] == "wikimedia:Saturn V 9.jpg" and m["pic_kind"] == "illustrative" and m["search"]["src"]["review"]["kind"] == "illustrative"


def test_n4_confirmed_units():
    anc = q9.anchor(TOPIC)
    assert anc["name"] == "Apollo 11"
    assert q51.confirmed(anc, "Final checkout of Apollo 11 Lunar Module (48275159806)") and q51.confirmed(anc, "Saturn Apollo Program 6900604 Apollo 11 Pacific Ocean splashdown") and q51.confirmed(anc, "AS11-40-5903")
    assert not q51.confirmed(anc, "Saturn V 9 Saturn V") and not q51.confirmed(anc, "Saturn Apollo Program") and not q51.confirmed(anc, "Apollo 13 crew") and not q51.confirmed({}, "Apollo 11")


def test_n4_a_picture_the_guard_flags_is_never_genuine(monkeypatch):
    """A soft flag (another programme than the beat names) stays what R449 made it: the last resort, marked, with the guard's reason."""
    ai_knobs.set(FX["plan"]["ai"])
    cand = {"provider": "wikimedia", "id": "Skylab launch.jpg", "alt": "Skylab launch on a Saturn V", "width": 3000, "height": 2000, "creator": "NASA", "license": "Public domain", "rank": "A", "entity": "Apollo 11 liftoff",
            "full_url": "https://upload.wikimedia.org/x.jpg", "landing_url": "https://commons.wikimedia.org/wiki/File:x.jpg", "mission": True}
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [dict(cand)])
    for name in ("_archive_group", "_related_group", "openverse_search", "unsplash_search"):
        monkeypatch.setattr(stock, name, lambda *a, **k: [])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)

    def review(group, narration, alt, query, **kw):
        group[0]["_verdict"] = {"fit": "illustrative", "kind": "photo"}
        return 0, "stand-in", 0.0, [0]
    out = stock.scout_waterfall("Saturn V rocket liftoff flames", "On July 16, a Saturn V rocket left Kennedy Space Center.", "Saturn V liftoff", review=review, fetch_bytes_fn=lambda u, **k: R.jpeg_for(u), aspect="16:9", topic=TOPIC)
    assert out["pic_kind"] == "illustrative"


# ============================================================================= N5: the label says what the photograph shows
def test_n5_liftoff_over_the_rollout_photograph_is_rollout_1969(fresh):
    plan, tl = fresh
    m = next(b["media"] for b in plan["beats"] if b["id"] == LAUNCH)
    assert m["caption"].startswith("The Apollo 11 Saturn V moves down the crawlerway")
    sc = by_id(tl)[LAUNCH]
    assert sc["props"]["pic_caption"] == m["caption"] and sc["props"]["overlay"]["lt"]["a"] == "Saturn V rollout, 1969"   # live: "Saturn V liftoff"
    assert by_id(tl)[ALDRIN]["props"]["overlay"]["lt"]["a"] == "Buzz Aldrin"                        # a label that claims no launch is not touched by N5 (R487: the record names Aldrin, not Tranquility Base or the year)


@pytest.mark.parametrize("label,file_text,want", [
    ("Saturn V liftoff", "Saturn V 9. The Apollo 11 Saturn V moves down the crawlerway toward pad 39-A, 20 May 1969.", "Saturn V rollout, 1969"),
    ("Saturn V launch", "The Apollo 11 Saturn V rolls out of the Vehicle Assembly Building on its way to Launch Complex 39A", "Saturn V rollout"),
    ("Launch of Apollo 11", "Final checkout of the Apollo 11 space vehicle at the launch pad", "Checkout of Apollo 11"),
    ("Saturn V liftoff", "The S-IC first stage is mated in the Vehicle Assembly Building", "Saturn V assembly"),
    ("Saturn V liftoff", "The Apollo 11 Saturn V lifts off from Launch Complex 39A, July 16, 1969", ""),     # the file says launch: the label stands
    ("Saturn V liftoff", "Apollo 11 launches after its rollout in May", ""),
    ("Saturn V liftoff", "Saturn V 9", ""),                                                                 # the file says nothing: the label stands
    ("Lunar module Eagle", "Final checkout of Apollo 11 Lunar Module", ""),                                 # the label claims no launch
    ("", "rollout", ""),
])
def test_n5_stage_label_table(label, file_text, want):
    assert q51.stage_label(label, file_text) == want


def test_n5_the_timeline_handler_sets_the_knobs_before_it_reads_the_beats_media():
    """The photograph's own title and caption reach the label only when the knob is read AFTER it is set: the handler read the beats' media first, so no live video ever carried `pic_meta` (the saved live timeline has none)."""
    assert not any("pic_meta" in s["props"] for s in LIVE["scenes"])
    src = inspect.getsource(timeline_handler.handler)
    assert 0 < src.index('ai_knobs.set(plan.get("ai"))') < src.index("infos = beat_info_from_plan(plan)")


# ============================================================================= N6: the guard does not read id numbers as years
@pytest.mark.parametrize("text,years", [
    ("54d0001c-1105-494e-aa13-0e45bbc2444f", set()),                      # live: "year:1105 vs 1969" (an Openverse id)
    ("The Apollo 11 Prime Crew - GPN-2000-001164.jpg", set()),            # live: "year:2000 vs 1969" (a NASA Great Images id)
    ("Kennedy Giving Historic Speech to Congress - GPN-2000-001658", set()),
    ("IMG_2019_0001", set()), ("2000px-Flag.png", set()), ("c1105", set()), ("AST-11-673", set()), ("(48275159806)", set()), ("KLS01_0245", set()),
    ("July 1969", {1969}), ("1969-07-24", {1969}), ("24/07/1969", {1969}), ("recovery by HS-6 Sea King in 1975.jpg", {1975}), ("the 1960s", {1960}), ("mid-1969", {1969}),
    ("April 2006 (136621216)", {2006}), ("1961–1963", {1961, 1963}), ("20 May 1969.", {1969}), ("Sputnik 1957", {1957}),
    ("KSC-69PC-377", {1969}), ("S73-25654", {1973}), ("KSC-20190716-PH_KLS01_0245", {2019}),   # the id forms that DO carry the year (R440, R449) still do
])
def test_n6_years_are_read_from_prose_dates_and_known_id_forms_only(text, years):
    assert qd.years_of(text) == years


def test_n6_the_live_refusals_for_a_year_are_gone_and_real_ones_stay(fresh):
    beat = "Saturn V rocket liftoff flames Saturn V liftoff, Kennedy Space Center, 1969 On July 16, a Saturn V rocket left Kennedy Space Center."
    assert qd.mismatch(beat, "Apollo 11 Saturn V F-1 Engine Injector Plate (52742983218) 54d0001c-1105-494e-aa13-0e45bbc2444f", TOPIC) == ""       # live: refused, year:1105 vs 1969
    assert qd.mismatch("Neil Armstrong astronaut portrait", "The Apollo 11 Prime Crew - GPN-2000-001164 The Apollo 11 Prime Crew - GPN-2000-001164.jpg", TOPIC) == ""   # live: refused, year:2000 vs 1969
    assert qd.mismatch("Kennedy addressing Congress 1961", "Kennedy Giving Historic Speech to Congress - GPN-2000-001658", "") == ""               # the photograph the Kennedy beat needs was refused the same way
    assert qd.mismatch(beat, "Apollo 11 logo at Kennedy Space Center, April 2006 (136621216)", TOPIC) == "year:2006 vs 1969"
    assert qd.mismatch(beat, "Skylab S73-25654", TOPIC) == "mission:skylab"
    assert qd.mismatch("the coronation of 1066", "A photograph of the abbey 1066", "") == ""                                                       # a year before photography is not a photograph's year
    plan, _tl = fresh
    why = [str((b["media"].get("search") or {}).get("src", {}).get("guard", {}).get("why") or "") for b in plan["beats"]]
    assert not any(w.startswith(("year:1105", "year:2000")) for w in why) and "year:2006 vs 1969" in why
    live_why = [str((b["media"].get("search") or {}).get("src", {}).get("guard", {}).get("why") or "") for b in FX["plan"]["beats"]]
    assert "year:1105 vs 1969" in live_why and "year:2000 vs 1969" in live_why


# ============================================================================= the knobs off: what it was
def test_with_the_knob_off_the_saved_plan_is_the_live_shape_repeats_and_all():
    plan = copy.deepcopy(FX["plan"])
    knobs = {**plan["ai"], "sourcing_v2_on": False}
    tl = R.timeline(plan, FX, knobs=knobs)
    assert "media_dedupe" not in tl and R.stats(tl)["repeats"] == {CREW: 4}
    s1 = by_id(tl)[S1]
    assert s1["type"] == "image" and "word_at" not in s1["props"] and "pic_caption" not in s1["props"] and "overlay" not in s1["props"]
    assert by_id(tl)[GALLERY]["type"] == "gallery" and len(by_id(tl)[GALLERY]["props"]["assets"]) == 3


def test_with_the_knob_off_the_gallery_of_the_beat_step_is_not_deduped_and_nothing_is_reordered(monkeypatch):
    shots = [{"asset": "v/assets/img_xg0_aaaaaaaa.jpg", "credit": "c", "ledger": {}, "chosen": "wikimedia:A.jpg", "query": "q"}] * 2
    from engine.handlers import beat_handler
    seen = []
    monkeypatch.setattr(beat_handler, "make_photo", lambda plan, still, vid, cf: seen.append(still) or dict(shots[0]))
    beat = {"id": "x", "narration": "n", "scene": {"type": "gallery", "props": {"image_queries": ["a b", "c d"]}}}
    ai_knobs.set({})
    assert len(beat_handler.make_gallery({}, beat, "v", "cost_usd")["gallery"]) == 2
    ai_knobs.set({"sourcing_v2_on": True})
    assert len(beat_handler.make_gallery({}, beat, "v", "cost_usd")["gallery"]) == 1


def test_a_timeline_without_a_repeat_or_a_number_is_unchanged_by_r451(fresh):
    """Nothing is written when there is nothing to do: no `media_dedupe`, no `word_at`, no caption."""
    plan = copy.deepcopy(FX["plan"])
    plan["beats"] = [b for b in plan["beats"] if b["id"] in (LAUNCH, LM, QUOTE, ALDRIN)]
    fx = {**FX, "timeline": {**LIVE, "scenes": [s for s in LIVE["scenes"] if s["id"] in (LAUNCH, LM, QUOTE, ALDRIN)]}}
    tl = R.timeline(plan, fx)
    assert "media_dedupe" not in tl and not any(k in s["props"] for s in tl["scenes"] for k in ("word_at", "pic_caption"))
    assert [s["props"]["overlay"]["lt"]["a"] for s in tl["scenes"] if "lt" in (s["props"].get("overlay") or {})][0] == "Saturn V liftoff"   # no caption in the saved plan: the label stands
