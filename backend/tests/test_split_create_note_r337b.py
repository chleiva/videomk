"""R337b: the Create answer of a recording-led request carries no story-look `look` and no look note (QA 1 Dec: a "sketchboard" wish read as the whiteboard look gave "Made as a narrated explainer with animated
backgrounds: the whiteboard look is not used for news and real events" about a split layout). moto, USD 0."""
import pytest

import sf_launcher
from common import edit_memo
from tests.test_credit_confirm_r340 import brief  # noqa: F401
from tests.test_hardening import launcher  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import world  # noqa: F401
from tests.test_plans import plans_on  # noqa: F401
from tests.test_prepare_after_create import sent, wf  # noqa: F401
from tests.test_r346_brief_grants import SPLIT, _funded  # noqa: F401
from tests.test_recording_create_r314 import A, PROMPT, create, rec  # noqa: F401

NOTE = {"look": {"style": "auto", "asked": "whiteboard", "adapted": True, "presenter": None}, "note": "Made as a narrated explainer with animated backgrounds: the whiteboard look is not used for news and real events."}


def test_a_recording_led_request_gets_no_look_and_no_look_note(rec, monkeypatch):
    monkeypatch.setattr(sf_launcher, "look_note", lambda *a, **k: dict(NOTE))
    edit_memo.put(A, PROMPT, SPLIT)
    code, made = create(rec)
    assert code == 202, made
    assert "look" not in made and "note" not in made or "whiteboard" not in str(made.get("note", ""))
    assert "look" not in made


def test_a_story_request_keeps_its_look_note(rec, monkeypatch):
    monkeypatch.setattr(sf_launcher, "look_note", lambda *a, **k: dict(NOTE))
    edit_memo.put(A, PROMPT, {"music": True})                                   # a wish that does not keep the recording: today's story video
    code, made = create(rec)
    assert code == 202, made
    assert made.get("look", {}).get("asked") == "whiteboard" and "whiteboard look is not used" in made.get("note", "")
