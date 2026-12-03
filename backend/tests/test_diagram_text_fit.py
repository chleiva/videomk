"""R235: every text of a diagram is fitted to its box, deterministically (docs/DIAGRAM_TEXT_FIT_2026-11-29.md).

The owner's case ("Colony's interests come second", cut to "come se" in the last box of a three-box flow): the sanitizer cut every label at 26 characters in the middle of a word.
These tests pin the fix: the words survive the sanitizer, the boxes grow (all alike) before the type shrinks, the chain is rearranged before the type shrinks, an edge label sits beside
its arrow and the travelling dot stays off it, and a post-layout guard measures every text against its container on saved fixtures and on stress strings. No model, no paid call.
"""
import copy
import json
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

import pytest

from engine import plan as plan_mod
from engine.canvas import Canvas
from engine.frame import Frame
from engine.scenes import diagram_fit as fit
from engine.scenes import flow_scenes as fs
from engine.scenes.base import SceneCtx
from engine.scenes.style_kit import area, pal_for, title_block
from engine.theme import THEMES
from tests import text_fit_probe as probe

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "r235_qa_diagrams.json")
ASPECTS = ("16:9", "9:16", "1:1")
STYLES = ("cards", "pills", "ladder", "stack")

OWNER = {"title": "Metropole and colony", "style": "cards", "accent": "amber", "emphasis": 0,
         "nodes": [{"id": "metropole", "label": "Metropole (homeland)", "icon": "crown"}, {"id": "colony", "label": "Colony, kept separate", "icon": "flag"},
                   {"id": "interests", "label": "Colony's interests come second"}],
         "edges": [["metropole", "colony", "rule"], ["colony", "interests", "interests"]]}


def _plan(props, aspect="16:9", style=None):
    """The fitted plan exactly as flow_scenes.draw computes it (same title block, same content band), with the sanitized props and the labels."""
    props = plan_mod.sanitize_props("diagram", copy.deepcopy(props))
    if style:
        props["style"] = style
    fr = Frame.parse(aspect, "1080p")
    cv = Canvas(fr.W, fr.H, ss=1)
    ctx = SceneCtx(frame=fr, captions=False)
    th = THEMES["midnight"]
    y = title_block(cv, th, pal_for(th, props.get("accent")), props.get("title", ""), 7.0, ctx) if props.get("title") else float(ctx.top + 20)
    top, bot = area(ctx, y + 6)
    plan = fs.plan_for(cv, props, fr, top, bot)
    nodes, by_id, layer, n_layers, order, edges = fs._model(props)
    labels = {nid: str(by_id[nid].get("label") or nid) for nid in order}
    return plan, cv, labels, edges, fr, top, bot, props


def _check(props, aspect="16:9", style=None):
    plan, cv, labels, edges, fr, top, bot, _ = _plan(props, aspect, style)
    return plan, fit.check_plan(cv, plan, labels, edges, fr, top, bot)


def _chain(labels, edge_labels=None, style="cards"):
    n = len(labels)
    el = edge_labels or [""] * (n - 1)
    return {"title": "Stress", "style": style, "nodes": [{"id": f"n{i}", "label": t} for i, t in enumerate(labels)],
            "edges": [[f"n{i}", f"n{i + 1}"] + ([el[i]] if el[i] else []) for i in range(n - 1)]}


# ------------------------------------------------------------------ the sanitizer keeps the words
def test_clamp_words():
    assert fit.clamp_words("  Colony's   interests come second ", 60) == "Colony's interests come second"
    assert fit.clamp_words("a b c d e f g h", 7) == "a b c…"            # cut at a word, ellipsis counted in the limit
    assert fit.clamp_words("x" * 90, 20) == "x" * 19 + "…"             # one word longer than the limit is cut at the limit
    assert fit.clamp_words(None, 10) == ""
    for s in ("one two three four five six seven", "Bundesverfassungsgerichtsentscheidung " * 4):
        once = fit.clamp_words(s, 30)
        assert fit.clamp_words(once, 30) == once and len(once) <= 30


def test_sanitizer_keeps_the_owner_words():
    out = plan_mod.sanitize_props("diagram", OWNER)
    assert out["nodes"][2]["label"] == "Colony's interests come second"            # it was "Colony's interests come se"
    assert [n["label"] for n in out["nodes"]][:2] == ["Metropole (homeland)", "Colony, kept separate"]
    out2 = plan_mod.sanitize_props("diagram", {"nodes": [{"id": "a", "label": "Start"}, {"id": "b", "label": "End"}], "edges": [["a", "b", "two or three words please"]]})
    assert out2["edges"][0][2] == "two or three words please"                        # it was cut at 22 characters
    assert plan_mod.sanitize_props("diagram", out) == out                            # idempotent


def test_sanitizer_maximum_cuts_at_a_word_only_beyond_the_maximum():
    long = "alpha " * 20
    out = plan_mod.sanitize_props("diagram", {"nodes": [{"id": "a", "label": long}, {"id": "b", "label": "B"}], "edges": []})
    lab = out["nodes"][0]["label"]
    assert len(lab) <= fit.NODE_LABEL_MAX and lab.endswith("alpha…") and " " + "alph…" not in lab


def test_other_sanitizers_do_not_cut_mid_word():
    from engine.scenes import ELEMENTS
    fc = ELEMENTS["flowchart"].sanitize({"nodes": [{"id": "a", "label": "Start", "kind": "start"}, {"id": "b", "label": "Foreign earnings go to Britain"}, {"id": "c", "label": "Done", "kind": "end"}],
                                         "edges": [["a", "b"], ["b", "c", "after a long wait"]]})
    assert fc["nodes"][1]["label"] == "Foreign earnings go to Britain" and fc["edges"][1][2] == "after a long wait"
    tl = plan_mod.sanitize_props("timeline", {"events": [{"date": "1757", "label": "Battle of Plassey gives the Company control of Bengal rapidly"}, {"date": "1857", "label": "Revolt"}]})
    assert tl["events"][0]["label"].endswith("rapidly")
    st = ELEMENTS["steps"].sanitize({"steps": [{"label": "Collect the evidence and keep it safe", "detail": "d" * 5}, "Two", "Three"]})
    assert st["steps"][0]["label"] == "Collect the evidence and keep it safe"
    cut = ELEMENTS["steps"].sanitize({"steps": [{"label": "Collect the evidence carefully and keep it all safe forever"}, "Two", "Three"]})
    assert cut["steps"][0]["label"].endswith("…") and " " + "saf…" not in cut["steps"][0]["label"] and len(cut["steps"][0]["label"]) <= 40


# ------------------------------------------------------------------ the owner's case
@pytest.mark.parametrize("aspect", ASPECTS)
def test_owner_case_fits_in_every_aspect_without_shrinking_or_losing_a_word(aspect):
    plan, probs = _check(OWNER, aspect)
    assert probs == []
    assert plan.report["depth"] == "none" and not plan.report["shrunk"] and not plan.report["hyphenated"]
    assert plan.size >= plan.report["size_ref"] - 1e-6                     # the type is never smaller than today's
    assert "come second" in " ".join(plan.lines["interests"]).replace("\n", " ") or plan.lines["interests"][-1] == "second"
    assert "".join(" ".join(plan.lines["interests"]).split()) == "Colony'sinterestscomesecond"


def test_owner_case_boxes_are_all_alike_and_equally_spaced():
    plan, _ = _check(OWNER, "16:9")
    rects = [plan.pos[k] for k in ("metropole", "colony", "interests")]
    assert len({(round(r[2]), round(r[3])) for r in rects}) == 1               # one size
    gaps = [rects[1][0] - (rects[0][0] + rects[0][2]), rects[2][0] - (rects[1][0] + rects[1][2])]
    assert abs(gaps[0] - gaps[1]) < 1.0 and min(gaps) >= 100                    # equal gaps
    left = rects[0][0]
    right = rects[2][0] + rects[2][2]
    assert abs((left + right) / 2 - 960) < 1.0                                    # centred


def test_edge_label_sits_beside_its_arrow_and_the_dot_cannot_cover_it():
    plan, cv, labels, edges, fr, top, bot, _ = _plan(OWNER, "16:9")
    assert plan.labels and all(l.side == "above" for l in plan.labels.values())
    for key, lab in plan.labels.items():
        line = fit.dense(plan.routes[key], 3.0)
        r = lab.rect(0)
        assert not any(r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3] for x, y in line)       # the dot travels this line: it never meets the pill
        assert fit.dot_in_clear(lab, lab.cx, lab.cy) is False                                       # and where it would, the renderer skips it
        assert fit.dot_in_clear(lab, lab.cx, lab.cy + lab.h) is True or lab.h < 20


# ------------------------------------------------------------------ the recorded cases of the QA video
def _fixture_scenes():
    return [s for s in json.load(open(FIX))["scenes"] if s["type"] == "diagram"]


@pytest.mark.parametrize("aspect", ASPECTS)
def test_recorded_qa_diagrams_fit_never_shrink_in_their_own_style(aspect):
    for sc in _fixture_scenes():
        plan, probs = _check(sc["props"], aspect)
        assert probs == [], (sc["props"]["title"], probs)
        assert plan.report["depth"] == "none", (sc["props"]["title"], plan.report)      # last resort triggers on none of the recorded cases
        assert plan.size >= plan.report["size_ref"] - 1e-6


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("style", STYLES)
def test_recorded_qa_diagrams_fit_in_every_style(aspect, style):
    for sc in _fixture_scenes():
        plan, probs = _check(sc["props"], aspect, style)
        assert probs == [], (sc["props"]["title"], style, probs)
        assert not plan.report.get("overflow") and plan.report["depth"] in ("none", "soft"), (sc["props"]["title"], style, plan.report)


def test_recorded_qa_words_are_all_drawn():
    for sc in _fixture_scenes():
        props = plan_mod.sanitize_props("diagram", sc["props"])
        assert probe.probe_words("diagram", props, "16:9") == []


# ------------------------------------------------------------------ rules: grow, then rearrange, then (last resort) shrink
def test_legacy_layout_is_kept_when_it_already_fits():
    plan, probs = _check(_chain(["Plan", "Build", "Ship"]), "16:9")
    assert probs == [] and plan.report["arrangement"] == "legacy"


def test_long_text_grows_the_boxes_then_rearranges_the_chain():
    five = _chain(["Citizens petition their local representative", "Committee drafts and amends the bill", "Both chambers debate and vote on the final text",
                   "The head of state signs it into law", "Courts interpret and enforce the new law"], ["lobbying and hearings", "report", "passed by majority", "in force"])
    land, probs = _check(five, "16:9")
    assert probs == [] and land.report["arrangement"] in ("snake", "row") and land.report["depth"] == "none"
    tall, probs = _check(five, "9:16")
    assert probs == [] and tall.report["arrangement"] in ("column", "u") and tall.report["depth"] == "none"
    sizes = {(round(r[2]), round(r[3])) for r in land.pos.values()}
    assert len(sizes) == 1                                                       # consistent boxes


@pytest.mark.parametrize("n", [2, 3, 4, 5, 6])
@pytest.mark.parametrize("aspect", ASPECTS)
def test_two_to_six_boxes_with_moderate_text_fit_and_shrink_only_when_the_frame_is_full(n, aspect):
    labels = ["Colonial administration collects the taxes", "Raw goods sent to the metropole", "Factories there turn them into products", "Markets abroad buy the finished goods",
              "Profits flow back to investors", "Colony budget stays small"][:n]
    plan, probs = _check(_chain(labels, ["tax", "ships", "sold", "profit", "budget"][:n - 1]), aspect)
    assert probs == [] and not plan.report.get("overflow"), (n, aspect, plan.report)
    if aspect == "16:9" or (n <= 3 and aspect == "9:16"):
        assert plan.report["depth"] == "none", (n, aspect, plan.report)


# ------------------------------------------------------------------ stress strings
LONG_WORD = "Bundesverfassungsgerichtsentscheidung"
STRESS = {
    "long word": [LONG_WORD, "Short", "Another step"],
    "german": ["Gesetzgebungsverfahren und Ausschussberatungen", "Verbraucherschutzverordnung tritt in Kraft", "Rechtsstaatlichkeit"],
    "dutch": ["Arbeidsongeschiktheidsverzekering", "Gemeenteraadsverkiezingen vinden plaats", "Klaar"],
    "spanish": ["Responsabilidad extracontractual", "Desestabilización institucional progresiva", "Fin"],
    "five words": ["one two three four five", "alpha beta gamma delta epsilon", "red green blue cyan black"],
    "sixty chars": ["Sixty characters make a really long label that wraps a lot ok", "Another label that is just as long as the first one is now", "Short"],
    "hindi": ["लोकतांत्रिक सरकार की स्थापना", "भारतीय संविधान के अनुसार शासन", "अंतिम चरण"],
    "arabic": ["الحكومة الديمقراطية الحديثة", "المؤسسات الدستورية الوطنية", "الخطوة الأخيرة"],
    "cjk": ["殖民地的利益排在第二位而不是第一位", "宗主国与殖民地保持分离", "结束"],
}


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name", list(STRESS))
def test_stress_strings_fit_the_container_or_say_so(name, aspect, caplog):
    labels = STRESS[name]
    with caplog.at_level(logging.WARNING):
        plan, probs = _check(_chain(labels, ["an edge label of five words", "short"]), aspect)
    assert probs == [], (name, aspect, plan.report, probs)
    assert not plan.report.get("overflow"), (name, aspect, plan.report)
    if plan.report["depth"] != "none":                                           # the last resort was used: it is logged (like the V3_* events) and bounded
        assert any("DIAGRAM_FIT_LAST_RESORT" in r.getMessage() for r in caplog.records)
        assert plan.size >= fit.DEEP_MIN_PX - 1e-6 or plan.size >= plan.report["size_ref"] * fit.DEEP_FLOOR - 1e-6
    else:
        assert plan.size >= plan.report["size_ref"] - 1e-6


def test_last_resort_is_logged_and_bounded(caplog):
    props = _chain(["Citizens petition their local representative", "Committee drafts and amends the bill", "Both chambers debate and vote on the final text",
                    "The head of state signs it into law", "Courts interpret and enforce the new law"], ["lobbying and hearings", "report", "passed by majority", "in force"])
    with caplog.at_level(logging.WARNING):
        plan, probs = _check(props, "1:1")
    assert probs == [] and plan.report["depth"] in ("soft", "deep")                   # five long steps in the square frame: the type has to give a little
    msgs = [r.getMessage() for r in caplog.records if "DIAGRAM_FIT_LAST_RESORT" in r.getMessage()]
    assert msgs and f"depth={plan.report['depth']}" in msgs[0]
    assert plan.size >= plan.report["size_ref"] * fit.DEEP_FLOOR - 1e-6


def test_beyond_the_supported_maximum_the_overflow_is_flagged_and_logged(caplog):
    """Six boxes of sixty characters with five-word edge labels in the square frame cannot be drawn readably: the plan says so (overflow) and logs it; no word is lost."""
    props = _chain(["Sixty characters make a really long label that wraps a lot ok"] * 6, ["a label of five words long"] * 5)
    with caplog.at_level(logging.WARNING):
        plan, probs = _check(props, "1:1")
    assert plan.report.get("overflow") is True and plan.report["depth"] == "deep"
    assert any("overflow=True" in r.getMessage() for r in caplog.records)
    assert not any("words lost" in p for p in probs)


def test_a_word_wider_than_any_box_is_hyphenated_never_lost():
    cv = Canvas(1080, 1920, ss=1)
    pieces = fit.split_word(cv, "x" * 80, 40.0, 300.0)
    assert len(pieces) > 1 and all(p.endswith("-") for p in pieces[:-1]) and "".join(p.rstrip("-") for p in pieces) == "x" * 80
    assert all(cv.measure(p, "semibold", 40.0) <= 300.0 + 0.5 for p in pieces)
    lines = fit.wrap_text(cv, "short " + "y" * 60 + " tail", 40.0, 300.0, True)
    assert "".join(l.rstrip("-").replace(" ", "") for l in lines) == "short" + "y" * 60 + "tail"


def test_edge_label_with_many_words_grows_its_pill_and_does_not_overlap_a_box():
    props = _chain(["First step of the process", "Second step of the process", "Third step"], ["a label with a good few words in it", "short"])
    for aspect in ASPECTS:
        plan, probs = _check(props, aspect)
        assert probs == [], (aspect, probs)
        lab = plan.labels[("n0", "n1")]
        assert len(lab.lines) >= 1 and lab.w > 100 and lab.side in ("above", "beside")


# ------------------------------------------------------------------ the guard itself
def test_guard_reports_a_text_that_does_not_fit():
    plan, cv, labels, edges, fr, top, bot, _ = _plan(OWNER, "16:9")
    bad = fit.Plan(dict(plan.pos), plan.variant, plan.style, plan.size, dict(plan.lines), plan.labels, plan.routes)
    bad.lines["interests"] = ["Colony's", "interests", "come", "se"]                                       # the owner's clipped text
    assert any("words lost" in p for p in fit.check_plan(cv, bad, labels, edges, fr, top, bot))
    x, y, w, h = bad.pos["colony"]
    bad.pos["colony"] = (x, y, 120.0, h)                                                                    # a box far too narrow for its words
    bad.lines["interests"] = plan.lines["interests"]
    assert any("text box" in p for p in fit.check_plan(cv, bad, labels, edges, fr, top, bot))


def test_probe_catches_text_outside_its_shape_and_lost_words():
    rec = {"text": [("A very long caption", 100.0, 100.0, 700.0, 140.0, 40)], "shape": [(90.0, 90.0, 400.0, 150.0, "rrect")]}
    assert probe.problems(rec, 1920, 1080)
    rec_ok = {"text": [("Fits", 100.0, 100.0, 200.0, 140.0, 40)], "shape": [(90.0, 90.0, 400.0, 150.0, "rrect")]}
    assert probe.problems(rec_ok, 1920, 1080) == []
    assert probe.lost_words({"title": "Hello brave world"}, {"text": [("Hello world", 0, 0, 1, 1, 10)], "shape": []}) == ["brave"]
    assert probe.lost_words({"title": "Hello brave world"}, {"text": [("Hello", 0, 0, 1, 1, 10), ("brave wor-", 0, 0, 1, 1, 10), ("ld", 0, 0, 1, 1, 10)], "shape": []}) == []


# ------------------------------------------------------------------ the other diagram-like scenes: no word lost, no text out of its shape (generic probe)
LONG = "and then a few more words that a model might well write here"


def _grow(o, key=None, n=70):
    if isinstance(o, str):
        return o if key in probe.SKIP_KEYS or key == "actors" or len(o) < 3 else (o + " " + LONG)[:n]
    if isinstance(o, list):
        if o and all(isinstance(x, list) for x in o):
            return [x[:2] + [_grow(y, "edge", 40) for y in x[2:]] for x in o]
        return [_grow(x, key, n) for x in o]
    if isinstance(o, dict):
        return {k: _grow(v, k, n) for k, v in o.items()}
    return o


FAMILY = ("flowchart", "sequence", "versus", "table", "ranking", "steps", "funnel", "checklist")


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("stype", FAMILY)
def test_family_scenes_keep_every_word_inside_their_shapes(stype, aspect):
    from engine.scenes import ELEMENTS
    el = ELEMENTS[stype]
    if aspect not in el.formats:
        pytest.skip("not native")
    for sm in el.samples:
        props = el.sanitize(_grow(copy.deepcopy(sm), n=48 if stype == "steps" else 70))   # R407: steps cards carry words inside their card at 22 px or more; a 70+70 character card on a square is trimmed with an ellipsis (tests/test_steps_fit_r407.py)
        assert probe.probe(stype, props, aspect) == [], (stype, aspect)
        assert probe.probe_words(stype, props, aspect) == [], (stype, aspect)


BUILTIN = {
    "bullets": {"heading": "What really matters in the long run for everyone", "style": "cards",
                "items": ["A deliberately long list item that runs on to the full eighty characters allowed..", "Short",
                          "Verbraucherschutzverordnungsentwurf und Bundesverfassungsgericht ist sehr lang", "Another fairly long item with many words in it to fill up the width", "Last one"]},
    "timeline": {"title": "A timeline title of fifty characters or so, yes", "events": [
        {"date": "1600-1900", "label": "East India Company founded and given a royal charter to trade"}, {"date": "1757", "label": "Battle of Plassey gives the Company control of Bengal rapidly"},
        {"date": "1857", "label": "Verbraucherschutzverordnungsentwurf in India"}, {"date": "1947", "label": "Independence and partition of the subcontinent into two states"},
        {"date": "1997", "label": "Hong Kong handed back"}]},
}


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("stype", list(BUILTIN))
def test_timeline_and_list_keep_every_word_inside_their_cards(stype, aspect):
    props = plan_mod.sanitize_props(stype, copy.deepcopy(BUILTIN[stype]))
    assert probe.probe(stype, props, aspect) == [], (stype, aspect)
    assert probe.probe_words(stype, props, aspect) == [], (stype, aspect)


def test_every_diagram_style_renders_the_stress_set():
    from tests.element_utils import render
    for style in STYLES:
        for aspect in ASPECTS:
            props = plan_mod.sanitize_props("diagram", _chain(STRESS["german"], ["Verfassungsbeschwerde", "Inkrafttreten"], style))
            assert render("diagram", props, 7.0, 8.0, "paper", aspect=aspect).size[0] > 0
