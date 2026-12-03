"""R426: the typed request field `visual_style` ("auto" | "editorial" | "documentary" | "social") and its capabilities answer (`capabilities.visual_style`). Pure: no model, no AWS, no network.
The engine side (what each style looks like, how `auto` is decided) is engine/visual_style.py; the plan is docs/VISUAL_QUALITY_R423.md section 3, the build log docs/STYLE_ROW_R426.md.

`auto` (or the field absent) stores nothing: the server decides from the aspect, the platform, the length and the content type, only where the knob `visual_style_on` is on. A named style is stored
as the person chose it and is never changed by the server. The field is price-neutral (no paid call) and is bound into the price token like `motion_style`, so a changed choice is re-quoted.
The knob off (production until the lead flips it): the field is accepted and has no effect, `capabilities.visual_style.available` is false and the apps hide the row (no 400: a client that
sent it before the knob went off keeps working). `reduced_motion: true` (the app's accessibility setting) is passed on to the plan: a style stays, its motion goes.
"""
from typing import Any, Dict

from common import i18n

VALUES = ("auto", "editorial", "documentary", "social")
DEFAULT = "auto"


class Invalid(ValueError):
    """A bad `visual_style` or `reduced_motion` value (a 400 with the allowed values)."""


def enabled(cfg: Any = None) -> bool:
    from common import plans

    cfg = plans.config() if cfg is None else cfg
    return cfg.get("visual_style_on", False) is True


def parse(body: Dict[str, Any]) -> Dict[str, Any]:
    """{"visual_style": "documentary"} when the person named a style; {"reduced_motion": True} when the app asked for reduced motion; else {}. `auto` and absent store nothing. Raises `Invalid`."""
    if not isinstance(body, dict):
        return {}
    out: Dict[str, Any] = {}
    rm = body.get("reduced_motion")
    if rm is not None and not isinstance(rm, bool):
        raise Invalid("'reduced_motion' must be true or false")
    raw = body.get("visual_style")
    if raw is not None:
        if not isinstance(raw, str) or raw not in VALUES:
            raise Invalid("'visual_style' must be one of: " + ", ".join(VALUES))
        if raw != DEFAULT:
            out["visual_style"] = raw
    if rm is True:
        out["reduced_motion"] = True
    return out


def price_key(options: Dict[str, Any]) -> str:
    """The part of the price fingerprint for this choice: '' for auto (every request that chooses nothing keeps today's token), 'vstyle=<id>' for a named style."""
    v = options.get("visual_style") if isinstance(options, dict) else None
    return f"vstyle={v}" if isinstance(v, str) and v in VALUES and v != DEFAULT else ""


def capabilities(loc: str, cfg: Any = None) -> Dict[str, Dict[str, Any]]:
    """`capabilities.visual_style` for the Create settings sheet: clients hide the row when `available` is false."""
    on = enabled(cfg)
    return {"visual_style": {"param": "visual_style", "available": on, "default": DEFAULT, "title": i18n.t("cap.vstyle.title", loc),
                             "options": [{"id": v, "label": i18n.t(f"cap.vstyle.{v}", loc), "note": i18n.t(f"cap.vstyle.{v}_note", loc)} for v in VALUES],
                             "reduced_motion_param": "reduced_motion"}}
