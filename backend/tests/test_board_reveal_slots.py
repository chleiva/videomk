"""R234: the half-empty board of the "Names" beat is the design, and this pins it (docs/CHARACTER_NECK_AND_BOARD_GAP_2026-11-29.md, part 2).

Owner, 29 Nov 2026: the board of QA video 956ac3c3 showed the heading "Names" and ONE name, "Priya", at the very bottom, with a large empty space between them. The saved beat
(ec0b5dd5) has six board items in nine fixed slots (zones); each appears at the word that names it. At 2.0 s only the heading (0.57 s) and Priya (0.87 s) have been drawn; David
waits for "zusammen" (2.77 s), the handshake for "klatsch" (3.39 s), Mateo for his name (4.64 s). Nothing is placed by reveal order: an item is drawn where it will stay, so the first
one revealed never jumps when the others arrive. These tests keep that rule, and the cue order of the saved beat."""
import json
import os

import numpy as np
import pytest

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "r234", "names_scene_timeline.json")
PKGS = os.environ.get("VECTOR_SCENES_DIR", "/tmp/r206/pkgs")


def _scene():
    return json.load(open(FIX))["scenes"][0]


def test_the_saved_beat_has_fixed_zones_and_cues_in_the_order_of_the_items():
    s = _scene()
    items = s["props"]["board"]["items"]
    zones = {i["id"]: i.get("zone") for i in items if "zone" in i}
    assert zones == {"title": "top", "priya": "bottom", "david": "bottom-left", "hands": "centre", "mateo": "bottom-right"}
    cues = s["cues"]
    assert len(cues) == len(items) and cues == sorted(cues)
    names = [i["id"] for i in items]
    # the heading and Priya come first (she says her own name), then David (not named: tied to a neighbouring word), the handshake ("klatsch"), Mateo
    assert names[:2] == ["title", "priya"] and cues[0] < cues[1] < 1.0
    assert cues[names.index("david")] > 2.0 and cues[names.index("hands")] > 3.0 and cues[names.index("mateo")] > 4.0


def test_the_slots_are_all_distinct_so_no_item_waits_for_a_free_place():
    items = _scene()["props"]["board"]["items"]
    z = [i["zone"] for i in items if "zone" in i]
    assert len(z) == len(set(z)) == 5


@pytest.mark.skipif(not os.path.isdir(os.path.join(PKGS, "tall_rainbow_vertical")), reason="the catalog package of the backdrop is not on this machine")
def test_priya_does_not_move_when_the_rest_of_the_board_arrives(monkeypatch):
    monkeypatch.setenv("VECTOR_SCENES_DIR", PKGS)
    from engine.renderer import Renderer
    from engine.scenes.elements import presenter as pe

    tl = json.load(open(FIX))
    t0 = float(tl["scenes"][0]["start"])
    boxes = []
    for t in (2.0, 6.0):
        pe.release()
        a = np.array(Renderer(tl).frame_at(t0 + t).convert("RGB")).astype(int)
        dark = a[700:800, 440:640].sum(axis=2) < 150            # the ink of the word "Priya" (the board is cream, the ink black)
        ys, xs = np.nonzero(dark)
        boxes.append((int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())))
    assert boxes[0] == boxes[1], boxes                           # the same pixels at 2 s (alone with the heading) and at 6 s (the whole board)
    # and at 2 s the middle of the board is empty (that is the half-empty board of the report): no ink between the heading and Priya
    pe.release()
    a = np.array(Renderer(tl).frame_at(t0 + 2.0).convert("RGB")).astype(int)
    assert (a[470:690, 100:980].sum(axis=2) < 200).sum() == 0
