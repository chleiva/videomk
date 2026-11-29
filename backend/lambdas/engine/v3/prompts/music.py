"""The music choice: a small call of its own (stage S4), never part of the script prompt (the v2 director prompt carried 7,200 characters of catalogue plus the rules in every call and every retry).

ONE answer shape, the one the code consumes: {"track": "<id>", "changes": [{"beat": <1-based beat number>, "track": "<id>"}]}  (`plan.sanitize_music`, `music.resolve`). The v2 prompt also showed
{"music": {"style": "<id>", "energy": 3}} in its JSON template, which nothing reads any more (the synthesised styles were removed on 2026-11-24).

Sound effects are not here: whether the planner keeps choosing them is an owner decision (review section 9, question 5), and the beat sheet no longer asks for them."""
import json
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

SYSTEM = """You choose the background music of a short video from a curated library of recordings.
First decide the video's dominant feeling and purpose (inform calmly, excite, warn, amuse, reflect, inspire, reassure), then pick the recording whose description names that feeling and that kind of topic. The topic's words alone mislead: a news item about a tragedy wants a solemn bed, not an upbeat newsroom one; a coding tutorial wants steady and unobtrusive, not dramatic. Match the energy to the pace of the script (calm explanation 1-2, everyday topics 3, announcements, sport or launches 4-5).
Most videos need one track. Change track only at a real shift of mood or chapter, naming the beat that starts the new part; a pause beat is a good place for a change.
Answer ONLY JSON: {"track": "<id>", "changes": [{"beat": <beat number>, "track": "<id>"}]}, where "changes" is optional and every id is written exactly as in the library.
Library (id, energy 1-5, tempo: what to expect):"""


def compact_catalogue(tracks: Sequence[Dict[str, Any]]) -> str:
    """One line per recording: id, energy, tempo and the description. The length is left out (a track shorter than the video loops by itself, `library.fit`)."""
    return "\n".join(f"{t['id']} (e{t['energy']}{', ' + str(t['bpm']) + ' bpm' if t.get('bpm') else ''}): {t['description']}" for t in tracks)


def music_system(tracks: Sequence[Dict[str, Any]]) -> str:
    """The fixed part: the rules and the catalogue. It changes only when the library does, so it is the cached prefix of the small call."""
    return SYSTEM + "\n" + compact_catalogue(tracks)


def music_user(title: str, mood: str, minutes: float, chapters: Optional[Sequence[Dict[str, Any]]] = None, *, pauses: Iterable[int] = (), hint: str = "", opening: str = "", recent: Iterable[str] = ()) -> str:
    """What this video is. `chapters`: [{"beat": 1-based number, "title": ...}] in order; `pauses`: the beat numbers of the pauses; `hint`: what the genre guides say about music (`genres.music_hint`);
    `opening`: the first line of the narration; `recent`: track ids used in recent videos (the caller's variety: prefer another when it fits as well)."""
    rows = [f"Video: {title}", f"Mood: {mood}", f"Length: {minutes:g} minutes" if minutes >= 1 else f"Length: {int(round(minutes * 60))} seconds"]
    if opening:
        rows.append(f"Opening line: {opening}")
    if chapters:
        rows.append("Chapters: " + "; ".join(f"beat {c['beat']}: {c['title']}" for c in chapters))
    pauses = sorted(set(pauses))
    if pauses:
        rows.append("Pause beats: " + ", ".join(str(p) for p in pauses))
    if hint:
        rows.append(f"Music for this kind of video: {hint}")
    recent = [r for r in dict.fromkeys(recent)]
    if recent:
        rows.append("Used in recent videos (prefer another when it fits as well): " + ", ".join(recent))
    return "\n".join(rows)


def parse_music_answer(text: str, n_beats: int, known: Optional[Set[str]] = None) -> Optional[Dict[str, Any]]:
    """The model's answer -> {"track", "changes"?} through the same sanitizer the plan uses, or None (no usable track: the video has no music, as in v2)."""
    from ... import plan as plan_mod
    raw = None
    dec, i = json.JSONDecoder(), (text or "").find("{")
    while i >= 0 and raw is None:
        try:
            cand, _ = dec.raw_decode(text[i:])
            if isinstance(cand, dict) and "track" in cand:
                raw = cand
        except json.JSONDecodeError:
            pass
        i = text.find("{", i + 1)
    return plan_mod.sanitize_music(raw, n_beats, known) if raw else None
