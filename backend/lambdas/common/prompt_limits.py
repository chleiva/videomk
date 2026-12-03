"""R407: the ONE place the length of the request text ("prompt") is decided. No AWS, no models.

Before: 2,000 characters, written in sf_launcher, intake, plan_handler and the API Gateway request model, and again in each app. Now: the runtime knob `prompt_max_chars` (plans knobs, default 10,000,
range 2,000..50,000; the environment variable PROMPT_MAX_CHARS overrides it, for tests and emergencies), published in GET /users/{user}/capabilities as `prompt_max_chars`; the apps read it there (the
built-in number is only the fallback of an older server). The API edge keeps only the hard ceiling `MAX_ALLOWED` (a test ties the two together).
The same module holds the paste threshold, knob `paste_to_file_chars` (default 5,000, env PASTE_TO_FILE_CHARS): a longer paste becomes an attached text file in the composer (R407 slice C).
"""
import os
from typing import Optional

DEFAULT_MAX_CHARS = 10_000
MIN_ALLOWED, MAX_ALLOWED = 2_000, 50_000
DEFAULT_PASTE_CHARS = 5_000


def _env_int(name: str) -> Optional[int]:
    raw = os.environ.get(name, "")
    try:
        return int(raw) if raw else None
    except (TypeError, ValueError):
        return None


def _knob(name: str, default: int) -> int:
    try:
        from common import plans   # the runtime knobs (cached 60 s); on any trouble the default holds: a prompt check must never fail because of this
        return int(plans.config().get(name, default))
    except Exception:   # noqa: BLE001
        return default


def max_chars() -> int:
    """The longest request text in characters (after whitespace is collapsed). Clamped to MIN_ALLOWED..MAX_ALLOWED so a typo cannot switch the check off."""
    v = _env_int("PROMPT_MAX_CHARS")
    v = v if v is not None else _knob("prompt_max_chars", DEFAULT_MAX_CHARS)
    return max(MIN_ALLOWED, min(MAX_ALLOWED, v))


def paste_to_file_chars() -> int:
    """A paste longer than this becomes an attached text file in the composer. Always below `max_chars()`."""
    v = _env_int("PASTE_TO_FILE_CHARS")
    v = v if v is not None else _knob("paste_to_file_chars", DEFAULT_PASTE_CHARS)
    return min(max(1_000, min(MAX_ALLOWED, v)), max_chars())


def capabilities() -> dict:
    return {"prompt_max_chars": max_chars(), "paste_to_file_chars": paste_to_file_chars()}
