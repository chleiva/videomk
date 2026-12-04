"""R341/R330 calm golden pin: the CALM motion style must stay byte-identical to today (owner rule, 3 Dec 2026). These tests render the existing photo scene, image scene, clip
scene, board scene and a caption scene through the real `Renderer` at several timestamps (and across a crossfade and the outro fade) from invented, deterministic content, and
compare the SHA-256 of every frame with the hashes recorded BEFORE the dynamic mode existed (tests/fixtures/calm_golden_r341.json).

Any accidental change to the calm path (a shared helper, a font, a transition, a caption, the renderer) fails here. The hashes are of Pillow's raw bytes, so they are tied to the
rendering stack that recorded them (`env` in the fixture: Pillow + numpy major.minor); on another stack the test is skipped with that reason, never silently passed.

To re-record on purpose (only when calm is allowed to change, with the owner's say): `python tests/test_calm_golden_r341.py --write`.
"""
import contextlib
import hashlib
import json
import os
import sys
import tempfile

import numpy as np
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_r341.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine.renderer import Renderer  # noqa: E402
from engine.frame import Frame  # noqa: E402


def env_tag() -> str:
    import PIL
    return "pillow%s-numpy%s" % (".".join(PIL.__version__.split(".")[:2]), ".".join(np.__version__.split(".")[:2]))


def photo(k: int, w: int = 1600, h: int = 1100) -> Image.Image:
    """A deterministic invented picture (gradient, shapes, a ruler of squares so any crop or shift shows)."""
    rng = np.random.default_rng(500 + k)
    yy = np.linspace(0, 1, h)[:, None, None]
    top, bot = np.array([(250, 170, 90), (70, 190, 230), (240, 120, 160)][k % 3]), np.array([(60, 40, 120), (20, 60, 140), (90, 40, 110)][k % 3])
    arr = ((top * (1 - yy) + bot * yy) * np.ones((1, w, 1))).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    for i in range(14):
        x, y, r = int(rng.integers(0, w)), int(rng.integers(0, h)), int(rng.integers(40, 160))
        d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v) for v in rng.integers(80, 255, 3)))
    for i in range(0, w, 100):
        d.rectangle([i, 0, i + 40, 40], fill=(255, 255, 255))
    d.rectangle([0, 0, w - 1, h - 1], outline=(255, 255, 255), width=12)
    return im


class FakeClip:
    """The three things `draw_clip` uses of `clips.ClipFrames`: frame(i), fps, len."""
    fps = 30

    def __init__(self, n: int = 150, size=(640, 360)):
        self.n, self.size = n, size
        self._frames = {}    # the same Image object for the same index: the engine keys a backdrop cache on id(), so a recycled id would make a frame depend on what ran before it

    def __len__(self):
        return self.n

    def frame(self, i):
        i = max(0, min(self.n - 1, i))
        if i not in self._frames:
            im = photo(i // 30, *self.size).copy()
            from PIL import ImageDraw
            ImageDraw.Draw(im).rectangle([10 + i * 3 % 400, self.size[1] - 40, 50 + i * 3 % 400, self.size[1] - 10], fill=(255, 255, 0))
            self._frames[i] = im
        return self._frames[i]


WORDS = [["Hello", 0.2, 0.5], ["there,", 0.5, 0.9], ["this", 0.9, 1.2], ["is", 1.2, 1.4], ["a", 1.4, 1.5], ["calm", 1.5, 1.9], ["video.", 1.9, 2.4]]


def timeline(aspect: str, scenes, res: str = "720p"):
    fr = Frame.parse(aspect, res)
    t, out = 0.0, []
    for i, (typ, props, dur, words) in enumerate(scenes):
        out.append({"id": f"s{i}", "type": typ, "start": t, "duration": dur, "props": props, "words": words, "cues": [], "transition": "fade"})
        t += dur
    return {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res}, "theme": "midnight", "duration": t, "captions": True, "scenes": out, "mood": "calm"}


def renderer(tl) -> Renderer:
    imgs = {"P1": photo(0), "P2": photo(1, 900, 1300), "P3": photo(2, 1200, 1200)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


def board_props():
    from engine.scenes import registry
    registry.load_all()
    return dict(registry.ELEMENTS["whiteboard"].samples[0])


# (case id, aspect, scenes, timestamps)
def cases():
    pf = lambda style, **kw: ("photo_frame", {"asset": "P1", "style": style, "ratio": 1600 / 1100, **kw}, 4.0, [])           # noqa: E731
    return [
        ("photo_polaroid_916", "9:16", [pf("polaroid", title="Golden hour", date_label="12 April")], [0.0, 0.3, 1.5, 3.9]),
        ("photo_pinned_169", "16:9", [pf("pinned")], [0.1, 0.5, 3.0]),
        ("photo_matte_11", "1:1", [pf("matte", title="Matte", subtitle="a sub line")], [0.4, 2.0]),
        ("photo_tilted_45", "4:5", [pf("tilted")], [0.4, 3.5]),
        ("photo_film_916", "9:16", [pf("film")], [1.0]),
        ("image_916", "9:16", [("image", {"asset": "P2", "ken_burns": "in"}, 4.0, [])], [0.2, 2.0, 3.8]),
        ("gallery_169", "16:9", [("gallery", {"assets": ["P1", "P2", "P3"], "credits": ["", "", ""], "alt": "x"}, 5.0, [])], [0.5, 2.5, 4.5]),
        ("clip_916", "9:16", [("clip", {"asset": "k", "alt": "waves"}, 4.0, [])], [0.0, 1.0, 3.0]),
        ("clip_user_fit_169", "16:9", [("clip", {"asset": "k", "user_clip": True, "fit": "fit"}, 4.0, [])], [0.5, 3.0]),
        ("board_169", "16:9", [("whiteboard", board_props(), 6.0, [])], [0.5, 2.0, 5.5]),
        ("board_916", "9:16", [("whiteboard", board_props(), 6.0, [])], [1.0, 5.0]),
        ("captions_title_916", "9:16", [("title", {"title": "A calm title", "subtitle": "sub"}, 3.0, [list(w) for w in WORDS])], [0.3, 0.8, 1.6, 2.2]),
        ("captions_title_11", "1:1", [("title", {"title": "A calm title", "subtitle": "sub"}, 3.0, [list(w) for w in WORDS])], [1.0]),
        ("crossfade_and_outro_916", "9:16", [("title", {"title": "One"}, 2.0, []), pf("polaroid")], [2.1, 2.2, 5.0, 5.9]),
    ]


def frame_hash(case) -> dict:
    cid, aspect, scenes, ts = case
    from engine.renderer import release_caches
    release_caches()    # every case starts cold: the result never depends on the cases or tests that ran before it
    r = renderer(timeline(aspect, scenes))
    return {("%s@%.2f" % (cid, t)): hashlib.sha256(r.frame_at(t).tobytes()).hexdigest() for t in ts}


@contextlib.contextmanager
def _no_drawing_library():
    """The board cases were recorded with NO drawing library (no WHITEBOARD_DIR: `sun` and `plant_sprout` are written as their names). About twenty test modules set `os.environ["WHITEBOARD_DIR"]`
    to tests/fixtures/whiteboard when they are IMPORTED (tests/test_calm_golden_sketchboard_r434.py among the calm pins), i.e. at collection, before any test runs: collected together with one of them the
    board was drawn with the fixture drawings and the five board hashes differed. The pin now sets the state it was recorded in, itself: an empty library folder (so neither that variable, nor the
    machine's /tmp/whiteboard cache, nor a bucket is asked) and no drawing kept in memory by an earlier test; both are put back afterwards."""
    from engine.renderer import release_caches
    from engine.whiteboard import library
    had, kept = os.environ.get("WHITEBOARD_DIR"), dict(library._pkgs)
    with tempfile.TemporaryDirectory() as empty:
        os.environ["WHITEBOARD_DIR"] = empty
        library._pkgs.clear()
        try:
            yield
        finally:
            if had is None:
                os.environ.pop("WHITEBOARD_DIR", None)
            else:
                os.environ["WHITEBOARD_DIR"] = had
            library._pkgs.clear()
            library._pkgs.update(kept)
            release_caches()   # nothing drawn without the library stays cached for the tests that follow


def all_hashes() -> dict:
    out = {}
    with _no_drawing_library():
        for c in cases():
            out.update(frame_hash(c))
    return out


def test_calm_frames_match_the_golden_hashes_recorded_before_dynamic_mode():
    gold = json.load(open(FIXTURE))
    if gold["env"] != env_tag():
        pytest.skip("golden hashes were recorded on %s, this is %s" % (gold["env"], env_tag()))
    got = all_hashes()
    assert set(got) == set(gold["frames"]), "the pinned case list changed"
    bad = sorted(k for k in got if got[k] != gold["frames"][k])
    assert not bad, "calm output changed for: %s" % ", ".join(bad)


def test_calm_timeline_without_the_field_equals_explicit_calm():
    """`motion_style` absent and `motion_style: calm` render the same bytes: the field never touches the calm path."""
    case = cases()[0]
    cid, aspect, scenes, ts = case
    a = renderer(timeline(aspect, scenes))
    tl = timeline(aspect, scenes)
    tl["motion_style"] = "calm"
    b = renderer(tl)
    for t in ts:
        assert a.frame_at(t).tobytes() == b.frame_at(t).tobytes()


if __name__ == "__main__":
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump({"env": env_tag(), "frames": all_hashes()}, open(FIXTURE, "w"), indent=1, sort_keys=True)
        print("wrote", FIXTURE)
