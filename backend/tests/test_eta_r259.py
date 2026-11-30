"""R259 (docs/ETA_CALCULATOR_2026-11-30.md): the time calculator.

Proven here, with no AWS and no model: the model reproduces the measured QA runs within stated bounds (fixture docs/fixtures/eta/qa_runs.json, the same numbers the doc prints), the knobs in the code
are the fit of that fixture, every driver is monotone (more photos, longer, 4K never lowers the estimate), the live time left follows a simulated run (the owner's 5-minute 4K video, a stalled phase, a run
slower than its high bound: it never says "4 min" at minute 14), the calibration is bounded and can be frozen, the quote keeps its old fields, and the stamps are written. USD 0."""
import json
import os
from datetime import datetime, timezone

import pytest

from common import eta, eta_cal, eta_fit, making, plans, pricing

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
RUNS = json.load(open(os.path.join(ROOT, "docs", "fixtures", "eta", "qa_runs.json")))["runs"]
LIVE = json.load(open(os.path.join(ROOT, "docs", "fixtures", "eta", "live_runs.json")))["runs"]
T0 = 1_800_000_000.0


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ======================================================================== the fit and its errors
def test_the_knobs_in_the_code_are_the_fit_of_the_fixture():
    knobs, n = eta_fit.fit_knobs(RUNS, LIVE)
    for key in eta_fit.FITTED:
        assert knobs[key] == eta.KNOBS[key], key
    assert n["runs_used"] >= 330                      # nothing anonymised away: the whole table


def test_the_fixture_holds_no_ids_prompts_or_titles():
    text = open(os.path.join(ROOT, "docs", "fixtures", "eta", "qa_runs.json")).read()
    for banned in ("video_id", "user_id", "prompt", "title", "executionArn", "request_json", "arn:aws"):
        assert banned not in text, banned
    assert all(set(r) <= set(RUNS[0]) | {"n_media", "n_clips", "clip_seconds", "n_photos", "n_library", "pre_s", "render", "beats", "resumed", "planner", "row_found", "media_known", "timeline_s",
                                         "timeline_chunks", "mark_fanout", "final_s", "row_beats", "n_beats", "duration_s", "render_gbs", "cost_usd", "c_render", "c_stt", "c_vidup"} for r in RUNS)


def test_error_bounds_on_the_measured_runs():
    ev = eta_fit.evaluate(RUNS, {**eta.KNOBS, "cal": {}})["summary"]
    assert ev["n"] >= 330
    assert ev["median_abs_pct_err"] <= 0.25           # honest: the median run is off by about a fifth (the noise of a short video is that large; docs section 4)
    assert ev["below_high"] >= 0.88                   # the high bound (p90) holds nine times in ten
    assert 0.95 <= ev["bias_median_pred_over_act"] <= 1.05
    assert ev["above_low"] >= 0.75


def test_out_of_sample_error_is_close_to_in_sample():
    cv = eta_fit.cross_validate(RUNS)["summary"]
    assert cv["median_abs_pct_err"] <= 0.27 and cv["below_high"] >= 0.86


@pytest.mark.parametrize("minutes,res,look,lo,hi", [(5, "2160p", "cartoon", 880, 1050), (12, "1080p", "cartoon", 930, 1150), (1, "1080p", None, 170, 260), (5, "1080p", None, 200, 330)])
def test_the_screenshot_cases_and_the_common_ones_are_predicted_inside_the_measured_range(minutes, res, look, lo, hi):
    p50, _ = eta.estimate(minutes, res, look, watermark=minutes >= 5 and res == "2160p" or look == "cartoon" and minutes == 12)
    assert lo <= p50 <= hi


def test_the_phases_add_up_and_the_band_is_ordered():
    for m in (0.25, 1, 3, 5, 12):
        for res in ("720p", "1080p", "2160p"):
            for look in (None, "cartoon", "whiteboard", "real"):
                r = eta.predict(eta.facts(m, res, look))
                assert abs(sum(p["expected_s"] for p in r["phases"]) - r["expected"]) <= 3
                assert 0 < r["low"] <= r["expected"] <= r["high"]
                assert [p["phase"] for p in r["phases"]] == list(eta.PHASES)


# ======================================================================== monotone drivers
def test_every_driver_never_lowers_the_estimate():
    def hi(**kw):
        a = {"minutes": 3, "resolution": "1080p", "look": None, "n_photos": 0, "n_clips": 0, "source_minutes": ()}
        a.update(kw)
        f = eta.facts(a["minutes"], a["resolution"], a["look"], n_photos=a["n_photos"], n_clips=a["n_clips"], source_minutes=a["source_minutes"])
        r = eta.predict(f)
        return r["expected"], r["high"]
    prev = (0, 0)
    for m in (0.25, 0.5, 1, 2, 3, 5, 8, 12, 15):
        cur = hi(minutes=m)
        assert cur[0] >= prev[0] and cur[1] >= prev[1]
        prev = cur
    for look in (None, "cartoon", "whiteboard"):
        for m in (1, 5, 12):
            assert hi(minutes=m, resolution="2160p", look=look)[0] >= hi(minutes=m, resolution="1080p", look=look)[0]
            assert hi(minutes=m, resolution="1080p", look=look)[0] >= hi(minutes=m, resolution="720p", look=look)[0] - 1
    prev = 0
    for n in (0, 1, 10, 50, 200, 500):
        cur = hi(n_photos=n)[0]
        assert cur >= prev
        prev = cur
    prev = 0
    for n in (0, 1, 5, 6, 20, 100):
        cur = hi(n_clips=n)[0]
        assert cur >= prev
        prev = cur
    prev = 0
    for mins in ((), (5,), (5, 30), (5, 30, 120)):
        cur = hi(source_minutes=mins)[0]
        assert cur >= prev
        prev = cur
    assert hi(look="whiteboard")[0] > hi(look=None)[0]


def test_junk_never_breaks_it():
    assert eta.estimate("junk", "1080p")[0] > 0 and eta.estimate(None, None)[0] > 0
    assert eta.estimate(999, "2160p")[0] == eta.estimate(15, "2160p")[0]
    assert eta.facts(float("nan"), None)["minutes"] == 1.0 and eta.facts(-4, "x")["minutes"] == 0.25


def test_the_explanation_names_every_phase_with_its_numbers():
    lines = dict(eta.explain(eta.facts(5, "2160p", "cartoon")))
    assert list(lines) == list(eta.PHASES)
    assert "3 waves" in lines["render"] and f"{eta.KNOBS['chunk_s']['4:cartoon']:g} s" in lines["render"] and "5 min" in lines["plan"]


# ======================================================================== the live time left
def _row(minutes=5, res="2160p", look="cartoon", wm="videomk", n_scenes=41, **extra):
    return {"video_id": "v", "status": "STARTED_PROCESSING", "created_at": iso(T0), **extra,
            "request_json": json.dumps({"options": {"target_minutes": minutes, "resolution": res, "look": look, "watermark": {"mode": wm}}})}, [f"b{i:03d}" for i in range(n_scenes)]


def _manifest(ids):
    return making.manifest({"beats": [{"id": i, "scene": {"type": "clip", "props": {}}, "narration": "x"} for i in ids], "language": "en"})


# the owner's 5-minute 4K cartoon on QA, as measured: plan 1..90 s, scenes 90..104, 71 render chunks in three waves (done at 338, 572 and 806 s), the watermark pass to 872, the last step to 920
def _owner_at(t, stuck_render=False, base=None):
    it, ids = base or _row()
    it = dict(it)
    if t < 1:
        return it
    if t < 90:
        it.update(status="PLOT_CREATION", **{making.ATTR_P0: T0 + 1})
        return it
    it.update(status="ASSETS_CREATION", **{making.ATTR_P0: T0 + 1, making.ATTR_P1: T0 + 90, making.ATTR_PLAN: _manifest(ids)})
    n = len(ids) if t >= 104 else int(len(ids) * (t - 90) / 14)
    it[making.ATTR_DONE] = set(ids[:n])
    if n:
        it[making.ATTR_LAST] = T0 + min(t, 104)
    if t >= 104:
        it[making.ATTR_RN] = 71
        steps = [(338, 32), (572, 64), (806, 71)]
        rd, rt = 0, None
        for when, cnt in steps:
            if t >= when and not stuck_render:
                rd, rt = cnt, when
        if rd:
            it[making.ATTR_RD] = set(range(rd))
            it[making.ATTR_RT] = T0 + rt
    if t >= 872 and not stuck_render:
        it.update(**{making.ATTR_STEP: making.STEP_FINISH, making.ATTR_F0: T0 + 872})
    return it


def test_the_owner_video_never_says_four_minutes_at_minute_fourteen():
    seen = {}
    for t in (0, 60, 120, 300, 420, 600, 700, 780, 840, 900, 960):
        out = eta.live(_owner_at(t), T0 + t, "en")
        seen[t] = out
        assert out["left_s"]["low"] <= out["left_s"]["expected"] <= out["left_s"]["high"] and out["left_s"]["expected"] >= 30
    for t in (0, 300, 600, 840):                                                                # the run really ended at 920 s: the number SHOWN is slightly long, never short, never absurd
        truth = 920 - t
        shown = seen[t]["left_s"]["shown"]
        assert truth * 0.95 <= shown <= truth * 1.7 + 30, (t, seen[t]["left_s"], truth)
        assert seen[t]["left_s"]["expected"] >= truth * 0.8 - 30                                # and the honest median is not far under it either
    assert 16 <= seen[0]["minutes"] <= 20 and not seen[0]["late"]                          # at Create: the p80 of the run, 17 to 20 minutes (it took 15.3)
    assert seen[300]["phase"] == "render" and 10 <= seen[300]["minutes"] <= 17              # minute 5: no chunk is stored yet: still ten minutes or more
    assert seen[600]["minutes"] in (5, 6, 7) and seen[600]["phase_done"] == 64             # minute 10: the last seven chunks are the third wave
    assert seen[840]["phase"] == "render" and seen[840]["minutes"] == 2 and seen[840]["line"] == "About 2 min left"   # minute 14: every chunk is stored, the watermark pass is running (80 s were left)
    assert seen[900]["almost"] is True and seen[900]["line"] == "Almost done"                 # 20 s left
    assert seen[960]["phase"] == "finish" and not seen[960]["stalled"]


def test_the_left_time_only_goes_down_while_the_run_moves_as_expected():
    last = None
    for t in range(0, 65, 5):   # the plan (past its expected end a phase gets a fresh, larger remainder: on purpose)
        out = eta.live(_owner_at(t), T0 + t, "en")["left_s"]["expected"]
        assert last is None or out <= last + 1, t
        last = out
    last = None
    for t in range(104, 330, 10):   # the first render wave: no chunk is stored yet: the model's own clock
        out = eta.live(_owner_at(t), T0 + t, "en")["left_s"]["expected"]
        assert last is None or out <= last + 1, t
        last = out


def test_a_render_that_never_finishes_is_stalled_and_never_a_small_number():
    stuck = [_owner_at(t, stuck_render=True) for t in (200, 600, 840)]
    out = [eta.live(it, T0 + t, "en") for it, t in zip(stuck, (200, 600, 840))]
    assert not out[0]["stalled"] and out[1]["stalled"] and out[2]["stalled"]                 # nothing moved for longer than two chunk times
    assert out[2]["line"] == "Taking longer than usual" and out[2]["late"] is False        # it is under the high bound of this size, but stalled
    card = eta.fields(stuck[2], "en", now=T0 + 840)
    assert card["eta_seconds"] is None and card["eta_overrun"] is True                       # released web builds show nothing rather than a number


def test_a_one_minute_video_that_is_far_past_its_high_bound_says_so_and_not_two_minutes():
    base = _row(1, "1080p", None, "none", 8)
    it, ids = base
    it = dict(it, status="ASSETS_CREATION", **{making.ATTR_P0: T0 + 1, making.ATTR_P1: T0 + 40, making.ATTR_PLAN: _manifest(ids), making.ATTR_DONE: set(ids), making.ATTR_LAST: T0 + 50, making.ATTR_RN: 4})
    for t in (200, 420, 840):
        out = eta.live(it, T0 + t, "en")
        assert out["left_s"]["expected"] >= 20
        if t >= 420:
            assert out["late"] is True and out["line"] != "Almost done" and "2 min" not in out["line"]
    assert eta.live(it, T0 + 840, "en")["stalled"] is True


def test_a_phase_that_runs_over_gets_a_fresh_remainder_not_a_stale_one():
    it = dict(_row(2, "1080p", None, "none")[0], status="PLOT_CREATION", **{making.ATTR_P0: T0 + 1})
    at = {t: eta.live(it, T0 + t, "en") for t in (30, 120, 400)}                              # the plan expects ~32 s
    assert at[120]["left_s"]["expected"] > at[400]["left_s"]["expected"] - 400 and at[120]["phase"] == "plan"
    assert at[400]["late"] is True and at[400]["left_s"]["expected"] >= eta.KNOBS["min_left_s"]
    assert at[400]["left_s"]["expected"] >= at[120]["left_s"]["expected"] - 300


def test_the_understanding_of_long_videos_is_counted_and_a_run_without_stamps_follows_the_clock():
    it, _ = _row(2, "1080p", "real", "none")
    u = eta.live(dict(it, understand_phase={"n": 1, "of": 2}), T0 + 100, "en")
    assert u["phase"] == "understand" and u["phase_done"] == 1 and u["phase_total"] == 2 and u["left_s"]["expected"] > 100
    p50, _ = eta.estimate(2, "1080p", "real", watermark=False)
    old = dict(it, status="ASSETS_CREATION")                                                  # an older row: nothing but the clock
    assert eta.live(old, T0 + 60, "en")["left_s"]["expected"] == pytest.approx(eta.predict(eta.facts(2, "1080p", "real", watermark=False))["expected"] - 60, abs=2)
    assert p50 > 100


def test_rows_that_are_not_being_made_or_do_not_say_their_length_give_nothing():
    it, _ = _row()
    for status in ("COMPLETE", "FAILED", "CANCELLED", "REJECTED", "", "SOMETHING"):
        assert eta.live(dict(it, status=status), T0 + 5) == {} and eta.fields(dict(it, status=status)) == {}
    assert eta.live({"status": "ASSETS_CREATION", "created_at": iso(T0)}, T0 + 5) == {}
    assert eta.live(dict(it, created_at="junk"), T0 + 5) == {}


def test_the_phase_of_a_row_comes_from_what_the_row_says():
    it, ids = _row()
    assert eta.phase_of(dict(it)) == ("understand", None, None)
    assert eta.phase_of(dict(it, understand_phase={"n": 1, "of": 3})) == ("understand", 1, 3)
    assert eta.phase_of(dict(it, status="PLOT_CREATION")) == ("plan", None, None)
    base = dict(it, status="ASSETS_CREATION", **{making.ATTR_PLAN: _manifest(ids), making.ATTR_DONE: set(ids[:10])})
    assert eta.phase_of(base) == ("scenes", 10, 41)
    done = dict(base, **{making.ATTR_DONE: set(ids)})
    assert eta.phase_of(done) == ("render", None, None)
    assert eta.phase_of(dict(done, **{making.ATTR_RN: 71, making.ATTR_RD: set(range(5))})) == ("render", 5, 71)
    assert eta.phase_of(dict(done, **{making.ATTR_STEP: making.STEP_FINISH}))[0] == "finish"
    assert eta.phase_of(dict(it, status="ASSETS_CREATION"))[0] == "clock"


def test_the_displayed_number_does_not_jitter():
    k = eta.KNOBS
    assert eta.round_left(30, k) == (None, True) and eta.round_left(60, k) == (None, True)     # up to one minute: "Almost done" (R259b: it was two, and was said with 100 s to go)
    assert eta.round_left(61, k) == (2, False) and eta.round_left(120, k) == (2, False) and eta.round_left(121, k) == (3, False) and eta.round_left(181, k) == (4, False)
    assert eta.round_left(20 * 60, k) == (20, False) and eta.round_left(21 * 60, k) == (25, False) and eta.round_left(25 * 60 + 1, k) == (30, False)   # five-minute steps above twenty
    ms = [eta.round_left(s, k)[1:] and eta.round_left(s, k)[0] for s in range(1300, 100, -10)]
    ms = [m for m in ms if m]
    assert ms == sorted(ms, reverse=True)                                                      # a steady run only ever steps down
    assert eta.line_of(None, True, False, False, "es") == "Casi listo" and eta.line_of(12, False, False, False, "en") == "About 12 min left"
    assert eta.line_of(12, False, True, False, "en").startswith("Taking longer than usual")
    assert eta.line_of(None, True, True, False, "en") == "Taking longer than usual"             # late never says "Almost done"


def test_the_card_carries_the_new_object_and_the_old_fields():
    it, ids = _row()
    out = eta.fields(_owner_at(300), "en", now=T0 + 300)
    assert set(out) >= {"eta", "eta_seconds", "eta_seconds_p50", "eta_seconds_p90", "eta_long", "eta_note"}
    assert set(out["eta"]) >= {"left_s", "phase", "updated_at", "late", "stalled", "line", "minutes", "almost"} and set(out["eta"]["left_s"]) == {"low", "expected", "high", "shown"}
    assert out["eta_seconds"] == out["eta"]["left_s"]["shown"] and out["eta"]["left_s"]["low"] <= out["eta"]["left_s"]["expected"] <= out["eta"]["left_s"]["shown"] <= out["eta"]["left_s"]["high"] and out["eta"]["phase_total"] == 71
    es = eta.fields(_owner_at(300), "es", now=T0 + 300)
    assert es["eta"]["line"].startswith("Faltan unos")
    for fn in ("list_videos.py", "get_video.py"):
        src = open(os.path.join(ROOT, "backend", "lambdas", fn), encoding="utf-8").read()
        assert "eta.fields(" in src and "runtime_cfg" in src


# ======================================================================== the calibration
def _stamp(px=1, lc="other", m=1.0, scale=1.0, **kw):
    f = eta.facts(m, "2160p" if px == 4 else "1080p", lc)
    ph = eta.phase_seconds(f, {**eta.KNOBS, "cal": {}})
    d = {"v": 1, "u": 1, "p": round(ph["plan"] * scale), "s": round(ph["scenes"] * scale), "r": round(ph["render"] * scale), "f": round(ph["finish"] * scale), "t": 0, "m": m, "px": px, "lc": lc,
         "sc": eta.n_scenes(f, eta.KNOBS), "wm": 0}
    d.update(kw)
    d["t"] = d["u"] + d["p"] + d["s"] + d["r"] + d["f"]
    return json.dumps(d)


def test_the_calibration_is_bounded_stepped_and_needs_enough_runs():
    few = [_stamp(scale=2.0) for _ in range(7)]
    assert eta_cal.step({}, few) == {}                                                          # fewer than eight runs: left alone
    out = eta_cal.step({}, [_stamp(scale=2.0, m=m) for m in (1, 1, 2, 2, 3, 3, 4, 4)], "2026-11-30T00:20:00Z")
    row = out["scale"]["1:other"]
    assert all(1.0 < v <= 1.0 + eta.CAL_STEP + 1e-6 for v in row.values()) and out["n"]["1:other"] == 8   # one daily step: at most a quarter
    again = eta_cal.step(out, [_stamp(scale=2.0, m=m) for m in (1, 1, 2, 2, 3, 3, 4, 4)])["scale"]["1:other"]
    assert all(again[p] > row[p] for p in row)
    cur = out
    for _ in range(20):                                                                         # a model that is twice too fast cannot be corrected past the clamp
        cur = eta_cal.step(cur, [_stamp(scale=9.0, m=m) for m in (1, 1, 2, 2, 3, 3, 4, 4)])
    assert all(v <= eta.CAL_MAX for v in cur["scale"]["1:other"].values()) and max(cur["scale"]["1:other"].values()) == eta.CAL_MAX
    slow = eta_cal.step({}, [_stamp(scale=0.1) for _ in range(8)])
    assert all(v >= eta.CAL_MIN for v in slow["scale"]["1:other"].values())
    assert eta_cal.step(out, [_stamp(scale=0.2) for _ in range(8)])["scale"]["1:other"]["render"] < row["render"]   # and it comes back down
    assert "4:cartoon" not in out["scale"] and "1:cartoon" not in out["scale"]                    # buckets are separate


def test_the_calibration_ignores_garbage_and_can_be_frozen():
    junk = ["", "x", "{}", json.dumps({"v": 2}), json.dumps({"v": 1, "px": 3, "lc": "other"}), _stamp(m=99), None, 5, _stamp(p=-1)]
    assert eta_cal.step({}, junk * 3) == {}
    old = {"v": 1, "at": "x", "n": {"1:other": 9}, "scale": {"1:other": {"render": 1.3}}}
    assert eta_cal.step(old, [_stamp(scale=3.0) for _ in range(20)], frozen=True) == old
    assert eta.clean_cal({"scale": {"1:other": {"render": 99, "plan": "x", "nonsense": 1, "scenes": 0.01}, "9:zzz": {"plan": 1.1}}}) == {"1:other": {"render": eta.CAL_MAX, "scenes": eta.CAL_MIN}}
    assert eta.clean_cal(None) == {} and eta.clean_cal("x") == {} and eta.clean_cal({"scale": []}) == {}


def test_the_calibrated_factors_move_the_estimate_and_freeze_ignores_them():
    f = eta.facts(5, "2160p", "cartoon")
    base = eta.predict(f, eta.knobs({}))["expected"]
    cal = {"v": 1, "scale": {"4:cartoon": {"render": 1.5}}}
    assert eta.predict(f, eta.knobs({"eta_cal": cal}))["expected"] > base * 1.3
    assert eta.predict(f, eta.knobs({"eta_cal": cal, "eta_freeze": True}))["expected"] == base
    assert eta.predict(eta.facts(5, "1080p", None), eta.knobs({"eta_cal": cal}))["expected"] == eta.predict(eta.facts(5, "1080p", None))["expected"]   # another bucket


def test_the_plans_config_takes_the_two_new_knobs_and_cleans_them():
    assert plans.clean_config({})["eta_freeze"] is False and plans.clean_config({})["eta_cal"] == {}
    good = {"v": 1, "at": "2026-11-30T00:20:00Z", "n": {"1:other": 9}, "scale": {"1:other": {"render": 1.2}}}
    assert plans.clean_config({"eta_cal": good, "eta_freeze": True})["eta_cal"]["scale"] == {"1:other": {"render": 1.2}} and plans.clean_config({"eta_freeze": "on"})["eta_freeze"] is True
    assert plans.clean_config({"eta_cal": "junk"})["eta_cal"] == {} and plans.clean_config({"eta_cal": {"scale": {"1:other": {"render": 50}}}})["eta_cal"]["scale"]["1:other"]["render"] == eta.CAL_MAX
    plans.set_config({"eta_cal": good})
    try:
        assert eta.runtime_cfg()["eta_cal"]["scale"] == {"1:other": {"render": 1.2}}
    finally:
        plans.set_config(None)


def test_run_daily_writes_only_its_own_knob_and_is_frozen_by_the_switch(monkeypatch):
    monkeypatch.setenv("PLANS_CONFIG_PARAM", "/p")
    stamps = [_stamp(scale=1.4, m=m) for m in (1, 1, 2, 2, 3, 3, 4, 4)]
    monkeypatch.setattr(eta_cal, "read_stamps", lambda *a, **k: stamps)

    class Ssm:
        def __init__(self, raw):
            self.raw, self.put = raw, None

            class E:
                ParameterNotFound = type("PNF", (Exception,), {})
            self.exceptions = E

        def get_parameter(self, Name):
            return {"Parameter": {"Value": json.dumps(self.raw)}}

        def put_parameter(self, **kw):
            self.put = kw

    s = Ssm({"free_web": True, "vidup_global_daily_usd": 3})
    out = eta_cal.run_daily(ssm=s, now=T0)
    assert out["changed"] is True and s.put["Overwrite"] is True and s.put["Name"] == "/p"
    saved = json.loads(s.put["Value"])
    assert saved["free_web"] is True and saved["vidup_global_daily_usd"] == 3 and "scale" in saved["eta_cal"]
    s2 = Ssm({"eta_freeze": True})
    assert eta_cal.run_daily(ssm=s2, now=T0) == {"skipped": "frozen"} and s2.put is None
    monkeypatch.setattr(eta_cal, "read_stamps", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("table down")))
    assert eta_cal.run_daily(ssm=Ssm({}), now=T0) == {"error": True}                           # never raises: the old numbers stay


def test_the_daily_function_runs_the_calibration_and_the_stack_grants_it_access():
    src = open(os.path.join(ROOT, "backend", "lambdas", "plans_daily.py"), encoding="utf-8").read()
    assert "eta_cal.run_daily()" in src
    cdk = open(os.path.join(ROOT, "backend", "plans_feature.py"), encoding="utf-8").read()
    assert 'ssm:PutParameter' in cdk and "eta_fns" in cdk and "EtaCfg" in cdk
    assert "eta_fns=[list_videos_fn, get_video_fn]" in open(os.path.join(ROOT, "backend", "backend_stack.py"), encoding="utf-8").read()


# ======================================================================== the stamps
def test_a_finished_video_stamps_its_real_phase_seconds_and_a_resumed_one_does_not():
    it, ids = _row(2, "1080p", "cartoon", "none", 10)
    it = dict(it, **{making.ATTR_P0: T0 + 5, making.ATTR_P1: T0 + 40, making.ATTR_LAST: T0 + 60, making.ATTR_F0: T0 + 180, making.ATTR_RN: 28})
    js = json.loads(eta.actual_json(it, T0 + 190))
    assert (js["u"], js["p"], js["s"], js["r"], js["f"], js["t"]) == (5, 35, 20, 120, 10, 190) and js["px"] == 1 and js["lc"] == "cartoon" and js["ch"] == 28 and js["m"] == 2.0
    assert eta_cal.parse(json.dumps(js)) is not None
    assert eta.actual_json(dict(it, resumes=1), T0 + 190) is None and eta.actual_json({k: v for k, v in it.items() if k != making.ATTR_F0}, T0 + 190) is None
    assert eta.actual_json(dict(it, **{making.ATTR_P1: T0 + 2}), T0 + 190) is None                # stamps out of order: not a measurement


def test_the_finalize_step_adds_the_stamp_for_a_first_render_only():
    src = open(os.path.join(ROOT, "backend", "lambdas", "engine", "handlers", "finalize_handler.py"), encoding="utf-8").read()
    assert "making_progress.actual(video_id)" in src and src.index("if rev == 1:   # R259") < src.index('update_status(video_id, "COMPLETE"')
    tl = open(os.path.join(ROOT, "backend", "lambdas", "engine", "handlers", "timeline_handler.py"), encoding="utf-8").read()
    assert "making_progress.render_started(video_id, len(chunks))" in tl
    rc = open(os.path.join(ROOT, "backend", "lambdas", "engine", "handlers", "render_chunk_handler.py"), encoding="utf-8").read()
    assert "making_progress.chunk_done(video_id, k)" in rc and "if draft:" in rc


# ======================================================================== the quote
def test_the_quote_keeps_its_released_fields_and_gains_the_expected_and_the_parts():
    est = pricing.eta(3, resolution="1080p", look="cartoon", n_photos=20, n_short_videos=4)
    assert set(est) >= {"low", "high", "model", "expected", "phases"} and 0 < est["low"] < est["expected"] < est["high"]
    assert est["model"]["upload"] == "excluded" and [x["phase"] for x in est["model"]["formula"]] == list(eta.PHASES) and "bands" in est["model"]
    import quote_api
    parts = quote_api.eta_parts(est, "es")
    assert parts and all(set(p) == {"phase", "label", "expected_s", "low_s", "high_s"} for p in parts) and parts[0]["label"] and "render" in [p["phase"] for p in parts]
    assert quote_api.eta_parts(est, "en")[0]["label"] != parts[0]["label"]
    cached = pricing.eta(2, source_minutes=[16, 2], digest=True, cached_flags=[True, True])
    cold = pricing.eta(2, source_minutes=[16, 2], digest=True, cached_flags=[False, False])
    assert cached["expected"] < cold["expected"] and cached["high"] < cold["high"]
    # a longer, bigger video is never quoted shorter
    assert pricing.eta(12, resolution="2160p")["high"] > pricing.eta(12)["high"] > pricing.eta(1)["high"]
    assert pricing.eta(3, n_photos=400, n_short_videos=100, source_minutes=[16])["expected"] > pricing.eta(3)["expected"]
    src = open(os.path.join(ROOT, "backend", "lambdas", "quote_api.py"), encoding="utf-8").read()
    assert '"eta_seconds": {"low": est["low"], "expected": est["expected"], "shown": est["shown"], "high": est["high"]}' in src and '"eta_parts": eta_parts(est, loc)' in src


def test_the_i18n_lines_exist_in_both_languages_and_say_the_wording_rules():
    from common import i18n
    for key in ("eta.line.min", "eta.line.late_min", "eta.line.almost", "eta.line.stalled", *[f"eta.phase.{p}" for p in eta.PHASES]):
        assert key in i18n.EN and key in i18n.ES, key
    assert i18n.t("eta.line.min", "en", n=12) == "About 12 min left" and i18n.t("eta.line.almost", "en") == "Almost done" and i18n.t("eta.line.stalled", "en") == "Taking longer than usual"


def test_the_quote_and_the_live_estimate_are_one_model():
    for m, res, look in ((1, "1080p", None), (5, "2160p", "cartoon"), (12, "1080p", "cartoon")):
        q = pricing.eta(m, resolution=res, look=look)
        f = eta.facts(m, res, look)
        assert q["expected"] == eta.predict(f)["expected"] and abs(q["high"] - eta.predict(f)["high"]) <= 3   # (the quote knows what is attached: its understand band is its own)
        it, _ = _row(m, res, look)
        live = eta.live(dict(it), T0 + 0, "en")
        assert abs(live["left_s"]["expected"] - q["expected"]) <= 6   # (at Create the live model counts scenes and chunks from the minutes too)


# ======================================================================== the stamps are really written (moto)
from engine import making_progress  # noqa: E402
from tests.test_making_status import IDS, PLAN, VID, _item, _put, cloud  # noqa: E402,F401  (cloud is a fixture)


def test_the_pipeline_writes_the_stamps_the_live_time_left_reads(cloud):  # noqa: F811
    _put(cloud, with_plan=False, status="PLOT_CREATION")
    making_progress.begin(VID)
    p0 = float(_item(cloud)[making.ATTR_P0])
    attrs = making_progress.plan_attributes(PLAN)
    assert float(attrs[making.ATTR_P1]) >= p0 and making.ATTR_PLAN in attrs
    cloud.table.update_item(Key={"video_id": VID}, UpdateExpression="SET #s = :s, #p = :p, #t = :t", ExpressionAttributeNames={"#s": "status", "#p": making.ATTR_PLAN, "#t": making.ATTR_P1},
                            ExpressionAttributeValues={":s": "ASSETS_CREATION", ":p": attrs[making.ATTR_PLAN], ":t": attrs[making.ATTR_P1]})
    making_progress.mark_done(VID, IDS[0], False)
    first = float(_item(cloud)[making.ATTR_LAST])
    making_progress.mark_done(VID, IDS[1], False)
    assert float(_item(cloud)[making.ATTR_LAST]) >= first and _item(cloud)[making.ATTR_DONE] == {IDS[0], IDS[1]}
    making_progress.render_started(VID, 12)
    for k in (3, 1, 3, 2):                                         # out of order, one repeated: a set that only grows
        making_progress.chunk_done(VID, k)
    it = _item(cloud)
    assert int(it[making.ATTR_RN]) == 12 and {int(x) for x in it[making.ATTR_RD]} == {1, 2, 3} and float(it[making.ATTR_RT]) >= first
    making_progress.finishing(VID)
    assert float(_item(cloud)[making.ATTR_F0]) >= first and _item(cloud)[making.ATTR_STEP] == making.STEP_FINISH
    # the live time left reads exactly these attributes (the row as DynamoDB returns it: Decimals and sets)
    row = dict(_item(cloud), created_at=iso(p0 - 3), request_json=json.dumps({"options": {"target_minutes": 1, "resolution": "1080p", "look": None, "watermark": {"mode": "none"}}}))
    out = eta.live(row, p0 + 60, "en")
    assert out["phase"] == "finish" and out["left_s"]["expected"] >= 10


def test_nothing_is_stamped_for_an_edit_or_a_video_that_is_not_being_made(cloud):  # noqa: F811
    for status in ("COMPLETE", "FAILED", "CANCELLED"):
        _put(cloud, status=status)
        making_progress.render_started(VID, 5)
        making_progress.chunk_done(VID, 1)
        it = _item(cloud)
        assert making.ATTR_RN not in it and making.ATTR_RD not in it, status
    making_progress.render_started("no-such-video", 5)
    making_progress.chunk_done("no-such-video", 1)
    assert "Item" not in cloud.table.get_item(Key={"video_id": "no-such-video"})


def test_a_new_attempt_forgets_the_stamps_and_the_actual_stamp_is_built_from_the_row(cloud):  # noqa: F811
    _put(cloud)
    t = 1_800_000_000.0
    cloud.table.update_item(Key={"video_id": VID}, UpdateExpression="SET created_at = :c, request_json = :r, #p0 = :a, #p1 = :b, #l = :l, #f = :f, #rn = :n",
                            ExpressionAttributeNames={"#p0": making.ATTR_P0, "#p1": making.ATTR_P1, "#l": making.ATTR_LAST, "#f": making.ATTR_F0, "#rn": making.ATTR_RN},
                            ExpressionAttributeValues={":c": iso(t), ":r": json.dumps({"options": {"target_minutes": 2, "resolution": "1080p", "look": "cartoon", "watermark": {"mode": "none"}}}),
                                                       ":a": __import__("decimal").Decimal(str(t + 4)), ":b": __import__("decimal").Decimal(str(t + 30)), ":l": __import__("decimal").Decimal(str(t + 50)),
                                                       ":f": __import__("decimal").Decimal(str(t + 150)), ":n": 14})
    got = making_progress.actual(VID, now=t + 160)
    js = json.loads(got["eta_actual"])
    assert (js["u"], js["p"], js["s"], js["r"], js["f"], js["t"], js["ch"]) == (4, 26, 20, 100, 10, 160, 14)
    assert making_progress.actual("no-such-video") == {} and making_progress.actual(VID, now=t - 100) == {}   # a wrong clock is not a measurement
    making_progress.begin(VID)
    it = _item(cloud)
    assert making.ATTR_F0 not in it and making.ATTR_RN not in it and making.ATTR_LAST not in it and making.ATTR_P0 in it


# ======================================================================== R259b: the tuning after two live runs (docs/ETA_TUNING_2026-11-30.md)
def _live_spec(run):
    return {"minutes": run["minutes"], "resolution": run["resolution"], "look": run["look"], "watermark": run["watermark"], "n_photos": run["n_photos"], "n_clips": run["n_clips"],
            "chunks": run["assumed_chunks"], "scenes": 19 if run["label"] == "r256b" else 10, "boundaries": {**run["boundaries_s"], "done": run["real_total_from_create_s"]}}


def _replay(run, stamped=True):
    sp, done, out = _live_spec(run), run["real_total_from_create_s"], []
    for t, line, expected in run["polls"]:
        row = eta_fit.row_at(sp, max(1.0, t))
        if not stamped:
            row.pop(making.ATTR_RN, None)                                  # the first deploy never stamped the chunk total (the timeline step had no write right)
        out.append((t, done - t, line, expected, eta.live(row, eta_fit.T0 + t, "en"), eta.fields(row, "en", now=eta_fit.T0 + t)))
    return out


@pytest.mark.parametrize("stamped", [True, False])
def test_the_two_live_runs_replayed_with_the_tuned_model(stamped):
    seen = [x for run in LIVE for x in _replay(run, stamped)]
    assert len(seen) == 21
    ge = sum(1 for _, truth, _, _, out, _ in seen if out["left_s"]["shown"] >= truth)
    assert ge / len(seen) >= 0.75                                                           # before: 10 of 21; the number shown is long about four times in five (80 % is the target on the whole history)
    for t, truth, old_line, old_expected, out, card in seen:
        if out["almost"]:
            assert truth <= 90, (t, truth, out)                                              # "Almost done" means under about a minute and a half: it was said with 100 to 170 s to go
        if truth > 60 and t > 5:
            assert out["left_s"]["expected"] > 30 and out["left_s"]["shown"] > 40, (t, truth, out["left_s"])   # never at the floor while a minute or more is left
        assert card["eta_seconds"] == (0 if out["almost"] else out["left_s"]["shown"])      # the legacy field follows the live line (it froze at 60)
    for run in LIVE:
        rows = [x for x in _replay(run, stamped)]
        tail = [r[5]["eta_seconds"] for r in rows[-4:]]
        assert len(set(tail)) > 1 or tail[-1] == 0                                           # not frozen


def test_the_second_live_run_is_no_longer_short_at_the_start():
    run = next(r for r in LIVE if r["label"] == "r256b")
    t, truth, _, old_expected, out, _ = _replay(run)[0]
    assert old_expected < 0.9 * truth and out["left_s"]["expected"] >= 0.75 * truth and out["left_s"]["shown"] >= truth    # the plan of a video made of 60 photos and 15 clips takes 78 s, not 32
    own = eta.phase_seconds(eta.facts(2, "1080p", "real", n_photos=60, n_clips=15), {**eta.KNOBS, "cal": {}})["plan"]
    plain = eta.phase_seconds(eta.facts(2, "1080p", "real"), {**eta.KNOBS, "cal": {}})["plan"]
    assert own > 2 * plain and 60 <= own <= 100


def test_the_shown_number_is_long_four_times_in_five_over_the_whole_history_and_almost_done_is_honest():
    cov = eta_fit.replay_coverage(RUNS)
    assert cov["polls"] > 3000 and cov["shown_ge_truth"] >= 0.80 and cov["expected_ge_truth"] < cov["shown_ge_truth"]
    assert cov["almost_done_with_over_90s_left"] <= 0.06                                    # it was 38 % before the tuning
    own = eta_fit.replay_coverage([r for r in RUNS if (r.get("n_photos") or 0) + (r.get("n_clips") or 0) >= 20])
    assert own["shown_ge_truth"] >= 0.80


def test_render_chunks_remaining_never_sit_at_the_floor_and_a_missing_total_is_estimated():
    it, ids = _row(2, "1080p", None, "none", 20)
    it = dict(it, status="ASSETS_CREATION", **{making.ATTR_P0: T0 + 1, making.ATTR_P1: T0 + 40, making.ATTR_PLAN: _manifest(ids), making.ATTR_DONE: set(ids), making.ATTR_LAST: T0 + 50})
    for t in (120, 200, 240, 400):                                                         # no chunk stored, no total stamped, the model's clock runs out (~160 s of render): a growing fresh remainder
        out = eta.live(it, T0 + t, "en")
        assert out["left_s"]["shown"] > 45 and (out["left_s"]["expected"] > 30 or t < 230)   # the number shown never sits at the floor; the median may touch it only while the model s own clock is still running
    with_rd = dict(it, **{making.ATTR_RD: {0, 1, 2}, making.ATTR_RT: T0 + 200})            # three chunks stored, the total never stamped: estimated, at least one more chunk to go
    out = eta.live(with_rd, T0 + 205, "en")
    assert out["phase"] == "render" and out["phase_total"] >= 4 and out["phase_done"] == 3 and out["left_s"]["expected"] >= 30
    full = dict(with_rd, **{making.ATTR_RN: 3, making.ATTR_RD: {0, 1, 2}})
    assert eta.live(full, T0 + 205, "en")["left_s"]["expected"] <= 45                          # all stored: the last step only (the 30 s floor)


def test_the_timeline_step_may_stamp_the_chunk_total_and_the_quote_carries_the_shown_number():
    src = open(os.path.join(ROOT, "backend", "engine_v2.py"), encoding="utf-8").read()
    assert 'timeline_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:UpdateItem"], resources=[videos_table.table_arn]))' in src
    est = pricing.eta(2, resolution="1080p", look="real", n_photos=60, n_short_videos=15)
    assert est["expected"] <= est["shown"] <= est["high"] and est["shown"] > est["expected"] * 1.2
    q = open(os.path.join(ROOT, "backend", "lambdas", "quote_api.py"), encoding="utf-8").read()
    assert '"shown": est["shown"]' in q
