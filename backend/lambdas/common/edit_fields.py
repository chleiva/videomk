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
POLISH_VALUES = ("off", "on")
KEYS = ("cutout", "layout", "dub", "voice_polish", "voice_polish_tighten", "soften")   # the typed top-level fields (R364; `dub` R365; `voice_polish` and `voice_polish_tighten` R378; `soften` R392): every caller pops exactly these from the options


class Invalid(ValueError):
    """A bad `cutout` or `layout` value (a 400 with the allowed values)."""


def dub_languages() -> list:
    """R365: the languages a second voice can be made in on this stage = the languages a video may be made in (`engine/voices.enabled()`, server setting VIDEO_LANGUAGES)."""
    from common import look_choice
    return list(look_choice.stage_languages())


def parse(body: Any) -> Dict[str, str]:
    """{"cutout": "key"|"person", "layout": "split", "dub": "<language>"} for what the person chose; `off`, `auto` and absent leave the key out (so a request that chooses nothing is exactly today's). Raises `Invalid`."""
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
    raw = body.get("dub")   # R365: `off`, null or absent = no choice; else a language code of the stage's video languages
    if raw is not None:
        langs = dub_languages()
        if not isinstance(raw, str) or raw not in ["off"] + langs:
            raise Invalid("'dub' must be one of: " + ", ".join(["off"] + langs))
        if raw != "off":
            out["dub"] = raw
    for field in ("voice_polish", "voice_polish_tighten", "soften"):   # R392: `soften` on = "Soften skin" (Experimental, free; the strength is fixed at natural)   # R378: `off`, null or absent = no choice; `on` = "Polish my voice" (and, separately, "tighten pauses and fillers")
        raw = body.get(field)
        if raw is None:
            continue
        if not isinstance(raw, str) or raw not in POLISH_VALUES:
            raise Invalid(f"'{field}' must be one of: " + ", ".join(POLISH_VALUES))
        if raw == "on":
            out[field] = "on"
    return out


def _knob(name: str) -> bool:
    from common import plans
    return plans.config().get(name, plans.KNOBS[name][0]) is True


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
    if choice.get("dub"):   # R365: the second voice wins over the words' reading (its language replaces an inferred one); the recording stays the video
        e["dub"] = {"language": choice["dub"]}
        e["spine"] = "recording"
    if choice.get("voice_polish") == "on" and edit_intent.wants_recording(e) and _knob("voice_polish_enabled"):   # R378: only a video that keeps the recording has a voice to polish; the words alone never switch it on
        e["polish"] = True
    if choice.get("soften") == "on" and edit_intent.wants_recording(e) and _knob("soften_enabled"):   # R392: only a video that keeps the person's own recording has skin to soften; the words alone never switch it on
        e["soften"] = True
    if choice.get("voice_polish_tighten") == "on" and edit_intent.wants_recording(e) and _knob("voice_polish_tighten_enabled"):   # R378 slice 2: the existing clean cut (dead air and fillers: engine/recording_cut.py); a highlights cut the words asked for is kept as it is
        t = dict(e.get("trim") or {"mode": "clean"})
        if t.get("mode") == "clean":
            e["trim"] = {**t, "fillers": True}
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
    if choice.get("voice_polish") == "on" and route.get("polish") is True:   # R378: only when the route really makes it
        out["voice_polish"] = "on"
    if choice.get("soften") == "on" and route.get("soften") is True:   # R392: only when the route really makes it
        out["soften"] = "on"
    if choice.get("voice_polish_tighten") == "on" and (route.get("trim") or {}).get("mode") == "clean" and (route.get("trim") or {}).get("fillers") is True:
        out["voice_polish_tighten"] = "on"
    if choice.get("dub") and (route.get("dub") or {}).get("language") == choice["dub"]:   # only when the route really makes it (the stage knob `dub_enabled` is on)
        out["dub"] = choice["dub"]
    return out


def price_key(choice: Dict[str, str], route: Optional[Dict[str, Any]]) -> str:
    """The text added to the quote's price inputs (so the price token / fingerprint binds to the person's choice and a changed choice is re-reviewed, R340); "" when no choice shaped the route (today's fingerprint)."""
    return ";".join(f"{k}={v}" for k, v in sorted(applied(choice, route).items()))


def capabilities(loc: str) -> Dict[str, Any]:
    """`capabilities.cutout` and `capabilities.layout` for the Create settings sheet."""
    from common import experimental
    from common import plans
    exp = set(experimental.cutouts())
    person_on = plans.config().get("cutout_person_enabled", plans.KNOBS["cutout_person_enabled"][0]) is True   # R374 safety switch
    return {
        "cutout": {"param": "cutout", "default": "off", "title": i18n.t("cap.cutout.title", loc), "note": i18n.t("cap.cutout.note", loc), "needs_recording": True,
                   "options": [{"id": "key", "label": i18n.t("cap.cutout.key", loc), "note": i18n.t("cap.cutout.key_note", loc), "experimental": "key" in exp},
                               *([{"id": "person", "label": i18n.t("cap.cutout.person", loc), "note": i18n.t("cap.cutout.person_note", loc), "experimental": "person" in exp}] if person_on else []),
                               {"id": "off", "label": i18n.t("cap.cutout.off", loc), "note": i18n.t("cap.cutout.off_note", loc), "experimental": False}]},
        "dub": dub_capability(loc),
        "voice_polish": voice_polish_capability(loc),
        "soften": soften_capability(loc),
        "layout": {"param": "layout", "default": "auto", "title": i18n.t("cap.layout.title", loc), "note": i18n.t("cap.layout.note", loc), "needs_recording": True,
                   "options": [{"id": v, "label": i18n.t(f"cap.layout.{v}", loc), "note": i18n.t(f"cap.layout.{v}_note", loc)} for v in LAYOUT_VALUES]},
    }


def dub_capability(loc: str) -> Dict[str, Any]:
    """R365: `capabilities.dub`: the languages of a second voice (titles in EN and ES), the Experimental flag, and whether the stage makes it at all (`available`: the knob `dub_enabled`)."""
    from common import lang_names, plans
    cfg = plans.config()
    langs = dub_languages()
    return {"param": "dub", "default": "off", "title": i18n.t("cap.dub.title", loc), "note": i18n.t("cap.dub.note", loc), "needs_recording": True,
            "available": cfg.get("dub_enabled", plans.KNOBS["dub_enabled"][0]) is True, "experimental": cfg.get("dub_experimental", plans.KNOBS["dub_experimental"][0]) is True,
            "languages": [{"id": c, "title": lang_names.ENGLISH_NAME.get(c, c), "title_es": lang_names.SPANISH_NAME.get(c, c), "label": (lang_names.SPANISH_NAME if loc.startswith("es") else lang_names.ENGLISH_NAME).get(c, c)} for c in langs]}


def voice_polish_capability(loc: str) -> Dict[str, Any]:
    """R378: `capabilities.voice_polish`: the toggle "Polish my voice" (typed `voice_polish`: send `on` only when the person chose it), free (no credits), shown only with the person's own recording in the video. `available` follows the
    knob `voice_polish_enabled`; `tighten` is the separate, default-off slice (typed `voice_polish_tighten`, knob `voice_polish_tighten_enabled`, off until the owner decides)."""
    from common import plans
    cfg = plans.config()
    return {"param": "voice_polish", "default": "off", "title": i18n.t("cap.voice_polish.title", loc), "note": i18n.t("cap.voice_polish.note", loc), "needs_recording": True, "free": True,
            "available": cfg.get("voice_polish_enabled", plans.KNOBS["voice_polish_enabled"][0]) is True, "options": ["off", "on"],
            "tighten": {"param": "voice_polish_tighten", "default": "off", "title": i18n.t("cap.voice_polish.tighten_title", loc), "note": i18n.t("cap.voice_polish.tighten_note", loc), "needs_recording": True,
                        "available": cfg.get("voice_polish_tighten_enabled", plans.KNOBS["voice_polish_tighten_enabled"][0]) is True, "options": ["off", "on"]}}


def soften_capability(loc: str) -> Dict[str, Any]:
    """R392: `capabilities.soften`: the Experimental switch "Soften skin" (typed `soften`: send `on` only when the person chose it), free (no credits, no price change), shown only with the person's own recording in the video.
    `available` follows the knob `soften_enabled`; the strength is fixed at natural (0.5) on the server."""
    from common import plans
    cfg = plans.config()
    return {"param": "soften", "default": "off", "title": i18n.t("cap.soften.title", loc), "note": i18n.t("cap.soften.note", loc), "needs_recording": True, "free": True, "experimental": True,
            "available": cfg.get("soften_enabled", plans.KNOBS["soften_enabled"][0]) is True, "options": ["off", "on"]}
