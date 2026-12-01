"""Owner decision (1 Dec 2026): Pro USD 20 for 30 credits, Max USD 100 for 200 credits; Max's price per credit is below Pro's (25 percent). Deterministic, USD 0."""
import pytest

from common import plans, wallet


def _per_credit(plan, interval):
    return plans.PRICES_USD[plan][interval] / (12 if interval == "yearly" else 1) / plans.PLANS[plan]["credits_per_month"]


@pytest.mark.parametrize("interval", ["monthly", "yearly"])
def test_max_credit_is_below_pro_and_within_5_to_30_percent(interval):
    ratio = _per_credit("max", interval) / _per_credit("pro", interval)
    assert ratio < 1.0 and 0.70 <= ratio <= 0.95


def test_launch_prices_credits_and_net_value_of_the_cheapest_credit():
    assert plans.PRICES_USD == {"pro": {"monthly": 20.00, "yearly": 200.00}, "max": {"monthly": 100.00, "yearly": 1000.00}}
    for p in plans.PRICES_USD.values():
        assert p["yearly"] == 10 * p["monthly"]
    assert (plans.PLANS["max"]["credits_per_month"], plans.PLANS["max"]["credits_cap"], plans.PLANS["max"]["rollover_months"]) == (200, 400, 1)
    cheapest = min(_per_credit(p, "yearly") for p in ("pro", "max")) * 0.85
    assert plans.KNOBS["net_credit_value_usd"][0] == pytest.approx(cheapest, abs=0.001)


def test_the_weekly_release_of_a_max_month_sums_exactly_at_both_scales():
    assert wallet.tranches(200) == [50] * 4 and wallet.tranches(2000) == [500] * 4
