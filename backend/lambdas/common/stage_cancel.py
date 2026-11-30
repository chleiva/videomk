"""Cancel = pay for the work that has started (R264, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 4; owner 30 Nov 2026: "cancel at this point will cost you X credits, and it's only 2 minutes to get
it done... I don't want cancellation to be a massive cost").

The credits of a video are committed at Create. Each part of them belongs to a STAGE and is DUE WHEN THE STAGE STARTS (a paid call fires at the start of a stage and runs to its end even after a cancel):

    watching   the long videos and photos are read          lines "sources" and "items" of the price (their exact parts)           due when the work starts (the window is over)
    writing    the story (script, research, intake)         share of the video part                                                due when the plan step begins          (`making_p0`)
    voices     the voices and pictures of every scene       share of the video part                                                due when the plan is stored            (`making_p1`)
    making     the render, chunk by chunk, and the finish   share of the video part, split over the `making_rn` chunks            due per chunk when it STARTS (`making_rs`), all of it when finishing starts (`making_f0`)

`due = ceil(sum of the started parts)`: a person never loses a fraction. A cancel keeps `due` and returns the rest (`wallet.refund_video(item, keep=due, reason="cancelled")`; the ledger records the
return and the row keeps `kept_credits`). Failures on OUR side are never charged (full refund as ever), nor a cancel inside the grace window, nor a stage that did not start.

Applies ONLY to rows made with `grace` (`pay_rules: "v3"`: the person was shown these rules) and only while the knob `cancel_policy` is `staged`. Every other row, and every released app, still gets the whole
charge back. Pure functions over the video row; no I/O except the optional time-left read from common/eta.
"""
import math
import os
from typing import Any, Dict, List, Optional, Tuple

from common import grace as grace_mod, i18n, making, signed_token

STAGES = ("watching", "writing", "voices", "making")
# Shares of the VIDEO part (percent): writing / voices and pictures / putting it together. Measured on the QA stage (docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md 4.1): script plus research and
# intake / speech plus stock / render and finish. Knob `cancel_stage_shares` overrides a class without a deploy.
DEFAULT_SHARES: Dict[str, List[float]] = {
    "hd_1": [60.0, 15.0, 25.0],   # 1080p, up to 1 minute            (41 videos: 63 / 12 / 23)
    "hd_3": [50.0, 15.0, 35.0],   # 1080p, 2 to 3 minutes            (8 videos: 48 / 17 / 32)
    "hd_4": [35.0, 15.0, 50.0],   # 1080p, 4 minutes and up          (5 videos: 37 / 16 / 46)
    "4k_3": [35.0, 5.0, 60.0],    # 4K, up to 3 minutes              (6 videos: 29-38 / 7 / 52-64)
    "4k_4": [10.0, 5.0, 85.0],    # 4K, 4 minutes and up             (3 videos: 12 / 5 / 83)
}
CLASSES = tuple(DEFAULT_SHARES)
TOKEN_DOMAIN = "cancel_token"
TOKEN_TTL_S = 600
EPS = 1e-6


def clean_shares(raw: Dict[str, Any]) -> Dict[str, List[float]]:
    """The knob's value: {class: [writing, voices, making]} of three non-negative numbers that add up to 100 (they are scaled to 100); unknown classes and bad rows are refused."""
    import json
    if isinstance(raw, str):
        raw = json.loads(raw)
    out: Dict[str, List[float]] = {}
    for k, v in (raw or {}).items():
        if k not in CLASSES:
            raise ValueError(f"cancel_stage_shares: unknown class {k!r} (use {', '.join(CLASSES)})")
        if not isinstance(v, (list, tuple)) or len(v) != 3 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0 for x in v) or sum(v) <= 0:
            raise ValueError(f"cancel_stage_shares[{k}] must be three numbers [writing, voices, making]")
        total = float(sum(v))
        out[k] = [round(100.0 * float(x) / total, 4) for x in v]
    return out


def shares_for(cls: str, cfg: Optional[Dict[str, Any]] = None) -> List[float]:
    custom = (cfg or {}).get("cancel_stage_shares") or {}
    return list(custom.get(cls) or DEFAULT_SHARES[cls])


def share_class(item: Dict[str, Any]) -> str:
    """The class of the video for the shares table: 4K or not, and its started minutes (asked)."""
    from common import eta
    o = eta._opts(item)   # noqa: SLF001
    res = o.get("resolution") or item.get("resolution")
    try:
        minutes = int(math.ceil(float(o.get("target_minutes") or 3) - EPS))
    except (TypeError, ValueError):
        minutes = 3
    if eta.is_4k(res):
        return "4k_3" if minutes <= 3 else "4k_4"
    return "hd_1" if minutes <= 1 else ("hd_3" if minutes <= 3 else "hd_4")


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def net_charged(item: Dict[str, Any]) -> float:
    """What the person still has paid for this attempt: the charge less what already came back (a long video the engine dropped: common/dropped_parts.py)."""
    return max(0.0, float(grace_mod.paid_credits(item)) - _num(item.get("parts_returned_n")))


def parts(item: Dict[str, Any]) -> Dict[str, float]:
    """{"watching": credits, "video": credits} in the row's own ledger credits: the sources and attachments parts the price stored (`price_parts`, "video=..,long_sources=..,attachments=.."), and the rest of what was
    charged is the video part (it carries the single rounding and any cap, so the two always add up to what the person paid)."""
    total = net_charged(item)
    watching = -_num(item.get("parts_returned_n"))
    for chunk in str(item.get("price_parts") or "").split(","):
        k, _, v = chunk.partition("=")
        if k in ("long_sources", "attachments"):
            watching += _num(v)
    watching = max(0.0, min(total, watching))
    return {"watching": watching, "video": max(0.0, total - watching)}


def chunk_counts(item: Dict[str, Any]) -> Tuple[int, int]:
    """(chunks started, chunks in all) of the render. `making_rs` is the set of chunks whose function has begun (written by the chunk before it spends anything); a row without it counts as started the chunks that
    can be running: the finished ones plus the render concurrency (`RENDER_CONCURRENCY`, 32). 0, 0 before the timeline says how many there are."""
    total = int(_num(item.get(making.ATTR_RN)))
    if total <= 0:
        return 0, 0
    done = len(item.get(making.ATTR_RD) or ())
    rs = item.get(making.ATTR_RS)
    if rs:
        return min(total, max(len(rs), done)), total
    return min(total, done + int(os.environ.get("RENDER_CONCURRENCY", "32"))), total


def stage_log(item: Dict[str, Any]) -> Dict[str, Any]:
    """What has started, from the row's stamps: {"watching": bool, "writing": bool, "voices": bool, "chunks_started": n, "chunks_total": n, "finishing": bool}. Nothing started while the window lasts."""
    if grace_mod.waiting(item):
        return {"watching": False, "writing": False, "voices": False, "chunks_started": 0, "chunks_total": 0, "finishing": False}
    status = str(item.get("status") or "").upper()
    cs, ct = chunk_counts(item)
    later = status in ("PLOT_CREATION", "ASSETS_CREATION", "RENDERING", "COMPLETE")
    writing = bool(_num(item.get(making.ATTR_P0))) or later
    voices = bool(_num(item.get(making.ATTR_P1))) or bool(item.get(making.ATTR_PLAN)) or status in ("ASSETS_CREATION", "RENDERING", "COMPLETE")
    finishing = bool(_num(item.get(making.ATTR_F0))) or item.get(making.ATTR_STEP) == making.STEP_FINISH
    return {"watching": True, "writing": writing, "voices": voices or ct > 0, "chunks_started": ct if finishing else cs, "chunks_total": ct, "finishing": finishing}


def due_breakdown(item: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Per stage: {key, credits (its share), due (what is owed now), started}; and `sum` (the unrounded due) and `keep` (ceil of it, at most what was charged)."""
    p = parts(item)
    w, v, r = [x / 100.0 for x in shares_for(share_class(item), cfg)]
    log = stage_log(item)
    video = p["video"]
    ct, cs = log["chunks_total"], log["chunks_started"]
    render_share = 1.0 if log["finishing"] else (cs / ct if ct else 0.0)
    rows = [
        {"key": "watching", "credits": p["watching"], "due": p["watching"] if log["watching"] else 0.0, "started": log["watching"]},
        {"key": "writing", "credits": video * w, "due": video * w if log["writing"] else 0.0, "started": log["writing"]},
        {"key": "voices", "credits": video * v, "due": video * v if log["voices"] else 0.0, "started": log["voices"]},
        {"key": "making", "credits": video * r, "due": video * r * render_share, "started": render_share > 0, **({"chunks": [cs, ct]} if ct else {})},
    ]
    total = sum(x["due"] for x in rows)
    credits = int(round(net_charged(item)))
    keep = max(0, min(credits, int(math.ceil(total - EPS))))
    return {"stages": [{**x, "credits": round(x["credits"], 4), "due": round(x["due"], 4)} for x in rows], "sum": round(total, 4), "keep": keep, "credits": credits, "class": share_class(item)}


def staged(item: Dict[str, Any], cfg: Dict[str, Any]) -> bool:
    """Does the staged rule apply to this row now? Only v3 rows (the person was told), only with the knob `cancel_policy` staged."""
    return item.get("pay_rules") == grace_mod.PAY_RULES and cfg.get("cancel_policy") == "staged"


def keep_for(item: Dict[str, Any], cfg: Dict[str, Any]) -> int:
    """Credits a cancel NOW keeps: 0 in the window and for every row the rule does not cover."""
    if grace_mod.waiting(item) or not staged(item, cfg):
        return 0
    return due_breakdown(item, cfg)["keep"]


# ------------------------------------------------------------------------------------------------ the preview and its token
def stage_name(item: Dict[str, Any]) -> str:
    """The stage a person is told about: window, watching, writing, voices, making, finishing."""
    if grace_mod.waiting(item):
        return "window"
    log = stage_log(item)
    if log["finishing"]:
        return "finishing"
    if log["chunks_started"] or log["voices"]:
        return "making" if log["chunks_started"] else "voices"
    return "writing" if log["writing"] else "watching"


def line(returns: int, of: int, minutes: Optional[int], almost: bool, window: bool, loc: str) -> str:
    """One sentence for the cancel sheet (en or es): what stopping now returns and how close the video is."""
    if window:
        return i18n.t("cancel.line.window", loc, of=of)
    if minutes is None and not almost:
        return i18n.t("cancel.line.none" if returns <= 0 else "cancel.line.returns", loc, returns=returns, of=of)
    key = "cancel.line." + ("almost_" if almost else "time_") + ("none" if returns <= 0 else "returns")
    return i18n.t(key, loc, returns=returns, of=of, n=minutes if minutes is not None else 0)


def preview(item: Dict[str, Any], loc: str, cfg: Dict[str, Any], mac, now: Optional[float] = None) -> Dict[str, Any]:
    """The answer of `POST .../cancel {"preview": true}`: {returns_credits, keeps_credits, of_credits, stage, about_left_s, minutes, almost, line, token, staged, window, stages}. Nothing changes.
    The token binds the video, the attempt and `keeps_credits`; a cancel that carries it applies exactly that, or answers 409 `cancel_changed` with this preview made again."""
    from common import eta
    window = grace_mod.waiting(item)
    keep = keep_for(item, cfg)
    of = int(round(net_charged(item)))
    lv = eta.live(item, now, loc, cfg) if not window else {}
    left = (lv.get("left_s") or {}).get("expected") if lv else None
    returns = max(0, of - keep)
    body = {"v": str(item.get("video_id") or ""), "r": int(_num(item.get("retries"))), "k": keep}
    out = {"returns_credits": returns, "keeps_credits": keep, "of_credits": of, "stage": stage_name(item), "window": window, "staged": staged(item, cfg) or window,
           "about_left_s": int(left) if left is not None else None, "minutes": lv.get("minutes") if lv else None, "almost": bool(lv.get("almost")) if lv else False,
           "line": line(returns, of, lv.get("minutes") if lv else None, bool(lv.get("almost")) if lv else False, window, loc),
           "token": signed_token.make(TOKEN_DOMAIN, str(item.get("user_id") or ""), body, mac, ttl_s=TOKEN_TTL_S, now=now)}
    if keep or not window:
        out["stages"] = [{"key": s["key"], "credits": s["credits"], "due": s["due"], "started": s["started"]} for s in due_breakdown(item, cfg)["stages"]]
    return out


def token_keep(item: Dict[str, Any], token: Any, mac, now: Optional[float] = None) -> Tuple[Optional[int], str]:
    """(the credits the token says to keep, "ok") or (None, why): `malformed`, `tampered`, `other_account`, `other_video` (another video or another attempt)."""
    body, why = signed_token.read(TOKEN_DOMAIN, token, str(item.get("user_id") or ""), mac, now=now)
    if body is None:
        return None, why
    if body.get("v") != str(item.get("video_id") or "") or int(body.get("r", -1)) != int(_num(item.get("retries"))):
        return None, "other_video"
    return int(body["k"]), ("ok" if why == "ok" else "expired")   # an old token is still a statement of what the person saw: the caller compares its number with now


def detail(item: Dict[str, Any], keep: int, cfg: Dict[str, Any], window: bool) -> Dict[str, Any]:
    """What the receipt says about a stop: `{kind: window | staged | full, kept, returned, of, stage, stages: [{key, credits, due}]}` (kept on the row as `cancel_detail`)."""
    of = int(round(net_charged(item)))
    out: Dict[str, Any] = {"kind": "window" if window else ("staged" if staged(item, cfg) else "full"), "kept": int(keep), "returned": max(0, of - int(keep)), "of": of, "stage": stage_name(item)}
    if not window and staged(item, cfg):
        out["stages"] = [{"key": s["key"], "credits": s["credits"], "due": s["due"]} for s in due_breakdown(item, cfg)["stages"]]
    return out
