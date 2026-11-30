#!/usr/bin/env python3
"""R284: prints PerfProbe reports (upload-load-out/<label>.json) side by side. Usage: upload-load-show.py <out dir> <label> [<label> ...]"""
import json, sys, os

out = sys.argv[1]
labels = sys.argv[2:]
reps = [(l, json.load(open(os.path.join(out, l + ".json")))) for l in labels]


def g(r, *path, default=None):
    for p in path:
        if isinstance(r, dict) and p in r:
            r = r[p]
        else:
            return default
    return r


def res(r):
    rs = r.get("resources", [])
    if not rs:
        return {}
    java = [x["java_mb"] for x in rs]
    cpu = [x["cpu_pct_of_one_core"] for x in rs[2:]] or [0]
    last = rs[-1]
    return {"java_mb_min": min(java), "java_mb_max": max(java), "java_mb_end": java[-1], "native_mb_end": last.get("native_mb", 0), "gc": last.get("gc", 0), "gc_blocking": last.get("gc_blocking", 0),
            "cpu_avg": sum(cpu) / len(cpu), "cpu_max": max(cpu), "threads": last.get("threads", 0)}


rows = [
    ("seconds measured", lambda r: g(r, "seconds"), "{:.0f}"),
    ("frames drawn", lambda r: g(r, "frames", "count"), "{:.0f}"),
    ("frame p50 ms", lambda r: g(r, "frames", "p50_ms"), "{:.1f}"),
    ("frame p90 ms", lambda r: g(r, "frames", "p90_ms"), "{:.1f}"),
    ("frame p99 ms", lambda r: g(r, "frames", "p99_ms"), "{:.1f}"),
    ("frame max ms", lambda r: g(r, "frames", "max_ms"), "{:.1f}"),
    ("share of frames over 32 ms (janky)", lambda r: 100 * g(r, "frames", "share_over_32ms", default=0), "{:.2f} %"),
    ("frozen frames over 700 ms", lambda r: g(r, "frames", "frozen_over_700ms"), "{:.0f}"),
    ("longest main-thread stall ms", lambda r: g(r, "stalls", "longest_ms"), "{:.0f}"),
    ("stalls over 100 ms", lambda r: g(r, "stalls", "over_100ms"), "{:.0f}"),
    ("stalls over 200 ms", lambda r: g(r, "stalls", "over_200ms"), "{:.0f}"),
    ("stalls over 500 ms", lambda r: g(r, "stalls", "over_500ms"), "{:.0f}"),
    ("main thread busy share", lambda r: 100 * g(r, "main_thread", "busy_share", default=0), "{:.1f} %"),
    ("StrictMode violations on main", lambda r: g(r, "strict_mode", "violations"), "{:.0f}"),
    ("Java heap MB min / max / end", lambda r: "{:.0f} / {:.0f} / {:.0f}".format(res(r).get("java_mb_min", 0), res(r).get("java_mb_max", 0), res(r).get("java_mb_end", 0)), "{}"),
    ("native heap MB end", lambda r: res(r).get("native_mb_end"), "{:.0f}"),
    ("GCs / blocking GCs", lambda r: "{} / {}".format(res(r).get("gc"), res(r).get("gc_blocking")), "{}"),
    ("CPU avg / max (% of one core)", lambda r: "{:.0f} / {:.0f}".format(res(r).get("cpu_avg", 0), res(r).get("cpu_max", 0)), "{}"),
    ("tab switch ms (median / max)", lambda r: (lambda a: "{:.0f} / {:.0f}".format(sorted(a)[len(a) // 2], max(a)) if a else "n/a")(g(r, "extra", "tab_switch_ms", default=[])), "{}"),
]
w = 38
print(" " * w + "".join("{:>26}".format(l[:25]) for l, _ in reps))
for name, f, fmt in rows:
    cells = []
    for _, r in reps:
        v = f(r)
        cells.append("n/a" if v is None else fmt.format(v))
    print("{:<{w}}".format(name, w=w) + "".join("{:>26}".format(c) for c in cells))
print()
for l, r in reps:
    print("== " + l)
    print("counters:", json.dumps(g(r, "counters", default={})))
    print("queue stats:", json.dumps(g(r, "extra", "queue_stats", default={})), " phases:", json.dumps(g(r, "extra", "raw_phases", default={})), " server calls:", json.dumps(g(r, "extra", "server_calls", default={})))
    print("main thread by category:", "; ".join("{} {}".format(x["what"], x["n"]) for x in g(r, "main_thread", "busy_by_category", default=[])[:6]))
    print("main thread by our code:")
    for x in [x for x in g(r, "main_thread", "busy_by_our_code", default=[]) if not x["what"].startswith("framework")][:8]:
        print("   {:>5}  {}".format(x["n"], x["what"]))
    st = g(r, "stalls", "stacks_of_stalls", default=[])
    if st:
        print("where the main thread was during stalls over 150 ms:")
        for x in st[:6]:
            print("   {:>5}  {}".format(x["n"], x["what"]))
    sm = g(r, "strict_mode", "top", default=[])
    if sm:
        print("StrictMode:")
        for x in sm[:6]:
            print("   {:>5}  {}".format(x["n"], x["what"]))
