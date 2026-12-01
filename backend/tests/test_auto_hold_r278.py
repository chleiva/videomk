"""R278 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): when the style is Auto, a look listed in the knob `experimental_looks` is offered to the planner only if the person's own request asks for
it (cartoon, animated characters, a presenter, a mascot, in English or Spanish). It is DATA (`options["auto_hold"]`, read by `engine/art_direction.candidates`), never a prompt rule. Choosing Cartoon in the
picker changes nothing; an empty knob is today's behaviour.
R323 (owner, 1 Dec 2026) tightens this for CARTOON: words (and the request check's reading of them) never ask for cartoon, so a cartoon wish in words leaves cartoon held exactly like a
request that says nothing. Only the selection in the form lifts the hold. The whiteboard can still be asked for in words. A fake request check (the model's look reading) and a fake director: no model, nothing is paid."""
import json

import pytest

from common import experimental, first_video, look_choice, looks, plans
from engine import art_direction as ad, presenter_policy as pp
from engine.v3 import small
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_quote_api import A, create, funded, key_and_config  # noqa: F401  (fixtures)

KIDS = ["kids-family"]
CARTOON_ASKS = [
    "Why do cats purr? Make it a cartoon for kids",
    "A cartoon about the water cycle",
    "Los planetas en dibujos animados para niños",
    "Explain recycling with animated characters",
    "Why is the sky blue? Explained by a fox and a bear",
    "Cómo funcionan las abejas, con personajes animados",
    "A video about volcanoes with a cartoon presenter",
    "Why the sky is blue, with an owl",
    "Una historia explicada por un zorro",
    "Tell me about tides in an illustrated style, cartoon scenes",
]
NOT_ASKING = [
    "Why do cats purr? For kids",
    "A bedtime story about a brave little turtle",
    "How to tie a tie, a quick tutorial",
    "Python for beginners, a coding tutorial",
    "Los planetas para niños",
    "Un chiste divertido sobre gatos",
    "A story with three characters who argue about lunch",   # a number of characters in a story is not a look wish
    "How bears hibernate",
]


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES"):
        monkeypatch.setenv(k, "1")
    plans.set_config(None)
    yield
    plans.set_config(None)


def cands(options=None, skills=KIDS, minutes=1.0):
    return ad.candidates(skill_ids=skills, photos=None, deck=False, research_mode="encyclopedia", minutes=minutes, options=options or {})


CARTOONISH = {"presenter", "conversation", "presenter_board"}


# ------------------------------------------------------------------ the rule (common/experimental.auto_hold)
@pytest.mark.parametrize("prompt", CARTOON_ASKS + ["How to travel with a cat", "The history of cartoons"])
def test_a_request_that_asks_for_cartoon_in_words_is_not_offered_cartoon(prompt):
    """R323: the words never lift the hold on cartoon, and the director makes no cartoon video from them."""
    assert experimental.auto_hold(prompt, {}) == ["cartoon"] and "cartoon" not in experimental.asked_looks(prompt)
    assert ad.decide(prompt, options={"auto_hold": ["cartoon"]}, skill_ids=KIDS, minutes=1.0).look != "cartoon" and ad.decide(prompt, skill_ids=KIDS, minutes=1.0).look != "cartoon"
    assert experimental.auto_hold(prompt, {"look": "cartoon"}) == [] and ad.decide(prompt, options={"look": "cartoon"}, skill_ids=KIDS, minutes=1.0).look == "cartoon"   # selected: made


@pytest.mark.parametrize("prompt", NOT_ASKING)
def test_a_request_that_does_not_ask_is_not_offered_cartoon(prompt):
    assert experimental.auto_hold(prompt, {}) == ["cartoon"]


def test_the_request_checks_own_reading_never_asks_for_cartoon_but_does_for_the_whiteboard():
    fake = lambda wish: {"wish": wish, "serious": False}   # the model's `look` reading (look_choice.clean_model_look)
    assert experimental.auto_hold("A trip to the zoo for my niece", {}, read=fake("characters")) == ["cartoon"]   # R323
    assert experimental.auto_hold("A trip to the zoo for my niece", {}, read=fake("cartoon")) == ["cartoon"]      # R323
    plans.set_config({"experimental_looks": ["cartoon", "whiteboard"]})
    assert experimental.auto_hold("A trip to the zoo for my niece", {}, read=fake("whiteboard")) == ["cartoon"]   # the whiteboard is still asked for by the reading (and by words)
    assert set(experimental.auto_hold("A trip to the zoo for my niece", {}, read=fake("cartoon"))) == {"cartoon", "whiteboard"}
    plans.set_config(None)
    assert experimental.auto_hold("A trip to the zoo for my niece", {}, read=fake("other")) == ["cartoon"]
    assert experimental.auto_hold("A trip to the zoo for my niece", {}, read=None) == ["cartoon"]
    assert experimental.auto_hold("Real footage only, no cartoons", {}, read=fake("cartoon")) == ["cartoon"]   # "no cartoons" wins, as everywhere else (looks.wishes)


def test_an_empty_knob_is_todays_behaviour_nothing_is_held():
    plans.set_config({"experimental_looks": []})
    for prompt in NOT_ASKING + CARTOON_ASKS:
        assert experimental.auto_hold(prompt, {}) == []
    assert cands() == ["footage", "whiteboard"]   # R319 (it replaces R278's "Auto may pick cartoon"): nothing is held, and Auto still offers no cartoon direction
    assert not CARTOONISH & set(cands({"auto_hold": []}))


def test_a_look_the_person_chose_changes_nothing():
    for options in ({"look": "cartoon"}, {"look": "cartoon", "cast": ["fox"]}, {"style": "cartoon"}, {"presenter": "owl"}, {"cast": ["fox", "bear"]}, {"extras": ["board"]}, {"look": "real"}, {"look": "whiteboard"}):
        assert experimental.chose(options) and experimental.auto_hold("Why do cats purr? For kids", options) == []
    for options in ({}, {"look": "auto"}, {"presenter": "none"}, {"presenter": "auto"}, {"style": "auto"}):
        assert not experimental.chose(options)


def test_only_looks_in_the_knob_are_held_and_real_and_auto_never():
    plans.set_config({"experimental_looks": ["cartoon", "whiteboard"]})
    assert experimental.auto_hold("How vaccines work", {}) == ["cartoon", "whiteboard"] or set(experimental.auto_hold("How vaccines work", {})) == {"cartoon", "whiteboard"}
    assert experimental.auto_hold("How vaccines work, as a whiteboard video", {}) == ["cartoon"]
    plans.set_config({"experimental_looks": ["real", "auto"]})
    assert experimental.auto_hold("How vaccines work", {}) == []


def test_a_broken_read_of_the_knob_never_holds_anything_or_raises(monkeypatch):
    monkeypatch.setattr(plans, "config", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ssm down")))
    assert experimental.auto_hold("Why do cats purr? For kids", {}) == []


# ------------------------------------------------------------------ what the planner is offered
def test_auto_with_the_hold_offers_no_cartoon_direction_and_otherwise_the_same_list():
    held = {"auto_hold": ["cartoon"]}
    assert cands() == ["footage", "whiteboard"] == cands(held)                                            # R319: with or without the hold, the kids' topic gets a whiteboard or real pictures
    for skills in (KIDS, ["funny-light"], ["kids-family", "funny-light"], ["tutorial-howto"], ["explainer-education"], ["coding-tutorial"]):
        for options in ({}, held, {"auto_hold": []}, {"auto_hold": ["whiteboard"]}, {"presenter": "auto"}):
            for minutes in (0.25, 1.0, 3.0):
                assert not CARTOONISH & set(cands(options, skills=skills, minutes=minutes)), (skills, options, minutes)   # R319: no cartoon recipe under Auto for any skills, hold or length
    assert cands(held, skills=["funny-light"]) == ["footage"]                                             # (no whiteboard policy for a joke: plain footage)
    assert cands(held, skills=["tutorial-howto"]) == ["footage", "whiteboard"]
    assert cands(held, skills=["explainer-education"]) == ["footage", "whiteboard"] == cands(skills=["explainer-education"])   # a topic that never offered cartoon is untouched
    assert not CARTOONISH & set(cands(held, skills=["coding-tutorial"], minutes=3.0))


def test_a_whiteboard_in_the_hold_takes_the_whiteboard_out_but_leaves_the_cartoon_ones():
    assert cands({"auto_hold": ["whiteboard"]}) == ["footage"]              # the whiteboard hold still takes the whiteboard out; R319: there is no cartoon direction to leave
    assert cands({"auto_hold": ["cartoon", "whiteboard"]}) == ["footage"]
    assert cands({"auto_hold": ["whiteboard"]}, skills=["explainer-education"]) == ["footage"] and cands(skills=["explainer-education"]) == ["footage", "whiteboard"]


def test_the_hold_is_data_for_the_director_not_a_prompt_rule():
    seen = []

    def ask(system, user):
        seen.append((system, user))
        return json.dumps({"direction": "whiteboard", "why": "Steps are clearest drawn."})
    d = ad.decide("Why do cats purr? For kids", options={"auto_hold": ["cartoon"]}, skill_ids=KIDS, minutes=1.0, ask=ask)
    assert d.recipe == "whiteboard" and d.candidates == ["footage", "whiteboard"]
    system, user = seen[0]
    assert system == ad.AUTO_SYSTEM                                                                         # the instructions are exactly what they were
    assert "Directions you may choose from: footage, whiteboard" in user
    # a model that insists on a held direction is not obeyed: it is not in the list
    d = ad.decide("Why do cats purr? For kids", options={"auto_hold": ["cartoon"]}, skill_ids=KIDS, minutes=1.0, ask=lambda s, u: '{"direction": "conversation", "why": "Two friends."}')
    assert d.recipe == "footage"


def test_with_one_candidate_left_there_is_no_model_call_and_no_cartoon():
    d = ad.decide("A bedtime story for kids", options={"auto_hold": ["cartoon"]}, skill_ids=["funny-light"], minutes=1.0, ask=lambda s, u: pytest.fail("no call needed"))
    assert d.recipe == "footage" and d.candidates == ["footage"] and d.look == "real"
    v, w, p = ad.policies(d, "A bedtime story for kids", skill_ids=["funny-light"])
    assert not (v.allowed or w.allowed or p.allowed)                                                         # no cartoon scenes, no presenter characters, no board
    assert not CARTOONISH & set(ad.candidates(skill_ids=["funny-light"], photos=None, deck=False, research_mode="encyclopedia", minutes=1.0, options={"auto_hold": ["cartoon"]}))


def test_a_cartoon_the_person_selected_is_still_made_even_if_a_hold_is_present():
    """The launcher never sends a hold for these, but the engine must not turn a choice into a refusal if one arrives."""
    held = {"auto_hold": ["cartoon"]}
    assert ad.decide("x", options={**held, "look": "cartoon", "cast": ["owl"]}).recipe == "presenter"
    assert ad.decide("x", options={**held, "style": "cartoon"}).recipe == "presenter"
    assert ad.decide("x", options={**held, "presenter": "fox"}).cast == ["fox"]
    assert ad.decide("Why is the sky blue? Explained by a fox and a bear", options={**held, "style": "cartoon"}, skill_ids=KIDS, minutes=0.75).recipe == "conversation"   # selected: the words name the cast
    assert ad.decide("Why is the sky blue? Explained by a fox and a bear", options=held, skill_ids=KIDS, minutes=0.75).look != "cartoon"   # R323: words alone, with or without a hold
    assert ad.decide("Los planetas en dibujos animados", options=held, skill_ids=KIDS).look != "cartoon" and ad.decide("Los planetas en dibujos animados", skill_ids=KIDS).look != "cartoon"


def test_a_bad_hold_value_is_ignored():
    for junk in (None, "cartoon", 7, [1, None], {"cartoon": True}):
        assert cands({"auto_hold": junk}) == ["footage", "whiteboard"] == cands()   # ignored: the same list as without a hold (R319: that list has no cartoon direction)


def test_the_hold_reaches_the_director_through_the_v3_look_step():
    seen = []

    def ask(system, user, n):
        seen.append(user)
        return '{"direction": "whiteboard", "why": "Drawn steps."}'
    opts = {"auto_hold": ["cartoon"]}
    direction, v, w, p = small.art_direction("Why do cats purr? For kids", options=opts, decide_options=opts, skill_ids=KIDS, photos=None, research_mode="encyclopedia", minutes=1.0, language="en",
                                              expected_beats=6, vector_search=None, ask=ask)
    assert direction.recipe == "whiteboard" and w.allowed and not v.allowed and not p.allowed
    assert "presenter" not in seen[0] and "conversation" not in seen[0]


# ------------------------------------------------------------------ every path where Auto could end in cartoon
def test_every_auto_path_to_a_cartoon_scene_goes_through_the_candidates():
    """Presenter characters, the cartoon backdrops and the board all belong to the cartoon recipes; no other code builds a presenter or vector policy for `auto`."""
    import inspect
    from engine import art_direction
    src = inspect.getsource(art_direction)
    assert src.count("presenter_policy.Policy(True") == 1 and src.count("vector_policy.decide(") == 1      # both only under `d.look == "cartoon"` in `policies`
    for recipe in ("footage", "whiteboard"):
        v, w, p = ad.policies(ad.Direction(recipe), "x", skill_ids=KIDS)
        assert not (v.allowed or p.allowed)
    # a recipe the candidates withheld is never built for an auto video
    d = ad.decide("Why do cats purr? For kids", options={"auto_hold": ["cartoon"]}, skill_ids=KIDS, ask=lambda s, u: '{"direction": "presenter_board", "why": "x"}')
    assert d.look != "cartoon"


def test_the_first_video_default_sketch_look_is_not_picked_when_that_look_is_experimental(monkeypatch):
    monkeypatch.setattr(first_video, "enabled", lambda: True)
    monkeypatch.setattr(first_video, "is_first", lambda *a, **k: True)
    plans.set_config({"experimental_looks": ["whiteboard"]})
    opts = {}
    assert first_video.decide("u1", "v1", "How do magnets work?", opts)["kind"] == "first" and "style" not in opts    # Auto, with the whiteboard held by the launcher
    plans.set_config({})
    opts = {}
    assert first_video.decide("u1", "v2", "How do magnets work?", opts)["kind"] == "first" and opts["style"] == "whiteboard"   # today's default sketch


# ------------------------------------------------------------------ the launcher stamps the data
def sent(launcher):  # noqa: F811
    return json.loads(launcher.fake.calls[-1]["input"])


def test_the_launcher_sends_the_hold_when_the_request_does_not_ask(launcher, key_and_config):  # noqa: F811
    funded(A, 100)
    code, body = create(launcher, A, prompt="A bedtime story for kids about a turtle", target_minutes=1)
    assert code == 202 and sent(launcher)["auto_hold"] == ["cartoon"]
    row = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": body["video_id"]})["Item"]
    assert json.loads(row["request_json"])["options"]["auto_hold"] == ["cartoon"]                       # a "Try again" runs the same request the same way


def test_the_launcher_keeps_the_hold_when_the_request_asks_for_cartoon_in_words(launcher, key_and_config):  # noqa: F811
    """R323: at Create a cartoon wish in words is a normal video: 202, no refusal, the hold on cartoon stays, no cartoon style is stored."""
    funded(A, 100)
    for prompt in ("A cartoon about a turtle who learns to swim", "Una historia de dibujos animados sobre una tortuga", "A turtle story explained by a fox"):
        code, body = create(launcher, A, prompt=prompt, target_minutes=1)
        assert code == 202 and sent(launcher)["auto_hold"] == ["cartoon"] and sent(launcher).get("look") != "cartoon" and sent(launcher).get("style") != "cartoon"
        assert (body.get("look") or {}).get("style") != "cartoon" and not (body.get("look") or {}).get("presenter")


def test_the_launcher_sends_no_hold_when_the_person_picked_cartoon_or_another_look(launcher, key_and_config):  # noqa: F811
    funded(A, 100)
    for extra in ({"look": "cartoon"}, {"look": "cartoon", "cast": ["fox"]}, {"style": "cartoon"}, {"presenter": "owl"}, {"look": "real"}, {"look": "whiteboard"}):
        code, _ = create(launcher, A, prompt="A bedtime story for kids about a turtle", target_minutes=1, **extra)
        assert code == 202 and "auto_hold" not in sent(launcher), extra


def test_the_launcher_sends_no_hold_when_the_knob_is_empty(launcher, key_and_config):  # noqa: F811
    plans.set_config({"experimental_looks": []})
    funded(A, 100)
    assert create(launcher, A, prompt="A bedtime story for kids about a turtle", target_minutes=1)[0] == 202 and "auto_hold" not in sent(launcher)


def test_a_client_cannot_send_its_own_hold(launcher, key_and_config):  # noqa: F811
    funded(A, 100)
    assert create(launcher, A, prompt="A turtle who learns to swim", target_minutes=1, look="cartoon", auto_hold=["real"])[0] == 202 and "auto_hold" not in sent(launcher)
    assert create(launcher, A, prompt="A turtle who learns to swim, the long way", target_minutes=1, auto_hold=[])[0] == 202 and sent(launcher)["auto_hold"] == ["cartoon"]   # nor empty it


def test_the_request_checks_reading_is_used_by_the_launcher(launcher, key_and_config, monkeypatch):  # noqa: F811
    funded(A, 100)
    monkeypatch.setattr(launcher, "gate_and_look", lambda *a, **k: (None, looks.clean_model_look({"wish": "characters"}), 0.0))   # a fake request check that read "animated characters" in a plain request
    assert create(launcher, A, prompt="A trip to the zoo for my niece", target_minutes=1)[0] == 202 and sent(launcher)["auto_hold"] == ["cartoon"]   # R323: a characters reading asks for no cartoon
    plans.set_config({"experimental_looks": ["cartoon", "whiteboard"]})
    monkeypatch.setattr(launcher, "gate_and_look", lambda *a, **k: (None, looks.clean_model_look({"wish": "whiteboard"}), 0.0))
    assert create(launcher, A, prompt="A trip to the zoo for my niece, once more", target_minutes=1)[0] == 202 and sent(launcher)["auto_hold"] == ["cartoon"]   # the reading still lifts the whiteboard's hold
    plans.set_config(None)
    monkeypatch.setattr(launcher, "gate_and_look", lambda *a, **k: (None, None, 0.0))
    assert create(launcher, A, prompt="A trip to the zoo for my niece, again", target_minutes=1)[0] == 202 and sent(launcher)["auto_hold"] == ["cartoon"]
