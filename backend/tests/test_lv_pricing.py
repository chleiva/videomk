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
    assert stt.LV_TRANSCRIBE_USD_PER_MIN == 0.024 and stt.RATE_PER_MINUTE_USD == 0.024
    e = P.estimate_cost(5)
    assert e["transcribe"] == pytest.approx(5 * stt.LV_TRANSCRIBE_USD_PER_MIN)
    assert P.estimate_cost(5, transcribe_usd_per_min=0.006)["transcribe"] == pytest.approx(0.03)     # the design's price, for the comparison


def test_estimate_matches_the_measured_five_minute_run():
    e = P.estimate_cost(5, cls="720p_h264")
    assert e["timeline"] == pytest.approx(0.0163, abs=0.0005)          # slice 1: 3,695 in / 887 out = 0.0163
    assert 0.004 < e["selection"] < 0.009                              # measured 0.0058 (before the transcript was added to the prompt)
    assert 0.14 < e["total"] < 0.15                                    # slice 1: 0.143 at 0.024 a minute


def test_estimate_parts_and_scaling():
    e5, e30, e120 = P.estimate_cost(5), P.estimate_cost(30), P.estimate_cost(120)
    assert e5["total"] < e30["total"] < e120["total"]
    assert e120["transcribe"] > e120["timeline"] > e120["compute"]
    assert P.estimate_cost(5, has_audio=False)["transcribe"] == 0 and P.estimate_cost(5, has_audio=False)["selection"] < P.estimate_cost(5)["selection"]
    assert P.estimate_cost(0)["total"] == 0
    # a 2 h video: 12 transcription jobs, each billed for its 2 s overlap too
    assert e120["transcribe"] == pytest.approx(sum(stt.billed_seconds(b - a) for a, b in media.chunk_plan(7200.0)) / 60 * 0.024)
    assert e120["transcribe"] > 120 * 0.024
    assert P.estimate_cost(10, render_output_min=2)["render"] > 0 and P.estimate_cost(10)["render"] == 0
    assert P.estimate_cost(30, profile="C")["total"] > P.estimate_cost(30, profile="B")["total"] > P.estimate_cost(30, profile="A")["total"]


def test_4k_hevc_costs_more_compute_than_720p_but_stays_a_small_part():
    lo, hi = P.estimate_cost(30, cls="720p_h264"), P.estimate_cost(30, cls="4k_hevc10")
    assert hi["compute"] > 10 * lo["compute"] and hi["total"] < 1.2 * lo["total"]
    assert P.video_class(3840, 2160, "hevc", 10) == "4k_hevc10" and P.video_class(3840, 2160, "hevc", 8) == "4k_hevc" and P.video_class(3840, 2160, "h264", 8) == "4k_h264"
    assert P.video_class(1080, 1920, "h264", 8) == "1080p_h264" and P.video_class(1280, 720) == "720p_h264" and P.video_class(0, 0) == "720p_h264"


def test_quote_for_a_list_of_videos():
    q = P.quote([5, 30, 120], plan="max")
    assert [v["credits"] for v in q["videos"]] == [1, 6, 24] and q["credits"] == 31 and q["ok"] and q["issues"] == []
    assert q["net_revenue_usd"] == pytest.approx(31 * P.CREDIT_NET_USD_CHEAPEST, abs=1e-3)
    assert q["est_usd"] == pytest.approx(sum(v["est_usd"] for v in q["videos"]), abs=1e-5)
    assert 1.5 < q["margin_x"] < 3.0 and 30 < q["gross_margin_pct"] < 70            # about 2x at 0.024 a minute on the cheapest credit
    assert q["job_cap_usd"] == pytest.approx(0.05 + 0.04 * 155)
    q6 = P.quote([5, 30, 120], plan="max", )
    assert q6["transcribe_usd_per_min"] == 0.024
    # the same job if the design's lower Transcribe price were right
    cheap = sum(P.estimate_cost(m, transcribe_usd_per_min=0.006)["total"] for m in (5, 30, 120))
    assert q["est_usd"] > 2 * cheap


def test_quote_five_short_videos_cost_five_credits_and_dict_facts():
    q = P.quote([{"duration_s": 40}] * 5)
    assert q["credits"] == 5 and all(v["credits"] == 1 for v in q["videos"])
    q = P.quote([{"minutes": 12, "width": 3840, "height": 2160, "codec": "hevc", "bit_depth": 10, "has_audio": False}])
    assert q["credits"] == 3 and q["videos"][0]["breakdown"]["transcribe"] == 0 and q["videos"][0]["breakdown"]["compute"] > 0


def test_quote_reports_plan_limits_file_size_balance_and_the_job_cap():
    q = P.quote([20], plan="free")
    assert not q["ok"] and "free plan allows 5 min" in q["issues"][0] and q["credits"] == 4        # the quote still prices it
    assert P.quote([30], plan="pro")["ok"] and not P.quote([31], plan="pro")["ok"] and P.quote([120], plan="max")["ok"] and not P.quote([121], plan="max")["ok"]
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
