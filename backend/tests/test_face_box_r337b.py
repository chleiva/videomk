"""R337b: the speaker's head box for the split layout's crop (engine/face_box.py): found ONCE per recording at understand time, stored as `source.face`, never at render time. USD 0.

Pure parts always run; the detector parts need onnxruntime (not in the repo venv: they run with `PYTHONPATH=<a folder with onnxruntime>` and are skipped otherwise) and use only public-domain pictures: two official NASA
astronaut portraits from the NASA Image and Video Library (nasa_id jsc2025e078605_alt and jsc2016e096719; a work of the US government, no copyright), never a person's own recording."""
import copy
import hashlib
import json
import os

import numpy as np
import pytest

from engine import face_box as fb
from engine import recording_plan as rp
from engine import recording_render as rr
from engine import recording_split as rs

HERE = os.path.dirname(os.path.abspath(__file__))
FACE = os.path.join(HERE, "fixtures", "face")
SESSION = fb.load_session()
needs_ort = pytest.mark.skipif(SESSION is None, reason="onnxruntime is not installed here")


def _img(name):
    from PIL import Image
    return np.asarray(Image.open(os.path.join(FACE, name)).convert("RGB"))


def test_the_model_and_its_licence_are_in_the_repo_and_are_mit():
    d = os.path.dirname(fb.MODEL_PATH)
    assert os.path.getsize(fb.MODEL_PATH) == 232589 and os.path.getsize(fb.MODEL_PATH) < 300_000
    lic = open(os.path.join(d, "LICENSE-MIT.txt"), encoding="utf-8").read()
    assert lic.startswith("MIT License") and "Shiqi Yu" in lic and "Permission is hereby granted, free of charge" in lic
    assert "MIT" in open(os.path.join(d, "README.txt"), encoding="utf-8").read()
    assert hashlib.sha256(open(fb.MODEL_PATH, "rb").read()).hexdigest() == "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"   # the weights as published in opencv_zoo (a changed file is a different model: its licence must be read again)


def test_a_face_is_cleaned_to_shares_inside_the_picture_or_dropped():
    ok = {"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.15, "n": 4}
    assert fb.clean_face(ok) == ok and fb.clean_face({**ok, "n": True}) == {"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.15}
    for bad in (None, "x", {}, {"cx": 0.5}, {**ok, "w": 0}, {**ok, "cx": 1.4}, {**ok, "cy": float("nan")}, {**ok, "w": 1.2}, {**ok, "cx": 0.99, "w": 0.4}, {**ok, "h": "tall"}):
        assert fb.clean_face(bad) is None


def test_the_decoding_and_the_suppression_follow_the_detectors_own_rules():
    outs = [np.zeros((1, n, 1), np.float32) for n in (6400, 1600, 400)] + [np.zeros((1, n, 1), np.float32) for n in (6400, 1600, 400)] + [np.zeros((1, n, 4), np.float32) for n in (6400, 1600, 400)] + [np.zeros((1, n, 10), np.float32) for n in (6400, 1600, 400)]
    i = 10 * 80 + 20                                              # stride 8: row 10, column 20
    outs[0][0, i, 0], outs[3][0, i, 0] = 0.9, 0.9
    outs[6][0, i] = [0.5, 0.5, np.log(4.0), np.log(6.0)]        # centre (20.5, 10.5) cells, 4 x 6 cells wide
    boxes = fb.decode(outs)
    assert len(boxes) == 1
    x1, y1, x2, y2, sc = boxes[0]
    assert (x1, y1, x2, y2) == pytest.approx((20.5 * 8 - 16, 10.5 * 8 - 24, 20.5 * 8 + 16, 10.5 * 8 + 24)) and sc == pytest.approx(0.9)
    assert fb.decode([np.zeros_like(o) for o in outs]) == []
    near = [(0, 0, 10, 10, 0.9), (1, 1, 11, 11, 0.8), (50, 50, 60, 60, 0.7)]
    assert fb.nms(near) == [near[0], near[2]]


def test_a_picture_that_is_not_a_picture_or_has_no_session_gives_no_face():
    class Boom:
        def get_inputs(self):
            raise RuntimeError("x")
    assert fb.speaker_face([np.zeros((10, 10, 3), np.uint8)], Boom()) is None                   # a frame that cannot be read is one frame fewer, never an error
    assert fb.speaker_face([], Boom()) is None
    assert fb.load_session("/nonexistent/model.onnx") is None                                    # no detector: today's crop


@needs_ort
@pytest.mark.parametrize("name", ["meir.jpg", "nog.jpg"])
def test_the_detector_finds_the_head_of_a_public_domain_portrait(name):
    a = _img(name)
    faces = fb.detect(a, SESSION)
    assert len(faces) == 1 and 0.38 < faces[0]["cx"] < 0.62 and 0.10 < faces[0]["cy"] < 0.32 and 0.08 < faces[0]["w"] < 0.25 and faces[0]["score"] > 0.8
    assert all(type(v) is float for v in faces[0].values())                                      # plain numbers: they go into recording.json


@needs_ort
def test_the_speaker_face_is_the_median_over_the_frames_and_none_without_a_face():
    a = _img("meir.jpg")
    h, w = a.shape[:2]
    frames = [a, a[: int(h * 0.9)], a[int(h * 0.05):], np.full((300, 300, 3), 120, np.uint8)]    # one frame has no face at all
    f = fb.speaker_face(frames, SESSION)
    assert f and f["n"] == 3 and 0.40 < f["cx"] < 0.62 and 0.10 < f["cy"] < 0.32 and fb.clean_face(f) == f
    assert fb.speaker_face([np.full((300, 300, 3), 120, np.uint8)] * 3, SESSION) is None
    assert fb.speaker_face([a], SESSION)["n"] == 1                                               # one frame is enough when it is the only one looked at
    big = np.asarray(__import__("PIL.Image", fromlist=["x"]).fromarray(a).resize((1080, 1350)))
    assert fb.speaker_face([big], SESSION)                                                       # another size: the same head


def _vertical_selfie_of(name):
    """A 9:16 'selfie' made from a portrait: its head sits where a phone selfie's does (the upper half); the recording's own frame, for the panel-crop proof."""
    a = _img(name)
    h, w = a.shape[:2]
    cw = int(h * 9 / 16)
    x0 = max(0, int(w * 0.52 - cw / 2))
    return a[:, x0:x0 + cw]


@needs_ort
@pytest.mark.parametrize("name", ["meir.jpg", "nog.jpg"])
def test_with_a_face_the_panel_crop_keeps_the_whole_head_where_the_blind_crop_may_not(name):
    sel = _vertical_selfie_of(name)
    h, w = sel.shape[:2]
    face = fb.speaker_face([sel], SESSION)
    assert face
    pw, ph = 826, 700                                                                            # the panel with captions under it: the crop keeps 48 % of the height
    blind = rs.panel_crop(w, h, pw, ph)
    aware = rs.panel_crop(w, h, pw, ph, face)
    assert aware["mode"] == "fill" and aware["y"] <= face["cy"] - face["h"] / 2 - 0.03 + 1e-9 and aware["y"] + aware["h"] >= face["cy"] + face["h"] / 2 + 0.03 - 1e-9   # the head is inside the window with room
    assert blind["mode"] == "fill" and (0 <= blind["y"] <= 0.1)
    # a head lower in the frame (a person sitting back): the blind window would cut it, the aware one follows it
    lower = {"cx": 0.5, "cy": 0.52, "w": 0.2, "h": 0.12, "n": 3}
    b2, a2 = rs.panel_crop(w, h, pw, ph), rs.panel_crop(w, h, pw, ph, lower)
    assert not (b2["y"] <= 0.52 - 0.06 and b2["y"] + b2["h"] >= 0.52 + 0.06) and a2["mode"] == "fill" and a2["y"] <= 0.52 - 0.06 and a2["y"] + a2["h"] >= 0.52 + 0.06


def _rec(face=None):
    from tests.test_recording_split_r337 import rec
    r = rec()
    if face is not None:
        r["source"]["face"] = face
    return r


def test_a_face_in_recording_json_reaches_the_plan_the_timeline_and_the_crop_and_nothing_changes_without_one():
    plain, _ = rp.build_many([_rec()], captions="source", layout="split_left")
    assert "face" not in plain["sources"][0]
    face = {"cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.12, "n": 3}                                   # a head low in the frame
    p, _ = rp.build_many([_rec(face)], captions="source", layout="split_left")
    assert p["sources"][0]["face"] == face and rp.validate(p) == []
    junk, _ = rp.build_many([_rec({"cx": 7, "cy": 0.5, "w": 0.2, "h": 0.12})], captions="source", layout="split_left")
    assert "face" not in junk["sources"][0]                                                        # a broken box is dropped, not trusted

    def tl(plan):
        plan = copy.deepcopy(plan)
        plan["frame"] = {"aspect": "16:9", "resolution": "1080p"}
        return rr.build_timeline(plan, video_id="v", width=1920, height=1080, frame=plan["frame"])
    a, b = tl(plain), tl(p)
    assert a["split"]["panels"]["R1"] != b["split"]["panels"]["R1"] and b["split"]["panels"]["R1"]["y"] > a["split"]["panels"]["R1"]["y"]   # the window follows the head down
    assert [c["hash"] for c in rr.chunk_plan(a)] != [c["hash"] for c in rr.chunk_plan(b)]
    full, _ = rp.build_many([_rec(face)], captions="source", aspect="9:16")
    assert rr.build_timeline({**full, "frame": {"aspect": "9:16", "resolution": "1080p"}}, video_id="v", width=1080, height=1920, frame={"aspect": "9:16", "resolution": "1080p"})["scenes"]   # a plan that is not split ignores it


def test_the_digests_face_reaches_recording_json_only_when_it_is_clean():
    from common import understand as U
    item = {"dur": 64.12, "w": 1080, "h": 1920, "rot": 0, "aud": True}
    words = {"language": "es", "words": [[1.0, 1.5, "hola", "S1"]]}
    face = {"cx": 0.5, "cy": 0.28, "w": 0.2, "h": 0.12, "n": 5}
    assert U.recording_doc("i", item, "b", "k", words, face=face)["source"]["face"] == face
    assert "face" not in U.recording_doc("i", item, "b", "k", words)["source"] and "face" not in U.recording_doc("i", item, "b", "k", words, face={"cx": 3})["source"]
    plain = U.recording_doc("i", item, "b", "k", words)
    assert json.dumps(plain, sort_keys=True) == json.dumps(U.recording_doc("i", item, "b", "k", words, face=None), sort_keys=True)   # a recording without a face is exactly what it was
