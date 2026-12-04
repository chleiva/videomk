"""R485 (docs/BACKGROUND_PICKER_R485.md): the creator chooses the BACKGROUND of the stage, next to the characters: Automatic (nothing is sent: today's behaviour), one of the
five presenter backdrops of R437 (open office, glass meeting room, home office, co-working loft, studio) or a picture of their own.

The request field is `backdrop`:
    absent | "auto"                                   -> nothing stored (the engine chooses, as before)
    "office_bright" | {"id": "office_bright"}         -> one of BACKDROPS (knob `stage_background_on`)
    {"id": "custom", "media": "<16 hex id>", "from": "upload" | "library"}
                                                      -> the creator's own picture (knob `custom_background_on`): an id of the Create upload road (`POST uploads`, as every
                                                         attached photo) or of a picture in My media. It is NOT listed in `media` / `library_media` (it is the background, not
                                                         one of the story's pictures), but it is counted as ONE attached picture in the price (`attachments`), copied to the
                                                         video like one (`bring`) and reviewed by the same photo review before it is used (engine/stage_backdrop.prepare).

It is a typed choice of the form: `common/creative_brief` lists it as the field `backdrop` (source `form`), and the engine reads it from the brief (`chosen`), or from the same
typed option while the brief's knob is off. No reader of the request's words exists for it, on purpose.

Characters and backgrounds are independent: any cast on any backdrop. Without characters the engine shows the picture softly (blurred, darkened) behind the text scenes
(engine/stage_backdrop.assign_text); the whiteboard look has its own sheet and shows none.

Pure: no PIL, no AWS (the launcher, the capabilities function and the brief import it).
"""
import json
import os
import re
from typing import Any, Dict, List, Optional

KNOB = "stage_background_on"            # the picker and the five backdrops
KNOB_CUSTOM = "custom_background_on"    # "My own picture" (one photo review call: a paid path, R358: off until the lead confirms the price rule in the doc)
FIELD = "backdrop"
BACKDROPS = ("office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral")
CUSTOM = "custom"
SOURCES = ("upload", "library")
SHAPES = {"16:9": "16x9", "9:16": "9x16", "1:1": "1x1", "4:5": "4x5"}
PREFIX = "cbg_"                         # the scene id of a creator's own background: cbg_<shape>_<media id>
GEOMETRY = "studio_neutral"             # a creator's picture is composed onto the stage geometry (feet row, board rectangles) of the neutral studio
_MEDIA_RE = re.compile(r"^[0-9a-f]{16}$")
_CUSTOM_RE = re.compile(r"^cbg_(16x9|9x16|1x1|4x5)_[0-9a-f]{16}$")
MIN_SHORT_SIDE = 360                    # below this the picture is refused with a message (it would be enlarged more than five times)
SOFT_SHORT_SIDE = 720                   # below this it is used, with a note that it may look soft
_THUMBS: Optional[Dict[str, Dict[str, str]]] = None


class Invalid(ValueError):
    pass


def catalog_id(base: str, aspect: Any) -> Any:
    """The catalog scene of a backdrop in the video's shape (one picture per shape: nothing is cropped from another shape). R538: a drawn place of the Cartoon set
    (common/animation_sets.PLACES) is its catalog scene for that family of shapes, or None when the place is not drawn for it."""
    if base not in BACKDROPS and _is_place(base):
        from common import animation_sets
        return animation_sets.place_scene(base, aspect)
    return f"{base}_{SHAPES.get(aspect if aspect in SHAPES else '16:9')}"


def custom_id(aspect: Any, media_id: str) -> str:
    return f"{PREFIX}{SHAPES.get(aspect if aspect in SHAPES else '16:9')}_{media_id}"


def is_custom(scene_id: Any) -> bool:
    return isinstance(scene_id, str) and bool(_CUSTOM_RE.match(scene_id))


def alias(scene_id: Any) -> Any:
    """The scene whose stored stand zone and stage plan a scene uses: a creator's own background stands on the neutral studio's geometry of its shape; every other id is itself."""
    return f"{GEOMETRY}_{scene_id.split('_')[1]}" if is_custom(scene_id) else scene_id


def on(cfg: Optional[Dict[str, Any]]) -> bool:
    return bool(cfg) and cfg.get(KNOB) is True


def custom_on(cfg: Optional[Dict[str, Any]]) -> bool:
    return on(cfg) and cfg.get(KNOB_CUSTOM) is True


def _ids_of(v: Any) -> List[str]:
    out: List[str] = []
    for x in v if isinstance(v, list) else []:
        x = x.get("id") if isinstance(x, dict) else x
        if isinstance(x, str):
            out.append(x)
    return out


def clean(value: Any) -> Optional[Dict[str, str]]:
    """The stored shape of a choice, or None for Automatic / anything unknown: {"id": <backdrop>} | {"id": "custom", "media": <id>} (+ "scene" once the engine resolved it)."""
    if isinstance(value, str):
        value = {"id": value}
    if not isinstance(value, dict):
        return None
    bid = value.get("id")
    if bid in BACKDROPS:
        out = {"id": bid}
    elif _is_place(bid):   # R538: a drawn place of the Cartoon set (accepted by `parse` only while the knob animation_sets_on is on)
        out = {"id": bid}
    elif bid == CUSTOM and isinstance(value.get("media"), str) and _MEDIA_RE.match(value["media"]) and value.get("from") in SOURCES:
        out = {"id": CUSTOM, "media": value["media"], "from": value["from"]}
    else:
        return None
    if isinstance(value.get("scene"), str) and re.match(r"^[a-z0-9_]{3,64}$", value["scene"]):
        out["scene"] = value["scene"]
    return out


def parse(body: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The validated `backdrop` of a Create request: {} for Automatic, {"backdrop": {...}} for a choice. Raises Invalid for a value this stage does not offer (the launcher answers 400)."""
    raw = body.get(FIELD)
    if raw is None or raw == "auto" or (isinstance(raw, dict) and raw.get("id") in (None, "auto")):
        return {}
    listed = ", ".join(("auto",) + BACKDROPS)
    if not on(cfg):
        raise Invalid("'backdrop' is not available")
    got = clean({k: v for k, v in raw.items() if k != "scene"} if isinstance(raw, dict) else raw)
    if got is not None and _is_place(got["id"]):   # R538: the drawn places of the Cartoon set, only while the knob is on and only for a cartoon video
        from common import animation_sets
        if not animation_sets.enabled(cfg):
            got = None
        elif not _cartoonish(body):
            raise Invalid("'backdrop' drawn places are only for the look 'cartoon'")
    if got is None:
        raise Invalid("'backdrop' must be one of: " + listed + ", or {\"id\": \"custom\", \"media\": \"<picture id>\", \"from\": \"upload\" | \"library\"}")
    if got["id"] == CUSTOM:
        if not custom_on(cfg):
            raise Invalid("'backdrop' must be one of: " + listed)
        if got["media"] in _ids_of(body.get("media")) + _ids_of(body.get("library_media")):
            raise Invalid("'backdrop.media' must not also be in 'media' or 'library_media'")
    return {FIELD: got}


def _is_place(bid: Any) -> bool:
    from common import animation_sets
    return animation_sets.is_place(bid)


def _cartoonish(body: Dict[str, Any]) -> bool:
    """R538: does this request make a cartoon video (the look, a cast, the board, a set, the older fields)? A drawn place has no meaning in any other look."""
    from common import look_choice
    return (look_choice.clean_look(body.get("look")) == "cartoon" or body.get("cast") not in (None, "auto", []) or bool(body.get("extras")) or body.get("cast_set") is not None
            or body.get("style") == "cartoon" or (isinstance(body.get("presenter"), str) and body["presenter"] not in ("auto", "none")))


def of_event(event: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    return clean((event or {}).get(FIELD))


def attachments(options: Optional[Dict[str, Any]]) -> int:
    """How many attached pictures the background adds to the price: 1 for a creator's own picture (its review and its storage are those of an attached photo), else 0."""
    got = of_event(options)
    return 1 if got and got["id"] == CUSTOM else 0


def bring(options: Dict[str, Any], user_id: str, video_id: str, *, copy: Any, library_item: Any) -> List[str]:
    """The launcher, with the video's photos (sf_launcher.bring_photos): THIS video gets its own copy of the background picture under an id of its own
    (common/photo_ids.video_media_id), and the pointer follows it. `copy(source: "upload" | "library", source_id, target_id)` copies the file; `library_item(id)` is the ready
    My media photo of this person or None. Returns the phone uploads whose shared original may be dropped once the video started. Never raises: a picture that is not there
    leaves the pointer as it is, the plan step cannot read it and the video is made with the automatic background, with a line that says so."""
    got = of_event(options)
    if not got or got["id"] != CUSTOM:
        return []
    from common.photo_ids import video_media_id

    mine = video_media_id(video_id, got["media"])
    try:
        if got["from"] == "library":
            it = library_item(got["media"])
            if not it or it.get("kind") == "video":
                return []
        copy(got["from"], got["media"], mine)
    except Exception:   # noqa: BLE001
        return []
    options[FIELD] = {**got, "media": mine}
    return [got["media"]] if got["from"] == "upload" else []


def chosen(event: Optional[Dict[str, Any]], brief: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, str]]:
    """What the engine must show: the brief's field `backdrop` when the brief exists (it must be `applied`), else the typed option of the form. None: Automatic."""
    got = of_event(event)
    if brief is not None:
        f = ((brief.get("fields") or {}).get(FIELD)) if isinstance(brief, dict) else None
        if not (isinstance(f, dict) and f.get("status") == "applied" and f.get("stance") == "want" and got and f.get("value") == got["id"]):
            return None
    return got


def form_value(options: Optional[Dict[str, Any]]) -> Optional[str]:
    """The value the Creative Brief records for the form's choice (a backdrop id or "custom"), or None."""
    got = of_event(options)
    return got["id"] if got else None


def size_verdict(w: Any, h: Any) -> str:
    """'ok' | 'soft' (used, may look soft) | 'too_small' (refused with a message). The same numbers the apps check before upload."""
    try:
        short = min(int(w), int(h))
    except (TypeError, ValueError):
        return "too_small"
    return "too_small" if short < MIN_SHORT_SIDE else "soft" if short < SOFT_SHORT_SIDE else "ok"


def thumbs() -> Dict[str, Dict[str, str]]:
    """{backdrop: {aspect: data URI}}: a 128 px JPEG per backdrop and shape (common/stage_background_thumbs.json, built by scripts/stage_background_thumbs.py from the shipped pictures)."""
    global _THUMBS
    if _THUMBS is None:
        try:
            with open(os.path.join(os.path.dirname(__file__), "stage_background_thumbs.json"), encoding="utf-8") as f:
                _THUMBS = json.load(f)
        except (OSError, ValueError):
            _THUMBS = {}
    return _THUMBS


def geometry() -> Dict[str, Dict[str, Any]]:
    """Where the feet stand and where a board hangs on the stage of each shape, as shares of the frame (the neutral studio's stored stage plan): what the apps' preview draws.
    {aspect: {"ground": y, "figure": [x, height], "board": [x0, y0, x1, y1]}} for one character on the left."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "vector_stage_plans.json"), encoding="utf-8") as f:
            plans = json.load(f)["plans"]
    except (OSError, ValueError, KeyError):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for aspect in SHAPES:
        r = (plans.get(catalog_id(GEOMETRY, aspect)) or {}).get(aspect) or {}
        one = ((r.get("plans") or {}).get("1") or {}).get("left")
        if one:
            out[aspect] = {"ground": r["y"], "figure": [one["xs"][0], one["fig_h"]], "board": one["board"]}
    return out


def capabilities(loc: str, cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """`capabilities.looks.backdrop`: what the Background choice offers on this stage. Everything drawn comes from here (labels in the reader's language, a thumbnail per shape)."""
    from common import i18n
    from common.photo_ids import MAX_UPLOAD_BYTES

    t = lambda k: i18n.t(k, loc)   # noqa: E731
    if not on(cfg):
        return {"param": FIELD, "default": "auto", "available": False, "options": []}
    th = thumbs()
    return {
        "param": FIELD, "default": "auto", "available": True, "title": t("cap.backdrop.title"), "note": t("cap.backdrop.note"),
        "auto": {"label": t("cap.backdrop.auto"), "note": t("cap.backdrop.auto_note")},
        "options": [{"id": b, "label": t(f"cap.backdrop.{b}"), "thumbnails": th.get(b) or {}} for b in BACKDROPS],
        "custom": {"available": custom_on(cfg), "label": t("cap.backdrop.custom"), "note": t("cap.backdrop.custom_note"), "min_short_side": MIN_SHORT_SIDE,
                   "soft_short_side": SOFT_SHORT_SIDE, "max_bytes": MAX_UPLOAD_BYTES, "counts_as_attachment": True, "safe": SAFE_SHARE},
        "stage": geometry(),
        "extra_credits": 0,
    }


SAFE_SHARE = 0.88   # the middle share of the composed picture that is always on screen (the stage's slow push-in needs the rest): a creator's picture is fitted WHOLE inside it
