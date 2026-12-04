"""R341/R330: the typed request field `motion_style` ("calm" | "dynamic") and its capabilities answer (`capabilities.motion_style`). Pure: no model, no AWS, no network.
`calm` (or the field absent) is exactly today's video and stores nothing. `dynamic` is the beat-synced motion style (docs/DYNAMIC_MODE_TRENDS_R341.md): only where the runtime knob
`motion_dynamic_enabled` is on (`capabilities.motion_style.available`); a request for it while it is off is a 400, like a format that is not ready. `reduced_motion: true` (the app's accessibility
setting) forces calm: nothing is stored and a `dynamic` sent with it is ignored. No credit change: the dynamic style makes no paid call. Typed values only, no prompt rule."""
from typing import Any, Dict

from common import i18n

VALUES = ("calm", "dynamic")
DEFAULT = "calm"


class Invalid(ValueError):
    """A bad `motion_style` or `reduced_motion` value (a 400 with the allowed values)."""


class Unavailable(ValueError):
    """`dynamic` asked while the knob is off."""


def enabled(cfg: Any = None) -> bool:
    from common import plans

    cfg = plans.config() if cfg is None else cfg
    return cfg.get("motion_dynamic_enabled", plans.KNOBS["motion_dynamic_enabled"][0]) is True


def parse(body: Dict[str, Any], cfg: Any = None) -> Dict[str, Any]:
    """{"motion_style": "dynamic"} when the person picked it (and it is available and motion is not reduced), else {}. Raises `Invalid` / `Unavailable`."""
    if not isinstance(body, dict):
        return {}
    rm = body.get("reduced_motion")
    if rm is not None and not isinstance(rm, bool):
        raise Invalid("'reduced_motion' must be true or false")
    raw = body.get("motion_style")
    if raw is None:
        return {}
    if not isinstance(raw, str) or raw not in VALUES:
        raise Invalid("'motion_style' must be one of: " + ", ".join(VALUES))
    if raw == "calm" or rm is True:
        return {}
    if not enabled(cfg):
        raise Unavailable("motion_style_unavailable")
    return {"motion_style": "dynamic"}


def price_key(options: Dict[str, Any]) -> str:
    """The part of the price fingerprint for this choice (binds it into the price token): '' for calm, so every calm request keeps today's token."""
    return "motion=dynamic" if isinstance(options, dict) and options.get("motion_style") == "dynamic" else ""


def capabilities(loc: str, cfg: Any = None) -> Dict[str, Dict[str, Any]]:
    """`capabilities.motion_style` for the Create settings sheet: clients hide the row when `available` is false."""
    on = enabled(cfg)
    return {"motion_style": {"param": "motion_style", "available": on, "default": DEFAULT, "title": i18n.t("cap.motion.title", loc),
                             "options": [{"id": v, "label": i18n.t(f"cap.motion.{v}", loc), "note": i18n.t(f"cap.motion.{v}_note", loc)} for v in VALUES],
                             "reduced_motion_param": "reduced_motion",
                             # R530: the one case where Dynamic truly cannot apply: the device asks for reduced motion (the server then makes a calm video). Clients grey the Dynamic option out
                             # and show this note; every other case (cartoon, boards, a recording) gets a visible part of it, said in `dynamic_note` and in the delivery record
                             "disabled_when": ["reduced_motion"], "reduced_note": i18n.t("cap.motion.reduced_note", loc)}}
