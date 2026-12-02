"""R370: a free, deterministic safety net after the speech recogniser. docs/STT_VOCABULARY_R370.md.

The recogniser writes a near-homophone of a brand word ("Cloud" for "Claude"). A word is rewritten ONLY when the same term has evidence in this clip: the target term is in the person's own prompt text, or the speaker
spelled it elsewhere in the same recording. Without the prompt as evidence, a word in a sentence about weather, storage or servers ("cloud computing", "in the cloud", "nube") is never touched. No model, no cost, no prompt
rule. Pure; the only side effect is the log line `STT_GLOSSARY_FIX word=Cloud->Claude` (the two words, never the transcript).
"""
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger()

# misheard word (lower case) -> the term it stands for; extend here, one line per near-homophone
NEAR_HOMOPHONES: Dict[str, str] = {
    "cloud": "Claude", "claud": "Claude", "clawed": "Claude", "clode": "Claude",
    "antropic": "Anthropic", "anthropik": "Anthropic", "antropik": "Anthropic",
    "midjorney": "Midjourney", "mid-journey": "Midjourney",
}
# words that make a "cloud" a real cloud when only the speaker is the evidence (checked within CONTEXT_WORDS words each side)
CLOUD_CONTEXT = frozenset("""computing compute storage server servers serverless hosting hosted host data database backup backups provider providers native service services platform platforms infrastructure aws azure google gcp
    weather sky skies rain rainy sunny storm cloudy fog wind sun moon white grey gray fluffy nube nubes nublado lluvia cielo servidor servidores almacenamiento nuage nuages nuageux ciel pluie wolke wolken himmel regen
    nuvola nuvole cielo pioggia nuvem nuvens chuva wolk wolken hemel regen""".split())
CLOUD_LEAD = frozenset({"the", "a", "in", "on", "to", "into", "from", "el", "la", "en", "un", "una", "de", "le", "les", "dans", "der", "die", "das", "in", "il", "um", "na", "no"})
CONTEXT_WORDS = 3
_TOKEN = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*", re.UNICODE)


def _core(text: str) -> Tuple[str, str, str]:
    """(leading punctuation, the word, trailing punctuation)."""
    m = _TOKEN.search(text)
    if not m:
        return text, "", ""
    return text[:m.start()], m.group(0), text[m.end():]


def _terms_in(text: str) -> set:
    return {t.lower() for t in _TOKEN.findall(text or "")}


def _near(words: Sequence[Sequence[Any]], i: int) -> List[str]:
    lo, hi = max(0, i - CONTEXT_WORDS), min(len(words), i + CONTEXT_WORDS + 1)
    return [_core(str(words[j][2]))[1].lower() for j in range(lo, hi) if j != i]


def _real_cloud_context(words: Sequence[Sequence[Any]], i: int) -> bool:
    near = _near(words, i)
    before = _core(str(words[i - 1][2]))[1].lower() if i > 0 else ""
    return any(w in CLOUD_CONTEXT for w in near) or before in CLOUD_LEAD


def glossary_fix(words: Sequence[Sequence[Any]], prompt: str = "") -> Tuple[List[List[Any]], List[Tuple[str, str]]]:
    """`words`: rows [start, end, text, speaker] (the words.json shape). Returns (new rows, [(from, to), ...]); rows are copied, never mutated; punctuation glued to a word stays. Rules:
      - evidence for a target term T: T is in `prompt` (a whole word, any case) OR the speaker spelled T elsewhere in these words (a word equal to T, any case);
      - a near-homophone of T is rewritten to T when there is evidence; when the evidence is only the speaker, a "cloud" with a real-cloud context (computing, storage, server, weather, sky, nube..., or after an article /
        preposition: "in the cloud") is left alone; with the prompt as evidence the person's own word wins and it is rewritten.
    Never raises: a malformed row is kept as it is."""
    out = [list(w) for w in words]
    prompt_terms = _terms_in(prompt)
    spoken = set()
    for w in out:
        try:
            spoken.add(_core(str(w[2]))[1].lower())
        except Exception:   # noqa: BLE001
            continue
    fixes: List[Tuple[str, str]] = []
    for i, w in enumerate(out):
        try:
            lead, word, trail = _core(str(w[2]))
            target = NEAR_HOMOPHONES.get(word.lower())
            if not target or word == target:
                continue
            t = target.lower()
            by_prompt = t in prompt_terms
            by_speaker = t in spoken
            if not (by_prompt or by_speaker):
                continue
            if not by_prompt and word.lower() == "cloud" and _real_cloud_context(out, i):
                continue
            w[2] = f"{lead}{target}{trail}"
            fixes.append((word, target))
            logger.info("STT_GLOSSARY_FIX word=%s->%s", word, target)
        except Exception:   # noqa: BLE001
            continue
    return out, fixes
