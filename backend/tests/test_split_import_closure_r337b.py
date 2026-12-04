"""R337b: the quote, brief and launcher functions run on layers WITHOUT numpy and Pillow. The split layout's extra scenes were never quoted on QA (5 x SPLIT_SUPPLEMENT_FAILED, ModuleNotFoundError: numpy) because
`quote_api` imported the render module. This proves the DEPLOYED import set, not the developer's: the quote path runs in a subprocess in which every import of numpy, Pillow, resvg, imageio-ffmpeg and scipy made by
Lambda code raises ModuleNotFoundError (tests/_blocked_runner_r337b.py's guard), and a static check that only engine-layer modules import the render modules. USD 0, no AWS."""
import ast
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = os.path.join(HERE, "..", "lambdas")
HEAVY = ("numpy", "PIL", "resvg_py", "imageio_ffmpeg", "scipy")

SCRIPT = r'''
import builtins, json, os, sys
sys.path.insert(0, %(lambdas)r); sys.path.insert(0, %(tests)r)
BLOCK = %(block)r
_real = builtins.__import__
def _guard(name, globals=None, locals=None, fromlist=(), level=0):
    top = name.split(".")[0]
    if level == 0 and top in BLOCK and "/backend/lambdas/" in str((globals or {}).get("__file__", "")):
        raise ModuleNotFoundError("No module named '%%s' (blocked: this function's layer does not ship it)" %% top, name=top)
    return _real(name, globals, locals, fromlist, level)
builtins.__import__ = _guard
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
import logging
bad = []
class H(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR: bad.append(r.getMessage())
logging.getLogger().addHandler(H())
out = {"imports": {}}
for m in %(modules)r:
    try:
        __import__(m); out["imports"][m] = "ok"
    except Exception as e:
        out["imports"][m] = type(e).__name__ + ": " + str(e)[:200]
import quote_api
from common import plans, edit_intent
cfg = plans.config()
def facts(seconds):
    f = quote_api.Facts()
    f.videos = [{"id": "a" * 32, "origin": "library", "source_s": seconds, "used_s": 15.0, "speech": "", "ready": True, "whole": True, "aud": True}]
    return f
EDIT = {"spine": "recording", "layout": "split", "orientation": "landscape", "illustrate": True}
out["route"] = {}
for s in (87.0, 64.12, 180.0, 300.0):
    r = quote_api.edit_route(EDIT, facts(s), {"aspect": "9:16"}, cfg, fixed_s=None, understands=True)
    out["route"][str(s)] = {"layout": r.get("layout"), "supplement": quote_api.route_supplement(r), "split": r.get("split")}
out["errors_logged"] = bad
print("JSON" + json.dumps(out))
'''
MODULES = ["quote_api", "video_brief", "sf_launcher", "understand_media", "common.edit_intent", "common.edit_split", "common.ask_effect", "engine.split_rules", "engine.format_options"]


@pytest.fixture(scope="module")
def blocked():
    code = SCRIPT % {"lambdas": os.path.abspath(LAMBDAS), "tests": os.path.abspath(os.path.join(HERE, "..")), "block": HEAVY, "modules": MODULES}
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    line = next((x for x in p.stdout.splitlines() if x.startswith("JSON")), None)
    assert line, p.stderr[-1500:] + p.stdout[-500:]
    return json.loads(line[4:])


def test_every_module_on_the_quote_brief_and_launcher_path_imports_without_numpy_or_pillow(blocked):
    assert blocked["imports"] == {m: "ok" for m in MODULES}


def test_the_split_wish_is_quoted_with_its_extra_scenes_on_a_layer_without_numpy(blocked):
    r = blocked["route"]
    assert blocked["errors_logged"] == []                                           # no SPLIT_SUPPLEMENT_FAILED (that line is how QA lost the supplement)
    assert all(v["layout"] == "split_left" and v["split"] == {"supplement": v["supplement"]} for v in r.values())
    base = lambda s: int(-(-s // 60))   # noqa: E731 - one credit per started minute
    got = {float(k): base(float(k)) + v["supplement"] for k, v in r.items()}
    # plan prices of 1 Dec 2026 (commit 78b3ef9d): a credit nets USD 0.354 at worst (was 0.236), so the same board cost is fewer credits (engine/edit_director/pricing.supplement_credits; split_rules.quote says the same numbers)
    assert {float(k): v["supplement"] for k, v in r.items()} == {87.0: 2, 64.12: 1, 180.0: 3, 300.0: 4}
    assert got[87.0] == 4 and got[180.0] == 6 and got[300.0] == 9                   # 87 s: 2 + 2; 3 min: 3 + 3; 5 min: 5 + 4
    assert got[64.12] == 3                                                           # the invented 64 s clip: 2 started minutes + 1 extra-scene credit


def _imports_of(path):
    t = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for n in ast.walk(t):
        if isinstance(n, ast.Import):
            out += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            out += [(n.module or "")] + [(n.module or "") + "." + a.name for a in n.names]
    return out


def test_the_pure_split_rules_have_no_heavy_import_at_all():
    for f in ("engine/split_rules.py", "common/edit_split.py"):
        assert not [i for i in _imports_of(os.path.join(LAMBDAS, f)) if i.split(".")[0] in HEAVY], f


def test_only_engine_layer_modules_import_the_render_modules():
    """The render modules (numpy, Pillow) are for the functions that ship the engine layer: the plan, timeline, render and audio steps (backend_stack: the `engine_deps` layer). A module of the quote, brief,
    launcher or understand functions (anything outside engine/ and generate_video/) must not import them, lazily or not."""
    render = ("recording_split", "recording_render", "recording_finish", "recording_plan", "recording_source", "recording_cut")
    offenders = []
    for base, _d, files in os.walk(LAMBDAS):
        rel = os.path.relpath(base, LAMBDAS)
        if rel.split(os.sep)[0] in ("engine", "generate_video", "lv") or "__pycache__" in base:   # (R337c: `lv` is the digest's code: its layer ships numpy and Pillow)
            continue
        for f in files:
            if f.endswith(".py"):
                bad = [i for i in _imports_of(os.path.join(base, f)) if any(i.endswith(r) or f".{r}" in i or i == r for r in render)]
                if bad:
                    offenders.append((os.path.join(rel, f), bad[:2]))
    assert offenders == []
