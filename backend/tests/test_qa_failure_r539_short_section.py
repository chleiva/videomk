"""R539 (QA failure, 4 Dec 2026, video dece3c6c): a 5-minute Spanish cartoon (cast kenji, priya, daniel; backdrop office_bright) failed in the Plan step at
`s1.sec1`: the section's script had 93 words for about 210 asked, and NO repair round ran (`V3_LENGTH_BUDGET ... rounds=0`, `V3_LADDER ... rung=extra_repair ... beats=[]`).

Why: `length_problems` names beats only through `plan.length_problem`, which says nothing under a 250-word target ("a minute and a half or less"), and a section of a
staged 5-minute video is 1.7 minutes (210 words). So the script was far under (hard: under half), yet no beat was named: the repair rounds had nothing to ask, the
degrade ladder's "one more repair round" had nothing to ask either, and the video failed at once. R255 fixed the same hole for a script far OVER its length
(`proportional_cuts`); this is the under side (`proportional_lengthens`). USD 0: the model is replaced by recorded answers."""
import json
import logging

import pytest

from common import ai_knobs
from engine import plan as plan_mod
from engine.v3 import prompts as P, stages
from engine.v3.stages import Reply

LINES = [
    "Sara empezó con cinco mil dólares y una idea sencilla.",
    "Vendió máquinas de fax durante siete años antes de lanzar Spanx.",
    "Su padre celebraba cada fracaso en la cena familiar.",
    "Spanx vendió cuatro millones de dólares en su primer año.",
    "Dante pregunta cómo consiguió su primer cliente importante.",
    "Ella llamó en frío a Neiman Marcus, como con los faxes.",
    "Escribió su propia patente y pagó poco a un abogado.",
    "Un buen producto no basta si nadie sabe que existe.",
    "Dante asiente: vender es la habilidad que más pesa al principio de todo, siempre.",
]   # 93 words, like the failed section


def section_beats():
    return [{"narration": line, "scene_type": "image", "intent": f"momento {i + 1}"} for i, line in enumerate(LINES)]


def sheet_of(beats):
    return {"legit": True, "sources_used": [], "beats": beats}   # the answer of one section of a staged video


def words(beats):
    return sum(len(str(b.get("narration") or "").split()) for b in beats if not b.get("pause"))


def make_run(chat):
    case = P.Case(look="real", language="es")   # the length rules do not depend on the look: a plain case keeps the test about the length alone
    run = stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=case, language="es", minutes=5.0)
    run.language = "es"
    return run


@pytest.fixture(autouse=True)
def qa_knobs():
    """The QA knobs of the failed video that the length rules read (its request carried them)."""
    ai_knobs.set({"sourcing_v2_on": True, "degrade_ladder_on": True, "ai_repair_as_new_request": True})
    yield
    ai_knobs.set({})


SECTION = stages.Unit(minutes=1.7, section={"idx": 0, "n": 3, "title": "El arranque", "goal": "", "key_points": [], "outline": ""}, tag=".sec1")


def run_section(answers, log):
    it = iter(answers)

    def chat(system, messages, **kw):
        log.append({"system": system, "messages": messages, "kw": kw})
        return Reply(next(it), {"cost_usd": 0.01, "tokens_in": 10, "tokens_out": 10})
    run = make_run(chat)
    return stages.write_beat_sheet(run, SECTION), run


def test_the_failed_sections_numbers_target_about_210_and_93_written_is_under_half():
    run = make_run(lambda *a, **k: None)
    target = plan_mod.expected_words(1.7, run.slots, "es", *run.own_sound_for(1.7))
    assert 195 <= target <= 215 and target < 250   # under the 250-word floor of plan.length_problem: the v2 rule names no beat
    assert words(section_beats()) == 93 and words(section_beats()) < stages.SHORT_HARD * target
    assert plan_mod.length_problem({"beats": [{"narration": b["narration"]} for b in section_beats()]}, 1.7, run.slots, "es") is None


def test_a_section_far_under_its_length_names_beats_so_a_repair_round_can_run():
    run = make_run(lambda *a, **k: None)
    problems = stages.length_problems(run, SECTION, section_beats())
    named = [p["beat"] for p in problems if p["beat"] is not None]
    assert any(p["hard"] and p["beat"] is None for p in problems)
    assert all(p.get("share") for p in problems if p["beat"] is not None)   # requests of a round, never counted as failing beats (HARD_SHARE): the total and the ladder decide
    assert named == list(range(2, 10))   # the opening line of the video (beat 1 of the first section) is not asked to change; the section is not the last, so its last beat is
    first = next(p for p in problems if p["beat"] == 2)
    assert "far under its length" in first["error"] and "lengthen it to about" in first["error"]
    goal = int(first["error"].split("lengthen it to about ")[1].split()[0])
    assert 20 <= goal <= plan_mod.MAX_BEAT_WORDS


def test_the_failed_case_now_runs_the_repair_round_and_a_good_patch_delivers_the_section(caplog):
    beats = section_beats()
    more = " Lo cuenta con datos claros y con ejemplos concretos de su propia historia."   # 13 words more for each named beat: 93 + 8 x 13 = 197 of about 210
    longer = {"beats": [{"n": i + 1, "narration": beats[i]["narration"] + more} for i in range(1, 9)]}
    log = []
    with caplog.at_level(logging.WARNING):
        res, run = run_section([json.dumps(sheet_of(beats)), json.dumps(longer)], log)
    assert len(log) == 2 and res.rounds == 1   # before R539: 1 call, rounds=0, V3Failure
    assert "far under its length" in log[1]["messages"][-1]["content"]
    assert words(res.sheet["beats"]) >= stages.SHORT_HARD * 210 and not [p for p in res.problems if p["hard"]]
    assert res.sheet["beats"][0]["narration"] == beats[0]["narration"]


def test_when_the_writer_ignores_every_round_the_ladder_extra_round_is_really_asked_then_it_fails_refunded():
    beats = section_beats()
    log = []
    with pytest.raises(stages.V3Failure, match="extra repair round") as e:
        run_section([json.dumps(sheet_of(beats))] + [json.dumps({"beats": []})] * 3, log)
    assert getattr(e.value, "v3_ladder", None)
    assert len(log) == 4   # the first answer, two repair rounds and the ladder's one extra round (before R539: only the first answer)


def test_a_script_over_its_length_keeps_the_r255_cuts_and_a_normal_under_length_names_nothing_new():
    run = make_run(lambda *a, **k: None)
    near = [dict(b, narration=b["narration"] + " Y lo explica con calma.") for b in section_beats()] * 2   # about 0.9 of the target: not hard, nothing to name
    problems = stages.length_problems(run, SECTION, near)
    assert not [p for p in problems if p["hard"]] and not [p for p in problems if "far under" in p["error"]]


# ---------------------------------------------------------------------------------------------- the card said "You were not charged." twice
FAILED_ROW = {"video_id": "dece3c6c-bf0b-56c0-b86c-702a2d34a973", "status": "FAILED", "failure_code": "V3Failure", "failure_sig": "6f10f8e44065", "failed_at": "1796404088",
              "failed_stage": "planning", "failed_state": "Plan", "plan_checkpoint": "generation/v2/dece3c6c-bf0b-56c0-b86c-702a2d34a973/v3_checkpoint.json",
              "credits_charged": "22", "refunded": True, "prompt": "Entrepreneurs explain their formula on how they made the first million",
              "request_json": json.dumps({"options": {"aspect": "16:9", "target_minutes": 5.0, "look": "cartoon"}})}


@pytest.mark.parametrize("loc", ["en", "es"])
def test_the_card_of_the_failed_video_says_not_charged_once_the_apps_line_from_charged(monkeypatch, loc):
    from common import failure_kinds, i18n, recovery
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    card = recovery.card_fields(FAILED_ROW, loc)
    assert card["charged"] is False and card["retry_kind"] == "continue"   # the apps write "You weren't charged." from `charged`
    assert card["user_message"] == i18n.t("fail.continue", loc)            # before R539: the same text plus "You were not charged." -> said twice on the card
    assert i18n.t("fail.not_charged", loc) not in card["user_message"]
    alone = failure_kinds.message(FAILED_ROW, failure_kinds.verdict(FAILED_ROW), loc)   # the sentence on its own (no `charged` beside it) still says it
    assert alone.endswith(i18n.t("fail.not_charged", loc))


def test_a_charged_card_never_says_not_charged_either_way(monkeypatch):
    from common import recovery
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    card = recovery.card_fields({**FAILED_ROW, "refunded": False}, "en")
    assert card["charged"] is True and "not charged" not in card["user_message"]
