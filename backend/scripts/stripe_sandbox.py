#!/usr/bin/env python3
"""Stripe TEST-MODE sandbox helper for QA (R444, docs/PAYMENTS_WEB_GOLIVE_R444.md section 5): subscriptions on a TEST CLOCK, so renewals, a failed renewal and its recovery can be seen in minutes.
It makes Stripe calls: run it only after the owner stored the keys (runbook section 3). TEST MODE ONLY (a live key is refused). Dry run unless --apply: it prints the calls it would make.

The key is the SETUP secret videomk/<stage>/pay-setup/stripe (test clocks, customers, payment methods and subscriptions need more than the runtime key may do). Nothing secret is printed.

  stripe_sandbox.py start   --stage qa --user <VideoMK user id> [--sku pro_monthly] [--apply]
        a test clock, a customer on it (metadata user_id), the test card pm_card_visa as default, a subscription with metadata user_id. The webhooks then reach the QA pay stack as for a real buy.
  stripe_sandbox.py advance --stage qa --clock clock_... --days 31 [--apply]        move the clock forward (a renewal happens, the webhook arrives)
  stripe_sandbox.py breakcard --stage qa --clock clock_... --customer cus_... [--apply]
        the card now fails when charged (Stripe's pm_card_chargeCustomerFail, number 4000 0000 0000 0341): advance the clock after this to see the failed renewal, grace and hold
  stripe_sandbox.py fixcard --stage qa --clock clock_... --customer cus_... [--apply]   a good card again (recovery)
  stripe_sandbox.py clean   --stage qa --clock clock_... [--apply]                  delete the clock (and with it the test customer and subscription)

The 3-D Secure, decline and dispute cards need a person at the Checkout page: see the checklist in the runbook.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import pay_stripe_setup as core   # noqa: E402
import stripe_setup as ss   # noqa: E402

GOOD, BAD = "pm_card_visa", "pm_card_chargeCustomerFail"


class Run:
    """Sends (apply) or prints (dry run) one Stripe call at a time."""

    def __init__(self, client, apply, log=print):
        self.c, self.apply, self.log, self.n = client, apply, log, 0

    def post(self, path, params, what):
        self.n += 1
        self.log(f"{'POST' if self.apply else 'would POST'} {path}  # {what}")
        if not self.apply:
            return {"id": f"(new {what})"}
        return self.c.post(path, params, f"sandbox-{int(time.time())}-{self.n}")

    def delete(self, path, what):
        self.log(f"{'DELETE' if self.apply else 'would DELETE'} {path}  # {what}")
        if not self.apply:
            return {}
        return self.c.c._call("DELETE", path, {}, idempotency_key=f"sandbox-del-{int(time.time())}")   # R450: self.c is the Setup wrapper, the HTTP client is its .c (clean raised AttributeError)


def start(run, client, *, user, sku, now):
    price = (client.get("/v1/prices", {"lookup_keys": [sku], "active": True, "limit": 1}).get("data") or [{}])[0].get("id")
    if not price:
        sys.exit(f"no Stripe price with lookup key {sku}: run stripe_setup.py --apply first")
    clock = run.post("/v1/test_helpers/test_clocks", {"frozen_time": int(now), "name": f"videomk sandbox {user[:8]}"}, "test clock")
    cust = run.post("/v1/customers", {"test_clock": clock["id"], "metadata": {"user_id": user}, "email": f"sandbox+{user[:8]}@example.com", "payment_method": GOOD,
                                      "invoice_settings": {"default_payment_method": GOOD}}, "customer on the clock with a good card")
    sub = run.post("/v1/subscriptions", {"customer": cust["id"], "items": [{"price": price}], "metadata": {"user_id": user, "sku": sku}}, "subscription")
    run.log(f"clock {clock['id']}  customer {cust['id']}  subscription {sub['id']}  (keep these ids for advance / breakcard / clean)")
    return clock, cust, sub


def advance(run, *, clock, days, now):
    return run.post(f"/v1/test_helpers/test_clocks/{clock}/advance", {"frozen_time": int(now) + int(days) * 86400}, f"advance {days} days")


def swap_card(run, *, customer, method):
    # R450: attaching a test token (pm_card_...) creates a NEW payment method with its own id: that id is the default, not the token name (Stripe answered 400 for the token name)
    pm = run.post(f"/v1/payment_methods/{method}/attach", {"customer": customer}, "attach the card")
    return run.post(f"/v1/customers/{customer}", {"invoice_settings": {"default_payment_method": pm["id"]}}, "make it the default")


def main(argv=None, *, boto_session=None, opener=None, log=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["start", "advance", "breakcard", "fixcard", "clean"])
    ap.add_argument("--stage", required=True, choices=["qa"], help="test mode lives on QA only")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--user")
    ap.add_argument("--sku", default="pro_monthly")
    ap.add_argument("--clock")
    ap.add_argument("--customer")
    ap.add_argument("--days", type=int, default=31)
    a = ap.parse_args(argv)
    if boto_session is None:
        from pay_admin import session as stage_session
        boto_session = stage_session(a.stage, False)
    key = str(ss.read_json_secret(boto_session.client("secretsmanager"), ss.setup_secret_name(a.stage)).get("secret_key") or "").strip()
    if ss.key_mode(key) != "test":
        sys.exit("the sandbox helper works with a TEST-mode key only")
    client = core.Setup(key, opener=opener)
    run = Run(client, a.apply, log)
    now = time.time()
    if a.command == "start":
        if not a.user:
            sys.exit("start needs --user <VideoMK user id>")
        return start(run, client, user=a.user, sku=a.sku, now=now)
    if not a.clock:
        sys.exit(f"{a.command} needs --clock")
    if a.command == "advance":
        frozen = int(client.get(f"/v1/test_helpers/test_clocks/{a.clock}").get("frozen_time") or now)
        return advance(run, clock=a.clock, days=a.days, now=frozen)
    if a.command in ("breakcard", "fixcard"):
        if not a.customer:
            sys.exit(f"{a.command} needs --customer")
        return swap_card(run, customer=a.customer, method=BAD if a.command == "breakcard" else GOOD)
    return run.delete(f"/v1/test_helpers/test_clocks/{a.clock}", "delete the clock")


if __name__ == "__main__":
    main()
