"""R337b, the PURE rules of the split layout: the format rule, the shortest recording it needs and its credits. No numpy, no Pillow, no ffmpeg: the quote, brief and launcher functions import this module
(their layers have neither), while the render code (engine/recording_split.py, numpy and Pillow) re-exports it. A test imports the whole quote path with numpy and Pillow blocked (tests/test_split_import_closure_r337b.py)."""
import math
from typing import Any, Dict, Optional, Sequence

from common import edit_split

MIN_SPLIT_S = 6.0                       # a shorter recording has nothing to explain: kept whole, with one line


def aspect_rule(asked: Any, layout: Any, orientation: Any, shapes: Sequence[str]) -> Optional[str]:
    """The frame of a recording-led video when the request SAYS something about it, else None (the form's shape, then the recording's own shape, decide: recording_plan.pick_aspect).

      * a shape read from the person's words or chosen in an answer (`orientation`: "landscape", "horizontal", "YouTube" / "vertical", "for TikTok" / "square") wins over the form's shape: the apps always
        send the form's own shape (9:16 for a phone that never chose), so the wish has to override it HERE, on the server;
      * a split layout is a landscape layout: 16:9, whatever the recording's own shape and the form say (the panel is cut from the recording, nothing is pillarboxed);
      * with neither, None: the form's shape stays, and a form that left the shape out gets the recording's own.
    `asked` is only used to say that a shape on offer is needed: a shape that is not on offer is never chosen."""
    ori = edit_split.clean_orientation(orientation)
    a = edit_split.ASPECT_OF.get(ori or "")
    if a and a in shapes:
        return a
    if edit_split.is_split(layout) and "16:9" in shapes:
        return "16:9"
    return None


def quote(duration_s: float, base_credits: int, boards_made: int = -1) -> Dict[str, Any]:
    """The credits of a split-layout video, by the supplement rule of engine/edit_director/pricing.py (the sketchboard side is "extra scenes"): the base stays one credit per started minute of the
    recording; the supplement is sized from the length alone (board cutaway renderer ready): 87 s -> 2 + 2 = 4, 1 min -> 1 + 2 = 3, 3 min -> 3 + 4 = 7, 5 min -> 5 + 6 = 11. Refunded in full when no board is
    made (`boards_made == 0`); nothing is added (and nothing charged) when the layout cannot be made (`boards_made == 0` at quote time is never known: that is the refund). -> {charge, base, supplement,
    refund_if_no_board, lines}; `lines` are keys of common/i18n (edit.split_*), the wording the app shows."""
    import importlib

    pricing = importlib.import_module(f"{__package__}.edit_director.pricing")   # the director's supplement rule, read as data (not a live decision of the director)

    sup = pricing.supplement_credits(float(duration_s), ["board_cutaway"])
    if boards_made == 0:
        sup = 0
    lines = ["edit.price_split_added"] if sup else ["edit.price_split_free"]
    return {"charge": int(base_credits) + sup, "base": int(base_credits), "supplement": sup, "refund_if_no_board": sup, "lines": lines}




def clean_face(v: Any) -> Optional[Dict[str, float]]:
    """The `face` of a source as the plan trusts it: shares in 0..1, a box that lies inside the picture, else None."""
    if not isinstance(v, dict):
        return None
    try:
        cx, cy, w, h = (float(v[k]) for k in ("cx", "cy", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(x) for x in (cx, cy, w, h)) or not (0.0 < w <= 1.0 and 0.0 < h <= 1.0 and 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0):
        return None
    if cx - w / 2 < -0.02 or cx + w / 2 > 1.02 or cy - h / 2 < -0.02 or cy + h / 2 > 1.02:
        return None
    out = {"cx": round(cx, 4), "cy": round(cy, 4), "w": round(w, 4), "h": round(h, 4)}
    n = v.get("n")
    if isinstance(n, int) and not isinstance(n, bool) and 0 < n <= 1000:
        out["n"] = n
    return out
