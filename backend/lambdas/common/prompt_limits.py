"""R407: the ONE place the length of the request text ("prompt") is decided. Pure (no AWS, no models).

Before: 2,000 characters, written in sf_launcher, intake and plan_handler, and again in each app. Now: the server knob `PROMPT_MAX_CHARS` (default 10,000; clamped to 2,000..50,000 so a typo
cannot switch the check off), published in GET /users/{user}/capabilities as `prompt_max_chars`; the apps read it there (the built-in number is only the fallback of an older server).
The same module holds the paste threshold, `PASTE_TO_FILE_CHARS` (default 5,000): a longer paste becomes an attached text file (R407 slice C); also published (`paste_to_file_chars`).
"""
import os

DEFAULT_MAX_CHARS = 10_000
MIN_ALLOWED, MAX_ALLOWED = 2_000, 50_000
DEFAULT_PASTE_CHARS = 5_000


def _int_env(name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def max_chars() -> int:
    """The longest request text in characters (after whitespace is collapsed)."""
    return _int_env("PROMPT_MAX_CHARS", DEFAULT_MAX_CHARS, MIN_ALLOWED, MAX_ALLOWED)


def paste_to_file_chars() -> int:
    """A paste longer than this becomes an attached text file in the composer. Always below `max_chars()`."""
    return min(_int_env("PASTE_TO_FILE_CHARS", DEFAULT_PASTE_CHARS, 1_000, MAX_ALLOWED), max_chars())


def capabilities() -> dict:
    return {"prompt_max_chars": max_chars(), "paste_to_file_chars": paste_to_file_chars()}
