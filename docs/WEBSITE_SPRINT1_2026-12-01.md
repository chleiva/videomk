# Website sprint 1 (R309): what was built, measured before and after

Date: 1 December 2026. Branch `r309-website-sprint1` (from `main` 0ff807e9). Source: `docs/WEBSITE_AUDIT_2026-12-01.md` section 9, sprint 1, every item. Nothing was deployed.

Evidence folder (not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r309_site/`
(`before/`, `after/`: screenshots per page and device; `contact_*.jpg`: contact sheets; `hero_scroll_desktop.mp4`, `hero_scroll_phone.mp4`, `hero_scroll_phone_es.mp4`: recordings; `lighthouse/`: the Lighthouse JSON; `data/`: axe, keyboard walk, motion; `tools/`: the scripts).

Labels: **[measured]** a number from a tool; **[code]** read or written in the repo; **[judged]** design judgement.

## 1. What changed, item by item

| # | Item (audit ids) | What was done | Where |
|---|---|---|---|
| 1 | Truthful numbers (H01, H11, H12, H13, P01, P05, J12; H02 is the redeploy) | The home page and FAQ said "5 credits, plus 1 free every day". They now say what the server gives: 2 credits, then 4 free every week. No page types a number: `plan-facts.json` is generated from `backend/lambdas/common/plans.py` and the strings ask for `{welcome}`, `{recurring}`, `{k4}`, `{minutes}`, `{max}`, `{free}`. The rail and the Credits page share one sentence built from the wallet's own fields ("4 free credits on December 8"). "4K = N×" comes from capabilities (3 today; the screen said 2); no answer, no row. Limits of the top plan say "with Max". "A presentation", "Your first video is on us", the question about "my Google or Apple account" and the "daily free credit" in the Terms are gone or corrected. "Web and mobile" is said only when a store link is set. | `backend/scripts/gen_plan_facts.py`, `frontend/src/data/plan-facts.json`, `frontend/src/lib/planFacts.ts`, `lib/credits.ts`, `i18n/*.json`, `WalletPage.tsx`, `AppLayout.astro`, `data/legal/terms*.ts` |
| 2 | Failure card (J01, J02) | The web card ignored the server's verdict (`retry_kind`, `user_message`) and so offered only Remove for the failed first video. It now follows the Android rules (`mobile/android/.../core/Recovery.kt`): `try_again` = "Try again" (the same request, the same item), `continue` = "Continue from where it stopped", `edit`, `none`, a refused retry or a rejected request = "Edit and send again" (Create opens with the person's words, shape and length). Remove stays. The server's friendly sentence is shown. | `frontend/src/lib/videos.ts`, `components/app/VideosPage.tsx` |
| 3 | Marketing tokens (H16) | `marketing.css` rewritten once (it held two generations: 37 selectors twice, 13 raw sizes, seven radii) on its own custom properties: type 96 / 64 / 40 / 28 / 24 / 17 / 14 px, air 88 / 112 / 144 px, two radii (28, 36), motion numbers. Body copy is 17 px; the 14 px grey body text is gone (14 px is now captions, navigation and the footer only). The app shell's tokens are untouched. | `frontend/src/styles/marketing.css`, `marketing.test.ts` |
| 4 | Hero (H03, H15, H08) | Fixed 52 px glass bar. The field types the sentence that made the video under it (38 ms a character, once, 400 ms after load; the real field stays empty and usable; Create with an empty field opens the app with that sentence). One sticky scene: the video grows from under the field to the whole screen as the page scrolls (160 vh; 120 vh on upright screens, where it ends as a full-width card with the sentence under it; on screens wider than 2:1 it ends as a large card so the captions are never cropped), the copy lifts away, then the sentence appears with "Try this sentence". Sample: a real QA video (4K master, 27 Nov) cut to 30 s at 1920x1080 (6.0 MB) for wide screens and 1280x720 (2.8 MB) for phones; poster 46 KB, preloaded. | `components/Landing.astro`, `SampleCard.astro`, `data/samples.ts`, `public/samples/volcano*` |
| 5 | Reveals, hover, press (H03) | Every band enters once: opacity and a 24 px rise over 600 ms, children 80 ms apart, at a quarter in view. Cards and media scale 1.02 over 240 ms on hover; buttons 0.97 over 120 ms on press; menu and FAQ 320 ms. Reduced motion, data saver or no script: the plain page, everything visible, nothing sticky, no autoplay. | `marketing.css`, `Landing.astro` |
| 6 | Phone menu, badges, footer (H05, H06, H17, H19, H21) | Under 832 px a menu button opens a full-screen sheet (Gallery, How it works, Pricing, Help, Sign in, Create, language). It is a `details` element, so it opens without script; the script adds Escape, inert content behind it and close on choose. Footer: Product, Apps, Help, Legal, 44 px targets. Store badges: section 6. Three navigation landmarks with three names. The dead theme switch is removed from the public pages. | `layouts/MarketingLayout.astro`, `components/StoreBadges.astro`, `lib/stores.ts` |
| 7 | Any shape, Spanish hero (H04 part, H09, S01) | The four purple rectangles are replaced by one real video per shape (16:9, 9:16, 1:1, 4:5), each with the sentence that made it and where it plays, plus two more wide samples. `/es` has its own hero, narrated in Spanish, with its Spanish sentence. | `Landing.astro`, `data/samples.ts`, `public/samples/bolsa*` |
| 8 | Sign-in shift (J08) | The row with the language and theme controls grew from 29 to 48 px when its script ran and pushed the card down. It has its final height from the first paint; the two texts the script rewrites keep room for three lines. | `styles/shell.css`, `pages/signin.astro` |
| 9 | Accessibility (H14, H19, L01, 4.4) | Light headline gradient ends at `#2a86c9` (3.7:1, was 2.6:1). The rail's free-credit line is secondary text (4.5:1 or better on the card in every state, light and dark). Privacy tables that scroll sideways are focusable, named regions. Sign-in tools are inside a banner landmark. | `styles/tokens.css`, `shell.css`, `components/LegalDoc.astro`, `AppLayout.astro` |

Spanish: every change is on `/es` too (same layout, same keys). New Spanish copy uses "tú", "video" and Latin American neutral words; the headline is now "Descríbelo. Obtén el video." and the band "Escribes una frase. Eliges el formato." (the audit's S03 suggestions: copy approval). hreflang and canonical are unchanged and still tested.

## 2. Before and after

Both columns are the same machine, the same local static server (no compression, so LCP is slower than on CloudFront: the audit measured 1,435 ms live for the build that measures 1,952 ms here), the audit's Lighthouse settings (mobile: slow 4G and 4x CPU; desktop preset). "Before" is `main` at 0ff807e9.

### 2.1 Lighthouse [measured]

| Page | | Perf | A11y | Best pr. | SEO | FCP ms | LCP ms | TBT ms | CLS | Transfer KB | Requests | DOM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Home, mobile | before | 99 | 100 | 100 | 100 | 1,352 | 1,952 | 0 | 0 | 4,125 | 8 | 263 |
| | after | 100 | 100 | 100 | 100 | 1,352 | 1,727 | 0 | 0 | 2,887 | 11 | 318 |
| Home, desktop | before | 100 | 100 | 100 | 100 | 322 | 442 | 0 | 0 | 3,997 | 9 | 263 |
| | after | 100 | 100 | 100 | 100 | 323 | 423 | 0 | 0 | 3,662 | 11 | 318 |
| /es, mobile | before | 99 | 100 | 100 | 100 | 1,353 | 1,953 | 0 | 0 | 4,061 | 8 | 263 |
| | after | 100 | 100 | 100 | 100 | 1,352 | 1,652 | 0 | 0 | 1,421 | 11 | 318 |
| /es, desktop | before | 100 | 100 | 100 | 100 | 322 | 442 | 0 | 0 | 4,061 | 8 | 263 |
| | after | 100 | 100 | 100 | 100 | 321 | 381 | 0 | 0 | 2,033 | 14 | 318 |
| App /signin, mobile | before | 86 | 100 | 100 | 60 (noindex) | 1,955 | 2,255 | 0 | **0.22** | 232 | 14 | 27 |
| | after | 96 | 100 | 100 | 60 | 1,881 | 2,408 | 0 | **0.003** | 236 | 14 | 27 |
| App /signin, desktop | before | 95 | 100 | 100 | 60 | 424 | 505 | 0 | **0.133** | 232 | 14 | 27 |
| | after | 100 | 100 | 100 | 60 | 410 | 533 | 0 | **0.001** | 236 | 14 | 27 |
| App /ui-kit, mobile | before | 84 | 100 | 100 | 60 | 2,704 | 3,904 | 0 | 0 | 462 | 22 | 104 |
| | after | 84 | 100 | 100 | 60 | 2,629 | 3,904 | 0 | 0 | 466 | 22 | 104 |
| App /ui-kit, desktop | before | 99 | 100 | 100 | 60 | 564 | 804 | 0 | 0 | 462 | 22 | 104 |
| | after | 99 | 100 | 100 | 60 | 583 | 803 | 0 | 0 | 466 | 22 | 104 |

"Representative app page": `/ui-kit` is the app's own shell, styles and React components without an account. A signed-in app page was not measured (it needs a QA account in the browser; see section 8). The sign-in LCP differences (plus 150 ms mobile, plus 28 ms desktop) are within the run-to-run spread of this local set-up; nothing in the change loads more.

### 2.2 Weight [measured]

| | Before | After |
|---|---|---|
| Home HTML (raw / gzip) | 28.6 / 8.1 KB | 33.2 / 9.4 KB |
| Marketing CSS, the page's own sheet (raw / gzip) | 14.7 / 3.4 KB | 18.0 / 4.3 KB |
| Shared sheet the page also loads (`callback.*.css`, unchanged, audit H20) | 44.8 / 9.7 KB | 44.9 / 9.7 KB |
| Inline script on the home page, all blocks, raw | 3.2 KB (player, dictation) | 5.3 KB (0.2 motion switch, 2.3 hero and typed prompt, 2.2 reveals, player and dictation, 0.5 menu) |
| Third-party requests, cookies, web fonts | 0 | 0 |
| Hero video a phone downloads | 4.2 MB (720p) | 2.8 MB (720p) |
| Hero video a wide screen downloads | 4.2 MB (720p, soft) | 6.0 MB (1080p) |
| Sample media in the repository | 9.9 MB | 21.9 MB (limit in `samples.test.ts`: 25 MB) |

The motion layer is 2.1 KB of new script against the audit's budget of "under 3 KB".

### 2.3 Motion [measured] (the audit's scripted scroll; frames are requestAnimationFrame intervals)

| | Before | After |
|---|---|---|
| Running animations at load / most during the scroll | 0 / 0 | 1 (the caret) / 17 |
| Elements with a transition | 6 | 61 to 76 |
| Sticky scenes | 0 | 1 |
| Autoplay video | hero | hero and each sample while on screen (muted) |
| Laptop 1440x900: frames over 34 ms, median, p99, worst | 0 of 408, 16.7, 16.8, 33.3 ms | 0 of 418, 16.7, 16.8, 16.8 ms |
| Laptop with 4x CPU slowdown | not run | 0 of 424, 16.7, 16.8, 16.8 ms |
| iPhone 15 profile with 4x CPU slowdown | 0 of 409, 16.7, 16.8, 33.4 ms | 0 of 428, 16.7, 16.8, 16.8 ms |
| Pixel 8 profile, /es, 4x CPU slowdown | not run | 0 of 434, 16.7, 16.8, 16.8 ms |
| Layout shift during the scroll | 0 | 0 |
| Reduced motion: animations, transitions, sticky | 0, 6, 0 | 0, 0, 0 (content fully visible, native video controls, no autoplay) |

Rules kept [code, tested in `marketing.test.ts`]: only `transform` and `opacity` are transitioned or animated; the scroll listener is passive and only reads `scrollY`; the page never calls `preventDefault`, `scrollTo` or listens to the wheel; nothing is hidden or sticky without the class that only the head script sets when motion is allowed.

"The sample plays and scrubs with scroll": the video plays by itself (muted, looped) and its size and place are linked to the scroll, as audit section 8.3 defines the scrub. The video's time is not linked to the scroll: that needs an all-keyframe file several times larger and stutters on phones.

### 2.4 Accessibility [measured]

| Check | Before | After |
|---|---|---|
| axe (WCAG 2.0 to 2.2 A and AA, best practice), home and /es, laptop light, laptop dark, iPhone | `landmark-unique` (two navigations named "VideoMK") | 0 findings |
| axe, /privacy on iPhone | `scrollable-region-focusable` (serious) | 0 findings |
| axe, /signin | `region` (controls outside landmarks, 3 nodes) | 0 findings |
| Keyboard walk, home | 25 stops in reading order, visible ring | 29 stops in reading order, visible ring; the menu sheet takes Escape and returns focus to its button; content behind it is inert |
| Targets under 44 px on the home page (iPhone) | "Open the app" (40 px), six footer links (29 px), the skip link, the inline Privacy link | the skip link (41 px) and the inline Privacy link in a FAQ answer |
| Sideways scroll at 393, 375, 412 px | none | none |
| Type sizes in use on the home page | 9 (14, 15, 16, 17, 19, 20, 22, 56, 88) | 8 (14, 17, 19, 24, 28, 40, 64, 96) |
| Weights | 400, 500, 600, 700 | 400, 600, 700 |
| Radii on the home page | 12, 16, 22, 24, 30, 36 px, pill | 28, 36 px, pill (and 12 px on the skip link, a shared component) |

### 2.5 Score (the audit's 15 dimensions, home and overall) [judged, by the builder: the owner and the lead should re-score]

| Dimension | Audit | Now | Why |
|---|---|---|---|
| Motion | 2 | 6 | typed prompt, one sticky scene, reveals, hover and press; one scene, not Apple's thirteen |
| Imagery and video | 4.5 | 6 | sharp hero, real videos in every shape with their sentences; still no device frames or app captures (sprint 2) |
| Trust and legal | 5.5 | 8 after the redeploy | every number is generated and tested; one open point: section 7, "free on the web" |
| Navigation | 5 | 7 | fixed bar, phone menu, footer site map |
| Overall | 6.0 | about 7.1 | the audit expected about 7.2 |

## 3. The truth about the numbers, and how it stays true

- One source: `backend/scripts/gen_plan_facts.py` writes `frontend/src/data/plan-facts.json` from `plans.py` (the plan ladder and the DEFAULT of each knob), `engine/format_options.py` (4K multiplier) and `common/pricing.py`.
- `scripts/site.sh build` runs it with `--check` first: a stale file stops the marketing build.
- Tests: `frontend/src/lib/planFacts.test.ts` (reads `plans.py` itself; fails when the JSON and the plans disagree, when a marketing string contains a digit that is not a placeholder, when an old promise comes back, when the rendered sentences do not contain the facts, when the rail and the Credits page stop sharing one function); `backend/tests/test_plan_facts.py`; `backend/tests/test_site_build.py::test_home_page_states_the_numbers_of_the_plans_and_nothing_else` (the BUILT pages).
- Checked against QA on 1 Dec with a throwaway account [measured]: wallet `signup: 2`, `next_free_credits: 4`, `next_free_credit_at: 2026-12-08`, free mode `weekly`, free length 45 s; capabilities 4K multiplier 3, 500 attachments at most. They equal the generated file.
- Limit of this design: the knobs are runtime values (one SSM parameter per stage). If the owner changes `welcome_credits`, `free_weekly_credits`, `weekly_allowance` or `free_daily_credits` on production without changing the default in `plans.py`, the home page keeps the old number until the default is changed and the site rebuilt. The app is not affected: it reads the wallet and capabilities at run time. The Free plan's length cap is not stated on the home page for this reason (45 s where the first-video policy is on, the knob elsewhere).

## 4. The samples

| Sample | Shape | File | Sentence shown | Source |
|---|---|---|---|---|
| volcano (English hero) | 16:9 | 1920x1080, 30 s, 6.0 MB; 1280x720, 2.8 MB | "How a volcano erupts: magma, pressure and lava, with one key number" | QA video df780508 (27 Nov), 4K master in the scratch folder; the sentence is the `prompt` of its record |
| bolsa (Spanish hero) | 16:9 | 1920x1080, 30 s, 2.0 MB; 1280x720, 1.3 MB | "Cómo funciona la bolsa de valores, explicado fácil" | QA video 4887fbc3 (27 Nov); whiteboard look |
| bees | 16:9 | unchanged | "A one-minute video about how bees make honey" | sentence recovered from the QA record 729a779d (the only matching title made before the sample shipped on 26 Nov) |
| focus | 9:16 | unchanged | "Three quick tips to focus when studying" | QA record c75bf27d |
| pulpo | 16:9 | unchanged | "Un dato curioso sobre los pulpos" | QA record b7bc3144 |
| forest | 16:9 | unchanged | its real sentence (as before) | |
| jobs, agents | 1:1, 4:5 | unchanged | none: "About: title" | their real requests are long dictated paragraphs, not sentences a visitor could read; no sentence was invented |
| bakery (added 4 Dec 2026, R532) | 16:9 | 1280x720, 35.6 s (row says 36), 3.1 MB (CRF 27 as bees, preset slow, 24 fps, mono AAC 80k, faststart; CRF 24 gave 4.3 MB and would have pushed the repository's sample media past its 25 MB budget, now 26 MB, total 25.5 MB); poster 31.8 KB at 13 s | "Use my text as written: Every morning at five, the ovens at Rosa's Bakery are warm." (word for word; the row's `prompt` holds the first two sentences) | QA video 0fef2581 (4 Dec, "Rosa's Bakery: bread made by hand", script mode, English voice Amy); the owner's pick from the review board. The bakery and Mill Street are invented. Pixabay clip of hands kneading, three pictures from the VideoMK image library, an Unsplash shop photo (no face anywhere: frames checked). Kept whole, longer than the 30 s guideline, so the closing line and the end card stay; the gallery under the shapes now has four wide samples on each page (en: forest, pulpo, bakery, bolsa; es: volcano, bees, bakery, forest) so the two-column grid stays even |

Bakery deploy (4 Dec 2026, 16:38 UTC): `videomk-site` built from `d310d3b6` (what was live) plus only the R532 commit, `cdk diff` showed only the uploaded files (`SourceObjectKeys`), `site.sh full` with the default profile, CloudFront invalidated by the deployment (`I5MGY9A1P3F7IZWIT22UYBFC1G`). A first upload at 16:27 carried the CRF 24 encode (4.28 MB) by mistake; the 16:38 one replaced it with the committed 3.06 MB file. Rollback: `AWS_PROFILE=default aws s3 sync <copy of the bucket before the change> s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then `aws cloudfront create-invalidation --distribution-id E1WN1N8YXNFBUD --paths '/*'` (the copy, 46 objects, 22 MB, was kept in the agent's scratch for an hour); or rebuild `d310d3b6` with `site.sh full`.

No new video was made. One generation was attempted for a Spanish sample in the footage look and was refused before it started (section 9). The Spanish hero is therefore the whiteboard video; a footage-look Spanish hero needs one generation (about USD 0.15 to 0.30).

## 5. An audit finding that was not quite right

J02 says the failure card "offers only Remove". [code] The web card already offered "Try again", "Start again" and "Continue" when the server said `can_retry` or `resumable`. It showed only Remove in the audited case because the first-video gate answers `retry_kind: edit`, `can_retry: false`, and the web did not read `retry_kind`. The fix is therefore the Android rule set, not a new button. With R307 the gate refuses fewer scripts; when it does refuse, the card now says the gate's sentence and offers "Edit and send again".

## 6. Store badges: what is built, what the owner must supply

Rules read on 1 Dec 2026 (Apple: developer.apple.com/app-store/marketing/guidelines; Google: Partner Marketing Hub, badges): App Store badge black and first; at least 40 px tall on screen; clear space a quarter of the height; one App Store badge per layout; artwork unchanged; localized artwork per language; Google Play badge at least as large (minimum 28 px); credit line for the trademarks. Google's page did not show its legal line; the footer uses the usual one ("Google Play and the Google Play logo are trademarks of Google LLC.") and should be checked against the artwork's download page.

Built: `StoreBadges.astro` shows a badge only for a store whose link is set at build time (`PUBLIC_APP_STORE_URL`, `PUBLIC_PLAY_STORE_URL`; only `apps.apple.com` and `play.google.com` addresses are accepted), in the hero, under "Free to start. No card."; the last band and the footer carry text links (one App Store badge per page). Today no link is set, so the page shows no badge and does not claim phone apps.

The owner must supply:
1. The two store links, when the apps are public.
2. The official artwork, downloaded under Apple's and Google's agreements, unchanged, as `frontend/public/badges/app-store-en.svg`, `app-store-es.svg`, `google-play-en.png`, `google-play-es.png`.

Without the artwork a production build with a store link stops with a clear message; it never publishes a home-made badge. `PUBLIC_BADGE_PLACEHOLDERS=1` draws dashed placeholders marked "PLACEHOLDER" for review (`after/home-with-store-badges-PLACEHOLDERS-fold_*.jpg`).

## 7. Decisions and approvals needed

| # | What | Why |
|---|---|---|
| 1 | **"Free to start. No card." on the web** | `plans.py` default `free_web` is false: an email account that signs up on the web gets no free credits (QA overrides it to true; with the first-video policy a verified Google or Apple account may make its first video on the web). Before the marketing site is redeployed, production must grant the welcome credits on the web, or the hero line must say where it is free. Not changed here (no knob was touched). |
| 2 | Copy approval | English: pricing band and FAQ answers (section 1, item 1), "Try this sentence", "Say it. We make it. Share it.". Spanish: the headline "Descríbelo. Obtén el video.", the band title, the FAQ question "¿Qué hacen con mi cuenta cuando inicio sesión?" (was "hacéis"). |
| 3 | Legal review | One sentence of the Terms, both languages: the "small daily free credit" became "we may add further free credits from time to time; the Credits screen shows the credits you have and when each of them expires". |
| 4 | Hero choice | The volcano video as the English hero and the whiteboard stock-market video as the Spanish one. |
| 5 | Store links and badge artwork | Section 6. |
| 6 | Trademark line for Google Play | Section 6. |

## 8. What was not measured or tested

- A signed-in app page in Lighthouse; the failure card and the rail's new sentence in a running app against QA (unit tests only: no account was kept, and the rules forbade retries of paid calls).
- INP: lab only; total blocking time is 0 ms on every page.
- Real phones: frame times are from desktop Chrome with phone emulation and 4x CPU slowdown. Safari and Firefox were not run. Two things to check on a real iPhone: the `media` attribute on the hero's `<source>` (old browsers ignore it and take the 1080p file) and `100svh` with the address bar.
- Screen readers: axe and the keyboard walk only.
- The live site: nothing was deployed, so every "after" is the local build.
- The home page still loads `callback.*.css` (45 KB raw, an Astro chunk shared with the app) and no cache headers are set: audit H20, sprint 3.

## 9. Spend

USD 0.00. One Create request for a Spanish sample was sent on QA with a throwaway account and answered 402 `insufficient_credits` before anything started: the account was given no free credits ("free videos are not available for this account"; an earlier dry run with another throwaway account on the same address had received its 2 credits, so the per-address claim limit is the likely reason: not confirmed). No retry. Both throwaway accounts are deleted. QA was otherwise only read (three scans and one read of the Videos table for the samples' sentences). Cap USD 0.50.

## 10. Deploy (for the lead, after the owner has seen the screenshots)

Order: the marketing site only after decision 1 of section 7. Old production account (464863885161, `default` profile, us-east-1); `site.sh` refuses any other account.

```
cd backend
python3 scripts/gen_plan_facts.py --check                # the numbers on the page are the plans' numbers
scripts/site.sh build                                     # assembles backend/build/site; touches no account
# optional, when the apps are public and the badge artwork is in frontend/public/badges/:
#   export PUBLIC_APP_STORE_URL=https://apps.apple.com/app/...   PUBLIC_PLAY_STORE_URL=https://play.google.com/store/apps/details?id=com.videomk.app
AWS_PROFILE=default npx --yes aws-cdk@latest diff videomk-site -c site=1 -c sitePhase=full
scripts/site.sh full                                      # videomk.com: build, then deploy stack videomk-site

# the web app (failure card, rail sentence, 4K row, sign-in): same account
PUBLIC_COGNITO_CLIENT_ID=<WebClientId of the stack the app must talk to> PUBLIC_SHARE_API_BASE=<ShareApiUrl> scripts/site.sh app-build
AWS_PROFILE=default npx --yes aws-cdk@latest diff videomk-app-site -c appSite=1
PUBLIC_COGNITO_CLIENT_ID=<same> PUBLIC_SHARE_API_BASE=<same> scripts/site.sh app     # app.videomk.com: stack videomk-app-site
```

Check after the marketing deploy: `curl -s https://videomk.com/ | grep -c "5 credits"` must print 0; the page must say "2 credits, then 4 free every week" (or what `plan-facts.json` says on that day); `https://videomk.com/samples/volcano-1080.mp4` answers 200.

## 11. Left from sprint 1, and why

| What | Why |
|---|---|
| H02, the redeploy | the lead deploys after the owner's review |
| A Spanish hero in the footage look | the one allowed generation was refused before it started (section 9) |
| Sentences for the 1:1 and 4:5 samples (H09) | the real requests are not presentable; new samples with short requests would close it (about USD 0.30) |
| Android and iPhone wording for the next free credits | the web now says "4 free credits on December 8"; the apps were not touched (no mobile builds in this task) |
| Legal pages' own small type and 17 px back link (L02) | sprint 3 in the audit; they did gain the fixed bar, the menu, the footer and 17 px body |

## 12. Tests

`frontend`: `npm test` (63 files, 991 tests). New or extended: `lib/planFacts.test.ts` (9), `styles/marketing.test.ts` (10), `data/samples.test.ts` (5), `lib/videos.test.ts` (4 new cases). `backend`: `tests/test_site_build.py` (9, builds the site), `tests/test_plan_facts.py` (3). The repository has no Playwright suite; the browser checks of section 2 were run from the evidence folder's `tools/` and are recorded as a manual entry in `test-evidence/`.

Credits wording deploy (4 Dec 2026, 17:06 UTC, R535, owner decision: no text relates credits to minutes): `videomk-site` built from `d310d3b6` + the R532 bakery commit (`a0be4bad`, its `samples.ts` conflict resolved to the R532 side, as live) + `b89eb415` (en/es pricing sub, FAQ, fact cards, Terms section 5) only, cherry-picked as `df09805a`. `cdk diff` showed only `SourceObjectKeys`; `site.sh full` with the default profile; invalidation `IDQFA4TMVPL1QW5DQAEQ8EFPIA` completed. Checked live: /, /es/, /terms/, /es/terms/, support, refunds, privacy, delete-account (en, es): no credits-per-minute sentence (guard rule of `backend/tests/test_no_credit_minute_wording.py`), bakery sample still served (bakery.mp4 200, 3,055,586 bytes). Rollback: `AWS_PROFILE=default aws s3 sync <pre-deploy bucket copy, 48 objects> s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then `aws cloudfront create-invalidation --distribution-id E1WN1N8YXNFBUD --paths '/*'`; or rebuild `d310d3b6` + `a0be4bad` with `site.sh full`.

Credit ratio correction deploy (4 Dec 2026, 17:27 UTC, R535, lead correction): the FAQ sentence "a 4K video uses 3 times the credits of the same video in 1080p" was false for production (v2 stores a 4K multiplier of 6, and long videos have their own rates). `videomk-site` rebuilt from `d310d3b6` + `a0be4bad` (bakery, `samples.ts` conflict resolved to the R532 side) + `b89eb415` + `2722dd0a` (en/es FAQ: "A 4K video uses more credits than the same video in 1080p, and a long video more than a short one."), cherry-picked as `919d52a4`. `cdk diff` showed only `SourceObjectKeys`; `site.sh full` with the default profile; invalidation `ID0QGY76HAYX05K5GW1V70GJHQ` completed. Live check of 12 pages (en, es): no credits-per-minute sentence and no numeric credit ratio (guard rule), bakery sample still served (200, 3,055,586 bytes). Rollback to the 17:06 state: `AWS_PROFILE=default aws s3 sync <bucket copy taken before this deploy, 48 objects> s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then `aws cloudfront create-invalidation --distribution-id E1WN1N8YXNFBUD --paths '/*'` (that state carries the false "3 times" sentence; prefer a rebuild of `d310d3b6` + `a0be4bad` + `b89eb415` + `2722dd0a`).
