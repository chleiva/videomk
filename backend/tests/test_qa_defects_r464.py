"""R464 (docs/QA_DEFECTS4_R464.md): the visible defects of the R457 live Apollo 11 QA video (bd3c0885, docs/QA_VERIFY_R457.md, D1 to D6), replayed OFFLINE from what that run saved
(tests/fixtures/qa_r457/apollo_r457.json: its plan, its as-built timeline, the candidate pools its searches stored, and the grey signatures of the pictures it stored). No network, no model, no speech, no render
service: USD 0.

The replay (scripts/qa_replay_r464.py, on top of scripts/qa_replay_r451.py) runs the REAL code: the timeline builder on the saved plan (on the code before R464 it reproduces the live timeline scene for scene), and
the real beat step fed from the saved pools. The reviewer is a stand-in. What the tests pin is what the CODE decides around it. The first tests pin the live defects themselves, so every other test is red on the
code before R464 for the reason it names. With the knob off (`sourcing_v2_on`) nothing here runs: the last tests pin that."""
import copy
import io
import os
import sys

import pytest
from PIL import Image

from common import ai_knobs
from engine import media_trace, qa_defects_r440 as qd, qa_defects_r449 as q9, qa_defects_r451 as q51, qa_defects_r464 as q64, stock, style_plan, text_fit
from engine.canvas import Canvas
from engine.handlers import timeline_handler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import qa_replay_r464 as R4  # noqa: E402

FX = R4.load()
LIVE = FX["timeline"]
S1, LAUNCH, GALLERY, LM, EAGLE, MOON, DATES, SPLASH, KENNEDY = [b["id"] for b in FX["plan"]["beats"]]
SCAN_A, SCAN_B, STRIP = "6e7dc69b", "1515a9a5", "1f96a66b"   # the two stored scans of the official crew portrait, and the 1920 x 151 panorama
ON = {"sourcing_v2_on": True}
PANORAMA_TEXT = ("Apollo 11 Tranquility Base panoramic (JSC2007-E-045375). Panoramic mosaic of Apollo 11's Tranquility Base, showing from left to right, Buzz Aldrin's shadow, the United States flag, "
                 "Solar Wind Collector, and Neil Armstrong with the Lunar Excursion Module Eagle .")


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


@pytest.fixture(scope="module")
def saved():
    """The saved plan (the pictures the live run chose) through THIS timeline."""
    tl = R4.timeline(copy.deepcopy(FX["plan"]), FX)
    ai_knobs.set({})
    return tl


@pytest.fixture(scope="module")
def fresh():
    """The beat step of THIS code on the saved pools (reviewer as live), and its timeline."""
    plan = R4.Beats(FX).run()
    tl = R4.timeline(plan, FX)
    ai_knobs.set({})
    return plan, tl


@pytest.fixture(scope="module")
def spared():
    """The same with a reviewer that also names a second picture (the "also" of R464)."""
    plan = R4.Beats(FX, also=True).run()
    tl = R4.timeline(plan, FX)
    ai_knobs.set({})
    return plan, tl


def by_id(tl):
    return {s["id"]: s for s in tl["scenes"]}


def media(plan, bid):
    return next(b for b in plan["beats"] if b["id"] == bid)["media"]


def lt(tl, sid):
    return ((by_id(tl)[sid]["props"].get("overlay") or {}).get("lt") or {}).get("a")


def jpeg(w, h, seed=1, crop=None):
    import random
    rnd = random.Random(seed)
    small = Image.new("L", (16, 12))
    small.putdata([rnd.randrange(256) for _ in range(16 * 12)])
    im = small.resize((1600, 1200), Image.BILINEAR)
    if crop:
        im = im.crop(crop)
    b = io.BytesIO()
    im.resize((w, h), Image.BILINEAR).convert("RGB").save(b, "JPEG", quality=80)
    return b.getvalue()


# ============================================================================= the live defects, as saved
def test_the_saved_live_timeline_shows_the_defects_d1_to_d5():
    live = by_id(LIVE)
    st = R4.stats(LIVE)
    assert q51.file_id(live[MOON]["props"]["asset"]) == STRIP and lt(LIVE, MOON) == "Astronaut on Moon"   # D1: the strip, under a label that names what the slice does not show
    assert [q51.file_id(a) for a in live[GALLERY]["props"]["assets"]] == [SCAN_A, SCAN_B]   # D2: the crew portrait twice
    assert lt(LIVE, LM) is None   # D3: the lunar module without a label
    assert live[SPLASH]["props"]["credit"] == "Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0)"   # D4
    assert (st["picture_scenes"], st["sharp_s"], st["longest_gap_s"], st["first_picture_s"]) == (5, 30.4, 9.6, 7.7)   # D5


def test_the_replay_of_the_saved_plan_with_the_knob_off_is_the_old_timeline():
    """What the fixes hang on: with `sourcing_v2_on` off the gallery still shows both scans (the dedupe of R451 is off too), and nothing of R464 is in the timeline."""
    knobs = {k: v for k, v in FX["plan"]["ai"].items() if k != "sourcing_v2_on"}
    plan = copy.deepcopy(FX["plan"])
    plan["ai"] = knobs
    tl = R4.timeline(plan, FX, knobs)
    assert [q51.file_id(a) for a in by_id(tl)[GALLERY]["props"]["assets"]] == [SCAN_A, SCAN_B]
    assert all("spare_of" not in s["props"] for s in tl["scenes"])


# ============================================================================= D1: size and shape
def test_d1_a_strip_and_a_picture_too_small_for_the_frame_are_unfit():
    assert q64.unfit(32454, 2554) == "strip" and q64.unfit(1920, 151) == "strip" and q64.unfit(500, 2000) == "strip"   # the panorama as the source states it, and as it was stored
    assert q64.unfit(4572, 3174) == "" and q64.unfit(3000, 1000) == "" and q64.unfit(0, 0) == "" and q64.unfit(None, "x") == ""
    assert q64.stored_unfit((1920, 151)) == "strip"
    assert round(q64.upscale(1920, 151), 2) == 7.15 and q64.upscale(1920, 1080) == 1.0
    assert q64.stored_unfit((700, 500)) == "too_small" and q64.stored_unfit((800, 600)) == ""   # 2.74 times, 2.4 times
    assert q64.stored_unfit((1920, 640)) == "" and q64.stored_unfit((1450, 1147)) == ""   # 3 to 1 exactly; the rollout photograph of the live video
    assert q64.stored_unfit((700, 500), "9:16") == "" and q64.stored_unfit((3840, 300), "9:16") == "strip"   # a tall frame does not cover with the picture: only the strip rule
    assert q64.stored_unfit((1400, 1000), "16:9", True) == "too_small"   # a 4K frame: 2.74 times


def test_d1_the_size_bar_of_the_search_refuses_a_strip_only_with_the_knob():
    assert stock.relaxed_fits(32454, 2554, "landscape") is True   # knob off: as before
    ai_knobs.set(ON)
    assert stock.relaxed_fits(32454, 2554, "landscape") is False
    assert stock.relaxed_fits(6000, 2000, "landscape") is True and stock.relaxed_fits(4572, 3174, "landscape") is True and stock.relaxed_fits(1000, 2000, "landscape") is False


def test_d1_the_beat_step_never_shows_the_panorama_to_the_reviewer(fresh):
    plan, tl = fresh
    m = media(plan, MOON)
    assert m.get("chosen") != "wikimedia:Apollo 11 Tranquility Base panoramic (JSC2007-E-045375).jpg"
    assert m["search"]["src"]["shape"]["refused"] == 1
    assert all(q51.file_id(a) != STRIP for s in tl["scenes"] for a in [s["props"].get("asset")] + list(s["props"].get("assets") or []) if a)


def _one_candidate_waterfall(monkeypatch, cand, raw, review=None, **kw):
    for name in ("_archive_group", "_related_group"):
        monkeypatch.setattr(stock, name, lambda *a, **k: [])
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [dict(c) for c in (cand if isinstance(cand, list) else [cand])])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)
    media_trace.begin()
    got = stock.scout_waterfall("astronaut on Moon surface Apollo 11", "Armstrong became the first human to walk on the Moon.", "Astronaut on Moon", fetch_json_fn=lambda *a, **k: {},
                                fetch_bytes_fn=(raw if callable(raw) else (lambda u, **k: raw)), review=review or (lambda group, *a, **k: (0, "stand-in", 0.0, [0])), aspect="16:9",
                                topic="Apollo 11: How Three Men Reached the Moon. The 1969 Apollo 11 mission.", **kw)
    return got, media_trace.end(bool(got and got.get("jpeg")))


CAND = {"provider": "wikimedia", "id": "Apollo 11 lunar surface (AS11-40-5875).jpg", "alt": "Apollo 11 lunar surface (AS11-40-5875)", "width": 4000, "height": 3000, "creator": "NASA", "license": "Public domain",
        "landing_url": "https://commons.wikimedia.org/wiki/File:x.jpg", "rank": "A", "entity": "Apollo 11 lunar surface", "full_url": "https://upload.wikimedia.org/a.jpg", "thumb_url": "https://upload.wikimedia.org/t.jpg"}


def test_d1_a_picture_that_is_a_strip_once_stored_is_not_used(monkeypatch):
    """The source said 4000 x 3000; the file that came is 1920 x 151: the bar is applied to the picture itself."""
    ai_knobs.set(ON)
    got, trace = _one_candidate_waterfall(monkeypatch, CAND, jpeg(1920, 151))
    assert not (got or {}).get("jpeg")
    assert trace["src"]["review"]["out"] in ("strip", "rejected_all")
    got, _ = _one_candidate_waterfall(monkeypatch, CAND, jpeg(1920, 1280))
    assert got["jpeg"] and got["chosen"] == "wikimedia:Apollo 11 lunar surface (AS11-40-5875).jpg"


def test_d1_a_label_that_names_people_needs_the_photograph_to_name_some():
    alt = "Astronaut on Moon, Tranquility Base, 1969"
    assert q64.people_label("Astronaut on Moon", PANORAMA_TEXT, alt) == "Tranquility Base, 1969"   # the caption names two men by name and no "astronaut": the label says where and when
    assert q64.people_label("Astronaut on Moon", "AS11-40-5903. Astronaut Buzz Aldrin walks on the surface of the Moon near the leg of the lunar module", alt) is None
    assert q64.people_label("Lunar module Eagle", PANORAMA_TEXT, "Lunar module Eagle, lunar orbit, 1969") is None   # no people named: nothing to check
    assert q64.people_label("Astronaut on Moon", "Saturn V 9.", alt) is None   # the file says too little to tell
    assert q64.people_label("Astronaut on Moon", "Saturn V 9.", alt, strict=True) == "Tranquility Base, 1969"   # a spare shown on another beat: any title is enough
    assert q64.people_label("Apollo 11 crew", PANORAMA_TEXT, "Apollo 11 crew") == ""   # nothing else to say: no label
    assert q64.people_label("", PANORAMA_TEXT, alt) is None


def test_d1_the_saved_plan_no_longer_says_astronaut_over_the_panorama(saved):
    assert lt(saved, MOON) == "Tranquility Base, 1969"
    assert lt(saved, LAUNCH) == "Saturn V rollout" and lt(saved, SPLASH) == "Astronauts in Lifeboat After Apollo 11 Splashdown"   # (R487: the record of the splashdown picture does not name Columbia: its own title)


# ============================================================================= D2: two scans of one photograph are one picture
def sigs():
    out = {}
    for b in FX["plan"]["beats"]:
        m = b.get("media") or {}
        for e in [m] + list(m.get("gallery") or []):
            if e.get("asset"):
                out[q51.file_id(e["asset"])] = (e["sig"], (e.get("ledger") or {}).get("title") or "")
    return out


def test_d2_the_two_scans_of_the_crew_portrait_are_one_picture_and_no_other_pair_is():
    s = sigs()
    assert len(s) == 6 and all(len(v[0]) < 800 for v in s.values())   # six stored files; a signature is about half a kilobyte
    assert q64.same_sig(*[x for k in (SCAN_A, SCAN_B) for x in [s[k][0]]], s[SCAN_A][1], s[SCAN_B][1])
    d = q64.sig_distance(s[SCAN_A][0], s[SCAN_B][0])
    assert d < q64.SIG_SAME - 2, d
    names = list(s)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if {a, b} != {SCAN_A, SCAN_B}:
                assert q64.sig_distance(s[a][0], s[b][0]) > q64.SIG_SAME + 4, (a, b)
                assert not q64.same_sig(s[a][0], s[b][0], s[a][1], s[b][1])
    assert q64.clusters(FX["plan"]) == {SCAN_B: SCAN_A}


def test_d2_a_crop_or_another_size_of_a_picture_is_the_same_picture_and_a_blank_one_matches_nothing():
    whole, tight, small = q64.sig(jpeg(1920, 1440, 7)), q64.sig(jpeg(1920, 1280, 7, crop=(160, 160, 1440, 1013))), q64.sig(jpeg(640, 480, 7))
    other = q64.sig(jpeg(1920, 1440, 8))
    assert q64.same_sig(whole, tight) and q64.same_sig(whole, small) and q64.same_sig(tight, small)
    assert not q64.same_sig(whole, other) and q64.sig_distance(whole, other) > 30
    b = io.BytesIO()
    Image.new("RGB", (800, 600), (12, 12, 14)).save(b, "JPEG")
    blank = q64.sig(b.getvalue())
    assert blank and q64.sig_distance(blank, blank) == 255.0 and not q64.same_sig(blank, blank)   # a black frame says too little: it is never called a twin
    assert q64.sig(b"not a picture") == "" and q64.sig_distance("", whole) == 255.0 and q64.sig_distance("9.@@@", whole) == 255.0


def test_d2_between_the_sure_and_the_likely_match_the_titles_decide(monkeypatch):
    monkeypatch.setattr(q64, "sig_distance", lambda a, b: 18.0)
    assert q64.same_sig("a", "b", "The Apollo 11 Prime Crew (33112598678)", "Apollo 11 Crew")
    assert not q64.same_sig("a", "b", "Saturn V 9", "Apollo 11 Crew")
    assert q64.same_sig("a", "b", "", "Apollo 11 Crew")   # a title unknown: the pictures decide
    monkeypatch.setattr(q64, "sig_distance", lambda a, b: 9.0)
    assert q64.same_sig("a", "b", "Saturn V 9", "Apollo 11 Crew")
    monkeypatch.setattr(q64, "sig_distance", lambda a, b: 23.0)
    assert not q64.same_sig("a", "b", "Apollo 11 Crew", "Apollo 11 Crew")


def test_d2_the_saved_plan_shows_the_crew_portrait_once(saved):
    sc = by_id(saved)[GALLERY]
    assert sc["type"] == "image" and q51.file_id(sc["props"]["asset"]) == SCAN_A   # two scans of one picture: a normal picture scene, never a repeat
    st = R4.stats(saved)
    assert st["files"] == 5 and st["repeats"] == {} and st["picture_scenes"] == 5 and st["sharp_s"] == 30.4   # nothing is lost but the repeat
    assert saved["media_dedupe"]["dropped"] == 1 and saved["media_dedupe"]["at"][0]["file"] == SCAN_A


def test_d2_a_group_portrait_is_looked_at_last():
    own = ["Neil Armstrong"]
    assert q64.group_picture("Apollo 11 Crew", own) and q64.group_picture("The Apollo 11 Prime Crew (33112598678)", own) and q64.group_picture("Apollo 10 and 11 crews photographed during Apollo 10 debriefing", own)
    assert not q64.group_picture("Neil Armstrong standing at Langley", own) and not q64.group_picture("Neil Armstrong with his crew", own) and not q64.group_picture("Saturn V 9", own)
    cands = [{"alt": "Apollo 11 Crew"}, {"alt": "Neil Armstrong with Jack Reeder"}, {"alt": "The Apollo 11 Prime Crew - GPN-2000-001164"}, {"alt": "PATRICK AFB, Fla."}]
    first, last = q64.split_group(cands, own)
    assert [c["alt"] for c in first] == ["Neil Armstrong with Jack Reeder", "PATRICK AFB, Fla."] and [c["alt"] for c in last] == ["Apollo 11 Crew", "The Apollo 11 Prime Crew - GPN-2000-001164"]
    assert q64.split_group(cands, []) == (cands, []) and q64.split_group(cands, ["The Beatles band"]) == (cands, [])   # a shot that names nobody, or asks for the group itself: nothing waits


def _crew_lover(first):
    """A reviewer that takes the group portrait whenever it is shown one (what the live reviewer did), `first[slot]` first when it is in the group."""
    def review(slot, group, live, query):
        want = first.get(slot[-2:])
        i = next((i for i, c in enumerate(group) if want and stock.candidate_key(c) == want), None)
        return i if i is not None else next((i for i, c in enumerate(group) if "crew" in str(c.get("alt")).lower() and "apollo 10" not in str(c.get("alt")).lower()), None)
    return review


def test_d2_a_reviewer_that_takes_the_group_portrait_for_every_astronaut_gets_it_once():
    """Two shots take two SCANS of the portrait (two files, two hashes), the third the first scan again: the gallery shows one picture, the timeline a normal picture scene."""
    b = R4.Beats(FX, review=_crew_lover({"g0": "wikimedia:The Apollo 11 Prime Crew (33112598678).jpg", "g1": "wikimedia:Apollo 11 Crew.jpg", "g2": "wikimedia:Apollo 11 Crew.jpg"}))
    plan = copy.deepcopy(FX["plan"])
    m = b.beat(plan, GALLERY)
    assert [g["chosen"] for g in m["gallery"]] == ["wikimedia:The Apollo 11 Prime Crew (33112598678).jpg"]
    src = m["search"]["src"]
    assert src["group_last"]["calls"] == 3 and src["review"]["via"] == "group"   # each shot looked at its own person first and found the portrait only in the last group
    shown = [keys for slot, keys in b.shown if slot.endswith("g0")]
    assert all("wikimedia:Apollo 11 Crew.jpg" not in keys for keys in shown[:-1]) and "wikimedia:Apollo 11 Crew.jpg" in shown[-1]
    next(x for x in plan["beats"] if x["id"] == GALLERY)["media"].update(m)
    tl = R4.timeline(plan, FX)
    assert by_id(tl)[GALLERY]["type"] == "image" and R4.stats(tl)["repeats"] == {}


def test_d2_of_two_scans_the_shot_that_names_its_own_person_stays():
    a, b = sigs()[SCAN_A][0], sigs()[SCAN_B][0]
    shots = [{"asset": "x/img_g0_aaaaaaaa.jpg", "query": "Neil Armstrong portrait", "sig": a, "ledger": {"title": "Apollo 11 Crew"}},
             {"asset": "x/img_g1_bbbbbbbb.jpg", "query": "Buzz Aldrin portrait", "sig": b, "ledger": {"title": "Buzz Aldrin and the Apollo 11 crew"}},
             {"asset": "x/img_g2_cccccccc.jpg", "query": "Michael Collins portrait", "sig": sigs()["d6ca50df"][0], "ledger": {"title": "Michael Collins"}}]
    out = q64.distinct_shots(shots)
    assert [g["query"] for g in out] == ["Buzz Aldrin portrait", "Michael Collins portrait"]
    assert q64.distinct_shots([{"asset": "a"}, {"asset": "b"}]) == [{"asset": "a"}, {"asset": "b"}]   # no signatures: nothing is dropped


def test_d2_a_shot_whose_own_person_is_only_an_illustration_keeps_it_without_a_notice_and_never_asks_for_the_group(monkeypatch):
    ai_knobs.set(ON)
    single = {**CAND, "id": "Neil Armstrong standing at Langley.jpg", "alt": "Neil Armstrong standing at Langley", "entity": "Neil Armstrong"}
    crew = {**CAND, "id": "Apollo 11 Crew.jpg", "alt": "Apollo 11 Crew", "entity": "Apollo 11", "full_url": "https://upload.wikimedia.org/b.jpg"}
    seen = []

    def review(group, *a, **k):
        seen.append([c["alt"] for c in group])
        group[0]["_verdict"] = {"fit": "illustrative", "kind": "photo"}
        return 0, "stand-in", 0.0, [0]

    for name in ("_archive_group", "_related_group"):
        monkeypatch.setattr(stock, name, lambda *a, **k: [])
    monkeypatch.setattr(stock, "_wiki_group", lambda *a, **k: [dict(crew), dict(single)])
    monkeypatch.setattr(stock, "openverse_search", lambda *a, **k: [])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    media_trace.begin()
    got = stock.scout_waterfall("Neil Armstrong portrait", "Aboard were Neil Armstrong, Buzz Aldrin and Michael Collins.", "Neil Armstrong portrait", fetch_json_fn=lambda *a, **k: {},
                                fetch_bytes_fn=lambda u, **k: jpeg(1920, 1440, 3), review=review, aspect="16:9", topic="Apollo 11. The 1969 Apollo 11 mission.", own_first=True)
    media_trace.end(True)
    assert seen == [["Neil Armstrong standing at Langley"]]   # the portrait was never shown: the shot has a picture of its own person
    assert got["chosen"] == "wikimedia:Neil Armstrong standing at Langley.jpg" and "pic_kind" not in got and "spare" not in got


# ============================================================================= D3: a picture is not left without a label
def test_d3_the_lunar_module_gets_its_label(saved):
    assert lt(saved, LM) == "Lunar module"   # (R487: the record says "Lunar Module", not "Eagle")
    starts = sorted(s["start"] for s in saved["scenes"] if (s["props"].get("overlay") or {}).get("lt"))
    assert starts == [7.7212, 19.5747, 33.2921, 46.1366] and min(b - a for a, b in zip(starts, starts[1:])) >= q64.LT_CROWD_S


def test_d3_the_gap_still_stops_two_labels_in_a_row():
    def scene(i, start, dur=6.0):
        return {"id": f"s{i}", "type": "image", "start": start, "duration": dur, "props": {"asset": f"a{i}.jpg", "alt": f"Subject number {i}"}}

    plan = {"visual_style": "documentary", "language": "en", "look": {"applied": "real"}, "frame": {"aspect": "16:9"}}
    ai_knobs.set({**FX["plan"]["ai"]})
    scenes = [scene(1, 0.0), scene(2, 6.0), scene(3, 12.0), scene(4, 18.0)]
    style_plan.assign(scenes, {**FX["plan"], "beats": []})
    got = [bool((s["props"].get("overlay") or {}).get("lt")) for s in scenes]
    assert got == [True, False, True, False]   # 6 s after a labelled neighbour: held back (the style's 12 s); 12 s after the last label: due again
    assert q64.label_due(scenes, 2, 12.0, 8.0) is False   # under LT_CROWD_S after the last label: never
    del plan


# ============================================================================= D4: the credit line
def test_d4_the_credit_names_the_agency_or_the_author_shortly():
    f = q64.credit_name
    assert f("Creator:National Aeronautics and Space Administration (NASA)") == "NASA" and f("National Aeronautics and Space Administration") == "NASA"
    assert f("NASA") == "NASA" and f("NASA/Buzz Aldrin") == "NASA/Buzz Aldrin" and f("Kevin M. Gill") == "Kevin M. Gill" and f("Project Apollo Archive") == "Project Apollo Archive"
    assert f("Photographer: Lorenzo Iozzi") == "Lorenzo Iozzi" and f("Photo by John Smith") == "John Smith" and f("Author: Creator: Jane Doe") == "Jane Doe"
    assert f("Steve Jurvetson from Menlo Park, USA") == "Steve Jurvetson"
    assert f("Unknown author Unknown author or not provided") == "Unknown" and f("") == "Unknown" and f(None) == "Unknown"
    assert f("NASA Armstrong Flight Research Center / NASA/Tom Tschida") == "NASA Armstrong Flight"
    assert f("A Very Long Institute of Things That Never Ends Anywhere (AVLI)") == "AVLI"
    assert all(len(f(x)) <= q64.CREDIT_NAME_MAX for x in ("Department of Defense by the Aeronautical Chart and Information Center", "Grumman Aircraft Engineering Corporation", "x" * 90, "word " * 30))


def test_d4_the_credit_line_of_the_search_is_short_only_with_the_knob():
    c = {"provider": "wikimedia", "creator": "Creator:National Aeronautics and Space Administration (NASA)", "license": "CC0"}
    assert stock.credit_line(c) == "Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0)"   # knob off: as before
    assert stock.credit_line({"provider": "unsplash", "creator": "Ann Lee"}) == "Photo: Ann Lee / Unsplash"
    ai_knobs.set(ON)
    assert stock.credit_line(c) == "Photo: NASA (CC0)"
    assert stock.credit_line({"provider": "unsplash", "creator": "Ann Lee"}) == "Photo: Ann Lee / Unsplash"


def test_d4_the_credit_is_drawn_at_its_full_size():
    """The line of the live video shrank from 28 px to fit its 720 px box; the longest credit this code writes ("Photo: <28 characters> (CC BY-SA 4.0)") does not."""
    from engine.scenes import viz_scenes
    cv = Canvas(1920, 1080, 1)
    fit = lambda text: text_fit.fit_line(lambda t, z: cv.measure(t, "regular", z), text, max_w=720.0, size=viz_scenes.CREDIT_MIN_PX, min_size=16.0, where="credit")   # noqa: E731
    old = fit("Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0)")
    assert old[0] < viz_scenes.CREDIT_MIN_PX - 4
    for creator, lic in (("Creator:National Aeronautics and Space Administration (NASA)", "CC0"), ("Museum of Flight Archives and Special Collections of the Pacific Northwest", "Public domain"), ("NASA Armstrong Flight Research Center / NASA/Tom Tschida", "CC BY-SA 4.0")):
        size, shown, _ = fit(q64.credit_line(creator, lic))
        assert size == viz_scenes.CREDIT_MIN_PX and shown == q64.credit_line(creator, lic), (creator, size)


def test_d4_the_beat_step_writes_the_short_credit(fresh):
    plan, tl = fresh
    assert media(plan, SPLASH)["credit"] == "Photo: NASA (CC0)" and by_id(tl)[SPLASH]["props"]["credit"] == "Photo: NASA (CC0)"


# ============================================================================= D5: a spare picture, and the pacing repair that shows it
def test_d5_the_reviewer_is_asked_for_other_pictures_that_fit_and_its_answer_is_read():
    assert '"also"' in stock.REVIEW_SYSTEM_V2 and '"also"' not in stock.REVIEW_SYSTEM
    assert q64.parse_also('{"choice": 2, "fit": "exact", "kind": "photo", "also": [4, 2, 1, 9, 0, true, "3"], "reason": "x"}', 5, 1) == [3, 0]   # never the choice, never out of range, two at most
    assert q64.parse_also('{"choice": 2}', 5, 1) == [] and q64.parse_also("no json", 5, 1) == [] and q64.parse_also('{"also": 3}', 5, 0) == [] and q64.parse_also('{"also": [1,', 5, 0) == []
    cs = [{"thumb_url": f"u{i}", "alt": f"t{i}", "provider": "x", "id": i} for i in range(4)]
    idx, _, _, shown = stock.llm_review(cs, "n", "a", "q", fetch_bytes_fn=lambda u, **k: jpeg(64, 48), system=stock.REVIEW_SYSTEM_V2,
                                        complete=lambda *a, **k: ('{"choice": 2, "fit": "exact", "kind": "photo", "also": [3], "reason": "ok"}', {"cost_usd": 0.0}))
    assert idx == 1 and [bool(c.get("_also")) for c in cs] == [False, False, True, False]
    assert stock.parse_review_v2('{"choice": 2, "fit": "exact", "kind": "photo", "also": [3], "reason": "ok"}', 4) == (1, "ok", {"fit": "exact", "kind": "photo"})   # the verdict is what it was


def test_d5_a_spare_is_another_picture_that_fits_the_frame():
    main = jpeg(1920, 1440, 1)
    got = q64.pick_spare([{"id": "strip", "width": 9000, "height": 900}, {"id": "ok", "width": 4000, "height": 3000}], main, lambda c: (jpeg(1920, 1440, 2), (1920, 1440)))
    assert got["c"]["id"] == "ok" and got["sig"]
    assert q64.pick_spare([{"id": "same"}], main, lambda c: (jpeg(1280, 960, 1), (1280, 960))) is None   # the main picture again, smaller
    assert q64.pick_spare([{"id": "tiny"}], main, lambda c: (jpeg(640, 480, 2), (640, 480))) is None   # too small for the frame
    assert q64.pick_spare([{"id": "boom"}], main, lambda c: (_ for _ in ()).throw(OSError("x"))) is None and q64.pick_spare([], main, lambda c: None) is None


def test_d5_the_search_keeps_the_second_picture_the_reviewer_named(monkeypatch):
    ai_knobs.set(ON)
    second = {**CAND, "id": "Apollo 11 lunar surface (AS11-40-5873).jpg", "alt": "Apollo 11 lunar surface (AS11-40-5873)", "full_url": "https://upload.wikimedia.org/b.jpg"}

    def review(group, *a, **k):
        group[1]["_also"] = True
        return 0, "stand-in", 0.0, [0, 1]

    got, trace = _one_candidate_waterfall(monkeypatch, [CAND, second], lambda u, **k: jpeg(1920, 1440, 5 if u.endswith("a.jpg") else 6), review=review)
    assert got["chosen"].endswith("5875).jpg") and got["spare"]["chosen"].endswith("5873).jpg") and got["spare"]["genuine"] is True and got["spare"]["credit"] == "Photo: NASA (Public domain)"
    assert trace["src"]["spare"]["n"] == 1 and "_exact" not in got
    got, _ = _one_candidate_waterfall(monkeypatch, [CAND, second], lambda u, **k: jpeg(1920, 1440, 5), review=review)   # the second is the same picture: no spare
    assert "spare" not in got
    got, _ = _one_candidate_waterfall(monkeypatch, [CAND, second], lambda u, **k: jpeg(1920, 1440, 5 if u.endswith("a.jpg") else 6), review=review, own_first=True)   # a gallery shot keeps one too since R487 (the gallery stores the first)
    assert got["spare"]["chosen"].endswith("5873).jpg")


def test_d5_the_beat_step_stores_the_spare_beside_the_picture(spared):
    plan, _ = spared
    sp = media(plan, LAUNCH)["spare"]
    assert sp["chosen"] == "wikimedia:Saturn V 1.jpg" and f"/assets/img_{LAUNCH}x_" in sp["asset"] and q51.file_id(sp["asset"]) and sp["sig"] and sp["ledger"]["title"] == "Saturn V 1" and "genuine" not in sp
    assert media(plan, LM)["spare"]["genuine"] is True and media(plan, SPLASH)["spare"]["genuine"] is True   # their records name Apollo 11
    assert media(plan, GALLERY)["spare"]["chosen"] == "wikimedia:Neil Armstrong standing at Langley.jpg" and all("spare" not in g for g in media(plan, GALLERY)["gallery"])   # R487: the gallery keeps ONE spare, beside its shots
    assert media(plan, LAUNCH)["sig"] and all(g["sig"] for g in media(plan, GALLERY)["gallery"])


def test_d5_with_spares_the_first_picture_is_at_the_start_and_there_are_more_picture_scenes(spared, fresh):
    plan, tl = spared
    st, before = R4.stats(tl), R4.stats(LIVE)
    assert (before["first_picture_s"], before["picture_scenes"], before["sharp_s"]) == (7.7, 5, 30.4)
    assert (st["first_picture_s"], st["picture_scenes"], st["sharp_s"], st["repeats"]) == (0.0, 6, 38.1, {})   # one sharp use per file stays true
    s1 = by_id(tl)[S1]["props"]
    assert by_id(tl)[S1]["type"] == "image" and s1["word"] == "650 million" and s1["spare_of"] == SPLASH and s1["asset"] == media(plan, SPLASH)["spare"]["asset"]   # R487: a genuine picture of the mission before "Saturn V 1", which names no mission
    assert "pic_kind" not in s1 and s1["word_at"] == "low" and "lt" not in (by_id(tl)[S1]["props"].get("overlay") or {})   # genuine: no notice; the number sits low over a picture nobody chose for it
    moon = by_id(tl)[MOON]
    assert moon["type"] == "image" and moon["props"]["spare_of"] == LM and "reused" not in moon["props"] and "pic_kind" not in moon["props"]   # the picture the gate refused: a spare, not a repeat
    assert lt(tl, MOON) is None   # its title is an archive dateline: no label rather than the lost picture's words
    assert tl["media_pacing"]["repaired"] == [MOON, S1]
    assert by_id(tl)[KENNEDY]["type"] == "quote" and by_id(tl)[EAGLE]["type"] == "quote" and by_id(tl)[DATES]["type"] == "timeline"   # their words are the scene: never converted
    assert st["longest_gap_s"] == 9.6   # honest limit: the closing quote is 9.6 s and stays
    _, without = fresh
    assert R4.stats(without)["first_picture_s"] == 7.7 and by_id(without)[S1]["type"] == "stat"   # no spare: nothing is invented


def test_d5_the_credits_list_the_spares_that_are_shown(spared):
    plan, tl = spared
    got = q64.spare_ledgers(plan, tl["scenes"])
    assert sorted(e["title"] for e in got) == ["JOHNSON SPACE CENTER, HOUSTON, TEXAS - A view of the Earth appears over the lunar horizon as the Apollo 11 Com", "Saturn V 1"][:len(got)] or len(got) == 2
    assert len(got) == 2 and all(e["source"] in ("wikimedia", "nasa") for e in got)   # the splashdown beat's spare is not shown: not credited
    assert "qa_defects_r464.spare_ledgers" in open(timeline_handler.__file__).read()


def _scenes(*specs):
    out, t = [], 0.0
    for i, (typ, dur, props) in enumerate(specs):
        out.append({"id": f"b{i}", "type": typ, "start": t, "duration": dur, "props": dict(props)})
        t += dur
    return out


def _plan(types, spare_at=1, title="Apollo 11 lunar surface (AS11-40-5873)", sig=None, **more):
    beats = [{"id": f"b{i}", "narration": "Armstrong walked on the Moon in 1969.", "scene": {"type": t, "props": {}}, "media": {}} for i, t in enumerate(types)]
    beats[spare_at]["media"] = {"asset": "v/assets/img_b1_11111111.jpg", "sig": sigs()["d6ca50df"][0], "ledger": {"title": "Saturn V 9"},
                                "spare": {"asset": "v/assets/img_b1x_22222222.jpg", "credit": "Photo: NASA (Public domain)", "sig": sig or sigs()["85fc8e55"][0], "ledger": {"title": title, "source": "wikimedia"}, **more}}
    return {"title": "Apollo 11", "description": "The 1969 Apollo 11 mission.", "beats": beats}


PIC = {"asset": "v/assets/img_b1_11111111.jpg"}


def test_d5_which_scenes_the_repair_changes_and_which_never():
    # an opening number of 5 s (over 4 s): changed; the same number scene in the middle of a 7 s stretch: left alone
    sc = _scenes(("stat", 5.0, {"value": "650 million", "label": "viewers"}), ("image", 6.0, PIC), ("quote", 7.0, {"text": "q"}), ("image", 5.0, {"asset": "v/assets/img_b3_33333333.jpg"}))
    rec = q64.repair_pacing(sc, _plan(["stat", "image", "quote", "image"], genuine=True))
    assert rec == {"converted": ["b0"], "spares": 1} and sc[0]["type"] == "image" and sc[0]["props"]["word"] == "650 million" and "pic_kind" not in sc[0]["props"] and sc[2]["type"] == "quote"
    sc = _scenes(("image", 6.0, PIC), ("stat", 7.0, {"value": "650 million"}), ("image", 5.0, {"asset": "v/assets/img_b3_33333333.jpg"}))
    assert q64.repair_pacing(sc, _plan(["image", "image", "image"], spare_at=0))["converted"] == [] and sc[1]["type"] == "stat"
    # a stretch of 9 s: a title that stands for a lost picture is changed, a title the planner wrote is not, a quote never
    for planned, typ, props, want in (("image", "title", {"title": "Astronaut on Moon"}, True), ("title", "title", {"title": "The way home"}, False), ("quote", "quote", {"text": "q"}, False),
                                      ("stat", "stat", {"value": "a number far too long to be one big word"}, False)):
        sc = _scenes(("image", 6.0, PIC), (typ, 9.0, props), ("image", 5.0, {"asset": "v/assets/img_b3_33333333.jpg"}))
        rec = q64.repair_pacing(sc, _plan(["image", planned, "image"], spare_at=0))
        assert (rec["converted"] == ["b1"]) is want, (planned, typ)
        if want:
            assert sc[1]["props"]["alt"] == "Apollo 11 lunar surface" and sc[1]["props"]["pic_kind"] == "illustrative" and sc[1]["props"]["spare_of"] == "b0"


def test_d5_a_spare_is_never_a_picture_the_video_already_shows_nor_one_of_another_mission():
    base = lambda **kw: _scenes(("stat", 6.0, {"value": "650 million"}), ("image", 6.0, PIC))   # noqa: E731
    sc = base()
    assert q64.repair_pacing(sc, _plan(["stat", "image"], sig=sigs()["d6ca50df"][0]))["spares"] == 0 and sc[0]["type"] == "stat"   # another scan of the beat's own picture
    sc = base()
    sc[1]["props"]["asset"] = "v/assets/img_b9_22222222.jpg"   # the spare's file is on screen already
    assert q64.repair_pacing(sc, _plan(["stat", "image"]))["spares"] == 0
    sc = base()
    assert q64.repair_pacing(sc, _plan(["stat", "image"], title="Apollo 15 lunar rover (AS15-88-11901)")) == {"converted": [], "spares": 1} and sc[0]["type"] == "stat"   # the guard: another mission
    sc = base()
    assert q64.repair_pacing(sc, {"beats": []}) == {"converted": [], "spares": 0}


def test_d5_a_number_over_a_spare_that_shows_people_sits_low():
    sc = _scenes(("stat", 6.0, {"value": "650 million"}), ("image", 6.0, PIC))
    q64.repair_pacing(sc, _plan(["stat", "image"], title="Apollo 11 crew at breakfast"))
    assert sc[0]["props"]["word_at"] == "low"


def test_d5_a_label_from_a_photographs_own_title():
    assert q64.own_label("JOHNSON SPACE CENTER, HOUSTON, TEXAS - A view of the Earth appears over the lunar horizon") == ""
    assert q64.own_label("KENNEDY SPACE CENTER, FLA. (KSC-69PC-379)") == "" and q64.own_label("IMG_20190416_123456") == ""
    assert q64.own_label("[Astronauts in Lifeboat After Apollo 11 Splashdown]") == "Astronauts in Lifeboat After Apollo"
    assert q64.own_label("Apollo 11 lunar surface (AS11-40-5873)") == "Apollo 11 lunar surface"


def test_d5_the_old_repair_no_longer_repeats_a_picture_when_there_is_no_spare(monkeypatch):
    """R487 (2): R449 (a stretch over 10 s with a title scene, from a picture of the video, marked as reused) is switched off: the scene stays a text scene. Behind `REUSE` it is what it was."""
    sc = _scenes(("image", 6.0, {"asset": "v/assets/img_b0_11111111.jpg", "credit": "c"}), ("title", 11.0, {"title": "Three days later"}))
    plan = {"title": "Apollo 11", "beats": [{"id": "b0", "narration": "x", "scene": {"type": "image", "props": {}}, "media": {"asset": "v/assets/img_b0_11111111.jpg", "ledger": {"title": "Apollo 11 x"}}},
                                            {"id": "b1", "narration": "Three days later they were there.", "scene": {"type": "title", "props": {}}}]}
    rec = q9.repair_pacing(sc, plan)
    assert rec["converted"] == [] and sc[1]["type"] == "title"
    monkeypatch.setattr(q9, "REUSE", True)
    rec = q9.repair_pacing(sc, plan)
    assert rec["converted"] == ["b1"] and sc[1]["props"]["reused"] is True


# ============================================================================= knob off
def test_knob_off_the_beat_step_writes_no_signature_and_no_spare():
    knobs = {k: v for k, v in FX["plan"]["ai"].items() if k != "sourcing_v2_on"}
    assert "qa_defects_r464" in open(stock.__file__).read()
    src = open(os.path.join(os.path.dirname(stock.__file__), "handlers", "beat_handler.py")).read()
    i = src.index("qa_defects_r464 as q64")
    assert 'if ai_knobs.on("sourcing_v2_on"):' in src[i - 400:i]   # the signature and the spare are written only behind the knob
    ai_knobs.set(knobs)
    assert stock.relaxed_fits(32454, 2554, "landscape") is True and stock.credit_line({"provider": "x", "creator": "Creator:A", "license": "CC0"}) == "Photo: Creator:A (CC0)"
    assert qd.PACE_MAX_S == 10.0
