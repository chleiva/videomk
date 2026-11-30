"""R262: the backfill script (backend/scripts/ledger_backfill.py): dry run by default, idempotent, reads only the cost fields of a video, rows readable through the usage API. moto fixtures, nothing run on a stage."""
import json
import os
import sys
import time

import pytest
from boto3.dynamodb.conditions import Key

from common import ledger, plans

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import ledger_backfill  # noqa: E402

NOW = time.time()


@pytest.fixture(autouse=True)
def env(monkeypatch):
    plans.set_config({"usage_api_on": True})
    yield
    plans.set_config(None)


def stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def seed(aws):
    v = aws.Table("Videos")
    v.put_item(Item={"video_id": "done1", "user_id": "u", "status": "COMPLETE", "created_at": stamp(NOW - 5 * 86400), "credits_charged": 3, "charge": json.dumps([{"sk": "B#x", "n": 3}]), "duration_s": 130, "title": "SECRET TITLE", "prompt": "SECRET PROMPT"})
    v.put_item(Item={"video_id": "failed1", "user_id": "u", "status": "FAILED", "created_at": stamp(NOW - 4 * 86400), "credits_charged": 2, "charge": json.dumps([{"sk": "B#x", "n": 2}]), "refunded": True, "failed_at": int(NOW - 4 * 86400 + 600)})
    v.put_item(Item={"video_id": "cancelled1", "user_id": "u", "status": "CANCELLED", "created_at": stamp(NOW - 3 * 86400), "credits_charged": 4, "charge": json.dumps([{"sk": "B#x", "n": 4}]), "refunded": True, "kept_credits": 1, "cancelled_at": stamp(NOW - 3 * 86400 + 60)})
    v.put_item(Item={"video_id": "test1", "user_id": "t", "status": "COMPLETE", "created_at": stamp(NOW - 2 * 86400), "credits_charged": 6, "charge": "[]"})
    v.put_item(Item={"video_id": "free0", "user_id": "u", "status": "COMPLETE", "created_at": stamp(NOW - 2 * 86400)})
    v.put_item(Item={"video_id": "old1", "user_id": "u", "status": "COMPLETE", "created_at": stamp(NOW - 900 * 86400), "credits_charged": 1, "charge": "[]"})


def count(aws, prefix="L#"):
    return len(aws.Table("Wallet").query(KeyConditionExpression=Key("user_id").eq("u") & Key("sk").begins_with(prefix))["Items"])


def test_the_default_is_a_dry_run_that_writes_nothing(aws):
    seed(aws)
    c = ledger_backfill.run(aws.Table("Wallet"), aws.Table("Videos"), apply=False, now=NOW, out=lambda *_: None)
    assert (c["videos_seen"], c["to_write"], c["written"], c["skipped"], c["users"], c["credits"], c["returned"]) == (6, 4, 0, 2, 2, 15, 5)   # free0 has no credits, old1 is past the retention
    assert count(aws) == 0 and count(aws, "LI#") == 0 and count(aws, "D#") == 0


def test_apply_writes_rows_pointers_and_counters_once_and_the_usage_api_reads_them(aws, monkeypatch):
    seed(aws)
    c = ledger_backfill.run(aws.Table("Wallet"), aws.Table("Videos"), apply=True, now=NOW, out=lambda *_: None)
    assert c["written"] == 4 and c["already_there"] == 0
    again = ledger_backfill.run(aws.Table("Wallet"), aws.Table("Videos"), apply=True, now=NOW, out=lambda *_: None)
    assert again["written"] == 0 and again["already_there"] == 4          # idempotent
    rows = {r["mid"]: r for r in (ledger.decode_row(i) for i in aws.Table("Wallet").query(KeyConditionExpression=Key("user_id").eq("u") & Key("sk").begins_with("L#"))["Items"])}
    assert set(rows) == {"c-done1", "c-failed1", "r-c-failed1", "c-cancelled1", "r-c-cancelled1"}
    assert rows["c-done1"]["status"] == "done" and rows["c-done1"]["minutes"] == 3 and rows["c-done1"]["credits"] == -3 and rows["c-done1"]["backfilled"] is True
    assert (rows["c-failed1"]["status"], rows["c-failed1"]["returned"], rows["c-failed1"]["reason"]) == ("returned", 2, "failed")
    assert (rows["c-cancelled1"]["status"], rows["c-cancelled1"]["returned"], rows["c-cancelled1"]["reason"]) == ("stopped", 3, "cancelled")   # 1 credit kept
    t = [ledger.decode_row(i) for i in aws.Table("Wallet").query(KeyConditionExpression=Key("user_id").eq("t") & Key("sk").begins_with("L#"))["Items"]][0]
    assert (t["credits"], t["would_cost"], t["status"]) == (0, 6, "not_charged")
    blob = json.dumps(list(rows.values()), default=str)
    assert "SECRET" not in blob                                           # only the cost fields of a video are ever read
    import usage_api
    monkeypatch.setenv("LEDGER_ON", "1")
    status, body = usage_api.activity("u", {})
    assert status == 200 and [i["video_id"] for i in body["items"]] == ["cancelled1", "failed1", "done1"]
    assert [i["net"] for i in body["items"]] == [-1, 0, -3]
    s = usage_api.summary("u", {"period": f"{stamp(NOW - 10 * 86400)[:10]}..{stamp(NOW)[:10]}"}, None)[1]
    assert (s["charged"], s["returned"], s["used"], s["videos"]) == (9, 5, 4, 2)    # done1 and cancelled1 were made; failed1 was not
    assert usage_api.receipt("u", "done1")[1]["itemised"] is False


def test_one_account_only(aws):
    seed(aws)
    c = ledger_backfill.run(aws.Table("Wallet"), aws.Table("Videos"), apply=False, user="t", now=NOW, out=lambda *_: None)
    assert c["to_write"] == 1 and c["users"] == 1
