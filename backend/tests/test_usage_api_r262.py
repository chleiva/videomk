"""R262: GET /users/{id}/usage/{activity, receipt/{id}, summary} (lambdas/usage_api.py, served by the wallet function): dark until the knob, owner only, paging with a signed cursor, receipts with the lines stored at charge time,
summary maths from the day counters, history readable across the x10 flip, unlimited accounts, titles joined at read time, and deletion with the account. moto, no model, no AWS."""
import json

import pytest

import usage_api
import wallet_api
from common import deletion, ledger, plans, pricing, wallet

DAY = 86400
T0 = 1_800_000_000.0   # 2027-01-15 08:00 UTC
A, B = "user-a", "user-b"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("WALLET_DAILY_CREDITS", "2")
    monkeypatch.setenv("LEDGER_ON", "1")
    plans.set_config({"usage_api_on": True})
    yield
    plans.set_config(None)


def ev(user=A, proxy="activity", q=None, path_user=None, authed=True, method="GET", tz=None):
    return {"resource": "/users/{user_id}/usage/{proxy+}", "httpMethod": method, "pathParameters": {"user_id": path_user or user, "proxy": proxy}, "queryStringParameters": q or None,
            "headers": {**({"X-Timezone": tz} if tz else {})}, "requestContext": {"authorizer": {"claims": {"sub": user}}} if authed else {}}


def get(user=A, proxy="activity", q=None, **kw):
    r = wallet_api.handler(ev(user, proxy, q, **kw), None)
    return r["statusCode"], json.loads(r["body"])


def mv(video_id, credits, minutes=2, scale=1, **kw):
    cfg = {"credit_scale": scale, "pricing_model": "v2", "credits_per_output_minute_long": 12.0}
    m = ledger.Movement.from_price(pricing.price(minutes, n_photos=30, cfg=cfg), "video", video_id=video_id, **kw)
    m.quoted = credits
    return m


def make_video(aws, vid, user=A, title=None, status="COMPLETE"):
    aws.Table("Videos").put_item(Item={"video_id": vid, "user_id": user, "status": status, **({"title": title} if title else {}), "prompt": "a private prompt that must not leak"})


def seed(aws, user=A):
    """Three videos over three days: v1 done, v2 stopped (partial return), v3 failed and returned; plus the grants."""
    wallet.grant_paid(user, 100, "txn-seed", now=T0)
    t1 = wallet.charge(user, 5, now=T0 + 100, movement=mv("v1", 5))
    t2 = wallet.charge(user, 8, now=T0 + DAY, movement=mv("v2", 8))
    wallet.refund(user, [{**t2[0], "n": 5}], now=T0 + DAY + 60, ret=ledger.Return("cancelled", charge_id="c-v2"))   # a cancel that returns 5 of the 8
    t3 = wallet.charge(user, 4, now=T0 + 2 * DAY, movement=mv("v3", 4))
    wallet.refund(user, t3, now=T0 + 2 * DAY + 30, ret=ledger.Return("failed", charge_id="c-v3"))
    make_video(aws, "v1", user, title="My trip to Lisbon")
    make_video(aws, "v2", user, title="Cats", status="CANCELLED")
    # v3 was deleted by the person: no video row


# ======================================================================== switches and ownership
def test_it_is_dark_until_the_knob_and_needs_the_owner(aws):
    plans.set_config({})
    assert get()[0] == 404 and get()[1]["code"] == "usage_unavailable"
    plans.set_config({"usage_api_on": True})
    assert get(authed=False)[0] == 401
    assert get(path_user=B)[0] == 403 and get(user=B, path_user=A)[0] == 403
    assert get(proxy="nothing")[0] == 404 and get(proxy="receipt/")[0] == 404 and get(method="POST")[0] == 501
    assert get(proxy="activity", q={"kind": "weird"})[0] == 400 and get(proxy="activity", q={"limit": "x"})[0] == 400
    r = wallet_api.handler({"resource": "/users/{user_id}/wallet", "httpMethod": "GET", "pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}}, None)
    assert r["statusCode"] == 200 and "next_expiry" in json.loads(r["body"])   # the wallet route still answers through the same function


def test_the_wallet_says_what_ends_next(aws):
    wallet.balance(A, now=T0)
    nx = wallet.balance(A, now=T0)["next_expiry"]
    assert nx["kind"] == "signup" and nx["credits"] == 5 and nx["at"].startswith("2027-02-14")   # the 5 welcome credits end 30 days after the first read
    wallet.grant_paid(A, 10, "t", now=T0)
    assert wallet.balance(A, now=T0)["next_expiry"] == nx   # bought credits never end: they are never "next"


# ======================================================================== activity
def test_activity_is_one_row_per_video_newest_first_with_what_came_back_on_the_row(aws):
    seed(aws)
    status, body = get()
    assert status == 200 and body["credit_scale"] == 1 and body["since"]
    charges = [i for i in body["items"] if i["type"] == "charge"]
    assert [i["video_id"] for i in charges] == ["v3", "v2", "v1"]
    by = {i["video_id"]: i for i in charges}
    assert (by["v1"]["credits"], by["v1"]["returned"], by["v1"]["net"], by["v1"]["status"], by["v1"]["title"]) == (-5, 0, -5, "done", "My trip to Lisbon")
    assert (by["v2"]["credits"], by["v2"]["returned"], by["v2"]["net"], by["v2"]["status"], by["v2"]["reason"], by["v2"]["title"]) == (-8, 5, -3, "stopped", "cancelled", "Cats")
    assert (by["v3"]["status"], by["v3"]["net"], by["v3"]["title"], by["v3"]["video_deleted"]) == ("returned", 0, None, True)
    assert not [i for i in body["items"] if i["type"] == "return"]               # a return is on its charge's row, never a line of its own
    grant = [i for i in body["items"] if i["type"] == "grant"]
    assert grant and grant[0]["status"] == "added" and grant[0]["credits"] > 0 and grant[0]["title"] is None
    assert by["v1"]["sub"] == {"minutes": 2, "attachments": 30}
    blob = json.dumps(body)
    assert "private prompt" not in blob                                          # the prompt is never read into the answer, only the title


def test_paging_filters_and_the_signed_cursor(aws):
    seed(aws)
    p1 = get(q={"limit": "2"})[1]
    assert len(p1["items"]) == 2 and p1["next_cursor"]
    p2 = get(q={"limit": "2", "cursor": p1["next_cursor"]})[1]
    seen = [i["id"] for i in p1["items"] + p2["items"]]
    while p2["next_cursor"]:
        p2 = get(q={"limit": "2", "cursor": p2["next_cursor"]})[1]
        seen += [i["id"] for i in p2["items"]]
    assert len(seen) == len(set(seen)) == len(get(q={"limit": "50"})[1]["items"])    # every row exactly once
    assert [i["video_id"] for i in get(q={"kind": "videos"})[1]["items"]] == ["v3", "v2", "v1"]
    assert {i["type"] for i in get(q={"kind": "added"})[1]["items"]} == {"grant"}
    assert [i["video_id"] for i in get(q={"kind": "returned"})[1]["items"]] == ["v3", "v2"]
    assert get(q={"kind": "edits"})[1]["items"] == []
    assert get(q={"cursor": p1["next_cursor"] + "x"})[0] == 400                  # an edited cursor
    assert get(q={"cursor": "not-a-cursor.x"})[0] == 400
    wallet.balance(B, now=T0)
    assert get(user=B, q={"cursor": p1["next_cursor"]})[0] == 400                # another person's cursor is refused


def test_nobody_sees_somebody_elses_rows(aws):
    seed(aws)
    wallet.balance(B, now=T0)
    status, mine_b = get(user=B)
    assert status == 200 and not [i for i in mine_b["items"] if i["type"] == "charge"]
    assert get(user=B, proxy="receipt/v1")[0] == 404 and get(user=B, proxy="receipt/c-v1")[0] == 404          # A's video and A's movement look exactly like nothing
    assert get(user=B, proxy="summary", q={"period": "2027-01"})[1]["used"] == 0


# ======================================================================== receipt
def test_a_receipt_has_the_lines_stored_at_charge_time_and_what_came_back(aws):
    seed(aws)
    status, r = get(proxy="receipt/v2")                                          # by video id
    assert status == 200 and r["id"] == "c-v2" == get(proxy="receipt/c-v2")[1]["id"]
    assert (r["committed"], r["returned"], r["charged"], r["credits"], r["status"], r["title"], r["reason"]) == (8, 5, 3, -8, "stopped", "Cats", "cancelled")
    assert [x["key"] for x in r["lines"]] == ["video", "items"] and r["itemised"] and r["model"] == "v2" and r["rates_version"] and r["number"].startswith("R-")
    assert r["returns"] == [{"id": "r-c-v2", "at": r["returns"][0]["at"], "credits": 5, "reason": "cancelled"}]
    assert r["paid_from"] and sum(x["credits"] for x in r["paid_from"]) == 8 and r["links"]["video"] == {"id": "v2", "exists": True, "status": "CANCELLED"}
    assert get(proxy="receipt/v3")[1]["links"]["video"]["exists"] is False and get(proxy="receipt/v3")[1]["title"] is None
    assert get(proxy="receipt/" + "x" * 300)[0] == 404 and get(proxy="receipt/nope")[0] == 404
    g = get(proxy="receipt/g-ref-txn-seed")[1]
    assert g["type"] == "grant" and g["subject"] == "purchase" and g["lines"] is None and g["itemised"] is False and g["balance_after"] == 105   # 100 bought + the 5 welcome credits


def test_the_latest_attempt_of_a_video_is_its_receipt(aws):
    wallet.grant_paid(A, 50, "t", now=T0)
    a = wallet.charge(A, 3, now=T0 + 10, movement=mv("vv", 3))
    wallet.refund(A, a, now=T0 + 20, ret=ledger.Return("failed", charge_id="c-vv"))
    wallet.charge(A, 3, now=T0 + 30, movement=mv("vv", 3, attempt=1))
    r = get(proxy="receipt/vv")[1]
    assert r["id"] == "c-vv-r1" and r["returned"] == 0 and r["status"] == "making"


def test_history_stays_readable_across_the_x10_flip(aws):
    seed(aws)
    before = get()[1]["items"]
    plans.set_config({"usage_api_on": True, "credit_scale": 10})                # the flip: rows keep the scale they were written at, the answer is in the live scale
    after = get()[1]
    assert after["credit_scale"] == 10
    mine = {i["video_id"]: i for i in after["items"] if i["type"] == "charge"}
    assert (mine["v2"]["credits"], mine["v2"]["returned"], mine["v2"]["net"], mine["v2"]["stored_scale"], mine["v2"]["scale"]) == (-80, 50, -30, 1, 10)
    r = get(proxy="receipt/v1")[1]
    assert (r["committed"], r["credit_scale"], r["stored_scale"]) == (50, 10, 1) and r["lines"][0]["rate"] == 10 and r["lines"][0]["credits"] == 20   # 2 minutes at 1 a minute became 2 at 10 a minute
    assert [i["credits"] for i in before if i["type"] == "charge"] == [-4, -8, -5]
    row = ledger.find_charge(A, "c-v1")
    assert row["scale"] == 1 and row["committed"] == 5                         # the stored row itself is never rewritten


# ======================================================================== summary
def test_summary_adds_the_day_counters_by_category_week_and_total(aws):
    seed(aws)
    status, s = get(proxy="summary", q={"period": "2027-01"})
    assert status == 200 and s["period"] == {"from": "2027-01-01", "to": "2027-01-31", "label": "2027-01", "days": 31}
    assert (s["charged"], s["returned"], s["used"], s["videos"], s["minutes"]) == (17, 9, 8, 2, 4)   # v1 5, v2 8 (5 back), v3 4 (all back, not a video made)
    assert s["granted"] >= 100 and s["unlimited"] is False and isinstance(s["left"], int) and s["left"] > 0
    cats = {c["key"]: c["credits"] for c in s["by_category"]}
    assert round(sum(cats.values()), 3) == 8 and set(cats) <= {"video", "items"} and cats["video"] > 0 and cats["items"] > 0
    assert s["granularity"] == "week" and sum(w["used"] for w in s["series"]) == pytest.approx(8) and s["series"][0]["start"] == "2027-01-01"
    d = get(proxy="summary", q={"period": "2027-01-15..2027-01-17"})[1]
    assert d["granularity"] == "day" and [x["start"] for x in d["series"]] == ["2027-01-15", "2027-01-16", "2027-01-17"] and [x["used"] for x in d["series"]] == [5, 3, 0]
    assert get(proxy="summary", q={"period": "2027-02"})[1]["used"] == 0
    assert get(proxy="summary", q={"period": "2027-13"})[0] == 400 and get(proxy="summary", q={"period": "2027-01-10..2027-01-01"})[0] == 400
    assert get(proxy="summary", q={"period": "2020-01-01..2027-01-01"})[0] == 400 and get(proxy="summary", q={"granularity": "hour"})[0] == 400


def test_summary_of_an_unlimited_account_shows_what_it_would_have_cost(aws):
    wallet.set_unlimited(A)
    wallet.charge(A, 12, now=T0, movement=mv("vt", 12))
    wallet.charge(A, 7, now=T0 + 5, movement=mv("vu", 7))
    s = get(proxy="summary", q={"period": "2027-01"})[1]
    assert s["unlimited"] is True and s["left"] is None and s["used"] == 0 and s["would_cost"] == 19 and s["videos"] == 2
    a = get()[1]["items"]
    assert {i["status"] for i in a if i["type"] == "charge"} == {"not_charged"} and sorted(i["would_cost"] for i in a if i["type"] == "charge") == [7, 12] and all(i["credits"] == 0 for i in a if i["type"] == "charge")


def test_a_summary_before_and_after_the_flip_adds_both_scales(aws):
    seed(aws)
    plans.set_config({"usage_api_on": True, "credit_scale": 10})
    s = get(proxy="summary", q={"period": "2027-01"})[1]
    assert s["credit_scale"] == 10 and s["charged"] == 170 and s["used"] == 80


def test_credits_that_ended_show_in_activity_and_summary(aws):
    wallet.balance(A, now=T0)
    plans.set_config({"usage_api_on": True})
    assert ledger.sweep_expired(A, now=T0 + 31 * DAY) == 1
    a = get(q={"kind": "ended"})[1]["items"]
    assert len(a) == 1 and a[0]["status"] == "ended" and a[0]["credits"] == -5 and a[0]["subject"] == "signup"


# ======================================================================== deletion and retention
def test_deleting_the_account_removes_every_ledger_row_pointer_and_counter(aws):
    seed(aws)
    wallet.balance(B, now=T0)
    wallet.charge(B, 1, now=T0, movement=mv("vb", 1))
    from boto3.dynamodb.conditions import Key
    t = aws.Table("Wallet")
    count = lambda u, p: len(t.query(KeyConditionExpression=Key("user_id").eq(u) & Key("sk").begins_with(p))["Items"])   # noqa: E731
    assert count(A, "L#") and count(A, "LI#") and count(A, "D#")
    out = deletion.step_wallet(A, deletion.Budget())
    assert out["rows"] > 10 and not (count(A, "L#") or count(A, "LI#") or count(A, "D#") or count(A, "B#"))
    assert count(B, "L#") and count(B, "D#")                                      # nobody else's rows were touched


def test_every_written_row_carries_the_retention_ttl_and_no_free_text(aws):
    seed(aws)
    t = aws.Table("Wallet")
    from boto3.dynamodb.conditions import Key
    items = [i for p in ("L#", "LI#", "D#") for i in t.query(KeyConditionExpression=Key("user_id").eq(A) & Key("sk").begins_with(p))["Items"]]
    assert items and all(int(i["ttl"]) >= T0 + 24 * 30 * DAY for i in items)
    blob = json.dumps(items, default=str)
    assert "Lisbon" not in blob and "private prompt" not in blob and "Cats" not in blob
    allowed = {"user_id", "sk", "mid", "type", "subject", "at", "at_ms", "day", "credits", "committed", "scale", "status", "bal", "bal_kinds", "buckets", "video_id", "job_id", "crid", "model", "rates_version", "res", "minutes",
               "attachments", "lines", "rounding", "quoted", "returned", "returned_at", "reason", "rets", "ref", "attached", "would_cost", "ttl", "plan", "row", "granted", "used", "returned", "videos", "edits", "would", "expired", "day"}
    stray = {k for i in items for k in i if k not in allowed and not k.startswith(("u_", "r_", "w_"))}
    assert not stray, stray


# ======================================================================== the contract the clients code against (docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md section 4)
def test_the_answers_have_exactly_the_documented_fields(aws):
    seed(aws)
    a = get()[1]
    assert set(a) == {"items", "next_cursor", "credit_scale", "kind", "since"}
    charge = [i for i in a["items"] if i["type"] == "charge"][0]
    assert set(charge) == {"id", "at", "day", "type", "subject", "category", "status", "credits", "returned", "net", "video_id", "scale", "stored_scale", "title", "video_deleted", "sub"} | ({"reason"} if "reason" in charge else set())
    grant = [i for i in a["items"] if i["type"] == "grant"][0]
    assert set(grant) == {"id", "at", "day", "type", "subject", "category", "status", "credits", "returned", "net", "video_id", "scale", "stored_scale", "title"}
    r = get(proxy="receipt/v1")[1]
    assert set(r) == {"id", "number", "type", "subject", "at", "status", "title", "video_id", "credit_scale", "stored_scale", "model", "rates_version", "credits", "committed", "returned", "charged", "paid_from", "lines", "rounding", "total",
                      "returns", "reason", "would_cost", "balance_after", "minutes", "attachments", "resolution", "links", "itemised"}
    assert set(r["lines"][0]) >= {"key", "label_key", "quantity", "unit", "per", "rate", "credits"}
    s = get(proxy="summary", q={"period": "2027-01"})[1]
    assert set(s) == {"period", "credit_scale", "used", "charged", "returned", "videos", "minutes", "edits", "granted", "expired", "by_category", "granularity", "series", "unlimited", "left", "next_expiry", "limits"}
    assert set(s["series"][0]) == {"start", "end", "used", "returned", "videos", "open"} and set(s["by_category"][0]) == {"key", "credits"}
