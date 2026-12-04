# Test evidence log

Purpose: every quality test, unit test and verification we run stays as a permanent, tamper-evident record in the repo,
for audit (SOC2 / ISO 27001 style evidence: what was tested, when, on which commit, by whom, with what result).

## What is here

| Path | What |
|---|---|
| `ledger.jsonl` | Append-only, one JSON line per run. Each line carries `prev` = sha256 of the previous line (hash chain). |
| `runs/YYYY/MM/<utc>_<sha7>_<label>.log.gz` | Raw output (redacted, gzip). Only for failures, `--keep` and release runs. |
| `artifacts/YYYY/MM/` | Small files attached to manual records (copies, up to 2 MB; larger ones are only hashed). |
| `INDEX.md` | Generated human-readable summary. Never edit by hand. |

A record holds: UTC timestamp, commit sha, branch, dirty flag (ignoring `test-evidence/`), `by` (person or agent label),
command, Python and OS, counts (passed / failed / skipped / errors), duration, failed test names, exit code, result,
`output_sha256` (hash of the stored, redacted output), `source` (`live` or `backfill`), and for manual records notes
and artifact hashes. Secrets are redacted before anything is written (AWS key ids, JWTs, bearer tokens, GitHub/Slack/API
keys, private keys, `password=`/`token=`-style values, email addresses).

## How to record

```
scripts/record_test_run.py --by <agent-or-user> --label backend-pytest                 # default: pytest in backend/
scripts/record_test_run.py --by <who> --label cdk-synth -- cdk synth                    # any command (after --)
scripts/record_test_run.py --by <who> --label web-vitest --keep -- npm test             # --keep stores the raw log
scripts/record_test_run.py --by <who> --label qa-video-check --manual --result pass \
    --notes "3 videos watched, audio in sync" --artifact path/to/report.png            # non-command verification
```

The wrapper passes the command's exit code through. Release runs: add `--release` (or `VMK_RELEASE=1`).

A plain `pytest` run can write its own record without the wrapper: `pytest --evidence` or `VMK_EVIDENCE=1`
(optional `VMK_EVIDENCE_BY`, `VMK_EVIDENCE_LABEL`). Off by default so local iteration does not spam the repo; CI and
release runs set `VMK_EVIDENCE=1` (and `VMK_RELEASE=1` for releases). The plugin's log is a per-test outcome list,
not the full terminal output. The wrapper sets `VMK_EVIDENCE_WRAPPED=1` so a run is never recorded twice.

## How to verify

```
scripts/verify_test_evidence.py      # exit 0 intact, exit 1 on tampering
scripts/test_evidence_index.py       # regenerate INDEX.md
```

Verification checks the hash chain (edited, deleted, inserted or reordered lines; a break is accepted only when a
matching re-anchor record covers it, see below), the hash of every stored log and
artifact, and that each log decompresses to its `output_sha256`. `backend/tests/test_test_evidence.py` also checks the
committed ledger on every normal test run.

Limit: a hash chain cannot detect removal of the newest lines or a full rewrite of the whole chain. Git history is the
second control: commit evidence with the work, protect the branch, and record the head hash printed by the verifier in
release notes when you want an external anchor.

## Two checkouts, one ledger (merges and rebases)

The writer takes a file lock, so several processes recording into the SAME checkout at once keep one intact chain
(`test_concurrent_writers_keep_one_intact_chain`). The lock cannot help across checkouts: two worktrees that both record
on top of the same last line each have a valid chain, and a merge or rebase that keeps both sets of lines leaves a fork
(the first line of the second set points at the common line, not at the line now above it). The verifier reports that
as a broken chain.

- Before you push: `git pull --rebase origin main`. If `ledger.jsonl` conflicts, keep main's file as it is
  (`git checkout --theirs` during a rebase, i.e. the upstream side), run your recordings again on top of it, and
  regenerate nothing by hand. Then run `scripts/verify_test_evidence.py` before the push. Keep evidence commits small
  and push them at once, so the window is short.
- Never resolve a ledger conflict by keeping both sides, and never re-write `prev` values.

## Chain re-anchor (when a break is already on main)

If a break has already landed on main, the lines around it are evidence and stay exactly as they are. The break is
acknowledged with one more appended, chained record:

```
scripts/verify_test_evidence.py                                   # shows the broken line number
scripts/record_test_run.py --by <who> --reanchor <line> --notes "<what broke the chain, how you know, which commit>"
```

The record (`kind: chain-reanchor`) holds who and when, the commit, the notes, and under `reanchor` the broken line
number, the sha256 of that line, the hash the chain expected (the line above it), the hash found in `prev`, and
`fork_line` when `prev` is the hash of an earlier line (two ledgers joined by a merge). The script refuses a line that
is not broken, a line already re-anchored, and a missing or empty reason.

What it does and does not do:

- It changes no existing line. Every line on both sides of the break is still hashed into the chain, and the
  re-anchor pins the hashes of the two lines at the break: editing, removing or moving any of them afterwards makes
  the re-anchor stale, and a stale, duplicated or hand-written re-anchor is itself reported as an error.
- It does not make the break disappear. `verify_test_evidence.py` prints every re-anchored break, with who, when and
  why, on every run.
- It is a reviewed change: `backend/tests/test_test_evidence.py` lists the re-anchored lines of this repo
  (`KNOWN_REANCHORS`). A new re-anchor fails that test until the list is extended in the same commit.

Re-anchors so far:

| Broken line | When (UTC) | Cause |
|---|---|---|
| 1181 | 2026-12-03 01:00 | Two worktrees recorded on top of line 1178. Merge `264d7b8e` (00:53) put lines 1179 to 1180 (android-attach-fix) on main; the long-prompt-docs worktree, still on the older ledger, recorded line 1181 at 01:00:14 and its commit `c0c911a1` was replayed onto the merged main 13 seconds later (rebase), keeping both sets of lines. Line 1181 points at line 1178. Both sides are complete and unedited: no concurrent write to one file, no edit. |

## Redaction (content that may not be kept)

Evidence is never edited by hand. When stored content must go (owner order of 4 Dec 2026: harmful-category safety test
strings, and model answers about them, may not be kept in the repository), it is replaced through one more appended,
chained record:

```
scripts/record_test_run.py --by <who> --notes "<why this content may not be kept>" \
    --redact artifacts/2026/12/<file>=<redacted copy> \
    --redact <runs/.../x.log.gz>=<redacted plain text> \
    --redact-line <N>=<the record of line N as JSON, with "redacted_fields": [...]>
```

The record (`kind: content-redaction`) holds who and when, the commit, the reason, and under `redaction` for every
replaced file its path, the hash the ledger recorded (`original_sha256`, for a log also the output hash) and the hash
of the redacted copy, and for every replaced ledger line its number, the original and the redacted line hash and the
fields that changed. The script refuses a missing or short reason, anything when the evidence does not verify first,
a file that is not a stored artifact or log or no longer has its recorded hash (so twice is refused), a line change
outside the fields it names (the `prev` must stay), the last line, and re-anchor or redaction records.

What it does and does not do:

- The original records stay: every earlier line keeps the hashes it recorded. The chain runs through a redacted line
  with the ORIGINAL hash the redaction record pins, so no break appears and nothing needs a re-anchor.
- The redacted copies are pinned in turn: editing a redacted file or line, or the redaction record, or removing it,
  fails verification. `verify_test_evidence.py` prints every redaction (who, when, why, what) on every run.
- It is a reviewed change: `backend/tests/test_test_evidence.py` lists the redaction records of this repo
  (`KNOWN_REDACTIONS`). A new one fails that test until the list is extended in the same commit.
- The original content is gone from the working tree but not from git history; rewriting history is the owner's
  decision.

Redactions so far:

| What | When (UTC) | Why |
|---|---|---|
| Six artifacts of 4 Dec 2026 (two copies of the safety judge recordings, one of the judge corpus, the forced-judge run output, the intake eval output, the round 6 deploy log copy) and the notes of ledger line 1809 (`deploy-1204e-qa-safety-judge-forced`); record line in `KNOWN_REDACTIONS` | 2026-12-04 | harmful test strings, removed by the owner's order |

## Retention and policy

- Summaries (the ledger line) are kept forever. Raw logs are kept forever too; they are small (gzip) and only written for
  failures, `--keep` and release runs.
- Rough growth: ledger line about 0.7 KB, so 20 recorded runs a day is about 5 MB a year; raw logs maybe 5 to 20 MB a year.
  If it ever matters, move old `runs/YYYY/` folders to cold storage but keep their ledger lines and hashes in the repo.
- Never edit or delete ledger lines or logs. Mistakes are corrected by appending a new record (a manual one with notes).
  The one exception is content that may not be kept, replaced only through the redaction record above.
- Backfilled entries (`source: backfill`) are reconstructions from docs, flagged with a `caveat`; they are not original evidence.

## Who may write

Anyone or any agent who runs a test, through `scripts/record_test_run.py`, with an honest `--by`. Evidence files are
committed together with the work they cover. Do not write to the ledger by hand.
