"""R380: per-video hints for the speech recogniser's brand/term errors. Free, deterministic, no model, no prompt rule. docs/STT_HINTS_R380.md.

Terms come from text the person already gave for THIS video (typed prompt, title, optionally a document's text, saved terms). After transcription a transcript word that is a near match of a hint (edit distance AND a small
language-aware sound key, same word boundary) is replaced by the hint's spelling. Every change is returned as a dict (so it can be shown and undone). Rules in `hint_fix`. Pure; never raises.
"""
import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lv import stt_glossary as G

logger = logging.getLogger()

MAX_TEXT_CHARS = 4000        # per source text
MAX_HINTS = 60
MIN_HINT_LEN = 4
KIND_STRONG = ("prompt", "title")   # typed by the person for this video: evidence strong enough to touch a common word
AI_CONTEXT = frozenset("ai ia ai-assistant assistant asistente assistente assistant prompt prompts model modelo modelos modèle modell modello anthropic chatbot llm gpt chatgpt openai agente agent bot".split())
# frequent words in es/en/fr/de/it/pt that are lookalikes of brand/term hints or capitalised at a sentence start: never a hint themselves, and a transcript word in this set needs strong evidence
COMMON = frozenset("""cloud cold clod club clean claro clase class close clock the this that there their then they with what when where which while would could should about after again also been before being both
    but can did does done each even from have here into just like make many more most much must only other over same some such than them very were will your para como pero este esta esto estos estas entre sobre desde hasta cuando donde porque
    también tiene tienen todo todos nada algo decir hacer cada otro otra mucho muy bien ahora aquí allí pour dans avec sans mais plus tout tous cette cela comme aussi alors encore sous chez entre ihre diese dieses nicht oder auch aber noch
    wenn dann dass sich nach über unter immer wieder questo questa sono anche molto tutto della delle degli quando dove perché ainda também muito todos essa esse isso quando onde porque mais para com uma hoje video vídeo videos""".split())
_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)
_QUOTED = re.compile(r"[\"“”«»‘’']([^\"“”«»\n]{2,40})[\"“”«»‘’']")
_SENT_END = ".!?¿¡\n:;"


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _is_inner_caps(w: str) -> bool:
    return any(c.isupper() for c in w[1:]) and any(c.islower() for c in w)


def extract_hints(sources: Sequence[Tuple[str, str]]) -> Dict[str, Dict[str, Any]]:
    """`sources`: [(kind, text)], kind in prompt|title|doc|saved. -> {folded term: {term, firm, strong}}.
    firm = capitalised mid-sentence, inner capitals (YouTube), ALL CAPS (3+ letters), quoted, or from the saved list; soft = only seen capitalised at a sentence start (then a transcript word must be capitalised too).
    strong = at least one typed source (prompt, title) holds it. Common words are never hints. Capped; first seen wins; deterministic."""
    out: Dict[str, Dict[str, Any]] = {}

    def add(term: str, firm: bool, kind: str) -> None:
        f = _fold(term)
        if len(f) < MIN_HINT_LEN or f in COMMON or (len(out) >= MAX_HINTS and f not in out):
            return
        cur = out.get(f)
        strong = kind in KIND_STRONG
        if cur is None:
            out[f] = {"term": term, "firm": firm, "strong": strong}
        else:
            cur["firm"] = cur["firm"] or firm
            cur["strong"] = cur["strong"] or strong
            if firm and not cur["firm"]:
                cur["term"] = term

    for kind, text in sources:
        try:
            text = str(text or "")[:MAX_TEXT_CHARS]
            if kind == "saved":
                for m in _WORD.finditer(text):
                    add(m.group(0), True, kind)
                continue
            for m in _QUOTED.finditer(text):
                for w in _WORD.findall(m.group(1)):
                    if w[:1].isupper() or " " not in m.group(1).strip():
                        add(w, True, kind)
            prev_end = True
            last = 0
            for m in _WORD.finditer(text):
                w = m.group(0)
                gap = text[last:m.start()]
                initial = last == 0 or any(c in _SENT_END for c in gap)
                last = m.end()
                if _is_inner_caps(w) or (w.isupper() and len(w) >= 3):
                    add(w, True, kind)
                elif w[:1].isupper():
                    add(w, not initial, kind)
        except Exception:   # noqa: BLE001
            continue
    return out


# ---- sound key (consonant skeleton, per language family)
def sound_key(word: str, lang: str = "en") -> str:
    """A small language-aware consonant skeleton: cloud, clod, claud, Claude -> 'klt' (en/es/fr/de/it/pt each map the few letters that sound alike differently). Not a full phonetic algorithm; always used WITH an edit-distance test."""
    lang = (lang or "en").split("-")[0].lower()
    w = _fold(word)
    w = re.sub(r"[^a-z]", "", w)
    if not w:
        return ""
    w = w.replace("ph", "f").replace("ck", "k").replace("qu", "k").replace("q", "k").replace("w", "v" if lang == "de" else "u")
    if lang in ("es", "it", "pt", "fr"):
        w = w.replace("h", "") if lang != "it" else w.replace("h", "")
    if lang == "es":
        w = re.sub(r"g(?=[ei])", "x", w).replace("j", "x").replace("ll", "y").replace("v", "b").replace("z", "s")
    elif lang in ("it",):
        w = w.replace("gl", "l")
    elif lang == "de":
        w = w.replace("sch", "x").replace("ch", "x").replace("z", "s").replace("v", "f")
    elif lang == "fr":
        w = re.sub(r"g(?=[ei])", "j", w)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
    if lang in ("en", "fr") and w.endswith("e") and len(w) > 3:
        w = w[:-1]
    first = w[0]
    rest = re.sub(r"[aeiouy]", "", w[1:])
    key = (first if first not in "aeiouy" else "v") + rest
    key = key.translate(str.maketrans("bdgz", "ptks"))
    return re.sub(r"(.)\1+", r"\1", key)


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def near_match(word: str, hint: str, lang: str = "en") -> Optional[str]:
    """Why `word` counts as a near match of `hint` ("sound+edit", "edit"), else None. Conservative: same first sound, the word is not longer than the hint (1 letter more only for hints of 7+ letters), edit distance at most 30% of the hint (2 for Claude, 3 for Midjourney)."""
    w, h = _fold(word), _fold(hint)
    if not w or not h or w == h or len(w) < 3 or len(w) > len(h) + (1 if len(h) >= 7 else 0):
        return None
    d = _lev(w, h)
    if d > min(3, int(0.3 * len(h) + 0.5)):
        return None
    if sound_key(w, lang) == sound_key(h, lang) and sound_key(w, lang)[:1] == sound_key(h, lang)[:1]:
        return "sound+edit"
    if d == 1 and len(h) >= 6 and w[0] == h[0]:
        return "edit"
    return None


def hint_fix(words: Sequence[Sequence[Any]], hints: Dict[str, Dict[str, Any]], language: str = "en") -> Tuple[List[List[Any]], List[Dict[str, Any]]]:
    """`words`: rows [start, end, text, speaker]. Returns (new rows, corrections); rows are copied; punctuation glued to a word stays. A correction = {i, t, original, replacement, reason}. Rules, word by word:
      1. the word (whole token, accent/case-insensitive) is not itself a hint, then it must be a near match (`near_match`) of a hint;
      2. a soft hint (seen only at a sentence start) needs the transcript word to be capitalised too;
      3. a word in COMMON ("cloud", "cold", "club") needs a STRONG hint (the term is in the typed prompt/title) and, when it has real-meaning neighbours (computing, storage, weather, ...: glossary.CLOUD_CONTEXT, 3 words each side), also an AI
         neighbour (AI, assistant, prompt, model, Anthropic ...); with no strong hint, AI neighbours alone allow it;
      4. several hints match: the closest (fewest edits, then alphabetical) wins; nothing is changed when two tie.
    Never raises."""
    out = [list(w) for w in words]
    corrections: List[Dict[str, Any]] = []
    if not hints:
        return out, corrections
    for i, w in enumerate(out):
        try:
            lead, tok, trail = G._core(str(w[2]))
            f = _fold(tok)
            if not tok:
                continue
            if f in hints:   # the word is itself a hint: left alone, except a pure accent slip (Notión for Notion) which takes the hint's spelling
                if tok.lower() != hints[f]["term"].lower() and hints[f]["firm"]:
                    w[2] = f"{lead}{hints[f]['term']}{trail}"
                    corrections.append({"i": i, "t": w[0], "original": tok, "replacement": hints[f]["term"], "reason": "hint:accent"})
                continue
            best: List[Tuple[int, str, str]] = []
            for hf, h in hints.items():
                why = near_match(tok, h["term"], language)
                if why:
                    if not h["firm"] and not tok[:1].isupper():
                        continue
                    best.append((_lev(f, hf), hf, why))
            if not best:
                continue
            best.sort()
            if len(best) > 1 and best[0][0] == best[1][0]:
                continue
            _, hf, why = best[0]
            h = hints[hf]
            if f in COMMON:
                near = G._near(out, i)
                ai = any(x in AI_CONTEXT for x in near)
                real = any(x in G.CLOUD_CONTEXT for x in near)
                if not ((h["strong"] and (ai or not real)) or (not h["strong"] and ai and not real)):
                    continue
            w[2] = f"{lead}{h['term']}{trail}"
            t = w[0] if w else None
            corrections.append({"i": i, "t": t, "original": tok, "replacement": h["term"], "reason": f"hint:{why}:{'prompt' if h['strong'] else 'doc'}"})
            logger.info("STT_HINT_FIX word=%s->%s reason=%s", tok, h["term"], why)
        except Exception:   # noqa: BLE001
            continue
    return out, corrections


def fix_text(text: str, prompt: str, extra: Sequence[Tuple[str, str]] = (), language: str = "en") -> Tuple[str, List[Dict[str, Any]]]:
    """The same corrections on a plain transcript string (the OpenAI path keeps text, not timed words): glossary first, then hints. Whitespace and punctuation are kept. -> (text, corrections)."""
    try:
        parts = re.split(r"(\s+)", str(text or ""))
        idx = [k for k, p in enumerate(parts) if p and not p.isspace()]
        rows = [[float(n), float(n), parts[k], ""] for n, k in enumerate(idx)]
        rows, _ = G.glossary_fix(rows, prompt)
        rows, fixes = hint_fix(rows, extract_hints([("prompt", prompt)] + list(extra)), language)
        for n, k in enumerate(idx):
            parts[k] = rows[n][2]
        out = "".join(parts)
        return out, ([{"original": a, "replacement": b} for a, b in zip(str(text).split(), out.split()) if a != b])
    except Exception:   # noqa: BLE001
        return str(text or ""), []


def prompt_terms(hints: Dict[str, Dict[str, Any]], cap: int = 200) -> str:
    """'Terms: Claude, Anthropic' (at most `cap` characters, strongest first) for the OpenAI `prompt` field of common/stt.transcribe when a request text exists at the time of the call (dictation, a future per-video call)."""
    items = sorted(hints.values(), key=lambda h: (not h["strong"], not h["firm"], h["term"]))
    out = "Terms:"
    for h in items:
        nxt = f"{out} {h['term']}," if out == "Terms:" else f"{out} {h['term']},"
        if len(nxt) > cap:
            break
        out = nxt
    return out.rstrip(",") if out != "Terms:" else ""
