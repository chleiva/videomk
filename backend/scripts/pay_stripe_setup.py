#!/usr/bin/env python3
"""One-time Stripe setup for the web (R279, docs/PAYMENTS_SLICE1_2026-11-30.md): the products and prices with their lookup keys, the Customer Portal configuration, and the webhook endpoint.

    python backend/scripts/pay_stripe_setup.py --key-file ~/stripe-test-setup.key --webhook-url https://<PayApiUrl>/purchases/webhooks/stripe --secret-out ~/whsec-qa.txt          # shows the plan only
    ... --apply                                                                                                                                                               # does it

Safe by default: WITHOUT --apply nothing is sent (it prints what it would create). With --apply it is idempotent: a price whose lookup key already exists is left alone, the portal configuration is created once (found again by its metadata), the webhook endpoint is created only if the URL has none. The key is read from a FILE (never an argument, never an environment variable,
never printed); use a short-lived SETUP key (design A16: it creates Products, Prices, portal configurations and webhook endpoints), NOT the restricted runtime key. The new endpoint's signing secret
(whsec_..., shown by Stripe once) is written to --secret-out with permissions 0600 and is never printed: put it in Secrets Manager `videomk/<stage>/pay/stripe` as "webhook_secret".
Test-mode keys (sk_test_ / rk_test_) on QA, live keys on prod: the script says which mode the key is in and asks for --live to touch live mode.
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import pay_catalog, pay_stripe, plans   # noqa: E402

TAX_CODE = "txcd_10105001"   # AI as a service, personal use (design 2.4); business use is txcd_10105002 (M: confirm in the Dashboard)
NAMES = {"pro": "VideoMK Pro", "max": "VideoMK Max"}


def minor(usd: float) -> int:
    return int(round(float(usd) * 100))


def plan_prices():
    """[(lookup_key, plan, interval, unit_amount_minor)] for every active plan SKU: the US base prices of plans.PRICES_USD (design 2.1; one currency at launch)."""
    out = []
    for sku in pay_catalog.active_plan_skus():
        usd = plans.PRICES_USD[sku["plan"]]["yearly" if sku["interval"] == "year" else "monthly"]
        out.append((sku["stripe"], sku["plan"], sku["interval"], minor(usd)))
    return out


def _fix_product(client, plan, product_id, apply, log, seen):
    """The product's name and tax code follow the script (the product is found from its price). Only a real, readable product is touched."""
    if not product_id or plan in seen:
        return
    seen.add(plan)
    prod = client.get(f"/v1/products/{product_id}")
    if not prod.get("id"):
        return
    want = {"name": NAMES[plan], "tax_code": TAX_CODE}
    diff = {k: v for k, v in want.items() if prod.get(k) != v and not (k == "tax_code" and isinstance(prod.get(k), dict))}
    if diff:
        log(f"product {product_id}: {', '.join(sorted(diff))} differ" + (" (updating)" if apply else " (dry run)"))
        if apply:
            client.post(f"/v1/products/{product_id}", diff, f"setup-product-fix-{plan}-" + "-".join(sorted(diff)))


def run(client, *, webhook_url, apply, tax_behavior="exclusive", secret_out=None, secret_sink=None, fix_prices=False, log=print):
    steps = {"products": {}, "prices": {}, "portal": None, "webhook": None}
    prices_by_product = {}
    seen_products = set()
    for key, plan, interval, amount in plan_prices():
        existing = client.get("/v1/prices", {"lookup_keys": [key], "active": True, "limit": 1}).get("data") or []
        if existing:
            have_amount = existing[0].get("unit_amount")
            if have_amount is not None and int(have_amount) != amount:   # a Stripe price's amount can never be edited: a new price takes over the lookup key (new customers only), and only on request
                log(f"price {key}: DRIFT, Stripe has {have_amount} and the catalogue says {amount}" + (" (a new price takes the lookup key over)" if apply and fix_prices else ": pass --fix-prices with --apply to replace it"))
                if apply and fix_prices:
                    price = client.post("/v1/prices", {"product": existing[0].get("product"), "currency": "usd", "unit_amount": amount, "recurring": {"interval": interval}, "lookup_key": key,
                                                       "transfer_lookup_key": True, "tax_behavior": tax_behavior}, f"setup-price-{key}-{amount}")
                    steps["prices"][key] = price["id"]
                    prices_by_product.setdefault(plan, {"product": existing[0].get("product"), "prices": []})["prices"].append(price["id"])
                    continue
            else:
                log(f"price {key}: exists ({existing[0]['id']}), left alone")
            steps["prices"][key] = existing[0]["id"]
            prices_by_product.setdefault(plan, {"product": existing[0].get("product"), "prices": []})["prices"].append(existing[0]["id"])
            _fix_product(client, plan, existing[0].get("product"), apply, log, seen_products)
            continue
        log(f"price {key}: {amount} minor units USD per {interval} for {NAMES[plan]}" + ("" if apply else "  (dry run)"))
        if not apply:
            continue
        if plan not in steps["products"]:
            found = client.get("/v1/products", {"active": True, "limit": 100}).get("data") or []
            prod = next((p for p in found if (p.get("metadata") or {}).get("videomk_plan") == plan), None) or client.post("/v1/products", {"name": NAMES[plan], "tax_code": TAX_CODE, "metadata": {"videomk_plan": plan}}, f"setup-product-{plan}")
            steps["products"][plan] = prod["id"]
        price = client.post("/v1/prices", {"product": steps["products"][plan], "currency": "usd", "unit_amount": amount, "recurring": {"interval": interval}, "lookup_key": key, "tax_behavior": tax_behavior}, f"setup-price-{key}")
        steps["prices"][key] = price["id"]
        prices_by_product.setdefault(plan, {"product": steps["products"][plan], "prices": []})["prices"].append(price["id"])
    portal = {"business_profile": {"headline": "Manage your VideoMK plan"}, "metadata": {"videomk": "pay-v1"}, "default_return_url": None,
              "features": {"customer_update": {"enabled": True, "allowed_updates": ["email", "name", "address", "tax_id"]}, "invoice_history": {"enabled": True}, "payment_method_update": {"enabled": True},
                           "subscription_cancel": {"enabled": True, "mode": "at_period_end", "proration_behavior": "none"},
                           # an upgrade is charged at once (always_invoice: the new plan's credits start at once, so the difference is paid at once) and a downgrade or a shorter interval waits for the
                           # renewal (the engine's anchor rules assume exactly this; without schedule_at_period_end Stripe would apply a downgrade immediately)
                           "subscription_update": {"enabled": True, "default_allowed_updates": ["price"], "proration_behavior": "always_invoice",
                                                   "schedule_at_period_end": {"conditions": [{"type": "decreasing_item_amount"}, {"type": "shortening_interval"}]},
                                                   "products": [{"product": v["product"], "prices": v["prices"]} for v in prices_by_product.values() if v["product"]]}}}
    portal = {k: v for k, v in portal.items() if v is not None}
    log("customer portal: cancel at period end, switch among the plans, invoices, update card" + ("" if apply else "  (dry run)"))
    mine = [c for c in (client.get("/v1/billing_portal/configurations", {"limit": 100}).get("data") or []) if (c.get("metadata") or {}).get("videomk") == "pay-v1"]
    if mine:
        log(f"customer portal: configuration {mine[0]['id']} exists, left alone")
        steps["portal"] = mine[0]["id"]
    elif apply:
        steps["portal"] = client.post("/v1/billing_portal/configurations", portal, "setup-portal-v1")["id"]
    have = [w for w in (client.get("/v1/webhook_endpoints", {"limit": 100}).get("data") or []) if w.get("url") == webhook_url]
    if have:
        steps["webhook"] = have[0]["id"]
        listens = set(have[0].get("enabled_events") or [])
        if listens and listens != set(pay_stripe.HANDLED_EVENTS):   # the event list in code is the truth: bring the endpoint in line (its secret does not change)
            log(f"webhook endpoint {webhook_url}: exists ({have[0]['id']}), its event list differs from the code's {len(pay_stripe.HANDLED_EVENTS)}" + (" (updating)" if apply else " (dry run)"))
            if apply:
                client.post(f"/v1/webhook_endpoints/{have[0]['id']}", {"enabled_events": list(pay_stripe.HANDLED_EVENTS)}, "setup-webhook-events-" + hashlib.sha256(",".join(sorted(pay_stripe.HANDLED_EVENTS)).encode()).hexdigest()[:12])
        else:
            log(f"webhook endpoint {webhook_url}: exists ({have[0]['id']}), left alone (its secret was shown once, when it was created)")
    else:
        log(f"webhook endpoint {webhook_url}: would listen to {len(pay_stripe.HANDLED_EVENTS)} events" + ("" if apply else "  (dry run)"))
        if apply:
            ep = client.post("/v1/webhook_endpoints", {"url": webhook_url, "enabled_events": list(pay_stripe.HANDLED_EVENTS), "api_version": pay_stripe.API_VERSION, "description": "videomk pay stack"}, "setup-webhook-v1")
            steps["webhook"] = ep["id"]
            if secret_sink and ep.get("secret"):   # the caller keeps it (stripe_setup.py puts it straight into Secrets Manager): it is never printed
                secret_sink(ep["secret"])
                log("signing secret handed to the caller (not shown)")
            if secret_out and ep.get("secret"):
                fd = os.open(secret_out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(ep["secret"])
                log(f"signing secret written to {secret_out} (0600). Put it in Secrets Manager as webhook_secret; it is not shown again.")
    return steps


class Setup:
    """The same urllib client as the runtime, with the two generic calls the setup needs."""

    def __init__(self, key, opener=None):
        self.c = pay_stripe.StripeClient(key, opener=opener)

    def get(self, path, params=None):
        return self.c._call("GET", path, params)

    def post(self, path, params, idem):
        return self.c._call("POST", path, params, idempotency_key=idem)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--key-file", required=True, help="a file holding the Stripe setup key (never an argument)")
    ap.add_argument("--webhook-url", required=True, help="https://<PayApiUrl>/purchases/webhooks/stripe")
    ap.add_argument("--secret-out", help="where to write the new endpoint's signing secret (0600)")
    ap.add_argument("--tax-behavior", choices=["exclusive", "inclusive", "unspecified"], default="exclusive")
    ap.add_argument("--apply", action="store_true", help="really create things (default: show the plan)")
    ap.add_argument("--live", action="store_true", help="allow a LIVE-mode key")
    a = ap.parse_args(argv)
    if not a.webhook_url.startswith("https://"):
        sys.exit("the webhook url must be https")
    key = open(os.path.expanduser(a.key_file)).read().strip()
    mode = "live" if key.startswith(("sk_live_", "rk_live_")) else "test" if key.startswith(("sk_test_", "rk_test_")) else None
    if mode is None:
        sys.exit("that does not look like a Stripe key (sk_/rk_ test or live)")
    if mode == "live" and not a.live:
        sys.exit("this is a LIVE key: pass --live to change live mode on purpose")
    print(f"Stripe mode: {mode}; {'APPLYING' if a.apply else 'dry run (nothing is sent that changes anything)'}")
    run(Setup(key), webhook_url=a.webhook_url, apply=a.apply, tax_behavior=a.tax_behavior, secret_out=a.secret_out)


if __name__ == "__main__":
    main()
