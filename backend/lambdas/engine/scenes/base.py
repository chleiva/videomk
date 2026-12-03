"""Shared pieces for scene modules."""
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PIL import Image

from .. import numfmt
from .. import headline_motion as hm
from ..canvas import Canvas, with_alpha
from ..easing import ease_out_cubic, progress
from ..frame import DEFAULT_FRAME, Frame
from ..theme import Theme

# Captions occupy the bottom band; scene content must stay above this line.
CONTENT_TOP = 70
CONTENT_BOTTOM = 800
CENTER_X = 960


@dataclass
class SceneCtx:
    """Per-render context handed to scenes (asset access, geometry)."""

    resolve_image: Callable[[str], Optional[Image.Image]] = lambda key: None
    resolve_clip: Callable[[str], Any] = lambda key: None   # key -> engine.clips.ClipFrames | None
    captions: bool = True
    language: str = "en"   # the video's language ('en'/'es'): numbers are written and read the way that language does (engine/numfmt.py)
    frame: Frame = DEFAULT_FRAME   # the shape being rendered (engine/frame.py): lay out in design units from it, never from 1920/1080 literals
    cartoon_media_layout: Optional[str] = None   # R274: "hero" | "classic" | None (the environment / the default): how a cartoon scene stages the person's media (engine/cartoon_hero.py)
    card_style: Optional[str] = None   # R376: "photo" | "illustration" | "type" | None: how the cards of an `icons` scene are illustrated (engine/card_style.py); None = the legacy disc, with the confidence rule
    cartoon_layout: Optional[str] = None   # R306: "v1" | "v2" | None (the environment / the default v1): the cartoon layout table and character motion (engine/cartoon_layout.py)
    sketchboard_layout: Optional[str] = None   # R434: "v3" | None: the sketchboard layout v3 (engine/sketchboard_layout.py): one stable stage, a larger board, front-facing shoes. None = today's layout, byte for byte
    media_invariant: bool = False   # R424: the timeline was built with the media invariant: a picture or clip that cannot be read draws NO placeholder card (the alt text of a picture on a plain card is what the owner saw); the timeline step has already checked every asset exists
    scene_lang: str = ""   # R447: the video's language code ('es', 'fr', 'de' ...) when the timeline was built with the knob `scene_i18n_on` (engine/scene_i18n.py): the words a scene draws by itself (ORIGIN, Total, Source: ...) are in that language; "" = the English words as always
    text_contrast: bool = False   # R432: the timeline was built with the knob `text_contrast_on`: text drawn over a picture gets the contrast guarantee of engine/text_contrast.py (a soft scrim, a frosted blur where the picture is busy, the big word in the calmest third); False = every frame as before

    @property
    def bottom(self) -> int:
        """Lowest y (design units) content may reach: just above the caption band of this frame."""
        return self.frame.content_bottom(self.captions)

    @property
    def top(self) -> int:
        return self.frame.margin_top

    @property
    def box(self):
        """(x0, y0, x1, y1) scenes may use, above the caption band."""
        return self.frame.box(self.captions)


def heading(cv: Canvas, th: Theme, text: str, lt: float, y: float = 96, size: float = 64, ctx: Optional[SceneCtx] = None) -> float:
    """Left-aligned section heading with a draw-on accent underline. Returns y below it. With `ctx` it follows the frame (margin, width, a larger size when
    narrow, wrapped to two lines if needed); without it, it is the landscape heading it always was."""
    if not text:
        return y
    fr = ctx.frame if ctx is not None else DEFAULT_FRAME
    x, wmax = (fr.margin_x, fr.W - 2 * fr.margin_x) if not fr.landscape else (140, 1400)
    if fr.landscape:
        lines = [text]
    else:
        size = size * fr.type_scale
        for _ in range(20):
            lines = cv.wrap(text, "semibold", size, wmax, break_words=False)
            if len(lines) <= 2 or size <= 40:
                break
            size -= 4
        lines = lines[:2]
        while max(cv.measure(l, "semibold", size) for l in lines) > wmax and size > 28:   # one very long word (hyphenated terms) must still fit the frame
            size -= 4
            lines = cv.wrap(text, "semibold", size, wmax, break_words=False)[:2]
        if max(cv.measure(l, "semibold", size) for l in lines) > wmax:   # R408: still wider at the floor: the word is cut (engine/text_fit.py), never drawn past the frame
            lines = cv.wrap(text, "semibold", size, wmax)[:2]
    lim = fr.W - x - 40.0   # the right edge the frame allows (the landscape heading has always been allowed to run past its 1400 column, up to here)
    if fr.landscape and cv.measure(text, "semibold", size) > lim:   # R408: the landscape heading is one line: shrink to fit the frame, then wrap, never past the frame
        while cv.measure(text, "semibold", size) > lim and size > 36:
            size -= 2
        lines = [text] if cv.measure(text, "semibold", size) <= lim else cv.wrap(text, "semibold", size, lim)[:2]
    for k, line in enumerate(lines):   # one smooth entrance, line by line at most (engine/headline_motion.py)
        hm.text(cv, x, y + k * size * 1.2, line, "semibold", size, th.title or th.text, lt, k, len(lines))   # (th.title: a branded video's heading colour; None = the text colour as always)
    yl = y + (len(lines) - 1) * size * 1.2
    bw = min(max(cv.measure(l, "semibold", size) for l in lines), wmax) * ease_out_cubic(progress(lt, 0.2, 0.7))
    cv.rrect(x, yl + size * 1.28, bw, 8, 4, fill=th.accent)
    return yl + size * 1.28 + 40


def parse_number(s: str, lang=None):
    """'$1,250.5M' -> ('$', 1250.5, 1, 'M', True); in a Spanish video '3,3 millones' -> ('', 3.3, 1, ' millones', False). None when there is no number.
    Locale-aware (engine/numfmt.py): the video's language comes from the renderer's scope, so '3,3' is never read as 33."""
    return numfmt.parse_number(s, lang)


def format_number(val: float, decimals: int, comma: bool, lang=None) -> str:
    """The number as the video's language writes it (English 1,250.5; Spanish 1250,5 and 12 345,6)."""
    return numfmt.format_number(val, decimals, comma, lang)
