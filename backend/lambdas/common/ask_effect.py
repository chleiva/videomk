"""R338: the questions asked when a wish is open-ended, and what an answer does. Pure: no model, no AWS, no network.

WHEN WE ASK (owner rule, 1 Dec 2026: "when things are not clear, open-ended, we should ALWAYS go back to the user and ask"). Ask when two reasonable videos would differ materially. Never when the request is clear.
  clear (no question): the words name a concrete result ("keep it, add subtitles"; cut, dub, crop, left and right), or a stated subject ("a 30 s video about the tides"), or are long enough to be a brief.
  open (ask): "make this professional / world class / better", "add anything that improves it", "edit my video", "make something nice from these".
`wants_questions` is the code guard (open-wish words and the typed edit; the model's own question counts only with nothing attached); with video clips attached the questions are FIXED here (`recording_questions`), in the app's language: the useful questions there are about visible
results, and a fixed set cannot drift or repeat what the form already chose. At most two per request, both at once; any answer ends the asking (common/intake.check).

WHAT AN ANSWER DOES: `patch_edit(edit, answers)` writes it into the typed `edit` object (common/edit_intent): `orientation` (landscape | portrait), `layout` (full | split: the recording on one side and a
sketchboard on the other), `captions`, `music`, `illustrate`, `trim`. The apps' own "You decide" button sends a skip: it and a skip change nothing; free text only goes to the brief's notes (the planner reads it).
"""
import re
from typing import Any, Dict, List, Optional

from common import i18n

IDS = ("layout", "additions")
YOU_DECIDE = "you_decide"   # (no option of this name is offered: every app has its own "You decide" button, which sends a skip)
MAX_WORDS_CLEAR = 60   # a request this long is a brief, not a wish
_SPECIFIC = ("captions", "dub", "trim", "crop", "grade", "overlays")   # typed fields that name a concrete result

# option id -> (label key suffix, the sentence the notes carry)
_PHRASE = {
    "full_vertical": "Full screen, vertical video",
    "full_landscape": "Full screen, landscape video",
    "side_by_side": "Landscape video, my recording on one side and a sketchboard explaining on the other",
    "captions_headline": "Add a headline and captions",
    "quiet_music": "Add quiet music",
    "pictures": "Show pictures or animated explainers over my voice",
    "tighten": "Only tighten the pauses, change nothing else",
}


def phrase(option: Optional[str]) -> str:
    return "" if not option or option == YOU_DECIDE else _PHRASE.get(option, option.replace("_", " "))


def recording_questions(lang: Optional[str]) -> List[Dict[str, Any]]:
    """The two fixed questions for a request with video clips attached and an open-ended wish (texts: common/i18n.py `ask.*`)."""
    def q(qid: str, opts: List[str], text_key: str) -> Dict[str, Any]:
        return {"id": qid, "text": i18n.t(text_key, lang), "options": [{"id": o, "label": i18n.t("ask.opt." + o, lang)} for o in opts], "allow_other": True}
    return [q("layout", ["side_by_side", "full_landscape", "full_vertical"], "ask.layout"),
            q("additions", ["captions_headline", "quiet_music", "pictures", "tighten"], "ask.additions")]


# Words of an OPEN-ENDED wish (improve it, professional, nice, "edit my video") and of a CONCRETE one (a named result). Both are only read when media is attached, and only ever ADD a question to the model's verdict
# or take one away: they decide nothing about safety, support or the look. English and Spanish.
_OPEN_RE = re.compile(r"\b(professional(?:ly)?|world[- ]?class|polish(?:ed)?|better|improve[sd]?|improvement|enhance[sd]?|something (?:nice|good|cool|great|special)|anything|whatever|"
                      r"edit(?:ed)? (?:my|this|the|it)(?: \w+)?(?: video| recording| footage)?|make (?:it|this) (?:nice|pop|shine|good)|"
                      r"profesional(?:es|mente)?|clase mundial|mejor(?:a|ar|ado)?|algo (?:bonito|lindo|bueno|chulo|especial)|lo que (?:creas|quieras)|edita(?:r|lo)? (?:mi|este|el)(?: video| v[ií]deo| grabaci[oó]n)?)\b", re.I)
_CONCRETE_RE = re.compile(r"\b(subtitles?|captions?|translate|translation|dub|dubbed|trim|cut|silences?|pauses|crop|landscape|vertical|portrait|horizontal|left|right|side[- ]by[- ]side|sketchboard|whiteboard|"
                          r"as (?:it )?is|exactly|unchanged|subt[ií]tulos?|traduc\w*|dobl\w*|recort\w*|corta\w*|silencios?|pausas|izquierda|derecha|pizarra|tal cual|sin cambios)\b", re.I)


def is_specific(edit: Optional[Dict[str, Any]]) -> bool:
    e = edit or {}
    return any(e.get(k) for k in _SPECIFIC) or (e.get("spine") == "recording" and e.get("voice") == "own")


def is_open_wish(edit: Optional[Dict[str, Any]]) -> bool:
    """The request check typed an improvement wish and nothing concrete: `illustrate` alone (edit_director: "an open wish")."""
    e = edit or {}
    return e.get("illustrate") is True and not is_specific(e)


def wants_questions(prompt: str, model_questions: List[Dict[str, Any]], edit: Optional[Dict[str, Any]], *, has_clips: bool, has_media: bool) -> bool:
    """The guard for a request with media attached. Never when the words name a concrete result or are long enough to be a brief; otherwise ask when the words are an open-ended wish (`_OPEN_RE`) or the
    request check typed one (`illustrate` alone). The model's own question is not enough with media: its reasons (a life story with no details, an audience) are met by the person's pictures
    (live eval 1 Dec 2026: two clear photo requests were asked). Without media the model's single question stands."""
    if not has_media:
        return bool(model_questions)
    if _CONCRETE_RE.search(prompt or "") or len(re.findall(r"\w+", prompt or "")) > MAX_WORDS_CLEAR:
        return False
    return bool(_OPEN_RE.search(prompt or "")) or is_open_wish(edit)


STORY_DEFAULTS = ("trim", "music", "grade", "cold_open")   # R346: fields a reading of a request that kept NO recording sets by default; dropped when the answers turn it into a recording edit


def patch_edit(edit: Optional[Dict[str, Any]], answers: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The typed edit object with the option answers applied (newer decisions win; `spine` only when the request named none). None when nothing is typed at all."""
    e: Dict[str, Any] = dict(edit or {})
    if e and e.get("spine") != "recording" and any(a.get("id") in IDS and a.get("option") and a.get("option") != YOU_DECIDE for a in answers or []):
        for k in STORY_DEFAULTS:   # R346: a first reading that did not see a recording (no spine) carries the story's defaults (trim 30 s, music, a grade, a cold open): they are not the request's words
            e.pop(k, None)
    changed = False
    for a in answers or []:
        opt = a.get("option")
        if a.get("id") not in IDS or not opt or opt == YOU_DECIDE:
            continue
        p: Dict[str, Any] = {}
        if opt == "side_by_side":
            p = {"orientation": "landscape", "layout": "split"}
        elif opt == "full_landscape":
            p = {"orientation": "landscape", "layout": "full"}
        elif opt == "full_vertical":
            p = {"orientation": "portrait", "layout": "full"}
        elif opt == "captions_headline":
            p = {"captions": {"language": "source"}}
        elif opt == "quiet_music":
            p = {"music": True}
        elif opt == "pictures":
            p = {"illustrate": True}
        elif opt == "tighten":
            p = {"trim": {"mode": "clean"}, "illustrate": False, "music": False}
        if p:
            e.update(p)
            changed = True
    if changed and not e.get("spine"):
        e["spine"] = "recording"
    from common import edit_intent
    return edit_intent.clean(e) if (changed or edit) else None
