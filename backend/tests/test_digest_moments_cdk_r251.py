"""R251 on the infrastructure: the main stack's wiring of the digest (`-c videoDigest=1` with `-c videoUpload=1`): names and permissions only (the launcher serves the understand and cut steps, the workflow gains
states), least privilege (ONE function may be invoked), no new resource; and the account-deletion wiring of the customer long-video stack (`-c lvDeletion=1`). The real main stack is synthesized (the s3vectors module
is installed on this machine)."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))


@pytest.fixture(scope="module")
def tpl():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    cwd = os.getcwd()
    os.chdir(ROOT)
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    try:
        from backend_stack import BackendStack
        out = {}
        for name, ctx in (("base", {"videoUpload": "1"}), ("digest", {"videoUpload": "1", "videoDigest": "1", "vidupApiUrl": "https://v.example.com"}), ("digest_only", {"videoDigest": "1"}), ("lv", {"lvDeletion": "1"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-r251-{name}"))
            st = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                              env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(st).to_json()
        yield out
    finally:
        os.chdir(cwd)


def fn(t, handler):
    (k, v), = [(k, v) for k, v in t["Resources"].items() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("Handler") == handler]
    return k, v


def env(t, handler):
    return fn(t, handler)[1]["Properties"].get("Environment", {}).get("Variables", {})


def statements(t, handler):
    role = fn(t, handler)[1]["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for p in t["Resources"].values():
        if p["Type"] == "AWS::IAM::Policy" and {"Ref": role} in p["Properties"]["Roles"]:
            out += p["Properties"]["PolicyDocument"]["Statement"]
    return out


def flat(x):
    return [x] if isinstance(x, str) else [y for i in x for y in flat(i)] if isinstance(x, list) else [json.dumps(x)]


def test_the_launcher_learns_the_digest_function_by_name_only_with_the_flag(tpl):
    h = "sf_launcher.handler"
    base, dig = env(tpl["base"], h), env(tpl["digest"], h)
    assert "DIGEST_FUNCTION" not in base and "UNDERSTAND_STEP" not in base
    assert dig["DIGEST_FUNCTION"] == "videomk-qa-lvd-api" and dig["UNDERSTAND_STEP"] == "1" and dig["PREPARE_MEDIA_STEP"] == "1"
    assert "DIGEST_FUNCTION" not in env(tpl["digest_only"], h)                                       # the digest without the clip path it falls back to is not switched on


def test_the_capabilities_function_knows_the_names_and_may_not_invoke_anything(tpl):
    cap = [k for k, v in tpl["digest"]["Resources"].items() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("Environment", {}).get("Variables", {}).get("UNDERSTAND_STEP") == "1"]
    assert len(cap) == 3                                                                              # the launcher, the capabilities function and (R346) the request check's in-process quote: names only, the loop below proves none but the launcher may invoke
    for k in cap:
        v = tpl["digest"]["Resources"][k]
        if v["Properties"]["Handler"] != "sf_launcher.handler":
            assert v["Properties"]["Environment"]["Variables"]["DIGEST_FUNCTION"] == "videomk-qa-lvd-api"
            role = v["Properties"]["Role"]["Fn::GetAtt"][0]
            acts = [a for p in tpl["digest"]["Resources"].values() if p["Type"] == "AWS::IAM::Policy" and {"Ref": role} in p["Properties"]["Roles"] for s in p["Properties"]["PolicyDocument"]["Statement"] for a in flat(s["Action"])]
            assert "lambda:InvokeFunction" not in acts


def test_the_launcher_may_invoke_exactly_the_digest_api_and_the_analysis_function(tpl):
    inv = [s for s in statements(tpl["digest"], "sf_launcher.handler") if "lambda:InvokeFunction" in flat(s["Action"])]
    targets = sorted(r for s in inv for r in flat(s["Resource"]))
    assert [t.rsplit(":", 1)[1] for t in targets] == ["videomk-qa-lvd-api", "videomk-qa-vidup-analyse"] and all(":function:" in t for t in targets)
    assert not any("*" in t for t in targets)
    base = [r for s in statements(tpl["base"], "sf_launcher.handler") if "lambda:InvokeFunction" in flat(s["Action"]) for r in flat(s["Resource"])]
    assert [t.rsplit(":", 1)[1] for t in base] == ["videomk-qa-vidup-analyse"]


def test_the_launcher_may_write_only_the_four_kinds_of_working_file_the_steps_need(tpl):
    puts = [r for s in statements(tpl["digest"], "sf_launcher.handler") if flat(s["Action"]) == ["s3:PutObject"] for r in flat(s["Resource"]) if "generation/v2" in r]
    ends = sorted(p.split("generation/v2/*/")[1] for p in puts if "generation/v2/*/" in p)
    # R314 (89157622, 1 Dec 2026): a fifth working file, the exact key `assets/recording.json` (understand_media._keep_recording keeps the recording's facts and words for the
    # plan step; without the grant every recording-led request was refused with AccessDenied). One exact key, no wildcard. The test's name keeps its old count.
    assert ends == ["assets/recording.json", "assets/uclip_*", "assets/understood.json", "assets/video_assets.json", "plan_r1.json"]


def test_the_launcher_has_the_time_for_500_library_lookups_and_a_hundred_cuts_started_at_once(tpl):
    assert fn(tpl["digest"], "sf_launcher.handler")[1]["Properties"]["Timeout"] == 60 and fn(tpl["base"], "sf_launcher.handler")[1]["Properties"]["Timeout"] == 10


def test_the_digest_adds_states_only_not_a_resource_to_the_main_stack(tpl):
    kinds = lambda t: sorted(v["Type"] for v in t["Resources"].values())   # noqa: E731
    assert kinds(tpl["digest"]) == kinds(tpl["base"]) and len(tpl["digest"]["Resources"]) == len(tpl["base"]["Resources"])
    sm = [v for v in tpl["digest"]["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"]["StateMachineName"] == "generate_video_workflow_v2"][0]
    text = json.dumps(sm["Properties"]["DefinitionString"])
    assert "V2UnderstandStart" in text and "V2CutStart" in text
    sm0 = [v for v in tpl["base"]["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"]["StateMachineName"] == "generate_video_workflow_v2"][0]
    assert "Understand" not in json.dumps(sm0["Properties"]["DefinitionString"]) and "V2CutStart" not in json.dumps(sm0["Properties"]["DefinitionString"])


def test_account_deletion_covers_the_customer_long_video_stack_by_prefix_and_by_job_and_only_with_the_flag(tpl):
    h = "account_deleter.handler"
    assert "LV_BUCKET" not in env(tpl["base"], h)
    e = env(tpl["lv"], h)
    assert e["LV_BUCKET"] == "videomk-qa-lv-123456789012" and e["LV_JOBS_TABLE"] == "videomk-qa-lv-jobs"
    st = statements(tpl["lv"], h)
    mine = [s for s in st if "videomk-qa-lv-123456789012" in json.dumps(s["Resource"])]
    assert sorted(a for s in mine for a in flat(s["Action"])) == ["s3:DeleteObject", "s3:ListBucket"]
    dele = [s for s in mine if s["Action"] == "s3:DeleteObject"][0]
    assert sorted(flat(dele["Resource"])) == sorted(f"arn:aws:s3:::videomk-qa-lv-123456789012/{p}" for p in ("orig/*", "work/*", "res/*", "render/*"))
    lst = [s for s in mine if s["Action"] == "s3:ListBucket"][0]
    assert lst["Condition"] == {"StringLike": {"s3:prefix": ["orig/*", "work/*", "res/*", "render/*"]}}
    jobs = [s for s in st if "videomk-qa-lv-jobs" in json.dumps(s["Resource"])]
    assert sorted(a for s in jobs for a in flat(s["Action"])) == ["dynamodb:BatchWriteItem", "dynamodb:DeleteItem", "dynamodb:Query"]
    q = [s for s in jobs if "dynamodb:Query" in flat(s["Action"])][0]
    assert flat(q["Resource"])[0].endswith("table/videomk-qa-lv-jobs/index/by_user")                 # the one index that finds a person's jobs
