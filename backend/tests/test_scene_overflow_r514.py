"""R514 (docs/SCENE_OVERFLOW_R514.md): six numbered cards in one row of a 4:5 frame ('1Amazon', 'Mi- cr- os- oft', '6' under 'Anthropic', the last card out of the frame), owner 4 Dec 2026,
QA video 292666c3. Deterministic, no model, no network: USD 0.

  * the owner's scene (tests/fixtures/scene_overflow_r514_owner.json, the props the timeline stored) is drawn by flow v2 as a hub over two columns of cards, in 4:5, 1:1 and 9:16;
  * the same scene without flow v2 (the old diagram, the fallback) is re-planned in wrapped rows with the hub between them: no overflow, no short word cut, check_plan clean;
  * the overflow audit (tests/scene_overflow_audit.py) finds nothing on the combinations this round fixed; every one of them failed on the code before (61a86ae9);
  * the guard predicate leaves a clean plan alone and the runtime guard counts what stays broken.
The calm pins (R341, R424, R425, R431, R432, R434, R408) are the proof that a plan that was fine keeps its pixels.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import scene_overflow_audit as A  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "scene_overflow_r514_owner.json")
NAMES = ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic", "AI threatens encryption"]


def owner():
    return json.load(open(FIX))


def _plain(props):
    p = json.loads(json.dumps(props))
    p.pop("flow_v2", None)
    return p


# ----------------------------------------------------------------------------- the owner's scene
@pytest.mark.parametrize("aspect", ["4:5", "9:16"])   # 1:1 has no room for a hub over three rows: the fallback (wrapped rows, below) draws it, clean
def test_owner_scene_flow_v2_draws_the_hub_layout(aspect):
    from engine.canvas import Canvas
    from engine.frame import Frame
    from engine import text_fit
    from engine.scenes import flow_v2
    from engine.scenes.base import SceneCtx

    fx = owner()
    fr = Frame.parse(aspect, "1080p")
    ctx = SceneCtx(frame=fr, captions=True)
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    box = flow_v2.content_box(fr, ctx, flow_v2.title_bottom(cv, fx["props"], ctx))
    lay = flow_v2.build(cv, fx["props"], fr, box)
    assert lay is not None and lay.variant == "radial", "flow v2 gave up and the old diagram was drawn (the owner's frame)"
    bodies = lay.bodies()
    for a in range(len(bodies)):
        for b in range(a + 1, len(bodies)):
            assert not text_fit.overlaps(bodies[a], bodies[b]), "two cards overlap"
    for it in lay.items:
        tr = flow_v2.text_rect(it)
        assert tr is not None and it.text.lines and "-" not in "".join(it.text.lines)
        x0, y0, x1, y1 = it.body
        assert x0 - 0.5 <= tr[0] and tr[2] <= x1 + 0.5 and y0 - 0.5 <= tr[1] and tr[3] <= y1 + 0.5, "a label leaves its card"
        if it.badge:
            bx, by, br = it.badge
            assert bx + br <= tr[0] + 0.5, "the number badge sits over the label"
        assert box[0] - 0.5 <= x0 and x1 <= box[2] + 0.5 and box[1] - 0.5 <= y0 and y1 <= box[3] + 0.5, "a card leaves the safe box"
    for k, pts in enumerate(lay.routes):   # no spoke runs across another card
        s, d = lay.pairs[k]
        for it in lay.items:
            if it.i in (s, d) or it.body is None:
                continue
            assert not flow_v2._hits(pts, flow_v2._inflate(it.body, -6.0)), "a spoke crosses card %d" % it.i


@pytest.mark.parametrize("aspect", ["4:5", "1:1", "9:16"])
def test_owner_scene_rendered_has_no_overflow(aspect):
    fx = owner()
    res = A.measure("diagram", fx["props"], aspect, NAMES)
    assert res["problems"] == [], res["problems"]


@pytest.mark.parametrize("aspect", ["4:5", "1:1", "9:16", "16:9"])
def test_owner_scene_old_diagram_is_replanned_clean(aspect):
    """The fallback (the old diagram) with the flow v2 mark: the six-in-a-row plan overflowed (overflow=True, 'Mi-cr-os-oft'); the guard plans it again in wrapped rows."""
    from engine.canvas import Canvas
    from engine.frame import Frame
    from engine.scenes import diagram_fit as fit, flow_scenes
    from engine.scenes.base import SceneCtx
    from engine.scenes.style_kit import area, lr

    fx = owner()
    props = fx["props"]
    fr = Frame.parse(aspect, "1080p")
    ctx = SceneCtx(frame=fr, captions=True)
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    y = flow_v2_title_y(cv, props, ctx)
    top, bot = area(ctx, y + 6)
    model = flow_scenes._model(props)
    plan = fit.plan_diagram(cv, props, fr, top, bot, model, flow_scenes.layout, flow_scenes.route, flow_scenes.point_at)
    labels = {n["id"]: n["label"] for n in props["nodes"]}
    assert not fit.plan_is_broken(plan, labels), plan.report
    assert fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == []
    if not fr.landscape:
        assert plan.report["arrangement"].startswith("grid"), plan.report
        hub = plan.pos["g"]
        ys = sorted({round(r[1]) for k, r in plan.pos.items() if k != "g"})
        assert len(ys) == 2 and ys[0] < hub[1] < ys[1], "the hub sits between the two rows of its spokes"
    left, right = lr(fr)
    for x, y0, w, h in plan.pos.values():
        assert left - 1 <= x and x + w <= right + 1 and top - 1 <= y0 and y0 + h <= bot + 1


def flow_v2_title_y(cv, props, ctx):
    from engine.scenes import flow_v2
    return flow_v2.title_bottom(cv, props, ctx)


@pytest.mark.parametrize("aspect", ["4:5", "1:1", "9:16"])
def test_owner_scene_old_diagram_rendered_has_no_overflow(aspect):
    fx = owner()
    props = fx["props"]
    from engine.scenes import flow_v2
    orig = flow_v2.build
    flow_v2.build = lambda *a, **k: None    # the mark stays, no flow v2 variant is used: the fallback (the old diagram) is drawn
    flow_v2._PLANS.clear()
    try:
        res = A.measure("diagram", props, aspect, NAMES)
    finally:
        flow_v2.build = orig
        flow_v2._PLANS.clear()
    assert res["problems"] == [], res["problems"]


# ----------------------------------------------------------------------------- the audit: combinations fixed this round
FIXED = [   # (kind, words, n, aspect): every one failed on 61a86ae9 (docs/SCENE_OVERFLOW_R514.md, table)
    ("diagram_star_v2", "short", 3, "1:1"), ("diagram_star_v2", "short", 5, "1:1"), ("diagram_star_v2", "short", 5, "4:5"), ("diagram_star_v2", "short", 6, "1:1"),
    ("diagram_star_v2", "long", 6, "1:1"), ("diagram_star_v2", "long", 8, "16:9"),
    ("diagram_chain_v2", "long", 6, "16:9"), ("diagram_chain_v2", "long", 8, "16:9"),
    ("diagram_star", "short", 6, "4:5"), ("diagram_star", "short", 8, "9:16"), ("diagram_star", "short", 6, "16:9"), ("diagram_star", "long", 8, "1:1"),
    ("bullets_spotlight", "long", 2, "4:5"), ("bullets_keywords", "long", 2, "4:5"), ("bullets_keywords", "long", 4, "1:1"), ("bullets_keywords", "long", 4, "4:5"),
]


@pytest.mark.parametrize("kind,words,n,aspect", FIXED)
def test_audit_combination_fixed(kind, words, n, aspect):
    stype, raw = A.props_for(kind, n, A.WORDSETS[words])
    props = A.sanitize(stype, raw)
    res = A.measure(stype, props, aspect, A.WORDSETS[words])
    assert res["problems"] == [], res["problems"]


# ----------------------------------------------------------------------------- the guard
def test_short_word_cut_predicate():
    from engine.scenes.diagram_fit import short_word_cut
    assert short_word_cut(["Mi-", "cr-", "os-", "oft"], "Microsoft")
    assert short_word_cut(["Citi-", "es"], "Cities")
    assert not short_word_cut(["Microsoft"], "Microsoft")
    assert not short_word_cut(["Rolls-", "Royce"], "Rolls-Royce")                       # the word's own hyphen
    assert not short_word_cut(["Bundesverfassungs-", "gericht"], "Bundesverfassungsgericht")   # a long compound may be cut


def test_wrap_text_never_cuts_a_short_word():
    from engine.canvas import Canvas
    from engine.scenes.diagram_fit import SHORT_WORD, wrap_text
    cv = Canvas(1080, 1350, ss=1)
    assert wrap_text(cv, "Microsoft", 34, 40, True, min_word=SHORT_WORD) == ["Microsoft"]
    long_ = wrap_text(cv, "Bundesverfassungsgericht", 34, 200, True, min_word=SHORT_WORD)
    assert len(long_) > 1 and long_[0].endswith("-")


def test_runtime_guard_counts_what_stays_broken():
    from engine import text_fit
    before = text_fit.stats().get("scene_overflow", 0)
    text_fit.note_overflow("diagram", "aspect=4:5 nodes=9 test")
    assert text_fit.stats()["scene_overflow"] == before + 1


def test_clean_plan_is_not_replanned():
    """A diagram that fits keeps today's plan (the legacy arrangement): the guard acts only on a broken plan."""
    from engine.canvas import Canvas
    from engine.frame import Frame
    from engine.scenes import diagram_fit as fit, flow_scenes
    props = {"title": "Three", "nodes": [{"id": "a", "label": "Rain"}, {"id": "b", "label": "Crops"}, {"id": "c", "label": "Prices"}], "edges": [["a", "b"], ["b", "c"]], "style": "cards",
             "flow_v2": {"st": "editorial"}}
    fr = Frame.parse("16:9", "1080p")
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    plan = fit.plan_diagram(cv, props, fr, 300.0, 800.0, flow_scenes._model(props), flow_scenes.layout, flow_scenes.route, flow_scenes.point_at)
    assert "replanned" not in plan.report and plan.report["arrangement"] == "legacy"
