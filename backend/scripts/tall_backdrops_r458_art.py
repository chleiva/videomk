"""R458: the artwork of the six TALL cartoon backdrops, drawn in code (docs/TALL_BACKDROPS_R458.md).

Original flat-vector drawings made of plain SVG shapes written here: no model, no traced picture, no third-party art. One canvas, 1080 x 1920 (9:16), shown whole in 9:16 and as the
centre crop in 4:5. The style follows the catalog (flat fills, one dark outline, soft sky blue and meadow greens), and every scene keeps the rule the stage needs: the lower 40 percent
is FLAT, EMPTY ground (GY and below) with only low texture on it, so three characters and a board stand in front of the scenery and never on an object.

`SCENES[id]()` -> [layer, ...] back to front; a layer is {"name", "z", "svg" (the whole SVG document), and optional motion keys: "drift", "sway", "bob"}.
Pure and deterministic (a seeded generator places stars, tufts and flowers): the same code gives the same bytes.
"""
import math
import random
from typing import Any, Callable, Dict, List, Sequence, Tuple

W, H = 1080, 1920
GY = 1130                    # where the ground begins (0.589 of the height); the stand zone starts just below it
INK = "#3b3442"              # the one outline colour
Layer = Dict[str, Any]


# ----------------------------------------------------------------------------- shapes
def _n(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def ink(w: float = 5, c: str = INK) -> str:
    return f'stroke="{c}" stroke-width="{_n(w)}" stroke-linejoin="round" stroke-linecap="round"'


def rect(x: float, y: float, w: float, h: float, fill: str, rx: float = 0, s: str = "") -> str:
    return f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" rx="{_n(rx)}" fill="{fill}" {s}/>'


def circ(cx: float, cy: float, r: float, fill: str, s: str = "") -> str:
    return f'<circle cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r)}" fill="{fill}" {s}/>'


def ell(cx: float, cy: float, rx: float, ry: float, fill: str, s: str = "", rot: float = 0) -> str:
    t = f' transform="rotate({_n(rot)} {_n(cx)} {_n(cy)})"' if rot else ""
    return f'<ellipse cx="{_n(cx)}" cy="{_n(cy)}" rx="{_n(rx)}" ry="{_n(ry)}" fill="{fill}" {s}{t}/>'


def poly(pts: Sequence[Tuple[float, float]], fill: str, s: str = "") -> str:
    return f'<polygon points="{" ".join(f"{_n(x)},{_n(y)}" for x, y in pts)}" fill="{fill}" {s}/>'


def path(d: str, fill: str = "none", s: str = "") -> str:
    return f'<path d="{d}" fill="{fill}" {s}/>'


def line(x0: float, y0: float, x1: float, y1: float, c: str = INK, w: float = 5) -> str:
    return f'<line x1="{_n(x0)}" y1="{_n(y0)}" x2="{_n(x1)}" y2="{_n(y1)}" stroke="{c}" stroke-width="{_n(w)}" stroke-linecap="round"/>'


def doc(body: Sequence[str]) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n' + "\n".join(body) + "\n</svg>\n"


def blob(circles: Sequence[Tuple[float, float, float]], fill: str, w: float = 5, c: str = INK) -> str:
    """Overlapping circles as ONE outlined shape: the outlines first, then the fills on top (the inner arcs disappear)."""
    return "".join(circ(x, y, r, fill, ink(w, c)) for x, y, r in circles) + "".join(circ(x, y, r - w / 2, fill) for x, y, r in circles)


def cloud(cx: float, cy: float, k: float, fill: str = "#ffffff", c: str = "#5d7f9c") -> str:
    b = cy + 26 * k
    puffs = [(cx - 78 * k, cy + 2 * k, 30 * k), (cx - 34 * k, cy - 22 * k, 44 * k), (cx + 24 * k, cy - 30 * k, 50 * k), (cx + 76 * k, cy - 2 * k, 34 * k)]
    out = blob(puffs, fill, 4, c)
    out += rect(cx - 82 * k, cy - 6 * k, 164 * k, 32 * k, fill)                       # the flat belly
    out += line(cx - 86 * k, b, cx + 90 * k, b, c, 4)
    return out


def tufts(rng: random.Random, n: int, c: str, x0: float = 20, x1: float = W - 20, y0: float = GY + 70, y1: float = H - 30, skip: Callable[[float, float], bool] = lambda x, y: False) -> str:
    """Small grass marks: three short strokes. Lower on the canvas they are a little larger (nearer)."""
    out = []
    for _ in range(n * 4):
        if len(out) >= n:
            break
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if skip(x, y):
            continue
        k = 0.7 + 0.8 * (y - GY) / (H - GY)
        out.append(path(f"M{_n(x - 9 * k)},{_n(y - 13 * k)} L{_n(x)},{_n(y)} L{_n(x)},{_n(y - 19 * k)} M{_n(x)},{_n(y)} L{_n(x + 9 * k)},{_n(y - 13 * k)}", "none", ink(3.5, c)))
    return "".join(out)


def persp(n: int, c: str, w: float = 3, vy: float = GY - 420, step: float = 250, rows: Sequence[float] = (0.075, 0.2, 0.38, 0.62, 0.9)) -> str:
    """Floor joints in one-point perspective: lines that meet at (W/2, vy) and horizontal joints that grow apart towards the viewer."""
    out = []
    for i in range(-n, n + 1):
        xb = W / 2 + i * step
        xt = W / 2 + (xb - W / 2) * (GY - vy) / (H - vy)
        out.append(line(xt, GY, xb, H, c, w))
    for r in rows:
        y = GY + (H - GY) * r
        out.append(line(0, y, W, y, c, w))
    return "".join(out)


def round_tree(x: float, base: float, k: float, leaf: str, trunk: str = "#8a5a3c") -> str:
    out = rect(x - 11 * k, base - 120 * k, 22 * k, 124 * k, trunk, 4, ink(4))
    out += blob([(x - 44 * k, base - 150 * k, 46 * k), (x + 42 * k, base - 156 * k, 48 * k), (x, base - 204 * k, 58 * k)], leaf, 4)
    return out


def pine(x: float, base: float, k: float, leaf: str, trunk: str = "#8a5a3c", w: float = 4) -> str:
    out = rect(x - 8 * k, base - 34 * k, 16 * k, 38 * k, trunk, 2, ink(w))
    for i, (half, top, bot) in enumerate(((52, 150, 30), (42, 200, 96), (30, 244, 160))):
        out += poly([(x - half * k, base - bot * k), (x + half * k, base - bot * k), (x, base - top * k)], leaf, ink(w))
    return out


def window(x: float, y: float, w: float, h: float, glass: str = "#cfe8f5", frame: str = "#fff8ea") -> str:
    return rect(x, y, w, h, frame, 4, ink(4)) + rect(x + 8, y + 8, w - 16, h - 16, glass, 2, ink(3)) + line(x + w / 2, y + 8, x + w / 2, y + h - 8, INK, 3)


# ----------------------------------------------------------------------------- 1. city street
def city_street() -> List[Layer]:
    rng = random.Random(4581)
    sky = [rect(0, 0, W, H, "#7ab9e3"), rect(0, 820, W, 330, "#a9d3ee")]
    clouds = [cloud(250, 250, 1.25), cloud(835, 150, 1.0), cloud(700, 470, 0.8)]
    far: List[str] = []
    x = -30.0
    tones = ("#8fb7d6", "#9cc2de", "#86afd0")
    i = 0
    while x < W + 30:                                                   # the skyline: pale towers, no detail but a few lit squares
        bw, top = rng.choice((96, 120, 150, 110)), rng.choice((330, 400, 460, 520, 380, 300))
        fill = tones[i % 3]
        far.append(rect(x, top, bw, GY - top + 20, fill, 2, ink(3.5, "#6f96b8")))
        if i % 3 == 0:
            far.append(rect(x + bw / 2 - 5, top - 54, 10, 56, fill, 2, ink(3.5, "#6f96b8")))
        for wy in range(int(top) + 26, 760, 46):
            for wx in range(int(x) + 16, int(x + bw) - 22, 30):
                if rng.random() < 0.55:
                    far.append(rect(wx, wy, 14, 22, "#c5e0f2", 2))
        x += bw - 4
        i += 1
    mid: List[str] = []

    def shop(x0: float, x1: float, top: float, wall: str, trim: str, awn: Tuple[str, str], door: str) -> None:
        w = x1 - x0
        mid.append(rect(x0, top, w, GY - top + 20, wall, 0, ink()))
        mid.append(rect(x0 - 10, top - 26, w + 20, 34, trim, 6, ink()))               # cornice
        cols = 3
        cw = (w - 60) / cols
        wy = top + 46
        while wy + 110 < 880:                                                           # the upper floors
            for c in range(cols):
                mid.append(window(x0 + 30 + c * cw + cw * 0.14, wy, cw * 0.72, 104))
            wy += 150
        mid.append(rect(x0, 900, w, 12, trim, 0, ink(4)))
        mid.append(rect(x0 + 26, 968, w * 0.56, 132, "#cfe8f5", 4, ink()))             # shop window
        mid.append(rect(x0 + 26, 1088, w * 0.56, 14, trim, 2, ink(4)))
        dx = x0 + w * 0.56 + 52
        mid.append(rect(dx, 962, w - (dx - x0) - 26, GY - 962 + 20, door, 6, ink()))
        mid.append(circ(dx + 18, 1060, 6, "#f4d06f", ink(3)))
        n = 7                                                                           # the striped awning
        sw = (w + 16) / n
        for s in range(n):
            mid.append(poly([(x0 - 8 + s * sw, 912), (x0 - 8 + (s + 1) * sw, 912), (x0 - 20 + (s + 1) * sw * 1.02, 962), (x0 - 20 + s * sw * 1.02, 962)], awn[s % 2], ink(4)))

    shop(-30, 356, 610, "#e08a62", "#b9603f", ("#d9534f", "#fff8ea"), "#6b4a3a")
    shop(356, 706, 716, "#f3dfb0", "#c9a66a", ("#3f8f8a", "#fff8ea"), "#3f6f8f")
    shop(706, 1110, 560, "#7fb6ae", "#4f8a84", ("#f2b84b", "#fff8ea"), "#8a4a4a")
    ground = [rect(0, GY, W, H - GY, "#dccfb9"), persp(4, "#c5b69d"), rect(-10, GY, W + 20, 26, "#efe6d6", 0, ink(4))]
    for lx in (128, 952):                                                               # two street lamps at the kerb, outside the stage
        ground.append(rect(lx - 7, 800, 14, GY + 34 - 800, "#4a4f63", 4, ink(4)))
        ground.append(rect(lx - 20, GY + 26, 40, 16, "#4a4f63", 4, ink(4)))
        ground.append(poly([(lx - 30, 800), (lx + 30, 800), (lx + 20, 740), (lx - 20, 740)], "#ffe9a6", ink(4)))
        ground.append(poly([(lx - 36, 740), (lx + 36, 740), (lx, 708)], "#4a4f63", ink(4)))
    return [{"name": "sky", "z": 0.0, "svg": doc(sky)}, {"name": "clouds", "z": 0.05, "drift": 0.012, "svg": doc(clouds)}, {"name": "skyline", "z": 0.2, "svg": doc(far)},
            {"name": "shops", "z": 0.32, "svg": doc(mid)}, {"name": "ground", "z": 0.4, "svg": doc(ground)}]


# ----------------------------------------------------------------------------- 2. forest clearing
def forest_clearing() -> List[Layer]:
    rng = random.Random(4582)
    sky = [rect(0, 0, W, H, "#8cc8ec"), rect(0, 860, W, 290, "#b9e0f3")]
    clouds = [cloud(540, 190, 1.1), cloud(420, 560, 0.85), cloud(690, 420, 0.7)]
    far = [poly([(-20, 980), (160, 800), (300, 900), (470, 730), (640, 890), (800, 780), (1100, 960), (1100, 1160), (-20, 1160)], "#9fc5c9", ink(4, "#7aa5ab")),
           path("M-20,1010 Q260,900 540,990 T1100,960 L1100,1160 L-20,1160 Z", "#86b98f", ink(4, "#5f9a6c"))]
    back: List[str] = []
    for bx in range(-40, W + 80, 92):                                                   # the far wall of the wood
        back.append(pine(bx + rng.uniform(-12, 12), GY + 14, rng.uniform(0.95, 1.3), rng.choice(("#3f7d55", "#47875a", "#3a7450"))))
    near: List[str] = []
    for tx, k, leaf in ((96, 1.0, "#4f9a58"), (984, 1.0, "#5aa65c")):                   # two big trees frame the clearing; their feet are behind the stage
        near.append(path(f"M{tx - 44},{GY + 62} Q{tx - 30},{700} {tx - 26},{240} L{tx + 26},{240} Q{tx + 30},{700} {tx + 44},{GY + 62} Z", "#8a5a3c", ink()))
        near.append(path(f"M{tx - 8},{GY + 20} Q{tx - 2},{900} {tx - 6},{620}", "none", ink(3.5, "#6f4630")))
        s = 1 if tx < W / 2 else -1
        near.append(blob([(tx - 60 * s, 250, 150), (tx + 96 * s, 170, 132), (tx + 150 * s, 330, 104), (tx - 20 * s, 96, 124), (tx + 40 * s, 400, 92)], leaf))
        near.append(path(f"M{tx + 40 * s},{210} q{24 * s},-26 {52 * s},-6 M{tx - 30 * s},{330} q{24 * s},-26 {52 * s},-6 M{tx + 110 * s},{330} q{20 * s},-22 {44 * s},-4", "none", ink(4, "#3f7d55")))
    ground = [rect(0, GY, W, H - GY, "#86bd5c"), rect(0, GY, W, 34, "#74ad52"), line(-10, GY, W + 10, GY, "#4f8a45", 4)]
    ground.append(path(f"M500,{GY} C470,{GY + 200} 300,{GY + 420} 210,{H} L870,{H} C780,{GY + 420} 610,{GY + 200} 580,{GY} Z", "#e2c48d", ink(3.5, "#b89a62")))

    def on_path(x: float, y: float) -> bool:
        t = (y - GY) / (H - GY)
        return 500 - 310 * t - 30 < x < 580 + 310 * t + 30

    for _ in range(9):                                                                  # pebbles on the path
        y = rng.uniform(GY + 120, H - 60)
        t = (y - GY) / (H - GY)
        x = rng.uniform(520 - 250 * t, 560 + 250 * t)
        ground.append(ell(x, y, 10 + 8 * t, 5 + 4 * t, "#cfae76"))
    ground.append(tufts(rng, 26, "#4f8a45", skip=on_path))
    for _ in range(14):                                                                 # small flowers in the grass, towards the edges
        x, y = rng.choice((rng.uniform(30, 190), rng.uniform(W - 190, W - 30))), rng.uniform(GY + 90, H - 60)
        if on_path(x, y):
            continue
        ground.append(circ(x, y, 9, rng.choice(("#ffffff", "#ffd75e", "#f6a5c0")), ink(2.5)) + circ(x, y, 3, "#f2a03d"))
    return [{"name": "sky", "z": 0.0, "svg": doc(sky)}, {"name": "clouds", "z": 0.05, "drift": 0.012, "svg": doc(clouds)}, {"name": "hills", "z": 0.15, "svg": doc(far)},
            {"name": "wood", "z": 0.28, "svg": doc(back)}, {"name": "ground", "z": 0.4, "svg": doc(ground)},
            {"name": "trees", "z": 0.5, "sway": {"amp": 0.002, "period": 3.8, "phase": 0.8}, "svg": doc(near)}]


# ----------------------------------------------------------------------------- 3. moon surface
def moon_surface() -> List[Layer]:
    rng = random.Random(4583)
    sky = [rect(0, 0, W, H, "#232a55"), rect(0, 900, W, 250, "#2f3970")]
    for _ in range(90):
        x, y, r = rng.uniform(0, W), rng.uniform(0, GY - 30), rng.choice((2, 2.5, 3, 3.5, 5))
        sky.append(circ(x, y, r, rng.choice(("#ffffff", "#fff3c4", "#cfd8ff"))))
    for sx, sy, k in ((170, 210, 1.0), (930, 640, 0.8), (430, 90, 0.7), (640, 760, 0.6)):   # four-point sparkles
        sky.append(path(f"M{sx},{sy - 22 * k} Q{sx},{sy} {sx + 22 * k},{sy} Q{sx},{sy} {sx},{sy + 22 * k} Q{sx},{sy} {sx - 22 * k},{sy} Q{sx},{sy} {sx},{sy - 22 * k} Z", "#fff3c4"))
    orbs = [ell(790, 330, 250, 56, "none", ink(16, "#f6d7a0"), -18),                    # a ringed planet: the far half of the ring, the ball, the near half
            circ(790, 330, 150, "#f0a868", ink()),
            path("M652,290 Q790,250 936,300", "none", ink(14, "#e58f58")), path("M646,372 Q790,410 934,366", "none", ink(12, "#f6c48a")),
            path("M556,404 A250,56 -18 0 0 1024,256", "none", ink(16, "#f6d7a0")),
            circ(215, 560, 58, "#cfd3e6", ink()), circ(196, 545, 14, "#b4b9d2"), circ(236, 580, 9, "#b4b9d2"), circ(228, 532, 6, "#b4b9d2")]
    far = [poly([(-20, 1040), (120, 960), (260, 1010), (420, 930), (560, 1000), (700, 940), (860, 1010), (980, 950), (1100, 1020), (1100, 1160), (-20, 1160)], "#8f8ab0", ink(4, "#6d6890")),
           path("M-20,1090 Q200,1030 420,1080 T860,1070 T1100,1080 L1100,1160 L-20,1160 Z", "#a09bbf", ink(4, "#6d6890"))]
    mid: List[str] = []
    rx, rb = 206, GY + 6                                                                # a small rocket on the horizon, left
    mid += [poly([(rx - 58, rb), (rx - 30, rb - 96), (rx - 30, rb - 20)], "#d9534f", ink()), poly([(rx + 58, rb), (rx + 30, rb - 96), (rx + 30, rb - 20)], "#d9534f", ink()),
            path(f"M{rx - 34},{rb - 20} L{rx - 34},{rb - 190} Q{rx - 34},{rb - 270} {rx},{rb - 310} Q{rx + 34},{rb - 270} {rx + 34},{rb - 190} L{rx + 34},{rb - 20} Z", "#f4f1ea", ink()),
            path(f"M{rx - 31},{rb - 232} Q{rx - 24},{rb - 280} {rx},{rb - 310} Q{rx + 24},{rb - 280} {rx + 31},{rb - 232} Z", "#d9534f", ink()),
            circ(rx, rb - 170, 19, "#8fd0ee", ink()), rect(rx - 34, rb - 70, 68, 14, "#d9534f", 0, ink(4))]
    hx = 850                                                                            # a habitat dome, right
    mid += [path(f"M{hx - 130},{GY + 6} A130,118 0 0 1 {hx + 130},{GY + 6} Z", "#d8dcec", ink()), path(f"M{hx - 86},{GY + 6} A86,80 0 0 1 {hx + 86},{GY + 6}", "none", ink(4, "#aab0c8")),
            rect(hx - 24, GY - 62, 48, 70, "#5d6aa0", 20, ink()), rect(hx - 96, GY - 50, 36, 30, "#ffe9a6", 6, ink(4)), rect(hx + 60, GY - 50, 36, 30, "#ffe9a6", 6, ink(4)),
            line(hx + 70, GY - 100, hx + 96, GY - 196), circ(hx + 96, GY - 196, 10, "#d9534f", ink(4)), path(f"M{hx + 60},{GY - 150} q26,-30 60,-16", "none", ink(4))]
    ground = [rect(0, GY, W, H - GY, "#b8b3cc"), rect(0, GY, W, 30, "#a39ebb"), line(-10, GY, W + 10, GY, "#6d6890", 4)]
    for cx, cy, r in ((250, GY + 150, 70), (820, GY + 230, 96), (500, GY + 420, 130), (150, GY + 560, 88), (930, GY + 620, 110), (560, GY + 90, 46), (720, GY + 700, 60)):   # flat craters
        ground.append(ell(cx, cy, r, r * 0.26, "#a49fbd", ink(3.5, "#837ea3")))
        ground.append(path(f"M{cx - r * 0.72},{_n(cy + r * 0.05)} A{_n(r * 0.8)},{_n(r * 0.2)} 0 0 0 {cx + r * 0.72},{_n(cy + r * 0.05)}", "none", ink(4, "#cfcbe0")))
    for _ in range(16):                                                                 # small stones
        x, y = rng.uniform(20, W - 20), rng.uniform(GY + 60, H - 30)
        k = 0.7 + 0.8 * (y - GY) / (H - GY)
        ground.append(ell(x, y, 12 * k, 6 * k, "#9590b0", ink(3, "#6d6890")))
    return [{"name": "sky", "z": 0.0, "svg": doc(sky)}, {"name": "planets", "z": 0.06, "svg": doc(orbs)}, {"name": "ridges", "z": 0.2, "svg": doc(far)},
            {"name": "base", "z": 0.32, "svg": doc(mid)}, {"name": "ground", "z": 0.4, "svg": doc(ground)}]


# ----------------------------------------------------------------------------- 4. classroom
def classroom() -> List[Layer]:
    rng = random.Random(4584)
    wall = [rect(0, 0, W, H, "#f6e7c6"), rect(0, 900, W, 260, "#ecd5a6"), rect(-10, 888, W + 20, 20, "#c9a66a", 0, ink(4))]
    things: List[str] = []
    things.append(path("M-20,70 Q540,190 1100,70", "none", ink(4)))                     # bunting
    cols = ("#d9534f", "#f2b84b", "#3f8f8a", "#5d8fd0", "#e08a62")
    for i in range(11):
        t = (i + 0.5) / 11
        x = -20 + 1120 * t
        y = 70 + 240 * t * (1 - t)
        things.append(poly([(x - 34, y - 4), (x + 34, y - 4), (x, y + 62)], cols[i % 5], ink(4)))
    things += [circ(540, 330, 74, "#fff8ea", ink(6)), circ(540, 330, 6, INK)]           # a clock without numerals
    for a in range(12):
        ca, sa = math.cos(a * math.pi / 6), math.sin(a * math.pi / 6)
        things.append(line(540 + 56 * ca, 330 + 56 * sa, 540 + 64 * ca, 330 + 64 * sa, INK, 4))
    things += [line(540, 330, 540, 284, INK, 6), line(540, 330, 574, 346, INK, 5)]
    wx, wy, ww, wh = 84, 300, 330, 500                                                  # the window, left: sky, a hill, a cloud
    things += [rect(wx, wy, ww, wh, "#fff8ea", 6, ink(6)), rect(wx + 18, wy + 18, ww - 36, wh - 36, "#a9d8f2", 2, ink(4)),
               path(f"M{wx + 18},{wy + wh - 130} Q{wx + 150},{wy + wh - 230} {wx + ww - 18},{wy + wh - 150} L{wx + ww - 18},{wy + wh - 18} L{wx + 18},{wy + wh - 18} Z", "#86bd5c", ink(4)),
               cloud(wx + 190, wy + 130, 0.5), line(wx + ww / 2, wy + 18, wx + ww / 2, wy + wh - 18, INK, 6), line(wx + 18, wy + wh * 0.46, wx + ww - 18, wy + wh * 0.46, INK, 6),
               rect(wx - 16, wy + wh - 4, ww + 32, 24, "#fff8ea", 4, ink())]
    px, py = 690, 470                                                                   # a framed drawing, right: sun and mountains
    things += [rect(px, py, 290, 210, "#c98f58", 6, ink()), rect(px + 16, py + 16, 258, 178, "#d7ecf7", 2, ink(4)), circ(px + 210, py + 64, 24, "#ffd75e", ink(3)),
               poly([(px + 16, py + 194), (px + 100, py + 84), (px + 160, py + 150), (px + 200, py + 110), (px + 274, py + 194)], "#7fb6ae", ink(4))]
    bx, by, bw = 676, 760, 330                                                          # the bookshelf, right
    things += [rect(bx, by, bw, GY + 20 - by, "#c98f58", 6, ink()), rect(bx + 16, by + 16, bw - 32, GY - by - 16, "#a9774a", 2, ink(4))]
    for sy in (by + 16, by + 136, by + 256):
        x = bx + 24
        while x < bx + bw - 44:
            w_, h_ = rng.choice((22, 26, 30, 34)), rng.choice((78, 86, 94, 100))
            things.append(rect(x, sy + 104 - h_, w_, h_, rng.choice(("#d9534f", "#f2b84b", "#3f8f8a", "#5d8fd0", "#e08a62", "#7fb6ae", "#fff8ea")), 2, ink(3.5)))
            x += w_ + 2
        things.append(rect(bx + 10, sy + 104, bw - 20, 16, "#c98f58", 2, ink(4)))
    cx0 = 96                                                                            # a low cupboard with a globe and a plant, left
    things += [rect(cx0, 950, 310, GY + 20 - 950, "#7fb6ae", 6, ink()), rect(cx0 + 18, 972, 128, GY - 972, "#6aa49c", 4, ink(4)), rect(cx0 + 164, 972, 128, GY - 972, "#6aa49c", 4, ink(4)),
               circ(cx0 + 134, 1052, 6, INK), circ(cx0 + 176, 1052, 6, INK)]
    gx, gy = cx0 + 96, 862
    things += [rect(gx - 34, 934, 68, 16, "#8a5a3c", 6, ink(4)), line(gx, 934, gx, 916, INK, 6), path(f"M{gx - 58},{gy - 34} A66,66 0 0 0 {gx + 20},{gy + 62}", "none", ink(6, "#8a5a3c")),
               circ(gx, gy, 54, "#5d9fd6", ink()), path(f"M{gx - 30},{gy - 26} q18,-16 34,-2 q10,16 -8,30 q-22,6 -26,-28 Z", "#86bd5c", ink(3)), path(f"M{gx + 8},{gy + 12} q22,-8 30,10 q-10,20 -26,12 Z", "#86bd5c", ink(3))]
    qx = cx0 + 236
    things += [path(f"M{qx},{916} Q{qx - 60},{860} {qx - 44},{800} Q{qx - 10},{850} {qx},{916} Q{qx + 4},{830} {qx + 40},{790} Q{qx + 56},{856} {qx},{916}", "#4f9a58", ink(4)),
               poly([(qx - 32, 906), (qx + 32, 906), (qx + 24, 950), (qx - 24, 950)], "#e08a62", ink())]
    floor = [rect(0, GY, W, H - GY, "#d9a871"), persp(5, "#c08c57", 3, GY - 520, 200, ()), rect(-10, GY, W + 20, 24, "#a9774a", 0, ink(4))]
    for r, off in ((0.11, 0), (0.3, 1), (0.52, 0), (0.78, 1)):                          # staggered plank ends
        y = GY + (H - GY) * r
        for i in range(-5, 6, 2):
            xb = W / 2 + (i + off) * 200
            xt = W / 2 + (xb - W / 2) * (y - (GY - 520)) / (H - (GY - 520))
            xt2 = W / 2 + (xb + 200 - W / 2) * (y - (GY - 520)) / (H - (GY - 520))
            floor.append(line(xt, y, xt2, y, "#c08c57", 3))
    return [{"name": "wall", "z": 0.0, "svg": doc(wall)}, {"name": "room", "z": 0.3, "svg": doc(things)}, {"name": "floor", "z": 0.4, "svg": doc(floor)}]


# ----------------------------------------------------------------------------- 5. harbour quay
def harbour_quay() -> List[Layer]:
    rng = random.Random(4585)
    sky = [rect(0, 0, W, H, "#8fcdf0"), rect(0, 700, W, 260, "#c9e8f5"), circ(850, 250, 92, "#ffe9a6"), circ(850, 250, 62, "#ffd75e")]
    clouds = [cloud(260, 330, 1.1), cloud(620, 140, 0.9)]
    for gx, gy, k in ((420, 520, 1.0), (520, 470, 0.8), (180, 600, 0.7)):               # gulls
        clouds.append(path(f"M{gx - 30 * k},{gy} q{15 * k},{-20 * k} {30 * k},0 q{15 * k},{-20 * k} {30 * k},0", "none", ink(5)))
    far = [path("M-20,960 Q130,820 330,850 Q470,870 560,960 Z", "#7fb08a", ink(4, "#5a8c68")), path("M640,960 Q860,880 1100,930 L1100,960 Z", "#a8cdb4", ink(4, "#7fae90"))]
    lx, lb = 286, 858                                                                   # the lighthouse on the headland
    far += [poly([(lx - 40, lb), (lx + 40, lb), (lx + 26, lb - 200), (lx - 26, lb - 200)], "#fff8ea", ink()),
            poly([(lx - 36, lb - 60), (lx + 36, lb - 60), (lx + 32, lb - 112), (lx - 32, lb - 112)], "#d9534f", ink(4)),
            rect(lx - 36, lb - 214, 72, 16, "#4a4f63", 2, ink(4)), rect(lx - 22, lb - 258, 44, 46, "#ffe9a6", 2, ink(4)), poly([(lx - 32, lb - 258), (lx + 32, lb - 258), (lx, lb - 300)], "#d9534f", ink(4)),
            rect(lx - 9, lb - 40, 18, 40, "#6b4a3a", 8, ink(4))]
    sea = [rect(0, 946, W, GY - 946 + 30, "#4a9bd1"), rect(0, 946, W, 26, "#7fbfe6"), line(-10, 946, W + 10, 946, "#2f78ad", 4)]
    for _ in range(26):
        x, y = rng.uniform(10, W - 80), rng.uniform(986, GY - 24)
        sea.append(path(f"M{_n(x)},{_n(y)} q14,-12 28,0 q14,12 28,0", "none", ink(4, "#cfe8f5")))
    boats: List[str] = []

    def boat(x: float, y: float, k: float, hull: str, sail: str) -> None:
        boats.append(line(x, y - 6 * k, x, y - 190 * k, INK, 5))
        boats.append(poly([(x + 8 * k, y - 180 * k), (x + 8 * k, y - 24 * k), (x + 96 * k, y - 24 * k)], sail, ink(4)))
        boats.append(poly([(x - 8 * k, y - 150 * k), (x - 8 * k, y - 24 * k), (x - 70 * k, y - 24 * k)], "#fff8ea", ink(4)))
        boats.append(path(f"M{x - 100 * k},{y - 10 * k} L{x + 110 * k},{y - 10 * k} L{x + 78 * k},{y + 30 * k} L{x - 72 * k},{y + 30 * k} Z", hull, ink()))
        boats.append(path(f"M{x - 110 * k},{y + 34 * k} q20,-10 40,0 q20,10 40,0 q20,-10 40,0 q20,10 40,0 q20,-10 40,0", "none", ink(4, "#cfe8f5")))

    boat(730, 1040, 1.0, "#d9534f", "#ffe9a6")
    boat(470, 990, 0.56, "#3f6f8f", "#fff8ea")
    ground = [rect(0, GY, W, H - GY, "#dccaa6"), persp(4, "#c4b188"), rect(-10, GY, W + 20, 36, "#efe2c4", 0, ink(4))]
    for jx in range(60, W, 150):
        ground.append(line(jx, GY + 2, jx, GY + 34, "#c4b188", 3))
    for bx in (150, 930):                                                               # two mooring posts on the edge of the quay
        ground += [rect(bx - 20, GY - 38, 40, 84, "#4a4f63", 8, ink()), rect(bx - 30, GY - 52, 60, 24, "#5d6380", 10, ink())]
    return [{"name": "sky", "z": 0.0, "svg": doc(sky)}, {"name": "clouds", "z": 0.05, "drift": 0.012, "svg": doc(clouds)}, {"name": "headland", "z": 0.15, "svg": doc(far)},
            {"name": "sea", "z": 0.25, "svg": doc(sea)}, {"name": "boats", "z": 0.3, "bob": {"amp": 0.003, "period": 3.4, "phase": 0.6}, "svg": doc(boats)}, {"name": "ground", "z": 0.4, "svg": doc(ground)}]


# ----------------------------------------------------------------------------- 6. mountain village
def mountain_village() -> List[Layer]:
    rng = random.Random(4586)
    sky = [rect(0, 0, W, H, "#86c3ea"), rect(0, 800, W, 350, "#b5dcf2")]
    clouds = [cloud(230, 170, 1.1), cloud(860, 300, 0.95)]
    far: List[str] = []
    for pts, cap in (([(-60, 1000), (230, 420), (520, 1000)], [(150, 584), (230, 420), (310, 584), (270, 560), (236, 610), (196, 566)]),
                     ([(560, 1000), (850, 360), (1140, 1000)], [(762, 554), (850, 360), (938, 554), (896, 530), (852, 588), (810, 538)]),
                     ([(260, 1000), (540, 560), (820, 1000)], [(470, 670), (540, 560), (610, 670), (574, 652), (540, 700), (506, 654)])):
        far.append(poly(pts, "#9fb4d6", ink(4, "#6f86ad")))
        far.append(poly(cap, "#ffffff", ink(4, "#6f86ad")))
    hills = [path("M-20,960 Q200,820 470,930 T1100,880 L1100,1160 L-20,1160 Z", "#5f9e68", ink(4, "#3f7d55")), path("M-20,1040 Q300,930 620,1020 T1100,1000 L1100,1160 L-20,1160 Z", "#7fb873", ink(4, "#4f8a45"))]
    for _ in range(9):
        hills.append(pine(rng.uniform(20, W - 20), rng.uniform(930, 990), rng.uniform(0.5, 0.75), "#3f7d55", w=3))
    town: List[str] = []

    def chalet(x: float, base: float, k: float, roof: str) -> None:
        w, h = 150 * k, 96 * k
        town.append(rect(x - w / 2, base - h, w, h + 14, "#f6e6c8", 0, ink(4)))
        town.append(rect(x - w / 2, base - h * 0.42, w, 8 * k, "#a9774a", 0, ink(3)))
        town.append(poly([(x - w / 2 - 18 * k, base - h + 4), (x + w / 2 + 18 * k, base - h + 4), (x, base - h - 78 * k)], roof, ink(4)))
        town.append(rect(x - w * 0.34, base - h * 0.86, 30 * k, 30 * k, "#cfe8f5", 2, ink(3)))
        town.append(rect(x + w * 0.12, base - h * 0.86, 30 * k, 30 * k, "#cfe8f5", 2, ink(3)))
        town.append(rect(x - 14 * k, base - 44 * k, 28 * k, 58 * k, "#8a5a3c", 4, ink(3)))

    cx, cb = 566, 1076                                                                  # the church
    town += [rect(cx - 34, cb - 190, 68, 204, "#f6e6c8", 0, ink(4)), poly([(cx - 42, cb - 190), (cx + 42, cb - 190), (cx, cb - 330)], "#6f7fa0", ink(4)), rect(cx - 12, cb - 150, 24, 40, "#4a4f63", 12, ink(3)),
             rect(cx + 34, cb - 96, 120, 110, "#f6e6c8", 0, ink(4)), poly([(cx + 26, cb - 96), (cx + 164, cb - 96), (cx + 96, cb - 160)], "#6f7fa0", ink(4)), rect(cx + 78, cb - 60, 26, 40, "#cfe8f5", 12, ink(3))]
    chalet(200, 1080, 1.1, "#d9584a")
    chalet(410, 1050, 0.82, "#a8694a")
    chalet(880, 1084, 1.15, "#d9584a")
    for tx, tb, k in ((60, 1100, 1.0), (312, 1096, 0.8), (760, 1100, 0.9), (1020, 1104, 1.05)):
        town.append(pine(tx, tb, k, "#47875a"))
    ground = [rect(0, GY, W, H - GY, "#93c765"), rect(0, GY, W, 34, "#80b658"), line(-10, GY, W + 10, GY, "#4f8a45", 4)]
    ground += [rect(-10, GY - 30, W + 20, 13, "#c9965e", 4, ink(4)), rect(-10, GY - 2, W + 20, 13, "#c9965e", 4, ink(4))]   # a low fence along the far edge of the meadow
    for fx in range(40, W, 142):
        ground.append(rect(fx - 9, GY - 50, 18, 84, "#b88452", 4, ink(4)))
    ground.append(tufts(rng, 28, "#4f8a45"))
    for _ in range(26):
        x, y = rng.uniform(24, W - 24), rng.uniform(GY + 80, H - 40)
        k = 0.7 + 0.7 * (y - GY) / (H - GY)
        ground.append(circ(x, y, 8 * k, rng.choice(("#ffffff", "#ffd75e", "#f6a5c0", "#ffffff")), ink(2.5)) + circ(x, y, 2.6 * k, "#f2a03d"))
    return [{"name": "sky", "z": 0.0, "svg": doc(sky)}, {"name": "clouds", "z": 0.05, "drift": 0.012, "svg": doc(clouds)}, {"name": "peaks", "z": 0.12, "svg": doc(far)},
            {"name": "hills", "z": 0.22, "svg": doc(hills)}, {"name": "village", "z": 0.3, "svg": doc(town)}, {"name": "ground", "z": 0.4, "svg": doc(ground)}]


SCENES: Dict[str, Callable[[], List[Layer]]] = {
    "tall_city_street": city_street, "tall_forest_clearing": forest_clearing, "tall_moon_surface": moon_surface,
    "tall_classroom": classroom, "tall_harbour_quay": harbour_quay, "tall_mountain_village": mountain_village,
}
