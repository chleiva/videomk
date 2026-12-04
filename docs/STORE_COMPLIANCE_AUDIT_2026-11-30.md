# Store compliance audit: App Store and Google Play (R267, 30 Nov 2026)

Owner (30 Nov 2026): "For iOS, we have to make sure it's 100% compliant with what Apple review expects, because I have had many apps rejected by Apple recently, so I need to make it 100% compliant." He launches to production with payments (web Stripe, Android Play Billing, iOS in-app purchase, design by R266) and wants Android in production too.

**Scope**: AUDIT ONLY. No app code changed, no build, no simulator, no store API write, live spend USD 0. Evidence: the repo at commit 978617cf (branch `store-compliance-audit`) and the official texts read on **2026-11-30** (URLs next to every rule). Where a page could not be read, or only a search snippet exists, it says so in section F. Nothing here was taken from memory: where the only source was memory it is marked UNVERIFIED.

Status legend: PASS (compliant by code/doc), FAIL (violates the rule today), RISK (probably accepted but a reviewer can reasonably reject), UNKNOWN (cannot be known from the repo; says how to find out), N/A. "Who": **A** = lead/builder agent, **O** = owner action.

## Sources read (all on 2026-11-30)

| Short | URL | Note |
|---|---|---|
| ASRG | https://developer.apple.com/app-store/review/guidelines/ | page footer: "Last Updated: October 16, 2026". Read in full except the last 14 KB (5.2.5 onward except 5.6, which was read) |
| Apple-Req | https://developer.apple.com/news/upcoming-requirements/ | SDK and age rating dates |
| Apple-Age | https://developer.apple.com/help/app-store-connect/reference/app-information/age-ratings-values-and-definitions | first 100 KB |
| Apple-PrivDef | https://developer.apple.com/app-store/app-privacy-details/ | label definitions |
| Apple-PrivASC | https://developer.apple.com/help/app-store-connect/manage-app-information/manage-app-privacy | |
| Apple-Del | https://developer.apple.com/support/offering-account-deletion-in-your-app/ | |
| Apple-RR | https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api | rule read; per-category reason codes are NOT on that page |
| Apple-Shots | https://developer.apple.com/help/app-store-connect/reference/screenshot-specifications | |
| Apple-Export | https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance | |
| Apple-TX | https://developer.apple.com/news/?id=2ezb6jhj (4 Nov 2025) | later Texas/Utah/Louisiana updates only seen as search snippets |
| GP-Target | https://support.google.com/googleplay/android-developer/answer/11926878 | |
| GP-AI | https://support.google.com/googleplay/android-developer/answer/13985936 and /14094294 | |
| GP-Del | https://support.google.com/googleplay/android-developer/answer/13327111 | |
| GP-Test | https://support.google.com/googleplay/android-developer/answer/14151465 | |
| GP-FGS | https://support.google.com/googleplay/android-developer/answer/13392821 | |
| GP-Pay | https://support.google.com/googleplay/android-developer/answer/9858738 | |
| GP-UGC | https://support.google.com/googleplay/android-developer/answer/9876937 | |
| GP-DS | https://support.google.com/googleplay/android-developer/answer/10787469 | |
| GP-Bill | https://developer.android.com/google/play/billing/deprecation-faq | |
| GP-16K | https://developer.android.com/guide/practices/page-sizes | |
| GP-Photo | https://support.google.com/googleplay/android-developer/answer/14115180 | search snippet only (page not opened) |
| GP-Fam | https://support.google.com/googleplay/android-developer/answer/9893335 and /9867159 | search snippet only |

---

## 0. Executive summary

**Verdict: iOS cannot be submitted as it stands.** The app itself is in good shape (native SwiftUI, in-app account deletion, specific purpose strings, no third-party SDKs, no tracking), but ten things would draw a rejection, and four of them are not code: the production backend is not deployed (iOS `Release` has an empty API base), the Sign in with Apple side is not live while Google is on in production, nothing tells the person their photos/voice/prompts go to third-party AI (new 5.1.2(i)), and the privacy policy omits OpenAI. Android is closer, but has no in-app report of AI content (Play AI-Generated Content policy), a stale Data safety draft, and unbuilt Play Billing.

Why the last TestFlight build was "email sign-in only": `mobile/ios/project.yml:64-65` sets `VMK_AUTH_APPLE` and `VMK_AUTH_GOOGLE` to NO in every configuration, the Beta build points at QA, and QA has no Google client and no Apple Services ID (docs/AUTH_SOCIAL.md:205 "QA: no providers yet"). So the buttons are hidden by design. What Apple requires if Google is offered: 4.8 (an equivalent login that limits data to name and email, can hide the email, and does no ad tracking, i.e. Sign in with Apple), which must also be live on the same Cognito client (see risk 2: production Google is already on, Apple is not).

### Top 10 Apple rejection risks for THIS app (ranked)

| # | Guideline | Risk | Exact fix | Who | Effort |
|---|---|---|---|---|---|
| 1 | 5.1.2(i) | FAIL. Photos, video frames, speech audio and prompts go to Anthropic (Bedrock), OpenAI (moderation, transcription), Tavily, and the app never discloses it or asks permission. ASRG: "You must clearly disclose where personal data will be shared with third parties, including with third-party AI, and obtain explicit permission before doing so." | Add a one-time consent sheet before the first create or first attach (iOS + Android): names the providers by role (AI models through Amazon Bedrock, speech and safety checks, web search), what each gets, "not used to train", Agree / Not now; store the choice server-side with a version; add Settings > "AI processing" row that re-opens it and Withdraw. Update privacy policy first (section C). | A | M |
| 2 | 4.8 | FAIL in production. Prod Cognito has Google ON and Apple OFF; iOS and Android share one native app client; the Managed Login page (what "Use email" opens) lists every provider enabled on the client, so the iOS app shows a Google button with no Apple one. | Either (a) enable Sign in with Apple on prod (`-c socialApple=1`, Services ID, key, `-c appleRevoke=1`) and ship iOS with `VMK_AUTH_APPLE=YES VMK_AUTH_GOOGLE=YES`, or (b) create a separate iOS app client with only COGNITO and ship iOS email-only. (a) is the product answer. | O (Apple Services ID + .p8) then A | M |
| 3 | 2.1(a), 2.2 | FAIL. Placeholders and a backend that is not live: iOS `Release` API base empty (`project.yml:76`); prod Bedrock Claude 5.5 quotas are 0 (memory prod-readiness); dimmed "coming soon" chips and "Beta" under Vertical in the Create options; `first.err_budget` "we are at the limit" can block the reviewer's first video; a reviewer on an unlimited test account sees "∞ / Test account" lines on Android. | Deploy prod and fill the three `VMK_*` values; give the reviewer a normal (not unlimited) account with 30+ credits, exempt from the first-video daily budget; hide unsupported format chips instead of "coming soon"; drop the "Beta" word; add a Release/App Store archive scheme (only `VideoMK-TestFlight` exists). | A + O | M |
| 4 | 1.2 | FAIL. ASRG 1.2 names "AI content creation apps" and requires a filter (PASS), "a mechanism to report offensive content and timely responses" (missing in app), "the ability to block abusive users" (n/a: no other users) and published contact (PASS: Settings > Support, Feedback, support page). | "Report this video" in the video More menu (iOS, Android, web watch page) that posts to the existing feedback API with kind `content_report` and the video id; one line of "we review within 2 working days" in the sheet; support page already says it. Put the mechanism in the review notes. | A | S |
| 5 | 3.1.1, 3.1.3(b) | RISK, becomes FAIL if shipped as designed. iOS has no StoreKit (grep: none). R266 must: sell credits only by IAP; bought credits never expire (the paid bucket never expires, PASS; but plan credits expire and cap at 240, `wallet.py:8`); no "buy on the web" text or link in the app (outside the US storefront); web-bought credits usable in the app only if the same packs are also IAP in the app (3.1.3(b)); Restore Purchases; reviewer can see and run the IAP (2.1(b)). | Build to that list; call the monthly bundle "included each month" not "credits you bought"; keep the dead-end copy out ("See plans", "Get credits" with nothing to buy). | A (R266) | L |
| 6 | 5.6.1 | FAIL. ASRG: "Use the provided API to prompt users to review your app ... we will disallow custom review prompts." `RatingPromptView.swift` is a custom prompt with "Not really" routed to feedback and "Yes" to the store (review gating). Dormant today only because `RatingPrompt.appID` is the placeholder `0000000000`. | Delete the custom sheet; call `requestReview` (SwiftUI `@Environment(\.requestReview)`) after a watched-to-the-end video, no sentiment question; keep the feedback form in Settings. | A | S |
| 7 | Privacy manifest | FAIL on upload. `PrivacyInfo.xcprivacy:42` has `NSPrivacyAccessedAPITypes` empty, but code uses UserDefaults (32 call sites), `ProcessInfo.systemUptime` (`Dictation.swift:289`) and `UITextInputMode.activeInputModes` (`Dictation.swift:294`). Apple-RR: apps without a declared reason "aren't accepted by App Store Connect". | Declare the three categories (below, A4). Also add the missing collected-data types (A3). | A | S |
| 8 | 5.1.1(i), 2.3 | RISK. The privacy policy and App Privacy answers do not match the code: OpenAI missing, "we never receive audio" is false for Better dictation, "iPhone shares a link that stops after an hour" is false (it shares the file), library videos kept until deleted, 14/30-day items missing (section C). Reviewers and ASC compare. | Fix the texts (section C), publish the nutrition label from A3. | A + O | M |
| 9 | 2.4.1, 2.3.3 | RISK. `TARGETED_DEVICE_FAMILY: "1,2"` (`project.yml:58`) makes it an iPad app: reviewers test on iPad, 13" iPad screenshots become mandatory (Apple-Shots), and there is not one iPad capture or UI test in the repo (docs/audits/2026-11-27/IOS_AUDIT.md:180). | Decide: ship iPhone only (`"1"`, runs in compatibility mode, no iPad screenshots; ASRG 2.4.1 only "encourage[s]") for v1.0, or run one iPad pass and capture 13" shots. Recommend iPhone-only for v1.0. | A + O decision | S |
| 10 | 5.1.4, 2.3.6, Texas/Utah/Louisiana | RISK. Age rating answers (UGC, AI) are not fixed anywhere; Terms say 16+ (`legal.ts` MIN_AGE=16); owner's own use case puts children in family videos; Apple asks developers to use the Declared Age Range API for apps distributed in Texas (and Utah, Louisiana) | Answer the questionnaire per A2 (UGC yes, no mature themes, set rating at or above 13+), state minors-in-photos handling in the review notes; implement Declared Age Range check or exclude Texas/Utah/Louisiana storefront regions until done (owner decision, UNVERIFIED how strict). | O + A | M |

### Top 5 Google Play risks

1. **AI-Generated Content (FAIL)**: no in-app report of offensive generated content. GP-AI: "Apps that generate content using AI must contain in-app user reporting or flagging features ... without needing to exit the app." Fix = the same "Report this video" as Apple risk 4.
2. **Data safety form drafted wrongly (RISK)**: `docs/ANDROID_RELEASE.md` says audio No, no foreground services, approximate location; the code has Better dictation audio (Pro/Max, `MediaRecorderClip.kt` to OpenAI), two `dataSync` foreground services, and ~1 km rounding which Play classes as PRECISE (approximate = 3 km2 or more, GP-DS). Fix = section B2.
3. **Play Billing not built; Billing Library 8 or later required (RISK)**: GP-Bill: version 7 deadline 31 Aug 2026 (extension 1 Nov 2026), so new apps and updates must use 8+ today. GP-Pay section 4 forbids steering to other payment methods; section 5 says virtual currency may "only be used within the app ... for which they were purchased": credits bought on Play and spent on web/iOS need a written position (UNKNOWN).
4. **Foreground service declaration (RISK)**: `dataSync` needs a Play Console declaration with a demo video (GP-FGS). `docs/ANDROID_RELEASE.md` still says "no foreground services".
5. **Reviewer access and backend (RISK)**: same as Apple risk 3; plus closed-testing rule (12 testers for 14 days) applies only to personal accounts created after 13 Nov 2023 (GP-Test); the account type is not recorded in the repo (UNKNOWN).

### Blocking fix list, one line each (details in section E)

E1 deploy prod + configuration (L, owner+A); E2 Sign in with Apple live on prod or separate iOS client (M); E3 AI consent screen (M); E4 report-content mechanism (S); E5 privacy manifest (S); E6 privacy policy and terms corrections (M); E7 remove custom rating prompt (S); E8 remove "coming soon"/"Beta"/test-account strings and reviewer account (S); E9 IAP and Play Billing to the R266 rules (L); E10 iPad decision (S); E11 age rating and age-assurance (M); E12 Data safety and Play declarations (S, owner).

---

## A. APPLE

### A1. Guideline table

Source for every row unless stated: ASRG (https://developer.apple.com/app-store/review/guidelines/, read 2026-11-30).

| Guideline | The rule in one line | Status | Evidence | Fix | Who |
|---|---|---|---|---|---|
| 1.1 Objectionable content | No offensive, insensitive, upsetting content | PASS | Safety gate before every create: `docs/INTAKE_AND_SAFETY.md`, `common/safety.py`, `common/intake.py`; image/video moderation `common/media_policy.py:401`, `vidup_analyse.py:79-89`; refusals shown (`err.blocked`) | none | - |
| 1.1.6 False information | No fake/trick features | PASS | Terms "AI-generated videos" says videos can be wrong; Info sheet "Made with AI" (`info.made_with_ai`) | none | - |
| 1.2 UGC and AI content creation | Filter, report mechanism with timely response, block abusive users, published contact | FAIL (report) / PASS (filter, contact) / N/A (block) | Filter: above. Report: no "report" string in `Localizable.xcstrings`; only Feedback (kinds idea/problem/other, `FeedbackView.swift`). Contact: Settings > Support `mailto:hello@videomk.com` (`SettingsView.swift:~85`), support page `frontend/src/data/legal/support.ts` "Report a video". Outputs are private; public exposure only by web share link (`docs/SHARE_PREVIEWS_2026-11-28.md`, opt-in, revocable, noindex) | E4: add "Report this video" (kind `content_report`, video id) on the video More menu and on the share page footer; a human reads it in 2 working days; document in review notes | A |
| 1.2.1(a) Creator content age restriction | Creator apps identify content above age rating and restrict by age | N/A | No creators or public feed; content is per account | none | - |
| 1.4.x Physical harm | n/a unless risky behaviour/medical | N/A | Safety categories include `self_harm_methods`, `weapons_drugs` | none | - |
| 1.5 Developer information | Easy contact in app and on Support URL | PASS | Settings Support + Feedback; `frontend/src/pages/support.astro`; company in `legal.ts` (Agilegency Ltd, address, ICO ref) | Use https://videomk.com/support as the ASC Support URL (not the home page) | O |
| 2.1(a) App completeness | Final, working URLs, no placeholder or temporary content; demo account; back end ON | FAIL | iOS Release has empty API base `project.yml:74-77`; prod Bedrock 5.5 quotas 0 (memory prod-readiness-2026-11-29); only a Beta/TestFlight scheme (`project.yml:95-96`); Create "For" menu shows dimmed "coming soon" chips when the server omits a format (`CreateView.swift:468-478`, string `create.chip_soon_a11y`); "Beta" label (`create.beta`, `CreateOptionsSheet.swift:178-195`); Android: "Buying credits is coming soon." (`strings_account.xml:139`), "Pro and Max plans are coming soon." (`strings_pass2.xml:51`, `WalletScreen.kt:91`), "unlimited (test account)" (`strings_account.xml:125`), "Test account. Your videos don't use credits." (`strings_ux2.xml:22`); global first-video budget message `first.err_budget` | E1, E8: deploy prod; hide unsupported chips; remove "Beta" word (or keep the format, not the label); a reviewer account with real credits (never the unlimited flag), listed in the review notes | A + O |
| 2.1(b) IAP complete and visible | IAPs must be complete, visible and reviewable | UNKNOWN | No StoreKit in the iOS project; `PURCHASES_LIVE = False` (`backend/lambdas/common/plans.py:22`); R266 pending | E9 | A |
| 2.2 Beta testing | No demos/betas in the Store | RISK | The word "Beta" on the Vertical format tile (above) | Remove the label; ship vertical as a normal format or hide it | A |
| 2.3 Accurate metadata | Description, screenshots, previews reflect the real app | UNKNOWN (not written yet) | Section D2 | Follow D2 | O + A |
| 2.3.3 Screenshots | Show the app in use, not title art, login page or splash | UNKNOWN | Existing captures: docs/media/r245, r249, r252, r253, r260, r263 are real app screens (Create, attach, options, credits, list); no iPad captures; no Spanish store set | Re-capture from the production build with a clean account (D2) | A |
| 2.3.6 Age rating honest | Answer age questions honestly | RISK | See A2 | A2 | O |
| 2.3.7 Metadata no prices/other | No prices, terms or trademarked words in name/subtitle/screenshots | UNKNOWN | name "VideoMK" (30 char limit OK) | Do not put "free", credit counts or prices in name/subtitle/keywords | O |
| 2.3.8 Appropriate for all audiences | Icons, screenshots, previews fit a 4+ rating | RISK | Screenshots will show cartoons and photos; avoid any frame with violence, weapons, alcohol or real people's faces other than stock | D2: choose neutral demo prompts | O |
| 2.3.10 No other platforms | No names/icons/imagery of other mobile platforms in the app or metadata | PASS (app) / RISK (metadata) | iOS strings: no "Android"/"Google Play" (scanned `Localizable.xcstrings`); Settings has no such word. The web privacy page names "iPhone and Android apps" (the Privacy URL is read by reviewers) | Keep Android out of the description, keywords and screenshots; optional: say "the apps" in the privacy text | O |
| 2.4.1 iPad | iPhone apps "should run on iPad whenever possible" | RISK | `TARGETED_DEVICE_FAMILY: "1,2"` (`project.yml:58`); `UIRequiresFullScreen` absent so multitasking is expected; layouts use `maxWidth: 640` centred columns (`SettingsView.swift:~106`); no iPad run ever captured | E10 | A |
| 2.5.1 Public APIs | Only public APIs | PASS | Imports: SwiftUI, PhotosUI, Photos, AVFoundation, Speech, UserNotifications, BackgroundTasks, AuthenticationServices; no private API | none | - |
| 2.5.4 Background services | Use background services only for intended purpose | PASS | `UIBackgroundModes: [fetch]` + `BGTaskSchedulerPermittedIdentifiers` (`project.yml:45-46`): BGAppRefresh "tell me when it is ready" and create queue (`MakingScreen.swift:156`, `CreateQueueApp.swift:193`); uploads use background URLSession (`RawUploads.swift:48`, `CreateQueueApp.swift:46`) which needs no mode; no audio/location/VoIP declared | In review notes: "fetch is used only to check whether a requested video finished and to post a local notification" | A |
| 2.5.14 Recording | Explicit consent and clear indication when recording | PASS | Mic only while the person holds dictation; live level panel, timer, haptics (`DictationPanelView.swift`, commit 6c018a0c); purpose string says so | none | - |
| 3.1.1 IAP for digital goods | Credits/subscriptions via IAP; bought credits may not expire; restore mechanism; no own unlock mechanisms | PASS today (nothing sold) / FAIL if shipped as designed | No purchase UI: `WalletView.swift:5-6` says "There is nothing to buy yet"; `PURCHASES_LIVE=False`; paid bucket never expires (`wallet.py:6,590`); free/daily/signup credits expire (allowed, they are not purchased); plan credits expire and are capped at 240 (`wallet.py:8`) | E9: see A5 payments checklist | A |
| 3.1.1(a) External links | Links to other purchase methods only via entitlement; "not required ... in their United States storefront apps" | RISK | In-app copy that mentions plans without a purchase path: `vclip.reason.plan` "Available on the %@ plan", `lib.err.storage_full` "choose a larger plan", `cx.see_plans`, `media.get_more_storage` (action `upgradeURL = nil`, `MediaView.swift:434`) | Phrase as facts, no call to action to buy elsewhere; when IAP exists the CTA opens the IAP sheet | A |
| 3.1.2 Subscriptions | Ongoing value, at least 7 days, across all devices; describe what the user gets for the price (3.1.2(c)); Terms/privacy links | UNKNOWN | No subscription yet; Terms/Privacy links exist in Settings and on sign-in (`signin.terms_md`) | E9: paywall shows price, period, what is included, Restore Purchases, links to Terms and Privacy, "cancel in Settings > Apple Account > Subscriptions" | A |
| 3.1.3(b) Multiplatform | Content bought elsewhere usable if the items are also available as IAP in the app | UNKNOWN | Web wallet "Get more" disabled "Coming soon" (`frontend/src/components/WalletPage.tsx:2`); R266 | Credits bought on the web may be used in the app ONLY IF the same packs and plans are also IAP in the iOS app, and the app does not mention the web purchase (outside the US storefront) | A |
| 3.2.x | Other business model issues | PASS | no gift cards, no loot boxes, no donations | none | - |
| 4.0 Design (HIG) | Not a guideline number in the page read (section 4 begins at 4.1) | PASS (judgement) | Native SwiftUI, Dynamic Type to AX, VoiceOver labels (`docs/DESIGN_BAR_2026.md`) | none | - |
| 4.1 Copycats | Own ideas, no impersonation | PASS | Original brand (docs/BRAND.md) | none | - |
| 4.2 Minimum functionality | More than a repackaged website | PASS | Native client with its own queue, uploads, dictation, player, editor | none | - |
| 4.3 Spam | No duplicate or indistinguishable apps | RISK (low) | AI video makers are a crowded category; the whiteboard/cartoon looks and My media are the differentiators | Say it in the review notes | O |
| 4.5.4 Push | Not required for function; no marketing without opt-in | PASS | No push at all: local notifications only after the person turns on "Tell me when it's ready" (`MakingScreen.swift:135`); no `aps-environment` entitlement, no Firebase | When push is added: separate marketing switch, off by default | A |
| 4.7 Mini apps/chatbots | Software not in the binary must follow 4.7.1-5 | N/A | The app does not host downloadable mini apps or chatbots | none | - |
| 4.8 Login services | If a third-party/social login is offered, offer an equivalent that limits data to name+email, allows hiding email, no ad tracking (Sign in with Apple qualifies); exempt: own account system only | FAIL in prod, PASS if iOS ships email-only on a client without Google | Build switches off (`project.yml:64-65`); `SocialAuth.swift:24` puts Apple first; custom drawn Apple button (`SignInView.swift:73-92`); prod Google on, Apple not; docs/AUTH_SOCIAL.md:205 (Managed Login lists every provider enabled on the client); iOS and Android share `MobileClient` (docs/AUTH_SOCIAL.md section 1) | E2 | O + A |
| 5.1.1(i) Privacy policy | Link in app and ASC; says what is collected, all uses, third-party protection, how to revoke consent and request deletion | RISK | Link in Settings (`legal.privacy_url`) and sign-in; policy is detailed but has mismatches (section C) | E6; ASC Privacy Policy URL = https://videomk.com/privacy | A + O |
| 5.1.1(ii) Permission | Consent before collecting user/usage data; paid functionality must not depend on granting data | RISK | Photo dates/locations default ON with two switches (`SettingsView.swift`); AI processing not consented (5.1.2(i)); "use ratings" profiling (policy section 17) has no in-app consent | E3 (include the profiling in the consent text or stop using ratings for marketing) | A |
| 5.1.1(iii) Minimisation | Prefer out-of-process picker over full Photos access | PASS | `PhotosPicker` everywhere (grep: no `PHAsset`, no `requestAuthorization(for: .readWrite)`); only `.addOnly` for Save to Photos (`VideoDetailView.swift:296`); no `NSPhotoLibraryUsageDescription` needed | none | - |
| 5.1.1(iv) Access | Do not trick people into consent | PASS | Permissions asked in context (mic on first hold, notifications when the switch is turned on, photos on Save) | none | - |
| 5.1.1(v) Account deletion | Account creation requires in-app deletion; no login if no significant account features | PASS (in app, complete) | Settings > Delete account (`SettingsView.swift:~92`, `DeleteAccountView.swift`, `AccountDeletion.swift`); backend deletes every store, then Cognito (docs/ACCOUNT_DELETION.md section 5); re-auth within 10 min and typed DELETE are allowed ("You may add steps to verify identity", Apple-Del); says how long it takes (65-75 min) as Apple-Del asks; Apple token revoke built behind `-c appleRevoke=1` (default OFF) and "never run against Apple" (ACCOUNT_DELETION.md section 9) | If Apple sign-in ships: turn `appleRevoke=1` on and test once with a real Apple ID; when subscriptions exist, show "billing continues through Apple, cancel first" (Apple-Del) | A + O |
| 5.1.1(v) Login only when needed | Let people use the app without login if no account features | RISK (low) | Create needs an account (credits, stored videos, first free video: memory first-video-decisions); sign-in screen loops a sample video (`SignInView`, `sample_signin.mp4`) so a reviewer sees value before signing up | Keep; reviewer notes explain the account is required to store videos and credits | - |
| 5.1.1(vii) Hidden Safari VC | Do not hide SFSafariViewController | PASS | Sign-in uses `ASWebAuthenticationSession` (`WebAuthenticator.swift`) | none | - |
| 5.1.2(i) Third-party AI disclosure and permission | Disclose where personal data is shared with third parties "including with third-party AI" and get explicit permission | FAIL | Providers in code: Anthropic Claude via Bedrock (script, photo/clip descriptions, safety), Cohere via Bedrock (My media search), Polly (narration text), OpenAI (`media_policy.py:401` moderation of photos/video contact sheets and text, `common/stt.py:75` speech to text of video audio and Better dictation, `engine/tts.py:155`), Gemini (`engine/clip_gen.py:18`, generic prompts only), Tavily (`api.tavily.com`, topic-derived query; policy says Tavily "may use search queries to improve its own service"), stock APIs. No consent anywhere in `Localizable.xcstrings` (scanned) | E3 | A |
| 5.1.2(ii) Repurposing | Data collected for one purpose not repurposed without consent | RISK | Use ratings from request text feed marketing/credits decisions (privacy.ts "How we analyse the use of VideoMK") | Either drop marketing use or get consent in the same sheet | O decision |
| 5.1.2(iii) No surreptitious profiling | Do not secretly build a user profile | RISK | Profiling is disclosed in the policy (section 17) but not in the app | Same | O decision |
| 5.1.2(vi) Camera/Photo API data | Not for marketing, advertising or use-based data mining | RISK | Photos are used only to make the video (policy); the use ratings use request text and options, not photo data | State in the policy that photo content is never used for ratings | A |
| 5.1.3 Health | n/a | N/A | none | none | - |
| 5.1.4 Kids | Kids Category apps: no third-party analytics/ads; apps collecting minors' data need a policy and compliance | RISK (low) | Not a Kids Category app; MIN_AGE 16 (`legal.ts`); children appear in the owner's own family photos; no analytics/ads | Do not pick the Kids Category; no "for kids" words in metadata (2.3.8); policy "Children" section already says 16+ | O |
| 5.2.1 / 5.2.2 IP | No protected third-party material | RISK (low) | Stock libraries credited (Pexels, Pixabay, Unsplash, Openverse, NASA, Wikimedia; Terms "Pictures, clips, music and voices"); cartoon characters are original (docs/CHARACTER_LIBRARY.md); music: docs/MUSIC.md | Keep credits in descriptions; do not show trademarked brands in screenshots | A |
| 5.2.3 Download media from third-party sources | No ability to save/convert media from third-party sources | PASS | Only the person's own media and their own videos | none | - |
| 5.6 Developer code of conduct | Honest conduct, no manipulation, accurate developer identity (5.6.2) | PASS | Company identity on the legal pages | Make the ASC seller name match "Agilegency Ltd" | O |
| 5.6.1 Reviews | "Use the provided API to prompt users to review ... we will disallow custom review prompts" | FAIL | `RatingPromptView.swift:1-35` (custom sheet, "Not really" gating); inert only while `RatingPrompt.appID == "0000000000"` (`RatingPrompt.swift:10`) | E7 | A |

### A2. Technical and submission requirements

| Item | Requirement (source) | Status | Evidence | Fix | Who |
|---|---|---|---|---|---|
| Xcode / SDK | "Apps uploaded to App Store Connect must be built with Xcode 26 or later, using an SDK for iOS 26" from April 28, 2026 (Apple-Req). Nothing newer is listed on that page on 2026-11-30 | PASS | `xcodebuild -version` on this Mac: Xcode 26.6, iphoneos SDK 26.5 (a version check only, no build) | Re-check the page before each submission | A |
| Deployment target | "iOS and iPadOS apps ... must target iOS 13 or later" from Sept 9, 2026 (Apple-Req) | PASS | deployment target 17.0 (`project.yml:11-12`) | none | - |
| Privacy manifest present | `PrivacyInfo.xcprivacy` in the app | PASS (exists) | `mobile/ios/VideoMK/PrivacyInfo.xcprivacy`; `NSPrivacyTracking` false, no tracking domains | see A3, A4 | - |
| Third-party SDK manifests/signatures | Each SDK must carry its own manifest | PASS | No third-party packages: only the local `VideoMKCore` (`project.yml:7-9`, `Package.swift`, no remote dependencies) | Keep it that way; adding Firebase later brings its manifest | - |
| Required reason APIs | Declare reason per category; undeclared = not accepted (Apple-RR, from 1 May 2024) | FAIL | A4 | E5 | A |
| Export compliance | `ITSAppUsesNonExemptEncryption` avoids per-submission questions; developer is responsible for the claim (Apple-Export) | PASS | `Info.plist` `ITSAppUsesNonExemptEncryption = false` | HTTPS and SHA-256 PKCE only: standard exempt use; confirm in ASC's encryption questions once | O |
| ATT | Tracking needs ATT consent | PASS | No tracking, no advertising ID, no ATT string (`NSPrivacyTracking false`); policy says no ad trackers | none | - |
| Purpose strings | Specific, accurate | PASS | Microphone: "only while you hold dictation on ..."; Speech: "Where your iPhone supports it, this happens on the device"; Photos add-only: "only when you tap Save to Photos" (`Info.plist`, localised in `InfoPlist.xcstrings`) | Speech string: add "otherwise Apple processes the audio" because `Dictation.swift:98` uses the server when the device model is missing | A |
| Missing strings | Strings only for APIs used | PASS | No camera, location, contacts, Face ID, local network APIs used (grep) | none | - |
| Entitlements | Only needed ones | PASS | No entitlements file at all; Sign in with Apple is web-based (no capability), no push, no App Attest yet | Add Sign in with Apple capability to the App ID in the developer portal only if the native button is ever used (docs/AUTH_SOCIAL.md section 3 point 1 asks for it as Primary App ID) | O |
| Orientation | Portrait iPhone; iPad all four | PASS | `Info.plist` | with E10 | - |
| TestFlight vs review | The reviewer uses the production-configured build, a clean device and region, no QA tokens | RISK | TestFlight builds use Beta (QA backend); the App Store build needs `Release` values and its own scheme | Create a `VideoMK-AppStore` scheme archiving `Release`; run the whole flow once on a TestFlight build of THAT configuration with the reviewer account | A |
| Age rating | New questionnaire; answer by 31 Jan 2026 (Apple-Req); tiers 4+ 9+ 13+ 16+ 18+; "User-generated content" alone = 4+, "Social media" = 13+; Apple-Age does not address AI-generated content | UNKNOWN (answers unrecorded) | Answers for this app: In-app controls none; UGC: Yes (ASRG 1.2 names AI creation apps; zero rating cost); Social media No; Messaging No; Unrestricted web access No; Advertising No; Profanity/crude humour None; Horror None (set Infrequent only if the owner wants to allow it); Violence cartoon/realistic: None (the safety gate stops graphic violence; history topics may show infrequent cartoon violence: choose Infrequent for cartoon or fantasy violence if the owner wants the honest option, result 9+); Sexual None; Medical/wellness None; Gambling/contests None. Terms say 16+ (`legal.ts`): Apple-Age does not list an override; check ASC for one before relying on it (UNVERIFIED) | Record answers; recheck in ASC | O |
| Age assurance laws | Texas (from 1 Jan 2026) and, per later Apple posts seen only as snippets, Utah and Louisiana: use the Declared Age Range API, the Significant Change API, handle consent-revocation notifications (Apple-TX) | UNKNOWN | The app does not call any of them (grep: none) | Owner decision: implement a minimal Declared Age Range check (block under 16 per Terms) or exclude those storefront regions until done. Read Apple's current posts before deciding (the June 2026 Texas update was not opened) | O + A |
| DSA trader status | Required for EU distribution (Apple-Req, since 17 Feb 2025) | UNKNOWN | not in repo | O: confirm trader status in ASC (company address and phone are public on the product page) | O |
| Screenshots | iPhone: at least one 6.9-class "Dynamic Island (medium)" set (1179x2556 or 1206x2622); iPad: at least one 13" set only if the app runs on iPad; up to 10 each; PNG/JPEG, no alpha (Apple-Shots) | UNKNOWN | no store sets exist | D2 | A |

### A3. App Privacy ("nutrition label") answers derived from the code

Rule (Apple-PrivDef): "Collect" = data leaves the device and is kept readable longer than needed to answer the request; on-device-only data is not collected; data a third party processes counts if it can access it longer than the real-time request. Declare conservatively. Tracking: **No** for every row (no linking with third-party data for ads, no data broker). Data used for tracking: none. The "optional disclosure" exception does not apply to anything below (collection is not infrequent and per-use).

| Apple data type | Collected? | Linked to the person | Purposes | Basis in the code |
|---|---|---|---|---|
| Contact Info > Email Address | Yes | Yes | App Functionality; Developer's Advertising or Marketing (only if offers/news email is sent, privacy.ts section 17) | Cognito account; Google/Apple login |
| Contact Info > Name | Yes (Google login; Apple sends it once) | Yes | App Functionality | privacy.ts "Sign in with Google or Apple" |
| User Content > Photos or Videos | Yes | Yes | App Functionality | uploads, My media (originals kept until deleted), videos made |
| User Content > Audio Data | Yes, conservatively (Better dictation recording sent to OpenAI, not stored by us; and audio of videos with "use sound" transcribed) | Yes | App Functionality | `dictation_api.py`, `common/stt.py`; if Better dictation is switched off for v1.0 and video sound is off, this can be No (owner decision) |
| User Content > Customer Support | Yes | Yes | App Functionality | Feedback form, support email (`FEEDBACK.md`) |
| User Content > Other User Content | Yes | Yes | App Functionality; Analytics (use ratings) | prompts, answers, edits, plan text, 90-day workflow records |
| Search History | Yes | Yes | App Functionality | My media search words |
| Location > Coarse Location | Yes (optional, default ON) | Yes (rounded coordinates can sit in the 90-day workflow record) | App Functionality | `docs/PHOTOS.md`, privacy.ts "Photo time and approximate place": rounded to about 1 km, which is under 3 decimals so Apple counts it as COARSE (Play counts it as PRECISE, B2) |
| Identifiers > User ID | Yes | Yes | App Functionality | Cognito sub |
| Identifiers > Device ID | Not yet; Yes once App Attest/DeviceCheck ships | Yes | App Functionality (fraud prevention) | privacy.ts "Device and network checks"; none in the app today |
| Usage Data > Other Usage Data | Yes | Yes | Analytics; Developer's Advertising or Marketing | "use ratings" per account (privacy.ts section 17) |
| Diagnostics > Other Diagnostic Data | Yes | Yes (logs carry the account id) | App Functionality | 14-day technical and error logs with IP |
| Purchases > Purchase History | Not yet; Yes when IAP ships | Yes | App Functionality | wallet ledger |
| Financial Info | No (Apple holds payment data; web Stripe is outside the app) | - | - | no card data in the app |
| Health, Sensitive Info, Contacts, Browsing History, Surroundings, Body | No | - | - | not read by the app; note photos may incidentally contain sensitive scenes, which is covered by "Photos or Videos" |

Also set: Privacy Policy URL https://videomk.com/privacy; Privacy Choices URL optional (https://videomk.com/delete-account is a fit).

The shipped manifest declares only Email Address, Other User Content, Photos or Videos (`PrivacyInfo.xcprivacy:8-40`). It must carry the same list as the label (E5).

### A4. Required reason APIs for our own code

Rule: Apple-RR (read 2026-11-30): "apps that don't describe their use of required reason API in their privacy manifest file aren't accepted by App Store Connect"; the reason must reflect real use. The categories are the five Apple lists (file timestamp, system boot time, disk space, active keyboards, user defaults, as confirmed by the search result quoted in section F). The exact reason codes are on a JS-only Apple page that could not be read; the codes below are UNVERIFIED and must be checked against Xcode's Privacy Report before the upload.

| Category | Our use | Proposed declaration | Verified? |
|---|---|---|---|
| `NSPrivacyAccessedAPICategoryUserDefaults` | 32 call sites (`AppModel.swift`, `MakingScreen.swift`, `UploadGate.swift`, `OptionsRules.swift`, `Localization.swift`, `BetterDictation.swift`, `Photos.swift`, `CreateModels.swift`, `RawUploadAdvice.swift`, `RatingPrompt.swift`): app-only settings | `CA92.1` ("access info from within the app itself": the Microsoft MAUI page summarises it that way) | partly (secondary source) |
| `NSPrivacyAccessedAPICategorySystemBootTime` | `ProcessInfo.processInfo.systemUptime` for dictation timing (`Dictation.swift:289`) | `35F9.1` (measure elapsed time) | UNVERIFIED |
| `NSPrivacyAccessedAPICategoryActiveKeyboards` | `UITextInputMode.activeInputModes` (`Dictation.swift:294`) | `3EC4.1` (own-app keyboard customisation) | UNVERIFIED |
| `NSPrivacyAccessedAPICategoryFileTimestamp` | not found: only `fileSizeKey` resource values (not a timestamp) | none (re-scan after the fix) | scanned |
| `NSPrivacyAccessedAPICategoryDiskSpace` | not found (no `volumeAvailableCapacity*`, `systemFreeSize`) | none | scanned |

### A5. Payments checklist for R266 (iOS)

For the builders of the iOS purchase (rules as read in ASRG 3.1.1, 3.1.2, 3.1.3(b), 2.1(b), 2.3.2, 5.6):
1. StoreKit products: consumable credit packs (bought credits go to the existing never-expiring `paid` bucket; ASRG: "Any credits ... purchased via in-app purchase may not expire") and auto-renewable plans. Do not let the bought bucket expire, be capped or be forfeited by a plan change. The 240 cap on plan credits (`wallet.py:8`) is acceptable only if the plan's monthly bundle is described as a monthly allowance, never as credits the person bought.
2. A Restore Purchases control (ASRG 3.1.1 "restore mechanism"); entitlement from the server by transaction id (the repo already has `grant_paid(ref)` idempotent by transaction).
3. Paywall: what the person gets for the price (3.1.2(c)), price and period from StoreKit (never hard-coded), Terms and Privacy links, cancel instructions. Subscription ongoing value 7 days or longer, across devices (3.1.2(a): web and apps share the account).
4. No mention of, or link to, buying on the web inside the iOS app (3.1.3), except that the US storefront is exempt (3.1.1(a): "not required ... in their United States storefront apps"; verify the current rule before using it). Credits bought on the web and used in the app are allowed only if the same items are also IAP in the app (3.1.3(b)).
5. Reviewer can reach the IAP: demo account, sandbox, IAP screenshot per product in ASC (2.1(b)); the Credits sheet must not be a dead end (`wallet.none` today).
6. Deleting the account with an active subscription: tell the person billing continues and offer `showManageSubscriptions` (Apple-Del).
7. App Store Server Notifications V2 to the backend for refunds, renewals and revocations (the backend already has store-verification hooks per `plans.py:22`; not verified here).

---

## B. GOOGLE PLAY

### B1. Policy table

| Policy | Rule (source) | Status | Evidence | Fix | Who |
|---|---|---|---|---|---|
| Target API level | New apps and updates must target API 36 from 31 Aug 2026 (extension to 1 Nov 2026) (GP-Target) | PASS | `targetSdk = 36`, `compileSdk = 37`, `minSdk = 26` (`app/build.gradle.kts:42-45`) | Re-check around Aug 2027 | - |
| 16 KB page size | Apps targeting 35+ must support 16 KB pages; updates blocked from 1 Feb 2027 otherwise (GP-16K) | PASS (self-reported) | `docs/ANDROID_RELEASE.md` section 4: no own native code, the one AndroidX `.so` is 16 KB aligned (`zipalign -c -P 16`). GP-16K: Kotlin/Java-only apps "already support 16 KB devices". I did not rerun the check | Run `zipalign -c -P 16 -v 4` on the release APK once before upload and record it | A |
| Billing Library | Version 7 deadline 31 Aug 2026 (extension 1 Nov 2026): new apps and updates need 8+ now; 9's deadline is 31 Aug 2028 (GP-Bill) | FAIL (not built) | No billing dependency in `app/build.gradle.kts`; `docs/ANDROID_RELEASE.md` section 8.3 says Play Billing is not built | Use 8.x or 9.x from the start (E9); manifest must carry `com.google.android.play.billingclient.version` (GP-Bill FAQ) | A |
| Payments | Play Billing required for in-app digital goods (section 2); no steering to other payment methods (section 4); virtual currency only within the app for which bought (section 5); clear price/terms (section 6) (GP-Pay) | RISK | No purchase UI: `wallet_buying_soon` "Buying credits is coming soon." (`strings_account.xml:139`). Credits are one pool across web, iOS and Android; section 5 wording ("within the app ... for which they were purchased") needs a written position for credits bought on Play and spent in the web app (UNKNOWN) | E9; ask Play support/policy via Play Console help about cross-platform credits before launch; no "buy on the web" text in the Android app | A + O |
| Subscriptions | Terms and pricing clear and accurate (GP-Pay section 6) | UNKNOWN | none yet | paywall as in A5 item 3, plus cancel path (Play subscriptions page) | A |
| Data safety | Truthful form; collect = off-device; sharing excludes service providers and user-initiated transfers (GP-DS) | RISK | B2 | E12 | O |
| Privacy policy | Required for the form | PASS | https://videomk.com/privacy | fix mismatches (C) | A |
| Account deletion | In-app path AND a web link that works without reinstalling the app, names the app/developer, discoverable (GP-Del) | PASS (in app) / RISK (web) | In app: Settings > Delete account (docs/ACCOUNT_DELETION.md, Android `DeleteAccount*`); web page https://videomk.com/delete-account says "The website has no delete button yet: use the email route" (`frontend/src/data/legal/delete.ts`) | The email route is accepted by Google's text only as a "support flow"; safer: add a web form (email + code) that starts the same backend deletion; enter the URL in Data safety | A (S-M) + O |
| AI-Generated Content | Apps that generate content with AI "must contain in-app user reporting or flagging features"; developers should use reports for moderation (GP-AI) | FAIL | No report UI on Android or iOS; `docs/ANDROID_RELEASE.md` section 6 admits "The app currently has no report button" | E4 | A |
| UGC | UGC must be visible to other users; then terms acceptance, report and block, moderation (GP-UGC) | PASS (likely not in scope) | Videos are private; Share hands a file to the OS share sheet (`VideoDetailScreen.kt:374`); GP-UGC does not say how share-sheet-only output is treated (not addressed on the page) | Treat as covered by the AI policy; keep terms acceptance on sign-in | - |
| Permissions: photos/videos | One-time/infrequent use must use the system photo picker, not `READ_MEDIA_IMAGES`/`VIDEO` (GP-Photo, search snippet) | PASS | Manifest has no `READ_MEDIA_*`; `PickMultipleVisualMedia` (`MediaScreen.kt:113`, `AddPhotosSheet.kt:103`) | none | - |
| Permissions: RECORD_AUDIO | Runtime permission for dictation | PASS | asked on first mic press (`CreateScreen.kt:289`) | Disclose in Data safety (B2) | - |
| Permissions: POST_NOTIFICATIONS | Ask in context | PASS | asked when the person turns "Tell me when it's ready" on (`MakingUi.kt:259`) | none | - |
| Foreground service types | Declare each type in Play Console with a demo video; `dataSync` use cases are Upload/Download or Backup (GP-FGS) | RISK | Manifest: `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC`, `RawUploadService` and WorkManager's `SystemForegroundService`, both `dataSync` (`AndroidManifest.xml:9-12,76-86`); `docs/ANDROID_RELEASE.md` says "No foreground services" (stale) | Declare "Network transfer: Upload or download"; record a video: add a large video to My media, show the notification; fix the doc | O + A |
| Families / target audience | Not designed for children: choose adult age groups; a listing with "youthful animation or young characters" can be rejected even so (GP-Fam, snippet) | RISK | Cartoon characters are the product; Terms MIN_AGE 16; `docs/ANDROID_RELEASE.md` says "13+ (or 18+)" | Select 16-17 and 18+ only (matches Terms); keep cartoons off the icon and feature graphic; no "kids" wording | O |
| Content rating (IARC) | Honest questionnaire, UGC and AI questions | UNKNOWN | answers in `docs/ANDROID_RELEASE.md` section 6 are drafts | B3 | O |
| Ads | Declare | PASS | No ads, no ad SDK, no advertising ID | "No ads" | O |
| News/health/government/financial | n/a | N/A | none | declare No | O |
| Pre-launch report | Run on internal test uploads | UNKNOWN | not run | Run on the first internal upload; fix crashes at launch with a sign-in wall (give credentials in App access) | O |
| New-account closed test | Personal accounts created after 13 Nov 2023 must run a closed test with at least 12 testers opted in for 14 days (GP-Test); GP-Test says nothing about organisation accounts | UNKNOWN | `docs/ANDROID_RELEASE.md` section 1 says organisation accounts are exempt (not on the page I read); the account type is not recorded anywhere in the repo | O: open Play Console > Dashboard; if it asks for a closed test, start it today (14-day lead time) | O |

### B2. Data safety answers derived from the code (replace the 24 Nov draft)

| Data type (Play) | Collected | Shared | Purpose | Note |
|---|---|---|---|---|
| Email address | Yes | No | Account management | Cognito |
| Name | Yes (Google login) | No | Account management | |
| User IDs | Yes | No | App functionality, account management | Cognito sub |
| Photos | Yes | No | App functionality | to make the video; My media |
| Videos | Yes | No | App functionality | up to 20 GB originals in My media; clips analysed |
| Voice or sound recordings | **Yes** (draft says No) | No (OpenAI processes for us; see below) | App functionality | Better dictation clip (Pro/Max) and audio of videos with "use sound"; Android's own recogniser output is text only. Remove only if both features are off at launch |
| Other user-generated content | Yes | See note | App functionality | prompts, edits; Tavily gets a topic-derived query |
| Approximate location | No | | | |
| **Precise location** | **Yes** (draft says No) | No | App functionality | GP-DS: approximate = an area of 3 square kilometres or more. Rounded to about 1 km is below that, so Play counts it as PRECISE. Optional switch "Use photo locations" (default on); no location permission requested |
| Search history | Yes | No | App functionality | My media searches |
| App activity (other actions) | Yes | No | Analytics | "use ratings" |
| Diagnostics (other) | Yes | No | App functionality | 14-day logs |
| Purchase history | When Play Billing ships | No | App functionality | |
| Device or other IDs | No (Yes when Play Integrity ships) | | Fraud prevention | |
| Encrypted in transit | Yes | | | HTTPS only (`network_security_config`) |
| Deletion | Yes: in app and web URL https://videomk.com/delete-account | | | |
| Sharing note | AWS, Bedrock models, Polly and OpenAI act as service providers processing on our behalf (not "sharing" per GP-DS). Tavily "may use search queries to improve its own service" (privacy.ts), which is not on our behalf: either obtain a no-retention/no-training commitment from Tavily or declare "Other user-generated content: shared" | | | |

### B3. Content rating and declarations

Category Utility/Productivity. AI content: Yes (generates videos from user prompts). UGC shared with other users: No (private; share sheet and opt-in web link). Violence/sex/drugs/gambling: none (safety gate). Target audience: 16-17 and 18+. Ads: No. App access: reviewer credentials (D3). Foreground service declaration: B1. Photo/video permission declaration: not needed (picker).

---

## C. WEB AND LEGAL: published text versus real behaviour

Pages: `frontend/src/data/legal/privacy.ts` (and `.es.ts`), `terms.ts`, `support.ts`, `delete.ts`; `legal.ts` (company, contact, MIN_AGE 16, effective 27 Nov 2026).

| # | Published statement | Real behaviour (evidence) | Severity | Fix |
|---|---|---|---|---|
| C1 | Processors list (privacy.ts:49 "Who processes your data") names AWS, Bedrock, Polly, Tavily, stock libraries, Apple/Google. **OpenAI is not named.** | OpenAI receives: contact sheets of the person's photos/video frames and text for moderation (`common/media_policy.py:401`, `vidup_analyse.py:79,83,89`, `object_maker.py`, `image_ondemand.py:130`), audio of videos with sound and Better dictation clips for transcription (`common/stt.py:75`, `dictation_api.py`), possibly TTS (`engine/tts.py:155`). Gemini (`engine/clip_gen.py:18`) gets generic prompts only | High (5.1.1(i), 5.1.2(i), Play Data safety) | Name OpenAI (moderation and speech to text) and Google (generic clip generation, no personal data) with what each receives and its retention; confirm with each provider's current API terms that content is not used for training (UNVERIFIED here) |
| C2 | "Voice input ... We receive only the text, never the audio." (privacy.ts:65) | Better dictation (Pro/Max) sends a recording to our server and on to OpenAI; "The audio is never stored and never logged" (`dictation_api.py` docstring). Videos with "use sound" are transcribed too | High | Rewrite: phone recogniser (Apple/Google) by default; with Better dictation or video sound the audio reaches our server and a speech provider, is not stored by us |
| C3 | Sharing: "on iPhone it is a link that stops working after about an hour" (privacy.ts:104) | iPhone shares the MP4 file (`VideoDetailView.swift:340-357`); web share link exists only on web and is opt-in, revocable (`docs/SHARE_PREVIEWS_2026-11-28.md`: iOS/Android still share the MP4) | Medium | Say: both apps share the video file; the web app can create an optional public link that you can switch off |
| C4 | My media is described for photos; retention table has "My media photos ... until you delete them" | Library VIDEOS (original files, per-file limit 2 GB in the doc, up to the plan's byte cap; the task brief speaks of uploads up to 20 GB) are kept until deleted (`docs/MEDIA_VIDEOS_RAW_2026-11-29.md`, section on delete); prepared clips are kept 14 days (`vidup_stack.py:94`); long-video originals 7 days, results 30 days (`lv_stack.py:110-112`); digests 30 days (`docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md:15`) | Medium | Add these rows to the table in "How long we keep data" |
| C5 | "Photos ... up to 500 per video (photos and videos together)" | iOS caps at 100 per attach (`README.md` "up to 100"), server limits per plan | Low | Say "up to the limit of your plan" |
| C6 | "Credits: No payment feature exists yet" (privacy.ts "What we collect"); Terms "Buying credits is not available yet" (terms.ts:30) | True today; becomes false when R266 ships | Blocking at launch | Rewrite with the purchase flow; list Apple/Google/Stripe as payment processors; keep the Apple third-party-beneficiary clause (terms.ts:80) |
| C7 | "In the apps we may ask Apple (App Attest, DeviceCheck) or Google (Play Integrity)" | No App Attest/DeviceCheck code in the iOS app, no Play Integrity in Android (`ANDROID_RELEASE.md` section 8.4) | Low | Fine ("may"); update when built |
| C8 | Delete page: "The website has no delete button yet" (delete.ts:7) and privacy.ts section 13 | Play wants a web request path that works without the app (GP-Del) | Medium | Add the web request form or keep email as the stated path and note both in the Data safety answer |
| C9 | Profiling by "use ratings" for marketing and credits (privacy.ts "How we analyse the use of VideoMK") | No in-app notice or consent (5.1.2(ii)/(iii)) | Medium | In-app consent line (E3) or stop using ratings for marketing |
| C10 | "VideoMK is for people aged 16 and over" (Children section, `MIN_AGE`) | Play target audience draft says 13+; Apple age rating is content based | Low | Align store forms to 16+ (B1, A2) |
| C11 | Privacy URL is read by reviewers; it names "iPhone and Android apps" | 2.3.10 applies to the app and metadata | Low | Optional: "our apps" |
| C12 | EULA | Terms are our own, with Apple's third-party-beneficiary clause; no Apple "standard EULA" statement | Low | Use Apple's standard EULA in ASC (default) and still link Terms in the app; a custom EULA must meet Apple's minimum terms (Schedule 2 / Exhibit: not read, UNVERIFIED) |

Support URL https://videomk.com/support (exists; has "Report a video" and contact), marketing URL https://videomk.com/, privacy URL https://videomk.com/privacy, deletion URL https://videomk.com/delete-account: all exist as Astro pages.

---

## D. REVIEW PACKAGE

### D1. App Review notes to paste (edit the bracketed parts)

```
VideoMK makes a narrated video from a prompt the person types or dictates, optionally using their own photos and videos
(system picker; or the in-app "My media" library). Generation runs on our servers; the person watches, edits, downloads
or shares the finished video.

DEMO ACCOUNT (sign in with "Use email"): [email] / [password]. It has [N] credits (the app shows the exact credits of each video before it starts).
It is a normal account, not an unlimited one. The backend is live in [region] for the review.
Sign in with Apple and Google: [if live, say which; if iOS is email-only, say so].

HOW TO TEST: tap the composer, type "A short video about how rainbows form", choose 1 minute, tap Create. The video appears
in the list in about [5] minutes; the "Tell me when it's ready" switch posts a local notification (no push is used).
Photos: tap the photo button, pick 3 photos, Create.

AI AND SAFETY: every request is checked before generation by a language-model safety check plus rules; photos and video
frames are checked by a vision model and a moderation service before use; blocked requests are refused and not charged;
repeated violations pause the account. Videos are labelled "Made with AI" in Info. Videos are private to the account;
the person can share the file with the system share sheet. To report a video: video menu > Report this video [E4];
we respond within 2 working days at hello@videomk.com.

THIRD-PARTY AI: the first time a person creates a video the app asks permission to process their prompt, photos and audio
with AI services (Amazon Bedrock models, OpenAI for speech and moderation, a web-search service for current facts) [E3].
These providers are contractually not allowed to train on the content.

PURCHASES [after R266]: credits and plans are sold only through in-app purchase; sandbox: [sandbox Apple Account].
Bought credits never expire; free credits do. Restore Purchases is in Settings.

DELETE ACCOUNT: Settings > Delete account > type DELETE > re-enter password. Everything is deleted; sign-in is removed within
about an hour.

CONTACT: hello@videomk.com, [phone for the reviewer, if ASC asks]. Not a Kids Category app; minimum age 16.
Permissions: microphone and speech recognition only while dictating; Photos add-only only for "Save to Photos";
notifications only when the person turns on "Tell me when it's ready". Background fetch only checks if a requested video finished.
```

### D2. App Store metadata checklist

| Field | Value or rule |
|---|---|
| Name | VideoMK (30 chars max, no prices or trademarks: 2.3.7) |
| Subtitle | 30 chars, no price or "kids" (2.3.7, 2.3.8) |
| Description | What it does; says the app uses AI and that photos and audio are processed by AI services; mentions in-app purchases when they exist (2.3.2); no Android/other platforms (2.3.10); no "beta" or "coming soon" |
| Keywords | 100 chars; no competitor names, no prices |
| Support URL | https://videomk.com/support |
| Marketing URL | https://videomk.com/ |
| Privacy Policy URL | https://videomk.com/privacy (after C fixes) |
| Screenshots | iPhone: required set "Dynamic Island (medium)" 1179x2556 or 1206x2622, 1 to 10; iPad 13" 2064x2752 required only if iPad stays supported (A1 2.4.1, E10). Show the app in use (2.3.3). Capture from the production build with a clean demo account; English now, Spanish optional |
| Preview video | optional (15-30 s in the usual spec, not re-read today: UNVERIFIED) |
| Category | Photo & Video (primary), Productivity (secondary); not Kids |
| Age rating | answers in A2 |
| App Privacy | answers in A3 |
| Export compliance | `ITSAppUsesNonExemptEncryption = false` already set |
| Sign-in info | demo account |
| IAPs | each product needs name, price tier, screenshot of the paywall |
| DSA trader | confirm |
| Version/What's new | 1.0 plain description |

### D3. Google Play metadata checklist

Store listing: name (30), short (80), full (4000) text with the same AI disclosure; icon 512x512; feature graphic 1024x500 (no young-looking characters, GP-Fam); phone screenshots 2 to 8; category Video Players & Editors or Productivity; contact email hello@videomk.com; website; privacy policy URL. Data safety: B2. Content rating: B3. Target audience: 16-17 and 18+. App access instructions: reviewer email/password with credits on the production stack (docs/ANDROID_RELEASE.md section 6 says the same). FGS declaration: B1. Account deletion URL: https://videomk.com/delete-account. Pre-launch report on the first internal build. Staged rollout 20%.

---

## E. FIX LIST

### E.1 Must fix before submission (blocking)

| ID | Fix | Effort | Files to change |
|---|---|---|---|
| E1 | Deploy prod; fill `VMK_API_BASE/AUTH_DOMAIN/CLIENT_ID` for Release and Android `vmkProd*`; resolve prod Bedrock 5.5 quota 0; add `VideoMK-AppStore` scheme (archive `Release`); reviewer account with credits exempt from the first-video budget | L | `mobile/ios/project.yml`, `mobile/ios/scripts/testflight.sh` (new variant), `mobile/android/app/build.gradle.kts`, backend deploy (O: Bedrock quota case) |
| E2 | Sign in with Apple live on prod: Services ID + key (O), `-c socialApple=1 -c appleRevoke=1` deploy, test revoke once; ship iOS with `VMK_AUTH_APPLE=YES VMK_AUTH_GOOGLE=YES`; or a separate email-only iOS app client | M | `docs/AUTH_SOCIAL.md` steps, `backend/backend_stack.py`/`social_auth.py` (client list), `mobile/ios/project.yml:64-65` |
| E3 | AI consent sheet + Settings row (iOS and Android), server-stored consent version, withdraw; extend to profiling or drop profiling for marketing | M | `mobile/ios/VideoMK/CreateView.swift`, `SettingsView.swift`, Localizable strings (en/es), Android `CreateScreen.kt`/settings, `backend/lambdas/account_api.py` or flags table |
| E4 | "Report this video" (iOS, Android, web watch page and share page), kind `content_report` with video id, reviewed within 2 working days | S | `FeedbackView.swift`, `VideoDetailView.swift`, Android `VideoDetailScreen.kt`, `frontend/src/lib/feedback.ts`, `backend/lambdas/feedback_api.py`, `share_page.py` |
| E5 | Privacy manifest: add `NSPrivacyAccessedAPITypes` (A4) and the collected data types of A3 | S | `mobile/ios/VideoMK/PrivacyInfo.xcprivacy` |
| E6 | Correct policy and terms: C1-C6, C8, C9; same in Spanish | M | `frontend/src/data/legal/privacy.ts`, `privacy.es.ts`, `terms.ts`, `terms.es.ts`, `delete.ts` |
| E7 | Remove custom rating sheet; use `requestReview` after a finished video | S | `mobile/ios/VideoMK/RatingPromptView.swift`, `AppModel.swift`, `RatingPrompt.swift` |
| E8 | Hide unsupported format chips; remove "Beta" word; Android "coming soon" strings and "(test account)" lines out of any reviewer-visible state; sort out dead ends ("Get credits" with nothing to buy) | S | `CreateView.swift:468-478`, `CreateOptionsSheet.swift:178-195`, `Localizable.xcstrings`, Android `strings_account.xml`, `strings_pass2.xml`, `WalletScreen.kt:91`, `CreateScreen.kt:648` |
| E9 | IAP (iOS) and Play Billing 8+ (Android) to A5 and B1; web Stripe stays outside the apps; credit-pack/plan copy per A5 | L | R266 (design), `backend/lambdas/common/plans.py`, `wallet.py`, iOS and Android purchase code |
| E10 | iPad decision: `TARGETED_DEVICE_FAMILY "1"` for v1.0, or an iPad pass plus 13" screenshots | S | `mobile/ios/project.yml:58` |
| E11 | Age rating answers; age-assurance decision for Texas/Utah/Louisiana | M | ASC (O); optional Declared Age Range in `AppModel.swift` |
| E12 | Data safety form (B2), content rating (B3), target audience, FGS declaration with video, deletion URL | S | Play Console (O); `docs/ANDROID_RELEASE.md` (stale: foreground services, location, audio) |

### E.2 Should fix

| ID | Fix | Effort | Files |
|---|---|---|---|
| E13 | Speech purpose string: add that audio may be processed by Apple when not on device | S | `mobile/ios/VideoMK/InfoPlist.xcstrings`, `project.yml:50` |
| E14 | Web account-deletion request form (no app needed) for Play | M | `frontend/src/pages/delete-account.astro`, `backend/lambdas/account_api.py` |
| E15 | Neutral wording for plan upsell lines until IAP exists (`vclip.reason.plan`, `lib.err.storage_full`) | S | `Localizable.xcstrings` |
| E16 | Run `zipalign -c -P 16` on the release APK and record it | S | evidence only |
| E17 | Tavily: no-retention commitment, or declare sharing | S | contract/owner; `privacy.ts` |
| E18 | Replace the iPhone-only privacy sentence "iPhone and Android apps" on the policy page by "our apps" | S | `privacy.ts` |

### E.3 Owner actions

1. Apple: Sign in with Apple Services ID, Team ID 39ANXJNUTL and `.p8` key to the lead (docs/AUTH_SOCIAL.md section 6); Paid Apps agreement, bank, tax, Small Business Program (R135); DSA trader status; seller name matches Agilegency Ltd; App Store Connect app record; privacy, age rating answers; support/marketing/privacy URLs; decide iPad (E10), age-assurance regions (E11), profiling for marketing (E3).
2. Google: check Play account type and whether the 12-tester/14-day closed test applies (Dashboard); Data safety, content rating, target audience, FGS declaration and video; app access credentials; Google OAuth for QA if wanted.
3. Prod: Bedrock Claude 5.5 quota case (memory prod-readiness-2026-11-29); one decision on cross-platform credits with Play (GP-Pay section 5).
4. Providers: confirm OpenAI, Tavily, Google API terms (no training, retention) in writing; supply the text the policy may quote.

---

## F. What could not be verified

1. Exact required-reason **codes** (35F9.1, 3EC4.1; CA92.1 only via a secondary page): Apple's per-category page is JavaScript-only; the page read gives the rule but not the codes. Check in Xcode's Privacy Report.
2. Apple's age rating questionnaire wording for AI content: the page read does not address it; whether an age-rating override exists is UNVERIFIED.
3. Apple's June 2026 Texas update and the Utah/Louisiana posts: seen only as search snippets (the 4 Nov 2025 post was read).
4. Screenshot spec for app preview videos, the custom EULA minimum terms (Schedule 2), DSA status.
5. Google pages seen only as snippets: Photo/video permissions policy, Families, the Play account-type exemption from the closed test (the official page read does not mention organisation accounts).
6. Live behaviour: prod pool identity providers (inferred from docs/AUTH_SOCIAL.md, not queried: AWS calls were out of scope), whether Better dictation is switched on for any real account, Android 16 KB alignment (self-reported in the repo, not rerun), Android Data safety draft versus the console state, all runtime flows (no build, no simulator).
7. Provider terms (OpenAI/Anthropic-via-Bedrock/Tavily/Google): no training and retention were taken from the repo's own statements (privacy.ts) and not re-read from the providers today.
8. Whether Android 15+ imposes a time limit on `dataSync` foreground services that 20 GB uploads could hit: not researched (flag for the Android builder).
