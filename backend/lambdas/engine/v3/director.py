"""Planner v3 entry point. WP0 ships the switch inert: `direct` is v2's `direct`, unchanged, so a video planned with `planner=v3` is made exactly like a v2 video until the
staged director lands here (WP3). Same signature and same result as engine.director.direct."""
from typing import Any, Dict

from .. import director as v2_director


def direct(prompt: str, **kwargs: Any) -> Dict[str, Any]:
    return v2_director.direct(prompt, **kwargs)
