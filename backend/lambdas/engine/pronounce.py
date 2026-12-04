"""Foreign names inside a spoken line: the voice reads them the way a speaker of the video's language would (R297, docs/VOICE_LANGUAGE_2026-11-30.md).

Measured on QA on 2026-11-30 with Amazon Transcribe language identification (Polly generative, plain text): a Spanish line with a well-known English place or event name
in it ("Por si alguien lo duda: <name> es una feria ...") was read by Sergio with an English reading of the WHOLE line (identified as English, 0.97 and 0.98), and the same line
with the name written the way a Spanish speaker says it was identified as Spanish (0.88). Lines with invented or less famous English names did not drift (0 of 104). The things the
documentation offers for pinning the language do nothing here: `<lang xml:lang="es-ES">` around the whole line, `LanguageCode`, and a plain `<speak>` all gave the same audio
as plain text, to the byte of the identification score. So the one thing that works is to hand the voice a name it can only read in its own language.

What this module does, and nothing else:

  * `candidates(line)`: the capitalised words and phrases of a line that could be a name of another language (deterministic, free).
  * `settle(plan, ask)`: ONE small-model call per video for all candidates of all lines: for each, the way a native speaker of the video's language writes it so that reading it
    by that language's own rules sounds right, or "" when it is already that language (a Spanish place name, a first name). Stored in `plan.say` ({phrase: respelling}). The model
    never sees more than the phrases; a failed or odd answer changes nothing (the line is spoken as it always was).
  * `spoken(plan, beat)`: the text sent to the voice: the narration with the phrases of `plan.say` replaced. The narration (captions, words, translation) is never touched.

A plan without `say` is spoken, hashed and cached exactly as before (`plan.tts_hash` only uses `spoken` when `say` has an entry that occurs in the line), so a video made before this
change keeps every audio file, and an edit keeps the audio of every line it does not change. Switch off: PRONUNCIATION_SAY=0.
"""
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional

from . import voices

Ask = Callable[[str, str], str]
MAX_PHRASES = 14
_CAP = r"[A-ZÁÉÍÓÚÜÑÀÈÌÒÙÂÊÎÔÛÄËÏÖÅÇ][\w'’\-]*"
_SEQ = re.compile(rf"{_CAP}(?: {_CAP}){{0,3}}")
_SAFE = re.compile(r"^[^\W\d_][\w'’\- áéíóúüñàèìòùâêîôûäëïöåç]*$", re.I)
SYSTEM = ("You help a {language} text-to-speech voice read names. You get numbered phrases taken from the script of a video in {language}. For EACH phrase decide: if it is a word or "
          "name of another language (English, Italian, German ...) that the {language} voice might read in THAT language's accent, reply with how a native {language} speaker who says it "
          "writes it, using {language}'s own spelling and accents, so that reading the text aloud by {language} rules sounds like that speaker, with the same number of words. If the phrase is "
          "{language}, or a person's first name or a place that {language} readers already read naturally, reply with an empty string. Return ONLY a JSON object "
          '{{"1": "...", "2": ""}} with one entry per phrase. No comments.')


def enabled() -> bool:
    return os.environ.get("PRONUNCIATION_SAY", "1") != "0"


def candidates(line: str) -> List[str]:
    """The capitalised phrases of one line that are not just the first word of a sentence."""
    text = str(line or "")
    out: List[str] = []
    for m in _SEQ.finditer(text):
        phrase = m.group(0)
        before = text[:m.start()].rstrip()
        starts = not before or before[-1] in ".!?:;¿¡\"“«"
        words = phrase.split(" ")
        if starts and len(words) == 1:
            continue
        if len(phrase) >= 3 and phrase not in out:
            out.append(phrase)
    return out


def _clean(original: str, answer: Any) -> Optional[str]:
    s = " ".join(str(answer or "").split())
    if not s or s == original or len(s) > 2 * len(original) + 6 or not _SAFE.match(s) or len(s.split()) != len(original.split()):
        return None
    return s


def settle(plan: Dict[str, Any], ask: Optional[Ask], emit: Any = None) -> Dict[str, Any]:
    """Writes `plan.say` (see the module text). -> {"asked": n phrases, "respelled": n, "lines": n lines whose speech changes}. Never raises."""
    res = {"asked": 0, "respelled": 0, "lines": 0}
    if ask is None or not enabled() or (plan.get("tts") or {}).get("provider", "polly") != "polly":
        return res
    if voices.plan_language(plan) in ("ko", "ja"):   # knob `narration_cjk_on`: not for Korean and Japanese (no call): the respelling must keep the word count and be bounded by non-letters, which a
        return res                                   # phrase written in Hangul or kana next to its particle never is; the voices read Latin names in their own way, as before this module existed
    try:
        counts: Dict[str, int] = {}
        for b in plan.get("beats") or []:
            if b.get("silent") or not str(b.get("narration") or "").strip():
                continue
            for p in candidates(b["narration"]):
                counts[p] = counts.get(p, 0) + 1
        phrases = [p for p, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:MAX_PHRASES]
        if not phrases:
            return res
        res["asked"] = len(phrases)
        lang = voices.LANGUAGES.get(voices.plan_language(plan), "English")
        raw = ask(SYSTEM.format(language=lang), "\n".join(f"{i + 1}. {p}" for i, p in enumerate(phrases)))
        obj = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        say = {}
        for i, p in enumerate(phrases):
            r = _clean(p, obj.get(str(i + 1)))
            if r:
                say[p] = r
        if say:
            plan["say"] = {**(plan.get("say") or {}), **say}
            res["respelled"] = len(say)
            res["lines"] = sum(1 for b in plan.get("beats") or [] if not b.get("silent") and spoken(plan, b) != str(b.get("narration") or ""))
            logging.warning("PRONUNCIATION_RESPELLED phrases=%s lines=%s", len(say), res["lines"])
            (emit or voices._emit)("PronunciationRespelled", phrases=len(say), lines=res["lines"])
    except Exception:   # noqa: BLE001 - a pronunciation help never fails a video: the lines are spoken as they are
        logging.warning("PRONUNCIATION_SKIPPED", exc_info=True)
    return res


def spoken(plan: Dict[str, Any], beat: Dict[str, Any]) -> str:
    """The text the voice is given for this beat."""
    text = str(beat.get("narration") or "")
    say = plan.get("say")
    if not isinstance(say, dict) or not say:
        return text
    for phrase in sorted(say, key=len, reverse=True):
        if phrase in text:
            text = re.sub(rf"(?<![\w]){re.escape(phrase)}(?![\w])", lambda _m, r=say[phrase]: r, text)
    return text
