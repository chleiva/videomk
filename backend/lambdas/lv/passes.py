"""The two model passes of the long-video pipeline (Bedrock through engine.llm.complete, Sonnet 5.5 at low effort, structured output). No retry loop: a call is paid once; what comes back is cleaned by plain code.

  timeline_pass(window)  transcript lines + scene cuts + mosaics (images, each cell's time as text) -> {language, entries: [{start_s, end_s, title, summary, speakers, topics, importance}]}
  selection_pass(...)    the person's wish + the timeline -> {mode, segments: [{start_s, end_s, importance, reason}], notes}
Prompts are short and general (owner rule: no special-case rules, no name lists). Times are seconds everywhere.
`llm_call` is injectable (tests pass a recorded-output function; the default is engine.llm.complete) and is called as llm_call(system, user, images=[...], model=, effort=, thinking=, output_format=, max_tokens=) -> (text, meta).
"""
import json
import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from common import model_roles
from lv import entries as lventries, stt as lvstt
from lv.ledger import Ledger

DEFAULT_PROMPT = "A summary of the whole video."
IMG_TOKENS_EST = 1900            # a 1568 x 890 mosaic, w*h/750 (design E); replaced by the measured value once a call has run (ledger entry `tokens_in`)
MAX_IMAGES_PER_CALL = int(os.environ.get("LV_MAX_IMAGES", "8"))   # design: at most 8 per call; slice 1 measures the real limit
TIMELINE_MAX_TOKENS = 8000   # raised from 6000 (slice 3): a full 30-minute window writes about 5.3k tokens, 6000 was too close to the limit
SELECT_MAX_TOKENS = 3000

TIMELINE_SYSTEM = (
    "You index a long video from its transcript and from pictures. You get the transcript (lines: [start second] speaker: text), the scene cuts found by software, and numbered mosaic images: "
    "every cell is one frame, numbered row by row, and the time of each cell is given in the text. "
    "Return the timeline of the given window as consecutive entries without gaps, from the window start to its end. Start and end are in seconds; put boundaries where the scene or the topic really changes, "
    "preferably at a scene cut or a pause in speech, and split a long scene at every change of topic or speaker, so that an entry is rarely longer than about 30 seconds. Each entry has a short title, one or two plain sentences saying what is shown and what is said, who speaks (the speaker ids), a few topics, and an importance from 1 (filler) to 5 (essential)."
)
SELECT_SYSTEM = (
    "You choose which parts of a video to keep. You get the video's timeline, the transcript of each scene (in brackets the start and end second of each line) and what the person wants. "
    "Return the segments to keep, in time order, each with start and end in seconds, an importance from 1 to 5 and a one-line reason. "
    "Use whole timeline entries or parts of them, start and end where a sentence or a scene starts and ends, and let the segments together add up to the target length."
)


TIMELINE_SCHEMA: Dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["language", "entries"],
    "properties": {
        "language": {"type": "string"},
        "entries": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["start_s", "end_s", "title", "summary", "speakers", "topics", "importance"],
            "properties": {"start_s": {"type": "number"}, "end_s": {"type": "number"}, "title": {"type": "string"}, "summary": {"type": "string"},
                           "speakers": {"type": "array", "items": {"type": "string"}}, "topics": {"type": "array", "items": {"type": "string"}}, "importance": {"type": "integer"}}}},
    },
}
SELECTION_SCHEMA: Dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["mode", "segments", "notes"],
    "properties": {
        "mode": {"type": "string", "enum": ["summary", "parts", "extract", "highlights"]},
        "segments": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["start_s", "end_s", "importance", "reason"],
            "properties": {"start_s": {"type": "number"}, "end_s": {"type": "number"}, "importance": {"type": "integer"}, "reason": {"type": "string"}}}},
        "notes": {"type": "string"},
    },
}


def default_llm(system: str, user: str, **kw: Any) -> Tuple[str, Dict[str, Any]]:
    from engine import llm
    return llm.complete(system, user, **kw)


def _thinking() -> Any:
    return os.environ.get("LV_THINKING", "off")


def mosaic_legend(mosaics: Sequence[Dict[str, Any]]) -> str:
    """One line per image: which cells it holds and the time of each (the model never reads a time off a thumbnail)."""
    lines = []
    for m in mosaics:
        lines.append(f"Image {m['index']} (cells row by row, second of each): " + ", ".join(f"{c['n']}={c['t']:g}" for c in m["cells"]))
    return "\n".join(lines)


def scene_line(scenes: Sequence[Dict[str, Any]], t0: float, t1: float) -> str:
    return ", ".join(f"{s['t0']:g}-{s['t1']:g}" for s in scenes if s["t1"] > t0 and s["t0"] < t1)


def timeline_user(window: Tuple[float, float], segments: Sequence[Dict[str, Any]], scenes: Sequence[Dict[str, Any]], mosaics: Sequence[Dict[str, Any]], wish: str = "") -> str:
    t0, t1 = window
    parts = [f"Window: {t0:g} to {t1:g} seconds."]
    if wish and wish.strip():
        parts.append(f"The person is interested in: {wish.strip()[:300]}")
    parts.append("Transcript:\n" + (lvstt.window_text(segments, t0, t1) or "(no speech)"))
    parts.append("Scene cuts (seconds): " + (scene_line(scenes, t0, t1) or "none"))
    parts.append(mosaic_legend(mosaics))
    return "\n\n".join(parts)


def expected_out_tokens(kind: str, minutes: float, max_tokens: int) -> int:
    """What the model is expected to write, with headroom, for the guard (measured: timeline 177 tokens per source minute, selection 341 tokens for 5 minutes): never more than max_tokens. The guard used the worst case
    (max_tokens) before the first live run, which reserved USD 0.13 for a call that costs 0.02 and stopped every short video on its own cost cap; the ACTUAL cost is what the ledger books, and the cap is checked against the
    actual spend plus this estimate before each next paid step."""
    m = max(0.0, float(minutes))
    est = (400 + 1.3 * 177 * m) if kind == "timeline" else (600 + 10 * m)
    return int(min(max_tokens, est))


def estimate_call_usd(model: str, user: str, system: str, n_images: int, max_tokens: int, image_tokens: int = IMG_TOKENS_EST, out_tokens: Optional[int] = None) -> float:
    """What the guard compares to the cap: the input as counted (3.5 characters a token) plus the images, the output at `out_tokens` (default: the worst case, max_tokens)."""
    from engine import llm
    tin = int((len(user) + len(system)) / 3.5) + n_images * image_tokens
    return llm.estimate_cost(model, tin, max_tokens if out_tokens is None else out_tokens)


def _parse(text: str) -> Dict[str, Any]:
    try:
        d = json.loads(text)
    except ValueError:
        raise ValueError("the model did not return JSON")
    if not isinstance(d, dict):
        raise ValueError("the model did not return an object")
    return d


def clean_entries(entries: Sequence[Dict[str, Any]], t0: float, t1: float) -> List[Dict[str, Any]]:
    """Inside the window, sorted, no overlaps (a later entry starts where the earlier ends), no empty or backwards entries, importance 1 to 5."""
    out: List[Dict[str, Any]] = []
    for e in sorted((x for x in entries if isinstance(x, dict)), key=lambda x: (float(x.get("start_s", 0)), float(x.get("end_s", 0)))):
        try:
            a, b = max(t0, float(e["start_s"])), min(t1, float(e["end_s"]))
        except (KeyError, TypeError, ValueError):
            continue
        if out:
            a = max(a, out[-1]["end_s"])
        if b - a < 0.5:
            continue
        out.append({"start_s": round(a, 2), "end_s": round(b, 2), "title": str(e.get("title") or "")[:120], "summary": str(e.get("summary") or "")[:600],
                    "speakers": [str(x) for x in (e.get("speakers") or [])][:6], "topics": [str(x) for x in (e.get("topics") or [])][:8],
                    "importance": max(1, min(5, int(e.get("importance") or 3)))})
    return out


def timeline_pass(window: Tuple[float, float], segments: Sequence[Dict[str, Any]], scenes: Sequence[Dict[str, Any]], mosaics: Sequence[Dict[str, Any]], ledger: Ledger,
                  wish: str = "", llm_call: Optional[Callable[..., Tuple[str, Dict[str, Any]]]] = None, image_tokens: int = IMG_TOKENS_EST) -> Dict[str, Any]:
    """ONE call for one window. Raises ledger.CapExceeded before the call if it would pass the cap; more mosaics than MAX_IMAGES_PER_CALL is a ValueError (the caller splits the window)."""
    if len(mosaics) > MAX_IMAGES_PER_CALL:
        raise ValueError(f"{len(mosaics)} mosaics for one call (limit {MAX_IMAGES_PER_CALL})")
    model, effort = model_roles.lv_model_and_effort("lv_timeline")
    user = timeline_user(window, segments, scenes, mosaics, wish)
    ledger.guard("timeline", estimate_call_usd(model, user, TIMELINE_SYSTEM, len(mosaics), TIMELINE_MAX_TOKENS, image_tokens, expected_out_tokens("timeline", (window[1] - window[0]) / 60.0, TIMELINE_MAX_TOKENS)))
    with ledger.timed("timeline_call", compute=False):
        text, meta = (llm_call or default_llm)(TIMELINE_SYSTEM, user, images=[m["jpeg"] for m in mosaics], model=model, effort=effort, thinking=_thinking(), output_format=TIMELINE_SCHEMA, max_tokens=TIMELINE_MAX_TOKENS)
    ledger.add_bedrock("timeline", meta, images=len(mosaics), window=list(window), stop_reason=meta.get("stop_reason"), user_chars=len(user))
    d = _parse(text)
    return {"language": str(d.get("language") or ""), "entries": clean_entries(d.get("entries") or [], window[0], window[1]), "window": list(window), "meta": {k: meta.get(k) for k in ("model", "tokens_in", "tokens_out", "cost_usd", "stop_reason")}}


def merge_windows(parts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The entries of overlapping windows as one timeline: a later window's entry that starts before the earlier timeline ends is cut to start there (the 60 s overlap is only for context)."""
    out: List[Dict[str, Any]] = []
    for p in sorted(parts, key=lambda p: p["window"][0]):
        for e in p["entries"]:
            e = dict(e)
            if out:
                e["start_s"] = max(e["start_s"], out[-1]["end_s"])
                if e["end_s"] - e["start_s"] < 0.5:
                    continue
            out.append(e)
    for i, e in enumerate(out, start=1):
        e["id"] = f"e{i}"
    return out


def timeline_text(entries: Sequence[Dict[str, Any]]) -> str:
    """One line per entry; an entry merged from identical consecutive ones (entries.merge_identical) shows its first and last id and the cut points inside it."""
    def line(e: Dict[str, Any]) -> str:
        ids = e["id"] if not e.get("merged_ids") else f"{e['merged_ids'][0]}-{e['merged_ids'][-1]}"
        cuts = f" (cut points {', '.join(f'{c:g}' for c in e['cut_points'])})" if e.get("cut_points") else ""
        return f"[{ids}] {e['start_s']:g}-{e['end_s']:g} importance {e['importance']} {e['title']}: {e['summary']}" + (f" (speakers {', '.join(e['speakers'])})" if e.get("speakers") else "") + cuts
    return "\n".join(line(e) for e in entries)


def default_target(duration_s: float) -> float:
    """Design section 6: 10 % of the source, at least 30 s, at most 5 minutes (never more than the source)."""
    return float(min(duration_s, max(30.0, min(300.0, duration_s * 0.10))))


def selection_user(entries: Sequence[Dict[str, Any]], duration_s: float, wish: str, target: Optional[float], segments: Sequence[Dict[str, Any]] = (), scenes: Sequence[Dict[str, Any]] = (),
                   transcript_chars: int = lventries.TRANSCRIPT_CHARS, span: Optional[Tuple[float, float]] = None) -> str:
    """`span` (R227, a trim): (start, end) in source seconds when only a part of the file is used; the line about the length then says so and every time in the prompt is a second of the whole file. None (the default, and
    always for an untrimmed video) keeps the text exactly as it was."""
    length = f"about {target:g} seconds" if target else "as long as the request needs"
    size = f"The video is {duration_s:g} seconds long." if span is None else f"The video part to use runs from second {span[0]:g} to second {span[1]:g} ({duration_s:g} seconds); every time below is a second of the whole file."
    user = f"Wanted: {wish[:600]}\nTarget length: {length}. {size}\n\nTimeline:\n{timeline_text(lventries.merge_identical(entries))}"   # slice 5a: identical consecutive entries are one line
    tr = lventries.transcript_by_scene(segments, scenes, transcript_chars, span=span) if segments else ""   # R231: long scenes are written as time slices; a trim keeps every line inside its range
    if tr:
        user += "\n\nTranscript by scene (seconds):\n" + tr
    return user


def selection_pass(entries: Sequence[Dict[str, Any]], duration_s: float, ledger: Ledger, prompt: str = "", target_s: Optional[float] = None,
                   llm_call: Optional[Callable[..., Tuple[str, Dict[str, Any]]]] = None, segments: Sequence[Dict[str, Any]] = (), scenes: Sequence[Dict[str, Any]] = (),
                   span: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """`segments` (the transcript) and `scenes` (the scene list) are optional: with them the model also reads what is said, scene by scene (entries.transcript_by_scene).
    `duration_s` is the LENGTH of what is used (the whole video, or the trimmed part when `span` = (start, end) in source seconds is given). R227: a target longer than that length is the length (a summary is never longer than its source)."""
    model, effort = model_roles.lv_model_and_effort("lv_select")
    wish = (prompt or "").strip() or DEFAULT_PROMPT
    target: Optional[float] = default_target(duration_s) if target_s is None else (float(target_s) if target_s > 0 else None)   # 0 = no target length: as long as the request needs
    if target is not None:
        target = min(target, float(duration_s))
    user = selection_user(entries, duration_s, wish, target, segments, scenes, span=span)
    ledger.guard("selection", estimate_call_usd(model, user, SELECT_SYSTEM, 0, SELECT_MAX_TOKENS, out_tokens=expected_out_tokens("selection", duration_s / 60.0, SELECT_MAX_TOKENS)))
    with ledger.timed("selection_call", compute=False):
        text, meta = (llm_call or default_llm)(SELECT_SYSTEM, user, images=[], model=model, effort=effort, thinking=_thinking(), output_format=SELECTION_SCHEMA, max_tokens=SELECT_MAX_TOKENS)
    ledger.add_bedrock("selection", meta, images=0, stop_reason=meta.get("stop_reason"), user_chars=len(user))
    d = _parse(text)
    return {"mode": d.get("mode") or "summary", "prompt": wish, "target_s": target, "segments": [s for s in (d.get("segments") or []) if isinstance(s, dict)], "notes": str(d.get("notes") or ""),
            "meta": {k: meta.get(k) for k in ("model", "tokens_in", "tokens_out", "cost_usd", "stop_reason")}}
