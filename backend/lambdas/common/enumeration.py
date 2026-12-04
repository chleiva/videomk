"""What the creator ENUMERATED: an explicit count ("six companies", "3 tips", "doce pasos") and the items they named ("Amazon, Apple, Google ..."), and the plain
checks of a script against it (docs/AI_FLOW_REDESIGN.md appendix A14; tracker R525).

Why: in the R524 QA video the request said "Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic - signed ..." and the script said "Eight tech giants,
including Apple, Google, Microsoft and OpenAI". The brief carried no typed "what the creator enumerated" and no check compared a number or a named list with the script.

Two readers, one shape  {"count": int | None, "noun": str, "names": [str], "evidence": str, "confidence": "high" | "low", "by": "model" | "keywords"}:
  * the request reading call's typed `enumeration` field (common/brief_reading.extras_of -> `from_model`): any language; every name must BE in the request (it is its own quote,
    the model cannot add one), the count must be written in its evidence quote as a digit or a number word, at most 12 names;
  * the keyword fallback (`keyword_read`, English and Spanish, precision first): only "<number> <plural noun> <: , - such as / como> A, B and C" where the list has exactly
    that many items. Anything less certain is left to the model.
`wish` merges them (a sure model reading wins; else the keyword one).

The checks (`count_claims`, `names_present`, `added_items`) are pure: no model, no AWS, no clock. The knob `enumeration_check_on` (OFF by default) is read by the callers
(engine/brief_problems.py, common/understood.py through the review endpoint, common/brief_reading.py for the extra field of the call); off: nothing here is called.
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

KNOB = "enumeration_check_on"
MAX_NAMES = 12
NAME_CHARS = 60
NOUN_CHARS = 40
MIN_COUNT, MAX_COUNT = 2, 20

# ------------------------------------------------------------------------------------------------ number words (folded: lower case, no accents), 2 to 20 where practical
_WORDS: Dict[str, Tuple[str, ...]] = {   # index i = the number i + 2
    "en": ("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split(),
    "es": ("dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte").split(),
    "fr": ("deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf vingt").split(),
    "de": ("zwei drei vier funf sechs sieben acht neun zehn elf zwolf dreizehn vierzehn funfzehn sechzehn siebzehn achtzehn neunzehn zwanzig").split(),
    "it": ("due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove venti").split(),
    "pt": ("dois tres quatro cinco seis sete oito nove dez onze doze treze catorze quinze dezesseis dezessete dezoito dezenove vinte").split(),
    "nl": ("twee drie vier vijf zes zeven acht negen tien elf twaalf").split(),
    "pl": ("dwa trzy cztery piec szesc siedem osiem dziewiec dziesiec").split(),
    "fi": ("kaksi kolme nelja viisi kuusi seitseman kahdeksan yhdeksan kymmenen").split(),
}
_EXTRA: Dict[str, Dict[str, int]] = {"pt": {"duas": 2, "quatorze": 14, "dezasseis": 16, "dezassete": 17, "dezanove": 19}, "de": {"fuenf": 5, "zwoelf": 12},
                                     "pl": {"dwie": 2, "dwoch": 2, "trzech": 3, "czterech": 4, "pieciu": 5, "szesciu": 6, "siedmiu": 7, "osmiu": 8}, "en": {"dozen": 12}, "es": {"docena": 12}}
NUMBER_WORDS: Dict[str, Dict[str, int]] = {lang: {**{w: i + 2 for i, w in enumerate(ws)}, **_EXTRA.get(lang, {})} for lang, ws in _WORDS.items()}
ALL_WORDS: Dict[str, int] = {}
for _ws in NUMBER_WORDS.values():
    for _w, _n in _ws.items():
        ALL_WORDS.setdefault(_w, _n)
_EN_WORD = {n: w for w, n in NUMBER_WORDS["en"].items() if w != "dozen"}
_ES_WORD = {n: w for w, n in NUMBER_WORDS["es"].items() if w != "docena"}


def fold(text: Any) -> str:
    """Lower case, no accents, every run of non-word characters one space (so "OpenAI's" is "openai s" and "Zürich" is "zurich")."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold().replace("ß", "ss")
    return " ".join(re.sub(r"[^\w]+", " ", t).split())


def number_word(n: int, loc: str) -> str:
    """The count as the plain lines say it: a word from 2 to 20 in English or Spanish, else digits."""
    return (_ES_WORD if loc == "es" else _EN_WORD).get(n) or str(n)


def words_for(language: Any) -> Dict[str, int]:
    """The number words a script in this language may use (English always: product names and quotes; unknown language: English and Spanish). Per language on purpose:
    "due" is two in Italian and a word in English, "elf" is eleven in German."""
    lang = str(language or "")[:2].lower()
    out = dict(NUMBER_WORDS["en"])
    out.pop("dozen", None)
    for extra in ([lang] if lang in NUMBER_WORDS else ["es"]):
        out.update(NUMBER_WORDS[extra])
    return out


def numbers_in(quote: Any) -> List[int]:
    """Every count 2..20 a quote writes, as digits or a number word of any language (the model's evidence check)."""
    out: List[int] = []
    for tok in fold(quote).split():
        n = int(tok) if tok.isdigit() and len(tok) <= 2 else ALL_WORDS.get(tok)
        if n and MIN_COUNT <= n <= MAX_COUNT and n not in out:
            out.append(n)
    return out


# ------------------------------------------------------------------------------------------------ the model's reading, validated
def from_model(raw: Any, prompt: Any) -> Optional[Dict[str, Any]]:
    """The reading call's `enumeration` answer made safe: {count, noun, names, evidence, confidence, by: "model"} or None (nothing enumerated, or nothing that survives).
      * names: only strings that ARE in the request (accent- and case-insensitive), at most MAX_NAMES, duplicates dropped; fewer than two names is no list;
      * count: an integer 2..20 that its evidence quote really writes (digits or a number word); the evidence must be in the request;
      * noun: kept only when the evidence or the request carries it."""
    if not isinstance(raw, dict):
        return None
    text = fold(prompt)
    if not text:
        return None
    padded = f" {text} "
    ev = " ".join(str(raw.get("evidence") or "").split())[:120]
    ev_ok = bool(ev) and f" {fold(ev)} " in padded
    count = raw.get("count")
    count = count if isinstance(count, int) and not isinstance(count, bool) and MIN_COUNT <= count <= MAX_COUNT else None
    if count is not None and not (ev_ok and count in numbers_in(ev)):
        count = None
    names: List[str] = []
    seen: set = set()
    for x in (raw.get("items") if isinstance(raw.get("items"), list) else [])[:MAX_NAMES * 2]:
        name = " ".join(str(x or "").split()).strip(" ,.;:-–—\"'“”")[:NAME_CHARS]
        f = fold(name)
        if not f or f in seen or f" {f} " not in padded or (f.isdigit() and len(f) < 3):   # a year is an item ("1914, 1939 and 1969"), a bare small number is not
            continue
        seen.add(f)
        names.append(name)
        if len(names) >= MAX_NAMES:
            break
    if len(names) < 2:
        names = []
    if count is None and not names:
        return None
    noun = " ".join(str(raw.get("noun") or "").split())[:NOUN_CHARS]
    if noun and f" {fold(noun)} " not in padded:
        noun = ""
    return {"count": count, "noun": noun, "names": names, "evidence": ev if ev_ok else "", "confidence": "high" if raw.get("confidence") == "high" else "low", "by": "model"}


def packed(e: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The reading as it travels (the memo, the request of the plan step), in the shape `from_model` reads back (so it is checked against the words again)."""
    if not e:
        return None
    return {"count": e.get("count") or 0, "noun": e.get("noun") or "", "items": list(e.get("names") or []), "evidence": e.get("evidence") or "", "confidence": e.get("confidence") or "low"}


# ------------------------------------------------------------------------------------------------ the keyword fallback (English, Spanish; the simplest case only)
_KW_NUM = "|".join(sorted(set(NUMBER_WORDS["en"]) | set(NUMBER_WORDS["es"]) - {"dozen", "docena"}, key=len, reverse=True))
_KW_LEAD = re.compile(r"(?<![\w$€£#.,])(?P<num>\d{1,2}|" + _KW_NUM + r")\s+(?P<noun>(?:[^\W\d_][\w'’-]*\s+){0,2}?[^\W\d_][\w'’-]{2,})"
                      r"(?P<sep>\s*[:(]\s*|\s+[-–—]\s+|\s*,\s*(?:(?:such\s+as|like|including|namely|como|incluyendo|incluidas?|incluidos?)\s+)?|\s+(?:such\s+as|like|including|namely|como|incluyendo|incluidas?|incluidos?)\s+)",
                      re.I)
_ITEM_TOK = r"[^\W_][\w'’.&+-]*"
_AND = re.compile(r"\s*,?\s+(?:and|&|y|e)\s+", re.I)
_UNITS = set("second seconds minute minutes min mins hour hours day days week weeks month months year years decade decades century centuries percent per cent times "
             "segundo segundos minuto minutos hora horas dia dias semana semanas mes meses ano anos decada decadas siglo siglos por ciento veces "
             "million millions billion billions thousand thousands hundred hundreds millon millones mil miles km kilometres kilometers miles metres meters feet kg pounds "
             "dollars euros dolares pesos usd eur gb mb am pm".split())


def keyword_read(prompt: Any) -> Optional[Dict[str, Any]]:
    """The keyword fallback: "<number> <plural noun> <: , - such as / como> A, B and C" (English and Spanish), accepted only when the list has exactly that many items;
    -> {count, noun, names, evidence, confidence: "high", by: "keywords"} or None."""
    text = " ".join(str(prompt or "").split())
    for m in _KW_LEAD.finditer(text):
        raw = m.group("num").lower()
        n = int(raw) if raw.isdigit() else NUMBER_WORDS["en"].get(fold(raw)) or NUMBER_WORDS["es"].get(fold(raw))
        noun = m.group("noun")
        if not n or not MIN_COUNT <= n <= MAX_COUNT or fold(noun).split()[0] in _UNITS or fold(noun).split()[-1] in _UNITS:
            continue
        names = _list_after(text[m.end():], n)
        if names:
            end = text.find(names[-1], m.end()) + len(names[-1])
            return {"count": n, "noun": noun, "names": names, "evidence": text[m.start():end][:120], "confidence": "high", "by": "keywords"}
    return None


def _list_after(rest: str, n: int) -> Optional[List[str]]:
    """The n items of "A, B, C and D" at the start of `rest`, or None when it is not exactly such a list. The "and" chosen is the one with n - 1 items before it."""
    clause = re.split(r"[.;:!?()\n]|\s[-–—]\s", rest, maxsplit=1)[0]
    for m in _AND.finditer(clause):
        head = [p.strip() for p in re.split(r"\s*,\s*", clause[:m.start()])]
        if len(head) != n - 1 or any(not re.fullmatch(_ITEM_TOK + r"(?:\s+" + _ITEM_TOK + r"){0,3}", p) for p in head):
            continue
        tail = re.split(r"\s*,\s*", clause[m.end():], maxsplit=1)[0]
        toks = re.findall(_ITEM_TOK, tail)
        if all(p[:1].isupper() or p[:1].isdigit() for p in head):
            keep: List[str] = []
            for t in toks:
                if not (t[:1].isupper() or t[:1].isdigit()) or len(keep) >= 4:
                    break
                keep.append(t)
        else:
            keep = toks[:max(len(re.findall(_ITEM_TOK, p)) for p in head)]
        if not keep:
            return None
        names = head + [" ".join(keep).rstrip(".,")]
        return names if len({fold(x) for x in names}) == n else None
    return None


def wish(prompt: Any, model: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """What the creator enumerated, surely: the model's reading when it is sure (`model`: the cleaned `from_model` answer), else the keyword fallback; None when neither is sure.
    A sure model reading without names takes the keyword names when the two counts agree (the keyword list is exact by construction)."""
    kw = keyword_read(prompt)
    m = model if isinstance(model, dict) and model.get("confidence") == "high" and (model.get("count") or model.get("names")) else None
    if m is None:
        return kw
    if kw and not m.get("names") and m.get("count") in (None, kw["count"]):
        return {**m, "count": kw["count"], "names": kw["names"], "noun": m.get("noun") or kw["noun"]}
    return dict(m)


def for_prompt(prompt: Any) -> Optional[Dict[str, Any]]:
    """`wish` for a request as this process reads it: the creator's own words (common/creative_brief.own_words), the request reading's `enumeration` field when a reading is
    bound for them and the knob `creative_brief_model_on` is on (`creative_brief.model_extras`), else the keyword fallback alone."""
    from common import creative_brief
    own = creative_brief.own_words(prompt)
    return wish(own, from_model(creative_brief.model_extras(own).get("enumeration"), own))


# ------------------------------------------------------------------------------------------------ the checks
def _alts(name: str) -> List[str]:
    """"Meta (Facebook)", "Meta/Facebook": the creator wrote both, so either one names the item. A plain name is itself."""
    parts = [fold(p) for p in re.split(r"\s*(?:\(|\)|/)\s*", name) if fold(p)] or [fold(name)]
    return parts + [m.group(1) for p in parts for m in [_ARTICLE.match(p)] if m]   # "the United States" is also "United States"


_ARTICLE = re.compile(r"^(?:the|el|la|los|las|le|les|l|der|die|das|il|lo|gli|o|os|as|de|het)\s+(.{3,})$")


def _name_rx(a: str, common: bool = False) -> str:
    """A folded name as a pattern: the word itself, a plural ending allowed, and (`common`: a lowercase noun such as a fruit, never a proper name like "Paris") a plural
    also found in the singular ("guavas" / "guava", "mangoes" / "mango")."""
    stems = [re.escape(a)] + ([re.escape(a[:-1]), re.escape(a[:-2])] if common and len(a) >= 5 and a.endswith("s") and " " not in a else [])
    return r"(?<![\w])(?:" + "|".join(stems) + r")(?:s|es)?(?![\w])"


def _found(name: str, folded_text: str) -> bool:
    return any(re.search(_name_rx(a, name[:1].islower()), folded_text) for a in _alts(name))


def names_present(names: Sequence[str], texts: Sequence[str]) -> Tuple[List[str], List[str]]:
    """(named, missing): which of the creator's names appear in the texts (narration and on-screen words), accent- and case-insensitive, a plural "s" allowed."""
    whole = " " + " ".join(fold(t) for t in texts) + " "
    named = [n for n in names if _found(n, whole)]
    return named, [n for n in names if n not in named]


_SENT = re.compile(r"(?<=[.!?;])\s+|\n+|\s+\|\s+")
_NUM_TOKEN = re.compile(r"(?<![\w$€£#.,])(\d{1,2}|[^\W\d_][\w-]*)(?![\w%]|[.,]\d)")


def _noun_match(a: str, b: str) -> bool:
    """Two folded words name the same thing: one is the other with a plural or gender ending ("company" / "companies", "empresa" / "empresas")."""
    if a == b:
        return True
    k = max(4, min(len(a), len(b)) - 2)
    return len(a) >= 4 and len(b) >= 4 and a[:k] == b[:k] and abs(len(a) - len(b)) <= 3


_NOT_THE_GROUP = set("of other others more another de otras otros otra otro mas autres autre weitere andere altre altri outras outros".split())


def count_claims(texts: Sequence[str], want: int, noun: str = "", names: Sequence[str] = (), language: Any = None) -> List[Tuple[int, str]]:
    """The counts the texts state that contradict the creator's count: [(the number said, the words around it)]. A number is a count of THE creator's things when
      (a) one of the three words after it is the creator's noun ("eight companies", "8 tech companies"), or
      (b) it stands in a sentence that names two or more of the creator's items and comes before the first of them ("Eight tech giants, including Apple, Google ...").
    Not counts: 1, a number followed by a unit ("6 minutes", "8 million"), a year, a decimal, a percentage, money."""
    vocab = words_for(language)
    noun_words = [w for w in fold(noun).split() if len(w) >= 4 and w not in _UNITS]
    out: List[Tuple[int, str]] = []
    for t in texts:
        for sent in _SENT.split(str(t or "")):
            f = fold(sent)
            if not f:
                continue
            toks = f.split()
            first_name = None
            if len(names) >= 2:
                where = [_first_at(n, f) for n in names]
                hits = [w for w in where if w is not None]
                first_name = min(hits) if len(hits) >= 2 else None
            for i, tok in enumerate(toks):
                n = int(tok) if tok.isdigit() and len(tok) <= 2 else vocab.get(tok)
                if not n or n == want or not MIN_COUNT <= n <= MAX_COUNT:
                    continue
                after = toks[i + 1:i + 4]
                if after and (after[0] in _UNITS or after[0] in _NOT_THE_GROUP):
                    continue   # "6 minutes", "two of them", "two other companies": not the creator's group
                if i > 0 and toks[i - 1] in ("top", "number", "no", "numero", "n", "chapter", "step", "paso", "capitulo", "nummer", "numero", "etape"):
                    continue
                by_noun = any(_noun_match(a, w) for a in after for w in noun_words)
                by_list = first_name is not None and len(" ".join(toks[:i])) < first_name
                if by_noun or by_list:
                    out.append((n, " ".join(toks[max(0, i - 2):i + 4])[:80]))
    return out


def _first_at(name: str, folded: str) -> Optional[int]:
    best = None
    for a in _alts(name):
        m = re.search(_name_rx(a, name[:1].islower()), folded)
        if m and (best is None or m.start() < best):
            best = m.start()
    return best


_LIST_SEP = re.compile(r"(\s*,\s*|\s*;\s*|\s+(?:and|&|y|e|et|und|ed|ja)\s+)", re.I)   # captured: the separators are kept (a list is joined by commas and "and" words only)
_AND_SEP = re.compile(r"\s+(?:and|&|y|e|et|und|ed|ja)\s+", re.I)
_LEAD_IN = re.compile(r"^(?:and|including|such\s+as|like|namely|plus|as\s+well\s+as|y|e|incluidas?|incluidos?|incluyendo|como|entre\s+ell[oa]s|et|notamment|dont|und|wie|darunter|tra\s+cui|tra\s+le\s+quali|ed|incluindo|en|zoals)\s+", re.I)
_CAP_TOK = re.compile(r"(?:[A-ZÁÉÍÓÚÑÄÖÜÀÈÌÒÙÂÊÎÔÛÇ0-9][\w'’.&+-]*)")


def _item_like(chunk: str) -> Optional[str]:
    """A list item a script presents next to the creator's: 1 to 4 capitalised words ("Meta", "Mistral AI"), else None."""
    c = _LEAD_IN.sub("", chunk.strip(" .!?\"“”'()")).strip()
    toks = c.split()
    if not 1 <= len(toks) <= 4 or not all(_CAP_TOK.fullmatch(t) for t in toks):
        return None
    return c


def added_items(texts: Sequence[str], names: Sequence[str]) -> List[str]:
    """Items the script presents IN the creator's list that the creator did not name: in a sentence (or an on-screen list) that names two or more of the creator's items, the
    capitalised entries of the same comma / "and" list ("Apple, Google, Meta and OpenAI": Meta). Lowercase lists (fruits) are not judged here (too uncertain)."""
    if len(names) < 2 or not any(n[:1].isupper() for n in names):
        return []
    out: List[str] = []

    def add(x: Optional[str]) -> None:
        if x and fold(x) not in {fold(y) for y in out} and not any(_found(n, " " + fold(x) + " ") for n in names):
            out.append(x)
    for t in texts:
        for sent in _SENT.split(str(t or "")):
            bits = _LIST_SEP.split(sent)
            chunks, seps = bits[0::2], [""] + bits[1::2]   # seps[i]: what joins chunk i to the one before it
            known = [i for i, c in enumerate(chunks) if any(_found(n, " " + fold(c) + " ") for n in names)]
            if len(known) < 2:
                continue
            lo, hi = known[0], known[-1]
            for i in range(lo + 1, hi):   # inside the creator's list
                if i not in known:
                    add(_item_like(chunks[i]))
            if lo > 1:   # "..., Meta, Apple and Google": a chunk before the first known one; never the sentence's first words alone ("Today, Apple and Google ...")
                add(_item_like(chunks[lo - 1]))
            j = hi + 1
            while j < len(chunks):   # after the last known one: whole items, then the leading capitalised words of a chunk joined by "and" ("... OpenAI and IBM signed it": IBM)
                got = _item_like(chunks[j])
                if got:
                    add(got)
                    j += 1
                    continue
                if _AND_SEP.fullmatch(seps[j]):
                    lead: List[str] = []
                    for tok in chunks[j].strip().split():
                        if not _CAP_TOK.fullmatch(tok.rstrip(".,")) or len(lead) >= 3:
                            break
                        lead.append(tok.rstrip(".,"))
                    add(" ".join(lead) or None)
                break
    return out[:MAX_NAMES]


def line_names(names: Sequence[str], limit: int = 60) -> str:
    """"Amazon, Apple, Google +3": the names in at most about `limit` characters."""
    out: List[str] = []
    for i, n in enumerate(names):
        cand = ", ".join(out + [n])
        if out and len(cand) > limit and i < len(names) - 1:   # never "+1": the last name is written
            return ", ".join(out) + f" +{len(names) - i}"
        out.append(n)
    return ", ".join(out)
