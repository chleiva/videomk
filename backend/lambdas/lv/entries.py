"""Deterministic preparation of the selection pass (slice 2, from the slice-1 live check): no model, pure functions.

split_long_entries   an entry longer than MAX_ENTRY_S (default 45 s, env LV_MAX_ENTRY_S) is cut into ceil(L / max) equal-ish parts, none longer than max, at the best boundary near each ideal split point: the end of a spoken sentence, else a scene cut, else a pause between
                     speech segments, else the ideal point itself. The model ignored "about 30 seconds" in the timeline prompt (entries of 48 to 121 s), so a request such as "parts of about 30 seconds" could not be met; with
                     entries of at most 45 s it can, and the selection pass sees boundaries it can use.
merge_identical      slice 5a: consecutive entries whose text is the same (the parts of a split entry, or a title card the model wrote six times) become ONE entry for the selection prompt, with the original cut points listed on it
                     (`cut_points`): fewer tokens, no repeated picks of the same text; `timeline.json` keeps the split entries. No model, no prompt rule.
transcript_by_scene  the transcript as one short line per scene (seconds, speaker, text; long text keeps its beginning and its end), under a character budget, for the selection pass next to the timeline: the model then
                     chooses by what is said, not only by the summaries, and starts and ends where a sentence does.
                     R231: a scene longer than 1.5 x SLICE_S (a talking head, a long continuous shot) is one line per TIME SLICE of about 60 s (30 to 90), cut at the end of a spoken sentence (else a pause between segments), each line with its own
                     start-end; the budget is shared by water-filling (every line keeps its whole text up to MAX_LINE_CHARS; when the total is over the budget the longest lines are shortened evenly, the shortest are never touched),
                     so a 10-minute single-scene range reaches the director whole (it got 600 characters, 6 %) and a 2-hour one is thinned evenly, never by dropping its middle.
"""
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAX_ENTRY_S = float(os.environ.get("LV_MAX_ENTRY_S", "45"))
MIN_PART_S = 5.0            # a part is never shorter than this
SNAP_FRACTION = 0.30        # a boundary may move at most this share of the part length away from its ideal place
SENTENCE_END = re.compile(r"[.!?…。？！]['\")\]]*\s*$")
TRANSCRIPT_CHARS = int(os.environ.get("LV_SELECT_TRANSCRIPT_CHARS", "24000"))   # R231: was 8000 (about 2,300 tokens); 24000 is about 6,900 tokens at the 3.5 characters a token the guard counts (about 5,700 real), see the slice 7 doc
MIN_SCENE_CHARS = 40
MAX_LINE_CHARS = 1800       # R231: the most text one line (a scene, or a slice of a long scene) keeps; it was 600 per scene. 1,800 characters is 90 s of speech at 230 words a minute (people talk at 130 to 190), so a slice is never shortened when the budget allows
SLICE_S = float(os.environ.get("LV_SLICE_S", "60"))   # R231: a scene longer than 1.5 x this (90 s) is cut into ceil(L / 60) time slices of about 60 s (30 to 90 s)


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


def _fill_level(lengths: Sequence[int], budget: int, lo: int, hi: int) -> int:
    """Water-filling: the largest per-line limit L in [lo, hi] with sum(min(len, L)) <= budget (lo when even that is over the budget). Short lines keep everything, only the longest are cut, all to the same limit."""
    if sum(min(n, hi) for n in lengths) <= budget:
        return hi
    a, b = lo, hi
    while a < b:
        m = (a + b + 1) // 2
        if sum(min(n, m) for n in lengths) <= budget:
            a = m
        else:
            b = m - 1
    return a


def scene_slices(t0: float, t1: float, segments: Sequence[Dict[str, Any]], slice_s: float = SLICE_S) -> List[float]:
    """R231: the slice boundaries of one scene [t0, t1]: [t0, b1, ..., t1], consecutive, no gap, no overlap. A scene of at most 1.5 x slice_s (90 s) is one slice. A longer one is cut into n = ceil(L / slice_s) parts of about
    L / n seconds (never more than slice_s on average, so there is room to move a boundary); each boundary goes to the end of a spoken sentence (a speech segment whose text ends with . ? !) within 25 % of a part from its ideal place,
    else to the end of any speech segment (a pause of a second, a change of speaker) in that reach, else stays at the ideal place. Every part keeps at least half of the nominal length and at most 1.5 times it (90 s). `segments`: the
    speech segments of this scene. Pure and deterministic."""
    length = t1 - t0
    if slice_s <= 0 or length <= 1.5 * slice_s + 1e-9:
        return [t0, t1]
    n = math.ceil(length / slice_s - 1e-9)
    part = length / n
    tol, lo_part = 0.25 * part, 0.5 * part
    sentence, pause = _sentence_ends(segments), _pauses(segments)
    bounds = [t0]
    for k in range(1, n):
        ideal = t0 + k * part
        lo, hi = max(bounds[-1] + lo_part, ideal - tol), min(t1 - (n - k) * lo_part, ideal + tol)
        pick = ideal if lo > hi else None
        for cands in (sentence, pause):
            if pick is not None:
                break
            near = [c for c in cands if lo <= c <= hi]
            if near:
                pick = min(near, key=lambda c: (abs(c - ideal), c))
        if pick is None:
            pick = min(max(ideal, lo), hi)
        bounds.append(round(pick, 2))
    bounds.append(t1)
    return bounds


def transcript_by_scene(segments: Sequence[Dict[str, Any]], scenes: Sequence[Dict[str, Any]], max_chars: int = TRANSCRIPT_CHARS, span: Optional[Sequence[float]] = None, slice_s: float = SLICE_S) -> str:
    """One line per scene that has speech: `12-19 S1 [12.4-15.0]: text | S2 [16.1-18.9]: text` (scene start-end in seconds; in brackets the start and the END of each speech segment, so a cut can be placed where a sentence ends). A speech segment belongs to the scene it starts in.
    R231: a scene longer than 1.5 x `slice_s` is written as one line per time slice (scene_slices), each line with the start and end of ITS slice, and a segment belongs to the slice it starts in, so no text is repeated.
    The text is shortened to `max_chars` characters in total (line prefixes not counted) by water-filling: every line keeps at most MAX_LINE_CHARS, and when the sum is over the budget the longest lines are cut to one common limit
    (at least MIN_SCENE_CHARS), each keeping its beginning and its end. When even MIN_SCENE_CHARS per line is over the budget (thousands of tiny scenes) consecutive lines are joined in groups, so the text never exceeds the budget by more than
    the 40-character floor of one line per group. `span` = (start, end) (R227, a trim): speech and scenes outside it are ignored and no line reaches outside it. No speech at all: an empty string."""
    segs = [s for s in segments if span is None or (float(s["end"]) > float(span[0]) and float(s["start"]) < float(span[1]))]
    if not segs:
        return ""
    if not scenes:
        scenes = [{"t0": float(span[0]) if span else 0.0, "t1": float(span[1]) if span else max(float(s["end"]) for s in segs) + 1}]
    if span is not None:
        scenes = [{**sc, "t0": max(float(sc["t0"]), float(span[0])), "t1": min(float(sc["t1"]), float(span[1]))} for sc in scenes]
        scenes = [sc for sc in scenes if float(sc["t1"]) > float(sc["t0"])]
        if not scenes:
            return ""
    per: List[List[Dict[str, Any]]] = [[] for _ in scenes]
    j = 0
    for s in sorted(segs, key=lambda x: x["start"]):
        while j + 1 < len(scenes) and float(s["start"]) >= float(scenes[j]["t1"]) - 1e-9:
            j += 1
        per[j].append(s)
    cells: List[Tuple[float, float, List[Dict[str, Any]]]] = []      # (start, end, segments) of every line to write: a scene, or a slice of a long scene
    for i, sc in enumerate(scenes):
        if not per[i]:
            continue
        a, b = float(sc["t0"]), float(sc["t1"])
        bounds = scene_slices(a, b, per[i], slice_s)
        k = 0
        for n in range(len(bounds) - 1):
            mine = []
            while k < len(per[i]) and (float(per[i][k]["start"]) < bounds[n + 1] - 1e-9 or n == len(bounds) - 2):
                mine.append(per[i][k])
                k += 1
            if mine:
                cells.append((bounds[n], bounds[n + 1], mine))
    if not cells:
        return ""
    if len(cells) * MIN_SCENE_CHARS > max_chars:     # more lines than the floor allows: join consecutive lines in groups of g
        g = math.ceil(len(cells) * MIN_SCENE_CHARS / max(max_chars, MIN_SCENE_CHARS))
        cells = [(cells[x][0], cells[min(x + g, len(cells)) - 1][1], [s for c in cells[x:x + g] for s in c[2]]) for x in range(0, len(cells), g)]
    bodies = [" | ".join(f"{(s.get('speaker') or '?')} [{float(s['start']):.1f}-{float(s['end']):.1f}]: {str(s['text']).strip()}" for s in c[2]) for c in cells]
    level = _fill_level([len(x) for x in bodies], max_chars, MIN_SCENE_CHARS, MAX_LINE_CHARS)
    lines = [f"{c[0]:g}-{c[1]:g} {x if len(x) <= level else _shorten(x, level - 3)}" for c, x in zip(cells, bodies)]
    return "\n".join(lines)
