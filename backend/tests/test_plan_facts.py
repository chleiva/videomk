"""The public website's numbers (R309): frontend/src/data/plan-facts.json is generated from the plan definitions and must not be stale."""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "backend", "scripts", "gen_plan_facts.py")


def test_the_committed_plan_facts_are_what_the_generator_writes_now():
    r = subprocess.run([sys.executable, SCRIPT, "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_the_facts_are_the_plans():
    sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
    from common import plans
    from engine import format_options

    f = json.load(open(os.path.join(ROOT, "frontend", "src", "data", "plan-facts.json"), encoding="utf-8"))
    sys.path.insert(0, os.path.join(ROOT, "backend", "scripts"))
    import gen_plan_facts
    d = {k: v[0] for k, v in plans.KNOBS.items()}
    d.update(gen_plan_facts.PROD_KNOBS)   # the public site states what PRODUCTION runs (ledger scale 10)
    scale = d["credit_scale"]
    assert f["credits_per_minute"] == scale
    assert f["free"]["welcome_credits"] == d["welcome_credits"] and f["free"]["welcome_valid_days"] == d["welcome_valid_days"]
    assert f["free"]["cadence"] == ("weekly" if d["weekly_allowance"] else "daily")
    assert f["free"]["recurring_credits"] == (d["free_weekly_credits"] if d["weekly_allowance"] else d["free_daily_credits"])
    assert f["multiplier_4k"] == format_options.MULTIPLIER_4K
    for pid in plans.ORDER:
        assert f["plans"][pid]["max_seconds"] == plans.PLANS[pid]["max_seconds"] and f["plans"][pid]["credits_per_month"] == plans.PLANS[pid]["credits_per_month"] * scale
    assert f["plans"]["max"]["attachments_per_video"] == plans.TECHNICAL_MAX_PHOTOS


def test_the_site_build_refuses_stale_facts():
    assert "gen_plan_facts.py --check" in open(os.path.join(ROOT, "backend", "scripts", "site.sh"), encoding="utf-8").read()
