# Web: a free account that cannot create (R443)

Owner, 3 Dec 2026, three screenshots of production: Create for a free account showed a lock icon and "Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan. Free plan · Paid plans are coming soon."; the Videos page offered "Make my first video", which led to that lock; the sidebar said "No credits left / 30 free credits on December 10". Instruction: free accounts need proof of a real device, which only the phone apps can give; be CLEAR with the users, tell them to try on their mobile, and on the web show the plans page.

Tracker row: `R443w` (R443 was taken by R436b; the merge script drops a duplicate id).

## Why the lock exists (unchanged)

Production runs `require_device_proof` on. A free account's credits can only be spent from a phone that has passed device proof (iOS App Attest; Android Play Integrity is off). On the web the server answers `free.reason = "app_only"` and refuses generate (`device_not_verified` / `free_not_available`). Nothing on the server changed in this work.

## What each state shows

| State | Screen |
|---|---|
| Free account, web, `app_only`, no store live (production today) | Headline "Your free videos are made in the app". One sentence: "To keep free videos fair for everyone, free accounts create on a phone." Then "Open VideoMK on your phone and sign in with the same account." Credits in plain words: "You have 0 credits now. You get 30 free credits on December 10." (date from the wallet's `next_daily_at`, localised). Buttons: **See plans** (primary), link "Watch videos made with VideoMK" (jumps to the showcase below, or the site's gallery when the showcase did not load). The showcase of videos follows. |
| Same, one or both stores live | The same, plus the official badge of each live store (App Store first, 48 px tall, clear space, localised artwork) and a QR code on screens 768 px and wider. The QR opens the store page when one store is live, the site's home (which shows both badges) when both are. "Then sign in with the same account." See plans becomes the secondary button. |
| Same, a store is live but its official artwork was not supplied | A plain text button ("Open the App Store") instead of a badge. Never a home-made badge. |
| Free account that has its 30 welcome credits but cannot spend them on the web | Locked too (before this work it met a form the server then refused). "You have 30 credits now." |
| Free, locked for another reason (`used`, `monthly_cap`, `paused`, `off`, `not_available`) | A headline that fits ("Your free videos are used up for now", "Free videos are paused for now", "Free videos aren't available right now") and the server's own sentence; no app block; See plans and the gallery. |
| Paid, unlimited, or free with credits it can spend | Nothing changes: the Create form. |
| Videos page, no videos, locked account | The same headline, sentence, app block, credits line and See plans, instead of "Make my first video". The button stays for accounts that can create, and is not shown until the wallet is read (no flash). |
| Sidebar card, free, nothing to spend | Line 1 "0 credits", line 2 "30 free on Dec 10 · See plans"; the card opens the plans page. Without a refill date: "See plans". Other accounts keep the earlier card ("No credits left" for a paid plan). |
| Credits page | "See plans" is always a link to the plans page (the disabled "Coming soon" button is gone). |

Every way into Create (header "New video", the round button in the rail, "Make another", template starts, editor and media links, links from the site) goes to `/new`, and `/new` draws this screen whenever `createLock` says so (a test pins each link and the one `if (gate) return <CreateLocked …/>`). Nothing is a silent lock.

## The plans page (`/wallet/plans`, existed since R279)

* Web switch on (`purchases.web` true, pay address set): the checkout page as before, with one added line "You can subscribe here on the web."
* Web switch off (production today): Free, Pro and Max side by side from 48 rem, stacked below, with the numbers the server sends: price (`price_usd.monthly`: USD 20 and 100), credits a month (`limits.credits_per_month`, already in the ledger unit, so 300 and 2000 at `credit_scale` 10; a test shows 30 and 200 at scale 1), longest video, top resolution. Free: the wallet's `next_free_credits` a week (the generated plan facts when the wallet has none). The state line says plainly: "Paid plans are opening soon. Nothing is on sale yet, so nothing can be charged. Until then, a free account makes its videos in the VideoMK app, with its free credits." Pro and Max carry "Opening soon".
* Stores selling but not the web (`purchases.apple` or `google` true, `web` false): "Paid plans are bought in the VideoMK app, not on the web." and "In the VideoMK app" on the cards.
* No checkout button, no "get notified": there is no notify mechanism, so none is shown. No date is promised: the server has none.

## What depends on what

| Thing | Depends on | Today (production) |
|---|---|---|
| Store badge | `PUBLIC_APP_STORE_URL` / `PUBLIC_PLAY_STORE_URL` at build (only `apps.apple.com` / `play.google.com` accepted) and the official artwork in `frontend/public/badges/` (`app-store-{en,es}.svg`, `google-play-{en,es}.png`; `astro.config.mjs` lists the folder at build as `__BADGE_FILES__`) | not set, no artwork: no badge |
| QR code | at least one live store; drawn in the browser by `lib/qr.ts` (no library, no service) | none |
| TestFlight / early access line | no such link exists in config, so not built; the plain "Open VideoMK on your phone…" line is shown | n/a |
| Plans "Available on the web" | server `purchases.web` (knob `purchases_web_on` plus `pay_api_base`, Stripe stack) | off: "Opening soon" |
| Plans "In the VideoMK app" | server `purchases.apple` / `google` | off |
| The date of the free credits | wallet `next_daily_at` and `next_free_credits` | from the server |

To turn the store block on later: set the two `PUBLIC_*_STORE_URL` values, drop the four official badge files into `frontend/public/badges/`, rebuild. A store link without artwork does not stop the app build (the marketing page's `StoreBadges.astro` already stops a production build in that case); the app shows a text button.

## What changed

* `frontend/src/components/app/CreateLocked.tsx` (rewrite: `LockedView`, `LockedEmpty`, `creditsStatus`, `lockHeadKey`), `GetTheApp.tsx` (badges, QR, plain line), `useCreateGate.ts`, `components/QrCode.tsx`, `lib/qr.ts`.
* `lib/stores.ts` (`liveStores`, `badgeFile`, `appDownloadUrl`), `astro.config.mjs` (`__BADGE_FILES__`).
* `lib/plan.ts` (`createLock`: for `app_only` the server's `free.credits_left` are not spendable here; an older server without the count keeps the old rule), `lib/pay.ts` (`catalog`, `channels`), `components/PlansPage.tsx` (`PlansOverview`), `components/WalletPage.tsx`, `lib/credits.ts` (`railCard`), `layouts/AppLayout.astro`, `components/app/VideosPage.tsx`, `Composer.tsx` (passes the wallet), styles `app-b.css`, `app.css`, catalogue keys in `app-create`, `app-player`, `common` (EN and ES).

## Tests

* vitest: `createLocked.test.tsx` (29: no store, one store, both, no artwork, ES, credits line, other reasons, showcase, lock rule, Videos empty state, every link into Create, store helpers, words, 14 px), `plansOverview.test.tsx` (9), `credits.test.ts` (6), `qr.test.ts` (6), `payUi.test.tsx` (wallet link). Whole frontend suite: 1498 pass, 1 fails, and it failed before this work (`catalog.test.ts` "app-player: every key starts with a segment the area owns": `share.title`, R349, `share` is not in `areas.json`).
* QR against a real decoder: `frontend/scripts/check-qr.py` (OpenCV). 12 matrices from version 1 to 14: 10 decode. Two fail: a 170-byte and a 320-byte string made of one repeated letter (version 9 and 13), which OpenCV's detector refuses; random text of the same sizes decodes at versions 11, 12, 13 and 14. The page encodes only a short address (version 2 to 5). The QR as the browser draws it (light and dark, 1440 px) decodes to the site address.
* Playwright, installed Chrome, every API call mocked with invented data (`frontend/scripts/check-web-locked.mjs`, USD 0): 85 checks without stores (locked Create, Videos empty state, plans, rail card at 390x844 and 1440x900, light and dark; Spanish; free with 30 credits; paid account unchanged; web-purchases-on) and 44 checks with both stores live (badges, QR visible only on wide screens, badge at least 40 px). No horizontal scroll, text 14 px or more, no page errors. Screenshots (not committed): scratchpad `web_locked_r443/`. The "stores live" run used temporary placeholder badge files (labelled TEST ART), removed afterwards and never committed.

## Open for the owner

1. Publish the apps, then give the store URLs and the official badge files (the screen then shows the badges and the QR by itself).
2. Whether to add an early-access or TestFlight link to config: if yes, the no-store line can link to it.
3. Plans: "Opening soon" stays until `purchases_web_on` (and the pay stack) or the store purchases go live.
4. Spend: USD 0. No deploy, no prod knob changed, not published to app.videomk.com.

## R445 (3 Dec 2026): the apps are coming soon, not "open VideoMK on your phone"

Owner: web payments stay OFF for now; plans will be sold in the iOS and Android apps (Apple IAP, Google Play Billing) later. No app is public yet (Android in Google Play review, iOS TestFlight only), so the web must not tell anyone to download or open something that does not exist. This section replaces the "no store live" rows above; every other row (stores live, other lock reasons, paid accounts) is unchanged.

| State | Create / Videos (locked free account) | Plans page (`/wallet/plans`, web off) |
|---|---|---|
| No store flag (production today) | Headline "Free videos will be made in the app". Body "The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there." Credits line ("You have 0 credits now. You get 30 free credits on December 10.") and **See plans** (primary), gallery link. No badge, no QR, no "sign in on your phone", no date. | "Plans will be available in the app when it launches" plus the same sentence and "Nothing is on sale yet, so nothing can be charged." Free card: "Free videos will be made in the VideoMK app, coming soon."; Pro and Max: "In the app, when it launches". |
| One or both stores live (flags set) | Headline "Get the VideoMK app", badge of each live store (official artwork, else a text button), QR on wide screens, "Then sign in with the same account." | "Plans will open in the app" and "Get the VideoMK app to make your free videos. ..." with the same badges/QR; cards say "In the VideoMK app". |
| Apps selling (`purchases.apple/google` true, web off) | unchanged | "Paid plans are bought in the VideoMK app, not on the web." |
| Server web switch on | unchanged | checkout page |

The switch is automatic: `PUBLIC_APP_STORE_URL` / `PUBLIC_PLAY_STORE_URL` (only `apps.apple.com` / `play.google.com` URLs count) read by `lib/stores.ts`, plus the files in `frontend/public/badges/`. Nobody edits copy when a store goes live. Files: `CreateLocked.tsx` (`lockHeadKey(reason, storeLive)`, `lockWhyKey`), `GetTheApp.tsx` (draws nothing without a store), `PlansPage.tsx` (`PlansOverview` takes the stores, also shows `GetTheApp`), catalogue keys `create.locked_head_soon/why_soon/head_app/why`, `wallet.cmp_*` (EN and ES); `create.locked_open_phone` is deleted. The credits page, the sidebar chip ("0 credits / 30 free on Dec 10 · See plans") and the marketing pages already said nothing about an app without a store.

No checkout while `purchases_web_on` is off (production): `parsePlanView` makes `webOn` false unless the server says `purchases.web` AND sends the pay address, the only code that starts a checkout is `PlansPage.tsx` / `lib/pay.ts` (a test walks `src/` and pins that), and the off states render no button, input, form or payment link.

Tests (all new or updated, vitest, no network): `webAppsComing.test.tsx` (24: no store, iOS only, Play only, both, ES, invalid URL ignored, plans states, apps selling, no checkout in every off state, legal says "not on sale yet", no leftover "open VideoMK on your phone"), `createLocked.test.tsx`, `plansOverview.test.tsx`. `frontend/scripts/check-web-locked.mjs` (Playwright, mocked API): 97 checks without stores, 92 with both stores, 390x844 and 1440x900, light and dark, EN and ES. Screenshots (not committed): scratchpad `web_apps_coming_r445/`. The "stores" run used temporary placeholder badge files (removed). The one failing frontend test (`catalog.test.ts`, `share.title`) is older than this work.

Legal pages: Terms, Privacy, Refunds and the delete page already say "not on sale yet" in both languages and describe the web checkout only as "from the day it is" (no contradiction found, no legal text changed). For counsel: they describe a website checkout, a "Plan page of the website", withdrawal buttons and Stripe as a processor; if web payments may never open, those parts and the "Purchases on our website" refund section may be shortened later. Not changed.

Not changed (server side, flag for the lead): `plan.free.app_only` ("Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan.") and `lv.err.free_app_only` ("Free credits are used in the VideoMK app. ...") in `backend/lambdas/common/i18n.py` still say the app exists. The app screen no longer shows the first one, but `lv.err.free_app_only` can show if generate is refused on the web. A backend text change needs a deploy: the lead decides. Spend USD 0, no deploy, no knob changed.
