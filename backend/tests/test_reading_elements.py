"""The request reading's typed `elements` and `numbering` fields (docs/AI_FLOW_REDESIGN.md appendix A13; common/brief_reading.extras_of) and their merge with the keyword
rules of engine/brief_problems (`element_wishes`, `numbering_wish`).

Deterministic: the model's answers are 40 REAL small-model answers captured ONCE by scripts/brief_reading_eval.py (--corpus elements_corpus.json, USD 0.0075) and replayed
here strictly; no model, no network, USD 0.00."""
import json
import os

import pytest

from common import ai_knobs, brief_reading as br, creative_brief as cb
from engine import brief_problems as bp

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "creative_brief")
CORPUS = json.load(open(os.path.join(FIX, "elements_corpus.json"), encoding="utf-8"))["rows"]
REC = json.load(open(os.path.join(FIX, "elements_recorded.json"), encoding="utf-8"))
MODEL_MISSES: set = set()          # rows the model path reads wrong (strict both ways)
KEYWORD_RIGHT = 21                 # the keyword rules alone, on the same 40 rows (they are EN/ES and precision first): measured, pinned


@pytest.fixture(autouse=True)
def knobs():
    ai_knobs.set({})
    cb.use(True, True)
    yield
    for r in CORPUS:
        cb.set_reading(r["text"], None)
    cb.use(None)
    ai_knobs.set({})


def _bound(text, extras):
    br.bind(text, br.Reading(fields={}, extras=extras))


def _got(text):
    return {e: w["stance"] for e, w in bp.element_wishes(text).items()}, bp.numbering_wish(text) is not None


def test_the_recorded_answers_replay_strictly():
    assert len(CORPUS) == 40 and len({r["id"][:5] for r in CORPUS}) >= 9                                  # EN, ES and the seven other languages
    assert sum(1 for a in REC["answers"].values() if a) == 40 and REC["spend"]["usd"] <= 0.05 and REC["spend"]["calls"] <= 40
    wrong, kw_right = {}, 0
    for r in CORPUS:
        want = (r["expect"]["elements"], r["expect"]["numbering"])
        cb.use(True, False)
        kw_right += _got(r["text"]) == want
        cb.use(True, True)
        _bound(r["text"], br.extras_of(REC["answers"][r["id"]], r["text"]))
        got = _got(r["text"])
        if got != want:
            wrong[r["id"]] = got
        cb.set_reading(r["text"], None)
    assert set(wrong) == MODEL_MISSES, wrong
    assert kw_right == KEYWORD_RIGHT


def test_topics_are_not_wishes_in_the_recorded_answers():
    for rid in ("el-en-11", "el-en-12", "el-en-13", "el-es-05", "el-fr-03", "el-pt-02"):   # "The chart of the year", "How to read a topographic map", ...
        x = br.extras_of(REC["answers"][rid], next(r["text"] for r in CORPUS if r["id"] == rid))
        assert not [e for e, f in x["elements"].items() if f["confidence"] == "high"], rid


def test_extras_are_validated_like_wishes():
    text = "Explain tides. No charts please, and say the number of each one."
    raw = {"elements": [{"element": "chart", "stance": "want", "evidence": "No charts please", "confidence": "low"},
                        {"element": "chart", "stance": "refuse", "evidence": "No charts please", "confidence": "high"},
                        {"element": "map", "stance": "want", "evidence": "a map of the moon", "confidence": "high"},          # not in the request: dropped
                        {"element": "hologram", "stance": "want", "evidence": "Explain tides", "confidence": "high"}],       # unknown element: dropped
           "numbering": {"asked": True, "evidence": "say the number of each one", "confidence": "high"}}
    x = br.extras_of(raw, text)
    assert x == {"elements": {"chart": {"stance": "refuse", "evidence": "No charts please", "confidence": "high"}},
                 "numbering": {"evidence": "say the number of each one", "confidence": "high"}}
    assert br.extras_of({"numbering": {"asked": False, "evidence": "Explain tides", "confidence": "high"}}, text) == {"elements": {}}
    assert br.extras_of({"wishes": []}, text) == {"elements": {}}                                             # an answer recorded before A13 has neither field
    tie = br.extras_of({"elements": [{"element": "map", "stance": "want", "evidence": "Explain tides", "confidence": "high"},
                                     {"element": "map", "stance": "refuse", "evidence": "tides", "confidence": "high"}]}, text)
    assert tie["elements"]["map"]["stance"] == "refuse"                                                        # between equals a refusal wins


def test_the_merge_rules():
    sure = lambda e, st, ev: {"elements": {e: {"stance": st, "evidence": ev, "confidence": "high"}}}   # noqa: E731
    t = "Come funziona un vaccino, niente grafici per favore"                                                  # the keyword rules (EN, ES) see nothing here
    assert _got(t)[0] == {}
    _bound(t, sure("chart", "refuse", "niente grafici"))
    assert bp.element_wishes(t)["chart"] == {"stance": "refuse", "evidence": "niente grafici", "by": "model"}
    t = "Explain inflation with a chart of prices since 2020"                                                  # both sure, same stance: the keyword quote stays
    _bound(t, sure("chart", "want", "a chart of prices"))
    assert bp.element_wishes(t)["chart"] == {"stance": "want", "evidence": "with a chart"}
    _bound(t, sure("chart", "refuse", "a chart of prices"))                                                    # both sure, opposite: the model's refusal stands
    assert bp.element_wishes(t)["chart"]["stance"] == "refuse"
    t = "The water cycle. No charts please."
    _bound(t, sure("chart", "want", "charts"))                                                                 # both sure, opposite: the keyword refusal stands
    assert bp.element_wishes(t)["chart"]["stance"] == "refuse" and "by" not in bp.element_wishes(t)["chart"]
    _bound(t, {"elements": {"chart": {"stance": "want", "evidence": "charts", "confidence": "low"}}})            # an unsure model reading changes nothing
    assert bp.element_wishes(t) == bp.keyword_element_wishes(t)
    t = "Top 5 tips. Count them out loud as you go"
    assert bp.numbering_wish(t) is None
    _bound(t, {"elements": {}, "numbering": {"evidence": "Count them out loud as you go", "confidence": "high"}})
    assert bp.numbering_wish(t) == "Count them out loud as you go"
    _bound(t, {"elements": {}, "numbering": {"evidence": "Count them out loud as you go", "confidence": "low"}})
    assert bp.numbering_wish(t) is None


def test_knob_off_or_no_reading_is_exactly_the_keyword_reading():
    for r in CORPUS:
        kw = (bp.keyword_element_wishes(r["text"]), bp.keyword_numbering_wish(r["text"]))
        assert (bp.element_wishes(r["text"]), bp.numbering_wish(r["text"])) == kw                               # no reading bound
        _bound(r["text"], br.extras_of(REC["answers"][r["id"]], r["text"]))
        cb.use(True, False)                                                                                      # the model knob off: a bound reading is not read
        assert (bp.element_wishes(r["text"]), bp.numbering_wish(r["text"])) == kw
        cb.use(True, True)
        cb.set_reading(r["text"], None)


def test_the_extras_travel_with_the_reading_and_are_checked_again():
    text = "Come funziona un vaccino, niente grafici per favore"
    r = br.Reading(fields={}, extras={"elements": {"chart": {"stance": "refuse", "evidence": "niente grafici", "confidence": "high"}}})
    back = br.unpack(json.loads(json.dumps(r.packed())), text)
    assert back.extras == r.extras
    assert br.unpack(r.packed(), "Come funziona un vaccino").extras == {"elements": {}}                              # other words: the quote is not there, the wish is gone
    assert "extras" not in br.Reading(fields={}).packed()                                                       # nothing read: the packed reading is as before


def test_model_read_wishes_act_like_keyword_ones_in_the_checks_and_the_record():
    text = "Come funziona un vaccino, niente grafici per favore"
    beats = [{"narration": "Vaccines teach the body to fight.", "scene_type": "title"}, {"narration": "Cases fell from 900 to 40 a year.", "scene_type": "chart"},
             {"narration": "That is the whole idea.", "scene_type": "title"}]
    assert bp.sheet_problems(text, beats, ["chart", "title"]) == []                                            # the keyword rules alone miss it
    _bound(text, {"elements": {"chart": {"stance": "refuse", "evidence": "niente grafici", "confidence": "high"}}})
    probs = bp.sheet_problems(text, beats, ["chart", "title"])
    assert len(probs) == 1 and probs[0]["beat"] == 2 and 'no chart ("niente grafici")' in probs[0]["error"]
    plan = {"beats": [{"narration": b["narration"], "scene": {"type": b["scene_type"], "props": {}}} for b in beats]}
    rec = bp.record_entries(text, plan)
    assert rec == [{"field": "elements.chart", "source": "words", "evidence": "niente grafici", "asked": "no chart", "status": "adapted", "delivered": "chart"}]
    t2 = "Seven habits of happy people. Count them out loud as you go"
    _bound(t2, {"elements": {}, "numbering": {"evidence": "Count them out loud as you go", "confidence": "high"}})
    rec = bp.record_entries(t2, {"beats": [{"narration": "Number one: sleep.", "scene": {"type": "title"}}, {"narration": "Number two: walk.", "scene": {"type": "title"}}]})
    assert rec and rec[0]["field"] == "numbering" and rec[0]["status"] == "applied" and rec[0]["evidence"] == "Count them out loud as you go"
