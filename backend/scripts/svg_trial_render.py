#!/usr/bin/env python3
"""R386 trial: draw a library-format drawing package with the REAL engine drawing renderer (engine/whiteboard: core.raster_package, Board.place, Board.place_under, looks).

A package is the format of w/<id>.json (docs/LIBRARY_ON_DEMAND.md). `still()` shows a finished drawing in a look, `draw_on()` returns frames of the pen drawing it.
Mirrors the 'draw' branch of whiteboard/spec.py (outline in the look's ink, pastel fills under it after the pen, neon = outline only, one neon colour).
Trial tooling only: nothing here registers or deploys anything.
"""
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine.whiteboard import board as bd  # noqa: E402
from engine.whiteboard import core, looks  # noqa: E402
from engine.whiteboard.spec import FILLS, INKS, LINE  # noqa: E402

BOX = 520.0          # board units a drawing is fitted into (a card-sized object on a 3840-unit board is of this order)
PAD = 40.0
SIDE = int(BOX + 2 * PAD)


def load(path: str) -> Dict[str, Any]:
    p = json.load(open(path, encoding="utf-8"))
    p["strokes"] = [np.asarray(s, np.float64) for s in p["strokes"]]
    return p


def _build(pkg: Dict[str, Any], look: str, n: int = 0, t0: float = 0.5, t1: float = 3.0):
    k = min(BOX / pkg["w"], BOX / pkg["h"])
    board = bd.Board(SIDE, SIDE, 1.0, paper=(looks.paper_of(look) if look != "paper" else bd.PAPER), look=look)
    r = core.raster_package(pkg, k, line_px=LINE * (0.82 if pkg["h"] * k < 230 else 1.0))
    x, y = (SIDE - pkg["w"] * k) / 2, (SIDE - pkg["h"] * k) / 2
    if look == "neon":
        col = looks.neon_for(pkg.get("id", "x"), n)
    elif look == "night":
        col = looks.ink_of("night", "black", INKS)
    else:
        col = INKS["black"]
    board.place(r, x, y, col, t0, t1)
    tf = t1 + 0.06
    if look != "neon":
        for fa, name in zip(r["fills"], pkg.get("fill_colours") or []):
            if name in FILLS and (fa > 0.3).sum() > 40:
                c = FILLS[name]
                if look == "night":
                    c = looks.fill_for(look, c)
                d = float(np.clip(float((fa > 0.3).sum()) / 260000.0, 0.22, 0.6))
                board.place_under(fa, x, y, c, tf, tf + d, opacity=0.92, tip_colour=tuple(int(v * 0.82) for v in c))
                tf += d + 0.05
    board.finish()
    return board, tf + 0.5


def still(pkg: Dict[str, Any], look: str = "paper", n: int = 0) -> Image.Image:
    board, t_end = _build(pkg, look, n)
    return board.frame(t_end + 1.0, (0.0, 0.0, float(SIDE)), (SIDE, SIDE), tip=False).convert("RGB")


def draw_on(pkg: Dict[str, Any], look: str = "paper", fractions=(0.0, 0.25, 0.5, 0.75, 1.0)) -> List[Image.Image]:
    """Frames at shares of the OUTLINE drawing time (0.5 s .. 3.0 s), the last one after the colouring."""
    board, t_end = _build(pkg, look)
    out = []
    for f in fractions:
        t = 0.5 + 2.5 * f if f < 1 else t_end + 1.0
        out.append(board.frame(t, (0.0, 0.0, float(SIDE)), (SIDE, SIDE), tip=f < 1).convert("RGB"))
    return out


if __name__ == "__main__":
    p = load(sys.argv[1])
    still(p, sys.argv[2] if len(sys.argv) > 2 else "paper").save(sys.argv[3] if len(sys.argv) > 3 else "still.png")
