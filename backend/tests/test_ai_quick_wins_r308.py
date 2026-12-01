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
        assert kw.get("thinking") == "off" and kw["effort"] == "low", name
    assert _picker_calls()[-1][2] is False                                  # the library QA still fails closed on an answer it cannot read


def test_thinking_off_reaches_the_request_as_disabled_for_haiku_and_changes_nothing_else(monkeypatch):
    client = _Client()
    monkeypatch.setattr(llm, "_bedrock", lambda: client)
    llm.complete("s", "u", max_tokens=300, temperature=0.0, model=llm.REVIEW_MODEL, effort="low")
    llm.complete("s", "u", max_tokens=300, temperature=0.0, model=llm.REVIEW_MODEL, effort="low", **{"thinking": "off"})
    before, after = client.bodies
    assert "thinking" not in before and after.pop("thinking") == {"type": "disabled"} and after == before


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
