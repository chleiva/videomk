"""R485 (docs/BACKGROUND_PICKER_R485.md): the engine side of the creator's Background choice (the contract is common/stage_background.py).

    resolve / prepare   the choice resolved to ONE catalog scene of the video's shape; a creator's picture is checked (size), reviewed (the same photo review as every attached
              picture, engine/usermedia.analyze), composed for the shape (`fit`) and stored with the video; anything that cannot be used falls back to Automatic with a reason
    force     the art direction's stand backdrops become [that scene]: every character scene stands on it (engine/art_direction.policies -> enforce, by code)
    stamp     the plan's record `stage_background`, and whether it was shown
    assign_text / timeline_entry / bind / folder    the timeline and the render containers

FIT RULES of a creator's picture (`fit`): never stretched, never cut. The picture is placed WHOLE inside the middle of the frame that is always on screen
(common/stage_background.SAFE_SHARE; the stage's slow push-in needs the rest), over a blurred, graded copy of itself that fills the frame, with a feathered edge instead of a
hard one. Then the stage's needs, on the geometry of the neutral studio of that shape: the middle where a board hangs is calmed, the rows under the feet become a soft floor,
the picture is toned down until the board paper keeps an edge against it, a soft vignette, and a calm patch under the pinned watermark rectangle.

Heavy imports (PIL, numpy) are inside the functions that draw.
"""
import io
import json
import logging
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

from common import stage_background as sb

SIZES = {"16:9": (2048, 1152), "9:16": (1152, 2048), "1:1": (1536, 1536), "4:5": (1280, 1600)}   # the sizes of the shipped backdrops (R437)
MOTION = {"push": 0.02, "pan": 0.0}     # a creator's picture barely moves: with this the middle SAFE_SHARE of it is on screen from the first frame to the last
PAPER = (251, 248, 243)                 # the board paper (tests/test_presenter_backdrops_r437.py)
PAPER_MEDIAN, PAPER_P90 = 1.30, 1.15    # the paper against the median and the brightest tenth behind a board (the R437 numbers)
_KEYS: Dict[str, str] = {}              # scene id -> storage key of its picture, for this container (bind)


def asset_key(prefix: str, scene_id: str) -> str:
    return f"{prefix}assets/stage_bg/{scene_id}.jpg"


# ================================================================================================ the plan step
def resolve(event: Dict[str, Any], brief: Optional[Dict[str, Any]], video_id: str, user_id: str, spent: Optional[Dict[str, float]] = None) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """The plan step's one call: (the event whose `backdrop` now names the scene, the resolved background or None for Automatic). The choice is the Creative Brief's field
    when the brief exists (common/stage_background.chosen). A creator's picture is reviewed with the model of the photo review; what it cost is added to `spent["photos"]`."""
    choice = sb.chosen(event, brief)
    if not choice:
        return ({k: v for k, v in event.items() if k != sb.FIELD} if sb.FIELD in event else event), None
    from . import awsio

    def ask_vision(system: str, user: str, images: Any) -> str:
        from . import llm

        text, meta = llm.complete(system, user, images=images, max_tokens=400, model=llm.REVIEW_MODEL, effort="medium")
        if spent is not None:
            spent["photos"] = spent.get("photos", 0.0) + meta["cost_usd"]
        return text

    got = prepare(choice, aspect=event.get("aspect"), prefix=awsio.prefix(video_id), user_id=user_id, get=awsio.get_bytes, put=lambda k, b: awsio.put_bytes(k, b, "image/jpeg"),
                  ask_vision=ask_vision, delete=awsio.delete)
    out = {k: v for k, v in event.items() if k != sb.FIELD}
    if option(got):
        out[sb.FIELD] = option(got)
    return out, got


def prepare(choice: Optional[Dict[str, str]], *, aspect: Any, prefix: str, user_id: str, get: Callable[[str], bytes], put: Callable[[str, bytes], None],
            ask_vision: Optional[Callable[..., str]] = None, delete: Optional[Callable[[str], None]] = None) -> Optional[Dict[str, Any]]:
    """The resolved stage background: {"id", "scene", "kind": "backdrop" | "custom", "asset"?} or {"id", "kind": "auto", "reason"} when the choice cannot be used
    (too_small, not_suitable, unreadable). None for Automatic. Never raises: a background never fails a video."""
    if not choice:
        return None
    aspect = aspect if aspect in SIZES else "16:9"
    if choice["id"] != sb.CUSTOM:
        scene = sb.catalog_id(choice["id"], aspect)
        if not scene:   # R538: a drawn place that is not drawn for this shape (the picker lists each place for its own shapes only)
            return {"id": choice["id"], "kind": "auto", "reason": "backdrop_not_in_shape"}
        return {"id": choice["id"], "kind": "backdrop", "scene": scene}
    from common.photo_ids import upload_key

    src_key = upload_key(user_id, choice["media"])
    try:
        from PIL import Image

        from . import usermedia

        full, thumb, facts = usermedia.normalize(get(src_key))
        verdict = sb.size_verdict(facts["w"], facts["h"])
        if verdict == "too_small":
            return {"id": sb.CUSTOM, "kind": "auto", "reason": "backdrop_too_small"}
        if ask_vision is not None:
            flagged = usermedia.analyze([{"id": choice["media"]}], [thumb], ask_vision)   # the photo review every attached picture gets (env PHOTO_REVIEW)
            if flagged:
                return {"id": sb.CUSTOM, "kind": "auto", "reason": "backdrop_not_suitable"}
        scene = sb.custom_id(aspect, choice["media"])
        out = io.BytesIO()
        fit(Image.open(io.BytesIO(full)), aspect).save(out, "JPEG", quality=90, optimize=True, progressive=True)
        key = asset_key(prefix, scene)
        put(key, out.getvalue())
        return {"id": sb.CUSTOM, "kind": "custom", "scene": scene, "asset": key, **({"soft": True} if verdict == "soft" else {})}
    except Exception as e:   # noqa: BLE001
        logging.warning("STAGE_BACKGROUND_UNREADABLE %s: %s", type(e).__name__, str(e)[:120])
        return {"id": sb.CUSTOM, "kind": "auto", "reason": "backdrop_unreadable"}
    finally:
        if delete is not None:   # the original upload is not kept (as for every attached picture: only the cleaned pixels stay with the video)
            try:
                delete(src_key)
            except Exception:   # noqa: BLE001
                pass


def option(resolved: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """What the planner's options carry (`backdrop`): the choice with its scene; None for Automatic or a fallback."""
    if not resolved or resolved.get("kind") == "auto":
        return None
    return {"id": resolved["id"], "scene": resolved["scene"]}


def force(vpolicy: Any, options: Optional[Dict[str, Any]], n_cast: int) -> bool:
    """engine/art_direction.policies (the cartoon branch): the creator's background is the ONE place the characters stand in, when the stage holds this cast in this shape
    (engine/stand_zone.holds: the stored ground and stage plan). True when it was forced. Otherwise nothing changes (the art direction's own choice) and `stamp` says so."""
    got = sb.of_event(options)
    if not got or not got.get("scene"):
        return False
    from . import stand_zone

    if not stand_zone.holds(got["scene"], vpolicy.aspect, max(1, int(n_cast))):
        return False
    vpolicy.stand_ids = [got["scene"]]
    return True


def _presenter_scenes(scenes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [s for s in scenes if isinstance(s, dict) and s.get("type") == "presenter" and isinstance(s.get("props"), dict)]


def stamp(plan: Dict[str, Any], resolved: Optional[Dict[str, Any]], *, aspect: Any = None, prefix: str = "", put: Optional[Callable[[str, bytes], None]] = None) -> None:
    """The plan's record of the creator's background: {"id", "kind", "scene", "asset"?, "shown": "stage" | "text" | "none", "scenes": n} or the fallback's {"id", "kind": "auto",
    "reason"}. Every character scene must stand on the scene (by code: a scene with another backdrop is moved onto it when its feet fit, checked by engine/stand_zone).
    Without characters the picture goes behind the text scenes (`assign_text` at timeline time): a shipped backdrop is then copied to the video's storage for the renderer."""
    if not resolved:
        return
    if resolved.get("kind") == "auto":
        plan["stage_background"] = dict(resolved)
        return
    from . import stand_zone

    scene = resolved["scene"]
    aspect = aspect if aspect in SIZES else next((a for a, sh in sb.SHAPES.items() if f"_{sh}" in scene), "16:9")
    pres = _presenter_scenes([b.get("scene") for b in plan.get("beats") or [] if isinstance(b, dict)])
    for sc in pres:
        if sc["props"].get("backdrop") != scene:
            sc["props"]["backdrop"] = scene
            sc["props"].pop("backdrop_inherited", None)
    if pres:
        stand_zone.strip_violations(plan, aspect)
    on_stage = sum(1 for sc in pres if sc["props"].get("backdrop") == scene)
    rec: Dict[str, Any] = {**resolved, "shown": "stage" if on_stage else "none", "scenes": on_stage}
    if not on_stage and plan.get("kind") != "recording" and not _whiteboard(plan):
        if "asset" not in rec and put is not None:
            try:
                from . import vector_scene as vs

                with open(os.path.join(vs.PRESENTER_DIR, scene, "bg.jpg"), "rb") as f:
                    put(asset_key(prefix, scene), f.read())
                rec["asset"] = asset_key(prefix, scene)
            except Exception:   # noqa: BLE001
                logging.warning("STAGE_BACKGROUND_COPY_FAILED %s", scene)
        if rec.get("asset"):
            rec["shown"] = "text"
    if isinstance(plan.get("vector"), dict) and on_stage:
        plan["vector"]["backdrops"] = sorted({sc["props"]["backdrop"] for sc in pres if sc["props"].get("backdrop")})
    plan["stage_background"] = rec


def _whiteboard(plan: Dict[str, Any]) -> bool:
    look = plan.get("look") if isinstance(plan.get("look"), dict) else {}
    return look.get("applied") == "whiteboard"


# ================================================================================================ the timeline and the render containers
def assign_text(scenes: List[Dict[str, Any]], plan: Dict[str, Any]) -> int:
    """A video WITHOUT characters: the creator's background sits behind every title-like scene, blurred and darkened by the tested text backdrop (engine/backdrop.py, kind
    `photo`: capped at a third of white, so the text keeps its contrast by construction). Scenes that show a picture or a clip keep it full screen. Returns how many scenes got it.
    Nothing happens without a `stage_background` that says `shown: text` (every other timeline is byte for byte what it was)."""
    rec = plan.get("stage_background") if isinstance(plan.get("stage_background"), dict) else None
    if not rec or rec.get("shown") != "text" or not rec.get("asset"):
        return 0
    from . import backdrop_plan

    n = 0
    for i, sc in enumerate(scenes):
        props = sc.get("props")
        if sc.get("type") in backdrop_plan.TEXT_TYPES and isinstance(props, dict) and not props.get("backdrop"):
            props["backdrop"] = {"kind": "photo", "asset": rec["asset"], "x": 1 if i % 2 == 0 else -1}
            n += 1
    return n


def timeline_entry(plan: Dict[str, Any]) -> Dict[str, Any]:
    """{} or {"stage_background": {"scene", "asset"}}: what a render container needs to draw a creator's own picture (written only for one)."""
    rec = plan.get("stage_background") if isinstance(plan.get("stage_background"), dict) else None
    if not rec or rec.get("kind") != "custom" or not rec.get("asset") or not sb.is_custom(rec.get("scene")):
        return {}
    return {"stage_background": {"scene": rec["scene"], "asset": rec["asset"]}}


def bind(timeline: Optional[Dict[str, Any]]) -> None:
    """A renderer is made for this timeline: remember where its own background picture is stored (`folder` fetches it once per container)."""
    rec = (timeline or {}).get("stage_background")
    if isinstance(rec, dict) and sb.is_custom(rec.get("scene")) and isinstance(rec.get("asset"), str):
        _KEYS[rec["scene"]] = rec["asset"]


def manifest(scene_id: str, aspect: str) -> Dict[str, Any]:
    w, h = SIZES[aspect]
    a, b = aspect.split(":")
    return {"name": scene_id, "aspect": [int(a), int(b)], "source_size": [w, h], "layers": [{"file": "bg.jpg", "name": "backdrop", "z": 0.4, "raster": True}], "motion": dict(MOTION)}


def write_folder(folder: str, scene_id: str, jpeg: bytes) -> str:
    aspect = next(a for a, s in sb.SHAPES.items() if scene_id.split("_")[1] == s)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "bg.jpg"), "wb") as f:
        f.write(jpeg)
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:   # last: a folder with a manifest is complete
        json.dump(manifest(scene_id, aspect), f)
    return folder


def folder(scene_id: str, cache_dir: str, get: Optional[Callable[[str], bytes]] = None) -> Optional[str]:
    """The local package folder of a creator's own background (engine/scenes/elements/vector_scene.package_folder asks for ids that `is_custom`): the picture bound for this
    timeline, fetched once. None when nothing is bound or the fetch failed (the plain themed background stays)."""
    final = os.path.join(cache_dir, scene_id)
    if os.path.isfile(os.path.join(final, "manifest.json")):
        return final
    key = _KEYS.get(scene_id)
    if not key:
        return None
    if get is None:
        from . import awsio

        get = awsio.get_bytes
    return write_folder(final, scene_id, get(key))


# ================================================================================================ the fit
def _lin(a):
    import numpy as np

    a = np.asarray(a, dtype=np.float64) / 255.0
    return np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)


def _luma(rgb):
    l = _lin(rgb)
    return 0.2126 * l[..., 0] + 0.7152 * l[..., 1] + 0.0722 * l[..., 2]


def _ratio(hi: float, lo: float) -> float:
    return (max(hi, lo) + 0.05) / (min(hi, lo) + 0.05)


def boards(aspect: str) -> List[List[float]]:
    """Every rectangle a board can hang in on the stage of this shape (1 to 4 characters), as shares of the frame."""
    from . import stage_plan

    out: List[List[float]] = []

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            if isinstance(o.get("board"), list):
                out.append(o["board"])
            for v in o.values():
                walk(v)
    walk(stage_plan.record(sb.catalog_id(sb.GEOMETRY, aspect), aspect) or {})
    return out


def ground_y(aspect: str) -> float:
    from . import stage_plan

    return float((stage_plan.record(sb.catalog_id(sb.GEOMETRY, aspect), aspect) or {}).get("y") or 0.76)


def placement(w: int, h: int, aspect: str) -> Tuple[int, int, int, int]:
    """Where the WHOLE picture sits in the composed frame (x0, y0, x1, y1 in pixels of SIZES[aspect]): as large as the always-visible middle allows, its own shape kept."""
    W, H = SIZES[aspect]
    k = min(W * sb.SAFE_SHARE / w, H * sb.SAFE_SHARE / h)
    pw, ph = max(1, round(w * k)), max(1, round(h * k))
    x0, y0 = (W - pw) // 2, (H - ph) // 2
    return x0, y0, x0 + pw, y0 + ph


def fit(src: Any, aspect: str) -> Any:
    """The creator's picture composed as the stage background of this shape (an RGB image of SIZES[aspect]). See the module text for the rules."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    from .frame import _DESIGN
    from .scenes.elements import _locator

    W, H = SIZES[aspect]
    src = ImageOps.exif_transpose(src).convert("RGB")
    # 1. the extension: the picture covering the frame, blurred and graded (a little darker, a little less colour)
    ext = ImageOps.fit(src, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(W * 0.035))
    grey = ImageOps.grayscale(ext).convert("RGB")
    ext = Image.blend(ext, grey, 0.25).point(lambda v: int(v * 0.80))
    # 2. the whole picture inside the always-visible middle, with a feathered edge (no hard border)
    x0, y0, x1, y1 = placement(src.width, src.height, aspect)
    whole = src.resize((x1 - x0, y1 - y0), Image.LANCZOS)
    f = max(2, round(min(x1 - x0, y1 - y0) * 0.006))   # the feather takes well under 1 % of the picture's own edge (the "shown whole" tolerance is 3 %)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rectangle((x0 + f, y0 + f, x1 - f - 1, y1 - f - 1), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(f / 2.0))
    out = ext.copy()
    layer = ext.copy()
    layer.paste(whole, (x0, y0))
    out = Image.composite(layer, ext, mask)
    # 3. the middle stays calm where a board hangs
    soft = out.filter(ImageFilter.GaussianBlur(W * 0.004))
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    rects = boards(aspect)
    for bx0, by0, bx1, by1 in rects:
        d.rectangle((bx0 * W, by0 * H, bx1 * W, by1 * H), fill=140)   # 55 %
    out = Image.composite(soft, out, m.filter(ImageFilter.GaussianBlur(W * 0.02)))
    # 4. a soft floor under the feet: from a little above the feet row down, the picture melts into a blurred, darker copy
    gy = ground_y(aspect)
    floor = out.filter(ImageFilter.GaussianBlur(W * 0.008)).point(lambda v: int(v * 0.86))
    ramp = np.clip((np.arange(H, dtype=np.float64) / H - (gy - 0.06)) / 0.08, 0.0, 1.0) * 0.65
    fm = Image.fromarray(np.repeat((ramp * 255).astype(np.uint8)[:, None], W, axis=1), "L")
    out = Image.composite(floor, out, fm)
    # 5. toned down until the board paper keeps an edge against what is behind it, then a soft vignette
    a = np.asarray(out, dtype=np.float64)
    lp = float(_luma(np.array(PAPER)))
    for _ in range(12):
        y = _luma(a)
        ok = True
        for bx0, by0, bx1, by1 in rects:
            r = y[int(by0 * H):int(by1 * H), int(bx0 * W):int(bx1 * W)]
            if _ratio(lp, float(np.median(r))) < PAPER_MEDIAN + 0.02 or _ratio(lp, float(np.percentile(r, 90))) < PAPER_P90 + 0.02:
                ok = False
        if ok:
            break
        a = 255.0 * (a / 255.0) ** 1.12 * 0.96   # darker, highlights first
    yy, xx = np.mgrid[0:H, 0:W]
    r2 = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
    a *= (1.0 - 0.14 * np.clip(r2 / 2.0, 0.0, 1.0))[..., None]
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")
    # 6. a calm patch under the pinned watermark rectangle (grown for the little motion): a strong blur, feathered
    dw, dh = _DESIGN[aspect]
    wx0, wy0, wx1, wy1 = _locator._WM_RECTS[aspect]   # noqa: SLF001 - the pinned rectangle (tests/test_watermark_r408.py)
    g = 0.03
    box = (max(0, int((wx0 / dw - g) * W)), max(0, int((wy0 / dh - g) * H)), min(W, int((wx1 / dw + g) * W) + 1), min(H, int((wy1 / dh + g) * H) + 1))
    calm = out.filter(ImageFilter.GaussianBlur(W * 0.05))
    wm = Image.new("L", (W, H), 0)
    ImageDraw.Draw(wm).rectangle(box, fill=255)
    return Image.composite(calm, out, wm.filter(ImageFilter.GaussianBlur(W * 0.008)))
