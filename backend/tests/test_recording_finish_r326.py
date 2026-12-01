"""R326 (b) and (c): colour correction, clip consistency, named looks, and lower thirds / titles / callouts on a recording (engine/recording_finish.py, common/edit_finish.py;
design and limits: docs/RECORDING_LED_FINISH_R326.md).

Deterministic: no AWS, no model, no network. Sources are invented neutral scenes made by ffmpeg (soft moving shapes, flat chroma, shifted for a cast) in a temp folder; every text is invented.

What is proved here:
  * the typed `edit.grade` and `edit.overlays` are cleaned (known values, caps, escaped text) and travel with the route; an intent without them is exactly what it was;
  * the correction is conservative and measured: footage that measures well is NOT touched (the chunk is byte for byte what it was), a dark or bright shot moves towards the middle by a clamped
    amount, a colour cast shrinks by at most a few codes, a dominant colour is left alone; several clips are pulled a little towards each other;
  * named looks do what they say, measured on the rendered segment;
  * overlays: every shape keeps them in the safe area and apart from the caption zone and from each other; Latin, Cyrillic, Arabic (right-to-left) and Hebrew are drawn; text that no font can draw is dropped;
  * the segment that carries grade and overlays has the same SPS and PPS as a Python-drawn segment and joins by the real join code; the sound is bit for bit what it was; an overlay that spans two chunks
    is on both sides of the join.
"""
import hashlib
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from common import edit_finish, edit_intent as EI
from engine import final_stage as fs
from engine import media, pipeline
from engine import recording_finish as rf
from engine import recording_render as rr
from engine.frame import Frame
from engine.renderer import output_size
from engine.timeline import chunk_plan, chunk_timeline
from tests.test_recording_render_r314 import FF, W, H, _decode_ok, _frame, _frames, _pcm, _plan, _py_segment, _speech_cue, _tl


# ============================================================================= typed object
def test_grade_values_are_a_fixed_set_and_auto_is_the_default():
    assert EI.clean({"grade": "warm"})["grade"] == "warm" and EI.clean({"grade": " Faded "})["grade"] == "faded" and EI.clean({"grade": "none"})["grade"] == "none"
    assert EI.clean({"grade": "auto"}) is None and EI.clean({"grade": "sepia"}) is None and EI.clean({"grade": 3}) is None and EI.clean({"grade": ["warm"]}) is None
    assert set(edit_finish.GRADES) == {"auto", "none", "warm", "cool", "punchy", "faded"}


def test_an_intent_without_the_new_keys_is_exactly_what_it_was():
    assert EI.clean({"voice": "narrator"}) == {"spine": None, "voice": "narrator", "captions": None, "dub": None, "illustrate": None, "trim": None, "music": None}
    got = EI.clean({"spine": "recording", "grade": "cool", "overlays": [{"kind": "title", "text": "Hello", "start_s": 1, "end_s": 3}]})
    assert got["grade"] == "cool" and got["overlays"] == [{"kind": "title", "text": "Hello", "start_s": 1.0, "end_s": 3.0}]
    assert EI.clean(got) == got                                                                  # idempotent


def test_overlay_text_is_cleaned_capped_and_never_carries_controls_or_bidi_overrides():
    t = edit_finish.clean_text("  Ana‮ Pérez\x00\n\tGarden​ notes⁦ ", "lower_third")
    assert t == "Ana Pérez Garden notes"
    assert edit_finish.clean_text("x" * 500, "title").endswith("…") and len(edit_finish.clean_text("x" * 500, "title")) == edit_finish.MAX_TEXT["title"] == 110   # 110 = the director headline (TITLE_CHARS): a whole sentence
    assert len(edit_finish.clean_text("palabra " * 30, "callout")) <= 40 and edit_finish.clean_text("palabra " * 30, "callout").endswith("…")
    assert edit_finish.clean_text("‮‭", "title") == "" and edit_finish.clean_text(5, "title") == "" and edit_finish.clean_text(None, "title") == ""
    assert edit_finish.clean_text("שלום עולם", "title") == "שלום עולם" and edit_finish.clean_text("مرحبا بالعالم", "title") == "مرحبا بالعالم"
    assert edit_finish.clean_text("نمی‌خواهم", "title") == "نمی‌خواهم"                      # the Persian half space is part of the word and stays
    assert edit_finish.clean_text("é", "title") == "é"                                # NFC
    assert edit_finish.clean_text("quote \" ' ; : [ ] , % \\ {x}", "title") == "quote \" ' ; : [ ] , % \\ {x}"   # characters that matter to ffmpeg are text here: they are only ever drawn to an image


def test_overlays_are_capped_ordered_and_never_overlap_within_a_kind():
    many = [{"kind": "callout", "text": f"n{i}", "start_s": i * 2.0, "end_s": i * 2.0 + 1.5} for i in range(20)]
    got = edit_finish.clean_overlays(many)
    assert len(got) == edit_finish.MAX_OVERLAYS and [o["start_s"] for o in got] == sorted(o["start_s"] for o in got)
    got = edit_finish.clean_overlays([{"kind": "title", "text": "B", "start_s": 5, "end_s": 9}, {"kind": "title", "text": "A", "start_s": 4, "end_s": 7}, {"kind": "lower_third", "text": "L", "start_s": 4, "end_s": 7}])
    assert sorted((o["kind"], o["text"], o["start_s"], o["end_s"]) for o in got) == [("lower_third", "L", 4.0, 7.0), ("title", "A", 4.0, 7.0), ("title", "B", 7.0, 9.0)]   # B starts when A ends; kinds do not collide with each other
    assert edit_finish.clean_overlays([{"kind": "banner", "text": "x", "start_s": 1, "end_s": 3}, {"kind": "title", "text": "", "start_s": 1}, {"kind": "title", "text": "x"}, "x", 5]) is None
    one = edit_finish.clean_overlays([{"kind": "title", "text": "x", "start_s": 2, "end_s": 2.2}, {"kind": "title", "text": "y", "start_s": 20, "end_s": 900}, {"kind": "title", "text": "z", "start_s": 100}])
    assert [(o["start_s"], o["end_s"]) for o in one] == [(2.0, 3.0), (20.0, 32.0), (100.0, 104.0)]   # too short: one second; too long: twelve; no end: four
    assert edit_finish.clean_overlays([{"kind": "title", "text": "x", "start_s": -3, "end_s": 4}, {"kind": "title", "text": "x", "start_s": True, "end_s": 4}]) is None


def test_the_route_carries_grade_and_overlays_only_when_asked_and_cleans_what_it_reads():
    media = {"videos": [{"id": "v1", "duration": 40.0, "has_audio": True, "raw": True}]}
    asked = {"spine": "recording", "grade": "punchy", "overlays": [{"kind": "lower_third", "text": "Ana, gardener", "start_s": 2, "end_s": 6}]}
    r = EI.resolve(asked, {}, media)
    assert r["route"] == "recording" and r["layers"]["grade"] == "punchy" and r["layers"]["overlays"][0]["text"] == "Ana, gardener"
    st = EI.state_of(r)
    assert st["grade"] == "punchy" and st["overlays"] == r["layers"]["overlays"]
    back = EI.route_of({EI.STATE_KEY: {**st, "grade": "bogus", "overlays": [{"kind": "x", "text": "t", "start_s": 1}]}})
    assert "grade" not in back and "overlays" not in back                                       # a stored state is cleaned again on the way out
    assert EI.route_of({EI.STATE_KEY: st})["overlays"] == st["overlays"]
    plain = EI.state_of(EI.resolve({"spine": "recording"}, {}, media))
    assert "grade" not in plain and "overlays" not in plain and set(plain) <= {"route", "source_id", "captions", "note"}
    assert edit_finish.layers_of(EI.route_of({EI.STATE_KEY: st})) == {"grade": "punchy", "overlays": st["overlays"]}


def test_the_request_checks_schema_names_the_two_fields_and_nothing_else_changed():
    from common import intake
    assert '"grade"' in intake._EDIT_SHAPE and '"overlays"' in intake._EDIT_SHAPE and "lower_third|title|callout" in intake._EDIT_SHAPE
    assert '"grade"' in intake._EDIT_READ and '"overlays"' in intake._EDIT_READ


# ============================================================================= the decision
def _s(y=112.0, u=128.0, v=128.0):
    return {"YAVG": y, "UAVG": u, "VAVG": v, "YLOW": y - 40, "YHIGH": y + 40, "SATAVG": 10.0}


def test_footage_that_measures_well_is_not_touched():
    for y in (84.0, 100.0, 112.0, 130.0, 150.0):
        assert rf.decide(_s(y)) is None
    assert rf.decide(_s(112, 131.0, 125.0)) is None and rf.decide(_s(112, 124.6, 131.4)) is None    # inside the tint dead zone
    assert rf.decide(None) is None and rf.decide({}) is None
    assert rf.grade_filter(None) == "" and rf.grade_filter({"g": 1.0, "du": 0.0, "dv": 0.0}) == ""


def test_exposure_nudges_are_clamped_and_go_the_right_way():
    dark, bright = rf.decide(_s(40.0)), rf.decide(_s(205.0))
    assert 1.0 < dark["g"] <= rf.GAMMA_CLAMP[1] and rf.GAMMA_CLAMP[0] <= bright["g"] < 1.0
    assert rf.decide(_s(60.0))["g"] < rf.decide(_s(40.0))["g"] + 1e-9                             # the darker, the more (up to the clamp)
    assert rf.decide(_s(16.0)) is None or rf.decide(_s(16.0))["g"] <= rf.GAMMA_CLAMP[1]          # black: no maths on log(0)
    assert rf.decide(_s(235.0)) is None or rf.decide(_s(235.0))["g"] >= rf.GAMMA_CLAMP[0]
    f = rf.grade_filter(dark)
    assert f.startswith("lutyuv=") and "pow(max(val-16,0)/219," in f and "clip(16+219" in f and ",16,235)" in f   # black and white points are kept by the clip


def test_tint_is_a_half_step_clamped_and_a_dominant_colour_is_left_alone():
    p = rf.decide(_s(112, 135.0, 122.0))
    assert -rf.CHROMA_CLAMP <= p["du"] < 0 < p["dv"] <= rf.CHROMA_CLAMP and p["du"] == pytest.approx(-3.5, abs=0.11) and p["dv"] == pytest.approx(3.0, abs=0.11)
    p = rf.decide(_s(112, 146.0, 110.0))
    assert p["du"] == -rf.CHROMA_CLAMP and p["dv"] == rf.CHROMA_CLAMP                              # 18 codes off, half would be 9: clamped
    assert rf.decide(_s(112, 150.0, 128.0)) is None                                              # 22 codes off: a blue slide, a field: content, not a cast
    assert rf.decide(_s(112, 128.0, 100.0)) is None
    p = rf.decide(_s(112, 135.0, 128.0))
    assert p["du"] < 0 and p["dv"] == 0.0 and ":v=" not in rf.grade_filter(p)


def test_clips_of_one_video_are_pulled_a_little_towards_each_other_and_a_matched_set_is_left_alone():
    got = rf.decide_group({"a": _s(60.0, 128, 128), "b": _s(120.0, 128, 128), "c": _s(118.0, 128, 128)})
    assert got["a"] and got["a"]["g"] > 1.0 and got["a"]["g"] <= rf.GROUP_GAMMA_CLAMP[1]
    assert got["b"] is None and got["c"] is None                                                 # near the median: untouched
    same = rf.decide_group({"a": _s(112, 128, 128), "b": _s(114, 129, 127)})
    assert same == {"a": None, "b": None}
    tint = rf.decide_group({"a": _s(112, 122.0, 134.0), "b": _s(112, 134.0, 122.0), "c": _s(112, 128.0, 128.0)})
    assert tint["a"] and tint["b"] and tint["a"]["du"] > 0 > tint["b"]["du"] and tint["c"] is None
    assert max(abs(v) for p in tint.values() if p for v in (p["du"], p["dv"])) <= rf.GROUP_CHROMA_CLAMP
    assert rf.decide_group({"only": _s(40.0)}) == {"only": rf.decide(_s(40.0))}                  # one source: decided alone


def test_named_looks_are_fixed_chains():
    assert set(rf.LOOK_CHAINS) == set(edit_finish.LOOKS)
    chains = {k: rf.grade_filter(None, k) for k in edit_finish.LOOKS}
    assert all(c.startswith("lutyuv=") for c in chains.values()) and len(set(chains.values())) == 4
    assert rf.grade_filter(None, "none") == "" and rf.grade_filter(None, None) == "" and rf.grade_filter(None, "sepia") == ""
    both = rf.grade_filter({"g": 1.2, "du": -3.0, "dv": 2.0}, "warm")
    assert both.count("lutyuv=") == 2 and both.index("pow(") < both.index("128+")                   # the correction first, then the look


def test_stats_parse_and_summarise_from_signalstats_text():
    text = "frame:0    pts:0       pts_time:0\nlavfi.signalstats.YLOW=30\nlavfi.signalstats.YAVG=60.5\nlavfi.signalstats.YHIGH=90\nlavfi.signalstats.UAVG=128.1\nlavfi.signalstats.VAVG=127.9\nlavfi.signalstats.SATAVG=2\n" \
           "frame:1    pts:1       pts_time:0.03\nlavfi.signalstats.YAVG=61.5\nlavfi.signalstats.UAVG=128\nlavfi.signalstats.VAVG=128\n" \
           "frame:2    pts:2       pts_time:0.06\nlavfi.signalstats.YAVG=999\nlavfi.signalstats.UAVG=0\nlavfi.signalstats.VAVG=0\n"
    fr = rf.parse_stats(text)
    assert len(fr) == 3 and rf.summarize(fr)["YAVG"] == 61.5                                     # the median: one odd frame does not decide
    assert rf.summarize([]) is None and rf.parse_stats("nothing here") == []


def test_sample_times_follow_the_parts_of_the_source_that_play():
    spine = [{"src": "R1", "src_start": 10.0, "src_end": 20.0}, {"src": "R1", "src_start": 40.0, "src_end": 50.0}, {"src": "R2", "src_start": 0.0, "src_end": 5.0}]
    t = rf.sample_times(spine, "R1", 4)
    assert t == [12.5, 17.5, 42.5, 47.5] and all(10 <= x < 20 or 40 <= x < 50 for x in rf.sample_times(spine, "R1", 6))
    assert rf.sample_times(spine, "R3", 3) == [] and all(0 <= x < 5 for x in rf.sample_times(spine, "R2", 3))


# ----- stills (photos of a story video)
def _grey(y, cb=128, cr=128, size=(96, 64)):
    return Image.fromarray(np.dstack([np.full((size[1], size[0]), y, np.uint8), np.full((size[1], size[0]), cb, np.uint8), np.full((size[1], size[0]), cr, np.uint8)]), "YCbCr").convert("RGB")


def test_stills_get_the_same_correction_and_a_set_is_matched_and_none_leaves_them_alone():
    ims = [_grey(60), _grey(170), _grey(165)]
    assert [im.tobytes() for im in rf.grade_images(ims, "none")] == [im.tobytes() for im in ims]
    out = rf.grade_images(ims)
    m = [rf.measure_image(im)["YAVG"] for im in out]
    before = [rf.measure_image(im)["YAVG"] for im in ims]
    assert max(m) - min(m) < max(before) - min(before)                                           # closer to each other
    assert out[1].tobytes() == ims[1].tobytes() or rf.measure_image(out[1])["YAVG"] <= before[1]
    good = [_grey(125), _grey(128)]
    assert [im.tobytes() for im in rf.grade_images(good)] == [im.tobytes() for im in good]       # measures well and matched: not touched
    warm = rf.grade_images([_grey(125)], "warm")[0]
    assert rf.measure_image(warm)["VAVG"] > rf.measure_image(_grey(125))["VAVG"] and rf.measure_image(warm)["UAVG"] < rf.measure_image(_grey(125))["UAVG"]


# ============================================================================= overlays: layout and drawing
ASPECTS = ["16:9", "9:16", "1:1", "4:5"]


def _boxes(aspect, texts=("Ana Pérez, garden notes", "A quiet morning in the garden", "Day 3"), resolution="1080p", draft=False):
    fr = Frame.parse(aspect, resolution)
    size = output_size({"width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": resolution}}, draft)
    art = rf.OverlayArt(fr, size, rf.accent_of("midnight"))
    out = {}
    for kind, text in zip(("lower_third", "title", "callout"), texts):
        got = art.art(kind, text)
        assert got is not None, (aspect, kind)
        out[kind] = {"img": got[0], "px": (got[1], got[2]), **got[3]}
    return fr, art, out


def _overlap(a, b):
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


@pytest.mark.parametrize("aspect", ASPECTS)
def test_overlays_sit_in_the_safe_area_above_the_captions_and_never_collide(aspect):
    fr, art, b = _boxes(aspect)
    cap_top = rf._caption_top(fr)
    lt, ti, co = b["lower_third"], b["title"], b["callout"]
    for k, v in b.items():
        assert v["x"] >= fr.margin_x - 1 and v["x"] + v["w"] <= fr.W - fr.margin_x + 1 and v["y"] >= fr.margin_top - 1 and v["y"] + v["h"] <= fr.H, (aspect, k)
    assert lt["y"] + lt["h"] <= cap_top - rf.GAP_ABOVE_CAPTIONS + 1                              # above the caption box, with a gap
    assert lt["x"] + lt["w"] <= fr.W - fr.right_reserve - 20                                      # clear of the platform button column
    assert ti["y"] + ti["h"] <= lt["y"] - 20 and co["y"] >= ti["y"] + ti["h"] + 8 and co["y"] + co["h"] <= lt["y"]   # title in the top band, callout under it, both above the lower third
    assert not _overlap(lt, ti) and not _overlap(lt, co) and not _overlap(ti, co)
    assert abs((ti["x"] + ti["w"] / 2) - fr.W / 2) <= 2                                           # the title is centred
    assert co["x"] + co["w"] <= fr.W - fr.margin_x + 1                                            # the callout is at the right, away from the corner mark on the left
    for v in b.values():                                                                          # drawn to an even-sized image at an even position
        assert v["img"].size[0] % 2 == 0 and v["img"].size[1] % 2 == 0 and v["px"][0] % 2 == 0 and v["px"][1] % 2 == 0
        assert v["px"][0] + v["img"].size[0] <= art.size[0] and v["px"][1] + v["img"].size[1] <= art.size[1]


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_worst_case_text_still_fits_every_zone(aspect):
    longest = ("W" * 60, "W" * 60, "W" * 40)
    fr, art, b = _boxes(aspect, texts=longest)
    cap_top = rf._caption_top(fr)
    assert b["lower_third"]["y"] + b["lower_third"]["h"] <= cap_top - rf.GAP_ABOVE_CAPTIONS + 1
    assert b["title"]["y"] + b["title"]["h"] <= b["lower_third"]["y"] and b["callout"]["x"] >= fr.W * 0.45 - 1
    for v in b.values():
        assert v["x"] >= 0 and v["x"] + v["w"] <= fr.W


def test_the_drawing_is_made_once_per_overlay_and_is_readable_not_empty():
    fr, art, b = _boxes("9:16")
    for k, v in b.items():
        a = np.asarray(v["img"])[..., 3]
        assert a.max() == 255 and (a > 0).mean() > 0.5                                           # a panel with text, not a row of empty boxes
        rgb = np.asarray(v["img"])[..., :3]
        text_px = (rgb.min(axis=2) > 200) & (a > 200) if k != "callout" else (a > 200)
        assert text_px.sum() > 200
    assert rf.contrast(rf.TEXT_RGB, rf.PANEL_RGBA[:3]) >= 12                                      # text on the dark panel
    for accent in ((255, 214, 10), (20, 30, 120), (200, 30, 30), (240, 240, 240)):
        assert rf.contrast(rf.on_accent(accent), accent) >= 4.5                                   # text on a callout of any accent
        assert rf.contrast(rf.bar_colour(accent), rf.PANEL_RGBA[:3]) >= 2.9                       # the bar is visible on the panel
    assert rf.accent_of("midnight") == tuple(rf.get_theme("midnight").accent[:3])


@pytest.mark.parametrize("text,rtl", [("Plain Latin text", False), ("Texto en español con ñ y acentos áéíóú", False), ("Привет, мир: тест", False), ("مرحبا بالعالم", True), ("שלום עולם", True),
                                       ("اسم: Ana Pérez", True), ("Ana: مرحبا", False), ("12:30 שלום", True)])
def test_latin_cyrillic_arabic_hebrew_and_mixed_text_have_a_font_and_the_right_direction(text, rtl):
    assert rf.has_raqm()                                                                          # Pillow's wheels ship libraqm: shaping and bidi
    assert rf.is_rtl(text) is rtl and rf.font_for(text) is not None and rf.can_draw(text)


def test_right_to_left_text_is_drawn_from_the_right_and_a_lower_third_hangs_on_the_right_margin():
    fr = Frame.parse("9:16", "1080p")
    art = rf.OverlayArt(fr, (1080, 1920), rf.accent_of("midnight"))
    _, x_l, _, box_l = art.art("lower_third", "Ana Pérez, garden")
    img, x_r, _, box_r = art.art("lower_third", "مرحبا بالعالم الجميل")
    z = rf.zone(fr, "lower_third")
    assert box_l["x"] == pytest.approx(z["x0"], abs=1.5) and box_r["x"] + box_r["w"] == pytest.approx(z["x1"], abs=1.5)
    a, rgb = np.asarray(img)[..., 3], np.asarray(img)[..., :3]
    w = img.size[0]
    bar = (a > 200) & (np.abs(rgb.astype(int) - np.array(rf.bar_colour(rf.accent_of("midnight")))).sum(axis=2) < 30)
    assert bar[:, int(w * 0.9):].sum() > 5 * bar[:, :int(w * 0.1)].sum()                        # the accent bar is on the right for right-to-left text
    ink = (rgb.min(axis=2) > 200) & (a > 200)
    cols = np.nonzero(ink.any(axis=0))[0]
    assert cols.max() > w * 0.85 and cols.min() > 0                                              # text starts at the right edge of the panel and reaches left


def test_arabic_is_shaped_not_drawn_as_isolated_letters():
    fr = Frame.parse("16:9", "1080p")
    art = rf.OverlayArt(fr, (1920, 1080), rf.accent_of("midnight"))
    word = "العربية"
    img, *_ = art.art("title", word)
    a = np.asarray(img)[..., 3]
    from PIL import ImageFont
    f = rf._font(rf.font_for(word), 60)
    shaped, unshaped = f.getlength(word, direction="rtl"), sum(f.getlength(c) for c in word)
    assert shaped < unshaped * 0.97 and a.max() == 255                                            # joined forms are narrower than the letters set one by one


def test_text_no_font_can_draw_is_dropped_not_drawn_as_boxes(monkeypatch):
    rf.font_for.cache_clear()
    monkeypatch.setattr(rf, "_candidates", lambda: [os.path.join(rf.FONT_DIR, "Inter-Bold.ttf")])
    try:
        assert rf.font_for("日本語のテキスト") is None and rf.can_draw("日本語のテキスト") is False and rf.can_draw("") is False
        assert rf.font_for("Plain") is not None and rf.font_for("Привет") is not None and rf.font_for("مرحبا") is None   # Inter alone has no Arabic
        tl = {"duration": 30.0, "scenes": [], "recording": {"sources": {}, "spine": []}}
        rf.attach(tl, {"layers": {"overlays": [{"kind": "title", "text": "日本語のテキスト", "start_s": 1, "end_s": 4}, {"kind": "title", "text": "Plain", "start_s": 6, "end_s": 9}]}})
        assert [o["text"] for o in tl["finish"]["overlays"]] == ["Plain"] and tl["finish"]["dropped"] == [{"text_len": 8, "kind": "title", "why": "glyphs"}]
        assert rf.OverlayArt(Frame.parse("16:9", "1080p"), (1920, 1080), (100, 100, 200)).art("title", "日本語のテキスト") is None
    finally:
        rf.font_for.cache_clear()


def test_overlays_are_cut_to_the_videos_length_and_a_plan_without_them_adds_nothing():
    tl = {"duration": 10.0, "scenes": [], "recording": {"sources": {}, "spine": []}}
    rf.attach(tl, {"layers": {"overlays": [{"kind": "callout", "text": "Late", "start_s": 9.5, "end_s": 12}, {"kind": "title", "text": "Edge", "start_s": 7, "end_s": 40}]}})
    assert [(o["text"], o["end_s"]) for o in tl["finish"]["overlays"]] == [("Edge", 10.0)] and tl["finish"]["dropped"][0]["why"] == "after_end"
    plain = {"duration": 10.0, "scenes": [], "recording": {"sources": {"R1": {}}, "spine": [{"src": "R1", "src_start": 0.0, "src_end": 10.0}]}}
    rf.attach(plain, {"layers": {"captions": {"language": "en", "from": "speech", "cues": []}}}, lambda *a: _s(112.0))
    assert "finish" not in plain                                                                  # auto is the default, and footage that measures well gets nothing
    rf.attach(plain, {"layers": {}}, lambda *a: _s(40.0))
    assert plain["finish"]["grade"]["sources"]["R1"]["g"] > 1.0 and "overlays" not in plain["finish"]
    off = {"duration": 10.0, "scenes": [], "recording": {"sources": {"R1": {}}, "spine": [{"src": "R1", "src_start": 0.0, "src_end": 10.0}]}}
    rf.attach(off, {"layers": {"grade": "none"}}, lambda *a: _s(40.0))
    assert "finish" not in off                                                                    # none: not even measured
    look = {"duration": 10.0, "scenes": [], "recording": {"sources": {"R1": {}}, "spine": [{"src": "R1", "src_start": 0.0, "src_end": 10.0}]}}
    rf.attach(look, {"layers": {"grade": "cool"}})                                                # a look needs no measuring
    assert look["finish"]["grade"] == {"look": "cool", "sources": {}, "stats": {}}


# ============================================================================= rendered: grade
CW, CH = 720, 1280   # the frame of a 9:16 720p video: the source fills it (a smaller one would be shown whole over a darkened blurred copy of itself)


def _clip(path, ys=1.0, yo=0.0, cb=128, cr=128, d=3):
    """An invented neutral scene: soft shapes in luma (the exposure does not drift over time), flat chroma (shifted for a cast); sound: a quiet tone."""
    lum = f"clip(({ys})*(118+70*sin(X*4/41)*cos(Y*4/57)+25*sin((X+Y)*4/23+T*3))+({yo}),16,235)"   # drawn at a quarter of the size, then enlarged (quick)
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"nullsrc=s={CW // 4}x{CH // 4}:r=30:d={d},format=yuv444p,geq=lum='{lum}':cb={cb}:cr={cr},scale={CW}:{CH}:flags=bilinear,format=yuv420p", "-f", "lavfi", "-i", f"sine=f=330:d={d}",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                    "-c:a", "aac", "-b:a", "96k", "-shortest", path], check=True)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("fin")
    spec = {"good": (1.0, 0.0, 128, 128), "dark": (0.45, 0.0, 128, 128), "bright": (1.0, 55.0, 128, 128), "cast": (1.0, 0.0, 141, 118), "blue": (1.0, 0.0, 166, 104)}
    paths = {}
    for k, a in spec.items():
        paths[k] = str(d / f"{k}.mp4")
        _clip(paths[k], *a)
    paths["dir"] = d
    return paths


def _measure_fn(src):
    return lambda sid, times, props: rf.measure_source(src, times, props, ffmpeg=FF, input_args=rr.input_args)


def _seg(clips, name, src_key, layers=None, captions=None, auto=True, dur=3.0, out=None):
    """One chunk of a recording plan through the real chunk code, with `layers` (grade, overlays) attached the way the timeline step does."""
    src = clips[src_key] if src_key in clips else src_key
    plan = _plan(duration=dur, size=(CW, CH), aspect="9:16", resolution="720p", captions=captions)
    plan["layers"] = {**plan["layers"], **(layers or {})}
    tl = _tl(plan)
    rf.attach(tl, plan, _measure_fn(src) if auto else None)
    ct = chunk_timeline(tl, 0, 1)
    path = out or str(clips["dir"] / f"{name}.ts")
    pipeline.render_chunk(ct, 0, int(ct["scenes"][0]["props"]["frames"]), path, recording_source=lambda s: src)
    return path, tl, ct


def _stats(path):
    proc = subprocess.run([FF, "-hide_banner", "-nostdin", "-loglevel", "error", "-i", path, "-vf", "signalstats,metadata=mode=print:file=-", "-f", "null", "-"], capture_output=True)
    return rf.summarize(rf.parse_stats(proc.stdout.decode()))


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_footage_that_measures_well_gives_the_very_same_segment_as_before(clips):
    plain, tl0, ct0 = _seg(clips, "good_off", "good", {"grade": "none"})
    auto, tl1, ct1 = _seg(clips, "good_auto", "good")
    assert "finish" not in tl1 and "finish" not in ct1                                          # nothing measured out of range: nothing added anywhere
    assert _sha(plain) == _sha(auto)                                                             # byte for byte
    assert chunk_plan(tl0)[0]["hash"] == chunk_plan(tl1)[0]["hash"]                              # and the chunk is the same cache entry as before this feature


def test_a_dark_shot_is_lifted_a_bright_one_lowered_by_a_clamped_amount_and_none_switches_it_off(clips):
    for key, lo_hi in (("dark", (1, 1)), ("bright", (-1, -1))):
        before, *_ = _seg(clips, f"{key}_off", key, {"grade": "none"})
        after, tl, ct = _seg(clips, f"{key}_auto", key)
        b, a = _stats(before), _stats(after)
        step = a["YAVG"] - b["YAVG"]
        assert step * lo_hi[0] > 3.0                                                             # a visible move towards the middle ...
        assert abs(a["YAVG"] - rf.Y_TARGET) < abs(b["YAVG"] - rf.Y_TARGET)
        assert abs(step) < 35.0                                                                  # ... but a clamped one (gamma 1.3 / 0.8 at most)
        assert a["YLOW"] >= 16 and a["YHIGH"] <= 235 and abs(a["UAVG"] - b["UAVG"]) < 0.6 and abs(a["VAVG"] - b["VAVG"]) < 0.6   # legal range kept, chroma untouched
        assert tl["finish"]["grade"]["sources"]["R1"]["g"] != 1.0 and chunk_plan(tl)[0]["hash"] != chunk_plan(_seg(clips, "x", key, {"grade": "none"})[1])[0]["hash"]
        assert ct["finish"]["grade"]["p"] == tl["finish"]["grade"]["sources"]["R1"]


def test_a_colour_cast_shrinks_by_a_few_codes_and_a_dominant_colour_is_left_alone(clips):
    before, *_ = _seg(clips, "cast_off", "cast", {"grade": "none"})
    after, tl, _ = _seg(clips, "cast_auto", "cast")
    b, a = _stats(before), _stats(after)
    assert abs(a["UAVG"] - 128) < abs(b["UAVG"] - 128) and abs(a["VAVG"] - 128) < abs(b["VAVG"] - 128)
    assert abs(a["UAVG"] - b["UAVG"]) <= rf.CHROMA_CLAMP + 0.6 and abs(a["VAVG"] - b["VAVG"]) <= rf.CHROMA_CLAMP + 0.6
    blue, tlb, ctb = _seg(clips, "blue_auto", "blue")
    assert "finish" not in tlb                                                                   # 38 codes off neutral: the scene is blue, it is not a cast


@pytest.mark.parametrize("look,check", [
    ("warm", lambda b, a: a["VAVG"] > b["VAVG"] + 3 and a["UAVG"] < b["UAVG"] - 3),
    ("cool", lambda b, a: a["VAVG"] < b["VAVG"] - 3 and a["UAVG"] > b["UAVG"] + 3),
    ("punchy", lambda b, a: (a["YHIGH"] - a["YLOW"]) > (b["YHIGH"] - b["YLOW"]) + 4 and abs(a["UAVG"] - 128) >= abs(b["UAVG"] - 128)),
    ("faded", lambda b, a: a["YLOW"] > b["YLOW"] + 5 and (a["YHIGH"] - a["YLOW"]) < (b["YHIGH"] - b["YLOW"]) - 5),
])
def test_a_named_look_does_what_it_says_measured_on_the_rendered_segment(clips, look, check):
    before, *_ = _seg(clips, f"{look}_before", "good", {"grade": "none"})
    after, tl, ct = _seg(clips, f"{look}_after", "good", {"grade": look})
    assert tl["finish"]["grade"]["look"] == look and check(_stats(before), _stats(after)), (look, _stats(before), _stats(after))
    assert _stats(after)["YLOW"] >= 15 and _stats(after)["YHIGH"] <= 236                          # legal range


def test_clips_of_one_video_are_matched_a_little_and_a_matched_set_is_left_alone(clips):
    d = clips["dir"]
    plan = _plan(duration=6.0, size=(CW, CH), aspect="9:16", resolution="720p", spine=[{"src": "R1", "src_start": 0.0, "src_end": 3.0, "out_start": 0.0, "out_end": 3.0},
                                                                                     {"src": "R2", "src_start": 0.0, "src_end": 3.0, "out_start": 3.0, "out_end": 6.0}])
    plan["sources"].append({**plan["sources"][0], "id": "R2", "s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/second.mp4"}, "duration": 3.0})
    plan["sources"][0]["duration"] = 3.0
    where = {"R1": clips["dark"], "R2": clips["good"]}
    tl = _tl(plan)

    def measure(sid, times, props):
        return rf.measure_source(where[sid], times, props, ffmpeg=FF, input_args=rr.input_args)

    rf.attach(tl, plan, measure)
    p = tl["finish"]["grade"]["sources"]
    assert "R1" in p and p["R1"]["g"] > 1.0 and p["R1"]["g"] <= rf.GROUP_GAMMA_CLAMP[1]
    gap_before = tl["finish"]["grade"]["stats"]["R2"]["YAVG"] - tl["finish"]["grade"]["stats"]["R1"]["YAVG"]
    segs = {}
    for sid in ("R1", "R2"):
        sp = {"R1": [{"src": "R1", "src_start": 0.0, "src_end": 3.0, "out_start": 0.0, "out_end": 3.0}], "R2": [{"src": "R2", "src_start": 0.0, "src_end": 3.0, "out_start": 0.0, "out_end": 3.0}]}[sid]
        one = _plan(duration=3.0, size=(CW, CH), aspect="9:16", resolution="720p", spine=[{**sp[0], "src": "R1"}])
        one["layers"] = {}
        t1 = _tl(one)
        t1["finish"] = {"grade": {"sources": {"R1": p[sid]} if p.get(sid) else {}, "stats": {}}}
        if not t1["finish"]["grade"]["sources"]:
            t1.pop("finish")
        path = str(d / f"match_{sid}.ts")
        pipeline.render_chunk(chunk_timeline(t1, 0, 1), 0, 90, path, recording_source=lambda s, sid=sid: where[sid])
        segs[sid] = _stats(path)["YAVG"]
    assert abs(segs["R2"] - segs["R1"]) < gap_before - 3.0                                        # the gap between the two clips shrank


# ============================================================================= rendered: overlays, stitch, sound
OV = [{"kind": "lower_third", "text": "Ana Pérez, garden notes", "start_s": 0.5, "end_s": 2.6}, {"kind": "title", "text": "A quiet morning", "start_s": 0.4, "end_s": 2.0},
      {"kind": "callout", "text": "Day 3", "start_s": 1.0, "end_s": 2.5}]


def _ratio_diff(a, b, box, n):
    (x0, y0, x1, y1) = box
    fa, fb = _frame(a, n, (W, H)), _frame(b, n, (W, H))
    return float(np.abs(fa[y0:y1, x0:x1] - fb[y0:y1, x0:x1]).mean())


def _px(box, s):
    return (int(box["x"] * s), int(box["y"] * s), int((box["x"] + box["w"]) * s), int((box["y"] + box["h"]) * s))


def test_overlays_are_on_the_picture_in_their_time_and_nowhere_else(clips):
    cue = _speech_cue(t0=0.3)
    base, *_ = _seg(clips, "ov_base", "good", {"grade": "none"}, captions={"language": "en", "from": "speech", "cues": [cue]})
    with_ov, tl, ct = _seg(clips, "ov_with", "good", {"grade": "none", "overlays": OV}, captions={"language": "en", "from": "speech", "cues": [cue]})
    assert _frames(with_ov) == 90 and _decode_ok(with_ov) and sorted(o["text"] for o in tl["finish"]["overlays"]) == sorted(o["text"] for o in OV)
    fr = Frame.parse("9:16", "720p")
    art = rf.OverlayArt(fr, (W, H), rf.accent_of("midnight"))
    boxes = {k: art.art(k, t)[3] for k, t in (("lower_third", OV[0]["text"]), ("title", OV[1]["text"]), ("callout", OV[2]["text"]))}
    s = W / fr.W
    lt, ti, co = (_px(boxes[k], s) for k in ("lower_third", "title", "callout"))
    assert _ratio_diff(base, with_ov, lt, 40) > 12 and _ratio_diff(base, with_ov, ti, 40) > 12 and _ratio_diff(base, with_ov, co, 50) > 12   # drawn in the middle of their time
    assert _ratio_diff(base, with_ov, lt, 2) < 2.0 and _ratio_diff(base, with_ov, lt, 85) < 2.0                                         # not before they start, not after they end (the out animation is over)
    cap_top_px = rf._caption_top(fr) * s
    assert lt[3] < cap_top_px - 10                                                                # the lower third ends above the caption box
    outside = (0, int(co[3]) + 10, W, int(lt[1]) - 10)
    mid = [_ratio_diff(base, with_ov, outside, n) for n in (40, 55)]
    assert max(mid) < 2.5                                                                          # the picture away from the overlays and the captions is the picture


def test_the_segment_with_grade_and_overlays_has_the_sps_pps_of_a_python_segment_and_joins_and_the_sound_is_unchanged(clips):
    cue = _speech_cue(t0=0.3)
    caps = {"language": "en", "from": "speech", "cues": [cue]}
    plain, tl0, _ = _seg(clips, "j_plain", "dark", {"grade": "none"}, captions=caps)
    full, tl1, _ = _seg(clips, "j_full", "dark", {"overlays": OV, "grade": "warm"}, captions=caps)
    assert "finish" in tl1 and tl1["finish"]["grade"]["look"] == "warm" and tl1["finish"]["grade"]["sources"]
    py = str(clips["dir"] / "py.ts")
    n_py = _py_segment(py)
    ref = rr.parameter_sets(py)
    for p in (plain, full):
        got = rr.parameter_sets(p)
        assert got[7] == ref[7] and got[8] == ref[8]                                              # same SPS (profile, level, size, timing, colour tags) and PPS as the Python renderer
    out = str(clips["dir"] / "joined.mp4")
    a0, a1 = str(clips["dir"] / "a0.m4a"), str(clips["dir"] / "a1.m4a")
    src = clips["dark"]
    pipeline.make_audio(tl0, [], a0, recording_source=lambda s: src)
    pipeline.make_audio(tl1, [], a1, recording_source=lambda s: src)
    assert np.array_equal(_pcm(a0), _pcm(a1)) and rr.audio_graph(tl0["recording"]["spine"], "R1", 3.0) == rr.audio_graph(tl1["recording"]["spine"], "R1", 3.0)   # the sound is bit for bit what it was
    padded = str(clips["dir"] / "a1p.m4a")
    fs.pad_audio(a1, padded, 2.0)
    media.mux_final([full, py], padded, out, fps=30)                                              # the real join by stream copy
    assert _frames(out) == 90 + n_py and _decode_ok(out)
    m0, m1 = rr.measure_loudness(a0, -14.0), rr.measure_loudness(a1, -14.0)
    assert m0 and m1 and m0["input_i"] == pytest.approx(m1["input_i"], abs=0.01)


def test_an_overlay_that_spans_two_chunks_is_on_both_sides_of_the_join_without_a_second_animation(clips):
    d = clips["dir"]
    long_src = str(d / "long.mp4")
    _clip(long_src, 1.0, 0.0, 128, 128, d=24)
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 20.0, "out_start": 0.0, "out_end": 20.0}]
    plan = _plan(duration=24.0, size=(CW, CH), aspect="9:16", resolution="720p", spine=spine)
    plan["layers"] = {"grade": "none", "overlays": [{"kind": "lower_third", "text": "Spans the join", "start_s": 8.0, "end_s": 14.0}]}
    bare = _plan(duration=24.0, size=(CW, CH), aspect="9:16", resolution="720p", spine=spine)
    bare["layers"] = {"grade": "none"}
    tl, tlb = _tl(plan), _tl(bare)
    rf.attach(tl, plan)
    assert len(tl["scenes"]) == 2 and tl["scenes"][1]["start"] == pytest.approx(10.0)
    c0, c1 = chunk_timeline(tl, 0, 1), chunk_timeline(tl, 1, 2)
    assert c0["finish"]["overlays"][0]["a"] == 8.0 and c1["finish"]["overlays"][0]["a"] == -2.0 and c1["finish"]["overlays"][0]["b"] == 4.0
    assert chunk_plan(tl)[0]["hash"] != chunk_plan(tlb)[0]["hash"] and chunk_plan(tl)[1]["hash"] != chunk_plan(tlb)[1]["hash"]
    with rf.chunk_finish(c0, (W, H), 30) as f0, rf.chunk_finish(c1, (W, H), 30) as f1:
        assert f0.items[0]["cin"] and not f0.items[0]["cout"] and not f1.items[0]["cin"] and f1.items[0]["cout"]   # fades in on the first side, out on the second, nothing at the join
    outs = {}
    for name, t in (("with", tl), ("bare", tlb)):
        for k in (0, 1):
            p = str(d / f"span_{name}{k}.ts")
            pipeline.render_chunk(chunk_timeline(t, k, k + 1), 0, 300, p, recording_source=lambda s: long_src)
            outs[(name, k)] = p
    fr = Frame.parse("9:16", "720p")
    box = _px(rf.OverlayArt(fr, (W, H), rf.accent_of("midnight")).art("lower_third", "Spans the join")[3], W / fr.W)
    before = _ratio_diff(outs[("bare", 0)], outs[("with", 0)], box, 299)
    after = _ratio_diff(outs[("bare", 1)], outs[("with", 1)], box, 0)
    assert before > 12 and after > 12 and abs(before - after) < 4.0                               # the same full-strength panel on both sides of the join: no flash, no second fade
    assert rr.parameter_sets(outs[("with", 0)])[7] == rr.parameter_sets(outs[("bare", 1)])[7]


def test_the_overlay_graph_only_adds_inputs_after_the_caption_strip_and_changes_nothing_else():
    ct = {"fps": 30, "width": 720, "height": 1280, "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "720p"}, "scenes": [{"props": {"frames": 90}}],
          "finish": {"overlays": [{"kind": "title", "text": "Hello", "a": 0.5, "b": 2.0}, {"kind": "callout", "text": "Day 3", "a": -1.0, "b": 5.0}]}}
    props = {"src": "R1", "src_start": 0.0, "frames": 90, "fit": "fill"}
    base = rr.video_graph(props, 720, 1280, seconds=3.0, strip=(0, 900), tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"})
    assert rr.video_graph(props, 720, 1280, seconds=3.0, strip=(0, 900), tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"}, finish=None) == base
    with rf.chunk_finish(ct, (720, 1280), 30) as fin:
        g = rr.video_graph(props, 720, 1280, seconds=3.0, strip=(0, 900), tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"}, finish=fin)
        assert "[2:v]format=yuva420p,fade=t=in" in g and "[3:v]format=yuva420p[ov1]" in g and "[1:v]format=yuva420p[cap]" in g       # overlays are inputs 2 and 3, the strip stays input 1
        assert g.index("overlay=x=") < g.index("[cap]overlay") and g.endswith("format=yuv420p[v]") and ("fade=t=out:st=1.650" in g)
        assert fin.inputs.count("-i") == 2 and fin.inputs[:4] == ["-loop", "1", "-framerate", "30"]
        cmd = rr.segment_command("src.mp4", "out.ts", props, (720, 1280), strip=(0, 900, 720, 300), finish=fin)
        assert cmd.index("pipe:0") < cmd.index(fin.items[0]["png"]) < cmd.index("-filter_complex")
        no_strip = rr.video_graph(props, 720, 1280, seconds=3.0, strip=None, finish=fin, tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"})
        assert "[1:v]format=yuva420p,fade" in no_strip and "[cap]" not in no_strip
    for it in (os.path.exists(i["png"]) for i in fin.items):
        assert it is False                                                                         # the images are removed with the chunk


# ============================================================================= the handlers
from tests.test_recording_render_r314 import _rec_plan, cloud, media_dir  # noqa: E402,F401  (fixtures and plan helper of the render suite)


def test_the_timeline_render_and_audio_handlers_carry_overlays_and_grade_and_leave_the_sound_alone(cloud, media_dir, tmp_path, monkeypatch):
    import json
    import types
    from engine.handlers import audio_handler, render_chunk_handler, timeline_handler
    spine = [{"src": "R1", "src_start": 0.5, "src_end": 14.5, "out_start": 0.0, "out_end": 14.0}]
    ctx = types.SimpleNamespace(memory_limit_in_mb=4096, aws_request_id="r", get_remaining_time_in_millis=lambda: 500000)
    out = {}
    for name, layers in (("bare", {}), ("fin", {"grade": "cool", "overlays": [{"kind": "lower_third", "text": "Ana Pérez, garden notes", "start_s": 4.0, "end_s": 12.0}, {"kind": "title", "text": "العنوان", "start_s": 1.0, "end_s": 3.0}]})):
        plan = _rec_plan(spine=spine)
        plan["layers"] = {**plan["layers"], **layers}
        cloud[f"generation/v2/{name}/plan_r1.json"] = json.dumps(plan)
        ev = {"video_id": name, "user_id": "user-1", "usage_day": "2026-12-01", "plan_key": f"generation/v2/{name}/plan_r1.json", "rev": 1, "mode": "final", "beats": []}
        res = timeline_handler.handler(ev, None)
        segs = [render_chunk_handler.handler(dict(c), ctx) for c in res["chunks"]]
        audio = audio_handler.handler({"video_id": name, "timeline_key": res["timeline_key"], "rev": 1, "mode": "final"}, ctx)
        out[name] = (json.loads(cloud[res["timeline_key"]]), res, segs, audio)
    tl_b, res_b, segs_b, audio_b = out["bare"]
    tl_f, res_f, segs_f, audio_f = out["fin"]
    assert "finish" in tl_f and tl_f["finish"]["grade"]["look"] == "cool" and [o["kind"] for o in tl_f["finish"]["overlays"]] == ["title", "lower_third"]
    assert [c["frames"] for c in res_f["chunks"]] == [c["frames"] for c in res_b["chunks"]] and [c["hash"] for c in res_f["chunks"]] != [c["hash"] for c in res_b["chunks"]]   # a different picture is a different cache entry
    assert cloud[audio_b["key"]] == cloud[audio_f["key"]]                                          # the sound is the same file, byte for byte
    paths = []
    for i, s in enumerate(segs_f):
        p = tmp_path / f"f{i}.ts"
        p.write_bytes(cloud[s["key"]])
        paths.append(str(p))
    (tmp_path / "a.m4a").write_bytes(cloud[audio_f["key"]])
    joined = str(tmp_path / "out.mp4")
    media.mux_final(paths, str(tmp_path / "a.m4a"), joined, fps=30)
    assert _frames(joined) == 420 and _decode_ok(joined)
    monkeypatch.setenv("RECORDING_GRADE", "0")                                                    # the switch: no measuring (looks and overlays still apply)
    plan = _rec_plan(spine=spine)
    plan["layers"] = {"grade": "none"}
    cloud["generation/v2/off/plan_r1.json"] = json.dumps(plan)
    res = timeline_handler.handler({"video_id": "off", "user_id": "user-1", "plan_key": "generation/v2/off/plan_r1.json", "rev": 1, "mode": "final", "beats": []}, None)
    assert "finish" not in json.loads(cloud[res["timeline_key"]])


def test_a_failure_in_the_finish_layers_never_stops_the_video(cloud, monkeypatch):
    import json
    from engine.handlers import timeline_handler
    monkeypatch.setattr(rf, "attach", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    plan = _rec_plan()
    cloud["generation/v2/vid/plan_r1.json"] = json.dumps(plan)
    res = timeline_handler.handler({"video_id": "vid", "user_id": "user-1", "plan_key": "generation/v2/vid/plan_r1.json", "rev": 1, "mode": "final", "beats": []}, None)
    assert res["chunks"] and "finish" not in json.loads(cloud[res["timeline_key"]])


def test_an_overlay_text_must_be_quoted_in_the_request_or_it_is_dropped():
    from common import edit_finish
    edit = {"spine": "recording", "overlays": [{"kind": "title", "text": "proper headlines", "start_s": 0.0, "end_s": 4.0}]}
    # the owner's real wording: a wish for headlines, no headline written
    p = "I just want it professionally edited. So it has, like, proper headlines, more animations."
    assert "overlays" not in (edit_finish.keep_quoted(edit, p) or {})
    # a headline the person wrote is kept (straight and curly quotes)
    q = 'Add the title "Why bread rises" at the start'
    e2 = {"spine": "recording", "overlays": [{"kind": "title", "text": "Why bread rises", "start_s": 0.0, "end_s": 4.0}]}
    assert edit_finish.keep_quoted(e2, q)["overlays"][0]["text"] == "Why bread rises"
    assert edit_finish.keep_quoted(e2, "Add the title “why bread rises”")["overlays"]
    assert edit_finish.keep_quoted(None, p) is None


def test_a_title_sits_in_the_top_band_never_across_the_middle_of_a_vertical_frame():
    from engine import recording_finish as rf
    fr = Frame.parse("9:16", "1080p")
    z = rf.zone(fr, "title")
    assert z["y1"] <= fr.margin_top + fr.H * 0.28 + 1
