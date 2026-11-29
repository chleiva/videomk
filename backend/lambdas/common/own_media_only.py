"""The `own_media_only` option (R194, docs/OWN_MEDIA_ONLY.md): a video made ONLY from the person's own photos and clips, with no stock photograph and no stock footage.

Resolved ONCE, in the launcher, then carried by the video (workflow input, `request_json` so "Try again" repeats it, the video item, the stored plan). Absent means the normal behaviour, always:
only the value True is ever written, so a video made without the option is recorded exactly as before.

Precedence (first that gives a value wins):
  1. the request's own `own_media_only` (a boolean). False is "not asked": it is not written, and the next two do not override an explicit false.
  2. the person's `own_media_only_default` in FLAGS_TABLE (admin-written, like `planner`), only when the request carries at least one own photo or clip.
  3. the stack default OWN_MEDIA_ONLY_DEFAULT ("1" turns it on), the same condition. Off where nothing is set.
Nothing here can fail a video.
"""
import os
from typing import Any, Dict, Optional

ON_WORDS = ("1", "true", "on", "yes")


def _truthy(v: Any) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ON_WORDS)


def stack_default() -> bool:
    return _truthy(os.environ.get("OWN_MEDIA_ONLY_DEFAULT"))


def resolve(requested: Any, flags: Optional[Dict[str, Any]], has_own_media: bool) -> bool:
    """True when the new video is made from the person's own media only. `requested`: the request's value (None when absent, else a boolean already checked by the launcher)."""
    if requested is False:
        return False
    if requested is True:
        return True
    if not has_own_media:
        return False
    return _truthy((flags or {}).get("own_media_only_default")) or stack_default()
