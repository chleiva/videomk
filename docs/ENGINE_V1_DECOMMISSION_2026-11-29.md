# Engine v1 and planner v2 decommissioned (R210)

Owner, 29 Nov 2026: "If there has been no fallback from v3 to v2, fully decommission v2 and remove it from the code completely, so there is no more confusion; and also version 1." Then: "Nobody is using production, it is just a deployment, so we can definitely completely decommission version 2, remove every single line of code, version 2 or version 1, please."

The word "v2" meant three different things; this is what each is now.

| Name | What it was | Status after R210 |
|---|---|---|
| **Engine v1** | the first pipeline: `lambdas/generate_video/` (intent and plot, one generated still per scene, MoviePy render), Step Functions workflow `generate_video_workflow` | **removed** |
| **Planner v2** | the original script writer (`engine/director.direct`, `plan.generate_plan`, `staged.generate`, their prompts), the fallback of planner v3 and the planner of prod | **removed** |
| **Engine v2** | the Step Functions infrastructure `backend/engine_v2.py` and `lambdas/engine/` (plan, beats, timeline, chunked render, finalize). The name only says "the second pipeline" | **stays**: it is the only engine; `-c engine=v2` is accepted and does nothing |

Planner v3 (`engine/v3/`) is the only planner. There is no switch (`planner`, `planner_beta` for the planner, `PLANNER_DEFAULT`), no `v2-fallback`, and no second writer to rescue a failed video.

## 1. What engine v1 was and what was removed

Before this change the stack always built the v1 workflow, whatever `-c engine` said (the flag only decided which machine the launcher started). So QA and prod both carry v1 resources although nothing ever started them.

Removed (v1): `generate_video/handlers/{intent_plot,assets_plan,asset_scene,assets_collect,storyboard_render}_handler.py`, `generate_video/{plot_creation,storyboard_creation,render,bedrock,openai_images}.py` (render.py alone was 1,176 lines), the v1 font, the MoviePy layer `layers/video_deps`, and in `backend_stack.py` the v1 functions, their IAM (Bedrock, OpenAI key, the legacy Secrets Manager read, `generation/assets/*`), the v1 state machine, the layer, the `engine` branch (v2 is built unconditionally) and the `v2 is None` checks. `build_layer.sh` builds `engine_deps` by default. Kept because v2 uses them: `generate_video/{db,auth}.py` and the `mark_failed` / `mark_rejected` handlers (the package keeps its name: the deployed functions point at it). The statuses `PLOT_CREATION` / `ASSETS_CREATION` are statuses of the current pipeline and stay; so does the cleanup of `generation/assets/<video>/` in video and account deletion (harmless, covers any old data).

### CloudFormation: what disappears

| Resource | Count |
|---|---|
| `AWS::Lambda::Function` IntentPlot, AssetsPlan, AssetScene, AssetsCollect, StoryboardRender | 5 |
| `AWS::IAM::Role` (one per function) + the workflow's | 6 |
| `AWS::IAM::Policy` (default policies) + the workflow's | 5 |
| `Custom::LogRetention` | 5 |
| `AWS::StepFunctions::StateMachine` `generate_video_workflow` | 1 |
| `AWS::Lambda::LayerVersion` `VideoDepsLayer` | 1 |
| **Total** | **23** |

* **QA main stack** (`cdk diff videomk-qa`, QA flags, read-only): 491 resources before, **468 after**; the diff shows these 23 as destroy, 0 added, and otherwise only the new code package on the other functions.
* **Prod main stack** (`cdk diff videomk-prod --no-change-set`, prod flags, read-only, 29 Nov): 388 resources deployed now, **421 after** a deploy of this branch (57 created, 24 destroyed). Planner v2's removal adds nothing: it is code in the existing Plan function.

## 2. Safety check: nothing needs v1

QA (read-only, profile `qa`, eu-west-1, 29 Nov 2026):

* `generate_video_workflow` has 0 executions and no `ExecutionsStarted` datapoint between 20 and 30 Nov; the five v1 functions have no `Invocations` datapoint and their log groups hold 0 streams.
* 336 rows in the videos table: 321 COMPLETE carry `plan_key` (the engine's plan); none carries a `storyboard` attribute (only v1 wrote it). The 12 rows without `plan_key` are 3 failed and 2 rejected before planning and 7 cost-only rows.
* Under `generation/` the assets bucket holds only `v2/` (v1 wrote `generation/assets/`).
* No EventBridge rule or alarm names a v1 function or machine; `GenerateEndedBadly` watches `generate_video_workflow_v2`; no API route integrates a v1 function; the launcher starts `STATE_MACHINE_ARN`.

Prod: the v1 resources are in the prod stack too (they were built regardless of `-c engine`), and prod's deploy flags are `-c engine=v2`, so nothing could start them. Removing them is a CloudFormation delete of the same 23 resources (no table, bucket or Cognito involved).

## 3. How to see the old code

Annotated tag **`engine-v1-last`** (pushed) points at `bbdd2aa169bbf77d70410a928da292f53705c88d`, the last commit with BOTH v1 and planner v2 in it.

```
git show engine-v1-last:backend/lambdas/generate_video/render.py
git show engine-v1-last:backend/lambdas/engine/director.py
git diff engine-v1-last decommission-v1 --stat
```

## 4. Planner v2: what was removed

* Modules: `engine/director.py` (the v2 `direct`; the constants v3 used moved into `engine/v3/director.py`), `engine/research_memo.py` (the research reuse of the v3 to v2 fallback), `common/planner_version.py` (its `flags_item` / `is_tester` moved to `common/treatment_switch.py`).
* In `engine/plan.py`: `generate_plan`, `system_prompt`, `photos_prompt`, `clips_prompt`, `frame_prompt`, `build_user_prompt`, `scene_docs` and the prompt texts and rules only they used (`SCENE_DOCS_BASE`, `IMAGE_DOC`, `CLIP_DOC`, `SYSTEM_PROMPT`, `ELEMENT_INTRO`, `quality_rules`, `images_rule`, the spoken-rhythm, list, grounding and short-form rules, `ask_with_effort`, ...). In `engine/staged.py`: everything but `is_staged`, `section_count`, `parse_outline` and their constants. Also `common/vidup.planner_block`, `scenes/registry.docs_by_family`, `skills.platform_skills_enabled`. Nothing in `plan.py` that v3 imports was touched (`validate_plan`, `sanitize_props`, `enforce_opening`, the length and budget helpers ...).
* The switch: the request's `planner` option (a `planner` in a request is ignored), `PLANNER_DEFAULT` on the launcher, `planner` in stages.json and `-c planner=` (`-c planner=v3` is accepted and does nothing, `-c planner=v2` is refused), the `v2-fallback` stamp, `v3_fallback_reason` / `v3_fallback_cost` (still readable on old rows, never written), the `planner_v3` first-video check.
* What stays on purpose: `get_video`, the admin console and `costs` still READ `planner` values `v2`, `v2-fallback` of old rows (and new rows are `v3`, or `deck` for a deck video); `scripts/v3_fallback_report.py` still reads old rows; `deck_plan.py` (its own prompts, it was never planner v2); the admin flag `planner_beta` keeps its name (it now only makes an account a tester for `treatment`).
* Dev scripts that called `engine.director.direct` (`eval_plans.py`, `cost_probe.py`, ...) now call `engine.v3.director.direct`; they need the model, so they were not run.

Size: with engine v1, 24,000 bytes of font aside, the backend lost **3,519 lines and added 494** (production code, layers and stack, 16 files deleted); tests lost 1,796 lines and gained 1,225 (the deleted tests tested v1 or planner v2 only; the others were rebuilt on v3, see section 7).

## 5. The failure path now (nothing rescues a failed plan)

Failed videos keep what already existed: refund, `can_retry` / `retry_kind`, resume (`common/failure_kinds.py`, `common/recovery.py`). New in R210:

**The one known failure class: `[s2r.sec1.board] V3Failure: s2.sec1: 8 of 8 scenes have no usable props after 2 round(s)`** (QA video `59952656-488b`, the owner's 12-minute Spanish cartoon with the board extra, 29 Nov 11:46 UTC).

* Root cause: `.board` is the props call for the presenter beats of a cartoon with boards (`stages.free_props`); it has no schema and its prompt names no answer envelope, so the model answered in a shape the reader did not accept (the reader took exactly one envelope), and the two repair rounds ("answer with ONLY the same JSON") repeated the same shape: 2,170 tokens written, 6,616 more in the repairs, none read. The row's reason has no `(...)` suffix, so the code that ran predates commit `4d6fae1` (R198, same day), which made the reader accept every envelope (12 tested) and name the unusable reason. Planner v2 then wrote the whole video (it rescued it). Not the stage plans (R206 to R208 run after the props exist).
* Fixes: (1) R198's envelope reader, now covered by `tests/test_r198_cap_fallback.py` (12 envelopes); (2) NEW: an answer with no JSON at all in the first round no longer fails the section at once, it goes through the same two repair rounds; (3) NEW, deterministic: a board that is still unusable after the rounds gets ONE written title from its own narration (`stages.salvage_boards`: its first three words, at the top of the board, finished on the last of them, validated by the real sanitizer), so a section is never lost to boards; the count is in the stage ledger (`board_salvaged`) and the log (`V3_BOARD_SALVAGED`). Boards are not the only failure class: any other stage that cannot deliver still raises `V3Failure` (a beat sheet that stays unusable, a schema the API refuses, more than half the scenes refused by the sanitizer).
* **Live proof is still missing.** Of the four cartoon videos made on QA since v3 became the default, the three after R198 had no board extra, so none ran `free_props`. One real cartoon with the board extra (section 6) is the check.

**Resume from a failed planner stage** (`engine/v3/checkpoint.py`): every model answer of the planner is kept under the sha256 of its whole request (model, effort, thinking, limit, system, messages, schema) and so is the research (web agent, encyclopedia notes), in `generation/v2/<video>/v3_checkpoint.json`, written after every new answer. When a stage fails, the answers of THAT unit are forgotten (a failure that came from reading an answer is not read the same way again), earlier stages stay. The Plan step marks `plan_checkpoint` on the video row when it starts; a FAILED row with that mark and a stored request is resumable: `POST .../resume` (the "Try again from where it stopped" button, same limits: 3 resumes, never charged, the same error again after a resume is terminal) starts the Plan step again with its own input (as the launcher started it; the photos are given back as in "Try again"), and the planner asks only what was never answered. A cached answer costs nothing (`cost_usd` 0, `cache_hit` in the ledger); a Lambda timeout is resumable too. Not cached (cheap, re-asked): the look, background and polyglot decisions and the photo reading. The first-video gate's second plan is a new plan: it does not read the checkpoint. A new attempt ("Try again") clears the folder with everything else.

## 6. Prod: what a deploy of this branch does, and whether prod can run planner v3

Read-only, prod account 464863885161, us-west-2, 29 Nov:

* `cdk diff videomk-prod --no-change-set` with the flags of `/tmp/deploy_stack.sh prod`: 388 deployed resources, 57 created, 24 destroyed, no replacement. **Nothing destructive**: destroyed are the 23 v1 resources and one API Gateway deployment (replaced by the new one); the tables, the assets bucket, the Cognito pool, the certificates and the domain only get the `project=videomk` tag; the videos table gets one new index (`GSI_UsageDay`, built online); the media bucket CORS allows `PUT`; the Cognito login branding assets change. Created: the Plans tables, alarm and schedule, the dictation, gallery and plans functions, the resume route and the HD render function, and the other features prod has not had yet (this branch is far ahead of prod).
* Models: `anthropic.claude-sonnet-5-5` and `anthropic.claude-haiku-5-5` are ACTIVE in us-west-2 and the profiles `global.anthropic.claude-sonnet-5-5` and `global.anthropic.claude-haiku-5-5` are ACTIVE. **But the account's Bedrock quotas for both models are 0** (tokens per minute, cross-region and global; QA has 6,000,000 for Sonnet 5.5 and 10,000,000 for Haiku 5.5; the quotas are adjustable; no request is pending). **Prod cannot run planner v3 as it is**: every plan call would be throttled. A Service Quotas increase for the four quotas (`L-94A31E46`, `L-31AB82D0` Sonnet 5.5; `L-47520EB7`, `L-F26CA8D1` Haiku 5.5) is needed first, and only the owner or the account admin can ask for it. (Sonnet 4.6 has 6,000,000 there, but v3 was never run on it and it is not what QA proved.)
* Flags prod needs for v3: drop `-c planModelId=us.anthropic.claude-sonnet-4-6` and `-c reviewModelId=us.anthropic.claude-haiku-4-5-20251001-v1:0` (the defaults are the two Claude 5.5 global profiles QA uses), `-c videoRecovery=1` (the resume route and the guard; off by default outside QA), and optionally the QA look flags (`-c vectorScenes=1 -c whiteboard=1 -c presenters=1 ...` as in `stages.json`). The engine functions already may invoke any foundation model and inference profile.

## 7. Tests

* New: `tests/test_engine_v1_removed.py` (no v1 resource in the QA-like stack, `-c engine=v2` is a no-op, anything else is refused, `generate_video` holds six files, every handler of the stack imports), `tests/test_planner_removed.py` (a `planner` in a request is ignored, plans and rows are stamped v3, old values are still readable, `-c planner=v3` no-op and `v2` refused, no `PLANNER_DEFAULT`), failure-path and checkpoint tests in `tests/test_v3_director.py` (a failure raises with its cost and stage, the plan step records the cost and the checkpoint mark, a resume asks only what is missing, the research is not made twice, boards nobody could read get their title) and `tests/test_video_recovery.py` (the resume of a failed Plan step).
* Shared fixtures: `tests/v3_replay.py` (the pipeline tests' stub: planner v3 plays back whatever plan `llm.complete` is stubbed with) and `tests/v3_fake.py` (the recorded answers of `tests/fixtures/v3`).
* Deleted: tests that only tested v1 or planner v2 (the v2 prompts, the `generate_plan` and staged loops, the planner switch, the v2 byte-identity guards); rebuilt on v3 where they tested shared behaviour (validate_plan, length fit, curate, polyglot, whiteboard policy, research, voices, looks, own media). Failures that were already there before R210 (checked against `engine-v1-last`): `test_v3_treatment` staged golden digests (2), `test_bg_loops_wiring` stack grant count (1, the HD render function), `test_deck` plan-handler stub (1), `test_polly_lively` voice casting (4).

## 8. Deploy

QA then prod, from the branch `decommission-v1`, with the usual scripts; `-c engine=v2` and `-c planner=v3` can stay in them (both do nothing). QA deletes 23 resources and updates the code of the others; no data is touched. See the report for the order and the checks.
