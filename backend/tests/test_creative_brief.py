"""Slice 2 of docs/AI_FLOW_REDESIGN.md: the Creative Brief contract, the deterministic resolver, the negation corpus (section 5.1) and the stages that read the brief.
No model, no network, USD 0. Knob `creative_brief_on`: OFF is the old behaviour (pinned here too)."""
import json
import os

import pytest

from common import ai_knobs, creative_brief as cb, delivery, looks, plans
from engine import art_direction, background, background_wish, whiteboard_policy
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

HERE = os.path.dirname(__file__)
CORPUS = json.load(open(os.path.join(HERE, "fixtures", "creative_brief", "negation_corpus.json"), encoding="utf-8"))["rows"]

# What the keyword reader is KNOWN to get wrong (the corpus is the truth, not the reader). Strict: a row listed here that starts passing fails the test, so the list stays honest.
# Every one is a MISS (the wish is not read, nothing changes for the creator: today's behaviour) except en-088, a harmless "want captions" (captions are on anyway).
# These are the phrasings slice 3 (the model reading) is for.
KNOWN_MISSES = {
    "en-088": "'watch everything with subtitles' is the topic; read as a wish FOR captions (the default: no effect)",
    "en-289": "'I hate background music, leave it out': the refusal refers back with 'it'",
    "en-291": "'silent video with text only': no narration is implied, never named",
    "es-299": "'no le pongas música': a pronoun between the verb and the thing",
    "es-300": "'Odio la música de fondo, quítala': the refusal refers back with a pronoun",
    "es-301": "'por favor sin pizarras': the plural is not in the whiteboard word list",
    "es-302": "'El video no debe tener subtítulos': 'no debe tener' is not a known refusal form",
}


@pytest.fixture(autouse=True)
def _knob_off_after():
    yield
    cb.use(None)
    ai_knobs.set({})


def _problems(row):
    words = cb.read_words(row["text"])
    out = []
    for field, exp in row["expect"].items():
        got = words.get(field)
        if not cb.sure(got) or got["stance"] != exp[0] or (len(exp) > 1 and got["value"] != exp[1]):
            out.append((field, exp, got and (got["stance"], got["value"], got["confidence"])))
    for field in row["absent"]:
        if cb.sure(words.get(field)):
            out.append((field, "absent", (words[field]["stance"], words[field]["value"], words[field]["evidence"])))
    return out


# ------------------------------------------------------------------------------ the negation corpus
def test_the_corpus_has_the_shape_the_design_asks_for():
    langs = {r["lang"] for r in CORPUS}
    assert len(CORPUS) >= 150 and {"en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi"} <= langs
    assert sum(r["lang"] in ("en", "es") for r in CORPUS) >= 150
    for kind in ("asked", "refused", "topic", "absent", "hard", "held_out"):
        assert any(r["kind"] == kind for r in CORPUS), kind
    assert len({r["id"] for r in CORPUS}) == len(CORPUS) and len({r["text"] for r in CORPUS}) == len(CORPUS)
    assert all(set(r["expect"]) <= set(cb.FIELDS) and set(r["absent"]) <= set(cb.FIELDS) for r in CORPUS)


@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_keyword_reader_against_the_corpus(row):
    problems = _problems(row)
    if row["id"] in KNOWN_MISSES:
        assert problems, f"{row['id']} is listed as a known miss but is read correctly now: remove it from KNOWN_MISSES"
    else:
        assert not problems, f"{row['text']!r}: {problems}"


def test_evidence_is_always_a_quote_of_the_request():
    for row in CORPUS:
        for field, f in cb.read_words(row["text"]).items():
            assert f["source"] == "words" and f["evidence"] and f["evidence"].casefold() in cb.norm(row["text"]).casefold(), (row["id"], field, f)


def test_a_known_miss_never_reverses_a_refusal():
    """The keyword reader may MISS a wish; it must never turn a refusal into a wish for the thing, or a topic into a sure refusal."""
    for row in CORPUS:
        words = cb.read_words(row["text"])
        for field, exp in row["expect"].items():
            got = words.get(field)
            if exp[0] == "refuse" and cb.sure(got):
                assert got["stance"] == "refuse" or (field == "look" and got["value"] != "whiteboard"), (row["id"], field, got)
        for field in row["absent"]:
            got = words.get(field)
            assert not (cb.sure(got) and got["stance"] == "refuse"), (row["id"], field, got)
            assert not (field == "narration" and cb.sure(got)), (row["id"], got)


def test_the_corpus_score_is_reported():
    wrong = [r["id"] for r in CORPUS if _problems(r)]
    assert sorted(wrong) == sorted(KNOWN_MISSES)
    held = [r for r in CORPUS if r["kind"] == "held_out"]
    assert len(held) == 20 and sum(bool(_problems(r)) for r in held) == 6   # the batch nothing was tuned on: 14 of 20 read right, 6 missed, 0 reversed


# ------------------------------------------------------------------------------ the two proven failures: old behaviour with the knob off, fixed with it on
NO_WB = "Explain photosynthesis. No whiteboard please."
PLAIN_WHITE = "Explain inflation on a plain white background"


def test_knob_off_the_old_readers_answer_exactly_as_before(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    assert not cb.enabled()
    assert looks.wishes(NO_WB) == ["whiteboard"] and looks.resolve(NO_WB)["style"] == "whiteboard"          # the proven failure S2a, still reachable
    assert whiteboard_policy.wish(None, NO_WB) == "no"
    assert art_direction.asked(NO_WB, {}) == {"look": "whiteboard", "cast": [], "board": False, "by": "words", "n": None}
    assert background_wish.request_wish(PLAIN_WHITE) == {"kind": "loop", "look": "light"}                    # the proven failure S2b
    assert background_wish.request_wish("explain taxes, plain background") == {"kind": "none"}
    assert background_wish.request_wish("with a purple 3D background") == {"kind": "loop", "look": "brand"}


def test_knob_on_no_whiteboard_is_a_refusal_for_every_reader(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    cb.use(True)
    assert looks.wishes(NO_WB) == [] and whiteboard_policy.wish(None, NO_WB) == "no"
    r = looks.resolve(NO_WB)
    assert r["style"] == "auto" and r["asked"] == [] and r["note"] is None                                   # the pre-video note can no longer say "whiteboard"
    assert art_direction.asked(NO_WB, {}) is None
    cands = art_direction.candidates(skill_ids=["explainer-education"], photos=None, deck=False, research_mode="encyclopedia", minutes=1.0, options={}, prompt=NO_WB)
    assert cands == ["footage"]                                                                              # Auto does not offer the refused look either
    assert "whiteboard" in art_direction.candidates(skill_ids=["explainer-education"], photos=None, deck=False, research_mode="encyclopedia", minutes=1.0, options={}, prompt="Explain photosynthesis")
    d = art_direction.decide(NO_WB, options={}, skill_ids=["explainer-education"], minutes=1.0)
    assert d.look == "real"
    for text in ("Explain photosynthesis as a whiteboard video", "Explica la fotosíntesis estilo pizarra"):  # a wish still works
        assert looks.wishes(text) == ["whiteboard"] and whiteboard_policy.wish(None, text) == "whiteboard"
        assert art_direction.asked(text, {})["look"] == "whiteboard"
    assert looks.wishes("The history of the whiteboard") == []                                               # the topic is not a wish
    assert looks.wishes("real footage only, no whiteboard") == ["real"]
    assert whiteboard_policy.wish("whiteboard", NO_WB) == "whiteboard"                                       # the form choice wins over the words


def test_knob_on_the_first_video_is_not_given_a_refused_look(monkeypatch):
    from common import first_video
    cb.use(True)
    assert first_video._refuses_first_look(NO_WB) and not first_video._refuses_first_look("Explain photosynthesis")
    cb.use(False)
    assert not first_video._refuses_first_look(NO_WB)


def test_knob_on_background_colour_and_motion_are_two_fields():
    cb.use(True)
    w = background_wish.request_wish(PLAIN_WHITE)
    assert w == {"kind": "none", "colour": "light", "look": "light"}                                         # a STILL background that is light: no loop
    assert cb.background_theme(w) == "paper" and background_wish.wish_theme(w) == "paper"
    assert background_wish.request_wish("explain taxes, plain background") == {"kind": "none"}
    assert background_wish.request_wish("Explain inflation with a white background") == {"kind": "colour", "colour": "light", "look": "light"}   # a colour alone asks for no motion
    assert background_wish.request_wish("with a purple 3D background") == {"kind": "loop", "colour": "brand", "look": "brand"}
    assert background_wish.request_wish("with an animated background") == {"kind": "animated"}
    assert background_wish.request_wish("with a dark background") == {"kind": "colour", "colour": "dark"} and cb.background_theme({"colour": "dark"}) == "midnight"
    assert background_wish.request_wish("Explain inflation with no background music") is None
    assert background_wish.request_wish("How volcanoes erupt") is None
    assert background.request_wish is background_wish.request_wish                                           # the engine reads the same function
    chosen = background.choose("x", {"theme": "paper", "mood": "calm", "title": "t"}, None, None, {"kind": "colour", "colour": "light", "look": "light"})
    assert chosen["by"] != "request"                                                                         # a colour alone never forces a loop: the mood chooses, as with no wish
    assert art_direction._honouring_choices(["footage", "whiteboard"], {}, "with a white background") == ["footage", "whiteboard"]


def test_the_director_reads_the_separated_wish():
    import inspect
    from engine.v3 import director
    src = inspect.getsource(director._direct_v3)
    assert 'creative_brief.background_theme(bg_wish)' in src and 'bg_wish.get("kind") != "colour"' in src and 'creative_brief.refuses(prompt, "board_scenes")' in src


# ------------------------------------------------------------------------------ the contract
def test_a_raw_reading_is_cleaned_evidence_must_be_real_unknown_things_are_dropped_or_kept_as_unmapped():
    prompt = "How bees dance. No music please, and make the bees sparkle."
    raw = {"music": {"value": "music", "stance": "refuse", "evidence": "No music please", "confidence": "high"},
           "captions": {"value": "captions", "stance": "refuse", "evidence": "no captions", "confidence": "high"},          # the quote is not in the request: dropped
           "look": {"value": "hologram", "stance": "want", "evidence": "How bees dance", "confidence": "high"},              # not a value of the field: dropped
           "sparkle": {"value": True, "evidence": "make the bees sparkle"},                                                 # fits no field: kept, with its quote
           "invented": {"value": 1, "evidence": "not in the text"},
           "unmapped": [{"wish": "sparkling bees", "evidence": "make the bees sparkle"}, {"wish": "x", "evidence": "nowhere"}]}
    got = cb.clean(raw, prompt)
    assert set(got["fields"]) == {"music"} and got["fields"]["music"]["source"] == "words"
    assert got["unmapped"] == [{"wish": "sparkle", "evidence": "make the bees sparkle"}, {"wish": "sparkling bees", "evidence": "make the bees sparkle"}]
    assert cb.clean("nonsense", prompt) == {"fields": {}, "unmapped": []}


FLAGS = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}


def test_precedence_form_then_words_then_template_then_inferred():
    words = "How bees dance, with calm music"
    f = cb.resolve(words, {"music": "off"}, flags=FLAGS)["fields"]["music"]
    assert (f["source"], f["stance"], f["status"], f["reason"]) == ("form", "refuse", "applied", "form_choice_wins")   # the form wins; the words are kept as the conflict
    assert f["conflict"] == {"value": "music", "stance": "want", "source": "words", "evidence": "with calm music"}
    f = cb.resolve("How bees dance, no music", {"music": "auto"}, flags=FLAGS)["fields"]["music"]                      # the form's default is not a choice
    assert (f["source"], f["stance"], f["status"]) == ("words", "refuse", "applied")
    tpl = {"captions": {"value": "captions", "stance": "refuse", "confidence": "high"}}
    inf = {"captions": {"value": "captions", "stance": "want", "confidence": "high"}}
    assert cb.resolve("How bees dance", {}, flags=FLAGS, template=tpl, inferred=inf)["fields"]["captions"]["source"] == "template"
    assert cb.resolve("How bees dance, no captions", {}, flags=FLAGS, template={"captions": {"value": "captions", "stance": "want", "confidence": "high"}})["fields"]["captions"]["source"] == "words"
    assert cb.resolve("How bees dance", {}, flags=FLAGS, inferred=inf)["fields"]["captions"]["source"] == "inferred"
    assert cb.resolve("How bees dance", {}, flags=FLAGS) == {"v": 1, "fields": {}, "unmapped": []}                      # nothing asked: only defaults, nothing listed
    for name, opts, text in (("look", {"style": "real"}, "as a whiteboard video"), ("look", {"look": "whiteboard"}, "real footage only"), ("captions", {"captions": False}, "with captions"),
                             ("background_colour", {"theme": "midnight"}, "on a white background")):
        f = cb.resolve("How bees dance, " + text, opts, flags=FLAGS)["fields"][name]
        assert f["source"] == "form" and f["conflict"]["source"] == "words", name


def test_low_confidence_never_enforces_and_a_sure_reading_beats_an_unsure_one():
    f = cb.resolve("What would a world without music be like?", {}, flags=FLAGS)["fields"]["music"]
    assert (f["confidence"], f["status"], f["reason"]) == ("low", "ignored", "not_sure")
    ev = cb.apply({"prompt": "x"}, cb.resolve("What would a world without music be like?", {}, flags=FLAGS))
    assert "music" not in ev
    unsure = {"music": {"value": "music", "stance": "refuse", "evidence": "music", "confidence": "low"}}
    assert cb.resolve("How music works", {}, flags=FLAGS, reading=unsure)["fields"]["music"]["status"] == "ignored"


def test_availability_and_owner_rules_are_applied_in_the_resolver():
    f = cb.resolve("The water cycle as a cartoon", {}, flags=FLAGS)["fields"]["look"]
    assert (f["value"], f["status"], f["reason"]) == ("cartoon", "not_available", "cartoon_select_in_form")           # R323 stays
    assert cb.resolve("x", {"style": "cartoon"}, flags=FLAGS)["fields"]["look"]["status"] == "applied"                  # selected in the form
    f = cb.resolve("Explain cells as a whiteboard video", {}, flags={**FLAGS, "whiteboard": False})["fields"]["look"]
    assert (f["status"], f["reason"]) == ("not_available", "whiteboard_soon")
    assert cb.resolve("Explain cells as a whiteboard video", {}, flags=FLAGS)["fields"]["look"]["status"] == "applied"
    fields = cb.resolve("A day in Tokyo. No narration, for TikTok, speak slowly, no sound effects, a top 5. Use my script word for word.", {}, flags=FLAGS)["fields"]
    assert {k: (v["status"], v["reason"]) for k, v in fields.items()} == {
        "narration": ("not_available", "no_narration_soon"), "platform": ("not_available", "platform_in_form"), "pace": ("not_available", "pace_soon"),   # slice 8: the pace is its own field, "not possible yet" while the knob pace_on is off
        "sound_effects": ("not_available", "sound_effects_fixed"), "structure": ("not_checked", "structure_noted"), "script_mode": ("not_available", "script_mode_soon")}
    assert all(v["reason"] in delivery.REASON_TEXT for v in fields.values())


def test_apply_turns_the_brief_into_the_typed_switches_the_form_sends():
    event = {"prompt": "x", "captions": True}
    brief = cb.resolve("How bees dance. No music, no captions.", event, flags=FLAGS)
    out = cb.apply(event, brief)
    assert out["music"] == "off" and out["captions"] is False and event == {"prompt": "x", "captions": True}            # a new dict
    assert cb.apply(event, cb.resolve("How bees dance with music and with subtitles", event, flags=FLAGS)) == event
    assert cb.apply(event, None) == event


def test_every_non_default_field_has_exactly_one_line_in_the_delivery_record():
    text = "A 30 second video about bees, no music, no captions, plain white background, not a whiteboard, for TikTok. No narration."
    brief = cb.resolve(text, {}, flags=FLAGS)
    plan = {"captions": False, "theme": "paper", "beats": [{"narration": "x", "scene": {"type": "title"}}], "look": {"applied": "real"}}
    entries = cb.delivery_entries(brief, plan)
    assert sorted(e["field"] for e in entries) == sorted(brief["fields"]) and len(brief["fields"]) == 8
    by = {e["field"]: e for e in entries}
    assert by["music"] == {"field": "music", "status": "applied", "asked": "no music", "source": "words", "delivered": "none", "evidence": "no music"}
    assert by["captions"]["delivered"] == "off" and by["background_colour"]["delivered"] == "light" and by["background_motion"]["delivered"] == "still"
    assert by["look"]["asked"] == "no whiteboard" and by["look"]["status"] == "applied" and by["look"]["delivered"] == "real"
    assert by["platform"]["status"] == "not_available" and by["narration"]["reason"] == "no_narration_soon"
    rec = delivery.build(event={"music": "off", "captions": False}, plan=plan, warnings=[], info={"grounding": {"checked": 1}}, brief_entries=entries)
    assert [e["field"] for e in rec].count("music") == 1 and rec[0]["source"] == "words"                               # the brief's line, not a second one from the switch
    assert all(e["status"] in delivery.STATUSES and delivery.line(e, "es") is not None for e in rec)
    wrong = cb.delivery_entries(brief, {**plan, "music": {"track": "t1"}, "captions": True})                            # the plan did not obey: the record says so
    assert {e["field"]: e["status"] for e in wrong}["music"] == "adapted" and {e["field"]: e["status"] for e in wrong}["captions"] == "adapted"


def test_a_document_bound_to_the_request_asks_for_nothing():
    own = "Summarise my notes"
    full = own + "\n\n<document>We used a whiteboard video with a purple 3D background. No music.</document>"
    cb.use(True)
    assert looks.wishes(full) == ["whiteboard"]                                                                         # unbound: the longer text is read as it is
    cb.bind(full, own)
    assert looks.wishes(full) == [] and whiteboard_policy.wish(None, full) == "auto" and background_wish.request_wish(full) is None
    assert cb.for_event({}, own, full)["fields"] == {}


# ------------------------------------------------------------------------------ the knob, and the plan step end to end (model stubbed, moto)
def test_the_knob_is_off_by_default_and_travels_with_the_ai_knobs():
    assert plans.KNOBS[cb.KNOB][:2] == (False, "bool") and cb.KNOB in ai_knobs.BOOL
    assert cb.KNOB not in ai_knobs.from_config(plans.clean_config({}))
    assert not cb.enabled()
    ai_knobs.set({cb.KNOB: True})
    assert cb.enabled()
    cb.use(False)
    assert not cb.enabled()                                                                                             # the request side's own answer wins
    cb.use(None)
    assert cb.enabled()


def _plan_step(plan_env, monkeypatch, video_id, ai):
    import boto3
    from engine import research
    from engine.handlers import plan_handler
    from engine.v3 import stages
    from tests.test_v3_director import Fake, fixture
    for k in ("WHITEBOARD", "BG_ANIMATED"):
        monkeypatch.setenv(k, "1")
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_LOOPS", "PRESENTERS"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setattr(research, "gather_notes", lambda topic, **k: ("", []))
    fx = fixture("en_3min")
    monkeypatch.setattr(stages, "llm_chat", Fake(fx))
    ev = {**start_video(plan_env, video_id), "target_minutes": 3, "prompt": "How vaccines work. No music, no captions, no whiteboard please, on a plain white background.", "ai": ai}
    state = plan_handler.handler(ev, None)
    assert state["plot"]["legit"]
    item = plan_env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    plan = json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read())
    return item, plan


def test_the_plan_step_with_the_knobs_on_honours_the_words_and_records_them(plan_env, monkeypatch):
    item, plan = _plan_step(plan_env, monkeypatch, "cb-on", {cb.KNOB: True, delivery.KNOB: True})
    assert plan["music_mode"] == "off" and "music" not in plan and plan["captions"] is False
    assert plan["theme"] == "paper" and "background" not in plan                                                        # light and still: no loop, no moving background
    assert (plan.get("look") or {}).get("applied") != "whiteboard" and not any(b["scene"]["type"] == "whiteboard" for b in plan["beats"])
    assert set(plan["creative_brief"]["fields"]) == {"music", "captions", "look", "board_scenes", "background_motion", "background_colour"}
    rec = delivery.loads(item["delivery"])
    by = {e["field"]: e for e in rec}
    assert rec == plan["delivery"] and by["music"]["status"] == by["captions"]["status"] == by["background_motion"]["status"] == by["background_colour"]["status"] == "applied"
    assert by["music"]["source"] == "words" and by["music"]["evidence"] == "No music" and by["look"]["asked"] == "no whiteboard"
    assert delivery.view({**item, "status": "COMPLETE"}, "en")["delivery"][0]["field"] == "music"


def test_the_plan_step_with_the_knobs_off_is_what_it_was(plan_env, monkeypatch):
    item, plan = _plan_step(plan_env, monkeypatch, "cb-off", {})
    assert "creative_brief" not in plan and "delivery" not in plan and "delivery" not in item
    assert plan.get("music_mode") != "off" and plan["captions"] is True                                                 # the words do nothing, as before
