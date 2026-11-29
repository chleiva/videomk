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
