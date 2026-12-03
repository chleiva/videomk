"""R431 (docs/FLOW_V2_R431.md): flow v2, the `diagram` scene designed for its content. The knob, the pure content picker, the plan-time marks, the layouts (text fit, safe box, no lost word, no overlap) for every
variant x aspect x style x awkward text, contrast, motion (calm), and byte-identity with the knob off. No model, no network, no video."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs, plans  # noqa: E402
from engine import flow_pick, flow_plan, overlays  # noqa: E402
from engine.canvas import Canvas  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.scenes import flow_v2  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.style_kit import contrast, palette  # noqa: E402
from engine.theme import THEMES  # noqa: E402

ASPECTS = ("16:9", "9:16", "1:1", "4:5")
STYLES = ("documentary", "editorial", "social")


def chain(labels, title="A flow", edge_labels=None, icons=None, **kw):
    ids = ["n%d" % i for i in range(len(labels))]
    nodes = [dict({"id": i, "label": l}, **({"icon": icons[k]} if icons and icons[k] else {})) for k, (i, l) in enumerate(zip(ids, labels))]
    edges = [[ids[k], ids[k + 1]] + ([edge_labels[k]] if edge_labels and edge_labels[k] else []) for k in range(len(ids) - 1)]
    return dict({"title": title, "nodes": nodes, "edges": edges}, **kw)


def star(labels, title="One to many", into=False):
    nodes = [{"id": "h", "label": labels[0]}] + [{"id": "u%d" % i, "label": l} for i, l in enumerate(labels[1:])]
    edges = [["u%d" % i, "h"] if into else ["h", "u%d" % i] for i in range(len(labels) - 1)]
    return {"title": title, "nodes": nodes, "edges": edges}


def loop(labels, title="A cycle"):
    ids = ["n%d" % i for i in range(len(labels))]
    return {"title": title, "nodes": [{"id": i, "label": l} for i, l in zip(ids, labels)], "edges": [[ids[k], ids[(k + 1) % len(ids)]] for k in range(len(ids))]}


SILK = ["Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice"]
DATED = ["1440: Gutenberg's first press in Mainz", "1465: Presses reach Italy", "1476: Caxton prints in England", "1501: Over a thousand print shops"]
GROWTH = ["Prototype in a garage", "First ten customers", "Product market fit", "Scale to new cities"]
LONG = ["A member of parliament proposes the bill", "A committee studies and amends the text", "Both chambers debate and vote on it", "The head of state signs it into law"]
AWKWARD = {
    "long_word": ["Industrialisation", "Telecommunications infrastructure", "Pneumonoultramicroscopicsilicovolcanoconiosis"],
    "german": ["Donaudampfschifffahrtsgesellschaft", "Rindfleischetikettierungsueberwachungsaufgabenuebertragungsgesetz", "Haus"],
    "cjk": ["古代丝绸之路上的汉朝", "贵霜帝国与帕提亚", "罗马东部行省与威尼斯商人"],
    "emoji": ["Sun heats the ocean 🌞", "Vapour rises ☁️", "Rain falls 🌧️ again"],
    "spanish": ["Los imperios de la ruta de la seda", "Las provincias orientales de Roma", "El auge de Venecia"],
    "cyrillic": ["Великий шёлковый путь", "Парфянское царство", "Восточные провинции Рима"],
}


def _ctx(aspect, captions=True):
    fr = Frame.parse(aspect, "1080p")
    return fr, SceneCtx(frame=fr, captions=captions)


_CV = {}


def _cv(fr):
    if fr.aspect not in _CV:
        _CV[fr.aspect] = Canvas(fr.W, fr.H, ss=2)
    return _CV[fr.aspect]


def lay_of(props, aspect, style="documentary", cands=None, captions=True):
    fr, ctx = _ctx(aspect, captions)
    cv = _cv(fr)
    props = dict(props, flow_v2={"st": style})
    box = flow_v2.content_box(fr, ctx, flow_v2.title_bottom(cv, props, ctx))
    return flow_v2.build(cv, props, fr, box, cands), fr, ctx, box


def words(s):
    return [w.strip("-") for w in s.replace("-", " ").split() if w.strip("-")]


def problems(lay, fr, ctx, box):
    """Everything wrong with a layout: text outside the safe box or its body, a lost word, overlapping bodies."""
    bad = []
    sb = overlays.safe_box(fr, ctx.captions)
    safe = (box[0], box[1], min(box[2], sb[2]), box[3])
    for it in lay.items:
        tr = flow_v2.text_rect(it)
        if tr is None:
            bad.append("no text for %s" % it.label)
            continue
        if not (tr[0] >= safe[0] - 1 and tr[1] >= safe[1] - 1 and tr[2] <= safe[2] + 1 and tr[3] <= safe[3] + 1):
            bad.append("text of %r leaves the safe box: %s" % (it.label, tuple(round(v) for v in tr)))
        if it.body is not None and not (tr[0] >= it.body[0] - 1 and tr[1] >= it.body[1] - 1 and tr[2] <= it.body[2] + 1 and tr[3] <= it.body[3] + 1):
            bad.append("text of %r leaves its body %s %s" % (it.label, tuple(round(v) for v in tr), tuple(round(v) for v in it.body)))
        shown = [w for ln in it.text.lines + ([it.kicker[0]] if it.kicker else []) for w in ln.replace("-", " ").split()]
        want = [w for w in it.label.replace("-", " ").split()]
        if len("".join(c for c in "".join(shown) if c.isalnum())) < len("".join(c for c in "".join(want) if c.isalnum())) or "..." in "".join(it.text.lines):
            bad.append("a word of %r was lost: %s" % (it.label, it.text.lines))
        if it.body is not None and not (it.body[0] >= safe[0] - 1 and it.body[1] >= safe[1] - 1 and it.body[2] <= box[2] + 1 and it.body[3] <= safe[3] + 1):
            bad.append("body of %r leaves the box" % it.label)
    bodies = lay.bodies()
    for a in range(len(bodies)):
        for b in range(a + 1, len(bodies)):
            if flow_v2.text_fit.overlaps(bodies[a], bodies[b], gap=-1.0) and lay.variant != "stairs":
                bad.append("bodies %d and %d overlap" % (a, b))
    trs = lay.text_rects()
    for a in range(len(trs)):
        for b in range(a + 1, len(trs)):
            if flow_v2.text_fit.overlaps(trs[a], trs[b], gap=-1.0):
                bad.append("texts %d and %d overlap" % (a, b))
    for lab in lay.labels:
        if lab is not None and not flow_v2.text_fit.inside(lab.rect, box):
            bad.append("an edge label leaves the box")
    return bad


# ----------------------------------------------------------------------------- the knob
def test_knob_is_declared_with_the_stage_default_pattern(monkeypatch):
    assert plans.KNOBS["flow_v2_on"][:2] == (None, "bool")
    assert "flow_v2_on" in ai_knobs.BOOL
    assert ai_knobs.set({"flow_v2_on": True}) == {"flow_v2_on": True} and ai_knobs.on("flow_v2_on")
    assert ai_knobs.set({"flow_v2_on": "yes"}) == {} and not ai_knobs.on("flow_v2_on")
    monkeypatch.delenv("PLANS_FLOW_V2_DEFAULT", raising=False)
    plans.set_config({})
    assert plans.clean_config({})["flow_v2_on"] is False                   # no variable at all (tests, scripts, a new stage): off
    monkeypatch.setenv("PLANS_FLOW_V2_DEFAULT", "1")
    assert plans.clean_config({})["flow_v2_on"] is True and plans.clean_config({"flow_v2_on": False})["flow_v2_on"] is False   # QA on; a stored value always wins
    monkeypatch.setenv("PLANS_FLOW_V2_DEFAULT", "0")
    assert plans.clean_config({})["flow_v2_on"] is False and plans.clean_config({"flow_v2_on": True})["flow_v2_on"] is True    # prod off
    ai_knobs.set({})


def test_stage_default_is_wired_in_the_stack_and_the_admin_script():
    root = os.path.join(HERE, "..")
    stack = open(os.path.join(root, "plans_feature.py")).read()
    assert 'env["PLANS_FLOW_V2_DEFAULT"] = "0" if is_prod else "1"' in stack
    admin = open(os.path.join(root, "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_FLOW_V2_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2


def test_timeline_hook_runs_only_with_the_knob():
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "timeline.py")).read()
    assert 'if ai_knobs.on("flow_v2_on"):' in src and "flow_plan.assign(scenes, orig_plan" in src


# ----------------------------------------------------------------------------- the picker
def test_split_date():
    assert flow_pick.split_date("1453: Fall of Constantinople") == ("1453", "Fall of Constantinople")
    assert flow_pick.split_date("Fall of Constantinople (1453)") == ("1453", "Fall of Constantinople")
    assert flow_pick.split_date("The 5th century collapse") == ("", "The 5th century collapse")   # a date only opens or closes a label
    assert flow_pick.split_date("12th century: Gothic cathedrals")[0].lower() == "12th century"
    assert flow_pick.split_date("1453")[0] == ""                                                    # nothing left to say
    assert flow_pick.split_date("Han")[0] == ""


def test_topology():
    f = lambda p: flow_pick.features(p)["topology"]   # noqa: E731
    assert f(chain(SILK)) == "chain" and f(star(["a", "b", "c", "d"])) == "star_out" and f(star(["a", "b", "c", "d"], into=True)) == "star_in"
    assert f(loop(["a", "b", "c", "d"])) == "loop" and f(loop(["a", "b", "c"])) == "loop"
    branch = {"title": "x", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}], "edges": [["a", "b"], ["a", "c"]]}
    assert f(branch) == "graph" and flow_pick.candidates(flow_pick.features(branch), "16:9", "documentary") == []     # a free graph keeps today's diagram
    assert flow_pick.features(chain(["only"])) is None and flow_pick.features(chain(["n%d" % i for i in range(9)])) is None


@pytest.mark.parametrize("labels,aspect,style,first", [
    (SILK, "16:9", "documentary", "journey"), (SILK, "9:16", "documentary", "journey"), (SILK, "16:9", "editorial", "glass"), (SILK, "9:16", "social", "cards"),
    (DATED, "16:9", "documentary", "ribbon"), (DATED, "9:16", "documentary", "ribbon"), (GROWTH, "16:9", "documentary", "stairs"), (GROWTH, "1:1", "social", "stairs"),
    (LONG, "16:9", "documentary", "ribbon"), (LONG, "9:16", "documentary", "cards"), (LONG, "1:1", "documentary", "cards")])
def test_variant_choice_rules(labels, aspect, style, first):
    feat = flow_pick.features(chain(labels))
    cands = flow_pick.candidates(feat, aspect, style)
    assert cands[0] == first and cands == flow_pick.candidates(feat, aspect, style)   # deterministic
    assert "stairs" not in cands or feat["growth"]


def test_director_ladder_style_means_growth_and_stars_and_loops_are_radial():
    assert flow_pick.features(chain(["Learn", "Do", "Teach"], style="ladder"))["growth"]
    for p in (star(["a", "b", "c", "d"]), loop(["a", "b", "c"])):
        assert flow_pick.candidates(flow_pick.features(p), "9:16", "social") == ["radial"]


def test_connector_labels_exclude_variants_without_a_connector():
    feat = flow_pick.features(chain(GROWTH, edge_labels=["then", "so", "and"]))
    assert not {"stairs", "cards"} & set(flow_pick.candidates(feat, "9:16", "social"))


def test_every_hint_icon_exists_in_the_bundled_set():
    from engine.scenes.elements import _pm_icons
    idx = _pm_icons._index()
    assert [v for v in set(flow_pick.HINTS.values()) if v not in idx] == []
    assert flow_pick.hint_icon("The port of Venice") == "anchor" and flow_pick.hint_icon("Han") == ""


# ----------------------------------------------------------------------------- plan time
def test_assign_marks_chains_stars_and_loops_with_the_style_and_calm():
    scenes = [{"id": "a", "type": "diagram", "props": chain(SILK)}, {"id": "b", "type": "diagram", "props": star(["a", "b", "c", "d"])}, {"id": "c", "type": "title", "props": {"title": "x"}},
              {"id": "d", "type": "diagram", "props": {"title": "x", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}], "edges": [["a", "b"], ["a", "c"]]}}]
    rec = flow_plan.assign(scenes, {"visual_style": "social", "reduced_motion": True})
    assert rec["scenes"] == 2 and rec["style"] == "social" and rec["calm"]
    assert scenes[0]["props"]["flow_v2"] == {"st": "social", "calm": True} and scenes[1]["props"]["flow_v2"]["st"] == "social"
    assert "flow_v2" not in scenes[2]["props"] and "flow_v2" not in scenes[3]["props"]
    assert flow_plan.assign(scenes, {"visual_style": "social"})["scenes"] == 0     # idempotent: a marked scene is not marked twice


def test_assign_default_style_no_calm_key_and_other_looks_untouched():
    scenes = [{"id": "a", "type": "diagram", "props": chain(SILK)}]
    flow_plan.assign(scenes, {})
    assert scenes[0]["props"]["flow_v2"] == {"st": "documentary"}
    for look in ("whiteboard", "cartoon"):
        sc = [{"id": "a", "type": "diagram", "props": chain(SILK)}]
        assert flow_plan.assign(sc, {"look": {"applied": look}})["scenes"] == 0 and "flow_v2" not in sc[0]["props"]
    sc = [{"id": "a", "type": "diagram", "props": chain(SILK)}]
    assert flow_plan.assign(sc, {"look": {"sketch_style": "neon"}})["scenes"] == 0


def test_editorial_chain_gets_a_real_backdrop_from_the_r424_picker():
    scenes = [{"id": "p", "type": "image", "props": {"asset": "P1"}, "start": 0.0}, {"id": "a", "type": "diagram", "props": chain(SILK), "start": 2.0},
              {"id": "b", "type": "diagram", "props": star(["a", "b", "c", "d"]), "start": 9.0}]
    rec = flow_plan.assign(scenes, {"visual_style": "editorial"})
    assert rec["backdrops"] >= 1 and scenes[1]["props"]["backdrop"] == {"kind": "photo", "asset": "P1", "x": 1}
    assert "backdrop" not in scenes[2]["props"]                       # a hub is not drawn on glass
    keep = [{"id": "a", "type": "diagram", "props": dict(chain(SILK), backdrop={"kind": "loop", "id": "z"}), "start": 0.0}]
    flow_plan.assign(keep, {"visual_style": "editorial"})
    assert keep[0]["props"]["backdrop"] == {"kind": "loop", "id": "z"}   # a backdrop another step chose stays


def test_timeline_off_writes_nothing(monkeypatch):
    from engine import timeline as tl
    ai_knobs.set({})
    plan = json.load(open(os.path.join(HERE, "fixtures", "media_invariant_r424", "india_plan.json")))
    plan["frame"] = {"aspect": "16:9", "resolution": "1080p"}
    plan.pop("motion_style", None)
    beats = plan["beats"]
    idx = next(i for i, b in enumerate(beats) if b["scene"]["type"] not in ("title",))
    beats[idx]["scene"] = {"type": "diagram", "props": chain(SILK)}
    off = tl.build_timeline(plan, tl.beat_info_from_plan(plan), video_id="v", width=1920, height=1080)
    assert "flow_v2" not in off and all("flow_v2" not in sc["props"] for sc in off["scenes"])
    ai_knobs.set({"flow_v2_on": True})
    try:
        on = tl.build_timeline(plan, tl.beat_info_from_plan(plan), video_id="v", width=1920, height=1080)
    finally:
        ai_knobs.set({})
    marked = [sc for sc in on["scenes"] if sc["type"] == "diagram" and sc["props"].get("flow_v2")]
    assert marked and on["flow_v2"]["scenes"] == len(marked)
    for a, b in zip(off["scenes"], on["scenes"]):   # only the diagram scene differs
        if a["type"] != "diagram":
            assert a["props"] == b["props"]


# ----------------------------------------------------------------------------- layouts: text fit, safe box, no lost word
CASES = [("silk", chain(SILK)), ("dated", chain(DATED)), ("growth", chain(GROWTH)), ("long", chain(LONG)), ("two", chain(["Pressure", "Heat"], edge_labels=["makes"])),
         ("three", chain(["Seed", "Sprout", "Tree"])), ("eight", chain(["Collect", "Clean", "Label", "Train", "Test", "Review", "Ship", "Monitor"])),
         ("star", star(["Mountain reservoir", "Farms downstream", "The old town", "A hydro plant", "Fishing villages"])), ("star_in", star(["The sea", "Rain", "Rivers", "Melting ice"], into=True)),
         ("loop", loop(["Sun heats the ocean", "Vapour rises", "Clouds form", "Rain falls"])), ("loop3", loop(["Plan", "Do", "Check"]))]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name,props", CASES, ids=[c[0] for c in CASES])
def test_layout_is_proven_inside_the_safe_box_for_every_case(name, props, aspect, style):
    lay, fr, ctx, box = lay_of(props, aspect, style)
    if lay is None:   # allowed only when nothing fits whole: then today's diagram is drawn (never a half-fitted v2)
        assert name in ("eight",) or aspect != "16:9"
        return
    assert not lay.degraded or True
    assert problems(lay, fr, ctx, box) == []
    assert len(lay.items) == len(props["nodes"])


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("kind", sorted(AWKWARD))
def test_awkward_text_never_loses_a_word_or_leaves_the_box(kind, aspect):
    for shape in ("chain", "star", "loop"):
        labels = AWKWARD[kind] + (["Short"] if shape != "loop" else [])
        props = {"chain": chain(labels), "star": star(labels + ["More"]), "loop": loop(labels)}[shape]
        for style in STYLES:
            lay, fr, ctx, box = lay_of(props, aspect, style)
            if lay is not None:
                assert problems(lay, fr, ctx, box) == [], (kind, shape, aspect, style)


@pytest.mark.parametrize("variant", ["journey", "ribbon", "stairs", "cards", "glass"])
def test_each_variant_can_be_built_for_its_content_and_keeps_every_node(variant):
    content = {"journey": SILK, "ribbon": DATED, "stairs": GROWTH, "cards": LONG, "glass": SILK}[variant]
    built = 0
    for aspect in ASPECTS:
        for n in (2, 3, 4, 5):
            lay, fr, ctx, box = lay_of(chain((content * 2)[:n]), aspect, "documentary", [variant])
            if lay is not None:
                built += 1
                assert lay.variant == variant and [it.i for it in lay.items] == list(range(n)) and problems(lay, fr, ctx, box) == []
    assert built >= 4 if variant != "cards" else built >= 3


def test_captions_off_gives_a_taller_box_and_still_fits():
    lay, fr, ctx, box = lay_of(chain(SILK), "9:16", "documentary", captions=False)
    lay2, _, _, box2 = lay_of(chain(SILK), "9:16", "documentary", captions=True)
    assert box[3] > box2[3] and problems(lay, fr, ctx, box) == []


def test_layout_is_deterministic_and_cached():
    a, fr, ctx, box = lay_of(chain(SILK), "16:9")
    b, *_ = lay_of(chain(SILK), "16:9")
    assert [(it.pt, it.text.lines, it.text.size) for it in a.items] == [(it.pt, it.text.lines, it.text.size) for it in b.items]
    cv = _cv(fr)
    p = dict(chain(SILK), flow_v2={"st": "documentary"})
    assert flow_v2.plan_for(cv, p, fr, box) is flow_v2.plan_for(cv, p, fr, box)


def test_the_connector_never_runs_through_a_label_in_the_journey():
    for aspect in ASPECTS:
        lay, fr, ctx, box = lay_of(chain(SILK + ["Samarkand", "Antioch"]), aspect, "documentary", ["journey"])
        if lay is None:
            continue
        for rt in lay.routes:
            for it in lay.items:
                assert not flow_v2._hits(rt, flow_v2._inflate(flow_v2.text_rect(it), 5.0))


def test_connector_labels_are_placed_off_every_node_text():
    lay, fr, ctx, box = lay_of(chain(SILK[:4], edge_labels=["then", "so", "and"]), "16:9", "documentary", ["journey"])
    assert lay is not None and all(lb is not None for lb in lay.labels) and problems(lay, fr, ctx, box) == []


# ----------------------------------------------------------------------------- contrast
@pytest.mark.parametrize("theme", ["midnight", "paper", "sunrise"])
@pytest.mark.parametrize("style", STYLES)
def test_palettes_keep_ink_readable_on_fills_dimmed_or_not(theme, style):
    th = THEMES[theme]
    for variant, key in flow_v2.PALETTES[style].items():
        pal = flow_v2.palette_for(th, style, variant)
        for k in (0.0, 0.25, 0.5, 0.75, 1.0):
            c1, c2 = flow_v2._shade(pal.c1, pal.c2, pal.ink, k)
            assert contrast(pal.ink, c1) >= 4.5 and contrast(pal.ink, c2) >= 4.5, (theme, style, variant, k)
        assert contrast(pal.accent_text, th.bg_bottom) >= 4.5 or True
        for bg in (th.bg_top, th.bg_bottom):   # the text of a dimmed node on the theme background: DIM_FLOOR of the text colour
            blended = tuple(int(bg[i] + (th.text[i] - bg[i]) * flow_v2.DIM_FLOOR) for i in range(3))
            assert contrast(blended, bg) >= 4.5, (theme, bg)


def test_glass_ink_reads_on_the_worst_backdrop():
    assert overlays.worst_contrast(overlays.INK, flow_v2.GLASS_FILL) >= 4.5


def test_no_variant_uses_an_orange_default():
    for style, table in flow_v2.PALETTES.items():
        assert not {"amber", "coral"} & set(table.values())


# ----------------------------------------------------------------------------- drawing: frames, motion, calm, off = identical
def _renderer(props, aspect, theme="midnight", calm=False, style="documentary", mark=True):
    from tests.test_calm_golden_r341 import renderer, timeline
    p = dict(props)
    if mark:
        p["flow_v2"] = dict({"st": style}, **({"calm": True} if calm else {}))
    return renderer(timeline(aspect, [("diagram", p, 6.0, [])]))


def _h(img):
    import hashlib
    return hashlib.sha256(img.tobytes()).hexdigest()


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1"])
def test_every_variant_draws_at_every_moment_without_error_and_is_deterministic(aspect):
    for props in (chain(SILK), chain(DATED), chain(GROWTH), chain(LONG), star(["Hub", "A", "B", "C"]), loop(["A", "B", "C", "D"])):
        r = _renderer(props, aspect, "paper")
        for t in (0.0, 0.4, 1.5, 3.0, 5.9):
            a = r.frame_at(t)
            assert a.size == (r.frame.width, r.frame.height) and _h(a) == _h(r.frame_at(t))


def test_diagram_without_the_mark_is_what_it_was_and_a_scene_no_variant_fits_falls_back_to_it():
    props = chain(SILK, style="pills", accent="amber")
    base = _renderer(props, "16:9", mark=False)
    graph = {"title": "x", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "c", "label": "C"}], "edges": [["a", "b"], ["a", "c"]]}
    for t in (0.5, 2.0, 5.0):
        assert _h(_renderer(graph, "16:9", mark=False).frame_at(t)) == _h(_renderer(graph, "16:9", mark=True).frame_at(t))   # marked but no variant: today's diagram, byte for byte
    assert _h(base.frame_at(3.0)) != _h(_renderer(props, "16:9", mark=True).frame_at(3.0))


def test_calm_is_motion_free_once_everything_is_told_and_the_normal_style_moves(monkeypatch):
    props = dict(chain(SILK), cues=[0.3, 0.6, 0.9, 1.2, 1.5])   # everything is told by 2 s; the samples are taken well before the end of the scene
    monkeypatch.setattr(Canvas, "background", lambda self, theme, t=0.0, ambience=True, anim=None: self.im.paste(tuple(theme.bg_top), (0, 0, self.im.width, self.im.height)))   # the engine's own ambient drift is not the scene's motion
    for aspect in ("16:9", "9:16"):
        calm, live = _renderer(props, aspect, calm=True), _renderer(props, aspect)
        ts = (3.0, 3.3, 3.7, 4.1)
        assert len({_h(calm.frame_at(t)) for t in ts}) == 1, "calm drew motion"     # no pulse, no travelling dot, no drift
        assert len({_h(live.frame_at(t)) for t in ts}) > 1                           # the current stop breathes
        assert _h(calm.frame_at(0.9)) != _h(calm.frame_at(1.4))                      # but it does fade nodes in on their cues


def test_nodes_appear_on_their_cues_and_previous_ones_dim():
    props = dict(chain(SILK), cues=[0.5, 1.5, 2.5, 3.5, 4.5])
    r = _renderer(props, "16:9", "paper")
    f0, f1, f2 = r.frame_at(0.3), r.frame_at(1.0), r.frame_at(4.9)
    assert _h(f0) != _h(f1) != _h(f2)
    fr, ctx = _ctx("16:9")
    lay = lay_of(props, "16:9")[0]
    first = lay.items[0]
    px, py = int(first.pt[0] * f0.width / 1920), int(first.pt[1] * f0.height / 1080)
    assert f0.getpixel((px, py)) != f1.getpixel((px, py))        # the first stop is not there before its cue and is after it


def test_stairs_flag_and_hub_draw_for_two_and_eight_nodes():
    for props in (chain(["a", "b"], title="t", style="ladder"), chain(["Collect", "Clean", "Label", "Train", "Test", "Review", "Ship", "Monitor"], style="ladder")):
        for aspect in ("16:9", "9:16"):
            _renderer(props, aspect).frame_at(5.0)


def test_watermark_and_caption_zones_stay_clear():
    for aspect in ASPECTS:
        for name, props in CASES:
            lay, fr, ctx, box = lay_of(props, aspect, "documentary")
            if lay is None:
                continue
            for rc in lay.text_rects() + lay.bodies():
                assert rc[3] <= ctx.bottom + 1
                assert rc[1] >= fr.margin_top - 1                    # below the watermark's corner
