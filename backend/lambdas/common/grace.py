"""The grace window (R264, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md, owner 30 Nov 2026: "when the customer clicks Start Work... this is going to cost 6 credits. If you don't like the idea, you can
cancel it in the next 10 seconds... a delay of those 10 seconds of not starting any major prompt").

A Create that says `grace: true` gets a window of `grace_seconds` (knob, default 10) in which NOTHING PAID starts. The credits are reserved and committed exactly as today; the video row says
`pay_rules: "v3"` and `grace {state, until, ...}`; the workflow's first states (engine_v2.py `V2Graced?` -> `V2GraceCheck` -> `V2GraceWait`) wait on that row before the first paid step.

    counting --window ends / Start now / the person leaves--> started
        |  Hold ("Why N credits?")
        v
      held --Start--> started        held --nobody answers for `grace_hold_max_s` (600)--> expired = a FREE cancel (reason window_cancel), never a start
    a cancel in `counting` or `held` is free: the whole charge comes back (ledger reason window_cancel)

The window is stored ONCE (`until`, written with the row by Create): a replay with the same client_request_id, a second phone or a poll only ever sees the seconds that are left, never a restart.
Hold and Start are conditional writes on the row (two taps: one wins, the other reads the new state), served by the existing resume route (`{"grace": "hold" | "start"}`). Old apps send no `grace` and never
meet any of this. A free account's first video, unlimited and staff accounts get the same flow with a zero charge.
"""
import json
import logging
import os
import time
from decimal import Decimal
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()

COUNTING, HELD, STARTED, EXPIRED = "counting", "held", "started", "expired"
WAITING = (COUNTING, HELD)
CHECK_WAIT_COUNTING_S, CHECK_WAIT_HELD_S = 2, 5   # how often the workflow looks at the row: 2 s while counting, 5 s while held (about 10 transitions per window; USD 0.0003)
PAY_RULES = "v3"


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _num(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _dec(x: float) -> Decimal:
    return Decimal(str(round(float(x), 2)))


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def paid_credits(item: Dict[str, Any]) -> int:
    """What the person really paid for this attempt: the credits charged, or 0 when nothing was taken (an unlimited, test or staff account: the charge has no buckets; the card then says 0 and stopping returns nothing
    because nothing was spent)."""
    try:
        taken = json.loads(item.get("charge") or "[]")
    except (TypeError, ValueError):
        taken = [1]
    return int(_num(item.get("credits_charged"))) if taken else 0


def seconds(cfg: Dict[str, Any]) -> int:
    return max(0, int(cfg.get("grace_seconds", 10) or 0))


def hold_max(cfg: Dict[str, Any]) -> int:
    return max(30, int(cfg.get("grace_hold_max_s", 600) or 600))


def requested(body: Dict[str, Any]) -> Optional[bool]:
    """The request's `grace` (true: show me the window; false: "Don't wait next time"), None when the app does not send it (every released app). Raises ValueError for anything but a boolean."""
    if "grace" not in body or body["grace"] is None:
        return None
    if not isinstance(body["grace"], bool):
        raise ValueError("'grace' must be true or false")
    return body["grace"]


def initial(now: float, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The `grace` map written on the row with the video, or None when there is no window (knob 0). The window starts now: the row has just been charged, so the work could start."""
    n = seconds(cfg)
    if n <= 0:
        return None
    return {"state": COUNTING, "until": _dec(now + n), "opened_at": _dec(now), "seconds": n, "max_hold_s": hold_max(cfg)}


def of(item: Dict[str, Any]) -> Dict[str, Any]:
    g = item.get("grace")
    return g if isinstance(g, dict) else {}


def waiting(item: Dict[str, Any], now: Optional[float] = None) -> bool:
    """True while nothing paid has started and the person may still stop for free. A `counting` row whose end has passed is NOT waiting (the workflow's check only writes `started` at its next look)."""
    g = of(item)
    st = str(g.get("state") or "")
    if st == COUNTING:
        return (time.time() if now is None else now) < _num(g.get("until"))
    return st == HELD


def started_at(item: Dict[str, Any]) -> Optional[float]:
    """The moment paid work could start (the end of the window or the Start tap); None when the row has no window. The time-left calculator counts from here, not from Create."""
    g = of(item)
    if str(g.get("state") or "") == STARTED and g.get("started_at") is not None:
        return _num(g["started_at"])
    return None


def view(item: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """What the card needs: `{state, ends_at, hold_ends_at, seconds_left, hold_left_s, credits, server_now, window_s, max_hold_s}`; None for a row without a window (old apps' rows, a request without `grace`, `grace: false`).
    `server_now` lets every device draw the same countdown. `ends_at` is the end of the window; `hold_ends_at` only while held."""
    g = of(item)
    if not g:
        return None
    now = time.time() if now is None else now
    st = str(g.get("state") or COUNTING)
    until = _num(g.get("until"))
    if st == COUNTING and now >= until:
        st = STARTED   # the window is over (the workflow's check writes it within 2 s): the card must not show a countdown that has ended
    out: Dict[str, Any] = {"state": st, "ends_at": _iso(until) if until else None, "seconds_left": max(0, int(round(until - now))) if st == COUNTING else 0,
                           "credits": paid_credits(item), "server_now": _iso(now), "window_s": int(_num(g.get("seconds"), 10)), "max_hold_s": int(_num(g.get("max_hold_s"), 600))}
    if st == HELD and g.get("hold_until") is not None:
        hu = _num(g["hold_until"])
        out["hold_ends_at"], out["hold_left_s"] = _iso(hu), max(0, int(round(hu - now)))
    if st == EXPIRED:
        out["state"] = "expired"
    return out


def card_fields(item: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """The fields get_video and list_videos add: `grace` (above) and `phase: "grace"` while the window or the hold lasts (phase otherwise stays what R257 and R259 say), `pay_rules` (the person was told the
    v3 rules: the cancel sheet reads `cancel_preview`). {} for a row that has neither."""
    out: Dict[str, Any] = {}
    if item.get("pay_rules") == PAY_RULES:
        out["pay_rules"] = PAY_RULES
    v = view(item, now)
    if v is not None:
        out["grace"] = v
        if v["state"] in WAITING:
            out["phase"] = "grace"
    return out


# ------------------------------------------------------------------------------------------------ the actions (resume route: {"grace": "hold" | "start"})
def _move(video_id: str, frm, to: str, sets: Dict[str, Any]) -> bool:
    """One conditional write: the state changes only from one of `frm`. False when another tap (or the workflow) moved it first."""
    names = {"#g": "grace", "#st": "state"}
    vals: Dict[str, Any] = {":to": to}
    parts = ["#g.#st = :to"]
    for i, (k, v) in enumerate(sets.items()):
        names[f"#k{i}"], vals[f":v{i}"] = k, v
        parts.append(f"#g.#k{i} = :v{i}")
    cond = " OR ".join(f"#g.#st = :f{i}" for i in range(len(frm)))
    for i, f in enumerate(frm):
        vals[f":f{i}"] = f
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET " + ", ".join(parts), ConditionExpression=f"attribute_exists(#g) AND ({cond})",
                             ExpressionAttributeNames=names, ExpressionAttributeValues=vals)
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _fresh(user: str, video_id: str) -> Dict[str, Any]:
    item = _table().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}
    return item if str(item.get("user_id") or "") == user else {}


def settle(item: Dict[str, Any], now: float) -> Dict[str, Any]:
    """A `counting` row whose window has passed is `started` (the workflow's check does the same, at most 2 s later): whoever looks first writes it. Returns the row as it is now."""
    g = of(item)
    if str(g.get("state") or "") == COUNTING and now >= _num(g.get("until")):
        _move(str(item["video_id"]), (COUNTING,), STARTED, {"started_at": g.get("until")})
        return _fresh(str(item["user_id"]), str(item["video_id"])) or item
    return item


def act(user: str, item: Dict[str, Any], action: str, now: Optional[float] = None) -> Dict[str, Any]:
    """`hold` or `start` on a row with a window; returns `{"state": ..., "row": the row now}`. Idempotent: hold on a held row, start on a started row and either on a row that already started change nothing
    (the card then reads "Already started"). Hold works only while the window is open: after its end the video starts, whatever the person tapped."""
    now = time.time() if now is None else now
    vid = str(item["video_id"])
    item = settle(item, now)
    st = str(of(item).get("state") or "")
    if action == "hold" and st == COUNTING:
        _move(vid, (COUNTING,), HELD, {"held_at": _dec(now), "hold_until": _dec(now + hold_max({"grace_hold_max_s": of(item).get("max_hold_s") or 600}))})
        item = _fresh(user, vid) or item
    elif action == "start" and st in WAITING:
        _move(vid, WAITING, STARTED, {"started_at": _dec(now)})
        item = _fresh(user, vid) or item
    return {"state": str(of(item).get("state") or st), "row": item}


# ------------------------------------------------------------------------------------------------ the workflow's check (V2GraceCheck)
def check_step(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The state machine's own step (only Step Functions invokes the launcher with `grace_step`): reads the row and answers `grace_done` (go on to the first paid step) or `grace_wait_s` (look again),
    or `grace_cancelled` (the video was cancelled meanwhile: the workflow ends). A `counting` row past its end is written `started`; a `held` row past `hold_until` is cancelled for free (reason window_cancel)."""
    state = dict(event.get("state") or {})
    video_id = str(state.get("video_id") or "")
    for k in ("grace_done", "grace_wait_s", "grace_cancelled"):
        state.pop(k, None)
    item = _table().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") if video_id else None
    now = time.time()
    if not item or str(item.get("status") or "") in ("CANCELLED", "FAILED", "REJECTED", "COMPLETE"):
        return {**state, "grace_cancelled": True}   # nothing to wait for any more
    g = of(item)
    st = str(g.get("state") or STARTED)
    if st == COUNTING and now >= _num(g.get("until")):
        item = settle(item, now)
        st = str(of(item).get("state") or STARTED)
    if st == HELD and now >= _num(g.get("hold_until")):
        try:
            import video_retry
            video_retry.window_cancel(str(item.get("user_id") or ""), item, why="hold_expired")
        except Exception:   # noqa: BLE001 - the next check tries again; the row is never left charged and paused for ever
            logger.exception("GRACE_HOLD_EXPIRE_FAILED video=%s", video_id)
            return {**state, "grace_wait_s": CHECK_WAIT_HELD_S}
        return {**state, "grace_cancelled": True}
    if st == COUNTING:
        return {**state, "grace_wait_s": max(1, min(CHECK_WAIT_COUNTING_S, int(round(_num(g.get("until")) - now))))}
    if st == HELD:
        return {**state, "grace_wait_s": CHECK_WAIT_HELD_S}
    return {**state, "grace_done": True}
