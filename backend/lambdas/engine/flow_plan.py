"""R431 (docs/FLOW_V2_R431.md): the plan-time half of flow v2. Called by the timeline step ONLY where the knob `flow_v2_on` is on; with the knob off nothing here runs and every timeline, chunk hash
and frame is what it was.

    props["flow_v2"] = {"st": "editorial" | "documentary" | "social", "calm": true?}      written on every `diagram` scene that has a variant (a chain, a star or a loop of 2 to 8 nodes)

It decides nothing about WHEN a flow is chosen (that is the planner's and the director's): only how a diagram the planner already chose is drawn. The variant itself is chosen at render time by
engine/flow_pick.py from the props, the frame's aspect and this style, with the real font (a variant whose text does not fit whole is skipped), so the same plan always draws the same.
The editorial style also asks for a real backdrop under a chain (the glass chips of the R426 vocabulary sit on it): the same picker as R424 (`backdrop_plan.assign`), the video's own pictures first.
Only the footage look with the paper board (`backdrop_plan.applies`): a whiteboard, cartoon, neon or night video draws its own sheet and keeps its diagrams.
"""
from typing import Any, Dict, List, Optional, Sequence

from . import flow_pick

STYLES = ("editorial", "documentary", "social")
DEFAULT_STYLE = "documentary"


def style_of(plan: Dict[str, Any]) -> str:
    st = plan.get("visual_style")
    return st if st in STYLES else DEFAULT_STYLE


def meaningful_icon(icon: Any, label: str) -> bool:
    """R440 (D10): the writer's icon names what the label names (its own words, or the icon table's pick for them), else it is decoration ("pill-bottle" for a command module) and the step is numbered instead."""
    from .scenes import style_kit

    g = style_kit.clean_icon(icon)
    if not g:
        return False
    if g in (flow_pick.hint_icon(label), style_kit.match_icon(label)):
        return True
    toks = {t.rstrip("s") for t in flow_pick._tokens(label)}
    return any(part.rstrip("s") in toks for part in g.split("-") if len(part) >= 4)


def drop_decoration(props: Dict[str, Any]) -> Dict[str, Any]:
    """The props with every node icon that is not meaningful taken out (the same dict when none is)."""
    nodes = props.get("nodes")
    if not isinstance(nodes, list):
        return props
    out, changed = [], False
    for n in nodes:
        if isinstance(n, dict) and n.get("icon") and not meaningful_icon(n.get("icon"), str(n.get("label") or n.get("id") or "")):
            n = {k: v for k, v in n.items() if k != "icon"}
            changed = True
        out.append(n)
    return {**props, "nodes": out} if changed else props


def assign(scenes: List[Dict[str, Any]], plan: Dict[str, Any], loops: Optional[Sequence[Any]] = None, spread: bool = False) -> Dict[str, Any]:
    """Write `props.flow_v2` on every diagram scene that has a variant; -> {"style", "scenes": n, "calm": bool, "backdrops": n, "kinds": {topology: n}} (counts; {} scenes = 0 when nothing applies)."""
    from . import backdrop_plan

    rec: Dict[str, Any] = {"style": style_of(plan), "scenes": 0, "calm": bool(plan.get("reduced_motion")), "backdrops": 0, "kinds": {}}
    if not backdrop_plan.applies(plan):
        return rec
    style = rec["style"]
    want_bd = False
    for sc in scenes:
        if sc.get("type") != "diagram":
            continue
        props = sc.get("props") or {}
        if props.get("flow_v2"):
            continue
        feat = flow_pick.features(props)
        if feat is None or not flow_pick.candidates(feat, "16:9", style):
            continue
        mark: Dict[str, Any] = {"st": style}
        if rec["calm"]:
            mark["calm"] = True
        new = {**drop_decoration(props), "flow_v2": mark}   # R440: icons that decorate instead of say something are dropped (numbers instead)
        if style == "editorial" and feat["topology"] == "chain" and not feat.get("stack") and not props.get("backdrop"):   # (R440: blocks of a stack are not the glass chips the backdrop is for)
            new["backdrop"] = {"kind": "auto"}   # picked below by the R424 picker (the video's own picture, a clip frame, a shipped loop, a procedural background)
            want_bd = True
        sc["props"] = new
        rec["scenes"] += 1
        rec["kinds"][feat["topology"]] = rec["kinds"].get(feat["topology"], 0) + 1
    if want_bd:
        got = backdrop_plan.assign(scenes, plan, all_text=False, loops=loops, spread=spread)   # R440: with `spread` (the knob sourcing_v2_on) the R430 reuse policy covers the flow backdrop too
        rec["backdrops"] = int(got.get("assigned", 0))
    return rec
