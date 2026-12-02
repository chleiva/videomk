"""The long-video stack (backend/lv_stack.py): its own stack, at most 125 resources (the main stack is at 491 of 500), lifecycle 7/7/30 days, least privilege read from the synthesized template, the state machine's shape
(Maps, per-video catch, settle), a token on every route, and the bundle importable on its own. It does NOT import backend_stack (and so not aws_s3vectors, which the local CDK cannot load): the main stack is
untouched by `-c longVideo=1` because app.py builds this stack in a branch that never builds the main one."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
MAIN = {"flags_table": "Flags", "customer_pool_id": "eu-west-1_abc", "client_ids": ["c1", "c2"]}
ACCOUNT = "123456789012"


def synth(**kw):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    from lv_stack import LongVideoStack
    app = cdk.App(outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-lv-cdk"))
    args = dict(stage="qa", main=MAIN, web_origins=["https://app.videomk.com"], env=cdk.Environment(account=ACCOUNT, region="eu-west-1"))
    args.update(kw)
    return Template.from_stack(LongVideoStack(app, "videomk-qa-lv", **args)).to_json()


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
    """The IAM statements of the function's role (its inline default policy)."""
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


def test_resource_count_is_far_under_the_target(tpl):
    n = len(tpl["Resources"])
    assert n <= 125, n
    assert n <= 110, n          # about 98 with slice 4 (safety, sweeper, DLQ, four more routes); the customer API of slice 5 adds about 26 and must still fit under the 125 target (or be a second stack)


def test_bucket_lifecycle_privacy_and_table(tpl):
    b = list(res(tpl, "AWS::S3::Bucket").values())[0]["Properties"]
    assert b["BucketName"] == f"videomk-qa-lv-{ACCOUNT}" or "AWS::AccountId" in json.dumps(b["BucketName"])
    assert all(b["PublicAccessBlockConfiguration"].values()) and b["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    rules = {r["Id"]: r for r in b["LifecycleConfiguration"]["Rules"]}
    exp = {i: (r["Prefix"], r["ExpirationInDays"]) for i, r in rules.items() if "ExpirationInDays" in r}
    assert exp == {"originals-7-days": ("orig/", 7), "work-7-days": ("work/", 7), "results-30-days": ("res/", 30), "scratch-1-day": ("lv-scratch/", 1), "segments-1-day": ("render/", 1)}     # originals 7 days, results 30
    assert rules["abort-partial-uploads"]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 1
    assert "aws:SecureTransport" in json.dumps(list(res(tpl, "AWS::S3::BucketPolicy").values())[0])
    t = list(res(tpl, "AWS::DynamoDB::Table").values())[0]["Properties"]
    assert t["KeySchema"] == [{"AttributeName": "job_id", "KeyType": "HASH"}] and t["TimeToLiveSpecification"] == {"AttributeName": "ttl", "Enabled": True} and t["BillingMode"] == "PAY_PER_REQUEST"


def test_the_jobs_table_has_the_user_index_for_the_list_and_only_the_api_may_query_it(tpl):
    """R222: GET /long-videos queries GSI by_user (HASH user_id, RANGE created_at, projection ALL); the API can Query that index and nothing else of the table by Query; the other functions never see it."""
    t = list(res(tpl, "AWS::DynamoDB::Table").values())[0]["Properties"]
    gsi = t["GlobalSecondaryIndexes"]
    assert len(gsi) == 1 and gsi[0]["IndexName"] == "by_user" and gsi[0]["KeySchema"] == [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}] and gsi[0]["Projection"] == {"ProjectionType": "ALL"}
    assert {d["AttributeName"] for d in t["AttributeDefinitions"]} == {"job_id", "user_id", "created_at"}
    q = [(n, s) for n in functions(tpl) for s in statements_of(tpl, n) if "dynamodb:Query" in acts(s) and "by_user" in json.dumps(flat(s["Resource"]))]
    assert [n for n, _ in q] == ["videomk-qa-lv-api"] and acts(q[0][1]) == ["dynamodb:Query"] and "/index/by_user" in json.dumps(flat(q[0][1]["Resource"]))


def test_functions_sizes_layer_and_handlers_exist(tpl):
    import lv_api
    import lv_handlers
    fns = functions(tpl)
    assert len(fns) == 12 and set(fns) == {f"videomk-qa-lv-{n}" for n in ("api", "probe", "scenes", "sttstart", "sttparse", "light", "timeline", "select", "safety", "rendersegment", "renderjoin", "settle")}
    for name, (_, f) in fns.items():
        p = f["Properties"]
        mod, fn = p["Handler"].split(".")
        assert callable(getattr(lv_api if mod == "lv_api" else lv_handlers, fn)), name
        assert p["Runtime"] == "python3.12" and p["Architectures"] == ["x86_64"] and p["Timeout"] <= 900 and len(p["Layers"]) == 1
    assert fns["videomk-qa-lv-scenes"][1]["Properties"]["MemorySize"] == 6144 and fns["videomk-qa-lv-scenes"][1]["Properties"]["Timeout"] == 900
    from lv import eta
    assert fns["videomk-qa-lv-scenes"][1]["Properties"]["ReservedConcurrentExecutions"] == 30 and 2 * eta.CHUNK_CONCURRENCY <= 30      # R213: two 2-hour jobs (13 chunks each) side by side fit
    assert fns["videomk-qa-lv-timeline"][1]["Properties"]["MemorySize"] == 3008 and fns["videomk-qa-lv-timeline"][1]["Properties"]["Timeout"] == 900      # R213: peak 236 MB measured, 3008 MB for the CPU of the frame grab
    assert "ReservedConcurrentExecutions" not in fns["videomk-qa-lv-timeline"][1]["Properties"]
    assert len(res(tpl, "AWS::Lambda::LayerVersion")) == 1


def test_least_privilege(tpl):
    all_st = [(n, s) for n in functions(tpl) for s in statements_of(tpl, n)]
    for n, s in all_st:
        for a in acts(s):
            assert not a.endswith(":*") and a != "*", (n, a)                               # no service-wide grants
    star = {(n, a) for n, s in all_st if s.get("Resource") == "*" for a in acts(s)}
    assert {a for _, a in star} <= {"transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"}, star     # Transcribe jobs have no ARN to scope by
    assert {n for n, _ in star} == {"videomk-qa-lv-sttstart", "videomk-qa-lv-sttparse"}
    bedrock = {n for n, s in all_st if any(a == "bedrock:InvokeModel" for a in acts(s))}
    assert bedrock == {"videomk-qa-lv-timeline", "videomk-qa-lv-select", "videomk-qa-lv-safety"}                  # the model is called by these three only (safety: the create flow's own small-model check)
    invokes = {(n, json.dumps(flat(s["Resource"]))) for n, s in all_st if "lambda:InvokeFunction" in acts(s)}
    assert {n for n, _ in invokes} == {"videomk-qa-lv-api", "videomk-qa-lv-settle"} and all(r.endswith("function:VideoGenerationSFLauncher\"") or r.endswith("function:VideoGenerationSFLauncher\"]") for _, r in invokes)   # ONE main-stack function
    dyn = json.dumps([s for _, s in all_st if any(a.startswith("dynamodb:") for a in acts(s))])
    assert "Wallet" not in dyn and "wallet" not in dyn.lower() and "Usage" not in dyn           # the lv stack never touches the wallet table
    starts = [s for n, s in all_st if "states:StartExecution" in acts(s)]
    assert len(starts) == 1 and "StartExecution" in json.dumps(starts) and starts[0]["Resource"] != "*"
    flags = [s for n, s in all_st if n == "videomk-qa-lv-api" and "dynamodb:GetItem" in acts(s) and "Flags" in json.dumps(flat(s["Resource"]))]
    assert len(flags) == 1                                                                 # the kill switch, read only
    # S3: only the prefixes each stage needs
    for n, s in all_st:
        if any(a.startswith("s3:") and a != "s3:ListBucket" for a in acts(s)):
            for r in (s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]):
                assert any(p in json.dumps(flat(r)) for p in ("/orig/*", "/work/*", "/res/*", "/lv-scratch/*", "/render/*", "-media-123456789012/v/*/original.*", "-media-123456789012/v/*.mp4")), (n, r)   # (R237: the library originals, read only: see test_library_source_is_read_only_and_narrow)
    # a missing key must answer 404 (not 403): every function that can read a key under a prefix may also list that prefix (the first live run failed here: moto does not enforce IAM, the template test does)
    for n in functions(tpl):
        st = statements_of(tpl, n)
        read = {p for s in st if "s3:GetObject" in acts(s) for r in (s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]) for p in ("orig", "work", "res", "lv-scratch", "render") if f"/{p}/*" in json.dumps(flat(r))}
        listed = {p.split("/")[0] for s in st if "s3:ListBucket" in acts(s) for p in s["Condition"]["StringLike"]["s3:prefix"]}
        assert (read - {"orig"}) <= listed, (n, read - listed)                                       # (the original is only READ through a signed link by the other stages; probe and the API head it and list it)
        assert "orig" in listed or n not in ("videomk-qa-lv-probe", "videomk-qa-lv-api")
        assert all("Condition" in s for s in st if "s3:ListBucket" in acts(s)), n                       # never the whole bucket
    deleters = {n for n, s in all_st if "s3:DeleteObject" in acts(s)}
    assert "videomk-qa-lv-api" in deleters and not deleters & {"videomk-qa-lv-probe", "videomk-qa-lv-timeline", "videomk-qa-lv-select", "videomk-qa-lv-safety", "videomk-qa-lv-settle"}       # the API deletes originals on "cancel and delete", only under orig/
    assert all("/orig/*" in json.dumps(flat(s["Resource"])) for n, s in all_st if n == "videomk-qa-lv-api" and ("s3:DeleteObject" in acts(s) or "s3:AbortMultipartUpload" in acts(s)))
    stops = [(n, s) for n, s in all_st if "states:StopExecution" in acts(s) or "states:DescribeExecution" in acts(s)]
    assert {n for n, _ in stops} == {"videomk-qa-lv-api", "videomk-qa-lv-settle"} and all(":execution:videomk-qa-lv:*" in json.dumps(flat(s["Resource"])) for _, s in stops)       # only this machine's executions
    safety = [s for n, s in all_st if n == "videomk-qa-lv-safety"]
    assert not any(a.startswith("transcribe:") or a.startswith("lambda:") for s in safety for a in acts(s)) and not any("Wallet" in json.dumps(flat(s["Resource"])) for s in safety)
    assert not [n for n, s in all_st if n == "videomk-qa-lv-settle" and any(a.startswith("s3:") for a in acts(s))]       # settle touches the row and the launcher only


def machine(t):
    """The state machine definition as a dict (ARNs of functions replaced by the word ARN) and its properties."""
    sm = list(res(t, "AWS::StepFunctions::StateMachine").values())[0]["Properties"]
    text = "".join(p if isinstance(p, str) else "ARN" for p in sm["DefinitionString"]["Fn::Join"][1])
    return json.loads(text), sm


def test_state_machine_shape(tpl):
    asl, sm = machine(tpl)
    assert sm["StateMachineName"] == "videomk-qa-lv" and asl["TimeoutSeconds"] == 3 * 3600
    top = asl["States"]
    assert asl["StartAt"] == "Videos" and top["Videos"]["MaxConcurrency"] == 4 and top["Videos"]["Next"] == "Settle" and top["Videos"]["Catch"][0]["Next"] == "Settle" and top["Settle"]["Next"] == "Done"

    def proc(s):
        return (s.get("ItemProcessor") or s.get("Iterator"))["States"]
    video = proc(top["Videos"])["Video"]
    assert video["Type"] == "Parallel" and video["Catch"][0]["Next"] == "FailVideo" and video["Catch"][0]["ErrorEquals"] == ["States.ALL"]        # one video failing does not stop the others
    br = video["Branches"][0]["States"]
    assert list(br)[:1] == ["SafetyPrompt"] and br["SafetyPrompt"]["Next"] == "Probe" and br["Probe"]["Next"] == "Chunks"      # the request text is checked before anything is paid
    from lv import eta
    assert br["Chunks"]["MaxConcurrency"] == 13 == eta.CHUNK_CONCURRENCY and br["Chunks"]["ItemsPath"] == "$.probe.chunks" and br["Chunks"]["Next"] == "Merge"      # R213: 13 chunks (a 123.6-minute video) in one wave; the ETA model uses the same number (this assertion used to be swallowed by the comment above)
    assert br["Windows"]["MaxConcurrency"] == 4 and br["Reduce"]["Next"] == "Select" and br["Select"]["Next"] == "SafetyTranscript" and br["SafetyTranscript"]["Next"] == "CutAsked"      # the chosen words are checked before the render
    assert br["RenderSegments"]["MaxConcurrency"] == 10 and br["RenderSegments"]["ItemsPath"] == "$.select.render_items" and br["RenderSegments"]["Next"] == "RenderJoin" and br["RenderJoin"]["Next"] == "WriteResult"
    choice = br["CutAsked"]
    assert choice["Choices"][0]["Variable"] == "$.render" and choice["Choices"][0]["Next"] == "RenderSegments" and choice["Default"] == "WriteResult"
    chunk = proc(br["Chunks"])["ChunkWork"]
    scene_branch, stt_branch = chunk["Branches"][0]["States"], chunk["Branches"][1]["States"]
    assert list(scene_branch) == ["Scenes"]                                                       # the scene pass runs IN PARALLEL with speech to text
    assert stt_branch["HasAudio"]["Default"] == "NoAudio" and stt_branch["SttStart"]["Next"] == "SttDone" and stt_branch["SttWait"]["Next"] == "SttPoll" and stt_branch["SttPoll"]["Next"] == "SttStatus"
    assert "getTranscriptionJob" in stt_branch["SttPoll"]["Resource"] and stt_branch["SttStatus"]["Default"] == "SttParse" and stt_branch["SttWait"]["Seconds"] == 20           # polling is the SDK integration: no compute while waiting
    # no Retry on a paid step except for transient Lambda service errors (and the status poll, which is free)
    for name, st in {**stt_branch, **br}.items():
        for r in st.get("Retry", []):
            assert all(e.startswith("Lambda.") or e == "States.TaskFailed" for e in r["ErrorEquals"]), (name, r)
    assert br["Select"]["Retry"][0]["ErrorEquals"][0].startswith("Lambda.") and stt_branch["SttStart"]["Retry"][0]["MaxAttempts"] == 4


def test_every_task_gets_a_real_payload_not_the_string_dollar(tpl):
    """The first live attempt failed because a task's Parameters was the string "$" (the function received a string): every Task's Parameters is absent (the state's input) or an object."""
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
    assert {"Probe", "Scenes", "SttStart", "SttParse", "Timeline", "Select", "RenderSegment", "RenderJoin", "Settle", "Merge", "Reduce", "WriteResult", "FailVideo", "SttPoll", "SafetyPrompt", "SafetyTranscript"} <= set(seen)
    br = asl["States"]["Videos"]["ItemProcessor"]["States"]["Video"]["Branches"][0]["States"]
    assert "Parameters" not in br["Probe"] and br["Merge"]["Parameters"] == {"op": "merge", "event.$": "$"}


def test_every_route_needs_the_customer_token_and_the_failed_execution_rule_runs_settle(tpl):
    routes = res(tpl, "AWS::ApiGatewayV2::Route")
    keys = sorted(r["Properties"]["RouteKey"] for r in routes.values())
    assert keys == ["GET /long-videos", "GET /long-videos/{id}", "POST /long-videos", "POST /long-videos/quote", "POST /long-videos/upload-slot", "POST /long-videos/upload-slot/complete", "POST /long-videos/upload-slot/parts", "POST /long-videos/{id}/cancel", "POST /long-videos/{id}/resume"]
    assert all(r["Properties"]["AuthorizationType"] == "JWT" for r in routes.values())
    auth = list(res(tpl, "AWS::ApiGatewayV2::Authorizer").values())[0]["Properties"]
    assert auth["JwtConfiguration"]["Audience"] == ["c1", "c2"] and "eu-west-1_abc" in json.dumps(flat(auth["JwtConfiguration"]["Issuer"]))
    rules = [r["Properties"] for r in res(tpl, "AWS::Events::Rule").values()]
    rule = next(r for r in rules if "EventPattern" in r)
    assert rule["EventPattern"]["detail"]["status"] == ["FAILED", "TIMED_OUT", "ABORTED"] and "settle" in json.dumps(rule["Targets"]).lower()
    sweeper = next(r for r in rules if "ScheduleExpression" in r)
    assert sweeper["ScheduleExpression"] == "rate(1 hour)" and "settle" in json.dumps(sweeper["Targets"]).lower()               # the hourly sweeper of orphan reservations runs the settle function


def test_the_settle_path_has_a_dead_letter_queue_and_an_alarm(tpl):
    q = list(res(tpl, "AWS::SQS::Queue").values())
    assert len(q) == 1 and q[0]["Properties"]["QueueName"] == "videomk-qa-lv-settle-dlq" and q[0]["Properties"]["MessageRetentionPeriod"] == 14 * 86400
    _, settle = functions(tpl)["videomk-qa-lv-settle"]
    assert "DeadLetterConfig" in settle["Properties"]                                                                          # async invokes that fail after their retries
    rules = [r["Properties"] for r in res(tpl, "AWS::Events::Rule").values()]
    assert len(rules) == 2 and all(t.get("DeadLetterConfig") for r in rules for t in r["Targets"])                                # the status-change rule and the sweeper
    dlq_alarm = [a for a in res(tpl, "AWS::CloudWatch::Alarm").values() if "ApproximateNumberOfMessagesVisible" in json.dumps(a)]
    assert len(dlq_alarm) == 1 and dlq_alarm[0]["Properties"]["Threshold"] == 1 and "AlarmActions" not in dlq_alarm[0]["Properties"]


def test_slice4_environment_and_multipart_cors(tpl):
    envs = [f["Properties"]["Environment"]["Variables"] for f in res(tpl, "AWS::Lambda::Function").values() if "Environment" in f["Properties"] and "LV_BUCKET" in f["Properties"]["Environment"]["Variables"]]
    assert envs and all("LV_JOBS_PER_DAY" not in e and e["VIDEO_RECOVERY"] == "1" and e["MAX_VIDEO_RESUMES"] == "2" for e in envs)     # R222: the daily limit is per plan (plans config); the env is only an optional upper bound, absent by default
    b = list(res(tpl, "AWS::S3::Bucket").values())[0]["Properties"]
    put = [r for r in b["CorsConfiguration"]["CorsRules"] if r["AllowedMethods"] == ["PUT"]]
    assert put and put[0]["ExposedHeaders"] == ["ETag"]                                                                       # the multipart parts: the page reads each part's ETag
    assert '"LV_JOBS_PER_DAY": "25"' in json.dumps(synth(jobs_per_day=25))      # `-c lvJobsPerDay=25`: an upper bound on every plan's limit


def test_alarms_dashboard_and_the_cost_metric(tpl):
    alarms = res(tpl, "AWS::CloudWatch::Alarm")
    assert len(alarms) == 6 and not any("AlarmActions" in a["Properties"] for a in alarms.values())          # no action attached: the owner decides
    cost = [a for a in alarms.values() if "JobCostUSD" in json.dumps(a)]
    assert len(cost) == 1 and cost[0]["Properties"]["Threshold"] == 25 and cost[0]["Properties"]["Period"] == 86400 and "VideoMK/LongVideo" in json.dumps(cost[0])     # the daily USD ceiling on the settle step's metric
    assert len(res(tpl, "AWS::CloudWatch::Dashboard")) == 1


def test_prod_never_gets_credits_off_and_the_customer_api_is_not_built_yet():
    with pytest.raises(ValueError, match="QA only"):
        synth(stage="prod", is_prod=True, credits_off=True)
    with pytest.raises(NotImplementedError):
        synth(customer_api=True)
    t = synth(credits_off=True)
    envs = json.dumps([f["Properties"]["Environment"] for f in res(t, "AWS::Lambda::Function").values() if "Environment" in f["Properties"]])
    assert '"LV_CREDITS": "off"' in envs
    # with credits off the functions get no invoke permission on the launcher at all
    assert "VideoGenerationSFLauncher" not in json.dumps([p for p in res(t, "AWS::IAM::Policy").values()])
    prod = synth(stage="prod", is_prod=True)
    assert '"LV_CREDITS": "launcher"' in json.dumps(prod) and list(res(prod, "AWS::S3::Bucket").values())[0]["DeletionPolicy"] == "Retain"


def test_the_layer_must_be_built_unless_the_check_is_skipped(monkeypatch, tmp_path):
    import aws_cdk as cdk
    from lv_stack import LongVideoStack, HERE
    monkeypatch.delenv("CDK_SKIP_LAYER_CHECK", raising=False)
    if os.path.isdir(os.path.join(HERE, "layers", "lv_deps", "python")):
        pytest.skip("the layer is built here")
    with pytest.raises(ValueError, match="build_layer.sh lv_deps"):
        LongVideoStack(cdk.App(outdir=str(tmp_path)), "x", stage="qa", main=MAIN, web_origins=[], env=cdk.Environment(account=ACCOUNT, region="eu-west-1"))


def test_the_bundle_is_self_contained(tmp_path):
    from lv_stack import bundle
    out = bundle(str(tmp_path / "b"))
    assert {"lv_handlers.py", "lv_api.py", "lv", "common", "engine"} <= set(os.listdir(out)) and os.path.exists(os.path.join(out, "engine", "llm.py")) 
    # the handlers import from the bundle alone (plus site-packages): nothing is read from the repository
    code = "import sys; sys.path.insert(0, %r); import lv_handlers, lv_api, lv.pipeline, lv.settle, common.intake, common.safety; from common import intake; from engine import llm; print('ok', lv_handlers.__file__)" % out
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=str(tmp_path), env={**os.environ, "PYTHONPATH": ""})
    assert r.returncode == 0 and r.stdout.startswith("ok " + out), r.stderr[-400:]


def test_the_api_may_only_read_the_stop_table_for_the_account_pause_slice4b():
    """The long-video start and resume read the main stack's stop table (the normal flow's 3 stops in 24 h); the API can Query it and nothing more: no PutItem (only the Safety function records a stop)."""
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        t = synth(main={**MAIN, "safety_table": "StopTable"})
    finally:
        os.chdir(cwd)

    def on_stops(name):
        return [s for s in statements_of(t, name) if "table/StopTable" in json.dumps(flat(s["Resource"]))]
    assert {a for s in on_stops("videomk-qa-lv-api") for a in acts(s)} == {"dynamodb:Query"}
    assert {a for s in on_stops("videomk-qa-lv-safety") for a in acts(s)} == {"dynamodb:PutItem", "dynamodb:Query"}
    assert not [n for n in ("videomk-qa-lv-probe", "videomk-qa-lv-timeline", "videomk-qa-lv-select", "videomk-qa-lv-settle", "videomk-qa-lv-light") if on_stops(n)]
    api_env = functions(t)["videomk-qa-lv-api"][1]["Properties"]["Environment"]["Variables"]
    assert api_env["SAFETY_TABLE"] == "StopTable" and api_env["FLAGS_TABLE"] == "Flags"      # the flags table is already read-granted to the API (the kill switch item)


LIB_READERS = {"videomk-qa-lv-probe", "videomk-qa-lv-scenes", "videomk-qa-lv-sttstart", "videomk-qa-lv-timeline", "videomk-qa-lv-rendersegment", "videomk-qa-lv-renderjoin"}


def test_library_source_is_read_only_and_narrow(tpl):
    """R237: a My media video is read IN PLACE. Proven from the synthesized template (a deploy is needed only to prove the live S3 call): the six functions that read the source get s3:GetObject on the video originals of the media
    bucket and NOTHING else there (no list, put, delete, abort, no other prefix, no `*` bucket), and every other function, the API included, gets no media-bucket right at all."""
    media = "videomk-qa-media-123456789012"
    all_st = [(n, s) for n in functions(tpl) for s in statements_of(tpl, n)]
    touching = [(n, s) for n, s in all_st if media in json.dumps(flat(s["Resource"]))]
    assert touching and {n for n, _ in touching} == LIB_READERS                                           # the API, settle, select, safety, light, stt_parse have none
    for n, s in touching:
        assert acts(s) == ["s3:GetObject"], (n, acts(s))                                                # read only: no put, delete, abort, list, tagging
        res_ = s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]
        assert sorted(res_) == sorted([f"arn:aws:s3:::{media}/v/*/original.*", f"arn:aws:s3:::{media}/v/*.mp4"]), (n, res_)   # video originals only: never a poster (poster.jpg), a thumbnail (t/), a photo (o/), the bucket itself or *
    text = json.dumps([s for _, s in all_st])
    assert f"arn:aws:s3:::{media}\"" not in text and f"{media}/*" not in text and "arn:aws:s3:::*" not in text
    # the writes of the lv stack stay in its own work bucket: nothing that deletes or writes can name the media bucket
    assert not [n for n, s in all_st if media in json.dumps(flat(s["Resource"])) and any(a in acts(s) for a in ("s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListBucket", "s3:PutObjectAcl"))]
    # the job functions know the bucket by name (no cross-stack reference) and the API knows it too only as an env name (it never reads it)
    for n, (_, f) in functions(tpl).items():
        assert f["Properties"]["Environment"]["Variables"]["LV_LIBRARY_BUCKET"] == media, n


def test_library_bucket_name_follows_the_main_stacks_value_when_given():
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        t = synth(main={**MAIN, "media_bucket": "videomk-qa-media-999999999999"})
    finally:
        os.chdir(cwd)
    text = json.dumps(t)
    assert "videomk-qa-media-999999999999/v/*/original.*" in text and "videomk-qa-media-123456789012" not in text


def test_r370_get_vocabulary_is_scoped_to_vmk_vocabularies_and_only_for_the_job_starter(tpl):
    got = {(n, a): json.dumps(flat(s["Resource"])) for n in functions(tpl) for s in statements_of(tpl, n) for a in acts(s) if a == "transcribe:GetVocabulary"}
    assert set(got) == {("videomk-qa-lv-sttstart", "transcribe:GetVocabulary")}
    assert "arn:aws:transcribe:eu-west-1:123456789012:vocabulary/vmk-*" in list(got.values())[0] and "*\"" not in list(got.values())[0].replace("vmk-*", "")
    assert not any("transcribe:CreateVocabulary" in acts(s) or "transcribe:UpdateVocabulary" in acts(s) for n in functions(tpl) for s in statements_of(tpl, n))
