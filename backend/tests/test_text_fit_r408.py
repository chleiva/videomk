"""R408 (owner, 3 Dec 2026): text fit is deterministic and absolute (engine/text_fit.py).

The owner's case: a stock-video scene drew the punchline 'Amad a vuestros enemigos' on ONE line at the size computed for a wrapped block, so it ran off both edges of a 9:16 frame
(`_draw_word` threw the wrapped lines away). Pinned here: that scene, then a golden matrix (scene types x aspect ratios x languages x length extremes) that records every text drawn by the
real scene code and asserts every ink box lies inside the frame, a property test with random strings, the animation excursion check, the karaoke caption box and the rule that the headline
and the caption never overlap. No model, no network, no paid call. Review images: set TEXTFIT_PNG_DIR to a folder to save the matrix renders.
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

import pytest
from PIL import Image

from engine import headline_motion as hm, text_fit as tf
from engine.canvas import Canvas
from engine.frame import ASPECTS, Frame
from engine.scenes import SCENES
from engine.scenes.base import SceneCtx
from engine.scenes.captions import draw_captions
from engine.theme import THEMES
from tests import text_fit_probe as probe

TH = THEMES["midnight"]
PNG_DIR = os.environ.get("TEXTFIT_PNG_DIR")

# ----------------------------------------------------------------------------- the strings: languages x length extremes
LANGS = {
    "es": ["Amad a vuestros enemigos", "Responsabilidad", "No dejes que el rencor decida quién eres, porque el perdón libera primero a quien perdona y después a quien fue perdonado"],
    "en": ["Love your enemies", "Internationalization", "Do not let resentment decide who you are, because forgiveness frees the one who forgives before the one who was forgiven"],
    "de": ["Verantwortlichkeit", "Donaudampfschifffahrtsgesellschaftskapitänsmütze", "Lass nicht zu, dass der Groll bestimmt, wer du bist, denn Vergebung befreit zuerst den, der vergibt"],
    "pt": ["Amai os vossos inimigos", "Responsabilidade", "Não deixes que o rancor decida quem tu és, porque o perdão liberta primeiro quem perdoa e depois quem foi perdoado"],
    "fr": ["Aimez vos ennemis", "Anticonstitutionnellement", "Ne laissez pas le ressentiment décider qui vous êtes, car le pardon libère d'abord celui qui pardonne"],
}
EXTREMES = {
    "nospace": "x" * 70,
    "emoji": "🙂🔥👍🏽🇪🇸👨‍👩‍👧‍👦 " * 6,
    "rtl": "مرحبا بكم في هذا الفيديو الطويل جدا الذي يشرح معنى المحبة والغفران",
    "digits": "1234567890123456789012345678901234567890",
}
TEXTS = [(f"{lang}:{i}", t) for lang, ts in LANGS.items() for i, t in enumerate(ts)] + [(f"x:{k}", v) for k, v in EXTREMES.items()]


class FakeClip:
    fps = 30

    def __init__(self):
        self.im = Image.new("RGB", (640, 360), (120, 110, 90))

    def __len__(self):
        return 300

    def frame(self, i):
        return self.im


def _ctx(aspect: str, captions: bool = True) -> SceneCtx:
    fr = Frame.parse(aspect, "1080p")
    return SceneCtx(frame=fr, captions=captions, resolve_image=lambda k: Image.new("RGB", (800, 600), (90, 120, 150)), resolve_clip=lambda k: FakeClip(), language="es")


def _render(stype: str, props: dict, aspect: str, lt: float = 3.0, dur: float = 8.0, words=None):
    ctx = _ctx(aspect)
    fr = ctx.frame
    cv = Canvas(fr.W, fr.H, ss=1)
    cv.background(TH, 0.0)
    with probe.recording() as rec:
        SCENES[stype][0](cv, props, lt, dur, TH, ctx)
        if words:
            draw_captions(cv, TH, words, lt, fr)
    return cv, rec, fr


def _words(text: str, lt: float = 3.0):
    ws = text.split()[:7] or ["x"]
    return [(w, lt - 0.5 + 0.15 * i, lt - 0.5 + 0.15 * (i + 1)) for i, w in enumerate(ws)]


def _save(cv, name):
    if PNG_DIR:
        os.makedirs(PNG_DIR, exist_ok=True)
        cv.to_rgb().save(os.path.join(PNG_DIR, name + ".png"))


def _frame_problems(rec, fr, margin=0.0):
    """Every recorded text lies inside the frame (the probe's own 3-unit tolerance), minus `margin` on the left and right."""
    return probe.problems({"text": rec["text"], "shape": []}, fr.W, fr.H, margin)


# ----------------------------------------------------------------------------- the owner's case
@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_owners_punchline_is_wrapped_and_inside_the_frame(aspect):
    cv, rec, fr = _render("clip", {"asset": "a", "word": "Amad a vuestros enemigos", "credit": "Video: Matthias_Groeneveld / Pixabay", "alt": "x"}, aspect, words=_words("y sigue siendo de"))
    big = [t for t in rec["text"] if t[5] >= 60]
    assert big, "the punchline was not drawn"
    assert "".join(t[0].replace(" ", "") for t in big) == "Amadavuestrosenemigos" or {t[0] for t in big} <= {"Amad a vuestros", "enemigos", "Amad a", "vuestros enemigos", "Amad", "a vuestros", "Amad a vuestros enemigos"}
    for s, l, t, r, b, size in big:
        assert l >= 24 - 3 and r <= fr.W - 24 + 3, f"'{s}' leaves the frame: {l:.0f}..{r:.0f} of {fr.W}"
    assert _frame_problems(rec, fr) == []
    _save(cv, f"owner_word_{aspect.replace(':', 'x')}")


def test_the_fit_proves_the_old_single_line_would_have_overflowed():
    cv = Canvas(1080, 1920, ss=1)
    one_line = cv.measure("Amad a vuestros enemigos", "bold", cv.fit_text("Amad a vuestros enemigos", "bold", 936, 260, 256, 70)[0])
    assert one_line > 1080, "the owner's bug: the whole phrase on one line at the wrapped block's size"


# ----------------------------------------------------------------------------- golden matrix: scene types x aspect ratios x languages x extremes
def _props(stype: str, text: str) -> dict:
    if stype == "title":
        return {"title": text, "subtitle": text[:60]}
    if stype == "quote":
        return {"text": text, "author": "Autor Muy Largo De Prueba"}
    if stype == "kinetic_text":
        return {"text": text if len(text.split()) >= 2 else text + " " + text}
    if stype == "clip":
        return {"asset": "a", "word": text[:60], "credit": "Video: " + text[:70] + " / Pixabay", "alt": text[:60]}
    if stype == "image":
        return {"asset": "a", "credit": "Photo: " + text[:70] + " / Unsplash", "alt": text[:40]}
    raise KeyError(stype)


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("stype", ["title", "quote", "kinetic_text", "clip", "image"])
def test_every_text_of_every_scene_is_inside_the_frame(stype, aspect):
    bad = []
    for key, text in TEXTS:
        try:
            cv, rec, fr = _render(stype, _props(stype, text), aspect, words=_words(text))
        except ValueError:   # a sanitizer-level refusal of a scene's text is the plan's rule, not a layout failure
            continue
        for s, why in _frame_problems(rec, fr):
            bad.append((key, s[:30], why))
        if PNG_DIR and key in ("es:0", "de:1", "x:nospace", "x:emoji"):
            _save(cv, f"{stype}_{aspect.replace(':', 'x')}_{key.replace(':', '_')}")
    assert bad == []


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_headline_and_the_caption_box_never_overlap(aspect):
    for key, text in TEXTS:
        ctx = _ctx(aspect)
        fr = ctx.frame
        cv = Canvas(fr.W, fr.H, ss=1)
        with probe.recording() as head:
            SCENES["clip"][0](cv, {"asset": "a", "word": text[:60]}, 3.0, 8.0, TH, ctx)
        with probe.recording() as cap:
            draw_captions(cv, TH, _words(text), 3.0, fr)
        boxes = [s for s in cap["shape"] if s[4] == "rrect"]
        assert boxes, "no caption box drawn"
        big = [t for t in head["text"] if t[5] >= 50]
        for x0, y0, x1, y1, _ in boxes:
            for s, l, t, r, b, size in big:
                assert not tf.overlaps((l, t, r, b), (x0, y0, x1, y1)), f"{key}: headline '{s[:20]}' overlaps the caption box in {aspect}"
            assert x0 >= -0.5 and x1 <= fr.W + 0.5, f"{key}: the caption box leaves the frame"
            assert x1 - x0 <= fr.W - 16 + 0.5


def test_a_caption_page_with_one_huge_word_shrinks_never_overflows():
    for aspect in ASPECTS:
        for text in ("Donaudampfschifffahrtsgesellschaftskapitänsmütze " * 2, "x" * 90, "🙂" * 40):
            fr = Frame.parse(aspect, "1080p")
            cv = Canvas(fr.W, fr.H, ss=1)
            with probe.recording() as rec:
                draw_captions(cv, TH, _words(text), 3.0, fr)
            assert _frame_problems(rec, fr) == [], (aspect, text[:20])


# ----------------------------------------------------------------------------- the module itself
def _fake(t: str, size: float) -> float:
    return 0.55 * size * len(t)


def test_balanced_wrap_and_largest_size():
    r = tf.fit_block(_fake, "uno dos tres cuatro cinco seis siete ocho", max_w=400, max_h=300, start=120, min_size=20)
    assert r.ok and r.size > 20 and max(_fake(l, r.size) for l in r.lines) <= 400 and r.height <= 300
    spread = max(len(l) for l in r.lines) - min(len(l) for l in r.lines)
    assert spread <= 10


def test_a_long_word_shrinks_before_it_breaks_then_breaks_then_ellipsizes():
    r = tf.fit_block(_fake, "Verantwortlichkeit", max_w=300, max_h=200, start=100, min_size=20)
    assert r.ok and r.lines == ["Verantwortlichkeit"] and _fake(r.lines[0], r.size) <= 300
    r = tf.fit_block(_fake, "Verantwortlichkeit", max_w=100, max_h=200, start=100, min_size=40)    # does not fit whole at 40: broken with hyphens
    assert "broken_word" in r.degraded and all(_fake(l, r.size) <= 100 for l in r.lines) and r.lines[0].endswith("-")
    r = tf.fit_block(_fake, "palabra " * 60, max_w=200, max_h=70, start=40, min_size=30, max_lines=2)
    assert "ellipsis" in r.degraded and len(r.lines) <= 2 and r.lines[-1].endswith("...") and _fake(r.lines[-1], r.size) <= 200


def test_no_hyphen_without_letters_and_graphemes_are_never_split():
    pieces = tf.break_word(_fake, "1234567890123456", 20, 60)
    assert all(not p.endswith("-") for p in pieces) and "".join(pieces) == "1234567890123456"
    flag_family = "🇪🇸👨‍👩‍👧‍👦👍🏽"
    assert tf.graphemes(flag_family) == ["🇪🇸", "👨‍👩‍👧‍👦", "👍🏽"]
    assert "".join(tf.break_word(_fake, flag_family * 3, 20, 25)) == flag_family * 3
    assert all(not p.endswith("-") for p in tf.break_word(_fake, "你好世界你好世界你好", 20, 60, "zh"))


def test_the_excursion_is_reserved_and_the_animation_is_proven_inside():
    ex = tf.Excursion(pad_x=6, pad_y=4, scale=1.08, slide_x=10, slide_y=12)
    r = tf.fit_block(_fake, "uno dos tres cuatro cinco", max_w=500, max_h=300, start=200, min_size=20, excursion=ex)
    safe = (0.0, 0.0, 500.0, 300.0)
    frames = [(1.0, 0.0, 0.0), (1.08, 0.0, 0.0), (1.08, 10.0, 12.0), (1.0, -10.0, -12.0), (1.0, 10.0, 12.0)]
    top = (300 - r.height) / 2
    assert tf.verify(r, _fake, safe, 250.0, top, ex, frames) == []
    wide = tf.FitResult(["x" * 100], 30.0, 35.0, 0, 35.0)    # a block known to be too wide is reported loudly
    assert tf.verify(wide, _fake, safe, 250.0, 100.0, ex, frames)


def test_the_headline_rise_stays_inside_the_safe_box_in_every_frame():
    for size in (40, 120, 256):
        scale, dx, dy = hm.max_excursion(size)
        assert scale == 1.0 and dx == 0.0 and 0 <= dy <= hm.HEADLINE_RISE_MAX_PX
        for i in range(0, 40):
            a, rise = hm.enter(i / 30.0)
            assert hm.dy(rise, size) <= dy + 1e-9


def test_degradation_is_counted():
    tf.reset_stats()
    tf.fit_block(_fake, "palabra " * 80, max_w=100, max_h=40, start=30, min_size=20, max_lines=1, where="test")
    st = tf.stats()
    assert st["text_fit_degraded"] == 1 and st["ellipsis"] == 1 and st["fit"] == 1


def test_property_random_strings_always_fit():
    rnd = random.Random(408)
    alphabet = "abcdefghijklmnopqrstuvwxyzáéíóúñüßçãõ0123456789 ,.-¿?!🙂🔥你好"
    cv = Canvas(1080, 1920, ss=1)
    m = lambda t, z: cv.measure(t, "bold", z)   # noqa: E731  (the real font)
    for _ in range(120):
        n = rnd.choice([1, 5, 20, 60, 140])
        text = "".join(rnd.choice(alphabet) for _ in range(n))
        if rnd.random() < 0.5:
            text = " ".join(rnd.choice([w for w in text.split(" ") if w] or ["x"]) for _ in range(rnd.randint(1, 18)))
        w, h = rnd.choice([(936, 300), (900, 260), (500, 200), (1480, 480)])
        r = tf.fit_block(m, text, max_w=w, max_h=h, start=rnd.choice([120, 256]), min_size=rnd.choice([24, 40, 56]), line_height=1.12, max_lines=rnd.choice([None, 2, 3]))
        if not text.split():
            continue
        assert r.lines, text
        assert all(m(l, r.size) <= w + 0.5 for l in r.lines), (text, r.size, r.lines)
        assert r.height <= h + 1e-6 or r.degraded, (text, r.height)
        if _ % 10 == 0:   # deterministic: the same call twice gives the same answer
            assert tf.fit_block(m, text, max_w=w, max_h=h, start=256, min_size=24).lines == tf.fit_block(m, text, max_w=w, max_h=h, start=256, min_size=24).lines
