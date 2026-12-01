"""Long-video slice 2: the credit rule (1 credit per started 5 minutes per video) and the cost model / quote. Pure functions, no AWS."""
import pytest

from lv import media, pricing as P, stt


@pytest.mark.parametrize("minutes,credits", [(0, 1), (0.01, 1), (1, 1), (4.99, 1), (5, 1), (5.0001, 2), (5.01, 2), (10, 2), (10.02, 3), (12, 3), (29.9, 6), (30, 6), (60, 12), (120, 24), (119.99, 24)])
def test_credits_for_is_one_per_started_five_minutes_min_one(minutes, credits):
    assert P.credits_for(minutes) == credits


def test_credits_for_seconds_and_errors():
    assert P.credits_for_seconds(300) == 1 and P.credits_for_seconds(301) == 2 and P.credits_for_seconds(0) == 1 and P.credits_for_seconds(7200) == 24
    with pytest.raises(ValueError):
        P.credits_for(-1)
    with pytest.raises(ValueError):
        P.credits_for(float("nan"))
    assert 5 * P.credits_for(40 / 60) == 5            # the owner's example: five 40-second videos are 5 credits (rounding is per video)


def test_one_price_constant_for_transcribe_everywhere():
    assert P.LV_TRANSCRIBE_USD_PER_MIN is stt.LV_TRANSCRIBE_USD_PER_MIN or P.LV_TRANSCRIBE_USD_PER_MIN == stt.LV_TRANSCRIBE_USD_PER_MIN
    assert stt.LV_TRANSCRIBE_USD_PER_MIN == 0.006 and stt.RATE_PER_MINUTE_USD == 0.006      # the AWS Price List: USD 0.0001 a second
    e = P.estimate_cost(5)
    assert e["transcribe"] == pytest.approx(5 * stt.LV_TRANSCRIBE_USD_PER_MIN)
    assert P.estimate_cost(5, transcribe_usd_per_min=0.024)["transcribe"] == pytest.approx(0.12)     # the old assumed price stays available through the argument (and the env var)


def test_estimate_matches_the_measured_five_minute_run():
    e = P.estimate_cost(5, cls="720p_h264")
    bedrock = e["timeline"] + e["selection"]
    assert 1.2 * 0.0221 < bedrock < 2.0 * 0.0221                       # slice 1 measured 0.0163 + 0.0058 = 0.0221; the estimate is conservative (at least 1.3x with the safety factor) but not far above
    assert e["transcribe"] == pytest.approx(0.03)                      # 5 min at 0.006 a minute
    assert 0.055 < e["total"] < 0.07


def test_estimate_parts_and_scaling():
    e5, e30, e120 = P.estimate_cost(5), P.estimate_cost(30), P.estimate_cost(120)
    assert e5["total"] < e30["total"] < e120["total"]
    assert e120["transcribe"] > e120["timeline"] > e120["compute"]
    assert P.estimate_cost(5, has_audio=False)["transcribe"] == 0 and P.estimate_cost(5, has_audio=False)["selection"] < P.estimate_cost(5)["selection"]
    assert P.estimate_cost(0)["total"] == 0
    # a 2 h video: 12 transcription jobs, each billed for its 2 s overlap too
    assert e120["transcribe"] == pytest.approx(sum(stt.billed_seconds(b - a) for a, b in media.chunk_plan(7200.0)) / 60 * 0.006)
    assert e120["transcribe"] > 120 * 0.006
    assert P.estimate_cost(10, render_output_min=2)["render"] > 0 and P.estimate_cost(10)["render"] == 0
    assert P.estimate_cost(30, profile="C")["total"] > P.estimate_cost(30, profile="B")["total"] > P.estimate_cost(30, profile="A")["total"]


def test_4k_hevc_costs_more_compute_than_720p_but_stays_a_small_part():
    lo, hi = P.estimate_cost(30, cls="720p_h264"), P.estimate_cost(30, cls="4k_hevc10")
    assert hi["compute"] > 5 * lo["compute"] and hi["total"] < 1.3 * lo["total"]      # R213: 1.2 -> 1.3, the compute estimate follows the real Lambda bill (2.25x), so it is a larger share
    assert P.video_class(3840, 2160, "hevc", 10) == "4k_hevc10" and P.video_class(3840, 2160, "hevc", 8) == "4k_hevc" and P.video_class(3840, 2160, "h264", 8) == "4k_h264"
    assert P.video_class(1080, 1920, "h264", 8) == "1080p_h264" and P.video_class(1280, 720) == "720p_h264" and P.video_class(0, 0) == "720p_h264"


def test_quote_for_a_list_of_videos():
    q = P.quote([5, 30, 120], plan="max")
    assert [v["credits"] for v in q["videos"]] == [1, 6, 24] and q["credits"] == 31 and q["ok"] and q["issues"] == []
    assert q["net_revenue_usd"] == pytest.approx(31 * P.CREDIT_NET_USD_CHEAPEST, abs=1e-3)
    assert q["est_usd"] == pytest.approx(sum(v["est_usd"] for v in q["videos"]), abs=1e-5)
    assert 3.5 < q["margin_x"] < 8.0 and 70 < q["gross_margin_pct"] < 90            # about 5x at 0.006 a minute on the cheapest credit (render not included)
    assert q["job_cap_usd"] == pytest.approx(0.05 + 0.025 * 155)
    q6 = P.quote([5, 30, 120], plan="max", )
    assert q6["transcribe_usd_per_min"] == 0.006
    # the same job at the old assumed price (0.024) would have cost much more: the margin is what the price correction bought
    dear = sum(P.estimate_cost(m, transcribe_usd_per_min=0.024)["total"] for m in (5, 30, 120))
    assert dear > 2 * q["est_usd"]


def test_quote_five_short_videos_cost_five_credits_and_dict_facts():
    q = P.quote([{"duration_s": 40}] * 5)
    assert q["credits"] == 5 and all(v["credits"] == 1 for v in q["videos"])
    q = P.quote([{"minutes": 12, "width": 3840, "height": 2160, "codec": "hevc", "bit_depth": 10, "has_audio": False}])
    assert q["credits"] == 3 and q["videos"][0]["breakdown"]["transcribe"] == 0 and q["videos"][0]["breakdown"]["compute"] > 0


def test_quote_reports_plan_limits_file_size_balance_and_the_job_cap():
    q = P.quote([20], plan="free")
    assert not q["ok"] and "free plan allows 5 min" in q["issues"][0] and q["credits"] == 4        # the quote still prices it
    assert P.quote([30], plan="pro")["ok"] and not P.quote([32], plan="pro")["ok"] and P.quote([120], plan="max")["ok"] and not P.quote([124], plan="max")["ok"]     # beyond the tolerance (see the tolerance tests)
    q = P.quote([{"minutes": 10, "size_bytes": 21 * 1024 ** 3}], plan="pro")
    assert not q["ok"] and "over 20 GB" in q["issues"][0]
    assert P.quote([5], balance=1)["enough_credits"] is True and P.quote([5, 5], balance=1)["enough_credits"] is False and P.quote([5])["enough_credits"] is None
    # a price of 2.00 USD a minute breaks the job cap and the quote says so
    q = P.quote([{"minutes": 5}], profile="C")
    assert q["est_usd"] < q["job_cap_usd"]
    import lv.pricing as mod
    old = mod.LV_TRANSCRIBE_USD_PER_MIN
    try:
        mod.LV_TRANSCRIBE_USD_PER_MIN = 2.0
        q = mod.quote([{"minutes": 5}])
        assert not q["ok"] and "above the job cap" in q["issues"][-1]
    finally:
        mod.LV_TRANSCRIBE_USD_PER_MIN = old


def test_the_worst_profile_stays_under_the_job_cap_at_every_length():
    for m in (5, 30, 120):
        for cls in P.VIDEO_CLASSES:
            assert P.estimate_cost(m, cls=cls, profile="C", render_output_min=0.1 * m)["total"] < P.job_cap_usd(m)


# ---- slice 5a: the real Transcribe price, the plan-limit tolerance, the job cap, the Bedrock calibration
@pytest.mark.parametrize("limit,seconds,ok", [
    (30, 1800, True), (30, 1816.17, True),           # the live "30 minute" video was 30.27 min = 1816 s
    (30, 1890, True),                                # 31:30 exactly: allowed
    (30, 1891, False),                               # 31:31: over
    (5, 300, True), (5, 390, True), (5, 391, False),  # Free keeps the same rule (5:00 .. 6:30)
    (120, 7200, True), (120, 7416, True), (120, 7417, False),   # Max: 3 % = 216 s is the larger tolerance (123:36)
])
def test_plan_limit_tolerance_is_max_of_90_seconds_and_3_percent(limit, seconds, ok):
    assert P.within_plan_limit(seconds / 60.0, limit) is ok
    q = P.quote([{"duration_s": seconds}], plan={5: "free", 30: "pro", 120: "max"}[limit])
    assert q["ok"] is ok and bool(q["videos"][0]["issues"]) is (not ok)


def test_the_tolerance_values_and_the_quote_shows_the_limit_with_it():
    assert P.limit_allowed_seconds(30) == 1890 and P.limit_allowed_seconds(5) == 390 and P.limit_allowed_seconds(120) == 7416
    assert P.limit_allowed_minutes(30) == 31.5
    q = P.quote([30.27], plan="pro")
    assert q["ok"] and q["max_video_minutes"] == 30 and q["max_video_minutes_allowed"] == 31.5
    bad = P.quote([32], plan="pro")
    assert not bad["ok"] and "31.5 min with the usual tolerance" in bad["issues"][0]


def test_credits_still_follow_the_real_length_inside_the_tolerance():
    assert P.quote([30.27], plan="pro")["credits"] == 7 and P.credits_for(30.27) == 7      # the live job: started blocks of the REAL length
    assert P.credits_for(31.5) == 7 and P.credits_for(30) == 6 and P.credits_for(6.5) == 2 and P.credits_for(123.6) == 25


def test_the_launcher_and_the_quote_use_the_same_function():
    import inspect
    from common import lv_credits
    assert "within_plan_limit" in inspect.getsource(P.quote)
    assert "pricing.quote(" in inspect.getsource(lv_credits.reserve)      # the launcher builds its limits from the same quote: there is no second copy of the rule


def test_the_job_cap_formula_and_its_safety_factor_over_the_estimate():
    assert P.job_cap_usd(0) == 0.05 and P.job_cap_usd(30.27) == pytest.approx(0.05 + 0.025 * 30.27, abs=1e-4) and P.job_cap_usd(120) == pytest.approx(3.05)
    for m in (0.55, 5, 12, 30, 30.27, 60, 120):
        est = P.estimate_cost(m, cls="1080p_h264", profile="B", render_output_min=0.1 * m)["total"]
        assert 2.5 <= P.job_cap_usd(m) / est <= 3.5          # about 3x the estimate for the measured profile at any length
        worst = P.estimate_cost(m, cls="4k_hevc10", profile="C", render_output_min=0.1 * m)["total"]
        assert P.job_cap_usd(m) / worst >= 1.9               # and the worst profile still fits with room (R213: 2.0 -> 1.9 after the compute estimate went up to the real Lambda bill; 120 min: 3.05 against 1.79 with 3 selections)
    assert P.job_cap_usd(30.27) < 1.0 and P.job_cap_usd(30.27) > 3 * 0.245 * 0.9      # the live 30-minute job: real cost 0.245, the cap was 1.26 and is now 0.81


@pytest.mark.parametrize("profile,minutes,real_bedrock", [("B", 0.55, 0.0121), ("B", 5, 0.0221), ("C", 12.15, 0.0520), ("B", 30.27, 0.0511)])
def test_bedrock_estimate_is_at_least_1_3x_each_measured_job_and_not_wildly_above(profile, minutes, real_bedrock):
    e = P.estimate_cost(minutes, profile=profile, cls="720p_h264")
    bedrock = e["timeline"] + e["selection"]
    assert bedrock >= 1.3 * real_bedrock - 1e-4
    assert bedrock <= 2.2 * real_bedrock                       # was 2.2x too high for the 30-minute job (0.113 against 0.0511); R231: 2.1x, because the measured jobs carried at most 2,300 transcript tokens and the estimate now carries up to 7,000 (continuous speech, 330 a minute)


def test_the_live_30_minute_job_estimate_and_margin_at_the_real_price():
    e = P.estimate_cost(30.27, cls="720p_h264", render_output_min=3)
    assert e["transcribe"] == pytest.approx(30.27 * 0.006, abs=0.003)          # billed 1820 s at USD 0.0001 a second (chunk overlaps included)
    assert 0.25 < e["total"] < 0.32 and e["total"] >= 0.245                    # the real cost was 0.245
    worst = max(P.estimate_cost(m, cls="4k_hevc10", profile="C", render_output_min=0.1 * m, selections=3)["total"] / P.credits_for(m) for m in (30, 60, 120))
    assert 0.06 < worst < 0.09 and P.CREDIT_NET_USD_CHEAPEST / worst > 3.1    # worst cost per credit about 0.086 against the cheapest net credit 0.354 = 5.4x (before 1 Dec 2026 it was 0.283 and 3.3x) (R231: it was 0.079 and 3.6x; R213: 0.072 and 3.9x before the compute estimate followed the real bill)
    short = P.estimate_cost(5, cls="4k_hevc10", profile="C", render_output_min=0.5, selections=3)["total"]      # a 5-minute video is ONE credit: the worst case is the tightest margin of the table
    assert P.CREDIT_NET_USD_CHEAPEST / short > 2.2                             # R231: 2.3x (the selection prompt carries up to 24,000 characters of transcript, 330 tokens a minute); R213: 2.5x (it was 2.6x)


def test_the_compute_estimate_follows_the_real_lambda_bill_of_the_two_hour_job():
    """R213. The live 2-hour job (CloudWatch REPORT lines, QA, 29 Nov 2026): compute + render came to 3,488 GB-s = USD 0.058 at the old 6,144 MB timeline function (2,494 + 994) and would be 2,940 GB-s = USD 0.049 at 3,008 MB (1,946 + 994).
    The estimate was 0.0187 (2.6x under). It must now be at or above the real bill of the 120-minute 720p job and not far above it; the 30-minute job (292 + 534 GB-s = 0.0138 real) stays under the estimate too."""
    e = P.estimate_cost(120, cls="720p_h264", render_output_min=5)
    assert 0.049 <= e["compute"] + e["render"] <= 0.075
    e30 = P.estimate_cost(30.27, cls="720p_h264", render_output_min=3)
    assert e30["compute"] + e30["render"] >= 0.0138 and P.COMPUTE_CALIBRATION == 2.25 and P.RENDER_S_PER_OUTPUT_MIN == 33.0


def test_the_transcribe_env_override_still_works(monkeypatch):
    import importlib
    monkeypatch.setenv("LV_TRANSCRIBE_USD_PER_MIN", "0.024")
    try:
        assert importlib.reload(stt).LV_TRANSCRIBE_USD_PER_MIN == 0.024
    finally:
        monkeypatch.delenv("LV_TRANSCRIBE_USD_PER_MIN")
        importlib.reload(stt)
    assert stt.LV_TRANSCRIBE_USD_PER_MIN == 0.006 and stt.MIN_BILLED_S == 15
