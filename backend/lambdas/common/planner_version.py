"""Which planner (the prompts and flow inside the Plan step) makes a video: `v2` (today's director) or `v3` (docs/ENGINE_V3_REVIEW_2026-11-29.md section 6, docs/ENGINE_V3_SWITCH.md).

Resolved ONCE, in the launcher (`resolve`), and then carried by the video: it is in the workflow input and in the stored request (so "Try again" re-plans with the same
planner), the Plan step reads it with `of_event`, and the plan and the video record are stamped with it. A video with no value is a v2 video, always: the stack default is
read only when a NEW video starts, never when an old one is planned again.

Precedence (first that gives an allowed value wins):
  1. the request's own `planner` option, only for testers (`unlimited` accounts where the stack allows them, or an admin-written `planner_beta` flag);
  2. the person's `planner` attribute in FLAGS_TABLE (written only with admin credentials, like `unlimited`);
  3. the stack default PLANNER_DEFAULT (`-c planner=v3` or stages.json "planner"), `v2` where nothing is set.
Nothing here can fail a video: an unreadable flags table is the same as no flags.
"""
import logging
import os
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

V2, V3 = "v2", "v3"
VERSIONS = (V2, V3)
DEFAULT = V2   # what a video with no value means, and what the stack uses when nothing is set


def clean(value: Any) -> Optional[str]:
    """`v2` or `v3` (any letter case, spaces ignored), else None. Never raises."""
    if isinstance(value, str) and value.strip().lower() in VERSIONS:
        return value.strip().lower()
    return None


def stack_default() -> str:
    return clean(os.environ.get("PLANNER_DEFAULT")) or DEFAULT


def flags_item(user_id: str) -> Dict[str, Any]:
    """The person's row in FLAGS_TABLE ({} when there is none, no table, or it cannot be read)."""
    table = os.environ.get("FLAGS_TABLE")
    if not table or not user_id:
        return {}
    try:
        import boto3
        return boto3.resource("dynamodb").Table(table).get_item(Key={"user_id": user_id}).get("Item") or {}
    except Exception:   # noqa: BLE001 - the switch is never a reason to fail a new video
        logger.warning("PLANNER_FLAGS_UNREADABLE")
        return {}


def is_tester(flags: Dict[str, Any]) -> bool:
    from common import wallet
    return (wallet.unlimited_allowed() and flags.get("unlimited") is True) or flags.get("planner_beta") is True


def resolve(user_id: str, requested: Any = None, flags: Optional[Dict[str, Any]] = None) -> str:
    """The planner for a NEW video. `requested` is the request's own value (already validated by the launcher); it only counts for testers. `flags` is for tests."""
    if flags is None:
        flags = flags_item(user_id)
    asked = clean(requested)
    if asked and is_tester(flags):
        return asked
    return clean(flags.get("planner")) or stack_default()


def of_event(event: Any) -> str:
    """The planner a stored value names; anything missing or unknown is v2."""
    if not isinstance(event, dict):
        return DEFAULT
    return clean(event.get("planner")) or DEFAULT
