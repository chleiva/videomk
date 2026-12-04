"""R447 (docs/SCENE_I18N_R447.md): the words engine scenes draw by themselves are in the video's language, and a definition footer says what it is.

No model, no network, no render service: pure functions, the real scene drawing on invented content, the real timeline step on a saved plan.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs, plans  # noqa: E402
from engine import scene_i18n as S  # noqa: E402
from engine.canvas import Canvas  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.scenes import registry  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.elements import text_lists as TL  # noqa: E402
from engine.theme import THEMES  # noqa: E402

ASPECTS = ("16:9", "9:16", "1:1", "4:5")
LANGS = S.LANGS

# The owner's scene, with invented words of the same shape (his screenshot is not used).
GALOPIN = {"term": "Galopín", "definition": "Aprendiz de cocina pícaro, vigilado y amenazado por sus superiores.", "example": "En realidad es el Caballero de Honor"}


# ----------------------------------------------------------------------------- the table
def test_every_word_exists_for_every_language():
    for key, row in S.WORDS.items():
        assert set(row) == set(LANGS), key
        assert all(isinstance(v, str) and v.strip() for v in row.values()), key
    for typ, row in S.KICKERS.items():
        assert set(row) == set(LANGS), typ
    assert set(S.CHAPTER) == set(LANGS)


@pytest.mark.parametrize("lang,origin,example,note", [
    ("en", "Origin", "Example", "Note"), ("es", "Origen", "Ejemplo", "Nota"), ("fr", "Origine", "Exemple", "Note"), ("de", "Herkunft", "Beispiel", "Hinweis"),
    ("pt", "Origem", "Exemplo", "Nota"), ("it", "Origine", "Esempio", "Nota")])
def test_footer_labels_per_language(lang, origin, example, note):
    assert S.text("origin", lang) == origin and S.text("example", lang) == example and S.text("note", lang) == note
    assert S.footer_labels({}, lang) == (origin.upper(), example.upper())
    assert S.footer_labels({"footer": {"origin": "note", "example": "note"}}, lang) == (note.upper(), note.upper())


def test_language_codes_and_the_english_fallback():
    assert [S.lang_code(x) for x in ("es", "es-MX", "Spanish", "español", "fr-CA", "German", "pt-BR", "Italian", "english", "en-AU", "Polish", "Dutch", "fi")] == \
        ["es", "es", "es", "es", "fr", "de", "pt", "it", "en", "en", "pl", "nl", "fi"]
    assert S.lang_code("tr") == "en" and S.lang_code("") == "en"   # (Korean and Japanese have tables since the CJK work of 4 Dec 2026: Turkish is the example of a language without one) and S.lang_code(None) == "en" and S.lang_code("xx-YY") == "en"
    assert S.text("origin", "tr") == "Origin" and S.text("source", "tr") == "Source: "
    assert S.text("nothing", "es") == ""
    assert S.kicker("definition", "es") == "Definición" and S.kicker("definition", "tr") == "" and S.chapter("tr") == ""   # never an English kicker in another language


def test_english_and_spanish_kickers_are_what_the_style_always_had():
    from engine import style_plan
    for typ, row in style_plan.KICKERS.items():
        assert S.KICKERS[typ]["en"] == row["en"] and S.KICKERS[typ]["es"] == row["es"]
    assert S.CHAPTER["en"] == style_plan.CHAPTER["en"] and S.CHAPTER["es"] == style_plan.CHAPTER["es"]


# ----------------------------------------------------------------------------- the misuse guard
def test_owner_galopin_case_is_never_an_example():
    res = S.definition_footer(GALOPIN)
    assert res["example"] == GALOPIN["example"] and res["kinds"] == {"example": "note"}
    assert S.footer_labels({"footer": res["kinds"]}, "es")[1] == "NOTA"
    assert "EXAMPLE" not in S.footer_labels({"footer": res["kinds"]}, "es") and "EJEMPLO" not in S.footer_labels({"footer": res["kinds"]}, "es")


def test_a_sentence_that_uses_the_term_stays_an_example():
    for ex in ("Los galopines limpiaban las ollas.", "Un galopín robó el pan.", "¡Qué galopín!"):
        assert S.definition_footer({**GALOPIN, "example": ex})["kinds"] == {"example": "example"}, ex
    assert S.definition_footer({"term": "Inflation", "definition": "A general rise in prices.", "example": "Inflation made bread cost double."})["kinds"] == {"example": "example"}
    assert S.definition_footer({"term": "Run", "definition": "Move fast on foot.", "example": "She will run every morning."})["kinds"] == {"example": "example"}
    assert S.definition_footer({"term": "Caballero de Honor", "definition": "Un título.", "example": "El caballero llegó tarde."})["kinds"] == {"example": "example"}


def test_a_short_term_is_not_found_inside_another_word():
    assert not S.uses_term("ox", "The box was empty") and S.uses_term("ox", "The ox pulled the cart")
    assert S.definition_footer({"term": "Ox", "definition": "A large animal.", "example": "The box was empty."})["kinds"] == {"example": "note"}


@pytest.mark.parametrize("ex", ["For example, a loose rule of thumb.", "Por ejemplo: cuando llueve.", "Par exemple, hier.", "Zum Beispiel gestern.", "Por exemplo, ontem.",
                                "Ad esempio, ieri.", "Bijvoorbeeld gisteren.", "Na przykład wczoraj."])
def test_an_explicit_example_cue_counts(ex):
    assert S.definition_footer({"term": "Zzz", "definition": "Something else entirely.", "example": ex})["kinds"] == {"example": "example"}


def test_the_word_es_does_not_count_as_an_example_cue():
    assert S.definition_footer({"term": "Zzz", "definition": "Algo distinto.", "example": "Es el mejor del mundo"})["kinds"] == {"example": "note"}


def test_the_meaning_repeated_is_dropped():
    d = {"term": "Galopín", "definition": "Aprendiz de cocina pícaro, vigilado y amenazado por sus superiores.", "example": "Aprendiz de cocina pícaro y vigilado"}
    assert S.definition_footer(d) == {"origin": "", "example": "", "kinds": {}}
    assert S.definition_footer({**d, "example": "", "origin": "Aprendiz de cocina pícaro, vigilado y amenazado por sus superiores"})["origin"] == ""


def test_an_example_that_repeats_the_origin_is_dropped():
    res = S.definition_footer({"term": "Zzz", "definition": "Algo distinto.", "origin": "Del francés galopin, siglo XVI", "example": "Del francés galopin, siglo XVI."})
    assert res["origin"] and res["example"] == "" and res["kinds"] == {"origin": "origin"}


@pytest.mark.parametrize("origin", [
    "Coined by Horace Walpole in 1754, from a Persian fairy tale.", "Del francés antiguo galopin.", "Proviene del latín.", "Du latin populaire.", "Stammt aus dem Altfranzösischen.",
    "Do latim vulgar.", "Dal greco antico.", "Afkomstig uit het Frans.", "Pochodzi z łaciny.", "Siglo XVI", "From Old French, 12th century", "Word first used in 1830"])
def test_real_origins_keep_their_label(origin):
    assert S.is_origin(origin), origin
    assert S.definition_footer({"term": "Zzz", "definition": "Algo distinto.", "origin": origin})["kinds"] == {"origin": "origin"}


@pytest.mark.parametrize("origin", ["Es muy popular entre los niños", "A kitchen boy who is watched", "Aparece en la novela", "Er ist sehr beliebt"])
def test_an_origin_that_is_not_one_becomes_a_note(origin):
    assert not S.is_origin(origin)
    assert S.definition_footer({"term": "Zzz", "definition": "Algo distinto.", "origin": origin})["kinds"] == {"origin": "note"}


def test_the_origin_written_in_the_example_slot_moves_its_label():
    res = S.definition_footer({"term": "Zzz", "definition": "Algo distinto.", "example": "Del francés antiguo, 1530."})
    assert res["kinds"] == {"example": "origin"}


def test_the_shipped_samples_keep_working():
    registry.load_all()
    for name, i in (("definition", 0), ("definition", 1)):
        props = registry.ELEMENTS[name].sanitize(dict(registry.ELEMENTS[name].samples[i]))
        S.definition_footer(props)
    sample = registry.ELEMENTS["definition"].samples[1]
    assert S.definition_footer(sample)["kinds"]["origin"] == "origin"


def test_assign_rewrites_only_definition_scenes():
    scenes = [{"type": "title", "props": {"title": "x", "origin": "keep"}}, {"type": "definition", "props": {**GALOPIN, "origin": "El galopín es un aprendiz de cocina pícaro, vigilado y amenazado"}},
              {"type": "definition", "props": dict(GALOPIN)}]
    stats = S.assign(scenes, {})
    assert scenes[0]["props"] == {"title": "x", "origin": "keep"}
    assert "origin" not in scenes[1]["props"] and scenes[1]["props"]["footer"] == {"example": "note"}
    assert scenes[2]["props"]["footer"] == {"example": "note"} and scenes[2]["props"]["example"] == GALOPIN["example"]
    assert stats == {"definitions": 2, "notes": 2, "dropped": 1}


# ----------------------------------------------------------------------------- drawing: labels, fit, byte-identity
def _cv(aspect):
    fr = Frame.parse(aspect, "720p")
    return fr, Canvas(fr.W, fr.H, ss=1)


def _ctx(fr, lang):
    return SceneCtx(frame=fr, captions=True, scene_lang=lang)


def _props(**kw):
    registry.load_all()
    base = registry.ELEMENTS["definition"].sanitize({"term": "Galopín", "definition": "Aprendiz de cocina pícaro, vigilado y amenazado por sus superiores.",
                                                     "origin": "Del francés antiguo, siglo XVI.", "example": "Los galopines limpiaban las ollas."})
    return {**base, **kw}


def test_knob_off_labels_and_column_are_the_old_ones():
    fr, cv = _cv("16:9")
    assert TL._footer_label_col(cv, _props(), _ctx(fr, ""), 1380.0) == (("ORIGIN", "EXAMPLE"), 200)


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("lang", LANGS)
def test_every_label_fits_its_place_in_every_aspect(lang, aspect):
    fr, cv = _cv(aspect)
    ctx = _ctx(fr, lang)
    for kinds in ({}, {"origin": "note", "example": "note"}):
        props = _props(footer=kinds) if kinds else _props()
        labels, lc = TL._footer_label_col(cv, props, ctx, 1380.0)
        room = {"16:9": lc - 28, "1:1": (1080 - 2 * fr.margin_x - 120 - 14 - 36) / 2}.get(aspect, 900.0)
        for lb in labels:
            size, txt = TL._fit_label(cv, lb, room)
            assert cv.measure(txt, "bold", size) <= room + 0.5, (lang, aspect, lb)
            assert size >= 18.0
    if aspect == "16:9":
        assert lc <= 0.28 * 1380.0 + 1e-6 and lc >= 200


def test_the_landscape_label_column_grows_for_a_long_word_only():
    fr, cv = _cv("16:9")
    _, lc_en = TL._footer_label_col(cv, _props(), _ctx(fr, "en"), 1380.0)
    _, lc_pl = TL._footer_label_col(cv, _props(), _ctx(fr, "pl"), 1380.0)
    _, lc_de = TL._footer_label_col(cv, _props(), _ctx(fr, "de"), 1380.0)
    assert lc_en == 200 and lc_de >= 200 and lc_pl >= lc_de   # POCHODZENIE is the longest label of the table


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("lang", ("es", "de", "pl"))
def test_the_definition_draws_in_every_aspect_with_localised_footer(lang, aspect):
    fr, cv = _cv(aspect)
    th = THEMES["midnight"]
    TL.draw_definition(cv, _props(footer={"origin": "origin", "example": "example"}), 9.0, 10.0, th, _ctx(fr, lang))
    fr2, cv2 = _cv(aspect)
    TL.draw_definition(cv2, _props(), 9.0, 10.0, th, _ctx(fr2, ""))
    assert cv.im.tobytes() != cv2.im.tobytes()   # the labels are other words


@pytest.mark.parametrize("aspect", ASPECTS)
def test_off_draw_is_deterministic_and_unchanged_by_the_new_code_path(aspect):
    th = THEMES["midnight"]
    a, b = _cv(aspect), _cv(aspect)
    TL.draw_definition(a[1], _props(), 9.0, 10.0, th, _ctx(a[0], ""))
    TL.draw_definition(b[1], _props(footer={"origin": "origin", "example": "example"}), 9.0, 10.0, th, _ctx(b[0], ""))   # a footer prop without the language is ignored
    assert a[1].im.tobytes() == b[1].im.tobytes()


# ----------------------------------------------------------------------------- the other words
def test_pictogram_and_donut_words(monkeypatch):
    from engine.scenes.elements import data
    assert data._pg_text(1, 5) == ("1 in 5", "20%") and data._pg_text(3, 10)[1] == "3 of 10"
    assert data._pg_text(1, 5, "es")[0] == "1 de cada 5" and data._pg_text(3, 10, "de")[1] == "3 von 10"
    assert data._pg_text(1, 5, "en")[0] == "1 in 5"


def test_headline_source_placeholder_and_map_note_words():
    assert S.text("source", "es") == "Fuente: " and S.text("source", "de") == "Quelle: " and S.text("source", "en") == "Source: "
    assert S.text("total", "de") == "Gesamt" and S.text("total", "en") == "Total"
    assert S.text("borders", "es") == "Fronteras actuales" and S.text("borders", "en") == "Borders as of today"
    from engine.scenes.elements import _mapdraw as MD, maps
    assert MD.note_text(json.dumps({"mode": "regions"})) == "Borders as of today"
    assert MD.note_text(json.dumps({"mode": "regions", "note": "Fronteras actuales"})) == "Fronteras actuales" and MD.note_text("not json") == "Borders as of today"
    props = {"mode": "regions", "regions": ["France"], "title": "t"}
    assert json.loads(maps._spec_key(props)) == json.loads(maps._spec_key(props, "")) and "note" not in json.loads(maps._spec_key(props))   # knob off: the cache key is what it was
    assert json.loads(maps._spec_key(props, "Fronteras actuales"))["note"] == "Fronteras actuales"

    class C:
        scene_lang = "es"

    class E:
        scene_lang = ""

    assert maps._note(C()) == "Fronteras actuales" and maps._note(E()) == "" and maps._note(type("X", (), {"scene_lang": "en"})()) == ""


def test_placeholder_lines():
    from engine.scenes import viz_scenes
    assert viz_scenes._unavailable(SceneCtx(scene_lang="fr"), "image_unavailable", "Image unavailable") == "Image indisponible"
    assert viz_scenes._unavailable(SceneCtx(), "image_unavailable", "Image unavailable") == "Image unavailable"


# ----------------------------------------------------------------------------- the kickers (style plan)
def _style_scenes():
    return [{"id": "s1", "type": "definition", "duration": 6.0, "props": {"term": "A", "definition": "b", "backdrop": {"kind": "loop", "id": "x"}}}]


@pytest.mark.parametrize("on", [False, True])
def test_kickers_in_other_languages_only_with_the_knob(on):
    from engine import style_plan
    ai_knobs.set({"scene_i18n_on": True} if on else {})
    try:
        for lang, want in (("es", "Definición"), ("fr", "Définition" if on else None), ("de", "Definition" if on else None), ("xx", None)):
            scenes = _style_scenes()
            style_plan.assign(scenes, {"language": lang, "beats": [{"id": "s1"}]}, "editorial")
            got = (scenes[0]["props"].get("overlay") or {}).get("kicker")
            assert got == want or (want and got is None and not scenes[0]["props"].get("overlay")), (lang, on, got)
    finally:
        ai_knobs.set({})


# ----------------------------------------------------------------------------- the planner line
def test_planner_definition_line_only_with_the_knob():
    from engine.v3.prompts import menu, specs
    from engine.v3.prompts.case import Case
    ai_knobs.set({})
    off_spec, off_menu = specs.type_spec("definition"), menu.scene_menu(Case())
    assert specs.DEFINITION_FOOTER not in off_spec and "an example" in off_menu
    ai_knobs.set({"scene_i18n_on": True})
    try:
        on_spec, on_menu = specs.type_spec("definition"), menu.scene_menu(Case())
    finally:
        ai_knobs.set({})
    assert on_spec == off_spec + specs.DEFINITION_FOOTER and "USES the term" in on_spec and "where the word or idea comes from" in on_spec and "optional" in on_spec
    assert menu.DEFINITION_LINE_I18N in on_menu and menu.DEFINITION_LINE_I18N not in off_menu
    assert on_menu.replace(menu.DEFINITION_LINE_I18N, "a term, its plain definition, an example") == off_menu


# ----------------------------------------------------------------------------- the knob and the timeline step
def test_knob_is_declared_with_the_stage_default_pattern(monkeypatch):
    assert plans.KNOBS["scene_i18n_on"][:2] == (None, "bool")
    assert "scene_i18n_on" in ai_knobs.BOOL
    assert ai_knobs.set({"scene_i18n_on": True}) == {"scene_i18n_on": True} and ai_knobs.on("scene_i18n_on")
    assert ai_knobs.set({"scene_i18n_on": "yes"}) == {} and not ai_knobs.on("scene_i18n_on")
    monkeypatch.delenv("PLANS_SCENE_I18N_DEFAULT", raising=False)
    plans.set_config({})
    assert plans.clean_config({})["scene_i18n_on"] is False                    # no variable at all (tests, scripts, a new stage): off
    monkeypatch.setenv("PLANS_SCENE_I18N_DEFAULT", "1")
    assert plans.clean_config({})["scene_i18n_on"] is True and plans.clean_config({"scene_i18n_on": False})["scene_i18n_on"] is False   # QA on; a stored value always wins
    monkeypatch.setenv("PLANS_SCENE_I18N_DEFAULT", "0")
    assert plans.clean_config({})["scene_i18n_on"] is False and plans.clean_config({"scene_i18n_on": True})["scene_i18n_on"] is True    # prod off
    ai_knobs.set({})


def test_stage_default_is_wired_in_the_stack_and_the_admin_script():
    root = os.path.join(HERE, "..")
    stack = open(os.path.join(root, "plans_feature.py")).read()
    assert 'env["PLANS_SCENE_I18N_DEFAULT"] = "0" if is_prod else "1"' in stack
    admin = open(os.path.join(root, "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_SCENE_I18N_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2


def _plan_with_definition(language):
    plan = json.load(open(os.path.join(HERE, "fixtures", "media_invariant_r424", "india_plan.json")))
    plan["frame"] = {"aspect": "16:9", "resolution": "1080p"}
    plan.pop("motion_style", None)
    plan["language"] = language
    beats = plan["beats"]
    idx = next(i for i, b in enumerate(beats) if b["scene"]["type"] not in ("title",))
    beats[idx]["scene"] = {"type": "definition", "props": dict(GALOPIN)}
    return plan, idx


def test_timeline_off_writes_nothing_and_on_writes_language_and_footer():
    from engine import timeline as tl
    plan, idx = _plan_with_definition("es")
    ai_knobs.set({})
    off = tl.build_timeline(plan, tl.beat_info_from_plan(plan), video_id="v", width=1920, height=1080)
    assert "scene_i18n" not in off and all("footer" not in sc["props"] for sc in off["scenes"])
    ai_knobs.set({"scene_i18n_on": True})
    try:
        on = tl.build_timeline(plan, tl.beat_info_from_plan(plan), video_id="v", width=1920, height=1080)
    finally:
        ai_knobs.set({})
    assert on["scene_i18n"] == "es"
    d = [sc for sc in on["scenes"] if sc["type"] == "definition"]
    assert d and d[0]["props"]["footer"] == {"example": "note"}
    for a, b in zip(off["scenes"], on["scenes"]):   # only the definition scene differs
        if a["type"] != "definition":
            assert a["props"] == b["props"]


def test_chunk_hash_is_untouched_off_and_changes_on():
    from engine import timeline as tl
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "timeline.py")).read()
    assert 'ai_knobs.on("scene_i18n_on")' in src and "scene_i18n.assign(scenes, orig_plan)" in src
    assert '**({"i18n": timeline["scene_i18n"]} if timeline.get("scene_i18n") else {})' in src
    assert tl is not None


def test_the_renderer_hands_the_language_to_the_scenes():
    from tests.test_calm_golden_r341 import renderer, timeline
    props = _props(footer={"origin": "origin", "example": "note"})
    off = renderer(timeline("16:9", [("definition", props, 8.0, [])]))
    assert off.ctx.scene_lang == ""
    tl = timeline("16:9", [("definition", props, 8.0, [])])
    tl["scene_i18n"] = "de"
    on = renderer(tl)
    assert on.ctx.scene_lang == "de"
    assert off.frame_at(7.0).tobytes() != on.frame_at(7.0).tobytes()


def test_the_documented_engine_doc_text_is_not_changed():
    """The schema of the props stage is read from `Element.doc`: the planner line is appended under the knob, the registry text stays."""
    registry.load_all()
    assert "leave origin and example out unless the notes give them" in registry.ELEMENTS["definition"].doc
