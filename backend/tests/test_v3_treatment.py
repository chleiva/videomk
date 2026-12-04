"""WP9 of Engine v3: the treatment, a producer stage before the beat sheet (docs/ENGINE_V3_TREATMENT.md).

Deterministic: no model, no network, USD 0.00. The producer's answers are RECORDED shapes in tests/fixtures/v3 (built by build_treatment_fixtures.py; `live_en_3min_treatment.json` is the live QA answer);
`TFake` plays them back through the same `chat` seam the beat-sheet tests use, and keeps every request so the tests can read what each stage was sent."""
import copy
import hashlib
import json
import os
import re
from typing import Any, Dict

import pytest

from common import model_roles, treatment_switch as ts
from engine import research
from engine.v3 import director as v3, prompts as P, schemas as S, stages
from engine.v3.prompts import treatment as TP
from tests import test_v3_director as D
from tests.test_v3_director import Fake, fixture, run
from tests.test_v3_director import env as v3_env, restore_research   # noqa: F401  (autouse: the v3 director's fixtures: flags on, research restored)
from tests.test_engine_e2e import env as plan_env   # noqa: F401  (the Plan step against moto, the model stubbed)
from tests.test_hardening import launcher   # noqa: F401

HERE = os.path.dirname(__file__)
FX = os.path.join(HERE, "fixtures", "v3")
LAMBDAS = os.path.abspath(os.path.join(HERE, "..", "lambdas"))
D.COST["treatment"] = 0.03

# What every request body of the beat-sheet stages was before the treatment existed (sha256 over system, messages, schema, model, effort, thinking, max_tokens, kind of every call of the happy path of
# each scenario, in order, computed on the commit this work package started from). The treatment off must reproduce them exactly.
GOLDEN_CALLS = {
    "en_3min": "ab4f7a517fe526582e04e9b9d6f61e412056ed05e45b994cc18560ab0e40f279",
    "es_3min": "9d022cfb26c5331ec4ef5b20f2c1d007486821e19bc618e6176b24689d1aa9fc",
    "tiktok_30s": "5af322b8f3d0a8f84064e6c51d83b678fcb89a0e3bebe3bac2a004edb2b160fc",
    # staged: the digest is taken with the side-by-side sections in section order (`in_section_order`). In that order the value pinned on 29 Nov (4d2e3bf7...) is reproduced exactly on its own commit
    # (951f1ea2); it was never re-pinned with its five siblings in 85e7e497 (R406) because the recorded order changes from run to run. Since 951f1ea2 the 16 section bodies are byte for byte the same;
    # what changed: effort low -> medium on the three Haiku calls (s0, grounding, music: R406, 85e7e497) and the art director's prompt without the cartoon directions (R319/R323, a74e77c6, 4a1eb6dc).
    "staged_12min": "7f5a4a3ad1bfa36b11c6bfe758820e02817d1b6742511ddc28d7ff15baee68bd",
    # whiteboard (a Spanish vaccines video): dcc9f8eb... was pinned on 3 Dec (85e7e497) with R384 dropping the virus of beat 5 because its cue word 'microbio' is Spanish. The alarm rule knows Spanish now
    # (card_style.DRAWING_WORDS_ES), so that virus stays on its board and the two board-review requests, which describe the boards as they are, say so. Nothing else moved: the system prompts and
    # the four other requests are the same (checked call by call against the old rule).
    "whiteboard_1min": "429bb41bdfa0c3673d3cd7e6c9017e088b5b1b49f45e578d2696f0f20ce36bb4",
    "cartoon_2min": "da8c2219a0d5dc88ed4595382e77c6e5a1839ae98ec9c91c0430b98d44da7e5b",
}


def tfx(name: str) -> Dict[str, Any]:
    return json.load(open(os.path.join(FX, name + ".json"), encoding="utf-8"))


def in_section_order(calls):
    """A staged video writes its sections after the first side by side (stages: `ex.map(write, range(1, len(sections)))`), so their calls are recorded in the order the threads happened to run:
    different on every run. For the digest they are put in the order of the sections; the calls of one section keep their own order, and nothing else moves. Any other scenario: unchanged."""
    def sec(c):
        text = c["messages"][0]["content"]
        m = re.search(r"ONE SECTION, (\d+) of", text) or re.search(r"Intent: scene (\d+)\.", text)   # the same two marks tests/test_v3_director.Fake.section reads
        return int(m.group(1)) if m else 0

    calls = list(calls)
    if not any("ONE SECTION, " in c["messages"][0]["content"] for c in calls):
        return calls
    side = [i for i, c in enumerate(calls) if c["kind"] in ("s1", "s1r", "s2", "s2r") and sec(c) >= 2]
    assert side == list(range(side[0], side[-1] + 1)), "a call that belongs to no section was made while the sections were being written: it cannot be put in order"
    return calls[:side[0]] + sorted((calls[i] for i in side), key=sec) + calls[side[-1] + 1:]


def digest(calls) -> str:
    h = hashlib.sha256()
    for c in in_section_order(calls):
        h.update(json.dumps({k: c[k] for k in ("system", "messages", "schema", "model", "effort", "thinking", "max_tokens", "kind")}, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()


class TFake(Fake):
    """The beat-sheet fake plus the producer: `treatment` is the recorded answer (a dict, or a callable of the request)."""

    def __init__(self, fx, treatment=None, **over):
        super().__init__(fx, **over)
        self.treatment = treatment

    def kind(self, rec):
        if rec["system"].startswith("You are the PRODUCER"):
            return "treatment"
        return super().kind(rec)

    def default(self, kind, rec):
        if kind == "treatment":
            t = self.treatment
            return t(rec) if callable(t) else copy.deepcopy(t)
        return super().default(kind, rec)


def en_case(**kw):
    t = tfx("treatment_en_3min")
    fx = dict(fixture("en_3min"), notes=t["notes"])
    res, fake = run(fx, TFake(fx, t["treatment"]), **kw)
    return res, fake, t


# ---------------------------------------------------------------------------------------------- sizes and what the producer is NOT told
def test_the_treatment_prompt_core_is_under_five_thousand_characters():
    assert len(P.TREATMENT_PROMPT) <= 5000 and P.TREATMENT_PROMPT == TP.TREATMENT_PROMPT
    assert len(json.dumps(S.treatment_schema())) < 2500 and stages.optional_count(S.treatment_schema()) == 0   # every key required: a small grammar for the API


def _ids():
    from engine.v3.prompts import menu
    return sorted(set(menu.PLAIN) | set(menu.SPECIAL) | set(menu.PHOTO_TYPES) | set(menu.CARTOON) | set(menu.WHITEBOARD) | set(S.known_scene_types(include_hidden=True)))


def test_the_producer_is_given_no_scene_type_look_music_or_format_rule():
    ids = _ids()
    assert len(ids) >= 40
    text = P.TREATMENT_PROMPT
    for i in ids:   # as whole words, with the underscore spelt out too (`kinetic_text`, `kinetic text`)
        assert not re.search(r"(?<![\w])" + re.escape(i) + r"(?![\w])", text, re.I), f"scene type {i!r} in the producer's prompt"
        assert not re.search(r"(?<![\w])" + re.escape(i.replace("_", " ")) + r"(?![\w])", text, re.I), f"scene type {i!r} in the producer's prompt"
    for word in ("scene", "menu", "music", "soundtrack", "beat", "aspect", "vertical", "landscape", "cartoon", "whiteboard", "caption", "transition", "footage", "stock", "narration"):
        assert not re.search(r"\b" + word + r"\b", text, re.I), f"{word!r} in the producer's prompt"


@pytest.mark.parametrize("name", ["treatment_en_3min", "treatment_own_media", "treatment_staged_12min"])
def test_the_request_the_producer_receives_has_no_menu_look_or_music_text(name):
    t = tfx(name)
    own = name == "treatment_own_media"
    photos = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i} of the trip"} for i in (1, 2)] if own else None
    clips = [{"id": "V1", "w": 1920, "h": 1080, "duration": 4.0, "audio": True, "summary": "a tram climbing a hill", "lines": ["a tram", "a street"], "speech": "hello"}] if own else None
    user = TP.treatment_user(t["request"]["prompt"], t["notes"], t["request"]["minutes"], skill_ids=["explainer-education", "photo-memories"], photos=photos, video_assets=clips,
                             options={"brief": {"audience": "family", "tone": "warm"}}, speakers="")
    for marker in ("SCENE TYPES", "scene_type", "`", "intent", "Visuals", "VISUAL TOPIC", "WHITEBOARD VIDEO", "CARTOON VIDEO", "music", "Stock photographs", "(menu types only)", "placement"):
        assert marker not in user, marker
    for i in ("kinetic_text", "photo_collage", "photo_frame", "chapter_card", "annotated_image", "vector_scene", "scale_compare", "bar_race", "flowchart", "pictogram", "gallery", "diagram"):
        assert i not in user
    if own:
        assert "V1: a tram climbing a hill (4 s, its own sound is heard while it plays). Said in it: hello" in user and "P1: photo 1 of the trip" in user


def test_the_craft_guides_the_producer_gets_have_no_picture_line():
    for gid in P.genre_ids():
        text = P.craft_guide([gid])
        assert text and "Visuals" not in text and "VISUAL TOPIC" not in text and "music" not in text.lower()


# ---------------------------------------------------------------------------------------------- off is byte for byte what it was
@pytest.mark.parametrize("name", D.SCENARIOS)
def test_with_the_treatment_off_every_request_body_is_what_it_was(name):
    res, fake = run(name)
    assert digest(fake.calls) == GOLDEN_CALLS[name]
    assert "treatment" not in res["research"] and "treatment" not in res["plan"] and "treatment" not in res["research"]["v3"]["stages"]
    fx = fixture(name)
    res2, fake2 = run(fx, Fake(fx), treatment=False)   # the argument spelt out
    assert digest(fake2.calls) == GOLDEN_CALLS[name]


def test_with_the_treatment_on_but_nothing_to_work_from_the_calls_are_the_old_ones():
    fx = dict(fixture("en_3min"), notes="")
    res, fake = run(fx, TFake(fx, {}), treatment=True, notes="")
    assert not fake.of("treatment") and res["research"]["treatment"] == {"mode": "on", "ran": False, "skipped": "nothing_to_work_from"}
    res0, fake0 = run(fx, Fake(fx), notes="")
    assert digest(fake.calls) == digest(fake0.calls)   # the same request bodies as with the treatment off
    assert res["plan"]["treatment"] == {"mode": "on", "ran": False, "skipped": "nothing_to_work_from"}


# ---------------------------------------------------------------------------------------------- the beat sheet's input with the treatment
def test_the_beat_sheet_receives_the_treatment_and_only_the_note_pages_it_used():
    res, fake, t = en_case(treatment=True)
    assert [c["kind"] for c in fake.calls][:3] == ["s0", "small", "small"] and [c["kind"] for c in fake.calls].index("treatment") < [c["kind"] for c in fake.calls].index("s1")
    s1 = fake.of("s1")[0]
    user = s1["messages"][0]["content"]
    assert "TREATMENT. This is the producer's plan" in user and "Promise: Show how a harmless piece" in user and "Opens: Smallpox killed" in user
    assert "   - Smallpox killed an estimated 300 million people in the 20th century." in user and "Left out of the research (do not use): The Vacca (disambiguation) page" in user
    assert "## Vaccine" in user and "## Smallpox" in user and "Vacca is a Latin word" not in user   # the random page is not in front of the writer
    assert "the pages the treatment draws on" in user and "VAGUE REQUEST" not in user
    assert user.index("TREATMENT.") < user.index("Grounding notes")
    assert s1["system"] == fake.of("s1")[0]["system"] and s1["system"].startswith(P.CORE_PROMPT)   # the cached prefix of the beat sheet is untouched
    off = run("en_3min")[1].of("s1")[0]
    assert off["system"] == s1["system"] and off["schema"] == s1["schema"] and off["model"] == s1["model"] and off["effort"] == s1["effort"]


def test_the_beat_sheet_text_without_the_treatment_is_what_it_was_and_with_it_adds_only_the_plan():
    fx = fixture("en_3min")
    topic = "How vaccines teach the immune system to recognise a germ it has never met before"
    base = P.beat_sheet_prompt(topic, "## Vaccine\nA fact.", 3.0, P.Case(), skill_ids=["explainer-education"])
    with_t = P.beat_sheet_prompt(topic, "## Vaccine\nA fact.", 3.0, P.Case(), skill_ids=["explainer-education"], treatment="TREATMENT. A plan.")
    assert base.system == with_t.system and base.scene_types == with_t.scene_types
    assert base.user.replace("Grounding notes (may be empty)", "Grounding notes (the pages the treatment draws on: take exact numbers and names from here; may be empty)") == with_t.user.replace("TREATMENT. A plan.\n\n", "")
    assert P.beat_sheet_prompt("Cats", "", 3.0, P.Case()).user == P.beat_sheet_prompt("Cats", "", 3.0, P.Case(), treatment="").user
    vague = P.beat_sheet_prompt("Cats", "", 3.0, P.Case())
    assert "VAGUE REQUEST" in vague.user and "VAGUE REQUEST" not in P.beat_sheet_prompt("Cats", "", 3.0, P.Case(), treatment="T").user   # the producer chose the angle
    assert fx   # (the fixture loads)


def test_the_props_stage_still_sees_the_notes_for_the_numbers_on_screen_but_only_the_selected_pages():
    res, fake, t = en_case(treatment=True)
    for c in fake.of("s2"):
        assert "Vacca" not in c["messages"][0]["content"]
    assert res["plan"]["planner"] == "v3" and res["plan"]["treatment"]["ran"] is True


def test_the_producer_call_is_sonnet_medium_with_a_structured_answer_and_its_cost_is_recorded():
    res, fake, t = en_case(treatment=True)
    c = fake.of("treatment")[0]
    model, effort = model_roles.treatment_model_and_effort()
    assert (c["model"], c["effort"], c["thinking"]) == (model, effort, None) and effort == "medium" and "sonnet" in model
    assert c["schema"] == S.treatment_schema() and c["system"] == P.TREATMENT_PROMPT and len(c["messages"]) == 1
    stages_ = res["research"]["v3"]["stages"]
    assert stages_["treatment"]["calls"] == 1 and stages_["treatment"]["cost_usd"] == 0.03
    assert round(sum(s["cost_usd"] for s in stages_.values()), 6) == res["spend"]["parts"]["script"] == res["research"]["v3"]["cost_usd"]   # the video is charged for it
    info = res["research"]["treatment"]
    assert info["ran"] and info["sections"] == 4 and info["dropped"] == 1 and info["notes_kept_chars"] < info["notes_chars"] and "seconds" in info and "failed" not in info
    stamp = res["plan"]["treatment"]
    assert {k: v for k, v in stamp.items() if k != "document"} == {"mode": "on", "ran": True, "seconds": info["seconds"], "sections": 4, "voices": 1, "dropped": 1}
    assert stamp["document"]["dropped"][0]["item"] == "The Vacca (disambiguation) page" and len(json.dumps(stamp)) < 6000   # the plan keeps the treatment itself: what was kept and what was dropped, to compare


def test_the_model_role_can_be_tuned_without_code(monkeypatch):
    monkeypatch.setenv("V3_TREATMENT_MODEL_ID", "x.model")
    monkeypatch.setenv("V3_TREATMENT_EFFORT", "high")
    assert model_roles.treatment_model_and_effort() == ("x.model", "high")


# ---------------------------------------------------------------------------------------------- the skip rule
@pytest.mark.parametrize("minutes,notes,photos,clips,skipped", [
    (0.5, "## A\nfact", None, None, "short"),
    (0.74, "## A\nfact", None, None, "short"),
    (0.75, "## A\nfact", None, None, ""),
    (3.0, "## A\nfact", None, None, ""),
    (3.0, "", None, None, "nothing_to_work_from"),
    (3.0, "   \n", [], [], "nothing_to_work_from"),
    (3.0, "", [{"id": "P1"}], None, ""),
    (3.0, "", None, [{"id": "V1"}], ""),
    (0.5, "", [{"id": "P1"}], None, "short"),
])
def test_the_skip_rule(minutes, notes, photos, clips, skipped):
    assert stages.treatment_skip(minutes, notes, photos, clips) == skipped


def test_a_thirty_second_video_gets_no_producer_call():
    fx = fixture("tiktok_30s")
    res, fake = run(fx, TFake(fx, tfx("treatment_en_3min")["treatment"]), treatment=True)
    assert not fake.of("treatment") and res["research"]["treatment"]["skipped"] == "short"
    assert digest(fake.calls) == GOLDEN_CALLS["tiktok_30s"]   # and the request bodies are the old ones


# ---------------------------------------------------------------------------------------------- when the treatment fails: the old path, recorded
@pytest.mark.parametrize("how", ["exception", "not_json", "wrong_shape", "no_sections", "refused_schema"])
def test_a_failed_treatment_leaves_the_beat_sheet_on_the_raw_notes_and_is_recorded(how):
    t = tfx("treatment_en_3min")
    fx = dict(fixture("en_3min"), notes=t["notes"])
    answers = {"exception": lambda rec: RuntimeError("throttled"), "not_json": lambda rec: "I think the video should be about vaccines.", "wrong_shape": lambda rec: {"promise": "x"},
               "no_sections": lambda rec: {**t["treatment"], "sections": []}, "refused_schema": lambda rec: stages.SchemaRejected("too complex")}
    res, fake = run(fx, TFake(fx, answers[how]), treatment=True)
    assert res["legit"] and res["plan"]["planner"] == "v3" and "v3_fallback" not in res["research"]   # the video is made
    info = res["research"]["treatment"]
    assert info["ran"] is False and info["failed"] and "skipped" not in info and res["plan"]["treatment"]["failed"] == info["failed"]
    off_fake = run(fx, Fake(fx))[1]
    assert digest([c for c in fake.calls if c["kind"] != "treatment"]) == digest(off_fake.calls)   # every other request is the old one: the raw notes reach the writer
    assert "TREATMENT" not in fake.of("s1")[0]["messages"][0]["content"] and "Vacca is a Latin word" in fake.of("s1")[0]["messages"][0]["content"]
    if how != "exception" and how != "refused_schema":
        assert res["research"]["v3"]["stages"]["treatment"]["cost_usd"] == 0.03   # an answer that came back was paid for, and it is on the video


def test_a_cut_off_producer_is_asked_once_more_with_more_room_like_every_stage():
    t = tfx("treatment_en_3min")
    fx = dict(fixture("en_3min"), notes=t["notes"])
    state = {"n": 0}

    def chat(system, messages, **kw):
        if system.startswith("You are the PRODUCER"):
            state["n"] += 1
            return stages.Reply(json.dumps(t["treatment"]) if state["n"] > 1 else "{", {"model": kw["model"], "cost_usd": 0.01, "stop_reason": "max_tokens" if state["n"] == 1 else "end_turn"})
        return Fake(fx)(system, messages, **kw)
    res, _ = run(fx, chat, treatment=True)   # type: ignore[arg-type]
    assert state["n"] == 2 and res["research"]["treatment"]["ran"] and res["research"]["v3"]["stages"]["treatment"]["calls"] == 1 and res["research"]["v3"]["stages"]["treatment+retry"]["calls"] == 1


# ---------------------------------------------------------------------------------------------- the producer's plan: touch-ups and what the writer reads
def _run_obj(photos=None, clips=None):
    return stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), photos=photos, video_assets=clips)


def test_normalise_drops_pictures_the_person_does_not_have_and_places_each_once():
    t = tfx("treatment_own_media")["treatment"]
    run_ = _run_obj([{"id": "P1"}, {"id": "P2"}], [{"id": "V1"}])
    out = stages.normalise_treatment(t, run_)
    placed = [m["id"] for s in out["sections"] for m in s["media"]]
    assert placed == ["P1", "V1", "P2"]   # P9 does not exist
    t2 = copy.deepcopy(t)
    t2["sections"][1]["media"].append({"id": "p1", "shows": "again"})
    assert [m["id"] for s in stages.normalise_treatment(t2, run_)["sections"] for m in s["media"]] == ["P1", "V1", "P2"]   # a picture belongs to the first place it is given
    assert t["sections"][1]["media"][1]["id"] == "P9"   # the answer itself is not changed


def test_select_notes_keeps_the_named_pages_in_order_and_everything_when_nothing_matches():
    notes = "## Alpha\nA.\n\n## Beta (band)\nB.\n\n## Gamma\nC."
    t = {"sections": [{"sources": ["gamma", "Alpha"]}]}
    assert TP.select_notes(notes, t) == "## Alpha\nA.\n\n## Gamma\nC."
    assert TP.select_notes(notes, {"sections": [{"sources": ["Delta"]}]}) == notes and TP.select_notes(notes, {"sections": [{"sources": []}]}) == notes
    assert TP.select_notes("no pages here", {"sections": [{"sources": ["x"]}]}) == "no pages here"
    assert TP.select_notes(notes, {"sections": [{"sources": ["Beta"]}]}) == "## Beta (band)\nB."   # a page named in part


def test_the_rendered_plan_has_each_part_and_names_the_speaker_only_with_several_voices():
    one = TP.render(tfx("treatment_en_3min")["treatment"])
    assert "narrator speaks" not in one and "Voices: narrator: tells" in one and one.startswith("TREATMENT.")
    own = TP.render(stages.normalise_treatment(tfx("treatment_own_media")["treatment"], _run_obj([{"id": "P1"}, {"id": "P2"}], [{"id": "V1"}])))
    assert "Voices: ana (the grandmother): remembers" in own and "leo, ana speak" in own and "Own pictures here: P1: the arrival in the city; V1: the tram climbing the hill, with its own sound" in own
    assert "P9" not in own


def test_check_treatment_asks_for_a_usable_plan():
    good = tfx("treatment_en_3min")["treatment"]
    assert S.check_treatment(good) == []
    assert S.check_treatment("text") and S.check_treatment({**good, "promise": " "}) and S.check_treatment({**good, "sections": []}) and S.check_treatment({k: v for k, v in good.items() if k != "dropped"})
    assert S.check_treatment({**good, "sections": [{**good["sections"][0], "points": []}]})
    assert S.check_treatment({**good, "extra": 1})


# ---------------------------------------------------------------------------------------------- own pictures and several voices
def own_case():
    t = tfx("treatment_own_media")
    fx, photos = D.photo_fixture()
    long = ["Leo asked what the street looked like when she was small, and Ana laughed, because the tram bells were the first thing she remembered, ringing all the way up the hill each morning.",
            "She said the trams were yellow then too, and the tiles on the walls were the same blue, though the shops were different and the children played on the steps outside the church every single afternoon.",
            "By evening the light on the river was exactly as she remembered it, golden and slow, and she said that this was the one thing the years had not changed at all."]
    for b, text in zip(fx["s1"][0]["beats"], long):
        b["narration"] = text
    fx = dict(fx, request={**fx["request"], "minutes": 0.75, "prompt": t["request"]["prompt"]})
    clips = [{"id": "V1", "w": 1920, "h": 1080, "duration": 4.0, "audio": True, "summary": "a tram climbing a hill", "lines": [], "speech": ""}]
    return fx, photos, clips, t["treatment"]


def test_own_photos_and_clips_are_placed_by_id_and_several_voices_make_the_beat_sheet_a_conversation(monkeypatch):
    fx, photos, clips, treat = own_case()
    sheet = fx["s1"][0]
    sheet["beats"] = [dict(b, speaker="ana" if i % 2 else "leo") for i, b in enumerate(sheet["beats"])]
    sheet["voices"] = [{"id": "ana", "gender": "female"}, {"id": "leo", "gender": "male"}]
    res, fake = run(fx, TFake(fx, treat), photos=photos, treatment=True)
    assert res["research"]["treatment"]["ran"] and res["research"]["treatment"]["media_placed"] == 2 and res["research"]["treatment"]["conversation"] is True   # P9 and V1 are not this video's (no clips given)
    s1 = fake.of("s1")[0]
    user = s1["messages"][0]["content"]
    assert "Own pictures here: P1: the arrival in the city" in user and "Own pictures here: P2: the sunset over the river" in user and "DIALOGUE." in user
    assert "speaker" in s1["schema"]["properties"]["beats"]["items"]["properties"]   # two voices: a speaker on each beat
    assert "Use EVERY photo" in user   # the person's photos snippet is still there (the engine's rule that none is dropped)
    producer = fake.of("treatment")[0]["messages"][0]["content"]
    assert "P1: photo 1 of the trip" in producer and "SCENE TYPES" not in producer and "V1" not in producer


def test_one_voice_stays_one_voice_and_the_beat_sheet_has_no_speaker():
    res, fake, t = en_case(treatment=True)
    assert "conversation" not in res["research"]["treatment"] and "speaker" not in fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"] and "DIALOGUE." not in fake.of("s1")[0]["messages"][0]["content"]


# ---------------------------------------------------------------------------------------------- long videos: one treatment, one slice per section
def test_a_staged_video_gets_one_treatment_with_a_slice_for_each_section():
    t = tfx("treatment_staged_12min")
    fx = dict(fixture("staged_12min"), notes=t["notes"])
    res, fake = run(fx, TFake(fx, t["treatment"]), treatment=True)
    kinds = [c["kind"] for c in fake.calls]
    assert kinds.count("treatment") == 1 and kinds.index("treatment") < kinds.index("s1o") < kinds.index("s1")
    prod = fake.of("treatment")[0]["messages"][0]["content"]
    assert "exactly 8 sections" in prod
    outline = fake.of("s1o")[0]["messages"][0]["content"]
    assert "TREATMENT." in outline and TREATMENT_OUTLINE_NOTE_START in outline
    s1s = sorted(fake.of("s1"), key=lambda c: int(re.search(r"ONE SECTION, (\d+) of", c["messages"][0]["content"]).group(1)))
    assert len(s1s) == 8
    for k, c in enumerate(s1s):
        user = c["messages"][0]["content"]
        assert user.count("<- THIS SECTION") == 1 and user.count("TREATMENT of the whole video") == 1
        here = user.split("<- THIS SECTION")[0].splitlines()[-1]
        assert here.startswith(f"{k + 1}. {t['treatment']['sections'][k]['heading']}")
        assert user.count(f"The key fact of {t['treatment']['sections'][k]['heading'].lower()}.") == 1   # the detail of this section only
        other = t["treatment"]["sections"][(k + 1) % 8]["heading"].lower()
        assert f"The key fact of {other}." not in user
    assert len({c["system"] for c in s1s}) == 1   # every section still reads the same cached prefix
    assert res["plan"]["treatment"]["sections"] == 8 and res["plan"]["planner"] == "v3"


TREATMENT_OUTLINE_NOTE_START = "The treatment above is the plan"


def test_a_staged_treatment_with_the_wrong_number_of_sections_is_not_used():
    t = tfx("treatment_staged_12min")
    fx = dict(fixture("staged_12min"), notes=t["notes"])
    bad = dict(t["treatment"], sections=t["treatment"]["sections"][:5])
    res, fake = run(fx, TFake(fx, bad), treatment=True)
    assert res["research"]["treatment"]["ran"] is False and "5 sections for a video that has 8" in res["research"]["treatment"]["failed"]
    assert "TREATMENT" not in fake.of("s1o")[0]["messages"][0]["content"]
    assert digest([c for c in fake.calls if c["kind"] != "treatment"]) == GOLDEN_CALLS["staged_12min"]


# ---------------------------------------------------------------------------------------------- the switch (the planner switch's mechanism: docs/ENGINE_V3_SWITCH.md)
def test_default_is_off_and_values_are_exactly_on_or_off(monkeypatch):
    monkeypatch.delenv("TREATMENT_DEFAULT", raising=False)
    assert ts.VALUES == ("off", "on") and ts.DEFAULT == "off"
    assert ts.resolve("u", None, flags={}) == "off" and ts.of_event({}) == "off" and ts.of_event(None) == "off" and ts.of_event({"treatment": None}) == "off"
    for bad in ("yes", "ON1", "", 1, True, ["on"], {"on": 1}, None):
        assert ts.clean(bad) is None
    assert ts.clean("ON") == "on" and ts.clean(" off ") == "off"
    for bad in ("maybe", "", 3, ["on"], "true"):
        assert ts.of_event({"treatment": bad}) == "off"


@pytest.mark.parametrize("default,flag,beta,unlimited,requested,expected", [
    (None, None, False, False, None, "off"),
    ("off", None, False, False, None, "off"),
    ("on", None, False, False, None, "on"),
    ("on", "off", False, False, None, "off"),     # the person's flag beats the stack default
    ("off", "on", False, False, None, "on"),
    ("off", None, True, False, "on", "on"),       # a tester's own request
    ("on", None, True, False, "off", "off"),
    ("off", None, False, False, "on", "off"),     # an ordinary account's request is ignored
    ("on", None, False, False, "off", "on"),
    ("off", "off", True, False, "on", "on"),      # the request beats the person's flag
    ("off", None, False, True, "on", "on"),       # unlimited is a tester where the stack allows it (the test environment does)
    ("off", "bogus", False, False, None, "off"),
])
def test_precedence_matrix(monkeypatch, default, flag, beta, unlimited, requested, expected):
    if default is None:
        monkeypatch.delenv("TREATMENT_DEFAULT", raising=False)
    else:
        monkeypatch.setenv("TREATMENT_DEFAULT", default)
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "1")
    flags = {**({"treatment": flag} if flag else {}), **({"planner_beta": True} if beta else {}), **({"unlimited": True} if unlimited else {})}
    assert ts.resolve("u", requested, flags=flags) == expected


def _post(launcher, **extra):
    from tests.test_planner_removed import PROMPT
    from tests.test_hardening import _event
    return launcher.handler(_event(body={"prompt": PROMPT, "target_minutes": 1, **extra}), None)


def test_nothing_changes_for_a_video_made_without_it_and_an_ordinary_accounts_request_is_forgotten(launcher, monkeypatch):
    from tests.test_planner_removed import _launched, _stored_options
    monkeypatch.setenv("TREATMENT_DEFAULT", "off")
    assert _post(launcher)["statusCode"] == 202 and "treatment" not in _launched(launcher) and "treatment" not in _stored_options(launcher)
    assert _post(launcher, treatment="on", target_minutes=2)["statusCode"] == 202 and "treatment" not in _launched(launcher) and "treatment" not in _stored_options(launcher)


def test_a_tester_can_ask_for_it_and_it_is_in_the_input_and_the_stored_request(launcher, aws, monkeypatch):
    from tests.test_planner_removed import _flags, _launched, _stored_options
    monkeypatch.setenv("TREATMENT_DEFAULT", "off")
    _flags(aws, "u1", planner_beta=True)
    assert _post(launcher, treatment="on")["statusCode"] == 202
    assert _launched(launcher)["treatment"] == "on" and _stored_options(launcher)["treatment"] == "on"   # Try again plans the same way
    monkeypatch.setenv("TREATMENT_DEFAULT", "on")   # and the same tester can ask for off where the stack default is on (nothing is written: off is what no value means)
    assert _post(launcher, treatment="off", target_minutes=2)["statusCode"] == 202 and "treatment" not in _launched(launcher) and "treatment" not in _stored_options(launcher)


@pytest.mark.parametrize("bad", ["maybe", True, 1, ["on"], "ON"])
def test_a_bad_value_is_a_400_and_charges_nothing(launcher, bad):
    r = _post(launcher, treatment=bad)
    assert r["statusCode"] == 400 and "treatment" in r["body"]


def test_a_null_treatment_means_none(launcher):
    assert _post(launcher, treatment=None)["statusCode"] == 202


def test_the_stack_default_and_the_persons_flag(launcher, aws, monkeypatch):
    from tests.test_planner_removed import _flags, _launched
    monkeypatch.setenv("TREATMENT_DEFAULT", "on")
    assert _post(launcher)["statusCode"] == 202 and _launched(launcher)["treatment"] == "on"
    _flags(aws, "u1", treatment="off")
    assert _post(launcher, target_minutes=2)["statusCode"] == 202 and "treatment" not in _launched(launcher)


def test_the_planner_in_a_request_does_not_touch_the_treatment_switch(launcher, aws, monkeypatch):
    from tests.test_planner_removed import _flags, _launched
    monkeypatch.setenv("TREATMENT_DEFAULT", "off")
    _flags(aws, "u1", planner_beta=True)
    assert _post(launcher, planner="v3", treatment="on")["statusCode"] == 202   # (a planner in the request is ignored since R210)
    got = _launched(launcher)
    assert "planner" not in got and got["treatment"] == "on"


def test_the_handler_wires_the_setting_from_the_event(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    from tests.test_engine_e2e import start_video
    from tests.test_planner_removed import _plan_of
    seen = []
    real = plan_handler.v3_director.direct

    def spy(prompt, **kw):
        seen.append(("v3", kw.get("treatment")))
        return real(prompt, **kw)
    monkeypatch.setattr(plan_handler.v3_director, "direct", spy)
    plan_handler.handler(start_video(plan_env, "t-off"), None)
    plan_handler.handler({**start_video(plan_env, "t-on"), "treatment": "on"}, None)
    assert seen == [("v3", None), ("v3", True)]
    (i0, p0), (i1, p1) = _plan_of(plan_env, "t-off"), _plan_of(plan_env, "t-on")
    assert "treatment" not in i0 and "treatment" not in p0   # off: nothing is written
    assert i1["treatment"] == "on" and p1["treatment"]["mode"] == "on"   # on: recorded on the video and in the plan


def test_the_video_status_names_the_treatment_only_when_it_is_on(monkeypatch, aws):
    import get_video
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    for vid, extra in (("t-none", {}), ("t-on", {"treatment": "on"}), ("t-off", {"treatment": "off"})):
        aws.Table("Videos").put_item(Item={"video_id": vid, "user_id": "u1", "status": "COMPLETE", "title": "T", "video_uri": f"s3://videomk.com/videos/u1/{vid}/r1.mp4", **extra})

    def get(vid):
        r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
        assert r["statusCode"] == 200
        return json.loads(r["body"])
    assert "treatment" not in get("t-none") and "treatment" not in get("t-off") and get("t-on")["treatment"] == "on"


def test_the_stack_gets_one_more_environment_variable_and_no_new_resource(tmp_path):
    import sys
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    backend = os.path.abspath(os.path.join(HERE, ".."))
    cwd = os.getcwd()
    os.chdir(backend)
    sys.path.insert(0, backend)
    try:
        try:
            from backend_stack import BackendStack
        except ImportError as e:   # an installed aws-cdk-lib older than catalog.py needs (aws_s3vectors): the same reason tests/test_planner_switch.py's stack test cannot run on such a machine
            pytest.skip(f"the stack cannot be imported here: {e}")
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")

        def build(n, ctx, extra=None):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=str(tmp_path / f"out{n}"))
            cfg = {"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"], "logoutUrls": ["https://qa.videomk.com/"], **(extra or {})}
            return Template.from_stack(BackendStack(app, "videomk-qa", stage="qa", stage_cfg=cfg, env=cdk.Environment(account="123456789012", region="eu-west-1"))).to_json()

        default, ctx_on, cfg_on = build(0, {}), build(1, {"treatment": "on"}), build(2, {}, {"treatment": "on"})
        with pytest.raises(Exception):
            build(3, {"treatment": "maybe"})
    finally:
        os.chdir(cwd)

    def launcher_env(t):
        fns = [v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("Handler") == "sf_launcher.handler"]
        assert len(fns) == 1
        return fns[0]["Properties"]["Environment"]["Variables"]
    assert launcher_env(default)["TREATMENT_DEFAULT"] == "off" and launcher_env(ctx_on)["TREATMENT_DEFAULT"] == "on" and launcher_env(cfg_on)["TREATMENT_DEFAULT"] == "on"
    assert len(ctx_on["Resources"]) == len(default["Resources"]) == len(cfg_on["Resources"])
    others = [v["Properties"].get("Handler") for v in default["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and "TREATMENT_DEFAULT" in v["Properties"].get("Environment", {}).get("Variables", {})]
    assert others == ["sf_launcher.handler"]


def test_the_stack_source_reads_the_default_from_context_or_stages_json_and_gives_it_to_the_launcher_only():
    """Always runs (the synth test above needs a current aws-cdk-lib): the wiring is the planner default's, spelt for `treatment`."""
    src = open(os.path.join(HERE, "..", "backend_stack.py"), encoding="utf-8").read()
    assert 'self.node.try_get_context("treatment") or stage_cfg.get("treatment") or "off"' in src and 'not in ("on", "off")' in src
    assert src.count('"TREATMENT_DEFAULT": treatment_default') == 1 and src.count('"TREATMENT_DEFAULT"') == 1


def test_stages_json_keeps_the_treatment_off_everywhere():
    stages_json = json.load(open(os.path.join(HERE, "..", "stages.json")))
    assert all(cfg.get("treatment", "off") == "off" for cfg in stages_json.values())


def test_nothing_in_v2_reads_the_treatment_prompt_and_the_producer_never_imports_the_menu_text():
    """The producer module is plain data and text: it must not import the scene menu, the specs or the music prompt (it is not told about them)."""
    import ast
    src = open(os.path.join(LAMBDAS, "engine", "v3", "prompts", "treatment.py"), encoding="utf-8").read()
    mods = {n.module for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Import) for a in n.names}
    assert not (mods & {"menu", "specs", "music", "whiteboard", "core", "assemble"}), mods
