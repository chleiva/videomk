#!/usr/bin/env python3
"""R322: what every paid thing costs against what it is charged, measured on a stage's own tables. READ-ONLY.

  python scripts/cost_audit_r322.py [--profile qa] [--region eu-west-1] [--net 0.354] [--cache DIR] [--render-factor 0.65 --render-before 2026-12-01] [--overhead 0.04]

Scans (DynamoDB Scan/list only, nothing is written): the videos table, the long-video jobs, the digest jobs, the usage table (clip analyses, dictation) and the media table (upload analysis).
Prints AGGREGATES only: numbers, looks, buckets. Never a title, a prompt, an email, a user id or a video id. No model, speech, Transcribe or render call; no Cost Explorer call.

The yardstick (owner, 1 Dec 2026): credits x net value of a credit >= 2 x the real cost, at the P90 of the measured cost, retries and repairs included.
`--net` is what ONE credit nets after the store fee on the worst channel (the knob net_credit_value_usd, 0.354 = Max yearly at a 15 % fee).
`--render-factor F --render-before DAY` multiplies the render of rows made before DAY by F: the render functions moved to arm64 on 30 Nov 2026 (R295, measured 30 to 42 % cheaper), so older rows overstate
today's render. `--overhead USD` adds a fixed amount per video for what no row carries (plan, beat, audio and timeline compute, chunk re-runs, tables, state transitions).
The last column of each table is the credits per started minute that would give 2x at the P90 (`need cr/min`).
`--cache DIR` keeps the scans as pickles in DIR (a scratch folder, never the repo) so a second run costs no read.
"""
import argparse
import collections
import json
import math
import os
import pickle
import re
import sys

RETRY = re.compile(r"(\.retry|\+retry|^s1r|^s2r|\.fix\d*)")   # the stages that only exist because a first answer was not good enough (engine/v3: stages.py, whiteboard.py, checkpoint.py)
TARGET = 2.0


def f(r, k):
    try:
        return float(r.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def pct(xs, p):
    """Nearest-rank percentile (no interpolation: with a small n the P90 is a real video, usually the worst or second worst)."""
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, math.ceil(p / 100.0 * len(xs)) - 1))] if xs else float("nan")


def scan(session, name, cache):
    path = os.path.join(cache, re.sub(r"[^A-Za-z0-9]", "_", name) + ".pkl") if cache else None
    if path and os.path.exists(path):
        return pickle.load(open(path, "rb"))
    t, items, kw = session.resource("dynamodb").Table(name), [], {}
    while True:
        r = t.scan(**kw)
        items += r["Items"]
        if "LastEvaluatedKey" not in r:
            break
        kw = {"ExclusiveStartKey": r["LastEvaluatedKey"]}
    if path:
        pickle.dump(items, open(path, "wb"))
    return items


def facts(r):
    """The numbers of one video row (nothing personal is kept)."""
    opts = {}
    try:
        opts = (json.loads(r.get("request_json") or "{}") or {}).get("options") or {}
    except (TypeError, ValueError):
        pass
    look = r.get("look")
    applied = (look.get("applied") if isinstance(look, dict) else None) or None
    recipe = (look.get("recipe") if isinstance(look, dict) else None) or ""
    tm = opts.get("target_minutes")
    asked = float(tm) if isinstance(tm, (int, float)) and not isinstance(tm, bool) and tm > 0 else (f(r, "auto_minutes_resolved") or (f(r, "duration_s") / 60.0) or 1.0)
    started = max(1, min(12, math.ceil(round(asked, 6))))
    res = r.get("resolution") or "1080p"
    own = bool(r.get("own_media_only") or opts.get("own_media_only"))
    media = f(r, "c_photos") > 0 or f(r, "c_vidup") > 0 or f(r, "n_attach") > 0 or bool(opts.get("media") or opts.get("video_assets"))
    if f(r, "c_deck") > 0:
        seg = "deck"
    elif applied == "cartoon":
        seg = "cartoon: presenter" if recipe.startswith("presenter") else "cartoon: conversation"
    elif applied == "whiteboard":
        seg = "whiteboard"
    elif applied == "real":
        seg = "real: own media only" if own else ("real + own media" if media else "real (stock footage)")
    else:
        seg = "look not recorded" + (" + own media" if media else "")
    stages = {}
    try:
        stages = json.loads(r.get("v3_stages") or "{}")
    except (TypeError, ValueError):
        pass
    retry = sum(float(v[1]) for k, v in stages.items() if RETRY.search(k))
    board = sum(float(v[1]) for k, v in stages.items() if "board" in k and not RETRY.search(k))
    scale = max(1.0, f(r, "credit_scale") or 1.0)
    rule = started * (3 if res == "2160p" else 1)   # pricing v1, the live rule: 1 credit per started minute, x3 at 4K
    return {"status": r.get("status"), "day": (r.get("created_at") or "")[:10], "seg": seg, "applied": applied or "?", "started": started, "asked": asked, "dur": f(r, "duration_s"), "res": res,
            "aspect": r.get("aspect") or "?", "credits": f(r, "credits_charged") / scale, "free": f(r, "free_credits") / scale, "rule": rule, "cost": f(r, "cost_usd"), "render": f(r, "c_render"),
            "has_render": "c_render" in r, "script": f(r, "c_script"), "speech": f(r, "c_speech"), "research": f(r, "c_research"), "photos": f(r, "c_photos"), "stock": f(r, "c_stock"), "stt": f(r, "c_stt"),
            "vidup": f(r, "c_vidup"), "digest": f(r, "c_digest"), "edits": sum(f(r, k) for k in r if re.fullmatch(r"cost_r\d+", k)), "retry": retry, "board": board, "has_stages": bool(stages),
            "refunded": bool(r.get("refunded")), "plan": r.get("plan") or "?", "planner": r.get("planner") or "?", "alert": "cost_alert" in r, "unprofitable": "unprofitable" in r,
            "resumes": f(r, "resumes") + f(r, "retries"), "n_attach": f(r, "n_attach"), "selftest": str(r.get("user_id") or "").startswith("qa-selft")}


def bucket(m):
    return "1 min" if m <= 1 else "2-3 min" if m <= 3 else "4-6 min" if m <= 6 else "7-12 min"


def table(title, groups, net):
    print(f"\n### {title}\n")
    print("| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for key in sorted(groups):
        v = groups[key]
        cpm = [x["total"] / x["started"] for x in v]
        rpm = sum(x["rule"] for x in v) * net / sum(x["started"] for x in v)
        p50, p90 = pct(cpm, 50), pct(cpm, 90)
        tot = sum(x["total"] for x in v) or 1e-9
        st = [x for x in v if x["has_stages"]]
        retry = (f"{100 * sum(x['retry'] for x in st) / (sum(x['total'] for x in st) or 1e-9):.0f} % (n {len(st)})") if st else "n/a"
        r50, r90 = rpm / p50 if p50 else float("inf"), rpm / p90 if p90 else float("inf")
        flag = "BELOW 1.0" if r90 < 1 else "below 2.0" if r90 < TARGET else "ok"
        flag += " (n small)" if len(v) < 8 else ""
        print(f"| {' / '.join(key)} | {len(v)} | {p50:.3f} | {p90:.3f} | {max(cpm):.3f} | {rpm:.3f} | {r50:.2f} | {r90:.2f} | {retry} | {100 * sum(x['render'] for x in v) / tot:.0f} % | {flag} | {TARGET * p90 / net:.1f} |")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="qa")
    ap.add_argument("--region", default="eu-west-1")
    ap.add_argument("--net", type=float, default=0.354)
    ap.add_argument("--cache", default="")
    ap.add_argument("--render-factor", type=float, default=1.0)
    ap.add_argument("--render-before", default="")
    ap.add_argument("--overhead", type=float, default=0.0)
    a = ap.parse_args()
    import boto3
    s = boto3.Session(profile_name=a.profile, region_name=a.region)
    names = s.client("dynamodb").list_tables()["TableNames"]

    def find(part):
        return next((t for t in names if part in t and f"-{a.profile}-" in t), None)
    rows = [facts(r) for r in scan(s, find("VideosTable"), a.cache)]
    rows = [r for r in rows if r["status"] and not r["selftest"]]
    for r in rows:
        if a.render_before and r["day"] < a.render_before:
            r["render"] *= a.render_factor
        r["total"] = r["cost"] + r["render"] + (a.overhead if r["status"] == "COMPLETE" else 0.0)
    if a.render_factor != 1.0 or a.overhead:
        print(f"SENSITIVITY RUN: render x {a.render_factor} for rows before {a.render_before or 'n/a'}; + USD {a.overhead} per complete video for untracked work")
    done = [r for r in rows if r["status"] == "COMPLETE"]
    full = [r for r in done if r["has_render"]]   # the all-in sample: the render is on the row only since 28 Nov 2026 (R199)
    print(f"## Videos table: {len(rows)} rows with a status; {len(done)} complete; {len(full)} complete WITH the render cost on the row (the all-in sample); net credit value used: {a.net}")
    print(f"days of the all-in sample: {min(r['day'] for r in full)} to {max(r['day'] for r in full)}; plans on the rows: {dict(collections.Counter(r['plan'] for r in full))}")
    print(f"tracked money, all rows: cost_usd {sum(r['cost'] for r in rows):.2f} + c_render {sum(r['render'] for r in rows):.2f}; the all-in sample: {sum(r['total'] for r in full):.2f}")
    parts = ("script", "speech", "research", "photos", "stock", "stt", "vidup", "digest", "render")
    tot = sum(r["total"] for r in full)
    print("all-in sample by part: " + ", ".join(f"{p} {sum(r[p] for r in full):.2f} ({100 * sum(r[p] for r in full) / tot:.0f} %)" for p in parts))
    st = [r for r in full if r["has_stages"]]
    if st:
        t2 = sum(r["total"] for r in st)
        print(f"rows with planner stage costs: {len(st)}; retry+repair stages {sum(r['retry'] for r in st):.2f} = {100 * sum(r['retry'] for r in st) / t2:.1f} % of their all-in cost, "
              f"{100 * sum(r['retry'] for r in st) / (sum(r['script'] for r in st) or 1e-9):.1f} % of their script cost; board stages (first pass) {sum(r['board'] for r in st):.2f}")
        sh = sorted(r["retry"] / r["total"] for r in st if r["total"] > 0)
        print(f"retry+repair share of a video's all-in cost: P50 {100 * pct(sh, 50):.0f} %, P90 {100 * pct(sh, 90):.0f} %, max {100 * sh[-1]:.0f} %")

    g = collections.defaultdict(list)
    for r in full:
        g[(r["seg"], bucket(r["started"]), r["res"])].append(r)
    table("(a) look x length x resolution, all-in (cost_usd + c_render) per STARTED minute; revenue = rule credits (1 per started minute, x3 at 4K) x net", g, a.net)
    for title, keyf in (("by look", lambda r: (r["seg"],)), ("by length", lambda r: (bucket(r["started"]),)), ("by resolution", lambda r: (r["res"],)), ("by look x resolution", lambda r: (r["seg"], r["res"])),
                        ("by applied look (whiteboard / cartoon / real / not recorded) x resolution", lambda r: (r["applied"], r["res"])), ("by aspect (1080p only)", lambda r: (r["aspect"],) if r["res"] == "1080p" else None),
                        ("everything", lambda r: ("all",))):
        g = collections.defaultdict(list)
        for r in full:
            k = keyf(r)
            if k:
                g[k].append(r)
        table(title, g, a.net)

    # ---- the older rows: no render on the row, so only the tracked part (models, speech, analysis)
    old = [r for r in done if not r["has_render"] and r["cost"] > 0]
    print(f"\n### Older complete rows without the render ({len(old)}): tracked part only, per started minute\n")
    print("| look | n | cost_usd/min P50 | P90 | max |\n|---|---|---|---|---|")
    g = collections.defaultdict(list)
    for r in old:
        g[r["seg"]].append(r["cost"] / r["started"])
    for k in sorted(g):
        print(f"| {k} | {len(g[k])} | {pct(g[k], 50):.3f} | {pct(g[k], 90):.3f} | {max(g[k]):.3f} |")

    # ---- per-video ratio distribution, credits really charged against the rule
    ratios = sorted((r["rule"] * a.net) / r["total"] for r in full if r["total"] > 0)
    print(f"\n### Per-video ratio (rule revenue / all-in cost), {len(ratios)} videos: P10 {pct(ratios, 10):.2f}, P50 {pct(ratios, 50):.2f}, P90 {pct(ratios, 90):.2f}; "
          f"under 1.0: {sum(1 for x in ratios if x < 1)}, under 2.0: {sum(1 for x in ratios if x < 2)}")
    diff = [r for r in full if r["credits"] and abs(r["credits"] - r["rule"]) > 1e-6]
    print(f"rows where the credits charged differ from the rule (test accounts, edits of options, older rules): {len(diff)} of {len(full)}")
    print(f"rows flagged by the live alarm: cost_alert {sum(1 for r in rows if r['alert'])}, unprofitable {sum(1 for r in rows if r['unprofitable'])}")

    # ---- failures and refunds: we paid, they did not
    bad = [r for r in rows if r["status"] != "COMPLETE" or r["refunded"]]
    print(f"\n### Failed, rejected or refunded rows: {len(bad)} of {len(rows)}")
    print("| status | refunded | n | credits returned | cost we kept (cost_usd + c_render) |\n|---|---|---|---|---|")
    g = collections.defaultdict(list)
    for r in bad:
        g[(r["status"], r["refunded"])].append(r)
    for k in sorted(g, key=str):
        print(f"| {k[0]} | {k[1]} | {len(g[k])} | {sum(r['credits'] for r in g[k]):.0f} | {sum(r['total'] for r in g[k]):.2f} |")
    res = [r for r in rows if r["resumes"] > 0]
    print(f"rows that were resumed or retried by the person: {len(res)} (their all-in cost {sum(r['total'] for r in res):.2f})")
    ed = [r for r in rows if r["edits"] > 0]
    print(f"rows with edit revisions (cost_r<n>, tracked model/speech cost of edits; the re-render adds to c_render): {len(ed)}, edit cost total {sum(r['edits'] for r in ed):.3f}, max {max([r['edits'] for r in ed] or [0]):.3f}")

    # ---- long-video jobs and digests
    for label, part in (("long-video jobs (lv)", "-lv-jobs"), ("digest jobs (lvd)", "-lvd-jobs")):
        name = next((t for t in names if t.endswith(part) and f"-{a.profile}-" in t), None)
        if not name:
            continue
        jobs = [j for j in scan(s, name, a.cache) if "state" in j]
        print(f"\n### {label}: {len(jobs)} jobs; states {dict(collections.Counter(str(j.get('state')) for j in jobs))}")
        print("| state | n | source min | credits | refunded | bedrock | transcribe | compute | USD per source min P50 / P90 |\n|---|---|---|---|---|---|---|---|---|")
        g = collections.defaultdict(list)
        for j in jobs:
            g[str(j.get("state"))].append(j)
        for k in sorted(g):
            v = g[k]

            def usd(j):
                return (f(j, "usd_bedrock_micros") + f(j, "usd_transcribe_micros") + f(j, "usd_compute_micros")) / 1e6

            def mins(j):
                d = f(j, "duration_s")
                if not d and isinstance(j.get("videos"), list):
                    d = 60.0 * sum(f(x, "minutes") for x in j["videos"] if isinstance(x, dict))
                if not d:
                    vids = j.get("videos")
                    try:
                        vids = json.loads(vids) if isinstance(vids, str) else vids
                        d = sum(float((x or {}).get("duration_s") or (x or {}).get("duration") or 0) for x in (vids or []) if isinstance(x, dict))
                    except (TypeError, ValueError):
                        d = 0
                return d / 60.0
            per = [usd(j) / mins(j) for j in v if mins(j) > 0]
            print(f"| {k} | {len(v)} | {sum(mins(j) for j in v):.0f} | {sum(f(j, 'credits') for j in v):.0f} | {sum(f(j, 'credits_refunded') for j in v):.0f} | {sum(f(j, 'usd_bedrock_micros') for j in v) / 1e6:.3f} | "
                  f"{sum(f(j, 'usd_transcribe_micros') for j in v) / 1e6:.3f} | {sum(f(j, 'usd_compute_micros') for j in v) / 1e6:.3f} | {pct(per, 50):.4f} / {pct(per, 90):.4f} (n {len(per)}) |")

    # ---- clip analyses and dictation (usage table), upload analysis (media table)
    name = find("UsageTable")
    if name:
        u = scan(s, name, a.cache)
        clips = [x for x in u if "c_vidup" in x]
        c = [f(x, "c_vidup") for x in clips]
        charged = sum(f(x, "c_vidup") for x in clips if x.get("charged_to"))
        print(f"\n### Clip analyses (usage table): {len(clips)}; cost total {sum(c):.2f}, per clip P50 {pct(c, 50):.4f}, P90 {pct(c, 90):.4f}, max {max(c or [0]):.4f}; "
              f"attributed to a video (`charged_to`): {charged:.2f}; never attributed to any video: {sum(c) - charged:.2f}")
        dic = [x for x in u if "seconds" in x and "cost_usd" in x]
        if dic:
            print(f"### Dictation rows: {len(dic)}; seconds {sum(f(x, 'seconds') for x in dic):.0f}; cost {sum(f(x, 'cost_usd') for x in dic):.3f}")
    name = find("MediaTable")
    if name:
        m = [x for x in scan(s, name, a.cache) if "c_up" in x]
        c = [f(x, "c_up") for x in m]
        if c:
            print(f"### My media videos with an analysis cost (`c_up`): {len(c)}; total {sum(c):.2f}, per video P50 {pct(c, 50):.4f}, P90 {pct(c, 90):.4f}, max {max(c):.4f} (charged to nobody: adding to My media is free)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
