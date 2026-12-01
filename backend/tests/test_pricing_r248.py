"""R248 (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md): the price of a video in one pure module. The worked cases of docs/CREDITS_VS_COST_AUDIT_2026-11-30.md (plain, A, B, C, D) at ledger
scale 1 and 10, v1 parity with what the wallet always charged, the token rules, the capacity and ETA models, the R199 alarm's net credit value and its room for attachments and sources.
Deterministic: no AWS except where the alarm reads a row (moto), no model, no network, USD 0."""
import hashlib
import hmac
import math

import pytest

from common import plans, pricing, wallet
from engine import costs, format_options

KEY = b"k" * 32


def mac(domain, value):
    return hmac.new(KEY, f"{domain}\0{value}".encode(), hashlib.sha256).hexdigest()


def cfg(**kw):
    return plans.clean_config({"pricing_model": "v2", **kw})


@pytest.fixture(autouse=True)
def clean_config():
    plans.set_config(None)
    yield
    plans.set_config(None)


def v2(minutes, photos=0, sources=(), res=None, **knobs):
    v1m, v2m = pricing.multipliers(res, cfg(**knobs))
    return pricing.price(minutes, multiplier=v2m, v1_multiplier=v1m, n_photos=photos, source_seconds=list(sources), cfg=cfg(**knobs))


# ======================================================================== the audit's worked cases
CASES = {   # name: (minutes, photos, source seconds of every video, credits at scale 10, at scale 1)
    "plain 1 min text": (1, 0, [], 10, 1),
    "A: 22 videos of 15 s + 75 photos, 30 s": (0.5, 75, [15] * 22, 21, 3),         # 10 + ceil(77 / 7) = 21; scale 1: 2.1 -> 3
    "B: 16 min source + 40 photos, 2 min": (2, 40, [16 * 60], 39, 4),                # 20 + 16 + ceil(21 / 7) = 39; 3.9 -> 4
    "C: three 40 min sources, 5 min": (5, 0, [40 * 60] * 3, 170, 17),                # 50 + 3 x 40
    "D: 100 videos of 15 s + 400 photos, 3 min": (3, 400, [15] * 100, 99, 10),       # 30 + ceil(480 / 7) = 99; 9.9 -> 10
}


@pytest.mark.parametrize("name", CASES)
def test_the_audits_worked_cases_at_scale_10_and_scale_1(name):
    minutes, photos, sources, at10, at1 = CASES[name]
    assert v2(minutes, photos, sources, credit_scale=10)["credits"] == at10
    assert v2(minutes, photos, sources, credit_scale=1)["credits"] == at1


def test_the_parts_add_up_to_the_unrounded_total_and_are_for_the_server():
    r = v2(3, 400, [15] * 100, credit_scale=10)
    assert [p["kind"] for p in r["parts"]] == ["video", "attachments"] and sum(p["credits"] for p in r["parts"]) == 99.0
    b = r["breakdown"]
    assert (b["attachments"], b["attachments_billed"], b["attachment_units"], b["output_units"], b["raw_units"]) == (500, 480, 69.0, 30.0, 99.0) and b["rounded_up_by"] == 0.0
    c = v2(5, 0, [2400] * 3, credit_scale=10)
    assert [p["kind"] for p in c["parts"]] == ["video", "long_sources"] and c["breakdown"]["sources"] == [{"seconds": 2400.0, "minutes": 40, "units": 40.0}] * 3
    s1 = v2(0.5, 75, [15] * 22, credit_scale=1)   # 2.1 rounded up once to 3
    assert s1["credits"] == 3 and s1["breakdown"]["rounded_up_by"] == pytest.approx(0.9)


def test_a_plain_video_costs_the_same_under_v1_and_v2_at_every_scale():
    for scale in (1, 10):
        for m in (0.1, 0.25, 0.5, 1, 1.01, 2, 2.5, 3, 5, 8, 12, 99):
            for res in (None, "720p", "1080p", "2160p", "nonsense"):
                v1 = pricing.price(m, multiplier=1, model="v1", v1_multiplier=format_options.credits_multiplier(res), cfg=cfg(credit_scale=scale))
                # 30 Nov 2026 (owner): 4K is 6 x in v2 (60 a minute, flat) and stays 3 x in the dark v1 until the flip; every other resolution is the same number in both
                assert v2(m, res=res, credit_scale=scale)["credits"] == v1["credits"] * (2 if res == "2160p" else 1), (scale, m, res)


def test_twenty_attachments_are_free_and_the_21st_costs_a_block():
    assert v2(1, 20, credit_scale=10)["credits"] == 10 and v2(1, 21, credit_scale=10)["credits"] == 11
    assert v2(1, 27, credit_scale=10)["credits"] == 11 and v2(1, 28, credit_scale=10)["credits"] == 12            # one credit per started block of 7
    assert v2(1, 20, [15], credit_scale=10)["credits"] == 11                                                       # a short video counts as an attachment like a photo


def test_a_source_over_20_seconds_pays_its_minutes_and_at_least_three():
    assert v2(1, 0, [20], credit_scale=10)["credits"] == 10                  # exactly the free seconds: an attachment only
    assert v2(1, 0, [21], credit_scale=10)["credits"] == 13                  # 1 started minute = 1, but the fixed part is 3
    assert v2(1, 0, [61], credit_scale=10)["credits"] == 13 and v2(1, 0, [60 * 4 + 1], credit_scale=10)["credits"] == 15   # 2 minutes -> still the fixed 3; 5 started minutes
    assert v2(1, 0, [10 * 3600], credit_scale=10)["credits"] == 10 + 240     # 4 hours priced, the rest is not


def test_every_number_is_a_knob_and_4k_triples_only_the_output():
    assert v2(2, 0, [600], credit_scale=10, source_minute_credits=1.5)["credits"] == 20 + 15
    assert v2(2, 0, [600], credit_scale=10, source_minute_credits=0.75, source_min_credits=5)["credits"] == 20 + 8       # 7.5 -> the extras part rounds up with the total: 27.5 -> 28
    assert v2(1, 30, [15] * 10, credit_scale=10, attachments_free=10, attachments_per_credit=10)["credits"] == 10 + 3
    assert v2(2, 40, [3600], res="2160p", credit_scale=10)["credits"] == 2 * 6 * 10 + 60 + 3                            # 4K x6 (60 a minute) on the 2 output minutes only: 120 + 60 + ceil(21 / 7)
    assert v2(1, credit_scale=10, credits_per_output_minute=12)["credits"] == 12
    assert v2(1, 0, [], res="2160p", credit_scale=10, credits_4k_multiplier=2)["credits"] == 20


def test_the_ceiling_refuses_a_price_no_video_should_cost():
    big = v2(12, 500, [4 * 3600] * 5, credit_scale=10)
    assert big["too_big"] and not v2(5, 0, [2400] * 3, credit_scale=10)["too_big"]
    assert v2(12, 500, [4 * 3600] * 5, credit_scale=1)["too_big"] and not v2(5, 0, [2400] * 3, credit_scale=1)["too_big"]   # the ceiling follows the ledger scale


def test_v1_is_exactly_what_the_wallet_always_charged():
    def old(m, mult):   # the rule as it was before R248, written out
        return max(1, min(12, math.ceil(round(float(m), 6)))) * mult
    for m in (0.2, 0.25, 0.5, 1, 1.01, 1.0000001, 2, 2.5, 3, 5, 7.9, 12, 99):
        for res in (None, "720p", "1080p", "2160p", "nonsense"):
            assert wallet.credits_for_minutes(m, res) == old(m, format_options.credits_multiplier(res)), (m, res)
    plans.set_config({"credit_scale": 10})
    assert [wallet.credits_for_minutes(m, "2160p") for m in (0.25, 1.01, 12)] == [30, 60, 360]            # the ledger scale multiplies v1 too, so value stays equal
    assert pricing.MAX_MINUTES == wallet.MAX_MINUTES


def test_the_model_knob_chooses_the_formula_and_v1_ignores_attachments():
    plans.set_config({"credit_scale": 1})
    v1 = pricing.price(2, n_photos=500, source_seconds=[3600] * 3, model=None, cfg=plans.config())
    assert v1["model"] == "v1" and v1["credits"] == 2
    plans.set_config({"credit_scale": 10, "pricing_model": "v2"})
    r = pricing.price(2, n_photos=500, source_seconds=[3600] * 3, cfg=plans.config())
    assert r["model"] == "v2" and r["credits"] == 20 + 180 + 69
    with pytest.raises(ValueError):
        plans._coerce("pricing_model", "v3")


# ======================================================================== the price token
def result(credits=21, **kw):
    r = v2(0.5, 75, [15] * 22, credit_scale=10)
    return {**r, "credits": credits, **kw}


def test_a_token_round_trips_and_binds_the_account():
    t = pricing.make_token("u1", result(), mac, ttl_s=600, now=1000)
    body, why = pricing.read_token(t, "u1", mac, now=1500)
    assert why == "ok" and body["c"] == 21 and body["m"] == "v2" and body["s"] == 10 and body["u"] == "u1" and body["x"] == 1600
    assert pricing.read_token(t, "u2", mac, now=1500) == (None, "other_account")
    assert pricing.read_token(t, "u1", mac, now=1601)[1] == "expired" and pricing.read_token(t, "u1", mac, now=1601)[0]["c"] == 21   # still readable: it can only cap a charge


def test_a_tampered_or_malformed_token_is_refused_whatever_it_claims():
    t = pricing.make_token("u1", result(), mac, ttl_s=600, now=1000)
    ver, payload, sig = t.split(".")
    import base64, json
    body = json.loads(base64.urlsafe_b64decode(payload + "=="))
    body["c"] = 1
    forged = base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).rstrip(b"=").decode()
    for bad in (f"{ver}.{forged}.{sig}", f"{ver}.{payload}.{'0' * 40}", f"x9.{payload}.{sig}", "garbage", "", None, 5, "a.b", "q1." + "A" * 900 + ".x"):
        assert pricing.read_token(bad, "u1", mac, now=1500)[0] is None, bad
    assert pricing.read_token(t, "u1", lambda d, v: "0" * 64, now=1500) == (None, "tampered")   # a different server key


def test_the_price_charged_is_never_above_the_quote():
    q = result(21)
    body = {"c": 21, "f": pricing.fingerprint(q)}
    assert pricing.charge_for(q, None) == (21, "no_token")
    assert pricing.charge_for(q, body) == (21, "quoted")
    assert pricing.charge_for({**q, "credits": 30}, body) == (21, "quoted")                    # a knob raised after the quote cannot raise the charge for the same facts
    assert pricing.charge_for({**q, "credits": 15}, body) == (15, "quoted")                    # a price that fell is charged lower
    other = v2(0.5, 80, [15] * 22, credit_scale=10)                                            # the person added photos after the quote
    assert other["credits"] == 22 and pricing.charge_for(other, body) == (22, "changed_higher")
    assert pricing.charge_for({**other, "credits": 18}, body) == (18, "changed_lower")
    assert pricing.fingerprint(v2(1, 0, [], credit_scale=10)) != pricing.fingerprint(v2(1, 0, [], credit_scale=1))   # a flip between quote and Create changes the facts


def test_the_fingerprint_follows_what_the_price_depends_on_and_nothing_else():
    a = v2(0.5, 75, [15] * 22, credit_scale=10)
    assert pricing.fingerprint(a) == pricing.fingerprint(v2(0.4, 75, [10] * 22, credit_scale=10)) != pricing.fingerprint(v2(0.5, 76, [15] * 22, credit_scale=10))
    p1 = pricing.price(1, model="v1", cfg=cfg())
    assert pricing.fingerprint(p1) == pricing.fingerprint(pricing.price(0.9, n_photos=300, model="v1", cfg=cfg()))   # v1: attachments do not change the price, so they do not unpin the token


# ======================================================================== capacity and time
def assets(n, seconds=15.0):
    return [{"id": f"V{i + 1}", "duration": seconds, "speech": ""} for i in range(n)]


def test_capacity_says_what_fits_and_the_smallest_standard_length_where_everything_does():
    presets = format_options.LENGTH_PRESETS
    c = pricing.capacity(0.5, 75, assets(22), presets=presets)
    assert (c["fits_all"], c["clips_fit"], c["photos_fit"], c["would_leave_out"]) == (False, 2, 13, 20 + 62) and c["suggested_minutes"] == 5           # S0's own example: 2 clips and 13 photos
    assert pricing.capacity(5, 75, assets(22), presets=presets) == {"fits_all": True, "photos_fit": 75, "clips_fit": 22, "would_leave_out": 0, "suggested_minutes": None, "plan_cap": None, "limited_by": None}   # (R254 added the two last keys; this assertion had not followed)
    assert pricing.capacity(0.5, 75, assets(22), presets=presets, plan_max_minutes=3)["suggested_minutes"] is None                              # no standard length within the plan holds it
    p = pricing.capacity(1, 200, [], presets=presets)                                                                                            # photos alone follow the photos' own rule: 51 a minute
    assert (p["fits_all"], p["photos_fit"], p["would_leave_out"], p["suggested_minutes"]) == (False, 51, 149, 5)


def test_the_photo_rule_is_the_curate_rule():
    pytest.importorskip("PIL")
    from engine import curate
    for m in (0.25, 0.5, 1, 3, 12):
        assert pricing.photo_slots(m) == curate.max_used(m)


def test_eta_is_low_to_high_labels_its_constants_and_excludes_the_upload():
    plain = pricing.eta(1)
    assert plain["low"] < plain["high"] and "upload" in plain["model"] and plain["model"]["upload"] == "excluded"
    many = pricing.eta(3, n_photos=400, n_short_videos=100, source_minutes=[16], concurrency=5)
    assert many["low"] > pricing.eta(3)["low"] and many["high"] > many["low"]
    assert pricing.eta(3, n_short_videos=100, concurrency=20)["low"] < pricing.eta(3, n_short_videos=100, concurrency=5)["low"]               # analysis by count at the live concurrency
    assert any(v.startswith("M:") for v in many["model"].values()) and any(v.startswith("E:") for v in many["model"].values())
    assert pricing.eta(12, resolution="2160p")["low"] > pricing.eta(12)["low"]


# ======================================================================== the R199 alarm
def test_the_default_value_of_a_credit_is_the_net_one_not_the_gross():
    assert costs.CREDIT_VALUE_USD == pytest.approx(0.354) and plans.KNOBS["net_credit_value_usd"][0] == pytest.approx(0.354)
    assert pricing.net_credit_value_usd(1, plans.clean_config({})) == pytest.approx(0.354) and pricing.net_credit_value_usd(10, plans.clean_config({})) == pytest.approx(0.0354)
    assert costs.revenue_of(10, 0) == pytest.approx(3.54) and costs.revenue_of(10, 0, credit_value=0.0354) == pytest.approx(0.354)


def test_attachments_and_sources_give_the_thresholds_room_and_a_plain_video_none():
    assert costs.soft_for(5, 1, 0.0) == costs.soft_for(5, 1) and costs.hard_for(5, 1, 0.0) == costs.hard_for(5, 1) == 3.0
    extra = pricing.extras_cost_estimate_usd(3, [2400] * 3)    # case C: 120 source minutes + 3 fixed parts + 3 attachments
    assert extra == pytest.approx(120 * 0.0085 + 3 * 0.03 + 3 * 0.00114)
    assert costs.hard_for(5, 1, extra) == pytest.approx(3.0 + 3 * extra) and costs.soft_for(5, 1, extra) == pytest.approx(1.5 + 2 * extra) and costs.hard_for(5, 1, extra) > 2.5   # C costs 2.1 to 2.5: no longer inside 20 % of the floor
    huge = pricing.extras_cost_estimate_usd(500, [4 * 3600] * 10)
    assert costs.hard_for(12, 3, huge) == costs.HARD_COST_CEILING_USD and costs.soft_for(12, 3, huge) <= costs.HARD_COST_CEILING_USD     # never past the ceiling
    assert pricing.extras_cost_estimate_usd(0, []) == 0 and pricing.extras_cost_estimate_usd(0, [15, 20]) == 0                              # nothing over 20 s, no attachments: nothing
    assert pricing.extras_cost_estimate_usd(97, [15] * 22) == pytest.approx(97 * 0.00114)


def test_the_alarm_reads_the_row_scale_value_and_extras(aws):
    from decimal import Decimal
    t = aws.Table("Videos")
    t.put_item(Item={"video_id": "x10", "request_json": '{"options": {"target_minutes": 5}}', "credits_charged": 170, "free_credits": 0, "credit_scale": 10, "net_credit_usd": Decimal("0.354"), "est_extra_usd": Decimal("1.1134")})
    t.put_item(Item={"video_id": "old", "request_json": '{"options": {"target_minutes": 5}}', "credits_charged": 5, "free_credits": 0})
    costs._BASIS.clear()
    costs._LENGTHS.clear()
    new, old = costs.limits("x10"), costs.limits("old")
    assert new["revenue"] == pytest.approx(170 * 0.0354) and new["credit_value"] == pytest.approx(0.0354) and new["hard"] == pytest.approx(3.0 + 3 * 1.1134)
    assert old["revenue"] == pytest.approx(5 * 0.354) and old["hard"] == 3.0 and old["soft"] == 1.5 and old["extra_usd"] == 0.0   # a row without the new fields: only the corrected constant differs
    t.put_item(Item={"video_id": "knob", "request_json": '{"options": {"target_minutes": 1}}', "credits_charged": 1, "net_credit_usd": Decimal("0.30")})
    assert costs.limits("knob")["revenue"] == pytest.approx(0.30)                                                                       # the runtime knob, as stamped at Create
