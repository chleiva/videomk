"""A14 of docs/AI_FLOW_REDESIGN.md (tracker R525): what the creator ENUMERATED ("six companies - Amazon, Apple, ..."), read into the brief and checked against the script.

The R524 QA finding: a request that said six companies and named all six got a video that said "Eight tech giants" and named four. These tests replay that very run (its request,
its request reading, its beat sheet and its finished plan, saved as tests/fixtures/creative_brief/enumeration_r524_case_c.json) with no model call.

Deterministic: the reading's model answers are 30 REAL small-model answers captured ONCE by scripts/brief_reading_eval.py --enumeration (USD 0.00639) and replayed strictly;
the checks are pure code. No model, no network, USD 0.00."""
import copy
import json
import os

import pytest

from common import ai_knobs, brief_reading as br, creative_brief as cb, delivery, enumeration as en, plans, understood
from engine import brief_problems as bp
from engine.v3 import stages

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "creative_brief")
CORPUS = json.load(open(os.path.join(FIX, "enumeration_corpus.json"), encoding="utf-8"))["rows"]
REC = json.load(open(os.path.join(FIX, "enumeration_recorded.json"), encoding="utf-8"))
CHECKS = json.load(open(os.path.join(FIX, "enumeration_checks_corpus.json"), encoding="utf-8"))["rows"]
R524 = json.load(open(os.path.join(FIX, "enumeration_r524_case_c.json"), encoding="utf-8"))
ON = {"creative_brief_on": True, "creative_brief_model_on": True, "degrade_ladder_on": True, "delivery_record_on": True, "enumeration_check_on": True}
KEYWORD_RIGHT = 12   # the keyword fallback alone on the 30 reading rows (EN/ES, precision first; the negatives count as right): measured, pinned
TYPES = ["stat", "image", "bullets", "title", "clip", "diagram", "chart"]


@pytest.fixture(autouse=True)
def knobs():
    ai_knobs.set({})
    cb.use(True, True)
    yield
    for r in CORPUS + CHECKS:
        cb.set_reading(r.get("text") or r.get("request"), None)
    cb.set_reading(R524["prompt"], None)
    cb.use(None)
    ai_knobs.set({})


def _bind(text, enumeration_raw):
    br.bind(text, br.Reading(fields={}, extras=br.extras_of({"enumeration": enumeration_raw}, text)))


def _same(got, expect):
    names = [en.fold(x) for x in (got or {}).get("names") or []]
    want = [en.fold(x) for x in expect["names"]]
    return (got or {}).get("count") == expect["count"] and len(names) == len(want) and all(any(a in b or b in a for b in names) for a in want)


def _plan(row):
    return {"language": row["lang"], "beats": [{"narration": b["narration"], "chapter": b.get("chapter"), "scene": {"type": "stat" if b.get("screen") else "image", "props": b.get("screen") or {}}} for b in row["beats"]]}


# ====================================================================================================== the reading
def test_the_recorded_answers_replay_strictly():
    assert len(CORPUS) == 30 and {r["id"][:2] for r in CORPUS} == {"en", "es", "fr", "de", "it", "pt", "nl"}
    assert sum(1 for a in REC["answers"].values() if a) == 30 and REC["spend"]["usd"] <= 0.05 and REC["spend"]["calls"] <= 30 and REC["spend"]["failed"] == 0
    wrong, kw_right = {}, 0
    for r in CORPUS:
        x = br.extras_of(REC["answers"][r["id"]], r["text"]).get("enumeration")
        got = en.wish(r["text"], en.from_model(x, r["text"]) if x else None)
        if not _same(got, r["expect"]) and not (got is None and r["expect"]["count"] is None and not r["expect"]["names"]):
            wrong[r["id"]] = got
        k = en.keyword_read(r["text"])
        kw_right += _same(k, r["expect"]) if k else (r["expect"]["count"] is None and not r["expect"]["names"])
    assert wrong == {}
    assert kw_right == KEYWORD_RIGHT


def test_a_count_the_quote_does_not_write_is_not_a_count():
    for rid in ("en-06", "es-04"):   # "Show Paris, Rome and Madrid ...": the model answered count 3, the words give no number: names only
        r = next(r for r in CORPUS if r["id"] == rid)
        assert REC["answers"][rid]["enumeration"]["count"] == 3
        got = en.from_model(REC["answers"][rid]["enumeration"], r["text"])
        assert got["count"] is None and len(got["names"]) == 3


def test_the_model_cannot_invent_an_item_or_a_count():
    text = "Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic - signed a rare joint letter."
    raw = {"count": 8, "noun": "tech giants", "items": ["Amazon", "Apple", "Meta", "Apple", "Google", "Nvidia", "", "Anthropic"], "evidence": "Six companies", "confidence": "high"}
    got = en.from_model(raw, text)
    assert got == {"count": None, "noun": "", "names": ["Amazon", "Apple", "Google", "Anthropic"], "evidence": "Six companies", "confidence": "high", "by": "model"}   # 8 is not in the quote
    assert en.from_model({**raw, "count": 6, "noun": "companies"}, text)["count"] == 6
    assert en.from_model({**raw, "evidence": "Seven companies signed"}, text)["evidence"] == "" and en.from_model({**raw, "evidence": "Seven companies signed", "items": []}, text) is None
    many = "Twenty cities: " + ", ".join(f"City{i}" for i in range(20)) + " and Last."
    assert len(en.from_model({"count": 0, "items": [f"City{i}" for i in range(20)], "evidence": "", "confidence": "high"}, many)["names"]) == en.MAX_NAMES
    assert en.from_model({"count": 0, "items": ["Amazon"], "evidence": "", "confidence": "high"}, text) is None   # one name is no list
    assert en.from_model({"count": 2, "items": ["1914", "1939"], "evidence": "Two dates, 1914 and 1939", "confidence": "high"}, "Two dates, 1914 and 1939, changed Europe.")["names"] == ["1914", "1939"]
    assert en.from_model("nonsense", text) is None and en.from_model({}, text) is None


@pytest.mark.parametrize("text,count,names", [
    ("Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic - signed a letter.", 6, ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic"]),
    ("Compare three planets: Mars, Venus and Jupiter.", 3, ["Mars", "Venus", "Jupiter"]),
    ("Two cities, Paris and Rome, and their food.", 2, ["Paris", "Rome"]),
    ("Cinco frutas: manzana, pera, uva, kiwi y mango.", 5, ["manzana", "pera", "uva", "kiwi", "mango"]),
    ("Tres países (Chile, Perú y Bolivia) comparten el desierto.", 3, ["Chile", "Perú", "Bolivia"]),
    ("Explain 3 tips, like sleeping well, drinking water and walking daily.", 3, ["sleeping well", "drinking water", "walking daily"]),
    ("Make it 30 seconds, simple and clear.", None, None),                 # a length is no count
    ("Give me 5 tips for better sleep.", None, None),                     # no list: left to the model
    ("Four planets: Mercury, Venus and Earth.", None, None),              # the list does not have four items: not sure
    ("Explain how 2 minutes, a timer and a pan make an egg.", None, None),
])
def test_the_keyword_fallback_reads_only_the_simplest_case(text, count, names):
    got = en.keyword_read(text)
    assert (got or {}).get("count") == count and (got or {}).get("names") == names
    if got:
        assert got["evidence"] in text and got["confidence"] == "high" and got["by"] == "keywords"


def test_a_sure_model_reading_wins_and_borrows_the_exact_keyword_list_only_when_the_counts_agree():
    text = "Two cities, Paris and Rome, for a spring weekend."
    m = {"count": 2, "noun": "cities", "names": [], "evidence": "Two cities", "confidence": "high", "by": "model"}
    assert en.wish(text, m)["names"] == ["Paris", "Rome"] and en.wish(text, m)["by"] == "model"
    assert en.wish(text, {**m, "count": 3})["names"] == []
    assert en.wish(text, {**m, "confidence": "low"}) == en.keyword_read(text)   # an unsure reading changes nothing


# ====================================================================================================== the prompt and the schema
def test_knob_off_the_prompt_and_the_schema_are_byte_for_byte_as_before():
    from engine import skills
    assert br.system() == br.SYSTEM + skills.catalog_text() and "enumeration" not in br.system()
    assert "enumeration" not in br.schema()["properties"] and len(json.dumps(br.schema())) < 3300
    seen = []
    br.read("Six companies, Amazon and Apple", ask=lambda s, u, sch, **k: seen.append((s, sch, k)) or "{}")
    assert seen[0][0] == br.system() and seen[0][1] == br.schema() and seen[0][2]["max_tokens"] == br.MAX_TOKENS


def test_knob_on_the_prompt_and_the_schema_grow_by_the_enumeration_field_only_within_their_guards():
    on, off = br.system(True), br.system()
    assert on.replace(br.ENUMERATION_SYSTEM, "") == off and len(br.SYSTEM) + len(br.ENUMERATION_SYSTEM) < 7300   # A14: 6,337 + 867 = 7,204 characters (raised deliberately)
    s = br.schema(True)
    assert len(json.dumps(s)) < 3700 and s["properties"]["enumeration"]["required"] == ["count", "noun", "items", "evidence", "confidence"]   # A14: 3,609 characters
    assert {k: v for k, v in s["properties"].items() if k != "enumeration"} == br.schema()["properties"]
    seen = []
    br.read("Six companies, Amazon and Apple", ask=lambda s_, u, sch, **k: seen.append((s_, sch, k)) or "{}", enumeration=True)
    assert seen[0][0] == on and seen[0][2]["max_tokens"] == br.MAX_TOKENS + br.ENUMERATION_MAX_TOKENS


def test_the_request_side_asks_for_the_field_only_with_its_knob():
    got = []
    ask = lambda s, u, sch, **k: got.append("enumeration" in sch["properties"]) or json.dumps(REC["answers"]["en-01"])   # noqa: E731
    cfg = {"creative_brief_on": True, "creative_brief_model_on": True}
    br.start("u1", CORPUS[0]["text"], cfg, ask=ask, table=_NoTable()).result()
    br.start("u1", CORPUS[0]["text"], {**cfg, "enumeration_check_on": True}, ask=ask, table=_NoTable()).result()
    assert got == [False, True]


class _NoTable:
    def put_item(self, **k):
        pass

    def get_item(self, **k):
        return {}


def test_the_enumeration_travels_with_the_reading_and_is_checked_again():
    text = CORPUS[0]["text"]
    r = br.read(text, ask=lambda *a, **k: json.dumps(REC["answers"]["en-01"]), enumeration=True)
    assert r.extras["enumeration"]["items"] == ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic"] and r.extras["enumeration"]["count"] == 6
    back = br.unpack(json.loads(json.dumps(r.packed())), text)
    assert back.extras["enumeration"] == r.extras["enumeration"]
    other = br.unpack(r.packed(), "Six companies signed a letter about Amazon and Apple.")   # other words: the names that are not there are dropped
    assert other.extras["enumeration"]["items"] == ["Amazon", "Apple"]
    assert "enumeration" not in br.read(text, ask=lambda *a, **k: json.dumps({**REC["answers"]["en-01"], "enumeration": None})).extras


# ====================================================================================================== the checks
@pytest.mark.parametrize("row", CHECKS, ids=[r["id"] for r in CHECKS])
def test_the_checks_corpus(row):
    ai_knobs.set(ON)
    if row.get("reading"):
        _bind(row["request"], row["reading"])
    entry = bp.enumeration_entry(row["request"], _plan(row))
    if row["expect"]["issues"] is None:
        assert entry is None
    else:
        assert entry is not None and entry.get("issues", []) == row["expect"]["issues"], entry
        assert entry["status"] == ("adapted" if row["expect"]["issues"] else "applied")
        if row["expect"].get("reason"):
            assert entry["reason"] == row["expect"]["reason"]
        assert delivery.line(entry, "en") and delivery.line(entry, "es")
    sheet = [{"narration": b["narration"], "chapter": b.get("chapter"), "scene_type": "image"} for b in row["beats"]]
    probs = bp.enumeration_problems(row["request"], sheet, language=row["lang"])
    assert bool(probs) == row["expect"]["sheet"], probs
    assert all(p["field"] == "brief" and p["hard"] is False for p in probs)


@pytest.mark.parametrize("texts,want,noun,names,lang,said", [
    (["Eight tech giants, including Apple, Google, Microsoft and OpenAI, signed."], 6, "companies", ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic"], "en", [8]),
    (["8 tech companies signed a rare joint letter"], 6, "companies", [], "en", [8]),
    (["huit entreprises ont signé"], 6, "entreprises", [], "fr", [8]),
    (["Acht Unternehmen haben unterschrieben"], 6, "Unternehmen", [], "de", [8]),
    (["Otto aziende hanno firmato"], 6, "aziende", [], "it", [8]),
    (["Oito empresas assinaram"], 6, "empresas", [], "pt", [8]),
    (["Ocho empresas firmaron la carta"], 6, "empresas", [], "es", [8]),
    (["Acht bedrijven tekenden"], 6, "bedrijven", [], "nl", [8]),
    (["The letter is due to arrive. Due to the rain, two of them waited."], 6, "companies", [], "en", []),   # "due" is English; "two of them"
    (["They work 8 hours a day, 12 months a year, with 95 percent uptime and 2.5 million users."], 6, "companies", [], "en", []),
    (["In 2024 the companies met; top 5 companies by revenue; two other companies refused."], 6, "companies", [], "en", []),
    (["Six companies signed: Amazon, Apple, Google, Microsoft, OpenAI and Anthropic."], 6, "companies", ["Amazon", "Apple"], "en", []),
    (["Apple, Google and Microsoft each launched 3 products."], 6, "companies", ["Apple", "Google", "Microsoft"], "en", []),   # after the names: not the count of them
])
def test_what_counts_as_a_count_of_the_creators_things(texts, want, noun, names, lang, said):
    assert sorted({m for m, _ in en.count_claims(texts, want, noun, names, lang)}) == said


def test_names_are_matched_without_case_or_accents_and_a_variant_only_when_the_creator_wrote_both():
    assert en.names_present(["Perú", "Dänemark", "the United States"], ["PERU, danemark and United States"]) == (["Perú", "Dänemark", "the United States"], [])
    assert en.names_present(["Meta (Facebook)"], ["Facebook grew fast"]) == (["Meta (Facebook)"], [])
    assert en.names_present(["Meta"], ["Facebook grew fast"]) == ([], ["Meta"])   # no table of aliases: the creator wrote one name
    assert en.names_present(["Paris"], ["par avion"]) == ([], ["Paris"]) and en.names_present(["guavas"], ["a guava"]) == (["guavas"], [])


def test_items_added_to_the_creators_list():
    names = ["Amazon", "Apple", "Google", "Microsoft", "OpenAI", "Anthropic"]
    assert en.added_items(["Apple, Google, Meta and OpenAI signed. Today, Apple and Google agree."], names) == ["Meta"]
    assert en.added_items(["Amazon, Apple, Google, Microsoft, OpenAI and IBM signed it."], names) == ["IBM"]
    assert en.added_items(["Amazon, Apple and Google signed, and so did the others."], names) == []
    assert en.added_items(["oranges, kiwis and melons"], ["oranges", "kiwis"]) == []   # lowercase lists are not judged


def test_the_problems_are_capped_like_the_other_brief_problems_and_one_per_beat():
    ai_knobs.set(ON)
    text = "Three planets - Mars, Venus and Jupiter - in simple words."
    beats = [{"narration": f"Five planets fill the sky, beat {i}.", "scene_type": "image"} for i in range(10)]
    got = bp.sheet_problems(text, beats, TYPES)
    assert len(got) == int(10 * bp.CAP_SHARE) and len({p["beat"] for p in got}) == len(got)


# ====================================================================================================== knob off, script mode
def test_knob_off_nothing_changes():
    for row in CHECKS:
        if row.get("reading"):
            _bind(row["request"], row["reading"])
        sheet = [{"narration": b["narration"], "chapter": b.get("chapter"), "scene_type": "image"} for b in row["beats"]]
        ai_knobs.set({k: v for k, v in ON.items() if k != "enumeration_check_on"})
        off = (bp.sheet_problems(row["request"], sheet, TYPES), bp.record_entries(row["request"], _plan(row)))
        assert not [e for e in off[1] if e.get("field") == "enumeration"] and not [p for p in off[0] if "the brief lists" in p["error"] or "the brief says" in p["error"]]
        ai_knobs.set({})
        assert off == (bp.sheet_problems(row["request"], sheet, TYPES), bp.record_entries(row["request"], _plan(row)))
    assert plans.KNOBS["enumeration_check_on"][:2] == (False, "bool") and "enumeration_check_on" in ai_knobs.BOOL
    assert understood.lines(R524["prompt"], {}, "en") == []   # the review without the flag: as before


def test_script_mode_never_edits_the_creators_words_it_only_records():
    ai_knobs.set(ON)
    row = next(r for r in CHECKS if r["id"] == "en-planets-contradict")
    sheet = [{"narration": b["narration"], "scene_type": "image"} for b in row["beats"]]
    assert bp.sheet_problems(row["request"], sheet, TYPES) and not bp.sheet_problems(row["request"], sheet, TYPES, fixed=True)
    assert bp.record_entries(row["request"], _plan(row))[0]["issues"] == ["enumeration_count_contradicted"]
    src = open(stages.__file__, encoding="utf-8").read()
    assert "fixed=bool(run.fixed), language=run.language" in src   # the stage passes script mode and the language


# ====================================================================================================== the R524 six-company video, replayed
def _r524_on():
    ai_knobs.set({**R524["ai"], "enumeration_check_on": True})
    cb.use(True, True)
    br.bind_packed(R524["prompt"], R524["brief_reading"])   # the reading that travelled with the request on QA (made before A14: no enumeration field)


def test_r524_knob_off_the_saved_run_had_no_check_at_all():
    ai_knobs.set(R524["ai"])
    br.bind_packed(R524["prompt"], R524["brief_reading"])
    assert bp.sheet_problems(R524["prompt"], R524["sheet"]["beats"], TYPES, language="en") == []
    assert not [e for e in bp.record_entries(R524["prompt"], R524["plan"]) if e["field"] == "enumeration"]


def test_r524_the_beat_sheet_gets_the_brief_problem_in_the_repair_round():
    _r524_on()
    probs = bp.sheet_problems(R524["prompt"], R524["sheet"]["beats"], TYPES, language="en")
    assert probs == [{"beat": 1, "field": "brief", "hard": False, "error":
                      'the brief lists six companies ("Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic"): Amazon, Apple, Google, Microsoft, OpenAI, Anthropic; '
                      "the script names Apple, Google, Microsoft, OpenAI and says eight: in this beat name all six (add Amazon, Anthropic), and say six"}]


def test_r524_with_a_recorded_model_reading_the_same_problem():
    _r524_on()
    br.bind(R524["prompt"], br.Reading(fields={}, extras=br.extras_of(REC["answers"]["en-01"], R524["prompt"])))
    assert bp.enumeration_wish(R524["prompt"])["by"] == "model"
    assert [p["beat"] for p in bp.sheet_problems(R524["prompt"], R524["sheet"]["beats"], TYPES, language="en")] == [1]


def test_r524_the_finished_video_is_recorded_as_not_met_with_plain_lines():
    _r524_on()
    rec = bp.record_entries(R524["prompt"], R524["plan"])
    e = next(x for x in rec if x["field"] == "enumeration")
    assert e["status"] == "adapted" and e["issues"] == ["enumeration_names_missing", "enumeration_count_contradicted"] and e["missing"] == ["Amazon", "Anthropic"] and e["said"] == [8]
    assert delivery.line(e, "en") == "You listed six companies; the video names four (missing: Amazon, Anthropic); it says eight."
    assert delivery.line(e, "es") == "Listaste seis companies; el video nombra cuatro (faltan: Amazon, Anthropic); dice ocho."
    shown = delivery.view({"status": "COMPLETE", "delivery": json.dumps([e])}, "en")
    assert shown["delivery_state"] == "adapted" and shown["delivery"][0]["title"] == "Your list"


def test_r524_a_repaired_beat_meets_the_list():
    _r524_on()
    sheet = copy.deepcopy(R524["sheet"]["beats"])
    sheet[0].update(narration="Six companies, Amazon, Apple, Google, Microsoft, OpenAI and Anthropic, signed a rare joint letter.", intent="Big number 6 with label 'companies signed'")
    assert bp.sheet_problems(R524["prompt"], sheet, TYPES, language="en") == []
    plan = copy.deepcopy(R524["plan"])
    plan["title"] = "Six tech companies warn on encryption"
    plan["beats"][0]["narration"] = sheet[0]["narration"]
    plan["beats"][0]["scene"]["props"] = {"value": "6", "label": "tech companies signed a rare joint letter"}
    e = next(x for x in bp.record_entries(R524["prompt"], plan) if x["field"] == "enumeration")
    assert e["status"] == "applied" and e["reason"] == "enumeration_met" and "issues" not in e
    assert delivery.line(e, "en") == "The video names all six companies you listed."
    plan["beats"][0]["scene"]["props"]["value"] = "8"   # the on-screen number alone still contradicts: recorded, never silently
    assert next(x for x in bp.record_entries(R524["prompt"], plan) if x["field"] == "enumeration")["issues"] == ["enumeration_count_contradicted"]


def test_r524_the_review_line_before_create():
    _r524_on()
    assert understood.lines(R524["prompt"], {}, "en", enumeration=True) == [{"code": "enumeration.list", "field": "enumeration", "kind": "noted", "source": "words",
                                                                             "line": "6 companies: Amazon, Apple, Google, Microsoft, OpenAI, Anthropic",
                                                                             "evidence": "Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic"}]
    assert understood.lines(R524["prompt"], {}, "es", enumeration=True)[0]["line"].startswith("6 companies: Amazon")
    low = {"count": 6, "noun": "companies", "names": ["Amazon", "Apple"], "evidence": "Six companies", "confidence": "low"}
    assert understood.enumeration_item(low) is None and understood.enumeration_item({**low, "confidence": "high", "evidence": ""}) is None
    long = {"count": 12, "noun": "cities", "names": [f"Somewhere{i}" for i in range(12)], "evidence": "Twelve cities", "confidence": "high"}
    assert len(understood.enumeration_item(long)["line"]) < 70


def test_every_record_line_has_english_and_spanish():
    base = {"field": "enumeration", "source": "words", "count": 4, "noun": "planets", "names": ["Mercury", "Venus", "Earth", "Mars"], "named": 3, "missing": ["Mars"], "said": [5], "added": ["Ceres"], "counted": 3}
    for issues in (["enumeration_names_missing"], ["enumeration_count_contradicted"], ["enumeration_items_added"], ["enumeration_count_not_met"],
                   ["enumeration_names_missing", "enumeration_count_contradicted", "enumeration_items_added"]):
        e = {**base, "status": "adapted", "reason": issues[0], "issues": issues}
        assert delivery.line(e, "en").startswith("You listed four planets; ") and delivery.line(e, "es").startswith("Listaste cuatro planets; ")
    for reason, names in (("enumeration_met", base["names"]), ("enumeration_count_kept", [])):
        e = {**base, "names": names, "status": "applied", "reason": reason}
        assert delivery.line(e, "en") and delivery.line(e, "es")


# ====================================================================================================== inside the existing repair rounds (the v3 director, recorded writer)
from tests.test_v3_director import Fake as _DirectorFake, env, fixture, restore_research, run   # noqa: E402,F401 - `env` and `restore_research` are autouse fixtures of the director's tests

PIONEERS = "How vaccines work. The four pioneers - Jenner, Pasteur, Salk and Sabin - should all be named."


class Fake(_DirectorFake):
    def __call__(self, system, messages, *, cache=True, **kw):
        return super().__call__(system, messages, **kw)


def test_the_enumeration_rides_in_the_existing_two_rounds_and_an_unmet_one_never_fails_the_video():
    fx = fixture("en_3min")
    fx["request"]["prompt"] = PIONEERS   # the recorded script (beat 10) names Jenner, Pasteur and Salk, not Sabin
    ai_knobs.set({k: v for k, v in ON.items() if k != "enumeration_check_on"})
    off, fake_off = run(fx, Fake(fx))
    assert not fake_off.of("s1r")   # knob off: nothing asked, as before
    ai_knobs.set(ON)
    res, fake = run(fx, Fake(fx))
    rounds = fake.of("s1r")
    assert len(rounds) == stages.MAX_ROUNDS and res["legit"] and res["plan"]["planner"] == "v3"   # two rounds, never a third; the unmet list never fails the video
    said = rounds[0]["messages"][-1]["content"]
    assert ('beat 10: brief: the brief lists four pioneers ("four pioneers - Jenner, Pasteur, Salk and Sabin"): Jenner, Pasteur, Salk, Sabin; the script names Jenner, Pasteur, Salk: '
            "in this beat name all four (add Sabin), and say four") in said
    e = next(x for x in bp.record_entries(PIONEERS, res["plan"]) if x["field"] == "enumeration")
    assert e["issues"] == ["enumeration_names_missing"] and delivery.line(e, "en") == "You listed four pioneers; the video names three (missing: Sabin)."


def test_a_writer_that_obeys_needs_one_round():
    fx = fixture("en_3min")
    fx["request"]["prompt"] = PIONEERS
    ai_knobs.set(ON)
    fixed = ("The idea is old. Jenner's first vaccine came in 1796, Pasteur's rabies vaccine in 1885, Salk's polio vaccine in 1955 and Sabin's oral one in 1961, "
             "four pioneers in all.")
    res, fake = run(fx, Fake(fx, s1r=lambda rec: {"beats": [{"n": 10, "scene_type": "timeline", "narration": fixed}]}))
    assert len(fake.of("s1r")) == 1
    e = next(x for x in bp.record_entries(PIONEERS, res["plan"]) if x["field"] == "enumeration")
    assert e["status"] == "applied" and e["reason"] == "enumeration_met"
