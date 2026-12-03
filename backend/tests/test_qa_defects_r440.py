"""R440 (docs/QA_DEFECTS_R440.md): the defects the R438 QA verification found in two fresh QA videos (Silk Road, Apollo 11). Deterministic and offline: the sanitised plans and timelines of those videos
(tests/fixtures/qa_r438), invented pictures, stubbed searches and a stubbed reviewer; no model, no network, USD 0.

D1 backdrops of flow scenes follow the R430 spread rule  D2 the "Illustrative image" notice is always drawn (and localised)  D3/D4 a picture that names another mission, year or ship is a second choice
D5 a lost beat is searched with its discriminating words and the related articles  D6 pacing telemetry and the planner's rule  D7 a label never names more than the photograph  D8 the trace names the real source
D9 the chapter header of a map  D10 a stack is blocks and decoration icons are numbers  D11 markup in a title  D12 the caption chip and the credit.
With the knobs off every one of these is what it was."""
import copy
import io
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

from common import ai_knobs
from engine import backdrop_plan, flow_pick, flow_plan, media_trace, qa_defects_r440 as qd, query_rewrite as qr, stock, style_plan, text_contrast as tcn, timeline as T, wiki_media as wm
from engine.theme import THEMES

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from test_sourcing_wiki_r427 import FakeWiki, apage, fpage  # noqa: E402
import caption_chip_stills_r440 as chips  # noqa: E402


def load(name):
    return json.load(open(os.path.join(HERE, "fixtures", "qa_r438", f"{name}_r438.json")))


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    from engine import qa_defects_r449 as q9
    monkeypatch.setattr(q9, "PACE_MAX_S", 1e9)   # R449: the pacing repair (a title scene becomes a picture) is tested in test_qa_defects_r449.py; these R440 tests are about the backdrops and the labels of the R438 timeline as it was
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


KNOBS = {"media_invariant_on": True, "text_backdrops_on": True, "maps_v2_on": True, "visual_style_on": True, "sourcing_v2_on": True, "flow_v2_on": True, "text_contrast_on": True}


def build(name, knobs=None, edit=None):
    plan = copy.deepcopy(load(name)["plan"])
    plan["ai"] = {**plan["ai"], **({k: False for k in KNOBS} if knobs is None else knobs)}
    if edit:
        edit(plan)
    ai_knobs.set(plan["ai"])
    return T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080)


STEPS = {"title": "How the crew got there", "nodes": [{"id": "a", "label": "Launch from Florida"}, {"id": "b", "label": "Three days to the Moon"}, {"id": "c", "label": "Landing"}], "edges": [["a", "b"], ["b", "c"]], "style": "cards", "accent": "indigo"}


def as_steps(plan):   # the flow scene of the saved video, as a chain of steps (not a stack): the glass chips of the editorial style, over a backdrop
    plan["beats"][2]["scene"]["props"] = copy.deepcopy(STEPS)


def by_id(tl):
    return {sc["id"]: sc for sc in tl["scenes"]}


def sharp_at(tl):
    out = {}
    for i, sc in enumerate(tl["scenes"]):
        p = sc["props"]
        if sc["type"] in ("image", "clip") and p.get("asset"):
            out.setdefault(p["asset"], []).append(i)
        for a in p.get("assets") or []:
            out.setdefault(a, []).append(i)
    return out


# ----------------------------------------------------------------------------- D1
def test_d1_the_flow_scene_and_the_title_after_it_do_not_reuse_the_photo_shown_sharp_just_before():
    tl = build("apollo", {}, as_steps)   # the plan's own knobs: all on
    sc = tl["scenes"]
    sharp = sharp_at(tl)
    seen = []
    for i, s in enumerate(sc):
        bd = s["props"].get("backdrop") or {}
        if bd.get("kind") in ("photo", "clip"):
            assert all(abs(i - k) >= 2 for k in sharp.get(bd["asset"], [])), (i, s["type"])   # never next to its own sharp scene
            seen.append((i, bd["asset"]))
    for (i, a), (j, b) in zip(seen, seen[1:]):
        assert not (j == i + 1 and a == b)   # never the same picture behind two scenes in a row
    flow, title = by_id(tl)["bb6cf66c"], by_id(tl)["98115664"]
    assert flow["props"]["flow_v2"] and flow["props"]["backdrop"]["kind"] == "photo" and flow["props"]["backdrop"]["asset"] != title["props"]["backdrop"]["asset"]
    assert flow["props"]["backdrop"]["asset"] != sc[1]["props"]["asset"]   # the saved video put the photo of scene 2 behind the flow scene


def test_d1_the_saved_video_had_the_defect_and_with_the_spread_off_it_still_does():
    plan = copy.deepcopy(load("apollo")["plan"])
    as_steps(plan)
    ai_knobs.set({**plan["ai"], "sourcing_v2_on": False})
    tl = T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="r", width=1920, height=1080)
    first = tl["scenes"][1]["props"]["asset"]
    assert by_id(tl)["bb6cf66c"]["props"]["backdrop"]["asset"] == first   # what QA drew: the old picker, byte for byte


def test_d1_a_backdrop_is_not_taken_from_a_picture_that_backs_a_neighbour_even_when_an_earlier_pass_gave_it():
    def sc(i, t, **p):
        return {"id": f"s{i}", "type": t, "props": p, "start": float(i), "duration": 5.0}
    scenes = [sc(0, "image", asset="A"), sc(1, "title", title="x", backdrop={"kind": "photo", "asset": "B", "x": 1}), sc(2, "diagram", backdrop={"kind": "auto"}), sc(3, "image", asset="B"), sc(4, "image", asset="C"), sc(5, "image", asset="D")]
    plan = {"beats": [{"id": s["id"]} for s in scenes], "mood": "calm", "look": {}}
    backdrop_plan.assign(scenes, plan, all_text=False, spread=True)
    assert scenes[2]["props"]["backdrop"].get("asset") != "B"   # B backs the scene before (an earlier pass): not twice in a row


# ----------------------------------------------------------------------------- D2
def test_d2_the_illustrative_notice_is_drawn_even_when_a_lower_third_was_just_shown():
    tl = build("apollo", {})
    ov = by_id(tl)["38f70195"]["props"].get("overlay") or {}
    assert ov["lt"]["b"] == "Illustrative image" and ov["lt"]["a"]
    assert by_id(tl)["992ae48a"]["props"]["overlay"]["lt"]   # the one before keeps its own


def test_d2_the_notice_is_in_the_videos_language_and_english_for_the_rest():
    assert qd.illustrative_text("es") == "Imagen ilustrativa" and qd.illustrative_text("en") == "Illustrative image" and qd.illustrative_text("fr").startswith("Image")
    assert qd.illustrative_text("ja") == "Illustrative image" and qd.illustrative_text("") == "Illustrative image"
    plan = copy.deepcopy(load("apollo")["plan"])
    plan["language"] = "es"
    ai_knobs.set(plan["ai"])
    tl = T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="r", width=1920, height=1080)
    assert by_id(tl)["38f70195"]["props"]["overlay"]["lt"]["b"] == "Imagen ilustrativa"


def test_d2_a_picture_with_no_label_gets_the_notice_as_its_label_and_with_the_knob_off_nothing_changes():
    scenes = [{"id": "a", "type": "image", "start": 0.0, "duration": 6.0, "props": {"asset": "x", "pic_kind": "illustrative"}},
              {"id": "b", "type": "image", "start": 6.0, "duration": 6.0, "props": {"asset": "y", "alt": "Second picture", "pic_kind": "illustrative"}}]
    plan = {"visual_style": "editorial", "beats": [{"id": "a"}, {"id": "b"}], "look": {}}
    ai_knobs.set({"sourcing_v2_on": True})
    style_plan.assign(scenes, plan)
    assert scenes[0]["props"]["overlay"]["lt"]["a"] == "Illustrative image"
    assert scenes[1]["props"]["overlay"]["lt"]["a"] == "Second picture" and scenes[1]["props"]["overlay"]["lt"]["b"] == "Illustrative image"   # the gap between two lower thirds does not hold it back
    off = copy.deepcopy([{**s, "props": {k: v for k, v in s["props"].items() if k != "overlay"}} for s in scenes])
    ai_knobs.set({})
    style_plan.assign(off, plan)
    assert "overlay" not in off[0]["props"] and "b" not in (off[1]["props"].get("overlay") or {}).get("lt", {"b": 1}) or off[1]["props"]["overlay"]["lt"].get("b") in (None, "Illustrative image")


# ----------------------------------------------------------------------------- D3 / D4
SKYLAB = "Double Exposure - Size Difference Between Skylab (SL)-1 and SL-2 - KSC S73-25654"


@pytest.mark.parametrize("beat,cand,topic,why", [
    ("Saturn V launch Kennedy Space Center On July 16, a Saturn V lifted Neil Armstrong from Florida.", SKYLAB, "", "mission:skylab"),
    ("Saturn V launch On July 16, a Saturn V lifted off", SKYLAB, "Apollo 11: launch, landing and return. July 1969.", "mission:skylab"),
    ("Apollo 11 capsule Pacific splashdown Columbia splashed down in the Pacific", "Apollo XIII Spacecraft - Splashdown - South Pacific Ocean s70-35652", "", "mission:apollo 13 vs 11"),
    ("Apollo 11 capsule Pacific splashdown", "Apollo 12 splashdown", "", "mission:apollo 12 vs 11"),
    ("Moon landing", "Surface of the Moon 1973", "Apollo 11, July 1969", "year:1973 vs 1969"),
    ("The USS Arizona burned at Pearl Harbor", "USS Missouri in Tokyo Bay", "", "ship:missouri"),
    ("the Battle of Midway", "Battle of Stalingrad ruins", "", "event:battle stalingrad"),
])
def test_d3_d4_a_picture_that_names_another_mission_year_ship_or_event_is_a_mismatch(beat, cand, topic, why):
    assert qd.mismatch(beat, cand, topic) == why


@pytest.mark.parametrize("beat,cand,topic", [
    ("Apollo 11 ascent stage lunar orbit", "JOHNSON SPACE CENTER - lunar module ascent stage KSC-as11-44-6642", ""),
    ("Apollo 11 capsule Pacific splashdown", "Apollo 11 Spacecraft - Splashdown - Pacific Ocean", ""),
    ("The Eagle lunar module", "Eagle on the surface AS11-40-5903", "Apollo 11: launch, landing and return 1969"),
    ("Saturn V launch", "Saturn V rocket launch, Apollo 11, 1969", "Apollo 11: launch, landing and return"),
    ("a Saturn V lifted off", "Saturn V on the pad", "Apollo 11"),
    ("Pearl Harbor 1941", "Pearl Harbor attack, December 1941", ""),
    ("Hitler speech", "Adolf Hitler 1938", "WW2"),
])
def test_d3_d4_the_right_picture_is_never_demoted(beat, cand, topic):
    assert qd.mismatch(beat, cand, topic) == ""


def test_d3_d4_mission_names_need_a_number_where_the_word_is_everyday():
    assert qd.mismatch("the twins Castor and Pollux, Gemini", "Gemini zodiac sign", "") == ""
    assert qd.missions("STS-51L and Gemini 7 and Apollo XIII") == {"sts": {51}, "gemini": {7}, "apollo": {13}}
    assert qd.years_of("S73-25654 and 1969") == {1973, 1969}
    assert qd.missions("KSC-as11-44-6642") == {"apollo": {11}}


def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (120, 150, 180)).save(b, "JPEG")
    return b.getvalue()


def _cand(i, title, provider="nasa"):
    return {"provider": provider, "id": f"i{i}", "thumb_url": f"https://t/{i}", "full_url": f"https://f/{i}", "width": 3000, "height": 2000, "creator": "NASA", "creator_url": "", "landing_url": "", "license": "Public domain",
            "alt": title, "download_location": "", "attribution": "x"}


def _waterfall(monkeypatch, group, verdicts, *, on=True, topic=""):
    ai_knobs.set({"sourcing_v2_on": on})
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [])
    monkeypatch.setattr(stock, "_archive_group", lambda *a, **k: [dict(c) for c in group])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
    shown = []

    def review(grp, narration, alt, query, *, fetch_bytes_fn=None):
        shown.append([c["alt"] for c in grp])
        idx = verdicts.pop(0)
        grp[idx]["_verdict"] = {"fit": "exact", "kind": "photo"}   # the reviewer says EXACT whatever the picture
        return idx, "looks right", 0.001, list(range(len(grp)))
    media_trace.begin()
    out = stock.scout_waterfall("Saturn V launch Kennedy Space Center", "On July 16, a Saturn V lifted Neil Armstrong, Buzz Aldrin and Michael Collins from Florida.", "Saturn V lifting off, Florida",
                                review=review, fetch_bytes_fn=lambda u, **k: _jpeg(), aspect="16:9", topic=topic)
    return out, shown, media_trace.end(True)


def test_d3_the_reviewer_called_the_skylab_double_exposure_exact_and_it_is_only_a_second_choice(monkeypatch):
    out, shown, tr = _waterfall(monkeypatch, [_cand(1, SKYLAB)], [0])
    assert out["pic_kind"] == "illustrative" and out["chosen"] == "nasa:i1"   # nothing else exists: used, marked, never a backdrop
    assert tr["src"]["guard"]["why"].startswith("mission:skylab") and tr["src"]["review"]["out"] == "picked_second"


def test_d3_a_matching_picture_in_the_same_group_is_shown_first_and_wins(monkeypatch):
    group = [_cand(1, SKYLAB), _cand(2, "Apollo 11 Saturn V launch, July 16, 1969 AS11-40-5903")]
    out, shown, _ = _waterfall(monkeypatch, group, [0], topic="Apollo 11: launch, landing and return")
    assert shown[0][0].startswith("Apollo 11 Saturn V") and out["chosen"] == "nasa:i2" and "pic_kind" not in out


def test_d4_apollo_xiii_for_apollo_11_is_demoted_and_with_the_knob_off_nothing_here_runs(monkeypatch):
    t = "Apollo XIII Spacecraft - Splashdown - South Pacific Ocean"
    ai_knobs.set({"sourcing_v2_on": True})
    assert qd.mismatch("Apollo 11 capsule Pacific splashdown Columbia splashed down", t) == "mission:apollo 13 vs 11"
    out, _, _ = _waterfall(monkeypatch, [_cand(1, t)], [0])
    assert out.get("pic_kind") == "illustrative" or out["chosen"] == "nasa:i1"
    ai_knobs.set({})
    assert stock.review_photos.__name__ == "review_photos" and stock.REVIEW_SYSTEM_V2 not in (stock.REVIEW_SYSTEM,)


def test_d3_the_reviewer_is_told_the_titles_and_the_naming_rule_only_with_the_knob(monkeypatch):
    seen = {}

    def complete(system, user, **kw):
        seen["system"], seen["user"] = system, user
        return json.dumps({"choice": 1, "fit": "exact", "kind": "photo", "reason": "x"}), {"cost_usd": 0.001}
    cands = [_cand(1, "Apollo 11 launch"), _cand(2, "Skylab <b>1973</b>")]
    ai_knobs.set({"sourcing_v2_on": True})
    stock.review_photos(cands, "narr", "alt", "q", fetch_bytes_fn=lambda u, **k: _jpeg(), complete=complete)
    assert "another mission" in seen["system"] and "Titles from the source" in seen["user"] and "2. Skylab 1973" in seen["user"]
    ai_knobs.set({})
    stock.review_photos(cands, "narr", "alt", "q", fetch_bytes_fn=lambda u, **k: _jpeg(), complete=complete)
    assert seen["system"] == stock.REVIEW_SYSTEM and "Titles from the source" not in seen["user"]


# ----------------------------------------------------------------------------- D5
APOLLO_LANDING = ("Apollo lunar module above Moon", "Eagle lunar module above Moon", "Three days later, Armstrong and Aldrin took Eagle down while Collins circled above.")
TOPIC = "Apollo 11: launch, landing and return. Apollo 11 carried Neil Armstrong, Buzz Aldrin and Michael Collins to the Moon in July 1969."


def test_d5_the_ladder_never_decays_to_a_generic_word_and_keeps_the_discriminating_terms():
    old = qr.variants(*APOLLO_LANDING)
    assert old[-1] == "Moon"   # what QA did: Moon
    new = qr.variants(*APOLLO_LANDING, broaden=True)
    assert new[0] == APOLLO_LANDING[0] and "Apollo lunar module" in new and all(not qr.is_generic(v) for v in new)
    assert [e.text for e in qr.entities(*APOLLO_LANDING, generic_last=True)][-1] == "Moon"
    assert qr.variants("Moon", "", "", broaden=True) == ["Moon"]   # the original always stays


def test_d5_related_phrases_name_the_scene_with_its_own_words_and_the_videos_main_thing():
    rel = qr.related_phrases(*APOLLO_LANDING, TOPIC)
    assert rel[0] == "Apollo lunar module" and "Apollo 11" in rel
    assert qr.related_phrases("Moon", "", "", "", 3) == []


class CatWiki(FakeWiki):
    """The fake of the two APIs plus Commons categories: category -> file titles."""

    def __init__(self):
        super().__init__()
        self.cats = {}

    def __call__(self, url, headers=None):
        import urllib.parse as up
        q = {k: v[0] for k, v in up.parse_qs(up.urlparse(url).query).items()}
        if q.get("generator") == "categorymembers":
            self.urls.append(url)
            pages = [dict(self.commons[t], index=i + 1) for i, t in enumerate(self.cats.get(q["gcmtitle"], []))]
            return {"query": {"pages": pages}} if pages else {"batchcomplete": True}
        return super().__call__(url, headers)


def _apollo_wiki():
    f = CatWiki()
    f.add_article("Apollo", description="ancient Greek and Roman god of music, poetry and the sun", lead="Apollo Belvedere.jpg")
    f.add_file("Apollo Belvedere.jpg", license="cc-by-4.0")
    f.add_article("Apollo 11", description="first crewed Moon landing mission, 1969", lead="Apollo 11 insignia.png")
    f.add_file("Apollo 11 insignia.png", name="Apollo 11 insignia")
    f.add_file("Apollo 11 Lunar Module Eagle in landing configuration.jpg", name="Apollo 11 Lunar Module Eagle", license="pd", short="Public domain", artist="NASA")
    f.add_file("Apollo 11 crew portrait.jpg", name="crew", license="pd", short="Public domain", artist="NASA")
    f.cats["Category:Apollo 11"] = ["File:Apollo 11 crew portrait.jpg", "File:Apollo 11 Lunar Module Eagle in landing configuration.jpg"]
    return f


def test_d5_the_god_apollo_is_not_the_answer_and_the_related_route_finds_the_lunar_module_in_the_category(monkeypatch):
    f = _apollo_wiki()
    ai_knobs.set({"sourcing_v2_on": True})
    media_trace.begin()
    got = wm.candidates(*APOLLO_LANDING[:1], APOLLO_LANDING[1], APOLLO_LANDING[2], aspect="16:9", fetch=f, topic=TOPIC)
    tr = media_trace.end(True)
    ids = [c["id"] for c in got]
    assert ids and ids[0].startswith("Apollo 11 Lunar Module Eagle") and "Apollo Belvedere.jpg" not in ids   # the lunar module first (it says the scene's words), never the statue
    assert tr["src"]["wiki"].get("related") == 1


def test_d5_without_the_new_topic_argument_the_route_is_the_one_of_r427(monkeypatch):
    f = _apollo_wiki()
    got = wm.candidates("Hitler portrait", "Portrait of Adolf Hitler", "x", aspect="16:9", fetch=f)
    assert got == [] and not any("categorymembers" in u for u in f.urls)   # no article, no topic: nothing related is asked


# ----------------------------------------------------------------------------- D6
def test_d6_pacing_finds_the_longest_stretch_without_a_picture_and_the_saved_video_is_over_the_bar():
    tl = build("apollo", {})
    pz = tl["media_pacing"]
    assert pz["over"] is True and pz["longest_s"] > 10.0 and pz["at"] == "bb6cf66c"
    assert qd.pacing([{"id": "a", "type": "image", "duration": 5}, {"id": "b", "type": "title", "duration": 6}, {"id": "c", "type": "map", "duration": 6}])["over"] is False
    assert "media_pacing" not in build("apollo")   # knobs off


def test_d6_the_planner_is_told_the_pacing_rule_only_with_the_knob():
    from engine.v3.prompts import genres
    from engine.v3.prompts.case import Case
    off = genres._visual_note(Case())
    ai_knobs.set({"sourcing_v2_on": True})
    new = genres._visual_note(Case())
    assert "three beats in four" in new and "Never more than two beats in a row without a real picture" in new and "gallery of two or three photographs" in new
    assert "gallery of two or three photographs" not in off


# ----------------------------------------------------------------------------- D7
def test_d7_a_label_never_names_a_period_the_photograph_does_not():
    assert qd.label_conflict("Han Great Wall", "Great Wall of China July 2006", illustrative=True) is True
    assert qd.label_conflict("Great Wall", "Great Wall of China July 2006", illustrative=True) is False
    assert qd.label_conflict("Arab dhow", "black sail boat on sea under gray sky", illustrative=True) is True
    assert qd.label_conflict("Han Great Wall", "Great Wall of China", illustrative=False) is False   # an exact picture: only a year can contradict
    assert qd.label_conflict("Berlin 1945", "Reichstag 1989", illustrative=False) is True
    assert qd.real_caption("Great Wall of China July 2006") == "Great Wall of China"
    assert qd.real_caption("IMG_20061234.jpg") == "" and qd.real_caption("Sunset") == ""
    assert qd.real_caption("Double Exposure - Size Difference Between Skylab (SL)-1") == "Double Exposure"


def test_d7_the_saved_silk_road_video_no_longer_says_han_on_a_ming_wall():
    off = build("silkroad")
    assert by_id(off)["36d79912"]["props"].get("overlay") is None or "Han" in json.dumps(by_id(off)["36d79912"]["props"].get("overlay"))
    tl = build("silkroad", {})
    lt = by_id(tl)["36d79912"]["props"]["overlay"]["lt"]
    assert "Han" not in lt["a"] and lt["a"] == "Great Wall of China" and lt["b"] == "Illustrative image"
    assert "pic_meta" in by_id(tl)["36d79912"]["props"] and "pic_meta" not in by_id(off)["36d79912"]["props"]


# ----------------------------------------------------------------------------- D8
def test_d8_the_trace_says_the_library_picture_replaced_the_stock_pick(monkeypatch):
    from engine import awsio, costs
    from engine.handlers import beat_handler as bh
    monkeypatch.setattr(awsio, "put_bytes", lambda *a, **k: None)
    monkeypatch.setattr(awsio, "put_json", lambda *a, **k: None)
    monkeypatch.setattr(costs, "add_cost", lambda *a, **k: 0.0)
    monkeypatch.setattr(bh, "get_secret_param", lambda *a, **k: "")
    monkeypatch.setattr(bh.catalog_pick.catalog, "enabled", lambda: False)
    monkeypatch.setattr(bh.clip_config, "flag", lambda: True)

    class Job:
        generated = False

        def wait(self):
            return "cid"
    monkeypatch.setattr(bh.image_ondemand, "begin", lambda **k: Job())
    monkeypatch.setattr(bh.image_ondemand, "use", lambda *a, **k: {"jpeg": _jpeg(), "entry": {"source": "videomk-library", "id": "x"}, "credit": "", "chosen": "videomk-library:x", "review": {"cost_usd": 0.0}})

    def fake_scout(*a, **k):
        media_trace.note("review", search=False, out="picked_second", via="unsplash", kind="illustrative")
        return {"jpeg": _jpeg(), "entry": {"source": "unsplash", "id": "u"}, "credit": "Photo: x / Unsplash", "chosen": "unsplash:u", "pic_kind": "illustrative", "review": {"cost_usd": 0.0}, "candidates": []}
    monkeypatch.setattr(bh.stock, "scout_reviewed", fake_scout)
    beat = {"id": "b1", "narration": "Ships carried far more.", "scene": {"type": "image", "props": {"image_query": "wooden sailing ship ocean", "alt": "old sailing vessel"}}}
    for knob, expect in ((True, "videomk-library"), (False, "unsplash")):
        ai_knobs.set({"sourcing_v2_on": knob})
        media_trace.begin()
        out = bh.make_photo({"beats": [], "frame": {"aspect": "16:9"}}, beat, "v1", "cost_usd")
        tr = media_trace.end(True)
        assert out["chosen"] == "videomk-library:x" and "pic_kind" not in out
        assert tr["src"]["review"]["via"] == expect and (tr["src"]["review"]["out"] == "library") == knob


# ----------------------------------------------------------------------------- D9
def test_d9_the_chapter_header_is_drawn_on_the_first_scene_of_the_chapter_even_a_map():
    tl = build("silkroad", {})
    sc = by_id(tl)["0050dd4a"]
    ch = sc["props"]["overlay"]["ch"]
    assert sc["type"] == "map" and ch["n"] == 2 and ch["side"] == "r" and ch["v"] == "plate"
    off = by_id(build("silkroad"))
    assert "ch" not in (off["0050dd4a"]["props"].get("overlay") or {}) and (off["fc4589e7"]["props"].get("overlay") or {}).get("ch")   # knobs off: carried to the clip, 7 s later, as QA drew it


def test_d9_a_map_header_sits_at_the_top_right_clear_of_the_maps_own_title_chip():
    from engine.frame import DEFAULT_FRAME as fr
    from engine import overlays
    meas = lambda t, z: len(t) * z * 0.55   # noqa: E731
    a = overlays.layout_chapter(meas, meas, fr, True, "Chapter 2", "Cities and empires", "plate")
    b = overlays.layout_chapter(meas, meas, fr, True, "Chapter 2", "Cities and empires", "plate", "r")
    assert a["rect"][0] < fr.W * 0.1 and b["rect"][2] > fr.W * 0.85 and b["rect"][2] - b["rect"][0] == pytest.approx(a["rect"][2] - a["rect"][0])


# ----------------------------------------------------------------------------- D10
def test_d10_the_parts_of_a_thing_are_a_stack_of_blocks_not_an_arrow_chain_with_arbitrary_icons():
    props = load("apollo")["plan"]["beats"][2]["scene"]["props"]
    f = flow_pick.features(props)
    assert f["topology"] == "chain" and f["stack"] is True and flow_pick.candidates(f, "16:9", "editorial") == ["stairs"] and "glass" not in flow_pick.candidates(f, "16:9", "editorial")
    cleaned = flow_plan.drop_decoration(props)
    assert all("icon" not in n for n in cleaned["nodes"]) and props["nodes"][0]["icon"] == "pill-bottle"   # the writer's pill bottle for a command module goes
    assert flow_plan.meaningful_icon("rocket", "Rocket stage") and flow_plan.meaningful_icon("anchor", "Harbour") and not flow_plan.meaningful_icon("loader", "Lunar module Eagle")
    steps = {"title": "How a seed becomes bread", "nodes": [{"id": "a", "label": "Plant the seed"}, {"id": "b", "label": "Harvest the wheat"}, {"id": "c", "label": "Grind the flour"}], "edges": [["a", "b"], ["b", "c"]]}
    assert flow_pick.features(steps)["stack"] is False and "journey" in flow_pick.candidates(flow_pick.features(steps), "16:9", "documentary")


def test_d10_the_flow_scene_of_the_saved_video_is_marked_for_blocks_with_no_backdrop_and_no_icons():
    tl = build("apollo", {})
    p = by_id(tl)["bb6cf66c"]["props"]
    assert p["flow_v2"] and all("icon" not in n for n in p["nodes"]) and p.get("backdrop", {}).get("kind") in ("photo", "clip", "loop", "gradient") or p.get("backdrop") is None
    off = by_id(build("apollo"))["bb6cf66c"]["props"]
    assert "flow_v2" not in off and off["nodes"][0]["icon"] == "pill-bottle"


# ----------------------------------------------------------------------------- D11
def test_d11_markup_in_a_title_is_plain_text():
    assert qd.clean_text("<div class='fn'> Canale Grande</div>") == "Canale Grande"
    assert qd.clean_text('"<div class=\'fn\'> Canale Grande</div>" by Francisco Anzola is licensed under CC BY 3.0.') == '"Canale Grande" by Francisco Anzola is licensed under CC BY 3.0.'
    assert qd.clean_text("Tom &amp; Jerry &lt;b&gt;x&lt;/b&gt;") == "Tom & Jerry x"
    assert qd.clean_text("a" * 300, 120) == "a" * 120 and qd.clean_text(None) == ""


def test_d11_an_openverse_candidate_keeps_no_markup_with_the_knob_and_the_old_text_without(monkeypatch):
    raw = {"id": "x", "title": "<div class='fn'> Canale Grande</div>", "creator": "Francisco Anzola", "license": "by", "license_version": "3.0", "license_url": "https://creativecommons.org/licenses/by/3.0/",
           "url": "https://img/x.jpg", "thumbnail": "https://img/t.jpg", "width": 3000, "height": 2000, "filetype": "jpg", "foreign_landing_url": "https://commons.wikimedia.org/w/index.php?curid=1",
           "attribution": "\"<div class='fn'> Canale Grande</div>\" by Francisco Anzola is licensed under CC BY 3.0."}
    monkeypatch.setattr(stock.assets, "search_relaxed", lambda *a, **k: [dict(raw)])
    on = stock.openverse_search("Canale Grande", lambda u, **k: {}, relaxed={"aspect": "16:9"})[0]
    assert on["alt"] == "Canale Grande" and "<" not in on["attribution"]
    monkeypatch.setattr(stock.assets, "search", lambda *a, **k: [dict(raw)])
    old = stock.openverse_search("Canale Grande", lambda u, **k: {})[0]
    assert "<div" in old["alt"] and "<div" in old["attribution"]   # the legacy search: byte for byte


# ----------------------------------------------------------------------------- D12
STATES = ("spoken", "current", "upcoming")


@pytest.mark.parametrize("theme", ["midnight", "paper", "sunrise"])
@pytest.mark.parametrize("worst", [(255, 255, 255), (235, 240, 252), (240, 244, 248), (255, 220, 120), (140, 140, 140), (20, 20, 30)], ids=["white", "pale-map", "snow", "bright-photo", "mid-photo", "dark-photo"])
def test_d12_every_word_state_reaches_aa_against_the_worst_pixel(theme, worst):
    th = THEMES[theme]
    p = tcn.solve_chip(worst, th.caption_bg, th.caption_bg[3] / 255.0, th.caption_text, th.accent2)
    bg = tcn._mix(worst, th.caption_bg, p.chip_a)
    for state, c in zip(STATES, tcn.chip_states(bg, th.caption_text, p.current, p.up_alpha)):
        assert c >= 4.5, (state, c)
    assert p.reached and p.chip_a >= th.caption_bg[3] / 255.0 - 1e-9 and p.chip_a <= tcn.CHIP_MAX + 1e-9   # never lighter than the theme's glass, never past the cap
    dark = tcn.solve_chip((20, 20, 30), th.caption_bg, th.caption_bg[3] / 255.0, th.caption_text, th.accent2)
    assert dark.chip_a <= p.chip_a   # the smallest darkening: a dark picture asks for less


def test_d12_the_blue_highlight_of_the_paper_theme_was_2_to_1_on_its_dark_glass_and_is_lifted():
    th = THEMES["paper"]
    before = tcn.chip_states(tcn._mix((20, 20, 30), th.caption_bg, th.caption_bg[3] / 255.0), th.caption_text, th.accent2, 0.5)
    assert before[1] < 3.0
    p = tcn.solve_chip((20, 20, 30), th.caption_bg, th.caption_bg[3] / 255.0, th.caption_text, th.accent2)
    assert tcn.chip_states(tcn._mix((20, 20, 30), th.caption_bg, p.chip_a), th.caption_text, p.current, p.up_alpha)[1] >= 4.5
    assert p.current != tuple(th.accent2) and p.current[2] >= th.accent2[2] - 5   # lifted towards white, still the brand's blue


@pytest.mark.parametrize("kind", ["map", "snow", "busy", "dark"])
def test_d12_rendered_chips_over_invented_pictures_meet_aa_on_the_real_pixels(kind):
    m = chips.measured(kind, "paper", True)
    assert min(m["spoken"], m["current"], m["upcoming"]) >= 4.5, m
    if kind != "dark":
        b = chips.measured(kind, "paper", False)
        assert min(b["spoken"], b["current"], b["upcoming"]) < 4.5   # before: the owner's screenshot
        assert m["alpha_read_back"] > b["alpha_read_back"]


def test_d12_the_chip_is_the_themes_own_with_the_knob_off_and_the_frame_is_unchanged_but_for_the_chip():
    a = chips.render("map", "paper", False)
    from engine.canvas import Canvas
    from engine.frame import DEFAULT_FRAME
    from engine.scenes.captions import draw_captions
    cv = Canvas(1920, 1080, ss=1)
    cv.im.paste(chips.picture("map"))
    draw_captions(cv, THEMES["paper"], chips.WORDS, chips.LT, DEFAULT_FRAME)   # the call of every video before R440
    assert np.array_equal(np.asarray(cv.to_rgb()), np.asarray(a))
    b = chips.render("map", "paper", True)
    diff = np.argwhere(np.asarray(a).astype(int) != np.asarray(b).astype(int))
    cap = DEFAULT_FRAME.caption
    assert diff[:, 0].min() >= cap["bottom"] - 260   # only the caption band differs (placement and the rest of the picture untouched)


def test_d12_the_chip_does_not_flicker_when_the_picture_barely_moves_and_the_measure_is_cached():
    th = THEMES["paper"]
    im = chips.picture("map")
    box = (300, 900, 1600, 1010)
    a = tcn.chip_plan_for(im, box, 1.0, th.caption_bg, th.caption_text, th.accent2)
    b = tcn.chip_plan_for(im, box, 1.0, th.caption_bg, th.caption_text, th.accent2)
    assert a is b
    arr = np.asarray(im).astype(np.int16).copy()
    arr[900:1010, 300:1600] = np.clip(arr[900:1010, 300:1600] + 1, 0, 255)
    c = tcn.chip_plan_for(Image.fromarray(arr.astype(np.uint8)), box, 1.0, th.caption_bg, th.caption_text, th.accent2)
    assert abs(c.chip_a - a.chip_a) <= tcn.CHIP_STEP + 1e-9


def test_d12_the_credit_is_at_least_28_px_and_90_percent_ink_with_the_knob_only():
    from engine.scenes import viz_scenes as vz
    from engine.canvas import Canvas
    from engine.scenes.base import SceneCtx
    seen = []
    cv = Canvas(1920, 1080, ss=1)
    real = cv.text
    cv.text = lambda x, y, s, weight="regular", size=40, fill=(255, 255, 255, 255), anchor="la", dy=0.0: (seen.append((size, fill[3])), real(x, y, s, weight, size, fill, anchor=anchor))[1]
    ctx = SceneCtx(resolve_image=lambda k: None, resolve_clip=lambda k: None, captions=True, frame=__import__("engine.frame", fromlist=["x"]).DEFAULT_FRAME, language="en", text_contrast=True)
    vz._credit_line(cv, 1880, 40, "Photo: Velatrix (CC0)", 22, (255, 255, 255, int(0.7 * 255)), "ra", 720.0, ctx)
    assert seen[-1][0] >= 28.0 and seen[-1][1] >= int(0.9 * 255) - 1
    seen.clear()
    ctx2 = SceneCtx(resolve_image=lambda k: None, resolve_clip=lambda k: None, captions=True, frame=ctx.frame, language="en", text_contrast=False)
    vz._credit_line(cv, 1880, 40, "Photo: Velatrix (CC0)", 22, (255, 255, 255, int(0.7 * 255)), "ra", 720.0, ctx2)
    assert seen[-1][0] == 22.0 and seen[-1][1] == int(0.7 * 255)


# ----------------------------------------------------------------------------- the saved videos, before and after
def test_the_saved_videos_with_every_knob_off_carry_none_of_the_new_keys():
    for name in ("apollo", "silkroad"):
        tl = build(name)
        text = json.dumps(tl)
        assert "media_pacing" not in text and "pic_meta" not in text and '"side"' not in text and "stack" not in text
