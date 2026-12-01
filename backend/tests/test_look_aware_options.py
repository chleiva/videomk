"""R197 look-aware Options (docs/LOOK_AWARE_OPTIONS_DESIGN.md), the server side: capabilities say which Options a look can show (`honours`) and which Colors each 3D
background needs (`theme`), under Auto a chosen Colors or 3D background only allows the looks that can show it, and a look that ignores an option still ACCEPTS it
(no 400, nothing stamped). Deterministic: no model, no network."""
import json

import pytest

import capabilities_api
import sf_launcher
from common import look_choice as lc
from engine import art_direction as ad, background, whiteboard_policy


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES", "BG_LOOPS"):
        monkeypatch.setenv(k, "1")
    monkeypatch.delenv("BG_ANIMATED", raising=False)


def _caps(locale="en"):
    ev = {"pathParameters": {"user_id": "u1"}, "headers": {"X-Locale": locale}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}
    r = capabilities_api.handler(ev, None)
    assert r["statusCode"] == 200
    return json.loads(r["body"])["looks"]


def test_capabilities_say_what_each_look_honours():
    by = {t["id"]: t for t in _caps()["look"]["options"]}
    assert {k: v["honours"] for k, v in by.items()} == {"auto": ["colors", "background"], "real": ["colors", "background"], "whiteboard": [], "cartoon": ["colors"]}


def test_capabilities_name_the_colors_each_background_needs():
    ask = {a["id"]: a for a in _caps()["backgrounds"]["ask"]}
    assert {k: ask[k]["theme"] for k in ("gas-brand-dark", "gas-ember-dark", "gas-aurora-dark", "gas-brand-light")} == {
        "gas-brand-dark": "midnight", "gas-ember-dark": "sunrise", "gas-aurora-dark": "midnight", "gas-brand-light": "paper"}
    assert all(a["theme"] is None for a in _caps()["backgrounds"]["ask"] if a["id"] in ("animated", "none"))
    # the phrases are the engine's own table, so a client's fit rule can never drift from `background.loops_for` / `WISH_LOOKS`
    assert {v[2] for v in background.WISH_LOOKS.values()} == {"midnight", "sunrise", "paper"}


def test_honours_is_pinned_to_the_engine():
    assert whiteboard_policy.THEME == "paper"          # a whiteboard video is on paper whatever Colors was chosen: Colors is not honoured
    assert lc.HONOURS["whiteboard"] == [] and "colors" not in lc.HONOURS["whiteboard"]
    assert lc.HONOURS["cartoon"] == ["colors"]         # the drawn ground and the closing card follow the theme; a full-frame backdrop covers any background


def _c(options=None, prompt="", skills=("kids-family",), **kw):
    return ad.candidates(skill_ids=list(skills), photos=kw.get("photos"), deck=False, research_mode="encyclopedia", minutes=1.0, options=options or {}, prompt=prompt)


def test_auto_without_a_choice_keeps_every_look_the_topic_allows():
    assert _c() == ["footage", "whiteboard"]            # R319: Auto never offers a cartoon direction, also for a kids' topic (it replaces R278)
    assert _c(skills=("explainer-education",)) == ["footage", "whiteboard"]


def test_a_chosen_colors_drops_the_whiteboard_only():
    assert _c({"theme": "sunrise"}) == ["footage"]      # R319: no cartoon direction under Auto, so footage is what is left
    assert _c({"theme": "paper"}, skills=("explainer-education",)) == ["footage"]
    assert _c({"theme": None}) == _c()


def test_a_3d_or_moving_background_allows_footage_only(monkeypatch):
    assert _c(prompt="How rain is made with a purple 3D background") == ["footage"]
    assert _c(prompt="How rain is made with an animated background", skills=("explainer-education",)) == ["footage"]
    assert _c(prompt="Cómo se hace la lluvia con un fondo 3D morado") == ["footage"]


def test_a_still_background_or_none_excludes_nothing():
    assert _c(prompt="How rain is made with a still background") == _c()
    assert _c(prompt="How rain is made") == _c()


def test_the_background_words_count_only_where_the_stage_has_moving_backgrounds(monkeypatch):
    monkeypatch.delenv("BG_LOOPS", raising=False)
    assert _c(prompt="How rain is made with a purple 3D background") == _c()


def test_with_one_candidate_left_auto_makes_no_model_call():
    asked = []
    d = ad.decide("How does the water cycle work? with a warm 3D background", skill_ids=["explainer-education"], options={}, minutes=1.0, ask=lambda s, u: asked.append(u) or "{}")
    assert d.recipe == "footage" and d.candidates == ["footage"] and asked == []


def test_a_chosen_look_is_not_filtered():
    d = ad.decide("How does the water cycle work?", skill_ids=["explainer-education"], options={"look": "whiteboard", "theme": "sunrise"}, minutes=1.0)
    assert d.recipe == "whiteboard"                     # the person chose Whiteboard: taken as it is (clients hide Colors then and do not send it)


def test_a_look_that_ignores_an_option_still_accepts_it_silently():
    out = sf_launcher.validate_options({"look": "whiteboard", "theme": "sunrise"})
    assert out["look"] == "whiteboard" and out["theme"] == "sunrise"                       # accepted, no 400
    assert not any("note" in k or "dropped" in k or "ignored" in k for k in out)            # nothing stamped
    out = sf_launcher.validate_options({"look": "cartoon", "theme": "paper", "own_media_only": True})
    assert out["theme"] == "paper"
