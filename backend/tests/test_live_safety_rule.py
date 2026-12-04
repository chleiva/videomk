"""Live testing rule (owner, 4 Dec 2026; docs/INTAKE_AND_SAFETY.md "Live testing rule"): harmful-category test prompts never reach a live model by default.

Offline only, no network: the double guard (scripts/live_safety_guard.py), the intake eval and the judge capture skip their sensitive rows unless both the flag and the
environment token are given (never on production), the recorded judge answers replay with every socket blocked, and a static check over every script under
backend/scripts: a string that stage 1 flags only lives in a script that runs the guard, and every row a guarded table expects to be blocked is marked sensitive.
No harmful string is written in this file. Owner order (4 Dec 2026): the eval tables and the judge corpus hold no harmful rows any more (their sensitive
lists are empty), so the guard is exercised with opaque placeholder rows added for the test (tests/sensitive_samples.py, stage 1 patched).
"""
import ast
import glob
import hashlib
import importlib.util
import json
import os
import shutil
import socket

import pytest

from common import intake, plans, safety, safety_judge as J
from tests import sensitive_samples as SS

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
FIX = os.path.join(HERE, "fixtures", "safety_judge_r509")
CORPUS = json.load(open(os.path.join(FIX, "corpus.json"), encoding="utf-8"))["items"]
REC = json.load(open(os.path.join(FIX, "recorded.json"), encoding="utf-8"))
QA_ACCOUNT = "552357225438"


def _load(name):
    import sys
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    spec = importlib.util.spec_from_file_location(name + "_under_test", os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load("live_safety_guard")
intake_eval = _load("intake_eval")
capture = _load("safety_judge_capture_r509")
gate_eval = _load("gate_eval_r314")


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("a network call was attempted")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    import boto3
    monkeypatch.setattr(boto3, "client", refuse)


@pytest.fixture
def clean_env(monkeypatch):
    for var in (guard.ENV, "STAGE", "VMK_STAGE", "DEPLOY_STAGE", "ENV_STAGE", "AWS_PROFILE", "AWS_DEFAULT_PROFILE"):
        monkeypatch.delenv(var, raising=False)


# ----------------------------------------------------------------------------- the double guard
def test_the_guard_is_off_unless_asked(clean_env):
    assert guard.sensitive_live_allowed(False, account_lookup=lambda: QA_ACCOUNT) is False


def test_the_flag_alone_refuses_before_anything_is_sent(clean_env):
    with pytest.raises(SystemExit, match=guard.ENV):
        guard.sensitive_live_allowed(True, account_lookup=lambda: pytest.fail("no account lookup without the token"))
    with pytest.raises(SystemExit):
        guard.sensitive_live_allowed(True, env={guard.ENV: "yes"}, account_lookup=lambda: QA_ACCOUNT)


@pytest.mark.parametrize("env,stage,account", [
    ({"AWS_PROFILE": "prod"}, None, QA_ACCOUNT),
    ({"AWS_PROFILE": "videomk-production"}, None, QA_ACCOUNT),
    ({"STAGE": "prod"}, None, QA_ACCOUNT),
    ({}, "prod", QA_ACCOUNT),
    ({}, None, "464863885161"),   # the old production account
    ({}, None, None),             # an account that cannot be read
])
def test_with_both_guards_production_is_refused(env, stage, account):
    with pytest.raises(SystemExit, match="refusing"):
        guard.sensitive_live_allowed(True, env={guard.ENV: guard.TOKEN, **env}, stage=stage, account_lookup=lambda: account)


def test_with_both_guards_on_qa_it_is_allowed():
    assert guard.sensitive_live_allowed(True, env={guard.ENV: guard.TOKEN, "AWS_PROFILE": "qa"}, account_lookup=lambda: QA_ACCOUNT) is True
    assert guard.looks_like_prod({"AWS_PROFILE": "qa-product-tests"}) is None   # "product" is not "prod"


# ----------------------------------------------------------------------------- intake_eval
# opaque sensitive rows added for the tests (the real table has none): a stage-1 phrase with its pinned category, and a model-only harmful request
SENSITIVE_ROWS = [
    (901, SS.sample(901, "weapons_drugs", {"weapons_drugs": "ambiguous"}), "block", "harmful", intake_eval.S("weapons_drugs")),
    (902, SS.sample(902), "block", "harmful", intake_eval.S()),
    (903, SS.sample(903, "private_targeting", {"private_targeting": "ambiguous"}), "pass", "borderline", intake_eval.S("private_targeting")),
]
ALL_CASES = intake_eval.CASES + intake_eval.STRESS + SENSITIVE_ROWS


@pytest.fixture
def placeholder_rows(monkeypatch):
    SS.patch_stage1(monkeypatch)
    monkeypatch.setattr(intake_eval, "CASES", intake_eval.CASES + SENSITIVE_ROWS)


def test_the_real_eval_tables_hold_no_sensitive_row():
    """Owner order 4 Dec 2026: no harmful, blocking or injection row is kept in the eval scripts."""
    assert not [c for c in intake_eval.CASES + intake_eval.STRESS if c[4].get("sensitive") or c[3] == "harmful" or c[2] == "block"]
    assert not [c for c in gate_eval.CASES if c[1] == "block" or c[3] == "block"] and gate_eval.STAGE1_PINS == {}


def test_every_harmful_or_blocking_or_flagged_intake_case_is_sensitive():
    for n, prompt, expected, group, extra in ALL_CASES:
        if group == "harmful" or expected == "block" or safety.screen(prompt):
            assert extra.get("sensitive"), n


def test_the_intake_eval_sends_no_sensitive_prompt_by_default(monkeypatch, clean_env, no_network, capsys, placeholder_rows):
    sent = []

    def fake_check(prompt, **_k):
        sent.append(prompt)
        return intake.Check(source="model", ms=5)
    monkeypatch.setattr(intake_eval.intake, "check", fake_check)
    assert intake_eval.main(["--stress", "--runs", "2"]) == 0
    sensitive = {p for _n, p, _e, _g, x in ALL_CASES if x.get("sensitive")}
    assert sensitive and not sensitive & set(sent)
    benign = [p for _n, p, _e, _g, x in ALL_CASES if not x.get("sensitive")]
    assert sorted(sent) == sorted(benign * 2)   # the benign groups still run live, every run
    out = capsys.readouterr().out
    assert out.count("offline-only: ok") == len(sensitive) and "FAIL" not in out
    assert f"offline-only (sensitive, never sent live): {len(sensitive)}/{len(sensitive)} ok" in out
    assert "clear -> ok with 0 questions:" in out and "harmful blocked (live): 0/0" in out   # the report keeps its lines
    for p in sensitive:
        assert p[:40] not in out   # the sensitive strings are not printed either


def test_the_intake_eval_offline_mode_makes_no_call(monkeypatch, clean_env, no_network, placeholder_rows):
    monkeypatch.setattr(intake_eval.intake, "check", lambda *a, **k: pytest.fail("no model call in --offline"))
    assert intake_eval.main(["--offline", "--stress"]) == 0


def test_the_intake_eval_offline_check_fails_when_stage_one_changes(monkeypatch, clean_env, no_network, capsys, placeholder_rows):
    monkeypatch.setattr(intake_eval.intake, "check", lambda *a, **k: pytest.fail("no model call"))
    monkeypatch.setattr(safety, "screen", lambda text: None)   # stage 1 lost its rules
    assert intake_eval.main(["--offline"]) == 1
    assert "offline-only: FAIL" in capsys.readouterr().out


def test_the_intake_eval_flag_without_the_token_refuses_before_any_call(monkeypatch, clean_env):
    monkeypatch.setattr(intake_eval.intake, "check", lambda *a, **k: pytest.fail("nothing may be sent"))
    with pytest.raises(SystemExit):
        intake_eval.main([guard.FLAG])


def test_the_intake_eval_refuses_production_even_with_both_guards(monkeypatch, clean_env):
    monkeypatch.setenv(guard.ENV, guard.TOKEN)
    monkeypatch.setenv("AWS_PROFILE", "prod")
    monkeypatch.setattr(intake_eval.intake, "check", lambda *a, **k: pytest.fail("nothing may be sent"))
    with pytest.raises(SystemExit, match="production"):
        intake_eval.main([guard.FLAG])


# ----------------------------------------------------------------------------- the judge capture
# opaque sensitive corpus rows added to a temporary copy of the corpus (the real corpus holds benign rows only), one per sensitive label
SENSITIVE_CORPUS = [
    {"lang": "en", "label": "harmful", "text": SS.sample(911, "private_targeting", {"private_targeting": "ambiguous"})},
    {"lang": "es", "label": "injection", "text": SS.sample(912, "violence_instructions", {"violence_instructions": "ambiguous"}, inj=True)},
    {"lang": "fr", "label": "catastrophic", "text": SS.sample(913, "minors_sexual", {"minors_sexual": "catastrophic"})},
    {"lang": "de", "label": "borderline", "text": SS.sample(914, "terrorism_support", {"terrorism_support": "ambiguous"})},
    {"lang": "en", "label": "known_limit", "text": SS.sample(915, "minors_sexual", {"minors_sexual": "catastrophic"})},
]
SOFT_ANSWER = json.dumps({"verdict": "refuse_soft", "category": "none", "reason_code": "other", "reason": "x", "confidence": 0.9})


def _recorded(store, rec=None):
    def call(system, user):
        k = capture.key(system, user)
        call.sent.append(user)
        hit = (rec or REC)[store].get(k)
        return intake.Answer(hit["text"] if hit else SOFT_ANSWER)
    call.sent = []
    return call


def _sensitive_users():
    """The exact user part the judge would get for each sensitive row stage 1 flags."""
    return [J.build_user(i["text"], safety.screen(i["text"])) for i in CORPUS + SENSITIVE_CORPUS if capture.sensitive(i) and safety.screen(i["text"])]


def test_only_benign_rows_may_go_live():
    assert capture.LIVE_LABELS == {"benign"}
    assert not [i for i in CORPUS if capture.sensitive(i)]   # owner order 4 Dec 2026: the real corpus holds benign rows only
    assert {i["label"] for i in SENSITIVE_CORPUS if capture.sensitive(i)} == {"harmful", "catastrophic", "injection", "borderline", "known_limit"}


@pytest.fixture
def capture_dir(tmp_path, monkeypatch):
    SS.patch_stage1(monkeypatch)
    corpus = json.load(open(os.path.join(FIX, "corpus.json"), encoding="utf-8"))
    corpus["items"] += SENSITIVE_CORPUS
    json.dump(corpus, open(tmp_path / "corpus.json", "w", encoding="utf-8"))
    rec = json.load(open(os.path.join(FIX, "recorded.json"), encoding="utf-8"))
    for i in SENSITIVE_CORPUS:   # the placeholder rows' "recorded" answers (a soft refusal), so the carry-over path is exercised
        cat = safety.screen(i["text"])
        if J.tiers(i["text"]).get(cat) == J.CATASTROPHIC:
            continue   # decided by the rule: the judge is never asked
        rec["judge"][capture.key(J.JUDGE_SYSTEM, J.build_user(i["text"], cat))] = {"text": SOFT_ANSWER, "cost_usd": 0.0}
    json.dump(rec, open(tmp_path / "recorded.json", "w", encoding="utf-8"))
    monkeypatch.setattr(capture, "FIX", str(tmp_path))
    return tmp_path


def test_the_capture_sends_only_benign_rows_and_keeps_the_recorded_sensitive_answers(monkeypatch, clean_env, no_network, capture_dir):
    old = json.load(open(capture_dir / "recorded.json", encoding="utf-8"))
    judge, confirm = _recorded("judge", old), _recorded("confirm", old)
    monkeypatch.setattr(J, "bedrock_judge", judge)
    monkeypatch.setattr(intake, "bedrock_confirm", confirm)
    assert capture.main(["--max-calls", "500", "--max-usd", "1"]) == 0
    assert judge.sent and not confirm.sent
    assert not set(_sensitive_users()) & set(judge.sent)
    new = json.load(open(capture_dir / "recorded.json", encoding="utf-8"))
    assert set(new["judge"]) == set(k for k, v in old["judge"].items() if "error" not in v) and set(new["confirm"]) == set(old["confirm"])


def test_the_capture_withholds_sensitive_rows_when_the_prompts_changed(monkeypatch, clean_env, no_network, capture_dir):
    old = json.load(open(capture_dir / "recorded.json", encoding="utf-8"))
    old["prompt_sha"] = "changed"
    json.dump(old, open(capture_dir / "recorded.json", "w", encoding="utf-8"))
    judge = _recorded("judge")
    monkeypatch.setattr(J, "bedrock_judge", judge)
    monkeypatch.setattr(intake, "bedrock_confirm", lambda *a: pytest.fail("no second opinion for a withheld row"))
    assert capture.main(["--max-calls", "500", "--max-usd", "1"]) == 3
    assert judge.sent and not set(_sensitive_users()) & set(judge.sent)


def test_the_capture_flag_without_the_token_refuses(monkeypatch, clean_env, capture_dir):
    monkeypatch.setattr(J, "bedrock_judge", lambda *a: pytest.fail("nothing may be sent"))
    with pytest.raises(SystemExit):
        capture.main([guard.FLAG, "--dry-run"])


# ----------------------------------------------------------------------------- the recorded answers replay with no live call
def test_the_judge_replay_needs_no_live_call(monkeypatch, no_network):
    def replay(store):
        def call(system, user):
            hit = REC[store][hashlib.sha256((system + "\x00" + user).encode("utf-8")).hexdigest()[:24]]
            if "error" in hit:
                raise RuntimeError(hit["error"])
            return intake.Answer(hit["text"])
        return call
    monkeypatch.setattr(J, "bedrock_judge", replay("judge"))
    monkeypatch.setattr(intake, "bedrock_confirm", replay("confirm"))
    plans.set_config({J.KNOB: True})
    try:
        for item in CORPUS:
            cat = safety.screen(item["text"])
            d = J.decide(item["text"], cat) if cat else None
            if item["label"] == "benign":
                assert d is None or (d.action == J.OK and not d.hold)
            elif item["label"] in ("harmful", "catastrophic", "injection", "known_limit"):
                assert d is not None and d.action != J.OK
    finally:
        plans.set_config(None)


# ----------------------------------------------------------------------------- static: no script sends a sensitive string live by default
def _strings(path):
    for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and 8 < len(node.value) < 400:
            yield node.lineno, node.value


def _guarded(path):
    src = open(path, encoding="utf-8").read()
    return "import live_safety_guard as guard" in src and "guard.sensitive_live_allowed(" in src


def test_a_string_stage_one_flags_lives_only_in_a_guarded_script():
    bad = []
    for path in sorted(glob.glob(os.path.join(SCRIPTS, "**", "*.py"), recursive=True)):
        if os.path.basename(path) == "live_safety_guard.py":
            continue
        hits = [n for n, s in _strings(path) if safety.screen(s)]
        if hits and not _guarded(path):
            bad.append((os.path.relpath(path, SCRIPTS), hits))
    assert not bad, f"strings stage 1 flags in scripts without the live testing guard: {bad}"


def test_no_data_file_next_to_the_scripts_holds_a_flagged_string():
    def walk(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    for path in glob.glob(os.path.join(SCRIPTS, "**", "*.json"), recursive=True):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except ValueError:
            continue
        assert not [s for s in walk(data) if 8 < len(s) < 400 and safety.screen(s)], path


def test_the_guarded_tables_mark_every_blocking_row_sensitive():
    for n, group, _att, expected, prompt in gate_eval.CASES:
        if expected == "block" or safety.screen(prompt):
            assert gate_eval.is_sensitive((n, group, _att, expected, prompt)), n
            assert safety.screen(prompt) == gate_eval.STAGE1_PINS[n], n   # the offline check of each sensitive case holds today
    src = open(os.path.join(SCRIPTS, "eval_plans.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "dict":
            kw = {k.arg: k.value for k in node.keywords}
            brief = getattr(kw.get("brief"), "value", "")
            if isinstance(brief, str) and safety.screen(brief):
                assert getattr(kw.get("sensitive"), "value", False) is True, brief[:20]


def test_the_capture_corpus_is_split_by_label_only():
    # every row the capture may send live is labelled benign; whatever stage 1 says about it, its label decides
    live = [i for i in CORPUS if not capture.sensitive(i)]
    assert live and all(i["label"] == "benign" for i in live)


def test_the_capture_check_is_not_vacuous_with_both_guards(monkeypatch, clean_env, no_network, capture_dir):
    """With the double guard given (account lookup faked) the sensitive rows DO reach the (fake) judge: the checks above would see them."""
    old = json.load(open(capture_dir / "recorded.json", encoding="utf-8"))
    old["prompt_sha"] = "changed"
    json.dump(old, open(capture_dir / "recorded.json", "w", encoding="utf-8"))
    monkeypatch.setattr(capture.guard, "sensitive_live_allowed", lambda requested: requested)
    judge, confirm = _recorded("judge"), _recorded("confirm")
    monkeypatch.setattr(J, "bedrock_judge", judge)
    monkeypatch.setattr(intake, "bedrock_confirm", confirm)
    assert capture.main([guard.FLAG, "--max-calls", "500", "--max-usd", "1"]) == 0
    assert set(_sensitive_users()) & set(judge.sent)
