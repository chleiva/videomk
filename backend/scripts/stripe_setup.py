#!/usr/bin/env python3
"""Stripe setup for one stage, with the key taken from Secrets Manager (R444, docs/PAYMENTS_WEB_GOLIVE_R444.md). The key never passes through chat, a file, an argument or the screen.

    python backend/scripts/stripe_setup.py --stage qa                       # DRY RUN: reads Stripe (GET only) and says what it would create or change
    python backend/scripts/stripe_setup.py --stage qa --apply               # creates/updates the Products, the four Prices (lookup keys pro_monthly, pro_yearly, max_monthly, max_yearly),
                                                                            # the Customer Portal configuration and the webhook endpoint, and stores the endpoint's signing secret in
                                                                            # videomk/<stage>/pay/stripe (field webhook_secret; an older one moves to webhook_secret_previous)
    ... --fix-prices     with --apply: when a Price's amount differs from plans.PRICES_USD, a new Price takes over the lookup key (new customers only)

Where the keys live (names are fixed by the stack and by this script):
  videomk/<stage>/pay-setup/stripe   {"secret_key": "rk_test_..."}    the SETUP key: it can write Products, Prices, portal configurations and webhook endpoints. Delete the secret when the setup is done.
                                                                       Its name is deliberately NOT under videomk/<stage>/pay/stripe*, which the pay Lambdas may read.
  videomk/<stage>/pay/stripe         {"secret_key": "rk_test_...", "webhook_secret": "whsec_..."}   the RUNTIME key (read by the pay Lambdas) and the signing secret (written by this script)

Safe by default (no --apply = nothing is changed). Idempotent: a second --apply changes nothing. Test and live never mix: the QA stage refuses a live key; the prod stage needs a live key and --live.
This script makes the Stripe calls: do not run it before the owner has stored the keys (the runbook, section 3).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import pay_stripe_setup as core   # noqa: E402

WEBHOOK_PATH = "/purchases/webhooks/stripe"


def setup_secret_name(stage: str) -> str:
    return f"videomk/{stage}/pay-setup/stripe"


def runtime_secret_name(stage: str) -> str:
    return f"videomk/{stage}/pay/stripe"


def key_mode(key: str):
    return "live" if key.startswith(("sk_live_", "rk_live_")) else "test" if key.startswith(("sk_test_", "rk_test_")) else None


def check_mode(stage: str, mode, *, live_flag: bool) -> None:
    """The key's mode must be the stage's mode. QA is test mode; prod is live and needs --live on purpose."""
    if mode is None:
        sys.exit("that does not look like a Stripe key (sk_/rk_ test or live)")
    if stage != "prod" and mode == "live":
        sys.exit(f"refusing a LIVE key on stage '{stage}': only prod takes live keys")
    if stage == "prod" and mode == "test":
        sys.exit("refusing a TEST key on prod: the prod pay stack expects live events (use -c payLivemode=0 on the stack first if you really mean it)")
    if mode == "live" and not live_flag:
        sys.exit("this is a LIVE key: pass --live to change live mode on purpose")


def read_json_secret(sm, name: str) -> dict:
    try:
        raw = sm.get_secret_value(SecretId=name)["SecretString"]
    except sm.exceptions.ResourceNotFoundException:
        sys.exit(f"the secret {name} does not exist: create it first (docs/PAYMENTS_WEB_GOLIVE_R444.md section 3)")
    value = json.loads(raw)
    if not isinstance(value, dict):
        sys.exit(f"the secret {name} must be a JSON object")
    return value


def store_webhook_secret(sm, stage: str, whsec: str) -> None:
    """Merge the new signing secret into the runtime secret. An older one is kept as webhook_secret_previous so deliveries signed with it still verify while the old endpoint is being retired."""
    name = runtime_secret_name(stage)
    value = read_json_secret(sm, name)
    if value.get("webhook_secret") and value["webhook_secret"] != whsec:
        value["webhook_secret_previous"] = value["webhook_secret"]
    value["webhook_secret"] = whsec
    sm.put_secret_value(SecretId=name, SecretString=json.dumps(value))


def webhook_url_of(session, stage: str) -> str:
    outs = session.client("cloudformation").describe_stacks(StackName=f"videomk-{stage}-pay")["Stacks"][0]["Outputs"]
    base = next((o["OutputValue"] for o in outs if o["OutputKey"] == "PayApiUrl"), None)
    if not base:
        sys.exit(f"stack videomk-{stage}-pay has no PayApiUrl output: deploy it first (runbook section 2)")
    return base.rstrip("/") + WEBHOOK_PATH


def main(argv=None, *, boto_session=None, opener=None, log=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", required=True, choices=["qa", "prod"])
    ap.add_argument("--apply", action="store_true", help="really create or change things (default: show the plan)")
    ap.add_argument("--live", action="store_true", help="allow a LIVE-mode key (prod only)")
    ap.add_argument("--fix-prices", action="store_true", help="with --apply: replace a Price whose amount differs from the catalogue")
    ap.add_argument("--webhook-url", help="override the endpoint URL (default: the pay stack's PayApiUrl output + /purchases/webhooks/stripe)")
    ap.add_argument("--tax-behavior", choices=["exclusive", "inclusive", "unspecified"], default="exclusive")
    ap.add_argument("--no-store-secret", action="store_true", help="do not write the signing secret into Secrets Manager (it is then lost: Stripe shows it once)")
    a = ap.parse_args(argv)
    if boto_session is None:
        from pay_admin import session as stage_session
        boto_session = stage_session(a.stage, a.apply)
    sm = boto_session.client("secretsmanager")
    key = str(read_json_secret(sm, setup_secret_name(a.stage)).get("secret_key") or "").strip()
    mode = key_mode(key)
    check_mode(a.stage, mode, live_flag=a.live)
    url = a.webhook_url or webhook_url_of(boto_session, a.stage)
    if not url.startswith("https://"):
        sys.exit("the webhook url must be https")
    log(f"stage {a.stage}, Stripe mode: {mode}; {'APPLYING' if a.apply else 'dry run (only reads Stripe)'}; webhook {url}")
    sink = None
    if a.apply and not a.no_store_secret:
        sink = lambda whsec: store_webhook_secret(sm, a.stage, whsec)   # noqa: E731
    core.run(core.Setup(key, opener=opener), webhook_url=url, apply=a.apply, tax_behavior=a.tax_behavior, secret_sink=sink, fix_prices=a.fix_prices, log=log)
    if a.apply:
        log("done. Next: check with a dry run (it must report nothing to change), then delete the setup secret: "
            f"aws secretsmanager delete-secret --secret-id {setup_secret_name(a.stage)} --force-delete-without-recovery --profile <profile> --region <region>")


if __name__ == "__main__":
    main()
