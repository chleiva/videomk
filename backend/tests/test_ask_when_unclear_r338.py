"""R338: ask the person when the request is unclear, also with media attached (docs/ASK_WHEN_UNCLEAR.md). No model, no network: every model call is a stand-in."""
import json

from common import ask_effect, edit_intent, i18n, intake

OWNER_WISH = "I want it professionally edited, with proper headlines, more animations"   # the one wording of the request that must ask
FORM = {"aspect": "9:16", "captions": True}
CLIP = [{"lines": ["a person talks at a desk"], "summary": "a screen recording"}]
Q = {"id": "details", "text": "What should the result look like?", "options": ["Clean and simple", "Lots of animation"], "allow_other": True}


def ask_returning(questions=None, edit=None):
    def ask(system, user):
        return json.dumps({"block": None, "unsupported": None, "look": None, "edit": edit, "questions": questions or []})
    return ask


def run(prompt, *, clips=None, photos=0, questions=None, edit=None, answers=None, lang="en"):
    media = photos + len(clips or [])
    return intake.check(prompt, options=FORM, media_count=media, clips=clips, answers=answers, ask=ask_returning(questions, edit), attempts=1, locale=lang)


# ------------------------------------------------------------------------------ the rule
def test_an_open_wish_on_an_attached_recording_gets_the_two_fixed_recording_questions():
    c = run(OWNER_WISH, clips=CLIP, questions=[Q], edit={"illustrate": True})
    assert [q["id"] for q in c.questions] == ["layout", "additions"] and len(c.questions) <= intake.MAX_QUESTIONS_TOTAL
    for q in c.questions:
        assert q["allow_other"] is True and "you_decide" not in [o["id"] for o in q["options"]] and 2 <= len(q["options"]) <= intake.MAX_OPTIONS
        assert all(len(o["label"]) <= intake.OPTION_LABEL_CHARS for o in q["options"]) and len(q["text"]) <= 70


def test_an_open_wish_is_asked_even_when_the_model_only_typed_it_as_an_improvement_wish():
    assert [q["id"] for q in run("make this professional", clips=CLIP, edit={"illustrate": True}).questions] == ["layout", "additions"]


def test_the_fixed_questions_come_in_spanish_for_a_spanish_app():
    c = run("hazlo profesional", clips=CLIP, edit={"illustrate": True}, lang="es")
    assert "grabación" in c.questions[0]["text"] and any(o["label"] == "Completo, horizontal" for o in c.questions[0]["options"])


def test_clear_requests_never_ask():
    keep = {"spine": "recording", "voice": "own", "captions": {"language": "en"}}
    assert run("keep my recording, add English subtitles", clips=CLIP, questions=[Q], edit=keep).questions == []
    assert run("Cut the silences out of my recording and keep the rest as it is", clips=CLIP, questions=[Q]).questions == []
    assert run("landscape video, my recording on the left and a sketchboard on the right", clips=CLIP, questions=[Q], edit={"spine": "recording", "voice": "own"}).questions == []
    assert run("a 30 s video about the tides", questions=[]).questions == []
    long_brief = " ".join(["word"] * 80)
    assert run(long_brief, clips=CLIP, questions=[Q], edit={"illustrate": True}).questions == []


def test_a_model_question_without_media_still_stands_and_is_one():
    c = run("a video about Mercury", questions=[Q])
    assert len(c.questions) == 1 and c.questions[0]["id"] == "details"


def test_photos_only_use_the_models_own_question_for_an_open_wish_and_the_model_alone_is_not_enough():
    assert [q["id"] for q in run("make something nice from these", photos=3, questions=[Q]).questions] == ["details"]
    assert run("tell the story of my weekend in the mountains", photos=3, questions=[Q]).questions == []   # live eval: the model asked about clear photo requests
    assert run("tell the story of these photos", photos=3).questions == []


def test_open_wish_words_ask_even_when_the_model_typed_something_and_concrete_words_never_ask():
    assert len(run("Edit my video", clips=CLIP, edit={"captions": {"language": "source"}}).questions) == 2     # live eval: the model guessed captions from "edit my video"
    assert len(run(OWNER_WISH, clips=CLIP).questions) == 2 and len(run("Hazlo más profesional, con más animaciones", clips=CLIP, lang="es").questions) == 2
    assert run("make it professional with subtitles", clips=CLIP, edit={"illustrate": True}).questions == []


def test_never_twice_answers_end_the_asking_and_a_refusal_asks_nothing():
    ans = [{"id": "layout", "option": "side_by_side"}]
    assert run(OWNER_WISH, clips=CLIP, questions=[Q], edit={"illustrate": True}, answers=ans).questions == []


def test_the_prompt_no_longer_says_to_ask_nothing_with_media_and_does_not_say_do_not_ask_in_doubt():
    p = intake.system_prompt({}, "full")
    assert "ask nothing: they are the brief" not in p and "when in doubt do not ask" not in p and "open-ended" in p


# ------------------------------------------------------------------------------ the effect of an answer
def test_an_answer_becomes_typed_fields_of_the_edit_object():
    e = ask_effect.patch_edit(None, [{"id": "layout", "option": "side_by_side"}])
    assert e["orientation"] == "landscape" and e["layout"] == "split_left" and e["spine"] == "recording"
    assert edit_intent.clean(e) == e                                               # the cleaner keeps the new fields (idempotent)
    t = ask_effect.patch_edit({"illustrate": True}, [{"id": "additions", "option": "tighten"}])
    assert t["trim"] == {"mode": "clean"} and t["illustrate"] is False and t["music"] is False
    v = ask_effect.patch_edit(None, [{"id": "layout", "option": "full_vertical"}, {"id": "additions", "option": "captions_headline"}])
    assert v["orientation"] == "portrait" and v["layout"] == "full" and v["captions"] == {"language": "source"}


def test_you_decide_and_free_text_change_nothing_typed():
    assert ask_effect.patch_edit(None, [{"id": "layout", "option": "you_decide"}, {"id": "additions", "text": "make it pop"}]) is None
    assert ask_effect.patch_edit({"illustrate": True}, [{"id": "layout", "skip": True}]) == edit_intent.clean({"illustrate": True})


def test_unknown_values_are_dropped_by_the_cleaner():
    assert "orientation" not in (edit_intent.clean({"spine": "recording", "orientation": "diagonal", "layout": "x"}) or {})


def test_the_answers_reach_the_brief_notes_in_words_and_the_ids_are_accepted():
    ans = intake.clean_answers([{"id": "layout", "option": "side_by_side"}, {"id": "additions", "option": "you_decide"}])
    b = intake.apply_answers(ans)
    assert "sketchboard" in b["notes"] and "you decide" not in b["notes"].lower()


def test_every_fixed_text_exists_in_english_and_spanish():
    for loc in ("en", "es"):
        for q in ask_effect.recording_questions(loc):
            assert not q["text"].startswith("ask.") and all(not o["label"].startswith("ask.") for o in q["options"])
    assert i18n.t("ask.layout", "es") != i18n.t("ask.layout", "en")


# ------------------------------------------------------------------------------ the endpoint remembers the answers
def test_round_two_with_taps_writes_the_typed_effect_to_the_kept_reading(monkeypatch):
    import video_brief
    from common import edit_memo
    kept = {}
    monkeypatch.setattr(edit_memo, "get", lambda u, p, **k: (True, edit_intent.clean({"illustrate": True})))
    monkeypatch.setattr(edit_memo, "put", lambda u, p, e, **k: kept.update(edit=e, overwrite=k.get("overwrite")))
    video_brief._remember_answers("u1", "make it professional", [{"id": "layout", "option": "side_by_side"}])
    assert kept["overwrite"] is True and kept["edit"]["layout"] == "split_left" and kept["edit"]["illustrate"] is True
    kept.clear()
    video_brief._remember_answers("u1", "x", [{"id": "focus", "option": "a"}])   # other questions: nothing to remember
    assert kept == {}
