# Deploy log, 4 Dec 2026, round 3 (deploy agent 3): main `4fa15f3c` to QA and production; script mode verified on QA, left OFF

Owner order: deploy origin/main to QA, verify, then production (deploy without asking, no customers yet). Round 2 is `docs/DEPLOY_LOG_2026-12-04.md`.

Commit deployed: `4fa15f3c` (origin/main at the start; the slice 8 builder had not pushed anything). New since `4ab391e7`: AI flow slice 7 script mode
(`0e0b610f`..`1dd8050f`, knob `script_mode_on` OFF), the main-health render change in `engine/media.py` `mux_final` (`a159f631`: an explicit `-t` instead of `-shortest`), the
first-video gate fix R492 (`74b4e070`), the delivery record fixes R493 (`4f991d2b`, `87b30b3a`), and test evidence and tracker commits.

## 1. Tests before the deploy (worktree `/private/tmp/vmk-da3`, `scripts/record_test_run.py --by deploy-agent-3`)

| Label | Result |
|---|---|
| `deploy-stack-synth-checks` (stage names R265, env parity R456, plans CDK, HD render, lightboard, dubbing, fix word, script effort, video upload, lv, lvd stacks, prompt limits, deletion wiring) | 147 passed, 3 skipped |
| `deploy-changed-area` (first gate R492, delivery defects R493, delivery record, understood lines, script mode s7 and its price, creative brief, brief reading, 4K, long render finalize) | 1627 passed |
| `deploy-first-video-gate` (first video, first video e2e, music flag, prod audio gate, media repair) | 309 passed, **1 failed**: `test_first_video_e2e.py::test_a_video_that_fails_after_render_is_held_back_planned_again_and_then_refused_with_the_credit_back` (`KeyError: 'prompt'`: the test expects the prompt in the Replan input, which R353 removed on 1 Dec). It fails the same way on the live commit `4ab391e7` (checked in a temporary worktree), so it is old and not caused by this deploy; a first-video-test fixer is on it |
| `env-parity-after-doc` | 15 passed |

## 2. What runs where now

| Stack | Commit | Updated (UTC) | Change (`cdk diff` read first: code only, nothing replaced or removed) |
|---|---|---|---|
| `videomk-qa` | `4fa15f3c` | 03:45 | 39 functions, code only |
| `videomk-qa-vidup` | `4fa15f3c` | 03:46 | 2 functions, code only |
| `videomk-qa-lv` | `4fa15f3c` | 03:47 | 12 functions, code only |
| `videomk-qa-lvd` | `4fa15f3c` | 03:48 | 10 functions, code only |
| `videomk-prod-vidup` | `4fa15f3c` | 04:18 | 2 functions, code only |
| `videomk-prod` (step `main2`) | `4fa15f3c` | 04:19 | 40 functions, code only; 427 resources (limit 500) |
| `videomk-prod-lv` | `4fa15f3c` | 04:21 | 12 functions, code only |
| `videomk-prod-lvd` | `4fa15f3c` | 04:21 | 10 functions, code only (the first diff attempt failed with "Signature expired" after a stall; the second was clean) |
| `videomk-prod-share` | unchanged | | `cdk diff`: no differences |
| `app.videomk.com` (`videomk-app-site`, old account) | `4fa15f3c` (`frontend/`) | 04:24 | the three bucket deployments only. Built with the R446 production values (`prodenv.sh`). The 16 HTML files served equal the build; the slice 7 files (`Composer`, `create`, `i18n`) equal |

Production was deployed with the flags of round 2 (`scripts/deploy_prod.sh` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`). QA with the per-stack flags of round 2.
No other CDK process or stack update was running at any step. The web app with slice 7 is safe while the knob is off: the server sends no script-mode line or question,
so the app behaves as before.

## 3. Knobs

| Knob | QA before | QA now | Prod before | Prod now |
|---|---|---|---|---|
| `script_mode_on` | off (not stored) | **off (stored `false`)**; it was on from 03:49 to 04:25 for the verification | off (not stored) | off (not stored) |
| everything else | as round 2 | unchanged | as round 2 | unchanged (`/videomk/prod/plans/config` byte for byte the same) |

Not touched: `grounding_all_beats_on`, `narration_off_on`, `pace_on`, `presenter_*`, price models, `sourcing_v2_on`, `SCRIPT_EFFORT`.

**Why script mode stays off in production (a deviation from the plan, which was to store it on):** the script itself worked (see video D), but the delivery record of
the script-mode video carries two false entries: `length_s adapted / length_cut` "The script was shortened to fit the length you asked for." and `facts adapted /
facts_rewritten` "Some specific claims could not be confirmed and are stated more generally.", which makes `delivery_state` `adapted`. Nothing was cut or rewritten.
Cause (from the plan log `plan warnings`): the beat-sheet length check still runs on a fixed text ("the narration totals 90 words in 3 beats but a 33-second video needs
about 65 ... Cut about 25 words") and the flag-only fact check leaves the line "grounding: 0 beat(s) had the unverified sentence dropped by code, 2 unverified specific(s) stay in
the narration". `common/delivery.py` maps untyped warnings by text pattern (`^length: .*cut ` to `length_cut`, `^grounding: ` to `facts_rewritten`), so they become entries.
These lines would show on every script-mode video. Fix needed: no length warning for a fixed text (or skip the pattern mapping when `plan.script_mode` is set), and the
flag-only grounding line must not map to `facts_rewritten` (`facts.unverified` already says it). Then one QA script video, then
`plans_admin.py config set script_mode_on true --stage qa` and `--stage prod`.

## 4. Verification on QA (real calls, sequential, no retry)

Test account: a new throwaway QA user (`deploy-agent-...@example.org`, unlimited, test credits, excluded from margins), so the first video could be tested. Kept for the lead
to look at (delete: `POST /users/{sub}/account/delete`; the credentials are in the deploy agent's scratchpad, mode 600, never printed).

### Video C, first video, no music (R492 gate and the `mux_final` change): `64d0105b-d16b-5481-aeb5-6a8cd00ccad2`

Prompt: "A 30-second video about how bees make honey. No music, no captions please."

| Check | Result |
|---|---|
| Review `understood` | "No music", "No captions" (source words) |
| Create | `first_video: true`, look whiteboard (`enforced`) |
| **First-video gate** | **pass on the first attempt**, 7 of 7 checks (`first_video_gate` `{"action":"pass","attempt":1,"stage":"video","mode":"enforce"}`). Round 2's video A failed here (`audio_silence`) |
| Status, cost | COMPLETE in 205 s, USD 0.1130 (cost_usd 0.1002, c_render 0.0128, c_brief 0.0007) |
| File (ffprobe) | 1280x720, 30 fps, video 32.800 s, **984 frames = 32.8 x 30**, audio 32.786 s (within one AAC frame); the last frame is the closing card fading out, not dropped |
| Audio | silence from 27.26 s (end of speech) to the end: the no-music tail the gate now measures from the last spoken word |
| Delivery record | 4 entries, each with title and line, no duplicates, no `other`: "No music" ("Music: none."), "No captions" ("Captions: off."), "Language: English" ("The video is narrated in English."), "Look" ("We chose the whiteboard look for your first video.", source `product`); `delivery_state` `as_asked` |
| Picture (`videoC_contact_sheet.jpg`) | two whiteboard boards: "Is honey bee vomit?" (flower, nectar, bee, hive, enzymes) and "From nectar to honey" (wax cells, dry, wax caps, honey jar, feeds the colony), a zoom-out of both, then the closing card; no captions; clean drawing |

### Script mode (knob on): review only, and video D

**The same 90-word text without any declaration** (review, no video): `understood` holds exactly one line, kind `ask`, "Use your text as written?" with the answers
As written / Make a video about it; `credits.script_mode` `{mode: ask, source: inferred}`; nothing was started (`review_script_no_declaration.json`).

**Declared** ("Use my text as written: " + the text), review with the credits block: one line `script.as_written` "Your text, as written (33 s)", no question;
`credits` 2 for 0.555 min (`script_mode` `{mode: creator_text, source: words, words: 90, seconds: 33, minutes: 0.555}`): the price of the text's own length.

Video D `cf3bc217-ee7e-5713-875e-380464f9ff54` (the text, a bakery promo written for this test, 90 words, 6 sentences):

| Check | Result |
|---|---|
| Quote | 2 credits, `minutes` 0.555, `script_mode.mode` `creator_text` |
| Status, cost | COMPLETE in 284 s, USD 0.0715 (cost_usd 0.0485, c_render 0.0230, c_brief 0.0002) |
| `plan.script_mode` | `{mode: creator_text, from: prompt, source: words, words: 90, beats: 3, restored_beats: 0, verified: true}` |
| Narration in the plan | **identical to the text word for word** (3 beats joined, compared by words) |
| Speech (AWS Transcribe of the finished file) | 90 of 90 words in order; the only differences are numbers written as digits ("5", "3", "7", "6") and "Rosa's" heard as "Rose's" (recognition, the audio says the name) |
| Length | 35.5 s file (1065 frames = 35.5 x 30, audio 35.494 s): the measured narration plus the closing card; nothing lengthened or cut |
| Row | `script_mode: creator_text` |
| Delivery | "Your text, as written" / "Your text was used as written: every word, in your order." (applied), "Language: English", `facts.unverified` (not_checked, 2): correct. **Defect:** also `length_s` "The script was shortened..." and `facts` "stated more generally" (section 3); `delivery_state` `adapted` |
| Picture (`videoD_contact_sheet.jpg`) | real footage: dough shaped by hand, a sourdough loaf, cinnamon rolls, croissant and coffee, a cafe table with "Mill Street" title; captions follow the words. Seen: the first clip carries a label "bakery worker shaping dough" (the clip's description shown as a tag); "Mill Street" holds for the last 7 s |

Seen: the review WITHOUT a credits block gives no script line (the line comes from the decision the credits were priced with, by design); the web app always sends it.

### Video E, regression: `877499c6-f092-5356-b022-48dff4aa6b75`

Prompt: "Why do cats purr? 30 seconds", default settings (second video of the account, so no first-video gate runs).

| Check | Result |
|---|---|
| Status, cost | COMPLETE in 264 s, USD 0.0674 (cost_usd 0.0497, c_render 0.0178, c_brief 0.0006) |
| Delivery | one entry "Language: English"; `delivery_state` `as_asked` ("Made as you asked") |
| File | 32.800 s, 984 frames = 32.8 x 30, audio 32.786 s; music under the voice to 30.34 s, then the card |
| Picture (`videoE_contact_sheet.jpg`) | real look: a sleeping cat, a "25 Hz / Fundamental frequency of a cat's purr" stat card, chapter titles "The puzzle of the purr", "What the purr means", captions. Seen: the last line "Same sound, different messages." stays on one picture for about 8 s (the end padding round 2 described) |

## 5. Production smoke (read-only, throwaway user, deleted)

| Check | Result |
|---|---|
| capabilities | 200; `first_video.eligible` true; `voice.no_picker` `{fi: single_voice}` (R493 live); `web_address` as before |
| Review "A 30-second video about how bees make honey. No music, no captions please." | 200 `ok`, "No music", "No captions". With a credits block the answer is `needs_credits` (the user had no credits) and carries no lines, by design |
| Review of the 90-word text (knob off) | no `script_mode` in the credits, no question: production unchanged |
| Web address `https://en.wikipedia.org/wiki/Honey` | 200 in 2.2 s, ready, **title "Honey"** (R493: was "Wikipedia"), 3 credits |
| `http://169.254.169.254/latest/meta-data/` | 400 `web_bad_address` |
| Cleanup | account delete 202; the Cognito user removed |

## 6. Spend

| Item | USD |
|---|---|
| Video C | 0.1130 |
| Video D | 0.0715 |
| Video E | 0.0674 |
| AWS Transcribe of video D (35.5 s at 0.024 a minute) | 0.0142 |
| Two script reviews on QA, three reviews on production (reading plus safety check) | about 0.004 |
| **Round 3 total** | **about 0.27** (cap 1.20); program total about 0.57 of 5.00 |

c_stt and c_vidup were 0 on all three videos. No Polly or Bedrock call was made directly.

## 7. Rollback

| What | Command (from `backend/` of a checkout, `.venv` on PATH, profile `qa`) |
|---|---|
| Production server code to round 2 | a worktree at `4ab391e7` (layers symlink as in `/tmp/deploy_prod_commit.sh`), then `scripts/deploy_prod.sh vidup deploy`, `main2 deploy`, `lv deploy`, `lvd deploy` with `API_CERT_ARN`, `AUTH_CERT_ARN`, `SMOKE_AUTH=1`. Check `pgrep -fl aws-cdk` first |
| QA server code | the same at `4ab391e7` with the round 2 per-stack QA flags (`qa.sh main/vidup/lv/lvd deploy`) |
| Web app | `AWS_PROFILE=default aws s3 sync <scratchpad>/da3/web_rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"` then `aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'` (snapshot of 981 objects, 15 MB, taken before the publish; temporary folder: otherwise build `4ab391e7` with `site.sh app` and the R446 values) |
| Knobs | nothing to roll back (production unchanged; QA `script_mode_on` false) |

## 8. Left open

* Script mode delivery record defect (section 3, tracker R498); then `script_mode_on` on QA and production.
* `test_first_video_e2e.py` Replan test red since R353 (old; being fixed by another agent).
* Seen, not defects of this deploy: the clip description shown as a tag in D's first scene; end padding that holds the last line about 8 s (E) and a title 7 s (D).
* The QA test account and its three videos are kept for the lead.
