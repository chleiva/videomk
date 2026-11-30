"""R276: a marked segment keeps its cached file after an edit unless the mark drawn on it really changes.

QA 30 Nov 2026: an edit of 8 scenes re-encoded all 68 marked segments because the key carried the whole plan (its duration, every ink flip, every segment's position). The key now carries what
the ffmpeg expressions of THIS segment are built from (engine/segment_mark.segment_signature). The property tested: whenever two segments (of the same plan or of the plan before and after an edit)
get the same signature, the envelope and the ink the expressions compute are the same on every frame of the segment. No ffmpeg, no AWS, no model.
"""
import itertools
import random

import pytest

from engine import final_stage as fs
from engine import segment_mark as sm
from engine import watermark_spec as ws

FPS = 30


def _clamp(x):
    return max(0.0, min(1.0, x))


def _ink_value(ink, t):
    """What fs.ink_expr computes at time t (the same smooth steps, in Python)."""
    v = prev = float(ink["start"])
    for ft, fv in ink["flips"]:
        x = _clamp((t - (ft - fs.INK_FLIP_S / 2)) / fs.INK_FLIP_S)
        v += (fv - prev) * x * x * (3 - 2 * x)
        prev = fv
    return v


def _plan(seg_frames, spec, flips, start=0):
    spans, f = [], 0
    for k, n in enumerate(seg_frames):
        spans.append({"k": k, "s": f, "n": n})
        f += n
    return {"v": 1, "spec": spec, "spans": spans, "fps": FPS, "duration": f / FPS, "ink": {"start": start, "flips": flips}, "card": False, "visible": [True] * len(seg_frames), "mark": True}


def _frames(plan, k):
    s = plan["spans"][k]
    return [(s["s"] + i) / FPS for i in range(s["n"])]


def _values(plan, k):
    spec, d = plan["spec"], plan["duration"]
    return [(round(fs.envelope(spec, d, t), 9), round(_ink_value(plan["ink"], t), 9)) for t in _frames(plan, k)]


SPECS = [
    {"mode": "videomk", "style": "lockup", "presence": "always", "opacity": 0.9, "size": "medium", "end_card": True},
    {"mode": "videomk", "style": "lockup", "presence": "moments", "opacity": 0.9, "size": "medium", "end_card": True, "windows": [[0.4, 2.6], [30.0, 32.5], [58.0, 60.5]]},
]


def _before_after(rng):
    """A video of 40 segments and the same video after an edit: segments 11 to 13 are re-made (other lengths), the total changes, the ink flips after the edit move and one flips near it."""
    a = [rng.choice([150, 160, 170, 180]) for _ in range(40)]
    b = a[:11] + [rng.choice([100, 190, 200]) for _ in range(3)] + a[14:]
    fl_a = [[round(9 + 14 * i + rng.random(), 3), i % 2 ^ 1] for i in range(8)]
    shift = (sum(b) - sum(a)) / FPS
    fl_b = [[t if t < 60 else round(t + shift, 3), v] for t, v in fl_a] + [[round(sum(b[:12]) / FPS + 0.3, 3), 0]]
    fl_b.sort()
    return a, b, fl_a, fl_b


@pytest.mark.parametrize("spec", SPECS, ids=["always", "moments"])
@pytest.mark.parametrize("seed", range(6))
def test_equal_signature_means_equal_pixels_of_the_mark(spec, seed):
    a, b, fl_a, fl_b = _before_after(random.Random(seed))
    pa, pb = _plan(a, spec, fl_a), _plan(b, spec, fl_b)
    sig_a = {k: sm.segment_signature(pa, k) for k in range(len(a))}
    sig_b = {k: sm.segment_signature(pb, k) for k in range(len(b))}
    checked = 0
    for ka, kb in itertools.product(range(len(a)), range(len(b))):
        if sig_a[ka] == sig_b[kb]:
            assert a[ka] == b[kb]
            assert _values(pa, ka) == _values(pb, kb), (ka, kb)   # the same mark, frame by frame
            checked += 1
    assert checked >= 20   # the property was really exercised (most segments keep their key)
    same_place = [k for k in range(len(a)) if sig_a[k] == sig_b[k]]
    assert len(same_place) >= 12   # an edit of three scenes keeps the key of the segments that are neither next to it nor in a fade, flip or window


def test_a_segment_that_really_changes_gets_another_key():
    sp = {"mode": "videomk", "style": "lockup", "presence": "always", "opacity": 0.9, "size": "medium", "end_card": True}
    long_a = _plan([180] * 10, sp, [])
    long_b = _plan([180] * 9 + [200], sp, [])
    assert sm.segment_signature(long_a, 9) != sm.segment_signature(long_b, 9)   # the last segment holds the outro fade: its length is in the key
    assert sm.segment_signature(long_a, 5) == sm.segment_signature(long_b, 5)   # a middle one does not care
    shifted = _plan([180] * 10, sp, [])
    shifted["duration"] += 3.0
    assert sm.segment_signature(long_a, 4) == sm.segment_signature(shifted, 4) and sm.segment_signature(long_a, 9) != sm.segment_signature(shifted, 9)


def test_an_ink_flip_inside_a_segment_changes_only_the_segments_it_touches():
    sp = SPECS[0]
    flat = _plan([180] * 12, sp, [[20.0, 1]])
    moved = _plan([180] * 12, sp, [[20.5, 1]])
    touched = {k for k in range(12) if sm.segment_signature(flat, k) != sm.segment_signature(moved, k)}
    assert touched == {3}   # 20 s is in the segment [18, 24)
    gone = _plan([180] * 12, sp, [])
    after = [k for k in range(4, 12) if sm.segment_signature(flat, k) != sm.segment_signature(gone, k)]
    assert after == list(range(4, 12))   # a later segment is drawn in the other colour: a different key, as it must be


def test_the_key_names_the_segment_by_content_not_by_position(monkeypatch):
    sp = SPECS[0]
    p = _plan([180] * 10, sp, [])
    k4 = sm.marked_key("vid", p, 4, "pfx/segments/f_aaa.ts")
    k5 = sm.marked_key("vid", p, 5, "pfx/segments/f_aaa.ts")
    assert k4 == k5   # the same cached segment, the same mark: one marked file wherever it sits
    assert k4 != sm.marked_key("vid", p, 4, "pfx/segments/f_bbb.ts")   # another picture is never given the old marked file
    assert "/marked/" in k4 and k4.endswith(".ts")


def test_a_k_that_is_not_in_the_plan_falls_back_to_the_whole_plan_hash():
    p = _plan([180] * 3, SPECS[0], [])
    assert sm.segment_signature(p, 99) == sm.plan_hash(p)
