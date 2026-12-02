"""R363: the typed request field `music` ("auto" | "off") and its capabilities answer (`capabilities.music`, `capabilities.voice`). Pure: no model, no AWS, no network.
`auto` (or the field absent) is exactly today's behaviour: the planner chooses a track from the library when there is one. `off` is no background bed at all: narration, sound effects and the person's own sound.
Contract for the apps: docs/MUSIC_FLAG_R363.md. Typed values only: nothing here reads free text and nothing adds a prompt rule."""
from typing import Any, Dict

from common import i18n

VALUES = ("auto", "off")
DEFAULT = "auto"


class Invalid(ValueError):
    """A bad `music` value (a 400 with the allowed values)."""


def parse(body: Dict[str, Any]) -> Dict[str, Any]:
    """{"music": "off"} when the person turned the music off, else {} (absent and `auto` are left out, so a request that chooses nothing is stored and fingerprinted exactly as before). Raises `Invalid`."""
    raw = body.get("music") if isinstance(body, dict) else None
    if raw is None:
        return {}
    if not isinstance(raw, str) or raw not in VALUES:
        raise Invalid("'music' must be one of: " + ", ".join(VALUES))
    return {"music": raw} if raw == "off" else {}


def is_off(value: Any) -> bool:
    return value == "off"


def capabilities(loc: str) -> Dict[str, Dict[str, Any]]:
    """`capabilities.music` and `capabilities.voice`, for the Create settings sheet. The voice is chosen for you (no options yet)."""
    return {
        "music": {"param": "music", "default": DEFAULT, "title": i18n.t("cap.music.title", loc),
                  "options": [{"id": v, "label": i18n.t(f"cap.music.{v}", loc), "note": i18n.t(f"cap.music.{v}_note", loc)} for v in VALUES]},
        "voice": {"chosen_for_you": True, "options": [], "title": i18n.t("cap.voice.title", loc), "note": i18n.t("cap.voice.note", loc)},
    }
