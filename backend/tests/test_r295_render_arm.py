"""R295: the render chunk functions run on Graviton (arm64) with the arm64 copy of the engine layer; memory, time-out and everything else are unchanged (docs/RENDER_RIGHTSIZE_2026-11-30.md).
Pins: architecture and layer of each function, the memory of every render-path function (NOT lowered: the history and the benchmark do not support a cut), the one resource it adds,
the context switch back to x86, and the cost in x86 price units (arm64 counts 0.8 of an x86 second)."""
import json
import os
import sys

import pytest

from tests.test_plans_cdk import env, fn, of, synth  # noqa: F401  (synth is a fixture)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))

RENDER = ("v2_render_chunk", "v2_render_chunk_hd")


def _arch(t, name):
    return fn(t, name)["Properties"].get("Architectures") or ["x86_64"]


def _layers(t, name):
    return [l["Ref"] for l in fn(t, name)["Properties"].get("Layers", [])]


def test_a_bare_synth_stays_on_x86_and_adds_nothing(synth):  # noqa: F811
    t = synth()
    for n in RENDER:
        assert _arch(t, n) == ["x86_64"]
    assert not [k for k in of(t, "AWS::Lambda::LayerVersion") if "Arm" in k]


def test_arm64_moves_only_the_two_render_functions_and_adds_one_resource(synth):  # noqa: F811
    x86, arm = synth(renderArch="x86_64"), synth(renderArch="arm64")
    # the arm64 LayerVersion replaces the x86 cut-out runtime layer (R360: on arm64 that runtime is built INTO the arm64 layer, the stack is at the 500-resource limit): same count, no function, role, policy or log group
    assert len(arm["Resources"]) - len(x86["Resources"]) == 0
    layer_ids = [k for k, v in of(arm, "AWS::Lambda::LayerVersion").items() if v["Properties"].get("CompatibleArchitectures") == ["arm64"]]
    assert len(layer_ids) == 1
    for n in RENDER:
        assert _arch(arm, n) == ["arm64"] and _layers(arm, n) == layer_ids
    moved = [v["Properties"]["FunctionName"] for v in of(arm, "AWS::Lambda::Function").values() if v["Properties"].get("Architectures") == ["arm64"]]
    assert sorted(moved) == sorted(RENDER)   # audio, finalize, plan, beat ... stay on x86 with the shared layer
    for n in ("v2_audio", "v2_finalize", "v2_plan", "v2_beat", "v2_timeline"):
        assert _arch(arm, n) == ["x86_64"]


def test_memory_and_time_out_of_the_render_path_are_pinned(synth):  # noqa: F811
    """No memory cut: 10,240 MB chunk (4K), 4,096 MB HD chunk, audio and finalize 10,240 MB; same with and without arm64."""
    for t in (synth(renderArch="x86_64"), synth(renderArch="arm64")):
        mem = {n: fn(t, n)["Properties"]["MemorySize"] for n in (*RENDER, "v2_audio", "v2_finalize")}
        assert mem == {"v2_render_chunk": 10240, "v2_render_chunk_hd": 4096, "v2_audio": 10240, "v2_finalize": 10240}
        assert fn(t, "v2_render_chunk")["Properties"]["Timeout"] == fn(t, "v2_render_chunk_hd")["Properties"]["Timeout"] == 600
        assert fn(t, "v2_render_chunk")["Properties"]["EphemeralStorage"]["Size"] == 1024


def test_the_hd_memory_override_still_works_with_arm64(synth):  # noqa: F811
    assert fn(synth(renderArch="arm64", hdRenderMemoryMb="6144"), "v2_render_chunk_hd")["Properties"]["MemorySize"] == 6144


def test_a_bad_architecture_is_refused(synth):  # noqa: F811
    with pytest.raises(Exception):
        synth(renderArch="riscv")


def test_stages_json_turns_arm64_on_for_qa_and_prod():
    st = json.load(open(os.path.join(ROOT, "stages.json")))
    assert st["qa"]["renderArch"] == "arm64" and st["prod"]["renderArch"] == "arm64"


def test_the_layer_script_builds_the_arm64_copy_next_to_the_x86_one():
    s = open(os.path.join(ROOT, "layers", "build_layer.sh")).read()
    assert "manylinux2014_aarch64" in s and '"$src$SUFFIX"' in s and "ARCH=arm64" in s
    assert os.path.isfile(os.path.join(ROOT, "layers", "engine_deps_arm64", "README.md"))


class Ctx:
    memory_limit_in_mb = 10240


def test_arm64_seconds_are_counted_at_80_percent_of_an_x86_second():
    from engine import costs
    assert costs.priced_gbs(100, Ctx(), machine="x86_64") == 1000.0
    assert costs.priced_gbs(100, Ctx(), machine="aarch64") == 800.0
    assert costs.priced_gbs(100, Ctx(), machine="arm64") == 800.0
    assert round(costs.render_cost(costs.priced_gbs(100, Ctx(), machine="aarch64")), 4) == round(100 * 10 * 0.0000133334, 4)   # the arm64 list price per GB-second
    assert costs.priced_gbs(-5, Ctx(), machine="x86_64") == 0.0


def test_the_chunk_and_mark_handlers_use_the_priced_helper():
    src = open(os.path.join(ROOT, "lambdas", "engine", "handlers", "render_chunk_handler.py")).read() + open(os.path.join(ROOT, "lambdas", "engine", "handlers", "mark_ops.py")).read()
    assert src.count("costs.priced_gbs(") == 2 and "memory_limit_in_mb" not in src
