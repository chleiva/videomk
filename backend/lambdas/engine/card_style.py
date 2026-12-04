"""R376: how the cards of an `icons` scene are illustrated. One typed per-video choice (`card_style`), a CONFIDENCE RULE, and the forbidden-glyph list. No model call, no prompt rule.

Why this exists (docs/CARD_SCENES_R376.md): the old card drew a Lucide UI icon for whatever word the writer gave. `find_icon` NEVER failed: a word it did not know fuzzy-matched
('radiator' -> `radiation`, difflib 0.82) or fell to the neutral glyph (`sparkles`). A radiator got a radioactive trefoil, a kettle a sparkle.

The rule now, for every style: a card shows a picture ONLY when the match is confident; otherwise it is a clean type-only card. A UI glyph is never a stand-in.

  card_style = photo        a real stock photo per card (verified: the score the stock check asks for, `ai_knobs.stock_verify_min_score`), caption plate, gentle Ken Burns
               illustration the hand-drawn library of the sketchboard as a duotone drawing on a clean card (lexical match; a semantic hook may be passed in)
               type         large editorial type, numbering, an accent; a drawing or photo only as a soft background when a good match exists

The choice is `plan["look"]["card_style"]` (typed, validated here) else CODE's default (`default_style`). It reaches the renderer as `timeline["card_style"]`.
"""
import re
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence

STYLES = ("photo", "illustration", "type")
DEFAULT_STYLE = "illustration"
CONFIDENCE_MIN = 0.6           # a match below this is no match: the card is type-only
VERSION = "1"                  # bumped when the card look changes; it is part of the chunk hash of a video that has `icons` scenes (and only then)

# UI glyphs that must never stand in for a word the set does not know (radiation for a radiator, a sparkle for anything). Each may appear ONLY when the card's own words name it
# (the label contains one of the words on its row): a card that says "Radiation" may show the trefoil, a card that says "Radiators" may not.
FORBIDDEN_GLYPHS: Dict[str, Sequence[str]] = {
    "radiation": ("radiation", "radioactive", "nuclear", "fallout", "atomic"),
    "biohazard": ("biohazard", "hazard", "contagion", "pathogen"),
    "triangle-alert": ("warning", "danger", "alert", "caution", "hazard"),
    "octagon-alert": ("warning", "danger", "alert", "caution"),
    "circle-alert": ("warning", "danger", "alert", "caution"),
    "shield-alert": ("warning", "danger", "alert", "caution"),
    "siren": ("siren", "alarm", "emergency", "alert"),
    "skull": ("skull", "death", "poison", "toxic"),
    "bomb": ("bomb", "explosive", "explosion"),
    "sparkles": ("sparkle", "sparkles", "glitter", "shimmer", "magic"),
    "sparkle": ("sparkle", "sparkles", "glitter", "shimmer", "magic"),
    "wand-sparkles": ("wand", "magic"),
    "circle-dot": (),
}
# The same rule for the sketch library's drawings that read as alarms.
FORBIDDEN_DRAWINGS: Dict[str, Sequence[str]] = {
    "warning": ("warning", "danger", "caution", "hazard"),
    "exclamation": ("exclamation", "alert", "important"),
    "explosion": ("explosion", "explode", "blast", "bomb"),
    "spark": ("spark", "sparks", "sparkle"),
    "stop_sign": ("stop", "sign", "octagon", "octagonal", "halt"),
    "virus": ("virus", "viruses", "viral", "infection", "infections", "flu", "germ", "germs", "microbe", "microbes", "pathogen", "pathogens"),
    "bacteria": ("bacteria", "bacterium", "germ", "germs", "infection", "infections", "microbe", "microbes", "pathogen", "pathogens"),
}
# The same words in Spanish (folded: lower case, no accents), row for row what the English row means and nothing wider. Without them a Spanish video ABOUT microbes lost every virus it drew: the
# rule only knew English ("microbio", "infección" asked for nothing). The other narration languages are matched by the words they share with these two rows (virus, viral, stop, explosion ...).
DRAWING_WORDS_ES: Dict[str, Sequence[str]] = {
    "warning": ("advertencia", "advertencias", "peligro", "peligros", "precaucion", "cuidado", "riesgo", "riesgos"),
    "exclamation": ("exclamacion", "alerta", "alertas", "importante", "importantes"),
    "explosion": ("explosion", "explosiones", "explota", "explotar", "estallido", "bomba", "bombas"),
    "spark": ("chispa", "chispas", "destello", "destellos"),
    "stop_sign": ("stop", "senal", "senales", "octagono", "octagonal"),
    "virus": ("virus", "viral", "virico", "virica", "infeccion", "infecciones", "gripe", "germen", "germenes", "microbio", "microbios", "patogeno", "patogenos"),
    "bacteria": ("bacteria", "bacterias", "germen", "germenes", "infeccion", "infecciones", "microbio", "microbios", "patogeno", "patogenos"),
}
# A word that names a container or a quantity, never the thing on the card.
GENERIC = {"bag", "bags", "box", "boxes", "pile", "piece", "pieces", "slice", "bunch", "pack", "lump", "ball", "bowl", "jar", "can", "sack", "drawing", "picture", "icon", "symbol", "thing", "things",
           "way", "ways", "time", "times", "kind", "kinds", "part", "parts", "lot", "lots", "some", "many", "more", "most", "all", "every", "each", "whole", "again", "still", "also"}


class Art(NamedTuple):
    """A confident match: kind 'drawing' (id of the sketch library) or 'photo' (key of a verified stock photo); score 0..1; how it was found."""
    kind: str
    ref: str
    score: float
    how: str


def norm_style(v: Any) -> str:
    s = v.strip().lower() if isinstance(v, str) else ""
    s = {"photos": "photo", "picture": "photo", "pictures": "photo", "drawing": "illustration", "drawings": "illustration", "illustrations": "illustration",
         "typography": "type", "text": "type", "type-first": "type", "typefirst": "type"}.get(s, s)
    return s if s in STYLES else ""


def default_style(plan: Any = None) -> str:
    """CODE's default. A video whose look is made of real photos (`look.mix` / stock-photo ingredients) gets photo cards ONLY when every card of an icons scene carries a verified photo
    (the renderer checks that per scene and falls back to the drawing); everything else gets illustration cards, which need no network. Never a model's choice."""
    look = plan.get("look") if isinstance(plan, dict) else None
    ings = look.get("ingredients") if isinstance(look, dict) else None
    if isinstance(ings, (list, tuple)) and "stock_photos" in ings and "sketch" not in ings:
        return "photo"
    return DEFAULT_STYLE


def style_of_plan(plan: Any) -> str:
    """The card style of a video: `look.card_style` when it is one of the three, else the default."""
    look = plan.get("look") if isinstance(plan, dict) else None
    return norm_style(look.get("card_style") if isinstance(look, dict) else None) or default_style(plan)


def plan_has_cards(plan: Any) -> bool:
    beats = plan.get("beats") if isinstance(plan, dict) else None
    return any(isinstance(b, dict) and isinstance(b.get("scene"), dict) and b["scene"].get("type") == "icons" for b in (beats if isinstance(beats, list) else []))


# ----------------------------------------------------------------------------- glyphs (the Lucide set)
def glyph_allowed(name: str, label: str) -> bool:
    """False for a forbidden UI glyph the card's own words do not name."""
    words = FORBIDDEN_GLYPHS.get(name)
    if words is None:
        return True
    toks = set(re.findall(r"[a-z]+", str(label).lower()))
    return bool(toks & set(words))


def confident_glyph(word: str, label: str = "") -> str:
    """The Lucide icon for `word` ONLY when it is the icon's name or a curated synonym of it (never a fuzzy, tag or neutral match), and not a forbidden glyph the label does not name. '' = none."""
    from .scenes.elements._pm_icons import find_icon

    name, how = find_icon(str(word or "")[:40])
    if how not in ("exact", "synonym"):
        return ""
    return name if glyph_allowed(name, label or word) else ""


# ----------------------------------------------------------------------------- the sketch library (illustration cards)
def _content(label: str) -> List[str]:
    from .sync import content_tokens

    return [t for t in content_tokens(label) if t not in GENERIC]


def drawing_allowed(oid: str, label: str) -> bool:
    """False for a drawing that reads as an alarm when the words do not name it (whole words, English or Spanish; accents do not matter: 'Infección' is 'infeccion')."""
    words = FORBIDDEN_DRAWINGS.get(oid)
    if words is None:
        return True
    import unicodedata

    text = "".join(c for c in unicodedata.normalize("NFD", str(label).lower()) if unicodedata.category(c) != "Mn")
    return bool(set(re.findall(r"[a-z]+", text)) & (set(words) | set(DRAWING_WORDS_ES.get(oid, ()))))


SemanticSearch = Callable[[str], List[Dict[str, Any]]]   # label -> [{id, score}] best first: the hook for Cohere Embed v4 (common/library_search); never called in tests, a recorded fixture stands in


def match_illustration(label: str, hint: str = "", semantic: Optional[SemanticSearch] = None) -> Optional[Art]:
    """The sketch-library drawing that fits a card, or None. Order: the whole label is a drawing's name (1.0); a content word of the label is part of a drawing's OWN name, first word first (0.9);
    the writer's hint word names a drawing (0.85 by its own name, 0.7 by a synonym); the first content word is a synonym (0.6); the semantic hook, accepted by the library's own rule (`accepts`:
    a sure score, or a shared keyword). Under CONFIDENCE_MIN, or a drawing that reads as an alarm the words do not ask for: None."""
    from . import split_boards
    from .whiteboard import library

    label = str(label or "").strip()
    cands: List[Art] = []
    full = library.by_name(label) if label else None
    if full:
        cands.append(Art("drawing", full, 1.0, "name"))
    toks = _content(label)
    for a, b in zip(toks, toks[1:]):   # two words that are a drawing's name together ("alarm clock")
        oid = library.by_name(f"{a} {b}")
        if oid:
            cands.append(Art("drawing", oid, 0.95, "name-pair"))
    for k, t in enumerate(toks):
        oid = split_boards.exact_drawer(t)
        if oid:
            cands.append(Art("drawing", oid, round(0.9 - 0.02 * k, 2), "own-name"))
    h = str(hint or "").strip()[:30]
    if h and h.lower() != label.lower():
        oid = split_boards.exact_drawer(h)
        if oid:
            cands.append(Art("drawing", oid, 0.85, "hint"))
        else:
            oid = library.by_name(h)
            if oid:
                cands.append(Art("drawing", oid, 0.7, "hint-synonym"))
    if toks:
        oid = library.by_name(toks[0])
        if oid:
            cands.append(Art("drawing", oid, 0.6, "synonym"))
    if semantic is not None and label:
        try:
            for hit in semantic(label) or []:
                if library.accepts(label, hit):
                    cands.append(Art("drawing", str(hit["id"]), round(max(float(hit.get("score") or 0.0), CONFIDENCE_MIN), 2), "semantic"))
                    break
        except Exception:  # noqa: BLE001 - a hook that fails is no match
            pass
    cands = [c for c in cands if c.score >= CONFIDENCE_MIN and library.has(c.ref) and drawing_allowed(c.ref, label)]
    return max(cands, key=lambda c: c.score) if cands else None


def fixture_semantic(table: Dict[str, List[Dict[str, Any]]]) -> SemanticSearch:
    """A recorded answer of the semantic search as a hook: {label: [{id, score}]} (tests, stills). The live hook is `library.search(label)` (Cohere Embed v4 via Bedrock)."""
    return lambda label: list(table.get(str(label).strip().lower()) or [])


# ----------------------------------------------------------------------------- photos (photo cards)
def verify_score(label: str, cand: Dict[str, Any]) -> int:
    """0..10: how well a stock candidate (its `alt`/title text) shows the card's subject, WITHOUT a model. 10 = every content word of the label is in the text, 8 = the first content word (the
    subject) is, 0 = not. This is the cheap pre-filter; the strict vision review (engine/stock.py `review_photos`) may only lower a score, never raise it."""
    from .whiteboard import retrieval

    toks = retrieval.tokens(" ".join(_content(label)))
    text = set(retrieval.tokens(f"{cand.get('alt') or ''} {cand.get('title') or ''}"))
    if not toks or not text:
        return 0
    hit = [t in text for t in toks]
    return 10 if all(hit) else 8 if hit[0] else 0


def pick_photo(label: str, candidates: Sequence[Dict[str, Any]], min_score: Optional[int] = None, review: Optional[Callable[[str, Dict[str, Any]], int]] = None) -> Optional[Art]:
    """The first candidate that reaches the stock check's minimum (`ai_knobs.stock_verify_min_score`: 7 today), else None (a type-only card). `review` (optional, paid, never in tests) can only lower."""
    if min_score is None:
        from common import ai_knobs

        min_score = ai_knobs.stock_verify_min_score()
    best: Optional[Art] = None
    for c in candidates:
        s = verify_score(label, c)
        if review is not None and s >= min_score:
            s = min(s, int(review(label, c)))
        if s >= min_score and (best is None or s > best.score * 10):
            best = Art("photo", str(c.get("id") or c.get("key") or ""), s / 10.0, "alt" if review is None else "review")
    return best


def choose(label: str, style: str, *, hint: str = "", photo_key: str = "", has_photo: bool = False, semantic: Optional[SemanticSearch] = None) -> Optional[Art]:
    """The picture of one card for a style, or None for a type-only card.
    photo: the card's verified photo (the scene's `photo` key resolved to a loaded image); none -> falls to the drawing (a card is never left with a UI icon).
    illustration: the drawing. type: the drawing or photo, used as a soft background."""
    if style == "photo" and photo_key and has_photo:
        return Art("photo", photo_key, 1.0, "given")
    if style == "photo" or style == "illustration" or style == "type":
        if style == "type" and photo_key and has_photo:
            return Art("photo", photo_key, 1.0, "given")
        return match_illustration(label, hint, semantic)
    return None
