"""Edit pricing and the total-length rule (R264, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 3; owner 30 Nov 2026: "we need to charge credits in a fair way to redo some part of the video. Has to be at
least a minimum" and "what happens if someone edits the video but adds a lot, 3 times or 4 times or 10 times more than what was there?").

The editor (engine/handlers/editor_apply.py) works out FACTS about an edit from the two plans (what changed since the video was last published and paid for) and asks THIS module, served by the launcher function
because it already holds the wallet, the plans and the ledger, by a direct invoke with `{"edit_op": ...}` (never from API Gateway):

    limits   the live numbers for the editor's counters: the video's seconds now / allowed, the plan's maximum
    quote    the total-length rule (refuses an edit that makes the video too long) and, for a Publish, the price as lines (`common/pricing.edit_price`) with a signed token
    charge   takes the credits with the token (ledger row `c-e-<video>-<n>`), once per Publish; answers `price_changed` (a new quote) when the number went up, 402 data when there are not enough credits
    refund   gives the credits of an edit back (the edit failed to start or to render), once

Everything is behind knobs: `edit_pricing_on` (default false: edits are free as they always were) and `edit_length_rule_on` (default false). A preview is always free. Lengths here are the engine's SPEECH ESTIMATE
(`engine/length.estimate_total`, within about 5 percent of the real video), the same estimator on every side, so the numbers on the counters and the rule agree.
"""
import json
import logging
import os
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError

from common import deletion, ledger, plans, pricing, signed_token, wallet

logger = logging.getLogger()

TOKEN_DOMAIN = "edit_token"
TOKEN_TTL_S = 900
TECHNICAL_MAX_SECONDS = 720.0   # 12 minutes: the longest video the engine makes


def _mac(domain: str, value: str) -> str:
    return deletion.mac(domain, value)


def _f(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def plan_max_seconds(user: str, cfg: Dict[str, Any]) -> float:
    """The longest video this account's plan allows (Free 60 or the knob, Pro 300, Max 720; staff and test accounts are Max); the technical 12 minutes where plans are off."""
    if not plans.enabled():
        return TECHNICAL_MAX_SECONDS
    try:
        from common import entitlements
        return float(plans.rights(entitlements.effective(user)["plan"], cfg)["max_seconds"])
    except Exception:   # noqa: BLE001 - a lookup problem never blocks an edit: the technical maximum
        logger.exception("EDIT_PLAN_MAX_FAILED")
        return TECHNICAL_MAX_SECONDS


def allowed_seconds(original_s: float, plan_max_s: float, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """How long the video may become: the plan's maximum, and a sane growth of the ORIGINAL. While edits are free it is the original plus `edit_free_growth_pct` percent; while they are paid it is
    `edit_max_multiple` times the original (at least the original plus `edit_growth_floor_s` seconds, so a very short video can still grow), because added length is paid for. Never above the plan maximum."""
    original = max(1.0, float(original_s))
    if cfg.get("edit_pricing_on"):
        grow = max(original * float(cfg.get("edit_max_multiple", 2.0)), original + float(cfg.get("edit_growth_floor_s", 60)))
    else:
        grow = original * (1.0 + float(cfg.get("edit_free_growth_pct", 25)) / 100.0)
    allowed = min(float(plan_max_s), grow)
    return {"allowed_s": round(allowed, 1), "growth_s": round(grow, 1), "plan_max_s": round(float(plan_max_s), 1), "by": "plan" if plan_max_s <= grow else "growth"}


def limits(user: str, facts: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """The numbers for the editor's counters: {rule_on, original_s, published_s, now_s, allowed_s, plan_max_s, by, pricing_on}."""
    original = _f(facts.get("original_s") or facts.get("published_s") or facts.get("now_s"), 60.0)
    a = allowed_seconds(original, plan_max_seconds(user, cfg), cfg)
    return {"rule_on": bool(cfg.get("edit_length_rule_on")), "original_s": round(original, 1), "published_s": round(_f(facts.get("published_s")), 1), "now_s": round(_f(facts.get("now_s")), 1),
            "allowed_s": a["allowed_s"], "plan_max_s": a["plan_max_s"], "by": a["by"], "pricing_on": bool(cfg.get("edit_pricing_on"))}


def _fact_key(facts: Dict[str, Any]) -> str:
    keep = {k: facts.get(k) for k in ("scenes_remade", "scenes_voice", "scenes_added", "look_all", "added_s", "scenes_total", "resolution", "fix_word")}   # (R406: a fix's token binds to how many fixes the video already has)
    return json.dumps(keep, sort_keys=True, separators=(",", ":"), default=str)[:200]


def quote(user: str, event: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """The rule and the price of this edit as a Publish. `ok` false + `code` `edit_too_long` (with `key` and `params` for the sentence) when the rule is on and the edit would make the video longer than allowed (an edit
    that does not make it longer is never refused: a video already above the limit stays editable). The price is zero (no lines, no token) while `edit_pricing_on` is false, for a preview, and for an edit that makes
    nothing again (title, description, chapters, reorder, delete, sounds and music)."""
    facts = event.get("facts") or {}
    lim = limits(user, facts, cfg)
    out: Dict[str, Any] = {"ok": True, "limits": lim, "credits": 0, "lines": [], "rounding": 0.0, "total": 0, "chargeable": False, "token": None}
    now_s, published_s = _f(facts.get("now_s")), _f(facts.get("published_s"))
    if lim["rule_on"] and now_s > lim["allowed_s"] + 0.5 and now_s > published_s + 1.0:
        key = "edit.too_long_plan" if lim["by"] == "plan" else "edit.too_long_growth"
        return {**out, "ok": False, "code": "edit_too_long", "key": key, "params": {"now": int(round(now_s)), "allowed": int(lim["allowed_s"])}}
    fw = facts.get("fix_word")
    if isinstance(fw, dict):   # R406: the sheet says whether this fix is free and how many free ones are left on the video
        free_n, done = max(0, int(cfg.get("fix_word_free_per_video", 3))), max(0, int(_f(fw.get("done"))))
        undo = bool(fw.get("undo"))
        out["fix_word"] = {"free": undo or done < free_n or not cfg.get("edit_pricing_on"), "free_per_video": free_n, "done": done, "free_left": max(0, free_n - done - (0 if undo else 1))}
    if cfg.get("edit_pricing_on") and str(event.get("mode") or "final") == "final":
        p = pricing.edit_price(facts, cfg)
        out.update({k: p[k] for k in ("credits", "lines", "rounding", "total", "chargeable", "rates_version")})
        if p["chargeable"]:
            vid, rev = str(event.get("video_id") or ""), int(event.get("rev") or 0)
            out["token"] = signed_token.make(TOKEN_DOMAIN, user, {"v": vid, "n": rev, "c": int(p["credits"]), "f": _fact_key(facts), "s": plans.credit_scale(cfg)}, _mac, ttl_s=TOKEN_TTL_S)
    out["credit_scale"] = plans.credit_scale(cfg)
    return out


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def charge(user: str, event: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Takes the credits of a Publish. `{charged: 0}` when nothing is due. With a chargeable edit: the token must be the one the quote gave (same video, same revision, same facts, same ledger scale); a token that
    is missing or whose number is BELOW what is due now answers `{error: quote_required | price_changed, quote}` (nothing taken); one at or above what is due now charges the price now (never more than shown).
    `{error: insufficient_credits, balance, needed}` (and `plan`, `reason` for a Free account) when they do not have enough. Success: `{charged, takes, mid, seq}` for the row (`edit_charge`) and a later refund."""
    q = quote(user, {**event, "mode": "final"}, cfg)
    if not q["ok"] or not q["chargeable"]:
        return {"charged": 0, "quote": q}
    facts, vid, rev = event.get("facts") or {}, str(event.get("video_id") or ""), int(event.get("rev") or 0)
    body, why = signed_token.read(TOKEN_DOMAIN, event.get("token"), user, _mac)
    if event.get("token") in (None, ""):
        return {"error": "quote_required", "quote": q}
    if body is None or body.get("v") != vid or int(body.get("n", -1)) != rev or int(body.get("s", 0)) != plans.credit_scale(cfg) or body.get("f") != _fact_key(facts):
        return {"error": "price_changed", "reason": "token_invalid" if body is None else "changed", "quote": q}
    if int(q["credits"]) > int(body["c"]):
        return {"error": "price_changed", "reason": "expired" if why == "expired" else "changed", "quoted": int(body["c"]), "quote": q}
    credits = int(q["credits"])
    seq = int(event.get("seq") or 1)
    mv = ledger.Movement("edit", video_id=vid, edit=seq, lines=q["lines"], rounding=q["rounding"], quoted=credits, minutes=max(1, int(round(_f(facts.get("now_s")) / 60.0))), resolution=str(facts.get("resolution") or "") or None,
                         scale=plans.credit_scale(cfg), rates_version=q.get("rates_version"))
    ctx = None
    if plans.enabled():
        from common import free_grants
        ctx = free_grants.context(event.get("ctx_event") or {})
    try:
        takes = wallet.charge(user, credits, tz=event.get("tz"), ctx=ctx, movement=mv)
    except wallet.FreeNotAvailable as e:
        return {"error": "insufficient_credits", "balance": e.balance, "needed": e.needed, "reason": getattr(e, "reason", None), "plan": "free", "quote": q}
    except wallet.InsufficientCredits as e:
        return {"error": "insufficient_credits", "balance": e.balance, "needed": e.needed, "quote": q}
    mid = getattr(takes, "mid", None) or None
    return {"charged": credits, "takes": [{"sk": x["sk"], "n": int(x["n"])} for x in takes], "mid": mid, "seq": seq, "quote": q}


def refund(user: str, video_id: str, reason: str = "failed", record: Optional[Dict[str, Any]] = None, rev: Optional[int] = None) -> Dict[str, Any]:
    """Gives back the credits of an edit, exactly once. With `record` (the editor has just charged and could not start: the row does not hold the record yet) the credits go back at once. Otherwise the record
    on the row (`edit_charge`) is used: only for the revision named in `rev` (the failed run is the paid one: a failure of a later preview never returns an earlier paid Publish), and the row's record is removed
    by one conditional write, so only the winner returns the credits (the ledger's once-only pointer is the second guard). {refunded: n}."""
    if record is None:
        item = _table().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}
        if str(item.get("user_id") or "") != user or not item.get("edit_charge"):
            return {"refunded": 0}
        try:
            record = json.loads(item["edit_charge"])
        except ValueError:
            return {"refunded": 0}
        if rev is not None and int(record.get("rev", -1)) != int(rev):
            return {"refunded": 0}
        try:
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="REMOVE edit_charge, edit_paid_rev", ConditionExpression="attribute_exists(edit_charge)")
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return {"refunded": 0}
            raise
    takes = [{"sk": x["sk"], "n": int(x["n"])} for x in record.get("takes") or []]
    mid = record.get("mid")
    n = wallet.refund(user, takes, ret=ledger.Return(reason, charge_id=mid) if mid else None)
    logger.info("EDIT_REFUNDED video=%s credits=%s reason=%s", video_id, n, reason)
    return {"refunded": int(n)}


def handle(event: Dict[str, Any]) -> Dict[str, Any]:
    """The launcher's entry for the editor's calls. Never raises into the editor: an unexpected problem answers `{error: unavailable}` and the editor goes on as it did before (a free edit)."""
    op, user = str(event.get("edit_op") or ""), str(event.get("user_id") or "")
    if not user:
        return {"error": "bad_request"}
    try:
        cfg = plans.config()
        if op == "limits":
            return {"limits": limits(user, event.get("facts") or {}, cfg)}
        if op == "quote":
            return quote(user, event, cfg)
        if op == "charge":
            return charge(user, event, cfg)
        if op == "cutout_refund":   # R360: the person cut-out fell back to the plain panel: its own credits come back once (common/edit_refund.cutout); the video's own owner only
            from common import edit_refund
            vid = str(event.get("video_id") or "")
            if not vid or str(edit_refund._item(vid).get("user_id") or "") != user:   # noqa: SLF001
                return {"refunded": 0}
            return {"refunded": int(edit_refund.cutout(vid).get("credits") or 0)}
        if op == "dub_refund":   # R365: the second voice could not be made: its own credits come back once (common/edit_refund.dub); the video's own owner only
            from common import edit_refund
            vid = str(event.get("video_id") or "")
            if not vid or str(edit_refund._item(vid).get("user_id") or "") != user:   # noqa: SLF001
                return {"refunded": 0}
            return {"refunded": int(edit_refund.dub(vid).get("credits") or 0)}
        if op == "illustrations_refund":   # R533: the finished video returns the unused part of the illustrations line, once (common/illustrations_refund.settle); the video's own owner only
            from common import illustrations_refund
            vid = str(event.get("video_id") or "")
            if not vid:
                return {"refunded": 0}
            r = illustrations_refund.settle(vid, user)
            return {"refunded": int(r.get("credits") or 0), "state": r.get("state")}
        if op == "refund":
            return refund(user, str(event.get("video_id") or ""), str(event.get("reason") or "failed"), record=event.get("record") if isinstance(event.get("record"), dict) else None,
                          rev=int(event["rev"]) if event.get("rev") is not None else None)
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_OP_FAILED op=%s", op)
        return {"error": "unavailable"}
    return {"error": "bad_request"}
