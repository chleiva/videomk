"""R220: two consecutive beats that say the same sentence (docs/CHART_LABELS_DUP_BEATS_2026-11-29.md).

How it happened (QA video 29aecd74, beats 14 and 15): the beat sheet was right (turtle: "Into honeycomb, Paco. It's made of beeswax...", fox: "Six sides! Like tiny wax rooms, each one a little honey
pot. I like that."). The patch round (S1r) was asked to rewrite beat 14 (the turtle's) and answered with a rewrite of the FOLLOWING beat's line ("Six sides! Like tiny wax rooms in a big apartment house,
each one a little honey pot. I like that."). `apply_beat_patch` took the text for beat 14 as it came, so the turtle's answer was gone and the fox's line was said twice.

Two deterministic guards, no model call, no prompt rule:
  1. `patch_is_echo`: a patch text that repeats a NEIGHBOUR of the beat it was written for is not applied (the beat keeps its text, the next round or the sanitizer deal with it);
  2. `drop_repeats`: in the finished plan (before the sanitizer), a beat that repeats the narrated beat before it is dropped, logged `V3_DUP_BEAT_DROPPED`.
Only text of at least MIN_WORDS words counts, so a refrain ("Hola!", "Yes, exactly!") said by two characters is never touched. The same text twice, a Jaccard of the word sets of at least 0.9, or the shorter
text being (nearly) all inside the longer one (at least 0.9 of its words, and at least 0.7 as long) is a repeat. Words are compared without case, accents or punctuation, so it works in every language.
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

MIN_WORDS = 6
JACCARD = 0.9
CONTAINED = 0.9
CONTAINED_SIZE = 0.7


def tokens(text: Any) -> List[str]:
    t = unicodedata.normalize("NFKD", str(text or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", t, flags=re.UNICODE)


def similarity(a: Any, b: Any) -> Optional[float]:
    """1.0 for the same text, else the larger of the Jaccard and (when the shorter is nearly inside the longer) the containment; None when either has fewer than MIN_WORDS words."""
    ta, tb = tokens(a), tokens(b)
    if len(ta) < MIN_WORDS or len(tb) < MIN_WORDS:
        return None
    if ta == tb:
        return 1.0
    sa, sb = set(ta), set(tb)
    inter = len(sa & sb)
    jac = inter / len(sa | sb)
    small, big = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    contained = inter / len(small) if len(small) / len(big) >= CONTAINED_SIZE else 0.0
    return max(jac, contained)


def is_repeat(a: Any, b: Any) -> bool:
    s = similarity(a, b)
    return s is not None and s >= min(JACCARD, CONTAINED)


def patch_is_echo(narrations: Sequence[str], index: int, new_text: str) -> bool:
    """`new_text` was written for beat `index` of `narrations` (the sheet before the patch): True when it repeats the beat before or after it."""
    return any(0 <= j < len(narrations) and is_repeat(new_text, narrations[j]) for j in (index - 1, index + 1))


def _speaker(b: Dict[str, Any]) -> Optional[str]:
    s = b.get("speaker")
    return str(s) if s else None


def _narrated(b: Dict[str, Any]) -> bool:
    return bool(str(b.get("narration") or "").strip()) and not b.get("silent")


def drop_repeats(beats: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """-> (the beats without the repeats, one record per dropped beat: {"index", "of", "similarity", "words", "kept": "first"|"second"}; indices are those of the input list).
    A beat repeats the narrated beat before it (pauses are skipped when looking back). The second one is dropped; when that would leave one speaker on both sides of the gap and dropping the
    first would not, the first goes instead (the speakers keep taking turns). The beats that stay keep their order and ids; the timeline is made after this, so nothing needs re-timing."""
    kept: List[int] = []
    drops: List[Dict[str, Any]] = []
    moved: Dict[int, str] = {}
    for i, b in enumerate(beats):
        pos = next((p for p in range(len(kept) - 1, -1, -1) if _narrated(beats[kept[p]])), None)
        s = similarity(beats[kept[pos]].get("narration"), b.get("narration")) if pos is not None and _narrated(b) else None
        if s is None or s < min(JACCARD, CONTAINED):
            kept.append(i)
            continue
        first, second = kept[pos], i
        before = _speaker(beats[kept[pos - 1]]) if pos > 0 else None
        after = _speaker(beats[i + 1]) if i + 1 < len(beats) else None
        second_leaves_clash = bool(after) and after == _speaker(beats[first])       # dropping the second: the first would be followed by the same speaker
        first_leaves_clash = bool(before) and before == _speaker(beats[second])     # dropping the first: the second would follow the same speaker
        if second_leaves_clash and not first_leaves_clash:
            drops.append({"index": first, "of": second, "similarity": round(s, 2), "words": len(tokens(beats[first].get("narration"))), "kept": "second"})
            kept[pos] = second
            if beats[first].get("chapter") and not beats[second].get("chapter"):      # the chapter title the dropped beat opened stays on the beat that remains
                moved[second] = beats[first]["chapter"]
        else:
            drops.append({"index": second, "of": first, "similarity": round(s, 2), "words": len(tokens(b.get("narration"))), "kept": "first"})
    return [({**beats[k], "chapter": moved[k]} if k in moved else beats[k]) for k in kept], drops


# ----------------------------------------------------------------------------------------------------------------------------------- R313: the same hand-off said twice
# How it happened (QA video 433ca549, an 8-minute Spanish whiteboard, beats 21 and 22): a long video is written as sections IN PARALLEL, each one told only the outline. Section 2 ended with a
# hand-off ("Pero hay un problema: si el modelo solo ve palabras, ¿cómo las entiende? ... Toca ver cómo se convierten.") and section 3 opened with the same hand-off in its own words ("Pero hay un
# problema: una máquina no entiende palabras. Solo sabe trabajar con números. ..."), each with its own board of the same picture (a word, a row of numbers, a question mark). The viewer heard the
# problem stated twice and saw the same board twice. `drop_repeats` did not see it: the two lines share 45% of their words, far under its 0.9.
# The signature is not the wording as a whole (parallel lists such as "Esta es la primera regla ... Esta es la segunda regla ..." share far more) but the opening CLAUSE: the same first words up to
# the first punctuation mark (three words or more), on two narrated beats a short distance apart, with some of the rest in common too. Parallel lists differ inside that clause.
# Deterministic, no model call, no prompt rule: the repeat is dropped in code and logged. At a section boundary the CLOSING beat of the earlier section goes (it only points ahead; the opener
# carries the content the next beats build on); inside a section the second one goes, as in `drop_repeats`.
OPENER_MIN_WORDS = 3
OPENER_WINDOW = 3          # narrated beats back from the later one
OPENER_JACCARD = 0.2       # of the words of four letters or more, so a repeated opener over different content stays
OPENER_MIN_CONTENT = 5     # words of four letters or more each beat needs before it is compared
_CLAUSE_END = re.compile(r"[.:;,!?¿¡—–…\n(]")


def opener_clause(text: Any) -> List[str]:
    """The words before the first punctuation mark of `text` (empty when there are fewer than OPENER_MIN_WORDS of them)."""
    first = _CLAUSE_END.split(str(text or "").strip().lstrip("¿¡"), 1)[0]
    t = tokens(first)
    return t if len(t) >= OPENER_MIN_WORDS else []


def _content(text: Any) -> set:
    return {w for w in tokens(text) if len(w) >= 4}


def restates_opening(a: Any, b: Any) -> Optional[float]:
    """The Jaccard of the longer words of `a` and `b` when they open with the same clause (OPENER_MIN_WORDS words or more) and share at least OPENER_JACCARD of those words, else None."""
    ca = opener_clause(a)
    if not ca or ca != opener_clause(b):
        return None
    wa, wb = _content(a), _content(b)
    if len(wa) < OPENER_MIN_CONTENT or len(wb) < OPENER_MIN_CONTENT:
        return None
    j = len(wa & wb) / len(wa | wb)
    return j if j >= OPENER_JACCARD else None


def drop_restated_openers(beats: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """-> (the beats without the restated hand-offs, one record per dropped beat: {"index", "of", "similarity", "words", "boundary", "kept": "first"|"second"}; indices are those of the input list).
    A narrated beat whose opening clause matches (see `restates_opening`) one of the previous OPENER_WINDOW narrated beats that are still kept is a restatement. When it opens a section (it carries a
    `chapter`) the earlier beat is dropped, unless that would empty the earlier section, then the later one is and the chapter title moves to the beat that remains. Two speakers talking to each
    other are never touched. The beats that stay keep their order and ids."""
    kept: List[int] = []
    drops: List[Dict[str, Any]] = []
    moved: Dict[int, str] = {}
    for i, b in enumerate(beats):
        hit: Optional[Tuple[int, float]] = None
        if _narrated(b):
            seen = 0
            for pos in range(len(kept) - 1, -1, -1):
                prev = beats[kept[pos]]
                if not _narrated(prev):
                    continue
                seen += 1
                if seen > OPENER_WINDOW:
                    break
                sa, sb = _speaker(prev), _speaker(b)
                s = restates_opening(prev.get("narration"), b.get("narration")) if not (sa and sb and sa != sb) else None
                if s is not None:
                    hit = (pos, s)
                    break
        if hit is None:
            kept.append(i)
            continue
        pos, s = hit
        first, second = kept[pos], i
        boundary = bool(b.get("chapter")) and second > 0
        section_start = next((p for p in range(pos, -1, -1) if beats[kept[p]].get("chapter")), 0)
        earlier_left = sum(1 for p in range(section_start, len(kept)) if p != pos)    # beats the earlier section keeps if `first` goes
        if boundary and first != 0 and earlier_left >= 1 and not beats[first].get("chapter"):
            drops.append({"index": first, "of": second, "similarity": round(s, 2), "words": len(tokens(beats[first].get("narration"))), "boundary": True, "kept": "second"})
            del kept[pos]
            kept.append(i)
            continue
        drops.append({"index": second, "of": first, "similarity": round(s, 2), "words": len(tokens(b.get("narration"))), "boundary": boundary, "kept": "first"})
        if b.get("chapter") and not beats[first].get("chapter"):
            moved[first] = b["chapter"]
    return [({**beats[k], "chapter": moved[k]} if k in moved else beats[k]) for k in kept], drops
