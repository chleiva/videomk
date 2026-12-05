"""Script mode (AI flow slice 7, docs/SCRIPT_MODE.md, design docs/AI_FLOW_REDESIGN.md section 4.6): the creator's own text is narrated AS WRITTEN.

Owner decisions (3 Dec 2026, decision 3 of the design): the creator's text is kept intact (never rewritten, never cut to a length); the video's length follows the text and the
price follows the length, shown before Create; a text that only LOOKS like a script gets ONE question before Create ("Use your text as written?"), never a silent rewrite.

This module is the ONE place that decides, for the review, the quote and Create alike (so the three agree), and the one place that cuts the text into beats for the engine:

  decide(...)          -> Decision: "creator_text" (the words are fixed), "ours" (today's video), or "ask" (one question before Create). Precedence: the form (`script_mode`:
                          as_written | about) > a document marked Script (verbatim) > the creator's words ("use my text as written", "palabra por palabra", "sin cambiar nada" ...) >
                          the deterministic look of the text (only ever a QUESTION, never a decision) > ours.
  creator_text(...)    -> the words to narrate: the attached document, or the request without the sentence that declared it ("Read this exactly: ..." keeps what follows).
  split_beats(text)    -> the text cut into beats by code at sentence ends (paragraph ends first); a sentence longer than a beat may hold is cut at a clause mark, never reworded.
                          " ".join(beats) has exactly the words of the text, in order (tested).
  seconds(text, lang)  -> the speaking time of the text, with the measured rates of engine/length (the same estimate the engine plans with); the measured audio decides the
                          final length (the timeline is not stretched or cut to a target in this mode).
  looks_like_script()  -> the deterministic heuristic (long, finished spoken sentences, few instruction verbs, no "make a video about ..."). Precision first: a request must never
                          be asked about. Corpus: tests/fixtures/script_mode/corpus.json.

Knob `script_mode_on` (common/plans.py; OFF by default): off, `decide` answers "ours" for everything and nothing anywhere changes (a document marked Script keeps its old one-line
instruction to the writer). Pure: no model, no AWS, no clock.
"""
import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

KNOB = "script_mode_on"
FORM_VALUES = ("auto", "as_written", "about")   # the request field `script_mode`: the creator's answer to the question (or the chip), "auto" = not answered
MIN_WORDS = 12          # fewer words than this after the declaration is not a text to narrate ("use my script" with nothing else)
ASK_MIN_WORDS = 60      # the question is only asked about a long text
ASK_MIN_SENTENCES = 4
BEAT_AIM, BEAT_MAX, BEAT_MIN = 28, 45, 6   # words a beat aims at, holds at most when packing whole sentences, and at least (engine/plan.MIN_BEAT_WORDS)
HARD_BEAT_WORDS, HARD_BEAT_CHARS = 70, 650   # engine/plan.MAX_BEAT_WORDS and its 700-character cap: a beat is never longer (a long sentence is cut at a clause mark)
MAX_BEATS = 88          # engine/plan.MAX_BEATS (90) with room
MAX_MINUTES = 12.0      # the product's longest video (sf_launcher.MAX_MINUTES, common/pricing.MAX_MINUTES): the SAME limit as any video
LEAD_S, TAIL_S = 0.40, 0.55   # engine/timeline.LEAD and TAIL: the silence around every spoken beat (kept equal by a test)


def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    if cfg is None:
        try:
            from common import plans
            cfg = plans.config()
        except Exception:   # noqa: BLE001 - no table: off
            return False
    return (cfg or {}).get(KNOB) is True


def norm(text: Any) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


def words(text: Any) -> List[str]:
    return norm(text).split()


_CJK_CH = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _count(text: Any) -> int:
    """Words, with a Korean or Japanese text (no spaces between words) counted at about two characters a word (R559: a short CJK narration is not 'no text')."""
    t = norm(text)
    return max(len(t.split()), len(_CJK_CH.findall(t)) // 2)


def fingerprint(text: str) -> str:
    """What binds the price token and the engine to THIS text: its words, in order (whitespace does not count)."""
    return hashlib.sha256(" ".join(words(text)).encode("utf-8")).hexdigest()[:16]


# ================================================================================================ the declaration in words
# A declaration says how to treat the text: "use my text as written", "word for word", "read this exactly", "sin cambiar nada" ... in the languages the app narrates.
_DECLARE = re.compile(
    r"(?<![\w])(?:"
    # English
    r"word\s+for\s+word|verbatim|"
    r"use\s+(?:my|this|the)\s+(?:own\s+)?(?:script|text|words|wording)(?:\s+(?:as\s+(?:it\s+is|written|is)|exactly|word\s+for\s+word|verbatim|unchanged))?|"
    r"read\s+(?:out\s+)?(?:my|this|the)\s+(?:script|text|words)(?:\s+(?:exactly|as\s+(?:it\s+is|written|is)|word\s+for\s+word|verbatim))?|read\s+(?:it|this)\s+(?:out\s+)?(?:exactly|as\s+(?:it\s+is|written)|word\s+for\s+word|verbatim)|"
    r"narrate\s+(?:my|this|the)\s+(?:script|text)(?:\s+(?:exactly|as\s+written))?|"
    r"(?:exactly|just)\s+as\s+(?:it\s+is\s+)?written|exactly\s+as\s+i\s+(?:wrote|have\s+written)\s+it|as\s+written\s+below|"
    r"(?:do\s+not|don['’]?t|please\s+don['’]?t)\s+(?:change|rewrite|edit|alter|reword|shorten)\s+(?:my|the|this|a|any)\s+(?:own\s+)?(?:text|script|words?|wording|single\s+word)|"
    r"(?:do\s+not|don['’]?t)\s+change\s+anything|keep\s+my\s+(?:text|words|script|wording)(?:\s+as\s+(?:it\s+is|is|written))?|"
    # Spanish
    r"palabra\s+por\s+palabra|tal\s+(?:cual|y\s+como\s+(?:est[aá]|lo\s+escrib[ií]|est[aá]\s+escrito))|al\s+pie\s+de\s+la\s+letra|"
    r"usa(?:r)?\s+(?:mi|este|el)\s+(?:propio\s+)?(?:gui[oó]n|texto)(?:\s+(?:tal\s+cual|exactamente|sin\s+cambios))?|"
    r"lee(?:r)?\s+(?:mi|este|el)\s+(?:gui[oó]n|texto)(?:\s+(?:tal\s+cual|exactamente))?|l[eé]elo\s+(?:tal\s+cual|exactamente)|narra(?:r)?\s+(?:mi|este)\s+(?:gui[oó]n|texto)|"
    r"sin\s+cambiar\s+(?:nada|ninguna\s+palabra|una\s+(?:sola\s+)?palabra|(?:mi|el)\s+(?:texto|gui[oó]n))|no\s+cambies\s+(?:nada|ninguna\s+palabra|(?:mi|el)\s+(?:texto|gui[oó]n))|"
    # French, German, Italian, Portuguese, Dutch
    r"mot\s+pour\s+mot|tel\s+quel|sans\s+rien\s+changer|utilise\s+mon\s+texte|lis\s+(?:mon|ce)\s+texte|"
    r"wort\s+f[uü]r\s+wort|wortw[oö]rtlich|ohne\s+etwas\s+zu\s+[aä]ndern|nimm\s+meinen\s+text|"
    r"parola\s+per\s+parola|cos[iì]\s+com['’]?\s*[eè]|senza\s+cambiare\s+nulla|usa\s+il\s+mio\s+testo|"
    r"palavra\s+por\s+palavra|sem\s+mudar\s+nada|tal\s+como\s+est[aá]|us[ae]\s+o\s+meu\s+texto|"
    r"woord\s+voor\s+woord|zonder\s+iets\s+te\s+veranderen"
    r")(?![\w])", re.I)
# a negation just before it turns it around ("don't read my script word for word", "no lo leas palabra por palabra"): not a declaration
_NEGATED = re.compile(r"(?:\b(?:don['’]?t|do\s+not|not|never|no|nunca|ne|nicht|non|n[aã]o)\b)(?:\s+[\w'’]+){0,3}\s*$", re.I)
# words that ask US to write ("summarise", "rewrite it") next to the declaration: the creator wants a video ABOUT the text
_REWRITE_ASKED = re.compile(r"(?<![\w])(?:summari[sz]e|rewrite|reword|shorten|paraphrase|resume|res[uú]me(?:lo)?|resumir|reescrib\w*|acorta\w*|parafrase\w*)(?![\w])", re.I)


def declared(text: Any) -> Optional[re.Match]:
    """The declaration in the creator's words, or None. A negated one ("don't read it word for word") is not one."""
    t = norm(text)
    for m in _DECLARE.finditer(t):
        if _NEGATED.search(t[max(0, m.start() - 40): m.start()]) and not re.match(r"(?:do\s+not|don['’]?t|no\s+cambies|sin\s+cambiar)", m.group(0), re.I):
            continue
        return m
    return None


def wants_rewrite(text: Any) -> bool:
    return bool(_REWRITE_ASKED.search(norm(text)))


# ================================================================================================ the creator's text
_UNIT_END = re.compile(r"[.!?:\n]")


def creator_text(prompt: Any, document: Optional[str] = None) -> Tuple[str, str]:
    """(the words to narrate, where they come from: "document" | "prompt"). A document is narrated whole. Without one, the request minus the instruction that declared it:
    the instruction is the sentence (up to its full stop, colon or line end) that holds the declaration; at the start, what follows it is the text; at the end, what comes before it;
    in the middle, the text around it. No declaration: the request itself."""
    if document is not None and str(document).strip():
        return norm(document).strip(), "document"
    t = norm(prompt).strip()
    m = declared(t)
    if not m:
        return t, "prompt"
    start = max((t.rfind(c, 0, m.start()) for c in ".!?:\n"), default=-1) + 1
    tail = _UNIT_END.search(t, m.end())
    end = tail.end() if tail else len(t)
    before, after = t[:start].strip(), t[end:].strip()
    if not before:
        return after, "prompt"
    if not after:
        return before, "prompt"
    return f"{before} {after}", "prompt"


# ================================================================================================ does the text look like a script?
# an instruction to US: an imperative at the start of a sentence ("Make a video ...", "Explica ..."), or a request phrase anywhere ("a video about", "I want a video", "can you")
_IMPERATIVE = re.compile(
    r"^(?:(?:please|por\s+favor|bitte|s['’]il\s+te\s+pla[iî]t)[,\s]+)?(?:make|create|generate|produce|build|render|write|give\s+me|show\s+me|explain|summari[sz]e|describe|turn\s+(?:this|it)\s+into|list|compare|"
    r"haz(?:me)?|crea(?:me)?|genera(?:me)?|explica(?:me)?|mu[eé]stra(?:me)?|resume|describe|escribe|compara|"
    r"fais|cr[ée]e|explique|erstelle|erkl[äa]re|mach|fai|spiega|fa[çc]a|maak|leg\s+uit)(?![\w])", re.I)
_REQUEST = re.compile(
    r"(?<![\w])(?:(?:a|an|the|my|one)\s+(?:short\s+|quick\s+|fun\s+|simple\s+)?(?:video|clip|reel|short)\s+(?:about|on|explaining|showing|for|that)|"
    r"i\s+(?:want|need|would\s+like)\s+(?:a|an|you\s+to|it\s+to|this\s+to)|i['’]d\s+like\s+(?:a|an|you\s+to)|(?:can|could|would)\s+you\s+(?:make|create|do|explain|turn|show)|"
    r"(?:un|una)\s+v[ií]deo\s+(?:sobre|de|acerca|que|para|explicando)|quiero\s+(?:un|una|que)|necesito\s+(?:un|una|que)|(?:puedes|podr[ií]as)\s+(?:hacer|crear|explicar)|me\s+gustar[ií]a\s+(?:un|una|que)|"
    r"\d+[- ](?:second|minute|segundo|minuto)s?\s+(?:video|v[ií]deo))(?![\w])", re.I)


# a sentence about the VIDEO rather than for the listener ("The video should start with a hook", "Add calm music", "La escena final ..."): a brief, not a script
_META = re.compile(r"(?<![\w])(?:the\s+video|this\s+video\s+(?:should|must|will\s+show)|scenes?|narrator|voice[- ]?over|background\s+music|music|intro|outro|subtitles|captions|slides?|footage|b[- ]roll|"
                   r"thumbnail|call\s+to\s+action|shots?\b|el\s+v[ií]deo|escenas?|narrador[a]?|locuci[oó]n|m[uú]sica|subt[ií]tulos|diapositivas?|toma[s]?\b)(?![\w])", re.I)
_SHOULD = re.compile(r"(?<![\w])(?:should|must|needs?\s+to|has\s+to|debe(?:r[ií]a)?|tiene\s+que|hay\s+que)(?![\w])", re.I)


def _is_meta(sentence: str) -> bool:
    return bool(_META.search(sentence) and (_SHOULD.search(sentence) or re.search(r"(?<![\w])(?:add|use|with|show|start|end|include|a[ñn]ade|usa|con|muestra|empieza|termina|incluye)(?![\w])", sentence, re.I)))


def _is_instruction(sentence: str) -> bool:
    return bool(_IMPERATIVE.search(sentence.strip(" \"'“”¿¡")) or _REQUEST.search(sentence))


_BULLET = re.compile(r"^\s*(?:[-*•·]|\d{1,2}[.)])\s+")


_SENT_END = re.compile(r"[.!?…]+[\"'”»)\]]*(?=\s|$)")   # a sentence ends at its mark only before a space or the end ("3.5 km", "e.g." inside a word never split a word)


def _sentences_of(text: str) -> List[str]:
    out, start = [], 0
    for m in _SENT_END.finditer(text):
        out.append(text[start:m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [s for s in out if s]


def script_signals(text: Any) -> Dict[str, Any]:
    """The numbers the heuristic decides on (also logged, never the words)."""
    t = norm(text).strip()
    w = words(t)
    sents = _sentences_of(t)
    finished = sum(1 for s in sents if re.search(r"[.!?…][\"'”»)\]]*$", s))
    lines = [ln for ln in t.splitlines() if ln.strip()]
    bullets = sum(1 for ln in lines if _BULLET.match(ln))
    first = sents[0] if sents else t
    instr = [s for s in sents if _is_instruction(s)]
    questions = sum(1 for s in sents if s.endswith("?"))
    meta = sum(1 for s in sents if _is_meta(s))
    mean = len(w) / max(1, len(sents))
    return {"words": len(w), "sentences": len(sents), "finished": finished, "instruction_sentences": len(instr), "instruction_first": _is_instruction(first),
            "meta_sentences": meta, "bullets": bullets, "lines": len(lines), "questions": questions, "mean_sentence_words": round(mean, 1)}


def looks_like_script(text: Any) -> bool:
    """A text that clearly looks like something to be READ ALOUD, not a request: long (60+ words, 4+ sentences), finished sentences (80 %+ end with a full stop, ! or ?),
    no instruction to us in its first sentence and almost none after (at most one in ten sentences), not a list of notes, not mostly questions, sentences of spoken length
    (6 to 40 words on average). Precision first: when in doubt, no (the request is then made as today, and a creator can still say "as written")."""
    s = script_signals(text)
    if s["words"] < ASK_MIN_WORDS or s["sentences"] < ASK_MIN_SENTENCES:
        return False
    if s["instruction_first"] or s["instruction_sentences"] > max(0, s["sentences"] // 10):
        return False
    if s["meta_sentences"] > max(0, s["sentences"] // 10):   # sentences that direct the video ("the video should start with ...", "add calm music") make it a brief
        return False
    if s["finished"] < 0.8 * s["sentences"]:
        return False
    if s["lines"] >= 3 and s["bullets"] >= 0.4 * s["lines"]:
        return False
    if s["questions"] > 0.5 * s["sentences"]:
        return False
    return 6 <= s["mean_sentence_words"] <= 40


# ================================================================================================ beats
_CLAUSE = re.compile(r"[,;:—–]\s")


def _sentences_split(text: str) -> List[str]:
    """Sentences, by paragraph; each sentence keeps its own words and punctuation. A paragraph end is marked by an empty string."""
    out: List[str] = []
    for para in re.split(r"\n\s*\n|\n", norm(text)):
        ss = _sentences_of(para)
        if ss:
            out.extend(ss)
            out.append("")
    return out


def _cut_long(sentence: str) -> List[str]:
    """A sentence over a beat's hard limit, cut at clause marks (comma, semicolon, colon, dash) into pieces of at most BEAT_MAX words; a piece still too long is cut at words, evenly."""
    if len(sentence.split()) <= HARD_BEAT_WORDS and len(sentence) <= HARD_BEAT_CHARS:
        return [sentence]
    pieces, cur = [], ""
    last = 0
    parts = []
    for m in _CLAUSE.finditer(sentence):
        parts.append(sentence[last:m.end()].strip())
        last = m.end()
    parts.append(sentence[last:].strip())
    for p in [x for x in parts if x]:
        if cur and (len((cur + " " + p).split()) > BEAT_MAX or len(cur) + len(p) + 1 > HARD_BEAT_CHARS):
            pieces.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}".strip()
    if cur:
        pieces.append(cur)
    out: List[str] = []
    for p in pieces:
        w = p.split()
        if len(w) <= HARD_BEAT_WORDS and len(p) <= HARD_BEAT_CHARS:
            out.append(p)
            continue
        n = max(math.ceil(len(w) / BEAT_MAX), math.ceil(len(p) / HARD_BEAT_CHARS))
        size = math.ceil(len(w) / n)
        out.extend(" ".join(w[i:i + size]) for i in range(0, len(w), size))
    return out


def split_beats(text: Any, aim: Optional[int] = None) -> List[str]:
    """The text as beats, by code: whole sentences packed up to about `aim` words (a paragraph end closes a beat once it has BEAT_MIN words), never more than BEAT_MAX words
    unless one sentence alone is longer (then cut at clause marks, at most HARD_BEAT_WORDS); a beat under BEAT_MIN words joins its neighbour. A text long enough to need more
    than MAX_BEATS beats packs more words per beat. Words, order and punctuation are the creator's: " ".join(result).split() == text.split()."""
    total = len(words(text))
    if total == 0:
        return []
    aim = aim or max(BEAT_AIM, math.ceil(total / (MAX_BEATS - 4)))
    top = max(BEAT_MAX, min(HARD_BEAT_WORDS, aim + 12))
    beats: List[str] = []
    cur: List[str] = []

    def n(parts: List[str]) -> int:
        return sum(len(p.split()) for p in parts)

    for s in _sentences_split(text):
        if s == "":   # a paragraph ends: close the beat when it is a beat already
            if cur and n(cur) >= BEAT_MIN:
                beats.append(" ".join(cur))
                cur = []
            continue
        for piece in _cut_long(s):
            if cur and (n(cur) + len(piece.split()) > top or (n(cur) >= aim) or len(" ".join(cur)) + len(piece) + 1 > HARD_BEAT_CHARS):
                beats.append(" ".join(cur))
                cur = []
            cur.append(piece)
    if cur:
        beats.append(" ".join(cur))
    merged: List[str] = []
    for b in beats:   # a beat too short to be a beat joins the one before (or the next, at the start), when the two still fit
        if merged and len(b.split()) < BEAT_MIN and len((merged[-1] + " " + b).split()) <= HARD_BEAT_WORDS and len(merged[-1]) + len(b) + 1 <= HARD_BEAT_CHARS:
            merged[-1] = merged[-1] + " " + b
        else:
            merged.append(b)
    if len(merged) > 1 and len(merged[0].split()) < BEAT_MIN and len((merged[0] + " " + merged[1]).split()) <= HARD_BEAT_WORDS:
        merged[1] = merged[0] + " " + merged[1]
        merged.pop(0)
    return merged


def same_words(a: Any, b: Any) -> bool:
    """The enforcement test: the same words in the same order (whitespace aside). Case and punctuation count: a changed comma is a changed text."""
    return words(a) == words(b)


# ================================================================================================ length
def seconds(text: Any, language: str = "en", beats: Optional[List[str]] = None) -> float:
    """Speaking time of the text, as the engine plans it: every beat's estimated speech (engine/length.estimate_speech: the language's measured rate) plus the silence
    around it. The real length comes from the measured audio."""
    from engine import length as length_mod   # pure (no AWS); imported here so this module stays light for the callers that only read words
    parts = beats if beats is not None else split_beats(text)
    return round(sum(length_mod.estimate_speech(b, language) + LEAD_S + TAIL_S for b in parts), 1)


def minutes_of(secs: float) -> float:
    """The video length the price is computed for (minutes, 4 decimals; the price counts started minutes, common/pricing.started_minutes)."""
    return round(max(0.25, secs / 60.0), 4)


def language_of(text: str, setting: Any = None) -> str:
    """The narration language the estimate uses: the form's language, else the text's own (engine/language.heuristic), else English."""
    if isinstance(setting, str) and setting not in ("", "auto"):
        return setting[:2].lower()
    try:
        from engine import language as lang_mod
        return lang_mod.heuristic(text) or "en"
    except Exception:   # noqa: BLE001
        return "en"


# ================================================================================================ the decision
@dataclass
class Decision:
    mode: str = "ours"                 # creator_text | ours | ask
    source: Optional[str] = None       # form | document | words | inferred
    evidence: Optional[str] = None     # the creator's own words that declared it
    text_from: Optional[str] = None    # prompt | document
    words: int = 0
    seconds: float = 0.0
    minutes: float = 0.0
    fingerprint: str = ""
    language: str = "en"
    too_long: bool = False             # longer than the longest video: never cut, the creator is told (code script_too_long)
    reason: Optional[str] = None       # why not: no_text, too_long, rewrite_asked, knob_off
    beats: List[str] = field(default_factory=list)
    span: Optional[Tuple[int, int]] = None   # R559 (brief reader): where the creator's narration sits in the request (None: today's rule finds it); the instructions around it are never spoken
    speakers: List[Optional[str]] = field(default_factory=list)   # R559: the speaker of each beat of a dialogue (labels like "Narrator 1:"); [] for a monologue
    reader_usd: float = 0.0            # R559: what the brief reader's call cost (the video's c_brief)

    @property
    def fixed(self) -> bool:
        return self.mode == "creator_text" and not self.too_long

    def option(self) -> Dict[str, Any]:
        """What the launcher writes into the video's request (`script_mode`) for the plan step: never the text itself (the plan step reads it again from the request or the
        document and checks the fingerprint)."""
        out = {"mode": "creator_text", "from": self.text_from, "source": self.source, "words": self.words, "seconds": self.seconds, "fingerprint": self.fingerprint}
        if self.span:
            out["span"] = [int(self.span[0]), int(self.span[1])]   # R559: offsets only, never the words
        return out   # (no quote of the words: the input of the workflow carries ids and switches only, R353)

    def price_key(self) -> str:
        """The part of the price token's fingerprint that binds the text: a changed text after the quote is re-reviewed (`price_changed`)."""
        return f"script:{self.words}:{self.fingerprint}" if self.fixed else ""

    def view(self) -> Dict[str, Any]:
        """What the review and the quote tell the apps (`script_mode`)."""
        out: Dict[str, Any] = {"mode": self.mode}
        for k in ("source", "text_from", "reason", "evidence"):
            if getattr(self, k):
                out[k] = getattr(self, k)
        if self.mode == "creator_text":
            out.update(words=self.words, seconds=int(round(self.seconds)), minutes=self.minutes, too_long=self.too_long, max_minutes=MAX_MINUTES)
        return out


# ================================================================================================ a dialogue (R559): "Narrator 1: “...” Narrator 2: “...”"
_LABEL = re.compile(r"(?:(?<=^)|(?<=[\s\"'\u201c\u201d.!?\u2026]))((?:narrator|speaker|voice|host|guest|person|man|woman|narrador[a]?|locutor[a]?|voz|hablante|\ub098\ub808\uc774\ud130|\ud654\uc790|\u30ca\u30ec\u30fc\u30bf\u30fc|\u8a71\u8005)\s*\d{1,2}|(?-i:[A-Z][\w]{1,14}))\s*[:\uff1a]\s*(?=[\"'\u201c\u2018\u00ab\u300c]|\S)", re.U | re.I)
_LABEL_NUMBERED = re.compile(r"^(?:narrator|speaker|voice|host|guest|person|man|woman|narrador[a]?|locutor[a]?|voz|hablante|\ub098\ub808\uc774\ud130|\ud654\uc790|\u30ca\u30ec\u30fc\u30bf\u30fc|\u8a71\u8005)\s*\d{1,2}$", re.I | re.U)


def turns(text: str) -> List[Tuple[Optional[str], str]]:
    """A dialogue as [(speaker id, what is said)]: lines labelled "Narrator 1:" / "Speaker 2:" / "Ana:" (two or more different labels, each used at least once, the first at the start of the text).
    The label is a name, never spoken, and the quotes around a line are not words. [] when the text is not a labelled dialogue (a monologue, one label, a colon in a sentence)."""
    t = norm(text).strip()
    marks = [m for m in _LABEL.finditer(t)]
    numbered = [m for m in marks if _LABEL_NUMBERED.match(m.group(1))]
    use = numbered if len({m.group(1).lower() for m in numbered}) >= 2 else []
    if not use:   # names ("Ana: ...", "Luis: ..."): only when the text starts with one and at least two names alternate
        names = list(marks)
        cnt: Dict[str, int] = {}
        for m in names:
            cnt[m.group(1)] = cnt.get(m.group(1), 0) + 1
        keep = {k for k, v in cnt.items() if v >= 1}
        use = [m for m in names if m.group(1) in keep] if len(keep) >= 2 and names and names[0].start() <= 2 and all(v >= 1 for v in cnt.values()) and len(keep) <= 4 else []
    if len(use) < 2 or use[0].start() > 2 or len({m.group(1).lower() for m in use}) < 2:
        return []
    out: List[Tuple[Optional[str], str]] = []
    for i, m in enumerate(use):
        end = use[i + 1].start() if i + 1 < len(use) else len(t)
        said = t[m.end():end].strip()
        if len(said) >= 2 and said[0] in "\"'\u201c\u2018\u00ab\u300c" and said[-1] in "\"'\u201d\u2019\u00bb\u300d":
            said = said[1:-1].strip()
        if said:
            out.append((re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKD", m.group(1).lower()).encode("ascii", "ignore").decode()) or f"speaker{i + 1}", said))
    return out if len(out) >= 2 else []


def split_turns(text: str) -> Tuple[List[str], List[Optional[str]]]:
    """(beats, speaker per beat) of a labelled dialogue: one beat per turn (a long turn is cut at sentence ends into beats of the same speaker). ([], []) for a monologue."""
    ts = turns(text)
    if not ts:
        return [], []
    beats: List[str] = []
    who: List[Optional[str]] = []
    for sp, said in ts:
        parts = split_beats(said) if len(said.split()) > BEAT_MAX else [said]
        for part in parts:
            beats.append(part)
            who.append(sp)
    return beats, who


def _measure(d: Decision, text: str, language: Any) -> Decision:
    d.words = len(words(text))
    d.language = language_of(text, language)
    tb, tw = split_turns(text)
    d.beats, d.speakers = (tb, tw) if tb else (split_beats(text), [])
    d.seconds = seconds(text, d.language, d.beats)
    d.minutes = minutes_of(d.seconds)
    d.fingerprint = fingerprint(text)
    d.too_long = d.minutes > MAX_MINUTES or len(d.beats) > MAX_BEATS
    if d.too_long:
        d.reason = "too_long"
    return d


def decide(prompt: Any, *, form: Any = None, documents: Optional[List[Dict[str, Any]]] = None, document_text: Optional[str] = None, language: Any = None,
           on: Optional[bool] = None, reading: Any = None) -> Decision:
    """The script mode of ONE request. `form`: the request field `script_mode` (as_written | about | auto). `documents`: the resolved documents (common/documents.resolve):
    a reference document in `verbatim` mode (the chip's Script, or words) is the text; `document_text`: its words (the caller reads them; None when it could not).
    `on`: the knob (None: read it). Off: always "ours" (reason knob_off)."""
    if not (enabled() if on is None else on):
        return Decision(reason="knob_off")
    form = form if form in FORM_VALUES else "auto"
    p = norm(prompt).strip()
    refs = [d for d in (documents or []) if isinstance(d, dict) and d.get("role") == "reference" and not d.get("source")]   # (a web page is always retold: R475)
    doc = refs[0] if refs else None
    if form == "about":
        return Decision(source="form", reason="form_about")
    if doc is not None:
        if form == "as_written" or doc.get("mode") == "verbatim":
            if document_text is None or len(words(document_text)) < MIN_WORDS:
                return Decision(source="document", reason="no_text")
            src = "form" if form == "as_written" else ("document" if doc.get("mode_source") == "user" else "words")
            m = declared(p)
            return _measure(Decision(mode="creator_text", source=src, text_from="document", evidence=m.group(0) if (m and src == "words") else None), document_text, language)
        return Decision(reason="document_notes")   # the chip says Notes (or the words did not ask): a video about the document, as today; no question
    m = declared(p)
    if reading is not None:   # R559: the brief reader split the request: the narration is its span, the instructions around it are never spoken (docs/BRIEF_READER_R559.md)
        got = _decide_read(norm(prompt), form, m, reading, language)
        if got is not None:
            return got
    if form == "as_written" or m:
        text, _ = creator_text(p)
        if m and form != "as_written" and wants_rewrite(p):
            return Decision(source="words", reason="rewrite_asked")
        if _count(text) < MIN_WORDS:
            return Decision(source="form" if form == "as_written" else "words", reason="no_text")
        return _measure(Decision(mode="creator_text", source="form" if form == "as_written" else "words", text_from="prompt", evidence=m.group(0) if m else None), text, language)
    if looks_like_script(p):
        return _measure(Decision(mode="ask", source="inferred", text_from="prompt"), p, language)
    return Decision()


def _decide_read(p: str, form: Any, m: Optional[re.Match], reading: Any, language: Any) -> Optional[Decision]:
    """The decision from the brief reader's span. None: the reader found no narration (today's rules go on, with the instruction sentences taken out of what they narrate: `creator_text_clean`).
    An answer of the creator (`forced`, or the form) beats the reading; explicit cue (an intro word, a declaration) -> creator_text; a text that only looks like speech and is long -> ask."""
    forced = getattr(reading, "forced", "") or ""
    if form == "about" or forced == "about":
        return Decision(source="form", reason="form_about")
    span = reading.narration
    if span is None:
        return None
    if getattr(reading, "unclear_split", False) and not forced and form != "as_written":
        d = Decision(source="inferred", text_from="prompt")   # the review asked the question; without an answer the safe reading is today's video (the request is written for the creator)
        return d
    if m and wants_rewrite(p) and form != "as_written" and not forced:
        return Decision(source="words", reason="rewrite_asked")
    text = p[span[0]:span[1]]
    ev = m.group(0) if m else (getattr(reading, "cue", False) and "narration") or None
    if form == "as_written" or forced == "as_written" or m or reading.cue:
        d = _measure(Decision(mode="creator_text", source="form" if form == "as_written" else ("form" if forced else "words"), text_from="prompt", evidence=ev if isinstance(ev, str) else None), text, language)
    elif len(words(text)) >= ASK_MIN_WORDS:
        d = _measure(Decision(mode="ask", source="inferred", text_from="prompt"), text, language)
    else:
        return None
    d.span = (span[0], span[1])
    return d


def creator_text_span(prompt: Any, span: Any) -> Optional[str]:
    """The narration of a request from the span the launcher decided (offsets into the request); None when it does not fit this request (then the plan step reads it the old way)."""
    try:
        a, b = int(span[0]), int(span[1])
    except (TypeError, ValueError, IndexError):
        return None
    t = norm(prompt)
    return t[a:b] if 0 <= a < b <= len(t) else None
