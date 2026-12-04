# Deploy plan, round 7 (deploy prep agent 7, 4 Dec 2026): one combined QA-then-prod release

Prep only: nothing below was deployed, no knob was changed, no model was called. Read-only `cdk diff` and `describe` only.

## 1. Release tip

| | |
|---|---|
| Release tip T (code) | `c3b33442` (R539 failure fix, on top of `c1f250e3` Dynamic v2 complete). origin/main at prep end: `1e7de222` = T + `docs/PARKED_2026-12-04.md` only |
| Includes | R523 guardrails (shadow), R525 enumeration check, R533 illustrations refund, R537 number localise + ko/ja, R530/R536 dynamic v2 (QA-only knob), R538 knob `animation_sets_on` (no reader yet), R539 failure fix, the stale-test fix `f829f76a` (`test_narration_pace`: accent names carry ko and ja since `2a33a925`) |
| Excluded | cut-out speed R525 (not on main), the animation sets build (not pushed), anything pushed after T |
| Previous | QA `7a771762` (main stack only; QA vidup/lv/lvd still `d310d3b6`), prod `d310d3b6` |
| Deploy worktree | `/private/tmp/vmk-deploy7` (detached; move it to the final tip with `git checkout --detach <tip>` before deploying; layers are untracked and stay) |

## 2. Layers (in `/private/tmp/vmk-deploy7/backend/layers`, untracked)

| Layer | Source | Size | Import check (Docker `python:3.12-slim`, `--network none`) |
|---|---|---|---|
| `engine_deps` (x86) | copied from the lead's worktree `agent-a019b1f9c13d8f4ec` (built for `7a771762`; no requirements change since) | 148 MB | numpy 1.26.4, PIL 10.4.0, imageio_ffmpeg (ffmpeg 7.0.2-static runs), resvg_py: OK |
| `engine_deps_arm64` (matting merged in) | copied (same) | 127 MB | same + `ai_edge_litert.interpreter`: OK on aarch64 |
| `matting_deps_arm64` | copied (same); already merged into `engine_deps_arm64` (`merge_into_arm64`, checked: identical files) | 19 MB | in the arm64 layer |
| `vidup_deps` | rebuilt `build_layer.sh` (pip manylinux wheels, no Docker) | 90 MB | PIL, imageio_ffmpeg: OK |
| `tracer_deps` | rebuilt | 161 MB | numpy 2.5.5, scipy 1.18.1, PIL 13.0.0, vtracer, resvg_py: OK |
| `apple_deps` | rebuilt | 12 MB | cryptography 43.0.3: OK |
| `lv_deps` | rebuilt | 145 MB | numpy, PIL, imageio_ffmpeg: OK |

`git diff 7a771762 c3b33442 -- backend/layers`: empty, so the engine layers were not rebuilt.
Render package: `backend/lambdas` 86 MB on disk (incl. the six Noto Sans KR/JP fonts, 15.6 MB) + arm64 layer 127 MB = at most about 213 MB of 250 MB unzipped. The lead measured 201.6 MB live at `7a771762`.

## 3. Tests (`scripts/record_test_run.py --by deploy-prep-7`, one file per process, on T)

| Label | Result |
|---|---|
| `deploy7-test_qa_failure_r539_short_section` | 8 passed |
| `deploy7-test_dynamic_recording_captions_r530` | 8 passed |
| `deploy7-test_no_credit_minute_wording` (credits wording guard) | 40 passed |
| `deploy7-test_narration_pace` (stale test fixed) | 106 passed |
| `deploy7-synth-test_env_parity_r456` | 15 passed |
| `deploy7-synth-test_stage_names_r265` (incl. the 500-resource limit) | 24 passed |
| `deploy7-synth-test_guardrails_cdk_r523` | 4 passed |

Not run (owner: credits low, essentials only; disk fell to 2.0 GB free from other processes): the calm golden pins, the rest of the round 3-6 synth list, the
safety/intake, number localise r537, voices/cjk, enumeration, illustrations refund, delivery, i18n suites. The lead's agents ran those on their commits.
**Run the seven calm pins on T before the QA deploy if time allows** (each in its own process: `test_calm_golden_r341`, `_text_scenes_r424`, `_sketchboard_r434`,
`test_maps_calm_golden_r425`, `_flow_r431`, `_text_over_picture_r432`, `test_watermark_r408`).

## 4. Read-only `cdk diff` on T (logs in the prep scratchpad `d7/`)

| Stack | Change | Replaced / deleted |
|---|---|---|
| `videomk-qa` | 39 functions code; +`AWS::Bedrock::Guardrail`, +`GuardrailVersion`, +`IAM::ManagedPolicy`, +2 outputs; env added: `GUARDRAIL_ID`/`GUARDRAIL_VERSION` (3 functions), `PLANS_PICTURES_CHOICE_DEFAULT`, `PLANS_NUMBER_LOCALISE_DEFAULT`, `PLANS_ANIMATION_SETS_DEFAULT` (8 functions). Engine layer fingerprint unchanged | nothing |
| `videomk-qa-vidup` | 2 functions code + `VidupDepsLayer` content (new layer version) | layer version only (stateless) |
| `videomk-qa-lv` | 12 functions + `LvDepsLayer` new version | layer version only |
| `videomk-qa-lvd` | 10 functions + `LvDepsLayer` new version | layer version only |
| `videomk-prod` (`main2`, `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`) | 40 functions code; the same +3 resources and +2 outputs; the same env (9 functions + 3 guardrail); `EngineDepsLayer` and `AppleDepsLayer` new versions | layer versions only (stateless) |
| `videomk-prod-vidup` | 2 functions + `VidupDepsLayer` new version | layer version only |
| `videomk-prod-lv` | 12 functions + `LvDepsLayer` new version | layer version only |
| `videomk-prod-lvd` | 10 functions + `LvDepsLayer` new version | layer version only |

No table, bucket, user pool or other stateful resource is replaced or deleted. The plan function's `PutObjectTagging` statement is already live (no IAM diff).
Resource counts (main stacks, limit 500): QA 420 live, 423 after; prod 427 live, 430 after.
Not diffed (no reason to deploy): `-share`, `-pay`, `-wb-tracer`, `-clips-obs`, admin, guard. Web: `app.videomk.com` and `videomk.com` change with the frontend commits (Composer, SettingsSheet, i18n ko/ja).

## 5. Commands (from `/private/tmp/vmk-deploy7/backend`, `.venv` on PATH; check `pgrep -f aws-cdk` empty and the stack not `*_IN_PROGRESS` first; `rm -rf cdk.out` after each stack, disk)

Wrappers (copies of round 6's, paths changed): `<scratchpad>/d7/qa.sh <main|vidup|lv|lvd> <diff|deploy>` and `<scratchpad>/d7/prod.sh <vidup|main2|lv|lvd> <diff|deploy>`
(scratchpad = `/private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad`).

QA (profile `qa`, eu-west-1), order main, vidup, lv, lvd:
```
npx --yes aws-cdk@latest deploy videomk-qa -c stage=qa -c engine=v2 -c readyAspects=16:9,9:16,1:1,4:5 -c betaAspects=9:16,1:1,4:5 -c intakeEnabled=1 \
  -c readyResolutions=720p,1080p,2160p -c deckToVideo=1 -c imageCatalog=1 -c socialGoogle=1 -c socialApple=1 -c clipsOnDemand=1 \
  -c "httpUserAgent=videomk/1.0 (hello@videomk.com)" -c planner=v3 -c videoUpload=1 -c vidupApiUrl=https://nct71w0g7b.execute-api.eu-west-1.amazonaws.com \
  -c shareBucket=videomk-qa-share-sharebucket665aa2c6-pqwt3vdes5zb -c shareDistributionId=E2DX2AWG92RRNR -c videoDigest=1 -c lvDeletion=1 --require-approval never
npx --yes aws-cdk@latest deploy videomk-qa-vidup -c vidupStack=1 -c stage=qa --require-approval never
npx --yes aws-cdk@latest deploy videomk-qa-lv -c stage=qa -c longVideo=1 --require-approval never
npx --yes aws-cdk@latest deploy videomk-qa-lvd -c stage=qa -c lvDigest=1 -c 'lvdCallers=["VideoGenerationSFLauncher","v2_plan"]' --require-approval never
```
If the CDK client idles with the change set AVAILABLE (rounds 3-6, lvd), stop it and `aws cloudformation execute-change-set --stack-name <S> --change-set-name cdk-deploy-change-set`.

Prod (same account, `scripts/deploy_prod.sh`), order vidup, main2, lv, lvd:
```
export API_CERT_ARN=arn:aws:acm:eu-west-1:552357225438:certificate/72f5eb36-8159-4201-b3ce-03527ee258ca \
       AUTH_CERT_ARN=arn:aws:acm:us-east-1:552357225438:certificate/5f811dab-4893-48ad-8f5f-d06f9150bdec SMOKE_AUTH=1
scripts/deploy_prod.sh vidup deploy; scripts/deploy_prod.sh main2 deploy; scripts/deploy_prod.sh lv deploy; scripts/deploy_prod.sh lvd deploy
```
Web (old account, profile `default`, from `frontend/` of T): `site.sh app` with the R441/R446 production values (`docs/WEB_PROD_SWITCH_R441.md`); public site `site.sh build` then
`cdk deploy videomk-site -c site=1 -c sitePhase=full` (`cdk diff` first: only `SourceObjectKeys` expected). Check: no QA host or client id in `build/app`; served HTML equals the build.

## 6. Knobs (deploy phase only; `plans_admin.py config set <knob> <v> --stage <s>`, prod asks to type `prod`; snapshot `config show` before and after, compare JSON)

QA ON: `narration_cjk_on`, `voice_longform_on` (opt-in only), `enumeration_check_on`, `guardrails_shadow_on`, `guardrails_output_shadow_on` (shadow only), `number_localise_on` (stage default).
Leave: `pace_on` (on), `pictures_choice_on` (ON, the lead's), `motion_dynamic_enabled` (as is), `animation_sets_on` (QA on by stage default), `cutout_v2_on` OFF.

Prod: `safety_judge_on`, `short_budget_up_on` already on. ADD, each after its QA check: `narration_cjk_on` (after the QA language videos pass), `voice_longform_on` (opt-in, no default change),
`enumeration_check_on` (after one QA check), `guardrails_shadow_on` + `guardrails_output_shadow_on` (shadow: logs, never acts), `number_localise_on` (after the German QA video).

**Prod must-nots (read the stored knobs after the deploy):** `pictures_choice_on` OFF, `cutout_v2_on` OFF, `motion_dynamic_enabled` OFF, `animation_sets_on` OFF, `sourcing_v2_on` and
`flow_v2_on` untouched, `guardrails_on` and `guardrails_output_on` (acting) OFF, `pace_on` OFF. Also confirm the new stage defaults on prod functions: `PLANS_PICTURES_CHOICE_DEFAULT`,
`PLANS_ANIMATION_SETS_DEFAULT` false/off (`aws lambda get-function-configuration`).

## 7. Verification

* Each stack UPDATE_COMPLETE; `v2_render_chunk` code size + arm layer under 250 MB (download and measure as R524).
* Guardrail resource present (`aws bedrock get-guardrail`), version matches `GUARDRAIL_VERSION` on the 3 functions; shadow lines in logs only, no stop caused by a guardrail.
* QA (benign inputs only, small, costed, cap per AGENTS.md; CLAUDE.md account safety): one German video (number localise), one ko or ja language video (narration CJK), one enumeration check, one long-form opt-in voice; illustrations refund ledger reason `illustrations_unused` on a test where pictures go unused (unit-covered; live only if it happens).
* Prod smoke (read-only throwaway user, deleted): capabilities 200, one benign review, terms page, app loads; then the must-not list above.

## 8. Rollback

| What | How |
|---|---|
| QA server | worktree at `7a771762` (main) / `d310d3b6` (vidup, lv, lvd), same layers, QA flags above |
| Prod server | worktree at `d310d3b6`, `deploy_prod.sh vidup|main2|lv|lvd deploy` with the prod flags. Removing the guardrail resources is part of that deploy (stateless) |
| Knobs | `config set <knob> false --stage <s>`, or the before-snapshot JSON with `aws ssm put-parameter --overwrite` (`/videomk/<stage>/plans/config`) |
| Web app / public site | round 6 copies in `<scratchpad>/da6/web_rollback/app` and `/site` (`aws s3 sync ... --delete` + CloudFront invalidation `E2PEGI20IYCMSO` / `E1WN1N8YXNFBUD`, see `DEPLOY_LOG_2026-12-04e.md` section 7) |

## 9. Blockers and risks

* Disk: 2.0 GB free at prep end (fell from 8.8 GB through other processes; prep's own `cdk.out` folders were removed after each diff). A `cdk deploy` stages about 365 MB per main stack: free at least 3 GB before the deploy.
* Layer versions: 4 stacks publish new (identical-requirement) layer versions; stateless, accepted per round 6.
