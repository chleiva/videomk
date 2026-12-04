"""Locale-aware numbers for the scenes: ONE parser and ONE formatter, so '3,3 millones' is 3.3 million in a Spanish video and never 33.

English writes 1,234.5 (comma groups thousands, point is the decimal mark); Spanish writes 1234,5 or 1.234,5 (RAE: decimal comma; from five digits a
non-breaking space groups thousands). The director may send either form, so the parser reads the shape of the text first and the video's language only when
the shape is ambiguous:

  both marks present            the LAST one is the decimal mark ("1.234,5" and "1,234.5" are both 1234.5)
  one mark, repeated            thousands ("1.234.567", "1,234,567")
  one mark, once, not 3 digits after it, or a leading 0       decimal ("3,3", "12,5", "0,500", "1234.56")
  one mark, once, exactly 3 digits after a 1-3 digit head     ambiguous ("1.234", "3,300"): the language decides (en: "," groups; es: "." groups)
  spaces / NBSP / thin space / apostrophe between 3-digit groups    thousands

A separator is never dropped silently: text that does not fit a pattern is not a number (parse returns None / raises ValueError).

The language of the video is carried by a context variable (`language_scope`) that the renderer sets around every scene draw and `plan.validate_plan` around
every sanitize, so the shared helpers need no extra argument; every function also takes an explicit `lang`.
"""
import contextlib
import contextvars
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

NBSP = " "
_SEPS = "    '’"
_LANG: "contextvars.ContextVar[str]" = contextvars.ContextVar("vmk_number_language", default="en")

# one number token: digits with optional , . and group spaces inside; or a leading-mark decimal (".5", ",5")
_TOKEN = r"(?:\d[\d.,    '’]*\d|\d|[.,]\d+)"
_PARSE = re.compile(r"^(?P<pre>[^\d\-+−.,]*)(?P<sign>[+\-−]?)(?P<num>" + _TOKEN + r")(?P<suf>.*)$", re.S)
_FULL = re.compile(r"^\s*(?P<sign>[+\-−]?)\s*(?P<num>" + _TOKEN + r")\s*$")
_GROUPED = re.compile(r"^\d{1,3}(?:[" + re.escape(_SEPS) + r"]\d{3})+(?:[.,]\d+)?$")


# Languages that write the decimal mark as a comma. They all share one style here, the one built for Spanish ("es"): a decimal comma, and a non-breaking space
# between thousands from five integer digits (the international form, right in French, Polish and Finnish; German, Italian, Dutch and Brazilian Portuguese more
# often group with a point, "12.345,6", but read the spaced form without doubt). Parsing accepts both groupings.
COMMA_LANGUAGES = ("es", "fr", "de", "it", "pt", "nl", "pl", "fi")


def norm_lang(lang: Optional[str]) -> str:
    """The number STYLE of a language: 'es' (decimal comma) for 'es', 'es-MX', 'Spanish', 'fr', 'de', ...; 'en' (decimal point) for everything else."""
    s = str(lang or "").strip().lower()
    return "es" if s[:2] in COMMA_LANGUAGES and not s.startswith("eng") or s.startswith("span") else "en"


def current_language() -> str:
    return _LANG.get()


@contextlib.contextmanager
def language_scope(lang: Optional[str]) -> Iterator[None]:
    tok = _LANG.set(norm_lang(lang))
    try:
        yield
    finally:
        _LANG.reset(tok)


def parse_amount(token: str, lang: Optional[str] = None) -> Optional[Tuple[float, int, bool]]:
    """'1.234,5' -> (1234.5, 1, True). (value, decimals, grouped); None when the text is not a well-formed number."""
    lg = norm_lang(lang) if lang is not None else _LANG.get()
    s = str(token).strip()
    if not s:
        return None
    grouped = False
    if re.search(r"[" + re.escape(_SEPS) + r"]", s):
        if not _GROUPED.match(s):
            return None                                  # "1 2" or "12 34": not a thousands grouping
        s = re.sub(r"(?<=\d)[" + re.escape(_SEPS) + r"](?=\d{3}(?:\D|$))", "", s)
        grouped = True
    dots, commas = s.count("."), s.count(",")
    if dots and commas:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        head, _, tail = s.rpartition(dec)
        if dec in head or not re.fullmatch(r"\d{1,3}(?:%s\d{3})+" % re.escape(thou), head):
            return None
        s, grouped = head.replace(thou, "") + "." + tail, True
    elif dots or commas:
        mark = "." if dots else ","
        n = dots or commas
        if n > 1:
            if not re.fullmatch(r"\d{1,3}(?:%s\d{3})+" % re.escape(mark), s):
                return None
            s, grouped = s.replace(mark, ""), True
        else:
            head, _, tail = s.partition(mark)
            ambiguous = len(tail) == 3 and 1 <= len(head) <= 3 and not head.startswith("0") and head != ""
            if ambiguous:
                thousands = (lg == "en" and mark == ",") or (lg == "es" and mark == ".")
            else:
                thousands = False
            if thousands:
                s, grouped = head + tail, True
            else:
                s = (head or "0") + "." + tail
    try:
        val = float(s)
    except ValueError:
        return None
    decimals = len(s.split(".")[1]) if "." in s else 0
    return val, decimals, grouped


def parse_float(x, lang: Optional[str] = None) -> float:
    """A plain number from a director value (int, float or a string such as '3,3' / '1.234,5'). Raises ValueError for anything else (never a silent 33)."""
    if isinstance(x, bool):
        raise ValueError("not a number")
    if isinstance(x, (int, float)):
        return float(x)
    m = _FULL.match(str(x))
    if not m:
        raise ValueError(f"not a number: {x!r}")
    p = parse_amount(m.group("num"), lang)
    if not p:
        raise ValueError(f"not a number: {x!r}")
    return -p[0] if m.group("sign") in ("-", "−") else p[0]


def parse_number(s: str, lang: Optional[str] = None):
    """'$1,250.5M' -> ('$', 1250.5, 1, 'M', True); '3,3 millones' in Spanish -> ('', 3.3, 1, ' millones', False). None when there is no number."""
    m = _PARSE.match(str(s).strip())
    if not m:
        return None
    p = parse_amount(m.group("num"), lang)
    if not p:
        return None
    val, dec, grouped = p
    if m.group("sign") in ("-", "−"):
        val = -val
    return m.group("pre"), val, dec, m.group("suf"), grouped


def format_number(val: float, decimals: int, grouped: bool, lang: Optional[str] = None) -> str:
    """English: '1,250.5' (grouped when asked or from 10 000); Spanish: '1250,5', and from five integer digits '12 345,6' with a non-breaking space (RAE)."""
    lg = norm_lang(lang) if lang is not None else _LANG.get()
    if lg == "es":
        s = f"{abs(val):.{decimals}f}"
        ip, _, fp = s.partition(".")
        if len(ip) >= 5:
            ip = f"{int(ip):,}".replace(",", NBSP)
        out = ip + ("," + fp if fp else "")
        return ("-" if val < 0 and float(s) != 0 else "") + out
    return f"{val:,.{decimals}f}" if grouped or abs(val) >= 10000 else f"{val:.{decimals}f}"


def canonical(val: float, decimals: int) -> str:
    """Machine form kept in a plan: a plain decimal point, no grouping ('1250.5'), the same in every language."""
    return f"{val:.{max(0, decimals)}f}"


_CANON = re.compile(r"^-?\d+(\.\d+)?$")


def is_canonical(s) -> bool:
    return isinstance(s, str) and bool(_CANON.match(s))


def localize(s: str, lang: Optional[str] = None) -> str:
    """Re-mark an English-formatted plain number string for the video's language ('3.5%' -> '3,5%' in Spanish). Strings with a thousands comma are left alone."""
    lg = norm_lang(lang) if lang is not None else _LANG.get()
    if lg != "es" or "," in s:
        return s
    return re.sub(r"(?<=\d)\.(?=\d)", ",", s)


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
# R537 (docs/LANGUAGES.md "Numbers on screen"): the numbers IN FREE TEXT the planner writes for the screen (a stat card's value, a big word over a picture, chart and table
# labels, timeline dates, kickers) are written the way the video's language writes them. Only the separators change, never a digit; text that already follows the
# language is returned unchanged (idempotent); anything that is not clearly a number in the other convention is left as it is. The SPOKEN text is never touched.
# One function for every scene: engine/number_localise.py walks the scenes of a timeline and calls `localise_text` on every drawn text field.

NNBSP = "\u202f"               # narrow no-break space: French and German write "12 %"
_GROUP_SP = "\u00a0\u2009\u202f"   # no-break, thin and narrow no-break space: the thousands groups numfmt writes ("12 345,6")
PERCENT_SPACE_LANGUAGES = ("fr", "de")
# a number token in running text: digits grouped by no-break spaces (with a decimal part), or digits with . and , inside. Never preceded by a letter, a digit, a mark or
# an identifier character ("v1.2", "A4.5", "#3.5", "x_1.5"), so codes and versions are left alone; a unit may follow at once ("1.2km").
_TEXT_TOKEN = re.compile(r"(?<![\w.,/#:@" + _GROUP_SP + r"])(\d{1,3}(?:[" + _GROUP_SP + r"]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)(?![.,]?\d)", re.U)
_SPOKEN_TOKEN = re.compile(r"\d+(?:[.,\u00a0\u202f]\d+)*")
# a number right after one of these words is a version, a model or a section ("Web 2.0", "iOS 17.2", "Kapitel 3.1"): never changed
_VERSION_WORDS = frozenset("""version versión versione versão versie wersja versio v ver web ios ipados macos android windows python java php node http https html css usb bluetooth wi-fi wifi
ipv firmware release kapitel chapter capítulo capitolo chapitre hoofdstuk rozdział luku section abschnitt sección sezione article artikel artículo articolo art art. nr nr. no no. §
paragraph absatz punkt gpt claude llama gemini""".split())
_TIME_AFTER = re.compile(r"^\s*(?:uhr\b|h\b|heures?\b|horas?\b|ore\b|uur\b)", re.I)


def _digits_grouped(ip: str, style: str) -> str:
    """Integer digits in the language's grouping: English '1,234,567'; the comma languages a no-break space from five digits ('12 345'), four digits plain (numfmt.format_number)."""
    if style == "es":
        return f"{int(ip):,}".replace(",", NBSP) if len(ip) >= 5 else ip
    return f"{int(ip):,}"


def _as(ip: str, frac: Optional[str], style: str, grouped: bool) -> str:
    head = _digits_grouped(ip, style) if grouped or (style == "es" and len(ip) >= 5) else ip
    if frac is None:
        return head
    return head + ("," if style == "es" else ".") + frac


def _spoken_values(spoken: str, lang: Optional[str]) -> Dict[str, float]:
    """digits -> value of every number the voice says, read the way the video's language reads it ('1,2' -> {'12': 1.2} in German)."""
    out: Dict[str, float] = {}
    for m in _SPOKEN_TOKEN.finditer(str(spoken or "")):
        tok = m.group(0).strip(" .,")
        p = parse_amount(tok, lang) if tok else None
        if p:
            out.setdefault(re.sub(r"\D", "", tok), p[0])
    return out


def localise_token(tok: str, lang: Optional[str], spoken: Optional[Dict[str, float]] = None) -> Tuple[str, Optional[str]]:
    """One number token -> (as the language writes it, None) or (unchanged, reason) when it cannot be decided. Rules in docs/LANGUAGES.md "Numbers on screen"."""
    style = norm_lang(lang)
    if re.search("[" + _GROUP_SP + "]", tok):        # '12 345,6' / '12 345.6': the groups are clear, only the decimal mark can be foreign
        ip_g, mark, frac = re.match(r"^([\d" + _GROUP_SP + r"]+)(?:([.,])(\d+))?$", tok).groups()
        if mark is None or (mark == "," and style == "es") or (mark == "." and style == "en"):
            return tok, None
        return _as(re.sub(r"\D", "", ip_g), frac, style, True), None
    dots, commas = tok.count("."), tok.count(",")
    if not dots and not commas:
        return tok, None
    if dots and commas:                              # both marks: the last is the decimal mark ('1,234.5' English, '1.234,5' German)
        dec = "." if tok.rfind(".") > tok.rfind(",") else ","
        thou = "," if dec == "." else "."
        head, _, tail = tok.rpartition(dec)
        if dec in head or not re.fullmatch(r"\d{1,3}(?:%s\d{3})+" % re.escape(thou), head):
            return tok, "malformed"
        if (dec == "," and style == "es") or (dec == "." and style == "en"):
            return tok, None
        return _as(head.replace(thou, ""), tail, style, True), None
    mark = "." if dots else ","
    if (dots or commas) > 1:                         # one mark, repeated: thousands groups ('1,234,567'), else not a number (a date, an address, a version: unchanged)
        if not re.fullmatch(r"\d{1,3}(?:%s\d{3})+" % re.escape(mark), tok):
            return tok, None
        if (mark == "," and style == "en") or (mark == "." and style == "es"):
            return tok, None
        return _as(tok.replace(mark, ""), None, style, True), None
    head, _, tail = tok.partition(mark)
    ambiguous = len(tail) == 3 and 1 <= len(head) <= 3 and not head.startswith("0")
    native_dec = "," if style == "es" else "."
    if not ambiguous:                                # a decimal mark ('1.2', '0.500', '3,14159', '1234.5')
        return (tok, None) if mark == native_dec else (head + native_dec + tail, None)
    # '1.234' / '3,300': a thousands group or a decimal mark. The voice decides when it says the same digits; else the text is left as written (and noted)
    said = (spoken or {}).get(head + tail)
    as_dec, as_thou = float(head + "." + tail), float(head + tail)
    if said is not None and abs(said - as_dec) < 1e-9:
        return (tok, None) if mark == native_dec else (head + native_dec + tail, None)
    if said is not None and abs(said - as_thou) < 1e-9:
        return (tok, None) if mark != native_dec else (_as(head + tail, None, style, style == "en"), None)
    return tok, ("ambiguous" if style == "es" else None)   # in an English-style video the English reading is the convention: nothing to note


def localise_text(text: Any, lang: Optional[str], spoken: str = "") -> Tuple[Any, List[str]]:
    """Free text drawn on screen -> (the same text with every number written the way `lang` writes it, notes). `spoken`: what the voice says over the scene (its
    digits settle '1.234' / '3,300'). Not a string, or no digit: returned as it is. Never changes a digit, a year (no marks), a code, a version, a date or an address."""
    if not isinstance(text, str) or not re.search(r"\d", text):
        return text, []
    lg2 = str(lang or "").strip().lower()[:2]
    said = _spoken_values(spoken, lang) if spoken else {}
    notes: List[str] = []
    out: List[str] = []
    pos = 0
    for m in _TEXT_TOKEN.finditer(text):
        tok = m.group(1)
        before, after = text[:m.start()], text[m.end():]
        prev = re.search(r"([^\s]+)\s*$", before)
        skip = bool(prev and prev.group(1).lower().strip("()[]\"'«»„“") in _VERSION_WORDS) or bool(re.fullmatch(r"\d{1,2}[.:]\d{2}", tok) and _TIME_AFTER.match(after))   # "10.30 Uhr" is a clock time; "1.5 h" is a length of time
        new, why = (tok, None) if skip else localise_token(tok, lang, said)
        if why == "ambiguous":
            notes.append(f"ambiguous number {tok!r} left as written")
        out.append(text[pos:m.start()] + new)
        pos = m.end()
        if lg2 in PERCENT_SPACE_LANGUAGES and not skip:   # French and German: a narrow no-break space before the per cent sign ("12 %"); one already there (any space) becomes the narrow one
            pm = re.match("^[ " + _GROUP_SP + "]?%", after)
            if pm and pm.group(0) != NNBSP + "%":
                out.append(NNBSP + "%")
                pos = m.end() + len(pm.group(0))
    out.append(text[pos:])
    return "".join(out), notes
