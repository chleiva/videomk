"""Videos built on the person's own clips (docs/CLIP_LED_PLANNING_2026-11-28.md, R184): the clips are the subject, placed early, never padded with research; the check
that asks a question sees what the clips show and asks at most one. Model-free: saved plan of the QA video of 28 Nov as the fixture, stubbed model answers.
"""
import copy
import json
import os

import pytest

from common import intake, vidup as V
from engine import length as length_mod, plan as plan_mod, research, researcher
from engine.v3 import director as v3
from tests.v3_fake import Fake, fixture

FIXTURE = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "clip_led", "mattia_plan_r1.json"), encoding="utf-8"))
CLIPS = [dict(c) for c in FIXTURE["clips"]]
SEEN = [{"id": "V1", "clip": "a" * 32, "w": 3840, "h": 2160, "duration": 4.5, "audio": False, "key": "k1", "audio_key": None,
         "lines": ["A toddler in a red coat sits on a carousel horse", "The carousel turns, lights blur behind", "The child waves at the camera"], "summary": "A toddler rides a carousel at night, waving.", "speech": ""},
        {"id": "V2", "clip": "b" * 32, "w": 2160, "h": 3840, "duration": 5.0, "audio": False, "key": "k2", "audio_key": None,
         "lines": ["Inside a Ferris wheel cabin the toddler looks out", "The wheel rises over the park lights"], "summary": "The toddler in a Ferris wheel cabin above the park lights.", "speech": ""}]


def _fixture_plan():
    return {"legit": True, "title": FIXTURE["title"], "language": FIXTURE["language"], "beats": copy.deepcopy(FIXTURE["beats"])}


def _beat(i, scene, narration="Una frase hablada de ejemplo para esta escena del video con palabras suficientes para que el guion tenga la duracion pedida"):
    return {"id": f"{i:08x}", "narration": narration, "scene": scene}


def _clip_beat(i, cid, narration="Mattia sube al carrusel con una gran sonrisa mientras las luces brillan en la noche de Londres y todo gira"):
    return _beat(i, {"type": "clip", "props": {"user_clip": cid, "fit": "fit", "alt": "carousel"}}, narration)


def _text_beat(i):
    return _beat(i, {"type": "kinetic_text", "props": {"text": "Winter Wonderland", "emphasis": "Winter"}})


# ----------------------------------------------------------------------------- the real plan of the QA video: what the rules do with it
def test_the_saved_plan_had_its_clips_in_the_last_third_and_the_rules_now_move_them_forward():
    plan = _fixture_plan()
    n = len(plan["beats"])
    idx = [i for i, b in enumerate(plan["beats"]) if plan_mod._is_clip_beat(b)]
    assert idx == [6, 7] and all(i >= n * 2 / 3 for i in idx)              # the defect: both clips in the last third, after the research content
    warns = plan_mod.settle_clip_order(plan, [{**c, "key": "k", "audio_key": None} for c in CLIPS], FIXTURE["prompt"])
    moved = [i for i, b in enumerate(plan["beats"]) if plan_mod._is_clip_beat(b)]
    assert len(plan["beats"]) == n and all(0 < i < n * 2 / 3 for i in moved) and any("moved before the last third" in w for w in warns)
    assert [plan["beats"][i]["scene"]["props"]["user_clip"] for i in moved] == ["V1", "V2"]   # in clip order
    assert plan["beats"][0]["id"] == FIXTURE["beats"][0]["id"] and plan["beats"][-1]["id"] == FIXTURE["beats"][-1]["id"]   # opening and closing stay


def test_a_clip_the_planner_left_out_gets_a_silent_beat_in_the_front_not_the_canned_sentence():
    plan = {"legit": True, "title": "T", "beats": [_text_beat(1), _beat(2, {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}), _text_beat(3), _text_beat(4), _text_beat(5), _text_beat(6)]}
    plan, _ = plan_mod.validate_plan(plan)
    warns = plan_mod.ensure_video_clips(plan, SEEN, "4:5", "2160p", user_text="Mattia en winter wonderland")
    beats = plan["beats"]
    placed = [i for i, b in enumerate(beats) if plan_mod._is_clip_beat(b)]
    assert len(placed) == 2 and all(0 < i < len(beats) * 2 / 3 for i in placed) and any("unused video clips" in w for w in warns)
    for i in placed:
        assert beats[i]["narration"] == "" and beats[i]["silent"] and "moment from the clip" not in json.dumps(beats[i]).lower()


def test_the_beat_a_clip_is_in_is_never_dropped_to_save_length():
    plan = _fixture_plan()
    plan["language"] = "es"
    for b in plan["beats"]:
        b["narration"] = (b["narration"] + " ") * 3 if not plan_mod._is_clip_beat(b) else "Mattia sube."
    rep = length_mod.fit_script(plan, 20.0, min_beats=2)
    assert rep["cut_beats"] > 0 and sum(1 for b in plan["beats"] if plan_mod._is_clip_beat(b)) == 2


def test_a_spoken_clip_beat_that_shares_no_word_with_the_request_or_the_clip_is_reported():
    plan = {"legit": True, "title": "T", "beats": [_text_beat(1), _clip_beat(2, "V1", "Los precios de la entrada dependen del dia de la semana."), _text_beat(3), _clip_beat(4, "V2", "Mattia mira las luces."), _text_beat(5)]}
    plan, _ = plan_mod.validate_plan(plan)
    warns = plan_mod.ensure_video_clips(plan, SEEN, "4:5", "2160p", user_text="Mattia en winter wonderland")
    assert any("clip V1" in w and "shares no word" in w for w in warns) and not any("clip V2" in w and "shares no word" in w for w in warns)


# ----------------------------------------------------------------------------- research: the person's own clips are the subject
def _recorded(sheet_beats, props_beats, language="es", minutes=1.0):
    """A recorded model answer for Engine v3's director (the beat sheet and the scene props), in the shape of tests/fixtures/v3."""
    return {"request": {"prompt": "x", "minutes": minutes, "language": language, "options": {}}, "notes": "",
            "s1": [{"legit": True, "sources_used": [], "title": "T", "description": "d", "mood": "calm", "theme": "midnight", "voices": [{"id": "narrator"}], "beats": sheet_beats}],
            "s2": [{"beats": [{"n": i + 1, **b} for i, b in enumerate(props_beats)]}]}


def _words(n, text):
    return " ".join([text] * n)


def test_own_clips_never_trigger_the_web_research_escalation(monkeypatch):
    calls = []
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("thin", []))   # thin notes: the case that used to escalate to 4 web searches
    import types
    monkeypatch.setattr(researcher, "research_web", lambda *a, **k: (calls.append(1), types.SimpleNamespace(sources=[], searches=0, reads=0, iterations=0, seconds=0.0, cost_usd=0.0, error="", notes=""))[1])

    class Provider:
        pass

    line = "Mattia en la noria, mirando las luces de todo el parque desde muy alto, con la ciudad brillando a lo lejos y una sonrisa enorme."
    own = _recorded([{"narration": _words(2, line), "scene_type": "kinetic_text", "intent": "title"},
                     {"narration": line, "scene_type": "clip", "intent": "the carousel", "media": ["V1"]},
                     {"narration": line, "scene_type": "clip", "intent": "the wheel", "media": ["V2"]},
                     {"narration": line, "scene_type": "kinetic_text", "intent": "close"}],
                    [{"scene_type": "kinetic_text", "props": {"text": "Winter Wonderland", "emphasis": "Winter"}}, {"scene_type": "clip", "props": {"clip_query": "carousel at night", "alt": "carousel"}}, {"scene_type": "clip", "props": {"clip_query": "ferris wheel", "alt": "wheel"}},
                     {"scene_type": "kinetic_text", "props": {"text": "Hasta pronto", "emphasis": "Hasta"}}])

    def run(fx, assets, minutes):
        return v3.direct("Mattia en winter wonderland", minutes=minutes, language=fx["request"].get("language"), today="2026-11-28", chat=Fake(fx), ask_small=lambda s, u, n=120: '{"mode":"encyclopedia"}',
                         ask_big=lambda s, u, **k: "{}", web_provider=Provider(), ask_tools=lambda *a, **k: ([], "end", {}), video_assets=assets, options={"aspect": "4:5"}, resolution="2160p")

    r = run(own, copy.deepcopy(SEEN), 1.0)
    assert calls == [] and r["legit"] and r["plan"]["planner"] == "v3" and "escalated" not in r["research"] and "photo-memories" in r["plan"]["skills"]
    run(fixture("en_3min"), None, 3.0)
    assert calls == [1]   # without own clips the thin notes still escalate: the rule is about the person's own pictures


# ----------------------------------------------------------------------------- the guarantee: every attached clip is in the plan that is rendered, or the video fails before the render
def _photo_and_clip_run(answer_beats, assets, photos, monkeypatch=None, minutes=0.5):
    """Engine v3's director over a recorded answer: `answer_beats` = [(narration, scene_type, media ids, props)]."""
    fx = _recorded([{"narration": n, "scene_type": t, "intent": "the fair", "media": m} for n, t, m, _ in answer_beats], [{"scene_type": t, "props": p} for _, t, _, p in answer_beats], language="en", minutes=minutes)
    return v3.direct("A day with Mattia in Winter Wonderland", minutes=minutes, language="en", today="2026-11-29", chat=Fake(fx), ask_small=lambda s, u, n=120: '{"mode":"encyclopedia"}',
                     ask_big=lambda s, u, **k: "{}", ask_tools=lambda *a, **k: ([], "end", {}), photos=photos, video_assets=assets, options={"aspect": "4:5"}, resolution="1080p")


def _photo_beat(i, pid):
    return ("Mattia walks through the winter fair with big eyes and a warm hat on a cold Saturday.", "image", [pid], {"image_query": "winter fair", "alt": "winter fair"})


PHOTOS = [{"id": f"P{i}", "key": f"k{i}", "w": 800, "h": 1000, "orientation": "portrait", "caption": "winter fair"} for i in range(1, 7)]


def test_photos_and_clips_together_the_planner_may_choose_photos_only_but_the_clip_is_in_the_final_plan(monkeypatch):
    """The owner's wish (29 Nov): photos plus one clip. A planner that answers with the photos alone still gets the clip placed by the rules, in the front, silent."""
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("thin", []))
    beats = [_photo_beat(i, f"P{i}") for i in range(1, 7)]
    r = _photo_and_clip_run(beats, copy.deepcopy(SEEN[:1]), copy.deepcopy(PHOTOS))
    plan = r["plan"]
    assert plan_mod.clips_missing(plan, SEEN[:1]) == []
    clip_at = [i for i, b in enumerate(plan["beats"]) if plan_mod._is_clip_beat(b)]
    assert len(clip_at) == 1 and 0 < clip_at[0] < len(plan["beats"]) * 2 / 3 and plan["beats"][clip_at[0]]["silent"]
    assert any("unused video clips" in w for w in r["warnings"])
    assert [a["id"] for a in plan["video_assets"]] == ["V1"]


def test_the_video_fails_before_the_render_when_a_later_step_drops_an_attached_clip(monkeypatch):
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("thin", []))
    from engine import art_direction

    def strip(plan, *a, **k):   # a later step that turns the person's clip into a picture of something else
        for b in plan["beats"]:
            if plan_mod._is_clip_beat(b):
                b["scene"] = {"type": "title", "props": {"title": "x", "subtitle": ""}}
        return []
    monkeypatch.setattr(art_direction, "enforce", strip)
    beats = [_photo_beat(i, f"P{i}") for i in range(1, 7)]
    with pytest.raises(plan_mod.ClipDropped) as e:
        _photo_and_clip_run(beats, copy.deepcopy(SEEN[:1]), copy.deepcopy(PHOTOS))
    assert "V1" in str(e.value)


def test_clips_missing_reads_the_saved_plan_of_the_qa_video():
    plan = _fixture_plan()
    assert plan_mod.clips_missing(plan, CLIPS) == []   # the real plan of 28 Nov had both clips (late, but in)
    plan["beats"] = [b for b in plan["beats"] if not plan_mod._is_clip_beat(b)]
    assert plan_mod.clips_missing(plan, CLIPS) == [c["id"] for c in CLIPS]


# ----------------------------------------------------------------------------- the question step sees the clips, asks one thing, and nothing when the pictures are the brief
def _model(questions):
    seen = []

    def ask(system, user):
        seen.append(user)
        return json.dumps({"block": None, "unsupported": None, "questions": questions})
    return ask, seen


TWO_IN_ONE = {"id": "details", "text": "¿Qué es Mattia y qué quieres mostrar del mundo invernal?", "options": ["Describiré la escena", "Haz una general"]}
ONE = {"id": "focus", "text": "¿Qué momento quieres destacar?", "options": ["El carrusel", "La noria"]}


def test_the_check_is_shown_what_the_clips_show_and_the_language_of_the_app():
    ask, seen = _model([])
    intake.check("Mattia en winter wonderland", media_count=2, clips=SEEN, language="Spanish", ask=ask)
    assert "Video clips attached: 2" in seen[0] and "A toddler rides a carousel at night, waving." in seen[0] and "[second 1: A toddler in a red coat sits on a carousel horse]" in seen[0]
    assert "Language of the app (write any question in it): Spanish" in seen[0]


def test_a_clip_with_no_description_adds_no_line_about_what_it_shows():
    rows = intake.clip_context([{"summary": V.NO_DESCRIPTION, "lines": []}])
    assert rows == ["clip 1: " + intake.NOT_DESCRIBED] and V.NO_DESCRIPTION not in rows[0]   # R314: the clip still counts and the check is told it was not described (it was an empty "clip 1: ")


def test_with_own_media_attached_only_an_open_wish_is_asked_about_not_a_clear_subject():   # R338 (was: never a question with media)
    ask, _ = _model([ONE])   # a "focus" question: no valid reason with media attached
    assert intake.check("Mattia en winter wonderland", media_count=2, clips=SEEN, ask=ask).questions == []
    assert intake.check("Mattia en winter wonderland", media_count=2, ask=ask).questions == []
    assert [q["id"] for q in intake.check("Mattia en winter wonderland", ask=ask).questions] == ["focus"]   # nothing attached: the question stands
    ask, _ = _model([])
    assert [q["id"] for q in intake.check("hazlo mejor", media_count=2, clips=SEEN, ask=ask).questions] == ["layout", "additions"]   # an open-ended wish on a recording: the two fixed questions


def test_one_question_per_turn_and_never_two_in_one_text():
    assert intake.clean_questions([TWO_IN_ONE | {"text": "¿Qué es Mattia? ¿Qué quieres mostrar?"}]) == []
    ask, _ = _model([ONE, {"id": "tone", "text": "¿Un tono calmado o animado?", "options": ["Calmado", "Animado"]}])
    assert len(intake.check("Una historia sobre algo", ask=ask).questions) == 1


def test_the_prompt_no_longer_lists_a_details_exception_for_photos_and_asks_for_one_question():
    assert "ask nothing" in intake.SYSTEM and "Ask ONE question about ONE thing" in intake.SYSTEM and "never needs a \"details\" question" not in intake.SYSTEM


def test_the_brief_endpoint_gives_the_check_the_descriptions_of_the_attached_clips(aws, monkeypatch):
    import video_brief

    uid = "11111111-aaaa-bbbb-cccc-222222222222"
    cid = "c" * 32
    V.put_record(uid, cid, {"status": V.READY, "lines": SEEN[0]["lines"], "summary": SEEN[0]["summary"], "w": 1920, "h": 1080, "duration": 4.5, "mezz_key": "k"})
    ask, seen = _model([ONE])
    event = {"pathParameters": {"user_id": uid}, "requestContext": {"authorizer": {"claims": {"sub": uid}}}, "headers": {"X-Locale": "es"},
             "body": json.dumps({"prompt": "Mattia en winter wonderland", "video_assets": [cid, "not-an-id", "d" * 32], "media_count": 0})}
    res = video_brief.handler(event, None, ask=ask)
    body = json.loads(res["body"])
    assert res["statusCode"] == 200 and body["status"] == "ok" and "questions" not in body   # a clip is attached: no question
    assert "Video clips attached: 1" in seen[0] and "A toddler rides a carousel at night, waving." in seen[0] and "Spanish" in seen[0]


# ----------------------------------------------------------------------------- the clip description: it came back unreadable on QA (cut off, or broken JSON)
def test_the_description_is_read_even_when_the_json_is_broken():
    import vidup_analyse as A
    assert A.parse_description('{"seconds": ["a dog runs in the park", "it jumps up"], "summary": "A dog plays."} ok {x}')["summary"] == "A dog plays."
    cut = A.parse_description('{"seconds": ["A toddler on a carousel horse", "The ride turns, lights blur", "The child waves at us"], "summary": "A toddler rides a carou')
    assert cut["seconds"][:2] == ["A toddler on a carousel horse", "The ride turns, lights blur"]
    assert A.parse_description("") == {} and A.parse_description("sorry, I cannot") == {}


def test_an_unreadable_description_is_asked_once_more_and_both_costs_are_counted(monkeypatch):
    import vidup_analyse as A
    from engine import llm
    answers = iter(["not json at all", '{"seconds": ["a red screen"], "summary": "A red screen."}'])
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (next(answers), {"cost_usd": 0.0005, "stop_reason": "end_turn", "tokens_out": 100}))
    d, cost = A.describe(b"jpeg", 5)
    assert d["summary"] == "A red screen." and cost == pytest.approx(0.001)
    monkeypatch.setattr(llm, "complete", lambda *a, **k: ("nope", {"cost_usd": 0.0005}))
    assert A.describe(b"jpeg", 5) == ({}, pytest.approx(0.001))   # never more than two tries
