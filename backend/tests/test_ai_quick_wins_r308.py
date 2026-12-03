"""R308: the AI quick wins of the audit (docs/AI_AUDIT_2026-12-01.md section 13, docs/AI_QUICK_WINS_2026-12-01.md).

Deterministic: no model, no network, USD 0.00. Every change has a knob (common/ai_knobs.py); with no knob set the code is what it was, which the older suites hold (they never set one).
Invented content only."""
import copy
import io
import json
import os
import sys
from typing import Any, Dict, List

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
os.environ.setdefault("WHITEBOARD_DIR", os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard"))

from common import ai_knobs, plans  # noqa: E402
from engine import llm  # noqa: E402
from engine.v3 import stages, whiteboard as v3w  # noqa: E402
from engine.v3.stages import Reply  # noqa: E402
from tests import test_v3_director as D  # noqa: E402
from tests.test_v3_director import env as v3_env, restore_research  # noqa: E402,F401  (autouse: the look flags, research put back)
from tests.test_engine_e2e import env as plan_env, start_video  # noqa: E402,F401  (the Plan step against moto, the model stubbed)


@pytest.fixture(autouse=True)
def knobs_off():
    ai_knobs.set(None)
    yield
    ai_knobs.set(None)


class Fake(D.Fake):
    """The director suite's recorded-answer model, taking the `cache` argument a request of its own carries and telling a repair by what it says (it is one message now)."""

    def kind(self, rec: Dict[str, Any]) -> str:
        last = rec["messages"][-1]["content"]
        if rec["system"].startswith("You draw the boards") or "Beats to draw" in rec["messages"][0]["content"]:
            if "These boards could not be used" in last:
                return "boardr"
            if "Complaints:" in last:
                return "boardfix"
        elif "These beats failed checks" in last:
            return "s1r"
        return super().kind(rec)

    def __call__(self, system, messages, *, cache=True, **kw):
        reply = super().__call__(system, messages, **kw)
        with self.lock:
            next(c for c in reversed(self.calls) if c["system"] == system and c["messages"] == messages)["cache"] = cache
        return reply

    def default(self, kind: str, rec: Dict[str, Any]):
        return {"beats": []} if kind == "boardfix" else super().default(kind, rec)


# ---------------------------------------------------------------------------------------------- the knobs
def test_the_knobs_are_off_unless_the_request_says_so_and_only_known_true_values_pass():
    assert ai_knobs.current() == {} and not ai_knobs.on("ai_thinking_off") and ai_knobs.number("ai_word_target_bias") == 0.0
    got = ai_knobs.set({"ai_thinking_off": True, "ai_parallel_props": "true", "ai_word_target_bias": 0.12, "something_else": True, "ai_sentence_trim": False})
    assert got == {"ai_thinking_off": True, "ai_word_target_bias": 0.12} == ai_knobs.current()
    assert ai_knobs.set({"ai_word_target_bias": 0.9}) == {} and ai_knobs.set({"ai_word_target_bias": True}) == {} and ai_knobs.set("x") == {}
    assert ai_knobs.thinking() is None and ai_knobs.thinking("on") == "on"
    ai_knobs.set({"ai_thinking_off": True})
    assert ai_knobs.thinking() == "off"


def test_every_knob_is_in_the_plans_config_with_a_default_and_the_launcher_writes_only_the_ones_that_are_on():
    for name in ai_knobs.BOOL + tuple(ai_knobs.NUMBER):
        assert name in plans.KNOBS, name
    cfg = plans.clean_config({})
    on = ai_knobs.from_config(cfg)
    assert "ai_thinking_off_photo_sheets" not in on                     # the photo sheet also gives the safety flag: off until it has its own check
    assert "ai_schema_prose_off" not in on                              # off until an eval can tell its effect on length from noise (docs/AI_QUICK_WINS_2026-12-01.md)
    assert on["ai_repair_as_new_request"] is True and on["ai_word_target_bias"] == 0.12
    off = ai_knobs.from_config(plans.clean_config({k: False for k in ai_knobs.BOOL} | {"ai_word_target_bias": 0}))
    assert off == {}                                                    # every knob can be switched off with no deploy: the request then carries nothing
    assert ai_knobs.from_config(plans.clean_config({"ai_parallel_props": False}))["ai_parallel_prep"] is True and "ai_parallel_props" not in ai_knobs.from_config(plans.clean_config({"ai_parallel_props": False}))


# ---------------------------------------------------------------------------------------------- 1 (F1): repairs as requests of their own
def _broken_en():
    def edit(sheet):
        sheet["beats"][2]["narration"] = "Too short."
        sheet["beats"][9]["narration"] = " ".join(["word"] * 90)
    return D.broken("en_3min", edit)


def _no_ids(plan):
    """The plan without what is random per run (the beat ids)."""
    return {**plan, "beats": [{k: v for k, v in b.items() if k != "id"} for b in plan["beats"]]}


FIXED = {3: "Every day your immune system fights invaders you never notice, from door handles to crowded trains.",
         10: "No live disease is needed. The body sees the harmless piece, treats it as an enemy, and builds its defences in a quiet week."}


def _patch(rec):
    return {"beats": [{"n": 3, "narration": FIXED[3]}, {"n": 10, "narration": FIXED[10]}]}


def test_a_beat_sheet_repair_is_a_small_request_of_its_own_with_no_cache_entry_and_gives_the_same_plan():
    fx = _broken_en()
    old, fake_old = D.run(fx, D.Fake(fx, s1r=_patch))
    ai_knobs.set({"ai_repair_as_new_request": True})
    new, fake = D.run(fx, Fake(fx, s1r=_patch))
    (call,) = fake.of("s1r")
    first = fake.of("s1")[0]
    assert [m["role"] for m in call["messages"]] == ["user"] and call["cache"] is False                  # one message, and the model is told to write no cache entry
    assert first["cache"] is True and all(c["cache"] is True for c in fake.calls if c["kind"] != "s1r")   # every other call caches as it did
    assert call["system"] == first["system"]                                                             # the writer's own rules, nothing added
    assert call["schema"] == fake_old.of("s1r")[0]["schema"] and call["schema"]["properties"]["beats"]["items"]["properties"]["n"]["enum"] == [3, 10]   # the same output schema
    assert call["model"] == fake_old.of("s1r")[0]["model"] and call["effort"] == "medium" and call["max_tokens"] == fake_old.of("s1r")[0]["max_tokens"]
    text = call["user"]
    assert text.endswith(fake_old.of("s1r")[0]["messages"][-1]["content"])                                # the SAME repair message as the conversation carried
    shown = [json.loads(line)["n"] for line in text.splitlines() if line.startswith('{"n":')]
    assert shown == [1, 2, 3, 4, 5, 8, 9, 10, 11, 12]                                                     # the failing beats and two either side
    assert "Too short." in text and "Target length" not in text and "Grounding notes (may be empty)" in text
    assert len(text) < 0.5 * (len(first["user"]) + len(json.dumps(fx["s1"][0], ensure_ascii=False)) + len(fake_old.of("s1r")[0]["messages"][-1]["content"]))   # under half of the conversation it replaces
    assert _no_ids(new["plan"]) == _no_ids(old["plan"]) and new["warnings"] == old["warnings"]            # the same patch gives the same plan through the same validators
    assert new["research"]["v3"]["events"]["s1_patch_round"] == 1 and new["research"]["v3"]["stages"]["s1r"]["calls"] == 1


def test_a_second_repair_round_is_again_a_request_of_its_own_showing_the_sheet_as_it_stands():
    fx = D.broken("en_3min", lambda sh: sh["beats"][1].__setitem__("narration", "Short one."))
    answers = iter([{"beats": [{"n": 2, "narration": "Still short."}]}, {"beats": [{"n": 2, "narration": "The World Health Organization declared smallpox gone in 1980, the only human disease ever wiped out on purpose."}]}])
    ai_knobs.set({"ai_repair_as_new_request": True})
    res, fake = D.run(fx, Fake(fx, s1r=lambda rec: next(answers)))
    one, two = fake.of("s1r")
    assert len(one["messages"]) == len(two["messages"]) == 1 and one["cache"] is False and two["cache"] is False
    assert '"narration": "Short one."' in one["user"] and '"narration": "Still short."' in two["user"] and "Short one." not in two["user"]
    assert res["plan"]["beats"][1]["narration"].startswith("The World Health Organization")


def test_the_repair_request_shows_the_persons_pictures_of_the_failing_beats_and_keeps_the_language_line():
    from engine.v3 import prompts as P
    run = stages.Run(calls=None, case=P.Case(look="real"), language="es", topic="Nuestro fin de semana en la costa",
                     photos=[{"id": "P1", "caption": "dos personas en una playa"}, {"id": "P2", "caption": "un faro al atardecer"}])
    sheet = {"beats": [{"narration": "Llegamos el sábado.", "scene_type": "image", "intent": "la playa", "media": ["P1"]},
                       {"narration": "Corto.", "scene_type": "image", "intent": "el faro", "media": ["P2"]},
                       {"narration": "Volvimos el domingo por la tarde con arena en los zapatos.", "scene_type": "title", "intent": "cierre"}]}
    problems = [stages._problem(2, "narration", "narration has 1 words; a narrated beat has 6 to 70 words")]
    text = stages.beat_repair_user(run, stages.Unit(minutes=1.0, notes=""), sheet, problems, [2])
    assert text.startswith("Topic: Nuestro fin de semana en la costa\n\nLanguage: write EVERYTHING")
    assert "beat 2: P2: un faro al atardecer" in text and "P1: dos personas" not in text
    assert "Grounding notes" not in text and text.endswith("- beat 2: narration: narration has 1 words; a narrated beat has 6 to 70 words")


class _Client:
    def __init__(self):
        self.bodies: List[Dict[str, Any]] = []

    def invoke_model(self, modelId, body):
        self.bodies.append(json.loads(body))
        return {"body": io.BytesIO(json.dumps({"content": [{"type": "text", "text": "{}"}], "usage": {"input_tokens": 10, "output_tokens": 2}, "stop_reason": "end_turn"}).encode())}


def _has_checkpoint(body: Dict[str, Any]) -> bool:
    return "cache_control" in json.dumps(body)


def test_a_request_marked_uncached_carries_no_checkpoint_and_the_default_is_unchanged(monkeypatch):
    client = _Client()
    monkeypatch.setattr(llm, "_bedrock", lambda: client)
    monkeypatch.setattr(llm, "PROMPT_CACHE", True)
    monkeypatch.setattr(llm, "_cache_broken", False)
    system = "S" * 4000 + llm.CACHE_BREAK
    one = [{"role": "user", "content": "hello"}]
    three = one + [{"role": "assistant", "content": "{}"}, {"role": "user", "content": "again"}]
    stages.llm_chat(system, one)
    stages.llm_chat(system, three)
    assert _has_checkpoint(client.bodies[0]) and _has_checkpoint(client.bodies[1])           # as before: the prefix, and the conversation
    stages.llm_chat(system, one, cache=False)
    stages.llm_chat(system, three, cache=False)
    for body in client.bodies[2:]:
        assert not _has_checkpoint(body) and body["system"] == "S" * 4000 and llm.CACHE_BREAK not in json.dumps(body)
    assert client.bodies[3]["messages"] == three and {k: v for k, v in client.bodies[2].items() if k != "system"} == {k: v for k, v in client.bodies[0].items() if k != "system"}


def test_the_checkpoint_answers_an_uncached_request_again_at_no_cost_under_its_own_key():
    from engine.v3 import checkpoint as cp
    store: Dict[str, Any] = {}
    asked = []

    def chat(system, messages, *, cache=True, **kw):
        asked.append(cache)
        return Reply("{}", {"model": "m", "cost_usd": 0.01, "tokens_in": 5, "tokens_out": 1, "stop_reason": "end_turn"})
    calls = stages.Calls(chat, stages.Ledger(), cp.Checkpoint("k", save=store.__setitem__))
    msgs = [{"role": "user", "content": "x"}]
    calls.call("s1r", "sys", msgs, cache=False)
    again = calls.call("s1r", "sys", msgs, cache=False)
    calls.call("s1r", "sys", msgs)                                                           # the cached form of the same request is another request
    assert asked == [False, True] and again.meta["cached"] is True and again.meta["cost_usd"] == 0.0


def test_a_whiteboard_board_the_sanitizer_refuses_is_asked_again_alone_with_the_rest_of_its_board():
    fx = D.fixture("whiteboard_1min")
    good = copy.deepcopy(fx["s2"][0])
    bad = copy.deepcopy(good)
    bad["beats"][1]["items"] = "not a list"                                                  # beat 2 continues the board of beat 1 and cannot be read
    ai_knobs.set({"ai_repair_as_new_request": True})
    res, fake = D.run(fx, Fake(fx, board=lambda rec: bad, boardr=lambda rec: {"beats": [good["beats"][1]]}))
    (first,), (fix,) = fake.of("board"), fake.of("boardr")
    assert len(fix["messages"]) == 1 and fix["cache"] is False and fix["system"] == first["system"]
    text = fix["user"]
    assert text.startswith("Beats to draw (the narration is final):") and "exactly these beats [2]" in text and "- beat 2: unusable" in text
    assert "Beat 1 |" in text and "Its board (stays as it is): " + json.dumps(good["beats"][0], ensure_ascii=False)[:60] in text    # the board beat 2 continues
    assert "Beat 2 |" in text and 'Your board (could not be used): {"beat": 2, "board": "same", "items": "not a list"}' in text
    assert "Beat 3 |" not in text or good["beats"][2].get("board") == "same"               # only the beats of that board
    assert res["plan"]["planner"] == "v3" and res["research"]["v3"]["stages"]["s2r.board"]["calls"] == 1
    ai_knobs.set(None)
    old, fake_old = D.run(fx, D.Fake(fx, board=lambda rec: bad, boardr=lambda rec: {"beats": [good["beats"][1]]} if "could not be used" in rec["messages"][-1]["content"] else {"beats": []}))
    assert [m["role"] for m in fake_old.of("boardr")[0]["messages"]] == ["user", "assistant", "user"]     # knob off: the conversation, as it always was
    assert fake_old.of("boardr")[0]["messages"][-1]["content"] in text                                    # the asking sentence is the same one


def test_board_mates_are_the_beats_that_share_one_picture():
    rows = {1: {"beat": 1, "board": "new"}, 2: {"beat": 2, "board": "same"}, 3: {"beat": 3, "board": "new"}, 4: {"beat": 4, "props": {"board": "same"}}, 6: {"beat": 6, "board": "same"}}
    assert v3w.board_mates([0, 1, 2, 3, 4, 5], [1], rows) == [0, 1]
    assert v3w.board_mates([0, 1, 2, 3, 4, 5], [3, 4], rows) == [2, 3, 4, 5]                # beat 5 has no row: it starts a board, and beat 6 continues it
    assert v3w.board_mates([0, 1, 2], [], rows) == []


def test_a_cartoon_board_nobody_could_read_is_asked_again_alone():
    fx = D.fixture("cartoon_2min")
    fx["request"]["options"] = {**fx["request"]["options"], "presenter": "board"}
    ai_knobs.set({"ai_repair_as_new_request": True})
    sheet = fx["s1"][0]
    from engine.v3 import prompts as P
    asked = []

    def chat(system, messages, *, cache=True, **kw):
        asked.append((copy.deepcopy(messages), cache))
        if len(asked) == 1:
            return Reply(json.dumps({"beats": [{"n": 1, "board": {"items": [{"id": "t", "write": "Sky", "zone": "top", "say": "sky"}]}}, {"n": 2, "items": "nonsense"}]}), {"cost_usd": 0.0, "stop_reason": "end_turn"})
        return Reply(json.dumps({"beats": [{"n": 2, "board": {"items": [{"id": "t", "write": "Sun", "zone": "top", "say": "sun"}]}}]}), {"cost_usd": 0.0, "stop_reason": "end_turn"})
    run = stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=P.Case(look="cartoon", cast=("fox",), board=True), topic=fx["request"]["prompt"])
    seen: List[str] = []

    def sanitize(stype, props):
        seen.append(json.dumps(props))
        if not isinstance((props.get("board") or {}).get("items"), list):
            raise ValueError("the board has no items")
        return props
    real = stages.sanitize_scene
    stages.sanitize_scene = sanitize
    try:
        good, problems, rounds = stages.free_props(run, stages.Unit(minutes=2.0), sheet, [0, 1], "You draw the boards of a presenter.", ".board")
    finally:
        stages.sanitize_scene = real
    assert rounds == 1 and not problems and set(good) == {1, 2}
    (m1, c1), (m2, c2) = asked
    assert c1 is True and c2 is False and len(m2) == 1
    assert "Beat 2 |" in m2[0]["content"] and "Beat 1 |" not in m2[0]["content"] and 'Your board (could not be used): {"n": 2, "items": "nonsense"}' in m2[0]["content"]
    assert m2[0]["content"].endswith("These boards could not be used. Answer with ONLY the same JSON for exactly these beats [2]:\n- beat 2: unusable: the board has no items")


def test_the_whiteboard_score_loop_asks_in_a_request_of_its_own_and_a_second_round_continues_it_uncached():
    from tests import test_v3_whiteboard as W
    p, d = W.qa("p7_nl_batterij")
    old_p = copy.deepcopy(p)

    class Scripted(W.Scripted):
        def __call__(self, system, messages, *, cache=True, **kw):
            out = super().__call__(system, messages, **kw)
            self.requests[-1]["cache"] = cache
            return out
    session = v3w.BoardSession("You draw the boards (the board pass).", [{"role": "user", "content": "Beats to draw"}, {"role": "assistant", "content": "{}"}],
                               {i + 1: str(b.get("narration") or "") for i, b in enumerate(p["beats"]) if (b.get("scene") or {}).get("type") == "whiteboard"})
    assert session.usable(p)
    chat_old = W.Scripted()
    W.v3_review(old_p, d, chat_old, [session])
    assert len(chat_old.requests[0]["messages"]) == 3                                         # knob off: the board-pass conversation is continued, as before
    ai_knobs.set({"ai_repair_as_new_request": True})
    chat = Scripted()
    W.v3_review(p, d, chat, [session])
    one, two = chat.requests
    assert len(one["messages"]) == 1 and one["cache"] is False and one["system"].startswith("You draw the boards") and one["system"] != session.system
    assert one["messages"][0]["content"] == chat_old.requests[0]["messages"][-1]["content"]   # the same message: it already carried every board it asks about
    assert two["cache"] is False and two["messages"][:1] == one["messages"] and [m["role"] for m in two["messages"]] == ["user", "assistant", "user"]
    assert _no_ids(p)["beats"] == _no_ids(old_p)["beats"] and p["whiteboard"]["score"]["failed"] == old_p["whiteboard"]["score"]["failed"]   # the same answers give the same boards


# ---------------------------------------------------------------------------------------------- 2 (F8, F24): thinking off on the Haiku pickers and describers
class _Complete:
    """llm.complete as the pickers call it: keeps the keyword arguments, answers what it is told to."""

    def __init__(self, answer: str) -> None:
        self.answer, self.kw = answer, []

    def __call__(self, system, user, **kw):
        self.kw.append(kw)
        return self.answer, {"cost_usd": 0.0001, "tokens_out": 10}


def _picker_calls():
    """Every picker of the list, called once with a recorded-style answer: [(name, the keyword arguments llm.complete got, the result)]."""
    from PIL import Image
    from common import catalog_make
    from engine import catalog_pick, clip_brief, clips, stock
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (120, 130, 140)).save(buf, "JPEG")
    jpeg = buf.getvalue()
    out = []
    c = _Complete('{"choice": 1, "reason": "shows the harbour"}')
    cands = [{"provider": "x", "id": "1", "thumb_url": "https://example.org/1.jpg"}]
    got = stock.llm_review(cands, "The harbour wakes before the town does.", "a harbour at dawn", "harbour dawn", complete=c, fetch_bytes_fn=lambda url, **k: jpeg)
    out.append(("stock pick", c.kw[0], got[0]))
    c = _Complete('{"fits": true}')
    out.append(("catalogue pick", c.kw[0] if catalog_pick.verify(jpeg, "The harbour wakes.", "a harbour", "harbour", complete=c) is not None else {}, None))
    c = _Complete('{"query": "harbour boats dawn"}')
    out.append(("clip reword", c.kw[0] if clips.rewrite_query("harbour", "The harbour wakes.", "a harbour", ["no boats"], complete=c) is not None else {}, None))
    c = _Complete('{"reusable": false}')
    clip_brief.generalise("harbour dawn", "a harbour at dawn", "The harbour wakes before the town does.", complete=c)
    out.append(("clip brief", c.kw[0], None))
    c = _Complete('{"shows": true, "reason": "boats in a harbour"}')
    real = clips.extract_frames
    clips.extract_frames = lambda mp4, times: [jpeg]
    try:
        clips.verify(b"mp4", "The harbour wakes.", "a harbour", "harbour", 6.0, complete=c)
    finally:
        clips.extract_frames = real
    out.append(("clip check", c.kw[0], None))
    c = _Complete("{}")
    ok, verdict, _ = catalog_make.qa_check(jpeg, {"subject": "a harbour at dawn"}, complete=c)
    out.append(("library QA", c.kw[0], ok))
    return out


def test_the_listed_pickers_send_no_thinking_field_until_the_knob_is_on_then_thinking_off():
    for name, kw, _ in _picker_calls():
        assert "thinking" not in kw, name                                   # knob off: the call is the call it was
    ai_knobs.set({"ai_thinking_off": True})
    for name, kw, _ in _picker_calls():
        assert kw.get("thinking") == "off" and kw["effort"] == "medium", name
    assert _picker_calls()[-1][2] is False                                  # the library QA still fails closed on an answer it cannot read


def test_thinking_off_reaches_the_request_as_disabled_for_haiku_and_changes_nothing_else(monkeypatch):
    client = _Client()
    monkeypatch.setattr(llm, "_bedrock", lambda: client)
    llm.complete("s", "u", max_tokens=300, temperature=0.0, model=llm.REVIEW_MODEL, effort="low")
    llm.complete("s", "u", max_tokens=300, temperature=0.0, model=llm.REVIEW_MODEL, effort="low", **{"thinking": "off"})
    before, after = client.bodies
    # owner directive 2 Dec 2026: Haiku effort is medium whatever is asked, and a Haiku call that may think carries 2500 tokens of room for it (switched off: no room added)
    assert "thinking" not in before and before["max_tokens"] == 300 + 2500 and after["max_tokens"] == 300 and before["output_config"] == after["output_config"] == {"effort": "medium"}
    before["max_tokens"] = 300
    assert after.pop("thinking") == {"type": "disabled"} and after == before


def test_the_photo_sheets_keep_thinking_until_their_own_knob_and_the_safety_calls_are_never_touched():
    src = open(os.path.join(os.path.dirname(__file__), "..", "lambdas", "engine", "handlers", "plan_handler.py"), encoding="utf-8").read()
    assert 'ai_knobs.thinking_kw("ai_thinking_off_photo_sheets")' in src and plans.KNOBS["ai_thinking_off_photo_sheets"][0] is False
    for rel in ("common/vision_policy.py", "common/media_policy.py", "common/intake.py", "engine/clip_gate.py", "engine/deck_plan.py"):
        text = open(os.path.join(os.path.dirname(__file__), "..", "lambdas", rel), encoding="utf-8").read()
        assert "ai_knobs" not in text, rel                                  # the safety paths need their own check on real cases first (audit F9, F10, F11, F21)


def test_pronounce_answers_are_read_the_same_with_thinking_off(monkeypatch):
    from engine import pronounce
    asked = {}

    def complete(system, user, **kw):
        asked.update(kw)
        return '{"1": "Blac Fráidei"}', {"cost_usd": 0.0002}
    monkeypatch.setattr(llm, "complete", complete)
    plan = {"language": "es", "tts": {"provider": "polly"}, "beats": [{"id": "a", "narration": "Por si alguien lo duda, el Black Friday llega cada noviembre."}]}

    def ask_small(system, user, max_tokens=120, **kw):                      # the plan step's own closure, in short
        return llm.complete(system, user, max_tokens=max_tokens, model=llm.REVIEW_MODEL, effort="low", **kw)[0]
    ai_knobs.set({"ai_thinking_off": True})
    res = pronounce.settle(plan, lambda system, user: ask_small(system, user, 2000, **ai_knobs.thinking_kw()))
    assert asked["thinking"] == "off" and res["respelled"] == 1 and plan["say"] == {"Black Friday": "Blac Fráidei"}


# ---------------------------------------------------------------------------------------------- 3 (F6, F7, F26): independent calls at the same time
import threading  # noqa: E402
import time  # noqa: E402

from engine import research  # noqa: E402
from engine.v3 import director as v3  # noqa: E402


def test_side_by_side_work_comes_back_in_the_order_given_and_the_first_failure_in_order_goes_up():
    calls = stages.Calls(lambda *a, **k: Reply("{}", {"cost_usd": 0.0}), stages.Ledger())
    order = []

    def task(name, wait, fail=None):
        def run():
            calls._thread.stage = name
            time.sleep(wait)
            order.append(name)
            if fail:
                raise fail
            return name
        return run
    assert stages.run_side_by_side(calls, [task("a", 0.05), task("b", 0.0), task("c", 0.02)]) == ["a", "b", "c"] and order == ["b", "c", "a"]
    with pytest.raises(stages.V3Failure, match="first"):
        stages.run_side_by_side(calls, [task("a", 0.0), task("s2.g2", 0.05, stages.V3Failure("first")), task("s2.g3", 0.0, ValueError("second"))])
    assert calls.ledger.current == "s2.g2"                                   # the stage of the task whose error went up: what the checkpoint forgets
    assert stages.run_side_by_side(calls, [task("only", 0.0)]) == ["only"] and stages.run_side_by_side(calls, []) == []


def _two_group_fx():
    """en_3min has enough scene types for the props stage to ask in more than one group."""
    fx = D.fixture("en_3min")
    assert len(stages.type_groups(sorted({b["scene_type"] for b in fx["s1"][0]["beats"]}))) >= 2
    return fx


class Meeting(Fake):
    """Answers a kind of call only once `need` calls of that kind are waiting at the same time (the proof that they overlap); alone, a call gives up after `patience` seconds."""

    def __init__(self, fx, kinds, need=2, patience=5.0, **over):
        super().__init__(fx, **over)
        self.kinds, self.barrier, self.patience, self.met = set(kinds), threading.Barrier(need), patience, False

    def __call__(self, system, messages, **kw):
        rec = {"system": system, "messages": messages, "thinking": kw.get("thinking")}
        if self.kind(rec) in self.kinds:
            try:
                self.barrier.wait(timeout=self.patience)
                self.met = True
            except threading.BrokenBarrierError:
                pass
        return super().__call__(system, messages, **kw)


def test_the_props_groups_of_one_unit_are_asked_at_the_same_time_and_give_the_same_plan():
    fx = _two_group_fx()
    old, fake_old = D.run(fx)
    ai_knobs.set({"ai_parallel_props": True})
    fake = Meeting(fx, {"s2"})
    new, _ = D.run(fx, fake)
    assert fake.met                                                          # two props requests were in flight together
    assert _no_ids(new["plan"]) == _no_ids(old["plan"]) and new["warnings"] == old["warnings"]
    assert new["research"]["v3"]["stages"] == old["research"]["v3"]["stages"] and new["spend"] == old["spend"]   # the same calls under the same names at the same cost
    assert sorted(c["user"] for c in fake.of("s2")) == sorted(c["user"] for c in fake_old.of("s2"))


def test_with_the_knob_off_the_props_groups_run_one_after_another_as_before():
    fx = _two_group_fx()
    fake = Meeting(fx, {"s2"}, patience=0.3)
    D.run(fx, fake)
    assert not fake.met


def test_a_long_video_keeps_its_props_groups_in_line_inside_each_section():
    ai_knobs.set({"ai_parallel_props": True})
    seen = []
    real = stages.run_side_by_side
    stages.run_side_by_side = lambda calls, tasks, **kw: seen.append(len(tasks)) or real(calls, tasks, **kw)
    try:
        res, _ = D.run("staged_12min")
    finally:
        stages.run_side_by_side = real
    assert res["plan"]["planner"] == "v3" and seen == []                    # its sections already run side by side: no second fan-out under them


def test_a_props_group_that_fails_beside_another_fails_the_stage_as_it_did_alone():
    fx = _two_group_fx()

    def run_with(knobs):
        ai_knobs.set(knobs)
        with pytest.raises(Exception) as ei:
            D.run(fx, Fake(fx, s2=lambda rec: "not json at all" if "Beat 1 |" in rec["user"] else fx["s2"][0]))
        return ei.value
    serial, together = run_with(None), run_with({"ai_parallel_props": True})
    assert type(serial) is type(together) is stages.V3Failure and str(serial) == str(together) and serial.v3_stage == together.v3_stage


def test_the_board_pass_and_the_props_run_together_for_a_cartoon_video_with_boards():
    sheet = {"beats": [{"narration": "The sky looks blue for a simple reason that hides in sunlight.", "scene_type": "presenter", "intent": "the fox at the board"},
                       {"narration": "Sunlight is every colour at once, mixed into white light.", "scene_type": "vector_scene", "intent": "a sunny field"}]}
    from engine.v3 import prompts as P
    met = threading.Barrier(2)
    hit = []

    def chat(system, messages, **kw):
        try:
            met.wait(timeout=5)
            hit.append(True)
        except threading.BrokenBarrierError:
            pass
        if "Beats to draw" in messages[0]["content"]:
            return Reply(json.dumps({"beats": [{"n": 1, "board": {"items": [{"id": "t", "write": "Sky", "zone": "top", "say": "sky"}]}}]}), {"cost_usd": 0.01, "stop_reason": "end_turn"})
        return Reply(json.dumps({"beats": [{"n": 2, "scene_type": "vector_scene", "props": {"catalog_id": "field"}}]}), {"cost_usd": 0.02, "stop_reason": "end_turn"})
    run = stages.Run(calls=stages.Calls(chat, stages.Ledger()), case=P.Case(look="cartoon", cast=("fox",), board=True, cartoon_scenes=True), topic="Why the sky is blue",
                     vector_candidates=[{"id": "field", "title": "a sunny field"}])
    real = stages.sanitize_scene
    stages.sanitize_scene = lambda stype, props: props
    ai_knobs.set({"ai_parallel_props": True})
    try:
        props, problems, rounds = stages.write_props(run, stages.Unit(minutes=1.0), sheet)
    finally:
        stages.sanitize_scene = real
    assert hit and props[0] == {"board": {"items": [{"id": "t", "write": "Sky", "zone": "top", "say": "sky"}]}} and props[1] == {"catalog_id": "field"} and not problems
    assert sorted(run.calls.ledger.stages) == ["s2", "s2.board"] and round(run.calls.ledger.total, 2) == 0.03


def _gather_counter(notes="## Vaccine\nA vaccine trains the immune system."):
    n = []

    def gather(topic, **k):
        n.append((topic, k.get("language")))
        return notes, [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine", "publisher": "Wikipedia"}]
    return gather, n


def test_the_early_steps_are_asked_once_with_the_same_arguments_and_the_plan_and_cost_are_the_same():
    fx = D.fixture("en_3min")
    req = fx["request"]
    old, fake_old = D.run(fx)
    fake = Fake(fx)
    gather, fetched = _gather_counter(fx["notes"])
    real = research.gather_notes
    research.gather_notes = gather
    try:
        pre = v3.Prefetch(req["prompt"], minutes=req["minutes"], region=None, language=req.get("language"), options=req.get("options"), notes=True, chat=fake).wait()
        assert research.gather_notes is gather                              # the checkpoint's research scope (none here) and the module are as they were
        assert [c["kind"] for c in fake.calls] == ["s0"] and fetched == [(req["prompt"], "en")] and pre.error is None
        res = v3.direct(req["prompt"], minutes=req["minutes"], options=req.get("options"), language=req.get("language"), music_tracks=D.TRACKS, chat=fake, prefetch=pre,
                        ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}")
    finally:
        research.gather_notes = real
    assert len(fake.of("s0")) == 1 and len(fetched) == 1                    # neither is asked a second time
    assert fake.of("s0")[0]["user"] == fake_old.of("s0")[0]["user"] and fake.of("s0")[0]["schema"] == fake_old.of("s0")[0]["schema"]
    assert _no_ids(res["plan"]) == _no_ids(old["plan"]) and res["spend"] == old["spend"] and res["research"]["v3"]["stages"] == old["research"]["v3"]["stages"]
    assert fake.of("s1")[0]["user"] == fake_old.of("s1")[0]["user"]         # the writer is given the same notes


def test_early_steps_that_fail_or_were_asked_for_something_else_are_asked_again_in_line_as_before():
    fx = D.fixture("en_3min")
    req = fx["request"]
    boom = Fake(fx, s0=lambda rec: RuntimeError("throttled"))

    def failing_gather(topic, **k):
        raise OSError("no network")
    real = research.gather_notes
    research.gather_notes = failing_gather
    try:
        pre = v3.Prefetch(req["prompt"], minutes=req["minutes"], region=None, language="en", options=req.get("options"), notes=True, chat=boom).wait()
    finally:
        research.gather_notes = real
    assert isinstance(pre.error, OSError) and pre.notes_for(req["prompt"], "en") is None
    res, fake = D.run(fx, prefetch=pre)                                    # the planner asks the encyclopedia itself (D.run's recorded notes)
    assert res["plan"]["planner"] == "v3" and fx["notes"][:40] in fake.of("s1")[0]["user"]     # the fetch that failed early is made again in line, where its failure is handled as always
    assert len(fake.of("s0")) == 0 and pre.s0 is not None                  # a failed S0 call is never a failed video: the hook's own fallback answer stands, early or in line
    other = v3.Prefetch("Another request entirely", minutes=req["minutes"], region=None, language="en", options=req.get("options"), notes=False, chat=Fake(fx)).wait()
    assert other.s0_for(req["prompt"], None, req["minutes"], None) is None and other.notes_for(req["prompt"], "en") is None
    res2, fake2 = D.run(fx, prefetch=other)
    assert len(fake2.of("s0")) == 1 and res2["plan"]["planner"] == "v3"     # asked in line: the early answer was for another request
    assert round(res2["spend"]["parts"]["script"] - res["spend"]["parts"]["script"], 6) == round(other.ledger.total - pre.ledger.total, 6)   # what the early step cost is in the video's cost either way


def test_the_early_steps_use_the_checkpoint_and_leave_its_research_scope_closed():
    from engine.v3 import checkpoint as cp
    fx = D.fixture("en_3min")
    req = fx["request"]
    store: Dict[str, Any] = {}
    ck = cp.Checkpoint("k", save=store.__setitem__)
    gather, fetched = _gather_counter(fx["notes"])
    real = research.gather_notes
    research.gather_notes = gather
    try:
        pre = v3.Prefetch(req["prompt"], minutes=req["minutes"], region=None, language="en", options=req.get("options"), notes=True, chat=Fake(fx), checkpoint=ck).wait()
        assert research.gather_notes is gather and len(ck.research) == 1 and len(ck.replies) == 1
        again = v3.Prefetch(req["prompt"], minutes=req["minutes"], region=None, language="en", options=req.get("options"), notes=True, chat=Fake(fx), checkpoint=ck).wait()
        assert len(fetched) == 1 and again.ledger.total == 0.0 and again.notes == pre.notes     # a resume: answered from the checkpoint at no cost
    finally:
        research.gather_notes = real


def test_music_background_and_the_callers_last_step_run_together_and_the_plan_is_the_same(monkeypatch):
    monkeypatch.setenv("BG_ANIMATED", "1")
    fx = D.fixture("en_3min")
    old, fake_old = D.run(fx)
    assert fake_old.of("background") and old["plan"].get("background")
    ai_knobs.set({"ai_parallel_finish": True})
    fake = Meeting(fx, {"music", "background"}, need=3)
    said = []

    def finish(plan):
        fake.barrier.wait(timeout=5)                                        # the third party of the meeting: it runs while the two choices are being asked
        said.append([b["narration"] for b in plan["beats"]])
        plan["say"] = {"Jenner": "Yener"}
    new, _ = D.run(fx, fake, finish=finish)
    assert fake.met and len(said) == 1 and new["plan"].pop("_finished") is True and new["plan"].pop("say") == {"Jenner": "Yener"}
    assert said[0] == [b["narration"] for b in new["plan"]["beats"]]        # it was given the finished script
    assert _no_ids(new["plan"]) == _no_ids(old["plan"]) and new["research"]["background"] == old["research"]["background"]
    assert fake.of("background")[0]["user"] == fake_old.of("background")[0]["user"] and fake.of("music")[0]["user"] == fake_old.of("music")[0]["user"]   # each was shown what it always was
    assert new["spend"] == old["spend"]


def test_with_the_knob_off_the_last_step_is_left_to_the_caller():
    fx = D.fixture("en_3min")
    called = []
    res, _ = D.run(fx, finish=lambda plan: called.append(1))
    assert called == [] and "_finished" not in res["plan"]


def test_through_the_plan_handler_the_knobs_of_the_request_are_set_stored_and_pronounce_runs_once(plan_env, monkeypatch):
    from engine import pronounce
    from engine.handlers import plan_handler
    fx = D.fixture("en_3min")
    monkeypatch.setattr(stages, "llm_chat", Fake(fx))
    monkeypatch.setenv("TTS_PROVIDER", "polly")
    settled = []
    monkeypatch.setattr(pronounce, "settle", lambda plan, ask, emit=None: settled.append(len(plan["beats"])) or {"asked": 0})
    state = plan_handler.handler({**start_video(plan_env, "h-r308"), "target_minutes": 3, "ai": {"ai_parallel_finish": True, "ai_parallel_props": True, "not_a_knob": True}}, None)
    item, plan = D._stored(plan_env, "h-r308")
    assert state["plot"]["legit"] and plan["ai"] == {"ai_parallel_finish": True, "ai_parallel_props": True}     # what the beat step reads; nothing unknown is carried
    assert settled == [18] and "_finished" not in plan                                                       # once, inside the planner; the marker never reaches the stored plan
    assert ai_knobs.current() == plan["ai"]
    settled.clear()
    plan_handler.handler({**start_video(plan_env, "h-r308b"), "target_minutes": 3}, None)
    _, plan_b = D._stored(plan_env, "h-r308b")
    assert settled == [18] and "ai" not in plan_b and ai_knobs.current() == {}                                # a request without the field: the step's own pronounce call, no knob, as before
    assert _no_ids(plan_b)["beats"] == _no_ids(plan)["beats"]


def test_the_early_steps_start_only_for_a_request_with_photos_and_fetch_notes_only_when_the_planner_surely_will(monkeypatch):
    from engine.handlers import plan_handler
    made = []

    class Pre:
        def __init__(self, prompt, **kw):
            made.append({"prompt": prompt, **kw})
    monkeypatch.setattr(plan_handler.v3_director, "Prefetch", Pre)
    monkeypatch.setattr(plan_handler.v3_checkpoint, "Checkpoint", lambda key, load=None, save=None: "ckpt")
    monkeypatch.setattr(plan_handler.awsio, "prefix", lambda vid: f"generation/v2/{vid}/")
    ev = {"media": ["a", "b"], "region": "GB", "locale": "en", "language": "auto"}
    assert plan_handler._prefetch(ev, "v1", "Our weekend by the sea", 1.0, web=True) is None                 # knob off
    ai_knobs.set({"ai_parallel_prep": True})
    assert plan_handler._prefetch({}, "v1", "How lighthouses work", 1.0, web=False) is None                  # no photos: nothing to run beside
    plan_handler._prefetch(ev, "v1", "Our weekend by the sea", 1.0, web=True)                                # a personal story: no web research, the encyclopedia is certain
    plan_handler._prefetch(ev, "v1", "Explain how the lighthouse in our photos works", 1.0, web=True)        # asks for facts: the web decision comes first, nothing is fetched early
    plan_handler._prefetch(ev, "v1", "Explain how the lighthouse in our photos works", 1.0, web=False)       # no web tools (a first video): the encyclopedia is certain
    ai_knobs.set({"ai_parallel_prep": True, "ai_skip_encyclopedia_personal": True})
    plan_handler._prefetch(ev, "v1", "Our weekend by the sea", 1.0, web=True)                                # the notes are skipped for a personal story: only S0 runs early
    assert [m["notes"] for m in made] == [True, False, True, False]
    assert made[0]["language"] is None and made[0]["options"] == {"locale": "en"} and made[0]["region"] == "GB" and made[0]["checkpoint"] == "ckpt" and made[0]["minutes"] == 1.0


# ---------------------------------------------------------------------------------------------- 4 (F4): the word target the writer is given, the length check, the sentence trimmer
from engine import length as length_mod, plan as plan_mod  # noqa: E402
from engine.v3.prompts import snippets as snip  # noqa: E402


def test_the_writer_is_given_a_lower_word_count_only_when_the_knob_says_so_and_the_checks_keep_the_true_one():
    true = plan_mod.expected_words(1.0)
    assert true == 130 and snip.given_words(1.0) == 130                      # knob off: the number it always was
    before = snip.length_snippet(1.0)
    ai_knobs.set({"ai_word_target_bias": 0.12})
    assert snip.given_words(1.0) == 114 and plan_mod.expected_words(1.0) == 130
    after = snip.length_snippet(1.0)
    assert "(about 130)" in before and "(about 114)" in after and "between 104 and 119 words" in after
    assert after.split(" across ")[1].split(" of roughly")[0] == before.split(" across ")[1].split(" of roughly")[0] == "6 to 8 beats"   # the same sentence, other numbers
    assert snip.given_words(1.5) == round(plan_mod.expected_words(1.5) * 0.88) and plan_mod.expected_words(1.5) < snip.LOWER_UNDER_WORDS
    for minutes in (2.0, 3.0, 5.0, 12.0):
        assert snip.given_words(minutes) == plan_mod.expected_words(minutes) >= snip.LOWER_UNDER_WORDS   # measured 1.06 times at 3 minutes, and 0.83 when lowered: not lowered
        assert snip.length_snippet(minutes) == _with_knobs(None, lambda: snip.length_snippet(minutes))
    for minutes in (0.25, 0.5, 0.75):
        assert snip.given_words(minutes) == plan_mod.expected_words(minutes)  # short-form is on target with its own calibration (measured 59 and 59 for 58)
    assert snip.given_words(1.0, 6) == plan_mod.expected_words(1.0, 6) and snip.given_words(5.0, 40, "es", 12.0, 2) == plan_mod.expected_words(5.0, 40, "es", 12.0, 2)   # a photo story: not measured, not lowered
    assert snip.given_words(1.0, 0, "es", 10.0, 1) == round(plan_mod.expected_words(1.0, 0, "es", 10.0, 1) * 0.88)
    ai_knobs.set({"ai_word_target_bias": 0.4})
    assert snip.given_words(1.0) == 78 and snip.given_words(1.0) >= 2 * plan_mod.MIN_BEAT_WORDS


def _with_knobs(knobs, fn):
    was = ai_knobs.current()
    ai_knobs.set(knobs)
    try:
        return fn()
    finally:
        ai_knobs.set(was)


def test_the_length_checks_judge_against_the_true_target_whatever_the_writer_was_given():
    def beats(words, n):
        per = words // n
        return [{"narration": " ".join(["word"] * (per + (1 if i < words - per * n else 0))), "scene_type": "image", "intent": "x"} for i in range(n)]
    for knobs in (None, {"ai_word_target_bias": 0.12}):
        ai_knobs.set(knobs)
        for minutes, n in ((1.0, 6), (3.0, 18)):
            target = plan_mod.expected_words(minutes)
            assert plan_mod.long_problem({"beats": beats(target, n)}, minutes) is None and plan_mod.long_problem({"beats": beats(int(target * 1.10), n)}, minutes) is None
            assert plan_mod.long_problem({"beats": beats(int(target * 1.2), n)}, minutes) is not None
        assert plan_mod.length_problem({"beats": beats(int(390 * 0.95), 18)}, 3.0) is None and plan_mod.length_problem({"beats": beats(int(390 * 0.90), 18)}, 3.0) is not None
        assert plan_mod.length_problem({"beats": beats(60, 6)}, 1.0) is None     # under 250 words no script is sent back as too short: the only place the count is lowered
    from engine.v3 import prompts as P
    run = stages.Run(calls=None, case=P.Case(look="real"), minutes=1.0)
    assert any(p["hard"] for p in stages.length_problems(run, stages.Unit(minutes=1.0), beats(int(130 * 1.7), 8)))


def test_the_length_budget_is_recorded_in_numbers_per_beat_sheet_stage():
    fx = D.fixture("en_3min")
    res, _ = D.run(fx)
    target = plan_mod.expected_words(3.0)
    wrote = sum(len(b["narration"].split()) for b in fx["s1"][0]["beats"] if not b.get("pause"))
    assert res["research"]["v3"]["lengths"] == {"s1": [target, target, wrote, wrote]}
    ai_knobs.set({"ai_word_target_bias": 0.12})
    res2, fake = D.run(fx)
    assert res2["research"]["v3"]["lengths"] == {"s1": [target, target, wrote, wrote]} and fake.of("s1")[0]["user"] == _.of("s1")[0]["user"]   # 3 minutes: the count is not lowered, the request is the same
    from engine.v3 import prompts as P
    b = stages.length_budget(stages.Run(calls=None, case=P.Case(look="real"), minutes=1.0), stages.Unit(minutes=1.0), {"beats": [{"narration": " ".join(["w"] * 160)}, {"narration": "", "pause": {"hold": 2}}]})
    assert b == {"target": 130, "given": 114, "have": 160, "over": 160 - int(130 * plan_mod.MAX_LENGTH_SHARE)}


STORY = {"story": "A weekend by the sea.", "voice": "first_person", "chapters": [
    {"title": "Saturday", "summary": "The beach.", "moments": [{"photos": ["P1"], "note": "arrival"}, {"photos": ["P2"], "note": "swim"}, {"photos": ["P3"], "note": "lunch"}]},
    {"title": "Sunday", "summary": "The lighthouse.", "moments": [{"photos": ["P4"], "note": "the climb"}]}]}
PHOTOS = [{"id": f"P{i}", "caption": f"invented picture {i}", "orientation": "landscape"} for i in range(1, 5)]


def test_each_chapter_of_a_photo_story_carries_its_share_of_the_words_as_data_only_with_the_knob():
    assert snip.chapter_words(STORY, 100) == [75, 25] and snip.chapter_words(STORY, None) == [] and snip.chapter_words({"chapters": STORY["chapters"][:1]}, 100) == []
    plain = snip.photos_snippet(PHOTOS, STORY, 1.0)
    with_words = snip.photos_snippet(PHOTOS, STORY, 1.0, words=100)
    assert 'Chapter "Saturday": The beach.' in plain and " words)" not in plain
    assert 'Chapter "Saturday" (about 75 words): The beach.' in with_words and 'Chapter "Sunday" (about 25 words): The lighthouse.' in with_words
    assert with_words.replace(" (about 75 words)", "").replace(" (about 25 words)", "") == plain            # two numbers on two headers: nothing else differs, no rule is added
    from engine.v3 import prompts as P
    case = P.Case(look="real", photos=True)
    off = P.beat_sheet_prompt("Our weekend by the sea", "", 1.0, case, photos=PHOTOS, story=STORY)
    ai_knobs.set({"ai_word_target_bias": 0.12})
    on = P.beat_sheet_prompt("Our weekend by the sea", "", 1.0, case, photos=PHOTOS, story=STORY)
    total = snip.given_words(1.0, plan_mod.photo_slots(PHOTOS, STORY))
    assert total == plan_mod.expected_words(1.0, plan_mod.photo_slots(PHOTOS, STORY)) and f"(about {total})" in on.user    # the total of a photo story is the true one
    assert f"(about {round(total * 0.75)} words)" in on.user and "words): The beach." not in off.user and on.system == off.system


def test_the_trimmer_cuts_at_a_sentence_end_then_at_a_clause_and_never_adds_a_word():
    text = "The harbour wakes before the town does. Boats leave in the dark, one after another, and the gulls follow them out past the wall. By nine the quay smells of diesel and coffee."
    assert length_mod.trim_to_words(text, 40) == text
    assert length_mod.trim_to_words(text, 30) == "The harbour wakes before the town does. Boats leave in the dark, one after another, and the gulls follow them out past the wall."
    assert length_mod.trim_to_words(text, 20) == "The harbour wakes before the town does."
    long_one = "Boats leave in the dark, one after another, and the gulls follow them out past the wall while the town still sleeps under its grey roofs"
    assert length_mod.trim_to_words(long_one, 12) == "Boats leave in the dark, one after another."
    assert length_mod.trim_to_words("So. " + long_one, 12) == "So. Boats leave in the dark, one after another."        # a two-word opener is not a line on its own
    assert length_mod.trim_to_words("one two three four five six seven eight nine ten", 5) == "one two three four five"   # no break anywhere: the cut at the word, as it always was
    assert length_mod.trim_to_words("", 5) == "" and length_mod.trim_to_words("  spaced   out  ", 5) == "spaced out"
    for n in range(3, 40):
        out = length_mod.trim_to_words(text, n)
        assert len(out.split()) <= n and all(w.strip(".,") in text for w in out.split())


def test_a_beat_over_the_word_limit_ends_on_a_sentence_with_the_knob_and_at_word_70_without():
    first = " ".join(["Boats"] + ["leave"] * 39) + "."
    second = " ".join(["Gulls"] + ["follow"] * 44) + "."
    raw = {"legit": True, "title": "Harbour", "description": "A harbour. At dawn.", "mood": "calm", "beats": [
        {"narration": first + " " + second, "scene": {"type": "title", "props": {"title": "Harbour"}}},
        {"narration": "The quay smells of diesel and coffee by nine in the morning.", "scene": {"type": "title", "props": {"title": "Nine"}}}]}
    plan, warns = plan_mod.validate_plan(copy.deepcopy(raw), language="en")
    assert len(plan["beats"][0]["narration"].split()) == 70 and not plan["beats"][0]["narration"].endswith(".") and any("truncated" in w for w in warns)
    ai_knobs.set({"ai_sentence_trim": True})
    plan2, warns2 = plan_mod.validate_plan(copy.deepcopy(raw), language="en")
    assert plan2["beats"][0]["narration"] == first and any("truncated" in w for w in warns2)
    assert plan2["beats"][1] == {**plan["beats"][1], "id": plan2["beats"][1]["id"]}


# ---------------------------------------------------------------------------------------------- 5 (F14): no JSON shape in prose next to the schema
def test_the_json_shape_leaves_the_beat_sheet_prompt_only_with_the_knob_and_nothing_is_added():
    from engine.v3 import prompts as P
    from engine.v3.prompts import core
    case = P.Case(look="real")
    off = P.beat_sheet_prompt("How lighthouses work", "## Lighthouse\nA tower with a lamp.", 1.0, case)
    assert core.core_prompt() == core.CORE_PROMPT and core.CORE_PROMPT in off.system and off.parts["core"] == len(core.CORE_PROMPT)
    ai_knobs.set({"ai_schema_prose_off": True})
    on = P.beat_sheet_prompt("How lighthouses work", "## Lighthouse\nA tower with a lamp.", 1.0, case)
    assert on.user == off.user and on.scene_types == off.scene_types                       # only the core changes
    new = core.core_prompt()
    assert len(core.CORE_PROMPT) - len(new) == 254 and on.parts["core"] == len(new) and new in on.system
    assert "return ONLY JSON" not in new and '{"legit": true, "title"' not in new and '"mood": "calm"|"bright"|"tense"' not in new
    assert 'return {"legit": false, "reason": "<one short sentence>"} and nothing else' in new   # the refusal stays as it was
    for kept in ("the title of each grounding-note page you used, exactly as written after ##; [] if none", "one id of the menu", "what the viewer sees, in one short line", '"hold": seconds, "why": the reason',
                 "- title: specific", "- chapter: a title on the first beat", '- pause: a beat with "narration": ""'):
        assert kept in new, kept                                                            # the meaning of every field the schema cannot say is still there
    import re
    assert set(re.findall(r"[A-Za-z_]+", core.MEANING)) <= set(re.findall(r"[A-Za-z_]+", core.SHAPE))   # every word of what is left was in the shape: nothing new is said
    assert new.replace(core.MEANING, core.SHAPE) == core.CORE_PROMPT                       # and nothing else of the core is touched


def test_the_schema_of_the_call_is_the_same_with_and_without_the_shape_text():
    fx = D.fixture("en_3min")
    res, fake = D.run(fx)
    ai_knobs.set({"ai_schema_prose_off": True})
    res2, fake2 = D.run(fx)
    a, b = fake.of("s1")[0], fake2.of("s1")[0]
    assert a["schema"] == b["schema"] and a["user"] == b["user"] and len(b["system"]) < len(a["system"]) and b["system"].endswith(a["system"][-200:])
    assert stages.FORMAT_NOTE in b["user"] and '- pause: a beat with "narration": ""' in b["system"]   # the format note of the user turn is not touched
    assert _no_ids(res2["plan"]) == _no_ids(res["plan"])


# ---------------------------------------------------------------------------------------------- 6 (F25): the beat-sheet cache checkpoint only where a second reader is certain
def test_a_video_written_in_one_call_writes_no_cache_entry_and_a_long_video_still_does():
    fx = D.fixture("en_3min")
    _, fake = D.run(fx, Fake(fx))
    assert fake.of("s1")[0]["cache"] is True                                 # knob off: as before
    ai_knobs.set({"ai_s1_cache_staged_only": True})
    res, fake = D.run(fx, Fake(fx))
    assert fake.of("s1")[0]["cache"] is False and res["plan"]["planner"] == "v3"
    assert all(c["cache"] is True for c in fake.calls if c["kind"] != "s1")  # the music catalogue and every other call keep their checkpoint
    staged = D.fixture("staged_12min")
    res, fake = D.run(staged, Fake(staged))
    assert len(fake.of("s1")) > 1 and all(c["cache"] is True for c in fake.of("s1"))   # the first section writes the prefix, the others read it


def test_the_uncached_beat_sheet_request_is_the_same_request_without_the_checkpoint(monkeypatch):
    client = _Client()
    monkeypatch.setattr(llm, "_bedrock", lambda: client)
    monkeypatch.setattr(llm, "PROMPT_CACHE", True)
    monkeypatch.setattr(llm, "_cache_broken", False)
    from engine.v3 import prompts as P
    bs = P.beat_sheet_prompt("How lighthouses work", "## Lighthouse\nA tower with a lamp.", 1.0, P.Case(look="real"))
    schema = stages.beat_sheet_schema(bs.scene_types)
    stages.llm_chat(bs.system, [{"role": "user", "content": bs.user}], schema=schema, max_tokens=8600)
    stages.llm_chat(bs.system, [{"role": "user", "content": bs.user}], schema=schema, max_tokens=8600, cache=False)
    cached, plain = client.bodies
    assert isinstance(cached["system"], list) and cached["system"][0]["cache_control"] == {"type": "ephemeral"} and isinstance(plain["system"], str)
    assert plain["system"] == "".join(b["text"] for b in cached["system"]) and {k: v for k, v in plain.items() if k != "system"} == {k: v for k, v in cached.items() if k != "system"}


# ---------------------------------------------------------------------------------------------- 7 (F20): seconds, stop reason and thinking share per stage, on the video
def test_the_ledger_keeps_seconds_the_thinking_share_and_unusual_stops_per_stage():
    led = stages.Ledger()
    led.timed("s1", 7.26, "x" * 3300, {"tokens_out": 1250, "stop_reason": "end_turn"})          # 1,000 tokens of visible answer in 1,250: a fifth was thinking
    led.timed("s2", 2.0, "x" * 330, {"tokens_out": 100, "stop_reason": "max_tokens"})
    led.timed("s2", 3.04, "x" * 330, {"tokens_out": 100, "stop_reason": "end_turn"})
    led.timed("s4_music", 0.61, "x" * 400, {"tokens_out": 40})                                   # more visible text than tokens: never a negative share
    led.timed("odd", 1.0, "", {})
    assert led.calls_record() == {"odd": [1.0, None, ""], "s1": [7.3, 20, ""], "s2": [5.0, 0, "max_tokens"], "s4_music": [0.6, 0, ""]}
    assert led.summary()["calls"] == led.calls_record() and "calls" not in stages.Ledger().summary()


def test_every_model_call_of_the_planner_is_timed_once_and_an_answer_from_the_checkpoint_is_not():
    from engine.v3 import checkpoint as cp

    def chat(system, messages, **kw):
        time.sleep(0.02)
        return Reply('{"ok": true}', {"cost_usd": 0.01, "tokens_out": 8, "stop_reason": "end_turn"})
    calls = stages.Calls(chat, stages.Ledger(), cp.Checkpoint("k"))
    msgs = [{"role": "user", "content": "x"}]
    calls.call("s1", "sys", msgs)
    calls.call("s1", "sys", msgs)                                            # the same request again: from the checkpoint, no call, no time
    calls.call("s1r", "sys", msgs, cache=False)
    calls.small("research_queries")("sys", "user")
    rec = calls.ledger.calls_record()
    assert sorted(rec) == ["research_queries", "s1", "s1r"] and all(v[2] == "" for v in rec.values()) and all(0.015 < t["s"] < 1.0 for t in calls.ledger.timings.values())
    assert calls.ledger.timings["s1"]["out"] == 8 and calls.ledger.stages["s1"]["calls"] == 2


def test_the_plan_step_stores_the_per_call_record_on_the_video_in_numbers_only(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    fx = D.fixture("en_3min")
    monkeypatch.setattr(stages, "llm_chat", Fake(fx))
    plan_handler.handler({**start_video(plan_env, "h-r308c"), "target_minutes": 3}, None)
    item, plan = D._stored(plan_env, "h-r308c")
    rec = json.loads(item["v3_calls"])
    assert set(rec) == {"t", "len", "step"} and set(rec["t"]) == set(json.loads(item["v3_stages"]))
    assert all(len(v) == 3 and isinstance(v[0], (int, float)) and (v[1] is None or 0 <= v[1] <= 100) and v[2] == "" for v in rec["t"].values())
    assert rec["len"]["s1"][0] == plan_mod.expected_words(3.0) and len(rec["len"]["s1"]) == 4 and set(rec["step"]) == {"plan"} and rec["step"]["plan"] >= 0
    assert len(item["v3_calls"]) < 1500 and "vaccine" not in item["v3_calls"].lower()        # stage names and numbers: no word of the request or the script
    assert plan_handler._v3_attributes({"v3": {"stages": {"s1": {"calls": 1}}}}) == {"v3_stages": '{"s1":[1,0.0,0,0,0,0]}'}   # nothing to add: the row is what it was
    assert plan_handler._v3_attributes({}) == {} and plan_handler._v3_attributes({"v3": {"stages": {"s1": {"calls": 1}}, "calls": {"s" + str(i): [1.0, 10, ""] for i in range(600)}}}) == {"v3_stages": '{"s1":[1,0.0,0,0,0,0]}'}


# ---------------------------------------------------------------------------------------------- 10 (F23): no encyclopedia notes for a personal story of the person's own media
def test_the_rule_is_a_function_of_the_request_and_the_media_only():
    from engine import researcher
    personal = ("Our weekend by the sea", "Mi cumpleaños con la familia", "A video of our trip to Lisbon", "Summarize this for my friends")
    topical = ("Explain how the lighthouse in our photos works", "The history of this castle, with my photos", "Guía de Lisboa con nuestras fotos y consejos", "How much does a rail pass cost? Our trip")
    for text in personal:
        assert researcher.skip_notes_reason(text, own=True) == "personal_story", text
        assert researcher.skip_notes_reason(text, own=False) == "", text                 # no media of the person's own: a topic video, notes as always
    for text in topical:
        assert researcher.skip_notes_reason(text, own=True) == "", text                  # it asks for facts about something: the notes stay
    assert researcher.skip_notes_reason("Explain how lighthouses work", own=True, own_media_only=True) == "own_media_only"   # the person asked for no outside material at all
    assert researcher.skip_notes_reason("Explain how lighthouses work", own=False, own_media_only=True) == ""


def _own_run(prompt, knobs):
    fx = D.fixture("en_3min")
    fx["request"] = {**fx["request"], "prompt": prompt}
    gather, fetched = _gather_counter(fx["notes"])
    ai_knobs.set(knobs)
    fake = Fake(fx)
    real = research.gather_notes
    research.gather_notes = gather
    try:
        res = v3.direct(prompt, minutes=3.0, options=None, language="en", music_tracks=D.TRACKS, chat=fake, ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}",
                        video_assets=[{"id": "V1", "clip": "c1", "w": 1920, "h": 1080, "duration": 5.0, "audio": False, "key": "k", "summary": "two people walk on a beach"}])
    finally:
        research.gather_notes = real
        ai_knobs.set(None)
    return res, fake, fetched


def test_a_personal_story_of_own_media_is_written_without_encyclopedia_notes_and_a_topic_request_keeps_them():
    from engine.v3.prompts import snippets
    res, fake, fetched = _own_run("Our weekend by the sea", None)
    assert len(fetched) == 1 and "## Vaccine" in fake.of("s1")[0]["user"] and "notes_skipped" not in res["research"]      # knob off: fetched and sent, as before
    res, fake, fetched = _own_run("Our weekend by the sea", {"ai_skip_encyclopedia_personal": True})
    assert fetched == [] and res["research"]["notes_skipped"] == "personal_story" and res["plan"]["planner"] == "v3"
    assert "## Vaccine" not in fake.of("s1")[0]["user"] and snippets.notes_snippet("") in fake.of("s1")[0]["user"]          # the writer is told there are none, in the words it always was
    assert all("Grounding notes" not in c["user"] for c in fake.of("s2")) and not fake.of("small")                         # nothing sent again to the props call; no query call
    assert res["plan"]["sources"] == []
    res, fake, fetched = _own_run("Explain how tides work, with our clip from the beach", {"ai_skip_encyclopedia_personal": True})
    assert len(fetched) == 1 and "## Vaccine" in fake.of("s1")[0]["user"] and "notes_skipped" not in res["research"]      # a request for facts keeps its notes


def test_a_topic_video_without_own_media_is_not_touched_by_the_knob():
    fx = D.fixture("en_3min")
    old, fake_old = D.run(fx)
    ai_knobs.set({"ai_skip_encyclopedia_personal": True})
    new, fake = D.run(fx)
    assert fake.of("s1")[0]["user"] == fake_old.of("s1")[0]["user"] and _no_ids(new["plan"]) == _no_ids(old["plan"]) and "notes_skipped" not in new["research"]


# ---------------------------------------------------------------------------------------------- 8 (F18): the clip description with an output schema
def test_the_clip_description_is_asked_with_a_schema_and_no_second_try_only_when_the_record_says_so(monkeypatch):
    import vidup_analyse as W
    asked = []

    def complete(system, user, **kw):
        asked.append(kw)
        return ("not json" if len(asked) % 2 else '{"seconds": ["a beach with two people walking"], "summary": "Two people walk on a beach."}'), {"cost_usd": 0.0004, "stop_reason": "end_turn", "tokens_out": 30}
    monkeypatch.setattr(llm, "complete", complete)
    W._JUDGE.describe_schema = False
    d, cost = W.describe(b"jpeg", 1, [0.5])
    assert len(asked) == 2 and all("output_format" not in k and "thinking" not in k for k in asked) and d["summary"] and cost == pytest.approx(0.0008)   # as before: a broken answer is paid for twice
    asked.clear()
    W._JUDGE.describe_schema = True
    try:
        d, cost = W.describe(b"jpeg", 1, [0.5])
        assert len(asked) == 1 and asked[0]["output_format"] == W.DESCRIBE_SCHEMA and asked[0]["thinking"] == "off" and asked[0]["max_tokens"] == W.DESCRIBE_MAX_TOKENS and asked[0]["effort"] == "medium"
        assert d == {} and cost == pytest.approx(0.0004)                                       # an answer that still cannot be read is not asked for again
        d, _ = W.describe(b"jpeg", 1, [0.5])
        assert d == {"seconds": ["a beach with two people walking"], "summary": "Two people walk on a beach."}
    finally:
        W._JUDGE.describe_schema = False
    assert set(W.DESCRIBE_SCHEMA["properties"]) == {"seconds", "summary"} and '{"seconds": ["<line for second 1>", ...], "summary": "<summary>"}' in W.DESCRIBE_SYSTEM   # the schema is the shape the prompt always asked for


def test_the_knob_rides_on_the_clip_record_because_the_worker_cannot_read_it():
    root = os.path.join(os.path.dirname(__file__), "..", "lambdas")
    api = open(os.path.join(root, "vidup_api.py"), encoding="utf-8").read()
    prep = open(os.path.join(root, "common", "vidup_prepare.py"), encoding="utf-8").read()
    worker = open(os.path.join(root, "vidup_analyse.py"), encoding="utf-8").read()
    for src in (api, prep):
        assert '{"describe_schema": True} if cfg.get("ai_describe_schema") is True else {}' in src
    assert '_JUDGE.describe_schema = rec.get("describe_schema") is True' in worker and "plans.config" not in worker
    assert plans.clean_config({})["ai_describe_schema"] is True and plans.clean_config({"ai_describe_schema": False})["ai_describe_schema"] is False
