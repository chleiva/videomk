"""AI flow slice 7, script mode (docs/SCRIPT_MODE.md; design docs/AI_FLOW_REDESIGN.md section 4.6). Deterministic: no model, no network, USD 0.00.

What is pinned here:
  * the heuristic that asks the ONE question (corpus tests/fixtures/script_mode/corpus.json: positives and negatives in EN, ES, FR, DE; "make a video about ..." never asks);
  * the declarations in words (and their negations), and the creator's text without the sentence that declared it;
  * the beats are cut by code and hold exactly the creator's words, in order, inside the engine's beat limits;
  * the decision's precedence (form > document chip > words > look of the text) and the knob;
  * VERBATIM ENFORCEMENT: a planner stub that rewrites, drops and adds beats still yields a plan whose narration is the creator's text, word for word; the length and fact
    steps do not touch it (no lengthening, no cut, no rewrite call);
  * the quote: the length follows the text, the price is the price of that length, the text binds the price token, a text over the longest video is an issue (never cut);
  * the review's line ("Your text, as written (1 min 5 s)") and the question with its two answers, English and Spanish;
  * the delivery record's line, the timeline's "no stretch, no cut" rule, the plan step's fingerprint check, the Create field.
"""
import json
import os

import pytest

from common import creative_brief as cb
from common import delivery, script_mode as sm, understood as un

HERE = os.path.dirname(__file__)
CORPUS = json.load(open(os.path.join(HERE, "fixtures", "script_mode", "corpus.json"), encoding="utf-8"))["rows"]
STORY = ("Hello everyone, and welcome back to the channel. Today I want to tell you about the night my grandmother crossed the border with nothing but a suitcase. "
         "She was nineteen years old. The train left at midnight, and nobody on board said a word. When it stopped in the fields, she thought it was over. It was not. "
         "A farmer opened the door and pointed to the trees. She ran, and she never looked back. Sixty years later, she still keeps that suitcase under her bed.")


# ---------------------------------------------------------------------------------------------- the heuristic (the one question)
@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_corpus_row_is_asked_about_only_when_it_clearly_looks_like_a_script(row):
    assert sm.looks_like_script(row["text"]) is row["looks_like_script"], (row["id"], sm.script_signals(row["text"]))


def test_the_corpus_has_positives_and_negatives_in_english_and_spanish_and_make_a_video_rows():
    langs = {(r["lang"], r["looks_like_script"]) for r in CORPUS}
    assert {("en", True), ("en", False), ("es", True), ("es", False)} <= langs
    assert sum(1 for r in CORPUS if not r["looks_like_script"]) >= 15
    assert any("make a video about" in r["text"].lower() for r in CORPUS) and any("haz un video sobre" in r["text"].lower() for r in CORPUS)


@pytest.mark.parametrize("lead", ["Make a video about this: ", "Create a short video from this. ", "I want a video about my grandmother. ", "Haz un video sobre esto: ",
                                  "Can you make a video about it? ", "Explain this to kids. ", "Quiero un vídeo sobre mi abuela. "])
def test_a_request_in_front_of_a_finished_story_is_never_asked_about(lead):
    assert sm.looks_like_script(STORY) is True
    assert sm.looks_like_script(lead + STORY) is False


# ---------------------------------------------------------------------------------------------- the declaration in words
@pytest.mark.parametrize("text", ["Use my text as written:", "Please read this exactly as written.", "word for word please", "Narrate my script verbatim.", "Read my script word for word",
                                  "Don't change my text.", "do not rewrite a single word", "keep my words as is", "Usa mi guion tal cual.", "Léelo tal cual:", "sin cambiar nada",
                                  "No cambies mi texto.", "palabra por palabra", "lee mi texto exactamente", "al pie de la letra", "mot pour mot", "Wort für Wort", "parola per parola",
                                  "sem mudar nada", "Read this exactly: hello"])
def test_declarations_in_the_app_languages_are_read(text):
    assert sm.declared(text), text


@pytest.mark.parametrize("text", ["Don't read my script word for word, summarise it", "no lo leas palabra por palabra", "A video about how to read a script", "Make a video about word games",
                                  "Explain how actors learn their lines", "rewrite my text in simpler words", "My text: Rain begins as vapour."])
def test_a_negated_declaration_or_a_mere_mention_is_not_one(text):
    assert sm.declared(text) is None, text


@pytest.mark.parametrize("prompt, text", [
    ("Read this exactly: " + STORY, STORY),
    (STORY + " Please use my text as written.", STORY),
    ("Use my script word for word. " + STORY, STORY),
    ("Usa mi guion tal cual: La lluvia empieza como vapor. Sube y se enfría.", "La lluvia empieza como vapor. Sube y se enfría."),
    (STORY, STORY),
])
def test_the_creator_text_is_the_request_without_the_sentence_that_declared_it(prompt, text):
    got, src = sm.creator_text(prompt)
    assert (got, src) == (text, "prompt")


def test_a_document_is_narrated_whole_whatever_the_request_says():
    assert sm.creator_text("Read this exactly", "Para one.\n\nPara two.") == ("Para one.\n\nPara two.", "document")


# ---------------------------------------------------------------------------------------------- beats by code
LONG_SENTENCE = ("In the spring of that year, after the floods had gone and the roads were open again, the farmers of the valley, who had lost their seed, their tools, "
                 "and in many cases their houses, met in the church hall, where the priest, the teacher and the mayor, each speaking in turn and none of them for long, "
                 "explained how the loans would work, who would sign for them, when the first payments would fall due, and what would happen to anyone who could not pay on time.")


@pytest.mark.parametrize("text", [r["text"] for r in CORPUS if r["looks_like_script"]] + [" ".join([STORY] * 12), "It is 3.5 km away, e.g. near St. Mary's. Costs 2.50 USD... Really?! Yes. " * 3, LONG_SENTENCE, "Para one is short. It ends here.\n\nPara two starts. " + STORY])
def test_the_beats_hold_exactly_the_creator_words_in_order_inside_the_beat_limits(text):
    beats = sm.split_beats(text)
    assert " ".join(beats).split() == text.split()   # same words, same order, same punctuation
    assert 1 <= len(beats) <= sm.MAX_BEATS
    for b in beats:
        assert sm.BEAT_MIN <= len(b.split()) <= sm.HARD_BEAT_WORDS and len(b) <= sm.HARD_BEAT_CHARS + 60, b


def test_beats_end_at_sentence_ends_and_a_paragraph_end_closes_a_beat():
    beats = sm.split_beats("The first paragraph has one full sentence of eight words.\n\nThe second paragraph starts here and goes on for a while. It has two sentences.")
    assert beats[0] == "The first paragraph has one full sentence of eight words."
    assert all(b.rstrip()[-1] in ".!?" for b in sm.split_beats(STORY))


def test_a_sentence_too_long_for_one_beat_is_cut_at_clause_marks_never_reworded():
    beats = sm.split_beats(LONG_SENTENCE)
    assert len(beats) >= 2 and all(b.rstrip()[-1] in ",.;:" for b in beats)


def test_a_very_long_text_packs_more_words_per_beat_and_stays_under_the_beat_cap():
    text = " ".join([STORY] * 22)   # about 1,900 words
    beats = sm.split_beats(text)
    assert len(beats) <= sm.MAX_BEATS and " ".join(beats).split() == text.split()


# ---------------------------------------------------------------------------------------------- length
def test_the_length_is_the_estimated_speech_of_every_beat_plus_the_timeline_silences():
    from engine import length, timeline
    assert (sm.LEAD_S, sm.TAIL_S) == (timeline.LEAD, timeline.TAIL)
    beats = sm.split_beats(STORY)
    want = sum(length.estimate_speech(b, "en") + timeline.LEAD + timeline.TAIL for b in beats)
    assert sm.seconds(STORY, "en") == round(want, 1)
    assert 25 < sm.seconds(STORY, "en") < 45   # 86 words: about 33 s
    assert sm.minutes_of(33.0) == 0.55 and sm.minutes_of(5.0) == 0.25


def test_the_engine_limits_the_splitter_keeps_are_the_engine_s_own():
    from engine import plan
    assert sm.HARD_BEAT_WORDS == plan.MAX_BEAT_WORDS and sm.BEAT_MIN == plan.MIN_BEAT_WORDS and sm.MAX_BEATS < plan.MAX_BEATS
    import sf_launcher
    from common import pricing
    assert sm.MAX_MINUTES == sf_launcher.MAX_MINUTES == pricing.MAX_MINUTES


# ---------------------------------------------------------------------------------------------- the decision
def test_the_knob_off_decides_ours_for_everything():
    for p in ("Read this exactly: " + STORY, STORY):
        d = sm.decide(p, form="as_written", on=False)
        assert (d.mode, d.reason, d.price_key()) == ("ours", "knob_off", "")


def test_precedence_form_then_document_then_words_then_the_look_of_the_text():
    assert sm.decide("Read this exactly: " + STORY, form="about", on=True).mode == "ours"   # the form's answer wins over the words
    d = sm.decide(STORY, form="as_written", on=True)
    assert (d.mode, d.source, d.text_from, d.fixed) == ("creator_text", "form", "prompt", True)
    d = sm.decide("Read this exactly: " + STORY, on=True)
    assert (d.mode, d.source, d.evidence) == ("creator_text", "words", "Read this exactly")
    assert sm.decide(STORY, on=True).mode == "ask"                     # looks like a script, nobody said: the question
    assert sm.decide("Make a video about the history of coffee in Ethiopia", on=True).mode == "ours"
    doc = [{"id": "a" * 16, "role": "reference", "mode": "verbatim", "mode_source": "user"}]
    d = sm.decide("Make it lovely", documents=doc, document_text=STORY, on=True)
    assert (d.mode, d.source, d.text_from, d.words) == ("creator_text", "document", "document", len(STORY.split()))
    notes = [{"id": "a" * 16, "role": "reference", "mode": "brief", "mode_source": "default"}]
    assert sm.decide(STORY, documents=notes, document_text=STORY, on=True).mode == "ours"          # the chip says Notes: a video about it, no question
    assert sm.decide("x", form="as_written", documents=notes, document_text=STORY, on=True).text_from == "document"
    web = [{"id": "a" * 16, "role": "reference", "mode": "brief", "source": {"site": "BBC"}}]
    assert sm.decide("Read this exactly", form="as_written", documents=web, document_text=STORY, on=True).text_from != "document"   # a web page is always retold (R475)


def test_a_declaration_with_no_text_or_with_a_rewrite_asked_is_not_narrated_as_written():
    assert sm.decide("Use my script word for word.", on=True).reason == "no_text"
    assert sm.decide("Use my text as written but summarise it: " + STORY, on=True).reason == "rewrite_asked"


def test_a_text_longer_than_the_longest_video_is_never_cut_it_is_too_long():
    d = sm.decide("Read this exactly: " + " ".join([STORY] * 25), on=True)
    assert d.mode == "creator_text" and d.too_long and not d.fixed and d.reason == "too_long" and d.minutes > sm.MAX_MINUTES and d.price_key() == ""


def test_the_fingerprint_follows_the_words_not_the_spacing():
    assert sm.fingerprint("A  b\nc.") == sm.fingerprint("A b c.") != sm.fingerprint("A b c!")
    d = sm.decide("Read this exactly: " + STORY, on=True)
    assert d.price_key() == f"script:{d.words}:{d.fingerprint}" and "fingerprint" in d.option() and STORY[:20] not in json.dumps(d.option())   # no words in the workflow input (R353)


# ---------------------------------------------------------------------------------------------- VERBATIM ENFORCEMENT: a planner stub that changes the words
def _stub_run(fixed, types=("image", "bullets", "stat", "clip")):
    from engine.v3 import stages
    run = stages.Run.__new__(stages.Run)
    run.fixed, run.fixed_restored, run.types = list(fixed), 0, list(types)
    return run


def test_fix_narration_puts_the_creator_words_back_whatever_the_writer_answered():
    from engine.v3 import stages
    fixed = sm.split_beats(STORY * 3)
    sheet = {"title": "T", "beats": [{"narration": "An improved opening line that the writer liked better.", "scene_type": "image", "intent": "open", "chapter": "One"}]
             + [{"narration": t.replace("suitcase", "bag"), "scene_type": "stat", "intent": f"i{i}"} for i, t in enumerate(fixed[1:])]
             + [{"narration": "", "scene_type": "image", "intent": "breath", "pause": {"hold": 3, "why": "x"}}]}
    out, restored = stages.fix_narration(_stub_run(fixed), sheet)
    assert [b["narration"] for b in out["beats"]] == fixed and restored >= 1
    assert out["beats"][0]["scene_type"] == "image" and out["beats"][1]["scene_type"] == "stat" and out["beats"][1]["intent"] == "i0"   # the pictures are the writer's
    assert not any(b.get("pause") for b in out["beats"])


def test_fix_narration_aligns_when_the_writer_dropped_merged_or_added_beats():
    from engine.v3 import stages
    fixed = sm.split_beats(STORY * 3)
    got = [{"narration": t, "scene_type": "bullets", "intent": f"i{i}"} for i, t in enumerate(fixed)]
    sheet = {"beats": got[:2] + [{"narration": "A beat of the writer's own.", "scene_type": "clip", "intent": "own"}] + got[3:]}   # beat 3 replaced by one of its own
    out, restored = stages.fix_narration(_stub_run(fixed), sheet)
    assert [b["narration"] for b in out["beats"]] == fixed and restored >= 1
    assert out["beats"][3]["intent"] == "i3"


def test_a_planner_stub_that_rewrites_the_words_still_ships_the_creator_text_word_for_word(monkeypatch):
    from tests.test_v3_director import Fake, fixture, run
    fx = fixture("en_3min")
    fixed = [b["narration"] for b in fx["s1"][0]["beats"]]   # the creator's text, one fixed beat per line
    changed = json.loads(json.dumps(fx["s1"][0]))
    changed["beats"][0]["narration"] = "Here is a better opening that the writer wrote instead."
    changed["beats"][5]["narration"] = changed["beats"][5]["narration"].replace("the", "a")
    changed["beats"].pop(9)
    fake = Fake(fx, s1=lambda rec: changed)
    lengthened = []
    monkeypatch.setattr("engine.v3.hooks.length_extension", lambda *a, **k: lengthened.append(1) or {"asked": 0})
    fx = {**fx, "request": {**fx["request"], "options": {"fixed_beats": fixed}}}
    res, fake = run(fx, fake)
    assert res["legit"]
    plan = res["plan"]
    spoken = [b["narration"] for b in plan["beats"] if not b.get("silent")]
    assert spoken == fixed
    assert sm.same_words(" ".join(spoken), " ".join(fixed))
    assert plan["script_mode"]["verified"] is True and plan["script_mode"]["restored_beats"] >= 2
    s1 = fake.of("s1")[0]["user"]
    assert "THE NARRATION IS FIXED" in s1 and f"EXACTLY {len(fixed)} beats" in s1 and fixed[3] in s1
    assert not lengthened and "length" not in res["research"]   # never lengthened, never cut to a length
    assert not fake.of("grounding_rewrite")                      # a fact concern is a note, never a rewrite


def test_settle_fixed_restores_a_beat_a_later_step_changed_and_says_when_it_cannot():
    from engine.v3.director import settle_fixed
    fixed = sm.split_beats(STORY * 2)
    plan = {"beats": [{"narration": t} for t in fixed]}
    plan["beats"][1]["narration"] = "changed"
    rec = settle_fixed(plan, fixed)
    assert rec["verified"] and rec["restored_beats"] == 1 and plan["beats"][1]["narration"] == fixed[1]
    plan["beats"].pop()
    assert settle_fixed(plan, fixed)["verified"] is False


def test_the_fact_check_in_script_mode_flags_and_lists_never_rewrites():
    from engine.v3 import small
    plan = {"beats": [{"narration": "In 1847 the Zorbian Council banned all bicycles in Krelovia, said Mayor Abaro Tunt.", "scene": {"type": "image", "props": {}}}]}
    calls = []

    def flag(system, user, schema, n):
        calls.append("flag")
        return json.dumps({"beats": [{"beat": 1, "verdicts": ["unsupported"] * 6}]})

    def rewrite(*a, **k):
        calls.append("rewrite")
        return json.dumps({"beats": [{"beat": 1, "text": "Something else."}]})

    g = small.grounding_check_and_rewrite(plan, ["no notes about this"], flag, rewrite, request=plan["beats"][0]["narration"], brief="", review_claims=False, flag_only=True)
    assert calls == ["flag"] and plan["beats"][0]["narration"].startswith("In 1847 the Zorbian")
    assert g["unverified"] and all(u["action"] == "kept" for u in g["unverified"]) and g["kept_unverified"] == len(g["unverified"])


def test_pronunciation_help_never_changes_the_caption_words():
    from engine import pronounce
    plan = {"beats": [{"narration": "Visit Worcester in 2026, about 3.5 km from the M5."}], "say": {"Worcester": "Wuster"}}
    assert plan["beats"][0]["narration"] == "Visit Worcester in 2026, about 3.5 km from the M5."
    assert pronounce.spoken(plan, plan["beats"][0]).split()[1] == "Wuster"   # only the audio text, never the narration (captions)
    assert pronounce._clean("Worcester", "Wus ter") is None   # a respelling with another number of words is refused   # noqa: SLF001


# ---------------------------------------------------------------------------------------------- the plan step and the timeline
def test_the_plan_step_reads_the_text_again_and_checks_the_fingerprint():
    from engine.handlers import plan_handler as ph
    d = sm.decide("Read this exactly: " + STORY, on=True)
    beats, rec = ph.script_beats({"script_mode": d.option()}, "Read this exactly: " + STORY, "u1")
    assert beats == sm.split_beats(STORY) and rec["beats"] == len(beats)
    beats, rec = ph.script_beats({"script_mode": d.option()}, "Read this exactly: " + STORY + " Extra.", "u1")
    assert beats is None and rec["verified"] is False and rec["reason"] == "fingerprint"
    assert ph.script_beats({}, STORY, "u1") == (None, None)
    doc_d = sm.decide("x", form="as_written", documents=[{"id": "b" * 16, "role": "reference", "mode": "brief"}], document_text=STORY, on=True)
    beats, rec = ph.script_beats({"script_mode": doc_d.option(), "documents": [{"id": "b" * 16, "mode": "brief"}]}, "x", "u1",
                                 read=lambda key: json.dumps({"text": STORY}).encode())
    assert beats == sm.split_beats(STORY)


def test_the_timeline_neither_stretches_nor_cuts_a_verified_creator_text():
    from engine.handlers import timeline_handler as th
    assert th.fixed_text({"script_mode": {"mode": "creator_text", "verified": True}})
    assert not th.fixed_text({"script_mode": {"mode": "creator_text", "verified": False}}) and not th.fixed_text({})


# ---------------------------------------------------------------------------------------------- the brief, the review lines, the delivery record
def test_the_brief_reads_the_new_declarations_and_the_launcher_decision_makes_it_applied():
    flags = {"whiteboard": True}
    f = cb.resolve("Sin cambiar nada: La lluvia empieza como vapor.", {}, flags=flags)["fields"]["script_mode"]
    assert (f["value"], f["status"], f["reason"]) == ("creator_text", "not_available", "script_mode_soon")   # no decision from the launcher (knob off): as before
    f = cb.resolve("Sin cambiar nada: La lluvia empieza como vapor.", {"script_mode": {"mode": "creator_text", "source": "words"}}, flags=flags)["fields"]["script_mode"]
    assert (f["status"], f["source"]) == ("applied", "words")
    f = cb.resolve(STORY, {"script_mode": {"mode": "creator_text", "source": "form"}}, flags=flags)["fields"]["script_mode"]
    assert (f["status"], f["source"]) == ("applied", "form")
    f = cb.resolve("Use my script word for word.", {"script_mode": {"mode": "ours", "reason": "no_text"}}, flags=flags)["fields"]["script_mode"]
    assert (f["status"], f["reason"]) == ("not_available", "no_text")


@pytest.mark.parametrize("loc, applied, ask, a1, a2, long_", [
    ("en", "Your text, as written (33 s)", "Use your text as written?", "As written", "Make a video about it", "Your text is about 14 min; the longest video is 12 min"),
    ("es", "Tu texto, tal como está (33 s)", "¿Usar tu texto tal como está?", "Tal como está", "Hacer un video sobre él", "Tu texto dura unos 14 min; el máximo es 12 min"),
])
def test_the_review_lines_in_english_and_spanish(loc, applied, ask, a1, a2, long_):
    e = un.script_line({"mode": "creator_text", "source": "words", "seconds": 33, "too_long": False}, loc, "Read this exactly")
    assert (e["kind"], e["line"], e["evidence"], e["code"]) == ("applied", applied, "Read this exactly", "script.as_written")
    q = un.script_line({"mode": "ask", "source": "inferred"}, loc)
    assert (q["kind"], q["line"]) == ("ask", ask) and [(a["label"], a["apply"]) for a in q["answers"]] == [(a1, {"script_mode": "as_written"}), (a2, {"script_mode": "about"})]
    t = un.script_line({"mode": "creator_text", "source": "form", "seconds": 790, "too_long": True, "max_minutes": 12}, loc)
    assert (t["kind"], t["line"]) == ("not_available", long_) and [a["apply"] for a in t["answers"]] == [{"script_mode": "about"}]   # the one way on; never cut
    assert un.script_line({"mode": "ours"}, loc) is None and un.script_line(None, loc) is None
    assert un._length(100, loc) == "1 min 40 s" and un._length(600, loc) == "10 min"   # noqa: SLF001


def test_the_script_line_always_survives_the_cap_of_four_and_replaces_the_brief_reading():
    four = [un._item(f"x{i}", f, "not_available", "words", "l") for i, f in enumerate(("music", "captions", "look", "voice"))] + [un._item("script.verbatim", "script_mode", "applied", "words", "old")]   # noqa: SLF001
    got = un.with_script(four, {"mode": "ask"}, "en")
    assert len(got) == 4 and got[-1]["kind"] == "ask" and not any(e["code"] == "script.verbatim" for e in got)
    assert un.with_script(None, None, "en") == []


def test_the_delivery_record_says_your_text_was_used_as_written():
    plan = {"beats": [{"narration": "x " * 10}], "script_mode": {"mode": "creator_text", "verified": True}}
    rec = delivery.from_request({"script_mode": {"mode": "creator_text", "source": "form"}}, plan, {})
    (e,) = [x for x in rec if x["field"] == "script_mode"]
    assert (e["status"], e["reason"]) == ("applied", "script_as_written")
    assert delivery.line(e, "en") == "Your text was used as written: every word, in your order."
    assert delivery.line(e, "es") == "Usamos tu texto tal como está: cada palabra, en tu orden."
    plan["script_mode"]["verified"] = False
    (e,) = [x for x in delivery.from_request({"script_mode": {"mode": "creator_text"}}, plan, {}) if x["field"] == "script_mode"]
    assert e["status"] == "adapted" and "could not confirm" in delivery.line(e, "en")
    (e,) = [x for x in delivery.from_request({"script_mode": {"mode": "ours", "reason": "rewrite_asked"}}, {"beats": []}, {}) if x["field"] == "script_mode"]
    assert e["status"] == "not_available" and delivery.line(e, "en").startswith("You asked us to rewrite")
    brief = cb.resolve(STORY, {"script_mode": {"mode": "creator_text", "source": "form"}}, flags={"whiteboard": True})
    (b,) = [x for x in cb.delivery_entries(brief, {"script_mode": {"verified": True}}) if x["field"] == "script_mode"]
    assert (b["status"], b["reason"], b["delivered"]) == ("applied", "script_as_written", "as written")
    assert un.title(b, "en") == "Your text, as written" and un.title(b, "es") == "Tu texto, tal como está"   # the same words as the line before Create


# ---------------------------------------------------------------------------------------------- Create's field
def test_create_accepts_the_answer_and_refuses_anything_else():
    import sf_launcher as sl
    assert sl.validate_options({"script_mode": "as_written"})["script_answer"] == "as_written"
    assert "script_answer" not in sl.validate_options({})
    with pytest.raises(sl.BadRequest):
        sl.validate_options({"script_mode": "verbatim"})


def test_the_too_long_answer_names_both_lengths_and_starts_nothing():
    import sf_launcher as sl
    d = sm.decide("Read this exactly: " + " ".join([STORY] * 25), on=True)
    r = sl.script_too_long(d, "en")
    body = json.loads(r["body"])
    assert r["statusCode"] == 400 and body["code"] == "script_too_long" and "12 minutes" in body["message"] and body["max_minutes"] == 12.0
    assert "12 minutos" in json.loads(sl.script_too_long(d, "es")["body"])["message"]
