"""R217: the capabilities Lambda has NO numpy layer, so importing and running it must never need numpy (or PIL, cv2, scipy).

On 2026-11-29 R197 made capabilities_api import engine.background, which imports the numpy renderers at the top; from the next QA deploy (about 12:00 UTC) every
call of GET /users/{id}/capabilities ended in `Runtime.ImportModuleError: No module named 'numpy'` (HTTP 502) and the apps said "We couldn't load the options".
Unit tests never saw it because the test environment has numpy installed. These tests run the import in a fresh interpreter where those packages cannot be found.
Deterministic: no model, no network, no AWS.
"""
import json
import os
import subprocess
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = os.path.abspath(os.path.join(HERE, "..", "lambdas"))

BLOCK = textwrap.dedent("""
    import importlib.abc, sys
    class _NoHeavy(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            top = name.split(".")[0]
            if top in ("numpy", "PIL", "cv2", "scipy", "moviepy"):
                raise ModuleNotFoundError("No module named " + repr(top), name=top)
    sys.meta_path.insert(0, _NoHeavy())
""") + "sys.path.insert(0, " + repr(LAMBDAS) + ")\n"


def _run(code: str, env_extra=None):
    env = {**os.environ, "BG_LOOPS": "1", "BG_ANIMATED": "1", "PRESENTERS": "1", "WHITEBOARD": "1", "VECTOR_SCENES": "1", **(env_extra or {})}
    return subprocess.run([sys.executable, "-I", "-c", BLOCK + textwrap.dedent(code)], capture_output=True, text=True, env=env, timeout=120)


def test_the_block_really_hides_numpy():
    r = _run("""
        try:
            import numpy
            print("numpy found")
        except ModuleNotFoundError:
            print("numpy hidden")
    """)
    assert r.stdout.strip() == "numpy hidden", r.stderr[-500:]


def test_capabilities_api_imports_without_numpy():
    r = _run("import capabilities_api; print('ok')")
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-1500:]


def test_the_looks_part_of_the_answer_works_without_numpy_and_lists_the_background_phrases():
    r = _run("""
        import json, capabilities_api
        looks = capabilities_api.looks("en")
        print(json.dumps(looks["backgrounds"]["ask"]))
    """)
    assert r.returncode == 0, r.stderr[-1500:]
    ask = json.loads(r.stdout.strip().splitlines()[-1])
    assert {a["id"] for a in ask if a.get("theme")} == {"gas-brand-dark", "gas-ember-dark", "gas-aurora-dark", "gas-brand-light"}
    assert {a["theme"] for a in ask if a.get("theme")} == {"midnight", "sunrise", "paper"}


def test_the_wish_rules_live_in_a_module_with_no_heavy_imports_and_the_engine_still_re_exports_them():
    import ast
    tree = ast.parse(open(os.path.join(LAMBDAS, "engine", "background_wish.py"), encoding="utf-8").read())
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module.split(".")[0])
    assert not (mods & {"numpy", "PIL", "cv2", "scipy", "boto3"}), mods
    from engine import background, background_wish
    assert background.request_wish is background_wish.request_wish and background.WISH_LOOKS is background_wish.WISH_LOOKS
    assert background.wish_theme is background_wish.wish_theme and background.WISH_WORDS is background_wish.WISH_WORDS


def test_the_long_video_block_of_capabilities_needs_no_numpy_and_never_imports_the_lv_package():
    """R222: GET capabilities gained `long_video` (common/lv_plan.py). Its import path is common.lv_plan -> common.plans only: no numpy, PIL, cv2, scipy, boto3, no `lv` package (lv.pricing pulls the media tools), no engine."""
    import ast
    mods = set()
    for n in ast.walk(ast.parse(open(os.path.join(LAMBDAS, "common", "lv_plan.py"), encoding="utf-8").read())):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module.split(".")[0])
    assert not (mods & {"numpy", "PIL", "cv2", "scipy", "boto3", "lv", "engine"}), mods
    r = _run("""
        import json, sys
        import capabilities_api
        print(json.dumps(capabilities_api.long_video("pro", False)))
        print(json.dumps(sorted(m for m in sys.modules if m == "lv" or m.startswith("lv.") or m.split(".")[0] in ("numpy", "PIL", "cv2", "scipy"))))
    """)
    assert r.returncode == 0, r.stderr[-1500:]
    lines = r.stdout.strip().splitlines()
    block = json.loads(lines[-2])
    assert block["max_minutes"] == 30.0 and block["enabled"] is True and json.loads(lines[-1]) == []


def test_every_lambda_without_the_numpy_layer_that_this_stack_serves_imports_without_numpy():
    """The functions of the main stack that have no layer (the request check, the request launcher, the wallet, the plans ...): a module-level numpy import there is a 502 on QA."""
    mods = ["capabilities_api", "video_brief", "video_retry", "sf_launcher", "wallet_api", "plans_api", "list_videos", "get_video", "account_api", "uploads_api", "gallery_api", "decks_api", "dictation_api"]
    bad = {}
    for m in mods:
        if not os.path.exists(os.path.join(LAMBDAS, m + ".py")):
            continue
        r = _run(f"import {m}")
        if r.returncode != 0 and ("numpy" in r.stderr or "PIL" in r.stderr or "cv2" in r.stderr or "scipy" in r.stderr):
            bad[m] = r.stderr.strip().splitlines()[-1]
    assert not bad, bad
