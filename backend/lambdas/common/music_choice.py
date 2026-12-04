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


def capabilities(loc: str, cfg: Any = None) -> Dict[str, Dict[str, Any]]:
    """`capabilities.music` and `capabilities.voice`, for the Create settings sheet. `voice.options` stays empty (older apps read it as "chosen for you"); the pickers
    of R476 / R477 are the added keys `voice.by_language`, `music.moods` and `music.tracks` (common/sound_choice.py)."""
    from common import sound_choice   # R476 / R477: the Voice and Music pickers add their keys (voices by language, moods, tracks); the keys above them are unchanged
    try:
        more = sound_choice.capabilities(loc, cfg)
    except Exception:   # noqa: BLE001 - the pickers never take the capabilities down: the rows stay as they were
        more = {"voice": {}, "music": {}}
    return {
        "music": {"param": "music", "default": DEFAULT, "title": i18n.t("cap.music.title", loc),
                  "options": [{"id": v, "label": i18n.t(f"cap.music.{v}", loc), "note": i18n.t(f"cap.music.{v}_note", loc)} for v in VALUES], **more["music"]},
        "voice": {"chosen_for_you": True, "options": [], "title": i18n.t("cap.voice.title", loc), "note": i18n.t("cap.voice.note", loc), **more["voice"]},
    }
