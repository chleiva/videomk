"""R426 (docs/STYLE_ROW_R426.md): the Style row (`visual_style`: auto | editorial | documentary | social) and the overlay vocabulary (glass panel, lower third, kicker, chapter header, title layouts).
Deterministic: no model, no AWS spend (moto where a handler runs), no network, local rendering of invented pictures. USD 0.
Pinned: the typed field and its price binding, the knob and its stage default, what `auto` means, the planner line (and an unchanged prompt with the knob off), which overlay goes on which scene for each style,
text fit and contrast proven for every style, aspect, caption setting and awkward text, reduced motion, the timeline with the style off is byte for byte what it was, and a render only ADDS the overlay."""
import copy
import json
import os
import random

import pytest
from PIL import Image

from common import ai_knobs, plans, style_choice
from engine import overlays, style_plan, timeline as timeline_mod, visual_style as vs
from engine.backdrop import contrast, luminance
from engine.canvas import Canvas
from engine.frame import Frame
from engine.renderer import Renderer, release_caches
from engine.theme import THEMES
from tests.test_calm_golden_r341 import WORDS, renderer as tl_renderer, timeline as tl_of
from tests.test_engine_e2e import env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424", "india_plan.json")
ASPECTS = ("16:9", "9:16", "1:1", "4:5")
STYLES = vs.STYLES


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    release_caches()
    yield
    ai_knobs.set({})
    release_caches()


def india():
    return json.load(open(FIX))


def india_tl(style=None, *, knobs=True, mutate=None, aspect="9:16"):
    plan = india()
    if mutate:
        mutate(plan)
    if style:
        plan["visual_style"] = style
    ai_knobs.set({"media_invariant_on": True, "text_backdrops_on": True} if knobs else {})
    w, h = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}[aspect]
    return timeline_mod.build_timeline(plan, timeline_mod.beat_info_from_plan(plan), video_id="v", width=w, height=h)


def overlays_of(tl):
    return {i: s["props"]["overlay"] for i, s in enumerate(tl["scenes"]) if s["props"].get("overlay")}


# ----------------------------------------------------------------------------- the typed field
def test_parse_auto_and_absent_store_nothing_and_a_named_style_is_stored():
    assert style_choice.parse({}) == {} and style_choice.parse({"visual_style": None}) == {} and style_choice.parse({"visual_style": "auto"}) == {}
    for s in STYLES:
        assert style_choice.parse({"visual_style": s}) == {"visual_style": s}


@pytest.mark.parametrize("bad", ["Editorial", "calm", "", True, 3, ["social"], {"a": 1}])
def test_parse_rejects_anything_else_with_the_allowed_values(bad):
    with pytest.raises(style_choice.Invalid, match="auto, editorial, documentary, social"):
        style_choice.parse({"visual_style": bad})


def test_reduced_motion_is_passed_on_and_must_be_a_boolean():
    assert style_choice.parse({"reduced_motion": True}) == {"reduced_motion": True}
    assert style_choice.parse({"reduced_motion": False}) == {}
    assert style_choice.parse({"visual_style": "social", "reduced_motion": True}) == {"visual_style": "social", "reduced_motion": True}
    with pytest.raises(style_choice.Invalid):
        style_choice.parse({"reduced_motion": "yes"})


def test_price_key_binds_a_named_style_only_and_the_price_is_unchanged():
    assert style_choice.price_key({}) == "" and style_choice.price_key({"visual_style": "auto"}) == ""
    assert {style_choice.price_key({"visual_style": s}) for s in STYLES} == {"vstyle=editorial", "vstyle=documentary", "vstyle=social"}
    for rel in ("../lambdas/sf_launcher.py", "../lambdas/quote_api.py"):   # the quote and Create both put it into the token
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)).read()
        assert "style_choice.price_key(options)" in src
    from common import pricing
    assert not hasattr(pricing, "visual_style")   # no credit term: the style is price-neutral


def test_launcher_validate_options_accepts_the_field_with_the_knob_on_or_off(monkeypatch):
    import sf_launcher as sl
    for on in (True, False):
        monkeypatch.setattr(plans, "_override", {"visual_style_on": on}, raising=False)
        got = sl.validate_options({"prompt": "x", "visual_style": "documentary", "reduced_motion": True})
        assert got["visual_style"] == "documentary" and got["reduced_motion"] is True   # a client that sent it before the knob went off keeps working
        assert "visual_style" not in sl.validate_options({"prompt": "x"}) and "reduced_motion" not in sl.validate_options({"prompt": "x"})
    with pytest.raises(sl.BadRequest, match="visual_style"):
        sl.validate_options({"prompt": "x", "visual_style": "neon"})


def test_the_knob_defaults_and_the_stage_default(monkeypatch):
    assert plans.KNOBS["visual_style_on"][0] is None
    monkeypatch.delenv("PLANS_VISUAL_STYLE_DEFAULT", raising=False)
    assert plans.clean_config({})["visual_style_on"] is False   # no variable at all: off (production, scripts, tests)
    monkeypatch.setenv("PLANS_VISUAL_STYLE_DEFAULT", "1")
    assert plans.clean_config({})["visual_style_on"] is True and plans.clean_config({"visual_style_on": False})["visual_style_on"] is False   # a stored value wins
    here = os.path.dirname(os.path.abspath(__file__))
    feat = open(os.path.join(here, "..", "plans_feature.py")).read()
    assert '"PLANS_VISUAL_STYLE_DEFAULT": "0" if is_prod else "1"' in feat   # QA on, production off
    assert ai_knobs.from_config({"visual_style_on": True}) == {"visual_style_on": True} and ai_knobs.from_config({"visual_style_on": False}) == {}


def test_capabilities_follow_the_knob_and_are_localised(monkeypatch):
    off = style_choice.capabilities("en", {"visual_style_on": False})["visual_style"]
    on = style_choice.capabilities("es", {"visual_style_on": True})["visual_style"]
    assert off["available"] is False and on["available"] is True and on["param"] == "visual_style" and on["default"] == "auto"
    assert [o["id"] for o in on["options"]] == ["auto", "editorial", "documentary", "social"] and on["title"] == "Estilo"
    assert all(o["label"] and o["note"] for o in on["options"]) and off["title"] == "Style"


def test_the_capabilities_endpoint_carries_the_row(monkeypatch):
    import capabilities_api
    from tests.test_create_options import cap_event
    monkeypatch.setattr(plans, "_override", {"visual_style_on": True}, raising=False)
    body = json.loads(capabilities_api.handler(cap_event(), None)["body"])
    assert body["visual_style"]["available"] is True and body["visual_style"]["options"][0]["id"] == "auto"


# ----------------------------------------------------------------------------- what `auto` means
def test_auto_is_social_only_for_a_9x16_short_form_video():
    assert vs.auto_style("9:16", "tiktok", 0.5) == "social" and vs.auto_style("9:16", "shorts", 0.75) == "social" and vs.auto_style("9:16", "reels", 0.5) == "social"
    assert vs.auto_style("9:16", "other", 0.5) == "social"                                        # a 30 s video of any platform
    assert vs.auto_style("9:16", "reels", 2.0) == "social"                                        # a short-video platform, even for two minutes
    assert vs.auto_style("9:16", "youtube", 3.0) != "social" and vs.auto_style("9:16", None, 3.0) != "social"   # a long vertical video is not social
    for aspect in ("16:9", "1:1", "4:5"):
        for platform in ("tiktok", "shorts", "reels", "youtube", None):
            assert vs.auto_style(aspect, platform, 0.5) != "social"                              # never for another shape


def test_auto_by_platform_and_content_type():
    assert vs.auto_style("16:9", "linkedin", 3.0) == "editorial" and vs.auto_style("16:9", "x", 1.0) == "editorial"
    assert vs.auto_style("16:9", "youtube", 3.0, ["finance-business"]) == "editorial" and vs.auto_style("16:9", "youtube", 3.0, ["news-explainer", "x"]) == "editorial"
    assert vs.auto_style("16:9", "youtube", 3.0, ["travel-places"]) == "documentary" and vs.auto_style("16:9", "youtube", 3.0) == "documentary"
    assert vs.auto_style("16:9", "youtube", 3.0, ["funny-light"]) == "documentary"


def test_a_named_style_is_never_changed_by_auto():
    rnd = random.Random(7)
    for _ in range(300):
        explicit = rnd.choice(STYLES)
        got = vs.resolve(explicit, aspect=rnd.choice(ASPECTS), platform=rnd.choice(["tiktok", "linkedin", "youtube", None]), minutes=rnd.choice([0.25, 0.5, 3.0]), skills=rnd.choice([[], ["news-explainer"]]))
        assert got == explicit
    assert vs.resolve("auto", aspect="9:16", minutes=0.5) == "social" and vs.resolve(None, aspect="16:9", minutes=3) == "documentary"


def test_for_request_needs_the_knob_and_the_real_look():
    o = {"aspect": "9:16", "platform": "tiktok", "visual_style": "documentary"}
    assert vs.for_request(o, 0.5) == ""                                     # no knob in the request's `ai`: today's look
    ai_knobs.set({"visual_style_on": True})
    assert vs.for_request(o, 0.5) == "documentary" and vs.for_request({**o, "visual_style": None}, 0.5) == "social"
    assert vs.for_request({**o, "style": "cartoon"}, 0.5) == "" and vs.for_request({**o, "style": "whiteboard"}, 0.5) == ""
    assert vs.for_request({**o, "style": "real"}, 0.5) == "documentary"


# ----------------------------------------------------------------------------- the planner line
def _prompt(options, case=None):
    from engine.v3.prompts import assemble
    from engine.v3.prompts.case import Case
    return assemble.beat_sheet_prompt("The history of tea", "notes", 3.0, case or Case(), options=options, skill_ids=[])


def test_the_planner_prompt_is_unchanged_with_the_knob_off_and_carries_one_line_with_it_on():
    from engine.v3.prompts.case import Case
    base = _prompt({"visual_style": "documentary"})
    assert "Visual style" not in base.user and base.user == _prompt(None).user and base.system == _prompt(None).system
    ai_knobs.set({"visual_style_on": True})
    on = _prompt({"visual_style": "documentary"})
    assert vs.planner_line("documentary") in on.user and on.system == base.system and on.user.replace(vs.planner_line("documentary") + "\n\n", "") == base.user
    assert vs.planner_line("social") in _prompt({"aspect": "9:16"}, Case(aspect="9:16", short=True)).user         # auto, from the case
    assert "Visual style" not in _prompt({"visual_style": "social"}, Case(look="cartoon")).user                 # a look that draws its own sheet
    for s in STYLES:
        line = vs.planner_line(s)
        assert line.startswith("Visual style: " + s) and "`alt`" in line and len(line) < 460


# ----------------------------------------------------------------------------- the plan step stores the style
def test_plan_step_stores_visual_style_and_reduced_motion_only_when_the_knob_is_on(env):
    from engine import awsio
    from engine.handlers import plan_handler
    off = plan_handler.handler({**start_video(env, "vs-off"), "visual_style": "social", "reduced_motion": True}, None)
    p = awsio.get_json(off["plan_key"])
    assert "visual_style" not in p and "reduced_motion" not in p                # knob off: the plan is what it was
    on = plan_handler.handler({**start_video(env, "vs-on"), "visual_style": "social", "reduced_motion": True, "ai": {"visual_style_on": True}}, None)
    q = awsio.get_json(on["plan_key"])
    assert q["visual_style"] == "social" and q["reduced_motion"] is True
    auto = plan_handler.handler({**start_video(env, "vs-auto"), "ai": {"visual_style_on": True}}, None)
    assert awsio.get_json(auto["plan_key"])["visual_style"] in STYLES and "reduced_motion" not in awsio.get_json(auto["plan_key"])
    cartoon = plan_handler.handler({**start_video(env, "vs-cartoon"), "style": "cartoon", "visual_style": "social", "ai": {"visual_style_on": True}}, None)
    assert "visual_style" not in awsio.get_json(cartoon["plan_key"])


# ----------------------------------------------------------------------------- which overlay goes where
def test_label_of_makes_a_short_name_line():
    f = style_plan.label_of
    assert f({"alt": "Sandy beach in the Andaman Islands"}, 8) == "Sandy beach in the Andaman Islands"
    assert f({"alt": "Sandy beach in the Andaman Islands"}, 4) == "Sandy beach"                       # never ends on "in the"
    assert f({"alt": "Boats in a harbour at dawn, with gulls over the water and a pink sky"}, 8) == "Boats in a harbour at dawn"   # cut at the comma
    assert f({"alt": "Hi, you"}, 8) == "Hi, you"                                                      # a cut that leaves almost nothing is not made
    assert f({"caption": "  Mumbai   skyline "}, 3) == "Mumbai skyline" and f({"label": "Delhi", "alt": "x"}, 3) == "Delhi" and f({}, 3) == "" and f({"alt": 5}, 3) == "5"
    assert len(f({"alt": "w" * 300}, 8)) <= style_plan.LABEL_MAX_CHARS
    assert f({"alt": "El puerto de la ciudad en la madrugada"}, 3) == "El puerto"
    assert style_plan.second_line({"place": "Goa", "date": "1969"}) == "Goa · 1969" and style_plan.second_line({"taken": "May 2020"}) == "May 2020" and style_plan.second_line({}) == ""


def test_documentary_gives_lower_thirds_chapter_headers_kickers_panels_and_a_left_title():
    tl = india_tl("documentary")
    ov = overlays_of(tl)
    kinds = {i: tl["scenes"][i]["type"] for i in ov}
    lts = [i for i in ov if "lt" in ov[i]]
    assert lts and all(kinds[i] in ("image", "clip") and ov[i]["lt"]["v"] == "strap" and ov[i]["lt"]["a"] for i in lts)
    starts = [float(tl["scenes"][i]["start"]) for i in lts]
    assert all(b - a >= 12.0 for a, b in zip(starts, starts[1:]))                                     # the documentary gap
    assert any("ch" in o and o["ch"]["v"] == "full" and o["ch"]["t"] for o in ov.values())
    assert all(o["ch"]["k"].startswith("Chapter ") for o in ov.values() if "ch" in o)
    assert any(o.get("panel") and kinds[i] in style_plan.LIST_TYPES for i, o in ov.items())
    assert any(o.get("kicker") for o in ov.values()) and any(o.get("title") == "left" for o in ov.values())
    assert tl["visual_style"]["style"] == "documentary" and tl["visual_style"]["scenes"] == len(ov)
    for i, s in enumerate(tl["scenes"]):                                                              # nothing on a map, a gallery or a scene it does not suit
        if s["type"] in ("map", "gallery", "kinetic_text"):
            assert i not in ov or "lt" not in ov[i]


def test_editorial_is_restrained_and_social_is_bold():
    ed, so = overlays_of(india_tl("editorial")), overlays_of(india_tl("social"))
    assert all(o["lt"]["v"] == "plain" for o in ed.values() if "lt" in o) and all(o["lt"]["v"] == "chip" for o in so.values() if "lt" in o)
    n = lambda ovs, k: sum(1 for o in ovs.values() if k in o)   # noqa: E731
    assert n(ed, "lt") <= n(overlays_of(india_tl("documentary")), "lt") <= n(so, "lt")              # editorial says the least, social the most (gaps 25, 12 and 8 s)
    assert any(o["ch"]["v"] == "plate" for o in ed.values() if "ch" in o) and any(o["ch"]["v"] == "sticker" for o in so.values() if "ch" in o)
    assert not any(o.get("panel") or o.get("kicker") for o in so.values())                            # social: no panels, no kickers
    assert all(o.get("title") == "pop" for o in so.values() if "title" in o) and any(o.get("title") == "left" for o in ed.values())
    assert any(o.get("panel") for o in ed.values())


def test_no_style_no_overlay_and_the_timeline_is_byte_for_byte_what_it_was():
    off = india_tl(None)
    on = india_tl("documentary")
    assert not overlays_of(off) and "visual_style" not in off
    stripped = copy.deepcopy(on)
    for s in stripped["scenes"]:
        s["props"].pop("overlay", None)
    stripped.pop("visual_style")
    assert json.dumps(stripped, sort_keys=True) == json.dumps(off, sort_keys=True)                    # the only difference is the overlay prop
    assert timeline_mod.chunk_plan(off, 10)[0]["hash"] != timeline_mod.chunk_plan(on, 10)[0]["hash"]
    assert json.dumps(india_tl(None), sort_keys=True) == json.dumps(off, sort_keys=True)


def test_the_choice_is_deterministic_and_the_styles_differ():
    a, b = india_tl("documentary"), india_tl("documentary")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert len({json.dumps(overlays_of(india_tl(s)), sort_keys=True) for s in STYLES}) == 3


def test_reduced_motion_marks_every_overlay_calm():
    tl = india_tl("social", mutate=lambda p: p.update(reduced_motion=True))
    assert overlays_of(tl) and all(o.get("calm") is True for o in overlays_of(tl).values())
    assert not any("calm" in o for o in overlays_of(india_tl("social")).values())


def test_a_style_changes_only_overlays_when_the_other_knobs_are_off_too():
    tl = india_tl("documentary", knobs=False)          # no backdrops: panel, title layout and kickers need the dark ground, the lower thirds and chapter headers carry their own glass
    ov = overlays_of(tl)
    assert ov and not any("panel" in o or "title" in o or "kicker" in o for o in ov.values())
    assert any("lt" in o for o in ov.values()) and any("ch" in o for o in ov.values())


def test_languages_and_missing_labels():
    es = overlays_of(india_tl("documentary", mutate=lambda p: p.update(language="es")))
    assert any(o.get("kicker") in ("Dato clave", "Definición") for o in es.values()) and all(o["ch"]["k"].startswith("Capítulo ") for o in es.values() if "ch" in o)
    fr = overlays_of(india_tl("documentary", mutate=lambda p: p.update(language="fr")))
    assert not any(o.get("kicker") in ("Key number", "Definition") for o in fr.values()) and all(o["ch"]["k"][:2].isdigit() for o in fr.values() if "ch" in o)

    def strip(p):
        for b in p["beats"]:
            b.pop("chapter", None)
            b["scene"]["props"].pop("alt", None)
    bare = overlays_of(india_tl("documentary", mutate=strip))
    assert not any("lt" in o or "ch" in o for o in bare.values())                                       # the planner gave nothing: those overlays are absent, the scene is the one it was


def test_a_long_list_keeps_its_card_and_a_scene_with_its_own_word_gets_no_lower_third():
    scenes = [{"id": "a", "type": "bullets", "start": 0.0, "duration": 6.0, "props": {"items": [str(i) for i in range(8)], "backdrop": {"kind": "gradient"}}},
              {"id": "b", "type": "bullets", "start": 6.0, "duration": 6.0, "props": {"items": ["1", "2", "3"], "backdrop": {"kind": "gradient"}}},
              {"id": "c", "type": "image", "start": 12.0, "duration": 6.0, "props": {"asset": "x", "alt": "A harbour at dawn", "word": "WOW"}}]
    st = style_plan.assign(scenes, {"beats": [], "language": "en"}, "documentary")
    assert "overlay" not in scenes[0]["props"] and scenes[1]["props"]["overlay"]["panel"] is True and "overlay" not in scenes[2]["props"] and st["panel"] == 1


def test_other_looks_get_no_overlay():
    for look in ({"applied": "cartoon"}, {"applied": "whiteboard"}, {"applied": "real", "sketch_style": "neon"}):
        tl = india_tl("documentary", mutate=lambda p, look=look: p.update(look=look))
        assert not overlays_of(tl) and "visual_style" not in tl


def test_an_existing_overlay_is_kept_and_a_chapter_header_is_carried_past_a_list():
    scenes = [{"id": "t", "type": "title", "start": 0, "duration": 4, "props": {"title": "x", "backdrop": {"kind": "gradient"}}},
              {"id": "a", "type": "bullets", "start": 4, "duration": 6, "props": {"items": ["1", "2"], "backdrop": {"kind": "gradient"}}},
              {"id": "b", "type": "stat", "start": 10, "duration": 6, "props": {"value": "5", "label": "five", "backdrop": {"kind": "gradient"}}},
              {"id": "c", "type": "stat", "start": 16, "duration": 6, "props": {"value": "6", "label": "six", "backdrop": {"kind": "gradient"}, "overlay": {"style": "social", "kicker": "mine"}}}]
    plan = {"language": "en", "beats": [{"id": "t"}, {"id": "a", "chapter": "Part one"}, {"id": "b"}, {"id": "c"}]}
    style_plan.assign(scenes, plan, "editorial")
    assert scenes[1]["props"]["overlay"]["panel"] and "ch" not in scenes[1]["props"]["overlay"]
    assert scenes[2]["props"]["overlay"]["ch"]["t"] == "Part one" and "kicker" not in scenes[2]["props"]["overlay"]   # carried to the next scene that can wear it
    assert scenes[3]["props"]["overlay"] == {"style": "social", "kicker": "mine"}


# ----------------------------------------------------------------------------- text fit and contrast, proven
LABELS = ["Sandy beach", "A very long label that keeps going and going and going well past any reasonable width of a strap",
          "Supercalifragilisticexpialidocious-Supercalifragilisticexpialidocious", "日本の古都京都の夜景と祇園の街並みを歩く旅",
          "\U0001F642\U0001F642\U0001F642 emoji heavy label \U0001F30A\U0001F30A", "Kyiv · Київ", "Ñandú y el Río de la Plata en otoño", "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"]
TITLES = ["So there is the answer", "Three seas wrap its southern edge and the story of a country older than its borders", "Pneumonoultramicroscopicsilicovolcanoconiosis", "東京と京都の間で起こったこと", "A"]


def measures(fr):
    cv = Canvas(fr.W, fr.H, ss=2)
    return (lambda t, z: cv.measure(t, "bold", z)), (lambda t, z: cv.measure(t, "regular", z))


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("captions", [True, False])
def test_every_overlay_of_every_style_fits_its_safe_box(aspect, captions):
    fr = Frame.parse(aspect, "1080p")
    mb, mr = measures(fr)
    for style in STYLES:
        pre = vs.PRESETS[style]
        for label in LABELS:
            for second in ("", "Mumbai, India · 12 April 1969", "Una línea de lugar muy larga " * 4):
                ov = {"style": style, "lt": {"v": pre["lower_third"], "a": label, "b": second}}
                assert overlays.problems(ov, {}, mb, mr, fr, captions) == [], (style, aspect, label)
            ov = {"style": style, "ch": {"v": pre["chapter"], "k": "CHAPTER 12", "t": label}}
            assert overlays.problems(ov, {}, mb, mr, fr, captions) == [], (style, aspect, label)
            assert overlays.problems({"style": style, "kicker": label}, {}, mb, mr, fr, captions) == [], (style, aspect, label)
        for title in TITLES:
            for sub in ("", "A subtitle that is rather long and keeps going over a second line, then a third one for good measure"):
                ov = {"style": style, "title": pre["title"], "kicker": "Chapter 3"}
                assert overlays.problems(ov, {"title": title, "subtitle": sub}, mb, mr, fr, captions) == [], (style, aspect, title)
        assert overlays.problems({"style": style, "panel": True}, {}, mb, mr, fr, captions) == []


def test_the_overlays_stay_clear_of_the_caption_band_and_the_corner_mark():
    for aspect in ASPECTS:
        fr = Frame.parse(aspect, "1080p")
        mb, mr = measures(fr)
        for captions in (True, False):
            for pre_name in STYLES:
                pre = vs.PRESETS[pre_name]
                lt = overlays.layout_lower_third(mb, mr, fr, captions, "A label", "Place", pre["lower_third"])
                ch = overlays.layout_chapter(mb, mr, fr, captions, "CHAPTER 1", "A title", pre["chapter"])
                kk = overlays.layout_kicker(mb, fr, captions, "Key number")
                for rect in (lt["rect"], ch["rect"], kk["rect"]):
                    assert rect[3] <= fr.content_bottom(captions) + 0.5          # above the caption band
                    assert rect[1] >= fr.margin_top - 0.5                        # below the watermark's corner (the margin the frame reserves for it)
                    assert rect[2] <= fr.W - fr.margin_x - fr.right_reserve + 0.5 and rect[0] >= fr.margin_x - 0.5


def test_contrast_is_by_construction_over_the_worst_possible_picture():
    for ink in (overlays.INK, overlays.INK_SOFT):
        assert overlays.worst_contrast(ink, overlays.STRAP_ALPHA) >= 4.5
        assert overlays.worst_contrast(ink, overlays.GLASS_ALPHA) >= 4.5
    assert overlays.worst_contrast(overlays.INK, overlays.STRAP_ALPHA) >= 9.0
    for name, th in THEMES.items():
        fill, ink = overlays.chip_colors(th)
        assert contrast(ink, fill) >= 4.5, name


def _white(fr):
    cv = Canvas(fr.W, fr.H, ss=2)
    cv.im.paste((255, 255, 255), (0, 0, cv.im.width, cv.im.height))
    return cv


def _median(cv, rect):
    px = sorted(cv.im.crop((int(rect[0] * cv.ss), int(rect[1] * cv.ss), int(rect[2] * cv.ss), int(rect[3] * cv.ss))).getdata())
    return px[len(px) // 2]


@pytest.mark.parametrize("aspect", ["16:9", "9:16"])
def test_the_drawn_glass_over_pure_white_still_reads_at_aa(aspect):
    fr = Frame.parse(aspect, "1080p")
    mb, mr = measures(fr)
    th = THEMES["paper"]
    cv = _white(fr)
    lay = overlays.layout_lower_third(mb, mr, fr, True, "Sandy beach in the Andaman Islands", "Goa", "strap")
    overlays._draw_lower_third(cv, lay, th, 3.0, 8.0, False, 0.5)
    x0, y0, x1, y1 = lay["rect"]
    fill = _median(cv, (x1 - 14, y0 + 4, x1 - 4, y1 - 4))               # the strap's own colour, away from the text
    assert contrast(overlays.INK, fill) >= 4.5 and contrast(overlays.INK_SOFT, fill) >= 4.5
    cv2 = _white(fr)
    overlays.glass(cv2, overlays.layout_panel(fr, True), 1.0)
    r = overlays.layout_panel(fr, True)
    g = _median(cv2, (r[0] + 30, r[1] + 30, r[0] + 60, r[1] + 60))
    assert contrast(overlays.INK_SOFT, g) >= 4.5 and luminance(g) < 0.2
    cv3 = _white(fr)
    lay = overlays.layout_chapter(mb, mr, fr, True, "CHAPTER 2", "India today", "full")
    overlays._draw_chapter(cv3, lay, th, 1.5, 5.0, False, 3.0)
    x0, y0, x1, y1 = lay["rect"]
    assert contrast(overlays.INK, _median(cv3, (x1 - 14, y0 + 4, x1 - 4, y1 - 4))) >= 4.5


# ----------------------------------------------------------------------------- the render only adds
def _picture_tl(aspect, overlay, typ="image", props=None):
    p = {"asset": "P1", "ken_burns": "in", **(props or {})}
    if overlay:
        p["overlay"] = overlay
    return tl_of(aspect, [(typ, p, 6.0, [list(w) for w in WORDS])], "720p")


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1"])
@pytest.mark.parametrize("style", STYLES)
def test_a_lower_third_only_adds_pixels_inside_its_own_rectangle(aspect, style):
    fr = Frame.parse(aspect, "720p")
    pre = vs.PRESETS[style]
    ov = {"style": style, "lt": {"v": pre["lower_third"], "a": "Sandy beach in the Andaman Islands", "b": "Goa", "t0": 0.5}}
    release_caches()
    base = tl_renderer(_picture_tl(aspect, None)).frame_at(3.0)
    release_caches()
    got = tl_renderer(_picture_tl(aspect, ov)).frame_at(3.0)
    assert base.size == got.size
    mb, mr = measures(Frame.parse(aspect, "1080p"))
    lay = overlays.layout_lower_third(mb, mr, Frame.parse(aspect, "1080p"), True, "Sandy beach in the Andaman Islands", "Goa", pre["lower_third"])
    s = base.width / fr.W
    r = lay["rect"]
    box = (int((r[0] - 6) * s), int((r[1] - 6) * s), int((r[2] + 6) * s) + 1, int((r[3] + 6) * s) + 1)
    from PIL import ImageChops
    d = ImageChops.difference(base, got).convert("L").point(lambda v: 255 if v else 0)
    assert d.getbbox() is not None                                             # something was drawn ...
    bb = d.getbbox()
    assert bb[0] >= box[0] and bb[1] >= box[1] and bb[2] <= box[2] and bb[3] <= box[3], (bb, box)   # ... only where the overlay lives


def test_a_scene_without_an_overlay_renders_exactly_as_before_and_the_render_is_deterministic():
    tl = _picture_tl("9:16", None)
    release_caches()
    a = tl_renderer(tl).frame_at(2.0)
    release_caches()
    b = tl_renderer(copy.deepcopy(tl)).frame_at(2.0)
    assert a.tobytes() == b.tobytes()
    tl2 = _picture_tl("9:16", {"style": "documentary", "lt": {"v": "strap", "a": "Harbour", "t0": 0.5}})
    release_caches()
    c = tl_renderer(tl2).frame_at(2.0)
    release_caches()
    assert c.tobytes() == tl_renderer(copy.deepcopy(tl2)).frame_at(2.0).tobytes() and c.tobytes() != a.tobytes()


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
@pytest.mark.parametrize("style", STYLES)
def test_every_overlay_renders_for_every_style_and_aspect_over_a_backdrop(aspect, style):
    pre = vs.PRESETS[style]
    cases = [("title", {"title": "So there is the answer", "subtitle": "A country older than its borders", "backdrop": {"kind": "photo", "asset": "P1", "x": 1}}, {"style": style, "title": pre["title"], "kicker": "Chapter 2"}),
             ("stat", {"value": "55,000 years", "label": "People have lived here", "backdrop": {"kind": "gradient", "style": "aurora", "seed": 3}}, {"style": style, "kicker": "Key number"}),
             ("bullets", {"heading": "Timeline", "items": ["Four Vedas", "Caste hardens", "Buddhism appears"], "backdrop": {"kind": "photo", "asset": "P2", "x": -1}}, {"style": style, "panel": True}),
             ("clip", {"asset": "k", "alt": "waves"}, {"style": style, "lt": {"v": pre["lower_third"], "a": "Ocean surf", "b": "Goa · 2020", "t0": 0.5}, "ch": {"v": pre["chapter"], "n": 2, "k": "CHAPTER 2", "t": "The coast", "s": 2.0}})]
    for typ, props, ov in cases:
        for lt in (0.0, 0.4, 1.2, 2.6, 5.5):
            for calm in (False, True):
                tl = tl_of(aspect, [(typ, {**props, "overlay": {**ov, **({"calm": True} if calm else {})}}, 6.0, [list(w) for w in WORDS])], "720p")
                im = tl_renderer(tl)._draw_spec(tl["scenes"][0], lt)
                assert im.size == (Frame.parse(aspect).W, Frame.parse(aspect).H)


def test_calm_draws_the_overlay_at_rest_and_the_motion_one_slides_in():
    fr = Frame.parse("16:9", "1080p")
    mb, mr = measures(fr)
    lay = overlays.layout_lower_third(mb, mr, fr, True, "Sandy beach", "Goa", "strap")
    top = {}
    for calm in (True, False):
        cv = _white(fr)
        overlays._draw_lower_third(cv, lay, THEMES["paper"], 0.5 + 0.2, 8.0, calm, 0.5)
        px = cv.im.convert("L").point(lambda v: 255 if v < 250 else 0)
        top[calm] = px.getbbox()[1] / cv.ss
    assert abs(top[True] - lay["rect"][1]) <= 1.0 and top[False] > top[True] + 3.0


def test_the_title_layout_is_drawn_in_place_of_the_centred_one_and_only_over_a_backdrop():
    props = {"title": "So there is the answer", "subtitle": "sub", "backdrop": {"kind": "gradient", "style": "aurora", "seed": 1}}
    plain = tl_of("16:9", [("title", props, 4.0, [])], "720p")
    styled = tl_of("16:9", [("title", {**props, "overlay": {"style": "documentary", "title": "left"}}, 4.0, [])], "720p")
    nobd = tl_of("16:9", [("title", {k: v for k, v in props.items() if k != "backdrop"} | {"overlay": {"style": "documentary", "title": "left"}}, 4.0, [])], "720p")
    nobd_plain = tl_of("16:9", [("title", {k: v for k, v in props.items() if k != "backdrop"}, 4.0, [])], "720p")
    release_caches()
    a, b = tl_renderer(plain).frame_at(2.0), tl_renderer(styled).frame_at(2.0)
    assert a.tobytes() != b.tobytes()
    release_caches()
    assert tl_renderer(nobd).frame_at(2.0).tobytes() == tl_renderer(nobd_plain).frame_at(2.0).tobytes()   # no dark ground: the title is the one it always was


def test_the_watermark_and_the_captions_are_not_touched():
    from engine import final_stage
    src = open(final_stage.__file__).read()
    assert "engine.overlays" not in src and "import overlays" not in src and "visual_style" not in src and 'props.get("overlay")' not in src   # (its "overlay" is ffmpeg's)
    here = os.path.dirname(os.path.abspath(__file__))
    for rel in ("../lambdas/engine/watermark.py", "../lambdas/engine/watermark_spec.py", "../lambdas/engine/scenes/captions.py"):
        assert "overlays" not in open(os.path.join(here, rel)).read()


def test_the_dynamic_motion_style_renders_the_overlays_too():
    from engine import dynamic_kit as K
    ov = {"style": "social", "lt": {"v": "chip", "a": "Ocean surf", "t0": 0.5}, "ch": {"v": "sticker", "n": 1, "k": "CHAPTER 1", "t": "The coast", "s": 2.0}}
    tl = tl_of("9:16", [("clip", {"asset": "k", "alt": "waves", "overlay": ov}, 4.0, []), ("image", {"asset": "P1", "overlay": ov}, 4.0, [])], "720p")
    calm = tl_renderer(tl).frame_at(1.5)
    tl["motion_style"], tl["dyn"] = "dynamic", K.BeatGrid(0.5).to_dict()
    release_caches()
    im = tl_renderer(tl).frame_at(1.5)
    assert im.size == calm.size and im.tobytes() != Image.new("RGB", im.size).tobytes()


def test_the_persons_own_pictures_are_never_labelled_or_covered():
    scenes = [{"id": "a", "type": "image", "start": 0.0, "duration": 6.0, "props": {"asset": "x", "alt": "A harbour at dawn", "photo": True}},
              {"id": "b", "type": "clip", "start": 6.0, "duration": 6.0, "props": {"asset": "y", "alt": "Waves rolling in", "user_clip": True}},
              {"id": "c", "type": "image", "start": 12.0, "duration": 6.0, "props": {"asset": "z", "alt": "Waves rolling in"}}]
    plan = {"language": "en", "beats": [{"id": "a", "chapter": "One"}, {"id": "b"}, {"id": "c"}]}
    style_plan.assign(scenes, plan, "documentary")
    assert "overlay" not in scenes[0]["props"] and "overlay" not in scenes[1]["props"]
    assert scenes[2]["props"]["overlay"]["lt"]["a"] == "Waves rolling" and scenes[2]["props"]["overlay"]["ch"]["t"] == "One"   # the chapter's header waits for a picture the system found


@pytest.mark.parametrize("aspect", ASPECTS)
def test_a_lower_third_keeps_clear_of_the_locator_inset_of_the_same_scene(aspect):
    """R425's locator inset (a small globe with its label, in a corner of the content box) and a lower third are both on picture scenes: they never overlap, the strap gives way (narrower, or dropped)."""
    fr = Frame.parse(aspect, "1080p")
    mb, mr = measures(fr)
    box = tuple(float(v) for v in fr.box(True))
    props = {"locator": {"n": "Lisbon", "e": {"t": "point", "lon": -9.1, "lat": 38.7}}}
    inset = overlays.locator_rect(fr, box, props)
    assert inset is not None and overlays.locator_rect(fr, box, {}) is None and overlays.locator_rect(fr, box, {**props, "word": "WOW"}) is None
    for style in STYLES:
        label = "Sandy beach in the Andaman Islands and a very long second part of the label"
        lay = overlays.layout_lower_third(mb, mr, fr, True, label, "Goa", vs.PRESETS[style]["lower_third"], avoid=inset)
        free = overlays.layout_lower_third(mb, mr, fr, True, label, "Goa", vs.PRESETS[style]["lower_third"])
        assert free is not None
        if lay is not None:
            assert not overlays.text_fit.overlaps(lay["rect"], inset, gap=19.0), (aspect, style)
            assert lay["rect"][2] - lay["rect"][0] <= free["rect"][2] - free["rect"][0] + 0.5
        if aspect == "16:9":
            assert lay is not None and lay["rect"] == free["rect"]    # landscape: the strap already ends before the corner, nothing changes
