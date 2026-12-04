"""Report a video (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): the signed-in route (kind content_report on the existing feedback route), the public share-page route (form, limits, trap field,
size, no stored address), the daily email that lists reports first, and the stack that carries the public route. Fake AWS; nothing is paid."""
import base64
import json
import os
import re
import sys
from urllib.parse import urlencode

import boto3
import pytest
from moto import mock_aws

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import feedback_api  # noqa: E402
import feedback_digest as dg  # noqa: E402
from common import feedback  # noqa: E402
from share import share_api, share_page, share_report as sr  # noqa: E402
from tests.test_feedback import OTHER, USER, call, world  # noqa: E402,F401  (fixture)

VID = "20261130T101010-abcd1234"


def rep(**kw):
    return {"kind": "content_report", "video_id": VID, "reason": "misleading", "app": "ios", "version": "1.0", "locale": "en", **kw}


# ======================================================================== signed in
def test_a_report_is_stored_with_the_video_and_the_reason_and_text_is_optional(world):
    r = call(rep())
    assert r["statusCode"] == 202
    (it,) = world.table.scan()["Items"]
    assert it["kind"] == "content_report" and it["video_id"] == VID and it["reason"] == "misleading" and it["text"] == "" and it["context"] == "video_report"
    assert it["userId"] == USER and it["status"] == "new" and it["pending"] == "1" and it["app"] == "ios"


def test_a_report_with_text_and_context(world):
    assert call(rep(text="  The facts in the second scene are wrong.  ", context="video_menu"))["statusCode"] == 202
    (it,) = world.table.scan()["Items"]
    assert it["text"] == "The facts in the second scene are wrong." and it["context"] == "video_menu"


@pytest.mark.parametrize("body", [rep(video_id=None), rep(video_id="short"), rep(video_id="a/b" + "c" * 8), rep(video_id="x" * 81), rep(video_id=5), rep(reason="nope"), rep(reason=None), rep(text="x" * 1001), rep(text=5),
                                  {k: v for k, v in rep().items() if k != "video_id"}, {k: v for k, v in rep().items() if k != "reason"}])
def test_bad_reports_are_400_and_nothing_stored(world, body):
    assert call(body)["statusCode"] == 400
    assert world.table.scan()["Items"] == []


def test_other_kinds_are_unchanged_and_never_keep_report_fields(world):
    assert call({"text": "ab", "kind": "idea", "app": "ios"})["statusCode"] == 400   # still 3 characters at least
    assert call({"text": "Please add dark mode", "kind": "idea", "app": "ios", "video_id": VID, "reason": "harmful"})["statusCode"] == 202
    (it,) = world.table.scan()["Items"]
    assert "video_id" not in it and "reason" not in it


def test_a_report_uses_the_same_rate_limit_as_feedback(world):
    for _ in range(10):
        assert call(rep())["statusCode"] == 202
    assert call(rep())["statusCode"] == 429 and call(rep(), user=OTHER)["statusCode"] == 202


def test_a_report_needs_the_signed_in_account(world):
    assert call(rep(), path_user=OTHER)["statusCode"] == 403
    assert feedback_api.handler({"body": json.dumps(rep()), "pathParameters": {"user_id": USER}, "requestContext": {}}, None)["statusCode"] == 401


def test_the_text_of_a_report_is_never_logged(world, caplog):
    import logging
    caplog.set_level(logging.INFO)
    call(rep(text="PRIVATE-DETAIL-777"))
    assert "PRIVATE-DETAIL" not in caplog.text


# ======================================================================== the daily email
def test_the_email_lists_reports_first_with_the_video_and_the_reason(world):
    call({"text": "Please add dark mode", "kind": "idea", "app": "ios"})
    call(rep(text="Looks wrong"))
    call(rep(reason="privacy"))
    mail = dg.build(dg.pending(world.table))
    body = mail["body"]
    assert body.index("=== content_report (2) ===") < body.index("=== idea (1) ===")
    assert f"REPORT of video {VID} (reason: misleading)" in body and "(reason: privacy)" in body and "(no text)" in body and "Looks wrong" in body
    assert mail["subject"] == "VideoMK feedback: 3 new"


# ======================================================================== the public route
TOKEN = share_page.new_token()
IP = "203.0.113.9"


@pytest.fixture
def pub(monkeypatch, world):
    ddb = world.ddb
    ddb.create_table(TableName="Limits", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket="share-b", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    ddb.create_table(TableName="Links", KeySchema=[{"AttributeName": "token", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "token", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    ddb.Table("Links").put_item(Item={"token": TOKEN, "video_id": "v1", "user_id": "u1", "created_at": 1, "revoked": False})   # R349: a share is live while its link record is
    monkeypatch.setenv("LINKS_TABLE", "Links")
    monkeypatch.setenv("LIMITS_TABLE", "Limits")
    monkeypatch.setenv("SHARE_BUCKET", "share-b")
    sr.set_clients(ddb, s3)
    world.s3 = s3
    yield world
    sr.set_clients(None, None)


def post(fields=None, ip=IP, raw=None, b64=True, **over):
    f = {"t": TOKEN, "reason": "harmful", "text": "Contains something awful", "l": "en", **(fields or {}), **over}
    body = raw if raw is not None else urlencode(f)
    ev = {"requestContext": {"http": {"method": "POST", "sourceIp": "10.0.0.1"}}, "headers": {"cloudfront-viewer-address": f"{ip}:4433", "content-type": "application/x-www-form-urlencoded"},
          "body": base64.b64encode(body.encode()).decode() if b64 else body, "isBase64Encoded": b64}
    return sr.handler(ev, None)


def get(t=TOKEN, l="en"):
    return sr.handler({"requestContext": {"http": {"method": "GET"}}, "headers": {}, "queryStringParameters": {"t": t, "l": l} if t is not None else {}}, None)


def stored(world):
    return world.table.scan()["Items"]


def test_the_form_is_plain_html_with_a_strict_policy_and_the_reasons(pub):
    r = get()
    assert r["statusCode"] == 200 and r["headers"]["Cache-Control"] == "no-store" and "form-action 'self'" in r["headers"]["Content-Security-Policy"] and "script" not in r["headers"]["Content-Security-Policy"]
    h = r["body"]
    assert "<script" not in h and 'action="/report"' in h and 'name="t" value="' + TOKEN in h and 'name="website"' in h
    assert [m for m in re.findall(r'name="reason" value="(\w+)"', h)] == ["harmful", "misleading", "privacy", "other"]
    assert "2 working days" in h and "Report this video" in h


def test_the_form_in_spanish_and_for_a_share_that_is_gone(pub):
    assert "Denunciar este video" in get(l="es")["body"] and 'lang="es"' in get(l="es")["body"]
    assert get(l="fr")["statusCode"] == 200 and 'lang="en"' in get(l="fr")["body"]   # English where there is no translation
    for t in (share_page.new_token(), "bad", None):
        assert get(t=t)["statusCode"] == 404


def test_a_valid_report_is_stored_like_feedback_and_thanked(pub):
    r = post()
    assert r["statusCode"] == 200 and "2 working days" in r["body"] and "Thank you" in r["body"]
    (it,) = stored(pub)
    assert it["kind"] == "content_report" and it["video_id"] == f"share:{TOKEN}" and it["share_token"] == TOKEN and it["reason"] == "harmful" and it["text"] == "Contains something awful"
    assert it["app"] == "share" and it["context"] == "share_page" and it["status"] == "new" and it["pending"] == "1" and it["userId"] == "anonymous" and it["locale"] == "en"
    assert not any(IP in str(v) for v in it.values())   # no address in the report
    assert len(it["feedbackId"]) == 26


def test_the_stored_row_has_the_shape_of_the_apps_feedback(pub):
    post()
    call(rep())
    public, signed = sorted(stored(pub), key=lambda i: i["userId"] != "anonymous")
    assert set(signed) - {"source"} <= set(public) | {"source"} and set(public) - set(signed) <= {"share_token", "source"}
    # R353 (ecd39dfc, GDPR; docs/gdpr/03_RETENTION_SCHEDULE.md row 20): every row of the feedback table ends 24 months after it was written. The app's feedback got its `ttl` then; the public
    # report did not (this test caught it on 4 Dec 2026: the two shapes no longer matched). Both carry it now, the same number of days.
    import time
    assert sr.RETENTION_DAYS == feedback.RETENTION_DAYS == 730
    for row in (public, signed):
        assert abs(int(row["ttl"]) - (int(time.time()) + 730 * 86400)) < 120
    assert dg.build([public, signed])["body"].count("REPORT of video") == 2


def test_no_address_is_stored_anywhere_only_a_salted_hash_with_a_day_to_live(pub):
    post()
    items = pub.ddb.Table("Limits").scan()["Items"]
    assert items and all("ttl" in i for i in items)
    flat = json.dumps(items, default=str) + json.dumps(stored(pub), default=str)
    assert IP not in flat and "203.0.113" not in flat
    keys = {i["pk"].split(":")[0] for i in items}
    assert keys == {"salt", "ip", "share", "all"}


@pytest.mark.parametrize("fields", [{"reason": "nope"}, {"reason": ""}, {"t": "short"}, {"t": "../../etc/passwd" + "a" * 6}])
def test_bad_input_is_refused_and_stores_nothing(pub, fields):
    r = post(fields)
    assert r["statusCode"] in (200, 400, 404) and stored(pub) == []
    assert r["statusCode"] != 200 or "Please choose" in r["body"]


def test_a_missing_reason_shows_the_form_again_with_a_message(pub):
    r = post(raw=urlencode({"t": TOKEN, "l": "en", "text": "x"}))
    assert r["statusCode"] == 200 and 'role="alert"' in r["body"] and "Please choose" in r["body"] and stored(pub) == []


def test_the_text_limit_and_the_body_limit(pub):
    assert post(text="x" * 1000)["statusCode"] == 200 and len(stored(pub)) == 1
    r = post(text="x" * 1001)
    assert 'role="alert"' in r["body"] and len(stored(pub)) == 1
    big = post(raw=urlencode({"t": TOKEN, "reason": "harmful", "text": "x" * 9000}))
    assert big["statusCode"] == 400 and len(stored(pub)) == 1


def test_the_trap_field_is_answered_like_a_success_and_stores_nothing(pub):
    r = post(website="http://spam.example")
    assert r["statusCode"] == 200 and "Thank you" in r["body"] and stored(pub) == [] and pub.ddb.Table("Limits").scan()["Items"] == []


def test_a_share_that_is_not_live_gets_nothing_stored(pub):
    pub.ddb.Table("Links").update_item(Key={"token": TOKEN}, UpdateExpression="SET revoked = :r", ExpressionAttributeValues={":r": True})
    r = post()
    assert r["statusCode"] == 404 and "no longer shared" in r["body"] and stored(pub) == []


def test_per_viewer_limits_five_an_hour_then_429_and_another_viewer_is_fine(pub):
    for _ in range(5):
        assert post()["statusCode"] == 200
    r = post()
    assert r["statusCode"] == 429 and "Too many" in r["body"] and len(stored(pub)) == 5
    assert post(ip="198.51.100.4")["statusCode"] == 200
    assert post(ip="2001:db8:1:2:aaaa::1")["statusCode"] == 200 and post(ip="2001:db8:1:2:bbbb::9")["statusCode"] == 200   # an IPv6 viewer counts by its /64


def test_per_share_and_global_limits(pub, monkeypatch):
    monkeypatch.setitem(sr.LIMITS, "ip_hour", 1000)
    monkeypatch.setitem(sr.LIMITS, "ip_day", 1000)
    monkeypatch.setitem(sr.LIMITS, "share_day", 3)
    for i in range(3):
        assert post(ip=f"198.51.100.{i + 1}")["statusCode"] == 200
    assert post(ip="198.51.100.77")["statusCode"] == 429
    monkeypatch.setitem(sr.LIMITS, "share_day", 1000)
    monkeypatch.setitem(sr.LIMITS, "all_day", 4)
    assert post(ip="198.51.100.80")["statusCode"] == 200 and post(ip="198.51.100.81")["statusCode"] == 429
    assert len(stored(pub)) == 4


def test_a_refused_report_gives_back_the_counters_it_took(pub, monkeypatch):
    monkeypatch.setitem(sr.LIMITS, "all_day", 1)
    assert post()["statusCode"] == 200 and post()["statusCode"] == 429
    counts = {i["pk"].split(":")[0]: int(i["count"]) for i in pub.ddb.Table("Limits").scan()["Items"] if not i["pk"].startswith("salt")}
    assert counts["all"] == 1 and counts["share"] == 1 and counts["ip"] == 1   # the refused one is not counted against the viewer or the share


def test_the_viewer_address_comes_from_cloudfront_not_from_what_the_viewer_sends():
    ev = {"headers": {"CloudFront-Viewer-Address": "198.51.100.4:51000", "X-Forwarded-For": "1.1.1.1, 2.2.2.2"}, "requestContext": {"http": {"sourceIp": "10.9.9.9"}}}
    assert sr.viewer_ip(ev) == "198.51.100.4"
    assert sr.viewer_ip({"headers": {"CloudFront-Viewer-Address": "[2001:db8:1:2:3:4:5:6]:443"}}) == "2001:db8:1:2"
    assert sr.viewer_ip({"headers": {}, "requestContext": {"http": {"sourceIp": "10.9.9.9"}}}) == "10.9.9.9" and sr.viewer_ip({}) == "unknown"


def test_plain_text_bodies_and_other_methods(pub):
    assert post(b64=False)["statusCode"] == 200
    r = sr.handler({"requestContext": {"http": {"method": "DELETE"}}}, None)
    assert r["statusCode"] == 405


def test_the_text_of_a_public_report_is_never_logged(pub, caplog):
    import logging
    caplog.set_level(logging.INFO)
    post(text="PRIVATE-DETAIL-777")
    assert "PRIVATE-DETAIL" not in caplog.text and "SHARE_REPORT_STORED" in caplog.text and IP not in caplog.text and TOKEN not in caplog.text


def test_everything_that_came_from_a_person_is_escaped(pub):
    assert "<script" not in get(l='"><script>alert(1)</script>')["body"]
    assert TOKEN in get()["body"] and "&lt;" not in get()["body"]
    # a hostile token never reaches the page: it must be 22 URL-safe characters
    assert get(t='"><script>alert(1)</script>aaaa')["statusCode"] == 404


# ======================================================================== the page link and the stack
def page(**kw):
    return share_page.render(host="share.example.com", token=TOKEN, title="How coffee is made", description="Beans.", **kw)


def test_the_page_has_the_report_link_only_when_the_route_exists():
    assert "/report?t=" not in page()
    h = page(report_link=True, language="es")
    assert f'href="/report?t={TOKEN}&amp;l=es"' in h and "Denunciar este video" in h
    assert 'Report this video</a>' in page(report_link=True, language="fr") and "l=en" in page(report_link=True, language="fr")
    assert h.count("<script") == 1 and share_page.PLAYER_JS in h   # R349: the watch page's one allowed script (stream refresher)


def test_stack_with_the_report_route(tmp_path):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    from share_stack import ShareStack
    app = cdk.App(outdir=str(tmp_path / "out"))
    st = ShareStack(app, "videomk-qa-share", stage="qa", videos_table_name="vt", assets_bucket="videomk-qa-123456789012", user_pool_id="eu-west-1_abc", client_ids=["c1"], bundle_dir=str(tmp_path / "b"),
                    feedback_table_name="FeedbackTbl", env=cdk.Environment(account="123456789012", region="eu-west-1"))
    t = Template.from_stack(st).to_json()
    res = t["Resources"]
    of = lambda typ: [v for v in res.values() if v["Type"] == typ]   # noqa: E731
    assert len(res) < 80
    routes = [r["Properties"] for r in of("AWS::ApiGatewayV2::Route")]
    public = [r for r in routes if r["AuthorizationType"] == "NONE"]
    assert {r["RouteKey"] for r in public} == {"GET /report", "POST /report"} | {f"{m} /{{token}}{x}" for m in ("GET", "HEAD") for x in ("", "/stream", "/url")}   # the report route and the watch routes (R349): the ONLY unauthenticated routes
    assert len([r for r in routes if r["AuthorizationType"] == "JWT"]) == 3
    (dist,) = of("AWS::CloudFront::Distribution")
    behaviors = dist["Properties"]["DistributionConfig"]["CacheBehaviors"]
    (rb,) = [b for b in behaviors if b["PathPattern"] == "/report"]
    assert rb["ViewerProtocolPolicy"] == "https-only" and sorted(rb["AllowedMethods"]) == ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"] and "FunctionAssociations" not in rb
    assert dist["Properties"]["DistributionConfig"]["DefaultCacheBehavior"]["AllowedMethods"] == ["GET", "HEAD"]   # the pages stay read only
    stages = [s["Properties"] for s in of("AWS::ApiGatewayV2::Stage")]
    assert any(s.get("DefaultRouteSettings", {}).get("ThrottlingRateLimit") == 5 for s in stages)   # the platform's own ceiling in front of the counters
    (fn,) = [v for v in of("AWS::Lambda::Function") if v["Properties"].get("Handler") == "share_report.handler"]
    assert fn["Properties"]["ReservedConcurrentExecutions"] == 5 and fn["Properties"]["Environment"]["Variables"]["FEEDBACK_TABLE"] == "FeedbackTbl"
    tables = of("AWS::DynamoDB::Table")
    assert len(tables) == 2 and all(t_["Properties"]["TimeToLiveSpecification"]["Enabled"] is True for t_ in tables)   # the report counters and the links table (R349)
    pol = json.dumps(of("AWS::IAM::Policy"))
    assert "table/FeedbackTbl" in pol and '"dynamodb:PutItem"' in pol and "AWS::DynamoDB::Table" not in pol and "dynamodb:GetItem" in pol
    assert os.path.exists(tmp_path / "b" / "share_report.py")
    share_env = [v for v in of("AWS::Lambda::Function") if v["Properties"].get("Handler") == "share_api.handler"][0]["Properties"]["Environment"]["Variables"]
    assert share_env["REPORT_ENABLED"] == "1"
    watch_env = [v for v in of("AWS::Lambda::Function") if v["Properties"].get("Handler") == "share_watch.handler"][0]["Properties"]["Environment"]["Variables"]
    assert watch_env["REPORT_ENABLED"] == "1"   # the watch page carries the "Report this video" link
    # the feedback table is only written (PutItem), never read, by the public function
    fb_statements = [s for p in of("AWS::IAM::Policy") for s in p["Properties"]["PolicyDocument"]["Statement"] if "FeedbackTbl" in json.dumps(s)]
    assert fb_statements and all(s["Action"] == "dynamodb:PutItem" for s in fb_statements)


def test_stack_without_the_table_has_no_public_route(tmp_path):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    from share_stack import ShareStack
    app = cdk.App(outdir=str(tmp_path / "out"))
    st = ShareStack(app, "videomk-qa-share", stage="qa", videos_table_name="vt", assets_bucket="videomk-qa-123456789012", user_pool_id="eu-west-1_abc", client_ids=["c1"], bundle_dir=str(tmp_path / "b"),
                    env=cdk.Environment(account="123456789012", region="eu-west-1"))
    res = Template.from_stack(st).to_json()["Resources"]
    assert {v["Properties"]["RouteKey"] for v in res.values() if v["Type"] == "AWS::ApiGatewayV2::Route" and v["Properties"]["AuthorizationType"] == "NONE"} == {
        f"{m} /{{token}}{x}" for m in ("GET", "HEAD") for x in ("", "/stream", "/url")}   # only the watch routes (R349); no report route without the table
    assert "REPORT_ENABLED" not in json.dumps(res)
