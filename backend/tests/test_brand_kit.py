"""The brand kit (docs/BRAND_KIT.md): the profile's rules, the contrast rule on nasty brand colours (numbers AND rendered pixels), the fonts (files, licences, glyph cover of
the nine narration languages, the fallback), the timeline and chunk hashes (a video without a brand is byte-identical), the closing card's layout in every shape (stills from
the real renderer, no cloud render), its place in the final stage (one card, the only added duration), the API with moto (every field validated, the logo checks, other
users, the rate limit, removal), the launcher's switch (default ON when a brand exists, per-video off, the corner mark only with the right and never beside the VideoMK
mark), the plan step's logo copy, capabilities, the data export and account deletion. Deterministic: no model, no render service, no paid call."""
import base64
import copy
import io
import json
import os

import boto3
import numpy as np
import pytest
from PIL import Image

import brand_api
import watermark_api
from common import brand_store, data_export, deletion, usage, wallet, watermark_store as wm_store
from engine import awsio, brand, brand_spec as bs, canvas as canvas_mod, final_stage, text_contrast as tc, timeline as timeline_mod
from engine.frame import ASPECTS, Frame
from engine.handlers import plan_handler
from engine.renderer import Renderer
from engine.theme import SKETCH_THEMES, THEMES
from engine.timeline import build_timeline, chunk_plan, chunk_timeline, end_card_timeline
from tests.test_create_options import _plan, sent
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)

USER = "11111111-aaaa-bbbb-cccc-222222222222"
OTHER = "99999999-aaaa-bbbb-cccc-222222222222"
BRAND = {"colour": "#1A73E8", "font": "playfair", "closing_card": True, "line": "Visit acme.example", "corner_logo": False}
# brand colours chosen to break things: pure and near-pure primaries, black, white, each theme's own background, mid grey, a pale pastel, a neon, a dark navy
NASTY = ["#000000", "#ffffff", "#ffdd00", "#ffff00", "#00ff00", "#00ffff", "#ff00ff", "#ff0000", "#0000ff", "#7f7f7f", "#0a0e20", "#1e1b4b", "#fbf8f3", "#eee6da", "#1c1042", "#7a1f5c",
         "#fde2e4", "#39ff14", "#001f3f", "#808000", "#c0c0c0", "#111111", "#fefefe", "#16181d"]
ALL_THEMES = {**THEMES, **SKETCH_THEMES}


@pytest.fixture(autouse=True)
def _inter_after_each_test():
    yield
    canvas_mod.set_bold_face(None)


# ======================================================================== the profile
def test_parse_fills_defaults_and_normalises_the_colour():
    assert bs.parse({"colour": "#1A73E8"}) == {"colour": "#1a73e8", "font": "inter", "closing_card": True, "corner_logo": False, "line": ""}
    assert bs.parse({"colour": "#abc"})["colour"] == "#aabbcc"
    assert bs.parse(BRAND) == {**BRAND, "colour": "#1a73e8"}


@pytest.mark.parametrize("raw,field", [
    ({}, "colour"), ({"colour": "blue"}, "colour"), ({"colour": "1A73E8"}, "colour"), ({"colour": "#1A73E"}, "colour"), ({"colour": "#GGGGGG"}, "colour"), ({"colour": 255}, "colour"),
    ({"colour": "rgb(1,2,3)"}, "colour"), ({"colour": "#fff; background:url(x)"}, "colour"), ({"colour": ["#fff"]}, "colour"),
    ({"colour": "#fff", "font": "comic"}, "font"), ({"colour": "#fff", "font": "../../etc/passwd"}, "font"), ({"colour": "#fff", "font": 3}, "font"), ({"colour": "#fff", "font": ["inter"]}, "font"),
    ({"colour": "#fff", "closing_card": "yes"}, "closing_card"), ({"colour": "#fff", "corner_logo": 1}, "corner_logo"),
    ({"colour": "#fff", "line": "x" * 61}, "line"), ({"colour": "#fff", "line": 5}, "line"),
    ({"colour": "#fff", "logo": "generation/v2/x/assets/watermark.png"}, "brand"), ({"colour": "#fff", "notes": []}, "brand"), ("#fff", "brand"), (None, "brand"), ([], "brand"),
])
def test_strict_parse_refuses_anything_invalid(raw, field):
    with pytest.raises(bs.BrandError) as e:
        bs.parse(raw)
    assert e.value.field == field


def test_lenient_parse_falls_back_and_needs_a_colour():
    assert bs.parse({"colour": "#ffffff", "font": "comic", "closing_card": "x", "line": "y" * 99, "corner_logo": 3, "extra": 1}, strict=False) == {"colour": "#ffffff", "font": "inter", "closing_card": True, "corner_logo": False, "line": ""}
    assert bs.parse({"font": "inter"}, strict=False) is None and bs.parse("x", strict=False) is None


def test_the_closing_line_is_plain_text_on_one_line():
    assert bs.clean_line("  Visit\n\tacme.example ‮ now​ ") == "Visit acme.example now"   # no line breaks, no bidi override, no zero-width characters
    assert bs.clean_line("a\x00b\x1bc") == "abc" and bs.clean_line(None) == ""
    assert bs.clean_line("é" * 60) == "é" * 60   # 60 characters, not bytes
    with pytest.raises(bs.BrandError):
        bs.clean_line("x" * 61)


# ======================================================================== the contrast rule
def test_the_numbers_are_the_text_contrast_guards_own():
    assert bs.TARGET_TEXT == tc.TARGET_SMALL and bs.TARGET_LARGE == tc.TARGET_LARGE
    for rgb in [(0, 0, 0), (255, 255, 255), (99, 102, 241), (251, 146, 60), (10, 14, 32), (128, 128, 128), (1, 2, 3), (250, 11, 200)]:
        assert bs.lum(rgb) == pytest.approx(tc.lum_rgb(rgb), abs=1e-6)
    assert bs.contrast((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0, abs=0.01) == pytest.approx(tc.ratio(tc.lum_rgb((0, 0, 0)), tc.lum_rgb((255, 255, 255))), abs=0.01)


def _grounds(th):
    return [th.bg_top, th.bg_bottom, bs.over(th.card, th.bg_top), bs.over(th.card, th.bg_bottom)]


@pytest.mark.parametrize("theme_name", list(ALL_THEMES))
@pytest.mark.parametrize("colour", NASTY)
def test_every_brand_colour_ends_up_readable_on_every_theme(theme_name, colour):
    th = ALL_THEMES[theme_name]
    out, notes = brand.themed(th, {"colour": colour})
    for g in _grounds(th):   # measured with the guard's own functions
        assert tc.ratio(tc.lum_rgb(out.accent), tc.lum_rgb(g)) >= tc.TARGET_LARGE - 0.01, ("accent", colour, theme_name, g)
        assert tc.ratio(tc.lum_rgb(out.title), tc.lum_rgb(g)) >= tc.TARGET_SMALL - 0.01, ("title", colour, theme_name, g)
        assert tc.ratio(tc.lum_rgb(out.accent2), tc.lum_rgb(g)) >= min(tc.TARGET_LARGE, tc.ratio(tc.lum_rgb(th.accent2), tc.lum_rgb(g))) - 0.01   # never worse than the theme's own second accent
    assert tc.ratio(tc.lum_rgb(out.on_accent), tc.lum_rgb(out.accent)) >= tc.TARGET_LARGE - 0.01   # the numeral on an accent disc
    assert (out.bg_top, out.bg_bottom, out.text, out.muted, out.caption_bg, out.caption_text, out.name) == (th.bg_top, th.bg_bottom, th.text, th.muted, th.caption_bg, th.caption_text, th.name)   # the grounds, body text and captions are the theme's own
    wanted = bs.parse_colour(colour)
    changed = {n["what"] for n in notes}
    assert ("accent" in changed) == (tuple(out.accent) != wanted) and ("title" in changed) == (tuple(out.title) != wanted)   # every adjustment is noted, and only adjustments


def test_a_colour_that_already_reads_is_used_exactly_and_only_the_lightness_ever_moves():
    import colorsys
    out, notes = brand.themed(THEMES["midnight"], {"colour": "#ffdd00"})
    assert out.accent == (255, 221, 0) and out.title == (255, 221, 0) and not notes and out.on_accent == bs.INK   # yellow on a dark theme: as given, with a dark numeral on it
    out, notes = brand.themed(THEMES["paper"], {"colour": "#ffdd00"})   # yellow on paper cannot be read: darker, same hue
    assert out.accent != (255, 221, 0) and {n["what"] for n in notes} >= {"accent", "title"} and all(n["reason"] == "contrast" for n in notes if n["what"] in ("accent", "title"))
    h0 = colorsys.rgb_to_hls(1.0, 221 / 255, 0.0)[0]
    for c in (out.accent, out.title):
        assert abs(colorsys.rgb_to_hls(*(v / 255 for v in c))[0] - h0) < 0.02
    assert brand.themed(THEMES["paper"], None) == (THEMES["paper"], []) and brand.themed(THEMES["paper"], {"colour": "nope"}) == (THEMES["paper"], [])


def test_fit_takes_the_nearest_lightness_and_says_when_none_exists():
    got, changed = bs.fit((99, 102, 241), [((10, 14, 32), 3.0)])
    assert got == (99, 102, 241) and changed is False
    got, changed = bs.fit((10, 14, 32), [((10, 14, 32), 4.5)])
    assert changed and bs.contrast(got, (10, 14, 32)) >= 4.5 and bs.contrast(got, (10, 14, 32)) < 5.2   # just enough, not white
    assert bs.fit((120, 120, 120), [((0, 0, 0), 12.0), ((255, 255, 255), 12.0)]) == (None, True)   # nothing reads at 12:1 on black AND on white


def _titled(theme="midnight", **extra):
    return {"fps": 30, "width": 1920, "height": 1080, "theme": theme, "captions": False, "language": "en", "lead": None, "outro": False, "duration": 3.0,
            "scenes": [{"id": "s1", "type": "title", "start": 0.0, "duration": 3.0, "props": {"title": "HELLO WORLD", "subtitle": "a subtitle"}, "words": [], "transition": "none"}], **extra}


def _colours(img):
    return {tuple(int(v) for v in c) for c in np.asarray(img.convert("RGB")).reshape(-1, 3)[::7]}


@pytest.mark.parametrize("theme_name", list(THEMES))
@pytest.mark.parametrize("colour", ["#ffdd00", "#000000", "#ffffff", "#ff0000", "#0a0e20"])
def test_rendered_pixels_carry_the_readable_title_colour_and_the_accent(theme_name, colour):
    th, _ = brand.themed(THEMES[theme_name], {"colour": colour})
    img = Renderer(_titled(theme_name, brand={"colour": colour, "font": "inter"}), draft=True).frame_at(2.5)
    px = np.asarray(img.convert("RGB")).astype(int)
    for want in (th.title, th.accent):   # the exact colour is on the frame (the title's glyph cores, the accent rule under it)
        assert (np.abs(px - np.array(want)).sum(axis=2) <= 6).sum() >= 40, (theme_name, colour, want)
    plain = np.asarray(Renderer(_titled(theme_name), draft=True).frame_at(2.5).convert("RGB")).astype(int)
    assert (np.abs(plain - np.array(THEMES[theme_name].text)).sum(axis=2) <= 6).sum() >= 40   # and without a brand the title is the theme's text colour, as always


def test_a_render_without_a_brand_is_byte_identical_before_and_after_a_branded_one():
    before = Renderer(_titled(), draft=True).frame_at(2.0).tobytes()
    branded = Renderer(_titled(brand={"colour": "#00ff00", "font": "playfair"}), draft=True).frame_at(2.0).tobytes()
    assert canvas_mod._BOLD_FACE and canvas_mod._BOLD_FACE.endswith("PlayfairDisplay_700Bold.ttf")
    after = Renderer(_titled(), draft=True).frame_at(2.0).tobytes()
    assert canvas_mod._BOLD_FACE is None and before == after and branded != before   # a warm function never keeps the last video's face or colours


def test_the_numeral_on_an_accent_disc_is_dark_on_a_light_brand_colour():
    tl = {**_titled(brand={"colour": "#ffdd00"}), "scenes": [{"id": "s1", "type": "ranking", "start": 0.0, "duration": 4.0, "words": [], "transition": "none",
                                                              "props": {"title": "Top", "items": [{"label": "One", "value": "10"}, {"label": "Two", "value": "8"}]}}], "duration": 4.0}
    Renderer(tl, draft=True).frame_at(3.5)   # draws without error with the brand's on-accent ink
    assert brand.themed(THEMES["midnight"], {"colour": "#ffdd00"})[0].on_accent == bs.INK and brand.themed(THEMES["midnight"], {"colour": "#1a73e8"})[0].on_accent == bs.WHITE
    assert THEMES["midnight"].on_accent == (255, 255, 255) and THEMES["midnight"].title is None   # the defaults: every unbranded frame as before


# ======================================================================== fonts
LETTERS = {   # every letter a language adds to a-z (upper and lower), plus the punctuation its text uses
    "en": "", "es": "áéíóúüñ¿¡", "fr": "àâæçéèêëîïôœùûüÿ«»", "de": "äöüß„“", "it": "àèéìíîòóùú", "pt": "áâãàçéêíóôõú", "nl": "áéëïóöüĳ", "pl": "ąćęłńóśźż„”", "fi": "äöå",
}
COMMON = "abcdefghijklmnopqrstuvwxyz0123456789 .,;:!?'\"()-–—…%&/+=#@€$£"


def test_every_font_ships_with_the_renderer_under_a_recorded_licence():
    assert 4 <= len(bs.FONTS) <= 6 and bs.DEFAULT_FONT == "inter" and bs.FONTS["inter"]["bold"] is None
    fonts_dir = os.path.join(os.path.dirname(brand.__file__), "assets", "fonts")
    wb_dir = os.path.join(os.path.dirname(brand.__file__), "assets", "whiteboard")
    licence = {"inter": os.path.join(fonts_dir, "Inter-OFL-LICENSE.txt"), "playfair": os.path.join(fonts_dir, "PlayfairDisplay-OFL-LICENSE.txt"), "stix": os.path.join(fonts_dir, "STIX-LICENSE.txt"),
               "mono": os.path.join(fonts_dir, "DejaVu-LICENSE.txt"), "hand": os.path.join(wb_dir, "OFL-PatrickHand.txt")}
    for fid, spec in bs.FONTS.items():
        assert spec["licence"] and os.path.isfile(licence[fid]), fid
        if fid != "inter":
            assert brand.font_path(fid) and os.path.isfile(brand.font_path(fid)), fid


@pytest.mark.parametrize("font_id", [f for f in bs.FONT_IDS if f != "inter"])
@pytest.mark.parametrize("lang", list(LETTERS))
def test_every_font_has_the_letters_of_the_nine_narration_languages(font_id, lang):
    from engine import narration_language
    assert set(LETTERS) == set(narration_language.CODES)
    text = COMMON + COMMON.upper() + LETTERS[lang] + LETTERS[lang].upper()
    missing = [ch for ch in set(text) if not brand._has(brand.font_path(font_id), ch)]
    if lang == "de":
        missing = [ch for ch in missing if ch != "ẞ"]   # the capital sharp s is written SS
    assert not missing, (font_id, lang, missing)


def test_a_video_whose_words_need_a_missing_glyph_stays_in_inter_and_says_so():
    assert brand.settle_font("playfair", ["Hello", "Zażółć gęślą jaźń"]) == ("playfair", None)
    font, note = brand.settle_font("playfair", ["Emissions of CO_{2}", "ok"])   # the canvas writes CO₂: Playfair has no subscript two
    assert font == "inter" and note["reason"] == "glyphs_missing" and "₂" in note["missing"] and note["from"] == "playfair"
    assert brand.settle_font("hand", ["日本語"])[0] == "inter" and brand.settle_font("inter", ["日本語"]) == ("inter", None) and brand.settle_font("nope", ["x"]) == ("inter", None)
    assert brand.covers("mono", "Zażółć") and not brand.covers("hand", "→")


def test_only_the_bold_weight_changes_face_so_captions_and_body_text_stay_inter():
    canvas_mod.set_bold_face(brand.font_path("playfair"))
    assert canvas_mod.load_font("bold", 40).path.endswith("PlayfairDisplay_700Bold.ttf")
    assert canvas_mod.load_font("semibold", 40).path.endswith("Inter-SemiBold.ttf") and canvas_mod.load_font("regular", 40).path.endswith("Inter-Regular.ttf")   # (captions are drawn semibold and regular)
    canvas_mod.set_bold_face(None)
    assert canvas_mod.load_font("bold", 40).path.endswith("Inter-Bold.ttf")


# ======================================================================== timeline and chunks
def _infos(plan):
    return [{"duration": 3.0}] * len(plan["beats"])


def test_a_video_without_a_brand_has_no_trace_of_it_and_a_branded_one_carries_it():
    plan = _plan()
    plain = build_timeline(plan, _infos(plan), video_id="v")
    assert "brand" not in plain and "brand" not in chunk_timeline(plain, 0, 1) and "brand" not in json.dumps(plain)
    p = _plan()
    p["brand"] = {**BRAND, "logo": {"asset": "generation/v2/v/assets/watermark.png", "hash": "ab" * 8}}
    tl = build_timeline(p, _infos(p), video_id="v")
    assert tl["brand"]["colour"] == "#1a73e8" and tl["brand"]["font"] in ("playfair", "inter") and tl["brand"]["closing_card"] is True and tl["brand"]["line"] == "Visit acme.example" and tl["brand"]["logo"]["asset"].endswith("watermark.png")
    assert [s["id"] for s in tl["scenes"]] == [s["id"] for s in plain["scenes"]] and tl["duration"] == plain["duration"]   # no scene added, no second added: the card is appended by the final stage
    h0, h1 = [c["hash"] for c in chunk_plan(plain, 10)], [c["hash"] for c in chunk_plan(tl, 10)]
    assert h0 != h1   # a branded scene is another picture: it never reuses the unbranded cached segment
    p2 = copy.deepcopy(p)
    p2["brand"].update({"line": "Another line", "closing_card": False})
    p2["brand"].pop("logo")
    tl2 = build_timeline(p2, _infos(p2), video_id="v")
    assert [c["hash"] for c in chunk_plan(tl2, 10)] == h1   # the card, its line and the logo are not in any scene: changing them re-renders nothing
    assert set(chunk_timeline(tl, 0, 1)["brand"]) == {"colour", "font"}
    p3 = _plan()
    p3["brand"] = {"colour": "not a colour"}
    assert "brand" not in build_timeline(p3, _infos(p3), video_id="v")


def test_the_timeline_notes_what_was_adjusted_for_the_delivery_record():
    p = _plan()
    p["theme"] = "paper"
    p["brand"] = {"colour": "#ffdd00", "font": "inter"}
    notes = build_timeline(p, _infos(p), video_id="v")["brand"]["notes"]
    assert {n["what"] for n in notes} >= {"accent", "title"} and all(set(n) >= {"what", "from", "to", "reason"} for n in notes)
    p["theme"], p["brand"] = "midnight", {"colour": "#ffdd00", "font": "inter"}
    assert "notes" not in build_timeline(p, _infos(p), video_id="v")["brand"]   # nothing adjusted: nothing noted


# ======================================================================== the closing card
def _logo(w=600, h=200, color=(220, 30, 40, 255)):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (w - 20, h - 20), color), (10, 10))
    return im


def _card_tl(aspect="16:9", resolution="1080p", theme="midnight", **brand_extra):
    fr = Frame.parse(aspect, resolution)
    return {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": resolution}, "theme": theme, "captions": True, "language": "en", "duration": 6.0,
            "scenes": [{"id": "s1", "type": "title", "start": 0.0, "duration": 6.0, "props": {"title": "x"}, "words": []}],
            "brand": {"colour": "#1a73e8", "font": "inter", "closing_card": True, "line": "Visit acme.example", "logo": {"asset": "generation/v2/v/assets/watermark.png"}, **brand_extra}}


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("logo_size", [(600, 200), (200, 600), (1024, 96), (64, 64), None])
@pytest.mark.parametrize("line", ["Visit acme.example", "W" * 60, ""])
def test_the_closing_card_stays_inside_the_safe_box_of_every_shape(aspect, logo_size, line):
    if logo_size is None and not line:
        pytest.skip("a card needs a logo or a line")
    fr = Frame.parse(aspect, "1080p")
    from engine.canvas import Canvas
    cv = Canvas(fr.W, fr.H, ss=1)
    th, _ = brand.themed(THEMES["midnight"], {"colour": "#1a73e8"})
    cv.background(th, 0.0)
    logo = _logo(*logo_size) if logo_size else None
    lay = brand.draw_card(cv, fr, th, {"line": line}, logo, 2.0, footer="Made with VideoMK")
    x0, y0, x1, y1 = fr.box(False)   # the content box without captions: inside every platform's safe zone (frame.py)
    assert y0 - 1 <= (lay["logo"][1] if logo else lay["line_y"]) and lay["bottom"] <= y1 + 1
    if logo:
        lx, ly, lw, lh = lay["logo"]
        assert x0 - 1 <= lx and lx + lw <= x1 + 1 and lw <= (x1 - x0) * brand.LOGO_MAX_W + 1 and lh <= (y1 - y0) * brand.LOGO_MAX_H + 1
        assert lw / lh == pytest.approx(logo_size[0] / logo_size[1], rel=0.02)   # never stretched, never cropped
        assert abs((lx + lw / 2) - (x0 + x1) / 2) < 1
        if line:
            assert lay["line_y"] >= ly + lh + 20   # the line is under the logo, never on it
    for ln in lay["lines"]:
        assert cv.measure(ln, "bold", lay["line_size"]) <= (x1 - x0) + 1   # no line runs past the box
    if line:
        assert lay["footer_y"] >= lay["line_y"] + len(lay["lines"]) * lay["line_size"] * 1.2
        assert lay["line_size"] >= 16


@pytest.mark.parametrize("aspect", ASPECTS)
def test_a_still_of_the_card_shows_the_logo_in_its_own_colours_and_the_line(aspect, tmp_path):
    tl = _card_tl(aspect)
    r = Renderer(end_card_timeline(tl), draft=True)
    card = brand.card_of(tl)
    img = brand.card_frame(r, card, _logo(), 2.0, "Made with VideoMK")
    assert img.size == (r.out_w, r.out_h)
    px = np.asarray(img.convert("RGB")).astype(int)
    assert (np.abs(px - np.array((220, 30, 40))).sum(axis=2) <= 12).sum() > 200   # the logo's own red is on the frame (never tinted)
    assert (np.abs(px - np.array(r.theme.title)).sum(axis=2) <= 6).sum() >= 30     # the line, in the brand's readable title colour
    out = os.environ.get("BRAND_STILLS_DIR")   # optional: keep the stills for a person to look at
    if out:
        img.save(os.path.join(out, f"card_{aspect.replace(':', 'x')}.png"))
    early = brand.card_frame(r, card, _logo(), 0.0, "Made with VideoMK")
    assert (np.abs(np.asarray(early.convert("RGB")).astype(int) - np.array((220, 30, 40))).sum(axis=2) <= 12).sum() == 0   # it eases in: nothing pops on the first frame


def test_a_logo_that_would_vanish_on_the_background_gets_a_plate_and_keeps_its_colours():
    fr = Frame.parse("16:9", "1080p")
    from engine.canvas import Canvas
    for theme, color, plate in (("midnight", (12, 14, 30, 255), True), ("midnight", (240, 240, 240, 255), False), ("paper", (250, 248, 240, 255), True), ("paper", (20, 20, 20, 255), False)):
        cv = Canvas(fr.W, fr.H, ss=1)
        cv.background(THEMES[theme], 0.0)
        lay = brand.draw_card(cv, fr, THEMES[theme], {"line": ""}, _logo(color=color), 2.0)
        assert ("plate" in lay) is plate, (theme, color)


def test_card_of_needs_the_switch_and_something_to_show():
    assert brand.card_of(_card_tl())["line"] == "Visit acme.example"
    assert brand.card_of(_card_tl(closing_card=False)) is None
    tl = _card_tl(line="")
    tl["brand"].pop("logo")
    assert brand.card_of(tl) is None and brand.card_of({"scenes": []}) is None
    assert brand.load_logo({"logo": {"asset": "k"}}, lambda k: (_ for _ in ()).throw(RuntimeError("gone"))) is None   # an unreadable logo: the line alone, never a failed render


def test_one_card_whoever_asked_for_it_and_it_is_the_only_added_duration():
    plain = {**_card_tl()}
    plain.pop("brand")
    free = {"mode": "videomk", "style": "lockup", "end_card": True}
    assert final_stage.card_wanted(plain, None) is False and final_stage.card_wanted(plain, free) is True
    assert final_stage.card_wanted(_card_tl(), None) is True and final_stage.card_wanted(_card_tl(), free) is True and final_stage.card_wanted(_card_tl(closing_card=False), None) is False
    assert final_stage.brand_card(plain) is None
    assert end_card_timeline(_card_tl())["duration"] == 2.4 == brand.CARD_S   # the branded card and the 'Made with VideoMK' card are the same 2.4 s card
    assert "brand" in end_card_timeline(_card_tl()) and "brand" not in end_card_timeline(plain)
    from engine import segment_mark
    assert segment_mark.CARD_S == brand.CARD_S


def test_the_final_stage_appends_the_card_after_untouched_content(tmp_path):
    from engine import media
    try:
        media.ffmpeg_bin()
    except Exception:   # noqa: BLE001
        pytest.skip("no ffmpeg here")
    tl = _card_tl("16:9", "720p")
    tl["duration"] = 2.0
    r = Renderer({**tl, "scenes": [{**tl["scenes"][0], "duration": 2.0}], "outro": False, "lead": None}, draft=True)
    seg = str(tmp_path / "seg.ts")
    enc = media.encode_settings(r.out_w, r.out_h, True)
    media.encode_segment((r.frame_at(f / 30).tobytes() for f in range(60)), seg, width=r.out_w, height=r.out_h, fps=30, start_time=0.0, gop=60, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"])
    out = str(tmp_path / "out.mp4")
    info = final_stage.add_card(tl, [seg], None, out, draft=True, image_loader=lambda k: _logo(), tmp=str(tmp_path))
    assert info["end_card"] is True and info["brand_card"] is True and info["duration"] == 2.0   # the content's own length is reported unchanged
    assert media.ffprobe_duration(out) == pytest.approx(2.0 + 2.4, abs=0.15)
    assert canvas_mod._BOLD_FACE is None   # the brand's face never outlives its card (the same function draws the poster next, and serves other accounts)


def test_the_branded_card_says_made_with_videomk_only_when_the_mark_has_that_card(monkeypatch):
    seen = []
    monkeypatch.setattr(brand, "card_frame", lambda r, card, logo, t, footer="": seen.append(footer) or Image.new("RGB", (r.out_w, r.out_h)))
    from engine import media
    monkeypatch.setattr(media, "encode_segment", lambda frames, *a, **k: sum(1 for _ in frames))
    free = {"mode": "videomk", "style": "lockup", "end_card": True, "position": "auto", "size": "small", "opacity": 0.9, "presence": "always"}
    n = final_stage.render_end_card({**_card_tl("16:9", "720p"), "watermark": free}, "x.ts", True)
    assert n == 72 and set(seen) == {"Made with VideoMK"}   # 2.4 s at 30 fps; a Free video: the creator's card carries the line
    seen.clear()
    final_stage.render_end_card(_card_tl("16:9", "720p"), "x.ts", True)
    assert set(seen) == {""}   # no mark: no line
    seen.clear()
    final_stage.render_end_card({**_card_tl("16:9", "720p"), "watermark": free, "language": "es"}, "x.ts", True, spec=None)
    assert set(seen) == {""}   # the same video exported without the mark (a later upgrade): the line goes with it


# ======================================================================== the store and the API (moto)
@pytest.fixture
def bk(monkeypatch, aws):
    monkeypatch.setenv("WATERMARK_ENABLED", "1")
    monkeypatch.setenv("BRAND_KIT_ENABLED", "1")
    monkeypatch.setenv("ASSETS_BUCKET", "assets-bk")
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket="assets-bk", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    wm_store.set_clients(s3, aws)
    monkeypatch.setenv("DAILY_VIDEO_LIMIT", "100")
    for u in (USER, OTHER):
        wallet.give_credits(u, 200)
    yield type("W", (), {"s3": s3, "ddb": aws})()
    wm_store.set_clients(None, None)


def call(method, resource="", body=None, user=USER, path_user=None, raw=None, locale=None, via=watermark_api):   # the brand kit is served on the watermark's routes with ?kit=brand
    ev = {"httpMethod": method, "resource": "/users/{user_id}/watermark" + resource, "queryStringParameters": {"kit": "brand"}, "pathParameters": {"user_id": path_user or user}, "headers": {"X-Locale": locale} if locale else {},
          "body": raw if raw is not None else (json.dumps(body) if body is not None else None), "requestContext": {"authorizer": {"claims": {"sub": user}}}}
    r = via.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def png_bytes(w=400, h=160, color=(10, 120, 240, 255), pad=30):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (w - 2 * pad, h - 2 * pad), color), (pad, pad))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def logo_body(data):
    return {"data": base64.b64encode(data).decode()}


def _keys(w):
    return sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket="assets-bk").get("Contents", []))


def test_get_before_anything_is_saved(bk):
    st, b = call("GET")
    assert st == 200 and b["brand"] == {"exists": False, "has_logo": False}
    caps = b["capabilities"]
    assert [f["id"] for f in caps["fonts"]] == list(bs.FONT_IDS) and caps["line_max"] == 60 and caps["credits"] == 0 and caps["closing_card_seconds"] == 2.4
    assert caps["logo"] == {"max_bytes": 2 * 1024 * 1024, "max_px": 2000, "types": ["image/png", "image/jpeg", "image/svg+xml"]} and caps["corner_logo"]["available"] is False


def test_save_read_and_remove(bk):
    st, b = call("PUT", body=BRAND)
    assert st == 200 and b["brand"]["exists"] is True and b["brand"]["colour"] == "#1a73e8" and b["brand"]["font"] == "playfair" and b["brand"]["line"] == "Visit acme.example"
    assert set(b["brand"]["preview"]) == set(THEMES) and all(set(v) == {"background", "accent", "title", "adjusted"} for v in b["brand"]["preview"].values())
    assert _keys(bk) == [f"watermark/{USER}/brand.json"]
    assert json.loads(bk.s3.get_object(Bucket="assets-bk", Key=f"watermark/{USER}/brand.json")["Body"].read()) == {**BRAND, "colour": "#1a73e8"}   # exactly the validated fields, nothing else is stored
    assert call("GET")[1]["brand"]["exists"] is True and call("GET", user=OTHER)[1]["brand"]["exists"] is False
    st, b = call("DELETE")
    assert st == 200 and b["brand"] == {"exists": False, "has_logo": False} and _keys(bk) == []


@pytest.mark.parametrize("body,code", [
    ({}, "brand_colour"), ({"colour": "red"}, "brand_colour"), ({"colour": "#12345"}, "brand_colour"), ({"colour": None}, "brand_colour"),
    ({"colour": "#fff", "font": "comic-sans"}, "brand_font"), ({"colour": "#fff", "font": {"id": "inter"}}, "brand_font"),
    ({"colour": "#fff", "line": "x" * 61}, "brand_line"), ({"colour": "#fff", "line": ["x"]}, "brand_line"),
    ({"colour": "#fff", "closing_card": "true"}, "invalid"), ({"colour": "#fff", "corner_logo": "yes"}, "invalid"),
    ({"colour": "#fff", "logo_url": "https://evil.example/x.png"}, "invalid"), ({"colour": "#fff", "user_id": OTHER}, "invalid"), ({"colour": "#fff", "__proto__": {}}, "invalid"),
])
def test_the_server_validates_every_field(bk, body, code):
    st, b = call("PUT", body=body)
    assert st == 400 and b["code"] == code and b["message"] and _keys(bk) == []


def test_junk_bodies_and_oversized_settings_are_refused(bk):
    assert call("PUT", raw="not json")[0] == 400 and call("PUT", raw="[1,2]")[0] == 400 and call("PUT", raw='"#fff"')[0] == 400
    assert call("PUT", raw=json.dumps({"colour": "#fff", "line": "x" * 5000}))[0] == 400
    assert call("PATCH")[0] == 404 and call("GET", "/logo")[0] == 404 and _keys(bk) == []


def test_the_api_needs_the_signed_in_user_and_the_feature(bk, monkeypatch):
    ev = {"httpMethod": "GET", "resource": "/users/{user_id}/watermark", "queryStringParameters": {"kit": "brand"}, "pathParameters": {"user_id": USER}, "headers": {}, "requestContext": {}}
    assert watermark_api.handler(ev, None)["statusCode"] == 401 and brand_api.handler(ev, None)["statusCode"] == 401
    assert call("GET", path_user=OTHER)[0] == 403 and call("PUT", body=BRAND, path_user=OTHER)[0] == 403 and call("DELETE", path_user=OTHER)[0] == 403
    assert call("PUT", "/logo", logo_body(png_bytes()), path_user=OTHER)[0] == 403 and _keys(bk) == []
    assert call("GET", user="../../etc", path_user="../../etc")[0] == 403   # an id that is not a plain id never becomes a path
    monkeypatch.setenv("BRAND_KIT_ENABLED", "0")
    assert call("GET")[0] == 404 and call("PUT", body=BRAND)[0] == 404


def test_the_brand_shares_the_watermarks_routes_without_touching_the_watermark(bk):
    st, b = call("PUT", body=BRAND)   # ?kit=brand: the brand
    assert st == 200 and b["brand"]["exists"] is True and "watermark" not in b
    ev = {"httpMethod": "GET", "resource": "/users/{user_id}/watermark", "pathParameters": {"user_id": USER}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    plain = json.loads(watermark_api.handler(ev, None)["body"])   # no query: the watermark settings, exactly as before
    assert "watermark" in plain and "brand" not in plain
    assert json.loads(watermark_api.handler({**ev, "queryStringParameters": {"kit": "other"}}, None)["body"]).keys() == plain.keys()
    wm_store.put_profile(USER, {"mode": "videomk", "position": "tl"})
    call("DELETE")   # removing the brand never removes the watermark settings
    assert wm_store.get_profile(USER)["position"] == "tl"


def test_one_person_cannot_read_or_change_anothers_brand(bk):
    call("PUT", body=BRAND)
    call("PUT", "/logo", logo_body(png_bytes()))
    assert call("GET", user=OTHER)[1]["brand"] == {"exists": False, "has_logo": False}
    call("DELETE", user=OTHER)
    call("DELETE", "/logo", user=OTHER)
    assert _keys(bk) == [f"watermark/{USER}/brand.json", f"watermark/{USER}/logo.png"]


def test_the_logo_is_for_every_plan_and_is_re_encoded_trimmed_and_stored_once(bk):
    st, b = call("PUT", "/logo", logo_body(png_bytes(2000, 800)))   # a free account: no plan check for the brand's logo
    assert st == 200 and b["brand"]["has_logo"] is True and "logo_url" in b["brand"] and "Expires=" in b["brand"]["logo_url"] and wm_store.LOGO_LINK_SECONDS == 300   # a short-lived link to the person's own logo, never a public address
    assert _keys(bk) == [f"watermark/{USER}/logo.png"]   # the ONE logo file of the account (the same key the custom watermark reads): never a second copy
    stored = Image.open(io.BytesIO(bk.s3.get_object(Bucket="assets-bk", Key=f"watermark/{USER}/logo.png")["Body"].read()))
    assert stored.format == "PNG" and max(stored.size) <= 1024 and stored.size[0] / stored.size[1] == pytest.approx(1940 / 740, rel=0.02)   # scaled down, empty margins trimmed
    call("PUT", "/logo", logo_body(png_bytes(300, 300, (1, 2, 3, 255))))
    assert _keys(bk) == [f"watermark/{USER}/logo.png"]   # a new logo replaces the old one
    assert wm_store.rights(USER)["premium"] is False   # and the upload gave no watermark right


GOOD_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40" width="100" height="40"><rect x="5" y="5" width="90" height="30" rx="6" fill="#e11"/></svg>'


def _jpeg(w=300, h=120):
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 40, 40)).save(out, "JPEG")
    return out.getvalue()


def test_png_jpeg_and_a_plain_svg_are_accepted_and_only_a_png_is_kept(bk):
    for data in (png_bytes(), _jpeg(), GOOD_SVG):
        assert call("PUT", "/logo", logo_body(data))[0] == 200
        head = bk.s3.get_object(Bucket="assets-bk", Key=f"watermark/{USER}/logo.png")["Body"].read()[:8]
        assert head == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("name,data,code", [
    ("not an image", b"hello this is just text", "logo_type"),
    ("an executable called png", b"MZ\x90\x00" + b"\x00" * 600, "logo_type"),
    ("a gif", b"GIF89a" + b"\x00" * 200, "logo_type"),
    ("a pdf", b"%PDF-1.7\n" + b"\x00" * 200, "logo_type"),
    ("html", b"<html><body><img src=x onerror=alert(1)></body></html>", "logo_type"),
    ("empty", b"", "logo_too_big"),
    ("truncated png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20, "logo_type"),
    ("svg with a script", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><rect width="9" height="9"/></svg>', "logo_svg"),
    ("svg with an external image", b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image xlink:href="http://169.254.169.254/latest/meta-data/" width="9" height="9"/></svg>', "logo_svg"),
    ("svg with a file reference", b'<svg xmlns="http://www.w3.org/2000/svg"><image href="file:///etc/passwd" width="9" height="9"/></svg>', "logo_svg"),
    ("svg with an entity", b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg"><text>&x;</text></svg>', "logo_svg"),
    ("svg with an import", b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(http://evil/x.css);</style><rect width="9" height="9"/></svg>', "logo_svg"),
    ("svg with a foreign object", b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><iframe src="http://evil"/></foreignObject></svg>', "logo_svg"),
    ("svg with a javascript link", b'<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"><rect width="9" height="9"/></a></svg>', "logo_svg"),
    ("fully transparent png", png_bytes(color=(0, 0, 0, 0)), "logo_empty"),
    ("too many pixels", png_bytes(2400, 300), "logo_px"),
    ("a one pixel dot", png_bytes(3, 3, pad=1), "logo_empty"),
])
def test_unsafe_or_unusable_logos_are_refused_and_nothing_is_stored(bk, name, data, code):
    st, b = call("PUT", "/logo", logo_body(data))
    assert st == 400 and b["code"] == code, name
    assert _keys(bk) == []


def test_logo_size_limits_and_bad_encodings(bk):
    big = b"\x89PNG\r\n\x1a\n" + os.urandom(2 * 1024 * 1024 + 10)
    st, b = call("PUT", "/logo", logo_body(big))
    assert st == 400 and b["code"] == "logo_too_big"
    assert call("PUT", "/logo", raw=json.dumps({"data": "A" * (3 * 1024 * 1024 + 10)}))[1]["code"] == "logo_too_big"   # the request body cap, before anything is decoded
    assert call("PUT", "/logo", {"data": "not base64 !!"})[1]["code"] == "logo_type" and call("PUT", "/logo", {"data": 5})[0] == 400 and call("PUT", "/logo", {})[0] == 400
    assert _keys(bk) == []


def test_logo_uploads_are_rate_limited_per_day_on_the_shared_counter(bk, monkeypatch):
    monkeypatch.setattr(brand_store, "LOGO_UPLOADS_PER_DAY", 2)
    assert call("PUT", "/logo", logo_body(png_bytes()))[0] == 200 and call("PUT", "/logo", logo_body(png_bytes()))[0] == 200
    st, b = call("PUT", "/logo", logo_body(png_bytes()))
    assert st == 429 and b["code"] == "rate_limited"
    assert "wmlogo:" in deletion.USAGE_PREFIXES   # the counter is deleted with the account


def test_removing_the_brand_removes_the_logo_unless_the_watermark_still_uses_it(bk):
    call("PUT", body=BRAND)
    call("PUT", "/logo", logo_body(png_bytes()))
    call("DELETE")
    assert _keys(bk) == []   # brand and logo gone: nothing of the person's brand is kept
    call("PUT", body=BRAND)
    call("PUT", "/logo", logo_body(png_bytes()))
    wm_store.put_profile(USER, {"mode": "custom", "position": "auto"})   # the saved watermark is the person's own logo: the same file
    call("DELETE")
    assert _keys(bk) == [f"watermark/{USER}/logo.png", f"watermark/{USER}/profile.json"]
    st, b = call("DELETE", "/logo")   # removing the logo itself: the watermark falls back, as DELETE /watermark/logo does
    assert st == 200 and b["brand"]["has_logo"] is False and wm_store.get_profile(USER)["mode"] == "videomk"


def test_the_corner_logo_is_the_custom_watermark_right_and_nothing_else(bk):
    st, b = call("PUT", body={**BRAND, "corner_logo": True})
    assert st == 403 and b["code"] == "brand_corner_plan"
    bk.ddb.Table("Flags").put_item(Item={"user_id": USER, "watermark_custom": True})
    st, b = call("PUT", body={**BRAND, "corner_logo": True})
    assert st == 200 and b["brand"]["corner_logo"] is True and b["capabilities"]["corner_logo"]["available"] is True


def test_messages_follow_the_locale(bk):
    assert "hexadecimal" in call("PUT", body={"colour": "x"}, locale="es")[1]["message"] and "hex code" in call("PUT", body={"colour": "x"})[1]["message"]
    assert "60" in call("PUT", body={"colour": "#fff", "line": "x" * 61})[1]["message"]


def test_a_stored_file_is_data_never_trusted(bk):
    bk.s3.put_object(Bucket="assets-bk", Key=f"watermark/{USER}/brand.json", Body=json.dumps({"colour": "#00ff00", "font": "../x", "line": "a\nb", "logo": {"asset": "generation/v2/other/assets/x.png"}, "evil": 1}).encode())
    assert brand_store.get_profile(USER) == {"colour": "#00ff00", "font": "inter", "closing_card": True, "corner_logo": False, "line": "a b"}
    bk.s3.put_object(Bucket="assets-bk", Key=f"watermark/{USER}/brand.json", Body=b"{not json")
    assert brand_store.get_profile(USER) is None and brand_store.for_video(USER, None) is None


# ======================================================================== the launcher's switch
def _launch(launcher, user=USER, **extra):
    return launcher.handler(_event(user=user, body={"prompt": "A short explainer about how black holes form", "target_minutes": 1, **extra}), None)


def test_the_launcher_sends_nothing_new_without_a_brand_or_with_the_feature_off(launcher, bk, monkeypatch):
    assert _launch(launcher)["statusCode"] == 202 and "brand" not in sent(launcher)
    assert _launch(launcher, brand=True)["statusCode"] == 202 and "brand" not in sent(launcher)   # the switch on, but nothing saved: nothing
    call("PUT", body=BRAND)
    monkeypatch.setenv("BRAND_KIT_ENABLED", "0")
    assert _launch(launcher, brand=True, target_minutes=2)["statusCode"] == 202 and "brand" not in sent(launcher)


def test_a_saved_brand_is_on_by_default_and_off_per_video(launcher, bk):
    call("PUT", body=BRAND)
    assert _launch(launcher)["statusCode"] == 202
    assert sent(launcher)["brand"] == {"colour": "#1a73e8", "font": "playfair", "closing_card": True, "line": "Visit acme.example"}   # default ON; no logo stored, so none is promised
    assert _launch(launcher, brand=False, target_minutes=2)["statusCode"] == 202 and "brand" not in sent(launcher)
    call("PUT", "/logo", logo_body(png_bytes()))
    assert _launch(launcher, brand=True, target_minutes=3)["statusCode"] == 202 and sent(launcher)["brand"]["logo"] is True


def test_the_request_can_only_switch_the_brand_never_supply_one(launcher, bk):
    call("PUT", body=BRAND)
    for bad in ({"colour": "#ff0000"}, "yes", 1, ["x"]):
        r = _launch(launcher, brand=bad)
        assert r["statusCode"] == 400 and "'brand' must be true or false" in json.loads(r["body"])["message"]


def test_the_corner_mark_needs_the_right_a_logo_and_an_otherwise_unmarked_video(launcher, bk, monkeypatch):
    bk.ddb.Table("Flags").put_item(Item={"user_id": USER, "watermark_custom": True})
    call("PUT", "/logo", logo_body(png_bytes()))
    call("PUT", body={**BRAND, "corner_logo": True})
    assert _launch(launcher)["statusCode"] == 202
    s = sent(launcher)
    assert s["watermark"]["mode"] == "custom" and s["watermark"]["position"] == "auto" and s["watermark"]["size"] == "small" and "corner_logo" not in s["brand"]   # placed by the watermark's own safe-zone rules
    assert _launch(launcher, watermark={"mode": "videomk"}, target_minutes=2)["statusCode"] == 202 and sent(launcher)["watermark"]["mode"] == "videomk"   # the person chose a mark for this video: theirs wins, never two marks
    assert _launch(launcher, watermark={"mode": "none"}, target_minutes=3)["statusCode"] == 202 and "watermark" not in sent(launcher)   # an explicit 'none' stays none
    bk.ddb.Table("Flags").delete_item(Key={"user_id": USER})   # the right ended (and the stack forces the VideoMK mark on free accounts): no corner logo beside it
    monkeypatch.setenv("FORCE_WATERMARK", "1")
    assert _launch(launcher, target_minutes=4)["statusCode"] == 202
    s = sent(launcher)
    assert s["watermark"]["mode"] == "videomk" and s["brand"]["colour"] == "#1a73e8"   # the brand's colours and card stay; the VideoMK mark is alone in the corner


def test_a_brand_lookup_failure_never_stops_a_video(launcher, bk, monkeypatch):
    call("PUT", body=BRAND)
    monkeypatch.setattr(brand_store, "get_profile", lambda u: (_ for _ in ()).throw(RuntimeError("s3 down")))
    assert _launch(launcher)["statusCode"] == 202 and "brand" not in sent(launcher)


# ======================================================================== the plan step, capabilities, export, deletion
def test_the_plan_step_copies_the_logo_once_into_the_videos_own_folder(monkeypatch):
    puts, data = {}, {"watermark/" + USER + "/logo.png": b"PNGDATA"}
    monkeypatch.setattr(awsio, "get_bytes", lambda k: data[k])
    monkeypatch.setattr(awsio, "put_bytes", lambda k, b, ct="x", *a, **kw: puts.__setitem__(k, b))
    out = plan_handler._brand({"brand": {**BRAND, "logo": True}}, "vid12345", USER, None)
    assert out == {"colour": "#1a73e8", "font": "playfair", "closing_card": True, "line": "Visit acme.example", "logo": {"asset": "generation/v2/vid12345/assets/watermark.png", "hash": out["logo"]["hash"]}}
    assert puts == {"generation/v2/vid12345/assets/watermark.png": b"PNGDATA"}
    puts.clear()
    wm = {"mode": "custom", "asset": "generation/v2/vid12345/assets/watermark.png", "hash": "abcd"}
    assert plan_handler._brand({"brand": {**BRAND, "logo": True}}, "vid12345", USER, wm)["logo"] == {"asset": wm["asset"], "hash": "abcd"} and puts == {}   # the custom watermark already copied it: one file per video
    assert "logo" not in plan_handler._brand({"brand": {**BRAND}}, "vid12345", USER, None) and "logo" not in plan_handler._brand({"brand": {**BRAND, "closing_card": False, "logo": True}}, "vid12345", USER, None)
    data.clear()   # the logo vanished between the request and the plan step: the card shows the line alone
    assert "logo" not in plan_handler._brand({"brand": {**BRAND, "logo": True}}, "vid12345", USER, None)
    assert plan_handler._brand({}, "vid12345", USER, None) is None and plan_handler._brand({"brand": True}, "vid12345", USER, None) is None and plan_handler._brand({"brand": {"colour": "x"}}, "vid12345", USER, None) is None
    evil = plan_handler._brand({"brand": {**BRAND, "logo": {"asset": "generation/v2/other/assets/x.png"}, "notes": ["x"]}}, "vid12345", USER, None)
    assert set(evil) == {"colour", "font", "closing_card", "line"}   # only the validated fields ever reach the plan


def test_capabilities_says_whether_the_account_has_a_brand(bk):
    import capabilities_api
    ev = {"pathParameters": {"user_id": USER}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    b = json.loads(capabilities_api.handler(ev, None)["body"])["brand"]
    assert b["exists"] is False and b["default_on"] is False and len(b["fonts"]) == len(bs.FONTS) and b["credits"] == 0
    call("PUT", body=BRAND)
    b = json.loads(capabilities_api.handler(ev, None)["body"])["brand"]
    assert b["exists"] is True and b["default_on"] is True


def test_capabilities_is_unchanged_when_the_feature_is_off(aws):
    import capabilities_api
    ev = {"pathParameters": {"user_id": USER}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    assert "brand" not in json.loads(capabilities_api.handler(ev, None)["body"])


def test_the_data_export_carries_the_saved_brand(bk):
    assert data_export._brand(USER) == {}
    call("PUT", body=BRAND)
    assert data_export._brand(USER) == {**BRAND, "colour": "#1a73e8"} and data_export._brand(OTHER) == {}


def test_account_deletion_covers_the_brand_file_and_the_logo():
    assert brand_store.profile_key(USER).startswith("watermark/" + USER + "/") and wm_store.logo_key(USER).startswith("watermark/" + USER + "/")
    assert "watermark/{u}/" in deletion.ASSET_USER_PREFIXES


# ======================================================================== the stack: no new resource (it sits at the 500-resource limit)
from tests.test_watermark import _fn, _of, synth  # noqa: E402,F401  (the module-scoped synth fixture)


def test_the_stack_gains_no_resource_only_a_variable_and_two_read_statements(synth):  # noqa: F811
    on, off = synth(), synth(brandKit="0")
    assert sorted(on["Resources"]) == sorted(off["Resources"])   # not one resource more: the brand API is served on the watermark's routes (?kit=brand)
    for name in ("watermark_api", "VideoGenerationSFLauncher", "capabilities_api"):
        assert _fn(on, name)["Environment"]["Variables"]["BRAND_KIT_ENABLED"] == "1" and "BRAND_KIT_ENABLED" not in _fn(off, name)["Environment"]["Variables"], name
    pols = json.dumps([v["Properties"]["PolicyDocument"] for v in _of(on, "AWS::IAM::Policy").values()])
    off_pols = json.dumps([v["Properties"]["PolicyDocument"] for v in _of(off, "AWS::IAM::Policy").values()])
    assert "/watermark/*/brand.json" in pols and off_pols.count("/watermark/*/brand.json") <= pols.count("/watermark/*/brand.json") - 1   # capabilities reads the brand file only with the feature on (the data export's read statement does not depend on the switch)
    assert len(on["Resources"]) <= 500


# ======================================================================== the Creative Brief and the delivery record (docs/AI_FLOW_REDESIGN.md 4.2, 4.8, 4.9)
def test_the_brief_carries_the_brand_and_the_delivery_record_says_what_the_video_got():
    from common import creative_brief as cb, delivery
    plain = cb.resolve("A short video about bees", {})
    assert "brand" not in plain["fields"]   # no brand on the request: the brief is what it was
    brief = cb.resolve("A short video about bees", {"brand": {**BRAND, "closing_card": True}})
    f = brief["fields"]["brand"]
    assert f["value"] == "brand" and f["stance"] == "want" and f["source"] == "form" and f["status"] == "applied"
    assert "brand" not in cb.resolve("Use my brand colours please, make it very on brand", {})["fields"]   # never read from words: the request can switch the saved brand, not invent one
    ok = [e for e in cb.delivery_entries(brief, {"theme": "midnight", "brand": {"colour": "#ffdd00", "font": "inter", "closing_card": True}}) if e["field"] == "brand"]
    assert ok == [{"field": "brand", "status": "applied", "asked": ok[0]["asked"], "source": "form", "delivered": "colour, font and closing card"}]
    assert delivery.line(ok[0], "en") == "Your brand: colour, font and closing card." and delivery.line(ok[0], "es").startswith("Tu marca:")
    moved = [e for e in cb.delivery_entries(brief, {"theme": "paper", "brand": {"colour": "#ffdd00", "font": "inter", "closing_card": False}}) if e["field"] == "brand"][0]
    assert moved["status"] == "adapted" and moved["reason"] == "brand_contrast" and moved["delivered"] == "colour and font"   # yellow on paper cannot be read as given: the record says it was adjusted
    assert "adjusted" in delivery.line(moved, "en") and "Ajustamos" in delivery.line(moved, "es")
