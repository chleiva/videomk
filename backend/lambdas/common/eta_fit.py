"""The FIT of the time model (common/eta.py): from the anonymised runs `backend/scripts/eta_calibration.py collect` writes (one row per completed video: the drivers and the seconds of each phase) to the knobs,
the bands and the error table. Pure functions, no I/O, no library: least squares written out so a person can check them.

  phases5(run)    the five model phases of a measured run: understand (Create to the plan step), plan, scenes (cut + voices and pictures), render (timeline + chunks + watermark), finish (last step + waits)
  fit_all(runs)   {"knobs": {...}, "n": {...}, "errors": {...}, "table": [...]} ; the knobs are the ones in eta.KNOBS that are fitted, everything else is kept
  evaluate(runs, knobs)   the error table of a knob set on runs (predicted p20/p50/p90 vs actual)
"""
import math
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import eta

PHASE_FLOOR_S = 30.0
MAX_TOTAL_S = 3000.0   # a run longer than this is a stuck run that was rescued, not a measurement


def is_good(r: Dict[str, Any]) -> bool:
    ps = r.get("phase_s") or {}
    return bool(r.get("minutes")) and not r.get("recovered") and bool(r.get("render")) and ps.get("finalize", 0) > 0 and r.get("total_s", 1e9) < MAX_TOTAL_S


def phases5(r: Dict[str, Any]) -> Dict[str, float]:
    ps = r["phase_s"]
    return {"understand": ps["understand"] + float(r.get("pre_s") or 0.0), "plan": ps["plan"], "scenes": ps["cut"] + ps["beats"], "render": ps["timeline"] + ps["render"] + ps["mark"],
            "finish": ps["finalize"] + ps.get("other", 0.0)}


def facts_of_run(r: Dict[str, Any], real_counts: bool = True) -> Dict[str, Any]:
    """The drivers the model sees for a measured run (its asked minutes, resolution, look; the scenes and chunks are ESTIMATED from the minutes, as at Create: real_counts False)."""
    return eta.facts(r["minutes"], r.get("resolution"), r.get("look"), watermark=(r.get("watermark") or "none") != "none", n_photos=r.get("n_photos") or 0, n_clips=r.get("n_clips") or 0,
                     scenes=(r.get("n_beats") if real_counts else None), chunks=((r.get("render") or {}).get("chunks") if real_counts else None))


# ------------------------------------------------------------------------------------------------ least squares
def pct(xs: Sequence[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def ols(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float]:
    n = len(xs)
    if n < 3 or max(xs) - min(xs) < 1e-9:
        return (statistics.median(ys) if ys else 0.0), 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return my - b * mx, b


def robust_line(xs: Sequence[float], ys: Sequence[float], nonneg: bool = True) -> Tuple[float, float]:
    """y = a + b x. Least squares, then once more without the points more than 3 robust deviations (MAD) from the first line; a and b are never negative (a negative fixed time is not a time)."""
    a, b = ols(xs, ys)
    res = [y - (a + b * x) for x, y in zip(xs, ys)]
    mad = statistics.median([abs(e - statistics.median(res)) for e in res]) * 1.4826 if res else 0.0
    keep = [i for i, e in enumerate(res) if mad <= 0 or abs(e - statistics.median(res)) <= 3 * mad]
    if len(keep) >= 3 and len(keep) < len(xs):
        a, b = ols([xs[i] for i in keep], [ys[i] for i in keep])
    if nonneg:
        if b < 0:
            a, b = (statistics.median(ys) if ys else 0.0), 0.0
        if a < 0:   # through the origin
            b = sum(x * y for x, y in zip(xs, ys)) / max(1e-9, sum(x * x for x in xs))
            a = 0.0
    return a, b


# ------------------------------------------------------------------------------------------------ the fit
def fit_knobs(runs: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """The fitted knob set (the full eta.KNOBS with the fitted values in) and the number of runs behind each part."""
    good = [r for r in runs if is_good(r)]
    k: Dict[str, Any] = {}
    n: Dict[str, int] = {}
    # plan: by look class
    k["plan_a"], k["plan_b"] = dict(eta.KNOBS["plan_a"]), dict(eta.KNOBS["plan_b"])
    for lc in ("other", "cartoon", "whiteboard"):
        rs = [r for r in good if eta.look_class(r.get("look")) == lc]
        n["plan:" + lc] = len(rs)
        if len(rs) >= 6:
            a, b = robust_line([r["minutes"] for r in rs], [r["phase_s"]["plan"] for r in rs])
            k["plan_a"][lc], k["plan_b"][lc] = round(a, 1), round(b, 2)
    # scenes: voices and pictures by the number of scenes (the runs without a cut), the cut by its median
    rs = [r for r in good if r.get("n_beats") and r["phase_s"]["cut"] == 0]
    n["scenes"] = len(rs)
    if len(rs) >= 6:
        a, b = robust_line([float(r["n_beats"]) for r in rs], [r["phase_s"]["beats"] for r in rs])
        k["beats_a"], k["beats_b"] = round(a, 1), round(b, 2)
    cuts = [r["phase_s"]["cut"] for r in good if r["phase_s"]["cut"] > 0]
    n["cut"] = len(cuts)
    if cuts:
        k["cut_s"] = round(statistics.median(cuts), 1)
    rs = [r for r in good if r.get("n_beats")]
    if len(rs) >= 6:   # scenes per asked minute: through a fixed part
        a, b = robust_line([r["minutes"] for r in rs], [float(r["n_beats"]) for r in rs])
        k["scenes_fixed"], k["scenes_per_min"] = round(a, 1), round(b, 2)
    # render: chunks per minute and seconds per chunk by bucket (resolution class x look class), then the fixed part and the slowest-chunk factor
    k["cpm"], k["chunk_s"] = dict(eta.KNOBS["cpm"]), dict(eta.KNOBS["chunk_s"])
    by_b: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in good:
        by_b[eta.bucket_of(r.get("resolution"), r.get("look"))].append(r)
    for px in (1, 4):
        pool = [r for r in good if eta.px_of(r.get("resolution")) == px and eta.look_class(r.get("look")) != "cartoon"]
        for lc in ("other", "cartoon", "whiteboard"):
            b = f"{px}:{lc}"
            rs = by_b.get(b, [])
            n["render:" + b] = len(rs)
            use = rs if len(rs) >= 3 else (pool if lc != "cartoon" else [])
            if use:
                cpms = [r["render"]["chunks"] / (r["timeline_s"] / 60.0) for r in use if r.get("timeline_s")]
                if cpms:
                    k["cpm"][b] = round(statistics.median(cpms), 1)
                k["chunk_s"][b] = round(statistics.median([r["render"]["chunk_p50_s"] for r in use]), 0)
    k["tl_s"] = round(statistics.median([r["phase_s"]["timeline"] for r in good]), 1) if good else eta.KNOBS["tl_s"]
    # watermark pass: runs that had one
    ms = [r for r in good if r.get("had_mark") and r["phase_s"]["mark"] > 0]
    n["mark"] = len(ms)
    if len(ms) >= 5:
        a, b = robust_line([r["minutes"] * eta.px_of(r.get("resolution")) for r in ms], [r["phase_s"]["mark"] for r in ms])
        k["mark_a"], k["mark_b"] = round(a, 1), round(b, 2)
    # render fixed part and slowest-chunk factor: render phase (without the watermark pass and the timeline) = r0 + r_k x waves x chunk_s, from the REAL chunk counts
    kk = {**eta.KNOBS, **k}
    xs, ys = [], []
    for r in good:
        waves = math.ceil(r["render"]["chunks"] / kk["par"])
        xs.append(waves * kk["chunk_s"][eta.bucket_of(r.get("resolution"), r.get("look"))])
        ys.append(r["phase_s"]["render"])
    if len(xs) >= 6:
        a, b = robust_line(xs, ys)
        k["r0"], k["r_k"] = round(a, 1), round(b, 2)
    # finish: last step + waits, by minutes x resolution factor
    fs = good
    n["finish"] = len(fs)
    if len(fs) >= 6:
        a, b = robust_line([r["minutes"] * eta.px_of(r.get("resolution")) for r in fs], [phases5(r)["finish"] for r in fs])
        k["f0"], k["f1"] = round(a, 1), round(b, 2)
    knobs = {**eta.KNOBS, **k}
    knobs["cal"] = {}
    knobs["total_adjust"] = 1.0   # the correction is what is being fitted below
    # bands: the ratio actual / predicted per phase, and for the total by size
    ratios: Dict[str, List[float]] = defaultdict(list)
    tot: Dict[str, List[float]] = defaultdict(list)
    sums, acts = [], []
    for r in good:
        pred = eta.phase_seconds(facts_of_run(r, real_counts=False), knobs)
        act = phases5(r)
        for p in ("plan", "scenes", "render", "finish"):
            ratios[p].append(act[p] / max(pred[p], PHASE_FLOOR_S))   # a phase of a few seconds is judged against PHASE_FLOOR_S: 8 s that take 60 s are a 2x, not a 7x
        rest_p = sum(v for p, v in pred.items() if p != "understand")
        rest_a = sum(v for p, v in act.items() if p != "understand")
        sums.append(rest_p)
        acts.append(rest_a)
    adj = statistics.median([a / p for a, p in zip(acts, sums) if p > 0]) if sums else 1.0
    knobs["total_adjust"] = round(adj, 3)
    for (rp, ra) in zip(sums, acts):
        tot[eta._tier(rp * adj)].append(ra / (rp * adj))   # noqa: SLF001
    bands = dict(eta.KNOBS["bands"])
    for p, rs in ratios.items():
        if len(rs) >= 8:
            bands[p] = [round(pct(rs, .2), 2), round(pct(rs, .9), 2)]
    knobs["bands"] = bands
    tb = dict(eta.KNOBS["total_bands"])
    for t, rs in tot.items():
        n["total:" + t] = len(rs)
        if len(rs) >= 8:
            tb[t] = [round(pct(rs, .2), 2), round(pct(rs, .9), 2)]
    knobs["total_bands"] = tb
    n["runs_used"], n["runs_seen"] = len(good), len(runs)
    return knobs, n


FITTED = ("plan_a", "plan_b", "scenes_per_min", "scenes_fixed", "beats_a", "beats_b", "cut_s", "tl_s", "r0", "r_k", "cpm", "chunk_s", "mark_a", "mark_b", "f0", "f1", "total_adjust", "bands", "total_bands")


def fit_all(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    knobs, n = fit_knobs(runs)
    out_knobs = {key: knobs[key] for key in FITTED}
    ev = evaluate(runs, knobs)
    return {"knobs": out_knobs, "n": n, "errors": ev["summary"], "table": ev["table"], "cv": cross_validate(runs)}


# ------------------------------------------------------------------------------------------------ the error table
def _eval_rows(runs: List[Dict[str, Any]], knobs: Dict[str, Any], real_counts: bool = False) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for r in runs:
        if not is_good(r):
            continue
        pr = eta.predict(facts_of_run(r, real_counts=real_counts), knobs)
        und_p = pr["phases"][0]["expected_s"]   # the understand phase is left out of both sides: only runs with long videos have one (too few to judge)
        act = sum(v for p, v in phases5(r).items() if p != "understand")
        rows.append({"res": "4K" if eta.px_of(r.get("resolution")) == 4 else r.get("resolution"), "look": eta.look_class(r.get("look")), "minutes": r["minutes"],
                     "pred_lo": pr["low"] - und_p * knobs["bands"]["understand"][0], "pred": pr["expected"] - und_p, "pred_hi": pr["high"] - und_p * knobs["bands"]["understand"][1], "act": act})
    return rows


def evaluate(runs: List[Dict[str, Any]], knobs: Dict[str, Any], real_counts: bool = False) -> Dict[str, Any]:
    """Predicted (p20, p50, p90 of the whole run apart from the understand phase) against actual, per bucket and overall. The scenes and chunks are estimated from the minutes, as at Create."""
    rows = _eval_rows(runs, knobs, real_counts)
    return {"summary": _summ(rows), "table": _table(rows), "rows_n": len(rows)}


def _summ(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    err = [abs(r["pred"] - r["act"]) / r["act"] for r in rows]
    return {"n": len(rows), "median_abs_pct_err": round(statistics.median(err), 3), "within_20pct": round(sum(1 for e in err if e <= 0.2) / len(rows), 3), "within_35pct": round(sum(1 for e in err if e <= 0.35) / len(rows), 3),
            "below_high": round(sum(1 for r in rows if r["act"] <= r["pred_hi"]) / len(rows), 3), "above_low": round(sum(1 for r in rows if r["act"] >= r["pred_lo"]) / len(rows), 3),
            "bias_median_pred_over_act": round(statistics.median([r["pred"] / r["act"] for r in rows]), 3)}


def length_bucket(m: float) -> str:
    return "<=1 min" if m <= 1.0 else "2-3 min" if m <= 3.0 else "4-6 min" if m <= 6.0 else "7+ min"


def _table(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    g: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        g[(str(r["res"]), r["look"], length_bucket(r["minutes"]))].append(r)
    out = []
    for (res, look, lb), rs in sorted(g.items()):
        s = _summ(rs)
        out.append({"resolution": res, "look": look, "length": lb, "n": len(rs), "pred_p50_s": round(statistics.median([r["pred"] for r in rs])), "act_p50_s": round(statistics.median([r["act"] for r in rs])),
                    "act_p90_s": round(pct([r["act"] for r in rs], .9)), "pred_high_s": round(statistics.median([r["pred_hi"] for r in rs])), "median_abs_pct_err": s["median_abs_pct_err"],
                    "share_below_high": s["below_high"], "thin": len(rs) < 8})
    return out


def cross_validate(runs: List[Dict[str, Any]], folds: int = 5) -> Dict[str, Any]:
    """Out-of-sample: five folds (every fifth run in start order); fit on four, predict the fifth. The honest number."""
    good = [r for r in runs if is_good(r)]
    pooled: List[Dict[str, Any]] = []
    for f in range(folds):
        train = [r for i, r in enumerate(good) if i % folds != f]
        knobs, _ = fit_knobs(train)
        pooled += _eval_rows([r for i, r in enumerate(good) if i % folds == f], knobs)
    return {"folds": folds, "summary": _summ(pooled), "table": _table(pooled)}
