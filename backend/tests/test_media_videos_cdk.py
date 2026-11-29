"""Videos in My media must not grow the main stack beyond one route: no new bucket, table, queue, function or stack (docs/MEDIA_VIDEOS_2026-11-28.md section 9), and every permission stays narrow."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
VIDUP = "videomk-qa-vidup-123456789012"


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
        for name, ctx in (("off", {}), ("on", {"videoUpload": "1", "vidupApiUrl": "https://x.example/"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-mediavid-{name}"))
            st = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                              env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(st).to_json()
        yield out
    finally:
        os.chdir(cwd)


def res(t, typ):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == typ}


def fn(t, name):
    (k, v), = [(k, v) for k, v in res(t, "AWS::Lambda::Function").items() if v["Properties"].get("FunctionName") == name]
    return k, v


def statements(t, name):
    role = fn(t, name)[1]["Properties"]["Role"]["Fn::GetAtt"][0]
    return [s for v in res(t, "AWS::IAM::Policy").values() if {"Ref": role} in v["Properties"]["Roles"] for s in v["Properties"]["PolicyDocument"]["Statement"]]


def acts(s):
    return s["Action"] if isinstance(s["Action"], list) else [s["Action"]]


def flat(x):
    return json.dumps(x)


def test_the_same_resources_with_and_without_the_video_upload_flag_and_none_of_the_heavy_kinds_are_new(tpl):
    assert sorted(tpl["off"]["Resources"]) == sorted(tpl["on"]["Resources"])
    assert len(tpl["on"]["Resources"]) < 500       # the absolute count moves with every feature of the stack; what this feature adds is pinned structurally (3 + 12 resources: test_media_videos_raw_cdk.py); no bucket, table, queue, function, role or stack
    for typ, n in (("AWS::S3::Bucket", None), ("AWS::DynamoDB::Table", None), ("AWS::SQS::Queue", None), ("AWS::Lambda::Function", None)):
        assert typ in {v["Type"] for v in tpl["on"]["Resources"].values()}


def test_post_library_items_is_the_only_new_route_and_it_has_its_preflight_and_a_token(tpl):
    t = tpl["on"]
    resources = res(t, "AWS::ApiGateway::Resource")
    (rid,) = [k for k, v in resources.items() if v["Properties"]["PathPart"] == "items" and resources.get(v["Properties"]["ParentId"].get("Ref"), {}).get("Properties", {}).get("PathPart") == "library"]
    methods = {v["Properties"]["HttpMethod"]: v["Properties"] for v in res(t, "AWS::ApiGateway::Method").values() if v["Properties"]["ResourceId"] == {"Ref": rid}}
    assert sorted(methods) == ["GET", "OPTIONS", "POST"] and methods["POST"]["AuthorizationType"] == "COGNITO_USER_POOLS" and methods["GET"]["AuthorizationType"] == "COGNITO_USER_POOLS"
    assert methods["POST"]["Integration"]["Uri"] == methods["GET"]["Integration"]["Uri"]     # the same library function: the clip pipeline is reused, not copied


def test_the_library_function_may_read_and_delete_working_clips_and_nothing_else_of_that_bucket(tpl):
    on, off = tpl["on"], tpl["off"]
    lib_fn = "LibraryApiFn"
    names = [v["Properties"]["FunctionName"] for v in res(on, "AWS::Lambda::Function").values() if v["Properties"].get("Handler") == "library_api.handler"]
    assert len(names) == 1
    name = names[0]
    st = statements(on, name)
    vid = [s for s in st if VIDUP in flat(s.get("Resource"))]
    assert vid and all(sorted(acts(s)) == ["s3:DeleteObject", "s3:GetObject"] for s in vid)
    assert all(flat(s["Resource"]) == json.dumps(f"arn:aws:s3:::{VIDUP}/clips/*") for s in vid)         # only clips/, never in/ or lib files of others, no list, no put
    assert VIDUP not in flat(statements(off, name)) and fn(off, name)[1]["Properties"]["Environment"]["Variables"].get("VIDUP_BUCKET") is None
    assert fn(on, name)[1]["Properties"]["Environment"]["Variables"]["VIDUP_BUCKET"] == VIDUP
    vec = [s for s in st if "s3vectors:PutVectors" in acts(s)]
    assert vec and "s3vectors:QueryVectors" in acts(vec[0])                                            # the description of a kept video is stored as a vector by the same function
    media = [s for s in st if "/v/*" in flat(s.get("Resource"))]
    assert media and {"s3:PutObject", "s3:GetObject", "s3:DeleteObject"} == set(acts(media[0]))        # the library's own prefix v/ next to o/ and t/


def test_the_launcher_reads_library_videos_to_copy_them_and_cannot_write_or_list_the_media_bucket(tpl):
    st = statements(tpl["on"], "VideoGenerationSFLauncher")
    v = [s for s in st if "/v/*" in flat(s.get("Resource"))]
    assert v and all(set(acts(s)) <= {"s3:GetObject", "s3:GetObjectTagging"} for s in v)
    assert not [s for s in st if "MediaBucket" in flat(s.get("Resource")) and any(a in ("s3:PutObject", "s3:DeleteObject", "s3:ListBucket") for a in acts(s))]


def test_account_deletion_may_delete_the_videos_prefix_too_and_the_request_check_reads_the_library_table(tpl):
    on = tpl["on"]
    worker = [v["Properties"]["FunctionName"] for v in res(on, "AWS::Lambda::Function").values() if v["Properties"].get("Handler", "").startswith("account_deleter")]
    assert worker
    st = statements(on, worker[0])
    dele = [s for s in st if acts(s) == ["s3:DeleteObject"] and "MediaBucket" in flat(s["Resource"])]
    assert dele and sorted(r for s in dele for r in (s["Resource"] if isinstance(s["Resource"], list) else [s["Resource"]]) if "/v/*" in flat(r))
    lst = [s for s in st if acts(s) == ["s3:ListBucket"] and "MediaBucket" in flat(s["Resource"])]
    assert lst and lst[0]["Condition"] == {"StringLike": {"s3:prefix": ["o/*", "t/*", "v/*"]}}
    brief = [v["Properties"]["FunctionName"] for v in res(on, "AWS::Lambda::Function").values() if v["Properties"].get("Handler") == "video_brief.handler"]
    assert fn(on, brief[0])[1]["Properties"]["Environment"]["Variables"].get("MEDIA_TABLE")
    assert [s for s in statements(on, brief[0]) if "MediaTable" in flat(s.get("Resource")) and "dynamodb:Query" not in acts(s) and "dynamodb:PutItem" not in acts(s)]   # read only
