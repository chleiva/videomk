"""R530 (dynamic motion v2): the dynamic treatment of the scenes the calm engine draws (text, lists, charts, diagrams, maps, timelines, boards ...). Before this, the dynamic style
drew all of them exactly as calm, so a text- or chart-heavy video looked the same in both styles (R526).

What a scene of each family gets (engine/dynamic_scope.py names the families):
  * camera (type, list, data): a punch-in on the cut (3.5 percent too close, settling in 0.35 s), a slow push over the scene (2.5 percent), a pulse on every downbeat of the music's
    grid (1.2 percent) and a subtle drift (0.4 percent of the width). The scale is held under the frame's own safe margin, so no content inside the content box ever leaves the frame
    (`safe_scale`); the layout itself is never changed. Never under reduced motion (the dynamic renderer is not built then).
  * reveals (list, and type scenes that are not kinetic): every element the scene reveals at one of its cues (the same cue times the calm scene uses) springs in from its centre
    (scale 0 -> 1.2 -> 1, a tilt of 4 degrees that settles) and the newest one is lit by an accent outline until the next one comes. The element is found by comparing the calm
    frame just before the cue with the frame a moment after (a pure function of the scene: cached, the same in every chunk); a cue whose change is too large (a whole-frame change)
    or too small is skipped.
  * reveals (data): the same element gets an accent flash around it (outline, at most 0.6 alpha, decaying in 0.5 s), no pop, so a chart that grows keeps growing.
  * board (cartoon presenter, whiteboard, sketchboard): the calm drawing untouched; the renderer still gives the cut its transition, the finish layer and pop captions.
Every frame is a function of (scene, local time, the beat grid): chunks match. The calm engine and its pins are not touched.
"""
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import dynamic_kit as K
from . import dynamic_scope as F

PUNCH_W = 0.035          # the punch on the cut into a wrapped scene
PUSH_W = 0.025           # the slow push over the whole scene
PULSE_W = 0.012          # a downbeat pulse
DRIFT_W = 0.004          # drift amplitude, share of the width
POP_HOLD_S = 0.55        # an element springs over this long (shorter when the next cue comes sooner)
GLOW_ALPHA = 0.6         # the accent flash around a revealed element: peak alpha (photosensitivity cap K.FLASH_CAP)
GLOW_S = 0.5
GLOW_MIN_H = 0.035     # an element shorter than this share of the frame height gets no accent flash
CUE_MIN_GAP_S = K.FLASH_MIN_GAP_S   # two reveal effects are never closer than this: at most 3 a second
CUE_MIN_LT = 0.4         # no reveal effect in the first 0.4 s of a scene (the cut has its own flash and punch)
DIFF_THRESHOLD = 34      # a pixel belongs to the revealed element when a channel changed by more than this (out of 255)
MAX_AREA = 0.4           # a change larger than this share of the frame is not an element (a whole-frame change): skipped
MIN_AREA = 0.0015
TILT_DEG = 4.0
_CACHE: Dict[Any, Any] = {}


def _put(key, val):
    if len(_CACHE) > 48:
        _CACHE.clear()
    _CACHE[key] = val
    return val


# ------------------------------------------------------------------------------------------------ camera
def safe_scale(frame, captions: bool) -> float:
    """The largest scale about the frame centre that keeps the whole content box (design units) inside the frame, with the drift's room taken off."""
    x0, y0, x1, y1 = frame.box(captions)
    cx, cy = frame.W / 2.0, frame.H / 2.0
    lim = []
    for edge, c, inner in ((0.0, cx, x0), (float(frame.W), cx, x1), (0.0, cy, y0), (float(frame.H), cy, y1)):
        d_in, d_edge = abs(c - inner), abs(c - edge)
        if d_in > 1e-6:
            lim.append((d_edge - DRIFT_W * frame.W) / d_in)
    return max(1.0, min(lim + [1.0 + PUNCH_W + PUSH_W + PULSE_W + 2.2 * DRIFT_W]))


def camera_params(sc: Dict[str, Any], lt: float, T0: float, grid: K.BeatGrid, s_safe: float) -> Tuple[float, float, float]:
    """(scale, dx, dy as shares of the width) of the wrapped-scene camera at local time lt."""
    dur = max(0.3, float(sc["duration"]))
    s = 1.0 + 2.2 * DRIFT_W                                             # the drift never shows an edge
    s *= 1.0 + PUSH_W * K.ease_in_out_cubic(lt / dur)
    s *= 1.0 + PUNCH_W * (1.0 - K.ease_out_expo(lt / K.PUNCH_S))
    T = T0 + lt
    k = grid.index(T)
    if grid.is_downbeat(k) and grid.time(k) >= T0 + 0.1:
        s *= 1.0 + PULSE_W * (1.0 - K.ease_out_cubic((T - grid.time(k)) / K.PULSE_S))
    ph = (hash_of(sc) % 97) / 97.0
    dx = DRIFT_W * math.sin(2 * math.pi * (lt / 7.0 + ph))
    dy = 0.6 * DRIFT_W * math.cos(2 * math.pi * (lt / 9.0 + ph))
    if s_safe < 1.0 + 2.2 * DRIFT_W:                                    # a frame with no room: no drift, no scale
        return 1.0, 0.0, 0.0
    return min(s, s_safe), dx, dy


def hash_of(sc: Dict[str, Any]) -> int:
    import zlib

    return zlib.crc32(("cam|%s" % sc.get("id", "")).encode())


def apply_camera(img: Image.Image, s: float, dx: float, dy: float) -> Image.Image:
    if abs(s - 1.0) < 1e-6 and dx == 0 and dy == 0:
        return img
    W, H = img.size
    a = 1.0 / s
    x0, y0 = W / 2.0 - (W / 2.0 + dx * W) * a, H / 2.0 - (H / 2.0 + dy * W) * a   # a scale and a shift only (no roll): a separable resize of the visible box, 4x cheaper than an affine
    return img.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + W * a, y0 + H * a))


# ------------------------------------------------------------------------------------------------ reveals
def usable_cues(cues: List[float], dur: float) -> List[float]:
    """The cue times that get a reveal effect: inside (CUE_MIN_LT, dur - 0.3), at least CUE_MIN_GAP_S apart."""
    out: List[float] = []
    for c in sorted(float(x) for x in cues if isinstance(x, (int, float))):
        if c < CUE_MIN_LT or c > dur - 0.3:
            continue
        if out and c - out[-1] < CUE_MIN_GAP_S:
            continue
        out.append(c)
    return out


def element_mask(before: Image.Image, after: Image.Image) -> Optional[Tuple[Tuple[int, int, int, int], Image.Image]]:
    """(bbox in pixels, soft L mask of that bbox) of what changed between two frames, or None when the change is not one element (too large or too small)."""
    W, H = before.size
    k = 4
    a = np.asarray(before.reduce(k), dtype=np.int16)
    b = np.asarray(after.reduce(k), dtype=np.int16)
    m = (np.abs(a - b).max(axis=2) > DIFF_THRESHOLD).astype(np.uint8) * 255
    small = np.asarray(Image.fromarray(m, "L").filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(5))) > 0
    if not small.any():
        return None
    # the element: the band of rows with the most change (a heading's underline still growing above the first item is another band), then inside it the run of columns with the
    # most change (cards side by side)
    ys = _largest_run(small.sum(axis=1), max(2, int(0.012 * small.shape[0])))
    band = small[ys[0]:ys[1]]
    xs = _largest_run(band.sum(axis=0), max(2, int(0.05 * small.shape[1])))
    x0, y0, x1, y1 = xs[0] * k, ys[0] * k, min(W, xs[1] * k), min(H, ys[1] * k)
    area = (x1 - x0) * (y1 - y0) / float(W * H)
    if area > MAX_AREA or area < MIN_AREA:
        return None
    pad = max(4, int(0.01 * W))
    x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    w, h = x1 - x0, y1 - y0                                            # the whole rectangle moves (never a cut-out of changed pixels: letters would lose their strokes), feathered edges
    f = max(2, int(0.006 * W))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([f, f, w - 1 - f, h - 1 - f], max(3, f * 2), fill=255)
    return (x0, y0, x1, y1), mask.filter(ImageFilter.GaussianBlur(f * 0.6))


def _largest_run(profile: np.ndarray, gap: int) -> Tuple[int, int]:
    """[start, end) of the run of non-zero entries (runs closer than `gap` joined) with the largest sum."""
    nz = np.nonzero(profile)[0]
    if nz.size == 0:
        return 0, len(profile)
    runs, a, b = [], int(nz[0]), int(nz[0])
    for i in nz[1:]:
        if i - b > gap:
            runs.append((a, b + 1))
            a = int(i)
        b = int(i)
    runs.append((a, b + 1))
    return max(runs, key=lambda r: float(profile[r[0]:r[1]].sum()))


class SceneFx:
    """The wrapped-scene treatments of one DynRender (engine/dynamic_render.py)."""

    def __init__(self, dr):
        self.dr = dr
        self.r = dr.r
        self.s_safe = safe_scale(self.r.frame, self.r.ctx.captions)
        self._quiet: Dict[int, Dict[str, Any]] = {}

    # ----- the calm drawing without its captions (the dynamic renderer draws pop captions over every scene)
    def quiet(self, sc: Dict[str, Any]) -> Dict[str, Any]:
        if not sc.get("words") and not sc.get("translation"):
            return sc
        got = self._quiet.get(id(sc))
        if got is None or got["_src"] is not sc:
            got = {k: v for k, v in sc.items() if k not in ("words", "translation")}
            got["_src"] = sc
            self._quiet[id(sc)] = got
        return got

    def calm_image(self, sc: Dict[str, Any], lt: float) -> Image.Image:
        r = self.r
        img = r._draw_spec(self.quiet(sc), lt)
        if img.size != (r.out_w, r.out_h):
            img = img.resize((r.out_w, r.out_h), Image.BILINEAR if r.draft else Image.LANCZOS)
        return img

    # ----- the cues and what each reveals
    def cues(self, sc: Dict[str, Any]) -> List[float]:
        from .scenes import SCENES

        key = ("cues", sc.get("id"), sc.get("type"), float(sc["duration"]))
        got = _CACHE.get(key)
        if got is None:
            ent = SCENES.get(sc.get("type"))
            try:
                raw = ent[1](sc.get("props") or {}, float(sc["duration"])) if ent else []
            except Exception:   # noqa: BLE001 - a scene whose cues cannot be read just gets no reveal effect
                raw = []
            got = _put(key, usable_cues(list(raw or []), float(sc["duration"])))
        return got

    def element(self, sc: Dict[str, Any], c: float, hold: float) -> Optional[Dict[str, Any]]:
        """What the cue at c reveals: {"bbox", "mask", "before", "after"} (crops at the output size), cached per scene and cue."""
        r = self.r
        key = ("el", sc.get("id"), sc.get("type"), round(c, 4), round(hold, 4), r.out_w, r.out_h)
        if key in _CACHE:
            return _CACHE[key]
        before = self.calm_image(sc, c - 0.04)
        after = self.calm_image(sc, c + hold)
        got = element_mask(before, after)
        val = None
        if got is not None:
            bb, mask = got
            val = {"bbox": bb, "mask": mask, "before": before.crop(bb), "after": after.crop(bb)}
        return _put(key, val)

    def windows(self, sc: Dict[str, Any]) -> List[Tuple[float, float, float]]:
        """(cue, hold, end of its lit period) for every usable cue."""
        cs = self.cues(sc)
        dur = float(sc["duration"])
        out = []
        for i, c in enumerate(cs):
            nxt = cs[i + 1] if i + 1 < len(cs) else dur
            hold = max(0.12, min(POP_HOLD_S, nxt - c - 0.06, dur - c - 0.05))
            out.append((c, hold, nxt))
        return out

    def pop_reveals(self, img: Image.Image, sc: Dict[str, Any], lt: float, lit: bool = True) -> Image.Image:
        """Each element springs in at its cue (scale and tilt from its centre); the newest one is lit by an accent outline until the next cue. In place on a copy."""
        wins = self.windows(sc)
        if not wins:
            return img
        out = img
        acc = tuple(self.r.theme.accent[:3])
        for i, (c, hold, nxt) in enumerate(wins):
            if lt < c or lt >= nxt + 0.15:
                continue
            el = self.element(sc, c, hold)
            if el is None:
                continue
            if out is img:
                out = img.copy()
            x0, y0, x1, y1 = el["bbox"]
            since = lt - c
            if since < hold:
                out.paste(el["before"], (x0, y0))                       # the calm half-reveal is hidden ...
                s = max(0.0, K.spring(since, 0.42, 3.2))
                tail = K.clamp01((since / hold - 0.7) / 0.3)            # ... the spring is brought to exactly 1 by the hand-over, where the calm frame equals `after`
                s = s + (1.0 - s) * tail * tail * (3 - 2 * tail)
                if s > 0.02:
                    item = el["after"].convert("RGBA")
                    item.putalpha(el["mask"])
                    w, h = max(1, int(round(item.width * s))), max(1, int(round(item.height * s)))
                    item = item.resize((w, h), Image.BILINEAR)
                    rot = (TILT_DEG if i % 2 == 0 else -TILT_DEG) * (1.0 - K.ease_out_cubic(since / 0.3)) * (1.0 - tail)
                    if abs(rot) > 0.05:
                        item = item.rotate(rot, Image.BILINEAR, expand=True)
                    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                    out.paste(item, (int(round(cx - item.width / 2)), int(round(cy - item.height / 2))), item)
            if lit:
                a = K.clamp01(since / 0.15) * (1.0 - K.clamp01((lt - nxt) / 0.15))
                if a > 0.01:
                    self.outline(out, el["bbox"], acc, 0.75 * a)
        return out

    def glow_reveals(self, img: Image.Image, sc: Dict[str, Any], lt: float) -> Image.Image:
        """An accent flash around each element as it is revealed: up in 0.08 s, gone in GLOW_S. Peak alpha GLOW_ALPHA (at most K.FLASH_CAP)."""
        out = img
        acc = tuple(self.r.theme.accent[:3])
        for c, hold, nxt in self.windows(sc):
            since = lt - c
            if since < 0 or since > GLOW_S + 0.08:
                continue
            a = glow_alpha(since)
            if a <= 0.01:
                continue
            el = self.element(sc, c, hold)
            if el is None or el["bbox"][3] - el["bbox"][1] < GLOW_MIN_H * img.height:   # a sliver (a word of a caption line, a tick label) gets no box
                continue
            if out is img:
                out = img.copy()
            self.outline(out, el["bbox"], acc, a, grow=1.0 - K.ease_out_cubic(since / 0.3))
        return out

    @staticmethod
    def outline(img: Image.Image, bb, col, alpha: float, grow: float = 0.0) -> None:
        W, H = img.size
        x0, y0, x1, y1 = bb
        g = int(round(0.012 * W * grow))
        wd = max(2, int(round(0.004 * W)))
        rad = max(6, int(0.02 * W))
        d = ImageDraw.Draw(img, "RGBA")
        d.rounded_rectangle([max(1, x0 - g), max(1, y0 - g), min(W - 2, x1 + g), min(H - 2, y1 + g)], rad, outline=col + (int(255 * min(K.FLASH_CAP, alpha)),), width=wd)

    # ----- the frame of a wrapped scene (before the finish layer, the flash and the captions)
    def draw(self, sc: Dict[str, Any], fam: str, lt: float, T0: float) -> Image.Image:
        r = self.r
        if fam == F.BOARD:                                              # drawn content intact: no camera, no pop
            return self.calm_image(sc, lt)
        from . import dynamic_type

        if fam == F.TYPE and dynamic_type.eligible(sc, r.frame, r.bg_anim):
            img = dynamic_type.render(r, sc, lt, self.dr.grid.period)
        else:
            img = self.calm_image(sc, lt)
            if sc.get("type") in F.ITEM_TYPES:                         # discrete items: each springs in, the newest lit
                img = self.pop_reveals(img, sc, lt)
            elif fam == F.DATA:                                         # charts, maps, diagrams: an accent flash around what is revealed
                img = self.glow_reveals(img, sc, lt)
            # running text (definition, kinetic text, headline, counter, a text scene with a backdrop): the camera only; its words reveal part by part, and a box
            # around half a line reads as a glitch (seen on the R516 news timeline)
        s, dx, dy = camera_params(sc, lt, T0, self.dr.grid, self.s_safe)
        return apply_camera(img, s, dx, dy)


def glow_alpha(since: float) -> float:
    if since < 0:
        return 0.0
    if since < 0.08:
        return GLOW_ALPHA * since / 0.08
    return GLOW_ALPHA * max(0.0, 1.0 - (since - 0.08) / GLOW_S) ** 2


def reveal_onsets(fx: "SceneFx", sc: Dict[str, Any], T0: float) -> List[float]:
    """Global times at which a reveal effect starts (for the photosensitivity count)."""
    return [T0 + c for c, _h, _n in fx.windows(sc)]
