# Deploy log, 4 Dec 2026, round 4 (deploy agent 4): main `d2f1731e` to QA and production

Owner order: deploy origin/main to QA, verify, then production (deploy without asking, no customers yet). Rounds 2 and 3: `docs/DEPLOY_LOG_2026-12-04.md`, `docs/DEPLOY_LOG_2026-12-04b.md`.

Commit deployed: `d2f1731e` (origin/main after the Make-another builder finished; the round started on `53a3db7c`, and the two newer commits are docs and test evidence only,
so the code is the same). New since `4fa15f3c`: AI flow slice 8 (voice, music and pace in words; `pace_on`, `narration_off_on`), slice 9 and the element field
(`grounding_all_beats_on`), web polish (44 pt hit areas, plurals), R498 (script-mode delivery record), R499 (clip name lines), R500 (`short_budget_up_on`; the last-caption fade, no knob),
W2.3 / W3.2 Make another (`video_reuse_on`; the web shortcut has no knob).

## 1. Tests before the deploy (worktree `/private/tmp/vmk-deploy4`, `scripts/record_test_run.py --by deploy-agent-4`)

| Label | Result |
|---|---|
| `deploy-stack-synth-checks` (the round 3 list) | 147 passed, 3 skipped (run on `53a3db7c` and again on `d2f1731e`) |
| `deploy-changed-area` (brief reading, creative brief, delivery record, end hold R499/R500, fact check s9, narration pace, reading elements, script mode R498 and s7 and its price, sound picker, understood lines, video reuse, first gate R492, delivery defects R493, first video and its e2e, music flag, prod audio gate, costs, margin report) | 2029 passed (the round 3 Replan failure of `test_first_video_e2e.py` is fixed) |
| `deploy-i18n-catalog` (`tests/test_i18n.py`) | 76 passed, **2 failed**: `create.script_too_long` missing from the golden table and the web plural-forms catalog check. Catalog checks only (no runtime path); the builder reported them as already red on main before W3.2 |

## 2. What runs where now

| Stack | Commit | Updated (UTC) | Change (`cdk diff` read first: code only, nothing replaced or removed) |
|---|---|---|---|
| `videomk-qa` | `d2f1731e` | 05:25 | 39 functions, code only |
| `videomk-qa-vidup` | `d2f1731e` | 05:26 | 2 functions, code only |
| `videomk-qa-lv` | `d2f1731e` | 05:27 | 12 functions, code only |
| `videomk-qa-lvd` | `d2f1731e` | 05:28 | 10 functions, code only |
| `videomk-prod-vidup` | `d2f1731e` | 06:12 | 2 functions, code only |
| `videomk-prod` (step `main2`) | `d2f1731e` | 06:14 | 40 functions, code only; 427 resources (limit 500) |
| `videomk-prod-lv` | `d2f1731e` | 06:16 | 12 functions, code only |
| `videomk-prod-lvd` | `d2f1731e` | 06:27 | 10 functions, code only. The first attempt stalled (CDK client idle on an open connection for 9 minutes, no change set created); it was stopped and the second attempt went through |
| `videomk-prod-share` | unchanged | | `cdk diff`: no differences |
| `app.videomk.com` (`videomk-app-site`, old account) | `d2f1731e` (`frontend/`) | 06:28 | the three bucket deployments only (stack events). Built with the R446 production values. The 16 HTML files served equal the build |

Production with the round 2/3 flags (`scripts/deploy_prod.sh` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`); QA with the per-stack flags of rounds 2 and 3. No other CDK
process or stack update was running at any step.

## 3. Knobs

| Knob | QA before | QA during | QA now | Prod before | Prod now |
|---|---|---|---|---|---|
| `script_mode_on` | false (stored) | true | **true** | off (not stored) | **true** |
| `narration_off_on` | off | true | **true** | off | **true** |
| `pace_on` | off | true | **true** | off | off (the owner listens first) |
| `grounding_all_beats_on` | off | true | **true** | off | **off** (see 4, V1: a deviation from the plan) |
| `short_budget_up_on` | off | true | **false** (R500 check failed) | off | off |
| `video_reuse_on` | off | true for one reuse video | **false** (reuse failed) | off | off |

Snapshots: `deploy_log_2026-12-04c/qa_config_before.json`, `qa_config_after.json`, `prod_config_before.json`, `prod_config_after.json`. Not touched: `presenter_*`, price models,
`sourcing_v2_on`, `SCRIPT_EFFORT`.

**Why `grounding_all_beats_on` stays off in production:** V4 passed and c_ground is far inside the guard, but V1 showed a creator-visible defect of the same knob: the delivery
record says `We could not check 3 facts: "Rosa's Bakery", "any product feature, policy, price, guarantee or result stat", "Mill Street".` The middle one is the internal placeholder
candidate that `engine/v3/small.py` (and `engine/quality.py`) adds for product-claim review (`review_claims`); with the knob on it is kept in `plan.unverified_claims` and named to the
creator. Every product or business video can show it. Fix: never name `kind: "claim"` placeholders (`common/delivery._claim_texts` or where `unverified` is built). Then store it.

## 4. Verification on QA (real calls, one at a time, no retry)

Test account: the round 3 throwaway QA user (unlimited, test credits, excluded from margins; not a first video any more, so no first-video gate ran). Every video: COMPLETE,
frames = duration x 30 (V2 one frame short), delivery entries each with title and line, no duplicates.

| # | Video | What was checked | Result |
|---|---|---|---|
| V1 script mode (R498) | `03bdb028-6cbc-5ebc-8afd-ab9ca26c24f9` | narration vs the 90-word text, delivery record, name lines | **pass**: identical word for word (90/90); ONE script entry "Your text, as written"; no shortened / stated-more-generally lines; `as_asked`; no strap on the first clip (only "Illustrative image" on stock photos). Defect: the placeholder claim above |
| V2 no narration | `ac962ba1-a531-5ef7-8086-e7d1083e3ce8` | speech, captions, music, length | **pass**: understood "No narration", "Upbeat music"; `plan.narration` none, every beat voiceless, no `c_speech`; audio is the upbeat track only (silence only on the closing card); captions on; 30.4 s + card. Wording defects: "Music: music." and "The video is narrated in English." on a voiceless video |
| V3 pace + voice in words | `afc65076-c5ba-5799-b760-61a9e0a7a163` | voice, pace, caption timing | **pass**: understood "A woman's voice, British accent", "Faster narration"; voice Amy (en-GB female); `pace_choice {faster, 1.15}`, every beat `tempo 1.15`; Transcribe: 69/69 words, caption starts vs heard starts mean 0.087 s, max 0.325 s; 30.4 s + card; delivery "Voice: Amy.", "Pace: faster." Seen: at x1.15 the 69-word script is 19.6 s of speech (1.4 s stretch a scene, 3.4 s after the last word); a photo strap "2014-10-18 Suckling His Blankey" (raw source title) |
| V4 own media, fact check | `a997d33c-9629-5d5f-a133-1decc6f6bdab` | facts from material, c_ground, margin line | **pass** (limited): 3 local photos with burned captions via `POST /uploads`, 1 minute (shortened from the doc's 3 minutes to save spend); delivery "From your material, not checked against other sources: "1931"."; `as_asked`. Every specific came from the request, so no FLAG call and no `c_ground` on the row: the FLAG-with-own-material path was not exercised. `margin_report --stage qa`: FACT CHECK line n 1, P90 USD 0.0003 a minute, guard 0.0075 ok. Seen: 7.8 s on the last photo after the last word |
| V5-V7 R500 | `04da4955-...`, `1a16dda8-...`, `aed52054-...` | the procedure of `END_HOLD_AND_PICTURE_LABELS` | **fail** (table below) |
| Reuse, shape | `929c1299-5fd7-5493-a9af-943aa422cc25` | the lead's reuse checks | **fail** (below) |

R500 (`short_budget_up_on` on; V3 could not stand in for the cats prompt: different text and pace):

| Prompt | Words / budget | Speech | Share | Length | After the last word | length_cut | USD |
|---|---|---|---|---|---|---|---|
| Why do cats purr? 30 seconds (en 30 s) | 64 / 66 | 21.13 s | **0.704** | 30.4 s (+1.3 %) | 3.02 s | none | 0.0789 |
| How do bees make honey? A short explainer. (en 45 s) | 97 / 103 | 34.70 s | 0.771 | 45.4 s (+0.9 %) | 2.91 s | none | 0.0959 |
| ¿Por qué el cielo es azul? Explicación corta. (es 30 s) | 67 / 66 | 21.01 s | **0.700** | 30.4 s (+1.3 %) | **3.94 s** | none ("The script was lengthened", adapted) | 0.0808 |

Fail: speech share under 0.75 on two, after-the-last-word over 3.5 s on the Spanish one. The voices spoke faster than the budget assumes (Amy 3.03, Sergio 3.19 words a second
against 2.63 to 2.83). The knob was set back to false. The caption fade (R500 (2), live without a knob) works on all three: `r500_last_word_stills.jpg` (left: 0.3 s before the
last word ends, right: 1 s after; no caption).

Reuse (the lead's addition; `video_reuse_on` on for one video, then off). Offer for V5: shape 1 credit (9:16, 1:1, 4:5), language 1 credit (es, fr, de, it, pt, nl, pl, **fi**:
Finnish is offered, and the API carries no paused or dimmed flag for it). Shape 9:16 video: price shown 1 = charged 1; no planning call (cost_usd 0, no c_script, no c_speech;
c_render 0.0160 only); 720x1280 (the source was 720p); delivery "Made from your video of 4 Dec 2026: same pictures and script, new shape (vertical 9:16)."; S3 CopyObject with
`TaggingDirective=REPLACE` and no tags works under the plan function's rights (the image and audio were copied). **Defect:** both stock-clip scenes are empty (backdrop and
the name strap, no footage; `videoR1_contact_sheet.jpg`): `engine/reuse.move` keeps stock clips referenced at the SOURCE video's prefix, and
`engine/handlers/render_chunk_handler.make_clip_loader` (and the image loader) only loads keys under the NEW video's prefix, so the clip loader returns None. Also the reuse is
26.3 s + card instead of the source's 30.4 s (`target_seconds` 0 in the reuse plan, no stretch). The language reuse was not made (same clip defect). Fix: copy the clips too
(they expire with the source's working files anyway) or let the loaders accept the recorded `reuse_of` prefix; then one QA shape video again.

## 5. Owner listening samples (pace, V3)

* `/private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad/da4/owner_audio/amy_faster_x1.15_speech_only.wav` (V3's four beats, stretched x1.15, voice only, 19.6 s)
* `/private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad/da4/owner_audio/amy_normal_speech_only.wav` (the same voice Amy at normal pace: V1's three beats, 29.0 s)
* with music, as in the videos: `.../owner_audio/amy_faster_V3_full_mix.m4a` and `.../owner_audio/amy_normal_V1_full_mix.m4a`

(Temporary scratchpad; the videos stay on QA under the ids above.)

## 6. Production smoke (read-only, throwaway user, deleted)

capabilities 200: `voice.no_narration` present, `pace` absent, first video eligible. Review of the V2 prompt: ok, "No narration", "Upbeat music". Script quote: `script_mode
creator_text`, 90 words, 0.555 min. Reuse quote: `{"reuse": null, "reason": "off"}`. Web app: 16 HTML files equal the build. Account delete 202, Cognito user removed.

## 7. Spend

| Item | USD |
|---|---|
| V1 | 0.0787 |
| V2 | 0.0708 |
| V3 | 0.0878 |
| Amazon Transcribe of V3 (32.8 s) | 0.0131 |
| V4 | 0.1237 |
| V5, V6, V7 | 0.0789 + 0.0959 + 0.0808 = 0.2556 |
| Reuse (shape) | 0.0160 |
| Reviews on QA and production (reading + safety) | about 0.004 |
| **Round 4 total** | **about 0.650** (cap 1.70); program total about 1.22 of 5.00 |

c_stt and c_vidup were 0 on every video. No Polly or Bedrock call was made directly.

## 8. Rollback

| What | How (from `backend/` of a checkout, `.venv` on PATH, profile `qa`) |
|---|---|
| Production knobs | `plans_admin.py config set script_mode_on false --stage prod` (and `narration_off_on`); or the stored JSON exactly: `aws ssm put-parameter --profile qa --region eu-west-1 --name /videomk/prod/plans/config --type String --overwrite --value file://docs/deploy_log_2026-12-04c/prod_config_before.json` |
| Production server code to round 3 | a worktree at `4fa15f3c` (layers symlinked to `/tmp/vmk-merge/backend/layers`), then `scripts/deploy_prod.sh vidup|main2|lv|lvd deploy` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`; check no CDK process runs first |
| QA server code | the same at `4fa15f3c` with the QA per-stack flags (`qa.sh main/vidup/lv/lvd deploy`) |
| Web app | `AWS_PROFILE=default aws s3 sync /private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad/da4/web_rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"`, then `aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'` (snapshot of 1,027 objects, 16 MB, taken before the publish; temporary: otherwise build `4fa15f3c` with `site.sh app` and the R446 values) |

## 9. Left open

* `grounding_all_beats_on` placeholder claim in the delivery record (section 3); then store it on production.
* R500 (1): the budget assumes 2.63 to 2.83 words a second; the voices measured 3.0 to 3.2. Needs a higher factor or a per-voice rate, then the paid check again.
* Make another: stock clips empty in a reuse render; the reuse length not stretched to the source's. Then one QA shape and one language video.
* `pace_on` on production after the owner has listened (section 5). With Faster, a 30 s video has only about 19.6 s of speech (the budget is not raised for the tempo).
* Delivery wording on a no-narration video ("Music: music.", "narrated in English"); photo straps that are raw source titles ("2014-10-18 Suckling His Blankey").
* `tests/test_i18n.py`: two catalog checks red on main.
* Main moved during the round: W3.3 Make shorts (`154a21e0`..`345d8950`, knob `clip_shorts_on` OFF) is NOT deployed anywhere.
* The test evidence was re-recorded after a ledger conflict on push: the suites ran again against `d2f1731e` in `/private/tmp/vmk-deploy4-tests` (the ledger's sha is the tip the record was made on; the notes name the commit under test). One extra `env-parity-after-doc` record with "no tests ran" is a wrong-folder run of mine, re-run right after (15 passed).
* The QA test account and its videos (rounds 3 and 4) are kept for the lead.
