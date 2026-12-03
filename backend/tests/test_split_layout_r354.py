"""R354: the board layout for the REAL card (engine/split_layout.py). Deterministic geometry, no model, no AWS, invented words only.

The labels' SHAPE of the owner's first real result (two-to-three word labels such as 'Tipo de acceso', 'Editor de trabajo', 'Interfaz gráfica', 'Accesos y diseño', which collided in a narrow card) is mirrored with
invented words. For several panel shapes (9:16, 4:5, 1:1, 16:9: each leaves the board a different card), item counts 1 to 6, lists and processes, with and without drawings, the layout the renderer will use
must have: no overlap, no label touching a drawing, nothing off the card, the heading centred, no handwriting under MIN_FONT_PX, no arrow without a clean way, and the whole card used (centred, not empty)."""
import pytest

from engine import recording_split as rs
from engine import split_boards as sb
from engine import split_layout as sl
from engine.scenes.elements import whiteboard as wbe

LEAD = {"text": "hola", "t0": 0.5}


@pytest.fixture(autouse=True)
def _fixture_library(monkeypatch):
    """The drawings come from the fixture packages, whatever another test left in the environment (a layout depends on the drawings' shapes)."""
    import os
    from engine.whiteboard import library
    monkeypatch.setenv("WHITEBOARD_DIR", os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard"))
    library._pkgs.clear()
    from engine import split_layout
    split_layout._CACHE.clear()
OWNER_SHAPE = [("Tipo de pan", "sun"), ("Maestro de obra", "piggy_bank"), ("Horno de leña", None), ("Masa y reposo", None), ("Fuego lento", None), ("Pan y sal", "plant_sprout")]   # drawings: the three packages of tests/fixtures/whiteboard
HEADINGS = ["Hornear pan", "Masa madre y harina de fuerza", "Accesos y diseño"]
SHAPES = {"9:16": 9 / 16, "4:5": 0.8, "1:1": 1.0, "16:9": 16 / 9}


def props_of(heading, kind, n, drawings=True):
    body = []
    for k, (label, oid) in enumerate(OWNER_SHAPE[:n]):
        body.append({"label": label, "oid": oid if drawings else None, "say": label.split()[0].lower(), "t": 1 + 2 * k})
    items = sb.build_items(heading, kind, body, LEAD)
    props = wbe._sanitize({"items": items})
    props["cues"] = [0.2 + i for i in range(len([i for i in props["items"] if i.get("say")]))]
    props["first_at"] = 2
    return props


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("kind", ["list", "process"])
@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("drawings", [True, False])
def test_the_layout_for_the_real_card_has_no_collision_and_is_readable(shape, kind, n, drawings):
    g = rs.geometry("left", False, "paper", SHAPES[shape])
    cw, ch = g["board"]["w"], g["board"]["h"]
    props = props_of(HEADINGS[n % 3], kind, n, drawings)
    out, k, info = sl.fit_board(props, cw, ch)
    assert info["clean"], (shape, kind, n, drawings, info["problems"])
    assert n > 4 or info["dropped"] == 0                                                        # up to four things are always all shown; a card too small for five or six shows fewer, never overlaps
    assert len([i for i in out["items"] if i["id"].startswith("k") and not i["id"].endswith("t")]) == n - info["dropped"] and len(out["cues"]) == len([i for i in out["items"] if i.get("say")])
    rep = info["report"]
    W, H = sl.card_units(cw, ch, k)
    assert rep["overlaps"] == [] and rep["collisions"] == [] and rep["close_texts"] == []
    assert min(rep["text_sizes"].values()) / k >= sl.MIN_FONT_PX                                  # the minimum handwriting, in design pixels of the 1080-high frame
    h = rep["boxes"]["h"]
    assert abs((h[0] + h[2]) / 2 - W / 2) <= sl.CENTRE_TOL * W + 1e-6                             # the heading is centred in the card
    for i, (x0, y0, x1, y1) in rep["boxes"].items():
        if rep["kinds"][i] in ("draw", "write", "chart"):
            assert x0 >= 0 and y0 >= 0 and x1 <= W and y1 <= H, i                                 # nothing off the card
    assert rep["coverage"] >= sl.MIN_COVERAGE
    for i, lines in rep["text_lines"].items():
        assert i == "h" or lines <= 2


def test_the_owners_shape_in_the_old_narrow_card_collided_and_in_the_real_card_does_not():
    """The pre-R354 card was 934 x 866 design units for every video; the labels met there. The same items in the card the 9:16 panel leaves are clean, and the layout never says 'clean' for a card it cannot satisfy."""
    props = props_of("Accesos y diseño", "list", 4, True)
    g = rs.geometry("left", False, "paper", 9 / 16)
    assert g["board"]["w"] == 1240 and g["board"]["h"] == 876                                       # R416: the 608-wide panel is flush with the frame edge; the board took the margin the panel gave up
    out, k, info = sl.fit_board(props, g["board"]["w"], g["board"]["h"])
    assert info["clean"] and k <= 1.5
    tiny, _k, bad = sl.fit_board(props, 420, 300)                                                   # a card far too small for four labelled things
    assert bad["clean"] is False and bad["problems"]


def test_check_names_each_kind_of_fault():
    base = {"overlaps": [], "collisions": [], "close_texts": [], "arrows": {}, "boxes": {"h": [500, 40, 700, 140], "k1": [100, 300, 300, 500]}, "kinds": {"h": "write", "k1": "draw"},
            "text_sizes": {"h": 158.0}, "text_lines": {"h": 1}, "coverage": 0.4}
    W, H = 1200.0, 800.0
    assert [m for m in sl.check(base, (W, H), 1.0) if "centred" not in m and "bottom" not in m] == []
    assert any("overlaps" in m for m in sl.check({**base, "overlaps": [["a", "b"]]}, (W, H), 1.0))
    assert any("off the card" in m for m in sl.check({**base, "boxes": {**base["boxes"], "k1": [100, 300, 1300, 500]}}, (W, H), 1.0))
    assert any("apart" in m for m in sl.check({**base, "boxes": {**base["boxes"], "k2": [310, 300, 500, 500]}, "kinds": {**base["kinds"], "k2": "write"}}, (W, H), 1.0))
    assert any("px" in m for m in sl.check({**base, "text_sizes": {"h": 40.0}}, (W, H), 1.0))
    assert any("middle" in m for m in sl.check({**base, "boxes": {**base["boxes"], "h": [100, 40, 300, 140]}}, (W, H), 1.0))
    assert any("wraps" in m for m in sl.check({**base, "text_lines": {"h": 1, "k1": 3}}, (W, H), 1.0))
    assert any("empty" in m for m in sl.check({**base, "coverage": 0.05}, (W, H), 1.0))


def test_the_minimum_font_is_stated_and_the_engines_own_floor_respects_it():
    from engine.whiteboard import spec
    assert sl.MIN_FONT_PX == 48.0 and spec.TEXT_MIN / max(sl.K_LADDER) >= sl.MIN_FONT_PX


def test_the_whole_card_is_the_picture_so_the_heading_is_centred_whatever_the_ink_does():
    props = props_of("Hornear pan", "process", 3, True)
    g = rs.geometry("left", False, "paper", 9 / 16)
    out, k, info = sl.fit_board(props, g["board"]["w"], g["board"]["h"])
    from engine.scenes.base import SceneCtx
    ctx = SceneCtx(frame=rs.BoardFrame("16:9", "1080p", None, None, None, None, g["board"]["w"], g["board"]["h"], sl.PAD, k), captions=False)
    board, cam, geo, rep = wbe.build(out, 12.0, ctx, 600, 438, fit="board")
    assert cam.at(3.0)[0] == 0.0 and cam.at(3.0)[1] == 0.0 and abs(cam.at(3.0)[2] - sl.card_units(g["board"]["w"], g["board"]["h"], k)[0]) < 1e-6
