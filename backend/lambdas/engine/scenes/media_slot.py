"""Media slots (R246, docs/MEDIA_ANY_LOOK_M0_2026-11-30.md, docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md section 7): the person's photos and video moments are an asset for ANY scene.

An element that can show a picture DECLARES its slots (`Element.media`, or `PLAIN` below for the three plain types that have no registry entry); one generic routine, `fill`,
places the ids a beat carries (`beat["media"]`) into those slots, in order: a photo id into a photo-capable slot, a video id into a video-capable one. The placement of ids is code, never a
model call and never a prompt rule. The menu line of a type that has a slot says so (`menu_note`, generated from the declaration).

Everything here is PURE (no model, no network, no clock): the declarations, the fill, the guards (size, count, sound, fit) and the geometry of a screen drawn inside a rectangle.
The guards are the design's (section 7.2):
  * fit            the whole picture is visible, never cropped (no face detector exists): a screen smaller than the frame always uses `contain` over its own mat;
  * no text        nothing is drawn over the picture inside a slot (captions keep their band);
  * size           a video slot is at least 30 % of the frame's width; below that the slot shows a still frame of the moment (and plays no sound);
  * how many       at most 2 moving slots in one scene and at most 1 with sound;
  * a moment       plays once, 2.5 to 20 s, never loops;
  * sound          a moment with speech keeps its own sound and nobody narrates over it; otherwise the narration is over the ambient sound (the mixer ducks it, `media.mix_audio`).
"""
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

KINDS = ("photo", "video")
PHOTO_RE = re.compile(r"^P\d{1,3}$")
VIDEO_RE = re.compile(r"^V\d{1,3}$")        # own clip ids: V1 .. V999 (the planner's own `^V[1-9]$` check in engine/plan.py is another agent's change)

MIN_PHOTO_S = 1.2                          # a photo of a moment is on screen at least this long (a scene too short for its photos shows the first few; the plan reports the rest)
MIN_VIDEO_WIDTH_SHARE = 0.30                # a video slot is at least this share of the frame's width, else a still frame
MAX_MOVING_PER_SCENE = 2
MAX_SOUND_PER_SCENE = 1
MOMENT_MIN_S, MOMENT_MAX_S = 2.5, 20.0      # a moment of a video plays once, between these (it never loops)
BEZEL = 0.008                               # a screen's frame, a share of its shorter side
MAT = (16, 18, 24)                          # what shows around a picture that is shaped unlike its screen (the mat of the screen)


# ----------------------------------------------------------------------------- declarations
@dataclass(frozen=True)
class SlotSpec:
    """One slot of an element: which kinds of media it takes and the prop that carries the id (a list-valued prop when `many`, at most `cap` ids; 0 = no cap).
    `defaults` are set on the props when the slot is filled (and not set already)."""
    props: Dict[str, str]
    many: bool = False
    cap: int = 0
    defaults: Dict[str, Any] = field(default_factory=dict)

    @property
    def kinds(self) -> Tuple[str, ...]:
        return tuple(k for k in KINDS if k in self.props)


@dataclass(frozen=True)
class MediaSlots:
    slots: Tuple[SlotSpec, ...]

    @property
    def kinds(self) -> Tuple[str, ...]:
        return tuple(k for k in KINDS if any(k in s.props for s in self.slots))


# The plain types have no registry entry; the elements declare theirs on their `Element(media=...)`.
PLAIN: Dict[str, MediaSlots] = {
    "image": MediaSlots((SlotSpec({"photo": "photo"}),)),
    "gallery": MediaSlots((SlotSpec({"photo": "photos"}, many=True, cap=6),)),
    "clip": MediaSlots((SlotSpec({"video": "user_clip"}, defaults={"fit": ""}),)),
}
ONE_PHOTO = MediaSlots((SlotSpec({"photo": "photo"}),))
MANY_PHOTOS = MediaSlots((SlotSpec({"photo": "photos"}, many=True),))
BOARD_PHOTOS = 12                                                          # the most photos one cartoon screen shows in sequence within a beat (about a second each in a short beat)
BOARD = MediaSlots((SlotSpec({"video": "user_clip"}), SlotSpec({"photo": "photos"}, many=True, cap=BOARD_PHOTOS)))   # the cartoon board: ONE moment, or the photos of one moment of the story in sequence (a video wins when a beat has both)


def slots_for(stype: str) -> Optional[MediaSlots]:
    """The slots a scene type declares (None: it takes none)."""
    if stype in PLAIN:
        return PLAIN[stype]
    from . import ELEMENTS   # the registry (imported late: the elements import this module)
    el = ELEMENTS.get(stype)
    return getattr(el, "media", None) if el is not None else None


def kind_of(media_id: Any, photo_ids: Sequence[str], asset_ids: Sequence[str]) -> Optional[str]:
    x = str(media_id or "").strip().upper()
    return "photo" if x in photo_ids else "video" if x in asset_ids else None


# ----------------------------------------------------------------------------- the one generic fill
def fill(stype: str, props: Dict[str, Any], ids: Sequence[Any], photo_ids: Sequence[str], asset_ids: Sequence[str]) -> Dict[str, Any]:
    """The props with the beat's media ids placed in the type's declared slots, in order: each id goes to the first slot that takes its kind and has room. Ids the video does not have, and
    types without slots, change nothing. For the six types that always honoured `media` the result is exactly what the earlier per-type code gave."""
    spec = slots_for(stype)
    wanted = [str(x).strip().upper() for x in (ids or [])]
    if spec is None or not wanted:
        return props
    taken: List[Optional[Tuple[str, Any]]] = [None] * len(spec.slots)   # (kind, id | [ids]) per slot
    for x in wanted:
        kind = kind_of(x, photo_ids, asset_ids)
        if kind is None:
            continue
        for i, s in enumerate(spec.slots):
            if kind not in s.props:
                continue
            if s.many:
                cur = taken[i][1] if taken[i] else []
                if s.cap and len(cur) >= s.cap:
                    continue
                taken[i] = (kind, cur + [x])
                break
            if taken[i] is None:
                taken[i] = (kind, x)
                break
    out = dict(props)
    for s, got in zip(spec.slots, taken):
        if got is None:
            continue
        out[s.props[got[0]]] = got[1]
        for k, v in s.defaults.items():
            out.setdefault(k, v)
    return out


def menu_note(stype: str) -> str:
    """The sentence a scene type's menu line carries when it can show the person's media (generated from its declaration, never written per type): '' when it has no slot."""
    spec = slots_for(stype)
    if spec is None:
        return ""
    kinds = spec.kinds
    what = " or ".join({"photo": "photo", "video": "video moment"}[k] for k in kinds)
    return f"with `media` (the person's own ids) it shows their {what} on its board"


def look_note(types: Sequence[str], photos: bool, clips: bool) -> str:
    """For a look that does not offer the plain photo and clip types (the cartoon look): where the person's own media goes. Names only the types of the menu that declare a slot."""
    carry = [t for t in types if (slots_for(t) or MediaSlots(())).kinds]
    if not carry or not (photos or clips):
        return ""
    names = " or ".join(f"`{t}`" for t in carry)
    return f"The person's own photos and videos are shown inside this look: a beat that shows them is a {names} beat whose `media` lists their ids (the engine places them; the other scene types named above are not on this menu)."


# ----------------------------------------------------------------------------- guards (pure)
def min_width_ok(slot_w: float, frame_w: float) -> bool:
    """A video slot is at least MIN_VIDEO_WIDTH_SHARE of the frame's width."""
    return frame_w > 0 and slot_w + 1e-6 >= MIN_VIDEO_WIDTH_SHARE * frame_w


def video_mode(slot_w: float, frame_w: float) -> str:
    """'play' or 'still': the moment plays only in a slot that is wide enough to be read."""
    return "play" if min_width_ok(slot_w, frame_w) else "still"


def moment_seconds(duration: Any) -> float:
    """How long a moment is shown when it is the scene's only content: its own length, between MOMENT_MIN_S and MOMENT_MAX_S (it plays once; past its end the last frame is held)."""
    try:
        d = float(duration)
    except (TypeError, ValueError):
        return MOMENT_MIN_S
    return round(min(MOMENT_MAX_S, max(MOMENT_MIN_S, d)), 2)


def sound_mode(asset: Optional[Dict[str, Any]]) -> str:
    """What a video moment does with sound: 'speech' (people speak in it: its own sound, nobody narrates over it), 'ambient' (sound without speech: narration over it, ducked) or 'none'."""
    if not asset or not asset.get("audio") or not (asset.get("audio_key") or isinstance(asset.get("moment"), dict)):   # R251: a MOMENT of a long video has no audio key until it is cut (after the plan): its sound is decided by what the digest heard
        return "none"
    return "speech" if str(asset.get("speech") or "").strip() else "ambient"


def limit_scene(slots: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The slots of ONE scene after the counting guards: `slots` = [{"moving": bool, "sound": bool, ...}] in order of importance. A slot over the 2 moving ones becomes a still (moving False,
    sound False); a second slot with sound loses its sound. Returns new dicts; the input is not changed."""
    out, moving, sound = [], 0, 0
    for s in slots:
        s = dict(s)
        if s.get("moving"):
            if moving >= MAX_MOVING_PER_SCENE:
                s["moving"], s["sound"] = False, False
            else:
                moving += 1
        if s.get("sound"):
            if sound >= MAX_SOUND_PER_SCENE or not s.get("moving"):
                s["sound"] = False
            else:
                sound += 1
        out.append(s)
    return out


def scene_problems(slots: Sequence[Dict[str, Any]]) -> List[str]:
    """What breaks the counting guards in one scene (empty = fine); the rule `limit_scene` applies."""
    moving = sum(1 for s in slots if s.get("moving"))
    sound = sum(1 for s in slots if s.get("sound"))
    out = []
    if moving > MAX_MOVING_PER_SCENE:
        out.append(f"{moving} moving slots in one scene (at most {MAX_MOVING_PER_SCENE})")
    if sound > MAX_SOUND_PER_SCENE:
        out.append(f"{sound} slots with sound in one scene (at most {MAX_SOUND_PER_SCENE})")
    if any(s.get("sound") and not s.get("moving") for s in slots):
        out.append("a still slot has sound")
    return out


# ----------------------------------------------------------------------------- geometry
def screen_rects(rect: Tuple[float, float, float, float]) -> Tuple[Tuple[float, float, float, float], Tuple[float, float, float, float]]:
    """(outer, inner) of a screen drawn in `rect`: the bezel is the frame of the screen, the inner rectangle is where the picture goes. Both inside `rect`."""
    x0, y0, x1, y1 = rect
    b = max(6.0, BEZEL * min(x1 - x0, y1 - y0))
    return rect, (x0 + b, y0 + b, x1 - b, y1 - b)


def contain(box_w: float, box_h: float, src_w: float, src_h: float) -> Tuple[float, float, float, float]:
    """(x, y, w, h) of a picture of src_w x src_h shown WHOLE and centred inside a box_w x box_h box (no crop, never beyond the box; it may be enlarged to fill one side)."""
    if min(box_w, box_h, src_w, src_h) <= 0:
        return 0.0, 0.0, 0.0, 0.0
    s = min(box_w / src_w, box_h / src_h)
    w, h = src_w * s, src_h * s
    return (box_w - w) / 2.0, (box_h - h) / 2.0, w, h


def enlargement(box_w: float, box_h: float, src_w: float, src_h: float) -> float:
    """How much the picture is enlarged to fill its screen (1.0 = pixel for pixel); the design's own rule `common.vidup.placement_rule` caps a full-frame fill at 1.5."""
    if min(box_w, box_h, src_w, src_h) <= 0:
        return 1.0
    return min(box_w / src_w, box_h / src_h)


_FILLS: "OrderedDict[Tuple[int, int, int], Any]" = OrderedDict()
FILL_TOLERANCE = 0.04      # a picture whose shape is within this of its screen's fills it exactly; any other shape is shown WHOLE over a blurred copy of itself (never black bars)
FADE_S = 0.35              # the cross-fade between two photos of one moment


def fitted(src: Any, pw: int, ph: int) -> Any:
    """`src` as a pw x ph picture: filling it exactly when the shapes match, else shown WHOLE (centred, never cropped) over a darkened, blurred copy of itself that fills the rest. Cached per
    (picture, size) for photos (a clip frame is different every time: the shapes of a moment's screen match its clip, so it needs no fill)."""
    from PIL import Image, ImageFilter

    ar_s, ar_b = src.width / max(1, src.height), pw / max(1, ph)
    if abs(ar_s / ar_b - 1.0) <= FILL_TOLERANCE:
        return src.convert("RGB").resize((pw, ph), Image.BILINEAR)
    key = (id(src), pw, ph)
    if key in _FILLS:
        _FILLS.move_to_end(key)
        return _FILLS[key]
    small = src.convert("RGB").resize((20, max(8, int(round(20 / ar_s)))), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.6))
    bg = small.resize((pw, ph), Image.BICUBIC).point(lambda v: int(v * 0.85))   # a soft copy of the picture itself, nearly as bright: it reads as part of the photo, not as a band
    _, _, w, h = contain(pw, ph, src.width, src.height)
    w, h = max(1, int(round(w))), max(1, int(round(h)))
    bg.paste(src.convert("RGB").resize((w, h), Image.BILINEAR), ((pw - w) // 2, (ph - h) // 2))
    _FILLS[key] = bg
    while len(_FILLS) > 10:
        _FILLS.popitem(last=False)
    return bg


def hug(rect: Tuple[float, float, float, float], ratio: float) -> Tuple[float, float, float, float]:
    """The largest rectangle of width/height `ratio` inside `rect`, centred: a screen that hugs its picture (no bars)."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0 or ratio <= 0:
        return rect
    sw = min(w, h * ratio)
    sh = sw / ratio
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    return cx - sw / 2.0, cy - sh / 2.0, cx + sw / 2.0, cy + sh / 2.0


def draw_screen(cv: Any, rect: Tuple[float, float, float, float], src: Any, alpha: float, accent: Tuple[int, int, int], src2: Any = None, mix: float = 0.0) -> Tuple[float, float, float, float]:
    """Draw `src` (a PIL image: a photo, or a frame of a moment) WHOLE in a screen at `rect` (design units): a shadow, a thin dark frame with a line in the theme's accent, the picture inside it
    (exactly when the screen was made for its shape, else over a blurred copy of itself, `fitted`). `src2` and `mix` (0..1): the next photo of the moment cross-fading in. Nothing is drawn over the
    picture. Returns the picture's own rectangle (design units). One resize per picture (cached for photos), no black bars."""
    from PIL import Image, ImageDraw

    outer, inner = screen_rects(rect)
    x0, y0, x1, y1 = outer
    ss = cv.ss
    r = 18.0
    cv.shadow(x0, y0, x1 - x0, y1 - y0, r, alpha=0.40 * alpha)
    cv.rrect(x0, y0, x1 - x0, y1 - y0, r, fill=(*MAT, int(255 * alpha)), outline=(*accent[:3], int(150 * alpha)), width=2)
    ix0, iy0, ix1, iy1 = inner
    px, py, pw, ph = int(round(ix0 * ss)), int(round(iy0 * ss)), max(2, int(round((ix1 - ix0) * ss))), max(2, int(round((iy1 - iy0) * ss)))
    im = fitted(src, pw, ph)
    if src2 is not None and mix > 0.0:
        im = Image.blend(im, fitted(src2, pw, ph), min(1.0, max(0.0, mix)))
    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=int(max(2, (r - 4) * ss)), fill=int(255 * alpha))
    cv.im.paste(im, (px, py), mask)
    ox, oy, w, h = contain(ix1 - ix0, iy1 - iy0, src.width, src.height)
    return ix0 + ox, iy0 + oy, ix0 + ox + w, iy0 + oy + h
