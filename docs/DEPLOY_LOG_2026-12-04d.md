# Deploy log, 4 Dec 2026, round 5 (deploy agent 5): main `61a86ae9` to QA and production

Owner order: deploy origin/main to QA, verify, then production (deploy without asking, no customers yet). Rounds 2 to 4: `docs/DEPLOY_LOG_2026-12-04.md`, `-04b.md`, `-04c.md`.

Commit deployed: `61a86ae9` (origin/main at the start). New since `d2f1731e`: W3.3 Make shorts (`clip_shorts_on`), the round 4 reuse fixes (stock clips copied into the new video, length
carried, delivery wording; IAM: `s3:PutObjectTagging` for the plan function), the measured short-video budget (R500 follow-up, `short_budget_up_on`), the fact-check placeholder fix
(R501/R502), raw photo titles (R503), the i18n catalog fix, the web hover fix.

## 1. Tests before the deploy (worktree `/private/tmp/vmk-deploy5`, `scripts/record_test_run.py --by deploy-agent-5`)

| Label | Result |
|---|---|
| `deploy-stack-synth-checks` (the round 3/4 list: stage names, env parity, plans CDK, HD render, lightboard, dubbing, fix word, script effort, video upload, lv, lvd, prompt limits, deletion wiring) | 147 passed, 3 skipped |
| `deploy-changed-area` (claim placeholder R502, clip shorts, delivery wording round 4, end hold R499/R500, `test_i18n`, R500 measured budget, raw photo titles R503, video reuse and its render, delivery record, fact check s9, margin report, first video, script mode delivery) | 518 passed (`test_i18n.py` included: 0 failures) |

## 2. What runs where now

| Stack | Commit | Updated (UTC) | Change (`cdk diff` read first) |
|---|---|---|---|
| `videomk-qa` | `61a86ae9` | 07:10 | 39 functions code only + **one IAM statement added** to `V2PlanFn/ServiceRole/DefaultPolicy` (`s3:GetObject`, `s3:PutObject`, `s3:PutObjectTagging` on `generation/v2/*`); nothing replaced or removed |
| `videomk-qa-vidup` | `61a86ae9` | 07:12 | 2 functions, code only |
| `videomk-qa-lv` | `61a86ae9` | 07:12 | 12 functions, code only |
| `videomk-qa-lvd` | `61a86ae9` | 07:13 | 10 functions, code only |
| `videomk-prod-vidup` | `61a86ae9` | 08:02 | 2 functions, code only |
| `videomk-prod` (step `main2`) | `61a86ae9` | 08:03 | 40 functions code only + the same single IAM statement (prod bucket); 427 resources (limit 500) |
| `videomk-prod-lv` | `61a86ae9` | 08:05 | 12 functions, code only |
| `videomk-prod-lvd` | `61a86ae9` | 08:06 | 10 functions, code only. The first `diff` ended with "Signature expired" after a stall (as in round 3); the second was clean |
| `videomk-prod-share` | unchanged | | `cdk diff`: no differences |
| `app.videomk.com` (`videomk-app-site`, old account) | `61a86ae9` (`frontend/`) | 08:11 | `site.sh app` with the R441/R446 production values (`docs/WEB_PROD_SWITCH_R441.md`). The 16 HTML files served equal the build; the `WatchPage` chunk (with the shorts sheet) and the CSS equal; no QA host or client id in `build/app` |

Production with the round 2-4 flags (`scripts/deploy_prod.sh` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`); QA with the per-stack flags of rounds 2-4. No other CDK
process or stack update was running at any step. `cdk.out` (661 MB) was deleted after the deploys (disk was down to 2.3 GB free).

## 3. Knobs

| Knob | QA before | QA during | QA now | Prod before | Prod now |
|---|---|---|---|---|---|
| `short_budget_up_on` | false | true for A | **false** (A failed, section 4) | off (not stored) | off (not stored) |
| `video_reuse_on` | false | true | **true** | off | **true** |
| `clip_shorts_on` | off (not stored) | true | **true** | off | **true** |
| `grounding_all_beats_on` | true | true | true | off | **true** (R502 fixed; checked live on D1) |
| `script_mode_on`, `narration_off_on` | true | true | true | true | true |
| `pace_on` | true | true | true | off | off (the owner listens first) |

Snapshots: `deploy_log_2026-12-04d/qa_config_before.json`, `qa_config_after.json`, `prod_config_before.json`, `prod_config_after.json` (prod after = before + the three knobs, nothing else).
`plans_admin.py config set ... --stage prod` asks to type `prod` (answered on stdin).

## 4. Verification on QA (real calls, one at a time, no retry)

Test account: the round 3/4 throwaway QA user (unlimited, test credits, excluded from margins). Every video COMPLETE, frames = duration x 30 (A1 and B1 one frame short, as V2 of round 4).

### A. R500 measured budget (`short_budget_up_on` true; the plans record it): **fail** (one number)

| Prompt | Video | Words / expected | Voice | Speech | Share | Length | After the last word | length_cut / lengthened | USD |
|---|---|---|---|---|---|---|---|---|---|
| Why do cats purr? 30 seconds (en 30 s) | `b4bab864-c305-5507-a24e-a2ff33cba187` | 72 / 72 | Amy | 22.42 s | **0.747** | 30.4 s (+1.3 %) | 2.69 s | none / none | 0.0759 |
| How do bees make honey? A short explainer. (en 45 s) | `ff7167ab-785e-5069-b958-50af071c38a5` | 108 / 108 | Amy | 37.34 s | 0.830 | 45.4 s (+0.9 %) | 2.70 s | none / none | 0.0952 |
| ¿Por qué el cielo es azul? Explicación corta. (es 30 s) | `8bb45115-70df-5bdf-a666-83143374524a` | 77 / 76 | Sergio (eu-west-1) | 23.21 s | 0.774 | 30.4 s (+1.3 %) | 2.47 s | none / none | 0.0833 |

The cats video misses the 0.75 floor by 0.003: Amy read the 72 words at 3.21 words a second (the procedure's English rate is 3.0). Everything else passes, including the Spanish
after-the-last-word (2.47 s, round 4 was 3.94 s). Round 4 shares were 0.704 / 0.771 / 0.700. The knob was set back to false on QA and is not stored on production.
Caption fade at the last word: `r500_stills.jpg` (per video, 0.3 s before the last word ends and 1 s after).

### B. Make another (docs/MAKE_ANOTHER.md section 9), from V5 `04da4955` (its clips were still there): **pass**

| Check | Shape 9:16 `21f9eecd-f0e9-512b-81ac-291c22926864` | Language es `3df02903-f9a7-5be5-9e4f-4f77858307e7` |
|---|---|---|
| Offer / charged | 1 / 1 | 1 / 1 |
| File | 720x1280, 30.4 s + 2.4 s card (V5: 30.4 s), `target_seconds` 30 carried | 1280x720, 30.6 s + card (never cut) |
| Clip scenes | footage in both (scenes 1 and 4), moving (frame difference 7.9 and 11.0); `videoB1_contact_sheet.jpg` | footage in both; `videoB2_contact_sheet.jpg` |
| Clip files | both `clip_asset` under `generation/v2/21f9eecd.../assets/`, S3 tag `retention=working` on both (the new IAM statement works) | both under the new folder |
| Logs | no `CLIP_REFUSED` / `IMAGE_REFUSED` in `v2_render_chunk`, `v2_render_chunk_hd`, `v2_plan` | |
| Speech | V5's, unchanged | Lucia (es-ES woman, nearest to Amy); Amazon Transcribe es-ES: 72 heard, 71 matched in order ("hercios" heard "Hzos"), caption start vs heard start mean 0.071 s, max 0.201 s |
| Delivery | "Made from your video of 4 Dec 2026: same pictures and script, new shape (vertical 9:16)." | "Made from your video of 4 Dec 2026: same pictures, new language (Spanish)." |
| Cost | cost_usd 0, c_render 0.0174 | c_reuse 0.0078, c_speech 0.0129, c_render 0.0169, no c_stock; 0.0376 |

### C. Make shorts (docs/CLIP_SHORTS.md): **pass**

No 3-12 minute recording-led video of the test account existed (the only 3-minute ones on QA belong to a personal account), so one was made: a 191.5 s talk ("Three habits for
better sleep", 495 + 140 words, Polly standard Matthew, USD 0.0134) over a 1280x720 still, uploaded to My media (transient, as the web attach does), then Create "Use my talk
recording as it is, in my own voice, with subtitles. Don't add narration." The review said `edit_route: recording`, 4 credits for 3.19 min. Video `3f767404-bffa-57d4-8b3a-cca02913ec45`,
193 s, 4 credits, USD 0.0756 (cost_usd 0.0271, c_render 0.0219, c_brief 0.0002, c_digest 0.0264).

| Check | Result |
|---|---|
| Peek | `{status: available}`; V5 (not recording-led): `shorts: null, reason: not_recording` |
| Proposal | 4.4 s, one Sonnet call, 3 clips (`source: model`): "Why going to bed earlier rarely fixes your sleep" (0:07-0:34), "Go outside within an hour of waking" (0:34-0:59), "Our brains do not have an off switch" (1:41-2:10); hooks 88/72/70. Price on QA: 1 credit a short, selection 0 (QA runs `credit_scale` 1, where the doc says the selection is inside the short; production shows 3 each + 2 at x10). Second look 0.3 s, no new call (`shorts_offer` on the row) |
| Made | c1 + c2: quoted 2 = charged 2. `c9ece528-87ba-5e65-8eb2-21da9eeccb52` (26.7 s + VideoMK card = 29.1 s), `19ef6763-6726-556b-b735-1071df0c0c3e` (25.0 s + card = 27.4 s); both COMPLETE in 42 s |
| Picture | 720x1280; `framing: fit`: the whole 16:9 recording over its blurred, darkened copy; no crop (`shorts_contact_sheet.jpg`) |
| Edges | compared with `recording.json`: no word cut at either edge; c1 starts after "work." with "The first habit..." and ends on "made."; c2 starts with "The second habit..." and ends on "easier." |
| Captions | the speaker's words as spoken; title card off as asked |
| Sound | `music: null`; 10 and 7 pauses below -50 dB (no bed under the voice) |
| Records | `shorts_of` = the source, `shorts_clip`, `shorts_units` 4.5 (with the selection) and 3, `c_shorts_select` 0.0076 on the first; delivery "Cut from your video of 4 Dec 2026: 0:07 to 0:34 of your recording, shown whole." / ES "Recortado de tu video del 4 dic 2026: de 0:07 a 0:34 de tu grabación, completa en pantalla." |
| Margin report (qa) | SHORTS FROM A RECORDING: n 2, cost / own price P90 0.54, ok; selection calls 1, 0 with no short made. Reuse shape and language lines ok |
| Spend | 0.0167 for both shorts (the selection call is in the first short's cost_usd) |

### D. Regression and wording: **pass**

* Delivery lines of every video above read with `X-Locale` en and es: each has a title and a line, no duplicates, no "Music: music", no English words in Spanish lines.
* R501/R502 live: product video D1 `0fef2581-e468-5d73-bf98-6137412dfb57` (round 4's V1 bakery text, script mode, `grounding_all_beats_on` true): 90/90 words, "Your text, as written",
  facts line "We could not check 3 facts: “Rosa's Bakery”, “Mill Street” and 1 more." The kind-claim placeholder is counted, never quoted (the fix's design in `common/delivery.py`);
  c_ground 0.000256; `as_asked`; USD 0.0820. (Round 4 showed the placeholder text itself.)
* R503: no raw photo or file titles on any contact sheet (A1-A3, B1, B2, D1).
* Seen, not new: stock-CLIP straps carry the clip's lowercase description ("close view of a sleeping cat breathing gently", "campo abierto bajo cielo despejado", "puesta de sol
  roja en el mar"); the language reuse B2 has no "Language" entry while the shape reuse B1 has one; the facts line's "and 1 more" refers to the checker's placeholder, not to a third fact.

## 5. Production smoke (read-only, throwaway user, deleted)

capabilities 200: `voice.no_narration` present, `pace` absent, first video eligible. Review of the no-narration prompt: ok, "No narration", "Upbeat music"; review of "Why do cats purr?
30 seconds": ok. Script quote: 10 credits (x10), `creator_text`, 90 words. Reuse quote and shorts peek of an unknown id: 404 `not_found` (with the knobs on the lookup runs; off
would answer `off`). Web app: section 2. Account delete 202, Cognito user removed. Note: the first smoke attempt ran against QA (the helper reads its stage at import; `VSTAGE=prod`
is needed) and was repeated; that QA throwaway user was deleted too.

## 6. Spend

| Item | USD |
|---|---|
| A1, A2, A3 (incl. c_brief) | 0.0759 + 0.0952 + 0.0833 = 0.2544 |
| B shape, B language | 0.0174 + 0.0376 = 0.0550 |
| Amazon Transcribe of B2 (33 s) | 0.0132 |
| Polly standard for the talk recording (3,341 characters) | 0.0134 |
| Recording-led source video (incl. c_digest 0.0264) | 0.0756 |
| Two shorts (incl. the selection call 0.0076) | 0.0167 |
| D1 product video | 0.0820 |
| Reviews outside the videos (recording review, smoke tests), about | 0.005 |
| **Round 5 total** | **about 0.515** (cap 1.20, stop at 1.00); program total about 1.74 of 5.00 |

c_stt and c_vidup were 0 on every video. Polly (the talk) and Transcribe (B2) were called directly; no Bedrock call was made directly.

## 7. Rollback

| What | How (from `backend/` of a checkout, `.venv` on PATH, profile `qa`) |
|---|---|
| Production knobs | `echo prod \| plans_admin.py config set video_reuse_on false --stage prod` (and `clip_shorts_on`, `grounding_all_beats_on`); or the stored JSON exactly: `aws ssm put-parameter --profile qa --region eu-west-1 --name /videomk/prod/plans/config --type String --overwrite --value file://docs/deploy_log_2026-12-04d/prod_config_before.json` |
| QA knobs | `plans_admin.py config set video_reuse_on false --stage qa` / `clip_shorts_on false`; or `qa_config_before.json` the same way |
| Production server code to round 4 | a worktree at `d2f1731e` (layers symlinked to `/tmp/vmk-merge/backend/layers`), then `scripts/deploy_prod.sh vidup|main2|lv|lvd deploy` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`; check no CDK process runs first. This also removes the plan function's added IAM statement (harmless either way) |
| QA server code | the same at `d2f1731e` with the QA per-stack flags (`qa.sh main/vidup/lv/lvd deploy`) |
| Web app | `AWS_PROFILE=default aws s3 sync /private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad/da5/web_rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"`, then `aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'` (snapshot of 1,077 objects, 17 MB, taken before the publish; temporary: otherwise build `d2f1731e` with `site.sh app` and the R446 values) |

## 8. Left open

* R500: the cats video's share 0.747 against the 0.75 floor (Amy 3.21 words a second at 72 words). Either the English rate constant (3.0) moves up a little, or the floor is judged
  with a tolerance; then the three-video check again. `short_budget_up_on` stays off on both stages.
* `pace_on` on production after the owner has listened (round 4 samples).
* Stock-clip straps showing the clip's lowercase description; the language reuse without a Language entry (wording, small).
* Shorts on production: no real shorts job was made there (QA only, as planned). Production prices are x10 (3 a short, 2 the selection).
* The QA test account keeps its videos of rounds 3-5, including the talk recording (`My media` item `c845f3efe8bf4996`, transient: removed 7 days after last use) and the two shorts.
