"""R325/R331: the sketchboard looks (paper, night, neon): engine/whiteboard/looks.py, the typed `edit.look` and the code-chosen default. Deterministic, in memory, no model."""
import os
import time

import numpy as np
import pytest

os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")

from tests.element_utils import render  # noqa: E402
from common import edit_intent, edit_split, intake  # noqa: E402
from engine import recording_split as rs  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.whiteboard import board as bd, looks  # noqa: E402

EL = ELEMENTS["whiteboard"]
ITEMS = [{"id": "t", "write": "Saving a little", "zone": "top", "size": "l", "say": "saving"}, {"id": "p", "draw": "piggy_bank", "zone": "left", "say": "save"},
         {"id": "s", "draw": "sun", "zone": "right", "say": "sun"}, {"id": "l", "write": "it grows", "zone": "bottom", "ink": "blue", "say": "grows"},
         {"id": "c", "chart": "bars", "values": [1, 2, 3], "labels": ["a", "b", "c"], "zone": "centre", "color": "green", "say": "more"}]
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def props(look="paper"):
    p = EL.sanitize({"items": ITEMS, **({"look": look} if look != "paper" else {})})
    p["cues"] = [1.0 + 0.8 * i for i in range(len(EL.anchors(p)))]
    return p


def frame(look="paper", lt=7.0, aspect="16:9"):
    return render("whiteboard", props(look), lt, 8.0, theme="paper", aspect=aspect)


def test_paper_is_today_exactly():
    assert looks.clean(None) == looks.clean("bogus") == "paper"
    assert "look" not in props("paper") and "look" not in EL.sanitize({"items": ITEMS, "look": "paper"})
    im = frame("paper")
    assert looks.glow(im, "paper") is im and looks.glow(im, "night") is im          # no pass for a look without a glow
    assert np.array_equal(np.asarray(frame("paper")), np.asarray(render("whiteboard", EL.sanitize({"items": ITEMS, "look": "bogus"}) | {"cues": props()["cues"]}, 7.0, 8.0, theme="paper")))
    b = bd.Board(400, 300, 1.0)
    from PIL import Image

    r = np.random.default_rng(7)                                           # today's paper, rebuilt from its own formula: the same bytes
    low = r.normal(0, 1, (300 // 48 + 2, 400 // 48 + 2)).astype(np.float32)
    tex = np.asarray(Image.fromarray(low).resize((400, 300), Image.BICUBIC), np.float32)
    assert np.array_equal(b.paper, np.clip(np.array(bd.PAPER, np.float32)[None, None, :] + tex[..., None] * 0.8 + 0.5, 0, 255).astype(np.uint8))


def test_neon_sheet_is_pure_black_and_strokes_are_bright():
    b = bd.Board(400, 300, 1.0, paper=looks.NEON_PAPER, look="neon")
    assert int(b.paper.max()) == 0
    a = np.asarray(frame("neon"), np.float32)
    assert float(np.median(a)) == 0.0
    lum = a @ LUMA
    assert (lum > 150).mean() > 0.01 and a.max() > 230


def test_contrast_floor_for_every_ink():
    for name, rgb in looks.NEON_INKS.items():
        assert looks.contrast(rgb, looks.NEON_PAPER) >= looks.NEON_MIN_CONTRAST, name
    for rgb in looks.NEON_COLOURS.values():
        assert looks.contrast(rgb, (0, 0, 0)) >= looks.NEON_MIN_CONTRAST
    for name, rgb in looks.NIGHT_INKS.items():
        assert looks.contrast(rgb, looks.NIGHT_PAPER) >= looks.NIGHT_MIN_CONTRAST, name


def test_neon_drawings_are_outlines_with_palette_colours_and_variety():
    from engine.whiteboard import library, spec

    items = [{"id": "p", "draw": "piggy_bank", "zone": "left", "size": "l"}, {"id": "s", "draw": "sun", "zone": "right", "size": "l"}, {"id": "q", "draw": "plant_sprout", "zone": "centre", "size": "m"}]
    board, _, _ = spec.compile_board(items, {}, 8.0, (3840.0, 2160.0), 0.3, library.load, look="neon")
    assert int(board.fill_a.max()) == 0                                  # outline only, no fills
    cols = {tuple(int(v) for v in c) for c in board.ink_rgb[board.ink_a > 128]}
    assert cols <= set(looks.NEON_COLOURS.values()) | set(looks.NEON_INKS.values()) and len(cols) >= 2
    again, _, _ = spec.compile_board(items, {}, 8.0, (3840.0, 2160.0), 0.3, library.load, look="neon")
    assert np.array_equal(board.ink_rgb, again.ink_rgb)                  # deterministic recolour
    paper, _, _ = spec.compile_board(items, {}, 8.0, (3840.0, 2160.0), 0.3, library.load)
    assert int(paper.fill_a.max()) > 0                                   # paper keeps its fills


def test_no_more_than_three_flashes_a_second():
    ims = [np.asarray(render("whiteboard", props("neon"), 0.5 + i / 30.0, 8.0, theme="paper"), np.float32) for i in range(60)]
    lin = np.array([float(((a / 255.0) ** 2.2 @ LUMA).mean()) for a in ims])
    d = np.diff(lin)
    thr = 0.10 * max(lin.max(), 1e-6)
    sign = [int(np.sign(x)) for x in d if abs(x) > thr]
    flips = sum(1 for a, b in zip(sign, sign[1:]) if a != b)
    assert flips <= 3                                                     # opposing changes of 10 % of the peak mean luminance in two seconds of drawing (a drawing frame only ever adds light)


def test_glow_is_deterministic_cheap_and_adds_light_around_strokes():
    from PIL import Image

    im = Image.new("RGB", (1920, 1080), (0, 0, 0))
    im.paste((0, 238, 255), (900, 500, 1000, 508))
    g1, g2 = looks.glow(im), looks.glow(im)
    assert np.array_equal(np.asarray(g1), np.asarray(g2))
    a, o = np.asarray(g1, int), np.asarray(im, int)
    assert a[504, 960].sum() >= o[504, 960].sum() and a[490, 960].sum() > 0 and a[300, 300].sum() == 0
    t = time.perf_counter()
    for _ in range(5):
        looks.glow(im)
    assert (time.perf_counter() - t) / 5 < 0.15


def test_split_neon_background_is_black_everywhere_but_the_card_and_panel_area():
    geo = rs.geometry("left", False, "neon", 9 / 16)
    assert geo["look"] == "neon"
    st = rs._static_layer({"geo": geo, "headline": ""}, (960, 540))
    s = 960 / 1920.0
    px, py, pw, ph = rs.Region.of(geo["panel"]).scaled(s)
    assert int(st[:5].max()) == 0 and int(st[py + 10:py + ph - 10, px + 10:px + pw - 10].max()) == 0   # panel area black: an alpha panel can sit on it
    assert int(st.max()) == 0                                              # and the whole static layer (no headline) is pure black
    assert rs.geometry("left", False, "bogus")["look"] == "paper"


def test_split_board_card_renders_in_each_look():
    ims = {}
    for lk in looks.LOOK_NAMES:
        bds = [{"t0": 0.0, "t1": 8.0, "props": props("paper")}]
        tr = rs.BoardTrack(bds, {"x": 600, "y": 168, "w": 1260, "h": 876}, 960, look=lk)
        ims[lk] = tr.frame(7.0)
    assert ims["paper"].mean() > 200 and ims["night"].mean() < 90 and ims["neon"].mean() < 40
    assert int(ims["neon"][2:6, 2:6].max()) == 0                           # the card's own sheet is the same black


def test_look_is_typed_and_chosen_by_code():
    assert edit_split.clean_look("Neon") == "neon" and edit_split.clean_look("dark") == "night" and edit_split.clean_look("loud") is None and edit_split.clean_look(3) is None
    assert edit_split.look_default({}, recording=True) == "paper" and edit_split.look_default(None) == "paper"
    assert edit_split.look_default({"cutout": True}, recording=True) == "neon" and edit_split.look_default({"cutout": True}, recording=False) == "paper"
    assert edit_split.look_default({"cutout": True, "look": "paper"}, recording=True) == "paper"       # what was said wins
    assert edit_split.look_default({"look": "night"}, recording=True) == "night" and edit_split.look_default({"look": "zzz"}) == "paper"
    assert edit_intent.clean({"spine": "recording", "look": "neon"})["look"] == "neon"
    assert "look" not in edit_intent.clean({"spine": "recording"})
    st = edit_intent.state_of(edit_intent.resolve({"spine": "recording", "layout": "split", "look": "night"}, {}, {"videos": [{"id": "a", "duration": 87.0, "raw": True, "has_audio": True}]}))
    assert st["look"] == "night" and edit_intent.route_of({"edit_route": {**st, "look": "x"}}).get("look") is None


def test_request_check_names_the_field_without_a_rule():
    shape = intake._EDIT_SHAPE.replace("{{", "{").replace("}}", "}")
    assert '"look": "paper|night|neon"|null' in shape and '"look"' in intake._EDIT_READ
    for w in ("must", "never", "always", "credits"):
        assert w not in intake._EDIT_READ
