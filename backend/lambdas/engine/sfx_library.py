"""R428: the sound-effects library (docs/SFX_LIBRARY_R428.md). A large, clean, searchable set of real-sounding effects, and a very restrained way to use it.

THE RULE (owner, 3 Dec 2026: "I really want to avoid noise. Nothing weird."): the library is big so the RIGHT sound can be found for a concept; the USE is small. Everything below is built so that the default is silence:
  * OFF by default: the knob `sfx_library_on` (common/plans.py, travels in the plan's `ai` knobs) is off on QA and prod until the owner has listened. Off: this module is never called and the mix is exactly what it was.
  * `sfx_policy(style, reduced_motion, effects_off)`: Editorial/formal = no effects at all; Documentary = a soft transition or impact at a chapter start only; Social = the full SPARSE set; reduced motion or an
    "effects off" request = silence, always. (The style row is built by another agent: this is the one pure function that reads it.)
  * `place(...)`: at most one effect per 12 s of video, never in the first 2 s or the last 1.5 s, never two within 3 s, never in the loudest speech (it moves to a quiet spot within 0.8 s or is dropped).
  * `render_track(...)`: quiet by default (8 dB under the speech level) and ducked a further 12 dB under any narration; no beds, no loops, no ambience.
  * A scene is only ever a source of an event the director's plan already shows (a chapter title, a counter, a map, a photo, a sketch, typing); there are no random sprinkles on the beat.

Library files (engine/assets/sfx/, small by design: mono opus about 24 kbps): `manifest.json` (every clip: id, concept, group, tier, name, description, event, intensity, mood tags, duration, loudness, source, licence, prompt,
seed, file) and `index.npy` (one unit vector per clip, float16, Cohere Embed v4 of its description, rows in manifest order). `search(text, k, filters)` is cosine similarity over that index; with no index (or no embedder) it falls
back to a deterministic keyword and group match, so a missing file never breaks a video.
"""
import hashlib
import json
import os
import re
import subprocess
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

KNOB = "sfx_library_on"
ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "sfx")

# ----------------------------------------------------------------------------- the restraint numbers (docs section 5)
SPACING_S = 12.0        # at most one effect per this many seconds of video
MIN_GAP_S = 3.0         # never two effects closer than this
FIRST_S = 2.0           # nothing in the first seconds
LAST_S = 1.5            # nothing in the last seconds
DUCK_DB = -12.0         # under any narration
REL_DB = -8.0           # level of an effect against the speech level, before ducking
SHIFT_S = 0.8           # how far an effect may move to find a quiet spot
SPEECH_LOUD_PERCENTILE = 70.0
LIBRARY_LUFS = -24.0    # the level every clip is stored at (BS.1770 K-weighted, whole clip; scripts/sfx_r428/measure.py)

# event kinds, most important first (the sparse filter keeps the important ones when it must choose)
EVENT_PRIORITY = ("chapter_start", "counter", "map_pin", "photo", "sketch", "list_item", "typing", "scene_cut")
# what each event may sound like: concept ids (curated from the clips that survived the quality filter; a missing one is skipped, and no clip at all means silence)
EVENT_CONCEPTS: Dict[str, Tuple[str, ...]] = {
    "chapter_start": ("thud_mallet_drum", "thud_soft_low", "whoosh_cloth_medium", "whoosh_air_medium", "whoosh_wind_medium"),
    "counter": ("tick_counter_hand", "tick_wrist_watch", "tick_clock_pair", "tick_metronome_wood"),
    "map_pin": ("pop_felt_tap", "pop_wood_clack"),
    "photo": ("camera_dslr_shutter", "camera_film_shutter"),
    "sketch": ("marker_underline", "marker_whiteboard_stroke", "marker_circle", "pencil_shade_fast", "paper_page_turn_thick", "paper_sketch_lift"),
    "list_item": ("ui_soft_tick", "ui_wood_tap", "ui_wood_block_tick", "ui_select_thock"),
    "typing": ("typing_laptop_burst", "typing_mech_soft_burst", "typing_membrane_slow"),
    "scene_cut": ("whoosh_cloth_short", "whoosh_air_short", "whoosh_wind_short", "swipe_sleeve"),
}
# scene type -> the event its first moment is
SCENE_EVENTS: Dict[str, str] = {
    "title": "chapter_start", "chapter_card": "chapter_start",
    "counter": "counter", "stat": "counter",
    "map": "map_pin",
    "image": "photo", "gallery": "photo", "photo_frame": "photo", "annotated_image": "photo",
    "whiteboard": "sketch", "presenter": "sketch",
    "bullets": "list_item", "checklist": "list_item", "steps": "list_item", "ranking": "list_item", "icons": "list_item",
    "code": "typing", "equation": "typing",
}


# ----------------------------------------------------------------------------- policy (the function the style row calls)
def _norm_style(style: Any) -> str:
    return str(style or "").strip().lower()


def sfx_policy(style: Any = None, reduced_motion: bool = False, effects_off: bool = False, duration_s: Optional[float] = None) -> Dict[str, Any]:
    """What effects a video may have. Pure. `style` is the visual style row (`editorial | documentary | social`, anything else or None = the most careful one, documentary).
    Reduced motion and an explicit "effects off" are silence whatever the style says."""
    s = _norm_style(style)
    base = {"enabled": False, "events": (), "style": s or "documentary", "spacing_s": SPACING_S, "min_gap_s": MIN_GAP_S, "first_s": FIRST_S, "last_s": LAST_S,
            "duck_db": DUCK_DB, "rel_db": REL_DB, "ambience": False, "loops": False, "reason": ""}
    if reduced_motion:
        return {**base, "reason": "reduced_motion"}
    if effects_off:
        return {**base, "reason": "effects_off"}
    if s in ("editorial", "formal"):
        return {**base, "reason": "style_editorial"}
    if s == "social":
        return {**base, "enabled": True, "events": EVENT_PRIORITY, "reason": "social"}
    return {**base, "enabled": True, "events": ("chapter_start",), "reason": "documentary" if s == "documentary" else "default_careful"}


# ----------------------------------------------------------------------------- events and placement (pure)
def events_from_timeline(timeline: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Candidate events from a built timeline: the first moment of a scene whose type shows one of the kinds, plus a cut event at every scene change. Order is by time; `place` decides what survives."""
    out: List[Dict[str, Any]] = []
    for i, sc in enumerate(timeline.get("scenes") or []):
        if i == 0:
            continue
        t = float(sc.get("start") or 0.0)
        kind = SCENE_EVENTS.get(str(sc.get("type") or ""))
        if kind:
            out.append({"t": round(t + (0.0 if kind in ("chapter_start", "photo", "map_pin") else 0.1), 3), "kind": kind, "scene": i})
        out.append({"t": round(max(0.0, t - 0.12), 3), "kind": "scene_cut", "scene": i})
    return out


def loud_frames(narration: np.ndarray, sr: int, frame_s: float = 0.02) -> np.ndarray:
    """Boolean per 20 ms frame: True where the speech is in its louder part (above the 70th percentile of the frames that carry speech)."""
    h = max(1, int(frame_s * sr))
    n = narration.size // h
    if n == 0:
        return np.zeros(0, dtype=bool)
    e = np.sqrt(np.mean(narration[: n * h].astype(np.float64).reshape(n, h) ** 2, axis=1))
    act = e > max(1e-4, float(e.max()) * 0.03)
    if not act.any():
        return np.zeros(n, dtype=bool)
    return act & (e >= float(np.percentile(e[act], SPEECH_LOUD_PERCENTILE)))


def _clear(loud: Optional[np.ndarray], t: float, dur: float, frame_s: float = 0.02) -> bool:
    if loud is None or loud.size == 0:
        return True
    a, b = int(t / frame_s), int((t + dur) / frame_s) + 1
    return not bool(loud[a:b].any())


def place(events: Sequence[Dict[str, Any]], duration: float, policy: Dict[str, Any], loud: Optional[np.ndarray] = None, clip_seconds: Optional[Callable[[str], float]] = None) -> List[Dict[str, Any]]:
    """The sparse filter. Keeps an event only if its kind is allowed, it is not in the first or last seconds, there is room (one per `spacing_s`), it is `min_gap_s` away from the others and
    its sound does not fall into the louder speech (moved by up to 0.8 s to a quiet spot, else dropped). Important kinds win when there is not room for all."""
    if not policy.get("enabled"):
        return []
    allowed = tuple(policy.get("events") or ())
    cap = int(max(0, duration // float(policy["spacing_s"])))
    pool = [e for e in events if e["kind"] in allowed and policy["first_s"] <= e["t"] <= duration - policy["last_s"]]
    pool.sort(key=lambda e: (EVENT_PRIORITY.index(e["kind"]) if e["kind"] in EVENT_PRIORITY else 99, e["t"]))
    chosen: List[Dict[str, Any]] = []
    for e in pool:
        if len(chosen) >= cap:
            break
        dur = float(clip_seconds(e["kind"])) if clip_seconds else 1.0
        t = None
        for shift in (0.0, -0.2, 0.2, -0.4, 0.4, -0.6, 0.6, -SHIFT_S, SHIFT_S):
            tt = e["t"] + shift
            if tt < policy["first_s"] or tt > duration - policy["last_s"]:
                continue
            if any(abs(tt - c["t"]) < policy["min_gap_s"] for c in chosen):
                continue
            if _clear(loud, tt, dur):
                t = tt
                break
        if t is not None:
            chosen.append({**e, "t": round(t, 3)})
    chosen.sort(key=lambda e: e["t"])
    return chosen


# ----------------------------------------------------------------------------- the library files
_cache: Dict[str, Any] = {}


def reset() -> None:
    _cache.clear()


def load(asset_dir: Optional[str] = None) -> Dict[str, Any]:
    """{'clips': [manifest rows in index order], 'by_id': {...}, 'vectors': (N, D) float32 unit rows or None, 'dir': asset_dir}. Missing files give an empty library (never an error)."""
    d = asset_dir or ASSET_DIR
    if d in _cache:
        return _cache[d]
    lib: Dict[str, Any] = {"clips": [], "by_id": {}, "vectors": None, "dir": d}
    try:
        man = json.load(open(os.path.join(d, "manifest.json")))
        lib["clips"] = list(man.get("clips") or [])
        lib["by_id"] = {c["id"]: c for c in lib["clips"]}
        p = os.path.join(d, "index.npy")
        if os.path.exists(p):
            v = np.load(p).astype(np.float32)
            if v.shape[0] == len(lib["clips"]):
                n = np.linalg.norm(v, axis=1, keepdims=True)
                lib["vectors"] = v / np.where(n == 0, 1.0, n)
    except (OSError, ValueError, KeyError):
        pass
    _cache[d] = lib
    return lib


def _tokens(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2]


def _passes(c: Dict[str, Any], filters: Optional[Dict[str, Any]]) -> bool:
    for k, v in (filters or {}).items():
        if k == "max_seconds":
            if float(c.get("seconds", 0)) > float(v):
                return False
        elif k == "mood":
            if v not in (c.get("mood") or []):
                return False
        elif k in ("group", "tier", "intensity", "concept"):
            vs = v if isinstance(v, (list, tuple, set)) else [v]
            if c.get(k) not in vs:
                return False
    return True


def default_embedder() -> Callable[[str], Sequence[float]]:
    from common import library_search   # Cohere Embed v4 on Bedrock (never Titan): the one embedder of the whole product
    return library_search.embed_text


def search(text: str, k: int = 5, filters: Optional[Dict[str, Any]] = None, embed: Optional[Callable[[str], Sequence[float]]] = None, asset_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """The clips that best match `text`, best first: [{**manifest row, 'score': cosine}]. `filters`: group, tier, intensity, concept (a value or a list), mood (a tag), max_seconds.
    Cosine similarity over the shipped index; with no index or no working embedder: a deterministic keyword match (then the manifest order), so the answer never depends on a service being up."""
    lib = load(asset_dir)
    rows = [(i, c) for i, c in enumerate(lib["clips"]) if _passes(c, filters)]
    if not rows:
        return []
    scored: Optional[List[Tuple[float, int]]] = None
    if lib["vectors"] is not None:
        try:
            q = np.asarray((embed or default_embedder())(text), dtype=np.float32)
            q = q / (float(np.linalg.norm(q)) or 1.0)
            sims = lib["vectors"] @ q
            scored = [(float(sims[i]), i) for i, _ in rows]
        except Exception:   # noqa: BLE001 - the embedder is a service; the library must still answer
            scored = None
    if scored is None:
        q = set(_tokens(text))
        scored = []
        for i, c in rows:
            words = set(_tokens(" ".join([c.get("name", ""), c.get("description", ""), c.get("event", ""), " ".join(c.get("mood") or []), c.get("group", "")])))
            scored.append((len(q & words) / (len(q) or 1), i))
    scored.sort(key=lambda x: (-x[0], lib["clips"][x[1]]["id"]))
    return [{**lib["clips"][i], "score": round(s, 4)} for s, i in scored[:k]]


# ----------------------------------------------------------------------------- choosing a clip (deterministic)
def _h(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:12], 16)


def candidates_for(kind: str, lib: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    lib = lib or load()
    want = EVENT_CONCEPTS.get(kind, ())
    return sorted((c for c in lib["clips"] if c.get("concept") in want), key=lambda c: c["id"])


def choose(kind: str, plan_id: str, index: int, previous_id: Optional[str] = None, lib: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The clip for the `index`-th effect of a video: seeded by the plan id (same video, same sounds), never the clip just used. None when the library has nothing for the event (then: silence)."""
    c = candidates_for(kind, lib)
    if not c:
        return None
    i = _h(plan_id, kind, index) % len(c)
    if len(c) > 1 and c[i]["id"] == previous_id:
        i = (i + 1) % len(c)
    return c[i]


# ----------------------------------------------------------------------------- rendering
_decoded: Dict[str, np.ndarray] = {}


def decode(path: str, sr: int, ffmpeg: str = "ffmpeg") -> np.ndarray:
    key = f"{path}@{sr}"
    if key not in _decoded:
        r = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, check=True)
        _decoded[key] = np.frombuffer(r.stdout, dtype=np.float32).copy()
    return _decoded[key]


def _duck(n: int, sr: int, loud_any: Optional[np.ndarray], frame_s: float = 0.02) -> np.ndarray:
    """Gain per sample: DUCK_DB where the narration speaks (any speech frame), eased with 30 ms attack and 250 ms release."""
    g = np.ones(n, dtype=np.float32)
    if loud_any is None or loud_any.size == 0:
        return g
    h = int(frame_s * sr)
    target = np.where(loud_any, 10 ** (DUCK_DB / 20), 1.0).astype(np.float32)
    frames = np.repeat(target, h)[:n]
    g[: frames.size] = frames
    a_att, a_rel = np.exp(-1.0 / (0.030 * sr)), np.exp(-1.0 / (0.250 * sr))
    out = np.empty_like(g)
    y = 1.0
    for i in range(n):   # one pass; the track is a few minutes at most and this runs once per video
        x = g[i]
        y = x + (y - x) * (a_att if x < y else a_rel)
        out[i] = y
    return out


def speech_frames(narration: np.ndarray, sr: int, frame_s: float = 0.02) -> np.ndarray:
    """Boolean per 20 ms frame: True where anyone is speaking (above 3 % of the loudest frame)."""
    h = max(1, int(frame_s * sr))
    n = narration.size // h
    if n == 0:
        return np.zeros(0, dtype=bool)
    e = np.sqrt(np.mean(narration[: n * h].astype(np.float64).reshape(n, h) ** 2, axis=1))
    return e > max(1e-4, float(e.max()) * 0.03)


def render_track(placed: Sequence[Dict[str, Any]], duration: float, sr: int, narration: Optional[np.ndarray] = None, narration_sr: int = 24000, ffmpeg: str = "ffmpeg",
                 rel_db: float = REL_DB, speech_db: float = -21.7, lib: Optional[Dict[str, Any]] = None) -> Optional[np.ndarray]:
    """Stereo (n, 2) float32 track of the placed effects, or None when there is nothing to play. Each clip is stored at LIBRARY_LUFS; it is played `rel_db` under the speech level
    (`speech_db`, the engine's level_speech target) and ducked 12 dB where there is narration."""
    lib = lib or load()
    n = int(duration * sr)
    out = np.zeros(n, np.float32)
    gain = 10 ** ((speech_db + 1.2 + rel_db - LIBRARY_LUFS) / 20)   # +1.2: the K-weighted level of speech sits about 1.2 dB above its plain RMS
    any_clip = False
    for p in placed:
        c = lib["by_id"].get(p.get("clip"))
        if not c:
            continue
        s = decode(os.path.join(lib["dir"], c["file"]), sr, ffmpeg)
        i = int(p["t"] * sr)
        if i < 0 or i >= n:
            continue
        j = min(n, i + s.size)
        out[i:j] += s[: j - i] * gain
        any_clip = True
    if not any_clip:
        return None
    if narration is not None and narration.size:
        out *= _duck(n, sr, speech_frames(narration, narration_sr))
    out = np.clip(out, -0.5, 0.5)   # an effect never peaks above -6 dBFS before the mix
    return np.stack([out, out], axis=1)


# ----------------------------------------------------------------------------- the wiring (timeline step writes the block, the audio step builds the track)
def timeline_block(plan: Dict[str, Any], video_id: str) -> Dict[str, Any]:
    """Written into the timeline ONLY when the knob is on (the timeline of a video without the knob is untouched). Everything the audio step needs, as plain data."""
    off = str(plan.get("sound_effects") or "").lower() == "off" or plan.get("effects_off") is True
    return {"v": 1, "plan_id": str(video_id or plan.get("id") or ""), "style": plan.get("visual_style"), "reduced_motion": bool(plan.get("reduced_motion")), "effects_off": bool(off)}


def build_track(timeline: Dict[str, Any], narration: Optional[np.ndarray], duration: float, sr: int, narration_sr: int = 24000, ffmpeg: str = "ffmpeg",
                lib: Optional[Dict[str, Any]] = None) -> Optional[np.ndarray]:
    """The sound-effects track of a video whose timeline carries the `sfx_library` block. None = silence (no effects input at all)."""
    blk = timeline.get("sfx_library") or {}
    policy = sfx_policy(blk.get("style"), bool(blk.get("reduced_motion")), bool(blk.get("effects_off")), duration)
    if not policy["enabled"]:
        return None
    lib = lib or load()
    if not lib["clips"]:
        return None
    loud = loud_frames(narration, narration_sr) if narration is not None and narration.size else None
    secs = {k: max((float(c.get("seconds", 1.0)) for c in candidates_for(k, lib)), default=1.0) for k in EVENT_CONCEPTS}
    placed = place(events_from_timeline(timeline), duration, policy, loud, lambda kind: secs.get(kind, 1.0))
    prev: Optional[str] = None
    final: List[Dict[str, Any]] = []
    for idx, p in enumerate(placed):
        c = choose(p["kind"], blk.get("plan_id") or "", idx, prev, lib)
        if c is None:
            continue
        prev = c["id"]
        final.append({**p, "clip": c["id"]})
    return render_track(final, duration, sr, narration, narration_sr, ffmpeg, policy["rel_db"], lib=lib)
