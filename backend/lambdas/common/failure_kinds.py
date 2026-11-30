"""What a failed video may do next (R199, docs/COST_CAP_AND_FALLBACK_2026-11-29.md "R199"): one deterministic table from the failure code to a KIND, and one pure function that turns a video row into
what the apps show: `can_retry`, `retry_kind`, `user_message`. The server uses the SAME verdict to refuse a retry or a resume that cannot succeed (no workflow, no charge), so an old app that still
shows the button gets a clear answer instead of burning money.

Kinds
  resume_ok  it stopped part of the way for a reason that is probably temporary (a timeout, a throttled model, a crashed function): "Continue" picks up from the stored plan, at no charge.
  retryable  something about this request or its data went wrong (a bad plan, an unexpected value, a permission): another go may differ, but it is tried ONCE more at most (`after`).
  terminal   nothing the person can do here helps: the hard cost cap, a refused first-video gate, media that cannot be used, the same error again after a resume, the resumes used up,
             an unknown code after two attempts. The person is told what happened and what to do.

`retry_kind` (what the apps offer): "continue" (resume), "try_again" (a new attempt of the same request), "edit" (change the request or choose other media and send it again), "none".
`can_retry` is true only for "continue" and "try_again".

Pure functions of the item and the environment; `recovery.card_fields` puts the answer in the list and in the single-video answer, the retry and resume routes use `verdict` to refuse.
"""
import hashlib
import json
import os
import re
from typing import Any, Dict, NamedTuple, Optional

from . import i18n

RESUME_OK, RETRYABLE, TERMINAL = "resume_ok", "retryable", "terminal"
CONTINUE, TRY_AGAIN, EDIT, NONE = "continue", "try_again", "edit", "none"
AFTER = 2   # an unknown or data/permission failure is terminal once this many attempts failed (the first run counts)


class Entry(NamedTuple):
    kind: str
    message: str            # i18n key of the text shown for this code
    retry_kind: str = ""    # for a terminal entry: what to offer instead ("edit" or "none")
    after: Optional[int] = None   # attempts after which a non-terminal entry becomes terminal (None: only the resume and retry limits apply)


# -------------------------------------------------------------------------------------------- the table
# Exact failure codes (the error name Step Functions gives MarkFailed: the Lambda's exception class, or a States.* / Lambda.* name, or the guard's execution status).
_INTERNAL = "fail.internal"
CODES: Dict[str, Entry] = {
    # terminal: nothing a retry can change
    "CostHardCapExceeded": Entry(TERMINAL, "fail.cost_hard", NONE),   # (a long-video job over its own cap says `fail.lv_cost` instead: lv/jobs.py)
    "FirstVideoGateFailed": Entry(TERMINAL, "plan.fv.gate_failed", EDIT),
    "GateFailed": Entry(TERMINAL, "plan.fv.gate_failed", EDIT),
    "NothingUsable": Entry(TERMINAL, "fail.media", EDIT),          # every clip was left out and the request had nothing else to be made from (prepare_media)
    "ClipNotPrepared": Entry(TERMINAL, "fail.media", EDIT),
    "ClipDropped": Entry(TERMINAL, "fail.media", EDIT),            # an attached clip is not in the plan that was about to be rendered
    # long-video summarization (lv stack, R189): none of these helps by trying again as it is
    "LvPlanLimit": Entry(TERMINAL, "fail.lv_limit", EDIT),         # longer than the plan allows (re-checked by the probe step against what was charged)
    "LvUnreadable": Entry(TERMINAL, "fail.lv_unreadable", EDIT),   # not a video, no video track, or unreadable
    "LvSourceMissing": Entry(TERMINAL, "fail.lv_expired", EDIT),   # the original is gone (7 days) or was never uploaded
    "LvLibrarySourceMissing": Entry(TERMINAL, "fail.lv_library_gone", EDIT),   # R237: the My media video was deleted while the job ran (or the key was not the person's own library original)
    "LvBlocked": Entry(TERMINAL, "fail.lv_blocked", EDIT),         # the safety check stopped the request or the words of the chosen parts (the same check as the normal create flow)
    # resume_ok: stopped part of the way, probably temporary
    "States.Timeout": Entry(RESUME_OK, "fail.continue"),
    "States.TaskFailed": Entry(RESUME_OK, "fail.continue"),
    "States.Runtime": Entry(RESUME_OK, "fail.continue"),
    "Sandbox.Timedout": Entry(RESUME_OK, "fail.continue"),
    "FinalizeTimeout": Entry(RESUME_OK, "fail.continue", after=AFTER),   # R201: finalize ran out of time; the segments are cached, a resume redoes only probe/plan/mark/finalize; the same signature again is terminal
    "Runtime.ExitError": Entry(RESUME_OK, "fail.continue"),
    "Runtime.OutOfMemory": Entry(RESUME_OK, "fail.continue", after=AFTER),   # a function that ran out of memory will do so again
    "ReadTimeoutError": Entry(RESUME_OK, "fail.continue"),
    "ConnectTimeoutError": Entry(RESUME_OK, "fail.continue"),
    "EndpointConnectionError": Entry(RESUME_OK, "fail.continue"),
    "ConnectionError": Entry(RESUME_OK, "fail.continue"),
    "ThrottlingException": Entry(RESUME_OK, "fail.continue"),
    "TooManyRequestsException": Entry(RESUME_OK, "fail.continue"),
    "ServiceUnavailable": Entry(RESUME_OK, "fail.continue"),
    "ServiceUnavailableException": Entry(RESUME_OK, "fail.continue"),
    "InternalServerException": Entry(RESUME_OK, "fail.continue"),
    "ModelTimeoutException": Entry(RESUME_OK, "fail.continue"),
    "ModelErrorException": Entry(RESUME_OK, "fail.continue"),
    "TTSError": Entry(RESUME_OK, "fail.continue"),                 # the speech provider
    "WebSearchError": Entry(RESUME_OK, "fail.continue"),
    "FetchError": Entry(RESUME_OK, "fail.continue"),
    "TIMED_OUT": Entry(RESUME_OK, "fail.continue"),                # the execution guard: the 45-minute limit
    "ABORTED": Entry(RESUME_OK, "fail.continue"),
    "START_FAILED": Entry(RESUME_OK, "fail.continue"),
    "CostCapExceeded": Entry(RESUME_OK, "fail.continue"),          # a video that failed on the single cap before R199: its cap is higher now, it can finish
    # retryable, once more at most: the request or its data, or a permission
    "AccessDenied": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "AccessDeniedException": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "UnauthorizedOperation": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "ValidationException": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "ValueError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "KeyError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "TypeError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "IndexError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "AttributeError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "AssertionError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "RuntimeError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "JSONDecodeError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "V3Failure": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "PhotosLost": Entry(RETRYABLE, "fail.photos_lost", after=AFTER),   # R255: every photo of the request was gone when the Plan step read it (our fault, not the person's): "Try again" gives them back from the library / the kept copies
    "SchemaRejected": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "ResolveError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "ReviewUnreadable": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "ImageError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
    "GenError": Entry(RETRYABLE, _INTERNAL, after=AFTER),
}
UNKNOWN = Entry(RETRYABLE, _INTERNAL, after=AFTER)   # a code the table does not know: once more, then terminal
CODE_PREFIXES = (("Lambda.", Entry(RESUME_OK, "fail.continue")),)   # Lambda.ServiceException, Lambda.TooManyRequestsException, ...


def clean_code(code: Any) -> str:
    """The error NAME only (the leading run of letters, digits, dots and underscores): a code that ever carried a message after its name is not read past it."""
    m = re.match(r"[A-Za-z_][A-Za-z0-9_.]{0,59}", str(code or "").strip())
    return m.group(0).rstrip(".") if m else "UNKNOWN"


def classify(code: Any) -> Entry:
    name = clean_code(code)
    if name in CODES:
        return CODES[name]
    for prefix, entry in CODE_PREFIXES:
        if name.startswith(prefix):
            return entry
    return UNKNOWN


def is_terminal_code(code: Any) -> bool:
    """For the steps that decide whether to try a failure again by themselves (recovery `decide`): a terminal code is never tried again, not even once."""
    return classify(code).kind == TERMINAL


_VOLATILE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|\d+(?:\.\d+)?")


def signature(err: Any) -> str:
    """The identity of a failure: the error type and message with request ids, times and counts removed (a Lambda timeout carries a new RequestId every time: the same failure must look the same)."""
    err = err if isinstance(err, dict) else {}
    cause = str(err.get("Cause", ""))
    try:
        c = json.loads(cause)
        cause = f"{c.get('errorType', '')}|{c.get('errorMessage', '')}" if isinstance(c, dict) else cause
    except ValueError:
        pass
    return hashlib.sha1(f"{err.get('Error', '')}|{_VOLATILE.sub('#', cause)[:200]}".encode("utf-8")).hexdigest()[:12]


# -------------------------------------------------------------------------------------------- the verdict
class Verdict(NamedTuple):
    kind: str            # resume_ok | retryable | terminal
    can_retry: bool
    retry_kind: str      # continue | try_again | edit | none
    message_key: str
    reason: str          # why (for the logs and the tests): the code, or same_error_after_resume | resumes_exhausted | repeated_failure | retry_limit | deck_used | not_failed

    @property
    def terminal(self) -> bool:
        return self.kind == TERMINAL


def _int(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def max_resumes() -> int:
    return _int(os.environ.get("MAX_VIDEO_RESUMES", "3"))


def max_retries() -> int:
    return _int(os.environ.get("MAX_VIDEO_RETRIES", "3"))


def recovery_on() -> bool:
    return os.environ.get("VIDEO_RECOVERY", "") == "1"


def continuable(item: Dict[str, Any]) -> bool:
    """Something to continue from: the stored plan, or (R210, the Plan step failed) the planner's checkpoint, which `plan_handler` marks on the row before it starts."""
    return bool(item.get("plan_key") or item.get("plan_checkpoint"))


def is_deck(item: Dict[str, Any]) -> bool:
    return bool(item.get("deck") or str(item.get("stage") or "").startswith("deck"))   # a presentation video: its deck was used up, it cannot be run again


def verdict(item: Dict[str, Any]) -> Verdict:
    """What may be done with this video now. FAILED: from the failure code, the attempts so far and the signature of the last failure. CANCELLED: a new attempt, as before. Anything else: nothing
    (COMPLETE has nothing to retry, REJECTED is a safety decision, a video being made is not stopped)."""
    status = str(item.get("status") or "")
    retries, resumes = _int(item.get("retries")), _int(item.get("resumes"))
    deck = is_deck(item)
    if status == "CANCELLED":
        ok = retries < max_retries() and not deck
        return Verdict(RETRYABLE, ok, TRY_AGAIN if ok else NONE, "", "cancelled")
    if status == "REJECTED":
        return Verdict(TERMINAL, False, NONE, "retry.rejected", "rejected")
    if status != "FAILED":
        return Verdict(RETRYABLE, False, NONE, "", "not_failed")
    code = clean_code(item.get("failure_code"))
    entry = classify(code)
    attempts = 1 + retries + resumes
    reason = ""
    if entry.kind == TERMINAL:
        reason = code
    elif item.get("failure_sig") and item.get("failure_sig") == item.get("resumed_from_sig"):
        reason = "same_error_after_resume"   # the resume ran the same step again and it failed the same way: continuing does not help
    elif entry.after and attempts >= entry.after:
        reason = "repeated_failure"
    elif continuable(item) and resumes >= max_resumes() and recovery_on():
        reason = "resumes_exhausted"
    elif retries >= max_retries() and not (continuable(item) and recovery_on() and resumes < max_resumes()):
        reason = "retry_limit"
    if reason:
        if entry.kind == TERMINAL:
            return Verdict(TERMINAL, False, entry.retry_kind or NONE, entry.message, reason)
        return Verdict(TERMINAL, False, NONE, "fail.repeated" if reason in ("same_error_after_resume", "repeated_failure") else "fail.tried_enough", reason)
    can_continue = bool(recovery_on() and continuable(item) and resumes < max_resumes() and code != "FirstVideoGateFailed")
    if can_continue:
        return Verdict(entry.kind, True, CONTINUE, entry.message if entry.kind == RESUME_OK else "fail.continue", code)
    if deck:
        return Verdict(TERMINAL, False, EDIT, "retry.deck_used", "deck_used")
    if retries < max_retries():
        return Verdict(entry.kind, True, TRY_AGAIN, entry.message if entry.message == "fail.photos_lost" else "fail.try_again", code)
    return Verdict(TERMINAL, False, NONE, "fail.tried_enough", "retry_limit")


def charged(item: Dict[str, Any]) -> bool:
    try:
        return float(item.get("credits_charged") or 0) > 0 and not item.get("refunded")
    except (TypeError, ValueError):
        return False


def message(item: Dict[str, Any], v: Verdict, locale: Optional[str] = None) -> str:
    """The friendly text for a failed video, in the person's language. "You were not charged" is said only when it is true (the failed attempt was refunded)."""
    if not v.message_key:
        return ""
    text = i18n.t(v.message_key, locale)
    if v.message_key in ("fail.internal", "fail.cost_hard", "fail.repeated", "fail.tried_enough", "fail.try_again", "fail.continue", "fail.media", "fail.photos_lost") and not charged(item):
        text += " " + i18n.t("fail.not_charged", locale)
    if v.terminal and v.retry_kind == NONE and v.message_key in ("fail.internal", "fail.cost_hard", "fail.repeated", "fail.tried_enough"):
        text += " " + i18n.t("fail.nothing_to_do", locale)
    return text


def card_fields(item: Dict[str, Any], locale: Optional[str] = None) -> Dict[str, Any]:
    """The three fields every failed (and cancelled, and rejected) video carries in the list and in the single-video answer: `can_retry`, `retry_kind`, `user_message` (the last one only where
    there is something to say). Old apps ignore them."""
    status = str(item.get("status") or "")
    if status not in ("FAILED", "CANCELLED", "REJECTED"):
        return {}
    v = verdict(item)
    out: Dict[str, Any] = {"can_retry": v.can_retry, "retry_kind": v.retry_kind}
    text = message(item, v, locale) if status != "CANCELLED" else ""
    if text:
        out["user_message"] = text
    return out


def refusal(item: Dict[str, Any], locale: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """None when a retry or a resume of this video may go ahead; else the body of the 409 the routes answer with (nothing is started or charged)."""
    if str(item.get("status") or "") != "FAILED":
        return None
    v = verdict(item)
    if not v.terminal:
        return None
    return {"code": "not_retryable", "message": message(item, v, locale), "can_retry": False, "retry_kind": v.retry_kind, "reason": v.reason}
