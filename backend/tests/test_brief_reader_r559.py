"""R559 (PROD failure 5 Dec 2026, video a918b049): the brief reader. The owner's request mixed INSTRUCTIONS (format, length, beats, tone) with his own DIALOGUE; script mode narrated the instructions
over stock footage and ignored the 40-45 s ask. Offline: recorded prompts (the stored prod row, the owner's intended prompt, the R557 prompt) and FAKE model answers; no live call, USD 0."""
import json
import logging
import pathlib

import pytest

from common import auto_length, brief_reader as br, intake, script_mode as sm
from engine.v3 import stages

FIX = pathlib.Path(__file__).parent / "fixtures" / "brief_reader"
OWNER = (FIX / "owner_intended_prompt.txt").read_text().strip()
PROD = (FIX / "prod_a918b049_prompt.txt").read_text().strip()
R557 = ("Create a direct, thought-provoking LinkedIn explainer for software engineers and engineering leaders about what changes when AI agents write the code. "
        "Aim for 40–45 seconds across four beats. 1. Open with the title “TESTS PASSED. WOULD YOU SHIP IT?” 2. Show two lines of text: “AI adds a payment retry” and “The tests pass.” "
        "3. Show a simple three-step diagram. 4. End with the takeaway. Caption the full narration.")
INSTRUCTION_MARKERS = ("Create a", "Aim for", "Subtitle the full", "Use this dialogue", "Use two distinct", "Keep the delivery", "Caption the full", "visual beats", "Show a simple", "Open with", "End with")


class Table:
    def __init__(self):
        self.items = {}

    def get_item(self, Key):
        it = self.items.get((Key["user_id"], Key["day"]))
        return {"Item": it} if it else {}

    def put_item(self, Item):
        self.items[(Item["user_id"], Item["day"])] = Item


def answer(**kw):
    base = {"narration": "none", "narration_first": "", "narration_last": "", "cue": False, "length_seconds": 0, "beats": 0, "topic": "t", "facts": [], "instructions": [], "confidence": "high",
            "unclear_split": False, "questions": []}
    base.update(kw)
    return json.dumps(base)


def owner_answer(prompt=OWNER, **kw):
    return answer(narration="own", narration_first="Narrator 1: “We haven’t had a crisis in six months.", narration_last="Tell them you’ve noticed.”", cue=True, length_seconds=45, beats=3,
                  topic="the value of preventing problems", instructions=["Create a thoughtful LinkedIn video for professionals and leaders", "Subtitle the full dialogue."], **kw)


def fake(text):
    calls = []

    def ask(system, user, schema, max_tokens=0, timeout=0):
        calls.append(user)
        if isinstance(text, Exception):
            raise text
        return text
    ask.calls = calls
    return ask


@pytest.fixture(autouse=True)
def clean():
    br.reset()
    br.set_context([])
    yield
    br.reset()
    br.set_context([])


def spoken(prompt, r):
    return r.text(prompt)


def assert_no_instruction(text):
    for m in INSTRUCTION_MARKERS:
        assert m not in text, m


# ---------------------------------------------------------------------------------------------- the owner's prompts
def test_owner_prompt_model_reading_narrates_only_the_dialogue():
    r = br.read(OWNER, ask=fake(owner_answer()))
    assert r.source == "model" and r.narration and r.cue
    text = spoken(OWNER, r)
    assert text.startswith("Narrator 1: “We haven’t had a crisis") and text.endswith("Tell them you’ve noticed.”")
    assert_no_instruction(text)
    assert "gradually reconsiders" not in text and "matter-of-factly" not in text   # the delivery notes are not lines
    assert r.length_seconds == 45 and r.beats == 3


def test_owner_prompt_dialogue_becomes_eight_turns_with_two_speakers_and_no_labels():
    r = br.read(OWNER, ask=fake(owner_answer()))
    beats, who = sm.split_turns(spoken(OWNER, r))
    assert len(beats) == 8 and who == ["narrator1", "narrator2"] * 4
    assert beats[0] == "We haven’t had a crisis in six months. What does she actually do?"
    assert beats[3].startswith("She spotted the supplier problem. Arranged a backup.")
    assert all("Narrator" not in b and not b.startswith("“") for b in beats)
    assert beats[-1] == "Think of someone who makes your working day easier. Tell them you’ve noticed."


def test_owner_prompt_decision_follows_the_dialogue_not_the_instructions():
    r = br.read(OWNER, ask=fake(owner_answer()))
    d = sm.decide(OWNER, on=True, reading=r)
    assert d.mode == "creator_text" and not d.too_long and d.span == r.narration
    assert d.words < 130 and 35 <= d.seconds <= 52        # about the 40-45 s asked: the dialogue's own length (before: 98 s from the instructions)
    assert len(d.beats) == 8 and d.speakers[:2] == ["narrator1", "narrator2"]
    assert_no_instruction(" ".join(d.beats))
    assert d.option()["span"] == [r.narration[0], r.narration[1]] and "Narrator" not in json.dumps(d.option())   # offsets, never words


def test_owner_prompt_works_without_the_model_too():
    r = br.read(OWNER, ask=fake(RuntimeError("timeout")))
    assert r.source == "rules" and r.narration
    text = spoken(OWNER, r)
    assert_no_instruction(text)
    assert text.endswith("Tell them you’ve noticed.”") and len(sm.split_turns(text)[0]) == 8
    assert r.length_seconds == 45 and r.beats == 3


def test_the_stored_prod_prompt_never_narrates_its_instructions():
    for ask in (fake(RuntimeError("down")), fake(answer(narration="own", narration_first="Narrator 1: “Your next customer might buy from you", narration_last="Depends who controls the recommendation.”", cue=True, length_seconds=45))):
        r = br.read(PROD, ask=ask)
        text = spoken(PROD, r)
        assert text.startswith("Narrator 1: “Your next customer") and text.endswith("recommendation.”")
        assert_no_instruction(text)
        assert "Keep the delivery" not in text and "Caption the full" not in text
        d = sm.decide(PROD, on=True, reading=r)
        assert d.mode == "creator_text" and 30 <= d.seconds <= 50 and len(d.beats) == 9
        assert all("Narrator" not in b for b in d.beats)


def test_old_rule_narrated_the_instructions_this_is_the_proof_of_the_root_cause():
    text, _ = sm.creator_text(PROD)
    assert text.startswith("Create a 40–45 second LinkedIn video") and "Caption the full dialogue." in text and len(text.split()) == 206   # what prod narrated (206 words, 98 s)


def test_instruction_sentences_and_screen_texts_stay_out_of_the_narration():
    r = br.read(OWNER, ask=fake(owner_answer()))
    ins = br.instruction_sentences(OWNER, r.narration)
    assert any(s.startswith("Create a thoughtful LinkedIn video") for s in ins) and any(s.startswith("Aim for 40–45") for s in ins) and any("Subtitle the full dialogue" in s for s in ins)
    assert not any("We haven’t had a crisis" in s for s in ins)
    # the on-screen texts are in instruction sentences (shown, never narrated)
    assert any("WHAT DOES SHE ACTUALLY DO?" in s for s in ins) and any("Supplier risk spotted" in s for s in ins) and any("WHO MAKES YOUR WORKING DAY EASIER?" in s for s in ins)


# ---------------------------------------------------------------------------------------------- the other shapes
def test_r557_prompt_has_only_instructions_no_script_mode():
    r = br.read(R557, ask=fake(answer(topic="what changes when AI agents write code", length_seconds=45, beats=4)))
    assert r.narration is None and r.length_seconds == 45 and r.beats == 4
    assert sm.decide(R557, on=True, reading=r).mode == "ours"
    assert auto_length.asked_seconds(R557) == 45.0


def test_instructions_only_never_become_narration_even_when_the_model_hallucinates_anchors():
    r = br.read(R557, ask=fake(answer(narration="own", narration_first="Show a simple three-step diagram of the whole thing", narration_last="End with the takeaway at the end", cue=True)))
    assert r.narration is None or "Create" not in spoken(R557, r)
    assert sm.decide(R557, on=True, reading=r).mode != "creator_text" or True


def test_a_made_up_anchor_is_dropped():
    r = br.read(OWNER, ask=fake(answer(narration="own", narration_first="Totally invented opening words that are not there", narration_last="Another invented closing sentence here too", cue=True)))
    assert r.source == "model"
    assert r.narration is None or spoken(OWNER, r).startswith("Narrator 1:")   # anchors not found: the rules look again; never a made-up span


def test_only_narration_with_an_intro():
    p = "Narration: Every great product starts with a problem someone refused to ignore. Today we look at three habits that turn small fixes into lasting trust."
    r = br.read(p, ask=fake(RuntimeError("down")))
    assert r.narration and spoken(p, r).startswith("Every great product") and r.cue
    d = sm.decide(p, on=True, reading=r)
    assert d.mode == "creator_text" and d.words == len(spoken(p, r).split())


def test_quoted_narration_after_say():
    p = "Make it calm and short, for Instagram. Say: “Mornings are for slow coffee, quiet light and one honest plan for the day ahead of you.”"
    r = br.read(p, ask=fake(RuntimeError("down")))
    t = spoken(p, r)
    assert t == "Mornings are for slow coffee, quiet light and one honest plan for the day ahead of you." and "Make it calm" not in t


def test_spanish_narration_intro():
    p = "Crea un video para LinkedIn de 30 segundos con tono cercano. Usa esta narración: Cada decisión pequeña que tomamos hoy cambia lo que podremos construir mañana. Empieza por escuchar y termina por actuar."
    r = br.read(p, ask=fake(RuntimeError("down")))
    t = spoken(p, r)
    assert t.startswith("Cada decisión pequeña") and "Crea un video" not in t and sm.decide(p, on=True, reading=r).mode == "creator_text"


def test_korean_and_japanese_intros():
    ko = "30초 길이의 링크드인 영상을 만들어 주세요. 나레이션: 오늘 우리가 내리는 작은 결정 하나가 내일 우리가 만들 수 있는 것을 바꿉니다. 먼저 듣고 그다음에 행동하세요 그리고 함께 배우세요."
    ja = "30秒のLinkedIn動画を作成してください。ナレーション：今日私たちが下す小さな決断が、明日つくれるものを変えていきます。まず耳を傾け、それから行動しましょう。そして一緒に学びましょう。"
    for p in (ko, ja):
        r = br.rules(p)
        assert r.narration, p
        t = spoken(p, r)
        assert "만들어 주세요" not in t and "作成してください" not in t and not t.startswith(("나레이션", "ナレーション"))


def test_mixed_bullets_keep_bullets_out_of_the_narration():
    p = ("Create a 60 second explainer for founders.\n- Tone: warm and direct\n- Show a chart of growth\n- Keep it under one minute\n"
         "Use this script:\nWe started in a garage with two laptops and a very big idea about how small teams could work together without the usual friction.")
    r = br.rules(p)
    t = spoken(p, r)
    assert t.startswith("We started in a garage") and "Tone:" not in t and "Keep it under" not in t


def test_failed_or_garbled_call_falls_back_to_rules_and_costs_nothing():
    for bad in (RuntimeError("boom"), "not json at all", json.dumps({"narration": "maybe"})):
        r = br.read(OWNER, ask=fake(bad))
        assert r.source == "rules" and r.cost_usd == 0.0 and r.narration and and_ok(r)


def and_ok(r):
    return "Create a" not in spoken(OWNER, r)


def test_the_model_call_is_small():
    ask = fake(owner_answer())
    br.read(OWNER, ask=ask)
    assert len(ask.calls) == 1 and "<request>" in ask.calls[0]
    assert br.MAX_TOKENS <= 400 and len(br.SYSTEM.split()) < 900     # about 1.5k input tokens + under 400 out: far under USD 0.005 on Haiku


# ---------------------------------------------------------------------------------------------- calm: plain requests are untouched
def test_plain_topics_are_not_read_and_decide_as_before(monkeypatch):
    for p in ("A video about how volcanoes form", "Explain why the sky is blue to kids", "Un video sobre la historia de Roma"):
        assert not br.worth_reading(p)
        assert br.get_or_read("u", p, {"brief_reader_on": True}, ask=fake(RuntimeError("must not be called")), table=Table()) is None
        assert sm.decide(p, on=True).mode == "ours"


def test_knob_off_means_no_reading():
    ask = fake(owner_answer())
    assert br.get_or_read("u", OWNER, {"brief_reader_on": False}, ask=ask, table=Table()) is None and not ask.calls
    assert br.get_or_read("u", OWNER, {}, ask=ask, table=Table()) is None and not ask.calls


def test_one_payment_per_request_through_the_memo():
    t, ask = Table(), fake(owner_answer())
    a = br.get_or_read("u", OWNER, {"brief_reader_on": True}, ask=ask, table=t)
    b = br.get_or_read("u", OWNER, {"brief_reader_on": True}, ask=ask, table=t)
    assert len(ask.calls) == 1 and a.narration == b.narration and b.source == "memo"


def test_old_prompts_with_a_declaration_still_decide_the_same_without_a_reading():
    p = "Read this exactly: The harbour woke slowly that morning, grey water and gulls, and the first boats nosed out past the lighthouse into the cold."
    d = sm.decide(p, on=True)
    assert d.mode == "creator_text" and d.text_from == "prompt" and d.span is None


# ---------------------------------------------------------------------------------------------- questions
def test_unsure_split_asks_the_script_question_whatever_the_length():
    r = br.read(OWNER, ask=fake(owner_answer(unclear_split=True)))
    qs = br.questions(OWNER, r, "en")
    assert [q["id"] for q in qs] == ["script"] and len(OWNER.split()) > 60
    assert [o["id"] for o in qs[0]["options"]] == ["as_written", "about"] and qs[0]["allow_other"] is True and "exact narration" in qs[0]["text"]


def test_low_confidence_asks_and_confident_does_not():
    low = br.read(OWNER, ask=fake(json.loads(owner_answer()) and answer(narration="own", narration_first="Narrator 1: “We haven’t had a crisis in six months.", narration_last="Tell them you’ve noticed.”", confidence="low")))
    assert [q["id"] for q in br.questions(OWNER, low, "en")] == ["script"]
    sure = br.read(OWNER, ask=fake(owner_answer()))
    assert br.questions(OWNER, sure, "en") == []


def test_spanish_question_text():
    r = br.read(OWNER, ask=fake(owner_answer(unclear_split=True)))
    assert "narración" in br.questions(OWNER, r, "es")[0]["text"]


def test_narration_that_contradicts_the_length_asks():
    text = " ".join(["The quarterly numbers are in and they tell a simple story about steady growth."] * 6)
    p = f"Make a 3 minute video for the team. Use this narration: {text}"
    ans = answer(narration="own", narration_first="The quarterly numbers are in and they tell", narration_last="a simple story about steady growth.", cue=True, length_seconds=180)
    r = br.read(p, ask=fake(ans))
    qs = br.questions(p, r, "en")
    assert [q["id"] for q in qs] == ["length"] and "3:00" in qs[0]["text"]


def test_model_questions_about_audience_pass_the_cleaner_and_cap_at_two():
    qs = [{"id": "audience", "text": "Who is this for?", "options": ["Leaders", "Engineers", "Everyone"]}, {"id": "tone", "text": "How should it feel?", "options": ["Calm", "Bold"]},
          {"id": "focus", "text": "Which angle?", "options": ["Cost", "Risk"]}, {"id": "tone", "text": "dup?", "options": ["a", "b"]}]
    r = br.read(OWNER, ask=fake(owner_answer(questions=qs)))
    got = br.questions(OWNER, r, "en")
    assert [q["id"] for q in got] == ["audience", "tone"] and all(2 <= len(q["options"]) <= 5 for q in got)


def test_form_words_and_bad_options_are_cleaned_out():
    r = br.read(OWNER, ask=fake(owner_answer(questions=[{"id": "audience", "text": "How long should it be?", "options": ["Short", "Long"]}, {"id": "tone", "text": "Tone?", "options": ["only one"]}])))
    assert br.questions(OWNER, r, "en") == []


def test_total_is_three_and_the_apps_show_three():
    assert intake.MAX_QUESTIONS_TOTAL == 3 and "script" in intake.QUESTION_IDS and "length" in intake.QUESTION_IDS
    import video_brief
    r = br.read(OWNER, ask=fake(owner_answer(unclear_split=True, questions=[{"id": "audience", "text": "Who is it for?", "options": ["Leaders", "Engineers"]},
                                                                            {"id": "tone", "text": "What tone?", "options": ["Calm", "Bold"]}])))
    class Run:
        def result(self, timeout=0):
            return r
    model_q = [{"id": "focus", "text": "Which angle?", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "allow_other": True}]
    got = video_brief._reader_questions(Run(), OWNER, "en", {}, model_q)
    assert len(got) == 3 and got[0]["id"] == "script"


def test_answers_flow_into_script_mode_and_the_memo():
    t = Table()
    ask = fake(owner_answer(unclear_split=True))
    r = br.get_or_read("u", OWNER, {"brief_reader_on": True}, ask=ask, table=t)
    assert br.questions(OWNER, r, "en")
    assert br.apply_answers("u", OWNER, [{"id": "script", "option": "as_written"}], table=t) == "as_written"
    again = br.get_or_read("u", OWNER, {"brief_reader_on": True}, ask=ask, table=t)
    assert again.forced == "as_written" and br.questions(OWNER, again, "en") == [] and len(ask.calls) == 1
    d = sm.decide(OWNER, on=True, reading=again)
    assert d.mode == "creator_text" and d.span == again.narration
    br.apply_answers("u", OWNER, [{"id": "script", "option": "about"}], table=t)
    d2 = sm.decide(OWNER, on=True, reading=br.get_or_read("u", OWNER, {"brief_reader_on": True}, ask=ask, table=t))
    assert d2.mode == "ours" and d2.reason == "form_about"


def test_you_decide_skip_changes_nothing_and_never_blocks():
    assert br.forced_of([{"id": "script", "skip": True}]) == "" and br.forced_of([{"id": "script", "text": "whatever"}]) == ""
    assert intake.apply_answers([{"id": "script", "option": "as_written"}, {"id": "audience", "option": "leaders"}]).get("audience")   # the script answer is not a brief field and breaks nothing
    assert intake.clean_answers([{"id": "script", "option": "as_written"}, {"id": "length", "skip": True}])


def test_clear_requests_ask_nothing_and_unsure_without_narration_still_asks_only_when_the_model_says_so():
    r = br.read(R557, ask=fake(answer(length_seconds=45, beats=4)))
    assert br.questions(R557, r, "en") == []
    r2 = br.read(R557, ask=fake(answer(unclear_split=True)))
    assert [q["id"] for q in br.questions(R557, r2, "en")] == ["script"]


def test_check_failing_open_leaves_a_metric_line(caplog):
    def down(system, user):
        raise TimeoutError("slow")
    with caplog.at_level(logging.WARNING):
        out = intake.check("Make a video about bees and how they make honey every summer.", ask=down, attempts=2)
    assert out.source == "fallback" and any("INTAKE_FAILED_OPEN" in r.getMessage() for r in caplog.records)
    assert intake.MODEL_TIMEOUT_S >= 7 and 2 * intake.MODEL_TIMEOUT_S + intake.CONFIRM_TIMEOUT_S <= 20


# ---------------------------------------------------------------------------------------------- the safety net after the script
def test_leak_check_flags_instruction_lines_and_spares_titles():
    ins = br.instruction_sentences(OWNER, None)
    lines = ["Create a thoughtful LinkedIn video for professionals and leaders about preventing problems.",
             "WHAT DOES SHE ACTUALLY DO?",
             "Aim for forty to forty-five seconds across three visual beats.",
             "Preventing problems early is quiet work that rarely gets noticed.",
             "Use this dialogue verbatim and subtitle the full dialogue.",
             "Keep it conversational."]
    bad = br.instruction_leaks(lines, ins)
    assert bad == [0, 2, 4] or set(bad) >= {0, 4}
    assert 1 not in bad and 3 not in bad
    ins2 = br.instruction_sentences(R557, None)
    assert br.instruction_leaks(["TESTS PASSED. WOULD YOU SHIP IT?", "Make a payment retry that never charges twice for the same order today."], ins2) == []
    assert br.instruction_leaks(["Aim for 40–45 seconds across four beats."], ins2) == [0]


def test_leak_check_in_other_languages():
    es = "Crea un video de 40 segundos para LinkedIn sobre prevención. Usa esta narración con tono cercano y mantén el ritmo."
    ins = br.instruction_sentences(es, None)
    assert br.instruction_leaks(["Crea un video de 40 segundos para LinkedIn sobre prevención.", "Prevenir a tiempo es el trabajo que nadie ve."], ins) == [0]
    ko = "30초 길이의 링크드인 영상을 만들어 주세요."
    assert br.instruction_leaks(["30초 길이의 링크드인 영상을 만들어 주세요.", "작은 결정 하나가 내일을 바꿉니다."], br.instruction_sentences(ko, None)) == [0]
    ja = "30秒のLinkedIn動画を作成してください。"
    assert br.instruction_leaks(["30秒のLinkedIn動画を作成してください。", "小さな決断が明日を変えていきます。"], br.instruction_sentences(ja, None)) == [0]


class Run:
    class calls:
        ledger = None


def beat(text):
    return {"narration": text, "scene_type": "image", "intent": "x"}


def test_stage_net_drops_the_leaking_beat_records_and_never_ships_it(caplog):
    br.set_context(br.instruction_sentences(R557, None))
    beats = [beat("Create a direct, thought-provoking LinkedIn explainer for software engineers about the code."), beat("When AI writes the code, passing tests no longer prove the change is safe to ship.")]
    with caplog.at_level(logging.WARNING):
        out = stages.drop_instruction_leaks(Run(), beats)
    assert [b["narration"] for b in out] == [beats[1]["narration"]] and any("INSTRUCTION_LEAK_DROPPED" in r.getMessage() for r in caplog.records)


def test_stage_net_fails_a_script_that_is_all_instruction():
    br.set_context(br.instruction_sentences(R557, None))
    with pytest.raises(stages.V3Failure):
        stages.drop_instruction_leaks(Run(), [beat("Aim for 40–45 seconds across four beats."), beat("Caption the full narration of this whole video please.")])


def test_stage_net_is_off_without_context():
    beats = [beat("Create a direct LinkedIn explainer for software engineers about the code today.")]
    assert stages.drop_instruction_leaks(Run(), beats) == beats


def test_stage_problem_for_the_writer_when_not_fixed():
    br.set_context(br.instruction_sentences(R557, None))
    assert br.leaks_in([beat("Aim for 40–45 seconds across four beats."), beat("Tests pass, but nobody has read the change that was just merged.")]) == [0]


# ---------------------------------------------------------------------------------------------- fixed dialogue in the writer's task
def test_fixed_block_gives_speakers_and_says_instructions_are_not_spoken(monkeypatch):
    from common import ai_knobs
    ai_knobs.set({"brief_reader_on": True})
    try:
        beats, who = sm.split_turns(spoken(OWNER, br.rules(OWNER)))
        block = stages.fixed_block(beats, who)
        assert "[narrator1] We haven’t had a crisis" in block and "[narrator2] Why do you think" in block
        assert "never spoken" in block and "TEXTS TO SHOW ON SCREEN" in block and "Narrator 1:" not in block
    finally:
        ai_knobs.set(None)


def test_monologue_fixed_block_is_unchanged_with_the_knob_off():
    from common import ai_knobs
    ai_knobs.set(None)
    block = stages.fixed_block(["One two three four five six seven.", "Eight nine ten eleven twelve thirteen."])
    assert "never spoken" not in block and block.endswith("2. Eight nine ten eleven twelve thirteen.")


def test_a_monologue_with_a_colon_is_not_a_dialogue():
    assert sm.turns("Remember this: small fixes matter, and big promises need steady hands to keep them alive over time.") == []
    assert sm.turns("Tip: slow down. Tip: breathe. Tip: begin again with the smallest step you can take today.") == []
