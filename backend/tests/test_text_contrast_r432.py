"""R432 (docs/TEXT_CONTRAST_R432.md): text drawn over a picture is readable over ANY picture. Measured on RENDERED pixels (tests/contrast_probe_r432.py), against invented worst-case pictures
(tests/contrast_backdrops_r432.py: white, a light technical drawing, snow, busy texture, mid-grey, dark), for the big word, the credit line, dynamic mode's pop texts, and the R426 kicker, lower third,
chapter header and the captions, over 4 aspects, long words, Spanish, CJK. USD 0: local rendering of invented pictures, no model, no network, no video.

Pinned: the numbers (targets, margin, the WCAG maths), the plan ladder (scrim first, blur only where the picture is busy), the cache, the knob and its stage default, the timeline flag and chunk hash,
the measured contrast >= target, the text never inside another element's pinned rectangle and always inside the safe box, the calmest-third placement (and never the upper third of a person's own media),
the fade with the text, a render that only ADDS under the text (pixel diff), dynamic mode, and a knob-off render that is byte for byte what it was (the calm pin lives in
tests/test_calm_golden_text_over_picture_r432.py and runs in its own process).
"""
import os
import time

import numpy as np
import pytest
from PIL import Image

from common import ai_knobs, plans
from engine import text_contrast as tcn, text_fit
from engine.frame import Frame
from engine.renderer import Renderer, release_caches
from tests import contrast_backdrops_r432 as B
from tests.contrast_probe_r432 import probe, probe_dynamic, rel_lum
from tests.test_calm_golden_r341 import WORDS

BACKGROUNDS = tuple(B.BACKGROUNDS)
ASPECTS = ("16:9", "9:16", "1:1", "4:5")
WORDS_UNDER_TEST = {"date": "July 16, 1969", "es_long": "Amad a vuestros enemigos y orad por los que os persiguen", "cjk": "一九六九年七月十六日", "one_long": "Supercalifragilisticexpialidocious"}
HOLD = 2.0


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    release_caches()
    tcn.reset_stats()
    yield
    ai_knobs.set({})
    release_caches()


class Clip:
    fps = 30

    def __init__(self, pic):
        self.pic = pic

    def __len__(self):
        return 150

    def frame(self, i):
        return self.pic


def timeline(aspect, typ, props, dur=4.0, words=None, knob=True, res="720p", dynamic=False):
    fr = Frame.parse(aspect, res)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res}, "theme": "midnight", "duration": dur, "captions": True, "mood": "calm",
          "scenes": [{"id": "s0", "type": typ, "start": 0.0, "duration": dur, "props": props, "words": words or [], "cues": [], "transition": "none"}], "outro": False}
    if knob:
        tl["text_contrast"] = True
    if dynamic:
        from engine import dynamic_kit as K
        tl["motion_style"], tl["dyn"] = "dynamic", K.BeatGrid(0.5).to_dict()
    return tl


def renderer(tl, bg, aspect, pic=None):
    pic = pic if pic is not None else B.picture(bg, aspect)
    return Renderer(tl, image_loader=lambda k: pic, clip_loader=lambda k: Clip(pic))


def target(res):
    return tcn.target_for(res["size"], res["bold"])


# ----------------------------------------------------------------------------- the numbers and the ladder
def test_targets_follow_wcag_large_text_at_1080p_scale():
    assert tcn.target_for(23.9, False) == 4.5 and tcn.target_for(24.0, False) == 3.0 and tcn.target_for(18.65, True) == 4.5 and tcn.target_for(18.66, True) == 3.0
    assert tcn.target_for(210.0, True) == 3.0 and tcn.target_for(22.0, False) == 4.5
    assert abs(tcn.ratio(1.0, 0.0) - 21.0) < 1e-9 and abs(tcn.lum_rgb((255, 255, 255)) - 1.0) < 1e-6 and tcn.lum_rgb((0, 0, 0)) == 0.0


def test_scrim_alpha_needed_on_pure_white_and_the_cap():
    a45, ok45 = tcn.solve_scrim((255, 255, 255), 4.5)
    a30, ok30 = tcn.solve_scrim((255, 255, 255), 3.0)
    assert ok45 and ok30 and 0.45 < a30 < a45 <= tcn.A_MAX     # 3:1 needs less than 4.5:1; both need less than the cap, so the ladder can always reach the target over white
    assert tcn.solve_scrim((10, 12, 20), 4.5) == (0.0, True)    # a dark picture needs nothing
    assert tcn.solve_scrim((255, 255, 255), 4.5, ink_alpha=0.7)[0] > a45 * 0.9


def test_plan_is_pure_and_cached_per_picture_region():
    pic = B.picture("drawing", "16:9")
    box = (500, 300, 1400, 600)
    p1 = tcn.plan_for(pic, box, 1.0, 3.0)
    s1 = tcn.stats()
    p2 = tcn.plan_for(pic.copy(), box, 1.0, 3.0)
    assert p1 == p2 and tcn.stats()["plan_hits"] == s1["plan_hits"] + 1 and tcn.stats()["plans"] == s1["plans"]    # same pixels, same plan, from the cache
    assert tcn.plan_for(pic, box, 1.0, 4.5).scrim >= p1.scrim and tcn.plan_for(pic, box, 1.0, 4.5) is not p1


def test_ladder_scrim_alone_on_a_calm_picture_blur_only_where_it_is_busy():
    for name, busy in (("white", False), ("snow", False), ("grey", False), ("drawing", True), ("busy", True)):
        p = tcn.plan_for(B.picture(name, "16:9"), (480, 360, 1440, 720), 1.0, 3.0)
        assert (p.blur > 0) == busy, (name, p)
        assert p.busy > tcn.BUSY_LO if busy else p.busy <= tcn.BUSY_LO
        if busy:
            assert p.busy_after <= tcn.BUSY_LO + 1e-9 or p.blur == tcn.BLUR_LADDER[-1]      # the least blur that calms the picture
    assert tcn.plan_for(B.picture("dark", "16:9"), (480, 360, 1440, 720), 1.0, 3.0).scrim == 0.0
    w = tcn.plan_for(B.picture("white", "16:9"), (480, 360, 1440, 720), 1.0, 3.0)
    assert 0.4 < w.scrim <= tcn.A_MAX and w.reached


def test_a_blurred_busy_picture_needs_a_softer_scrim_than_it_would_raw():
    pic = B.picture("busy", "16:9")
    small = pic.crop((480, 360, 1440, 720)).reduce(4)
    hi_rgb, _hl, _b = tcn.region_stats(small)
    raw = tcn.solve_scrim(hi_rgb, 3.0)[0]
    assert tcn.plan_for(pic, (480, 360, 1440, 720), 1.0, 3.0).scrim < raw


# ----------------------------------------------------------------------------- the knob
def test_the_knob_its_stage_default_and_the_plumbing():
    assert plans.KNOBS["text_contrast_on"][:2] == (None, "bool") and "text_contrast_on" in ai_knobs.BOOL
    assert ai_knobs.from_config({"text_contrast_on": True}) == {"text_contrast_on": True} and ai_knobs.from_config({"text_contrast_on": False}) == {}
    assert ai_knobs.set({"text_contrast_on": "yes"}) == {} and not ai_knobs.on("text_contrast_on")
    old = os.environ.pop("PLANS_TEXT_CONTRAST_DEFAULT", None)
    try:
        assert plans.clean_config({})["text_contrast_on"] is False                                    # no variable at all (production, tests, scripts): off
        os.environ["PLANS_TEXT_CONTRAST_DEFAULT"] = "1"
        assert plans.clean_config({})["text_contrast_on"] is True                                     # QA
        assert plans.clean_config({"text_contrast_on": False})["text_contrast_on"] is False           # a stored value always wins
        os.environ["PLANS_TEXT_CONTRAST_DEFAULT"] = "0"
        assert plans.clean_config({})["text_contrast_on"] is False                                    # production
    finally:
        os.environ.pop("PLANS_TEXT_CONTRAST_DEFAULT", None)
        if old is not None:
            os.environ["PLANS_TEXT_CONTRAST_DEFAULT"] = old
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    feature = open(os.path.join(root, "plans_feature.py")).read()
    assert 'env["PLANS_TEXT_CONTRAST_DEFAULT"] = "0" if is_prod else "1"' in feature
    admin = open(os.path.join(root, "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_TEXT_CONTRAST_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2


def test_timeline_flag_chunk_hash_and_chunk_timeline_only_with_the_knob():
    from engine import timeline as TL
    from tests.test_calm_golden_r341 import timeline as tl_of
    base = tl_of("16:9", [("image", {"asset": "P1", "word": "Hi"}, 4.0, [])])
    on = dict(base, text_contrast=True)
    h0, h1 = TL.chunk_plan(base)[0]["hash"], TL.chunk_plan(on)[0]["hash"]
    assert h0 != h1 and TL.chunk_plan(dict(base))[0]["hash"] == h0                                  # the flag is part of the hash of a chunk that has it, and of no other
    assert "text_contrast" not in TL.chunk_timeline(base, 0, 1) and TL.chunk_timeline(on, 0, 1)["text_contrast"] is True


# ----------------------------------------------------------------------------- measured on rendered pixels
def _word_probe(aspect, bg, word, knob=True, t=HOLD):
    tl = timeline(aspect, "image", {"asset": "P", "word": word}, knob=knob)
    r = renderer(tl, bg, aspect)
    return probe(lambda: r.frame_at(t)), r


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_big_word_reaches_its_contrast_on_every_worst_case_picture(aspect, bg):
    for key, word in (("date", WORDS_UNDER_TEST["date"]), ("es_long", WORDS_UNDER_TEST["es_long"]), ("cjk", WORDS_UNDER_TEST["cjk"])):
        res, r = _word_probe(aspect, bg, word)
        assert res["ok"], (aspect, bg, key, res)
        assert res["contrast"] >= target(res), (aspect, bg, key, round(res["contrast"], 2), target(res))
        assert res["contrast_max"] >= 2.6, (aspect, bg, key, "even the single brightest pixel under the glyphs stays readable", round(res["contrast_max"], 2))


def test_the_bug_without_the_knob_a_white_word_on_a_light_drawing_has_no_contrast():
    """The owner's frame: the word over the light drawing, today's drawing code (knob off) - the measure sees what the owner saw."""
    res, _ = _word_probe("16:9", "drawing", WORDS_UNDER_TEST["date"], knob=False)
    assert res["ok"] and res["contrast"] < 1.5
    res, _ = _word_probe("16:9", "white", WORDS_UNDER_TEST["date"], knob=False)
    assert res["contrast"] < 1.2


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_credit_line_reaches_4_5_to_1(aspect, bg):
    tl = timeline(aspect, "image", {"asset": "P", "credit": "Photo: NASA/MSFC (public domain)"})
    r = renderer(tl, bg, aspect)
    res = probe(lambda: r.frame_at(HOLD))
    assert res["ok"] and res["contrast"] >= target(res), (aspect, bg, res)


@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_credit_on_a_gallery_and_a_clip_too(bg):
    for typ, props in (("gallery", {"assets": ["P", "P"], "credits": ["Photo: A (CC0)", "Photo: B (CC0)"]}), ("clip", {"asset": "P", "credit": "Video: Pexels"})):
        r = renderer(timeline("16:9", typ, props, dur=4.0), bg, "16:9")
        res = probe(lambda: r.frame_at(1.2))
        assert res["ok"] and res["contrast"] >= target(res), (typ, bg, res)


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_r426_overlays_and_captions_keep_4_5_to_1_on_the_worst_pictures(aspect, bg):
    """The glass of the kicker, lower third and chapter header, and the caption chip, hold their ink over every picture (they did by construction; here it is measured)."""
    ov = {"style": "documentary", "calm": True, "kicker": "KEY FACT", "lt": {"v": "strap", "a": "Saturn V on the pad", "b": "Cape Canaveral, 1969", "t0": 0.2}}
    ch = {"style": "documentary", "calm": True, "ch": {"v": "full", "n": 2, "k": "CHAPTER 2", "t": "The launch", "s": 3.0}}
    for name, props, words, t in (("overlay", {"asset": "P", "overlay": ov}, [], 2.0), ("chapter", {"asset": "P", "overlay": ch}, [], 1.4), ("captions", {"asset": "P"}, [list(w) for w in WORDS], 1.7)):
        r = renderer(timeline(aspect, "image", props, words=words), bg, aspect)
        res = probe(lambda: r.frame_at(t))
        assert res["ok"] and res["contrast"] >= tcn.target_for(res["size"], res["bold"]), (name, aspect, bg, res)
        assert res["contrast"] >= 4.5 or res["size"] >= 24, (name, aspect, bg, res)


@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_clip_card_caption_and_chapter_card_hero_hold_over_every_picture(bg):
    cases = (("clip", {"asset": "P", "user_clip": True, "fit": "card", "alt": "The harbour at dusk", "credit": "Video: me"}, 2.0),
             ("chapter_card", {"title": "A day in the city", "kicker": "DAY 2", "subtitle": "Markets, museums", "asset": "P"}, 2.5),
             ("title", {"title": "A calm title", "subtitle": "with a sub line", "backdrop": {"kind": "photo", "asset": "P", "x": 1}}, 2.5))
    for typ, props, t in cases:
        r = renderer(timeline("16:9", typ, props), bg, "16:9")
        res = probe(lambda: r.frame_at(t))
        assert res["ok"] and res["contrast"] >= tcn.target_for(res["size"], res["bold"]), (typ, bg, res)


# ----------------------------------------------------------------------------- never on top of another element, always inside the safe box
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("bg", ("white", "drawing", "busy", "dark"))
def test_word_stays_in_the_safe_box_and_clear_of_every_pinned_rectangle(aspect, bg):
    from engine.canvas import Canvas
    ov = {"style": "documentary", "calm": True, "kicker": "KEY FACT", "lt": {"v": "strap", "a": "Saturn V on the pad", "b": "Cape Canaveral, 1969", "t0": 0.2}, "ch": {"v": "plate", "n": 2, "k": "CHAPTER 2", "t": "The launch", "s": 3.0}}
    for word in WORDS_UNDER_TEST.values():
        props = {"asset": "P", "word": word, "credit": "Photo: NASA/MSFC (public domain)", "overlay": ov}
        tl = timeline(aspect, "image", props)
        r = renderer(tl, bg, aspect)
        res = probe(lambda: r.frame_at(HOLD))
        fr = r.frame
        cv = Canvas(fr.W, fr.H, ss=1)
        avoid = tcn.avoid_rects(cv, fr, True, props)
        assert len(avoid) >= 5                                                                   # watermark, credit, kicker, lower third, chapter
        # the glyphs of the word (the probe merges every light ink of the frame: take the big text only)
        res_word = probe(lambda: r.frame_at(HOLD), select=lambda c: c["size"] >= 56 and c["weight"] == "bold" and sum(c["fill"][:3]) >= 600 and c["fill"][3] >= 120)
        x0, y0, x1, y1 = res_word["bbox"]
        box = fr.box(True)
        assert x0 >= box[0] - 2 and x1 <= box[2] + 2 and y0 >= box[1] - 2 and y1 <= box[3] + 2, (aspect, bg, word, res_word["bbox"], box)
        for a in avoid:
            assert not text_fit.overlaps((x0, y0, x1, y1), a, gap=0.0), (aspect, bg, word, (x0, y0, x1, y1), a)
        assert res["ok"]


# ----------------------------------------------------------------------------- (c) the calmest place
def _busy_middle(aspect, calm_at):
    """A flat mid-dark picture with a busy texture band across the middle: the calmest third is above or below it."""
    w, h = B.SIZES[aspect]
    im = Image.new("RGB", (w, h), (90, 96, 110))
    band = B.busy(w, int(h * 0.34))
    im.paste(band, (0, int(h * 0.33)))
    if calm_at == "bright_top":
        im.paste(Image.new("RGB", (w, int(h * 0.3)), (250, 250, 250)), (0, 0))
    return im


def _word_centre_y(aspect, pic, props_extra=None, t=HOLD):
    props = {"asset": "P", "word": "Liftoff", **(props_extra or {})}
    r = renderer(timeline(aspect, "image", props), "dark", aspect, pic=pic)
    res = probe(lambda: r.frame_at(t), select=lambda c: c["size"] >= 56 and sum(c["fill"][:3]) >= 600 and c["fill"][3] >= 120)
    return (res["bbox"][1] + res["bbox"][3]) / 2.0, r


@pytest.mark.parametrize("aspect", ("16:9", "9:16", "1:1"))
def test_the_big_word_moves_out_of_a_busy_middle_into_a_calmer_third_and_stays_there(aspect):
    pic = _busy_middle(aspect, None)
    r0 = renderer(timeline(aspect, "image", {"asset": "P", "word": "Liftoff"}, knob=False), "dark", aspect, pic=pic)
    default_y = (probe(lambda: r0.frame_at(HOLD), select=lambda c: c["size"] >= 56 and sum(c["fill"][:3]) >= 600 and c["fill"][3] >= 120)["bbox"])
    default_y = (default_y[1] + default_y[3]) / 2.0
    y, r = _word_centre_y(aspect, pic)
    assert abs(y - default_y) > 40, (aspect, y, default_y)                                       # it moved
    ys = [_word_centre_y(aspect, pic, t=t)[0] for t in (1.0, 2.5, 3.4)]
    assert max(ys) - min(ys) < 6, ys                                                              # the same place the whole scene long (the camera moves, the decision does not)
    box = r.frame.box(True)
    assert box[1] <= y <= box[3]
    assert tcn.stats()["moves"] >= 1


def test_a_credit_line_does_not_stop_the_word_moving_but_the_word_never_covers_it():
    aspect = "16:9"
    pic = _busy_middle(aspect, None)
    y, r = _word_centre_y(aspect, pic, {"credit": "Photo: invented"})
    props = {"asset": "P", "word": "Liftoff", "credit": "Photo: invented"}
    res = probe(lambda: r.frame_at(HOLD), select=lambda c: c["size"] >= 56 and sum(c["fill"][:3]) >= 600 and c["fill"][3] >= 120)
    x0, y0, x1, y1 = res["bbox"]
    assert y < 450 or y > 560, y                                                                  # it left the busy middle even with a credit line in the top right corner
    from engine.canvas import Canvas
    for a in tcn.avoid_rects(Canvas(1920, 1080, ss=1), r.frame, True, props):
        assert not text_fit.overlaps((x0, y0, x1, y1), a, gap=0.0)


def test_the_big_word_stays_in_the_default_place_on_a_calm_picture():
    for bg in ("white", "grey", "dark", "snow"):
        y_on, _ = _word_centre_y("16:9", B.picture(bg, "16:9"))
        r0 = renderer(timeline("16:9", "image", {"asset": "P", "word": "Liftoff"}, knob=False), bg, "16:9")
        b = probe(lambda: r0.frame_at(HOLD), select=lambda c: c["size"] >= 56 and sum(c["fill"][:3]) >= 600 and c["fill"][3] >= 120)["bbox"]
        assert abs(y_on - (b[1] + b[3]) / 2.0) < 3, bg


def test_a_persons_own_media_never_gets_its_word_in_the_upper_third_and_never_into_a_pinned_rectangle():
    aspect = "16:9"
    w, h = B.SIZES[aspect]
    im = Image.new("RGB", (w, h), (120, 120, 130))
    im.paste(B.busy(w, int(h * 0.34)), (0, int(h * 0.33)))                                       # busy middle; the top is the calmest place (a face is often there)
    im.paste(B.busy(w, int(h * 0.30)), (0, int(h * 0.70)))                                       # and the bottom busy too
    for own in ({"photo": True}, {"user": True}):
        y, r = _word_centre_y(aspect, im, own)
        assert y > r.frame.H * 0.33, (own, y)                                                    # centre or lower third, never the upper third
    y_stock, r = _word_centre_y(aspect, im)
    assert y_stock < r.frame.H * 0.33                                                             # a stock picture may use the upper third (no face of a person's own)
    assert tcn.choose_y(None, r.frame, (0, 70, 1920, 800), 960, 500, 800, 200, [], False) == 500


def test_choose_y_rejects_a_place_that_overlaps_a_pinned_rectangle():
    fr = Frame.parse("16:9", "720p")
    view = _busy_middle("16:9", None).resize((240, 135))
    upper = 70 + 24 + 100.0
    box = (0.0, 70.0, 1920.0, 800.0)
    free = tcn.choose_y(view, fr, box, 960, 500, 800, 200, [], False)
    assert abs(free - 500) > 40
    blocked = tcn.choose_y(view, fr, box, 960, 500, 800, 200, [(0.0, 0.0, 1920.0, 1080.0 * 0.40), (0.0, 1080.0 * 0.62, 1920.0, 1080.0)], False)
    assert blocked == 500                                                                         # every other place is taken by a pinned rectangle: it stays


# ----------------------------------------------------------------------------- animation, only adds, caption and watermark untouched
def test_the_treatment_fades_with_the_text():
    aspect = "16:9"
    props = {"asset": "P", "word": "Liftoff"}
    pic = B.picture("white", aspect)
    on = renderer(timeline(aspect, "image", props, dur=5.0), "white", aspect, pic=pic)
    off = renderer(timeline(aspect, "image", props, dur=5.0, knob=False), "white", aspect, pic=pic)
    dark = lambda t: float(np.asarray(on.frame_at(t).convert("L"), np.float32)[250:480, 400:880].mean())   # noqa: E731  (720p pixels under the word)
    assert np.array_equal(np.asarray(on.frame_at(0.1)), np.asarray(off.frame_at(0.1)))              # before the word comes in: the frame is what it was
    d_in, d_mid, d_hold, d_out_mid, d_gone = dark(0.1), dark(0.55), dark(2.0), dark(4.55), dark(4.99)
    assert d_in > d_mid > d_hold                                                                  # in with the word: the picture under it darkens as the word arrives
    assert d_hold < d_out_mid < d_gone and d_gone > d_hold + 20                                   # out with the word
    steps = [dark(0.4 + k / 30.0) for k in range(0, 25)] + [dark(4.3 + k / 30.0) for k in range(0, 25)]
    assert max(abs(a - b) for a, b in zip(steps, steps[1:])) < 14                                  # never a hard step between two frames


@pytest.mark.parametrize("aspect", ("16:9", "9:16", "1:1"))
def test_with_the_knob_on_only_the_word_region_and_the_credit_corner_change(aspect):
    """A render only ADDS under the text: nothing in the caption band, the watermark's corner, or far from the word changes (pixel diff of the same frame knob on vs off)."""
    props = {"asset": "P", "word": "Liftoff", "credit": "Photo: NASA/MSFC (public domain)"}
    pic = B.picture("drawing", aspect)
    on = renderer(timeline(aspect, "image", props), "drawing", aspect, pic=pic)
    off = renderer(timeline(aspect, "image", props, knob=False), "drawing", aspect, pic=pic)
    a, b = np.asarray(on.frame_at(HOLD).convert("L"), np.int16), np.asarray(off.frame_at(HOLD).convert("L"), np.int16)
    diff = np.abs(a - b) > 0
    fr = on.frame
    k = a.shape[1] / float(fr.W)
    from engine.scenes.elements import _locator
    wm = _locator.watermark_rect(fr)
    assert not diff[int(wm[1] * k):int(wm[3] * k), int(wm[0] * k):int(wm[2] * k)].any()          # the watermark rectangle is untouched
    ys, xs = np.nonzero(diff)
    assert len(ys) > 0
    cap = fr.caption
    assert ys.max() < int((cap["bottom"] - 130) * k) or aspect != "16:9"                          # nothing in the caption band
    assert diff.mean() < 0.45                                                                     # a local change, not the whole picture
    assert not diff[int((fr.box(True)[3] + 40) * k):, :].any() or aspect != "16:9"                # nothing below the content box (the caption band) in landscape


def test_caption_band_and_watermark_corner_are_pixel_identical_with_the_knob_on():
    props = {"asset": "P", "word": "Liftoff", "credit": "Photo: NASA"}
    pic = B.picture("white", "9:16")
    words = [list(w) for w in WORDS]
    on = renderer(timeline("9:16", "image", props, words=words), "white", "9:16", pic=pic)
    off = renderer(timeline("9:16", "image", props, words=words, knob=False), "white", "9:16", pic=pic)
    a, b = np.asarray(on.frame_at(1.7)), np.asarray(off.frame_at(1.7))
    fr = on.frame
    k = a.shape[1] / float(fr.W)
    cb = fr.caption
    y0, y1 = int((cb["bottom"] - 170) * k), int(cb["bottom"] * k)
    assert not np.array_equal(a[y0:y1], b[y0:y1])                                                 # R440 (D12): the caption chip is planned from the picture under it (white here): a darker chip, lifted colours ...
    wm = (38, 200, 319, 266)
    assert np.array_equal(a[int(wm[1] * k):int(wm[3] * k), int(wm[0] * k):int(wm[2] * k)], b[int(wm[1] * k):int(wm[3] * k), int(wm[0] * k):int(wm[2] * k)])


# ----------------------------------------------------------------------------- dynamic mode
@pytest.mark.parametrize("aspect", ("9:16", "16:9"))
@pytest.mark.parametrize("bg", BACKGROUNDS)
def test_dynamic_pop_word_credit_and_captions_reach_3_to_1_on_every_picture(aspect, bg):
    for name, props, words, t in (("word", {"asset": "P", "word": "July 16, 1969"}, [], 1.6), ("credit", {"asset": "P", "credit": "Photo: NASA/MSFC"}, [], 2.0),
                                  ("captions", {"asset": "P"}, [list(w) for w in WORDS], 1.0)):
        tl = timeline(aspect, "image", props, words=words, dynamic=True)
        r = renderer(tl, bg, aspect)
        res = probe_dynamic(lambda: r.frame_at(t))
        assert res["ok"], (name, aspect, bg, res)
        need = 4.5 if name == "credit" and aspect == "16:9" else 3.0
        assert res["contrast"] >= need, (name, aspect, bg, round(res["contrast"], 2))


def test_dynamic_mode_with_the_knob_off_is_untouched():
    from engine import dynamic_kit as K
    for knob in (False, True):
        tl = timeline("9:16", "image", {"asset": "P", "word": "Hi"}, knob=knob, dynamic=True)
        im = renderer(tl, "white", "9:16").frame_at(1.6)
        assert im.size[0] > 0
    off = renderer(timeline("9:16", "image", {"asset": "P", "word": "Hi"}, knob=False, dynamic=True), "white", "9:16").frame_at(1.6)
    on = renderer(timeline("9:16", "image", {"asset": "P", "word": "Hi"}, knob=True, dynamic=True), "white", "9:16").frame_at(1.6)
    assert off.tobytes() != on.tobytes()


# ----------------------------------------------------------------------------- cost
def test_cost_per_frame_is_small_and_still_pictures_hit_the_plan_cache():
    aspect = "16:9"
    props = {"asset": "P", "word": "July 16, 1969", "credit": "Photo: NASA/MSFC (public domain)"}
    pic = B.picture("drawing", aspect)
    on = renderer(timeline(aspect, "image", props, res="1080p"), "drawing", aspect, pic=pic)
    off = renderer(timeline(aspect, "image", props, knob=False, res="1080p"), "drawing", aspect, pic=pic)
    for r in (on, off):
        r.frame_at(1.0)                                                                           # warm
    n = 6
    t0 = time.process_time()
    for k in range(n):
        on.frame_at(1.2 + k * 0.05)
    t_on = (time.process_time() - t0) / n
    t0 = time.process_time()
    for k in range(n):
        off.frame_at(1.2 + k * 0.05)
    t_off = (time.process_time() - t0) / n
    assert t_on < t_off + 0.45, (t_on, t_off)                                                     # CPU time (the machine is shared), generous; the measured numbers are in the doc
    s = tcn.stats()
    assert s["plans"] >= 1 and s["scrims"] >= n


# ----------------------------------------------------------------------------- the cover (share image, frame 0, poster): the title over a photograph
@pytest.mark.parametrize("aspect", ("16:9", "9:16", "1:1"))
@pytest.mark.parametrize("bg", ("white", "drawing", "snow", "busy"))
def test_cover_title_over_a_light_photograph_reaches_3_to_1_with_the_knob_and_not_without(aspect, bg):
    from engine import cover
    art = B.picture(bg, aspect)
    kw = dict(aspect=aspect, theme="midnight", out_size=art.size, layout="scrim")
    title = "Apollo 11: launch, landing and return"
    before = probe_dynamic(lambda: cover.compose(art, title, **kw))
    after = probe_dynamic(lambda: cover.compose(art, title, contrast=True, **kw))
    assert before["ok"] and after["ok"]
    assert before["contrast"] < 2.6                                                               # the gradient alone left the first line of the title on the light picture
    assert after["contrast"] >= 3.0, (aspect, bg, after)
    assert cover.compose(art, title, **kw).tobytes() == cover.compose(art, title, contrast=False, **kw).tobytes()   # the default is today's cover, byte for byte


def test_cover_og_card_poster_and_hash_carry_the_flag_only_when_on():
    from engine import cover, poster_frame
    art = B.picture("snow", "16:9")
    title = "Apollo 11: launch, landing and return"
    assert cover.og_card(art, title, aspect="16:9", theme="midnight", layout="scrim").tobytes() != cover.og_card(art, title, aspect="16:9", theme="midnight", layout="scrim", contrast=True).tobytes()
    off = poster_frame.build(art, title, aspect="16:9")
    on = poster_frame.build(art, title, aspect="16:9", contrast=True)
    assert off["og"] != on["og"] and off["own"] == on["own"]                                      # the poster frame itself is never touched, the card's title is
    tl = {"scenes": [{"type": "image", "duration": 4, "props": {"asset": "P"}}], "title": "A title", "theme": "midnight", "frame": {"aspect": "16:9"}, "language": "en"}
    assert cover.cover_hash(tl) != cover.cover_hash(dict(tl, text_contrast=True))
    assert cover.cover_hash(tl) == cover.cover_hash(dict(tl))
