"""R457: the calm transitions between two scenes, and the creator's choice of them (docs/CREATE_API.md "Transitions").

The calm renderer (engine/renderer.py `_compose`) had ONE transition: a 0.4 s crossfade (`fade`), or none. It always has both pictures at a scene change (the incoming scene and the outgoing
one holding its last state), so the others below are compositions of those same two pictures: no new render path, no new asset, the same length and the same audio.

    fade   the crossfade (the default; a timeline whose scenes say `fade` renders byte for byte as before)
    dip    the outgoing picture fades to black, then the incoming one fades up (a pause for breath: chapter starts)
    push   the incoming picture slides in from the right and pushes the outgoing one out to the left
    wipe   the incoming picture is revealed from left to right behind a soft edge

Which one a scene gets is decided by code at timeline time (`assign`) from the create option `transitions`: one name for every scene change, or `mix` (a fixed, calm rule: chapter starts dip,
every third other change is a push or a wipe in turn, the rest fade). A scene whose transition is already `none` (the first scene, boards that continue one another) is never touched.
Pure and deterministic: no model, no randomness.
"""
from typing import Any, Dict, List, Optional, Sequence

from PIL import Image

from . import format_options

CHOICES = format_options.TRANSITIONS        # what the create option `transitions` may say
KINDS = tuple(c for c in CHOICES if c != "mix")   # what a scene's `transition` may say besides "none"
DEFAULT = format_options.DEFAULT_TRANSITIONS
WIPE_FEATHER = 0.10                         # the soft edge of a wipe, as a share of the width
_BLACK = (0, 0, 0)


def clean(value: Any) -> Optional[str]:
    """The create option as stored in the plan: one of CHOICES, or None (absent, the default, anything unknown: today's crossfade)."""
    v = str(value or "").strip().lower()
    return v if v in CHOICES and v != DEFAULT else None


def _smooth(a: float) -> float:
    a = max(0.0, min(1.0, a))
    return a * a * (3 - 2 * a)


def blend(kind: str, held: Image.Image, img: Image.Image, a: float) -> Image.Image:
    """The picture at progress `a` (0 = only the outgoing `held`, 1 = only the incoming `img`) of a transition of this kind. An unknown kind is the crossfade."""
    if held.size != img.size or held.mode != img.mode:
        held = held.convert(img.mode).resize(img.size)
    k = _smooth(a)
    if kind == "dip":
        black = Image.new(img.mode, img.size, _BLACK)
        return Image.blend(held, black, _smooth(a * 2)) if a < 0.5 else Image.blend(black, img, _smooth(a * 2 - 1))
    if kind == "push":
        w = img.width
        dx = int(round(w * k))
        out = Image.new(img.mode, img.size, _BLACK)
        out.paste(held, (-dx, 0))
        out.paste(img, (w - dx, 0))
        return out
    if kind == "wipe":
        w = img.width
        f = max(1.0, WIPE_FEATHER * w)
        edge = k * (w + f)   # the edge travels from 0 to w + feather, so the wipe starts on the outgoing picture alone and ends on the incoming one alone
        row = Image.new("L", (w, 1))
        row.putdata([int(round(255 * max(0.0, min(1.0, (edge - x) / f)))) for x in range(w)])
        return Image.composite(img, held, row.resize(img.size, Image.NEAREST))
    return Image.blend(held, img, k)


def mix_for(index: int, chapter_start: bool) -> str:
    """The `mix` rule for the change INTO scene `index` (0-based position among the changes that may be styled): chapter starts dip; of the others, every third is a push or a wipe in turn."""
    if chapter_start:
        return "dip"
    if index % 3 == 2:
        return "push" if (index // 3) % 2 == 0 else "wipe"
    return "fade"


def assign(scenes: List[Dict[str, Any]], choice: Any, chapter_starts: Sequence[float] = ()) -> Dict[str, int]:
    """Writes `transition` on the scenes of a timeline from the creator's choice (in place) -> how many scenes got each kind ({} when the choice is the default: nothing is touched).
    Only a scene that would crossfade (`transition` == "fade", not the first scene) is changed; `chapter_starts` are the start times of the chapters (timeline `chapters[].start`)."""
    choice = clean(choice)
    if not choice:
        return {}
    starts = {round(float(s), 3) for s in chapter_starts}
    out: Dict[str, int] = {}
    n = 0
    for i, sc in enumerate(scenes):
        if i == 0 or sc.get("transition", DEFAULT) != DEFAULT:
            continue
        kind = mix_for(n, round(float(sc.get("start") or 0.0), 3) in starts) if choice == "mix" else choice
        n += 1
        sc["transition"] = kind
        out[kind] = out.get(kind, 0) + 1
    return out
