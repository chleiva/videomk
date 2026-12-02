"""Will this deck look like it did in PowerPoint? (R401, plan item c of docs/DECK_FIDELITY_R395.md.)

Deterministic and model-free. Inputs: what `deck_extract` read from the deck (fonts named, shrink-on-overflow boxes, builds and transitions), the container's fonts
(fontconfig), the rendered pictures and the PDF's word boxes. Output: ONE typed object stored in deck.json, and a small copy of it in status.json for the web:

  {"v": 1, "warn": bool, "fonts_named": [...], "fonts_missing": ["Euclid Circular A", ...], "autofit_slides": [3, 5], "autofit_min_scale": 62.5,
   "animations": {"slides": [2, 4], "builds": 7, "transitions": 3},
   "slides": [{"n": 5, "flags": ["edge", "midword"]}]}          # only slides with a flag

The warning is a "may": fonts the container lacks (a substitute is drawn), words broken in the middle, text touching the slide's edge. It never blocks anything. No slide
text is stored or logged here: font names (sanitised) and slide numbers only.
"""
import html
import re
import subprocess
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

MAX_MISSING = 8
EDGE_BAND = 0.025            # share of the slide width/height that is "the edge"
EDGE_MIN_SHARE = 0.0015      # share of the band's pixels that must differ from the band's own background before it counts as something touching the edge
EDGE_BG_MIN = 0.6            # a band where no single colour covers 60 % is a full-bleed picture or gradient: not text touching the edge
# Fonts the container maps on purpose to a metric-compatible free font: the line breaks match, so they are NOT missing.
METRIC_COMPATIBLE = {
    "calibri": "carlito", "calibri light": "carlito", "cambria": "caladea", "arial": "liberation sans", "arial narrow": "liberation sans narrow", "helvetica": "liberation sans",
    "times new roman": "liberation serif", "times": "liberation serif", "courier new": "liberation mono", "courier": "liberation mono",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def fonts_missing(named: Iterable[str], match=None) -> List[str]:
    """Fonts the deck names that the container would replace by something else. `match(name)` returns the family fontconfig would use (default: `fc-match`); when it is
    unavailable (no fontconfig: a developer laptop) nothing is reported, never a guess."""
    match = match or fc_match
    out: List[str] = []
    for name in list(named)[:40]:
        low = _norm(name)
        got = match(name)
        if got is None:
            return []
        families = {_norm(x) for x in got.split(",") if x.strip()}
        if low in families or any(METRIC_COMPATIBLE.get(low) == f for f in families):
            continue
        out.append(name)
        if len(out) >= MAX_MISSING:
            break
    return out


def fc_match(name: str) -> Optional[str]:
    try:
        r = subprocess.run(["fc-match", "-f", "%{family}", name], capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", "replace")[:200]
    except Exception:
        return None


# ---------------------------------------------------------------- mid-word breaks
_WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', re.S)
_PAGE = re.compile(r"<page\b[^>]*>(.*?)</page>", re.S)
_STRIP = re.compile(r"^[^\w]+|[^\w]+$")


def bbox_pages(xml: str) -> List[List[Tuple[float, float, float, float, str]]]:
    """Words per page from `pdftotext -bbox`: (xmin, ymin, xmax, ymax, text)."""
    pages = []
    for pm in _PAGE.finditer(xml):
        words = []
        for m in _WORD.finditer(pm.group(1)):
            words.append((float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), html.unescape(m.group(5))))
        pages.append(words)
    return pages


def known_words(text_parts: Iterable[str]) -> set:
    out = set()
    for t in text_parts:
        for w in re.split(r"\s+", t or ""):
            w = _STRIP.sub("", w).lower()
            if w:
                out.add(w)
    return out


def broken_words(words: Sequence[Tuple[float, float, float, float, str]], known: set) -> int:
    """How many words of one page were split by a line break in the middle: a token the deck never wrote, whose join with the next token on the next line is a word the
    deck did write (Recuer + da). Words with a hyphen or under 2 letters are skipped. A false positive needs two tokens that happen to spell a known word."""
    n = 0
    toks = [(w[1], w[0], _STRIP.sub("", w[4]).lower(), w[4]) for w in words]
    for i in range(len(toks) - 1):
        y0, x0, a, raw = toks[i]
        y1, x1, b, _ = toks[i + 1]
        if len(a) < 2 or len(b) < 1 or raw.endswith("-") or a in known or y1 <= y0 + 1.0:
            continue
        if (a + b) in known and len(a + b) >= 4 and b not in known:
            n += 1
    return n


# ---------------------------------------------------------------- text touching the slide edge
def edge_contact(im) -> bool:
    """True when something that looks like text or a shape (not a full-bleed picture, not a plain margin) reaches the outer 2.5 % of the slide. Works on a reduced copy."""
    from PIL import Image, ImageChops

    w0, h0 = im.size
    if w0 < 40 or h0 < 40:
        return False
    sc = 640.0 / w0 if w0 > 640 else 1.0
    small = im.convert("RGB").resize((max(40, round(w0 * sc)), max(40, round(h0 * sc))), Image.BILINEAR) if sc < 1.0 else im.convert("RGB")
    w, h = small.size
    bx, by = max(2, round(w * EDGE_BAND)), max(2, round(h * EDGE_BAND))
    bands = [small.crop((bx, 0, w - bx, by)), small.crop((bx, h - by, w - bx, h)), small.crop((0, by, bx, h - by)).transpose(Image.TRANSPOSE),
             small.crop((w - bx, by, w, h - by)).transpose(Image.TRANSPOSE)]   # corners excluded; the vertical bands are turned so every band is "rows of the edge strip"
    for band in bands:
        bw, bh = band.size
        total = bw * bh
        colors = band.getcolors(maxcolors=total) or []
        if not colors:
            continue
        top_n, top = max(colors, key=lambda c: c[0])
        if top_n < EDGE_BG_MIN * total:
            continue
        diff = ImageChops.difference(band, Image.new("RGB", band.size, top)).convert("L").point(lambda v: 255 if v > 60 else 0)
        rows = list(diff.resize((1, bh), Image.BOX).getdata())     # per row of the strip: how much of it differs (0 to 255)
        real = sum(r for r in rows if r < 230) / 255.0 * bw         # a row that differs along its whole length is a rule or a bar (a design element), not text
        if real >= EDGE_MIN_SHARE * total and real <= 0.35 * total:
            return True
    return False


# ---------------------------------------------------------------- the whole object
def build(data: Dict[str, Any], missing: Sequence[str], midword_slides: Sequence[int] = (), edge_slides: Sequence[int] = ()) -> Dict[str, Any]:
    """The typed `fidelity` object from the extracted data (pptx) and the render-side findings."""
    slides = data.get("slides", [])
    auto = [sl["n"] for sl in slides if (sl.get("autofit") or {}).get("n", 0) > 0]
    scales = [(sl.get("autofit") or {}).get("min_scale", 100.0) for sl in slides if (sl.get("autofit") or {}).get("n", 0) > 0]
    anim = [sl["n"] for sl in slides if sl.get("builds", 0) > 0]
    trans = [sl["n"] for sl in slides if sl.get("transition", "none") not in ("none", "")]
    flags: Dict[int, List[str]] = {}
    for n in edge_slides:
        flags.setdefault(n, []).append("edge")
    for n in midword_slides:
        flags.setdefault(n, []).append("midword")
    warn = bool(missing) or bool(midword_slides) or bool(edge_slides)
    return {"v": 1, "warn": warn, "fonts_named": list(data.get("fonts_named", []))[:12], "fonts_missing": list(missing)[:MAX_MISSING],
            "autofit_slides": auto[:60], "autofit_min_scale": round(min(scales), 1) if scales else 100.0,
            "animations": {"slides": anim[:60], "builds": sum(sl.get("builds", 0) for sl in slides), "transitions": len(trans)},
            "slides": [{"n": n, "flags": sorted(f)} for n, f in sorted(flags.items())][:60]}


def for_status(fid: Dict[str, Any]) -> Dict[str, Any]:
    """The small copy that goes in status.json (and the API answer): the warning flag, the missing fonts (at most 3), the slides at risk and whether the deck has animations."""
    return {"warn": bool(fid.get("warn")), "fonts_missing": list(fid.get("fonts_missing", []))[:3], "slides_at_risk": [s["n"] for s in fid.get("slides", [])][:60],
            "animations": bool((fid.get("animations") or {}).get("builds"))}
