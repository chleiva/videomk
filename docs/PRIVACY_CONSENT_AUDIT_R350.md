# Privacy and consent audit (R350, 1 Dec 2026)

**This is an engineering audit, not legal advice.** It says what the website and the apps really store and send, compares that with our privacy policy, lists what was fixed in code, and gives a checklist for a lawyer. Branch `r350-consent`. Spend: USD 0.00 (no AWS or model call; a local headless Chrome and a few web pages only).

## 0. Short answers to the owner's questions

| Question | Answer |
|---|---|
| Do we need a cookie banner on the **marketing website** (videomk.com)? | **No.** Measured: it sets no cookie, writes nothing to localStorage/sessionStorage, loads no script that talks to anyone, and makes no request to any host except its own (section 1). Consent is only needed for storage or access that is not strictly necessary (ePrivacy Art. 5(3), UK PECR reg. 6). There is nothing of that kind. |
| Do we need one on the **web app** (app.videomk.com)? | **Not a consent banner, but a short notice is good practice and now matches the policy.** The app stores sign-in tokens, language, theme, Create choices and prompt history in the browser. That is strictly necessary or chosen by the person, so it is exempt from opt-in. A notice informs; it does not need a Reject button because there is nothing to reject. |
| Did we have it? | The component existed (`ConsentToast.tsx`) but **was mounted nowhere** (dead code, confirmed with grep and by loading the built site). Fixed: it is now mounted on every web-app page. |
| The apps? | **No cookie-style banner is needed or customary.** No analytics SDK, no ad SDK, no crash SDK, no advertising ID, no Firebase, no push token. The apps ask permission in the operating system's own prompts (microphone, speech recognition, notifications, Photos save) and have a separate in-app consent sheet for sending content to AI services. Apple's App Tracking Transparency prompt is **not** required (we do not track across other companies' apps or sites). |
| "Any law worldwide where we must tell the user whether they accept"? | The law is about **informing** (privacy policy, at or before collection) everywhere, and about **opt-in consent** only for specific cases: non-essential cookies in EU/UK, sensitive data and some processing under GDPR, marketing email in many places, and (by app-store rules) sending personal data to third-party AI. We have a clear policy and a consent sheet for the AI case. Gaps are in section 4. |

## 1. Website audit (evidence)

Method: built the public site and the web app from this branch's `frontend/` (the same `backend/scripts/site.sh build` and `app-build` the deploy uses), served them locally, and visited 14 pages in headless Chrome with no stored state (home EN/ES, privacy, terms, support, delete-account; sign-in, generations, new, media, settings, wallet, feedback, delete-account of the app). Every request that left localhost was blocked and logged. Raw results: `audit-before.jsonl` and `audit-after.jsonl` in `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r350/`.

**videomk.com (marketing, built from `MarketingLayout.astro`)**
- Cookies: none. localStorage: none. sessionStorage: none (all 6 pages, both languages).
- Third-party requests: **none**. No Google Fonts (the font is a system stack, `--font: -apple-system, ... system-ui` in `tokens.css`; no `@font-face`, no `fonts.googleapis.com`/`gstatic.com` anywhere in `src`), no analytics, no error reporting, no embeds. The sample videos and posters are served from our own site (`/samples/*`).
- The build strips every script except two inline blocks marked `data-keep` (menu, home video player), which store nothing (`site.sh`). So the 2022 German Google Fonts ruling (LG Muenchen I, 3 O 17493/20) does not apply: no visitor IP goes to Google.
- The visitor's IP address and request go to our own host (CloudFront/S3 on AWS). That is ordinary server logging, covered by the policy's "Technical data" section.

**app.videomk.com (web app, built from `AppLayout.astro`)**

| Storage | Where in code | Purpose | Strictly necessary? | Retention |
|---|---|---|---|---|
| localStorage sign-in tokens (`lib/auth.ts`) | after sign-in | stay signed in | Yes (requested service) | until sign-out/delete account (`account.ts` wipes) |
| `vmk_post_login_redirect` (set when an unsigned visitor opens an app page) | `auth.ts` | return to the page after sign-in | Yes | until sign-in |
| sessionStorage: task cache, selection, hand-offs, loop guard | `useVideos.ts`, `MediaPage.tsx`, `auth.ts` ... | speed, multi-step flows | Yes (function the person asked for), ends with the tab | tab |
| localStorage language (`i18n.ts`), theme `vmk_theme` | person's own choice | display choice at the person's request | Yes (user-chosen preference, ICO/CNIL treat as exempt) | until cleared |
| localStorage Create choices, prompts, look, upload speed, Settings switches, "refund line seen" counter, media privacy note flag | `create.ts`, `prompts.ts`, `looks.ts`, `uploadAdvice.ts`, `settings.ts`, `experimentalRefund.ts`, `MediaPage.tsx` | convenience features | Yes in the sense that they are features the person uses and are not used for tracking or sent anywhere; the policy lists them. Lawyer to confirm the "speed" and "counter" ones (see checklist) | until cleared / sign-out wipe |
| `consent.choice`, `consent.timestamp`, `consent.version` | new notice | remember the notice was seen | Yes (remembering the answer is accepted as exempt by regulators) | until cleared |
| Cookies | none set by our code | | | Cognito's hosted sign-in page (login.videomk.com, run by Amazon Cognito) sets its own session cookies when someone signs in. Not observed (we did not sign in); stated in the policy. |

Requests at sign-in time (not observed locally because sign-in leaves our site): `login.videomk.com` (Cognito hosted UI), Google or Apple when chosen, `backend.videomk.com` (our API). These are the person's own requests and are listed in the policy.

## 2. App audit

**iOS** (`mobile/ios`): Swift package `VideoMKCore` has no dependencies (`Package.swift`); `project.yml` adds no third-party package. No `ASIdentifierManager`, no AdSupport, no `ATTrackingManager`, no `NSUserTrackingUsageDescription`, no `registerForRemoteNotifications`, no `aps-environment` entitlement, no location or contacts API. Only local notifications (`UNUserNotificationCenter`, asked when the person turns on "tell me when it's ready") and `UIBackgroundModes: fetch`. Usage strings: microphone (hold-to-dictate), speech recognition, Photos add-only (Save to Photos). Photo picking uses PHPicker (no library permission). `PrivacyInfo.xcprivacy`: `NSPrivacyTracking` false, no tracking domains, 11 data types, required-reason APIs declared.

**Android** (`mobile/android`): permissions INTERNET, ACCESS_NETWORK_STATE, RECORD_AUDIO, POST_NOTIFICATIONS (asked when the switch is turned on), FOREGROUND_SERVICE(+DATA_SYNC) for background uploads. Libraries: Google Play Billing and Play In-App Review only, plus AndroidX, OkHttp, Coil, Media3. No Firebase, no FCM (the only mention is a comment in `MakingModel.kt` about a future implementation), no AD_ID, no analytics or crash SDK. `allowBackup=false`. Matches `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` section 4 and 6.

**Data that leaves the device** (from the policy and code): prompts and answers, dictation audio (Better dictation only, never stored), photos (stripped of hidden data and resized on device) and videos (uploaded as is), EXIF time and place rounded to about 1 km (two Settings switches), feedback. Sent to AWS (Bedrock models, Polly, Transcribe), and per `common/ai_consent.PROVIDERS` to OpenAI (speech to text, moderation) and Tavily (search with a short query).

**AI consent sheet.** Code: iOS `AIConsentSheet.swift` and `VideoMKCore/AIConsent.swift`, Android `strings_consent.xml`, web `components/app/AiConsent.tsx`; design in `docs/AI_CONSENT_AND_REPORT_2026-11-30.md`. Text "Your content and AI" with the provider list and "Agree and continue" / "Not now" of equal weight, nothing pre-ticked. Shown at the first action that would send content (first Create tap, Better dictation, adding video, adding to My media). Stored **server-side**: one record per account `{version, at, platform, app_version}` in the usage table, removed on account deletion; withdrawal in Settings ("Withdraw permission") via `DELETE /users/{id}/ai-consent`; raising `ai_consent_version` re-asks everyone.

**Why the sheet appeared for the review account although `required` is false:** by design. `required` only controls whether the **server refuses** (403 `ai_consent_required`) until consent exists. The clients decide to show the sheet from `consented == false`, independent of `required` (doc: "the apps ask regardless of the knob; the knob only makes the server refuse"). So it is correct that it showed. The real consequence of `required=false` is a gap: today nothing server-side stops an old build, a script, or "adding to My media" (not enforced even when the knob is on) from sending content without consent. Recommendation: flip `ai_consent_required` on QA, then prod, once the store builds that carry the sheet are out (flip procedure is in the R269 doc). This needs a device or a live check (not done here).

**Store forms.** The repo holds the answers in `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` (App Privacy section 1, Data safety section 6) and `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md`. Mismatches found:
1. `PrivacyInfo.xcprivacy` lists purposes **Analytics** (Other Usage Data, Other User Content) and **Developer's Advertising or Marketing** (Email, Other Usage Data). Those are for the per-account "use ratings" and email offers (policy section on ratings and offers). The policy says "The apps contain no analytics or crash-reporting kit" and "we do not use ... analytics trackers". Both can be true (first-party ratings, no kit), but the two documents should say the same thing. The submission package already flags this as F5/D6: owner decision pending. Either drop the marketing purposes from the manifest and form, or keep them and make the policy say plainly that we use first-party usage ratings and send offers by email only to people who agreed.
2. Android `docs/ANDROID_RELEASE.md` Data safety draft is marked wrong in four places in the package; use section 6 of the package.
Not changed by this task (store forms are filled in the consoles; manifest edits belong to the owner's decision above).

## 3. Policy and terms: what is not true or not shown

| Statement | Reality | Action |
|---|---|---|
| Cookie notice (lead's note: policy says the site keeps "a note that you have seen the cookie notice") | The policy did **not** say that, and the notice was not mounted. | Notice mounted on the web app; the cookie paragraph now says the website remembers that the notice was seen (EN and ES). Marketing site has no notice because it stores nothing. |
| "We use no advertising or analytics cookies and no tracking pixels" | True (measured). | none |
| Notice text "stores only what keeps you signed in" (old toast copy) | **Not true** (also language, theme, Create choices, prompts). | Copy rewritten (EN/ES) to "only what it needs to work: your sign-in and choices you make". |
| "The apps contain no analytics or crash-reporting kit" | True (no SDK). Xcprivacy purposes say Analytics/Marketing for first-party ratings. | Align, see section 2 item 1. |
| Photo time and place "Your consent, given through the Settings switches" | In the apps both switches are **on by default**; on the web the place switch is off. A default-on switch is not valid GDPR consent (Art. 4(11), Art. 7, recital 32: no pre-ticked boxes). | For the lawyer: either default the apps' switches off, or change the stated legal basis to legitimate interest / contract and give a prominent way to switch off. Proposed policy wording is in section 6. Not changed in code (product decision). |
| "your permission, which we ask for before the first time" (AI sending) | True in the apps and web (sheet). Server does not yet refuse without it (knob off). | Turn the knob on after builds are out. |
| Withdrawal "in Settings" | Present on web, iOS, Android. | none |
| Minimum age: policy says people aged MIN_AGE (16) or the older age where you live | Owner decided 16. Sign-up has no age gate field (the sign-in page says "By continuing you agree to the Terms and Privacy Policy"). Not verified in the app flows. | Lawyer: confirm the sentence is enough (a self-declaration is the norm). |
| "Workflow records kept 90 days, AWS does not let us delete earlier" | Honest; flag for DPIA/records. | none |
| Policy "section 15" cross-references and the ES twin | Section structure test passes. | none |

## 4. The compliance table (what, where, why, basis, consent?)

Legal basis is the one our policy states. "Consent needed?" is my reading; the lawyer decides.

| Data | Where | Purpose | Basis in our policy | Needs opt-in consent? |
|---|---|---|---|---|
| Account email, id | all | account, sign-in | Contract | No (GDPR Art. 6(1)(b)) |
| Sign-in tokens, language, theme, Create choices, prompt history in browser | web | function the person asked for | Contract / legitimate interest | **No.** ePrivacy Art. 5(3) exempts storage "strictly necessary to provide a service explicitly requested". ICO: necessity is judged from the user's side and covers things like authentication and user-chosen preferences; CNIL lists the same families of exempt trackers (see sources). |
| Consent notice flag | web | remember notice seen | n/a | No (regulators accept it as exempt) |
| Requests, photos, videos, voice sent to AI providers | all | make the video | Contract **and** the person's permission | Policy asks for permission. Under GDPR the contract basis would suffice for the core service, but Apple 5.1.2(i) and Google AI rules require clear disclosure and permission before sharing personal data with third-party AI, so the sheet is the right design. |
| Photo time and rounded place | all | order photos, name places | Consent via Settings switches | Yes if relied on as consent (see gap above: defaults on in apps) |
| Dictation audio | all | Better dictation | Contract + permission | Mic permission by OS prompt; AI sheet before first use |
| Safety checks (AI, OpenAI moderation) | backend | prevent harm | Legitimate interest / legal obligation | No consent; needs a legitimate-interest assessment on file |
| Free-credit fingerprint (salted hash of email, identity, device key), IP counts | backend | prevent abuse | Legitimate interest | No consent; LIA and clear text (already in policy section 8) |
| "Use ratings" (AI rating of requests, per account) | backend | decide offers / extra credits | see policy ratings section | **Flag: this is profiling.** Art. 22 applies only to decisions with legal or similarly significant effect; offering credits likely is not, but a DPIA/LIA should record it. Marketing offers by email: opt-in (PECR/ePrivacy Art. 13). |
| Feedback | all | improve product | Legitimate interest | No |
| Purchases | all | accounting | Contract, legal obligation | No |
| Error logs, IP | backend | security, faults | Legitimate interest | No |
| Push tokens, advertising ID, analytics events, crash reports | none | n/a | n/a | n/a, **we do not collect them** |

**Rules by region (reading of the regulators and statutes; not tested in court)**
- EU GDPR Art. 6 and 7: consent must be freely given, specific, informed, unambiguous, as easy to withdraw as to give. ePrivacy Directive Art. 5(3) and UK PECR reg. 6: consent for non-essential storage/access, exemption for strictly necessary. UK ICO guidance (current page "Guidance on the use of storage and access technologies", search snippet says updated 29 April 2026): exemption is narrow, judged from the user's perspective; analytics are not exempt in the guidance itself (the UK DUAA 2025 adds limited analytics exceptions: lawyer to check commencement). CNIL: accept and reject must be equally easy; the notice here is designed so, if a category is ever added.
- US: CCPA/CPRA gives California residents notice, access, deletion, and a right to opt out of "sale" or "sharing" for cross-context behavioral advertising, with the Global Privacy Control signal honored. We do not sell or share (policy says so), so no "Do Not Sell or Share" link is needed; the privacy policy must say so (it does). Other state laws (Virginia, Colorado, Texas, etc.) are similar; thresholds may exempt a small business, lawyer to confirm. Sending data to AI providers as our processors is not a sale if contracts bar their own use (see DPA item).
- Brazil LGPD, Canada PIPEDA/Quebec Law 25, Australia Privacy Act: notice plus consent for sensitive data or secondary use; Quebec requires privacy officer and a notice of automated decisions. No tracker means little extra here. Not researched in depth.
- Apple: ATT is required only when "linking data with other companies' data for targeted advertising or measurement" (Apple developer documentation, read; the fetch returned a summary of the page). We do not. Apple 5.1.1/5.1.2 require a privacy policy, accurate nutrition label, purpose strings, and consent for sharing personal data with third-party AI. Google Play: Data safety form, privacy policy link, account deletion URL, no AD_ID needed.
- Children: minimum age 16 (owner's decision), policy says so; no child-directed features. Photos of children by parents addressed in the policy.
- International transfers: policy says servers in us-west-2 with SCCs and the UK/EU-US frameworks; lawyer to confirm each provider (AWS, OpenAI, Tavily, Stripe) has the DPF certification or SCCs in place and a transfer risk assessment for the UK.

## 5. Gaps and fixes made

Fixed in this branch (frontend only, nothing deployed):
1. `ConsentToast.tsx` rewritten and **mounted** in `AppLayout.astro` (client-only island, every app page). Bottom of screen, above the phone tab bar on screens that have one, bottom-right on desktop; non-modal labelled region (no focus trap, no auto focus), real buttons and a link, no animation under `prefers-reduced-motion`, EN and ES, light and dark, remembers `consent.choice/timestamp/version`, never throws without storage.
2. New `lib/consentNotice.ts`: `NON_ESSENTIAL = []`. With no category it informs with one "OK". If someone adds a category the same component shows "Necessary only" and "Accept all" as identical buttons, and `allowsNonEssential()` is the single gate (returns false unless accepted). Nothing was added to accept.
3. Copy corrected (EN/ES), cookie paragraph of the policy gets one sentence about the notice flag (EN/ES). No other legal text changed.
4. Tests `src/components/consentNotice.test.tsx` (13): logic, markup in both languages, equal-weight buttons, and a source scan that fails the build on tracker or Google Fonts hosts. Full frontend suite: 1080 passed. Evidence in `test-evidence/`.
5. Screenshots (8, light/dark, phone/desktop, EN/ES): `.../scratchpad/r350/notice-{en,es}-{light,dark}-{phone,desktop}.png`.
Fonts: nothing to self-host, already system fonts.

Not fixed (decisions needed): the items in section 3 marked as owner/lawyer, the AI consent server knob, the xcprivacy purposes.

## 6. Proposed text changes (owner's review, not applied)
- Photo time/place, if keeping default-on in apps: change the table row to "Our legitimate interest in ordering your photos and naming places; you can switch it off in Settings at any time", and keep the explanation under "What we collect".
- Ratings/offers: say in one plain sentence what the rating is, that it is made by software, that it only decides which offers to show, and that offers by email go only to people who opted in.
- Add a line in the Cookies section naming the Cognito domain (`login.videomk.com`) and that it sets session cookies needed for sign-in.

## 7. Checklist for a lawyer or the owner
1. UK ICO registration and annual fee (a controller processing personal data usually must pay unless exempt); company is Agilegency Ltd.
2. EU/UK representative under GDPR Art. 27 if offering to EU residents without an EU establishment; the UK representative if the controller is outside the UK (we are in the UK, so an EU representative is the question).
3. DPO: probably not mandatory, but confirm (Art. 37: large scale monitoring or special-category data; photos of people are not special-category by themselves unless used to identify).
4. Records of processing (Art. 30) and legitimate-interest assessments for: safety checks, free-credit fingerprint, error logs, ratings.
5. **DPIA** (Art. 35) for the AI processing and the rating/profiling of requests, photos of children, plus video understanding of the person's uploads. Flagged as likely required or at least prudent.
6. Data processing agreements and transfer tools with AWS, OpenAI, Tavily, Stripe, Apple/Google (billing), Cohere via Bedrock; check that providers do not train on content (policy says we do not; confirm the contract says the providers do not either), and the "Tavily may use queries to improve its own service" line.
7. Cookie wording and whether the localStorage "upload speed" and "refund line seen" counters count as necessary; Cognito cookies.
8. Photo time/place consent default (section 3).
9. Deletion flow (web, apps, email) and the retention table including the 90 day Step Functions records and 35 day backups; Apple "revoke" return.
10. Account data export (access/portability, Art. 15 and 20): the policy says to ask by email; check whether a self-serve export is expected and how fast we answer (one month).
11. Age gate: is a self-declaration at sign-up needed given the 16 minimum.
12. Marketing email consent record (opt-in proof) before any offers are sent.
13. Store forms must match the policy (xcprivacy purposes, Data safety), including adding Purchase history the day billing is on.
14. UK DUAA 2025 / PECR changes and US state thresholds: lawyer to confirm which apply.
15. Breach process (72 hours to ICO), contact address for complaints, the ICO right to complain in the policy.

## 8. Not needed today, and why
- Cookie consent banner with Accept/Reject on the marketing site or the app: no non-essential storage exists.
- ATT prompt, IDFA, `NSUserTrackingUsageDescription`, Google AD_ID: no tracking, no ads.
- "Do Not Sell or Share" link and GPC handling: no sale or sharing. Revisit if analytics, ads or an SDK that shares data is added.
- Firebase/FCM consent: not used.
- Self-hosting fonts: already system fonts.
- A consent notice on videomk.com: it would be the only thing that stores anything on that site. Optional, not required.

## 9. Sources and what I read
- ICO, "Guidance on the use of storage and access technologies", exemptions page (exact URL returned 404 when fetched): **search snippet only**, summarized above.
- CNIL, "Cookies et traceurs : que dit la loi ?" and the 2026 consolidated recommendation: **search snippets only**; the exempt-tracker list was not read.
- Apple, App Tracking Transparency documentation: fetched, summary only (not the full page text). Apple App Privacy details page: relied on the lead's earlier check recorded in `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` (F1).
- EDPB guidelines, GDPR/ePrivacy text, CCPA, LGPD, PIPEDA, Google Play Data safety: **not fetched**, from general knowledge; verify.
- Repo files read in full or in the relevant parts: `ConsentToast.tsx`, `AppLayout.astro`, `MarketingLayout.astro`, `Head.astro`, `site.sh`, `privacy.ts` (cookie, data, basis, transfers, retention sections) and `privacy.es.ts` cookie paragraph, `PrivacyInfo.xcprivacy`, `Info.plist`, `AndroidManifest.xml`, `app/build.gradle.kts`, `AIConsent.swift`, `docs/AI_CONSENT_AND_REPORT_2026-11-30.md`, parts of `STORE_SUBMISSION_PACKAGE`. **Not read:** `LEGAL_DRAFT_NOTES.md`, `LEGAL_RESEARCH.md`, `terms.ts`, the Swift/Kotlin consent UI files in full, backend enforcement code.

## 10. What only a device or a live check can prove
- That the notice shows on the deployed app.videomk.com and not on videomk.com (local builds only here).
- Cognito hosted-page cookies and the real sign-in network calls (not signed in here).
- The consent sheet on a real iPhone and Android phone, and the server refusal after flipping `ai_consent_required`.
- The App Store Connect and Play Console forms as submitted.
