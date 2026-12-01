# Website and web app audit against Apple.com (R304)

Date: 1 December 2026. Scope: videomk.com (English and Spanish), app.videomk.com (logged out, live, read only) and the whole web app run locally from `main` (7429e616) against QA with a throwaway user. Benchmark: apple.com home and apple.com/iphone, captured the same day with the same tools. No site code was changed.

Evidence folder (not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r304_audit/` (`shots/`, `apple/`, `lighthouse/`, `motion/`, `data/`, `proto/`, `contact_sheet_home.jpg`, `contact_sheet_journey.jpg`, `contact_sheet_apps.jpg`). Screenshot names below are files in `shots/` unless a folder is given.

Labels: **[measured]** = a number from a tool; **[seen]** = in a screenshot or on the live page; **[code]** = read in the repo; **[judged]** = design judgement.

## 1. Executive summary

1. Overall: **VideoMK 6.0 / 10, Apple 9.1 / 10** on the same 15 dimensions. The gap is design and storytelling, not engineering.
2. Engineering is already at or above Apple: Lighthouse 100 / 100 / 100 / 100 on the home page (Apple home: 67 mobile, 96 desktop performance; 89 to 92 accessibility). LCP 1.4 s on a throttled phone against Apple's 7.3 s. Zero layout shift. Zero console errors. One axe finding on the whole public site.
3. The first screen is good: a clear promise ("Describe it. Get the video."), one field, a real video. Keep it.
4. Below the first screen the page turns into a generic template: purple rectangles, small icons, 14 px grey text, no pictures, no motion. Apple gives every band one idea, one large picture and 144 px of air.
5. Motion is the largest single gap: the home page has **0 running animations, 0 sticky scenes and 6 elements with a transition**. Apple's iPhone page has 41 animations, 13 sticky scenes and 656 elements with a transition.
6. Trust problems that need fixing before design polish: the home page promises "5 credits, plus 1 free every day" while the server gives 2 and 4 a week; the sidebar says "One more free tomorrow" while the Credits page says "Next free credit: December 8"; the live site is a 27 November build ("Up to 100 photos").
7. The journey breaks in three places: no menu on phones, a sign-in page that changes look and typeface halfway (Cognito), and Plans / payment-return screens with no styling that are not even deployed.
8. The one test video (the app's own example chip, 45 s) **failed on QA at planning** after 110 s. The failure card offers only "Remove". The finished-video and watch screens could therefore not be tested with a real video.
9. The web app is behind the phone apps in the places a new user notices most: sign-in (apps: full-screen footage; web: an empty card) and Making (apps: scene tiles and the narration line; web: step names "Script, Voice, Pictures, Final cut", which our own design bar forbids).
10. Sprint 1 (one week) closes most of the visible gap: fix the false claims, redeploy, add the motion layer, rebuild the bands below the hero around real video, add a phone menu, brand the share page and sign-in.

## 2. What is already good (keep it)

| What | Evidence |
|---|---|
| The headline, the single prompt field and a real video in the first screen | `home_laptop_light.jpg`, `home_iphone15_light.jpg` |
| Performance: 263 DOM nodes, 14 KB CSS, 3 KB inline JS, no framework on the public site, no web font download | Lighthouse table, section 4 |
| Accessibility: axe finds 0 issues on phone; skip link, visible 3 px focus ring on every stop, logical tab order, landmarks, labelled video, reflow at 320 px and 200 % zoom without sideways scroll | `data/home.json`, `home-320_reflow_light.jpg`, `home-zoom200_laptop_light.jpg` |
| Reduced motion is honoured: videos do not autoplay and show their native controls | `data/motion.jsonl` (reduce row) |
| Dark mode is complete on every page, with correct contrast | `home_laptop_dark.jpg`, `app-settings_iphone15_dark.jpg` |
| SEO basics: titles, descriptions, canonical, reciprocal hreflang, sitemap with alternates, robots, JSON-LD (SoftwareApplication, VideoObject), 1200x630 social card; the app is noindex | `data/home.json`, curl output |
| No cookies, no analytics, no third-party requests on the public site | `data/home.json` (`cookies: ""`, 11 requests, all first party) |
| Security headers on both hosts (HSTS, nosniff, frame deny, referrer policy); the app adds CSP and Permissions-Policy | curl output |
| The colour tokens: no raw hex in the stylesheets, light and dark kept in step by a test | [code] `frontend/src/styles/tokens.css`, `tokens.test.ts` |
| The Create composer: one sentence, a live price, a locked "Checking your request…" state with Cancel | `create-1-filled_laptop_light.jpg`, `making-000s_laptop_light.jpg` |
| The AI consent dialog: plain words, named services, nothing pre-ticked | `create-consent-dialog_laptop_light.jpg` |
| Honest failure copy: "Writing the story didn't work. You weren't charged." | `making-110s_laptop_light.jpg` |
| Legal pages: "At a glance" box first, plain language, full Spanish versions | `privacy_laptop_light.jpg` |
| The words are the same on web, iPhone and Android for the core set (Videos, Media, New video, Create, Share, Free / Pro / Max, Experimental, the AI consent text) | helper review of the three string catalogues |

## 3. Scorecard (0 to 10)

Apple's column is measured where a tool can measure it (performance, accessibility, SEO: Lighthouse) and judged elsewhere. "n/a" = the dimension does not apply to that page.

| Dimension | Home | Sign-in (chooser + hosted page) | Web app (Create, Videos, Media, Settings) | Credits / Plans | Legal / Support | Share page | **VideoMK overall** | **Apple** |
|---|---|---|---|---|---|---|---|---|
| First impression | 7 | 4 | 6 | 3 | 6 | 3 | **6** | 9 |
| Visual design | 6 | 4 | 6 | 3 | 6 | 2 | **5.5** | 10 |
| Typography | 7 | 4 | 6 | 4 | 5 | 3 | **6** | 10 |
| Motion | 2 | 1 | 4 | 1 | n/a | 0 | **2** | 9 |
| Imagery and video | 5 | 1 | 4 | n/a | n/a | 5 | **4.5** | 10 |
| Copy | 6 | 5 | 7 | 4 | 8 | 5 | **6** | 9 |
| Information architecture | 6 | 5 | 6 | 4 | 7 | 5 | **6** | 9 |
| Navigation | 5 | 5 | 6 | 4 | 5 | 2 | **5** | 9 |
| Responsiveness | 8 | 7 | 6 | 5 | 8 | 7 | **7** | 9 |
| Performance | 9 | 8 | not measured | not measured | 10 | not measured | **9** | 7 |
| Accessibility | 9 | 7 | 8 | 7 | 9 | 6 | **8.5** | 9 |
| SEO | 9 | n/a | n/a | n/a | 9 | 8 | **9** | 9 |
| Consistency with the apps | 6 | 3 | 5 | 5 | 7 | 4 | **5** | 10 |
| Trust and legal | 5 | 6 | 7 | 3 | 7 | 6 | **5.5** | 9 |
| New-user journey | 5 | 4 | 5 | 2 | 7 | 4 | **4.5** | 9 |
| **Average** | **6.3** | **4.6** | **5.9** | **3.7** | **7.2** | **4.3** | **6.0** | **9.1** |

Notes on the scores I could not fully earn: web app performance was only seen on a local development server, so it is not scored; "Web app" excludes the finished video and the player, which could not be reached (section 9).

## 4. Measurements

### 4.1 Lighthouse (lab; mobile = slow 4G and 4x CPU slowdown, desktop preset)

| Page | Perf | A11y | Best pr. | SEO | FCP ms | LCP ms | TBT ms | CLS | Transfer KB | Requests | JS KB | CSS KB | Media KB | Fonts KB | DOM nodes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| videomk.com mobile | 100 | 100 | 100 | 100 | 910 | 1,435 | 0 | 0 | 4,058 | 11 | 0 | 14 | 3,965 | 0 | 263 |
| videomk.com desktop | 100 | 100 | 100 | 100 | 251 | 351 | 0 | 0 | 4,102 | 11 | 0 | 14 | 4,009 | 0 | 263 |
| videomk.com/es mobile | 100 | 100 | 100 | 100 | 912 | 1,437 | 0 | 0 | 4,158 | 11 | 0 | 14 | 4,065 | 0 | 263 |
| /privacy mobile | 100 | 100 | 100 | 100 | 908 | 1,058 | 0 | 0 | 29 | 6 | 0 | 14 | 0 | 0 | 259 |
| /support mobile | 100 | 100 | 100 | 100 | 912 | 912 | 0 | 0 | 20 | 6 | 0 | 14 | 0 | 0 | 60 |
| app /signin mobile | 89 | 100 | 100 | 54 (noindex, intended) | 979 | 1,204 | 0 | **0.22** | 60 | 14 | 36 | 17 | 0 | 0 | 34 |
| app /signin desktop | 95 | 100 | 100 | 54 | 284 | 304 | 0 | **0.133** | 59 | 14 | 35 | 17 | 0 | 0 | 34 |
| apple.com mobile | 67 | 92 | 100 | 92 | 1,367 | 7,292 | 0 | 0.172 | 2,734 | 53 | 418 | 83 | 531 | 1,166 | 1,817 |
| apple.com desktop | 96 | 89 | 100 | 92 | 334 | 1,324 | 0 | 0.052 | 2,829 | 53 | 418 | 83 | 702 | 1,064 | 1,817 |
| apple.com/iphone mobile | 63 | 92 | 100 | 92 | 3,205 | 12,236 | 103 | 0.021 | 2,335 | 63 | 606 | 129 | 0 | 1,025 | 2,893 |
| apple.com/iphone desktop | 86 | 89 | 100 | 92 | 609 | 2,209 | 0 | 0.052 | 2,232 | 63 | 606 | 129 | 0 | 1,025 | 2,893 |

Reading: VideoMK wins every speed number. Its only weight is the hero video (4.0 MB of the 4.1 MB), which starts downloading as soon as the page loads. Apple spends about 1 MB on its own typeface and 0.4 to 0.6 MB on script: that is the price of its type and motion. VideoMK has about 3 MB of budget it can spend on motion and pictures and still be the lighter page. INP cannot be measured in the lab; total blocking time is 0 ms, so there is no sign of a problem.

Lighthouse audits that fail on videomk.com: no `Cache-Control` on any file (every visit re-validates the CSS, the posters and the videos), two render-blocking style sheets (one is `callback.*.css`, which the home page does not need), total byte weight (the video).

### 4.2 Motion (same scripted scroll on each page, laptop 1440x900)

| Page | Running animations | Elements with a transition | Sticky scenes | Autoplay video | Frames over 34 ms | Median frame |
|---|---|---|---|---|---|---|
| videomk.com | 0 | 6 | 0 | hero only (muted, loop) | 0 of 349 | 16.7 ms |
| apple.com | 10 | 557 | 0 | hero | 0 of 353 | 16.7 ms |
| apple.com/iphone | 14 at load, 41 after scrolling | 656 | 13 | none | 2 of 378 | 16.7 ms |
| Prototype (section 8.5) | 1 + scroll-linked hero | 13 | 1 | hero | 0 of 362 | 16.7 ms |

Frame sequences: `motion/vmk-home_scroll_*.jpg`, `motion/apple-home_scroll_*.jpg`, `motion/apple-iphone_scroll_*.jpg`, `motion/proto-home_scroll_*.jpg`.

Apple's motion in numbers (computed styles on the two pages): durations cluster at **0.32 s (269 elements), 0.24 s (130), 0.3 s, 0.1 s**; easing is `cubic-bezier(0.4, 0, 0.6, 1)` for interface motion (280 elements), `cubic-bezier(0, 0, 0.5, 1)` for content entering (55), `cubic-bezier(0.42, 0, 0.58, 1)` over 0.8 to 1 s for colour changes. Content fades and rises as a band enters the screen; cards scale slightly on hover; product galleries are sticky and scroll-linked. With reduced motion Apple drops from 41 animations to 8.

VideoMK's motion: 120 ms and 200 ms on buttons and FAQ markers, `cubic-bezier(0.2, 0.8, 0.2, 1)`. Nothing enters, nothing is linked to the scroll, nothing responds to the pointer except the "Make your own" card (2 px lift).

### 4.3 Type (computed, laptop and iPhone)

| | VideoMK | Apple |
|---|---|---|
| Typeface | system font (SF on Apple devices, Roboto or Segoe elsewhere); no web font | SF Pro Display for 20 px and up, SF Pro Text below; about 1 MB of fonts |
| Hero | 88 px / 1.04, weight 700, tracking -0.036 em (phone: 44 px) | 80 px / 1.05, weight 600, -0.015 em (phone: 48 px) |
| Section title | 56 px / 1.10, 700, -0.032 em (phone: 32 px) | 56 px / 1.07, 600, -0.005 em; 48 px / 1.08 on product pages (phone: 32 px / 1.13) |
| Card title | 19 px, 700 | 28 px / 1.14 or 40 px / 1.10, 600 |
| Body | 16 px / 1.5; most text on the page is **14 px (31 elements)** | 17 px / 1.47; captions 12 to 14 px; sub-heads 21 to 28 px |
| Sizes in use on the home page | 9 (14, 15, 16, 17, 19, 20, 22, 56, 88) | 10 (10, 12, 14, 17, 21, 24, 28, 34, 40, 56) |
| Weights | 400, 500, 600, 700 | 400 and 600 only |
| Section padding | 96 px desktop, 56 px phone | 144 px desktop, 112 px phone |
| Card radius | 12, 16, 22, 24, 30, 36 px and pill | 28 px cards, 36 px galleries, pill (980 px) buttons |

Reading: the sizes of the big type match Apple. The differences are (a) **no middle of the scale**: VideoMK jumps from 56 px to 19 px, Apple uses 40, 28, 24 and 21 px to build a hierarchy inside each band; (b) weight 700 with tight tracking looks heavier and more "startup" than 600 with near-zero tracking; (c) body copy is one size small and grey, so bands read as fine print; (d) seven radii where Apple uses two.

### 4.4 Contrast (WCAG 2.2, computed)

| Pair | Ratio | Verdict |
|---|---|---|
| Body text `#0b0c14` on `#f7f7fa` | 18.2 : 1 | pass |
| Secondary `#5c6175` on page | 5.74 : 1 | pass |
| Tertiary `#666b80` on page | 4.93 : 1 | pass |
| White on the button gradient's light end `#7a4be6` | 5.28 : 1 | pass |
| Tertiary on `#e4e6ee` (sidebar "One more free tomorrow") | **4.23 : 1** | **fail** (axe, light) |
| Dark tertiary `#878da3` on `#242838` (same element) | **4.43 : 1** | **fail** (axe, dark) |
| Headline gradient's cyan end `#1fa8c9` on the light page (the "o." of "video.") | **2.62 : 1** | below 3 : 1 for large text at the end of the word |

### 4.5 Media quality

| File | Size | Resolution | Bitrate | Note |
|---|---|---|---|---|
| forest.mp4 (hero) | 4.2 MB | 1280x720, 24 fps | 1.1 Mbit/s | Shown 1,040 px wide on a 2x laptop (needs 2,080 px) and up to 1,120 px: visibly soft; captions and the "Video: AI-generated" credit are burned in |
| bees.mp4 | 2.6 MB | 1280x720 | 0.6 Mbit/s | fine at card size |
| focus.mp4 | 1.0 MB | 540x960 | 0.18 Mbit/s | shown 180x320: fine; soft if enlarged |
| jobs.mp4 | 0.8 MB | 720x720 | 0.13 Mbit/s | fine at card size |
| agents.mp4 | 0.9 MB | 640x800 | 0.15 Mbit/s | fine at card size |
| pulpo.mp4 | 0.6 MB | 1280x720 | 0.24 Mbit/s | fine at card size |

Posters are WebP, 15 to 70 KB, lazy below the fold. There are no still images anywhere else on the site: no product screenshots, no phone frames, no photographs.

## 5. Findings

Severity: blocker (breaks trust or the journey), high, medium, low. Effort: S under half a day, M 1 to 2 days, L more. "Owner" = needs something from the owner (assets, a decision or copy approval).

### 5.1 Home page

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| H01 | blocker | The pricing band and the FAQ say "New accounts get 5 credits, plus 1 free every day". QA gives 2 welcome credits and 4 a week (`/wallet` answer: `signup: 2, daily: 0, credits_per_week: 4`; [code] `backend/lambdas/common/plans.py:64-68`). | A promise on the first page that the product breaks at sign-up. Legal exposure. | Generate the numbers from the plans config at build time, or change the copy to a claim that holds on every plan ("Free to start. No card."). | S | copy approval |
| H02 | blocker | The live site is the 27 November build: "Up to 100 photos per video" ([seen] `home-full_laptop_light.jpg`; `last-modified: Fri, 27 Nov 2026`). `main` says "Up to 500 photos and videos". The hero form and every call to action send people to app.videomk.com, which is still on the old back end. | Product facts on the public page are out of date; new users land in the old system. | Redeploy the marketing site from `main` once H01 is fixed; switch the app when production is ready (lead's call). | S | deploy decision |
| H03 | high | No motion at all: 0 animations, 0 sticky, 6 transitions ([measured] 4.2). Design bar delight moment 10 ("the prompt types itself, then the video starts") was never built. | This is the largest visible difference from Apple and the cheapest to close. | Motion layer, section 8.3 and the prototype. | M | no |
| H04 | high | Below the hero the page has no pictures: "For every screen" is four purple rectangles, "three steps" and "Made to be watched" are icons with 14 px grey text ([seen] `home-full_laptop_light.jpg`, `motion/vmk-home_scroll_iphone15.jpg`). | It reads as a template. Nothing shows the product: no Create screen, no editor, no phone. Apple puts one large picture in every band. | Replace the rectangles with the real sample videos in their shapes; show the Create screen, the Making strip and the editor as real captures in device frames; one idea per band. | M | pick the captures |
| H05 | high | Phones have no navigation: the header is the logo and "Open the app". Gallery, Pricing, Help and Sign in disappear under 768 px ([seen] `home_iphone15_light.jpg`; [code] `marketing.css:7,10`). | Most strangers arrive on a phone. They cannot reach pricing or help without scrolling to the footer. | A menu button that opens a full-screen sheet (Gallery, How it works, Pricing, Help, Sign in, language). | S | no |
| H06 | high | No store badges: `PUBLIC_APP_STORE_URL` and `PUBLIC_PLAY_STORE_URL` are never set by the build, and when set they render as ghost buttons in the last band only. | The apps are half the product and the page never offers them. | Set the two links; add official badges in the hero (under the field) and in the last band. | S | store links live? |
| H07 | high | Pricing is one sentence in a card. Free, Pro and Max are never named; there is no price. | "What does it cost?" is the second question every visitor has. Apple shows the price beside the buy button. | A three-column plan band (Free, Pro, Max: what you get, price, one button each), generated from the plans config. | M | prices approved? |
| H08 | medium | The hero video is 1280x720 shown up to 1,120 CSS px wide (2,240 px on a laptop screen): soft; the burned-in credit "Video: AI-generated (videomk)" sits under the sound button and shows the lowercase name ([seen] `home_laptop_light.jpg`). | The one large picture on the page is not sharp. The lowercase name breaks BRAND.md section 1. | Re-render the hero at 1920x1080 (about 2.5 Mbit/s, 6 to 8 MB, loaded after first paint), and a 720p file for phones; fix the credit's name in the engine. | M | choose the hero video |
| H09 | medium | Five of the six samples have no prompt under them (`prompt: null`), so "One sentence in. Any shape out." shows shapes without sentences. | The band's claim is not demonstrated. | Record the real prompt for each sample, or remake the samples with known prompts. | S | new samples |
| H10 | medium | No proof: no numbers, no quotes, no logos, no "made in 4 minutes" stamp, nothing about who is behind it except the footer line. | A stranger has no reason to believe "ready in minutes". | A fact strip with claims we can back from data (median time to video, languages, formats). No invented testimonials. | S | which numbers |
| H11 | medium | "From idea to video in three steps" says "One sentence, a few photos or a presentation": no videos, no "up to 500", and a presentation is a separate path. | Contradicts the one-flow rule. | "Say it" / "A sentence, or your photos and videos." | S | no |
| H12 | medium | The FAQ asks about "my Google or Apple account" while the web chooser offers Google and email only. | Confusing. | Decide Apple on web (J04), then make the question match. | S | decision |
| H13 | medium | Claims true only on the top plan are stated flat: "Up to 4K", "15 seconds to 12 minutes", "Up to 500 photos and videos" (Free: 30 items, 45 s on QA, 1080p). | A free user meets the limit minutes after reading the claim. | Add "with Max" or move the limits into the plan band. | S | copy approval |
| H14 | medium | The cyan end of the headline gradient is 2.62 : 1 on the light page. | Fails 3 : 1 for large text on the last letters. | End the light gradient at `#2a86c9` or darker (3.7 : 1), keep cyan in dark mode (14 : 1). | S | no |
| H15 | medium | The header is not fixed (`position: absolute`): after one scroll there is no way to act. | Apple keeps a 44 to 52 px glass bar with the call to action. | Fixed 52 px glass bar; the "Create" pill stays. | S | no |
| H16 | medium | Seven card radii, four weights, raw sizes outside the tokens (13 raw font sizes in `marketing.css`, 37 selectors defined twice). | Small inconsistencies add up to "not quite finished". | One marketing type scale and two radii (section 8); delete the first generation of `marketing.css`. | M | no |
| H17 | low | The footer is one centred row: Privacy, Terms, Support, Delete account. Targets are 29 px tall. No product links, no social, no app links. | Thin; below our own 44 px rule. | Footer columns (Product, Apps, Help, Legal), 44 px targets. | S | no |
| H18 | low | The title is "VideoMK: AI explainer videos from a sentence": "explainer" narrows the product now that photos and videos are the main input. | Search snippet and first impression. | "VideoMK: narrated videos from a sentence or your photos". | S | copy approval |
| H19 | low | Two navigation landmarks share the label "VideoMK" (axe `landmark-unique`). | Screen reader users cannot tell them apart. | Label them "Main" and "Footer". | S | no |
| H20 | low | No `Cache-Control` on the marketing files; `www.videomk.com` serves a copy of the site with no redirect; no CSP on the marketing host; `og:url` missing. | Repeat visits re-validate everything; duplicate host; weaker security posture than the app. | Split the deployment (long cache for hashed files and samples, no-cache for HTML), 301 `www`, add a CSP with a hash for the inline script, add `og:url`. | M | no |
| H21 | low | The theme switch in the footer is dead on the public site (the build strips its script; the block stays hidden). The app's language choice is not carried over: a person on `/es/` with an English browser opens an English app. | Dead code; a small break in the Spanish journey. | Remove the switch from marketing; add `?lang=es` to links into the app. | S | no |

### 5.2 New-user journey (sign-in to first video)

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| J01 | blocker | The first video failed. Account: new, Free. Prompt: the app's own example chip "Why the sky is blue". 45 s, Auto look. Result after 110 s: `FAILED`, `failed_stage: planning`, `gate_failed: true`, `charged: false` ([seen] `making-110s_laptop_light.jpg`). | The first video is the product. An example chip the app itself offers must never fail. | Back-end investigation (not a design task): why the gate rejects this plan. Until then remove that chip. | lead | no |
| J02 | high | The failure card offers only "Remove" ([seen] `app-videos-failed_iphone15_light.jpg`). Design bar rule 9: a failure keeps everything and offers one action. | A new user's first experience ends in a dead end. | "Try again" as the one action (same prompt, same options, no second card); "Remove" in the menu. | S | no |
| J03 | high | Sign-in changes look halfway. The chooser is VideoMK (system font, pill buttons). "Continue with email" opens the Cognito page: another typeface (a humanist sans at 12 to 13 px), square 8 px buttons, headings "With other accounts" / "With existing account", and the Apple and Google buttons again ([seen] `cognito-signin_iphone15_light.jpg`). | It looks like leaving the product at the moment we ask for a password. | Short term: tighten the managed-login theme (font stack, radius, sizes, hide the social block when the person chose email). Long term: our own email form on `/signin` against the Cognito API. | M / L | no |
| J04 | high | The hosted page offers "Continue with Apple" although Apple is off in the web chooser ([seen] same file). | Inconsistent; and Apple sign-in from the hosted page is an untested path. | Decide: on in both places or off in both. | S | decision |
| J05 | high | Hosted page errors are stock text: "Invalid input: Incorrect username or password. , Invalid input: Incorrect username or password." (repeated, with the comma), "Password must be at least 10 character(s)." ([seen] `cognito-signin-error_iphone15_light.jpg`, `cognito-signup-weak_iphone15_light.jpg`). Spanish uses "usted" ("¿Ha olvidado su contraseña?") while the app uses "tú". | Reads broken and off-brand. | Only fully fixable with our own form (J03 long term). | L | no |
| J06 | high | The emails Cognito sends (verification code, password reset) are the stock English text, with no logo and no Spanish ([code] `backend/backend_stack.py:524-534`). Not received in this audit: read from the configuration. | The first email a customer gets from VideoMK looks like a system message. | Branded English and Spanish templates through a custom-message trigger. | M | copy approval |
| J07 | high | The web sign-in is an empty card with a logo; the phone apps open on full-screen sample footage with the prompt that made it ([seen] `contact_sheet_apps.jpg`, row 1). On an ultrawide screen the card is 290 px in a 2,560 px black field ([seen] `app-signin_ultrawide_dark.jpg`). | The web is the weakest of the three first screens. | Two columns on desktop: sample footage with its prompt on the left, the sign-in on the right; full-bleed footage behind the sheet on phones, as in the apps. | M | no |
| J08 | high | Layout shift on `/signin`: CLS 0.22 on phones, 0.13 on desktop ([measured] 4.1). | The buttons move as the person reaches for them. | Reserve the card's height; render the buttons in the HTML. | S | no |
| J09 | high | Making shows step names "Script, Voice, Pictures, Final cut" in four boxes ([seen] `making-005s_laptop_light.jpg`). The design bar says "No step names, no percentages" and both phone apps show scene tiles and the narration line (`contact_sheet_apps.jpg`, row 2). | The web's waiting screen is the least alive of the three, on the screen where people wait five minutes. | Scene tiles, the live line and the narration line, as in the apps. | M | no |
| J10 | medium | "Takes about 6 min" for a 45-second video, in small grey type under the field ([seen] `create-1-filled_laptop_light.jpg`). The marketing page says "in minutes". | Six minutes is a long first wait and nothing prepares or entertains the person. | Keep the honest number; add what happens meanwhile (J09) and "We will tell you when it's ready". | S | no |
| J11 | medium | The prompt is lost when the page reloads (typed text, reload, empty field) ([measured] `prompt kept after reload: no`). The consent dialog on first Create then needs a second click on Create. | Rule 9 (keep the person's input). | Keep a draft in session storage; continue the Create after "Agree and continue" (it did continue in the second run: verify the first-run path). | S | no |
| J12 | medium | The empty Videos screen says "Your first video is on us." | Only true while welcome credits exist; the phone apps do not say it. | "Make your first video." | S | copy approval |
| J13 | medium | Example chips differ: web "How a rainbow forms, Why the sky is blue, How vaccines work, Why we sleep, How the moon changes shape"; apps "How bees make honey, 3 focus tips, Why forests matter". | Rule 13 (same thing, same word). | One list, shared. | S | no |
| J14 | medium | Session expiry is silent: an expired token lands on `/signin` with no message ([seen] `app-expired-session_iphone15_light.jpg`). | The person does not know why they were signed out. | "You were signed out. Sign in again to continue." and return to the same page. | S | no |
| J15 | medium | Offline: a full reload shows the browser's own error page ([seen] `app-offline-nav_iphone15_light.jpg`); only Create listens for the connection. The Credits error "Couldn't load your credits." has no retry ([seen] `app-apidown-wallet_iphone15_light.jpg`). | Dead ends. | A shared offline banner; "Try again" on every load error. | M | no |
| J16 | medium | The app has no "not found" page: every unknown address, including `/robots.txt`, answers 200 and lands on sign-in or Videos ([measured] `app-404_*`). `/watch` without a video shows "Couldn't load this video." beside an active-looking Share button and the title "Untitled" ([seen] `app-watch-noid_laptop_light.jpg`). `/edit` without a video says "Back to Generations" (old word). | Confusing; old vocabulary. | A branded not-found state; hide actions when there is no video; "Back to Videos". | S | no |
| J17 | medium | On desktop the app's content sits in a 640 px column at the left of the canvas (Videos, Credits, Settings) while Create is centred ([seen] `app-wallet_laptop_light.jpg`, `app-new_laptop_light.jpg`). | The pages look unfinished on a laptop and lost on a large monitor. | One content width (720 to 960 px), centred in the area right of the sidebar, on every page. | S | no |
| J18 | medium | Web has three tabs (Videos, Media, Settings); the apps have two (Videos, Media) with Settings behind the account. Upload is "Add" on web and "Add photos" in the apps. Web calls the info sheet "Details", the apps "Info". | Rule 13. | Follow the apps. | S | no |
| J19 | low | The legacy `/questions` page is live in the app, calls an endpoint that answers 403 and shows "No questions available." ([seen] `app-questions_laptop_light.jpg`). `/ui-kit` is reachable by address in a local build (not published). | Dead page a user can reach. | Delete `/questions`. | S | no |
| J20 | low | Settings shows the watermark choice as "videomk" in lowercase ([seen] `app-settings_iphone15_dark.jpg`). | BRAND.md section 1: the name a person reads is VideoMK. | Label "VideoMK". | S | no |
| J21 | low | Small targets on phones: Settings segmented controls 36 px, switches 52x32, example chips 40 px, "Back to Credits" 18 px, legal links on sign-in 17 px, media search field 23 px tall. | Under our own 44 px rule (WCAG 2.2 needs 24 px, which most pass). | Raise to 44 px. | S | no |
| J22 | low | Whether a prompt typed in the home page's field survives sign-in for a new user was not tested (it would have meant signing up on production). | It is the main path from the home page. | Test on QA once the marketing site can point at it. | S | no |

### 5.3 Credits, plans and payment screens

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| P01 | blocker | The sidebar card says "2 credits. One more free tomorrow"; the Credits page says "Next free credit: December 8" ([seen] `app-wallet_laptop_light.jpg`: both on one screen). The server says weekly. | Two different promises about money on the same screen. | The sidebar reads the same field as the page. | S | no |
| P02 | blocker (before purchases go on) | `/wallet/plans` and `/wallet/return` are not copied to the app site by the build, yet Stripe returns to `/wallet/return` ([code] `backend/scripts/site.sh`, `pay_stripe.py:458`). The Plans screen has no styles at all: `plan-row`, `plan-list`, `seg-btn` and others match no CSS ([code] `PlansPage.tsx:32-107`). | A paying customer would land on Videos with no confirmation, after choosing a plan on an unstyled page. | Deploy the two pages; design and build the plan cards (section 8.6). | M | no |
| P03 | high | With purchases off, Plans is a title and one line of 12 px grey text off to the side: "Plans cannot be bought here yet." ([seen] `app-plans_laptop_light.jpg`). A network failure shows the same sentence ([code] `pay.ts:109-115`). | Looks broken; hides real errors. | Show the three plans with what each includes and "Coming soon" on the buttons; a real error state with retry. | M | prices approved? |
| P04 | high | `/wallet/return?result=success` shows "Thank you" and "Setting up your plan…" to anyone who opens the address ([seen] `app-pay-return_iphone15_light.jpg`). | A false payment confirmation. | Neutral title until the server confirms. | S | no |
| P05 | medium | "How credits work" says "4K = 2×"; the engine uses 3× ([code] `format_options.py:27`). The terms page says buying credits "is not available yet" and promises a "daily free credit". | Wrong numbers in the place people go to check. | Read the multiplier from capabilities; update the terms with H01. | S | legal review |
| P06 | medium | "Get more" is a disabled button with "Coming soon" in pale text; the Free plan line "Videos up to 45 s" is 12 px ([seen] `app-wallet_iphone15_light.jpg`). | The page explains very little about what the person has. | Larger plan summary; a visible link to Plans. | S | no |

### 5.4 Spanish site

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| S01 | high | The hero video on `/es/` is the English one: English narration, English captions, and the prompt under it in English ([seen] `home-es_iphone15_light.jpg`). The only Spanish sample is 15 s in the gallery. | The Spanish page's main proof is in another language. | A Spanish hero sample with its real Spanish prompt. | S | make the sample |
| S02 | medium | Mixed regional Spanish: "¿Qué hacéis con mi cuenta…?" (Spain, plural) beside "computadora" and "Agrega" (Latin America); "vídeo" and "video" both appear; "El prompt" / "Probar este prompt" where the app says "idea". | Sounds machine-made to a native reader. | One register (Latin American neutral, "tú", "video"); the 20 corrections are in the helper notes (`faq.q_google`, `hero.title_2`, `gallery.title`, `landing.final_title`, `hero.prompt_label`, `hero.try`, `wallet.pay_withdrawn`, `wallet.pay_return_done` and others). | S | copy approval |
| S03 | medium | "Recibe el video." and "Una frase entra. Cualquier formato sale." are literal. | The two largest lines on the page. | "Descríbelo. Obtén el video." / "Escribes una frase. Eliges el formato." | S | copy approval |
| S04 | low | Parity is otherwise complete: same layout, same keys (93 of 93), hreflang and canonical correct, legal pages fully translated, hosted sign-in opens in Spanish. `og:locale` is `es_ES`. | Good. | Use `es_419` or drop the region. | S | no |

### 5.5 Share page (what strangers see)

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| W01 | high | The share page has no logo, no header and no real call to action: the browser's default player, a title, a line, and "Made with VideoMK · Make your own video" as 14 px underlined text at 75 % opacity ([seen] `share-page_iphone15_light.jpg`, `share-page_laptop_dark.jpg`; rendered from `backend/lambdas/share/share_page.py` with a public sample, because no live share link was available). | Every shared video is an advertisement, and this one does not say who made it. | Lockup at the top, the video on a dark stage with 28 px corners, the title in the display type, one pill button "Make your own video", and the prompt that made it if the owner allows. Still no script. | M | no |
| W02 | medium | The page's colours are raw values that differ from the tokens (`#11142b` against `#0b0c14`), radius 12 px. The Cognito page has the same drift (`#4a3fc4` against `#4b45e0`). | Three slightly different VideoMKs. | Generate both from `tokens.css`. | S | no |
| W03 | medium | Share by link is hidden in the production web build (`PUBLIC_SHARE_API_BASE` is not passed) ([code]). | Web users cannot share a link. | Pass the variable; fail the build if it is missing. | S | no |
| W04 | good | Per-video Open Graph and Twitter tags are in the HTML with a 1200x630 cover; noindex; no-referrer; a report link. | Keep. | | | |

### 5.6 Legal, support and error pages

| Id | Sev | Finding and evidence | Why it matters | Fix | Effort | Owner |
|---|---|---|---|---|---|---|
| L01 | medium | On phones two wide tables in the Privacy Policy scroll sideways but cannot be reached by keyboard (axe `scrollable-region-focusable`, serious). | WCAG 2.1.1. | `tabindex="0"` and a label on the scrolling box. | S | no |
| L02 | medium | Legal pages: the meta block (provider, ICO number, address) is 14 px grey in five lines above the content; the title is 44 px; the "← VideoMK" link is 17 px tall ([seen] `privacy_iphone15_light.jpg`). | Calm but cramped; the company facts push the content down on phones. | Move the company block to the end; one "Last updated" line under the title; 17 px body. | S | no |
| L03 | medium | Support is one email address. No search, no questions, no status, no link from the app's errors to an answer ([seen] `support_laptop_light.jpg`). | Apple's support is a product. Ours is a mailto. | A short help page: the eight most likely questions (credits, failed video, delete, languages, sharing), then contact. | M | answers approved |
| L04 | medium | The terms have no clause for the Experimental (Cartoon) feature and still describe the library as "My media" with photos only ([code] helper notes). | The owner asked for the clause (memory: cartoon is experimental). | Legal update. | S | legal review |
| L05 | low | The 404 page is bilingual on one screen with two headings, links as plain underlined text, no header ([seen] `404_iphone15_light.jpg`). It returns a real 404. | Works; plain. | One language (from the path), the site header, one pill button. | S | no |
| L06 | low | Page titles use three separators ("—", "·", "|"). | Small inconsistency in tabs and search results. | "Page · VideoMK" everywhere. | S | no |

### 5.7 Consistency with the phone apps

| Id | Sev | Finding | Fix | Effort |
|---|---|---|---|---|
| C01 | high | Sign-in: apps are full-screen footage with Apple, Google and "Use email"; web is a card with Google and "Continue with email" (J07, J04). | As J07. | M |
| C02 | high | Making: apps show scene tiles and narration; web shows step names (J09). | As J09. | M |
| C03 | medium | Words that differ: "Details" (web) / "Info" (apps); "Your videos" page title in English against "Videos"; "Add" / "Add photos"; "Welcome, Returned, Bought" / "Welcome credits, Returned credits"; delete word "DELETE" (web, Android) / "ELIMINAR" (iPhone Spanish); "about two hours" / "about an hour or two"; "Opiniones" (web) / "Comentarios" (apps). | One glossary, checked by a test across the three catalogues. | S |
| C04 | medium | Old vocabulary still shipped on web: "Back to Generations", "There was a problem starting your generation". | Replace. | S |
| C05 | low | Web player page could not be compared with a real video (section 9). From the empty state: the right column and "Make another" chips match the apps. | Re-check after J01. | S |

## 6. Top 25 by impact over effort

| # | Id | What | Effort |
|---|---|---|---|
| 1 | H01 | Remove the false credit promise from the home page and FAQ | S |
| 2 | P01 | Make the sidebar and the Credits page say the same thing about the next free credit | S |
| 3 | H02 | Redeploy the marketing site from `main` | S |
| 4 | J01 | Find why the example-chip video fails at planning on QA | lead |
| 5 | J02 | "Try again" on the failure card | S |
| 6 | H05 | Phone menu on the marketing site | S |
| 7 | H03 | Motion layer: reveals, typed prompt, scroll-linked hero | M |
| 8 | H04 | Rebuild "For every screen", the steps and the features around real video and real screens | M |
| 9 | H06 | Store badges in the hero and the last band | S |
| 10 | S01 | Spanish hero sample | S |
| 11 | J08 | Remove the layout shift on sign-in | S |
| 12 | W01 | Branded share page | M |
| 13 | H15 | Fixed glass header with the call to action | S |
| 14 | J07 | Sign-in with footage (two columns on desktop) | M |
| 15 | J09 | Making with scene tiles and narration, no step names | M |
| 16 | H07 | Plan band on the home page | M |
| 17 | P03 | Plans screen: real cards with "Coming soon" | M |
| 18 | J17 | One centred content width in the app | S |
| 19 | H11, H12, H13, J12 | Copy corrections (one flow, Apple, Max-only limits, "on us") | S |
| 20 | H08 | Sharp hero video (1080p, and 720p for phones) | M |
| 21 | J03 | Tighten the managed-login theme | M |
| 22 | H16 | One type scale and two radii; delete the first generation of `marketing.css` | M |
| 23 | S02, S03 | Spanish copy pass | S |
| 24 | J14, J16 | Signed-out message; not-found state; "Back to Videos" | S |
| 25 | H20 | Cache headers, `www` redirect, CSP on the marketing host | M |

## 7. What makes Apple's pages feel that way, in reproducible terms

| Apple does | Measured or seen | Can VideoMK do it with its own material? |
|---|---|---|
| One idea per band: a two to five word title, one line under it, one or two pill buttons, one large picture | Home: every band is title 56 px, line 21 to 28 px, two buttons, picture | Yes. We have one idea per feature and real videos to show. |
| The picture is the band: product on a plain ground, edge to edge, 2x sharp | Images 2,524 to 3,008 px wide for 1,262 px slots | Partly. Our "product shot" is a video and a screen capture. Needs 1080p samples and clean captures in device frames. No photography needed. |
| Air: 144 px above and below a band on desktop, 112 px on phones | Computed padding | Yes. Change two tokens. |
| Two weights (400, 600), display cut above 20 px with near-zero tracking, 17 px body | 4.3 | Yes on Apple devices (the system font is SF). On Windows and Android the system font is Segoe or Roboto: acceptable, or ship Inter (variable, about 100 KB) for identical display type everywhere. Owner decision. |
| A full middle of the type scale (40, 28, 24, 21 px) | 4.3 | Yes. |
| Two radii (28 px cards, pill buttons) and almost no shadows: grounds change colour instead (`#f5f5f7` against white) | Computed | Yes. We already alternate grounds. |
| Content enters: fade and a short rise as each band reaches the screen, once | Frame sequences | Yes. 20 lines of script and CSS (prototype). |
| Sticky, scroll-linked scenes on product pages | 13 sticky scenes on /iphone | Yes, one or two: the hero (prompt becomes video) and "any shape" (one video changing shape). More would be imitation. |
| Hover and press feedback on every card and button, 0.24 to 0.32 s | 656 elements with transitions | Yes. |
| Restraint: one accent colour (blue links), black, white, grey | Computed | Yes: our rule already is one accent. Use the gradient less (today: headline, button, four rectangles, three icon tiles, pricing button, final band). |
| A global bar that stays, 44 px, translucent | Seen | Yes. |
| A footer that is a site map | Seen | Yes, at our size (four short columns). |
| Cannot reproduce: industrial-design photography, a product family, a film budget, a proprietary typeface on every platform | | No, and we should not try. Our equivalent is the videos themselves: they must be the best-looking thing on the page. |

## 8. Target design direction (one page)

**Idea:** the page is a demonstration, not a brochure. Every band shows a real video or a real screen doing the thing the title says. The interface stays neutral; the videos carry the colour.

### 8.1 Type (marketing scale; add as tokens, remove raw sizes)

| Role | Desktop | Phone | Weight | Line | Tracking |
|---|---|---|---|---|---|
| Hero | 96 px (clamp 44 to 96, 7.2 vw) | 44 px | 700 | 1.04 | -0.036 em |
| Section title | 64 px (clamp 32 to 64) | 32 px | 700 | 1.06 | -0.03 em |
| Band title (inside cards) | 40 px | 28 px | 600 | 1.10 | -0.02 em |
| Card title | 28 px | 22 px | 600 | 1.14 | -0.015 em |
| Lead | 24 px | 19 px | 400 | 1.38 | -0.012 em |
| Body | 17 px | 17 px | 400 | 1.47 | 0 |
| Caption | 14 px | 14 px | 400 | 1.43 | 0 |
| Eyebrow | 14 px, uppercase off: sentence case, primary colour | 14 px | 600 | 1.3 | 0 |

Weights 400, 600, 700 only (700 for the two display sizes). The brand documents stay as they are: this is the design bar's "Web display" row with the missing middle added. One departure from the bar to record: body 17 px on marketing (the bar's table says 17; the token is 16).

### 8.2 Colour, space, shape

- Colour: tokens unchanged. Gradient only on (1) the second line of the hero, (2) the one primary button, (3) the final band. Everything else neutral. Light headline gradient ends at a darker cyan (H14).
- Grounds: page `--background`, alternate bands `--surface` (white) instead of a tint, so cards can sit on either.
- Space: section padding 144 px desktop, 112 px tablet, 88 px phone; content width 1,120 px; gutter 22 px phone, 64 px desktop; 20 px between cards.
- Shape: 28 px cards, 36 px hero media, pill buttons, 14 px small thumbnails. Nothing else.
- Shadow: one (`--elev-3`) for media and floating things; cards have none.

### 8.3 Motion principles (numbers)

| Use | Duration | Curve | Detail |
|---|---|---|---|
| Press | 120 ms | `cubic-bezier(.2,.8,.2,1)` | scale 0.97 |
| Hover on cards and media | 240 ms | `cubic-bezier(.2,.8,.2,1)` | scale 1.02, no shadow change |
| Menus, sheets, FAQ | 320 ms | `cubic-bezier(.4,0,.2,1)` | height and opacity |
| Band reveal | 600 ms | `cubic-bezier(.2,.8,.2,1)` | opacity 0 to 1, rise 24 px, children 80 ms apart, once, at 25 % in view |
| Typed prompt | 38 ms a character, starts 400 ms after load | linear steps | once; caret blinks 1 s |
| Hero scrub | linked to scroll over 160 vh | ease-out cubic on progress | video scales from 62 % to full bleed, radius 36 to 0, copy fades in the first 35 %, the sentence fades in the last 20 % |
| Colour or theme change | 800 ms | `cubic-bezier(.42,0,.58,1)` | only for large grounds |

Rules: only `transform` and `opacity` animate; nothing loops except the caret and the live ring; nothing moves text while it is being read; at most two scroll-linked scenes on a page; reduced motion gets the static layout, 120 ms fades and no autoplay (already our rule). Budget: under 3 KB of script.

### 8.4 Hero concept

```
┌──────────────────────────────────────────────────────────────┐
│ VideoMK        Gallery  How it works  Pricing  Sign in [Create]│  52 px glass bar, fixed
│                                                                │
│                       Describe it.                             │  96 px
│                      Get the video.                            │  gradient line
│          One sentence becomes a narrated video.                │  24 px, one line
│      ( How a forest breathes|                  [ Create ] )    │  the prompt types itself
│        Free to start. No card.    [App Store] [Google Play]    │
│     ┌──────────────────────────────────────────────────┐      │
│     │        the video that sentence made, playing      │      │  62 % wide at rest
│     └──────────────────────────────────────────────────┘      │
└──────────────────────────────────────────────────────────────┘
        scroll: the video grows to fill the screen, the copy
        lifts away, then one line appears over it:
        "A calm explainer about how a forest breathes."
        That sentence made this video.
```

The sentence in the field and the video are the same pair, so the page shows cause and effect in the first two seconds. Phones: same order, the video is full width, the scrub is shorter (120 vh).

### 8.5 Prototype

`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r304_audit/proto/index.html` (open in a browser; it loads the public sample videos from videomk.com). It shows the fixed glass bar, the typed prompt, the scroll-linked hero, band reveals, the "any shape" row with real videos and the three steps as 28 px cards, with a reduced-motion version. Measured: 0 frames over 34 ms of 362 on a laptop. It is a motion proof, not a finished design. Frames: `motion/proto-home_scroll_laptop.jpg`.

### 8.6 Page by page

| Page | Change |
|---|---|
| Home | Bands in this order: hero (8.4); "Any shape" (the real samples in their shapes, each with its sentence); "Your photos and videos" (a real Create screen with media attached, in a device frame, and the video it made); "Watch it being made" (the Making strip, recorded); "Change anything" (the editor, one scene); languages and voices (two short audio samples); plans (three cards); questions; final band with store badges; site-map footer. |
| Sign-in | Footage and prompt on the left (desktop) or behind (phone); buttons in the HTML; signed-out reason line. |
| Create | Keep. Draft kept on reload; chips shared with the apps; "about 6 min" beside a "We will tell you" line. |
| Videos | Making card with scene tiles and narration; failure card with "Try again"; centred width. |
| Credits and Plans | One number, one plain sentence about the next credit, plan cards (name, price, three lines, one button), honest "Coming soon". |
| Settings | 44 px controls; "VideoMK" label; Settings out of the tab bar (as the apps). |
| Share page | Lockup, dark stage, display title, one pill call to action. |
| Legal and support | 17 px body, company block at the end, real help questions. |
| 404 and app not-found | Header, one language, one button. |

### 8.7 Components to add to the ui-kit (Astro side, with React twins where the app needs them)

Section header (eyebrow, title, lead); media band (video or capture with caption and prompt); device frame (phone, browser); feature card (28 px); plan card and plan row; segmented control (the Plans one has no styles); store badge pair; fact strip; FAQ item; site header with phone menu sheet; site-map footer; reveal wrapper (`data-reveal`, stagger); sticky scene; prompt field with typed placeholder; toast and banner (offline, signed out); error state with retry; not-found state. Existing kit components to adopt in the app: Button (162 raw `<button>` against 22 kit uses), Chip, Tabs, Toast.

## 9. Build plan

### Sprint 1 (one week): the visible jump and the trust fixes

| Item | Ids | Effort |
|---|---|---|
| Truthful numbers everywhere (home, FAQ, sidebar, "How credits work"), then redeploy marketing | H01, H02, P01, P05, H11, H12, H13, J12 | S |
| First-video failure: back-end fix (lead), "Try again" on the card | J01, J02 | lead + S |
| Marketing type scale, spacing and two radii as tokens; delete the old generation of `marketing.css` | H16 | M |
| Hero: fixed glass bar, typed prompt, scroll-linked video, sharp 1080p sample | H03, H15, H08 | M |
| Band reveals and hover and press feedback across the page | H03 | S |
| Phone menu; store badges; footer columns | H05, H06, H17 | S |
| "Any shape" band with the real samples and their sentences; Spanish hero sample | H04 (part), H09, S01 | M |
| Sign-in layout shift | J08 | S |
| Small accessibility fixes (landmark labels, table focus, sidebar contrast, gradient end) | H19, L01, H14, 4.4 | S |

### Sprint 2: the journey

| Item | Ids | Effort |
|---|---|---|
| Remaining home bands with real captures in device frames; fact strip; plan band | H04, H10, H07 | L |
| Sign-in with footage; managed-login theme tightened; Apple decision | J07, J03, J04 | M |
| Making with scene tiles and narration (web) | J09, C02 | M |
| Plans and payment-return screens designed, styled and deployed | P02, P03, P04, P06 | M |
| Branded share page; share link on in production | W01, W02, W03 | M |
| App shell: centred width, two tabs, shared chips, glossary test | J17, J18, J13, C03, C04 | M |
| Spanish copy pass | S02, S03 | S |

### Sprint 3: depth and polish

| Item | Ids | Effort |
|---|---|---|
| Own email sign-in form and branded Cognito emails | J03 (long), J05, J06 | L |
| Offline banner, signed-out message, retry on every error, not-found states, draft kept | J14, J15, J16, J11 | M |
| Help page with real answers; legal layout and the Experimental clause | L02, L03, L04 | M |
| Marketing hosting: cache headers, `www` redirect, CSP | H20 | M |
| Second scroll-linked scene ("one video, any shape"), page transitions inside the app | H03 | M |
| ui-kit adoption in the app; remove `/questions`; 44 px targets | J19, J21, 8.7 | L |
| Re-audit with the same scripts and re-score | all | S |

Expected score after sprint 1: about 7.2 (motion 2 to 6, imagery 4.5 to 6, trust 5.5 to 8, navigation 5 to 7). After sprint 3: about 8.3. The last point to Apple is imagery and film, which is a content budget, not a build.

## 10. What I could not test or measure

- **A finished video, the player and the watch page with a real video, and a live share link**: the one allowed video failed on QA (J01) and the rules forbid a retry. The watch page was seen only in its empty state; the share page was rendered from its template with a public sample.
- **The emails Cognito sends**: the throwaway user was created without mail. Read from the configuration only.
- **Sign-up through the hosted page to the end, the verification code screen, Google and Apple sign-in**: would need a real mailbox or a real account. Seen: sign-in, wrong password, empty submit, weak password on sign-up, forgot password, Spanish.
- **The published app with a signed-in user** (it points at the old back end; not touched). All signed-in screens are from `main` on a local development server, so their performance was not scored.
- **INP and real-user data**: lab only. No field data exists (no analytics, by design).
- **Screen readers**: the accessibility tree, axe and a keyboard walk were used; VoiceOver and TalkBack were not run.
- **Safari and Firefox**: everything was captured in Chrome with phone and tablet emulation. Real iOS Safari behaviour (autoplay, the dictation button, `backdrop-filter`) was not checked.
- **Phone apps**: compared from the screenshots in `docs/design_bar/android` and `docs/design_bar/ios` and from the string catalogues; no build was run.
- **Payments**: off. Screens seen in their "off" state only.
- **Apple's scores** for design dimensions are judgement; its performance, accessibility and SEO numbers are measured.

## 11. Method

- Browser: Chrome (stable) driven by Playwright from the scratch folder; one browser at a time. Devices: iPhone 15 (393x852 @3x), iPhone SE (375x667), Pixel 8 (412x915), iPad portrait and landscape (820x1180, 1180x820), laptop 1440x900, desktop 1920x1080, ultrawide 2560x1080; light and dark; reduced motion on and off; 320 px reflow; 200 % zoom (720x450 @2x) and 200 % text.
- Lighthouse 12 (mobile: slow 4G and 4x CPU; desktop preset) on 7 VideoMK pages and 4 Apple pages. axe-core (WCAG 2.0 to 2.2 A and AA, best practice) on 5 public pages and 12 app pages in light and dark.
- Computed-style crawl (type, radii, shadows, transitions), font actually rendered, tab walk with focus-ring check, tap-target scan, scripted scroll with frame timing.
- Signed-in screens: `main` run locally against QA with a throwaway Cognito user (created without email, deleted afterwards; no password or token printed or stored after the run).
- Two helper reviews of the code and strings (cross-platform words, Spanish, design-system drift, hosting, Cognito, share page).
- Spend: one Create request on QA that failed at planning and was not charged (`charged: false`; the record carries no cost fields; the planning call is estimated at under USD 0.10). No other paid call. Cap USD 1.00.
- Clean-up: the Cognito user is deleted. Its failed video record and wallet rows on QA were not removed (no deletion run was triggered).
