"""R324 prototype look variants (engine/whiteboard/look.py): the default is the identity, a variant is deterministic, keeps the ink readable and costs little.
Everything is rendered in memory; nothing is written."""
import os
import time

import numpy as np
import pytest

os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")

from tests.element_utils import render  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.whiteboard import board as bd, look  # noqa: E402

EL = ELEMENTS["whiteboard"]
ASPECTS = ("16:9", "9:16", "1:1", "4:5")


def frame(aspect="16:9", lt=7.5):
    p = EL.sanitize(EL.samples[0])
    p["cues"] = [1.0 + 1.0 * i for i in range(len(EL.anchors(p)))]
    return render("whiteboard", p, lt, 8.0, theme="paper", aspect=aspect)


def probes(im):
    """(median paper colour, darkest 0.5 % colour) of a frame."""
    a = np.asarray(im.convert("RGB"), np.float32)
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    return tuple(np.median(a.reshape(-1, 3), axis=0)), tuple(a[lum <= np.quantile(lum, 0.005)].mean(axis=0)), tuple(a[lum >= np.quantile(lum, 0.995)].mean(axis=0))


def test_nothing_in_the_engine_uses_the_prototype():
    root = os.path.join(os.path.dirname(look.__file__), "..")
    users = []
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.endswith(".py") and os.path.join(d, f) != look.__file__ and "whiteboard.look" in open(os.path.join(d, f), encoding="utf-8").read().replace("whiteboard import look", "whiteboard.look"):
                users.append(f)
    assert users == []


def test_classic_is_the_frame_itself():
    im = frame()
    assert look.apply(im, "classic") is im and look.apply(im, "no such look") is im


@pytest.mark.parametrize("aspect", ASPECTS)
def test_studio_is_deterministic_lit_and_readable(aspect):
    im = frame(aspect)
    a, b = look.apply(im, "studio"), look.apply(im, "studio")
    assert a.size == im.size and a.tobytes() == b.tobytes() and a.tobytes() != im.tobytes()
    paper0, ink0, _ = probes(im)
    paper1, ink1, _ = probes(a)
    assert look.contrast(paper1, ink1) >= 12.0                       # black marker on the lit paper (today: about 16)
    assert abs(paper1[1] - paper0[1]) <= 12                           # still a white board
    x = np.asarray(a, np.float32).mean(axis=2)
    h, w = x.shape
    key, far = x[int(h * 0.05):int(h * 0.12), int(w * 0.25):int(w * 0.35)], x[int(h * 0.90):int(h * 0.97), int(w * 0.90):int(w * 0.97)]
    assert 6.0 <= float(np.median(key) - np.median(far)) <= 30.0      # the far corner is clearly but gently darker than the paper under the light (tuned by eye, slice 0), never a dark vignette
    assert ink1[2] > ink1[0]                                          # blue-black ink


@pytest.mark.parametrize("aspect", ASPECTS)
def test_night_turns_the_board_over_and_keeps_the_hue(aspect):
    im = frame(aspect)
    n = look.apply(im, "night")
    paper, darkest, lightest = probes(n)
    assert max(paper) < 70 and min(lightest) > 185                    # slate, chalk
    assert look.contrast(paper, lightest) >= 10.0
    blue = np.array(bd.BLUE, np.uint8)[None, None, :]
    from PIL import Image
    patch = Image.fromarray(np.concatenate([np.full((8, 8, 3), bd.PAPER, np.uint8), np.repeat(np.repeat(blue, 8, 0), 8, 1)], axis=1), "RGB")
    out = np.asarray(look.apply(patch, "night"), np.float32)
    ink = out[:, 8:].reshape(-1, 3).mean(axis=0)
    assert ink[2] > ink[0] + 40 and look.contrast(tuple(out[:, :8].reshape(-1, 3).mean(axis=0)), tuple(ink)) >= 4.5      # blue stays blue and reads on the slate


def test_drift_keeps_the_centre_and_ends_at_the_asked_push():
    v = (100.0, 50.0, 1600.0)
    size = (1920, 1080)
    assert look.drift(v, 0.0, 10.0, size) == v and look.drift(v, 5.0, 10.0, size, amount=0.0) == v
    x, y, w = look.drift(v, 10.0, 10.0, size, amount=0.03)
    assert w == pytest.approx(1600.0 * 0.97)
    assert x + w / 2 == pytest.approx(100.0 + 800.0) and y + w * 9 / 32 == pytest.approx(50.0 + 1600.0 * 9 / 32)
    ws = [look.drift(v, t, 10.0, size)[2] for t in np.linspace(0, 10, 50)]
    assert all(a >= b for a, b in zip(ws, ws[1:]))                    # one direction only, no breathing back


def test_cost_of_a_frame_and_of_the_fields():
    from PIL import Image
    im = Image.new("RGB", (1920, 1080), bd.PAPER)
    look.apply(im, "studio")                                          # builds the fields
    light, grain, dens = look.fields(1920, 1080)
    assert (light.nbytes + grain.nbytes + dens.nbytes) / 1e6 < 16.0   # kept per frame size, one size at a time
    t0 = time.perf_counter()
    for _ in range(5):
        look.apply(im, "studio")
    per = (time.perf_counter() - t0) / 5
    print(f"LOOK_STUDIO_MS_PER_1080P_FRAME {per * 1000:.1f}")
    assert per < 0.5                                                  # a loose bound for a loaded laptop; the measured figure is in the review doc
