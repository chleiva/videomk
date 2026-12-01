# R351 code notes: consent defaults, age 18, marketing opt-in, store forms, AI consent rollout (1 Dec 2026)

Branch `r351-consent-age`. Built from the owner's GDPR decisions of 1 Dec 2026 and the lead's correction on age (light clickwrap line, no gate). **This is an engineering note, not legal advice.** Nothing was deployed, uploaded or merged. Spend: USD 0 (no AWS or model call).

## 0. What exists now, in one table

| Item | Backend | Web | iOS | Android |
|---|---|---|---|---|
| Photo/video time and place, default OFF, asked once at the first upload that has it, switch + withdraw in Settings, server-side record | `common/consents.py` (kind `photo_meta`), route, capabilities block, server drops time/place without consent | `lib/consents.ts`, `PhotoMetaConsent.tsx`, Settings row | `Consents.swift`, `PhotoMetaSheet.swift`, Settings toggle | `Consents.kt`, `PhotoMetaUi.kt`, Settings row |
| Age 18 (light clickwrap line at sign-in, recorded with date and Terms version) | kind `terms` | sign-in line + record after sign-in | same | same |
| Marketing e-mail opt-in with proof | kind `marketing` (date, wording version, channel, app version, IP) | Settings switch | Settings toggle | Settings row |
| Store forms aligned | n/a | n/a | `PrivacyInfo.xcprivacy` | Play notes below |
| AI consent enforcement incl. My media | library uploads + request check now enforce when knob on | already asked | already asked | already asked |

Server API (no new API Gateway resource: the main stack is close to its resource limit): the existing `/users/{id}/ai-consent` resource also carries the new consents, told apart by `kind`.
`GET ?kind=all`, `PUT {kind, version, platform, app_version, confirmed?}`, `DELETE ?kind=photo_meta|marketing`. The same block is in `capabilities.consents`. Wording versions are constants in `common/consents.py` (`WORDING`) and in each client (`WORDING`/`wording()`); raising one asks everybody again (409 `consent_version`). Records live in the usage table (prefixes `consent_photo:`, `consent_terms:`, `consent_mkt:`), have no TTL, and are deleted with the account (`common/deletion.USAGE_PREFIXES`; tests prove it).

## 1. Photo and video time and place (default OFF)

* **Where it was on:** iOS (`usePhotoDates`, `usePhotoLocations`, default true), Android (`photo_use_dates`, `photo_use_locations`, default true), web (dates default true, place false). Two switches; now ONE consent.
* **Old values are never read.** A default-on switch, and even an explicit old "on", is not consent for the new wording. New keys: iOS `photoMeta.consent.v1` (a mirror of the server), Android `vmk_consents/photo_meta_mirror_v1`, web none (state comes from the server). Unset or unknown means off. Existing users are asked at their next upload.
* **First-upload sheet** (iOS `PhotoMetaSheet`, Android `PhotoMetaSheet`, web `PhotoMetaHost`): the owner's question, why, what we do not do, two equal buttons (same style and size) "Allow" / "Not now", privacy link, no checkbox, swipe-away is "Not now", remembered after any answer (asked once per account on the device; a person who withdrew is not asked again). The app works fully without it. Web asks only when the batch has a video or a picture whose Exif has a time or place (read on the device, nothing sent); iOS and Android ask at the first pick that contains photos or videos (the gallery items always carry a date, the apps cannot cheaply see it earlier). Lawyer/owner: confirm that "first pick" on the phones is acceptable.
* **Server defence in depth** (a client bug or an old build must not leak a place):
  * `sf_launcher.drop_unconsented_meta`: drops `media_meta` from the request and the capture time of library videos; `bring_photos` ignores the library's stored time and place name.
  * `library.create_slots(allow_meta=...)`: `library_api` passes the real consent; without it `lat`, `lon`, `taken`, `tsrc`, `tz` are removed before anything is stored. Video adds and keep-clip bodies lose `taken`, `src`, `tz`, `gallery`, `name`.
  * `vidup_api`: the phone's `taken` is dropped without consent.
  * A read problem counts as "no consent" (safe side).
* **Gaps that this branch does not close (r352 or a follow-up):**
  1. The server still derives a capture time from a video file's own container (`library_video_raw.capture_time`, `vidup` `created_tag`). It is not coordinates, but the new privacy text says the time is used only with consent. The gate belongs at `capture_time()` (needs the consent row readable from the `vidup_analyse` function: one more IAM line like the one added to `vidup_stack.py`). DONE after the merge with r352: `video_meta.allowed(user)` now reads the consent, `library_video_raw.capture_time(row, facts, user)` ignores the container time without it, `vidup_analyse` keeps `created_tag` only with it, and the analyse function got a read-only `consent_photo:*` IAM line (tests: `test_consents_r351.py`, last two tests).
  2. Library items stored before today (with `taken`/`pl` from the old default-on) are kept. They are no longer copied into new videos for accounts without consent, but they still show in My media. Decision for the owner: leave, or run a cleanup script (dry run first) for accounts that never consented.
  3. AWS Step Functions history keeps old requests 90 days (already in the policy).
* **Strings:** web `common.*.json`/`app-player.*.json`, iOS `Localizable.xcstrings`, Android `strings_consent.xml` (en, es).

## 2. Age 18 (light clickwrap, per the lead's correction)

* One constant: `MIN_AGE = 18` in `frontend/src/data/legal.ts` (and `MIN_AGE` in `common/consents.py`). Terms, privacy, delete page follow it.
* **The line** next to Sign in / Create account on web (`signin.astro`, `auth.*.json`), iOS (`signin.terms_md`), Android (`auth_legal_line`): "By continuing you confirm you are 18 or older and accept the Terms and Privacy Policy" (en/es, two links). Continuing IS the acceptance. No birth date, no extra box, no blocking screen, no popup for existing accounts.
* **How it is recorded:** tapping a sign-in button sets a local "pending" flag; after sign-in the app sends `PUT {kind: "terms", confirmed: true, version, platform, app_version}`; the server stores date, wording version (Terms line version), channel and app version, once (the first date is kept). A network failure stays pending until the next start. A session that already existed is never interrupted, so existing accounts have NO record until the Terms version is next bumped.
* **Existing accounts, later:** when the Terms are next changed, raise `WORDING["terms"]` (server) and the clients' value. Accounts without a current record then get the standard "we updated our Terms" notice with the same line (not a block), and `flushTerms` records the continue. That notice UI is not built (no popup was wanted today); the record mechanism is ready.
* **Server enforcement:** none (no gate by design). A lawyer must decide if a statement inside the agreement line is enough for our risk (section 7).
* **Store age ratings** (verify wording in the consoles; I could not read them):
  * App Store Connect, Age Rating: answer the questionnaire honestly (user-generated content from the person's own prompts, AI-generated content; no violence, no gambling, no unrestricted web). The expected tier is low (9+ / 13+ in the earlier package). Because the Terms now say 18, **set the age rating override to the highest tier offered (18+; the old 17+)** if the console offers an override, so the store rating and the Terms say the same. Apple's tiers since 2025 are 4+, 9+, 13+, 16+, 18+; "17+" no longer exists in the new system.
  * Do NOT use the Kids Category. Do not tick "made for children".
  * Google Play: Content rating (IARC) questionnaire: answer for the real content (no violence, sex, gambling; users cannot chat with each other; AI-generated content yes). Target audience and content: choose **18 and over only**; answer "No" to "appeals to children"; the app is not directed to children, so Families Policy does not apply. Data safety: "Is your app for children" no.
  * `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` has two lines updated to 18. Its older paragraph about a 9+ rating and a 16 Terms is kept for history.

## 3. Marketing e-mail (news and offers): what exists and what is missing

* **Before this branch:** nothing. There is no marketing mailer, no "news and offers" box, no consent record. The published policy (R310) says "we do not use [your data] to build a profile of you for marketing" and has no ratings section; the "use ratings" and "section 17" the audit quoted are from an older draft (`LEGAL_DRAFT_NOTES.md` section 8) and are not in the code or the published text. The only e-mail the product sends is transactional (Cognito codes, SES forwarding of the contact address).
* **Built:** the consent record (`kind: marketing`): unticked, separate from the Terms, off by default; a Settings switch on web, iOS and Android (it is the unsubscribe path too); the proof (date, wording version, channel, app version, IP address of the request, stored only for this kind); withdrawal recorded (`state: withdrawn`, `withdrawn_at`, the proof of the grant is kept until the account is deleted); deleted with the account. Policy text added (section 3 table, collected data, retention).
* **Missing (the day a mailer is built):** (1) a mailer; (2) double opt-in: send a confirmation e-mail with a signed link after the tick and only mark `confirmed` on click (the record has room: add `confirmed_at`); (3) an unsubscribe link in every e-mail (a signed one-click `GET /unsubscribe?t=...` that calls `consents.withdraw`, plus the `List-Unsubscribe` header); (4) a sign-up box: the Cognito hosted page cannot carry a checkbox, so today the choice is made in Settings, not at sign-up (that is allowed: consent must be separate and unticked, it need not be at sign-up); (5) the Apple privacy manifest and Play data safety must add "Email address, Developer's Advertising or Marketing" the same day (see section 4); (6) suppression list for bounces and complaints.

## 4. Store privacy forms vs the policy

* **Reality check:** the code has no analytics SDK, no ad SDK and no per-account "use ratings"; the published policy says the apps contain no analytics or crash-reporting kit.
* **`PrivacyInfo.xcprivacy` changed:** the purposes `Analytics` and `Developer's Advertising or Marketing` were removed from Email Address, Other User Content and Other Usage Data; they now say App Functionality only. Reasoning: Apple's definitions are Analytics = "evaluating user behavior, including understanding feature usage" and Developer's Advertising or Marketing = "displaying first-party ads or sending marketing communications". We do neither today (no marketing mailer; credit and usage records exist to run the service). Declaring them would say something the policy denies. When a marketing mailer ships, add Email Address + Developer's Advertising or Marketing back on that day, and the form in App Store Connect. Coarse Location stays (Apple: rounded to 2 decimals is Coarse; it is collected only with the consent, optional, App Functionality). The consent records (version, date, channel, IP for marketing) are covered by User ID / Other Usage Data (App Functionality); Apple has no IP address type.
* **Play data safety (draft, in `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` section 6):** change two answers to match: Location (approximate, 2 decimals counts as precise for Google, as the package already says) is **optional** and collected only with the person's consent (it is off until the person allows it); "Analytics" as a purpose for App activity > Other actions must be removed (same reasoning), and "Advertising or marketing" must NOT be ticked until a mailer exists. I did not edit the console form or rewrite the package table (the package text is long and was not mine to rewrite); the owner or lead applies these when filling the console.
* **Policy text and the files now say the same thing:** consent for time and place, no analytics, no marketing profile, marketing only after a tick.

## 5. AI consent enforcement and rollout

* **Enforced when `ai_consent_required` is on (default OFF in this branch):** generate / retry / resume (launcher), Better dictation, video analysis (`vidup_api`), and now also **My media uploads** (`library_api` POST `/library/uploads` and `/library/items`: photo slots, keep-clip, raw video add) and the **request check** (`video_brief`, which sends the prompt to a model). Tests: `tests/test_consents_r351.py` (403 `ai_consent_required` with the knob on; nothing changes with it off).
* **Not enforced, on purpose:** photo slots for one Create (`uploads_api`; the files only reach AI at generate, which is enforced), library search (the search words go to an AWS embedding model: add if the owner wants it; the apps ask before Create and My media adds, not before a search), deck conversion (no AI).
* **Rollout, in this order:**
  1. Merge and deploy the backend with the knob OFF (safe: no behaviour change; the consents route, the capabilities block and the time/place drop are live).
  2. Ship iOS and Android builds that contain the consent sheets and the new sheets (store builds first; wait until the builds are approved and out), and deploy the web.
  3. Wait for most active users to update (look at the `X-App-Version` of requests in the logs).
  4. QA first: `plans_admin.py config set ai_consent_required true` on qa, then run: sign in with a fresh account, Create (sheet appears, agree, works), My media add (sheet, works), withdraw in Settings, Create again (the sheet comes back; with a build that predates the sheet the server answers 403 and the person sees the plain "ask again" line).
  5. Same flip on prod. Check the logs for `AI_CONSENT_REFUSED` (expected only from old builds) and for 503 `ai_consent_unavailable` (should be zero).
  6. Rollback is one command: set the knob back to false.
* `ai_consent_version` stays 1. Raise it only when the provider list or purposes change.
* The IAM change for the video upload stack (`vidup_stack.py`) lets `vidup-api` read `consent_photo:*` rows (read only, one item). The launcher, the library function, the wallet and the brief function already have usage-table access. No new tables, no new functions, no new API resources.

## 6. Policy text: every sentence changed (for the owner and a lawyer)

Files: `frontend/src/data/legal/privacy.ts`, `privacy.es.ts`, `terms.ts`, `terms.es.ts` (and `legal.ts` for `MIN_AGE`). English quoted, Spanish is the same meaning.

Privacy:
1. Glance paragraph (data on the phone): "Only if you say yes (the switch for photo time and place in Settings starts off, and we ask once before your first upload that has them), the time a photo or video was taken and a place rounded to about 1 km are also sent, to put your story in order and name places." (was: "Only when the Settings switches are on ...")
2. What we collect, videos: "We read its length, size and format. The time it was filmed is used only if you have allowed photo time and place." (was: "... and the time it was filmed"). **This sentence is only true once the container-time gate of section 1 gap 1 is in place.**
3. What we collect, time and place: "Photo and video time and approximate place (optional and off until you say yes: one switch in Settings, and a question before your first upload that has them; you can withdraw at any time): the time each photo or video was taken, and where, ..." (was: two switches, on by default in the apps).
4. New bullet: "Your other choices, each kept with the date, the version of the words you saw and where you made it ...; and, when you sign in, that you confirmed you are 18 or older and accepted the Terms. For news and offers we also keep the IP address the choice came from, as proof. If you withdraw, we keep the date of your withdrawal and the proof of your earlier choice until you delete your account."
5. Legal basis table, photo row: "Your consent. It is off until you allow it, we record when and which wording you saw, and you can withdraw it any time with the Settings switch, as easily as you gave it" (was: "Your consent, given through the Settings switches ...").
6. Legal basis table, new row: "Send you news and offers by email (only if you ticked the box)" / "Email address, your choice, when and where you made it" / "Your consent. The box starts unticked, we keep a record of when and how you ticked it, and you can unsubscribe in Settings or with the link in every email". (**True once the Settings switch is released; there is no mailer yet.**)
7. Retention table, new row for the choices and their proof ("Until you delete your account ...").
8. Children: "VideoMK is for people aged 18 and over. When you sign in you confirm that you are 18 or older, and we keep a record of that and of the Terms you accepted. It is not aimed at children and we do not knowingly collect their data. If you think a person under 18 has given us data, email us and we will delete it." (was: aged 16 and over, or the older age ... up to 16 in some EU countries).
9. Cookies and local storage: "your Settings switches" became "your Settings choices" (wording only).

Terms:
10. Summary: "You must be at least 18." (was: at least 16 and a parent's permission under 18).
11. Account section: "You must be at least 18. By signing in or creating an account you confirm that you are 18 or older, and we keep a record of this and of the version of these Terms you accepted. If we learn that someone under 18 is using VideoMK, we may close the account." (was: 16 or the local age, parental permission under 18, parent responsible).
12. Unchanged on purpose: the sentences about photos of children, and the prohibition of content involving anyone under 18.

Not changed, and why: no "store labels" sentence was added (a policy sentence about the Apple and Google labels would not help anyone and would need updating each time); instead the labels were aligned (section 4). The sign-in line is in `auth.*.json`, `signin.terms_md`, `auth_legal_line`.
Note on dates: `EFFECTIVE` ("1 December 2026") was NOT changed. A change of this size is a new version of the Terms and Privacy Policy; the owner should set the effective date to the release date and tell users.

## 7. Questions for a lawyer

1. Is "By continuing you confirm you are 18 or older and accept the Terms and Privacy Policy" (clickwrap, no birth date) enough age assurance for our risk (AI-generated content, photos of family)? The record is a date, Terms version and channel per account; existing accounts have none until the next Terms version.
2. Photo/video time and place: consent as the legal basis. Is "ask at the first pick of photos or videos" acceptable on the phones, or must the question appear only when the file has a place/time (the phones cannot tell cheaply)? Is the stored rounded place (about 1 km) plus capture time personal data we must treat as such? (We do.)
3. Are the existing stored times and place names (from the old default-on) lawfully kept? Delete, or keep until the next upload asks?
4. Marketing e-mail: is a Settings-only opt-in (not at sign-up) fine? Is storing the IP address as proof proportionate? Double opt-in required in our target countries (Germany yes by case law, UK no but best practice)?
5. Withdrawal: we keep the proof of the grant and the date of withdrawal after withdrawal until account deletion. Is that retention justified (legal claims, Art. 7(1) burden of proof)?
6. The new privacy sentences marked in sections 1 and 3 that depend on code not yet shipped (container time gate, marketing mailer).
7. Apple and Google store forms: are the changed purposes and the age rating override correct for our case?
8. Whether the AI consent request-check (`video_brief`) path counts as "sending content to AI" for the purposes of consent before the first Create (the apps ask before Create anyway).

## 8. Tests and what still needs a device or a live check

* Backend: `tests/test_consents_r351.py` (26 tests) plus the changed existing suites; see `test-evidence/`. Three existing test modules got an autouse fixture that grants the photo consent, because they test what happens WITH time and place; two IAM assertions were widened for the extra prefix.
* Web: `lib/consents.test.ts`, `components/photoMetaConsent.test.tsx`, `lib/mediaPrefs.test.ts`, `data/legal/age18.test.ts`, catalog tests.
* iOS: `VideoMKCoreTests/ConsentsTests.swift` (14 tests) and the changed `PhotoTests`; run with `swift test`. **The app target (SwiftUI sheet, Settings, AppModel wiring) was only syntax-parsed (`swiftc -parse`) and checked with the repo's three script checks, not compiled** (no simulator or Xcode build: the machine had 3 to 4 GB free). It needs one `xcodebuild` and one look on a device or simulator.
* Android: `ConsentsTest.kt` (14 JVM tests) is written, **not run** (a Gradle build needs several GB of disk and the machine was low). Compose files are not compiled. It needs `./gradlew :app:testDebugUnitTest --tests com.videomk.app.ConsentsTest` and a look on a device.
* Needs a live check after deploy: PUT/GET/DELETE `ai-consent?kind=...` through API Gateway with a real token (the unit tests call the handler directly); that the extra `?kind=` query passes the API Gateway method (it does not use request validators today); the IAM statement on `vidup-api`; the first-upload sheet on each platform; the sign-in line and that `terms` records appear after a real sign-in.
