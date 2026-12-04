#!/usr/bin/env python3
"""R521 (docs/PICTURES_CHOICE_BUILD_R521.md, the R516 scorecard): the deterministic part of the picture scorecard, read from a finished video's timeline JSON. No model, no network, USD 0.

  python backend/scripts/pictures_scorecard_r521.py <timeline_r1.json> [<plan_r1.json>]

Prints one JSON object:
  1 picture_seconds_share   share of the timeline's seconds with a picture-class scene (photograph, gallery, clip, map) that has its media     (baseline 292666c3: 0.0; aim >= 0.5)
  2 longest_without_s       the longest stretch of seconds without one                                                                     (65.2; aim <= 8)
  3 first_picture_s         when the first one starts (None = never)                                                                       (never; aim <= 4)
  5 kinds / max_same_run    distinct scene kinds and the longest run of one kind                                                           (9 kinds; aim: no kind more than twice in a row)
  8 dark_light_flips        changes between a picture or backdrop scene (dark) and a plain scene on the light paper theme                  (aim 0)
    illustrations, illustrative_clips   generated pictures and generic clips shown (labelled)
    pictures (plan)         the plan's picture rule and delivered record, when the plan is given
The other lines of the scorecard (reveal gaps from frame differences, unspoken on-screen words, named things shown, wrong pictures, cost, the owner's blind rating) are read by the lead
from the video and its row, as R516 section 6 says.
"""
import json
import sys
from typing import Any, Dict, Optional


def _is_picture(sc: Dict[str, Any]) -> bool:
    t, p = sc.get("type"), sc.get("props") or {}
    if t == "map":
        return True
    if t in ("image", "annotated_image", "photo_frame"):
        return bool(p.get("asset") or p.get("photo"))
    if t in ("gallery", "photo_collage"):
        return bool(p.get("assets") or p.get("photos"))
    if t == "clip":
        return bool(p.get("asset") or p.get("clip_asset") or p.get("user_clip"))
    return False


def score(tl: Dict[str, Any], plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    scenes = [s for s in tl.get("scenes") or [] if isinstance(s, dict)]
    total = sum(float(s.get("duration") or 0) for s in scenes) or 1.0
    t, run, best, first, pic_s = 0.0, 0.0, 0.0, None, 0.0
    kinds, same, max_same, prev = set(), 0, 0, None
    flips, prev_dark = 0, None
    light = str(tl.get("theme") or "") == "paper"
    for s in scenes:
        d = float(s.get("duration") or 0)
        pic = _is_picture(s)
        if pic:
            pic_s += d
            first = t if first is None else first
            run = 0.0
        else:
            run += d
            best = max(best, run)
        kinds.add(s.get("type"))
        same = same + 1 if s.get("type") == prev else 1
        max_same, prev = max(max_same, same), s.get("type")
        dark = pic or bool((s.get("props") or {}).get("backdrop")) or not light
        if prev_dark is not None and dark != prev_dark:
            flips += 1
        prev_dark = dark
        t += d
    out = {"scenes": len(scenes), "picture_scenes": sum(1 for s in scenes if _is_picture(s)), "picture_seconds_share": round(pic_s / total, 3), "longest_without_s": round(best, 1),
           "first_picture_s": None if first is None else round(first, 1), "kinds": len(kinds), "max_same_run": max_same, "dark_light_flips": flips,
           "illustrations": sum(1 for s in scenes if (s.get("props") or {}).get("illustration")),
           "illustrative_clips": sum(1 for s in scenes if s.get("type") == "clip" and (s.get("props") or {}).get("pic_kind") == "illustrative")}
    if plan and isinstance(plan.get("pictures"), dict):
        out["pictures"] = {k: plan["pictures"].get(k) for k in ("asked", "by", "resolved", "tier", "why", "planned", "delivered")}
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    tl = json.load(open(a[0]))
    plan = json.load(open(a[1])) if len(a) > 1 else None
    print(json.dumps(score(tl, plan), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
