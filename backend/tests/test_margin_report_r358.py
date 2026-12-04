"""R358: scripts/margin_report.py on fixtures. Deterministic, no AWS, no model."""
import importlib.util
import math
import os

SPEC = importlib.util.spec_from_file_location("margin_report", os.path.join(os.path.dirname(__file__), "..", "scripts", "margin_report.py"))
mr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mr)


def row(cost=0.10, render=0.05, look="whiteboard", res="1080p", minutes=1, charged=1, plan="free", test=False, **kw):
    r = {"status": "COMPLETE", "cost_usd": cost, "c_render": render, "look": {"applied": look}, "resolution": res, "auto_minutes_resolved": minutes, "credits_charged": charged, "plan": plan, "_test": test}
    r.update(kw)
    return r


def test_nearest_rank_percentile_and_median():
    xs = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert mr.pct(xs, 90) == 9 and mr.pct(xs, 100) == 10 and mr.median(xs) == 5.5 and mr.median([3, 1, 2]) == 2
    assert math.isnan(mr.pct([], 90))


def test_classes():
    assert mr.classify(row(look="cartoon")) == "cartoon"
    assert mr.classify(row(look="cartoon", res="2160p")) == "cartoon 4K"
    assert mr.classify(row(look="real", c_photos=0.01)) == "photo / own-media montage"
    assert mr.classify(row(look="real")) == "real stock footage"
    assert mr.classify(row(look=None)) == "look not recorded"
    assert mr.classify(row(edit_route={"route": "recording"})) == "recording-led plain"
    assert mr.classify(row(edit_route={"route": "recording", "layout": "split_left"})) == "recording-led split layout"
    assert mr.classify(row(edit_route={"route": "recording", "split": {"supplement": 2}})) == "recording-led split layout"
    assert mr.classify(row(edit_route={"route": "recording", "director": {"supplement": 2, "cutaways": True}})) == "recording-led director extras"
    assert mr.classify(row(c_deck=0.02)) == "deck"


def test_cost_is_cost_usd_plus_render_plus_allowance_and_failed_or_refunded_are_skipped():
    f = mr.facts(row(cost=0.10, render=0.05, minutes=2), allowance=0.02)
    assert abs(f["cost"] - 0.17) < 1e-9 and abs(f["per_min"] - 0.085) < 1e-9 and f["started"] == 2
    assert mr.facts(row(status="FAILED")) is None and mr.facts({**row(), "refunded": True}) is None


def test_started_minutes_round_up_and_cap():
    assert mr.started_minutes({"duration_s": 61}) == 2 and mr.started_minutes({"auto_minutes_resolved": 0.5}) == 1 and mr.started_minutes({"auto_minutes_resolved": 30}) == 12


def test_required_credits_p90_when_n_ge_5_else_max_times_safety():
    costs = [0.10] * 9 + [0.30]   # n 10: P90 is the 9th value
    assert mr.required_credits_per_min(costs) == (0.7, "P90")   # 0.10 / 0.15 = 0.667 -> 0.7
    req, basis = mr.required_credits_per_min([0.10, 0.30])   # n 2: 0.30 x 1.3 / 0.15 = 2.6
    assert req == 2.6 and basis.startswith("max x")
    assert mr.required_credits_per_min([]) == (None, "no data")


def test_verdicts():
    assert mr.verdict(1.0, 1.7, 0.10) == "UNDER TARGET"
    assert mr.verdict(1.0, 0.3, 0.02) == "OVERPRICED"
    assert mr.verdict(1.0, 1.0, 0.10) == "ok"
    assert mr.verdict(1.0, 3.0, 0.50) == "LOSES MONEY"   # 1.0 x 0.425 < median 0.50
    assert mr.verdict(1.0, None) == "no data"


def test_analyse_class_numbers_and_v2_price():
    rows = [row(cost=0.10, render=0.05, minutes=1) for _ in range(8)] + [row(cost=0.50, render=0.20, minutes=1) for _ in range(2)]
    res = mr.analyse(rows, allowance=0.0)
    c = res["classes"][0]
    assert c["class"] == "whiteboard (sketch)" and c["n"] == 10 and abs(c["median"] - 0.15) < 1e-9 and abs(c["p90"] - 0.70) < 1e-9 and abs(c["max"] - 0.70) < 1e-9
    assert c["required_per_min"] == 4.7 and c["verdict"] == "UNDER TARGET" and c["v2_per_min"] == 1.0
    assert abs(c["margin_at_max_median"] - (1 - 0.15 / 0.425)) < 1e-9
    four = mr.analyse([row(res="2160p", cost=0.5, render=0.5) for _ in range(5)], allowance=0.0)["classes"][0]
    assert four["class"].endswith("4K") and four["v2_per_min"] == 6.0


def test_render_only_drops_rows_without_c_render():
    old = {"status": "COMPLETE", "cost_usd": 0.1, "look": {"applied": "real"}, "credits_charged": 1, "plan": "free"}
    assert mr.analyse([old, row()])["n"] == 2
    assert mr.analyse([old, row()], render_only=True)["n"] == 1


def test_test_accounts_are_separated_and_never_in_plan_margins():
    rows = [row(plan="max", charged=10, cost=1.0, render=0.0, minutes=10), row(plan="max", charged=10, cost=50.0, render=0.0, minutes=10, test=True)]
    res = mr.analyse(rows, allowance=0.0)
    assert res["test"] == {"n": 1, "cost": 50.0} and res["real"]["n"] == 1
    p = res["plans"]["max"]
    assert p["n"] == 1 and abs(p["revenue"] - 10 * 0.425) < 1e-9 and abs(p["margin"] - (1 - 1.0 / 4.25)) < 1e-9
    assert len(res["classes"]) == 1 and res["classes"][0]["n"] == 2   # class cost uses every completed row: cost does not depend on who paid


def test_free_plan_has_no_revenue_and_free_credits_are_not_revenue():
    res = mr.analyse([row(plan="free", charged=1), row(plan="pro", charged=3, free_credits=1, cost=0.2, render=0.0)], allowance=0.0)
    assert res["plans"]["free"]["margin"] is None and res["plans"]["free"]["revenue"] == 0
    assert abs(res["plans"]["pro"]["revenue"] - 2 * 17 / 30) < 1e-3


def test_credit_scale_is_normalised():
    f = mr.facts(row(charged=100, credit_scale=10))
    assert f["charged"] == 10


def test_test_user_detection_never_keeps_the_id():
    tests = mr.test_users([{"user_id": "a", "source": "admin"}, {"user_id": "b", "source": "apple"}], [{"user_id": "c", "unlimited": True}, {"user_id": "d", "test_account": True}, {"user_id": "e"}])
    assert tests == {"a", "c", "d"}
    rows = mr.mark_tests([{"user_id": "a", "plan": "pro"}, {"user_id": "b", "plan": "pro"}, {"user_id": "qa-selftest1", "plan": "pro"}, {"user_id": "z", "plan": "test"}], tests)
    assert [r["_test"] for r in rows] == [True, False, True, True] and all("user_id" not in r for r in rows)


def test_floor_table_is_p90_per_started_minute_and_has_a_4k_column():
    rows = [row(cost=0.10, render=0.0, minutes=1) for _ in range(5)] + [row(res="2160p", cost=0.30, render=0.0, minutes=1) for _ in range(5)]
    t = mr.floor_table(mr.analyse(rows, allowance=0.0)["classes"])
    assert t == {"whiteboard": {"mult": 1.0, "hd": 0.1, "4k": 0.3}}
    # the knob's own validator accepts it
    from common import price_floor
    assert price_floor.clean_table(t)["whiteboard"]["hd"] == 0.1


def test_lv_class_uses_micro_usd_and_skips_tests_and_failed():
    jobs = [{"state": "done", "credits": 3, "credits_refunded": 0, "usd_bedrock_micros": 100000, "usd_compute_micros": 20000, "usd_transcribe_micros": 380000},
            {"state": "failed", "credits": 1, "credits_refunded": 1}, {"state": "done", "credits": 1, "_test": True, "usd_bedrock_micros": 9e6}]
    c = mr.lv_class(jobs)
    assert c["n"] == 1 and abs(c["median"] - 0.5) < 1e-9 and c["charged_median"] == 3 and c["required"] == 4.4   # 0.5 x 1.3 / 0.15 = 4.33, up to 0.1


def test_render_text_has_no_user_field_and_runs_on_empty():
    res = mr.analyse([row(plan="max", charged=3, minutes=3)])
    text = mr.render(res, None)
    assert "BY CLASS" in text and "BY PLAN" in text and "user" not in text.lower().replace("users", "")
    assert "no real-account videos" in mr.render(mr.analyse([row(test=True)]), None)


def test_c_brief_line_request_reading_is_base_cost_while_its_p90_is_under_the_guard():
    """R358 / docs/AI_FLOW_REDESIGN.md section 5: the reading call has its own line; it needs no credit price while the P90 is at most USD 0.005, and the line says so when it is over."""
    assert "c_brief" in mr.PROJECTION and mr.C_BRIEF_P90_MAX == 0.005
    none = mr.analyse([row(), row()])["c_brief"]
    assert none["n"] == 0 and none["verdict"] == "no data" and "no video carries it yet" in mr.render(mr.analyse([row()]), None)
    rows = [row(c_brief=0.0002 + i * 0.0001) for i in range(10)] + [row(c_brief=0.5, status="FAILED"), row(c_brief=0.5, refunded=True), row()]
    b = mr.analyse(rows)["c_brief"]
    assert b["n"] == 10 and abs(b["p90"] - 0.0010) < 1e-9 and abs(b["max"] - 0.0011) < 1e-9 and abs(b["mean"] - 0.00065) < 1e-9 and b["verdict"] == "ok"
    assert abs(b["credits_p90"] - 0.0010 / 0.15) < 1e-9 and b["credits_p90"] < 0.04                                   # under 4 % of one credit: part of the base cost
    text = mr.render(mr.analyse(rows), None)
    assert "REQUEST READING (c_brief" in text and "P90 0.00100" in text and ": ok" in text
    over = mr.analyse([row(c_brief=0.004)] * 8 + [row(c_brief=0.02)] * 2)["c_brief"]
    assert over["p90"] == 0.02 and over["verdict"] == "OVER: needs a price"
    assert mr.facts(row(cost=0.10, render=0.05, c_brief=0.001))["cost"] == mr.facts(row(cost=0.10, render=0.05))["cost"]   # c_brief is INSIDE cost_usd: never added twice


def test_c_brief_measured_in_the_reading_eval_is_under_the_guard():
    """The real numbers of the ONE paid eval (tests/fixtures/creative_brief/reading_recorded.json `usage`: the tokens of every call, from the API responses): the cost per
    request, priced warm (the fixed prompt read from the cache), cold (written to it) and with no cache at all, at the small model's prices. Its P90 is far under the guard,
    and the constants the report prints are these numbers."""
    import json
    usage = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "creative_brief", "reading_recorded.json"), encoding="utf-8"))["usage"]
    pin, pout = 0.10, 0.50                                                                                             # USD per million tokens, engine/llm.DEFAULT_PRICES["haiku-5"]
    system = max(c[1] + c[2] for c in usage.values())                                                                  # the fixed prompt, in tokens
    warm = [(c[0] * pin + system * pin * 0.1 + c[3] * pout) / 1e6 for c in usage.values()]
    cold = [(c[0] * pin + system * pin * 1.25 + c[3] * pout) / 1e6 for c in usage.values()]
    plain = [((c[0] + system) * pin + c[3] * pout) / 1e6 for c in usage.values()]
    assert len(warm) >= 300 and mr.pct(warm, 90) < mr.pct(plain, 90) < mr.pct(cold, 90) < max(cold) < mr.C_BRIEF_P90_MAX
    m = mr.C_BRIEF_MEASURED
    assert (m["n"], m["warm_p90"], m["plain_p90"], m["cold_p90"], m["cold_max"]) == (len(warm), round(mr.pct(warm, 90), 6), round(mr.pct(plain, 90), 6), round(mr.pct(cold, 90), 6), round(max(cold), 6))
    assert m["cold_max"] / mr.USD_PER_CREDIT < 0.02                                                                    # the dearest request seen is under 2 % of one credit


def test_c_ladder_line_the_degrade_ladders_repair_rounds_are_base_cost_while_their_p90_is_under_two_rounds():
    """R358 / docs/AI_FLOW_REDESIGN.md appendix A9 (slice 6): the ladder's own repair rounds (stages s1x and s1b) have their own line; no credit price while the P90 of the videos that carry
    it is at most two repair rounds at the measured mean (USD 0.061 = 0.4 credit); the line says so when it is over. The rungs themselves are code and cost nothing."""
    from engine import degrade
    assert "c_ladder" in mr.PROJECTION and mr.C_LADDER_P90_MAX == 0.061 and abs(2 * mr.C_LADDER_ROUND_MEAN - mr.C_LADDER_P90_MAX) < 1e-9
    assert mr.C_LADDER_P90_MAX / mr.USD_PER_CREDIT < 0.41
    none = mr.analyse([row(), row()])["c_ladder"]
    assert none["n"] == 0 and none["verdict"] == "no data" and "knob degrade_ladder_on off" in mr.render(mr.analyse([row()]), None)
    rows = [row(c_ladder=0.02 + i * 0.004) for i in range(10)] + [row(c_ladder=0.5, status="FAILED"), row(c_ladder=0.5, refunded=True)] + [row() for _ in range(30)]
    d = mr.analyse(rows)["c_ladder"]
    assert d["n"] == 10 and d["of"] == 40 and d["share"] == 0.25 and abs(d["p90"] - 0.052) < 1e-9 and d["verdict"] == "ok"
    text = mr.render(mr.analyse(rows), None)
    assert "DEGRADE LADDER REPAIR ROUNDS (c_ladder" in text and "n 10 of 40 (25 %)" in text and ": ok" in text
    assert mr.analyse([row(c_ladder=0.03)] * 8 + [row(c_ladder=0.09)] * 2)["c_ladder"]["verdict"] == "OVER: needs a price"
    assert mr.facts(row(cost=0.10, render=0.05, c_ladder=0.03))["cost"] == mr.facts(row(cost=0.10, render=0.05))["cost"]   # INSIDE cost_usd: never added twice
    # what the row's line is made of: only the ladder's own stages, whole video or section, a cut-off answer's second ask included
    stages = {"s1": {"cost_usd": 0.06}, "s1r": {"cost_usd": 0.03}, "s1x": {"cost_usd": 0.021}, "s1b.sec2": {"cost_usd": 0.019}, "s1x+retry": {"cost_usd": 0.01}, "s2": {"cost_usd": 0.02}}
    assert degrade.ladder_cost(stages) == 0.05 and degrade.ladder_cost({"s1": {"cost_usd": 0.06}, "s1r": {"cost_usd": 0.03}}) == 0.0 and degrade.ladder_cost(None) == 0.0
    assert degrade.EXTRA_ROUND == 1   # at most one extra round a unit: the bound the guard rests on


def test_script_mode_line_the_creators_text_has_no_price_of_its_own_while_it_costs_per_minute_what_the_others_do():
    """R358 / docs/SCRIPT_MODE.md (slice 7): script mode is priced by the per-minute credits of the text's own length; its own line compares its P90 cost per started minute with
    the other videos' and says OVER (needs a price) when it is more than 10 % dearer."""
    assert "script_mode" in mr.PROJECTION and mr.SCRIPT_PER_MIN_RATIO == 1.10
    none = mr.analyse([row(), row()])["script_mode"]
    assert none["n"] == 0 and none["verdict"] == "no data" and "knob script_mode_on off" in mr.render(mr.analyse([row()]), None)
    rows = [row(cost=0.10, minutes=2, script_mode="creator_text") for _ in range(6)] + [row(cost=0.12, minutes=2) for _ in range(10)]
    d = mr.analyse(rows)["script_mode"]
    assert d["n"] == 6 and d["of"] == 16 and d["verdict"] == "ok" and d["ratio"] < 1
    text = mr.render(mr.analyse(rows), None)
    assert "SCRIPT MODE (the creator's text as written" in text and "n 6 of 16" in text and ": ok" in text
    dear = [row(cost=0.30, minutes=2, script_mode="creator_text") for _ in range(6)] + [row(cost=0.12, minutes=2) for _ in range(10)]
    assert mr.analyse(dear)["script_mode"]["verdict"] == "OVER: needs a price"
