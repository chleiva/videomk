"""One goodwill refund per account for an experimental video (R277, docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md).

The owner's rule: an experimental look (today Cartoon, `experimental_looks`) may not be what the person hoped for. The FIRST time, the credits that video cost go back, once per account for
life. After that the style costs credits like any other. The wording to the person is in the apps; this module is the rule and the money.

Switch: `experimental_refund_on` (default OFF) and `experimental_refund_days` (default 14), plans knobs. Off: nothing is offered (no field in capabilities or in the video record) and the route
answers 409 `experimental_refund_off` with a polite sentence. Nothing here limits any refund the law or the stores give.

A video can be refunded when: it is the caller's, it FINISHED (COMPLETE), it is experimental now (the look it got is in the knob list), it was charged credits (> 0; unlimited and staff accounts
charge nothing), it finished less than `experimental_refund_days` ago, and the account never used the refund.

THE ONCE-ONLY GUARD is one DynamoDB transaction. In it, together: the record `XR#experimental` in the person's own wallet partition (conditional put: two taps or two devices, one wins; deleted with
the account), a claim per sign-in identity in the free-claims table (`x#` + HMAC of the normalised email / federated id, the same table, salt and retention as the free-allowance claims: a re-created
account with the same sign-in cannot get a second refund; salted hashes only, no account id), the credits back into the buckets they came from, the ledger return, and a mark on the video row
(`exp_refund_at`, `exp_refund_credits`; a condition: the video is still there and COMPLETE, so a delete that wins the race refunds nothing).

Where the credits go: each bucket the video took from gets its part back (plan credits to the plan bucket, bought credits to the bought bucket). A bucket that ended meanwhile (the 14 days can pass a
welcome, weekly or plan bucket's end) is replaced by a `refund` bucket valid 30 days (the ordinary 24 hour make-good would let a goodwill refund vanish overnight).

Ledger (R262): ONE return row of its own reason `experimental_refund` on the video's charge (the receipt lists it; `goodwill: true`), the video stays counted as made (no `videos -1` on the day counter).
Account deletion: the record sits in the wallet partition (deleted with it). The claim hashes stay, as the free-allowance ones do, on purpose.
"""
import calendar
import hashlib
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common import dropped_parts, experimental, free_grants, i18n, ledger, plans, wallet

logger = logging.getLogger()

SK = "XR#experimental"
REASON = "experimental_refund"
SUFFIX = "x"
MAKE_GOOD_DAYS = 30


class Refused(Exception):
    """A polite no: HTTP status, a machine `code`, the i18n key and its parameters."""

    def __init__(self, status: int, code: str, key: str, **params: Any):
        super().__init__(code)
        self.status, self.code, self.key, self.params = status, code, key, params


# ----------------------------------------------------------------------------- switches
def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    try:
        return bool((plans.config() if cfg is None else cfg).get("experimental_refund_on"))
    except Exception:   # noqa: BLE001 - a read problem means "not offered"
        return False


def days(cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        return max(1, int((plans.config() if cfg is None else cfg).get("experimental_refund_days", 14)))
    except (TypeError, ValueError):
        return 14


def _iso(epoch: Any) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(epoch)))


_MONTHS = {"en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
           "es": ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")}


def _date(epoch: Any, loc: str) -> str:
    t = time.gmtime(int(epoch))
    if loc in ("ko", "ja"):   # 4 Dec 2026 (docs/I18N_KO_JA_GLOSSARY.md "Numbers, dates, money"): 2026년 12월 4일, 2026年12月4日
        return f"{t.tm_year}년 {t.tm_mon}월 {t.tm_mday}일" if loc == "ko" else f"{t.tm_year}年{t.tm_mon}月{t.tm_mday}日"
    lang = "es" if loc == "es" else "en"
    return f"{t.tm_mday} {_MONTHS[lang][t.tm_mon - 1]} {t.tm_year}"


# ----------------------------------------------------------------------------- the account's record
def _wallet():
    return boto3.resource("dynamodb").Table(os.environ["WALLET_TABLE"])


def record(user: str, *, consistent: bool = True) -> Optional[Dict[str, Any]]:
    """The account's use of the refund: {"at": epoch, "credits": n, "video_id": id} or None."""
    it = _wallet().get_item(Key={"user_id": user, "sk": SK}, ConsistentRead=consistent).get("Item")
    if not it:
        return None
    return {"at": int(it.get("at") or 0), "credits": int(it.get("credits") or 0), "video_id": str(it.get("video_id") or "")}


def status(user: str, cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """`capabilities.experimental.refund`: None while the knob is off (the apps then offer and say nothing), else {"days": n, "used": {"at": ISO, "credits": n} | None}."""
    cfg = plans.config() if cfg is None else cfg
    if not enabled(cfg):
        return None
    rec = record(user, consistent=False)
    return {"days": days(cfg), "used": {"at": _iso(rec["at"]), "credits": rec["credits"]} if rec else None}


# ----------------------------------------------------------------------------- one video
def finished_at(item: Dict[str, Any]) -> int:
    """When the video first finished: the stamp written at the first render, else the last render, else the request time (older rows)."""
    for k in ("completed_at", "last_rendered_at"):
        if item.get(k):
            return int(item[k])
    try:
        return calendar.timegm(time.strptime(str(item.get("created_at")), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def returnable(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What the video's charge still holds: the breakdown, less what a late stop kept and what a dropped part already gave back."""
    try:
        breakdown = json.loads(item.get("charge") or "[]")
    except ValueError:
        return []
    if not isinstance(breakdown, list):
        return []
    breakdown = [x for x in breakdown if isinstance(x, dict) and x.get("sk") and int(x.get("n") or 0) > 0]
    if item.get("kept_credits"):
        breakdown = wallet._keep_back(breakdown, int(item["kept_credits"]))
    if item.get("parts_returned_takes"):
        breakdown = dropped_parts.minus(breakdown, item["parts_returned_takes"])
    return breakdown


def check(item: Optional[Dict[str, Any]], user: str, cfg: Dict[str, Any], now: float) -> Tuple[List[Dict[str, Any]], int]:
    """(the breakdown to return, the credits) for this video, or raises Refused. The order of the questions is the order a person would ask them."""
    if not item or str(item.get("user_id") or "") != user:
        raise Refused(404, "not_found", "retry.not_found")
    if item.get("exp_refund_at"):
        return [], int(item.get("exp_refund_credits") or 0)   # settled: the caller answers with the saved numbers (idempotent)
    if str(item.get("status") or "") != "COMPLETE":
        raise Refused(409, "not_finished", "xref.not_finished")
    if not experimental.features_of_item(item, cfg):   # R412: eligibility is read from the video's own record: the list of experimental features it really used. A client cannot make a video eligible
        raise Refused(409, "not_experimental", "xref.not_experimental")
    if item.get("refunded"):
        raise Refused(409, "nothing_to_return", "xref.nothing")
    breakdown = returnable(item)
    total = sum(int(x["n"]) for x in breakdown)
    if total <= 0:
        raise Refused(409, "nothing_to_return", "xref.nothing")
    if now - finished_at(item) > days(cfg) * 86400:
        raise Refused(409, "window_over", "xref.window_over", days=days(cfg))
    return breakdown, total


def of_item(item: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None, now: Optional[float] = None, loc: Optional[str] = None) -> Dict[str, Any]:
    """`experimental_refund` for the video record (list and single video), the part that depends on the VIDEO only:
    {"state": "refunded", "credits": n, "at": ISO} once it was refunded (a fact, shown whatever the knob says), {"state": "offer", "credits": n, "until": ISO} while this video could be refunded
    (the knob is on, the video qualifies, the window is open), else {}. Whether the ACCOUNT has used its one refund is `capabilities.experimental.refund.used`: an app offers only when both agree."""
    try:
        if not isinstance(item, dict):
            return {}
        if item.get("exp_refund_at"):
            return {"experimental_refund": {"state": "refunded", "credits": int(item.get("exp_refund_credits") or 0), "at": _iso(item["exp_refund_at"]),
                                            **({"features": _saved(item)} if _saved(item) else {})}}
        cfg = plans.config() if cfg is None else cfg
        if not enabled(cfg):
            return {}
        now = time.time() if now is None else now
        _, total = check(item, str(item.get("user_id") or ""), cfg, now)
        feats = experimental.features_of_item(item, cfg)
        return {"experimental_refund": {"state": "offer", "credits": total, "until": _iso(finished_at(item) + days(cfg) * 86400), **_words(feats, total, loc)}}
    except Refused:
        return {}
    except Exception:   # noqa: BLE001 - an offer is information: a problem never stops a video list
        logger.exception("EXPERIMENTAL_REFUND_OFFER_FAILED")
        return {}


# ----------------------------------------------------------------------------- the claims of the sign-in identity
def claim_keys(ctx: Optional[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    if not ctx or not os.environ.get("FREE_CLAIMS_TABLE"):
        return out
    if ctx.get("email"):
        out.append("x#" + free_grants.mac("xref-email", free_grants.normalise_email(ctx["email"])))
    if ctx.get("federated"):
        out.append("x#" + free_grants.mac("xref-federated", ctx["federated"]))
    return out


def _claimed(keys: List[str]) -> Optional[int]:
    """The epoch of an earlier use by another account of the same sign-in identity (a claim that has not expired), or None."""
    if not keys:
        return None
    t = free_grants.claims_table()
    now = int(time.time())
    for k in keys:
        it = t.get_item(Key={"pk": k}, ConsistentRead=True).get("Item")
        if it and int(it.get("ttl") or now + 1) >= now:
            try:
                return calendar.timegm(time.strptime(str(it.get("day")), "%Y-%m-%d"))
            except (TypeError, ValueError):
                return now
    return None


# ----------------------------------------------------------------------------- the refund
def _saved(item: Optional[Dict[str, Any]]) -> List[str]:
    """The features written on the video when it was refunded (R412); empty for a refund made before that."""
    v = (item or {}).get("exp_refund_features")
    return [str(x) for x in v] if isinstance(v, (list, tuple, set)) else []


def _words(feats: List[str], n: int, loc: Optional[str]) -> Dict[str, Any]:
    """R412: what the apps show, in the person's language, naming the REAL experimental feature(s) of THIS video: `features` (ids), `names` (the names), `body` (the sheet row), `confirm_body` (the dialog).
    Words only when the language is known (the single video and the list know it); the ids always ride."""
    out: Dict[str, Any] = {"features": list(feats)}
    if loc is not None and feats:
        names = experimental.names_text(feats, loc)
        count = len({experimental.feature_name(f, loc) for f in feats})
        out.update(names=names, body=i18n.t("xref.sheet_body", loc, names=names, n=count), confirm_body=i18n.t("xref.confirm_body", loc, names=names, n=count))
    return out


def _answer(rec_at: int, credits: int, item: Dict[str, Any], loc: str, *, already: bool, features: Optional[List[str]] = None) -> Dict[str, Any]:
    feats = features if features is not None else (_saved(item) or experimental.features_of_item(item))
    return {"ok": True, "already": already, "video_id": str(item.get("video_id")), "credits": credits, "at": _iso(rec_at), "used": {"at": _iso(rec_at), "credits": credits}, "features": list(feats),
            "message": i18n.t("xref.done", loc, credits=credits, look=experimental.names_text(feats, loc))}


def _refused_used(at: Optional[int], loc: str, item: Optional[Dict[str, Any]] = None) -> Refused:
    return Refused(409, "already_used", "xref.used" if at else "xref.used_undated", date=_date(at, loc) if at else "")


def preview(user: str, video_id: str, cfg: Optional[Dict[str, Any]] = None, now: Optional[float] = None, loc: str = "en", ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the refund would give back now (nothing changes); raises Refused for every reason it could not."""
    cfg = plans.config() if cfg is None else cfg
    now = time.time() if now is None else now
    if not enabled(cfg):
        raise Refused(409, "experimental_refund_off", "xref.off")
    item = _video(video_id)
    breakdown, total = check(item, user, cfg, now)
    rec = record(user)
    if rec:
        if rec["video_id"] == video_id:
            return {"ok": True, "available": False, "already": True, "credits": rec["credits"], "at": _iso(rec["at"])}
        raise _refused_used(rec["at"], loc, item)
    at = _claimed(claim_keys(ctx))
    if at is not None:
        raise _refused_used(at, loc, item)
    return {"ok": True, "available": True, "credits": total, "until": _iso(finished_at(item or {}) + days(cfg) * 86400), **_words(experimental.features_of_item(item, cfg), total, loc)}


def _video(video_id: str) -> Optional[Dict[str, Any]]:
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or None


def give_back(user: str, video_id: str, *, loc: str = "en", cfg: Optional[Dict[str, Any]] = None, now: Optional[float] = None, tz: Optional[str] = None,
               ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Refund the video's credits, once for the account. Returns the answer body; raises Refused. Safe to repeat: the same video again answers the same numbers with `already: true`, another
    video answers 409 `already_used`."""
    cfg = plans.config() if cfg is None else cfg
    now = time.time() if now is None else now
    if not enabled(cfg):
        raise Refused(409, "experimental_refund_off", "xref.off")
    keys = claim_keys(ctx)
    for _ in range(3):
        item = _video(video_id)
        breakdown, total = check(item, user, cfg, now)
        if not breakdown:   # this very video was refunded before: the saved numbers
            return _answer(int(item["exp_refund_at"]), total, item, loc, already=True)
        rec = record(user)
        if rec:
            if rec["video_id"] == video_id:
                return _answer(rec["at"], rec["credits"], item, loc, already=True)
            raise _refused_used(rec["at"], loc, item)
        at = _claimed(keys)
        if at is not None:
            raise _refused_used(at, loc, item)
        feats = experimental.features_of_item(item, cfg)
        if _write(user, item, breakdown, total, keys, cfg, now, tz, feats):
            logger.info("EXPERIMENTAL_REFUND_GIVEN user=%s video=%s credits=%d", hashlib.sha256(f"videomk-xref\0{user}".encode()).hexdigest()[:8], video_id, total)
            return _answer(int(now), total, item, loc, already=False, features=feats)
        # the transaction was cancelled: look again (another tap won, the video went, a bucket changed)
    raise Refused(409, "try_again", "xref.try_again")


def _write(user: str, item: Dict[str, Any], breakdown: List[Dict[str, Any]], total: int, keys: List[str], cfg: Dict[str, Any], now: float, tz: Optional[str],
           features: Optional[List[str]] = None) -> bool:
    """The one transaction. True when written, False when it was cancelled by a condition (the caller reads again)."""
    t = wallet._table()
    tn = t.name
    video_id = str(item["video_id"])
    buckets = ledger._all_buckets(user)
    by_sk = {b["sk"]: b for b in buckets}
    items: List[Dict[str, Any]] = [{"Put": {"TableName": tn, "Item": {"user_id": user, "sk": SK, "video_id": video_id, "credits": total, "at": int(now), **({"features": list(features)} if features else {})}, "ConditionExpression": "attribute_not_exists(sk)"}}]
    credited: List[Dict[str, Any]] = []
    for x in breakdown:
        n, b = int(x["n"]), by_sk.get(x["sk"])
        if b is not None and int(b["expires_at"]) > now:
            items.append({"Update": {"TableName": tn, "Key": {"user_id": user, "sk": x["sk"]}, "UpdateExpression": "SET remaining = remaining + :n",
                                     "ConditionExpression": "attribute_exists(sk) AND expires_at > :now", "ExpressionAttributeValues": {":n": n, ":now": int(now)}}})
            credited.append({"sk": x["sk"], "n": n, "kind": b.get("kind") or ledger.kind_of_bucket(x["sk"])})
        else:   # its bucket ended: a refund bucket that lasts 30 days, in the same transaction
            mg = wallet._bucket(user, "refund", n, int(now + MAKE_GOOD_DAYS * 86400), now)
            items.append({"Put": {"TableName": tn, "Item": mg}})
            credited.append({"sk": mg["sk"], "n": n, "kind": "refund"})
    ret = ledger.Return(REASON, video_id=video_id, attempt=int(item.get("retries") or 0), suffix=SUFFIX)
    charge_id = ret.resolved_charge_id()
    charge = ledger.find_charge(user, charge_id) if charge_id else None
    if ledger.enabled() or charge is not None:
        first = by_sk.get(breakdown[0]["sk"])
        led_items, _ = ledger.return_items(user, ret, n=total, credited=credited, all_buckets=buckets, now=now, tz=tz, charge=ledger.decode_row(charge) if charge else None,
                                           scale=int(first.get("credit_scale") or 1) if first is not None else None)
        items += led_items
    ttl = int(now + int(cfg.get("claim_retention_days", 730)) * 86400)
    for k in keys:
        items.append({"Put": {"TableName": os.environ["FREE_CLAIMS_TABLE"], "Item": {"pk": k, "kind": "x", "day": time.strftime("%Y-%m-%d", time.gmtime(now)), "n": 1, "ttl": ttl},
                              "ConditionExpression": "attribute_not_exists(pk) OR #t < :now", "ExpressionAttributeNames": {"#t": "ttl"}, "ExpressionAttributeValues": {":now": int(now)}}})
    items.append({"Update": {"TableName": os.environ.get("VIDEOS_TABLE", "Videos"), "Key": {"video_id": video_id}, "UpdateExpression": "SET exp_refund_at = :at, exp_refund_credits = :c" + (", exp_refund_features = :f" if features else ""),
                             "ConditionExpression": "user_id = :u AND #s = :done AND attribute_not_exists(exp_refund_at) AND attribute_not_exists(refunded)", "ExpressionAttributeNames": {"#s": "status"},
                             "ExpressionAttributeValues": {":at": int(now), ":c": total, ":u": user, ":done": "COMPLETE", **({":f": list(features)} if features else {})}}})
    try:
        wallet._tx(items)
        return True
    except ClientError as e:
        if wallet._cancelled(e):
            return False
        raise


# ----------------------------------------------------------------------------- the route
def route(user: str, video_id: str, body: Dict[str, Any], loc: str, *, tz: Optional[str] = None, ctx: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any]]:
    """The body of `POST .../videos/{id}/cancel` with `{"action": "experimental_refund"[, "preview": true]}` -> (status, body). Never raises."""
    try:
        if body.get("preview") is True:
            out = preview(user, video_id, loc=loc, ctx=ctx)
        else:
            out = give_back(user, video_id, loc=loc, tz=tz, ctx=ctx)
        return 200, out
    except Refused as e:
        return e.status, {"code": e.code, "message": i18n.t(e.key, loc, **e.params)}
    except ClientError:
        logger.exception("EXPERIMENTAL_REFUND_FAILED (AWS)")
        return 500, {"message": i18n.t("err.generic", loc)}
    except Exception:   # noqa: BLE001
        logger.exception("EXPERIMENTAL_REFUND_FAILED")
        return 500, {"message": i18n.t("err.generic", loc)}
