"""R436 (docs/PRESENTER_CHARACTERS_R436.md): the five human presenters of the flat-vector "corporate illustration" family. Deterministic, no model, no network, USD 0.

What is proven here: the catalog (registry contract of every other character: voices, size, silhouette, personality) and that they are HIDDEN (not listed, not cast by topic, refused as unknown values while the knob
`presenter_humans_on` is off; QA on / production off); the assets (every required part, the five gesture hands, the rig geometry in range, limbs attached in pixels, thumb sides, three distinct mouths and a blink);
that the system is MODULAR (the five share one body: same pieces, same sizes; a recipe swap changes only the piece it names; the committed assets are exactly what the generator draws); gestures and listening on the
real performance planner; the layout of the v3 stage (figures, text and caption zones, the pinned watermark rectangle); contrast of skin, hair and clothes against the drawn backdrops; sharpness at 4K; and that every
existing character is untouched (the four calm pins are their own test files, run in their own processes)."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
os.environ["PRESENTERS"] = "1"

from PIL import Image  # noqa: E402

from common import ai_knobs, look_choice, plans, presenter_humans as PH  # noqa: E402
from engine import cartoon_hero as CH, cartoon_layout as CL, character_gestures as cg, presenter_policy as pp, sketchboard_layout as SB, vector_presenter as vp, watermark_spec as ws  # noqa: E402
from engine.frame import ASPECTS, Frame  # noqa: E402
from engine.scenes.elements import presenter as pe  # noqa: E402

import presenter_humans_r436 as gen  # noqa: E402
from tests import test_vector_presenter as tv  # noqa: E402

IDS = list(PH.IDS)
BODY_PARTS = ["head", "torso", "upper_arm", "lower_arm", "upper_leg", "lower_leg", "eyes_open", "eyes_closed", "mouth_closed", "mouth_half", "mouth_wide"]
FORCED = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}


def folder(cid):
    return os.path.join(vp.DIR, cid)


@pytest.fixture(autouse=True)
def _clean_knobs():
    ai_knobs.set({})
    plans._override = None
    yield
    ai_knobs.set({})
    plans._override = None
    vp.load.cache_clear()


# ----------------------------------------------------------------------------- the catalog and the hiding
def test_five_invented_adults_who_differ():
    assert IDS == ["amara", "elena", "daniel", "kenji", "samuel"] and PH.HIDDEN is True
    h = PH.HUMANS
    assert {v["gender"] for v in h.values()} == {"f", "m"} and sum(v["gender"] == "f" for v in h.values()) == 2
    assert {v["style"] for v in h.values()} == {"formal", "casual"} and sum(v["style"] == "formal" for v in h.values()) == 2
    assert len({v["recipe"]["skin"] for v in h.values()}) == 5 and len({v["recipe"]["hair"] for v in h.values()}) == 5 and len({v["recipe"]["face"] for v in h.values()}) >= 4
    assert sum(bool(v["recipe"].get("glasses")) for v in h.values()) == 1                        # one with glasses
    assert {v["age_group"] for v in h.values()} >= {"young adult", "adult", "senior"}
    assert len({v["recipe"]["outfit"]["top"] for v in h.values()}) == 5 and len({v["name"] for v in h.values()}) == 5
    for cid, v in h.items():
        assert set(v["voices"]) >= {"en", "es"} and v["voices"]["en"] and set(v["role"]) == {"en", "es"}
        assert cid not in ("ines", "david", "priya", "mateo", "fox", "owl", "bear", "cat", "parrot", "turtle")


def test_the_registry_contract_is_filled_in_every_table_the_other_characters_are():
    for cid in IDS:
        h = PH.HUMANS[cid]
        assert cid in pp.CAST and cid in pe.CAST and cid in CH.SIZE and cid in CH.SIL and cid in CH.ABOVE and cid in cg.PERSONALITY and cid in cg.FOLDERS
        assert CH.SIZE[cid] == pe.CAST[cid]["size"] == h["size"] and CH.SIL[cid] == tuple(h["sil"]) and CH.ABOVE[cid] == h["above"]
        assert not pe.CAST[cid].get("tail")
        for lang in ("en", "es"):
            assert pp.voice_for(cid, lang)                                                         # a voice of the character's gender exists for the language
    assert set(CH.SIL) == set(pe.CAST)


def test_they_are_hidden_nothing_lists_or_casts_them():
    assert not set(IDS) & set(pp.ORDER) and not set(IDS) & set(pp.OPTIONS) and not set(IDS) & set(pp.ANIMALS)
    from common import looks
    assert not set(IDS) & set(looks.PRESENTER_WORDS) and not set(IDS) & set(look_choice.CAST_IDS)
    for prompt in ("a woman presenter in a blazer", "Amara explains the quarterly report", "a business video, business-casual presenter, a man with glasses"):
        assert pp.cast(prompt, ["finance-business"], None, "en") not in IDS and looks.presenter_wish(prompt) not in IDS      # never by topic, never by words
    assert all(not __import__("re").search(pp.CAST[c]["words"], "business finance leadership strategy glasses blazer", __import__("re").I) for c in IDS)
    import capabilities_api
    en = capabilities_api.presenter("en", True)
    assert not set(IDS) & {c["id"] for c in en["cast"]}


def test_the_knob_has_the_stage_default_pattern(monkeypatch):
    assert plans.KNOBS[PH.KNOB][0] is None and PH.KNOB == "presenter_humans_on"
    monkeypatch.delenv(PH.STAGE_DEFAULT_ENV, raising=False)
    assert plans.clean_config({})[PH.KNOB] is False and PH.default_on() is False                    # no variable: off (production, scripts, tests)
    monkeypatch.setenv(PH.STAGE_DEFAULT_ENV, "1")
    assert plans.clean_config({})[PH.KNOB] is True and plans.clean_config({PH.KNOB: False})[PH.KNOB] is False       # QA: on; a stored value wins
    assert ai_knobs.from_config({PH.KNOB: True}) == {PH.KNOB: True} and ai_knobs.from_config({PH.KNOB: False}) == {}
    feature = open(os.path.join(HERE, "..", "plans_feature.py"), encoding="utf-8").read()
    admin = open(os.path.join(HERE, "..", "scripts", "plans_admin.py"), encoding="utf-8").read()
    assert 'env["PLANS_PRESENTER_HUMANS_DEFAULT"] = "0" if is_prod else "1"' in feature
    assert admin.count('os.environ["PLANS_PRESENTER_HUMANS_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2


def test_while_the_knob_is_off_a_request_naming_one_is_refused_and_while_on_it_is_taken():
    ai_knobs.set({})
    assert pp.clean_option("amara") == "auto" and pp.clean_option("fox") == "fox" and pp.wish("amara", "x") == "auto"
    plans._override = {PH.KNOB: False}
    with pytest.raises(look_choice.Invalid):
        look_choice.parse({"look": "cartoon", "cast": ["amara", "daniel"]})
    assert PH.visible_ids(plans.config()) == []
    plans._override = {PH.KNOB: True}
    ai_knobs.set({PH.KNOB: True})
    assert pp.clean_option("amara") == "amara" and pp.wish("kenji", "x") == "kenji"
    got = look_choice.parse({"look": "cartoon", "cast": ["amara", "daniel"]})
    assert got["cast"] == ["amara", "daniel"] and got["look"] == "cartoon"
    assert PH.visible_ids(plans.config()) == IDS
    with pytest.raises(look_choice.Invalid):
        look_choice.parse({"look": "cartoon", "cast": ["not_a_person"]})
    from common import looks
    r = looks.resolve("Quarterly numbers", "cartoon", "en", presenter="amara")                      # a chosen id is a selection (the form, never the words)
    assert r.get("note") is None or "presenter" in str(r)


def test_the_launcher_validates_the_presenter_and_the_cast_against_the_knob():
    import sf_launcher
    from sf_launcher import BadRequest
    prompt = "How do rainbows form in the sky?"
    assert sf_launcher.PRESENTER_OPTIONS == pp.OPTIONS and "amara" not in sf_launcher.PRESENTER_OPTIONS
    plans._override = {PH.KNOB: False}
    with pytest.raises(BadRequest) as e:
        sf_launcher.validate_options({"prompt": prompt, "presenter": "amara"})
    assert "amara" not in str(e.value)                                                               # refused as an unknown value: the message does not even say the id exists
    with pytest.raises(BadRequest):
        sf_launcher.validate_options({"prompt": prompt, "look": "cartoon", "cast": ["daniel"]})
    assert sf_launcher.validate_options({"prompt": prompt, "presenter": "fox"})["presenter"] == "fox"          # the old cast is untouched
    plans._override = {PH.KNOB: True}
    assert sf_launcher.validate_options({"prompt": prompt, "presenter": "amara"})["presenter"] == "amara"
    out = sf_launcher.validate_options({"prompt": prompt, "look": "cartoon", "cast": ["daniel", "elena"]})
    assert out["cast"] == ["daniel", "elena"] and out["look"] == "cartoon"


# ----------------------------------------------------------------------------- the assets and the generator
@pytest.mark.parametrize("cid", IDS)
def test_assets_are_complete_and_the_generator_is_deterministic(cid):
    f = folder(cid)
    man = json.load(open(os.path.join(f, "manifest.json")))
    assert list(man["parts"]) == BODY_PARTS and man["id"] == cid
    cfg = json.load(open(os.path.join(f, "presenter.json")))
    assert set(cfg["hands"]) == {"open", "one", "two", "three", "thumb"} and "tail" not in cfg and cfg["relaxed_thumb"] == -1 and cfg["head_u"] == gen.HEAD_U
    meta = json.load(open(os.path.join(f, "meta.json")))
    assert meta["id"] == cid and meta["hidden"] is True and meta["species"] == "human" and set(meta["voice_hint"]) == {"en", "es"}
    assert sum(os.path.getsize(os.path.join(f, n)) for n in os.listdir(f)) < 300_000            # flat vector: a fifth of the old cast's pieces
    want = gen.pieces(cid)
    for name, text in want.items():
        assert open(os.path.join(f, name), encoding="utf-8").read() == text, name                  # the committed drawing IS the generator's output
    assert set(want) == {p["file"] for p in man["parts"].values()} | {h["file"] for h in cfg["hands"].values()}
    for t in want.values():
        assert t.startswith("<svg") and "<image" not in t and "data:" not in t                      # drawn as paths: no raster inside, so no blur at any size


def test_one_shared_body_and_swappable_heads_hair_outfits_and_palettes(tmp_path):
    mans = {c: json.load(open(os.path.join(folder(c), "manifest.json")))["parts"] for c in IDS}
    for part in ("head", "torso", "upper_arm", "lower_arm", "upper_leg", "lower_leg", "eyes_open", "eyes_closed", "mouth_closed", "mouth_half", "mouth_wide"):
        if part.startswith("mouth"):                                                                    # R436c: the mouth canvas belongs to the face style (classic 24 x 14 units, contrast 24 x 18), one per style
            for style in PH.FACE_STYLES:
                assert len({(mans[c][part]["w"], mans[c][part]["h"]) for c in IDS if PH.face_style(c) == style}) <= 1, (part, style)
            continue
        assert len({(mans[c][part]["w"], mans[c][part]["h"]) for c in IDS}) == 1, part               # ONE rig: every piece has the same canvas for all five
    cfgs = [json.load(open(os.path.join(folder(c), "presenter.json"))) for c in IDS]
    assert all({k: v for k, v in c.items() if k != "hands"} == {k: v for k, v in cfgs[0].items() if k != "hands"} for c in cfgs)     # and the same joints and offsets
    base = json.loads(json.dumps(PH.HUMANS["daniel"]["recipe"]))

    def pieces_for(recipe):
        PH.HUMANS["__tmp"] = {**PH.HUMANS["daniel"], "recipe": recipe}
        try:
            return gen.pieces("__tmp")
        finally:
            del PH.HUMANS["__tmp"]

    ref = pieces_for(base)
    hair = pieces_for({**base, "hair": "sweep"})
    assert [n for n in ref if ref[n] != hair[n]] == ["head.svg"]                                    # a hair swap changes the head and nothing else
    coat = pieces_for({**base, "outfit": {**base["outfit"], "jacket": "#7a3b3b", "trouser": "#7a3b3b"}})
    assert {n for n in ref if ref[n] != coat[n]} == {"torso.svg", "upper_arm.svg", "lower_arm.svg", "upper_leg.svg", "lower_leg.svg"}   # an outfit colour changes the body pieces, not the face
    skin = pieces_for({**base, "skin": "#6d4230"})
    assert {n for n in ref if ref[n] != skin[n]} >= {"head.svg", "lower_arm.svg"} and ref["torso.svg"] != skin["torso.svg"]
    assert ref["mouth_wide.svg"] != skin["mouth_wide.svg"] and ref["torso.svg"] != skin["torso.svg"]            # (the lips and the neck follow the skin colour)
    assert ref["hand_open.svg"] != skin["hand_open.svg"] and ref["upper_leg.svg"] == skin["upper_leg.svg"]       # hands are skin, trousers are not
    shoes = pieces_for({**base, "outfit": {**base["outfit"], "shoe": "sneaker"}})
    assert {n for n in ref if ref[n] != shoes[n]} == {"lower_leg.svg"}


# ----------------------------------------------------------------------------- the rig contract
@pytest.mark.parametrize("cid", IDS)
def test_the_rig_geometry_is_in_range_and_every_hand_shape_exists(cid):
    ch = vp.load(cid, 1.2)
    g = ch.g
    assert ch.shapes == list(vp.HAND_SHAPES)
    assert 26 < g.upper < 42 and 16 < g.fore < 36 and 12 < g.hand < 34
    assert 100 < g.leg_len < 112 and g.hip_x < g.stance < g.shoulder_x
    assert 255 < ch.height < 275                                                                     # head 84 units: 3.2 heads (the old cast is 283: 2.8 heads); size 1.07 draws them as tall as the others
    assert 280 < ch.height * PH.HUMANS[cid]["size"] < 300
    assert abs(ch.hw - gen.HEAD_W * vp.HEAD_U / vp.HEAD_U * 1.0) < 1e-6 or ch.hw == pytest.approx(gen.HEAD_W)
    leg = ch.pieces["leg_r"]
    assert abs((leg.end[1] - leg.pivot[1]) / ch.ppu - g.leg_len) < 0.5
    lo, hi = ch.rise_limits
    assert lo <= 0 <= hi                                                                              # the neck can nod and breathe inside its limits


@pytest.mark.parametrize("cid", IDS)
def test_limbs_hands_and_rest_pose_use_the_rig_unchanged(cid, monkeypatch):
    tv.test_limbs_stay_attached_in_pixels(cid)                                                       # joints covered by paint in the extreme poses
    tv.test_every_hand_shape_draws_and_differs(cid)
    monkeypatch.setitem(tv.RELAXED_THUMB, cid, -1)
    tv.test_rest_pose_and_hand_sides_per_character(cid)                                              # thumbs on the body side at rest, on the outer side in palm shapes; left = mirror of right
    tv._rest_checks(vp.load(cid, 2.0).g)


@pytest.mark.parametrize("cid", IDS)
def test_front_facing_shoes_in_both_modes_and_the_rig_does_not_squeeze_them(cid):
    side = vp.Presenter(folder(cid), 3.0, 1.0, "side")
    front = vp.Presenter(folder(cid), 3.0, 1.0, "front")
    assert np.array_equal(np.asarray(side.pieces["leg_r"].img), np.asarray(front.pieces["leg_r"].img))   # "front" has nothing to squeeze: the drawing is already a front shoe (cfg shoe_front)
    ll = vp._raster(folder(cid), "lower_leg.svg", 330, 600)
    a = vp._alpha(ll)
    l0, l1 = vp._span(a, int(ll.height * 0.10))
    rows = np.where(a[int(ll.height * 0.84):int(ll.height * 0.97)].any(axis=0))[0]
    leg_w = l1 - l0
    assert rows.max() - l1 < 0.55 * leg_w and l0 - rows.min() < 0.25 * leg_w                         # a front shoe: wider than the leg a little on both sides, the toe turned out by under half a leg width
    assert (rows.max() - rows.min()) > 1.15 * leg_w                                                  # ... and clearly a shoe, not a stump
    im = Image.new("RGBA", (500, 800), (0, 0, 0, 0))
    side.draw(im, 250, 760, {})
    px = np.array(im)[..., 3] > 96
    assert px[600:770, :250].any() and px[600:770, 250:].any()                                         # both feet are on the picture


@pytest.mark.parametrize("cid", IDS)
def test_three_mouths_two_eyes_and_the_blink_are_different_pictures(cid):
    ch = vp.load(cid, 3.0)
    seen = {}
    for pose in ({"mouth": "closed"}, {"mouth": "half"}, {"mouth": "wide"}, {"mouth": "closed", "blink": True}):
        im = Image.new("RGBA", (500, 1000), (0, 0, 0, 0))
        ch.draw(im, 250, 960, pose, only="head")
        seen[(pose["mouth"], bool(pose.get("blink")))] = im.tobytes()
    assert len(set(seen.values())) == 4
    for k in ("mouth_closed", "mouth_half", "mouth_wide", "eyes_open", "eyes_closed"):
        assert ch.pieces[k].img.getbbox() is not None


@pytest.mark.parametrize("cid", IDS)
def test_the_face_does_not_float_the_chin_meets_the_collar_in_every_pose(cid):
    from engine import neck_check as nk
    for name, pose in nk._poses().items():
        m = nk.measure(cid, pose)
        assert m["see_through"] <= nk.MAX_GAP_U and m["overlap"] <= vp.NECK_MAX_OVERLAP, (cid, name, m)


# ----------------------------------------------------------------------------- gestures, speaking and listening on the real planner
WORDS = [("Today", 0.4, 0.8), ("we", 0.9, 1.0), ("look", 1.1, 1.4), ("at", 1.45, 1.55), ("three", 1.6, 2.0), ("things", 2.05, 2.5), ("first", 2.7, 3.1), ("then", 3.3, 3.6), ("second", 3.8, 4.3),
         ("but", 4.5, 4.7), ("this", 4.8, 5.0), ("matters", 5.05, 5.6), ("thank", 5.8, 6.2), ("you", 6.25, 6.6)]


@pytest.mark.parametrize("cid", IDS)
def test_speaking_has_gestures_mouth_shapes_and_blinks_listening_folds_the_hands(cid):
    ch = vp.load(cid, 2.0, PH.HUMANS[cid]["size"])
    props = {"character": cid, "heading": "x", "enter": False, "speech": [list(w) for w in WORDS], "seed": 0.37}
    pe._PERF.clear()
    speak = pe.performance(props, 8.0, 0.0, "left", room=None, geom=ch.g, style="v2")
    shapes, mouths, blinks, arms = set(), set(), 0, set()
    for i in range(0, 240):
        pose, _ = speak.pose(i / 30.0, ch.g)
        shapes |= set(pose.get("hand_shape") or ())
        mouths.add(pose.get("mouth"))
        blinks += bool(pose.get("blink"))
        if pose.get("arms"):
            arms.add(tuple(round(v, 0) for a in pose["arms"] if a for v in a))
    assert len(shapes - {"relaxed"}) >= 1 and len(arms) >= 6                                        # open hands and the beats come from the words alone
    assert {"closed", "half", "wide"} <= mouths and blinks >= 3
    pe._PERF.clear()
    listen = pe.performance({**props, "character": "fox", "cast": [cid, "fox"]}, 8.0, 0.0, "left", who=cid, toward=1.0, room=None, geom=ch.g, style="v2")
    mouths_l, folded, looks = set(), 0, set()
    for i in range(0, 240):
        pose, _ = listen.pose(i / 30.0, ch.g)
        mouths_l.add(pose.get("mouth"))
        looks.add(round((pose.get("look") or (0.0, 0.0))[0], 1))
        folded += bool(pose.get("arms")) and all(a and a[1] < -50.0 for a in pose["arms"])       # both forearms come in across the belly: the hands are held together
    assert mouths_l <= {"closed", None}                                                              # a listener's mouth is closed
    assert cid in cg.FOLDERS and listen.listening and folded > 60 and max(looks) > 2.0           # hands folded for most of the scene, eyes toward the speaker (toward = +1)


# ----------------------------------------------------------------------------- the stage: zones, watermark, honest silhouettes
def sframe(aspect, platform="tiktok"):
    return CL.stage_frame(Frame.parse(aspect, "1080p"), platform)


CASES = [(a, n, p) for a in ASPECTS for n in (1, 2, 3) for p in (("tiktok", "other") if a == "9:16" else ("tiktok",))]
MIXED = {1: ["kenji"], 2: ["amara", "samuel"], 3: ["elena", "daniel", "kenji"]}


@pytest.mark.parametrize("aspect,n,platform", CASES)
def test_the_v3_stage_holds_the_human_cast_in_every_shape(aspect, n, platform):
    fr = sframe(aspect, platform)
    cast = MIXED[n]
    st = SB.stage({"cast": cast, "speaker": cast[0]}, aspect, True, None, None, fr)
    assert st is not None and SB.problems(fr, st) == []
    base = CL.feet_line(fr, True)
    assert all(abs(f["ground"] - base) < 0.6 for f in st["figures"])
    assert base + 8.0 <= fr.caption["bottom"] - fr.caption["max_lines"] * fr.caption["size"] * 1.32 - 30.0 + 8.0 + 1e-6      # the feet are above the caption band
    for f in st["figures"]:
        b = CL.figure_box(f)
        assert b[3] <= base + 0.5 and b[0] >= 0.03 * fr.W - 1 and b[2] <= fr.W - max(fr.right_reserve, 0.03 * fr.W) + 1
        assert b[3] <= fr.caption["bottom"] - fr.caption["max_lines"] * fr.caption["size"] * 1.32 - 30.0          # never behind the captions
    for c in cast:                                                                                    # the silhouette tables are honest
        assert CH.SIL[c][0] > 30 and CH.ABOVE[c] > 250


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_watermark_rectangle_is_never_touched_by_a_figure_or_the_board(aspect):
    rect = ws.layout(ws.parse(FORCED, strict=False), Frame.parse(aspect, "1080p"), None, True)["rect"]
    pad = (rect[0] - 8, rect[1] - 8, rect[2] + 8, rect[3] + 8)
    for n, cast in MIXED.items():
        fr = sframe(aspect)
        st = SB.stage({"cast": cast, "speaker": cast[0]}, aspect, True, None, None, fr)
        for r in [st["content"], st["paper"]] + [CL.figure_box(f) for f in st["figures"]]:
            assert CL._overlap(r, pad) == 0.0, (n, r, rect)


def test_the_measured_silhouettes_match_the_tables():
    from engine import stage_plan as sp
    m = sp.silhouettes()
    for cid in IDS:
        assert CH.ABOVE[cid] - 3.0 <= m[cid]["above"] <= CH.ABOVE[cid] + 0.5, (cid, m[cid])
        assert m[cid]["right"] <= CH.SIL[cid][1] + 0.5 and -m[cid]["left"] <= CH.SIL[cid][0] + 0.5, (cid, m[cid])
        assert abs(m[cid]["below"]) <= 1.0 and 280 <= m[cid]["above"] * CH.SIZE[cid] <= sp.TALLEST


def _frame(aspect, cast, speaker, theme, res="720p", t=4.0, platform="other"):
    sys.path.insert(0, HERE)
    import presenter_humans_stills_r436 as S
    from engine.renderer import release_caches
    from tests.test_calm_golden_sketchboard_r434 import BOARD, _pres, _renderer, _scene
    release_caches()
    props = _pres(cast, BOARD)
    props["character"] = speaker
    r = _renderer(S.timeline(aspect, _scene("presenter", props, 6.0), res, theme, platform))
    return r.frame_at(t)


@pytest.mark.parametrize("aspect", ASPECTS)
def test_real_frames_draw_the_humans_deterministically_in_the_four_shapes(aspect):
    for cast in (["amara"], ["elena", "daniel"], ["kenji", "samuel", "amara"]):
        a, b = _frame(aspect, cast, cast[0], "paper"), _frame(aspect, cast, cast[0], "paper")
        assert a.tobytes() == b.tobytes()
        assert a.tobytes() != _frame(aspect, cast, cast[-1] if len(cast) > 1 else cast[0], "midnight").tobytes()


def test_the_watermark_pixels_do_not_depend_on_the_cast():
    """The forced lockup is a final layer: its rectangle is the same pixels whoever stands on the stage."""
    for aspect in ("9:16", "16:9"):
        rect = ws.layout(ws.parse(FORCED, strict=False), Frame.parse(aspect, "1080p"), None, True)["rect"]
        x0, y0, x1, y1 = (int(round(v)) for v in rect)
        a = np.array(_frame(aspect, ["amara"], "amara", "paper", res="1080p"))[y0:y1, x0:x1]
        b = np.array(_frame(aspect, ["samuel", "kenji"], "samuel", "paper", res="1080p"))[y0:y1, x0:x1]
        assert a.size > 0 and np.array_equal(a, b)


# ----------------------------------------------------------------------------- contrast against the backdrops
def _lab(c):
    c = np.asarray(c, float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]) @ c / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def _samples(cid):
    """Skin (a cheek), hair (the crown), clothes (the chest) and trousers (a thigh), read from the drawn figure at rest."""
    size = PH.HUMANS[cid]["size"]
    ch = vp.load(cid, 4.0, size, feet="front")
    im = Image.new("RGBA", (900, 1500), (0, 0, 0, 0))
    gx, gy = 450, 1400
    sk = ch.draw(im, gx, gy, {})
    a = np.array(im)
    u = ch.ppu

    def at(x, y):
        X, Y = int(round(gx + x * u)), int(round(gy - y * u))
        return a[Y - 2:Y + 3, X - 2:X + 3, :3].reshape(-1, 3).mean(axis=0)

    nx, ny = sk["neck"]
    hu = ch.cfg.get("head_u", 100.0)
    return {"hair": at(nx, ny + hu * 0.93 - ch.chin_pad), "skin": at(nx - hu * 0.2, ny + hu * 0.42 - ch.chin_pad), "top": at(sk["waist"][0] - 12, sk["waist"][1] + 28), "legs": at(sk["hips"][0][0], sk["hips"][0][1] - 38)}


def _bands(theme):
    f = np.array(_frame("9:16", ["fox"], "fox", theme, "1080p").convert("RGB")).astype(float)
    H = f.shape[0]
    strips = np.concatenate([f[:, 60:200], f[:, 880:1020]], axis=1)

    def band(y0, y1):
        return strips[int(y0 * H):int(y1 * H)].reshape(-1, 3).mean(axis=0)
    return {"hair": band(0.60, 0.66), "skin": band(0.62, 0.69), "top": band(0.69, 0.80), "legs": band(0.80, 0.90)}


MIN_DELTA_E = 6.0      # CIELAB distance of a flat colour from the backdrop behind it (the weakest of the OLD cast is 2.0: david's trousers at dusk; the weakest here is Elena's silver hair)


@pytest.mark.parametrize("theme", ["paper", "midnight", "sunrise"])
def test_skin_hair_and_clothes_stand_off_the_drawn_backdrops(theme):
    bands = _bands(theme)
    weakest = {}
    for cid in IDS:
        s = _samples(cid)
        for k in ("hair", "skin", "top", "legs"):
            d = float(np.linalg.norm(_lab(s[k]) - _lab(bands[k])))
            weakest[(cid, k)] = d
            assert d >= MIN_DELTA_E, (theme, cid, k, round(d, 1))
    assert len(weakest) == 20


# ----------------------------------------------------------------------------- sharpness
def _edge_energy(im):
    g = np.asarray(im.convert("L"), float)
    return float((np.abs(np.diff(g, axis=0)).sum() + np.abs(np.diff(g, axis=1)).sum()) / max(1, (g > 0).sum()))


@pytest.mark.parametrize("cid", ["amara", "samuel"])
def test_4k_is_drawn_at_native_size_not_enlarged(cid):
    """Every piece is vector and rasterised at the size it is drawn: a 4K figure has the finer edges of a 4K drawing, not those of a 1080p picture stretched by two."""
    lo = vp.Presenter(folder(cid), 1.5, 1.07, "front")
    hi = vp.Presenter(folder(cid), 3.0, 1.07, "front")
    a = Image.new("RGBA", (460, 520), (240, 240, 240, 255))
    b = Image.new("RGBA", (920, 1040), (240, 240, 240, 255))
    lo.draw(a, 230, 500, {"mouth": "wide"}, only="head")
    hi.draw(b, 460, 1000, {"mouth": "wide"}, only="head")
    stretched = a.resize(b.size, Image.BILINEAR)
    assert hi.pieces["head"].img.width == pytest.approx(2 * lo.pieces["head"].img.width, abs=3)
    assert _edge_energy(b) > 1.08 * _edge_energy(stretched)
    assert np.asarray(b.convert("L")).std() > 0 and b.getbbox() is not None


def test_a_real_4k_frame_renders_the_human_cast():
    im = _frame("16:9", ["amara", "daniel"], "amara", "paper", res="2160p")
    assert im.size == (3840, 2160)
    im = _frame("9:16", ["kenji"], "kenji", "midnight", res="2160p")
    assert im.size == (2160, 3840)


# ----------------------------------------------------------------------------- the other characters are untouched
def test_the_ten_original_characters_load_exactly_as_before():
    assert vp.HEAD_U == 100.0
    for cid in ("ines", "david", "priya", "mateo", "fox", "owl", "bear", "cat", "parrot", "turtle"):
        ch = vp.load(cid, 2.0)
        assert "head_u" not in ch.cfg and "shoe_front" not in ch.cfg and 270 < ch.height < 300
        assert cid not in PH.HUMANS
    assert pp.ORDER == ("ines", "david", "priya", "mateo", "fox", "owl", "bear", "cat", "parrot", "turtle") and pp.OPTIONS == ("auto", "none") + pp.ORDER


def test_the_named_gestures_wave_count_thumb_use_the_hands_of_the_character():
    """Three gestures planned by name (the planner picks them from the words): a wave (open palm raised), counting (one, two, three fingers) and a thumb up; every peak draws a real picture."""
    for cid in IDS:
        ch = vp.load(cid, 2.0, PH.HUMANS[cid]["size"])
        perf = cg.Performance(seed=0.5, content_side=1, geom=ch.g)
        perf.gesture("wave", 1.0)
        perf.gesture("count", 3.5)
        perf.gesture("thumb", 6.5)
        shapes, imgs = set(), set()
        for i in range(0, 270):
            pose, _ = perf.pose(i / 30.0, ch.g)
            shapes |= set(pose.get("hand_shape") or ())
            if i % 15 == 0:
                im = Image.new("RGBA", (500, 700), (0, 0, 0, 0))
                ch.draw(im, 250, 680, pose)
                imgs.add(im.tobytes())
        assert {"open", "thumb"} <= shapes and shapes & {"one", "two", "three"}, (cid, shapes)
        assert len(imgs) >= 8
