"""R408 (owner, 3 Dec 2026): the VideoMK watermark with its NAME is on every video of every free and every unlimited / test account, exactly as it was for free accounts originally
(`watermark_store.FORCED_SPEC`: the lockup = the mark and the word, for the whole video, plus the closing card), and the original placement (watermark_spec.layout, unchanged since 28 Nov,
commit 06842e02) is pinned by golden stills so no later change can alter it silently.

Why the owner's QA video had no mark: its account has an admin-written Max plan and no `unlimited` flag, so it was neither forced (a paid plan may remove the mark) nor a test account (the
default for those); with nothing chosen the answer was `none`, and a chosen 'videomk' without a style drew the icon only (`style` defaults to 'mark' for a plan that may choose).
"""
import os

import pytest

from common import watermark_store as store
from engine import watermark as wm_mod, watermark_spec as ws
from engine.frame import ASPECTS, Frame
from tests.test_hardening import launcher  # noqa: F401  (the fixture)
from tests.test_plans import OTHER, USER, give_plan, launch, plans_on, started  # noqa: F401

FORCED = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}


def test_an_admin_written_max_carries_the_original_lockup_always(launcher, plans_on):
    give_plan(OTHER, "max")                                                  # source 'admin': how the owner's QA account has all rights
    wr = store.rights(OTHER)
    assert wr["plan"] == "max" and wr["forced"] and wr["test"]
    for extra in ({}, {"watermark": {"mode": "none"}}, {"watermark": {"mode": "videomk", "style": "mark"}}):
        assert launch(launcher, user=OTHER, target_minutes=1, platform=None, **extra)["statusCode"] == 202
        assert started(launcher)["watermark"] == FORCED


def test_a_paying_max_and_production_keep_the_paid_rule(launcher, plans_on, monkeypatch):
    give_plan(USER, "max", source="web")                                     # a paying Max may remove the mark: unchanged
    assert not store.rights(USER)["forced"]
    assert launch(launcher, target_minutes=1)["statusCode"] == 202 and "watermark" not in started(launcher)
    give_plan(OTHER, "max")
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "0")                      # production never treats an admin-written plan as a test account
    assert not store.rights(OTHER)["forced"] and not store.rights(OTHER)["test"]


# ----------------------------------------------------------------------------- golden: the original placement and artwork
GOLDEN_RECTS = {   # design units (x0, y0, x1, y1) of the FORCED lockup at 1080p, with captions: identical to the layout of commit 06842e02 (verified)
    "16:9": (1618, 993, 1898, 1058), "9:16": (38, 200, 319, 266), "1:1": (38, 38, 319, 104), "4:5": (38, 38, 319, 104),
}


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_forced_lockup_sits_where_it_always_sat(aspect):
    fr = Frame.parse(aspect, "1080p")
    lay = ws.layout(ws.parse(FORCED, strict=False), fr, None, True)
    assert tuple(round(v) for v in lay["rect"]) == GOLDEN_RECTS[aspect] and lay["scale"] == 1.0 and not lay.get("overlaps")


@pytest.mark.parametrize("aspect", ASPECTS)
def test_no_text_of_a_clip_scene_touches_the_original_lockup_place(aspect):
    """The other text adapts to the watermark, never the reverse: the credit line, the headline word and the caption text keep clear of the forced lockup's rectangle."""
    from PIL import Image
    from engine import text_fit as tf
    from engine.canvas import Canvas
    from engine.scenes import SCENES
    from engine.scenes.base import SceneCtx
    from engine.scenes.captions import draw_captions
    from engine.theme import THEMES
    from tests import text_fit_probe as probe

    class Clip:
        fps = 30
        im = Image.new("RGB", (640, 360), (100, 100, 100))

        def __len__(self):
            return 300

        def frame(self, i):
            return self.im
    fr = Frame.parse(aspect, "1080p")
    ctx = SceneCtx(frame=fr, captions=True, resolve_clip=lambda k: Clip(), language="es")
    rect = ws.layout(ws.parse(FORCED, strict=False), fr, None, True)["rect"]
    for credit in ("Video: Matthias_Groeneveld / Pixabay", "Photo: " + "snap wander " * 12 + "/ Unsplash"):
        cv = Canvas(fr.W, fr.H, ss=1)
        words = [(w, 2.5 + 0.1 * i, 2.6 + 0.1 * i) for i, w in enumerate("y sigue siendo de dos mil años".split())]
        with probe.recording() as rec:
            SCENES["clip"][0](cv, {"asset": "a", "word": "Amad a vuestros enemigos", "credit": credit}, 3.0, 8.0, THEMES["midnight"], ctx)
            draw_captions(cv, THEMES["midnight"], words, 3.0, fr)
        for s, l, t, r, b, size in rec["text"]:
            assert not tf.overlaps((l, t, r, b), rect), f"'{s[:25]}' touches the watermark place {rect} in {aspect}: {(round(l), round(t), round(r), round(b))}"


def _still(aspect: str):
    """A 1080p-short-side still of a flat mid-grey frame with the white layer of the forced lockup composited at its place, reduced to 1/4 size."""
    from PIL import Image
    fr = Frame.parse(aspect, "1080p")
    size = (fr.width, fr.height)
    art = wm_mod.build(FORCED, fr, size, True, None)
    base = Image.new("RGBA", size, (90, 90, 90, 255))
    base.alpha_composite(art.layer, (art.pos[0], art.pos[1]))
    return base.convert("L").resize((size[0] // 4, size[1] // 4), Image.BOX)


GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "watermark_golden")


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_forced_lockup_still_matches_the_golden_picture(aspect):
    from PIL import Image, ImageChops, ImageStat
    path = os.path.join(GOLDEN_DIR, f"lockup_{aspect.replace(':', 'x')}.png")
    if os.environ.get("UPDATE_WATERMARK_GOLDEN") == "1":   # only ever run by hand when the owner asks for a change of the mark
        os.makedirs(GOLDEN_DIR, exist_ok=True)
        _still(aspect).save(path)
    golden = Image.open(path).convert("L")
    got = _still(aspect)
    assert got.size == golden.size
    diff = ImageStat.Stat(ImageChops.difference(got, golden))
    assert diff.mean[0] < 0.25 and diff.extrema[0][1] < 40, f"the watermark artwork or its place changed in {aspect}: mean {diff.mean[0]:.3f}"
