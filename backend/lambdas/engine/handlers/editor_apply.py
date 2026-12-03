"""POST /users/{user_id}/videos/{video_id}/edits  {base_rev, ops[], mode: "preview"|"final", quote?, price_token?}

Validates the operations, writes a new plan revision, and starts the edit workflow (which re-makes only what changed).
With an empty `ops` list it re-renders the current revision (e.g. to turn an approved preview into the final video).

R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 3), all behind knobs read by the launcher function (common/edit_pricing.py), off by default:
  * the total-length rule: an edit that would make the video longer than its plan or a sane growth of the original answers 400 `edit_too_long` (nothing is written);
  * `quote: true` is a dry run: nothing is written or started; the answer carries `edit_quote` {credits, lines, rounding, total, token, limits, chargeable} for a Publish (mode "final") of these ops;
  * a Publish that is chargeable carries that `price_token`: the credits are taken (ledger `c-e-<video>-<n>`) before anything starts and given back if the edit cannot start or fails (`edit_failed_handler`).
    Without a token, 409 `edit_quote_required` (with the quote); with a number below what is due now, 409 `price_changed`; too few credits, 402 `insufficient_credits`. A preview is always free.
When the stack has no such function, or it cannot be reached, the edit goes on exactly as before: free, no rule.
"""
import json
import logging
import os
import time
from typing import Any, Dict

import boto3
from botocore.exceptions import ClientError

from common import i18n, usage
from common.http import json_response

from .. import awsio, edit_gate, edit_progress, edits, fix_word, plan as plan_mod
from .editor_common import load_owned_video

STALE_EDIT_S = 45 * 60
EDIT_DAILY_LIMIT = int(os.environ.get("EDIT_DAILY_LIMIT", "60"))
_sfn = boto3.client("stepfunctions")


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    raw = event.get("body")
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise edits.EditError("body must be a JSON object")
    return data


def _tz(event: Dict[str, Any]) -> Any:
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    tz = str(headers.get("x-timezone") or "").strip()
    return tz if 1 <= len(tz) <= 40 and all(ch.isalnum() or ch in "/_+-" for ch in tz) else None


def _facts(item: Dict[str, Any], current: Dict[str, Any]) -> Any:
    """The facts of this edit against the plan the video was last PUBLISHED and PAID for (the later of the last final render and the last paid Publish), and the numbers the length rule needs. None when
    the plans cannot be read (the edit then goes on as before)."""
    try:
        base_rev = max(int(item.get("edit_paid_rev") or 0), int(item.get("final_rev") or 0), 1)
        pfx = awsio.prefix(item["video_id"])
        base = awsio.get_json(f"{pfx}plan_r{base_rev}.json")
        original = awsio.get_json(f"{pfx}plan_r1.json") if base_rev != 1 else base
        return edit_gate.facts(base, current, original)
    except Exception:   # noqa: BLE001 - never block an edit because a plan file of an old video is missing
        logging.warning("EDIT_FACTS_UNAVAILABLE video=%s", item.get("video_id"), exc_info=True)
        return None


def _quote_view(q: Any, loc: str) -> Dict[str, Any]:
    """What the app shows before Publish: {credits, lines, rounding, total, token, chargeable, limits, credit_scale, pricing_on}; zero and no token where edits are free."""
    q = q or {}
    return {"credits": int(q.get("credits") or 0), "lines": q.get("lines") or [], "rounding": q.get("rounding") or 0, "total": int(q.get("total") or 0), "token": q.get("token"), "chargeable": bool(q.get("chargeable")),
            "limits": q.get("limits"), "credit_scale": q.get("credit_scale"), "pricing_on": bool((q.get("limits") or {}).get("pricing_on"))}


def _charge_refusal(got: Dict[str, Any], rev: int, loc: str) -> Dict[str, Any]:
    err = got.get("error")
    if err == "insufficient_credits":
        return json_response(402, {"code": "insufficient_credits", "message": i18n.t("create.credits_needed", loc, needed=got.get("needed"), balance=got.get("balance")), "balance": got.get("balance"), "needed": got.get("needed"),
                                   **({"plan": got["plan"], "reason": got.get("reason")} if got.get("plan") else {}), "rev": rev})
    code = "edit_quote_required" if err == "quote_required" else "price_changed"
    q = _quote_view(got.get("quote"), loc)
    return json_response(409, {"code": code, "message": i18n.t("edit.price_changed" if code == "price_changed" else "edit.quote_required", loc, credits=q["credits"]), "credits": q["credits"], "edit_quote": q, "rev": rev,
                               **({"quoted": got["quoted"]} if got.get("quoted") is not None else {})})


def _give_back(user_id: str, video_id: str, paid: Dict[str, Any], reason: str) -> None:
    """The credits of a Publish that did not start: back, once (the row has no record of them yet: the call carries it)."""
    if paid:
        edit_gate.call({"edit_op": "refund", "user_id": user_id, "video_id": video_id, "reason": reason, "record": paid})


# ------------------------------------------------------------------------------------------------ R406: fix a word (docs/FIX_A_WORD_R406.md)
FIX_CODES = {"fix_word_not_found": 404, "fix_word_nothing_to_undo": 409, "fix_word_too_long": 422, "fix_word_invalid": 422}
POLLY_USD_PER_CHAR = 0.00003   # generative voice list price (docs/COST_LEVERS_2026-11-28.md): only used to SHOW the cost of re-voicing a line


def _fix_op(body: Dict[str, Any]) -> Any:
    """The single fix-a-word op of a body (`fix_word` or `fix_word_undo`), or None. A body that mixes it with other ops is refused later (400)."""
    ops = body.get("ops") if isinstance(body, dict) else None
    if isinstance(ops, list) and ops and all(isinstance(o, dict) and o.get("op") in (fix_word.OP, fix_word.OP_UNDO) for o in ops):
        return ops[0] if len(ops) == 1 else ops
    return None


def _wants_fix(event: Dict[str, Any]) -> bool:
    try:
        raw = event.get("body")
        data = json.loads(raw) if isinstance(raw, str) else raw
        return _fix_op(data) is not None
    except (ValueError, TypeError):
        return False


def _fix_error(e: "fix_word.FixWordError", cur_rev: int, loc: str) -> Dict[str, Any]:
    status = FIX_CODES.get(e.code, 400)
    return json_response(status, {"code": e.code, "message": i18n.t("fixword." + e.code[len("fix_word_"):], loc), "rev": cur_rev, **e.data})


def _keep_audio(old: Dict[str, Any], new: Dict[str, Any], ids: Any, pfx: str) -> int:
    """A change of capitals only sounds the same: the audio of the line is kept (copied to the name its new text gives, so the beat step finds it in the cache and only measures the word times again). -> lines kept."""
    kept = 0
    old_by = {b["id"]: b for b in old.get("beats") or [] if isinstance(b, dict) and "id" in b}
    for b in new.get("beats") or []:
        o = old_by.get(b.get("id")) if isinstance(b, dict) else None
        if not o or b.get("id") not in ids or b.get("narration") == o.get("narration") or b.get("silent"):
            continue
        try:
            oh, nh = plan_mod.tts_hash(old, o), plan_mod.tts_hash(new, b)
            if oh == nh:
                kept += 1
                continue
            head = awsio.head(f"{pfx}audio/{oh}.wav")
            if not head or not (head.get("Metadata") or {}).get("duration"):
                continue
            if not awsio.head(f"{pfx}audio/{nh}.wav"):
                awsio.put_bytes_meta(f"{pfx}audio/{nh}.wav", awsio.get_bytes(f"{pfx}audio/{oh}.wav"), "audio/wav", dict(head["Metadata"]))
            kept += 1
        except Exception:   # noqa: BLE001 - the line is then spoken again (cents), never a failed fix
            logging.warning("FIX_WORD_KEEP_AUDIO_FAILED beat=%s", b.get("id"), exc_info=True)
    return kept


def _revoice(old: Dict[str, Any], new: Dict[str, Any], ids: Any, pfx: str) -> Dict[str, Any]:
    """The lines whose text the voice is given again (their audio is not in the bucket under the new text): {lines, chars, usd}."""
    old_by = {b["id"]: b for b in old.get("beats") or [] if isinstance(b, dict) and "id" in b}
    lines = chars = 0
    for b in new.get("beats") or []:
        o = old_by.get(b.get("id")) if isinstance(b, dict) else None
        if not o or b.get("id") not in ids or b.get("silent") or b.get("narration") == o.get("narration"):
            continue
        try:
            if plan_mod.tts_hash(new, b) == (o.get("media") or {}).get("tts_hash") or awsio.head(f"{pfx}audio/{plan_mod.tts_hash(new, b)}.wav"):
                continue
        except Exception:   # noqa: BLE001
            pass
        lines += 1
        chars += len(str(b.get("narration") or ""))
    return {"lines": lines, "chars": chars, "usd": round(chars * POLLY_USD_PER_CHAR, 4)}


def _fix_quote_view(q: Any) -> Dict[str, Any]:
    """What the sheet says about the price of this fix: {free: no credits, free_left: free fixes still left on this video (after this one), free_per_video}."""
    f = (q or {}).get("fix_word") or {}
    return {"free": bool(f.get("free", True)), "free_per_video": int(f.get("free_per_video", 0)), "free_left": int(f.get("free_left", 0)), "fixes_done": int(f.get("done", 0))}


def _fix_log(item: Dict[str, Any], report: Dict[str, Any], rev: int, now: int) -> str:
    """The row's own record of the fixes of this video: [{w, r, rev, n, at}] (the last 10): which words the speech recogniser got wrong (the lead's metadata). Only the person's own words about their own video."""
    try:
        old = json.loads(item.get("fix_word_log") or "[]")
    except ValueError:
        old = []
    old = [e for e in old if isinstance(e, dict)][-9:]
    return json.dumps(old + [{"w": report.get("wrong"), "r": report.get("right"), "rev": int(rev), "n": int(report.get("total") or 0), "at": int(now)}], ensure_ascii=False, separators=(",", ":"))


def _fix_facts(item: Dict[str, Any], base_plan: Dict[str, Any], current: Dict[str, Any], new_plan: Dict[str, Any], undo: bool) -> Any:
    """The price facts of a fix: what a beat plan makes again (as for any edit) plus `fix_word` {done: fixes already published on this video, undo}; a recording-led plan makes no scene again (its text is
    drawn in the chunks that hold it: the price is the fix price alone, common/pricing.edit_price)."""
    fw = {"done": int(item.get("fix_word_n") or 0), "undo": bool(undo)}
    if new_plan.get("kind") == "recording":
        from .. import format_options
        secs = float(new_plan.get("duration") or 0.0)
        return {"scenes_remade": 0, "scenes_voice": 0, "scenes_added": 0, "scenes_total": 0, "look_all": False, "added_s": 0.0, "now_s": secs, "published_s": secs, "original_s": secs,
                "resolution": str(format_options.frame_of(new_plan).get("resolution") or "1080p"), "fix_word": fw}
    f = _facts(item, new_plan)
    return None if f is None else {**f, "fix_word": fw}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    item, err = load_owned_video(event, allow_recording=_wants_fix(event))
    if err:
        return err
    video_id, user_id = item["video_id"], item["user_id"]
    loc = i18n.pick_locale(event)
    try:
        body = _body(event)
        mode = body.get("mode", "preview")
        if mode not in ("preview", "final"):
            raise edits.EditError("mode must be 'preview' or 'final'")
        base_rev = body.get("base_rev")
        if base_rev is None and _fix_op(body) is not None:   # R406: a recording-led video has no editor screen to read `rev` from: the preview answers with it and the confirm sends it back; a first call without it works on the current revision
            base_rev = int(item.get("rev", 1))
        if isinstance(base_rev, bool) or not isinstance(base_rev, int):
            raise edits.EditError("base_rev is required")
    except edits.EditError as e:
        return json_response(400, {"message": str(e)})

    cur_rev = int(item.get("rev", 1))
    if base_rev != cur_rev:
        return json_response(409, {"message": i18n.t("edit.stale", loc), "rev": cur_rev})

    ops = body.get("ops") or []
    price_token = body.get("price_token") if isinstance(body.get("price_token"), str) else None
    quote_only = body.get("quote") is True
    new_rev, plan_key, new_plan = cur_rev, item["plan_key"], None
    fix = _fix_op(body)   # R406: "a word or name is wrong": wrong -> right everywhere it is text; the same edit path re-renders only the chunks whose text changed
    fix_report: Dict[str, Any] = {}
    fix_cur: Dict[str, Any] = {}
    if fix is not None:
        if isinstance(fix, list):
            return json_response(400, {"message": "a word fix is one operation on its own"})
        if mode != "final" and mode != "preview":
            return json_response(400, {"message": "mode must be 'preview' or 'final'"})
        try:
            fix_cur = awsio.get_json(plan_key)
            if fix.get("op") == fix_word.OP_UNDO:
                src = fix_word.undo_source(fix_cur)
                new_plan = fix_word.undone(awsio.get_json(f"{awsio.prefix(video_id)}plan_r{src}.json"), fix_cur)
                fix_report = {"undo": True, "from_rev": src, "total": 0, "places": {}}
            else:
                new_plan, fix_report = fix_word.apply(fix_cur, fix.get("wrong"), fix.get("right"))
                fix_word.with_from_rev(new_plan, cur_rev)
                ids = set(fix_report.get("beats") or [])
                if fix_report.get("kind") == "beats" and ids:
                    pfx0 = awsio.prefix(video_id)
                    fix_report["audio_kept"] = _keep_audio(fix_cur, new_plan, ids, pfx0) if (fix_report["spoken_same"] and not quote_only) else 0
                    fix_report["revoice"] = _revoice(fix_cur, new_plan, ids, pfx0) if not fix_report["spoken_same"] else {"lines": 0, "chars": 0, "usd": 0.0}
        except fix_word.FixWordError as e:
            return _fix_error(e, cur_rev, loc)
        new_rev = cur_rev + 1
    elif ops:
        try:
            new_plan, _ = edits.apply_ops(awsio.get_json(plan_key), ops)
        except edits.EditError as e:
            return json_response(400, {"message": str(e)})
        new_rev = cur_rev + 1
    elif mode == "final" and item.get("final_rev") == cur_rev and not quote_only:
        return json_response(409, {"message": i18n.t("edit.already_rendered", loc), "rev": cur_rev})

    # R264: the total-length rule and the price of a Publish, from the plan as last published and paid for. None = no pricing function on this stack, or it was unreachable: the edit goes on as it always did.
    q, facts = None, None
    if os.environ.get("EDIT_PRICING_FN"):
        facts = (_fix_facts(item, new_plan, fix_cur, new_plan, fix_report.get("undo") is True) if fix is not None else _facts(item, new_plan if new_plan is not None else awsio.get_json(plan_key)))
        q = edit_gate.call({"edit_op": "quote", "user_id": user_id, "video_id": video_id, "rev": new_rev, "mode": mode, "facts": facts}) if facts is not None else None
    if q is not None and q.get("ok") is False:
        return json_response(400, {"code": q.get("code") or "edit_too_long", "message": i18n.t(q.get("key") or "edit.too_long_growth", loc, **(q.get("params") or {})), "limits": q.get("limits"), "rev": cur_rev})
    if quote_only:   # a dry run: nothing is written, nothing is charged, nothing starts
        return json_response(200, {"rev": cur_rev, "mode": mode, "edit_quote": _quote_view(q, loc), **({"fix_word": {**fix_report, **_fix_quote_view(q)}} if fix is not None else {})})

    if new_plan is not None:
        plan_key = f"{awsio.prefix(video_id)}plan_r{new_rev}.json"
        awsio.put_json(plan_key, new_plan)

    try:
        usage.consume(f"edit:{user_id}", limit=EDIT_DAILY_LIMIT)
    except usage.QuotaExceeded:
        return json_response(429, {"message": i18n.t("edit.daily_limit", loc), "rev": cur_rev}, {"Retry-After": "3600"})

    paid: Dict[str, Any] = {}
    seq = int(item.get("edit_seq") or 0) + 1
    if mode == "final" and q is not None and q.get("chargeable"):
        got = edit_gate.call({"edit_op": "charge", "user_id": user_id, "video_id": video_id, "rev": new_rev, "mode": "final", "facts": facts, "token": price_token, "seq": seq,
                              "ctx_event": edit_gate.context_event(event), "tz": _tz(event)})
        if got is not None and got.get("error"):
            return _charge_refusal(got, cur_rev, loc)
        if got is not None and got.get("charged"):
            paid = {"credits": int(got["charged"]), "takes": got.get("takes") or [], "mid": got.get("mid"), "seq": seq, "rev": new_rev}

    now = int(time.time())
    fix_set, fix_vals = "", {}
    if fix is not None and mode == "final" and fix_report.get("undo") is not True:   # the metadata the lead reads (which words the recogniser misses) and the count of free fixes; a failed render takes the count back (edit_failed_handler)
        log = _fix_log(item, fix_report, new_rev, now)
        fix_set = ", fix_word_n = if_not_exists(fix_word_n, :fz) + :fone, fix_word_rev = :fwrev, fix_word_log = :flog"
        fix_vals = {":fz": 0, ":fone": 1, ":fwrev": new_rev, ":flog": log}
    try:  # optimistic lock: same rev, and no live render in progress
        boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
            Key={"video_id": video_id},
            UpdateExpression="SET #rev = :new, plan_key = :pk, edit_state = :rendering, edit_mode = :mode, edit_started_at = :now, edit_prog = :prog" + (", edit_paid_rev = :nrev, edit_charge = :chg, edit_seq = :seq" if paid else "") + fix_set + " REMOVE edit_error, edit_rd",
            ConditionExpression="#rev = :base AND (attribute_not_exists(edit_state) OR edit_state <> :rendering OR edit_started_at < :stale)",
            ExpressionAttributeNames={"#rev": "rev"},
            ExpressionAttributeValues={":new": new_rev, ":pk": plan_key, ":rendering": "RENDERING", ":mode": mode, ":now": now, ":base": cur_rev, ":stale": now - STALE_EDIT_S, ":prog": edit_progress.initial(now),
                                       **({":nrev": new_rev, ":chg": json.dumps(paid, separators=(",", ":")), ":seq": seq} if paid else {}), **fix_vals},
        )
    except ClientError as e:
        _give_back(user_id, video_id, paid, "failed")
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return json_response(409, {"message": i18n.t("edit.busy", loc), "rev": cur_rev})
        raise
    try:
        _sfn.start_execution(
            stateMachineArn=os.environ["EDIT_STATE_MACHINE_ARN"],
            name=f"{video_id}-r{new_rev}-{mode}-{now}"[:80],
            input=json.dumps({"user_id": user_id, "video_id": video_id, "plan_key": plan_key, "rev": new_rev, "mode": mode}),
        )
    except Exception:
        from generate_video.db import set_attributes

        set_attributes(video_id, {"edit_state": "FAILED", "edit_error": "START_FAILED"}, remove=["edit_charge", "edit_paid_rev"] if paid else None)
        _give_back(user_id, video_id, paid, "failed")   # R264: a Publish that could not start costs nothing
        return json_response(500, {"message": i18n.t("edit.render_failed", loc)})
    if fix is not None and fix_report.get("undo") is not True and fix.get("remember") is True and mode == "final":   # "Remember this spelling for my future videos": only when the toggle was on (common/my_spellings.py)
        try:
            from common import my_spellings
            my_spellings.add(user_id, fix_report["wrong"], fix_report["right"], now)
            fix_report["remembered"] = True
        except Exception:   # noqa: BLE001 - the fix is made; the saved spelling can be added again
            logging.warning("FIX_WORD_REMEMBER_FAILED video=%s", video_id, exc_info=True)
            fix_report["remembered"] = False
    if fix is not None:
        logging.info("FIX_WORD video=%s rev=%s mode=%s undo=%s places=%s paid=%s", video_id, new_rev, mode, fix_report.get("undo") is True, fix_report.get("total"), paid.get("credits", 0) if paid else 0)   # the words themselves are in the row's fix_word_log, not in the log
    return json_response(202, {"rev": new_rev, "mode": mode, "message": "render started", **({"charged": paid["credits"]} if paid else {}), **({"fix_word": fix_report} if fix is not None else {})})
