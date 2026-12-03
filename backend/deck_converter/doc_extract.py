"""R408: documents as script or notes (docs/REFERENCE_DOCUMENTS_R404.md sections 2 and 3, slice 1). Pure Python, no network, no model, no subprocess: runs inside the sandboxed
deck converter (no route out). Everything here treats the file as hostile.

  kind_of_doc(raw, ext)       the type by MAGIC BYTES (the name is only a hint); raises DeckError for anything else
  extract(raw, ext)           {"text", "words", "chars", "pages", "format", "headings"} for .txt .md .rtf .docx; DeckError with a `doc_*` code on a refusal
  classify_pdf(info, pages)   role for a PDF from deterministic signals: deck | reference | ask (R404 section 2.2); pure, `info` is `pdfinfo` text, `pages` the text of each page
  clean_pdf_text(pages)       joined text of a text PDF: hyphenated line ends joined, repeated headers/footers and bare page numbers dropped

Limits (knobs by environment in the converter, defaults as in the design): 20 MB a file, 300,000 characters of text, 200 pages. Extracted text is never logged (counts and codes only).
No macro or script is run; no external relationship, link or object is followed or fetched (a .docx is read as XML with defusedxml: no DTD, no entities); zip bomb limits as deck_safe.
"""
import io
import os
import re
import statistics
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import defusedxml.ElementTree as SafeET
from defusedxml.common import DefusedXmlException

from deck_safe import DeckError, OLE_MAGIC, ZIP_MAGIC, _read_bounded, _safe_name

MAX_DOC_BYTES = int(os.environ.get("DOC_MAX_MB", "20")) * 1024 * 1024
MAX_DOC_CHARS = int(os.environ.get("DOC_MAX_CHARS", "300000"))
MAX_DOC_PAGES = int(os.environ.get("DOC_MAX_PAGES", "200"))
WORDS_PER_PAGE = 450            # a page of a text file or a Word file for the price and the chip (a PDF has its real page count)
DOC_FORMATS = ("docx", "txt", "md", "rtf")
MAX_ENTRIES, MAX_TOTAL, MAX_ENTRY, MAX_RATIO = 2000, 200 * 1024 * 1024, 80 * 1024 * 1024, 250
_DOCX_FORBIDDEN = re.compile(r"(^|/)vbaproject[^/]*$|(^|/)vbadata\.xml$|^word/activex/|oleobject\d*\.bin$|\.(exe|dll|js|vbs|bat|cmd|ps1|sh|jar)$", re.I)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# ---------------------------------------------------------------- the type, by content
def kind_of_doc(raw: bytes, ext: str) -> str:
    """'docx' | 'rtf' | 'txt' | 'md' | 'pdf'. The declared extension picks between text kinds; the bytes must agree (a zip is never accepted as .txt, nor a text as .docx)."""
    head = raw[:16]
    if head.startswith(OLE_MAGIC):
        raise DeckError("doc_encrypted", "OLE container (legacy .doc or a protected Office file)")
    if ext == "pdf":
        if not head.startswith(b"%PDF-"):
            raise DeckError("doc_unsupported", "not a pdf")
        return "pdf"
    if ext == "docx":
        if not head.startswith(ZIP_MAGIC):
            raise DeckError("doc_unsupported", "not a zip package")
        return "docx"
    if ext == "rtf":
        if not raw[:64].lstrip().startswith(b"{\\rtf"):
            raise DeckError("doc_unsupported", "not rtf")
        return "rtf"
    if ext in ("txt", "md"):
        utf16 = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        if head.startswith((ZIP_MAGIC, b"%PDF-")) or raw[:64].lstrip().startswith(b"{\\rtf") or (b"\x00" in raw[:4096] and not utf16):
            raise DeckError("doc_unsupported", "not a text file")
        return ext
    raise DeckError("doc_unsupported", "extension")


# ---------------------------------------------------------------- shared text clean-up
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def clean(text: str) -> str:
    """Newlines normalised, control and invisible characters removed, lines trimmed, no more than one blank line in a row."""
    t = _CTRL.sub("", text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n\n"))
    lines = [ln.rstrip() for ln in t.split("\n")]
    out: List[str] = []
    for ln in lines:
        if not ln.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        out.append(ln)
    return "\n".join(out).strip()


def words_of(text: str) -> int:
    return len(text.split())


def _result(fmt: str, text: str, pages: Optional[int] = None, headings: Optional[List[str]] = None) -> Dict[str, Any]:
    text = clean(text)
    if len(text) > MAX_DOC_CHARS:
        raise DeckError("doc_too_large", f"{len(text)} characters")
    w = words_of(text)
    if w < 1:
        raise DeckError("doc_empty", "no text")
    est = max(1, -(-w // WORDS_PER_PAGE))
    return {"format": fmt, "text": text, "words": w, "chars": len(text), "pages": int(pages) if pages else est, "headings": (headings or [])[:60]}


# ---------------------------------------------------------------- .txt and .md
def decode_text(raw: bytes) -> str:
    """BOM, then UTF-8, UTF-16 (with a BOM), then cp1252 as the last resort (never an error: a text file always reads)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


_MD_IMG = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_FENCE = re.compile(r"^\s*(```|~~~)[^\n]*$", re.M)
_MD_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$", re.M)
_MD_EMPH = re.compile(r"(\*\*|__|\*|_|~~)(?=\S)(.+?)(?<=\S)\1")


def strip_markdown(text: str) -> Tuple[str, List[str]]:
    """Light: headings keep their words (and are listed), links keep their text, images and code fences go, emphasis marks go. No HTML is interpreted (tags are plain text)."""
    heads = [m.group(2) for m in _MD_HEAD.finditer(text)]
    t = _MD_FENCE.sub("", text)
    t = _MD_IMG.sub("", t)
    t = _MD_LINK.sub(r"\1", t)
    t = _MD_HEAD.sub(lambda m: m.group(2), t)
    t = _MD_EMPH.sub(r"\2", t)
    t = re.sub(r"^\s{0,3}>\s?", "", t, flags=re.M)
    t = re.sub(r"^\s*([-*+]|\d+[.)])\s+", lambda m: "- " if m.group(1) in "-*+" else m.group(0), t, flags=re.M)
    return t, heads[:60]


# ---------------------------------------------------------------- .rtf (a small tokenizer; every object, picture and field result is dropped)
_RTF_TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")
_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "objdata", "objclass", "fldinst", "header", "headerl", "headerr", "headerf", "footer", "footerl", "footerr", "footerf",
             "footnote", "datastore", "themedata", "latentstyles", "listtable", "listoverridetable", "rsidtbl", "generator", "colorschememapping", "xmlnstbl", "filetbl", "revtbl",
             "private", "userprops", "nonshppict", "shpinst", "bkmkstart", "bkmkend", "annotation", "atnauthor", "falt", "panose", "template", "mmathPr"}
_RTF_SPECIAL = {"par": "\n", "pard": "", "line": "\n", "tab": "\t", "page": "\n\n", "sect": "\n\n", "row": "\n", "cell": " | ", "emdash": "\u2014", "endash": "\u2013", "bullet": "\u2022",
                "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c", "rdblquote": "\u201d", "emspace": " ", "enspace": " ", "qmspace": " "}
_RTF_MAX_TOKENS = 6_000_000


def extract_rtf(raw: bytes) -> str:
    s = raw.decode("latin-1")
    out: List[str] = []
    stack: List[Tuple[bool, int]] = []   # (skipping, how many characters follow a \uN)
    skip, uc, pending_skip = False, 1, 0
    first_group = True
    n = 0
    for m in _RTF_TOKEN.finditer(s):
        n += 1
        if n > _RTF_MAX_TOKENS:
            raise DeckError("doc_too_large", "rtf token limit")
        word, num, hexa, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, uc))
            if len(stack) > 200:
                raise DeckError("doc_unsafe", "rtf nesting")
            continue
        if brace == "}":
            if stack:
                skip, uc = stack.pop()
            continue
        if sym is not None:
            if sym == "*":
                skip = True   # an ignorable destination: dropped whole
            elif not skip and sym in "\\{}":
                out.append(sym)
            elif not skip and sym == "~":
                out.append("\u00a0")
            elif not skip and sym == "-":
                pass
            elif not skip and sym == "_":
                out.append("-")
            continue
        if hexa is not None:
            if pending_skip:
                pending_skip -= 1
            elif not skip:
                out.append(bytes([int(hexa, 16)]).decode("cp1252", "replace"))
            continue
        if word is not None:
            if word in _RTF_SKIP:
                skip = True
            elif word == "uc" and num:
                uc = max(0, min(8, int(num)))
            elif word == "u" and num and not skip:
                cp = int(num)
                cp = cp + 65536 if cp < 0 else cp
                out.append(chr(cp) if 0 < cp < 0x110000 and not 0xD800 <= cp <= 0xDFFF else "?")
                pending_skip = uc
            elif not skip and word in _RTF_SPECIAL:
                out.append(_RTF_SPECIAL[word])
            continue
        if text is not None and not skip:
            t = text.replace("\r", "").replace("\n", "")
            if pending_skip:
                cut = min(pending_skip, len(t))
                t, pending_skip = t[cut:], pending_skip - cut
            out.append(t)
    return "".join(out)


# ---------------------------------------------------------------- .docx
def inspect_docx(raw: bytes) -> zipfile.ZipFile:
    """The package checks of deck_safe, for Word: sane sizes, no escaping names, no macro/ActiveX/OLE part, XML with no DTD or entity. Returns the open zip."""
    if raw.startswith(OLE_MAGIC):
        raise DeckError("doc_encrypted", "OLE container")
    if not raw.startswith(ZIP_MAGIC):
        raise DeckError("doc_unsupported", "not a zip package")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        infos = zf.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, EOFError, NotImplementedError) as e:
        raise DeckError("doc_corrupt", type(e).__name__)
    if len(infos) > MAX_ENTRIES:
        raise DeckError("doc_unsafe", f"{len(infos)} entries")
    names, total = set(), 0
    for i in infos:
        if not _safe_name(i.filename):
            raise DeckError("doc_unsafe", "entry name")
        low = i.filename.lower()
        if low in names:
            raise DeckError("doc_unsafe", "duplicate entry")
        names.add(low)
        if i.flag_bits & 0x1:
            raise DeckError("doc_encrypted", "encrypted zip entry")
        if i.is_dir():
            continue
        if i.file_size > MAX_ENTRY:
            raise DeckError("doc_unsafe", "entry too large")
        if i.file_size > 1024 * 1024 and i.file_size > MAX_RATIO * max(1, i.compress_size):
            raise DeckError("doc_unsafe", "compression ratio")
        if _DOCX_FORBIDDEN.search(i.filename):
            raise DeckError("doc_macro", "macro, ActiveX or OLE part")
        total += i.file_size
    if total > MAX_TOTAL:
        raise DeckError("doc_unsafe", "total size")
    if "[content_types].xml" not in names or "word/document.xml" not in names:
        raise DeckError("doc_unsupported", "not a Word package")
    ct = _read_bounded(zf, zf.getinfo("[Content_Types].xml"))
    if b"macroEnabled" in ct or b"vbaProject" in ct:
        raise DeckError("doc_macro", "macro-enabled content type")
    return zf


def _parse(zf: zipfile.ZipFile, name: str):
    try:
        data = _read_bounded(zf, zf.getinfo(name), limit=MAX_ENTRY)
        return SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException:
        raise DeckError("doc_unsafe", "DTD or entity in XML")
    except KeyError:
        return None
    except DeckError:
        raise
    except Exception:
        raise DeckError("doc_corrupt", "XML does not parse")


def _run_text(r) -> str:
    out: List[str] = []
    for ch in r:
        tag = ch.tag
        if tag == _W + "t":
            out.append(ch.text or "")
        elif tag == _W + "tab":
            out.append("\t")
        elif tag in (_W + "br", _W + "cr"):
            out.append("\n")
        elif tag == _W + "noBreakHyphen":
            out.append("-")
    return "".join(out)


def _para_text(p) -> str:
    """Text of the runs that are really in the paragraph: plain runs, hyperlinks, insertions, fields and content controls. Deleted text (`w:delText`), drawings, text boxes (which Word
    stores twice) and comments are never read."""
    out: List[str] = []

    def walk(el) -> None:
        for ch in el:
            tag = ch.tag
            if tag == _W + "r":
                out.append(_run_text(ch))
            elif tag in (_W + "hyperlink", _W + "ins", _W + "smartTag", _W + "fldSimple", _W + "sdt", _W + "sdtContent"):
                walk(ch)
    walk(p)
    return "".join(out)


def _heading_style(p) -> bool:
    ppr = p.find(_W + "pPr")
    st = ppr.find(_W + "pStyle") if ppr is not None else None
    v = (st.get(_W + "val") if st is not None else "") or ""
    return bool(re.match(r"^(Title|Subtitle|Heading\d?|Ttulo\d?|Titre\d?)$", v, re.I))


def _blocks(el, out: List[str], heads: List[str]) -> None:
    for ch in el:
        if ch.tag == _W + "p":
            t = _para_text(ch).strip()
            if t:
                out.append(t)
                if _heading_style(ch) and len(heads) < 60:
                    heads.append(t[:120])
        elif ch.tag == _W + "tbl":
            for tr in ch.iter(_W + "tr"):
                cells = []
                for tc in tr.findall(_W + "tc"):
                    sub: List[str] = []
                    _blocks(tc, sub, [])
                    cells.append(" ".join(sub))
                row = " | ".join(c for c in cells if c)
                if row:
                    out.append(row)
        elif ch.tag in (_W + "sdt", _W + "sdtContent"):
            _blocks(ch, out, heads)


def extract_docx(raw: bytes) -> Dict[str, Any]:
    zf = inspect_docx(raw)
    root = _parse(zf, "word/document.xml")
    body = root.find(_W + "body") if root is not None else None
    if body is None:
        raise DeckError("doc_corrupt", "no body")
    out: List[str] = []
    heads: List[str] = []
    _blocks(body, out, heads)
    notes = _parse(zf, "word/footnotes.xml")
    if notes is not None:
        foot: List[str] = []
        for fn in notes.findall(_W + "footnote"):
            if (fn.get(_W + "type") or "normal") != "normal":
                continue
            _blocks(fn, foot, [])
        if foot:
            out.append("")
            out.extend(foot)
    return _result("docx", "\n".join(_join_paragraphs(out)), headings=heads)


def _join_paragraphs(paras: List[str]) -> List[str]:
    """One blank line between paragraphs (Word paragraphs are the unit the beats are cut from)."""
    res: List[str] = []
    for p in paras:
        if res and p:
            res.append("")
        res.append(p)
    return res


# ---------------------------------------------------------------- text PDFs
_PAGE_NUM = re.compile(r"^\s*(?:page\s+|p\.\s*|pág\.?\s+|página\s+)?\d{1,4}(?:\s*(?:/|of|de)\s*\d{1,4})?\s*$", re.I)


def clean_pdf_text(pages: List[str]) -> str:
    """Page texts to one text: bare page numbers and lines repeated on 60 % or more of the pages (headers, footers) are dropped, a word hyphenated at a line end is joined,
    a line break inside a paragraph becomes a space, a blank line stays a paragraph break."""
    n = len(pages)
    counts: Dict[str, int] = {}
    for p in pages:
        for ln in {x.strip() for x in p.splitlines() if x.strip()}:
            counts[ln] = counts.get(ln, 0) + 1
    repeated = {ln for ln, c in counts.items() if n >= 3 and c >= 0.6 * n and len(ln) < 120}
    paras: List[str] = []
    for p in pages:
        cur: List[str] = []
        for ln in p.splitlines():
            s = ln.strip()
            if not s:
                if cur:
                    paras.append(_join_lines(cur))
                    cur = []
                continue
            if s in repeated or _PAGE_NUM.match(s):
                continue
            cur.append(s)
        if cur:
            paras.append(_join_lines(cur))
    return "\n\n".join(x for x in paras if x)


def _join_lines(lines: List[str]) -> str:
    out = ""
    for ln in lines:
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha() and ln[:1].islower():
            out = out[:-1] + ln
        else:
            out = f"{out} {ln}" if out else ln
    return out


def extract_pdf_text(pages: List[str]) -> Dict[str, Any]:
    return _result("pdf", clean_pdf_text(pages), pages=len(pages))


# ---------------------------------------------------------------- PDF role (R404 section 2.2)
DECK_SCORE_MIN = int(os.environ.get("DOC_DECK_SCORE_MIN", "4"))     # knobs of the design: `doc_deck_score_min`, `doc_ref_score_max`
REF_SCORE_MAX = int(os.environ.get("DOC_REF_SCORE_MAX", "-3"))
_DECK_PRODUCERS = re.compile(r"powerpoint|keynote|google slides|impress|beamer", re.I)
_TEXT_PRODUCERS = re.compile(r"\bword\b|writer|\bpages\b|pdfmaker|latex|pdftex|xetex|luatex|libreoffice writer|google docs", re.I)


def pdf_info(text: str) -> Dict[str, Any]:
    """The parts of `pdfinfo -f 1 -l 200` we use: producer, creator, page count and each page's size in points."""
    pages, sizes, producer, creator = 0, [], "", ""
    for ln in text.splitlines():
        if ln.startswith("Pages:"):
            try:
                pages = int(ln.split(":", 1)[1])
            except ValueError:
                pass
        elif ln.startswith("Producer:"):
            producer = ln.split(":", 1)[1].strip()[:120]
        elif ln.startswith("Creator:"):
            creator = ln.split(":", 1)[1].strip()[:120]
        else:
            m = re.match(r"^Page\s+(\d+)\s+size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", ln)
            if m:
                sizes.append((float(m.group(2)), float(m.group(3))))
    return {"pages": pages or len(sizes), "sizes": sizes, "producer": producer, "creator": creator}


def classify_pdf(info: Dict[str, Any], page_texts: List[str]) -> Dict[str, Any]:
    """{role_suggested: deck|reference|ask, score, signals, pages, words, has_text}. Points are added (R404 table); more than 60 pages is a reference whatever the score
    (the deck limit). `page_texts` are the pages the converter read (all of them up to 200)."""
    n = int(info.get("pages") or len(page_texts))
    words = [len(t.split()) for t in page_texts] or [0]
    med_words = statistics.median(words)
    sizes = [w / h for (w, h) in info.get("sizes") or [] if h > 0]
    ratio = statistics.median(sizes) if sizes else 0.0
    meta = f"{info.get('producer', '')} {info.get('creator', '')}"
    lines = [ln.strip() for t in page_texts for ln in t.splitlines() if ln.strip()]
    short = (sum(1 for ln in lines if len(ln.split()) < 8) / len(lines)) if lines else 0.0
    score, sig = 0, {}

    def add(name: str, pts: int) -> None:
        nonlocal score
        score += pts
        sig[name] = pts
    if ratio >= 1.25:
        add("landscape", 3)
    elif 0 < ratio <= 0.85:
        add("portrait", -3)
    if med_words <= 80:
        add("few_words", 2)
    elif med_words > 180:
        add("many_words", -3)
    if _DECK_PRODUCERS.search(meta) and not re.search(r"slides? ?docs|google docs", meta, re.I):
        add("slide_producer", 3)
    elif _TEXT_PRODUCERS.search(meta) and not re.search(r"beamer", meta, re.I):
        add("text_producer", -2)
    if short >= 0.7:
        add("short_lines", 1)
    chars_per_page = [len(t.strip()) for t in page_texts] or [0]
    has_text = sum(1 for c in chars_per_page if c >= 40) >= max(1, len(chars_per_page) // 2)
    if n > 60:
        role = "reference"
    elif score >= DECK_SCORE_MIN:
        role = "deck"
    elif score <= REF_SCORE_MAX:
        role = "reference"
    else:
        role = "ask"
    return {"role_suggested": role, "score": score, "signals": sig, "pages": n, "words": int(sum(words)), "has_text": has_text, "median_words": int(med_words), "ratio": round(ratio, 2)}


def extract(raw: bytes, ext: str) -> Dict[str, Any]:
    """The text of a non-PDF document. `ext` is what the person's file said; the bytes decide (`kind_of_doc`)."""
    if len(raw) > MAX_DOC_BYTES:
        raise DeckError("doc_too_large", f"{len(raw)} bytes")
    kind = kind_of_doc(raw, ext)
    if kind == "docx":
        return extract_docx(raw)
    if kind == "rtf":
        return _result("rtf", extract_rtf(raw))
    text = decode_text(raw)
    if kind == "md":
        t, heads = strip_markdown(text)
        return _result("md", t, headings=heads)
    return _result("txt", text)
