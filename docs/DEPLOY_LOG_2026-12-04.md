# Deploy log, 4 Dec 2026 (deploy agent 2): main `4ab391e7` to QA and production, AI flow knobs on

Owner order: deploy origin/main to QA, verify on QA, then deploy production (standing rule: deploy without asking, no customers yet). A first deploy agent started this
(QA stacks at 02:22 to 02:25 UTC, the R458 vectors, one verification video) and stopped on a usage limit; this log covers the whole day's run.

## 1. What runs where now

| Stack | Commit | Updated (UTC) | Change |
|---|---|---|---|
| `videomk-qa` | `4ab391e7` | 02:41 | 39 functions, code only (the delivery wording polish `498004ce` on top of the 02:22 deploy of `9f4f9eca`) |
| `videomk-qa-vidup` | `4ab391e7` | 02:42 | 2 functions, code only |
| `videomk-qa-lv` | `4ab391e7` | 02:43 | 12 functions, code only |
| `videomk-qa-lvd` | `4ab391e7` | 02:44 | 10 functions, code only |
| `videomk-prod-vidup` | `4ab391e7` | 02:52 | 2 functions, code only |
| `videomk-prod` (step `main2`) | `4ab391e7` | 02:54 | 40 functions (code; `PLANS_CUTOUT_V2_DEFAULT=0` added to 9; the decks function gets `HTTP_USER_AGENT`, `PLANS_CONFIG_PARAM`, read of `/videomk/prod/plans/config` and timeout 15 to 28 s for the web address), API model (`web_address` field), new API deployment. No resource replaced or removed. 427 resources (limit 500) |
| `videomk-prod-lv` | `4ab391e7` | 02:55 | 12 functions, the lv layer (new version, the same layer QA runs), 6 alarms get the stage's alert action |
| `videomk-prod-lvd` | `4ab391e7` | 03:02 | 10 functions, the layer, 6 alarm actions. The CDK client stalled with the change set AVAILABLE; it was executed by hand (`execute-change-set`), the known hang |
| `videomk-prod-share` | unchanged | | `cdk diff`: no differences |
| `app.videomk.com` (`videomk-app-site`, old account, us-east-1) | `4ab391e7` (`frontend/`) | 03:07 | the three bucket deployments only (`cdk diff`) |

Production was on `b1c0d34c` plus the edge hotfix `5d2187fb` (R490e, 01:39 UTC). That hotfix is on main as `eb9f8368`, so this deploy keeps it. Prod was deployed with exactly the flags
of the previous production deploys (`scripts/deploy_prod.sh` steps with `API_CERT_ARN`, `AUTH_CERT_ARN` and `SMOKE_AUTH=1`, as `/tmp/deploy_prod_commit.sh` does; the
`SMOKE_AUTH=1` admin password flow of the mobile client was already live and stays). No model flag: production is in the QA account and has run Claude 5.5 since R265 (the
old us-west-2 quota blocker does not apply; 10 plan invocations in 3 days, no AccessDenied). QA was deployed with the same flags as `/tmp/deploy_stack.sh qa` and the per-stack
scripts. Every `cdk diff` was read first: nothing stateful replaced.

Main moved during the run (`f7082e64`, `d1048c4f`, and AI flow slice 7 `0e0b610f`, `7088b54f`, knob `script_mode_on` off). They are NOT deployed anywhere. The web app was built
from the same commit as the servers (`4ab391e7`), so its slice 7 question is not live either; consent wording version 2 (R462) is now on both the prod server and the prod web
app (before this deploy the web app had version 1 and the server too).

QA has no web app of its own: `app.videomk.com` talks to production (`backend/scripts/site_app_qa.sh` would repoint the live app to QA, so it was not used). The phone test builds
talk to QA.

## 2. Knobs

Stored with `backend/scripts/plans_admin.py config set <knob> true --stage <stage>`. Not touched: `grounding_all_beats_on`, `script_mode_on`, every `presenter_*` knob,
price models, `sourcing_v2_on`, `SCRIPT_EFFORT`.

| Knob | QA before | QA now | Prod before | Prod now |
|---|---|---|---|---|
| `delivery_record_on` | true (stored by deploy agent 1) | true | off (not stored) | **true** |
| `creative_brief_on` | true (stored by deploy agent 1) | true | off | **true** |
| `creative_brief_model_on` | true (stored by deploy agent 1) | true | off | **true** |
| `degrade_ladder_on` | true (stored by deploy agent 1) | true | off | **true** |
| `web_address_on` | true (default) | true (now stored) | true (default) | true (now stored) |
| `sound_picker_on` | true (default) | true | true (default) | true |
| `scene_i18n_on` | true (default) | true | off | **true** (R447 is in the deployed code; zero cost) |

Production parameter `/videomk/prod/plans/config` went from version 33 to 39; `config show` before and after differ in exactly the five lines above
(`docs/deploy_log_2026-12-04/prod_config_show_before.txt`, `..._after.txt`; the stored JSON before: `prod_config_before.json`). QA's stored JSON after: `qa_config_after.json`.

## 3. Verification on QA (real calls, sequential, no retry)

Test account: a throwaway QA user made by the first deploy agent (unlimited, test credits; excluded from margins).

### Video A (made by deploy agent 1 at 02:27, before the last code deploy): `92998c4b-f931-5ba0-88cf-9e657f14c258`

Prompt: "A 30-second top 5 about how bees make honey. Say the number of each one. No music, no captions, no whiteboard and no charts please."

| Check | Result |
|---|---|
| Review answer `understood[]` | No music, No captions, No whiteboard, "Made as a list of 5" |
| `BRIEF_READING` log | `source=model` at the review (2.5 s, USD 0.000739), `source=memo` at Create |
| `plan.creative_brief.reader` | `model` |
| Music, captions, look | music off, captions off, look `real` (footage); board scenes none |
| Chart scene | none (scenes: clip, gallery, clip, image) |
| `elements.chart` in the delivery record | `asked: "no chart"`, `status: applied`, `reason: element_refused_kept` |
| `structure` | `applied`, `reason: structure_met`, delivered 5 |
| Beat-sheet repair calls in `v3_stages` | none (`s1` only, no `s1r`, `s1b` or `s1x`) |
| `c_brief`, `c_ladder` on the row | 0.000739, 0 |
| `BRIEF_VIOLATION`, `BRIEF_PROBLEMS_FAILED`, `BRIEF_REFUSALS_FAILED` | none in the logs |
| `margin_report.py --stage qa` | prints the `REQUEST READING (c_brief ...)` and `DEGRADE LADDER REPAIR ROUNDS (c_ladder ...)` lines (both "no video carries it yet": they count completed videos only) |
| **Finished video** | **FAILED**: first-video gate `audio_silence` on both attempts, free video refunded (`FirstVideoGateFailed`). Cost USD 0.0936 |

Why it failed (found from the saved mix `audio/mix_r1_final.m4a`, no extra call): with no music the last 2.56 s of the 30.4 s mix are silent (silence from 27.85 s). The video
is about 32.8 s with the 2.4 s closing card. `first_gate._structural_tail` only forgives a tail silence that starts after `duration - (closing card 2.6 + outro 1.4 + tail
0.55 + slack 0.3)` = 27.95 s, so a silence starting at 27.85 s is read as a dropout, by 0.1 s. The tail is longer than the formula expects because the timeline pads a short
script to the asked length at the end; with music the padding is not silent, without music it is. This is a pre-existing gate defect, not caused by this deploy or the knobs:
the same happens today to a first video with Music: Off chosen in the form (R363). The knobs widen it to "no music" written in words. Suggested fix (not made here): measure
the tail from the timeline's last spoken word (`tl` scenes' word times) instead of the fixed formula. Until then a new person's first video that asks for no music may be
refused and refunded.

Also seen: "no charts" is recorded twice, as the `elements.chart` entry (applied) and as an `unmapped` entry `not_available` / `not_possible_yet` (contradictory); "Say the
number of each one" is listed as `unmapped` / `not_possible_yet` although the narration does say "Number five ... number one".

Video A was not made again (two videos at most).

### Video B, brand video: `4ad2119e-de21-5a5f-9143-d67f2b07b9a8`

Brand saved through the API for the same user: colour `#E08A00`, font Playfair, a 512 px PNG logo made locally (orange disc with three dark bars), closing card on, line
"Bee Co: honey from our hills". Prompt: "A 30-second video introducing Bee Co, a small family shop that sells local honey: where the honey comes from and why people love it."
16:9, 720p.

| Check | Result |
|---|---|
| Status, cost | COMPLETE in about 4 minutes, USD 0.1537 (cost_usd 0.1386, c_render 0.0151, c_brief 0.0006, c_ladder 0) |
| First-video gate | pass on the first attempt, 8 of 8 checks (length 32.8 s for 30 s asked) |
| File | 1280x720, 30 fps, AAC, 32.80 s = 30.4 s + 2.4 s closing card |
| Closing card | appended, 2.4 s: the logo in its own colours, "Bee Co: honey from our hills" in Playfair in the (darkened) brand colour, "Made with VideoMK", fades in and out (`videoB_closing_card.jpg`) |
| Contrast note | delivery entry `brand` `adapted`, `brand_contrast`: "Your brand colour was adjusted a little so titles stay easy to read on this background." |
| `GET` of the finished video | has `delivery` (6 entries, with `title` and `line`) and `delivery_state: adapted` |
| Logs | `BRIEF_READING source=model` (review) / `memo` (Create); no `BRIEF_VIOLATION` etc.; `PLAN_NOTE_CODES ['facts_rewritten', 'other']` |

What the video looks like (`videoB_contact_sheet.jpg`): it came out as a whiteboard sketch (the first-video policy picks the sketch look for a first video), two boards:
"Where does honey begin?" (jar, bee, nectar, flower, hive, comb, HONEY) and "Bee Co" in the brand orange (family, shop, local honey, jar, flavour, local), captions on, the
VideoMK corner mark (QA forces the watermark). Drawing is clean, no overlaps seen, one board change leaves about half a second of nearly empty board around 14 s (the wipe).

Defects seen on B: the delivery record has an entry `field: other, reason: other, code: other, n: 3` with no `line` and no `title` (three untyped planner warnings; it shows
in the API and makes `delivery_state` "adapted" without saying why); the look entry says `asked: whiteboard, source: form` although the request did not ask for it (the
first-video policy chose it); the language line reads "Language: en." (the title says "Language: English").

### Without a video

| Check | QA | Prod |
|---|---|---|
| capabilities `voice.by_language` | en, es, fr, de, it, pt, nl, pl (no `fi`, though nine narration languages are offered) | same |
| capabilities `music.moods` | auto, calm, warm, upbeat, inspiring, dramatic, modern; 40 tracks | same |
| capabilities `web_address` | max 2 MB, min 80 words, 300,000 characters, 40 a day, html and text | same |
| Web address `https://en.wikipedia.org/wiki/Honey` | 200, ready document, 31 pages, 13,742 words, 3 credits | same (2.6 s) |
| `http://169.254.169.254/...`, `https://169.254.169.254/...`, `https://10.0.0.5/`, `https://[::1]/`, `http://192.168.1.1/` | 400 `web_bad_address` | 400 (checked 169.254 and 10.0.0.5) |
| `https://localtest.me/` (public name that resolves to 127.0.0.1) | 400 `web_not_public` | 400 `web_not_public` |
| Review of prompt A on production (small model reading, no video) | | 200, the same four understood lines, `BRIEF_READING source=model` (USD 0.000738) |

Seen: the Wikipedia page's `source.title` is "Wikipedia" instead of the article name "Honey".

The production checks used a throwaway user made with the admin API (no credits given), deleted afterwards (account delete 202 and the Cognito user removed).

Live web app after the publish: `/signin` last-modified Fri 04 Dec 2026 03:07:23 GMT; the 16 HTML files served equal the build (sha1); every `_astro` file checked equal.

## 4. Verdict

QA: what the knobs do is verified (the brief reading, the refusals, the chart refusal, the list structure, the delivery record and state, the brand closing card and contrast note,
the web address and its address guard). One finished video failed on a pre-existing first-video gate defect that the knobs make easier to reach (section 3). Judged not to be
a deploy regression, so production was deployed and the same knobs were stored there. The lead should get the gate fixed soon, or switch `creative_brief_on` off on
production if "no music" first videos start being refunded (`plans_admin.py config set creative_brief_on false --stage prod`; `creative_brief_model_on` and
`degrade_ladder_on` then do nothing).

## 5. Spend

| Item | USD |
|---|---|
| Deploy agent 1: 12 tall-backdrop vectors (R458) | 0.0037 |
| Deploy agent 1: video A on QA (failed, refunded, two render attempts) | 0.0936 |
| Deploy agent 2: video B on QA | 0.1537 |
| Deploy agent 2: production review call (reading 0.000738 + the safety check, under 0.001) | about 0.0015 |
| **This deploy in total** | **about 0.2525** (deploy agent 2: about 0.155 of its 1.50 cap) |

c_stt and c_vidup were 0 on both videos. No Polly or Bedrock call was made directly.

## 6. Rollback

| What | Command (from `backend/` of a checkout, `.venv` on PATH, profile `qa`) |
|---|---|
| The production knobs only (no deploy, within about a minute) | `echo prod \| python scripts/plans_admin.py config set creative_brief_on false --stage prod` (and the same for `creative_brief_model_on`, `degrade_ladder_on`, `delivery_record_on`, `scene_i18n_on`) |
| The production stored knobs exactly as before | `aws ssm put-parameter --profile qa --region eu-west-1 --name /videomk/prod/plans/config --type String --overwrite --value file://docs/deploy_log_2026-12-04/prod_config_before.json` |
| The production server code | `/tmp/deploy_prod_commit.sh 5d2187fb` (the previous live code: `b1c0d34c` plus the edge fix), then `scripts/deploy_prod.sh lv deploy` and `lvd deploy` from that checkout if the long-video stacks must go back too. Check `pgrep -fl 'cdk\|deploy_'` first |
| The web app | `AWS_PROFILE=default aws s3 sync /private/tmp/claude-501/-Users-chleiva-code-videomk/bdbc1a88-076a-541a-8570-48d006bf39db/scratchpad/da2/web_rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"`, then `AWS_PROFILE=default aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'` (snapshot of 933 objects, 14 MB, taken before the publish; the folder is temporary: after it is gone, build `b1c0d34c` with `site.sh app` and `prodenv` values of R446). Note: the old web app has consent wording version 1 while the server now has 2 |
| QA | knobs off with the same `config set ... false --stage qa`; code back with the first agent's worktree pattern at `9f4f9eca` |

## 7. Left open

* The first-video gate defect of section 3 (needs a code fix and a test; then one QA first video with "no music").
* The delivery record defects: the untyped `other` entry with no line, "no charts" listed twice, "Say the number" listed as not possible, the first-video look shown as asked in the form, "Language: en.".
* `voice.by_language` has no Finnish entry although Finnish narration is offered.
* AI flow slice 7 (script mode) and the two red-test commits on main are not deployed anywhere.
* Mobile apps: no new builds were made; the phone apps do not show the understood lines or the delivery section yet (docs/UNDERSTOOD_LINES.md, change notes).
* The QA test account and its two videos are kept for the lead to look at; delete with the account delete API when done.
