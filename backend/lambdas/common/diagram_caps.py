"""R544 (docs/DIAGRAM_V3_R541.md, "R544"): how many diagrams a video may carry, one rule for every place that decides it. Pure: no model, no network, no clock. Used only where the knob
`diagram_v3_on` is on (the beat-sheet check, the picture floor and the timeline step); with the knob off none of this runs.

A diagram that earns its arrow (a real chain, loop, hub or tree whose arrows the narration says) stays at its natural count, within two sane limits:
  * at most one per SECONDS_PER_DIAGRAM seconds of video (never fewer than one), and
  * never two in a row (the stronger one stays).
A diagram draws on a picture backdrop of its own (R541 `photo2`), so within these limits it counts as a picture for the picture floor of a video with pictures On.
"""
from typing import Any, Dict, List, Optional, Sequence, Set

SECONDS_PER_DIAGRAM = 45.0
WORDS_PER_SECOND = 1.85         # beat length from the narration when none is measured yet (a beat sheet): speech plus the pauses between beats; the live run of 4 Dec: 221 words in 121 s


def cap(total_seconds: float) -> int:
    """How many diagrams a video of this length may carry."""
    return max(1, int(float(total_seconds or 0.0) // SECONDS_PER_DIAGRAM))


def beat_seconds(beat: Dict[str, Any]) -> float:
    """Seconds of a beat (sheet or plan): a measured duration when there is one, else the narration at the pace of speech."""
    media = beat.get("media")
    d = media.get("duration") if isinstance(media, dict) else None
    if isinstance(d, (int, float)) and not isinstance(d, bool) and d > 0:
        return float(d)
    d = beat.get("duration")
    if isinstance(d, (int, float)) and not isinstance(d, bool) and d > 0:
        return float(d)
    return len(str(beat.get("narration") or "").split()) / WORDS_PER_SECOND


def beat_type(beat: Dict[str, Any]) -> Optional[str]:
    return beat.get("scene_type") or (beat.get("scene") or {}).get("type") or beat.get("type")


def keep(types: Sequence[Optional[str]], total_seconds: float, scores: Optional[Sequence[float]] = None) -> Set[int]:
    """The indices of the diagrams that stay: the strongest first (`scores`, default: the order of the video), at most `cap(total_seconds)`, none next to another that stays."""
    idx = [i for i, t in enumerate(types) if t == "diagram"]
    order = sorted(idx, key=lambda i: (-(scores[i] if scores is not None else 0.0), i))
    out: Set[int] = set()
    n = cap(total_seconds)
    for i in order:
        if len(out) >= n:
            break
        if i - 1 in out or i + 1 in out:
            continue
        out.add(i)
    return out


def keep_beats(beats: Sequence[Dict[str, Any]]) -> Set[int]:
    """`keep` for beats (a sheet's or a plan's): the length comes from the beats themselves."""
    return keep([beat_type(b) for b in beats], sum(beat_seconds(b) for b in beats))


def over(beats: Sequence[Dict[str, Any]]) -> List[int]:
    """The indices of diagram beats that are over the limits (the video's own order decides which stay)."""
    kept = keep_beats(beats)
    return [i for i, b in enumerate(beats) if beat_type(b) == "diagram" and i not in kept]
