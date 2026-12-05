"""R556 (docs/WATERMARK_MADE_WITH_R556.md): the VideoMK lockup says a small 'Made with' over its word, behind the knob `watermark_made_with_on`.

Proofs: the shared drawing function (one artwork function for every path); knob off = the spec and the pixels of today; the lockup's box and corner are exactly as before in every aspect and size; none / custom / the mark
alone are untouched; the languages (Latin, Hangul, kana fonts exist); the line is smaller and lighter than the word; the knob is wired like its siblings."""
import os

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("WHITEBOARD_DIR", os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard"))

from common import ai_knobs, plans  # noqa: E402
from common import watermark_store as store  # noqa: E402
from engine import final_stage as fs, language as lang, timeline as tlm, watermark as wm, watermark_spec as ws  # noqa: E402
from engine.frame import ASPECTS, Frame  # noqa: E402

LOCKUP = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": 0.65}


@pytest.fixture(autouse=True)
def _knobs_off():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def _art(spec, aspect="16:9", res="1080p"):
    fr = Frame.parse(aspect, res)
    return wm.build(spec, fr, (fr.width, fr.height), True, None)


def _alpha_rows(img):
    return np.array(img.getchannel("A"))


def test_knob_off_spec_has_no_line_and_artwork_is_todays():
    assert tlm.with_made_with(dict(LOCKUP), "en") == LOCKUP
    art = _art(LOCKUP)
    ref = wm._fit(wm._source("lockup"), art.rect_px[2] - art.rect_px[0], art.rect_px[3] - art.rect_px[1])
    base, pad = wm._with_shadow(ref)
    assert np.array_equal(np.array(art.layer.convert("RGBA").getchannel("A")), np.array(wm._scaled_alpha(base, 0.65).getchannel("A")))
    assert "made_with" not in ws.parse(LOCKUP, strict=False)


def test_knob_on_writes_the_line_in_the_video_language():
    ai_knobs.set({"watermark_made_with_on": True})
    assert tlm.with_made_with(dict(LOCKUP), "en")["made_with"] == "Made with"
    assert tlm.with_made_with(dict(LOCKUP), "es")["made_with"] == "Hecho con"
    assert tlm.with_made_with(dict(LOCKUP), "ko")["made_with"] == "제작"
    assert tlm.with_made_with(dict(LOCKUP), "ja")["made_with"] == "制作"
    assert tlm.with_made_with(dict(LOCKUP), "fi")["made_with"] == "Made with"   # no natural short phrase: English
    assert tlm.with_made_with(dict(LOCKUP), None)["made_with"] == "Made with"
    assert "VideoMK" not in lang.made_with_line("ko") and ".com" not in lang.made_with_line("en")


def test_other_modes_and_styles_untouched_with_the_knob_on():
    ai_knobs.set({"watermark_made_with_on": True})
    for spec in ({"mode": "none"}, {"mode": "custom", "asset": "a/b.png", "hash": "h"}, None):
        assert tlm.with_made_with(spec, "en") == spec
    assert ws.parse({**LOCKUP, "style": "mark", "made_with": "Made with"}, strict=False).get("made_with") is None   # the artwork only takes a line on the lockup
    assert ws.parse({"mode": "custom", "made_with": "x"}, strict=False).get("made_with") is None


def test_plan_watermark_follows_the_knob_for_forced_free_and_moments():
    plan = {"watermark": dict(store.FORCED_SPEC), "language": "es"}
    assert "made_with" not in tlm.plan_watermark(plan, [], 10.0)
    ai_knobs.set({"watermark_made_with_on": True})
    assert tlm.plan_watermark(plan, [], 10.0)["made_with"] == "Hecho con"
    moments = {"watermark": {"mode": "videomk", "style": "lockup", "presence": "moments"}, "language": "en"}
    out = tlm.plan_watermark(moments, [{"start": 0.0, "duration": 20.0, "type": "image"}], 20.0)
    assert out["made_with"] == "Made with" and out["windows"]
    assert tlm.plan_watermark({"watermark": {"mode": "none"}}, [], 10.0) is None


def test_export_override_gets_the_line_only_with_the_knob():
    tl = {"language": "es", "scenes": [{"start": 0.0, "duration": 5.0}], "duration": 5.0, "watermark": LOCKUP}
    assert "made_with" not in fs.spec_of(tl, dict(LOCKUP))
    ai_knobs.set({"watermark_made_with_on": True})
    assert fs.spec_of(tl, dict(LOCKUP))["made_with"] == "Hecho con"
    assert fs.spec_of(tl, {"mode": "none"}) is None


@pytest.mark.parametrize("aspect", list(ASPECTS))
@pytest.mark.parametrize("res", ["720p", "1080p", "2160p"])
def test_box_corner_and_size_identical_with_the_line(aspect, res):
    a, b = _art(LOCKUP, aspect, res), _art({**LOCKUP, "made_with": "Made with"}, aspect, res)
    assert a.rect_px == b.rect_px and a.pos == b.pos and a.layer.size == b.layer.size and a.layer_ink.size == b.layer_ink.size
    assert a.info["position"] == b.info["position"] and a.info["rect"] == b.info["rect"]


@pytest.mark.parametrize("text", ["Made with", "Hecho con", "제작", "制作"])
def test_line_is_inside_the_free_band_right_aligned_smaller_and_lighter(text):
    base = wm._source("lockup")
    out = wm._lockup_with_line(text)
    assert out.size == base.size
    a0, a1 = np.array(base.getchannel("A")).astype(int), np.array(out.getchannel("A")).astype(int)
    diff = np.abs(a1 - a0) > 8
    rows, cols = np.where(diff)
    assert rows.size > 200, "the line is drawn"
    assert rows.max() < wm._WORD_TOP - 40, "over the word, not touching it"
    assert rows.min() >= 0 and cols.max() <= wm._WORD_RIGHT and cols.min() >= 1388, "right-aligned with the word, not over the stars"
    assert wm._WORD_RIGHT - cols.max() < 150, "flush right with the word"
    height = rows.max() - rows.min() + 1
    assert height < 0.7 * wm._WORD_CAP and height > 0.35 * wm._WORD_CAP, "about 55 percent of the word's capitals (CJK glyph boxes a little more)"
    assert int(a1[diff].max()) <= wm.MADE_WITH_ALPHA and wm.MADE_WITH_ALPHA < 255, "lighter than the word (semi transparent)"
    # nothing outside the new line changed
    assert not diff[wm._WORD_TOP - 30:, :].any() and not diff[:, :1300].any()


def test_fonts_for_every_script_exist_and_are_picked():
    for name in ("Inter-Regular.ttf", "NotoSansKR-Regular.ttf", "NotoSansJP-Regular.ttf"):
        assert os.path.exists(os.path.join(wm.FONTS, name))
    assert "NotoSansKR" in wm._line_font("제작", 40).path
    assert "NotoSansJP" in wm._line_font("制作", 40).path
    assert "Inter" in wm._line_font("Made with", 40).path


def test_ink_version_and_shadow_follow_the_same_artwork():
    art = _art({**LOCKUP, "made_with": "Made with"})
    assert art.layer_ink is not None and art.layer.size == art.layer_ink.size
    plain = _art(LOCKUP)
    assert np.array(art.layer.getchannel("A")).sum() > np.array(plain.layer.getchannel("A")).sum()


def test_clean_made_with_is_a_short_plain_string():
    assert ws.clean_made_with("  Made with ") == "Made with"
    assert ws.clean_made_with("x" * 100) == "x" * ws.MADE_WITH_MAX
    assert ws.clean_made_with("a\nb\x00") == "ab"
    assert ws.clean_made_with(5) == "" and ws.clean_made_with(None) == ""
    with pytest.raises(ws.WatermarkError):   # the API cannot set it: unknown option
        ws.parse({"mode": "videomk", "made_with": "x"}, strict=True)


def test_knob_is_declared_with_the_stage_default_pattern(monkeypatch):
    assert plans.KNOBS["watermark_made_with_on"][:2] == (None, "bool") and "watermark_made_with_on" in ai_knobs.BOOL
    monkeypatch.delenv("PLANS_WATERMARK_MADE_WITH_ON_DEFAULT", raising=False)
    assert plans.clean_config({})["watermark_made_with_on"] is False
    monkeypatch.setenv("PLANS_WATERMARK_MADE_WITH_ON_DEFAULT", "1")
    assert plans.clean_config({})["watermark_made_with_on"] is True and plans.clean_config({"watermark_made_with_on": False})["watermark_made_with_on"] is False   # QA on, a stored value wins
    monkeypatch.setenv("PLANS_WATERMARK_MADE_WITH_ON_DEFAULT", "0")
    assert plans.clean_config({})["watermark_made_with_on"] is False and plans.clean_config({"watermark_made_with_on": True})["watermark_made_with_on"] is True   # prod off


def test_stage_default_is_wired_in_the_stack_the_admin_script_and_the_parity_table():
    root = os.path.join(os.path.dirname(__file__), "..")
    assert 'PLANS_WATERMARK_MADE_WITH_ON_DEFAULT"] = "0" if is_prod else "1"' in open(os.path.join(root, "plans_feature.py"), encoding="utf-8").read()
    assert 'PLANS_WATERMARK_MADE_WITH_ON_DEFAULT"] = "0" if a.stage == "prod" else "1"' in open(os.path.join(root, "scripts", "plans_admin.py"), encoding="utf-8").read()
    assert "knob:watermark_made_with_on" in open(os.path.join(root, "env_parity.json"), encoding="utf-8").read()
    assert "knob:watermark_made_with_on" in open(os.path.join(root, "..", "docs", "ENV_PARITY.md"), encoding="utf-8").read()


def short_side(fr):
    return float(min(fr.W, fr.H))


@pytest.mark.parametrize("res,short", [("720p", 720), ("1080p", 1080), ("2160p", 2160)])
def test_icon_only_mark_becomes_the_lockup_with_the_line_in_the_same_corner(res, short):
    mark = {**LOCKUP, "style": "mark", "end_card": False, "opacity": 0.9}
    assert tlm.with_made_with(dict(mark), "en") == mark   # knob off: the icon alone, as before
    ai_knobs.set({"watermark_made_with_on": True})
    out = tlm.with_made_with(dict(mark), "es")
    assert out["style"] == "lockup" and out["made_with"] == "Hecho con" and out["position"] == "auto" and out["opacity"] == 0.9
    for aspect in ("9:16", "4:5", "1:1", "16:9"):
        fr = Frame.parse(aspect, res)
        a = ws.layout(ws.parse(mark, strict=False), fr, None, True)
        b = ws.layout(ws.parse(out, strict=False), fr, None, True)
        assert a["position"] == b["position"], aspect   # same corner (the lockup is wider, so the margin side is the same)
        ra, rb = a["rect"], b["rect"]
        if a["position"] in ("tl", "bl"):
            assert abs(ra[0] - rb[0]) <= 0.016 * short_side(fr)
        else:
            assert abs(ra[2] - rb[2]) <= 0.016 * short_side(fr)   # (a wider mark may take the 2 % margin instead of 3.5 % beside the captions)
        art = wm.build(out, fr, (fr.width, fr.height), True, None)
        assert art is not None and (art.rect_px[2] - art.rect_px[0]) > 4 * (art.rect_px[3] - art.rect_px[1])   # the lockup (4.27 x), not the square icon
    # 9:16 stays inside the area free of platform UI: below the header, left of the buttons column, above the caption band
    fr = Frame.parse("9:16", "1080p")
    x0, y0, x1, y1 = ws.layout(ws.parse(out, strict=False), fr, None, True)["rect"]
    assert y0 >= 162 and x1 <= 950 and y1 <= 1600
