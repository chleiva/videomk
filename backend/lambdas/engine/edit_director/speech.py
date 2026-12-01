"""R328, what the director reads from the words, with no model: sentences, pauses, protected (face) moments and the cutaway signals (a concept, a list, a number, a process, a comparison).

Words are the recording.json shape `[t0, t1, text, speaker]`. Spanish and English markers are built in; a language with no markers simply gives no signals (the baseline bundle still applies).
Pure: no AWS, no network.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

Word = List[Any]
SENTENCE_END = (".", "?", "!", "…", "。", "？", "！")
GAP_SPLIT_S = 0.9                 # a silence this long ends a sentence even without a mark
GREETING_MAX_WORDS = 2            # a first sentence this short is a greeting, not a hook
LONG_PAUSE_S = 1.0                # a pause this long is a held beat: the face matters
PROTECT_PAD_S = 0.5
MIN_SENTENCE_WORDS = 5
MIN_SENTENCE_S = 2.0

NUMBER_WORDS = {"dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "doce", "veinte", "treinta", "cien", "ciento", "mil", "miles", "millón", "millones", "doble",
                "dobla", "mitad", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twelve", "twenty", "thirty", "hundred", "thousand", "million", "half", "double", "percent"}
SEQUENCE = {"primero", "segundo", "luego", "después", "despues", "entonces", "finalmente", "empieza", "empiezan", "paso", "pasos", "ciclo", "etapa", "first", "then", "next", "after", "afterwards", "finally", "step", "steps", "stage", "cycle", "begins", "starts"}
SEQUENCE_PHRASES = ("por último", "por ultimo", "al final", "al hacerlo", "a continuación", "a continuacion", "para que", "se convierten", "se convierte", "turns into", "which means")
COMPARE = {"mientras", "versus", "frente", "whereas", "while", "instead", "compared", "mejor", "peor", "better", "worse", "diferencia", "difference"}
COMPARE_PHRASES = ("en cambio", "en lugar de", "más que", "menos que", "mucho más", "mucho menos", "more than", "less than", "rather than", "por un lado", "por otro lado", "on the other hand")
DEFINE_PHRASES = ("es un ", "es una ", "son un ", "llamado", "llamada", "se llama", "que es ", "gracias al", "gracias a la", "se forma", "consiste", "is a ", "is an ", "called ", "known as", "means ", "consists of", "made of", "hecho de")
CONJ = {"y", "e", "o", "u", "and", "or"}
GREETINGS = {"hola", "buenas", "hello", "hi", "hey", "bienvenidos", "welcome"}
CLOSINGS = {"gracias", "adiós", "adios", "hasta", "thanks", "thank", "bye", "goodbye"}
_PUNCT = re.compile(r"[^\w]", re.UNICODE)


def norm(t: str) -> str:
    return _PUNCT.sub("", str(t).lower())


def clean_words(words: Any, duration: Optional[float] = None) -> List[Word]:
    """Valid words only, sorted, times inside [0, duration], end after start. Garbage in, fewer words out, never an exception."""
    out: List[Word] = []
    for w in words or []:
        try:
            t0, t1, text = float(w[0]), float(w[1]), str(w[2]).strip()
        except (TypeError, ValueError, IndexError):
            continue
        if not text or t1 <= t0 or t0 < 0 or (duration is not None and t0 >= duration):
            continue
        out.append([round(t0, 3), round(min(t1, duration) if duration else t1, 3), text, str(w[3]) if len(w) > 3 else "S1"])
    out.sort(key=lambda w: (w[0], w[1]))
    return out


def sentences(words: Sequence[Word]) -> List[Dict[str, Any]]:
    """[{i, t0, t1, a, b, text, words, mark}]: a and b index `words` (b exclusive); `mark` is the closing punctuation."""
    out: List[Dict[str, Any]] = []
    start = 0
    for k, w in enumerate(words):
        last = k == len(words) - 1
        gap = (words[k + 1][0] - w[1]) if not last else 0.0
        if last or w[2].endswith(SENTENCE_END) or gap >= GAP_SPLIT_S:
            seg = list(words[start:k + 1])
            text = " ".join(x[2] for x in seg)
            out.append({"i": len(out), "t0": seg[0][0], "t1": seg[-1][1], "a": start, "b": k + 1, "text": text, "n_words": len(seg), "mark": text[-1] if text[-1:] in "?!." else ""})
            start = k + 1
    return out


def pauses(words: Sequence[Word], duration: float) -> List[Tuple[float, float]]:
    """Silences between words (and before the first, after the last) as (start, end)."""
    out: List[Tuple[float, float]] = []
    if words and words[0][0] > 0:
        out.append((0.0, words[0][0]))
    for a, b in zip(words, words[1:]):
        if b[0] > a[1]:
            out.append((a[1], b[0]))
    if words and duration > words[-1][1]:
        out.append((words[-1][1], duration))
    return out


def protected(words: Sequence[Word], sents: Sequence[Dict[str, Any]], duration: float, extra: Sequence[Sequence[float]] = ()) -> List[Tuple[float, float, str]]:
    """Moments where the speaker's face carries meaning and nothing may cover it: a greeting or the first sentence, the last sentence, a question or an exclamation (and a breath after it), a held
    pause of a second or more (and a half second around it), and any `reaction_moments` the caller knows (a later vision step). -> [(t0, t1, why)]."""
    out: List[Tuple[float, float, str]] = []
    if sents:
        f = sents[0]
        first_word = norm(words[f["a"]][2])
        if f["n_words"] <= GREETING_MAX_WORDS or first_word in GREETINGS:
            out.append((f["t0"], f["t1"] + PROTECT_PAD_S, "greeting"))
        out.append((sents[-1]["t0"], duration, "closing"))
        if norm(words[sents[-1]["a"]][2]) in CLOSINGS:
            out.append((sents[-1]["t0"], duration, "thanks"))
    for s in sents:
        if s["mark"] in ("?", "!"):
            out.append((s["t0"], s["t1"] + PROTECT_PAD_S + 0.5, "question_or_exclamation"))
    for a, b in pauses(words, duration):
        if b - a >= LONG_PAUSE_S and a > 0 and b < duration:
            out.append((a - PROTECT_PAD_S, b + PROTECT_PAD_S, "held_pause"))
    for r in extra or []:
        try:
            out.append((float(r[0]), float(r[1]), "reaction"))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def overlaps(t0: float, t1: float, windows: Sequence[Tuple[float, float, str]]) -> Optional[str]:
    for a, b, why in windows:
        if t0 < b and t1 > a:
            return why
    return None


def _has_phrase(text: str, phrases: Sequence[str]) -> bool:
    low = " " + text.lower() + " "
    return any(p in low for p in phrases)


def _list_items(ws: Sequence[Word]) -> int:
    """Longest run of short items (3 words at most) split by commas and a conjunction: "harina, agua, sal y levadura" gives 4; "si hace frio, tarda mas, y si hace calor" gives 2."""
    pieces: List[int] = []
    cur = 0
    for w in ws:
        if norm(w[2]) in CONJ and cur:
            pieces.append(cur)
            cur = 0
            continue
        cur += 1
        if w[2].endswith(","):
            pieces.append(cur)
            cur = 0
    if cur:
        pieces.append(cur)
    best = run = 0
    for n in pieces:
        run = run + 1 if n <= 3 else 0
        best = max(best, run)
    return best


def signals(s: Dict[str, Any], words: Sequence[Word]) -> Dict[str, Any]:
    """The cutaway signals of one sentence: {signals: [...], anchor_t, score, kind_hint}. `anchor_t` is when the key word starts (the picture should arrive with it)."""
    ws = words[s["a"]:s["b"]]
    toks = [norm(w[2]) for w in ws]
    found: List[str] = []
    anchor = s["t0"]
    nums = [k for k, t in enumerate(toks) if t.isdigit() or t in NUMBER_WORDS or any(c.isdigit() for c in t)]
    if nums:
        found.append("number")
    if _list_items(ws) >= 3:
        found.append("list")
    seq = [k for k, t in enumerate(toks) if t in SEQUENCE]
    if seq or _has_phrase(s["text"], SEQUENCE_PHRASES):
        found.append("process")
    cmp_hits = [k for k, t in enumerate(toks) if t in COMPARE]
    if cmp_hits or _has_phrase(s["text"], COMPARE_PHRASES) or toks.count("si") >= 2 or toks.count("if") >= 2:
        found.append("comparison")
    if _has_phrase(s["text"], DEFINE_PHRASES):
        found.append("concept")
    if "list" in found:
        k = next((k for k, w in enumerate(ws) if w[2].endswith(",")), 0)
        anchor = ws[max(0, k - 1)][0] if k else ws[0][0]
    elif "process" in found and seq:
        anchor = ws[seq[0]][0]
    elif "number" in found:
        anchor = ws[nums[0]][0]
    elif "comparison" in found and cmp_hits:
        anchor = ws[cmp_hits[0]][0]
    weight = {"list": 3, "process": 2, "comparison": 2, "number": 2, "concept": 1}
    score = sum(weight[f] for f in found)
    if "number" in found and "comparison" in found:
        hint = "chart"
    elif "list" in found or "process" in found or "comparison" in found:
        hint = "board"
    elif "number" in found:
        hint = "chart" if sum(1 for k in nums) >= 2 else "picture"
    elif "concept" in found:
        hint = "picture"
    else:
        hint = ""
    eligible = s["n_words"] >= MIN_SENTENCE_WORDS and (s["t1"] - s["t0"]) >= MIN_SENTENCE_S
    return {"signals": found, "anchor_t": round(anchor, 3), "score": score if eligible else 0, "kind_hint": hint}


def candidates(words: Sequence[Word], sents: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for s in sents:
        sg = signals(s, words)
        if sg["score"] > 0:
            out.append({"s": s["i"], "t0": s["t0"], "t1": s["t1"], "text": s["text"], **sg})
    return out


def chapter_anchors(words: Sequence[Word], sents: Sequence[Dict[str, Any]], duration: float, min_chapter_s: float = 10.0) -> List[Dict[str, Any]]:
    """Where the topic changes: a sentence that opens with a sequence word, or follows a pause of 0.6 s or more and carries a process or concept signal. The first chapter is always at 0. Anchors closer than
    `min_chapter_s` to the previous one (or to the end) are dropped. -> [{t, s, head}]"""
    out: List[Dict[str, Any]] = [{"t": 0.0, "s": 0, "head": ""}]
    prev_end = 0.0
    for s in sents[1:]:
        first = norm(words[s["a"]][2])
        gap = s["t0"] - prev_end
        prev_end = s["t1"]
        opens = first in SEQUENCE or first in {"cuando", "when", "después", "despues", "luego", "así", "asi", "entonces", "if", "si"} or gap >= 0.6
        sg = signals(s, words)
        if not (first in SEQUENCE or first in {"cuando", "when", "después", "despues", "luego", "así", "asi", "entonces"} or (opens and ("process" in sg["signals"] or "concept" in sg["signals"]))):
            continue
        if s["t0"] - out[-1]["t"] >= min_chapter_s and duration - s["t0"] >= min_chapter_s:
            out.append({"t": round(s["t0"], 2), "s": s["i"], "head": s["text"]})
    return out
