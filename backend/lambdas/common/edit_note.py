"""R333: the one plain line a finished recording-led video says about what the edit director did (docs/EDIT_DIRECTOR_R328.md "R333, what is wired"). Pure; texts in common/i18n.py (`edit.*`, en + es).

The row keeps `rec_note: "directed"`, `edit_done` and `edit_missing` (lists of operation names); the text is composed here, never stored. Only what was really delivered is listed as done."""
from typing import Any, Dict, Iterable, Optional

from common import i18n

_ORDER = ("cold_open", "pause_tighten", "filler_cut", "captions", "title_overlay", "lower_third", "chapter_title", "cutaway", "colour_correct", "music_bed", "loudness_normalize", "chapter_markers", "denoise", "end_card", "dub", "highlights")


def _names(ops: Any, loc: str) -> str:
    got = [o for o in _ORDER if o in set(ops or [])]
    return ", ".join(i18n.t(f"rec.edit.op.{o}", loc) for o in got)


def compose(done: Any, missing: Any, loc: Optional[str] = "en", refunded_scenes: bool = False, free: Optional[str] = None) -> str:
    """`free`: "nothing" (nothing visible was added: not charged) or "as_is". '' when there is nothing to say."""
    loc = loc or "en"
    if free == "as_is":
        return i18n.t("rec.edit.as_is_free", loc)
    parts = []
    if free == "nothing":
        parts.append(i18n.t("rec.edit.nothing_added_free", loc))
    d, m = _names(done, loc), _names(missing, loc)
    if d:
        parts.append(i18n.t("rec.edit.added", loc, list=d))
    if m:
        parts.append(i18n.t("rec.edit.not_available_yet", loc, list=m))
    if refunded_scenes:
        parts.append(i18n.t("rec.edit.no_scenes_refund", loc))
    return " ".join(parts)


def from_row(item: Dict[str, Any], loc: str) -> str:
    import json
    def lst(k):
        try:
            v = json.loads(item.get(k) or "[]")
            return v if isinstance(v, list) else []
        except (TypeError, ValueError):
            return []
    return compose(lst("edit_done"), lst("edit_missing"), loc, refunded_scenes=item.get("edit_scenes_refunded") is True, free=item.get("edit_free") if item.get("edit_free") in ("nothing", "as_is") else None)
