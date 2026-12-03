"""R458: the coverage matrix: every FEATURE x FRAME SHAPE x LOOK the product offers, as data, with a probe for each cell (docs/COVERAGE_MATRIX_R458.md).

Why: holes used to be found by a person making a video (a cartoon in 9:16 with two backdrops, a whiteboard video that lost the person's own clip). Here every combination is listed and
each one is either PROVEN by a deterministic probe (no model, no network, no render beyond geometry) or DECLARED as a known limit with the reason and what would close it.

    FEATURES   what a creator can ask for; each says which looks it applies to and how it is probed
    cells()    every (feature, aspect, look) the product has: the cross product, never a hand-written list
    probe()    runs one cell -> {"ok": bool, "detail": str, ...numbers}
    DECLARED   the cells that are intentionally limited: {(feature, aspect, look): {"status": "thin" | "blocked", "reason", "needs"}}
    report()   the whole table, for the doc and the owner

The test (tests/test_coverage_matrix_r458.py) enumerates `cells()` and fails when
  * a probe fails for a cell that is not in DECLARED (a new hole), or
  * a DECLARED cell now passes (a stale declaration: remove it), or
  * DECLARED names a cell that does not exist.
A new aspect in engine/format_options.ASPECTS or a new look in LOOKS gets its cells automatically, so it cannot ship unprobed.

Pure of money: nothing here calls a model, a speech or image service, or renders a video.
"""
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import format_options

LOOKS: Tuple[str, ...] = ("real", "cartoon", "whiteboard")    # the looks a creator can choose (common/looks.STYLES without `auto`, which resolves to one of them)
ASPECTS: Tuple[str, ...] = tuple(format_options.ASPECT_IDS)   # 16:9, 9:16, 1:1, 4:5: read from the options, never repeated here

MIN_CAST_BACKDROPS = 6     # a cartoon needs at least this many catalog backdrops that hold its cast in a shape for the topic search to have a real choice (a 2-minute video changes place up to 3 times)
PHOTO_SHAPES: Tuple[Tuple[int, int], ...] = ((4000, 3000), (3000, 4000), (1920, 1080), (1080, 1920), (2000, 2000), (3000, 2000))   # 4:3, 3:4, 16:9, 9:16, 1:1, 3:2
CLIP_SHAPES: Tuple[Tuple[int, int], ...] = ((1440, 1080), (1920, 1080), (1080, 1920), (1080, 1080), (1080, 1350))                # 4:3, 16:9, 9:16, 1:1, 4:5
NEVER_CROP_TOL = 0.06      # the largest share of ONE SIDE of a person's own picture that may be off screen: the 3 % shape tolerance plus the 3 % push-in of a picture that fills the frame

Cell = Tuple[str, str, str]


# ----------------------------------------------------------------------------- probes (each: (aspect, look) -> {"ok", "detail", ...})
def _frame(aspect: str) -> Any:
    from .frame import Frame

    return Frame.parse(aspect, "1080p")


def probe_frame(aspect: str, look: str) -> Dict[str, Any]:
    """The picture size of the shape exists at every resolution and is stored with a plan."""
    sizes = {}
    for res in format_options.RESOLUTION_IDS:
        d = format_options.frame_dict(aspect, res, None)
        sizes[res] = (d["width"], d["height"])
        if d["width"] % 2 or d["height"] % 2 or d["aspect"] != aspect:
            return {"ok": False, "detail": f"{res}: {d}"}
    return {"ok": True, "detail": ", ".join(f"{r} {w}x{h}" for r, (w, h) in sizes.items())}


def _decide(aspect: str, look: str, media: Optional[List[Any]] = None) -> Any:
    from . import art_direction

    opts = {"style": look, "aspect": aspect, **({"cast": ["fox"]} if look == "cartoon" else {})}
    return art_direction.decide("How vaccines train the immune system", options=opts, skill_ids=["explainer"], photos=media, minutes=1.0)


def probe_look(aspect: str, look: str) -> Dict[str, Any]:
    """A look the creator chose in the form is the look the video gets (the look switches of the stage must be on: the test sets them)."""
    d = _decide(aspect, look)
    return {"ok": d.look == look and d.reason is None, "detail": f"recipe {d.recipe}, look {d.look}, reason {d.reason}"}


def probe_look_with_media(aspect: str, look: str) -> Dict[str, Any]:
    """The chosen look is kept when the creator attaches their own photos or clips (R246)."""
    d = _decide(aspect, look, media=[{"id": "P1", "w": 4000, "h": 3000}])
    return {"ok": d.look == look and d.reason is None, "detail": f"recipe {d.recipe}, look {d.look}, reason {d.reason}"}


def probe_own_photo_whole(aspect: str, look: str) -> Dict[str, Any]:
    """A person's own photo of any common shape is on screen whole (or fills the frame only when it has the frame's shape), at every zoom of the camera move (R459)."""
    from .scenes import viz_scenes as vz

    fr = _frame(aspect)
    worst, mode = 0.0, {}
    for sw, sh in PHOTO_SHAPES:
        for z in (1.0, 1.06, 1.14):
            v = vz.user_photo_view(sw, sh, fr.width, fr.height, z)
            x, y, w, h = v["rect"]
            inside = x >= 0 and y >= 0 and x + w <= fr.width and y + h <= fr.height
            if not inside:
                return {"ok": False, "detail": f"{sw}x{sh} at zoom {z}: drawn outside the frame {v['rect']}"}
            worst = max(worst, v["lost"])
        mode[f"{sw}x{sh}"] = vz.user_photo_view(sw, sh, fr.width, fr.height)["mode"]
    return {"ok": worst <= NEVER_CROP_TOL, "detail": f"worst share off screen {worst:.3f}; " + ", ".join(f"{k} {v}" for k, v in mode.items()), "lost": worst}


def probe_own_clip_whole(aspect: str, look: str) -> Dict[str, Any]:
    """A person's own clip is never cropped to fill the frame unless it has the frame's shape (common/vidup.placement_rule)."""
    from common import vidup

    worst, fits = 0.0, {}
    for cw, ch in CLIP_SHAPES:
        r = vidup.placement_rule(cw, ch, aspect, "1080p")
        fits[f"{cw}x{ch}"] = r["fit"]
        if r["fit"] == "fill":
            worst = max(worst, float(r["crop_loss"]))
    return {"ok": worst <= NEVER_CROP_TOL, "detail": f"worst crop of a filling clip {worst:.2f}; " + ", ".join(f"{k} {v}" for k, v in fits.items()), "lost": worst}


def _clip_plan(aspect: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """A one-minute whiteboard plan of 8 beats in which the creator's three own clips are NARRATED clip scenes at the places the picture budget of the look forbids: the opening, two in a row."""
    from .scenes import ELEMENTS

    board = ELEMENTS["whiteboard"].sanitize({"items": [{"id": "title", "write": "How it works", "zone": "centre", "size": "l"}]})
    assets = [{"id": f"V{i}", "key": f"generation/v2/vid/assets/uclip_{i}.mp4", "w": 1920, "h": 1080, "duration": 6.0, "summary": "a clip of the workshop"} for i in (1, 2, 3)]
    say = "This is the part of the workshop where every piece is measured twice before anything is cut."
    beats = []
    for i in range(8):
        own = {0: "V1", 1: "V2", 4: "V3"}.get(i)
        scene = {"type": "clip", "props": {"user_clip": own, "fit": "fill", "alt": "my clip"}} if own else {"type": "whiteboard", "props": {"items": [dict(it) for it in board["items"]]}}
        beats.append({"id": f"b{i + 1}", "narration": say, "scene": scene})
    return {"legit": True, "title": "Workshop", "beats": beats}, assets


def probe_whiteboard_own_clips(aspect: str, look: str) -> Dict[str, Any]:
    """R458: a whiteboard video keeps every clip the creator attached. The plan path that used to lose them (art_direction.enforce turning a narrated own clip into a board, then the director's
    ClipDropped guard failing the video) is run on a plan built to hit every budget rule; no clip may be missing after it."""
    from . import art_direction, media_plan, plan as plan_mod

    plan, assets = _clip_plan(aspect)
    d = art_direction.Direction("whiteboard", by="you", chosen="whiteboard")
    art_direction.enforce(plan, d, aspect=aspect)
    lost = plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, assets))
    boards = sum(1 for b in plan["beats"] if b["scene"]["type"] == "whiteboard")
    return {"ok": not lost and boards >= 5, "detail": f"lost {lost or 'none'}; {boards} of {len(plan['beats'])} scenes are boards", "lost": lost}


def probe_own_clips_in_look(aspect: str, look: str) -> Dict[str, Any]:
    """Own clips in the real and cartoon looks: the placement rule gives every clip shape a way to be shown (fill, fit or card), in this frame."""
    from common import vidup

    fits = {f"{cw}x{ch}": vidup.settle_fit(None, cw, ch, aspect, "1080p") for cw, ch in CLIP_SHAPES}
    return {"ok": all(v in vidup.FITS for v in fits.values()), "detail": ", ".join(f"{k} {v}" for k, v in fits.items())}


def probe_board_layout(aspect: str, look: str) -> Dict[str, Any]:
    """A hand-drawn board is laid out inside the frame of this shape: nothing off the board, nothing overlapping (the local score, no model)."""
    from . import first_gate
    from .scenes import ELEMENTS

    items = [{"id": "title", "write": "Three steps", "zone": "top", "size": "l"}, {"id": "line", "mark": "underline", "on": "title", "color": "red"},
             {"id": "list", "write": "1. Measure\n2. Cut\n3. Join", "zone": "left-wide", "size": "m"}]
    plan = {"beats": [{"id": "b1", "narration": "There are three steps: measure, cut and join, in that order, every single time.", "scene": {"type": "whiteboard", "props": ELEMENTS["whiteboard"].sanitize({"items": items})}}]}
    boards = first_gate.board_scores(plan, aspect)
    bad = {k: sum(len(b.get(k) or []) for b in boards) for k in ("overlaps", "off_board", "collisions")}
    return {"ok": bool(boards) and not any(bad.values()), "detail": f"{len(boards)} board(s), {bad}"}


def cast_backdrops(aspect: str, n: int, with_knob: bool = False) -> List[str]:
    """The catalog backdrops that hold a cast of `n` in this shape and may be offered (not retired, not held back for their motion); `with_knob` adds the R437 presenter backdrops."""
    from common import vector_catalog as vc

    from . import stand_zone, vector_policy

    ids = [it["id"] for it in vc.load_index(hidden=True)["items"]
           if not it.get("disabled") and not (vector_policy.HELD_BACK_MOTION & set(it.get("motion") or [])) and (with_knob or not it.get("knob"))]
    return stand_zone.capable(aspect, n, sorted(ids))


def probe_cast_stands(n: int) -> Callable[[str, str], Dict[str, Any]]:
    def probe(aspect: str, look: str) -> Dict[str, Any]:
        """A cast of n always has ground to stand on in this shape: the drawn ground (engine/procedural_ground.py) holds it, whatever the catalog has."""
        from . import stand_zone

        ok = all(stand_zone.holds(g, aspect, n) for g in stand_zone.DRAWN)
        return {"ok": ok, "detail": f"drawn grounds {', '.join(stand_zone.DRAWN)} hold a cast of {n}: {ok}"}
    return probe


def probe_cast_backdrops(n: int) -> Callable[[str, str], Dict[str, Any]]:
    def probe(aspect: str, look: str) -> Dict[str, Any]:
        """The catalog has enough backdrops that hold a cast of n in this shape for the topic to choose from (MIN_CAST_BACKDROPS), with the default switches."""
        have = cast_backdrops(aspect, n)
        return {"ok": len(have) >= MIN_CAST_BACKDROPS, "detail": f"{len(have)} backdrop(s) (need {MIN_CAST_BACKDROPS})" + (": " + ", ".join(have) if len(have) < MIN_CAST_BACKDROPS else ""),
                "count": len(have), "ids": have if len(have) < MIN_CAST_BACKDROPS else []}
    return probe


def probe_presenter_backdrops(aspect: str, look: str) -> Dict[str, Any]:
    """The R437 presenter backdrops (behind the knob `presenter_backdrops_on`) exist for this shape and hold one to three characters."""
    extra = [i for i in cast_backdrops(aspect, 3, with_knob=True) if i not in cast_backdrops(aspect, 3)]
    return {"ok": len(extra) >= 5, "detail": f"{len(extra)} presenter backdrop(s) hold a cast of 3: {', '.join(extra)}", "count": len(extra)}


def probe_transitions(aspect: str, look: str) -> Dict[str, Any]:
    """Every calm transition composes two pictures of this shape into one of the same size, starts on the outgoing picture and ends on the incoming one (R460)."""
    from PIL import Image

    from . import transitions

    fr = _frame(aspect)
    size = (fr.width // 8, fr.height // 8)
    a, b = Image.new("RGB", size, (200, 30, 30)), Image.new("RGB", size, (30, 30, 200))
    for kind in transitions.KINDS:
        first, last = transitions.blend(kind, a, b, 0.0), transitions.blend(kind, a, b, 1.0)
        if first.size != size or first.tobytes() != a.tobytes() or last.tobytes() != b.tobytes():
            return {"ok": False, "detail": f"{kind}: does not start on the outgoing picture or end on the incoming one"}
    return {"ok": True, "detail": ", ".join(transitions.KINDS)}


def probe_thumbnail(aspect: str, look: str) -> Dict[str, Any]:
    """The creator's poster frame keeps the video's own shape (no crop, no fill) for this frame (R460)."""
    from PIL import Image

    from . import poster_frame

    fr = _frame(aspect)
    im = poster_frame.fit(Image.new("RGB", (fr.width, fr.height), (90, 120, 150)))
    same = abs(im.width / im.height - fr.width / fr.height) < 0.01
    t = poster_frame.chosen_time({"scene": 2}, [{"start": 0.0, "duration": 4.0}, {"start": 4.0, "duration": 6.0}], 10.0)
    return {"ok": same and t == 7.6, "detail": f"poster {im.width}x{im.height}, scene 2 of a 10 s video -> {t} s"}


# ----------------------------------------------------------------------------- the features
ALL = LOOKS
FEATURES: Dict[str, Dict[str, Any]] = {
    "frame":               {"what": "the picture size of the shape, at 720p, 1080p and 4K", "looks": ALL, "probe": probe_frame},
    "chosen_look":         {"what": "the look chosen in the form is the look of the video", "looks": ALL, "probe": probe_look},
    "look_with_own_media": {"what": "the chosen look is kept with the creator's photos or clips attached", "looks": ALL, "probe": probe_look_with_media},
    "own_photo_whole":     {"what": "the creator's photo is shown whole at its own shape, never cropped", "looks": ("real",), "probe": probe_own_photo_whole},
    "own_clip_whole":      {"what": "the creator's clip is shown whole at its own shape, never cropped", "looks": ("real",), "probe": probe_own_clip_whole},
    "own_clips":           {"what": "every clip shape has a placement (fill, fit or card)", "looks": ("real", "cartoon"), "probe": probe_own_clips_in_look},
    "own_clips_kept":      {"what": "a whiteboard video keeps every clip the creator attached", "looks": ("whiteboard",), "probe": probe_whiteboard_own_clips},
    "board_layout":        {"what": "a hand-drawn board fits the frame", "looks": ("whiteboard",), "probe": probe_board_layout},
    "cast_1_stands":       {"what": "one character has ground to stand on", "looks": ("cartoon",), "probe": probe_cast_stands(1)},
    "cast_2_stands":       {"what": "two characters have ground to stand on", "looks": ("cartoon",), "probe": probe_cast_stands(2)},
    "cast_3_stands":       {"what": "three characters have ground to stand on", "looks": ("cartoon",), "probe": probe_cast_stands(3)},
    "cast_1_backdrops":    {"what": "enough catalog backdrops for one character", "looks": ("cartoon",), "probe": probe_cast_backdrops(1)},
    "cast_2_backdrops":    {"what": "enough catalog backdrops for two characters", "looks": ("cartoon",), "probe": probe_cast_backdrops(2)},
    "cast_3_backdrops":    {"what": "enough catalog backdrops for three characters", "looks": ("cartoon",), "probe": probe_cast_backdrops(3)},
    "presenter_backdrops": {"what": "the five presenter backdrops (knob presenter_backdrops_on)", "looks": ("cartoon",), "probe": probe_presenter_backdrops},
    "transitions":         {"what": "the calm transitions (fade, dip, push, wipe)", "looks": ALL, "probe": probe_transitions},
    "thumbnail_choice":    {"what": "the creator's choice of the poster frame", "looks": ALL, "probe": probe_thumbnail},
}

# ----------------------------------------------------------------------------- the declared limits
_VERTICAL_BACKDROPS = {
    "status": "thin",
    "reason": "the vector catalog was drawn for 16:9 (139 scenes, also served as 1:1) and has only 17 tall scenes, of which 2 hold a cast (tall_castle_tower, tall_rainbow_vertical; a third, "
              "tall_wind_turbines_vertical, is held back for its motion). The video is still made: the cast stands on the drawn ground (meadow or beach) when no catalog backdrop fits the topic.",
    "needs": "at least 6 cartoon backdrops drawn TALL (9:16 master, 1080 x 1920, served as 9:16 and centre-cropped to 4:5) in the catalog's flat-vector style: layered SVG package (manifest.json, one SVG "
             "per depth layer, thumb.jpg, meta.json) with a flat walkable ground across the lower 40 % that holds three characters and a board, built with backend/scripts/vector_catalog_build.py and "
             "audited with backend/scripts/vector_stand_audit.py. Suggested set: classroom, city street, kitchen, living room, park, laboratory, office, night sky. Image generation is paid: owner decision. "
             "Free alternative already in the code: switch on the knob presenter_backdrops_on (5 backdrops in every shape, waiting for the owner's approval of the R437 art).",
}
DECLARED: Dict[Cell, Dict[str, str]] = {(f"cast_{n}_backdrops", aspect, "cartoon"): _VERTICAL_BACKDROPS for n in (1, 2, 3) for aspect in ("9:16", "4:5")}


# ----------------------------------------------------------------------------- the table
def cells() -> List[Cell]:
    """Every (feature, aspect, look) the product has: each feature in each frame shape in each look it applies to."""
    return [(f, a, lk) for f, spec in FEATURES.items() for a in ASPECTS for lk in LOOKS if lk in spec["looks"]]


def probe(cell: Cell) -> Dict[str, Any]:
    """Runs the probe of one cell. A probe that raises is a failed probe (the detail says what was raised): a combination that crashes is not supported."""
    feature, aspect, look = cell
    try:
        out = FEATURES[feature]["probe"](aspect, look)
    except Exception as e:   # noqa: BLE001
        out = {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:200]}"}
    return {"feature": feature, "aspect": aspect, "look": look, **out}


def status(cell: Cell, result: Optional[Dict[str, Any]] = None) -> str:
    """"supported" | the declared status ("thin", "blocked") | "HOLE" (fails and is not declared) | "STALE" (declared, but passes)."""
    r = result or probe(cell)
    if cell in DECLARED:
        return "STALE" if r["ok"] else DECLARED[cell]["status"]
    return "supported" if r["ok"] else "HOLE"


def report() -> List[Dict[str, Any]]:
    """One row per cell: {feature, aspect, look, status, detail, reason?, needs?}."""
    rows = []
    for c in cells():
        r = probe(c)
        rows.append({"feature": c[0], "aspect": c[1], "look": c[2], "status": status(c, r), "detail": r["detail"], **{k: DECLARED[c][k] for k in ("reason", "needs") if c in DECLARED}})
    return rows


def markdown() -> str:
    """The table as Markdown (features down, shapes across, one block per look), for docs/COVERAGE_MATRIX_R458.md."""
    rows = {(r["feature"], r["aspect"], r["look"]): r for r in report()}
    out: List[str] = []
    for lk in LOOKS:
        out += [f"### {lk}", "", "| feature | " + " | ".join(ASPECTS) + " |", "|---|" + "---|" * len(ASPECTS)]
        for f, spec in FEATURES.items():
            if lk in spec["looks"]:
                out.append(f"| {f}: {spec['what']} | " + " | ".join(rows[(f, a, lk)]["status"] for a in ASPECTS) + " |")
        out.append("")
    return "\n".join(out)
