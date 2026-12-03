"""R424 (docs/MEDIA_INVARIANT_R424.md). Slice S2: the deterministic repair. A picture scene without verified media is retyped (a place becomes the existing map element), merged with a neighbour's verified
still, or becomes a title over a real backdrop; the narration is never dropped; nothing is bare. Deterministic: no model, no network, invented or sanitised content (the owner's 'All about india' plan text
and a reconstruction of the 'Explain WW2' picture queries from docs/MEDIA_SOURCING_FALLBACK_R422.md part 1.5: the WW2 plan itself was not saved)."""
import json
import os
import random

import pytest

from common import ai_knobs
from engine import media_contract as mc, media_repair as rep, timeline as timeline_mod

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424")


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def on():
    ai_knobs.set({"media_invariant_on": True})


def beat(bid, typ, props, narration="Something is said over this scene, in a few words.", **kw):
    return {"id": bid, "narration": narration, "scene": {"type": typ, "props": props}, **kw}


def info(asset=None, **kw):
    return {"duration": 4.0, "asset": asset, "silent": False, "audio_key": "a", **kw}


def plan_of(beats, **kw):
    return {"title": "T", "language": "en", "frame": {"aspect": "9:16"}, "beats": beats, **kw}


def build(beats, infos, missing=None, **kw):
    return timeline_mod.build_timeline(plan_of(beats, **kw), infos, video_id="v", width=1080, height=1920, media_missing=missing)


def img(bid, query="a quiet harbour at dawn", alt="Boats in a harbour", ken="in", **kw):
    return beat(bid, "image", {"image_query": query, "alt": alt, "ken_burns": ken}, **kw)


def india():
    return json.load(open(os.path.join(FIX, "india_plan.json")))


def ww2():
    return json.load(open(os.path.join(FIX, "ww2_plan.json")))


def legacy_and_repaired(plan, infos):
    ai_knobs.set({})
    legacy = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    on()
    fixed = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    ai_knobs.set({})
    return legacy, fixed


# ----------------------------------------------------------------------------- the owner's satellite scene
def test_the_satellite_scene_becomes_the_map_element_with_the_same_words_and_timing():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    legacy, fixed = legacy_and_repaired(plan, infos)
    a, b = legacy["scenes"][1], fixed["scenes"][1]
    assert a["type"] == "title" and a["props"]["title"] == "Satellite view of India and South Asia"   # the owner's screenshot
    assert b["type"] == "map" and b["props"]["mode"] == "focus" and b["props"]["focus"] == ["India", "South Asia"]
    assert set(b["props"]["resolved"]) >= {"any:india", "any:south asia"} or len(b["props"]["resolved"]) == 2   # drawn from our own geodata, resolved offline
    for k in ("id", "start", "duration", "audio_key", "words", "narration_offset"):   # the narration, its words and timing are exactly what they were
        assert a[k] == b[k], k
    assert fixed["media_contract"]["retyped"] == 1 and fixed["media_contract"]["actions"][0]["a"] == "map"


def test_every_other_scene_of_the_india_video_is_untouched():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    legacy, fixed = legacy_and_repaired(plan, infos)
    assert len(legacy["scenes"]) == len(fixed["scenes"]) == 19
    for k, (a, b) in enumerate(zip(legacy["scenes"], fixed["scenes"])):
        if k != 1:
            assert a == b, "scene %d changed" % k
    assert legacy["duration"] == fixed["duration"]


def test_the_repaired_india_timeline_has_no_picture_scene_without_media_and_no_bare_card():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    on()
    tl = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    assert mc.check_scenes(tl["scenes"], plan) == []
    assert mc.check(plan, infos) != []   # the plan itself is untouched (an edit derives the same repair again)
    assert plan["beats"][1]["scene"]["type"] == "image"


def test_a_map_budget_of_three_is_respected_the_fourth_place_scene_is_backdropped():
    plan = india()
    plan["beats"][3] = {**plan["beats"][3], "scene": {"type": "map", "props": {"mode": "focus", "focus": ["Nepal"]}}}   # a third map already in the plan: 3 of 3
    infos = timeline_mod.beat_info_from_plan(plan)
    on()
    tl = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    assert sum(1 for s in tl["scenes"] if s["type"] == "map") == 3   # not 4
    s = tl["scenes"][1]
    assert s["type"] in ("image", "title") and mc.check_scenes(tl["scenes"], plan) == []


# ----------------------------------------------------------------------------- place or not
@pytest.mark.parametrize("alt,query,names", [
    ("Satellite view of India and South Asia", "Indian subcontinent from space", ["India", "South Asia"]),
    ("Map of Europe", "Europe map", ["Europe"]),
    ("Poland on the map", "map of Poland", ["Poland"]),
    ("Japan and Korea from space", "East Asia satellite", ["East Asia"]),
])
def test_scenes_about_a_place_resolve_to_names(alt, query, names):
    assert rep.place_names({"alt": alt, "image_query": query}) == names
    assert rep.map_scene({"alt": alt, "image_query": query}) is not None


@pytest.mark.parametrize("alt,query", [
    ("Sandy beach in the Andaman Islands", "Andaman Islands tropical beach"),    # a place the bundled data does not know
    ("Indian army troops marching in a parade", "Indian army soldiers parade"),  # people
    ("Hitler portrait", "Hitler portrait 1933"),                                  # a person
    ("A turkey roast dinner", "turkey roast dinner"),                             # a common word that is also a country
    ("Pearl Harbor attack", "Pearl Harbor 1941"),                                 # an event the geodata does not place
    ("USS Missouri surrender ceremony", "USS Missouri 1945"),
    ("Tea garden terraces in Darjeeling", "Darjeeling tea plantation hills"),
    ("Soldiers in Poland", "soldiers in Poland 1939"),                            # a place named, but the scene is about people
])
def test_scenes_that_are_not_about_a_place_never_become_a_map(alt, query):
    assert rep.place_names({"alt": alt, "image_query": query}) == []
    assert rep.map_scene({"alt": alt, "image_query": query}) is None


# ----------------------------------------------------------------------------- merge
def test_a_lost_picture_merges_with_the_previous_verified_still_and_continues_its_motion():
    on()
    tl = build([img("b1", ken="in"), img("b2")], [info(asset="assets/a.jpg", credit="Photo: X"), info(no_photo=True)])
    s0, s1 = tl["scenes"]
    assert s1["type"] == "image" and s1["props"]["asset"] == "assets/a.jpg" and "credit" not in s1["props"]   # the credit already runs on its own scene
    assert s0["props"]["ken_burns"] == "in" and s1["props"]["ken_burns"] == "out"   # it ends where the neighbour ended: no jump at the cut
    assert tl["media_contract"]["merged"] == 1 and tl["media_contract"]["actions"][0] == {"id": "b2", "from": "image", "a": "merge", "with": "b1"}


@pytest.mark.parametrize("ken,opposite", [("in", "out"), ("out", "in"), ("left", "right"), ("right", "left")])
def test_the_merged_motion_continues_the_neighbours_in_every_direction(ken, opposite):
    on()
    tl = build([img("b1", ken=ken), img("b2")], [info(asset="assets/a.jpg"), info(no_photo=True)])
    assert tl["scenes"][1]["props"]["ken_burns"] == opposite


def test_a_lost_first_picture_merges_with_the_next_one_which_it_leads_into():
    on()
    tl = build([img("b1"), img("b2", ken="in")], [info(no_photo=True), info(asset="assets/a.jpg")])
    assert tl["scenes"][0]["props"]["asset"] == "assets/a.jpg" and tl["scenes"][0]["props"]["ken_burns"] == "out"   # ends at 1.0 where the next one starts


def test_a_picture_is_merged_at_most_twice_then_the_next_lost_scene_is_backdropped():
    on()
    tl = build([img("b1"), img("b2"), img("b3"), img("b4")], [info(asset="assets/a.jpg"), info(no_photo=True), info(no_photo=True), info(no_photo=True)])
    types = [s["type"] for s in tl["scenes"]]
    assert types == ["image", "image", "image", "title"] and tl["media_contract"]["merged"] == 2 and tl["media_contract"]["backdropped"] == 1


def test_a_chapter_start_is_never_merged_across():
    on()
    tl = build([img("b1"), img("b2", chapter="Part two")], [info(asset="assets/a.jpg"), info(no_photo=True)])
    assert tl["scenes"][1]["type"] == "title" and tl["scenes"][1]["props"]["backdrop"]["kind"] in ("photo", "clip", "loop", "gradient")   # resolved by S3
    tl = build([img("b1", chapter="Part one"), img("b2", chapter="Part two")], [info(no_photo=True), info(asset="assets/a.jpg")])
    assert tl["scenes"][0]["type"] == "title"   # the next beat starts a chapter: its picture does not run backwards


def test_footage_is_never_a_merge_source_a_clip_would_restart():
    on()
    tl = build([beat("b1", "clip", {"clip_query": "waves", "alt": "waves"}), img("b2")], [info(clip_asset="assets/c.mp4"), info(no_photo=True)])
    assert tl["scenes"][0]["type"] == "clip" and tl["scenes"][1]["type"] == "title"


def test_a_users_own_photo_keeps_its_contain_rule_when_it_continues():
    on()
    own = beat("b1", "image", {"image_query": "q", "alt": "a", "ken_burns": "in", "photo": "P1"})
    tl = build([own, img("b2")], [info(asset="assets/own.jpg", photo="P1"), info(no_photo=True)])
    assert tl["scenes"][1]["props"]["photo"] == "P1"   # shown whole, never a face cropped off (draw_image's rule for the person's own photos)


def test_a_clip_that_became_a_still_is_a_merge_source():
    on()
    tl = build([beat("b1", "clip", {"clip_query": "waves", "alt": "waves"}), img("b2")], [info(asset="assets/still.jpg"), info(no_photo=True)])
    assert tl["scenes"][1]["type"] == "image" and tl["scenes"][1]["props"]["asset"] == "assets/still.jpg"


# ----------------------------------------------------------------------------- backdrop (the last repair)
def test_with_no_neighbour_the_scene_is_a_title_over_a_backdrop_that_says_the_narration_not_the_alt():
    on()
    narration = "It stretches roughly three thousand kilometres from north to south. Then it narrows."
    tl = build([img("b1", alt="Boats in a harbour", query="harbour at dawn", narration=narration)], [info(no_photo=True)])
    s = tl["scenes"][0]
    assert s["type"] == "title" and s["props"]["backdrop"]["kind"] in ("photo", "clip", "loop", "gradient")   # resolved by S3
    assert s["props"]["title"] == "It stretches roughly three thousand kilometres from north to south" and "harbour" not in s["props"]["title"].lower()
    assert s["words"] and s["words"][0][0] == "It"   # the narration is still spoken and its words timed
    assert mc.check_scenes(tl["scenes"], plan_of([img("b1", narration=narration)])) == []


def test_a_silent_scene_with_nothing_to_merge_keeps_its_punch_word_or_the_alt():
    on()
    b = beat("b1", "image", {"image_query": "q", "alt": "Boats in a harbour", "ken_burns": "in", "word": "HARBOUR"}, narration="", silent=True)
    tl = build([b], [info(no_photo=True, silent=True)])
    assert tl["scenes"][0]["props"]["title"] == "HARBOUR"


def test_the_repair_never_changes_a_scenes_start_duration_or_audio():
    beats = [img("b1"), img("b2"), beat("b3", "stat", {"value": "5", "label": "x"}), img("b4", query="map of Poland", alt="Poland on the map"), img("b5")]
    infos = [info(asset="assets/a.jpg"), info(no_photo=True), info(), info(no_photo=True), info(no_photo=True)]
    legacy, fixed = legacy_and_repaired(plan_of(beats), infos)
    for a, b in zip(legacy["scenes"], fixed["scenes"]):
        for k in ("id", "start", "duration", "audio_key", "words", "narration_offset"):
            assert a[k] == b[k], (a["id"], k)
    assert legacy["duration"] == fixed["duration"] and [s["type"] for s in fixed["scenes"]] == ["image", "image", "stat", "map", "title"]


# ----------------------------------------------------------------------------- a storage that lost a file
def test_an_asset_gone_from_storage_is_repaired_like_a_lost_picture():
    on()
    tl = build([img("b1"), img("b2")], [info(asset="assets/a.jpg"), info(asset="assets/gone.jpg")], missing=["assets/gone.jpg"])
    s = tl["scenes"][1]
    assert s["type"] == "image" and s["props"]["asset"] == "assets/a.jpg" and tl["media_contract"]["asset_missing"] == 1
    tl = build([img("b1")], [info(asset="assets/gone.jpg")], missing=["assets/gone.jpg"])
    assert tl["scenes"][0]["type"] == "title" and tl["scenes"][0]["props"]["backdrop"]["kind"] in ("photo", "clip", "loop", "gradient")   # resolved by S3


def test_a_gallery_that_lost_one_shot_keeps_the_other_as_a_picture():
    on()
    g = beat("b1", "gallery", {"image_queries": ["tea garden", "mountain pass"], "alt": "hills"})
    tl = build([g], [info(gallery=[{"asset": "assets/a.jpg", "query": "tea garden"}, {"asset": "assets/gone.jpg", "query": "mountain pass"}])], missing=["assets/gone.jpg"])
    assert tl["scenes"][0]["type"] == "image" and tl["scenes"][0]["props"]["asset"] == "assets/a.jpg"


# ----------------------------------------------------------------------------- nothing repairable raises
def test_what_no_repair_can_fix_still_raises_before_render(monkeypatch):
    monkeypatch.setattr(rep, "repair", lambda plan, infos, bad: (plan, list(infos), []))
    on()
    with pytest.raises(mc.MediaContractViolation) as e:
        build([img("b1")], [info(no_photo=True)])
    assert e.value.violations[0]["id"] == "b1"


# ----------------------------------------------------------------------------- the 'Explain WW2' pattern: many scenes, history queries, stock found few
def test_ww2_every_lost_picture_ends_verified_retyped_merged_or_backdropped():
    plan = ww2()
    infos = timeline_mod.beat_info_from_plan(plan)
    lost = [v["id"] for v in mc.check(plan, infos)]
    assert len(lost) >= 7   # the doc: 17 picture scenes planned, 7 fell back to a title card on the day
    legacy, fixed = legacy_and_repaired(plan, infos)
    assert sum(1 for s in legacy["scenes"] if s["type"] == "title" and s["id"] in lost) == len(lost)
    assert mc.check_scenes(fixed["scenes"], plan) == []
    rec = fixed["media_contract"]
    assert rec["retyped"] + rec["merged"] + rec["backdropped"] == len(lost)
    assert [s["start"] for s in legacy["scenes"]] == [s["start"] for s in fixed["scenes"]]
    assert sum(1 for s in fixed["scenes"] if s["type"] == "map") <= 3 + sum(1 for b in plan["beats"] if b["scene"]["type"] == "map")


# ----------------------------------------------------------------------------- property: random plans and random found-masks
PLACES = [("Satellite view of France", "France from space"), ("Map of Peru", "Peru map"), ("Boats in a harbour", "harbour at dawn"), ("A portrait of a general", "general portrait 1941"),
          ("Soldiers in Poland", "soldiers in Poland 1939"), ("Freedom", "freedom concept"), ("Street in Lisbon", "Lisbon street")]


def random_plan(rng):
    n = rng.randint(1, 14)
    beats, infos = [], []
    for k in range(n):
        typ = rng.choice(["image", "image", "image", "clip", "gallery", "annotated_image", "title", "stat", "map", "bullets"])
        alt, q = rng.choice(PLACES)
        chapter = {"chapter": "Ch %d" % k} if rng.random() < 0.15 else {}
        silent = rng.random() < 0.15
        props = {"image": {"image_query": q, "alt": alt, "ken_burns": rng.choice(["in", "out", "left", "right"])}, "clip": {"clip_query": q, "alt": alt},
                 "gallery": {"image_queries": [q, q + " b"], "alt": alt}, "annotated_image": {"image_query": q, "alt": alt, "labels": ["x"]},
                 "title": {"title": "Heading %d" % k}, "stat": {"value": "5", "label": "five"}, "map": {"mode": "focus", "focus": ["Peru"]}, "bullets": {"heading": "h", "items": ["a", "b"]}}[typ]
        beats.append(beat("b%d" % k, typ, props, narration="" if silent else "Narration number %d says something clear. Then more." % k, **({"silent": True} if silent else {}), **chapter))
        found = rng.random() < 0.45
        i = info(silent=silent)
        if typ == "image" and found:
            i["asset"] = "assets/i%d.jpg" % k
        elif typ == "clip" and found:
            i["clip_asset" if rng.random() < 0.6 else "asset"] = "assets/c%d" % k
        elif typ == "gallery":
            i["gallery"] = [{"asset": "assets/g%d_%d.jpg" % (k, m), "query": q} for m in range(rng.randint(0, 2)) if found]
        elif typ == "annotated_image":
            i.update({"element": {"asset": "assets/e%d.jpg" % k, "pins": []}} if found else {"element_failed": True})
        elif typ == "map":
            i["element"] = {"resolved": {"any:peru": {"t": "country", "id": "PER", "n": "Peru"}}}
        elif typ in ("image", "clip"):
            i["no_photo"] = True
        infos.append(i)
    return beats, infos


@pytest.mark.parametrize("seed", range(120))
def test_property_for_any_plan_and_any_found_mask_nothing_picture_like_is_bare(seed):
    rng = random.Random(seed)
    beats, infos = random_plan(rng)
    plan = plan_of(beats)
    ai_knobs.set({})
    legacy = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    on()
    tl = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    assert mc.check_scenes(tl["scenes"], plan) == []
    assert len(tl["scenes"]) == len(beats) and [s["id"] for s in tl["scenes"]] == [b["id"] for b in beats]
    assert [(s["start"], s["duration"]) for s in tl["scenes"]] == [(s["start"], s["duration"]) for s in legacy["scenes"]]   # the video is exactly as long, every scene starts where it did
    assert [s["audio_key"] for s in tl["scenes"]] == [s["audio_key"] for s in legacy["scenes"]]
    for s, b in zip(tl["scenes"], beats):
        if s["type"] == "title" and b["scene"]["type"] != "title":
            assert s["props"].get("backdrop") and (not b.get("narration") or s["props"]["title"])
        if s["type"] == "image":
            assert s["props"].get("asset")
    assert sum(1 for s in tl["scenes"] if s["type"] == "map") <= max(3, sum(1 for b in beats if b["scene"]["type"] == "map"))


def test_knob_off_the_same_random_plans_are_the_legacy_timeline_byte_for_byte():
    for seed in range(40):
        beats, infos = random_plan(random.Random(seed))
        plan = plan_of(beats)
        a = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
        ai_knobs.set({"ai_thinking_off": True, "ai_parallel_props": True})   # other knobs travel in the same `ai` and change nothing here
        b = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
        ai_knobs.set({})
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True) and "media_invariant" not in a


# ----------------------------------------------------------------------------- the first-video gate sees the repair as a designed scene
def test_the_first_video_gate_accepts_a_title_over_a_backdrop_but_still_refuses_a_bare_card():
    from engine import first_gate
    stub = dict(audio=lambda p, d: {"max_db": -6.0, "silences": []}, black=lambda p: [], motion=lambda p: 0.5)
    plan = {"beats": [{"id": "b2", "scene": {"type": "image"}}]}
    bare = {"captions": True, "scenes": [{"id": "b2", "type": "title", "start": 0.0, "words": [], "props": {"title": "x"}}]}
    backed = {"captions": True, "scenes": [{"id": "b2", "type": "title", "start": 0.0, "words": [], "props": {"title": "x", "backdrop": {"kind": "auto"}}}]}
    by = lambda tl: {c["name"]: c for c in first_gate.post_checks("x.mp4", duration=31.0, target_seconds=30.0, tl=tl, plan=plan, **stub)}   # noqa: E731
    assert not by(bare)["no_fallback_card"]["ok"] and by(backed)["no_fallback_card"]["ok"]


# ----------------------------------------------------------------------------- the renderer draws what the repair made
def _renderer(tl):
    from engine.renderer import Renderer, release_caches
    from tests.test_calm_golden_r341 import FakeClip, photo
    release_caches()
    imgs = {"generation/v2/fixture/assets/img_%s.jpg" % b: photo(k) for k, b in enumerate(["a45f5a32", "f8c4c110", "6a26fdf1"])}
    return Renderer(tl, image_loader=lambda k: imgs.get(k) or photo(0), clip_loader=lambda k: FakeClip())


def test_the_repaired_satellite_scene_renders_as_a_drawn_map_not_the_old_card():
    import numpy as np
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    legacy, fixed = legacy_and_repaired(plan, infos)
    t = fixed["scenes"][1]["start"] + 2.5
    a, b = _renderer(legacy).frame_at(t), _renderer(fixed).frame_at(t)
    diff = np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).mean()
    assert diff > 8   # a different, drawn picture (geodata), not the pale card with the alt text
    assert len(np.unique(np.asarray(b).reshape(-1, 3), axis=0)) > 200   # a map has many colours; the card is a few


def test_a_merged_scene_continues_the_neighbours_picture_at_the_cut():
    import numpy as np
    on()
    tl = build([img("b1", ken="in"), img("b2")], [info(asset="generation/v2/fixture/assets/img_a45f5a32.jpg"), info(no_photo=True)])
    r = _renderer(tl)
    end_prev = r._draw_spec(tl["scenes"][0], tl["scenes"][0]["duration"])
    start_next = r._draw_spec(tl["scenes"][1], 0.0)
    assert np.abs(np.asarray(end_prev, np.int16) - np.asarray(start_next, np.int16)).mean() < 2.0   # the zoom ends where the next scene's starts: no jump at the cut


def test_the_invariant_render_draws_no_placeholder_card_for_a_picture_that_cannot_be_read(monkeypatch):
    from engine import canvas
    from engine.renderer import Renderer, release_caches
    from tests.test_calm_golden_r341 import timeline as tl_of
    cards = []
    monkeypatch.setattr(canvas.Canvas, "card", lambda self, *a, **k: cards.append(1))
    for flag in (False, True):
        cards.clear()
        release_caches()
        tl = tl_of("9:16", [("image", {"asset": "gone", "alt": "Satellite view of a large country"}, 3.0, [])])
        if flag:
            tl["media_invariant"] = True
        Renderer(tl, image_loader=lambda k: None).frame_at(1.0)
        assert bool(cards) is (not flag)   # the legacy render draws its alt-text card; the invariant render never does
