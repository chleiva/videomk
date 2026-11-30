"""The per-channel purchase switches (R279): every one OFF by default, the plan and capabilities answers follow them, the purchase routes of the main API keep answering as today, bad values are refused."""
import pytest

import capabilities_api
import plans_api
from common import entitlements, plans
from tests.test_plans import OTHER, USER, app_event, body_of, give_plan, plans_on  # noqa: F401  (the fixture)


def plan_view(user=USER):
    return body_of(plans_api.handler(app_event(user=user, resource="/users/{user_id}/plan", method="GET"), None))


def set_knobs(**kv):
    plans.set_config({"free_web": True, "require_device_proof": False, "free_daily_budget_credits": 1000, "welcome_credits": 5, "free_max_seconds": 30, **kv})


def test_every_purchase_switch_is_off_by_default_and_there_is_no_pay_address():
    cfg = plans.clean_config({})
    assert (cfg["purchases_web_on"], cfg["purchases_google_on"], cfg["purchases_apple_on"], cfg["pay_api_base"], cfg["pay_tax_mode"]) == (False, False, False, "", "stripe_tax")
    assert plans.purchases_view(cfg) == {"apple": False, "google": False, "web": False}


def test_the_web_switch_alone_is_not_enough_it_needs_the_pay_address_too(plans_on):
    set_knobs(purchases_web_on=True)
    assert plan_view()["purchases"] == {"apple": False, "google": False, "web": False}
    set_knobs(pay_api_base="https://abc.execute-api.eu-west-1.amazonaws.com")
    assert plan_view()["purchases"]["web"] is False


def test_with_both_the_web_is_on_and_the_address_is_given_and_mobile_is_untouched(plans_on):
    give_plan(USER, "pro")
    set_knobs(purchases_web_on=True, pay_api_base="https://abc.execute-api.eu-west-1.amazonaws.com/")
    b = plan_view()
    assert b["purchases"] == {"apple": False, "google": False, "web": True, "api_base": "https://abc.execute-api.eu-west-1.amazonaws.com"}
    assert b["can_upgrade"] is False                                    # the mobile apps read this one and never learn of the web
    caps = body_of(capabilities_api.handler(app_event(user=USER), None))
    assert caps["purchases"]["web"] is True and caps["can_upgrade"] is False


def test_the_apple_switch_alone_is_not_enough_and_google_follows_its_own_switch(plans_on):
    set_knobs(purchases_apple_on=True)   # R281: Apple follows its own switch, and needs the pay address too (as Google does)
    assert plan_view()["purchases"] == {"apple": False, "google": False, "web": False}
    set_knobs(purchases_apple_on=True, pay_api_base="https://abc.example")
    assert plan_view()["purchases"] == {"apple": True, "google": False, "web": False, "api_base": "https://abc.example"}
    set_knobs(purchases_google_on=True, purchases_apple_on=False, pay_api_base="https://abc.example")   # R280: Google Play is built
    assert plan_view()["purchases"] == {"apple": False, "google": True, "web": False, "api_base": "https://abc.example"}


def test_the_purchase_routes_of_the_main_api_answer_as_today_even_with_the_web_on(plans_on):
    set_knobs(purchases_web_on=True, pay_api_base="https://abc.example")
    for store in ("apple", "google"):
        r = plans_api.handler(app_event(resource=f"/users/{{user_id}}/purchases/{store}", method="POST"), None)
        assert r["statusCode"] == 501 and body_of(r)["code"] == "purchases_unavailable" and body_of(r)["can_upgrade"] is False
    for hook in ("apple", "google", "web"):
        ev = app_event(resource=f"/purchases/webhooks/{hook}", method="POST")
        ev["requestContext"] = {}
        assert plans_api.handler(ev, None)["statusCode"] == 501
    assert entitlements.get(USER) is None


@pytest.mark.parametrize("knob,bad", [("purchases_web_on", "maybe"), ("pay_api_base", "http://insecure.example"), ("pay_api_base", "https://has space.example"), ("pay_tax_mode", "none"),
                                      ("past_due_grace_days", -1), ("refund_strikes_review", 0)])
def test_the_admin_script_refuses_bad_values(knob, bad):
    with pytest.raises(ValueError):
        plans._coerce(knob, bad)


def test_good_values_are_accepted_and_a_bad_stored_value_falls_back_to_the_default():
    assert plans._coerce("purchases_web_on", "true") is True and plans._coerce("pay_api_base", "https://x.example/") == "https://x.example" and plans._coerce("pay_tax_mode", "managed") == "managed"
    cfg = plans.clean_config({"purchases_web_on": "garbage", "pay_api_base": "http://nope"})
    assert cfg["purchases_web_on"] is False and cfg["pay_api_base"] == ""
