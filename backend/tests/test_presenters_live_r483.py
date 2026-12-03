"""R483 (docs/PRESENTERS_LIVE_R483.md): the five human presenters (R436) can be PICKED where the knob `presenter_humans_on` is on: capabilities lists them in the cast the three apps draw
(`looks.presenter.cast` and `looks.cast.members`), with a name, a role, a topic and a face picture each. With the knob off the answer is what it was, byte for byte. Nothing casts them by
itself (R319: a cartoon cast only when the person picks the style or asks). Deterministic, no model, no network, USD 0."""
import base64
import hashlib
import io
import json
import os

import pytest
from PIL import Image

import capabilities_api
from common import i18n, look_choice as lc, plans, presenter_humans as PH
from engine import presenter_policy as pp

IDS = list(PH.IDS)
COMMON = os.path.dirname(os.path.abspath(i18n.__file__))


def _cast(monkeypatch, loc="en", humans=()):
    monkeypatch.setenv("PRESENTERS", "1")
    p = capabilities_api.presenter(loc, True, humans)
    return p, lc.capabilities(loc, p["cast"])["cast"]


def test_knob_off_the_answer_is_what_it_was(monkeypatch):
    before, picker = _cast(monkeypatch)
    assert [c["id"] for c in before["cast"]] == list(pp.ORDER) and [m["id"] for m in picker["members"]] == list(pp.ORDER)
    assert capabilities_api.presenter("en", True) == before == capabilities_api.presenter("en", True, []) == capabilities_api.presenter("en", True, PH.visible_ids({PH.KNOB: False}))
    assert not set(IDS) & set(pp.ORDER) and not set(IDS) & set(pp.OPTIONS) and not set(IDS) & set(lc.CAST_IDS)   # still never cast by topic, by `auto` or by words


def test_the_ten_face_pictures_of_the_first_cast_are_untouched():
    with open(os.path.join(COMMON, "presenter_thumbs.json"), "rb") as fh:
        raw = fh.read()
    assert hashlib.sha256(raw).hexdigest() == "6b201e3ec8f990e7f8017dfd69e52e563dd1df9f4b0fde257e6c8aa94f8383f4" and list(json.loads(raw)) == list(pp.ORDER)


@pytest.mark.parametrize("loc", ["en", "es"])
def test_knob_on_the_five_are_listed_after_the_first_cast_with_a_face_a_role_and_a_topic(monkeypatch, loc):
    p, picker = _cast(monkeypatch, loc, PH.visible_ids({PH.KNOB: True}))
    assert [c["id"] for c in p["cast"]] == list(pp.ORDER) + IDS
    members = picker["members"]
    assert [m["id"] for m in members] == list(pp.ORDER) + IDS
    first, _ = _cast(monkeypatch, loc)
    assert p["cast"][: len(pp.ORDER)] == first["cast"]   # the ten are the same entries
    lang = "es" if loc == "es" else "en"
    for m in members[len(pp.ORDER):]:
        h = PH.HUMANS[m["id"]]
        assert m["kind"] == "person" and m["name"] == h["name"] and m["role"] == h["role"][lang]
        assert m["topic"] == i18n.t(f"cap.cast.topic.{lc.HUMAN_TOPICS[m['id']]}", loc) and not m["topic"].startswith("cap.") and len(m["topic"]) <= 28
        raw = base64.b64decode(m["thumbnail"].split(",", 1)[1])
        im = Image.open(io.BytesIO(raw))
        assert m["thumbnail"].startswith("data:image/png;base64,") and im.size == (112, 112) and len(raw) < 6000
        assert isinstance(m["languages"], list)
    assert len({m["thumbnail"] for m in members}) == len(members) and len({m["topic"] for m in members[len(pp.ORDER):]}) == 5


def test_only_the_five_and_only_known_ids_are_ever_added(monkeypatch):
    p, picker = _cast(monkeypatch, "en", ["samuel", "nobody", "fox", "amara", None])
    assert [c["id"] for c in p["cast"]] == list(pp.ORDER) + ["amara", "samuel"]   # registry order, no duplicate of the first cast, no unknown id
    assert set(lc.HUMAN_TOPICS) == set(IDS)


def test_the_handler_follows_the_stored_knob(monkeypatch):
    monkeypatch.setenv("PRESENTERS", "1")
    ev = {"pathParameters": {"user_id": "u1"}, "headers": {"X-Locale": "en"}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}
    real = plans.config
    seen = {}
    for on in (False, True):
        monkeypatch.setattr(plans, "config", lambda *a, on=on, **k: {**real(*a, **k), PH.KNOB: on})
        r = capabilities_api.handler(ev, None)
        assert r["statusCode"] == 200
        looks = json.loads(r["body"])["looks"]
        seen[on] = [m["id"] for m in looks["cast"]["members"]]
        assert [c["id"] for c in looks["presenter"]["cast"]] == seen[on]
    assert seen[False] == list(pp.ORDER) and seen[True] == list(pp.ORDER) + IDS


def test_a_request_may_name_one_only_while_the_knob_is_on():
    for cid in IDS:
        assert lc._human_allowed(cid, PH.visible_ids({PH.KNOB: True})) and not lc._human_allowed(cid, PH.visible_ids({PH.KNOB: False}))
