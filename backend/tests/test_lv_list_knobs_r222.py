"""R222: the long-video list (GET /long-videos), the per-plan switch `lv_enabled_<plan>` and the per-plan daily limit `lv_jobs_per_day_<plan>`, and the `long_video` block of GET capabilities.
moto only (DynamoDB with the user index, S3), fakes for the launcher and Step Functions: no model, no network, no cost."""
import json
import time
from datetime import datetime, timezone

import boto3
import pytest
from moto import mock_aws

import capabilities_api
import lv_api as A
from common import lv_credits, lv_plan, ops_switches, plans
from lv import credits as lvcredits, jobs
from tests.test_lv_api import BUCKET, FakeLauncher, FakeSfn, RID, SM, UP, facts
from tests.test_plans import OPEN, app_event, give_plan, plans_on  # noqa: F401  (the fixture and helpers of the plans tests)

TABLE = "lv-list-jobs"
ALICE, BOB = "11111111-aaaa-bbbb-cccc-111111111111", "22222222-aaaa-bbbb-cccc-222222222222"
T0 = 1_800_000_000


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Env:
    pass


@pytest.fixture
def lv(monkeypatch):
    """The lv jobs table WITH the user index (as lv_stack.py makes it), a bucket, fake launcher and Step Functions."""
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-west-2")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        db = boto3.resource("dynamodb", region_name="us-west-2")
        db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                        AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}, {"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "created_at", "AttributeType": "S"}],
                        GlobalSecondaryIndexes=[{"IndexName": jobs.USER_INDEX, "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}],
                        BillingMode="PAY_PER_REQUEST")
        monkeypatch.setenv("LV_BUCKET", BUCKET)
        monkeypatch.setenv("LV_JOBS_TABLE", TABLE)
        monkeypatch.setenv("STATE_MACHINE_ARN", SM)
        monkeypatch.delenv("LV_JOBS_PER_DAY", raising=False)
        A._clients.clear()
        sf, la, e = FakeSfn(), FakeLauncher(), Env()
        A._clients.update({"s3": s3, "sfn": sf, "table": db.Table(TABLE)})

        def quote_check(user, videos, tz=None, client=None):   # the launcher's quote_check refuses a plan without long videos (common/lv_credits.py), before any price is computed
            if not e.plan["enabled"]:
                return {"ok": False, "code": "plan_no_long_video", "plan": e.plan["plan"], "requires_plan": e.plan["requires_plan"]}
            return la.quote(user, videos, tz, client)
        monkeypatch.setattr(lvcredits, "quote_check", quote_check)
        monkeypatch.setattr(lvcredits, "reserve", la.reserve)
        monkeypatch.setattr(lvcredits, "settle", la.settle)
        monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts())
        e.plan = {"plan": "pro", "unlimited": False, "enabled": True, "daily_jobs": None, "requires_plan": None}   # what the launcher's lv_plan operation says; tests change it
        monkeypatch.setattr(lvcredits, "plan_info", lambda user, client=None: e.plan)
        ops_switches.set_state({})
        e.s3, e.sf, e.la, e.t = s3, sf, la, db.Table(TABLE)
        yield e
        A._clients.clear()
        ops_switches.set_state(None)


def ev(route, body=None, user=ALICE, query=None, headers=None, path=None):
    return {"routeKey": route, "body": json.dumps(body) if body is not None else None, "headers": headers or {}, "pathParameters": path or {}, "queryStringParameters": query,
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": user}}}} if user else {}}


def call(route, body=None, **kw):
    r = A.handler(ev(route, body, **kw))
    return r["statusCode"], (json.loads(r["body"]) if r["body"] else None), r["headers"]


def make_job(e, user, n, state="queued", created=None, **row):
    """A job row as the API writes it, `created` seconds after T0 (a distinct second per job unless told)."""
    jid = jobs.job_id_for(user, f"req-{user[:2]}-{n:04d}")
    r = jobs.new_row(jid, user, [{"video_id": "v1", "key": f"orig/{user}/{UP}", "minutes": 12.0, "cls": "1080p_h264", "has_audio": True, "size_bytes": 5_000_000, "credits": 3, **row.pop("video", {})}],
                     prompt=row.pop("prompt", ""), target_s=None, language="", app_language="en", mixed_languages=False, render=True, locale="en", credits=3, credit_mode="launcher", cap_usd=0.4, now=T0 + (n if created is None else created))
    r["state"] = state
    r.update(row)
    assert jobs.put_new(e.t, r)
    return jid


def listing(user=ALICE, **query):
    st, b, h = call("GET /long-videos", user=user, query=query or None)
    return st, b


def walk(user=ALICE, limit=3):
    """Every page of a person's list, in order."""
    pages, cursor = [], None
    for _ in range(60):
        st, b = listing(user, limit=limit, **({"cursor": cursor} if cursor else {}))
        assert st == 200
        pages.append(b)
        cursor = b["next_cursor"]
        if not cursor:
            return pages
    raise AssertionError("the list never ended")


# ================================================================================================= 1. the list
def test_an_empty_list_is_an_empty_page_not_an_error(lv):
    st, b = listing()
    assert st == 200 and b == {"items": [], "next_cursor": None, "limit": 20}


def test_the_list_is_newest_first_in_the_shape_of_the_status_route_and_has_no_cost_or_keys(lv):
    old = make_job(lv, ALICE, 1, video={"name": "holiday.mp4"}, prompt="the key moments")
    new = make_job(lv, ALICE, 2, state="running", vids={"v1": {"stage": "chunks", "pct": 15, "status": "running"}}, stage="chunks")
    st, b = listing()
    assert st == 200 and [i["id"] for i in b["items"]] == [new, old] and b["next_cursor"] is None
    running, queued = b["items"]
    assert running["status"] == "running" and running["stage"] == "chunks" and running["progress"] == [{"video_id": "v1", "stage": "chunks", "pct": 15, "status": "running"}] and running["can_cancel"] is True
    assert running["credits"] == {"reserved": 3, "refunded": 0, "charged": 3} and running["created_at"] == iso(T0 + 2) and running["videos"] == 1 and "eta_seconds_p50" in running
    assert queued["source"] == {"videos": 1, "minutes": 12.0, "name": "holiday.mp4"} and queued["prompt"] == "the key moments" and "result" not in queued
    assert running["source"] == {"videos": 1, "minutes": 12.0}                           # no name sent: no name shown
    s = json.dumps(b)
    for secret in ("orig/", "cap_usd", "committed", "execution_arn", "usd_", "user_id", ALICE, "margin"):
        assert secret not in s, secret
    one = call("GET /long-videos/{id}", path={"id": new})[1]
    assert all(running[k] == one[k] for k in ("id", "status", "stage", "progress", "credits", "created_at", "videos", "can_cancel", "eta_seconds_p50", "eta_seconds_p90"))      # the same compact answer as the status route


def test_a_finished_job_carries_signed_result_links_a_failed_one_its_error_and_an_old_result_says_it_expired(lv):
    lv.s3.put_object(Bucket=BUCKET, Key="res/j/v1/result.json", Body=b"{}")
    done = make_job(lv, ALICE, 1, state="done", stage="done", vids={"v1": {"stage": "done", "pct": 100, "status": "done", "result_key": "res/j/v1/result.json", "output_key": "res/j/v1/out.mp4"}}, settled=True)
    failed = make_job(lv, ALICE, 2, state="failed", stage="failed", error_code="LvUnreadable", credits_refunded=3, settled=True, vids={"v1": {"stage": "failed", "pct": 0, "status": "failed", "failure_code": "LvUnreadable"}})
    ancient = make_job(lv, ALICE, 3, state="done", stage="done", created=int(time.time() - 40 * 86400) - T0, vids={"v1": {"stage": "done", "pct": 100, "status": "done", "result_key": "res/j/v1/result.json"}}, settled=True)
    st, b = listing()
    by = {i["id"]: i for i in b["items"]}
    assert st == 200 and by[done]["status"] == "done" and by[done]["result"]["expires_in"] == 3600 and by[done]["result"]["videos"][0]["result_url"].startswith("https://") and "summary_video_url" in by[done]["result"]["videos"][0]
    assert by[failed]["status"] == "failed" and by[failed]["error_code"] == "LvUnreadable" and by[failed]["can_retry"] is False and by[failed]["user_message"] and "result" not in by[failed] and by[failed]["credits"]["charged"] == 0
    assert by[ancient]["result"] == {"expired": True, "kept_days": 30}


def test_pagination_walks_every_job_once_newest_first_and_never_ends_with_an_empty_page(lv):
    ids = [make_job(lv, ALICE, n) for n in range(1, 8)]                                  # 7 jobs
    pages = walk(limit=3)
    assert [len(p["items"]) for p in pages] == [3, 3, 1] and pages[-1]["next_cursor"] is None and all(p["next_cursor"] for p in pages[:-1])
    assert [i["id"] for p in pages for i in p["items"]] == list(reversed(ids))
    ids6 = ids[:6]                                                                       # exactly two full pages: the second says there is no more
    lv.t.delete_item(Key={"job_id": ids[6]})
    pages = walk(limit=3)
    assert [len(p["items"]) for p in pages] == [3, 3] and pages[-1]["next_cursor"] is None and [i["id"] for p in pages for i in p["items"]] == list(reversed(ids6))


def test_jobs_created_in_the_same_second_are_not_lost_or_repeated_across_pages(lv):
    ids = [make_job(lv, ALICE, n, created=5) for n in range(1, 8)]                       # one second for all seven
    got = [i["id"] for p in walk(limit=2) for i in p["items"]]
    assert sorted(got) == sorted(ids) and len(set(got)) == 7


def test_the_page_size_defaults_to_20_is_at_most_50_and_garbage_is_refused(lv):
    for n in range(1, 56):
        make_job(lv, ALICE, n)
    assert len(listing()[1]["items"]) == 20 and listing()[1]["limit"] == 20
    st, b = listing(limit="999")
    assert st == 200 and len(b["items"]) == 50 and b["limit"] == 50 and b["next_cursor"]
    rest = listing(limit="50", cursor=b["next_cursor"])[1]
    assert len(rest["items"]) == 5 and rest["next_cursor"] is None
    assert listing(limit="1")[1]["limit"] == 1 and len(listing(limit="1")[1]["items"]) == 1
    for bad in ("0", "-3", "abc", "2.5"):
        assert listing(limit=bad)[0] == 400, bad


def test_a_person_only_ever_sees_their_own_jobs_and_counters_and_uploads_are_not_jobs(lv):
    mine = [make_job(lv, ALICE, n) for n in range(1, 6)]
    theirs = [make_job(lv, BOB, n) for n in range(1, 4)]
    jobs.take_daily(lv.t, ALICE, 5)                                                      # a DAY# counter row and an UP# upload row in the same table: no user_id, never listed
    lv.t.put_item(Item={"job_id": f"UP#{ALICE}#{UP}", "key": "x", "ttl": T0 + 100})
    a = [i["id"] for p in walk(ALICE, limit=2) for i in p["items"]]
    b = [i["id"] for p in walk(BOB, limit=2) for i in p["items"]]
    assert sorted(a) == sorted(mine) and sorted(b) == sorted(theirs) and not set(a) & set(b)
    assert listing("a-person-with-no-jobs")[1]["items"] == []
    assert call("GET /long-videos", user=None)[0] == 401                                  # no token, no list


def test_a_cursor_is_bound_to_the_person_and_cannot_be_edited_or_pointed_at_someone_elses_rows(lv):
    mine = [make_job(lv, ALICE, n) for n in range(1, 7)]
    theirs = [make_job(lv, BOB, n) for n in range(1, 7)]
    cur = listing(ALICE, limit=2)[1]["next_cursor"]
    assert listing(ALICE, limit=2, cursor=cur)[0] == 200
    st, b = listing(BOB, limit=2, cursor=cur)                                            # Alice's cursor in Bob's hands: refused, nothing returned
    assert st == 400 and b["code"] == "bad_cursor" and "items" not in b
    pos, tag = cur.split(".")
    forged_pos = __import__("base64").urlsafe_b64encode(json.dumps({"c": iso(T0 + 100), "j": theirs[0]}).encode()).decode().rstrip("=")      # a position that names Bob's job, Alice's old tag
    for bad in (f"{forged_pos}.{tag}", f"{pos}.{tag[:-2]}AA", f"{pos}x.{tag}", "garbage", "a.b.c", "", ".", "e30." + tag, pos):
        st, b = listing(ALICE, limit=2, cursor=bad) if bad else (400, None)
        assert st == 400, bad
    # even a cursor that passed (the key leaked, say) only positions inside the partition of the token's user: Alice never gets a row of Bob
    got = jobs.list_for_user(lv.t, ALICE, 50, {"created_at": iso(T0 + 100), "job_id": theirs[0]})[0]
    assert {r["user_id"] for r in got} == {ALICE} and {r["job_id"] for r in got} == set(mine)
    # the user is never read from the request: a `user_id` query parameter or header changes nothing
    st, b, _ = call("GET /long-videos", user=ALICE, query={"limit": "50", "user_id": BOB}, headers={"x-user-id": BOB})
    assert st == 200 and {i["id"] for i in b["items"]} == set(mine)


def test_the_cursor_survives_a_new_job_arriving_between_pages(lv):
    ids = [make_job(lv, ALICE, n) for n in range(1, 6)]
    first = listing(limit=2)[1]
    newest = make_job(lv, ALICE, 6)                                                      # started after page 1 was read
    rest = listing(limit=2, cursor=first["next_cursor"])[1]
    assert [i["id"] for i in first["items"]] == [ids[4], ids[3]] and newest not in [i["id"] for i in rest["items"]] and [i["id"] for i in rest["items"]] == [ids[2], ids[1]]


def test_the_list_speaks_the_persons_language_for_a_refused_page(lv):
    r = A.handler({**ev("GET /long-videos", query={"cursor": "nonsense.nonsense"}), "headers": {"x-locale": "es"}})
    assert r["statusCode"] == 400 and "no es válida" in json.loads(r["body"])["message"]


def test_a_started_job_shows_in_the_list_with_the_name_the_app_sent(lv):
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP, "name": "  Family \n trip 2026.mp4 "}], "client_request_id": RID})
    assert st == 202
    items = listing()[1]["items"]
    assert [i["id"] for i in items] == [b["id"]] and items[0]["source"]["name"] == "Family trip 2026.mp4" and items[0]["status"] == "queued"
    st, b2, _ = call("POST /long-videos", {"videos": [{"upload_id": UP, "name": "x" * 500}], "client_request_id": "client-request-0002"})
    assert {i["id"]: i for i in listing()[1]["items"]}[b2["id"]]["source"]["name"] == "x" * 120
    assert call("POST /long-videos", {"videos": [{"upload_id": UP, "name": 7}], "client_request_id": "client-request-0003"})[0] == 202   # a name that is not text is ignored, not an error


# ================================================================================================= 2. the plan switch
def test_a_plan_without_long_videos_sees_no_price_cannot_start_or_resume_and_is_charged_nothing(lv):
    lv.plan = {"plan": "free", "unlimited": False, "enabled": False, "daily_jobs": 2, "requires_plan": "pro"}
    st, b, h = call("POST /long-videos/quote", {"videos": [{"minutes": 4}]})
    assert st == 403 and b["code"] == "plan_no_long_video" and b["feature"] == "long_video" and b["plan"] == "free" and b["requires_plan"] == "pro" and "Pro" in b["message"] and b["can_upgrade"] is False
    assert "credits" not in b and "balance" not in b and h["Content-Language"] == "en"
    assert lv.la.calls == []                                                             # no price was computed
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st == 403 and b["code"] == "plan_no_long_video" and lv.la.calls == [] and lv.sf.started == []
    assert jobs.get(lv.t, jobs.job_id_for(ALICE, RID)) is None and lv.t.scan()["Items"] == []     # no job row, not even a daily counter
    st, b, _ = call("POST /long-videos/{id}/resume", path={"id": jobs.job_id_for(ALICE, RID)})
    assert st == 403 and b["code"] == "plan_no_long_video"
    es = A.handler({**ev("POST /long-videos/quote", {"videos": [{"minutes": 4}]}), "headers": {"x-locale": "es"}})
    assert es["statusCode"] == 403 and "no forman parte de tu plan" in json.loads(es["body"])["message"] and "Pro" in json.loads(es["body"])["message"]


def test_when_no_plan_has_long_videos_the_sentence_names_no_plan_to_buy(lv):
    lv.plan = {"plan": "max", "unlimited": False, "enabled": False, "daily_jobs": 30, "requires_plan": None}
    st, b, _ = call("POST /long-videos/quote", {"videos": [{"minutes": 4}]})
    assert st == 403 and b["requires_plan"] is None and b["message"] == "Long-video summaries are not available right now."


def test_status_list_and_cancel_keep_working_for_a_plan_that_was_switched_off_after_the_job_started(lv):
    jid = make_job(lv, ALICE, 1, state="running", execution_arn="arn:x")
    lv.plan = {"plan": "free", "unlimited": False, "enabled": False, "daily_jobs": 2, "requires_plan": "pro"}
    assert call("GET /long-videos/{id}", path={"id": jid})[0] == 200 and listing()[0] == 200
    assert call("POST /long-videos/{id}/cancel", {}, path={"id": jid})[0] == 200


def test_the_reserve_enforces_the_switch_even_when_the_plan_check_could_not_be_read_and_the_day_count_goes_back(lv, monkeypatch):
    monkeypatch.setattr(lvcredits, "plan_info", lambda user, client=None: None)          # an older launcher or an unreachable one: the old behaviour
    lv.la.reserve_answer = {"ok": False, "code": "plan_no_long_video", "plan": "free", "requires_plan": "pro"}
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st == 403 and b["code"] == "plan_no_long_video" and lv.sf.started == []
    assert jobs.get(lv.t, jobs.job_id_for(ALICE, RID)) is None
    assert lv.t.get_item(Key={"job_id": jobs.day_key(ALICE)}).get("Item", {}).get("n", 0) == 0
    lv.la.reserve_answer = None
    assert call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})[0] == 202      # unknown plan data: the start works as before


def test_the_launcher_side_reads_the_runtime_knobs_per_plan_and_never_holds_an_unlimited_account(plans_on):
    plans_on.ddb.Table("Flags").put_item(Item={"user_id": "staff-1", "unlimited": True})
    give_plan(ALICE, "pro")
    plans.set_config({**OPEN, "lv_enabled_free": False})
    free = lv_credits.handle({"op": "lv_plan", "user_id": BOB})
    assert free["ok"] and free["plan"] == "free" and free["enabled"] is False and free["requires_plan"] == "pro" and free["daily_jobs"] == 2 and free["max_minutes"] == 5.0
    pro = lv_credits.handle({"op": "lv_plan", "user_id": ALICE})
    assert pro["enabled"] is True and pro["plan"] == "pro" and pro["daily_jobs"] == 10 and pro["requires_plan"] is None and pro["max_minutes"] == 30.0
    staff = lv_credits.handle({"op": "lv_plan", "user_id": "staff-1"})
    assert staff["enabled"] is True and staff["unlimited"] is True and staff["daily_jobs"] == 30            # test accounts are not held by the plan table
    q = lv_credits.handle({"op": "lv_quote_check", "user_id": BOB, "videos": [{"minutes": 4}]})
    assert q == {"ok": False, "code": "plan_no_long_video", "plan": "free", "requires_plan": "pro"}         # no quote, no price, no balance
    r = lv_credits.handle({"op": "lv_reserve", "user_id": BOB, "job_id": "j1", "videos": [{"video_id": "v1", "minutes": 4}]})
    assert r["ok"] is False and r["code"] == "plan_no_long_video"
    assert lv_credits.handle({"op": "lv_quote_check", "user_id": ALICE, "videos": [{"minutes": 4}]})["ok"] is True
    plans.set_config({"lv_enabled_pro": False, "lv_enabled_max": False, "lv_enabled_free": False})
    assert lv_credits.handle({"op": "lv_plan", "user_id": ALICE})["requires_plan"] is None and lv_credits.handle({"op": "lv_plan", "user_id": ALICE})["enabled"] is False
    assert lv_credits.handle({"op": "lv_plan", "user_id": "staff-1"})["enabled"] is True
    assert lv_credits.handle({"op": "lv_plan"}) == {"ok": False, "code": "bad_request"}


def test_with_plans_switched_off_long_videos_stay_on_and_the_stack_setting_decides(aws):
    p = lv_credits.handle({"op": "lv_plan", "user_id": "anyone"})
    assert p["ok"] and p["enabled"] is True and p["daily_jobs"] is None and p["plan"] == "pro"
    assert lv_credits.handle({"op": "lv_quote_check", "user_id": "anyone", "videos": [{"minutes": 4}]})["ok"] is True


def test_the_knobs_are_validated_and_documented_like_the_other_plan_knobs():
    for k, default in (("lv_enabled_free", True), ("lv_enabled_pro", True), ("lv_enabled_max", True), ("lv_jobs_per_day_free", 2), ("lv_jobs_per_day_pro", 10), ("lv_jobs_per_day_max", 30)):
        assert plans.clean_config({})[k] == default
    c = plans.clean_config({"lv_enabled_free": "off", "lv_jobs_per_day_pro": 12, "lv_jobs_per_day_max": 0, "lv_jobs_per_day_free": "x"})
    assert c["lv_enabled_free"] is False and c["lv_jobs_per_day_pro"] == 12 and c["lv_jobs_per_day_max"] == 30 and c["lv_jobs_per_day_free"] == 2      # a bad value falls back to the default, knob by knob
    with pytest.raises(ValueError):
        plans._coerce("lv_jobs_per_day_pro", 1001)
    assert plans.rights("pro", plans.clean_config({"lv_enabled_pro": False}))["lv_enabled"] is False and plans.rights("max")["lv_jobs_per_day"] == 30
    assert lv_plan.PLAN_MAX_VIDEO_MIN == {"free": 5.0, "pro": 30.0, "max": 120.0}
    from lv import pricing
    assert pricing.PLAN_MAX_VIDEO_MIN is lv_plan.PLAN_MAX_VIDEO_MIN and pricing.limit_allowed_minutes(30) == lv_plan.limit_allowed_minutes(30) == 31.5


# ================================================================================================= 3. the daily limit by plan
def test_the_daily_limit_follows_the_plan_the_stack_setting_is_only_an_upper_bound(monkeypatch):
    monkeypatch.delenv("LV_JOBS_PER_DAY", raising=False)
    assert [jobs.daily_limit(n) for n in (2, 10, 30)] == [2, 10, 30] and jobs.daily_limit(None) == 10          # unknown plan data: the old default
    monkeypatch.setenv("LV_JOBS_PER_DAY", "5")
    assert [jobs.daily_limit(n) for n in (2, 10, 30)] == [2, 5, 5] and jobs.daily_limit(None) == 5
    monkeypatch.setenv("LV_JOBS_PER_DAY", "junk")
    assert jobs.daily_limit(30) == 30 and jobs.jobs_per_day() == 10


def test_free_gets_two_jobs_a_day_then_429_with_the_reset_time_and_a_sentence_in_the_language(lv):
    lv.plan = {"plan": "free", "unlimited": False, "enabled": True, "daily_jobs": 2, "requires_plan": None}
    assert [call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": f"request-000000{i}"})[0] for i in (1, 2)] == [202, 202]
    st, b, h = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000003"})
    assert st == 429 and b["code"] == "daily_limit" and b["limit"] == 2 and b["plan"] == "free" and "2 long summaries today" in b["message"]
    assert b["resets_at"].endswith("T00:00:00Z") and datetime.strptime(b["resets_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() > time.time()
    assert 60 <= b["resets_in_seconds"] <= 86400 and h["Retry-After"] == str(b["resets_in_seconds"])
    assert jobs.get(lv.t, jobs.job_id_for(ALICE, "request-0000003")) is None and [c[0] for c in lv.la.calls] == ["reserve", "reserve"]     # no job, nothing charged
    es = A.handler({**ev("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000004"}), "headers": {"x-locale": "es"}})
    assert es["statusCode"] == 429 and "límite diario" in json.loads(es["body"])["message"]
    lv.plan = {"plan": "pro", "unlimited": False, "enabled": True, "daily_jobs": 10, "requires_plan": None}
    assert call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000005"})[0] == 202     # the day's count is 2; Pro's limit (10) lets the person on
    assert call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000001"})[0] == 200     # a repeated request is the first job and does not count


def test_max_has_thirty_and_the_stack_setting_caps_it(lv, monkeypatch):
    lv.plan = {"plan": "max", "unlimited": False, "enabled": True, "daily_jobs": 30, "requires_plan": None}
    lv.t.put_item(Item={"job_id": jobs.day_key(ALICE), "n": 29, "ttl": T0})
    assert call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000001"})[0] == 202            # the 30th
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000002"})
    assert st == 429 and b["limit"] == 30
    monkeypatch.setenv("LV_JOBS_PER_DAY", "3")                                           # `-c lvJobsPerDay=3`: below the plan: the stack wins
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000003"}, user=BOB)
    assert st == 202
    for i in (4, 5):
        assert call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": f"request-000000{i}"}, user=BOB)[0] == 202
    st, b, _ = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000006"}, user=BOB)
    assert st == 429 and b["limit"] == 3


# ================================================================================================= 4. capabilities
def caps(user, **kw):
    r = capabilities_api.handler({**app_event(user=user, **kw), "pathParameters": {"user_id": user}}, None)
    assert r["statusCode"] == 200
    return json.loads(r["body"])


def test_capabilities_say_per_plan_whether_to_show_long_videos_and_stay_backward_compatible(plans_on, monkeypatch):
    ops_switches.set_state({})
    c = caps(BOB)                                                                        # a Free account
    lvb = c["long_video"]
    assert lvb["enabled"] is True and lvb["available"] is True and lvb["paused"] is False and lvb["requires_plan"] is None and lvb["max_minutes"] == 5.0 and lvb["max_minutes_allowed"] == 6.5
    assert lvb["daily_jobs"] == 2 and lvb["credits_per_5min"] == 1 and lvb["credit_minutes"] == 5.0 and lvb["max_videos"] == 30 and lvb["max_job_minutes"] == 600.0 and lvb["max_file_gb"] == 20      # R230: was 4; the plan's total of photos and videos
    assert lvb["plans"] == {"free": {"enabled": True, "max_minutes": 5.0, "daily_jobs": 2, "max_videos": 30}, "pro": {"enabled": True, "max_minutes": 30.0, "daily_jobs": 10, "max_videos": 200}, "max": {"enabled": True, "max_minutes": 120.0, "daily_jobs": 30, "max_videos": 500}}
    assert "plan" in c and "video_upload" in c and "lengths" in c                       # everything that was there still is
    give_plan(ALICE, "max")
    assert caps(ALICE)["long_video"]["max_minutes"] == 120.0 and caps(ALICE)["long_video"]["daily_jobs"] == 30
    plans.set_config({**OPEN, "lv_enabled_free": False})     # the owner switches long videos off for Free: no deploy, only the config
    off = caps(BOB)["long_video"]
    assert off["enabled"] is False and off["available"] is False and off["requires_plan"] == "pro" and caps(ALICE)["long_video"]["enabled"] is True
    ops_switches.set_state({"stop_long_video": True})                                    # the owner's pause: enabled stays, available turns false
    paused = caps(ALICE)["long_video"]
    assert paused["enabled"] is True and paused["paused"] is True and paused["available"] is False
    ops_switches.set_state(None)


def test_capabilities_never_hold_a_test_account_back_and_leak_no_cost(plans_on):
    plans_on.ddb.Table("Flags").put_item(Item={"user_id": "staff-1", "unlimited": True})
    plans.set_config({"lv_enabled_free": False, "lv_enabled_pro": False, "lv_enabled_max": False})
    lvb = caps("staff-1")["long_video"]
    assert lvb["enabled"] is True and lvb["max_minutes"] == 120.0
    s = json.dumps(lvb).lower()
    assert "usd" not in s and "cost" not in s and "margin" not in s and "model" not in s
