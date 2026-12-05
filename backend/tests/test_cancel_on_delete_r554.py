"""R554: account deletion cancels the person's web (Stripe) subscriptions first, fails safe, is idempotent, and leaves late Stripe events harmless. Moto + FakeStripe, no network."""
import pytest

from common import deletion, pay_engine, pay_stripe
from tests.pay_fakes import FakeStripe, event, sub_obj
from tests.test_account_deletion import A, B, NOW, finish, seed, table, world  # noqa: F401

CUS_A, CUS_B = "cus_A", "cus_B"
UA, UB = "11111111-aaaa-4aaa-8aaa-aaaaaaaaaaa1", "22222222-bbbb-4bbb-8bbb-bbbbbbbbbbb1"


def put_sub(w, user, sub_id, customer, state="active", channel="web", env_="prod"):
    t = w.ddb.Table("Pay")
    t.put_item(Item={"pk": f"SUB#{channel}#{sub_id}", "sk": "META", "gsi_user": user, "gsi_sk": f"SUB#{channel}#{sub_id}", "user_id": user, "channel": channel, "store_sub": sub_id, "sku": "pro_monthly", "plan": "pro",
                     "state": state, "customer": customer, "last_amount_minor": 2000, "currency": "usd", "env": env_, "first_paid_at": NOW - 86400 * 10, "created_at": NOW - 86400 * 10, "period_end": NOW + 86400 * 20})
    if customer:
        t.put_item(Item={"pk": f"LINK#USER#{user}", "sk": "META", "customer": customer})
        t.put_item(Item={"pk": f"LINK#CUS#{customer}", "sk": "META", "user_id": user})


@pytest.fixture
def pay(world, monkeypatch):
    table(world.ddb, "Pay", "pk", "sk")
    monkeypatch.setenv("PAY_TABLE", "Pay")
    monkeypatch.delenv("PLANS_CANCEL_ON_DELETE_DEFAULT", raising=False)
    world.stripe = FakeStripe()
    deletion.set_client("stripe", world.stripe)
    return world


def live_web(w, user):
    return [r for r in w.ddb.Table("Pay").scan()["Items"] if r["pk"].startswith("SUB#web#") and r.get("user_id") == user and r.get("state") in ("active", "grace", "hold", "pending")]


def test_no_active_web_subscription_is_left_after_deletion_and_the_other_person_is_untouched(pay):
    w = pay
    seed(w, A, UA)
    put_sub(w, A, "sub_a1", CUS_A)
    put_sub(w, A, "sub_a2", CUS_A, state="grace")
    put_sub(w, B, "sub_b1", CUS_B)
    for sid, cus in (("sub_a1", CUS_A), ("sub_a2", CUS_A), ("sub_b1", CUS_B)):
        w.stripe.subs[sid] = sub_obj(sid, customer=cus, user=A if cus == CUS_A else B)
    assert len(live_web(w, A)) == 2
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done"
    assert sorted(w.stripe.cancelled) == ["sub_a1", "sub_a2"]   # property: every subscription of the person is cancelled at Stripe, B's is not
    assert w.stripe.subs["sub_b1"]["status"] == "active"
    assert live_web(w, A) == [] and len(live_web(w, B)) == 1
    t = w.ddb.Table("Pay")
    kept = [r for r in t.scan()["Items"] if r["pk"].startswith("TAX#")]
    assert {r["provider_ref"] for r in kept} == {"sub_a1", "sub_a2"} and all(r["ended_by"] == "account_deletion" for r in kept)
    assert all(A not in str(r) and CUS_A not in str(r) for r in kept)   # no account id, no customer id in the kept record
    assert t.get_item(Key={"pk": f"DEL#{A}", "sk": "META"}).get("Item")["cancelled"] == ["sub_a1", "sub_a2"]


def test_found_at_stripe_even_when_our_table_has_no_row(pay):
    w = pay
    seed(w, A, UA)
    w.ddb.Table("Pay").put_item(Item={"pk": f"LINK#USER#{A}", "sk": "META", "customer": CUS_A})
    w.stripe.subs["sub_x"] = sub_obj("sub_x", customer=CUS_A)
    w.stripe.subs["sub_old"] = sub_obj("sub_old", customer=CUS_A, status="canceled")
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done"
    assert w.stripe.cancelled == ["sub_x"]


def test_stripe_down_means_wait_and_retry_never_skip(pay):
    w = pay
    seed(w, A, UA)
    put_sub(w, A, "sub_a1", CUS_A)
    w.stripe.subs["sub_a1"] = sub_obj("sub_a1", customer=CUS_A)
    w.stripe.fail = pay_stripe.StripeError(0, "network", "URLError")
    deletion.create_job(A, A, now=NOW)
    out = deletion.run(A, now=NOW, budget=deletion.Budget())
    assert out.status == "retry" and out.step == "subscriptions" and out.delay > 0
    job = deletion.get_job(A)
    assert "subscriptions" not in job["steps"] and "media" not in job["steps"] and job["status"] == "retrying"   # nothing after it ran
    assert w.stripe.cancelled == []
    w.stripe.fail = None
    assert finish(A).status == "done" and w.stripe.cancelled == ["sub_a1"]


def test_a_refused_cancel_also_retries_and_gone_counts_as_done(pay):
    w = pay
    seed(w, A, UA)
    put_sub(w, A, "sub_a1", CUS_A)
    w.stripe.subs["sub_a1"] = sub_obj("sub_a1", customer=CUS_A)

    def boom(status):
        def f(*a, **k):
            raise pay_stripe.StripeError(status, "x", "")
        return f
    w.stripe.cancel_subscription = boom(500)
    deletion.create_job(A, A, now=NOW)
    assert deletion.run(A, now=NOW, budget=deletion.Budget()).status == "retry"
    w.stripe.cancel_subscription = boom(404)
    assert finish(A).status == "done"


def test_not_configured_with_a_stripe_customer_waits_instead_of_skipping(world, monkeypatch):
    w = world
    table(w.ddb, "Pay", "pk", "sk")
    monkeypatch.setenv("PAY_TABLE", "Pay")
    monkeypatch.delenv("STRIPE_SECRET_NAME", raising=False)
    seed(w, A, UA)
    put_sub(w, A, "sub_a1", CUS_A)
    deletion.create_job(A, A, now=NOW)
    assert deletion.run(A, now=NOW, budget=deletion.Budget()).status == "retry"
    seed(w, B, UB)   # a person with no Stripe data is not held up
    deletion.create_job(B, B, now=NOW)
    assert finish(B).status == "done"


def test_play_subscription_is_counted_not_called_and_the_knob_switches_the_step_off(pay, monkeypatch):
    w = pay
    seed(w, A, UA)
    put_sub(w, A, "tok_g", "", channel="google")
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done" and w.stripe.calls == []   # Stripe is not even asked
    assert deletion.get_job(A)["steps"]["subscriptions"]["n"] == {"cancelled": 0, "store_managed": 1}
    monkeypatch.setenv("PLANS_CANCEL_ON_DELETE_DEFAULT", "0")
    seed(w, B, UB)
    put_sub(w, B, "sub_b1", CUS_B)
    deletion.create_job(B, B, now=NOW)
    assert finish(B).status == "done" and w.stripe.cancelled == []


def test_the_step_runs_first_and_is_not_a_data_step():
    assert deletion.STEPS.index("subscriptions") == 1 and deletion.STEPS.index("subscriptions") < deletion.STEPS.index("executions") < deletion.STEPS.index("media")
    assert "subscriptions" not in deletion.DATA_STEPS


def test_a_late_stripe_event_of_a_deleted_account_recreates_nothing(pay, monkeypatch):
    w = pay
    seed(w, A, UA)
    put_sub(w, A, "sub_a1", CUS_A)
    w.stripe.subs["sub_a1"] = sub_obj("sub_a1", customer=CUS_A, user=A)
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done"
    t = w.ddb.Table("Pay")
    before = {(r["pk"], r["sk"]) for r in t.scan()["Items"]}
    monkeypatch.setattr(pay_engine, "_ddb", w.ddb)
    res = pay_stripe.handle_event(event("customer.subscription.deleted", dict(w.stripe.subs["sub_a1"], status="canceled")), w.stripe, now=NOW + 60)
    assert res["applied"] is False
    assert {(r["pk"], r["sk"]) for r in t.scan()["Items"]} == before
