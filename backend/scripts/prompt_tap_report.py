#!/usr/bin/env python3
"""Read a prompt-tap capture (common/prompt_tap.py, docs/PROMPT_TAP_2026-12-01.md) and say where the tokens, the money and the seconds went.

    python backend/scripts/prompt_tap_report.py --video <video_id> --out <dir>            # fetch the records of one video from S3 (AWS_PROFILE / ASSETS_BUCKET), then report
    python backend/scripts/prompt_tap_report.py --dir <dir with *.json records> --out <dir>
    python backend/scripts/prompt_tap_report.py --dir runA --diff runB --out <dir>        # what changed between two runs, call by call
    python backend/scripts/prompt_tap_report.py --video <video_id> --delete               # remove a capture from S3

Writes into --out: calls.csv (one row per call: tokens, cache, cost, seconds, sizes), sections.csv (tokens by part of each prompt), prompts/<seq>-<step>.txt (the exact text, for reading),
bloat.md (repeats, big parts, cache problems, output spent on thinking, cut-off answers) and, with --diff, diff.md. Token numbers of a PART are estimates: the call's real input tokens shared
out by characters (the API reports totals only). The capture may hold test content: keep --out outside the repository.
"""
import argparse
import collections
import csv
import difflib
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

CACHE_MIN_CHARS = 1800      # about 512 tokens: the smallest prefix Sonnet 5.5 and Haiku 5.5 cache
BIG_PART_SHARE = 0.25       # a part above this share of a prompt is listed
PARA_MIN_CHARS = 200        # a paragraph shorter than this is not counted as a repeat
CHARS_PER_OUT_TOKEN = 3.3   # to estimate how much of the output was the visible answer


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    out = []
    for b in content if isinstance(content, list) else []:
        if b.get("type") == "text":
            out.append(b.get("text") or "")
        elif b.get("type") == "image":
            out.append(f"[image {b.get('bytes')} bytes {b.get('sha')}]")
        elif b.get("type") == "tool_use":
            out.append(f"[tool_use {b.get('name')}] {b.get('input')}")
        elif b.get("type") == "tool_result":
            out.append("[tool_result] " + text_of(b.get("content")))
        elif b.get("type") in ("thinking", "redacted_thinking"):
            out.append("[thinking] " + (b.get("text") or ""))
    return "\n".join(out)


def load_dir(path: str) -> List[Dict[str, Any]]:
    recs = []
    for name in sorted(os.listdir(path)):
        if name.endswith(".json"):
            with open(os.path.join(path, name), encoding="utf-8") as fh:
                r = json.load(fh)
            if isinstance(r, dict) and r.get("call_id"):
                recs.append(r)
    return sorted(recs, key=lambda r: (r.get("ts") or 0, r.get("seq") or 0))


def _s3():
    import boto3
    return boto3.client("s3"), os.environ.get("ASSETS_BUCKET", "videomk.com")


def _keys(video_id: str) -> List[str]:
    s3, bucket = _s3()
    keys, kw = [], {"Bucket": bucket, "Prefix": f"generation/v2/{video_id}/prompt_tap/"}
    while True:
        r = s3.list_objects_v2(**kw)
        keys += [o["Key"] for o in r.get("Contents") or []]
        if not r.get("IsTruncated"):
            return keys
        kw["ContinuationToken"] = r["NextContinuationToken"]


def fetch(video_id: str, to: str) -> int:
    s3, bucket = _s3()
    os.makedirs(to, exist_ok=True)
    keys = _keys(video_id)
    for k in keys:
        s3.download_file(bucket, k, os.path.join(to, os.path.basename(k)))
    return len(keys)


def delete(video_id: str) -> int:
    s3, bucket = _s3()
    keys = _keys(video_id)
    for i in range(0, len(keys), 1000):
        s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": k} for k in keys[i:i + 1000]]})
    return len(keys)


# ---------------------------------------------------------------------------------------------- one call
def name_of(r: Dict[str, Any]) -> str:
    return r.get("step") or ("sys:" + hashlib.sha1((r.get("system_head") or "").encode()).hexdigest()[:6] + " " + re.sub(r"\s+", " ", r.get("system_head") or "")[:40])


def parts_of(r: Dict[str, Any]) -> List[Tuple[str, int, str]]:
    """[(part name, characters, kind)] of one request, in the order sent. kind: static (inside the cached prefix), dynamic, schema, history. The builder's own labels (`sections`) are used for
    the last message when they are there: their sizes are taken as given and what they do not cover is 'other'."""
    out: List[Tuple[str, int, str]] = []
    sizes = r.get("sizes") or {}
    if sizes.get("tools"):
        out.append(("tools", int(sizes["tools"]), "static"))
    for i, b in enumerate(r.get("system") or []):
        out.append((f"system[{i}]" + (" cached" if b.get("cache") else ""), len(b.get("text") or ""), "static" if b.get("cache") else "dynamic"))
    if sizes.get("schema"):
        out.append(("schema", int(sizes["schema"]), "schema"))
    if sizes.get("history"):
        out.append(("history (earlier turns)", int(sizes["history"]), "history"))
    last = int(sizes.get("last_message") or 0)
    sec = {k: int(v) for k, v in (r.get("sections") or {}).items() if k not in ("core", "menu", "look")}   # those three are the system prompt, already counted
    if sec and sum(sec.values()) <= last * 1.05:
        out += [(f"user.{k}", v, "dynamic") for k, v in sec.items()]
        if last - sum(sec.values()) > 0:
            out.append(("user.other", last - sum(sec.values()), "dynamic"))
    elif last:
        out.append(("user", last, "dynamic"))
    return out


def row_of(r: Dict[str, Any]) -> Dict[str, Any]:
    u, p, s = r.get("usage") or {}, r.get("params") or {}, r.get("sizes") or {}
    total_in = int(u.get("input", 0)) + int(u.get("cache_read", 0)) + int(u.get("cache_write", 0))
    answer_tokens = int(round(int(s.get("answer") or 0) / CHARS_PER_OUT_TOKEN))
    return {"seq": r.get("seq"), "phase": r.get("phase"), "call": name_of(r), "model": (r.get("model") or "").split(".")[-1], "effort": p.get("effort"), "thinking": p.get("thinking"),
            "structured": p.get("structured"), "max_tokens": p.get("max_tokens"), "tokens_in": int(u.get("input", 0)), "cache_read": int(u.get("cache_read", 0)), "cache_write": int(u.get("cache_write", 0)),
            "tokens_in_total": total_in, "tokens_out": int(u.get("output", 0)), "answer_tokens_est": answer_tokens, "hidden_out_est": max(0, int(u.get("output", 0)) - answer_tokens),
            "cost_usd": r.get("cost_usd", 0.0), "seconds": round((r.get("latency_ms") or 0) / 1000.0, 2), "images": s.get("images", 0), "image_bytes": s.get("image_bytes", 0),
            "chars_in": sum(n for _, n, _ in parts_of(r)), "stop_reason": r.get("stop_reason"), "error": r.get("error", "")}


def section_rows(r: Dict[str, Any]) -> List[Dict[str, Any]]:
    parts = parts_of(r)
    chars = sum(n for _, n, _ in parts) or 1
    u = r.get("usage") or {}
    total_in = int(u.get("input", 0)) + int(u.get("cache_read", 0)) + int(u.get("cache_write", 0))
    return [{"seq": r.get("seq"), "call": name_of(r), "part": name, "kind": kind, "chars": n, "share": round(n / chars, 4), "tokens_est": int(round(total_in * n / chars))} for name, n, kind in parts]


# ---------------------------------------------------------------------------------------------- the bloat report
def paragraphs(text: str) -> List[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if len(p.strip()) >= PARA_MIN_CHARS]


def sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(s.strip()) >= 60]


def bloat(recs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What a reader should look at first. Pure: -> {repeats_across_calls, repeats_inside, big_parts, cache, hidden_output, cut_off, uncached_static}."""
    seen: Dict[str, Dict[str, Any]] = {}
    inside, big, cache, hidden, cut, uncached = [], [], [], [], [], []
    system_seen: Dict[str, List[Any]] = collections.defaultdict(list)
    for r in recs:
        name = name_of(r)
        sys_text = "\n\n".join(b.get("text") or "" for b in r.get("system") or [])
        last = text_of((r.get("messages") or [{}])[-1].get("content")) if r.get("messages") else ""
        for where, text in (("system", sys_text), ("user", last)):
            for p in set(paragraphs(text)):
                h = hashlib.sha1(p.encode()).hexdigest()
                e = seen.setdefault(h, {"chars": len(p), "calls": [], "where": where, "head": re.sub(r"\s+", " ", p)[:70] if where == "system" else "(user text, not shown)"})
                e["calls"].append(r.get("seq"))
        counts = collections.Counter(sentences(sys_text + "\n" + last))
        dup = [(s, n) for s, n in counts.items() if n > 1]
        if dup:
            inside.append({"seq": r.get("seq"), "call": name, "sentences": len(dup), "chars": sum(len(s) * (n - 1) for s, n in dup)})
        for row in section_rows(r):
            if row["share"] >= BIG_PART_SHARE and row["chars"] >= 2000:
                big.append(row)
        u, sizes = r.get("usage") or {}, r.get("sizes") or {}
        key = hashlib.sha1((r.get("model", "") + sys_text[:20000]).encode()).hexdigest()
        system_seen[key].append(r)
        if not sizes.get("system_cached") and len(sys_text) >= CACHE_MIN_CHARS:
            uncached.append({"seq": r.get("seq"), "call": name, "system_chars": len(sys_text)})
        if int(u.get("cache_write", 0)) and not int(u.get("cache_read", 0)):
            cache.append({"seq": r.get("seq"), "call": name, "cache_write": int(u["cache_write"]), "note": "wrote a cache prefix and read none"})
        row = row_of(r)
        if row["tokens_out"] >= 300 and row["hidden_out_est"] > 0.5 * row["tokens_out"]:
            hidden.append({"seq": r.get("seq"), "call": name, "tokens_out": row["tokens_out"], "answer_tokens_est": row["answer_tokens_est"], "effort": row["effort"], "thinking": row["thinking"]})
        if r.get("stop_reason") == "max_tokens":
            cut.append({"seq": r.get("seq"), "call": name, "max_tokens": (r.get("params") or {}).get("max_tokens")})
    across = sorted(({"chars": e["chars"], "times": len(e["calls"]), "resent_chars": e["chars"] * (len(e["calls"]) - 1), "where": e["where"], "head": e["head"], "calls": e["calls"][:12]}
                     for e in seen.values() if len(e["calls"]) > 1), key=lambda e: -e["resent_chars"])
    same_system = [{"calls": [x.get("seq") for x in rs], "times": len(rs), "system_chars": sum(len(b.get("text") or "") for b in rs[0].get("system") or []),
                    "cache_read_total": sum(int((x.get("usage") or {}).get("cache_read", 0)) for x in rs)} for rs in system_seen.values() if len(rs) > 1]
    return {"repeats_across_calls": across[:40], "repeats_inside": inside, "big_parts": big, "cache_written_not_read": cache, "static_system_not_cached": uncached,
            "same_system_sent_again": sorted(same_system, key=lambda e: -e["system_chars"] * e["times"]), "hidden_output": hidden, "cut_off": cut}


def totals(recs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    rows = [row_of(r) for r in recs]
    t = {k: sum(float(r[k] or 0) for r in rows) for k in ("tokens_in", "cache_read", "cache_write", "tokens_out", "cost_usd", "seconds", "hidden_out_est")}
    t["calls"] = len(rows)
    if recs:
        t["wall_seconds"] = round(max((r.get("ts") or 0) for r in recs) - min((r.get("ts") or 0) - (r.get("latency_ms") or 0) / 1000.0 for r in recs), 1)
    return t


def bloat_md(recs: Sequence[Dict[str, Any]]) -> str:
    b, t = bloat(recs), totals(recs)
    lines = ["# Prompt tap: bloat report", "",
             f"{t['calls']} calls, {int(t['tokens_in'] + t['cache_read'] + t['cache_write'])} input tokens ({int(t['cache_read'])} read from cache, {int(t['cache_write'])} written), {int(t['tokens_out'])} output tokens "
             f"(about {int(t['hidden_out_est'])} of them not in the visible answer), USD {t['cost_usd']:.4f}, {t['seconds']:.0f} s inside model calls, {t.get('wall_seconds', 0)} s from the first call to the last.", ""]

    def table(title: str, rows: List[Dict[str, Any]], cols: Sequence[str]) -> None:
        lines.extend([f"## {title}", ""])
        if not rows:
            lines.extend(["None.", ""])
            return
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("|" + "---|" * len(cols))
        for r in rows:
            lines.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
        lines.append("")
    table("The same paragraph sent in several calls (largest first)", b["repeats_across_calls"], ("resent_chars", "chars", "times", "where", "head", "calls"))
    table("The same system prompt sent more than once (is the cache read?)", b["same_system_sent_again"], ("system_chars", "times", "cache_read_total", "calls"))
    table("A static system prompt big enough to cache, sent without a checkpoint", b["static_system_not_cached"], ("seq", "call", "system_chars"))
    table("A cache prefix written and none read in the same call", b["cache_written_not_read"], ("seq", "call", "cache_write", "note"))
    table("Parts above a quarter of their prompt", b["big_parts"], ("seq", "call", "part", "kind", "chars", "share", "tokens_est"))
    table("Sentences said twice inside one prompt", b["repeats_inside"], ("seq", "call", "sentences", "chars"))
    table("More than half of the output is not the visible answer (thinking)", b["hidden_output"], ("seq", "call", "tokens_out", "answer_tokens_est", "effort", "thinking"))
    table("Answers cut off at the output limit", b["cut_off"], ("seq", "call", "max_tokens"))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------- reading and comparing
def prompt_text(r: Dict[str, Any]) -> str:
    row = row_of(r)
    head = [f"call {row['seq']}  {row['call']}  phase {row['phase']}", f"model {r.get('model')}  effort {row['effort']}  thinking {row['thinking']}  max_tokens {row['max_tokens']}  structured {row['structured']}",
            f"tokens in {row['tokens_in']} + cache read {row['cache_read']} + cache write {row['cache_write']}, out {row['tokens_out']}; USD {row['cost_usd']}; {row['seconds']} s; stop {row['stop_reason']}", ""]
    for i, b in enumerate(r.get("system") or []):
        head += [f"===== SYSTEM block {i}{' (cache checkpoint after this block)' if b.get('cache') else ''}: {len(b.get('text') or '')} characters =====", b.get("text") or "", ""]
    if r.get("schema"):
        head += [f"===== OUTPUT SCHEMA: {len(json.dumps(r['schema']))} characters =====", json.dumps(r["schema"], ensure_ascii=False), ""]
    for i, m in enumerate(r.get("messages") or []):
        t = text_of(m.get("content"))
        head += [f"===== MESSAGE {i} ({m.get('role')}): {len(t)} characters =====", t, ""]
    a = text_of(r.get("answer"))
    head += [f"===== ANSWER: {len(a)} characters =====", a, ""]
    return "\n".join(head)


def diff_md(a: Sequence[Dict[str, Any]], b: Sequence[Dict[str, Any]], context: int = 1, max_lines: int = 80) -> str:
    """Two runs, call by call (matched by name, in order): the numbers side by side and the changed lines of the request text."""
    def by_name(recs: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        d: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
        for r in recs:
            d[name_of(r)].append(r)
        return d
    da, db = by_name(a), by_name(b)
    ta, tb = totals(a), totals(b)
    lines = ["# Prompt tap: two runs compared", "", "| | A | B | change |", "|---|---|---|---|"]
    for k in ("calls", "tokens_in", "cache_read", "cache_write", "tokens_out", "cost_usd", "seconds"):
        lines.append(f"| {k} | {ta[k]:.4g} | {tb[k]:.4g} | {tb[k] - ta[k]:+.4g} |")
    lines += ["", "| call | A in | B in | A out | B out | A USD | B USD |", "|---|---|---|---|---|---|---|"]
    for name in list(dict.fromkeys(list(da) + list(db))):
        ra, rb = [row_of(r) for r in da.get(name, [])], [row_of(r) for r in db.get(name, [])]
        f = lambda rows, k: round(sum(float(r[k] or 0) for r in rows), 4) if rows else "-"   # noqa: E731
        lines.append(f"| {name} x{len(ra)}/{len(rb)} | {f(ra, 'tokens_in_total')} | {f(rb, 'tokens_in_total')} | {f(ra, 'tokens_out')} | {f(rb, 'tokens_out')} | {f(ra, 'cost_usd')} | {f(rb, 'cost_usd')} |")
    lines.append("")
    for name in da:
        for i, ra in enumerate(da[name]):
            if name not in db or i >= len(db[name]):
                continue
            rb = db[name][i]
            req = lambda r: ("\n".join(x.get("text") or "" for x in r.get("system") or []) + "\n" + "\n".join(text_of(m.get("content")) for m in r.get("messages") or [])).splitlines()   # noqa: E731
            d = list(difflib.unified_diff(req(ra), req(rb), "A", "B", n=context, lineterm=""))
            if d:
                lines += [f"## {name} (call {i + 1})", "", "```diff"] + d[:max_lines] + (["... (more)"] if len(d) > max_lines else []) + ["```", ""]
    return "\n".join(lines)


def write_report(recs: Sequence[Dict[str, Any]], out: str) -> Dict[str, Any]:
    os.makedirs(os.path.join(out, "prompts"), exist_ok=True)
    rows = [row_of(r) for r in recs]
    cost = sum(float(r["cost_usd"] or 0) for r in rows) or 1.0
    for r in rows:
        r["cost_share"] = round(float(r["cost_usd"] or 0) / cost, 4)
    for name, data in (("calls.csv", rows), ("sections.csv", [x for r in recs for x in section_rows(r)])):
        with open(os.path.join(out, name), "w", newline="", encoding="utf-8") as fh:
            if data:
                w = csv.DictWriter(fh, fieldnames=list(data[0].keys()))
                w.writeheader()
                w.writerows(data)
    for r in recs:
        with open(os.path.join(out, "prompts", f"{int(r.get('seq') or 0):04d}-{re.sub(r'[^A-Za-z0-9._+-]', '_', name_of(r))[:60]}.txt"), "w", encoding="utf-8") as fh:
            fh.write(prompt_text(r))
    with open(os.path.join(out, "bloat.md"), "w", encoding="utf-8") as fh:
        fh.write(bloat_md(recs))
    return totals(recs)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--video")
    ap.add_argument("--dir")
    ap.add_argument("--diff", help="a second directory of records to compare with")
    ap.add_argument("--out")
    ap.add_argument("--delete", action="store_true", help="with --video: delete the capture from S3 and stop")
    a = ap.parse_args(argv)
    if a.delete:
        if not a.video:
            ap.error("--delete needs --video")
        print(f"deleted {delete(a.video)} records")
        return 0
    if not a.out or not (a.video or a.dir):
        ap.error("--out and one of --video / --dir are needed")
    src = a.dir or os.path.join(a.out, "records")
    if a.video:
        print(f"fetched {fetch(a.video, src)} records")
    recs = load_dir(src)
    t = write_report(recs, a.out)
    print(json.dumps(t))
    if a.diff:
        with open(os.path.join(a.out, "diff.md"), "w", encoding="utf-8") as fh:
            fh.write(diff_md(recs, load_dir(a.diff)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
