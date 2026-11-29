"""Does the planner write a TREATMENT before the beat sheet? `on` or `off` (docs/ENGINE_V3_TREATMENT.md).

Resolved ONCE, in the launcher (`resolve`), and then carried by the video: it is in the workflow input and in the stored request (so "Try again" plans the same way), the Plan step reads it with
`of_event`, and the video record and the plan are stamped with it. `off` is what "no value" means, always: only `on` is written, so nothing changes for a video made without the treatment, and the
stack default is read only when a NEW video starts, never when an old one is planned again.

Precedence (first that gives an allowed value wins):
  1. the request's own `treatment` option, only for testers (`unlimited` accounts where the stack allows them, or an admin-written `planner_beta` flag, which keeps its name);
  2. the person's `treatment` attribute in FLAGS_TABLE (written only with admin credentials, like `unlimited`);
  3. the stack default TREATMENT_DEFAULT (`-c treatment=on` or stages.json "treatment"), `off` where nothing is set.
Nothing here can fail a video.
"""
import logging
import os
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

ON, OFF = "on", "off"
VALUES = (OFF, ON)
DEFAULT = OFF   # what a video with no value means, and what the stack uses when nothing is set


def clean(value: Any) -> Optional[str]:
    """`on` or `off` (any letter case, spaces ignored), else None. Never raises."""
    if isinstance(value, str) and value.strip().lower() in VALUES:
        return value.strip().lower()
    return None


def flags_item(user_id: str) -> Dict[str, Any]:
    """The person's row in FLAGS_TABLE ({} when there is none, no table, or it cannot be read)."""
    table = os.environ.get("FLAGS_TABLE")
    if not table or not user_id:
        return {}
    try:
        import boto3
        return boto3.resource("dynamodb").Table(table).get_item(Key={"user_id": user_id}).get("Item") or {}
    except Exception:   # noqa: BLE001 - a switch is never a reason to fail a new video
        logger.warning("SWITCH_FLAGS_UNREADABLE")
        return {}


def is_tester(flags: Dict[str, Any]) -> bool:
    from common import wallet
    return (wallet.unlimited_allowed() and flags.get("unlimited") is True) or flags.get("planner_beta") is True


def stack_default() -> str:
    return clean(os.environ.get("TREATMENT_DEFAULT")) or DEFAULT


def resolve(user_id: str, requested: Any = None, flags: Optional[Dict[str, Any]] = None) -> str:
    """The treatment setting for a NEW video. `requested` is the request's own value (already validated by the launcher); it only counts for testers. `flags` is the person's row (read here when not given)."""
    if flags is None:
        flags = flags_item(user_id)
    asked = clean(requested)
    if asked and is_tester(flags):
        return asked
    return clean(flags.get("treatment")) or stack_default()


def of_event(event: Any) -> str:
    """The setting a stored value names; anything missing or unknown is off."""
    if not isinstance(event, dict):
        return DEFAULT
    return clean(event.get("treatment")) or DEFAULT
