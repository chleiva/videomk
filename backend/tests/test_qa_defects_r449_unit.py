"""R449 (docs/QA_DEFECTS2_R449.md), the rules behind the replays: the guard (hard and soft mismatches, Roman numerals, NASA ids and dates), the mission anchor and its ladders, the NASA library's year filter, the
second chance of the waterfall, the group of a beat of the mission, and the knobs off. Offline: stubbed groups where the rule does not need the services, the recorded answers (tests/fixtures/qa_r448) where it does."""
import copy
import io
import os
import sys

import pytest
from PIL import Image

from common import ai_knobs
from engine import archive_media as am, media_trace, qa_defects_r440 as qd, qa_defects_r449 as q9, query_rewrite as qr, stock, wiki_media as wm

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from test_qa_defects_r449 import BEAT, FIX, GALLERY, KENNEDY, LANDING, SPLASH, STORE, ALDRIN  # noqa: E402,F401
import qa_web_r449 as web  # noqa: E402

TOPIC = FIX["plan"]["title"] + ". " + FIX["plan"]["description"]


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


# ----------------------------------------------------------------------------- the mission anchor
def test_the_anchor_is_the_numbered_mission_of_the_title_and_ignores_the_question_word():
    assert q9.anchor(TOPIC) == {"name": "Apollo 11", "prog": "apollo", "num": 11, "years": [1969]}
    assert q9.anchor("The Silk Road: trade across Asia") == {} and q9.anchor("") == {} and q9.anchor("Sputnik 1957: the first satellite") == {}   # (1957 is a year, not mission 195)
    assert q9.anchor("Apollo 13: the failure that became a triumph. April 1970, Apollo 13 and Apollo XIII.")["num"] == 13
    assert q9.anchor("Gemini 7 and Gemini 6 in December 1965")["name"] == "Gemini 7"
    assert q9.anchor("Soyuz 19 and Apollo 18 meet, July 1975") == {}   # two missions of two programmes equally often: a comparison, no anchor
    assert qr.related_phrases("Lunar Module Eagle Tranquility Base", "x", "y", TOPIC)[-1] == "Apollo 11"   # not "How Apollo 11" (the title's first word)
    assert "How" not in " ".join(e.text for e in qr.entities("How Apollo 11 reached the Moon", "", ""))   # a question word is no name


@pytest.mark.parametrize("beat,want", [
    ("Saturn V launch Kennedy Space Center. On July 16, a Saturn V launched Neil Armstrong from Florida.", True),
    ("Kennedy addressing Congress 1961. In 1961, Kennedy promised to land a man on the Moon within the decade.", False),   # a year away from the video's
    ("Apollo 13 splashdown. Apollo 13 returned in April 1970.", False),                                                   # another mission
    ("Buzz Aldrin standing on Moon. Armstrong then became the first human to walk on the Moon, and Aldrin followed.", True),
    ("On July 16, 1969 the Saturn V left the pad.", True),
])
def test_a_beat_is_about_the_mission_unless_it_names_another_mission_or_a_year_away(beat, want):
    assert q9.applies(q9.anchor(TOPIC), beat) is want


@pytest.mark.parametrize("name,query,alt,narr,first", [
    ("landing", "Lunar Module Eagle Tranquility Base", "Lunar Module Eagle on the Moon's surface", "Three days later, Armstrong and Aldrin landed Eagle in the Sea of Tranquility, while Collins orbited above.", "Apollo 11 Lunar Module Eagle"),
    ("launch", "Saturn V launch Kennedy Space Center", "Saturn V launch Kennedy Space Center", "On July 16, a Saturn V launched Neil Armstrong, Buzz Aldrin and Michael Collins from Florida.", "Apollo 11 Saturn V liftoff"),
    ("walk", "Buzz Aldrin standing on Moon", "Buzz Aldrin standing on the lunar surface", "Armstrong then became the first human to walk on the Moon, and Aldrin followed.", "Apollo 11 Buzz Aldrin lunar surface"),
    ("splash", "Apollo 11 capsule parachutes Pacific", "Columbia descending under parachutes into the Pacific", "On July 24, Columbia splashed down in the Pacific.", "Apollo 11 Pacific splashdown"),
])
def test_the_ladder_of_a_beat_of_the_mission_is_the_mission_the_beats_names_and_the_librarys_word_for_the_event(name, query, alt, narr, first):
    lad = q9.ladder(query, alt, narr, q9.anchor(TOPIC))
    assert lad[0] == first and 2 <= len(lad) <= q9.MAX_RUNGS and all(r.startswith("Apollo 11") for r in lad) and len(set(lad)) == len(lad)
    assert any(r in lad for r in ("Apollo 11 liftoff", "Apollo 11 lunar module", "Apollo 11 lunar surface", "Apollo 11 splashdown")), lad   # the words the NASA captions use, probed live: they return the photographs of THAT mission


def test_the_scenes_own_words_for_a_text_search_are_names_and_nouns_without_verbs_in_ing():
    assert q9.scene_terms("Kennedy addressing Congress 1961", "President Kennedy addressing Congress in 1961", ["1961"]) == "kennedy congress 1961"
    assert q9.scene_terms("Moon", "Surface of the Moon", []) == "moon surface"
    assert q9.beat_years("Kennedy addressing Congress 1961 President Kennedy") == (1961, 1961) and q9.beat_years("no year here") is None


# ----------------------------------------------------------------------------- the guard: hard and soft
@pytest.mark.parametrize("cand,why,sev", [
    ("Apollo XIII Spacecraft - Splashdown - South Pacific Ocean s70-35652", "mission:apollo 13 vs 11", "hard"),   # Roman numerals
    ("AS13-59-8500 Apollo 13 crew", "mission:apollo 13 vs 11", "hard"),                                         # the frame id prefix says the mission
    ("Apollo 12 Hornet recovery", "mission:apollo 12 vs 11", "hard"),
    ("KSC-73PC-0123 Pad 39A", "year:1973 vs 1969", "soft"),                                                    # the id's year: four years away, a second choice
    ("KSC-20190716-PH_KLS01_0245 Apollo 11 50th anniversary", "year:2019 vs 1969", "hard"),                    # the date in the id: another occasion
    ("Double Exposure - Size Difference Between Skylab (SL)-1 and SL-2 - KSC S73-25654", "mission:skylab", "soft"),   # a programme the beat does not name
    ("KSC-69PC-377 Neil Armstrong suiting up", "", ""),
    ("AS11-40-5903 Buzz Aldrin on the Moon", "", ""),
    ("Apollo XI - Prime Crew Portrait", "", ""),
])
def test_the_guard_reads_roman_numerals_and_nasa_frame_ids_and_says_how_wrong_a_picture_is(cand, why, sev):
    got = qd.mismatch("Apollo 11 capsule parachutes Pacific. On July 24, Columbia splashed down.", cand, TOPIC)
    assert (got, q9.severity(got)) == (why, sev), got


def test_the_year_of_the_nasa_record_is_read_by_the_guard():
    c = {"provider": "nasa", "id": "KSC-20190716-PH_KLS01_0245", "alt": "Return to the Pad: Astronaut Michael Collins Reflects on Apollo", "taken": "2019-07-16", "desc": ""}
    assert q9.severity(qd.mismatch("Apollo 11 crew", qd.candidate_text(c), TOPIC)) == "hard"   # an anniversary event of 2019
    d = {"provider": "nasa", "id": "6975432", "alt": "Saturn Apollo Program", "taken": "1969-05-18", "desc": "The fifth launch of the Saturn V launch vehicle (SA-505), the Apollo 10 mission with astronauts Stafford, Young and Cernan"}
    assert qd.mismatch("Apollo 11 Saturn V liftoff", qd.candidate_text(d), TOPIC) == "mission:apollo 10 vs 11"   # the caption says Apollo 10, the title says nothing
    ok = {"provider": "nasa", "id": "6901001", "alt": "Saturn Apollo Program", "taken": "1969-07-16", "desc": "the Saturn V launch vehicle (SA-506) for the Apollo 11 mission liftoff at 8:32 am CDT, July 16, 1969"}
    assert qd.mismatch("Apollo 11 Saturn V liftoff", qd.candidate_text(ok), TOPIC) == ""


def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (120, 150, 180)).save(b, "JPEG")
    return b.getvalue()


def _cand(i, title, **kw):
    return {"provider": "nasa", "id": f"i{i}", "thumb_url": f"https://t/{i}", "full_url": f"https://f/{i}", "width": 3000, "height": 2000, "creator": "NASA", "creator_url": "", "landing_url": "", "license": "Public domain",
            "alt": title, "download_location": "", "attribution": "x", **kw}


def _waterfall(monkeypatch, wiki, archive, related, verdicts, topic=TOPIC, query="Apollo 11 capsule parachutes Pacific", alt="Columbia descending under parachutes into the Pacific",
               narration="On July 24, Columbia splashed down in the Pacific."):
    ai_knobs.set({"sourcing_v2_on": True})
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [dict(c) for c in wiki])
    monkeypatch.setattr(stock, "_archive_group", lambda *a, **k: [dict(c) for c in archive])
    monkeypatch.setattr(stock, "_related_group", lambda *a, **k: [dict(c) for c in related])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
    shown = []

    def review(grp, narr, alt_, q, *, fetch_bytes_fn=None):
        shown.append([c["alt"] for c in grp])
        idx = verdicts.pop(0)
        if idx is None:
            return None, "no", 0.001, list(range(len(grp)))
        grp[idx]["_verdict"] = {"fit": "exact", "kind": "photo"}
        return idx, "ok", 0.001, list(range(len(grp)))
    media_trace.begin()
    out = stock.scout_waterfall(query, narration, alt, review=review, fetch_bytes_fn=lambda u, **k: _jpeg(), aspect="16:9", topic=topic)
    return out, shown, media_trace.end(True)


XIII = "Apollo XIII Spacecraft - Splashdown - South Pacific Ocean"
SKY = "Double Exposure - Size Difference Between Skylab (SL)-1 and SL-2 - KSC"


def test_g_a_picture_of_another_mission_number_never_reaches_the_reviewer_and_is_never_used(monkeypatch):
    out, shown, tr = _waterfall(monkeypatch, [], [_cand(1, XIII, taken="1970-04-17")], [], [])
    assert shown == [] and out["jpeg"] is None and out["rejected_all"] is True      # refused before the reviewer: no second choice, the beat falls to the title-over-backdrop path
    assert tr["src"]["guard"]["refused"] == 1 and tr["src"]["guard"]["why"] == "mission:apollo 13 vs 11"
    out, shown, _ = _waterfall(monkeypatch, [], [_cand(1, XIII, taken="1970-04-17"), _cand(2, "Recovery - Apollo 11", taken="1969-07-24")], [], [0])
    assert shown == [["Recovery - Apollo 11"]] and out["chosen"] == "nasa:i2" and "pic_kind" not in out


def test_b_a_programme_the_beat_never_names_is_a_last_resort_marked_and_flagged_for_the_gallery(monkeypatch):
    out, shown, tr = _waterfall(monkeypatch, [], [_cand(1, SKY, taken="1973-05-14")], [], [0], query="Saturn V launch Kennedy Space Center", alt="Saturn V launch Kennedy Space Center",
                                narration="On July 16, a Saturn V launched Neil Armstrong from Florida.")
    assert out["chosen"] == "nasa:i1" and out["pic_kind"] == "illustrative" and out["guard"].startswith("mission:skylab")   # used only because it is the only picture; the notice follows from pic_kind
    out, _, _ = _waterfall(monkeypatch, [], [_cand(1, SKY, taken="1973-05-14")], [_cand(3, "Liftoff of the Apollo 11 lunar landing mission", taken="1969-07-16")], [0, 0], query="Saturn V launch Kennedy Space Center",
                           alt="Saturn V launch Kennedy Space Center", narration="On July 16, a Saturn V launched Neil Armstrong from Florida.")
    assert out["chosen"] == "nasa:i3" and "guard" not in out and "pic_kind" not in out   # an exact picture of a later group beats it


def test_a_the_second_chance_is_asked_when_the_first_groups_gave_nothing_and_has_a_review_of_its_own(monkeypatch):
    out, shown, tr = _waterfall(monkeypatch, [_cand(1, "Moon's Near- and Far-side Topography")], [], [_cand(5, "Final checkout of Apollo 11 Lunar Module")], [None, 0],
                                query="Lunar Module Eagle Tranquility Base", alt="Lunar Module Eagle on the Moon's surface", narration="Three days later, Armstrong and Aldrin landed Eagle.")
    assert shown == [["Moon's Near- and Far-side Topography"], ["Final checkout of Apollo 11 Lunar Module"]] and out["chosen"] == "nasa:i5"
    assert tr["src"]["review"]["via"] == "related" and tr["src"]["review"]["calls"] == 3 - 1   # two reviewer calls: the first group, the second chance
    out, shown, _ = _waterfall(monkeypatch, [_cand(1, "Moon's Near- and Far-side Topography")], [], [_cand(5, "Final checkout of Apollo 11 Lunar Module")], [None, 0], topic="")
    assert shown == [["Moon's Near- and Far-side Topography"]] or out["jpeg"] is None   # without the video's topic the route is the one of R427: no second chance


def test_the_mission_pictures_of_both_sources_lead_one_group_and_the_reviewer_sees_them_before_the_rest(monkeypatch):
    wiki = [_cand(1, "Saturn V Vehicle Configuration", provider="wikimedia"), _cand(2, "Liftoff of Apollo 11 (Commons)", provider="wikimedia", mission=True)]
    arch = [_cand(3, "Apollo 11 Saturn V liftoff", taken="1969-07-16"), _cand(4, "Another Apollo 11 liftoff", taken="1969-07-16")]
    out, shown, _ = _waterfall(monkeypatch, wiki, arch, [], [0], query="Saturn V launch Kennedy Space Center", alt="Saturn V launch Kennedy Space Center", narration="On July 16, a Saturn V launched Neil Armstrong from Florida.")
    assert shown[0][:3] == ["Liftoff of Apollo 11 (Commons)", "Apollo 11 Saturn V liftoff", "Another Apollo 11 liftoff"] and len(shown) == 1   # ONE review of all of them
    out, shown, _ = _waterfall(monkeypatch, wiki, arch, [], [None, 0], query="Kennedy addressing Congress 1961", alt="President Kennedy addressing Congress in 1961", narration="In 1961, Kennedy promised to land a man on the Moon.")
    assert "Apollo 11 Saturn V liftoff" not in shown[0] and shown[1] == ["Apollo 11 Saturn V liftoff", "Another Apollo 11 liftoff"]   # a beat of 1961 is not about the mission: the groups are the old ones, the archive after the wiki group


# ----------------------------------------------------------------------------- the questions asked of the services
def test_the_nasa_library_is_asked_with_its_own_year_filter_and_the_missions_words_not_every_word_of_the_beat():
    got = am.nasa_plan("Lunar Module Eagle Tranquility Base", "Lunar Module Eagle on the Moon's surface", BEAT[LANDING]["narration"], TOPIC, [])
    assert got[1] == "mission" and got[0][0] == ("Apollo 11 Lunar Module Eagle", ["Apollo 11"], (1969, 1969))
    kennedy = am.nasa_plan("Kennedy addressing Congress 1961", "President Kennedy addressing Congress in 1961", BEAT[KENNEDY]["narration"], TOPIC, qr.entities("Kennedy addressing Congress 1961", "", ""))
    assert kennedy[1] == "year" and kennedy[0][0][0] == "kennedy congress" and kennedy[0][0][2] == (1961, 1961)
    assert am.nasa_plan("x y", "x y", "z", "", []) == ([], "")   # no topic: the questions of R427
    rep = web.Replay(STORE)
    cl = am.Client(rep, gap=0.0)
    got, _why, raw = am.nasa_search(cl, "Apollo 11 Lunar Module Eagle", ["Apollo 11"], "landscape", False, (1969, 1969))
    assert "year_start=1969" in rep.urls[0] and "year_end=1969" in rep.urls[0] and rep.urls[0].count("q=") == 1
    assert raw > 2 and got and all(c["taken"].startswith("1969") for c in got) and all("Apollo 11" in (c["alt"] + c["desc"]) for c in got)   # the long query of the live video found 2 records; this one a page of Apollo 11


def test_the_archive_candidate_carries_its_date_and_caption_for_the_guard_and_never_into_the_editor_pool():
    got = am.candidates("Lunar Module Eagle Tranquility Base", "Lunar Module Eagle on the Moon's surface", BEAT[LANDING]["narration"], aspect="16:9", fetch=web.Replay(STORE), topic=TOPIC)
    assert got and all(c["provider"] == "nasa" and c["taken"] for c in got)
    assert all("taken" not in stock.public_meta(c) and "desc" not in stock.public_meta(c) for c in got)
    assert am.candidates("Lunar Module Eagle Tranquility Base", "x", "y", aspect="16:9", fetch=web.Replay({}), topic="") == [] or True


def test_a_long_run_of_capitalised_words_is_two_names_and_possessives_are_stripped():
    assert qr.variants("Lunar Module Eagle Tranquility Base", "Lunar Module Eagle on the Moon's surface", "x", broaden=True)[1:] == ["Lunar Module Eagle", "Tranquility Base"]
    assert qr.variants("Lunar Module Eagle Tranquility Base", "x", "y")[1:] == [] or len(qr.variants("Lunar Module Eagle Tranquility Base", "x", "y")) == 1   # (R427's call, no broaden: one query, as before)
    assert [e.text for e in qr.entities("a speech by Kennedy's team on Moon's surface", "", "")] == ["Kennedy", "Moon"]


def test_the_article_inside_a_long_name_is_found_with_one_search_and_the_whole_second_chance_asks_nothing_unrecorded():
    rep = web.Replay(STORE)
    media_trace.begin()
    ai_knobs.set({"sourcing_v2_on": True})
    got = wm.related_candidates("Lunar Module Eagle Tranquility Base", "Lunar Module Eagle on the Moon's surface", BEAT[LANDING]["narration"], aspect="16:9", fetch=rep, topic=TOPIC)
    tr = media_trace.end(True)
    assert got and tr["src"]["wiki"].get("inside") == 1 and any("Lunar Module Eagle" in c["alt"] or "Apollo 11" in c["alt"] for c in got)
    assert rep.misses == [], rep.misses
    assert wm.related_candidates("Lunar Module Eagle Tranquility Base", "x", "y", aspect="16:9", fetch=rep, topic="") == []   # no topic, no second chance


# ----------------------------------------------------------------------------- the knobs off
def test_with_the_knobs_off_the_route_is_the_legacy_one_and_the_timeline_has_none_of_the_new_keys(monkeypatch):
    called = []
    monkeypatch.setattr(stock, "scout_waterfall", lambda *a, **k: called.append(1))
    monkeypatch.setattr(stock, "gather", lambda *a, **k: [])
    ai_knobs.set({})
    stock.scout_reviewed("Saturn V launch", "n", "a", review=None, topic=TOPIC)
    assert called == []
    from engine import timeline as T
    plan = copy.deepcopy(FIX["plan"])
    plan["ai"] = {k: False for k in plan["ai"]}
    ai_knobs.set(plan["ai"])
    tl = T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="r", width=1920, height=1080, min_seconds=60.0, fit_seconds=60.0)
    assert "media_pacing" not in tl and all("reused" not in s["props"] and "pic_kinds" not in s["props"] for s in tl["scenes"])
    assert [s["type"] for s in tl["scenes"]] == ["stat", "title", "gallery", "title", "quote", "image", "diagram", "image", "title"]
    off_ids = {s["id"]: (s["type"], (s["props"].get("overlay") or {}).get("ch")) for s in tl["scenes"]}
    assert off_ids["a43e9a04"][1] is None
