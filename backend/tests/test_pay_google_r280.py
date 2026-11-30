"""Google Play Billing on the server (R280, docs/PAYMENTS_SLICE2_2026-11-30.md): the adapter, the owner routes, the notification worker and the daily reconcile. moto for DynamoDB, a fake Play, no network, no
key. Both ledger scales (the `pay` fixture)."""
import json

import pytest

import pay_google_api
import pay_reconcile
import pay_worker
from common import entitlements, pay_engine as eng, pay_google, plans, wallet
from common.pay_stripe import PayError
from tests.pay_fakes import FakeGoogle, play_sub, rtdn, voided
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)

LINK_KEY = "k" * 40
SECRETS = {"service_account": "{}", "link_key": LINK_KEY, "push_audience": "https://pay.example/purchases/webhooks/google", "push_email": "push@videomk-billing.iam.gserviceaccount.com",
           "package_name": "com.videomk.app"}
TOK = "tok_pro_AAAAAAAAAAAAAAAAAAAA"
TOK2 = "tok_max_BBBBBBBBBBBBBBBBBBBB"
TOK3 = "tok_pro_CCCCCCCCCCCCCCCCCCCC"
NOW = T0 + 60


def obf(user=USER):
    return pay_google.obfuscated_id(LINK_KEY, user)


@pytest.fixture
def g(pay, monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(pay_google, "load_secrets", lambda name=None: SECRETS)
    monkeypatch.setattr(pay_google_api, "_client", fake)
    monkeypatch.setattr(pay_worker, "_google", fake)
    monkeypatch.setattr(pay_reconcile, "_google", fake)
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True})
    pay_google.link_obfuscated(obf(), USER)
    return fake


def buy(g, token=TOK, user=USER, **kw):
    g.subs[token] = play_sub(token, obf=obf(user), **kw)
    return token


def ent(now=NOW + 10):
    return entitlements.effective(USER, now=now, unlimited=False)


def plan_credits(now=NOW + 10):
    return sum(b["remaining"] for b in wallet.balance(USER, now=now)["buckets"] if b["kind"] == "plan")


def api_event(action, *, user=USER, path_user=USER, body=None, claims=True, method="POST"):
    ev = {"requestContext": {"http": {"method": method}}, "pathParameters": {"user_id": path_user, "action": action}, "headers": {"accept-language": "en"}, "body": json.dumps(body) if body is not None else None}
    if claims:
        ev["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": user}}}
    return ev


def call(action, **kw):
    r = pay_google_api.handler(api_event(action, **kw), None)
    return r["statusCode"], json.loads(r["body"])


def note(g, kind, token=TOK, now=NOW, product="videomk_pro", mid=None):
    return pay_worker.process_google(rtdn(kind, token, product=product, mid=mid), g, SECRETS, now=now)


# ----------------------------------------------------------------------------- state mapping (design 3.3), one row each
@pytest.mark.parametrize("state,kw,expect", [
    ("SUBSCRIPTION_STATE_ACTIVE", {"auto": True}, ("active", "pro", True)),
    ("SUBSCRIPTION_STATE_ACTIVE", {"auto": False}, ("active", "pro", False)),
    ("SUBSCRIPTION_STATE_CANCELED", {}, ("active", "pro", False)),                              # cancelled, not yet expired: rights until the end
    ("SUBSCRIPTION_STATE_IN_GRACE_PERIOD", {}, ("grace", "pro", False)),                         # the plan stays, no new credits
    ("SUBSCRIPTION_STATE_ON_HOLD", {}, ("hold", "free", False)),                                 # no rights
    ("SUBSCRIPTION_STATE_PAUSED", {}, ("hold", "free", False)),
    ("SUBSCRIPTION_STATE_PENDING", {}, ("pending", "free", False)),
    ("SUBSCRIPTION_STATE_PENDING_PURCHASE_CANCELED", {}, ("expired", "free", False)),
    ("SUBSCRIPTION_STATE_EXPIRED", {}, ("expired", "free", False)),
    ("SUBSCRIPTION_STATE_SOMETHING_NEW", {}, ("pending", "free", False)),                        # a state we do not know grants nothing
])
def test_every_play_state_maps_to_the_engines_state_and_rights(g, state, kw, expect):
    buy(g, state=state, **kw)
    note(g, 4)
    row = eng.get_sub("google", pay_google.sub_id(TOK))
    assert (row["state"], ent()["plan"], bool(row["renews"])) == expect
    if expect[0] == "grace":
        assert ent()["state"] == "grace"
    if expect[1] == "free":
        assert plan_credits() == 0


def test_a_cancelled_subscription_whose_end_has_passed_is_expired(g):
    buy(g, state="SUBSCRIPTION_STATE_CANCELED", start=T0 - 40 * DAY, expiry=T0 - 10 * DAY)
    note(g, 3)
    assert eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "expired" and ent()["plan"] == "free"


def test_the_product_and_base_plan_decide_the_plan_never_the_app(g):
    for product, base, sku in (("videomk_pro", "monthly", "pro_monthly"), ("videomk_pro", "yearly", "pro_yearly"), ("videomk_max", "monthly", "max_monthly"), ("videomk_max", "yearly", "max_yearly")):
        assert pay_google.snapshot(g, TOK, now=NOW, raw=play_sub(TOK, product=product, base=base, obf=obf()))[0].sku == sku
    upd, _, reason = pay_google.snapshot(g, TOK, now=NOW, raw=play_sub(TOK, product="other_product", obf=obf()))
    assert upd is None and reason == "unknown_product"


# ----------------------------------------------------------------------------- verify route
def test_verify_grants_acknowledges_once_and_a_replay_changes_nothing(g):
    buy(g)
    status, b = call("verify", body={"purchase_token": TOK, "product_id": "videomk_max"})   # the app's claim of a product is ignored: Google says Pro
    assert status == 200 and b["result"] == "verified" and b["plan"] == "pro" and b["managed_by"] == "google"
    assert g.acked == [TOK] and ent()["source"] == "google" and plan_credits() > 0
    before, credits = dict(entitlements.get(USER)), plan_credits()
    status, b = call("verify", body={"purchase_token": TOK})
    assert status == 200 and b["result"] == "already_granted" and g.acked == [TOK]
    assert plan_credits() == credits and entitlements.get(USER)["anchor"] == before["anchor"]


def test_a_purchase_of_another_account_is_refused_and_nothing_is_granted_or_acknowledged(g):
    buy(g, user=OTHER)
    status, b = call("verify", body={"purchase_token": TOK})
    assert status == 409 and b["code"] == "belongs_to_another_account" and g.acked == [] and ent()["plan"] == "free"
    assert eng.get_sub("google", pay_google.sub_id(TOK)) is None


def test_a_purchase_with_no_account_id_a_made_up_token_and_an_unsold_product_are_refused(g):
    g.subs[TOK] = play_sub(TOK)                                                    # no obfuscated id: nothing ties it to an account
    assert call("verify", body={"purchase_token": TOK})[1]["code"] == "verification_failed"
    assert call("verify", body={"purchase_token": "tok_that_google_does_not_know"})[1]["code"] == "verification_failed"
    assert call("verify", body={"purchase_token": "x"})[0] == 400 and call("verify", body={})[0] == 400
    buy(g, TOK2, product="not_ours")
    assert call("verify", body={"purchase_token": TOK2})[1]["code"] == "verification_failed"
    assert g.acked == [] and ent()["plan"] == "free"


def test_a_pending_purchase_gives_nothing_and_is_not_acknowledged_until_paid(g):
    buy(g, state="SUBSCRIPTION_STATE_PENDING")
    status, b = call("verify", body={"purchase_token": TOK})
    assert status == 200 and b["result"] == "pending" and ent()["plan"] == "free" and g.acked == []
    g.subs[TOK]["subscriptionState"] = "SUBSCRIPTION_STATE_ACTIVE"                    # the slow payment went through: Play tells us
    r = note(g, 4)
    assert r["state"] == "active" and g.acked == [TOK] and ent()["plan"] == "pro" and plan_credits() > 0


def test_if_the_acknowledgement_fails_the_grant_stays_and_a_retry_finishes_it(g):
    buy(g)
    g.fail_ack = True
    status, b = call("verify", body={"purchase_token": TOK})
    assert status == 502 and b["code"] == "store_unavailable" and ent()["plan"] == "pro" and g.acked == []
    credits = plan_credits()
    g.fail_ack = False
    status, b = call("verify", body={"purchase_token": TOK})
    assert status == 200 and g.acked == [TOK] and plan_credits() == credits


def test_restore_checks_each_purchase_on_its_own(g):
    buy(g)
    buy(g, TOK2, user=OTHER, product="videomk_max")
    status, b = call("restore", body={"purchases": [{"purchase_token": TOK}, {"purchase_token": TOK2}, {"purchase_token": "unknown_token_value"}]})
    assert status == 200 and [r["ok"] for r in b["results"]] == [True, False, False]
    assert b["results"][1]["code"] == "belongs_to_another_account" and b["results"][2]["code"] == "verification_failed" and ent()["plan"] == "pro"
    assert call("restore", body={"purchases": []})[0] == 400 and call("restore", body={"purchases": [{"purchase_token": f"t{i}" * 6} for i in range(11)]})[0] == 400


def test_prepare_gives_a_stable_obfuscated_id_links_it_and_refuses_when_another_channel_runs_the_plan(g):
    status, b = call("prepare")
    assert status == 200 and b["obfuscated_account_id"] == obf() and len(b["obfuscated_account_id"]) == 32 and b["can_buy"] == {"plan": True} and b["managed_by"] is None and b["current"] is None
    assert pay_google.user_of_obfuscated(obf()) == USER and call("prepare")[1]["obfuscated_account_id"] == obf()
    assert obf(USER) != obf(OTHER) and USER not in b["obfuscated_account_id"]
    buy(g)
    note(g, 4)
    cur = call("prepare")[1]
    assert cur["managed_by"] == "google" and cur["current"] == {"plan": "pro", "interval": "month"}   # the app picks upgrade or downgrade from this
    eng.apply_update(eng.SubUpdate(channel="web", store_sub="sub_w", user=OTHER, sku="pro_monthly", state="active", period_start=T0, period_end=T0 + 30 * DAY, snapshot_at=T0 + 1, renews=True), now=NOW)
    status, b = call("prepare", user=OTHER, path_user=OTHER)
    assert status == 409 and b["code"] == "plan_managed_elsewhere" and b["managed_by"] == "web"


def test_the_routes_are_owner_only_behind_the_switch_and_rate_limited(g, monkeypatch):
    assert pay_google_api.handler(api_event("verify", claims=False), None)["statusCode"] == 401
    assert call("verify", path_user=OTHER, body={"purchase_token": TOK})[0] == 403
    assert call("nonsense")[0] == 404 and call("prepare", method="GET")[0] == 404
    buy(g)
    for _ in range(pay_google.VERIFY_PER_HOUR):
        call("verify", body={"purchase_token": TOK})
    assert call("verify", body={"purchase_token": TOK})[1]["code"] == "rate_limited"


def test_with_the_switch_off_every_route_answers_501_and_google_is_never_called(pay, monkeypatch):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("Google must not be called with the switch off")
    monkeypatch.setattr(pay_google_api, "_client", Boom())
    monkeypatch.setattr(pay_google, "load_secrets", lambda name=None: (_ for _ in ()).throw(AssertionError("no secret read")))
    plans.set_config({"credit_scale": pay.scale})
    for action in ("prepare", "verify", "restore"):
        status, body = call(action, body={"purchase_token": TOK})
        assert status == 501 and body["code"] == "purchases_unavailable" and body["can_upgrade"] is False


def test_the_other_switches_do_not_open_google(pay, monkeypatch):
    monkeypatch.setattr(pay_google_api, "_client", FakeGoogle())
    plans.set_config({"purchases_web_on": True, "purchases_apple_on": True})
    assert call("verify", body={"purchase_token": TOK})[0] == 501


# ----------------------------------------------------------------------------- notifications
def test_the_same_pubsub_message_twice_is_processed_once_and_a_retry_after_a_crash_is_safe(g):
    buy(g)
    assert note(g, 4, mid="m1")["status"] == "processed"
    credits = plan_credits()
    assert note(g, 4, mid="m1")["status"] == "duplicate" and plan_credits() == credits and g.acked == [TOK]
    pay_google.link_obfuscated(obf(OTHER), OTHER)
    buy(g, TOK2, user=OTHER)                                                  # a failing acknowledgement leaves the event retryable
    g.fail_ack = True
    with pytest.raises(PayError):
        note(g, 4, token=TOK2, mid="m2")
    assert eng._get("EVT#google#m2")["status"] == "failed"
    g.fail_ack = False
    assert note(g, 4, token=TOK2, mid="m2")["status"] == "processed"


def test_a_renewal_keeps_the_anchor_and_gives_the_next_months_credits_once(g):
    buy(g)
    note(g, 4)
    t1 = entitlements.add_months(T0, 1)
    g.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=entitlements.add_months(T0, 2), order="GPA.3300-0001-0001-00001..0", ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    note(g, 2, now=t1 + 60)
    note(g, 2, now=t1 + 60, mid="m_dup")   # a second renewal message for the same renewal
    assert ent(t1 + 70)["anchor"] == T0 and ent(t1 + 70)["period_end"] == entitlements.add_months(T0, 2)
    assert plan_credits(t1 + 70) == wallet.tranches(plans.scaled(plans.PLANS["pro"]["credits_per_month"]))[0]


def test_grace_then_hold_then_recovered(g):
    buy(g)
    note(g, 4)
    g.subs[TOK] = play_sub(TOK, obf=obf(), state="SUBSCRIPTION_STATE_IN_GRACE_PERIOD", expiry=T0 + 37 * DAY)   # Play extends expiryTime through the grace period
    note(g, 6, now=T0 + 31 * DAY)
    assert ent(T0 + 31 * DAY + 1)["state"] == "grace" and ent(T0 + 31 * DAY + 1)["plan"] == "pro"
    g.subs[TOK] = play_sub(TOK, obf=obf(), state="SUBSCRIPTION_STATE_ON_HOLD", expiry=T0 + 37 * DAY)
    note(g, 5, now=T0 + 40 * DAY)
    assert ent(T0 + 40 * DAY + 1)["plan"] == "free"
    g.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=T0 + 62 * DAY, ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    note(g, 1, now=T0 + 41 * DAY)
    assert ent(T0 + 41 * DAY + 1)["plan"] == "pro" and ent(T0 + 41 * DAY + 1)["state"] == "active"


def test_notifications_in_any_order_and_repeated_end_where_one_reconcile_ends(g):
    import itertools
    results = set()
    for order in itertools.permutations([4, 2, 3, 1]):
        g.subs.clear()
        buy(g, state="SUBSCRIPTION_STATE_CANCELED")        # the store's truth at the end: cancelled, still running
        for i, kind in enumerate(order + order[:2]):
            note(g, kind, now=NOW + i, mid=f"{order}-{i}")
        results.add((ent(NOW + 50)["plan"], ent(NOW + 50)["state"], bool(ent(NOW + 50)["renews"])))
        for t in (TOK,):
            eng.table().delete_item(Key={"pk": eng.sub_key("google", pay_google.sub_id(t)), "sk": "META"})
        entitlements.set_state(USER, "expired", now=NOW + 60, by="test")
    assert results == {("pro", "active", False)}


def test_upgrade_pro_to_max_ends_the_old_token_at_once_with_no_duplicate_and_a_new_anchor(g):
    buy(g)
    note(g, 4)
    tc = T0 + 10 * DAY
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_CANCELED", canceledStateContext={"replacementCancellation": {}})
    buy(g, TOK2, product="videomk_max", start=tc, expiry=tc + 30 * DAY, linked=TOK, order="GPA.3300-0002-0002-00002")
    r = note(g, 4, token=TOK2, product="videomk_max", now=tc + 5)
    assert r["state"] == "active" and r["duplicates"] == [] and ent(tc + 10)["plan"] == "max"
    old, new = eng.get_sub("google", pay_google.sub_id(TOK)), eng.get_sub("google", pay_google.sub_id(TOK2))
    assert old["state"] == "expired" and old["replaced_by"] == new["pk"] and new["anchor"] == tc and new["linked_from"] == old["store_sub"]
    assert g.acked.count(TOK2) == 1
    note(g, 3, token=TOK, now=tc + 100)                                       # Play's own note about the old token arrives late: still replaced, nothing revives
    assert ent(tc + 110)["plan"] == "max" and eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "expired"


def test_the_old_token_notification_before_the_new_purchase_and_downgrade_at_the_renewal(g):
    buy(g, TOK2, product="videomk_max")
    note(g, 4, token=TOK2, product="videomk_max")
    anchor = entitlements.get(USER)["anchor"]
    t1 = entitlements.add_months(T0, 1)                                       # downgrade, deferred: at the renewal Play issues a new token that links to the old one
    g.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
    note(g, 13, token=TOK2, product="videomk_max", now=t1 + 10)               # the old token's message comes FIRST: nothing live for a moment
    assert ent(t1 + 11)["plan"] == "free"
    buy(g, TOK3, product="videomk_pro", start=t1, expiry=entitlements.add_months(t1, 1), linked=TOK2, order="GPA.3300-0003-0003-00003")
    note(g, 4, token=TOK3, now=t1 + 20)
    e = ent(t1 + 30)
    assert e["plan"] == "pro" and e["anchor"] == t1 and e["anchor"] != anchor


def test_a_resubscribe_of_the_same_plan_through_a_linked_token_keeps_the_anchor(g):
    buy(g)
    note(g, 4)
    anchor = entitlements.get(USER)["anchor"]
    t1 = T0 + 20 * DAY
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", lineItems=[play_sub(TOK, expiry=t1)["lineItems"][0]])
    buy(g, TOK3, start=t1, expiry=t1 + 30 * DAY, linked=TOK, order="GPA.3300-0004-0004-00004")
    note(g, 4, token=TOK3, now=t1 + 60)
    assert ent(t1 + 70)["plan"] == "pro" and ent(t1 + 70)["anchor"] == anchor


def test_two_live_subscriptions_without_a_link_are_counted_as_a_duplicate(g, capsys):
    buy(g)
    buy(g, TOK2, product="videomk_max")
    note(g, 4)
    r = note(g, 4, token=TOK2, product="videomk_max")
    assert r["duplicates"] and ent()["plan"] == "max"
    assert "DuplicateSubscription" in capsys.readouterr().out


# ----------------------------------------------------------------------------- refund, revoke
def test_a_voided_purchase_ends_the_plan_claws_back_unused_credits_and_strikes_once(g):
    buy(g)
    note(g, 4)
    wallet.charge(USER, 1, now=NOW + 20)
    r = pay_worker.process_google(voided(TOK, "GPA.3300-0001-0001-00001"), g, SECRETS, now=NOW + 100)
    assert r["applied"] and r["state"] == "refunded" and ent(NOW + 110)["plan"] == "free" and plan_credits(NOW + 110) == 0 and eng.user_flags(USER)["strikes"] == 1
    note(g, 12, now=NOW + 120)                                                 # Play also sends REVOKED for the same refund: nothing more happens
    pay_worker.process_google(voided(TOK, "GPA.3300-0001-0001-00001"), g, SECRETS, now=NOW + 130)
    assert eng.user_flags(USER)["strikes"] == 1 and eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "refunded"
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_ACTIVE")         # a stale "still active" for the refunded order does not undo it
    note(g, 2, now=NOW + 140)
    assert ent(NOW + 150)["plan"] == "free"
    buy(g, TOK3, start=NOW + 200, expiry=NOW + 200 + 30 * DAY, order="GPA.3300-0009-0009-00009")   # a real new purchase is a new plan
    note(g, 4, token=TOK3, now=NOW + 210)
    assert ent(NOW + 220)["plan"] == "pro"


def test_revoked_alone_ends_the_plan_as_revoked_and_the_label_survives_play_saying_expired(g):
    buy(g)
    note(g, 4)
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED")
    r = note(g, 12, now=NOW + 100)
    assert r["state"] == "revoked" and ent(NOW + 110)["plan"] == "free" and plan_credits(NOW + 110) == 0
    note(g, 13, now=NOW + 200)                                                 # a later re-read says expired: still `revoked`
    assert eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "revoked" and entitlements.get(USER)["state"] == "revoked"


def test_a_refund_of_an_older_renewal_order_changes_nothing(g):
    buy(g, order="GPA.3300-0001-0001-00001..1")
    note(g, 4)
    r = pay_worker.process_google(voided(TOK, "GPA.3300-0001-0001-00001..0"), g, SECRETS, now=NOW + 50)
    assert r["reason"] == "older_order" and ent(NOW + 60)["plan"] == "pro"


def test_a_voided_purchase_for_a_token_we_never_saw_reads_it_first(g):
    buy(g)                                                                     # never verified, no notification yet
    r = pay_worker.process_google(voided(TOK, "GPA.3300-0001-0001-00001"), g, SECRETS, now=NOW + 50)
    assert r["applied"] and eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "refunded" and ent(NOW + 60)["plan"] == "free"


# ----------------------------------------------------------------------------- what is not ours
def test_a_token_of_no_account_of_this_stage_is_dropped_with_nothing_written(g):
    g.subs[TOK] = play_sub(TOK, obf="f" * 32)                                  # the other stage's account (one Play topic feeds both stages)
    r = note(g, 4)
    assert r["reason"] == "foreign_or_unknown_account" and eng.get_sub("google", pay_google.sub_id(TOK)) is None and g.acked == []


def test_other_packages_test_messages_one_time_products_and_unknown_messages_do_nothing(g):
    buy(g)
    assert pay_worker.process_google(rtdn(4, TOK, package="com.other.app"), g, SECRETS, now=NOW)["reason"] == "other_package"
    assert pay_worker.process_google({"channel": "google", "message_id": "t1", "data": {"packageName": "com.videomk.app", "testNotification": {"version": "1.0"}}}, g, SECRETS, now=NOW)["reason"] == "test"
    assert pay_worker.process_google({"channel": "google", "message_id": "t2", "data": {"packageName": "com.videomk.app", "oneTimeProductNotification": {"purchaseToken": "x", "notificationType": 1}}}, g, SECRETS, now=NOW)["reason"] == "one_time_not_built"
    assert pay_worker.process_google(voided(TOK, "o", product_type=2), g, SECRETS, now=NOW)["reason"] == "one_time_not_built"
    assert pay_worker.process_google({"channel": "google", "message_id": "t3", "data": {"packageName": "com.videomk.app", "pendingRefundReviewNotification": {}}}, g, SECRETS, now=NOW)["reason"] == "unhandled"
    assert ent()["plan"] == "free" and g.calls == []


def test_a_licence_tester_purchase_is_marked_as_a_test(g):
    buy(g, test=True)
    note(g, 4)
    assert eng.get_sub("google", pay_google.sub_id(TOK))["env"] == "test" and entitlements.get(USER)["env"] == "test"


def test_with_the_switch_off_the_worker_drops_the_message_and_touches_nothing(pay, monkeypatch):
    fake = FakeGoogle()
    plans.set_config({"credit_scale": pay.scale})
    out = pay_worker.process_google(rtdn(4, TOK), fake, SECRETS, now=NOW)
    assert out["status"] == "dropped_switch_off" and fake.calls == [] and eng._get("EVT#google#" + rtdn(4, TOK)["message_id"]) is None


def test_the_worker_handler_sends_google_messages_to_google_and_stripe_events_to_stripe(g, monkeypatch):
    buy(g)
    seen = []
    monkeypatch.setattr(pay_worker, "process_event", lambda ev, client, now=None: seen.append(ev["id"]) or {})
    monkeypatch.setattr(pay_worker, "client", lambda: None)
    out = pay_worker.handler({"Records": [{"body": json.dumps(rtdn(4, TOK))}, {"body": json.dumps({"id": "evt_1", "type": "invoice.paid"})}]}, None)
    assert out["processed"] == 2 and seen == ["evt_1"]


# ----------------------------------------------------------------------------- reconcile
def test_the_reconcile_rereads_play_repairs_a_missed_expiry_and_acknowledges_what_was_missed(g):
    buy(g)
    note(g, 4)
    g.acked.clear()
    eng.table().update_item(Key={"pk": eng.sub_key("google", pay_google.sub_id(TOK)), "sk": "META"}, UpdateExpression="SET ack = :a", ExpressionAttributeValues={":a": "ACKNOWLEDGEMENT_STATE_PENDING"})
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_ON_HOLD")        # Play put it on hold and the notification never arrived
    out = pay_reconcile.run(None, g, now=NOW + 3 * DAY)
    assert out["mismatches"] >= 1 and eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "hold" and ent(NOW + 3 * DAY + 1)["plan"] == "free"
    out = pay_reconcile.run(None, g, now=NOW + 3 * DAY + 5)
    assert out["mismatches"] == 0


def test_the_reconcile_acknowledges_an_unacknowledged_live_purchase(g):
    buy(g)
    note(g, 4)
    g.subs[TOK]["acknowledgementState"] = "ACKNOWLEDGEMENT_STATE_PENDING"
    g.acked.clear()
    pay_reconcile.run(None, g, now=NOW + DAY)
    assert g.acked == [TOK]


def test_the_reconcile_leaves_play_alone_when_the_switch_is_off_or_there_is_none(g):
    boom = lambda: (_ for _ in ()).throw(AssertionError("no client without a Play subscription"))   # noqa: E731
    assert pay_reconcile.run(None, boom, now=NOW + DAY) == {"checked": 0, "mismatches": 0, "errors": 0}   # no Play subscription: the secret is never read
    buy(g)
    note(g, 4)
    plans.set_config({"credit_scale": 1})                                       # switch off: Play is not read
    g.calls.clear()
    assert pay_reconcile.run(None, g, now=NOW + DAY)["checked"] == 0 and g.calls == []
    plans.set_config({"credit_scale": 1, "purchases_google_on": True})
    assert pay_reconcile.run(None, lambda: g, now=NOW + DAY)["checked"] == 1 and g.calls


def test_duplicate_play_subscriptions_are_revoked_with_a_refund_only_when_asked(g, monkeypatch):
    buy(g)
    buy(g, TOK2, product="videomk_max")
    note(g, 4)
    note(g, 4, token=TOK2, product="videomk_max")
    pay_reconcile.run(None, g, now=NOW + DAY)
    assert g.revoked == []                                                     # default: alert only, money does not move
    monkeypatch.setenv("PAY_DUPLICATE_ACTION", "refund")
    pay_reconcile.run(None, g, now=NOW + DAY)
    assert g.revoked == [TOK] and eng.get_sub("google", pay_google.sub_id(TOK))["state"] == "refunded" and ent(NOW + DAY + 1)["plan"] == "max"


# ----------------------------------------------------------------------------- catalogue and the switch
def test_the_plan_answer_follows_the_google_switch_and_needs_the_pay_address(pay):
    plans.set_config({"purchases_google_on": True})
    assert plans.purchases_view()["google"] is False
    plans.set_config({"purchases_google_on": True, "pay_api_base": "https://abc.example"})
    assert plans.purchases_view() == {"apple": False, "google": True, "web": False, "api_base": "https://abc.example"}
    plans.set_config({"pay_api_base": "https://abc.example"})
    assert plans.purchases_view() == {"apple": False, "google": False, "web": False}


def test_the_catalogue_maps_play_products_to_skus_and_back():
    from common import pay_catalog
    assert pay_catalog.by_google("videomk_max", "yearly")["id"] == "max_yearly" and pay_catalog.by_google("videomk_max", "weekly") is None
    assert pay_catalog.google_products() == ["videomk_max", "videomk_pro"]
