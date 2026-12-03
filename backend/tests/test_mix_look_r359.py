"""R359 (docs/MIX_LOOK_R359.md): ingredients (a mix = sketch with real ingredients), the sketch style, the mix policy by code. Deterministic: no model, no network."""
import pytest

from common import look_choice as lc, i18n
from engine import art_direction as ad, board_scenes as bs, whiteboard_policy

ALL_ON = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(whiteboard_policy, "enabled", lambda: True)


# ------------------------------------------------------------------ the typed request
def test_ingredients_and_style_parse():
    assert lc.parse({"ingredients": ["sketch", "stock_video"], "sketch_style": "neon"}) == {"look": "real", "ingredients": ["stock_video", "sketch"], "sketch_style": "neon"}
    assert lc.parse({"ingredients": ["sketch"]}) == {"look": "whiteboard", "ingredients": ["sketch"]}
    assert lc.parse({"look": "real", "ingredients": ["sketch"]})["look"] == "whiteboard"
    assert lc.parse({"look": "whiteboard", "sketch_style": "night"}) == {"look": "whiteboard", "sketch_style": "night"}
    assert lc.parse({"look": "whiteboard", "sketch_style": "auto"}) == {"look": "whiteboard"}
    assert lc.parse({"look": "real", "ingredients": ["stock_photo"]}) == {"look": "real", "ingredients": ["stock_photo"]}
    assert lc.parse({"ingredients": []}) == {}


@pytest.mark.parametrize("body", [{"ingredients": ["cartoon"]}, {"ingredients": "sketch"}, {"look": "cartoon", "ingredients": ["sketch"]}, {"look": "real", "sketch_style": "paper"},
                                  {"look": "whiteboard", "sketch_style": "chalk"}, {"look": "real", "ingredients": ["stock_video"], "sketch_style": "neon"}])
def test_bad_values_are_400(body):
    with pytest.raises(lc.Invalid):
        lc.parse(body)


def test_styles_match_the_engine():
    from common import edit_split
    from engine.whiteboard import looks
    assert lc.SKETCH_STYLES == looks.LOOK_NAMES == edit_split.LOOKS and lc.DEFAULT_SKETCH_STYLE == looks.DEFAULT


def test_sketch_style_default_user_wins():
    assert lc.sketch_style_default() == "paper"
    assert lc.sketch_style_default(None, "neon") == "neon" and lc.sketch_style_default("night", "neon") == "night" and lc.sketch_style_default("chalk") == "paper"


def test_own_media_is_locked_on_with_media():
    assert lc.canonical_ingredients(["sketch"], own=True) == ["own_media", "sketch"]
    assert lc.canonical_ingredients(["own_media"], own=False) is None
    assert lc.canonical_ingredients(None, own=True) is None


# ------------------------------------------------------------------ what the video gets
def test_resolve_mix_and_single_ingredient():
    r = lc.resolve({"look": "real", "ingredients": ["stock_video", "sketch"], "target_minutes": 2}, "en", f=ALL_ON)
    assert (r["applied"], r["recipe"], r["enforced"], r["ingredients"], r["sketch_style"]) == ("mix", "mix", True, ["stock_video", "sketch"], "paper")
    r = lc.resolve({"look": "real", "ingredients": ["stock_photo"], "target_minutes": 2}, "en", f=ALL_ON)
    assert (r["applied"], r["recipe"]) == ("real", "footage") and "sketch_style" not in r
    r = lc.resolve({"look": "whiteboard", "ingredients": ["sketch"], "sketch_style": "night"}, "en", f=ALL_ON)
    assert (r["applied"], r["recipe"], r["sketch_style"]) == ("whiteboard", "whiteboard", "night")
    assert lc.answer({"look": "real", "ingredients": ["stock_video", "sketch"]}, "en", f=ALL_ON)["look"]["style"] == "real"   # the older key stays one of the three looks


def test_mix_needs_a_minute_and_the_sketchboard():
    r = lc.resolve({"look": "real", "ingredients": ["stock_video", "sketch"], "target_minutes": 0.5}, "es", f=ALL_ON)
    assert (r["applied"], r["reason"], r["ingredients"]) == ("real", "mix_too_short", ["stock_video"]) and "60 s" in r["note"]
    off = {**ALL_ON, "whiteboard": False}
    r = lc.resolve({"look": "real", "ingredients": ["stock_video", "sketch"], "target_minutes": 2}, "en", f=off)
    assert (r["applied"], r["reason"], r["ingredients"]) == ("real", "not_available", ["stock_video"])


def test_direction_recipes():
    d = ad.decide("How a battery works", options={"look": "real", "ingredients": ["stock_video", "sketch"], "sketch_style": "neon"}, skill_ids=["explainer-education"], minutes=2)
    assert (d.recipe, d.look, d.mix, d.sketch_style, d.mix_open, d.ingredients) == ("mix", "real", True, "neon", True, ["stock_video", "sketch"])
    assert d.summary()["applied"] == "mix" and d.summary()["chosen"] == "real"
    d = ad.decide("Our new bike", options={"look": "real", "ingredients": ["stock_photo", "sketch"]}, skill_ids=["product-marketing"], minutes=2)
    assert d.mix and not d.mix_open and d.sketch_style == "paper"
    d = ad.decide("Our new bike", options={"look": "real", "ingredients": ["sketch", "stock_video"]}, minutes=0.5)
    assert (d.recipe, d.reason, d.ingredients) == ("footage", "too_short", ["stock_video"])
    d = ad.decide("How a battery works", options={"look": "whiteboard", "ingredients": ["sketch"]}, minutes=2)
    assert (d.recipe, d.mix) == ("whiteboard", False)
    d = ad.decide("Bees", options={"look": "real", "ingredients": ["stock_video"]}, minutes=2)
    assert (d.recipe, d.ingredients, d.mix) == ("footage", ["stock_video"], False)
    d = ad.decide("Bees", options={"look": "real"}, minutes=2)
    assert d.ingredients is None and d.summary().get("ingredients") is None          # nothing picked = today
    d = ad.decide("Bees", options={"look": "real", "ingredients": ["sketch", "stock_video"]}, photos=[{"id": "A"}], minutes=2)
    assert d.mix and d.ingredients == ["stock_video", "own_media", "sketch"]       # own media is locked on


def test_cartoon_is_never_mixed():
    d = ad.decide("Bees", options={"look": "cartoon"}, minutes=2, skill_ids=[])
    assert not d.mix


def test_case_follows_the_ingredients():
    from engine.v3.prompts.case import case_from_v2
    d = ad.decide("Bees", options={"look": "real", "ingredients": ["stock_photo"]}, minutes=2)
    c = case_from_v2(direction=d, minutes=2)
    assert c.images and not c.clips
    d = ad.decide("Bees", options={"look": "real", "ingredients": ["stock_video", "sketch"]}, minutes=2)
    c = case_from_v2(direction=d, minutes=2)
    assert c.clips and not c.images and c.board_mix
    assert case_from_v2(minutes=2).images and case_from_v2(minutes=2).clips


# ------------------------------------------------------------------ the mix policy
def sheet(types, **extra):
    return {"beats": [{"narration": "words", "intent": "", "scene_type": t, **extra} for t in types]}


def test_promote_abstract_not_concrete():
    types = ["image", "bullets", "clip", "diagram", "image", "bullets", "clip", "timeline", "image", "title"]
    sh = sheet(types)
    done = bs.promote_sheet(sh, 2.0, ["whiteboard", "image"], True, False)
    got = [b["scene_type"] for b in sh["beats"]]
    assert len(done) == 4 and all(types[i] in bs.ABSTRACT_TYPES for i in done)
    assert got[0] == "image" and all(t == types[i] for i, t in enumerate(got) if t != "whiteboard")
    assert not bs.excess(got, minutes=2.0, first=True, mix=True)


def test_promote_keeps_limits_and_media_and_pauses():
    sh = sheet(["bullets"] * 10)
    bs.promote_sheet(sh, 2.0, ["whiteboard"], True, False)
    got = [b["scene_type"] for b in sh["beats"]]
    assert got[0] != "whiteboard" and "whiteboard whiteboard whiteboard" not in " ".join(got)
    assert not bs.excess(got, minutes=2.0, first=True, mix=True)
    assert got.count("whiteboard") == 4
    own = sheet(["bullets"] * 8, media=["A"])
    assert bs.promote_sheet(own, 2.0, ["whiteboard"], True, False) == []
    paused = sheet(["bullets"] * 8, pause={"hold": 2})
    assert bs.promote_sheet(paused, 2.0, ["whiteboard"], True, False) == []
    assert bs.promote_sheet(sheet(["bullets"] * 5), 2.0, ["whiteboard"]) == []          # too few beats
    assert bs.promote_sheet(sheet(["bullets"] * 10), 2.0, ["image"]) == []              # the board is not an allowed type


def test_explanatory_words_raise_the_score_and_opening_by_topic():
    a = {"scene_type": "bullets", "narration": "this is how it works and why", "intent": ""}
    b = {"scene_type": "bullets", "narration": "three facts", "intent": ""}
    assert bs.sketch_score(a) > bs.sketch_score(b) > 0 and bs.sketch_score({"scene_type": "image"}) == -1
    sh = sheet(["bullets"] * 10)
    bs.promote_sheet(sh, 2.0, ["whiteboard"], True, True)
    assert sh["beats"][0]["scene_type"] == "whiteboard"     # an explanatory topic opens with a sketch
    assert not bs.excess([b["scene_type"] for b in sh["beats"]], minutes=2.0, first=True, mix=True, open_ok=True)


def test_mix_limits_are_roomier_than_the_general_ones():
    types = ["image", "whiteboard", "whiteboard", "image", "whiteboard", "image", "whiteboard", "whiteboard", "image", "image"]
    assert bs.excess(types, minutes=2.0, first=True, mix=True) == {}
    assert bs.excess(types, minutes=2.0, first=True)       # R317: gap of two and a share of one in four
    assert bs.excess(["image"] + ["whiteboard"] * 3 + ["image"] * 6, minutes=2.0, mix=True)[3] == "run"


def test_offered_for_mix_ignores_the_knob_but_not_the_length():
    assert bs.offered(look="real", minutes=2.0, on=False, mix=True) and not bs.offered(look="real", minutes=2.0, on=False)
    assert bs.offered(look="real", minutes=2.0, own=True, mix=True) and not bs.offered(look="real", minutes=0.5, mix=True)


# ------------------------------------------------------------------ the sketch style on the boards
def plan_of(*types):
    return {"beats": [{"narration": "x", "scene": {"type": t, "props": {"items": []} if t == "whiteboard" else {}}} for t in types]}


def test_apply_sketch_style():
    p = plan_of("image", "whiteboard", "bullets", "whiteboard")
    assert ad.apply_sketch_style(p, "neon") == 2
    assert [b["scene"]["props"].get("look") for b in p["beats"]] == [None, "neon", None, "neon"]
    assert ad.apply_sketch_style(p, "paper") == 0 and all("look" not in b["scene"]["props"] for b in p["beats"])    # paper = today's board, nothing set
    ad.apply_sketch_style(p, "night")
    assert p["beats"][1]["scene"]["props"]["look"] == "night"
    assert ad.apply_sketch_style(p, "chalk") == 0
    m = ad.mix_report(p)
    assert m["sketch_beats"] == 2 and m["real_beats"] == 2 and m["longest_sketch_run"] == 1 and m["opens_with"] == "real"


def test_the_board_element_accepts_the_style():
    from engine.scenes import ELEMENTS
    props = ELEMENTS["whiteboard"].sanitize({"items": [{"id": "t", "write": "Rain", "zone": "centre", "size": "l"}], "look": "neon"})
    assert props.get("look") == "neon"


# ------------------------------------------------------------------ the answers the apps read
def test_capabilities_ingredients_and_styles_en_es():
    for loc in ("en", "es"):
        c = lc.capabilities(loc, [], f=ALL_ON)
        ing, sty = c["ingredients"], c["sketch_style"]
        assert [o["id"] for o in ing["options"]] == ["stock_video", "stock_photo", "own_media", "sketch"] and all(o["label"] and o["note"] for o in ing["options"])
        assert ing["defaults"] == {"real": ["stock_video", "stock_photo", "own_media"], "whiteboard": ["sketch"]} and ing["looks"] == ["real", "whiteboard"] and ing["mix"]["experimental"]
        assert [o["id"] for o in sty["options"]] == ["paper", "night", "neon"] and sty["default"] == "paper" and all(o["label"] for o in sty["options"])
        tiles = {o["id"]: o for o in c["look"]["options"]}
        assert tiles["real"]["ingredients"] and tiles["whiteboard"]["ingredients"] and not tiles["cartoon"]["ingredients"] and not tiles["auto"]["ingredients"]
        assert next(o for o in ing["options"] if o["id"] == "own_media")["locked_with_media"]
    assert i18n.t("cap.sketch.neon", "es") == "Neón" and i18n.t("cap.ing.sketch", "en") == "Sketchboard"
    off = lc.capabilities("en", [], f={**ALL_ON, "whiteboard": False})["ingredients"]
    assert not next(o for o in off["options"] if o["id"] == "sketch")["available"] and not off["mix"]["available"]
    short = lc.capabilities("en", [], f=ALL_ON, plan_max_seconds=45)["ingredients"]
    assert not short["mix"]["available"]


def test_price_class_of_a_mix_is_the_sketch_class(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    from common import price_floor
    cfg = {"price_floor": "on"}
    assert price_floor.class_for_request("x", {"look": "real", "ingredients": ["stock_video", "sketch"]}, cfg) == "whiteboard"
    assert price_floor.class_for_request("x", {"look": "real", "ingredients": ["stock_video"]}, cfg) == "real"   # R358: a real look without sketch is the class `real` (it was no class before the table had that row)


# ------------------------------------------------------------------ generosity knobs (runtime, off = today)
@pytest.fixture
def knobs():
    from common import ai_knobs
    yield ai_knobs
    ai_knobs.set({})


def test_generosity_knobs_off_are_todays_numbers(knobs):
    from engine import clips, plan, stock
    knobs.set({})
    assert (knobs.stock_clip_pool(12), knobs.stock_clip_tries(3), knobs.stock_verify_min_score(7), knobs.stock_photo_pool(6)) == (12, 3, 7, 6)
    assert plan.image_rate(None) == 10.0 and plan.image_rate(10.0) == 10.0 and plan.image_rate(4.0) == 4.0 and plan.image_rate(99.0) == 10.0 and plan.image_rate(0) == 0.0
    pools = [[{"provider": "p", "id": str(i)} for i in range(20)]]
    assert len(clips.merge_pools(pools)) == clips.MAX_CANDIDATES


def test_generosity_knobs_on(knobs):
    from engine import clips, plan
    knobs.set({"stock_clip_pool": 18, "stock_clip_tries": 5, "stock_verify_min_score": 6, "stock_photo_pool": 9, "stock_images_per_minute": 14})
    assert (knobs.stock_clip_pool(12), knobs.stock_clip_tries(3), knobs.stock_verify_min_score(7), knobs.stock_photo_pool(6)) == (18, 5, 6, 9)
    assert len(clips.merge_pools([[{"provider": "p", "id": str(i)} for i in range(30)]])) == 18
    assert plan.image_rate(None) == 14.0 and plan.image_rate(10.0) == 14.0 and plan.image_rate(4.0) == 4.0 and plan.image_rate(0) == 0.0
    knobs.set({"stock_verify_min_score": 9, "stock_clip_pool": 3})                     # out of range: never stricter than today, never a smaller pool
    assert knobs.stock_verify_min_score(7) == 7 and knobs.stock_clip_pool(12) == 12


def test_verify_uses_the_score_knob(knobs):
    from engine import clips
    mp4 = b"x"
    def fake(*a, **k):
        return '{"ok": true, "score": 6, "reason": "close"}', {"cost_usd": 0.0}
    import unittest.mock as m
    with m.patch.object(clips, "extract_frames", lambda *a, **k: [b"f"]):
        knobs.set({})
        assert clips.verify(mp4, "n", "a", "q", 5.0, complete=fake)[0] is False
        knobs.set({"stock_verify_min_score": 6})
        assert clips.verify(mp4, "n", "a", "q", 5.0, complete=fake)[0] is True


def test_the_knobs_are_plans_knobs_and_travel_to_the_request(knobs):
    from common import plans
    cfg = {k: plans.KNOBS[k][0] for k in plans.KNOBS}
    assert all(cfg[k] == 0.0 for k in ("stock_clip_pool", "stock_clip_tries", "stock_verify_min_score", "stock_photo_pool", "stock_images_per_minute"))
    assert knobs.from_config({**cfg, "stock_clip_pool": 16.0}) .get("stock_clip_pool") == 16.0 and "stock_clip_pool" not in knobs.from_config(cfg)
