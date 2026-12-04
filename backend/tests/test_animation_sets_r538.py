"""R538 (docs/ANIMATION_SETS_BUILD_R538.md): the two animation sets, Cartoon and Presenters, behind the knob `animation_sets_on` (QA on, production off).

Offline, USD 0: no model, no speech, no render service, no network (the catalog search is the deterministic stand-in of tests/animation_sets_r538_golden.py). Pinned here:
  * knob off: byte for byte what the code did before (the golden made on origin/main 0853f958);
  * the knob is a plan setting with the stage default pattern, listed in the env parity table;
  * the Auto rule, every row (explicit set or characters > children > fun or story > work > tone > Cartoon), in the nine video languages (three prompts per language per set),
    Korean and Japanese by the kind of video; an explicit choice always wins; Auto never starts an animation by itself (only words asking for animated characters);
  * old clients, drafts and edits: the set comes from the characters picked (cast ids only, look cartoon with humans), a mixed old cast keeps working;
  * Automatic never mixes the two worlds (stand places, full-screen scenes, partners), an explicit Background is kept;
  * the drawn places of the Background picker (each holds one to three characters in its shapes), the capabilities shape, the brief, the record line, the price.
"""
import base64
import io
import json
import os
import sys

import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import animation_sets_r538_golden as golden  # noqa: E402

from common import ai_knobs, animation_sets as A, creative_brief, delivery, i18n, look_choice, plans, stage_background as sb  # noqa: E402
from common import vector_catalog as vc  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, ".."))
ON = {"animation_sets_on": True, "presenter_humans_on": True, "presenter_backdrops_on": True}
CFG = {"animation_sets_on": True, "presenter_humans_on": True, "presenter_backdrops_on": True, "stage_background_on": True}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k, v in golden.ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PLANS_ANIMATION_SETS_DEFAULT", raising=False)
    ai_knobs.set({})
    vc.load_index.cache_clear()
    yield
    ai_knobs.set({})
    vc.load_index.cache_clear()


def knobs(**extra):
    ai_knobs.set({**ON, **extra})
    vc.load_index.cache_clear()


# ----------------------------------------------------------------------------- knob off: byte for byte
def test_knob_off_is_byte_identical_to_the_code_before():
    want = json.load(open(os.path.join(HERE, "fixtures", "animation_sets_r538", "knob_off_golden.json")))
    got = golden.snapshot()
    diff = [k for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)]
    assert not diff, diff[:10]


def test_the_knob_is_a_plan_setting_with_the_stage_default(monkeypatch):
    assert plans.clean_config({})["animation_sets_on"] is False
    monkeypatch.setenv("PLANS_ANIMATION_SETS_DEFAULT", "1")
    assert plans.clean_config({})["animation_sets_on"] is True
    assert plans.clean_config({"animation_sets_on": False})["animation_sets_on"] is False
    monkeypatch.setenv("PLANS_ANIMATION_SETS_DEFAULT", "0")
    assert plans.clean_config({})["animation_sets_on"] is False
    assert "animation_sets_on" in ai_knobs.BOOL and ai_knobs.from_config({"animation_sets_on": True}) == {"animation_sets_on": True}
    src = open(os.path.join(ROOT, "plans_feature.py"), encoding="utf-8").read()
    assert 'env["PLANS_ANIMATION_SETS_DEFAULT"] = "0" if is_prod else "1"' in src
    admin = open(os.path.join(ROOT, "scripts", "plans_admin.py"), encoding="utf-8").read()
    assert admin.count('os.environ["PLANS_ANIMATION_SETS_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2
    parity = json.load(open(os.path.join(ROOT, "env_parity.json")))
    line = next(x for x in parity["allow"] if x["key"] == "knob:animation_sets_on")
    assert (line["qa"], line["prod"]) == ("true", "false")


def test_nothing_reads_the_field_while_the_knob_is_off(monkeypatch):
    import sf_launcher as sl
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), "presenter_humans_on": True})
    assert "cast_set" not in sl.validate_options({"look": "cartoon", "cast_set": "presenters"})
    assert sl.validate_options({"prompt": "Animated presenters explain our results"}).get("look") is None
    with pytest.raises(sl.BadRequest):
        sl.validate_options({"cast_set": "nonsense", "look": "real", "backdrop": "forest"})   # (the backdrop: drawn places are not offered with the knob off)


# ----------------------------------------------------------------------------- Auto never starts an animation by itself
ASKS = ["Animated presenters explain our quarterly results to the team", "Cartoon characters explain to children why we brush our teeth",
        "Un video con personajes animados sobre ventas", "Des personnages animés expliquent la stratégie", "Animierte Figuren erklären dem Team die neue Strategie",
        "Zeichentrickfiguren erklären Steuern", "Personaggi animati spiegano il bilancio", "Personagens animados explicam as vendas", "Een geanimeerde presentator legt de strategie uit",
        "Animowane postacie wyjaśniają budżet", "Animoitu hahmo kertoo yrityksen strategiasta"]
NOT_ASKS = ["Explain to kids how bees make honey", "A bedtime story about a brave fox", "Un cuento para niños sobre un zorro", "How bears hibernate", "explained by a fox",
            "An animated video explaining how people save money", "No animated characters please, explain inflation", "Sin personajes animados, por favor: la inflación",
            "Ohne Zeichentrickfiguren bitte", "Quarterly results for the team", "What kind of animal is a fox", "Erkläre Kindern die Bienen"]


@pytest.mark.parametrize("text", ASKS)
def test_words_that_ask_for_animated_characters(text):
    assert A.asks_animation(text), text


@pytest.mark.parametrize("text", NOT_ASKS)
def test_a_children_topic_a_story_or_an_animal_alone_never_asks(text):
    assert A.asks_animation(text) is None, text


def test_the_launcher_makes_the_words_a_cartoon_look_with_the_set_on_auto_and_never_a_topic(monkeypatch):
    import sf_launcher as sl
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), **CFG})
    got = sl.validate_options({"prompt": ASKS[0]})
    assert got["look"] == "cartoon" and got["cast_set"] == "auto" and got["anim_words"] is True
    for text in NOT_ASKS:
        got = sl.validate_options({"prompt": text})
        assert "look" not in got and "cast_set" not in got and "anim_words" not in got, text
    for chosen in ({"look": "real"}, {"look": "whiteboard"}, {"style": "real"}, {"ingredients": ["stock_video"]}):   # a chosen look is never overridden by words (R519)
        got = sl.validate_options({"prompt": ASKS[0], **chosen})
        assert got.get("look") != "cartoon" and "anim_words" not in got, chosen


def test_under_auto_a_children_topic_stays_real_and_the_engine_never_makes_a_cartoon_by_itself():
    from engine import art_direction
    knobs()
    for prompt, skills in (("Explain to kids how bees make honey", ["kids-family"]), ("A bedtime story about a fox", ["funny-light"]), ("How to run a sales meeting", ["finance-business"])):
        d = art_direction.decide(prompt, options={}, skill_ids=skills, minutes=1.0, language="en", ask=golden.fake_ask)
        assert d.look != "cartoon" and d.cast_set is None, prompt
    # the words path, through the engine: by "words", the set by the rule
    d = art_direction.decide(ASKS[0], options={"look": "cartoon", "cast_set": "auto", "anim_words": True}, skill_ids=["finance-business"], minutes=1.0, language="en", ask=golden.fake_ask)
    assert d.look == "cartoon" and d.by == "words" and d.cast_set == {"set": "presenters", "by": "auto", "why": "business", "evidence": "finance-business"} and d.cast == ["amara"]
    d = art_direction.decide(ASKS[1], options={"look": "cartoon", "cast_set": "auto", "anim_words": True}, skill_ids=["kids-family"], minutes=1.0, language="en", ask=golden.fake_ask)
    assert d.look == "cartoon" and d.cast_set["set"] == "cartoon" and d.cast_set["why"] == "children" and all(c in A.CARTOON_CAST for c in d.cast)
    # a serious kind of video stays real pictures even when the words ask (R323 safety, unchanged)
    d = art_direction.decide(ASKS[0], options={"look": "cartoon", "cast_set": "auto", "anim_words": True}, skill_ids=["news-explainer"], minutes=1.0, language="en", ask=golden.fake_ask)
    assert d.look == "real" and d.reason == "serious"


# ----------------------------------------------------------------------------- the Auto rule, every row
def rule(prompt, skills=(), lang="en", **o):
    return A.settle({"cast_set": "auto", **o}, [], prompt, list(skills), lang)


def test_row_1_an_explicit_set_or_the_characters_win_over_everything():
    assert A.settle({"cast_set": "presenters"}, [], "Explain to kids how bees make honey", ["kids-family"], "en") == {"set": "presenters", "by": "form", "why": "you"}
    assert A.settle({"cast_set": "cartoon"}, [], "Quarterly report for investors", ["finance-business"], "en") == {"set": "cartoon", "by": "form", "why": "you"}
    assert A.settle({"cast_set": "auto"}, ["fox"], "Quarterly report for investors", ["finance-business"], "en")["set"] == "cartoon"
    assert A.settle({"cast_set": "auto"}, ["amara"], "Explain to kids", ["kids-family"], "en") == {"set": "presenters", "by": "cast", "why": "characters"}


def test_row_2_children_win_over_business():
    assert rule("Explain money to kids", ["finance-business"]) ["why"] == "children"
    assert rule("Our quarterly report", ["kids-family", "finance-business"])["set"] == "cartoon"
    assert rule("Our quarterly report", brief={"audience": "children aged 6"})["why"] == "children"


def test_row_3_fun_or_story_win_over_business():
    assert rule("A fairy tale about a startup founder")["why"] == "story"
    assert rule("Sales tips", ["funny-light", "finance-business"])["why"] == "fun"
    assert rule("A funny take on sales meetings")["why"] == "fun"


def test_row_4_work_and_serious_topics_are_presenters():
    for sk in A.data()["skills"]["work"]:
        assert rule("Something", [sk]) == {"set": "presenters", "by": "auto", "why": "business", "evidence": sk}
    assert rule("How our team handles compliance")["set"] == "presenters"


def test_row_5_the_brief_tone_breaks_a_tie_and_nothing_is_cartoon():
    assert rule("Volcanoes", brief={"tone": "Serious and professional"})["why"] == "serious"
    assert rule("Volcanoes", brief={"tone": "Fun and playful"})["why"] == "fun"
    assert rule("Volcanoes") == {"set": "cartoon", "by": "auto", "why": "default"}


def test_presenters_without_the_humans_knob_is_cartoon():
    assert A.settle({"cast_set": "auto"}, [], "Sales tips", ["finance-business"], "en", humans_ok=False) == {"set": "cartoon", "by": "auto", "why": "presenters_not_available"}


LANG_CASES = {
    "en": (["Explain to kids how plants grow", "A bedtime story about the moon", "A funny cartoon about recycling"],
           ["Onboarding for new employees", "How our sales team works", "A quarterly report for investors"]),
    "es": (["Explica a los niños cómo crecen las plantas", "Un cuento sobre la luna", "Un video divertido sobre el reciclaje"],
           ["Incorporación de nuevos empleados", "Cómo trabaja nuestro equipo de ventas", "Un informe trimestral para inversores"]),
    "fr": (["Explique aux enfants comment poussent les plantes", "Un conte sur la lune", "Une vidéo amusante sur le recyclage"],
           ["La formation des nouveaux salariés", "Comment fonctionne notre équipe de ventes", "Un rapport pour les investisseurs"]),
    "de": (["Erkläre Kindern, wie Pflanzen wachsen", "Ein Märchen über den Mond", "Ein lustiges Video über Recycling"],
           ["Schulung für neue Mitarbeiter", "Wie unser Vertrieb arbeitet", "Ein Bericht für Investoren"]),
    "it": (["Spiega ai bambini come crescono le piante", "Una fiaba sulla luna", "Un video divertente sul riciclo"],
           ["La formazione dei nuovi dipendenti", "Come lavora la nostra squadra vendite", "Un rapporto per gli investitori"]),
    "pt": (["Explique às crianças como as plantas crescem", "Um conto sobre a lua", "Um vídeo engraçado sobre reciclagem"],
           ["Treinamento de novos funcionários", "Como funciona a nossa equipe de vendas", "Um relatório para investidores"]),
    "nl": (["Leg kinderen uit hoe planten groeien", "Een sprookje over de maan", "Een grappige video over recycling"],
           ["Training voor nieuwe medewerkers", "Hoe ons verkoopteam werkt", "Een rapport voor investeerders"]),
    "pl": (["Wyjaśnij dzieciom, jak rosną rośliny", "Bajka o księżycu", "Zabawny film o recyklingu"],
           ["Szkolenie nowych pracowników", "Jak działa nasz zespół sprzedaży", "Raport dla inwestorów"]),
    "fi": (["Selitä lapsille, miten kasvit kasvavat", "Iltasatu kuusta", "Hauska video kierrätyksestä"],
           ["Uusien työntekijöiden koulutus", "Miten myyntitiimimme toimii", "Raportti sijoittajille"]),
}


@pytest.mark.parametrize("lang", sorted(LANG_CASES))
def test_three_prompts_per_language_per_set(lang):
    cartoon, presenters = LANG_CASES[lang]
    for p in cartoon:
        got = rule(p, lang=lang)
        assert got["set"] == "cartoon" and got["why"] in ("children", "story", "fun"), (lang, p, got)
    for p in presenters:
        got = rule(p, lang=lang)
        assert got["set"] == "presenters" and got["why"] == "business", (lang, p, got)


@pytest.mark.parametrize("lang", ("ko", "ja"))
def test_korean_and_japanese_rely_on_the_kind_of_video(lang):
    assert rule("아이들을 위한 꿀벌 이야기" if lang == "ko" else "子ども向けのミツバチの話", ["kids-family"], lang)["set"] == "cartoon"
    assert rule("신입 사원 교육" if lang == "ko" else "新入社員研修", ["finance-business"], lang)["set"] == "presenters"
    assert rule("화산" if lang == "ko" else "火山", [], lang) == {"set": "cartoon", "by": "auto", "why": "default"}


def test_another_languages_list_is_never_read():
    """German 'kind' (child) is not English 'kind': only English and the request's own language are read."""
    assert rule("What kind of business model works")["set"] == "presenters"
    assert rule("Welches Geschäftsmodell passt zu einem Kind", lang="de")["why"] == "children"


# ----------------------------------------------------------------------------- old clients, drafts, edits: the set comes from the characters
@pytest.mark.parametrize("options,want", [
    ({"look": "cartoon"}, {"set": "cartoon", "by": "default", "why": "default"}),
    ({"look": "cartoon", "cast": ["amara"]}, {"set": "presenters", "by": "cast", "why": "characters"}),
    ({"look": "cartoon", "cast": ["kenji", "elena"]}, {"set": "presenters", "by": "cast", "why": "characters"}),
    ({"look": "cartoon", "cast": ["ines", "david"]}, {"set": "cartoon", "by": "cast", "why": "characters"}),
    ({"look": "cartoon", "cast": ["fox", "amara"]}, {"set": "cartoon", "by": "cast", "why": "characters"}),   # an old client's mixed cast: the first one decides
    ({"presenter": "kenji"}, {"set": "presenters", "by": "cast", "why": "characters"}),
    ({"style": "cartoon"}, {"set": "cartoon", "by": "default", "why": "default"}),
])
def test_the_set_is_derived_for_old_clients_drafts_and_edits(options, want):
    from engine import art_direction
    knobs()
    d = art_direction.decide("How to run a good sales meeting with a new client", options={**options, "aspect": "16:9"}, skill_ids=["finance-business"], minutes=1.0, language="en", ask=golden.fake_ask)
    assert d.look == "cartoon" and d.cast_set == want
    assert d.summary()["cast_set"] == want


def test_the_launcher_validates_the_set(monkeypatch):
    import sf_launcher as sl
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), **CFG})
    assert sl.validate_options({"look": "cartoon", "cast_set": "presenters"})["cast_set"] == "presenters"
    assert sl.validate_options({"cast_set": "cartoon"}) == {**sl.validate_options({"cast_set": "cartoon"}), "look": "cartoon", "cast_set": "cartoon"}   # choosing a set IS choosing the cartoon look
    assert sl.validate_options({"look": "cartoon", "cast": ["amara"], "cast_set": "presenters"})["cast"] == ["amara"]
    assert sl.validate_options({"look": "cartoon", "cast": ["fox", "amara"]})["cast"] == ["fox", "amara"]        # an old client (no cast_set): kept as it is
    for bad in ({"look": "cartoon", "cast_set": "office"}, {"look": "real", "cast_set": "cartoon"}, {"look": "cartoon", "cast": ["fox"], "cast_set": "presenters"},
                {"look": "cartoon", "cast": ["fox", "amara"], "cast_set": "cartoon"}, {"look": "cartoon", "cast_set": 3}):
        with pytest.raises(sl.BadRequest):
            sl.validate_options(bad)
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), **CFG, "presenter_humans_on": False})
    with pytest.raises(sl.BadRequest):
        sl.validate_options({"look": "cartoon", "cast_set": "presenters"})                                       # the humans are hidden: the set is not offered


def test_the_set_is_price_token_neutral(monkeypatch):
    """No credit change (R358 checked): both sets are the cartoon look, the same render path. The price class, the quote and the duplicate fingerprint's look are the same."""
    import quote_api
    import sf_launcher as sl
    from common import price_floor
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**plans.clean_config({}), **CFG, "price_floor_on": True})
    cfg = {**plans.clean_config({}), "price_floor_on": True}
    a = sl.validate_options({"look": "cartoon", "cast_set": "cartoon"})
    b = sl.validate_options({"look": "cartoon", "cast_set": "presenters"})
    w = sl.validate_options({"prompt": ASKS[0]})
    classes = {price_floor.class_for_request("x", o, cfg) for o in (a, b, w, {"look": "cartoon"})}
    assert len(classes) == 1
    look = classes.pop()
    assert quote_api.price_of(1.0, "1080p", None, cfg, look=look) == quote_api.price_of(1.0, "1080p", None, cfg, look=look)
    assert "cast_set" not in open(quote_api.__file__, encoding="utf-8").read()


# ----------------------------------------------------------------------------- the two worlds never mix under Automatic
PAIR_PROMPTS = [p for _, p, _, _ in golden.PROMPTS]


@pytest.mark.parametrize("aspect", ("16:9", "9:16", "1:1", "4:5"))
def test_automatic_never_mixes_the_worlds(aspect):
    from engine import art_direction
    knobs()
    for name, prompt, skills, lang in golden.PROMPTS:
        for opts in ({"look": "cartoon", "cast_set": "cartoon"}, {"look": "cartoon", "cast": ["fox"]}, {"look": "cartoon", "cast": ["owl", "bear", "cat"]}, {"look": "cartoon", "cast": ["ines"]},
                     {"look": "cartoon", "cast_set": "presenters"}, {"look": "cartoon", "cast": ["amara"]}, {"look": "cartoon", "cast": ["kenji", "elena", "samuel"]}):
            o = {**opts, "aspect": aspect}
            d = art_direction.decide(prompt, options=o, skill_ids=skills, minutes=1.0, language=lang, ask=golden.fake_ask)
            v, _w, _p = art_direction.policies(d, prompt, options=o, skill_ids=skills, minutes=1.0, expected_beats=8, language=lang, vector_search=golden.fake_search, ask=golden.fake_ask)
            s = d.set_id()
            assert s in A.SETS and all(A.set_of(c) == s for c in d.cast), (name, opts, d.cast)
            assert v.backdrop_ids() and all(A.in_set(i, s) for i in v.backdrop_ids()), (name, opts, aspect, v.backdrop_ids())
            assert all(A.in_set(c["id"], s) for c in v.candidates), (name, opts, [c["id"] for c in v.candidates])
            if s == "presenters":
                assert all(A.is_room_scene(i) for i in v.backdrop_ids())


def test_the_topic_chooses_the_room():
    assert A.rooms_for("Entrepreneurs explain their formula for a successful startup")[0] == "coworking_loft"
    assert A.rooms_for("How to run a good sales meeting with a new client")[0] == "meeting_glass"
    assert A.rooms_for("Working from home without burning out")[0] == "home_office_cosy"
    assert A.rooms_for("Onboarding for new employees")[0] == "office_bright"
    assert A.rooms_for("Volcanoes")[0] == "studio_neutral"
    assert sorted(A.rooms_for("x")) == sorted(sb.BACKDROPS)


def test_an_explicit_background_is_kept_even_across_the_worlds():
    """R519: an old draft that saved an office with an animal keeps it; the new picker no longer offers that pair."""
    from engine import art_direction
    knobs()
    o = {"look": "cartoon", "cast": ["fox"], "aspect": "16:9", "backdrop": {"id": "meeting_glass", "scene": "meeting_glass_16x9"}}
    d = art_direction.decide("Explain to kids how bees make honey", options=o, skill_ids=["kids-family"], minutes=1.0, language="en", ask=golden.fake_ask)
    v, _w, _p = art_direction.policies(d, "Explain to kids how bees make honey", options=o, skill_ids=["kids-family"], minutes=1.0, expected_beats=8, vector_search=golden.fake_search, ask=golden.fake_ask)
    assert v.backdrop_ids() == ["meeting_glass_16x9"]


def test_a_lone_presenter_gets_a_partner_from_the_same_set():
    from engine import art_direction
    knobs()
    assert art_direction.fill_cast(["amara"], 2, "x", [], "en") == ["amara", "daniel"]
    assert art_direction.fill_cast(["amara"], 3, "x", [], "en") == ["amara", "daniel", "kenji"]
    assert art_direction.fill_cast(["samuel"], 2, "x", [], "en") == ["samuel", "amara"]
    assert art_direction.fill_cast([], 2, "Research on sleep", [], "en", cast_set="presenters") == ["elena", "kenji"]
    assert art_direction.fill_cast(["fox"], 2, "x", [], "en") == ["fox", "owl"]
    assert art_direction.fill_cast(["ines"], 2, "x", [], "en") == ["ines", "david"]
    assert art_direction.fill_cast(["fox", "amara"], 3, "x", [], "en") == ["fox", "amara", "owl"]   # an explicit mixed cast stays as picked
    ai_knobs.set({"presenter_humans_on": True})
    assert art_direction.fill_cast(["amara"], 2, "x", [], "en") == ["amara", "ines"]                # knob off: today's pairing, unchanged


def test_a_conversation_of_presenters_from_the_rule():
    from engine import art_direction
    knobs()
    d = art_direction.decide("Two animated presenters discuss how to run a sales meeting", options={"look": "cartoon", "cast_set": "auto", "anim_words": True, "aspect": "16:9"},
                             skill_ids=["finance-business"], minutes=1.0, language="en", ask=golden.fake_ask)
    assert d.conversation and d.cast == ["amara", "daniel"] and d.by == "words"


# ----------------------------------------------------------------------------- the drawn places of the Background picker
@pytest.mark.parametrize("place", A.PLACE_ORDER)
def test_every_drawn_place_holds_one_to_three_characters_in_its_shapes(place):
    from engine import stand_zone, vector_policy
    items = {it["id"]: it for it in vc.load_index(hidden=True)["items"]}
    assert A.place_aspects(place)
    for aspect in A.place_aspects(place):
        scene = A.place_scene(place, aspect)
        it = items[scene]
        assert not it.get("disabled") and not it.get("knob") and not (vector_policy.HELD_BACK_MOTION & set(it.get("motion") or []))
        assert A.in_set(scene, "cartoon") and not A.is_room_scene(scene)
        for n in (1, 2, 3):
            assert stand_zone.holds(scene, aspect, n), (place, aspect, n)


def test_the_shape_families_are_the_engines():
    from engine import vector_policy
    assert A.SCENE_SHAPE == vector_policy.SCENE_SHAPE


def test_a_drawn_place_is_a_cartoon_choice_behind_the_knob(monkeypatch):
    assert sb.parse({"backdrop": "forest", "look": "cartoon"}, CFG) == {"backdrop": {"id": "forest"}}
    assert sb.parse({"backdrop": {"id": "harbour"}, "cast": ["fox"]}, CFG) == {"backdrop": {"id": "harbour"}}
    with pytest.raises(sb.Invalid, match="only for the look 'cartoon'"):
        sb.parse({"backdrop": "forest", "look": "real"}, CFG)
    with pytest.raises(sb.Invalid) as off:
        sb.parse({"backdrop": "forest", "look": "cartoon"}, {"stage_background_on": True})
    assert str(off.value).startswith("'backdrop' must be one of: auto, office_bright")      # knob off: the same answer as before
    assert set(A.PLACES) <= set(creative_brief.FIELDS["backdrop"])


@pytest.mark.parametrize("aspect", ("16:9", "9:16", "1:1", "4:5"))
def test_a_drawn_place_resolves_to_its_scene_or_says_it_is_not_drawn_for_the_shape(aspect):
    from engine import stage_backdrop as S
    for place in A.PLACE_ORDER:
        got = S.prepare({"id": place}, aspect=aspect, prefix="", user_id="u", get=None, put=None)
        if A.place_scene(place, aspect):
            assert got == {"id": place, "kind": "backdrop", "scene": A.place_scene(place, aspect)}
        else:
            assert got == {"id": place, "kind": "auto", "reason": "backdrop_not_in_shape"}
    assert delivery.line({"field": "backdrop", "status": "adapted", "reason": "backdrop_not_in_shape"}, "es").startswith("El lugar que elegiste")


def test_a_picked_drawn_place_is_where_the_cartoon_stands():
    from engine import art_direction
    knobs()
    o = {"look": "cartoon", "cast": ["fox", "owl"], "aspect": "9:16", "backdrop": {"id": "harbour", "scene": "tall_harbour_quay"}}
    d = art_direction.decide("Why the ocean is salty", options=o, skill_ids=["kids-family"], minutes=1.0, language="en", ask=golden.fake_ask)
    v, _w, _p = art_direction.policies(d, "Why the ocean is salty", options=o, skill_ids=["kids-family"], minutes=1.0, expected_beats=8, vector_search=golden.fake_search, ask=golden.fake_ask)
    assert v.backdrop_ids() == ["tall_harbour_quay"]


def test_the_thumbnails_file_has_a_jpeg_per_place_and_shape():
    th = A.place_thumbs()
    for place in A.PLACE_ORDER:
        for aspect in A.place_aspects(place):
            uri = th[place][aspect]
            im = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
            w, h = (int(x) for x in aspect.split(":"))
            assert uri.startswith("data:image/jpeg;base64,") and abs(im.width / im.height - w / h) < 0.03 and max(im.size) == 160
        assert set(th["_kind"][place]) == set(A.place_aspects(place)) and set(th["_kind"][place].values()) <= {"picture", "palette"}
    shown = {p: A.shown_aspects(p) for p in A.PLACE_ORDER}
    assert sum(1 for p in shown if set(shown[p]) & {"9:16", "4:5"}) >= 8      # about eight drawn places per shape (doc 5.2); landscape fills up when the packages are on hand
    assert sum(1 for p in shown if set(shown[p]) & {"16:9", "1:1"}) >= 5


# ----------------------------------------------------------------------------- capabilities
def _looks(loc="en", humans=True):
    from capabilities_api import presenter
    cast = presenter(loc, True, list(A.PRESENTERS_CAST) if humans else [])["cast"]
    f = {"cartoon": True, "whiteboard": True, "presenters": True, "bg_animated": False, "bg_loops": False}
    looks = look_choice.capabilities(loc, cast, f=f, aspects=["16:9", "9:16", "1:1", "4:5"], plan_max_seconds=600.0)
    looks["backdrop"] = sb.capabilities(loc, CFG)
    return looks


def test_the_capabilities_shape():
    looks = _looks()
    before = json.loads(json.dumps(looks))
    A.decorate(looks, "en", CFG)
    sets = looks["sets"]
    assert sets["param"] == "cast_set" and sets["look"] == "cartoon" and [o["id"] for o in sets["options"]] == ["cartoon", "presenters"]
    cartoon, presenters = sets["options"]
    assert (cartoon["label"], presenters["label"]) == ("Cartoon", "Presenters")
    assert presenters["note"] == "Animated people explain it: for work, training and serious topics"
    assert cartoon["cast"] == list(A.CARTOON_CAST) and cartoon["cast"][:6] == list(A.ANIMALS) and presenters["cast"] == list(A.PRESENTERS_CAST)
    assert cartoon["cast_set"] == "cartoon" and presenters["cast_set"] == "presenters" and presenters["available"] is True
    groups = looks["cast"]["sets"]
    assert [g["id"] for g in groups] == ["cartoon", "presenters"] and groups[0]["members"] == list(A.CARTOON_CAST) and groups[1]["members"] == list(A.PRESENTERS_CAST)
    assert all(m["set"] == A.set_of(m["id"]) for m in looks["cast"]["members"])
    by = looks["backdrop"]["by_set"]
    assert by["cartoon"]["auto"]["note"] == "Automatic: we choose a drawn place that fits the topic." and by["cartoon"]["custom"] is None
    assert [o["id"] for o in by["presenters"]["options"]] == list(sb.BACKDROPS) and by["presenters"]["custom"] == looks["backdrop"]["custom"]
    assert {o["id"] for o in by["cartoon"]["options"]} <= set(A.PLACES) and len(by["cartoon"]["options"]) >= 8
    for o in by["cartoon"]["options"]:
        assert o["aspects"] and set(o["thumbnails"]) == set(o["aspects"]) and o["label"]
    assert looks["backdrop"]["options"] == before["backdrop"]["options"]                 # the flat list an older app reads: the five rooms, unchanged
    assert next(o for o in looks["look"]["options"] if o["id"] == "cartoon")["label"] == "Cartoon"


def test_the_capabilities_without_the_humans_offer_cartoon_only():
    looks = _looks(humans=False)
    A.decorate(looks, "es", {**CFG, "presenter_humans_on": False})
    assert looks["sets"]["options"][1]["available"] is False and looks["sets"]["options"][1]["cast"] == []
    assert looks["sets"]["options"][0]["label"] == "Dibujos animados" and looks["sets"]["options"][1]["label"] == "Presentadores"


def test_the_capabilities_handler_adds_the_sets_only_with_the_knob(monkeypatch):
    import capabilities_api
    src = open(capabilities_api.__file__, encoding="utf-8").read()
    assert "if animation_sets.enabled(cfg_sets):" in src and "animation_sets.decorate(body[\"looks\"], loc, cfg_sets)" in src


@pytest.mark.parametrize("loc", ("en", "es", "ko", "ja"))
def test_every_new_string_exists_in_the_four_languages_of_the_apps(loc):
    keys = [k for k in i18n.EN if k.startswith("cap.set.") or k.startswith("cap.place.")]
    assert len(keys) == 12 + len(A.PLACES)
    cat = i18n.CATALOG[loc]
    assert all(cat.get(k) for k in keys), [k for k in keys if not cat.get(k)]
    assert set(A.PLACES) == {k.split(".")[-1] for k in keys if k.startswith("cap.place.")}


# ----------------------------------------------------------------------------- the brief and the record
def test_the_brief_says_the_words_asked_for_the_animation():
    creative_brief.use(True)
    try:
        b = creative_brief.resolve(ASKS[0], {"look": "cartoon", "cast_set": "auto", "anim_words": True})
        assert b["fields"]["look"]["source"] == "words" and b["fields"]["look"]["status"] == "applied"
        b = creative_brief.resolve("Cartoon characters, please", {})
        assert b["fields"]["look"]["status"] == "not_available"          # without the launcher's mark: R323 as before
    finally:
        creative_brief.use(None)


@pytest.mark.parametrize("loc,want", [
    ("en", "Look: Presenters (chosen automatically because the topic is business)."),
    ("es", "Estilo: Presentadores (elegido automáticamente porque el tema es de negocios)."),
    ("ko", "스타일: 발표자 (주제가 비즈니스여서 자동으로 선택했어요)."),
    ("ja", "スタイル: プレゼンター（トピックがビジネスのため自動で選択）。"),
])
def test_the_record_line_when_auto_picked_between_the_two_sets(loc, want):
    look = {"chosen": "cartoon", "applied": "cartoon", "recipe": "presenter", "by": "words", "why": "x", "reason": None, "cast": ["amara"], "extras": [],
            "cast_set": {"set": "presenters", "by": "auto", "why": "business"}}
    rec = delivery.from_request({"look": "cartoon", "cast_set": "auto"}, {"beats": []}, {"look": look})
    looks = [e for e in rec if e["field"] == "look"]
    assert len(looks) == 1 and delivery.line(looks[0], loc) == want
    view = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(rec)}, loc)
    row = next(r for r in view["delivery"] if r["field"] == "look")
    assert row["line"] == want and row["title"]


def test_no_record_line_when_the_set_was_chosen_or_derived():
    for cs in ({"set": "presenters", "by": "form", "why": "you"}, {"set": "presenters", "by": "cast", "why": "characters"}, {"set": "cartoon", "by": "default", "why": "default"}):
        look = {"chosen": "cartoon", "applied": "cartoon", "recipe": "presenter", "by": "you", "why": "x", "reason": None, "cast": ["amara"], "extras": [], "cast_set": cs}
        rec = delivery.from_request({"look": "cartoon"}, {"beats": []}, {"look": look})
        assert [e.get("reason") for e in rec if e["field"] == "look"] == [None]
    look = {"chosen": "cartoon", "applied": "real", "recipe": "footage", "by": "words", "why": "x", "reason": "serious", "cast": [], "extras": [],
            "cast_set": {"set": "presenters", "by": "auto", "why": "business"}}
    rec = delivery.from_request({"look": "cartoon"}, {"beats": []}, {"look": look})
    assert [e.get("reason") for e in rec if e["field"] == "look"] == ["look_serious"]


def test_the_plan_step_passes_the_two_fields_only_when_the_request_has_them():
    src = open(os.path.join(ROOT, "lambdas", "engine", "handlers", "plan_handler.py"), encoding="utf-8").read()
    assert '**{k: event[k] for k in ("cast_set", "anim_words") if k in event}' in src
