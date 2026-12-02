"""R366 polish: (1) sub/superscripts and formulas on boards and cards, (2) the dark theme of a neon or night video's cards, (3) a model board is kept (and completed) instead of falling to bare keywords.
Deterministic, no model, no network. Needs numpy (hand.py): run with the numpy interpreter."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambdas"))
pytest.importorskip("numpy")
from engine import script_text as st  # noqa: E402
from engine import split_boards as sb  # noqa: E402
from engine import theme as theme_mod  # noqa: E402
from engine.whiteboard import hand, looks  # noqa: E402

# ----------------------------------------------------------------------------- (1) formulas
CASES = [  # (as the model or the person writes it, hand markup, card text)
    ("CO_{2}", "CO_{2}", "CO₂"), ("CO₂", "CO_{2}", "CO₂"), ("CO2 gas", "CO_{2} gas", "CO₂ gas"), ("H2O", "H_{2}O", "H₂O"), ("H₂O", "H_{2}O", "H₂O"), ("m2", "m^{2}", "m²"),
    ("m²", "m^{2}", "m²"), ("x³", "x^{3}", "x³"), ("E=mc2", "E=mc^{2}", "E=mc²"), ("E=mc²", "E=mc^{2}", "E=mc²"), ("CO$_2$", "CO_{2}", "CO₂"), ("10⁻³", "10^{-3}", "10⁻³"),
]


@pytest.mark.parametrize("raw,markup,plain", CASES)
def test_every_form_becomes_the_hands_markup_and_the_cards_unicode(raw, markup, plain):
    assert st.to_markup(raw) == markup
    assert st.to_plain(markup) == plain
    assert st.to_plain(raw) == plain


def test_markup_never_reaches_the_screen_and_ordinary_words_are_untouched():
    for raw, _m, _p in CASES:
        out = st.to_plain(raw)
        assert not any(c in out for c in "_^{}$\\")
    for w in ("B2B", "A4", "R2D2", "snake_case", "3D", "Plan B", "iPhone 15"):
        assert st.to_markup(w) == w and st.to_plain(w) == w
    assert st.to_plain("x^{a/b}") == "xa/b"      # no sub/superscript form: plain letters, never braces


@pytest.mark.parametrize("text", ["CO_{2}", "CO₂", "H₂O", "m²", "x³", "E=mc²", "CO2", "H2O", "m2", "E=mc2"])
def test_the_board_writes_the_digit_small_and_never_the_markup(text):
    blk = hand.layout(text, "neat", 130)
    glyphs = [g for w in blk["words"] for g in w["glyphs"]]
    chars = "".join(g["ch"] for g in glyphs)
    assert not any(c in chars for c in "_^{}₀₁₂₃₄₅₆₇₈₉⁰⁴⁵⁶⁷⁸⁹")      # the hand font has no Unicode subscripts: only plain digits are written
    digits = [g for g in glyphs if g["ch"].isdigit()]
    assert digits and all(g["r"] < 1.0 for g in digits if text.replace("E=mc", "").strip())    # the formula's digits are the small raised or lowered ones
    sub_or_sup_tops = {round(g["top"], 3) for g in digits}
    base_top = min(g["top"] for g in glyphs if g["r"] == 1.0)
    if "2" in text or "²" in text or "₂" in text or "³" in text:
        assert all(abs(t - base_top) > 1e-6 for t in sub_or_sup_tops)       # not on the line of the letters


def test_canvas_draws_unicode_for_markup():
    from engine.canvas import Canvas

    cv = Canvas(400, 100, ss=1)
    assert cv.measure("CO_{2}", "regular", 40) == cv.measure("CO₂", "regular", 40)
    assert cv.wrap("CO_{2} and H_{2}O", "regular", 40, 1000) == ["CO₂ and H₂O"]


# ----------------------------------------------------------------------------- (2) the dark theme of a neon or night video
def test_neon_and_night_themes_keep_the_boards_contrast_rules():
    neon, night = theme_mod.SKETCH_THEMES["neon"], theme_mod.SKETCH_THEMES["night"]
    assert neon.bg_top == neon.bg_bottom == looks.NEON_PAPER and night.bg_top == night.bg_bottom == looks.NIGHT_PAPER
    for col in (neon.text, neon.muted, neon.accent, neon.accent2):
        assert looks.contrast(col, neon.bg_bottom) >= looks.NEON_MIN_CONTRAST
    for col in (night.text, night.muted, night.accent, night.accent2):
        assert looks.contrast(col, night.bg_bottom) >= looks.NIGHT_MIN_CONTRAST
    assert neon.accent in looks.NEON_COLOURS.values() and neon.accent2 in looks.NEON_COLOURS.values()


def test_card_palettes_of_a_neon_video_are_neon_inks_at_7_to_1():
    from engine.scenes import style_kit as K

    th = theme_mod.theme_for("paper", "neon")
    for accent in ("auto",) + K.ACCENTS:
        pal = K.pal_for(th, accent)
        assert pal.dark and looks.contrast(pal.accent_text, th.bg_bottom) >= looks.NEON_MIN_CONTRAST
    night = K.pal_for(theme_mod.theme_for("paper", "night"), "auto")
    assert looks.contrast(night.accent_text, theme_mod.SKETCH_THEMES["night"].bg_bottom) >= looks.NIGHT_MIN_CONTRAST


def test_paper_is_unchanged_and_the_style_comes_from_the_plan_only():
    assert theme_mod.theme_for("paper", None) is theme_mod.get_theme("paper")
    assert theme_mod.theme_for("midnight", "paper") is theme_mod.get_theme("midnight")
    assert theme_mod.theme_for("paper", "neon").name == "neon" and theme_mod.theme_for("paper", " NIGHT ").name == "night"
    assert "neon" not in theme_mod.THEMES and "night" not in theme_mod.THEMES        # never a choice of the person
    assert theme_mod.sketch_style_of_plan({"look": {"sketch_style": "neon"}}) == "neon"
    assert theme_mod.sketch_style_of_plan({"look": {"sketch_style": "wild"}}) == theme_mod.sketch_style_of_plan({}) == "paper"


def test_timeline_carries_the_style_only_when_it_is_dark():
    import inspect

    from engine import timeline as tl

    src = inspect.getsource(tl)
    assert '"sketch_style": sk' in src and 'sketch_style_of_plan(plan)) != "paper"' in src


def test_a_neon_card_renders_dark_and_a_paper_card_as_before():
    from PIL import ImageStat

    from engine.renderer import Renderer

    sc = {"id": "d", "type": "definition", "start": 0.0, "duration": 6.0, "props": {"term": "Gelatinize", "definition": "The starch sets with heat."}, "words": [], "transition": "none"}
    base = {"fps": 30, "width": 1920, "height": 1080, "theme": "paper", "captions": False, "scenes": [sc], "duration": 6.0, "outro": False}
    lum = lambda tl: sum(ImageStat.Stat(Renderer(tl, draft=True)._draw_spec(sc, 3.0).convert("L").crop((0, 0, 200, 200))).mean)    # noqa: E731
    assert lum(base) > 200                                   # paper: pale
    assert lum({**base, "sketch_style": "neon"}) < 5          # neon: the board's black
    assert 15 < lum({**base, "sketch_style": "night"}) < 40   # night: the board's slate


# ----------------------------------------------------------------------------- (3) the model's board is kept
WORDS = "cuando mezclamos harina agua y azúcar la levadura se come el azúcar y produce dióxido de carbono ese gas infla la masa".split()
ROWS = [{"text": w, "t0": 12.0 + i * 0.5, "t1": 12.4 + i * 0.5} for i, w in enumerate(WORDS)]


def _ans(items, title="Harina", kind="list"):
    return {"n": 2, "title": title, "kind": kind, "items": [{"write": w, "draw": d, "say": s} for w, d, s in items]}


def _k(content, key):
    return [it for it in content["items"] if it["id"].startswith("k") and key in it]


def test_a_noun_that_ends_like_a_verb_is_not_thrown_out():
    # recorded shape of the v1 answer for "Harina": the title word repeated as the first item, azúcar (ends -ar), the model's "flour bag" (not a library name)
    ans = _ans([("Harina", "flour bag", "harina"), ("Azúcar", "sugar", "azúcar"), ("Gas", "", "gas"), ("Agua", "water", "agua")])
    notes = []
    got = sb.checked_board(ans, ROWS, 12.0, "es", notes=notes)
    assert got is not None and got["n_items"] == 3 and "repeat_of_title_or_item" in notes
    labels = {it.get("write") for it in got["items"]}
    assert {"Azúcar", "Gas"} <= labels
    assert not sb.meaningful("Azúcar", "es") and sb.meaningful("Azúcar", "es", trusted=True)      # the untrusted rule still stands for keywords
    assert sb.meaningful("Water", "en", trusted=True) and not sb.meaningful("Rápidamente", "es", trusted=True)
    assert not sb.meaningful("Mezclamos", "es", trusted=True)


def test_written_items_are_boxed_not_bare_words():
    ans = _ans([("Azúcar", "", "azúcar"), ("Gas", "", "gas"), ("Masa", "", "masa")])
    got = sb.checked_board(ans, ROWS, 12.0, "es")
    marks = [it for it in got["items"] if it.get("mark") in ("box", "circle") and it["on"].startswith("k")]
    assert len(marks) == 3 and {m["on"] for m in marks} == {"k1", "k2", "k3"} and {m["id"] for m in marks} == {"bx1", "bx2", "bx3"}
    assert sorted(it["id"] for it in got["items"] if "write" in it and it["id"].startswith("k")) == ["k1", "k2", "k3"]


def test_a_thin_model_board_is_completed_with_spoken_nouns_to_four_items():
    ans = _ans([("Azúcar", "sugar", "azúcar"), ("Gluten", "", "gluten")])          # one item survives; "gluten" was never said
    notes = []
    got = sb.checked_board(ans, ROWS, 12.0, "es", notes=notes)
    assert got is not None and got["n_items"] == 4 and got["salvaged"] == 3 and "say_not_spoken" in notes and "salvaged_3" in notes
    written = [it["write"] for it in got["items"] if "write" in it and it["id"].startswith("k")]
    assert "Azúcar" in written and "Gluten" not in written
    spoken = {sb.norm(w) for w in WORDS}
    assert all(sb.norm(w) in spoken for w in written)              # a word never spoken is never written
    props = sb.board_props(got, {"t0": 11.5}, ROWS)
    assert props is not None and len(props["cues"]) == sum(1 for it in props["items"] if it.get("say"))


def test_a_board_with_no_good_item_still_falls_back_and_says_why():
    notes = []
    assert sb.checked_board(_ans([("Trigo", "", "trigo"), ("Sal", "", "sal")]), ROWS, 12.0, "es", notes=notes) is None
    assert "no_item_survived" in notes
    assert sb.checked_board({"title": 5}, ROWS, 12.0, "es") is None


def test_say_falls_back_to_a_word_of_the_label_and_each_word_ties_one_item():
    ans = _ans([("Dióxido de carbono", "", "co2"), ("Levadura", "", "levadura"), ("Gas de carbono", "", "carbono"), ("Masa", "", "masa")])
    got = sb.checked_board(ans, ROWS, 12.0, "es")
    said = [it["say"] for it in got["items"] if it["id"].startswith("k") and "say" in it]
    assert got["n_items"] >= 3 and len(set(said)) == len(said)


def test_icons_use_the_library_by_the_names_own_words_never_by_a_container():
    assert sb._plain_name("loaf of bread") == "bread" or sb._plain_name("bread loaf") == "bread"
    assert sb._plain_name("flour bag") is None                       # no flour in the library, and "bag" alone is never looked up
    assert sb.icon_for("flour bag", "Harina") is None
    assert sb.icon_for("", "Barra de pan") == "bread"


def test_ask_boards_reports_the_gates_as_codes_only():
    ans = {"boards": [_ans([("Azúcar", "", "azúcar"), ("Gas", "", "gas"), ("Masa", "", "masa")])]}
    import json

    out, info = sb.ask_boards([{"n": 2, "t0": 12.0, "t1": 22.0, "text": " ".join(WORDS)}], [ROWS], "es", lambda s_, u_, m_: json.dumps(ans))
    assert 2 in out and info["gates"] == {2: []}
    assert all(isinstance(c, str) and " " not in c for codes in info["gates"].values() for c in codes)
