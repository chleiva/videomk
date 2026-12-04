"""R440 (docs/QA_DEFECTS_R440.md): small deterministic helpers for the defects the R438 QA verification found. No model, no network, USD 0. Everything here is read only behind the existing knobs
(`sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`); with the knobs off nothing in this module runs.

  clean_text        D11  raw HTML and entities out of a title or credit text ("<div class='fn'> Canale Grande</div>" is "Canale Grande")
  mismatch          D3/D4 does a candidate picture NAME another mission, year, ship or event than the beat does (Skylab for a Saturn V launch, Apollo XIII for Apollo 11)
  label_conflict    D7   does a lower-third label name a period or people the photograph's own title does not (a "Han Great Wall" on a Ming wall photo)
  real_caption      D7   the photograph's own title as a label
  illustrative_text D2   the "Illustrative image" notice, in the video's language
"""
import html
import re
from typing import Dict, Optional, Sequence, Tuple

from . import query_rewrite as qr

# ----------------------------------------------------------------------------- D11
_TAG = re.compile(r"<[^>]*>")


def clean_text(value: object, limit: int = 0) -> str:
    """Plain text of a title or credit: tags removed, entities unescaped (twice: some sources escape the markup itself), spaces collapsed, a space after an opening quote dropped."""
    t = html.unescape(html.unescape(str(value or "")))
    t = _TAG.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t.count('"') % 2 == 0:
        t = re.sub(r'\s+"(?=\s|$|[,.;)])', '"', t)    # a space inside a closing quote ...
    t = re.sub(r'(^|[\s(])"\s+(?=\S)', r'\1"', t)   # ... and inside an opening one
    return t[:limit] if limit else t


# ----------------------------------------------------------------------------- D2
ILLUSTRATIVE = {"en": "Illustrative image", "es": "Imagen ilustrativa", "fr": "Image d'illustration", "de": "Symbolbild", "pt": "Imagem ilustrativa", "it": "Immagine illustrativa"}


def illustrative_text(lang: str) -> str:
    """The notice for a picture that only illustrates the kind of thing (wrong place or period): the video's language when known, else English (an honest notice beats none)."""
    return ILLUSTRATIVE.get(str(lang or "en")[:2].lower(), ILLUSTRATIVE["en"])


# ----------------------------------------------------------------------------- D3 / D4: what a picture names
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


def _roman(s: str) -> Optional[int]:
    s = s.lower()
    if not s or any(ch not in _ROMAN for ch in s):
        return None
    total = 0
    for i, ch in enumerate(s):
        v = _ROMAN[ch]
        total += -v if i + 1 < len(s) and _ROMAN[s[i + 1]] > v else v
    return total


def _num(tok: str) -> Optional[int]:
    tok = tok.strip().lower()
    return int(tok) if tok.isdigit() else _roman(tok)


# Programmes and missions: a picture that names one the beat never names is another event ("Skylab" for a Saturn V launch). Gemini and STS need a number (the zodiac, a shuttle's abbreviation).
_MISSION = re.compile(r"\b(apollo|soyuz|vostok|voskhod|artemis|skylab|salyut|sputnik|voyager|challenger|gemini|sts)\b[\s\-–]*(?:no\.?\s*)?(\d{1,3}(?!\d)|[ivxl]{1,5}(?![a-z]))?", re.I)   # (R449: "Sputnik 1957" is not mission 195)
_NEEDS_NUMBER = frozenset({"gemini", "sts"})
_NASA_FRAME = re.compile(r"\bas(\d{2})[\-_]\d", re.I)          # NASA frame ids of the Apollo years: AS11-40-5903 is Apollo 11
_NASA_YEAR = re.compile(r"(?<![A-Za-z0-9])[sS](\d{2})[\-_]\d{3,}")   # S73-25654: a Kennedy frame of 1973
_KSC_YEAR = re.compile(r"(?<![a-z0-9])(?:ksc[-_ ]?)?(\d{2})p[cdh]?[-_]?\d{2,}", re.I)   # R449: KSC-69PC-377, ksc-69pc-382, 69PC-0412, KSC-98pc1004: the Kennedy Space Center's frame ids carry the year
_DATE8 = re.compile(r"(?<![0-9])((?:19|20)\d{2})(?=[01]\d[0-3]\d(?![0-9]))")   # KSC-20190716-PH_KLS01_0245: a date in the id
_SHIP = re.compile(r"\b(?:USS|HMS|RMS|USNS|HMAS|SS|MS|SMS|KMS)\s+([A-Z][A-Za-z]+)|\b(Titanic|Lusitania|Bismarck|Mayflower|Santa Maria|Victory|Endeavour|Beagle)\b")
_EVENT = re.compile(r"\b((?i:battle|siege|treaty|massacre|assassination|bombing|fall|surrender|sack|storming|coronation))\s+of\s+(?:the\s+)?([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?)")
_YEAR = re.compile(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)")
YEAR_GAP = 3   # years: a photograph this far from every year the beat names is another event (a restored print is a year or two off at most)


def missions(text: str) -> Dict[str, set]:
    """name -> the numbers it carries in `text` ({"apollo": {13}}; an empty set when named without a number)."""
    out: Dict[str, set] = {}
    t = str(text or "")
    for m in _MISSION.finditer(t):
        name = m.group(1).lower()
        raw = m.group(2)
        n = _num(raw) if raw else None
        if name in _NEEDS_NUMBER and n is None:
            continue
        s = out.setdefault(name, set())
        if n is not None:
            s.add(n)
    for m in _NASA_FRAME.finditer(t):
        out.setdefault("apollo", set()).add(int(m.group(1)))
    return out


def _yy(two: str) -> int:
    n = int(two)
    return 2000 + n if n <= 29 else 1900 + n


_ID_BEFORE = re.compile(r"(?:[A-Z0-9]*[A-Z][A-Z0-9]*|[A-Za-z]*[0-9][A-Za-z0-9]*)[-_]$")   # "GPN-", "0001c-", "IMG_": the piece of an id before a number ("mid-1969", "pre-1914" are words)
_DATE_AFTER = re.compile(r"[-/.][01]?\d(?:[-/.][0-3]?\d)?(?![0-9A-Za-z])")                    # 1969-07-24, 1969-07
_DATE_BEFORE = re.compile(r"(?<![0-9])[0-3]?\d[-/.][0-3]?\d[-/.]$")                           # 24-07-1969, 7/24/1969


def prose_years(text: str) -> set:
    """R451 (N6): the 4-digit years a text SAYS, never a piece of an id number. A token counts when it stands alone ("July 1969", "(1969)", "1960s", "in 1975.jpg") or in a date (1969-07-24, 24/07/1969); it does not when a letter
    touches it ("c1105", "2000px"), when it is a segment of an id ("GPN-2000-001164", "54d0001c-1105-494e-...": a hyphen or underscore with an id piece before it, or three or more digits after it)."""
    t = str(text or "")
    out: set = set()
    for m in _YEAR.finditer(t):
        a, b = m.start(), m.end()
        before, after = t[max(0, a - 16):a], t[b:b + 12]
        if before[-1:].isalpha() or (after[:1].isalpha() and not re.match(r"s(?![A-Za-z0-9])", after)):
            continue
        if _DATE_AFTER.match(after) or _DATE_BEFORE.search(before):
            out.add(int(m.group(1)))
            continue
        if _ID_BEFORE.search(before) or re.match(r"[-_][0-9]{3}", after) or (re.search(r"[A-Za-z0-9][-_]$", before) and re.match(r"[-_][A-Za-z0-9]", after)):
            continue
        out.add(int(m.group(1)))
    return out


def years_of(text: str) -> set:
    ys = prose_years(text)   # R451 (N6): was every 4-digit run that looks like a year, so "year:1105" (a piece of an Openverse id) and "year:2000" ("GPN-2000-001164") refused real pictures
    for m in _NASA_YEAR.finditer(str(text or "")):
        ys.add(1900 + int(m.group(1)))
    for m in _KSC_YEAR.finditer(str(text or "")):   # R449
        ys.add(_yy(m.group(1)))
    for m in _DATE8.finditer(str(text or "")):
        ys.add(int(m.group(1)))
    return ys


def _ships(text: str) -> set:
    return {(a or b).lower() for a, b in _SHIP.findall(str(text or ""))}


def _events(text: str) -> set:
    return {(k.lower() + " " + qr.norm(n)) for k, n in _EVENT.findall(str(text or ""))}


def mismatch(beat_text: str, cand_text: str, topic: str = "") -> str:
    """"" when the candidate picture may be the thing the beat is about, else why not: `mission:skylab`, `mission:apollo 13 vs 11`, `year:1973 vs 1969`, `ship:arizona`, `event:battle of x`. `beat_text` is the narration, the query and the
    alt of the beat; `topic` the video's title and description (a year or a mission named once for the whole video). Deterministic; unknown things never mismatch."""
    ctx = str(beat_text or "") + " " + str(topic or "")
    cm, bm = missions(cand_text), missions(ctx)
    for name, nums in cm.items():
        if name not in bm:
            return "mission:" + name
        if nums and bm[name] and not (nums & bm[name]):
            return "mission:%s %s vs %s" % (name, "/".join(str(x) for x in sorted(nums)), "/".join(str(x) for x in sorted(bm[name])))
    cs, bs = _ships(cand_text), _ships(ctx)
    if cs and bs and not (cs & bs):
        return "ship:" + sorted(cs)[0]
    ce, be = _events(cand_text), _events(ctx)
    if ce and be and not (ce & be):
        return "event:" + sorted(ce)[0]
    cy, by = {y for y in years_of(cand_text) if 1800 <= y <= 2100}, years_of(ctx)   # R451 (N6): a photograph's year is a plausible one (1800 to 2100)
    if cy and by and min(abs(a - b) for a in cy for b in by) >= YEAR_GAP:
        return "year:%d vs %d" % (min(cy, key=lambda a: min(abs(a - b) for b in by)), min(by, key=lambda b: min(abs(a - b) for a in cy)))
    return ""


def candidate_text(c: Dict[str, object]) -> str:
    """What a candidate says about itself: its title and its id (NASA frame ids carry the mission and the year); R449: also the date of its record and the start of its caption (a title of "Saturn Apollo Program" says nothing,
    its caption says Apollo 10)."""
    return " ".join(clean_text(c.get(k)) for k in ("alt", "id", "taken", "desc") if c.get(k))


# ----------------------------------------------------------------------------- D7: a label that names more than the photograph
# People, periods and dynasties: words a label must not carry when the photograph's own title says nothing of them (the reviewer already called the picture only an illustration).
PERIOD = frozenset("""han tang song ming qing yuan zhou qin sui shang roman byzantine ottoman mughal persian parthian kushan sassanid achaemenid abbasid umayyad mongol viking medieval ancient colonial victorian soviet nazi imperial
neolithic bronze iron stone renaissance baroque gothic arab arabian chinese indian greek egyptian mesopotamian babylonian assyrian incan aztec mayan inca maya polynesian austronesian tamil""".split())
_ERA = re.compile(r"\b(\d{1,2}(?:st|nd|rd|th)[\s-]century|bce|bc|ce|ad)\b", re.I)


def _label_claims(label: str) -> Tuple[set, set]:
    low = qr.norm(label).split()
    words = {w for w in low if w in PERIOD}
    return words, {int(y) for y in _YEAR.findall(label)}


def label_conflict(label: str, meta: str, illustrative: bool = False) -> bool:
    """The label names a period, a people or a year that the photograph's own title does not (its title says "Great Wall of China July 2006", the label "Han Great Wall"). For a picture the reviewer called only an illustration any
    such word counts; for an exact one only a year that is not in the title."""
    meta_n = " " + qr.norm(clean_text(meta)) + " "
    if not label.strip():
        return False
    words, years = _label_claims(label)
    my = years_of(meta)
    if years and my and not (years & my) and min(abs(a - b) for a in years for b in my) >= YEAR_GAP:
        return True
    if not illustrative:
        return False
    if _ERA.search(label) and not _ERA.search(clean_text(meta)):
        return True
    return any((" " + w + " ") not in meta_n for w in words)


_FILEISH = re.compile(r"(\d{5,}|[_]|\b(?:img|dsc|dscn|p\d{4,}|jpg|jpeg|png)\b)", re.I)
# R503 (deploy log 04c, V3): "2014-10-18 Suckling His Blankey", an Openverse photograph's own title (its uploader's date-prefixed file name), was drawn as the picture's name line. A title that is a
# camera's or a phone's file name, carries a date in file form, names a camera model or ends in a file extension is no name: it never becomes on-screen text (only a creator's own caption may say it).
_RAW_DATE = re.compile(r"^[\W]*(?:(?:1[89]|20)\d{2}[-_.](?:0?[1-9]|1[0-2])[-_.](?:0?[1-9]|[12]\d|3[01])|(?:0?[1-9]|[12]\d|3[01])[-_.](?:0?[1-9]|1[0-2])[-_.](?:1[89]|20)\d{2})(?!\d)"   # a date that OPENS the title
                       r"|(?:1[89]|20)\d{2}_(?:0[1-9]|1[0-2])_(?:[0-2]\d|3[01])"                                                                                    # or a date in underscores anywhere
                       r"|(?<!\d)(?:1[89]|20)\d{2}-(?:0[1-9]|1[0-2])-(?:[0-2]\d|3[01])\W*$")                                                                          # or an ISO date that closes it
_RAW_EXT = r"(?:jpe?g|png|heic|heif|webp|gif|tiff?|bmp|dng|raw|cr2|cr3|nef|arw|orf|rw2|mov|mp4|m4v|avi)"
_RAW_FILE = re.compile(r"\b(?:img|dsc|dscn|dscf|dsci|pxl|vid|mvimg|gopr|dji|imag|pict|cimg)[\s_-]*\d{2,}|\b(?:whatsapp (?:image|video)|screen ?shot|screenshot|captura de pantalla)\b|\." + _RAW_EXT + r"\b", re.I)
_RAW_TAIL_EXT = re.compile(r"\." + _RAW_EXT + r"\s*$", re.I)
_RAW_CAMERA = re.compile(r"\b(?:canon(?: eos)?|nikon|sony (?:ilce|dsc|alpha)|fujifilm|olympus (?:om|e)|panasonic(?: dmc)?|lumix|leica|pentax|gopro(?: hero)?|iphone|ipad|google pixel|samsung(?: galaxy)?|huawei|xiaomi|redmi|oneplus)"
                         r"[\s-]*(?:[a-z]{1,4}[\s-]?)?\d+[a-z0-9-]*\b", re.I)


def raw_title(text: object) -> bool:
    """R503: is this text a file's or a camera's name rather than a caption? A date in file form ("2014-10-18 ...", "18.10.2014", "2014_10_18"), a camera or phone file name ("IMG_1234",
    "DSC01234", "PXL_2023...", "WhatsApp Image ...", "Screenshot ..."), a file extension inside it, a camera model ("Canon EOS 5D", "iPhone 12", "Nikon D750"), or the long digit runs and underscores of
    `_FILEISH`. A descriptive file name ("Golden Gate Bridge at night.jpg") is judged without its extension."""
    t = clean_text(str(text or ""))
    if not t:
        return False
    stem = _RAW_TAIL_EXT.sub("", t)   # "Golden Gate Bridge at night.jpg" is judged by its words; the extension alone does not make it a camera's name
    return bool(_FILEISH.search(stem) or _RAW_DATE.search(stem) or _RAW_FILE.search(stem) or _RAW_CAMERA.search(stem))


def real_caption(meta: str, max_words: int = 5) -> str:
    """The photograph's own title as a short label, or "" when it is no caption (a file name, a camera number, one word)."""
    t = clean_text(meta)
    if not t or raw_title(t):   # (R503: a date-prefixed file name or a camera's name is no caption either)
        return ""
    cut = len(t)
    for ch in ",.;:|–—(":
        i = t.find(ch)
        if i >= 8:
            cut = min(cut, i)
    t = re.sub(r"\s+-\s+.*$", "", t[:cut]) if " - " in t[:cut] else t[:cut]
    t = re.sub(r"\s+(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?(?:\d{1,2},?\s+)?(?:1[0-9]{3}|20[0-9]{2})$", "", t, flags=re.I)   # a camera date at the end is not part of a name
    words = t.split()[:max(1, max_words)]
    while len(words) > 1 and words[-1].lower() in qr.STOP:
        words.pop()
    return " ".join(words).strip(" ,.;:-–—") if len(words) >= 2 else ""


# ----------------------------------------------------------------------------- D6: pacing
PACE_MAX_S = 10.0
_SHARP = frozenset({"image", "photo_frame", "clip", "gallery", "photo_collage", "map", "presenter"})


def pacing(scenes: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """The longest stretch of the video with no picture scene (a photograph, a gallery, a clip or a map; a text scene over a blurred backdrop does not count): {"longest_s", "at": the scene id it starts at, "over": bool (more than PACE_MAX_S)}."""
    best, best_at, run, run_at = 0.0, "", 0.0, ""
    for sc in scenes:
        if sc.get("type") in _SHARP:
            run, run_at = 0.0, ""
            continue
        if not run_at:
            run_at = str(sc.get("id") or "")
        run += float(sc.get("duration") or 0.0)
        if run > best:
            best, best_at = run, run_at
    return {"longest_s": round(best, 1), "at": best_at, "over": best > PACE_MAX_S}
