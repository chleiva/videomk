"""R491 (docs/CUTOUT_QUALITY_R491.md): a clearly better cut-out of the person (`cutout=person`), behind the knob `cutout_v2_on` (ON on QA, OFF in production).

What the owner saw (4 Dec 2026, QA video 14d44198): a ragged outline, wall kept between the raised arms and the head, a toy and a dark cabinet pane of the room left in the picture (the "black rectangle"), limbs
that flicker. Cause: the 250 KB selfie model at 256 x 144. v2 = Google's multiclass selfie model (Apache-2.0, bundled) + a region clean-up + the edge read from the picture itself (a guided filter).

Deterministic and free: an INVENTED scene (drawn here, no real person, no file) with the exact silhouette as truth and a sloppy low-resolution "model answer" made from it (an edge that sits outside the
person, a blob of wall called person, a pin hole, an outline that jitters from frame to frame). The before/after numbers (edge error, island area, hole area, roughness, flicker) FAIL on the old mask code and
pass on v2. The model itself runs only where `ai_edge_litert` is installed (as test_matting_r344). No AWS, no network, no paid call: USD 0.
"""
import hashlib
import importlib.util
import os
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path[:0] = [p for p in (os.path.join(ROOT, "lambdas"), ROOT) if p not in sys.path]

from common import ai_knobs, plans  # noqa: E402
from engine import matting  # noqa: E402
from engine import recording_split as rs  # noqa: E402

HAVE_LITERT = importlib.util.find_spec("ai_edge_litert") is not None or importlib.util.find_spec("tflite_runtime") is not None
needs_litert = pytest.mark.skipif(not HAVE_LITERT, reason="ai-edge-litert is not installed on this machine")
W, H = 640, 360          # the invented frame (the mask's working size in the test)
MW, MH = 128, 72         # the "model's" size: the same 5:1 as a 1280 px frame and the real 256 px model


# ---------------------------------------------------------------------------------------------- the invented scene
def _scene():
    """-> (rgb uint8 H x W x 3, truth alpha uint8 H x W). A figure with a head, hair, a striped jumper and a RAISED forearm (wall shows between the arm and the head) in a room: a pale wall with camera noise,
    a dark cabinet pane and a patterned toy beside the shoulder."""
    rng = np.random.default_rng(490)
    s = 3
    wall = Image.new("RGB", (W * s, H * s), (226, 222, 214))
    d = ImageDraw.Draw(wall)
    d.rectangle([470 * s, 150 * s, 540 * s, 260 * s], fill=(22, 26, 40))                       # the dark pane of a cabinet door (the owner's "black rectangle")
    d.rectangle([540 * s, 0, 548 * s, H * s], fill=(205, 200, 190))
    for k in range(6):                                                                         # a patterned toy left of the shoulder
        d.ellipse([(120 + 9 * (k % 3)) * s, (236 + 10 * (k // 3)) * s, (128 + 9 * (k % 3)) * s, (244 + 10 * (k // 3)) * s], fill=(150, 90, 40))
    fig = Image.new("RGB", (W * s, H * s), (150, 165, 200))
    fd = ImageDraw.Draw(fig)
    for y in range(0, H * s, 6 * s):                                                           # the jumper's knit
        fd.line([0, y, W * s, y + 40 * s], fill=(128, 146, 186), width=2 * s)
    al = Image.new("L", (W * s, H * s), 0)
    ad = ImageDraw.Draw(al)
    ad.polygon([(170 * s, H * s), (200 * s, 262 * s), (280 * s, 232 * s), (360 * s, 232 * s), (440 * s, 262 * s), (470 * s, H * s)], fill=255)   # torso
    ad.rectangle([296 * s, 190 * s, 344 * s, 240 * s], fill=255)                               # neck
    ad.ellipse([268 * s, 70 * s, 372 * s, 214 * s], fill=255)                                  # head
    ad.line([(440 * s, 300 * s), (452 * s, 150 * s)], fill=255, width=34 * s)                  # the raised forearm
    ad.ellipse([430 * s, 96 * s, 478 * s, 160 * s], fill=255)                                  # the hand
    fd.ellipse([268 * s, 70 * s, 372 * s, 214 * s], fill=(196, 146, 124))                      # face
    fd.rectangle([296 * s, 190 * s, 344 * s, 240 * s], fill=(186, 136, 116))
    fd.pieslice([262 * s, 60 * s, 378 * s, 180 * s], 180, 360, fill=(34, 28, 26))              # hair
    fd.line([(440 * s, 262 * s), (452 * s, 150 * s)], fill=(200, 150, 128), width=34 * s)
    fd.ellipse([430 * s, 96 * s, 478 * s, 160 * s], fill=(204, 154, 132))
    truth = np.asarray(al.resize((W, H), Image.LANCZOS), dtype=np.float32) / 255.0
    f = np.asarray(fig.resize((W, H), Image.LANCZOS), dtype=np.float32)
    b = np.asarray(wall.resize((W, H), Image.LANCZOS), dtype=np.float32)
    rgb = f * truth[..., None] + b * (1 - truth[..., None]) + rng.normal(0, 3.0, (H, W, 3))    # the camera's noise
    return np.clip(rgb, 0, 255).astype(np.uint8), (truth * 255 + 0.5).astype(np.uint8)


def _model_answer(truth, k=0):
    """The sloppy confidence a 256 px model gives for this frame: the truth at 128 x 72, its edge 1 px outside the person, blurred, the wall between the forearm and the head half filled in (the owner's
    leftover wall), a blob of wall called person (the toy), a pin hole in the jumper, and an outline that sits a little differently in every frame `k` (the flicker of a per-frame model)."""
    t = Image.fromarray(truth).resize((MW, MH), Image.BILINEAR)
    t = t.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.0))
    c = np.asarray(t, dtype=np.float32) / 255.0
    rng = np.random.default_rng(1000 + k)
    c = np.clip(c + np.asarray(Image.fromarray((rng.normal(0, 1, (MH // 4, MW // 4)) * 40 + 128).clip(0, 255).astype(np.uint8)).resize((MW, MH), Image.BICUBIC), dtype=np.float32) / 255.0 * 0.5 - 0.25, 0, 1) * (c > 0.02)
    c[47:51, 23:28] = np.maximum(c[47:51, 23:28], 0.9)     # the toy: an island of "person" in the wall
    c[61:63, 63:65] = 0.05                                 # a pin hole in the jumper
    return c.astype(np.float32)


def _old(conf, rgb):
    return matting.refine_edge(matting.to_alpha(conf, (W, H)), rgb)


def _v2(conf, rgb):
    return matting.refine_edge(matting.to_alpha_v2(matting.clean_regions(conf)[0], rgb), rgb)


def _per(m):
    return float((m[1:] != m[:-1]).sum() + (m[:, 1:] != m[:, :-1]).sum())


def measure(fn, frames=6):
    """The before/after numbers of a mask function on the invented scene (a still picture, `frames` model answers): edge error (mean |alpha - truth| within 8 px of the true outline, 0..1), island px (mask
    more than 12 px away from the person), hole px (no mask more than 6 px inside the person), roughness (outline length over the truth's), flicker (mean alpha change between frames, grey levels)."""
    rgb, truth = _scene()
    tf = truth.astype(np.float32) / 255.0
    near = np.asarray(Image.fromarray(truth).filter(ImageFilter.MaxFilter(17)), dtype=np.uint8) > 127
    inner = np.asarray(Image.fromarray(truth).filter(ImageFilter.MinFilter(17)), dtype=np.uint8) > 127
    band = near & ~inner
    far = ~(np.asarray(Image.fromarray(truth).filter(ImageFilter.MaxFilter(25)), dtype=np.uint8) > 127)
    deep = np.asarray(Image.fromarray(truth).filter(ImageFilter.MinFilter(13)), dtype=np.uint8) > 127
    outs = [fn(_model_answer(truth, k), rgb) for k in range(frames)]
    a = np.stack(outs).astype(np.float32)
    return {"edge_error": float(np.mean([np.abs(o / 255.0 - tf)[band].mean() for o in a])),
            "island_px": float(np.mean([((o > 127) & far).sum() for o in a])),
            "hole_px": float(np.mean([((o < 128) & deep).sum() for o in a])),
            "roughness": float(np.mean([_per(o > 127) for o in a]) / _per(truth > 127)),
            "flicker": float(np.abs(np.diff(a, axis=0)).mean()),
            "iou": float(np.mean([((o > 127) & (truth > 127)).sum() / max(1, ((o > 127) | (truth > 127)).sum()) for o in a]))}


@pytest.fixture(scope="module")
def numbers():
    return {"old": measure(_old), "v2": measure(_v2)}


# ---------------------------------------------------------------------------------------------- the before/after metric: fails on the old mask code
LIMITS = {"edge_error": 0.085, "island_px": 0.0, "hole_px": 0.0, "roughness": 1.12, "flicker": 0.75}   # what a v2 mask must reach on the invented scene


def test_the_old_mask_fails_every_quality_limit_and_v2_passes_them(numbers):
    old, v2 = numbers["old"], numbers["v2"]
    print("R491 before/after:", {k: (round(old[k], 3), round(v2[k], 3)) for k in old})
    for name, limit in LIMITS.items():
        assert old[name] > limit, f"the old code is expected to miss {name}: {old[name]:.3f} against the limit {limit}"
        assert v2[name] <= limit, f"v2 misses {name}: {v2[name]:.3f} against the limit {limit}"
    assert v2["iou"] > old["iou"] and v2["iou"] > 0.955


def test_v2_is_better_by_a_clear_margin_not_by_a_hair(numbers):
    old, v2 = numbers["old"], numbers["v2"]
    assert v2["edge_error"] < 0.75 * old["edge_error"]
    assert v2["flicker"] < 0.75 * old["flicker"]
    assert old["island_px"] > 150 and old["hole_px"] > 20


# ---------------------------------------------------------------------------------------------- the pieces
def test_regions_are_labelled_by_connection_even_through_a_spiral():
    m = np.zeros((9, 11), bool)
    m[1, 1:10] = m[1:8, 9] = m[7, 1:10] = m[3:8, 1] = m[3, 1:8] = m[3:6, 7] = True    # one spiral
    m[5, 3:5] = True                                                                   # a separate bar inside it
    lab = matting._labels(m)
    assert set(np.unique(lab[m])) == {int(lab[1, 1]), int(lab[5, 3])} and lab[1, 1] != lab[5, 3]
    assert (lab[~m] == 0).all() and lab[1, 1] == lab[5, 7] == lab[3, 4]


def test_small_islands_go_a_second_big_region_stays_pin_holes_fill_and_the_arm_gap_stays_open():
    c = np.zeros((72, 128), np.float32)
    c[20:72, 40:90] = 1.0            # the person
    c[30:60, 52:60] = 0.0            # the gap between an arm and the body: enclosed, big: real background
    c[40:42, 70:72] = 0.1            # a pin hole
    c[10:14, 5:10] = 0.95            # a small island (a lamp)
    c[5:25, 100:115] = 0.9           # a second big region (a raised hand that enters the frame alone, a second person)
    c[60:66, 2:14] = 0.6             # a medium blob the model is not sure about
    out, info = matting.clean_regions(c)
    assert out[10:14, 5:10].max() == 0.0 and out[60:66, 2:14].max() == 0.0 and info["island"] > 0
    assert (out[5:25, 100:115] == c[5:25, 100:115]).all()
    assert out[40:42, 70:72].min() == 1.0 and info["hole"] > 0
    assert out[30:60, 52:60].max() == 0.0
    keep = np.ones_like(c, bool)
    keep[40:42, 70:72] = False
    assert (out[keep] <= c[keep]).all()                                                # nothing but a pin hole ever grows
    empty, info0 = matting.clean_regions(np.zeros((72, 128), np.float32))
    assert empty.max() == 0.0 and info0 == {"island": 0.0, "hole": 0.0}


def test_the_guided_edge_sits_on_the_picture_edge_and_never_opens_the_person_or_brings_back_the_far_wall():
    rgb, truth = _scene()
    conf = np.asarray(Image.fromarray(truth).resize((MW, MH), Image.BILINEAR).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.0)), dtype=np.float32) / 255.0   # 1 px too wide, blurred
    plain = matting.to_alpha(conf, (W, H))
    guided = matting.to_alpha_v2(conf, rgb)
    tf = truth > 127
    assert ((guided > 127) != tf).sum() < 0.6 * ((plain > 127) != tf).sum()            # far fewer pixels on the wrong side of the true outline
    deep = np.asarray(Image.fromarray(truth).filter(ImageFilter.MinFilter(25)), dtype=np.uint8) > 127
    far = ~(np.asarray(Image.fromarray(truth).filter(ImageFilter.MaxFilter(41)), dtype=np.uint8) > 127)
    assert guided[deep].min() >= 250 and guided[far].max() <= 5
    assert guided.shape == (H, W) and guided.dtype == np.uint8


def test_a_person_the_same_colour_as_the_wall_keeps_the_models_outline():
    rgb = np.full((H, W, 3), 128, np.uint8)
    conf = np.zeros((MH, MW), np.float32)
    conf[20:60, 40:90] = 1.0
    a = matting.to_alpha_v2(conf, rgb)
    b = matting.to_alpha(conf, (W, H))
    assert abs(float((a > 127).sum()) - float((b > 127).sum())) < 0.03 * float((b > 127).sum())


# ---------------------------------------------------------------------------------------------- the knob and its road
def test_the_knob_is_declared_everywhere_on_for_qa_and_off_for_production(monkeypatch):
    assert plans.KNOBS["cutout_v2_on"][:2] == (None, "bool") and "cutout_v2_on" in ai_knobs.BOOL
    assert ai_knobs.set({"cutout_v2_on": True}) == {"cutout_v2_on": True} and ai_knobs.on("cutout_v2_on")
    assert ai_knobs.set({"cutout_v2_on": "yes"}) == {} and not ai_knobs.on("cutout_v2_on")
    feat = open(os.path.join(ROOT, "plans_feature.py")).read()
    assert 'env["PLANS_CUTOUT_V2_DEFAULT"] = "0" if is_prod else "1"' in feat
    adm = open(os.path.join(ROOT, "scripts", "plans_admin.py")).read()
    assert adm.count('os.environ["PLANS_CUTOUT_V2_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2
    src = open(os.path.join(ROOT, "lambdas", "common", "plans.py")).read()
    assert 'out["cutout_v2_on"] = os.environ.get("PLANS_CUTOUT_V2_DEFAULT", "0") == "1"' in src


def test_off_is_the_default_and_the_argument_the_knob_or_the_env_var_turn_it_on(monkeypatch):
    ai_knobs.set({})
    monkeypatch.delenv("CUTOUT_V2", raising=False)
    assert matting.v2_on() is False and matting.v2_on(True) is True
    monkeypatch.setenv("CUTOUT_V2", "1")
    assert matting.v2_on() is True and matting.v2_on(False) is False
    monkeypatch.delenv("CUTOUT_V2")
    ai_knobs.set({"cutout_v2_on": True})
    try:
        assert matting.v2_on() is True
    finally:
        ai_knobs.set({})


def _base():
    """The R344 test module (the same invented recording and plan road)."""
    if "test_matting_r344" not in sys.modules:
        spec = importlib.util.spec_from_file_location("test_matting_r344", os.path.join(ROOT, "tests", "test_matting_r344.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["test_matting_r344"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["test_matting_r344"]


def _plan(cutout, knob):
    base = _base()
    ai_knobs.set({"cutout_v2_on": True} if knob else {})
    try:
        return base._plan(cutout)
    finally:
        ai_knobs.set({})


def test_the_plan_step_writes_the_decision_once_and_it_travels_to_every_chunk_and_its_hash():
    base = _base()
    off, on =_plan("person", False), _plan("person", True)
    assert "matte" not in off["layers"]["split"]                       # knob off: the layer is what it was
    assert on["layers"]["split"]["matte"] == "v2" and base.rp.validate(on) == [] and rs.validate(on) == []
    assert "matte" not in _plan("key", True)["layers"]["split"] and "matte" not in _plan("off", True)["layers"]["split"]
    ai_knobs.set({})                                                   # the timeline and render steps do not read the knob: the plan carries the decision
    t_off, t_on = base._timeline(off), base._timeline(on)
    assert "matte" not in t_off["split"] and t_on["split"]["matte"] == "v2"
    c_off, c_on = base.rr.chunk_timeline(t_off, 0, 1), base.rr.chunk_timeline(t_on, 0, 1)
    assert "matte" not in c_off["split"] and c_on["split"]["matte"] == "v2"
    assert {k: v for k, v in c_on["split"].items() if k != "matte"} == c_off["split"]                      # nothing else about the chunk changes


def test_the_render_chunk_passes_the_plans_decision_to_the_mask(monkeypatch, tmp_path):
    seen = []

    def fake(source, path, mode, **kw):
        seen.append(kw)
        return {"mode": mode, "color": [0, 255, 0]}

    monkeypatch.setattr(matting, "make_mask", fake)
    assert rs.matte_for({"cutout": "person", "matte": "v2"}, "x.mp4", 0.0, 2.0, str(tmp_path))["stats"]["mode"] == "person"
    assert rs.matte_for({"cutout": "person"}, "x.mp4", 0.0, 2.0, str(tmp_path)) is not None
    assert rs.matte_for({"cutout": "key", "matte": "v2"}, "x.mp4", 0.0, 2.0, str(tmp_path)) is not None
    assert [k.get("v2") for k in seen] == [True, None, None]


# ---------------------------------------------------------------------------------------------- the model file and its licence
def test_the_multiclass_model_is_googles_unmodified_file_with_its_notice():
    d = os.path.join(ROOT, "lambdas", "engine", "assets", "selfie")
    p = os.path.join(d, matting.MODELS["multi"][0])
    assert os.path.getsize(p) == 16371837
    assert hashlib.sha256(open(p, "rb").read()).hexdigest() == "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0"
    notice = open(os.path.join(d, "NOTICE.txt")).read()
    assert "selfie_multiclass_256x256.tflite" in notice and "UNMODIFIED" in notice and "Apache License, Version 2.0" in notice
    doc = open(os.path.join(ROOT, "..", "docs", "CUTOUT_QUALITY_R491.md")).read()
    assert "Apache" in doc and "cutout_v2_on" in doc and "credit" in doc


@needs_litert
def test_the_multiclass_model_loads_with_builtin_operators_only_and_separates_person_from_wall():
    from ai_edge_litert.interpreter import Interpreter, OpResolverType
    it = Interpreter(model_path=os.path.join(matting.ASSETS, matting.MODELS["multi"][0]), experimental_op_resolver_type=OpResolverType.BUILTIN_WITHOUT_DEFAULT_DELEGATES)   # the R374 lesson: no custom operator
    it.allocate_tensors()
    assert list(it.get_output_details()[0]["shape"]) == [1, 256, 256, 6]
    seg = matting.Segmenter("multi", 2)
    c = seg.confidence(np.full((144, 256, 3), 128, np.uint8))
    assert c.shape == (144, 256) and c.dtype == np.float32 and 0.0 <= float(c.min()) and float(c.max()) <= 1.0 and float(c.mean()) < 0.2   # a grey frame holds no person


@needs_litert
def test_a_v2_mask_video_follows_the_invented_figure_joins_its_chunks_and_off_is_the_mask_of_before(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("matting_invented_clip", os.path.join(ROOT, "scripts", "matting_invented_clip.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    fr = list(m.frames(270, 480, 4.0, 30, "busy", 7))
    src = str(tmp_path / "busy.mp4")
    m.write(src, 270, 480, 30, (f[0] for f in fr))
    truth = np.stack([np.asarray(f[1]) if not isinstance(f[1], np.ndarray) else f[1] for f in fr])
    truth = truth if truth.ndim == 3 else truth[..., 0]
    monkeypatch.delenv("CUTOUT_V2", raising=False)
    ai_knobs.set({})

    def frames_of(path):
        import subprocess
        from engine import media
        raw = subprocess.run([media.ffmpeg_bin(), "-v", "error", "-i", path, "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 480, 270)

    def iou(a, b):
        a, b = a > 127, b > 127
        return float((a & b).sum() / max(1, (a | b).sum()))

    st1 = matting.alpha_video(src, str(tmp_path / "old.mp4"))
    st1b = matting.alpha_video(src, str(tmp_path / "old_again.mp4"), v2=False)
    st2 = matting.alpha_video(src, str(tmp_path / "v2.mp4"), v2=True)
    assert "matte" not in st1 and st1["model"] == "selfie_segmenter.tflite"
    assert st2["matte"] == "v2" and st2["model"] == "selfie_multiclass_256x256.tflite" and st2["frames"] == st1["frames"] == 120
    old, old2, new = frames_of(str(tmp_path / "old.mp4")), frames_of(str(tmp_path / "old_again.mp4")), frames_of(str(tmp_path / "v2.mp4"))
    assert np.array_equal(old, old2)                                                   # off is deterministic and is the old path
    s_old = float(np.mean([iou(old[i], truth[i]) for i in range(0, 120, 10)]))
    s_new = float(np.mean([iou(new[i], truth[i]) for i in range(0, 120, 10)]))
    print("invented clip IoU old, v2:", round(s_old, 3), round(s_new, 3))
    assert st2["rescue"] > 0.9                                                         # the big model does not know this DRAWN figure at all (measured: it finds nothing): the small model's answer is used
    assert s_new > 0.80 and s_new > s_old - 0.03                                       # ... so the figure is still cut out, with v2's clean-up and edge on top
    matting.alpha_video(src, str(tmp_path / "v2_chunk.mp4"), start=2.0, duration=1.0, v2=True)
    ch = frames_of(str(tmp_path / "v2_chunk.mp4")).astype(np.float32)
    assert len(ch) == 30 and float(np.abs(ch[:6] - new[60:66].astype(np.float32)).mean()) / 255.0 < 0.02


@needs_litert
def test_when_the_big_model_cannot_load_v2_still_runs_on_the_small_one(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("matting_invented_clip", os.path.join(ROOT, "scripts", "matting_invented_clip.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    src = str(tmp_path / "busy.mp4")
    m.write(src, 270, 480, 30, (f[0] for f in m.frames(270, 480, 1.0, 30, "busy", 7)))
    monkeypatch.setitem(matting.MODELS, "multi", ("no_such_model.tflite", (256, 256)))
    matting._SESSIONS.pop("multi:4", None)
    st = matting.alpha_video(src, str(tmp_path / "a.mp4"), v2=True)
    assert st["matte"] == "v2" and st["model"] == "selfie_segmenter.tflite" and st["frames"] == 30 and st["rescue"] == 0.0
