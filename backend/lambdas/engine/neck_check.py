"""The neck instrument (R234, docs/CHARACTER_NECK_AND_BOARD_GAP_2026-11-29.md): where a character's chin meets its body, measured on the pixels the video draws.

The owner saw a doctor ("Priya") whose head floated above her coat: the torso drawing has an empty (transparent) patch where the neck and the top of the chest belong, so the
backdrop showed through between chin and collar. Every cut-out character is drawn the same way (head over torso, the chin on the collar), so one check covers the whole library.

For a character and a pose the head and the body are drawn separately (`Presenter.draw(only=...)`), in units (the head is 100 units tall), and in the strip under the chin
(NECK_BAND_U either side of the centre line) three numbers are read:
  see_through   the deepest run of EMPTY pixels under the chin before the body starts (a hole where the neck should be)   0 = none
  overlap       how far the head covers the body: the body's highest pixel in the strip against the chin line (what the head hides; 0 or more = no gap)
  neck          rows of the character's own skin colour between the chin and the clothes: a visible neck (0 in the flat style where the chin rests on the collar)
Verdicts (percent of the head's height, i.e. units): GAP (see_through over 1), SUNK (overlap over 22: the collar is buried), LONG (neck over 30), else ok. `style` says what
the character shows: "neck" (a skin neck of 5 units or more) or "chin on collar".
"""
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from . import vector_presenter as vp

MAX_GAP_U = 1.0
MAX_OVERLAP_U = vp.NECK_MAX_OVERLAP
MAX_NECK_U = 30.0
MIN_NECK_U = 5.0
PPU = 3.0            # pixels per unit: 0.33 unit per pixel


def _poses() -> Dict[str, Dict[str, Any]]:
    """Rest and the extremes the animation reaches (character_gestures: head_dy = breath 0..1 minus 1.7 for a nod, a shrug lifts the shoulders by 3.6 and the neck by half, the torso
    breathes by 1.3 percent, a lean of up to 2 degrees)."""
    return {
        "rest": {},
        "breath_up": {"head_dy": 1.0, "torso_sy": 1.013},
        "nod": {"head_dy": -1.7, "head_sy": 0.988},
        "shrug": {"shrug": 3.6, "head_dy": 1.0, "head_tilt": 5.0},
        "lean_left": {"lean": -2.0},
        "lean_right": {"lean": 2.0},
        "worst_up": {"shrug": 3.6, "head_dy": 1.0, "torso_sy": 1.013, "lean": 2.0},
    }


def _layers(cid: str, pose: Dict[str, Any], ppu: float = PPU) -> Tuple[np.ndarray, np.ndarray, float, float]:
    pr = vp.load(cid, ppu)
    W, H = int(260 * ppu), int(340 * ppu)
    ground = H - 8 * ppu
    cx = W / 2
    out = []
    for only in ("head", "body"):
        fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pr.draw(fr, cx, ground, pose, only=only)
        out.append(np.array(fr))
    return out[0], out[1], cx, ground


def measure(cid: str, pose: Optional[Dict[str, Any]] = None, ppu: float = PPU) -> Dict[str, Any]:
    """-> {see_through, overlap, neck, chin_y, skin} in units for one character in one pose."""
    head, body, cx, ground = _layers(cid, pose or {}, ppu)
    ha, ba = head[..., 3] > 96, body[..., 3] > 96
    half = int(vp.NECK_BAND_U * ppu)
    centre = range(int(cx) - int(8 * ppu), int(cx) + int(8 * ppu) + 1)
    chin_row = max(int(np.nonzero(ha[:, c])[0][-1]) for c in centre if ha[:, c].any())          # the lowest head pixel near the centre line
    low_cols = [c for c in centre if ha[:, c].any() and int(np.nonzero(ha[:, c])[0][-1]) >= chin_row - int(2 * ppu)]
    c0 = int(round(sum(low_cols) / len(low_cols)))                                              # the chin's own centre (a lean carries it sideways)
    cols = range(c0 - half, c0 + half + 1)
    skin = np.median(head[max(0, chin_row - int(6 * ppu)):chin_row - 1, c0 - int(3 * ppu):c0 + int(3 * ppu) + 1][ha[max(0, chin_row - int(6 * ppu)):chin_row - 1, c0 - int(3 * ppu):c0 + int(3 * ppu) + 1]][:, :3], axis=0)
    gaps, tops = [], []
    for c in cols:
        below = ba[chin_row + 1:, c]
        nz = np.nonzero(below)[0]
        gaps.append(float(nz[0]) / ppu if nz.size else 99.0)                     # empty pixels under the chin until the body starts
        col = ba[:chin_row + 1, c]
        up = 0
        r = chin_row
        while r >= 0 and ba[r, c]:
            up += 1
            r -= 1
        tops.append(up / ppu)                                                    # body pixels hidden behind the head, contiguous up from the chin line
    see_through = max(gaps)
    overlap = min(tops) if see_through <= 0 else -see_through
    # visible neck: rows under the chin where the centre line shows the character's own skin colour
    neck = 0
    r = chin_row + 1
    while r < body.shape[0] and ba[r, c0] and np.abs(body[r, c0, :3].astype(int) - skin.astype(int)).sum() < 60 and neck < 60 * ppu:
        neck += 1
        r += 1
    return {"see_through": round(see_through, 2), "overlap": round(overlap, 2), "neck": round(neck / ppu, 2), "chin_y": round((ground - chin_row) / ppu, 1),
            "skin": [int(v) for v in skin]}


def verdict(m: Dict[str, Any]) -> str:
    if m["see_through"] > MAX_GAP_U:
        return "GAP"
    if m["overlap"] > MAX_OVERLAP_U:
        return "SUNK"
    if m["neck"] > MAX_NECK_U:
        return "LONG"
    return "ok"


def style(m: Dict[str, Any]) -> str:
    return "neck" if m["neck"] >= MIN_NECK_U else "chin on collar"


def characters() -> List[str]:
    import os
    return sorted(d for d in os.listdir(vp.DIR) if os.path.isfile(os.path.join(vp.DIR, d, "manifest.json")))


def check_all(poses: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
    """-> {character: {pose: measurement + verdict}} for every character of the library and every pose of `_poses`."""
    P = _poses()
    out: Dict[str, Dict[str, Any]] = {}
    for cid in characters():
        out[cid] = {}
        for name in (poses or list(P)):
            m = measure(cid, P[name])
            m["verdict"] = verdict(m)
            out[cid][name] = m
    return out
