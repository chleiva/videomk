"""R341 / R330: the DYNAMIC motion style (`motion_style = dynamic`). Pure functions of time: no model, no network, no AWS, numpy and Pillow only.

The calm style is today's engine and is never touched by this module (a timeline without `motion_style: dynamic` never imports it: tests/test_calm_golden_r341.py pins that).
What a dynamic video adds, all as a pure function of GLOBAL time `T` (seconds from the start of the whole video; a chunk carries its own offset `t0`, so a frame is the same
whichever chunk renders it):

  BeatGrid          an arithmetic beat grid (exact period, first beat, bar phase) fitted to the music track's beat list (R342), or a fixed 120 BPM grid when there is no music
  camera / punch    a shot lands on the beat 8 percent too close and settles (ease out expo), a pulse on every downbeat, four camera moves (push, pull, drift left, drift right)
  flash             a short white decay on a cut: at most 0.6 alpha, never more than 3 in any second (WCAG 2.3.1), none under reduced motion
  finish            vignette, light contrast and film grain as a last layer; the grain tile is indexed by the GLOBAL frame number so chunks match
  pop captions      one to three words at a time, a spring pop, one accent colour on the key word (dynamic_render.py draws them)
  spring            a damped second-order step response (z 0.45 to 0.55 is 10 to 20 percent overshoot)

Rules held by code and tested without a model (tests/test_dynamic_motion_r341.py): scale stays between 1.0 and 1.35, a photo is shown WHOLE (never cropped by the frame, owner rule
"never crop faces"), flash alpha is at most 0.6 and at most 3 per second, grain depends on the global frame only, captions stay inside the frame's caption box.
"""
import bisect
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

VERSION = "4"               # part of the chunk hash of a dynamic video only; bump when dynamic pixels change (4: R530, dynamic on every scene type)
STYLES = ("calm", "dynamic")
DEFAULT_BPM = 120.0         # the fixed grid used when there is no music (or the track has no beat list)

PUNCH = 0.08                # a shot lands this much too close ...
PUNCH_RE = 0.05             # ... and a re-framing inside a scene a little less
PUNCH_S = 0.35              # ... and settles in this many seconds
PULSE = 0.025               # a downbeat pulse
PULSE_S = 0.22
SCALE_MAX = 1.35            # the largest scale multiplier any shot may reach (photos stay sharp)
MIN_SHOT_S = 1.6            # a scene is re-framed on a downbeat only when the shots are at least this long
FLASH_ALPHA = 0.45          # white on a cut (hard cap FLASH_CAP)
FLASH_CAP = 0.6
FLASH_S = 0.14              # decay time
FLASH_MIN_GAP_S = 0.34      # two flashes are never closer than this: at most 3 in any second (a flash that would be is dropped)
MAX_FLASHES_PER_S = 3
GRAIN_SIGMA = 4.0
VIGNETTE = 0.24
CONTRAST = 1.08
MOVES = ("push", "pull", "drift_l", "drift_r")


# ------------------------------------------------------------------------------------------------ curves
def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out_expo(p: float) -> float:
    p = clamp01(p)
    return 1.0 if p >= 1 else 1.0 - 2.0 ** (-10.0 * p)


def ease_out_cubic(p: float) -> float:
    p = clamp01(p)
    return 1.0 - (1.0 - p) ** 3


def ease_in_out_cubic(p: float) -> float:
    p = clamp01(p)
    return 4 * p ** 3 if p < 0.5 else 1 - ((-2 * p + 2) ** 3) / 2


def spring(t: float, zeta: float = 0.5, freq: float = 2.6) -> float:
    """Damped spring step response, 0 -> 1 with overshoot (zeta 0.5 is about 16 percent). Exactly 1.0 after it has settled (about 1.2 s at the defaults)."""
    if t <= 0:
        return 0.0
    if t > 2.4 / (zeta * 2 * math.pi * freq):   # the envelope is under 1 percent of the step: settled, so every later frame is identical
        return 1.0
    wd = 2 * math.pi * freq * math.sqrt(1 - zeta * zeta)
    return 1.0 - math.exp(-zeta * 2 * math.pi * freq * t) * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta * zeta) * math.sin(wd * t))


# ------------------------------------------------------------------------------------------------ the beat grid
class BeatGrid:
    """beat k is at `first + k * period` for every integer k (negative k before the first beat); beat k is a downbeat when (k - phase) % 4 == 0."""

    def __init__(self, period: float = 60.0 / DEFAULT_BPM, first: float = 0.0, phase: int = 0, src: str = "fixed", rms_ms: float = 0.0):
        self.period = float(period) if 0.2 <= float(period) <= 2.0 else 60.0 / DEFAULT_BPM
        self.first, self.phase, self.src, self.rms_ms = float(first), int(phase) % 4, src, float(rms_ms)

    @property
    def bpm(self) -> float:
        return 60.0 / self.period

    def index(self, T: float) -> int:
        """Index of the last beat at or before T."""
        return int(math.floor((T - self.first) / self.period + 1e-9))

    def time(self, k: int) -> float:
        return self.first + k * self.period

    def since_beat(self, T: float) -> float:
        return T - self.time(self.index(T))

    def is_downbeat(self, k: int) -> bool:
        return (k - self.phase) % 4 == 0

    def since_downbeat(self, T: float) -> float:
        k = self.index(T)
        return T - self.time(k - ((k - self.phase) % 4))

    def nearest(self, T: float) -> float:
        k = int(round((T - self.first) / self.period))
        return self.time(k)

    def downbeats_between(self, a: float, b: float) -> List[float]:
        """Downbeat times in [a, b)."""
        k0 = self.index(a)
        k0 -= (k0 - self.phase) % 4
        out, k = [], k0
        while self.time(k) < b:
            if self.time(k) >= a - 1e-9:
                out.append(self.time(k))
            k += 4
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {"p": round(self.period, 5), "f": round(self.first, 4), "d": self.phase, "src": self.src, **({"rms": round(self.rms_ms, 1)} if self.rms_ms else {})}

    @classmethod
    def from_dict(cls, d: Any) -> "BeatGrid":
        if not isinstance(d, dict):
            return cls()
        try:
            return cls(float(d.get("p", 0.5)), float(d.get("f", 0.0)), int(d.get("d", 0)), str(d.get("src", "fixed")), float(d.get("rms", 0.0)))
        except (TypeError, ValueError):
            return cls()


def fit_grid(beats: Sequence[float], downbeats: Sequence[float] = (), max_beats: int = 96) -> Optional[BeatGrid]:
    """The arithmetic grid that best explains a measured beat list (least squares on beat index, so analysis jitter does not move the cuts); the downbeat list gives the bar phase.
    None when there are too few beats or the list is not steady (RMS error above 45 ms: swing or drift), and the caller uses the fixed grid then."""
    try:
        b = np.asarray(sorted(float(x) for x in beats if isinstance(x, (int, float)) and x >= 0), dtype=np.float64)[:max_beats]
    except (TypeError, ValueError):
        return None
    if b.size < 8:
        return None
    gaps = np.diff(b)
    med = float(np.median(gaps))
    if not 0.2 <= med <= 2.0:
        return None
    # beat indices: a missed beat in the list (a gap of about two periods) must not shift the fit
    idx = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(gaps / med)))]).astype(np.float64)
    slope, icpt = np.polyfit(idx, b, 1)
    resid = b - (icpt + slope * idx)
    rms = float(np.sqrt(np.mean(resid ** 2))) * 1000.0
    if rms > 45.0:
        return None
    first = float(icpt)
    phase = 0
    downs = sorted(float(x) for x in downbeats if isinstance(x, (int, float)))
    if downs:
        phase = int(round((downs[0] - first) / slope)) % 4
    return BeatGrid(float(slope), first, phase, "music", rms)


def grid_of_plan(plan: Dict[str, Any]) -> BeatGrid:
    """The beat grid of a plan: the music's own beat list when the plan carries one (R342 `plan["music"]["grid"]`), else the track's measured tempo and first beat (R530,
    engine/tempo.py) or its catalogue bpm, else (no music) the fixed 120 BPM grid (visual rhythm only)."""
    pm = plan.get("music") if isinstance(plan.get("music"), dict) else {}
    g = pm.get("grid") if isinstance(pm.get("grid"), dict) else {}
    fit = fit_grid(g.get("beats") or [], g.get("downbeats") or []) if g else None
    if fit is None and pm.get("track") and plan.get("music_mode") != "off":   # R530: a track without a beat list: its measured tempo and phase (engine/tempo.py), else its catalogue bpm
        from . import tempo

        got = tempo.grid_for(pm)
        if got is not None:
            fit = BeatGrid(got[0], got[1], got[2], got[3])
    return fit or BeatGrid()


def snap_boundaries(scenes: List[Dict[str, Any]], grid: BeatGrid) -> int:
    """Moves every cut between two SILENT scenes (a montage with no narration) onto the nearest beat, at most half a beat, without changing the video's length: the scene before gets
    shorter or longer by the move and the scene after the opposite, and the boundary after it stays where it was. A cut next to a narrated scene is never moved (the words keep their
    times). Returns how many cuts moved."""
    moved = 0
    ideal_start = [float(s["start"]) for s in scenes]
    ideal_end = [float(s["start"]) + float(s["duration"]) for s in scenes]
    for i in range(1, len(scenes)):
        a, b = scenes[i - 1], scenes[i]
        if not (a.get("silent") and b.get("silent")) or a.get("words") or b.get("words"):
            continue
        snapped = grid.nearest(ideal_start[i])
        if abs(snapped - ideal_start[i]) > grid.period / 2 + 1e-9:
            continue
        if snapped - float(a["start"]) < 1.0 or ideal_end[i] - snapped < 1.0:
            continue
        a["duration"] = round(snapped - float(a["start"]), 4)
        b["start"] = round(snapped, 4)
        b["duration"] = round(ideal_end[i] - snapped, 4)
        moved += 1
    return moved


# ------------------------------------------------------------------------------------------------ shots and camera
def plan_shots(T0: float, dur: float, n_items: int, grid: BeatGrid) -> List[Tuple[int, float, float]]:
    """The shots of one scene as (item index, start, end) in GLOBAL seconds. Several items (a gallery) are cut on the beat nearest to equal shares, each at least half a second; ONE item is
    re-framed on the downbeats that leave shots of at least MIN_SHOT_S (a new camera move each time, still the whole picture)."""
    T1 = T0 + dur
    if n_items >= 2:
        n = max(1, min(n_items, int(dur / 0.5)))
        cuts = [T0]
        for j in range(1, n):
            c = grid.nearest(T0 + dur * j / n)
            if c - cuts[-1] >= 0.5 and T1 - c >= 0.5:
                cuts.append(c)
        cuts.append(T1)
        return [(min(j, n_items - 1), cuts[j], cuts[j + 1]) for j in range(len(cuts) - 1)]
    bounds = [T0]
    for d in grid.downbeats_between(T0 + MIN_SHOT_S, T1 - MIN_SHOT_S + 1e-9):
        if d - bounds[-1] >= MIN_SHOT_S and T1 - d >= MIN_SHOT_S * 0.6:
            bounds.append(d)
    bounds.append(T1)
    return [(0, bounds[j], bounds[j + 1]) for j in range(len(bounds) - 1)]


def shot_at(shots: Sequence[Tuple[int, float, float]], T: float) -> Tuple[int, int, float, float]:
    """(shot number, item, start, end) of the shot holding time T (the first before them all, the last after)."""
    ends = [s[1] for s in shots]
    j = max(0, min(len(shots) - 1, bisect.bisect_right(ends, T) - 1))
    return j, shots[j][0], shots[j][1], shots[j][2]


def move_for(scene_no: int, shot_no: int) -> str:
    return MOVES[(scene_no + shot_no) % len(MOVES)]


def ramp(p: float) -> float:
    """The speed ramp (a velocity edit) as a time remap of a shot: slow crawl (0.25x) for the first 55 percent, then a fast eased push that arrives exactly at the end. u(0) = 0, u(1) = 1,
    u never goes down, so the shot lasts exactly as long as planned (D1 test)."""
    p = clamp01(p)
    return 0.2 * (p / 0.55) if p < 0.55 else 0.2 + 0.8 * ease_in_out_cubic((p - 0.55) / 0.45)


def ramp_shot(scene_no: int, shot_no: int, length_s: float) -> bool:
    """Which shots of a scene are speed ramps: every third, and only when the shot is long enough (1.2 s) for the slow part to read."""
    return (scene_no + shot_no) % 3 == 2 and length_s >= 1.2


def camera(move: str, p: float, ramped: bool = False) -> Tuple[float, float, float, float]:
    """(scale multiplier, dx, dy as fractions of the frame width, roll in degrees) of a camera move at progress p of its shot (before punch and pulse): small, eased, never still.
    `ramped`: the progress goes through the speed ramp, and the move is the push whatever the move was (a ramp is a push on a beat)."""
    if ramped:
        u = ramp(p)
        return 1.0 + 0.16 * u, 0.012 * u, 0.0, -1.6 * u
    e = ease_in_out_cubic(p)
    if move == "push":
        return 1.0 + 0.07 * e, 0.0, 0.0, 0.0
    if move == "pull":
        return 1.07 - 0.07 * e, 0.0, 0.0, 0.0
    sign = 1.0 if move == "drift_l" else -1.0
    return 1.03, sign * 0.022 * (1 - 2 * e), 0.004 * (1 - 2 * e), sign * 1.1 * (1 - 2 * e)


def punch(since_cut: float, first: bool) -> float:
    """The landing: 1 + PUNCH at the cut, settling to 1.0 (ease out expo) in PUNCH_S."""
    return 1.0 + (PUNCH if first else PUNCH_RE) * (1.0 - ease_out_expo(since_cut / PUNCH_S))


def pulse(grid: BeatGrid, T: float, shot_start: float) -> float:
    """A downbeat pulse (scale), not on the first 0.1 s of a shot (the punch is landing then)."""
    k = grid.index(T)
    if not grid.is_downbeat(k):                  # the pulse only runs inside the first beat of a bar
        return 1.0
    tb = grid.time(k)
    if tb < shot_start + 0.1:
        return 1.0
    return 1.0 + PULSE * (1.0 - ease_out_cubic((T - tb) / PULSE_S))


def shot_scale(move: str, T: float, start: float, end: float, first: bool, grid: BeatGrid, ramped: bool = False) -> Tuple[float, float, float, float]:
    """(scale multiplier clamped to [1, SCALE_MAX], dx, dy, roll) of a shot at global time T: camera move x punch settle x downbeat pulse."""
    p = clamp01((T - start) / max(1e-6, end - start))
    s, dx, dy, rot = camera(move, p, ramped)
    s *= punch(T - start, first) * pulse(grid, T, start)
    return max(1.0, min(SCALE_MAX, s)), dx, dy, rot


# ------------------------------------------------------------------------------------------------ layouts (D2): sticker stack, photo grid
CORNER_W, CORNER_H = 0.40, 0.14       # the four corners where a watermark can sit (largest mark + margin), as shares of the short side: no sticker, label or card enters them
LAYOUTS = ("seq", "stack", "grid")
TILTS = (-7.0, 5.0, -4.0, 6.0)


def layout_for(scene_id: Any, n: int) -> str:
    """How a picture scene with `n` pictures is laid out: `seq` (one after the other, cut on the beat: D0), `stack` (2 to 4 white-outlined tilted stickers landing one per beat) or `grid`
    (2x2 tiles popping one per beat, exactly four pictures). One picture or five and more are always `seq`. A pure function of the scene id."""
    import zlib

    if n < 2 or n > 4:
        return "seq"
    v = zlib.crc32(("l|%s" % scene_id).encode()) % 3
    if v == 0:
        return "seq"
    return "grid" if (v == 2 and n == 4) else "stack"


def corner_zones(W: int, H: int) -> List[Tuple[float, float, float, float]]:
    short = float(min(W, H))
    w, h = CORNER_W * short, CORNER_H * short
    return [(0.0, 0.0, w, h), (W - w, 0.0, float(W), h), (0.0, H - h, w, float(H)), (W - w, H - h, float(W), float(H))]


def sticker_area(box: Tuple[float, float, float, float], W: int, H: int) -> Tuple[float, float, float, float]:
    """The part of the content box stickers use: the box, with its top pushed below the top corners' zone (a mark can sit there) and its edges 3 percent in."""
    x0, y0, x1, y1 = box
    short = float(min(W, H))
    iy = max(y0, CORNER_H * short + 0.01 * short)
    ix = 0.03 * (x1 - x0)
    return x0 + ix, iy, x1 - ix, y1 - 0.01 * (y1 - y0)


def sticker_slots(n: int, area: Tuple[float, float, float, float]) -> List[Dict[str, float]]:
    """Centre, largest width and height and tilt (degrees) of each of `n` stickers (2 to 4) in `area`. A tall area stacks them top to bottom in a zig-zag with overlap; a wide one lays
    them left to right with alternating heights. Every slot, tilted and at the spring's overshoot, is clamped inside the area by `fit_in`."""
    x0, y0, x1, y1 = area
    bw, bh = x1 - x0, y1 - y0
    out: List[Dict[str, float]] = []
    tall = bh >= bw * 0.9
    for k in range(n):
        if tall:
            cy = y0 + (k + 0.5) / n * bh
            cx = x0 + bw * (0.5 + (0.12 if k % 2 == 0 else -0.12))
            out.append({"cx": cx, "cy": cy, "mw": bw * 0.66, "mh": bh / n * 1.45, "rot": TILTS[k % 4]})
        else:
            cx = x0 + (k + 0.5) / n * bw
            cy = y0 + bh * (0.5 + (0.07 if k % 2 == 0 else -0.07))
            out.append({"cx": cx, "cy": cy, "mw": bw / n * 1.35, "mh": bh * 0.8, "rot": TILTS[k % 4]})
    return out


def grid_slots(area: Tuple[float, float, float, float]) -> List[Dict[str, float]]:
    """2x2 cells (no tilt) of `area` with a 3 percent gap."""
    x0, y0, x1, y1 = area
    gx, gy = 0.03 * (x1 - x0), 0.03 * (y1 - y0)
    cw, ch = (x1 - x0 - gx) / 2, (y1 - y0 - gy) / 2
    return [{"cx": x0 + cw / 2 + (k % 2) * (cw + gx), "cy": y0 + ch / 2 + (k // 2) * (ch + gy), "mw": cw, "mh": ch, "rot": 0.0} for k in range(4)]


def fit_in(w: float, h: float, cx: float, cy: float, rot: float, area: Tuple[float, float, float, float]) -> Tuple[float, float, float, float, float]:
    """(width, height, centre x, centre y, factor) of a w x h sticker rolled by `rot` degrees, shrunk by the factor (never grown) and moved just enough that its whole rotated box is inside `area`."""
    x0, y0, x1, y1 = area
    th = math.radians(abs(rot))
    bw, bh = w * math.cos(th) + h * math.sin(th), w * math.sin(th) + h * math.cos(th)
    f = min(1.0, (x1 - x0) / bw, (y1 - y0) / bh)
    bw, bh = bw * f, bh * f
    cx = min(max(cx, x0 + bw / 2), x1 - bw / 2)
    cy = min(max(cy, y0 + bh / 2), y1 - bh / 2)
    return w * f, h * f, cx, cy, f


# ------------------------------------------------------------------------------------------------ transitions (D1)
TRANSITION_S = 0.22          # a transition runs for this long AFTER the cut, in the incoming scene's chunk (the outgoing scene is the chunk's lead scene, so no chunk edge ever splits one)
MIN_TRANSITION_SCENE_S = 1.0
GLITCH_BUCKET_S = 10.0       # at most one glitch per ten seconds
TRANSITIONS = ("cut", "whip", "zoom", "glitch")
_MIX = (("cut", 40), ("whip", 25), ("zoom", 25), ("glitch", 10))


def transition_for(scene_id: Any, T0: float, prev_dur: float, dur: float) -> str:
    """The transition INTO a scene, a pure function of its id and place: `cut` (hard cut and flash), `whip`, `zoom` (zoom-through) or `glitch` (RGB split). A scene shorter than a second or
    after one shorter than a second only cuts; a glitch is allowed only for the first cut of each ten-second bucket and after a scene of at least 2.8 s (strobing limit)."""
    import zlib

    if dur < MIN_TRANSITION_SCENE_S or prev_dur < MIN_TRANSITION_SCENE_S:
        return "cut"
    v = zlib.crc32(("t|%s" % scene_id).encode()) % 100
    acc, kind = 0, "cut"
    for k, w in _MIX:
        acc += w
        if v < acc:
            kind = k
            break
    if kind == "glitch" and not (prev_dur >= 2.8 and int(T0 // GLITCH_BUCKET_S) > int((T0 - prev_dur) // GLITCH_BUCKET_S)):
        return "cut"
    return kind


def transition_flash(kind: str, lt: float, dur: float, prev_dur: float) -> float:
    """The flash alpha of the first TRANSITION_S of a scene: cut and glitch the normal decay at the cut, zoom a peak in the middle of the zoom-through, whip none."""
    if dur < FLASH_MIN_GAP_S or prev_dur < FLASH_MIN_GAP_S or lt < 0:
        return 0.0
    if kind == "whip":
        return 0.0
    if kind == "zoom":
        p = clamp01(lt / TRANSITION_S)
        return min(FLASH_CAP, 0.35) * (1.0 - abs(2 * p - 1)) ** 2 if p < 1 else 0.0
    return flash_alpha(lt)


# ------------------------------------------------------------------------------------------------ flash
def flash_alpha(since_cut: float, strength: float = FLASH_ALPHA) -> float:
    """White overlay alpha `since_cut` seconds after a cut: `strength` at the cut, a squared decay to zero in FLASH_S. Never above FLASH_CAP."""
    if since_cut < 0 or since_cut >= FLASH_S:
        return 0.0
    return min(FLASH_CAP, strength) * (1.0 - since_cut / FLASH_S) ** 2


def flash_allowed(prev_cut_gap: Optional[float], reduced_motion: bool = False) -> bool:
    """A cut flashes only when the previous cut was at least FLASH_MIN_GAP_S before it (so at most 3 flashes in any second, WCAG 2.3.1), and never under reduced motion."""
    return (not reduced_motion) and (prev_cut_gap is None or prev_cut_gap >= FLASH_MIN_GAP_S)


# ------------------------------------------------------------------------------------------------ the final layer (grain, vignette, grade)
_FINISH: Dict[Tuple[int, int], Dict[str, Any]] = {}
GRAIN_TILES = 3


def _finish_layers(W: int, H: int) -> Dict[str, Any]:
    from PIL import Image

    key = (W, H)
    got = _FINISH.get(key)
    if got is None:
        if len(_FINISH) > 3:
            _FINISH.clear()
        rng = np.random.default_rng(341)
        rgb = lambda a: Image.merge("RGB", [Image.fromarray(a)] * 3)   # noqa: E731
        grain = [rgb(np.clip(np.rint(rng.normal(128, GRAIN_SIGMA, (H, W))), 0, 255).astype(np.uint8)) for _ in range(GRAIN_TILES)]   # 128 = no change: added with an offset of -128
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        vig = rgb(np.clip((1.0 - VIGNETTE * np.clip(r - 0.55, 0, 1) ** 1.6) * 255.0, 0, 255).astype(np.uint8))
        lut = [int(min(255, max(0, (0.5 + (i / 255.0 - 0.5) * CONTRAST) * 255))) for i in range(256)] * 3
        got = {"grain": grain, "vig": vig, "lut": lut}
        _FINISH[key] = got
    return got


def grain_index(T: float, fps: int) -> int:
    """Which cycled grain tile frame T uses: the GLOBAL frame number mod 3, so two chunks that both render this frame agree."""
    return int(round(T * fps)) % GRAIN_TILES


def finish(img, T: float, fps: int, flash: float = 0.0):
    """Vignette, light contrast and film grain over a PIL RGB image (output size, PIL's C loops: about 6 ms at 1080x1920); `flash` is a white overlay alpha. Returns a new PIL image."""
    from PIL import ImageChops

    W, H = img.size
    L = _finish_layers(W, H)
    a = ImageChops.multiply(img, L["vig"]).point(L["lut"])
    a = ImageChops.add(a, L["grain"][grain_index(T, fps)], 1, -128)
    if flash > 0:
        f = min(FLASH_CAP, flash)
        a = a.point([int(round(v + (255 - v) * f)) for v in range(256)] * 3)
    return a


# ------------------------------------------------------------------------------------------------ settings
def norm_style(v: Any) -> str:
    """`calm` | `dynamic`; anything else is calm."""
    return "dynamic" if isinstance(v, str) and v.strip().lower() == "dynamic" else "calm"
