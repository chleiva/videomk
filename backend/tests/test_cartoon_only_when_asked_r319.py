"""R319 (owner, 1 Dec 2026; docs/BOARD_SCENES_ANY_VIDEO_R317.md, part R319), tightened the same day by R323: cartoon material exists in a video ONLY when the person SELECTED the cartoon
style in the form. The words of the request never do it ("as a cartoon", "explained by a fox", "dibujos animados"), nor the request check's reading of them, nor a request for several
languages. Such a request is a normal video: no refusal, no question. Auto never resolves to cartoon; the planner's and writer's inputs of a non-cartoon video do not say that a cartoon mode, characters, mascots or a cast exist; a
cartoon scene that still reaches such a plan is dropped; a board never shows a presenter or cast figure. Deterministic: no model, no network, USD 0.00."""
import json
import logging
import os
import re

import pytest

from common import experimental, looks
from engine import art_direction as ad, object_ondemand, plan as plan_mod, polyglot, whiteboard_policy as wp
from engine.scenes import ELEMENTS
from engine.scenes.elements import whiteboard as wbe
from engine.v3 import hooks, prompts as P
from engine.whiteboard import library, retrieval

HERE = os.path.dirname(__file__)
ALL_SKILLS = ["kids-family", "funny-light", "tutorial-howto", "coding-tutorial", "explainer-education", "science-wonder"]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES", "POLYGLOT"):
        monkeypatch.setenv(k, "1")
    yield


def pick_cartoon(system, user):   # a model that always wants a cartoon direction
    return json.dumps({"direction": "presenter", "why": "fun"})


# (request, options, the look that comes out)   "auto" = whatever Auto picks, which is never cartoon
TABLE = [
    ("How tides work", {}, "auto"), ("Cómo funcionan las mareas", {}, "auto"),
    ("Why the sky is blue, for small children", {}, "auto"), ("Por qué el cielo es azul, para niños pequeños", {}, "auto"),
    ("A fun video about how tides work in three languages", {}, "auto"),
    ("How tides work", {"auto_hold": []}, "auto"), ("How tides work", {"auto_hold": "junk"}, "auto"),
    ("How tides work", {"style": "real"}, "real"), ("How tides work", {"style": "whiteboard"}, "whiteboard"), ("How tides work", {"look": "whiteboard"}, "whiteboard"),
    ("How tides work", {"style": "cartoon"}, "cartoon"), ("How tides work", {"look": "cartoon"}, "cartoon"), ("Cómo funcionan las mareas", {"look": "cartoon", "cast": ["fox"]}, "cartoon"),
    ("How tides work", {"presenter": "fox"}, "cartoon"), ("How tides work", {"look": "presenters"}, "cartoon"),   # the older character field and the older name of the look: still fields of the form
    # R323: words never select cartoon, whatever they say and in whatever language
    ("How tides work, as a cartoon", {}, "auto"), ("Cómo funcionan las mareas, en dibujos animados", {}, "auto"),
    ("How tides work, explained by a fox", {}, "auto"), ("Las mareas explicadas por un zorro", {}, "auto"),
    ("Make it a cartoon with animated characters: a fox and a bear talk about tides", {}, "auto"), ("A cartoon video about tides, cartoon style, with a cartoon presenter", {}, "auto"),
    ("How to travel with a cat", {}, "auto"), ("The history of cartoons", {}, "auto"), ("Why the sky is blue, with an owl", {}, "auto"),
    ("A French fox, a German bear and an Italian owl explain why the sea is salty", {}, "auto"),
    ("How tides work, as a cartoon", {"style": "auto"}, "auto"), ("How tides work, as a cartoon", {"look": "auto"}, "auto"), ("How tides work, explained by a fox", {"presenter": "auto"}, "auto"),
    ("How tides work, as a cartoon", {"style": "real"}, "real"), ("How tides work, as a cartoon", {"look": "whiteboard"}, "whiteboard"),   # the form's own choice stays
    ("How tides work, as a cartoon", {"style": "cartoon"}, "cartoon"), ("How tides work, explained by a fox", {"look": "cartoon"}, "cartoon"),   # words AND the selection: the selection makes it
]


@pytest.mark.parametrize("prompt,options,want", TABLE)
def test_cartoon_only_when_the_cartoon_style_is_selected_in_the_form(prompt, options, want):
    for skills in (ALL_SKILLS[:2], ALL_SKILLS[2:4], ALL_SKILLS[4:]):
        d = ad.decide(prompt, options=options, skill_ids=skills, minutes=2.0, language="en", ask=pick_cartoon)
        asked = ad.cartoon_asked(prompt, options)
        assert asked == (want == "cartoon") == ad.cartoon_selected(options)
        assert ad.cartoon_asked("anything at all, as a cartoon, explained by a fox", options) == asked   # the words are not read for this
        if want == "auto":
            assert d.look in ("real", "whiteboard") and not d.cast and d.by == "auto"
            assert not any(ad.LOOK_OF[c] == "cartoon" for c in d.candidates)
        else:
            assert d.look == want
        v, w, p = ad.policies(d, prompt, options=options, skill_ids=skills, minutes=2.0)
        assert (p.allowed or v.allowed) == (d.look == "cartoon") or d.look == "cartoon"


def test_auto_never_offers_a_cartoon_direction_whatever_the_topic_the_hold_or_the_length():
    for skills in ([s] for s in ALL_SKILLS):
        for o in ({}, {"auto_hold": []}, {"auto_hold": ["whiteboard"]}, {"platform": "tiktok"}):
            for minutes in (0.5, 1.0, 5.0):
                c = ad.candidates(skill_ids=skills, photos=None, deck=False, research_mode="encyclopedia", minutes=minutes, options=o)
                assert c[0] == "footage" and set(c) <= {"footage", "whiteboard"}


WORDS = ["How tides work, as a cartoon", "Cómo funcionan las mareas, en dibujos animados", "How tides work, explained by a fox and a bear", "Tides with animated characters",
         "A video about tides with a cartoon presenter", "How to travel with a cat", "The history of cartoons"]
READS = [None, {"wish": "cartoon", "serious": False}, {"wish": "characters", "serious": False}, {"wish": "other", "serious": False}]


@pytest.mark.parametrize("prompt", WORDS)
def test_r323_no_reading_of_the_words_selects_cartoon_before_the_video_starts(prompt):
    """What Create and the brief use (common/looks.resolve, common/experimental.auto_hold): with any reading of the request check, a cartoon wish in words gives a style that is not cartoon,
    no presenter, and leaves cartoon held. With the style selected in the form the same words are a cartoon video."""
    on = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}
    for read in READS:
        r = looks.resolve(prompt, None, "en", model=read, f=on)
        assert r["style"] != "cartoon" and r["presenter"] is False and set(r["adapted"]) == set(r["asked"]) - {"whiteboard", "real"}, (read, r)
        assert experimental.auto_hold(prompt, {}, {"experimental_looks": ["cartoon"]}, read) == ["cartoon"] and "cartoon" not in experimental.asked_looks(prompt, read)
        for style in ("auto", None):
            assert looks.resolve(prompt, style, "en", model=read, f=on)["style"] != "cartoon"
        sel = looks.resolve(prompt, "cartoon", "en", model=read, f=on)
        assert sel["style"] == "cartoon" and sel["note"] is None and "cartoon" not in sel["adapted"]
    assert experimental.auto_hold(prompt, {"look": "cartoon"}, {"experimental_looks": ["cartoon"]}) == []


def test_r323_the_whiteboard_can_still_be_asked_for_in_words():
    on = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}
    for prompt in ("How tides work, as a whiteboard video", "Cómo funcionan las mareas, estilo pizarra"):
        d = ad.decide(prompt, skill_ids=["explainer-education"], minutes=1.0)
        assert (d.look, d.by) == ("whiteboard", "words") and looks.resolve(prompt, f=on)["style"] == "whiteboard"
        assert "whiteboard" in experimental.asked_looks(prompt)
    assert looks.resolve("How tides work", f=on, model={"wish": "whiteboard", "serious": False})["style"] == "whiteboard"
    assert ad.decide("Tides, real footage only", skill_ids=["kids-family"]).by == "words"


def test_several_languages_alone_do_not_make_a_cartoon_video():
    poly = polyglot.Polyglot.__new__(polyglot.Polyglot)
    poly.named, poly.languages = [], ["en", "fr", "de"]
    prompt = "Three friends say hello, each in a different language"
    o, note = polyglot.shape_options({}, poly, prompt, skill_ids=["kids-family"], language="en", minutes=1.0)
    assert note == {"code": "needs_cartoon"} and o.get("look") != "cartoon"
    o, note = polyglot.shape_options({"look": "cartoon"}, poly, prompt, skill_ids=["kids-family"], language="en", minutes=1.0)
    assert note is None and o["look"] == "cartoon" and len(o["cast"]) >= 2
    for words in ("Three cartoon friends say hello, each in a different language", "A French fox and a German bear say hello as a cartoon"):   # R323: nor do the languages with a cartoon wish in words
        o, note = polyglot.shape_options({}, poly, words, skill_ids=["kids-family"], language="en", minutes=1.0)
        assert note == {"code": "needs_cartoon"} and o == {}


# ---------------------------------------------------------------------------------------------- what the planner and the writer read
TOKEN = re.compile(r"\b(cartoon\w*|mascot\w*|cast\w*|character\w*|presenter\w*|animat\w*|puppet\w*|avatar\w*)", re.I)
# Every exception kept, with its reason. Each is a phrase of a non-cartoon meaning; anything else fails the test.
KEPT = ["Write the way a good presenter talks",          # core prompt: how a person speaks to camera, a manner of writing (not a scene, not the cartoon presenter)
        "the studio casts the closest voice",            # voices: the narrator's voice is cast from the voice catalogue
        "clean animated titles, charts and maps",        # the look call's description of the footage direction: our own moving titles and charts
        "an animation, diagram, simulation",             # clip spec: what stock footage must NOT be asked for
        "characters, only on image, gallery or clip"]    # a length limit in letters


def leftovers(text: str):
    for k in KEPT:
        text = text.replace(k, "")
    return [m.group(0) for m in TOKEN.finditer(text)]


@pytest.mark.parametrize("case", [P.Case(), P.Case(board_scenes=True), P.Case(look="whiteboard"), P.Case(aspect="9:16", short=True), P.Case(look="whiteboard", aspect="9:16")])
def test_the_beat_sheet_prompt_of_a_non_cartoon_video_does_not_know_a_cartoon_mode_exists(case):
    for skills in (["explainer-education"], ["tutorial-howto", "finance-business"], ["science-wonder"], ["history-story"], ["news-explainer"]):
        bs = P.beat_sheet_prompt("How tides work", "Tides are caused by the moon.", 0.75 if case.short else 2.0, case, skill_ids=skills, language="es")
        assert leftovers(bs.system + bs.user) == []
        assert not {"presenter", "vector_scene"} & set(bs.scene_types)


def test_the_other_model_inputs_of_a_non_cartoon_video_are_clean_too():
    types = [t for t in P.allowed_scene_types(P.Case(board_scenes=True)) if t != "whiteboard"]
    assert leftovers(P.props_system(types, P.Case())) == []
    for scenes in (False, True):
        for aspect in ("16:9", "9:16"):
            assert leftovers(P.board_pass_system(aspect, "MENU", scenes=scenes)) == [] and leftovers(P.board_pass_system(aspect, "MENU", scenes=scenes, new_drawings=2, patch=True)) == []
    assert leftovers(ad.AUTO_SYSTEM) == [] and "presenter:" not in ad.AUTO_SYSTEM and "conversation:" not in ad.AUTO_SYSTEM
    from engine.v3.prompts import treatment
    assert leftovers(treatment.TREATMENT_PROMPT) == []


def test_the_cartoon_look_still_reads_its_own_text_when_it_was_selected():
    case = P.Case(look="cartoon", cast=("fox",), cartoon_scenes=True)
    bs = P.beat_sheet_prompt("Why the sky is blue, explained by a fox", "notes", 2.0, case, skill_ids=["kids-family"])
    assert "presenter" in bs.scene_types and leftovers(bs.system)
    fx = json.load(open(os.path.join(HERE, "fixtures", "v3", "cartoon_2min.json"), encoding="utf-8"))["request"]
    assert ad.cartoon_asked(fx["prompt"], fx["options"]) and ad.cartoon_selected(fx["options"])       # the saved cartoon request selected the style in the form: unchanged by R323
    d = ad.decide(fx["prompt"], options=fx["options"], skill_ids=["kids-family"], minutes=fx["minutes"])
    assert d.look == "cartoon" and d.cast == ["fox"] and d.by == "you"
    words_only = ad.decide(fx["prompt"], options={k: v for k, v in fx["options"].items() if k not in ("look", "cast", "extras", "style", "presenter")}, skill_ids=["kids-family"], minutes=fx["minutes"])
    assert words_only.look != "cartoon" and not words_only.cast                                         # the same words without the selection


# ---------------------------------------------------------------------------------------------- the validator
def _plan():
    return {"title": "Tides", "beats": [
        {"narration": "The moon pulls on the sea every single day of the year.", "scene": {"type": "presenter", "props": {"heading": "The moon pulls", "points": ["sea", "moon"], "character": "fox"}}},
        {"narration": "A calm beach at dawn with nothing else to see.", "scene": {"type": "vector_scene", "props": {"catalog_id": "beach_dawn"}}},
        {"narration": "Twice a day the water rises.", "scene": {"type": "stat", "props": {"value": "2", "label": "tides a day"}}}]}


def test_a_cartoon_scene_in_a_video_that_did_not_ask_for_cartoon_is_dropped_and_logged(caplog):
    plan, notes = _plan(), []
    with caplog.at_level(logging.WARNING):
        warns = ad.drop_unasked_cartoon(plan, ad.Direction("footage"), notes.append)
    types = [b["scene"]["type"] for b in plan["beats"]]
    assert "presenter" not in types and "vector_scene" not in types and all(t in plan_mod.SCENE_TYPES for t in types) and types[2] == "stat"
    assert len(warns) == 2 and notes == ["cartoon_not_asked_dropped"] * 2 and caplog.text.count("CARTOON_NOT_ASKED_DROPPED") == 2
    wb = _plan()
    assert len(ad.drop_unasked_cartoon(wb, ad.Direction("whiteboard"))) == 2
    asked = _plan()
    assert ad.drop_unasked_cartoon(asked, ad.Direction("presenter", by="you", cast=["fox"])) == [] and asked == _plan()   # asked for: untouched
    assert ad.drop_unasked_cartoon({"beats": [{"scene": None}, {}]}, ad.Direction("footage")) == []                        # never raises


def test_plan_validation_refuses_character_scenes_outside_a_cartoon_video():
    raw = {"legit": True, "title": "t", "beats": [{"narration": "The moon pulls on the sea every single day of the year.", "scene": b["scene"]} for b in _plan()["beats"]]}
    clean, warns = plan_mod.validate_plan(raw)
    assert [b["scene"]["type"] for b in clean["beats"]][:2] == ["title", "title"]


# ---------------------------------------------------------------------------------------------- boards: no presenter or cast figure
def test_no_cast_figure_is_offered_to_a_board_and_one_that_is_named_is_drawn_as_the_plain_figure(monkeypatch):
    assert tuple(retrieval.CAST_FIGURES) == tuple(wbe._CAST_FIGURES) and retrieval.PLAIN_FIGURE == wbe._PLAIN_FIGURE
    ids = set(library.ids())
    assert set(retrieval.CAST_FIGURES) <= ids and retrieval.PLAIN_FIGURE in ids                      # the list names real drawings of the library
    for prompt in ("", "A teacher presents how tides work to two people talking, with a friendly robot"):
        retrieval.set_context(prompt, "")
        menu = hooks.whiteboard_menu()
        shown = set(re.findall(r"[a-z0-9_]+", menu))
        assert not shown & set(retrieval.CAST_FIGURES) and len(shown) > 20
        assert {"person_standing"} <= shown or prompt                                                  # plain people stay: they are subject matter
    retrieval.set_context("", "")
    full = set(re.findall(r"[a-z0-9_]+", hooks.whiteboard_menu()))
    assert {"cat", "dog", "owl", "person_standing", "doctor", "family"} <= full                        # animals and plain figures are drawings of a subject, not a cast
    monkeypatch.setattr(library, "search", lambda *a, **k: [])
    items = {"items": [{"id": "a", "draw": "teacher", "zone": "left", "say": "x"}, {"id": "b", "draw": "cat", "zone": "right", "say": "y"}, {"id": "c", "draw": "robot", "zone": "top", "say": "z"}]}
    for pol in (wp.Policy(True, "asked"), wp.Policy(False, "direction:footage", scenes=True)):
        with wp.scope(pol):
            assert [it["draw"] for it in ELEMENTS["whiteboard"].sanitize(items)["items"]] == ["person_standing", "cat", "person_standing"]
    assert [it["draw"] for it in ELEMENTS["whiteboard"].sanitize(items)["items"]] == ["teacher", "cat", "robot"]   # outside a board video (the cartoon look's own board, an old plan read again): as it was


def test_no_character_or_mascot_is_made_as_a_drawing_on_demand():
    for name in ("friendly mascot", "talking owl", "cartoon cat", "fox character", "puppet", "robot avatar", "tv presenter"):
        assert object_ondemand._BANNED.search(name), name
    for name in ("sundial", "windmill", "owl", "lighthouse"):
        assert not object_ondemand._BANNED.search(name), name
