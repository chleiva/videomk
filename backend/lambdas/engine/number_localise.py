"""R537 (docs/LANGUAGES.md "Numbers on screen"): every number the planner wrote as FREE TEXT for the screen is drawn the way the video's language writes it.

The German hero video (QA 6a84c0dd, 4 Dec 2026) drew "1.2 km³" over its last picture while the voice and the captions said "1,2": the stat card had become a big word
over a picture, and nothing applied the language's number format to that text. This module is the ONE place that does it for every scene type: at the end of the
timeline build it walks each scene's props and passes every drawn text field through `numfmt.localise_text` (separators only, never a digit; text that already
follows the language is unchanged; what cannot be decided is left as written and noted). The spoken text and the captions are never touched.

Which props are drawn text is said once here (`DISPLAY`: the nearest dict key of a string decides), and every scene type has an entry in `SCENES` saying whether it is
walked or why not; a test fails when a new scene type has no entry (tests/test_number_localise_r537.py).

Knob `number_localise_on` (common/ai_knobs.py, common/plans.py; stage default PLANS_NUMBER_LOCALISE_DEFAULT: "1" on QA, "0" in production until the lead flips it).
Off: nothing here runs and the timeline is byte for byte what it was. On: a timeline is changed only where a text did not follow its language, and the record
`number_localise` is written only when something was changed or noted.
"""
from typing import Any, Dict, List, Optional

from . import numfmt

KNOB = "number_localise_on"

# the prop keys whose string values (and the strings in their lists) are drawn on screen. A dict inside one is walked by its own keys again.
DISPLAY = frozenset("""title subtitle heading kicker label labels value note caption word date date_label points items sub tagline verdict name rows columns text detail
x_label y_label unit delta periods quadrants low high stages steps events series write focus_label overlay lt ch a b t k x_axis y_axis messages nodes edges stops
regions pins turns headlines example definition chart""".split())
# never walked, whatever their parent: machine fields, sync anchors (`say`: matched against the narration), media and sourcing records
SKIP = frozenset("""say id ids asset assets audio_key words_key credit ledger image_query clip_query clip_queries query pic_meta pic_caption url href src icon character cues
cuts photo photos speaker outlet style mode kind v""".split())

WALK = "walk"
# scene type -> (WALK, extra keys never touched for this type) | (None, why its text is not localised)
SCENES: Dict[str, tuple] = {
    "title": (WALK, ()), "bullets": (WALK, ()), "diagram": (WALK, ()), "chart": (WALK, ()), "timeline": (WALK, ()), "stat": (WALK, ()),
    "quote": (WALK, ()), "image": (WALK, ()), "clip": (WALK, ()), "gallery": (WALK, ()),
    "versus": (WALK, ()), "table": (WALK, ()), "ranking": (WALK, ()), "matrix": (WALK, ()), "flowchart": (WALK, ()), "sequence": (WALK, ()),
    "scale_compare": (WALK, ()), "pictogram": (WALK, ()), "bar_race": (WALK, ()), "pie": (WALK, ()), "area": (WALK, ()), "stacked": (WALK, ()),
    "scatter": (WALK, ()), "map": (WALK, ()), "headline": (WALK, ()), "dialogue": (WALK, ()), "icons": (WALK, ()), "annotated_image": (WALK, ()),
    "photo_collage": (WALK, ()), "photo_frame": (WALK, ()), "chapter_card": (WALK, ()), "presenter": (WALK, ()), "kinetic_text": (WALK, ()),
    "definition": (WALK, ()), "checklist": (WALK, ()), "steps": (WALK, ()), "funnel": (WALK, ()), "whiteboard": (WALK, ()),
    "counter": (WALK, ("value", "from")),   # value / from are machine form ('1250.5' + decimals): the scene formats them itself in the video's language (numfmt.format_number)
    "code": (None, "program text: a decimal point in code is syntax"),
    "equation": (None, "a formula: its notation is kept as written"),
    "vector_scene": (None, "a drawn scene, no text"),
    "slide": (None, "the creator's own slide, shown as it is"),
}


def _walk(obj: Any, display: bool, lang: str, spoken: str, skip: frozenset, path: str, changed: List[str], notes: List[Dict[str, Any]], scene: int) -> Any:
    if isinstance(obj, str):
        if not display:
            return obj
        new, why = numfmt.localise_text(obj, lang, spoken)
        if new != obj:
            changed.append(path)
        for w in why:
            notes.append({"scene": scene, "field": path, "note": w})
        return new
    if isinstance(obj, list):
        return [_walk(v, display, lang, spoken, skip, f"{path}[{i}]", changed, notes, scene) for i, v in enumerate(obj)]
    if isinstance(obj, dict):
        return {k: (v if k in skip else _walk(v, k in DISPLAY, lang, spoken, skip, f"{path}.{k}" if path else k, changed, notes, scene)) for k, v in obj.items()}
    return obj


def localise_scene(sc: Dict[str, Any], lang: str, index: int = 0) -> Dict[str, Any]:
    """One timeline scene, in place: its drawn text fields in the language's number format. -> {"changed": [paths], "notes": [...]}"""
    spec = SCENES.get(str(sc.get("type")), (WALK, ()))   # an unknown type is walked by the shared keys (the test makes sure no known type is missing)
    rec: Dict[str, Any] = {"changed": [], "notes": []}
    if spec[0] != WALK or not isinstance(sc.get("props"), dict):
        return rec
    spoken = " ".join(str(w[0]) for w in (sc.get("words") or []) if isinstance(w, (list, tuple)) and w)
    skip = SKIP | frozenset(spec[1])
    new = _walk(sc["props"], False, lang, spoken, skip, "", rec["changed"], rec["notes"], index)
    if rec["changed"]:
        sc["props"] = new
    return rec


def assign(scenes: List[Dict[str, Any]], lang: Optional[str]) -> Optional[Dict[str, Any]]:
    """Every scene of a timeline, in place. -> the record for the timeline (`number_localise`), or None when nothing was changed or noted (nothing is written then)."""
    lg = str(lang or "en")
    changed: List[str] = []
    notes: List[Dict[str, Any]] = []
    for i, sc in enumerate(scenes):
        r = localise_scene(sc, lg, i)
        changed += [f"{i}:{p}" for p in r["changed"]]
        notes += r["notes"]
    if not changed and not notes:
        return None
    return {"lang": lg, "changed": changed[:40], **({"notes": notes[:20]} if notes else {})}
