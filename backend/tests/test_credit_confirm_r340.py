"""R340: the credits come from the first review (the brief), never from a guess before it. The brief with `credits_for` returns the FINAL credits with a price token that Create accepts (no
409 `price_changed` for the number the person was just shown), `needs_credits` before any work when the balance cannot pay, and a rejected Create starts nothing and writes no row.
moto, the real launcher, the request check stubbed, no network, USD 0."""
import json

import pytest

import quote_api
import video_brief
from common import edit_memo
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import sent, wf  # noqa: F401  (fixture: wf)
from tests.test_recording_create_r314 import A, KEEP, PROMPT, REC, create, quote, rec, video_row  # noqa: F401  (rec is a fixture)


@pytest.fixture(autouse=True)
def funded(rec):
    from common import wallet
    wallet.balance(A)
    wallet.give_credits(A, 1000)


def brief(rec, monkeypatch, *, spec=True, edit=KEEP, answers=None, **extra):
    monkeypatch.setenv("SAFETY_TABLE", "")
    body = {"prompt": PROMPT, "options": {}, "library_media": [REC], **extra}
    if spec:
        body["credits_for"] = {"target_minutes": "auto", "library_media": [REC]}
    if answers is not None:
        body["answers"] = answers
    ask = lambda system, user: json.dumps({"block": None, "unsupported": None, "look": None, "edit": edit, "questions": []})  # noqa: E731
    r = video_brief.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}, "body": json.dumps(body)}, None, ask=ask)
    return r["statusCode"], json.loads(r["body"])


def test_the_review_returns_the_final_credits_and_create_accepts_its_token(rec, monkeypatch):
    code, q0 = quote(rec)                                   # what a pre-review quote said: 1 credit, for a story video
    assert q0["credits"] == 1
    code, b = brief(rec, monkeypatch)                       # the review reads the recording: the route changes
    assert code == 200 and b["status"] == "ok" and b["credits"]["credits"] == 2 and b["credits"]["base_credits"] == 2 and b["credits"]["extra_scenes"] is None
    assert b["credits"]["edit_route"] == {"route": "recording"} and b["credits"]["price_token"] and b["credits"]["enough"] in (True, None)
    code, made = create(rec, price_token=b["credits"]["price_token"])
    assert code == 202, made                                # the number shown is the number charged: no price_changed
    assert int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == 2


def test_the_old_pre_review_token_still_gets_a_409_and_nothing_is_started_or_written(rec, monkeypatch):
    _, q0 = quote(rec)
    rec.read(KEEP)
    code, body = create(rec, price_token=q0["price_token"])
    assert code == 409 and body["code"] == "price_changed" and body["credits"] == 2 and rec.launcher.fake.calls == []
    assert rec.launcher._dynamodb.Table("Videos").scan()["Items"] == []        # a rejected Create never makes a row (so no "Didn't finish" item in the list)


def test_without_credits_for_the_brief_answers_exactly_as_before(rec, monkeypatch):
    code, b = brief(rec, monkeypatch, spec=False)
    assert code == 200 and b["status"] == "ok" and "credits" not in b


def test_a_round_two_with_only_option_taps_also_carries_the_credits(rec, monkeypatch):
    edit_memo.put(A, PROMPT, KEEP)                          # round one read the request
    code, b = brief(rec, monkeypatch, answers=[{"id": "tone", "option": "calm"}], edit=None)
    assert code == 200 and b["status"] == "ok" and b["credits"]["credits"] == 2


def test_not_enough_credits_is_its_own_answer_before_any_work(rec, monkeypatch):
    monkeypatch.setattr(quote_api, "_balance", lambda user, event, gate: (1, False))
    code, b = brief(rec, monkeypatch)
    assert code == 200 and b["status"] == "needs_credits" and b["needed"] == 2 and b["balance"] == 1 and "2 credits" in b["message"] and "you have 1" in b["message"]
    assert b["credits"]["enough"] is False
    assert rec.launcher.fake.calls == []


def test_an_unlimited_account_is_never_stopped(rec, monkeypatch):
    monkeypatch.setattr(quote_api, "_balance", lambda user, event, gate: (0, True))
    code, b = brief(rec, monkeypatch)
    assert b["status"] == "ok" and b["credits"]["unlimited"] is True


def test_the_extra_scenes_line_is_shown_apart_from_the_base(rec, monkeypatch):
    real = quote_api.edit_route

    def with_extra(*a, **k):
        r = real(*a, **k)
        return {**r, "director": {"supplement": 2}} if r and r["route"] == "recording" else r
    monkeypatch.setattr(quote_api, "edit_route", with_extra)
    code, b = brief(rec, monkeypatch)
    c = b["credits"]
    assert c["extra_scenes"]["credits"] == 2 and c["base_credits"] == c["credits"] - 2 * 1 and c["extra_scenes"]["refund_if_none"] is True
    code, made = create(rec, price_token=c["price_token"])
    assert code == 202, made


def test_a_price_that_cannot_be_worked_out_never_blocks_the_review(rec, monkeypatch):
    monkeypatch.setattr(quote_api, "handler", lambda *a, **k: 1 / 0)
    code, b = brief(rec, monkeypatch)
    assert code == 200 and b["status"] == "ok" and "credits" not in b
