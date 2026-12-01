"""Speech to text chunk by chunk (slice 2): one Transcribe job per chunk, each with its OWN language plan, results cached by chunk key (a retry skips finished chunks), times made global, the overlap de-duplicated.

Why: one job per file means ONE language for the file (IdentifyLanguage) or a transcript in several languages with no control (IdentifyMultipleLanguages). Per chunk, a language probe of a few seconds (or the app language, or the
person's choice) fixes the language of each 10-minute stretch, so a video whose first half is English and second half Spanish is transcribed with the right model for each half.
Costs and limits (see the slice-2 doc): the same price per audio minute as one job (Transcribe batch is billed per second, no extra for language identification); a job has a 15 s floor in our estimate; a probe costs its own
seconds (about 45 s -> 0.0045 USD at 0.006/min per chunk). A language change INSIDE a chunk is not followed (use the `multi` plan for a mixed chunk). Speaker labels are per job: S1 of chunk 0 is not S1 of chunk 1, so every
segment carries its `chunk` index and the result says `speakers_scope: "chunk"`.
"""
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from lv import chunks as lvchunks, media, stt as lvstt

PROBE_S = 45.0


def chunk_plans(chunks: Sequence[Dict[str, Any]], request_language: Optional[str] = None, app_language: Optional[str] = None, detected: Optional[Mapping[int, str]] = None,
                mixed: bool = False, extra_options: Sequence[str] = ()) -> Dict[int, Dict[str, Any]]:
    """The language plan of every chunk (pure): an explicit request language wins for all chunks, else the language detected for that chunk, else the app language."""
    detected = detected or {}
    return {int(c["index"]): lvstt.language_plan(request_language, app_language, detected.get(int(c["index"])), mixed, extra_options) for c in chunks}


def stt_params(plan: Dict[str, Any], speakers: bool = True) -> Dict[str, Any]:
    """The cache-key parameters of one chunk's speech to text (the same in the library run and in the Step Functions stages, so both find each other's results)."""
    return {"plan": plan, "speakers": speakers}


def chunk_result(c: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    """One chunk's stored result from a transcription `r` of its audio (times local to the chunk) : segments at global times, tagged with the chunk."""
    off = float(c["start"])
    segs = [{**s, "start": round(s["start"] + off, 2), "end": round(s["end"] + off, 2), "chunk": int(c["index"])} for s in r["segments"]]
    pauses = [[round(p[0] + off, 2), round(p[1] + off, 2), int(p[2])] for p in (r.get("pauses") or [])]   # R213: word-level gaps, global times (a chunk stored before R213 has none: the cut list falls back to segment edges)
    out = {"segments": segs, "pauses": pauses, "language": r.get("language"), "languages": r.get("languages"), "billed_seconds": r.get("billed_seconds", 0.0), "cost_usd": r.get("cost_usd", 0.0), "words": r.get("words", 0)}
    if r.get("word_list") is not None:   # R314: only when the parser was asked for the words (a digest that keeps `words.json`): global times, like the segments
        out["word_list"] = [[round(float(w[0]) + off, 2), round(float(w[1]) + off, 2), w[2], w[3]] for w in r["word_list"]]
    return out


def probe_language(src: str, at: float, stt: Any, options: Sequence[str] = (), workdir: str = ".", seconds: float = PROBE_S, extract: Callable[..., bool] = media.extract_audio) -> Dict[str, Any]:
    """Language of the speech around `at`: a short job with IdentifyLanguage, no speaker labels. Returns {language, cost_usd, billed_seconds} (language None when there is no audio or no speech)."""
    path = os.path.join(workdir, f"probe_{int(at)}.flac")
    try:
        if not extract(src, path, start=max(0.0, at), duration=seconds):
            return {"language": None, "cost_usd": 0.0, "billed_seconds": 0.0}
        r = stt.transcribe(path, plan=lvstt.language_plan(extra_options=options), speakers=False, duration_s=seconds)
        return {"language": r.get("language"), "cost_usd": r.get("cost_usd", 0.0), "billed_seconds": r.get("billed_seconds", 0.0)}
    finally:
        if os.path.exists(path):
            os.remove(path)


def transcribe_chunks(src: str, chunks: Sequence[Dict[str, Any]], stt: Any, plans: Mapping[int, Dict[str, Any]], workdir: str, store: Any = None, fingerprint: str = "", speakers: bool = True,
                      extract: Callable[..., bool] = media.extract_audio, guard: Optional[Callable[[float], None]] = None) -> Dict[str, Any]:
    """Segments of the whole video at global times. A chunk whose key (file, chunk window, language plan, speakers) is in `store` is not transcribed again. `guard(estimate_usd)` is called before every job (the cost cap).
    A segment is kept by the chunk that owns its middle (the 2 s overlap is not transcribed twice in the result). Returns {segments, language (the one spoken longest), languages: [{chunk, language}], billed_seconds, cost_usd,
    computed, skipped, speakers_scope}."""
    os.makedirs(workdir, exist_ok=True)

    def work(c: Dict[str, Any]) -> Dict[str, Any]:
        plan = plans[int(c["index"])]
        dur = float(c["end"]) - float(c["start"])
        if guard:
            guard(lvstt.estimate_cost(dur))
        path = os.path.join(workdir, f"chunk_{c['index']}.flac")
        try:
            if not extract(src, path, start=float(c["start"]), duration=dur):
                return {"segments": [], "language": None, "billed_seconds": 0.0, "cost_usd": 0.0, "no_audio": True}
            r = stt.transcribe(path, plan=plan, speakers=speakers, duration_s=dur)
        finally:
            if os.path.exists(path):
                os.remove(path)
        return chunk_result(c, r)

    ran = lvchunks.run_chunks(chunks, work, store, fingerprint, "stt", lambda c: stt_params(plans[int(c["index"])], speakers))
    out = assemble(chunks, ran["results"], computed=ran["computed"], skipped=ran["skipped"])
    out["provider"] = getattr(stt, "name", "stt")
    return out


def assemble(chunks: Sequence[Dict[str, Any]], results: Sequence[Dict[str, Any]], computed: Sequence[int] = (), skipped: Sequence[int] = ()) -> Dict[str, Any]:
    """The transcript of the whole video from the per-chunk results (pure; the Step Functions stage `light.assemble` and `transcribe_chunks` both use it). A segment is kept by the chunk that owns its middle."""
    segments: List[Dict[str, Any]] = []
    for c, r in zip(chunks, results):
        for s in r["segments"]:
            mid = (s["start"] + s["end"]) / 2.0
            if c["own_start"] - 1e-9 <= mid < c["own_end"] - 1e-9 or (c is chunks[-1] and mid >= c["own_start"] - 1e-9):
                segments.append(s)
    segments.sort(key=lambda s: (s["start"], s["end"]))
    pauses: List[List[Any]] = []   # R213: a pause belongs to the chunk that owns its middle, like a segment (the overlap holds the same pause twice)
    for c, r in zip(chunks, results):
        for p in (r.get("pauses") or []):
            mid = (p[0] + p[1]) / 2.0
            if c["own_start"] - 1e-9 <= mid < c["own_end"] - 1e-9 or (c is chunks[-1] and mid >= c["own_start"] - 1e-9):
                pauses.append(p)
    pauses.sort(key=lambda p: (p[0], p[1]))
    seconds: Dict[str, float] = {}
    for c, r in zip(chunks, results):
        if r.get("language"):
            seconds[r["language"]] = seconds.get(r["language"], 0.0) + (c["own_end"] - c["own_start"])
    # the cost of the chunks computed now AND the ones kept from an earlier run are both part of the job; the ledger takes only what was computed now
    fresh = [r for c, r in zip(chunks, results) if c["index"] in computed]
    spent_now, billed_now = sum(r.get("cost_usd", 0.0) for r in fresh), sum(r.get("billed_seconds", 0.0) for r in fresh)
    return {"segments": segments, "pauses": pauses, "language": max(seconds, key=seconds.get) if seconds else None, "languages": [{"chunk": int(c["index"]), "language": r.get("language")} for c, r in zip(chunks, results)],
            "words": sum(r.get("words", 0) for r in results), "speakers": len({(s.get("chunk"), s.get("speaker")) for s in segments if s.get("speaker")}),
            "billed_seconds": sum(r.get("billed_seconds", 0.0) for r in results), "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in results), 6),
            "cost_usd_this_run": round(spent_now, 6), "billed_seconds_this_run": billed_now, "computed": list(computed), "skipped": list(skipped), "speakers_scope": "chunk"}


def assemble_words(chunks: Sequence[Dict[str, Any]], results: Sequence[Dict[str, Any]]) -> List[List[Any]]:
    """R314: the words of the whole video from the per-chunk results that kept them (`word_list`, global times), in time order. A word belongs to the chunk that owns its middle, like a segment (the 2 s overlap holds the
    same word twice). Pure."""
    out: List[List[Any]] = []
    for c, r in zip(chunks, results):
        for w in (r.get("word_list") or []):
            mid = (float(w[0]) + float(w[1])) / 2.0
            if c["own_start"] - 1e-9 <= mid < c["own_end"] - 1e-9 or (c is chunks[-1] and mid >= c["own_start"] - 1e-9):
                out.append(list(w))
    out.sort(key=lambda w: (w[0], w[1]))
    return out
