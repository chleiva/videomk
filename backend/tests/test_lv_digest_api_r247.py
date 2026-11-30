"""R247, the video digest: the INTERNAL API (lv_digest_api) and the starter and sweeper (lv_digest_handlers), on moto: start for many sources in one call, ownership (a source that is not the caller's own is `not_found`: the same answer as
a missing one), idempotent start and joining a run, the cache (a second video from the same source costs nothing), the daily ceilings, failure isolation, by-reference and inline answers cut to a budget, purge, the global
concurrency cap, the lost-message and stuck-run sweeper. No AWS, no network, no model, USD 0."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
import pytest
from moto import mock_aws

import lv_digest_api as A
import lv_digest_handlers as DH
import lv_handlers as H
from common import lv_credits, ops_switches
from common import library as lib
from lv import credits as lvcredits, digest as D, digest_store as DS, jobs
from tests.test_lv_library_source_r237 import put as put_item

USER, OTHER = "11111111-aaaa-4bbb-8ccc-222222222222", "99999999-aaaa-4bbb-8ccc-333333333333"
DBUCKET, OBUCKET, MEDIA, TABLE = "lvd-api-bucket", "lv-originals-api", "media-api", "lvd-api-jobs"
L1, L2, L3, PHOTO, OTHERS = "a1" * 8, "b2" * 8, "c3" * 8, "d4" * 8, "e5" * 8
UP = [("%032x" % i) + ".mp4" for i in range(1, 140)]


class Fake:
    pass


@pytest.fixture
def api(monkeypatch):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-west-2")
        for b in (DBUCKET, OBUCKET, MEDIA):
            s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        db = boto3.resource("dynamodb", region_name="us-west-2")
        db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        db.create_table(TableName="Media", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                        AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
        for k, v in (("LV_BUCKET", DBUCKET), ("LV_ORIGINALS_BUCKET", OBUCKET), ("LV_LIBRARY_BUCKET", MEDIA), ("LV_JOBS_TABLE", TABLE), ("LV_CREDITS", "launcher"), ("MEDIA_TABLE", "Media"), ("MEDIA_BUCKET", MEDIA),
                     ("DIGEST_GLOBAL_DAILY_USD", "5"), ("DIGEST_USER_DAILY_USD", "3"), ("DIGEST_MAX_ACTIVE", "2"), ("DIGEST_STARTER_WAIT_S", "0"), ("DIGEST_STATE_MACHINE_ARN", "arn:aws:states:us-west-2:123456789012:stateMachine:videomk-qa-lvd"), ("LV_STAGE", "qa")):
            monkeypatch.setenv(k, v)
        lib.reset_clients()
        ops_switches.set_state({})
        t = db.Table(TABLE)
        a = Fake()
        a.s3, a.t, a.sent, a.launcher_calls = s3, t, [], []
        A._clients.clear()
        H._clients.clear()
        A._clients.update({"table": t, "s3": s3, "send": lambda ids: a.sent.extend(ids), "probe": lambda key, size: {"has_video": True, "duration_s": 600.0, "has_audio": True, "width": 1920, "height": 1080, "codec": "h264"}})
        H._clients.update({"table": t, "s3": s3})
        put_item(USER, L1, dur=960, size_b=500_000_000, w=1920, h=1080, vc="h264", aud=True)
        put_item(USER, L2, dur=12.0, size_b=8_000_000, w=1080, h=1920, vc="h264", aud=True)
        put_item(USER, L3, dur=7200, size_b=3_000_000_000, w=1920, h=1080, vc="h264", aud=False)
        put_item(USER, PHOTO, kind="photo", raw=None, dur=None, ext=None)
        put_item(OTHER, OTHERS, dur=600, size_b=1_000_000)

        def lib_item(user, item_id, client=None):
            a.launcher_calls.append((user, item_id))
            return lv_credits.handle({"op": "lv_library_item", "user_id": user, "item_id": item_id})
        monkeypatch.setattr(lvcredits, "library_item", lib_item)
        for u in UP[:120]:
            s3.put_object(Bucket=OBUCKET, Key=f"orig/{USER}/{u}", Body=b"x" * 1000)
        s3.put_object(Bucket=OBUCKET, Key=f"orig/{OTHER}/{UP[0]}", Body=b"y" * 500)
        yield a
        lib.reset_clients()
        ops_switches.set_state(None)
        A._clients.clear()
        H._clients.clear()


@pytest.fixture
def atomic(monkeypatch):
    """moto does not make a conditional write atomic under threads (DynamoDB does: that is the guarantee this code relies on). These tests are about OUR logic under concurrency, so the two conditional writes the start depends on
    (the claim of a row, the money counters) are serialised here the way DynamoDB serialises them."""
    import threading
    lock = threading.Lock()
    put, add = jobs.put_new, DS._add

    def locked(f):
        def w(*a, **k):
            with lock:
                return f(*a, **k)
        return w
    monkeypatch.setattr(jobs, "put_new", locked(put))
    monkeypatch.setattr(DS, "_add", locked(add))


def call(op, user=USER, **kw):
    return A.handler({"op": op, "user_id": user, **kw})


def mark_ready(a, did, user=USER, moments=None, dur=960.0):
    """What the finish stage leaves: the digest document in S3 and the row ready."""
    ms = moments or [{"id": f"m{i}", "start_s": i * 60.0, "end_s": i * 60.0 + 9, "what_is_seen": f"scene {i} of a trip along the coast", "what_is_said": "", "has_speech": False, "score": round(0.3 + i * 0.05, 3), "why": "", "poster_key": ""} for i in range(1, 9)]
    doc = D.build(did, user, D.source_ident("library", L1, 1, dur), {"duration_s": dur, "has_audio": True}, gist="A trip along the coast.", language="", has_speech=False, moments=ms, light=False, cost={"c_digest_usd": 0.04})
    key = D.prefix(user, did) + "digest.json"
    a.s3.put_object(Bucket=DBUCKET, Key=key, Body=D.to_json(doc).encode())
    DS.finish_ready(a.t, did, digest_key=key, moments=len(doc["moments"]), tokens=doc["header"]["tokens"], cost={"c_digest_usd": 0.04, "transcribe_usd": 0.0}, light=False, degraded=False, has_speech=False, language="", duration_s=dur,
                    poster_prefix=D.prefix(user, did) + "poster/")
    return doc


# ------------------------------------------------------------------------------------------------ start
def test_start_for_many_sources_in_one_call_one_bad_source_never_fails_the_others(api):
    r = call("start", sources=[{"ref": "clip", "library_item_id": L2}, {"ref": "trip", "library_item_id": L1}, {"ref": "talk", "library_item_id": L3}, {"ref": "ph", "upload_id": UP[0]},
                               {"ref": "photo", "library_item_id": PHOTO}, {"ref": "gone", "library_item_id": "f0" * 8}, {"ref": "bad", "library_item_id": "xyz"}, {"ref": "both", "library_item_id": L1, "upload_id": UP[0]},
                               {"ref": "nostring"}, "garbage", {"ref": "mine?", "upload_id": "../../etc"}])
    assert r["ok"] is True
    by = {x["ref"]: x for x in r["results"]}
    assert [by[k]["status"] for k in ("clip", "trip", "talk", "ph")] == ["queued"] * 4
    assert by["photo"]["status"] == "not_video" and by["gone"]["status"] == "not_found" and by["bad"]["status"] == "invalid" and by["both"]["status"] == "invalid" and by["nostring"]["status"] == "invalid"
    assert len(r["results"]) == 11 and r["summary"]["new"] == 4 and r["summary"]["errors"] == 7 and len(a_sent(api)) == 4
    assert by["clip"]["light"] is True and by["trip"]["light"] is False and all(by[k]["digest_id"] and D.ID_RE.match(by[k]["digest_id"]) for k in ("clip", "trip", "talk", "ph"))
    assert len({by[k]["digest_id"] for k in ("clip", "trip", "talk", "ph")}) == 4
    assert by["clip"]["est_usd"] < 0.01 < by["talk"]["est_usd"] and r["summary"]["est_usd"] == pytest.approx(sum(by[k]["est_usd"] for k in ("clip", "trip", "talk", "ph")), abs=1e-3)
    for k in ("clip", "trip", "talk", "ph"):
        row = jobs.get(api.t, by[k]["digest_id"])
        assert row["state"] == "queued" and row["owner"] == USER and "user_id" not in row and row["kind"] == "digest" and row["key"].startswith(("v/", "orig/")) and float(row["cap_usd"]) > 0
    assert "key" not in json.dumps(r) and "bucket" not in json.dumps(r).lower()                      # no storage key or bucket in any answer
    assert api.sent == [by[k]["digest_id"] for k in ("clip", "trip", "talk", "ph")]


def a_sent(a):
    return a.sent


def test_a_source_that_is_not_the_callers_is_not_found_with_the_same_answer_as_a_missing_one(api):
    r = call("start", sources=[{"ref": "theirs", "library_item_id": OTHERS}, {"ref": "nothing", "library_item_id": "99" * 8}, {"ref": "up", "upload_id": ("%032x" % 5000) + ".mp4"}])
    s = [x["status"] for x in r["results"]]
    assert s == ["not_found"] * 3 and set(r["results"][0]) == set(r["results"][1]) == {"ref", "status"}   # nothing tells "yours but..." from "not there"
    assert api.sent == [] and jobs.get(api.t, "x") is None
    # the other person's upload lies in `orig/<other>/`: asked for by this person's token it is `orig/<user>/<id>` which is not there
    r2 = call("start", user=OTHER, sources=[{"ref": "mine", "upload_id": UP[0], "duration_s": 30}])
    assert r2["results"][0]["status"] == "queued"
    did_other = r2["results"][0]["digest_id"]
    # a digest of one person is invisible to another, in status, get and purge
    assert call("status", digest_ids=[did_other])["results"] == [{"digest_id": did_other, "status": "not_found"}]
    assert call("get", digest_ids=[did_other])["results"] == [{"digest_id": did_other, "status": "not_found"}]
    assert call("purge", digest_ids=[did_other]) == {"ok": True, "digests": 0, "files": 0, "skipped_running": 0}
    assert jobs.get(api.t, did_other)["state"] == "queued"
    assert call("status", user=OTHER, digest_ids=[did_other])["results"][0]["status"] == "queued"


def test_the_same_source_asked_again_joins_the_run_and_costs_nothing_new(api):
    r1 = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]
    spent = DS.spent_today(api.t)
    assert r1["status"] == "queued" and r1["charge_usd"] > 0 and spent == pytest.approx(D.estimate_cost(960)["max_usd"], abs=1e-4)
    r2 = call("start", sources=[{"ref": "another-video", "library_item_id": L1}])
    x = r2["results"][0]
    assert x["digest_id"] == r1["digest_id"] and x["status"] == "queued" and x["action"] == "joined" and x["charge_usd"] == 0.0 and r2["summary"]["joined"] == 1 and r2["summary"]["new"] == 0
    assert api.sent == [r1["digest_id"]] and DS.spent_today(api.t) == pytest.approx(spent, abs=1e-9)    # no second message, no second reservation
    r3 = call("start", sources=[{"ref": "x", "library_item_id": L1}, {"ref": "y", "library_item_id": L1}])
    assert [i["digest_id"] for i in r3["results"]] == [r1["digest_id"]] * 2 and api.sent == [r1["digest_id"]]   # twice in one call: one digest


def test_a_second_video_from_the_same_source_is_a_cache_hit_that_costs_nothing(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    spent = DS.spent_today(api.t)
    r = call("start", sources=[{"ref": "b", "library_item_id": L1}])
    x = r["results"][0]
    assert x["status"] == "ready" and x["cached"] is True and x["action"] == "cached" and x["charge_usd"] == 0.0 and x["cost"]["c_digest_usd"] == 0.04 and x["moments"] == 8   # the digest's own cost is shown, this request's is 0
    assert r["summary"]["cached"] == 1 and api.sent == [did] and DS.spent_today(api.t) == pytest.approx(spent, abs=1e-9)
    assert len(api.launcher_calls) == 2                                                               # ownership is looked up on every start, a cache hit included


def test_many_identical_requests_at_the_same_moment_make_ONE_run(api, atomic):
    def go(i):
        return call("start", sources=[{"ref": f"r{i}", "library_item_id": L3}])["results"][0]
    with ThreadPoolExecutor(max_workers=8) as ex:
        rs = list(ex.map(go, range(16)))
    assert len({x["digest_id"] for x in rs}) == 1 and len(api.sent) == 1                              # one queue message, whoever was first
    assert sum(1 for x in rs if x["action"] == "started") == 1 and all(x["status"] == "queued" for x in rs)
    assert DS.spent_today(api.t) == pytest.approx(D.estimate_cost(7200, False)["max_usd"], abs=1e-4)  # one reservation


def test_a_failed_digest_is_restarted_at_most_three_times_and_a_refusal_never(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    for n in range(1, 4):
        DS.finish_failed(api.t, did, "States.TaskFailed", now=time.time() - 3600)
        r = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]
        if n < 3:
            assert r["action"] == "restarted" and r["status"] == "queued" and jobs.get(api.t, did)["attempts"] == n + 1 and api.sent[-1] == did
    assert r["action"] == "failed" and r["status"] == "failed" and r["retryable"] is False and r["charge_usd"] == 0.0     # three tries: no retry loop on paid work
    DS.finish_failed(api.t, did, "DigestRefused", refused=True, reason="policy:unsure")
    d2 = call("start", sources=[{"ref": "b", "library_item_id": L3}])["results"][0]["digest_id"]
    DS.finish_failed(api.t, d2, "DigestRefused", refused=True, reason="policy:unsure")
    x = call("start", sources=[{"ref": "b", "library_item_id": L3}])["results"][0]
    assert x["status"] == "refused" and x["reason"] == "policy:unsure" and x["action"] == "refused" and x["charge_usd"] == 0.0


def test_a_failure_too_soon_after_the_last_one_is_not_tried_again_yet(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    DS.finish_failed(api.t, did, "States.TaskFailed")                                                  # just now
    r = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]
    assert r["action"] == "failed" and r["status"] == "failed" and len(api.sent) == 1


def test_an_expired_digest_is_built_again(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    api.t.update_item(Key={"job_id": did}, UpdateExpression="SET expires_at = :e", ExpressionAttributeValues={":e": "2020-01-01T00:00:00Z"})
    r = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]
    assert r["action"] == "restarted" and r["status"] == "queued" and api.sent == [did, did]


def test_limits_of_one_call_and_malformed_requests(api):
    assert call("start", sources=[])["code"] == "bad_request" and call("start")["code"] == "bad_request" and call("start", sources="x")["code"] == "bad_request"
    assert call("start", sources=[{"library_item_id": L1}] * 501) == {"ok": False, "code": "too_many_sources", "max": 500}
    for bad in ({"op": "start", "user_id": "x", "sources": []}, {"op": "nope", "user_id": USER}, {"op": "start", "user_id": USER, "requestContext": {}, "sources": [{"library_item_id": L1}]}, None, "start", {"op": "start"}):
        assert A.handler(bad)["code"] == "bad_request"                                                # an HTTP-shaped event can never reach an operation
    assert api.sent == []


def test_a_hundred_short_clips_in_one_call_are_all_light_and_cheap(api):
    srcs = [{"ref": f"v{i}", "upload_id": UP[i], "duration_s": 6 + (i % 14)} for i in range(100)]
    t0 = time.time()
    r = call("start", sources=srcs)
    assert time.time() - t0 < 30
    assert r["summary"]["new"] == 100 and len(api.sent) == 100 and all(x["light"] is True and x["status"] == "queued" for x in r["results"])
    assert r["summary"]["est_usd"] < 1.0 and max(x["est_usd"] for x in r["results"]) < 0.01          # 100 clips: well under a dollar
    assert DS.spent_today(api.t) == pytest.approx(sum(D.estimate_cost(s["duration_s"])["max_usd"] for s in srcs), abs=1e-3)


def test_an_upload_without_a_length_is_read_in_place_to_find_it(api):
    seen = []
    A._clients["probe"] = lambda key, size: (seen.append((key, size)), {"has_video": True, "duration_s": 45.0, "has_audio": False, "width": 640, "height": 360, "codec": "h264"})[1]
    r = call("start", sources=[{"ref": "u", "upload_id": UP[3]}])["results"][0]
    assert seen == [(f"orig/{USER}/{UP[3]}", 1000)] and r["status"] == "queued" and r["light"] is False
    row = jobs.get(api.t, r["digest_id"])
    assert float(row["duration_s"]) == 45.0 and row["has_audio"] is False
    A._clients["probe"] = lambda key, size: {"has_video": False, "duration_s": 0}
    assert call("start", sources=[{"ref": "u", "upload_id": UP[4]}])["results"][0]["status"] == "unreadable"
    assert call("start", sources=[{"ref": "u", "upload_id": UP[4], "duration_s": 30}])["results"][0]["status"] == "queued"   # the caller's own length is taken as it is


def test_sources_over_the_limits_are_refused_per_source(api):
    assert call("start", sources=[{"ref": "a", "upload_id": UP[5], "duration_s": 5 * 3600}])["results"][0] == {"ref": "a", "status": "too_long", "max_s": 14400}
    assert call("start", sources=[{"ref": "b", "upload_id": UP[5], "duration_s": 0.4}])["results"][0]["status"] == "unreadable"
    put_item(USER, "09" * 8, dur=3600, size_b=21 * 1024 ** 3)
    assert call("start", sources=[{"ref": "c", "library_item_id": "09" * 8}])["results"][0]["status"] == "too_big"
    put_item(USER, "0a" * 8, dur=None, st="processing")
    r = call("start", sources=[{"ref": "d", "library_item_id": "0a" * 8}])["results"][0]
    assert r["status"] == "not_ready" and r["retry_after_s"] >= 1


def test_when_the_main_stack_cannot_be_reached_the_library_source_is_not_ready_and_the_rest_goes_on(api, monkeypatch):
    def down(user, item, client=None):
        raise lvcredits.CreditsUnavailable("no launcher")
    monkeypatch.setattr(lvcredits, "library_item", down)
    r = call("start", sources=[{"ref": "l", "library_item_id": L1}, {"ref": "u", "upload_id": UP[6], "duration_s": 20}])
    assert [x["status"] for x in r["results"]] == ["not_ready", "queued"] and r["results"][0]["retry_after_s"] == 60


def test_the_ops_switch_stops_new_digests_but_not_the_answers(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    ops_switches.set_state({"stop_video_digest": True})
    assert call("start", sources=[{"library_item_id": L2}]) == {"ok": False, "code": "stopped", "retry_after_s": 300}
    assert call("status", digest_ids=[did])["results"][0]["status"] == "ready" and call("get", digest_ids=[did])["results"][0]["status"] == "ready"
    ops_switches.set_state({"stop_video_digest": "yes"})                                                 # only exactly true stops
    assert call("start", sources=[{"library_item_id": L2}])["ok"] is True


# ------------------------------------------------------------------------------------------------ the day's money
def test_the_global_daily_ceiling_pauses_new_digests_but_a_ready_one_is_still_served(api, monkeypatch):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    monkeypatch.setenv("DIGEST_GLOBAL_DAILY_USD", "0.05")
    r = call("start", sources=[{"ref": "t", "library_item_id": L3}, {"ref": "t2", "upload_id": UP[7], "duration_s": 12}, {"ref": "a", "library_item_id": L1}])
    st = {x["ref"]: x for x in r["results"]}
    assert st["t"]["status"] == "paused" and st["t"]["reason"] == "daily_ceiling_global" and 0 < st["t"]["retry_after_s"] <= 86400
    assert st["a"]["status"] == "ready" and st["a"]["cached"] is True                                    # a cache hit costs nothing, so the ceiling does not touch it
    assert st["t2"]["status"] in ("queued", "paused")
    assert jobs.get(api.t, st["t"]["digest_id"]) is None                                                # a paused source leaves no row
    assert r["summary"]["paused"] >= 1


def test_the_per_person_ceiling_holds_for_that_person_and_gives_the_global_money_back(api, monkeypatch):
    monkeypatch.setenv("DIGEST_USER_DAILY_USD", "0.1")
    r1 = call("start", sources=[{"ref": "t", "library_item_id": L1}])["results"][0]
    assert r1["status"] == "paused" and r1["reason"] == "daily_ceiling_user"                           # a 16-minute video with sound reserves about 0.13 on its own
    assert DS.spent_today(api.t) == pytest.approx(0.0, abs=1e-9)                                        # the global reservation was taken back
    r2 = call("start", sources=[{"ref": "c", "library_item_id": L2}])["results"][0]
    assert r2["status"] == "queued"


def test_a_ceiling_of_zero_means_none(api, monkeypatch):
    monkeypatch.setenv("DIGEST_GLOBAL_DAILY_USD", "0")
    monkeypatch.setenv("DIGEST_USER_DAILY_USD", "0")
    assert call("start", sources=[{"ref": "t", "library_item_id": L3}])["results"][0]["status"] == "queued"


def test_parallel_starts_cannot_pass_the_daily_ceiling_together(api, atomic, monkeypatch):
    monkeypatch.setenv("DIGEST_GLOBAL_DAILY_USD", "0.05")
    one = D.estimate_cost(12)["max_usd"]
    n = int(0.05 / one)

    def go(i):
        return call("start", sources=[{"ref": f"p{i}", "upload_id": UP[10 + i], "duration_s": 12}])["results"][0]["status"]
    with ThreadPoolExecutor(max_workers=8) as ex:
        out = list(ex.map(go, range(n + 6)))
    assert out.count("queued") <= n and out.count("paused") >= 6 and DS.spent_today(api.t) <= 0.05 + 1e-6


# ------------------------------------------------------------------------------------------------ status and get
def test_status_of_a_batch_covers_every_state_and_unknown_ids(api):
    ids = [x["digest_id"] for x in call("start", sources=[{"ref": "a", "library_item_id": L1}, {"ref": "b", "library_item_id": L2}, {"ref": "c", "library_item_id": L3}])["results"]]
    mark_ready(api, ids[0])
    DS.finish_failed(api.t, ids[1], "States.TaskFailed")
    jobs.set_video(api.t, ids[2], "v1", stage="describe", pct=70, status="running")
    jobs.set_job(api.t, ids[2], state="running")
    r = call("status", digest_ids=ids + ["dg" + "0" * 30, "not-an-id"])["results"]
    assert [x["status"] for x in r] == ["ready", "failed", "running", "not_found", "not_found"]
    assert r[0]["moments"] == 8 and r[0]["cost"]["c_digest_usd"] == 0.04 and r[1]["retryable"] is True and r[1]["code"] == "States.TaskFailed" and r[2]["stage"] == "describe" and r[2]["pct"] == 70
    assert call("status", digest_ids=[])["code"] == "bad_request" and call("status", digest_ids=["dg" + "0" * 30] * 501)["code"] == "bad_request"
    many = call("status", digest_ids=[("dg%030x" % i) for i in range(500)])
    assert len(many["results"]) == 500                                                                  # up to 500 in one call


def test_get_by_reference_gives_a_signed_link_to_the_digest_under_the_persons_prefix(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    doc = mark_ready(api, did)
    x = call("get", digest_ids=[did])["results"][0]
    assert x["status"] == "ready" and x["digest_key"] == f"dg/{USER}/{did}/digest.json" and x["url"].startswith("https://") and "Signature" in x["url"] and f"dg/{USER}/{did}/digest.json" in x["url"]
    assert x["url_expires_s"] == 3600 and "digest" not in x and doc["header"]["tokens"] > 0


def test_get_inline_returns_the_digest_cut_to_the_callers_budget(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    doc = mark_ready(api, did)
    full = call("get", digest_ids=[did], inline=True)["results"][0]["digest"]
    assert full["moments"] == doc["moments"] and full["header"]["moments_stored"] == 8
    cut = call("get", digest_ids=[did], inline=True, max_moments=3)["results"][0]["digest"]
    assert len(cut["moments"]) == 3 and cut["header"]["moments"] == 3 and cut["header"]["moments_stored"] == 8 and {m["id"] for m in cut["moments"]} == {"m8", "m7", "m6"}   # the best scored, in time order
    tiny = call("get", digest_ids=[did], inline=True, max_tokens=120)["results"][0]["digest"]
    assert tiny["header"]["tokens"] <= 120 and 1 <= len(tiny["moments"]) < 8
    assert call("get", digest_ids=[did] * 1 + [("dg%030x" % i) for i in range(100)], inline=True)["code"] == "too_many_inline"      # a hundred inline at most
    assert call("get", inline=True)["code"] == "bad_request"


def test_get_never_signs_or_reads_a_key_outside_the_persons_own_prefix(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    api.t.update_item(Key={"job_id": did}, UpdateExpression="SET digest_key = :k", ExpressionAttributeValues={":k": f"dg/{OTHER}/{did}/digest.json"})   # whatever the row says
    for inline in (False, True):
        assert call("get", digest_ids=[did], inline=inline)["results"] == [{"digest_id": did, "status": "not_found"}]


def test_a_digest_the_bucket_already_removed_is_expired_not_an_error(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    api.s3.delete_object(Bucket=DBUCKET, Key=f"dg/{USER}/{did}/digest.json")
    assert call("get", digest_ids=[did], inline=True)["results"][0]["status"] == "expired"
    api.t.update_item(Key={"job_id": did}, UpdateExpression="SET expires_at = :e", ExpressionAttributeValues={":e": "2020-01-01T00:00:00Z"})
    assert call("get", digest_ids=[did])["results"][0]["status"] == "expired"


# ------------------------------------------------------------------------------------------------ estimate, purge
def test_estimate_has_no_side_effect(api):
    r = call("estimate", sources=[{"ref": "clip", "duration_s": 12}, {"ref": "trip", "duration_s": 960, "has_audio": False}, {"ref": "talk", "duration_s": 7200}, {"ref": "bad"}])
    by = {x["ref"]: x for x in r["results"]}
    assert by["clip"]["light"] is True and by["clip"]["moments_cap"] == 1 and by["trip"]["moments_cap"] == 12 and by["trip"]["transcribe_usd"] == 0 and by["talk"]["max_usd"] > by["talk"]["typical_usd"] * 0.99 and by["bad"]["status"] == "invalid"
    assert r["total"]["max_usd"] > 0.7 and api.sent == [] and DS.spent_today(api.t) == 0.0 and call("estimate", sources=[])["code"] == "bad_request"


def test_purge_removes_files_and_rows_of_the_person_only_and_not_a_running_digest(api):
    a = call("start", sources=[{"ref": "a", "library_item_id": L1}, {"ref": "b", "library_item_id": L2}, {"ref": "c", "library_item_id": L3}])["results"]
    ia, ib, ic = (x["digest_id"] for x in a)
    mark_ready(api, ia)
    mark_ready(api, ib)
    api.s3.put_object(Bucket=DBUCKET, Key=f"dg/{USER}/{ib}/poster/m1.jpg", Body=b"jpg")
    other = call("start", user=OTHER, sources=[{"ref": "o", "upload_id": UP[0], "duration_s": 30}])["results"][0]["digest_id"]
    mark_ready(api, other, user=OTHER)
    out = call("purge", ref=L1)
    assert out == {"ok": True, "digests": 1, "files": 1, "skipped_running": 0} and jobs.get(api.t, ia) is None and jobs.get(api.t, ib) is not None
    out = call("purge", all=True)
    assert out["digests"] == 1 and out["skipped_running"] == 1 and out["files"] == 2                      # ib went (2 files); ic is still queued: left alone
    assert jobs.get(api.t, ic) is not None and jobs.get(api.t, other)["state"] == "ready" and f"dg/{OTHER}/{other}/digest.json" in [o["Key"] for o in api.s3.list_objects_v2(Bucket=DBUCKET)["Contents"]]
    assert call("purge")["code"] == "bad_request" and call("purge", ref="a b c")["code"] == "bad_request"


# ------------------------------------------------------------------------------------------------ the global concurrency cap (the starter)
class Sfn:
    def __init__(self):
        self.started, self.fail, self.exists = [], False, False

    def start_execution(self, stateMachineArn, name, input):
        if self.fail:
            raise RuntimeError("boom")
        if self.exists:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "ExecutionAlreadyExists", "Message": "x"}}, "StartExecution")
        self.started.append((name, json.loads(input)))
        return {"executionArn": f"arn:aws:states:us-west-2:123456789012:execution:videomk-qa-lvd:{name}"}

    def describe_execution(self, executionArn):
        return {"status": "FAILED"}


def msgs(ids):
    return {"Records": [{"messageId": f"m{i}", "body": json.dumps({"digest_id": d})} for i, d in enumerate(ids)]}


def queue_many(api, n, offset=20):
    r = call("start", sources=[{"ref": f"v{i}", "upload_id": UP[offset + i], "duration_s": 15} for i in range(n)])
    return [x["digest_id"] for x in r["results"]]


def test_at_most_max_active_digests_run_at_once_and_the_rest_wait_in_the_queue(api):
    ids = queue_many(api, 5)
    sfn = Sfn()
    H._clients["sfn"] = sfn
    out = DH.starter(msgs(ids))
    assert len(sfn.started) == 2 and [f["itemIdentifier"] for f in out["batchItemFailures"]] == ["m2", "m3", "m4"]   # DIGEST_MAX_ACTIVE = 2
    assert DS.active_count(api.t) == 2 and sum(1 for i in ids if jobs.get(api.t, i)["state"] == "running") == 2
    name, inp = sfn.started[0]
    assert name == f"{ids[0]}-a1" and inp["user_id"] == USER and inp["digest"] is True and inp["speech_gate"] is True and inp["credits"] == 0 and inp["key"] == f"orig/{USER}/{UP[20]}" and inp["video_id"] == "v1"
    assert DH.starter(msgs(ids[2:]))["batchItemFailures"] == [{"itemIdentifier": f"m{i}"} for i in range(3)]       # still full: they go back
    DH.light({"op": "fail", "event": {"job_id": ids[0], "user_id": USER, "video_id": "v1", "error": {"Error": "States.TaskFailed", "Cause": "x"}}})   # one ends: its slot is free
    assert DS.active_count(api.t) == 1
    out = DH.starter(msgs(ids[2:]))
    assert len(sfn.started) == 3 and [f["itemIdentifier"] for f in out["batchItemFailures"]] == ["m1", "m2"] and DS.active_count(api.t) == 2


def test_the_starter_drops_what_is_not_queued_survives_a_redelivery_and_gives_the_slot_back_when_it_cannot_start(api):
    ids = queue_many(api, 3)
    sfn = Sfn()
    H._clients["sfn"] = sfn
    jobs.set_job(api.t, ids[1], state="running")                                                         # no longer queued (a duplicate message)
    out = DH.starter({"Records": msgs(ids)["Records"] + [{"messageId": "x1", "body": "not json"}, {"messageId": "x2", "body": json.dumps({"digest_id": "dg" + "0" * 30})}, {"messageId": "x3", "body": json.dumps({"digest_id": "../x"})}]})
    assert [n for n, _ in sfn.started] == [f"{ids[0]}-a1", f"{ids[2]}-a1"] and out == {"batchItemFailures": []}
    ids2 = queue_many(api, 1, offset=60)
    sfn.fail = True
    DS.give_slot(api.t, ids[0])
    DS.give_slot(api.t, ids[2])
    out = DH.starter(msgs(ids2))
    assert out["batchItemFailures"] == [{"itemIdentifier": "m0"}] and DS.active_count(api.t) == 0 and "slot" not in jobs.get(api.t, ids2[0])      # could not start: the slot is back, the message returns
    sfn.fail, sfn.exists = False, True
    out = DH.starter(msgs(ids2))
    assert out == {"batchItemFailures": []} and jobs.get(api.t, ids2[0])["state"] == "running"           # the execution of the first delivery exists: this one is a redelivery


def test_take_slot_is_once_per_digest_and_give_slot_is_once(api):
    ids = queue_many(api, 3)
    assert DS.take_slot(api.t, ids[0]) is True and DS.take_slot(api.t, ids[0]) is True and DS.active_count(api.t) == 1
    assert DS.take_slot(api.t, ids[1]) is True and DS.take_slot(api.t, ids[2]) is False and "slot" not in jobs.get(api.t, ids[2])
    assert DS.give_slot(api.t, ids[0]) is True and DS.give_slot(api.t, ids[0]) is False and DS.active_count(api.t) == 1
    assert DS.take_slot(api.t, "dg" + "9" * 30) is False


# ------------------------------------------------------------------------------------------------ the sweeper and the settle of a bad end
def test_the_sweeper_requeues_lost_messages_fails_stuck_runs_and_repairs_the_slot_counter(api):
    ids = queue_many(api, 4)
    old = time.time() - 3 * 3600
    api.t.update_item(Key={"job_id": ids[0]}, UpdateExpression="SET last_start_at = :o", ExpressionAttributeValues={":o": DS.now_iso(old)})           # queued for 3 hours: its message may be lost
    jobs.set_job(api.t, ids[1], state="running", execution_arn="arn:aws:states:us-west-2:123456789012:execution:videomk-qa-lvd:x")
    api.t.update_item(Key={"job_id": ids[1]}, UpdateExpression="SET last_start_at = :o, slot = :t", ExpressionAttributeValues={":o": DS.now_iso(time.time() - 5 * 3600), ":t": True})   # running 5 hours, no running execution
    api.t.update_item(Key={"job_id": DS.SLOT_ROW}, UpdateExpression="SET n = :n", ExpressionAttributeValues={":n": 7})                              # a counter that drifted
    sent = []
    out = DH.sweep(api.t, Sfn(), sqs_send=sent.append, queued_after_s=3600, running_after_s=4 * 3600)
    assert out["requeued"] == [ids[0]] and sent == [ids[0]] and out["failed"] == [ids[1]]
    assert jobs.get(api.t, ids[1])["state"] == "failed" and "slot" not in jobs.get(api.t, ids[1]) and out["active"] == 0 and DS.active_count(api.t) == 0   # the counter is the number of rows that hold a slot


def test_an_execution_that_ends_badly_is_settled_once(api):
    ids = queue_many(api, 1)
    DS.take_slot(api.t, ids[0])
    jobs.set_job(api.t, ids[0], state="running")
    ev = {"source": "aws.states", "detail": {"name": f"{ids[0]}-a1", "status": "TIMED_OUT"}}
    out = DH.settle(ev)
    assert out["settled"] is True and jobs.get(api.t, ids[0])["state"] == "failed" and jobs.get(api.t, ids[0])["code"] == "States.Timeout" and DS.active_count(api.t) == 0
    assert DH.settle(ev)["settled"] is False                                                             # twice: nothing more happens
    assert DH.settle({"detail": {"name": "garbage"}})["settled"] is False


def test_the_hourly_schedule_runs_the_sweeper(api):
    H._clients["sfn"] = Sfn()
    DH._requeue = lambda did: None
    out = DH.settle({"source": "aws.events", "detail-type": "Scheduled Event"})
    assert set(out) == {"requeued", "failed", "active"}


def test_the_daily_ceiling_can_be_lowered_at_run_time_from_the_ops_item_but_never_raised(api, monkeypatch):
    assert DS.global_daily_usd() == 5.0
    ops_switches.set_state({"digest_global_daily_usd": 0.02})
    assert DS.global_daily_usd() == 0.02
    ops_switches.set_state({"digest_global_daily_usd": 50})
    assert DS.global_daily_usd() == 5.0                                                                  # a switch can only restrict
    ops_switches.set_state({"digest_global_daily_usd": True})
    assert DS.global_daily_usd() == 5.0
    ops_switches.set_state({"digest_global_daily_usd": 0.02})
    r = call("start", sources=[{"ref": "t", "library_item_id": L1}])["results"][0]
    assert r["status"] == "paused" and r["reason"] == "daily_ceiling_global"
    monkeypatch.setenv("DIGEST_GLOBAL_DAILY_USD", "0")
    assert DS.global_daily_usd() == 0.02                                                                 # no ceiling in the stack: the run-time number is the ceiling


def test_the_starter_waits_a_few_seconds_for_a_slot_before_sending_the_message_back(api, monkeypatch):
    ids = queue_many(api, 3, offset=80)
    sfn = Sfn()
    H._clients["sfn"] = sfn
    assert len(DH.starter(msgs(ids[:2]))["batchItemFailures"]) == 0 and DS.active_count(api.t) == 2
    monkeypatch.setenv("DIGEST_STARTER_WAIT_S", "6")
    slept = []

    def nap(s):
        slept.append(s)
        if len(slept) == 2:   # a run ends while the starter waits
            DS.give_slot(api.t, ids[0])
    monkeypatch.setattr(DH.time, "sleep", nap)
    out = DH.starter(msgs(ids[2:]))
    assert out == {"batchItemFailures": []} and slept == [2.0, 2.0] and jobs.get(api.t, ids[2])["state"] == "running" and DS.active_count(api.t) == 2


def test_get_inline_can_add_signed_links_to_the_posters_of_the_moments_shown(api):
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    ms = [{"id": f"m{i}", "start_s": i * 60.0, "end_s": i * 60.0 + 9, "what_is_seen": f"scene {i}", "what_is_said": "", "has_speech": False, "score": 0.1 * i, "why": "", "poster_key": f"dg/{USER}/{did}/poster/m{i}.jpg"} for i in range(1, 4)]
    ms[2]["poster_key"] = f"dg/{OTHER}/{did}/poster/m3.jpg"   # a key that is not under this digest's own prefix is never signed
    mark_ready(api, did, moments=ms)
    x = call("get", digest_ids=[did], inline=True, posters=True)["results"][0]
    assert set(x["poster_urls"]) == {"m1", "m2"} and all("Signature" in u and f"dg/{USER}/{did}/poster/" in u for u in x["poster_urls"].values())
    assert "poster_urls" not in call("get", digest_ids=[did], inline=True)["results"][0]
