"""The board and its renderer (engine copy of scripts/whiteboard_proto/board.py, without SciPy and without the encoder): a frame is a PURE FUNCTION OF TIME (so a video can be rendered in chunks, in any order, on any machine).

The board is bigger than the screen and is held as a few arrays at `scale` raster pixels per board unit:
  ink  : colour, coverage and, per pixel, the TIME the pen uncovers it (seconds; inf = never)
  fill : the same for the colour that arrives after the outline
A frame at time t shows ink where time <= t, through a camera window (x0, y0, width in board units), reduced to the output size. Nothing is accumulated between frames.
Board units are 1/3840 of the board's width, whatever the output resolution: 1080p and 4K are the same vectors rasterised at a different `scale`.
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import core

INK = (26, 26, 30)
BLUE = (33, 118, 199)
RED = (222, 74, 52)
ORANGE = (240, 150, 30)
GREEN = (52, 150, 80)
FILL_YELLOW = (255, 216, 77)
FILL_BLUE = (158, 208, 245)
FILL_GREEN = (150, 212, 130)
FILL_BROWN = (214, 178, 140)
FILL_GREY = (226, 230, 236)
PAPER = (251, 249, 244)
SOFT = 0.035      # seconds over which the growing end of a line fades in (anti-aliases the reveal in time)


def ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


class Board:
    def __init__(self, W: int = 3840, H: int = 2160, scale: float = 1.0, seed: int = 7, paper: Tuple[int, int, int] = PAPER, origin: Tuple[float, float] = (0.0, 0.0), look: str = "paper"):
        """`origin`: where board unit (0, 0) sits inside the W x H sheet (a paper margin around the content, so a view may extend past the content's edge)."""
        self.W, self.H, self.s = W, H, scale
        self.look = look if look in ("night", "neon") else "paper"      # R325: night and neon change the sheet's colours and (neon) add a bloom on the finished frame; paper is exactly what it always was
        self.ox, self.oy = origin
        self.RW, self.RH = int(round(W * scale)), int(round(H * scale))
        self.ink_rgb = np.zeros((self.RH, self.RW, 3), np.uint8)
        self.ink_a = np.zeros((self.RH, self.RW), np.uint8)
        self.ink_t = np.full((self.RH, self.RW), np.inf, np.float32)
        self.fill_rgb = np.zeros((self.RH, self.RW, 3), np.uint8)
        self.fill_a = np.zeros((self.RH, self.RW), np.uint8)
        self.fill_t = np.full((self.RH, self.RW), np.inf, np.float32)
        self.pen: List[Dict[str, Any]] = []      # pen movements, for the marker tip
        self.items: List[Tuple[int, int, int, int, float, float]] = []   # raster box and (start, finish) of everything placed
        self._cache: Tuple[int, Optional[np.ndarray]] = (-1, None)
        self.tip_k, self._tip_size = 1.0, 1.0
        self._still: Tuple[Any, Optional[Image.Image]] = (None, None)
        # paper: warm white with a very faint, static, low-frequency mottling (static = costs no bitrate)
        r = np.random.default_rng(seed)
        low = r.normal(0, 1, (self.RH // 48 + 2, self.RW // 48 + 2)).astype(np.float32)
        tex = np.asarray(Image.fromarray(low).resize((self.RW, self.RH), Image.BICUBIC), np.float32)
        self.paper = np.clip(np.array(paper, np.float32)[None, None, :] + tex[..., None] * (0.8 if sum(paper) > 300 else 0.0) + 0.5, 0, 255).astype(np.uint8)

    # ------------------------------------------------------------------ placing
    def place(self, r: Dict[str, Any], x: float, y: float, colour: Tuple[int, int, int], t0: float, t1: float,
              fills: Optional[Sequence[Tuple[int, Tuple[int, int, int]]]] = None, fill_t0: float = 0.0, fill_dur: float = 0.45, tip: bool = True,
              tip_colour: Optional[Tuple[int, int, int]] = None, tip_size: float = 1.0) -> None:
        """Put a rasterised drawing (vectorize.raster at this board's scale) with its top-left corner at board units (x, y); the pen draws it from t0 to t1.
        `fills`: [(index of the enclosed area, colour)], coloured in from fill_t0 over fill_dur each."""
        a, T = r["alpha"], r["T"]
        px, py = int(round((x + self.ox) * self.s)), int(round((y + self.oy) * self.s))
        h, w = a.shape
        sx0, sy0 = max(0, -px), max(0, -py)
        sx1, sy1 = min(w, self.RW - px), min(h, self.RH - py)
        if sx1 <= sx0 or sy1 <= sy0:
            return
        src = (slice(sy0, sy1), slice(sx0, sx1))
        dst = (slice(py + sy0, py + sy1), slice(px + sx0, px + sx1))
        a8 = np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)
        take = a8[src] > self.ink_a[dst]
        self.ink_rgb[dst][take] = colour
        self.ink_t[dst][take] = np.where(T[src] <= 1.0, t0 + T[src] * (t1 - t0), np.inf)[take]
        self.ink_a[dst][take] = a8[src][take]
        f_end = (fill_t0 + len(fills or []) * (fill_dur + 0.08)) if fills else t1
        self.items.append((py + sy0, py + sy1, px + sx0, px + sx1, t0, max(t1, f_end)))
        if tip:
            for s, tt in zip(r["strokes"], r["times"]):
                self.pen.append({"t": t0 + np.asarray(tt) * (t1 - t0), "p": (np.asarray(s) + np.array([px, py])) / self.s, "colour": tip_colour or colour, "size": tip_size})
        k = 0
        for idx, col in (fills or []):
            if idx >= len(r["fills"]):
                continue
            fa = r["fills"][idx][src] * 0.92
            ys, xs = np.nonzero(fa > 0.02)
            if not len(ys):
                continue
            f0 = fill_t0 + k * (fill_dur + 0.08)
            k += 1
            # coloured in with a diagonal zigzag, like a marker held flat: bands across, alternating direction
            yy, xx = np.mgrid[0:fa.shape[0], 0:fa.shape[1]].astype(np.float32)
            u, v = (xx + yy) * 0.7071, (xx - yy) * 0.7071
            m = fa > 0.02
            umin, umax, vmin, vmax = u[m].min(), u[m].max(), v[m].min(), v[m].max()
            nb = int(max(3, min(7, (umax - umin) / (60 * self.s))))
            bw = (umax - umin + 1e-3) / nb
            band = np.clip(np.floor((u - umin) / bw), 0, nb - 1)
            frac = np.clip((v - vmin) / (vmax - vmin + 1e-3), 0, 1)
            frac = np.where(band % 2 == 1, 1 - frac, frac)
            FT = f0 + (band + frac) / nb * fill_dur
            fa8 = np.clip(fa * 255 + 0.5, 0, 255).astype(np.uint8)
            takef = fa8 > self.fill_a[dst]
            self.fill_rgb[dst][takef] = col
            self.fill_t[dst][takef] = FT[takef]
            self.fill_a[dst][takef] = fa8[takef]

    SETTLE = 0.12     # seconds after an item's last pen pass at which its soft edges are fully in

    def _compose(self, sl, t: float) -> np.ndarray:
        """The board inside raster slice `sl` at time t, float RGB: paper, then colour, then ink."""
        out = self.paper[sl].astype(np.float32)
        fa = self.fill_a[sl] * (np.clip((t - self.fill_t[sl]) / 0.06, 0.0, 1.0) / 255.0)
        if fa.any():
            out += (self.fill_rgb[sl].astype(np.float32) - out) * fa[..., None]
        ia = self.ink_a[sl] * (np.clip((t - self.ink_t[sl]) / SOFT, 0.0, 1.0) / 255.0)
        if ia.any():
            out += (self.ink_rgb[sl].astype(np.float32) - out) * ia[..., None]
        return out

    def place_under(self, alpha: np.ndarray, x: float, y: float, colour: Tuple[int, int, int], t0: float, t1: float, opacity: float = 0.92,
                    strokes: Optional[Sequence[np.ndarray]] = None, tip_colour: Optional[Tuple[int, int, int]] = None, tip_size: float = 1.0, width: float = 8.0) -> None:
        """Colour UNDER the ink (a shape's fill, a highlighter pass): `alpha` is the coverage at this board's scale, top-left at board units (x, y).
        It is coloured in along `strokes` (raster pixels of `alpha`; default: a few confident diagonal passes that follow the shape) with a broad round tip."""
        px, py = int(round((x + self.ox) * self.s)), int(round((y + self.oy) * self.s))
        h, w = alpha.shape
        sx0, sy0, sx1, sy1 = max(0, -px), max(0, -py), min(w, self.RW - px), min(h, self.RH - py)
        if sx1 <= sx0 or sy1 <= sy0 or not (alpha > 0.02).any():
            return
        if strokes is None:
            strokes, radius = brush_path(alpha, self.s)
        else:
            radius = float(width) / 2.0
        T, times, _ = core.reveal_map(alpha, [np.asarray(p, np.float64) for p in strokes], max(2.0 * radius, 4.0))
        src = (slice(sy0, sy1), slice(sx0, sx1))
        dst = (slice(py + sy0, py + sy1), slice(px + sx0, px + sx1))
        fa8 = np.clip(alpha * opacity * 255 + 0.5, 0, 255).astype(np.uint8)
        take = fa8[src] > self.fill_a[dst]
        self.fill_rgb[dst][take] = colour
        self.fill_t[dst][take] = np.where(T[src] <= 1.0, t0 + T[src] * (t1 - t0), np.inf)[take]
        self.fill_a[dst][take] = fa8[src][take]
        self.items.append((py + sy0, py + sy1, px + sx0, px + sx1, t0, t1))
        if tip_colour is not None:
            for p, tt in zip(strokes, times):
                self.pen.append({"t": t0 + np.asarray(tt) * (t1 - t0), "p": (np.asarray(p) + np.array([px, py])) / self.s, "colour": tip_colour, "size": tip_size})

    # ------------------------------------------------------------------ a frame
    def frame(self, t: float, cam: Tuple[float, float, float], size: Tuple[int, int] = (1920, 1080), tip: bool = True) -> Image.Image:
        ow, oh = size
        x0, y0, w = cam[0] + self.ox, cam[1] + self.oy, cam[2]
        h = w * oh / ow
        s = self.s
        fx0, fy0, fx1, fy1 = x0 * s, y0 * s, (x0 + w) * s, (y0 + h) * s
        ix0, iy0 = max(0, int(math.floor(fx0)) - 2), max(0, int(math.floor(fy0)) - 2)
        ix1, iy1 = min(self.RW, int(math.ceil(fx1)) + 2), min(self.RH, int(math.ceil(fy1)) + 2)
        # Everything finished is flat and cached (the cache is itself a function of time: it depends only on WHICH items have finished);
        # only the boxes of items being drawn right now are composited again. The result is identical to compositing the whole window.
        fin = int(np.searchsorted(self._finish, t - self.SETTLE, side="right"))
        if self._cache[0] != fin:
            tc = float(self._finish[fin - 1]) + self.SETTLE if fin else -1e9
            whole = (slice(0, self.RH), slice(0, self.RW))
            self._cache = (fin, np.clip(self._compose(whole, tc) + 0.5, 0, 255).astype(np.uint8))
        active = [it for it in self.items if it[4] <= t < it[5] + self.SETTLE]
        pos = self.pen_at(t) if tip else None
        key = (fin, round(fx0, 3), round(fy0, 3), round(fx1, 3), ow, oh)
        if not active and pos is None and self._still[0] == key:        # nothing is being drawn and the camera rests: the same picture as the frame before
            return self._still[1].copy()
        crop = self._cache[1][iy0:iy1, ix0:ix1].copy()
        for (y0b, y1b, x0b, x1b, ts, tf) in active:
            ya, yb, xa, xb = max(y0b, iy0), min(y1b, iy1), max(x0b, ix0), min(x1b, ix1)
            if yb > ya and xb > xa:
                crop[ya - iy0:yb - iy0, xa - ix0:xb - ix0] = np.clip(self._compose((slice(ya, yb), slice(xa, xb)), t) + 0.5, 0, 255).astype(np.uint8)
        bx0, by0 = fx0 - ix0, fy0 - iy0
        if abs((fx1 - fx0) - ow) < 0.01 and abs(bx0 - round(bx0)) < 0.01 and abs(by0 - round(by0)) < 0.01 and int(round(by0)) + oh <= crop.shape[0] and int(round(bx0)) + ow <= crop.shape[1]:
            im = Image.fromarray(np.ascontiguousarray(crop[int(round(by0)):int(round(by0)) + oh, int(round(bx0)):int(round(bx0)) + ow]))      # the close view at rest is one raster pixel per output pixel: no resampling
        else:
            im = Image.fromarray(crop).resize((ow, oh), Image.BICUBIC if (fx1 - fx0) < ow * 1.3 else Image.LANCZOS,
                                              box=(max(0.0, bx0), max(0.0, by0), min(float(ix1 - ix0), fx1 - ix0), min(float(iy1 - iy0), fy1 - iy0)))
        if self.look == "neon":
            from . import looks

            im = looks.glow(im, "neon")
        if not active and pos is None:
            self._still = (key, im.copy())
        if pos is not None:
            (bx, by), colour, alpha = pos
            k = ow / w
            if self.look == "neon":
                from . import looks

                looks.tip_dot(im, ((bx - x0) * k, (by - y0) * k), colour, alpha, self.tip_k * min(ow, oh) / 1080.0 * self._tip_size)
                return im
            draw_marker(im, ((bx - x0) * k, (by - y0) * k), colour, alpha, self.tip_k * min(ow, oh) / 1080.0 * self._tip_size)
        return im

    # ------------------------------------------------------------------ the marker tip
    def finish(self) -> None:
        self.pen.sort(key=lambda m: float(m["t"][0]))
        self._starts = np.array([float(m["t"][0]) for m in self.pen])
        self.items.sort(key=lambda it: it[5])
        self._finish = np.array([it[5] for it in self.items])

    def pen_at(self, t: float):
        """-> ((x, y) in board units, ink colour, opacity) or None. While drawing the tip is on the growing end; between strokes it glides along a shallow arc;
        left idle it lifts away (fades) and comes back just before the next stroke."""
        if not self.pen:
            return None
        i = int(np.searchsorted(self._starts, t, side="right")) - 1
        if i < 0:
            nxt = self.pen[0]
            u = (float(nxt["t"][0]) - t) / 0.35
            return (tuple(nxt["p"][0] + np.array([60.0, 60.0]) * min(1, u)), nxt["colour"], max(0.0, 1 - u)) if u < 1 else None
        cur = self.pen[i]
        self._tip_size = float(cur.get("size", 1.0))
        tt, pp = cur["t"], cur["p"]
        if t <= tt[-1]:
            return ((float(np.interp(t, tt, pp[:, 0])), float(np.interp(t, tt, pp[:, 1]))), cur["colour"], 1.0)
        end, t_end = pp[-1], float(tt[-1])
        if i + 1 >= len(self.pen):
            u = (t - t_end) / 0.5
            return (tuple(end + np.array([70.0, 70.0]) * ease(u)), cur["colour"], 1 - ease(u)) if u < 1 else None
        nxt = self.pen[i + 1]
        gap = float(nxt["t"][0]) - t_end
        if gap > 1.1:        # idle: lift away, return before the next stroke
            if t - t_end < 0.4:
                u = (t - t_end) / 0.4
                return (tuple(end + np.array([70.0, 70.0]) * ease(u)), cur["colour"], 1 - ease(u))
            if float(nxt["t"][0]) - t < 0.4:
                u = (float(nxt["t"][0]) - t) / 0.4
                return (tuple(nxt["p"][0] + np.array([70.0, 70.0]) * ease(u)), nxt["colour"], 1 - ease(u))
            return None
        u = ease((t - t_end) / max(gap, 1e-3))
        a, b = end, nxt["p"][0]
        mid = a + (b - a) * u
        lift = math.sin(math.pi * u) * min(40.0, 0.12 * float(np.hypot(*(b - a))))
        return ((float(mid[0]), float(mid[1] - lift)), nxt["colour"] if u > 0.5 else cur["colour"], 1.0)


def brush_path(alpha: np.ndarray, scale: float) -> Tuple[List[np.ndarray], float]:
    """How a marker colours a shape in: two to five broad diagonal passes, each only as long as the shape is wide THERE, joined into one zigzag.
    -> ([path in raster pixels], brush radius)."""
    ys, xs = np.nonzero(alpha > 0.3)
    if not len(ys):
        ys, xs = np.nonzero(alpha > 0.02)
    u, v = (xs + ys) * 0.7071, (xs - ys) * 0.7071
    umin, umax = float(u.min()), float(u.max())
    nb = int(np.clip(round((umax - umin) / (95.0 * scale)), 2, 5))
    bw = (umax - umin + 1e-3) / nb
    pts = []
    for k in range(nb):
        m = (u >= umin + k * bw) & (u <= umin + (k + 1) * bw)
        if not m.any():
            continue
        uc = umin + (k + 0.5) * bw
        va, vb = float(v[m].min()) + bw * 0.25, float(v[m].max()) - bw * 0.25
        if vb < va:
            va = vb = (va + vb) / 2
        ends = [(uc, va), (uc, vb)] if k % 2 == 0 else [(uc, vb), (uc, va)]
        for uu, vv in ends:
            pts.append(((uu + vv) * 0.7071, (uu - vv) * 0.7071))
    p = np.asarray(pts, np.float64)
    if len(p) < 2:
        p = np.array([[xs.min(), ys.min()], [xs.max(), ys.max()]], np.float64)
    # dense, with rounded turns
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    uu = np.linspace(0, d[-1], max(8, int(d[-1] / 4)))
    q = np.stack([np.interp(uu, d, p[:, 0]), np.interp(uu, d, p[:, 1])], 1)
    k = max(3, int(bw * 0.35 / 4)) | 1
    if len(q) > k + 2:
        ker = np.ones(k) / k
        q = np.stack([np.convolve(np.pad(q[:, i], k // 2, mode="edge"), ker, "valid") for i in (0, 1)], 1)
    return [q], bw * 0.72


_MARKERS: Dict[Tuple[Tuple[int, int, int], int], Tuple[Image.Image, Tuple[int, int]]] = {}


def _marker_sprite(colour: Tuple[int, int, int], k: float) -> Tuple[Image.Image, Tuple[int, int]]:
    """A whiteboard marker seen from above, nib at the sprite's anchor, held as a right hand holds it (barrel going down-right). Drawn large and reduced."""
    key = (colour, int(k * 100))
    if key in _MARKERS:
        return _MARKERS[key]
    S = 4
    L, Wd = int(430 * k * S), int(46 * k * S)
    pad = int(40 * k * S)
    im = Image.new("RGBA", (L + 2 * pad, Wd + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cy = pad + Wd // 2
    nib, neck = int(26 * k * S), int(52 * k * S)
    # bullet nib (rounded), collar, grip ring, barrel, colour band, end cap
    nib_pts = [(pad + nib, cy - Wd * 0.17)] + [(pad + nib * 0.55 * (1 - math.cos(a)), cy + Wd * 0.17 * math.sin(a)) for a in np.linspace(-math.pi / 2, math.pi / 2, 14)] + [(pad + nib, cy + Wd * 0.17)]
    d.polygon(nib_pts, fill=tuple(int(c * 0.85) for c in colour) + (255,))
    d.polygon([(pad + nib, cy - Wd * 0.21), (pad + nib + neck, cy - Wd * 0.44), (pad + nib + neck, cy + Wd * 0.44), (pad + nib, cy + Wd * 0.21)], fill=(70, 74, 82, 255))
    x = pad + nib + neck
    d.rounded_rectangle([x, cy - Wd // 2, pad + L, cy + Wd // 2], radius=int(Wd * 0.2), fill=(244, 245, 247, 255))
    d.rectangle([x, cy - Wd // 2, x + int(10 * k * S), cy + Wd // 2], fill=(70, 74, 82, 255))                                     # grip ring
    d.rectangle([x + int(40 * k * S), cy - Wd // 2, x + int(150 * k * S), cy + Wd // 2], fill=colour + (255,))                    # label band
    d.rectangle([x + int(60 * k * S), cy - int(Wd * 0.12), x + int(130 * k * S), cy + int(Wd * 0.12)], fill=(255, 255, 255, 235))  # the label's white window
    d.rounded_rectangle([pad + L - int(64 * k * S), cy - Wd // 2, pad + L, cy + Wd // 2], radius=int(Wd * 0.2), fill=colour + (255,))
    d.rectangle([pad + L - int(64 * k * S), cy - Wd // 2, pad + L - int(58 * k * S), cy + Wd // 2], fill=tuple(int(c * 0.7) for c in colour) + (255,))
    # a round barrel: darker towards both edges, a soft highlight a third of the way across
    arr = np.asarray(im, np.float32)
    yy = (np.arange(im.height, dtype=np.float32) - cy) / (Wd / 2.0)
    shade = 1.0 - 0.34 * np.clip(np.abs(yy), 0, 1) ** 2.2 + 0.10 * np.exp(-((yy + 0.38) / 0.16) ** 2)
    arr[..., :3] = np.clip(arr[..., :3] * shade[:, None, None], 0, 255)
    im = Image.fromarray(arr.astype(np.uint8), "RGBA")
    rot = im.rotate(-52, resample=Image.BICUBIC, expand=True)
    # where did the nib go: rotate the anchor the same way
    cx0, cy0 = im.width / 2, im.height / 2
    ang = math.radians(52)
    dx, dy = pad - cx0, cy - cy0
    ax = rot.width / 2 + dx * math.cos(ang) - dy * math.sin(ang)
    ay = rot.height / 2 + dx * math.sin(ang) + dy * math.cos(ang)
    small = rot.resize((max(1, rot.width // S), max(1, rot.height // S)), Image.LANCZOS)
    sh = Image.new("RGBA", small.size, (0, 0, 0, 0))
    sh.putalpha(small.split()[3].point(lambda v: int(v * 0.22)).filter(ImageFilter.GaussianBlur(6 * k)))
    canvas = Image.new("RGBA", (small.width + int(30 * k), small.height + int(30 * k)), (0, 0, 0, 0))
    canvas.alpha_composite(sh, (int(10 * k), int(12 * k)))
    canvas.alpha_composite(small, (0, 0))
    _MARKERS[key] = (canvas, (int(round(ax / S)), int(round(ay / S))))
    return _MARKERS[key]


def draw_marker(im: Image.Image, xy: Tuple[float, float], colour: Tuple[int, int, int], alpha: float, k: float) -> None:
    if alpha <= 0.01:
        return
    spr, (ax, ay) = _marker_sprite(colour, k)
    if alpha < 0.999:
        spr = spr.copy()
        spr.putalpha(spr.split()[3].point(lambda v: int(v * alpha)))
    im.paste(spr, (int(round(xy[0] - ax)), int(round(xy[1] - ay))), spr)


class Camera:
    """Holds a view, eases to the next: [(t_start, t_end, (x0, y0, w))]. Pure function of time."""

    def __init__(self, first: Tuple[float, float, float]):
        self.first, self.moves = first, []

    def move(self, t0: float, t1: float, view: Tuple[float, float, float]) -> None:
        self.moves.append((t0, t1, view))

    def at(self, t: float) -> Tuple[float, float, float]:
        cur = self.first
        for t0, t1, v in self.moves:
            if t >= t1:
                cur = v
            elif t > t0:
                u = ease((t - t0) / (t1 - t0))
                # zoom is eased in log space and the window centre linearly: no swimming
                w = math.exp(math.log(cur[2]) + (math.log(v[2]) - math.log(cur[2])) * u)
                return (cur[0] + (v[0] - cur[0]) * u, cur[1] + (v[1] - cur[1]) * u, w)
            else:
                break
        return cur
