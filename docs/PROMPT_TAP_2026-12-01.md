# The prompt tap (R305)

1 December 2026. A private record of every model request exactly as it was sent, for the AI audit
(docs/AI_AUDIT_2026-12-01.md). Off by default. It never records a customer.

## What it is

| Part | File |
|---|---|
| The tap | `backend/lambdas/common/prompt_tap.py` |
| The reader | `backend/scripts/prompt_tap_report.py` |
| Tests (18, no model) | `backend/tests/test_prompt_tap_r305.py` |
| The two knobs | `backend/lambdas/common/plans.py`: `prompt_tap_on`, `prompt_tap_users` |

The tap wraps the one Bedrock client that chat calls go through (`engine/llm.py` `_bedrock()`, which
`llm.complete`, `llm.complete_tools` and the planner's `_converse` all use) and the intake check's own client
(`common/intake.py`). With the tap off, a call costs one attribute read and the request is byte-identical
(tested).

## Switch on and off

Both knobs must say yes. Either one alone records nothing.

```
python backend/scripts/plans_admin.py config set prompt_tap_users <account id of the throwaway test user>
python backend/scripts/plans_admin.py config set prompt_tap_on true
... make the test videos ...
python backend/scripts/plans_admin.py config set prompt_tap_on false
python backend/scripts/plans_admin.py config set prompt_tap_users ""
```

- `prompt_tap_users` takes at most 10 account ids (Cognito `sub`). Never put a customer on it.
- The launcher decides for each request: it removes any `prompt_tap` field a client sent, then writes
  `prompt_tap: true` into the request only when the knobs allow this account. The plan step reads that field;
  the beat step reads it from the stored plan. Every handler sets the answer at its start, so a warm function
  never keeps the last request's answer.
- The knobs are read with the usual 60-second cache. A video already running keeps the answer it started with.

## What it stores, per call

Call id, sequence number, time, video id, phase (`intake`, `plan`, `beat-<id>`), step (the planner's stage
name: `s0`, `s1`, `s1r`, `s2.g1`, `s4_music` ...), model, parameters (max tokens, effort, thinking, structured
or not, tools), the system prompt as blocks (which block carries the cache checkpoint), the output schema, the
messages as sent, the answer, the stop reason, the usage (input, output, cache read, cache write), the latency,
the cost estimate, and the sizes of the parts (the builder's own labels for the beat-sheet prompt).

It does not store: images (only their byte size and a short hash), the account id, embeddings requests, speech
(Polly), speech to text, web search requests (their results are in the next model request, which is stored).

## Where it goes

| Case | Place | Kept for |
|---|---|---|
| A call that belongs to a video | `s3://<assets bucket>/generation/v2/<video id>/prompt_tap/<phase>-<time>-<seq>-<step>.json`, tagged `retention=working` | 7 days for beat-step records (the bucket's existing lifecycle rule); plan-step records until the video is deleted or `--delete` is run |
| A call before the video exists (the intake check) | one CloudWatch log line `PROMPT_TAP {json}`, at most 200 kB | the log group's retention |

No new AWS resource. The beat function may tag, so its records expire after 7 days. The plan function may write to that prefix but may NOT tag (found on the first QA capture, 1 Dec: every record was refused
and nothing was stored): its records are now stored untagged, so they stay until the video is deleted or `--delete` is run. A store that fails logs `PROMPT_TAP_STORE_FAILED <error type>`.

## Privacy rules

1. Allow list only. A real customer is never captured: the default list is empty and the launcher checks it.
2. Test content only: the throwaway account makes videos from invented text and generated pictures.
3. Secrets are removed before a record is stored: AWS keys, bearer tokens, JWTs, provider keys, the signature
   of a signed address, `password=`/`token=`/`api_key=` values, e-mail addresses.
4. Sizes are capped: 400,000 characters per text, 2 MB per record (the longest texts are cut, then dropped;
   the numbers stay; the record says `truncated`).
5. The tap can never fail or slow a video: every error inside it is swallowed and counted.
6. Captures are read into a folder outside the repository. Nothing from a capture is committed.

## Read a capture

```
AWS_PROFILE=qa ASSETS_BUCKET=<bucket> python backend/scripts/prompt_tap_report.py --video <video id> --out <folder outside the repo>
python backend/scripts/prompt_tap_report.py --dir <run A>/records --diff <run B>/records --out <folder>
```

| Output | What it says |
|---|---|
| `calls.csv` | one row per call: model, effort, tokens in, cache read and write, tokens out, the share of output that is not the visible answer (thinking), cost, cost share, seconds |
| `sections.csv` | tokens by part of each prompt (the call's real input tokens shared out by characters: an estimate) |
| `prompts/<seq>-<step>.txt` | the exact request and answer, for reading |
| `bloat.md` | the same paragraph sent in several calls; the same system prompt sent again and whether the cache was read; a static prompt sent with no checkpoint; a cache written and never read; parts above a quarter of a prompt; sentences said twice; output spent on thinking; answers cut off |
| `diff.md` (with `--diff`) | two runs call by call: numbers side by side and the changed lines |

## Delete captures

```
AWS_PROFILE=qa ASSETS_BUCKET=<bucket> python backend/scripts/prompt_tap_report.py --video <video id> --delete
```

or delete the test video (its folder goes with it). Do not rely on the 7 days: plan-step records carry no tag. The intake log lines go with the log
group's retention; filter `PROMPT_TAP` to find them.

## Not wired yet

Calls made outside the launcher, plan and beat steps are not recorded: clip analysis on upload
(`vidup_analyse.py`), the long-video digest (`lv/`), library search (`library_api.py`), the brief questions
(`video_brief.py`). Each needs one line (`prompt_tap.arm(prompt_tap.allowed(user_id), ...)`) at the start of
its handler; they use the same wrapped client.

## First use (QA, 1 December 2026)

Four videos of one throwaway account, 42 records. Measured effect on the video: +0.6 s on a 33 s plan step with 8
records (inside run-to-run noise). Deleting the video removed its capture (0 objects left). One thing learned: a
label names one call only; a call that sets none is named by the first words of its system prompt (in the first
capture the pronounce call appeared under the music stage's name; fixed in code after the capture, not yet deployed).
