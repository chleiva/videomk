"""R344, the cut-out of the person (engine/matting.py, the matte hooks of engine/recording_split.py, the typed `edit.cutout`; design: docs/VIDEO_MATTING_R344.md).

No AWS, no model call, no network, USD 0. Every picture is the INVENTED figure of scripts/matting_invented_clip.py (a drawn person on a cluttered or flat-green backdrop): no real person, no real recording.
The one neural part (MediaPipe selfie segmentation through LiteRT) runs locally on that figure; its tests skip when `ai_edge_litert` is not installed.
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys

import numpy as np
import pytest

from common import edit_intent, edit_split, intake
from engine import media
from engine import recording_plan as rp
from engine import recording_render as rr
from engine import recording_split as rs

HERE = os.path.dirname(__file__)
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "edit_director")
REC = json.load(open(os.path.join(FIX, "recording_bread_es.json"), encoding="utf-8"))
FF = media.ffmpeg_bin()
HAVE_LITERT = importlib.util.find_spec("ai_edge_litert") is not None or importlib.util.find_spec("tflite_runtime") is not None
needs_litert = pytest.mark.skipif(not HAVE_LITERT, reason="ai-edge-litert is not installed on this machine")
SECONDS = 9.0


def _load_clip_script():
    spec = importlib.util.spec_from_file_location("matting_invented_clip", os.path.join(ROOT, "scripts", "matting_invented_clip.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("matting_clips")
    m = _load_clip_script()
    out = {}
    for kind in ("busy", "green"):
        fr = list(m.frames(270, 480, SECONDS, 30, kind, 7))
        out[kind] = str(d / f"{kind}.mp4")
        out[kind + "_truth"] = str(d / f"{kind}_truth.mp4")
        m.write(out[kind], 270, 480, 30, (f[0] for f in fr))
        m.write(out[kind + "_truth"], 270, 480, 30, (f[1] for f in fr), gray=True)
    out["dir"] = str(d)
    return out


def _gray_frames(path, size=None, start=0.0, n=None):
    vf = f"scale={size[0]}:{size[1]}:flags=bilinear,format=gray" if size else "format=gray"
    cmd = [FF, "-v", "error", "-ss", f"{start:.3f}", "-i", path] + (["-frames:v", str(n)] if n else []) + ["-vf", vf, "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    info = rs_probe(path)
    w, h = size if size else (info["w"], info["h"])
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


def rs_probe(path):
    from engine import matting
    return matting.probe(path)


def iou(a, b, thr=128):
    a, b = a >= thr, b >= thr
    return float((a & b).sum() / max(1, (a | b).sum()))


# ================================================================================================ 1. the typed field
def test_cutout_is_a_typed_field_off_by_default_and_present_only_when_asked():
    assert edit_split.CUTOUTS == ("off", "key", "person")
    assert [edit_split.clean_cutout(v) for v in ("person", "KEY", "off", None, 7, "green screen", "nonsense", "background removal")] == ["person", "key", "off", "off", "off", "key", "off", "person"]
    out = {}
    edit_split.clean_into({"layout": "split"}, out)
    assert "cutout" not in out and out == {"layout": "split_left"}                       # nothing said: the key is absent, the edit object is exactly what it was
    edit_split.clean_into({"layout": "split", "cutout": "person"}, out)
    assert out["cutout"] == "person"
    assert edit_split.fields_of({"cutout": "off", "layout": "full"}) == {"layout": "full"}
    assert edit_split.fields_of({"cutout": "key"}) == {"cutout": "key"}


def test_the_request_check_schema_names_the_field_and_the_edit_intent_carries_it():
    assert '"cutout": "off|key|person"|null' in intake._EDIT_SHAPE and '"cutout"' in intake._EDIT_READ
    e = edit_intent.clean({"layout": "split_left", "cutout": "person", "spine": "recording"})
    assert e and e.get("cutout") == "person" and e.get("layout") == "split_left"
    e2 = edit_intent.clean({"layout": "split_left", "spine": "recording"})
    assert e2 and "cutout" not in e2


def test_no_planner_or_writer_prompt_learned_a_cutout_rule():
    here = os.path.join(ROOT, "lambdas")
    hits = []
    for dp, _dn, fns in os.walk(here):
        for fn in fns:
            if fn.endswith(".py") and "prompt" in fn.lower():
                if "cutout" in open(os.path.join(dp, fn), encoding="utf-8").read():
                    hits.append(fn)
    assert hits == []


# ================================================================================================ 2. compositing in pixels
def test_matte_over_is_the_person_where_alpha_is_full_the_ground_where_it_is_zero_and_never_crops():
    bg = np.zeros((100, 160, 3), np.uint8)
    panel = np.full((60, 30, 3), 200, np.uint8)
    alpha = np.zeros((60, 30), np.uint8)
    alpha[:, 15:] = 255
    out = rs.matte_over(bg, panel, alpha, (40, 20), choke=0.0)
    assert out.shape == bg.shape and out[50, 40 + 5].tolist() == [0, 0, 0] and out[50, 40 + 20].tolist() == [200, 200, 200]
    assert out[:20].sum() == 0 and out[:, :40].sum() == 0 and out[:, 70:].sum() == 0 and out[80:].sum() == 0   # only the panel's own rectangle is touched: nothing outside it, nothing of it left out
    half = rs.matte_over(bg, panel, np.full((60, 30), 128, np.uint8), (0, 0), choke=0.0)
    assert abs(int(half[10, 10, 0]) - 100) <= 1                                                            # a soft edge is a blend, not a switch
    choked = rs.matte_over(bg, panel, np.full((60, 30), 12, np.uint8), (0, 0), choke=0.08)
    assert choked[10, 10, 0] == 0                                                                           # the choke drops the faint fringe
    off = rs.matte_over(bg, panel, alpha, (150, 90))                                                       # partly outside the frame: clipped, no error
    assert off.shape == bg.shape


# ================================================================================================ 3. key mode (no model)
def test_the_key_colour_is_sampled_from_the_corners_and_a_busy_backdrop_is_refused(clips):
    from engine import matting
    rgb, spread = matting.corner_color(clips["green"])
    assert abs(rgb[0] - 16) < 14 and abs(rgb[1] - 189) < 14 and abs(rgb[2] - 52) < 14 and spread < 20
    with pytest.raises(matting.MattingError):
        matting.key_alpha(clips["busy"], os.path.join(clips["dir"], "refused.mp4"))
    assert matting.despill_chain((16, 189, 52)).startswith("despill=type=green") and matting.despill_chain((20, 40, 200)).startswith("despill=type=blue")
    assert matting.despill_chain((200, 200, 200)) == ""


def test_the_green_screen_key_matches_the_known_silhouette(clips):
    from engine import matting
    out = os.path.join(clips["dir"], "key_alpha.mp4")
    st = matting.key_alpha(clips["green"], out)
    assert st["mode"] == "key" and st["size"] == [270, 480]
    m = _gray_frames(out)
    t = _gray_frames(clips["green_truth"])
    assert m.shape == t.shape == (int(SECONDS * 30), 480, 270)                                              # one mask frame per source frame
    scores = [iou(m[i], t[i]) for i in range(0, len(m), 15)]
    assert min(scores) > 0.95, scores
    assert m.max() == 255 and m.min() == 0


def test_the_key_chunk_span_is_frame_aligned_with_the_full_run(clips):
    from engine import matting
    a = os.path.join(clips["dir"], "key_span.mp4")
    matting.key_alpha(clips["green"], a, start=3.0, duration=2.0)
    span = _gray_frames(a)
    full = _gray_frames(os.path.join(clips["dir"], "key_alpha.mp4"))
    assert len(span) == 60
    assert float(np.abs(span[10].astype(int) - full[100].astype(int)).mean()) < 2.0


# ================================================================================================ 4. person mode (the model)
@needs_litert
def test_the_person_alpha_follows_the_figure_frame_by_frame(clips):
    from engine import matting
    out = os.path.join(clips["dir"], "person_alpha.mp4")
    st = matting.alpha_video(clips["busy"], out)
    assert st["frames"] == int(SECONDS * 30) and st["model"] == "selfie_segmenter.tflite" and st["size"] == [270, 480]
    m = _gray_frames(out)
    t = _gray_frames(clips["busy_truth"])
    assert m.shape == t.shape
    scores = [iou(m[i], t[i]) for i in range(0, len(m), 10)]
    assert float(np.mean(scores)) > 0.80 and float(np.median(scores)) > 0.90, scores                                      # a drawn figure is far from the photos the model was trained on: a floor, not a claim
    assert m[:, :4].mean() < 40 and m.max() == 255                                                           # the picture's edge strip is background (the figure stands in the middle)


@needs_litert
def test_smoothing_cuts_flicker_and_a_chunk_computes_its_own_span(clips):
    from engine import matting
    d = clips["dir"]
    matting.alpha_video(clips["busy"], os.path.join(d, "p_s0.mp4"), smooth=0.0)
    matting.alpha_video(clips["busy"], os.path.join(d, "p_s6.mp4"))
    raw, sm = _gray_frames(os.path.join(d, "p_s0.mp4")).astype(np.float32), _gray_frames(os.path.join(d, "p_s6.mp4")).astype(np.float32)
    assert np.abs(np.diff(sm, axis=0)).mean() < np.abs(np.diff(raw, axis=0)).mean()                          # less frame-to-frame change than the raw per-frame model
    matting.alpha_video(clips["busy"], os.path.join(d, "p_chunk.mp4"), start=4.0, duration=2.0)
    ch = _gray_frames(os.path.join(d, "p_chunk.mp4")).astype(np.float32)
    assert len(ch) == 60
    join = float(np.abs(ch[:6] - sm[120:126]).mean()) / 255.0                                                # the first frames of a chunk against the same frames of the continuous run
    assert join < 0.02, join


def test_the_runtime_is_imported_only_when_a_mask_is_made():
    code = "import sys; sys.path[:0]=['lambdas', '.']; import engine.matting, engine.recording_split; print(any(m.startswith(('ai_edge_litert', 'tflite_runtime', 'cv2', 'scipy', 'onnxruntime')) for m in sys.modules))"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.stdout.strip().endswith("False"), r.stderr[-400:]


def test_the_bundled_model_and_its_licence_are_there_and_small():
    d = os.path.join(ROOT, "lambdas", "engine", "assets", "selfie")
    names = sorted(os.listdir(d))
    assert names == ["LICENSE-APACHE-2.0.txt", "NOTICE.txt", "selfie_multiclass_256x256.tflite", "selfie_segmenter.tflite", "selfie_segmenter_landscape.tflite"]   # R491: the multiclass model of the v2 matte (16 MB, checked in test_cutout_quality_r491)
    assert sum(os.path.getsize(os.path.join(d, n)) for n in names if "multiclass" not in n) < 600_000
    assert "Apache License" in open(os.path.join(d, "LICENSE-APACHE-2.0.txt")).read(200)


def test_the_layer_that_carries_the_runtime_is_separate_and_pinned():
    d = os.path.join(ROOT, "layers", "matting_deps")
    assert open(os.path.join(d, "requirements-nodeps.txt")).read().strip() == "ai-edge-litert==2.4.1"
    assert os.access(os.path.join(d, "prune.sh"), os.X_OK)
    assert "ai-edge-litert" not in open(os.path.join(ROOT, "layers", "engine_deps", "requirements.txt")).read()   # engine_deps (every engine Lambda) stays as it was


# ================================================================================================ 5. plan and render
def rec(duration, w=270, h=480):
    r = copy.deepcopy(REC)
    r["screened"] = True
    r["source"] = {**r["source"], "item": "x", "s3": {"bucket": "b", "key": "k"}, "rotation": 0, "w": w, "h": h}
    r["words"] = [x for x in r["words"] if x[1] <= duration - 0.2]
    r["source"]["duration"] = duration
    return r


def _timeline(p):
    p = copy.deepcopy(p)
    p["frame"] = {"aspect": "16:9", "resolution": "720p"}
    return rr.build_timeline(p, video_id="v", width=1280, height=720, frame=p["frame"])


def _plan(cutout):
    os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
    p, _ = rp.build_many([rec(SECONDS)], captions=None, layout="split_left", cutout=cutout)
    return p


def test_the_cutout_goes_plan_to_timeline_to_chunk_and_changes_only_that_hash():
    off, key = _plan(None), _plan("key")
    assert "cutout" not in off["layers"]["split"] and off["layers"]["split"]["look"] == "paper"
    assert key["layers"]["split"]["cutout"] == "key" and key["layers"]["split"]["look"] == "neon" and rp.validate(key) == [] and rs.validate(key) == []
    toff, tkey = _timeline(off), _timeline(key)
    assert "cutout" not in toff["split"] and tkey["split"]["cutout"] == "key"
    cto, ctk = rr.chunk_timeline(toff, 0, 1), rr.chunk_timeline(tkey, 0, 1)
    assert "cutout" not in cto["split"] and ctk["split"]["cutout"] == "key"
    bad = copy.deepcopy(key)
    bad["layers"]["split"]["cutout"] = "magic"
    assert "split: cutout" in rs.validate(bad)
    assert _plan("person")["layers"]["split"]["cutout"] == "person" and _plan("off")["layers"]["split"].get("cutout") is None


def test_a_plain_split_graph_is_exactly_what_it_was_and_the_matte_graph_adds_one_input():
    props = {"src": "s", "src_start": 0.0, "frames": 60, "w": 270, "h": 480}
    tags = rr.reference_tags()
    args = dict(seconds=2.0, fade_at=None, tags=tags, fps=30)
    plain = rs.segment_graph(props, {"mode": "fill"}, (50, 36, 300, 500), **args)
    assert "[2:v]" in plain and "3:v" not in plain and "alphamerge[pan0]" in plain
    mat = rs.segment_graph(props, {"mode": "fill"}, (50, 36, 300, 500), matte={"despill": "despill=type=green:mix=0.5:expand=0.1"}, **args)
    assert "[3:v]" in mat and "[2:v]" not in mat and "despill=type=green" in mat and "[p1][mkm]alphamerge[pan0]" in mat and "lut=y=" in mat


def _render_one(tl, clip, out, frames=45):
    ct = rr.chunk_timeline(tl, 0, 1)
    os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
    return rr.render_chunk(ct, 0, frames, out, source=clip)


def _still(path, t, crop):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-ss", f"{t:.3f}", "-frames:v", "1", "-vf", f"crop={crop},format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    w, h = (int(x) for x in crop.split(":")[:2])
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3)


def test_the_green_screen_person_stands_on_black_in_a_real_render(clips, tmp_path):
    key, off = _plan("key"), _plan(None)
    tl_k, tl_o = _timeline(key), _timeline(off)
    geo = tl_k["split"]["geo"]["panel"]
    s = 1280 / 1920.0
    px, py, pw, ph = (int(round(geo[k] * s)) for k in ("x", "y", "w", "h"))
    ok, oo = str(tmp_path / "k.ts"), str(tmp_path / "o.ts")
    res = _render_one(tl_k, clips["green"], ok)
    _render_one(tl_o, clips["green"], oo)
    assert res.get("cutout") == "key" and "cutout" not in (rr.render_chunk and {})
    crop = f"{(pw - 8) // 2 * 2}:{(ph - 8) // 2 * 2}:{px + 4}:{py + 4}"
    k, o = _still(ok, 0.8, crop), _still(oo, 0.8, crop)
    # the plain panel shows the green backdrop (the corner is green); the cut-out shows black there, and the person's shirt (blue) is kept
    assert o[4, 4, 1] > 120 and o[4, 4, 1] > o[4, 4, 0] + 60
    assert k[4, 4].max() < 24
    bottom_mid = k[k.shape[0] - 40, k.shape[1] // 2]
    assert bottom_mid[2] > bottom_mid[0] + 30 and bottom_mid[2] > 80                                         # the shirt, not black
    # no crop: the panel keeps the source's own shape (270 x 480)
    assert abs(pw / ph - 270 / 480) < 0.02
    # the ground around the panel is black in a cut-out video (the lightboard look), not paper
    gx = 1280 - 18   # R418: the panel is flush with the left edge: the ground is read at the top right corner (above the board card, beside the headline column)
    ground = _still(ok, 0.8, f"16:16:{gx}:2")
    assert ground.max() < 12
    assert _still(oo, 0.8, f"16:16:{gx}:2").min() > 150


@needs_litert
def test_the_model_cutout_stands_on_black_in_a_real_render(clips, tmp_path):
    plan = _plan("person")
    tl = _timeline(plan)
    geo = tl["split"]["geo"]["panel"]
    s = 1280 / 1920.0
    px, py, pw, ph = (int(round(geo[k] * s)) for k in ("x", "y", "w", "h"))
    out = str(tmp_path / "p.ts")
    res = _render_one(tl, clips["busy"], out)
    assert res.get("cutout") == "person"
    crop = f"{(pw - 8) // 2 * 2}:{(ph - 8) // 2 * 2}:{px + 4}:{py + 4}"
    still = _still(out, 0.8, crop)
    top_left = still[2:20, 2:20]
    assert top_left.max() < 40                                                                                # the cluttered backdrop is gone from the corner
    assert still[still.shape[0] // 2:].mean() > 30                                                           # the torso is there


def test_when_the_mask_cannot_be_made_the_plain_panel_is_kept(clips, tmp_path, monkeypatch):
    from engine import matting

    def boom(*a, **k):
        raise matting.MattingError("no runtime")
    monkeypatch.setattr(matting, "make_mask", boom)
    tl = _timeline(_plan("person"))
    res = _render_one(tl, clips["busy"], str(tmp_path / "f.ts"), frames=20)
    assert res == {"frames": 20, "split": True}
