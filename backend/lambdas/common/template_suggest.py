"""R393 (docs/TEMPLATES_R387.md section g): which template to SUGGEST, a pure deterministic function. No model, no AWS, no network, and NO face detection: rule A2 uses speech, duration and one video only.

    suggest_template(attachments_summary, prompt_text, *, catalog=None, available=None, chosen=None, touched=False, dismissed=(), uploading=False) -> None | {"template", "rule", "line"}

`attachments_summary` (facts, never files):
    {"photos": int, "decks": int, "videos": [{"duration_s": float, "has_speech": True | False | None}]}
`has_speech` is True when the transcript has at least 20 words or the speech share is at least 40 % (the caller decides, see `speech_of`); None = not analysed yet, which means NO A2 suggestion (conservative).
Rules, first match wins, attachments beat words:
    A1  exactly 1 deck (and nothing else)                                          -> slides
    A2  exactly 1 video (nothing else), 15 s to 10 min, has_speech True            -> lightboard
    A3  photos + videos >= 8 (<= 500), >= 5 photos, at most 2 videos with speech   -> family_trip
    A4  1 to 7 items, or a video without speech, or mixed kinds matching nothing   -> none
    A5  nothing attached and an empty prompt                                       -> none
    T1  nothing attached or A4, prompt >= 4 words, lexical score of the top template >= 3 and >= 1.5 above the second -> that template (EN + ES keywords of the catalog)
Never suggests when a template is already chosen, a setting was touched, the template was dismissed, an upload is in progress, or the template is not in `available` (the ids the server lists). The apps can port this file
and `backend/tests/test_template_suggest_r393.py` vectors; the quote also returns it as `template_suggestion` when it receives attachment facts.
"""
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence

RULE_TEMPLATE = {"A1": "slides", "A2": "lightboard", "A3": "family_trip"}
LINES = {
    "A1": {"en": "Looks like a presentation. Use {name}?", "es": "Parece una presentación. ¿Usar {name}?"},
    "A2": {"en": "Looks like a recording of someone talking. Make it a {name}?", "es": "Parece una grabación de alguien hablando. ¿Hacerlo {name}?"},
    "A3": {"en": "Looks like a set of memories. Tell it as a story with {name}?", "es": "Parece un conjunto de recuerdos. ¿Contarlo como una historia con {name}?"},
    "T1": {"en": "Looks like a match for {name}. Use it?", "es": "Parece encajar con {name}. ¿Usarla?"},
}
MIN_WORDS_T1, MIN_SCORE, MIN_MARGIN = 4, 3.0, 1.5
SPEECH_WORDS, SPEECH_SHARE = 20, 0.4
VIDEO_MIN_S, VIDEO_MAX_S = 15.0, 600.0
FAMILY_MIN, FAMILY_MAX, FAMILY_MIN_PHOTOS, SPEECH_VIDEOS_MAX = 8, 500, 5, 2


def speech_of(transcript_words: Optional[int] = None, speech_share: Optional[float] = None) -> Optional[bool]:
    """has_speech from what the analysis knows: >= 20 words or a speech share >= 0.4; None when neither is known."""
    if transcript_words is None and speech_share is None:
        return None
    return bool((transcript_words or 0) >= SPEECH_WORDS or (speech_share or 0.0) >= SPEECH_SHARE)


def normalise(text: Any) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def lexical_scores(prompt: str, catalog: Dict[str, Any], ids: Optional[Iterable[str]] = None) -> Dict[str, float]:
    """Score per template: 1 per single-word keyword hit, 2 per phrase hit, over both languages. A keyword of 5+ letters matches a word that STARTS with it (plurals, endings); a shorter one must be the whole word."""
    text = normalise(prompt)
    words = text.split()
    padded = f" {text} "
    out: Dict[str, float] = {}
    for t in catalog.get("templates", []):
        if ids is not None and t["id"] not in ids:
            continue
        seen, score = set(), 0.0
        for lang in ("en", "es"):
            for kw in t.get("keywords", {}).get(lang, []):
                k = normalise(kw)
                if not k or k in seen:
                    continue
                if " " in k:
                    hit = f" {k}" in padded and bool(re.search(rf"(^| ){re.escape(k)}", text))
                    pts = 2.0
                else:
                    hit = any(w == k or (len(k) >= 5 and w.startswith(k)) for w in words)
                    pts = 1.0
                if hit:
                    seen.add(k)
                    score += pts
        out[t["id"]] = score
    return out


def _result(rule: str, tid: str, catalog: Dict[str, Any]) -> Dict[str, Any]:
    t = next(x for x in catalog["templates"] if x["id"] == tid)
    return {"template": tid, "rule": rule, "line": {l: LINES[rule][l].format(name=t["name"][l]) for l in ("en", "es")}}


def suggest_template(attachments_summary: Optional[Dict[str, Any]], prompt_text: Any, *, catalog: Optional[Dict[str, Any]] = None, available: Optional[Sequence[str]] = None, chosen: Optional[str] = None,
                     touched: bool = False, dismissed: Sequence[str] = (), uploading: bool = False) -> Optional[Dict[str, Any]]:
    if chosen or touched or uploading:
        return None
    if catalog is None:
        from common import templates
        catalog = templates.catalog()
    ids = {t["id"] for t in catalog.get("templates", [])}
    ok = ids if available is None else ids & set(available)

    def allowed(tid: str) -> bool:
        return tid in ok and tid not in set(dismissed)

    a = attachments_summary or {}
    photos, decks = int(a.get("photos") or 0), int(a.get("decks") or 0)
    videos: List[Dict[str, Any]] = list(a.get("videos") or [])
    total = photos + len(videos)
    match = None
    if decks == 1 and total == 0:
        match = ("A1", "slides")
    elif decks == 0 and len(videos) == 1 and photos == 0:
        v = videos[0]
        if VIDEO_MIN_S <= float(v.get("duration_s") or 0.0) <= VIDEO_MAX_S and v.get("has_speech") is True:
            match = ("A2", "lightboard")
    elif decks == 0 and FAMILY_MIN <= total <= FAMILY_MAX and photos >= FAMILY_MIN_PHOTOS and sum(1 for v in videos if v.get("has_speech") is True) <= SPEECH_VIDEOS_MAX:
        match = ("A3", "family_trip")
    if match:   # an attachment rule matched: it decides (attachments beat words), even when its template is not offered here
        return _result(match[0], match[1], catalog) if allowed(match[1]) else None
    attached = decks + total > 0   # A4 (too few, unclear, mixed) or A5 (nothing): the words may still speak, but only for a template the attachments can fill

    def fits(t: Dict[str, Any]) -> bool:
        if not attached:
            return True
        for sl in t.get("slots", []):
            if not sl.get("required"):
                continue
            need = int(sl.get("min", 1))
            have = {"deck": decks, "video_own": len(videos), "photos_clips": total}.get(sl["kind"])
            if have is not None and have < need:
                return False
        return True

    cands = {t["id"] for t in catalog["templates"] if allowed(t["id"]) and fits(t)}
    words = normalise(prompt_text).split()
    if len(words) < MIN_WORDS_T1:
        return None
    scores = lexical_scores(str(prompt_text), catalog, cands)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if not ranked or ranked[0][1] < MIN_SCORE:
        return None
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if ranked[0][1] - second < MIN_MARGIN:
        return None
    return _result("T1", ranked[0][0], catalog)
