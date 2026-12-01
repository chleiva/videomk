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


def split_line(boards: int, side: str, headline: bool = True, captions: bool = False, motion: bool = False, note: str = "", loc: Optional[str] = "en") -> str:
    """R337b: the plain line a finished SPLIT-layout video says about what was really made: the sketchboards (their number, the side the recording is on), the headline, the subtitles column and the panel motion,
    each only when it is in the video. '' when no board was made (there is then nothing of the layout to say). `note`: another note key the plan kept (subtitles not translated...), added after."""
    loc = loc or "en"
    if int(boards or 0) <= 0:
        return ""
    side_word = i18n.t("rec.split.side." + ("left" if side == "left" else "right"), loc)
    other_word = i18n.t("rec.split.side." + ("right" if side == "left" else "left"), loc)
    parts = [i18n.t("rec.split.boards", loc, n=int(boards), side=side_word, other=other_word)]
    if headline:
        parts.append(i18n.t("rec.split.headline", loc))
    if captions:
        parts.append(i18n.t("rec.split.captions", loc))
    if motion:
        parts.append(i18n.t("rec.split.motion", loc))
    if note:
        from common import edit_intent
        parts.append(edit_intent.note_text(note, loc))
    return " ".join(p for p in parts if p)


def split_from_row(item: Dict[str, Any], loc: str) -> str:
    return split_line(int(item.get("split_boards") or 0), str(item.get("split_side") or "left"), item.get("split_headline") is not False, item.get("split_captions") is True, item.get("split_motion") is True,
                      str(item.get("split_note") or ""), loc)


def from_row(item: Dict[str, Any], loc: str) -> str:
    import json
    def lst(k):
        try:
            v = json.loads(item.get(k) or "[]")
            return v if isinstance(v, list) else []
        except (TypeError, ValueError):
            return []
    return compose(lst("edit_done"), lst("edit_missing"), loc, refunded_scenes=item.get("edit_scenes_refunded") is True, free=item.get("edit_free") if item.get("edit_free") in ("nothing", "as_is") else None)
