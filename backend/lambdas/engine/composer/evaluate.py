"""The plan-quality rubric: does a timeline satisfy each STRUCTURAL expectation of a request? Pure, no model, no render.

An expectation is a small dict of typed checks (the golden set, tests/fixtures/composer_r343/golden_requests.json, writes one per natural request). `check(timeline, expect)` returns the list of failed checks
(empty = the plan is good). The same function judges a scripted plan, a recorded model answer in CI, and a live plan in a small on-demand run; nothing here needs a video.

keys (all optional; a key that is absent is not checked):
  aspect                     "16:9" | ...                           the frame asked for
  layout                     "split" | "full" | "pip"               the family of the layout (stacked or side by side both count as split)
  own_voice_kept             true                                   the person's own voice is kept whole, at normal speed
  board_min_items            n                                      a sketchboard with at least n items, each tied to a spoken time inside the video
  board_covers               0..1                                   the share of the video's time a board page is on screen
  animated_person_panel      true                                   the person's recording panel has a zoom or a rotation animation
  captions                   true | false
  music                      true | false                           music present (and then under the voice: the validator's rule) / absent
  titles_min                 n                                      headlines or lower thirds
  pictures_min               n                                      stills (stock, generated or own)
  charts_min                 n
  max_graphics_at_once       n
  duration                   [lo, hi]                               seconds
  max_credits                n                                      the credits of the plan
  only_media_from            ["R1"]                                 no source other than these
  forbid_kinds               ["picture", ...]                       clip kinds that must not appear (cartoon only when asked, no pictures when "only my footage")
"""
from typing import Any, Dict, List

from . import credits as credits_mod
from . import geometry as geo
from . import validate as val
from .schema import KINDS, Timeline


def family(layout: str) -> str:
    return "split" if layout.startswith("split") else ("pip" if layout.startswith("pip") else "full")


def check(tl: Timeline, expect: Dict[str, Any]) -> List[str]:
    fails: List[str] = []
    errs = val.errors(val.validate(tl))
    if errs:
        fails.append("validator: " + ", ".join(sorted({p.code for p in errs})))
    if "aspect" in expect and tl.aspect != expect["aspect"]:
        fails.append(f"aspect {tl.aspect} != {expect['aspect']}")
    if "layout" in expect and family(tl.layout) != expect["layout"]:
        fails.append(f"layout {tl.layout} is not {expect['layout']}")
    media = tl.clips("media")
    if expect.get("own_voice_kept"):
        pol = tl.audio_policy
        if not pol.get("keep_own_voice") or not any(c.audio.get("keep") for c in media):
            fails.append("own voice not kept")
    boards = tl.clips("board")
    if "board_min_items" in expect:
        n = sum(len(b.props.get("items") or []) for b in boards)
        if n < expect["board_min_items"]:
            fails.append(f"board has {n} items, wanted {expect['board_min_items']}")
        for b in boards:
            for it in b.props.get("items") or []:
                if not (b.t0 - 0.05 <= it["say_t"] <= b.t1 + 0.05):
                    fails.append(f"board item {it['id']} not tied to a time inside its page")
    if "board_covers" in expect and tl.duration:
        cov = min(1.0, sum(b.t1 - b.t0 for b in boards) / tl.duration)
        if cov < expect["board_covers"]:
            fails.append(f"board is on screen {cov:.0%} of the video, wanted {expect['board_covers']:.0%}")
    if expect.get("animated_person_panel") and not any(c.anim.get("zoom") or c.anim.get("rotate") for c in media):
        fails.append("the person's panel is not animated")
    for key, kind in (("captions", "captions"), ("music", "music")):
        if key in expect and bool(tl.clips(kind)) != bool(expect[key]):
            fails.append(f"{kind} {'missing' if expect[key] else 'present'}")
    for key, kind in (("titles_min", None), ("pictures_min", "picture"), ("charts_min", "chart")):
        if key in expect:
            n = len(tl.clips("title")) + len(tl.clips("lower_third")) if kind is None else len(tl.clips(kind))
            if n < expect[key]:
                fails.append(f"{key}: {n} < {expect[key]}")
    if "duration" in expect and not (expect["duration"][0] <= tl.duration <= expect["duration"][1]):
        fails.append(f"duration {tl.duration:.1f}s outside {expect['duration']}")
    if "max_credits" in expect and credits_mod.units(tl)["credits"] > expect["max_credits"]:
        fails.append(f"credits {credits_mod.units(tl)['credits']} > {expect['max_credits']}")
    if "only_media_from" in expect and any(c.src and c.src not in expect["only_media_from"] for c in tl.clips() if c.kind in ("media", "picture")):
        fails.append("uses a source it should not")
    for k in expect.get("forbid_kinds", []):
        if k in KINDS and tl.clips(k):
            fails.append(f"forbidden clip kind {k} present")
    if "max_graphics_at_once" in expect:
        gfx = [c for c in tl.clips() if c.kind in ("title", "lower_third", "sticker")]
        worst = max((sum(1 for o in gfx if o.t0 < c.t1 and c.t0 < o.t1) for c in gfx), default=0)
        if worst > expect["max_graphics_at_once"]:
            fails.append(f"{worst} graphics at once")
    return fails
