"""R364: the typed top-level request fields `cutout` (off | key | person) and `layout` (auto | split): the person's explicit choice for their own recording (docs/EDIT_FIELDS_R364.md). Pure: no model, no AWS.

They feed the SAME code the request check's typed `edit.cutout` / `edit.layout` feed (edit_split.clean_cutout / clean_layout, the route, the quote lines, refunds, the Experimental flag). They are NOT the check's
`edit` object: a client still cannot send `edit` (the launcher drops it); these two are validated enums, overlaid on the check's reading by `overlay`.
PRECEDENCE: an explicit `cutout` key|person and `layout` split WIN over what the request check inferred from the words. `off` / `auto` / absent are "no choice": they change nothing (not stored, not fingerprinted,
and they do not veto what the words said). Both apply only when a recording (a video) is attached; otherwise they are ignored with one plain note and never charged.
A split layout chosen here also keeps the recording as the video (spine recording). A cut-out alone is only made on a split layout (chosen here or read from the words); without one it is ignored with a note."""
from typing import Any, Dict, Optional, Tuple

from common import edit_intent, edit_split, i18n

CUTOUT_VALUES = ("off", "key", "person")
LAYOUT_VALUES = ("auto", "split")


class Invalid(ValueError):
    """A bad `cutout` or `layout` value (a 400 with the allowed values)."""


def parse(body: Any) -> Dict[str, str]:
    """{"cutout": "key"|"person", "layout": "split"} for what the person chose; `off`, `auto` and absent leave the key out (so a request that chooses nothing is exactly today's). Raises `Invalid`."""
    out: Dict[str, str] = {}
    if not isinstance(body, dict):
        return out
    for field, allowed, default in (("cutout", CUTOUT_VALUES, "off"), ("layout", LAYOUT_VALUES, "auto")):
        raw = body.get(field)
        if raw is None:
            continue
        if not isinstance(raw, str) or raw not in allowed:
            raise Invalid(f"'{field}' must be one of: " + ", ".join(allowed))
        if raw != default:
            out[field] = raw
    return out


def overlay(edit: Optional[Dict[str, Any]], choice: Dict[str, str], has_recording: bool) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """(the edit intent with the person's choice laid over the check's reading, a note key or None). `edit` is the check's typed reading (or None). Nothing chosen: (edit, None)."""
    if not choice:
        return edit, None
    if not has_recording:
        return edit, edit_intent.NOTE_FIELDS_NO_RECORDING
    e: Dict[str, Any] = dict(edit_intent.clean(edit) or {})
    note = None
    if choice.get("layout") == "split":
        e["layout"] = e["layout"] if edit_split.is_split(e.get("layout")) else edit_split.DEFAULT_SIDE   # the side the words asked for is kept; no side: the left one
        e["spine"] = "recording"   # a split layout IS the person's recording beside a board
    if choice.get("cutout") in ("key", "person"):
        if edit_split.is_split(e.get("layout")) and edit_intent.wants_recording(e):
            e["cutout"] = choice["cutout"]
        else:
            note = edit_intent.NOTE_CUTOUT_NEEDS_SPLIT
    return edit_intent.clean(e) if e else edit, note


def applied(choice: Dict[str, str], route: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """The part of the choice that really shaped a recording route (the quote and Create both compute this from the same route)."""
    if not choice or not route or route.get("route") != edit_intent.ROUTE_RECORDING:
        return {}
    out: Dict[str, str] = {}
    if choice.get("layout") == "split" and edit_split.is_split(route.get("layout")):
        out["layout"] = "split"
    if choice.get("cutout") and edit_split.clean_cutout(route.get("cutout")) == choice["cutout"] and edit_split.is_split(route.get("layout")):
        out["cutout"] = choice["cutout"]
    return out


def price_key(choice: Dict[str, str], route: Optional[Dict[str, Any]]) -> str:
    """The text added to the quote's price inputs (so the price token / fingerprint binds to the person's choice and a changed choice is re-reviewed, R340); "" when no choice shaped the route (today's fingerprint)."""
    return ";".join(f"{k}={v}" for k, v in sorted(applied(choice, route).items()))


def capabilities(loc: str) -> Dict[str, Any]:
    """`capabilities.cutout` and `capabilities.layout` for the Create settings sheet."""
    from common import experimental
    exp = set(experimental.cutouts())
    return {
        "cutout": {"param": "cutout", "default": "off", "title": i18n.t("cap.cutout.title", loc), "note": i18n.t("cap.cutout.note", loc), "needs_recording": True,
                   "options": [{"id": "key", "label": i18n.t("cap.cutout.key", loc), "note": i18n.t("cap.cutout.key_note", loc), "experimental": "key" in exp},
                               {"id": "person", "label": i18n.t("cap.cutout.person", loc), "note": i18n.t("cap.cutout.person_note", loc), "experimental": "person" in exp},
                               {"id": "off", "label": i18n.t("cap.cutout.off", loc), "note": i18n.t("cap.cutout.off_note", loc), "experimental": False}]},
        "layout": {"param": "layout", "default": "auto", "title": i18n.t("cap.layout.title", loc), "note": i18n.t("cap.layout.note", loc), "needs_recording": True,
                   "options": [{"id": v, "label": i18n.t(f"cap.layout.{v}", loc), "note": i18n.t(f"cap.layout.{v}_note", loc)} for v in LAYOUT_VALUES]},
    }
