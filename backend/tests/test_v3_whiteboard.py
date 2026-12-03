"""WP4 of Engine v3: the whiteboard look (engine/v3/whiteboard.py, docs/ENGINE_V3_WHITEBOARD.md).

Deterministic: no model, no network, USD 0.00. The model's answers are RECORDED (the director answers of the QA run of 2026-11-28 in tests/fixtures/whiteboard_plans, and scripted replies) and played back through the same
`chat` seam the real calls use; v2's own review (whiteboard_policy.review) is run on the same plans with the same recorded answer, so the two planners are compared on identical input."""
import ast
import contextlib
import copy
import io
import json
import os
import re
import sys
from typing import Any, Dict, List

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")

from engine import llm, whiteboard_policy as wp  # noqa: E402
from engine.scenes.elements import whiteboard as wbe  # noqa: E402
from engine.v3 import hooks, prompts as P, stages, whiteboard as v3w  # noqa: E402
from engine.v3.stages import Reply  # noqa: E402
from engine.whiteboard import score  # noqa: E402
from tests.test_v3_director import env as v3_env, restore_research, run as run_director  # noqa: E402,F401  (autouse fixtures: the look flags on; the director run)

HERE = os.path.dirname(__file__)


@pytest.fixture(autouse=True)
def _picks_as_recorded(monkeypatch):
    """R417: these tests score and review the RECORDED boards (a label guard that turns a recorded river into a boxed label changes the item count they assert on): the picks are as they were."""
    monkeypatch.setenv("WB_LABEL_GUARD", "0")


PLANS = os.path.join(HERE, "fixtures", "whiteboard_plans")
REVIEW_COST = os.path.join(PLANS, "review_cost_qa_2026-11-28.json")
NAMES = ("p3_fr_sel", "p4_de_zins", "p5_it_mutuo", "p7_nl_batterij")
LIVE = os.path.join(HERE, "fixtures", "v3", "whiteboard_live_1min.record.json")


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.delenv("WB_MEND", raising=False)
    monkeypatch.delenv("WB_MEND_COUNT", raising=False)
    monkeypatch.delenv("WB_SEARCH", raising=False)


def qa(name: str):
    d = json.load(open(REVIEW_COST, encoding="utf-8"))[name]
    return copy.deepcopy(d["plan"]), d


def policy(d: Dict[str, Any]) -> wp.Policy:
    return wp.Policy(True, "asked", aspect=d["aspect"])


class Scripted:
    """The model of the score loop: replays `answers` in order (then an empty `{"beats": []}`), keeps every request."""

    def __init__(self, *answers: Any) -> None:
        self.answers, self.requests = list(answers), []

    def __call__(self, system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        self.requests.append(dict(system=system, messages=copy.deepcopy(messages), schema=schema, model=model, effort=effort, thinking=thinking, max_tokens=max_tokens))
        out = self.answers.pop(0) if self.answers else {"beats": []}
        if isinstance(out, Exception):
            raise out
        return Reply(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False), {"model": model, "cost_usd": 0.01, "tokens_in": 100, "tokens_out": 50, "stop_reason": "end_turn"})


def v3_review(plan, d, chat, sessions=None):
    ledger = stages.Ledger()
    with contextlib.redirect_stdout(io.StringIO()):
        notes = v3w.review(plan, policy(d), stages.Calls(chat, ledger), "en", sessions)
    return notes, ledger


def v2_review(plan, d, answer):
    with contextlib.redirect_stdout(io.StringIO()):
        return wp.review(plan, policy(d), (lambda s, u, max_tokens=None: answer) if answer is not None else None, "en")


_CACHE: Dict[Any, Any] = {}


def model_free(name: str):
    """The plan as v2 ships it when no model rewrite is available: every model-free repair, no director call (computed once: the mend step takes seconds)."""
    if ("free", name) not in _CACHE:
        p, d = qa(name)
        v2_review(p, d, None)
        _CACHE[("free", name)] = (p, d)
    p, d = _CACHE[("free", name)]
    return copy.deepcopy(p), d


def v2_shipped(name: str):
    """The plan after v2's review with the recorded director answer (computed once)."""
    if ("v2", name) not in _CACHE:
        p, d = qa(name)
        v2_review(p, d, d["director_answer"])
        _CACHE[("v2", name)] = (p, d)
    p, d = _CACHE[("v2", name)]
    return copy.deepcopy(p), d


def failing(plan: Dict[str, Any], d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The boards the model would be asked about: they still fail after v2's model-free repairs for a reason only the director can mend."""
    p = copy.deepcopy(plan)
    scores = score.score_plan(p, d["aspect"])
    with contextlib.redirect_stdout(io.StringIO()):
        scores = wp._repair(p, policy(d), scores, {}, [], mend_too=True)
    return [s for s in scores if not s["ok"] and s.get("needs_director")]


# ---------------------------------------------------------------------------------------------- the same answers give the same boards as v2 (the score comparison)
@pytest.mark.parametrize("name", NAMES)
def test_with_the_same_recorded_model_answer_v3_ships_the_same_boards_and_score_as_v2(name):
    p2, d = v2_shipped(name)
    p3 = qa(name)[0]
    chat = Scripted(d["director_answer"])
    v3_review(p3, d, chat)
    assert p3["beats"] == p2["beats"]
    a, b = p2["whiteboard"]["score"], p3["whiteboard"]["score"]
    for k in ("boards", "failed", "items_per_board", "solid_per_board", "coverage", "pen_busy", "overlaps", "off_board", "crossed", "collisions"):
        assert a[k] == b[k], (name, k)
    assert b["first"] == a["first"] and b["planner"] == "v3"


def test_score_pass_rates_v2_and_v3_over_the_four_recorded_plans_are_equal_and_better_than_before_the_review():
    first = final2 = final3 = boards = 0
    for name in NAMES:
        p2, d = v2_shipped(name)
        p3 = qa(name)[0]
        v3_review(p3, d, Scripted(d["director_answer"]))
        first += p2["whiteboard"]["score"]["first"]["failed"]
        final2 += p2["whiteboard"]["score"]["failed"]
        final3 += p3["whiteboard"]["score"]["failed"]
        boards += p3["whiteboard"]["score"]["boards"]
    assert (first, final2, final3, boards) == (10, 2, 2, 19)   # 10 of 19 boards fail as written, 2 of 19 after the review, in both planners


@pytest.mark.parametrize("name", NAMES)
def test_the_loop_only_sends_the_boards_that_fail_and_only_for_what_a_model_can_mend(name):
    p, d = qa(name)
    asked = {s["board"]: s for s in failing(p, d)}
    chat = Scripted(d["director_answer"])
    v3_review(p, d, chat)
    first = chat.requests[0]
    msg = first["messages"][-1]["content"]
    sent = {int(x) for x in re.findall(r"^BOARD (\d+)", msg, re.M)}
    assert sent == set(asked), name
    for s in asked.values():                    # each failing board comes with its complaints and its beats' final narration, and nothing of a passing board
        assert all(c in msg for c in s["complaints"])
    every = {s["board"] for s in score.score_plan(qa(name)[0], d["aspect"])}
    passing = every - set(asked)
    assert not [b for b in passing if re.search(rf"^BOARD {b}\b", msg, re.M)]
    assert first["model"] == llm.PRIMARY_MODEL and first["effort"] == "medium" and first["schema"] is None and first["max_tokens"] == wp.director_budget(len(asked))


def test_a_plan_whose_boards_all_pass_makes_no_model_call():
    p, d = v2_shipped("p3_fr_sel")
    assert p["whiteboard"]["score"]["failed"] == 0
    chat = Scripted()
    notes, ledger = v3_review(p, d, chat)
    assert chat.requests == [] and ledger.total == 0 and not any("written again" in n for n in notes)


# ---------------------------------------------------------------------------------------------- the loop: rounds, conversation, fallbacks
def test_at_most_two_rounds_then_v2s_own_final_repair_for_what_still_fails():
    p, d = qa("p7_nl_batterij")
    chat = Scripted()                                     # the model never mends anything
    v3_review(p, d, chat)
    assert len(chat.requests) == 2                        # two rounds, never a third
    v2, _ = model_free("p7_nl_batterij")
    assert p["beats"] == v2["beats"]                      # a board the rounds did not mend is exactly what v2 ships for it
    assert p["whiteboard"]["score"]["failed"] == v2["whiteboard"]["score"]["failed"] > 0
    assert [r["round"] for r in p["whiteboard"]["score"]["patch_rounds"]] == [1, 2]


def test_the_second_round_continues_the_same_conversation_and_names_what_happened():
    p, d = qa("p7_nl_batterij")
    chat = Scripted()
    v3_review(p, d, chat)
    one, two = chat.requests
    assert one["system"] == two["system"] and one["system"].startswith("You draw the boards")
    assert two["messages"][: len(one["messages"])] == one["messages"] and two["messages"][len(one["messages"])]["role"] == "assistant"
    assert two["messages"][-1]["role"] == "user" and "Nothing in your last answer could be used" in two["messages"][-1]["content"]


def test_a_rewrite_that_scores_worse_is_not_kept():
    p, d = qa("p3_fr_sel")
    ask = failing(p, d)
    assert ask
    n = ask[0]["beats"][0]
    thin = {"beats": [{"beat": n, "board": "new", "items": [{"id": "x", "write": "Tasso", "zone": "centre", "size": "l", "say": "tasso"}]}]}
    chat = Scripted(thin, thin)
    v3_review(p, d, chat)
    info = p["whiteboard"]["score"]
    assert info["patch_rounds"][0]["kept"] == "first"
    if len(chat.requests) > 1:
        assert "scored no better" in chat.requests[1]["messages"][-1]["content"]
    v2, _ = model_free("p3_fr_sel")
    assert p["beats"] == v2["beats"]


def test_an_answer_that_is_not_json_is_asked_for_once_more_then_the_boards_stand_as_v2_leaves_them():
    p, d = qa("p3_fr_sel")
    chat = Scripted("sorry, I cannot do that", "still not json")
    notes, _ = v3_review(p, d, chat)
    assert len(chat.requests) == 2 and "could not be read as JSON" in chat.requests[1]["messages"][-1]["content"]
    v2, _ = model_free("p3_fr_sel")
    assert p["beats"] == v2["beats"] and any("could not be read" in n for n in notes)


def test_a_failing_model_call_never_fails_the_plan():
    p, d = qa("p4_de_zins")
    notes, _ = v3_review(p, d, Scripted(RuntimeError("throttled")))
    v2, _ = model_free("p4_de_zins")
    assert p["beats"] == v2["beats"] and p["whiteboard"]["score"]["error"].startswith("RuntimeError")


def test_the_conversation_of_the_board_pass_is_used_only_while_its_beats_are_unchanged():
    p, d = qa("p3_fr_sel")
    beats = p["beats"]
    system = P.board_pass_system(d["aspect"], "    x: y")
    mine = v3w.BoardSession(system, [{"role": "user", "content": "beats to draw"}, {"role": "assistant", "content": "{}"}], {i + 1: str(b.get("narration") or "") for i, b in enumerate(beats)})
    assert mine.usable(p)
    changed = copy.deepcopy(p)
    changed["beats"][1]["narration"] += " (rewritten by the grounding check)"
    assert not mine.usable(changed) and not v3w.BoardSession(system, mine.messages, mine.narrations, staged=True).usable(p)
    chat = Scripted(d["director_answer"])
    v3_review(p, d, chat, [mine])
    assert chat.requests[0]["messages"][:2] == mine.messages and chat.requests[0]["system"] == system     # continued
    q, _ = qa("p3_fr_sel")
    q["beats"][1]["narration"] += " x"
    chat = Scripted(d["director_answer"])
    v3_review(q, d, chat, [mine])
    assert len(chat.requests[0]["messages"]) == 1 and chat.requests[0]["system"].startswith("You draw the boards") and chat.requests[0]["system"] != system   # a fresh conversation, same prompt


# ---------------------------------------------------------------------------------------------- density: v3's boards are never denser than the sanitizer's limits and the prompt keeps v2's numbers
def _beat_limits(plan: Dict[str, Any]) -> None:
    for b in plan["beats"]:
        if b["scene"]["type"] != "whiteboard":
            continue
        items = b["scene"]["props"].get("items") or []
        assert len(items) <= wbe.MAX_ITEMS + 3                                           # keep_busy may add emphasis marks above the 20 the model may write (it is called with max_items=20, never past it)
        assert sum(1 for it in items if it.get("draw") or it.get("write") or it.get("chart")) <= wbe.MAX_SOLID


@pytest.mark.parametrize("name", NAMES)
def test_no_board_has_more_items_than_v2s_density_limits_and_none_is_thinner_than_v2s(name):
    p2, d = v2_shipped(name)
    p3 = qa(name)[0]
    v3_review(p3, d, Scripted(d["director_answer"]))
    _beat_limits(p3)
    a, b = score.score_plan(p2, d["aspect"]), score.score_plan(p3, d["aspect"])
    assert [s["items"] for s in b] == [s["items"] for s in a] and [s["solid"] for s in b] == [s["solid"] for s in a]
    assert all(s["items"] <= 2 * wbe.MAX_ITEMS for s in b)


def test_the_saved_v2_plans_and_boards_are_inside_the_limits_the_v3_loop_holds_to():
    for f in ("es_vacuna_916_r2.json", "fr_sea_salt_r2.json", "vaccine_es_916_qa_2026-11-28.json"):
        _beat_limits(json.load(open(os.path.join(PLANS, f), encoding="utf-8")))


NUMBERS = ("8 to 12 drawings and written phrases", "about 15 to 20 seconds", "7 to 10 items", "never more than 9 drawings and texts", "4 or 5 drawings or written phrases (never fewer than 3)",
           "at least 7 of its 9 zones", "about every 3 or 4 words", "never more than 5 words pass with nothing finishing", "4th to 6th word", "at least 3 words after the previous item's",
           "about 4 words for a drawing", "1 or 2 words for an arrow", "1 or 2 marks", "at most 4 lines of 1 to 3 words", "size l (m when two share", "three when they are short", "1 to 3 words, tool pen",
           "never across a third", "size l or xl", "underlined twice", "ONE drawing or text per zone", "Drawing ids, by group")


@pytest.mark.parametrize("aspect", ["16:9", "9:16"])
def test_the_v3_board_prompt_keeps_every_number_the_score_checks_that_v2s_prompt_has(aspect):
    ours = P.board_pass_system(aspect, "    people: person_standing")
    theirs = wp.Policy(True, "asked", aspect=aspect).prompt_block()      # a test may read v2's text; v3's code never does (test_planner_switch)
    for phrase in NUMBERS:
        assert phrase in theirs, phrase                                    # the list is v2's own
        assert phrase in ours, phrase
    assert len(ours.split("Drawing ids, by group:")[0]) <= len(theirs.split("Drawing ids, by group:")[0])   # and it is no longer than v2's block (the lists of drawing ids aside)


# ---------------------------------------------------------------------------------------------- hooks and the director
def test_the_review_hook_is_v2s_review_without_a_model_seam_and_v3s_loop_with_one():
    p, d = qa("p5_it_mutuo")
    seen = []
    with contextlib.redirect_stdout(io.StringIO()):
        hooks.whiteboard_review(copy.deepcopy(p), policy(d), lambda s, u, max_tokens=None: seen.append(s) or d["director_answer"], "it")
    assert len(seen) == 1 and seen[0].startswith("You repair the boards")     # v2's one rewrite
    chat = Scripted(d["director_answer"])
    with contextlib.redirect_stdout(io.StringIO()):
        hooks.whiteboard_review(p, policy(d), lambda *a, **k: pytest.fail("v3 does not use the v2 callable"), "it", calls=stages.Calls(chat, stages.Ledger()), sessions=[])
    assert chat.requests and chat.requests[0]["system"].startswith("You draw the boards")


def test_the_director_runs_the_board_pass_then_patches_in_the_same_conversation():
    res, fake = run_director("whiteboard_1min")
    boards, patches = fake.of("board"), fake.of("boardr")
    assert len(boards) == 1 and boards[0]["model"] == llm.PRIMARY_MODEL and boards[0]["effort"] == "medium" and boards[0]["schema"] is None
    assert 1 <= len(patches) <= 2 and all(c["effort"] == "medium" and c["model"] == llm.PRIMARY_MODEL and c["schema"] is None for c in patches)
    assert patches[0]["system"] == boards[0]["system"] and patches[0]["messages"][0] == boards[0]["messages"][0] and len(patches[0]["messages"]) == 3
    assert res["plan"]["planner"] == "v3" and res["plan"]["whiteboard"]["score"]["planner"] == "v3"
    stages_cost = res["research"]["v3"]["stages"]
    assert "s2.board" in stages_cost and "s2r.board.fix1" in stages_cost and not [k for k in stages_cost if k.startswith("s2r.board.fix") and int(k[-1]) > 2]


def test_the_cartoon_look_keeps_the_presenter_board_path_with_no_score_loop():
    res, fake = run_director("cartoon_2min")
    assert not fake.of("boardr") and "whiteboard" not in res["plan"] or res["plan"]["whiteboard"]["decision"] == "no"


def test_the_v3_whiteboard_module_never_uses_the_v2_prompt_text():
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "v3", "whiteboard.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"REVIEW_SYSTEM", "prompt_block", "_NEW_LINE", "CLASSIFY_SYSTEM", "SYSTEM_PROMPT"}


# ---------------------------------------------------------------------------------------------- the plan of the live QA run (plan only), replayed
@pytest.mark.skipif(not os.path.exists(LIVE), reason="the live plan-only run has not been recorded yet (scripts/v3_whiteboard_plan_only.py)")
def test_the_recorded_live_whiteboard_run_replays_offline_to_the_same_plan():
    rec = json.load(open(LIVE, encoding="utf-8"))
    plan = json.load(open(LIVE.replace(".record.json", ".plan.json"), encoding="utf-8"))
    chats = list(rec["chat"])

    def chat(system, messages, **kw):
        r = chats.pop(0)
        return Reply(r["text"], r["meta"])
    from engine import research
    from engine.v3 import director as v3
    research.gather_notes = lambda topic, **k: (rec["notes"], rec["sources"])
    small, big = list(rec["ask_small"]), list(rec["ask_big"])
    from tests.test_v3_director import TRACKS
    res = v3.direct(rec["request"]["prompt"], minutes=rec["request"]["minutes"], options=rec["request"]["options"], language=rec["request"]["language"], music_tracks=TRACKS, chat=chat,
                    ask_small=lambda s, u, n=120: small.pop(0) if small else "", ask_big=lambda s, u, **k: big.pop(0) if big else "{}")
    assert not chats and res["plan"]["planner"] == "v3" and "v3_fallback" not in res["research"]
    assert [b["scene"] for b in res["plan"]["beats"]] == [b["scene"] for b in plan["beats"]]
    assert res["plan"]["whiteboard"]["score"]["failed"] == plan["whiteboard"]["score"]["failed"]
    sc = score.summary(score.score_plan(plan, "9:16"))
    assert sc["boards"] >= 3 and sc["not_laid_out"] == 0
