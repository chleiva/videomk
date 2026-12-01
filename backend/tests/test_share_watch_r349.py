"""R349: the public side of a share link (lambdas/share/share_watch.py) and the IAM audit of the share stack. USD 0: moto and the synthesized template.

  1. a live link: page 200, stream 302 to a one-minute inline address, JSON; no file address on the page; every answer `no-store` and noindex;
  2. a link that is off / unknown / malformed / expired / whose video is gone or changed: 404, the SAME body for all of them, nothing read for a malformed token;
  3. a revoke is seen by the very next request (the page, the stream and the JSON);
  4. no full token in the logs;
  5. the stack: the CDN never caches pages, the stills are cached 60 s at most, only the watch routes are public;
  6. the IAM audit (the pattern of test_r346_brief_grants / test_r339_director_fixes): every AWS call a share function makes is granted, nothing broader is, every env var it reads is set.
"""
import ast
import json
import logging
import os
import re
from urllib.parse import parse_qs, urlparse

import boto3
import pytest

from share import share_api, share_links, share_page, share_watch
from tests.test_share import ASSETS, HOST, OTHER, USER, VID, aws, call, keys, make, record  # noqa: F401  (fixtures and helpers)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SHARE_DIR = os.path.join(ROOT, "lambdas", "share")


def get(path, headers=None, method="GET"):
    return share_watch.handler({"rawPath": path, "headers": headers or {}, "requestContext": {"http": {"method": method}}})


def all_headers_ok(r):
    h = r["headers"]
    assert "no-store" in h["Cache-Control"] and h["X-Robots-Tag"].startswith("noindex") and h["Referrer-Policy"] == "no-referrer"


# ------------------------------------------------------------------------------------------------ a live link
def test_the_page_of_a_live_link(aws):
    tok = make()["token"]
    r = get(f"/{tok}")
    assert r["statusCode"] == 200 and r["headers"]["Content-Type"].startswith("text/html")
    all_headers_ok(r)
    h = r["body"]
    assert f'src="/{tok}/stream"' in h and 'controlsList="nodownload noplaybackrate"' in h and h.count("<script") == 1
    assert ".mp4" not in h and "X-Amz" not in h and "amazonaws" not in h                # no file address of any kind on the page
    assert USER not in h and VID not in h and not re.search(r"[\w.]+@[\w.]+\.\w+", h)       # nothing personal
    assert html_has(h, "My &lt;b&gt;video&lt;/b&gt;") and "A short story." in h
    assert f"https://{HOST}/{tok}/og.jpg" in h and 'content="noindex, nofollow, noarchive, noimageindex"' in h


def html_has(h, text):
    return text in h


def test_the_stream_is_a_redirect_to_a_one_minute_inline_address(aws):
    tok = make()["token"]
    r = get(f"/{tok}/stream")
    assert r["statusCode"] == 302 and r["body"] == ""
    all_headers_ok(r)
    u = urlparse(r["headers"]["Location"])
    q = parse_qs(u.query)
    assert u.hostname.startswith(ASSETS) and f"/videos/{USER}/{VID}/final.mp4" == u.path
    assert q["X-Amz-Expires"] == ["60"] and q["response-content-disposition"] == ["inline"] and q["response-cache-control"] == ["no-store"]   # never `attachment`, never cached
    assert "attachment" not in r["headers"]["Location"]


def test_the_json_route_gives_the_same_short_lived_address(aws):
    tok = make()["token"]
    r = get(f"/{tok}/url")
    b = json.loads(r["body"])
    assert r["statusCode"] == 200 and b["expires_in"] == 60 and "X-Amz-Expires=60" in b["stream_url"] and b["aspect"] == "9:16" and set(b) == {"stream_url", "expires_in", "title", "aspect"}
    all_headers_ok(r)


def test_a_page_load_of_the_stream_address_is_refused_as_a_courtesy(aws):
    tok = make()["token"]
    for dest in ("document", "iframe", "embed", "object", "frame"):
        assert get(f"/{tok}/stream", {"sec-fetch-dest": dest})["statusCode"] == 404
    for dest in ("video", "", "empty"):
        assert get(f"/{tok}/stream", {"sec-fetch-dest": dest})["statusCode"] == 302


def test_head_is_answered_and_other_methods_are_not(aws):
    tok = make()["token"]
    assert get(f"/{tok}", method="HEAD")["statusCode"] == 200
    for m in ("POST", "PUT", "DELETE"):
        r = get(f"/{tok}", method=m)
        assert r["statusCode"] == 404 and "turned off" in r["body"]


def test_the_free_plan_watermark_is_in_the_file_the_page_streams(aws):
    """The watermark is burned into the delivered MP4 (docs/WATERMARK.md): the share streams that same object, never a re-export without it."""
    tok = make()["token"]
    loc = get(f"/{tok}/stream")["headers"]["Location"]
    assert urlparse(loc).path.endswith("/final.mp4")                                       # the row's own video_uri


# ------------------------------------------------------------------------------------------------ a link that is not live
def _off_bodies(tok):
    return [get(f"/{tok}"), get(f"/{tok}/stream"), get(f"/{tok}/url")]


def test_a_revoked_link_answers_404_everywhere_at_once(aws):
    tok = make()["token"]
    assert get(f"/{tok}/stream")["statusCode"] == 302
    assert call("DELETE") == (200, {"shared": False, "was_shared": True})
    page, stream, url = _off_bodies(tok)                                                    # the very next request: no cache, no delay in our code
    assert (page["statusCode"], stream["statusCode"], url["statusCode"]) == (404, 404, 404)
    assert "turned off" in page["body"] and "<video" not in page["body"] and "og:image" not in page["body"] and "My" not in page["body"]
    assert stream["body"] == "" and "Location" not in stream["headers"] and json.loads(url["body"]) == {"code": "not_found"}
    for r in (page, stream, url):
        all_headers_ok(r)


def test_unknown_malformed_revoked_and_expired_look_the_same(aws):
    tok = make()["token"]
    call("DELETE")
    unknown = share_page.new_token()
    expired = make()["token"]
    boto3.resource("dynamodb").Table("links").update_item(Key={"token": expired}, UpdateExpression="SET expires_at = :e", ExpressionAttributeValues={":e": 1})
    bodies = {get(f"/{t}")["body"] for t in (tok, unknown, expired)}
    assert len(bodies) == 1                                                                 # byte for byte: the page never says which one it was (404, not 403)
    for t in (tok, unknown, expired, "short", "a" * 23, "../" + "a" * 19):
        assert get(f"/{t}")["statusCode"] == 404 and get(f"/{t}/url")["statusCode"] == 404 and get(f"/{t}/stream")["statusCode"] == 404
    assert get("/")["statusCode"] == 404 and get("/x/y/z")["statusCode"] == 404 and get(f"/{unknown}/video.mp4")["statusCode"] == 404 and get(f"/{unknown}/index.html")["statusCode"] == 404


def test_a_malformed_token_touches_no_table(aws, monkeypatch):
    class Boom:
        def Table(self, *_):
            raise AssertionError("the table must not be read for a token that cannot exist")
    for bad in ("short", "a" * 23, "bad token with spaces!!", "%2e%2e%2f"):
        assert share_watch.handler({"rawPath": f"/{bad}", "headers": {}, "requestContext": {"http": {"method": "GET"}}}, ddb=Boom())["statusCode"] == 404


def test_the_off_page_is_in_spanish_for_a_spanish_browser(aws):
    r = share_watch.handler({"rawPath": f"/{share_page.new_token()}", "headers": {"accept-language": "es-AR,es;q=0.9"}, "requestContext": {"http": {"method": "GET"}}})
    assert r["statusCode"] == 404 and 'lang="es"' in r["body"] and "Este enlace se desactiv" in r["body"]


@pytest.mark.parametrize("change", ["deleted", "other_owner", "token_replaced", "not_complete", "foreign_file"])
def test_a_link_whose_video_changed_is_dead(aws, change):
    s3, t = aws
    tok = make()["token"]
    if change == "deleted":
        t.delete_item(Key={"video_id": VID})
    elif change == "other_owner":
        t.update_item(Key={"video_id": VID}, UpdateExpression="SET user_id = :u", ExpressionAttributeValues={":u": OTHER})
    elif change == "token_replaced":
        t.update_item(Key={"video_id": VID}, UpdateExpression="SET share_token = :u", ExpressionAttributeValues={":u": share_page.new_token()})
    elif change == "not_complete":
        t.update_item(Key={"video_id": VID}, UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "FAILED"})
    else:
        t.update_item(Key={"video_id": VID}, UpdateExpression="SET video_uri = :u", ExpressionAttributeValues={":u": f"s3://{ASSETS}/videos/someone-else/secret.mp4"})
    assert get(f"/{tok}/stream")["statusCode"] == 404 and get(f"/{tok}/url")["statusCode"] == 404
    if change != "foreign_file":
        assert get(f"/{tok}")["statusCode"] == 404


def test_a_failure_never_opens_a_link_and_leaks_nothing(aws):
    class Boom:
        def Table(self, *_):
            raise RuntimeError("dynamo is down: secret detail")
    tok = make()["token"]
    for p in (f"/{tok}", f"/{tok}/stream", f"/{tok}/url"):
        r = share_watch.handler({"rawPath": p, "headers": {}, "requestContext": {"http": {"method": "GET"}}}, ddb=Boom())
        assert r["statusCode"] == 503 and "secret" not in r["body"] and "Location" not in r["headers"]


def test_the_owner_may_make_a_new_link_and_the_old_one_stays_dead(aws):
    old = make()["token"]
    call("DELETE")
    new = make()["token"]
    assert get(f"/{old}")["statusCode"] == 404 and get(f"/{new}")["statusCode"] == 200


def test_no_full_token_in_the_logs(aws, caplog):
    tok = make()["token"]
    call("DELETE")
    with caplog.at_level(logging.INFO):                                                     # Lambda's own level; botocore's DEBUG chatter is not ours
        _off_bodies(tok)
        share_watch.handler({"rawPath": f"/{tok}", "headers": {}, "requestContext": {"http": {"method": "GET"}}}, ddb=type("B", (), {"Table": lambda *_: (_ for _ in ()).throw(RuntimeError("x"))})())
    assert caplog.text and tok not in caplog.text and tok[:6] in caplog.text
    src = open(os.path.join(SHARE_DIR, "share_watch.py"), encoding="utf-8").read() + open(os.path.join(SHARE_DIR, "share_api.py"), encoding="utf-8").read()
    assert not re.search(r"logger\.\w+\([^)]*\btoken\b(?!\])", src.replace("share_links.short(token)", "SHORT"))   # a logger call never takes the bare token


# ------------------------------------------------------------------------------------------------ the stack: caching and public routes
@pytest.fixture(scope="module")
def template(tmp_path_factory):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    from share_stack import ShareStack
    d = tmp_path_factory.mktemp("share")
    app = cdk.App(outdir=str(d / "out"))
    st = ShareStack(app, "videomk-qa-share", stage="qa", videos_table_name="vt", assets_bucket="videomk-qa-123456789012", user_pool_id="eu-west-1_abc", client_ids=["c1"], bundle_dir=str(d / "b"),
                    feedback_table_name="FeedbackTbl", env=cdk.Environment(account="123456789012", region="eu-west-1"))
    return Template.from_stack(st).to_json()


def _of(t, typ):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == typ}


def test_the_cdn_never_caches_pages_and_caches_stills_at_most_a_minute(template):
    (dist,) = _of(template, "AWS::CloudFront::Distribution").values()
    cfg = dist["Properties"]["DistributionConfig"]
    assert cfg["DefaultCacheBehavior"]["CachePolicyId"] == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"   # AWS managed CachingDisabled: pages, /stream and /url go to the function every time
    pols = {k: v["Properties"]["CachePolicyConfig"] for k, v in _of(template, "AWS::CloudFront::CachePolicy").items()}
    (still,) = [p for p in pols.values() if p["MaxTTL"] <= 60]
    assert still["MaxTTL"] == 60 and still["DefaultTTL"] == 60
    for b in cfg["CacheBehaviors"]:
        if b["PathPattern"] in ("*/og.jpg", "*/poster.jpg"):
            assert b["CachePolicyId"] != "658327ea-f89d-4fab-a63d-7e88639e58f6"          # not CachingOptimized (a day)
    assert any("X-Share-Host" in json.dumps(v) for v in _of(template, "AWS::CloudFront::OriginRequestPolicy").values())


def test_the_pages_policy_allows_the_one_media_host_and_no_script(template):
    csp = json.dumps(_of(template, "AWS::CloudFront::ResponseHeadersPolicy"))
    assert "media-src 'self' https://videomk-qa-123456789012.s3.eu-west-1.amazonaws.com" in csp and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert f"script-src '{share_page.PLAYER_JS_HASH}';" in csp and "script-src 'unsafe" not in csp and "unsafe-eval" not in csp      # the page's one script by its hash, no other script may run
    assert "noindex, nofollow, noarchive" in csp


def test_the_watch_api_has_its_own_throttle_and_the_function_a_concurrency_ceiling(template):
    stages = [s["Properties"] for s in _of(template, "AWS::ApiGatewayV2::Stage").values()]
    assert any(s.get("DefaultRouteSettings", {}).get("ThrottlingRateLimit") == 100 for s in stages)
    fn = _fn(template, "videomk-qa-share-watch")
    assert fn["Properties"]["ReservedConcurrentExecutions"] == 50


# ------------------------------------------------------------------------------------------------ the IAM audit
def _fn(t, name):
    return next(v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name)


def _env(t, name):
    return _fn(t, name)["Properties"].get("Environment", {}).get("Variables", {})


def _stmts(t, name):
    role = _fn(t, name)["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for p in (v for v in t["Resources"].values() if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"].get("Roles", [])):
        for s in p["Properties"]["PolicyDocument"]["Statement"]:
            out.append({"actions": [s["Action"]] if isinstance(s["Action"], str) else list(s["Action"]), "resource": json.dumps(s["Resource"], sort_keys=True), "effect": s["Effect"]})
    return out


def _can(stmts, action, part):
    return any(s["effect"] == "Allow" and (action in s["actions"] or action.split(":")[0] + ":*" in s["actions"]) and part in s["resource"] for s in stmts)


def _env_names(path):
    tree = ast.parse(open(os.path.join(SHARE_DIR, path), encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{3,}", n.args[0].value):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            if name in ("getenv", "_env") or (name == "get" and isinstance(f.value, ast.Attribute) and f.value.attr == "environ"):
                out.add(n.args[0].value)
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute) and n.value.attr == "environ" and isinstance(n.slice, ast.Constant):
            out.add(n.slice.value)
    return out


RAW = {"get_item", "put_item", "update_item", "delete_item", "query", "scan", "batch_get_item", "get_object", "put_object", "head_object", "copy_object", "delete_objects", "delete_object",
       "create_invalidation", "generate_presigned_url", "list_objects_v2"}
# the IAM action each call needs and the resource it must be granted on (a part of the rendered resource)
NEEDS = {"get_item": "dynamodb:GetItem", "put_item": "dynamodb:PutItem", "update_item": "dynamodb:UpdateItem", "copy_object": "s3:PutObject", "delete_objects": "s3:DeleteObject",
         "create_invalidation": "cloudfront:CreateInvalidation", "generate_presigned_url": "s3:GetObject"}
# the files each function runs and, for a shared helper module, only the functions it uses (the watch function READS the link record; creating and revoking is the owner's function)
FUNCTIONS = {"videomk-qa-share-watch": [("share_watch.py", None), ("share_links.py", {"get", "table", "is_active"}), ("share_page.py", None)],
             "videomk-qa-share": [("share_api.py", None), ("share_links.py", None), ("share_page.py", None)],
             "videomk-qa-share-report": [("share_report.py", {"share_exists", "set_clients", "_resource", "_s3c"}), ("share_links.py", {"get", "table", "is_active"})]}


def _calls(files):
    out = set()
    for p, only in files:
        tree = ast.parse(open(os.path.join(SHARE_DIR, p), encoding="utf-8").read())
        scopes = [tree] if only is None else [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in only]
        for scope in scopes:
            for c in ast.walk(scope):
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr in RAW:
                    out.add(c.func.attr)
    return out


@pytest.mark.parametrize("name", list(FUNCTIONS))
def test_every_aws_call_is_granted_and_every_env_var_is_set(template, name):
    paths = FUNCTIONS[name]
    st, env = _stmts(template, name), _env(template, name)
    calls = _calls(paths)
    unknown = calls - set(NEEDS) - {"head_object", "list_objects_v2", "get_object", "put_object", "delete_item", "query", "scan", "batch_get_item", "delete_object"}
    assert not unknown
    forbidden = calls & {"head_object", "list_objects_v2", "get_object", "put_object", "delete_item", "query", "scan", "batch_get_item", "delete_object"}
    assert not forbidden, f"{name} calls {forbidden}: grant it deliberately in the stack and add it to NEEDS"
    missing = [(c, NEEDS[c]) for c in calls if not _can(st, NEEDS[c], "")]
    assert not missing, f"{name} makes calls its role cannot: {missing}"
    reads = set().union(*[_env_names(p) for p, _only in paths])
    # optional reads (read with a default, off by default): DISTRIBUTION_ID, REPORT_ENABLED are checked below
    required = reads - {"DISTRIBUTION_ID", "REPORT_ENABLED"}
    gaps = sorted(k for k in required if k not in env)
    assert not gaps, f"{name} reads {gaps} but the stack does not set them (the live runs of R339/R346 found exactly this)"
    assert not any(a.endswith(":*") or a == "*" for s in st for a in s["actions"])       # no wildcard action anywhere


def test_the_watch_role_can_only_read_and_only_these_things(template):
    st = _stmts(template, "videomk-qa-share-watch")
    actions = {a for s in st for a in s["actions"] if not a.startswith("logs:") and not a.startswith("xray:")}
    assert actions == {"dynamodb:GetItem", "s3:GetObject"}, actions                       # the public function cannot write, delete, list or invalidate anything
    ddb = [s for s in st if "dynamodb:GetItem" in s["actions"]]
    assert len(ddb) == 1 and "table/vt" in ddb[0]["resource"] and "LinksTable" in ddb[0]["resource"]
    s3 = [s for s in st if "s3:GetObject" in s["actions"]]
    assert len(s3) == 1 and "videomk-qa-123456789012/videos/*" in s3[0]["resource"] and "ShareBucket" not in s3[0]["resource"]


def test_the_owner_role_is_scoped_to_its_own_resources(template):
    st = _stmts(template, "videomk-qa-share")
    assert _can(st, "dynamodb:PutItem", "LinksTable") and not _can(st, "dynamodb:PutItem", "table/vt")        # it creates link records, never video rows
    assert not _can(st, "dynamodb:DeleteItem", "") and not _can(st, "dynamodb:Query", "") and not _can(st, "dynamodb:Scan", "")
    assert _can(st, "s3:GetObject", "videomk-qa-123456789012/videos/*") and not _can(st, "s3:PutObject", "videomk-qa-123456789012")
    assert _can(st, "cloudfront:CreateInvalidation", "distribution/")
    e = _env(template, "videomk-qa-share")
    assert e["LINKS_TABLE"] and e["SHARE_BUCKET"] and e["ASSETS_BUCKET"] == "videomk-qa-123456789012" and e["VIDEOS_TABLE"] == "vt" and e["DISTRIBUTION_ID"] and e["SHARE_HOST"]


def test_the_report_role_reads_links_and_writes_only_feedback(template):
    st = _stmts(template, "videomk-qa-share-report")
    assert _can(st, "dynamodb:GetItem", "LinksTable") and not _can(st, "dynamodb:PutItem", "LinksTable") and not _can(st, "s3:GetObject", "")
    assert _env(template, "videomk-qa-share-report")["LINKS_TABLE"]


def test_the_watch_function_has_its_report_flag_only_with_the_report_route(template):
    assert _env(template, "videomk-qa-share-watch")["REPORT_ENABLED"] == "1"


def test_the_share_host_header_is_taken_only_when_no_host_is_configured(monkeypatch):
    monkeypatch.setenv("SHARE_HOST", "")
    assert share_watch._host({"headers": {"x-share-host": "d111.cloudfront.net"}}) == "d111.cloudfront.net"
    assert share_watch._host({"headers": {"x-share-host": "evil.com/\"><script>"}}) == "videomk.com"
    monkeypatch.setenv("SHARE_HOST", "share.videomk.com")
    assert share_watch._host({"headers": {"x-share-host": "attacker.example"}}) == "share.videomk.com"
