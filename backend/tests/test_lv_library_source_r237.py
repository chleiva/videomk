"""R237: a video already in My media is the footage of a long-video summary, read IN PLACE (no upload from the phone, no copy). Owner, 30 Nov 2026: "It forced me to upload the video from my mobile. I have that very long
video already stored in my media ... I cannot select it."

What runs here (moto, a real ffmpeg on a generated clip, no network, no model, USD 0):
  * the API (`lv_api`): quote and start with `videos[i].library_item_id`, trim bounds with the library duration, price from the real duration, plan and size limits, mixing with an upload, idempotency, the honest error codes
    (not_found 404 / not_video 400 / not_ready 409 + retry hint), the answers never carry a key or a bucket, cancel + "delete the originals" never touches a library video, resume looks the item up again;
  * the main stack's side (`common.lv_credits.library_item`) on a moto media table: OWNERSHIP (another person's id is not found, with the same answer as a deleted one), photo, deleted, still being analysed, failed, the key shapes
    (equal to the library's own key functions);
  * the stages (`lv_handlers`): the whole pipeline on a library key reads the media bucket in place and writes NOTHING there, a key of another person is refused in every stage, a deleted object is a terminal, refunded failure;
  * the IAM scope is in tests/test_lv_stack_cdk.py (CDK synth assertion). Only a deploy can prove the live S3 read of the media bucket with the role (see docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md section 11)."""
import json
from decimal import Decimal

import boto3
import pytest

import lv_api as A
import lv_handlers as H
from common import failure_kinds, i18n, lv_credits, lv_plan
from common import library as lib
from lv import credits as lvcredits, jobs, library_source as LS, s3store, settle as lvsettle
from tests.test_lv_api import BUCKET, RID, UP, api, ev as _ev, facts  # noqa: F401  (api: the fixture of the consumer API on moto)

USER = "11111111-aaaa-4bbb-8ccc-222222222222"   # a real-looking Cognito sub (the library refuses ids under 8 characters)


def ev(route, body=None, user=USER, **kw):
    return _ev(route, body, user=user, **kw)


def call(route, body=None, **kw):
    r = A.handler(ev(route, body, **kw))
    return r["statusCode"], (json.loads(r["body"]) if r["body"] else None)

OTHER = "99999999-aaaa-4bbb-8ccc-333333333333"
MID, MID2, PHOTO, GONE, BUSY, BAD, LEGACY = "a1" * 8, "b2" * 8, "c3" * 8, "d4" * 8, "e5" * 8, "f6" * 8, "07" * 8
MEDIA = "media-lib-bucket"


# ------------------------------------------------------------------------------------------------ a media table with rows of every kind
def put(user, mid, **kw):
    row = {"user_id": user, "sk": f"m#{mid}", "kind": "video", "raw": True, "st": "ready", "ext": "mp4", "size_b": 9_000_000_000, "dur": 1011, "w": 3840, "h": 2160, "vc": "hevc", "aud": True, "added": "2026-11-20T10:00:00", **kw}
    lib.table().put_item(Item={k: (Decimal(str(v)) if isinstance(v, float) else v) for k, v in row.items() if v is not None})


@pytest.fixture
def world(api, monkeypatch):   # noqa: F811
    """The `api` fixture (lv jobs table, lv bucket, fake launcher for credits) plus a media table with the owner's 16:51 4K video (id MID) and the other cases, wired to the REAL main-stack operation `lv_library_item`."""
    monkeypatch.setenv("MEDIA_TABLE", "Media")
    monkeypatch.setenv("MEDIA_BUCKET", MEDIA)
    lib.reset_clients()
    ddb = boto3.resource("dynamodb", region_name="us-west-2")
    ddb.create_table(TableName="Media", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                     AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    api.s3.create_bucket(Bucket=MEDIA, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    put(USER, MID)
    put(USER, MID2, dur=300, size_b=50_000_000, w=1920, h=1080, vc="h264")
    put(USER, PHOTO, kind="photo", raw=None, dur=None, ext=None)
    put(USER, BUSY, st="processing", dur=None)
    put(USER, BAD, st="failed")
    put(USER, LEGACY, raw=None, dur=4.5, size_b=300_000, w=720, h=1280, vc="h264", aud=False)
    put(OTHER, "99" * 8, dur=600)   # another person's video
    calls = []

    def lib_item(user, item_id, client=None):
        calls.append((user, item_id))
        return lv_credits.handle({"op": "lv_library_item", "user_id": user, "item_id": item_id})
    monkeypatch.setattr(lvcredits, "library_item", lib_item)

    def no_probe(user, uid):
        raise AssertionError("a library video is never probed or uploaded by the API")
    monkeypatch.setattr(A, "probe_upload", no_probe)
    api.calls, api.media = calls, MEDIA
    yield api
    lib.reset_clients()


def quote(videos, **kw):
    return call("POST /long-videos/quote", {"videos": videos}, **kw)


def start(videos, rid=RID, **extra):
    return call("POST /long-videos", {"videos": videos, "client_request_id": rid, **extra})


# ------------------------------------------------------------------------------------------------ quote
def test_quote_prices_a_library_video_from_its_real_duration_like_an_uploaded_one(world):
    st, b = quote([{"library_item_id": MID}])
    assert st == 200 and b["ok"] is True and b["videos"][0]["library_item_id"] == MID and "upload_id" not in b["videos"][0]
    assert b["videos"][0]["minutes"] == pytest.approx(16.85, abs=0.01) and b["credits"] == 4 and b["videos"][0]["credits"] == 4      # 16:51 = 1011 s = 4 started 5-minute blocks
    assert b["eta_seconds_p50"] > 0 and "minutes" in b["eta_note"] and b["plan"] == "pro" and b["max_video_minutes"] == 30
    text = json.dumps(b)
    assert "v/" not in text and MEDIA not in text and "original" not in text and "usd" not in text.lower()   # no key, bucket or cost ever leaves the API
    # the SAME numbers as a quote by minutes (what an uploaded file of that length costs)
    assert quote([{"minutes": 1011 / 60.0, "width": 3840, "height": 2160, "codec": "hevc"}])[1]["credits"] == b["credits"]


def test_trim_works_on_the_library_duration_and_prices_the_trimmed_length(world):
    st, b = quote([{"library_item_id": MID, "trim": {"start_s": 60, "end_s": 420}}])
    assert st == 200 and b["credits"] == 2 and b["videos"][0]["minutes"] == 6.0 and b["videos"][0]["source_minutes"] == pytest.approx(16.85, abs=0.01) and b["videos"][0]["trim"] ["start_s"] == 60.0 and b["videos"][0]["trim"]["end_s"] == 420.0
    assert quote([{"library_item_id": MID, "trim": {"start_s": 0, "end_s": 1011}}])[0] == 200                                       # up to the end of the file
    for bad in ({"start_s": 0, "end_s": 1100}, {"start_s": 500, "end_s": 500}, {"start_s": 900, "end_s": 800}, {"start_s": -1, "end_s": 30}, {"start_s": 100, "end_s": 103}):   # past the end, empty, inverted, negative, under 5 s
        st, b = quote([{"library_item_id": MID, "trim": bad}])
        assert st == 400 and b["code"] == "bad_trim", bad
    st, b = quote([{"library_item_id": MID2, "trim": {"start_s": 0, "end_s": 400}}])                                                 # the bound is the SECOND item's duration (300 s), not the first's
    assert st == 400 and b["code"] == "bad_trim"


def test_plan_and_size_limits_are_the_same_as_for_an_upload(world, monkeypatch):
    put(USER, "11" * 8, dur=40 * 60, size_b=3_000_000_000)                       # 40 minutes: over Pro's 30 (31:30 allowed)
    st, b = quote([{"library_item_id": "11" * 8}])
    assert st == 200 and b["ok"] is False and "30" in b["issues"][0] and b["max_video_minutes_allowed"] == 31.5 and b["credits"] == 8
    st, b = quote([{"library_item_id": "11" * 8, "trim": {"start_s": 0, "end_s": 25 * 60}}])                      # trimmed to 25 minutes it fits (as for an upload, R227)
    assert st == 200 and b["ok"] is True and b["credits"] == 5
    put(USER, "12" * 8, dur=300, size_b=21 * 1024 ** 3)                           # over 20 GB (the library's own cap is the same number; a changed cap cannot slip through)
    st, b = quote([{"library_item_id": "12" * 8}])
    assert b["ok"] is False and any("20 GB" in i for i in b["issues"])
    put(USER, "13" * 8, dur=0.4, size_b=4_000_000)                                # under one second: nothing to summarise
    st, b = quote([{"library_item_id": "13" * 8}])
    assert st == 400 and b["code"] == "unreadable"
    # the job-level limit: ten hours in all, counted over library videos as well
    for i in range(3):
        put(USER, f"2{i}" * 8, dur=4 * 3600, size_b=1_000_000)
    st, b = quote([{"library_item_id": f"2{i}" * 8} for i in range(3)])
    assert st == 400 and b["code"] == "job_too_long"


def test_a_start_with_a_plan_limit_charges_nothing_and_starts_nothing(world):
    put(USER, "11" * 8, dur=40 * 60)
    world.la.reserve_answer = {"ok": False, "code": "plan_limit", "plan": "pro", "max_minutes": 30, "max_minutes_allowed": 31.5, "issues": ["too long"]}
    st, b = start([{"library_item_id": "11" * 8}])
    assert st == 403 and b["code"] == "plan_limit" and world.sf.started == [] and jobs.get(world.t, jobs.job_id_for(USER, RID)) is None


# ------------------------------------------------------------------------------------------------ the honest errors and the security
def test_another_persons_item_is_not_found_with_the_same_answer_as_a_deleted_one_and_leaks_nothing(world):
    theirs = "99" * 8
    st1, b1 = quote([{"library_item_id": theirs}])
    st2, b2 = quote([{"library_item_id": GONE}])                                       # an id that never existed (or was deleted)
    assert st1 == st2 == 404 and b1 == b2 and b1["code"] == "library_item_not_found"       # identical bodies: nothing tells "exists but not yours" from "not there"
    text = json.dumps(b1)
    assert theirs not in text and OTHER not in text and "v/" not in text and MEDIA not in text and "600" not in text and "duration" not in text
    assert "Choose another video" in b1["message"]
    # start: same answer, nothing created, nothing charged
    st, b = start([{"library_item_id": theirs}])
    assert st == 404 and b["code"] == "library_item_not_found" and world.sf.started == [] and world.la.calls == [] and jobs.get(world.t, jobs.job_id_for(USER, RID)) is None
    # and the main stack was asked about the CALLER's partition (the token's sub), never anything the body said
    assert all(u == USER for u, _ in world.calls)
    # the other person sees their own video fine, and can not see ours
    assert quote([{"library_item_id": theirs}], user=OTHER)[0] == 200
    assert quote([{"library_item_id": MID}], user=OTHER)[0] == 404


def test_a_user_id_in_the_body_never_changes_whose_library_is_read(world):
    st, b = call("POST /long-videos/quote", {"videos": [{"library_item_id": "99" * 8, "user_id": OTHER, "user": OTHER, "key": f"v/{OTHER}/{'99' * 8}/original.mp4"}]})
    assert st == 404 and b["code"] == "library_item_not_found"


def test_a_photo_is_not_a_video(world):
    st, b = quote([{"library_item_id": PHOTO}])
    assert st == 400 and b["code"] == "library_item_not_video" and "photo" in b["message"]
    assert start([{"library_item_id": PHOTO}])[0] == 400 and world.sf.started == []


def test_a_video_still_being_analysed_is_not_ready_with_a_retry_hint(world):
    r = A.handler(ev("POST /long-videos/quote", {"videos": [{"library_item_id": BUSY}]}))
    b = json.loads(r["body"])
    assert r["statusCode"] == 409 and b["code"] == "library_item_not_ready" and b["retry_after_s"] == 30 and r["headers"]["Retry-After"] == "30" and "moment" in b["message"]
    put(USER, "14" * 8, st="pending", dur=None)
    assert quote([{"library_item_id": "14" * 8}])[0] == 409
    put(USER, "15" * 8, st="ready", dur=None)                                           # ready but no duration yet: not usable yet
    assert quote([{"library_item_id": "15" * 8}])[0] == 409
    assert start([{"library_item_id": BUSY}])[0] == 409 and world.sf.started == []


def test_failed_and_rejected_items_look_like_missing_ones(world):
    put(USER, "16" * 8, st="rejected")
    assert quote([{"library_item_id": BAD}])[1]["code"] == "library_item_not_found" and quote([{"library_item_id": "16" * 8}])[1]["code"] == "library_item_not_found"


def test_malformed_ids_and_two_sources_are_refused_before_any_lookup(world):
    for bad in ("../x", "short", "A1" * 8, "a1" * 9, 5, "", ["a1" * 8], {"id": MID}, "a1" * 8 + "/../.."):
        st, b = quote([{"library_item_id": bad}])
        assert st == 400 and b["code"] == "bad_request", bad
    assert quote([{"library_item_id": MID, "upload_id": UP}])[0] == 400                 # one source per video
    assert world.calls == []                                                            # nothing reached the main stack


def test_older_main_stack_without_the_operation_is_an_honest_503(world, monkeypatch):
    def old(user, item_id, client=None):
        raise lvcredits.CreditsUnavailable("the launcher does not know the long-video operations yet")
    monkeypatch.setattr(lvcredits, "library_item", old)
    st, b = quote([{"library_item_id": MID}])
    assert st == 503 and b["code"] == "not_ready"
    assert start([{"library_item_id": MID}])[0] == 503 and world.sf.started == []


def test_a_main_stack_answer_with_a_key_outside_the_persons_prefix_is_refused(world, monkeypatch):
    """Defence in depth: whatever the main stack returns, the job never reads a key that is not `v/<token sub>/...` of a video original."""
    for key in (f"v/{OTHER}/{'99' * 8}/original.mp4", f"v/{USER}/{MID}/poster.jpg", f"v/{USER}/../{OTHER}/{MID}/original.mp4", f"t/{USER}/{MID}.jpg", f"orig/{USER}/{UP}", "v/" + USER, f"v/{USER}/{MID}/original.mp4/../../x"):
        monkeypatch.setattr(lvcredits, "library_item", lambda u, i, client=None, key=key: {"ok": True, "key": key, "bytes": 1, "duration_s": 600, "has_audio": True, "width": 1, "height": 1, "codec": "h264"})
        st, b = quote([{"library_item_id": MID}])
        assert st == 404 and b["code"] == "library_item_not_found", key


# ------------------------------------------------------------------------------------------------ start
def test_start_with_a_library_video_reads_it_in_place_no_upload_no_copy(world):
    before = {o["Key"] for o in world.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    st, b = start([{"library_item_id": MID, "name": "Beach 4K.mov", "trim": {"start_s": 60, "end_s": 420}}], prompt="the key moments", target_seconds=90)
    assert st == 202 and b["status"] == "queued" and b["credits"] == {"reserved": 2, "refunded": 0, "charged": 2}
    arn, name, inp = world.sf.started[0]
    assert inp["videos"] == [{"video_id": "v1", "key": f"v/{USER}/{MID}/original.mp4", "credits": 2}]       # the library key goes into the execution as the key: the stages tell the media bucket by `v/`
    row = jobs.get(world.t, b["id"])
    v = row["videos"][0]
    assert v["source"] == "library" and v["library_item_id"] == MID and float(v["minutes"]) == 6.0 and float(v["source_minutes"]) == pytest.approx(16.85, abs=0.01) and v["trim"]["start_s"] == 60 and v["name"] == "Beach 4K.mov"
    assert {o["Key"] for o in world.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])} == before         # nothing was copied or created in the work bucket
    assert not world.s3.list_objects_v2(Bucket=MEDIA).get("Contents")                                          # and the media bucket was not touched at all by the API
    assert [c[0] for c in world.la.calls] == ["reserve"]
    # the job's public view has no key, no bucket, no library id
    st, view = call("GET /long-videos/{id}", path={"id": b["id"]})
    assert st == 200 and "v/" not in json.dumps(view) and MEDIA not in json.dumps(view) and MID not in json.dumps(view)
    # idempotency unchanged: the same client_request_id is the same job, nothing new charged or started
    st2, b2 = start([{"library_item_id": MID, "trim": {"start_s": 60, "end_s": 420}}])
    assert st2 == 200 and b2["id"] == b["id"] and b2["duplicate"] is True and len(world.sf.started) == 1 and [c[0] for c in world.la.calls] == ["reserve"]


def test_an_upload_and_a_library_video_in_one_job(world, monkeypatch):
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(7.0, key=f"orig/{user}/{uid}"))
    st, b = start([{"upload_id": UP}, {"library_item_id": MID}, {"library_item_id": MID2, "trim": {"start_s": 0, "end_s": 120}}])
    assert st == 202 and b["credits"]["reserved"] == 2 + 4 + 1
    keys = [v["key"] for v in world.sf.started[0][2]["videos"]]
    assert keys == [f"orig/{USER}/{UP}", f"v/{USER}/{MID}/original.mp4", f"v/{USER}/{MID2}/original.mp4"]
    row = jobs.get(world.t, b["id"])
    assert [v.get("source") for v in row["videos"]] == [None, "library", "library"]
    src = A._list_item(row, "en", 0)["source"]
    assert src["library"] is True and src["videos"] == 3


def test_a_legacy_kept_clip_of_my_media_can_be_summarised_too(world):
    st, b = quote([{"library_item_id": LEGACY}])
    assert st == 200 and b["credits"] == 1 and b["videos"][0]["minutes"] == 0.07
    st, b = start([{"library_item_id": LEGACY}])
    assert st == 202 and world.sf.started[0][2]["videos"][0]["key"] == f"v/{USER}/{LEGACY}.mp4"


# ------------------------------------------------------------------------------------------------ the library is never deleted by a job
def _spread(world):
    """A library object under the persons media prefix AND (to catch a wrong-bucket delete) one under the same key in the work bucket."""
    lkey = f"v/{USER}/{MID}/original.mp4"
    world.s3.put_object(Bucket=MEDIA, Key=lkey, Body=b"library original")
    world.s3.put_object(Bucket=BUCKET, Key=lkey, Body=b"same key in the work bucket")
    world.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"the job's own upload")
    return lkey


def test_cancel_and_delete_originals_never_deletes_a_library_video(world, monkeypatch):
    lkey = _spread(world)
    monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts(7.0, key=f"orig/{user}/{uid}"))
    st, b = start([{"upload_id": UP}, {"library_item_id": MID}])
    assert st == 202
    st, out = call("POST /long-videos/{id}/cancel", {"delete_originals": True}, path={"id": b["id"]})
    assert st == 200 and out["originals_deleted"] == 1                                         # only the job's own upload
    assert [o["Key"] for o in world.s3.list_objects_v2(Bucket=MEDIA).get("Contents", [])] == [lkey]
    assert world.s3.get_object(Bucket=MEDIA, Key=lkey)["Body"].read() == b"library original"
    left = {o["Key"] for o in world.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    assert f"orig/{USER}/{UP}" not in left and lkey in left                                      # nothing under `v/` was touched, in either bucket
    # the same on a finished job
    st, b2 = start([{"library_item_id": MID}], rid="client-request-0002")
    world.t.update_item(Key={"job_id": b2["id"]}, UpdateExpression="SET #s = :d, settled = :t", ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":d": "done", ":t": True})
    st, out = call("POST /long-videos/{id}/cancel", {"delete_originals": True}, path={"id": b2["id"]})
    assert st == 200 and out["originals_deleted"] == 0
    assert world.s3.get_object(Bucket=MEDIA, Key=lkey)["Body"].read() == b"library original"


def test_delete_originals_skips_any_key_that_is_not_the_persons_own_upload(world):
    """Even a corrupted row (a library key without the `source` mark, another person's upload, a traversal) deletes nothing but this person's own work-bucket originals."""
    lkey = _spread(world)
    other = f"orig/{OTHER}/{'b' * 32}.mp4"
    world.s3.put_object(Bucket=BUCKET, Key=other, Body=b"x")
    row = {"job_id": "x", "user_id": USER, "videos": [{"video_id": "v1", "key": lkey}, {"video_id": "v2", "key": other}, {"video_id": "v3", "key": f"orig/{USER}/../{OTHER}/{'b' * 32}.mp4"}, {"video_id": "v4", "key": f"orig/{USER}/{UP}"},
                                                      {"video_id": "v5", "key": f"v/{USER}/{MID}/original.mp4", "source": "library"}]}
    assert A._delete_originals(row) == 1
    keys = {o["Key"] for o in world.s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    assert lkey in keys and other in keys and f"orig/{USER}/{UP}" not in keys


def test_resume_looks_the_library_item_up_again_and_says_so_when_it_is_gone(world, monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    monkeypatch.setenv("MAX_VIDEO_RESUMES", "2")
    st, b = start([{"library_item_id": MID}])
    jid = b["id"]
    jobs.set_video(world.t, jid, "v1", status="failed", stage="failed", failure_code="States.TaskFailed", failure_sig="sig-a")
    lvsettle.run(world.t, jid)
    assert jobs.resumable_videos(jobs.get(world.t, jid)) == ["v1"]
    reserves = len(world.la.calls)
    lib.table().delete_item(Key={"user_id": USER, "sk": f"m#{MID}"})                           # the person deleted it meanwhile
    st, r = call("POST /long-videos/{id}/resume", {}, path={"id": jid})
    assert st == 409 and r["code"] == "source_missing" and r["can_retry"] is False and "My media" in r["message"] and len(world.la.calls) == reserves   # nothing charged again
    assert "resume_lock" not in jobs.get(world.t, jid)
    put(USER, MID)                                                                              # back again: the resume goes through
    st, r = call("POST /long-videos/{id}/resume", {}, path={"id": jid})
    assert st == 202 and r["resumed"] is True and world.sf.started[-1][2]["videos"][0]["key"] == f"v/{USER}/{MID}/original.mp4"


# ------------------------------------------------------------------------------------------------ the main stack's side: ownership, kind, state, keys
def op(user, mid):
    return lv_credits.handle({"op": "lv_library_item", "user_id": user, "item_id": mid})


def test_the_main_stack_operation_checks_ownership_kind_and_state(world):
    ok = op(USER, MID)
    assert ok == {"ok": True, "key": f"v/{USER}/{MID}/original.mp4", "bytes": 9_000_000_000, "duration_s": 1011.0, "has_audio": True, "width": 3840, "height": 2160, "codec": "hevc"}
    assert op(OTHER, MID) == {"ok": False, "code": "library_item_not_found"} == op(USER, "99" * 8)            # the other person's item, asked by us: gone. Ours, asked by them: gone
    assert op(USER, GONE) == {"ok": False, "code": "library_item_not_found"}
    assert op(USER, PHOTO) == {"ok": False, "code": "library_item_not_video"}
    assert op(USER, BUSY) == {"ok": False, "code": "library_item_not_ready", "retry_after_s": 30}
    assert op(USER, BAD) == {"ok": False, "code": "library_item_not_found"}
    assert op("", MID)["code"] == "library_item_not_found" and op("not a user!", MID)["code"] == "library_item_not_found" and op(USER, "../../etc")["code"] == "library_item_not_found"
    assert op(USER, LEGACY)["key"] == f"v/{USER}/{LEGACY}.mp4"
    put(USER, "17" * 8, ext="exe")
    assert op(USER, "17" * 8) == {"ok": False, "code": "library_item_not_found"}                       # an extension the library never writes: never turned into a key
    assert lv_credits.internal({"op": "lv_library_item", "user_id": USER, "item_id": MID}) is True
    assert lv_credits.internal({"op": "lv_library_item", "requestContext": {}, "user_id": USER, "item_id": MID}) is False   # an HTTP request can never reach it


def test_the_mirrored_key_shapes_equal_the_librarys_own_functions(world):
    from common import library_video_raw as raw
    for ext in ("mp4", "mov", "webm"):
        put(USER, "18" * 8, ext=ext)
        assert op(USER, "18" * 8)["key"] == raw.original_key(USER, "18" * 8, ext)
        assert LS.key_ok(USER, raw.original_key(USER, "18" * 8, ext))
    assert op(USER, LEGACY)["key"] == lib.video_key(USER, LEGACY) and LS.key_ok(USER, lib.video_key(USER, LEGACY))
    for k in (lib.thumb_key(USER, MID), lib.orig_key(USER, MID), raw.poster_key(USER, MID)):                # thumbnail, photo original, poster: never a source
        assert not LS.key_ok(USER, k)
    assert not LS.key_ok(OTHER, raw.original_key(USER, MID, "mp4")) and not LS.key_ok("", raw.original_key(USER, MID, "mp4"))


def test_own_original_only_matches_the_persons_work_bucket_uploads():
    assert LS.own_original("u-1", f"orig/u-1/{UP}") and not LS.own_original("u-2", f"orig/u-1/{UP}") and not LS.own_original("u-1", f"v/u-1/{MID}/original.mp4") and not LS.own_original("u-1", f"orig/u-1/../u-2/{UP}")
    assert not LS.own_original("u-1", None) and not LS.own_original("", f"orig//{UP}") and not LS.own_original("u-1", "orig/u-1/")


# ------------------------------------------------------------------------------------------------ the stages read the library original in place
from tests.test_lv_handlers import BUCKET as LV_BUCKET, USER as H_USER, env, run_all, video   # noqa: E402,F401  (the stage fixture: moto S3 + jobs table, a real ffmpeg video, recorded model replies)


@pytest.fixture
def lenv(env, monkeypatch):   # noqa: F811
    """The stage environment with the original moved to a MEDIA bucket under a library key: the way a library job runs."""
    s3 = env.s3
    s3.create_bucket(Bucket=MEDIA, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    lkey = f"v/{H_USER}/{MID}/original.mp4"
    s3.upload_file(env.path, MEDIA, lkey)
    monkeypatch.setenv("LV_LIBRARY_BUCKET", MEDIA)
    env.lkey, env.media = lkey, MEDIA
    env.ctx = {**env.ctx, "key": lkey}
    return env


def test_the_whole_pipeline_on_a_library_key_reads_the_media_bucket_and_writes_nothing_there(lenv):
    before = lenv.s3.list_objects_v2(Bucket=MEDIA)["Contents"]
    st = run_all(lenv)
    after = lenv.s3.list_objects_v2(Bucket=MEDIA)["Contents"]
    assert [(o["Key"], o["ETag"], o["Size"]) for o in before] == [(o["Key"], o["ETag"], o["Size"]) for o in after]      # the library object is exactly as it was, and nothing else appeared in that bucket
    facts_ = json.loads(lenv.s3.get_object(Bucket=LV_BUCKET, Key=f"work/{lenv.ctx['job_id']}/v1/facts.json")["Body"].read())
    head = lenv.s3.head_object(Bucket=MEDIA, Key=lenv.lkey)
    assert facts_["fingerprint"] == s3store.fingerprint(MEDIA, lenv.lkey, head["ETag"], head["ContentLength"])         # the probe HEADED the media bucket (the fingerprint names it), not the work bucket
    keys = {o["Key"] for o in lenv.s3.list_objects_v2(Bucket=LV_BUCKET).get("Contents", [])}
    assert not any(k.startswith(("v/", "orig/")) and k.startswith("v/") for k in keys)                                  # no copy of the library video in the work bucket
    assert f"res/{lenv.ctx['job_id']}/v1/result.json" in keys and f"res/{lenv.ctx['job_id']}/v1/summary.mp4" in keys     # the result, the share and the moment links all live in the work bucket as before
    assert st["rendered"]["ok"]


def test_the_signed_read_link_points_at_the_media_bucket(lenv):
    H._clients.pop("source")                                                                                          # the real opener, not the test's local file
    from urllib.parse import urlparse
    url = H.source(lenv.ctx)
    assert urlparse(url).netloc.startswith(MEDIA + ".") and lenv.lkey in url
    plain = H.source({**lenv.ctx, "key": f"orig/{H_USER}/{'a' * 32}.mp4"})
    assert urlparse(plain).netloc.startswith(LV_BUCKET + ".")


def test_every_stage_refuses_a_key_that_is_not_the_persons_own_library_original(lenv):
    H._clients.pop("source")
    for key in (f"v/{OTHER}/{MID}/original.mp4", f"v/{H_USER}/{MID}/poster.jpg", f"v/{H_USER}/../{OTHER}/{MID}/original.mp4", f"v/{H_USER}"):
        ctx = {**lenv.ctx, "key": key}
        with pytest.raises(H.LvLibrarySourceMissing):
            H.source(ctx)
        with pytest.raises(H.LvLibrarySourceMissing):
            H.probe(ctx)
    other = {**lenv.ctx, "user_id": OTHER}                                                                              # a execution input that names another person as the owner of this key
    with pytest.raises(H.LvLibrarySourceMissing):
        H.probe(other)


def test_a_library_video_deleted_while_the_job_runs_is_a_terminal_refunded_failure_with_an_honest_line(lenv):
    lenv.s3.delete_object(Bucket=MEDIA, Key=lenv.lkey)
    with pytest.raises(H.LvLibrarySourceMissing):
        H.probe(lenv.ctx)
    assert issubclass(H.LvLibrarySourceMissing, H.LvSourceMissing)
    v = failure_kinds.classify("LvLibrarySourceMissing")
    assert v.kind == failure_kinds.TERMINAL and v.retry_kind == failure_kinds.EDIT and v.message == "fail.lv_library_gone"
    en, es = i18n.t("fail.lv_library_gone", "en"), i18n.t("fail.lv_library_gone", "es")
    assert "no longer in My media" in en and "Choose another video" in en and "not charged" in en and "Biblioteca" in es and "otro video" in es


def test_a_403_on_a_missing_library_object_is_also_a_missing_video(lenv, monkeypatch):
    """The role has no list right on the media bucket: S3 answers 403, not 404, for a key that was deleted."""
    from botocore.exceptions import ClientError

    class Denied:
        def head_object(self, **kw):
            raise ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")
    H._clients["s3"] = Denied()
    with pytest.raises(H.LvLibrarySourceMissing):
        H.probe(lenv.ctx)
    work = {**lenv.ctx, "key": f"orig/{H_USER}/{'a' * 32}.mp4"}                                                         # on the WORK bucket a 403 is a real error, never "missing"
    with pytest.raises(ClientError):
        H.probe(work)


def test_a_missing_library_bucket_setting_fails_closed(lenv, monkeypatch):
    monkeypatch.delenv("LV_LIBRARY_BUCKET")
    with pytest.raises(H.LvLibrarySourceMissing):
        H.probe(lenv.ctx)


# ------------------------------------------------------------------------------------------------ capabilities and strings
def test_capabilities_say_the_server_takes_library_videos():
    c = lv_plan.capabilities("pro", False)
    assert c["library_source"] is True and c["trim"] is True


def test_the_new_error_texts_exist_in_both_languages_and_name_no_check_or_cost():
    for k in ("lv.err.library_item_not_found", "lv.err.library_item_not_video", "lv.err.library_item_not_ready", "fail.lv_library_gone"):
        for loc in ("en", "es"):
            t = i18n.t(k, loc)
            assert t and t != k and not any(w in t.lower() for w in ("usd", "scan", "verif", "safety", "bucket"))
    assert i18n.t("lv.err.library_item_not_found", "es") != i18n.t("lv.err.library_item_not_found", "en")



# ------------------------------------------------------------------------------------------------ the shared client fixtures are what the server says
def test_the_client_fixtures_match_the_servers_answers(world):
    import os
    fx = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "fixtures", "lv_client")

    def load(n):
        return json.load(open(os.path.join(fx, n)))
    for name, mid, status in (("err_library_item_not_found.json", GONE, 404), ("err_library_item_not_video.json", PHOTO, 400), ("err_library_item_not_ready.json", BUSY, 409)):
        f = load(name)
        r = A.handler(ev("POST /long-videos/quote", {"videos": [{"library_item_id": mid}]}))
        assert r["statusCode"] == f["status"] == status and json.loads(r["body"]) == f["body"], name
    caps = load("caps_pro_library.json")["long_video"]
    live = lv_plan.capabilities("max", False)
    for k in ("library_source", "short_source_whole", "trim_min_source_seconds", "trim", "min_trim_seconds", "min_source_seconds"):
        assert caps[k] == live[k], k
    q = load("quote_library.json")
    st, b = quote([{"library_item_id": MID}])
    assert b["videos"][0]["library_item_id"] == q["videos"][0]["library_item_id"] and b["credits"] == q["credits"] and b["videos"][0]["minutes"] == q["videos"][0]["minutes"]
    j = load("job_failed_library_gone.json")
    assert i18n.t("fail.lv_library_gone", "en") == j["user_message"] and j["error_code"] == "LvLibrarySourceMissing"


def test_a_short_video_is_accepted_and_priced_one_credit_and_a_mix_adds_up(world):
    put(USER, "31" * 8, dur=3, size_b=2_000_000, w=1080, h=1920, vc="h264")
    st, b = quote([{"library_item_id": "31" * 8}])
    assert st == 200 and b["ok"] is True and b["credits"] == 1 and b["eta_seconds_p50"] > 0 and not b.get("issues")
    st, b = quote([{"library_item_id": "31" * 8}, {"library_item_id": MID2}, {"minutes": 40, "width": 1920, "height": 1080}])
    assert st == 200 and b["credits"] == 1 + 1 + 8 and [v["credits"] for v in b["videos"]] == [1, 1, 8]
    st, b = start([{"library_item_id": "31" * 8}], rid="client-request-0031")
    assert st == 202 and b["credits"]["reserved"] == 1
