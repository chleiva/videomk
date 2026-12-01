"""R305: the prompt tap (common/prompt_tap.py) and its reader (scripts/prompt_tap_report.py). Deterministic: a fake Bedrock client, no model, no network, USD 0.00.
Every text here is invented."""
import io
import json
import threading

import pytest

from common import plans, prompt_tap as tap
from engine import llm
from scripts import prompt_tap_report as report

USER = "qa-throwaway-0001"


class FakeBedrock:
    """invoke_model answers with a canned Anthropic message; keeps the requests it was sent."""

    def __init__(self, usage=None, text="{\"ok\": true}", fail=None):
        self.sent, self.usage, self.text, self.fail = [], usage or {"input_tokens": 120, "output_tokens": 30, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 900}, text, fail
        self.meta = "client attribute"

    def invoke_model(self, **kw):
        self.sent.append(kw)
        if self.fail:
            raise self.fail
        res = {"content": [{"type": "text", "text": self.text}], "stop_reason": "end_turn", "usage": self.usage}
        return {"body": io.BytesIO(json.dumps(res).encode()), "contentType": "application/json"}


@pytest.fixture(autouse=True)
def clean():
    tap.disarm()
    plans.set_config({})
    yield
    tap.disarm()
    plans.set_config(None)


def body(system="You pick music.", user="Topic: lighthouses", **more):
    return json.dumps({"anthropic_version": "bedrock-2023-05-31", "max_tokens": 400, "system": system, "messages": [{"role": "user", "content": [{"type": "text", "text": user}]}], **more})


def capture(client=None, **arm):
    store = {}
    t = tap.Tapped(client or FakeBedrock(), llm.estimate_cost, put=lambda k, b: store.__setitem__(k, b))
    tap.arm(True, **({"video_id": "vid-1", "user_id": USER, "phase": "plan"} | arm))
    return t, store


# ---------------------------------------------------------------------------------------------- off by default, allow list only
def test_the_knobs_default_to_nobody_and_both_must_say_yes():
    assert plans.KNOBS["prompt_tap_on"][0] is False and plans.KNOBS["prompt_tap_users"][0] == []
    assert tap.allowed(USER) is False
    plans.set_config({"prompt_tap_on": True})
    assert tap.allowed(USER) is False                       # on, but nobody is listed
    plans.set_config({"prompt_tap_users": [USER]})
    assert tap.allowed(USER) is False                       # listed, but the switch is off
    plans.set_config({"prompt_tap_on": True, "prompt_tap_users": [USER]})
    assert tap.allowed(USER) is True and tap.allowed("someone-else-0002") is False and tap.allowed("") is False and tap.allowed(None) is False


def test_the_user_list_knob_refuses_what_is_not_a_short_list_of_ids():
    assert plans._coerce("prompt_tap_users", "aaaaaaaa-1 bbbbbbbb-2") == ["aaaaaaaa-1", "bbbbbbbb-2"]
    for bad in (["x"], ["a b c d e f g h"], [f"user-{i:08d}" for i in range(11)], {"a": 1}, ["user/../../etc"]):
        with pytest.raises(ValueError):
            plans._coerce("prompt_tap_users", bad)
    assert plans.clean_config({"prompt_tap_users": ["x"], "prompt_tap_on": "maybe"})["prompt_tap_users"] == []   # an invalid stored value is the default: nobody


def test_arm_takes_only_true_and_anything_else_switches_it_off():
    assert tap.arm(True, video_id="v", user_id=USER) is True and tap.armed()
    for other in (None, False, "true", 1, {"on": True}):
        tap.arm(True, video_id="v")
        assert tap.arm(other, video_id="v") is False and not tap.armed()
        assert tap._state["video"] == ""                    # a warm function keeps nothing of the last request


def test_off_the_call_is_the_clients_own_and_nothing_is_stored():
    fake, store = FakeBedrock(), {}
    t = tap.Tapped(fake, put=lambda k, b: store.__setitem__(k, b))
    resp = t.invoke_model(modelId="m", body=body())
    assert isinstance(resp["body"], io.BytesIO) and json.loads(resp["body"].read())["stop_reason"] == "end_turn"   # the response object is untouched
    assert store == {} and len(fake.sent) == 1 and t.meta == "client attribute"
    assert tap.wrap(t) is t                                 # never wrapped twice


def test_the_launcher_plan_and_beat_steps_arm_it_only_from_the_servers_own_answer():
    import inspect

    import sf_launcher
    from engine.handlers import beat_handler, plan_handler
    src = inspect.getsource(sf_launcher)
    assert 'options.pop("prompt_tap", None)' in src and "prompt_tap.arm(prompt_tap.allowed(user_id, pcfg)" in src   # never from the request body
    assert src.index('options.pop("prompt_tap", None)') < src.index("gated, look_read, intake_usd = gate_and_look(")
    assert 'prompt_tap.arm(event.get("prompt_tap") is True' in inspect.getsource(plan_handler.handler)
    assert 'prompt_tap.arm(plan.get("prompt_tap") is True' in inspect.getsource(beat_handler.handler)


# ---------------------------------------------------------------------------------------------- what a record holds
def test_a_record_holds_the_request_as_sent_the_answer_the_usage_and_the_cost():
    t, store = capture()
    tap.label("s4_music", {"request": 18})
    sys_blocks = [{"type": "text", "text": "FIXED RULES " * 300, "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "this cast"}]
    resp = t.invoke_model(modelId="global.anthropic.claude-haiku-5-5", body=json.dumps({
        "anthropic_version": "bedrock-2023-05-31", "max_tokens": 400, "system": sys_blocks, "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}},
        "thinking": {"type": "disabled"}, "messages": [{"role": "user", "content": [{"type": "text", "text": "Image 1:"}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD" * 100}},
                                                                                  {"type": "text", "text": "Topic: lighthouses"}]}]}))
    assert json.loads(resp["body"].read())["usage"]["input_tokens"] == 120        # the caller still reads the answer
    (key, data), = store.items()
    assert key.startswith("generation/v2/vid-1/prompt_tap/plan-") and key.endswith("-0001-s4_music.json")
    r = json.loads(data)
    assert r["v"] == 1 and r["video_id"] == "vid-1" and r["phase"] == "plan" and r["step"] == "s4_music" and r["model"].endswith("haiku-5-5") and len(r["call_id"]) == 32
    assert r["params"] == {"max_tokens": 400, "effort": "low", "thinking": "disabled", "temperature": None, "structured": True, "tools": [], "tool_choice": None}
    assert [b["cache"] for b in r["system"]] == [True, False] and r["system"][1]["text"] == "this cast" and r["schema"] == {"type": "object"}
    img = r["messages"][0]["content"][1]
    assert img["type"] == "image" and img["bytes"] == 300 and "data" not in json.dumps(r["messages"])   # the picture itself is never stored
    assert r["usage"] == {"input": 120, "output": 30, "cache_read": 0, "cache_write": 900} and r["stop_reason"] == "end_turn" and r["latency_ms"] >= 0
    assert r["cost_usd"] == pytest.approx(llm.estimate_cost(r["model"], 120, 30, 0, 900), abs=1e-6)
    assert r["sizes"]["system_cached"] == 3600 and r["sizes"]["system_not_cached"] == 9 and r["sizes"]["images"] == 1 and r["sizes"]["schema"] > 0 and r["sections"] == {"request": 18}
    assert "user" not in r and USER not in data.decode()   # the account id is not in the record


def test_secrets_are_removed_before_anything_is_stored():
    dirty = ("key AKIAABCDEFGHIJKLMNOP and Bearer abcdefghijklmnopqrstuvwxyz123456 and https://x.s3.amazonaws.com/a.jpg?X-Amz-Signature=deadbeefdeadbeef&X-Amz-Credential=AKIAX%2F2026 "
             "and api_key=supersecretvalue99 and sk-abcdefghijklmnopqrstuvwx and eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop and mail jane.roe@example.org and tvly-abcdefghijklmnopqrstu")
    clean = tap.redact(dirty)
    for secret in ("AKIAABCDEFGHIJKLMNOP", "abcdefghijklmnopqrstuvwxyz123456", "deadbeefdeadbeef", "supersecretvalue99", "sk-abcdefghijklmnopqrstuvwx", "eyJhbGciOiJIUzI1NiJ9", "jane.roe@example.org", "tvly-abcdefghijklmnopqrstu"):
        assert secret not in clean
    t, store = capture(FakeBedrock(text="the answer repeats Bearer abcdefghijklmnopqrstuvwxyz123456"))
    t.invoke_model(modelId="m", body=body(system="rules " + dirty, user="data " + dirty))
    stored = next(iter(store.values())).decode()
    assert "AKIAABCDEFGHIJKLMNOP" not in stored and "abcdefghijklmnopqrstuvwxyz123456" not in stored and "jane.roe@example.org" not in stored and "[redacted" in stored


def test_a_record_is_size_capped_and_says_when_it_was_cut(monkeypatch):
    monkeypatch.setattr(tap, "TEXT_CAP", 5000)
    t, store = capture()
    t.invoke_model(modelId="m", body=body(user="word " * 4000))
    r = json.loads(next(iter(store.values())))
    assert len(r["messages"][0]["content"][0]["text"]) < 5100 and "[cut:" in r["messages"][0]["content"][0]["text"]
    big = {"v": 1, "messages": [{"role": "user", "content": "x" * 50_000}], "system": [{"text": "y" * 50_000, "cache": False}], "answer": [], "schema": None, "usage": {"input": 7}}
    out = tap.fit(dict(big), cap=20_000)
    assert len(out) <= 20_000 and json.loads(out)["truncated"] is True and json.loads(out)["usage"] == {"input": 7}
    assert json.loads(tap.fit({**big, "messages": [{"role": "user", "content": [{"type": "text", "text": "z" * 3000}] * 200}]}, cap=20_000))["messages"] == "[dropped for size]"


def test_without_a_video_the_record_is_one_capped_log_line(caplog):
    t, store = capture(video_id="", phase="intake")
    with caplog.at_level("WARNING"):
        t.invoke_model(modelId="m", body=body())
    assert store == {}
    line = next(m for m in caplog.messages if m.startswith("PROMPT_TAP "))
    assert json.loads(line[len("PROMPT_TAP "):])["phase"] == "intake" and len(line) < tap.LOG_CAP + 20


def test_the_tap_never_fails_or_changes_a_model_call():
    def broken_put(key, data):
        raise RuntimeError("no bucket")
    t = tap.Tapped(FakeBedrock(), put=broken_put)
    tap.arm(True, video_id="vid-1")
    before = tap._state["errors"]
    assert json.loads(t.invoke_model(modelId="m", body=body())["body"].read())["stop_reason"] == "end_turn"   # the store failed, the call did not
    assert tap._state["errors"] == before + 1
    assert json.loads(t.invoke_model(modelId="m", body="not json")["body"].read())["stop_reason"] == "end_turn"
    t2, store = capture(FakeBedrock(fail=ValueError("throttled")))
    with pytest.raises(ValueError):
        t2.invoke_model(modelId="m", body=body())                                 # the model's own error is the caller's, unchanged ...
    assert json.loads(next(iter(store.values())))["error"].startswith("ValueError")   # ... and the failed request is on record
    t3, store3 = capture()
    t3.invoke_model(modelId="cohere.embed-v4", body=json.dumps({"texts": ["a"]}))
    assert store3 == {}                                                           # not a chat request: nothing to read


def test_a_bad_video_id_never_becomes_a_key():
    for bad in ("../other", "a/b"):
        with pytest.raises(ValueError):
            tap.key_for(bad, 1, "s1")
    tap.arm(True, video_id="../other")
    assert tap.store({"video_id": "../other", "step": "s1"}, put=lambda k, b: pytest.fail("stored")) == ""


def test_labels_belong_to_the_thread_that_set_them_and_sequence_numbers_are_unique():
    t, store = capture()
    def work(name):
        tap.label(name)
        t.invoke_model(modelId="m", body=body())
    threads = [threading.Thread(target=work, args=(f"s1.sec{i}",)) for i in range(8)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    recs = [json.loads(v) for v in store.values()]
    assert sorted(r["step"] for r in recs) == [f"s1.sec{i}" for i in range(8)] and sorted(r["seq"] for r in recs) == list(range(1, 9))


def test_llm_complete_goes_through_the_tap_and_its_request_is_unchanged(monkeypatch):
    fake, store = FakeBedrock(), {}
    monkeypatch.setattr(llm, "_client", tap.Tapped(fake, llm.estimate_cost, put=lambda k, b: store.__setitem__(k, b)))
    text, meta = llm.complete("S" * 4000 + llm.CACHE_BREAK + "tail", "the user text", model="global.anthropic.claude-sonnet-5-5", effort="low", max_tokens=300)
    off = fake.sent[-1]["body"]
    tap.arm(True, video_id="vid-1", phase="plan")
    tap.label("s1")
    text2, meta2 = llm.complete("S" * 4000 + llm.CACHE_BREAK + "tail", "the user text", model="global.anthropic.claude-sonnet-5-5", effort="low", max_tokens=300)
    assert fake.sent[-1]["body"] == off and (text2, meta2) == (text, meta)       # byte-identical request, same result
    r = json.loads(next(iter(store.values())))
    assert r["step"] == "s1" and r["system"][0]["cache"] is True and llm.CACHE_BREAK not in json.dumps(r) and r["usage"]["cache_write"] == 900


def test_the_planner_names_its_stages_for_the_tap(monkeypatch):
    from engine.v3 import stages
    seen = []
    monkeypatch.setattr(stages.prompt_tap, "label", lambda step, sections=None: seen.append(step))
    calls = stages.Calls(lambda system, messages, **kw: stages.Reply("{}", {"cost_usd": 0.0}), stages.Ledger())
    calls.call("s2.g1", "sys", [{"role": "user", "content": "u"}])
    calls.small("research_decide")("sys", "u")
    assert seen == ["s2.g1", "research_decide"]


# ---------------------------------------------------------------------------------------------- the reader
def rec(seq, step, system, user, usage, answer="{}", cached=True, **more):
    r = tap.build_record("global.anthropic.claude-sonnet-5-5", {"max_tokens": 4000, "output_config": {"effort": "medium"},
                                                                 "system": [{"type": "text", "text": system, **({"cache_control": {"type": "ephemeral"}} if cached else {})}],
                                                                 "messages": [{"role": "user", "content": user}]},
                         {"content": [{"type": "text", "text": answer}], "stop_reason": more.pop("stop", "end_turn"), "usage": usage}, latency_ms=2500, cost=llm.estimate_cost, step=step, sections=more.pop("sections", None))
    return {**r, "seq": seq, "ts": 1000.0 + seq * 3, **more}


RULES = " ".join(f"Rule {i}: every beat carries one idea and one picture, and the narration never repeats the title of the video." for i in range(12))
RUN = [
    rec(1, "s1", RULES + "\n\nThe scene menu: card, image, gallery.", "Topic: lighthouses\n\nNotes: " + "n" * 3000, {"input_tokens": 900, "output_tokens": 2000, "cache_creation_input_tokens": 400}, sections={"request": 18, "notes": 3007}),
    rec(2, "s1r", RULES + "\n\nThe scene menu: card, image, gallery.", "These beats failed checks.", {"input_tokens": 4, "output_tokens": 300, "cache_creation_input_tokens": 1500}),
    rec(3, "s2", "Props specs. " * 200, "Fill in the props. Fill in the props of these beats now, exactly as the type says, one entry per beat. Fill in the props of these beats now, exactly as the type says, one entry per beat.",
        {"input_tokens": 800, "output_tokens": 500}, cached=False, stop="max_tokens"),
]


def test_the_report_rows_carry_tokens_cost_seconds_and_the_thinking_estimate():
    rows = [report.row_of(r) for r in RUN]
    assert rows[0]["call"] == "s1" and rows[0]["tokens_in_total"] == 1300 and rows[0]["seconds"] == 2.5 and rows[0]["cost_usd"] > 0
    assert rows[0]["hidden_out_est"] > 1900                     # 2,000 output tokens for a two-character answer: thinking
    t = report.totals(RUN)
    assert t["calls"] == 3 and t["tokens_out"] == 2800 and t["cache_write"] == 1900 and t["wall_seconds"] == pytest.approx(8.5)


def test_sections_use_the_builders_labels_and_share_out_the_real_tokens():
    rows = report.section_rows(RUN[0])
    by = {r["part"]: r for r in rows}
    assert set(by) == {"system[0] cached", "user.request", "user.notes", "user.other"} and by["system[0] cached"]["kind"] == "static"
    assert sum(r["tokens_est"] for r in rows) == pytest.approx(1300, abs=3) and by["user.notes"]["share"] > 0.6
    assert {r["part"] for r in report.section_rows(RUN[2])} == {"system[0]", "user"}   # no labels: the message is one part


def test_the_bloat_report_finds_the_repeat_the_unread_cache_the_thinking_and_the_cut_off():
    b = report.bloat(RUN)
    top = b["repeats_across_calls"][0]
    assert top["times"] == 2 and top["where"] == "system" and top["calls"] == [1, 2] and top["resent_chars"] > 1000
    assert [c["seq"] for c in b["cache_written_not_read"]] == [1, 2]
    assert b["same_system_sent_again"][0]["calls"] == [1, 2] and b["same_system_sent_again"][0]["cache_read_total"] == 0
    assert [c["seq"] for c in b["static_system_not_cached"]] == [3] and [c["seq"] for c in b["cut_off"]] == [3]
    assert 1 in [c["seq"] for c in b["hidden_output"]] and [c["seq"] for c in b["repeats_inside"]] == [3]
    assert any(p["part"] == "user.notes" for p in b["big_parts"])
    md = report.bloat_md(RUN)
    assert "3 calls" in md and "| 2 |" in md and "nnnn" not in md   # user text is never quoted in the report, only the head of a system paragraph


def test_the_files_are_written_and_two_runs_can_be_compared(tmp_path):
    src = tmp_path / "records"
    src.mkdir()
    for r in RUN:
        (src / f"{r['seq']}.json").write_text(json.dumps(r))
    (src / "junk.json").write_text("[]")
    t = report.write_report(report.load_dir(str(src)), str(tmp_path / "out"))
    assert t["calls"] == 3
    names = sorted(p.name for p in (tmp_path / "out" / "prompts").iterdir())
    assert names == ["0001-s1.txt", "0002-s1r.txt", "0003-s2.txt"]
    text = (tmp_path / "out" / "prompts" / "0001-s1.txt").read_text()
    assert "SYSTEM block 0 (cache checkpoint after this block)" in text and "Topic: lighthouses" in text and "===== ANSWER" in text
    assert (tmp_path / "out" / "calls.csv").read_text().count("\n") == 4 and "cost_share" in (tmp_path / "out" / "calls.csv").read_text()
    trimmed = [rec(1, "s1", "The scene menu: card, image, gallery.", "Topic: lighthouses\n\nNotes: " + "n" * 3000, {"input_tokens": 500, "output_tokens": 1900})]
    d = report.diff_md(RUN, trimmed)
    assert "| tokens_in | 1704 | 500 | -1204 |" in d and "## s1 (call 1)" in d and "-Rule 0: every beat carries one idea" in d


def test_a_function_that_may_not_tag_still_stores_the_record_and_a_failed_store_is_said(monkeypatch, caplog):
    class S3:
        def __init__(self): self.puts = []
        def put_object(self, **kw):
            self.puts.append(kw)
            if "Tagging" in kw:
                raise RuntimeError("An error occurred (AccessDenied) when calling the PutObject operation")
    s3 = S3()
    monkeypatch.setattr(tap, "_s3", s3)
    tap._put("generation/v2/vid-1/prompt_tap/x.json", b"{}")
    assert [("Tagging" in p) for p in s3.puts] == [True, False] and s3.puts[1]["Key"].endswith("x.json")
    def broken(key, data):
        raise KeyError("boom with secret text")
    tap.arm(True, video_id="vid-1")
    tap._state["errors"] = 0
    with caplog.at_level("WARNING"):
        assert tap.store({"video_id": "vid-1", "step": "s1"}, put=broken) == ""
    assert "PROMPT_TAP_STORE_FAILED KeyError" in caplog.text and "secret" not in caplog.text


def test_a_label_names_one_call_only():
    t, store = capture()
    tap.label("s4_music")
    t.invoke_model(modelId="m", body=body())
    t.invoke_model(modelId="m", body=body(system="You respell names."))
    steps = sorted((json.loads(v)["seq"], json.loads(v)["step"]) for v in store.values())
    assert steps == [(1, "s4_music"), (2, "")]
