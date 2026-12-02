"""R247, the video digest stack (backend/lv_digest_stack.py), read from the synthesized template: its own bucket with the 30-day rule under `dg/`, its own jobs table, the queue and the starter, ten functions with the right
handlers, LEAST PRIVILEGE (who may call the model, the launcher, Transcribe, the media bucket; read-only on the sources; delete only under `dg/`; the API's resource policy names only the given roles), the state machine's shape (safety
reading before anything paid, scenes skipped for a short clip, speech to text gated, the failure caught and recorded), the sweeper, the alarms, and a bundle that imports on its own without a clip module. The lv stack itself is untouched
(tests/test_lv_stack_cdk.py still pins its inventory)."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
MAIN = {"flags_table": "Flags", "safety_table": "Safety", "media_bucket": "media-b"}
ROLE = "arn:aws:iam::123456789012:role/videomk-qa-launcher-role"
ACCOUNT = "123456789012"


def synth(**kw):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    from lv_digest_stack import VideoDigestStack
    app = cdk.App(outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-lvd-cdk-test"))
    args = dict(stage="qa", main=MAIN, caller_roles=[ROLE], env=cdk.Environment(account=ACCOUNT, region="eu-west-1"))
    args.update(kw)
    return Template.from_stack(VideoDigestStack(app, "videomk-qa-lvd", **args)).to_json()


@pytest.fixture(scope="module")
def tpl():
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        yield synth()
    finally:
        os.chdir(cwd)


def res(t, typ):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == typ}


def flat(x):
    if isinstance(x, str):
        return x
    if isinstance(x, dict) and "Fn::Join" in x:
        return "".join(flat(i) for i in x["Fn::Join"][1])
    if isinstance(x, dict) and "Fn::GetAtt" in x:
        return "<" + str(x["Fn::GetAtt"][0]) + ">"
    if isinstance(x, dict) and "Ref" in x:
        return "<" + str(x["Ref"]) + ">"
    if isinstance(x, list):
        return [flat(i) for i in x]
    return x


def functions(t):
    return {v["Properties"]["FunctionName"]: (k, v) for k, v in res(t, "AWS::Lambda::Function").items() if "FunctionName" in v["Properties"]}


def statements_of(t, fname):
    key, fn = functions(t)[fname]
    role = fn["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for pol in res(t, "AWS::IAM::Policy").values():
        if any(r.get("Ref") == role for r in pol["Properties"]["Roles"]):
            out += pol["Properties"]["PolicyDocument"]["Statement"]
    return out


def acts(st):
    a = st["Action"]
    return a if isinstance(a, list) else [a]


def machine(t):
    sm = list(res(t, "AWS::StepFunctions::StateMachine").values())[0]["Properties"]
    text = "".join(p if isinstance(p, str) else "ARN" for p in sm["DefinitionString"]["Fn::Join"][1])
    return json.loads(text), sm


def test_a_stack_of_its_own_with_few_resources_and_the_lv_stack_untouched(tpl):
    assert len(tpl["Resources"]) <= 90
    import lv_stack
    assert lv_stack.ORIGINAL_DAYS == 7 and lv_stack.WORK_DAYS == 7 and lv_stack.RESULT_DAYS == 30                 # the customer long-video stack keeps its own rules


def test_bucket_lifecycle_privacy_and_table(tpl):
    b = list(res(tpl, "AWS::S3::Bucket").values())[0]["Properties"]
    assert "lvd" in json.dumps(b["BucketName"]) and all(b["PublicAccessBlockConfiguration"].values()) and b["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    rules = {r["Id"]: r for r in b["LifecycleConfiguration"]["Rules"]}
    exp = {i: (r["Prefix"], r["ExpirationInDays"]) for i, r in rules.items() if "ExpirationInDays" in r}
    assert exp == {"digests-cache-window": ("dg/", 30), "scratch-1-day": ("lv-scratch/", 1)}                         # ONE prefix per person under dg/: the cache window and the deletion unit
    assert rules["abort-partial-uploads"]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 1
    assert "aws:SecureTransport" in json.dumps(list(res(tpl, "AWS::S3::BucketPolicy").values())[0])
    t = list(res(tpl, "AWS::DynamoDB::Table").values())[0]["Properties"]
    assert t["KeySchema"] == [{"AttributeName": "job_id", "KeyType": "HASH"}] and t["TimeToLiveSpecification"] == {"AttributeName": "ttl", "Enabled": True} and t["BillingMode"] == "PAY_PER_REQUEST"
    assert "GlobalSecondaryIndexes" not in t                                                                        # no index by user: a digest is in no list of a person's jobs


def test_the_cache_window_follows_the_setting():
    t = synth(cache_days=10)
    b = list(res(t, "AWS::S3::Bucket").values())[0]["Properties"]
    assert {r["Id"]: r["ExpirationInDays"] for r in b["LifecycleConfiguration"]["Rules"] if "ExpirationInDays" in r}["digests-cache-window"] == 10
    assert all(v["Properties"]["Environment"]["Variables"]["DIGEST_CACHE_DAYS"] == "10" for n, (k, v) in functions(t).items())


def test_functions_sizes_layer_and_handlers_exist(tpl):
    import lv_digest_api
    import lv_digest_handlers
    import lv_handlers
    fns = functions(tpl)
    assert set(fns) == {f"videomk-qa-lvd-{n}" for n in ("api", "starter", "probe", "screen", "scenes", "sttstart", "sttparse", "light", "describe", "settle")}
    mods = {"lv_digest_api": lv_digest_api, "lv_digest_handlers": lv_digest_handlers, "lv_handlers": lv_handlers}
    for name, (_, f) in fns.items():
        p = f["Properties"]
        mod, fn = p["Handler"].split(".")
        assert callable(getattr(mods[mod], fn)), name
        assert p["Runtime"] == "python3.12" and p["Architectures"] == ["x86_64"] and p["Timeout"] <= 900 and len(p["Layers"]) == 1
    g = lambda n, k: fns[f"videomk-qa-lvd-{n}"][1]["Properties"].get(k)   # noqa: E731
    assert (g("scenes", "MemorySize"), g("scenes", "Timeout"), g("scenes", "ReservedConcurrentExecutions")) == (6144, 900, 32)
    from lv_digest_stack import CHUNK_CONCURRENCY, MAX_ACTIVE, SCENES_RESERVED
    assert MAX_ACTIVE * CHUNK_CONCURRENCY <= SCENES_RESERVED                                                        # all running digests can run their chunks at once: no throttle in the normal case
    assert g("describe", "MemorySize") == 3008 and g("describe", "Timeout") == 900 and g("screen", "Timeout") == 300 and g("starter", "ReservedConcurrentExecutions") == 3
    assert g("api", "Timeout") == 120 and g("probe", "Handler") == "lv_digest_handlers.probe" and g("sttstart", "Handler") == "lv_handlers.stt_start"
    env = fns["videomk-qa-lvd-api"][1]["Properties"]["Environment"]["Variables"]
    assert env["LV_CREDITS"] == "launcher" and env["LAUNCHER_FUNCTION"] == "VideoGenerationSFLauncher" and env["DIGEST_MAX_ACTIVE"] == "8" and env["DIGEST_GLOBAL_DAILY_USD"] == "5.0" and env["DIGEST_USER_DAILY_USD"] == "3.0"
    assert env["FLAGS_TABLE"] == "Flags" and env["SAFETY_TABLE"] == "Safety" and "lv-qa" not in env["LV_BUCKET"] and "videomk-qa-lv-" in json.dumps(env["LV_ORIGINALS_BUCKET"]) and env["LV_LIBRARY_BUCKET"] == "media-b"
    for n in ("starter", "settle"):
        assert "DIGEST_STATE_MACHINE_ARN" in fns[f"videomk-qa-lvd-{n}"][1]["Properties"]["Environment"]["Variables"]
    assert len(res(tpl, "AWS::Lambda::LayerVersion")) == 1


def test_least_privilege(tpl):
    all_st = [(n, s) for n in functions(tpl) for s in statements_of(tpl, n)]
    for n, s in all_st:
        for a in acts(s):
            assert not a.endswith(":*") and a != "*", (n, a)                                                         # no service-wide grants
    star = {(n, a) for n, s in all_st if s.get("Resource") == "*" for a in acts(s)}
    assert {a for _, a in star} <= {"transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"} and {n for n, _ in star} == {"videomk-qa-lvd-sttstart", "videomk-qa-lvd-sttparse"}
    bedrock = {n for n, s in all_st if "bedrock:InvokeModel" in acts(s)}
    assert bedrock == {"videomk-qa-lvd-screen", "videomk-qa-lvd-describe", "videomk-qa-lvd-light"}                    # the safety reading, the sheets, the gist and the text check: three functions
    invokes = {(n, json.dumps(flat(s["Resource"]))) for n, s in all_st if "lambda:InvokeFunction" in acts(s)}
    assert {n for n, _ in invokes} == {"videomk-qa-lvd-api"} and all("function:VideoGenerationSFLauncher" in r for _, r in invokes)   # ONE main-stack function, from ONE function (the library lookup: ownership is the main stack's)
    dyn = json.dumps([s for _, s in all_st if any(a.startswith("dynamodb:") for a in acts(s))])
    assert "Wallet" not in dyn and "wallet" not in dyn.lower() and "Usage" not in dyn
    # the sources: read only, only the functions that read them, only the originals
    media = [(n, s) for n, s in all_st if "media-b" in json.dumps(flat(s["Resource"]))]
    assert {n for n, _ in media} == {"videomk-qa-lvd-probe", "videomk-qa-lvd-screen", "videomk-qa-lvd-scenes", "videomk-qa-lvd-sttstart", "videomk-qa-lvd-describe"} and all(acts(s) == ["s3:GetObject"] for _, s in media)
    assert all(set(flat(s["Resource"])) <= {"arn:aws:s3:::media-b/v/*/original.*", "arn:aws:s3:::media-b/v/*.mp4", "arn:aws:s3:::videomk-qa-lv-123456789012/orig/*"} or "videomk-qa-lv-" in json.dumps(flat(s["Resource"])) for _, s in media)
    lvb = [(n, s) for n, s in all_st if "videomk-qa-lv-" in json.dumps(flat(s["Resource"])) and "lvd" not in json.dumps(flat(s["Resource"]))]
    assert {n for n, _ in lvb} >= {"videomk-qa-lvd-api", "videomk-qa-lvd-probe"} and all(acts(s) == ["s3:GetObject"] and all(r.endswith("/orig/*") or "/v/" in r for r in ([flat(s["Resource"])] if isinstance(flat(s["Resource"]), str) else flat(s["Resource"]))) for _, s in lvb)
    api_media = [s for n, s in all_st if n == "videomk-qa-lvd-api" and "media-b" in json.dumps(flat(s["Resource"]))]
    assert api_media == []                                                                                          # the API has NO right on the media bucket: the launcher looks the item up
    # delete only under dg/ and only by the function that finishes a digest and by the API (purge)
    dels = {n for n, s in all_st if "s3:DeleteObject" in acts(s)}
    assert dels == {"videomk-qa-lvd-light", "videomk-qa-lvd-sttparse", "videomk-qa-lvd-api"}
    for n, s in all_st:
        if "s3:DeleteObject" in acts(s):
            assert all("/dg/*" in r or "/lv-scratch/*" in r for r in ([flat(s["Resource"])] if isinstance(flat(s["Resource"]), str) else flat(s["Resource"]))), (n, s)
    # the table: scans only by the API (purge) and the sweeper; batch get only by the API
    assert {n for n, s in all_st if "dynamodb:Scan" in acts(s)} == {"videomk-qa-lvd-api", "videomk-qa-lvd-settle"} and {n for n, s in all_st if "dynamodb:BatchGetItem" in acts(s)} == {"videomk-qa-lvd-api"}
    # the safety table is the main stack's: PutItem and Query for the two functions that record a real verdict, nobody else
    safe = {n for n, s in all_st if "Safety" in json.dumps(flat(s["Resource"]))}
    assert safe == {"videomk-qa-lvd-screen", "videomk-qa-lvd-light"}
    flags = [(n, s) for n, s in all_st if "Flags" in json.dumps(flat(s["Resource"]))]
    assert all(acts(s) == ["dynamodb:GetItem"] for _, s in flags) and {n for n, _ in flags} == {"videomk-qa-lvd-api", "videomk-qa-lvd-screen", "videomk-qa-lvd-light"}   # read only
    starts = [(n, s) for n, s in all_st if "states:StartExecution" in acts(s)]
    assert [n for n, _ in starts] == ["videomk-qa-lvd-starter"] and starts[0][1]["Resource"] != "*"
    sends = {n for n, s in all_st if "sqs:SendMessage" in acts(s)}
    assert sends == {"videomk-qa-lvd-api", "videomk-qa-lvd-settle"}


def test_only_the_named_main_stack_roles_may_call_the_api(tpl):
    perms = [v["Properties"] for v in res(tpl, "AWS::Lambda::Permission").values()]
    api_key = functions(tpl)["videomk-qa-lvd-api"][0]
    mine = [p for p in perms if p["FunctionName"].get("Fn::GetAtt", [None])[0] == api_key]
    assert len(mine) == 1 and mine[0]["Principal"] == ROLE and mine[0]["Action"] == "lambda:InvokeFunction"         # one caller: the role we named; no `*`, no account-wide principal
    none = synth(caller_roles=[])
    assert not [p for p in res(none, "AWS::Lambda::Permission").values() if p["Properties"]["Action"] == "lambda:InvokeFunction" and p["Properties"].get("Principal") not in ("events.amazonaws.com",)]
    two = synth(caller_roles=[ROLE, "arn:aws:iam::123456789012:role/other"])
    assert len([p for p in res(two, "AWS::Lambda::Permission").values() if str(p["Properties"].get("Principal", "")).startswith("arn:aws:iam::")]) == 2


def test_the_queue_and_the_event_source_mapping_bound_the_starter(tpl):
    qs = {v["Properties"]["QueueName"]: v["Properties"] for v in res(tpl, "AWS::SQS::Queue").values()}
    q = qs["videomk-qa-lvd-queue"]
    assert q["VisibilityTimeout"] == 60 and q["RedrivePolicy"]["maxReceiveCount"] == 500 and q["SqsManagedSseEnabled"] is True and {"videomk-qa-lvd-dlq", "videomk-qa-lvd-settle-dlq"} <= set(qs)
    (m,) = res(tpl, "AWS::Lambda::EventSourceMapping").values()
    p = m["Properties"]
    assert p["ScalingConfig"] == {"MaximumConcurrency": 2} and p["BatchSize"] == 10 and p["FunctionResponseTypes"] == ["ReportBatchItemFailures"]


def test_state_machine_shape(tpl):
    asl, sm = machine(tpl)
    assert sm["StateMachineName"] == "videomk-qa-lvd" and asl["TimeoutSeconds"] == 3 * 3600 and asl["StartAt"] == "Digest"
    top = asl["States"]
    body = top["Digest"]
    assert body["Type"] == "Parallel" and body["Catch"][0]["ErrorEquals"] == ["States.ALL"] and body["Catch"][0]["Next"] == "FailDigest" and top["FailDigest"]["Next"] == "Recorded" and top["Recorded"]["Type"] == "Succeed"
    br = body["Branches"][0]["States"]
    assert list(br)[:3] == ["Probe", "Screen", "Chunks"] and br["Probe"]["Next"] == "Screen" and br["Screen"]["Next"] == "Chunks"      # the safety reading comes before anything paid
    assert br["Chunks"]["MaxConcurrency"] == 4 and br["Chunks"]["ItemsPath"] == "$.probe.chunks" and br["Chunks"]["Next"] == "Merge" and br["Merge"]["Next"] == "Describe" and br["Describe"]["Next"] == "Finish" and br["Finish"]["End"] is True
    assert br["Merge"]["Parameters"] == {"op": "merge", "event.$": "$"} and br["Finish"]["Parameters"] == {"op": "finish", "event.$": "$"} and top["FailDigest"]["Parameters"] == {"op": "fail", "event.$": "$"}
    chunk = (br["Chunks"].get("ItemProcessor") or br["Chunks"]["Iterator"])["States"]["ChunkWork"]
    scene, stt = chunk["Branches"][0]["States"], chunk["Branches"][1]["States"]
    assert scene["NeedScenes"]["Choices"][0]["Variable"] == "$.light" and scene["NeedScenes"]["Choices"][0]["Next"] == "ShortClipOneScene" and scene["NeedScenes"]["Default"] == "Scenes"   # a short clip skips the scene pass
    assert stt["HasAudio"]["Default"] == "NoAudio" and stt["SttStart"]["Next"] == "SttDone" and stt["SttDone"]["Choices"][0]["Variable"] == "$.stt.done" and "getTranscriptionJob" in stt["SttPoll"]["Resource"]   # `done`: cached or no speech: no job
    sel = chunk and (br["Chunks"].get("ItemSelector") or br["Chunks"].get("Parameters"))
    assert {"digest.$", "speech_gate.$", "light.$", "chunk.$", "fingerprint.$", "method.$", "has_audio.$", "job_id.$", "user_id.$", "key.$"} <= set(sel)
    for name, st in {**stt, **scene, **br}.items():
        for r in st.get("Retry", []):
            assert all(e.startswith("Lambda.") or e == "States.TaskFailed" for e in r["ErrorEquals"]), (name, r)      # a paid step is never retried but for transient Lambda errors
    assert scene["Scenes"]["Retry"][0]["MaxAttempts"] == 8 and br["Describe"]["Retry"][0]["MaxAttempts"] == 4


def test_every_task_gets_a_real_payload_not_the_string_dollar(tpl):
    asl, _ = machine(tpl)
    seen = []

    def walk(states):
        for name, st in states.items():
            if st["Type"] == "Task":
                seen.append(name)
                assert "Parameters" not in st or isinstance(st["Parameters"], dict), (name, st.get("Parameters"))
            for b in st.get("Branches", []):
                walk(b["States"])
            if "ItemProcessor" in st:
                walk(st["ItemProcessor"]["States"])
    walk(asl["States"])
    assert {"Probe", "Screen", "Scenes", "SttStart", "SttParse", "Merge", "Describe", "Finish", "FailDigest", "SttPoll"} <= set(seen)


def test_the_bad_end_rule_the_sweeper_the_dead_letter_queue_and_the_alarms(tpl):
    rules = {v["Properties"].get("Description", k): v["Properties"] for k, v in res(tpl, "AWS::Events::Rule").items()}
    assert len(rules) == 2
    bad = [p for p in rules.values() if "EventPattern" in p][0]["EventPattern"]
    assert bad["source"] == ["aws.states"] and bad["detail"]["status"] == ["FAILED", "TIMED_OUT", "ABORTED"]
    sweep = [p for p in rules.values() if "ScheduleExpression" in p][0]
    assert sweep["ScheduleExpression"] == "rate(1 hour)"
    settle = functions(tpl)["videomk-qa-lvd-settle"][1]["Properties"]
    assert settle["DeadLetterConfig"]["TargetArn"] and settle["Handler"] == "lv_digest_handlers.settle"
    alarms = {k: v["Properties"] for k, v in res(tpl, "AWS::CloudWatch::Alarm").items()}
    assert len(alarms) == 6 and all("No action attached" in a["AlarmDescription"] for a in alarms.values()) and not any(a.get("AlarmActions") for a in alarms.values())
    cost = [a for a in alarms.values() if a.get("MetricName") == "DigestCostUSD"][0]
    assert cost["Namespace"] == "VideoMK/VideoDigest" and cost["Threshold"] == 5.0 and cost["Period"] == 86400
    assert len(res(tpl, "AWS::CloudWatch::Dashboard")) == 1


def test_prod_keeps_its_data_and_the_names_of_the_main_stack_are_required():
    t = synth(stage="prod", is_prod=True)
    assert list(res(t, "AWS::S3::Bucket").values())[0]["DeletionPolicy"] == "Retain" and list(res(t, "AWS::DynamoDB::Table").values())[0]["DeletionPolicy"] == "Retain"
    from lv_digest_stack import VideoDigestStack
    import aws_cdk as cdk
    with pytest.raises(ValueError, match="names of the main stack"):
        VideoDigestStack(cdk.App(), "x", stage="qa", main={}, env=cdk.Environment(account=ACCOUNT, region="eu-west-1"))


def test_the_layer_must_be_built_unless_the_check_is_skipped(monkeypatch, tmp_path):
    import aws_cdk as cdk
    from lv_digest_stack import VideoDigestStack, HERE
    monkeypatch.delenv("CDK_SKIP_LAYER_CHECK", raising=False)
    if os.path.isdir(os.path.join(HERE, "layers", "lv_deps", "python")):
        pytest.skip("the layer is built here")
    with pytest.raises(ValueError, match="build_layer.sh lv_deps"):
        VideoDigestStack(cdk.App(outdir=str(tmp_path)), "x", stage="qa", main=MAIN, env=cdk.Environment(account=ACCOUNT, region="eu-west-1"))


def test_the_bundle_is_self_contained_and_loads_no_clip_module(tmp_path):
    from lv_digest_stack import bundle
    out = bundle(str(tmp_path / "b"))
    assert {"lv_handlers.py", "lv_digest_handlers.py", "lv_digest_api.py", "lv", "common", "engine"} <= set(os.listdir(out))
    code = ("import sys; sys.path.insert(0, %r); import lv_digest_api, lv_digest_handlers, lv.digest, lv.digest_passes, lv.digest_store, lv.speech_gate, common.vision_policy; "
            "bad = [m for m in ('common.vidup', 'common.vidup_media', 'common.library_video', 'common.library_video_raw', 'vidup_analyse', 'prepare_media') if m in sys.modules]; print('ok', bad)" % out)
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=str(tmp_path), env={**os.environ, "PYTHONPATH": ""})
    assert r.returncode == 0 and r.stdout.strip() == "ok []", r.stderr[-500:] + r.stdout


def test_app_py_builds_the_stack_behind_its_own_flag(tmp_path):
    ctx = {"stage": "qa", "lvDigest": "1", "lvdMainValues": json.dumps({**MAIN, "caller_roles": [ROLE]}), "lvdDailyUsd": "7", "lvdMaxActive": "4"}
    env = {**os.environ, "CDK_CONTEXT_JSON": json.dumps(ctx), "CDK_SKIP_LAYER_CHECK": "1", "CDK_OUTDIR": str(tmp_path / "out")}
    r = subprocess.run([sys.executable, "app.py"], capture_output=True, text=True, cwd=ROOT, env=env, timeout=240)
    assert r.returncode == 0, r.stderr[-800:]
    t = json.load(open(next(p for p in (tmp_path / "out").glob("videomk-qa-lvd.template.json"))))
    sm = [v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == "videomk-qa-lvd-api"][0]
    assert sm["Properties"]["Environment"]["Variables"]["DIGEST_MAX_ACTIVE"] == "4" and sm["Properties"]["Environment"]["Variables"]["DIGEST_GLOBAL_DAILY_USD"] == "7.0"


def test_r370_get_vocabulary_is_scoped_to_vmk_vocabularies_and_only_for_the_job_starter(tpl):
    got = {(n, a): json.dumps(flat(s["Resource"])) for n in functions(tpl) for s in statements_of(tpl, n) for a in acts(s) if a == "transcribe:GetVocabulary"}
    assert set(got) == {("videomk-qa-lvd-sttstart", "transcribe:GetVocabulary")}
    assert "arn:aws:transcribe:eu-west-1:123456789012:vocabulary/vmk-*" in list(got.values())[0] and "*\"" not in list(got.values())[0].replace("vmk-*", "")
    assert not any("transcribe:CreateVocabulary" in acts(s) or "transcribe:UpdateVocabulary" in acts(s) for n in functions(tpl) for s in statements_of(tpl, n))
