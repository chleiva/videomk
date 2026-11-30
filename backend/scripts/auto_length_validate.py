#!/usr/bin/env python3
"""R283: what Auto would have recommended for the recorded QA runs (tests/fixtures/auto_length/recorded_runs.json), next to the length that was asked and what the video used and left out.
Pure arithmetic (no model, no AWS, USD 0): `python backend/scripts/auto_length_validate.py` prints the markdown table of docs/AUTO_LENGTH_2026-11-30.md."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import auto_length, plans   # noqa: E402
from engine import clip_capacity, curate   # noqa: E402,F401  (curate needs PIL: only the shared constants are read below)


def videos_of(case):
    out = [{"source_s": c["s"], "used_s": min(c["s"], 15.0), "speech": "x" if c["speech"] else "", "origin": "clip"} for c in case["clips"]]
    out += [{"source_s": s, "used_s": 15.0, "speech": "", "origin": "library"} for s in case["long_s"]]
    return out


def assets_of(case, minutes):
    """The videos as the capacity rule sees them (quote_api.Facts.assets with the digest estimate)."""
    from quote_api import Facts
    f = Facts()
    f.photos = case["photos"]
    f.videos = videos_of(case)
    return f.assets(True)


def run(cases=None, photo_s=None):
    from common import pricing
    from engine import format_options
    plans.set_config({"auto_length_photo_s": photo_s} if photo_s else None)
    cases = cases or json.load(open(os.path.join(HERE, "..", "tests", "fixtures", "auto_length", "recorded_runs.json")))["cases"]
    rows = []
    for c in cases:
        vids = videos_of(c)
        a = auto_length.recommend(photos=c["photos"], videos=vids, text="", plan_max_minutes=None, cfg=plans.config())
        m = a["minutes"]
        cap_at_asked = pricing.capacity(c["asked_s"] / 60.0, c["photos"], assets_of(c, c["asked_s"] / 60.0), presets=format_options.LENGTH_PRESETS)
        cap_at_auto = pricing.capacity(m, c["photos"], assets_of(c, m), presets=format_options.LENGTH_PRESETS)
        n_items = c["photos"] + len(vids)
        tight = next((x for x in auto_length.steps_down(720.0)[::-1] if pricing.capacity(x / 60.0, c["photos"], assets_of(c, x / 60.0), presets=format_options.LENGTH_PRESETS)["fits_all"]), None)   # the shortest length the engine's own rule (1 s a photo) says fits everything
        rows.append({"id": c["id"], "items": n_items, "asked_s": c["asked_s"], "left_out": c["left_out"], "auto_s": a["seconds"], "fits_at_asked": cap_at_asked["fits_all"], "fits_at_auto": cap_at_auto["fits_all"], "tightest_fit_s": tight,
                     "s_per_item_auto": round(a["seconds"] * 0.85 / max(1, n_items), 1), "picture_s": a["facts"]["picture_seconds"], "credits_min": pricing.started_minutes(a["seconds"] / 60.0)})
    return rows


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--photo-s":
        for r in run(photo_s=float(sys.argv[2])):
            print(r["id"], r["auto_s"])
        return
    rows = run()
    print("| run | items | asked | left out then | Auto | capacity fits at asked | capacity fits at Auto | tightest length that fits | s per item at Auto |")
    print("|---|---|---|---|---|---|---|---|---|")
    fmt = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"   # noqa: E731
    for r in rows:
        print(f"| {r['id']} | {r['items']} | {fmt(r['asked_s'])} | {r['left_out']} | {fmt(r['auto_s'])} | {'yes' if r['fits_at_asked'] else 'no'} | {'yes' if r['fits_at_auto'] else 'no'} | {fmt(r['tightest_fit_s']) if r['tightest_fit_s'] else '-'} | {r['s_per_item_auto']} |")


if __name__ == "__main__":
    main()
