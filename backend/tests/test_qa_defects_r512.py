"""R512 (docs/QA_DEFECTS7_R512.md): the defects of the two R510 live QA videos (docs/QA_VERIFY_R510.md), fixed and tested OFFLINE. No network, no model, no speech, no render service: USD 0.

Silk Road (video B, 85cce69e): replayed from what that run saved (tests/fixtures/qa_r510/silkroad_r510.json: its plan, its as-built timeline and the seven candidate pools) by scripts/qa_replay_r512.py, which
runs the REAL timeline builder on the saved plan and the REAL beat step on the saved pools (the reviewer is a stand-in that repeats the live choice). Cut-out video (A, 73f73cdb): its saved split geometry and
watermark option, and the request check's two saved readings of the same words. The first test pins the live defects as saved; the file imports the new module, so none of it runs on the code before R512.
With the knob off (`sourcing_v2_on`) the Silk Road part does not run: a test pins that."""
import copy
import json
import os
import sys

import pytest

from common import ai_knobs, edit_split, intake
from engine import media_trace, qa_defects_r512 as q512, recording_split as rs, watermark_spec as ws
from engine.frame import Frame

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_replay_r512 as R12  # noqa: E402

FX = R12.load()
LIVE = FX["timeline"]
OPEN, ZHANG, ROUTE, EMPIRES, CAMELS, DHOW, VERSUS, JUNK, WEB = [b["id"] for b in FX["plan"]["beats"]]
BEAT = {b["id"]: b for b in FX["plan"]["beats"]}
SHOTS = BEAT[EMPIRES]["media"]["gallery"]   # the Great Wall (Han), a generic ruin (Parthian), Hagia Sophia (Byzantium)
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
    return R12.timeline(copy.deepcopy(FX["plan"]), FX)


@pytest.fixture(scope="module")
def fresh():
    b = R12.Beats(FX)
    plan = R12.R2.remap(b.run())
    return plan, R12.timeline(plan, FX), b


def by_id(tl):
    return {s["id"]: s for s in tl["scenes"]}


# ----------------------------------------------------------------------------- the live defects, as saved
def test_the_fixture_is_the_live_video_with_its_defects():
    sc = by_id(LIVE)
    assert LIVE["video_id"].startswith("85cce69e")
    g = sc[EMPIRES]["props"]
    assert sc[EMPIRES]["type"] == "gallery" and len(g["assets"]) == 3 and "labels" not in g                                  # three shots, no label
    assert [s["ledger"]["title"] for s in SHOTS] == ["Great Wall of China July 2006", "brown concrete building near green trees under blue sky during daytime",
                                                     "The Hagia Sophia with its large dome and minarets in Istanbul, Turkey"]                    # 3: the later wall for Han; 1: a generic ruin for the Parthians
    assert sc[OPEN]["props"]["overlay"]["lt"]["a"] == "Intricate gold embroidery with waves and floral motifs"                  # 2: the record's description as the opening strap
    assert BEAT[DHOW]["media"]["ledger"]["title"] == "Dhow in Indian Ocean" and BEAT[DHOW]["media"]["pic_kind"] == "illustrative"   # 4: a modern dhow, its record says nothing of it
    assert (sc[ZHANG]["props"].get("backdrop") or {}).get("asset", "").endswith("img_855aead0g0_45cbb801.jpg")                # the Ming wall blurred under "114 BCE ... Han China"


# ----------------------------------------------------------------------------- 1: a gallery shot must name what it stands for
def test_1_a_shot_whose_record_names_nothing_of_its_question_fails_and_the_others_pass():
    assert q512.shot_unnamed(SHOTS[1], SHOTS[1]["query"], FX["plan"]) == "nisa parthian"
    assert q512.shot_unnamed(SHOTS[0], SHOTS[0]["query"], FX["plan"]) == ""                     # "Great Wall" is named (the era is item 3)
    assert q512.shot_unnamed(SHOTS[2], SHOTS[2]["query"], FX["plan"]) == ""
    rhytons = {"ledger": {"title": "Parthian ivory rhytons from Old Nisa (45282249315)"}, "asset": "a"}
    assert q512.shot_unnamed(rhytons, "Nisa Parthian fortress ruins", FX["plan"]) == ""         # the picture in the pool that does name them
    colosseum = {"ledger": {"title": "Rom (IT), Kolosseum -- 2024 -- 0610", "entity": "Colosseum"}, "asset": "a"}
    assert q512.shot_unnamed(colosseum, "Roman Colosseum", {}) == ""                             # (R492: the German spelling counts)
    apollo = {"ledger": {"title": "AS11-40-5903"}, "asset": "a"}
    assert q512.shot_unnamed(apollo, "Apollo 11 crew portrait", {"title": "Apollo 11: the first Moon landing"}) == ""   # the video's own subject is R451's to judge
    assert q512.shot_unnamed({**SHOTS[1], "photo": 0}, SHOTS[1]["query"], FX["plan"]) == ""     # the person's own photo is never judged
    assert q512.shot_unnamed({"asset": "a"}, "Nisa Parthian fortress ruins", FX["plan"]) == ""   # no record: nothing to compare


def test_1_3_on_the_saved_plan_the_gallery_is_one_labelled_picture(saved):
    sc = by_id(saved)
    g = sc[EMPIRES]
    assert g["type"] == "image" and g["props"]["asset"].endswith("img_855aead0g2_8a49edf0.jpg")            # Hagia Sophia only
    assert g["props"]["overlay"]["lt"]["a"] == "Hagia Sophia Istanbul"                                       # labelled (R492's short-gallery rule, now also for one shot left)
    mm = saved["media_meaning"]
    assert mm["shots_refused"] == [{"id": EMPIRES, "shot": 0, "why": "era:great wall after 220"}, {"id": EMPIRES, "shot": 1, "why": "unnamed:nisa parthian"}]
    assert mm["galleries"] == [{"id": EMPIRES, "planned": 3, "found": 1, "kept": 1, "labels": ["Hagia Sophia Istanbul"]}]


# ----------------------------------------------------------------------------- 2: a strap is a name or nothing
def test_2_a_strap_that_is_the_records_description_is_no_strap():
    assert q512.is_description("Intricate gold embroidery with waves and floral motifs", "Intricate gold embroidery with waves and floral motifs")
    assert q512.is_description("gold embroidery with floral motifs", "Intricate gold embroidery with waves and floral motifs")   # mostly the record's sentence
    for lab, rec in (("Dhow in Indian Ocean", "Dhow in Indian Ocean"), ("Chinese junk", "Guangzhou (formerly Canton), Chinese Boats by Lai Afong"), ("Colosseum", "Rom (IT), Kolosseum -- 2024 -- 0610"),
                     ("City walls, Xi'an", "City wall of Xi'an 51550-Xian (27959363326)"), ("Grand Canal, Venice, Italy", "Venice view, Grand Canal, Venice, Italy"),
                     ("Hagia Sophia Istanbul", "The Hagia Sophia with its large dome and minarets in Istanbul, Turkey"), ("Kennedy Space Center", "KENNEDY SPACE CENTER, FLA (KSC-69PC-401)"),
                     ("Silk textiles", "Intricate gold embroidery with waves and floral motifs")):
        assert not q512.is_description(lab, rec), lab


def test_2_the_opening_carries_the_notice_alone_and_the_named_straps_stay(saved):
    st = R12.stats(saved)
    assert st["straps"] == ["Illustrative image", "", "", "Hagia Sophia Istanbul", "", "Dhow in Indian Ocean / Illustrative image", "", "Chinese junk / Illustrative image", ""]


# ----------------------------------------------------------------------------- 3: the later wall for an earlier era
def test_3_why_the_r490_refusal_did_not_fire_and_the_rule_that_does():
    # R490's refusal of every Great Wall picture was the model reviewer's; no rule compared eras: engine/qa_defects_r440.mismatch reads missions, ships, events and photograph years against the years the beat
    # names (it names none), label_conflict only guards a label. The record names no dynasty ("Great Wall of China July 2006"); the question names Han.
    from engine import qa_defects_r440 as qd
    assert qd.mismatch("Han dynasty Great Wall ruins On the way they crossed Han China", "Great Wall of China July 2006 Great Wall of China July 2006.JPG") == ""
    assert q512.era_clash("Han dynasty Great Wall ruins", "Great Wall of China July 2006. Great Wall of China", "Han dynasty Great Wall ruins") == "era:great wall after 220"
    assert q512.era_clash("Great Wall of China Han", "the great wall of china on a sunny day") == "era:great wall after 220"           # the R490 question
    assert q512.era_clash("Han dynasty Great Wall ruins", "Han dynasty Great Wall at Yumenguan, Dunhuang") == ""                          # a Han section names Han
    assert q512.era_clash("Ming dynasty Great Wall at Mutianyu", "Great Wall of China July 2006") == ""                                   # the beat is of the wall's own era
    assert q512.era_clash("Great Wall of China", "Great Wall of China July 2006") == ""                                                   # no era named: nothing to compare
    assert q512.era_clash("Tang dynasty Chang'an", "Ming dynasty city wall of Xi'an") == "era:ming after 907"                              # a later dynasty named
    assert q512.era_clash("Han dynasty tomb", "16th-century gate") == "era:16th-century after 220"
    assert q512.era_clash("Roman Colosseum", "Rom (IT), Kolosseum -- 2024 -- 0610") == ""                                                # a photograph's year is no era of a monument
    assert q512.era_clash("On the way they crossed Han China, the Parthian Empire, and Byzantium", "Great Wall of China July 2006") == ""    # a line naming Byzantium ends in 1453: the wall is no later


def test_3_the_saved_pools_lose_the_wall_before_the_reviewer_and_nothing_else(fresh):
    _plan, tl, beats = fresh
    shown = [keys for slot, keys in beats.shown if slot == EMPIRES + "g0"]
    assert shown and all("Great Wall" not in k and "great wall" not in k for keys in shown for k in keys)
    for slot, p in FX["pools"].items():   # what the era rule refuses in every saved pool, with the beat's own words: only Great Wall pictures, only for the Han shot
        b = BEAT[slot[:8]]
        narration = b["narration"]
        alt = p["query"] if "g" in slot[8:] else (b["scene"]["props"].get("alt") or "")
        text = q512.shot_era_text(f"{p['query']} {alt}", narration)
        refused = [c["alt"] for c in p["candidates"] if q512.era_clash(text, f"{c.get('alt') or ''} {c.get('id') or ''}. {c.get('entity') or ''}", p["query"])]
        if slot == EMPIRES + "g0":
            assert refused == ["Great Wall of China July 2006", "the great wall of china on a sunny day"]
        else:
            assert refused == [], slot
    sc = by_id(tl)
    assert sc[EMPIRES]["type"] == "image" and sc[EMPIRES]["props"]["overlay"]["lt"]["a"] == "Hagia Sophia Istanbul"
    assert tl["media_meaning"]["shots_refused"] == [{"id": EMPIRES, "shot": 0, "why": "unnamed:nisa parthian"}]   # (the wall never reached the reviewer: its shot is lost at the beat step)


def test_3_no_later_wall_as_the_blurred_backdrop_of_an_ancient_scene(saved):
    sc = by_id(saved)
    assert sc[ZHANG]["props"]["backdrop"]["kind"] == "clip"   # the blurred camel caravan, not the blurred Ming wall under "114 BCE ... Han China"


# ----------------------------------------------------------------------------- 4: a modern vessel for an ancient sea trade
def test_4_the_vessel_guard():
    ancient = "In the 9th century Arab dhows sailed the Indian Ocean. wooden dhow sailing Indian Ocean"
    assert q512.era_clash(ancient, "Motor dhow moored in Dubai Creek") == "era:motor after 900"
    assert q512.era_clash(ancient, "Cargo dhow with diesel engine, Mombasa") == "era:diesel after 900"
    assert q512.era_clash(ancient, "Dhow off Zanzibar, 1962") == "era:1962 after 900"
    assert q512.era_clash(ancient, "Dhow in Indian Ocean") == ""                       # says nothing of its era: it may stay ...
    assert q512.vessel_illustrative(ancient, "Dhow in Indian Ocean")                 # ... as an illustration
    assert not q512.vessel_illustrative(ancient, "Dhow, 9th century model, Muscat museum")
    assert q512.era_clash(ancient, "Indian Ocean in 1912") == ""                      # no vessel in the record: a year of a sea photograph is no era
    assert q512.era_clash(ancient, "Guangzhou (formerly Canton), Chinese Boats by Lai Afong, ca 1880") == ""   # the age of sail (before 1900) is no modern vessel
    live = f"{BEAT[DHOW]['narration']} {BEAT[DHOW]['scene']['props']['image_query']} {BEAT[DHOW]['scene']['props']['alt']}"
    assert q512.era_end(live) is None and q512.era_clash(live, "Motor dhow moored in Dubai Creek") == ""   # the live beat names no era: the guard does not apply (only where the beat names an ancient one)


def test_4_era_end_reads_periods_centuries_and_bce():
    assert q512.era_end("It began around 114 BCE, when envoy Zhang Qian opened Central Asia to Han China") == 220
    assert q512.era_end("Chinese ships joined from the 10th century") == 1000
    assert q512.era_end("in the 3rd century BCE") == -200
    assert q512.era_end("On the way they crossed Han China, the Parthian Empire, and Byzantium") == 1453
    assert q512.era_end("Silk crossed over 6,400 kilometres of land") is None


def test_4_a_vessel_of_an_ancient_beat_with_no_era_in_its_record_is_marked_illustrative():
    plan = copy.deepcopy(FX["plan"])
    b = next(x for x in plan["beats"] if x["id"] == DHOW)
    b["narration"] = "From the 8th century, Arab dhows sailed the sea routes too."
    b["media"].pop("pic_kind")
    infos = R12.R2.R7.R4.R.infos_of(plan, LIVE)
    out, rec = q512.check_shots(plan, infos)
    i = [x["id"] for x in plan["beats"]].index(DHOW)
    assert out[i]["pic_kind"] == "illustrative" and rec["illustrative"] == [DHOW]
    b["media"]["pick"] = "by hand"
    assert "illustrative" not in q512.check_shots(plan, R12.R2.R7.R4.R.infos_of(plan, LIVE))[1]   # a picture chosen by hand is never touched


# ----------------------------------------------------------------------------- the numbers and the knob
def test_the_replay_numbers(saved, fresh):
    live, a, b = R12.stats(LIVE), R12.stats(saved), R12.stats(fresh[1])
    assert (live["picture_scenes"], live["sharp_s"], live["first_picture_s"], live["longest_gap_s"]) == (5, 33.1, 0.0, 8.1)
    assert live["types"] == ["image", "title", "map", "gallery", "clip", "image", "versus", "image", "map"]
    for st in (a, b):   # the same picture time: the gallery is one labelled picture; no meaningless or later-era shot; no description strap
        assert (st["picture_scenes"], st["sharp_s"], st["first_picture_s"], st["longest_gap_s"]) == (5, 33.1, 0.0, 8.1)
        assert st["types"] == ["image", "title", "map", "image", "clip", "image", "versus", "image", "map"] and st["sync"]["ok"] is True
        assert st["backdrops"] == [(ZHANG, "clip", "clip_c19b3372_55d51d2f.mp4"), (VERSUS, "gradient", "")]


def test_with_the_knob_off_the_saved_plan_is_what_it_was():
    off = {**FX["plan"]["ai"], "sourcing_v2_on": False}
    tl = R12.timeline(copy.deepcopy(FX["plan"]), FX, off)
    sc = by_id(tl)
    assert sc[EMPIRES]["type"] == "gallery" and len(sc[EMPIRES]["props"]["assets"]) == 3 and "media_meaning" not in tl


# ----------------------------------------------------------------------------- 5: the watermark keeps clear of the person's panel
A_WATERMARK = {"mode": "videomk", "position": "auto", "opacity": 0.9, "size": "small", "style": "lockup", "end_card": True, "presence": "always"}   # video A's timeline entry, as saved
A_GEO_PANEL = {"x": 920, "y": 518, "w": 1000, "h": 562}                                                                                               # video A's split panel (right), as saved


def test_5_the_live_mark_sat_on_the_panel_and_now_takes_the_free_corner():
    fr = Frame.parse("16:9", "2160p")
    geo = rs.geometry("right", True, "neon", 16 / 9)
    assert geo["panel"] == A_GEO_PANEL and geo["captions"]["overlay"] is True                 # the geometry of video A
    panel = (920, 518, 1920, 1080)
    old = ws.layout(ws.parse(A_WATERMARK, strict=False), fr, None, True)
    assert old["position"] == "br" and ws.intersects(old["rect"], panel)                        # QA R510: over the person and the end of the caption chip
    z = ws.split_zones(geo)
    assert z == [[920.0, 518.0, 1920.0, 1080.0], [40.0, 24.0, 888.0, 152.0]]                   # the panel (with its caption chip) and the headline
    new = ws.layout(ws.parse({**A_WATERMARK, "zones": z}, strict=False), fr, None, True)
    assert new["position"] == "tr" and new["scale"] == 1.0 and not any(ws.intersects(new["rect"], tuple(r), ws.GAP) for r in z)
    assert tuple(round(v) for v in new["rect"]) == (1601, 38, 1882, 104)


@pytest.mark.parametrize("captions", [True, False])
def test_5_with_the_panel_on_the_left_the_mark_is_where_it_always_was(captions):
    fr = Frame.parse("16:9", "1080p")
    geo = rs.geometry("left", captions, "neon", 16 / 9)
    before = ws.layout(ws.parse(A_WATERMARK, strict=False), fr, None, captions)
    after = ws.layout(ws.parse({**A_WATERMARK, "zones": ws.split_zones(geo)}, strict=False), fr, None, captions)
    assert after == before


def test_5_zones_are_server_written_only_and_cleaned():
    with pytest.raises(ws.WatermarkError):
        ws.parse({**A_WATERMARK, "zones": [[0, 0, 10, 10]]})                                    # the API never takes them
    got = ws.parse({**A_WATERMARK, "zones": [[0, 0, 10, 10], [5, 5, 1, 1], "x", [0, 0, True, 1]] + [[0, 0, 9, 9]] * 9}, strict=False)
    assert got["zones"][0] == [0.0, 0.0, 10.0, 10.0] and len(got["zones"]) == ws.MAX_ZONES
    assert "zones" not in ws.parse(A_WATERMARK, strict=False)


def test_5_a_split_recording_timeline_carries_the_zones_and_a_plain_one_does_not():
    sys.path.insert(0, HERE)
    import test_recording_split_r337 as T  # noqa: E402

    for side, layout in (("right", "split_right"), ("left", "split_left")):
        p, _ = T.rp.build_many([T.rec()], captions="source", layout=layout)
        p["watermark"] = dict(A_WATERMARK)
        tl = T._timeline(p)   # noqa: SLF001
        assert tl["split"]["geo"]["side"] == side
        assert tl["watermark"]["zones"] == ws.split_zones(tl["split"]["geo"])
        lay = ws.layout(ws.parse(tl["watermark"], strict=False), Frame.parse("16:9", "1080p"), None, True)
        assert not ws.intersects(lay["rect"], tuple(tl["watermark"]["zones"][0]))
    plain, _ = T.rp.build_many([T.rec()], captions="source", orientation="landscape")
    plain["watermark"] = dict(A_WATERMARK)
    assert "zones" not in T._timeline(plain)["watermark"]   # noqa: SLF001


# ----------------------------------------------------------------------------- 7: the same words, the same side
PROMPT = "Use my recording. Show what I say next to me and keep my voice."   # the owner's words (QA 14d44198) and R510 video A's, the same
READ_OWNER = {"spine": "recording", "voice": "own", "captions": {"language": "source"}, "illustrate": True, "music": False, "layout": "split_left", "orientation": "landscape", "look": "neon", "cutout": "person"}
READ_R510 = {"spine": "recording", "voice": "own", "captions": {"language": "source"}, "dub": None, "illustrate": True, "trim": None, "music": False, "layout": "split_right", "orientation": "landscape",
             "look": "neon", "cutout": "person"}   # the edit stored on R510 video A's row


def _check(prompt, edit):
    def ask(system, user):
        return json.dumps({"block": None, "unsupported": None, "look": None, "edit": edit, "questions": []})
    return intake.check(prompt, options={"aspect": "16:9", "captions": True}, media_count=0, clips=[{"lines": ["a person talks"], "summary": "a recording"}], ask=ask, attempts=1, locale="en")


def test_7_the_two_saved_readings_of_the_same_words_give_the_same_side():
    assert not edit_split.names_side(PROMPT)
    assert _check(PROMPT, READ_R510).edit["layout"] == "split_left"          # was split_right: the panel moved to the right for the same words
    assert _check(PROMPT, READ_OWNER).edit["layout"] == "split_left"
    es = "Usa mi grabación. Muestra a mi lado lo que digo y conserva mi voz."     # the template's Spanish words
    assert _check(es, READ_R510).edit["layout"] == "split_left"


def test_7_a_side_word_keeps_the_readings_side():
    for words in ("Put my recording on the right and a sketch next to it", "the sketch on the left, me on the right", "mi vídeo a la derecha", "ma vidéo à droite", "mein Video rechts"):
        assert edit_split.names_side(words), words
        assert _check(words, READ_R510).edit["layout"] == "split_right", words
    for words in ("All right, show what I say next to me", "make it look right next to me", "keep the right words, next to me", "nothing left out, next to me"):
        assert not edit_split.names_side(words), words
        assert _check(words, READ_R510).edit["layout"] == "split_left", words
    assert edit_split.settle_side({"layout": "full"}, PROMPT) == {"layout": "full"} and edit_split.settle_side(None, PROMPT) is None
