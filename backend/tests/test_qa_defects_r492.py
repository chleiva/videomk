"""R492 (docs/QA_DEFECTS6_R492.md): the defects of the R490 live Silk Road QA video (5b8125c7, docs/QA_VERIFY_R490.md, FAIL mixed), replayed OFFLINE from what that run saved (tests/fixtures/qa_r490/silkroad_r490.json:
its plan, its as-built timeline and the seven candidate pools). No network, no model, no speech, no render service: USD 0.

The replay (scripts/qa_replay_r492.py, on top of the replays of R451, R464 and R487) runs the REAL code: the timeline builder on the saved plan, the real beat step fed from the saved pools, the real `prepare`
of the map element offline. The reviewer is a stand-in; what the tests pin is what the CODE decides around it. The first test pins the live defects as saved; the file imports the new modules, so none of it can
run on the code before R492. With the knobs off (`sourcing_v2_on`, `maps_v2_on`) nothing here runs: the last tests pin that."""
import copy
import os
import sys

import pytest

from common import ai_knobs
from engine import media_trace, qa_defects_r464 as q64, qa_defects_r492 as q92, sync
from engine.scenes.elements import _mapdraw2 as M2, _searoute as SR, maps

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_replay_r492 as R9  # noqa: E402

FX = R9.load()
LIVE = FX["timeline"]
OPEN, XIAN, ROUTE, EMPIRES, CAMELS, VENICE, DHOW, SEA, CLOSE = [b["id"] for b in FX["plan"]["beats"]]
BEAT = {b["id"]: b for b in FX["plan"]["beats"]}
SPARE = BEAT[EMPIRES]["media"]["spare"]   # "Colosseum of Rome, Italy": the live video's opening picture
ON = {"sourcing_v2_on": True, "maps_v2_on": True}


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


@pytest.fixture(scope="module")
def saved():
    return R9.timeline(copy.deepcopy(FX["plan"]), FX)


@pytest.fixture(scope="module")
def fresh():
    b = R9.Beats(FX, also=True)
    plan = R9.remap(b.run())
    return plan, R9.timeline(plan, FX), b


def by_id(tl):
    return {s["id"]: s for s in tl["scenes"]}


# ----------------------------------------------------------------------------- the live defects, as saved
def test_the_fixture_is_the_live_video_with_its_defects():
    sc = by_id(LIVE)
    assert LIVE["video_id"].startswith("5b8125c7")
    assert sc[OPEN]["type"] == "image" and sc[OPEN]["props"]["spare_of"] == EMPIRES and sc[OPEN]["props"]["pic_meta"] == "Colosseum of Rome, Italy" and sc[OPEN]["props"]["word"] == "6400 km"   # 1: Rome opens the Silk Road
    g = sc[EMPIRES]
    assert g["type"] == "gallery" and len(g["props"]["assets"]) == 2 and "labels" not in g["props"] and g["props"]["cuts"] == [0.0, 1.6]   # 3: two of four, no label
    assert BEAT[EMPIRES]["media"]["gallery"][0]["ledger"]["entity"] == "Colosseum" == SPARE["ledger"]["entity"] and BEAT[EMPIRES]["media"]["gallery"][0]["asset"] != SPARE["asset"]   # 2: the same monument twice, two files
    assert sc[ROUTE]["props"]["cues"] == [1.0, 1.9, 2.8, 3.7] and sc[SEA]["props"]["cues"] == [1.0, 1.9, 2.8]   # 5: the fixed pace
    assert LIVE["sync"]["ok"] is False and LIVE["sync"]["early"] == 6
    assert sc[SEA]["props"]["stops"] == ["Guangzhou", "Strait of Malacca", "Colombo"] and sc[SEA]["props"]["caption"] == "Sea route from China to the Red Sea" and "sea" not in sc[SEA]["props"]   # 4
    assert BEAT[SEA]["scene"]["props"]["stops"][-1] == "Red Sea"
    assert sc[CAMELS]["props"]["overlay"]["lt"]["a"] == "camels walking across sand dunes"   # 6
    assert [c["alt"] for c in FX["pools"][EMPIRES + "g1"]["candidates"]][:1] == ["Percentage Uzbek in Turkmenistan by region"]


# ----------------------------------------------------------------------------- 1: the floor of a spare
def test_1_the_live_spare_does_not_fit_the_opening_and_fits_its_own_beat():
    plan = FX["plan"]
    assert q92.spare_unfit(SPARE, BEAT[OPEN], {"value": "6400 km", "label": "Silk Road, overland"}, plan) == "meaning"
    assert q92.spare_unfit({**SPARE, "query": "Roman Colosseum"}, BEAT[OPEN], {"label": "Silk Road, overland"}, plan) == "meaning"
    assert q92.spare_unfit(SPARE, BEAT[XIAN], {}, plan) in ("meaning", "region")
    assert q92.spare_unfit({**SPARE, "query": "Roman Colosseum"}, BEAT[EMPIRES], {}, plan) == ""   # "Roman" is said there
    assert q92.spare_unfit({**SPARE, "genuine": True}, BEAT[OPEN], {}, plan) == ""   # a genuine picture of the video's own subject is not judged (R487)


def test_1_region_and_period_contradict_and_the_videos_own_subject_fits():
    plan = {"title": "The Silk Road: From Xi'an to Venice"}
    beat = {"narration": "In 114 BCE, Zhang Qian opened the way west from Xi'an.", "scene": {"type": "image", "props": {"image_query": "Xi'an ancient city walls"}}}
    def spare(title, query=""):
        return {"asset": "a", "ledger": {"title": title}, "query": query}
    assert q92.spare_unfit(spare("City wall of Xi'an at dusk"), beat, {}, plan) == ""
    assert q92.spare_unfit(spare("Walls of Xi'an and Rome compared, Rome, Italy", "Xi'an walls"), beat, {}, plan) == ""            # both regions named: no contradiction
    assert q92.spare_unfit(spare("Ancient city walls of Rome, Italy", "ancient city walls"), beat, {}, plan) == "region"          # two shared words, another country
    han = {"narration": "Under the Han dynasty the city grew rich.", "scene": {"type": "stat", "props": {}}}
    assert q92.spare_unfit(spare("Ming dynasty city gate"), han, {}, plan) == "period"
    assert q92.spare_unfit(spare("Camel caravan on the Silk Road"), {"narration": "Over 6,400 kilometres of desert and mountain.", "scene": {"type": "stat", "props": {}}}, {}, plan) == ""   # names the video's subject
    assert q92.regions_of("Colosseum of Rome, Italy") == {"ITA"} and q92.regions_of("Over 6,400 kilometres of desert and mountain, all for a cloth: silk.") == set()


def test_1_2_on_the_saved_plan_the_opening_stays_the_number_scene(saved):
    sc = by_id(saved)
    assert sc[OPEN]["type"] == "stat" and all("spare_of" not in s["props"] for s in saved["scenes"])
    assert saved["media_meaning"]["spares_refused"] == [{"spare_of": EMPIRES, "why": "repeat", "same": "colosseum"}]
    assert "repaired" not in saved["media_pacing"] and saved["media_pacing"]["longest_s"] == 7.9 and saved["media_pacing"]["over"] is False
    # the floor alone (the repeat rule set aside) refuses it too, at the scene it would have opened
    scenes = copy.deepcopy(saved["scenes"])
    ai_knobs.set(ON)
    rec = q64.repair_pacing(scenes, {**copy.deepcopy(FX["plan"]), "beats": [({**b, "media": {**b["media"], "gallery": []}} if b["id"] == EMPIRES else b) for b in FX["plan"]["beats"]]})
    assert rec["converted"] == [] and {"at": OPEN, "spare_of": EMPIRES, "why": "meaning"} in rec["refused"]


# ----------------------------------------------------------------------------- 2: the same thing twice
def test_2_same_thing_reads_the_entity_and_the_title_and_spares_the_videos_subject_and_places():
    plan = FX["plan"]
    a, b = q92._record_of(BEAT[EMPIRES]["media"]["gallery"][0]), q92._record_of(SPARE)
    assert q92.same_thing(a, b, plan) == "colosseum"
    hagia = q92._record_of(BEAT[EMPIRES]["media"]["gallery"][1])
    assert q92.same_thing(hagia, {"title": "Hagia Sophia (48985978757)", "entity": "Hagia Sophia"}, plan) == "hagia sophia"
    assert q92.same_thing(hagia, {"title": "Inside the Hagia Sophia at night", "entity": ""}, plan) == "hagia sophia"      # two titles, no entity
    assert q92.same_thing(a, hagia, plan) == ""
    xian = {"title": "City wall of Xi'an 51550-Xian (27959363326)", "entity": "Xi'an"}
    assert q92.same_thing(xian, {"title": "A moat near the Xi'an city wall (35519022302)", "entity": "Xi'an"}, plan) == ""    # the video's own subject, and a city
    assert q92.same_thing({"title": "Indian Ocean in 1912", "entity": "Indian Ocean"}, {"title": "Indian Ocean, Bukit, Bali", "entity": "Indian Ocean"}, plan) == ""   # a sea is no thing
    apollo = {"title": "Apollo 11: Launch, Landing and Return in 1969", "description": "Apollo 11."}
    assert q92.same_thing({"title": "Apollo 11 Crew", "entity": "Apollo 11 Buzz Aldrin crew"}, {"title": "The Apollo 11 Prime Crew", "entity": "Apollo 11 Buzz Aldrin crew"}, apollo) == ""   # the mission's own pictures
    assert q92.same_thing({"title": "KENNEDY SPACE CENTER, FLA (KSC-69PC-401)", "entity": ""}, {"title": "KENNEDY SPACE CENTER, FLA (KSC-69PC-377)", "entity": ""}, apollo) == ""            # an archive dateline is a place


def test_2_a_second_picture_of_one_monument_is_dropped_in_the_timeline():
    plan = copy.deepcopy(FX["plan"])
    b = next(x for x in plan["beats"] if x["id"] == XIAN)
    b["media"]["ledger"] = dict(SPARE["ledger"])   # the picture before the gallery is a Colosseum now
    tl = R9.timeline(plan, FX)
    assert {"id": EMPIRES, "shot": 0, "same": "colosseum"} in tl["media_meaning"]["repeats"]
    g = by_id(tl)[EMPIRES]
    assert g["type"] == "image" and g["props"]["asset"].endswith("img_fd25f2b0g3_8a49edf0.jpg")   # the gallery keeps its other picture
    # a later single picture of the monument has no picture (a calm text scene); one chosen by hand is never dropped
    plan = copy.deepcopy(FX["plan"])
    v = next(x for x in plan["beats"] if x["id"] == VENICE)
    v["media"]["ledger"] = dict(SPARE["ledger"])
    tl = R9.timeline(plan, FX)
    assert tl["media_meaning"]["repeats"] == [{"id": VENICE, "same": "colosseum"}] and by_id(tl)[VENICE]["type"] == "title"
    v["pick"] = "wikimedia:Colosseum of Rome, Italy.jpg"
    tl = R9.timeline(plan, FX)
    assert "repeats" not in tl["media_meaning"] and by_id(tl)[VENICE]["type"] == "image"


def test_2_the_gallery_does_not_store_a_second_picture_of_its_own_monument_as_its_spare(fresh):
    plan, tl, beats = fresh
    sp = next(b for b in plan["beats"] if b["id"] == EMPIRES)["media"]["spare"]
    assert sp["chosen"] != SPARE["chosen"] and sp["query"] == "Hagia Sophia Istanbul"   # the Colosseum beside the Colosseum is passed over; the next shot's spare is kept, with its question
    assert q92.spare_repeats(SPARE, BEAT[EMPIRES]["media"]["gallery"], FX["plan"]) == "colosseum"
    assert by_id(tl)[OPEN]["type"] == "stat" and tl["media_meaning"]["spares_refused"] == [{"at": OPEN, "spare_of": EMPIRES, "why": "meaning"}]   # and that one does not fit the opening's words
    assert all(len(v) == 1 for v in R9.stats(tl)["repeats"].values())


# ----------------------------------------------------------------------------- 3: a gallery that lost shots
def test_3_the_gallery_of_two_names_its_two_pictures_and_cuts_on_the_words(saved):
    g = by_id(saved)[EMPIRES]
    assert g["type"] == "gallery" and g["props"]["labels"] == [{"a": "Colosseum"}, {"a": "Hagia Sophia Istanbul"}]
    words = {w[0].strip(",."): w[1] for w in g["words"]}
    assert g["props"]["cuts"][0] == 0.0 and words["Roman"] < g["props"]["cuts"][1] <= words["Byzantine"]   # the Colosseum stays through "Roman"; Hagia Sophia comes for "Byzantine" (live: 1.6 s, on "Han")
    assert saved["media_meaning"]["galleries"] == [{"id": EMPIRES, "planned": 4, "found": 2, "kept": 2, "labels": ["Colosseum", "Hagia Sophia Istanbul"]}]
    assert "lt" not in (g["props"].get("overlay") or {})


def test_3_shot_label_says_only_what_the_title_supports():
    col, hag = BEAT[EMPIRES]["media"]["gallery"]
    assert q92.shot_label("Roman Colosseum", col) == "Colosseum"                      # "Rom (IT), Kolosseum": Roman is not there
    assert q92.shot_label("Hagia Sophia Istanbul", hag) == "Hagia Sophia Istanbul"
    assert q92.shot_label("Great Wall of China Han", {"ledger": {"title": "Great Wall of China July 2006"}}) == "Great Wall of China"
    assert q92.shot_label("traditional wooden dhow at sea", {"ledger": {"title": "A traditional wooden boat sails on the blue ocean"}}) == ""   # a description names nothing
    assert q92.shot_label("Neil Armstrong portrait", {"ledger": {"title": "Apollo 11 Crew", "entity": "Neil Armstrong"}}) == "Apollo 11 Crew"   # the entity is the question, not the record
    assert q92.shot_label("Saturn V launch", {"ledger": {"title": "img_20190712_113355"}}) == ""


def test_3_a_shot_without_a_label_goes_and_none_left_is_a_text_scene_with_the_names():
    plan = copy.deepcopy(FX["plan"])
    g = next(x for x in plan["beats"] if x["id"] == EMPIRES)["media"]["gallery"]
    g[0]["ledger"]["title"] = "DSC_004512"
    tl = R9.timeline(plan, FX)
    one = by_id(tl)[EMPIRES]
    assert one["type"] == "image" and one["props"]["alt"] == "Hagia Sophia Istanbul" and one["props"]["pic_meta"].startswith("The Hagia Sophia")   # one labelled picture
    g[1]["ledger"]["title"] = "a large building with towers"
    tl = R9.timeline(plan, FX)
    none = by_id(tl)[EMPIRES]
    assert none["type"] == "title" and none["props"]["title"] == "The road crossed the Han, Parthian, Roman and later Byzantine empires" and tl["media_meaning"]["galleries"][0]["kept"] == 0   # the names as words


def test_3_a_gallery_that_lost_nothing_or_nothing_the_voice_names_is_what_it_was():
    plan = copy.deepcopy(FX["plan"])
    b = next(x for x in plan["beats"] if x["id"] == EMPIRES)
    b["scene"]["props"]["image_queries"] = ["Roman Colosseum", "Hagia Sophia Istanbul"]
    g = by_id(R9.timeline(plan, FX))[EMPIRES]
    assert g["type"] == "gallery" and "labels" not in g["props"] and g["props"]["cuts"] == [0.0, 1.6]
    b["scene"]["props"]["image_queries"] = ["Roman Colosseum", "Hagia Sophia Istanbul", "old stone bridge"]
    b["narration"] = "The road crossed the Roman and later Byzantine empires."
    assert "labels" not in by_id(R9.timeline(plan, FX))[EMPIRES]["props"]


def test_3_the_census_maps_are_refused_by_the_record_and_not_stored(fresh):
    pool = FX["pools"][EMPIRES + "g1"]
    why = [q92.off_topic(pool["query"], c) for c in pool["candidates"]]
    assert why == ["kind", "kind", "kind", "kind", ""]   # four census maps of Turkmenistan; the ivory rhytons of Old Nisa stay for the reviewer
    assert q92.off_topic("Nisa Parthian ruins Turkmenistan", {"alt": "Flag of Turkmenistan", "entity": "Turkmenistan"}) == "country"
    assert q92.off_topic("Nisa Parthian ruins Turkmenistan", {"alt": "Old Nisa fortress, Turkmenistan", "entity": "Turkmenistan"}) == ""
    assert q92.off_topic("population density of Turkmenistan", {"alt": "Population density of Turkmenistan by region", "entity": "Turkmenistan"}) == ""   # asked for
    for slot, p in FX["pools"].items():   # nothing the live reviewer chose, and nothing else in the other pools, is refused
        if slot != EMPIRES + "g1":
            assert [c["alt"] for c in p["candidates"] if q92.off_topic(p["query"], c)] == [], slot
    _plan, _tl, beats = fresh
    stored = beats.stored[f"generation/v2/{FX['video_id']}/assets/cands_{EMPIRES}g1.json"]["candidates"]
    assert [c["alt"] for c in stored] == ["Parthian ivory rhytons from Old Nisa (45282249315)"]
    shown = [keys for slot, keys in beats.shown if slot == EMPIRES + "g1"]
    assert shown and all("Percentage" not in k and "Number of" not in k for keys in shown for k in keys)


# ----------------------------------------------------------------------------- 4: the sea map
def test_4_the_stop_the_beat_step_dropped_comes_back_and_the_route_runs_by_sea(saved):
    m = by_id(saved)[SEA]["props"]
    assert m["stops"] == ["Guangzhou", "Strait of Malacca", "Colombo", "Red Sea"] and m["caption"] == "Sea route from China to the Red Sea"   # the caption is true again
    assert saved["maps_route"] == [{"id": SEA, "restored": ["Red Sea"], "sea": {"legs": 3, "by_sea": 3, "arcs": 0}}]
    pts = [(m["resolved"][f"point|{s}"]["lon"], m["resolved"][f"point|{s}"]["lat"]) for s in m["stops"]]
    assert [round(SR.crosses_land(a, b), 2) for a, b in zip(pts, pts[1:])][:2] == [0.49, 0.19]   # the straight lines of the live map: half of the first over Indochina
    for leg, a, b in zip(m["sea"], pts, pts[1:]):
        assert leg[0] == [round(a[0], 2), round(a[1], 2)] and leg[-1] == [round(b[0], 2), round(b[1], 2)] and SR.land_share(leg) == 0.0 and SR.land_share(leg, 0.6) <= 0.02
    assert min(p[1] for p in m["sea"][0]) < 2.0   # round the Malay peninsula, through the Singapore Strait
    assert any(42.5 <= p[0] <= 44.0 and 12.0 <= p[1] <= 13.5 for p in m["sea"][2])   # into the Red Sea by Bab el Mandeb
    land = by_id(saved)[ROUTE]["props"]
    assert "sea" not in land and land["stops"] == ["Xi'an", "Samarkand", "Baghdad", "Constantinople"]   # the caravan road is what it was


def test_4_the_map_draws_the_sea_legs_it_is_given(saved):
    props = by_id(saved)[SEA]["props"]
    key = maps._spec_key(maps.sanitize({k: v for k, v in props.items() if k != "sea"}) | {"sea": props["sea"]})
    assert '"sea"' in key and '"sea"' not in maps._spec_key(maps.sanitize(by_id(saved)[ROUTE]["props"]))
    m = M2.build(key, 1920, 1080, (0.0, 0.0, 1920.0, 1080.0), 1.0, "16:9")
    assert len(m.paths) == 3 and len(m.pins) == 4 and all(len(p.pts) > 12 for p in m.paths) and not m.unresolved
    straight = M2.build(maps._spec_key(maps.sanitize({k: v for k, v in props.items() if k != "sea"})), 1920, 1080, (0.0, 0.0, 1920.0, 1080.0), 1.0, "16:9")
    assert len(straight.paths) == 3


def test_4_a_fresh_run_keeps_the_red_sea(fresh):
    plan, tl, _ = fresh
    el = next(b for b in plan["beats"] if b["id"] == SEA)["media"]["element"]
    assert "stops" not in el and el["resolved"]["point|Red Sea"] == {"t": "point", "lon": 38.0, "lat": 20.0, "n": "Red Sea", "s": "marine"}   # `prepare`: a sea of the gazetteer is the sea, not the state of Sudan
    assert by_id(tl)[SEA]["props"]["stops"][-1] == "Red Sea" and tl["maps_route"] == [{"id": SEA, "sea": {"legs": 3, "by_sea": 3, "arcs": 0}}]


def test_4_the_caption_never_names_what_is_not_drawn_and_a_lost_stop_leaves_a_note():
    props = copy.deepcopy(by_id(LIVE)[SEA]["props"])
    beat = copy.deepcopy(BEAT[SEA])
    beat["scene"]["props"]["stops"] = ["Guangzhou", "Strait of Malacca", "Colombo"]   # the planner never asked for the Red Sea, the caption still promises it
    out, rec = q92.map_fix(props, beat, FX["plan"])
    assert out["caption"] == "Guangzhou – Colombo" and rec["caption"] == {"was": "Sea route from China to the Red Sea", "now": "Guangzhou – Colombo", "not_drawn": ["red sea"]}
    beat["scene"]["props"]["stops"] = ["Guangzhou", "Strait of Malacca", "Colombo", "Port Nowhere"]   # a stop nobody can place
    props["caption"] = "From Guangzhou to Port Nowhere"
    out, rec = q92.map_fix(props, beat, FX["plan"])
    assert rec["dropped"] == ["Port Nowhere"] and out["caption"] == "Guangzhou – Colombo" and out["stops"] == ["Guangzhou", "Strait of Malacca", "Colombo"]
    props["caption"] = "Across the Bay of Bengal"   # a sea the drawn way does cross
    out, rec = q92.map_fix(props, {**beat, "scene": {"type": "map", "props": {"stops": props["stops"]}}}, FX["plan"])
    assert out["caption"] == "Across the Bay of Bengal" and "caption" not in rec


def test_4_sea_paths_ports_canals_and_the_fallback():
    lisbon, goa, venice, aden, xian, samarkand = (-9.14, 38.72), (73.83, 15.49), (12.335, 45.4387), (45.0095, 12.7797), (108.94, 34.27), (66.945, 39.67)
    assert SR.sea_path(xian, samarkand) is None and SR._snap(xian) is None        # no port, no sea leg
    old = SR.sea_path(lisbon, goa)                                                  # before the canal: round the Cape
    assert old and min(p[1] for p in old) < -30 and SR.land_share(old) == 0.0
    new = SR.sea_path(lisbon, goa, True)
    assert new and min(p[1] for p in new) > 10 and SR.land_share(new, canals=True) == 0.0
    assert SR.sea_path(aden, venice) is None and SR.sea_path(aden, venice, True)    # without Suez there is no way that is not round Africa: the map bows the line
    assert q92.before_canals("By the mid-15th century, sea routes had taken over.") and q92.before_canals("In 1498 Vasco da Gama reached India") and not q92.before_canals("Container ships today")
    props = {"v2": True, "mode": "route", "title": "The spice route by sea", "stops": ["Aden", "Venice"],
             "resolved": {"point|Aden": {"t": "point", "lon": aden[0], "lat": aden[1]}, "point|Venice": {"t": "point", "lon": venice[0], "lat": venice[1]}}}
    out, rec = q92.map_fix(props, {"narration": "In the 15th century ships carried pepper to Venice.", "scene": {"type": "map", "props": {"stops": ["Aden", "Venice"]}}}, {})
    assert out["sea"] == ["arc"] and rec["sea"] == {"legs": 1, "by_sea": 0, "arcs": 1}
    m = M2.build(maps._spec_key(maps.sanitize(props) | {"sea": out["sea"]}), 1920, 1080, (0.0, 0.0, 1920.0, 1080.0), 1.0, "16:9")
    assert len(m.paths) == 1
    land = {**props, "title": "The road", "stops": ["Aden", "Venice"]}
    assert q92.map_fix(land, {"narration": "Caravans walked north.", "scene": {"type": "map", "props": {"stops": ["Aden", "Venice"]}}}, {}) == (land, None)   # no word of the sea: untouched
    assert q92.map_fix({**props, "v2": False}, {"narration": "ships", "scene": {"props": {}}}, {})[1] is None


# ----------------------------------------------------------------------------- 5: the stops come with their words
def test_5_the_stops_of_both_maps_appear_with_the_word_that_names_them(saved):
    rep = sync.report(saved)
    assert rep["ok"] is True and rep["early"] == 0 and rep["late"] == 0 and rep["anchored"] == 6 and rep["mean_abs_delta"] == 0.15   # live: ok False, 6 early, 1.207
    rows = {r["item"]: r for r in rep["rows"] if r["type"] == "map"}
    assert all(-0.2 <= rows[k]["delta"] <= 0.0 for k in ("Xi'an", "Samarkand", "Baghdad", "Constantinople", "Strait of Malacca", "Colombo"))
    sea = by_id(saved)[SEA]["props"]["cues"]
    assert sea[0] == 1.0 and sea == sorted(sea)   # Guangzhou is never said: it still comes by the first second


def test_5_only_a_v2_map_keeps_its_words_and_an_element_that_draws_nothing_still_leads_in():
    words = [["Caravans", 0.44, 1.38], ["left", 1.38, 1.65], ["Xi'an,", 1.65, 1.95], ["to", 2.97, 3.18], ["Samarkand,", 3.18, 3.83]]
    v2 = {"mode": "route", "stops": ["Xi'an", "Samarkand"], "v2": True}
    sync.apply("map", v2, words, 8.0)
    assert v2["cues"] == [1.5, 3.03]
    v1 = {"mode": "route", "stops": ["Xi'an", "Samarkand"]}
    sync.apply("map", v1, words, 8.0)
    assert v1["cues"] == [1.0, 1.9]   # the card map of before: as it was
    none = {"mode": "route", "stops": ["Lhasa", "Kashgar"], "v2": True}
    sync.apply("map", none, words, 8.0)
    assert none["cues"][0] < 1.0   # nothing is named: spread over the spoken part, as always


# ----------------------------------------------------------------------------- 6: the strap of a clip
def test_6_the_clip_carries_no_description_as_a_label(saved):
    assert "lt" not in (by_id(saved)[CAMELS]["props"].get("overlay") or {})
    assert q92.names_nothing("camels walking across sand dunes") and not q92.names_nothing("Camel caravan, Gobi Desert")
    plan = copy.deepcopy(FX["plan"])
    b = next(x for x in plan["beats"] if x["id"] == CAMELS)
    b["scene"]["props"]["alt"] = "Gobi Desert, Mongolia"           # the record (tags: desert, sand, dunes, caravan, camels) says neither Gobi nor Mongolia
    b["media"]["ledger"]["title"] = "desert, sand, dunes, caravan, camels"
    assert "lt" not in (by_id(R9.timeline(plan, FX))[CAMELS]["props"].get("overlay") or {})
    b["media"]["ledger"]["title"] = "Camels in the Gobi Desert, Mongolia"   # a name the record carries
    assert by_id(R9.timeline(plan, FX))[CAMELS]["props"]["overlay"]["lt"]["a"] == "Gobi Desert, Mongolia"


# ----------------------------------------------------------------------------- the numbers of the replay, and the knobs
def test_the_replay_numbers(saved, fresh):
    live, a, b = R9.stats(LIVE), R9.stats(saved), R9.stats(fresh[1])
    assert (live["picture_scenes"], live["sharp_s"], live["first_picture_s"], live["longest_gap_s"]) == (6, 39.7, 0.0, 6.4)
    for st in (a, b):   # the Rome opening is gone and nothing replaces it: one picture scene fewer, the first picture at the second scene
        assert (st["picture_scenes"], st["sharp_s"], st["first_picture_s"], st["longest_gap_s"]) == (5, 31.9, 7.9, 7.9)
        assert st["types"] == ["stat", "image", "map", "gallery", "clip", "image", "image", "map", "kinetic_text"] and st["sync"]["ok"] is True
        assert st["straps"] == ["", "City walls, Xi'an / Illustrative image", "", "", "", "Grand Canal, Venice, Italy", "Illustrative image", "", ""]
        assert st["maps"][1]["legs_over_land"] == [0.0, 0.0, 0.0] and st["maps"][0]["legs_over_land"] == [1.0, 1.0, 1.0]
        assert st["backdrops"] == [(OPEN, "clip", "clip_214d81df_26cbc84b.mp4"), (CLOSE, "clip", "clip_214d81df_26cbc84b.mp4")]   # 1: the number sits over the blurred camel caravan, not over a blurred Colosseum (the floor holds for a backdrop too)


def test_with_the_knobs_off_the_saved_plan_is_what_it_was():
    off = {**FX["plan"]["ai"], "sourcing_v2_on": False, "maps_v2_on": False}
    plan = copy.deepcopy(FX["plan"])
    tl = R9.timeline(plan, FX, off)
    sc = by_id(tl)
    assert "media_meaning" not in tl and "maps_route" not in tl
    g = sc[EMPIRES]
    assert g["type"] == "gallery" and "labels" not in g["props"] and g["props"]["cuts"] == [0.0, 1.6]
    assert sc[SEA]["props"]["stops"] == ["Guangzhou", "Strait of Malacca", "Colombo"] and "sea" not in sc[SEA]["props"] and sc[SEA]["props"]["caption"] == "Sea route from China to the Red Sea"
    assert sc[CAMELS]["props"]["overlay"]["lt"]["a"] == "camels walking across sand dunes"
    for b in plan["beats"]:   # a map made with the knob off carries no `v2`: its stops are paced as before
        if b["scene"]["type"] == "map":
            b["media"]["element"].pop("v2")
    old = by_id(R9.timeline(plan, FX, off))
    assert old[ROUTE]["props"]["cues"] == [1.0, 1.9, 2.8, 3.7] and old[SEA]["props"]["cues"] == [1.0, 1.9, 2.8]
