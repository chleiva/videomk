"""What the prompts need to know about ONE video, as plain data. `case_from_v2` builds it from the objects the v2 director already has (the decision of
engine/art_direction.py and the policies built from it, the create options), by attribute only: nothing here imports a v2 prompt."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

ASPECTS = ("16:9", "9:16", "1:1", "4:5")
SHORT_FORM_MINUTES = 1.0   # under a minute (15, 30, 45 s) a video is short-form (engine/plan.py SHORT_FORM_MINUTES)


@dataclass(frozen=True)
class Case:
    look: str = "real"                  # real | cartoon | whiteboard
    aspect: str = "16:9"
    short: bool = False                 # under a minute
    images: bool = True                 # stock photographs allowed (a ceiling above 0 per minute)
    clips: bool = True                  # stock footage allowed (not for current events)
    photos: bool = False                # the person's own photos are the pictures
    video_clips: bool = False           # the person's own video clips are scene material
    cartoon_scenes: bool = False        # the cartoon backdrop scenes (`vector_scene`) are offered
    cast: Tuple[str, ...] = ()          # cartoon look: the characters' ids
    conversation: bool = False          # cartoon look: the characters talk to each other
    board: bool = False                 # cartoon look: a hand-drawn board beside the character
    language: str = "en"
    own_only: bool = False              # own media only (R194, docs/OWN_MEDIA_ONLY.md): no stock photographs, no stock footage
    keep: Tuple[str, ...] = ()          # scene types the short-form filter must keep in the menu (WP3: `code` for a coding topic under a minute)
    board_mix: bool = False             # R359: a MIX video (sketch + real ingredients): the board scenes have the mix limits and code promotes beats to boards (engine/board_scenes.py)
    mix_open: bool = False              # R359: a mix video whose first scene may be a sketch (the topic is an explanation: art_direction.mix_opens_with_sketch)
    board_scenes: bool = False          # real look: a hand-drawn board is one of the scene types of the menu (R317, engine/board_scenes.py)
    pictures: str = ""                  # R521 (common/pictures_choice.py): the resolved picture rule, on | off | n/a; "" = the knob `pictures_choice_on` is off (everything as before)
    picture_tier: str = ""              # R521: visual (2 beats in 3) | news (1 in 2), with pictures on
    web: bool = False                   # R521: a web-researched video (generic clips only, labelled illustrative), set only with the picture rule

    @property
    def tall(self) -> bool:
        return self.aspect in ("9:16", "4:5")


def case_from_v2(*, direction: Any = None, vpolicy: Any = None, options: Optional[Dict[str, Any]] = None, minutes: float = 3.0, allow_clips: bool = True,
                 max_images_per_minute: Optional[float] = None, photos: Optional[List[Any]] = None, video_assets: Optional[List[Any]] = None, language: str = "en") -> Case:
    """The same inputs `engine.director.direct` has when it writes its prompt. `direction` is the art_direction.Direction (None: the real look), `vpolicy` the cartoon-scene policy."""
    o = options or {}
    aspect = o.get("aspect") if o.get("aspect") in ASPECTS else "16:9"
    look = getattr(direction, "look", "real") or "real"
    per_minute = 10.0 if max_images_per_minute is None else float(max_images_per_minute)
    own_only = o.get("own_media_only") is True
    ings = getattr(direction, "ingredients", None)   # R359: the ingredients the person picked (None = not chosen: today's behaviour); an ingredient left out is not offered in the menu
    stock_photos = ings is None or "stock_photo" in ings
    stock_videos = ings is None or "stock_video" in ings
    return Case(look=look, aspect=aspect, short=float(minutes) < SHORT_FORM_MINUTES - 1e-9, images=per_minute > 0 and not own_only and stock_photos, clips=bool(allow_clips) and not own_only and stock_videos,
                photos=bool(photos), video_clips=bool(video_assets), board_mix=bool(getattr(direction, "mix", False)), mix_open=bool(getattr(direction, "mix_open", False)),
                own_only=own_only,
                cartoon_scenes=bool(vpolicy is not None and getattr(vpolicy, "allowed", False) and getattr(vpolicy, "candidates", None)),
                cast=tuple(getattr(direction, "cast", ()) or ()), conversation=bool(getattr(direction, "conversation", False)), board=bool(getattr(direction, "board", False)), language=language)
