"""AFTER mock-ups for docs/VISUAL_QUALITY_R423.md, drawn with the real engine primitives (Canvas, Theme, headline_motion, the map model); photo is a procedural stand-in.
Usage: python render_after.py <aspect> <outdir>"""
import os
import sys

os.environ["BG_ANIMATED"] = "1"
REPO = "/Users/chleiva/code/videomk/.claude/worktrees/agent-a77c5b773c5994d7f/backend"
sys.path.insert(0, REPO + "/lambdas")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from engine.canvas import Canvas, with_alpha  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.scenes.elements import _mapdraw as MD  # noqa: E402
from engine.theme import get_theme  # noqa: E402
from engine.easing import ease_out_cubic, ease_out_expo, progress  # noqa: E402

TH = get_theme("midnight")
ACC = (251, 191, 36)   # warm amber accent used by the mock
WHITE = (255, 255, 255)


def fake_photo(seed=3, w=2400, h=1600, warm=False):
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    top = np.array([60, 110, 200]) if not warm else np.array([220, 140, 90])
    bot = np.array([200, 190, 170]) if not warm else np.array([250, 210, 150])
    img = top[None, None, :] * (1 - y[..., None]) + bot[None, None, :] * y[..., None] + 0 * x[..., None]
    for k, (base, col) in enumerate([(0.55, (80, 100, 90)), (0.68, (50, 78, 60)), (0.82, (30, 52, 40))]):
        ridge = base + 0.07 * np.sin(x * (5 + 3 * k) + k + seed) + 0.03 * np.sin(x * 23 + k * 2)
        m = (y > ridge)[..., None]
        img = np.where(m, np.array(col)[None, None, :] + 14 * rng.standard_normal((h, w, 1)), img)
    sun = np.exp(-(((x - 0.7) * 1.6) ** 2 + ((y - 0.36)) ** 2) / 0.006)[..., None]
    img = img + sun * np.array([130, 100, 50])
    return Image.fromarray(np.clip(img, 0, 255).astype("uint8"))


def cover(img, W, H, zoom=1.0, blur=0):
    s = max(W / img.width, H / img.height) * zoom
    r = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.BILINEAR)
    x0, y0 = (r.width - W) // 2, (r.height - H) // 2
    r = r.crop((x0, y0, x0 + W, y0 + H))
    return r.filter(ImageFilter.GaussianBlur(blur)) if blur else r


def gradient(W, H, y0, y1, a0, a1, color=(0, 0, 0)):
    """Vertical alpha ramp from a0 at y0 to a1 at y1 (fractions of H), as an RGBA layer."""
    ys = np.linspace(0, 1, H)
    t = np.clip((ys - y0) / max(1e-6, (y1 - y0)), 0, 1)
    t = t * t * (3 - 2 * t)
    a = (a0 + (a1 - a0) * t) * 255
    arr = np.zeros((H, W, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = color
    arr[..., 3] = a[:, None].astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def overlay(cv, layer, x=0, y=0):
    base = cv.im.convert("RGBA")
    base.alpha_composite(layer, (x, y))
    cv.im = base.convert("RGB")
    cv.d = ImageDraw.Draw(cv.im, "RGBA")


def glass(cv, x, y, w, h, r=32, tint=(14, 18, 34), alpha=0.42, blur=18):
    """Frosted panel: the picture behind it blurred, tinted, hairline outline. A rounded mask, so the corners are clean."""
    crop = cv.im.crop((int(x), int(y), int(x + w), int(y + h))).filter(ImageFilter.GaussianBlur(blur))
    tl = Image.new("RGB", crop.size, tint)
    crop = Image.blend(crop, tl, alpha)
    m = Image.new("L", crop.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    cv.im.paste(crop, (int(x), int(y)), m)
    cv.d = ImageDraw.Draw(cv.im, "RGBA")
    cv.rrect(x, y, w, h, r, outline=(255, 255, 255, 60), width=2)


def shadowed(cv, x, y, s, weight, size, fill=WHITE, anchor="la"):
    cv.text(x + 2, y + 4, s, weight, size, (0, 0, 0, 120), anchor=anchor)
    cv.text(x, y, s, weight, size, fill, anchor=anchor)


def spaced(cv, x, y, s, size, fill):
    """Kicker: small uppercase, letter-spaced."""
    cx = x
    for ch in s.upper():
        cv.text(cx, y, ch, "semibold", size, fill)
        cx += cv.measure(ch, "semibold", size) + size * 0.22
    return cx - x


def make(aspect, out):
    fr = Frame.parse(aspect, "720p")
    W, H = fr.W, fr.H
    land = fr.landscape
    mx = fr.margin_x if not land else 120
    bottom = fr.content_bottom(True)
    photo = fake_photo()
    os.makedirs(out, exist_ok=True)
    tiles = {}

    def new(blur=0, zoom=1.08, warm=False, dim=0.0):
        cv = Canvas(W, H, ss=1)
        ph = cover(fake_photo(warm=warm) if warm else photo, W, H, zoom, blur)
        cv.im = ph.convert("RGB")
        cv.d = ImageDraw.Draw(cv.im, "RGBA")
        if dim:
            overlay(cv, Image.new("RGBA", (W, H), (0, 0, 0, int(dim * 255))))
        return cv

    # 1. TITLE / CHAPTER on a real picture (was: centred text on pink blobs)
    cv = new(blur=2)
    overlay(cv, gradient(W, H, 0.25, 0.95, 0.0, 0.82))
    ts = 120 if land else 108
    y = H * (0.50 if land else 0.52)
    k = spaced(cv, mx, y - ts * 1.6, "Chapter 2  /  The coast", 30 if land else 34, ACC)
    size, lines = cv.fit_text("So there is the answer", "bold", W - 2 * mx - (300 if land else 0), 330, ts, 60)
    for i, ln in enumerate(lines):
        shadowed(cv, mx, y + i * size * 1.1, ln, "bold", size)
    yb = y + len(lines) * size * 1.1 + 18
    cv.rrect(mx, yb, 140, 10, 5, fill=ACC)
    shadowed(cv, mx, yb + 34, "Why geography shaped India", "regular", 46 if land else 52, (235, 238, 245))
    tiles["title_over_media"] = cv

    # 2. STAT over a darkened, blurred picture
    cv = new(blur=6, zoom=1.15, warm=True, dim=0.38)
    overlay(cv, gradient(W, H, 0.0, 1.0, 0.15, 0.5))
    shadowed(cv, mx, H * 0.30 if land else H * 0.30, "SINCE", "semibold", 40, ACC)
    big = 250 if land else 190
    size, lines = cv.fit_text("55,000 years", "bold", W - 2 * mx, 400, big, 90)
    shadowed(cv, mx, H * 0.36, lines[0], "bold", size)
    cv.rrect(mx, H * 0.36 + size * 1.22, 160, 10, 5, fill=ACC)
    shadowed(cv, mx, H * 0.36 + size * 1.22 + 40, "People have lived in India", "regular", 52 if land else 56, (240, 240, 245))
    tiles["stat_over_media"] = cv

    # 3. LOWER THIRD on a picture
    cv = new(blur=0, zoom=1.05)
    overlay(cv, gradient(W, H, 0.55, 1.0, 0.0, 0.55))
    ltw = min(W - 2 * mx, 900 if land else W - 2 * mx)
    ly = bottom - (190 if land else 230)
    cv.rrect(mx, ly, 10, 150, 5, fill=ACC)
    shadowed(cv, mx + 34, ly + 4, "Andaman Islands", "bold", 66 if land else 70)
    shadowed(cv, mx + 34, ly + 88, "More than 500 islands in the Bay of Bengal", "regular", 36 if land else 38, (225, 230, 240))
    tiles["lower_third"] = cv

    # 4. LIST as a frosted panel over the picture (was: pale cards on pink)
    cv = new(blur=3, zoom=1.12, warm=True)
    overlay(cv, gradient(W, H, 0.0, 1.0, 0.2, 0.35))
    pw = (W * 0.46) if land else (W - 2 * mx)
    px = mx if land else mx
    ph_ = 560 if land else 760
    py = (H - ph_) / 2 - (30 if land else 120)
    glass(cv, px, py, pw, ph_)
    shadowed(cv, px + 44, py + 36, "1500 to 500 BCE", "bold", 52 if land else 58)
    cv.rrect(px + 44, py + 110, 90, 8, 4, fill=ACC)
    items = ["Four Vedas: chants and hymns", "Caste system hardens", "Buddhism appears"]
    for i, it in enumerate(items):
        yy = py + 160 + i * (110 if land else 150)
        cv.ellipse(px + 44 + 30, yy + 36, 30, 30, fill=ACC if i == 2 else (255, 255, 255, 60))
        cv.text(px + 44 + 30, yy + 36, str(i + 1), "bold", 32, (20, 20, 30) if i == 2 else WHITE, anchor="mm")
        s, ls = cv.fit_text(it, "semibold", pw - 44 - 90 - 40, 100, 44 if land else 50, 28)
        for j, l in enumerate(ls[:2]):
            cv.text(px + 44 + 84, yy + 4 + j * s * 1.15, l, "semibold", s, WHITE if i == 2 else (255, 255, 255, 190))
    tiles["list_glass_panel"] = cv

    # 5. MAP full-bleed, subject country outlined, pins with labels, lower-third caption
    cv = Canvas(W, H, ss=1)
    cv.background(TH, 0.0, ambience=False)
    ov = 40
    spec = ('{"mode":"points","points":[{"name":"Delhi","label":"Capital"},{"name":"Mumbai","label":"Financial hub"},{"name":"Chennai"}],"focus":["India"]}')
    import json as _json
    from engine.scenes.elements import maps as MAPS
    props = MAPS.sanitize(_json.loads(spec))
    m = MD.build_model(MAPS._spec_key(props), W + 2 * ov, H + 2 * ov, 1.0 if land else fr.type_scale, land)
    n = MAPS._count(props)
    times = [1.0 + 0.5 * i for i in range(n)]
    MD.paint_frame(cv, m, TH, times, 6.0, 9.0, bottom, (-ov, -ov))
    overlay(cv, gradient(W, H, 0.62, 1.0, 0.0, 0.7))
    overlay(cv, gradient(W, H, 0.0, 0.18, 0.45, 0.0))
    shadowed(cv, mx, 70 if land else 110, "India", "bold", 70)
    cv.text(mx, (70 if land else 110) + 86, "Three cities, one subcontinent", "regular", 36, (225, 230, 240))
    tiles["map_full_bleed"] = cv

    th = 440 if land else 700
    tw = round(th * W / H)
    names = list(tiles)
    sheet = Image.new("RGB", (len(names) * (tw + 12) + 12, th + 44), (28, 28, 32))
    d = ImageDraw.Draw(sheet)
    for i, nme in enumerate(names):
        im = tiles[nme].to_rgb().resize((tw, th), Image.LANCZOS)
        im.save(os.path.join(out, f"after_{nme}_{aspect.replace(':', 'x')}.png"))
        sheet.paste(im, (12 + i * (tw + 12), 32))
        d.text((12 + i * (tw + 12), 10), nme, fill=(235, 235, 235))
    sheet.save(os.path.join(out, f"after_sheet_{aspect.replace(':', 'x')}.png"))
    print("ok", names)


make(sys.argv[1], sys.argv[2])
