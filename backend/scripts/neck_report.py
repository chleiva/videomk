#!/usr/bin/env python3
"""The neck check as a table (R234, docs/CHARACTER_NECK_AND_BOARD_GAP_2026-11-29.md). No model, no network.

  python backend/scripts/neck_report.py            # the code as it is: every character, rest and the worst pose of the animation
  python backend/scripts/neck_report.py --before   # the same with the old head anchoring (the bottom edge of the drawing) and no filled notch, no clamp, no bear drop
Columns (units, the head is 100): gap = backdrop visible under the chin; overlap = body the head covers (negative = gap); neck = skin neck shown; verdict as in engine/neck_check.py."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from engine import neck_check as nc  # noqa: E402
from engine import vector_presenter as vp  # noqa: E402


def main() -> None:
    if "--before" in sys.argv:
        vp._chin_pad = lambda *a, **k: 0.0                       # type: ignore[assignment]
        vp.fill_neck = lambda t, *a, **k: t                      # type: ignore[assignment]
        vp.Presenter.head_rise = lambda self, p, sk: p.get("head_dy", 0.0)      # type: ignore[assignment]
        orig = vp.Presenter.__init__

        def init(self, folder, ppu, size=1.0):
            orig(self, folder, ppu, size)
            self.neck_drop = 0.0
        vp.Presenter.__init__ = init                              # type: ignore[assignment]
        vp.load.cache_clear()
    t = nc.check_all(["rest", "worst_up"])
    print("| character | rest gap | rest overlap | rest neck | style | worst-pose gap | worst-pose overlap | verdict |")
    print("|---|---|---|---|---|---|---|---|")
    for cid, d in t.items():
        r, w = d["rest"], d["worst_up"]
        v = r["verdict"] if r["verdict"] != "ok" else w["verdict"]
        print(f"| {cid} | {r['see_through']:.1f} | {r['overlap']:.1f} | {r['neck']:.1f} | {nc.style(r)} | {w['see_through']:.1f} | {w['overlap']:.1f} | {v} |")


if __name__ == "__main__":
    main()
