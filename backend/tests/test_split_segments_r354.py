"""R354: the typed segments of a split video (panel size, INSERT, HOLD), validated and clamped, rendered by the ordinary chunk renderer, and the proofs of the new panel and board geometry on a local ffmpeg render
of the invented vertical test clip (no model, no AWS). Pure parts first, then the render."""
import copy
import os

import numpy as np
import pytest

from engine import media
from engine import recording_plan as rp
from engine import recording_render as rr
from engine import recording_split as rs
from tests.test_recording_split_r337 import CLIP, FF, REC, _ff, _gray, _pcm, _png, _timeline, ask_ok, needs_clip, plan_of, rec

HERE = os.path.dirname(__file__)
BOARD = {"items": [{"id": "h", "write": "Una pausa", "zone": "top", "size": "l", "say": "una", "align": "center"}, {"id": "k1", "write": "Harina", "zone": "left", "size": "l", "say": "harina"},
                   {"id": "k2", "write": "Agua", "zone": "right", "size": "l", "say": "agua"}], "cues": [0.2, 0.8, 1.4], "first_at": 0.3}


def test_inserts_are_clamped_sorted_and_never_overlap():
    raw = [{"t0": 20, "t1": 40, "kind": "board", "props": BOARD},                       # too long: clamped to 10 s
           {"t0": 3, "t1": 3.4, "kind": "board", "props": BOARD},                        # too short: stretched to 1 s
           {"t0": 3.5, "t1": 6, "kind": "board", "props": BOARD},                        # starts inside the one before (needs a 0.5 s gap): dropped
           {"t0": 8, "t1": 9, "kind": "picture", "props": BOARD},                        # a picture is the R333 layer: not an insert here
           {"t0": 9, "t1": 10, "kind": "board", "props": {"items": []}},                 # nothing to show: dropped
           {"t0": "x", "t1": 4, "kind": "board", "props": BOARD}, "junk"]
    got = rs.clean_inserts(raw, 60.0)
    assert [(g["t0"], g["t1"]) for g in got] == [(3.0, 4.0), (20.0, 30.0)]
    assert rs.clean_inserts(raw, 25.0)[-1]["t1"] == 24.0                                # never in the last second
    assert rs.clean_inserts("x", 60.0) == [] and len(rs.clean_inserts([{"t0": 5 * i, "t1": 5 * i + 2, "kind": "board", "props": BOARD} for i in range(9)], 100.0)) == rs.MAX_INSERTS


def test_holds_are_clamped_and_apply_segments_validates_the_plan():
    assert rs.clean_holds([{"t0": 2, "t1": 30, "what": "board"}, {"t0": 5, "t1": 8, "what": "board"}, {"t0": 40, "t1": 41, "what": "video"}], 60.0) == [{"t0": 2.0, "t1": 12.0, "what": "board"}]
    p, _ = plan_of(duration=40)
    got = rs.apply_segments(p, inserts=[{"t0": 12, "t1": 15, "kind": "board", "props": BOARD}], holds=[{"t0": 5, "t1": 8, "what": "board"}], panel_scale=0.7)
    assert got == {"inserts": 1, "holds": 1, "panel_scale": 0.7} and rp.validate(p) == []
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["inserts"][0]["t1"] = 90
    bad["layers"]["split"]["panel_scale"] = 3
    bad["layers"]["split"]["holds"] = [{"t0": 1, "t1": 1.2, "what": "board"}]
    errs = rs.validate(bad)
    assert any("inserts" in e for e in errs) and any("panel_scale" in e for e in errs) and any("holds" in e for e in errs)
    assert rs.apply_segments({"layers": {}}, inserts=[]) == {}                           # a plan without a split is untouched


def test_the_directors_board_cutaways_become_board_inserts_and_pictures_are_left_to_r333():
    r = rec(40)
    rows = [[float(w[0]), float(w[1]), str(w[2]), "S1"] for w in r["words"]]
    rows = [{"t0": w[0], "t1": w[1], "text": w[2]} for w in rows]
    ins = rs.inserts_from_cutaways([{"t0": 6.0, "t1": 11.0, "kind": "board", "subject": "masa"}, {"t0": 20.0, "t1": 23.0, "kind": "picture", "subject": "horno"}], rows, "es")
    assert len(ins) == 1 and ins[0]["t0"] == 6.0 and ins[0]["props"]["items"] and rs.clean_inserts(ins, 40.0) == ins


def test_the_insert_weight_is_a_quarter_second_crossfade_and_the_panel_is_its_complement():
    x = {"t0": 4.0, "t1": 7.0}
    assert [rs.insert_weight(x, t) for t in (3.9, 4.0, 4.125, 4.25, 5.5, 6.75, 6.875, 7.0, 7.1)] == [0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 0.5, 0.0, 0.0]
    e = rs.panel_factor_expr([x], 10.0)
    assert "T+10.000000" in e and "0.25" in e and e.startswith("(1-")
    g = rs.segment_graph({"src_start": 0, "frames": 60, "fit": "fill"}, {"mode": "fill", "x": 0, "y": 0, "w": 1, "h": 1}, (56, 36, 568, 1008), seconds=2.0, fade_at=None,
                         tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"}, inserts=[x], t0=3.0)
    assert "blend=all_expr='A*B/255'" in g and "geq=lum=" in g and g.endswith("[v]")


def test_only_the_chunks_an_insert_touches_change_their_hash():
    p, _ = plan_of(duration=40)
    base = rr.chunk_plan(_timeline(p))
    q = copy.deepcopy(p)
    rs.apply_segments(q, inserts=[{"t0": 20, "t1": 24, "kind": "board", "props": BOARD}])
    new = rr.chunk_plan(_timeline(q))
    changed = [i for i, (a, b) in enumerate(zip(base, new)) if a["hash"] != b["hash"]]
    assert changed and len(changed) < len(base)
    tl = _timeline(q)
    for i in changed:
        c = new[i]
        assert tl["scenes"][c["lo"]]["start"] < 24.0 + 0.1 and tl["scenes"][c["hi"] - 1]["start"] + tl["scenes"][c["hi"] - 1]["duration"] > 20.0 - 0.1
    sc = copy.deepcopy(p)
    rs.apply_segments(sc, panel_scale=0.6)
    assert all(a["hash"] != b["hash"] for a, b in zip(base, rr.chunk_plan(_timeline(sc))))   # a smaller panel is another picture in every chunk


# ================================================================================================ the local render (the invented vertical clip): whole panel, the board gets the rest, an insert, a hold
SECONDS = 12.0


def _render(tmp_path_factory, name, mutate=None):
    os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
    work = tmp_path_factory.mktemp(name)
    r = rec(SECONDS)
    p, _ = rp.build_many([r], captions=None, layout="split_left", board_ask=ask_ok)
    if mutate:
        mutate(p)
    tl = _timeline(p)
    segs = []
    for c in rr.chunk_plan(tl):
        ct = rr.chunk_timeline(tl, c["lo"], c["hi"])
        out = str(work / f"s{c['k']}.ts")
        rr.render_chunk(ct, 0, c["frames"], out, source=CLIP)
        segs.append(out)
    audio = str(work / "a.m4a")
    rr.make_audio(tl, audio, source_of=lambda s: CLIP)
    final = str(work / "final.mp4")
    media.mux_final(segs, audio, final, fps=30)
    return {"plan": p, "tl": tl, "final": final, "audio": audio}


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    if not os.path.exists(CLIP):
        pytest.skip("the invented test clip is not on this machine")
    return _render(tmp_path_factory, "plain")


@pytest.fixture(scope="module")
def segmented(tmp_path_factory, plain):
    return _render(tmp_path_factory, "seg", lambda p: rs.apply_segments(p, inserts=[{"t0": 4.0, "t1": 6.0, "kind": "board", "props": BOARD}], holds=[{"t0": 8.0, "t1": 10.0, "what": "board"}]))


@needs_clip
def test_the_panel_shows_the_whole_source_frame_all_four_edges_and_the_board_gets_the_rest(plain):
    g = plain["tl"]["split"]["geo"]
    pn, bd = g["panel"], g["board"]
    assert (pn["w"], pn["h"]) == (608, 1080) and bd["x"] == pn["x"] + pn["w"] + rs.SPLIT_GAP and bd["x"] + bd["w"] == 1920 - rs.BOARD_EDGE and bd["w"] == 1240
    for t in (2.0, 7.5):
        got = _gray(plain["final"], t, f"crop={pn['w']}:{pn['h']}:{pn['x']}:{pn['y']}")
        ref = _gray(CLIP, t, f"scale={pn['w']}:{pn['h']}:flags=lanczos")
        inner = lambda a: a.reshape(pn["h"], pn["w"])[40:-300, 40:-40]   # noqa: E731 - inside the frame edges and above the caption band (the captions overlay the lower third)
        assert float(np.abs(inner(got) - inner(ref)).mean()) < 8.0, t      # the same picture as the WHOLE source scaled: nothing is cropped
        g2, r2 = got.reshape(pn["h"], pn["w"]), ref.reshape(pn["h"], pn["w"])
        for name, sl in (("top", (slice(14, 34), slice(60, -60))), ("bottom", (slice(-34, -14), slice(60, -60))), ("left", (slice(60, -60), slice(14, 34))), ("right", (slice(60, -60), slice(-34, -14)))):
            assert float(np.abs(g2[sl] - r2[sl]).mean()) < 14.0, (t, name)   # each of the four edges of the source (a test pattern) is inside the panel, where the source has it


@needs_clip
def test_the_board_layout_check_is_clean_for_every_board_of_the_render(plain):
    tr = rs.BoardTrack(plain["tl"]["split"]["boards"], plain["tl"]["split"]["geo"]["board"], 640, tip=False)
    for k in range(len(tr.boards)):
        tr._build(k)
    assert tr.fits and all(f["clean"] and f["problems"] == [] for f in tr.fits.values()), tr.fits


@needs_clip
def test_an_insert_replaces_the_picture_for_its_seconds_and_the_sound_keeps_playing(plain, segmented):
    pn = plain["tl"]["split"]["geo"]["panel"]
    box = f"crop={pn['w']}:{pn['h']}:{pn['x']}:{pn['y']}"
    for t in (1.0, 3.0, 7.0, 11.0):   # outside the insert (and its crossfades) the video is the same picture as without it
        assert float(np.abs(_gray(plain["final"], t, box) - _gray(segmented["final"], t, box)).mean()) < 3.0, t
    # inside the insert the panel is gone: the panel area shows the board, not the person's video
    assert float(np.abs(_gray(plain["final"], 5.0, box) - _gray(segmented["final"], 5.0, box)).mean()) > 20.0
    mid = _gray(segmented["final"], 4.125, box)                                   # half way through the 0.25 s crossfade: neither the panel nor the board alone
    a, b = _gray(plain["final"], 4.125, box), _gray(segmented["final"], 5.0, box)
    assert float(np.abs(mid - a).mean()) > 3.0 and float(np.abs(mid - b).mean()) > 3.0
    pa, pb = _pcm(plain["final"]), _pcm(segmented["final"])
    n = min(len(pa), len(pb))
    assert n > 16000 * 10 and float(np.abs(pa[:n] - pb[:n]).max()) < 1e-3 and np.array_equal(_pcm(plain["audio"]), _pcm(segmented["audio"]))   # the person's audio is untouched


@needs_clip
def test_a_board_hold_freezes_the_card_while_the_video_goes_on(segmented, plain):
    bd = plain["tl"]["split"]["geo"]["board"]
    pn = plain["tl"]["split"]["geo"]["panel"]
    bbox, pbox = f"crop={bd['w'] - 80}:{bd['h'] - 80}:{bd['x'] + 40}:{bd['y'] + 40}", f"crop={pn['w']}:{pn['h']}:{pn['x']}:{pn['y']}"
    f8, f9, f95 = (_gray(segmented["final"], t, bbox) for t in (8.2, 9.0, 9.8))
    assert float(np.abs(f8 - f9).mean()) < 1.0 and float(np.abs(f9 - f95).mean()) < 1.0       # the board does not change inside the hold
    assert float(np.abs(_gray(segmented["final"], 8.2, pbox) - _gray(segmented["final"], 9.8, pbox)).mean()) > 3.0   # the person's video does


@needs_clip
def test_a_chunk_that_begins_inside_a_hold_is_the_same_as_the_whole_video(plain, tmp_path_factory):
    def mutate(p):
        rs.apply_segments(p, holds=[{"t0": 3.0, "t1": 9.0, "what": "board"}])
    r = _render(tmp_path_factory, "hold", mutate)
    again = _render(tmp_path_factory, "hold2", mutate)
    bd = r["tl"]["split"]["geo"]["board"]
    bbox = f"crop={bd['w'] - 80}:{bd['h'] - 80}:{bd['x'] + 40}:{bd['y'] + 40}"
    for t in (5.0, 8.0):   # inside a long hold, in different chunks: the same frozen board
        assert float(np.abs(_gray(r["final"], t, bbox) - _gray(r["final"], 3.5, bbox)).mean()) < 1.0
    assert float(np.abs(_gray(r["final"], 6.0, bbox) - _gray(again["final"], 6.0, bbox)).mean()) < 0.5
