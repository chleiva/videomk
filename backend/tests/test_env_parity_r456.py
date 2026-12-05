"""R456: QA and production must not drift apart unseen. `scripts/env_parity.py` builds both stages from the CDK code and configuration (no deploy, no AWS call), compares every
function setting and every runtime-knob default, and this test fails on any difference that is not on the committed allow-list (`backend/env_parity.json`), on an allow-list line
whose values changed, and on a line whose difference is gone. docs/ENV_PARITY.md holds the same table and must be current.

Fails? Read docs/ENV_PARITY.md ("When the check fails"): make the stages equal, or add a line with a decision and a plain reason, then `scripts/env_parity.py --write-doc`.
"""
import importlib.util
import json
import os
import re

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
spec = importlib.util.spec_from_file_location("env_parity", os.path.join(ROOT, "scripts", "env_parity.py"))
ep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ep)


@pytest.fixture(scope="module")
def result():
    """Both stages, synthesized once. Any AWS call fails the run: the check is offline by design."""
    import boto3
    mp = pytest.MonkeyPatch()

    def no_aws(*a, **k):
        raise AssertionError("the parity check must not call AWS")
    mp.setattr(boto3, "client", no_aws)
    mp.setattr(boto3, "resource", no_aws)
    mp.setattr(boto3, "Session", no_aws)
    try:
        return ep.run()
    finally:
        mp.undo()


def test_every_difference_between_qa_and_prod_is_on_the_allow_list(result):
    v = result["verdict"]
    assert v["unlisted"] == [], "new difference(s) between qa and prod: align the stages or add a line to backend/env_parity.json (see docs/ENV_PARITY.md)"
    assert v["changed"] == [], "the values of a known difference changed: update its line in backend/env_parity.json"
    assert v["stale"] == [], "these allow-list lines have no difference any more: remove them from backend/env_parity.json"
    assert v["bad"] == []


def test_the_document_shows_the_current_table(result):
    text = open(ep.DOC).read()
    assert ep.doc_block(result, ep.load_config()) in text, "docs/ENV_PARITY.md is out of date: run backend/scripts/env_parity.py --write-doc"


def test_both_stages_were_really_built_and_compared(result):
    for stage in ep.STAGES:
        fns = result[stage]["functions"]
        assert len(fns) >= 65 and {f.split("/")[0] for f in fns} == {"main", "vidup", "lv", "lvd"}
        assert len(result[stage]["knobs"]) > 100
    launcher = next(f for fid, f in result["qa"]["functions"].items() if "READY_LANGUAGES" in f["env"] and "SFLauncher" in fid)
    assert launcher["env"]["READY_ASPECTS"] == "16:9,9:16,1:1,4:5" and launcher["env"]["VIDEO_LANGUAGES"] == "en,es,fr,de,it,pt,nl,pl,fi"
    assert len(result["differences"]) == len(ep.load_config()["allow"])


def test_the_settings_that_decide_formats_and_languages_are_equal_on_both_stages(result):
    def setting(stage, name):
        return {f["env"][name] for f in result[stage]["functions"].values() if name in f["env"]}
    for name in ("READY_ASPECTS", "BETA_ASPECTS", "READY_RESOLUTIONS", "READY_LANGUAGES", "VIDEO_LANGUAGES", "POLYGLOT", "WHITEBOARD", "PRESENTERS", "VECTOR_SCENES", "BG_ANIMATED", "BG_LOOPS", "INTAKE_ENABLED",
                 "FIRST_VIDEO_POLICY"):
        assert setting("qa", name) == setting("prod", name) and setting("qa", name), name
    assert setting("qa", "READY_LANGUAGES") == {"en,es,fr,de,it,pt,nl,pl,fi"}   # R454: the nine can be forced on both stages


def test_the_known_video_changing_differences_are_recorded_as_owner_decisions(result):
    allow = {a["key"]: a for a in ep.load_config()["allow"]}
    for key in ("knob:sourcing_v2_on", "knob:scene_i18n_on"):   # SCRIPT_EFFORT equal since 5 Dec; was:   # 9 scenes against 6, labels that stay English, the writer's effort
        assert allow[key]["decision"] == "align" and (allow[key]["qa"], allow[key]["prod"]) != (None, None), key
    assert "LOCALIZED-LABELS" in allow["knob:scene_i18n_on"]["why"]
    assert all(a["decision"] in ("keep", "align") and len(a["why"]) > 20 for a in allow.values())


def test_every_stage_default_variable_is_one_the_knobs_read(result):
    """`env:PLANS_*_DEFAULT` differences are reported once, as `knob:<name>`: that is only right while common/plans.py reads each of those variables."""
    src = open(os.path.join(ROOT, "lambdas", "common", "plans.py")).read()
    names = {k for stage in ep.STAGES for f in result[stage]["functions"].values() for k in f["env"] if k.startswith("PLANS_") and k.endswith("_DEFAULT")}
    assert len(names) >= 13 and all(f'"{n}"' in src for n in names), sorted(n for n in names if f'"{n}"' not in src)


def test_the_recorded_qa_deploy_flags_do_not_contradict_the_stage_file():
    cfg, stages = ep.load_config(), ep.stage_file()
    qa_ctx = stages["qa"].get("context") or {}
    assert all(qa_ctx[k] == v for k, v in cfg["qa_deploy_context"].items() if k in qa_ctx)
    assert not any(re.search(r"arn:|https?://|secret|token|key", f"{k}={v}", re.I) for k, v in cfg["qa_deploy_context"].items())   # flags only: no address, no credential


# ---------- the comparison itself, on made-up stages (no synth) ----------
def _fn(env=None, **props):
    return {"env": env or {}, "props": {p: str(props.get(p, ep.ABSENT)) for p in ep.FN_PROPS}}


def test_a_new_difference_fails_and_says_where():
    qa = {"functions": {"main/A": _fn({"X": "1", "SAME": "s"}), "main/B": _fn({"X": "1"})}, "knobs": {"k": "true", "same": "1"}}
    prod = {"functions": {"main/A": _fn({"X": "0", "SAME": "s"}), "main/B": _fn({"X": "0"})}, "knobs": {"k": "false", "same": "1"}}
    d = ep.differences(qa, prod)
    assert d == [{"key": "env:X", "qa": "1", "prod": "0", "where": ["main/A", "main/B"]}, {"key": "knob:k", "qa": "true", "prod": "false", "where": []}]
    v = ep.judge(d, [{"key": "knob:k", "qa": "true", "prod": "false", "decision": "keep", "why": "a reason that is long enough"}])
    assert [x["key"] for x in v["unlisted"]] == ["env:X"] and not v["changed"] and not v["stale"] and not v["bad"]


def test_a_changed_value_a_stale_line_and_a_malformed_line_fail_too():
    d = [{"key": "env:X", "qa": "2", "prod": "0", "where": ["main/A"]}]
    ok = {"key": "env:X", "qa": "1", "prod": "0", "decision": "align", "why": "known"}
    v = ep.judge(d, [ok, {"key": "env:GONE", "qa": "a", "prod": "b", "decision": "keep", "why": "old"}, {"key": "env:NOWHY", "qa": "a", "prod": "b", "decision": "keep", "why": " "},
                     {"key": "env:BAD", "qa": "a", "prod": "b", "decision": "maybe", "why": "x"}, dict(ok)])
    assert [x["key"] for x in v["changed"]] == ["env:X"] and v["changed"][0]["recorded"] == {"qa": "1", "prod": "0"}
    assert [x["key"] for x in v["stale"]] == ["env:GONE"] and len(v["bad"]) == 3 and not v["unlisted"]   # no reason, an unknown decision, the same key twice


def test_a_setting_missing_on_one_stage_a_function_on_one_stage_and_a_function_property_are_differences():
    qa = {"functions": {"main/A": _fn({"ONLY_QA": "1"}, MemorySize=1024), "main/Q": _fn()}, "knobs": {}}
    prod = {"functions": {"main/A": _fn({}, MemorySize=3008), "main/P": _fn()}, "knobs": {}}
    got = {x["key"]: (x["qa"], x["prod"]) for x in ep.differences(qa, prod)}
    assert got == {"env:ONLY_QA": ("1", ep.ABSENT), "fn:MemorySize": ("1024", "3008"), "function:main/P": ("absent", "exists"), "function:main/Q": ("exists", "absent")}


def test_a_setting_that_differs_in_different_ways_is_listed_per_function():
    qa = {"functions": {"main/A": _fn({"X": "1"}), "main/B": _fn({"X": "5"})}, "knobs": {}}
    prod = {"functions": {"main/A": _fn({"X": "0"}), "main/B": _fn({"X": "9"})}, "knobs": {}}
    assert [x["key"] for x in ep.differences(qa, prod)] == ["env:X@main/A", "env:X@main/B"]


def test_a_stage_default_variable_is_reported_through_its_knob_only():
    qa = {"functions": {"main/A": _fn({"PLANS_SCENE_I18N_DEFAULT": "1"})}, "knobs": {"scene_i18n_on": "true"}}
    prod = {"functions": {"main/A": _fn({"PLANS_SCENE_I18N_DEFAULT": "0"})}, "knobs": {"scene_i18n_on": "false"}}
    assert [x["key"] for x in ep.differences(qa, prod)] == ["knob:scene_i18n_on"]


def test_the_stages_own_names_are_not_differences():
    acct = ep.stage_file()["prod"]["account"]
    assert ep.fold_names("videomk-prod-v2_plan", "prod") == ep.fold_names("v2_plan", "qa") == "v2_plan"
    assert ep.fold_names(f"videomk-prod-{acct}", "prod") == ep.fold_names(f"videomk-qa-{acct}", "qa")
    assert ep.fold_names("/videomk/prod/plans/config", "prod") == ep.fold_names("/videomk/qa/plans/config", "qa")
    assert ep.fold_names({"Ref": "Table"}, "qa") == ep.fold_names({"Fn::GetAtt": ["T", "Arn"]}, "prod") == ep.REF
    assert ep.fold_names("high", "qa") == "high"


def test_the_knob_defaults_follow_the_stage_variables_and_leave_the_environment_alone(monkeypatch):
    monkeypatch.setenv("PLANS_SCENE_I18N_DEFAULT", "0")
    on = ep.knob_defaults({"main/A": _fn({"PLANS_SCENE_I18N_DEFAULT": "1", "PLANS_SOURCING_V2_DEFAULT": "1"})})
    off = ep.knob_defaults({"main/A": _fn({"PLANS_SCENE_I18N_DEFAULT": "0"})})
    assert (on["scene_i18n_on"], on["sourcing_v2_on"], off["scene_i18n_on"], off["sourcing_v2_on"]) == ("true", "true", "false", "false")
    assert os.environ["PLANS_SCENE_I18N_DEFAULT"] == "0" and "PLANS_SOURCING_V2_DEFAULT" not in os.environ


def test_the_allow_list_file_is_plain_and_sorted_by_nothing_but_has_no_duplicate():
    allow = json.load(open(ep.CONFIG))["allow"]
    assert len({a["key"] for a in allow}) == len(allow) and all(set(a) == {"key", "qa", "prod", "decision", "why"} for a in allow)
