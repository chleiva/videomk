"""R498: the delivery record of a script-mode video says only what really happened (docs/SCRIPT_MODE.md "Delivery record").

QA video D (deploy round 3, 4 Dec 2026) used the creator's 90 words exactly, yet its record said "The script was shortened to fit the length you asked for." and "Some
specific claims could not be confirmed and are stated more generally." Root cause: the beat-sheet length check measured the fixed text ("Cut about 25 words") and the
flag-only fact check left "grounding: 0 beat(s) had the unverified sentence dropped by code, ..."; common/delivery.py read both untyped sentences by their words.
Now the length check does not run on a fixed text, both stages type their notes where they are made, and the delivery table no longer matches those words.

Deterministic: no model, no network, USD 0.00. The planner's answers are the recorded shapes of tests/fixtures/v3 (the `Fake` of tests/test_v3_director.py, the same replay as
the script-mode tests of slice 7); video D's plan, logged warnings and stored record are tests/fixtures/script_mode/video_d_r498.json.
"""
import copy
import json
import os

import pytest

from common import creative_brief as cb
from common import delivery, script_mode as sm, understood as un
from engine import plan as plan_mod
from tests.test_v3_director import Fake, env, fixture, restore_research, run   # noqa: F401  (autouse fixtures of the director's tests)

HERE = os.path.dirname(__file__)
VIDEO_D = json.load(open(os.path.join(HERE, "fixtures", "script_mode", "video_d_r498.json"), encoding="utf-8"))
AS_WRITTEN = "Your text was used as written: every word, in your order."


def _flag_two(rec):   # the fact check (flag only in script mode) finds two specifics it cannot confirm, as in video D
    return {"beats": [{"beat": 2, "verdicts": ["unsupported"] * 6}, {"beat": 3, "verdicts": ["unsupported"] * 6}]}


def _script_run(monkeypatch, name="en_3min", minutes=None, flag=True):
    monkeypatch.setenv("QUALITY_FIXES", "1")
    fx = fixture(name)
    fixed = [b["narration"] for b in fx["s1"][0]["beats"]]   # the creator's text, one fixed beat per line (the replay of tests/test_script_mode_s7.py)
    if minutes is None:   # the length script mode prices and plans: the text's own (common/script_mode.seconds), as the launcher sets it
        minutes = sm.minutes_of(sm.seconds(" ".join(fixed), beats=fixed))
    fake = Fake(fx, **({"grounding": _flag_two} if flag else {}))
    fx = {**fx, "request": {**fx["request"], "minutes": minutes, "options": {"fixed_beats": fixed}}}
    res, fake = run(fx, fake)
    return res, fixed, minutes


def _record(res, event=None):
    plan = res["plan"]
    return delivery.build(event=event or {"script_mode": {"mode": "creator_text", "source": "words"}}, plan=plan, warnings=res["warnings"], info=res["research"])


@pytest.mark.parametrize("name", ["en_3min", "tiktok_30s", "es_3min"])
def test_a_script_mode_replay_has_one_script_entry_and_is_made_as_asked(monkeypatch, name):
    res, fixed, minutes = _script_run(monkeypatch, name)
    plan = res["plan"]
    assert [b["narration"] for b in plan["beats"] if not b.get("silent")] == fixed and plan["script_mode"]["verified"] is True
    rec = _record(res)
    script = [e for e in rec if e["field"] == "script_mode"]
    assert len(script) == 1 and script[0]["status"] == "applied" and delivery.line(script[0], "en") == AS_WRITTEN
    assert not [e for e in rec if e["field"] in ("length_s", "facts", "script")], rec   # nothing shortened, lengthened or rewritten: no line says so
    assert un.state(rec) == "as_asked", rec
    assert not any(str(w).startswith("length: the narration totals") for w in res["warnings"])   # the check never ran on the fixed words


def test_the_length_check_would_have_cut_the_text_but_does_not_run_on_it(monkeypatch):
    """The case of video D: the fixed text measures longer than the word count of its length (the speech estimate and the word rate differ), so the old check wrote
    'Cut about N words'. It does not run in script mode now; outside script mode it still runs, typed as information."""
    res, fixed, minutes = _script_run(monkeypatch, "en_3min", minutes=1.0)
    plan = res["plan"]
    assert plan_mod.long_problem(plan, 1.0, 0, "en")   # the old path WOULD fire on this text
    assert not any(isinstance(w, delivery.Note) and w.code.startswith("length") for w in res["warnings"])
    rec = _record(res)
    assert [e["field"] for e in rec if e["field"] == "script_mode"] == ["script_mode"] and not [e for e in rec if e["field"] in ("length_s", "facts")]
    # a REAL change still shows: 18 fixed beats in one minute exceed the image budget, and that scene really became a text card
    assert any(e.get("code") == "scene_over_image_budget" for e in rec) and un.state(rec) == "adapted"


def test_the_fact_check_that_keeps_specifics_writes_an_information_note_not_stated_more_generally(monkeypatch):
    res, _, _ = _script_run(monkeypatch, "en_3min")
    kept = [w for w in res["warnings"] if str(w).startswith("grounding: ")]
    assert kept and all(isinstance(w, delivery.Note) and w.code == "facts_kept_unverified" for w in kept)
    assert delivery.CODES["facts_kept_unverified"][1] is None   # information: never an entry
    rec = _record(res)
    (u,) = [e for e in rec if e["field"] == "facts.unverified"]
    assert u["status"] == "not_checked" and "stay in the narration" in delivery.line(u, "en")


# ---------------------------------------------------------------------------------------------- video D, as it ran on QA
def _video_d_record(warnings):
    d = VIDEO_D
    plan = copy.deepcopy(d["plan"])
    cbrief = plan["creative_brief"]
    return delivery.build(event=d["event"], plan=plan, warnings=warnings, info={"grounding": d["grounding"]}, brief_entries=cb.delivery_entries(cbrief, plan))


def test_video_d_stored_the_two_false_lines_the_old_code_made():
    stored = VIDEO_D["stored_delivery"]
    assert {e.get("code") for e in stored} >= {"length_cut", "facts_rewritten"} and un.state(stored) == "adapted"
    assert VIDEO_D["plan"]["script_mode"]["verified"] is True and VIDEO_D["plan"]["script_mode"]["restored_beats"] == 0


def test_video_d_with_the_notes_the_fixed_code_makes_is_made_as_asked():
    g = VIDEO_D["grounding"]
    # what engine/v3 now emits for video D: no length note (script mode), the fact check's line typed as information (nothing was dropped or rewritten)
    notes = [delivery.note("facts_kept_unverified", VIDEO_D["logged_warnings"][1], n=g["kept_unverified"])]
    rec = _video_d_record(notes)
    assert [(e["field"], e["status"]) for e in rec] == [("script_mode", "applied"), ("language", "applied"), ("facts.unverified", "not_checked")]
    assert [delivery.line(e, "en") for e in rec] == [AS_WRITTEN, "The video is narrated in English.", "Some specific claims could not be confirmed and stay in the narration."]
    assert un.state(rec) == "as_asked"
    # the stored record minus the two false entries: nothing else in it was false
    assert rec == [e for e in VIDEO_D["stored_delivery"] if e.get("code") not in ("length_cut", "facts_rewritten")]


def test_video_d_logged_sentences_untyped_make_no_entry_any_more():
    assert [delivery.classify(w)["code"] for w in VIDEO_D["logged_warnings"]] == ["other", "other"]
    assert un.state(_video_d_record(VIDEO_D["logged_warnings"])) == "as_asked"


# ---------------------------------------------------------------------------------------------- outside script mode: real changes keep their lines
def test_a_real_cut_outside_script_mode_still_says_shortened_once(monkeypatch):
    monkeypatch.setenv("QUALITY_FIXES", "1")
    fx = fixture("en_3min")
    fx = {**fx, "request": {**fx["request"], "minutes": 2.0}}   # 406 words written for 2 minutes
    res, _ = run(fx, Fake(fx))
    codes = [getattr(w, "code", None) for w in res["warnings"]]
    assert "length_check_long" in codes and "length_cut" in codes   # the writer's text measured long (information), then the length step really cut it
    (e,) = [x for x in _record(res, event={}) if x["field"] == "length_s"]
    assert e["code"] == "length_cut" and "n" not in e and delivery.line(e, "en") == "The script was shortened to fit the length you asked for."


def test_a_flag_outside_script_mode_says_stated_more_generally_with_its_own_count(monkeypatch):
    monkeypatch.setenv("QUALITY_FIXES", "1")
    fx = fixture("en_3min")
    res, _ = run(fx, Fake(fx, grounding=_flag_two))   # flagged; the rewrite answers nothing usable, so the specific is kept (nothing dropped)
    g = res["research"]["grounding"]
    assert g["flagged"] >= 1 and g["softened"] == 0 and g["kept_unverified"] >= 1
    assert [w.code for w in res["warnings"] if str(w).startswith("grounding: ")] == ["facts_rewritten", "facts_kept_unverified"]
    facts = [e for e in _record(res, event={}) if e["field"] == "facts"]
    assert len(facts) == 1 and facts[0]["code"] == "facts_rewritten"
    assert facts[0].get("n") == (g["flagged"] if g["flagged"] > 1 else None)   # the flagged count; the kept-specifics line no longer adds one
