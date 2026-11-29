"""R190 (docs/HEADLINE_MOTION.md): the main text of a scene comes in as ONE smooth motion at the start of the scene, never word by word, never on the narration.
Deterministic: no model, no audio; frames are rendered locally through the real Renderer."""
import copy
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from PIL import Image  # noqa: E402

from engine import headline_motion as hm  # noqa: E402
from engine.canvas import Canvas  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from tests.element_utils import blank, make_renderer, render  # noqa: E402

FPS = 30
QUOTE = {"text": "Stay a moment longer.", "attribution": "Anon"}
QUOTE_LONG = {"text": "Never doubt that a small group of thoughtful, committed citizens can change the world.", "attribution": "M. Mead"}
TITLE = {"title": "The Last Times We Never Notice", "subtitle": "A short film about ordinary days"}
STATEMENT = {"text": "Compound interest rewards patience more than talent.", "emphasis": "patience"}
CHAPTER = {"title": "The Long Way Home", "kicker": "Chapter two", "subtitle": "Autumn"}
STAT = {"value": "73%", "label": "of adults"}
DEFINITION = {"term": "Entropy", "definition": "A measure of disorder in a system."}
BULLETS = {"heading": "Three small habits", "items": ["Look up", "Say it out loud", "Stay a moment longer"]}

# (scene type, props): every headline-class scene this change touches. Bullets is checked on its heading band only (its items are audio-anchored on purpose).
HEADLINE_SCENES = [("quote", QUOTE), ("quote", QUOTE_LONG), ("title", TITLE), ("kinetic_text", STATEMENT), ("chapter_card", CHAPTER), ("stat", STAT), ("definition", DEFINITION)]


def _props(stype, props):
    el = ELEMENTS.get(stype)
    return el.sanitize(copy.deepcopy(props)) if el else copy.deepcopy(props)


def _arr(stype, props, lt, dur=8.0, aspect="16:9", words=None):
    return np.asarray(render(stype, _props(stype, props), lt, dur, aspect=aspect, words=words), dtype=np.int16)


# ----------------------------------------------------------------------------- the curve
@pytest.mark.parametrize("n_lines", [1, 2, 3, 5, 8])
def test_curve_is_monotone_starts_early_and_finishes_within_the_limit(n_lines):
    for line in range(n_lines):
        ts = [i / 600.0 for i in range(0, 601)]
        al = [hm.enter(t, line, n_lines)[0] for t in ts]
        ri = [hm.enter(t, line, n_lines)[1] for t in ts]
        assert al == sorted(al) and ri == sorted(ri, reverse=True)           # opacity only rises, the text only settles
        assert al[0] == 0.0 and all(0.0 <= a <= 1.0 for a in al)
        first = next(t for t, a in zip(ts, al) if a > 0)
        assert first <= 0.25                                                  # starts within 0.25 s of the scene start
        assert hm.line_start(line, n_lines) <= 0.25
        done = next(t for t, a in zip(ts, al) if a >= 1.0)
        assert 0.45 <= done - hm.line_start(line, n_lines) <= 0.7 + 1e-9      # one line takes 0.45 to 0.7 s
        assert done <= hm.HEADLINE_DONE_S + 1e-3 <= 0.7 + 1e-3                # the whole block is in by 0.7 s whatever the line count
        assert ri[-1] == 0.0


def test_line_stagger_is_per_line_and_small():
    starts = [hm.line_start(k, 3) for k in range(3)]
    assert starts == sorted(starts) and all(0.0 <= b - a <= 0.12 for a, b in zip(starts, starts[1:]))
    assert hm.line_start(7, 8) - hm.line_start(0, 8) <= hm.LINE_STAGGER_MAX_S + 1e-9   # many lines never stretch the entrance
    assert hm.HEADLINE_RISE_MAX_PX <= 40 and 0.0 < hm.HEADLINE_RISE <= 0.3


@pytest.mark.parametrize("fps", [24, 30, 60])
def test_no_frame_changes_opacity_by_more_than_0_15_and_motion_is_smooth(fps):
    for n in (1, 3):
        al = [hm.enter(f / fps, 0, n)[0] for f in range(int(1.2 * fps))]
        assert max(b - a for a, b in zip(al, al[1:])) <= 0.15
        ys = [hm.dy(hm.enter(f / fps, 0, n)[1], 140.0) for f in range(int(1.2 * fps))]
        d1 = [b - a for a, b in zip(ys, ys[1:])]
        assert max(abs(v) for v in d1) <= 8.0 * 30 / fps                      # never a jump of more than ~8 px a frame (at 30 fps)
        vis = [i for i in range(len(d1) - 1) if al[i] >= 0.3]                  # once the text is visible (the first, invisible frames carry the fastest part of the rise) ...
        assert max(abs(d1[i + 1] - d1[i]) for i in vis) <= 1.0 * 30 / fps     # ... its speed changes gently: it settles, no kink


def test_curve_never_looks_at_the_narration():
    # the signature has no word or cue input at all: same call, same answer, whatever the caller knows about the voice
    assert hm.enter(0.3, 1, 3) == hm.enter(0.3, 1, 3)
    import inspect
    assert list(inspect.signature(hm.enter).parameters) == ["lt", "line", "n_lines"]


# ----------------------------------------------------------------------------- identical frames whatever the audio says
WORDS_A = [["Stay", 0.5, 0.9], ["a", 1.0, 1.1], ["moment", 1.2, 1.6], ["longer.", 3.0, 3.5]]
WORDS_B = [["Stay", 2.5, 2.9], ["a", 3.0, 3.1], ["moment", 3.2, 3.6], ["longer.", 7.0, 7.5]]


@pytest.mark.parametrize("stype,props", HEADLINE_SCENES)
@pytest.mark.parametrize("lt", [0.12, 0.3, 0.6, 1.5])
def test_headline_frames_do_not_depend_on_word_timing_cues_or_scene_length(stype, props, lt):
    base = _arr(stype, props, lt, 8.0, words=WORDS_A)
    other = _arr(stype, props, lt, 8.0, words=WORDS_B)
    assert np.array_equal(base, other)                                         # word timings (the narration) are not an input
    cued = copy.deepcopy(props)
    cued["cues"] = [3.0, 4.0, 5.0, 6.0]                                        # an old plan that still carries narration cues
    assert np.array_equal(base, _arr(stype, cued, lt, 8.0))
    if stype not in ("stat",):                                                 # (a stat's count-up is scaled by the scene length on purpose)
        assert np.array_equal(base, _arr(stype, props, lt, 14.0))              # a longer or shorter scene starts the same way


def test_bullets_heading_is_fixed_while_the_items_stay_audio_anchored():
    p = _props("bullets", BULLETS) if "bullets" in ELEMENTS else dict(BULLETS)
    band = lambda cues, lt: np.asarray(render("bullets", dict(p, cues=cues), lt, 8.0), dtype=np.int16)  # noqa: E731
    h = int(band([0.5, 1.5, 2.5], 0.3).shape[0] * 0.17)
    for lt in (0.15, 0.3, 0.6):
        a, b = band([0.5, 1.5, 2.5], lt), band([3.0, 4.0, 5.0], lt)
        assert np.array_equal(a[:h], b[:h])                                    # the heading band is the same whatever the cues
    assert not np.array_equal(band([0.2, 1.5, 2.5], 1.0), band([4.0, 5.0, 6.0], 1.0))   # the items still follow their cues (the product's sync feature)


# ----------------------------------------------------------------------------- frame-diff smoothness on rendered frames
def _ink(stype, props, lt, dur=8.0):
    """How much of the frame is text/graphics rather than background at scene time lt: sum of |frame - the scene's own empty background|."""
    f = _arr(stype, props, lt, dur)
    b = np.asarray(blank("midnight", lt, dur), dtype=np.int16)
    return float(np.abs(f - b).sum())


@pytest.mark.parametrize("stype,props", HEADLINE_SCENES)
def test_rendered_entrance_has_no_single_frame_jump(stype, props):
    ink = [_ink(stype, props, f / FPS) for f in range(0, int(1.0 * FPS))]
    final = _ink(stype, props, 2.0)
    assert final > 0
    steps = [b - a for a, b in zip(ink, ink[1:])]
    assert max(steps) <= 0.15 * final, (stype, max(steps) / final)             # no frame adds more than 15% of the finished picture's ink
    if stype != "stat":                                                        # (a stat's figure counts up: its digits change shape, so its ink is not monotone)
        assert min(steps) >= -0.02 * final                                     # nothing flickers back out (monotone up to background drift)
    assert stype == "stat" or ink[0] <= 0.02 * final                            # the first frame is (almost) empty: the text comes in, it is not there already (a stat's ring track is drawn from frame 0)


# ----------------------------------------------------------------------------- sub-pixel text, time base, fades
def test_subpixel_text_moves_in_quarter_pixel_steps_and_plain_text_does_not_change():
    def centroid(dy, sub):
        cv = Canvas(200, 120, ss=1)
        cv.im.paste((0, 0, 0), (0, 0, 200, 120))
        if sub:
            cv.text(20, 30, "Hamburg", "bold", 60, (255, 255, 255, 255), dy=dy)
        else:
            cv.text(20, 30 + dy, "Hamburg", "bold", 60, (255, 255, 255, 255))
        a = np.asarray(cv.im.convert("L"), dtype=np.float64)
        ys = np.arange(a.shape[0])[:, None]
        return float((a * ys).sum() / a.sum())
    c = [centroid(k / 4.0, True) for k in range(5)]
    steps = [b - a for a, b in zip(c, c[1:])]
    assert all(0.15 <= s <= 0.35 for s in steps), steps                        # smooth: a quarter pixel moves the picture by about a quarter pixel
    plain = [centroid(k / 4.0, False) for k in range(5)]
    assert plain[0] == plain[1] == plain[2] or plain[1] == plain[2]            # (PIL snaps plain text to whole pixels: that is what the option fixes)
    assert centroid(0.0, True) == pytest.approx(centroid(0.0, False), abs=1e-6)   # at a whole pixel both draw the same text


def test_frames_are_a_pure_function_of_the_frame_index_so_chunks_match():
    r, sc = make_renderer("quote", _props("quote", QUOTE), 6.0)
    whole = [r.frame_at(f / r.fps).tobytes() for f in range(0, 24)]
    r2, _ = make_renderer("quote", _props("quote", QUOTE), 6.0)
    chunk = list(r2.frames(9, 14))                                             # a chunk that starts mid-entrance renders the same pixels
    assert chunk == whole[9:14]
    assert r.fps == 30


def test_outro_fade_is_eased():
    r, sc = make_renderer("title", dict(TITLE), 6.0)
    r.outro = True
    t = r.total - 0.7 * 0.75     # a quarter of the way into the 0.7 s fade
    img = np.asarray(r.frame_at(t), dtype=np.float64).mean()
    r.outro = False
    plain = np.asarray(r.frame_at(t), dtype=np.float64).mean()
    k = 0.25
    assert img == pytest.approx(plain * (1 - k * k * (3 - 2 * k)), rel=0.02)   # smoothstep, not the linear 1 - k
