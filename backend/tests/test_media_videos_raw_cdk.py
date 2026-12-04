"""RAW videos in My media on the infrastructure (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 9): the main stack gains three API routes and policy text only (14 resources, no bucket, table, queue, function, role
or stack); the library function may start the analysis function by its fixed name and nothing else; multipart rights are on v/* only; the video-upload stack gets exactly the media rights it needs, and only when it
is told the media table."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
ACCT, REGION = "123456789012", "eu-west-1"
MAIN = {"usage_table": "Usage", "flags_table": "Flags", "entitlements_table": "Ent", "safety_table": "Safety", "plans_param": "/videomk/qa/plans", "customer_pool_id": "eu-west-1_abc", "client_ids": ["c1"]}


@pytest.fixture(scope="module")
def tpl():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    cwd = os.getcwd()
    os.chdir(ROOT)
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    try:
        from backend_stack import BackendStack
        from vidup_stack import VideoUploadStack
        out = {}
        for name, ctx in (("off", {}), ("on", {"videoUpload": "1", "vidupApiUrl": "https://x.example/"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-rawvid-{name}"))
            st = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": ACCT, "region": REGION, "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"],
                                                                         "webOrigins": ["https://app.videomk.com"]}, env=cdk.Environment(account=ACCT, region=REGION))
            out[name] = Template.from_stack(st).to_json()
        for name, main in (("vidup_plain", MAIN), ("vidup_media", {**MAIN, "media_table": "MediaTbl"})):
            app = cdk.App(outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-rawvid-{name}"))
            out[name] = Template.from_stack(VideoUploadStack(app, "videomk-qa-vidup", stage="qa", main=main, web_origins=["https://app.videomk.com"], env=cdk.Environment(account=ACCT, region=REGION))).to_json()
        yield out
    finally:
        os.chdir(cwd)


def res(t, typ):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == typ}


def fn_by_handler(t, handler):
    (k, v), = [(k, v) for k, v in res(t, "AWS::Lambda::Function").items() if v["Properties"].get("Handler") == handler]
    return k, v


def fn_by_name(t, suffix):
    (k, v), = [(k, v) for k, v in res(t, "AWS::Lambda::Function").items() if str(v["Properties"].get("FunctionName", "")).endswith(suffix)]
    return k, v


def statements(t, fn):
    role = fn[1]["Properties"]["Role"]["Fn::GetAtt"][0]
    return [s for v in res(t, "AWS::IAM::Policy").values() if {"Ref": role} in v["Properties"]["Roles"] for s in v["Properties"]["PolicyDocument"]["Statement"]]


def acts(s):
    return s["Action"] if isinstance(s["Action"], list) else [s["Action"]]


def flat(x):
    return json.dumps(x)


def test_the_main_stack_gains_two_resources_and_none_of_the_heavy_kinds(tpl):
    """The stack is close to CloudFormation's 500 (QA with every flag is at 489 before this feature): raw videos have NO resource of their own. The slot is `POST /library/items` (the body decides:
    `clip_id` keeps a clip, `size_bytes` or `items` adds a raw video), the poll is `GET /library/items?ids=`, and the one new method is `POST /library/items/{item_id}` (the file has arrived)."""
    on, off = tpl["on"], tpl["off"]
    assert sorted(on["Resources"]) == sorted(off["Resources"]) and len(on["Resources"]) < 500
    resources = res(on, "AWS::ApiGateway::Resource")
    assert not [k for k in resources if k.startswith("VideoMkApiusersuseridlibraryvideos")]
    (item,) = [k for k in resources if k.startswith("VideoMkApiusersuseridlibraryitemsitemid") and not k.endswith("delete")]
    methods = {v["Properties"]["HttpMethod"]: v["Properties"] for v in res(on, "AWS::ApiGateway::Method").values() if v["Properties"]["ResourceId"] == {"Ref": item}}
    assert sorted(methods) == ["GET", "OPTIONS", "POST"] and methods["POST"]["AuthorizationType"] == "COGNITO_USER_POOLS" and methods["GET"]["AuthorizationType"] == "COGNITO_USER_POOLS"
    assert methods["POST"]["Integration"]["Uri"] == methods["GET"]["Integration"]["Uri"]                        # the library function
    # 3 Dec 2026 (api_integration.py): the library function has ONE invoke permission for all its routes on this API (it had one or two per route: 33), so the new method adds none
    perms = [v["Properties"] for v in res(on, "AWS::Lambda::Permission").values() if v["Properties"]["FunctionName"] == methods["POST"]["Integration"]["Uri"]["Fn::Join"][1][-2] and v["Properties"]["Principal"] == "apigateway.amazonaws.com"]
    assert len(perms) == 1 and json.dumps(perms[0]["SourceArn"]).endswith('"/*/*/*"]]}') and '"Ref": "VideoMkApi' in json.dumps(perms[0]["SourceArn"])


def test_the_library_function_starts_the_analysis_function_by_name_and_has_multipart_rights_on_videos_only(tpl):
    on, off = tpl["on"], tpl["off"]
    f = fn_by_handler(on, "library_api.handler")
    st = statements(on, f)
    inv = [s for s in st if "lambda:InvokeFunction" in acts(s)]
    assert len(inv) == 1 and acts(inv[0]) == ["lambda:InvokeFunction"] and inv[0]["Resource"] == f"arn:aws:lambda:{REGION}:{ACCT}:function:videomk-qa-vidup-analyse"       # one function, no wildcard
    assert f[1]["Properties"]["Environment"]["Variables"]["VIDUP_ANALYSE_FUNCTION"] == "videomk-qa-vidup-analyse"
    mp = [s for s in st if "s3:AbortMultipartUpload" in acts(s)]
    assert len(mp) == 1 and sorted(acts(mp[0])) == ["s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"] and mp[0]["Resource"]["Fn::Join"][1][-1] == "/v/*"      # videos only: not o/ (photos) or t/
    assert "videomk-qa-vidup-analyse" not in flat(statements(off, fn_by_handler(off, "library_api.handler")))      # nothing without the video-upload flag
    assert "VIDUP_ANALYSE_FUNCTION" not in f"{fn_by_handler(off, 'library_api.handler')[1]['Properties']['Environment']['Variables']}"


def test_the_media_bucket_accepts_put_for_parts_from_the_web_origins_only_and_exposes_the_etag(tpl):
    (b,) = [v for v in res(tpl["on"], "AWS::S3::Bucket").values() if v["Properties"].get("BucketName") == f"videomk-qa-media-{ACCT}"]
    rule = b["Properties"]["CorsConfiguration"]["CorsRules"][0]
    assert "PUT" in rule["AllowedMethods"] and "*" not in rule["AllowedOrigins"] and rule["ExposedHeaders"] == ["ETag"]
    assert {r["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] for r in b["Properties"]["LifecycleConfiguration"]["Rules"] if "AbortIncompleteMultipartUpload" in r} == {2}   # a forgotten multipart costs nothing after 2 days


def test_the_sweeper_may_delete_and_abort_on_videos_and_cannot_read_or_write_them(tpl):
    st = statements(tpl["on"], fn_by_handler(tpl["on"], "library_sweeper.handler"))
    v = [s for s in st if "/v/*" in flat(s.get("Resource"))]
    assert len(v) == 1 and sorted(acts(v[0])) == ["s3:AbortMultipartUpload", "s3:DeleteObject"]


def test_the_launcher_got_nothing_new_and_still_cannot_write_the_media_bucket(tpl):
    on, off = tpl["on"], tpl["off"]
    l_on, l_off = fn_by_name(on, "VideoGenerationSFLauncher"), fn_by_name(off, "VideoGenerationSFLauncher")
    media = lambda st: [s for s in st if "MediaBucket" in flat(s.get("Resource"))]      # noqa: E731
    assert media(statements(on, l_on)) == media(statements(off, l_off)) and media(statements(on, l_on))      # the same as without the flag
    assert all(set(acts(s)) <= {"s3:GetObject", "s3:GetObjectTagging"} for s in media(statements(on, l_on)))
    assert not [s for s in media(statements(on, l_on)) if set(acts(s)) & {"s3:PutObject", "s3:DeleteObject", "s3:ListBucket"}]


# ======================================================================== the video-upload stack
def test_without_the_media_table_the_vidup_stack_is_what_it_was(tpl):
    t = tpl["vidup_plain"]
    keys = sorted(v["Properties"]["RouteKey"] for v in res(t, "AWS::ApiGatewayV2::Route").values())
    assert "POST /users/{user_id}/video-uploads/from-library" not in keys and len(keys) == 5
    assert "MEDIA_TABLE" not in flat(fn_by_name(t, "-analyse")[1]["Properties"]["Environment"])
    assert "videomk-qa-media" not in flat(t)


def test_with_the_media_table_the_vidup_stack_gets_one_route_and_exactly_the_media_rights(tpl):
    t = tpl["vidup_media"]
    plain = tpl["vidup_plain"]
    assert len(t["Resources"]) == len(plain["Resources"]) + 2                                                    # a route and its integration permission: no function, bucket, table or role is new
    routes = {v["Properties"]["RouteKey"]: v["Properties"] for v in res(t, "AWS::ApiGatewayV2::Route").values()}
    r = routes["POST /users/{user_id}/video-uploads/from-library"]
    assert r["AuthorizationType"] == "JWT"
    an, api = fn_by_name(t, "-analyse"), fn_by_name(t, "-api")
    env = an[1]["Properties"]["Environment"]["Variables"]
    assert env["MEDIA_TABLE"] == "MediaTbl" and env["MEDIA_BUCKET"] == f"videomk-qa-media-{ACCT}" and env["VECTOR_BUCKET"] == f"videomk-qa-vec-{ACCT}" and env["VECTOR_INDEX"] == "photos"
    st = statements(t, an)
    mb = f"arn:aws:s3:::videomk-qa-media-{ACCT}"
    get = [s for s in st if s["Action"] == "s3:GetObject" and f"{mb}/v/*" in flat(s["Resource"])]
    assert len(get) == 1 and get[0]["Resource"] == f"{mb}/v/*"                                                       # the originals, nothing else of the media bucket
    put = [s for s in st if "s3:PutObject" in acts(s) and mb in flat(s["Resource"])]
    assert len(put) == 1 and sorted(acts(put[0])) == ["s3:DeleteObject", "s3:PutObject"] and sorted(put[0]["Resource"]) == [f"{mb}/t/*", f"{mb}/v/*"]
    assert not [s for s in st if mb in flat(s.get("Resource")) and ("s3:ListBucket" in acts(s) or "o/*" in flat(s["Resource"]))]       # not the photos, no listing
    ddb = [s for s in st if "dynamodb:ConditionCheckItem" in acts(s)]
    assert len(ddb) == 1 and "dynamodb:Query" not in acts(ddb[0]) and "dynamodb:Scan" not in acts(ddb[0]) and "MediaTbl" in flat(ddb[0]["Resource"])
    vec = [s for s in st if "s3vectors:PutVectors" in acts(s)]
    assert len(vec) == 1 and acts(vec[0]) == ["s3vectors:PutVectors"] and vec[0]["Resource"].endswith(f":bucket/videomk-qa-vec-{ACCT}/index/photos")      # put only: it can neither query nor delete vectors
    api_st = statements(t, api)
    media_api = [s for s in api_st if "MediaTbl" in flat(s.get("Resource"))]
    assert len(media_api) == 1 and acts(media_api[0]) == ["dynamodb:GetItem"]                                         # the API only reads the library row
    assert not [s for s in api_st if mb in flat(s.get("Resource"))]                                                   # and touches no media file


def test_the_create_request_model_of_the_api_accepts_a_library_media_entry_that_is_an_id_or_an_id_with_start_and_sound(tpl):
    """QA found it: API Gateway's request model of POST /videos/generate only allowed strings in `library_media`, so {id, start, sound} was refused with 'Invalid request body' before the launcher ran."""
    models = [v["Properties"]["Schema"] for v in res(tpl["on"], "AWS::ApiGateway::Model").values() if "library_media" in json.dumps(v["Properties"].get("Schema", {}))]
    assert models
    for schema in models:
        items = schema["properties"]["library_media"]["items"]
        kinds = sorted(o["type"] for o in items["oneOf"])
        assert kinds == ["object", "string"]
        obj = [o for o in items["oneOf"] if o["type"] == "object"][0]
        assert obj["required"] == ["id"] and obj["additionalProperties"] is False and set(obj["properties"]) == {"id", "start", "sound"}
        assert obj["properties"]["start"] == {"type": "number", "minimum": 0, "maximum": 600} and obj["properties"]["sound"] == {"type": "boolean"}
        assert [o for o in items["oneOf"] if o["type"] == "string"][0]["pattern"] == "^[0-9a-f]{16}$"


def test_the_create_request_model_takes_a_number_of_minutes_or_the_word_auto_and_nothing_else(tpl):
    """R287 (owner, 30 Nov): the apps send `target_minutes: "auto"` for the Auto length (R283), and the request model, which API Gateway checks before the launcher runs, knew
    only a number: every Auto request, and every quote for one, was answered 400 'Invalid request body'. Read from the BUILT template, the model lets exactly two shapes through."""
    models = [v["Properties"]["Schema"] for v in res(tpl["on"], "AWS::ApiGateway::Model").values() if "target_minutes" in json.dumps(v["Properties"].get("Schema", {}))]
    assert models
    for schema in models:
        shapes = schema["properties"]["target_minutes"]["oneOf"]
        assert {"type": "number", "minimum": 0.25, "maximum": 12} in shapes
        assert {"type": "string", "enum": ["auto"]} in shapes
        assert len(shapes) == 2


def test_the_launcher_may_update_an_item_of_the_media_table_and_nothing_more_than_that(tpl):
    """R292: the launcher restarts the clock of a phone video it uses again and, under lazy analysis, notes a long video's verdict on its item. Both are UpdateItem on the media table,
    which it could only read: the first stopped every Create with a phone video (500), the second was skipped in silence. It gets UpdateItem and no put, delete or batch write."""
    t = tpl["on"]
    st = statements(t, fn_by_name(t, "VideoGenerationSFLauncher"))
    table = [k for k, v in res(t, "AWS::DynamoDB::Table").items() if "MediaTable" in k or "Media" in k and "Table" in k]
    assert table
    on_media = [s for s in st if any(k in flat(s.get("Resource")) for k in table) and any(a.startswith("dynamodb:") for a in acts(s))]
    writes = {a for s in on_media for a in acts(s) if a in ("dynamodb:UpdateItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:BatchWriteItem")}
    assert writes == {"dynamodb:UpdateItem"}
