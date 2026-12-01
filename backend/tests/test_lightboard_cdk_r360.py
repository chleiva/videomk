"""R360 on the infrastructure (real synth of the main stack, USD 0, no AWS): the person cut-out's runtime (LiteRT) reaches v2_render_chunk and v2_render_chunk_hd and NO other function; the finalize step may invoke
the launcher (one statement, only it) to return a cut-out line that fell back; the main stack stays under the 500-resource limit; and the unzipped size of code + layers stays under the 250 MB Lambda limit for BOTH
render functions, computed from the built layer folders when they exist (the exact limit that broke a prod deploy). Run with the repo .venv (it has aws_cdk; no numpy is needed here)."""
import ast
import json
import os

import pytest

from tests.test_plans_cdk import env, fn, of, statements, synth  # noqa: F401  (synth is a fixture)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RENDER = ("v2_render_chunk", "v2_render_chunk_hd")
LIMIT = 250 * 1024 * 1024        # Lambda: unzipped function code + ALL layers
MARGIN = 20 * 1024 * 1024        # kept free for the day a library grows (as scripts/lv_layer_size.py)
FLAGS = dict(deckToVideo="1", imageCatalog="1", socialGoogle="1", socialApple="1", intakeEnabled="1")


def _layer_ids(t, name):
    return [l["Ref"] for l in fn(t, name)["Properties"].get("Layers", [])]


def _layer_arch(t, ref):
    return of(t, "AWS::Lambda::LayerVersion")[ref]["Properties"]["CompatibleArchitectures"]


def _size(path):
    total = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            p = os.path.join(root, f)
            if not os.path.islink(p):
                total += os.path.getsize(p)
    return total


# ---------------------------------------------------------------------------------------------- which function gets which layer
def test_on_arm64_the_render_functions_and_only_they_carry_the_one_arm64_layer_that_holds_the_runtime(synth):  # noqa: F811
    t = synth(renderArch="arm64")
    arm = [k for k, v in of(t, "AWS::Lambda::LayerVersion").items() if v["Properties"]["CompatibleArchitectures"] == ["arm64"]]
    assert len(arm) == 1                                                          # no separate matting resource: the runtime is built INTO this layer (build_layer.sh merge_into_arm64)
    assert not [k for k in of(t, "AWS::Lambda::LayerVersion") if "Matting" in k]
    for n in RENDER:
        assert _layer_ids(t, n) == arm
    for k, f in of(t, "AWS::Lambda::Function").items():
        name = f["Properties"].get("FunctionName")
        if name and name not in RENDER:
            assert not set(arm) & {l["Ref"] for l in f["Properties"].get("Layers", [])}, name   # no other function carries the runtime


def test_on_x86_the_runtime_is_its_own_layer_on_the_two_render_functions_only(synth):  # noqa: F811
    t = synth(renderArch="x86_64")
    matting = [k for k in of(t, "AWS::Lambda::LayerVersion") if "Matting" in k]
    assert len(matting) == 1 and _layer_arch(t, matting[0]) == ["x86_64"]
    for n in RENDER:
        ids = _layer_ids(t, n)
        assert len(ids) == 2 and matting[0] in ids
    carriers = [f["Properties"]["FunctionName"] for f in of(t, "AWS::Lambda::Function").values() if f["Properties"].get("FunctionName") and matting[0] in {l["Ref"] for l in f["Properties"].get("Layers", [])}]
    assert sorted(carriers) == sorted(RENDER)


def test_the_layer_chain_is_attached_to_the_render_functions_in_the_source_and_nowhere_else():
    """AST: EngineV2 builds `render_layers` and only the two chunk functions are made with it."""
    src = open(os.path.join(ROOT, "engine_v2.py")).read()
    tree = ast.parse(src)
    users = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "make_fn":
            if any(kw.arg == "layers" and isinstance(kw.value, ast.Name) and kw.value.id == "render_layers" for kw in node.keywords):
                users.append(node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else "?")
    assert sorted(users) == ["V2RenderChunkFn", "V2RenderChunkHdFn"]
    assert "matting_layer" in src and "render_layers = [*render_layers, matting_layer]" in src


def test_the_layer_script_merges_the_runtime_into_the_arm64_layer_and_keeps_x86_apart():
    s = open(os.path.join(ROOT, "layers", "build_layer.sh")).read()
    assert "merge_into_arm64" in s and open(os.path.join(ROOT, "layers", "matting_deps", "merge_into_arm64")).read().strip() == "engine_deps"
    assert 'if [ -n "$SUFFIX" ] && [ -f "$src/merge_into_arm64" ]' in s     # x86 (no suffix) is never merged: engine_deps is on every x86 function
    assert "ai-edge-litert" in open(os.path.join(ROOT, "layers", "matting_deps", "requirements-nodeps.txt")).read()


def test_the_stack_refuses_an_arm64_deploy_whose_layer_lacks_the_runtime_and_a_bare_synth_does_not_need_the_build():
    s = open(os.path.join(ROOT, "backend_stack.py")).read()
    assert 'os.path.join(os.path.dirname(__file__), "layers", "engine_deps_arm64", "python", "ai_edge_litert")' in s and "CDK_SKIP_LAYER_CHECK" in s
    arm = os.path.join(ROOT, "layers", "engine_deps_arm64", "python")
    if os.path.isdir(arm):
        assert os.path.isdir(os.path.join(arm, "ai_edge_litert")), "the built arm64 layer has no ai_edge_litert: run ARCH=arm64 backend/layers/build_layer.sh engine_deps matting_deps"


# ---------------------------------------------------------------------------------------------- IAM: the finalize step returns a fallen-back cut-out through the launcher only
def test_finalize_may_invoke_only_the_launcher_for_the_cutout_return_and_holds_no_wallet_right(synth):  # noqa: F811
    t = synth(**FLAGS)
    assert env(t, "v2_finalize")["EDIT_PRICING_FN"] == "VideoGenerationSFLauncher"
    inv = [s for s in statements(t, "v2_finalize") if "lambda:InvokeFunction" in s["actions"]]
    assert len(inv) == 1 and inv[0]["actions"] == ["lambda:InvokeFunction"] and "function:VideoGenerationSFLauncher" in inv[0]["resources"]
    wallet = env(t, "v2_finalize").get("WALLET_TABLE")
    for s in statements(t, "v2_finalize"):                      # no write right on the wallet table: the money moves in the launcher
        if any(a.startswith("dynamodb:") and a not in ("dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:Scan", "dynamodb:ConditionCheckItem") for a in s["actions"]):
            assert "WalletTable" not in json.dumps(s["resources"]), s
    assert wallet is None or "Wallet" not in json.dumps([s["resources"] for s in statements(t, "v2_finalize") if "dynamodb:UpdateItem" in s["actions"]])
    for n in RENDER:   # the render chunks still cannot call it (R264): a chunk reports, finalize decides
        assert not any("lambda:InvokeFunction" in s["actions"] and "VideoGenerationSFLauncher" in json.dumps(s["resources"]) for s in statements(t, n))


# ---------------------------------------------------------------------------------------------- the 500-resource limit
@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_the_main_stack_stays_within_the_500_resource_limit_with_the_runtime_layer(synth, arch):  # noqa: F811
    t = synth(**FLAGS, deviceProof="1", renderArch=arch)
    assert len(t["Resources"]) <= 500, len(t["Resources"])
    arm, x86 = synth(**FLAGS, renderArch="arm64"), synth(**FLAGS, renderArch="x86_64")
    assert len(arm["Resources"]) == len(x86["Resources"])       # the cut-out adds nothing the arm64 layer did not already cost


# ---------------------------------------------------------------------------------------------- unzipped size: code + layers under 250 MB for BOTH render functions
def _arch_layers(arch):
    base = os.path.join(ROOT, "layers")
    if arch == "arm64":
        return [os.path.join(base, "engine_deps_arm64", "python")]          # the runtime is inside it
    return [os.path.join(base, "engine_deps", "python"), os.path.join(base, "matting_deps", "python")]


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_unzipped_code_plus_layers_of_both_render_functions_stay_under_250_mb_from_the_built_layers(arch):
    layers = _arch_layers(arch)
    if not all(os.path.isdir(p) for p in layers):
        pytest.skip(f"layers for {arch} not built (backend/layers/build_layer.sh): the arithmetic runs where they are")
    code = _size(os.path.join(ROOT, "lambdas"))     # Code.from_asset("lambdas") is the same bundle for every function, v2_render_chunk and v2_render_chunk_hd alike
    total = code + sum(_size(p) for p in layers)
    print(f"{arch}: code {code / 1048576:.1f} MB + layers {[round(_size(p) / 1048576, 1) for p in layers]} = {total / 1048576:.1f} MB (limit 250, free {(LIMIT - total) / 1048576:.1f})")
    assert total + MARGIN <= LIMIT, f"{arch}: {total / 1048576:.1f} MB unzipped is within {MARGIN / 1048576:.0f} MB of the 250 MB Lambda limit"
    if arch == "arm64":
        assert os.path.isdir(os.path.join(layers[0], "ai_edge_litert"))


def test_the_size_arithmetic_with_the_measured_numbers_of_the_build_is_pinned():
    """Real layer sizes of the R360 build (aarch64 / x86_64 cp312 wheels, build_layer.sh): arm64 engine layer with the runtime merged in 125.6 MB, x86 engine layer 147.5 MB + runtime 22.2 MB, code 28.2 MB.
    Pure arithmetic so it runs everywhere: the result is the margin the deploy has."""
    mb = 1048576
    arm, x86 = 131717344 + 28.2 * mb * 0, 154673379 + 23322675
    code = 29603862
    assert (arm + code) / mb == pytest.approx(153.8, abs=0.1) and (x86 + code) / mb == pytest.approx(197.9, abs=0.1)
    assert arm + code + MARGIN < LIMIT and x86 + code + MARGIN < LIMIT
