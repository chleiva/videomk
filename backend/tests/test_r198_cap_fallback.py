"""R198 (docs/COST_CAP_AND_FALLBACK_2026-11-29.md): the length-aware cost cap, research that a v3 -> v2 fallback does not pay for twice, and the cartoon look's board answers that v3 could not read.

Deterministic: no model, no network, USD 0.00 (moto for the Videos table, recorded shapes for the model's answers)."""
import copy
import json
from decimal import Decimal
from typing import Any, Dict, List

import pytest

from engine import costs, research, researcher
from engine.handlers import plan_handler
from engine.v3 import prompts as P, stages
from engine.v3.stages import Reply
from tests import test_v3_director as T
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

USER = "u1"


def row(video_id: str, minutes: Any = None, **more: Any) -> Dict[str, Any]:
    out = {"video_id": video_id, "user_id": USER, "status": "ASSETS_CREATION", **more}
    if minutes is not None:
        out["request_json"] = json.dumps({"options": {"target_minutes": minutes, "aspect": "16:9", "resolution": "1080p"}, "library_media": []})
    return out


@pytest.fixture(autouse=True)
def fresh_lengths():
    for book in (costs._LENGTHS, costs._BASIS, costs._ALERTED, costs._HARD_NOTED, costs._LOSS_NOTED, costs._RENDER_KNOWN):
        book.clear()
    yield
    for book in (costs._LENGTHS, costs._BASIS, costs._ALERTED, costs._HARD_NOTED, costs._LOSS_NOTED, costs._RENDER_KNOWN):
        book.clear()


# ---------------------------------------------------------------------------------------------- 1. the cap
@pytest.mark.parametrize("minutes,cap", [(0.25, 1.5), (1, 1.5), (3, 1.5), (5, 1.5), (7.5, 1.5), (8, 1.6), (10, 2.0), (12, 2.4), (30, 6.0), (600, 6.0)])
def test_the_cap_is_the_floor_up_to_seven_and_a_half_minutes_then_grows_by_the_allowance_up_to_the_ceiling(minutes, cap):
    assert costs.cap_for(minutes) == pytest.approx(cap)


@pytest.mark.parametrize("bad", [None, 0, -3, "x", float("nan"), [], {}])
def test_an_unknown_or_nonsense_length_gets_the_floor(bad):
    assert costs.cap_for(bad) == costs.MAX_COST_USD == 1.5


def test_the_settings_move_the_floor_the_allowance_and_the_ceiling(monkeypatch):
    monkeypatch.setattr(costs, "MAX_COST_PER_MIN_USD", 0.0)   # 0: the old flat cap for every length
    assert costs.cap_for(12) == 1.5
    monkeypatch.setattr(costs, "MAX_COST_PER_MIN_USD", 0.5)
    monkeypatch.setattr(costs, "MAX_COST_CEILING_USD", 4.0)
    assert costs.cap_for(3) == 1.5 and costs.cap_for(6) == 3.0 and costs.cap_for(12) == 4.0
    monkeypatch.setattr(costs, "MAX_COST_USD", 5.0)           # a floor above the ceiling is never cut down by it
    assert costs.cap_for(12) == 5.0 and costs.cap_for(1) == 5.0


def test_a_twelve_minute_video_may_spend_past_the_old_flat_cap_and_its_soft_threshold_only_alerts(aws):
    """R199: the R198 formula (2.40 for 12 minutes) is now the SOFT threshold: crossing it records `cost_alert` and never stops the video (the hard cap, 4.80, does: tests/test_r199_cost_alarm.py)."""
    aws.Table("Videos").put_item(Item=row("long", 12))
    for _ in range(3):
        costs.add_cost("long", 0.5, part="script")     # 1.50 in all: the old cap
    assert costs.add_cost("long", 0.9, part="speech") == pytest.approx(2.4)
    assert "cost_alert" not in aws.Table("Videos").get_item(Key={"video_id": "long"})["Item"]   # at 2.40 exactly: not past it
    assert costs.add_cost("long", 0.01, part="stock") == pytest.approx(2.41)                      # past it: goes on
    assert aws.Table("Videos").get_item(Key={"video_id": "long"})["Item"]["cost_alert"]["threshold"] == Decimal("2.4")


def test_a_three_minute_video_keeps_the_flat_soft_threshold_and_is_stopped_at_the_hard_floor(aws):
    aws.Table("Videos").put_item(Item=row("short", 3))
    costs.add_cost("short", 1.4)
    costs.add_cost("short", 0.1)
    assert costs.add_cost("short", 0.01) == pytest.approx(1.51)   # past 1.50: an alert, not a stop
    assert aws.Table("Videos").get_item(Key={"video_id": "short"})["Item"]["cost_alert"]["threshold"] == Decimal("1.5")
    costs.add_cost("short", 1.48)
    with pytest.raises(costs.CostHardCapExceeded) as e:
        costs.add_cost("short", 0.02)
    assert "$3.00" in str(e.value)


def test_the_resume_of_the_failed_12_minute_video_can_finish_its_beats_now(aws):
    """The QA video of 29 November: cost_usd 1.49973 when it failed at the Beats step, 18 of 85 beats without speech (about USD 0.06 to pay)."""
    aws.Table("Videos").put_item(Item=row("qa59", 12, cost_usd=Decimal("1.49973"), c_speech=Decimal("0.34095"), recovery_base_usd=Decimal("1.49973")))
    for _ in range(18):
        costs.add_cost("qa59", 0.0033, part="speech")   # what the 18 missing beats cost, one by one
    assert float(aws.Table("Videos").get_item(Key={"video_id": "qa59"})["Item"]["cost_usd"]) == pytest.approx(1.49973 + 18 * 0.0033)
    flat = row("qa59-old", 3, cost_usd=Decimal("1.49973"))   # the same row asked as 3 minutes: past 1.50 it alerts (R199) and goes on; only the hard cap (3.00) stops it
    aws.Table("Videos").put_item(Item=flat)
    assert costs.add_cost("qa59-old", 0.0033, part="speech") > 1.5


@pytest.mark.parametrize("item", [row("u1"), row("u2", request_json="not json at all"), {**row("u3"), "request_json": json.dumps({"options": {"target_minutes": "twelve"}})},
                                  {**row("u4"), "request_json": json.dumps({"options": {"target_minutes": True}})}, {**row("u5"), "request_json": json.dumps([1, 2])}])
def test_a_row_that_does_not_say_its_length_gets_the_floors(aws, item):
    aws.Table("Videos").put_item(Item=item)
    costs.add_cost(item["video_id"], 2.99)
    with pytest.raises(costs.CostHardCapExceeded):   # the hard floor, 3.00
        costs.add_cost(item["video_id"], 0.02)


def test_a_video_with_no_row_at_all_gets_the_floor_and_the_failure_to_read_is_not_remembered(aws, monkeypatch):
    assert costs.requested_minutes("nobody") is None and "nobody" in costs._LENGTHS   # the row exists nowhere: "no length" is an answer
    costs._LENGTHS.clear()

    class Broken:
        def Table(self, name):
            raise RuntimeError("dynamodb is having a day")
    monkeypatch.setattr(costs.boto3, "resource", lambda *a, **k: Broken())
    assert costs.requested_minutes("flaky") is None and "flaky" not in costs._LENGTHS   # not remembered: the next call reads again
    assert costs.cap_for(costs.requested_minutes("flaky")) == 1.5


def test_the_length_is_read_only_when_the_floor_refuses_and_then_once_per_video(aws, monkeypatch):
    aws.Table("Videos").put_item(Item=row("once", 12))
    gets = []
    real = costs.boto3.resource

    def counting(*a, **k):
        res = real(*a, **k)

        class Wrap:
            def Table(self, n):
                t = res.Table(n)
                orig = t.get_item
                t.get_item = lambda **kw: (gets.append(1), orig(**kw))[1]
                return t
        return Wrap()
    monkeypatch.setattr(costs.boto3, "resource", counting)
    costs.add_cost("once", 0.1)
    costs.add_cost("once", 0.1)
    assert gets == []                       # under the value of one credit (0.278): no extra call at all
    costs.add_cost("once", 1.0)             # past it: the whole row is looked at once (R199: its total cost, the length, what it was sold for), then remembered
    costs.add_cost("once", 0.4)
    costs.add_cost("once", 0.3)
    assert len(gets) == 3
    costs.add_cost("once", 0.3)             # 2.3
    costs.add_cost("once", 0.1)             # 2.4: not past the soft threshold of 2.40
    assert len(gets) == 3
    costs.add_cost("once", 0.1)             # 2.5: past it -> the alert is recorded (one more read, for the planner and the look), once
    costs.add_cost("once", 0.1)
    assert len(gets) == 4


def test_an_edit_budget_is_not_length_aware(aws, monkeypatch):
    aws.Table("Videos").put_item(Item=row("ed", 12))
    costs.add_cost("ed", 1.4, field="cost_r2")
    with pytest.raises(costs.CostCapExceeded):
        costs.add_cost("ed", 0.2, field="cost_r2")


# ---------------------------------------------------------------------------------------------- 2. the cartoon look's board answers (the research memo of the v3 to v2 fallback went with planner v2, R210; the checkpoint has its own tests in test_v3_director.py)
def board_sheet(n: int = 8):
    beats = [{"narration": f"Hola amigos, hoy {k} cosas: un sol, una nube y un corazon.", "scene_type": "presenter", "intent": f"Saludo {k}", "speaker": ["fox", "priya", "bear"][k % 3]} for k in range(n)]
    items = [[{"id": "t", "write": "Hola", "zone": "top", "size": "l", "say": "amigos"}, {"id": "s", "draw": "sun", "zone": "top-right", "size": "l", "say": "sol"},
              {"id": "c", "draw": "cloud", "zone": "right", "size": "l", "say": "nube"}, {"id": "h", "draw": "heart", "zone": "left", "size": "l", "say": "corazon"},
              {"id": "m", "mark": "circle", "on": "h", "color": "red", "say": "corazon"}] for _ in range(n)]
    return {"beats": beats}, items


ENVELOPES = {
    "beats/n/props/board": lambda rows, items: {"beats": [{"n": i + 1, "scene_type": "presenter", "props": {"board": {"items": it}}} for i, it in enumerate(items)]},
    "bare list": lambda rows, items: [{"n": i + 1, "scene_type": "presenter", "props": {"board": {"items": it}}} for i, it in enumerate(items)],
    "fenced bare list": lambda rows, items: "```json\n" + json.dumps([{"n": i + 1, "props": {"board": {"items": it}}} for i, it in enumerate(items)]) + "\n```",
    "beat/items": lambda rows, items: {"beats": [{"beat": i + 1, "items": it} for i, it in enumerate(items)]},
    "n/board dict": lambda rows, items: {"beats": [{"n": i + 1, "board": {"items": it}} for i, it in enumerate(items)]},
    "props.items without board": lambda rows, items: {"beats": [{"n": i + 1, "scene_type": "presenter", "props": {"items": it}} for i, it in enumerate(items)]},
    "dict by beat number": lambda rows, items: {str(i + 1): {"board": {"items": it}} for i, it in enumerate(items)},
    "number as text": lambda rows, items: {"beats": [{"n": str(i + 1), "props": {"board": {"items": it}}} for i, it in enumerate(items)]},
    "boards key": lambda rows, items: {"boards": [{"n": i + 1, "items": it} for i, it in enumerate(items)]},
    "scenes key": lambda rows, items: {"scenes": [{"n": i + 1, "scene_type": "presenter", "props": {"board": {"items": it}}} for i, it in enumerate(items)]},
    "no numbers at all, in order": lambda rows, items: {"beats": [{"items": it} for it in items]},
    "items only, in a list of lists": lambda rows, items: items,
}


def cartoon_run(answer):
    def chat(system, messages, **kw):
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return Reply(text, {"cost_usd": 0.01, "tokens_in": 10, "tokens_out": 10})
    case = P.Case(look="cartoon", cast=("fox", "priya", "bear"), conversation=True, board=True, language="es")
    return stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=case, language="es", minutes=1.5)


@pytest.mark.parametrize("name", list(ENVELOPES))
def test_every_envelope_a_model_may_give_a_cartoon_board_answer_is_read_without_a_repair_round(name):
    """The first live run of the cartoon look with boards (QA, 2026-11-29, a 12-minute staged video) failed with "8 of 8 scenes have no usable props after 2 round(s)": the props call for a
    presenter's board has no schema and its prompt names no answer envelope, and only {"beats": [{"n"|"beat", "props"|"items"}]} was read; a bare list, a dict by number, `props.items` ... were all "no board"."""
    sheet, items = board_sheet()
    run = cartoon_run(ENVELOPES[name](sheet["beats"], items))
    from engine import presenter_policy as pp
    with pp.scope(pp.Policy(True, "asked", character="fox", asked=True, language="es")):
        good, problems, rounds = stages.free_props(run, stages.Unit(minutes=1.5, tag=".sec1"), sheet, list(range(8)), P.props_system(["presenter"], run.case), ".board")
    assert (len(good), problems, rounds) == (8, [], 0), (name, problems[:1])
    assert all(p["board"]["items"] for p in good.values())


def test_an_answer_with_no_usable_board_in_it_is_asked_twice_more_and_then_each_board_gets_a_written_title(monkeypatch):
    """R210: this was the failure of 29 November ("8 of 8 scenes have no usable props after 2 round(s)", then planner v2 rescued the video). Nothing rescues it now, so after the two repair rounds
    each unusable board gets ONE written title from its own narration (deterministic) and the section goes on."""
    sheet, _ = board_sheet()
    unit = stages.Unit(minutes=1.5, tag=".sec1")
    run = cartoon_run({"beats": [{"n": k + 1, "scene_type": "presenter", "props": {"board": {"items": [{"id": "x", "fly": "away"}]}}} for k in range(8)]})
    from engine import presenter_policy as pp
    with pp.scope(pp.Policy(True, "asked", character="fox", asked=True, language="es")):
        props, problems, rounds = stages.write_props(run, unit, sheet)
        assert rounds == 2 and problems == [] and all(p and len(p["board"]["items"]) == 1 for p in props)
        monkeypatch.setattr(stages, "write_beat_sheet", lambda r, u: stages.SheetResult(sheet={"legit": True, **sheet}, problems=[], rounds=0, messages=[], system=""))
        out_sheet, out_props, info = stages.write_unit(run, unit)   # no V3Failure any more
    assert len(out_props) == 8 and run.calls.ledger.events["board_salvaged"] == 16   # (write_props above, and write_unit again)


def test_the_reader_takes_the_beats_it_was_asked_for_and_ignores_the_rest():
    rows = stages.board_rows(json.dumps({"beats": [{"n": 2, "items": [{"id": "a", "write": "x"}]}, {"n": 9, "items": []}]}), [2, 3])
    assert set(rows) == {2, 9}
    with pytest.raises(ValueError):
        stages.board_rows("no json here at all", [1])
    assert stages.board_rows(json.dumps({"beats": []}), [1]) == {}
