"""Deck upload limits, ids, keys, status and the length rule. Pure (no AWS, no models): shared by the API, the launcher, the planner and the converter's contract.
docs/DECK_TO_VIDEO.md has the reasoning behind every number."""
import math
import re
from typing import Any, Dict, Optional, Sequence

MAX_MB = 50
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_SLIDES = 60
FORMATS = ("pptx", "pdf")
DOC_FORMATS = ("docx", "txt", "md", "rtf")   # R408: documents read as script or notes (docs/REFERENCE_DOCUMENTS_R404.md); a PDF is a document OR a deck, decided after the converter has read it
ALL_FORMATS = FORMATS + DOC_FORMATS
DOC_MAX_MB, DOC_MAX_PAGES, DOC_MAX_CHARS = 20, 200, 300_000
CONTENT_TYPES = {"pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pdf": "application/pdf",
                 "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain", "md": "text/markdown", "rtf": "application/rtf"}
ID_RE = re.compile(r"^[0-9a-f]{16}$")
EXPIRES = 900
STALE_PROCESSING_S = 600     # a deck still "processing" after 10 minutes is reported failed (the converter's own limit is 4 minutes of conversion)
SECONDS_PER_SLIDE = 20.0
MIN_AUTO_MINUTES, MAX_AUTO_MINUTES = 0.5, 12.0
TRIVIAL_ROLES = ("agenda", "section", "closing")
ERROR_CODES = ("doc_too_large", "doc_no_text", "doc_empty", "doc_encrypted", "doc_macro", "doc_unsafe", "doc_corrupt", "doc_unsupported", "doc_cannot_deck",
               "deck_too_large", "deck_too_many_slides", "deck_unsupported", "deck_corrupt", "deck_encrypted", "deck_macro", "deck_empty", "deck_unsafe",
               "deck_convert_timeout", "deck_convert_failed")


def deck_dir(user_id: str, deck_id: str) -> str:
    """Under uploads/<user>/ on purpose: the two-day lifecycle rule, the account-deletion worker and the planner's delete right already cover that area."""
    return f"uploads/{user_id}/decks/{deck_id}/"


def original_key(user_id: str, deck_id: str, fmt: str) -> str:
    return f"{deck_dir(user_id, deck_id)}original.{fmt}"


def status_key(user_id: str, deck_id: str) -> str:
    return deck_dir(user_id, deck_id) + "status.json"


def auto_minutes(n_slides: int, roles: Optional[Sequence[str]] = None) -> float:
    """The length a deck gets when the person does not choose one: about 25 s per slide (agenda, section and thank-you slides count for a third), in steps of 15 s,
    between 30 s and 12 min (the product maximum). Above about 29 slides the average falls under 25 s a slide; 60 slides is about 12 s each."""
    weight = sum(0.35 if (roles and i < len(roles) and roles[i] in TRIVIAL_ROLES) else 1.0 for i in range(n_slides))
    return round(min(MAX_AUTO_MINUTES, max(MIN_AUTO_MINUTES, round(weight * SECONDS_PER_SLIDE / 15.0) * 15.0 / 60.0)), 4)


def limits() -> Dict[str, Any]:
    return {"max_mb": MAX_MB, "max_slides": MAX_SLIDES, "formats": list(FORMATS)}


def max_bytes_for(fmt: str) -> int:
    """A text document is small (20 MB); a deck keeps its 50 MB; a PDF may be either until it is read, so it keeps 50 MB."""
    return DOC_MAX_MB * 1024 * 1024 if fmt in DOC_FORMATS else MAX_BYTES


def doc_limits() -> Dict[str, Any]:
    """`capabilities.documents` (R408): what the apps may attach as script or notes. A PDF is listed here too (its role is decided after reading)."""
    return {"formats": list(DOC_FORMATS) + ["pdf"], "max_mb": DOC_MAX_MB, "max_pages": DOC_MAX_PAGES, "max_chars": DOC_MAX_CHARS}


def clean_doc(raw: Any) -> Dict[str, Any]:
    """The `doc` part of status.json as the API answers it (the converter writes it, the API still treats it as data): typed, bounded, known keys only."""
    r = raw if isinstance(raw, dict) else {}
    num = lambda k, hi: min(hi, max(0, int(r.get(k) or 0))) if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) else 0
    role = r.get("role_suggested") if r.get("role_suggested") in ("deck", "reference", "ask") else "reference"
    return {"role_suggested": role, "pages": num("pages", 100000), "words": num("words", 10_000_000), "chars": num("chars", 10_000_000), "has_text": r.get("has_text") is True, "can_deck": r.get("can_deck") is True}


_FONT_SAFE = re.compile(r"[^A-Za-z0-9 .\-_&]")


def clean_fidelity(raw: Any) -> Dict[str, Any]:
    """The `fidelity` object of status.json as the API answers it: {warn, fonts_missing[<=3 names], slides_at_risk[<=60 numbers], animations}. status.json is written by the
    converter, but the API still treats it as data: types, lengths and characters are forced; anything else gives the quiet default (no warning)."""
    r = raw if isinstance(raw, dict) else {}
    fonts = [_FONT_SAFE.sub("", f).strip()[:40] for f in (r.get("fonts_missing") if isinstance(r.get("fonts_missing"), list) else []) if isinstance(f, str)]
    slides = [int(n) for n in (r.get("slides_at_risk") if isinstance(r.get("slides_at_risk"), list) else []) if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 500]
    return {"warn": r.get("warn") is True, "fonts_missing": [f for f in fonts if f][:3], "slides_at_risk": slides[:60], "animations": r.get("animations") is True}
