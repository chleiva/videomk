"""R514 (docs/SCENE_OVERFLOW_R514.md): the overflow audit of every scene kind that lays out text in boxes. Deterministic, no model, no network: USD 0.

Every (kind, shape, item count, word set) is rendered with the real `Renderer` at 720p, one frame after every item has been revealed, while Canvas.text and the icon painter are recorded.
What is measured on the recorded draw calls (design units, the real font's ink box):

  outside     a text's ink box leaves the content box of the frame (Frame.box: the side margins and the line above the caption band) by more than TOL px
  text_over   two different texts overlap (ink boxes, less 2 px) - this is how a number badge printed on a word is caught ('1Amazon')
  icon_over   a text overlaps an icon or number tile drawn by the icon painter
  hyphen      a word shorter than 12 characters of the content was cut with a hyphen ('Mi- cr- os- oft')
  tiny        a text of the content drawn below MIN_READABLE_PX

Ghost layers (alpha < 0.25: watermark-like numerals, empty-slot previews) and the caption band itself are left out. The kind-specific planners have their own guards (diagram_fit.check_plan,
_step_cards.verify, flow_v2 text rects): this audit is the shared, kind-blind net under all of them.

  python backend/tests/scene_overflow_audit.py            (prints the whole table; --kinds diagram_star,steps to narrow)
"""
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

ASPECTS = ("16:9", "9:16", "1:1", "4:5")
COUNTS = (2, 3, 4, 5, 6, 8)
SHORT = ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic", "Nvidia", "Mistral"]
LONG = ["Constantinople", "Donaudampfschifffahrt", "Internationalisation", "Bundesverfassungsgericht", "Telecommunications", "Krankenversicherung", "Rechtsschutzversicherung",
        "Mediterranean"]
WORDSETS = {"short": SHORT, "long": LONG}
TOL = 2.0
SHORT_WORD = 12          # a word shorter than this is never cut with a hyphen (owner, 4 Dec 2026)
DUR = 8.0


def _cues(n: int) -> List[float]:
    return [round(0.4 + 0.5 * i, 2) for i in range(n)]


def props_for(kind: str, n: int, words: List[str]) -> Optional[Tuple[str, Dict[str, Any]]]:
    """(scene type, raw props as a director would send them) for this kind with n items, or None when the kind does not take n items."""
    w = (words * 2)[:n]
    if kind.startswith("bullets_"):
        return "bullets", {"heading": "Who signed the warning", "items": w, "style": kind.split("_", 1)[1], "accent": "indigo", "cues": _cues(n)}
    if kind in ("diagram_star", "diagram_star_v2"):
        nodes = [{"id": "n%d" % i, "label": x} for i, x in enumerate(w)] + [{"id": "hub", "label": "AI threatens encryption"}]   # n sources and the hub (the sanitizer keeps 8 nodes)
        p = {"title": "A rare joint warning on encryption", "nodes": nodes, "edges": [[x["id"], "hub"] for x in nodes[:-1]], "style": "cards", "accent": "indigo", "cues": _cues(len(nodes))}
        if kind.endswith("_v2"):
            p["flow_v2"] = {"st": "editorial"}
        return "diagram", p
    if kind in ("diagram_chain", "diagram_chain_v2"):
        nodes = [{"id": "n%d" % i, "label": x} for i, x in enumerate(w)]
        p = {"title": "One step after another", "nodes": nodes, "edges": [[nodes[i]["id"], nodes[i + 1]["id"]] for i in range(n - 1)], "style": "cards", "accent": "teal", "cues": _cues(n)}
        if kind.endswith("_v2"):
            p["flow_v2"] = {"st": "editorial"}
        return "diagram", p
    if kind == "timeline":
        return "timeline", {"title": "Who said what", "events": [{"date": str(1990 + 3 * i), "label": x} for i, x in enumerate(w)], "cues": _cues(n)}
    if kind == "steps":
        return "steps", {"title": "How it happened", "steps": [{"label": x} for x in w], "cues": _cues(n)}
    if kind == "steps_detail":
        return "steps", {"title": "How it happened", "steps": [{"label": x, "detail": "%s signed the joint letter" % x} for x in w], "cues": _cues(n)}
    if kind == "checklist":
        return "checklist", {"heading": "Before you travel", "items": w, "cues": _cues(n)}
    if kind == "icons":
        return "icons", {"title": "Who is in", "items": [{"icon": "star", "label": x} for x in w], "cues": _cues(n)}
    if kind == "ranking":
        return "ranking", {"title": "Largest by value", "items": [{"label": x, "value": "%dB" % (900 - 50 * i)} for i, x in enumerate(w)], "cues": _cues(n)}
    if kind == "funnel":
        return "funnel", {"title": "From visit to sale", "stages": [{"label": x, "value": str(10000 // (i + 1))} for i, x in enumerate(w)], "cues": _cues(n)}
    if kind == "versus":
        return "versus", {"a": {"name": w[0], "tagline": "First side"}, "b": {"name": w[1 % len(w)], "tagline": "Second side"},
                          "rows": [{"label": x, "a": x, "b": w[(i + 1) % len(w)]} for i, x in enumerate(w)], "cues": _cues(n)}
    return None


KINDS = ("bullets_rail", "bullets_spotlight", "bullets_icons", "bullets_cards", "bullets_keywords", "diagram_star", "diagram_star_v2", "diagram_chain", "diagram_chain_v2", "timeline", "steps",
         "steps_detail", "checklist", "icons", "ranking", "funnel", "versus")


def sanitize(stype: str, p: Dict[str, Any]) -> Dict[str, Any]:
    from engine.plan import sanitize_props
    from engine.scenes import registry
    registry.load_all()
    cues = p.get("cues")
    v2 = p.get("flow_v2")
    if stype in registry.ELEMENTS:
        out = registry.ELEMENTS[stype].sanitize(dict(p))
    else:
        out = sanitize_props(stype, dict(p))
    if cues and "cues" not in out:
        out["cues"] = cues
    if v2:
        out["flow_v2"] = v2
    return out


class _Rec:
    """Records Canvas.text and the icon painter while one frame is drawn."""

    def __init__(self):
        self.texts: List[Dict[str, Any]] = []
        self.icons: List[Tuple[float, float, float, float]] = []
        self.on = False

    def __enter__(self):
        from engine import canvas as C
        from engine.scenes.elements import _pm_icons as I
        self._text, self._icon = C.Canvas.text, I.draw_icon
        rec = self

        def text(cv, x, y, s, weight="regular", size=40, fill=(255, 255, 255, 255), anchor="la", dy=0.0):
            if rec.on and s:
                a = (fill[3] if len(fill) == 4 else 255) / 255.0
                from engine import script_text
                t = script_text.to_plain(s)
                f = cv.font(weight, size)
                l, tp, r, b = f.getbbox(t, anchor=anchor)
                ss = cv.ss
                rec.texts.append({"s": t, "size": size, "a": a, "box": (x + l / ss, y + dy + tp / ss, x + r / ss, y + dy + b / ss)})
            return rec._text(cv, x, y, s, weight, size, fill, anchor, dy)

        def draw_icon(cv, cx, cy, name, size, *a, **k):
            if rec.on:
                rec.icons.append((cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2))
            return rec._icon(cv, cx, cy, name, size, *a, **k)

        C.Canvas.text = text
        I.draw_icon = draw_icon
        return self

    def __exit__(self, *exc):
        from engine import canvas as C
        from engine.scenes.elements import _pm_icons as I
        C.Canvas.text, I.draw_icon = self._text, self._icon


def _hit(a, b, shrink: float = 2.0) -> bool:
    return a[0] + shrink < b[2] - shrink and b[0] + shrink < a[2] - shrink and a[1] + shrink < b[3] - shrink and b[1] + shrink < a[3] - shrink


def measure(stype: str, props: Dict[str, Any], aspect: str, words: List[str]) -> Dict[str, Any]:
    """Render one frame after the last reveal and return {problems: [...], ...}."""
    from engine.frame import MIN_READABLE_PX, Frame
    from engine.renderer import Renderer, release_caches

    release_caches()
    fr = Frame.parse(aspect, "720p")
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "720p"}, "theme": "paper", "duration": DUR, "captions": True, "mood": "calm",
          "scenes": [{"id": "s0", "type": stype, "start": 0.0, "duration": DUR, "props": props, "words": [], "cues": props.get("cues") or [], "transition": "fade"}]}
    r = Renderer(tl, image_loader=lambda k: None)
    box = fr.box(True)
    with _Rec() as rec:
        rec.on = True
        r.frame_at(DUR * 0.85)
    texts = [t for t in rec.texts if t["a"] >= 0.25]
    probs: List[str] = []
    x0, y0, x1, y1 = box
    for t in texts:
        b = t["box"]
        if b[0] < x0 - TOL or b[2] > x1 + TOL or b[3] > y1 + TOL or b[1] < 0:
            probs.append("outside:%r" % t["s"][:24])
    seen = []
    for i, t in enumerate(texts):
        for u in texts[i + 1:]:
            if t["s"] == u["s"] and abs(t["box"][0] - u["box"][0]) < 8 and abs(t["box"][1] - u["box"][1]) < 8:
                continue   # the same text drawn twice in place (a lit layer over the plain one)
            if _hit(t["box"], u["box"]):
                key = tuple(sorted((t["s"][:16], u["s"][:16])))
                if key not in seen:
                    seen.append(key)
                    probs.append("text_over:%r/%r" % key)
        for ib in rec.icons:
            if _hit(t["box"], ib, 3.0):
                probs.append("icon_over:%r" % t["s"][:24])
                break
    content = set(words)
    for t in texts:
        s = t["s"].strip()
        if s.endswith("-") and len(s) > 1 and s[-2].isalpha():
            frag = s.split()[-1].rstrip("-")
            if any(wd.startswith(frag) and len(wd) < SHORT_WORD for wd in content):
                probs.append("hyphen:%r" % s)
        if t["size"] < MIN_READABLE_PX - 0.5 and any(wd in t["s"] for wd in content):
            probs.append("tiny:%r@%.0f" % (t["s"][:16], t["size"]))
    return {"problems": sorted(set(probs)), "n_texts": len(texts)}


def run(kinds=KINDS, aspects=ASPECTS, counts=COUNTS, wordsets=("short", "long")) -> List[Dict[str, Any]]:
    out = []
    for kind in kinds:
        for ws in wordsets:
            for n in counts:
                spec = props_for(kind, n, WORDSETS[ws])
                if spec is None:
                    continue
                stype, raw = spec
                try:
                    props = sanitize(stype, raw)
                except ValueError as e:
                    out.append({"kind": kind, "words": ws, "n": n, "aspect": "*", "problems": [], "skipped": "sanitize: %s" % e})   # the kind does not take n items: nothing is drawn
                    continue
                n_eff = len(props.get("items") or props.get("nodes") or props.get("events") or props.get("steps") or props.get("stages") or props.get("rows") or [])
                for aspect in aspects:
                    res = measure(stype, props, aspect, WORDSETS[ws])
                    out.append({"kind": kind, "words": ws, "n": n, "n_drawn": n_eff, "aspect": aspect, "problems": res["problems"]})
    return out


if __name__ == "__main__":
    import argparse
    import logging
    logging.disable(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    ks = tuple(k for k in a.kinds.split(",") if k) or KINDS
    rows = run(ks)
    bad = [r for r in rows if r["problems"]]
    for r in rows:
        if r["problems"]:
            print("%-18s %-5s n=%d(%s) %-5s %s" % (r["kind"], r["words"], r["n"], r.get("n_drawn", "-"), r["aspect"], "; ".join(r["problems"])[:220]))
    print("combos %d, failing %d" % (len(rows), len(bad)))
    if a.json:
        json.dump(rows, open(a.json, "w"), indent=0)
