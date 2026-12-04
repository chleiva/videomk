"""R530 (dynamic motion v2): WHICH treatment the dynamic motion style gives each scene. Pure data and functions of a scene dict (type and props): no drawing, no picture loading,
no model, so the renderer (engine/dynamic_render.py), the delivery record (common/delivery.py, the "what we did" line) and the tests all agree on the same counts.

Families (docs/DYNAMIC_MOTION_V2_R530.md):
  photo    photo_frame / image with a picture: the whole picture as an outlined sticker over its blurred copy, camera moves, punch on the cut, labels (R341 D0-D2)
  gallery  gallery / photo_collage: sticker stack, 2x2 pop grid, or cut on the beat
  clip     stock footage: the camera and speed ramps
  type     title, quote, stat: KINETIC TYPE, redrawn word by word with a spring pop, the key word on an accent marker, numbers counting up with a size punch (engine/dynamic_type.py)
  list     bullets, checklist, steps, icons, ranking, sequence, pictogram (ITEM_TYPES): each revealed item SPRINGS in (scale and a small tilt) at its cue and the newest item is
           lit with an accent outline; definition, kinetic text, headline, counter, chapter card (running text): the camera only. All: camera push, punch on the cut, downbeat
           pulse (engine/dynamic_scenes.py)
  data     charts, diagrams, maps, timelines, tables, code, versus, slides ...: the calm drawing unchanged in layout, a camera push, a punch on the cut, a downbeat pulse and an accent
           flash around each element as it is revealed (engine/dynamic_scenes.py)
  board    presenter (cartoon) and whiteboard / sketchboard boards: the drawn content exactly as calm draws it (no camera, no pop-in); the transitions, the finish layer and pop captions only
  own      the person's own clip: the picture exactly as calm (never warped, graded, flashed or cut into with a whip); pop captions only
Every family except `own` gets the transitions on the cut into it, the finish layer (grain, vignette, contrast) and pop captions.
"""
from typing import Any, Dict, Iterable, List

PHOTO, GALLERY, CLIP, TYPE, LIST, DATA, BOARD, OWN = "photo", "gallery", "clip", "type", "list", "data", "board", "own"
FAMILIES = (PHOTO, GALLERY, CLIP, TYPE, LIST, DATA, BOARD, OWN)
KINETIC_TYPES = ("title", "quote", "stat")
LIST_TYPES = ("bullets", "checklist", "steps", "icons", "ranking", "sequence", "pictogram", "definition", "kinetic_text", "headline", "counter", "chapter_card")
BOARD_TYPES = ("presenter", "whiteboard")
ITEM_TYPES = ("bullets", "checklist", "steps", "icons", "ranking", "sequence", "pictogram")   # the list scenes whose items spring in and get lit; the other `list` scenes (running text) get the camera only


def family(sc: Dict[str, Any]) -> str:
    """The treatment of one timeline (or plan) scene: one of FAMILIES. Decided from the type and the props only (a picture that fails to load at render time is drawn by the
    calm engine inside the same family's camera: still dynamic)."""
    t = str(sc.get("type") or "")
    p = sc.get("props") if isinstance(sc.get("props"), dict) else {}
    if t == "clip":
        return OWN if p.get("user_clip") else CLIP
    if t in ("photo_frame", "image") and p.get("asset"):
        return PHOTO
    if t in ("gallery", "photo_collage") and p.get("assets"):
        return GALLERY
    if t in BOARD_TYPES:
        return BOARD
    if t in KINETIC_TYPES:
        return TYPE
    if t in LIST_TYPES:
        return LIST
    return DATA


def plan_scenes(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The scenes of a plan (`beats[*].scene`), for counting before any timeline exists."""
    out = []
    for b in plan.get("beats") or []:
        sc = b.get("scene") if isinstance(b, dict) else None
        if isinstance(sc, dict):
            out.append(sc)
    return out


def counts(scenes: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """{family: number of scenes} (families with no scene left out)."""
    out: Dict[str, int] = {}
    for sc in scenes:
        f = family(sc)
        out[f] = out.get(f, 0) + 1
    return out


def summary(scenes: Iterable[Dict[str, Any]], recording: bool = False) -> Dict[str, Any]:
    """What the dynamic style did to a video, for the delivery record: {"n": scenes it moved, "of": all scenes, "by": {family: n}, "steady": scenes kept as filmed or drawn}.
    A recording-led video (R314: the person's own film, cut by ffmpeg) is never touched: n 0, `not_applied` "own_recording"."""
    sc = list(scenes)
    if recording:
        return {"n": 0, "of": len(sc), "by": {}, "steady": len(sc), "not_applied": "own_recording"}
    c = counts(sc)
    moved = sum(v for k, v in c.items() if k not in (OWN,))
    out: Dict[str, Any] = {"n": moved, "of": len(sc), "by": {k: v for k, v in c.items() if k != OWN}, "steady": c.get(OWN, 0)}
    if not sc:
        out["not_applied"] = "no_scenes"
    elif moved == 0:
        out["not_applied"] = "own_clips_only"
    return out
