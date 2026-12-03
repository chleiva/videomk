"""R417: the recording-split layout is ANCHORED to the frame (owner feedback 3 Dec 2026): the speaker's recording is flush with the frame's bottom edge (and its outer side edge), runs the frame's whole height
when its own shape allows (portrait and square), is never cropped and has no floating card, no shadow, no band under it; the captions OVERLAY the picture in the lower third and reserve no space; a cut-out torso
reaches the bottom edge; the board takes all the rest. Everything here is local: an INVENTED clip (no person), the engine's own render of one chunk in draft size, no model, no network, USD 0.

Plain (non-split) recordings are pinned by perceptual hashes taken BEFORE the change (tests/fixtures/split_flush_r417/golden.json, "plain"): they must not move. The split stills moved on purpose ("split_before" is
what they were, "split" is what they are now); the checks on them are GEOMETRY (pixel bboxes in the render), with a tolerant perceptual hash as a second net, never an exact hash (the encoder differs between machines).
"""
import json
import os

import numpy as np
import pytest

from tests import split_stills_r417 as S
from engine import recording_split as rs

HERE = os.path.dirname(__file__)
GOLD = json.load(open(os.path.join(HERE, "fixtures", "split_flush_r417", "golden.json")))
TOL = 14   # bits of 256 (16 x 16 difference hash): a different encoder moves a few, a moved panel or caption moves dozens
PLAIN = {"plain_9x16": dict(aspect="9:16", src=(1080, 1920)), "plain_16x9": dict(aspect="16:9", src=(1920, 1080)), "plain_1x1": dict(aspect="1:1", src=(1080, 1080))}
SPLIT = {"split_16x9_src9x16": dict(aspect="16:9", src=(1080, 1920), layout="split_right"),
         "split_16x9_src1x1": dict(aspect="16:9", src=(1080, 1080), layout="split_left"),
         "split_16x9_src16x9": dict(aspect="16:9", src=(1920, 1080), layout="split_left")}


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    return str(tmp_path_factory.mktemp("flush"))


@pytest.fixture(scope="module")
def stills(work):
    cache = {}

    def get(name, **kw):
        key = (name, tuple(sorted((k, str(v)) for k, v in kw.items())))
        if key not in cache:
            cache[key] = S.still(work, **kw)
        return cache[key]
    return get


@pytest.mark.parametrize("name", list(PLAIN))
def test_plain_recordings_do_not_move(stills, name):
    im = stills(name, **PLAIN[name])
    assert S.hamming(S.dhash(im), int(GOLD["plain"][name], 16)) <= TOL, name   # the golden was taken before R417; the plain recording, its captions and its crop are untouched


@pytest.mark.parametrize("name", list(SPLIT))
def test_split_stills_match_the_new_golden_within_tolerance_and_moved_from_the_old_one(stills, name):
    im = stills(name, **SPLIT[name])
    h = S.dhash(im)
    assert S.hamming(h, int(GOLD["split"][name], 16)) <= TOL
    assert S.hamming(h, int(GOLD["split_before"][name], 16)) > TOL, "the recording-split picture must differ from the floating-card one"


def _panel_box(im):
    """The bbox (x0, y0, x1, y1), exclusive ends, of the clip's red frame line in the render = the recording panel's edges."""
    m = S.is_red(im)
    ys, xs = np.nonzero(m)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


@pytest.mark.parametrize("name,side,aspect", [("split_16x9_src9x16", "right", 9 / 16), ("split_16x9_src1x1", "left", 1.0), ("split_16x9_src16x9", "left", 16 / 9)])
def test_the_recording_panel_is_flush_with_the_bottom_edge_and_full_height_when_its_shape_allows(stills, name, side, aspect):
    im = stills(name, **SPLIT[name])
    H, W = im.shape[:2]
    x0, y0, x1, y1 = _panel_box(im)
    assert y1 >= H - 2, "the panel's bottom edge is the frame's bottom edge (no reserved band under it; the picture's own frame line may be a pixel thin after scaling)"
    if aspect <= 1.0:
        assert y0 <= 1, "a portrait or square recording runs the frame's whole height"
        assert abs((x1 - x0) / H - aspect) < 0.02
    else:
        assert y0 > 0.3 * H and abs((x1 - x0) / (y1 - y0) - aspect) < 0.03   # a wide recording keeps its own shape, on the bottom edge
    assert (x0 <= 1) if side == "left" else (x1 >= W - 1)              # and its outer side edge is the frame's
    pw = x1 - x0
    gap_x = slice(x1, x1 + 6) if side == "left" else slice(x0 - 6, x0)
    assert not S.is_red(im[:, gap_x]).any()
    bottom_row = im[H - 1, x0:x1].astype(int)
    paper = np.array(rs.LOOKS["paper"]["bg_bottom"])
    assert float(np.abs(bottom_row - paper).max(axis=1).mean()) > 12, "no background row under the picture"
    assert pw > 0.3 * W * (0.6 if aspect <= 1.0 else 1.0)


@pytest.mark.parametrize("name", list(SPLIT))
def test_the_captions_overlay_the_picture_in_the_lower_third_and_change_nothing_else(stills, name):
    kw = SPLIT[name]
    with_c, without = stills(name, **kw), stills(name + "_nocap", **{**kw, "captions": None})
    H, W = with_c.shape[:2]
    x0, y0, x1, y1 = _panel_box(without)
    diff = (np.abs(with_c.astype(int) - without.astype(int)).max(axis=2) > 24)
    ys, xs = np.nonzero(diff)
    assert len(ys) > 200, "the caption is drawn"
    cx0, cy0, cx1, cy1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    assert x0 <= cx0 and cx1 <= x1 and y0 <= cy0 and cy1 <= y1, "the caption box is inside the picture region: it overlays the recording"
    assert cy0 >= H * 2 / 3 and cy1 <= H - 0.03 * H, "lower third, inside the safe margin"
    assert cy1 - cy0 <= 0.2 * H and (cx1 - cx0) <= (x1 - x0)
    rows_off = ~diff.any(axis=1)
    assert rows_off[:int(H * 0.6)].all(), "nothing above the lower third changed: the board, the headline and the picture keep their place"
    # the picture is the same with and without captions (no layout space was reserved): the panel's box does not move
    assert _panel_box(with_c) == (x0, y0, x1, y1)


def test_with_the_cutout_on_the_torso_reaches_the_bottom_edge_and_with_it_off_the_full_rectangle_does(stills):
    kw = dict(aspect="16:9", src=(1080, 1920), layout="split_right", kind="green", captions=None)
    cut = stills("cut", cutout="key", **kw)
    H, W = cut.shape[:2]
    pw = int(round(H * 9 / 16))
    px = W - pw
    shirt = cut[H - 3, px + int(pw * 0.35):px + int(pw * 0.65)].astype(int)
    assert shirt.mean() > 170, "the cut-out torso is flush with the bottom edge: the shirt is still there 3 px (draft) above the last row (the matte tapers over its very last pixel row)"
    assert cut[H - 3, px + 2:px + int(pw * 0.1)].astype(int).mean() < 60, "beside the shoulders the ground (black) shows: only the person is cut out"
    assert cut[0, px + int(pw * 0.4):px + int(pw * 0.6)].astype(int).mean() < 80, "the top of the frame beside the head is ground, not a card"
    plain = stills("nocut", **kw)
    corner = slice(px + 2, px + int(pw * 0.1))
    assert plain[H - 3, px + int(pw * 0.35):px + int(pw * 0.65)].astype(int).mean() > 220          # the whole rectangular video reaches the bottom: the white shirt is on the last rows
    for row in (H - 3, 2):                                                                          # ... and its backdrop is on the bottom and top rows beside the shoulders: a picture, not a paper or black band
        c = plain[row, corner].astype(int)
        assert c[:, 1].mean() > 150 and c[:, 0].mean() < 80, row


def test_the_sketchboard_gets_the_width_the_flush_panel_leaves_and_the_extra_height_is_the_frames_not_a_band():
    for a, share in ((9 / 16, 0.3167), (1.0, 0.5625), (16 / 9, 0.52)):
        g = rs.geometry("left", True, "paper", a)
        pn, bd = g["panel"], g["board"]
        assert pn["y"] + pn["h"] == 1080 and abs(pn["w"] / 1920 - share) < 0.01
        assert bd["x"] == pn["w"] + rs.SPLIT_GAP and bd["x"] + bd["w"] == 1920 - rs.BOARD_EDGE   # all the rest of the width
        assert bd["y"] + bd["h"] <= 1080 - 30 and bd["h"] >= 860
    # the captions' own column is the panel's, and they reserve nothing: the geometry does not depend on whether there are any
    a, b = rs.geometry("right", True, "paper", 9 / 16), rs.geometry("right", False, "paper", 9 / 16)
    assert a["panel"] == b["panel"] and a["board"] == b["board"] and a["captions"]["overlay"] is True and b["captions"] is None


def test_the_graph_lays_the_caption_band_over_the_panel_and_anchors_the_breathing_card_to_the_edges():
    props = {"src_start": 0.0, "frames": 30, "fit": "fill"}
    tags = {"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"}
    crop = {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    g = rs.segment_graph(props, crop, (0, 0, 608, 1080), seconds=2.0, fade_at=None, tags=tags, anim=rs.PanelAnim(), t0=1.0, anchor="left", caps=(1920, 1080, 900, 132))
    assert g.index("[ov][capband]overlay=x=0:y=900") > g.index("[base][pan]overlay"), "the captions come after (above) the panel"
    assert "crop=1920:132:0:1080" in g and "crop=1920:132:0:1212" in g and "alphamerge[capband]" in g
    assert "y='1080-overlay_h'" in g and "x=0:" in g.split("[base][pan]overlay=")[1].split(":")[0] + ":"   # the breathing card keeps its bottom and outer side on the frame's edges
    right = rs.segment_graph(props, crop, (1312, 0, 608, 1080), seconds=2.0, fade_at=None, tags=tags, anim=rs.PanelAnim(), anchor="right")
    assert "x='1920-overlay_w'" in right
    plain = rs.segment_graph(props, crop, (0, 0, 608, 1080), seconds=2.0, fade_at=None, tags=tags)
    assert "capband" not in plain and "split=3" not in plain   # no captions: the graph is the one it was
