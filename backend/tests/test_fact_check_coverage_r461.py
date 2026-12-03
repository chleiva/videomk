"""R461 (docs/FACT_CHECK_COVERAGE_R461.md): the grounding check can cover EVERY beat, and a script that cannot be repaired degrades instead of failing the video.

Before: the check looked at the 14 beats with the most candidates and left the rest unchecked (a 12-minute video has about 72 beats); a flagged beat whose rewrite was unusable kept its
unverified claim and nobody was told; a beat the writer left without narration after two repair rounds failed the whole stage and, after the one automatic retry, the video.

Deterministic: every model answer here is a recorded or hand-written stub. No model, no network, USD 0.00.
"""
import copy
import json
import math
import re

import pytest

from common import ai_knobs, plans
from engine import quality
from engine.v3 import small, stages
from tests import test_v3_director as TD
from tests.test_v3_director import Fake, env, restore_research  # noqa: F401  (fixtures)

NOTES = "Vaccines train the immune system. Edward Jenner tested the first vaccine in 1796."


def long_plan(n=40):
    """n beats, each with one specific the notes do not hold (a different number of people in each)."""
    return {"beats": [{"narration": f"In this city {1000 + 7 * i} people queued for the new vaccine that morning. The line went round the block and nobody left."} for i in range(n)]}


class Pair:
    def __init__(self, flag=None, rewrite=None):
        self.flag_calls, self.rewrite_calls, self._flag, self._rewrite = [], [], flag, rewrite

    def ask_flag(self, system, user, schema, max_tokens):
        self.flag_calls.append(user)
        return json.dumps(self._flag(user)) if self._flag else "{}"

    def ask_rewrite(self, system, user, schema, max_tokens):
        self.rewrite_calls.append({"user": user, "max_tokens": max_tokens})
        return json.dumps(self._rewrite(user)) if self._rewrite else "{}"


def beats_in(user):
    return [int(n) for n in re.findall(r"^Beat (\d+)$", user, re.M)]


def check(plan, pair, **kw):
    return small.grounding_check_and_rewrite(plan, [NOTES], pair.ask_flag, pair.ask_rewrite, request="How vaccines work", brief="", review_claims=False, **kw)


@pytest.fixture(autouse=True)
def knobs_off():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


# ============================================================================= 1. coverage: every beat, in batches, behind a setting that is OFF
def test_the_setting_is_off_by_default_and_rides_the_knob_road():
    assert plans.KNOBS["grounding_all_beats_on"][:2] == (False, "bool") and plans.clean_config({})["grounding_all_beats_on"] is False
    assert "grounding_all_beats_on" in ai_knobs.BOOL and "grounding_all_beats_on" not in ai_knobs.from_config(plans.clean_config({}))   # nothing is written into a request while it is off
    assert not quality.all_beats_on()
    ai_knobs.set({"grounding_all_beats_on": True})
    assert quality.all_beats_on()


def test_by_default_the_check_is_what_it_was_one_call_for_fourteen_beats_and_the_rest_is_counted():
    plan = long_plan(40)
    pair = Pair(flag=lambda u: {"beats": [{"beat": n, "verdicts": ["common"]} for n in beats_in(u)]})
    st = check(plan, pair)
    assert st["flag_calls"] == 1 and st["rewrite_calls"] == 0 and st["checked"] == 14 and st["candidates"] == 40
    assert st["unchecked"] == 26                                                                    # R461: what no call saw is now a number in the record
    assert len(beats_in(pair.flag_calls[0])) == 14 and plan == long_plan(40)


def test_with_the_setting_on_every_beat_is_checked_fourteen_per_call_in_script_order():
    ai_knobs.set({"grounding_all_beats_on": True})
    plan = long_plan(40)
    pair = Pair(flag=lambda u: {"beats": [{"beat": n, "verdicts": ["common"]} for n in beats_in(u)]})
    st = check(plan, pair)
    assert st["flag_calls"] == 3 == math.ceil(40 / 14) and st["checked"] == 40 and st["unchecked"] == 0 and st["common"] == 40 and st["rewrite_calls"] == 0
    assert [beats_in(u) for u in pair.flag_calls] == [list(range(1, 15)), list(range(15, 29)), list(range(29, 41))]   # no beat twice, none left out
    assert all(len(u) < 16000 for u in pair.flag_calls)                                             # a call is never larger than the single call of before


def test_each_batch_has_its_own_rewrite_and_only_when_it_has_a_flagged_beat():
    ai_knobs.set({"grounding_all_beats_on": True})
    plan = long_plan(30)
    bad = {3, 20}
    pair = Pair(flag=lambda u: {"beats": [{"beat": n, "verdicts": ["unsupported" if n in bad else "common"]} for n in beats_in(u)]},
                rewrite=lambda u: {"beats": [{"beat": n, "text": "In this city many people queued for the new vaccine that morning. The line went round the block and nobody left."} for n in beats_in(u)]})
    st = check(plan, pair)
    assert st["flag_calls"] == 3 and st["rewrite_calls"] == 2 and st["calls"] == 5 and st["flagged"] == 2 and st["repaired"] == 2
    assert [beats_in(c["user"]) for c in pair.rewrite_calls] == [[3], [20]]
    assert "many people" in plan["beats"][2]["narration"] and "many people" in plan["beats"][19]["narration"] and plan["beats"][0] == long_plan(30)["beats"][0]


def test_the_number_of_calls_is_capped_and_what_is_past_the_cap_is_counted():
    ai_knobs.set({"grounding_all_beats_on": True})
    n = 14 * quality.MAX_BATCHES + 9
    pair = Pair(flag=lambda u: {"beats": []})
    st = check(long_plan(n), pair)
    assert st["flag_calls"] == quality.MAX_BATCHES == 10 and st["checked"] == 140 and st["unchecked"] == 9


def test_the_argument_wins_over_the_setting_and_the_v2_check_batches_the_same_way():
    plan = long_plan(30)
    pair = Pair(flag=lambda u: {"beats": []})
    assert check(plan, pair, all_beats=True)["flag_calls"] == 3
    ai_knobs.set({"grounding_all_beats_on": True})
    assert check(plan, Pair(flag=lambda u: {"beats": []}), all_beats=False)["flag_calls"] == 1
    seen = []
    st = quality.ground_check(long_plan(30), [NOTES], lambda s, u, n: (seen.append(beats_in(u)), "{}")[1], request="How vaccines work")
    assert st["calls"] == 3 and seen == [list(range(1, 15)), list(range(15, 29)), [29, 30]] and st["unchecked"] == 0
    ai_knobs.set({})
    assert quality.ground_check(long_plan(30), [NOTES], lambda s, u, n: "{}", request="How vaccines work")["calls"] == 1


def test_the_batches_helper():
    items = [{"i": i, "w": w} for i, w in enumerate([1, 5, 2, 9, 1, 1, 7])]
    assert [[x["i"] for x in g] for g in quality.batches(items, 3, False, lambda x: x["w"])] == [[1, 3, 6]]            # as always: the heaviest three, in script order
    assert [[x["i"] for x in g] for g in quality.batches(items, 3, True, lambda x: x["w"])] == [[0, 1, 2], [3, 4, 5], [6]]
    assert quality.batches([], 3, True, len) == [] and quality.batches([], 3, False, len) == []


# ============================================================================= 2. a flagged beat that no rewrite repaired degrades, and is recorded
TWO = "The vaccine teaches the body to recognise the virus before it ever meets it. A 2019 study of 4,200 children found it cut hospital visits by 62%. That training lasts for many years in most people."


def test_soften_drops_only_the_sentence_that_carries_the_flagged_specific():
    cands = [{"kind": "number", "text": "2019"}, {"kind": "number", "text": "4200"}, {"kind": "number", "text": "62 %"}]
    out = quality.soften_unverified(TWO, cands)
    assert out == "The vaccine teaches the body to recognise the virus before it ever meets it. That training lasts for many years in most people."
    assert quality.soften_unverified(TWO, [{"kind": "entity", "text": "Norway"}]) is None                       # nothing carries it: nothing is cut
    assert quality.soften_unverified(TWO, [{"kind": "claim", "text": "any product feature"}]) is None           # a claim the code cannot locate is never guessed at
    assert quality.soften_unverified("A 2019 study of 4,200 children found it cut visits by 62%. It is a strong result.", cands) is None   # too little would be left
    assert quality.soften_unverified("In 2019 everything changed for good. " + TWO, [{"kind": "number", "text": "2019"}], keep_first=True) is None   # the opening sentence of the video is never cut by code
    leak = "Vaccines train the immune system to remember an invader. According to our notes this is well known. The body then answers faster the next time."
    assert quality.soften_unverified(leak, [{"kind": "leak", "text": "According to our notes"}]) == "Vaccines train the immune system to remember an invader. The body then answers faster the next time."


def plan_two():
    return {"beats": [{"narration": "Vaccines train the immune system to remember an invader it has never met before."}, {"narration": TWO}]}


def test_an_unusable_rewrite_no_longer_leaves_the_unverified_number_in_the_script():
    plan = plan_two()
    pair = Pair(flag=lambda u: {"beats": [{"beat": 2, "verdicts": ["unsupported", "unsupported", "unsupported"]}]}, rewrite=lambda u: {"beats": [{"beat": 2, "text": "Short."}]})
    st = check(plan, pair)
    assert st["flagged"] == 1 and st["repaired"] == 0 and st["softened"] == 1 and st["kept_unverified"] == 0
    assert "4,200" not in plan["beats"][1]["narration"] and "62%" not in plan["beats"][1]["narration"] and plan["beats"][1]["narration"].startswith("The vaccine teaches the body")
    assert plan["beats"][0] == plan_two()["beats"][0]
    assert [(r["beat"], r["action"]) for r in st["unverified"]] == [(2, "sentence_dropped")] * 3 and {r["text"] for r in st["unverified"]} == {"2019", "4200", "62 %"}


def test_a_rewrite_call_that_fails_still_degrades_the_flagged_beat():
    plan = plan_two()

    def down(*a):
        raise RuntimeError("model down")
    pair = Pair(flag=lambda u: {"beats": [{"beat": 2, "verdicts": ["unsupported"] * 3}]})
    st = small.grounding_check_and_rewrite(plan, [NOTES], pair.ask_flag, down, request="How vaccines work", brief="", review_claims=False)
    assert st["softened"] == 1 and st["rewrite_calls"] == 1 and st["calls"] == 2 and "4,200" not in plan["beats"][1]["narration"]


def test_what_cannot_be_dropped_safely_stays_and_is_recorded_as_kept():
    plan = {"beats": [{"narration": "A 2019 study of 4,200 children in Norway found the vaccine cut hospital visits by 62%. It is a strong result."}]}
    original = copy.deepcopy(plan)
    pair = Pair(flag=lambda u: {"beats": [{"beat": 1, "verdicts": ["unsupported"] * 4}]})
    st = check(plan, pair)
    assert plan == original and st["softened"] == 0 and st["kept_unverified"] == 4 and st["repaired"] == 0
    assert all(r["action"] == "kept" and r["beat"] == 1 for r in st["unverified"]) and len(st["unverified"]) == 4


def test_a_good_rewrite_is_used_as_before_and_nothing_is_recorded():
    plan = plan_two()
    good = "The vaccine teaches the body to recognise the virus before it ever meets it. A large study of children found it cut hospital visits a great deal. That training lasts for many years in most people."
    pair = Pair(flag=lambda u: {"beats": [{"beat": 2, "verdicts": ["unsupported"] * 3}]}, rewrite=lambda u: {"beats": [{"beat": 2, "text": good}]})
    st = check(plan, pair)
    assert plan["beats"][1]["narration"] == good and st["repaired"] == 1 and st["softened"] == 0 and st["unverified"] == []


def test_the_v2_check_degrades_the_same_way():
    plan = plan_two()
    st = quality.ground_check(plan, [NOTES], lambda s, u, n: json.dumps({"beats": [{"beat": 2, "verdicts": ["unsupported"] * 3, "text": "Short."}]}), request="How vaccines work")
    assert st["softened"] == 1 and "4,200" not in plan["beats"][1]["narration"] and len(st["unverified"]) == 3


def test_the_record_is_capped_and_the_counts_are_complete():
    plan = {"beats": [{"narration": f"A {1900 + i} survey of {5000 + i} people found something. It was a result."} for i in range(30)]}
    pair = Pair(flag=lambda u: {"beats": [{"beat": n, "verdicts": ["unsupported", "unsupported"]} for n in beats_in(u)]})
    st = check(plan, pair, all_beats=True)
    assert st["kept_unverified"] == 60 and len(st["unverified"]) == quality.MAX_UNVERIFIED_KEPT == 40


def test_the_director_keeps_the_record_with_the_plan(env):  # noqa: F811
    fx = TD.fixture("en_3min")
    seen = {}

    def flag(rec):
        user = rec["messages"][-1]["content"] if rec.get("messages") else rec.get("user", "")
        asked = beats_in(user)
        seen["asked"] = asked
        return {"beats": [{"beat": n, "verdicts": ["unsupported"] * 12} for n in asked[:1]]}
    res, fake = TD.run(fx, Fake(fx, grounding=flag, grounding_rewrite=lambda rec: {"beats": []}))
    g = res["research"]["grounding"]
    assert seen["asked"] and g["flagged"] == 1 and g["repaired"] == 0 and g["softened"] + (1 if g["kept_unverified"] else 0) >= 1
    assert res["plan"]["unverified_claims"] == g["unverified"] and g["unverified"] and all(r["action"] in ("sentence_dropped", "kept") for r in g["unverified"])
    assert any("unverified" in w for w in res["warnings"])
    clean, _ = TD.run("en_3min")
    assert "unverified_claims" not in clean["plan"]                                                  # a video with nothing flagged carries no such key


# ============================================================================= 3. a beat left without narration no longer fails the video
def sheet_of(n=8, empty=(), media=None):
    beats = [{"narration": "" if i in empty else f"This is the narration of beat number {i + 1} and it has enough words.", "scene_type": "title", "intent": "a card", **({"chapter": "Part two"} if i == 3 else {}),
              **({"media": media[i]} if media and i in media else {})} for i in range(n)]
    return {"legit": True, "title": "T", "description": "", "mood": "calm", "beats": beats}


def hard(sheet, beats):
    return [{"beat": b, "field": "narration", "error": "empty narration without a pause", "hard": True} for b in beats]


def test_a_beat_without_narration_is_dropped_and_its_chapter_moves_on():
    sheet = sheet_of(8, empty={3})
    out, done = stages.settle_unrepaired(None, sheet, hard(sheet, [4]))
    assert len(out["beats"]) == 7 and all(b["narration"] for b in out["beats"]) and done == ["beat 4: no narration after the repair rounds, dropped"]
    assert out["beats"][3]["chapter"] == "Part two" and out["beats"][3]["narration"].startswith("This is the narration of beat number 5")
    assert len(sheet["beats"]) == 8                                                                  # the sheet given is not changed


def test_a_beat_that_shows_the_persons_own_picture_becomes_a_silent_hold_never_a_dropped_picture():
    sheet = sheet_of(8, empty={2}, media={2: ["P1"]})
    out, done = stages.settle_unrepaired(None, sheet, hard(sheet, [3]))
    b = out["beats"][2]
    assert len(out["beats"]) == 8 and b["media"] == ["P1"] and b["narration"] == "" and 2.5 <= b["pause"]["hold"] <= 8.0 and b["pause"]["why"]
    assert "silent hold" in done[0]


def test_a_writer_that_wrote_no_script_still_fails_and_other_problems_are_not_touched():
    sheet = sheet_of(8, empty={0, 1, 2, 3})
    assert stages.settle_unrepaired(None, sheet, hard(sheet, [1, 2, 3, 4])) == (sheet, [])            # more than 40 % of the beats: not a script
    two = sheet_of(2, empty={0})
    assert stages.settle_unrepaired(None, two, hard(two, [1])) == (two, [])                           # one beat would be left
    ok = sheet_of(8)
    soft = [{"beat": 2, "field": "scene_type", "error": "over the budget", "hard": False}, {"beat": None, "field": "length", "error": "too long", "hard": True}]
    assert stages.settle_unrepaired(None, ok, soft) == (ok, [])


def test_through_the_director_the_video_is_made_without_the_beat_that_could_not_be_written(env):  # noqa: F811
    """The case that used to raise V3Failure "after 2 round(s)" (and, after the one automatic retry, fail the video): beat 4 has no narration and both repair rounds return nothing usable."""
    fx = TD.fixture("en_3min")
    n = len(fx["s1"][0]["beats"])
    fx["s1"][0]["beats"][3]["narration"] = ""
    fx["s2"][0]["beats"] = [{**e, "n": e["n"] - 1 if e["n"] > 4 else e["n"]} for e in fx["s2"][0]["beats"] if e["n"] != 4]   # the recorded props of the beats that are left (the props stage is asked for the sheet as it now is)
    fake = Fake(fx, s1r=lambda rec: {"beats": [{"n": 4, "narration": "  "}]})
    res, fake = TD.run(fx, fake)
    assert res["legit"] and res["plan"]["planner"] == "v3" and len(fake.of("s1r")) == 2
    assert res["research"]["v3"]["events"]["s1_beat_degraded"] == 1
    assert all(str(b.get("narration") or "").strip() or b.get("silent") for b in res["plan"]["beats"]) and len(res["plan"]["beats"]) == n - 1
    s2_user = fake.of("s2")[0]["messages"][0]["content"]
    assert f"Beat {n - 1} |" in s2_user and f"Beat {n} |" not in s2_user                             # the props stage was asked for the sheet without the dropped beat


def test_the_doc_states_the_cost_and_that_the_setting_is_off():
    doc = open("../docs/FACT_CHECK_COVERAGE_R461.md", encoding="utf-8").read()
    assert "grounding_all_beats_on" in doc and "OFF" in doc and "USD" in doc and "R358" in doc and "Open questions for the AI design" in doc
