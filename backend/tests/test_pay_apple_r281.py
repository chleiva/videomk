"""Apple in-app purchase on the server (R281, docs/PAYMENTS_SLICE3_2026-11-30.md): the adapter, the owner routes, the notification worker and the daily reconcile. moto for DynamoDB, a fake App Store Server
API, REAL signatures from a test CA (the verifier is given that root), no network, no Apple key. Both ledger scales (the `pay` fixture)."""
import json

import pytest

import pay_apple_api
import pay_reconcile
import pay_worker
from common import entitlements, pay_apple, pay_apple_jws, pay_catalog, pay_engine as eng, plans, wallet
from common.pay_stripe import PayError
from tests.pay_apple_ca import TestCA
from tests.pay_fakes import (APPLE_APP_ID, APPLE_BUNDLE, APPLE_MAX_M, APPLE_MAX_Y, APPLE_PRO_M, APPLE_PRO_Y, FakeApple, apple_note, apple_renewal, apple_tx)
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)

NOW = T0 + 60
SECRETS = {"issuer_id": "issuer-1", "key_id": "KEY1234567", "private_key": "unused-in-these-tests", "bundle_id": APPLE_BUNDLE, "app_apple_id": APPLE_APP_ID}
OTID = "1000000000000001"
OTID2 = "2000000000000002"
END = T0 + 30 * DAY


@pytest.fixture(scope="module")
def ca():
    return TestCA()


@pytest.fixture
def a(pay, monkeypatch, ca):
    fake = FakeApple()
    dec = pay_apple.Decoder(pay_apple_jws.JwsVerifier([ca.root_der], clock=lambda: NOW), SECRETS)
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Sandbox")
    monkeypatch.delenv("APPLE_ACCEPT_SANDBOX", raising=False)
    monkeypatch.setattr(pay_apple, "load_secrets", lambda name=None: SECRETS)
    monkeypatch.setattr(pay_apple_api, "_client", fake)
    monkeypatch.setattr(pay_apple_api, "_decoder", dec)
    monkeypatch.setattr(pay_worker, "_apple", fake)
    monkeypatch.setattr(pay_reconcile, "_apple", fake)
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_apple_on": True})
    pay_apple.link_user(USER)
    fake.ca, fake.dec = ca, dec
    return fake


def ent(now=NOW + 10):
    return entitlements.effective(USER, now=now, unlimited=False)


def plan_credits(now=NOW + 10):
    return sum(b["remaining"] for b in wallet.balance(USER, now=now)["buckets"] if b["kind"] == "plan")


def sub(env="Sandbox", otid=OTID):
    return eng.get_sub("apple", pay_apple.sub_id(env, otid))


def buy(a, *, product=APPLE_PRO_M, otid=OTID, token=USER, status=1, renewal=None, **kw):
    tx = apple_tx(product=product, otid=otid, token=token, **kw)
    a.set(tx, status=status, renewal=renewal)
    return tx


def note(a, ntype, subtype=None, *, tx=None, now=NOW, uuid=None, **kw):
    tx = tx or a.subs[("Sandbox", OTID)]["transaction"]
    return pay_worker.process_apple(apple_note(ntype, subtype, tx=tx, uuid=uuid, **kw), a, SECRETS, now=now)


def api_event(action, *, user=USER, path_user=USER, body=None, claims=True, method="POST"):
    ev = {"requestContext": {"http": {"method": method}}, "pathParameters": {"user_id": path_user, "action": action}, "headers": {"accept-language": "en"}, "body": json.dumps(body) if body is not None else None}
    if claims:
        ev["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": user}}}
    return ev


def call(action, **kw):
    r = pay_apple_api.handler(api_event(action, **kw), None)
    return r["statusCode"], json.loads(r["body"])


def signed(a, tx):
    return a.ca.sign(tx)


# ----------------------------------------------------------------------------- the status table (design 3.3), one row each
@pytest.mark.parametrize("status,kw,expect", [
    (1, {}, ("active", "pro", True)),
    (1, {"renewal": apple_renewal(auto=0)}, ("active", "pro", False)),                          # cancelled in Settings: rights until the end of the paid period
    (4, {"renewal": apple_renewal(grace=END + 16 * DAY)}, ("grace", "pro", False)),             # billing grace: the plan stays, no new credits
    (4, {"renewal": apple_renewal()}, ("hold", "free", False)),                                 # grace without an end date: no rights (strict)
    (3, {"renewal": apple_renewal(retry=True)}, ("hold", "free", False)),                       # billing retry without grace
    (2, {}, ("expired", "free", False)),
    (5, {}, ("revoked", "free", False)),
    (1, {"revoked": T0 + DAY}, ("refunded", "free", False)),                                    # the transaction has a revocation date
    (9, {}, ("pending", "free", False)),                                                        # a status we do not know grants nothing
])
def test_every_apple_status_maps_to_the_engines_state_and_rights(a, status, kw, expect):
    kw = dict(kw)
    renewal = kw.pop("renewal", None)
    buy(a, status=status, renewal=renewal, **kw)
    r = note(a, "SUBSCRIBED", "INITIAL_BUY")
    row = sub()
    assert (row["state"], ent()["plan"], bool(row["renews"])) == expect, r
    if expect[0] == "grace":
        assert ent()["state"] == "grace" and plan_credits() > 0
    if expect[1] == "free":
        assert plan_credits() == 0


def test_the_product_id_decides_the_plan_never_the_app(a):
    for product, sku in ((APPLE_PRO_M, "pro_monthly"), (APPLE_PRO_Y, "pro_yearly"), (APPLE_MAX_M, "max_monthly"), (APPLE_MAX_Y, "max_yearly")):
        tx = apple_tx(product=product, otid="9" + sku[:3])
        a.set(tx)
        assert pay_apple.snapshot(a, tx["originalTransactionId"], "Sandbox", now=NOW, user_hint=USER)[0].sku == sku
    tx = apple_tx(product="com.videomk.app.other", otid="9999")
    a.set(tx)
    assert pay_apple.snapshot(a, "9999", "Sandbox", now=NOW, user_hint=USER) == (None, "unknown_product")


# ----------------------------------------------------------------------------- notification mapping, every type and subtype of the design
def test_every_notification_type_of_apples_table_has_an_action():
    table = {"ONE_TIME_CHARGE": "one_time", "SUBSCRIBED": "apply", "DID_RENEW": "apply", "DID_CHANGE_RENEWAL_PREF": "apply", "DID_CHANGE_RENEWAL_STATUS": "apply", "OFFER_REDEEMED": "apply",
             "EXPIRED": "apply", "DID_FAIL_TO_RENEW": "apply", "GRACE_PERIOD_EXPIRED": "apply", "PRICE_INCREASE": "apply", "REFUND": "refund", "REFUND_REVERSED": "reverse", "REFUND_DECLINED": "note",
             "CONSUMPTION_REQUEST": "consumption", "REVOKE": "revoke", "RENEWAL_EXTENDED": "apply", "RENEWAL_EXTENSION": "ignore", "UNCLAIM_SEATS": "ignore", "TEST": "test", "EXTERNAL_PURCHASE_TOKEN": "ignore"}
    for t, act in table.items():
        assert pay_apple.action_for(t, None) == act, t
    assert pay_apple.action_for("REFUND", "SEATS") == "ignore" and pay_apple.action_for("SOMETHING_NEW", None) == "unknown"
    for st in ("INITIAL_BUY", "RESUBSCRIBE"):
        assert pay_apple.action_for("SUBSCRIBED", st) == "apply"


@pytest.mark.parametrize("ntype,subtype,status,renewal,expect", [
    ("SUBSCRIBED", "INITIAL_BUY", 1, None, "active"),
    ("SUBSCRIBED", "RESUBSCRIBE", 1, None, "active"),
    ("DID_RENEW", None, 1, None, "active"),
    ("DID_RENEW", "BILLING_RECOVERY", 1, None, "active"),
    ("DID_FAIL_TO_RENEW", "GRACE_PERIOD", 4, apple_renewal(grace=END + 16 * DAY), "grace"),
    ("DID_FAIL_TO_RENEW", None, 3, apple_renewal(retry=True), "hold"),
    ("GRACE_PERIOD_EXPIRED", None, 3, apple_renewal(retry=True), "hold"),
    ("EXPIRED", "VOLUNTARY", 2, apple_renewal(auto=0, intent=1), "expired"),
    ("EXPIRED", "BILLING_RETRY", 2, apple_renewal(intent=2), "expired"),
    ("EXPIRED", "PRICE_INCREASE", 2, apple_renewal(intent=3), "expired"),
    ("EXPIRED", "PRODUCT_NOT_FOR_SALE", 2, apple_renewal(intent=4), "expired"),
    ("DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_DISABLED", 1, apple_renewal(auto=0), "active"),
    ("DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_ENABLED", 1, None, "active"),
    ("OFFER_REDEEMED", None, 1, None, "active"),
    ("PRICE_INCREASE", "PENDING", 1, apple_renewal(price_increase=0), "active"),
    ("PRICE_INCREASE", "ACCEPTED", 1, apple_renewal(price_increase=1), "active"),
    ("RENEWAL_EXTENDED", None, 1, None, "active"),
])
def test_every_apply_notification_rereads_apple_and_lands_in_the_right_state(a, ntype, subtype, status, renewal, expect):
    buy(a, status=status, renewal=renewal)
    r = note(a, ntype, subtype)
    assert r["status"] == "processed" and r["applied"] and r["type"] == (f"{ntype}/{subtype}" if subtype else ntype)
    assert sub()["state"] == expect
    assert ent()["plan"] == ("pro" if expect in ("active", "grace") else "free")


def test_cancel_then_resume_flips_renews_and_the_price_increase_status_is_kept(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    assert sub()["renews"] is True
    a.subs[("Sandbox", OTID)]["renewal"] = apple_renewal(auto=0)
    note(a, "DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_DISABLED", now=NOW + 5)
    assert sub()["renews"] is False and ent(NOW + 10)["plan"] == "pro" and ent(NOW + 10)["renews"] is False
    a.subs[("Sandbox", OTID)]["renewal"] = apple_renewal(auto=1, price_increase=0)
    note(a, "DID_CHANGE_RENEWAL_STATUS", "AUTO_RENEW_ENABLED", now=NOW + 10)
    assert sub()["renews"] is True and sub()["price_increase"] == 0


def test_a_renewal_extends_the_period_and_keeps_the_anchor_and_a_replay_writes_nothing(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    anchor, credits = entitlements.get(USER)["anchor"], plan_credits()
    t1 = END
    a.set(apple_tx(product=APPLE_PRO_M, otid=OTID, token=USER, txid="1000000000000099", purchase=t1, original=T0, expires=t1 + 30 * DAY))
    note(a, "DID_RENEW", now=t1 + 10)
    row = sub()
    assert row["period_end"] == t1 + 30 * DAY and row["last_order"] == "1000000000000099" and entitlements.get(USER)["anchor"] == anchor == T0
    note(a, "DID_RENEW", now=t1 + 20, uuid="another-uuid")
    assert entitlements.get(USER)["anchor"] == anchor and plan_credits(t1 + 30) >= credits


def test_upgrade_starts_a_new_anchor_at_the_change_and_downgrade_waits_for_the_renewal(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    assert entitlements.get(USER)["anchor"] == T0
    tc = T0 + 10 * DAY                                                            # pro monthly -> max monthly: immediate, same originalTransactionId, a new transaction
    a.set(apple_tx(product=APPLE_MAX_M, otid=OTID, token=USER, txid="1000000000000050", purchase=tc, original=T0, expires=END))
    r = note(a, "DID_CHANGE_RENEWAL_PREF", "UPGRADE", now=tc + 5)
    assert r["state"] == "active" and r["duplicates"] == [] and ent(tc + 10)["plan"] == "max" and entitlements.get(USER)["anchor"] == tc and sub()["sku"] == "max_monthly"
    a.subs[("Sandbox", OTID)]["renewal"] = apple_renewal(product=APPLE_MAX_M, next_product=APPLE_PRO_M)   # max -> pro chosen: waits for the renewal
    note(a, "DID_CHANGE_RENEWAL_PREF", "DOWNGRADE", now=tc + 20)
    assert ent(tc + 30)["plan"] == "max" and sub()["next_product"] == APPLE_PRO_M and entitlements.get(USER)["anchor"] == tc
    a.set(apple_tx(product=APPLE_PRO_M, otid=OTID, token=USER, txid="1000000000000077", purchase=END, original=T0, expires=END + 30 * DAY))
    note(a, "DID_RENEW", now=END + 10)
    assert ent(END + 20)["plan"] == "pro" and entitlements.get(USER)["anchor"] == END and "next_product" not in sub()


def test_monthly_to_yearly_of_the_same_plan_is_an_upgrade(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    tc = T0 + 5 * DAY
    a.set(apple_tx(product=APPLE_PRO_Y, otid=OTID, token=USER, txid="1000000000000060", purchase=tc, original=T0, expires=tc + 365 * DAY))
    note(a, "DID_CHANGE_RENEWAL_PREF", "UPGRADE", now=tc + 5)
    assert entitlements.get(USER)["anchor"] == tc and entitlements.get(USER)["interval"] == "year"


def test_resubscribing_after_expiry_keeps_the_anchor(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    anchor = entitlements.get(USER)["anchor"]
    a.subs[("Sandbox", OTID)]["status"] = 2
    note(a, "EXPIRED", "VOLUNTARY", now=END + 5)
    assert ent(END + 6)["plan"] == "free"
    t2 = END + 20 * DAY
    a.set(apple_tx(product=APPLE_PRO_M, otid=OTID, token=USER, txid="1000000000000088", purchase=t2, original=T0, expires=t2 + 30 * DAY))
    note(a, "SUBSCRIBED", "RESUBSCRIBE", now=t2 + 5)
    assert ent(t2 + 10)["plan"] == "pro" and entitlements.get(USER)["anchor"] == anchor


# ----------------------------------------------------------------------------- refund, revoke, reversal
def test_a_refund_ends_the_plan_claws_back_unused_credits_and_strikes_once(a):
    tx = buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    wallet.charge(USER, 1, now=NOW + 20)
    r = note(a, "REFUND", tx=apple_tx(otid=OTID, token=USER, revoked=T0 + 100), now=NOW + 100)
    assert r["applied"] and r["state"] == "refunded" and ent(NOW + 110)["plan"] == "free" and plan_credits(NOW + 110) == 0 and eng.user_flags(USER)["strikes"] == 1
    note(a, "REFUND", tx=tx, now=NOW + 130, uuid="again")                                    # Apple's repeat: nothing more
    assert eng.user_flags(USER)["strikes"] == 1 and sub()["state"] == "refunded"
    a.subs[("Sandbox", OTID)]["status"] = 1                                                    # a stale "still active" for the refunded order does not undo it
    note(a, "DID_RENEW", now=NOW + 140)
    assert ent(NOW + 150)["plan"] == "free"


def test_a_refund_of_an_older_renewal_changes_nothing_and_seats_are_ignored(a):
    buy(a, txid="1000000000000010")
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    r = note(a, "REFUND", tx=apple_tx(otid=OTID, txid="1000000000000001", token=USER, revoked=T0 + 50), now=NOW + 50)
    assert r["reason"] == "older_order" and ent(NOW + 60)["plan"] == "pro"
    assert note(a, "REFUND", "SEATS", tx=a.subs[("Sandbox", OTID)]["transaction"], now=NOW + 60)["reason"] == "ignored" and ent(NOW + 70)["plan"] == "pro"


def test_a_refund_for_a_subscription_we_never_saw_reads_it_first(a):
    buy(a, revoked=T0 + 50)                                                                     # Apple's read already says refunded
    r = note(a, "REFUND", now=NOW + 50)
    assert r["applied"] is True or r["reason"] == "already_ended"
    assert sub()["state"] in ("refunded",) and ent(NOW + 60)["plan"] == "free"


def test_revoke_ends_the_plan_as_revoked_without_a_strike(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    wallet.charge(USER, 1, now=NOW + 20)
    a.subs[("Sandbox", OTID)]["status"] = 5
    r = note(a, "REVOKE", now=NOW + 100)
    assert r["state"] == "revoked" and ent(NOW + 110)["plan"] == "free" and plan_credits(NOW + 110) == 0 and eng.user_flags(USER).get("strikes", 0) == 0
    note(a, "EXPIRED", "VOLUNTARY", now=NOW + 200, uuid="later")                                 # a later read says expired: the label stays revoked
    assert sub()["state"] == "revoked" and entitlements.get(USER)["state"] == "revoked"


def test_a_reversed_refund_gives_the_plan_and_its_credits_back(a):
    tx = buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    credits = plan_credits()
    note(a, "REFUND", tx=tx, now=NOW + 100)
    assert ent(NOW + 110)["plan"] == "free" and plan_credits(NOW + 110) == 0
    r = note(a, "REFUND_REVERSED", tx=tx, now=NOW + 200)
    assert r["applied"] and ent(NOW + 210)["plan"] == "pro" and plan_credits(NOW + 210) == credits and sub()["state"] == "active"


def test_a_reversal_for_an_unknown_subscription_does_nothing(a):
    buy(a)
    assert note(a, "REFUND_REVERSED", now=NOW)["reason"] == "unknown_subscription" and sub() is None


@pytest.mark.parametrize("ntype,subtype,reason", [("REFUND_DECLINED", None, "noted"), ("CONSUMPTION_REQUEST", None, "consumption_not_built"), ("ONE_TIME_CHARGE", None, "one_time_not_built"),
                                                    ("RENEWAL_EXTENSION", "SUMMARY", "ignored"), ("UNCLAIM_SEATS", None, "ignored"), ("EXTERNAL_PURCHASE_TOKEN", None, "ignored"),
                                                    ("TEST", None, "test"), ("BRAND_NEW_TYPE", None, "unknown_type")])
def test_notifications_that_change_nothing_are_acknowledged_and_counted(a, ntype, subtype, reason):
    buy(a)
    r = note(a, ntype, subtype)
    assert r["status"] == "processed" and r["reason"] == reason and sub() is None and ent()["plan"] == "free" and a.calls == []


# ----------------------------------------------------------------------------- idempotency and ordering
def test_the_same_notification_uuid_twice_is_processed_once(a):
    buy(a)
    first = note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="uuid-1")
    calls = len(a.calls)
    again = note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="uuid-1")
    assert first["status"] == "processed" and again == {"status": "duplicate"} and len(a.calls) == calls


def test_a_failed_read_is_retried_and_then_done_once(a, monkeypatch):
    buy(a)
    boom = {"n": 0}
    real = a.status_of

    def flaky(otid, env):
        boom["n"] += 1
        if boom["n"] == 1:
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        return real(otid, env)
    a.status_of = flaky
    with pytest.raises(PayError):
        note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="u-fail")
    assert eng._get("EVT#apple#u-fail")["status"] == "failed"
    assert note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="u-fail")["status"] == "processed" and ent()["plan"] == "pro"
    assert note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="u-fail") == {"status": "duplicate"}


def test_events_in_any_order_end_where_one_reread_ends(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="n1", now=NOW)
    a.subs[("Sandbox", OTID)].update(status=2)                                                   # it expired; the notifications arrive in the wrong order
    note(a, "EXPIRED", "VOLUNTARY", uuid="n3", now=NOW + 30)
    note(a, "DID_RENEW", uuid="n2", now=NOW + 40)                                                # an OLD renewal message after the expiry
    note(a, "DID_FAIL_TO_RENEW", "GRACE_PERIOD", uuid="n4", now=NOW + 50)
    assert sub()["state"] == "expired" and ent(NOW + 60)["plan"] == "free"
    ref = dict(sub())
    note(a, "EXPIRED", "VOLUNTARY", uuid="n5", now=NOW + 70)
    assert {k: v for k, v in sub().items() if k not in ("updated_at", "snapshot_at")} == {k: v for k, v in ref.items() if k not in ("updated_at", "snapshot_at")}


def test_an_older_snapshot_never_overwrites_a_newer_one(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY", now=NOW + 100)
    a.subs[("Sandbox", OTID)]["status"] = 2
    r = note(a, "EXPIRED", "VOLUNTARY", now=NOW + 50, uuid="late")                               # computed from an older read
    assert r["stale"] is True and sub()["state"] == "active"


def test_a_notification_that_disagrees_with_the_reread_is_counted_and_the_reread_wins(a, capsys):
    buy(a, status=1)
    note(a, "EXPIRED", "VOLUNTARY")
    assert sub()["state"] == "active" and "AppleStateSurprise" in capsys.readouterr().out


# ----------------------------------------------------------------------------- whose purchase it is
def test_a_notification_cannot_create_a_subscription_for_an_account_that_never_opened_the_plans_screen(a):
    eng.table().delete_item(Key={"pk": f"LINK#APPLE#USER#{USER}", "sk": "META"})
    buy(a)
    r = note(a, "SUBSCRIBED", "INITIAL_BUY")
    assert r["reason"] == "unlinked_account" and sub() is None and ent()["plan"] == "free"
    pay_apple.link_user(USER)
    assert note(a, "SUBSCRIBED", "INITIAL_BUY", uuid="second")["applied"] and ent()["plan"] == "pro"


def test_a_token_that_is_not_an_account_or_is_missing_is_dropped(a):
    buy(a, token=None)
    assert note(a, "SUBSCRIBED", "INITIAL_BUY")["reason"] == "no_account_token"
    buy(a, otid=OTID2, token="not-a-uuid")
    assert note(a, "SUBSCRIBED", "INITIAL_BUY", tx=a.subs[("Sandbox", OTID2)]["transaction"], uuid="x2")["reason"] == "no_account_token"
    assert sub() is None and sub(otid=OTID2) is None


def test_a_known_subscription_whose_apple_token_names_another_account_is_dropped(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    a.subs[("Sandbox", OTID)]["transaction"]["appAccountToken"] = OTHER
    r = note(a, "DID_RENEW", uuid="swap")
    assert r["reason"] == "account_mismatch" and sub()["user_id"] == USER and entitlements.get(OTHER) is None


def test_a_purchase_for_an_unknown_apple_transaction_is_dropped(a):
    r = pay_worker.process_apple(apple_note("SUBSCRIBED", "INITIAL_BUY", tx=apple_tx(otid="777", token=USER)), a, SECRETS, now=NOW)
    assert r["reason"] == "unknown_transaction" and sub(otid="777") is None


def test_a_notification_without_a_transaction_is_dropped(a):
    assert pay_worker.process_apple(apple_note("DID_RENEW"), a, SECRETS, now=NOW)["reason"] == "no_transaction"


# ----------------------------------------------------------------------------- verify route
def test_verify_grants_and_a_replay_changes_nothing(a):
    tx = buy(a, product=APPLE_PRO_M)
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 200 and b["result"] == "verified" and b["plan"] == "pro" and b["managed_by"] == "apple"
    assert ent()["source"] == "apple" and plan_credits() > 0
    before, credits = dict(entitlements.get(USER)), plan_credits()
    status, b = call("verify", body={"signed_transactions": [signed(a, tx)]})
    assert status == 200 and b["result"] == "already_granted" and plan_credits() == credits and entitlements.get(USER)["anchor"] == before["anchor"]


def test_what_the_app_signed_is_not_what_decides_apple_is_asked(a):
    tx = apple_tx(product=APPLE_MAX_Y, token=USER)                                              # the app's own transaction says max yearly...
    a.set(apple_tx(product=APPLE_PRO_M, token=USER))                                            # ...Apple's status says pro monthly
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 200 and b["plan"] == "pro" and sub()["sku"] == "pro_monthly"


def test_a_tampered_or_wrongly_signed_transaction_is_refused_before_apple_is_asked(a):
    tx = buy(a)
    bad = a.ca.sign(tx, tamper={"productId": APPLE_MAX_Y})
    other = TestCA("Other").sign(tx)
    for s in (bad, other, "garbage", "a.b.c", ""):
        status, b = call("verify", body={"signed_transaction": s})
        assert status == 400 and b["code"] == "verification_failed"
    assert a.calls == [] and ent()["plan"] == "free" and sub() is None


def test_a_transaction_of_another_account_is_refused_and_nothing_is_granted(a):
    tx = buy(a, token=OTHER)
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 409 and b["code"] == "belongs_to_another_account" and sub() is None and ent()["plan"] == "free" and a.calls == []


def test_a_transaction_with_no_account_token_a_made_up_one_and_an_unsold_product_are_refused(a):
    for kw in ({"token": None}, {"token": "nope"}, {"product": "com.videomk.app.other"}, {"kind": "Consumable"}, {"kind": "Non-Consumable"}):
        tx = apple_tx(otid=OTID, **{"token": USER, **kw})
        a.set(tx)
        status, b = call("verify", body={"signed_transaction": signed(a, tx)})
        assert status == 400 and b["code"] == "verification_failed", kw
    assert sub() is None and ent()["plan"] == "free"


def test_the_token_match_is_not_case_sensitive(a):
    tx = buy(a, token=USER.upper())
    assert call("verify", body={"signed_transaction": signed(a, tx)})[0] == 200


def test_a_transaction_apple_does_not_know_is_refused(a):
    tx = apple_tx(otid="555", token=USER)                                                       # never set on the fake: Apple says 404
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 400 and b["code"] == "verification_failed" and sub(otid="555") is None


def test_a_wrong_bundle_or_the_other_environment_is_refused(a):
    for kw in ({"bundle": "com.someone.else"}, {"env": "Production"}, {"env": "Xcode"}, {"env": "LocalTesting"}):
        tx = apple_tx(otid=OTID, token=USER, **kw)
        status, b = call("verify", body={"signed_transaction": signed(a, tx)})
        assert status == 400 and b["code"] == "verification_failed", kw
    assert a.calls == []


def test_a_refunded_transaction_sent_by_the_app_ends_the_plan_and_says_so(a):
    tx = buy(a, revoked=T0 + 50)
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 200 and b["result"] == "ended" and b["plan"] == "free" and plan_credits() == 0


def test_a_pending_state_gives_nothing(a):
    tx = buy(a, status=9)
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 200 and b["result"] == "pending" and ent()["plan"] == "free"


def test_restore_checks_each_transaction_on_its_own(a):
    t1 = buy(a)
    t2 = buy(a, otid=OTID2, product=APPLE_MAX_M, token=OTHER)
    bad = a.ca.sign(t1, tamper={"transactionId": "7"})
    status, b = call("restore", body={"signed_transactions": [signed(a, t1), signed(a, t2), bad]})
    assert status == 200 and [r["ok"] for r in b["results"]] == [True, False, False]
    assert b["results"][1]["code"] == "belongs_to_another_account" and b["results"][2]["code"] == "verification_failed" and ent()["plan"] == "pro"
    assert call("restore", body={"signed_transactions": []})[0] == 400 and call("restore", body={})[0] == 400
    assert call("restore", body={"signed_transactions": [signed(a, t1)] * 11})[0] == 400


def test_prepare_gives_the_account_id_as_the_token_links_it_and_refuses_when_another_channel_runs_the_plan(a):
    eng.table().delete_item(Key={"pk": f"LINK#APPLE#USER#{USER}", "sk": "META"})
    status, b = call("prepare")
    assert status == 200 and b["app_account_token"] == USER and b["can_buy"] == {"plan": True} and b["managed_by"] is None and b["current"] is None and b["bundle_id"] == APPLE_BUNDLE
    assert pay_apple.is_linked(USER)
    tx = buy(a)
    call("verify", body={"signed_transaction": signed(a, tx)})
    cur = call("prepare")[1]
    assert cur["managed_by"] == "apple" and cur["current"] == {"plan": "pro", "interval": "month"}
    eng.apply_update(eng.SubUpdate(channel="web", store_sub="sub_w", user=OTHER, sku="pro_monthly", state="active", period_start=T0, period_end=T0 + 30 * DAY, snapshot_at=T0 + 1, renews=True), now=NOW)
    status, b = call("prepare", user=OTHER, path_user=OTHER)
    assert status == 409 and b["code"] == "plan_managed_elsewhere" and b["managed_by"] == "web"
    status, b = call("prepare", user="not-a-uuid", path_user="not-a-uuid")
    assert status == 400


def test_the_routes_are_owner_only_behind_the_switch_and_rate_limited(a):
    assert pay_apple_api.handler(api_event("verify", claims=False), None)["statusCode"] == 401
    assert call("verify", path_user=OTHER, body={"signed_transaction": "x"})[0] == 403
    assert call("nonsense")[0] == 404 and call("prepare", method="GET")[0] == 404
    tx = buy(a)
    for _ in range(pay_apple.VERIFY_PER_HOUR):
        call("verify", body={"signed_transaction": signed(a, tx)})
    assert call("verify", body={"signed_transaction": signed(a, tx)})[1]["code"] == "rate_limited"


def test_when_apple_is_unreachable_the_answer_is_a_retryable_502_and_nothing_changes(a):
    tx = buy(a)
    a.status_of = lambda otid, env: (_ for _ in ()).throw(PayError(502, "store_unavailable", "plan.pay.store_unavailable"))
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 502 and b["code"] == "store_unavailable" and sub() is None and ent()["plan"] == "free"


def test_with_the_switch_off_every_route_answers_501_and_apple_is_never_called(pay, monkeypatch):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("Apple must not be called with the switch off")
    monkeypatch.setattr(pay_apple_api, "_client", Boom())
    monkeypatch.setattr(pay_apple, "load_secrets", lambda name=None: (_ for _ in ()).throw(AssertionError("no secret read")))
    plans.set_config({"credit_scale": pay.scale})
    for action in ("prepare", "verify", "restore"):
        status, body = call(action, body={"signed_transaction": "x", "signed_transactions": ["x"]})
        assert status == 501 and body["code"] == "purchases_unavailable" and body["can_upgrade"] is False


def test_the_other_switches_do_not_open_apple(pay, monkeypatch):
    monkeypatch.setattr(pay_apple, "load_secrets", lambda name=None: (_ for _ in ()).throw(AssertionError("no secret read")))
    plans.set_config({"credit_scale": pay.scale, "purchases_web_on": True, "purchases_google_on": True})
    assert call("verify", body={"signed_transaction": "x"})[0] == 501


def test_with_the_switch_off_the_worker_drops_the_message_and_touches_nothing(pay, monkeypatch):
    fake = FakeApple()
    plans.set_config({"credit_scale": pay.scale})
    msg = apple_note("SUBSCRIBED", "INITIAL_BUY", tx=apple_tx(token=USER))
    assert pay_worker.process_apple(msg, fake, SECRETS, now=NOW)["status"] == "dropped_switch_off" and fake.calls == [] and eng._get("EVT#apple#" + msg["message_id"]) is None


def test_the_worker_handler_sends_apple_messages_to_apple(a, monkeypatch):
    buy(a)
    seen = []
    monkeypatch.setattr(pay_worker, "process_event", lambda ev, client, now=None: seen.append(ev["id"]) or {})
    monkeypatch.setattr(pay_worker, "client", lambda: None)
    monkeypatch.setattr(pay_worker, "google_client", lambda: None)
    out = pay_worker.handler({"Records": [{"body": json.dumps(apple_note("SUBSCRIBED", "INITIAL_BUY", tx=a.subs[("Sandbox", OTID)]["transaction"]))}, {"body": json.dumps({"id": "evt_1", "type": "invoice.paid"})}]}, None)
    assert out["processed"] == 2 and seen == ["evt_1"] and ent(T0 + 100)["plan"] == "pro"


# ----------------------------------------------------------------------------- sandbox and production never mix
def test_a_qa_stage_refuses_production_and_a_prod_stage_refuses_sandbox_unless_review_is_allowed(a, monkeypatch):
    assert pay_apple.env_allowed("Sandbox", route="notification") and not pay_apple.env_allowed("Production", route="verify") and not pay_apple.env_allowed("Xcode", route="verify")
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Production")
    assert pay_apple.env_allowed("Production", route="notification") and not pay_apple.env_allowed("Sandbox", route="verify")
    monkeypatch.setenv("APPLE_ACCEPT_SANDBOX", "1")                                              # App Review pays in the sandbox against the Release build, which talks to prod
    assert pay_apple.env_allowed("Sandbox", route="verify") and pay_apple.env_allowed("Sandbox", route="api")
    assert not pay_apple.env_allowed("Sandbox", route="notification")                           # but a Sandbox NOTIFICATION never opens a prod stage
    assert not pay_apple.env_allowed("Xcode", route="verify")


def test_on_prod_a_review_sandbox_purchase_is_accepted_through_verify_marked_sandbox_and_in_its_own_row(a, monkeypatch):
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Production")
    monkeypatch.setenv("APPLE_ACCEPT_SANDBOX", "1")
    tx = buy(a, env="Sandbox")
    status, b = call("verify", body={"signed_transaction": signed(a, tx)})
    assert status == 200 and b["plan"] == "pro" and sub("Sandbox")["env"] == "sandbox" and entitlements.get(USER)["env"] == "sandbox" and sub("Production") is None
    assert sub("Sandbox")["pk"] == "SUB#apple#a_s_" + OTID
    real = apple_tx(otid=OTID, env="Production", token=USER)                                    # the same number in Production is another subscription
    a.set(real)
    call("verify", body={"signed_transaction": signed(a, real)})
    assert sub("Production")["env"] == "prod" and sub("Production")["pk"] == "SUB#apple#a_p_" + OTID and sub("Sandbox")["pk"] != sub("Production")["pk"]


def test_on_prod_without_the_review_flag_a_sandbox_transaction_is_refused(a, monkeypatch):
    monkeypatch.setenv("APPLE_ENVIRONMENT", "Production")
    tx = buy(a, env="Sandbox")
    assert call("verify", body={"signed_transaction": signed(a, tx)})[0] == 400 and sub() is None


# ----------------------------------------------------------------------------- reconcile
def test_the_reconcile_rereads_apple_and_repairs_a_missed_expiry(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    a.subs[("Sandbox", OTID)]["status"] = 3                                                     # billing retry began and the notification never arrived
    a.subs[("Sandbox", OTID)]["renewal"] = apple_renewal(retry=True)
    out = pay_reconcile.run(None, None, now=NOW + 3 * DAY, apple=a)
    assert out["mismatches"] >= 1 and sub()["state"] == "hold" and ent(NOW + 3 * DAY + 1)["plan"] == "free"
    assert pay_reconcile.run(None, None, now=NOW + 3 * DAY + 5, apple=a)["mismatches"] == 0


def test_the_reconcile_leaves_apple_alone_when_the_switch_is_off_or_there_is_none(a):
    boom = lambda: (_ for _ in ()).throw(AssertionError("no client without an Apple subscription"))   # noqa: E731
    assert pay_reconcile.run(None, None, now=NOW + DAY, apple=boom) == {"checked": 0, "mismatches": 0, "errors": 0}
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    plans.set_config({"credit_scale": 1})
    a.calls.clear()
    assert pay_reconcile.run(None, None, now=NOW + DAY, apple=a)["checked"] == 0 and a.calls == []
    plans.set_config({"credit_scale": 1, "purchases_apple_on": True})
    assert pay_reconcile.run(None, None, now=NOW + DAY, apple=lambda: a)["checked"] == 1 and a.calls


def test_a_duplicate_apple_subscription_is_counted_never_refunded_by_us(a, monkeypatch, capsys):
    buy(a)
    buy(a, otid=OTID2, product=APPLE_MAX_M)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    r = note(a, "SUBSCRIBED", "INITIAL_BUY", tx=a.subs[("Sandbox", OTID2)]["transaction"], uuid="u2")
    assert r["duplicates"] and ent()["plan"] == "max" and "DuplicateSubscription" in capsys.readouterr().out
    monkeypatch.setenv("PAY_DUPLICATE_ACTION", "refund")
    pay_reconcile.run(None, None, now=NOW + DAY, apple=a)                                       # Apple subscriptions cannot be refunded by the server: nothing moves, both stay
    assert sub()["state"] == "active" and sub(otid=OTID2)["state"] == "active"


def test_a_failed_apple_read_in_the_reconcile_is_counted_and_does_not_stop_the_rest(a):
    buy(a)
    note(a, "SUBSCRIBED", "INITIAL_BUY")
    a.status_of = lambda otid, env: (_ for _ in ()).throw(PayError(502, "store_unavailable", "plan.pay.store_unavailable"))
    out = pay_reconcile.run(None, None, now=NOW + DAY, apple=a)
    assert out["errors"] == 1 and sub()["state"] == "active"


# ----------------------------------------------------------------------------- catalogue and the switch
def test_the_plan_answer_follows_the_apple_switch_and_needs_the_pay_address(pay):
    plans.set_config({"purchases_apple_on": True})
    assert plans.purchases_view()["apple"] is False
    plans.set_config({"purchases_apple_on": True, "pay_api_base": "https://abc.example"})
    assert plans.purchases_view() == {"apple": True, "google": False, "web": False, "api_base": "https://abc.example"}
    plans.set_config({"pay_api_base": "https://abc.example"})
    assert plans.purchases_view() == {"apple": False, "google": False, "web": False}
    assert plans.purchases_view(plans.clean_config({})) == {"apple": False, "google": False, "web": False}


def test_the_catalogue_maps_app_store_products_to_skus_and_back():
    assert pay_catalog.by_apple(APPLE_MAX_Y)["id"] == "max_yearly" and pay_catalog.by_apple("com.videomk.app.credits.200") is None and pay_catalog.by_apple("x") is None
    ids = {s["apple"] for s in pay_catalog.active_plan_skus()}
    assert ids == {APPLE_PRO_M, APPLE_PRO_Y, APPLE_MAX_M, APPLE_MAX_Y}
