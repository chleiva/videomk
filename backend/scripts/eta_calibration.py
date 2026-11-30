#!/usr/bin/env python3
"""R259: MEASURE how long each phase of a video takes, and what drives it (docs/ETA_CALCULATOR_2026-11-30.md).

Reads (READ ONLY) the Step Functions execution history of the generate workflow of a stage plus the facts of the matching video rows, and writes ONE ANONYMISED table:
one row per completed video, with the minutes asked, resolution, look, number of photos and clips, scenes, render chunks and the seconds each phase took.
No ids, no prompts, no titles, no media names are written (the join key is used in memory only). Then it fits the per-phase linear terms of `common/eta.py` and prints the error table.

  python backend/scripts/eta_calibration.py collect --stage qa --days 14 --out docs/fixtures/eta/qa_runs.json [--cache DIR]
  python backend/scripts/eta_calibration.py fit docs/fixtures/eta/qa_runs.json --out docs/fixtures/eta/qa_fit.json

`collect` needs AWS credentials for the stage (AWS_PROFILE=qa, region eu-west-1), read only: states:ListExecutions / GetExecutionHistory and a dynamodb Scan of the videos table.
`--cache DIR` keeps the raw per-execution summaries (still anonymised) so a re-run does not call AWS again. `fit` needs no AWS.
"""
import argparse
import csv
import hashlib
import json
import os
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

STAGES = {"qa": {"profile": "qa", "region": "eu-west-1"}}
MACHINE = "generate_video_workflow_v2"

# top-level state -> phase of the model. Anything not listed (choices, waits between) is counted in "other".
PHASE_OF = {
    "V2PrepareStart": "understand", "V2PrepareCheck": "understand", "V2PrepareWait": "understand", "V2UnderstandWait": "understand", "V2CutWait": "cut",
    "V2UnderstandStart": "understand", "V2UnderstandCheck": "understand", "V2UnderstandWait": "understand", "V2UnderstandMerge": "understand", "V2UnderstandFallback": "understand",
    "V2Plan": "plan", "V2Replan": "plan",
    "V2CutStart": "cut", "V2CutCheck": "cut", "V2CutWait": "cut",
    "V2Beats": "beats", "V2ReEnter": "beats", "V2ResumeStart": "beats",
    "V2Timeline": "timeline",
    "V2Render": "render",
    "V2MarkProbe": "mark", "V2MarkPlan": "mark", "V2MarkSegments": "mark",
    "V2Finalize": "finalize",
    "V2Recover": "recover",
}
INNER = ("V2Beat", "V2RenderChunk", "V2RenderChunkHd", "V2MarkOne", "V2MarkProbeOne", "V2Chunks", "V2Audio")   # states inside a Map or the Parallel: not part of the top-level sequence
PHASES = ("understand", "plan", "cut", "beats", "timeline", "render", "mark", "finalize")
CHUNK_STATES = ("V2RenderChunk", "V2RenderChunkHd")
BEAT_STATE = "V2Beat"


def _ts(x: Any) -> float:
    return x.timestamp() if hasattr(x, "timestamp") else float(x)


def _num(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def peak_parallel(spans: List[Tuple[float, float]]) -> int:
    ev = sorted([(s, 1) for s, _ in spans] + [(e, -1) for _, e in spans], key=lambda x: (x[0], x[1]))
    cur = best = 0
    for _, d in ev:
        cur += d
        best = max(best, cur)
    return best


def summarise_history(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Per-phase seconds and the counts of one execution. Pure (events are the get_execution_history events, timestamps as datetime or number)."""
    by_id = {e["id"]: e for e in events}
    child: Dict[int, Dict[str, Any]] = {}
    for e in events:
        if e["type"].startswith("LambdaFunction") or e["type"] == "TaskStateExited":
            child[e.get("previousEventId")] = e
    entered: List[Tuple[str, float, int]] = [(e["stateEnteredEventDetails"]["name"], _ts(e["timestamp"]), e["id"]) for e in events if e["type"].endswith("StateEntered") and e["type"] != "ChoiceStateEntered"
                                             and "stateEnteredEventDetails" in e]
    top = sorted((t, n) for n, t, _ in entered if n not in INNER)   # the top-level sequence: a state owns the time up to the next state's entry (choices take no time)
    phase_s: Dict[str, float] = defaultdict(float)
    taken: Dict[str, int] = defaultdict(int)
    t_end_all = _ts(events[-1]["timestamp"])
    for i, (t0, name) in enumerate(top):
        nxt = top[i + 1][0] if i + 1 < len(top) else t_end_all
        taken[name] += 1
        if name in PHASE_OF:
            phase_s[PHASE_OF[name]] += max(0.0, nxt - t0)
    t_start = _ts(events[0]["timestamp"])
    t_end = _ts(events[-1]["timestamp"])
    chunk_spans: List[Tuple[float, float]] = []
    beat_spans: List[Tuple[float, float]] = []
    failed_tasks = 0
    for name, t0, eid in entered:
        if name in CHUNK_STATES or name == BEAT_STATE:
            e = by_id[eid]
            for _ in range(8):   # follow Scheduled -> Started -> Succeeded -> Exited
                nxt = child.get(e["id"])
                if not nxt:
                    break
                e = nxt
                if e["type"] == "TaskStateExited":
                    (chunk_spans if name in CHUNK_STATES else beat_spans).append((t0, _ts(e["timestamp"])))
                    break
    for e in events:
        if e["type"] in ("LambdaFunctionFailed", "LambdaFunctionTimedOut", "TaskFailed", "TaskTimedOut"):
            failed_tasks += 1
    out: Dict[str, Any] = {"total_s": round(t_end - t_start, 1), "phase_s": {k: round(phase_s.get(k, 0.0), 1) for k in PHASES}, "recover_s": round(phase_s.get("recover", 0.0), 1),
                           "recovered": taken.get("V2Recover", 0) > 0 or taken.get("V2Replan", 0) > 0 or taken.get("V2ReEnter", 0) > 1, "failed_tasks": failed_tasks,
                           "understand_visits": taken.get("V2UnderstandStart", 0) + taken.get("V2PrepareStart", 0), "cut_visits": taken.get("V2CutStart", 0),
                           "had_mark": taken.get("V2MarkPlan", 0) > 0, "mark_probe": taken.get("V2MarkProbe", 0) > 0}
    out["phase_s"]["other"] = round(max(0.0, out["total_s"] - sum(out["phase_s"].values()) - out["recover_s"]), 1)
    d = [b - a for a, b in chunk_spans]
    if d:
        out["render"] = {"chunks": len(d), "chunk_p50_s": round(statistics.median(d), 1), "chunk_max_s": round(max(d), 1), "peak_parallel": peak_parallel(chunk_spans)}
    d = [b - a for a, b in beat_spans]
    if d:
        out["beats"] = {"n": len(d), "beat_p50_s": round(statistics.median(d), 1), "beat_max_s": round(max(d), 1), "peak_parallel": peak_parallel(beat_spans)}
    return out


def execution_inputs(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    first = events[0].get("executionStartedEventDetails", {})
    try:
        return json.loads(first.get("input") or "{}")
    except ValueError:
        return {}


def plan_facts(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """n_beats from the plan step's output, and the timeline's chunk count and picture seconds. Counts only."""
    out: Dict[str, Any] = {}
    for e in events:
        if e["type"] != "TaskStateExited":
            continue
        name = e["stateExitedEventDetails"]["name"]
        if name not in ("V2Plan", "V2Timeline", "V2Finalize"):
            continue
        try:
            o = json.loads(e["stateExitedEventDetails"].get("output") or "{}")
        except ValueError:
            continue
        if name == "V2Plan" and isinstance(o.get("beat_ids"), list):
            out["n_beats"] = len(o["beat_ids"])
        if name == "V2Timeline":
            out["timeline_chunks"] = len(o.get("chunks") or [])
            out["timeline_s"] = _num(o.get("duration"))
            out["mark_fanout"] = bool(o.get("mark_fanout"))
        if name == "V2Finalize":
            out["final_s"] = _num(o.get("duration_s"))
    return out


def row_facts(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the video row says about the inputs (counts only; nothing that names the media or the person)."""
    out: Dict[str, Any] = {"row_found": row is not None, "media_known": False}
    if not row:
        return out
    for k in ("n_beats", "duration_s", "render_gbs", "cost_usd", "c_render", "c_stt", "c_vidup"):
        v = _num(row.get(k))
        if v is not None:
            out[k if k != "n_beats" else "row_beats"] = v
    out["_created_at"] = row.get("created_at")   # used in memory for pre_s, never written
    if row.get("planner"):
        out["planner"] = str(row["planner"])
    if row.get("resumes") or row.get("auto_recoveries") or row.get("retries"):
        out["resumed"] = True
    raw = row.get("request_json")
    if raw:
        try:
            q = json.loads(raw)
            o = q.get("options") or {}
            out["media_known"] = True
            media = o.get("media") or []
            vas = o.get("video_assets") or []
            durs = [_num(a.get("duration")) or 0.0 for a in vas if isinstance(a, dict)]
            out["n_media"] = len(media)
            out["n_clips"] = len(vas)
            out["clip_seconds"] = round(sum(durs), 1)
            out["n_photos"] = max(0, len(media) - len(vas))
            out["n_library"] = len(q.get("library_media") or [])
        except (ValueError, AttributeError, TypeError):
            pass
    return out


def anonymise(inp: Dict[str, Any], summ: Dict[str, Any], plan: Dict[str, Any], row: Dict[str, Any], started: datetime) -> Dict[str, Any]:
    wm = inp.get("watermark") if isinstance(inp.get("watermark"), dict) else {}
    out = {"day": started.strftime("%Y-%m-%d"), "minutes": _num(inp.get("target_minutes")), "resolution": str(inp.get("resolution") or "1080p"), "look": str(inp.get("look") or ""),
           "aspect": str(inp.get("aspect") or ""), "watermark": str(wm.get("mode") or "none"), "n_cast": len(inp.get("cast") or []), "n_extras": len(inp.get("extras") or [])}
    out.update(summ)
    out.update({k: v for k, v in plan.items() if v is not None})
    out.update(row)
    ca = out.pop("_created_at", None)
    try:   # seconds from "Create" (the row) to the start of the workflow: the launcher's own work before the state machine runs
        pre = started.timestamp() - datetime.fromisoformat(str(ca).replace("Z", "+00:00")).timestamp()
        if 0 <= pre < 3600:
            out["pre_s"] = round(pre, 1)
    except (TypeError, ValueError):
        pass
    return out


# ------------------------------------------------------------------------------------------------ AWS (read only)
def _clients(stage: str):
    import boto3
    from botocore.config import Config
    cfg = STAGES[stage]
    s = boto3.Session(profile_name=os.environ.get("AWS_PROFILE") or cfg["profile"], region_name=cfg["region"])
    c = Config(retries={"max_attempts": 8, "mode": "adaptive"})
    return s.client("stepfunctions", config=c), s.client("dynamodb", config=c)


def _all_events(sfn, arn: str) -> List[Dict[str, Any]]:
    ev, tok = [], None
    while True:
        r = sfn.get_execution_history(executionArn=arn, maxResults=1000, **({"nextToken": tok} if tok else {}))
        ev += r["events"]
        tok = r.get("nextToken")
        if not tok:
            return ev


def _videos_table(ddb) -> Optional[str]:
    for t in ddb.list_tables()["TableNames"]:
        if "VideosTable" in t:
            return t
    return None


def _scan(ddb, table: str) -> Dict[str, Dict[str, Any]]:
    from boto3.dynamodb.types import TypeDeserializer
    td = TypeDeserializer()
    proj = "video_id, created_at, n_beats, duration_s, render_gbs, cost_usd, c_render, c_stt, c_vidup, planner, resumes, auto_recoveries, retries, request_json"
    rows: Dict[str, Dict[str, Any]] = {}
    kw: Dict[str, Any] = {"TableName": table, "ProjectionExpression": proj}
    while True:
        r = ddb.scan(**kw)
        for it in r["Items"]:
            d = {k: td.deserialize(v) for k, v in it.items()}
            rows[str(d.get("video_id"))] = d
        if "LastEvaluatedKey" not in r:
            return rows
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def collect(stage: str, days: int, cache: Optional[str], statuses: Tuple[str, ...] = ("SUCCEEDED",)) -> List[Dict[str, Any]]:
    sfn, ddb = _clients(stage)
    arn = next(m["stateMachineArn"] for m in sfn.list_state_machines()["stateMachines"] if m["name"] == MACHINE)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    execs, tok = [], None
    while True:
        r = sfn.list_executions(stateMachineArn=arn, maxResults=1000, **({"nextToken": tok} if tok else {}))
        execs += r["executions"]
        tok = r.get("nextToken")
        if not tok:
            break
    execs = [e for e in execs if e["startDate"] >= since and e["status"] in statuses]
    table = _videos_table(ddb)
    rows = _scan(ddb, table) if table else {}
    if cache:
        os.makedirs(cache, exist_ok=True)
    out: List[Dict[str, Any]] = []
    for i, e in enumerate(sorted(execs, key=lambda x: x["startDate"])):
        key = hashlib.sha256(e["executionArn"].encode()).hexdigest()[:16]   # a local cache key only, never written to the output
        path = os.path.join(cache, key + ".json") if cache else None
        if path and os.path.exists(path):
            out.append(json.load(open(path)))
            continue
        ev = _all_events(sfn, e["executionArn"])
        inp = execution_inputs(ev)
        rec = anonymise(inp, summarise_history(ev), plan_facts(ev), row_facts(rows.get(str(inp.get("video_id")))), e["startDate"])
        rec["start_hour_utc"] = e["startDate"].hour
        if path:
            json.dump(rec, open(path, "w"))
        out.append(rec)
        if i % 25 == 0:
            print(f"  {i}/{len(execs)}", file=sys.stderr)
    return out


# ------------------------------------------------------------------------------------------------ the fit and the table
def _pct(xs: List[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(len(xs) - 1, int(k) + 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def ols(xs: List[float], ys: List[float]) -> Tuple[float, float]:
    """y = a + b x by least squares; (median, 0) for fewer than 3 points or no spread."""
    n = len(xs)
    if n < 3 or max(xs) - min(xs) < 1e-9:
        return (statistics.median(ys) if ys else 0.0, 0.0)
    mx, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return my - b * mx, b


def summary_table(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per (resolution, look, length bucket): count and the phase medians, to show where the data is thin."""
    def bucket(m: float) -> str:
        return "<=1" if m <= 1.0 else "2-3" if m <= 3.0 else "4-6" if m <= 6.0 else "7+"
    g: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r.get("minutes") is None:
            continue
        g[("4K" if r["resolution"] in ("2160p", "4k") else r["resolution"], r["look"] or "-", bucket(r["minutes"]))].append(r)
    out = []
    for (res, look, b), rs in sorted(g.items()):
        tot = [r["total_s"] for r in rs]
        row = {"resolution": res, "look": look, "minutes": b, "n": len(rs), "total_p50_s": round(_pct(tot, .5)), "total_p90_s": round(_pct(tot, .9))}
        for ph in PHASES:
            row[ph + "_p50_s"] = round(_pct([r["phase_s"][ph] for r in rs], .5))
        out.append(row)
    return out


def write_csv(rows: List[Dict[str, Any]], path: str) -> None:
    flat = []
    for r in rows:
        f = {k: v for k, v in r.items() if k not in ("phase_s", "render", "beats")}
        f.update({"s_" + k: v for k, v in r["phase_s"].items()})
        f.update({"render_" + k: v for k, v in (r.get("render") or {}).items()})
        f.update({"beats_" + k: v for k, v in (r.get("beats") or {}).items()})
        flat.append(f)
    cols = sorted({k for f in flat for k in f})
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(flat)


def apply_fit(fit: Dict[str, Any], eta_path: str) -> None:
    """Writes the fitted numbers into the KNOBS block of common/eta.py (the comments stay). The next test run proves the code equals the fit of the committed table."""
    import re
    k = fit["knobs"]
    s = open(eta_path).read()

    def lit(x: Any) -> str:
        return json.dumps(x).replace(": ", ": ")

    def put(start: str, text: str) -> None:
        nonlocal s
        m = re.search(r"^(    " + re.escape(start) + r".*?)(   # .*)?$", s, re.M)
        if not m:
            raise SystemExit("knob line not found: " + start)
        s = s.replace(m.group(0), "    " + text + (m.group(2) or ""))
    bo = ["1:other", "1:cartoon", "1:whiteboard", "4:other", "4:cartoon", "4:whiteboard"]
    lc = ["other", "cartoon", "whiteboard"]
    put('"plan_a"', f'"plan_a": {lit({x: k["plan_a"][x] for x in lc})}, "plan_b": {lit({x: k["plan_b"][x] for x in lc})},')
    put('"scenes_per_min"', f'"scenes_per_min": {k["scenes_per_min"]}, "scenes_fixed": {k["scenes_fixed"]}, "beats_a": {k["beats_a"]}, "beats_b": {k["beats_b"]},')
    put('"tl_s"', f'"tl_s": {k["tl_s"]}, "r0": {k["r0"]}, "r_k": {k["r_k"]}, "par": 32,')
    put('"cpm"', f'"cpm": {lit({b: k["cpm"][b] for b in bo})},')
    put('"chunk_s"', f'"chunk_s": {lit({b: k["chunk_s"][b] for b in bo})},')
    put('"mark_work"', f'"mark_work": 100.0, "mark_a": {k["mark_a"]}, "mark_b": {k["mark_b"]},')
    put('"f0"', f'"f0": {k["f0"]}, "f1": {k["f1"]},')
    put('"bands"', f'"bands": {lit({"understand": [0.7, 1.7], **{x: k["bands"][x] for x in ("plan", "scenes", "render", "finish")}})},')
    put('"total_bands"', f'"total_bands": {lit({x: k["total_bands"][x] for x in ("short", "mid", "long")})},')
    put('"total_adjust"', f'"total_adjust": {k["total_adjust"]},')
    put('"total_p80"', f'"total_p80": {lit({x: k["total_p80"][x] for x in ("short", "mid", "long")})},')
    put('"render_clip_x"', f'"render_clip_x": {k["render_clip_x"]}, "render_clip_items": 5,')
    put('"plan_media_b"', f'"plan_media_b": {k["plan_media_b"]}, "plan_media_items": 40, "media_extra": 1.0, "media_from_items": 20,')
    s = re.sub(r'"cut_s": [0-9.]+', f'"cut_s": {k["cut_s"]}', s, count=1)
    open(eta_path, "w").write(s)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--stage", default="qa", choices=sorted(STAGES))
    c.add_argument("--days", type=int, default=14)
    c.add_argument("--out", required=True)
    c.add_argument("--cache")
    f = sub.add_parser("fit")
    f.add_argument("runs")
    f.add_argument("--out")
    f.add_argument("--live", help="docs/fixtures/eta/live_runs.json: live checks known through their polls (they add to the own-media plan term)")
    f.add_argument("--apply", action="store_true", help="write the fitted knobs into backend/lambdas/common/eta.py")
    a = ap.parse_args(argv)
    if a.cmd == "collect":
        rows = collect(a.stage, a.days, a.cache)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump({"stage": a.stage, "collected": time.strftime("%Y-%m-%d", time.gmtime()), "days": a.days, "runs": rows}, open(a.out, "w"), indent=1, sort_keys=True)
        write_csv(rows, os.path.splitext(a.out)[0] + ".csv")
        print(f"{len(rows)} completed runs -> {a.out}")
        for r in summary_table(rows):
            print(r)
        return 0
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))
    from common import eta_fit   # the same fit the self-calibration uses
    data = json.load(open(a.runs))
    res = eta_fit.fit_all(data["runs"], json.load(open(a.live))["runs"] if a.live else None)
    print(json.dumps(res["errors"], indent=1))
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1, sort_keys=True)
    if a.apply:
        apply_fit(res, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas", "common", "eta.py"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
