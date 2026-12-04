import json
import os
import subprocess
import sys

import pytest

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
sys.path.insert(0, SCRIPTS)
import evidence_lib as E  # noqa: E402
import record_test_run  # noqa: E402
import test_evidence_index  # noqa: E402
import verify_test_evidence  # noqa: E402


@pytest.fixture
def root(tmp_path):
    return str(tmp_path)


def rec(root, argv):
    return record_test_run.main(["--root", root, *argv])


def test_redaction_patterns():
    text = ("key AKIAABCDEFGHIJKLMNOP and mail bob.smith@example.com\n"
            "Authorization: Bearer abcdefghijklmnop1234\ntoken=supersecretvalue99\n"
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF123_-xyz\n"
            "ghp_abcdefghijklmnopqrstuvwxyz0123456789\nsk-abcdefghijklmnopqrstuvwxyz\n"
            "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJB\n-----END RSA PRIVATE KEY-----\n")
    out = E.redact(text)
    for leak in ["AKIAABCDEFGHIJKLMNOP", "bob.smith@example.com", "abcdefghijklmnop1234", "supersecretvalue99",
                 "eyJzdWIi", "ghp_abcdef", "sk-abcdef", "MIIBOgIBAAJB"]:
        assert leak not in out
    assert "REDACTED" in out


def test_parse_pytest_summary():
    text = "FAILED tests/test_a.py::test_x - assert 1 == 2\nERROR tests/test_b.py::test_y\n== 2 failed, 10 passed, 1 skipped, 1 error in 3.21s ==\n"
    counts, failed = E.parse_pytest_summary(text)
    assert counts == {"passed": 10, "failed": 2, "skipped": 1, "errors": 1}
    assert failed == ["tests/test_a.py::test_x", "tests/test_b.py::test_y"]
    assert E.parse_pytest_summary("nothing here")[0] is None


def test_record_command_pass_summary_only_and_chain(root, capsys):
    assert rec(root, ["--by", "unit", "--label", "echo", "--", sys.executable, "-c", "print('ok')"]) == 0
    assert rec(root, ["--by", "unit", "--label", "echo", "--", sys.executable, "-c", "print('ok2')"]) == 0
    recs = E.read_ledger(root)
    assert len(recs) == 2 and recs[0]["prev"] == E.ZERO
    assert recs[0]["log"] is None  # passed, not kept: summary only
    assert recs[0]["by"] == "unit" and recs[0]["result"] == "pass" and recs[0]["output_sha256"]
    assert not os.path.exists(os.path.join(root, "test-evidence", "runs"))
    for k in ("ts", "sha", "branch", "dirty", "python", "os", "command", "duration_s", "exit_code"):
        assert k in recs[0]
    assert verify_test_evidence.main(["--root", root]) == 0


def test_failure_and_keep_store_gzip_log_redacted(root):
    code = "import sys;print('mail me@corp.io');sys.exit(3)"
    assert rec(root, ["--by", "u", "--label", "bad", "--", sys.executable, "-c", code]) == 3
    assert rec(root, ["--by", "u", "--label", "kept", "--keep", "--", sys.executable, "-c", "print('hi')"]) == 0
    a, b = E.read_ledger(root)
    assert a["result"] == "fail" and a["log"].endswith(".log.gz") and "/runs/" not in a["log"][:1]
    assert b["log"]
    import gzip
    with gzip.open(os.path.join(root, "test-evidence", a["log"])) as g:
        body = g.read().decode()
    assert "me@corp.io" not in body and "REDACTED-EMAIL" in body
    assert verify_test_evidence.main(["--root", root]) == 0


def test_real_pytest_counts_and_failed_names(root, tmp_path):
    t = tmp_path / "sub"
    t.mkdir()
    (t / "test_x.py").write_text("def test_a():\n    pass\ndef test_b():\n    assert 0\n")
    rc = rec(root, ["--by", "u", "--label", "p", "--cwd", str(t), "--", sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "test_x.py"])
    assert rc != 0
    r = E.read_ledger(root)[0]
    assert (r["passed"], r["failed"]) == (1, 1) and r["failed_tests"] == ["test_x.py::test_b"]
    assert r["log"]


def test_manual_record_with_artifact(root, tmp_path):
    art = tmp_path / "shot.txt"
    art.write_text("evidence")
    assert rec(root, ["--by", "me", "--label", "qa-video", "--manual", "--result", "pass", "--notes", "ok token=abcd1234efgh", "--artifact", str(art)]) == 0
    r = E.read_ledger(root)[0]
    assert r["kind"] == "manual" and r["result"] == "pass" and "abcd1234efgh" not in r["notes"]
    assert r["artifacts"][0]["sha256"] == E.sha256_file(str(art)) and r["artifacts"][0]["stored"]
    assert verify_test_evidence.main(["--root", root]) == 0
    with pytest.raises(SystemExit):
        rec(root, ["--by", "me", "--manual"])  # needs --result


def _three(root):
    rec(root, ["--by", "u", "--label", "a", "--keep", "--", sys.executable, "-c", "print(1)"])
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(2)"])
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(3)"])


def test_verify_detects_edited_line(root, capsys):
    _three(root)
    p = E.ledger_path(root)
    s = open(p).read().replace('"by":"u"', '"by":"x"', 1)
    open(p, "w").write(s)
    assert verify_test_evidence.main(["--root", root]) == 1


def test_verify_detects_deleted_and_reordered_line(root):
    _three(root)
    p = E.ledger_path(root)
    lines = open(p).read().splitlines()
    open(p, "w").write("\n".join([lines[0], lines[2]]) + "\n")
    assert verify_test_evidence.main(["--root", root]) == 1
    open(p, "w").write("\n".join([lines[1], lines[0], lines[2]]) + "\n")
    assert verify_test_evidence.main(["--root", root]) == 1


def test_verify_detects_log_tampering_and_missing(root):
    _three(root)
    log = os.path.join(root, "test-evidence", E.read_ledger(root)[0]["log"])
    with open(log, "ab") as f:
        f.write(b"x")
    assert verify_test_evidence.main(["--root", root]) == 1
    os.remove(log)
    assert verify_test_evidence.main(["--root", root]) == 1


def test_verify_detects_artifact_tampering(root, tmp_path):
    art = tmp_path / "a.txt"
    art.write_text("one")
    rec(root, ["--by", "u", "--label", "m", "--manual", "--result", "pass", "--artifact", str(art)])
    stored = os.path.join(root, "test-evidence", E.read_ledger(root)[0]["artifacts"][0]["stored"])
    open(stored, "w").write("two")
    assert verify_test_evidence.main(["--root", root]) == 1


def test_empty_ledger_verifies(root):
    assert verify_test_evidence.main(["--root", root]) == 0


def test_index_generation(root):
    _three(root)
    rec(root, ["--by", "u", "--label", "b", "--manual", "--result", "fail"])
    test_evidence_index.main(["--root", root])
    md = open(os.path.join(root, "test-evidence", "INDEX.md")).read()
    assert "## a" in md and "## b" in md and "Pass rate" in md


def test_plugin_off_by_default_and_on_with_flag(tmp_path):
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    ledger = os.path.join(repo, "test-evidence", "ledger.jsonl")
    before = os.path.getsize(ledger) if os.path.exists(ledger) else 0
    # a throwaway project that loads only the plugin, writing into a temp root via a copied scripts dir
    proj = tmp_path / "proj"
    (proj / "backend" / "tests").mkdir(parents=True)
    (proj / "scripts").mkdir()
    for f in os.listdir(SCRIPTS):
        if f.endswith(".py"):
            (proj / "scripts" / f).write_bytes(open(os.path.join(SCRIPTS, f), "rb").read())
    (proj / "backend" / "tests" / "evidence_plugin.py").write_bytes(open(os.path.join(os.path.dirname(__file__), "evidence_plugin.py"), "rb").read())
    (proj / "backend" / "tests" / "test_t.py").write_text("def test_ok():\n    pass\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("VMK_")}
    base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "tests.evidence_plugin", "backend/tests"]
    run = lambda extra, e=env: subprocess.run(base[:3] + extra + base[3:], cwd=proj, env={**e, "PYTHONPATH": str(proj / "backend")}, capture_output=True, text=True)
    r = run([])
    assert r.returncode == 0 and not (proj / "test-evidence").exists()
    r = run(["--evidence"])
    assert r.returncode == 0, r.stdout + r.stderr
    recs = E.read_ledger(str(proj))
    assert len(recs) == 1 and recs[0]["passed"] == 1 and recs[0]["recorded_by_plugin"]
    r = run([], {**env, "VMK_EVIDENCE": "1"})
    assert len(E.read_ledger(str(proj))) == 2
    r = run([], {**env, "VMK_EVIDENCE": "1", "VMK_EVIDENCE_WRAPPED": "1"})
    assert len(E.read_ledger(str(proj))) == 2  # wrapper owns the record
    assert (os.path.getsize(ledger) if os.path.exists(ledger) else 0) == before
    assert E.verify(str(proj))[0] == []


def _fork(root):
    """Two checkouts record on top of the same line, then a merge keeps both sets of lines: a real fork."""
    _three(root)
    p = E.ledger_path(root)
    base = open(p, "rb").read()
    rec(root, ["--by", "one", "--label", "a", "--", sys.executable, "-c", "print('one')"])
    side_one = open(p, "rb").read()[len(base):]
    open(p, "wb").write(base)
    rec(root, ["--by", "two", "--label", "a", "--", sys.executable, "-c", "print('two')"])
    side_two = open(p, "rb").read()[len(base):]
    open(p, "wb").write(base + side_one + side_two)
    return p


WHY = "two checkouts recorded on line 3 and a merge kept both"


def test_reanchor_acknowledges_a_merged_fork_and_keeps_every_line(root, capsys):
    p = _fork(root)
    before = open(p, "rb").read()
    assert verify_test_evidence.main(["--root", root]) == 1
    assert [(b["line"], b["fork_line"]) for b in E.chain_breaks(E.read_ledger_lines(root))] == [(5, 3)]
    assert rec(root, ["--by", "auditor", "--reanchor", "5", "--notes", WHY]) == 0
    after = open(p, "rb").read()
    assert after.startswith(before) and after.count(b"\n") == before.count(b"\n") + 1  # append only
    a = E.read_ledger(root)[-1]
    assert a["kind"] == "chain-reanchor" and a["by"] == "auditor" and a["notes"] == WHY and a["ts"] and a["sha"]
    assert a["reanchor"]["line"] == 5 and a["reanchor"]["fork_line"] == 3
    assert a["prev"] == E.sha256_bytes(E.read_ledger_lines(root)[-2])  # the re-anchor is itself chained
    capsys.readouterr()
    assert verify_test_evidence.main(["--root", root]) == 0
    out = capsys.readouterr().out
    assert "RE-ANCHORED: chain break at line 5" in out and "auditor" in out and WHY in out  # shown on every run
    errors, n, head, ack = E.verify_detail(root)
    assert errors == [] and n == 6 and [k["line"] for k in ack] == [5]
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(9)"])  # the chain carries on
    assert verify_test_evidence.main(["--root", root]) == 0


def test_reanchor_is_refused_without_a_break_a_reason_or_twice(root):
    _fork(root)
    for argv in (["--by", "a", "--reanchor", "2", "--notes", WHY],      # line 2 is not broken
                 ["--by", "a", "--reanchor", "5"],                       # no reason
                 ["--by", "a", "--reanchor", "5", "--notes", "oops"],    # no real reason
                 ["--by", "a", "--reanchor", "99", "--notes", WHY]):
        with pytest.raises(SystemExit):
            rec(root, argv)
    assert len(E.read_ledger(root)) == 5
    assert rec(root, ["--by", "a", "--reanchor", "5", "--notes", WHY]) == 0
    with pytest.raises(SystemExit):
        rec(root, ["--by", "a", "--reanchor", "5", "--notes", WHY])
    assert len(E.read_ledger(root)) == 6


def test_reanchor_does_not_hide_later_tampering(root):
    p = _fork(root)
    rec(root, ["--by", "a", "--reanchor", "5", "--notes", WHY])
    good = open(p).read()
    lines = good.splitlines()
    assert verify_test_evidence.main(["--root", root]) == 0

    def bad(text):
        open(p, "w").write(text)
        return verify_test_evidence.main(["--root", root]) == 1

    assert bad(good.replace('"by":"one"', '"by":"xxx"'))          # the line before the break
    assert bad(good.replace('"by":"two"', '"by":"xxx"'))          # the re-anchored line itself
    assert bad(good.replace('"by":"u"', '"by":"x"', 1))           # an older line
    # the re-anchor record itself: like any newest line it is pinned by the next record (README, 'Limit')
    open(p, "w").write(good)
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(9)"])
    assert bad(open(p).read().replace(WHY, "nothing to see"))
    assert bad("\n".join(lines[:3] + lines[4:]) + "\n")           # one side of the fork removed: the anchor is stale
    assert bad("\n".join(lines[:5] + [lines[5], lines[5]]) + "\n")  # a copied re-anchor
    forged = json.loads(lines[5])
    forged["reanchor"]["line"] = 4
    assert bad("\n".join(lines[:5]) + "\n" + json.dumps(forged, sort_keys=True, separators=(",", ":")) + "\n")
    hand = {"kind": "chain-reanchor", "by": "x", "notes": WHY, "prev": E.sha256_bytes(lines[4].encode()),
            "reanchor": {"line": 5}}                                # hand-written, without the hashes
    assert bad("\n".join(lines[:5]) + "\n" + json.dumps(hand) + "\n")


def test_a_last_line_edit_of_the_reanchor_is_caught_by_the_break_it_no_longer_covers(root):
    p = _fork(root)
    rec(root, ["--by", "a", "--reanchor", "5", "--notes", WHY])
    s = open(p).read()
    open(p, "w").write(s.replace('"line":5', '"line":4'))
    assert verify_test_evidence.main(["--root", root]) == 1


def test_concurrent_writers_keep_one_intact_chain(root):
    """Several processes recording into the same checkout at once (file lock in append_record)."""
    code = ("import sys; sys.path.insert(0, %r); import evidence_lib as E\n"
            "for i in range(15): E.append_record(%r, {'by': sys.argv[1], 'label': 'c', 'sha': 'x' * 40, 'n': i})\n"
            % (SCRIPTS, root))
    procs = [subprocess.Popen([sys.executable, "-c", code, f"w{k}"]) for k in range(6)]
    assert [p.wait() for p in procs] == [0] * 6
    recs = E.read_ledger(root)
    assert len(recs) == 90
    for k in range(6):
        assert [r["n"] for r in recs if r["by"] == f"w{k}"] == list(range(15))
    assert E.verify_detail(root)[0] == [] and E.chain_breaks(E.read_ledger_lines(root)) == []


# ----------------------------------------------------------------------------- content redaction (README, "Redaction")
REASON = "owner order: this test text may not be kept in the repository"


def _with_artifact_and_log(root, tmp_path):
    art = tmp_path / "note.txt"
    art.write_text("keep this\nSECRET-TEST-TEXT\nkeep that\n")
    assert rec(root, ["--by", "u", "--label", "m", "--manual", "--result", "pass", "--notes", "SECRET-TEST-TEXT in notes",
                      "--artifact", str(art)]) == 0
    rec(root, ["--by", "u", "--label", "f", "--", sys.executable, "-c", "import sys;print('SECRET-' + 'TEST-TEXT');sys.exit(2)"])
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(1)"])
    recs = E.read_ledger(root)
    return recs[0]["artifacts"][0]["stored"], recs[1]["log"]


def test_redaction_replaces_an_artifact_a_log_and_a_line_and_the_chain_still_verifies(root, tmp_path, capsys):
    stored, log = _with_artifact_and_log(root, tmp_path)
    clean = tmp_path / "clean.txt"
    clean.write_text("keep this\n[removed]\nkeep that\n")
    line = json.loads(E.read_ledger_lines(root)[0])
    line.update(notes="[removed]", redacted_fields=["notes"])
    lf = tmp_path / "line1.json"
    lf.write_text(json.dumps(line))
    before = E.read_ledger_lines(root)
    assert rec(root, ["--by", "auditor", "--notes", REASON, "--redact", f"{stored}={clean}", "--redact", f"{log}={clean}",
                      "--redact-line", f"1={lf}"]) == 0
    after = E.read_ledger_lines(root)
    assert len(after) == len(before) + 1 and after[1:len(before)] == before[1:]   # only line 1 changed, one record appended
    blob = b"".join(after) + open(os.path.join(root, "test-evidence", stored), "rb").read()
    import gzip
    blob += gzip.open(os.path.join(root, "test-evidence", log)).read()
    assert b"SECRET-TEST-TEXT" not in blob
    r = E.read_ledger(root)[-1]
    assert r["kind"] == "content-redaction" and r["by"] == "auditor" and r["notes"] == REASON
    assert {e["path"] for e in r["redaction"]["files"]} == {stored, log} and r["redaction"]["lines"][0]["line"] == 1
    assert r["redaction"]["lines"][0]["original_sha256"] == E.sha256_bytes(before[0])
    capsys.readouterr()
    assert verify_test_evidence.main(["--root", root]) == 0
    out = capsys.readouterr().out
    assert "REDACTED: line 1" in out and "auditor" in out and REASON in out   # shown on every run
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(9)"])   # the chain carries on
    assert verify_test_evidence.main(["--root", root]) == 0 and E.chain_breaks(E.read_ledger_lines(root)) == []


def test_redaction_is_refused_without_a_reason_or_for_what_is_not_stored_evidence(root, tmp_path):
    stored, _ = _with_artifact_and_log(root, tmp_path)
    clean = tmp_path / "clean.txt"
    clean.write_text("x")
    n = len(E.read_ledger(root))
    for argv in (["--by", "a", "--redact", f"{stored}={clean}"],                                   # no reason
                 ["--by", "a", "--notes", "short", "--redact", f"{stored}={clean}"],               # no real reason
                 ["--by", "a", "--notes", REASON, "--redact", f"artifacts/none.txt={clean}"]):     # not stored evidence
        with pytest.raises(SystemExit):
            rec(root, argv)
    line = json.loads(E.read_ledger_lines(root)[0])
    line.update(notes="[removed]", by="someone else", redacted_fields=["notes"])                  # a field it does not name
    lf = tmp_path / "l.json"
    lf.write_text(json.dumps(line))
    with pytest.raises(SystemExit):
        rec(root, ["--by", "a", "--notes", REASON, "--redact-line", f"1={lf}"])
    last = json.loads(E.read_ledger_lines(root)[-1])
    last.update(notes="x", redacted_fields=["by"])
    lf.write_text(json.dumps(last))
    with pytest.raises(SystemExit):                                                                  # the last line
        rec(root, ["--by", "a", "--notes", REASON, "--redact-line", f"{n}={lf}"])
    assert len(E.read_ledger(root)) == n and verify_test_evidence.main(["--root", root]) == 0
    assert rec(root, ["--by", "a", "--notes", REASON, "--redact", f"{stored}={clean}"]) == 0
    with pytest.raises(SystemExit):                                                                  # twice
        rec(root, ["--by", "a", "--notes", REASON, "--redact", f"{stored}={clean}"])


def test_redaction_does_not_hide_later_tampering(root, tmp_path):
    stored, log = _with_artifact_and_log(root, tmp_path)
    clean = tmp_path / "clean.txt"
    clean.write_text("clean")
    line = json.loads(E.read_ledger_lines(root)[0])
    line.update(notes="[removed]", redacted_fields=["notes"])
    lf = tmp_path / "l.json"
    lf.write_text(json.dumps(line))
    rec(root, ["--by", "a", "--notes", REASON, "--redact", f"{stored}={clean}", "--redact-line", f"1={lf}"])
    rec(root, ["--by", "u", "--label", "a", "--", sys.executable, "-c", "print(9)"])
    p = E.ledger_path(root)
    good = open(p).read()
    art = os.path.join(root, "test-evidence", stored)
    assert verify_test_evidence.main(["--root", root]) == 0
    open(art, "w").write("changed after the redaction")
    assert verify_test_evidence.main(["--root", root]) == 1                         # the redacted copy is pinned too
    open(art, "w").write("clean")
    open(p, "w").write(good.replace('"notes":"[removed]"', '"notes":"[other]"'))
    assert verify_test_evidence.main(["--root", root]) == 1                         # the redacted line is pinned
    open(p, "w").write(good.replace(REASON, "nothing to see here at all, really"))
    assert verify_test_evidence.main(["--root", root]) == 1                         # the redaction record itself is chained
    lines = good.splitlines()
    open(p, "w").write("\n".join(lines[:-2] + lines[-1:]) + "\n")
    assert verify_test_evidence.main(["--root", root]) == 1                         # the record removed: line 1 and the file no longer verify
    open(p, "w").write(good)
    assert verify_test_evidence.main(["--root", root]) == 0


# Chain breaks on main that were acknowledged with `record_test_run.py --reanchor`. A new one needs a new line here,
# in the same commit, so a re-anchor never lands without a reviewed code change. Key: the broken line.
KNOWN_REANCHORS = {
    1181: "3 Dec 2026: commit c0c911a1 was rebased onto merge 264d7b8e; two worktrees had both recorded on line 1178",
    1730: "4 Dec 2026: re-anchor record by agent-r510-qa (the R508/R510 cut-out and Silk Road check): its rebase forked the chain, explained by a chained record (R510)",
}

# Content redactions on main (`record_test_run.py --redact`, README "Redaction"). Key: the line of the redaction record.
KNOWN_REDACTIONS = {
    1871: "4 Dec 2026 (owner order): harmful safety test text removed from six artifacts and the notes of line 1809",
}


def test_repo_ledger_is_intact():
    """The committed ledger must always verify (this is the tamper alarm in normal test runs)."""
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    errors, _, _, acknowledged = E.verify_detail(repo)
    assert errors == []
    assert sorted(k["line"] for k in acknowledged) == sorted(KNOWN_REANCHORS)
    assert sorted(r["anchor_line"] for r in E.redaction_report(repo)) == sorted(KNOWN_REDACTIONS)
