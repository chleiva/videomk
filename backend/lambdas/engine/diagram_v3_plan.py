"""R541 (docs/DIAGRAM_V3_R541.md): the plan-time half of diagram v3. Called by the timeline step ONLY where the knob `diagram_v3_on` is on; with the knob off nothing here runs and every timeline, chunk hash and
frame is what it was. Deterministic: no model, no network, no clock.

    1. A diagram must earn its arrow.   A `diagram` beat whose content is not a mechanism, a causal chain, a process or an architecture is converted to the scene that is right for it, with the same items:
         a list (no arrows)                          -> `icons` (every item has a sure symbol) or `bullets`
         the parts of one thing (a stack)            -> `bullets`
         dates or eras                               -> `timeline`
         places                                      -> `bullets` (a map needs a located place; the writer's own `map` beat is the place for that)
         two nodes, or more than 8                   -> `bullets` (two) / left as before (more than 8: the legacy drawing)
         more diagrams than one per 45 s of video, or two in a row (R544, common/diagram_caps.py): the weakest ones -> `bullets`
       Recorded in the timeline (`diagram_v3.converted`), like the art-direction repairs.
    2. The mark.   props["diagram_v3"] = {"fam": "glass"} on every diagram, versus, icons and bullets (rail, cards, icons) scene of the real-look video: engine/scenes/diagram_v3.py draws it.
    3. One background family.   Every marked scene sits on a backdrop (R424 picker: the video's own verified picture, a clip frame, a shipped loop or the procedural dark background; never plain), drawn with the
       lighter "photo2" treatment (engine/backdrop.py). A scene about named parties (a statement hub, a versus) never gets a picture: a photo of a company behind its own claim reads as that company's statement.
"""
import zlib
from typing import Any, Dict, List, Optional, Sequence

from common import diagram_caps

from . import backdrop_plan, flow_pick

LIST_STYLES_OK = ("rail", "cards", "icons")
CONNECTIVES = frozenset("""so because which then therefore thus hence causes caused makes made leads led means sends sent feeds fed turns becomes became results triggers produces creates into
          así porque entonces causa provoca lleva""".split())


def _narration(sc: Dict[str, Any]) -> str:
    return " ".join(str(w[0]) for w in (sc.get("words") or []) if isinstance(w, (list, tuple)) and w)


def _drop_flow(props: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in props.items() if k not in ("nodes", "edges", "style", "accent", "emphasis", "flow_v2", "diagram_v3", "title")}


def refusal(props: Dict[str, Any]) -> Optional[str]:
    """Why this diagram does not earn its arrow ("list", "stack", "dates", "places", "pair"), or None when it does (or when it is not for this system at all)."""
    feat = flow_pick.features(props)
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict)]
    if feat is None:
        return "pair" if len(nodes) == 2 else None
    if not feat["edges"]:
        return "list"
    if feat["n"] < 3:
        return "pair"
    if feat.get("stack"):
        return "stack"
    if feat["n"] >= 3 and feat["date_frac"] >= 0.6:
        return "dates"
    if feat["n"] >= 3:
        try:
            from . import place_nouns

            labs = feat["labels"]
            hit = sum(1 for l in labs if place_nouns.find_places(l))
            if hit * 10 >= len(labs) * 7 and feat["topology"] == "chain" and not any(l for _, _, l in feat["edges"]):
                return "places"
        except Exception:   # noqa: BLE001 - a check that fails checks nothing
            pass
    return None


def _items_props(sc: Dict[str, Any], labels: Sequence[str]) -> Dict[str, Any]:
    props = sc.get("props") or {}
    out = {**_drop_flow(props), "heading": str(props.get("title") or "")[:50], "items": [str(l) for l in labels][:5]}
    cues = props.get("cues")
    if isinstance(cues, list):
        out["cues"] = cues[:len(out["items"])]
    return out


def convert(sc: Dict[str, Any], why: str) -> Optional[str]:
    """Turn a refused diagram scene into its right scene, in place; -> the new type (None: left as it was)."""
    from .scenes import SCENES
    from .scenes.flow_scenes import sure_icon
    from .scenes.style_kit import match_icon

    props = sc.get("props") or {}
    feat = flow_pick.features(props)
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict)]
    labels = [" ".join(str(n.get("label") or n.get("id") or "").split()) for n in nodes]
    if not labels:
        return None
    new_type, new_props = "bullets", _items_props(sc, labels)
    if why == "dates" and feat:
        ev = []
        for l in labels[:6]:
            d, rest = flow_pick.split_date(l)
            ev.append({"date": d[:12], "label": rest or l})
        if len(ev) >= 3 and all(e["date"] for e in ev):
            new_type = "timeline"
            new_props = {**{k: v for k, v in _items_props(sc, labels).items() if k not in ("heading", "items")}, "title": str(props.get("title") or "")[:50], "events": ev}
            if isinstance(props.get("cues"), list):
                new_props["cues"] = props["cues"][:len(ev)]
    elif why == "list" and 2 <= len(nodes) <= 6:
        its = []
        for n, l in zip(nodes, labels):
            g = (sure_icon(n.get("icon"), l) if n.get("icon") else "") or match_icon(l)
            if not g or len(l) > 24 or len(l.split()) > 3:
                its = []
                break
            its.append({"icon": g, "label": l})
        if its:
            new_type = "icons"
            new_props = {**{k: v for k, v in _drop_flow(props).items()}, "title": str(props.get("title") or "")[:50], "items": its}
            if isinstance(props.get("cues"), list):
                new_props["cues"] = props["cues"][:len(its)]
    sc["type"] = new_type
    sc["props"] = new_props
    try:
        sc["cues"] = [round(c, 3) for c in SCENES[new_type][1](new_props, sc["duration"])[:8]]
    except Exception:   # noqa: BLE001 - the cues of before stay
        pass
    return new_type


def _score(props: Dict[str, Any]) -> int:
    feat = flow_pick.features(props)
    if feat is None:
        return 0
    s = 1
    if feat["topology"] in ("loop", "graph"):
        s += 1
    if feat["edge_labels"]:
        s += 2
    if feat["topology"] in ("star_in", "star_out"):
        s += 1
    return s


def _gradient(sc: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    mood = str(plan.get("mood") or "calm")
    seed = zlib.crc32(str(sc.get("id", "")).encode()) % 9973
    pal = backdrop_plan._palette_of(plan)
    return {"kind": "gradient", "style": backdrop_plan.MOOD_STYLE.get(mood, "aurora"), "seed": seed, "t0": round(float(sc.get("start") or 0.0) % 12.0, 2), **({"palette": pal} if pal else {})}


def _no_picture(sc: Dict[str, Any]) -> bool:
    """A scene about named parties: a statement hub (members that feed one claim), a versus."""
    if sc.get("type") == "versus":
        return True
    if sc.get("type") != "diagram":
        return False
    feat = flow_pick.features(sc.get("props") or {})
    return bool(feat and feat["topology"] in ("star_in", "star_out"))


def markable(sc: Dict[str, Any]) -> bool:
    t, p = sc.get("type"), sc.get("props") or {}
    if t == "diagram":
        return flow_pick.features(p) is not None
    if t == "bullets":
        from .scenes.style_kit import list_style

        return list_style(p) in LIST_STYLES_OK and len([i for i in (p.get("items") or []) if str(i).strip()]) >= 2
    return t in ("versus", "icons")


def assign(scenes: List[Dict[str, Any]], plan: Dict[str, Any], loops: Optional[Sequence[Any]] = None, spread: bool = False, fits: Any = None) -> Dict[str, Any]:
    """Convert refused diagrams, mark the scenes diagram v3 draws, give them their backdrops; -> {"scenes": n, "converted": [...], "backdrops": n, "no_picture": n}."""
    rec: Dict[str, Any] = {"scenes": 0, "converted": [], "backdrops": 0, "no_picture": 0}
    if not backdrop_plan.applies(plan):
        return rec
    for sc in scenes:   # 1. a diagram must earn its arrow
        if sc.get("type") != "diagram" or (sc.get("props") or {}).get("diagram_v3"):
            continue
        why = refusal(sc.get("props") or {})
        if why:
            to = convert(sc, why)
            if to:
                rec["converted"].append({"scene": str(sc.get("id")), "to": to, "why": why})
    total = sum(float(s.get("duration") or 0.0) for s in scenes)
    diag = [sc for sc in scenes if sc.get("type") == "diagram"]
    kept = diagram_caps.keep([sc.get("type") for sc in scenes], total, [_score(sc.get("props") or {}) if sc.get("type") == "diagram" else 0 for sc in scenes])   # R544: one per 45 s, never two in a row, the strongest stay
    for i, sc in enumerate(scenes):
        if sc.get("type") == "diagram" and i not in kept:
            to = convert(sc, "many")
            if to:
                rec["converted"].append({"scene": str(sc.get("id")), "to": to, "why": "too many" if len(diag) > len(kept) else "adjacent"})
    marked: List[Dict[str, Any]] = []
    for sc in scenes:   # 2. the mark
        if not markable(sc):
            continue
        props = sc.get("props") or {}
        new = {**props, "diagram_v3": {"fam": "glass"}}
        ov = props.get("overlay")
        if isinstance(ov, dict) and ov.get("panel"):   # the R426 glass panel under a list: v3 has its own frosted cards, a second panel behind them is a box in a box
            new["overlay"] = {k: v for k, v in ov.items() if k != "panel"}
        if not isinstance(props.get("backdrop"), dict):
            new["backdrop"] = {"kind": "auto"}
        sc["props"] = new
        marked.append(sc)
    rec["scenes"] = len(marked)
    if marked and any((s.get("props") or {}).get("backdrop") == {"kind": "auto"} for s in marked):   # 3. their backdrops (the R424 picker; the video's own pictures first)
        got = backdrop_plan.assign(scenes, plan, all_text=False, loops=loops, spread=spread, **({"fits": fits} if fits else {}))
        rec["backdrops"] = int(got.get("assigned", 0))
    for sc in marked:
        props = sc["props"]
        bd = props.get("backdrop")
        if _no_picture(sc) and (not isinstance(bd, dict) or bd.get("kind") in ("photo", "clip", "auto")):
            bd = _gradient(sc, plan)
            rec["no_picture"] += 1
        if isinstance(bd, dict) and bd.get("kind") == "auto":   # nothing assigned (the picker found no tier): the dark procedural background, never plain
            bd = _gradient(sc, plan)
        if isinstance(bd, dict) and bd.get("kind") in ("photo", "clip"):
            bd = {**bd, "tr": "photo2"}
        sc["props"] = {**props, "backdrop": bd}
    return rec
