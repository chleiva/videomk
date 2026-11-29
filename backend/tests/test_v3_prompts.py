"""WP1 of Engine v3: the prompt text of the planner (engine/v3/prompts/, docs/ENGINE_V3_PROMPTS.md, docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.2 and 7).

Everything here is deterministic: no model, no network, no spend. The prompts are pure functions, so the budgets, the one-rule-once lint, the registry drift check and the
rule-move table are plain assertions on strings."""
import ast
import hashlib
import json
import os
import re
from itertools import product

import pytest

from engine import library, plan as plan_mod, skills as skills_mod
from engine.llm import CACHE_BREAK
from engine.scenes import ELEMENTS, SCENE_TYPES
from engine.v3 import prompts as P
from engine.v3.prompts import assemble, genres, menu as menu_mod, music as music_mod, snippets, specs, whiteboard as wb_mod
from engine.v3.prompts.case import Case

HERE = os.path.dirname(__file__)
LAMBDAS = os.path.abspath(os.path.join(HERE, "..", "lambdas"))
DOC = os.path.abspath(os.path.join(HERE, "..", "..", "docs", "ENGINE_V3_PROMPTS.md"))
TRACKS = library.clean_catalog(json.load(open(os.path.join(HERE, "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf-8")))

CORE_BUDGET = 7000          # review section 4.2
S1_BUDGET = 12000           # review section 4.2: core + menu + look + genre + format, without the grounding notes
PROPS_BUDGET = 10000        # review section 4.1: the props stage

# ---------------------------------------------------------------------------------------------- six sample scenarios (the same six as the review's measurements)
SCENARIOS = {
    "en_3min_real": dict(topic="How vaccines work", minutes=3.0, case=Case(), skill_ids=["explainer-education"], options={}),
    "tiktok_30s": dict(topic="Why cats purr", minutes=0.5, case=Case(aspect="9:16", short=True), skill_ids=["science-wonder"], options={"aspect": "9:16", "platform": "tiktok"}),
    "staged_12min": dict(topic="The history of the Roman Empire", minutes=12.0, case=Case(), skill_ids=["history-story"], options={}),
    "whiteboard_1min": dict(topic="How compound interest works", minutes=1.0, case=Case(look="whiteboard", aspect="9:16"), skill_ids=["finance-business"], options={"aspect": "9:16"}),
    "cartoon_2min": dict(topic="Why the sky is blue, explained by a fox", minutes=2.0, case=Case(look="cartoon", cast=("fox",)), skill_ids=["science-wonder"], options={}),
    "es_3min": dict(topic="Cómo funcionan las vacunas", minutes=3.0, case=Case(language="es"), skill_ids=["explainer-education"], options={}, language="es", region="ES"),
}
# What the v2 director sent for the same six (system + user characters, measured offline with fake model callables, QA flags on, 40 tracks): docs/ENGINE_V3_PROMPTS.md.
V2_CHARS = {"en_3min_real": 47055, "tiktok_30s": 48719, "staged_12min": 48355, "whiteboard_1min": 58555, "cartoon_2min": 48407, "es_3min": 46977}
# The most the v3 beat-sheet call may be (system + user, no notes), per scenario: today's size plus a little room. Raising one is a decision, not a side effect.
S1_MAX = {"en_3min_real": 11500, "tiktok_30s": 10900, "staged_12min": 11700, "whiteboard_1min": 9100, "cartoon_2min": 9000, "es_3min": 11700}


def render(name, **over):
    kw = dict(SCENARIOS[name])
    kw.update(over)
    topic, minutes, case = kw.pop("topic"), kw.pop("minutes"), kw.pop("case")
    return assemble.beat_sheet_prompt(topic, kw.pop("notes", ""), minutes, case, **kw)


def text_of(r):
    return r.system.replace(CACHE_BREAK, "\n") + "\n" + r.user


# ---------------------------------------------------------------------------------------------- budgets
def test_the_core_prompt_is_static_and_within_its_budget():
    assert len(P.CORE_PROMPT) <= CORE_BUDGET and P.core_prompt() == P.CORE_PROMPT
    # static: the same for every request, look, language, length (its prefix is cached), so nothing in it is a template field
    assert "{language}" not in P.CORE_PROMPT and not re.search(r"\{[a-z_]+\}", P.CORE_PROMPT)
    systems = {name: render(name).system.split(CACHE_BREAK)[0] for name in SCENARIOS}
    assert all(s.startswith(P.CORE_PROMPT) for s in systems.values())


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_each_scenario_prompt_is_within_its_budget_and_far_below_v2(name):
    r = render(name)
    assert r.chars <= S1_MAX[name] <= S1_BUDGET, (name, r.chars, r.parts)
    assert r.chars <= 0.30 * V2_CHARS[name], (name, r.chars, V2_CHARS[name])
    assert CACHE_BREAK in r.system and r.system.count(CACHE_BREAK) == 1 and CACHE_BREAK not in r.user


def test_the_prefix_is_the_same_for_two_requests_of_one_look_and_differs_across_looks():
    a = render("en_3min_real").system.split(CACHE_BREAK)[0]
    b = render("en_3min_real", topic="Why we sleep", minutes=8.0, language="fr", region="FR", skill_ids=["health-wellbeing"], notes="some notes").system.split(CACHE_BREAK)[0]
    assert a == b
    assert render("whiteboard_1min").system.split(CACHE_BREAK)[0] != a


@pytest.mark.parametrize("look,aspect,minutes,language", list(product(("real", "whiteboard", "cartoon"), ("16:9", "9:16"), (0.5, 3.0, 12.0), ("en", "es", "fr"))))
def test_every_look_format_length_language_stays_within_the_beat_sheet_budget(look, aspect, minutes, language):
    case = Case(look=look, aspect=aspect, short=minutes < 1, language=language, cast=("fox",) if look == "cartoon" else ())
    r = assemble.beat_sheet_prompt("How tides work", "", minutes, case, language=language, skill_ids=["science-wonder"], options={"aspect": aspect, "platform": "youtube"})
    assert r.chars <= S1_BUDGET, (look, aspect, minutes, language, r.parts)


def test_a_conversation_and_own_photos_and_clips_still_fit():
    story = {"story": "Two days in Lisbon", "voice": "first_person", "tone": "warm", "unused": [], "chapters": [
        {"title": "Day 1", "summary": "arrival", "moments": [{"photos": ["P1"], "role": "opener", "note": "the tram"}, {"photos": ["P2", "P3"], "layout": "sequence", "role": "detail", "note": "the river"}]}]}
    photos = [{"id": f"P{i}", "caption": f"photo {i}", "orientation": "landscape"} for i in (1, 2, 3)]
    r = assemble.beat_sheet_prompt("Our trip to Lisbon", "", 2.0, Case(photos=True), photos=photos, story=story, skill_ids=["photo-memories"])
    assert "P2, P3" in r.user and "MOMENTS" in r.user and r.chars <= 15000
    assets = [{"id": "V1", "w": 1920, "h": 1080, "duration": 4.2, "audio": False, "summary": "waves on a beach", "lines": ["waves", "foam"]}]
    r2 = assemble.beat_sheet_prompt("A day at the beach", "", 1.0, Case(video_clips=True), video_assets=assets, frame={"aspect": "16:9"})
    assert "<<<CLIP V1" in r2.user and "waves on a beach" in r2.user
    r3 = assemble.beat_sheet_prompt("Why cats purr", "", 2.0, Case(look="cartoon", cast=("fox", "owl"), conversation=True), skill_ids=["science-wonder"])
    assert "THIS VIDEO IS A CONVERSATION" in r3.system and "\"voices\"" not in r3.user and r3.chars <= S1_BUDGET


def test_the_whiteboard_video_prompt_has_no_scene_spec_list_and_no_board_syntax():
    r = render("whiteboard_1min")
    body = text_of(r)
    assert r.scene_types == ["whiteboard"]
    for name in set(ELEMENTS) | set(menu_mod.PLAIN):
        if name != "whiteboard":
            assert f"- {name}:" not in body.split("SCENE TYPES.")[1] and f"- {name}: {{" not in body, name   # not as a menu line, not as a props spec
    assert "bar_race" not in body and "photo_collage" not in body and "kinetic_text" not in body
    assert "SCENE TYPES. This whole video is in one look" in body and "- whiteboard:" in body
    assert "zone" not in body.lower() and "`say`" not in body and "top-row" not in body   # the item syntax is the board pass's, not the beat sheet's
    assert "WHITEBOARD VIDEO" in body
    # the 40-type list is also absent from the props step: a whiteboard video has none (the board pass replaces it)
    assert specs.type_spec("whiteboard") == ""


def test_the_board_pass_is_only_for_whiteboards_and_smaller_than_v2s_whiteboard_block():
    for name in ("en_3min_real", "tiktok_30s", "cartoon_2min", "es_3min"):
        t = text_of(render(name))
        assert "top-row" not in t and "WHITEBOARD" not in t and "Drawing ids" not in t
    wide, tall = wb_mod.board_pass_system("16:9", "    nature: sun"), wb_mod.board_pass_system("9:16", "    nature: sun")
    assert len(wide) < 6500 and len(tall) < 6600
    assert "THIS VIDEO IS TALL" in tall and "THIS VIDEO IS TALL" not in wide and "The board is wide" in wide
    assert "KEY OBJECTS FIRST" in wb_mod.board_pass_system("16:9", "", new_drawings=2) and "KEY OBJECTS FIRST" not in wide
    patch = wb_mod.board_pass_system("16:9", "", patch=True)
    assert patch.startswith(wb_mod.ROLE) and "failed a check" in patch and "failed a check" not in wide


def test_the_props_prompt_has_only_the_chosen_types_and_fits():
    chosen = ["title", "image", "gallery", "clip", "chart", "bullets", "stat", "timeline", "map", "steps"]
    t = specs.props_system(chosen, Case())
    assert len(t) <= PROPS_BUDGET
    present = set(re.findall(r"^- ([a-z_]+):", t, re.M))
    assert present == set(chosen)
    assert "bar_race" not in t and "equation" not in t and "photo_collage" not in t
    # the language rule for search words is only for languages other than English and Spanish
    assert "write those in English" not in specs.props_system(["image"], Case(language="en")) and "write those in English" in specs.props_system(["image"], Case(language="fr"))
    everything = specs.props_system(menu_mod.allowed_scene_types(Case(photos=True)), Case(photos=True))
    assert len(everything) <= 22000   # even all 39 types together are less than v2's 22,500 spec block
    assert specs.props_system(["vector_scene"], Case(look="cartoon", cartoon_scenes=True), vector_candidates=[{"id": "v-1", "title": "Meadow", "category": "nature", "mood": "calm"}]).count("v-1: Meadow") == 1


def test_the_music_prompt_is_small_apart_from_the_catalogue():
    s = music_mod.music_system(TRACKS)
    assert len(s) - len(music_mod.compact_catalogue(TRACKS)) < 1500
    assert len(music_mod.compact_catalogue(TRACKS)) <= len(library.prompt_list(TRACKS))
    u = music_mod.music_user("How vaccines work", "calm", 3.0, [{"beat": 1, "title": "Why"}, {"beat": 9, "title": "How"}], pauses=[5], hint=genres.music_hint(["explainer-education"]), recent=["calm-pad-dawn"])
    assert "beat 9: How" in u and "Pause beats: 5" in u and "calm, curious, light" in u and "calm-pad-dawn" in u


# ---------------------------------------------------------------------------------------------- the one-rule-once lint
def _sentences(text):
    out = []
    for chunk in re.split(r"(?<=[.!?:;])\s+|\n+", text):
        words = re.findall(r"[a-z0-9']+", chunk.lower())
        if len(words) >= 6:
            out.append(" ".join(words))
    return out


def duplicate_rule_sentences(text):
    """Sentences (6 words or more, after lower-casing and dropping punctuation) that occur twice in a prompt: one rule said twice."""
    seen, dups = set(), []
    for s in _sentences(text):
        if s in seen:
            dups.append(s)
        seen.add(s)
    return dups


# key phrases of the rules the v2 prompt repeated (review F6): at most this many occurrences in a whole rendered prompt
PHRASE_LIMITS = {"twice in a row": 1, "in this video": 2, "hook": 4, "welcome": 1, "takeaway": 3, "grounding notes": 3, "in the order": 2, "never invent": 1, "exclamation": 1}


def test_the_lint_flags_a_repeated_rule():
    assert duplicate_rule_sentences("Never use the same scene type more than twice in a row. Open with a hook. Never use the same scene type more than twice in a row.")
    assert not duplicate_rule_sentences("Open with a hook in the very first beat. End with one plain takeaway sentence.")


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_no_rule_is_said_twice_in_a_rendered_prompt(name):
    t = text_of(render(name))
    assert duplicate_rule_sentences(t) == []
    low = t.lower()
    for phrase, limit in PHRASE_LIMITS.items():
        assert low.count(phrase) <= limit, (name, phrase, low.count(phrase))


def test_no_rule_is_said_twice_in_the_other_prompts():
    for text in (P.CORE_PROMPT, wb_mod.board_pass_system("9:16", "x", new_drawings=2, patch=True), music_mod.music_system(TRACKS).replace(music_mod.compact_catalogue(TRACKS), ""),
                 specs.HEADER, snippets.voices_snippet("en", "US"), snippets.dialogue_snippet("en"), snippets.look_snippet(Case(look="cartoon", board=True)), menu_mod.scene_menu(Case(photos=True))):
        assert duplicate_rule_sentences(text) == []
    for gid in genres.genre_ids():
        assert duplicate_rule_sentences(genres.genre_guide([gid], Case(), visual_topic=True)) == [], gid


def test_the_hook_the_ending_and_the_grounding_are_each_said_once_in_the_core():
    low = P.CORE_PROMPT.lower()
    assert low.count("- hook:") == 1 and low.count("- ending:") == 1 and low.count("every number, date, name") == 1
    assert low.count("never a greeting") == 1 and low.count("twice in a row") == 1
    assert low.count("order shown") == 1


# ---------------------------------------------------------------------------------------------- the contradictions of review section 2
def test_music_has_one_answer_shape_and_it_is_the_one_the_code_consumes():
    assert '"music"' not in P.CORE_PROMPT and "energy" not in P.CORE_PROMPT and '"track"' not in P.CORE_PROMPT   # the beat sheet does not choose music at all: no `style`/`energy` shape, no `track` shape
    s = music_mod.SYSTEM
    assert '"style"' not in s and '"energy"' not in s and '"track"' in s and '"changes"' in s and '"beat"' in s
    ids = {t["id"] for t in TRACKS}
    a, b = sorted(ids)[:2]
    good = json.dumps({"track": a, "changes": [{"beat": 6, "track": b}, {"beat": 99, "track": b}, {"beat": 7, "track": "no-such-track"}]})
    assert music_mod.parse_music_answer("Here you go: " + good, 12, ids) == {"track": a, "changes": [{"beat": 6, "track": b}]}   # what plan.sanitize_music keeps
    assert music_mod.parse_music_answer('{"style": "ambient", "energy": 3}', 12, ids) is None                                       # the old shape is not understood by anything
    assert music_mod.parse_music_answer("no json", 12, ids) is None
    from engine import music as music_resolve
    assert music_resolve.resolve(plan_mod.sanitize_music(json.loads(good), 12, ids), [0.0] * 5 + [40.0] + [50.0] * 10, 90.0)["segments"][1] == {"start": 40.0, "track": b}


def test_the_first_beat_is_never_a_title_or_chapter_card_and_no_registry_text_says_otherwise():
    assert "never a title or chapter card" in P.CORE_PROMPT
    for case in (Case(), Case(photos=True)):
        t = menu_mod.scene_menu(case)
        assert "never the first" not in t.lower().replace("never the first or the last", "")   # only the cartoon backdrop has an opening rule, and it is for a different type
    assert "first scene" not in specs.type_spec("chapter_card").lower()
    assert "use title" not in specs.type_spec("chapter_card").lower()
    for name, (old, new) in specs.FIXES.items():   # the fix still applies to the registry text (else the registry changed: re-read the fix)
        assert old in ELEMENTS[name].doc, name


def test_rounding_ending_clip_share_and_pauses_are_resolved_not_copied():
    # numbers: one rule, rounded unless the exact figure is on screen or is the point (v2 said "round" and "never round a figure")
    assert P.CORE_PROMPT.lower().count("rounded when the exact figure is not the point") == 1
    # ending: one rule (v2: "no slogan that only restates" against "end on one line the viewer can repeat" against "restate the one idea")
    assert "not a slogan that only repeats the point" in P.CORE_PROMPT and "repeat" not in genres.genre_guide(["explainer-education"]).lower().replace("repeats", "")
    # clip share: said only with the visual-topic guide (v2: one beat in three / up to 45 % / sparingly / nearly every beat)
    for name in ("en_3min_real", "es_3min"):
        t = text_of(render(name))
        assert "one beat in three" not in t or "VISUAL TOPIC" in t
        assert "45" not in t and "nearly every beat" not in t
    assert "VISUAL TOPIC" in text_of(render("staged_12min")) and "VISUAL TOPIC" not in text_of(render("en_3min_real"))
    assert "VISUAL TOPIC" in text_of(render("en_3min_real", visual_topic=True))
    # pauses: one line in the core, the numbers per kind of video with the guide of that kind
    assert P.CORE_PROMPT.count("pause") >= 2 and "one beat in three" not in P.CORE_PROMPT
    assert "one beat in three" in genres.genre_guide(["photo-memories"]) or "up to one beat in three" in genres.genre_guide(["photo-memories"])


def test_the_cartoon_look_replaces_the_greeting_rule_explicitly():
    t = text_of(render("cartoon_2min"))
    assert "Never a greeting" in t and "This look replaces the rule against greetings" in t
    assert "Never a greeting" in text_of(render("en_3min_real")) and "replaces the rule against greetings" not in text_of(render("en_3min_real"))


# ---------------------------------------------------------------------------------------------- the menu, the registry, the schema enum
def test_every_scene_type_the_registry_offers_has_a_menu_line_and_a_spec():
    offered = {n for n, e in ELEMENTS.items() if not e.hidden}
    menu_ids = set(menu_mod.SPECIAL) | set(menu_mod.PHOTO_TYPES)
    assert offered == menu_ids, (sorted(offered - menu_ids), sorted(menu_ids - offered))
    assert set(menu_mod.PLAIN) == {"title", "bullets", "diagram", "chart", "timeline", "stat", "quote", "image", "gallery", "clip"}
    assert set(menu_mod.PLAIN) | menu_ids | set(menu_mod.CARTOON) | set(menu_mod.WHITEBOARD) <= set(SCENE_TYPES)
    for t in menu_mod.PLAIN:
        assert specs.type_spec(t).startswith(f"- {t}:")
    for t in menu_ids:
        assert specs.type_spec(t) == (ELEMENTS[t].doc.rstrip() if t not in specs.FIXES else specs.type_spec(t)) and specs.type_spec(t).startswith(f"- {t}:")
    assert FAILED_EMPTY()


def FAILED_EMPTY():
    from engine.scenes.registry import FAILED
    return not FAILED


def test_the_menu_lists_only_what_this_video_may_use():
    assert menu_mod.allowed_scene_types(Case(look="whiteboard")) == ["whiteboard"]
    assert menu_mod.allowed_scene_types(Case(look="cartoon", cast=("fox",))) == ["presenter"]
    assert menu_mod.allowed_scene_types(Case(look="cartoon", cartoon_scenes=True)) == ["presenter", "vector_scene"]
    real = menu_mod.allowed_scene_types(Case())
    assert len(real) == 36 and not set(real) & {"photo_frame", "photo_collage", "chapter_card", "presenter", "whiteboard", "vector_scene", "slide"}
    assert {"photo_frame", "photo_collage", "chapter_card"} <= set(menu_mod.allowed_scene_types(Case(photos=True)))
    assert not set(menu_mod.allowed_scene_types(Case(clips=False))) & {"clip"} and "clip" in real
    no_images = menu_mod.allowed_scene_types(Case(images=False))
    assert not set(no_images) & {"image", "gallery", "annotated_image"}
    assert {"image", "gallery"} <= set(menu_mod.allowed_scene_types(Case(images=False, photos=True)))      # the person's own photos still need them
    short = menu_mod.allowed_scene_types(Case(short=True))
    assert set(short) <= menu_mod.SHORT_FORM_SIMPLE and "timeline" not in short and "map" not in short and "code" not in short and "clip" in short
    for case in (Case(), Case(photos=True), Case(look="whiteboard"), Case(look="cartoon", cast=("fox",)), Case(short=True), Case(images=False, clips=False)):
        text = menu_mod.scene_menu(case)
        assert re.findall(r"^- ([a-z_]+):", text, re.M) == menu_mod.allowed_scene_types(case)
        assert set(menu_mod.allowed_scene_types(case)) <= set(SCENE_TYPES)


def test_the_menu_is_static_for_a_case():
    assert menu_mod.scene_menu(Case()) == menu_mod.scene_menu(Case(language="es", aspect="16:9"))


# ---------------------------------------------------------------------------------------------- genre guides
def test_every_guide_is_at_most_1000_characters_and_none_of_v2s_kinds_is_missing():
    assert genres.genre_ids() and all(len(genres.genre_guide([g], Case())) <= genres.MAX_CHARS for g in genres.genre_ids())
    v2_kinds = {s.id for s in skills_mod.load().values() if not s.always and not s.platform}
    assert set(genres.genre_ids()) == v2_kinds, (sorted(v2_kinds ^ set(genres.genre_ids())))
    always = {s.id for s in skills_mod.load().values() if s.always}
    assert always == {"publish-quality", "outstanding-video"} and not always & set(genres.genre_ids())     # merged into the core, once


def test_a_guide_drops_its_scene_types_for_a_one_look_video_and_hands_its_music_hint_on():
    real = genres.genre_guide(["explainer-education"], Case())
    assert "Visuals (menu types only)" in real
    assert "Visuals" not in genres.genre_guide(["explainer-education"], Case(look="whiteboard"))
    assert "Music" not in real and "music" not in real.lower()
    assert genres.music_hint(["explainer-education", "no-such-guide"]) == "calm, curious, light"
    assert genres.genre_guide(["no-such-guide", "publish-quality"], Case()) == ""
    assert genres.genre_guide(["explainer-education", "history-story", "funny-light"], Case()).count("###") == 2   # at most two, as in v2


# ---------------------------------------------------------------------------------------------- snippets are supplied only when their case applies
def test_snippets_appear_only_for_their_case():
    base = text_of(render("en_3min_real"))
    assert "SHORT-FORM" not in base and "Frame:" not in base and "DIALOGUE" not in base and "MULTILINGUAL" not in base and "THE PERSON'S OWN" not in base and "Today's date" not in base
    assert "SHORT-FORM" in text_of(render("tiktok_30s")) and "Frame: vertical 9:16 for TikTok" in text_of(render("tiktok_30s"))
    assert "DIALOGUE" in text_of(render("en_3min_real", topic="An interview with an astronaut about the Moon"))
    assert "Today's date: 2026-11-29" in text_of(render("en_3min_real", today="2026-11-29"))
    assert "The creator's own answers" in text_of(render("en_3min_real", options={"brief": {"audience": "teachers"}}))
    assert "Stock photographs: at most 30 in all" in base and "Stock photographs" not in text_of(render("en_3min_real", case=Case(images=False)))
    es = text_of(render("es_3min"))
    assert "in Spanish" in es and "bienvenidos" in es and "write those in English" not in es          # the English list in the core is the only one in English videos
    assert "equivalents in French" in snippets.language_snippet("fr")
    assert snippets.language_snippet("en") == "Language: write EVERYTHING viewers read or hear (title, description, narration, scene text) in English."
    assert snippets.format_snippet({}, 3.0, Case()) == ""                                               # the default needs no words
    poly = text_of(render("cartoon_2min", case=Case(look="cartoon", cast=("fox", "owl"), conversation=True), poly_speakers={"fox": "en", "owl": "es"}, skill_ids=[]))
    assert "MULTILINGUAL CONVERSATION" in poly and "Language: write EVERYTHING" not in poly and "ONLY Spanish" in poly and "`translation`" in poly


def test_wants_dialogue_is_a_cheap_trigger():
    assert snippets.wants_dialogue("a conversation between a doctor and a patient") and snippets.wants_dialogue("una entrevista sobre el clima") and not snippets.wants_dialogue("how vaccines work")


def test_the_length_target_uses_the_v2_numbers():
    s = snippets.length_snippet(3.0, 0, "en")
    words = plan_mod.expected_words(3.0, 0, "en")
    assert f"about {words}" in s and str(int(words * plan_mod.TARGET_LOW)) in s and str(int(words * plan_mod.TARGET_HIGH)) in s and "6 to 70 words" in s
    short = snippets.length_snippet(0.5, 0, "en")
    assert "30 seconds" in short and str(int(plan_mod.expected_words(0.5, 0, "en") * plan_mod.SHORT_ASK_LOW)) in short
    assert snippets.photo_budget_snippet(3.0, None, Case()) == "Stock photographs: at most 30 in all (every photograph in a gallery counts; the person's own photos never count)."
    assert snippets.photo_budget_snippet(3.0, 0, Case()) == "" and snippets.photo_budget_snippet(3.0, 5, Case(look="whiteboard")) == ""


def test_case_from_v2_reads_the_objects_the_v2_director_has():
    from engine import art_direction, vector_policy

    d = art_direction.Direction("presenter_board", cast=["fox"])
    v = vector_policy.Policy(True, "cartoon", "asked", candidates=[{"id": "x"}])
    c = P.case_from_v2(direction=d, vpolicy=v, options={"aspect": "9:16"}, minutes=0.5, allow_clips=False, max_images_per_minute=0, photos=None, video_assets=[{"id": "V1"}], language="es")
    assert (c.look, c.aspect, c.short, c.images, c.clips, c.photos, c.video_clips, c.cartoon_scenes, c.cast, c.board, c.conversation, c.language) == \
        ("cartoon", "9:16", True, False, False, False, True, True, ("fox",), True, False, "es")
    default = P.case_from_v2()
    assert default == Case(short=False, language="en") and default.look == "real"


# ---------------------------------------------------------------------------------------------- the rule-move table of docs/ENGINE_V3_PROMPTS.md
def _table_rows():
    rows = []
    for line in open(DOC, encoding="utf-8").read().splitlines():
        m = re.match(r"^\| (R\d{2,3}) \| (.+) \| (.+) \| (kept|moved|code|dropped) \| (.+?) \|$", line)
        if m:
            rows.append(dict(id=m.group(1), rule=m.group(2), source=m.group(3), how=m.group(4), where=m.group(5)))
    return rows


def _resolve(ref):
    """`plan.enforce_silence` -> the function, imported from the engine package (lambdas/engine)."""
    import importlib

    mod, _, attr = ref.rpartition(".")
    for prefix in ("engine.", "engine.v3.prompts.", "common."):
        try:
            obj = importlib.import_module(prefix + mod)
        except ImportError:
            continue
        if hasattr(obj, attr):
            return getattr(obj, attr)
    return None


def test_the_rule_move_table_is_complete_and_every_enforced_rule_names_a_real_function():
    rows = _table_rows()
    ids = [r["id"] for r in rows]
    assert len(rows) >= 90 and len(ids) == len(set(ids)) and ids == sorted(ids)
    for r in rows:
        assert r["where"].strip() and r["rule"].strip() and r["source"].strip(), r["id"]
    code_rows = [r for r in rows if r["how"] == "code"]
    assert len(code_rows) >= 15
    for r in code_rows:
        refs = re.findall(r"`([A-Za-z_][\w.]*\.[A-Za-z_]\w*)`", r["where"])
        assert refs, f"{r['id']} is enforced in code but names no function: {r['where']}"
        for ref in refs:
            assert _resolve(ref) is not None, f"{r['id']}: {ref} does not exist"
    # the rules the review lists as already enforced (F8) are all in the table with their function
    named = " ".join(r["where"] for r in rows)
    for fn in ("plan.sanitize_props", "plan.enforce_image_budget", "plan.MAX_KINETIC_PER_VIDEO", "plan.enforce_silence", "plan.enforce_opening", "plan.sanitize_music", "plan.about_the_pause", "music.resolve",
               "plan.enforce_elements", "plan.validate_plan", "length.fit_script", "numfmt.parse_float", "vector_policy.enforce", "art_direction.enforce", "whiteboard_policy.enforce"):
        assert fn in named, fn
    for r in rows:   # every dotted `name` in the Where column is a real function or constant, in the engine or in the prompts package (a moved rule's new home included)
        for ref in re.findall(r"`([A-Za-z_][\w.]*\.[A-Za-z_]\w*)`", r["where"]):
            assert _resolve(ref) is not None, f"{r['id']}: {ref} does not exist"
        if r["how"] == "moved":
            assert re.search(r"`(core|menu|specs|snippets|genres|music|whiteboard|assemble)\b|user|S2|S4|genre|look|format", r["where"]), (r["id"], r["where"])
    counts = {h: sum(1 for r in rows if r["how"] == h) for h in ("kept", "moved", "code", "dropped")}
    assert sum(counts.values()) == len(rows) and counts["kept"] >= 20 and counts["moved"] >= 20 and counts["dropped"] >= 5, counts


def test_the_doc_states_the_sizes_it_was_measured_with():
    text = open(DOC, encoding="utf-8").read()
    for name, v2 in V2_CHARS.items():
        assert str(v2) in text.replace(",", ""), name
    assert str(len(P.CORE_PROMPT)) in text.replace(",", "")


# ---------------------------------------------------------------------------------------------- v2 untouched, import direction
def _sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def test_the_v2_prompt_is_byte_identical_still():
    """WP0's golden hashes (tests/test_planner_switch.py): v3 work never changes what v2 says. They are re-asserted here so a v3 change fails in this file too."""
    from tests import test_planner_switch as wp0
    wp0.test_the_v2_prompt_is_byte_identical_to_the_day_the_switch_shipped()


def test_the_v2_craft_text_is_unchanged_too():
    from engine import engagement

    assert _sha(skills_mod.render(["explainer-education"], None)) == V2_SKILLS_SHA and _sha(plan_mod.frame_prompt({"aspect": "9:16", "platform": "tiktok"}, 0.5)) == V2_FRAME_SHA
    assert _sha(engagement.block("How vaccines work", 3.0, "en", False)) == "bec31dc4236a98dd631108a7a8d3a3f2a49e50207d8ef380bcb45047cb5ff174"


V2_SKILLS_SHA = "707fcdf6d63088c43ac2eea0e232fdfd9b5fc249b8c77c8fe4cc6ca5d5a6d68a"
V2_FRAME_SHA = "1bbb22ac35b2b85a8c5156e2f9becb7728c5750e44ea8940e19a3762a1739c64"


def _py_files(root):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", "layers")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


def test_v2_never_imports_v3_and_v3_prompts_never_read_v2_prompt_text():
    from tests import test_planner_switch as wp0

    wp0.test_nothing_in_v2_imports_engine_v3_except_the_one_dispatch()
    wp0.test_v3_never_reads_v2_prompt_text_and_stays_inside_its_package_rules()
    # the prompts package is stricter: none of the v2 prompt builders either (plan.py, engagement.py, skills.py, the policies' prompt_block)
    forbidden = {"SYSTEM_PROMPT", "system_prompt", "SCENE_DOCS", "SCENE_DOCS_BASE", "IMAGE_DOC", "CLIP_DOC", "ELEMENT_INTRO", "scene_docs", "docs_by_family", "build_user_prompt", "photos_prompt",
                 "clips_prompt", "images_rule", "music_rules", "MUSIC_CHOICE_RULE", "quality_rules", "GROUNDING_RULE", "LIST_RULE", "SPOKEN_RHYTHM_RULE", "spoken_rhythm_rule", "short_form_block",
                 "frame_prompt", "platform_hint", "prompt_block", "hook_rule", "banned_phrases", "no_notes_text", "SECTION_ADDENDUM", "outline_system", "REVIEW_SYSTEM", "render"}
    pkg = os.path.join(LAMBDAS, "engine", "v3", "prompts")
    for path in _py_files(pkg):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in forbidden - {"render"}:
                pytest.fail(f"{os.path.relpath(path, LAMBDAS)} reads v2 prompt text: {node.attr}")
            if isinstance(node, ast.ImportFrom) and any(a.name in forbidden - {"render"} for a in node.names):
                pytest.fail(f"{os.path.relpath(path, LAMBDAS)} imports v2 prompt text")
    # and it never imports its sibling modules of the later work packages (schemas and llm arguments are WP2's, the stages are WP3's)
    for path in _py_files(pkg):
        for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            if isinstance(node, ast.ImportFrom) and node.module in ("schemas", "stages", "director") and node.level == 2:
                pytest.fail(f"{os.path.relpath(path, LAMBDAS)} imports {node.module}")
            if isinstance(node, ast.ImportFrom) and node.level == 3 and node.module == "llm" and [a.name for a in node.names] != ["CACHE_BREAK"]:
                pytest.fail("the prompts package may only take CACHE_BREAK from engine.llm")
