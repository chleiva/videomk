"""R262: the price list v3 (common/pricing.py): line items for the "Why N credits?" sheet, the two minute-4+ knobs, the public price list, the golden vectors (tests/fixtures/price_vectors.json) that the server tests and the
client agents share, parity with R248 while the new knobs are at their defaults, and the quote's `credits_lines`. Pure functions plus the quote handler; no model, no AWS write."""
import json
import math
import os
import random
import sys

import pytest

import quote_api
from common import plans, pricing, pricing_labels
from tests.test_quote_api import A, QUOTE, funded, key_and_config, quote  # noqa: F401  (fixtures)
from tests.test_hardening import launcher  # noqa: F401  (fixture)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import gen_price_vectors  # noqa: E402

LAUNCH = gen_price_vectors.LAUNCH
VECTORS = os.path.join(os.path.dirname(__file__), "fixtures", "price_vectors.json")

# the doc's worked examples (docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md section 1.2), x10 credits, worked out by hand there
DOC_X10 = {"ex1": 70, "ex2": 342, "ex3": 21, "ex4": 39, "ex5": 174, "ex6": 10, "ex7": 174, "ex8": 183, "ex9": 720, "ex10": 138}   # 30 Nov 2026: 4K is 60 a minute flat (owner): ex1 was 40, ex2 232, ex9 540


def reference(minutes, four_k, photos, source_seconds, scale, k=LAUNCH):
    """The formula in ten lines, written again from the doc and sharing nothing with common/pricing.py."""
    m = max(1, min(12, math.ceil(round(float(minutes), 6))))
    r1 = k["credits_per_output_minute"] * (k["credits_4k_multiplier"] if four_k else 1)
    r2 = (k["credits_4k_per_minute_long"] if four_k else k["credits_per_output_minute_long"]) or r1
    video = min(m, 3) * r1 + max(0, m - 3) * r2
    sources = sum(max(k["source_min_credits"], min(240, max(1, math.ceil(s / 60.0 - 1e-9))) * k["source_minute_credits"]) for s in source_seconds if s > k["source_free_seconds"])
    items = math.ceil(max(0, photos + len(source_seconds) - k["attachments_free"]) / k["attachments_per_credit"] - 1e-9)
    return max(1, math.ceil((video + sources + items) * scale / 10 - 1e-9))


def v2(minutes=1, four_k=False, photos=0, videos=(), scale=10, **knobs):
    cfg = {**LAUNCH, "credit_scale": scale, "pricing_model": "v2", **knobs}
    return pricing.price(minutes, multiplier=6.0 if four_k else 1.0, n_photos=photos, source_seconds=list(videos), cfg=cfg)


# ======================================================================== the golden vectors
def test_the_golden_file_is_exactly_what_the_function_makes():
    assert json.load(open(VECTORS)) == json.loads(json.dumps(gen_price_vectors.build())), "run: python backend/scripts/gen_price_vectors.py --write"


def test_the_docs_worked_examples_at_scale_10_and_scale_1():
    d = {c["id"]: c for c in json.load(open(VECTORS))["cases"]}
    assert {k: d[k]["scale10"]["credits"] for k in DOC_X10} == DOC_X10
    assert {k: d[k]["scale1"]["credits"] for k in DOC_X10} == {k: math.ceil(v / 10) for k, v in DOC_X10.items()}   # today's ledger: the same price rounded up once
    assert {k: d[k]["v1"]["scale10"] for k in ("ex1", "ex9", "ex10", "ex6")} == {"ex1": 30, "ex9": 360, "ex10": 120, "ex6": 10}   # what the dark model v1 would charge: no attachments, no sources, 4K x3


def test_every_vector_adds_up_and_matches_the_independent_reference():
    for c in json.load(open(VECTORS))["cases"]:
        i = c["input"]
        for scale in (10, 1):
            got = c[f"scale{scale}"]
            assert got["credits"] == reference(i["minutes"], i["four_k"], i["photos"], i["source_seconds"], scale), (c["id"], scale)
            assert round(sum(ln["credits"] for ln in got["lines"]) + got["rounding"], 3) == got["credits"], (c["id"], scale)
            assert 0 <= got["rounding"] < 1


def test_the_function_matches_the_reference_on_random_requests_at_several_scales():
    rnd = random.Random(262)
    for _ in range(400):
        minutes = rnd.choice([0.2, 0.5, 1, 1.01, 2.5, 3, 3.01, 4, 7, 12, 40])
        photos, vids = rnd.choice([0, 3, 20, 21, 90, 500]), [rnd.choice([5, 15, 20, 21, 59, 61, 600, 2400, 9000, 30000]) for _ in range(rnd.choice([0, 1, 3, 25]))]
        four_k = rnd.random() < 0.4
        for scale in (1, 10, 3):
            assert v2(minutes, four_k, photos, vids, scale=scale)["credits"] == reference(minutes, four_k, photos, vids, scale), (minutes, four_k, photos, vids, scale)


# ======================================================================== the two new knobs, and parity while they are at their defaults
def test_with_the_tier_knobs_at_their_defaults_the_price_is_exactly_the_r248_price():
    """R248's v2 arithmetic, copied: a flat rate for every minute. Defaults (0 = the first rate) must give the same number to the credit."""
    def r248(minutes, mult, photos, videos, scale, base=10.0, per_min=1.0, floor=3.0):
        m = max(1, min(12, math.ceil(round(float(minutes), 6))))
        out = m * mult * base
        src = sum(max(floor, max(1, min(240, math.ceil(s / 60.0))) * per_min) for s in videos if s > 20)
        att = math.ceil(max(0, photos + len(videos) - 20) / 7.0)
        return max(1, math.ceil((out + src + att) * scale / 10.0 - 1e-9))
    rnd = random.Random(248)
    for _ in range(300):
        minutes, photos = rnd.choice([0.5, 1, 3, 4, 5, 9, 12, 20]), rnd.choice([0, 5, 25, 120])
        vids = [rnd.choice([10, 30, 90, 700]) for _ in range(rnd.choice([0, 2, 9]))]
        four_k = rnd.random() < 0.5
        for scale in (1, 10):
            cfg = {"credit_scale": scale, "pricing_model": "v2"}   # the knobs as plans.KNOBS ships them
            got = pricing.price(minutes, multiplier=6.0 if four_k else 1.0, n_photos=photos, source_seconds=vids, cfg={**{k: v[0] for k, v in plans.KNOBS.items()}, **cfg})["credits"]
            assert got == r248(minutes, 6.0 if four_k else 1.0, photos, vids, scale)   # the knob default of the 4K multiplier is 6 since 30 Nov 2026 (60 a minute, flat)


def test_the_shipped_defaults_of_the_new_knobs_change_nothing():
    assert plans.KNOBS["credits_per_output_minute_long"][0] == 0.0 and plans.KNOBS["credits_4k_per_minute_long"][0] == 0.0 and plans.KNOBS["pricing_model"][0] == "v1" and plans.KNOBS["credit_scale"][0] == 1
    assert plans.KNOBS["ledger_on"][0] is False and plans.KNOBS["usage_api_on"][0] is False
    plans.set_config({})
    try:
        for minutes in (1, 3, 4, 12):
            for mult in (1.0, 3.0):
                assert pricing.price(minutes, multiplier=mult, model="v2")["credits"] == minutes * mult * 1  # v2 at scale 1, no extras: 10 units a minute = 1 credit
                assert pricing.price(minutes, multiplier=mult, model="v1", v1_multiplier=mult)["credits"] == minutes * mult
    finally:
        plans.set_config(None)


def test_minutes_four_and_up_use_their_own_rate_for_1080p_and_4k():
    assert v2(3)["credits"] == 30 and v2(4)["credits"] == 42 and v2(12)["credits"] == 30 + 9 * 12
    assert v2(3, four_k=True)["credits"] == 180 and v2(4, four_k=True)["credits"] == 240 and v2(12, four_k=True)["credits"] == 720   # 4K is flat: 60 a minute for every minute (owner, 30 Nov 2026)
    flat = v2(5, four_k=True, credits_4k_per_minute_long=0)   # 0 = the 4K rate of minutes 1 to 3: the same 60 (flat)
    assert flat["credits"] == 300 and [ln["key"] for ln in flat["lines"]] == ["video_4k", "video_4k_long"] and flat["lines"][1]["rate"] == 60
    assert v2(5, four_k=True, credits_4k_per_minute_long=50)["credits"] == 3 * 60 + 2 * 50   # the knob can still make minutes 4 and up differ
    assert v2(5, credits_per_output_minute_long=0)["credits"] == 50


# ======================================================================== the lines
def test_lines_say_exactly_how_the_number_was_made():
    r = v2(5, True, 84, [15] * 13 + [600] * 3)   # ex2
    assert r["credits"] == 342 == r["total"] and r["rounding"] == 0 and r["model"] == "v2" and r["scale"] == 10 and len(r["rates_version"]) == 8
    by = {ln["key"]: ln for ln in r["lines"]}
    assert list(by) == ["video_4k", "video_4k_long", "sources", "items"]
    assert (by["video_4k"]["quantity"], by["video_4k"]["rate"], by["video_4k"]["credits"], by["video_4k"]["unit"]) == (3, 60, 180, "minute")
    assert (by["video_4k_long"]["quantity"], by["video_4k_long"]["rate"], by["video_4k_long"]["credits"]) == (2, 60, 120)
    assert (by["sources"]["quantity"], by["sources"]["rate"], by["sources"]["credits"], by["sources"]["detail"]["videos"]) == (30, 1, 30, 3)
    assert (by["items"]["quantity"], by["items"]["per"], by["items"]["rate"], by["items"]["credits"], by["items"]["detail"]["free"]) == (80, 7, 1, 12, 20)
    assert all(ln["label_key"] == f"credits.line.{ln['key']}" for ln in r["lines"])


def test_the_single_rounding_line_and_the_minimum_applied_note():
    r = v2(1, False, 21, [60], scale=1)   # 10 + a 1 minute source that pays the 3 minimum + 1 block: 14 units = 1.4 credits -> 2
    assert r["credits"] == 2 and round(r["rounding"], 4) == 0.6 and round(sum(ln["credits"] for ln in r["lines"]), 4) == 1.4
    src = [ln for ln in r["lines"] if ln["key"] == "sources"][0]
    assert src["detail"]["minimum_applied"] == 1 and src["detail"]["minimum_each"] == 0.3 and src["credits"] == 0.3


def test_v1_has_one_line_and_the_same_credits_as_the_wallet_always_charged():
    from common import wallet
    for minutes, res in ((0.2, None), (2, "1080p"), (3, "2160p"), (12, "2160p")):
        r = pricing.price(minutes, multiplier=1, model="v1", v1_multiplier=3 if res == "2160p" else 1, cfg={"credit_scale": 1})
        assert r["credits"] == wallet.credits_for_minutes(minutes, res) and len(r["lines"]) == 1 and r["lines"][0]["credits"] == r["credits"] and r["rounding"] == 0 and r["total"] == r["credits"]
    x10 = pricing.price(2, multiplier=1, model="v1", v1_multiplier=3, cfg={"credit_scale": 10})
    assert x10["credits"] == 60 and x10["lines"][0]["key"] == "video_4k" and x10["lines"][0]["rate"] == 30


def test_every_label_key_has_english_and_spanish_words_without_numbers():
    keys = {ln["label_key"] for ex in pricing.EXAMPLES for ln in pricing.example_price(ex, {**LAUNCH, "credit_scale": 10, "pricing_model": "v2"})["lines"]} | {"credits.line.rounding", "credits.line.total"}
    for lang in (pricing_labels.EN, pricing_labels.ES):
        assert keys <= set(lang) and not [k for k in lang if any(ch.isdigit() for ch in lang[k]) and k != "credits.line.video_long" and k != "credits.line.video_4k_long" and k != "credits.line.video_4k"]
    assert set(pricing_labels.EN) == set(pricing_labels.ES)


# ======================================================================== the public price list
def test_the_price_list_is_the_same_function_with_no_account_data(monkeypatch):
    cfg = {**LAUNCH, "credit_scale": 10, "pricing_model": "v2"}
    pl = pricing.price_list(cfg)
    assert pl["active"] is True and pl["credit_scale"] == 10 and pl["unit"] == "credits" and pl["rules"]["rounding"] == "up_once" and pl["rules"]["minimum_credits"] == 10 and pl["rules"]["max_minutes"] == 12
    assert pl["rates"]["video"]["first"] == 10 and pl["rates"]["video"]["long"] == 12 and pl["rates"]["video_4k"]["first"] == 60 and pl["rates"]["video_4k"]["long"] == 60
    assert pl["rates"]["sources"] == {"per_minute": 1.0, "minimum_each": 3.0, "free_seconds": 20, "max_minutes": 240, "per": "started minute of each attached video longer than free_seconds"}
    assert pl["rates"]["items"]["free"] == 20 and pl["rates"]["items"]["per"] == 7 and pl["rates"]["items"]["credits"] == 1.0
    assert [e["id"] for e in pl["examples"]] == [f"ex{i}" for i in range(1, 9)] and {e["id"]: e["total"] for e in pl["examples"]} == {k: v for k, v in DOC_X10.items() if k not in ("ex9", "ex10")}
    assert pl["labels"]["en"]["credits.line.sources"] and pl["labels"]["es"]["credits.line.sources"]
    json.dumps(pl)
    blob = json.dumps(pl).lower()
    assert not any(w in blob for w in ("user", "email", "token", "balance", "sub\""))   # nothing about anybody
    s1 = pricing.price_list({**cfg, "credit_scale": 1})
    assert s1["rates"]["video"]["first"] == 1.0 and s1["rates"]["items"]["credits"] == 0.1 and {e["id"]: e["total"] for e in s1["examples"]}["ex2"] == 35


def test_the_price_list_is_inactive_while_the_model_is_v1():
    assert pricing.price_list({**LAUNCH, "credit_scale": 1, "pricing_model": "v1"})["active"] is False
    plans.set_config({})
    try:
        import capabilities_api
        info = capabilities_api.pricing_info()
        assert info["model"] == "v1" and info["list"]["active"] is False and info["quote_required"] is False
    finally:
        plans.set_config(None)


# ======================================================================== the quote
def test_the_quote_returns_credits_lines_and_keeps_the_old_fields(launcher, monkeypatch):  # noqa: F811
    funded(A, 1000)
    plans.set_config({"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12.0, "credits_4k_per_minute_long": 60.0})
    status, q = quote(launcher, A, target_minutes=5, resolution="2160p", declared={"photos": 84, "videos": [15] * 13 + [600] * 3})
    assert status == 200 and q["credits"] == 342 == sum(ln["credits"] for ln in q["credits_lines"]) + q["credits_rounding"]
    assert [ln["key"] for ln in q["credits_lines"]] == ["video_4k", "video_4k_long", "sources", "items"] and q["rates_version"]
    assert [p["kind"] for p in q["credits_parts"]] == ["video", "long_sources", "attachments"] and q["breakdown"]["minutes"] == 5   # the old fields are still there


def test_the_quote_under_the_default_v1_has_one_line(launcher):  # noqa: F811
    funded(A, 1000)
    status, q = quote(launcher, A, target_minutes=3)
    assert status == 200 and q["model"] == "v1" and q["credits"] == 3 and len(q["credits_lines"]) == 1 and q["credits_lines"][0]["credits"] == 3
