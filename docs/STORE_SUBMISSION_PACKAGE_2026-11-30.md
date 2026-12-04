# Store submission package: App Store Connect and Google Play Console (R281, 30 Nov 2026)

Company: Agilegency Ltd. Product: VideoMK. Bundle and package id: `com.videomk.app`.
Scope: DOCUMENT ONLY. No code changed, no build, no console touched, no AWS call, no model call. Spend USD 0.00.
Checked against: branch `store-submission-package`, from the tip of `ccr-3c41ecff-680028` (commit `6a8b780a`), on 30 Nov 2026. The Android manifest was read from the merged release manifest of the last local build (`/tmp/vmk-and-build/.../merged_manifests/release/processReleaseManifest/AndroidManifest.xml`, versionCode 480377, built 30 Nov 14:17), not rebuilt.

## How to use this page

- Every item has the exact answer to select, or the exact text to paste, then one line "Why" with the file that proves it.
- Text between the lines `----8<----` is paste-ready. Placeholders in angle brackets are yours to fill: `<support email>`, `<demo email>`, `<demo password>`, `<credits>`, `<review phone>`.
- "Verify wording in the console" means the store may have changed the exact question since the last time anyone read it. I did not browse the web. The idea of the answer is right; check the label.
- "Not determined" means the repo cannot tell. The line says what to check.
- Some answers depend on a decision in section 10. The decision number is given as D1, D2, and so on.
- Section 10 also lists what is FALSE today and must be fixed before you submit. Read it first if you are short of time: Apple will reject on those.

## 0. Snapshot of the build (what the answers assume)

| Fact | Value | Proof |
|---|---|---|
| iPhone sign-in buttons in the build | Email only. "Continue with Apple" and "Continue with Google" are hidden in every configuration | `mobile/ios/project.yml:64-65` (`VMK_AUTH_APPLE: "NO"`, `VMK_AUTH_GOOGLE: "NO"`) |
| iPhone Release configuration | Empty API address. The app would say "not configured". Only a TestFlight scheme (archives `Beta`, the QA backend) exists, no App Store scheme | `mobile/ios/project.yml:74-77` (Release values `""`), `project.yml:89-100` (schemes) |
| Devices | iPhone only, portrait | `project.yml:57` (`TARGETED_DEVICE_FAMILY: "1"`) |
| Third-party SDKs in the iPhone app | None. Only the local package `VideoMKCore` | `project.yml:7-9`, `Package.swift` |
| Third-party SDKs in the Android app | No analytics, no ads, no crash SDK. Two Google libraries: Play Billing 9.1.0 and Play In-App Review 2.0.2 | `mobile/android/app/build.gradle.kts` (`play.review.ktx`, `play.billing.ktx`), `gradle/libs.versions.toml:23-24` |
| iPhone in-app purchase | Not built. No StoreKit purchase code. `StoreKit` is imported only for the system review request | grep `StoreKit` in `mobile/ios`: `LibraryView.swift:2`, `RatingPrompt.swift`; `common/plans.py:22` `PURCHASES_LIVE = False` |
| Android purchase | Built, behind a server switch that is OFF (`purchases_google_on`). Not run on a device yet | `docs/PAYMENTS_SLICE2_2026-11-30.md` status line, `common/plans.py:158` |
| Web purchase (Stripe) | Built, switch OFF | `common/plans.py:157` |
| Subscription products (Play) | `videomk_pro`, `videomk_max`; base plans `monthly`, `yearly`. Planned Apple ids `com.videomk.app.pro.monthly` and so on | `common/plans.py:49-56` |
| Plan prices (US base) | Pro 20.00 monthly, 200.00 yearly. Max 100.00 monthly (200 credits a month), 1000.00 yearly. Max credit price is below Pro (Max 100 / 200 = 0.50 against Pro 20 / 30 = 0.667, 25 percent lower; owner, 1 Dec 2026: Pro 20 / Max 100 with 200 credits). The stores are the source of truth | `common/plans.py:47` |
| Account deletion | In both apps: Settings, Delete account. Web page `https://videomk.com/delete-account` | `SettingsView.swift:108`, `strings_account.xml:88` (`deletion_card_title`), `AccountDeletion.kt:111` |
| AI consent sheet | In both apps. Server enforcement switch `ai_consent_required` is OFF by default | `AIConsentSheet.swift`, `strings_consent.xml`, `common/ai_consent.py`, `docs/AI_CONSENT_AND_REPORT_2026-11-30.md` |
| Report this video | In both apps (video More menu) and on the public share page | `VideoDetailView.swift:229`, `ReportUi.kt`, `docs/AI_CONSENT_AND_REPORT_2026-11-30.md` section 2 |
| Experimental label | Cartoon tile and details, server knob `experimental_looks` (default `cartoon`) | `docs/EXPERIMENTAL_FEATURES_2026-11-30.md`, `common/plans.py:166` |
| Production stage | Same AWS account as QA (eu-west-1); `socialGoogle=1`, `socialApple=1`, `deckToVideo=1`, `deviceProof=1` in the prod context; **`whiteboard`, `presenters`, `vectorScenes` are NOT set for prod** | `backend/stages.json` (prod block), `backend_stack.py:327-339` |

---

## 1. Apple: App Privacy ("nutrition label")

Where: App Store Connect, your app, App Privacy. First question: "Do you or your third-party partners collect data from this app?" Answer **Yes**.

Rules used (verify wording in the console): "collected" means data leaves the device and our servers can read it longer than needed to answer the request. Data that only stays on the phone is not collected. Tracking means linking with other companies' data for ads or sharing with data brokers. VideoMK does none of that, so **tracking is No for every row**, and the "Tracking domains" list stays empty (`PrivacyInfo.xcprivacy`: `NSPrivacyTracking` false, `NSPrivacyTrackingDomains` empty).

Answer for every row below: "Linked to the user: Yes", "Used to track you: No".

| Apple data type | Collected? | Purposes to tick | Why (proof) |
|---|---|---|---|
| Contact Info > **Email Address** | **Yes** | App Functionality. Add Developer's Advertising or Marketing only if you keep section 17 of the privacy page (offers by email, D6) | Cognito account (`privacy.ts:21`); manifest already lists both purposes (`PrivacyInfo.xcprivacy:19`) |
| Contact Info > **Name** | **Yes, only if the build shows Google or Apple sign-in** (D2). Email-only build: No | App Functionality | `privacy.ts:76` ("Sign in with Google or Apple"); buttons off in `project.yml:63-64` |
| Contact Info > Phone, Physical Address, Other | No | | Not asked anywhere in the apps |
| Health and Fitness (all) | No | | Not read |
| Financial Info (all) | No | | Apple holds in-app payments; Stripe is web only; the apps never see card data (`docs/PAYMENTS_DESIGN_2026-11-30.md` section 0) |
| Location > Precise Location | No (see the lead correction under F1) | | |
| Location > **Coarse Location** | **Yes** (optional, switch "Use photo locations", default on) | App Functionality | The place comes from the picked photo's own GPS tag, rounded to 2 decimals on the phone (`Photos.swift:238-243`); two decimals is below Apple's three-decimal line for Precise. Linked to the user, not used for tracking. |
| Sensitive Info | No | | Photos may contain anything; that is covered by Photos or Videos |
| Contacts | No | | No contacts API in the apps |
| User Content > Emails or Text Messages | No | | |
| User Content > **Photos or Videos** | **Yes** | App Functionality | Photos and videos sent to make a video, and My media library kept until deleted (`privacy.ts:22-30`, `docs/MEDIA_LIBRARY.md`) |
| User Content > **Audio Data** | **Yes** | App Functionality | Better dictation sends a recording (Pro and Max) and the sound of a video with "use sound" is transcribed: `dictation_api.py:1-6`, `BetterDictation.swift:1-8`, `common/stt.py`. The recording is not stored by us (`dictation_api.py` docstring) but it does leave the phone, so declare it (D3) |
| User Content > Gameplay Content | No | | |
| User Content > **Customer Support** | **Yes** | App Functionality | Feedback form and "Report this video" go to our feedback table (`docs/FEEDBACK.md`, `AI_CONSENT_AND_REPORT` section 2) |
| User Content > **Other User Content** | **Yes** | App Functionality. Add Analytics (the "use ratings") | Typed or dictated prompts, answers, edits, and decks (PowerPoint or PDF) you upload (`privacy.ts:20-24`, `DeckViews.swift`) |
| Browsing History | No | | |
| **Search History** | **Yes** | App Functionality | Words searched in the Media tab are sent to our server (`docs/MEDIA_LIBRARY.md`) |
| Identifiers > **User ID** | **Yes** | App Functionality | Cognito account id on every request (`APIClient` path `/users/<id>`) |
| Identifiers > Device ID | **No today** | | No App Attest, no DeviceCheck, no vendor id in the iPhone code (grep `DCDevice`, `identifierForVendor`: none). The server side exists (`common/device_proof.py`) and prod has `deviceProof=1`. Tick Yes (Fraud Prevention) the day the client sends a device key (`privacy.ts:92` already says the free-credit record includes "the app's device key") |
| Purchases > Purchase History | **No for version 1.0** (no iPhone purchase) | | Becomes Yes (App Functionality) when in-app purchase ships (D5) |
| Usage Data > Product Interaction, Advertising Data | No | | No analytics events, no ad SDK |
| Usage Data > **Other Usage Data** | **Yes** | Analytics. Add Developer's Advertising or Marketing only with D6 | Per-account "use ratings" and a summary (`privacy.ts:121-125`) |
| Diagnostics > Crash Data, Performance Data | No | | No crash SDK. Apple's own crash reports go to Apple, not to us |
| Diagnostics > **Other Diagnostic Data** | **Yes** | App Functionality | 14-day technical and error logs that carry the account id and IP (`privacy.ts:99`) |
| Surroundings, Body, Other Data | No | | |

Also set: Privacy Policy URL `https://videomk.com/privacy`. Optional "Privacy Choices" URL: `https://videomk.com/delete-account`.

### Flags: things that would make the label false or inconsistent

- **F1. Location type.** LEAD CORRECTION (30 Nov, checked on Apple's App Privacy Details page): Apple defines Precise Location as "the same or greater resolution as a latitude and longitude with three or more decimal places" and Coarse Location as lower resolution than that. Coordinates rounded to 2 decimals are therefore **Coarse** for Apple: the shipped privacy manifest is right and must NOT be changed. Google is different (approximate means 3 square kilometres or more), so Google Play's Data safety form says Precise.
- **F2. Audio.** If you switch off Better dictation and the video "use sound" option for 1.0, Audio Data can be No (D3). Do not say No while either is available.
- **F3. Tavily.** The privacy page says Tavily "may use search queries to improve its own service" (`privacy.ts:55`). Apple asks you to include data that a third-party partner collects for its own purposes. The query is derived from the user's topic, which is Other User Content, already declared, so the label is not wrong. But the sentence "we do not use your content to train AI models" on the consent sheet needs the exception to be visible: it is, in the expandable "What each one does" (`common/ai_consent.py`, Tavily line). Keep it. Ask Tavily for a no-retention commitment (D4).
- **F4. Name.** The manifest lists Name. In an email-only build nothing collects a name. Over-declaring is allowed but keep the manifest and the console identical: change both together if D2 goes email-only.
- **F5. Marketing purpose.** The manifest says Developer's Advertising or Marketing for Email and Other Usage Data (`PrivacyInfo.xcprivacy:19,109`). The privacy page says offers by email go only to people who agreed, and ratings decide "whom to offer extra credits". No mail sender for offers exists in the backend I could find (grep `send_email` finds only `mail_activate`, `mail_forwarder`, `feedback_digest`). Keep the purpose (honest, conservative) unless you decide to drop marketing use (D6).
- **F6. Privacy manifest codes.** Required-reason entries now exist: UserDefaults `CA92.1`, SystemBootTime `35F9.1`, ActiveKeyboards `54BD.1` (`PrivacyInfo.xcprivacy:122-end`). I believe the codes are right (the audit proposed `3EC4.1` for keyboards, which is for keyboard apps; `54BD.1` is for customising your own UI). **Not verified**: run Xcode's Privacy Report on the archive. Also check `FileTimestamp`: `VideoClip.swift:332` reads `attributesOfItem(atPath:)`; if the upload shows ITMS-91053 for File Timestamp, add `C617.1`.

---

## 2. Apple: age rating questionnaire

Where: App Store Connect, App Information, Age Rating, Edit. Apple replaced the old questionnaire in 2025 (tiers 4+, 9+, 13+, 16+, 18+). I could not read the console. Every wording below is **verify wording in the console**. In particular I am unsure whether there is a question about AI-generated content or chatbots; if there is, answer: yes, the app generates video from user prompts, no chat with an AI character, no free-form chatbot.

| Question (as I know it) | Answer | Why |
|---|---|---|
| Parental controls | No | None in the app |
| Age assurance | No | No age check or date of birth anywhere (grep `birthdate`, `DeclaredAgeRange`: none). Terms say 16 (D7) |
| Unrestricted web access | **No** | No browser. Fixed links only: our site, sign-in page, and a tappable credit link to a stock library in a video's details (`docs/BRAND.md`, Info sheet shows "Video by ... on Pexels") |
| User-generated content | **Yes** | Apple names AI creation apps under guideline 1.2. Adds no rating cost on its own. Videos are private; the web share link is opt-in (`docs/SHARE_PREVIEWS_2026-11-28.md`) |
| Messaging and chat | No | No user to user messages |
| Advertising | No | No ads (`privacy.ts` glance bullet 3) |
| Profanity or crude humor | None | Safety gate before every video (`docs/INTAKE_AND_SAFETY.md`, `common/safety.py`) |
| Horror or fear themes | None | Same gate. Choose Infrequent only if you want to allow it |
| Alcohol, tobacco, drug use or references | None | Safety category `weapons_drugs` blocks (`docs/INTAKE_AND_SAFETY.md`) |
| Medical or treatment information, health or wellness topics | No | Not a health app. Prompts about health are possible; the gate blocks self-harm methods |
| Mature or suggestive themes, sexual content or nudity, graphic sexual content | None | Gate and image moderation (`common/media_policy.py:401`) |
| Cartoon or fantasy violence | **Infrequent** | History and science topics, and Cartoon look, can show mild cartoon conflict. This is the honest option |
| Realistic violence | **Infrequent** | A history topic can mention war. The gate stops graphic violence. If you prefer a stricter rule, answer None and accept the risk of a later rating complaint |
| Prolonged graphic or sadistic realistic violence | None | Blocked by the gate |
| Guns or other weapons | None (or Infrequent for history topics) | `weapons_drugs` category |
| Simulated gambling, contests, gambling | None, No, No | |

**Expected result (verify in the console): 9+, possibly 13+ if realistic violence is Infrequent.** Apple's page read for the audit says "User-generated content" alone is 4+ and "Social media" is 13+ (audit A2).

**R351 UPDATE (1 Dec 2026, owner): the minimum age is now 18** (`MIN_AGE = 18`; see `docs/R351_CODE_NOTES.md` section 2 for the store rating answers). The paragraph below was written for 16 and is kept for history.

**Terms versus the rating.** The Terms said "at least 16, and a parent's permission if you are under 18" (`frontend/src/data/legal.ts:14` `MIN_AGE = 16`; `terms.ts:7,18`; `privacy.ts:115`). A 9+ store rating is lower than the Terms. That is allowed (content rating is about content, not about contract age), but a reviewer can ask. Options in D7: set an Age Rating Override to 16+ if the console offers it (verify wording in the console), or leave 9+ and add one line in the review notes (already in section 3). The app has no age gate, so it does **not** match the Terms by code: it relies on the Terms. Texas, Utah and Louisiana: Apple asks developers to use the Declared Age Range API (audit A2 "Age assurance laws"). The app does not call it. D7 covers the choice.

---

## 3. Apple: review notes (paste into App Review Information > Notes)

Fill the placeholders first. If the iPhone build keeps email-only sign-in (D2), keep the sign-in line as written. If you turn Apple and Google on, use the alternative line given after the block.

----8<----
VideoMK makes a narrated video from a short description that the person types or dictates. They can also add their own photos and videos (iOS system picker, or the Media tab). The video is generated on our servers; the person watches it, edits it, saves it to Photos or shares the file.

DEMO ACCOUNT
Sign in: tap "Use email", then enter <demo email> / <demo password>. This is a normal account, not an unlimited one. It has <credits> credits (the app shows the exact credits of each video before it starts). It is exempt from the daily limit on free first videos. The production backend is live for this review.
Sign-in methods in this build: email and password only. Sign in with Apple and Google are not offered in this build.

HOW TO TEST (about 5 minutes)
1. Tap the round plus button. Type: "A short video about how rainbows form". Keep 1 minute and the Auto look. Tap Create.
2. The first time, a sheet "Your content and AI" appears. Tap "Agree and continue". (Tap "Not now" to see that nothing is sent.)
3. The video appears in the Videos tab in about <N> minutes. Switch on "Tell me when it's ready" if you want a local notification (no push notifications are used).
4. To use photos: in Create tap the photo button, pick 3 photos, tap Create.

AI USE AND SAFETY
- VideoMK uses AI: Amazon Web Services (Amazon Bedrock models and Amazon Polly voice), OpenAI (speech to text and safety checks) and Tavily (web search for current facts). The consent sheet names them and says what each does. It appears before the first Create, before Better dictation, and before adding media. It can be changed any time: tap the round profile button at the top of the Videos tab, then "AI data use", then "Withdraw permission".
- Every request is checked before generation by a language-model safety check plus rules. Photos and video frames are checked by a vision model and a moderation service. Blocked requests are refused and not charged.
- Every video is labelled "Made with AI" in its Info sheet.
- To report a video: open a finished video, tap the ... menu, then "Report this video". A person reads every report within 2 working days. Contact: <support email>.
- Videos are private to the account. Nothing is posted to other users inside the app.

STYLES: Auto, Real, Whiteboard, and Cartoon. Cartoon carries a small tag "Experimental" and the line "Cartoon is experimental. Results can vary." It is a finished, working look, available to everyone in this build. The word is there because results vary more than in the other looks, and we say so honestly. It is not a beta of the app: there is nothing to join or install, and every feature works.

PURCHASES: This version contains no in-app purchases and no links to buy anything. Credits are free for now. (Replace this paragraph when in-app purchase ships, see the package, section 4.)

ACCOUNT DELETION: tap the round profile button, scroll to the bottom, tap "Delete account", type DELETE and confirm. If you signed in more than 10 minutes ago you are asked to sign in again. Data is removed within minutes; the sign-in within about an hour.

PERMISSIONS: Microphone and Speech Recognition only while the person holds dictation. Photos "add only" only for "Save to Photos". Notifications only when the person turns on "Tell me when it's ready". Background fetch only checks whether a requested video finished.

AGE: not a Kids Category app. The Terms set a minimum age of 18 (R351; the sign-in line says it).
CONTACT: <support email>, <review phone>.
----8<----

Alternative sign-in line if Apple and Google are on: "Sign-in methods: email and password, Sign in with Apple, and Continue with Google. Sign in with Apple is the first button."
Why each statement is true: sign-in `project.yml:63-64`; consent sheet strings `Localizable.xcstrings` `consent.*`; Report `report.*` and `VideoDetailView.swift:229`; Settings rows `SettingsView.swift:86-112`; delete flow `DeleteAccountView.swift`, strings `delete.*`; Experimental `docs/EXPERIMENTAL_FEATURES_2026-11-30.md`; permissions `project.yml:46-48`; background fetch `project.yml:44-45`; no push: no `aps-environment` entitlement and no remote-notification code (grep `registerForRemoteNotifications`: none).
Check before sending: (a) the demo account really has no unlimited flag and sees a clean first-run state; (b) `<N>` minutes is a measured production time; (c) the "exempt from the daily limit" line is true on prod (audit item 3: `first.err_budget`); (d) "Restore Purchases" does not exist in the iPhone app yet, so the notes must not claim it (the brief asked where it is: **there is none in 1.0, because there is no purchase**; D5).

---

## 4. Apple: export compliance, content rights, advertising identifier, sign-in, category, subscription text

| Item | Answer | Why |
|---|---|---|
| Export compliance: does the app use encryption? | The build already says `ITSAppUsesNonExemptEncryption = false`, so App Store Connect should not ask each upload. If it asks: "Yes, only standard encryption (HTTPS, SHA-256 PKCE), exempt". No French compliance document | `project.yml:42`; no custom crypto in the iPhone code. Verify wording in the console |
| Content rights: does the app contain, show or access third-party content? | **Yes**, and "I have the rights" | Stock pictures and clips from Pexels, Pixabay, Unsplash, Openverse, NASA and Wikimedia, credited in each video's details; cartoon characters are original (`docs/CHARACTER_LIBRARY.md`); music `docs/MUSIC.md`. Keep the credit lines |
| Advertising Identifier (IDFA) | **No**, the app does not use it | No `ASIdentifierManager`, no `NSUserTrackingUsageDescription`, no ad SDK |
| App Tracking Transparency | Not used | `NSPrivacyTracking` false |
| Sign-in information | Sign-in required: **Yes**. Username `<demo email>`, password `<demo password>`. Notes: "Tap Use email" | Create needs an account (credits, stored videos) |
| Primary category | **Photo and Video** | Audit D2 |
| Secondary category | **Productivity** | Audit D2 |
| Kids Category | **No** | Terms 16+ (`legal.ts:14`) |
| Copyright | `2026 Agilegency Ltd` | `legal.ts` company |
| Price | Free | No iPhone purchase in 1.0 (D5) |
| Seller name | Must read "Agilegency Ltd" (guideline 5.6.2) | Audit A1 |
| EU trader status (DSA) | **Not determined.** Check App Store Connect, Business, Compliance | Audit A2: not in repo |
| Regions | All, except possibly Texas, Utah, Louisiana until D7 is decided | Audit A2 |
| EULA | Use Apple's standard licence agreement. Still link our Terms in the app and the description | `terms.ts:80` already has Apple's third-party-beneficiary clause |
| In-App Purchases | None to list for 1.0 (D5) | |

### Subscription disclosure text (only when iPhone in-app purchase ships)

Required on the product page (the description, or the "License Agreement" field) and in the app on the plans screen: title, length, price, auto-renew statement, how to cancel, links to Terms and Privacy (guideline 3.1.2; verify wording in the console). The price on the plans screen must come from StoreKit, never typed. Paste into the description ABOVE the Terms and Privacy links, or into the EULA field:

----8<----
Subscription details
VideoMK Pro and VideoMK Max are auto-renewing subscriptions. Choose monthly or yearly. The price and length of each plan are shown on the plans screen before you buy. Payment is charged to your Apple Account at confirmation of purchase. The subscription renews automatically unless you turn off auto-renew at least 24 hours before the end of the current period. Your account is charged for renewal within 24 hours before the end of the current period at the price shown. You can manage or cancel your subscription in Settings, then your name, then Subscriptions, on your iPhone. Each plan includes a monthly allowance of credits.
Terms of Use: https://videomk.com/terms
Privacy Policy: https://videomk.com/privacy
----8<----

Spanish version, for the Spanish listing:

----8<----
Detalles de la suscripción
VideoMK Pro y VideoMK Max son suscripciones de renovación automática. Elige mensual o anual. El precio y la duración de cada plan se muestran en la pantalla de planes antes de comprar. El pago se carga a tu cuenta de Apple al confirmar la compra. La suscripción se renueva automáticamente salvo que desactives la renovación automática al menos 24 horas antes de que termine el periodo actual. Se cobrará la renovación a tu cuenta en las 24 horas anteriores al final del periodo actual, al precio indicado. Puedes gestionar o cancelar tu suscripción en Ajustes, tu nombre y Suscripciones, en tu iPhone. Cada plan incluye una asignación mensual de créditos.
Términos de uso: https://videomk.com/es/terms
Política de privacidad: https://videomk.com/es/privacy
----8<----

Before this ships, also: Restore Purchases button (guideline 3.1.1), no mention of buying on the web (3.1.3), bought credits never expire (the paid bucket does not: `wallet.py:611` (`grant_paid`); plan credits do and are capped at 240, `wallet.py:146,180`, so describe the plan as "a monthly allowance", as the Android sheet does in `strings_pay.xml:16`), and a screenshot of the paywall for each product in App Store Connect. The "Restore Purchases" and "Manage subscription" locations do not exist on iPhone yet. Android has them: "Check my purchases" and "Manage subscription" in the Plans sheet (`strings_pay.xml:23-24`).

---

## 5. Apple: listing text, English and Spanish

Honest claims only. No prices, no competitor names, no other mobile platform names (guideline 2.3.10), no "beta" or "coming soon". Claims that depend on production being deployed are marked in section 10 (looks and languages).

| Field | Limit | English | n | Spanish | n |
|---|---|---|---|---|---|
| Name | 30 | `VideoMK: AI Video Maker` | 23 | `VideoMK: Creador de Video IA` | 28 |
| Subtitle | 30 | `Narrated videos made with AI` | 28 | `Videos narrados con tus ideas` | 29 |
| Promotional text | 170 | `Type or say what you want. VideoMK writes the script, adds an AI voice and builds a narrated video from your words, photos and clips. Made with AI.` | 147 | `Escribe o di lo que quieres. VideoMK escribe el guion, añade una voz con IA y crea un video narrado con tus palabras, fotos y clips. Hecho con IA.` | 146 |
| Keywords | 100 | `narration,explainer,slideshow,voiceover,captions,whiteboard,cartoon,prompt,photos,script,story` | 94 | `narración,explicativo,presentación,voz en off,subtítulos,pizarra,animado,fotos,guion,historia` | 93 |
| What's new (1.0) | 4000 | `First release. Describe a video, add your photos and clips if you like, and VideoMK makes it with AI.` | 101 | `Primera versión. Describe un video, añade tus fotos y clips si quieres, y VideoMK lo crea con IA.` | 97 |

Keywords: no spaces after commas, no words already in the name, no competitor names. The Spanish name is longer than the English one; both fit.

Support URL: `https://videomk.com/support` (ES: `https://videomk.com/es/support`). Marketing URL: `https://videomk.com/`. Privacy Policy URL: `https://videomk.com/privacy` (ES: `https://videomk.com/es/privacy`). Proof: pages exist in `frontend/src/pages/` (`support.astro`, `privacy.astro`, `es/`). The support page has a "Report a video" section (`support.ts:9`).

**Description, English** (2139 of 4000 characters):

----8<----
Describe the video you want. VideoMK makes it.

Type or say your idea, add your own photos and videos if you like, and VideoMK writes the script, adds a narrator's voice, picks the pictures and clips, and puts it all together as a finished video. You watch it, edit it, save it or share it.

WHAT YOU CAN DO
- Make a narrated video from a short description.
- Use your own photos and videos. Add them from your photo library, or keep them in the Media tab so you can search them by describing what you are looking for.
- Choose a look: Auto, Real (photos and footage), Whiteboard (drawn by hand) or Cartoon (characters explain it).
- Choose the shape: widescreen, vertical, square or portrait.
- Choose the length. You see the exact credits of each video before it starts.
- Narration and captions in English or Spanish.
- Edit the video after it is made: change the words and the scenes.
- Save the video to Photos or share the file.
- Dictate your idea instead of typing it.

MADE WITH AI, AND YOU STAY IN CONTROL
VideoMK uses AI. To make a video, the app sends what you type or say, your photos, and the pictures and sound of your videos to AI services: Amazon Web Services, OpenAI and Tavily. They write and narrate the video, understand your media and check that it is safe. The app asks your permission before it sends anything, and you can withdraw it any time in Settings. We do not use your content to train AI models.

Videos are private to your account. Each finished video is labelled Made with AI. If a video is wrong, harmful or unfair to someone, use Report this video in the video menu. A person reads every report.

You can delete your account and all your data inside the app: Settings, Delete account.

GOOD TO KNOW
- Cartoon is marked Experimental. Results can vary from one video to the next.
- AI can make mistakes. Check facts before you publish a video.
- New accounts get free credits to try VideoMK. Free videos carry a small VideoMK mark.
- Pictures and clips from free stock libraries are credited in the video's details.

Terms: https://videomk.com/terms
Privacy: https://videomk.com/privacy
Support: https://videomk.com/support
----8<----

**Description, Spanish** (2243 of 4000 characters):

----8<----
Describe el video que quieres. VideoMK lo crea.

Escribe o di tu idea, añade tus propias fotos y videos si quieres, y VideoMK escribe el guion, añade la voz de un narrador, elige las imágenes y los clips, y lo une todo en un video terminado. Tú lo ves, lo editas, lo guardas o lo compartes.

QUÉ PUEDES HACER
- Crear un video narrado a partir de una descripción corta.
- Usar tus propias fotos y videos. Añádelos desde tu fototeca, o guárdalos en la pestaña Biblioteca para buscarlos describiendo lo que necesitas.
- Elegir un estilo: Auto, Real (fotos y grabaciones), Pizarra (dibujado a mano) o Animado (personajes que lo explican).
- Elegir el formato: horizontal, vertical, cuadrado o retrato.
- Elegir la duración. Ves los créditos exactos de cada video antes de que empiece.
- Narración y subtítulos en inglés o español.
- Editar el video cuando ya está hecho: cambiar las palabras y las escenas.
- Guardar el video en Fotos o compartir el archivo.
- Dictar tu idea en lugar de escribirla.

HECHO CON IA, Y TÚ MANDAS
VideoMK usa IA. Para crear un video, la app envía lo que escribes o dices, tus fotos, y las imágenes y el sonido de tus videos a servicios de IA: Amazon Web Services, OpenAI y Tavily. Escriben y narran el video, entienden tu contenido y revisan que sea seguro. La app te pide permiso antes de enviar nada, y puedes retirarlo cuando quieras en Ajustes. No usamos tu contenido para entrenar modelos de IA.

Los videos son privados para tu cuenta. Cada video terminado lleva la etiqueta Hecho con IA. Si un video es incorrecto, dañino o injusto con alguien, usa Denunciar este video en el menú del video. Una persona lee cada denuncia.

Puedes borrar tu cuenta y todos tus datos dentro de la app: Ajustes, Eliminar cuenta.

CONVIENE SABER
- Animado está marcado como Experimental. Los resultados pueden variar de un video a otro.
- La IA puede equivocarse. Comprueba los datos antes de publicar un video.
- Las cuentas nuevas reciben créditos gratis para probar VideoMK. Los videos gratuitos llevan una pequeña marca de VideoMK.
- Las imágenes y los clips de bibliotecas gratuitas se acreditan en los detalles del video.

Términos: https://videomk.com/es/terms
Privacidad: https://videomk.com/es/privacy
Soporte: https://videomk.com/es/support
----8<----

Why each claim is true: narration and AI disclosure `common/ai_consent.py` providers; looks `looks.name_*` strings and `docs/EXPERIMENTAL_FEATURES_2026-11-30.md`; shapes `engine/format_options.py:19-39` (16:9, 9:16, 1:1, 4:5); "you see the exact credits before it starts" `wallet.rules_short` and the quote on Create (owner decision 4 Dec 2026: no listing, note or screen relates credits to minutes; guard `backend/tests/test_no_credit_minute_wording.py`); languages English and Spanish `docs/LANGUAGES.md` (prod default `en,es`, `stages.json` prod has no `videoLanguages`); Save to Photos `VideoDetailView.swift:296`; Report and delete as in section 3; free credits `common/plans.py:62` (`welcome_credits` default 2, verify prod value) and the forced mark for Free `common/plans.py:31` (`watermark_forced: True`); stock credits `docs/BRAND.md`/Info sheet. "Edit the video": the editor exists (`EditorView.swift`); I did not test what it edits, so the line stays general.
The sentence "A person reads every report" is true only while D9 is done.
Do not add: any price, any plan name, "unlimited", "best", "free forever", the words YouTube or TikTok (the Create screen shows format chips with those names, see section 9).

---

## 6. Google Play: Data safety form

Where: Play Console, your app, Policy and programs, App content, Data safety. Verify wording in the console for every question; Google changes the form often. The old draft in `docs/ANDROID_RELEASE.md:82-96` is **wrong** in four places (audio No, precise location No, "no foreground services", no Play libraries). Replace it with this.

Top questions:

| Question | Answer | Why |
|---|---|---|
| Does your app collect or share any of the required user data types? | **Yes** | Below |
| Is all of the user data collected by your app encrypted in transit? | **Yes** | HTTPS only, cleartext off: `res/xml/network_security_config`, `ANDROID_RELEASE.md:14` |
| Do you provide a way for users to request that their data is deleted? | **Yes**. URL: `https://videomk.com/delete-account` | In-app path `AccountDeletion.kt:111`; the page says "The website has no delete button yet: use the email route" (`delete.ts:7`). Play wants a way that works without the app. The email route is a documented support flow, which Google accepts as a request path, but a web form is safer (D8). Verify wording in the console |
| Data collection and security: Independent security review | No | None done |
| Data handled only on the device, or only processed ephemerally | Do not claim it | Audio is sent off the device (conservative) |

Per data type. "Shared" is No everywhere except the one row marked: Google excludes service providers that process data for us (AWS, Amazon Bedrock, Polly, OpenAI for speech and safety) from "sharing"; the one exception is Tavily (D4).

| Play data type | Collected | Shared | Optional or required | Purposes | Why |
|---|---|---|---|---|---|
| Location > **Precise location** | **Yes** | No | Optional (switch "Use photo locations") | App functionality | Rounded to 2 decimals is about 1 square kilometre, finer than Google's "approximate" (3 km square or more; audit B2). No location permission is requested (merged manifest). Photo EXIF only: `PhotoMeta.kt:34-42` |
| Location > Approximate location | No | | | | See above |
| Personal info > **Email address** | **Yes** | No | Required | Account management | Cognito |
| Personal info > **Name** | Yes only if Google sign-in is on in the build (D2) | No | Optional | Account management | `build.gradle.kts:32` (`authGoogle` default true only when `vmkProdApiBase` is set) |
| Personal info > **User IDs** | **Yes** | No | Required | App functionality, account management | Cognito sub |
| Personal info > Address, phone, race, politics, religion, sexual orientation, other info | No | | | | |
| Financial info > **Purchase history** | **Yes when Play Billing goes on** (D5); No until then | No | Optional | App functionality | `PAYMENTS_SLICE2` section 5 last row |
| Financial info > User payment info | No | | | | Google handles payment |
| Health and fitness | No | | | | |
| Messages (emails, SMS, other) | No | | | | No messaging |
| Photos and videos > **Photos** | **Yes** | No | Optional | App functionality | Photo picker only; `MediaScreen.kt:107` |
| Photos and videos > **Videos** | **Yes** | No | Optional | App functionality | `RawVideoController.kt`, My media videos |
| Audio > **Voice or sound recordings** | **Yes** | No | Optional | App functionality | Better dictation clip (`MediaRecorderClip.kt`, `BetterDictationEngine.kt`, Pro and Max), and the sound of videos you add. Android's own recogniser (`DictationController.kt`) is the phone's service, outside the app |
| Audio > Music files, other audio files | No | | | | |
| Files and docs | **Yes** | No | Optional | App functionality | Decks (PowerPoint or PDF) chosen through the document picker: `CreateScreen.kt:209`, `core/Deck.kt:49-50` |
| Calendar, Contacts | No | | | | |
| App activity > **In-app search history** | **Yes** | No | Optional | App functionality | Media searches |
| App activity > **Other user-generated content** | **Yes** | **Yes, with Tavily** unless D4 resolves | Optional | App functionality | Prompts; Tavily gets a short topic query (`privacy.ts:55`) |
| App activity > Other actions | **Yes** | No | Required | Analytics | "Use ratings" (`privacy.ts:121`) |
| App activity > App interactions, installed apps | No | | | | No analytics SDK |
| Web browsing | No | | | | |
| App info and performance > **Diagnostics** | **Yes** | No | Required | App functionality | 14-day logs (`privacy.ts:99`) |
| App info and performance > Crash logs | No | | | | No crash SDK. Android vitals come from Google, not from us |
| Device or other IDs | **No today** | | | | No Play Integrity call in the app (`ANDROID_RELEASE.md:140`; grep `integrity` in the app code: none). Yes (fraud prevention) when it ships |

Google libraries: Play Billing and Play In-App Review run inside the app and talk to Google Play. The merged manifest shows Google's `datatransport` and `GoogleApiActivity` pieces. Google's own form guidance on whether to declare data handled by Play libraries was not checked (not determined; verify wording in the console). No `AD_ID` permission is present (grep count 0 in the merged manifest); re-check after the final build.

Privacy policy URL on Play: `https://videomk.com/privacy`.

---

## 7. Google Play: content rating, audience, declarations

### Content rating (IARC questionnaire)

Where: App content, Content rating. Verify wording in the console. Email: `<support email>`. Category: **Utility, Productivity, Communication or Other** (not a game, not social).

| Question | Answer | Why |
|---|---|---|
| Violence, blood, sexual content, nudity, profanity, controlled substances, gambling, crude humor | No for each. If the form asks about "references in generated content": answer the cartoon and realistic violence at the lowest "mild" level only if it forces a choice | Safety gate (`docs/INTAKE_AND_SAFETY.md`) |
| Does the app let users interact or exchange content with other users? | **No** | Videos are private; Share hands a file to the system share sheet (`VideoDetailScreen.kt:374`); the optional web link is on web only |
| Does it share the user's location with other users? | No | |
| Does it allow digital purchases? | **Yes once Play Billing is on**, else No | D5 |
| Is it an unrestricted web browser or search engine? | No | |
| Is any content generated by AI (if the form asks)? | **Yes**: videos from the user's prompts | The product |
| Expected rating | Everyone or 3+ type. **Not determined**: confirm in the result, especially if AI content raises it | `ANDROID_RELEASE.md:103` |

### Target audience and content

- Age groups: tick **16-17** and **18 and over** only. Do not tick any group under 16. Terms say 16 (`legal.ts:14`). `docs/ANDROID_RELEASE.md:105` says "13+ (or 18+)": **stale**, change it (section 10, B6).
- "Does your app appeal to children?": **No**. The product has cartoon characters (Cartoon look), and Google can reject a listing with "youthful animation" aimed at children even if you chose adults (audit B1, Families). Keep cartoons off the icon and the feature graphic, avoid the word "kids" anywhere (the sample prompt in `/tmp/vmk-shots-out` says "explained for kids": do not use it).
- Not a Designed for Families app.

### Other declarations

| Declaration | Answer | Why |
|---|---|---|
| Ads | **No ads** | No ad SDK, no `AD_ID` |
| Advertising ID | Not used | Merged manifest has no `AD_ID` |
| News app | No | |
| Government app | No | |
| Financial features | No | A subscription is not a financial feature |
| Health apps | No | |
| COVID-19 | No | |
| Data deletion | In-app and `https://videomk.com/delete-account` | Section 6 |

### AI-generated content policy

Where: the AI-Generated Content declaration or questions (verify wording in the console). Google's rule, as read in the audit: apps that generate content with AI "must contain in-app user reporting or flagging features" without leaving the app. Answers:

- The app generates AI content: **Yes** (video from text and the person's media).
- In-app reporting exists: **Yes**. "Report this video" in the video More menu opens a sheet with four reasons and an optional text; a person reviews within 2 working days. Proof: `strings_consent.xml:35` (`report_title`), `ReportUi.kt`, `VideoDetailScreen.kt`, `docs/AI_CONSENT_AND_REPORT_2026-11-30.md` section 2.
- Safety filters before generation: **Yes**. `docs/INTAKE_AND_SAFETY.md`.
- The AI-generated label: "Made with AI" in the video Info sheet (`/tmp/vmk-shots-out/final/light/03d_video_details.png`).
- Disclosure of data sent to AI providers: the consent sheet (`strings_consent.xml`), with Settings > "AI data use" to withdraw.
- Reports reach a person only by the daily feedback email today, not an admin screen (`docs/AI_CONSENT_AND_REPORT_2026-11-30.md` section 2). Fine for launch; say "reviewed within 2 working days" only if someone really reads that email daily (D9).

### App access instructions (paste into App access > Add instructions)

Filled 30 Nov 2026 from `docs/REVIEW_ACCOUNTS_2026-11-30.md`. The email, the credits and the minutes are final for QA; **the password is not in this file**: copy it from `/Users/chleiva/.videomk-review-accounts` (entry `qa` or `prod`, `google`) when you paste. For the production listing run `review_account.py ensure --stage prod --store google` first (prod does not exist yet) and keep the same text. Steps checked against the Android strings (`strings_bar.xml`, `strings_account.xml`, `strings_consent.xml`, `strings_library.xml`) and the hosted sign-in page on 30 Nov 2026.

----8<----
All of the app needs a sign-in.
1. Open the app and tap "Use email". (If your build shows one button, "Sign in or create account", tap that.) A sign-in page opens.
2. Email address: review-google@videomk.com
3. Password: <demo password>
Tap "Sign in". Please do not use "Create an account" or "Forgot your password?": this account has no mailbox, and nothing is sent by email.
This is a normal account on our top plan (Max), so every feature is unlocked: 4K, videos up to 12 minutes, premium looks, custom watermark, priority queue. It is not an unlimited account. It has 100 credits, enough for many test videos. Sample videos are already in the Videos tab.
To test: tap the round "New video" button at the bottom right, type "A short video about how rainbows form", tap "Create". The first time you are asked to agree to AI data use: tap "Agree and continue". The video appears in the Videos tab in about 4 minutes for a 30 second video.
Report a video: open a finished video, tap the "More" button (three dots), tap "Report this video".
Delete the account: tap the round button at the top right with the letter R (Settings), then "Delete my account...", type DELETE and tap "Delete my account". You may be asked to sign in again first, with the same email and password.
No two-factor step, no phone number, no one-time code is needed.
----8<----

What changed from the first draft (it did not match the app): the new-video button is a round button with a play and sparkle icon named "New video", not a plus; the account entry is the Settings button at the top right (it shows the first letter of the email), not a "profile button", and the row says "Delete my account..." and asks you to type DELETE; the sign-in page has "Email address", "Password" and "Sign in". The account was moved from Pro to Max on 1 Dec 2026 because Google asks the owner to certify that the sign-in gives access to all features including paid content. Measured on QA, 30 Nov 2026: two 30 second sample videos took 3.9 and 4.1 minutes from Create to ready (Real look, 1080p), at USD 0.056 and 0.046 of cost.

Why: sign-in `strings`, `SignInScreen.kt`. Use the same account on the Pre-launch report. Prerequisite for the production listing: the production backend and the same account on prod.

Play Console, "Any other information" (500 characters at most; paste with the instructions above):

----8<----
The sign-in is a normal customer account on our top plan (Max): it has every paid feature (4K, videos up to 12 minutes, premium looks, custom watermark, priority queue) with 100 credits, so nothing is locked. It is not an unlimited or staff account. No mailbox, 2FA, phone number or code is needed; password reset by email is not available for it. Sample videos are already inside.
----8<----

### Foreground service declarations

Where: Policy and programs, App content, Foreground service permissions. Two services, both type **Data sync** (`foregroundServiceType="dataSync"`), and the permission `FOREGROUND_SERVICE_DATA_SYNC`. Proof: `AndroidManifest.xml:11-12,76-86`, merged manifest lines 17-18, 125-141.

Service 1: `RawUploadService` (`RawVideoController.kt:399`).
Text to paste (verify wording in the console):

----8<----
Data sync: upload of the user's own videos. When a person adds videos to their private VideoMK library, the files can be several gigabytes. The upload runs as a foreground service so it keeps going when the person leaves the app or turns the screen off. It starts only after the person taps Add and picks videos. It shows one quiet ongoing notification with the progress and stops as soon as the queue is empty. If Android ends it because of the data sync time limit (Android 15), the service stops cleanly and the saved queue resumes later. The person can cancel the uploads in the app at any time.
----8<----

Service 2: WorkManager's `SystemForegroundService` (`CreateQueueWork.kt:60-65`).
Text to paste:

----8<----
Data sync: sending a video request. After the person taps Create, the photos and clips they attached are sent to our servers. This runs as expedited work with a foreground notification titled "Sending your video request", so a request is not lost if the person leaves the app. It starts only after the person taps Create and ends when everything is sent.
----8<----

What the demo video must show (one video, about 60 seconds, record the screen with the notification shade):
1. Sign in with the demo account. 
2. Media tab, tap Add, choose Videos, pick one large video (hundreds of MB). Show the upload row.
3. Pull down the notification shade: show the VideoMK ongoing notification with the upload count. Leave the app (home screen). Show the notification is still there.
4. Return: show the upload finishing and the notification disappearing.
5. Create tab: type a prompt, attach 5 photos, tap Create. Pull down the shade: show "Sending your video request". Show it disappearing when sent.
6. Say or caption: "Both are started by the person's own tap and end when the transfer ends."

Note: Android 14 recommends "user-initiated data transfer" jobs for long uploads, and `dataSync` has a time limit on Android 15 (handled by `onTimeout`, `RawVideoController.kt:430-431`). That answers the open point in the audit (F8). Moving to user-initiated jobs is a later engineering choice (D10); Play accepts `dataSync` with a declaration. Verify wording in the console.

### Photo and video permissions declaration

**Not needed.** The manifest has no `READ_MEDIA_IMAGES`, `READ_MEDIA_VIDEO`, `READ_EXTERNAL_STORAGE` or `MANAGE_EXTERNAL_STORAGE` (merged manifest permissions: INTERNET, ACCESS_NETWORK_STATE, RECORD_AUDIO, POST_NOTIFICATIONS, FOREGROUND_SERVICE, FOREGROUND_SERVICE_DATA_SYNC, WAKE_LOCK, BILLING, RECEIVE_BOOT_COMPLETED, one internal signature permission). Photos and videos come from the system photo picker (`PickMultipleVisualMedia`, `MediaScreen.kt:107,218`, `AddPhotosSheet.kt`) and decks from the document picker (`OpenDocument`, `CreateScreen.kt:209`). Saving a video to the gallery uses MediaStore with no permission (`VideoDetailScreen.kt:363`). If the console shows the form anyway, answer "No broad access".
`RECORD_AUDIO` is a normal runtime permission, asked when the person first presses the microphone (`CreateScreen.kt`), no declaration form. `POST_NOTIFICATIONS` is asked when "Tell me when it's ready" is switched on.

---

## 8. Google Play: listing text, English and Spanish

| Field | Limit | English | n | Spanish | n |
|---|---|---|---|---|---|
| App name | 30 | `VideoMK: AI Video Maker` | 23 | `VideoMK: Creador de Video IA` | 28 |
| Short description | 80 | `Describe it. AI writes, narrates and builds a video from words and photos.` | 74 | `Descríbelo. La IA escribe, narra y crea el video con tus palabras y fotos.` | 74 |

Full description: the same text as the Apple description (sections 5), 2139 characters in English and 2243 in Spanish, of 4000. Change one thing for Google: replace "Save the video to Photos or share the file" with "Save the video to your gallery or share the file" (Android copies the video to the gallery through MediaStore, `VideoDetailScreen.kt:363`). In Spanish: "Guardar el video en la galería o compartir el archivo". The Android delete label is the same: `deletion_card_title` "Delete account" ("Eliminar cuenta" in Spanish), so the sentence "Settings, Delete account" stays true. When Play Billing goes on (D5) add this paragraph before the links:

----8<----
PLANS (OPTIONAL)
VideoMK is free to start. Pro and Max are optional monthly or yearly subscriptions with a monthly allowance of credits. The price and billing period are shown in the app before you buy. Subscriptions renew automatically until you cancel. You can cancel any time in your Google Play subscriptions.
----8<----

Spanish paragraph:

----8<----
PLANES (OPCIONALES)
VideoMK es gratis para empezar. Pro y Max son suscripciones opcionales, mensuales o anuales, con una asignación mensual de créditos. El precio y el periodo de cobro se muestran en la app antes de comprar. Las suscripciones se renuevan automáticamente hasta que las canceles. Puedes cancelar en cualquier momento en tus suscripciones de Google Play.
----8<----

Also fill: icon 512x512 PNG (the repo's launcher icon is a placeholder vector, `ANDROID_RELEASE.md:123`: replace with final art), feature graphic 1024x500 (no young-looking characters), category **Video Players and Editors** (or Productivity; D11), contact email `<support email>`, website `https://videomk.com/`, privacy URL. Spanish listing: add es-ES and es-419 under Manage translations; the Spanish privacy URL is `https://videomk.com/es/privacy` (`ANDROID_RELEASE.md:131`). Name the app `VideoMK` in the label (`app_name`).
Do not put prices or "free" claims in the title. The word "AI" in the title is allowed; do not promise results.

---

## 9. Screenshots plan, both stores

### Eight screens, in order

| # | Screen | EN caption | ES caption | Notes |
|---|---|---|---|---|
| 1 | Create | Say it or type it. We make the video. (EN 37) | Dilo o escríbelo. Nosotros hacemos el video. (ES 44) | Neutral prompt (not 'kids'). Choose the Vertical or Square chip. |
| 2 | Your own media | Add your photos and clips. (EN 26) | Añade tus fotos y clips. (ES 24) | Media tab, Add sheet or a picked set of three invented photos. |
| 3 | Choose a look | Real, whiteboard or cartoon. (EN 28) | Real, pizarra o animado. (ES 24) | Look sheet with Auto, Real, Whiteboard, Cartoon (Experimental tag). |
| 4 | Making | Close the app. We tell you when it is ready. (EN 44) | Cierra la app. Te avisamos cuando esté listo. (ES 45) | The Making card with the 'Tell me when it is ready' switch. |
| 5 | Finished video | Watch it, edit it, share it. (EN 28) | Míralo, edítalo, compártelo. (ES 28) | Finished video playing, Share and Edit buttons visible. |
| 6 | Media | Find a photo by describing it. (EN 30) | Encuentra una foto describiéndola. (ES 34) | Media tab with a search such as 'beach at sunset'. |
| 7 | AI and privacy | You choose what is sent to AI. (EN 30) | Tú eliges qué se envía a la IA. (ES 31) | The consent sheet 'Your content and AI', expanded. |
| 8 | Your account | Report, withdraw, delete. All in the app. (EN 41) | Denunciar, retirar, borrar. Todo en la app. (ES 43) | Settings: AI data use, Delete account; or the Report sheet. |

Rules: neutral prompts only ("A short video about how rainbows form", "How a forest breathes"); no "kids" wording; no real people's faces other than stock; no brand logos; invented content only. For Apple: do NOT use the Android shots (guideline 2.3.10), and capture from the production build with a clean demo account (guideline 2.3.3). Format chips on Create read "YouTube", "TikTok" and similar: they are product names inside the screen (`format_options.py:66-68`). That is common but a reviewer can object under 2.3.7; for screenshot 1 choose the "Vertical" or "Square" chip, or crop it.

### Sizes

| Store | Required | Source |
|---|---|---|
| App Store, iPhone | At least one set of the "6.9 inch" class; the audit read the page as 1179x2556 or 1206x2622 for the "Dynamic Island (medium)" set. PNG or JPEG, no alpha, 1 to 10 images. **Verify wording in the console**: Apple's current list of accepted sizes changes with each new iPhone | Audit A2 "Screenshots" |
| App Store, iPad | **None**: iPhone only for 1.0 | `project.yml:57` |
| App preview video | Optional | Audit D2 |
| Google Play phone | 2 to 8 screenshots, 16:9 to 9:16 (long side at most 2x the short side), 320 to 3840 px per side. Verify wording in the console | `ANDROID_RELEASE.md:125-126` |
| Google Play 7 and 10 inch tablets | Optional | |
| Google Play icon | 512x512 PNG up to 1 MB | |
| Google Play feature graphic | 1024x500 PNG or JPEG | |

### Existing emulator screenshots in `/tmp/vmk-shots-out/` that can serve as DRAFTS for Google Play

All are 1080x2400 (an Android emulator, light theme in `final/light/`, dark in `final/dark/`, Spanish consent in `final/es/`). All content is invented. Problems for the real listing: (1) 1080x2400 is longer than 2:1 (2400 is more than twice 1080), so Play will not accept it as is: crop or pad to 1080x2160 or capture at 1080x1920; (2) the status bar shows "3G" and a clock: hide or crop; (3) the sample prompt behind most of them says "explained for kids": retake with a neutral prompt; (4) none is an iPhone shot.

| Screen | Draft file (`/tmp/vmk-shots-out/final/light/` unless noted) | Usable as |
|---|---|---|
| 1 Create | `03b_create_cartoon_line.png` | Draft; retake with a neutral prompt and no "kids" |
| 2 Your own media | `04a_add_sheet.png` | Draft: "Add to VideoMK library" sheet over the Media grid |
| 3 Choose a look | `03a_style_picker.png`, `03c_style_picker_cartoon_chosen.png` | Good draft: Auto, Real, Whiteboard and Cartoon with the Experimental tag. Retake without "kids" |
| 4 Making | none | Capture new |
| 5 Finished video | `03d_video_details.png` | Draft of the Info sheet ("Made with AI by VideoMK", Look: Cartoon, Experimental, credit line). The player frame is black: capture a playing frame |
| 6 Media | `05d_search_relaxed_note.png`, `05a_media_before_search.png` | Draft: search result list. Contains a keyboard, retake without it |
| 7 AI and privacy | `01a_consent_sheet.png`, `01b_consent_sheet_expanded.png`; Spanish `final/es/01a_consent_sheet.png`; dark `final/dark/` | Good draft for both languages |
| 8 Your account | `01d_settings_row_on.png`, `02a_more_menu.png`, `02b_report_sheet.png`, `01g_withdraw_confirm.png` | Drafts for Settings and Report |

Also in `/tmp/vmk-shots-out/` (top folder): the same set with `_light`, `_dark`, `_es` suffixes, and `evidence_consent_light.jpg`, `evidence_report_light.jpg` (feature evidence, not for the store). Folders `final`, `raw`, `raw2`, `probe`, `x` are working copies.
The repo's `docs/media/r245`, `r252` (Create and attach), `r260` (list) hold older app screenshots with the same limits; not checked for private content: **not determined**, look before using.

---

## 10. Open decisions for the owner, and what is false today

### Open decisions (my recommendation first)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Submit iPhone 1.0 now, or wait for in-app purchase? | Submit 1.0 with no purchase (free credits only), as long as no screen shows a buy path. The iPhone app has none today (`WalletView.swift:5-6`, `PURCHASES_LIVE = False`). Add IAP in 1.1. This avoids the highest Apple risk |
| D2 | Which sign-in buttons on the iPhone? | Email only for 1.0 on a client that has no Google provider; or both Apple and Google on. Do not ship Google without Apple (guideline 4.8). Prod Cognito has Google ON and Apple needs the Services ID (audit risk 2); the Managed Login page lists every provider enabled on the client, so an email-only iPhone needs its own app client. Decide, then set `VMK_AUTH_*` and the Name rows |
| D3 | Keep Better dictation and video sound for 1.0? | Keep, and declare Audio. It is a product feature |
| D4 | Tavily | Ask for a written no-retention, no-training commitment. Until then declare it shared on Play (section 6) |
| D5 | Purchases on Play at launch? | Android first with `purchases_google_on` only after the licence-tester run passes (`PAYMENTS_SLICE2` section 6). Add "Purchase history" to Data safety on the same day. Position on credits bought on Play and used on the web: still open (audit B1 Payments) |
| D6 | Marketing emails / use ratings | Keep the disclosure as is, or drop marketing use of ratings and remove the Marketing purpose from the label and the manifest. Recommend keeping honest labels |
| D7 | Age: store rating 9+ versus Terms 16+; Texas, Utah, Louisiana | Set rating override to 16+ if offered; exclude those three storefront regions until a Declared Age Range check exists. Not determined: how strictly Apple enforces |
| D8 | Web account-deletion form for Play | Build a small web form (email + code) before launch; until then the email route stays |
| D9 | Who reads reports daily? | Name a person; the promise "2 working days" is on the sheet |
| D10 | Replace `dataSync` uploads with user-initiated jobs | Later; not a blocker |
| D11 | Play category | Video Players and Editors. Apple: Photo and Video |

### FALSE today and must be fixed before submitting

| # | What is false | Proof | Fix |
|---|---|---|---|
| B1 | **The privacy policy does not name OpenAI**, and says "We receive only the text, never the audio" for dictation. Both are false: OpenAI gets audio and image frames; Better dictation sends audio to our server | `frontend/src/data/legal/privacy.ts:49-58` (providers list has Tavily, no OpenAI; `grep OpenAI` in `privacy.ts` and `privacy.es.ts`: none), `privacy.ts:65-66`; `common/stt.py`, `dictation_api.py`, `common/ai_consent.py` providers | Rewrite the sections (audit C1, C2) in EN and ES before submit. Reviewers compare the label, the consent sheet and the policy |
| B2 | **The terms say "Buying credits is not available yet"** and have no "Experimental features" clause. True today, false the day any purchase is on; the Experimental clause was drafted but never added | `terms.ts:30`; `docs/EXPERIMENTAL_FEATURES_2026-11-30.md` "Proposed terms clause" | Add the clause (EN and ES) and rewrite the credits section at launch |
| B3 | ~~The iPhone privacy manifest declares Coarse Location~~ NOT a fault | `PrivacyInfo.xcprivacy:83` | Nothing to fix: Coarse is correct for Apple (lead correction under F1). Google's form says Precise. |
| B4 | **The iPhone Release build has an empty API address, and there is no App Store scheme.** An archive for review would show "not configured" | `project.yml:74-77`, `project.yml:89-100` | Fill the three prod values and add an App Store scheme; test the archive with the reviewer account |
| B5 | **Whiteboard, Cartoon characters and cartoon scenes may not exist on production.** The prod stage lists no `whiteboard`, `presenters`, `vectorScenes` flags; QA does. The listing and the screenshots claim them | `backend/stages.json` (prod block lacks them; qa block has them), `backend_stack.py:327-339` | Confirm the prod deploy passes `-c whiteboard=1 -c presenters=1 -c vectorScenes=1`, or remove the claim. Not determined without reading prod |
| B6 | **`docs/ANDROID_RELEASE.md` still says** audio No, precise location No, "No foreground services", "no Google Play Services dependency at all", "no report button", "Play Billing is not built", target audience 13+ | `ANDROID_RELEASE.md:14,90,92,105,111,117,138` | Update the doc; do not paste from it |
| B7 | **Sign-in with Google on Android production, with Apple off, and iPhone shares the same client.** If the iPhone shows Google through the hosted page without Apple, guideline 4.8 is broken | `build.gradle.kts:32` (`authGoogle` default true with a prod address), `docs/AUTH_SOCIAL.md:205`, audit risk 2 | D2 |
| B8 | **The delete-account page says the website has no delete button.** Google wants a request path that works without the app; the email route may be accepted but is weaker | `delete.ts:7` | D8 |
| B9 | **The Android Data safety draft and the Experimental/consent wording need the Android billing libraries added.** Not false yet, but wrong the day Play Billing is on | `PAYMENTS_SLICE2` section 5 last row | Section 6 |
| B10 | **Speech purpose string** says "Where your iPhone supports it, this happens on the device." Not the whole truth: Apple's servers do it otherwise (`Dictation.swift:98,128`) | `InfoPlist.xcstrings`, `project.yml:48` | Add "otherwise Apple processes the audio" (audit E13) |
| B11 | **Plan words with no way to buy (risk, not false).** The iPhone says "Available on the %@ plan" and "Your plan does not include videos from your phone yet" while nothing can be bought on iPhone. Guideline 3.1.1(a) prefers facts without a call to action: these are facts, so low risk | `Localizable.xcstrings` `vclip.reason.plan`, `vclip.err.plan.body`; `cx.see_plans` shows only when the server says purchases are on (`CreateView.swift:638`) | Keep; re-read once IAP ships |

### What I could not determine

- The exact current wording of every store question (I did not browse). Marked "verify wording in the console".
- Whether Apple's age questionnaire has an AI question (section 2).
- Whether prod has whiteboard, presenters and cartoon scenes on (B5), and the production welcome credits (`welcome_credits`).
- Whether the Play account is a personal one that needs a 12-tester, 14-day closed test (audit B1); check Play Console, Dashboard.
- EU DSA trader status, and the seller name in App Store Connect.
- Whether Google's form needs the Play libraries' own data declared.
- Whether `requiresOnDeviceRecognition` is used on every device (it is set per device support, `Dictation.swift:98,128`).
- What `/tmp/vmk-shots-out` or `docs/media` screenshots show beyond those viewed (the older `docs/media` sets were not opened).

### Order of work (one sitting, once B1 to B5 are fixed)

1. Apple: App Privacy (section 1), age rating (2), notes (3), export, rights, category (4), listing (5), screenshots (9).
2. Google: Data safety (6), content rating, audience, declarations, access (7), foreground service forms plus demo video (7), listing (8), screenshots (9).
3. Submit Apple. Android goes to Internal testing first, then Production at 20% (`ANDROID_RELEASE.md` section 8).
