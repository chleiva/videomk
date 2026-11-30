"""R262: the credits ledger (common/ledger.py): ONE immutable row per credit movement, written in the same DynamoDB transaction as the wallet change. moto, no model, no AWS."""
import json
import threading

import pytest
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import ledger, plans, pricing, wallet

DAY = 86400
T0 = 1_800_000_000.0   # 2027-01-15 08:00:00 UTC


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("WALLET_DAILY_CREDITS", "2")
    monkeypatch.setenv("LEDGER_ON", "1")
    plans.set_config({})
    yield
    plans.set_config(None)


def rows(aws, user="u", prefix="L#"):
    res = aws.Table("Wallet").query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(prefix))
    return [ledger.decode_row(i) for i in res["Items"]]


def charge_rows(aws, user="u"):
    return [r for r in rows(aws, user) if r["type"] == "charge"]


def mv(video_id="v1", credits=3, **kw):
    result = pricing.price(2, multiplier=1, n_photos=0, model="v2", cfg={"credit_scale": 1})
    m = ledger.Movement.from_price(result, "video", video_id=video_id, **kw)
    m.quoted = credits
    return m


def counters(aws, user="u"):
    return rows(aws, user, "D#")


def total(aws, key, user="u"):
    return sum(d.get(key, 0) for d in counters(aws, user))


def kinds(user, now):
    return {b["kind"]: b["remaining"] for b in wallet.balance(user, now=now)["buckets"]}


def test_a_charge_writes_its_row_pointer_and_counters_in_the_same_transaction(aws):
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 3, now=T0, movement=mv(credits=3))
    assert isinstance(taken, ledger.Takes) and taken.ledgered and taken.mid == "c-v1" and sum(x["n"] for x in taken) == 3
    r = charge_rows(aws)[0]
    assert (r["credits"], r["committed"], r["scale"], r["status"], r["video_id"], r["mid"]) == (-3, 3, 1, "making", "v1", "c-v1")
    assert r["bal"] == 2 and r["bal_kinds"] == {"signup": 2} and r["buckets"] == [{"kind": "signup", "n": 3}]
    assert r["lines"][0]["key"] == "video" and r["lines"][0]["quantity"] == 2 and r["model"] == "v2" and r["minutes"] == 2
    assert ledger.pointer("u", "c-v1") == r["sk"]
    d = counters(aws)[0]
    assert (d["used"], d["videos"], d["minutes"], d["u_video"], d["scale"]) == (3, 1, 2, 3, 1) and d["sk"].startswith("D#2027-01-15#s1") and d["ttl"] > T0 + 700 * DAY
    assert r["ttl"] > T0 + 700 * DAY   # 25 months
    assert wallet.balance("u", now=T0)["balance"] == 2


def test_balance_after_is_right_across_buckets_and_the_row_names_every_bucket_it_drew_from(aws):
    wallet.balance("u", now=T0)
    now = T0 + DAY
    wallet.grant_paid("u", 10, "txn-1", now=now)
    wallet.charge("u", 8, now=now, movement=mv("v2", 8))   # daily 2 + signup 5 + paid 1
    r = [x for x in charge_rows(aws) if x["video_id"] == "v2"][0]
    assert r["buckets"] == [{"kind": "daily", "n": 2}, {"kind": "signup", "n": 5}, {"kind": "paid", "n": 1}]
    assert r["bal"] == 9 and r["bal_kinds"] == {"paid": 9}
    assert wallet.balance("u", now=now)["balance"] == 9


def test_a_replay_of_the_same_video_is_charged_as_before_and_written_once(aws):
    wallet.balance("u", now=T0)
    first = wallet.charge("u", 1, now=T0, movement=mv(credits=1))
    second = wallet.charge("u", 1, now=T0, movement=mv(credits=1))   # the same movement id: what the launcher does on a replay race, before it refunds
    assert first.ledgered and not getattr(second, "ledgered", False) and len(charge_rows(aws)) == 1
    assert wallet.balance("u", now=T0)["balance"] == 3
    assert wallet.refund("u", second, now=T0) == 1                    # the replay's own refund writes nothing: it was never written
    assert wallet.balance("u", now=T0)["balance"] == 4 and len([r for r in rows(aws) if r["type"] == "return"]) == 0


def test_a_full_return_is_its_own_row_updates_the_charge_rollup_and_is_once_only(aws):
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 3, now=T0, movement=mv(credits=3))
    assert wallet.refund("u", taken, now=T0 + 60) == 3
    assert wallet.refund("u", taken, now=T0 + 120) == 0               # once only, by the return's own pointer: credits are not given twice
    assert wallet.balance("u", now=T0 + 120)["balance"] == 5
    c = charge_rows(aws)[0]
    assert (c["returned"], c["status"], c["reason"], c["returned_at"]) == (3, "returned", "not_started", int(T0 + 60)) and c["rets"][0]["credits"] == 3
    ret = [r for r in rows(aws) if r["type"] == "return"]
    assert len(ret) == 1 and ret[0]["credits"] == 3 and ret[0]["ref"] == "c-v1" and ret[0]["attached"] is True and ret[0]["bal"] == 5 and ret[0]["video_id"] == "v1"
    d = counters(aws)[0]
    assert (d["used"], d["returned"], d["videos"], d["minutes"], d["r_video"]) == (3, 3, 0, 0, 3)   # the whole video is back: it is not a video made


def test_a_partial_return_after_a_cancel_says_stopped_and_keeps_the_video_counted(aws):
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 4, now=T0, movement=mv(credits=4))
    aws.Table("Videos").put_item(Item={"video_id": "v1", "user_id": "u", "charge": json.dumps(taken), "credits_charged": 4})
    item = aws.Table("Videos").get_item(Key={"video_id": "v1"})["Item"]
    assert wallet.refund_video(item, keep=1, reason="cancelled") == 3   # a cancel that keeps 1 credit
    assert wallet.refund_video(item, reason="cancelled") == 0
    c = charge_rows(aws)[0]
    assert (c["returned"], c["status"], c["reason"]) == (3, "stopped", "cancelled")
    assert (total(aws, "used"), total(aws, "returned"), total(aws, "videos")) == (4, 3, 1)       # 1 credit used: still a video made (refund_video returns at the real time: another day's counter)
    assert wallet.balance("u", now=T0)["balance"] == 4                 # 5 - 4 + 3


def test_a_failure_handler_that_cannot_read_the_knobs_still_closes_what_the_launcher_opened(aws, monkeypatch):
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 2, now=T0, movement=mv(credits=2))
    monkeypatch.delenv("LEDGER_ON")                                    # the failure handlers have no knob access: the pointer decides
    aws.Table("Videos").put_item(Item={"video_id": "v1", "user_id": "u", "charge": json.dumps(taken)})
    item = aws.Table("Videos").get_item(Key={"video_id": "v1"})["Item"]
    assert wallet.refund_video(item) == 2
    assert charge_rows(aws)[0]["status"] == "returned" and charge_rows(aws)[0]["reason"] == "failed"


def test_a_return_after_the_bucket_ended_gives_a_make_good_in_the_same_transaction(aws):
    wallet.balance("u", now=T0)
    day2 = T0 + DAY
    taken = wallet.charge("u", 2, now=day2, movement=mv(credits=2))    # the 2 daily credits
    assert wallet.refund("u", taken, now=day2 + DAY) == 2
    assert kinds("u", day2 + DAY)["refund"] == 2
    ret = [r for r in rows(aws) if r["type"] == "return"][0]
    assert ret["buckets"] == [{"kind": "refund", "n": 2}]


def test_grants_write_their_row_in_the_grant_transaction(aws):
    wallet.balance("u", now=T0)                                        # welcome
    wallet.balance("u", now=T0 + DAY)                                  # the day's free credits
    wallet.grant_paid("u", 20, "apple-txn-1", now=T0 + DAY)
    wallet.grant_paid("u", 20, "apple-txn-1", now=T0 + DAY)            # the store notifying twice
    wallet.give_credits("u", 7)
    got = sorted((r["subject"], r["credits"]) for r in rows(aws) if r["type"] == "grant")
    assert got == [("admin", 7), ("daily", 2), ("purchase", 20), ("welcome", 5)]
    total = sum(r["credits"] for r in rows(aws) if r["type"] == "grant")
    assert total == wallet.balance("u", now=T0 + DAY)["balance"] == 34
    last = max((r for r in rows(aws) if r["type"] == "grant"), key=lambda r: r["at_ms"])
    assert last["bal"] > 0 and isinstance(last["bal_kinds"], dict)
    assert sum(1 for r in rows(aws) if r["type"] == "grant") == 4       # the second purchase notification wrote nothing


def test_credits_that_ended_get_one_row_each_once(aws):
    wallet.balance("u", now=T0)                                        # 5 welcome credits for 30 days
    later = T0 + 31 * DAY
    assert ledger.sweep_expired("u", now=later) == 1
    assert ledger.sweep_expired("u", now=later) == 0
    x = [r for r in rows(aws) if r["type"] == "expire"]
    assert len(x) == 1 and x[0]["credits"] == -5 and x[0]["subject"] == "signup" and x[0]["at"] == int(T0 + 30 * DAY)
    assert counters(aws, "u")[-1]["expired"] == 5


def test_an_unlimited_account_gets_a_row_with_charged_zero_and_what_it_would_have_cost(aws):
    wallet.set_unlimited("t")
    assert wallet.charge("t", 12, now=T0, movement=mv("vt", 12)) == []
    r = charge_rows(aws, "t")[0]
    assert (r["credits"], r["committed"], r["would_cost"], r["status"]) == (0, 12, 12, "not_charged") and "bal" not in r
    d = counters(aws, "t")[0]
    assert d["would"] == 12 and d.get("used") is None and d["videos"] == 1
    assert wallet.balance("t", now=T0)["unlimited"] is True


def test_with_the_ledger_off_nothing_is_written_and_the_wallet_is_what_it_was(aws, monkeypatch):
    monkeypatch.setenv("LEDGER_ON", "0")
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 3, now=T0, movement=mv(credits=3))
    assert not isinstance(taken, ledger.Takes) and wallet.refund("u", taken, now=T0) == 3
    assert rows(aws) == [] and rows(aws, prefix="D#") == [] and rows(aws, prefix="LI#") == []
    assert wallet.balance("u", now=T0)["balance"] == 5


def test_the_ledger_row_and_the_wallet_change_are_atomic(aws):
    """A ledger part that cannot be written cancels the bucket updates with it (here: its once-only pointer already exists)."""
    wallet.balance("u", now=T0)
    aws.Table("Wallet").put_item(Item={"user_id": "u", "sk": "LI#c-v1", "row": "L#0000000000000#c-v1", "at": 1})
    live = wallet._live_buckets("u", T0)
    takes = [{"sk": live[0]["sk"], "n": 2}]
    led, _ = ledger.charge_items("u", mv(credits=2), credits=2, takes=takes, all_live=live, now=T0, tz=None)
    bucket = [{"Update": {"TableName": "Wallet", "Key": {"user_id": "u", "sk": live[0]["sk"]}, "UpdateExpression": "SET remaining = remaining - :n", "ExpressionAttributeValues": {":n": 2}}}]
    with pytest.raises(ClientError) as e:
        wallet._tx(bucket + led)
    assert e.value.response["Error"]["Code"] == "TransactionCanceledException"
    assert wallet.balance("u", now=T0)["balance"] == 5 and charge_rows(aws) == [] and total(aws, "used") == 0 and total(aws, "videos") == 0


def test_a_ledger_part_that_cannot_be_written_never_stops_the_charge(aws, monkeypatch):
    wallet.balance("u", now=T0)

    def broken(*a, **k):
        return [{"Put": {"TableName": "Wallet", "Item": {"sk": "no-partition-key"}}}], ledger.Takes()
    monkeypatch.setattr(ledger, "charge_items", broken)
    taken = wallet.charge("u", 2, now=T0, movement=mv(credits=2))      # the money moves, the row is logged as missing
    assert sum(x["n"] for x in taken) == 2 and wallet.balance("u", now=T0)["balance"] == 3 and charge_rows(aws) == []


def test_simultaneous_charges_write_exactly_one_row_each_and_never_overspend(aws):
    wallet.balance("u", now=T0)
    results = []

    def go(i):
        try:
            wallet.charge("u", 2, now=T0, movement=mv(f"vid{i}", 2))
            results.append("ok")
        except wallet.InsufficientCredits:
            results.append("refused")

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 2 and len(charge_rows(aws)) == 2 and wallet.balance("u", now=T0)["balance"] == 1
    assert counters(aws)[0]["used"] == 4


def test_a_retry_attempt_is_its_own_charge_row(aws):
    wallet.balance("u", now=T0)
    a = wallet.charge("u", 1, now=T0, movement=mv(credits=1))
    assert wallet.refund("u", a, now=T0 + 5) == 1
    b = wallet.charge("u", 1, now=T0 + 10, movement=mv(credits=1, attempt=1))   # "Try again": a new attempt of the same video
    assert b.mid == "c-v1-r1" and [r["mid"] for r in sorted(charge_rows(aws), key=lambda r: r["at_ms"])] == ["c-v1", "c-v1-r1"]


def test_a_return_that_straddles_the_x10_flip_stays_in_the_scale_of_each_row(aws):
    """A video charged at scale 1 whose buckets were migrated to scale 10 before it failed: the return is written in scale 10, the charge row's rollup in its own scale 1."""
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 3, now=T0, movement=mv(credits=3))
    t = aws.Table("Wallet")
    for b in t.query(KeyConditionExpression=Key("user_id").eq("u") & Key("sk").begins_with("B#"))["Items"]:
        t.update_item(Key={"user_id": "u", "sk": b["sk"]}, UpdateExpression="SET remaining = :r, credit_scale = :ten", ExpressionAttributeValues={":r": int(b["remaining"]) * 10, ":ten": 10})
    scaled = [{**x, "n": x["n"] * 10} for x in taken]                   # what the migration did to the video's stored breakdown
    assert wallet.refund("u", scaled, now=T0 + 60, ret=ledger.Return("failed", video_id="v1")) == 30
    ret = [r for r in rows(aws) if r["type"] == "return"][0]
    c = charge_rows(aws)[0]
    assert (ret["credits"], ret["scale"]) == (30, 10) and (c["returned"], c["scale"], c["status"]) == (3, 1, "returned")
    assert {d["scale"] for d in counters(aws)} == {1, 10}


def test_the_day_counter_follows_the_persons_local_day(aws):
    wallet.balance("u", now=T0)
    wallet.charge("u", 1, now=T0, tz="Pacific/Auckland", movement=mv(credits=1))   # 21:00 on Jan 15 in Auckland (NZDT, UTC+13)
    wallet.charge("u", 1, now=T0 + 6 * 3600, tz="Pacific/Auckland", movement=mv("v9", 1))
    days = sorted(d["day"] for d in counters(aws))
    assert days == ["2027-01-15", "2027-01-16"]


# ======================================================================== the hooks the next slice (grace window, staged cancel, edit pricing) calls
def test_a_paid_edit_is_its_own_row_with_its_own_category_and_never_the_id_of_a_retry(aws):
    wallet.balance("u", now=T0)
    wallet.charge("u", 1, now=T0, movement=mv(credits=1))
    e = wallet.charge("u", 2, now=T0 + 10, movement=ledger.Movement("edit", video_id="v1", edit=1, quoted=2, minutes=None, scale=1))
    assert e.mid == "c-e-v1-1" and sum(x["n"] for x in e) == 2
    r = [x for x in charge_rows(aws) if x["subject"] == "edit"][0]
    assert (r["mid"], r["credits"], r["video_id"], r["status"]) == ("c-e-v1-1", -2, "v1", "making") and "lines" not in r
    assert total(aws, "u_edit") == 2 and total(aws, "edits") == 1 and total(aws, "videos") == 1 and total(aws, "u_video") == 1


def test_several_partial_returns_of_one_charge_each_have_their_own_once_only_id(aws):
    """The staged cancel and a dropped long video both return PART of a charge: `wallet.refund(user, breakdown, ret=Return(reason, charge_id=..., suffix=...))`."""
    wallet.balance("u", now=T0)
    taken = wallet.charge("u", 5, now=T0, movement=mv(credits=5))
    one = [{"sk": taken[0]["sk"], "n": 2}]
    two = [{"sk": taken[0]["sk"], "n": 1}]
    assert wallet.refund("u", one, now=T0 + 10, ret=ledger.Return("part_dropped", charge_id="c-v1", suffix="p1")) == 2
    assert wallet.refund("u", one, now=T0 + 11, ret=ledger.Return("part_dropped", charge_id="c-v1", suffix="p1")) == 0   # the same return again: nothing
    assert wallet.refund("u", two, now=T0 + 20, ret=ledger.Return("lower_use", charge_id="c-v1", suffix="p2")) == 1
    c = charge_rows(aws)[0]
    assert (c["returned"], c["status"], c["reason"]) == (3, "making", "lower_use") and [x["credits"] for x in c["rets"]] == [2, 1]   # a partial return of a running video does not close it
    assert wallet.balance("u", now=T0 + 30)["balance"] == 3
    assert sorted(r["mid"] for r in rows(aws) if r["type"] == "return") == ["r-c-v1-p1", "r-c-v1-p2"]
    assert total(aws, "returned") == 3 and total(aws, "videos") == 1       # still a video made
