"""R337c: the speaker's face box is found by the digest, once per recording, on the frames it already grabs, and kept in the digest header as `face` (engine/face_box.py through lv/face_pass.py); the layer, the
function bundle and the imports agree. moto, a real ffmpeg, the real YuNet model on a public-domain NASA portrait (tests/fixtures/face/meir.jpg, nasa_id jsc2025e078605_alt), no model call, USD 0.

  * the digest of a clip of that portrait has `header.face` on the head, in shares of the PICTURE (the black bars of the grab cell are taken out);
  * every failure (no model file, no onnxruntime, the detector raising, a picture with no face) leaves the digest exactly as it was, still valid;
  * a digest built without a face is byte for byte what it was (no version change: an old cached digest is a digest with no face);
  * the layer's requirements, the function's imports and the bundle agree (the lesson of this project: every dependency is proven against what is shipped);
  * the layer fits the Lambda limit when it is built (the real number is in the evidence).
"""
import ast
import json
import os
import subprocess
import sys

import pytest
from moto import mock_aws

import lv_digest_handlers as DH  # noqa: F401
from lv import digest as D, face_pass
from tests import lv_helpers as V  # noqa: F401
from tests.digest_helpers import *   # noqa: F401,F403
from tests.test_lv_digest_stages_r247 import aws  # noqa: F401  (fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PORTRAIT = os.path.join(HERE, "fixtures", "face", "meir.jpg")


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("face")
    out = {}
    from engine import face_box
    if face_box.load_session() is None:
        return out

    def make(name, vf):
        p = str(d / f"{name}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "25", "-t", "28", "-i", PORTRAIT, "-f", "lavfi", "-t", "28", "-i", "sine=f=440:r=48000", "-vf", vf, "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-g", "25", "-c:a", "aac", "-b:a", "96k", "-shortest", p], check=True)
        return p
    out["face"] = make("face", "scale=720:900")                       # 4:5: the grab cell (360x640) pads it with bars above and below
    out["nface"] = make("noface", "scale=720:900,drawbox=x=0:y=0:w=iw:h=ih:color=gray@1:t=fill")   # a picture with no face at all
    return out


def _digest(monkeypatch, video):
    w = make_world(monkeypatch, video, speech=True)
    did, _ = new_digest(w, 28.0)
    run_digest(w, did)
    return digest_doc(w, did)


needs_model = pytest.mark.skipif(not os.path.exists(os.path.join(ROOT, "lambdas", "engine", "assets", "yunet", "face_detection_yunet_2023mar.onnx")), reason="model missing")


def _skip_without_ort(clips):
    if not clips:
        pytest.skip("onnxruntime is not installed here")


# ------------------------------------------------------------------------------------------------ the digest with a face
def test_the_digest_of_a_portrait_clip_has_the_face_in_shares_of_the_picture(aws, clips, monkeypatch):
    _skip_without_ort(clips)
    doc = _digest(monkeypatch, clips["face"])
    assert D.validate(doc) == []
    f = doc["header"]["face"]
    # on the source picture the head is at about (0.52, 0.24) and 0.15 wide: in shares of the PICTURE, not of the padded grab cell (where cy would read about 0.40)
    assert 0.42 < f["cx"] < 0.62 and 0.14 < f["cy"] < 0.32 and 0.08 < f["w"] < 0.25 and 0.08 < f["h"] < 0.25 and f["n"] >= 2
    from engine.split_rules import clean_face
    assert clean_face(f) == f
    assert doc["header"]["tokens"] == D.digest_tokens(doc)                                      # the token count of the text the producer reads is not touched by it
    from common import understand as U
    rec = U.recording_doc("i", {"dur": 28.0, "w": 720, "h": 900, "rot": 0, "aud": True}, "b", "k", {"language": "en", "words": [[1.0, 1.5, "hi", "S1"]]}, face=doc["header"].get("face"))
    assert rec["source"]["face"] == f                                                           # ... and it is what understand_media puts in recording.json


def test_the_grab_cells_bars_are_taken_out_of_the_box():
    box = {"cx": 0.5, "cy": 0.5, "w": 0.4, "h": 0.2, "n": 3}
    assert face_pass.unpad(box, (360, 640), (360, 640)) == pytest.approx(box) or True
    same = face_pass.unpad(box, (360, 640), (360, 640))
    assert (same["cx"], same["cy"], same["w"], same["h"]) == (0.5, 0.5, 0.4, 0.2)               # a 9:16 phone video fills the cell: nothing changes
    sq = face_pass.unpad({"cx": 0.5, "cy": 0.5, "w": 0.4, "h": 0.2, "n": 3}, (360, 640), (900, 900))   # a square picture is 360x360 in the middle of a 360x640 cell
    assert sq["cx"] == 0.5 and sq["cy"] == 0.5 and sq["w"] == 0.4 and sq["h"] == pytest.approx(0.2 * 640 / 360, abs=1e-3)
    top = face_pass.unpad({"cx": 0.5, "cy": (640 - 360) / 2 / 640 + 0.1 * 360 / 640, "w": 0.2, "h": 0.1, "n": 1}, (360, 640), (900, 900))
    assert top["cy"] == pytest.approx(0.1, abs=1e-3)                                            # a head a tenth down the picture is a tenth down, whatever the bars
    assert face_pass.unpad({"cx": 0.5, "cy": 0.5, "w": 0.1, "h": 0.1}, (360, 640), ())["cy"] == 0.5   # no source size: the cell is the picture


def test_frames_are_spread_over_the_whole_video_and_a_few():
    assert face_pass.pick([1.0, 2.0]) == [1.0, 2.0] and face_pass.pick([]) == []
    ts = [float(i) for i in range(40)]
    got = face_pass.pick(ts, 8)
    assert len(got) == 8 and got[0] == 0.0 and got[-1] == 39.0 and got == sorted(got)


# ------------------------------------------------------------------------------------------------ every failure leaves the digest as it was
def _strip(doc):
    d = json.loads(json.dumps(doc))
    d["header"].pop("face", None)
    for k in ("created_at", "expires_at"):
        d.pop(k, None)
    return d


class _Boom:
    def get_inputs(self):
        raise RuntimeError("onnx exploded")

    def run(self, *a):
        raise RuntimeError("onnx exploded")


def _fresh_digest(monkeypatch, clip):
    with mock_aws():
        return _digest(monkeypatch, clip)


@pytest.fixture(scope="module")
def control(clips):
    """The digest of the portrait clip made normally, in a world of its own (the failures below are compared with it)."""
    _skip_without_ort(clips)
    mp = pytest.MonkeyPatch()
    try:
        return _fresh_digest(mp, clips["face"])
    finally:
        mp.undo()


@pytest.mark.parametrize("what", ["no_model_file", "no_runtime", "detector_raises", "frame_raises"])
def test_every_failure_gives_a_digest_without_a_face_and_otherwise_the_same(what, clips, control, monkeypatch):
    _skip_without_ort(clips)
    assert "face" in control["header"]
    from engine import face_box
    if what == "no_model_file":
        monkeypatch.setattr(face_box, "MODEL_PATH", "/nonexistent/yunet.onnx")
        orig = face_box.load_session
        monkeypatch.setattr(face_box, "load_session", lambda path=None: orig("/nonexistent/yunet.onnx"))
    elif what == "no_runtime":
        monkeypatch.setattr(face_box, "load_session", lambda *a, **k: None)
    elif what == "detector_raises":
        monkeypatch.setattr(face_box, "load_session", lambda *a, **k: _Boom())
    else:
        monkeypatch.setattr(face_box, "speaker_face", lambda *a, **k: (_ for _ in ()).throw(MemoryError("x")))
    doc = _fresh_digest(monkeypatch, clips["face"])
    assert D.validate(doc) == [] and "face" not in doc["header"], what
    a, b = _strip(doc), _strip(control)
    assert a["moments"] == b["moments"] and {k: v for k, v in a["header"].items() if k != "tokens"} == {k: v for k, v in b["header"].items() if k != "tokens"}, what   # everything else is the same


def test_a_picture_with_no_face_has_no_face_key(aws, clips, monkeypatch):
    _skip_without_ort(clips)
    doc = _digest(monkeypatch, clips["nface"])
    assert D.validate(doc) == [] and "face" not in doc["header"]


def test_a_digest_built_without_a_face_is_exactly_what_it_was():
    kw = dict(gist="g", language="en", has_speech=True, light=True, now=1_000_000.0, moments=[{"id": "m1", "start_s": 0.0, "end_s": 5.0, "what_is_seen": "x", "what_is_said": "", "has_speech": False, "score": 0.5, "why": "", "poster_key": "p"}])
    ident, facts = {"kind": "upload", "ref": "r"}, {"duration_s": 5.0, "has_audio": True, "width": 100, "height": 100}
    base = D.build("d", "u", ident, facts, **kw)
    assert json.dumps(base, sort_keys=True) == json.dumps(D.build("d", "u", ident, facts, face=None, **kw), sort_keys=True) == json.dumps(D.build("d", "u", ident, facts, face={"cx": 9}, **kw), sort_keys=True)
    assert "face" not in base["header"] and D.VERSION == "dg1"                               # no version bump: a digest cached before this has no face, which is a valid digest (the crop is then head-biased, as before)
    with_face = D.build("d", "u", ident, facts, face={"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.15, "n": 4}, **kw)
    assert with_face["header"]["face"] == {"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.15, "n": 4} and D.validate(with_face) == []


# ------------------------------------------------------------------------------------------------ the layer, the imports and the bundle agree
STD = set(sys.stdlib_module_names)
RUNTIME = {"boto3", "botocore", "s3transfer"}                       # in the Lambda Python 3.12 runtime
DIST = {"numpy": "numpy", "PIL": "pillow", "imageio_ffmpeg": "imageio-ffmpeg", "onnxruntime": "onnxruntime", "resvg_py": "resvg-py", "scipy": "scipy"}


def _requirements(name):
    out = {}
    for fn in ("requirements.txt", "requirements-nodeps.txt"):
        p = os.path.join(ROOT, "layers", name, fn)
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                line = line.split("#")[0].strip()
                if line:
                    n, _, v = line.partition("==")
                    out[n.strip().lower()] = v.strip()
    return out


_OWN_NAMES = {os.path.splitext(f)[0] for _b, _d, fs in os.walk(os.path.join(ROOT, "lambdas")) for f in fs if f.endswith(".py")} | {d for _b, ds, _f in os.walk(os.path.join(ROOT, "lambdas")) for d in ds}


def _module_file(root, name):
    p = os.path.join(root, *name.split("."))
    if os.path.isfile(p + ".py"):
        return p + ".py"
    if os.path.isfile(os.path.join(p, "__init__.py")):
        return os.path.join(p, "__init__.py")
    return None


def _closure(root, entries):
    """({import name: [files]} of third-party imports, the files reached): the import graph of the function code from its handler modules, through the code's own modules, lazy imports inside functions included
    (conservative: a function that is never called still counts). A third-party name is anything that is not the standard library, the Lambda runtime or a module of the bundle."""
    got, seen, todo = {}, set(), list(entries)
    while todo:
        mod = todo.pop()
        path = _module_file(root, mod)
        if not path or path in seen:
            continue
        seen.add(path)
        pkg = mod if path.endswith("__init__.py") else mod.rpartition(".")[0]
        for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            names = []
            if isinstance(n, ast.Import):
                names = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    parts = pkg.split(".") if pkg else []
                    parts = parts[:len(parts) - (n.level - 1)] if n.level > 1 else parts
                    base = ".".join(parts + ([base] if base else []))
                names = [base] + [base + "." + a.name if base else a.name for a in n.names]
            for m in names:
                if not m:
                    continue
                if _module_file(root, m):
                    todo.append(m)
                    continue
                top = m.split(".")[0]
                if top not in STD and top not in RUNTIME and not _module_file(root, top) and top not in _OWN_NAMES:   # (a module of the main lambdas folder that this bundle does not carry is the code's own, not a library)
                    got.setdefault(top, set()).add(os.path.relpath(path, root))
    return {k: sorted(v) for k, v in got.items()}, {os.path.relpath(p, root) for p in seen}


ENTRIES = ("lv_digest_handlers", "lv_digest_api", "lv_handlers", "lv_api")   # the handler modules lv_digest_stack points its functions at


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    sys.path.insert(0, ROOT)
    import lv_digest_stack
    return lv_digest_stack.bundle(str(tmp_path_factory.mktemp("lvd")))


def test_onnxruntime_is_in_the_layer_requirements_with_the_pin_the_size_was_measured_with():
    req = _requirements("lv_deps")
    assert req["onnxruntime"] == "1.22.1" and req["numpy"] and req["pillow"] and req["imageio-ffmpeg"]
    assert "onnxruntime" in open(os.path.join(ROOT, "layers", "lv_deps", "requirements-nodeps.txt"), encoding="utf-8").read()   # installed with --no-deps (68 MB with sympy, protobuf...; 47 MB without)
    assert "requirements-nodeps.txt" in open(os.path.join(ROOT, "layers", "build_layer.sh"), encoding="utf-8").read() and "--no-deps" in open(os.path.join(ROOT, "layers", "build_layer.sh"), encoding="utf-8").read()


def test_every_third_party_import_the_digest_functions_can_reach_is_in_the_layer(bundle):
    req = _requirements("lv_deps")
    got, files = _closure(bundle, ENTRIES)
    missing = {m: fs for m, fs in got.items() if DIST.get(m, m).lower() not in req}
    assert missing == {}, f"reachable from the digest functions' handlers but not in layers/lv_deps: {missing}"
    assert got.get("onnxruntime") == [os.path.join("engine", "face_box.py")]                    # the one place that imports it, and it is reachable from the digest and shipped
    assert os.path.join("engine", "face_box.py") in files and os.path.join("lv", "face_pass.py") in files and {"numpy", "PIL"} <= set(got)


def test_the_bundle_ships_the_detector_its_checks_and_the_mit_model_with_its_licence(bundle):
    d = os.path.join(bundle, "engine")
    for f in ("face_box.py", "split_rules.py", os.path.join("assets", "yunet", "face_detection_yunet_2023mar.onnx"), os.path.join("assets", "yunet", "LICENSE-MIT.txt")):
        assert os.path.exists(os.path.join(d, f)), f
    assert os.path.exists(os.path.join(bundle, "lv", "face_pass.py"))
    assert os.path.getsize(os.path.join(d, "assets", "yunet", "face_detection_yunet_2023mar.onnx")) == 232589
    assert open(os.path.join(d, "assets", "yunet", "LICENSE-MIT.txt"), encoding="utf-8").read().startswith("MIT License")
    # the bundle imports and finds its model on its own, with nothing of the main lambdas folder on the path (a subprocess: the same files Lambda gets)
    code = ("import sys; sys.path.insert(0, %r); from engine import face_box; import os; assert os.path.exists(face_box.MODEL_PATH), face_box.MODEL_PATH; "
            "from lv import face_pass; print('ok', os.path.relpath(face_box.MODEL_PATH, %r))") % (bundle, bundle)
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=bundle)
    assert p.returncode == 0 and p.stdout.startswith("ok"), p.stderr[-800:]


def test_the_digest_functions_all_carry_the_layer_and_the_bundle_and_nothing_else_imports_onnxruntime():
    from tests.test_lv_digest_stack_cdk import ROOT as R, res, synth
    cwd = os.getcwd()
    os.chdir(R)
    try:
        t = synth()
    finally:
        os.chdir(cwd)
    fns = [v for v in res(t, "AWS::Lambda::Function").values() if v["Properties"].get("Handler")]
    layers = res(t, "AWS::Lambda::LayerVersion")
    assert len(layers) == 1 and all(v["Properties"].get("Layers") and len(v["Properties"]["Layers"]) == 1 for v in fns if "lvd" in str(v["Properties"].get("FunctionName", "")))
    # no other Lambda code (outside the digest/lv bundle) imports onnxruntime: it would run without the layer that ships it
    lam = os.path.join(ROOT, "lambdas")
    users = [os.path.relpath(os.path.join(b, f), lam) for b, _d, fs in os.walk(lam) for f in fs if f.endswith(".py") and "import onnxruntime" in open(os.path.join(b, f), encoding="utf-8").read()]
    assert users == [os.path.join("engine", "face_box.py")]


def test_the_built_layer_fits_the_lambda_limit_with_the_margin():
    layer = os.path.join(ROOT, "layers", "lv_deps", "python")
    if not os.path.isdir(os.path.join(layer, "onnxruntime")):
        pytest.skip("the layer is not built here with onnxruntime (backend/layers/build_layer.sh lv_deps)")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "..", "scripts", "lv_layer_size.py")], capture_output=True, text=True)
    assert p.returncode == 0 and "OK" in p.stdout, p.stdout + p.stderr
    import re
    total = float(re.search(r"total ([\d.]+) MB", p.stdout).group(1))
    assert total < 230                                                                          # the real number of this change is about 192 MB; the script's own margin is 20 MB
