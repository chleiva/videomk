"""AI flow slice 7, script mode: the price before Create and the charge at Create (docs/SCRIPT_MODE.md section 4; R358). The length follows the text and the price follows the length,
by the SAME function the quote, the review and Create share; the text binds the price token; a text longer than the longest video is never cut (an issue in the quote, a 400 at
Create, nothing charged). moto, fixtures, no model, no network, USD 0."""
import json
import uuid

import pytest

import video_brief
from common import deletion, plans, script_mode as sm, wallet
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_library import A
from tests.test_quote_api import funded, quote, row
from tests.test_script_mode_s7 import STORY


@pytest.fixture(autouse=True)
def key_and_config(monkeypatch):
    deletion.set_key(b"k" * 32)
    monkeypatch.setenv("DUPLICATE_WINDOW_S", "0")
    plans.set_config({"script_mode_on": True})
    yield
    plans.set_config(None)
    deletion.set_key(None)


LONG = " ".join([STORY] * 5)   # about 430 words: about 2 min 45 s of speech
DECLARED = "Read this exactly: " + LONG


def create(launcher, **body):  # noqa: F811
    r = launcher.handler(_event(user=A, body={"client_request_id": uuid.uuid4().hex, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def started(launcher):  # noqa: F811
    return json.loads(launcher.fake.calls[-1]["input"])


def test_the_quote_of_a_declared_text_is_the_price_of_the_text_s_own_length(launcher):  # noqa: F811
    funded(A, 500)
    d = sm.decide(DECLARED, on=True)
    st, q = quote(launcher, prompt=DECLARED, target_minutes=1)
    assert st == 200
    assert q["minutes"] == d.minutes and 2 < d.minutes < 4                                  # the form said 1 minute: the text decides
    assert q["credits"] == wallet.credits_for_minutes(d.minutes, None)                   # the per-minute price of that length (started minutes): no new price
    assert q["script_mode"] == {"mode": "creator_text", "source": "words", "text_from": "prompt", "evidence": "Read this exactly", "words": d.words,
                                "seconds": int(round(d.seconds)), "minutes": d.minutes, "too_long": False, "max_minutes": 12.0}
    assert q["allowed"] is True


def test_create_charges_exactly_the_quote_and_hands_the_plan_step_the_fingerprint_not_the_words(launcher):  # noqa: F811
    funded(A, 500)
    q = quote(launcher, prompt=DECLARED, target_minutes=1)[1]
    before = wallet.balance(A)["balance"]
    st, made = create(launcher, prompt=DECLARED, target_minutes=1, price_token=q["price_token"])
    assert st == 202, made
    assert before - wallet.balance(A)["balance"] == q["credits"] == int(row(launcher, made["video_id"])["credits_charged"])
    inp = started(launcher)
    d = sm.decide(DECLARED, on=True)
    assert inp["target_minutes"] == d.minutes and inp["script_mode"] == d.option() and "prompt" not in inp and STORY[:30] not in json.dumps(inp)


def test_a_text_changed_after_the_quote_is_reviewed_again(launcher):  # noqa: F811
    funded(A, 500)
    q = quote(launcher, prompt=DECLARED, target_minutes=1)[1]
    longer = DECLARED + " " + " ".join([STORY] * 4)
    before = wallet.balance(A)["balance"]
    st, body = create(launcher, prompt=longer, target_minutes=1, price_token=q["price_token"])
    assert st == 409 and body["code"] == "price_changed" and wallet.balance(A)["balance"] == before and launcher.fake.calls == []


def test_a_text_that_only_looks_like_a_script_is_priced_as_asked_until_the_answer(launcher):  # noqa: F811
    funded(A, 500)
    st, q = quote(launcher, prompt=LONG, target_minutes=1)
    assert q["minutes"] == 1 and q["script_mode"]["mode"] == "ask"                       # the question is asked; the price is today's until it is answered
    st, q2 = quote(launcher, prompt=LONG, target_minutes=1, script_mode="as_written")
    assert q2["minutes"] == sm.decide(LONG, form="as_written", on=True).minutes and q2["script_mode"]["source"] == "form" and q2["credits"] > q["credits"]
    st, q3 = quote(launcher, prompt=LONG, target_minutes=1, script_mode="about")
    assert q3["minutes"] == 1 and q3["script_mode"] == {"mode": "ours", "source": "form", "reason": "form_about"}
    st, made = create(launcher, prompt=LONG, target_minutes=1, script_mode="as_written", price_token=q2["price_token"])
    assert st == 202 and started(launcher)["script_mode"]["source"] == "form"


def test_a_text_longer_than_the_longest_video_is_never_cut(launcher):  # noqa: F811
    plans.set_config({"script_mode_on": True, "prompt_max_chars": 20000})   # (a typed request stops at 10,000 characters, about 11 minutes; a document can be longer)
    funded(A, 5000)
    huge = "Read this exactly: " + " ".join([STORY] * 25)
    st, q = quote(launcher, prompt=huge, target_minutes=3)
    assert st == 200 and q["allowed"] is False and q["issues"][0]["code"] == "script_too_long" and q["script_mode"]["too_long"] is True
    before = wallet.balance(A)["balance"]
    st, body = create(launcher, prompt=huge, target_minutes=3)
    assert st == 400 and body["code"] == "script_too_long" and wallet.balance(A)["balance"] == before and launcher.fake.calls == []


def test_the_knob_off_changes_nothing(launcher):  # noqa: F811
    plans.set_config(None)
    funded(A, 500)
    st, q = quote(launcher, prompt=DECLARED, target_minutes=1)
    assert q["minutes"] == 1 and "script_mode" not in q
    st, made = create(launcher, prompt=DECLARED, target_minutes=1, price_token=q["price_token"])
    assert st == 202 and "script_mode" not in started(launcher) and started(launcher)["target_minutes"] == 1


def test_the_review_shows_the_line_and_the_price_of_the_same_decision(launcher, monkeypatch):  # noqa: F811
    funded(A, 500)
    from common import intake
    monkeypatch.setattr(intake, "check", lambda *a, **k: intake.Check(source="model"))
    ev = {"pathParameters": {"user_id": A}, "headers": {"X-Locale": "es"}, "requestContext": {"authorizer": {"claims": {"sub": A}}},
          "body": json.dumps({"prompt": LONG, "credits_for": {"target_minutes": 1}})}
    out = json.loads(video_brief.handler(ev, None)["body"])
    assert out["status"] == "ok" and out["credits"]["script_mode"]["mode"] == "ask"
    (line,) = out["understood"]
    assert (line["kind"], line["line"], [a["label"] for a in line["answers"]]) == ("ask", "¿Usar tu texto tal como está?", ["Tal como está", "Hacer un video sobre él"])
    ev["body"] = json.dumps({"prompt": LONG, "options": {"script_mode": "as_written"}, "credits_for": {"target_minutes": 1, "script_mode": "as_written"}})
    out2 = json.loads(video_brief.handler(ev, None)["body"])
    (line,) = out2["understood"]
    assert line["kind"] == "applied" and line["line"].startswith("Tu texto, tal como está (") and out2["credits"]["credits"] > out["credits"]["credits"]
    assert out2["credits"]["minutes"] == sm.decide(LONG, form="as_written", on=True).minutes
