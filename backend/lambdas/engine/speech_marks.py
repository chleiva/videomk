"""Amazon Polly speech marks, read (knob `narration_cjk_on`, docs/LANGUAGES.md). Pure: no AWS call here; the marks come from recorded fixtures
(backend/tests/fixtures/speech/) or from a capture script.

Polly returns one JSON object per line: {"time": ms, "type": "sentence" | "word" | "viseme" | "ssml", "start": byte offset, "end": byte offset, "value": text}.
`start`/`end` are offsets in BYTES of the UTF-8 input text, so in Korean and Japanese (three bytes a character) they are not character offsets: `parse` turns them
into character offsets. A word mark has a start time only; its end is the start of the next word mark (the last one ends where the audio ends, when known).

Japanese word marks are not separated by spaces: Polly marks its own segmentation (a word and its particle may be one mark or two). Here a Japanese "word" is
exactly what Polly marks, located in the text by its character offsets; the engine's own timing pieces (engine/cjk_text.ja_tokens) are compared with them by
character offset (`piece_times`), never by text equality.
"""
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

Mark = Dict[str, Any]
Timed = Tuple[str, float, float]


def read(jsonl: str) -> List[Mark]:
    """The marks of a speech-marks response, in order; blank and broken lines are skipped."""
    out: List[Mark] = []
    for line in str(jsonl or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and "time" in m and "type" in m:
            out.append(m)
    return out


def _char_offset(text_bytes: bytes, byte_offset: int) -> int:
    return len(text_bytes[:max(0, int(byte_offset))].decode("utf-8", errors="ignore"))


def parse(jsonl: str, kind: str = "word", text: Optional[str] = None, total_s: Optional[float] = None) -> List[Timed]:
    """[(text, start_s, end_s)] of the marks of one `kind` ('word' or 'sentence'). With `text` (the input that was spoken) the text of each mark is cut from it by its
    character offsets (Polly's `value` can differ from the input after SSML or normalisation); else the mark's own value. `total_s`: where the last one ends (else its
    start + 0.3 s)."""
    marks = [m for m in read(jsonl) if m.get("type") == kind]
    tb = text.encode("utf-8") if text is not None else b""
    out: List[Timed] = []
    for i, m in enumerate(marks):
        s = float(m["time"]) / 1000.0
        if i + 1 < len(marks):
            e = float(marks[i + 1]["time"]) / 1000.0
        else:
            e = float(total_s) if total_s is not None and total_s > s else s + 0.3
        if text is not None and "start" in m and "end" in m:
            word = text[_char_offset(tb, m["start"]):_char_offset(tb, m["end"])]
        else:
            word = str(m.get("value") or "")
        out.append((word, round(s, 3), round(max(e, s), 3)))
    return out


def spans(jsonl: str, text: str, kind: str = "word") -> List[Tuple[int, int, float]]:
    """[(char_start, char_end, start_s)] of every mark of `kind`, in characters of `text`."""
    tb = text.encode("utf-8")
    return [(_char_offset(tb, m["start"]), _char_offset(tb, m["end"]), float(m["time"]) / 1000.0) for m in read(jsonl) if m.get("type") == kind and "start" in m]


def spans_from_words(text: str, words: Sequence[Tuple[str, float]]) -> List[Tuple[int, int, float]]:
    """[(char_start, char_end, start_s)] from marks already read as (word, start_s) (the recorded fixtures of tests/fixtures/speech/), found in `text` in order."""
    out: List[Tuple[int, int, float]] = []
    pos = 0
    for w, t in words:
        at = text.find(w, pos)
        if at < 0:
            continue
        out.append((at, at + len(w), float(t)))
        pos = at + len(w)
    return out


def piece_times(jsonl: Any, text: str, pieces: Sequence[str], total_s: Optional[float] = None) -> List[Optional[float]]:
    """The start time Polly's word marks give each of the engine's timing `pieces` of `text` (pieces in order, as found in the text): the time of the word mark that
    covers the piece's first character, interpolated by character inside a mark that covers several pieces. None for a piece not found. `jsonl`: the speech-marks
    response, or a list of (word, start_s) already read."""
    marks = spans(jsonl, text) if isinstance(jsonl, str) else spans_from_words(text, jsonl)
    if not marks:
        return [None] * len(pieces)
    ends = [marks[i + 1][2] if i + 1 < len(marks) else (total_s if total_s is not None else marks[i][2] + 0.3) for i in range(len(marks))]
    out: List[Optional[float]] = []
    pos = 0
    for p in pieces:
        at = text.find(p.strip(), pos) if p.strip() else -1
        if at < 0:
            out.append(None)
            continue
        pos = at + len(p.strip())
        hit = next((i for i, (a, b, _) in enumerate(marks) if a <= at < b), None)
        if hit is None:   # punctuation or a space between marks: the next mark's start
            hit = next((i for i, (a, _, _) in enumerate(marks) if a >= at), None)
            out.append(marks[hit][2] if hit is not None else None)
            continue
        a, b, t0 = marks[hit]
        frac = (at - a) / max(1, b - a)
        out.append(round(t0 + frac * (ends[hit] - t0), 3))
    return out


def chars_per_second(units: int, jsonl: str, total_s: Optional[float] = None) -> float:
    """Characters (engine/cjk_text.units of the text) per second of speech, from the first word mark to the end of the audio (or the last mark + 0.3 s)."""
    words = [m for m in read(jsonl) if m.get("type") == "word"]
    if not words or units <= 0:
        return 0.0
    t0 = float(words[0]["time"]) / 1000.0
    t1 = float(total_s) if total_s else float(words[-1]["time"]) / 1000.0 + 0.3
    return round(units / max(0.1, t1 - t0), 3)
