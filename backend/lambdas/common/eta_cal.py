"""The self-calibration of the time model (R259, docs/ETA_CALCULATOR_2026-11-30.md section "Self-calibration").

Every video that finishes stamps its real phase seconds on its row (`eta_actual`, engine/making_progress.py). Once a day (the daily plans function, no new AWS resource) this file takes the last
`LAST_N` such videos of each bucket (resolution class x look class), compares each phase with what the FITTED model says for the same drivers, and moves that bucket's phase factor toward the
median ratio. Bounds, all of them in `common/eta.py`: a factor stays in [CAL_MIN, CAL_MAX] = [0.6, 1.8]; one daily step moves it by at most CAL_STEP = 25 % of its value; a bucket with fewer than
CAL_MIN_RUNS = 8 runs is left alone; the `eta_freeze` knob (plans config) stops it. The result is the knob `eta_cal` of the plans config (the one SSM parameter every function already reads).
The understand phase is not calibrated (what is attached is unknown to the stamp): only plan, scenes, render and finish.

  step(old, rows, ...)   pure: the new `eta_cal` from the old one and the stamps
  run_daily(...)         the I/O: scan the stamps, step, write the knob
"""
import json
import logging
import os
import statistics
import time
from typing import Any, Dict, Iterable, List, Optional

from common import eta

logger = logging.getLogger()

LAST_N = 40                  # videos per bucket that count
PHASES_CAL = ("plan", "scenes", "render", "finish")
FLOOR_S = 10.0               # a phase of a few seconds is judged against 10 s: 8 s that take 20 s are a 2x, not a mess
KEY = {"plan": "p", "scenes": "s", "render": "r", "finish": "f"}


def parse(raw: Any) -> Optional[Dict[str, Any]]:
    """One stamp as a dict, or None when it is not a usable one (any malformed value)."""
    try:
        d = json.loads(raw) if isinstance(raw, str) else None
        if not isinstance(d, dict) or d.get("v") != 1 or d.get("px") not in (1, 4) or d.get("lc") not in ("other", "cartoon", "whiteboard"):
            return None
        for key in ("p", "s", "r", "f", "t"):
            if not isinstance(d.get(key), (int, float)) or d[key] < 0 or d[key] > 6 * 3600:
                return None
        if not isinstance(d.get("m"), (int, float)) or not (0.1 <= d["m"] <= 15):
            return None
        return d
    except (ValueError, TypeError):
        return None


def predicted(d: Dict[str, Any]) -> Dict[str, float]:
    """What the FITTED model (no calibration) says for the drivers of a stamped run, with the real scene and chunk counts."""
    f = eta.facts(d["m"], "2160p" if d["px"] == 4 else "1080p", d["lc"], watermark=bool(d.get("wm")), scenes=int(d.get("sc") or 0) or None, chunks=int(d.get("ch") or 0) or None)
    k = {**eta.KNOBS, "cal": {}}
    return eta.phase_seconds(f, k)


def step(old: Any, stamps: Iterable[Any], now_iso: str = "", frozen: bool = False) -> Dict[str, Any]:
    """The new `eta_cal` (see the module doc). `stamps` are `eta_actual` strings, newest first. Returns the OLD value untouched when frozen."""
    cur = eta.clean_cal(old)
    if frozen:
        return old if isinstance(old, dict) else {}
    rows = [d for d in (parse(s) for s in stamps) if d]
    by_b: Dict[str, List[Dict[str, Any]]] = {}
    for d in rows:
        b = f"{d['px']}:{d['lc']}"
        if len(by_b.setdefault(b, [])) < LAST_N:
            by_b[b].append(d)
    scale: Dict[str, Dict[str, float]] = {b: dict(r) for b, r in cur.items()}
    n: Dict[str, int] = {}
    for b, ds in by_b.items():
        if len(ds) < eta.CAL_MIN_RUNS:
            continue
        n[b] = len(ds)
        preds = [predicted(d) for d in ds]
        for ph in PHASES_CAL:
            ratios = [d[KEY[ph]] / max(p[ph], FLOOR_S) for d, p in zip(ds, preds)]
            target = min(eta.CAL_MAX, max(eta.CAL_MIN, statistics.median(ratios)))
            old_v = scale.get(b, {}).get(ph, 1.0)
            move = max(-eta.CAL_STEP * old_v, min(eta.CAL_STEP * old_v, target - old_v))   # one step: at most a quarter of the value
            new_v = min(eta.CAL_MAX, max(eta.CAL_MIN, old_v + move))
            scale.setdefault(b, {})[ph] = round(new_v, 3)
    out_scale = {b: r for b, r in scale.items() if any(abs(v - 1.0) > 0.005 for v in r.values())}
    if not out_scale:
        return {}
    return {"v": 1, "at": now_iso, "n": {b: n.get(b, 0) for b in out_scale}, "scale": out_scale}


# ------------------------------------------------------------------------------------------------ the I/O (the daily function)
def read_stamps(table: Any = None, days: int = 14, now: Optional[float] = None) -> List[str]:
    """The `eta_actual` strings of videos created in the last `days`, newest first. A scan with a filter (the daily function does one already)."""
    import boto3
    from boto3.dynamodb.conditions import Attr
    table = table or boto3.resource("dynamodb").Table(os.environ["VIDEOS_TABLE"])
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((time.time() if now is None else now) - days * 86400))
    kw: Dict[str, Any] = {"FilterExpression": Attr("eta_actual").exists() & Attr("created_at").gte(since), "ProjectionExpression": "eta_actual, created_at"}
    rows: List[Dict[str, Any]] = []
    while True:
        res = table.scan(**kw)
        rows += res.get("Items", [])
        if not res.get("LastEvaluatedKey"):
            break
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]
    rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return [str(r["eta_actual"]) for r in rows]


def run_daily(ssm: Any = None, table: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Reads the stamps and the plans config, writes the new `eta_cal` into the same parameter (every other knob untouched). Never raises: a failed calibration leaves the old numbers."""
    try:
        name = os.environ.get("PLANS_CONFIG_PARAM")
        if not name:
            return {"skipped": "no parameter"}
        if ssm is None:
            import boto3
            ssm = boto3.client("ssm")
        try:
            raw = json.loads(ssm.get_parameter(Name=name)["Parameter"]["Value"] or "{}")
        except ssm.exceptions.ParameterNotFound:
            raw = {}
        if raw.get("eta_freeze") in (True, "true", "1", "on", "yes"):
            return {"skipped": "frozen"}
        stamps = read_stamps(table, now=now)
        new = step(raw.get("eta_cal"), stamps, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now)))
        if new == (raw.get("eta_cal") or {}):
            return {"changed": False, "stamps": len(stamps)}
        if new:
            raw["eta_cal"] = new
        else:
            raw.pop("eta_cal", None)
        ssm.put_parameter(Name=name, Value=json.dumps(raw, separators=(",", ":"), sort_keys=True), Type="String", Overwrite=True)
        return {"changed": True, "stamps": len(stamps), "buckets": sorted((new.get("scale") or {}))}
    except Exception:   # noqa: BLE001
        logger.exception("ETA_CALIBRATION_FAILED (the old numbers stay)")
        return {"error": True}
