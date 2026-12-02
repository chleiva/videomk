"""R386: the SVG drawing gate (scripts/svg_drawing_check.py) is deterministic and the trial drawings pass it and become engine-readable packages."""
import glob
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import svg_drawing_check as chk  # noqa: E402

TRIAL = sorted(glob.glob(os.path.join(HERE, "..", "..", "docs", "svg_trial_r386", "*.svg")))
GOOD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 520"><g id="fills"><rect data-fill="yellow" x="30" y="30" width="460" height="460" rx="40"/></g>'
        '<g id="ink" fill="none" stroke="#000" stroke-width="16" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="30" y="30" width="460" height="460" rx="40"/><path d="M100 100 H420"/><path d="M100 200 H420"/><path d="M100 300 H420"/><path d="M100 400 H420"/><circle cx="260" cy="260" r="60"/></g></svg>')


def errs(svg):
    return " | ".join(chk.check(svg)["errors"])


def test_good_passes():
    r = chk.check(GOOD)
    assert r["ok"], r["errors"]
    assert r["stats"]["ink_strokes"] == 6


def test_twenty_trial_drawings_exist_and_pass():
    assert len(TRIAL) == 20
    for f in TRIAL:
        r = chk.check(open(f, encoding="utf-8").read())
        assert r["ok"], (os.path.basename(f), r["errors"])


@pytest.mark.parametrize("bad,needle", [
    (GOOD.replace("</g></svg>", "<text>x</text></g></svg>"), "text"),
    (GOOD.replace("</g></svg>", '<image href="x.png"/></g></svg>'), "image"),
    (GOOD.replace("<g id=\"fills\">", "<script>alert(1)</script><g id=\"fills\">"), "script"),
    (GOOD.replace('stroke-width="16"', 'stroke-width="40"'), "stroke-width"),
    (GOOD.replace('stroke-width="16"', 'stroke-width="6"'), "stroke-width"),
    (GOOD.replace('viewBox="0 0 520 520"', 'viewBox="0 0 1500 1500"'), "viewBox"),
    (GOOD.replace('data-fill="yellow"', 'data-fill="magenta"'), "data-fill"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="m100 400 h320"/>'), "not allowed"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="M100 400 H420 M100 420 H420"/>'), "subpath"),
    (GOOD.replace('<circle cx="260" cy="260" r="60"/>', "").replace('<path d="M100 400 H420"/>', "").replace('<path d="M100 300 H420"/>', ""), "ink strokes"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="M100 400 H420" style="stroke:red"/>'), "style"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="M100 400 H420" stroke-width="30"/>'), "own stroke-width"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="M100 400 H105"/>'), "speck"),
    (GOOD.replace('<path d="M100 400 H420"/>', '<path d="M100 100 H420"/>'), "duplicates"),
    (GOOD.replace('stroke-linecap="round"', 'stroke-linecap="butt"'), "round"),
    (GOOD.replace('<rect x="30" y="30" width="460" height="460" rx="40"/><path', '<rect x="30" y="30" width="700" height="460" rx="40"/><path'), "leaves the viewBox"),
    (GOOD.replace("<g id=\"ink\"", "<g id=\"ink\" onclick=\"x()\""), "event attribute"),
    (GOOD.replace("<svg ", "<!DOCTYPE svg [<!ENTITY a 'b'>]><svg "), "DOCTYPE"),
    ("<svg", "well-formed"),
])
def test_rule_breaks_are_errors(bad, needle):
    assert needle in errs(bad), errs(bad)


def test_three_fill_colours_is_an_error():
    s = GOOD.replace('<rect data-fill="yellow" x="30" y="30" width="460" height="460" rx="40"/>',
                     '<rect data-fill="yellow" x="30" y="30" width="460" height="460" rx="40"/><circle data-fill="red" cx="100" cy="100" r="30"/><circle data-fill="blue" cx="400" cy="400" r="30"/>')
    assert "fill colours" in errs(s)


def test_oversize_file_is_an_error():
    assert "bytes" in errs(GOOD.replace("</svg>", "<!--" + "x" * 13000 + "--></svg>"))


def test_check_is_deterministic():
    assert chk.check(GOOD) == chk.check(GOOD)


def test_crop_makes_a_loose_drawing_pass():
    loose = GOOD.replace('viewBox="0 0 520 520"', 'viewBox="-100 -100 760 760"')
    assert not chk.check(loose)["ok"]
    assert chk.check(chk.crop(loose))["ok"]


def test_package_is_the_library_format_and_the_engine_can_draw_it():
    import numpy as np

    sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
    from engine.whiteboard import core

    pkg = chk.build_package(open(TRIAL[0], encoding="utf-8").read(), "trial_x")
    for k in ("id", "w", "h", "width", "ink", "fills", "fill_colours", "strokes", "pen_length"):
        assert k in pkg
    assert len(pkg["fills"]) == len(pkg["fill_colours"])
    assert pkg["ink"].startswith('<g transform="scale(0.25')
    assert 400 <= max(pkg["w"], pkg["h"]) <= 540
    pkg["strokes"] = [np.asarray(s, np.float64) for s in pkg["strokes"]]
    r = core.raster_package(pkg, 1.0, line_px=22.0)
    assert (r["alpha"] > 0.5).sum() > 2000
    assert float(r["T"][r["alpha"] > 0.5].max()) <= 1.0          # every ink pixel gets a pen time: the draw-on reveals all of it
