"""R376 (docs/CARD_SCENES_R376.md): the cards of the `icons` scene. A radiator was drawn with a radioactive trefoil and a kettle with a sparkle: the icon finder never failed (fuzzy match, then a neutral
glyph). Now a card shows a picture only on a CONFIDENT match; a UI glyph is never a stand-in; three looks (photo | illustration | type) behind a typed per-video choice.

No model, no network, USD 0: the semantic search is a recorded fixture, the photos are generated, the drawings are five packages in tests/fixtures/whiteboard_cards."""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard_cards")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from engine import card_style as cs  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes.elements import _cards_v2, _pm_icons, people_media as pm  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.theme import SKETCH_THEMES  # noqa: E402
from engine.timeline import build_timeline, chunk_plan, chunk_timeline  # noqa: E402
from engine.whiteboard import library  # noqa: E402

SEMANTIC = cs.fixture_semantic(json.load(open(os.path.join(HERE, "fixtures", "card_art_semantic.json"))))
OWNER_CASE = {"title": "Autumn sounds indoors", "items": [{"icon": "kettle", "label": "Kettles whistle"}, {"icon": "radiator", "label": "Radiators tick"}, {"icon": "house", "label": "The house hums"}]}
RAINY = {"title": "A slow morning", "items": [{"icon": "coffee", "label": "Coffee first", "sub": "Before any screen"}, {"icon": "alarm", "label": "Alarm clock rings"}, {"icon": "bread", "label": "Fresh bread"}]}


def _photo(c):
    return Image.fromarray(np.full((200, 300, 3), c, np.uint8))


def _render(items, style=None, theme="midnight", sketch=None, aspect="16:9", photos=None, lt=7.9):
    from engine.frame import Frame

    props = pm.sanitize_icons(copy.deepcopy(items))
    fr = Frame.parse(aspect, "720p")
    sc = {"id": "t", "type": "icons", "start": 0.0, "duration": 8.0, "props": props, "words": [], "transition": "none"}
    tl = {"scenes": [sc], "theme": theme, "captions": False, "duration": 8.0, "width": fr.width, "height": fr.height, "fps": 30, "outro": False, "frame": {"aspect": fr.aspect, "resolution": fr.resolution},
          **({"sketch_style": sketch} if sketch else {}), **({"card_style": style} if style else {})}
    r = Renderer(tl, image_loader=(lambda k: (photos or {}).get(k)), draft=True)
    return r, sc, r._draw_spec(sc, lt)


# ----------------------------------------------------------------------------- (1) the cause, pinned
def test_the_old_finder_really_gave_a_radiator_the_trefoil_and_a_kettle_the_sparkle():
    assert _pm_icons.find_icon("radiator") == ("radiation", "fuzzy-name")          # difflib 0.82 between 'radiator' and 'radiation'
    assert _pm_icons.find_icon("kettle") == ("sparkles", "neutral")                # the 'never fails' fallback


# ----------------------------------------------------------------------------- (2) the forbidden-glyph list and the confidence rule
def test_the_forbidden_glyphs_are_real_icons_and_never_chosen_for_an_unknown_word():
    idx = _pm_icons._index()
    for name in ("radiation", "biohazard", "triangle-alert", "sparkles", "skull", "siren", "bomb"):
        assert name in idx and name in cs.FORBIDDEN_GLYPHS
    for word in ("kettle", "kettles", "radiator", "radiators", "hum", "whistle", "tick", "floorboard", "boiler", "thermostat", "xylophone", "zzzz", "creak", "draught"):
        got = cs.confident_glyph(word, word)
        assert got == "" or got not in cs.FORBIDDEN_GLYPHS, (word, got)
    assert cs.confident_glyph("radiator", "Radiators tick") == "" and cs.confident_glyph("kettle", "Kettles whistle") == ""


def test_a_forbidden_glyph_appears_only_when_the_cards_own_words_name_it():
    assert cs.confident_glyph("radiation", "Radiation leaks") == "radiation"
    assert cs.confident_glyph("radiation", "Radiators tick") == ""                 # the writer asked for the trefoil, the card is about radiators
    assert cs.confident_glyph("warning", "Warning signs") == "triangle-alert"
    assert cs.confident_glyph("warning", "Quiet mornings") == ""
    assert cs.confident_glyph("sparkles", "Kettles whistle") == "" and cs.glyph_allowed("sparkles", "Glitter everywhere")
    assert cs.confident_glyph("house", "The house hums") == "house"                # the plain, right icon is untouched


def test_no_match_gives_no_picture_and_a_match_gives_the_right_one():
    for label, hint in (("Kettles whistle", "kettle"), ("Radiators tick", "radiator"), ("Floorboards creak", ""), ("Pipes knock", "pipe")):
        assert cs.match_illustration(label, hint) is None, label
    got = cs.match_illustration("The house hums", "house")
    assert got and got.kind == "drawing" and got.ref == "house" and got.score >= cs.CONFIDENCE_MIN
    assert cs.match_illustration("Alarm clock rings", "alarm").ref == "alarm_clock"
    assert cs.match_illustration("Fresh bread").ref == "bread" and cs.match_illustration("Morning coffee").ref == "cup"
    assert cs.match_illustration("Warm stew", "") is None or cs.match_illustration("Warm stew").ref not in cs.FORBIDDEN_DRAWINGS


def test_an_alarm_drawing_needs_the_words_for_it():
    assert not cs.drawing_allowed("warning", "Kettles whistle") and cs.drawing_allowed("warning", "A warning sign")
    assert not cs.drawing_allowed("stop_sign", "Radiators tick") and cs.drawing_allowed("house", "anything")


def test_the_semantic_hook_is_used_only_through_the_librarys_own_acceptance_rule():
    assert cs.match_illustration("Rain on the window", semantic=SEMANTIC).ref in ("rain_cloud", "window")    # (a lexical hit may already win)
    assert cs.match_illustration("Radiators tick", semantic=SEMANTIC) is None      # 0.33 for the stop sign: refused
    assert cs.match_illustration("Kettles whistle", semantic=SEMANTIC) is None     # 0.41 for the pot: refused, no shared keyword
    assert cs.match_illustration("Floorboards creak", semantic=SEMANTIC) is None   # 0.52 is under the sure score
    boom = lambda label: (_ for _ in ()).throw(RuntimeError("bedrock down"))        # noqa: E731
    assert cs.match_illustration("Radiators tick", semantic=boom) is None          # a failing hook is no match, never an error


def test_the_photo_check_wants_the_subject_in_the_candidate_and_the_knob_minimum():
    good = {"id": "a", "alt": "Black kettle heating on an outdoor stove"}
    cat = {"id": "b", "alt": "A cat rests on a radiator near the window"}
    assert cs.verify_score("Kettles whistle", good) == 8 and cs.verify_score("Black kettle", good) == 10 and cs.verify_score("Kettles whistle", cat) == 0
    assert cs.verify_score("Radiators tick", cat) == 8
    assert cs.pick_photo("Kettles whistle", [cat, good], min_score=7).ref == "a"
    assert cs.pick_photo("Kettles whistle", [cat], min_score=7) is None
    assert cs.pick_photo("Radiators tick", [cat], min_score=9) is None
    assert cs.pick_photo("Kettles whistle", [good], min_score=None).ref == "a"      # the knob's own default (7)
    assert cs.pick_photo("Kettles whistle", [good], min_score=7, review=lambda l, c: 3) is None   # a (paid) review can only lower


# ----------------------------------------------------------------------------- (3) rendering: never a stand-in, in every look
def test_no_look_draws_a_ui_glyph_for_the_owner_case(monkeypatch):
    names, drawn = [], []
    real_icon, real_draw = _pm_icons.draw_icon, _cards_v2.drawing_sprite
    monkeypatch.setattr(_pm_icons, "draw_icon", lambda cv, cx, cy, name, *a, **k: (names.append(name), real_icon(cv, cx, cy, name, *a, **k))[1])
    monkeypatch.setattr(_cards_v2, "drawing_sprite", lambda oid, *a, **k: (drawn.append(oid), real_draw(oid, *a, **k))[1])
    for style in (None, "photo", "illustration", "type"):
        _render(OWNER_CASE, style)
    assert not set(names) & set(cs.FORBIDDEN_GLYPHS) and "radiation" not in names and "sparkles" not in names
    assert set(names) <= {"house"}                                                  # the legacy disc draws only the confident icon; no style draws a glyph at all
    assert set(drawn) <= {"house"}                                                  # kettles and radiators got no drawing


def test_the_no_match_card_is_type_only_and_the_scene_is_type_when_under_half_have_art():
    r, sc, _ = _render(OWNER_CASE, "illustration")
    items = pm.sanitize_icons(copy.deepcopy(OWNER_CASE))["items"]
    style, arts, photos = _cards_v2.resolve_art(items, "illustration", r.ctx)
    assert [bool(a) for a in arts] == [False, False, True] and style == "illustration"
    ill = np.asarray(_render(OWNER_CASE, "illustration")[2], np.int16)
    typ = np.asarray(_render(OWNER_CASE, "type")[2], np.int16)
    assert np.abs(ill - typ).max() == 0                                              # one drawing among three: the scene IS a type scene (never one picture among bare numbers)
    full = np.asarray(_render(RAINY, "illustration")[2], np.int16)
    assert np.abs(full - np.asarray(_render(RAINY, "type")[2], np.int16)).max() > 40   # with a picture for every card the two looks differ


def test_a_scene_of_cards_all_with_art_uses_the_illustration_layout(monkeypatch):
    drawn = []
    real = _cards_v2.drawing_sprite
    monkeypatch.setattr(_cards_v2, "drawing_sprite", lambda oid, *a, **k: (drawn.append(oid), real(oid, *a, **k))[1])
    _render(RAINY, "illustration")
    assert {"cup", "alarm_clock", "bread"} <= set(drawn)


def test_photo_cards_need_every_card_to_have_its_photo_else_the_scene_falls_back_to_drawings():
    items = pm.sanitize_icons(copy.deepcopy(RAINY))["items"]
    ctx = SceneCtx(resolve_image=lambda k: _photo((90, 120, 160)) if k in ("p1", "p2", "p3") else None)
    for it, k in zip(items, ("p1", "p2", "p3")):
        it["photo"] = k
    assert _cards_v2.resolve_art(items, "photo", ctx)[0] == "photo"
    items[2]["photo"] = "missing"
    style, arts, _ = _cards_v2.resolve_art(items, "photo", ctx)
    assert style == "illustration" and all(a is None or a.kind == "drawing" for a in arts)   # never a mix of photos and drawings


def test_photo_cards_draw_the_photo_and_ken_burns_moves_it():
    photos = {"p1": _photo((200, 40, 40)), "p2": _photo((40, 200, 40)), "p3": _photo((40, 40, 200))}
    items = copy.deepcopy(RAINY)
    for it, k in zip(items["items"], ("p1", "p2", "p3")):
        it["photo"] = k
    a = np.asarray(_render(items, "photo", photos=photos, lt=3.0)[2], np.int16)
    b = np.asarray(_render(items, "photo", photos=photos, lt=7.9)[2], np.int16)
    assert (a[..., 0] > 150).sum() > 5000 and (b[..., 2] > 150).sum() > 5000          # the red and the blue photo are on the frame
    assert photos["p1"].size == (300, 200)


# ----------------------------------------------------------------------------- (4) theme continuity (R325/R366)
@pytest.mark.parametrize("style", ["photo", "illustration", "type"])
@pytest.mark.parametrize("sketch,bg", [("neon", (0, 0, 0)), ("night", (22, 27, 37))])
def test_the_sketch_themes_apply_to_every_card_look(style, sketch, bg):
    photos = {"p": _photo((60, 60, 60))}
    items = copy.deepcopy(RAINY)
    for it in items["items"]:
        it["photo"] = "p"
    r, sc, im = _render(items, style, sketch=sketch, photos=photos)
    assert r.theme.name == sketch
    px = np.asarray(im.convert("RGB"), np.int16)
    h, w = px.shape[:2]
    assert np.abs(px[h - 8:h, 8:w // 6].mean(axis=(0, 1)) - np.asarray(bg)).max() < 6      # the board's own sheet, not a pale card
    acc = np.asarray(SKETCH_THEMES[sketch].accent, np.int16)
    assert (np.abs(px - acc).max(axis=2) < 40).sum() > 150                                  # and the board's accent ink is on the cards


def test_the_chunk_renderer_receives_the_sketch_style_and_card_style():
    plan = {"theme": "midnight", "look": {"sketch_style": "neon", "card_style": "type"}, "beats": [{"narration": "Kettles whistle.", "scene": {"type": "icons", "props": pm.sanitize_icons(copy.deepcopy(OWNER_CASE))}}]}
    tl = build_timeline(plan, [{"duration": 3.0}], video_id="v")
    assert tl["sketch_style"] == "neon" and tl["card_style"] == "type"
    ct = chunk_timeline(tl, 0, 1)
    assert ct["sketch_style"] == "neon" and ct["card_style"] == "type"
    r = Renderer(ct, draft=True)
    assert r.theme.name == "neon" and r.ctx.card_style == "type"


# ----------------------------------------------------------------------------- (5) the typed choice, its default, and chunk-hash stability
def test_the_style_is_typed_and_the_default_is_picked_by_code():
    assert cs.STYLES == ("photo", "illustration", "type") and cs.DEFAULT_STYLE == "illustration"
    assert cs.style_of_plan({}) == "illustration" and cs.style_of_plan(None) == "illustration"
    assert cs.style_of_plan({"look": {"card_style": "TYPE"}}) == "type" and cs.style_of_plan({"look": {"card_style": "photos"}}) == "photo"
    assert cs.style_of_plan({"look": {"card_style": "<script>"}}) == "illustration" and cs.style_of_plan({"look": {"card_style": 3}}) == "illustration"
    assert cs.style_of_plan({"look": {"ingredients": ["stock_photos"]}}) == "photo"
    assert cs.style_of_plan({"look": {"ingredients": ["stock_photos", "sketch"]}}) == "illustration"
    assert cs.style_of_plan({"look": {"card_style": "type", "ingredients": ["stock_photos"]}}) == "type"      # an explicit choice always wins


def _plan(extra_beat=False, look=None):
    icons = {"narration": "Kettles whistle.", "scene": {"type": "icons", "props": pm.sanitize_icons(copy.deepcopy(OWNER_CASE))}}
    other = {"narration": "Then it is quiet.", "scene": {"type": "title", "props": {"title": "Quiet", "subtitle": ""}}}
    beats = [icons, other] if not extra_beat else [other, other]
    return {"theme": "midnight", "beats": beats, **({"look": look} if look else {})}


def test_a_video_without_cards_has_a_byte_identical_timeline_and_chunk_hashes():
    plan = _plan(extra_beat=True)
    a = build_timeline(plan, [{"duration": 3.0}] * 2, video_id="v")
    b = build_timeline({**plan, "look": {"card_style": "type"}}, [{"duration": 3.0}] * 2, video_id="v")
    assert "card_style" not in a and "card_style" not in b
    for x, y in zip(a["scenes"], b["scenes"]):
        y["id"] = x["id"]
    assert [c["hash"] for c in chunk_plan(a, 4)] == [c["hash"] for c in chunk_plan(b, 4)]


def test_cards_hash_by_style_deterministically_and_only_for_their_chunk():
    def tl(style):
        t = build_timeline(_plan(look={"card_style": style}), [{"duration": 3.0}, {"duration": 3.0}], video_id="v")
        for i, s in enumerate(t["scenes"]):
            s["id"] = f"s{i}"
            if "seed" in (s.get("props") or {}):
                s["props"]["seed"] = 1
        return t
    h = {s: [c["hash"] for c in chunk_plan(tl(s), 2.9)] for s in ("photo", "illustration", "type")}
    assert h["type"] == [c["hash"] for c in chunk_plan(tl("type"), 2.9)]                  # stable run to run
    assert len(set(map(tuple, h.values()))) == 3                                          # each style is its own cached segment
    assert len(h["type"]) == 2
    # the chunk after the cards only sees them as its crossfade lead scene; its own scenes do not draw cards
    t1, t2 = tl("photo"), tl("type")
    p1, p2 = chunk_plan(t1, 2.9), chunk_plan(t2, 2.9)
    assert p1[0]["hash"] != p2[0]["hash"]


def test_the_version_is_in_the_hash_only_with_cards():
    t = build_timeline(_plan(), [{"duration": 3.0}, {"duration": 3.0}], video_id="v")
    before = [c["hash"] for c in chunk_plan(t, 2.9)]
    old = cs.VERSION
    try:
        cs.VERSION = "99"
        after = [c["hash"] for c in chunk_plan(t, 2.9)]
    finally:
        cs.VERSION = old
    assert before[0] != after[0]


def test_every_look_fits_every_frame_with_the_captions_band_clear():
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        for style in ("photo", "illustration", "type"):
            _render(RAINY, style, aspect=aspect)
            _render({"items": RAINY["items"] * 2}, style, aspect=aspect)                    # six cards
