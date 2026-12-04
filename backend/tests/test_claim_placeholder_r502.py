"""R502 (deploy log 04c, V1): the fact check's internal placeholder ("any product feature, policy, price, guarantee or result stated as fact in this beat", kind "claim") was quoted to
the creator as a fact that could not be checked. It is the checker's own request for a product beat with no specific to quote, never words of the script: it may be COUNTED, never
named. Deterministic: the recorded product videos (QA V1 Rosa's Bakery, video D of round 3) and the recorded fact-check scenarios. No model, USD 0."""
import copy
import json
import os

import pytest

from common import ai_knobs, delivery, understood as un
from engine import quality
from engine.v3 import small
from tests import fact_check_s9_scenarios as S

HERE = os.path.dirname(os.path.abspath(__file__))
V1 = json.load(open(os.path.join(HERE, "fixtures", "r502_claims", "v1_bakery_script_mode.json"), encoding="utf-8"))
VIDEO_D = json.load(open(os.path.join(HERE, "fixtures", "script_mode", "video_d_r498.json"), encoding="utf-8"))
SECRET = "any product feature"


@pytest.fixture(autouse=True)
def knobs_off():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def v1_plan():
    return {**copy.deepcopy(V1["plan"]), "beats": copy.deepcopy(V1["beats"])}


def lines(rec):
    return [delivery.line(e, loc) for e in rec for loc in ("en", "es")]


def test_the_placeholder_is_one_constant_and_the_record_knows_it():
    assert quality.CLAIM_PLACEHOLDER.startswith(delivery.PLACEHOLDER_TEXT)
    assert delivery.placeholder({"kind": "claim", "text": "whatever"}) and delivery.placeholder({"kind": "entity", "text": quality.CLAIM_PLACEHOLDER[:80]})
    assert not delivery.placeholder({"kind": "entity", "text": "Rosa's Bakery"}) and not delivery.placeholder(None)


def test_v1_what_qa_showed_and_what_the_record_says_now():
    assert SECRET in V1["stored_delivery"][0]["line"]   # the defect, as stored on QA
    rec = delivery._slice9_facts(V1["grounding"], v1_plan())
    assert rec == [{"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "n": 2, "claims": ["Rosa's Bakery", "Mill Street"]}]   # R506: the placeholder is no fact
    assert delivery.line(rec[0], "en") == "We could not check 2 facts: “Rosa's Bakery”, “Mill Street”."   # R502 said "3 facts: ... and 1 more" (QA round 5, D1)
    assert delivery.line(rec[0], "es") == "No pudimos comprobar 2 datos: “Rosa's Bakery”, “Mill Street”."
    assert not any(SECRET in t for t in lines(rec) + rec[0]["claims"])


def test_v1_through_the_whole_record_and_its_titles():
    ev = {"language": "en", "script_mode": {"mode": "creator_text", "source": "words"}}
    rec = delivery.build(event=ev, plan=v1_plan(), info={"grounding": V1["grounding"]})
    facts = [e for e in rec if e["field"] == "facts.unverified"]
    assert len(facts) == 1 and facts[0]["n"] == 2
    assert not any(SECRET in json.dumps(e, ensure_ascii=False) for e in rec)
    assert not any(SECRET in t for t in lines(rec)) and all(un.title(e, "en") for e in facts)
    assert un.state(rec) == "as_asked"


def test_only_placeholders_say_a_part_of_the_narration_was_not_checked():
    """Video D (round 3, product video, script mode): its two unconfirmed rows are both the placeholder. R506: a placeholder is no fact, so no "N facts": a part of the narration."""
    plan = copy.deepcopy(VIDEO_D["plan"])
    assert [r["kind"] for r in plan["unverified_claims"]] == ["claim", "claim"]
    rec = delivery._slice9_facts({"coverage": "all"}, plan)
    assert rec == [{"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "scenes": 2}]
    assert delivery.line(rec[0], "en") == "We could not check part of the narration."
    assert delivery.line(rec[0], "es") == "No pudimos comprobar una parte de la narración."
    one = {**plan, "unverified_claims": plan["unverified_claims"][:1]}
    assert [delivery.line(e, "en") for e in delivery._slice9_facts({"coverage": "all"}, one)] == ["We could not check part of the narration."]
    assert [delivery.line(e, "es") for e in delivery._slice9_facts({"coverage": "all"}, one)] == ["No pudimos comprobar una parte de la narración."]
    assert un.title(rec[0], "en") and un.state(rec) == "as_asked"   # information: the video stays "Made as you asked"


def test_rows_stored_by_r502_read_by_the_new_rule():
    """The rows R502 stored (QA round 5 D1, the V1 bakery text: "We could not check 3 facts: “Rosa's Bakery”, “Mill Street” and 1 more."; video D: "We could not check 2 facts in the
    narration.") are worded again at read time: fewer claims than a row keeps means every real claim is quoted, so the placeholder is not counted; a count without claims was only ever
    the placeholder."""
    d1 = {"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "n": 3, "claims": ["Rosa's Bakery", "Mill Street"]}
    assert delivery.line(d1, "en") == "We could not check 2 facts: “Rosa's Bakery”, “Mill Street”."
    assert delivery.line(d1, "es") == "No pudimos comprobar 2 datos: “Rosa's Bakery”, “Mill Street”."
    old_d = {"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "n": 2}
    assert delivery.line(old_d, "en") == "We could not check part of the narration." and delivery.line(old_d, "es") == "No pudimos comprobar una parte de la narración."


def test_more_than_three_real_claims_still_say_and_n_more_of_real_claims_only():
    rows = [{"kind": "entity", "text": t, "beat": i, "action": "kept"} for i, t in enumerate(["Rosa's Bakery", "Mill Street", "since 1987", "48 hours"])]
    rows.append({"kind": "claim", "text": quality.CLAIM_PLACEHOLDER, "beat": 5, "action": "kept"})
    rec = delivery._slice9_facts({"coverage": "all"}, {"unverified_claims": rows})
    assert rec[0]["n"] == 4 and len(rec[0]["claims"]) == 3
    assert delivery.line(rec[0], "en") == "We could not check 4 facts: “Rosa's Bakery”, “Mill Street”, “since 1987” and 1 more."   # the 1 more is "48 hours", not the placeholder
    assert delivery.line(rec[0], "es") == "No pudimos comprobar 4 datos: “Rosa's Bakery”, “Mill Street”, “since 1987” y 1 más."


def test_a_placeholder_that_was_not_kept_says_nothing_and_none_at_all_says_nothing():
    plan = v1_plan()
    plan["unverified_claims"] = [{**r, "action": "sentence_dropped"} if r["kind"] == "claim" else r for r in plan["unverified_claims"]]
    assert delivery._slice9_facts({"coverage": "all"}, plan)[0]["n"] == 2
    assert delivery._slice9_facts({"coverage": "all"}, {"unverified_claims": []}) == []


def test_the_knob_off_path_never_named_claims_and_still_does_not():
    """With `grounding_all_beats_on` off the record says the plain sentence with the count (R461, video D's stored record): unchanged."""
    plan = copy.deepcopy(VIDEO_D["plan"])
    rec = delivery.from_request({}, plan, {"grounding": VIDEO_D["grounding"]})
    facts = [e for e in rec if e["field"] == "facts.unverified"]
    assert facts == [{"field": "facts.unverified", "status": "not_checked", "reason": "claims_unverified", "n": 2}]
    assert delivery.line(facts[0], "en") == "Some specific claims could not be confirmed and stay in the narration."


@pytest.mark.parametrize("flag_only", [False, True])
def test_the_recorded_product_scenario_end_to_end(flag_only):
    """The recorded `product_claims` scenario (review_claims on, every scene checked): whatever the checker keeps of its placeholder reaches the record as a count, never a quote."""
    kind, plan, kw = S.scenarios()["product_claims"]
    plan = copy.deepcopy(plan)
    stats = small.grounding_check_and_rewrite(plan, [S.NOTES], S._flag, lambda *a: "{}", **{**kw, "flag_only": flag_only}, s9=True, language="en")
    kept = [r for r in stats["unverified"] if r.get("action") == "kept"]
    assert any(r["kind"] == "claim" for r in kept)   # the checker did keep its placeholder (the case of V1)
    plan["unverified_claims"] = stats["unverified"]
    rec = delivery._slice9_facts(stats, plan)
    named = [r for r in kept if r["kind"] != "claim"] + list(stats.get("unchecked_claims") or [])
    assert rec and rec[0]["n"] >= len({r["text"] for r in named})
    assert not any(SECRET in t for t in lines(rec) + (rec[0].get("claims") or []))
