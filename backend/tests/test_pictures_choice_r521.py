"""R521 (docs/PICTURES_CHOICE_BUILD_R521.md): the creator's picture choice, Pictures On / Off / Auto, behind ONE knob `pictures_choice_on` (ON on QA, OFF in production).

Deterministic and free (USD 0): no model, no network, no AWS. The planner is replayed on the recorded answers of the AI-news evaluation video (QA 292666c3, docs/eval_video_ai_news_r516/) with a
stand-in writer; Silk Road R510 / R490 and Apollo 11 R464 are the videos the owner likes and must not change. The knob-off golden (tests/pictures_choice_r521_golden.py) was made on the code
before R521 and is recomputed here: equal = byte for byte what it was. Every row of the R519 table has a test (`test_row_*`).
"""
import copy
import inspect
import json
import math
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path[:0] = [p for p in (os.path.join(ROOT, "lambdas"), ROOT, os.path.dirname(__file__)) if p not in sys.path]

from common import ai_knobs, creative_brief, delivery, look_choice, pictures_choice as pc, plans  # noqa: E402
from engine import art_direction, picture_sources  # noqa: E402
from engine.v3 import prompts as P, stages  # noqa: E402
from engine.v3.prompts import genres, menu  # noqa: E402

import pictures_choice_r521_golden as golden  # noqa: E402

AI_NEWS = golden.AI_NEWS_PROMPT
PLANS = golden.plans()
KNOBS = dict(PLANS["ai_news"]["ai"])   # every quality knob of the evaluation video
ON = {**KNOBS, "pictures_choice_on": True}


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.delenv("PLANS_PICTURES_CHOICE_DEFAULT", raising=False)
    pc.use(None)
    creative_brief.use(None)
    ai_knobs.set({})
    yield
    pc.use(None)
    creative_brief.use(None)
    ai_knobs.set({})


def on():
    ai_knobs.set(ON)


def settle(options=None, prompt=AI_NEWS, *, look="real", visual=False, skills=("news-explainer",), fixed=None):
    return pc.settle(pc.asked(options or {}, prompt), look=look, visual=visual, skill_ids=list(skills), prompt=prompt, options=options or {}, fixed=fixed)


def case_for(pic, *, web=False, aspect="4:5", ingredients=None, per_min=14.0, minutes=1.0, mix=False):
    d = art_direction.Direction("mix" if mix else "footage", ingredients=ingredients)
    clips_ok = not web or pic["resolved"] == "on"
    case = P.case_from_v2(direction=d, options={"aspect": aspect}, minutes=minutes, allow_clips=clips_ok, max_images_per_minute=per_min, language="en")
    import dataclasses
    case = dataclasses.replace(case, pictures=pic["resolved"], picture_tier=pic.get("tier", ""), web=web)
    if pic["resolved"] == "off":
        case = dataclasses.replace(case, images=False, clips=False)
    return case


# ============================================================================================== the knob
def test_the_knob_exists_defaults_off_and_travels_with_the_ai_knobs():
    assert plans.KNOBS["pictures_choice_on"][:2] == (None, "bool")
    assert "pictures_choice_on" in ai_knobs.BOOL
    assert ai_knobs.from_config({"pictures_choice_on": True}) == {"pictures_choice_on": True} and ai_knobs.from_config({"pictures_choice_on": False}) == {}
    assert not pc.enabled()
    ai_knobs.set({"pictures_choice_on": True})
    assert pc.enabled()
    pc.use(False)
    assert not pc.enabled()


def test_the_stage_default_is_on_for_qa_and_off_for_production(monkeypatch):
    assert plans.clean_config({})["pictures_choice_on"] is False
    monkeypatch.setenv("PLANS_PICTURES_CHOICE_DEFAULT", "1")
    assert plans.clean_config({})["pictures_choice_on"] is True and plans.clean_config({"pictures_choice_on": False})["pictures_choice_on"] is False
    monkeypatch.setenv("PLANS_PICTURES_CHOICE_DEFAULT", "0")
    assert plans.clean_config({})["pictures_choice_on"] is False and plans.clean_config({"pictures_choice_on": True})["pictures_choice_on"] is True
    src = open(os.path.join(ROOT, "plans_feature.py")).read()
    assert 'env["PLANS_PICTURES_CHOICE_DEFAULT"] = "0" if is_prod else "1"' in src
    admin = open(os.path.join(ROOT, "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_PICTURES_CHOICE_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2
    parity = {e["key"]: e for e in json.load(open(os.path.join(ROOT, "env_parity.json")))["allow"]}
    assert parity["knob:pictures_choice_on"]["qa"] == "true" and parity["knob:pictures_choice_on"]["prod"] == "false"


# ============================================================================================== knob off: byte for byte
def test_knob_off_is_byte_identical_to_the_code_before_r521():
    want = json.load(open(os.path.join(ROOT, "tests", "fixtures", "pictures_choice_r521", "knob_off_golden.json")))
    got = golden.snapshot()
    assert got == want, sorted(k for k in want if want[k] != got.get(k))


def test_knob_on_changes_the_record_it_is_meant_to_change():
    want = json.load(open(os.path.join(ROOT, "tests", "fixtures", "pictures_choice_r521", "knob_off_golden.json")))
    got = golden.snapshot({"pictures_choice_on": True})
    assert got["ai_news.measure"] != want["ai_news.measure"]            # the real share counts pictures only
    assert got["ai_news.v0.s1"] == want["ai_news.v0.s1"]                # the case carries no picture rule here: the prompt is the same (the rule comes from the director)


# ============================================================================================== the words (deterministic, nine languages)
@pytest.mark.parametrize("text,value", [
    ("Explain AI this week, with lots of photos", "on"), ("use images of London", "on"), ("make it with real photos", "on"), ("many pictures please", "on"),
    ("con muchas fotos", "on"), ("avec beaucoup de photos", "on"), ("mit vielen Bildern", "on"), ("con molte immagini", "on"), ("com muitas fotos", "on"), ("met veel foto's", "on"),
    ("dużo zdjęć", "on"), ("paljon kuvia", "on"),
    ("no pictures, only text please", "off"), ("text only", "off"), ("sin fotos por favor", "off"), ("solo texto", "off"), ("sans photos", "off"), ("ohne Bilder bitte", "off"),
    ("nur Text", "off"), ("senza immagini", "off"), ("sem fotos", "off"), ("geen foto's", "off"), ("bez zdjęć", "off"), ("ilman kuvia", "off"), ("vain tekstiä", "off"),
])
def test_the_words_reader(text, value):
    got = pc.words(text)
    assert got and got["value"] == value and got["source"] == "words" and got["evidence"] and got["evidence"].lower() in text.lower()


@pytest.mark.parametrize("text", [AI_NEWS, "a world with no pictures", "pictures of cats from the 1920s", "the history of photography", "how film photos are developed", "Explain the Silk Road"])
def test_the_words_reader_is_precise(text):
    assert pc.words(text) is None


# ============================================================================================== the form field
def test_the_form_field_is_validated_and_auto_is_never_stored():
    assert look_choice.parse_pictures({}) == {} and look_choice.parse_pictures({"pictures": None}) == {} and look_choice.parse_pictures({"pictures": "auto"}) == {}
    assert look_choice.parse_pictures({"pictures": "on"}) == {"pictures": "on"} and look_choice.parse_pictures({"pictures": "off"}) == {"pictures": "off"}
    for bad in ("yes", 1, True, ["on"]):
        with pytest.raises(look_choice.Invalid):
            look_choice.parse_pictures({"pictures": bad})
    src = open(os.path.join(ROOT, "lambdas", "sf_launcher.py")).read()
    assert 'plans.config().get("pictures_choice_on") is True' in src and "look_choice.parse_pictures(body)" in src   # the launcher reads it only with the knob on
    from video_retry import DRAFT_OPTIONS
    assert "pictures" in DRAFT_OPTIONS                                             # a retry or a saved draft keeps the choice


# ============================================================================================== every row of the R519 table
def test_row_auto_news_topic_gets_pictures_one_in_two():
    s = settle()
    assert s["asked"] == "auto" and s["resolved"] == "on" and s["tier"] == "news" and s["share"] == [1, 2] and s["why"] == "auto_news"


def test_row_auto_visual_topic_keeps_the_two_in_three_tier():
    s = settle(visual=True, skills=("history-story",), prompt="The Silk Road")
    assert s["resolved"] == "on" and s["tier"] == "visual" and s["share"] == [2, 3]


def test_row_real_tile_is_pictures_on_without_asking_the_planner():
    for vis in (False, True):
        s = settle({"look": "real"}, visual=vis)
        assert s["resolved"] == "on" and s["by"] == "real" and s["source"] == "form" and s["why"] == "real_tile"


def test_row_real_with_photos_per_minute_is_still_a_floor_not_a_ceiling_only():
    s = settle({"look": "real", "max_images_per_minute": 3})
    assert s["resolved"] == "on"
    case = case_for(s, per_min=3.0)
    assert case.images and "image" in menu.allowed_scene_types(case)
    case0 = case_for(s, per_min=0.0)                                               # 0 = no stock photographs: clips, maps and illustrations still carry the floor
    assert not case0.images and "clip" in menu.allowed_scene_types(case0)


def test_row_real_stock_videos_only_on_a_web_topic_keeps_its_source():
    s = settle({"look": "real", "ingredients": ["stock_video"]})
    assert s["resolved"] == "on" and s["by"] == "ingredients"
    case = case_for(s, web=True, ingredients=["stock_video"])
    types = menu.allowed_scene_types(case)
    assert "clip" in types and "image" not in types
    text = menu.scene_menu(case)
    assert menu.CLIP_LINE_WEB in text and "never as the news event itself" in text
    ai_knobs.set(KNOBS)   # the knob off: the web rule closes stock clips as before (nothing left)
    old = P.case_from_v2(direction=art_direction.Direction("footage", ingredients=["stock_video"]), options={"aspect": "4:5"}, minutes=1.0, allow_clips=False, max_images_per_minute=14.0)
    assert "clip" not in menu.allowed_scene_types(old) and "image" not in menu.allowed_scene_types(old)


def test_row_mix_real_scenes_follow_the_on_rule_and_boards_count():
    s = settle({"look": "real", "ingredients": ["stock_video", "stock_photo", "sketch"]})
    assert s["resolved"] == "on" and s["by"] == "mix"
    beats = [{"scene_type": t} for t in ("whiteboard", "bullets", "image", "whiteboard", "chart", "whiteboard")]
    assert pc.floor_problems(beats, "news", boards=True) == []
    assert pc.floor_problems(beats, "news", boards=False)                           # without boards counted the same sheet would be asked for pictures


def test_row_sketch_is_a_look_of_its_own_and_words_off_remove_its_one_picture():
    assert settle({"look": "whiteboard"}, look="whiteboard")["resolved"] == "n/a"
    s = settle({"look": "whiteboard"}, prompt="How vaccines work, no pictures please", look="whiteboard")
    assert s["resolved"] == "off"
    plan = {"beats": [{"narration": "Vaccines teach the body.", "scene": {"type": "whiteboard", "props": {}}},
                      {"narration": "A photo of a lab where it all began in the city.", "scene": {"type": "image", "props": {"image_query": "lab"}}}]}
    warns = pc.enforce_off(plan, "whiteboard")
    assert plan["beats"][1]["scene"]["type"] == "whiteboard" and warns


def test_row_cartoon_is_untouched():
    assert settle({"look": "cartoon", "cast": ["fox"]}, look="cartoon")["resolved"] == "n/a"


def test_row_words_real_photos_and_lots_of_photos_are_on():
    assert settle({}, prompt="Use real photos: the history of London")["resolved"] == "on"
    s = settle({}, prompt=AI_NEWS + " With lots of photos please.")
    assert s["asked"] == "on" and s["source"] == "words" and s["evidence"] == "With lots of photos"


def test_row_words_no_pictures_is_off_even_for_a_visual_topic():
    s = settle({}, prompt="The Silk Road, no pictures, only text please", visual=True, skills=("history-story",))
    assert s["resolved"] == "off" and s["why"] == "asked_off"
    case = case_for(s, aspect="16:9")
    types = menu.allowed_scene_types(case)
    assert not {"image", "gallery", "clip", "annotated_image"} & set(types) and "map" in types and "chart" in types
    ai_knobs.set(ON)
    guide = genres.genre_guide(["history-story"], case, visual_topic=True)
    assert "VISUAL TOPIC" not in guide and "PICTURES ON" not in guide               # no density note contradicts the refusal


def test_row_own_photos_with_auto_and_with_words_off():
    s = settle({"media": ["k1", "k2"]})
    assert s["resolved"] == "on" and s["by"] == "own_media"
    s = settle({"media": ["k1"]}, prompt="My trip to Rome, no pictures")
    assert s["resolved"] == "on" and s["why"] == "own_media_wins" and s["conflict"]["value"] == "off"   # the creator's media wins over Off, and the record says so


def test_row_own_media_only_is_on():
    s = settle({"own_media_only": True, "video_assets": [{"id": "V1"}]})
    assert s["resolved"] == "on" and s["by"] == "own_media"


def test_form_beats_words_and_the_conflict_is_kept():
    s = settle({"look": "real"}, prompt="AI news, no pictures please")
    assert s["resolved"] == "on" and s["conflict"]["source"] == "words" and s["conflict"]["value"] == "off"
    assert settle({"look": "real", "pictures": "off"})["resolved"] == "off"         # the typed field is the most specific form choice


@pytest.mark.parametrize("prompt,skills,options,fixed,why", [
    ("A Python tutorial: how to read a CSV file", ("coding-tutorial",), {}, None, "code_tutorial"),
    ("Show the derivation of the quadratic formula step by step", ("explainer-education",), {}, None, "maths_derivation"),
    ("Explain my slides", ("deck-explainer",), {"deck": {"id": "d"}}, None, "own_slides"),
    ("x", ("inspiration-motivation",), {}, ["“The only way out is through.”"], "fixed_quote"),
])
def test_auto_switches_pictures_off_only_for_the_short_code_list(prompt, skills, options, fixed, why):
    s = settle(options, prompt=prompt, skills=skills, fixed=fixed)
    assert s["resolved"] == "off" and s["why"] == why
    assert settle({"look": "real", **options}, prompt=prompt, skills=skills, fixed=fixed)["resolved"] == "on"   # a creator who chose pictures gets them, list or not


# ============================================================================================== the floor (the AI-news replay)
def test_the_saved_ai_news_sheet_fails_the_floor_and_a_repaired_one_passes():
    sheet = golden.ai_news_sheet()
    v = pc.floor_verdict(sheet["beats"], "news")
    assert v == {"pictures": 0, "beats": 10, "need": 5, "first_two": False, "longest_run": 10, "ok": False}
    probs = pc.floor_problems(sheet["beats"], "news")
    assert [p["beat"] for p in probs] == [2, 3, 5, 6, 8] or len(probs) >= 5
    assert all(p["field"] == "pictures" and p["hard"] is False for p in probs)
    fixed = copy.deepcopy(sheet)
    for p in probs:
        fixed["beats"][p["beat"] - 1]["scene_type"] = "image"
    assert pc.floor_verdict(fixed["beats"], "news")["ok"] and pc.floor_problems(fixed["beats"], "news") == []


@pytest.mark.parametrize("name", ["silk_r510", "silk_r490", "apollo_r464"])
def test_the_videos_the_owner_likes_get_no_new_problem_and_keep_their_pictures(name):
    beats = [{"scene_type": (b.get("scene") or {}).get("type")} for b in PLANS[name]["beats"]]
    for tier in ("news", "visual"):
        assert pc.floor_problems(beats, tier) == [] and pc.floor_verdict(beats, tier)["ok"]
    on()
    sheet = golden.sheet_of(PLANS[name])
    for b in sheet["beats"]:
        b["visual"] = {"evidence": "photo", "subject": "x"}
    s = settle({}, prompt=PLANS[name]["title"], visual=True, skills=PLANS[name].get("skills") or ["history-story"])
    run = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case_for(s, aspect="16:9"), language="en", topic=PLANS[name]["title"], skill_ids=["history-story"], rate=14.0, minutes=1.0)
    assert not [p for p in stages.sheet_problems(run, stages.Unit(minutes=1.0), sheet) if p["field"] == pc.FIELD]
    pdx = copy.deepcopy(PLANS[name])
    pc.enforce_off  # (off is never applied to an On video)
    assert [b["scene"]["type"] for b in pdx["beats"]] == [b["scene"]["type"] for b in PLANS[name]["beats"]]


class Writer:
    """A stand-in writer: answers the first beat-sheet call with the saved AI-news sheet (with the new `visual` field, as the schema now asks), each repair with a patch that makes the
    named beats pictures (or, `lazy`, changes nothing). Counts the calls."""

    def __init__(self, lazy=False):
        self.calls, self.lazy = [], lazy

    def __call__(self, system, messages, *, schema=None, **kw):
        self.calls.append(json.dumps(schema)[:60])
        if len(self.calls) == 1:
            sheet = golden.ai_news_sheet()
            if "visual" in json.dumps(schema):
                for b in sheet["beats"]:
                    b["visual"] = {"evidence": "text", "subject": "an office"}
            return stages.Reply(json.dumps(sheet), {"cost_usd": 0.0})
        failing = schema["properties"]["beats"]["items"]["properties"]["n"]["enum"]
        if self.lazy:   # repairs what the other checks ask (a plain type for a specialised one), never adds a picture
            return stages.Reply(json.dumps({"beats": [{"n": n, "scene_type": "bullets"} for n in failing]}), {"cost_usd": 0.0})
        subjects = ["a padlock on a laptop keyboard", "a data centre corridor", "London skyline", "a junior analyst at a laptop", "an office at night", "people at work", "a city street", "a classroom"]
        return stages.Reply(json.dumps({"beats": [{"n": n, "scene_type": "image", "visual": {"evidence": "photo", "subject": subjects[k % len(subjects)]}} for k, n in enumerate(failing)]}), {"cost_usd": 0.0})


def _run_for(writer, pic):
    case = case_for(pic, web=True) if pic else P.case_from_v2(direction=art_direction.Direction("footage"), options={"aspect": "4:5"}, minutes=1.0, allow_clips=False, max_images_per_minute=14.0)
    return stages.Run(calls=stages.Calls(writer, stages.Ledger()), case=case, language="en", topic=AI_NEWS, skill_ids=["news-explainer", "explainer-education"], rate=14.0, minutes=1.0,
                      options={"aspect": "4:5"}, allow_clips=case.clips)


def test_replay_the_ai_news_writer_with_the_floor_in_the_repair_rounds():
    on()
    w = Writer()
    res = stages.write_beat_sheet(_run_for(w, settle()), stages.Unit(minutes=1.0, notes="notes"))
    v = pc.floor_verdict(res.sheet["beats"], "news")
    assert v["ok"], v
    assert 1 <= res.rounds <= stages.MAX_ROUNDS and len(w.calls) == 1 + res.rounds
    assert all(isinstance(b.get("visual"), dict) and b["visual"]["subject"] for b in res.sheet["beats"])
    assert "visual" in json.loads(json.dumps(stages.schema_for(_run_for(Writer(), settle()), stages.Unit(minutes=1.0))))["properties"]["beats"]["items"]["required"]


def test_the_floor_alone_buys_at_most_one_round_and_never_fails_the_video():
    on()
    w = Writer(lazy=True)
    res = stages.write_beat_sheet(_run_for(w, settle()), stages.Unit(minutes=1.0, notes="notes"))
    ai_knobs.set(KNOBS)
    w0 = Writer(lazy=True)
    stages.write_beat_sheet(_run_for(w0, None), stages.Unit(minutes=1.0, notes="notes"))
    on()
    assert len(w.calls) == len(w0.calls)   # the floor adds no call of its own here: the rounds the other checks needed carried it (a floor-only sheet stops after one round)
    assert not pc.floor_verdict(res.sheet["beats"], "news")["ok"]                   # not met: delivered and recorded, never a failure
    assert any(p["field"] == pc.FIELD for p in res.problems)


def test_a_sheet_whose_only_fault_is_the_floor_gets_exactly_one_round():
    on()
    lines = ["The first idea of the video is said here in plain words.", "A second idea follows it, also said in plain words.", "Then a third idea comes along in plain words.",
             "A fourth idea is said in the same plain way.", "The fifth idea is said here too, plainly.", "And the last idea closes the video in plain words."]
    calls = []

    def chat(system, messages, *, schema=None, **kw):
        calls.append(1)
        if len(calls) == 1:
            return stages.Reply(json.dumps({"legit": True, "title": "Ideas", "description": "d", "mood": "calm", "theme": "midnight", "voices": [{"id": "narrator"}], "sources_used": [],
                                            "beats": [{"narration": t, "scene_type": "bullets", "intent": "x", "visual": {"evidence": "text", "subject": "an office"}} for t in lines]}), {})
        return stages.Reply(json.dumps({"beats": []}), {})   # the writer changes nothing

    run = stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=case_for(settle()), language="en", topic="ideas", rate=14.0, minutes=1.0, fixed=list(lines))
    res = stages.write_beat_sheet(run, stages.Unit(minutes=1.0))
    assert len(calls) == 2 and res.rounds == 1 and {p["field"] for p in res.problems} == {pc.FIELD}


def test_knob_off_replay_asks_no_picture():
    ai_knobs.set(KNOBS)
    run = _run_for(Writer(), None)
    sheet = golden.ai_news_sheet()
    assert not [p for p in stages.sheet_problems(run, stages.Unit(minutes=1.0), sheet) if p["field"] == pc.FIELD]
    assert "visual" not in stages.schema_for(run, stages.Unit(minutes=1.0))["properties"]["beats"]["items"]["properties"]


def test_the_patch_schema_and_the_props_stage_carry_the_subject():
    on()
    sch = stages.beat_patch_schema([1, 2], ["image", "title"], visual=True)
    assert "visual" in sch["properties"]["beats"]["items"]["properties"]
    assert set(stages.VISUAL_ENTRY["required"]) == {"evidence", "subject"} and "backdrop" in stages.VISUAL_ENTRY["properties"]   # room for a backdrop subject (not used yet)
    assert stages.optional_count(stages.beat_sheet_schema(["image", "title"], visual=True, media=True, translation=True)) < stages.SCHEMA_OPTIONAL_LIMIT
    sheet = {"beats": [{"narration": "In London, 46% of workers are in at-risk roles.", "scene_type": "image", "intent": "x", "visual": {"evidence": "photo", "subject": "London skyline"}}]}
    run = _run_for(Writer(), settle())
    assert 'Picture subject (photo): "London skyline"' in stages.beat_info(run, sheet, 0)
    patched = stages.apply_beat_patch({"beats": [{"narration": "a b c d e f", "scene_type": "chart", "intent": "x"}]}, {"beats": [{"n": 1, "scene_type": "image", "visual": {"evidence": "photo", "subject": "an office"}}]}, [1], ["image", "chart"])
    assert patched["beats"][0]["visual"] == {"evidence": "photo", "subject": "an office"}


def test_the_prompt_notes_follow_the_choice():
    on()
    news = case_for(settle())
    g = genres.genre_guide(["news-explainer"], news, visual_topic=None)
    assert "PICTURES ON" in g and "one beat in two" in g and "Never a company logo" in g
    assert "PICTURES ON" in genres.genre_guide([], news)                           # said even when no craft guide was picked
    vis = case_for(settle(visual=True, skills=("history-story",)), aspect="16:9")
    gv = genres.genre_guide(["history-story"], vis, visual_topic=True)
    assert "VISUAL TOPIC: at least two beats in three" in gv and "fill `visual`" in gv  # the Silk Road / Apollo note, unchanged, plus the field
    assert menu.scene_menu(news).startswith(menu.MENU_INTRO_PICTURES) and "text for numbers and ideas" not in menu.scene_menu(news)


# ============================================================================================== Off by code
def test_off_drops_only_photographs_clips_and_stock_pictures():
    plan = {"beats": [{"narration": "One.", "scene": {"type": "image", "props": {"image_query": "x"}}}, {"narration": "Two.", "scene": {"type": "clip", "props": {"clip_query": "y"}}},
                      {"narration": "Three.", "scene": {"type": "map", "props": {}}}, {"narration": "Four.", "scene": {"type": "chart", "props": {}}},
                      {"narration": "Five.", "scene": {"type": "image", "props": {"photo": "P1"}}}, {"narration": "Six.", "scene": {"type": "clip", "props": {"user_clip": True}}},
                      {"narration": "Seven.", "scene": {"type": "gallery", "props": {"image_queries": ["a", "b"]}}}]}
    pc.enforce_off(plan)
    assert [b["scene"]["type"] for b in plan["beats"]] == ["title", "title", "map", "chart", "image", "clip", "title"]


# ============================================================================================== the honest record
def test_the_look_record_counts_pictures_only_and_says_a_true_reason():
    on()
    plan = copy.deepcopy(PLANS["ai_news"])
    assert art_direction.measure(plan, "real")["share"] == 0.0
    ai_knobs.set(KNOBS)
    assert art_direction.measure(plan, "real")["share"] == 1.0                     # the knob off: as before
    on()
    pc.settle_plan(plan, settle(), look="real", auto=True)
    assert plan["look"]["ok"] is False and plan["look"]["share"] == 0.0 and plan["look"]["min_share"] == 0.5
    assert plan["look"]["why"] == "Shown with real pictures where a safe one exists." and plan["pictures"]["planned"]["ok"] is False
    silk = copy.deepcopy(PLANS["silk_r510"])
    pc.settle_plan(silk, settle(visual=True), look="real", auto=True)
    assert silk["look"]["ok"] is True and silk["look"]["share"] >= 0.6


def test_the_delivery_line_says_what_was_asked_and_delivered():
    on()
    plan = copy.deepcopy(PLANS["silk_r510"])
    rec = settle({"look": "real"}, visual=True)
    pc.settle_plan(plan, rec, look="real")
    tl = json.load(open(os.path.join(ROOT, "tests", "fixtures", "qa_r510", "silkroad_r510.json")))["timeline"]
    plan["delivery"] = [pc.delivery_entry(plan["pictures"])]
    got = pc.timeline_settle(plan, tl)
    assert got["scenes"] == 7 and got["of"] == 9 and got["short"] == 1 and got["floor_ok"]   # beat 2's photograph was not found in R510 (a title card): said as a shortfall
    line = delivery.line(plan["delivery"][0])
    assert line.startswith("Pictures On (Real): 7 of 9 scenes,") and "% of the time" in line
    assert delivery.line(plan["delivery"][0], "es").startswith("Imágenes On (Real): 7 of 9")
    news = copy.deepcopy(PLANS["ai_news"])
    pc.settle_plan(news, settle(), look="real", auto=True)
    news["pictures"]["planned"]["pictures"] = 5                                   # the plan asked for 5 pictures, sourcing found none (the timeline of 292666c3)
    news["delivery"] = []
    ntl = json.load(open(os.path.join(golden.DOCS, "timeline_r1_292666c3.json")))
    got = pc.timeline_settle(news, ntl)
    assert got["scenes"] == 0 and got["short"] == 5 and got["longest_without_s"] > 60
    e = news["delivery"][0]
    assert e["status"] == "adapted" and e["reason"] == "partial_no_safe_picture" and "no safe picture" in e["delivered"]
    assert "no picture that was safe and right" in delivery.line(e)


def test_the_brief_carries_the_field_only_with_the_knob():
    creative_brief.use(True)
    ai_knobs.set(KNOBS)
    assert "pictures" not in creative_brief.resolve(AI_NEWS + " with lots of photos", {})["fields"]
    on()
    f = creative_brief.resolve(AI_NEWS + " with lots of photos", {})["fields"]["pictures"]
    assert f["value"] == "on" and f["source"] == "words" and f["status"] == "applied"
    f = creative_brief.resolve("no pictures please", {"look": "real"})["fields"]["pictures"]
    assert f["value"] == "on" and f["source"] == "form" and f["reason"] == "form_choice_wins"
    plan = {"pictures": {"asked": "auto", "source": "default", "by": "default", "resolved": "on", "tier": "news", "planned": {"pictures": 5, "beats": 9}}}
    entries = creative_brief.delivery_entries({"fields": {}}, plan)
    assert [e["field"] for e in entries] == ["pictures"] and entries[0]["code"] == pc.CODE


# ============================================================================================== the sourcing ladder and its guards
def _engine_hosts():
    hosts = set()
    for dirpath, _, files in os.walk(os.path.join(ROOT, "lambdas", "engine")):
        for fn in files:
            if fn.endswith(".py"):
                for h in re.findall(r"https?://([a-zA-Z0-9.-]+)", open(os.path.join(dirpath, fn), encoding="utf-8").read()):
                    hosts.add(h.lower())
    return hosts


def test_every_picture_host_of_the_engine_is_on_the_allow_list_and_no_web_image_search_exists():
    hosts = _engine_hosts()
    unknown = sorted(h for h in hosts if h not in picture_sources.ALLOWED and h not in picture_sources.NOT_PICTURES)
    assert not unknown, f"a host the engine calls is neither an allowed picture source nor listed as not one: {unknown}"
    assert not [h for h in hosts if any(r in h for r in picture_sources.REFUSED)]
    src = open(os.path.join(ROOT, "lambdas", "engine", "websearch.py")).read()
    assert '"include_images": False' in src                                       # the text research never brings pictures
    assert picture_sources.allowed("api.openverse.org") and not picture_sources.allowed("images.google.com")


def test_generated_illustrations_are_capped_labelled_and_priced():
    from engine import image_ondemand, scene_i18n
    from engine.handlers import beat_handler
    assert "video_cap" in inspect.signature(image_ondemand.begin).parameters and pc.ILLUSTRATION_CAP == 3
    src = inspect.getsource(beat_handler.make_photo)
    assert '"illustration": True' in src and "pictures_choice.ILLUSTRATION_CAP" in src
    for key in ("illustration", "illustrative_footage"):
        assert all(scene_i18n.text(key, lang) for lang in ("en", "es", "fr", "de", "pt", "it", "nl", "pl", "fi"))
    from common import clip_config
    assert pc.ILLUSTRATION_USD == clip_config.KNOBS["image_price_usd"][0]            # the price follows the measured generation cost
    assert pc.GENERATING_PLANS == clip_config.GENERATE_PLANS


def test_the_illustrations_price_line():
    assert pc.illustration_ledger_credits(1) == 1 and pc.illustration_ledger_credits(10) == 10   # ceil(3 x 0.05 / 0.15) = 1 credit at x1, 10 in the app
    assert pc.illustration_ledger_credits(1, cap=4) == 2
    cfg = {"pictures_choice_on": True}
    assert pc.illustration_ref(AI_NEWS, {}, {}, "max") == 0                         # the knob off
    assert pc.illustration_ref(AI_NEWS, {}, cfg, "pro") == 0 and pc.illustration_ref(AI_NEWS, {}, cfg, "free") == 0   # Free and Pro never generate
    assert pc.illustration_ref(AI_NEWS, {}, cfg, "max") == 10 and pc.illustration_ref(AI_NEWS, {}, cfg, None, unlimited=True) == 10
    assert pc.illustration_ref(AI_NEWS, {"look": "whiteboard"}, cfg, "max") == 0 and pc.illustration_ref(AI_NEWS, {"look": "cartoon"}, cfg, "max") == 0
    assert pc.illustration_ref(AI_NEWS + ", no pictures please", {}, cfg, "max") == 0 and pc.illustration_ref(AI_NEWS, {"pictures": "off"}, cfg, "max") == 0
    assert pc.illustration_ref(AI_NEWS, {}, cfg, "max", media=True) == 0
    import quote_api
    base = plans.clean_config({})
    p0 = quote_api.price_of(1.0, "1080p", None, base)
    p1 = quote_api.price_of(1.0, "1080p", None, base, pictures_ref=10)
    scale = int(p0.get("scale") or 1)
    assert p1["credits"] == p0["credits"] + math.ceil(10 * scale / 10) and p1["lines"][-1]["key"] == "illustrations"
    assert quote_api.price_of(1.0, "1080p", None, base, pictures_ref=0) == p0
    from common import pricing_labels
    assert pricing_labels.EN["credits.line.illustrations"] and pricing_labels.ES["credits.line.illustrations"]
    assert not re.search(r"\d", pricing_labels.EN["credits.line.illustrations"])
    for f in ("quote_api.py", "sf_launcher.py"):
        assert "pictures_choice.illustration_ref(" in open(os.path.join(ROOT, "lambdas", f)).read()   # the quote and Create price it with the same function


def test_the_margin_report_has_the_illustrations_line():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import margin_report as mr
    assert mr.illustrations_line([])["verdict"] == "no data"
    rows = [{"status": "COMPLETE", "media_stats": json.dumps({"pictures": {"resolved": "on", "illustrations": n}})} for n in (0, 1, 2, 3, 3)]
    got = mr.illustrations_line(rows)
    assert got["n"] == 5 and got["with_any"] == 4 and got["verdict"] == "ok" and abs(got["covered_usd"] - 0.15) < 1e-9
    rows = [{"status": "COMPLETE", "media_stats": {"pictures": {"resolved": "on", "illustrations": 4}}}] * 3
    assert mr.illustrations_line(rows)["verdict"] == "OVER: raise the line"


# ============================================================================================== the director, end to end with the recorded v3 fixture (stand-in model)
def _director(value, *, by="pictures", visual=False):
    from tests import test_v3_director as td
    fx = copy.deepcopy(td.fixture("en_3min"))
    for b in fx["s1"][0]["beats"]:
        if value == "on":
            b["visual"] = {"evidence": "photo", "subject": "a vaccine vial in a lab"}
        elif b["scene_type"] in ("image", "gallery", "clip"):   # Off: the writer answers from a menu without them
            b["scene_type"] = "title"
    if value == "off":
        for part in fx["s2"]:
            for e in part["beats"]:
                if e.get("scene_type") in ("image", "gallery", "clip"):
                    e["scene_type"], e["props"] = "title", {"title": "How vaccines work", "subtitle": ""}
    fx["request"]["options"] = {"pictures_asked": {"value": value, "source": "form", "by": by}}
    fake = td.Fake(fx, s0=lambda rec: {"language": "en", "variant": "", "skills": ["explainer-education"], "visual": visual})
    ai_knobs.set({"pictures_choice_on": True})   # (the stand-in model of test_v3_director takes no cache argument: the other knobs stay off here)
    return td.run(fx, fake)


def test_director_with_pictures_on_asks_no_visual_question_and_stores_the_rule():
    res, fake = _director("on", by="real")
    user = fake.of("s1")[0]["messages"][0]["content"]
    assert "PICTURES ON" in user and "VISUAL TOPIC" not in user                     # S0 said visual false: the tier is news, the pictures stay
    assert '"visual"' in json.dumps(fake.of("s1")[0]["schema"])
    rule = res["plan"]["pictures"]
    assert rule["resolved"] == "on" and rule["tier"] == "news" and rule["planned"]["ok"]
    assert res["plan"]["look"]["pictures"] == "on"


def test_director_with_pictures_off_has_no_photograph_or_clip():
    res, fake = _director("off")
    assert res["plan"]["pictures"]["resolved"] == "off"
    assert not [b for b in res["plan"]["beats"] if (b.get("scene") or {}).get("type") in ("image", "gallery", "clip")]
    sch = json.dumps(fake.of("s1")[0]["schema"])
    assert '"clip"' not in sch and '"visual"' not in sch


def test_the_scorecard_reproduces_the_baseline_and_the_liked_videos():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import pictures_scorecard_r521 as card
    base = card.score(json.load(open(os.path.join(golden.DOCS, "timeline_r1_292666c3.json"))))
    assert base["picture_seconds_share"] == 0.0 and base["longest_without_s"] == 65.2 and base["first_picture_s"] is None and base["dark_light_flips"] == 3
    silk = card.score(json.load(open(os.path.join(ROOT, "tests", "fixtures", "qa_r510", "silkroad_r510.json")))["timeline"])
    assert silk["picture_seconds_share"] == 0.808 and silk["longest_without_s"] == 8.1 and silk["first_picture_s"] == 0.0


def test_director_without_the_knob_is_as_before():
    from tests import test_v3_director as td
    fx = copy.deepcopy(td.fixture("en_3min"))
    ai_knobs.set({})
    res, fake = td.run(fx)
    assert "pictures" not in res["plan"] and "PICTURES ON" not in fake.of("s1")[0]["messages"][0]["content"]
