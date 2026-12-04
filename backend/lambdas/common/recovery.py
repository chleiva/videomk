"""Video recovery (docs/VIDEO_RECOVERY_2026-11-29.md): which failed videos can continue from where they stopped, and what the apps are told.

A failed video is resumable when its plan is stored (everything after the plan is rebuilt from cached files, no model call) and fewer than MAX_RESUMES resumes were used.
Pure functions of the item and the environment, so the list, the single-video answer, the capabilities and the resume route agree.
"""
import json
import os
from typing import Any, Dict, Optional

from . import failure_kinds

MAX_RESUMES = int(os.environ.get("MAX_VIDEO_RESUMES", "3"))
MAKING = ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION")
STAGES = ("planning", "producing", "finishing")


def enabled() -> bool:
    return os.environ.get("VIDEO_RECOVERY", "") == "1"


def resumes_used(item: Dict[str, Any]) -> int:
    return int(item.get("resumes") or 0)


def continuable(item: Dict[str, Any]) -> bool:
    """There is something to continue from: the stored plan (everything after it), or the planner's checkpoint (the Plan step itself failed: engine/v3/checkpoint.py, R210)."""
    return failure_kinds.continuable(item)


def resumable(item: Dict[str, Any]) -> bool:
    """FAILED, a stored plan, resumes left, and a continue that can plausibly succeed (R199: not the hard cost cap, not the same error again after a resume, not an unknown error after two attempts: common/failure_kinds.py)."""
    return bool(enabled() and str(item.get("status") or "") == "FAILED" and continuable(item) and resumes_used(item) < MAX_RESUMES and item.get("failure_code") not in ("FirstVideoGateFailed", "GateFailed")   # a video the first-video gate refused is not continued (R196)
                and failure_kinds.verdict(item).retry_kind == failure_kinds.CONTINUE)


def failed_stage(item: Dict[str, Any]) -> str:
    stage = str(item.get("failed_stage") or "")
    if stage in STAGES:
        return stage
    return "producing" if item.get("plan_key") else "planning"


def status_fields(item: Dict[str, Any]) -> Dict[str, Any]:
    """What a FAILED item adds for the apps: {} where recovery is off."""
    if not enabled() or str(item.get("status") or "") != "FAILED":
        return {}
    return {"resumable": resumable(item), "failed_stage": failed_stage(item), "resumes_left": max(0, MAX_RESUMES - resumes_used(item)) if continuable(item) else 0,
            **({"gate_failed": True} if item.get("failure_code") == "FirstVideoGateFailed" else {})}   # R196: refused by the first-video gate (the credit is back); the apps say so and offer another idea


def capabilities() -> Dict[str, Any]:
    return {"available": True, "max_resumes": MAX_RESUMES} if enabled() else {"available": False}


def execution_name(item: Dict[str, Any]) -> str:
    """The workflow run that is making this video now: `<id>` first, `<id>-r<n>` after n retries, `-x<m>` appended after m resumes."""
    vid = str(item["video_id"])
    r, x = int(item.get("retries") or 0), resumes_used(item)
    return vid + (f"-r{r}" if r else "") + (f"-x{x}" if x else "")


PREVIEW_CHARS = 80


def preview_of(prompt: Any) -> str:
    """The first words of the person's request, whitespace collapsed, cut at a word end (about PREVIEW_CHARS), for a card that has no title."""
    text = " ".join(str(prompt or "").split())
    if len(text) <= PREVIEW_CHARS:
        return text
    cut = text[:PREVIEW_CHARS].rsplit(" ", 1)[0] or text[:PREVIEW_CHARS]
    return cut.rstrip(" ,.;:-") + "\u2026"


def title_or_preview(item: Dict[str, Any]) -> str:
    """What to call the video on a card: its title, else the preview stored at creation, else the first words of the prompt (older rows). Empty only when nothing was ever written."""
    return str(item.get("title") or "").strip() or str(item.get("prompt_preview") or "").strip() or preview_of(item.get("prompt"))


def charged(item: Dict[str, Any]) -> bool:
    """Is the person charged for this video right now? A failed, cancelled or rejected video was refunded; a resumed one is never charged again."""
    return float(item.get("credits_charged") or 0) > 0 and not item.get("refunded")


def requested(item: Dict[str, Any]) -> Dict[str, Any]:
    """The length and shape the person asked for, for the chip of a video that has no duration yet: {requested_minutes, requested_aspect} (only what the stored request says)."""
    try:
        opts = json.loads(item.get("request_json") or "{}").get("options") or {}
    except (ValueError, AttributeError):
        return {}
    out: Dict[str, Any] = {}
    if isinstance(opts.get("target_minutes"), (int, float)):
        out["requested_minutes"] = opts["target_minutes"]
    if isinstance(opts.get("aspect"), str):
        out["requested_aspect"] = opts["aspect"]
    return out


def card_fields(item: Dict[str, Any], locale: Optional[str] = None) -> Dict[str, Any]:
    """What every card needs to say what the video is: `title_or_preview`, `charged`, the recovery status of a failed one, what to do next (`can_retry`, `retry_kind`, `user_message`: R199,
    common/failure_kinds.py) and what was asked for while there is no duration yet."""
    return {"title_or_preview": title_or_preview(item), "charged": charged(item), **status_fields(item), **failure_kinds.card_fields(item, locale, say_charge=False), **(requested(item) if str(item.get("status") or "") != "COMPLETE" else {})}
