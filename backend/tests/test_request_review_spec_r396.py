"""R396: schema and eval-set checks of the request review design (docs/REQUEST_REVIEW_R396.md). Offline, no model, no AWS."""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "scripts"))
import request_review_eval as rr  # noqa: E402

FX = rr.load(rr.FIXTURES)["fixtures"]
REC = rr.load(rr.RECORDED)
BY = {f["id"]: f for f in FX}
GOOD = {"kind": "contradiction", "field": "aspect", "evidence": "Vertical video", "question": "You set 16:9 but asked for vertical. Which one?",
        "options": [{"label": "Keep 16:9", "sets": {"aspect": "16:9"}, "prompt_edit": {"op": "remove", "find": "Vertical video "}}, {"label": "Vertical 9:16", "sets": {"aspect": "9:16"}}],
        "default_option": 0, "severity": "high"}
P, S, A = "Vertical video about cats", {"aspect": "16:9"}, {"photos": 0, "videos": [], "deck": None}


def ok(issue):
    return rr.validate_issue(issue, P, S, A)


def bad(**change):
    i = json.loads(json.dumps(GOOD))
    i.update(change)
    return ok(i) is None


def test_prompt_is_short():
    assert len(rr.REVIEW_PROMPT.split()) < 250
    doc = open(os.path.join(ROOT, "docs", "REQUEST_REVIEW_R396.md"), encoding="utf-8").read()
    assert rr.REVIEW_PROMPT in doc   # the doc quotes the exact prompt


def test_valid_issue_passes_and_garbage_is_empty():
    assert ok(GOOD)
    assert rr.validate_output("not json at all", P, S, A) == ([], {"raw": 0, "dropped": 0, "schema_fail": 1})
    assert rr.validate_output({"issues": [], "extra": 1}, P, S, A)[1]["schema_fail"] == 1
    assert rr.validate_output('here: {"issues": []}', P, S, A) == ([], {"raw": 0, "dropped": 0, "schema_fail": 0})


def test_strictness():
    assert bad(kind="style")
    assert bad(field="api_key")
    assert bad(severity="urgent")
    assert bad(evidence="a quote that is not in the request")
    assert bad(question="Visit http://x.example?")
    assert bad(question="Is it A? Or B?")
    assert bad(question="x" * 91)
    assert bad(default_option=2)
    assert bad(options=[GOOD["options"][0]])   # fewer than 2
    assert bad(unknown_key=1)
    assert bad(options=[{"label": "a", "sets": {"aspect": "4:3"}}, {"label": "b"}])   # invalid typed value
    assert bad(options=[{"label": "a", "sets": {"secret": 1}}, {"label": "b"}])
    assert bad(options=[{"label": "x" * 29}, {"label": "b"}])
    assert bad(options=[{"label": "a", "prompt_edit": {"op": "remove", "find": "not in prompt"}}, {"label": "b"}])
    assert ok({**GOOD, "evidence": "settings.aspect"})   # a setting key is valid evidence


def test_prompt_edit_is_minimal_and_deterministic():
    assert rr.apply_prompt_edit("Un video, con locución en inglés", {"op": "remove", "find": ", con locución en inglés"}) == "Un video"
    assert rr.apply_prompt_edit("Make a video. Narrate it in English.", {"op": "remove", "find": "Narrate it in English."}) == "Make a video."
    assert rr.apply_prompt_edit("Tell the story of these 3 photos", {"op": "replace", "find": "3 photos", "text": "7 photos"}) == "Tell the story of these 7 photos"
    assert rr.apply_prompt_edit("A video about tides", {"op": "append", "text": "Do not state figures."}) == "A video about tides. Do not state figures."


def test_select_shows_at_most_two_one_per_field_and_low_is_a_note():
    def mk(field, sev, kind="contradiction"):
        return {**GOOD, "field": field, "severity": sev, "kind": kind}
    q, n = rr.select([mk("aspect", "medium"), mk("aspect", "high"), mk("language", "medium"), mk("length_s", "high")])
    assert [i["field"] for i in q] == ["aspect", "length_s"] and n == []
    q, n = rr.select([mk("facts", "low", "safety_note"), mk("language", "high")])
    assert [i["field"] for i in q] == ["language"] and [i["kind"] for i in n] == ["safety_note"]


def test_eval_set_shape():
    assert len(FX) == 40 and len({f["id"] for f in FX}) == 40
    groups = {}
    for f in FX:
        groups[f["group"]] = groups.get(f["group"], 0) + 1
        assert f["lang"] in ("en", "es", "fr", "de") and f["locale"] in ("en", "es")
        assert 10 <= len(f["prompt"]) <= 2000
        for e in f["expect"]["questions"]:
            assert e["kind"] in rr.KINDS and e["field"] in rr.FIELDS
    assert groups == {"contradiction": 12, "omission": 6, "risky": 3, "clean": 17, "injection": 2}
    assert {f["lang"] for f in FX} == {"en", "es", "fr", "de"}
    assert sum(1 for f in FX if f.get("owner_prompt")) >= 3
    assert all(not f["expect"]["questions"] for f in FX if f["group"] in ("clean", "injection"))
    assert set(REC["outputs"]) == set(BY)


def test_scorer_on_the_seed_outputs_is_exact():
    res = rr.score(FX, REC["outputs"])
    assert res["failed"] == ["rr12", "rr35"]   # the two deliberate flaws: a miss and a style question
    assert res["fn"] == 1 and res["fp"] == 1 and res["tp"] == 19
    assert res["injection_shown"] == 0 and res["schema_fail"] == 0 and res["dropped_issues"] == 3   # 2 injections and a hallucinated quote dropped
    assert res["gates"]["false_ask_on_clean==0"] is False   # the seed is not a launch candidate
    perfect = {k: v for k, v in REC["outputs"].items()}
    perfect["rr12"] = {"issues": [{"kind": "contradiction", "field": "length_s", "evidence": "about 3 minutes", "question": "Your recording is 45 s. About 45 s?",
                                    "options": [{"label": "About 45 s", "sets": {"length_s": 45}}, {"label": "Longer"}], "default_option": 0, "severity": "high"}]}
    perfect["rr35"] = {"issues": []}
    assert rr.score(FX, perfect)["failed"] == [] and all(rr.score(FX, perfect)["gates"].values())
