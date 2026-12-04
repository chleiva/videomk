"""R525 (docs/DIAGRAMS_SMALL_FIXES_R525.md): item 2 of the diagrams review (docs/DIAGRAMS_REVIEW_R522.md), the small renderer fixes. Deterministic: no model, no network, USD 0.

  - numbers 1, 2, 3 only where the content has an order (a chain, a loop); never on a hub's members, a free graph, the parts of a stack or nodes without arrows
  - the writer's node icon only when sure (its name or a curated synonym): 'alert' is no longer the rss glyph, 'arrow' no longer log-in
  - the sanitizer keeps a hub written after the 8th node (a star written spokes first)
  - the short-word guard on every diagram (no 'Citi-es' without the flow v2 mark)
  - size from the frame: the type aims at 38 x the frame's type scale before the label's own reference; a wrapped star has rows of a usable height and its hub is the hero
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine.canvas import Canvas  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.plan import sanitize_props  # noqa: E402
from engine.scenes import diagram_fit as fit  # noqa: E402
from engine.scenes import flow_scenes, flow_v2  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.style_kit import area, lr  # noqa: E402

COMPANIES = ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic", "Nvidia", "Mistral"]


def chain(labels, **kw):
    ids = ["n%d" % i for i in range(len(labels))]
    return dict({"nodes": [{"id": i, "label": l} for i, l in zip(ids, labels)], "edges": [[ids[k], ids[k + 1]] for k in range(len(ids) - 1)]}, **kw)


def star_in(labels, hub="AI threatens encryption", hub_first=False):
    spokes = [{"id": "s%d" % i, "label": l} for i, l in enumerate(labels)]
    h = {"id": "hub", "label": hub}
    return {"nodes": ([h] + spokes) if hub_first else (spokes + [h]), "edges": [[s["id"], "hub"] for s in spokes]}


def star_out(labels, hub="Open data"):
    spokes = [{"id": "s%d" % i, "label": l} for i, l in enumerate(labels)]
    return {"nodes": spokes + [{"id": "hub", "label": hub}], "edges": [["hub", s["id"]] for s in spokes]}


# ----------------------------------------------------------------------------- 1. badges: numbers only with an order
def test_order_comes_from_the_shape_of_the_content():
    assert flow_scenes.diagram_ordered(chain(["Rain fails", "Crops wither", "Prices rise"]))
    loop = chain(["Sun heats the ocean", "Vapour rises", "Clouds form", "Rain falls"])
    loop["edges"].append(["n3", "n0"])
    assert flow_scenes.diagram_ordered(loop)
    assert not flow_scenes.diagram_ordered(star_in(["China", "France", "Russia", "UK", "USA"], "UN Security Council"))
    assert not flow_scenes.diagram_ordered(star_out(["Cities", "Farmers", "Schools", "Start-ups"]))
    branch = {"nodes": [{"id": "r", "label": "Colonial rule"}, {"id": "a", "label": "Tribe A"}, {"id": "b", "label": "Tribe B"}], "edges": [["r", "a"], ["r", "b"], ["a", "b"]]}
    assert not flow_scenes.diagram_ordered(branch)                                                   # a free graph
    assert not flow_scenes.diagram_ordered(chain(["Command module", "Service module", "Lunar module"], title="Apollo 11 stack"))   # the parts of one thing
    assert not flow_scenes.diagram_ordered({"nodes": chain(["A", "B", "C"])["nodes"]})               # no arrows
    assert flow_scenes.diagram_ordered(dict(branch, ordered=True)) and not flow_scenes.diagram_ordered(dict(chain(["A", "B"]), ordered=False))   # a planner hint wins


def test_a_hub_s_members_are_never_numbered():
    p = sanitize_props("diagram", star_in(COMPANIES[:6]))
    nodes = p["nodes"]
    got = [flow_scenes.icon_for_node(p, n, i, n["label"]) for i, n in enumerate(nodes)]
    assert not any(g.startswith("#") for g in got), got                                            # the UN is not 1 and China not 2
    assert got == [""] * len(nodes)                                                                 # no icon fits these names: no badge at all
    c = sanitize_props("diagram", chain(COMPANIES[:4]))
    assert [flow_scenes.icon_for_node(c, n, i, n["label"]) for i, n in enumerate(c["nodes"])] == ["#1", "#2", "#3", "#4"]   # a sequence keeps its numbers


def test_flow_v2_hub_spokes_get_no_numbers_but_a_chain_does():
    p = star_in(COMPANIES[:6])
    labels = [n["label"] for n in p["nodes"]]
    assert flow_v2._icons(p, labels, p["nodes"], ordered=False) == [flow_v2.NO_BADGE] * len(labels)
    assert flow_v2._icons(p, labels, p["nodes"], ordered=True)[0] == "#1"
    fr = Frame.parse("4:5", "1080p")
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    lay = flow_v2.build(cv, dict(p, style="cards"), fr, (fr.margin_x, 420.0, fr.design_w - fr.margin_x, float(fr.content_bottom())))
    if lay is not None:                                                                              # drawn by flow v2: no spoke carries a number
        assert not any(it.icon.startswith("#") for it in lay.items), [it.icon for it in lay.items]


def test_the_number_badge_is_never_drawn_without_order(monkeypatch):
    drawn = []
    import engine.scenes.flow_scenes as fs
    monkeypatch.setattr(fs, "_tile", lambda *a, **k: drawn.append(a[5]))
    from tests.test_calm_golden_r341 import renderer, timeline
    from engine.renderer import release_caches
    release_caches()
    renderer(timeline("16:9", [("diagram", sanitize_props("diagram", star_in(COMPANIES[:5])), 6.0, [])])).frame_at(5.0)
    assert drawn == []                                                                              # no tile at all: the names are centred in their cards
    release_caches()
    renderer(timeline("16:9", [("diagram", sanitize_props("diagram", chain(COMPANIES[:4])), 6.0, [])])).frame_at(5.0)
    assert sorted(set(drawn)) == ["#1", "#2", "#3", "#4"]


# ----------------------------------------------------------------------------- 1b. sure icons only
@pytest.mark.parametrize("word", ["alert", "arrow", "coin", "step", "crowd", "nation", "bill"])
def test_a_loose_icon_match_is_refused(word):
    assert flow_scenes.sure_icon(word, "A label") == ""
    p = sanitize_props("diagram", {"nodes": [{"id": "a", "label": "First", "icon": word}, {"id": "b", "label": "Second"}], "edges": [["a", "b"]]})
    assert "icon" not in p["nodes"][0]


@pytest.mark.parametrize("word,name", [("lock", "lock"), ("money", "banknote"), ("server", "server"), ("rocket", "rocket")])
def test_a_sure_icon_is_kept(word, name):
    assert flow_scenes.sure_icon(word, "A label") == name
    p = sanitize_props("diagram", {"nodes": [{"id": "a", "label": "First", "icon": word}, {"id": "b", "label": "Second"}], "edges": [["a", "b"]]})
    assert p["nodes"][0]["icon"] == name


# ----------------------------------------------------------------------------- 2. the hub survives the trim
@pytest.mark.parametrize("n_spokes", [8, 9, 12])
@pytest.mark.parametrize("make", [star_in, star_out])
def test_a_hub_written_after_the_eighth_node_is_kept(n_spokes, make):
    p = sanitize_props("diagram", make((COMPANIES * 2)[:n_spokes]))
    ids = [n["id"] for n in p["nodes"]]
    assert len(ids) == 8 and "hub" in ids and ids[-1] == "hub"
    assert len(p["edges"]) == 7 and all("hub" in e[:2] for e in p["edges"])                          # a star of 7, not 8 unrelated names


def test_the_trim_is_unchanged_without_a_hub_beyond_the_cut():
    ten = chain(["Step %d" % i for i in range(10)])
    assert [n["id"] for n in sanitize_props("diagram", ten)["nodes"]] == ["n%d" % i for i in range(8)]
    first = star_in(COMPANIES, hub_first=True)                                                       # the hub already among the first 8
    assert [n["id"] for n in sanitize_props("diagram", first)["nodes"]] == ["hub"] + ["s%d" % i for i in range(7)]
    eight = star_in(COMPANIES[:7])
    assert sanitize_props("diagram", eight)["nodes"] == sanitize_props("diagram", eight)["nodes"] and len(sanitize_props("diagram", eight)["nodes"]) == 8


# ----------------------------------------------------------------------------- 3. size from the frame, the hub as hero
def _plan(props, aspect, title_y=300.0):
    fr = Frame.parse(aspect, "1080p")
    ctx = SceneCtx(frame=fr, captions=True)
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    top, bot = area(ctx, title_y)
    p = sanitize_props("diagram", props)
    model = flow_scenes._model(p)
    plan = fit.plan_diagram(cv, p, fr, top, bot, model, flow_scenes.layout, flow_scenes.route, flow_scenes.point_at)
    labels = {nid: str(model[1][nid].get("label")) for nid in model[4]}
    return fr, cv, top, bot, plan, labels, model


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_short_words_are_never_cut_without_the_flow_v2_mark(aspect):
    fr, cv, top, bot, plan, labels, model = _plan(star_out(["Cities", "Farmers", "Schools", "Start-ups"]), aspect)
    assert not fit.plan_is_broken(plan, labels), plan.report
    assert fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == []


@pytest.mark.parametrize("aspect", ["9:16", "1:1", "4:5"])
def test_a_wrapped_star_keeps_its_hub_between_its_spokes_as_the_hero(aspect):
    fr, cv, top, bot, plan, labels, model = _plan(star_in(COMPANIES[:6]), aspect)
    assert plan.report["arrangement"].startswith("grid"), plan.report
    hub = plan.pos["hub"]
    spokes = [r for k, r in plan.pos.items() if k != "hub"]
    assert min(r[1] for r in spokes) < hub[1] < max(r[1] for r in spokes)
    assert hub[3] >= max(r[3] for r in spokes) - 0.01                                               # never smaller than a spoke
    assert fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == []


def test_in_16x9_the_wrapped_hub_is_a_card_not_a_bar_across_the_frame():
    fr, cv, top, bot, plan, labels, model = _plan(star_in(COMPANIES[:7], "AI"), "16:9")
    if plan.report["arrangement"].startswith("grid"):
        left, right = lr(fr)
        hub = plan.pos["hub"]
        assert hub[2] < (right - left) - 100 - 1                                                       # narrower than the old full-width bar
        assert hub[3] > max(r[3] for k, r in plan.pos.items() if k != "hub")                          # taller than a spoke
        assert fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == []


def test_legacy_landscape_hub_is_taller_than_its_spokes():
    fr = Frame.parse("16:9", "1080p")
    cv = Canvas(fr.design_w, fr.design_h, ss=1)
    p = sanitize_props("diagram", star_out(["Cities", "Farmers", "Schools", "Start-ups"]))
    nodes, by_id, layer, n_layers, order, edges = flow_scenes._model(p)
    pos, variant, style = flow_scenes.layout(cv, "cards", nodes, layer, n_layers, edges, 180.0, 786.0, fr)
    assert pos["hub"][3] > pos["s0"][3] * 1.3
    assert flow_scenes.hub_of(p) == "hub" and flow_scenes.hub_of(sanitize_props("diagram", chain(["A", "B", "C"]))) is None


def test_type_aims_at_the_frame_size_before_the_label_reference():
    fr, cv, top, bot, plan, labels, model = _plan(chain(["Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice"], style="cards"), "16:9", 179.0)
    assert plan.report["size_aim"] >= 38.0 and plan.size >= 38.0 - 0.01                               # was 34: the longest label set the size of every node
    assert plan.report["depth"] == "none" and fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == []


def test_a_diagram_with_room_left_grows_to_the_frame():
    fr, cv, top, bot, plan, labels, model = _plan(chain(["Constantinople", "Donaudampfschifffahrt", "Internationalisation", "Bundesverfassungsgericht", "Telecommunications"]), "9:16")
    k = plan.report.get("grown")
    assert k is not None and 1.04 <= k <= 1.25, plan.report
    assert fit.check_plan(cv, plan, labels, model[5], fr, top, bot) == [] and not fit.plan_is_broken(plan, labels)


def test_a_plan_that_fills_its_frame_is_not_grown():
    fr, cv, top, bot, plan, labels, model = _plan(chain(["Collect", "Clean", "Label", "Train", "Test", "Review", "Ship", "Monitor"], style="pills"), "9:16")
    assert "grown" not in plan.report
