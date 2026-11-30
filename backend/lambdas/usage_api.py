"""GET /users/{user_id}/usage/{activity | receipt/{id} | summary} : the person's credit usage (R262, docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md).

ONE API Gateway resource (`usage/{proxy+}`), served by the wallet function (see wallet_api.handler); the sub-path is `pathParameters.proxy`. Owner only: the path user must be the token's `sub` (403 otherwise), and every read
is a Query/GetItem in the CALLER's own partition of the wallet table, so another person's rows cannot be reached whatever id or cursor is sent. `Cache-Control: no-store`.
DARK: answers 404 `usage_unavailable` until the knob `usage_api_on` is true.

  activity?limit=25&cursor=&kind=all|videos|edits|summaries|returned|added|ended   newest first, one row per video (what came back is on the row), HMAC-signed cursor
  receipt/{movement id | video id}                                                   the lines stored when the credits were taken, committed / charged / returned and why, where the credits came from
  summary?period=YYYY-MM | YYYY-MM-DD..YYYY-MM-DD &granularity=day|week             totals, by category, a series, what is left and what ends next (from day counters: at most 31 reads a month)

Credits are shown in the CURRENT ledger scale: a row written at scale 1 is multiplied on read after the x10 flip (`stored_scale` says what it was), so history stays readable and never rewritten. No cost, margin or
`c_*` field is ever read or returned. The title is joined from the video row at read time (not copied into the ledger): a deleted video shows `title: null, video_deleted: true`.
"""
import hashlib
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import boto3
from boto3.dynamodb.conditions import Key

from common import i18n, ledger, plans, wallet
from common.http import json_response
from common.identity import extract_cognito_sub

logger = logging.getLogger()

MAX_LIMIT = 50
MAX_PERIOD_DAYS = 400
CATEGORY_ORDER = ("video", "sources", "items", "edit", "summary")
_ID = re.compile(r"^[A-Za-z0-9_.#-]{1,140}$")
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HEADERS = {"Cache-Control": "no-store"}


def enabled() -> bool:
    return bool(plans.config().get("usage_api_on"))


def _ratio(stored: Any, cur: int) -> float:
    return cur / float(max(1, int(stored or 1)))


def _norm(n: Any, stored: Any, cur: int) -> int:
    """`n` credits written at ledger scale `stored`, in scale `cur` (exact when the scale went up; rounded to the nearest credit if it ever goes down)."""
    return int(round(float(n or 0) * _ratio(stored, cur)))


def _normf(x: Any, stored: Any, cur: int) -> float:
    return round(float(x or 0) * _ratio(stored, cur), 4)


def _iso(epoch: Any) -> str:
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _videos_table():
    return boto3.resource("dynamodb").Table(os.environ["VIDEOS_TABLE"])


def video_facts(user: str, video_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """{video_id: {title, status}} of the person's own videos that still exist (one BatchGetItem per 100). The row's owner is checked again: an id that is not theirs reads as deleted."""
    from common import recovery
    ids = sorted({v for v in video_ids if v})
    out: Dict[str, Dict[str, Any]] = {}
    if not ids or not os.environ.get("VIDEOS_TABLE"):
        return out
    name = os.environ["VIDEOS_TABLE"]
    client = boto3.resource("dynamodb")
    for i in range(0, len(ids), 100):
        keys = [{"video_id": v} for v in ids[i:i + 100]]
        res = client.batch_get_item(RequestItems={name: {"Keys": keys, "ProjectionExpression": "video_id, user_id, #s, title, prompt_preview, prompt, cancel_detail", "ExpressionAttributeNames": {"#s": "status"}}})
        got = list(res.get("Responses", {}).get(name, []))
        pending = res.get("UnprocessedKeys") or {}
        for _ in range(2):
            if not pending:
                break
            more = client.batch_get_item(RequestItems=pending)
            got += list(more.get("Responses", {}).get(name, []))
            pending = more.get("UnprocessedKeys") or {}
        for it in got:
            if str(it.get("user_id") or "") == user:
                out[str(it["video_id"])] = {"title": recovery.title_or_preview(it) or None, "status": str(it.get("status") or ""), "cancel_detail": it.get("cancel_detail")}   # `cancel_detail` (R264): what the receipt says about a stop; numbers only, no free text
    return out


# ------------------------------------------------------------------------------------------------ shaping
def _chip(row: Dict[str, Any], video: Optional[Dict[str, Any]]) -> str:
    typ = row.get("type")
    if typ == "grant":
        return "added"
    if typ == "expire":
        return "ended"
    if typ == "return":
        return "returned"
    status = str(row.get("status") or "making")
    if status == "making" and video and video.get("status") == "COMPLETE":
        status = "done"
    if row.get("subject") == "edit" and status in ("making", "done"):
        return "edit"
    return status


def _category(row: Dict[str, Any]) -> str:
    return {"charge": {"video": "videos", "edit": "edits", "summary": "summaries"}.get(str(row.get("subject")), "videos"), "grant": "added", "expire": "ended", "return": "returned"}.get(str(row.get("type")), "videos")


def activity_row(row: Dict[str, Any], cur: int, videos: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    stored = row.get("scale") or 1
    vid = row.get("video_id")
    video = videos.get(str(vid)) if vid else None
    credits = _norm(row.get("credits"), stored, cur)
    returned = _norm(row.get("returned"), stored, cur)
    out: Dict[str, Any] = {"id": row["mid"], "at": _iso(row["at"]), "day": row.get("day"), "type": row["type"], "subject": row.get("subject"), "category": _category(row), "status": _chip(row, video),
                           "credits": credits, "returned": returned, "net": credits + returned, "video_id": vid or None, "scale": cur, "stored_scale": int(stored)}
    if row.get("type") == "charge":
        out["title"] = (video or {}).get("title")
        out["video_deleted"] = bool(vid) and video is None
        out["sub"] = {k: row[k] for k in ("minutes", "attachments", "res") if row.get(k) is not None}
        if row.get("would_cost") is not None:
            out["would_cost"] = _norm(row["would_cost"], stored, cur)
        if row.get("reason"):
            out["reason"] = row["reason"]
        if row.get("reason") in ledger.GOODWILL_REASONS:
            out["goodwill"] = True   # R277: the credits of this video came back as a one-time goodwill refund (the video stays); the app says "goodwill refund"
    elif row.get("type") == "return":
        out["reason"] = row.get("reason")
        out["title"] = (video or {}).get("title")
    elif row.get("subject"):
        out["title"] = None   # a grant or an ending has no title: the app names it from `subject`
    return out


def activity(user: str, q: Dict[str, str], now: Optional[float] = None) -> Tuple[int, Dict[str, Any]]:
    cur = plans.credit_scale()
    try:
        limit = max(1, min(MAX_LIMIT, int(q.get("limit") or 25)))
    except ValueError:
        return 400, {"code": "bad_limit"}
    kind = (q.get("kind") or "all").lower()
    if kind not in ("all", "returned") + tuple(ledger.FILTERS):
        return 400, {"code": "bad_kind"}
    first = not q.get("cursor")
    if first:
        ledger.sweep_expired(user, now=now)   # credits that ended since the last movement get their row (idempotent, best effort)
    try:
        rows, nxt = ledger.page(user, limit=limit, cursor=q.get("cursor"), kind=kind)
    except ValueError:
        return 400, {"code": "bad_cursor"}
    videos = video_facts(user, [str(r.get("video_id")) for r in rows if r.get("type") == "charge" and r.get("video_id")])
    body: Dict[str, Any] = {"items": [activity_row(r, cur, videos) for r in rows], "next_cursor": nxt, "credit_scale": cur, "kind": kind}
    if first:
        oldest = _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(ledger.ROW), ScanIndexForward=True, Limit=1).get("Items") or []
        body["since"] = _iso(oldest[0]["at"]) if oldest else None
    return 200, body


def _table():
    return wallet._table()


# ------------------------------------------------------------------------------------------------ receipt
def _resolve(user: str, ident: str) -> Optional[Dict[str, Any]]:
    """The ledger row for a movement id, or for a video id (its latest charge attempt)."""
    sk = ledger.pointer(user, ident)   # a movement id (`c-<video>`, `c-<video>-r1`, `r-...`, `g-...`) names its row exactly
    if sk:
        row = ledger.get_row(user, sk)
        if row:
            return row
    res = _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(f"{ledger.POINTER}c-{ident}"), ConsistentRead=True)
    if res["Items"]:
        best = max(res["Items"], key=lambda p: int(p.get("at") or 0))
        return ledger.get_row(user, str(best["row"]))
    return None


def receipt(user: str, ident: str) -> Tuple[int, Dict[str, Any]]:
    if not _ID.match(ident or ""):
        return 404, {"code": "not_found"}
    raw = _resolve(user, ident)
    if raw is None:
        return 404, {"code": "not_found"}
    r = ledger.decode_row(raw)
    cur = plans.credit_scale()
    stored = r.get("scale") or 1
    vid = r.get("video_id")
    video = video_facts(user, [vid]).get(str(vid)) if vid else None
    committed = _norm(r.get("committed"), stored, cur) if r.get("committed") is not None else None
    returned = _norm(r.get("returned"), stored, cur)
    lines = r.get("lines")
    if isinstance(lines, list):
        lines = [{**ln, "rate": _normf(ln.get("rate"), stored, cur), "credits": _normf(ln.get("credits"), stored, cur),
                  **({"detail": {**ln["detail"], **({"minimum_each": _normf(ln["detail"]["minimum_each"], stored, cur)} if "minimum_each" in ln["detail"] else {})}} if ln.get("detail") else {})} for ln in lines]
    charged = (committed or 0) - returned if r.get("type") == "charge" and not r.get("would_cost") else 0
    paid_from = [{"kind": b["kind"], "credits": _norm(b["n"], stored, cur)} for b in (r.get("buckets") or [])]
    out: Dict[str, Any] = {"id": r["mid"], "number": "R-" + hashlib.sha256(f"{user}|{r['mid']}".encode()).hexdigest()[:8].upper(), "type": r["type"], "subject": r.get("subject"), "at": _iso(r["at"]),
                           "status": _chip(r, video), "title": (video or {}).get("title"), "video_id": vid or None, "credit_scale": cur, "stored_scale": int(stored), "model": r.get("model"), "rates_version": r.get("rates_version"),
                           "credits": _norm(r.get("credits"), stored, cur), "committed": committed, "returned": returned, "charged": charged, "paid_from": paid_from,
                           "lines": lines, "rounding": _normf(r.get("rounding"), stored, cur) if r.get("rounding") is not None else None, "total": _norm(r.get("quoted"), stored, cur) if r.get("quoted") is not None else committed,
                           "returns": [{"id": x.get("mid"), "at": _iso(x["at"]), "credits": _norm(x.get("credits"), stored, cur), "reason": x.get("reason")} for x in (r.get("rets") or [])],
                           "reason": r.get("reason"), "would_cost": _norm(r["would_cost"], stored, cur) if r.get("would_cost") is not None else None,
                           "balance_after": _norm(r["bal"], stored, cur) if r.get("bal") is not None else None,
                           "minutes": r.get("minutes"), "attachments": r.get("attachments"), "resolution": r.get("res"),
                           "links": {"video": {"id": vid, "exists": video is not None, "status": (video or {}).get("status")} if vid else None, "price_list": True, "support": True},
                           "itemised": bool(lines)}
    if r.get("type") == "return":
        out["charge_id"] = r.get("ref")
    if r.get("reason") in ledger.GOODWILL_REASONS or any(x.get("reason") in ledger.GOODWILL_REASONS for x in (r.get("rets") or [])):
        out["goodwill"] = True   # R277: part of this video's price came back as a one-time goodwill refund (see `returns[].reason`)
    cancel = _cancel_view((video or {}).get("cancel_detail"), r, stored, cur)
    if cancel:
        out["cancel"] = cancel   # R264: how a stop was settled: {kind: window | staged | full, kept, returned, of, stage, stages: [{key, credits, due}]}; reason `window_cancel` on a window cancel
    return 200, out


def _cancel_view(raw: Any, row: Dict[str, Any], stored: int, cur: int) -> Optional[Dict[str, Any]]:
    """The receipt's account of a stop (window, staged, full): what was kept and why, per stage, in the live scale; None for a video that was not stopped (or an older stop with no record). Only numbers and stage codes."""
    if row.get("type") != "charge" or str(row.get("reason") or "") not in ("cancelled", "window_cancel"):
        return None
    try:
        d = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or d.get("kind") not in ("window", "staged", "full"):
        return None
    out: Dict[str, Any] = {"kind": d["kind"], "kept": _norm(d.get("kept"), stored, cur), "returned": _norm(d.get("returned"), stored, cur), "of": _norm(d.get("of"), stored, cur), "stage": d.get("stage")}
    if isinstance(d.get("stages"), list):
        out["stages"] = [{"key": x.get("key"), "credits": _normf(x.get("credits"), stored, cur), "due": _normf(x.get("due"), stored, cur)} for x in d["stages"] if isinstance(x, dict)]
    return out


# ------------------------------------------------------------------------------------------------ summary
def parse_period(period: Optional[str], today: str) -> Optional[Tuple[str, str, str]]:
    """(from, to, label) as local days, or None when the period is not valid or longer than MAX_PERIOD_DAYS."""
    p = (period or today[:7]).strip()
    try:
        if _MONTH.match(p):
            y, m = int(p[:4]), int(p[5:])
            lo = date(y, m, 1)
            hi = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
            return lo.isoformat(), hi.isoformat(), p
        if ".." in p:
            a, b = p.split("..", 1)
            if _DAY.match(a) and _DAY.match(b):
                lo, hi = date.fromisoformat(a), date.fromisoformat(b)
                if lo <= hi and (hi - lo).days < MAX_PERIOD_DAYS:
                    return lo.isoformat(), hi.isoformat(), p
    except ValueError:
        return None
    return None


def summary(user: str, q: Dict[str, str], tz: Optional[str], now: Optional[float] = None) -> Tuple[int, Dict[str, Any]]:
    now = time.time() if now is None else now
    cur = plans.credit_scale()
    today = wallet.local_day(now, tz)[0]
    per = parse_period(q.get("period"), today)
    if per is None:
        return 400, {"code": "bad_period"}
    lo, hi, label = per
    span = (date.fromisoformat(hi) - date.fromisoformat(lo)).days + 1
    gran = (q.get("granularity") or ("day" if span <= 14 else "week")).lower()
    if gran not in ("day", "week"):
        return 400, {"code": "bad_granularity"}
    ledger.sweep_expired(user, now=now)
    items = ledger.day_items(user, lo, hi)
    tot = {"used": 0.0, "returned": 0.0, "would": 0.0, "granted": 0.0, "expired": 0.0, "videos": 0, "minutes": 0, "edits": 0}
    cats = {c: 0.0 for c in CATEGORY_ORDER}
    wcats = {c: 0.0 for c in CATEGORY_ORDER}
    by_day: Dict[str, Dict[str, float]] = {}
    for it in items:
        sc = it.get("scale") or 1
        d = by_day.setdefault(str(it["day"]), {"used": 0.0, "returned": 0.0, "videos": 0, "minutes": 0})
        for k in ("used", "returned", "would", "granted", "expired"):
            tot[k] += _normf(it.get(k), sc, cur)
        for k in ("videos", "minutes", "edits"):
            tot[k] += int(it.get(k) or 0)
        for c in CATEGORY_ORDER:
            cats[c] += _normf(it.get(f"u_{c}"), sc, cur) - _normf(it.get(f"r_{c}"), sc, cur)
            wcats[c] += _normf(it.get(f"w_{c}"), sc, cur)
        d["used"] += _normf(it.get("used"), sc, cur)
        d["returned"] += _normf(it.get("returned"), sc, cur)
        d["videos"] += int(it.get("videos") or 0)
        d["minutes"] += int(it.get("minutes") or 0)
    series = _series(by_day, lo, hi, gran, today)
    unlimited = False
    buckets: List[Dict[str, Any]] = []
    try:
        unlimited = wallet.is_unlimited(user)
        buckets = wallet._live_buckets(user, now)
    except Exception:   # noqa: BLE001 - a summary is still useful without the balance
        logger.exception("USAGE_SUMMARY_BALANCE_FAILED")
    net = round(tot["used"] - tot["returned"], 4)
    body: Dict[str, Any] = {"period": {"from": lo, "to": hi, "label": label, "days": span}, "credit_scale": cur, "used": net, "charged": round(tot["used"], 4), "returned": round(tot["returned"], 4),
                            "videos": max(0, tot["videos"]), "minutes": max(0, tot["minutes"]), "edits": tot["edits"], "granted": round(tot["granted"], 4), "expired": round(tot["expired"], 4),
                            "by_category": [{"key": c, "credits": round(cats[c], 4)} for c in CATEGORY_ORDER if abs(cats[c]) > 1e-9],
                            "granularity": gran, "series": series, "unlimited": unlimited,
                            "left": None if unlimited else sum(int(b["remaining"]) for b in buckets), "next_expiry": None if unlimited else wallet.next_expiry(buckets), "limits": []}
    if unlimited or tot["would"]:
        body["would_cost"] = round(tot["would"], 4)
        body["would_cost_by_category"] = [{"key": c, "credits": round(wcats[c], 4)} for c in CATEGORY_ORDER if abs(wcats[c]) > 1e-9]
    return 200, body


def _series(by_day: Dict[str, Dict[str, float]], lo: str, hi: str, gran: str, today: str) -> List[Dict[str, Any]]:
    start, end = date.fromisoformat(lo), date.fromisoformat(hi)
    out: List[Dict[str, Any]] = []
    if gran == "day":
        d = start
        while d <= end:
            v = by_day.get(d.isoformat(), {})
            out.append({"start": d.isoformat(), "end": d.isoformat(), "used": round(v.get("used", 0) - v.get("returned", 0), 4), "returned": round(v.get("returned", 0), 4), "videos": max(0, int(v.get("videos", 0))), "open": d.isoformat() >= today})
            d += timedelta(days=1)
        return out
    d = start - timedelta(days=start.weekday())   # weeks start on Monday and are clipped to the period
    while d <= end:
        a, b = max(d, start), min(d + timedelta(days=6), end)
        used = ret = vids = 0.0
        x = a
        while x <= b:
            v = by_day.get(x.isoformat(), {})
            used += v.get("used", 0)
            ret += v.get("returned", 0)
            vids += v.get("videos", 0)
            x += timedelta(days=1)
        out.append({"start": a.isoformat(), "end": b.isoformat(), "used": round(used - ret, 4), "returned": round(ret, 4), "videos": max(0, int(vids)), "open": b.isoformat() >= today})
        d += timedelta(days=7)
    return out


# ------------------------------------------------------------------------------------------------ the handler
def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    user = extract_cognito_sub(event)
    if not user:
        return json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path_user or path_user != user:
        return json_response(403, {"message": i18n.t("err.forbidden", loc)})
    if not enabled():
        return json_response(404, {"code": "usage_unavailable", "message": i18n.t("err.not_found", loc)}, HEADERS)
    if str((event or {}).get("httpMethod") or "GET").upper() != "GET":
        return json_response(501, {"code": "export_not_available", "message": i18n.t("err.not_found", loc)}, HEADERS)
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    tz = str(headers.get("x-timezone") or "").strip() or None
    route = str(((event or {}).get("pathParameters") or {}).get("proxy") or "").strip("/")
    q = {str(k): str(v) for k, v in ((event or {}).get("queryStringParameters") or {}).items() if v is not None}
    try:
        if route == "activity":
            status, body = activity(user, q)
        elif route == "summary":
            status, body = summary(user, q, tz)
        elif route.startswith("receipt/") and route.count("/") == 1:
            status, body = receipt(user, route.split("/", 1)[1])
        else:
            status, body = 404, {"code": "not_found"}
    except Exception:
        logger.exception("USAGE_API_FAILED route=%s", route.split("/", 1)[0])   # never the path's id, a title or a row
        return json_response(500, {"message": i18n.t("wallet.read_failed", loc)}, HEADERS)
    if status != 200 and "message" not in body:
        body = {**body, "message": i18n.t("err.not_found", loc) if status == 404 else i18n.t("err.generic", loc)}
    return json_response(status, body, HEADERS)
