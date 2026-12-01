"""R337b: the person sees a plain note and a description for a split video, in English and Spanish, listing only what was really delivered. Deterministic, USD 0."""
import copy
import json

import pytest

from common import edit_intent, edit_note, making
from engine import recording_plan as rp
from engine.handlers import plan_handler
from tests.test_recording_split_r337 import plan_of, rec


def test_the_line_lists_only_what_is_in_the_video():
    full = edit_note.split_line(5, "left", True, True, True, "", "en")
    assert full.startswith("5 hand-drawn sketchboards on the right explain what you say") and "recording plays on the left" in full and "headline" in full and "Subtitles" in full and "zoom" in full
    plain = edit_note.split_line(5, "right", True, False, False, "", "en")
    assert "on the left explain" in plain and "plays on the right" in plain and "Subtitles" not in plain and "zoom" not in plain
    es = edit_note.split_line(3, "left", True, True, False, "not_translated", "es")
    assert es.startswith("3 pizarras") and "izquierdo" in es and "derecho" in es and "subtítulos" in es.lower() and "zoom" not in es
    assert edit_note.split_line(0, "left", True, True, True, "", "en") == ""                    # no board made: nothing of the layout to say


def test_the_plan_gets_a_note_and_a_description_from_what_it_holds():
    p, _ = plan_of(model=True)
    row = plan_handler._split_note(p, "en")
    n = len(p["layers"]["split"]["boards"])
    assert p["note"] == p["description"] and f"{n} hand-drawn" in p["note"] and "Subtitles" in p["note"] and "zoom" not in p["note"]
    assert row["split_boards"] == n and row["split_side"] == "left" and row["rec_note"] == "split_done" and row["split_captions"] is True and row["split_motion"] is False
    q, _ = rp.build_many([rec()], captions=None, layout="split_right", motion=True)
    r2 = plan_handler._split_note(q, "es")
    assert "derecho" in q["note"] and "Subtítulos" not in q["note"] and "zoom" in q["note"] and r2["split_captions"] is False and r2["split_motion"] is True
    plain, _ = rp.build_many([rec()], captions="source")
    assert plan_handler._split_note(plain, "en") == {} and not plain.get("note")                  # no split, no line
    nobody, _ = rp.build_many([rec(5.0)], captions="source", layout="split_left")
    assert plan_handler._split_note(nobody, "en") == {}                                           # a layout that could not be made says only its own unavailable note
    d = plan_handler._split_note(copy.deepcopy(p), "en", directed=True)
    assert "rec_note" not in d                                                                    # the director's own row key is kept when it also made the video


@pytest.mark.parametrize("loc,word", [("en", "sketchboards"), ("es", "pizarras")])
def test_the_finished_video_shows_the_line_in_the_persons_language(loc, word):
    item = {"status": "COMPLETE", "rec_note": "split_done", "split_boards": 5, "split_side": "left", "split_headline": True, "split_captions": True, "split_motion": False, "split_note": ""}
    v = making.note_view(item, loc)
    assert word in v["note"] and v["left_out_line"] == v["note"] and v["left_out"] == {"count": 1}
    kept = making.note_view({**item, "rec_note": "not_translated", "split_note": "not_translated"}, "en")
    assert "sketchboards" in kept["note"] and edit_intent.note_text("not_translated", "en") in kept["note"]     # another note of the plan is added after, not lost
    assert making.note_view({**item, "status": "FAILED"}, "en") == {}
