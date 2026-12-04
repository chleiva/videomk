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


NO_BACKDROP_KINDS = ("diagram", "map", "drawing", "illustrative")   # R430: a picture the reviewer called a diagram, a map or a drawing, or only an illustration of the subject (wrong place or era), is shown once and never reused as a blurred backdrop


def _photo_of(sc: Dict[str, Any]) -> Optional[str]:
    t, p = sc.get("type"), sc.get("props") or {}
    if p.get("pic_kind") in NO_BACKDROP_KINDS:
        return None
    if t in ("image", "photo_frame") and p.get("asset"):
        return str(p["asset"])
    if t in ("gallery", "photo_collage") and p.get("assets"):
        kinds = list(p.get("pic_kinds") or [])   # R449: a gallery shot that only illustrates is never a backdrop
        first = next((a for k, a in enumerate(p["assets"]) if a and (kinds[k] if k < len(kinds) else "") not in NO_BACKDROP_KINDS), None)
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


MAX_USES = 2          # R430: one picture backs at most this many scenes of a video (1 when the video has 2 pictures of its own, none when it has 1: with one picture it would be every backdrop, a blur and unblur of the same photo)
PREF_GAP = 3          # R440: a backdrop picture is taken from one that was on screen sharp at least this many scenes away when there is one (a title after a flow scene did not repeat the picture shown two scenes before)
SHARP_GAP = 2         # R430: a picture is not blurred under a scene next to the scene that shows it sharp (and never right after its own previous use)
AFTER_SHARP = 3       # R451 (N1): nor under the two scenes AFTER the scene that shows it sharp (the crew portrait was the gallery, then the blur behind the quote two scenes later)


def _ident(asset: str) -> str:
    """R451: the picture FILE behind a stored key (the same file fetched for two beats has two keys and one content hash)."""
    from . import qa_defects_r451

    return qa_defects_r451.ident(asset)


def _sharp_scenes(scenes: Sequence[Dict[str, Any]]) -> Dict[str, List[int]]:
    """picture file -> the scenes that show it as a picture (even one marked as no-backdrop: it is still on screen there). R451: by file (`_ident`), not by key."""
    out: Dict[str, List[int]] = {}
    for i, sc in enumerate(scenes):
        t, p = sc.get("type"), sc.get("props") or {}
        if t in ("image", "photo_frame", "clip") and p.get("asset"):
            out.setdefault(_ident(str(p["asset"])), []).append(i)
        elif t in ("gallery", "photo_collage"):
            for a in p.get("assets") or []:
                if a:
                    out.setdefault(_ident(str(a)), []).append(i)
    return out


def _palette_of(plan: Dict[str, Any]) -> Optional[str]:
    """The palette the director gave the video's own background (ocean, forest, ...), when the procedural background knows it: a fallback backdrop then keeps to the topic's colour."""
    try:
        from .bg_animated import PALETTES

        pal = str((plan.get("background") or {}).get("palette") or "").lower()
        return pal if pal in PALETTES else None
    except Exception:   # noqa: BLE001
        return None


def assign(scenes: List[Dict[str, Any]], plan: Dict[str, Any], *, all_text: bool, loops: Optional[Sequence[Any]] = None, spread: bool = False, fits: Any = None) -> Dict[str, Any]:
    """Write `props.backdrop` on every scene that needs one; -> {"assigned": n, "tiers": {kind: n}}. Scenes are changed in place (their props dict is replaced, never mutated in place).
    With `spread` (the knob `sourcing_v2_on`, passed by engine/timeline.py) the REUSE POLICY of R430 applies (docs/SILKROAD_FINDINGS_R430.md): a picture backs at most MAX_USES scenes (1 when the video has 2 pictures, none with 1), never two scenes in a row, never a scene next to the one that shows it sharp, and never when it is a diagram, a map or an illustration; when no spare picture is left the shipped
    loop or the procedural background (in the palette of the video's own background) is used. Without it: the nearest picture, as before."""
    tiers: Dict[str, int] = {}
    if not applies(plan):
        return {"assigned": 0, "tiers": tiers}
    policy = bool(spread)
    photos = {i: a for i, sc in enumerate(scenes) if (a := _photo_of(sc))}
    clips = {i: a for i, sc in enumerate(scenes) if (a := _clip_of(sc))}
    chapters = _chapters(scenes, plan)
    mood = str(plan.get("mood") or "calm")
    pal = _palette_of(plan) if policy else None
    loop = None
    if loops:
        from . import bg_loops

        loop = bg_loops.pick(list(loops), mood=mood, palette=pal, mode="dark")
    sharp = _sharp_scenes(scenes) if policy else {}
    n_pictures = len({_ident(a) for a in photos.values()} | set(clips.values())) if policy else len(set(photos.values()) | set(clips.values()))
    cap = MAX_USES if n_pictures >= 3 else (1 if n_pictures == 2 else 0)
    uses: Dict[str, int] = {}
    at: Dict[str, List[int]] = {}        # asset -> the scenes it already backs (R440: also those of an earlier pass, e.g. the text scenes when the flow scenes are assigned after them)
    if policy:
        for k, sc0 in enumerate(scenes):
            b0 = (sc0.get("props") or {}).get("backdrop")
            if isinstance(b0, dict) and b0.get("kind") in ("photo", "clip") and b0.get("asset"):
                uses[_ident(str(b0["asset"]))] = uses.get(_ident(str(b0["asset"])), 0) + 1
                at.setdefault(_ident(str(b0["asset"])), []).append(k)
    total = 0
    side = -1   # flipped before each use: the first backdrop drifts one way (+1), the next the other

    def spare(pool: Dict[int, str], i: int) -> Optional[int]:
        if not policy:
            return _nearest(i, pool, chapters)
        for gap in (PREF_GAP, SHARP_GAP):   # R440: a picture that was on screen sharp at least PREF_GAP scenes away is preferred; SHARP_GAP is the least
            ok = {j: a for j, a in pool.items() if uses.get(_ident(a), 0) < cap and all(abs(i - k) > 1 for k in at.get(_ident(a), []))
                  and all(abs(i - k) >= gap and (k > i or i - k >= AFTER_SHARP) for k in sharp.get(_ident(a), [j]))}
            if fits is not None:   # R492 (1): a picture whose record shares nothing with the scene's words (the Colosseum behind "6400 km of desert and mountain") is no backdrop for it either: the next tier
                ok = {j: a for j, a in ok.items() if fits(i, a)}
            got = _nearest(i, ok, chapters)
            if got is not None:
                return got
        return None

    for i, sc in enumerate(scenes):
        props = sc.get("props") or {}
        auto = props.get("backdrop") == {"kind": "auto"}
        if not auto and not (all_text and sc.get("type") in TEXT_TYPES and not props.get("backdrop")):
            continue
        side = -side
        j = spare(photos, i)
        if j is not None:
            bd: Dict[str, Any] = {"kind": "photo", "asset": photos[j], "x": side}
        else:
            j = spare(clips, i)
            if j is not None:
                bd = {"kind": "clip", "asset": clips[j], "x": side}
            else:
                t0 = round(float(sc.get("start") or 0.0), 2)
                if loop is not None:
                    bd = {"kind": "loop", "id": loop.id, "t0": round(t0 % max(1.0, float(loop.seconds)), 2)}
                else:
                    seed = zlib.crc32(str(sc.get("id", "")).encode()) % 9973
                    bd = {"kind": "gradient", "style": MOOD_STYLE.get(mood, "aurora"), "seed": seed, "t0": round(t0 % 12.0, 2), **({"palette": pal} if pal else {})}
        if bd["kind"] in ("photo", "clip"):
            key = _ident(bd["asset"]) if policy else bd["asset"]
            uses[key] = uses.get(key, 0) + 1
            at.setdefault(key, []).append(i)
        sc["props"] = {**props, "backdrop": bd}
        tiers[bd["kind"]] = tiers.get(bd["kind"], 0) + 1
        total += 1
    return {"assigned": total, "tiers": tiers}
