#!/usr/bin/env python3
"""R434: the layout numbers of a sketchboard with a cast, today (v1 stage plan, v2 layout table) against v3, from the layout functions themselves (no rendering, no model, USD 0).
Board share = the board's rectangle as a share of the frame. Figure = head to feet as a share of the frame height. usage: sketchboard_measure_r434.py [OUT.json]"""
import json
import os
import sys

REPO = os.environ.get("R434_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(REPO, "backend", "lambdas"))
os.environ.setdefault("PRESENTERS", "1")

from engine import cartoon_hero as CH, cartoon_layout as CL, sketchboard_layout as SB  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.scenes import registry  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.elements import presenter as el  # noqa: E402

BD = {"16:9": "rainbow_meadow", "1:1": "rainbow_meadow", "9:16": "tall_rainbow_vertical", "4:5": "tall_rainbow_vertical"}
ITEMS = [{"id": "t", "write": "What if?", "zone": "top"}, {"id": "c", "draw": "sun", "zone": "left"}]
CASTS = {1: ["fox"], 2: ["fox", "owl"]}


def lay_of(aspect, platform, mode, speaker, n, bd):
    registry.load_all()
    props = registry.ELEMENTS["presenter"].sanitize({"character": speaker, **({"cast": CASTS[n]} if n > 1 else {}), "backdrop": bd, "board": {"items": ITEMS}})
    fr = Frame.parse(aspect, "1080p")
    if mode != "v1":
        fr = CL.stage_frame(fr, platform)
    ctx = SceneCtx(cartoon_layout="v1" if mode == "v1" else "v2", captions=True, frame=fr, sketchboard_layout="v3" if mode == "v3" else None)
    lay = el.layout(props, ctx)
    W, H = float(fr.W), float(fr.H)
    c = lay["content"]
    figs = lay.get("figures") or [{"character": speaker, "x": lay["x"], "ppu": lay["ppu"], "ground": lay["ground"]}]
    return {"share": (c[2] - c[0]) * (c[3] - c[1]) / (W * H), "w": (c[2] - c[0]) / W, "h": (c[3] - c[1]) / H, "top": c[1] / H,
            "figs": {f["character"]: round(f["ppu"] * CH.SIZE[f["character"]] * CH.ABOVE[f["character"]] / H / CH.SIZE[f["character"]], 3) for f in figs},
            "feet": round(min(f["ground"] for f in figs) / H, 3), "id": lay.get("layout_id")}


def main() -> None:
    rows = []
    for aspect in ("9:16", "16:9", "1:1", "4:5"):
        for platform in (("other", "tiktok") if aspect == "9:16" else ("tiktok",)):
            for n in (1, 2):
                for bd_name, bd in (("owner backdrop", BD[aspect]), ("drawn ground", "ground_floor")):
                    row = {"aspect": aspect, "platform": platform, "cast": n, "backdrop": bd_name}
                    for mode in ("v1", "v2", "v3"):
                        row[mode] = {sp: lay_of(aspect, platform, mode, sp, n, bd) for sp in CASTS[n]}
                    rows.append(row)
    if len(sys.argv) > 1:
        json.dump(rows, open(sys.argv[1], "w"), indent=1)
    print("| shape | platform | cast | backdrop | board v1 | board v2 | board v3 | v3 / v2 | figures v2 (fox speaks / owl speaks) | figures v3 | feet v2 -> v3 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        sp = CASTS[r["cast"]][0]
        v1, v2, v3 = r["v1"][sp], r["v2"][sp], r["v3"][sp]
        f2 = " / ".join(str(r["v2"][s]["figs"]) for s in CASTS[r["cast"]])
        print(f"| {r['aspect']} | {r['platform']} | {r['cast']} | {r['backdrop']} | {v1['share']:.1%} | {v2['share']:.1%} ({v2['id']}) | {v3['share']:.1%} | x{v3['share'] / v2['share']:.2f} | {f2} | {v3['figs']} | {v2['feet']:.3f} -> {v3['feet']:.3f} |")


if __name__ == "__main__":
    main()
