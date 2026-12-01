"""R326 (b) and (c): the typed `edit.grade` and `edit.overlays` of a request (docs/RECORDING_LED_FINISH_R326.md). Pure: no model, no AWS, no network. `common/edit_intent.clean` calls `clean_into`.

  grade     "auto" (the default: a small measured correction, none when the footage measures well), "none" (leave the picture as shot) or a named look: warm, cool, punchy, faded.
  overlays  at most MAX_OVERLAYS of {kind: lower_third|title|callout, text, start_s, end_s}, drawn on the person's own recording.

Nothing here is free text that reaches a prompt or a filter: the text of an overlay is cleaned (control and bidirectional-override characters out, one line, capped) and is only ever drawn to an image
by engine/recording_finish.py, never put into an ffmpeg expression. Every other value is one of a fixed set.
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional

GRADES = ("auto", "none", "warm", "cool", "punchy", "faded")
LOOKS = ("warm", "cool", "punchy", "faded")
KINDS = ("lower_third", "title", "callout")
MAX_OVERLAYS = 6
MAX_TEXT = {"lower_third": 60, "title": 110, "callout": 40}   # R339: a title holds the director's headline (72 characters, two lines on the card) whole   # characters (code points after cleaning)
MIN_SHOWN_S = 1.0       # shorter than this is a flash nobody can read
MAX_SHOWN_S = 12.0      # longer is a permanent watermark: cut
MAX_START_S = 4 * 3600.0
# controls, zero-width and bidirectional formatting/override characters (U+202A-202E, U+2066-2069 are the "Trojan source" family), line and paragraph separators, BOM, private use
_BAD = re.compile("[\x00-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff\ue000-\uf8ff\ufff9-\ufffc]")


def clean_text(s: Any, kind: str = "lower_third") -> str:
    """One line of text for the screen: NFC, controls and format characters removed, white space collapsed, at most MAX_TEXT[kind] characters (cut at a word when it can, with an ellipsis). '' when nothing is left."""
    if not isinstance(s, str):
        return ""
    t = unicodedata.normalize("NFC", s)
    t = _BAD.sub(" ", t.replace(" ", " ").replace(" ", " "))
    t = " ".join(t.split())
    limit = MAX_TEXT.get(kind, 60)
    if len(t) > limit:
        cut = t[:limit - 1]
        if " " in cut[limit // 2:]:
            cut = cut[:cut.rfind(" ")]
        t = cut.rstrip(" ,;:-") + "…"
    return t


def _sec(v: Any) -> Optional[float]:
    return round(float(v), 2) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= float(v) <= MAX_START_S else None


def clean_grade(v: Any) -> Optional[str]:
    """A value of GRADES, case-insensitive; "auto" (the default) and anything unknown give None (= nothing said: auto)."""
    g = v.strip().lower() if isinstance(v, str) else None
    return g if g in GRADES and g != "auto" else None


def clean_overlays(v: Any) -> Optional[List[Dict[str, Any]]]:
    """The valid overlays, in time order, or None. Dropped: an unknown kind, no text, no usable times. A time span is cut to MIN..MAX_SHOWN_S (an end before the start+1 s is moved to start+MIN_SHOWN_S; a longer one
    is cut at MAX_SHOWN_S). Two of the same kind never show at once (the later one starts when the earlier ends, or is dropped when that leaves under MIN_SHOWN_S). At most MAX_OVERLAYS."""
    if not isinstance(v, list):
        return None
    got: List[Dict[str, Any]] = []
    for o in v:
        if not isinstance(o, dict) or o.get("kind") not in KINDS:
            continue
        text = clean_text(o.get("text"), o["kind"])
        a, b = _sec(o.get("start_s")), _sec(o.get("end_s"))
        if not text or a is None:
            continue
        if b is None or b <= a:
            b = a + 4.0                                      # an end that was not said: four seconds
        b = round(min(max(b, a + MIN_SHOWN_S), a + MAX_SHOWN_S), 2)
        got.append({"kind": o["kind"], "text": text, "start_s": a, "end_s": b})
    got.sort(key=lambda o: (o["start_s"], o["end_s"]))
    out: List[Dict[str, Any]] = []
    last_end: Dict[str, float] = {}
    for o in got:
        a = max(o["start_s"], last_end.get(o["kind"], 0.0))
        if o["end_s"] - a < MIN_SHOWN_S:
            continue
        out.append({**o, "start_s": round(a, 2)})
        last_end[o["kind"]] = o["end_s"]
        if len(out) >= MAX_OVERLAYS:
            break
    return out or None


def clean_into(raw: Dict[str, Any], out: Dict[str, Any]) -> None:
    """Adds `grade` and `overlays` to the cleaned edit intent `out` when `raw` says them. A key is absent (never None) when nothing was said, so an intent without them is exactly what it was."""
    g = clean_grade(raw.get("grade"))
    if g:
        out["grade"] = g
    ov = clean_overlays(raw.get("overlays"))
    if ov:
        out["overlays"] = ov


def layers_of(state: Any) -> Dict[str, Any]:
    """What the plan's `layers` take from a route state or an edit intent: {"grade": look|"none", "overlays": [...]} (only what is set)."""
    out: Dict[str, Any] = {}
    if isinstance(state, dict):
        clean_into(state, out)
    return out


_QUOTES = '"\u201c\u201d\u00ab\u00bb\u2018\u2019\'`'


def keep_quoted(edit: Any, prompt: str) -> Any:
    """An overlay's text is words the person WROTE for the screen, so it must appear in the request inside quotation marks. The request check reads a wish such as 'it needs proper headlines' as the
    description of a wish, not as the headline: such an overlay is dropped here (the edit director writes a headline from what the person says instead). Returns the edit with the dropped overlays removed."""
    if not isinstance(edit, dict) or not edit.get("overlays"):
        return edit
    import re
    spans = [m.group(1).strip().lower() for m in re.finditer(r"[%s]([^%s]{1,120})[%s]" % (_QUOTES, _QUOTES, _QUOTES), prompt or "")]
    keep = [o for o in edit["overlays"] if isinstance(o, dict) and str(o.get("text") or "").strip().lower() in spans]
    out = dict(edit)
    if keep:
        out["overlays"] = keep
    else:
        out.pop("overlays", None)
    return out if any(v is not None for v in out.values()) else None
