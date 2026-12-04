"""R341 slice D1: transitions (whip, zoom-through, glitch, flash cut) and speed ramps of the dynamic motion style. No model; invented pictures; local rendering."""
import math
import random
import zlib

import pytest

from engine import dynamic_kit as K, dynamic_render as R, timeline as TL
from engine.frame import Frame
from tests.test_calm_golden_r341 import FakeClip, photo
from tests.test_dynamic_motion_r341 import dyn_tl, renderer


def test_speed_ramp_is_a_time_remap_that_keeps_the_shot_duration():
    us = [K.ramp(i / 1000.0) for i in range(0, 1001)]
    assert us[0] == 0.0 and us[-1] == 1.0 and all(b >= a for a, b in zip(us, us[1:]))   # starts and ends exactly where the plain move does: same duration
    assert K.ramp(0.55) == pytest.approx(0.2) and K.ramp(0.275) == pytest.approx(0.1)   # slow crawl (0.25 x) first
    assert max(b - a for a, b in zip(us, us[1:])) * 1000 > 3.0                           # and a fast push (more than 3 x the average speed) at the end
    assert K.ramp(-1) == 0.0 and K.ramp(2) == 1.0


def test_ramped_shot_scale_stays_in_bounds_and_the_picture_stays_whole():
    g = K.BeatGrid(0.5, 0.0)
    fr = Frame.parse("9:16", "720p")
    src = photo(0, 1600, 1100)
    rw, rh, cx, cy = R.rest_geometry(src, fr, fr.width / fr.W, True)
    for i in range(0, 300):
        s, dx, dy, rot = K.shot_scale("push", i / 60.0, 0.0, 5.0, False, g, True)
        assert 1.0 <= s <= K.SCALE_MAX and abs(rot) <= 2.0
        w, h, px, py, _ = R.place(rw, rh, cx, cy, s, dx, dy, rot, fr.width, fr.height)
        th = math.radians(abs(rot))
        half_w, half_h = (w * math.cos(th) + h * math.sin(th)) / 2, (w * math.sin(th) + h * math.cos(th)) / 2
        assert px - half_w >= -0.5 and px + half_w <= fr.width + 0.5 and py - half_h >= -0.5 and py + half_h <= fr.height + 0.5


def test_ramped_stock_clip_reaches_the_end_of_the_footage_with_the_scene_and_never_goes_backwards():
    tl = dyn_tl("9:16", [("clip", {"asset": "k"}, 3.0, [])])
    for i in range(50):                                   # a scene id whose ramp is on (even hash)
        tl["scenes"][0]["id"] = "c%d" % i
        if zlib.crc32(("c%d" % i).encode()) % 4 % 2 == 0:
            break
    r = renderer(tl)
    seen = []
    clip = FakeClip(n=90)
    orig = clip.frame
    clip.frame = lambda i: (seen.append(i), orig(i))[1]
    r._clips["k"] = clip
    for f in range(0, 90):
        r.frame_at(f / 30.0)
    assert all(b >= a for a, b in zip(seen, seen[1:])) and seen[0] == 0 and seen[-1] >= 85 and max(seen) <= 89


def test_transition_choice_is_deterministic_and_uses_every_kind():
    kinds = {K.transition_for("s%d" % i, 20.0 + i * 3.0, 3.0, 4.0) for i in range(300)}
    assert kinds == set(K.TRANSITIONS)
    assert K.transition_for("s7", 3.0, 3.0, 4.0) == K.transition_for("s7", 3.0, 3.0, 4.0)
    for pd, d in ((0.5, 4.0), (4.0, 0.5)):
        assert K.transition_for("s8", 20.0, pd, d) == "cut"                                   # a scene under a second only cuts


def test_at_most_one_glitch_per_ten_second_bucket():
    rnd = random.Random(5)
    t, prev, glitches = 0.0, 3.0, []
    for i in range(500):
        d = rnd.choice([1.0, 1.4, 2.8, 3.0, 4.5, 6.0])
        if K.transition_for("g%d" % i, t, prev, d) == "glitch":
            glitches.append(t)
        t, prev = t + d, d
    assert glitches and all(b - a >= 2.8 for a, b in zip(glitches, glitches[1:]))
    buckets = [int(g // K.GLITCH_BUCKET_S) for g in glitches]
    assert len(buckets) == len(set(buckets))                                                  # one per bucket, never two


def test_transition_flash_is_capped_and_zoom_peaks_in_the_middle():
    for kind in K.TRANSITIONS:
        assert max(K.transition_flash(kind, i / 300.0, 3.0, 3.0) for i in range(0, 100)) <= K.FLASH_CAP
    assert max(K.transition_flash("whip", i / 300.0, 3.0, 3.0) for i in range(100)) == 0.0
    z = [K.transition_flash("zoom", i / 300.0, 3.0, 3.0) for i in range(0, 80)]
    assert z.index(max(z)) in range(28, 40) and K.transition_flash("zoom", 0.0, 3.0, 3.0) == 0.0
    assert K.transition_flash("cut", 0.0, 0.2, 3.0) == 0.0                                    # a scene shorter than the flash gap does not flash


def _ids():
    found = {}
    for i in range(500):
        found.setdefault(K.transition_for("s%d" % i, 10.5, 3.0, 4.0), "s%d" % i)
    return found


@pytest.mark.parametrize("kind", ["whip", "zoom", "glitch", "cut"])
def test_transition_frames_are_identical_across_a_chunk_edge(kind):
    """The cut into scene 1 is also a chunk edge (chunk 2 starts there, its lead scene is scene 0): every frame of the transition equals the whole-video frame."""
    scenes = [("photo_frame", {"asset": "P1"}, 7.0, []), ("photo_frame", {"asset": "P2"}, 4.0, []), ("gallery", {"assets": ["P1", "P3"]}, 3.0, [])]
    tl = dyn_tl("9:16", scenes)
    tl["scenes"][1]["id"] = _ids()[kind]
    base = tl["scenes"][1]["start"]
    assert K.transition_for(tl["scenes"][1]["id"], base, 7.0, 4.0) in (kind, "cut")
    full = renderer(tl)
    part = renderer(TL.chunk_timeline(tl, 1, 3))
    for dt in [i / 30.0 for i in range(0, 9)] + [0.3, 1.0]:
        assert full.frame_at(base + dt).tobytes() == part.frame_at(dt).tobytes(), (kind, dt)


def test_whip_and_zoom_frames_blend_both_pictures_and_settle_on_the_plain_frame(monkeypatch):
    ids = _ids()
    scenes = [("photo_frame", {"asset": "P1"}, 4.0, []), ("photo_frame", {"asset": "P2"}, 4.0, [])]
    for kind in ("whip", "zoom"):
        tl = dyn_tl("1:1", scenes)
        tl["scenes"][1]["id"] = ids[kind]
        r = renderer(tl)
        a, mid, end = r.frame_at(4.0), r.frame_at(4.11), r.frame_at(4.0 + K.TRANSITION_S + 0.1)
        assert mid.tobytes() != a.tobytes() and mid.tobytes() != end.tobytes() and mid.size == a.size == end.size
        with monkeypatch.context() as m:                                                    # the same scene with the transition forced to a plain cut
            m.setattr(K, "transition_for", lambda *a, **k: "cut")
            plain = renderer(tl).frame_at(4.0 + K.TRANSITION_S + 0.1)
        assert end.tobytes() == plain.tobytes()                                             # no leftover of the effect once it is over


def test_the_persons_own_clip_keeps_the_crossfade_and_gets_no_transition():
    # R530: a title is dynamic now (kinetic type); the scene that keeps the calm crossfade is the person's own clip
    tl = dyn_tl("16:9", [("photo_frame", {"asset": "P1"}, 4.0, []), ("clip", {"asset": "k", "user_clip": True, "fit": "fit"}, 3.0, [])])
    r = renderer(tl)
    assert r.dyn.kind(r.scenes[1]) is None
    a, b = r.frame_at(4.05), r.frame_at(4.2)
    assert a.size == b.size and a.tobytes() != b.tobytes()
