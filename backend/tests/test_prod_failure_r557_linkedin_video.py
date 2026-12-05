"""R557 (PRODUCTION failure, 5 Dec 2026, video 4968eb52): a LinkedIn explainer whose request says "Aim for 40-45 seconds across four beats" (with the narration written out,
about 80 words) was planned for 3 minutes: Auto length found no length in the words, fell to the default, and the planner asked the writer for 372 words. The writer wrote what the
request described (81 words), two repair rounds stretched it to 185, and the length ladder failed the video (`script_failed_length`, refunded). USD 0: no model call."""
import copy

from common import auto_length
import video_retry

PROMPT = ("Create a direct, thought-provoking LinkedIn explainer for software engineers and engineering leaders about what changes when AI agents write the code. "
          "Aim for 40–45 seconds across four beats. 1. Open with the title “TESTS PASSED. WOULD YOU SHIP IT?” 2. Show two lines of text: “AI adds a payment retry” and “The tests pass.” "
          "3. Show a simple three-step diagram. 4. End with the takeaway. Caption the full narration.")
ROW = {"video_id": "4968eb52-2e4e-56a7-9b91-57529eaad329", "prompt": PROMPT, "auto_length": True, "auto_reason": "no_media", "status": "FAILED", "failure_code": "V3Failure",
       "plan_failed_code": "script_failed_length", "plan_failed_stage": "s1r"}


def test_the_recorded_request_asks_45_seconds():
    assert auto_length.asked_seconds(PROMPT) == 45.0


def test_ranges_and_aim_cues():
    f = auto_length.asked_seconds
    assert f("Aim for 40-45 seconds") == 45.0
    assert f("Aim for 40 to 45 seconds") == 45.0
    assert f("a 1-2 minute video") == 120.0
    assert f("make it 90 seconds") == 90.0
    assert f("Aim for 2 minutes") == 120.0


def test_sources_and_years_are_still_not_asks():
    f = auto_length.asked_seconds
    assert f("summarize this 10 minute talk") is None
    assert f("from 5 to 10 minutes of footage") is None
    assert f("in 2025 30 seconds") is None
    assert f("two lines of text and a diagram") is None


def test_continue_replans_a_default_length_with_the_asked_one():
    opts = {"target_minutes": 3.0, "aspect": "4:5"}
    out = video_retry.reconcile_auto_length(ROW, copy.deepcopy(opts))
    assert out["target_minutes"] == 0.75 and out["aspect"] == "4:5"


def test_continue_never_touches_a_fixed_or_media_length():
    opts = {"target_minutes": 3.0}
    assert video_retry.reconcile_auto_length({**ROW, "auto_length": False}, opts) is opts
    assert video_retry.reconcile_auto_length({**ROW, "auto_reason": "media"}, opts) is opts
    assert video_retry.reconcile_auto_length({**ROW, "prompt": "A video about cats"}, opts) is opts
