"""Deterministic preparation of the selection pass (slice 2, from the slice-1 live check): no model, pure functions.

split_long_entries   an entry longer than MAX_ENTRY_S (default 45 s, env LV_MAX_ENTRY_S) is cut into ceil(L / max) equal-ish parts, none longer than max, at the best boundary near each ideal split point: the end of a spoken sentence, else a scene cut, else a pause between
                     speech segments, else the ideal point itself. The model ignored "about 30 seconds" in the timeline prompt (entries of 48 to 121 s), so a request such as "parts of about 30 seconds" could not be met; with
                     entries of at most 45 s it can, and the selection pass sees boundaries it can use.
merge_identical      slice 5a: consecutive entries whose text is the same (the parts of a split entry, or a title card the model wrote six times) become ONE entry for the selection prompt, with the original cut points listed on it
                     (`cut_points`): fewer tokens, no repeated picks of the same text; `timeline.json` keeps the split entries. No model, no prompt rule.
transcript_by_scene  the transcript as one short line per scene (seconds, speaker, text; long text keeps its beginning and its end), under a character budget, for the selection pass next to the timeline: the model then
                     chooses by what is said, not only by the summaries, and starts and ends where a sentence does.
"""
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence

MAX_ENTRY_S = float(os.environ.get("LV_MAX_ENTRY_S", "45"))
MIN_PART_S = 5.0            # a part is never shorter than this
SNAP_FRACTION = 0.30        # a boundary may move at most this share of the part length away from its ideal place
SENTENCE_END = re.compile(r"[.!?…。？！]['\")\]]*\s*$")
TRANSCRIPT_CHARS = int(os.environ.get("LV_SELECT_TRANSCRIPT_CHARS", "8000"))
MIN_SCENE_CHARS = 40
MAX_SCENE_CHARS = 600


def _sentence_ends(segments: Sequence[Dict[str, Any]]) -> List[float]:
    return sorted(float(s["end"]) for s in segments if SENTENCE_END.search(str(s.get("text") or "")))


def _pauses(segments: Sequence[Dict[str, Any]]) -> List[float]:
    return sorted(float(s["end"]) for s in segments)


def split_points(start: float, end: float, segments: Sequence[Dict[str, Any]], cuts: Sequence[float], max_s: float = MAX_ENTRY_S) -> List[float]:
    """Boundaries (strictly inside start..end) that cut a span longer than max_s into ceil(L / max_s) parts. [] when the span is not longer than max_s."""
    length = end - start
    if max_s <= 0 or length <= max_s + 1e-9:
        return []
    n = math.ceil(length / max_s - 1e-9)
    part = length / n
    tol = SNAP_FRACTION * part
    min_part = min(MIN_PART_S, max_s / 3.0)      # a small limit (tests, a request for parts of a few seconds) lowers the minimum with it
    sentence, scene, pause = _sentence_ends(segments), sorted(float(c) for c in cuts), _pauses(segments)
    points: List[float] = []
    prev = start
    for k in range(1, n):
        ideal = start + k * part
        # inside the tolerance AND such that this part and every later part can still be at most max_s long
        lo, hi = max(prev + min_part, ideal - tol, end - (n - k) * max_s), min(end - min_part * (n - k), ideal + tol, prev + max_s)
        pick: Optional[float] = None
        for cands in (sentence, scene, pause):          # a sentence end beats a scene cut beats a pause
            near = [c for c in cands if lo <= c <= hi]
            if near:
                pick = min(near, key=lambda c: (abs(c - ideal), c))
                break
        if pick is None:
            pick = min(max(ideal, lo), hi) if lo <= hi else min(max(ideal, prev + min_part), end - min_part * (n - k))
        points.append(round(pick, 2))
        prev = pick
    return points


def split_long_entries(entries: Sequence[Dict[str, Any]], segments: Sequence[Dict[str, Any]], cuts: Sequence[float], max_s: float = MAX_ENTRY_S) -> List[Dict[str, Any]]:
    """The timeline with every entry cut to at most about max_s (parts share the title with `(i/n)` appended, the summary and the topics; speakers are those who speak inside the part when the transcript says, else the entry's).
    Ids are renumbered e1.. in time order; a part carries `split_from` (the original id) and `part` [i, n]."""
    out: List[Dict[str, Any]] = []
    for e in entries:
        a, b = float(e["start_s"]), float(e["end_s"])
        pts = split_points(a, b, segments, cuts, max_s)
        if not pts:
            out.append(dict(e))
            continue
        bounds = [a] + pts + [b]
        n = len(bounds) - 1
        for i in range(n):
            lo, hi = bounds[i], bounds[i + 1]
            spk = sorted({str(s["speaker"]) for s in segments if s.get("speaker") and s["end"] > lo and s["start"] < hi})
            p = dict(e)
            p.update(start_s=round(lo, 2), end_s=round(hi, 2), title=f"{e.get('title', '')} ({i + 1}/{n})".strip(), speakers=spk or list(e.get("speakers") or []), split_from=e.get("id"), part=[i + 1, n])
            out.append(p)
    for i, e in enumerate(out, start=1):
        e["id"] = f"e{i}"
    return out


_PART_SUFFIX = re.compile(r"\s*\(\d+\s*/\s*\d+\)\s*$")


def _norm_text(e: Dict[str, Any]) -> str:
    """The text of an entry for the equality test: title without a `(i/n)` part suffix, plus the summary; lower case, letters and digits only, one space between words."""
    t = _PART_SUFFIX.sub("", str(e.get("title") or ""))
    return " ".join(re.sub(r"[^\w]+", " ", f"{t} {e.get('summary') or ''}".lower()).split())


def merge_identical(entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A run of consecutive entries with the same normalised text becomes one entry spanning the run (id of the first, `merged_ids`, `cut_points` = the original boundaries inside it, title without the part suffix,
    importance = the highest, speakers and topics = the union in order). An entry without twin is returned as it is. The input is not changed; time order and the total span are kept."""
    out: List[Dict[str, Any]] = []
    run: List[Dict[str, Any]] = []

    def flush() -> None:
        if not run:
            return
        if len(run) == 1:
            out.append(dict(run[0]))
        else:
            m = dict(run[0])
            m.update(end_s=run[-1]["end_s"], title=_PART_SUFFIX.sub("", str(run[0].get("title") or "")), importance=max(int(x.get("importance") or 3) for x in run),
                     speakers=list(dict.fromkeys(sp for x in run for sp in (x.get("speakers") or []))), topics=list(dict.fromkeys(tp for x in run for tp in (x.get("topics") or []))),
                     merged_ids=[x.get("id") for x in run], cut_points=[round(float(x["start_s"]), 2) for x in run[1:]])
            m.pop("part", None)
            out.append(m)
        run.clear()

    for e in entries:
        if run and _norm_text(e) != _norm_text(run[0]):
            flush()
        run.append(e)
    flush()
    return out


def _shorten(text: str, limit: int) -> str:
    """Keep the beginning (60 %) and the end (40 %) of a long text, cut at word borders."""
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.6), int(limit * 0.4)
    h = text[:head].rsplit(" ", 1)[0] if " " in text[:head] else text[:head]
    t = text[-tail:].split(" ", 1)[1] if " " in text[-tail:] else text[-tail:]
    return f"{h} … {t}"


def transcript_by_scene(segments: Sequence[Dict[str, Any]], scenes: Sequence[Dict[str, Any]], max_chars: int = TRANSCRIPT_CHARS) -> str:
    """One line per scene that has speech: `12-19 S1 [12.4-15.0]: text | S2 [16.1-18.9]: text` (scene start-end in seconds; in brackets the start and the END of each speech segment, so a cut can be placed where a sentence ends). A speech segment belongs to the scene it starts in.
    The text of a scene is shortened to its share of `max_chars` (at least MIN_SCENE_CHARS, at most MAX_SCENE_CHARS characters). No speech at all: an empty string."""
    if not segments:
        return ""
    if not scenes:
        scenes = [{"t0": 0.0, "t1": max(float(s["end"]) for s in segments) + 1}]
    per: List[List[Dict[str, Any]]] = [[] for _ in scenes]
    j = 0
    for s in sorted(segments, key=lambda x: x["start"]):
        while j + 1 < len(scenes) and float(s["start"]) >= float(scenes[j]["t1"]) - 1e-9:
            j += 1
        per[j].append(s)
    used = [i for i, p in enumerate(per) if p]
    if not used:
        return ""
    budget = max(MIN_SCENE_CHARS, min(MAX_SCENE_CHARS, max_chars // len(used)))
    lines = []
    for i in used:
        parts = [f"{(s.get('speaker') or '?')} [{float(s['start']):.1f}-{float(s['end']):.1f}]: {str(s['text']).strip()}" for s in per[i]]
        body = _shorten(" | ".join(parts), budget)
        lines.append(f"{float(scenes[i]['t0']):g}-{float(scenes[i]['t1']):g} {body}")
    return "\n".join(lines)
