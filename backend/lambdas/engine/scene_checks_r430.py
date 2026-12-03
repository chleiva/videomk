"""R430 (docs/SILKROAD_FINDINGS_R430.md): two deterministic checks on a FINISHED plan, no model, no network (the names are the ones the offline gazetteer resolves).

  * `fix_timelines`  a timeline whose events share a date (the owner's Silk Road video ended on "Mid-15th c.: The sea had won" and "Mid-15th c.: The land road faded", the same date twice on a plain line)
                     has them merged by date; with fewer than two events left it is not a timeline any more: it becomes a title scene whose second line is the date (a chapter-header look over a backdrop).
  * `flow_to_route`  a flow or chain diagram whose steps are three or more PLACES, lands or empires of the offline gazetteer ("Han, Kushan, Parthia, Rome's eastern provinces, Venice") becomes a route
                     map with those names as stops (an empire is pinned on its capital, engine/scenes/elements/_resolve.py HISTORIC): a journey across the world is a map, not a row of pills. Only this DECISION
                     is here; how a diagram or a map looks is not touched.

Both are called by the v3 director behind the knob `media_invariant_on` (the route also needs `maps_v2_on`). Each decision is counted in the returned dict (counts only).
"""
import logging
import re
from typing import Any, Dict, List, Optional

from common import ai_knobs

log = logging.getLogger(__name__)

MAX_ROUTE_STOPS = 8
MIN_ROUTE_STOPS = 3


def enabled() -> bool:
    return ai_knobs.on("media_invariant_on")


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def fix_timelines(beats: List[Dict[str, Any]]) -> Dict[str, int]:
    """Merge the events of a timeline that share a date; a timeline left with one event becomes a `title` scene with the date as its second line. Mutates the beats. -> counts."""
    rep = {"timelines_merged": 0, "timelines_retyped": 0}
    for b in beats:
        sc = b.get("scene") or {}
        if sc.get("type") != "timeline":
            continue
        props = sc.get("props") or {}
        events = [e for e in (props.get("events") or []) if isinstance(e, dict)]
        if not events:
            continue
        order: List[str] = []
        groups: Dict[str, Dict[str, Any]] = {}
        for e in events:
            key = _norm(e.get("date")) or _norm(e.get("label"))
            if key not in groups:
                groups[key] = {**e}
                order.append(key)
            else:
                labels = [x for x in (groups[key].get("label"), e.get("label")) if x]
                groups[key]["label"] = "; ".join(dict.fromkeys(str(x) for x in labels))
        if len(order) == len(events) and len(order) >= 2:
            continue                                            # every event has its own date: a timeline
        merged = [groups[k] for k in order]
        if len(merged) >= 2:
            b["scene"] = {**sc, "props": {**props, "events": merged}}
            rep["timelines_merged"] += 1
            continue
        title = re.sub(r"\s+", " ", str(props.get("title") or merged[0].get("label") or "")).strip()[:60]
        date = re.sub(r"\s+", " ", str(merged[0].get("date") or "")).strip()[:40]
        b["scene"] = {"type": "title", "props": {"title": title, "subtitle": date}}
        rep["timelines_retyped"] += 1
    return rep


def _place(name: str) -> Optional[Dict[str, Any]]:
    """The offline entity of a step's label as a pin, or None. Only a name the gazetteer knows: never the network."""
    from .scenes.elements import _resolve as R

    raw = re.sub(r"\s+", " ", str(name or "")).strip()
    if not raw:
        return None
    for fn in (lambda: R.resolve_offline(raw, "point"), lambda: R.resolve_marine(raw, "point")):
        try:
            e = fn()
        except R.ResolveError:
            continue
        if e.get("t") == "point":
            return e
    return None


def _chain(props: Dict[str, Any]) -> Optional[List[str]]:
    """The labels of a diagram that is one chain of steps in order (edges join each node to the next), else None."""
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict) and n.get("id") and n.get("label")]
    if not (MIN_ROUTE_STOPS <= len(nodes) <= MAX_ROUTE_STOPS):
        return None
    ids = [str(n["id"]) for n in nodes]
    edges = [e for e in (props.get("edges") or []) if isinstance(e, (list, tuple)) and len(e) >= 2]
    if edges and {(str(e[0]), str(e[1])) for e in edges} != set(zip(ids, ids[1:])):
        return None
    return [str(n["label"]) for n in nodes]


def flow_to_route(beats: List[Dict[str, Any]], *, short: bool = False) -> Dict[str, int]:
    """Retype a chain diagram of places, lands or empires to a route map. Mutates the beats. -> counts."""
    from .scenes.elements import _mapdraw as MD
    from .scenes import ELEMENTS

    rep = {"flows_to_route": 0, "flows_kept": 0}
    cap = 2 if short else 5
    n_maps = sum(1 for b in beats if (b.get("scene") or {}).get("type") == "map")
    for i, b in enumerate(beats):
        sc = b.get("scene") or {}
        if sc.get("type") != "diagram":
            continue
        props = sc.get("props") or {}
        labels = _chain(props)
        if not labels:
            continue
        pins = [_place(x) for x in labels]
        if not all(pins) or n_maps >= cap:
            rep["flows_kept"] += 1
            continue
        if all((beats[j].get("scene") or {}).get("type") == "map" for j in (i - 1, i + 1) if 0 <= j < len(beats)) and 0 < i < len(beats) - 1:   # not between two maps
            rep["flows_kept"] += 1
            continue
        resolved = {MD.entity_key("point", x): p for x, p in zip(labels, pins)}
        new = {"mode": "route", "stops": labels, "title": str(props.get("title") or "")[:50], "resolved": resolved}
        try:
            clean = ELEMENTS["map"].sanitize(new)
        except (ValueError, KeyError):
            rep["flows_kept"] += 1
            continue
        if len(clean.get("resolved", {})) < len(set(labels)):
            rep["flows_kept"] += 1
            continue
        clean["v2"] = True
        b["scene"] = {"type": "map", "props": clean}
        n_maps += 1
        rep["flows_to_route"] += 1
    return rep


def settle(beats: List[Dict[str, Any]], *, short: bool = False, route: bool = True) -> Dict[str, int]:
    """Both checks, in order; the counts of what was changed. Never raises (a check that fails leaves the plan as it is)."""
    rep: Dict[str, int] = {}
    for fn in (fix_timelines, (lambda bs: flow_to_route(bs, short=short)) if route else None):
        if fn is None:
            continue
        try:
            rep.update(fn(beats))
        except Exception:   # noqa: BLE001 - a pass that fails leaves the plan as it is: never a failed video
            logging.exception("SCENE_CHECKS_R430_FAILED")
    return rep
