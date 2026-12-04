"""R342: choosing, levelling and looping library music for the DYNAMIC video mode, on the beat grid of the track (numpy only, no model, no AWS).

  music_for(mode, mood, duration_s, seed, tracks, recent=())   which track plays: deterministic from the video id, varied across videos, avoids the last N used
  music_volume_for(mode)                                        the music level handed to `media.mix_audio` (calm keeps 0.2)
  loop_layout(track, duration_s)                                the passes of a track cut on bar lines, and the beat times in OUTPUT seconds
  render_layout(samples, layout)                                the audio for that layout (beat-exact joins)
  beat_times(track, duration_s, offset_s)                       just the beat times (and downbeats) of the chosen track in output seconds, for cuts and zooms

`mode` is `"dynamic"` or anything else (calm, the planner's own choice stays the rule there: this module only supplies a deterministic fallback).
The catalogue entries are those of `engine.library.clean_catalog`, with the optional `beats`, `downbeats`, `drops`, `lufs`, `good_for` fields.
"""
import hashlib
import random
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

SR = 44100
DYNAMIC_MIN_ENERGY = 4
DYNAMIC_MIN_BPM = 100
CALM_MAX_ENERGY = 3
RECENT_N = 6                 # the last N tracks used are avoided while enough others exist
MUSIC_VOLUME = {"calm": 0.2, "dynamic": 0.5}   # R342 measured: see docs/MUSIC_DYNAMIC_R342.md (dynamic sits about 13 dB under the voice while it speaks, ducked, and fills the pauses)
JOIN_S = 0.08                # overlap at a loop join: short, so the beat stays exact


def is_dynamic(mode: Optional[str]) -> bool:
    return str(mode or "").lower() in ("dynamic", "dynamic_v1", "fast")


def music_volume_for(mode: Optional[str]) -> float:
    return MUSIC_VOLUME["dynamic" if is_dynamic(mode) else "calm"]


def _rank(seed: Any, tid: str) -> int:
    return int(hashlib.sha256(f"{seed}|{tid}".encode()).hexdigest()[:12], 16)


def candidates(mode: Optional[str], tracks: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if is_dynamic(mode):
        pool = [t for t in tracks if int(t.get("energy") or 0) >= DYNAMIC_MIN_ENERGY and int(t.get("bpm") or 0) >= DYNAMIC_MIN_BPM]
        beat_ready = [t for t in pool if t.get("beats")]
        return beat_ready or pool          # a track with a beat grid is preferred; without any, the dynamic mode still gets fast music
    return [t for t in tracks if int(t.get("energy") or 0) <= CALM_MAX_ENERGY]


def music_for(mode: Optional[str], mood: Optional[str], duration_s: float, seed: Any, tracks: Sequence[Dict[str, Any]], recent: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """One track of the catalogue, or None when nothing fits. Deterministic: the same (mode, mood, duration, seed, recent) always gives the same track, and different video ids spread over
    the whole eligible set. Order of preference: not among the last RECENT_N used; mood tag match; a track that does not need more than about 3 loops; then the seeded hash."""
    pool = candidates(mode, tracks)
    if not pool:
        return None
    avoid = set(list(recent)[-RECENT_N:])
    fresh = [t for t in pool if t["id"] not in avoid]
    if fresh:
        pool = fresh          # none fresh (a catalogue no bigger than N): repeating beats silence, the seeded order still decides
    m = str(mood or "").lower()

    def key(t: Dict[str, Any]):
        moods = {str(x).lower() for x in (t.get("mood") or [])} | {str(g).lower() for g in (t.get("good_for") or [])}
        hit = 0 if (m and m in moods) else 1
        secs = float(t.get("seconds") or 0) or 1.0
        loops = 0 if duration_s <= secs * 3 else 1
        return (hit, loops, _rank(seed, t["id"]))

    return sorted(pool, key=key)[0]


def pick_sequence(mode: Optional[str], seeds: Sequence[Any], tracks: Sequence[Dict[str, Any]], mood: Optional[str] = None, duration_s: float = 60.0, recent: Sequence[str] = ()) -> List[str]:
    """The tracks chosen for a run of videos, each one avoiding the last N before it (used by the tests and the owner's check that no two neighbours repeat)."""
    used = list(recent)
    out = []
    for s in seeds:
        t = music_for(mode, mood, duration_s, s, tracks, used)
        if t:
            used.append(t["id"])
            out.append(t["id"])
    return out


# ---- looping on the beat grid -------------------------------------------------------------------------------------------------------------------------------------------------

def _bars(track: Dict[str, Any]) -> List[float]:
    secs = float(track.get("seconds") or 0)
    downs = [float(x) for x in (track.get("downbeats") or [])]
    if len(downs) >= 3:
        return downs
    beats = [float(x) for x in (track.get("beats") or [])]
    if len(beats) >= 8:
        return beats[::4]
    return []


def loop_layout(track: Dict[str, Any], duration_s: float, join_s: float = JOIN_S) -> Dict[str, Any]:
    """How to fill `duration_s` from one track so every join is on a bar line: a pass is [loop_start, loop_end], both downbeats, an exact number of bars; the track plays once from 0 to
    loop_end (so its intro is heard once), then repeats the loop section. If the track is long enough it plays straight and no loop is needed. Without a beat grid the layout says
    `grid: False` and the caller falls back to `library.fit` (crossfaded loop, beats not exact).
    Returns {"passes": [{"src": [a, b], "at": t}], "beats": [...], "downbeats": [...], "grid": bool, "loops": n} with `at` and the times in OUTPUT seconds."""
    secs = float(track.get("seconds") or 0)
    bars = _bars(track)
    beats = [float(x) for x in (track.get("beats") or [])]
    if not bars or secs <= 0:
        return {"passes": [{"src": [0.0, min(secs, duration_s)], "at": 0.0}], "beats": [], "downbeats": [], "grid": False, "loops": 0}
    if secs >= duration_s:
        keep = lambda xs: [round(x, 3) for x in xs if x < duration_s]  # noqa: E731
        return {"passes": [{"src": [0.0, duration_s], "at": 0.0}], "beats": keep(beats), "downbeats": keep(bars), "grid": True, "loops": 0}
    # the loop end: the last bar line that leaves `join_s` of audio after it for the overlap
    ends = [b for b in bars if b + join_s <= secs]
    loop_end = ends[-1]
    # the loop start: the first bar line at or after the end of the 1-bar intro region (the first downbeat), so the repeat skips the lead-in
    loop_start = bars[0]
    bars_n = max(1, int(round((loop_end - loop_start) / max(1e-6, float(np.median(np.diff(bars)))))))
    period = loop_end - loop_start
    passes = [{"src": [0.0, loop_end + join_s], "at": 0.0}]
    t = loop_end
    while t < duration_s:
        passes.append({"src": [loop_start, loop_end + join_s], "at": round(t, 4)})
        t += period
    out_beats: List[float] = []
    out_downs: List[float] = []
    for i, p in enumerate(passes):
        a = 0.0 if i == 0 else loop_start
        b = loop_end
        shift = p["at"] - a
        out_beats += [x + shift for x in beats if a - 1e-6 <= x < b - 1e-6]
        out_downs += [x + shift for x in bars if a - 1e-6 <= x < b - 1e-6]
    clip = lambda xs: [round(x, 3) for x in xs if x < duration_s]  # noqa: E731
    return {"passes": passes, "beats": clip(out_beats), "downbeats": clip(out_downs), "grid": True, "loops": len(passes) - 1, "loop_bars": bars_n, "join_s": join_s}


def render_layout(samples: np.ndarray, layout: Dict[str, Any], duration_s: float) -> np.ndarray:
    """The audio for a `loop_layout`: each pass is cut from the decoded track (n, 2) and placed at its `at`, the last `join_s` of a pass fading out under the first `join_s` of the next fading in
    (equal power), so the joins are click-free and the beat stays on the grid. A layout without a grid is a plain cut/zero-padded copy; use `library.fit` for those."""
    n = int(duration_s * SR)
    out = np.zeros((n + SR, 2), np.float32)
    passes = layout["passes"]
    x = int(layout.get("join_s", JOIN_S) * SR)
    for i, p in enumerate(passes):
        a, b = int(p["src"][0] * SR), min(int(p["src"][1] * SR), samples.shape[0])
        seg = samples[a:b].copy()
        if seg.shape[0] == 0:
            continue
        env = np.ones(seg.shape[0], np.float32)
        k = min(x, seg.shape[0] // 2)
        if i > 0 and k:
            env[:k] = np.sin(np.linspace(0, np.pi / 2, k, dtype=np.float32))
        if i < len(passes) - 1 and k:
            env[-k:] *= np.cos(np.linspace(0, np.pi / 2, k, dtype=np.float32))
        at = int(round(p["at"] * SR))
        end = min(out.shape[0], at + seg.shape[0])
        out[at:end] += seg[: end - at] * env[: end - at, None]
    return out[:n]


def beat_times(track: Dict[str, Any], duration_s: float, offset_s: float = 0.0) -> Dict[str, List[float]]:
    """Beat and downbeat times of the track as it plays in a video of `duration_s`, in OUTPUT seconds, shifted by `offset_s` (the time the music starts in the video). The dynamic mode snaps
    its cuts and zooms to these. Empty lists when the track has no grid (the caller then cuts on its own timing)."""
    lay = loop_layout(track, duration_s - offset_s)
    return {"beats": [round(t + offset_s, 3) for t in lay["beats"]], "downbeats": [round(t + offset_s, 3) for t in lay["downbeats"]]}


def snap_to_beat(t: float, beats: Sequence[float], max_shift_s: float = 0.25) -> float:
    """The nearest beat to `t` if it is within `max_shift_s`, else `t` itself."""
    if not beats:
        return t
    b = min(beats, key=lambda x: abs(x - t))
    return b if abs(b - t) <= max_shift_s else t


def apply_to_plan(plan: Dict[str, Any], mode: Optional[str], seed: Any, tracks: Sequence[Dict[str, Any]], mood: Optional[str] = None, duration_s: float = 60.0, recent: Sequence[str] = ()) -> Optional[str]:
    """For the dynamic mode: set `plan["music"]` to a fast track chosen by `music_for` (replacing a calm choice of the planner) and embed its beat grid in the segment so the audio step can loop
    on the beat. Calm mode: untouched (the planner's own choice stays). Returns the chosen id, or None when nothing was changed."""
    if not is_dynamic(mode):
        return None
    cur = plan.get("music") if isinstance(plan.get("music"), dict) else {}
    named = next((t for t in tracks if t["id"] == cur.get("track")), None)
    t = named if named and int(named.get("energy") or 0) >= DYNAMIC_MIN_ENERGY and int(named.get("bpm") or 0) >= DYNAMIC_MIN_BPM else music_for(mode, mood, duration_s, seed, tracks, recent)
    if not t:
        return None
    plan["music"] = {"track": t["id"], **({"grid": grid_of(t)} if t.get("beats") else ({"bpm": t["bpm"]} if isinstance(t.get("bpm"), (int, float)) else {}))}   # R528: without a beat list the catalogue tempo goes along (engine/tempo.grid_for)
    return t["id"]


def grid_of(track: Dict[str, Any]) -> Dict[str, Any]:
    """The part of a catalogue entry the audio step needs to loop on the beat."""
    return {k: track[k] for k in ("beats", "downbeats") if track.get(k)}
