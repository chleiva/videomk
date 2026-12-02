"""R402: templates follow-ups: quote/Create parity for touched fields, keywords in both languages, the slot check always runs when a template is present. USD 0."""
import json

import pytest

import quote_api  # noqa: F401
from common import plans, templates
from tests.test_templates_r393 import (A, ON, PROMPT, REC, _clean, ev_create, ev_quote, req, rec, launcher, venv, world, plans_on, sent, video_row, wf, OTHER)  # noqa: F401

ALL = {"templates_enabled": True, "templates_gated_on": ["quick_tips", "promo"]}


@pytest.fixture
def keys(monkeypatch):
    seen = []
    real = templates.expand

    def spy(body, **kw):
        out = real(body, **kw)
        if out[1]:
            seen.append((out[1]["key"], dict(out[1]["hard"]), sorted(out[1]["dropped"] if isinstance(out[1]["dropped"], (list, tuple)) else out[1]["dropped"])))
        return out
    monkeypatch.setattr(templates, "expand", spy)
    return seen


CASES = [
    ("lightboard", [], {}, {"library_media": [REC]}),
    ("lightboard", ["cutout"], {"cutout": "key"}, {"library_media": [REC]}),
    ("lightboard", ["aspect", "captions"], {"aspect": "9:16", "captions": False}, {"library_media": [REC]}),
    ("lightboard", ["look", "sketch_style", "layout"], {"look": "auto", "sketch_style": "paper", "layout": "auto"}, {"library_media": [REC]}),
    ("lightboard", ["captions"], {}, {"library_media": [REC]}),                                         # touched, no value sent: the plain default, same on both paths
    ("explainer", ["length", "music", "aspect"], {"target_minutes": 2, "music": "off", "aspect": "1:1"}, {}),
    ("explainer", ["sketch_style"], {"sketch_style": "neon"}, {}),
    ("quick_tips", ["length", "captions"], {"target_minutes": 1, "captions": False}, {}),
    ("promo", ["aspect"], {"aspect": "16:9"}, {}),
]


@pytest.mark.parametrize("tid,touched,fields,media", CASES)
def test_quote_and_create_expand_identically_and_the_token_is_accepted(rec, keys, tid, touched, fields, media):
    plans.set_config(ALL)
    rec.read(None)
    body = {"prompt": PROMPT, **req(tid, touched=touched, **fields), **media}
    code, q = ev_quote(rec, body)
    assert code == 200, q
    code, made = ev_create(rec, {**body, "price_token": q["price_token"]})
    assert code == 202, made                                                   # no price_changed loop
    assert len(keys) == 2 and keys[0] == keys[1], keys                         # same template.key (id, version, touched, expanded hash), same hard values, same drops
    assert made["template"]["touched"] == q["template"]["touched"] == sorted(touched)
    assert int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == q["credits"]


def test_untouched_value_and_bad_values_are_the_same_400_on_quote_and_create(rec):
    plans.set_config(ALL)
    rec.read(None)
    for body in ({"prompt": PROMPT, **req(aspect="1:1"), "library_media": [REC]},                                   # sent but not touched
                 {"prompt": PROMPT, **req(touched=["aspect"], aspect="7:3"), "library_media": [REC]},              # touched, invalid value (same validator)
                 {"prompt": PROMPT, **req(touched=["cutout"], cutout="nonsense"), "library_media": [REC]},
                 {"prompt": PROMPT, **req(touched=["nope"]), "library_media": [REC]}):
        cq, q = ev_quote(rec, body)
        cc, c = ev_create(rec, body)
        assert cq == cc == 400, (q, c)
        assert q.get("code") == c.get("code") and "price_token" not in q
    assert q["code"] == "template_touched_invalid"
    cq, q = ev_quote(rec, {"prompt": PROMPT, **req(aspect="1:1"), "library_media": [REC]})
    assert q["code"] == "template_untouched_value" and q["fields"] == "aspect"


# ------------------------------------------------------------------------------------------ keywords in both languages
def test_capabilities_keep_the_locale_list_and_add_both_languages():
    plans.set_config(ALL)
    for loc in ("en", "es"):
        items = templates.capabilities(loc)["items"]
        assert items
        for it in items:
            t = templates.find(it["id"])
            assert it["keywords"] == t["keywords"][loc] and isinstance(it["keywords"], list)    # old clients keep working
            assert it["keywords_all"] == {"en": t["keywords"]["en"], "es": t["keywords"]["es"]}
            assert it["keywords_all"]["en"] and it["keywords_all"]["es"]


def test_python_scoring_uses_both_languages_whatever_the_locale():
    from common import template_suggest
    cat = templates.catalog()
    assert template_suggest.lexical_scores("pizarra explicar como funciona", cat)["explainer"] > 0
    assert template_suggest.lexical_scores("whiteboard explain how it works", cat)["explainer"] > 0


# ------------------------------------------------------------------------------------------ slot check in the request check, always
def brief_call(body, ask=None):
    import video_brief
    ev = {"resource": "/users/{user_id}/videos/brief", "httpMethod": "POST", "pathParameters": {"user_id": A}, "headers": {}, "body": json.dumps(body), "requestContext": {"authorizer": {"claims": {"sub": A}}}}
    called = []

    def _ask(system, user, **kw):
        called.append(1)
        return json.dumps({"block": None, "unsupported": None, "questions": [], "look": None, "edit": None})
    r = video_brief.handler(ev, None, ask=ask or _ask)
    return r["statusCode"], json.loads(r["body"]), called


@pytest.mark.parametrize("tid,extra,code", [
    ("slides", {}, "template_slot_missing"),                                                                  # deck template, no deck, no credits_for
    ("lightboard", {}, "template_slot_missing"),                                                              # no video
    ("family_trip", {"credits_for": {"media": ["a"] * 3}}, "template_slot_missing"),                          # 3 photos, needs 8
    ("family_trip", {"credits_for": {"media": ["a"] * 501}}, "template_slot_too_many"),
    ("slides", {"credits_for": {"deck": {"x": 1}, "media": ["a"]}}, "template_slot_kind"),
])
def test_brief_checks_slots_with_or_without_credits_for_before_any_model_call(launcher, tid, extra, code):   # noqa: F811
    plans.set_config(ALL)
    body = {"prompt": PROMPT, "options": {}, "template": {"id": tid, "version": 1, "touched": []}, "media_count": 0, **extra}
    status, got, called = brief_call(body)
    assert status == 400 and got["code"] == code and not called, got
    assert got["message"]


def test_brief_passes_when_the_slots_are_met(launcher):   # noqa: F811
    plans.set_config(ALL)
    body = {"prompt": PROMPT, "options": {}, "template": {"id": "lightboard", "version": 1, "touched": []}, "media_count": 0, "credits_for": {"library_media": ["ab" * 8]}}
    status, got, called = brief_call(body)
    assert status == 200 and got["template"]["id"] == "lightboard" and called
    body = {"prompt": PROMPT, "options": {}, "template": {"id": "explainer", "version": 1, "touched": []}, "media_count": 0}   # text-only: nothing to check
    status, got, called = brief_call(body)
    assert status == 200
