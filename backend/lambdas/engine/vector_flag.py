"""Natural flags for the layered vector scenes (R274, owner 30 Nov 2026: "the flag looks broken: it's the pole moving, not the cloth").

The catalog builder cuts a flag out of the picture as a SPRITE (finial, a copy of the upper pole, and the cloth) and tagged it `wiggle` +-7 degrees about the top of
the sprite. That moved the finial and the pole copy as one stick over the pole that stayed in the scene (a second, swinging pole), and the sprite was drawn at the
depth of the SKY, not of the tower that holds the pole, so the two drifted apart by up to ten pixels during the slow push-in and pan.

What a flag does here instead (pure numpy and PIL, deterministic, a function of the time only):
  * the sprite is split at the HOIST: pole, finial and the cloth's own hoist edge stay exactly where they are (the same pixels in every frame); the copy of the pole in the
    sprite is dropped when the scene already holds its own pole (otherwise it stays, still);
  * the cloth waves: every column of it moves up and down by a small travelling wave that grows from nothing at the hoist to `AMP` of the cloth length at the fly end,
    slow (about `PERIOD` s, a whole number of cycles over the scene, so the last frame meets the first), vertical shear only: no rotation, no tearing;
  * the sprite is drawn at the depth of the layer that holds the pole, so the flag and its pole move together under parallax;
  * fringe pixels the cut left around the cloth (the colour of the sky, no part of the flag) are removed so they cannot flutter as loose specks.
When the split cannot be made with confidence (no hoist found, no cloth), the flag is FROZEN (drawn still): never a broken one.
"""
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

TAU = 2 * math.pi
PERIOD = 2.8        # seconds per cycle, rounded to a whole number of cycles over the scene
AMP = 0.045         # peak vertical travel of the fly end, as a share of the cloth length
WAVES = 0.85        # wavelengths of the travelling wave along the cloth
STRIP = 3           # px width of one sheared strip of the cloth
INK_MAX = 130       # a pixel whose brightest channel is below this is outline / pole ink
FRINGE_TOL = 50     # sum of |dR|+|dG|+|dB| under which a sprite pixel is "the scene behind it" (cut fringe), not flag
GROUP_GAP = 2       # columns of a pole / hoist stroke may be this far apart and still be one stroke


def cycles(dur: float, period: float = PERIOD) -> int:
    """whole cycles over the scene (at least one): the motion closes on itself"""
    return max(1, int(round(float(dur) / max(period, 1e-3))))


def displacement(u: float, t: float, dur: float, length: float, phase: float = 0.0) -> float:
    """vertical offset in px of the cloth at the share `u` (0 = hoist edge, 1 = fly end) of its length at time t. Exactly 0 at the hoist, periodic over `dur`."""
    u = min(1.0, max(0.0, float(u)))
    if u <= 0.0:
        return 0.0
    x = min(1.0, max(0.0, float(t) / max(float(dur), 1e-6)))
    th = TAU * (cycles(dur) * x + phase - WAVES * u)
    env = u ** 1.25
    return AMP * float(length) * env * 0.85 * (math.sin(th) + 0.28 * math.sin(2.0 * th + 0.9))


def _longest_runs(mask: np.ndarray) -> np.ndarray:
    """longest vertical run of True per column"""
    cur = np.zeros(mask.shape[1], np.int32)
    best = np.zeros(mask.shape[1], np.int32)
    for row in mask:
        cur = np.where(row, cur + 1, 0)
        best = np.maximum(best, cur)
    return best


def _groups(cols: List[int]) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for c in cols:
        if out and c - out[-1][1] <= GROUP_GAP:
            out[-1] = (out[-1][0], c)
        else:
            out.append((c, c))
    return out


@dataclass
class Rig:
    static: Image.Image          # the whole sprite raster without the cloth (finial, hoist edge and, when the scene has no pole of its own, the pole): never changes
    cloth: Image.Image           # the cloth, from the column after the hoist edge, with `pad` empty rows above and below for the wave
    x0: int                      # raster column of the cloth's first column (in the flipped frame when `flip`)
    y0: int                      # raster row of the cloth image's first row
    pad: int
    length: float                # cloth length in px
    flip: bool                   # the cloth flies to the left: the rig was built on the mirrored sprite
    probe: Tuple[int, int, int, int]   # box (x0, y0, x1, y1) in raster px where the scene's own pole stands: its layer gives the flag's depth
    pole_dropped: bool

    def frame(self, t: float, dur: float, phase: float = 0.0) -> Image.Image:
        """the sprite raster at time t: `static` plus the waved cloth"""
        cw, ch = self.cloth.size
        L = max(1.0, self.length)
        mesh = []
        for xl in range(0, cw, STRIP):
            xr = min(cw, xl + STRIP)
            dl = displacement(xl / L, t, dur, L, phase)
            dr = displacement(xr / L, t, dur, L, phase)
            mesh.append(((xl, 0, xr, ch), (xl, -dl, xl, ch - dl, xr, ch - dr, xr, -dr)))
        warped = self.cloth.transform((cw, ch), Image.MESH, mesh, Image.BILINEAR)
        canvas = self.static.copy()
        # the cloth image may stick out of the raster by its padding: clip it
        W, H = canvas.size
        gx0, gy0 = self.x0, self.y0
        sx0, sy0 = max(0, -gx0), max(0, -gy0)
        sx1, sy1 = min(cw, W - gx0), min(ch, H - gy0)
        if sx1 > sx0 and sy1 > sy0:
            canvas.alpha_composite(warped.crop((sx0, sy0, sx1, sy1)), dest=(gx0 + sx0, gy0 + sy0))
        return canvas.transpose(Image.FLIP_LEFT_RIGHT) if self.flip else canvas


def build(sprite: np.ndarray, under: Optional[np.ndarray] = None) -> Optional[Rig]:
    """Split a flag sprite (RGBA uint8, the raster of its layer) into the still part and the cloth. `under` is the RGB picture of the scene WITHOUT any sprite (layers
    composited), used to drop cut fringe and to tell whether the scene has its own pole. Returns None when it cannot be done safely (the caller freezes the flag)."""
    if sprite.ndim != 3 or sprite.shape[2] != 4:
        return None
    a = np.array(sprite, copy=True)
    if under is not None and under.shape[:2] == a.shape[:2]:
        diff = np.abs(a[..., :3].astype(np.int32) - under[..., :3].astype(np.int32)).sum(-1)
        a[..., 3] = np.where((a[..., 3] > 0) & (diff < FRINGE_TOL), 0, a[..., 3])    # cut fringe: the colour of what is behind it
    M = a[..., 3] > 128
    if M.sum() < 60:
        return None
    ys, xs = np.where(M)
    bx0, bx1, by0, by1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    ink = M & (a[..., :3].max(-1) < INK_MAX)
    runs = _longest_runs(ink[by0:by1 + 1, bx0:bx1 + 1])
    if runs.max() < 8:
        return None
    long_cols = [bx0 + int(i) for i in np.where(runs >= max(8, 0.5 * runs.max()))[0]]
    groups = _groups(long_cols)
    left = int(M[:, :groups[0][0]].sum())
    right = int(M[:, groups[0][1] + 1:].sum())
    flip = right < left
    if flip:    # build on the mirrored sprite: the cloth always flies to the right
        a = a[:, ::-1].copy()
        if under is not None:
            under = under[:, ::-1]
        M = a[..., 3] > 128
        ys, xs = np.where(M)
        bx0, bx1, by0, by1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
        ink = M & (a[..., :3].max(-1) < INK_MAX)
        runs = _longest_runs(ink[by0:by1 + 1, bx0:bx1 + 1])
        long_cols = [bx0 + int(i) for i in np.where(runs >= max(8, 0.5 * runs.max()))[0]]
        groups = _groups(long_cols)
    # the first stroke is the pole; the hoist edge of the cloth is the stroke right next to it (a stroke far away is the cloth's fly edge); with one stroke it is both
    width = bx1 - bx0 + 1
    hi = 1 if len(groups) >= 2 and groups[1][0] - groups[0][1] <= max(12, 0.2 * width) else 0
    hoist = groups[hi]
    xh = hoist[1]
    groups = groups[:hi + 1]
    _clean_cloth(a, xh)
    M = a[..., 3] > 128
    cloth_cols = np.where(M[:, xh + 1:].sum(0) >= 2)[0]
    if len(cloth_cols) < 12:
        return None
    length = float(cloth_cols.max() + 1)
    cx1 = xh + 1 + int(cloth_cols.max()) + 1
    cloth_rows = np.where(M[:, xh + 1:cx1].any(1))[0]
    if len(cloth_rows) < 6 or length < 12:
        return None
    # the pole(s): the stroke groups before the hoist edge. The scene's own pole is detected from `under`.
    pole_dropped = False
    probe = (hoist[0], by0, hoist[1] + 1, by1 + 1)
    static = a.copy()
    static[:, xh + 1:, 3] = 0                                   # the cloth moves; everything up to the hoist edge stays
    if len(groups) >= 2:
        pg0, pg1 = groups[0][0], groups[-2][1]
        static[:, :max(0, pg0 - 14), 3] = 0                      # loose specks the cut left to the left of the pole
        pole_runs = runs[pg0 - bx0:pg1 - bx0 + 1]
        cols_ok = np.where(pole_runs >= max(8, 0.5 * runs.max()))[0]
        ypt = by0
        # first row of the pole stroke: where the longest vertical runs of its columns start
        sub = ink[by0:by1 + 1, pg0:pg1 + 1]
        cur = np.zeros(sub.shape[1], np.int32)
        starts = np.full(sub.shape[1], -1, np.int32)
        for r in range(sub.shape[0]):
            cur = np.where(sub[r], cur + 1, 0)
            first = (cur == 8) & (starts < 0)
            starts[first] = r - 7
        valid = starts[cols_ok] if len(cols_ok) else np.array([], np.int32)
        if len(valid) and (valid >= 0).any():
            ypt = by0 + int(valid[valid >= 0].min())
        probe = (pg0 - 6, ypt + 2, pg1 + 7, min(by1 + 1, ypt + 14))
        if under is not None and _scene_has_pole(a, M, under, pg0, pg1, ypt, by1):
            static[ypt:, max(0, pg0 - 1):pg1 + 2, 3] = 0          # the scene already holds this pole: no second one
            pole_dropped = True
    pad = int(math.ceil(AMP * length * 1.4)) + 3
    cy0 = int(cloth_rows.min()) - pad
    cy1 = int(cloth_rows.max()) + 1 + pad
    cloth = np.zeros((cy1 - cy0, cx1 - (xh + 1), 4), np.uint8)
    ry0, ry1 = max(0, cy0), min(a.shape[0], cy1)
    cloth[ry0 - cy0:ry1 - cy0] = a[ry0:ry1, xh + 1:cx1]
    cloth_img = Image.fromarray(cloth, "RGBA")
    if flip:
        px0, py0, px1, py1 = probe
        W = a.shape[1]
        probe = (W - px1, py0, W - px0, py1)
    return Rig(static=Image.fromarray(static, "RGBA"), cloth=cloth_img, x0=xh + 1, y0=cy0, pad=pad, length=length, flip=flip, probe=probe, pole_dropped=pole_dropped)


def _clean_cloth(a: np.ndarray, xh: int) -> None:
    """Remove the loose bits the cut left around the cloth (in place on the alpha of the columns after the hoist): an opening keeps what is thick (the cloth), then the
    cloth's own outline is given back (two steps of dilation, limited to the original shape). What is not within a few pixels of the cloth's body is dropped."""
    al = Image.fromarray(((a[:, xh + 1:, 3] > 128) * 255).astype(np.uint8), "L")
    core = al.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    for _ in range(2):
        core = core.filter(ImageFilter.MaxFilter(3))
    keep = (np.asarray(core) > 0) & (np.asarray(al) > 0)
    if keep.sum() >= 40:
        sub = a[:, xh + 1:, 3]
        sub[~keep] = 0


def _scene_has_pole(a: np.ndarray, M: np.ndarray, under: np.ndarray, pg0: int, pg1: int, ypt: int, by1: int) -> bool:
    """True when most rows of the sprite's pole copy have a pixel of the pole's colour within a few columns in the scene behind (the scene holds its own pole)"""
    rows = list(range(ypt + 2, max(ypt + 3, by1 - 2)))
    if not rows:
        return False
    cols = np.arange(max(0, pg0), pg1 + 1)
    hit = 0
    tested = 0
    for r in rows:
        mine = a[r, cols][M[r, cols]][:, :3].astype(np.int32)
        if len(mine) == 0:
            continue
        tested += 1
        col = np.median(mine, axis=0)
        lo, hi = max(0, pg0 - 8), min(under.shape[1], pg1 + 9)
        d = np.abs(under[r, lo:hi, :3].astype(np.int32) - col).sum(-1)
        hit += int((d < 60).any())
    return tested > 0 and hit / tested >= 0.6


def frozen_probe(sprite: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    """where a flag that is only held still touches the scene: the lowest part of the sprite (the foot of its pole)"""
    ys, xs = np.where(sprite[..., 3] > 128)
    if len(xs) < 20:
        return None
    y1 = int(ys.max())
    h = max(1, y1 - int(ys.min()))
    return (int(xs.min()), y1 - int(0.15 * h), int(xs.max()) + 1, y1 + 8)


def depth_of_pole(layers: List[Dict[str, Any]], rasters: List[Image.Image], probe: Tuple[int, int, int, int]) -> Optional[float]:
    """z of the top-most scene layer (not a sprite, not clouds) that is opaque in the probe box where the scene's own pole stands, or None"""
    x0, y0, x1, y1 = probe
    best: Optional[float] = None
    for lay, ras in zip(layers, rasters):
        if lay.get("sprite") or "drift" in lay or "cloud" in str(lay.get("name", "")):
            continue
        box = ras.crop((max(0, x0), max(0, y0), max(1, x1), max(1, y1))).getchannel("A")
        if np.asarray(box).max(initial=0) > 128:
            best = float(lay.get("z", 0.5))
    return best
