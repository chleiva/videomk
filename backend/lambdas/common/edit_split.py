"""R337, the typed `edit.layout` and `edit.orientation` of a request (docs/RECORDING_LED_SPLIT_R337.md). Pure: no model, no AWS, no network. `common/edit_intent.clean` calls `clean_into`.

  layout       "split_left" | "split_right": the person's recording is a panel on that side and a sketchboard that explains what is said fills the other side (landscape frame).
               The request check may also answer "split" (a layout with no side given): the side is then the left one. Anything else is dropped (None).
  orientation  "landscape" | "portrait" | "square": the shape the person's WORDS ask for ("landscape", "horizontal", "for YouTube", "vertical", "for TikTok", "square"). Structure only: it
               is a reading of a wish, never text; the engine decides what to do with it (`engine/recording_split.aspect_rule`).

A key is present only when it was said, so an edit object that never spoke of them is exactly what it was.
"""
from typing import Any, Dict, Optional

SPLITS = ("split_left", "split_right")
LAYOUTS = SPLITS + ("full",)                      # full = the recording fills the frame (R338's answer "full screen")
ORIENTATIONS = ("landscape", "portrait", "square")
CUTOUTS = ("off", "key", "person")                # R344: `edit.cutout`: the person cut out of their own video's background and shown on black beside the board (docs/VIDEO_MATTING_R344.md)
DEFAULT_SIDE = "split_left"                       # a layout asked with no side: the recording on the left
ASPECT_OF = {"landscape": "16:9", "portrait": "9:16", "square": "1:1"}


def is_split(v: Any) -> bool:
    return clean_layout(v) in SPLITS


def clean_layout(v: Any) -> Optional[str]:
    s = v.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(v, str) else None
    if s in LAYOUTS:
        return s
    if s in ("split", "split_any", "split_screen", "side_by_side"):
        return DEFAULT_SIDE
    return None


def clean_orientation(v: Any) -> Optional[str]:
    s = v.strip().lower() if isinstance(v, str) else None
    s = {"horizontal": "landscape", "wide": "landscape", "vertical": "portrait", "tall": "portrait"}.get(s or "", s)
    return s if s in ORIENTATIONS else None


def clean_cutout(v: Any) -> str:
    """The typed `edit.cutout`: "key" (a green or blue screen keyed out, no model), "person" (the person cut out of any background by a small segmentation model); anything else is "off" (the default)."""
    s = v.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(v, str) else ""
    s = {"green_screen": "key", "chroma": "key", "chromakey": "key", "greenscreen": "key", "background_removal": "person", "remove_background": "person", "true": "person", "on": "person"}.get(s, s)
    return s if s in CUTOUTS else "off"


def clean_into(raw: Dict[str, Any], out: Dict[str, Any]) -> None:
    """Adds `layout`, `orientation`, `motion` and (R344) `cutout` to the cleaned edit intent `out` when `raw` says them."""
    lay = clean_layout(raw.get("layout"))
    if lay:
        out["layout"] = lay
    ori = clean_orientation(raw.get("orientation"))
    if ori:
        out["orientation"] = ori
    if isinstance(raw.get("motion"), bool):
        out["motion"] = raw["motion"]
    cut = clean_cutout(raw.get("cutout"))
    if cut != "off":   # R344: present only when asked (off is the default and stays absent)
        out["cutout"] = cut


def fields_of(state: Any) -> Dict[str, Any]:
    """What a route state or an edit intent says of them: {"layout": ..., "orientation": ...} (only what is set), cleaned again."""
    out: Dict[str, Any] = {}
    if isinstance(state, dict):
        clean_into(state, out)
    return out
