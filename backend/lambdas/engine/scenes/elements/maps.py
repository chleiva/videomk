"""The `map` element: places on a map drawn from Natural Earth in the video's theme. One element, five modes (focus, regions, points, route, arcs).

The director gives names, never coordinates. `prepare` (beat stage, with network) resolves every name (offline from the bundled data, then Wikidata for landmarks and small
towns) and raises when a place cannot be resolved with confidence, so the beat becomes a title card; `draw` is pure and offline. See docs/MAPS.md.
"""
import json
import math
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from ...easing import reveal_times
from ..registry import Element, PrepareCtx
from . import _mapdraw as MD
from . import _resolve as R

MODES = ("focus", "regions", "points", "route", "arcs")
MAX_NAME = 60
_LIMITS = {"focus": 4, "regions": 12, "points": 8, "stops": 8, "arcs": 8}
WD_BUDGET_S = 20.0           # all Wikidata lookups of one map together
WD_MAX_LOOKUPS = 8


def _s(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f‪-‮⁦-⁩]", " ", str(v if v is not None else ""))).strip()[:n]


def _names(v: Any, hi: int, dedupe: bool = True) -> List[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    out: List[str] = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("name") or x.get("place")
        n = _s(x, MAX_NAME)
        if n and not (dedupe and n.lower() in {o.lower() for o in out}):
            out.append(n)
    return out[:hi]


def _points(v: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if not isinstance(v, (list, tuple)):
        return out
    for x in v:
        name, label = "", ""
        if isinstance(x, dict):
            name, label = _s(x.get("name") or x.get("place"), MAX_NAME), _s(x.get("label"), 28)
        elif isinstance(x, (list, tuple)) and x:
            name, label = _s(x[0], MAX_NAME), _s(x[1], 28) if len(x) > 1 else ""
        else:
            name = _s(x, MAX_NAME)
        if name and name.lower() not in {p["name"].lower() for p in out}:
            out.append({"name": name, "label": label} if label else {"name": name})
    return out[:_LIMITS["points"]]


def _arcs(v: Any) -> List[List[str]]:
    out: List[List[str]] = []
    if not isinstance(v, (list, tuple)):
        return out
    for x in v:
        if isinstance(x, dict):
            a, b, lab = x.get("from"), x.get("to"), x.get("label")
        elif isinstance(x, (list, tuple)) and len(x) >= 2:
            a, b, lab = x[0], x[1], (x[2] if len(x) > 2 else "")
        else:
            continue
        a, b, lab = _s(a, MAX_NAME), _s(b, MAX_NAME), _s(lab, 22)
        if a and b and a.lower() != b.lower():
            out.append([a, b, lab] if lab else [a, b])
    return out[:_LIMITS["arcs"]]


def _resolved(v: Any) -> Dict[str, Dict[str, Any]]:
    """The patch `prepare` stored: only well-formed entities survive."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(v, dict):
        return out
    for k, e in list(v.items())[:100]:
        if not isinstance(k, str) or len(k) > 90 or not isinstance(e, dict):
            continue
        t = e.get("t")
        try:
            if t in ("country", "admin1") and isinstance(e.get("id"), str) and len(e["id"]) <= 24:
                out[k] = {"t": t, "id": e["id"], "n": _s(e.get("n"), 60)}
                if t == "admin1" and isinstance(e.get("c"), str):
                    out[k]["c"] = e["c"][:8]
            elif t == "point" and -90 <= float(e["lat"]) <= 90 and -180 <= float(e["lon"]) <= 180:
                out[k] = {"t": "point", "lon": round(float(e["lon"]), 5), "lat": round(float(e["lat"]), 5), "n": _s(e.get("n"), 60), "s": _s(e.get("s"), 10)}
            elif t == "frame" and isinstance(e.get("box"), (list, tuple)) and len(e["box"]) == 4:
                box = [round(float(b), 3) for b in e["box"]]
                if all(math.isfinite(b) for b in box):
                    out[k] = {"t": "frame", "box": box, "n": _s(e.get("n"), 60)}
                    pin = e.get("pin")
                    if isinstance(pin, (list, tuple)) and len(pin) == 2 and -180 <= float(pin[0]) <= 180 and -90 <= float(pin[1]) <= 90:
                        out[k]["pin"] = [round(float(pin[0]), 4), round(float(pin[1]), 4)]
        except (KeyError, TypeError, ValueError):
            continue
    return out


def sanitize(props: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(props, dict):
        raise ValueError("map props must be an object")
    mode = _s(props.get("mode"), 12).lower()
    if mode not in MODES:
        mode = next((m for m, key in (("route", "stops"), ("arcs", "arcs"), ("regions", "regions"), ("points", "points"), ("focus", "focus")) if props.get(key)), "")
    if mode not in MODES:
        raise ValueError("map needs a mode and places")
    out: Dict[str, Any] = {"mode": mode}
    title, caption = _s(props.get("title"), 50), _s(props.get("caption"), 60)
    if title:
        out["title"] = title
    if caption:
        out["caption"] = caption
    focus = _names(props.get("focus"), _LIMITS["focus"])
    if mode == "focus":
        if not focus:
            raise ValueError("focus needs 1-4 places")
        out["focus"] = focus
    else:
        if focus:
            out["focus"] = focus
        if mode == "regions":
            regions = _names(props.get("regions"), _LIMITS["regions"])
            if not regions:
                raise ValueError("regions needs at least one name")
            out["regions"] = regions
        elif mode == "points":
            pts = _points(props.get("points"))
            if not pts:
                raise ValueError("points needs at least one place")
            out["points"] = pts
        elif mode == "route":
            stops = _names(props.get("stops"), _LIMITS["stops"], dedupe=False)
            if len(stops) < 2:
                raise ValueError("route needs at least two stops")
            out["stops"] = stops
        else:
            arcs = _arcs(props.get("arcs"))
            if not arcs:
                raise ValueError("arcs needs at least one [from, to]")
            out["arcs"] = arcs
    cues = props.get("cues")
    if isinstance(cues, (list, tuple)):
        c = []
        for x in cues[:24]:
            try:
                f = float(x)
            except (TypeError, ValueError):
                continue
            if math.isfinite(f) and 0 <= f <= 3600:
                c.append(round(f, 3))
        if c:
            out["cues"] = c
    res = _resolved(props.get("resolved"))
    if res:
        out["resolved"] = res
    if props.get("v2") is True:     # R425 (maps v2): the full-bleed map with the camera, labels and layers of docs/MAPS_V2_R425.md. Written by the knob `maps_v2_on`; absent = the card of before, byte for byte
        out["v2"] = True
    return out


# ----------------------------------------------------------------------------- names, roles, anchors
def needed(props: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(role, name) for every place the scene draws, in order, without repeats."""
    mode = props["mode"]
    out: List[Tuple[str, str]] = []
    if mode == "regions":
        out += [("shape", n) for n in props["regions"]]
    if mode == "points":
        out += [("point", p["name"]) for p in props["points"]]
    if mode == "route":
        out += [("point", n) for n in props["stops"]]
    if mode == "arcs":
        for a in props["arcs"]:
            out += [("point", a[0]), ("point", a[1])]
    out += [("any", n) for n in props.get("focus", [])]
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def anchors(props: Dict[str, Any]) -> List[str]:
    """Texts whose mention in the narration reveals each part, in order (the engine writes the times to props['cues'])."""
    mode = props.get("mode")
    if mode == "regions":
        return list(props.get("regions", []))
    if mode == "points":
        return [p["name"] for p in props.get("points", [])]
    if mode == "route":
        return list(props.get("stops", []))
    if mode == "arcs":
        return [a[1] for a in props.get("arcs", [])]
    if mode == "focus" and len(props.get("focus", [])) > 1:
        return list(props["focus"])
    return []


def _count(props: Dict[str, Any]) -> int:
    return max(1, len(anchors(props)))


def cues(props: Dict[str, Any], dur: float) -> List[float]:
    if not anchors(props):
        return [min(dur, 0.45)]
    return [min(dur, c) for c in reveal_times(_count(props), dur, props.get("cues"), first=0.14, last=0.70)]


def _spec_key(props: Dict[str, Any], note: str = "") -> str:
    """What the drawing depends on, as a stable string (the cache key of the projected model)."""
    spec: Dict[str, Any] = {"mode": props["mode"], "title": props.get("title", ""), "caption": props.get("caption", ""), "focus": props.get("focus", [])}
    for k in ("regions", "stops", "arcs"):
        if k in props:
            spec[k] = props[k]
    if "points" in props:
        spec["points"] = [[p["name"], p.get("label", "")] for p in props["points"]]
    keys = {MD.entity_key(role, n) for role, n in needed(props)}
    spec["resolved"] = {k: v for k, v in (props.get("resolved") or {}).items() if k in keys}
    if props.get("v2") is True:
        spec["v2"] = 1
        if props.get("sea"):   # R492 (4): the legs of a sea route that are drawn by sea (engine/qa_defects_r492.map_fix writes them at timeline time; absent: the key is what it was)
            spec["sea"] = props["sea"]
    if note:   # R447: the footnote in the video's language is part of what the drawing depends on (only with the knob on: every other key is what it was)
        spec["note"] = note
    return json.dumps(spec, sort_keys=True, ensure_ascii=False)


def _note(ctx) -> str:
    """R447: the footnote of a map with regions in the video's language ("" = the English one as always, and no change to the cache key)."""
    from ... import scene_i18n
    lang = getattr(ctx, "scene_lang", "")
    return scene_i18n.text("borders", lang) if lang and lang != "en" else ""


def draw(cv, props, lt, dur, theme, ctx) -> None:
    if props.get("v2") is True:
        return _draw_v2(cv, props, lt, dur, theme, ctx)
    fr = ctx.frame
    pw, ph = MD.panel_size(ctx.bottom, fr, ctx.box)
    k = 1.0 if fr.landscape else fr.type_scale
    m = MD.build_model(_spec_key(props, _note(ctx)), pw, ph, k, fr.landscape)
    times = [min(dur, c) for c in (reveal_times(_count(props), dur, props.get("cues"), first=0.14, last=0.70) if anchors(props) else [0.45])]
    MD.paint_frame(cv, m, theme, times, lt, dur, ctx.bottom, MD.panel_origin(fr, ctx.box))


def _draw_v2(cv, props, lt, dur, theme, ctx) -> None:
    """The v2 map (engine/scenes/elements/_mapdraw2.py). A map with nothing it can draw never shows an empty world: it draws the card the old fallback would (and counts and logs it)."""
    from . import _mapdraw2 as M2
    times = [min(dur, c) for c in (reveal_times(_count(props), dur, props.get("cues"), first=0.14, last=0.70) if anchors(props) else [0.45])]
    if M2.draw(cv, props, lt, dur, theme, ctx, times, _spec_key(props, _note(ctx))):
        return
    from .. import SCENES
    SCENES["title"][0](cv, fallback(props)[1], lt, dur, theme, ctx)


# ----------------------------------------------------------------------------- the retype signal (R422 repair path)
class MapUnresolved(R.ResolveError):
    """`prepare` could not resolve every place of a v2 map: the beat is retyped, never drawn as an empty map. `.signal` is `retype_signal` of the props."""

    def __init__(self, msg: str, signal: Dict[str, Any]):
        super().__init__(msg)
        self.signal = signal


def unresolved_names(props: Dict[str, Any]) -> List[str]:
    """The places of a map's props that cannot be drawn: not in its prepared `resolved` patch and not known to the offline data. Pure, offline, fast: the repair path calls it on any map."""
    p = sanitize(props)
    res = p.get("resolved") or {}
    bad: List[str] = []
    for role, name in needed(p):
        if MD.entity_key(role, name) in res:
            continue
        try:
            e = R.resolve_offline(name, role)
            if role == "point" and e["t"] != "point":
                bad.append(name)
        except R.ResolveError:
            bad.append(name)
    return bad


def retype_signal(props: Dict[str, Any], narration: str = "") -> Optional[Dict[str, Any]]:
    """What the repair path (docs/MEDIA_SOURCING_FALLBACK_R422.md, S2) calls for a map beat: None when every place resolves (keep the map), else a small dict that says why the map cannot be
    drawn and what to do instead, never an empty world map: {"retype": True, "from": "map", "reason", "unresolved": [names], "kind", "options": [...], "image_query", "title"}.
    `options` is in order of preference: a photograph of the first place (an `image` beat with `image_query`), a title over a real backdrop (the old fallback), merging with the neighbour.
    Offline and pure: it never calls Wikidata (the beat stage did that already)."""
    try:
        bad = unresolved_names(props)
    except ValueError:
        return {"retype": True, "from": "map", "reason": "invalid_props", "unresolved": [], "kind": "unknown", "options": ["title_over_backdrop"], "image_query": "", "title": ""}
    if not bad:
        return None
    title = fallback(props)[1].get("title", "")
    return {"retype": True, "from": "map", "reason": "unresolved_place", "unresolved": bad, "kind": "unknown",
            "options": ["image_of_place", "title_over_backdrop", "merge_with_neighbour"], "image_query": _s(bad[0], 60), "title": title}


# ----------------------------------------------------------------------------- prepare / fallback
def _v2_knob() -> bool:
    """The knob `maps_v2_on` (common/plans.py, written into the plan's `ai` knobs): on for QA, off in production until the lead flips it."""
    try:
        from common import ai_knobs
        return ai_knobs.on("maps_v2_on")
    except Exception:   # noqa: BLE001 - a missing knob module is "off"
        return False


def prepare(props: Dict[str, Any], ctx: PrepareCtx) -> Dict[str, Any]:
    """Resolve every named place (offline first, Wikidata for the rest). Raises when a place is unknown or ambiguous: the beat then shows `fallback`.
    A v2 map raises `MapUnresolved` (a ResolveError that carries the retype signal of docs/MAPS_V2_R425.md) instead, so the repair path can choose another treatment."""
    try:
        return _prepare(props, ctx)
    except MapUnresolved:
        raise
    except R.ResolveError as err:
        try:
            v2 = sanitize(props).get("v2") is True or _v2_knob()
        except ValueError:
            v2 = False
        if not v2:
            raise
        sig = retype_signal(dict(props, v2=True)) or {"retype": True, "from": "map", "reason": "unresolved_place", "unresolved": [], "kind": "unknown", "options": ["title_over_backdrop"],
                                                       "image_query": "", "title": ""}
        raise MapUnresolved(str(err), sig) from err


def _prepare(props: Dict[str, Any], ctx: PrepareCtx) -> Dict[str, Any]:
    p = sanitize(props)
    resolved = dict(p.get("resolved") or {})
    t0, lookups = time.monotonic(), 0
    v2_run = p.get("v2") is True or _v2_knob()
    skipped: List[str] = []     # R430 (v2): a pin or stop that cannot be placed is left out when the map keeps at least two places, instead of losing the whole map
    for role, name in needed(p):
        key = MD.entity_key(role, name)
        if key in resolved:
            continue
        try:
            try:
                e = R.resolve_offline(name, role)
            except R.Ambiguous:
                if not v2_run or role == "shape":
                    raise
                try:
                    e = R.resolve_marine(name, role)       # R492 (4): "Red Sea" is also a state of Sudan and a governorate of Egypt, so the offline resolver calls it ambiguous; on a map a sea of the gazetteer is the sea (the R490 sea map lost its last stop)
                except R.NotFound:
                    raise R.Ambiguous(f"{name!r} could be several places; add the country or state") from None
            except R.NotFound:
                if role == "shape":
                    raise
                try:
                    if not v2_run:
                        raise R.NotFound(name)
                    e = R.resolve_marine(name, role)       # v2: a strait, canal or sea of the offline gazetteer needs no network (R430: nor a place of history)
                except R.NotFound:
                    lookups += 1
                    if lookups > WD_MAX_LOOKUPS or time.monotonic() - t0 > WD_BUDGET_S:
                        raise R.ResolveError("too many places to look up")
                    e = R.wikidata_lookup(name)
        except R.ResolveError:
            if not (v2_run and role == "point" and p["mode"] in ("points", "route")):
                raise
            skipped.append(name)
            continue
        if role == "point" and e["t"] != "point":
            raise R.ResolveError(f"{name} is not a place that can be pinned")
        resolved[key] = e
    extra: Dict[str, Any] = {}
    if skipped:
        field = "points" if p["mode"] == "points" else "stops"
        kept = [x for x in p[field] if (x["name"] if isinstance(x, dict) else x) not in skipped]
        if len(kept) < 2:
            raise R.ResolveError("too few places could be placed")
        extra[field] = kept
        p = dict(p, **{field: kept})
    check = dict(p, resolved=resolved)
    clean = sanitize(check)
    v2 = v2_run
    if len(clean.get("resolved", {})) < len(needed(clean)):
        if v2:
            sig = retype_signal(dict(clean, v2=True)) or {"retype": True, "from": "map", "reason": "unresolved_place", "unresolved": [], "kind": "unknown", "options": ["title_over_backdrop"],
                                                          "image_query": "", "title": ""}
            raise MapUnresolved("some places could not be resolved", sig)
        raise R.ResolveError("some places could not be resolved")
    return {"resolved": clean["resolved"], **extra, **({"v2": True} if v2 else {})}


def fallback(props: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    p = props or {}
    first = ""
    for k in ("regions", "stops", "focus"):
        v = p.get(k)
        if isinstance(v, list) and v:
            first = _s(v[0], 70)
            break
    if not first and isinstance(p.get("points"), list) and p["points"]:
        x = p["points"][0]
        first = _s(x.get("name") if isinstance(x, dict) else x, 70)
    if not first and isinstance(p.get("arcs"), list) and p["arcs"]:
        x = p["arcs"][0]
        first = _s(x[1] if isinstance(x, (list, tuple)) and len(x) > 1 else "", 70)
    return "title", {"title": _s(p.get("title"), 70) or first or "The map"}


DOC = (
    "- map: {mode: focus|regions|points|route|arcs, title (<=50), caption (<=60), focus: 1-4 names to frame, regions: <=12 countries/states, points: <=8 names or {name, label (<=28)}, "
    "stops: 2-8 names in order, arcs: <=8 [from, to, label?]}. Each mode takes its own list: {\"mode\":\"focus\",\"focus\":[\"Portugal\"]} {\"mode\":\"regions\",\"regions\":[\"France\",\"Spain\"]} "
    "{\"mode\":\"points\",\"points\":[\"Cairo\"]} {\"mode\":\"route\",\"stops\":[\"Paris\",\"Lyon\"]} {\"mode\":\"arcs\",\"arcs\":[[\"Shenzhen\",\"Rotterdam\"]]}. "
    "Use when the narration names places, a journey, a spread or connections, listed in spoken order. For a city or a tour use points or route with the landmarks, not focus (focus frames a country or region). Never when the place is vague; never give coordinates, only names."
)

SAMPLES = [
    {"mode": "focus", "title": "Where Portugal sits", "focus": ["Portugal"], "caption": "The westernmost country of mainland Europe"},
    {"mode": "regions", "title": "Four countries in the story", "regions": ["France", "Germany", "Italy", "Spain"]},
    {"mode": "regions", "regions": ["Texas", "California", "Florida", "New York"], "caption": "Four US states"},
    {"mode": "points", "title": "Capitals along the Nile region", "points": [{"name": "Cairo", "label": "Capital of Egypt"}, "Khartoum", {"name": "Nairobi", "label": "Capital of Kenya"}, "Addis Ababa"]},
    {"mode": "points", "points": ["Tokyo", "Delhi", "Sao Paulo", "Lagos", "London", "Sydney", "Mexico City", "Cairo"], "title": "Eight big cities"},
    {"mode": "route", "title": "A rail trip across France", "stops": ["Paris", "Lyon", "Marseille"]},
    {"mode": "route", "stops": ["Lisbon", "Madrid", "Paris", "Berlin", "Warsaw", "Kyiv"], "title": "Six capitals in a row", "caption": "Roughly west to east"},
    {"mode": "arcs", "title": "Where the goods go", "arcs": [["Shenzhen", "Rotterdam", "Containers"], ["Shenzhen", "Los Angeles"], ["Shanghai", "Santos"]]},
    {"mode": "arcs", "arcs": [["London", "New York"], ["Paris", "Dubai"], ["Singapore", "Sydney"], ["Johannesburg", "Mumbai"]], "title": "Flight links"},
]

ELEMENTS = [Element(
    name="map", family="Maps", doc=DOC, sanitize=sanitize, draw=draw, cues=cues, samples=SAMPLES, anchors=anchors, prepare=prepare, fallback=fallback, max_per_video=3, min_seconds=3.0, formats=("16:9", "9:16", "1:1", "4:5"),
)]
