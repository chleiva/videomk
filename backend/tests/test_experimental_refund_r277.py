"""R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund of an experimental video, on the existing `.../videos/{id}/cancel` route with
`{"action": "experimental_refund"}`. Money correctness first: once per account (double tap, two devices, a re-created account), exactly the buckets the video was charged from, the
ledger row of its own reason, a deleted video, a video that cost nothing, the knob, the window, a look that is not experimental, someone else's video.
Fake AWS (moto), no model call, nothing is paid."""
import json
import time
import uuid

import pytest

import capabilities_api
import get_video
from common import deletion, experimental, experimental_refund as xr, free_grants, ledger, plans, wallet
from tests.test_plans import OPEN, USER as PLANS_USER, app_event, body_of
from tests.test_video_retry import USER, _event, _item, env  # noqa: F401  (the fixture)

CANCEL = "/users/{user_id}/videos/{video_id}/cancel"
ITEM = "/users/{user_id}/videos/{video_id}"
OTHER = "u2"
NOW = int(time.time())
DAY = 86400


@pytest.fixture(autouse=True)
def knobs(aws, monkeypatch):
    deletion.set_key(b"k" * 32)
    aws.create_table(TableName="FreeClaims", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("FREE_CLAIMS_TABLE", "FreeClaims")
    monkeypatch.setenv("LEDGER_ON", "0")
    free_grants.set_resource(aws)
    plans.set_config({"experimental_refund_on": True})
    yield
    plans.set_config(None)
    deletion.set_key(None)


def bucket(user, kind, remaining, expires=None, name=None):
    b = wallet._bucket(user, kind, remaining, expires or NOW + 20 * DAY, NOW, name=name)
    return b


def put_buckets(env, user, specs):  # noqa: F811
    """specs: [(kind, still_held, taken_by_the_video)] -> the wallet rows (the video took `taken` out of each) and the video's charge breakdown."""
    t = env.ddb.Table("Wallet")
    charge = []
    for i, (kind, held, taken, *rest) in enumerate(specs):
        expires = rest[0] if rest else (wallet.NEVER if kind == "paid" else NOW + 20 * DAY)
        b = bucket(user, kind, held, expires, name="main" if kind == "paid" else f"t{i}")
        b["granted"] = held + taken
        t.put_item(Item=b)
        if taken:
            charge.append({"sk": b["sk"], "n": taken})
    return charge


def held(env, user=USER):  # noqa: F811
    rows = ledger._all_buckets(user)
    return {b["sk"].split("#")[2] + ":" + b["sk"].split("#")[3]: int(b["remaining"]) for b in rows}


def balance(env, user=USER):  # noqa: F811
    return sum(int(b["remaining"]) for b in ledger._all_buckets(user) if int(b["expires_at"]) > NOW)


def video(env, user=USER, charge=None, look="cartoon", status="COMPLETE", age_days=1.0, **extra):  # noqa: F811
    vid = str(uuid.uuid4())
    charge = charge if charge is not None else []
    item = {"video_id": vid, "user_id": user, "prompt": "a story for kids", "status": status, "created_at": "2026-11-27T02:16:00Z", "title": "Tides", "credits_charged": sum(int(x["n"]) for x in charge),
            "charge": json.dumps(charge), "look": {"applied": look, "chosen": "auto"}, "completed_at": int(NOW - age_days * DAY), "video_uri": "s3://b/k.mp4", **extra}
    env.ddb.Table("Videos").put_item(Item=item)
    return vid


def post(env, vid, user=USER, body=None, email=None, locale=None):  # noqa: F811
    ev = _event(vid, user=user, resource=CANCEL)
    ev["body"] = json.dumps(body if body is not None else {"action": "experimental_refund"})
    if email:
        ev["requestContext"]["authorizer"]["claims"]["email"] = email
    if locale:
        ev["headers"] = {"X-Locale": locale}
    r = env.sl.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def record(env, user=USER):  # noqa: F811
    return env.ddb.Table("Wallet").get_item(Key={"user_id": user, "sk": xr.SK}).get("Item")


# ======================================================================== the refund
def test_a_video_paid_with_plan_and_bought_credits_gets_each_part_back_in_the_bucket_it_came_from(env):  # noqa: F811
    charge = put_buckets(env, USER, [("plan", 4, 3), ("paid", 10, 2)])
    vid = video(env, charge=charge)
    assert balance(env) == 14
    code, body = post(env, vid)
    assert code == 200 and body["ok"] and body["credits"] == 5 and body["already"] is False and body["video_id"] == vid
    assert body["message"] == "Done. 5 credits are back in your balance. Thank you for trying Cartoon while we improve it."
    h = held(env)
    assert h[[k for k in h if k.startswith("plan")][0]] == 7 and h["paid:main"] == 12 and balance(env) == 19
    assert [k for k in h if k.startswith("refund")] == []                      # no make-good bucket: each part went home
    rec = record(env)
    assert rec["video_id"] == vid and int(rec["credits"]) == 5
    row = _item(env, vid)
    assert int(row["exp_refund_credits"]) == 5 and row["status"] == "COMPLETE" and "refunded" not in row   # the video stays; the normal failure refund flag is not touched


def test_the_answer_is_in_spanish_for_a_spanish_request(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 3, 1)]))
    code, body = post(env, vid, locale="es")
    assert code == 200 and body["message"] == "Listo. 1 crédito volvió a tu saldo. Gracias por probar Animado mientras lo mejoramos."


def test_a_double_tap_refunds_once_and_answers_the_same_numbers(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 10, 4)]))
    first = post(env, vid)
    second = post(env, vid)
    assert first[0] == second[0] == 200 and first[1]["credits"] == second[1]["credits"] == 4
    assert first[1]["already"] is False and second[1]["already"] is True
    assert balance(env) == 14                                                    # 10 held + 4 back, once


def test_a_second_video_is_refused_politely_and_costs_nothing_back(env):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 20, 6)])
    a, b = video(env, charge=[{**charge[0], "n": 3}]), video(env, charge=[{**charge[0], "n": 3}])
    assert post(env, a)[0] == 200 and balance(env) == 23
    code, body = post(env, b)
    assert code == 409 and body["code"] == "already_used" and balance(env) == 23
    assert body["message"].startswith("You used your one-time refund for an experimental feature on ") and body["message"].endswith("use credits like any other video.")
    for banned in ("we won't refund", "on you", "already know the quality", "no refund"):
        assert banned not in body["message"].lower()
    code_es, body_es = post(env, b, locale="es")
    assert code_es == 409 and body_es["message"].startswith("Usaste tu devolución única por una función experimental el ")
    assert "exp_refund_at" not in _item(env, b)


def test_two_devices_at_the_same_instant_one_wins(env, monkeypatch):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 20, 6)])
    a, b = video(env, charge=[{**charge[0], "n": 3}]), video(env, charge=[{**charge[0], "n": 3}])
    assert post(env, a)[0] == 200
    real = xr.record
    seen = []

    def stale(user, **kw):   # the second device read the account BEFORE the first one wrote: the transaction's own condition must stop it
        seen.append(1)
        return None if len(seen) == 1 else real(user, **kw)
    monkeypatch.setattr(xr, "record", stale)
    code, body = post(env, b)
    assert code == 409 and body["code"] == "already_used" and len(seen) == 2 and balance(env) == 23
    assert int(record(env)["credits"]) == 3 and record(env)["video_id"] == a


def test_refund_then_delete_the_video_keeps_the_refund_and_the_once_rule(env):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 20, 6)])
    a, b = video(env, charge=[{**charge[0], "n": 3}]), video(env, charge=[{**charge[0], "n": 3}])
    assert post(env, a)[0] == 200 and balance(env) == 23
    r = env.sl.handler(_event(a, method="DELETE", resource=ITEM), None)
    assert r["statusCode"] == 200 and _item(env, a) is None
    assert balance(env) == 23                                                    # deleting a finished video refunds nothing, and takes nothing back
    assert record(env)["video_id"] == a
    assert post(env, b)[0] == 409                                                # the deleted video does not give the person another try
    assert post(env, a)[0] == 404                                                # and there is nothing left to refund again


def test_a_video_deleted_before_the_refund_cannot_be_refunded(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    assert env.sl.handler(_event(vid, method="DELETE", resource=ITEM), None)["statusCode"] == 200
    code, body = post(env, vid)
    assert code == 404 and balance(env) == 5 and record(env) is None


def test_a_delete_that_wins_the_race_stops_the_refund_in_the_same_transaction(env, monkeypatch):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    real = xr._video

    def gone_after_read(video_id):
        out = real(video_id)
        env.ddb.Table("Videos").delete_item(Key={"video_id": video_id})   # the person deletes between the read and the write
        return out
    monkeypatch.setattr(xr, "_video", gone_after_read)
    code, body = post(env, vid)
    assert code == 404 and balance(env) == 5 and record(env) is None


def test_a_video_that_cost_nothing_has_nothing_to_give_back_and_keeps_the_offer_for_another(env):  # noqa: F811
    free = video(env, charge=[])
    assert post(env, free) [0] == 409 and post(env, free)[1]["code"] == "nothing_to_return"
    assert post(env, free)[1]["message"] == "This video did not use credits, so there is nothing to give back."
    paid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    assert record(env) is None and post(env, paid)[0] == 200                      # the refusal used nothing up


def test_a_late_stop_that_kept_part_of_the_price_only_returns_the_rest(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 6)]), kept_credits=2)
    assert post(env, vid)[1]["credits"] == 4


def test_a_part_already_returned_for_a_dropped_source_is_not_returned_twice(env):  # noqa: F811
    charge = put_buckets(env, USER, [("paid", 5, 6)])
    vid = video(env, charge=charge, parts_returned_takes=json.dumps([{"sk": charge[0]["sk"], "n": 1}]))
    assert post(env, vid)[1]["credits"] == 5


def test_the_knob_off_offers_nothing_and_refuses_politely(env):  # noqa: F811
    plans.set_config({"experimental_refund_on": False})
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "experimental_refund_off" and body["message"] == "Credits back for experimental styles is not available right now."
    assert balance(env) == 5 and record(env) is None
    assert xr.of_item(_item(env, vid)) == {} and xr.status(USER) is None
    plans.set_config({})                                                          # the default is off
    assert plans.config()["experimental_refund_on"] is False and plans.config()["experimental_refund_days"] == 14 and post(env, vid)[0] == 409


def test_outside_the_window_it_is_refused_and_the_knob_moves_the_window(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), age_days=15)
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "window_over" and body["message"].startswith("You can ask for this within 14 days of a video being ready")
    assert xr.of_item(_item(env, vid)) == {}
    plans.set_config({"experimental_refund_on": True, "experimental_refund_days": 30})
    assert xr.of_item(_item(env, vid))["experimental_refund"]["state"] == "offer" and post(env, vid)[0] == 200
    young = video(env, charge=put_buckets(env, "u3", [("paid", 5, 2)]), age_days=13.9, user="u3")
    assert xr.of_item(_item(env, young))["experimental_refund"]["state"] == "offer"


def test_a_video_made_in_a_look_that_is_not_experimental_is_not_refunded(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), look="real")
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "not_experimental" and balance(env) == 5
    plans.set_config({"experimental_refund_on": True, "experimental_looks": []})   # the owner took the label off cartoon: no courtesy for it either
    cartoon = video(env, charge=put_buckets(env, "u3", [("paid", 5, 2)]), user="u3")
    assert post(env, cartoon, user="u3")[1]["code"] == "not_experimental"


def test_a_look_added_to_the_knob_is_refundable_with_its_own_name(env):  # noqa: F811
    plans.set_config({"experimental_refund_on": True, "experimental_looks": ["cartoon", "whiteboard"]})
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), look="whiteboard")
    code, body = post(env, vid)
    assert code == 200 and body["message"] == "Done. 2 credits are back in your balance. Thank you for trying Whiteboard while we improve it."


def test_someone_elses_video_is_not_found_and_nothing_moves(env):  # noqa: F811
    theirs = video(env, user=OTHER, charge=put_buckets(env, OTHER, [("paid", 5, 2)]))
    code, body = post(env, theirs, user=USER)
    assert code == 404 and balance(env, OTHER) == 5 and record(env) is None and record(env, OTHER) is None
    assert post(env, theirs, user=USER, body={"action": "experimental_refund", "preview": True})[0] == 404
    r = env.sl.handler(_event(theirs, user=USER, path_user=OTHER, resource=CANCEL), None)   # the path of another person is a 403 before anything else
    assert r["statusCode"] == 403


def test_a_video_that_is_not_finished_is_not_refunded(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), status="ASSETS_CREATION")
    code, body = post(env, vid)
    assert code == 409 and body["code"] == "not_finished"


def test_a_failed_video_that_was_already_refunded_is_not_refunded_again(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), refunded=True)
    assert post(env, vid)[1]["code"] == "nothing_to_return"


def test_a_bucket_that_ended_is_replaced_by_a_refund_bucket_that_lasts_30_days(env):  # noqa: F811
    charge = put_buckets(env, USER, [("signup", 0, 3, NOW - 100), ("paid", 5, 2)])   # the welcome credits ended during the 14 days
    vid = video(env, charge=charge)
    code, body = post(env, vid)
    assert code == 200 and body["credits"] == 5
    mg = [b for b in ledger._all_buckets(USER) if b["kind"] == "refund"]
    assert len(mg) == 1 and int(mg[0]["remaining"]) == 3 and NOW + 30 * DAY <= int(mg[0]["expires_at"]) <= int(time.time()) + 30 * DAY + 5
    assert balance(env) == 5 + 2 + 3


def test_a_recreated_account_with_the_same_sign_in_cannot_get_a_second_refund(env):  # noqa: F811
    a = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    assert post(env, a, email="Ana.Perez+x@gmail.com")[0] == 200
    rows = env.ddb.Table("FreeClaims").scan()["Items"]
    assert len(rows) == 1 and rows[0]["pk"].startswith("x#") and "gmail" not in json.dumps(rows, default=str) and "u1" not in json.dumps(rows, default=str)   # a salted hash, no address, no account id
    env.ddb.Table("Wallet").delete_item(Key={"user_id": USER, "sk": xr.SK})            # the account was deleted: its record goes with its partition
    for b in ledger._all_buckets(USER):
        env.ddb.Table("Wallet").delete_item(Key={"user_id": b["user_id"], "sk": b["sk"]})
    b2 = video(env, user=OTHER, charge=put_buckets(env, OTHER, [("paid", 5, 2)]))
    code, body = post(env, b2, user=OTHER, email="anaperez@gmail.com")                 # the new account, the same mailbox (dots and +tag do not make a new person)
    assert code == 409 and body["code"] == "already_used" and balance(env, OTHER) == 5 and record(env, OTHER) is None
    c = video(env, user="u3", charge=put_buckets(env, "u3", [("paid", 5, 2)]))
    assert post(env, c, user="u3", email="someone.else@example.com")[0] == 200         # another person is unaffected


def test_the_status_in_capabilities_and_on_the_video_follows_the_refund(env):  # noqa: F811
    plans.set_config({**OPEN, "experimental_refund_on": True})
    vid = video(env, user=PLANS_USER, charge=put_buckets(env, PLANS_USER, [("paid", 5, 2)]))
    c = body_of(capabilities_api.handler(app_event(user=PLANS_USER), None))["experimental"]
    assert c["refund"] == {"days": 14, "used": None}
    offer = xr.of_item(_item(env, vid))["experimental_refund"]
    assert offer["state"] == "offer" and offer["credits"] == 2 and offer["until"] > time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    code, body = post(env, vid, user=PLANS_USER)
    assert code == 200
    c = body_of(capabilities_api.handler(app_event(user=PLANS_USER), None))["experimental"]
    assert c["refund"]["days"] == 14 and c["refund"]["used"]["credits"] == 2 and c["refund"]["used"]["at"].endswith("Z")
    done = xr.of_item(_item(env, vid))["experimental_refund"]
    assert done["state"] == "refunded" and done["credits"] == 2 and done["at"].endswith("Z")
    plans.set_config({**OPEN})                                                      # the knob off: no field in capabilities
    assert "refund" not in body_of(capabilities_api.handler(app_event(user=PLANS_USER), None))["experimental"]


def test_the_single_video_answer_carries_the_offer(env, monkeypatch):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    monkeypatch.setattr(get_video.boto3, "client", lambda *a, **k: type("S", (), {"generate_presigned_url": lambda self, *a, **k: "https://x"})())
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    ev = {"pathParameters": {"user_id": USER, "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    out = json.loads(get_video.handler(ev, None)["body"])
    assert out["experimental"] is True and out["experimental_refund"]["state"] == "offer" and out["experimental_refund"]["credits"] == 2


def test_preview_changes_nothing_and_says_what_would_come_back(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]))
    code, body = post(env, vid, body={"action": "experimental_refund", "preview": True})
    assert code == 200 and body["available"] is True and body["credits"] == 2 and record(env) is None and balance(env) == 5
    assert post(env, vid)[0] == 200
    code, body = post(env, vid, body={"action": "experimental_refund", "preview": True})
    assert code == 200 and body["available"] is False and body["already"] is True


def test_the_ordinary_cancel_is_untouched(env):  # noqa: F811
    vid = video(env, charge=put_buckets(env, USER, [("paid", 5, 2)]), status="COMPLETE")
    r = env.sl.handler(_event(vid, resource=CANCEL), None)                          # no action: still "not cancellable" for a finished video
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "not_cancellable"


# ======================================================================== the ledger
def ledgered(env, monkeypatch, credits=3, **kw):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    wallet.balance(USER)
    wallet.give_credits(USER, 20)
    vid = str(uuid.uuid4())
    taken = wallet.charge(USER, credits, movement=ledger.Movement("video", video_id=vid, quoted=credits, minutes=2))
    env.ddb.Table("Videos").put_item(Item={"video_id": vid, "user_id": USER, "prompt": "p", "status": "COMPLETE", "created_at": "2026-11-27T02:16:00Z", "look": {"applied": "cartoon"}, "title": "T",
                                          "credits_charged": credits, "charge": json.dumps(taken), "completed_at": NOW - DAY, **kw})
    return vid


def test_the_ledger_gets_one_return_row_of_its_own_reason_and_the_video_stays_counted(env, monkeypatch):  # noqa: F811
    vid = ledgered(env, monkeypatch)
    before = wallet.balance(USER)["balance"]
    code, body = post(env, vid)
    assert code == 200 and wallet.balance(USER)["balance"] == before + 3
    t = env.ddb.Table("Wallet")
    from boto3.dynamodb.conditions import Key
    rows = [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(USER) & Key("sk").begins_with("L#"))["Items"]]
    rets = [r for r in rows if r["type"] == "return"]
    assert len(rets) == 1 and rets[0]["reason"] == "experimental_refund" and rets[0]["credits"] == 3 and rets[0]["mid"] == f"r-c-{vid}-x"
    charge = [r for r in rows if r["type"] == "charge"][0]
    assert charge["returned"] == 3 and charge["rets"][0]["reason"] == "experimental_refund" and charge["status"] != "returned"
    day = [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(USER) & Key("sk").begins_with("D#"))["Items"]]
    assert day[0].get("videos", 0) == 1 and day[0].get("returned") == 3          # the credits are back; the video is still a video that was made
    code2, body2 = post(env, vid)                                                  # a repeat writes no second row
    assert code2 == 200 and body2["already"] is True
    assert len([r for r in [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(USER) & Key("sk").begins_with("L#"))["Items"]] if r["type"] == "return"]) == 1


def test_the_usage_views_call_it_a_goodwill_refund(env, monkeypatch):  # noqa: F811
    import usage_api
    vid = ledgered(env, monkeypatch)
    assert post(env, vid)[0] == 200
    plans.set_config({"experimental_refund_on": True, "usage_api_on": True})
    ev = {"resource": "/users/{user_id}/usage/{proxy+}", "httpMethod": "GET", "pathParameters": {"user_id": USER, "proxy": "activity"}, "headers": {}, "queryStringParameters": {},
          "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    act = json.loads(usage_api.handler(ev, None)["body"])
    row = [r for r in act["items"] if r.get("video_id") == vid][0]
    assert row["goodwill"] is True and row["returned"] == 3 and row["net"] == 0
    ev["pathParameters"]["proxy"] = f"receipt/c-{vid}"
    rec = json.loads(usage_api.handler(ev, None)["body"])
    assert rec["goodwill"] is True and rec["returns"][0]["reason"] == "experimental_refund"


# ======================================================================== the words
def test_the_strings_are_plain_never_blaming_and_have_no_dashes_as_punctuation():
    keys = [k for k in i18n_en() if k.startswith("xref.")]
    assert len(keys) == 12
    for loc in ("en", "es"):
        for k in keys:
            text = i18n_t(k, loc, credits=3, days=14, date="30 Nov 2026", look="Cartoon" if loc == "en" else "Animado", names="Cartoon", n=1)
            low = text.lower()
            assert "{" not in text and " - " not in text and "—" not in text and "–" not in text
            for banned in ("the cost is on you", "we won't refund", "you already know", "no refunds", "no hay reembolsos", "ya conoces la calidad", "corre por tu cuenta"):
                assert banned not in low


def i18n_en():
    from common import i18n
    return i18n.EN


def i18n_t(k, loc, **kw):
    from common import i18n
    return i18n.t(k, loc, **kw)
