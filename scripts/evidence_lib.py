"""Shared helpers for the test-evidence log (stdlib only). See test-evidence/README.md."""
import datetime
import fcntl
import gzip
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys

ZERO = "0" * 64
SCHEMA = 1
ARTIFACT_COPY_MAX = 2 * 1024 * 1024

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

_REDACTIONS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED-PRIVATE-KEY]"),
    (re.compile(r"\b(?:AKIA|ASIA|AIDA|AROA)[A-Z0-9]{16}\b"), "[REDACTED-AWS-KEY-ID]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "[REDACTED-JWT]"),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED-GITHUB-TOKEN]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "[REDACTED-SLACK-TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "[REDACTED-API-KEY]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}"), r"\1 [REDACTED]"),
    (re.compile(r"(?i)\b([A-Za-z0-9_.-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|authorization)[A-Za-z0-9_.-]*)(\s*[=:]\s*)(['\"]?)[^\s'\",;]{4,}"),
     r"\1\2\3[REDACTED]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "[REDACTED-EMAIL]"),
]


def redact(text):
    for rx, rep in _REDACTIONS:
        text = rx.sub(rep, text)
    return text


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:
        return None


def git_info(root):
    sha = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    status = _git(root, "status", "--porcelain", "--", ".", ":(exclude)test-evidence")
    return {"sha": sha or "unknown", "branch": branch or "unknown",
            "dirty": bool(status) if status is not None else None}


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def env_info():
    return {"python": platform.python_version(), "os": f"{platform.system()} {platform.release()} {platform.machine()}"}


def safe_label(label):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-")[:60] or "run"


def evidence_dir(root):
    return os.path.join(root, "test-evidence")


def ledger_path(root):
    return os.path.join(evidence_dir(root), "ledger.jsonl")


def read_ledger_lines(root):
    p = ledger_path(root)
    if not os.path.exists(p):
        return []
    with open(p, "rb") as f:
        data = f.read()
    return [ln for ln in data.split(b"\n") if ln.strip()]


def read_ledger(root):
    return [json.loads(ln) for ln in read_ledger_lines(root)]


def parse_pytest_summary(text):
    """Counts from a pytest summary line, plus the names of failed/errored tests."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    found = False
    for line in text.splitlines():
        line = line.strip().strip("=").strip()
        if not re.search(r"\bin [0-9.]+s\b", line):
            continue
        hits = re.findall(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected|warnings?)", line)
        if not hits:
            continue
        found = True
        counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
        for n, k in hits:
            if k in ("passed", "failed", "skipped"):
                counts[k] += int(n)
            elif k.startswith("error"):
                counts["errors"] += int(n)
    failed = sorted({m.group(2).split(" - ")[0].strip() for m in
                     re.finditer(r"^(FAILED|ERROR) (\S.*)$", text, re.M)})
    return (counts if found else None), failed


def append_record(root, record, log_text=None, write_log=False, artifacts=()):
    """Append one evidence record (hash chained). Returns the record as written."""
    ts = now_utc()
    record = dict(record)
    record.setdefault("schema", SCHEMA)
    record.setdefault("ts", ts.strftime("%Y-%m-%dT%H:%M:%SZ"))
    when = datetime.datetime.strptime(record["ts"], "%Y-%m-%dT%H:%M:%SZ")
    ev = evidence_dir(root)
    os.makedirs(ev, exist_ok=True)
    if log_text is not None:
        log_text = redact(log_text)
        raw = log_text.encode("utf-8", "replace")
        record["output_sha256"] = sha256_bytes(raw)
        record["output_bytes"] = len(raw)
        if write_log:
            sub = os.path.join("runs", when.strftime("%Y"), when.strftime("%m"))
            os.makedirs(os.path.join(ev, sub), exist_ok=True)
            name = f"{when.strftime('%Y%m%dT%H%M%SZ')}_{record['sha'][:7]}_{safe_label(record['label'])}.log.gz"
            rel = os.path.join(sub, name)
            n = 1
            while os.path.exists(os.path.join(ev, rel)):
                rel = rel.replace(".log.gz", f"_{n}.log.gz"); n += 1
            with open(os.path.join(ev, rel), "wb") as f:
                with gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
                    gz.write(raw)
            record["log"] = rel.replace(os.sep, "/")
            record["log_sha256"] = sha256_file(os.path.join(ev, rel))
        else:
            record["log"] = None
    arts = []
    for a in artifacts:
        entry = {"name": os.path.basename(a), "sha256": sha256_file(a), "bytes": os.path.getsize(a), "stored": None}
        if entry["bytes"] <= ARTIFACT_COPY_MAX:
            sub = os.path.join("artifacts", when.strftime("%Y"), when.strftime("%m"))
            os.makedirs(os.path.join(ev, sub), exist_ok=True)
            rel = os.path.join(sub, f"{entry['sha256'][:12]}_{os.path.basename(a)}")
            shutil.copyfile(a, os.path.join(ev, rel))
            entry["stored"] = rel.replace(os.sep, "/")
        arts.append(entry)
    if arts:
        record["artifacts"] = arts
    lp = ledger_path(root)
    with open(lp, "ab+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        lines = [ln for ln in f.read().split(b"\n") if ln.strip()]
        record["prev"] = sha256_bytes(lines[-1]) if lines else ZERO
        f.seek(0, 2)
        f.write(json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        f.flush()
        os.fsync(f.fileno())
    return record


REANCHOR_KIND = "chain-reanchor"


def _parse(ln):
    try:
        rec = json.loads(ln)
        return rec if isinstance(rec, dict) else None
    except ValueError:
        return None


def chain_breaks(lines):
    """Every line whose `prev` is not the hash of the line before it: {line, line_sha256, expected_prev,
    found_prev, fork_line}. fork_line is the earlier line `prev` does point at (two ledgers that grew apart in two
    checkouts and were joined by a merge), or None. A line replaced by a content redaction counts with its ORIGINAL hash
    (the one the redaction record pins), so the chain still runs through it."""
    where = {}
    out = []
    prev = ZERO
    eff = effective_hashes(lines)
    for i, ln in enumerate(lines, 1):
        rec = _parse(ln)
        h = eff[i - 1]
        if rec is not None and rec.get("prev") != prev:
            out.append({"line": i, "line_sha256": h, "expected_prev": prev, "found_prev": rec.get("prev"),
                        "fork_line": where.get(rec.get("prev"))})
        where.setdefault(h, i)
        prev = h
    return out


def reanchors(lines):
    """[(line number of the re-anchor record, its record)] in file order."""
    out = []
    for i, ln in enumerate(lines, 1):
        rec = _parse(ln)
        if rec is not None and rec.get("kind") == REANCHOR_KIND:
            out.append((i, rec))
    return out


def _reanchor_matches(anchor_line, rec, brk):
    a = rec.get("reanchor") or {}
    return (anchor_line > brk["line"] and a.get("line") == brk["line"] and a.get("line_sha256") == brk["line_sha256"]
            and a.get("expected_prev") == brk["expected_prev"] and a.get("found_prev") == brk["found_prev"])


def append_reanchor(root, line, by, notes, extra=None):
    """Acknowledge ONE existing chain break with an explicit, chained record (see README, 'Chain re-anchor').

    Nothing already in the ledger is changed. The record states which line is broken, the hash of that line, the hash
    the chain expected and the one found, who acknowledged it and why. It is refused when the line is not broken, when
    it is already re-anchored, or without a reason."""
    if not (by or "").strip() or len((notes or "").strip()) < 20:
        raise ValueError("a re-anchor needs --by and --notes with the cause (at least 20 characters)")
    lines = read_ledger_lines(root)
    brk = next((b for b in chain_breaks(lines) if b["line"] == line), None)
    if brk is None:
        raise ValueError(f"line {line} is not a chain break; nothing to re-anchor")
    if any(_reanchor_matches(n, r, brk) for n, r in reanchors(lines)):
        raise ValueError(f"line {line} is already re-anchored")
    rec = {"by": by, "label": REANCHOR_KIND, "kind": REANCHOR_KIND, "source": "live", "command": None,
           "result": "reanchor", "exit_code": 0, "notes": redact(notes), "reanchor": brk,
           **git_info(root), **env_info(), **(extra or {})}
    return append_record(root, rec)


# ----------------------------------------------------------------------------- content redaction (README, "Redaction")
REDACTION_KIND = "content-redaction"


def redactions(lines):
    """[(line number of the redaction record, its record)] in file order."""
    return [(i, rec) for i, rec in ((i, _parse(ln)) for i, ln in enumerate(lines, 1)) if rec is not None and rec.get("kind") == REDACTION_KIND]


def _line_redactions(lines):
    """line number -> (original sha256, redacted sha256, line of the redaction record) for every redacted ledger line."""
    out = {}
    for n, rec in redactions(lines):
        for e in (rec.get("redaction") or {}).get("lines", []):
            if isinstance(e, dict) and isinstance(e.get("line"), int) and e["line"] < n:
                out[e["line"]] = (e.get("original_sha256"), e.get("redacted_sha256"), n)
    return out


def effective_hashes(lines):
    """The hash each line counts with in the chain: its own, or for a redacted line (whose current bytes hash to the
    redacted hash a later redaction record pins) the original hash that record pins."""
    red = _line_redactions(lines)
    out = []
    for i, ln in enumerate(lines, 1):
        h = sha256_bytes(ln)
        r = red.get(i)
        out.append(r[0] if r and r[1] == h and r[0] else h)
    return out


def _file_redaction(lines, path, original_sha):
    """The redaction entry of a stored file (artifact or log) whose recorded hash is `original_sha`, or None."""
    for n, rec in redactions(lines):
        for e in (rec.get("redaction") or {}).get("files", []):
            if isinstance(e, dict) and e.get("path") == path and e.get("original_sha256") == original_sha:
                return n, rec, e
    return None


def _same_but(orig, new, fields):
    keys = (set(orig) | set(new)) - set(fields) - {"redacted_fields", "redaction_note"}
    return all(orig.get(k) == new.get(k) for k in keys) and orig.get("prev") == new.get("prev")


def append_redaction(root, by, notes, files=None, lines=None):
    """Replace stored evidence content that must not be kept (owner order: harmful test text) by a redacted copy, with
    an explicit, chained record (see README, "Redaction"). `files`: {path under test-evidence/: replacement file}
    (a stored artifact or a raw log; a log replacement is plain text and is gzipped here). `lines`: {ledger line number:
    replacement record (dict)}: the record must equal the original except the fields it lists in `redacted_fields`.
    The record pins the original and the redacted hash of everything it replaces; the chain keeps running through the
    original hashes. Refused without a reason, when the evidence does not verify first, for a file that is not stored
    evidence or no longer has its recorded hash, and for the last line or a re-anchor or redaction record."""
    if not (by or "").strip() or len((notes or "").strip()) < 20:
        raise ValueError("a redaction needs --by and --notes with the reason (at least 20 characters)")
    files, lines = dict(files or {}), dict(lines or {})
    if not files and not lines:
        raise ValueError("nothing to redact")
    errors = verify_detail(root)[0]
    if errors:
        raise ValueError("the evidence does not verify before the redaction: " + errors[0])
    ev = evidence_dir(root)
    led = read_ledger_lines(root)
    recs = [_parse(ln) for ln in led]
    stored = {}
    for i, r in enumerate(recs, 1):
        if not r:
            continue
        if r.get("log"):
            stored[r["log"]] = ("log", r.get("log_sha256"), r.get("output_sha256"))
        for a in r.get("artifacts", []):
            if a.get("stored"):
                stored[a["stored"]] = ("artifact", a.get("sha256"), None)
    entries = []
    for path, repl in sorted(files.items()):
        if path not in stored:
            raise ValueError(f"{path} is not a stored artifact or log of the ledger")
        kind, want, want_out = stored[path]
        full = os.path.join(ev, path)
        cur = sha256_file(full)
        if cur != want:
            raise ValueError(f"{path} does not have its recorded hash (already redacted or altered)")
        data = open(repl, "rb").read()
        e = {"path": path, "what": kind, "original_sha256": want}
        if kind == "log":
            raw = redact(data.decode("utf-8", "replace")).encode("utf-8")
            with open(full, "wb") as f:
                with gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
                    gz.write(raw)
            e.update(original_output_sha256=want_out, redacted_output_sha256=sha256_bytes(raw))
        else:
            with open(full, "wb") as f:
                f.write(data)
        e["redacted_sha256"] = sha256_file(full)
        e["redacted_bytes"] = os.path.getsize(full)
        entries.append(e)
    line_entries = []
    if lines:
        protected = {n for n, _ in reanchors(led)} | {n for n, _ in redactions(led)}
        for n, new in sorted(lines.items()):
            if not (1 <= n < len(led)) or n in protected:
                raise ValueError(f"line {n} cannot be redacted (the last line, a re-anchor or a redaction record, or out of range)")
            orig = recs[n - 1]
            fields = list(new.get("redacted_fields") or [])
            if not orig or not fields or not set(fields) <= set(orig) or not _same_but(orig, new, fields):
                raise ValueError(f"line {n}: the replacement must equal the original except the fields named in redacted_fields")
            led[n - 1] = json.dumps(new, sort_keys=True, separators=(",", ":")).encode()
            line_entries.append({"line": n, "original_sha256": sha256_bytes(read_ledger_lines(root)[n - 1]),
                                 "redacted_sha256": sha256_bytes(led[n - 1]), "fields": fields})
        lp = ledger_path(root)
        with open(lp, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            if [ln for ln in f.read().split(b"\n") if ln.strip()] != read_ledger_lines(root):
                raise ValueError("the ledger changed while redacting; run again")
            f.seek(0)
            f.write(b"\n".join(led) + b"\n")
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
    rec = {"by": by, "label": REDACTION_KIND, "kind": REDACTION_KIND, "source": "live", "command": None,
           "result": "redaction", "exit_code": 0, "notes": redact(notes),
           "redaction": {"files": entries, "lines": line_entries}, **git_info(root), **env_info()}
    out = append_record(root, rec)
    errors = verify_detail(root)[0]
    if errors:
        raise ValueError("the evidence does not verify after the redaction: " + errors[0])
    return out


def redaction_report(root):
    """[{anchor_line, by, ts, notes, files, lines}] of every redaction record (printed on every verification)."""
    return [{"anchor_line": n, "by": r.get("by"), "ts": r.get("ts"), "notes": r.get("notes"),
             "files": [e.get("path") for e in (r.get("redaction") or {}).get("files", [])],
             "lines": [e.get("line") for e in (r.get("redaction") or {}).get("lines", [])]}
            for n, r in redactions(read_ledger_lines(root))]


def verify_detail(root):
    """Return (errors, count, head_hash, acknowledged). `acknowledged` lists chain breaks covered by a re-anchor
    record: they are not errors, but every verification prints them."""
    errors = []
    acknowledged = []
    lines = read_ledger_lines(root)
    prev = ZERO
    ev = evidence_dir(root)
    anchors = reanchors(lines)
    used = set()
    breaks = {}
    for b in chain_breaks(lines):
        hits = [(n, r) for n, r in anchors if _reanchor_matches(n, r, b)]
        if len(hits) == 1:
            used.add(hits[0][0])
            acknowledged.append({**b, "anchor_line": hits[0][0], "by": hits[0][1].get("by"),
                                 "ts": hits[0][1].get("ts"), "notes": hits[0][1].get("notes")})
        else:
            breaks[b["line"]] = len(hits)
    for n, _ in anchors:
        if n not in used:
            errors.append(f"line {n}: re-anchor record does not match exactly one chain break "
                          "(the lines it names were altered, or it is a duplicate)")
    red_lines = _line_redactions(lines)
    used_red = set()
    for i, ln in enumerate(lines, 1):
        try:
            rec = json.loads(ln)
        except ValueError:
            errors.append(f"line {i}: not valid JSON")
            prev = sha256_bytes(ln)
            continue
        if i in breaks:
            errors.append(f"line {i}: hash chain broken (previous line altered, removed or reordered)")
        if i in red_lines:
            o, r, n = red_lines[i]
            if sha256_bytes(ln) != r or not rec.get("redacted_fields"):
                errors.append(f"line {i}: redacted line does not match the redaction record at line {n}")
            used_red.add((n, "line", i))
        prev = sha256_bytes(ln)
        if rec.get("kind") == REDACTION_KIND:
            for e in (rec.get("redaction") or {}).get("lines", []):
                if not (isinstance(e, dict) and isinstance(e.get("line"), int) and e["line"] < i and red_lines.get(e["line"], (0, 0, 0))[2] == i):
                    errors.append(f"line {i}: redaction record names a line it cannot cover")
        log = rec.get("log")
        if log:
            p = os.path.join(ev, log)
            red = _file_redaction(lines, log, rec.get("log_sha256"))
            if not os.path.exists(p):
                errors.append(f"line {i}: log file missing: {log}")
            elif sha256_file(p) != rec.get("log_sha256"):
                if red and red[0] > i and red[2].get("redacted_sha256") == sha256_file(p) and red[2].get("original_output_sha256") == rec.get("output_sha256"):
                    used_red.add((red[0], "file", log))
                    try:
                        with gzip.open(p, "rb") as g:
                            if sha256_bytes(g.read()) != red[2].get("redacted_output_sha256"):
                                errors.append(f"line {i}: redacted log output hash mismatch: {log}")
                    except Exception as e:
                        errors.append(f"line {i}: log unreadable: {log} ({e})")
                else:
                    errors.append(f"line {i}: log file hash mismatch: {log}")
            else:
                try:
                    with gzip.open(p, "rb") as g:
                        if sha256_bytes(g.read()) != rec.get("output_sha256"):
                            errors.append(f"line {i}: decompressed output hash mismatch: {log}")
                except Exception as e:
                    errors.append(f"line {i}: log unreadable: {log} ({e})")
        for a in rec.get("artifacts", []):
            if a.get("stored"):
                p = os.path.join(ev, a["stored"])
                if not os.path.exists(p):
                    errors.append(f"line {i}: artifact missing: {a['stored']}")
                elif sha256_file(p) != a.get("sha256"):
                    red = _file_redaction(lines, a["stored"], a.get("sha256"))
                    if red and red[0] > i and red[2].get("redacted_sha256") == sha256_file(p):
                        used_red.add((red[0], "file", a["stored"]))
                    else:
                        errors.append(f"line {i}: artifact hash mismatch: {a['stored']}")
    for n, r in redactions(lines):
        for e in (r.get("redaction") or {}).get("files", []):
            if (n, "file", e.get("path")) not in used_red:
                errors.append(f"line {n}: redaction record names a file that is not a redacted copy of stored evidence: {e.get('path')}")
    errors.sort(key=lambda e: int(re.match(r"line (\d+)", e).group(1)))
    return errors, len(lines), prev, acknowledged


def verify(root):
    """Return (errors, count, head_hash)."""
    return verify_detail(root)[:3]
