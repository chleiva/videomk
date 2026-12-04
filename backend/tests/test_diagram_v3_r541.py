"""R541 (docs/DIAGRAM_V3_R541.md): diagram v3. Offline, deterministic, USD 0: no model, no network. The calm pins (R341, R424, R431 ...) prove the knob-off look is byte-identical; these tests prove the knob-on
behaviour: the planner refusal, the mark and the backdrops, the renderer on every shape (nothing cut, nothing outside the frame's free box, the hero lit first), the picture treatment's legibility, the prompt."""
import os
import sys

import numpy as np
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs, plans  # noqa: E402
from engine import diagram_v3_plan as D  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from tests.test_calm_golden_r341 import photo  # noqa: E402


def N(*ids):
    return [{"id": i[0], "label": i[1], **({"icon": i[2]} if len(i) > 2 else {})} for i in ids]


HUB = {"title": "A rare joint warning", "nodes": N(("a", "Amazon"), ("b", "Apple"), ("c", "Google"), ("d", "Microsoft"), ("e", "OpenAI"), ("f", "Anthropic"), ("h", "AI threatens encryption", "lock")),
       "edges": [[x, "h"] for x in "abcdef"], "cues": [1.0, 1.6, 2.2, 2.8, 3.4, 4.0, 0.3]}
CHAIN = {"title": "Why the land road faded", "nodes": N(("a", "Sea routes get cheaper", "ship"), ("b", "Caravans lose trade", "package"), ("c", "Oasis cities shrink", "house"), ("d", "The land road fades", "route")),
         "edges": [["a", "b", "so"], ["b", "c", "so"], ["c", "d", "so"]], "cues": [0.4, 1.6, 2.8, 4.0]}
RING = {"title": "The water cycle", "nodes": N(("a", "Sun heats the sea", "sun"), ("b", "Vapour rises"), ("c", "Clouds form", "cloud"), ("d", "Rain falls", "cloud-rain")),
        "edges": [["a", "b"], ["b", "c"], ["c", "d"], ["d", "a"]], "cues": [0.4, 1.6, 2.8, 4.0]}
TREE = {"title": "Two paths", "nodes": N(("r", "Apollo 11 reaches the Moon"), ("a", "Columbia stays in orbit"), ("b", "Eagle goes down"), ("c", "Circles every two hours"), ("d", "Lands on the Moon")),
        "edges": [["r", "a", "stays"], ["r", "b", "lands"], ["a", "c"], ["b", "d"]], "cues": [0.3, 1.2, 2.2, 3.2, 4.2]}
VERSUS = {"a": {"name": "Metro"}, "b": {"name": "Bike"}, "rows": [{"label": "Across town", "a": "25 min", "b": "30 min"}, {"label": "One trip", "a": "EUR 2.15", "b": "free with your own"}],
          "verdict": "The bike wins a short trip", "cues": [0.5, 1.6, 2.7]}
LIST = {"heading": "What moved along it", "items": ["Silk from China", "Spices and glass", "Ideas and religions"], "style": "rail", "cues": [0.4, 1.4, 2.4]}
ICONS = {"title": "Three things", "items": [{"icon": "shirt", "label": "Silk"}, {"icon": "gem", "label": "Spices"}, {"icon": "book-open", "label": "Ideas"}], "cues": [0.4, 1.4, 2.4]}
SCENES = [("diagram", HUB), ("diagram", CHAIN), ("diagram", RING), ("diagram", TREE), ("versus", VERSUS), ("bullets", LIST), ("icons", ICONS)]


def render(typ, props, aspect, t, mark=True, bd=None):
    fr = Frame.parse(aspect, "720p")
    p = {**props, **({"diagram_v3": {"fam": "glass"}} if mark else {}), **({"backdrop": bd} if bd else {})}
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "720p"}, "theme": "midnight", "duration": 6.0, "captions": False,
          "scenes": [{"id": "s0", "type": typ, "start": 0.0, "duration": 6.0, "props": p, "words": [], "cues": [], "transition": "none"}], "mood": "calm"}
    r = Renderer(tl, image_loader=lambda k: photo(0))
    return r.frame_at(t)


# ----------------------------------------------------------------------------- the knob
def test_knob_is_declared_with_the_stage_default_pattern(monkeypatch):
    assert plans.KNOBS["diagram_v3_on"][:2] == (None, "bool") and "diagram_v3_on" in ai_knobs.BOOL
    monkeypatch.delenv("PLANS_DIAGRAM_V3_ON_DEFAULT", raising=False)
    assert plans.clean_config({})["diagram_v3_on"] is False
    monkeypatch.setenv("PLANS_DIAGRAM_V3_ON_DEFAULT", "1")
    assert plans.clean_config({})["diagram_v3_on"] is True and plans.clean_config({"diagram_v3_on": False})["diagram_v3_on"] is False   # QA on, a stored value wins
    monkeypatch.setenv("PLANS_DIAGRAM_V3_ON_DEFAULT", "0")
    assert plans.clean_config({})["diagram_v3_on"] is False and plans.clean_config({"diagram_v3_on": True})["diagram_v3_on"] is True      # prod off


def test_stage_default_is_wired_in_the_stack_the_admin_script_and_the_parity_table():
    root = os.path.join(HERE, "..")
    assert 'PLANS_DIAGRAM_V3_ON_DEFAULT"] = "0" if is_prod else "1"' in open(os.path.join(root, "plans_feature.py")).read()
    assert 'PLANS_DIAGRAM_V3_ON_DEFAULT"] = "0" if a.stage == "prod" else "1"' in open(os.path.join(root, "scripts", "plans_admin.py")).read()
    assert "knob:diagram_v3_on" in open(os.path.join(root, "env_parity.json")).read()
    assert "knob:diagram_v3_on" in open(os.path.join(root, "..", "docs", "ENV_PARITY.md")).read()


# ----------------------------------------------------------------------------- the planner: a diagram must earn its arrow
def sc(typ, props, i=1, dur=6.0):
    return {"id": "s%d" % i, "type": typ, "start": 0.0, "duration": dur, "props": dict(props), "words": [], "cues": [], "transition": "fade"}


def test_refusal_reasons():
    assert D.refusal(CHAIN) is None and D.refusal(RING) is None and D.refusal(HUB) is None and D.refusal(TREE) is None
    assert D.refusal({"nodes": HUB["nodes"], "edges": []}) == "list"
    assert D.refusal({"title": "Apollo 11 spacecraft", "nodes": N(("a", "Command module"), ("b", "Service module"), ("c", "Lunar module")), "edges": [["a", "b"], ["b", "c"]]}) == "stack"
    assert D.refusal({"nodes": N(("a", "1453: Fall of Constantinople"), ("b", "1492: Columbus sails"), ("c", "1517: Reformation")), "edges": [["a", "b"], ["b", "c"]]}) == "dates"
    assert D.refusal({"nodes": N(("a", "Fast"), ("b", "Cheap")), "edges": [["a", "b"]]}) == "pair"


def plan_of():
    return {"look": {"applied": "real"}, "mood": "calm"}


def test_a_list_becomes_icons_or_bullets_dates_a_timeline_and_the_scene_is_marked():
    scenes = [sc("diagram", {"title": "What it carried", "nodes": N(("a", "Silk", "shirt"), ("b", "Spices", "gem"), ("c", "Ideas", "book-open")), "edges": [], "cues": [0.5, 1.5, 2.5]}, 1),
              sc("diagram", {"title": "Why it matters", "nodes": N(("a", "Fast growth and a lot of other things"), ("b", "Cheap"), ("c", "Reliable")), "edges": [], "cues": [0.5, 1.5, 2.5]}, 2),
              sc("diagram", {"title": "Dates", "nodes": N(("a", "1453: Fall of Constantinople"), ("b", "1492: Columbus sails"), ("c", "1517: Reformation")), "edges": [["a", "b"], ["b", "c"]], "cues": [0.5, 1.5, 2.5]}, 3),
              sc("diagram", CHAIN, 4)]
    rec = D.assign(scenes, plan_of())
    assert [s["type"] for s in scenes] == ["icons", "bullets", "timeline", "diagram"]
    assert [c["why"] for c in rec["converted"]] == ["list", "list", "dates"]
    assert scenes[0]["props"]["items"][0] == {"icon": "shirt", "label": "Silk"} and scenes[2]["props"]["events"][0] == {"date": "1453", "label": "Fall of Constantinople"}
    assert scenes[1]["props"]["items"] == ["Fast growth and a lot of other things", "Cheap", "Reliable"] and scenes[1]["props"]["heading"] == "Why it matters"
    assert scenes[3]["props"]["diagram_v3"] and scenes[0]["props"]["diagram_v3"] and "diagram_v3" not in scenes[2]["props"]   # a timeline is not drawn by v3
    assert all(s["props"]["backdrop"]["kind"] in ("photo", "clip", "loop", "gradient") for s in scenes if s["props"].get("diagram_v3"))   # never plain, never left on "auto"


def test_diagrams_are_capped_by_length_and_never_adjacent_the_strongest_stay():
    """R544 replaced R541's 'two in a video under 3 minutes': one per 45 seconds, never two in a row (common/diagram_caps.py)."""
    scenes = [sc("diagram", CHAIN, 1), sc("diagram", RING, 2), sc("diagram", TREE, 3), sc("diagram", HUB, 4)]   # 24 s: one diagram
    D.assign(scenes, plan_of())
    assert [s["type"] for s in scenes].count("diagram") == 1
    long = [sc("diagram", CHAIN, i, 60.0) for i in range(1, 5)]   # 4 minutes: four allowed, but never two in a row: two stay
    D.assign(long, plan_of())
    kept = [i for i, s in enumerate(long) if s["type"] == "diagram"]
    assert len(kept) == 2 and kept[1] - kept[0] > 1
    spaced = [sc("diagram", CHAIN, 1, 60.0), sc("bullets", LIST, 2, 60.0), sc("diagram", RING, 3, 60.0), sc("bullets", LIST, 4, 60.0), sc("diagram", TREE, 5, 60.0)]
    D.assign(spaced, plan_of())
    assert [s["type"] for s in spaced] == ["diagram", "bullets", "diagram", "bullets", "diagram"]


def test_hub_and_versus_never_get_a_picture_and_other_scenes_get_the_photo2_treatment():
    scenes = [sc("image", {"asset": "A1", "alt": "x"}, 1), sc("bullets", LIST, 2), sc("image", {"asset": "A2", "alt": "x"}, 3), sc("diagram", HUB, 4), sc("versus", VERSUS, 5), sc("image", {"asset": "A3", "alt": "x"}, 6)]
    scenes[1]["props"]["backdrop"] = {"kind": "photo", "asset": "A1", "x": 1}   # one the R424 picker gave it
    D.assign(scenes, plan_of())
    assert scenes[3]["props"]["backdrop"]["kind"] == "gradient" and scenes[4]["props"]["backdrop"]["kind"] == "gradient"
    assert scenes[1]["props"]["backdrop"]["tr"] == "photo2"
    assert D.assign([sc("title", {"title": "x"})], plan_of())["scenes"] == 0


def test_the_glass_panel_of_a_list_is_dropped_when_v3_draws_its_own_cards():
    s = sc("bullets", {**LIST, "overlay": {"style": "documentary", "panel": True}})
    D.assign([s], plan_of())
    assert s["props"]["overlay"] == {"style": "documentary"} and s["props"]["diagram_v3"]


def test_not_the_real_look_and_recordings_are_left_alone():
    s = [sc("diagram", {"nodes": HUB["nodes"], "edges": []})]
    assert D.assign(s, {"look": {"applied": "whiteboard"}})["scenes"] == 0 and s[0]["type"] == "diagram" and "diagram_v3" not in s[0]["props"]


# ----------------------------------------------------------------------------- the renderer
@pytest.mark.parametrize("aspect", ["16:9", "4:5", "1:1", "9:16"])
def test_every_layout_draws_on_every_shape_and_differs_from_the_legacy_drawing(aspect):
    for typ, props in SCENES:
        v3, old = render(typ, props, aspect, 5.0), render(typ, props, aspect, 5.0, mark=False)
        assert v3.size == old.size and np.abs(np.asarray(v3, np.int16) - np.asarray(old, np.int16)).sum() > 0, (typ, aspect)


def test_the_renderer_returns_false_for_what_does_not_fit_so_the_old_drawing_is_used():
    from engine.scenes import diagram_v3 as V
    from engine.canvas import Canvas
    from engine.scenes.base import SceneCtx
    from engine.theme import get_theme

    cv = Canvas(1920, 1080, 1)
    ctx = SceneCtx(frame=Frame.parse("16:9", "720p"))
    stack = {"title": "Anatomy", "nodes": N(("a", "Command module"), ("b", "Service module"), ("c", "Lunar module")), "edges": [["a", "b"], ["b", "c"]]}
    assert V.draw_diagram(cv, stack, 3.0, 6.0, get_theme("midnight"), ctx) is False
    nine = {"nodes": N(*[(str(i), "Step %d" % i) for i in range(9)]), "edges": [[str(i), str(i + 1)] for i in range(8)]}
    assert V.draw_diagram(cv, nine, 3.0, 6.0, get_theme("midnight"), ctx) is False


def test_fit_never_cuts_a_word():
    from engine.scenes import diagram_v3 as V
    from engine.canvas import Canvas

    cv = Canvas(1920, 1080, 1)
    got = V._fit(cv, "Extraordinarily long hyphenless words", "bold", 50, 520, 3, 26)
    assert got is not None and " ".join(got[1]).split() == "Extraordinarily long hyphenless words".split()
    assert V._fit(cv, "Supercalifragilisticexpialidocious", "bold", 50, 160, 2, 26) is None   # cannot fit whole: the scene falls back, the word is never cut


def test_hero_comes_first_and_the_track_follows_the_narration():
    early = np.asarray(render("diagram", HUB, "16:9", 0.5), np.int16)    # only the claim (hero) has been said
    late = np.asarray(render("diagram", HUB, "16:9", 5.0), np.int16)
    assert np.abs(early - late).sum() > 0
    h, w = early.shape[:2]
    left_early, left_late = early[:, : w // 3], late[:, : w // 3]
    assert np.abs(left_early - left_late).mean() > 1.0   # the member cards appear as they are said
    chain_mid = np.asarray(render("diagram", CHAIN, "16:9", 2.0), np.int16)
    chain_end = np.asarray(render("diagram", CHAIN, "16:9", 5.0), np.int16)
    assert np.abs(chain_mid - chain_end).sum() > 0


# ----------------------------------------------------------------------------- the picture treatment
def test_photo2_is_recognisable_and_stays_dark_enough_for_white_text():
    white = Image.new("RGB", (1600, 900), (255, 255, 255))
    for i in range(0, 1600, 60):   # a picture with real structure (stripes)
        white.paste((20, 20, 20), (i, 0, i + 30, 900))
    from engine import backdrop
    from engine.canvas import Canvas

    class Ctx:
        def resolve_image(self, k):
            return white

    def paint(tr):
        cv = Canvas(1920, 1080, 1)
        backdrop.paint(cv, {"kind": "photo", "asset": "X", "x": 1, **({"tr": tr} if tr else {})}, __import__("engine.theme", fromlist=["x"]).get_theme("midnight"), 1.0, Ctx(), 6.0)
        return np.asarray(cv.to_rgb().convert("L"), np.float32)
    old, new = paint(None), paint("photo2")
    edge = lambda a: np.abs(a[:, 18:] - a[:, :-18]).mean()   # noqa: E731
    assert edge(new) > edge(old) * 1.3        # more of the picture shows (lighter blur) ...
    mid = new[300:800]
    assert mid.max() <= 0.55 * 255 * 0.8 * (1 - 0.47 * 0.55) + 6   # ... and the brightest pixel behind the content leaves white text 6:1 or better
    backdrop.release()


# ----------------------------------------------------------------------------- the prompt
def test_the_menu_asks_for_a_true_arrow_only_with_the_knob():
    from engine.v3.prompts import menu

    import dataclasses
    from engine.v3.prompts.case import Case
    case = Case() if all(f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING for f in dataclasses.fields(Case)) else None
    if case is None:
        pytest.skip("Case needs arguments")
    ai_knobs.set({})
    assert "prefer a diagram, chart or timeline to bullets" in menu.scene_menu(case)
    ai_knobs.set({"diagram_v3_on": True})
    text = menu.scene_menu(case)
    assert "prefer a diagram" not in text and "an arrow is true" in text and "never a list, places, dates, people" in text
    ai_knobs.set({})
