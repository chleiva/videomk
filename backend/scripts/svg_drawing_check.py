#!/usr/bin/env python3
"""R386 trial: check, crop and package a drawing that Claude wrote as SVG, against the rules of the whiteboard object library (docs/SVG_TRIAL_R386.md).

A deterministic gate: no model, no network, USD 0. The SVG is an AUTHORING format; a library package (w/<id>.json) is built from it by `build_package`
with the builder's own vectoriser (scripts/whiteboard_proto/vectorize.mask_to_svg) so the engine reads it exactly like a traced drawing.

  svg_drawing_check.py check  a.svg b.svg ...     # exit 1 when any file has an ERROR (warnings are printed, never fail)
  svg_drawing_check.py crop   a.svg               # rewrite the viewBox to the tight box of the ink (margin = half a stroke + 6)
  svg_drawing_check.py package a.svg --out DIR    # library-format package JSON (needs numpy, Pillow, resvg_py, scipy, vtracer); NOT registered anywhere

The format (every rule below is a check; sizes are viewBox units; the library's own packages are 172..774 wide, 237..575 high, line 11..23):
  <svg xmlns viewBox="X Y W H">                  W, H in 160..800, larger side 300..800 (warning under 400), stroke-width / larger side 0.020..0.045
    <g id="fills">   0..6 closed shapes (path/circle/ellipse/rect), each data-fill="<colour name>"; at most 2 different colours
    <g id="ink" fill="none" stroke="#000" stroke-width="10..22" stroke-linecap="round" stroke-linejoin="round">
                     4..24 stroke elements (path/line/polyline/circle/ellipse/rect) IN DRAWING ORDER (the pen draws them in this order)
  path data: absolute M L H V C Q Z only, one subpath per path; no text, image, script, style, use, filter, gradient, animation, link, event attribute.
"""
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

MAX_BYTES = 12000
SIDE_RANGE = (160.0, 800.0)            # the library: 172..774 wide, 237..575 high
LONG_SIDE_RANGE = (300.0, 800.0)       # hard limits; under 400 is a warning (the library: larger side 416..774, median 529)
STROKE_RANGE = (10.0, 22.0)
RATIO_RANGE = (0.02, 0.045)            # line width / larger side: the library 0.0186..0.045, median 0.030; the engine rescales the line to one weight, a ratio outside this looks heavy or thin
INK_HARD = (4, 24)            # fewer or more is an error
INK_SOFT = (6, 20)            # outside this is a warning
MAX_FILLS = 6
MAX_FILL_COLOURS = 2
PALETTE = ("yellow", "orange", "red", "pink", "purple", "blue", "light_blue", "green", "brown", "grey")      # = spec.FILLS, the engine's pastel markers
MAX_SEGMENTS = 40             # drawing commands in one path
PEN_PER_SIDE = (1.5, 12.0)    # total pen length / larger side (the library: 2.0 to 9.5)
MIN_STROKE_LEN = 1.2          # an ink stroke is at least this many line widths long (no specks)
FILL_SHARE = (0.7, 1.0)       # the ink box covers at least this share of the larger side of the viewBox
CENTRE_TOL = 0.04             # ink box centre vs viewBox centre, share of the side
MARGIN_MIN_EXTRA = 0.0        # ink (edge of the line) must lie inside the viewBox
FORBIDDEN_TAGS = {"text", "tspan", "textpath", "image", "script", "style", "foreignobject", "use", "filter", "lineargradient", "radialgradient", "pattern", "mask",
                  "clippath", "marker", "symbol", "animate", "animatetransform", "animatemotion", "set", "a", "iframe", "switch", "metadata", "title", "desc"}
ALLOWED_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline"}
STROKE_TAGS = {"path", "circle", "ellipse", "rect", "line", "polyline"}
FILL_TAGS = {"path", "circle", "ellipse", "rect"}
ALLOWED_CMDS = set("MLHVCQZ")
NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
Pt = Tuple[float, float]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _f(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if math.isfinite(x) else default


# ----------------------------------------------------------------------------- geometry: elements -> sampled polylines
def _bez(p0: Pt, ctrl: List[Pt]) -> List[Pt]:
    pts = [p0] + ctrl
    n = max(6, int(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) / 4.0))
    out = []
    for i in range(1, n + 1):
        t = i / n
        q = pts
        while len(q) > 1:
            q = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(q, q[1:])]
        out.append(q[0])
    return out


def parse_path(d: str) -> Tuple[List[Pt], bool, int, List[str]]:
    """-> (sampled points, closed, drawing commands, problems). One subpath only; absolute M L H V C Q Z only."""
    problems: List[str] = []
    toks = re.findall(r"[A-Za-z]|" + NUM, d or "")
    if re.sub(r"[\s,]", "", re.sub(r"[A-Za-z]|" + NUM, "", d or "")):
        problems.append("path data has characters that are not commands or numbers")
    pts: List[Pt] = []
    closed, cmds, i, cur, start, cmd = False, 0, 0, (0.0, 0.0), (0.0, 0.0), ""
    subpaths = 0
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd not in ALLOWED_CMDS:
                problems.append(f"path command {cmd!r} not allowed (absolute M L H V C Q Z only)")
                return pts, closed, cmds, problems
            if cmd == "Z":
                closed = True
                cmds += 1
                cur = start
                continue
        elif not cmd:
            problems.append("path data does not start with a command")
            break
        need = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4}.get(cmd, 0)
        if closed and cmd != "M":
            problems.append("drawing after Z in the same path (one subpath per path)")
            break
        try:
            a = [float(x) for x in toks[i:i + need]]
        except ValueError:
            problems.append("path data is malformed")
            break
        if len(a) < need or any(re.match(r"[A-Za-z]", x) for x in toks[i:i + need]):
            problems.append(f"command {cmd} has too few numbers")
            break
        i += need
        cmds += 1
        if cmd == "M":
            subpaths += 1
            if subpaths > 1:
                problems.append("more than one subpath (M) in a path")
                break
            cur = start = (a[0], a[1])
            pts.append(cur)
            cmd = "L"           # further pairs after M are lines
        elif cmd == "L":
            cur = (a[0], a[1]); pts.append(cur)
        elif cmd == "H":
            cur = (a[0], cur[1]); pts.append(cur)
        elif cmd == "V":
            cur = (cur[0], a[0]); pts.append(cur)
        elif cmd == "C":
            pts += _bez(cur, [(a[0], a[1]), (a[2], a[3]), (a[4], a[5])]); cur = (a[4], a[5])
        elif cmd == "Q":
            pts += _bez(cur, [(a[0], a[1]), (a[2], a[3])]); cur = (a[2], a[3])
    if closed and pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts, closed, cmds, problems


def element_polyline(el: ET.Element) -> Tuple[List[Pt], bool, int, List[str]]:
    tag = _local(el.tag)
    g = lambda k, dflt=0.0: _f(el.get(k), dflt)    # noqa: E731
    if tag == "path":
        return parse_path(el.get("d", ""))
    if tag in ("circle", "ellipse"):
        cx, cy = g("cx"), g("cy")
        rx, ry = (g("r"), g("r")) if tag == "circle" else (g("rx"), g("ry"))
        if rx <= 0 or ry <= 0:
            return [], True, 1, [f"{tag} needs a positive radius"]
        n = max(24, int(2 * math.pi * max(rx, ry) / 4))
        return [(cx + rx * math.sin(2 * math.pi * k / n), cy - ry * math.cos(2 * math.pi * k / n)) for k in range(n + 1)], True, 1, []
    if tag == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        if w <= 0 or h <= 0:
            return [], True, 1, ["rect needs a positive width and height"]
        r = min(max(g("rx", g("ry")), 0.0), w / 2, h / 2)
        if r <= 0:
            return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], True, 1, []
        out: List[Pt] = []
        for (ccx, ccy, a0) in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for k in range(0, 11):
                a = math.radians(a0 + 9 * k)
                out.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
        out.append(out[0])
        return out, True, 1, []
    if tag == "line":
        return [(g("x1"), g("y1")), (g("x2"), g("y2"))], False, 1, []
    if tag == "polyline":
        nums = [float(x) for x in re.findall(NUM, el.get("points", ""))]
        pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        return pts, False, max(1, len(pts) - 1), ([] if len(pts) >= 2 else ["polyline needs at least 2 points"])
    return [], False, 0, [f"element <{tag}> is not allowed"]


def length(p: List[Pt]) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def _viewbox(root: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    nums = re.findall(NUM, root.get("viewBox", ""))
    if len(nums) != 4:
        return None
    return tuple(float(x) for x in nums)    # type: ignore[return-value]


# ----------------------------------------------------------------------------- the check
def parse(svg_text: str) -> Tuple[Optional[ET.Element], List[str]]:
    try:
        if re.search(r"<!DOCTYPE|<!ENTITY", svg_text, re.I):
            return None, ["DOCTYPE/ENTITY not allowed"]
        return ET.fromstring(svg_text), []
    except ET.ParseError as e:
        return None, [f"not well-formed XML: {e}"]


def inspect(svg_text: str) -> Dict[str, Any]:
    """The parsed drawing: {errors, warnings, vb, width, ink: [{pts, closed, cmds, el}], fills: [{pts, colour}], stats}. Errors are rule breaks."""
    errors: List[str] = []
    warnings: List[str] = []
    raw = svg_text.encode("utf-8")
    if len(raw) > MAX_BYTES:
        errors.append(f"file is {len(raw)} bytes (max {MAX_BYTES})")
    root, perr = parse(svg_text)
    out: Dict[str, Any] = {"errors": errors, "warnings": warnings, "ink": [], "fills": [], "vb": None, "width": None, "stats": {"bytes": len(raw)}}
    errors += perr
    if root is None:
        return out
    if _local(root.tag) != "svg":
        errors.append("root element is not <svg>")
        return out
    for el in root.iter():
        t = _local(el.tag)
        if t in FORBIDDEN_TAGS:
            errors.append(f"<{t}> is not allowed")
        elif t not in ALLOWED_TAGS:
            errors.append(f"<{t}> is not an allowed element")
        for k, v in el.attrib.items():
            kl = _local(k)
            if kl.startswith("on"):
                errors.append(f"event attribute {kl} not allowed")
            if kl in ("href", "src") or "url(" in v.lower() or "javascript:" in v.lower() or "data:" in v.lower():
                errors.append(f"reference or url in attribute {kl} not allowed")
            if kl in ("transform", "style", "class", "filter", "opacity", "fill-opacity", "stroke-opacity", "stroke-dasharray"):
                errors.append(f"attribute {kl} not allowed (draw in final coordinates, flat colours, solid lines)")
    vb = _viewbox(root)
    if vb is None:
        errors.append("viewBox missing or not 4 numbers")
        return out
    out["vb"] = vb
    x0, y0, W, H = vb
    if not (SIDE_RANGE[0] <= W <= SIDE_RANGE[1] and SIDE_RANGE[0] <= H <= SIDE_RANGE[1]):
        errors.append(f"viewBox {W:g}x{H:g}: each side must be {SIDE_RANGE[0]:g}..{SIDE_RANGE[1]:g}")
    if not (LONG_SIDE_RANGE[0] <= max(W, H) <= LONG_SIDE_RANGE[1]):
        errors.append(f"larger viewBox side {max(W, H):g} must be {LONG_SIDE_RANGE[0]:g}..{LONG_SIDE_RANGE[1]:g}")
    if W > 0 and H > 0 and max(W, H) < 400 <= LONG_SIDE_RANGE[1] and LONG_SIDE_RANGE[0] <= max(W, H):
        warnings.append(f"larger side {max(W, H):g} is under 400 (the library's smallest is 416): draw bigger")
    groups = {g.get("id"): g for g in root if _local(g.tag) == "g"}
    stray = [_local(c.tag) for c in root if _local(c.tag) != "g"]
    if stray:
        errors.append("elements outside the two groups: " + ", ".join(stray))
    if "ink" not in groups:
        errors.append('missing <g id="ink">')
        return out
    extra = set(groups) - {"ink", "fills"}
    if extra:
        errors.append(f"unknown groups {sorted(x or '' for x in extra)}")
    ink_g = groups["ink"]
    sw = _f(ink_g.get("stroke-width"), -1)
    out["width"] = sw
    if not (STROKE_RANGE[0] <= sw <= STROKE_RANGE[1]):
        errors.append(f"ink stroke-width {ink_g.get('stroke-width')} must be {STROKE_RANGE[0]:g}..{STROKE_RANGE[1]:g}")
    if (ink_g.get("fill") or "").lower() != "none":
        errors.append('ink group must have fill="none"')
    if (ink_g.get("stroke") or "").lower() not in ("#000", "#000000", "black"):
        errors.append('ink group stroke must be #000')
    if ink_g.get("stroke-linecap") != "round" or ink_g.get("stroke-linejoin") != "round":
        errors.append('ink group needs stroke-linecap="round" and stroke-linejoin="round"')
    sw = sw if sw > 0 else 17.0
    if not (RATIO_RANGE[0] <= sw / max(W, H) <= RATIO_RANGE[1]):
        errors.append(f"stroke-width / larger side = {sw / max(W, H):.3f} (must be {RATIO_RANGE[0]}..{RATIO_RANGE[1]})")
    ink_els = [e for e in ink_g]
    if not (INK_HARD[0] <= len(ink_els) <= INK_HARD[1]):
        errors.append(f"{len(ink_els)} ink strokes (must be {INK_HARD[0]}..{INK_HARD[1]})")
    elif not (INK_SOFT[0] <= len(ink_els) <= INK_SOFT[1]):
        warnings.append(f"{len(ink_els)} ink strokes (the target is {INK_SOFT[0]}..{INK_SOFT[1]})")
    seen = set()
    pen = 0.0
    allp: List[Pt] = []
    for i, el in enumerate(ink_els):
        t = _local(el.tag)
        if t not in STROKE_TAGS:
            errors.append(f"ink stroke {i + 1}: <{t}> not allowed")
            continue
        for bad in ("stroke-width", "stroke", "fill", "stroke-linecap", "stroke-linejoin"):
            if el.get(bad) is not None:
                errors.append(f"ink stroke {i + 1}: own {bad} not allowed (set it once on the group)")
        pts, closed, cmds, prob = element_polyline(el)
        errors += [f"ink stroke {i + 1}: {p}" for p in prob]
        if len(pts) < 2:
            continue
        if cmds > MAX_SEGMENTS:
            errors.append(f"ink stroke {i + 1}: {cmds} commands (max {MAX_SEGMENTS}): split or simplify")
        L = length(pts)
        if L < MIN_STROKE_LEN * sw:
            errors.append(f"ink stroke {i + 1}: only {L:.0f} long (a speck; minimum {MIN_STROKE_LEN * sw:.0f})")
        key = tuple(round(c) for p in pts[::max(1, len(pts) // 6)] for c in p)
        if key in seen:
            errors.append(f"ink stroke {i + 1}: duplicates another stroke")
        seen.add(key)
        pen += L
        allp += pts
        out["ink"].append({"pts": pts, "closed": closed, "cmds": cmds, "el": el})
    fills_g = groups.get("fills")
    colours = set()
    if fills_g is not None:
        if fills_g.get("fill") or fills_g.get("stroke"):
            errors.append("the fills group takes no fill or stroke of its own (each shape names data-fill)")
        fe = [e for e in fills_g]
        if len(fe) > MAX_FILLS:
            errors.append(f"{len(fe)} fill shapes (max {MAX_FILLS})")
        for i, el in enumerate(fe):
            t = _local(el.tag)
            if t not in FILL_TAGS:
                errors.append(f"fill {i + 1}: <{t}> not allowed")
                continue
            c = el.get("data-fill")
            if c not in PALETTE:
                errors.append(f"fill {i + 1}: data-fill {c!r} not in {list(PALETTE)}")
            else:
                colours.add(c)
            for bad in ("stroke", "stroke-width", "fill"):
                if el.get(bad) is not None:
                    errors.append(f"fill {i + 1}: own {bad} not allowed")
            pts, closed, cmds, prob = element_polyline(el)
            errors += [f"fill {i + 1}: {p}" for p in prob]
            if pts and not closed:
                errors.append(f"fill {i + 1}: a fill shape must be closed (Z)")
            if len(pts) >= 3:
                out["fills"].append({"pts": pts, "colour": c})
                allp += pts
        if len(colours) > MAX_FILL_COLOURS:
            errors.append(f"{len(colours)} fill colours (max {MAX_FILL_COLOURS}: two markers, like a teacher)")
    if out["ink"]:
        ip = [p for s in out["ink"] for p in s["pts"]]
        xs, ys = [p[0] for p in ip], [p[1] for p in ip]
        h = sw / 2.0
        bx0, by0, bx1, by1 = min(xs) - h, min(ys) - h, max(xs) + h, max(ys) + h
        out["stats"].update({"ink_box": [round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)]})
        if bx0 < x0 - 0.5 or by0 < y0 - 0.5 or bx1 > x0 + W + 0.5 or by1 > y0 + H + 0.5:
            errors.append("ink (with half the line width) leaves the viewBox; run `crop`")
        else:
            cov = max(bx1 - bx0, by1 - by0) / max(W, H)
            if cov < FILL_SHARE[0]:
                errors.append(f"ink covers only {cov:.0%} of the viewBox's larger side (tight-crop the drawing: `crop`)")
            if abs((bx0 + bx1) / 2 - (x0 + W / 2)) > CENTRE_TOL * W or abs((by0 + by1) / 2 - (y0 + H / 2)) > CENTRE_TOL * H:
                errors.append("drawing is not centred in its viewBox (`crop` fixes it)")
        allx = [p[0] for p in allp]
        ally = [p[1] for p in allp]
        if min(allx) < x0 - 0.5 or max(allx) > x0 + W + 0.5 or min(ally) < y0 - 0.5 or max(ally) > y0 + H + 0.5:
            errors.append("a shape (fills included) lies outside the viewBox")
        ratio = pen / max(W, H)
        out["stats"].update({"pen_length": round(pen, 1), "pen_per_side": round(ratio, 2)})
        if not (PEN_PER_SIDE[0] <= ratio <= PEN_PER_SIDE[1]):
            errors.append(f"pen length is {ratio:.1f}x the larger side (must be {PEN_PER_SIDE[0]:g}..{PEN_PER_SIDE[1]:g}: too empty or too busy)")
    out["stats"].update({"ink_strokes": len(ink_els), "fills": len(out["fills"]), "fill_colours": sorted(colours), "stroke_width": sw})
    return out


def check(svg_text: str) -> Dict[str, Any]:
    r = inspect(svg_text)
    return {"ok": not r["errors"], "errors": r["errors"], "warnings": r["warnings"], "stats": r["stats"]}


def crop(svg_text: str) -> str:
    """The same drawing with a tight viewBox (margin = half a stroke + 6), the larger side at most 800."""
    r = inspect(svg_text)
    if not r["ink"] or not r["width"] or r["width"] <= 0:
        raise ValueError("nothing to crop")
    ip = [p for s in r["ink"] for p in s["pts"]] + [p for f in r["fills"] for p in f["pts"]]
    m = r["width"] / 2.0 + 6.0
    x0, y0 = min(p[0] for p in ip) - m, min(p[1] for p in ip) - m
    x1, y1 = max(p[0] for p in ip) + m, max(p[1] for p in ip) + m
    vb = f"{x0:.1f} {y0:.1f} {x1 - x0:.1f} {y1 - y0:.1f}"
    return re.sub(r'viewBox="[^"]*"', f'viewBox="{vb}"', svg_text, count=1)


# ----------------------------------------------------------------------------- packaging (engine-side format)
def _polys_to_alpha(polys, width: float, W: float, H: float, scale: float, seed: int, wobble: float):
    """The pen path (a little hand wobble, `wobble` units, so ruler-straight vector lines read as marker lines like the traced library) and its ink as an alpha image."""
    from engine.whiteboard import core
    import numpy as np

    out = []
    for i, p in enumerate(polys):
        a = core.resample(np.asarray(p, np.float64), max(1.0, width * 0.22))
        if wobble > 0 and len(a) > 4:
            step = max(1.0, length(p) / len(a))
            n = core.noise(len(a), seed + 13 * i, period=max(8.0, 70.0 / step))
            tang = np.gradient(a, axis=0)
            nrm = np.stack([-tang[:, 1], tang[:, 0]], 1)
            nrm /= (np.hypot(nrm[:, 0], nrm[:, 1])[:, None] + 1e-9)
            closed = bool(np.hypot(*(a[0] - a[-1])) < 0.5)
            a = a + nrm * (wobble * n)[:, None]
            if closed:
                a[-1] = a[0]
        out.append(a)
    frag = "".join(core.stroke_svg(a, width, seed + 7 * i, pressure=0.04, taper=0.0) for i, a in enumerate(out))
    return core.svg_alpha(frag, W, H, scale), out


def build_package(svg_text: str, oid: str, meta: Optional[Dict[str, Any]] = None, wobble: float = 1.1, seed: int = 11) -> Dict[str, Any]:
    """A library package (the format of w/<id>.json) from a CHECKED drawing. The outline is the stroked paths traced to filled shapes by the library builder's own
    vectoriser; the strokes are the pen path in drawing order; fills are the shape masks. Raises ValueError on a drawing that fails the check."""
    import numpy as np

    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "lambdas"))
    sys.path.insert(0, os.path.join(here, "whiteboard_proto"))
    import vectorize as vz                    # noqa: E402  (the library builder's code, not a copy)
    from engine.whiteboard import core        # noqa: E402

    r = inspect(svg_text)
    if r["errors"]:
        raise ValueError("; ".join(r["errors"]))
    x0, y0, W, H = r["vb"]
    ratio = 520.0 / max(W, H)          # package units: the library's drawings are about 520 on the larger side; the line is the same share of the drawing as in the SVG
    Wp, Hp, wp = W * ratio, H * ratio, r["width"] * ratio
    sh = lambda p: (np.asarray(p, np.float64) - np.array([x0, y0])) * ratio    # noqa: E731
    polys = [sh(s["pts"]) for s in r["ink"]]
    alpha, pen = _polys_to_alpha(polys, wp, Wp, Hp, 1.0, seed, wobble)
    strokes = [core.resample(a, 3.0) for a in pen]
    fills, colours = [], []
    for f in r["fills"]:
        d = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in sh(f["pts"])) + " Z"
        fa = core.svg_alpha(f'<path d="{d}" fill="#000"/>', Wp, Hp, 1.0)
        fills.append(vz.mask_to_svg(fa, up=2, speckle=16))
        colours.append(f["colour"])
    wi, hi = int(round(Wp)), int(round(Hp))
    pkg = {"id": oid, "category": (meta or {}).get("category", "trial"), "what": (meta or {}).get("what", oid.replace("_", " ")), "w": wi, "h": hi, "width": round(wp, 2),
           "ink": vz.mask_to_svg(alpha), "fills": fills, "fill_colours": colours, "strokes": [s.round(2).tolist() for s in strokes],
           "pen_length": round(sum(length(s.tolist()) for s in strokes), 1), "meta": meta or {}, "provenance": {"source": "svg written by Claude (R386 trial)", "gate": "svg_drawing_check"}}
    return pkg


def main(argv: List[str]) -> int:
    if len(argv) < 2 or argv[1] not in ("check", "crop", "package"):
        print(__doc__)
        return 2
    cmd, args = argv[1], argv[2:]
    if cmd == "check":
        bad = 0
        for f in args:
            r = check(open(f, encoding="utf-8").read())
            print(("PASS " if r["ok"] else "FAIL ") + os.path.basename(f), json.dumps(r["stats"]))
            for m in r["errors"]:
                print("   ERROR  ", m)
            for m in r["warnings"]:
                print("   warning", m)
            bad += 0 if r["ok"] else 1
        return 1 if bad else 0
    if cmd == "crop":
        for f in args:
            new = crop(open(f, encoding="utf-8").read())      # read and check first: a failing file is never truncated
            open(f, "w", encoding="utf-8").write(new)
            print("cropped", f)
        return 0
    out = "."
    if "--out" in args:
        k = args.index("--out")
        out = args[k + 1]
        args = args[:k] + args[k + 2:]
    os.makedirs(out, exist_ok=True)
    for f in args:
        oid = re.sub(r"[^a-z0-9_]", "_", os.path.splitext(os.path.basename(f))[0].lower())
        pkg = build_package(open(f, encoding="utf-8").read(), oid)
        json.dump(pkg, open(os.path.join(out, oid + ".json"), "w"))
        print("wrote", os.path.join(out, oid + ".json"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
