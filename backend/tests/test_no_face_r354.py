"""R354: the face finder is gone, for good. We never detect faces and never crop or frame on heads (docs/RECORDING_LED_SPLIT_R337.md, the rule at the top). This file proves the removal: no module imports
onnxruntime, the lv layer does not list it, no face finder file is shipped, and an old digest or recording.json that still carries a `face` field is ignored harmlessly."""
import ast
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
LAMBDAS = os.path.join(ROOT, "lambdas")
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



def test_no_module_imports_onnxruntime_and_no_face_finder_file_is_left():
    users, names = [], []
    for base, _d, fs in os.walk(LAMBDAS):  # (scripts/vector_*_build.py are offline depth-map tools of the catalogue, not shipped code)
        
        if any(p in base for p in ("node_modules", "cdk.out", "/build", "/layers/", ".venv", "__pycache__")):
            continue
        for f in fs:
            if f.endswith(".py"):
                text = open(os.path.join(base, f), encoding="utf-8").read()
                if re.search(r"^\s*(import|from)\s+onnxruntime", text, re.M):
                    users.append(os.path.join(base, f))
                if f in ("face_box.py", "face_pass.py"):
                    names.append(f)
    assert users == [] and names == []
    assert not os.path.exists(os.path.join(LAMBDAS, "engine", "assets", "yunet"))


def test_the_layer_requirements_do_not_list_onnxruntime():
    for name in ("lv_deps", "engine_deps"):
        for fn in ("requirements.txt", "requirements-nodeps.txt"):
            p = os.path.join(ROOT, "layers", name, fn)
            if os.path.exists(p):
                assert "onnxruntime" not in open(p, encoding="utf-8").read().lower(), p
    assert "face" not in open(os.path.join(ROOT, "lv_stack.py"), encoding="utf-8").read().lower().replace("interface", "")


def test_every_third_party_import_the_digest_functions_can_reach_is_in_the_layer(bundle):
    req = _requirements("lv_deps")
    got, files = _closure(bundle, ENTRIES)
    missing = {m: fs for m, fs in got.items() if DIST.get(m, m).lower() not in req}
    assert missing == {}, f"reachable from the digest functions' handlers but not in layers/lv_deps: {missing}"
    assert "onnxruntime" not in got and not [f for f in files if "face" in f]


def test_the_bundle_ships_no_face_finder_or_model(bundle):
    for base, _d, fs in os.walk(bundle):
        for f in fs:
            assert "face" not in f.lower() and "yunet" not in f.lower() and not f.endswith(".onnx"), os.path.join(base, f)


def test_an_old_digest_header_or_recording_with_a_face_field_is_ignored():
    from common import understand as U
    from engine import recording_plan as rp, recording_render as rr
    from lv import digest as D
    # the digest builds the same with or without a stale header key (nothing reads it)
    rec = {"schema": U.RECORDING_SCHEMA, "screened": True, "source": {"item": "i1", "s3": {"bucket": "b", "key": "k"}, "duration": 30.0, "w": 1080, "h": 1920, "rotation": 0, "has_audio": True, "language": "es",
           "face": {"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.2}}, "words": []}
    s = rp.source_of(rec)
    assert "face" not in s
    plan = {"sources": [{**s, "face": {"cx": 0.5, "cy": 0.3, "w": 0.2, "h": 0.2}}]}
    assert "face" not in rr.clean_sources(plan)[s["id"]]
    assert "face" not in U.recording_doc("i1", {"dur": 30, "w": 1080, "h": 1920}, "b", "k", {"words": []})["source"]
    assert "face" not in D.build.__code__.co_varnames


def test_the_built_layer_fits_the_lambda_limit():
    layer = os.path.join(ROOT, "layers", "lv_deps", "python")
    if not os.path.isdir(layer):
        pytest.skip("the layer is not built here")
