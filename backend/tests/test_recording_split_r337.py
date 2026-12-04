"""R337, the split layout of a recording-led video (engine/recording_split.py, common/edit_split.py; design: docs/RECORDING_LED_SPLIT_R337.md).

No model, no AWS, no network. Every text and every picture is invented and neutral: the recording's words are the invented bread clip's saved words (fixtures/edit_director/recording_bread_es.json) and the
picture is the invented test clip. The one optional board-content call is answered from a hand-written saved answer (fixtures/edit_director/split_boards_answer_bread_es.json), never from a live call.

Part 1 (pure): the typed request, the format rule, the boards and their limits, the geometry (headline clear of the panel, captions under the panel and clear of the board), the optional call and its
fallbacks, the checks of the plan, the credits numbers and words.
Part 2 (local ffmpeg, on the invented clip when it is on this machine): a 1920 x 1080 render of the first 20 s, in chunks with the stream-copy join: size, duration, the person's own audio and its level,
the same SPS and PPS as a plain recording chunk, the panel showing the source frame at the mapped time, the boards drawing in step with the word times, the headline clear of the panel.
"""
import copy
import json
import math
import os
import re
import subprocess

import numpy as np
import pytest

from common import edit_intent, edit_split, i18n, intake
from engine import media
from engine import recording_plan as rp
from engine import recording_render as rr
from engine import recording_split as rs
from engine import split_boards  # noqa: F401

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "edit_director")
REC = json.load(open(os.path.join(FIX, "recording_bread_es.json"), encoding="utf-8"))
LIVE = json.load(open(os.path.join(FIX, "split_boards_live_answer_bread_es.json"), encoding="utf-8"))   # the RAW answer of one live call (R337b), recorded: tests make no call
ANSWER = json.loads(LIVE["raw"])
CLIP = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r314live/src/rec_es_test.mp4"
FF = media.ffmpeg_bin()


def rec(duration=None, w=1080, h=1920):
    r = copy.deepcopy(REC)
    r["screened"] = True
    r["source"] = {**r["source"], "item": "x", "s3": {"bucket": "b", "key": "k"}, "rotation": 0, "w": w, "h": h}
    if duration:
        r["words"] = [x for x in r["words"] if x[1] <= duration - 0.2]
        r["source"]["duration"] = duration
    return r


def ask_ok(system, user, max_tokens):
    return LIVE["raw"]


def plan_of(layout="split_left", captions="source", model=False, **kw):
    return rp.build_many([rec(kw.pop("duration", None), *kw.pop("size", (1080, 1920)))], captions=captions, layout=layout, board_ask=ask_ok if model else None, **kw)


def words_rows(duration, gap_every=None):
    """Invented speech: one word per 0.4 s, a sentence of 9 words, a pause after each."""
    rows, t = [], 0.5
    k = 0
    while t < duration - 0.5:
        k += 1
        rows.append({"t0": round(t, 3), "t1": round(t + 0.3, 3), "text": ("palabra%d" % k) + ("." if k % 9 == 0 else ""), "spk": "S1"})
        t += 0.4 + (0.7 if k % 9 == 0 else 0.0)
    return rows


# ================================================================================================ 1. the typed request
def test_the_layout_and_the_orientation_are_read_cleaned_and_kept_only_when_said():
    assert edit_split.clean_layout("split_right") == "split_right" and edit_split.clean_layout("split_left") == "split_left"
    assert edit_split.clean_layout("split") == "split_left"            # no side said: the recording on the left
    assert edit_split.clean_layout("Split-Right") == "split_right"
    for bad in (None, "", "left", "diagonal", 3, ["split_left"], {"a": 1}):
        assert edit_split.clean_layout(bad) is None
    assert [edit_split.clean_orientation(v) for v in ("Landscape", "horizontal", "wide", "vertical", "portrait", "square", "round", None)] == ["landscape", "landscape", "landscape", "portrait", "portrait", "square", None, None]
    assert edit_intent.clean({"spine": "recording", "layout": "split_right", "orientation": "landscape"}) == {
        "spine": "recording", "voice": None, "captions": None, "dub": None, "illustrate": None, "trim": None, "music": None, "layout": "split_right", "orientation": "landscape"}
    assert "layout" not in edit_intent.clean({"spine": "recording"}) and "orientation" not in edit_intent.clean({"spine": "recording"})   # an object that never spoke of them is what it was
    assert edit_intent.clean({"layout": "full"})["layout"] == "full" and edit_intent.clean({"layout": "split"})["layout"] == "split_left"                       # a layout alone is an edit that says something
    assert edit_intent.clean(edit_intent.clean({"spine": "recording", "layout": "split_right"})) == edit_intent.clean({"spine": "recording", "layout": "split_right"})   # idempotent


def test_the_request_check_names_the_two_fields_without_adding_a_rule():
    shape = intake._EDIT_SHAPE.replace("{{", "{").replace("}}", "}")
    assert '"layout": "split_left|split_right|split|full"|null' in shape and '"orientation": "landscape|portrait|square"|null' in shape and '"motion": true|false|null' in shape
    assert all(f'"{k}"' in intake._EDIT_READ for k in ("layout", "orientation", "motion"))
    # The owner's own wording is in the reading (the live check on natural phrasings: scripts/split_wish_eval_r337.py). R360 (commit 2b7608ed) took the quoted example "a sketch next to me explaining
    # everything" out to make room for "look" and "cutout" under the size guard of the reading (2250 characters, tests/test_recording_create_r314.py; with the example back it is 2285). What that example
    # said is still in the sentence itself, word for word below; it is no longer a quoted example.
    for phrase in ("on one side with a sketch or whiteboard beside it that explains what is said", "horizontal", "my video on one side"):
        assert phrase in intake._EDIT_READ
    for word in ("must", "never", "always", "credits", "12 minutes", "note"):
        assert word not in intake._EDIT_READ


def test_the_layout_flows_through_resolve_the_state_and_back_and_is_not_a_missing_feature():
    media_ = {"videos": [{"id": "a", "duration": 87.0, "raw": True, "has_audio": True}]}
    r = edit_intent.resolve({"spine": "recording", "layout": "split", "orientation": "landscape", "illustrate": True}, {}, media_)
    assert r["route"] == "recording" and r["layout"] == "split_left" and r["orientation"] == "landscape"
    assert r["note"] is None                                          # "pictures over it are not available yet" would be wrong: the split layout IS the sketchboard that was asked for
    st = edit_intent.state_of(r)
    assert st["layout"] == "split_left" and st["orientation"] == "landscape"
    back = edit_intent.route_of({"edit_route": st})
    assert back["layout"] == "split_left" and back["orientation"] == "landscape"
    assert edit_intent.route_of({"edit_route": {**st, "layout": "diagonal", "orientation": "round"}}).get("layout") is None   # a stored value is cleaned again on the way out
    plain = edit_intent.resolve({"spine": "recording"}, {}, media_)
    assert "layout" not in plain and "layout" not in edit_intent.state_of(plain)
    story = edit_intent.resolve({"spine": "story", "layout": "split_left"}, {}, media_)
    assert story["route"] == "story" and "layout" not in edit_intent.state_of(story)
    assert edit_intent.resolve({"spine": "recording", "illustrate": True}, {}, media_)["note"] == edit_intent.NOTE_WHOLE_ONLY   # without a layout the note is what it was


# ================================================================================================ 2. the format rule
def test_a_clear_landscape_request_wins_over_the_recordings_own_shape():
    shapes = ("16:9", "9:16", "1:1", "4:5")
    assert rp.pick_aspect(None, 1080, 1920, shapes) == "9:16"                      # nothing said: the recording's own shape, as before
    assert rp.pick_aspect(None, 1080, 1920, shapes, None, "landscape") == "16:9"   # the words said "landscape" (the app left the shape out)
    assert rp.pick_aspect(None, 1080, 1920, shapes, "split_left", None) == "16:9"  # a split layout is a landscape layout: nothing is pillarboxed
    assert rp.pick_aspect("16:9", 1080, 1920, shapes, "split_right", None) == "16:9"
    assert rp.pick_aspect("9:16", 1080, 1920, shapes, "split_left", "landscape") == "16:9"   # the apps always send the form's shape (9:16 on a phone): the words' own wish overrides it, here, on the server
    assert rp.pick_aspect("9:16", 1080, 1920, shapes, None, "landscape") == "16:9" and rp.pick_aspect("9:16", 1080, 1920, shapes, "split_right", None) == "16:9"
    assert rp.pick_aspect("9:16", 1080, 1920, shapes, "full", None) == "9:16" and rp.pick_aspect("16:9", 1080, 1920, shapes, "full", "portrait") == "9:16"   # "full screen" says nothing about the shape by itself
    assert rp.pick_aspect(None, 1920, 1080, shapes, None, "portrait") == "9:16"    # and a wish for vertical beats a landscape recording
    assert rp.pick_aspect(None, 1920, 1080, shapes, None, "square") == "1:1"
    assert rp.pick_aspect(None, 1080, 1920, ("16:9",), None, "portrait") == "16:9"  # a shape that is not on offer is not chosen
    assert rp.pick_aspect(None, 1080, 1920, ("9:16", "1:1"), "split_left", None) == "9:16"   # no landscape on offer: no split frame either
    assert rs.aspect_rule(None, None, None, ["16:9"]) is None


def test_the_plan_of_a_vertical_recording_is_landscape_when_a_split_is_asked_and_vertical_otherwise():
    p, info = plan_of("split_left")
    assert p["aspect"] == "16:9" and p["layout"] == "split_left" and "split" in p["layers"] and rp.validate(p) == []
    plain, _ = rp.build_many([rec()], captions="source")
    assert plain["aspect"] == "9:16" and "split" not in plain["layers"] and "layout" not in plain
    asked, _ = rp.build_many([rec()], captions="source", orientation="landscape")
    assert asked["aspect"] == "16:9" and "split" not in asked["layers"]            # landscape asked, no layout: the recording is fitted (the old placement rules), not split
    vertical, vi = rp.build_many([rec()], captions="source", layout="split_left", aspect="9:16", orientation="portrait")
    assert vertical["aspect"] == "9:16" and "split" not in vertical["layers"] and vertical["note_key"] == "split_unavailable" and vi["split"]["why"] == "not_landscape"
    assert rp.validate(vertical) == []


# ================================================================================================ 3. the boards
@pytest.mark.parametrize("duration", [6.5, 9.0, 12.0, 20.0, 41.0, 64.1, 87.0, 180.0, 300.0, 720.0])
def test_boards_tile_the_video_and_keep_their_limits(duration):
    segs = rs.segment_boards(words_rows(duration), duration)
    assert 1 <= len(segs) <= rs.MAX_BOARDS
    assert segs[0]["t0"] == 0.0 and abs(segs[-1]["t1"] - duration) < 1e-6
    for a, b in zip(segs, segs[1:]):
        assert a["t1"] == b["t0"]
    if len(segs) > 1:
        assert all(rs.MIN_BOARD_S - 1e-6 <= s["t1"] - s["t0"] <= rs.MAX_BOARD_S + 1e-6 for s in segs)
    # about one board per 14 s: the ideas of a talk, not a flicker and not a wall
    assert abs(len(segs) - duration / rs.TARGET_BOARD_S) <= max(1.0, duration / 25.0)


def test_no_speech_or_a_very_short_recording_gets_no_board_and_one_line():
    assert rs.segment_boards([], 60.0) == [] and rs.segment_boards(words_rows(5.0), 5.0) == []
    p, info = rp.build_many([rec()], captions=None, layout="split_left")
    assert "split" in p["layers"]
    empty = rec()
    empty["words"] = []
    q, qi = rp.build_many([empty], captions=None, layout="split_left")
    assert "split" not in q["layers"] and q["note_key"] == "split_unavailable" and qi["split"]["why"] == "no_speech" and rp.validate(q) == []
    short, si = rp.build_many([rec(5.0)], captions="source", layout="split_left")
    assert "split" not in short["layers"] and si["split"]["why"] == "too_short"


def test_the_bread_clip_gets_five_boards_cut_where_the_topic_changes():
    p, _ = plan_of()
    bs = p["layers"]["split"]["boards"]
    assert [round(b["t0"], 1) for b in bs] == [0.0, 11.5, 27.2, 37.7, 48.0] and bs[-1]["t1"] == p["duration"]
    first_words = [" ".join(w[2] for w in REC["words"] if abs(w[0] - b["t0"]) < 0.3)[:12] for b in bs[1:]]
    assert all(first_words)                                            # every cut but the first is at the start of a sentence (a word starts there)
    heads = [b["title"] for b in bs]
    assert len(set(heads)) == len(heads)                               # no two boards open on the same word


def test_board_timing_is_a_pure_function_of_the_plan():
    a, _ = plan_of(model=True)
    b, _ = plan_of(model=True)
    assert json.dumps(a["layers"]["split"], sort_keys=True) == json.dumps(b["layers"]["split"], sort_keys=True)


def test_a_boards_items_are_drawn_in_step_with_the_words(monkeypatch):
    monkeypatch.setenv("WHITEBOARD_DIR", os.path.join(HERE, "fixtures", "whiteboard"))
    from engine.frame import Frame
    from engine.scenes.base import SceneCtx
    from engine.scenes.elements import whiteboard as wbe
    p, _ = plan_of(model=True)
    sp = p["layers"]["split"]
    from engine import split_layout
    geo = rs.geometry("left", False)
    spoken = [(w[0], w[2].strip(".,").lower()) for w in REC["words"]]
    checked = 0
    late = []
    for b in sp["boards"]:
        props = b["props"]
        props, bk, _info = split_layout.fit_board(props, geo["board"]["w"], geo["board"]["h"])      # R354: laid out for the real card
        ctx = SceneCtx(frame=rs.BoardFrame("16:9", "1080p", None, None, None, None, geo["board"]["w"], geo["board"]["h"], split_layout.PAD, bk), captions=False)
        board, cam, g, rep = wbe.build(props, b["t1"] - b["t0"], ctx, 600, 438, fit="board")
        said = [it for it in props["items"] if it.get("say")]
        assert len(said) == len(props["cues"])
        for it, cue in zip(said, props["cues"]):
            local_word = (cue + wbe.LEAD_IN_S)
            t = rep["times"].get(it["id"])
            if t is None:
                continue
            checked += 1
            late.append(t[1] - local_word)
            assert t[1] - local_word <= 3.5   # an item ends on its word, or later when words crowd: the pen draws one thing after another and cannot be earlier (the engine's own `late` list)
            assert t[1] <= (b["t1"] - b["t0"]) + 1e-6
            at = [w0 for w0, txt in spoken if txt == _plain(it["say"]) and b["t0"] - 1e-6 <= w0 < b["t1"]]
            assert at and (min(abs(b["t0"] + local_word - w0) for w0 in at) < 0.02 or local_word <= 0.36)   # the item is tied to a moment the word is SAID inside this board (the pen cannot be earlier than 0.2 s into a board)
    assert checked >= 12 and sum(late) / len(late) <= 1.2 and sum(1 for x in late if x <= 0.6) >= len(late) / 2   # most items land on their word, the average is about a second


def _plain(s):
    return s.strip(".,").lower()


# ================================================================================================ 4. geometry
@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("captions", [False, True])
def test_the_headline_is_clear_of_the_panel_and_the_captions_overlay_the_recording_not_the_board(side, captions):
    g = rs.geometry(side, captions)
    pn, bd, hl = g["panel"], g["board"], g["headline"]

    def box(r):
        return (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])

    def overlap(a, b):
        return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])
    assert not overlap(box(hl), box(pn)) and not overlap(box(hl), box(bd)) and not overlap(box(pn), box(bd))
    assert hl["y"] + hl["h"] <= bd["y"] - 8                            # a clear band between the headline and the board card
    assert hl["x"] == bd["x"] and hl["w"] == bd["w"]                   # the headline sits over the board only: the panel uses the frame's whole height
    assert all(0 <= v <= (1920 if i % 2 == 0 else 1080) for r in (pn, bd, hl) for i, v in enumerate(box(r)))
    assert (pn["x"] < bd["x"]) == (side == "left")                     # the recording is on the asked side
    # R418: the panel is anchored to the frame: flush with its bottom edge and its outer side edge, the frame's whole height; the board takes ALL the rest of the width
    assert (pn["x"] == 0) if side == "left" else (pn["x"] + pn["w"] == 1920)
    assert pn["y"] == 0 and pn["y"] + pn["h"] == 1080 and (pn["w"], pn["h"]) == (608, 1080)
    assert abs((bd["x"] + bd["w"] if side == "left" else bd["x"]) - (1920 - rs.BOARD_EDGE if side == "left" else rs.BOARD_EDGE)) == 0   # the board reaches its edge margin
    assert bd["w"] == 1920 - rs.BOARD_EDGE - rs.SPLIT_GAP - pn["w"]    # ALL the rest of the width is the board
    assert (bd["x"] - (pn["x"] + pn["w"]) == rs.SPLIT_GAP) if side == "left" else (pn["x"] - (bd["x"] + bd["w"]) == rs.SPLIT_GAP)
    if captions:
        c = g["captions"]
        assert c["overlay"] is True and c["x"] == pn["x"] and c["w"] == pn["w"] and not overlap((c["x"], c["bottom"] - 130, c["x"] + c["w"], c["bottom"]), box(bd))
        assert pn["y"] + pn["h"] - c["bottom"] >= 40 and c["bottom"] > 1080 * 2 / 3      # the lower third, over the picture, inside the safe area; NO space is reserved for it
    else:
        assert g["captions"] is None


@pytest.mark.parametrize("aspect,expect", [(9 / 16, (608, 1080)), (4 / 5, (864, 1080)), (1.0, (1080, 1080)), (16 / 9, (1000, 562))])
@pytest.mark.parametrize("captions", [False, True])
def test_the_panel_has_the_recordings_own_shape_is_flush_with_the_bottom_edge_and_the_board_gets_all_the_rest(aspect, expect, captions):
    g = rs.geometry("left", captions, "paper", aspect)
    pn, bd = g["panel"], g["board"]
    assert abs(pn["w"] / pn["h"] - aspect) < 0.006 and (pn["w"], pn["h"]) == expect
    assert pn["w"] % 2 == 0 and pn["h"] % 2 == 0
    assert pn["y"] + pn["h"] == 1080 and pn["x"] == 0                                  # flush with the frame's bottom edge: no band under it, captions or not
    assert (pn["y"] == 0) == (aspect <= 1.0)                                           # portrait and square: the frame's whole height (top edge too); a wide one sits on the bottom edge
    assert bd["w"] == 1920 - rs.BOARD_EDGE - rs.SPLIT_GAP - pn["w"] and bd["h"] == rs.BOTTOM - rs.TOP and bd["w"] >= 700
    assert pn["w"] <= 0.57 * 1920 + 2.5 and (aspect <= 1.0 or pn["w"] <= rs.PANEL_MAX_SHARE * 1920 + 2.5)
    small = rs.geometry("left", False, "paper", aspect, 0.6)["panel"]                  # the typed smaller panel: same shape, the board grows, still flush with the bottom edge
    assert abs(small["w"] / small["h"] - aspect) < 0.006 and small["w"] < pn["w"] and rs.geometry("left", False, "paper", aspect, 0.6)["board"]["w"] > bd["w"] and small["y"] + small["h"] == 1080
    assert rs.clean_scale(9) == 1.0 and rs.clean_scale(0.1) == rs.PANEL_MIN_SCALE and rs.clean_scale("x") == 1.0 and rs.clean_scale(True) == 1.0


def test_the_caption_frame_is_the_panels_column_over_the_picture():
    for side in ("left", "right"):
        f = rs.caption_frame(side)
        g = rs.geometry(side, True)
        c = f.caption
        assert c["x0"] == g["panel"]["x"] and c["x1"] == g["panel"]["x"] + g["panel"]["w"] and c["max_w"] < g["panel"]["w"] and c["max_lines"] == 2 and c["bottom"] <= 1080 - 40
        import dataclasses
        assert dataclasses.replace(f, caption_bottom=77).caption["bottom"] == 77        # the strip's own band frame (recording_render.CaptionStrip)


def test_the_panel_always_shows_the_whole_picture_never_a_crop_never_a_head_box():
    import inspect
    assert list(inspect.signature(rs.panel_crop).parameters) == ["src_w", "src_h", "panel_w", "panel_h", "content"]   # no face argument (R383: `content` is the flat-padding rectangle of engine/padding.py, never a head box): we never detect or frame on heads
    assert rs.panel_crop(1080, 1920, 568, 1008) == {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}   # a vertical selfie in its own-shape panel: the whole window
    assert rs.panel_crop(826, 858, 826, 858) == {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    assert rs.panel_crop(1920, 1080, 568, 1008) == {"mode": "fit"}     # a second recording of another shape: shown whole over a blurred copy, not cut
    assert rs.panel_crop(0, 1920, 826, 858) == {"mode": "fit"}


# ================================================================================================ 5. the board-content call (R337b: on by default), its limits and its fallbacks
def test_the_recorded_live_answer_makes_model_boards_with_one_call_under_the_ceiling():
    calls = []

    def ask(system, user, max_tokens):
        calls.append((system, user, max_tokens))
        return LIVE["raw"]
    p, info = rp.build_many([rec()], captions="source", layout="split_right", board_ask=ask)
    assert len(calls) == 1 and info["split"]["model"]["calls"] == 1 and info["split"]["model"]["est_usd"] <= rs.MODEL_CEILING_USD == 0.10
    assert LIVE["cost_usd"] < 0.02                                       # what the real call cost (USD 0.011 for 5 boards), far under the ceiling
    sp = p["layers"]["split"]
    assert sp["source"] == "model" and [b["origin"] for b in sp["boards"]] == ["model"] * 5 and sp["side"] == "right" and p["layout"] == "split_right"
    assert sp["model_usd"] <= 0.10 and sp["boards"][1]["title"] == "Cómo sube"
    assert len(rs.BOARD_SYSTEM) < 2400                                  # a thin prompt: what to write, never a rule list for the planner
    assert not any(w in calls[0][1] for w in ("must", "always"))        # the user message is the part texts and the director's sketchboard skill as data
    user = json.loads(calls[0][1])
    assert set(user) == {"language", "skill", "parts"} and user["skill"]["id"] == "cutaway_sketchboard" and len(user["parts"]) == 5
    for b in sp["boards"]:                                              # every board explains: a title and 3 to 6 things the speaker named, each tied to a word said in that board
        body = [i for i in b["props"]["items"] if i["id"].startswith("k") and not i["id"].endswith("t")]
        assert rs.MIN_ITEMS <= len(body) <= rs.MAX_ITEMS and b["title"]


def test_the_model_call_is_on_by_default_for_a_split_and_off_with_the_switch(monkeypatch):
    from engine.handlers import plan_handler
    monkeypatch.delenv("SPLIT_BOARD_MODEL", raising=False)
    assert callable(plan_handler._board_ask({"layout": "split_left"}, {}))
    assert plan_handler._board_ask({"layout": "full"}, {}) is None and plan_handler._board_ask({}, {}) is None   # nothing asked, nothing called
    monkeypatch.setenv("SPLIT_BOARD_MODEL", "0")
    assert plan_handler._board_ask({"layout": "split_left"}, {}) is None


def test_a_bad_answer_a_failed_call_an_over_budget_call_and_no_model_all_give_the_keyword_boards():
    def raising(system, user, max_tokens):
        raise RuntimeError("boom")
    good = plan_of(model=False)[0]["layers"]["split"]
    assert good["source"] == "keywords" and good["model_usd"] == 0.0
    for ask in (raising, lambda s, u, m: "not json", lambda s, u, m: json.dumps({"boards": "x"}), lambda s, u, m: json.dumps({"boards": [{"n": 9, "title": "x", "kind": "list", "items": []}]}),
                lambda s, u, m: json.dumps({"boards": [{"n": 1, "title": "", "kind": "list", "items": [{"write": "a", "say": "hongo"}]}]})):
        p, info = rp.build_many([rec()], captions="source", layout="split_left", board_ask=ask)
        sp = p["layers"]["split"]
        assert [b["origin"] for b in sp["boards"]] == ["keywords"] * len(sp["boards"]) and rp.validate(p) == [] and info["split"]["model"]["calls"] <= 1
    # one board good, the rest unusable: that board is the model's, the rest are keyword boards
    mixed = {"boards": [ANSWER["boards"][0], {"n": 2, "title": "Gas", "kind": "list", "items": [{"write": "nada", "say": "palabranoexiste"}]}]}
    p, _ = rp.build_many([rec()], captions="source", layout="split_left", board_ask=lambda s, u, m: json.dumps(mixed))
    assert [b["origin"] for b in p["layers"]["split"]["boards"]][:2] == ["model", "keywords"]


def test_what_the_model_writes_never_sets_a_time_a_place_or_an_unspoken_word_and_filler_is_dropped():
    rows = [{"t0": 1.0 + i * 0.5, "t1": 1.3 + i * 0.5, "text": w} for i, w in enumerate("la levadura come azúcar y produce gas y burbujas en la masa".split())]
    ans = {"title": "x" * 80 + "\x00", "kind": "process", "items": [
        {"write": "levadura", "say": "levadura"}, {"write": "inventado", "say": "ausente"},                              # the word was not said: dropped
        {"write": "también", "say": "azúcar"}, {"write": "importante", "say": "gas"},                                   # filler: dropped
        {"write": "producir", "say": "produce"},                                                                        # a step of a process: kept
        {"write": "Levadura", "say": "come"},                                                                           # a repeat: dropped
        {"write": "azúcar", "say": "azúcar", "zone": "centre", "t0": 3, "size": "xl"}, {"write": "gas", "say": "gas"}, {"write": "burbujas", "say": "burbujas"}, {"write": "masa", "say": "masa"}, {"write": "extra", "say": "la"}]}
    c = rs.checked_board(ans, rows, 1.0, "es")
    assert c is not None and len(c["heading"]) <= split_boards.HEADING_CHARS and "\x00" not in c["heading"]
    body = [i for i in c["items"] if i["id"].startswith("k") and not i["id"].endswith("t")]
    assert rs.MIN_ITEMS <= len(body) <= rs.MAX_ITEMS and all(i["say"] in {r["text"] for r in rows} for i in body)
    labels = [i.get("write") for i in body]
    assert "inventado" not in labels and "también" not in labels and "importante" not in labels and labels.count("levadura") + labels.count("Levadura") == 1
    assert all(set(i) <= {"id", "zone", "say", "size", "draw", "write", "ink"} for i in body)                           # nothing of the model's zone, size or time survives
    assert [x for x in c["items"] if x["id"].startswith("a")] and all(x["connect"] == "arrow" for x in c["items"] if x["id"].startswith("a"))   # a process is joined by arrows in order
    assert rs.checked_board({"title": "ok", "kind": "list", "items": [{"write": "gas", "say": "gas"}, {"write": "masa", "say": "masa"}]}, rows, 1.0, "es") is None   # fewer than three items is not an explanation
    assert rs.checked_board({"title": "ok"}, rows, 1.0) is None and rs.checked_board("x", rows, 1.0) is None
    lst = rs.checked_board({"title": "Ingredientes", "kind": "list", "items": [{"write": "gas", "say": "gas"}, {"write": "masa", "say": "masa"}, {"write": "burbujas", "say": "burbujas"}]}, rows, 1.0, "es")
    assert not [x for x in lst["items"] if "connect" in x]                                                               # a list is not joined by arrows


def test_a_drawing_is_used_only_when_the_library_has_the_models_plain_name_and_its_words_stay_under_it(monkeypatch):
    rows = [{"t0": 1.0 + i * 0.5, "t1": 1.3 + i * 0.5, "text": w} for i, w in enumerate("la levadura es un hongo y el pan crece en el horno".split())]
    ans = {"title": "Levadura", "kind": "list", "items": [{"write": "hongo", "draw": "mushroom", "say": "hongo"}, {"write": "pan", "draw": "bread", "say": "pan"}, {"write": "horno", "draw": "zzz unknown thing", "say": "horno"}]}
    c = rs.checked_board(ans, rows, 1.0, "es")
    draws = {i["id"]: i for i in c["items"] if i.get("draw")}
    assert len(draws) == 2 and all(i.get("write") for i in c["items"] if i["id"].endswith("t"))                        # drawn items carry their words as a companion label under them
    assert [i["write"] for i in c["items"] if i["id"] == "k3"] == ["horno"]                                              # no drawing for that name: the word is written, large
    comp = [i for i in c["items"] if i["id"].endswith("t")]
    assert all(i["near"] and i["side"] == "below" and i["say"] for i in comp)


def test_over_the_ceiling_the_call_is_not_made():
    calls = []
    parts = [{"n": i + 1, "t0": float(i), "t1": float(i + 1), "text": "palabra " * 3000} for i in range(30)]
    got, info = rs.ask_boards(parts, [[] for _ in parts], "es", lambda *a: calls.append(a) or "{}")
    assert got == {} and calls == [] and info["why"] == "over_budget" and info["calls"] == 0
    assert rs.ask_boards(parts[:1], [[]], "es", None)[1]["why"] == "no_model"
    # the largest video (12 minutes, 40 boards of about 70 words) is asked in batches of 14 and never past the ceiling in total
    big = [{"n": i + 1, "t0": float(i), "t1": float(i + 1), "text": " ".join(["palabra"] * 75)} for i in range(40)]
    asked = []
    got, info = rs.ask_boards(big, [[{"t0": float(i), "t1": float(i) + 0.3, "text": "palabra"}] for i in range(40)], "es", lambda s, u, m: asked.append(len(json.loads(u)["parts"])) or "{}")
    assert info["calls"] == len(asked) <= 3 and all(n <= split_boards.BATCH for n in asked) and info["est_usd"] <= rs.MODEL_CEILING_USD
    assert rs.ask_boards(big[:5], [[]] * 5, "es", lambda s, u, m: "{}")[1]["calls"] == 1                    # a talk of up to 14 boards is ONE call


def test_the_keyword_fallback_keeps_nouns_and_numbers_and_drops_filler_and_verbs_in_both_languages():
    es = [{"t0": 1.0 + i * 0.4, "t1": 1.3 + i * 0.4, "text": w} for i, w in enumerate("Cuando mezclamos la harina, el agua y la sal con la levadura, la levadura empieza a comer los azúcares de la harina, también hacerlo es importante.".split())]
    c = rs.keyword_board(es, 1.0, drawer=lambda w: None, lang="es")
    body = [i["write"] for i in c["items"] if i["id"].startswith("k")]
    assert c["heading"] and len(c["heading"]) <= 26 and 3 <= len(body) <= 4
    assert not {w.lower() for w in body} & {"cuando", "mezclamos", "también", "hacerlo", "importante", "empieza", "comer"} and len({w.lower()[:5] for w in body}) == len(body)   # no filler, no verb, no repeat
    assert c["items"][0]["align"] == "center" and c["items"][0]["zone"] == "top"                                         # the heading is centred
    en = [{"t0": 1.0 + i * 0.4, "t1": 1.3 + i * 0.4, "text": w} for i, w in enumerate("Then the yeast eats the sugar in the flour and makes a gas that fills the dough with bubbles, which is really important.".split())]
    ce = rs.keyword_board(en, 1.0, drawer=lambda w: None, lang="en")
    labels = {i["write"].lower() for i in ce["items"] if i.get("write")}
    assert {"yeast", "sugar", "flour", "dough", "bubbles"} & labels and not labels & {"then", "makes", "really", "important", "which", "eats"}
    assert rs.meaningful("3 horas", "es") and not rs.meaningful("3", "es") and not rs.meaningful("también", "es") and not rs.meaningful("hacerlo", "es") and rs.meaningful("masa", "es")
    assert rs.exact_drawer("sol") == "sun" and rs.exact_drawer("calor") is None and rs.exact_drawer("zzzz") is None   # a synonym is not a drawing (calor was a dune)
    one = rs.keyword_board([{"t0": 0.5, "t1": 0.9, "text": "Hola."}], 0.5, drawer=lambda w: None)
    assert one["heading"] and one["items"] and one["n_items"] == 0                                                       # never an empty board; it is only a weak one


def test_a_part_with_too_few_meaningful_items_is_joined_to_its_neighbour_not_shown_empty(monkeypatch):
    # three parts of 8 s: the middle one says nothing a board can show; the other two have nouns
    good1 = "Primero la levadura viva come azúcares de la harina y produce burbujas de gas dentro de la masa blanda .".split()
    good2 = "Después el horno calienta la corteza del pan y la miga queda suave con aire dentro del pan .".split()
    rows = [{"t0": 0.3 + i * 0.5, "t1": 0.6 + i * 0.5, "text": w} for i, w in enumerate(good1[:15])]
    rows += [{"t0": 8.3 + i * 0.5, "t1": 8.6 + i * 0.5, "text": w} for i, w in enumerate("y la y de para con por que y la".split())]
    rows += [{"t0": 16.3 + i * 0.5, "t1": 16.6 + i * 0.5, "text": w} for i, w in enumerate(good2[:15])]
    monkeypatch.setattr(rs, "segment_boards", lambda r, d: [{"t0": 0.0, "t1": 8.0, "s0": 0, "s1": 1}, {"t0": 8.0, "t1": 16.0, "s0": 1, "s1": 2}, {"t0": 16.0, "t1": 24.0, "s0": 2, "s1": 3}])
    plan = {"aspect": "16:9", "duration": 24.0, "layers": {}, "language": "es", "spoken_language": "es"}
    out = rs.attach_plan(plan, rows, "split_left")
    bs = plan["layers"]["split"]["boards"]
    assert out["joined"] == 1 and len(bs) == 2 and rs.validate(plan) == []                                    # the empty part was joined to a neighbour: fewer boards, never an empty one
    assert bs[0]["t0"] == 0.0 and bs[-1]["t1"] == 24.0 and bs[0]["t1"] == bs[1]["t0"]
    for b in bs:
        body = [i for i in b["props"]["items"] if i["id"].startswith("k") and not i["id"].endswith("t")]
        assert len(body) >= rs.MIN_ITEMS
    # a part that cannot be joined (the limit of 25 s) stays, with what it has
    monkeypatch.setattr(rs, "segment_boards", lambda r, d: [{"t0": 0.0, "t1": 12.0, "s0": 0, "s1": 1}, {"t0": 12.0, "t1": 24.0, "s0": 1, "s1": 2}])
    plan2 = {"aspect": "16:9", "duration": 24.0, "layers": {}, "language": "es", "spoken_language": "es"}
    rows2 = rows[:15] + [{"t0": 12.3 + i * 0.5, "t1": 12.6 + i * 0.5, "text": w} for i, w in enumerate("y la y de para".split())]
    assert rs.attach_plan(plan2, rows2, "split_left")["boards"] in (1, 2) and rs.validate(plan2) == []


# ================================================================================================ 6. the plan's own checks
def test_the_plan_validates_and_a_broken_split_does_not():
    p, _ = plan_of(model=True)
    assert rp.validate(p) == [] and rs.validate(p) == []
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["boards"][1]["t0"] += 0.5
    assert any("not where the board before it ends" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["boards"][0]["t1"] = bad["layers"]["split"]["boards"][1]["t0"] = 40.0
    assert any("outside 8 to 25 s" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["boards"][-1]["t1"] -= 3.0
    assert any("do not end with the video" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["aspect"] = "9:16"
    assert any("landscape" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["layout"] = "split_right"
    assert any("side" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["headline"] = " "
    assert any("headline" in e for e in rs.validate(bad))
    bad = copy.deepcopy(p)
    bad["layers"]["split"]["boards"] = []
    assert any("board count" in e for e in rs.validate(bad))
    assert rs.validate({"layers": {}}) == [] and rs.validate({"layers": {}, "layout": "split_left"}) == ["layout: no split layer"]


def test_the_headline_is_the_persons_own_hook_with_no_model_and_no_trailing_dots():
    p, _ = plan_of()
    h = p["layers"]["split"]["headline"]
    assert h.startswith("Hoy quiero explicar") and len(h) <= rs.HEADLINE_CHARS and not h.endswith(("…", ".", ","))
    assert rs.headline_of([], "", "Mi video") == "Mi video"
    assert rs.headline_of([{"t0": 0.5, "t1": 0.9, "text": "Hola."}], "", "x") == "Hola"


# ================================================================================================ 7. credits (numbers and words)
# The supplements were 2, 2, 4, 6 while a credit was worth USD 0.236 net; the owner's pricing decision of 1 Dec 2026 (commit 78b3ef9d: Pro 20 / Max 100, 200 credits) made the worst net value of a
# credit 0.354 (edit_director/pricing.NET_USD_PER_CREDIT), so the same real cost at the same 2x margin is fewer credits: 87 s 0.21 USD -> 2, 60 s 0.15 -> 1, 180 s 0.39 -> 3, 300 s 0.63 -> 4.
@pytest.mark.parametrize("seconds,base,total", [(87.0, 2, 4), (60.0, 1, 2), (180.0, 3, 6), (300.0, 5, 9)])
def test_credits_are_the_base_plus_the_supplement_of_the_director_rule(seconds, base, total):
    q = rs.quote(seconds, base)
    assert q["base"] == base and q["charge"] == total and q["supplement"] == total - base and q["refund_if_no_board"] == q["supplement"] and q["lines"] == ["edit.price_split_added"]
    none = rs.quote(seconds, base, boards_made=0)
    assert none["charge"] == base and none["supplement"] == 0 and none["lines"] == ["edit.price_split_free"]    # refunded in full when no board is made; nothing charged for nothing added
    assert rs.quote(seconds, base, boards_made=3)["charge"] == total


def test_the_credit_words_and_the_one_line_exist_in_english_and_spanish():
    for loc in ("en", "es"):
        for key in ("edit.price_split_added", "edit.price_split_free", "rec.note.split_unavailable"):
            t = i18n.t(key, loc)
            assert t and t != key and "USD" not in t and "$" not in t        # credits, never a price
    assert "credits" in i18n.t("edit.price_split_added", "en") and "créditos" in i18n.t("edit.price_split_added", "es")
    assert edit_intent.note_text("split_unavailable", "en") and edit_intent.NOTE_SPLIT_UNAVAILABLE in edit_intent.NOTES


# ================================================================================================ 8. the timeline and the chunk identity
def _timeline(p, w=1920, h=1080):
    p = copy.deepcopy(p)
    p["frame"] = {"aspect": "16:9", "resolution": "1080p"}
    return rr.build_timeline(p, video_id="v", width=w, height=h, frame=p["frame"])


def test_a_plan_without_a_split_has_no_split_key_and_the_chunk_hashes_are_untouched():
    plain, _ = rp.build_many([rec()], captions="source", aspect="9:16")
    tl = rr.build_timeline({**plain, "frame": {"aspect": "9:16", "resolution": "1080p"}}, video_id="v", width=1080, height=1920, frame={"aspect": "9:16", "resolution": "1080p"})
    assert "split" not in tl and all("split" not in rr.chunk_timeline(tl, k, k + 1) for k in range(len(tl["scenes"])))
    # a landscape plan WITHOUT a layout is not split either
    wide, _ = rp.build_many([rec()], captions="source", orientation="landscape")
    tl2 = _timeline(wide)
    assert "split" not in tl2


def test_the_split_timeline_carries_geometry_boards_and_the_caption_column_and_each_chunk_its_own_boards():
    p, _ = plan_of(model=True)
    tl = _timeline(p)
    sv = tl["split"]
    assert sv["geo"]["captions"] is not None and sv["geo"]["panel"]["h"] == 1080 and sv["geo"]["panel"]["y"] == 0 and tl["captions"] is True   # R418: captions reserve no space: the panel keeps its full height
    assert sv["panels"]["R1"]["mode"] == "fill"
    pages = tl["recording"]["captions"]["pages"]
    assert pages and all(len(p_["words"]) <= 8 for p_ in pages)         # the column under a panel holds six words a page (the engine's pagination may add a short tail of two), not eleven
    cp = rr.chunk_plan(tl)
    assert len({c["hash"] for c in cp}) == len(cp)
    for k in range(len(tl["scenes"])):
        ct = rr.chunk_timeline(tl, k, k + 1)
        a, d = ct["t0"], ct["duration"]
        need = {b["i"] for b in ct["split"]["boards"]}
        inside = {i for i, b in enumerate(sv["boards"]) if b["t0"] < a + d - 1e-6 and b["t1"] > a + 1e-6}
        assert inside <= need and need <= inside | {min(inside) - 1}      # the boards in the chunk, and the one before when the chunk starts inside a transition
    # the chunk's hash changes with the board content and with the side, and with nothing else
    p2 = copy.deepcopy(p)
    p2["layers"]["split"]["boards"][2]["props"]["items"][0]["write"] = "Otra cosa"
    changed = [i for i, (x, y) in enumerate(zip(rr.chunk_plan(tl), rr.chunk_plan(_timeline(p2)))) if x["hash"] != y["hash"]]
    assert changed and all(tl["scenes"][i]["start"] < p["layers"]["split"]["boards"][2]["t1"] + rs.TRANSITION_S and tl["scenes"][i]["start"] + tl["scenes"][i]["duration"] > p["layers"]["split"]["boards"][2]["t0"] for i in changed)
    right, _ = plan_of("split_right", model=True)
    assert all(x["hash"] != y["hash"] for x, y in zip(cp, rr.chunk_plan(_timeline(right))))


def test_a_chunk_that_begins_mid_board_is_reproducible_from_the_plan_alone(monkeypatch):
    monkeypatch.setenv("WHITEBOARD_DIR", os.path.join(HERE, "fixtures", "whiteboard"))
    p, _ = plan_of(model=True)
    tl = _timeline(p)
    sv = tl["split"]
    k = next(i for i, s in enumerate(tl["scenes"]) if s["start"] > 12.0)                 # a chunk that starts inside board 2
    ct = json.loads(json.dumps(rr.chunk_timeline(tl, k, k + 1)))                          # only what travels to the render function
    a = rs.BoardTrack(ct["split"]["boards"], ct["split"]["geo"]["board"], 960)
    b = rs.BoardTrack(json.loads(json.dumps(sv["boards"])), sv["geo"]["board"], 960)
    t = ct["t0"] + 1.3
    assert np.array_equal(a.frame(t), b.frame(t))                                          # the same picture whether the board was built for this chunk alone or for the whole video
    assert np.array_equal(b.frame(sv["boards"][1]["t0"] + 0.2), rs.BoardTrack(sv["boards"][:2], sv["geo"]["board"], 960).frame(sv["boards"][1]["t0"] + 0.2))
    assert not np.array_equal(b.frame(sv["boards"][1]["t0"] + 1.0), b.frame(sv["boards"][1]["t0"] + 6.0))   # and it does move (the pen writes as the words come)


def test_a_board_draws_up_to_its_words_and_changes_gently_between_boards(monkeypatch):
    monkeypatch.setenv("WHITEBOARD_DIR", os.path.join(HERE, "fixtures", "whiteboard"))
    p, _ = plan_of(model=True)
    tl = _timeline(p)
    sv = tl["split"]
    tr = rs.BoardTrack(sv["boards"], sv["geo"]["board"], 960, tip=False)
    ink = lambda t: int((tr.frame(t).astype(int).sum(axis=2) < 300).sum())   # noqa: E731 - dark marker pixels on the paper
    b2 = sv["boards"][1]
    marks = [ink(b2["t0"] + x) for x in (rs.TRANSITION_S + 0.1, 3.0, 6.0, 9.0, b2["t1"] - b2["t0"] - 0.3)]
    assert marks == sorted(marks) and marks[-1] > marks[0] * 1.25 and marks[-1] > 1500   # more is drawn as the words come, never less
    mid = [tr.frame(b2["t0"] + u * rs.TRANSITION_S) for u in (0.0, 0.5, 1.0)]
    d01, d12 = [float(np.abs(mid[i].astype(int) - mid[i + 1].astype(int)).mean()) for i in (0, 1)]
    assert d01 > 0 and d12 > 0 and max(d01, d12) < 40                                     # a fade, not a cut
    assert marks[0] < ink(sv["boards"][0]["t1"] - 0.1)                                    # the new sheet starts emptier than the finished one before it


# ================================================================================================ 9. local ffmpeg render
def _ff(*args):
    p = subprocess.run([FF, "-hide_banner", *args], capture_output=True)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-500:]
    return p.stderr.decode("utf-8", "replace")


def _ffprobe(path, entries, stream="v:0"):
    out = subprocess.run([FF.replace("ffmpeg", "ffprobe"), "-v", "error", "-select_streams", stream, "-show_entries", "stream=" + entries, "-of", "default=nw=1", path], capture_output=True, text=True).stdout
    return dict(line.split("=", 1) for line in out.strip().splitlines())


def _pcm(path, rate=16000):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, dtype="<f4")


def _png(path, t, crop=None):
    vf = f"crop={crop}" if crop else "null"
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf", vf + ",format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    return raw


needs_clip = pytest.mark.skipif(not os.path.exists(CLIP), reason="the invented test clip is not on this machine")
SECONDS = 20.0


@pytest.fixture(scope="module")
def render(tmp_path_factory):
    if not os.path.exists(CLIP):
        pytest.skip("the invented test clip is not on this machine")
    os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
    work = tmp_path_factory.mktemp("split")
    r = rec(SECONDS)
    p, info = rp.build_many([r], captions="source", layout="split_left", board_ask=ask_ok)
    assert p["layers"]["split"]["boards"] and rp.validate(p) == []
    tl = _timeline(p)
    segs = []
    for c in rr.chunk_plan(tl):
        ct = rr.chunk_timeline(tl, c["lo"], c["hi"])
        out = str(work / f"s{c['k']}.ts")
        rr.render_chunk(ct, 0, c["frames"], out, source=CLIP)
        segs.append(out)
    # a plain recording chunk of the same size: the reference for the SPS and PPS
    plain, _ = rp.build_many([r], captions="source", aspect="16:9")
    ptl = _timeline(plain)
    pct = rr.chunk_timeline(ptl, 0, 1)
    pseg = str(work / "plain.ts")
    rr.render_chunk(pct, 0, 60, pseg, source=CLIP)
    audio = str(work / "a.m4a")
    rr.make_audio(tl, audio, source_of=lambda s: CLIP)
    final = str(work / "final.mp4")
    media.mux_final(segs, audio, final, fps=30)
    return {"plan": p, "tl": tl, "segs": segs, "plain": pseg, "audio": audio, "final": final, "work": work}


@needs_clip
def test_the_render_is_1080p_as_long_as_the_source_and_decodes_clean(render):
    v = _ffprobe(render["final"], "width,height,nb_frames,duration,r_frame_rate")
    assert (int(v["width"]), int(v["height"])) == (1920, 1080) and v["r_frame_rate"] == "30/1"
    assert abs(float(v["duration"]) - render["tl"]["duration"]) <= 1 / 30 + 1e-3 and abs(float(v["duration"]) - SECONDS) <= 1 / 30 + 0.2
    assert int(v["nb_frames"]) == round(render["tl"]["duration"] * 30)
    p = subprocess.run([FF, "-v", "error", "-xerror", "-i", render["final"], "-f", "null", "-"], capture_output=True)
    assert p.returncode == 0 and not p.stderr.strip()


@needs_clip
def test_the_sound_is_the_persons_own_and_near_minus_14_lufs(render):
    a, b = _pcm(CLIP)[:int(SECONDS * 16000)], _pcm(render["final"])[:int(SECONDS * 16000)]
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    # the levelling is one constant gain: the waveforms correlate to the sample, at a delay of the AAC encoder's own priming (a few milliseconds) and no more than one video frame
    def corr(s):
        x, y = a[max(0, s):n + min(0, s)], b[max(0, -s):n - max(0, s)]
        m = min(len(x), len(y))
        return float(np.dot(x[:m], y[:m]) / (np.linalg.norm(x[:m]) * np.linalg.norm(y[:m]) + 1e-9))
    lags = list(range(-480, 481, 8))
    cs = [corr(s) for s in lags]
    assert max(cs) > 0.97 and abs(lags[int(np.argmax(cs))]) <= 16000 // 30
    text = _ff("-nostats", "-i", render["final"], "-af", "ebur128=peak=true", "-f", "null", "-")
    lufs = float(re.findall(r"I:\s+(-?\d+\.\d) LUFS", text)[-1])
    assert -15.0 <= lufs <= -13.0


@needs_clip
def test_every_segment_has_the_same_sps_and_pps_as_a_plain_recording_chunk_and_they_join_by_stream_copy(render):
    ref = rr.parameter_sets(render["plain"])
    assert ref.get(7) and ref.get(8)
    for s in render["segs"]:
        got = rr.parameter_sets(s)
        assert got.get(7) == ref[7] and got.get(8) == ref[8]
    assert len(render["segs"]) >= 2
    # the join is a stream copy: the video packets of the final file are the segments' own (same total frames, no re-encode: the sizes add up)
    total = sum(os.path.getsize(s) for s in render["segs"])
    vsize = os.path.getsize(render["final"])
    assert 0.6 * total < vsize < 1.2 * total


def _gray(path, t, vf):
    """One frame as its luma plane (no colour matrix in the comparison: the render is tagged like every other segment, the original is tagged BT.709)."""
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf", vf + ",format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).astype(int)


@needs_clip
def test_the_panel_shows_the_source_frame_at_the_mapped_time(render):
    g = render["tl"]["split"]["geo"]["panel"]
    crop = render["tl"]["split"]["panels"]["R1"]
    assert crop["mode"] == "fill"
    px, py, pw, ph = g["x"] + 40, g["y"] + 40, g["w"] - 80, int(g["h"] * 0.6)             # inside the frame edges and above the caption band (R418: the captions overlay the lower third of the picture)
    ref = f"scale={g['w']}:{g['h']}:flags=lanczos,crop={pw}:{ph}:40:40"                    # the WHOLE source frame scaled to the panel: no crop
    for t in (2.0, 7.0, 13.4):
        got = _gray(render["final"], t, f"crop={pw}:{ph}:{px}:{py}")
        d_same = min(float(np.abs(got - _gray(CLIP, t + e, ref)).mean()) for e in (-1 / 30, 0.0, 1 / 30))
        d_other = min(float(np.abs(got - _gray(CLIP, t + e, ref)).mean()) for e in (-3.0, -2.0, -1.0, 1.0, 2.0, 3.0))
        # it is THIS moment of the recording: nearer to an independent cut of the original at that time than to any moment 1 to 3 s away (a lanczos edge and a CRF 20 encode of a hard test pattern are not bit-exact)
        assert d_same < 8.0 and d_other > d_same * 1.15, (t, d_same, d_other)


@needs_clip
def test_the_boards_draw_in_step_and_the_headline_stays_clear_of_the_panel(render):
    g = render["tl"]["split"]["geo"]
    bd, pn, hl = g["board"], g["panel"], g["headline"]
    bx, by, bw, bh = bd["x"], bd["y"], bd["w"], bd["h"]
    sp = render["plan"]["layers"]["split"]["boards"]
    paper = np.array([251, 249, 244])
    share = []
    for t in (0.3, 2.5, 5.0, 8.0, 10.0):                                                    # inside board 1 (0 to 11.5 s)
        im = np.frombuffer(_png(render["final"], t, f"{bw - 80}:{bh - 80}:{bx + 40}:{by + 40}"), np.uint8).reshape(bh - 80, bw - 80, 3).astype(int)
        share.append(float((np.abs(im - paper).max(axis=2) > 40).mean()))                   # the share of the card that is not paper: ink and the pen's own tip
    assert share[0] < 0.03 and share[-1] > share[0] + 0.01                                   # an empty sheet when the board opens, drawn on by the time the words are said (the pure test counts ink without the tip, frame by frame)
    assert share[-1] > share[1] - 0.01
    # the headline sits over the board column only: the band between its last row and the board card is flat background, and no headline ink is over the panel
    band = np.frombuffer(_png(render["final"], 6.0, f"{bw}:6:{bx}:{by - 14}"), np.uint8).reshape(6, bw, 3).astype(int)
    assert float(band.std(axis=(0, 1)).max()) < 12.0
    assert hl["y"] + hl["h"] < by and hl["x"] == bx
    assert not (hl["x"] < pn["x"] + pn["w"] and pn["x"] < hl["x"] + hl["w"])
    # R418: the panel is flush with the frame (its top, bottom and outer side edges ARE the frame's): its corner pixels are the picture, not the background, and no background row is left above or below it
    bgc = np.array(rs.LOOKS["paper"]["bg_top"])
    assert pn["y"] == 0 and pn["y"] + pn["h"] == 1080 and pn["x"] == 0
    for cx, cy in ((pn["x"], 0), (pn["x"] + pn["w"] - 2, 0), (pn["x"], 1078), (pn["x"] + pn["w"] - 2, 1078)):
        c = np.frombuffer(_png(render["final"], 6.0, f"2:2:{cx}:{cy}"), np.uint8).reshape(2, 2, 3).astype(int)
        assert float(np.abs(c.mean(axis=(0, 1)) - bgc).max()) > 25, (cx, cy)


# ================================================================================================ 10. one set of names with the questions (R338), the panel motion, the reusable pieces
def test_the_answer_to_the_layout_question_and_the_typed_wish_are_the_same_fields():
    from common import ask_effect
    side = ask_effect.patch_edit(None, [{"id": "layout", "option": "side_by_side"}])
    assert side["layout"] == "split_left" and side["orientation"] == "landscape" and side["spine"] == "recording"   # "side by side landscape": split, the recording on the left by default
    full = ask_effect.patch_edit(None, [{"id": "layout", "option": "full_landscape"}])
    assert full["layout"] == "full" and full["orientation"] == "landscape"
    vert = ask_effect.patch_edit(None, [{"id": "layout", "option": "full_vertical"}])
    assert vert["layout"] == "full" and vert["orientation"] == "portrait"
    assert edit_intent.LAYOUTS == ("split_left", "split_right", "full") and edit_intent.ORIENTATIONS == ("landscape", "portrait", "square")
    # an offered option is one the engine delivers: side by side -> a split plan, 16:9; full landscape -> the recording in a landscape frame; full vertical -> vertical
    p, _ = rp.build_many([rec()], captions="source", layout=side["layout"], orientation=side["orientation"], aspect="9:16")
    assert p["aspect"] == "16:9" and p["layers"]["split"]["side"] == "left"
    p, _ = rp.build_many([rec()], captions="source", layout=full["layout"], orientation=full["orientation"], aspect="9:16")
    assert p["aspect"] == "16:9" and "split" not in p["layers"] and "layout" not in p
    p, _ = rp.build_many([rec()], captions="source", layout=vert["layout"], orientation=vert["orientation"], aspect="16:9")
    assert p["aspect"] == "9:16" and "split" not in p["layers"]


def test_the_panel_motion_is_typed_eased_a_pure_function_of_the_videos_time_and_never_crops():
    a = rs.PanelAnim()
    z0, r0 = a.at(0.0)
    zm, rm = a.at(a.period_s / 2)
    assert abs(z0 - 1.0) < 1e-9 and abs(zm - (1.0 - a.zoom)) < 1e-9 and r0 == 0.0 and rm == 0.0          # starts at rest, the card smallest half a period in
    ts = [i * 0.1 for i in range(0, 321)]
    zs = [a.at(t)[0] for t in ts]
    assert max(zs) <= 1.0 + 1e-9 and min(zs) >= 1.0 - a.zoom - 1e-9 and a.max_scale == 1.0                  # the card never grows past its place and is never cut: only the whole card is scaled
    assert max(abs(zs[i + 1] - zs[i]) for i in range(len(zs) - 1)) < 0.004                                  # slow
    assert rs.PanelAnim.of({"zoom": 9, "rotate_deg": -4, "period_s": 1}) == rs.PanelAnim(0.08, 0.0, 6.0) and rs.PanelAnim.of("x") is None and rs.PanelAnim.of({}) == rs.PanelAnim()
    sc = a.expr(12.5)
    assert "t+12.500000" in sc and "cos(" in sc      # a chunk's clock starts at 0: its place in the video is added, so cuts into chunks change nothing
    assert "motion" not in plan_of()[0]["layers"]["split"]                                                        # asked for nothing, nothing moves
    moving, _ = rp.build_many([rec()], captions="source", layout="split_left", motion=True)
    assert moving["layers"]["split"]["motion"] == a.to_dict() and rp.validate(moving) == []
    tl = _timeline(moving)
    assert tl["split"]["motion"] == a.to_dict() and all(rr.chunk_timeline(tl, k, k + 1)["split"]["motion"] == a.to_dict() for k in range(len(tl["scenes"])))
    assert {c["hash"] for c in rr.chunk_plan(tl)}.isdisjoint({c["hash"] for c in rr.chunk_plan(_timeline(plan_of()[0]))})   # a moving panel is another picture
    bad = copy.deepcopy(moving)
    bad["layers"]["split"]["motion"] = "spin"
    assert any("motion" in e for e in rs.validate(bad))


def test_the_pieces_take_typed_arguments_a_composer_can_call():
    g = rs.geometry("right", False)
    r = rs.Region.of(g["panel"])
    assert r.scaled(0.5) == (int(round(r.x * 0.5)) // 2 * 2, int(round(r.y * 0.5)) // 2 * 2, int(round(r.w * 0.5)) // 2 * 2, int(round(r.h * 0.5)) // 2 * 2)
    props = {"src_start": 0.0, "frames": 30, "fit": "fill"}
    fill = rs.panel_graph(props, {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, 568, 1008, 30, "p0")
    assert fill == "[0:v]fps=30:start_time=0,scale=568:1008:flags=lanczos[p0]" or (fill.startswith("[0:v]fps=30:start_time=0,scale=568:1008:flags=lanczos") and fill.endswith("[p0]"))
    assert "crop" not in fill and "rotate" not in fill                                                         # the whole picture: no crop filter at all
    fit = rs.panel_graph(props, {"mode": "fit"}, 826, 856, 30, "p0")
    assert "gblur" in fit and "crop=" not in fit.split("gblur")[0].split(";")[0]                               # a picture of another shape: whole, over its blurred copy
    moving = rs.segment_graph(props, {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, (56, 36, 568, 1008), seconds=2.0, fade_at=None, tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"}, anim=rs.PanelAnim(), t0=12.5)
    still = rs.segment_graph(props, {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, (56, 36, 568, 1008), seconds=2.0, fade_at=None, tags={"range": "tv", "color_primaries": "bt709", "color_trc": "bt709", "colorspace": "bt709"})
    assert "eval=frame" in moving and "overlay_w" in moving and "t+12.500000" in moving and "crop=" not in moving and "rotate" not in moving
    assert "eval=frame" not in still and "overlay=x=56:y=36" in still
    track = rs.BoardTrack([], rs.Region(930, 168, 934, 856), 960)
    assert (track.w, track.h) == (466, 428)                                                                         # a Region (or its dict) is all a board needs to know about where it is
