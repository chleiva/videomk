# Marketing email and consent records: the standard we will meet

Date: 1 December 2026. Owner: founder, Agilegency Ltd. Review date: 1 March 2027 and before the first marketing email. Status: **draft for legal review** (not legal advice).
Decisions of 1 Dec 2026, being built on `r351-consent-age`, not live: marketing email is opt-in with proof; photo time and place is off by default and asked once on the first upload; the AI permission becomes required once the store builds are out; minimum age 18.
Sources read 1 Dec 2026: ICO PECR "Electronic mail marketing" page (summary by the fetch tool; the page says its guidance is under review after the Data (Use and Access) Act 2025 and that it does not address consent records). GDPR Art. 4(11), 6, 7 and recitals 32 and 42 from my own knowledge (EUR-Lex not read). The ICO consent guidance was not read: check it when finalising.
**Today:** no marketing email exists and nothing is sent. This standard applies before the first message.

## 1. What a valid consent is (all must be true)
Freely given, specific, informed, unambiguous, by a clear action, as easy to withdraw as to give, and not a condition of the service (GDPR Art. 4(11) and 7). No pre-ticked boxes. No bundling with the Terms. A separate tick or switch, off by default, with the purpose in words.
PECR (UK) and ePrivacy (EU): you must not send electronic marketing to individuals unless they "specifically consented to electronic mail from you" (ICO page, read). The "soft opt-in" (existing customers, similar products, simple opt-out every time) exists but **we will not rely on it**: free accounts have bought nothing, and the guidance is under review. In-app notices and push notifications about offers should be treated like email until a lawyer says otherwise.

## 2. What a consent record contains
One row per consent event. Never edit a row: add a new one.
| Field | Example |
|---|---|
| Record id | uuid |
| Person | Account id, and the email address at that time |
| Purpose | `marketing_email` (offers, news, product updates). One purpose per row |
| Wording shown | Version id (`mkt-v1`) and the exact text kept in a versioned file, in every language shown |
| Action | `opt_in_requested` (box ticked), `opt_in_confirmed` (link clicked), `opt_out`, `withdrawn_via_unsubscribe`, `suppressed` |
| Time | UTC time of each event |
| Source | Screen or form (`settings_switch`, `signup_tick`, `onboarding_card`), platform (ios, android, web), app version |
| Proof of the confirm click | Time, link token id, IP address (stored as a keyed hash) and user agent family |
| Age gate | That the account passed the 18+ confirmation |
| Result | Current state: `subscribed`, `pending`, `unsubscribed` |
Storage: its own DynamoDB table, point-in-time recovery on, admin-readable only, not inside the Step Functions input or logs, included in the account-deletion list with the exception below.

## 3. Double opt-in (our standard)
1. The person turns on "Send me offers and news by email" (off by default, not pre-ticked, not required for anything). Record `opt_in_requested`.
2. We send one confirmation email: "Please confirm" with a single link. Nothing else in it is promotional.
3. They click: record `opt_in_confirmed` with the token and time. Only now are they on the list.
4. If they do not click within 7 days, the request expires and no further email is sent.
Double opt-in is not strictly required in the UK; it gives the best proof (the click shows control of the address) and is expected in some EU countries. Apple "Hide My Email" relay addresses: register our sending domain with Apple's private relay service (noted in `docs/LEGAL_DRAFT_NOTES.md` section 7) or mail to relay addresses will bounce.

## 4. Every marketing email
- Sender clearly us: "VideoMK, Agilegency Ltd", and a reply-to we read.
- A working one-click unsubscribe link and a plain sentence about why they receive it ("you asked for offers in Settings on [date]").
- Our address (company name and registered address) in the footer.
- No data about the rating, safety records or purchases in the text beyond what the person told us they want.
- Content stays accurate and not misleading.

## 5. Withdrawal and unsubscribe
- One click; no login needed. Effect immediate in the sending system, and recorded as `withdrawn_via_unsubscribe` within one minute. Aim: no further message after the click; legal limit: stop without undue delay.
- Settings has the same switch. Turning it off writes `opt_out`.
- Keep a **suppression entry** (hashed email, time) so we never re-add them from another list. This is allowed to prevent further marketing; it is the minimum.
- Objection to profiling for direct marketing is absolute (ICO right-to-object page, read via the earlier LIA): treat as withdrawal and also switch off the rating once it exists.
- A change of wording or purpose needs a new consent (new version id).

## 6. Retention of proof
Keep the consent record while the person is subscribed and **6 years** after they withdraw (proposed: the limitation period for claims in England; lawyer to confirm; shorten if advised). It is processed for the legal basis of legitimate interest in defending claims and showing compliance (Art. 7(1)). On account deletion, delete the person's marketing profile and email list entry at once; keep only the suppression entry and, for the proof period, the consent event rows with the email replaced by a keyed hash. Say so in the policy.

## 7. Rules for sending
- Send only to rows with state `subscribed` whose last event is a confirmed opt-in.
- Never import a purchased or third-party list.
- No marketing to people under 18 (the age gate), and none to accounts in deletion.
- Offers decided from the AI rating (when built) go only to subscribed people; a person decides who and what (DPIA `02`).
- Log each send batch: template version, count, time.
- Transactional emails (verification, password reset, receipts, safety notices) are not marketing and need no consent, but must not contain promotion.

## 8. The same standard for the other consents

### 8.1 Photo and video time and place (consent, after r351)
- Asked once, on the first photo or video upload, in plain words. Wording version 2 (R462, 4 Dec 2026; full text and Spanish in `docs/CONSENT_WORDING_R462.md`): title "Use the time and place of your photos?", then "With the time and place of your photos and videos, your video can tell the story day by day and name the places you visited." Two buttons of equal weight: Allow and Not now. Off if no answer.
- Wording register (`consents.WORDING["photo_meta"]`): version 1, 1 Dec 2026 to 4 Dec 2026 ("It is very important for us to get the location and time of your photos and videos: do you mind sharing them so we can enrich your video properly?"); version 2, from 4 Dec 2026 (says what the person gets: day by day chapters, place names). A grant of version 1 is not a grant of version 2: the person is asked again, and until then time and place are dropped.
- Record, per account: choice (`allowed` or `declined`), wording version, time, platform, app version. Same table design as the AI consent (`common/ai_consent.py`: one record per account in the usage table, `version`, `at`, `platform`, `app_version`, removed on withdrawal and deletion). Because this is the basis relied on (Art. 6(1)(a)), keep proof of a "yes" while it is in force; a "no" needs only the current state.
- Withdraw: Settings switch; takes effect for new uploads at once; does not delete place names already in videos (offer deletion).
- Apply to all media: photo and video places and times are read and sent only when allowed.
- Raise the version if the purpose or the list of recipients changes: everyone is asked again.

### 8.2 AI permission (the sheet "Your content and AI")
- Already built: record `{version, at, platform, app_version}`; withdrawal `DELETE /users/{id}/ai-consent`; raising `ai_consent_version` re-asks everyone; `ai_consent_required` makes the server refuse until agreed (`docs/AI_CONSENT_AND_REPORT_2026-11-30.md`, `common/ai_consent.py`).
- To do: switch `ai_consent_required` on after the store builds are out; add the exact wording and the provider list as shown, saved by version, so proof shows what the person read (today the code keeps the version number; keep the text file per version in the repo and do not change a published version).
- Legal note: the permission is a transparency step and a store requirement on top of contract. If a refusal blocks the service, GDPR calls it not "freely given" consent. Rely on contract for the core service (policy table says "Contract, and your permission") and do not call it consent in the policy unless the lawyer advises.

### 8.3 Age confirmation (18+)
Record that the person confirmed 18+ at sign-up: time, version of the wording, platform. Cheap proof for stores and regulators. Not proof of true age: the lawyer should say if more is needed.

## 9. Checks before the first send (acceptance list)
1. A consent table exists with the fields in section 2 and a test that every send path reads it.
2. Double opt-in works and expires after 7 days.
3. Unsubscribe link works from a mail client and from Settings.
4. Account deletion removes the list entry and leaves the suppression and proof rows.
5. The privacy policy has a marketing section (purpose, basis consent, withdrawal, retention of proof, no rating-based sending without consent).
6. The store privacy forms and `PrivacyInfo.xcprivacy` say the same (R350 audit item 1).
7. A test mailbox receives the confirmation and a marketing email; screenshots filed.
8. DPA with the email sending provider (Amazon SES is covered by the AWS DPA; if another is chosen, file its DPA in `05`).
