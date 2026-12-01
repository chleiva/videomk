"""Share links (docs/SHARE_PREVIEWS_2026-11-28.md, rebuilt in R349: docs/SHARE_LINK_R349.md): the page's tags and escaping, the owner-only create / revoke API on fake AWS, and the small stack's shape.
The watch side (public function, 404s, cache headers, IAM audit) is in test_share_watch_r349.py."""
import html
import json
import os
import re
import sys

import boto3
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from share import share_api, share_links, share_page  # noqa: E402

HOST = "share.example.com"
USER, OTHER = "u-owner-1", "u-other-2"
VID = "v-123"
ASSETS, SHARE = "videomk-qa-1", "videomk-qa-share-bucket"


# ----------------------------------------------------------------------------- the page
def page(**kw):
    return share_page.render(host=HOST, token=share_page.new_token(), title="How coffee is made", description="Beans, roast, brew.", **kw)


def test_token_is_unguessable_and_valid():
    ts = {share_page.new_token() for _ in range(200)}
    assert len(ts) == 200 and all(share_page.valid_token(t) and len(t) == 22 for t in ts)
    for bad in ("", "short", "a" * 23, "../" + "a" * 19, None, 5):
        assert not share_page.valid_token(bad)


def test_page_has_the_preview_tags():
    h = page()
    for need in ('property="og:title" content="How coffee is made"', 'property="og:description"', 'property="og:image" content="https://share.example.com/', '/og.jpg"',
                 'property="og:image:width" content="1200"', 'property="og:image:height" content="630"', 'name="twitter:card" content="summary_large_image"',
                 'name="twitter:image"', 'rel="canonical"', 'property="og:url"', 'name="robots" content="noindex, nofollow, noarchive, noimageindex"', '<video id="v" controls', 'controlsList="nodownload noplaybackrate"', 'src="/', "poster="):
        assert need in h, need
    assert "og:video" not in h and "video.mp4" not in h and ".mp4" not in h   # no player tag, no file address
    assert h.count("<script") == 1 and f"<script>{share_page.PLAYER_JS}</script>" in h   # the ONE script is the stream refresher (a constant: the CDN allows it by its hash); nothing else runs
    assert re.search(r'<video [^>]*src="/[A-Za-z0-9_-]{22}/stream"', h)   # the player's source is the checked stream route, never a file


def test_the_one_script_has_no_token_url_or_personal_data_and_a_stable_hash():
    import base64
    import hashlib
    js = share_page.PLAYER_JS
    assert "http" not in js and "://" not in js
    assert not re.search(r"[A-Za-z0-9_-]{22}", re.sub(r"[A-Za-z]+\(|getElementById|addEventListener|removeEventListener|loadedmetadata|currentTime|getAttribute|data-src|catch|function|return", "", js))
    assert share_page.PLAYER_JS_HASH == "sha256-" + base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    assert page() .count(js) == 1 and page(language="es").count(js) == 1                  # identical on every page: one hash covers them all
    assert "eval" not in js and "innerHTML" not in js and "document.write" not in js and "fetch(" not in js and "XMLHttpRequest" not in js


def test_page_without_cover_degrades_to_a_summary_card():
    h = page(has_cover=False, has_poster=False)
    assert "og:image" not in h and 'twitter:card" content="summary"' in h and "poster=" not in h


def test_page_escapes_what_a_person_wrote():
    h = share_page.render(host=HOST, token=share_page.new_token(), title='"><script>alert(1)</script>', description="<img src=x onerror=1>\nline", language="es")
    assert "<script>alert" not in h and "<img" not in h and "&lt;script&gt;" in h and 'lang="es"' in h and h.count("<script") == 1


def test_page_has_nothing_personal_and_rejects_bad_input():
    h = page()
    assert USER not in h and VID not in h and not re.search(r"[\w.]+@[\w.]+\.\w+", h)
    with pytest.raises(ValueError):
        share_page.render(host=HOST, token="nope", title="x")
    with pytest.raises(ValueError):
        share_page.render(host="a.com/\"x", token=share_page.new_token(), title="x")


def test_blurb_takes_the_first_paragraph_without_links_or_chapters():
    d = "Beans and brewing https://x.example/y in one minute.\n\n0:00 Intro\n0:10 Roast"
    assert share_page.blurb(d) == "Beans and brewing in one minute."
    assert len(share_page.blurb("word " * 200)) <= share_page.DESC_MAX


# ----------------------------------------------------------------------------- the API, on fake AWS
NOTICE = {"notice": share_links.NOTICE_VERSION}


@pytest.fixture
def aws(monkeypatch):
    from moto import mock_aws
    with mock_aws():
        for k, v in (("AWS_ACCESS_KEY_ID", "x"), ("AWS_SECRET_ACCESS_KEY", "x"), ("AWS_DEFAULT_REGION", "us-east-1")):
            monkeypatch.setenv(k, v)
        monkeypatch.setenv("VIDEOS_TABLE", "videos")
        monkeypatch.setenv("LINKS_TABLE", "links")
        monkeypatch.setenv("ASSETS_BUCKET", ASSETS)
        monkeypatch.setenv("SHARE_BUCKET", SHARE)
        monkeypatch.setenv("SHARE_HOST", HOST)
        monkeypatch.delenv("DISTRIBUTION_ID", raising=False)
        s3 = boto3.client("s3")
        for b in (ASSETS, SHARE):
            s3.create_bucket(Bucket=b)
        base = f"videos/{USER}/{VID}/"
        s3.put_object(Bucket=ASSETS, Key=base + "final.mp4", Body=b"MP4DATA")
        s3.put_object(Bucket=ASSETS, Key=base + "r1_og.jpg", Body=b"OGJPG")
        s3.put_object(Bucket=ASSETS, Key=base + "r1_cover.jpg", Body=b"COVERJPG")
        s3.put_object(Bucket=ASSETS, Key="videos/someone-else/secret.mp4", Body=b"SECRET")
        ddb = boto3.resource("dynamodb")
        ddb.create_table(TableName="videos", KeySchema=[{"AttributeName": "video_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "video_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        ddb.create_table(TableName="links", KeySchema=[{"AttributeName": "token", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "token", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        t = ddb.Table("videos")
        t.put_item(Item={"video_id": VID, "user_id": USER, "status": "COMPLETE", "title": "My <b>video</b>", "youtube_description": "A short story.\n\n0:00 Intro", "aspect": "9:16", "duration_s": 30,
                         "video_uri": f"s3://{ASSETS}/{base}final.mp4", "cover_og_uri": f"s3://{ASSETS}/{base}r1_og.jpg", "cover_uri": f"s3://{ASSETS}/{base}r1_cover.jpg"})
        yield s3, t


def ev(method, user=USER, path_user=USER, video=VID, body=None):
    e = {"requestContext": {"http": {"method": method}, "authorizer": {"jwt": {"claims": {"sub": user}}} if user else {}}, "pathParameters": {"user_id": path_user, "video_id": video}}
    if body is not None:
        e["body"] = json.dumps(body)
    return e


def call(method, body=None, **kw):
    r = share_api.handler(ev(method, body=body, **kw))
    return r["statusCode"], json.loads(r["body"])


def make(**kw):
    """Create a link the way an app does: with the notice."""
    code, b = call("POST", {**NOTICE, **kw})
    assert code == 200, b
    return b


def keys(s3, bucket):
    return sorted(o["Key"] for o in s3.list_objects_v2(Bucket=bucket).get("Contents", []))


def record(token):
    return boto3.resource("dynamodb").Table("links").get_item(Key={"token": token}).get("Item")


def test_create_needs_the_notice_and_copies_only_the_stills(aws):
    s3, t = aws
    assert call("GET") == (200, {"shared": False})
    assert call("POST") == (400, {"code": "notice_required", "notice": "v1"})                # no warning shown, no public link
    assert call("POST", {"notice": "v0"})[0] == 400 and call("POST", {"notice": True})[0] == 400
    assert keys(s3, SHARE) == [] and boto3.resource("dynamodb").Table("links").scan()["Items"] == []
    b = make()
    tok = b["token"]
    assert b["shared"] and share_page.valid_token(tok) and b["url"] == f"https://{HOST}/{tok}" and b["notice"] == "v1" and isinstance(b["created_at"], int) and "expires_at" not in b
    assert keys(s3, SHARE) == [f"{tok}/og.jpg", f"{tok}/poster.jpg"]                         # the stills only: NO video.mp4, NO index.html (the page is made per request)
    assert s3.get_object(Bucket=SHARE, Key=f"{tok}/og.jpg")["ContentType"] == "image/jpeg"
    rec = record(tok)
    assert rec["video_id"] == VID and rec["user_id"] == USER and rec["revoked"] is False and rec["notice"] == "v1"
    row = t.get_item(Key={"video_id": VID})["Item"]
    assert row["share_token"] == tok and row["share_has_cover"] is True and row["share_has_poster"] is True


def test_a_live_link_comes_back_unchanged_and_needs_no_second_notice(aws):
    b = make()
    assert call("POST") == (200, b) and call("GET") == (200, b) and call("POST", NOTICE) == (200, b)   # a double tap changes nothing


def test_the_token_is_never_the_video_id_or_anything_guessable(aws):
    toks = set()
    for _ in range(5):
        b = make()
        toks.add(b["token"])
        assert VID not in b["token"] and USER not in b["token"] and len(b["token"]) == 22
        call("DELETE")
    assert len(toks) == 5


def test_revoke_marks_the_record_clears_the_row_deletes_the_stills(aws):
    s3, t = aws
    tok = make()["token"]
    assert call("DELETE") == (200, {"shared": False, "was_shared": True})
    rec = record(tok)
    assert rec["revoked"] is True and int(rec["revoked_at"]) > 0 and int(rec["ttl"]) > int(rec["revoked_at"])      # the record stays a while (audit, the "turned off" answer), then DynamoDB's TTL takes it
    assert keys(s3, SHARE) == [] and "share_token" not in t.get_item(Key={"video_id": VID})["Item"]
    assert call("GET") == (200, {"shared": False}) and call("DELETE")[1]["was_shared"] is False
    new = make()["token"]
    assert new != tok and record(tok)["revoked"] is True      # turning it on again makes a NEW address: the old one stays dead


def test_replace_turns_the_old_link_off_before_the_new_one_exists(aws):
    s3, _t = aws
    old = make()["token"]
    assert call("POST", {"replace": True})[0] == 400          # replacing is also a new public link: the notice is required
    new = make(replace=True)["token"]
    assert new != old and record(old)["revoked"] is True and record(new)["revoked"] is False
    assert keys(s3, SHARE) == [f"{new}/og.jpg", f"{new}/poster.jpg"] and call("GET")[1]["token"] == new      # one live link per video


def test_a_link_from_the_old_static_design_is_not_live_and_is_cleaned_when_a_new_one_is_made(aws):
    s3, t = aws
    legacy = share_page.new_token()                            # made before R349: a row token, a static copy in the bucket, NO link record
    for n in share_page.FILES:
        s3.put_object(Bucket=SHARE, Key=f"{legacy}/{n}", Body=b"x")
    t.update_item(Key={"video_id": VID}, UpdateExpression="SET share_token = :t", ExpressionAttributeValues={":t": legacy})
    assert call("GET") == (200, {"shared": False})
    new = make()["token"]
    assert new != legacy and keys(s3, SHARE) == [f"{new}/og.jpg", f"{new}/poster.jpg"]   # the public copy of the video is gone


def test_an_expired_link_is_not_live(aws):
    tok = make()["token"]
    boto3.resource("dynamodb").Table("links").update_item(Key={"token": tok}, UpdateExpression="SET expires_at = :e", ExpressionAttributeValues={":e": 1})
    assert call("GET") == (200, {"shared": False})


def test_only_the_owner_may_create_see_or_revoke(aws):
    s3, t = aws
    assert call("POST", NOTICE, user=None)[0] == 401
    assert call("POST", NOTICE, user=OTHER, path_user=USER)[0] == 403         # the path names someone else than the token's subject
    assert call("POST", NOTICE, user=OTHER, path_user=OTHER) == (404, {"code": "not_found"}) and call("GET", user=OTHER, path_user=OTHER) == (404, {"code": "not_found"})
    assert keys(s3, SHARE) == [] and boto3.resource("dynamodb").Table("links").scan()["Items"] == []
    tok = make()["token"]
    assert call("DELETE", user=OTHER, path_user=OTHER) == (200, {"shared": False, "was_shared": False})   # does nothing to the owner's link
    assert record(tok)["revoked"] is False and keys(s3, SHARE) and t.get_item(Key={"video_id": VID})["Item"]["share_token"] == tok
    assert call("GET", user=OTHER, path_user=OTHER)[0] == 404


def test_tampering_with_the_request_changes_nothing(aws):
    s3, t = aws
    tok = make()["token"]
    # a body that names another owner, another video, or a token is ignored: the owner and the video come from the sign-in and the path
    code, b = call("POST", {**NOTICE, "user_id": OTHER, "video_id": "v-other", "token": "A" * 22, "replace": "yes"})
    assert code == 200 and b["token"] == tok and record(tok)["revoked"] is False         # "yes" is not True: no replacement
    for bad in ("", "a" * 81, "x/../y", "a/b"):
        assert call("GET", video=bad)[0] == 400
    assert call("GET", video="nope") == (404, {"code": "not_found"})
    assert share_api.handler({"requestContext": {"http": {"method": "PUT"}, "authorizer": {"jwt": {"claims": {"sub": USER}}}}, "pathParameters": {"user_id": USER, "video_id": VID}})["statusCode"] == 405
    # a stolen token cannot be revoked by someone who does not own it: the record check names the user
    assert share_links.revoke(tok, OTHER) is False and record(tok)["revoked"] is False
    call("DELETE")
    raw = share_api.handler({**ev("POST"), "body": "{not json"})                             # unreadable body = no notice = refused
    assert raw["statusCode"] == 400


def test_not_ready_and_foreign_objects_are_refused(aws):
    s3, t = aws
    t.update_item(Key={"video_id": VID}, UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "PROCESSING"})
    assert call("POST", NOTICE) == (409, {"code": "not_ready"})
    t.update_item(Key={"video_id": VID}, UpdateExpression="SET #s = :s, video_uri = :u", ExpressionAttributeNames={"#s": "status"},
                  ExpressionAttributeValues={":s": "COMPLETE", ":u": f"s3://{ASSETS}/videos/someone-else/secret.mp4"})
    assert call("POST", NOTICE) == (409, {"code": "not_ready"}) and keys(s3, SHARE) == []   # a record pointing outside the video's own folder is never linked


def test_older_video_without_covers_still_shares(aws):
    s3, t = aws
    t.update_item(Key={"video_id": VID}, UpdateExpression="REMOVE cover_uri, cover_og_uri")
    tok = make()["token"]
    assert keys(s3, SHARE) == [] and t.get_item(Key={"video_id": VID})["Item"]["share_has_cover"] is False and record(tok)["revoked"] is False


def test_a_failed_row_update_leaves_no_live_record(aws, monkeypatch):
    s3, t = aws
    real = share_links.create
    seen = []
    monkeypatch.setattr(share_links, "create", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    s3.delete_object(Bucket=ASSETS, Key=f"videos/{USER}/{VID}/r1_og.jpg")                  # the copy of the still fails
    code, _b = call("POST", NOTICE)
    assert code == 500 and seen and record(seen[0]["token"])["revoked"] is True and "share_token" not in t.get_item(Key={"video_id": VID})["Item"]


# ----------------------------------------------------------------------------- the stack
def test_stack_shape(tmp_path):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    from share_stack import HOST_FUNCTION, ShareStack
    app = cdk.App(outdir=str(tmp_path / "out"))
    st = ShareStack(app, "videomk-qa-share", stage="qa", videos_table_name="vt", assets_bucket="videomk-qa-123456789012", user_pool_id="eu-west-1_abc", client_ids=["c1"],
                    bundle_dir=str(tmp_path / "b"), env=cdk.Environment(account="123456789012", region="eu-west-1"))
    t = Template.from_stack(st).to_json()
    res = t["Resources"]
    assert len(res) < 60
    of = lambda typ: [v for v in res.values() if v["Type"] == typ]   # noqa: E731
    (bkt,) = [v for v in of("AWS::S3::Bucket")]
    assert bkt["Properties"]["PublicAccessBlockConfiguration"]["BlockPublicPolicy"] is True
    (dist,) = of("AWS::CloudFront::Distribution")
    cfg = dist["Properties"]["DistributionConfig"]
    assert cfg["DefaultCacheBehavior"]["ViewerProtocolPolicy"] == "redirect-to-https" and cfg["DefaultCacheBehavior"]["AllowedMethods"] == ["GET", "HEAD"]
    assert sorted(b["PathPattern"] for b in cfg["CacheBehaviors"]) == ["*/og.jpg", "*/poster.jpg"]   # the bucket serves the two stills and NOTHING else: there is no path to a video file
    (auth,) = of("AWS::ApiGatewayV2::Authorizer")
    assert auth["Properties"]["AuthorizerType"] == "JWT"
    routes = [r["Properties"] for r in of("AWS::ApiGatewayV2::Route")]
    owner = [r for r in routes if r["AuthorizationType"] == "JWT"]
    assert {r["RouteKey"] for r in owner} == {f"{m} /users/{{user_id}}/videos/{{video_id}}/share" for m in ("GET", "POST", "DELETE")}
    public = {r["RouteKey"] for r in routes if r["AuthorizationType"] == "NONE"}
    assert public == {f"{m} /{{token}}{x}" for m in ("GET", "HEAD") for x in ("", "/stream", "/url")}   # the whole public surface, read only
    assert os.path.exists(tmp_path / "b" / "share_api.py") and os.path.exists(tmp_path / "b" / "share_watch.py") and os.path.exists(tmp_path / "b" / "share_links.py")
    assert "x-share-host" in HOST_FUNCTION
    pol = json.dumps([v for v in of("AWS::IAM::Policy")])
    assert "videomk-qa-123456789012/videos/*" in pol and "table/vt" in pol


def test_host_function_sets_the_host_header_and_overwrites_a_forged_one():
    import shutil
    import subprocess
    from share_stack import HOST_FUNCTION
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    js = HOST_FUNCTION + "\nconsole.log(handler({request:{headers:{host:{value:'share.example.com'},'x-share-host':{value:'evil.example'}}},context:{distributionDomainName:'d1.cloudfront.net'}}).headers['x-share-host'].value);"
    assert subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout.strip() == "share.example.com"


# ----------------------------------------------------------------------------- the designed cover (engine/cover.py), from a synthetic first scene
@pytest.mark.parametrize("aspect,size", [("16:9", (1920, 1080)), ("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("4:5", (1080, 1350))])
def test_cover_card_shapes_and_sizes(aspect, size):
    import io
    from PIL import Image
    from engine import cover
    art = Image.new("RGB", size, (240, 238, 230))   # blank paper: the very first frame that used to be the preview
    out = cover.build_from_art(art, "How coffee is made, from bean to cup in one minute", aspect=aspect, theme="paper")
    og = Image.open(io.BytesIO(out["og"]))
    assert og.size == (cover.OG_W, cover.OG_H) and len(out["og"]) <= cover.OG_MAX_BYTES
    own = Image.open(io.BytesIO(out["own"]))
    assert abs(own.width / own.height - size[0] / size[1]) < 0.01 and max(own.size) <= cover.OWN_LONG_SIDE and len(out["own"]) <= cover.OWN_MAX_BYTES
    assert og.convert("L").getextrema()[0] < 120   # the title's ink is on the card: it is not a blank page any more


def test_the_cdn_invalidation_quantity_matches_its_items(monkeypatch):
    """A real deploy failed with InconsistentQuantities: Quantity must equal the number of paths (the link and everything under it)."""
    import importlib
    from unittest import mock
    mod = importlib.import_module("share.share_api") if importlib.util.find_spec("share.share_api") else importlib.import_module("share_api")
    monkeypatch.setenv("DISTRIBUTION_ID", "EDIST")
    fake = mock.Mock()
    with mock.patch.object(mod.boto3, "client", return_value=fake):
        mod._invalidate("tok")
    paths = fake.create_invalidation.call_args.kwargs["InvalidationBatch"]["Paths"]
    assert paths["Quantity"] == len(paths["Items"]) == 2
