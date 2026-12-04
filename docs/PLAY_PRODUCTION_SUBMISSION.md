# Google Play production submission: paste-ready checklist (3 Dec 2026)

Package `com.videomk.app`, company Agilegency Ltd. Scope: what the owner enters in Play Console to put the PRODUCTION build into review. No secret is in this file.
Built from the code on `main` (`c0c911a1`), the merged release manifest of the production bundle, the live legal pages, and `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` (R281), which this page
corrects where the app has changed since (section 4 lists the corrections). "Verify wording in the console" means Google may have reworded the question.

## 0. State of the build

| Item | Value |
|---|---|
| Bundle | production release bundle, versionCode **483909**, versionName 0.1.0, built from `origin/main` `c0c911a1`, signed with the upload key (certificate SHA1 `29:D5:E6:37:...`, same as every earlier upload) |
| Backend values compiled in | API `https://backend.videomk.com`, sign-in `https://login.videomk.com`, mobile client `4hckfrknlafnljjl5keojcmv3c`, share API `https://guj450121i.execute-api.eu-west-1.amazonaws.com`. The dex holds these four and no QA host |
| Create v2 (templates, Polish my voice, Soften skin) | **ON in this bundle** (`-PvmkCreateV2=true`). `main`'s release default is OFF, so a plain release build would hide them. The owner wants them live, so the production bundle is built with the flag |
| Play state | A **draft** release exists on the **Production** track with 483909 (status `draft`, name `0.1.0`, no release notes, never submitted). The internal track still holds only 483894 (the QA build). No other track has a build |
| Reviewer account | `review-google@videomk.com` on prod, Max plan, 30 credits, no unlimited flag. Password only in the scratchpad file `prod_review_creds.json` (mode 600), copy it when you paste section 2 |

**Hard dependency, read before pressing "Send for review":** the production app signs in through `https://login.videomk.com` and talks to `https://backend.videomk.com`. Today those two names still point at the OLD system.
Until the login/backend DNS cut-over (`scratchpad/login_cutover.sh`, about 30 minutes, needs the owner's word) is done and verified, the production app cannot sign in and Google's reviewer would see a broken app.
Do the cut-over first, check sign-in on a phone, then send for review. Google sign-in additionally needs the Google OAuth and Apple console entries for `login.videomk.com` (owner consoles).

## 1. Exact order of console clicks

Play Console, app VideoMK. Items marked (owner) cannot be done through the API.

1. (owner) Dashboard: complete every "Set up your app" task in sections 2 to 6 below; each is under Policy and programs > App content or Store presence.
2. App content, in this order: Privacy policy (section 6) > App access (section 2) > Ads (No) > Content rating (section 5) > Target audience and content (section 5) > Data safety (section 3) > Government apps (No) > Financial features (No) > Health (No) > Foreground service permissions (section 9) > Account deletion (section 6) > AI-generated content / user-generated content if shown (section 5).
3. Store presence > Main store listing: app name, short and full description in English (en-US) and Spanish (es-ES and es-419), icon, feature graphic, phone screenshots (section 8), category, contact details (section 7).
   Optional shortcut: `docs/brand/store/play/publish_listing.sh <key> check` then without `check` sends the texts and images through the API, but the key needs "Manage store presence", which it does not have today. By hand is fine.
4. Store presence > Store settings: category **Video Players & Editors** (or Productivity: verify in console), tags, contact email `hello@videomk.com`, website `https://videomk.com`.
5. Monetize > Products: nothing to create now (purchases are off). Set the app **Free**. (Payments profile is only needed when subscriptions go on sale.)
6. Release > Publishing overview > turn **Managed publishing ON** (section 10).
7. Release > Production > Countries/regions: choose countries (all, unless the lawyer says otherwise).
8. Release > Production > open the existing **draft** release 483909 > add release notes (section 7) > Save > Next > fix any warnings > **Send changes for review** (only now; the bundle upload itself is already done).
9. (owner) After approval: Publishing overview > **Publish changes** at the moment you choose (managed publishing). Choose a staged rollout (about 20 percent) if the console offers it.

If the console refuses step 8 because the app is not yet ready (missing declarations), it will list exactly what is missing; the draft and the bundle stay.

## 2. App access (Play Console: App access > "All or some functionality is restricted" > Add instructions)

Fill the password from the scratchpad file. Run `review_account.py status --stage prod --store google` before sending: it must say sign-in ok and 30 credits.

----8<----
All of the app needs a sign-in.
1. Open the app and tap "Use email". (If your build shows one button, "Sign in or create account", tap that.) A sign-in page opens.
2. Email address: review-google@videomk.com
3. Password: <PASSWORD>
Tap "Sign in". Please do not use "Create an account" or "Forgot your password?": this account has no mailbox, and nothing is sent by email.
This is a normal account on our top plan (Max), so every feature is unlocked: 4K, videos up to 12 minutes, premium looks, templates, custom watermark, priority queue. It is not an unlimited account. It has 30 credits, enough for about three short videos.
To test: tap the round "New video" button at the bottom right, type "A short video about how rainbows form", tap "Create". The first time you are asked to agree to AI data use: tap "Agree and continue". Your first video is a 30 second sketch and is ready in about 4 minutes; it appears in the Videos tab.
Templates: in Create tap "Start from a template", pick one, write your idea, tap "Use this template", then Create.
Report a video: open a finished video, tap the "More" button (three dots), tap "Report this video".
Delete the account: tap the round button at the top right with the letter R (Settings), then "Delete my account...", type DELETE and tap "Delete my account". You may be asked to sign in again first, with the same email and password.
No two-factor step, no phone number, no one-time code is needed.
----8<----

"Any other information" (500 characters at most):

----8<----
The sign-in is a normal customer account on our top plan (Max): it has every paid feature (4K, videos up to 12 minutes, premium looks, templates, custom watermark, priority queue) with 30 credits, so nothing is locked. It is not an unlimited or staff account. No mailbox, 2FA, phone number or code is needed; password reset by email is not available for it. Google and Apple sign-in buttons need a Google or Apple account of the reviewer.
----8<----

Notes for whoever checks this against the app: sample videos are NOT pre-made on prod (spend rule); the first video is the 30 s "first video" policy (sketch look, no web research); credits shown in the app are the ledger divided by 10 (prod `credit_scale` 10).

## 3. Data safety form (Policy and programs > App content > Data safety)

Verified against: merged release manifest of 483909, `frontend/src/data/legal/privacy.ts` (the published privacy policy), `backend` processors, and the Android source. **Corrections to the 30 Nov package: Name is no longer collected (R302, the app asks Google and Apple for the email only); precise location now includes the place of videos and comes only from the photo or video file with the new permission ACCESS_MEDIA_LOCATION; documents (docx, txt, md, rtf, PDF) are accepted as scripts since R408; no push, no Firebase, no analytics or crash SDK exists in the Android app.**

Top questions:

| Question | Answer |
|---|---|
| Does the app collect or share any of the required user data types? | Yes |
| Is all user data encrypted in transit? | Yes (HTTPS only, cleartext off) |
| Can users request data deletion? | Yes. In the app: Settings > Delete my account. URL for the form: `https://videomk.com/delete-account` (live, section 6) |
| Committed to the Play Families Policy? | No (not a Families app) |
| Independent security review | No |

Per data type ("Shared" is No unless stated: AWS, Amazon Bedrock/Polly/Transcribe and OpenAI act as our service providers and Google excludes them from "sharing"):

| Data type | Collected | Shared | Required or optional | Purposes |
|---|---|---|---|---|
| Location > Approximate location | No | | | |
| Location > **Precise location** | Yes | No | Optional | App functionality. Source: the place stored in a picked photo or video (rounded to 2 decimals, about 1 km); no location permission is requested, no live location. Only after the person agrees on first use |
| Personal info > **Email address** | Yes | No | Required | Account management |
| Personal info > Name | **No** | | | Not collected since R302 |
| Personal info > **User IDs** | Yes | No | Required | App functionality, Account management |
| Financial info (all) | No | | | Purchases are dark; Google handles payment if they go on. Change to "Purchase history: Yes" the day Play Billing is switched on |
| Health and fitness, Messages, Calendar, Contacts | No | | | |
| Photos and videos > **Photos** | Yes | No | Optional | App functionality |
| Photos and videos > **Videos** | Yes | No | Optional | App functionality |
| Audio > **Voice or sound recordings** | Yes | No | Optional | App functionality (Better dictation clip; sound of a video you choose to use). Recording is not stored by us |
| Audio > Music files, other audio | No | | | |
| Files and docs > **Files and docs** | Yes | No | Optional | App functionality (decks and documents the person picks) |
| App activity > **In-app search history** | Yes | No | Optional | App functionality (My media searches) |
| App activity > **Other user-generated content** | Yes | **Yes** (Tavily gets a short web-search query of up to 200 characters derived from the topic; its own policy applies) | Optional | App functionality |
| App activity > **Other actions** | Yes | No | Required | Analytics ("use ratings" per account) |
| App info and performance > **Diagnostics** | Yes | No | Required | App functionality (14-day technical and error logs with account id and IP) |
| App info and performance > Crash logs | No | | | No crash SDK; Android vitals are Google's |
| Device or other IDs | No | | | The server can check a device key, but the Android app sends none today (no Play Integrity call). Change to Yes (Fraud prevention) the day it ships |
| Web browsing, Installed apps, Calendar | No | | | |

Third parties named in the privacy policy that receive data (all declared above or excluded as service providers): Amazon Web Services (Bedrock models incl. a Cohere embedding model, Polly, Transcribe, S3, Cognito, DynamoDB), OpenAI (safety checks on pictures from videos; speech to text for Better dictation and short clip sound), Google Gemini API (generic scene descriptions only, never user content), Tavily (search query), stock libraries (search words only). Stripe is web only and not in the app. Google Play Billing and Play In-App Review are linked in the app (Billing is dark). No ads, no AD_ID permission.

Privacy policy URL: `https://videomk.com/privacy`.

## 4. What changed since the 30 Nov package (so nobody pastes the old text)

1. Minimum age is **18** in code (R351). **The live Terms and Privacy still say "at least 16, parent's permission under 18"** (curl 3 Dec): the marketing site must be rebuilt and redeployed from `main` before review, or the policy contradicts the 18+ audience declaration (section 5).
2. The published Terms say a new account gets "2 welcome credits" and "4 free credits a week"; prod runs `welcome_credits 30` and `free_weekly_credits 30` at credit scale 10. Check what the app shows a new account and make the Terms numbers match before the first real sign-ups (not a Play review item).
3. Name is not collected; place also applies to videos; new permission ACCESS_MEDIA_LOCATION (section 9); templates, Polish my voice and Soften skin exist.
4. No sample videos on prod.

## 5. Content rating, target audience and declarations

**Content rating (IARC questionnaire).** Email `hello@videomk.com`. Category: Utility, Productivity, Communication or Other (not a game, not social). Answers: violence, blood, sexual content, nudity, profanity, controlled substances, gambling, crude humor: No for each (a safety gate refuses such requests before anything is made; if the form forces a choice for generated content, mild cartoon or historical violence only). Users can interact or exchange content with other users: No (videos are private; the system share sheet hands a file to other apps; the web share link is outside the app). Shares location with other users: No. Digital purchases: No for now. Unrestricted web access: No. AI-generated content: Yes (videos from the person's prompt). Expected rating: Everyone or 3+ (confirm the result; the questionnaire result is what counts).

**Target audience and content.** Age groups: tick **18 and over only**. Appeals to children: No. Not a Designed for Families app. Keep cartoons off the icon and the feature graphic; avoid the word "kids". Note: the Cartoon look and templates can look child-friendly, and Google may ask; the answer is that the Terms require 18+ and the product is a general video maker.

| Declaration | Answer |
|---|---|
| Ads | No ads |
| Advertising ID | Not used (no AD_ID permission in the manifest) |
| News app | No |
| Government app | No |
| Financial features | No (a future subscription is not a financial feature) |
| Health apps / COVID-19 | No |
| User-generated content | The app lets people make AI videos for themselves; sharing is opt-in on the web only. "Report this video" exists in the app |
| AI-generated content | Yes. In-app reporting: Video > More (three dots) > Report this video (four reasons plus optional text; a person reads every report). Safety filters run before generation. Each video is labelled "Made with AI" in its Info sheet. Disclosure of data sent to AI services: the consent sheet and Settings > AI data use (Withdraw) |
| App category | Video Players & Editors (verify in console) |

## 6. URLs, all checked with curl on 3 Dec 2026 (HTTP 200)

| Use | URL |
|---|---|
| Privacy policy | `https://videomk.com/privacy` (ES `https://videomk.com/es/privacy`) |
| Terms | `https://videomk.com/terms` (ES `.../es/terms`) |
| Refunds | `https://videomk.com/refunds` |
| Support | `https://videomk.com/support` (ES `.../es/support`) |
| Account deletion web URL (Data safety and the Account deletion section) | `https://videomk.com/delete-account` (ES `https://videomk.com/es/delete-account`). The page explains: in the apps or at app.videomk.com go to Settings > Delete account; or email hello@videomk.com from the sign-in address with the subject "Delete my VideoMK account" |
| Web app | `https://app.videomk.com/` (200, currently built on QA) |
| Share page / report | `https://share.videomk.com/` answers 404 at the root (normal: links look like `/<token>`); the report route is live (`POST https://share.videomk.com/report` returns 400 for an empty body, the route works) |

Matching: the descriptions below link `videomk.com/terms`, `/privacy`, `/support`. The live pages are English and Spanish. The only mismatch is the minimum age (section 4, item 1).

## 7. Store listing text

Files (also what `publish_listing.sh` sends): `docs/brand/store/play/listing/en-US/` and `listing/es/` (`title.txt`, `short_description.txt`, `full_description.txt`). They were updated on 3 Dec to mention templates, Polish my voice and Soften skin (Experimental). Limits: title 30, short 80, full 4000.

| Field | English (en-US) | Spanish (es-ES and es-419) |
|---|---|---|
| Title | `VideoMK: AI Video Maker` (23) | `VideoMK: Creador de Video IA` (28) |
| Short description | `Say it or pick a template. AI writes, narrates and builds your video.` (69) | `Dilo o elige una plantilla. La IA escribe, narra y crea tu video.` (65) |
| Full description | the file `listing/en-US/full_description.txt` (2497) | the file `listing/es/full_description.txt` (2680) |

Release notes for the production release (paste in both languages):

----8<----
<en-US>
First release. Describe a video, start from a template, add your photos and clips if you like, and VideoMK makes it with AI. Polish my voice and Soften skin (Experimental) work on videos made from your own recording.
</en-US>
<es-ES>
Primera versión. Describe un video, empieza desde una plantilla, añade tus fotos y clips si quieres, y VideoMK lo crea con IA. Mejorar mi voz y Suavizar piel (Experimental) funcionan con videos hechos con tu propia grabación.
</es-ES>
----8<----

Truth check before sending the listing: the descriptions promise templates. **Templates are OFF on the production backend today** (knob `templates_enabled` absent, so default false, and `templates/catalog.json` is missing from the prod catalog bucket; QA has both). Either enable them on prod (owner's plain word, commands in the hand-over report) before review, or remove the template lines from the listing and the reviewer text. Polish my voice and Soften skin default to ON in the knobs and need no change.
Cartoon and Soften skin are shown as Experimental, as the listing says. Contact details: email `hello@videomk.com`, website `https://videomk.com`.

## 8. Screenshots and graphics (what to upload, where they are)

All in `docs/brand/store/play/` (README there has the table). Phone screenshots 1080x1920 PNG: `out/EN-1-Create.png` to `out/EN-8-Account.png` (English) and `out/ES-1-Create.png` to `out/ES-8-Account.png` (Spanish, for es-ES and es-419), in numeric order. Feature graphic 1024x500: `out/Feature-EN.png`, `out/Feature-ES.png`. Icon 512x512: `docs/brand/videomk-play-store-icon-512.png`. Promo video (optional, needs a YouTube link): `promo/videomk-play-promo-30s.mp4` (the mp4 files `promo/` and `demo/` are in the Mac's working folder, not in git).
Play needs at least 2 phone screenshots (have 8 per language); tablet screenshots are optional.
Known gaps: the screenshots were taken on the QA debug build (version 0.1.0 on screen 8; screen 4's credits pill shows the QA unlimited account) and none shows templates, Polish my voice or Soften skin; Spanish screenshot 6 has the English search chip. They are accurate enough to submit; retake screens 1 and 4 after the cut-over if you want the new features shown.

## 9. Permissions justification and the foreground-service declaration

Permissions in the production manifest (merged, 483909): INTERNET, ACCESS_NETWORK_STATE, RECORD_AUDIO, POST_NOTIFICATIONS, ACCESS_MEDIA_LOCATION, FOREGROUND_SERVICE, FOREGROUND_SERVICE_DATA_SYNC, WAKE_LOCK, BILLING, RECEIVE_BOOT_COMPLETED. No READ_MEDIA_*, no storage, no location, no contacts, no camera permission.

| Permission | Why (plain words, for any question form) |
|---|---|
| RECORD_AUDIO | Only while the person holds the microphone button to dictate an idea (Better dictation). Asked at first press. |
| POST_NOTIFICATIONS | Only when the person turns on "Tell me when it's ready", and for the upload progress notification. |
| ACCESS_MEDIA_LOCATION | Android hides the place stored inside a photo or video unless the app holds this permission. VideoMK uses that stored place, rounded to about 1 km, so a video about a trip can say where it was filmed. It is asked once, with a plain explanation first, and only after the person agrees to photo time-and-place use in Settings. It never reads the phone's live location. No Play location declaration form applies (not a location permission). |
| FOREGROUND_SERVICE / FOREGROUND_SERVICE_DATA_SYNC | Uploading the person's own large videos and sending a video request keep running when they leave the app (declaration text below). |
| WAKE_LOCK, RECEIVE_BOOT_COMPLETED | Added by the work scheduler so a queued upload resumes after a restart. |
| BILLING | The Play Billing library is linked; purchases are switched off on the server, so there is nothing to buy yet. |

Photo and video permissions declaration: not needed (photo picker and document picker only).

Foreground service declaration (Policy and programs > App content > Foreground service permissions), two services of type **Data sync**:

----8<----
Data sync: upload of the user's own videos. When a person adds videos to their private VideoMK library, the files can be several gigabytes. The upload runs as a foreground service so it keeps going when the person leaves the app or turns the screen off. It starts only after the person taps Add and picks videos. It shows one quiet ongoing notification with the progress and stops as soon as the queue is empty. If Android ends it because of the data sync time limit (Android 15), the service stops cleanly and the saved queue resumes later. The person can cancel the uploads in the app at any time.
----8<----

----8<----
Data sync: sending a video request. After the person taps Create, the photos and clips they attached are sent to our servers. This runs as expedited work with a foreground notification titled "Sending your video request", so a request is not lost if the person leaves the app. It starts only after the person taps Create and ends when everything is sent.
----8<----

Google asks for a demo video of the notification. `docs/brand/store/play/demo/background-upload-demo-draft.mp4` (Mac working folder, not in git) is a DRAFT: the emulator never shows the notification for fast uploads. **Owner action:** record one long video upload on a real phone (steps in `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` section 7) and add the YouTube link in the declaration.

## 10. Managed publishing recommendation

Turn **Managed publishing ON before sending for review** (Publishing overview). Then approval does not make the app live by itself: after Google approves, the owner clicks "Publish changes" when the backend, the cut-over and the Terms numbers are confirmed. It also lets the owner hold the release if the reviewer finds a problem or if a prod check fails late. Use a staged rollout (about 20 percent) at first publish, per `docs/ANDROID_RELEASE.md`. (Verify wording in the console; the setting is per app.)

## 11. Open items that block "Send for review" (details in the hand-over report)

1. DNS cut-over of login and backend (owner's word), then a sign-in check on a phone against prod.
2. Rebuild and redeploy the marketing site so Terms and Privacy say 18+ (and the credit numbers match prod).
3. Templates on prod: enable (knob plus catalog file) or take the template lines out of the listing.
4. Owner declarations in Play Console (sections 2 to 6), reviewer password pasted, foreground-service demo video recorded on a phone.
5. Google and Apple console entries for `login.videomk.com` (Google button works only after this).
6. Confirm the SNS subscription on `videomk-admin-prod-Alerts` (still pending) and the clip switches (`clips/config` absent: AI image clips and object cut-outs are off on prod).

## 11. Update 5 Dec 2026: build 484804, purchases ON, two reviewer accounts

- Production track holds a DRAFT release with versionCode **484804** (the exact bundle tested on internal testing; prod backend, Google purchases ON on prod). Release notes and "Send for review" are still the owner's clicks.
- Prod purchases: pay stack `videomk-prod-pay` deployed, secret `videomk/prod/pay/google`, `purchases_google_on` true, products `videomk_pro` and `videomk_max` (monthly, yearly) active. Max yearly is unavailable in the 79 regions whose local price cap forced a lower price.
- Two reviewer accounts in `~/.videomk-review-accounts` (prod): `google` = review-google@videomk.com (Max, 30 credits: full access, nothing locked) and `googlefree` = review-google-free@videomk.com (Free: shows the upgrade message and the plans with Play prices). Give Google BOTH in App access: the first proves "full access to all features", the second lets them reach the paywall.
- Suggested extra App access text for the Free account: "Second account, Free plan: sign in the same way. In Create, add more than 30 photos or pick 4K: an Upgrade message opens the plans with Google Play prices (Credits > Plans also works). Purchases use Google Play Billing."
- Data safety: add "Purchase history" (purchases are verified with Google Play; the app sends only the purchase token).
