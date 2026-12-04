"""R317 (docs/BOARD_SCENES_ANY_VIDEO_R317.md): a hand-drawn board is a valid scene of a general video, behind the knob `board_scenes_in_any_video`.

Deterministic: no model, no network, USD 0.00. The model's answers are a hand-written fixture about an invented, neutral topic (how tides work: tests/fixtures/board_scenes), played back
through the `chat` seam of the v3 director. The renders are local stills (draft size) with the three drawing packages of tests/fixtures/whiteboard."""
import copy
import hashlib
import json
import os
import threading
from typing import Any, Dict, List

import numpy as np
import pytest

os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")   # sun, plant_sprout, piggy_bank (as tests/test_el_whiteboard.py)

from common import ai_knobs, plans  # noqa: E402
from engine import art_direction, board_scenes, library, plan as plan_mod, research, whiteboard_policy as wp  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.v3 import director as v3, prompts as P, stages  # noqa: E402
from engine.v3.prompts import menu as menu_mod, whiteboard as wb_prompt  # noqa: E402
from engine.v3.stages import Reply  # noqa: E402
from engine.whiteboard import board as bd  # noqa: E402

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures")
TRACKS = library.clean_catalog(json.load(open(os.path.join(FIX, "v3_prompts", "music_catalog.json"), encoding="utf-8")))
BOARD_BEATS = [4, 5, 9]


def fixture() -> Dict[str, Any]:
    return json.load(open(os.path.join(FIX, "board_scenes", "mixed_tides_2min.json"), encoding="utf-8"))


class Fake:
    """The model, replaying the fixture. `over[kind]` = callable(record) -> dict, text or Exception."""

    def __init__(self, fx: Dict[str, Any], **over: Any) -> None:
        self.fx, self.over, self.calls, self.lock = fx, over, [], threading.Lock()

    @staticmethod
    def kind(rec: Dict[str, Any]) -> str:
        s, last = rec["system"], rec["messages"][-1]["content"]
        for key, k in (("Three small decisions", "s0"), ("background music", "music"), ("moving background", "background")):
            if key in s:
                return k
        if rec["thinking"] == "off":
            return "small"
        if s.startswith("You fill in the PROPS"):
            return "s2r" if len(rec["messages"]) > 1 or "failed checks" in last else "s2"
        if s.startswith("You draw the"):
            return "boardr" if len(rec["messages"]) > 1 or "could not be used" in last or "failed a check" in last else "board"
        return "s1r" if len(rec["messages"]) > 1 or "failed checks" in last else "s1"

    def __call__(self, system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        rec = dict(system=system, messages=copy.deepcopy(messages), schema=schema, thinking=thinking, max_tokens=max_tokens, user=messages[0]["content"])
        rec["kind"] = kind = self.kind(rec)
        with self.lock:
            self.calls.append(rec)
        if kind in self.over:
            out = self.over[kind](rec)
        elif kind == "s0":
            out = {"language": "en", "variant": "", "skills": ["explainer-education"], "visual": False}
        elif kind == "music":
            out = {"track": TRACKS[0]["id"]}
        elif kind in ("s1", "s2", "board"):
            out = self.fx[kind][0] if kind != "board" else self.fx["board"]
        elif kind in ("s1r", "s2r", "boardr"):
            out = {"beats": []}
        else:
            out = "{}"
        if isinstance(out, Exception):
            raise out
        return Reply(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False),
                     {"model": model, "cost_usd": 0.01, "tokens_in": 1000, "tokens_out": 500, "cache_read_tokens": 0, "cache_write_tokens": 0, "stop_reason": "end_turn"})

    def of(self, kind: str) -> List[Dict[str, Any]]:
        return [c for c in self.calls if c["kind"] == kind]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    for k in ("PRESENTERS", "VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
        monkeypatch.setenv(k, "0")
    from engine.whiteboard import library as wb_library
    monkeypatch.setattr(wb_library, "search", lambda name, k=1, embed=None: [])
    monkeypatch.setattr(research, "gather_notes", lambda topic, **k: (fixture()["notes"], [{"title": "Tide", "url": "https://en.wikipedia.org/wiki/Tide", "publisher": "Wikipedia"}]))
    ai_knobs.set({board_scenes.KNOB: True})
    yield
    ai_knobs.set(None)


def run(fx=None, fake=None, **kw):
    fx = fx or fixture()
    fake = fake or Fake(fx)
    req = fx["request"]
    res = v3.direct(req["prompt"], minutes=req["minutes"], options=req.get("options"), language="en", music_tracks=TRACKS, chat=fake,
                    ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}", **kw)
    return res, fake


def types_of(plan):
    return [b["scene"]["type"] for b in plan["beats"]]


# ---------------------------------------------------------------------------------------------- the knob, the menu, the enum
def test_the_knob_is_a_plans_knob_default_on_and_travels_with_the_ai_knobs():
    assert plans.KNOBS[board_scenes.KNOB][:2] == (True, "bool")
    assert ai_knobs.from_config({board_scenes.KNOB: True}) == {board_scenes.KNOB: True} and ai_knobs.from_config({board_scenes.KNOB: False}) == {}
    ai_knobs.set(None)
    assert not board_scenes.knob_on()   # a request without the field (an older video, an edit, a script): off


def test_the_menu_has_the_board_entry_only_when_the_case_says_so_and_it_is_one_line_like_the_others():
    plain = P.allowed_scene_types(P.Case())
    with_board = P.allowed_scene_types(P.Case(board_scenes=True))
    assert "whiteboard" not in plain
    assert [t for t in with_board if t != "whiteboard"] == plain and with_board.index("whiteboard") == with_board.index("timeline") + 1
    a, b = P.scene_menu(P.Case()), P.scene_menu(P.Case(board_scenes=True))
    line = "- whiteboard: " + menu_mod.BOARD_SCENE["whiteboard"]
    assert b.replace(line + "\n", "") == a and a.count("whiteboard") == 0   # the ONLY difference is the one entry: no rule list, no change to the intro
    longest = max(len(v) for v in {**menu_mod.PLAIN, **menu_mod.SPECIAL, **menu_mod.CARTOON}.values())
    assert len(menu_mod.BOARD_SCENE["whiteboard"]) <= longest
    assert not any(w in line.lower() for w in ("cartoon", "character", "mascot", "animal", "presenter"))
    # the looks that are one look keep their menus, and a short video keeps the short-form menu
    assert P.allowed_scene_types(P.Case(look="whiteboard", board_scenes=True)) == ["whiteboard"]
    assert "whiteboard" not in P.allowed_scene_types(P.Case(look="cartoon", board_scenes=True))
    assert "whiteboard" not in P.allowed_scene_types(P.Case(short=True, board_scenes=True))


def test_offered_needs_the_knob_the_switch_a_real_look_a_minute_and_no_own_media(monkeypatch):
    ok = dict(look="real", minutes=2.0)
    assert board_scenes.offered(**ok)
    assert not board_scenes.offered(**ok, on=False)
    for bad in (dict(look="whiteboard"), dict(look="cartoon"), dict(minutes=0.75), dict(own=True), dict(deck=True), dict(speakers=True)):
        assert not board_scenes.offered(**{**ok, **bad}), bad
    ai_knobs.set(None)
    assert not board_scenes.offered(**ok)
    ai_knobs.set({board_scenes.KNOB: True})
    monkeypatch.setenv("WHITEBOARD", "0")
    assert not board_scenes.offered(**ok)


def test_the_schema_enum_has_the_board_only_with_the_knob():
    res, fake = run()
    enum = fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"]
    assert "whiteboard" in enum and enum == P.allowed_scene_types(P.Case(board_scenes=True))
    assert "- whiteboard: a hand-drawn board" in fake.of("s1")[0]["system"]
    ai_knobs.set(None)
    fx = fixture()
    for b in fx["s1"][0]["beats"]:
        if b["scene_type"] == "whiteboard":
            b["scene_type"] = "diagram"
    fake = Fake(fx)
    try:
        run(fx, fake)
    except Exception:  # noqa: BLE001 - the fixture has no props for these diagrams: only the request matters here
        pass
    s1 = fake.of("s1")[0]
    assert "whiteboard" not in s1["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"] and "whiteboard" not in s1["system"] and not fake.of("board")


# ---------------------------------------------------------------------------------------------- the limits
def test_cap_is_a_quarter_of_the_beats_two_a_minute_and_twelve_at_most():
    assert board_scenes.cap(5, 3.0) == 0                      # too few beats: no board
    assert board_scenes.cap(8, 1.0) == 2 and board_scenes.cap(12, 2.0) == 3 and board_scenes.cap(19, 3.0) == 4
    assert board_scenes.cap(60, 10.0) == board_scenes.MAX_BEATS == 12
    assert board_scenes.cap(40, 1.0) == 2                     # a short section of a long video: by the minute


def test_excess_names_the_opening_a_long_run_a_close_second_board_a_pause_and_what_is_over_the_share():
    W, o = "whiteboard", "image"
    ex = lambda types, **k: board_scenes.excess(types, minutes=k.pop("minutes", 3.0), **k)   # noqa: E731
    assert ex([W, o, o, o, o, o, o, o]) == {0: "opening"} and ex([W, o, o, o, o, o, o, o], first=False) == {}
    assert ex([o, W, W, W, W, o, o, o, o, o, o, o, o, o, o, o, o, o, o, o]) == {4: "run"}
    assert ex([o, W, W, o, W, o, o, o, o, o, o, o, o, o, o, o]) == {4: "gap"} and ex([o, W, W, o, o, W, o, o, o, o, o, o, o, o, o, o]) == {}
    assert ex([o, W, o, o, o, o, o, o], pauses=[False, True] + [False] * 6) == {1: "pause"}
    assert ex([o, W, W, o, o, W, W, o, o, W, W, o], minutes=2.0) == {6: "share", 9: "share", 10: "share"}   # 12 beats: 3 board beats
    assert ex([o, W, W, o, o]) == {1: "share", 2: "share"}    # under MIN_VIDEO_BEATS


def test_what_is_over_the_limits_is_a_repair_request_and_then_demoted_by_code():
    beats = [{"scene_type": t, "narration": "x"} for t in ["whiteboard", "image", "whiteboard", "whiteboard", "whiteboard", "whiteboard", "image", "image", "image", "image", "image", "image"]]
    probs = board_scenes.sheet_problems(beats, 2.0)
    assert [(p["beat"], p["field"], p["hard"]) for p in probs] == [(1, "scene_type", False), (6, "scene_type", False)]
    assert "beat 1 is never a board" in probs[0]["error"] and "in a row" in probs[1]["error"] and all("choose" in p["error"] for p in probs)
    sheet = {"beats": copy.deepcopy(beats)}
    assert board_scenes.settle_sheet(sheet, 2.0, P.allowed_scene_types(P.Case(board_scenes=True))) == [0, 5]
    assert [b["scene_type"] for b in sheet["beats"]][:6] == ["diagram", "image", "whiteboard", "whiteboard", "whiteboard", "diagram"]
    three = {"beats": [{"scene_type": "whiteboard"} for _ in range(3)]}
    board_scenes.demote(three, [0, 1, 2], ["diagram", "bullets", "image"])
    assert [b["scene_type"] for b in three["beats"]] == ["diagram", "bullets", "diagram"]   # never three of the same in a row
    assert board_scenes.fallback_type(0, ["image", "title"]) == "title"


def test_the_writer_is_asked_once_and_code_settles_what_it_leaves(monkeypatch):
    fx = fixture()
    for n in (1, 6):   # beat 1 a board, and a run of three (4, 5, 6)
        fx["s1"][0]["beats"][n - 1]["scene_type"] = "whiteboard"
    fx["s2"][0]["beats"] = [e for e in fx["s2"][0]["beats"] if e["n"] not in (1, 6)]
    fx["board"]["beats"] += [{"beat": 6, "board": "same", "items": [{"id": "w", "write": "harbour wall", "zone": "bottom", "say": "wall"}]}]
    res, fake = run(fx)
    plan = res["plan"]
    asked = fake.of("s1r")[0]["messages"][-1]["content"]
    assert "beat 1: scene_type: beat 1 is never a board" in asked and "too many board beats" in asked   # 12 beats: at most 3 board beats; beat 9 is the fourth
    assert types_of(plan)[0] != "whiteboard" and types_of(plan).count("whiteboard") <= board_scenes.cap(12, 2.0)
    assert res["research"]["v3"]["events"].get("board_scene_demoted") == 2
    assert res["legit"]


# ---------------------------------------------------------------------------------------------- the director: a mixed video
def test_a_general_video_keeps_the_boards_the_planner_chose_and_stays_a_general_video():
    res, fake = run()
    plan = res["plan"]
    assert res["legit"] and [i + 1 for i, t in enumerate(types_of(plan)) if t == "whiteboard"] == BOARD_BEATS
    assert plan["theme"] == "midnight"                                               # no theme flip: the paper is the board scenes' own background
    wbrec = plan["whiteboard"]
    assert wbrec["decision"] == "no" and wbrec["board_scenes"] is True and wbrec["scenes"]["written"] == 3 and wbrec["scenes"]["kept"] == 3 and wbrec["scenes"]["boards"] == 2
    assert plan["look"]["applied"] == "real" and plan["look"]["ok"] and plan["look"]["repaired"] == 0 and plan["look"]["families"].get("whiteboard", 0) > 0
    assert plan["beats"][4]["scene"]["props"].get("board") == "same" and "board" not in plan["beats"][3]["scene"]["props"] and "board" not in plan["beats"][8]["scene"]["props"]
    assert "score" in wbrec                                                          # the same score check as a whiteboard video's boards
    assert not any("scene replaced" in w or "whiteboard twice in a row" in w for w in res["warnings"]), res["warnings"]
    # ONE board pass, with the scenes' own two paragraphs and nothing about a whole whiteboard video
    board = fake.of("board")
    assert len(board) == 1 and board[0]["system"].startswith(wb_prompt.ROLE_SCENES) and wb_prompt.BOARDS_SCENES in board[0]["system"]
    assert "LAST beat" not in board[0]["system"] and "ends the video" not in board[0]["system"] and wb_prompt.RULES in board[0]["system"] and wb_prompt.ITEMS in board[0]["system"]
    assert all(f"Beat {n} |" in board[0]["user"] for n in BOARD_BEATS) and "Beat 3 |" not in board[0]["user"]
    assert all("whiteboard" not in c["system"] and "Beat 4 |" not in c["user"] for c in fake.of("s2"))   # the props stage never sees the board beats
    assert set(res["research"]["v3"]["stages"]) >= {"s1", "s2.board"}


def test_a_board_step_that_fails_falls_back_beat_by_beat_and_the_video_is_made():
    def props(rec):
        if "Beat 4 |" not in rec["user"]:
            return fixture()["s2"][0]
        return {"beats": [{"n": 4, "scene_type": "diagram", "props": {"title": "The moon pulls", "nodes": [{"id": "a", "label": "moon"}, {"id": "b", "label": "gravity"}, {"id": "c", "label": "water"}], "edges": [["a", "b"], ["b", "c"]]}},
                          {"n": 5, "scene_type": "bullets", "props": {"heading": "Two bulges", "items": ["far side", "high tide", "low tide"]}},
                          {"n": 9, "scene_type": "diagram", "props": {"title": "Spring tides", "nodes": [{"id": "a", "label": "sun"}, {"id": "b", "label": "moon"}, {"id": "c", "label": "earth"}], "edges": [["a", "b"], ["b", "c"]]}}]}
    res, fake = run(fake=Fake(fixture(), board=lambda rec: RuntimeError("the board step is down"), s2=props))
    plan = res["plan"]
    assert res["legit"] and "whiteboard" not in types_of(plan)
    assert [types_of(plan)[n - 1] for n in BOARD_BEATS] == ["diagram", "bullets", "diagram"]
    ev = res["research"]["v3"]["events"]
    assert ev.get("board_scene_pass_failed") == 1 and ev.get("board_scene_fallback") == 3
    assert plan["whiteboard"]["scenes"] == {"written": 0, "kept": 0} and plan["theme"] == "midnight"
    assert not any("scene replaced" in w for w in res["warnings"]), res["warnings"]


def test_one_board_nobody_can_use_falls_back_alone_and_even_a_failed_fallback_is_only_a_card():
    def board(rec):
        out = fixture()["board"]
        out["beats"] = [r for r in out["beats"] if r["beat"] != 9] + [{"beat": 9, "board": "new", "items": [{"id": "x", "connect": "arrow", "from": "a", "to": "b"}]}]
        return out
    res, fake = run(fake=Fake(fixture(), board=board))   # the fallback props request gets no answer for beat 9 either (the fixture has none)
    plan = res["plan"]
    assert res["legit"] and [i + 1 for i, t in enumerate(types_of(plan)) if t == "whiteboard"] == [4, 5]
    assert types_of(plan)[8] in ("title", "diagram", "bullets") and res["research"]["v3"]["events"].get("board_scene_fallback") == 1
    assert plan["whiteboard"]["scenes"]["kept"] == 2 and plan["whiteboard"]["scenes"]["boards"] == 1


def test_the_finished_plan_is_checked_again_and_the_last_step_never_raises(monkeypatch):
    res, _ = run()
    plan = copy.deepcopy(res["plan"])
    plan["beats"] = plan["beats"][3:]                         # beats were cut: the board is now the first beat
    changed = board_scenes.enforce_plan(plan, 2.0)
    assert changed and types_of(plan)[0] != "whiteboard" and all(b["scene"]["type"] in plan_mod.SCENE_TYPES for b in plan["beats"])
    plan = copy.deepcopy(res["plan"])
    monkeypatch.setattr(wp, "settle", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    pol = wp.Policy(False, "direction:footage", scenes=True)
    warns = board_scenes.finish(plan, pol, 2.0)
    assert "whiteboard" not in types_of(plan) and plan["whiteboard"]["scenes"]["kept"] == 0 and "error" in plan["whiteboard"]["scenes"] and warns


def test_a_board_with_a_hard_defect_becomes_a_normal_scene(monkeypatch):
    from engine.whiteboard import score
    res, _ = run()
    plan = copy.deepcopy(res["plan"])
    real = score.score_plan
    monkeypatch.setattr(score, "score_plan", lambda p, aspect="16:9": [{**s, "ok": s["board"] != 2, "overlaps": [] if s["board"] != 2 else [["a", "b"]]} for s in real(p, aspect)])
    assert board_scenes.drop_defective(plan, "16:9") == [8]
    assert types_of(plan)[8] in ("bullets", "title") and types_of(plan)[3] == "whiteboard"


def test_the_policy_scope_lets_a_board_through_only_for_such_a_video():
    raw = {"legit": True, "title": "t", "beats": [{"narration": "The moon pulls the water towards itself every single day.", "scene": {"type": "whiteboard", "props": {"items": [{"id": "a", "write": "moon", "zone": "top"}]}}}]}
    with wp.scope(wp.Policy(False, "direction:footage")):
        assert plan_mod.validate_plan(copy.deepcopy(raw))[0]["beats"][0]["scene"]["type"] == "title"       # as before: refused, a card
    pol = wp.Policy(False, "direction:footage", scenes=True)
    with wp.scope(pol):
        clean = plan_mod.validate_plan(copy.deepcopy(raw))[0]
    assert clean["beats"][0]["scene"]["type"] == "whiteboard"
    assert wp.enforce(clean, pol) == [] and clean["theme"] == "midnight" and not pol.allowed                # not a whiteboard video: no paper theme, no board for every beat
    assert not wp.Policy(True, "asked", scenes=True).scenes and "board_scenes" not in wp.Policy(True, "asked").summary()
    d = art_direction.Direction("footage")
    kept = copy.deepcopy(clean)
    art_direction.enforce(kept, d, boards=True)
    assert kept["beats"][0]["scene"]["type"] == "whiteboard" and kept["look"]["ok"]
    art_direction.enforce(clean, d)
    assert clean["beats"][0]["scene"]["type"] != "whiteboard"                                               # without the flag the real look converts it, as before


# ---------------------------------------------------------------------------------------------- nothing else changed: saved plans and prompts against origin/main
# The Spanish vaccines plan was 51c093349bb798e7 until R384 (commit b21aa060, 2 Dec 2026: an alarm drawing only when its own cue word or the label beside it names it). With the rule knowing Spanish
# (card_style.DRAWING_WORDS_ES) the virus of board 2 (cue 'microbio') and of board 6 (label 'microbio real') are drawn as before; the virus of board 3 (cue 'amenaza', label 'sin daño') and of board 5
# (cue 'sistema', no label) are not, each with the arrow that pointed at it (the labels stay): no word of theirs names a microbe, exactly as 'threat' and 'system' would not in English.
GOLDEN_MAIN = {"v3/live_wp7_es_vacunas_916_whiteboard.plan.json": ["70bd375e950d5960", "2ecfbad703e95815", 8, 8], "whiteboard_plans/es_vacuna_916_r2.json": ["7b7dc1a7c9ca3d76", "0f00ed20be188b0d", 4, 4],
               "whiteboard_plans/fr_sea_salt_r2.json": ["e842e2a732aae4cf", "0f00ed20be188b0d", 4, 4], "plans/pl_rainbow_wb_plan.json": ["5ff69fae6646a612", "0f00ed20be188b0d", 4, 4],
               "v3/live_en_3min_plan.json": ["4fb2e2f1d6cb963f", "4f53cda18c2baa0c", 19, 0], "v3/live_wp7_en_lighthouse_3min.plan.json": ["a422cc5e14d7ddfe", "4f53cda18c2baa0c", 18, 0],
               "plans/pt_moon_phases_plan.json": ["0d3c2967f14973d5", "4f53cda18c2baa0c", 4, 0], "board_system_16x9": "52401547b7cbeaef", "board_system_9x16_new": "bc73a42bdfa6083d",
               "board_system_patch": "1bbdb15857b8824f", "menu_whiteboard": "93ec4458e5ba2711", "menu_real": "90cb73bd3ec1c8b8", "menu_real_short": "07b258550fd8f0ed", "menu_cartoon": "bdc20b991976c48b",
               "s1_real": "1a3e408826709340", "s1_whiteboard": "75aa813810715409"}   # computed with this same function on origin/main (d9abaad6), before R317


def _sha(x: Any) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _saved(rel: str, recipe: str, scenes: bool = False):
    d = json.load(open(os.path.join(FIX, rel), encoding="utf-8"))
    plan = d["plan"] if isinstance(d.get("plan"), dict) and "beats" in d["plan"] else d
    plan["legit"] = True
    aspect = (plan.get("frame") or {}).get("aspect") or "16:9"
    pol = wp.Policy(True, "asked", asked=True, aspect=aspect) if recipe == "whiteboard" else wp.Policy(False, "direction:footage", aspect=aspect, scenes=scenes)
    with wp.scope(pol):
        clean, warns = plan_mod.validate_plan(copy.deepcopy(plan), language=plan.get("language", "en"))
    wp.enforce(clean, pol)
    art_direction.enforce(clean, art_direction.Direction(recipe), **({"boards": True} if scenes else {}))
    if not scenes:
        wp.settle(clean, pol)
    else:   # what the director does for such a video
        board_scenes.finish(clean, pol, 3.0)
        for k in ("board_scenes", "scenes"):
            clean["whiteboard"].pop(k, None)
    for b in clean["beats"]:
        b.pop("id", None)
    types = [b["scene"]["type"] for b in clean["beats"]]
    return [_sha(clean), _sha(warns), len(types), types.count("whiteboard")]


@pytest.mark.parametrize("rel,recipe", [(k, "whiteboard" if v[3] else "footage") for k, v in GOLDEN_MAIN.items() if isinstance(v, list)])
def test_saved_plans_come_out_of_the_deterministic_steps_exactly_as_on_main(rel, recipe, monkeypatch):
    monkeypatch.setenv("WB_LABEL_GUARD", "0")      # R417: the guard changes picks on purpose (fr_sea_salt: a river beside 'sels minéraux'); this test pins everything ELSE
    ai_knobs.set(None)
    assert _saved(rel, recipe) == GOLDEN_MAIN[rel]
    if recipe == "footage":   # a general plan in which no board was chosen is the same plan with the knob on
        ai_knobs.set({board_scenes.KNOB: True})
        assert _saved(rel, recipe, scenes=True) == GOLDEN_MAIN[rel]


def test_the_prompts_of_every_existing_look_are_byte_for_byte_what_they_were():
    ai_knobs.set(None)
    got = {"board_system_16x9": _sha(P.board_pass_system("16:9", "MENU")), "board_system_9x16_new": _sha(P.board_pass_system("9:16", "MENU", new_drawings=2)),
           "board_system_patch": _sha(P.board_pass_system("1:1", "MENU", patch=True)), "menu_whiteboard": _sha(P.scene_menu(P.Case(look="whiteboard"))), "menu_real": _sha(P.scene_menu(P.Case())),
           "menu_real_short": _sha(P.scene_menu(P.Case(short=True))), "menu_cartoon": _sha(P.scene_menu(P.Case(look="cartoon", cartoon_scenes=True)))}
    bs = P.beat_sheet_prompt("How tides work", "Tides are caused by the moon.", 2.0, P.Case(), skill_ids=["explainer-education"])
    got["s1_real"] = _sha([bs.system, bs.user, bs.scene_types])
    bs = P.beat_sheet_prompt("How tides work", "Tides are caused by the moon.", 1.0, P.Case(look="whiteboard", aspect="9:16"), skill_ids=["explainer-education"])
    got["s1_whiteboard"] = _sha([bs.system, bs.user, bs.scene_types])
    assert got == {k: v for k, v in GOLDEN_MAIN.items() if isinstance(v, str)}
    # the scenes' board prompt differs from the whiteboard video's in its first two paragraphs only
    a, b = P.board_pass_system("9:16", "MENU").split("\n\n"), P.board_pass_system("9:16", "MENU", scenes=True).split("\n\n")
    assert len(a) == len(b) and [i for i in range(len(a)) if a[i] != b[i]] == [0, 1]


# ---------------------------------------------------------------------------------------------- the render: one board beat between two normal beats, in a dark theme
def _timeline(aspect: str, theme: str = "midnight") -> Dict[str, Any]:
    from engine.frame import Frame
    fr = Frame.parse(aspect, "1080p")
    board = ELEMENTS["whiteboard"].sanitize({"items": [
        {"id": "t", "write": "Why tides happen", "zone": "top-row", "size": "l", "say": "tides"}, {"id": "sun", "draw": "sun", "zone": "left", "size": "l", "say": "sun"},
        {"id": "ls", "write": "sun", "near": "sun", "side": "below", "size": "s", "tool": "pen", "say": "pull"}, {"id": "sea", "write": "the sea rises", "zone": "right", "size": "m", "ink": "blue", "say": "rises"},
        {"id": "a", "connect": "arrow", "from": "sun", "to": "sea", "color": "orange", "say": "towards"}, {"id": "n", "write": "2 x a day", "zone": "bottom", "size": "l", "say": "twice"},
        {"id": "c", "mark": "circle", "on": "n", "color": "red", "say": "day"}]})
    board["cues"] = [0.8 + 0.9 * i for i in range(len(ELEMENTS["whiteboard"].anchors(board)))]
    words = [["The", 0.2, 0.5], ["sea", 0.5, 0.9], ["rises", 0.9, 1.4], ["twice", 1.4, 1.9], ["a", 1.9, 2.0], ["day", 2.0, 2.4]]
    scenes = [{"id": "s1", "type": "stat", "props": {"value": "16 m", "label": "The biggest tides on earth"}, "start": 0.0, "duration": 4.0, "words": words, "transition": "fade"},
              {"id": "s2", "type": "whiteboard", "props": board, "start": 4.0, "duration": 9.0, "words": words, "transition": "fade"},
              {"id": "s3", "type": "stat", "props": {"value": "14 days", "label": "From one spring tide to the next"}, "start": 13.0, "duration": 4.0, "words": words, "transition": "fade"}]
    assert wp.link(scenes) == 0 and "wall" not in scenes[1]["props"] and "prev" not in scenes[1]["props"]   # one board on its own: no pan from another board, no final view of all boards
    return {"scenes": scenes, "theme": theme, "captions": True, "duration": 17.0, "width": fr.width, "height": fr.height, "fps": 30, "outro": False, "frame": {"aspect": fr.aspect, "resolution": fr.resolution}}


def _paper_share(im, box=(0.0, 0.0, 1.0, 1.0)) -> float:
    a = np.asarray(im.convert("RGB"), np.int16)
    h, w = a.shape[:2]
    a = a[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]
    return float((np.abs(a - np.array(bd.PAPER, np.int16)).max(axis=2) <= 10).mean())


def _ink(im) -> int:
    a = np.asarray(im.convert("RGB"), np.int16)
    return int(((a.min(axis=2) < 150) | (a.max(axis=2) - a.min(axis=2) > 60)).sum())


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_a_board_scene_renders_on_its_own_paper_inside_a_dark_theme_with_clean_ways_in_and_out(aspect):
    r = Renderer(_timeline(aspect), draft=True)
    before, cross, early, late, after_cross, after = (r.frame_at(t) for t in (2.0, 4.2, 5.0, 12.5, 13.2, 15.0))
    out_dir = os.environ.get("R317_STILLS_DIR")
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        for name, im in (("1_before", before), ("2_fade_in", cross), ("3_board_early", early), ("4_board_done", late), ("5_fade_out", after_cross), ("6_after", after)):
            im.save(os.path.join(out_dir, f"mixed_{aspect.replace(':', 'x')}_{name}.png"))
    assert _paper_share(before) < 0.10 and _paper_share(after) < 0.10            # the video's own dark theme around the board (only the light text is near the paper colour): no theme flip
    top = (0.0, 0.0, 1.0, 0.04)                                                  # the strip above the board's content is plain paper
    assert _paper_share(late, top) > 0.97 and _paper_share(late) > 0.55          # the board scene carries its paper as its own background, edge to edge
    assert _ink(late) > _ink(early) > 0 and _ink(late) > 0.01 * late.width * late.height   # not blank: the pen has drawn and written
    assert 0.02 < _paper_share(cross, top) < 0.97 or _paper_share(cross) < _paper_share(early)   # the way in is a cross-fade from the scene before
    assert _paper_share(after_cross, top) < 0.97                                  # and the way out fades to the next scene
    a = np.asarray(late.convert("RGB"), np.int16)
    h = a.shape[0]
    band = a[int(0.80 * h):]                                                     # the captions keep the video's own style (a dark pill, light text) on the paper
    assert ((band.max(axis=2) < 90).mean() > 0.01) if r.frame.landscape else True
