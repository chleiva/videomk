"""R459: a creator's own photo (and clip) is shown WHOLE at its own shape; it fills the frame only when it has the frame's shape (owner rule "never crop", 1 Dec 2026).

Before: `draw_image` and `draw_gallery` showed a photo whole in a landscape frame only when it was narrower than 1.3 (a 4:3 photo is 1.333: it lost a quarter of its height, heads first), and in the
tall shapes a crop of up to 28 % was accepted; the camera move of a "whole" photo (zoom to 1.14) also pushed its edges a few percent out of the frame; an own clip filled the frame with up to 35 % cut off.

Deterministic: geometry, and local stills of one scene drawn by the real renderer on synthetic pictures (a coloured border marks the photo's edges). No model, no network, USD 0.00.
"""
import numpy as np
import pytest
from PIL import Image, ImageDraw

from common import vidup
from engine import recording_render
from engine.frame import Frame
from engine.scenes import viz_scenes as vz
from tests.element_utils import render

SHAPES = ("16:9", "9:16", "1:1", "4:5")
PHOTOS = {"4:3": (1600, 1200), "3:4": (1200, 1600), "16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1400, 1400), "3:2": (1800, 1200), "pano": (3000, 1000)}
BORDER, INK = 40, (255, 0, 255)   # a magenta border on every edge of the test photo: if an edge is cropped, its border is not in the frame


def photo(size):
    im = Image.new("RGB", size, (40, 160, 90))
    d = ImageDraw.Draw(im)
    w, h = size
    for box in ((0, 0, w, BORDER), (0, h - BORDER, w, h), (0, 0, BORDER, h), (w - BORDER, 0, w, h)):
        d.rectangle(box, fill=INK)
    return im


def magenta(im):
    a = np.asarray(im.convert("RGB"), np.int16)
    return (a[:, :, 0] > 50) & (a[:, :, 2] > 50) & (a[:, :, 0] > 3 * a[:, :, 1] + 20) & (a[:, :, 2] > 3 * a[:, :, 1] + 20)   # magenta, also under the dark caption scrim at the bottom of the frame (an overlay, not a crop)


def edges_seen(im):
    """Which of the four borders of the test photo are in the frame: rows / columns that are mostly magenta, in the top, bottom, left and right halves."""
    m = magenta(im)
    rows, cols = m.mean(axis=1), m.mean(axis=0)
    h, w = m.shape
    return {"top": bool((rows[: h // 2] > 0.25).any()), "bottom": bool((rows[h // 2:] > 0.25).any()), "left": bool((cols[: w // 2] > 0.25).any()), "right": bool((cols[w // 2:] > 0.25).any())}


# ============================================================================= 1. the rule, as geometry
@pytest.mark.parametrize("aspect", SHAPES)
@pytest.mark.parametrize("name", sorted(PHOTOS))
def test_a_photo_is_whole_unless_it_has_the_frames_shape_and_is_never_drawn_past_the_frame(aspect, name):
    fr = Frame.parse(aspect, "1080p")
    sw, sh = PHOTOS[name]
    same = abs((sw / sh) / (fr.width / fr.height) - 1) <= 0.03
    for z in (1.0, 1.03, 1.06, 1.14):
        v = vz.user_photo_view(sw, sh, fr.width, fr.height, z)
        x, y, w, h = v["rect"]
        assert v["mode"] == ("fill" if same else "whole")
        assert x >= 0 and y >= 0 and x + w <= fr.width and y + h <= fr.height                      # never larger than the frame
        if not same:
            assert v["lost"] == 0.0 and abs(w / h - sw / sh) < 0.01                                  # its own shape, nothing off screen, at every zoom of the camera move
        else:
            assert v["lost"] <= 0.03                                                                 # a photo of the frame's shape: only the slight push-in (3 % of a side at most)


def test_the_four_by_three_photo_in_a_landscape_video_is_no_longer_cropped():
    fr = Frame.parse("16:9", "1080p")
    old_crop_share = 1 - (1600 / (16 / 9)) / 1200            # what filling 16:9 with a 4:3 photo cut off its height: a quarter
    assert round(old_crop_share, 2) == 0.25
    assert not vz._user_photo_fits(photo((1600, 1200)), fr, fr.width, fr.height)
    assert vz.user_photo_view(1600, 1200, fr.width, fr.height, 1.14) == {"mode": "whole", "lost": 0.0, "rect": ((1920 - 1440) // 2, 0, 1440, 1080)}   # at the end of the camera move it exactly fills the height, never more


def test_the_scale_of_a_whole_picture_grows_with_the_camera_move_and_stops_at_the_frame():
    assert vz._contained_scale(1600, 1200, 1920, 1080, 1.0) == pytest.approx(0.94 * 1080 / 1200)   # at rest: 94 % of the height (as before)
    assert vz._contained_scale(1600, 1200, 1920, 1080, 1.14) == pytest.approx(1080 / 1200)         # it was 0.94 * 1.14 = 107 % of the height: 3.5 % cut off top and bottom
    assert vz._contained_scale(1200, 1600, 1920, 1080, 1.06) == pytest.approx(0.94 * 1.06 * 1080 / 1600)


# ============================================================================= 2. the real renderer, one still per case
@pytest.mark.parametrize("aspect", SHAPES)
@pytest.mark.parametrize("name", ["4:3", "3:4", "3:2"])
@pytest.mark.parametrize("lt", [0.0, 7.9])
def test_an_image_scene_shows_all_four_edges_of_the_persons_photo(aspect, name, lt):
    src = photo(PHOTOS[name])
    im = render("image", {"asset": "p.jpg", "photo": "P1", "alt": "", "ken_burns": "in"}, lt, 8.0, image_loader=lambda key: src, aspect=aspect)
    assert edges_seen(im) == {"top": True, "bottom": True, "left": True, "right": True}


@pytest.mark.parametrize("aspect", SHAPES)
def test_a_gallery_of_the_persons_photos_shows_each_one_whole(aspect):
    srcs = {"a.jpg": photo(PHOTOS["4:3"]), "b.jpg": photo(PHOTOS["3:4"])}
    props = {"assets": ["a.jpg", "b.jpg"], "credits": ["", ""], "alt": "", "user": True}
    for lt in (0.5, 3.5, 4.6, 7.9):
        im = render("gallery", props, lt, 8.0, image_loader=lambda key: srcs[key], aspect=aspect)
        assert edges_seen(im) == {"top": True, "bottom": True, "left": True, "right": True}, (aspect, lt)


def test_a_stock_photograph_still_fills_the_frame_with_its_camera_move():
    """Only the person's OWN pictures are protected: a stock photograph (no `photo` id) keeps the full-frame crop and the 1.14 push-in it always had."""
    src = photo(PHOTOS["4:3"])
    im = render("image", {"asset": "s.jpg", "alt": "", "ken_burns": "in"}, 7.9, 8.0, image_loader=lambda key: src, aspect="16:9")
    seen = edges_seen(im)
    assert not seen["top"] and not seen["bottom"]


def test_a_photo_of_the_frames_shape_fills_the_frame_centred_with_a_slight_push_in_only():
    src = photo(PHOTOS["16:9"])
    first = render("image", {"asset": "p.jpg", "photo": "P1", "alt": "", "ken_burns": "in"}, 0.0, 8.0, image_loader=lambda key: src, aspect="16:9")
    last = render("image", {"asset": "p.jpg", "photo": "P1", "alt": "", "ken_burns": "in"}, 7.9, 8.0, image_loader=lambda key: src, aspect="16:9")
    assert edges_seen(first) == {"top": True, "bottom": True, "left": True, "right": True}
    m = magenta(last)
    assert m[: m.shape[0] // 2].any() and m[:, : m.shape[1] // 2].any()        # after the 3 % push-in most of the 40 px border is still there on every side (a 14 % push-in removed it all)
    assert vz.USER_ZOOM <= 1.03 and vz.USER_WHOLE_TOL <= 0.03


def test_no_focus_point_is_computed_for_the_persons_own_photo(monkeypatch):
    """No saliency (or face) re-framing of the person's picture, in any shape."""
    called = []
    monkeypatch.setattr(vz, "focus_point", lambda src: (called.append(1), (0.5, 0.45))[1])
    for aspect in SHAPES:
        for name in ("9:16", "4:3", "1:1"):
            src = photo(PHOTOS[name])
            render("image", {"asset": "p.jpg", "photo": "P1", "alt": "", "ken_burns": "in"}, 2.0, 8.0, image_loader=lambda key: src, aspect=aspect)
    assert called == []


# ============================================================================= 3. the same rule for the person's own video
@pytest.mark.parametrize("aspect", SHAPES)
def test_an_own_clip_fills_the_frame_only_when_it_has_the_frames_shape(aspect):
    fr = Frame.parse(aspect, "1080p")
    for cw, ch in ((1440, 1080), (1920, 1080), (1080, 1920), (1080, 1080), (1080, 1350), (1620, 1080)):
        r = vidup.placement_rule(cw, ch, aspect, "1080p")
        same = abs((cw / ch) / (fr.width / fr.height) - 1) <= 0.03
        assert (r["fit"] == "fill") == same, (aspect, cw, ch, r)
        assert vidup.settle_fit("fill", cw, ch, aspect, "1080p") == r["fit"]            # the planner cannot ask for a crop the rule refuses
        assert (recording_render.placement(cw, ch, fr.width, fr.height) == "fill") == same
    assert vidup.MAX_CROP_LOSS <= 0.03 and recording_render.MAX_CROP_LOSS <= 0.03


def test_a_crop_the_person_asked_for_is_still_made():
    """The typed edit intent `framing: "fill"` (a landscape recording cropped into a 9:16 video) is the person's own choice: unchanged."""
    assert recording_render.framing_for("fill", 1920, 1080, 1080, 1920) == "fill"
    assert recording_render.framing_for(None, 1920, 1080, 1080, 1920) == "fit"
    assert recording_render.framing_for(None, 1440, 1080, 1920, 1080) == "fit"          # a 4:3 recording in a 16:9 video: whole (it was cropped by a quarter)
