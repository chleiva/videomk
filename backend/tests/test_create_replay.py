"""R205 (durable upload): a Create that is sent again with the same `client_request_id` (the phone lost the answer, or was killed before it read it, and the
background queue retries) must never make a second video, take credits twice or start a second execution, and must say the same thing the first answer said."""
import json

from common import wallet
from tests.test_first_video import IDEA, policy   # noqa: F401  (the fixture)
from tests.test_hardening import _event, launcher   # noqa: F401  (the fixture)
from tests.test_plans import plans_on   # noqa: F401  (the fixture the policy needs)
from tests.test_plans import USER, body_of, launch


def test_a_replay_after_a_lost_answer_is_the_same_video_billed_once(launcher):
    body = {"prompt": "A short explainer about how black holes form", "client_request_id": "queued-3f9c0a7e-1"}
    first = launcher.handler(_event(body=body), None)
    again = launcher.handler(_event(body=body), None)
    third = launcher.handler(_event(body=body), None)
    assert [first["statusCode"], again["statusCode"], third["statusCode"]] == [202, 202, 202]
    assert body_of(first)["video_id"] == body_of(again)["video_id"] == body_of(third)["video_id"]
    assert len(launcher.fake.calls) == 1   # one execution
    assert wallet.balance("u1")["balance"] == 2   # one default video charged once


def test_the_same_request_id_of_another_person_is_another_video(launcher):
    body = {"prompt": "A short explainer about how black holes form", "client_request_id": "queued-3f9c0a7e-2"}
    a = body_of(launcher.handler(_event(user="u1", body=body), None))["video_id"]
    b = body_of(launcher.handler(_event(user="u2", body=body), None))["video_id"]
    assert a != b


def test_a_replay_of_a_first_video_still_says_it_is_the_first_video(policy, launcher):
    r = launch(launcher, prompt=IDEA, client_request_id="queued-first-0001")
    assert r["statusCode"] == 202 and body_of(r)["first_video"] is True
    again = launch(launcher, prompt=IDEA, client_request_id="queued-first-0001")
    assert again["statusCode"] == 202 and body_of(again)["video_id"] == body_of(r)["video_id"] and body_of(again)["first_video"] is True   # the reveal and the second-video chip are not lost
    assert len(launcher.fake.calls) == 1


def test_a_replay_of_an_ordinary_video_does_not_claim_to_be_a_first_video(launcher):
    body = {"prompt": "A short explainer about how black holes form", "client_request_id": "queued-3f9c0a7e-3"}
    launcher.handler(_event(body=body), None)
    again = json.loads(launcher.handler(_event(body=body), None)["body"])
    assert "first_video" not in again
