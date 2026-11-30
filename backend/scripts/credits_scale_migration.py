#!/usr/bin/env python3
"""Move a stage's credit LEDGER from one scale to another (default 1 -> 10), and back (R248, docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md section 5).

  AWS_PROFILE=qa python backend/scripts/credits_scale_migration.py                    # DRY RUN (the default): prints what would change, writes nothing
  AWS_PROFILE=qa python backend/scripts/credits_scale_migration.py --apply            # does it (prod asks you to type prod)
  AWS_PROFILE=qa python backend/scripts/credits_scale_migration.py --apply --reverse  # 10 -> 1 again (rounds UP for the person: a balance of 7 becomes 1; 0 stays 0)
  AWS_PROFILE=qa python backend/scripts/credits_scale_migration.py --check            # reads only: is the stage consistent (marker, knob credit_scale, bucket marks)?

NOT RUN by the build that wrote it. NEVER run it against an account or stage without reading the flip procedure in the doc: the order is deploy -> apps that read the quote -> (pause new videos, long videos off) -> THIS -> knobs.

What it moves (everything that holds a number of credits):
  wallet table   every bucket `B#...` (`remaining`, `granted`) and the informational credit counts of `REF#` (purchases), `PLAN#` (plan grants), `LVCHG#` / `LVREF#` rows; META rows hold no credits.
                 Each row gets `credit_scale = <to>` in the same conditional write that changes it (the write only happens while the row still holds the value that was read and is not already at <to>):
                 a half-done run resumes where it stopped and a second run changes nothing. The code stamps the same field on every bucket it creates while credit_scale is not 1, so the reverse is exact.
  videos table   the videos that are being made (status STARTED_PROCESSING, PLOT_CREATION, ASSETS_CREATION, not refunded): `charge` (what a failure refunds), `credits_charged`, `free_credits`, `credit_scale`.
                 Finished videos are history and are left alone: the admin console divides a row's credits by the row's own `credit_scale` (absent = 1).
  plans config   (SSM parameter /videomk/<stage>/plans/config) the ledger knobs are written EXPLICITLY at their effective value x factor: welcome_credits, free_daily_credits, free_weekly_credits,
                 free_daily_budget_credits, first_video_daily_budget; cost_per_credit_usd is divided; `credit_scale` is set LAST (the plan table in code, 30 / 120 / cap 240, follows it at read time,
                 and so do store product grants, which come from that table).
  clips config   with --clips-param: credits_per_month x factor, credit_cost_usd / factor (clips on demand's reserve; off by default).
It does NOT touch: `pricing_model` (v1 -> v2 is a separate knob), the free budget COUNTERS of the current UTC day (they are in the old unit until 00:00 UTC: run it just after midnight UTC, or accept one
odd day), long-video credits (lv charges 1 per 5 minutes in today's unit: turn the knobs lv_enabled_free/pro/max off first; the script refuses to --apply while any is on, unless --lv-ok), anything in the stores.
A marker item (user `__credits_scale__`, sk `state`) records from, to, state running|done and the time: it makes the run idempotent and --check readable.
Order inside one run: marker running -> wallet rows -> videos -> knobs (credit_scale last) -> marker done. Rows first means a person briefly has more credits than the old price needs, never less.
"""
import argparse
import json
import math
import os
import sys
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

MARKER_USER, MARKER_SK = "__credits_scale__", "state"
LEDGER_KNOBS = ("welcome_credits", "free_daily_credits", "free_weekly_credits", "free_daily_budget_credits", "first_video_daily_budget")
INFO_PREFIXES = ("REF#", "PLAN#", "LVCHG#", "LVREF#")
MAKING = ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION")


def convert(n: Any, frm: int, to: int) -> Tuple[int, bool]:
    """(the amount in the new scale, exact?). Growing is exact. Shrinking rounds UP (never takes a credit from a person)."""
    n = int(n)
    if to >= frm:
        return n * (to // frm), True
    f = frm // to
    return int(math.ceil(n / f)), n % f == 0


def _scale_cond(frm: int) -> str:
    """The row must still be in the source scale: its mark says so, and a row without a mark is in scale 1. Parenthesised so it can be joined with AND."""
    return "(attribute_not_exists(credit_scale) OR credit_scale = :frm)" if frm == 1 else "credit_scale = :frm"


def _marker(table) -> Optional[Dict[str, Any]]:
    return table.get_item(Key={"user_id": MARKER_USER, "sk": MARKER_SK}, ConsistentRead=True).get("Item")


def _scan(table, **kw) -> List[Dict[str, Any]]:
    items, key = [], None
    while True:
        res = table.scan(**kw, **({"ExclusiveStartKey": key} if key else {}))
        items += res["Items"]
        key = res.get("LastEvaluatedKey")
        if not key:
            return items


def _row_scale(item: Dict[str, Any], frm: int = 1) -> int:
    """The scale a row is in: its mark, else the scale the whole table was in before this run."""
    return int(item.get("credit_scale") or 1) if "credit_scale" in item else 1


def wallet_rows(table, frm: int, to: int, apply: bool) -> Dict[str, Any]:
    """Converts the wallet rows. -> {"buckets", "credits_before", "credits_after", "info_rows", "skipped", "inexact", "changed"}."""
    out = {"buckets": 0, "credits_before": 0, "credits_after": 0, "info_rows": 0, "skipped": 0, "inexact": 0, "changed": 0}
    for it in _scan(table):
        sk = str(it["sk"])
        if it["user_id"] == MARKER_USER or sk == "META":
            continue
        is_bucket = sk.startswith("B#")
        if not is_bucket and not sk.startswith(INFO_PREFIXES):
            continue
        if _row_scale(it, frm) != frm:   # already in the target scale (or never in the source one): idempotent
            out["skipped"] += 1
            continue
        sets, names, vals = ["credit_scale = :to"], {}, {":to": to, ":frm": frm}
        cond = _scale_cond(frm)
        if is_bucket:
            rem, ex1 = convert(it["remaining"], frm, to)
            gr, ex2 = convert(it.get("granted", it["remaining"]), frm, to)
            sets += ["remaining = :rem", "granted = :gr"]
            vals.update({":rem": rem, ":gr": gr, ":oldrem": int(it["remaining"])})
            cond = f"{cond} AND remaining = :oldrem"
            out["buckets"] += 1
            out["credits_before"] += int(it["remaining"])
            out["credits_after"] += rem
            out["inexact"] += 0 if (ex1 and ex2) else 1
        elif "credits" in it:
            c, ex = convert(it["credits"], frm, to)
            sets.append("credits = :c")
            vals[":c"] = c
            out["info_rows"] += 1
            out["inexact"] += 0 if ex else 1
        else:
            out["info_rows"] += 1
        if apply:
            try:
                table.update_item(Key={"user_id": it["user_id"], "sk": sk}, UpdateExpression="SET " + ", ".join(sets), ConditionExpression=cond, ExpressionAttributeValues=vals,
                                  **({"ExpressionAttributeNames": names} if names else {}))
                out["changed"] += 1
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise
                out["skipped"] += 1   # a purchase, a charge or another run changed it while we worked: leave it, the next --apply (or --check) shows it
    return out


def video_rows(table, frm: int, to: int, apply: bool) -> Dict[str, Any]:
    """The videos being made: what a failure would refund must be in the new unit too."""
    out = {"in_flight": 0, "changed": 0}
    for it in _scan(table, FilterExpression=Attr("status").is_in(list(MAKING)) & Attr("refunded").not_exists()):
        if _row_scale(it, frm) != frm:
            continue
        out["in_flight"] += 1
        if not apply:
            continue
        charge = json.loads(it.get("charge") or "[]")
        new_charge = [{**x, "n": convert(x["n"], frm, to)[0]} for x in charge]
        credits = convert(it.get("credits_charged") or 0, frm, to)[0]
        free = convert(it.get("free_credits") or 0, frm, to)[0]
        try:
            table.update_item(Key={"video_id": it["video_id"]}, UpdateExpression="SET charge = :ch, credits_charged = :c, free_credits = :f, credit_scale = :to",
                              ConditionExpression=_scale_cond(frm) + " AND attribute_not_exists(refunded) AND #s IN (:a, :b, :c3)",
                              ExpressionAttributeNames={"#s": "status"},
                              ExpressionAttributeValues={":ch": json.dumps(new_charge), ":c": credits, ":f": free, ":to": to, ":frm": frm, ":a": MAKING[0], ":b": MAKING[1], ":c3": MAKING[2]})
            out["changed"] += 1
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return out


def knob_changes(raw: Dict[str, Any], frm: int, to: int, plans_mod) -> Dict[str, Tuple[Any, Any]]:
    """{knob: (old effective value, new value)} for the plans config: the ledger knobs at effective value x factor, cost_per_credit_usd divided, credit_scale = to."""
    eff = plans_mod.clean_config(raw)
    out: Dict[str, Tuple[Any, Any]] = {}
    for k in LEDGER_KNOBS:
        out[k] = (eff[k], convert(eff[k], frm, to)[0])
    out["cost_per_credit_usd"] = (eff["cost_per_credit_usd"], round(float(eff["cost_per_credit_usd"]) * frm / to, 6))
    out["credit_scale"] = (int(eff["credit_scale"]), to)
    return out


def lv_is_on(raw: Dict[str, Any], plans_mod) -> List[str]:
    eff = plans_mod.clean_config(raw)
    return [k for k in ("lv_enabled_free", "lv_enabled_pro", "lv_enabled_max") if eff[k]]


def run(wallet_table, videos_table, ssm, plans_param: str, frm: int, to: int, apply: bool, *, lv_ok: bool = False, clips_param: Optional[str] = None, plans_mod=None, out=print) -> Dict[str, Any]:
    """The whole migration. Returns the report. `apply` False writes nothing at all."""
    if plans_mod is None:
        from common import plans as plans_mod
    report: Dict[str, Any] = {"from": frm, "to": to, "apply": apply}
    mark = _marker(wallet_table)
    if mark and int(mark.get("scale", 0)) == to and mark.get("state") == "done":
        out(f"Already at scale {to} (marker `done` at {mark.get('at')}): nothing to do.")
        report["noop"] = True
        return report
    if mark and mark.get("state") == "running" and (int(mark.get("from", 0)), int(mark.get("scale", 0))) != (frm, to):
        raise SystemExit(f"A run {mark.get('from')} -> {mark.get('scale')} did not finish: finish it (same --from/--to) or look at the marker first.")
    if mark and mark.get("state") == "done" and int(mark.get("scale", 0)) != frm:
        raise SystemExit(f"The marker says the ledger is at scale {mark.get('scale')}, not {frm}: pass --from {mark.get('scale')} (or --check).")
    try:
        raw = json.loads(ssm.get_parameter(Name=plans_param)["Parameter"]["Value"] or "{}")
    except ssm.exceptions.ParameterNotFound:
        raw = {}
    if int(plans_mod.clean_config(raw)["credit_scale"]) not in (frm, to):
        raise SystemExit(f"The knob credit_scale is {plans_mod.clean_config(raw)['credit_scale']}: expected {frm} (or {to} when resuming).")
    on = lv_is_on(raw, plans_mod)
    report["lv_on"] = on
    if on and apply and not lv_ok:
        raise SystemExit(f"Long-video credits are not scaled: set {', '.join(on)} to false first (scripts/plans_admin.py config set <knob> false), or pass --lv-ok if none can be running.")
    if apply:
        wallet_table.put_item(Item={"user_id": MARKER_USER, "sk": MARKER_SK, "state": "running", "from": frm, "scale": to, "at": int(time.time())})
    report["wallet"] = wallet_rows(wallet_table, frm, to, apply)
    report["videos"] = video_rows(videos_table, frm, to, apply) if videos_table is not None else {"in_flight": None}
    changes = knob_changes(raw, frm, to, plans_mod)
    report["knobs"] = {k: {"from": a, "to": b} for k, (a, b) in changes.items()}
    if apply:
        for k, (_, new) in changes.items():
            raw[k] = new   # credit_scale is last in the dict: set after the others
        ssm.put_parameter(Name=plans_param, Value=json.dumps(raw, sort_keys=True), Type="String", Overwrite=True)
        if clips_param:
            try:
                cr = json.loads(ssm.get_parameter(Name=clips_param)["Parameter"]["Value"] or "{}")
            except ssm.exceptions.ParameterNotFound:
                cr = {}
            from common import clip_config
            eff = clip_config.clean_config(cr)
            cr["credits_per_month"] = convert(eff["credits_per_month"], frm, to)[0]
            cr["credit_cost_usd"] = round(float(eff["credit_cost_usd"]) * frm / to, 6)
            ssm.put_parameter(Name=clips_param, Value=json.dumps(cr, sort_keys=True), Type="String", Overwrite=True)
            report["clips"] = {"credits_per_month": cr["credits_per_month"], "credit_cost_usd": cr["credit_cost_usd"]}
        wallet_table.put_item(Item={"user_id": MARKER_USER, "sk": MARKER_SK, "state": "done", "from": frm, "scale": to, "at": int(time.time()), "counts": json.dumps(report["wallet"])})
    verb = "APPLIED" if apply else "DRY RUN (nothing written; add --apply)"
    w = report["wallet"]
    out(f"{verb}: ledger {frm} -> {to}")
    out(f"  wallet buckets: {w['buckets']} ({w['credits_before']} -> {w['credits_after']} credits), info rows {w['info_rows']}, already done or changed meanwhile {w['skipped']}, rounded {w['inexact']}")
    out(f"  videos being made: {report['videos']['in_flight']}" + (f" (converted {report['videos']['changed']})" if apply else ""))
    for k, v in report["knobs"].items():
        out(f"  knob {k}: {v['from']} -> {v['to']}")
    if on:
        out(f"  WARNING long-video credits are ON ({', '.join(on)}) and are not scaled.")
    return report


def check(wallet_table, ssm, plans_param: str, plans_mod=None, out=print) -> Dict[str, Any]:
    """Reads only: marker, knob, and how many buckets are marked with which scale."""
    if plans_mod is None:
        from common import plans as plans_mod
    mark = _marker(wallet_table)
    try:
        raw = json.loads(ssm.get_parameter(Name=plans_param)["Parameter"]["Value"] or "{}")
    except ssm.exceptions.ParameterNotFound:
        raw = {}
    scale = int(plans_mod.clean_config(raw)["credit_scale"])
    counts: Dict[int, int] = {}
    for it in _scan(wallet_table):
        if str(it["sk"]).startswith("B#"):
            counts[_row_scale(it, 1)] = counts.get(_row_scale(it, 1), 0) + 1
    ok = (mark is None and scale == 1 and set(counts) <= {1}) or (mark is not None and mark.get("state") == "done" and int(mark["scale"]) == scale and set(counts) <= {scale})
    rep = {"marker": {k: str(v) for k, v in (mark or {}).items()}, "knob_credit_scale": scale, "buckets_by_scale": counts, "consistent": ok}
    out(json.dumps(rep, indent=2))
    return rep


# ----------------------------------------------------------------------------- the command line
def _tables(session, stage: str) -> Dict[str, str]:
    names = [t for page in session.client("dynamodb").get_paginator("list_tables").paginate() for t in page["TableNames"] if t.startswith(f"videomk-{stage}-")]
    out = {}
    for key, part in (("wallet", "WalletTable"), ("videos", "VideosTable")):
        got = [t for t in names if part in t]
        if len(got) != 1:
            sys.exit(f"expected one {part} for stage {stage}, found {got}")
        out[key] = got[0]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--reverse", action="store_true", help="10 -> 1 (swaps --from and --to)")
    ap.add_argument("--from", dest="frm", type=int, default=1)
    ap.add_argument("--to", type=int, default=10)
    ap.add_argument("--check", action="store_true", help="read only: marker, knob and bucket marks")
    ap.add_argument("--lv-ok", action="store_true", help="apply although long-video credits are on (only if no job can be running)")
    ap.add_argument("--clips-param", help="SSM parameter of the clips-on-demand config to scale too (credits_per_month, credit_cost_usd)")
    a = ap.parse_args()
    frm, to = (a.to, a.frm) if a.reverse else (a.frm, a.to)
    if frm < 1 or to < 1 or (max(frm, to) % min(frm, to)) != 0 or frm == to:
        sys.exit("--from and --to must differ and one must be a multiple of the other (1 and 10)")
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "stages.json")))[a.stage]
    if a.apply and a.stage == "prod" and input("This changes PRODUCTION credits. Type 'prod': ") != "prod":
        sys.exit("cancelled")
    session = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    boto3.setup_default_session(profile_name=cfg["profile"], region_name=cfg["region"])
    t = _tables(session, a.stage)
    ddb = session.resource("dynamodb")
    param = f"/videomk/{a.stage}/plans/config"
    os.environ["PLANS_REQUIRE_DEVICE_PROOF_DEFAULT"] = "1" if a.stage == "prod" else "0"
    if a.check:
        check(ddb.Table(t["wallet"]), session.client("ssm"), param)
        return
    run(ddb.Table(t["wallet"]), ddb.Table(t["videos"]), session.client("ssm"), param, frm, to, a.apply, lv_ok=a.lv_ok, clips_param=a.clips_param)


if __name__ == "__main__":
    main()
