"""AI flow slice 9 (docs/FACT_CHECK_COVERAGE_R461.md "Slice 9"; owner decision 6): the fact check on EVERY scene, the own-media rule, the finder in every narration language,
a specific also on screen, assertions, and the claims that could not be checked named in the delivery record. Knob `grounding_all_beats_on` (OFF: byte for byte as before).

Deterministic: the scenarios' answers are stubs; the real answers of 4 calls (scripts/fact_check_cost_capture.py, USD 0.0138) are replayed strictly. No model, USD 0.00."""
import copy
import json
import logging
import os
import re

import pytest

from common import ai_knobs, delivery, plans
from engine import quality
from engine.v3 import small
from tests import fact_check_s9_scenarios as S
from tests import test_v3_director as TD
from tests.test_v3_director import Fake, env, restore_research  # noqa: F401  (fixtures)

HERE = os.path.dirname(__file__)
LIVE = json.load(open(os.path.join(HERE, "fixtures", "fact_check_s9", "live_calls.json"), encoding="utf-8"))


@pytest.fixture(autouse=True)
def knobs_off():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


class Pair:
    def __init__(self, flag=None, rewrite=None):
        self.flag, self.rewrite, self._flag, self._rewrite = [], [], flag, rewrite

    def ask_flag(self, system, user, schema, max_tokens):
        self.flag.append((system, user))
        return json.dumps(self._flag(user)) if self._flag else "{}"

    def ask_rewrite(self, system, user, schema, max_tokens):
        self.rewrite.append(user)
        return json.dumps(self._rewrite(user)) if self._rewrite else "{}"


def all_unsupported(user):
    out = []
    for block in re.split(r"\n\n(?=Beat \d+\n)", user):
        m = re.match(r"Beat (\d+)\n", block)
        if m:
            out.append({"beat": int(m.group(1)), "verdicts": ["unsupported"] * (len(re.findall(r"\d+\) \[", block)))})
    return {"beats": out}


def check(plan, pair, **kw):
    kw.setdefault("request", "How vaccines work")
    return small.grounding_check_and_rewrite(plan, [S.NOTES], pair.ask_flag, pair.ask_rewrite, brief="", review_claims=False, **kw)


# ============================================================================= 0. knob off: byte for byte the check of before (recorded scenarios, golden written on the old code)
def test_knob_off_every_recorded_scenario_is_byte_identical():
    golden = json.load(open(S.GOLDEN, encoding="utf-8"))["scenarios"]
    logging.disable(logging.WARNING)
    try:
        for name in S.scenarios():
            got = json.loads(json.dumps(S.run_one(name), sort_keys=True))
            assert got == golden[name], name
    finally:
        logging.disable(logging.NOTSET)
    assert plans.KNOBS["grounding_all_beats_on"][:2] == (False, "bool") and quality.all_beats_on() is False


# ============================================================================= 1. every scene, no silent cap
def test_every_beat_is_checked_and_what_no_call_saw_is_named():
    pair = Pair(flag=lambda u: {"beats": []})
    plan = {"beats": [{"narration": f"In this city {1000 + 7 * i} people queued for the new vaccine that morning. The line went round the block and nobody left."} for i in range(150)]}
    g = check(plan, pair, s9=True, language="en")
    assert len(pair.flag) == quality.MAX_BATCHES and g["checked"] == 140 and g["coverage"] == "all"          # (beat 141 says "1980", which the notes hold: no candidate)
    assert g["unchecked"] == 9 and [c["beat"] for c in g["unchecked_claims"]] == list(range(142, 151)) and g["unchecked_claims"][0]["text"] == "1987 people"
    ai_knobs.set({"grounding_all_beats_on": True})
    assert check({"beats": plan["beats"][:30]}, Pair(flag=lambda u: {"beats": []}))["coverage"] == "all"   # the knob turns it on


# ============================================================================= 2. a specific also on screen is checked (question 4)
def stat_plan():
    return {"beats": [{"narration": "Vaccines save lives every year. About 900 million doses are given each year worldwide, a huge effort.",
                       "scene": {"type": "stat", "props": {"value": "900 million", "label": "doses a year"}}}]}


def test_on_screen_specifics_are_checked_never_cut_from_the_narration_alone_and_listed():
    off = check(stat_plan(), Pair(flag=all_unsupported), s9=False)
    assert off["skipped_on_screen"] == 1 and off["flag_calls"] == 0                                    # before: never seen
    pair = Pair(flag=all_unsupported, rewrite=lambda u: {"beats": [{"beat": 1, "text": "Vaccines save lives."}]})
    plan = stat_plan()
    g = check(plan, pair, s9=True, language="en")
    assert pair.flag[0][1].endswith("[number, also on screen] 900") and pair.flag[0][0] == small.FLAG_SYSTEM_S9
    assert g["on_screen_checked"] == 1 and pair.rewrite == [] and plan["beats"][0]["narration"] == stat_plan()["beats"][0]["narration"]   # narration and screen still agree
    assert g["unverified"] == [{"beat": 1, "kind": "number", "text": "900", "action": "kept", "on_screen": True}] and g["kept_unverified"] == 1


# ============================================================================= 3. assertions without a number or a name (question 2)
def test_a_cure_or_a_record_stated_as_fact_is_a_candidate_and_is_rewritten_when_unsupported():
    plan = {"beats": [{"narration": "Garlic has been eaten for a long time in many kitchens around the world. It cures the common cold."}]}
    assert check(copy.deepcopy(plan), Pair(flag=all_unsupported), s9=False)["candidates"] == 0       # before: never shown to the model
    pair = Pair(flag=all_unsupported, rewrite=lambda u: {"beats": [{"beat": 1, "text": "Garlic has been eaten for a long time in many kitchens around the world."}]})
    g = check(plan, pair, s9=True, language="en")
    assert g["assertions"] == 1 and "[assertion] It cures the common cold." in pair.flag[0][1] and g["repaired"] == 1 and "cures" not in plan["beats"][0]["narration"]
    for lang, text in (("es", "El ajo cura el resfriado."), ("fr", "Le Mont Blanc est le plus haut du monde."), ("de", "Das ist der höchste Berg der Welt."), ("pt", "O alho cura a gripe."),
                       ("it", "Questo rimedio è scientificamente provato."), ("nl", "Dit middel is wetenschappelijk bewezen."), ("pl", "To jest naukowo udowodnione."), ("fi", "Se on tieteellisesti todistettu.")):
        assert quality.assertion_candidate(text, lang), (lang, text)
    for text in ("Vaccines teach the body to fight.", "What causes rain? Warm air rises.", "The first step is to wash your hands."):
        assert quality.assertion_candidate(text, "en") is None, text


# ============================================================================= 4. the finder in every narration language (question 3)
@pytest.mark.parametrize("lang,text,numbers,names", [
    ("de", "Im Jahr 1989 fiel die Berliner Mauer, nach 28 Jahren. Am 3. Oktober 1990 kam die Einheit, sagte Helmut Kohl. Das Wasser war kalt.", ["1989", "28 Jahren", "1990"], ["Berliner Mauer", "Helmut Kohl"]),
    ("fr", "En 1969, Neil Armstrong marcha sur la Lune en Juillet. Il avait 38 ans.", ["1969", "38 ans"], ["Neil Armstrong", "Lune"]),
    ("it", "Nel 1492 Cristoforo Colombo partì a Agosto con 3 navi e 90 uomini.", ["1492", "90"], ["Cristoforo Colombo"]),
    ("pt", "Em 1500 Pedro Álvares Cabral chegou com 13 navios em Abril.", ["1500", "13"], ["Pedro Álvares Cabral"]),
    ("nl", "In 1953 overleden 1836 mensen bij de Watersnoodramp in Februari.", ["1953", "1836 mensen"], ["Watersnoodramp"]),
    ("pl", "W 1989 roku Lech Wałęsa wygrał. Minęło 5 lat.", ["1989", "5 lat"], ["Lech Wałęsa"]),
    ("fi", "Vuonna 1917 Suomi itsenäistyi. Kesti 3 vuotta ja Tammikuu oli kylmä.", ["1917", "3 vuotta"], ["Suomi"]),
    ("ko", "1950년에 전쟁이 시작되었고 3년 동안 계속되었다.", ["1950 년", "3 년"], []),
])
def test_the_finder_reads_the_seven_other_languages(lang, text, numbers, names):
    assert quality.number_candidates_lang(text, lang) == numbers
    assert quality.entity_candidates_lang(text, lang) == names


def test_the_finder_of_english_and_spanish_is_the_old_one():
    for text in ("In 1969 Neil Armstrong walked on the Moon with 2 others.", "En 1492 Cristóbal Colón llegó con 90 hombres en Octubre."):
        assert quality.number_candidates_lang(text, "en") == quality.number_candidates(text)
        assert quality.entity_candidates_lang(text, "es") == quality.entity_candidates(text)


# ============================================================================= 5. own media (question 1)
MATERIAL = ["Grandma Rosa at her 90th birthday in Porto, 2019", "Rosa and Joaquim on the beach at Foz do Douro"]


def own_plan():
    return {"beats": [{"narration": "This is Grandma Rosa, laughing at her party in Porto. Everyone came to sing."},
                      {"narration": "She married Joaquim Silva in 1958 and they ran a bakery for 41 years. The bread was famous."}]}


def test_own_media_is_checked_against_the_creators_material_and_what_it_gives_is_listed_as_theirs():
    pair = Pair(flag=all_unsupported, rewrite=lambda u: {"beats": []})
    plan = own_plan()
    g = check(plan, pair, request="A video for Grandma Rosa", s9=True, language="en", own=True, material=MATERIAL)
    sent = pair.flag[0][1]
    assert "THE CREATOR'S OWN MATERIAL" in sent and "Porto" in sent and "Beat 1\n" not in sent                   # beat 1 holds only what the material gives: nothing to ask
    assert [c["text"] for c in g["from_material"]] == ["Grandma Rosa", "Rosa", "Porto"] or {c["text"] for c in g["from_material"]} >= {"Porto"}
    asked = re.findall(r"\d+\) \[\w+\] ([^;\n]+)", sent)
    assert set(asked) >= {"1958", "41 years"}                                                                     # what the writer added IS checked
    assert {r["text"] for r in g["unverified"]} >= {"1958", "41 years"}                                            # no usable rewrite: degraded by code and recorded


def test_through_the_director_own_media_was_skipped_and_is_now_checked(env):  # noqa: F811
    fx, photos = TD.photo_fixture()
    seen = []
    fake = lambda: Fake(fx, grounding=lambda rec: seen.append(rec) or {"beats": []}, grounding_rewrite=lambda rec: {"beats": []})   # noqa: E731
    res, _ = TD.run(fx, fake(), photos=photos)
    assert "grounding" not in res["research"] and not seen                                                        # knob off: skipped, as before
    ai_knobs.set({"grounding_all_beats_on": True})
    res, _ = TD.run(fx, fake(), photos=photos)
    g = res["research"]["grounding"]
    assert g["coverage"] == "all"
    rec = delivery.from_request({"media": photos}, res["plan"], res["research"])
    assert not [e for e in rec if e.get("reason") == "fact_check_own_media"]                                     # no longer "facts were not checked: your own story"


# ============================================================================= 6. the delivery record names the claims (information only)
def test_the_record_names_what_could_not_be_checked_in_plain_english_and_spanish():
    g = {"coverage": "all", "unchecked_claims": [{"beat": 9, "text": "1,200 people"}], "from_material": [{"text": "Porto"}]}
    plan = {"beats": [{"narration": "x"}], "unverified_claims": [{"text": "900 million", "action": "kept", "on_screen": True}, {"text": "1796", "action": "sentence_dropped"},
                                                                  {"text": "Harold Finch", "action": "kept"}, {"text": "4,312 patients", "action": "kept"}]}
    rec = delivery.from_request({}, plan, {"grounding": g})
    assert [e["field"] for e in rec] == ["facts.unverified", "facts.material"] and all(e["status"] == "not_checked" for e in rec)
    item = {"status": "COMPLETE", "delivery": delivery.dumps(rec)}
    en, es = delivery.view(item, "en"), delivery.view(item, "es")
    assert en["delivery"][0]["line"] == "We could not check 4 facts: “900 million”, “Harold Finch”, “4,312 patients” and 1 more."
    assert es["delivery"][0]["line"] == "No pudimos comprobar 4 datos: “900 million”, “Harold Finch”, “4,312 patients” y 1 más."
    assert en["delivery"][1]["line"] == "From your material, not checked against other sources: “Porto”." and es["delivery"][1]["title"] == "Datos"
    assert en["delivery_state"] == "as_asked" == es["delivery_state"]                                             # information only: still "Made as you asked"
    one = {"status": "COMPLETE", "delivery": delivery.dumps([delivery._entry("facts.unverified", "not_checked", reason="claims_not_checked", n=1, claims=["1796"])])}   # noqa: SLF001
    assert delivery.view(one, "en")["delivery"][0]["line"] == "We could not check 1 fact: “1796”."
    assert delivery.view(one, "es")["delivery"][0]["line"] == "No pudimos comprobar 1 dato: “1796”."
    assert delivery.from_request({}, {"beats": [{"narration": "x"}]}, {"grounding": {"coverage": "all", "unverified": []}}) == []   # all checked, all fine: nothing to say


def test_knob_off_records_stay_as_before():
    plan = {"beats": [{"narration": "x"}], "unverified_claims": [{"text": "1796", "action": "kept"}]}
    assert delivery.from_request({}, plan, {"grounding": {"unchecked": 0}}) == [{"field": "facts.unverified", "status": "not_checked", "reason": "claims_unverified", "n": 1}]


# ============================================================================= 7. the real calls, replayed strictly; the measured cost (R358)
def test_the_captured_real_calls_replay_to_the_same_result():
    assert LIVE["spend"]["calls"] <= 6 and LIVE["spend"]["usd"] <= 0.40
    fx = os.path.join(HERE, "fixtures", "v3")
    for run in LIVE["runs"]:
        answers = [c["answer"] for c in run["calls"]]
        if run["plan"] == "worst_14":
            vac = json.load(open(os.path.join(fx, "live_en_3min_plan.json"), encoding="utf-8"))
            plan = {**vac, "beats": [{**b, "narration": b["narration"] + f" A {1931 + 3 * k} study by Dr. Harold Finch{'ley' * (k % 2)} followed {2113 + 97 * k} patients."} for k, b in enumerate(vac["beats"][:14])]}
        elif run["plan"] == "dense_mix":
            vac = json.load(open(os.path.join(fx, "live_en_3min_plan.json"), encoding="utf-8"))
            light = json.load(open(os.path.join(fx, "live_wp7_en_lighthouse_3min.plan.json"), encoding="utf-8"))
            plan = {**vac, "beats": vac["beats"][:9] + light["beats"]}
        else:
            plan = json.load(open(os.path.join(fx, run["plan"]), encoding="utf-8"))
        notes = run["notes"] if run["plan"] not in ("worst_14", "dense_mix") else next(r["notes"] for r in LIVE["runs"] if r["plan"] == "live_en_3min_plan.json")
        it = iter(answers)
        g = small.grounding_check_and_rewrite(copy.deepcopy(plan), [notes], lambda *a: next(it), lambda *a: next(it), request=run.get("request") or {
            "live_wp7_es_vacunas_916_whiteboard.plan.json": "Cómo funcionan las vacunas", "live_wp7_en_lighthouse_3min.plan.json": "How a lighthouse works"}.get(run["plan"], "How vaccines teach your body to fight a disease"),
            brief="", review_claims=False, s9=True, language=run["language"])
        assert {k: v for k, v in g.items()} == run["stats"], run["plan"]
    worst = next(r for r in LIVE["runs"] if r["plan"] == "worst_14")
    assert worst["stats"]["flagged"] == 14 and worst["stats"]["repaired"] == 14                                    # every invented study was caught and rewritten


def test_the_cost_line_and_its_guard():
    import scripts.margin_report as mr
    flags = [c["cost_usd"] for r in LIVE["runs"] for c in r["calls"] if c["stage"] == "grounding_flag"]
    rew = [c["cost_usd"] for r in LIVE["runs"] for c in r["calls"] if c["stage"] == "grounding_rewrite"]
    m = mr.C_GROUND_MEASURED
    assert (m["calls"], m["flag_min"], m["flag_max"], m["rewrite_14"]) == (len(flags) + len(rew), round(min(flags), 7), round(max(flags), 7), round(max(rew), 6))
    worst_per_min = (max(flags) + max(rew)) / 14 * m["beats_per_min"]
    assert abs(m["worst_per_14_beats"] - (max(flags) + max(rew))) < 1e-6 and worst_per_min < mr.C_GROUND_PER_MIN_MAX < 0.05 * mr.USD_PER_CREDIT + 1e-12
    assert "c_ground" in mr.PROJECTION
    from tests.test_margin_report_r358 import row
    assert mr.analyse([row(), row()])["c_ground"]["verdict"] == "no data" and "knob grounding_all_beats_on off" in mr.render(mr.analyse([row()]), None)
    rows = [row(c_ground=0.002 * (i + 1), duration_s=180) for i in range(10)] + [row(c_ground=0.5, status="FAILED")] + [row() for _ in range(5)]
    d = mr.analyse(rows)["c_ground"]
    assert d["n"] == 10 and d["of"] == 15 and abs(d["p90_per_min"] - 0.018 / 3) < 1e-9 and d["verdict"] == "ok"
    assert "FACT CHECK ON EVERY SCENE (c_ground" in mr.render(mr.analyse(rows), None)
    assert mr.analyse([row(c_ground=0.03, duration_s=60)] * 10)["c_ground"]["verdict"] == "OVER: needs a price"
    stages = {"grounding_flag": {"cost_usd": 0.0006}, "grounding_flag+retry": {"cost_usd": 0.0001}, "grounding_rewrite": {"cost_usd": 0.0125}, "s1": {"cost_usd": 0.06}}
    assert quality.ground_cost(stages) == 0.0132 and quality.ground_cost(None) == 0.0
