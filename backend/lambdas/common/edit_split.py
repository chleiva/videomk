"""R337, the typed `edit.layout` and `edit.orientation` of a request (docs/RECORDING_LED_SPLIT_R337.md). Pure: no model, no AWS, no network. `common/edit_intent.clean` calls `clean_into`.

  layout       "split_left" | "split_right": the person's recording is a panel on that side and a sketchboard that explains what is said fills the other side (landscape frame).
               The request check may also answer "split" (a layout with no side given): the side is then the left one. Anything else is dropped (None).
  orientation  "landscape" | "portrait" | "square": the shape the person's WORDS ask for ("landscape", "horizontal", "for YouTube", "vertical", "for TikTok", "square"). Structure only: it
               is a reading of a wish, never text; the engine decides what to do with it (`engine/recording_split.aspect_rule`).

A key is present only when it was said, so an edit object that never spoke of them is exactly what it was.
"""
import re
from typing import Any, Dict, Optional

SPLITS = ("split_left", "split_right")
LAYOUTS = SPLITS + ("full",)                      # full = the recording fills the frame (R338's answer "full screen")
ORIENTATIONS = ("landscape", "portrait", "square")
CUTOUTS = ("off", "key", "person")                # R344: `edit.cutout`: the person cut out of their own video's background and shown on black beside the board (docs/VIDEO_MATTING_R344.md)
DEFAULT_SIDE = "split_left"                       # a layout asked with no side: the recording on the left
LOOKS = ("paper", "night", "neon")                # R325/R331: the sketchboard's look; "paper" is today's studio paper
DEFAULT_LOOK = "paper"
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


# R512 (7, docs/QA_DEFECTS7_R512.md): the words that name a side of the frame, in the video languages. "Show what I say next to me" names none: the same words were read once as split_left and once as
# split_right (QA R510). The side the request check reads is kept only when the words name one; with no side word the layout's default side is used, so the same words always give the same side.
_SIDE_WORDS = re.compile(r"\b(left|right|izquierd[ao]s?|derech[ao]s?|gauche|droite|links|rechts|sinistra|destra|esquerd[ao]|direit[ao])\b", re.I)
_NOT_A_SIDE = re.compile(r"\b(?:all right|alright|right now|right away|right after|right before|right here|right there|(?:looks?|feels?|sounds?|just|exactly) right|the right (?:way|words?|tone|time|length|music)|get (?:it|this) right|"
                         r"left over|leftovers?|left out|left behind|left alone|nothing left|(?:is|are|was|were|have|has|I|we) left|derecho a|tiene derecho|derechos humanos)\b", re.I)


def names_side(text: Any) -> bool:
    """Do the words name a side of the frame (left or right, in en, es, fr, de, it, pt)? "All right", "right now", "the right words", "left over" are no side."""
    return bool(_SIDE_WORDS.search(_NOT_A_SIDE.sub(" ", str(text or ""))))


def settle_side(edit: Optional[Dict[str, Any]], text: Any) -> Optional[Dict[str, Any]]:
    """The request check's typed edit with the split side made stable: a split layout read from words that name no side is the default side (`DEFAULT_SIDE`, as the reading's own rule says: "split when no
    side is said"); with a side word the reading's side stands (it knows which of the two things goes where: "the sketch on the right" puts the recording on the left). Pure: no model."""
    if not isinstance(edit, dict) or edit.get("layout") not in SPLITS or edit["layout"] == DEFAULT_SIDE or names_side(text):
        return edit
    return {**edit, "layout": DEFAULT_SIDE}


def clean_orientation(v: Any) -> Optional[str]:
    s = v.strip().lower() if isinstance(v, str) else None
    s = {"horizontal": "landscape", "wide": "landscape", "vertical": "portrait", "tall": "portrait"}.get(s or "", s)
    return s if s in ORIENTATIONS else None


def clean_look(v: Any) -> Optional[str]:
    s = v.strip().lower() if isinstance(v, str) else None
    s = {"dark": "night", "slate": "night", "lightboard": "neon", "glass": "neon", "white": "paper"}.get(s or "", s)
    return s if s in LOOKS else None


def look_default(edit: Any = None, *, recording: bool = False) -> str:
    """The look CODE picks (R325). What the request said (`edit.look`: the typed field the request check fills from the person's words, or the director's own choice written into the same field) wins.
    Otherwise: neon for a recording whose person is cut out of their background (`edit.cutout`: person and board are then one scene on the same black), paper for everything else. A look that is
    not one of LOOKS is paper. Pure: no model."""
    e = edit if isinstance(edit, dict) else {}
    said = clean_look(e.get("look"))
    if said:
        return said
    return "neon" if recording and clean_cutout(e.get("cutout")) != "off" else DEFAULT_LOOK


def clean_cutout(v: Any) -> str:
    """The typed `edit.cutout`: "key" (a green or blue screen keyed out, no model), "person" (the person cut out of any background by a small segmentation model); anything else is "off" (the default)."""
    if v is True:   # the bool of the first R325 hook: a cut-out
        return "person"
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
    lk = clean_look(raw.get("look"))
    if lk:
        out["look"] = lk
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
