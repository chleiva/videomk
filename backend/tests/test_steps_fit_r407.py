"""R407: the `steps` cards keep every word inside their card. Golden matrix, no model, no network: counts x title shapes x languages x aspects, geometry from the same plan the
renderer draws (engine/scenes/elements/_step_cards.py), contrast ratios, the caption band, a pixel check on real frames, and the fallback levels.

Set R407_OUT=<dir> to also save the review PNGs of a few cases (not written by default)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from engine.frame import Frame, MIN_READABLE_PX  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.scenes.elements import _step_cards as SC  # noqa: E402
from engine.theme import SKETCH_THEMES, THEMES  # noqa: E402
from tests.element_utils import render  # noqa: E402

ASPECTS = ("16:9", "9:16", "1:1")
LANG = {
    "es": ["Jean recoge pruebas", "Acude a la Federación", "Paola y Emiliano ayudan", "El palacio recibe una sanción", "Debe reparar los daños", "La justicia llega al fin"],
    "en": ["Gather the evidence", "Go to the Federation", "Allies step in to help", "The palace gets a penalty", "It must repair the damage", "Justice arrives at last"],
    "de": ["Beweise sammeln", "Bundesverfassungsgerichtsentscheidung abwarten", "Verbraucherschutzverordnung tritt in Kraft", "Gesetzgebungsverfahren und Ausschussberatungen", "Schadensersatzverpflichtung", "Gerechtigkeit"],
}
LONG = {
    "es": "La fiscal Paola y el sabio Emiliano le acompañan a exigir justicia ante la Federación de los pueblos",
    "en": "The prosecutor and the old scholar go with her to demand that justice is finally done in front of everyone",
    "de": "Die Staatsanwältin und der alte Gelehrte begleiten sie, um endlich Gerechtigkeit vor allen Menschen einzufordern",
}
SHAPES = ("short", "long", "wrapped4", "details")


def steps_for(lang: str, n: int, shape: str):
    base = LANG[lang]
    out = []
    for i in range(n):
        lab = base[i % len(base)]
        if shape == "long":
            lab = lab + " " + base[(i + 1) % len(base)].lower()
        elif shape == "wrapped4":
            lab = " ".join([lab] * 3)
        st = {"label": lab}
        if shape == "details" and i % 2 == 0:
            st["detail"] = LONG[lang]
        out.append(st)
    return out


def area_for(aspect: str, captions: bool = True, title: bool = True):
    fr = Frame.parse(aspect)
    x0, y0, x1, y1 = fr.box(captions)
    top = {"16:9": 222, "9:16": 560, "1:1": 330}[aspect] if title else y0 + 50
    return fr, (float(x0), float(top + (10 if fr.landscape else 0)), float(x1), float(y1 - 10))


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("lang", sorted(LANG))
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7, 8])
def test_every_glyph_box_is_inside_its_card(aspect, lang, shape, n):
    fr, area = area_for(aspect)
    steps = steps_for(lang, n, shape)
    geo = SC.plan_steps(steps, area, fr.landscape, fr.type_scale)
    assert SC.verify(geo, area) == []
    assert len(geo.cards) == n
    bottom = fr.content_bottom(True)
    for c in geo.cards:
        x0, y0, x1, y1 = c.rect
        assert y1 <= bottom, "a card reaches into the caption band"
        assert c.S >= MIN_READABLE_PX
        for g in c.glyphs:
            assert g[0] >= x0 + SC.PAD_MIN and g[2] <= x1 - SC.PAD_MIN and g[1] >= y0 + SC.PAD_MIN and g[3] <= y1 - SC.PAD_MIN
    # a first-fit plan never trims; trimming is only the last resort and says so
    if shape in ("short", "details") and n <= 6 and aspect != "1:1":
        assert not geo.trimmed


def test_the_owner_case_is_a_balanced_3_plus_2_with_two_line_titles_inside_the_cards():
    fr, area = area_for("16:9")
    steps = steps_for("es", 5, "short")
    steps[2]["detail"] = "La fiscal Paola y el sabio Emiliano le acompañan a exigir justicia"
    geo = SC.plan_steps(steps, area, True, 1.0)
    assert geo.rows == [3, 2] and geo.layout == "grid"
    w = {round(c.rect[2] - c.rect[0], 1) for c in geo.cards}
    assert len(w) == 1, "equal widths"
    r2 = [c.rect for c in geo.cards[3:]]
    left, right = r2[0][0] - area[0], area[2] - r2[1][2]
    assert abs(left - right) < 1.0, "the short row is centred"
    assert geo.S >= 38
    # reading order connectors: one chevron per consecutive pair in a row and one elbow from the end of a row to the start of the next, none after the last card
    assert sorted(geo.connectors) == [0, 1, 2, 3]
    assert [geo.connectors[i][0] for i in range(4)] == ["chevron", "chevron", "elbow", "chevron"]


def test_portrait_five_steps_is_a_numbered_vertical_path():
    fr, area = area_for("9:16")
    geo = SC.plan_steps(steps_for("es", 5, "details"), area, False, fr.type_scale)
    assert geo.layout == "list"
    assert all(k == "chevron" for k, _ in geo.connectors.values())
    xs = {round(c.rect[0], 1) for c in geo.cards}
    assert len(xs) == 1


def test_no_card_overlaps_a_connector_end_or_the_heading():
    fr, area = area_for("16:9")
    geo = SC.plan_steps(steps_for("es", 6, "details"), area, True, 1.0)
    assert min(c.rect[1] for c in geo.cards) >= area[1]
    for i, (kind, pts) in geo.connectors.items():
        for px, py in pts[:-1] if kind == "elbow" else []:
            for c in geo.cards:   # the elbow runs in the gap, never across a card (its ends touch the edges of the two cards it joins)
                x0, y0, x1, y1 = c.rect
                assert not (x0 + 1 < px < x1 - 1 and y0 + 3 < py < y1 - 3)


def test_font_floor_then_hyphen_then_ellipsis_only_as_a_last_resort():
    long_label = {"label": "Verbraucherschutzverordnungsdurchführungsbestimmungen " * 3}
    assert SC._need(long_label, 300, 30, False) is None                 # not allowed to trim: the planner shrinks or changes layout instead
    w = SC._need(long_label, 300, 26, True)                              # at the floor, forced: hyphenated words, at most 3 lines, a clean ellipsis
    assert w is not None and w.trimmed and len(w.label) == 3 and w.label[-1].endswith("…")
    assert all(SC.text_w(t, "bold", 26) <= 300 for t in w.label)
    fr, area = area_for("16:9")
    geo = SC.plan_steps([long_label] + steps_for("de", 4, "short")[:2], area, True, 1.0)   # and the whole scene stays inside its cards in every case
    assert SC.verify(geo, area) == []


def test_the_ellipsis_and_hyphen_helpers():
    assert SC.ellipsize("short", "bold", 40, 400) == "short"
    cut = SC.ellipsize("one two three four five six seven eight", "bold", 40, 300)
    assert cut.endswith("…") and SC.text_w(cut, "bold", 40) <= 300 and "  " not in cut and not cut[:-1].endswith(" ")
    parts = SC.break_words(["Verbraucherschutzverordnungsdurchführung"], "bold", 40, 300)
    assert len(parts) >= 2 and all(SC.text_w(p, "bold", 40) <= 300 for p in parts) and parts[0].endswith("-")
    lines = SC.wrap_balanced("alpha beta gamma delta epsilon zeta eta", "bold", 40, 500)
    widths = [SC.text_w(x, "bold", 40) for x in lines]
    assert max(widths) - min(widths) < 0.7 * max(widths) and len(lines) >= 2


def test_fallback_levels_still_return_a_verified_plan():
    steps = steps_for("de", 6, "details")
    area = (80.0, 330.0, 1000.0, 700.0)               # far too small for six cards with details at the normal size
    geo = SC.plan_steps(steps, area, False, 1.12)
    assert geo.level >= 1 and SC.verify(geo, area) == []
    assert len(geo.cards) == 6
    with pytest.raises(ValueError):                    # an area nothing fits in is an error, never a plan with text outside a card
        SC.plan_steps(steps, (80.0, 330.0, 1000.0, 400.0), False, 1.12)


def test_verify_catches_text_outside_a_card():
    fr, area = area_for("16:9")
    geo = SC.plan_steps(steps_for("es", 3, "short"), area, True, 1.0)
    x0, y0, x1, y1 = geo.cards[0].rect
    geo.cards[0].glyphs.append((x0 + 20, y1 - 4, x0 + 80, y1 + 14))
    assert SC.verify(geo, area)


# ---------------------------------------------------------------- contrast
def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _lum(rgb):
    r, g, b = (_lin(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _over(fg, bg):
    a = fg[3] / 255.0
    return tuple(fg[i] * a + bg[i] * (1 - a) for i in range(3))


@pytest.mark.parametrize("name", sorted(list(THEMES) + list(SKETCH_THEMES)))
def test_text_contrast_on_the_card_is_aa_in_every_theme(name):
    th = THEMES.get(name) or SKETCH_THEMES[name]
    for bg in (th.bg_top, th.bg_bottom):
        card = _over(th.card, bg)
        muted_label = SC._mix(th.muted, th.text, SC.UNLIT)       # an earlier step, the dimmest label
        assert ratio(muted_label, card) >= 4.5, (name, "label")
        assert ratio(th.muted, card) >= 4.5, (name, "detail")
        assert ratio(th.text, card) >= 7.0, (name, "active label")
        for lit in (0.0, 1.0):                                    # the badge number (large bold text: 3:1)
            fill = SC._mix(th.muted, th.accent, lit)
            assert ratio(SC._ink(fill), fill) >= 3.0, (name, "badge", lit)


# ---------------------------------------------------------------- real frames
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("lang", ["es", "de"])
def test_rendered_frame_has_no_text_pixels_between_cards_or_below_them(aspect, lang, monkeypatch):
    seen = {}
    real = SC.plan_cached

    def spy(key, area, landscape, ts):
        g = real(key, area, landscape, ts)
        seen["geo"], seen["area"] = g, area
        return g

    monkeypatch.setattr(SC, "plan_cached", spy)
    props = ELEMENTS["steps"].sanitize({"title": "El camino" if lang == "es" else "Der Weg", "steps": steps_for(lang, 5, "details")})
    img = render("steps", props, 7.9, 8.0, aspect=aspect, captions=True)
    fr = Frame.parse(aspect)
    k = img.width / fr.W
    arr = np.asarray(img.convert("RGB"), np.int16)
    bright = arr.min(axis=2) > 205                  # the text colour is near white on the dark theme; connectors and badges are not
    geo, area = seen["geo"], seen["area"]
    assert SC.verify(geo, area) == []
    mask = np.zeros(bright.shape, bool)
    for c in geo.cards:
        a, b, c2, d = c.rect
        mask[int(b * k):int(d * k) + 1, int(a * k):int(c2 * k) + 1] = True
    outside = bright & ~mask
    outside[:int((area[1] - 4) * k), :] = False     # the heading is above the cards
    assert int(outside.sum()) == 0
    assert not bright[int((fr.content_bottom(True) + 6) * k):, :].any()    # nothing below the content box: the caption band is a separate layer


def test_steps_scene_still_sanitises_and_cues_are_unchanged():
    el = ELEMENTS["steps"]
    p = el.sanitize(el.samples[1])
    assert len(p["steps"]) == 6 and el.anchors(p) == [s["label"] for s in p["steps"]]
    assert len(el.cues(p, 8.0)) == 6


def test_planning_is_cached_so_a_frame_costs_drawing_only():
    fr, area = area_for("16:9")
    key = tuple((s["label"], s.get("detail", "")) for s in steps_for("es", 5, "short"))
    a = SC.plan_cached(key, area, True, 1.0)
    b = SC.plan_cached(key, area, True, 1.0)
    assert a is b


def test_save_review_images():
    out = os.environ.get("R407_OUT")
    if not out:
        pytest.skip("R407_OUT not set")
    os.makedirs(out, exist_ok=True)
    for lang in ("es", "en", "de"):
        for n in (3, 4, 5, 6):
            for aspect in ASPECTS:
                props = ELEMENTS["steps"].sanitize({"title": {"es": "El camino", "en": "The road", "de": "Der Weg"}[lang], "steps": steps_for(lang, n, "details")})
                render("steps", props, 7.9, 8.0, aspect=aspect, captions=True, draft=True).save(os.path.join(out, f"steps_{lang}_{n}_{aspect.replace(':', 'x')}.png"))
