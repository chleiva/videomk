"""R247: the golden example digests of the contract (tests/fixtures/digest/): a 12-second phone clip (the light digest), a 16-minute trip video with almost no speech, a 2-hour talk. They are built by the real planner functions
(tests/digest_fixture_maker.py) with canned descriptions in place of the model, so this test fails when the algorithm changes (regenerate with `python -m tests.digest_fixture_maker` and read the diff). They also pin the token
budgets the contract promises."""
import json
import os

import pytest

from lv import digest as D
from tests import digest_fixture_maker as M

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "digest")


def load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


@pytest.mark.parametrize("name", ["phone_clip_12s.json", "trip_16min_silent.json", "talk_2h.json"])
def test_the_golden_files_are_what_the_code_builds_today_and_are_valid(name):
    built = M.build_all()[name]
    assert load(name) == json.loads(json.dumps(built, ensure_ascii=False)), "the digest algorithm changed: run `python -m tests.digest_fixture_maker` and review the diff"
    assert D.validate(built) == []


def test_the_phone_clip_is_one_light_moment_of_a_few_dozen_tokens():
    d = load("phone_clip_12s.json")
    assert d["header"]["kind"] == "light" and len(d["moments"]) == 1 and d["header"]["tokens"] < 100
    m = d["moments"][0]
    assert (m["start_s"], m["end_s"]) == (0.0, 12.4) and m["what_is_seen"] and m["what_is_said"] == "Make a wish!" and d["cost"]["c_digest_usd"] < 0.01


def test_the_trip_video_with_almost_no_speech_is_understood_from_what_is_seen_alone():
    d = load("trip_16min_silent.json")
    h = d["header"]
    assert h["duration_s"] == 960.4 and h["speech_s"] < 15 and len(d["moments"]) == D.moments_cap(960.4) == 12 and 250 <= h["tokens"] <= 600
    assert all(m["what_is_seen"] for m in d["moments"]) and sum(1 for m in d["moments"] if m["has_speech"]) <= 1
    assert all(D.MIN_MOMENT_S <= m["end_s"] - m["start_s"] <= D.MAX_MOMENT_S for m in d["moments"])
    assert d["moments"][-1]["start_s"] > 800 and d["moments"][0]["start_s"] < 200                                  # the whole video is represented
    assert d["cost"]["transcribe_usd"] == 0.0 and d["cost"]["c_digest_usd"] < 0.06


def test_the_two_hour_talk_is_about_seventeen_hundred_tokens_against_forty_thousand_of_transcript():
    d = load("talk_2h.json")
    h = d["header"]
    assert len(d["moments"]) == 29 and 1200 <= h["tokens"] <= 1900 and h["speech_s"] > 5000
    assert h["tokens"] < 0.05 * 40_000                                                                              # the design's comparison: the raw transcript of 2 hours is about 40,000 tokens
    starts = [m["start_s"] for m in d["moments"]]
    assert starts == sorted(starts) and starts[-1] > 6500 and all(b - a > 100 for a, b in zip(starts, starts[1:]))   # time order, spread over the whole talk (a moment every 4 minutes or so)
    assert d["cost"]["c_digest_usd"] < 1.0 and d["cost"]["transcribe_usd"] > 0.7


def test_a_view_of_the_talk_cut_to_the_planners_budget():
    d = load("talk_2h.json")
    v = D.view(d, max_tokens=500)
    assert v["header"]["tokens"] <= 500 and 5 <= len(v["moments"]) < 29 and v["header"]["moments_stored"] == 29
    assert D.view(d, max_moments=10)["header"]["moments"] == 10
