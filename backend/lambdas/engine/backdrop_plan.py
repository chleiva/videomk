"""R424 S3 (docs/MEDIA_SOURCING_FALLBACK_R422.md 3.7): which real backdrop goes under which title-like scene. Deterministic, no model, no network, decided at PLAN time (never at render time) and written as one prop:

    props["backdrop"] = {"kind": "photo" | "clip" | "loop" | "gradient", ...}      (drawn by engine/backdrop.py)

Order of preference, per scene (the owner's rule, 3 Dec 2026):
  1. the video's OWN verified media: the nearest photograph of the video (an image scene, a gallery shot, a framed photo), blurred and darkened, within the same chapter (or at most FAR scenes away);
  2. a frame of the video's own stock footage (the nearest clip scene), the same treatment;
  3. one of the shipped 3D loops (`backgrounds/loops`, dark mode, docs/HERO_LOOPS_3D.md), when the loop index has one that fits;
  4. the procedural dark background with slow motion (engine/bg_animated.py): never a plain colour.
The same picture may sit behind several text scenes in a row (it is the video's own picture, and it drifts a different way on each). A face is never shown: the picture is blurred past recognition and never cropped
onto a detail (engine/backdrop.py).

Which scenes: `TEXT_TYPES` (title, quote, stat, counter, definition, kinetic text, lists, table, versus, timeline, steps, chart: scenes whose words and numbers are the point) when the knob `text_backdrops_on` is on;
plus, whenever the media invariant is on, every scene that fell back from something else (`{"kind": "auto"}`, engine/media_contract.py) and has no media of its own. Only the footage look: a whiteboard or
cartoon video draws its own sheet, and a neon or night sketch style keeps its plain board.
"""
import zlib
from typing import Any, Dict, List, Optional, Sequence

TEXT_TYPES = frozenset({"title", "quote", "stat", "counter", "definition", "kinetic_text", "bullets", "checklist", "ranking", "versus", "table", "timeline", "steps", "chart"})
FAR = 4   # scenes: how far from a text scene a picture outside its chapter may still be used
MOOD_STYLE = {"calm": "aurora", "bright": "bokeh", "tense": "smoke"}   # engine/background.py's own mood table (the procedural background)


def applies(plan: Dict[str, Any]) -> bool:
    """Real-look video with the paper board (no neon or night sketch style)."""
    from . import media_contract
    from .theme import sketch_style_of_plan

    return media_contract.real_look(plan) and sketch_style_of_plan(plan) == "paper" and plan.get("kind") != "recording"


def _photo_of(sc: Dict[str, Any]) -> Optional[str]:
    t, p = sc.get("type"), sc.get("props") or {}
    if t in ("image", "photo_frame") and p.get("asset"):
        return str(p["asset"])
    if t in ("gallery", "photo_collage") and p.get("assets"):
        first = next((a for a in p["assets"] if a), None)
        return str(first) if first else None
    return None


def _clip_of(sc: Dict[str, Any]) -> Optional[str]:
    p = sc.get("props") or {}
    return str(p["asset"]) if sc.get("type") == "clip" and p.get("asset") else None


def _chapters(scenes: Sequence[Dict[str, Any]], plan: Dict[str, Any]) -> List[int]:
    """The chapter number of every scene (a beat with `chapter` starts a new one)."""
    start = {str(b.get("id") or "s%d" % (i + 1)): bool(b.get("chapter")) for i, b in enumerate(plan.get("beats") or [])}
    n, out = 0, []
    for sc in scenes:
        if start.get(str(sc.get("id"))):
            n += 1
        out.append(n)
    return out


def _nearest(i: int, pool: Dict[int, str], chapters: List[int], used_chapter_only: bool = False) -> Optional[int]:
    """The index of the pool scene nearest to scene i (the earlier one on a tie), in the same chapter or at most FAR scenes away."""
    best = None
    for j in sorted(pool, key=lambda j: (abs(j - i), j > i)):
        if chapters[j] == chapters[i] or abs(j - i) <= FAR:
            best = j
            break
    return best


def assign(scenes: List[Dict[str, Any]], plan: Dict[str, Any], *, all_text: bool, loops: Optional[Sequence[Any]] = None) -> Dict[str, Any]:
    """Write `props.backdrop` on every scene that needs one; -> {"assigned": n, "tiers": {kind: n}}. Scenes are changed in place (their props dict is replaced, never mutated in place)."""
    tiers: Dict[str, int] = {}
    if not applies(plan):
        return {"assigned": 0, "tiers": tiers}
    photos = {i: a for i, sc in enumerate(scenes) if (a := _photo_of(sc))}
    clips = {i: a for i, sc in enumerate(scenes) if (a := _clip_of(sc))}
    chapters = _chapters(scenes, plan)
    mood = str(plan.get("mood") or "calm")
    loop = None
    if loops:
        from . import bg_loops

        loop = bg_loops.pick(list(loops), mood=mood, palette=None, mode="dark")
    total = 0
    side = -1   # flipped before each use: the first backdrop drifts one way (+1), the next the other
    for i, sc in enumerate(scenes):
        props = sc.get("props") or {}
        auto = props.get("backdrop") == {"kind": "auto"}
        if not auto and not (all_text and sc.get("type") in TEXT_TYPES and not props.get("backdrop")):
            continue
        side = -side
        j = _nearest(i, photos, chapters)
        if j is not None:
            bd: Dict[str, Any] = {"kind": "photo", "asset": photos[j], "x": side}
        else:
            j = _nearest(i, clips, chapters)
            if j is not None:
                bd = {"kind": "clip", "asset": clips[j], "x": side}
            else:
                t0 = round(float(sc.get("start") or 0.0), 2)
                if loop is not None:
                    bd = {"kind": "loop", "id": loop.id, "t0": round(t0 % max(1.0, float(loop.seconds)), 2)}
                else:
                    seed = zlib.crc32(str(sc.get("id", "")).encode()) % 9973
                    bd = {"kind": "gradient", "style": MOOD_STYLE.get(mood, "aurora"), "seed": seed, "t0": round(t0 % 12.0, 2)}
        sc["props"] = {**props, "backdrop": bd}
        tiers[bd["kind"]] = tiers.get(bd["kind"], 0) + 1
        total += 1
    return {"assigned": total, "tiers": tiers}
