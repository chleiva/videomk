"""R262: the ledger as the real flows write it: Create (launcher), cancel, failure, the replay of a request id, and the same Create with the ledger off (dark: nothing written, same answer)."""
import json
import uuid

import pytest
from boto3.dynamodb.conditions import Key

from common import ledger, plans, wallet
from generate_video.handlers import mark_failed_handler
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_quote_api import A, create, funded, key_and_config  # noqa: F401  (fixtures)
from tests.test_video_cancel_delete import _body, _cancel, _item, _video, stops  # noqa: F401  (fixtures)
from tests.test_video_retry import USER, env  # noqa: F401  (fixture)


def rows(db, user, prefix="L#"):
    t = db.Table("Wallet")
    return [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(prefix))["Items"]]


# ======================================================================== Create
def test_create_writes_one_charge_row_with_the_lines_of_its_price(launcher, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    plans.set_config({"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12.0})
    funded(A, 1000)
    crid = uuid.uuid4().hex
    status, body = create(launcher, A, target_minutes=2, client_request_id=crid)
    assert status == 202
    charge = [r for r in rows(launcher._dynamodb, A) if r["type"] == "charge"]
    assert len(charge) == 1
    r = charge[0]
    assert r["video_id"] == body["video_id"] and r["crid"] == crid and r["mid"] == f"c-{body['video_id']}" and r["scale"] == 10 and r["model"] == "v2" and r["minutes"] == 2
    assert r["committed"] == 20 == -r["credits"] == r["quoted"] and r["lines"][0]["key"] == "video" and r["lines"][0]["credits"] == 20 and r["status"] == "making"
    row = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": body["video_id"]})["Item"]
    assert int(row["credits_charged"]) == 20
    # the same request id again: the existing job is answered, nothing is charged and nothing is written twice
    status2, body2 = create(launcher, A, target_minutes=2, client_request_id=crid)
    assert (status2, body2["video_id"]) == (202, body["video_id"])
    assert len([x for x in rows(launcher._dynamodb, A) if x["type"] == "charge"]) == 1


def test_create_with_the_ledger_off_writes_nothing_and_charges_the_same(launcher, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "0")
    funded(A, 1000)
    before = wallet.balance(A)["balance"]
    status, body = create(launcher, A, target_minutes=2)
    assert status == 202 and before - wallet.balance(A)["balance"] == 2
    db = launcher._dynamodb
    assert rows(db, A) == [] and rows(db, A, "LI#") == [] and rows(db, A, "D#") == []


def test_create_v1_by_default_has_a_one_line_charge_row_when_the_ledger_is_on(launcher, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    plans.set_config({})
    funded(A, 1000)
    status, body = create(launcher, A, target_minutes=3, resolution="2160p")
    assert status == 202
    r = [x for x in rows(launcher._dynamodb, A) if x["type"] == "charge"][0]
    assert r["committed"] == 9 and r["scale"] == 1 and r["model"] == "v1" and [ln["key"] for ln in r["lines"]] == ["video_4k"] and r["lines"][0]["quantity"] == 3 and r["lines"][0]["rate"] == 3


def test_a_refused_create_leaves_no_row(launcher, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    wallet.balance(A)
    status, _ = create(launcher, A, target_minutes=12, resolution="2160p")   # 36 credits needed, 5 held
    assert status in (402, 403)
    assert [r for r in rows(launcher._dynamodb, A) if r["type"] == "charge"] == []


# ======================================================================== cancel and failure
def _ledgered_video(env, monkeypatch, credits=2, **kw):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    vid = _video(env, credits=0, **kw)
    taken = wallet.charge(USER, credits, movement=ledger.Movement("video", video_id=vid, quoted=credits, minutes=2))
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET charge = :c, credits_charged = :n", ExpressionAttributeValues={":c": json.dumps(taken), ":n": credits})
    return vid


def test_a_cancel_closes_the_charge_row_as_stopped(env, stops, monkeypatch):  # noqa: F811
    vid = _ledgered_video(env, monkeypatch)
    assert _body(_cancel(env, vid))["refunded"] == 2
    c = ledger.find_charge(USER, f"c-{vid}")
    assert (c["status"], c["reason"], int(c["returned"])) == ("stopped", "cancelled", 2)
    assert wallet.balance(USER)["balance"] == 5
    assert _body(_cancel(env, vid))["refunded"] == 0 and int(ledger.find_charge(USER, f"c-{vid}")["returned"]) == 2


def test_a_failure_closes_the_charge_row_as_returned_even_without_the_knob(env, monkeypatch):  # noqa: F811
    vid = _ledgered_video(env, monkeypatch)
    monkeypatch.delenv("LEDGER_ON")   # the failure handler cannot read the knobs
    mark_failed_handler.handler({"video_id": vid, "error": {"Error": "States.TaskFailed", "Cause": "x"}}, None)
    c = ledger.find_charge(USER, f"c-{vid}")
    assert (c["status"], c["reason"], int(c["returned"])) == ("returned", "failed", 2)
    assert wallet.balance(USER)["balance"] == 5


def test_a_video_charged_before_the_ledger_existed_is_returned_as_always(env, stops, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "0")
    vid = _video(env)   # no ledger row
    assert _body(_cancel(env, vid))["refunded"] == 2 and wallet.balance(USER)["balance"] == 5
    assert rows(env.ddb, USER) == []
