"""R544: the two cheap defects of the R522 review, in diagram v3's versus. Offline, USD 0."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine.scenes import diagram_v3 as DV  # noqa: E402
from tests.test_diagram_v3_r541 import VERSUS, render  # noqa: E402


def test_versus_draws_no_empty_slot_before_its_row_is_said_and_the_row_label_is_phone_legible(monkeypatch):
    states, sizes = [], []
    orig_surface, orig_fit = DV.surface, DV.fit
    monkeypatch.setattr(DV, "surface", lambda f, x, y, w, h, r, st: (states.append(st), orig_surface(f, x, y, w, h, r, st))[1])

    def rec_fit(cv, text, weight, size, *a, **k):
        got = orig_fit(cv, text, weight, size, *a, **k)
        if text == "ACROSS TOWN":
            sizes.append((cv.W, got[0]))
        return got
    monkeypatch.setattr(DV, "fit", rec_fit)
    for aspect in ("16:9", "4:5", "1:1", "9:16"):
        states.clear()
        render("versus", VERSUS, aspect, 0.1)
        assert "future" not in states and states.count("hero") == 2     # only the two names at the first frame
        render("versus", VERSUS, aspect, 5.0)                           # every row shown; a label that does not fit whole would have made the scene fall back
    assert len(sizes) >= 4 and min(s for _, s in sizes) >= 24 and max(s for _, s in sizes) >= 30   # was 26 design px, about 12 px on a 960-wide preview
