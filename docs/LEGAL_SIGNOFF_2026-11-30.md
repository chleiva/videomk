# Legal texts for launch: sign-off sheet (R270, 30 Nov 2026)

Status: DRAFT for the owner's sign-off and one lawyer read. Branch `legal-drafts`. Nothing is merged, published or deployed. Spend USD 0.00. I am not a lawyer. Every statement below was checked against the code or the project's own documents; where it could not be, it is listed in section 4.

What changed: `frontend/src/data/legal/` (`privacy`, `terms`, `delete`, `support`, English and Spanish, kept in step by `legal.test.ts`), new `refunds.ts` and `refunds.es.ts` (pages `/refunds` and `/es/refunds`, footer link), new `subscription.ts` (purchase-screen strings, not a page, with its own test), new `facts.ts` (every number the pages quote, one place). Numbers in the English and Spanish pages come from `facts.ts`, so they cannot drift apart.

## 1. Every change (old statement, new statement, evidence)

### Privacy policy (20 sections; section numbers moved, cross references updated)

| # | Topic | Old | New | Evidence |
|---|---|---|---|---|
| P1 | Outside providers | Named AWS, Bedrock (Claude, Cohere), Polly, Tavily, stock libraries, Apple, Google. No OpenAI, no Transcribe, no Stripe | A table: provider, what it receives, why, notes. Adds OpenAI (safety check of pictures from videos, speech to text, generic library images), Google Gemini (generic clip descriptions only), Amazon Transcribe (sound of long videos), Stripe (web payments), Apple and Google as stores | `common/media_policy.py:401`, `vidup_analyse.py:79-91,332,515` (OpenAI moderation of contact sheets of the person's own videos); `common/stt.py:75`, `dictation_api.py`, `vidup_analyse.py:152` (OpenAI speech to text); `lv/stt.py` (Amazon Transcribe, deletes job and files); `engine/clip_gen.py:18` ("nothing of the customer"); `object_maker.py`, `image_ondemand.py` (generic prompts); `engine/websearch.py` (Tavily, 200 characters); PAYMENTS_DESIGN 3.6 and 5.3 (Stripe) |
| P2 | Audio | "We receive only the text, never the audio" | Phone dictation: text only. Better dictation (Pro, Max): recording goes to our server and OpenAI, not stored, only length, model, language, cost kept 40 days. Video sound: short clips to OpenAI, long videos to Transcribe | `dictation_api.py` docstring ("never stored, never logged"), `common/dictation.py:27` (TTL 40 days), `plans.py` `stt_premium` Pro and Max only |
| P3 | Sharing | "On iPhone a link that stops working after about an hour" | Both apps hand the video FILE to the share sheet. The website can make an optional public copy at an unguessable address, switchable off, deleted with the video or account | `VideoDetailView.swift:205,340-357`, `VideoDetailScreen.kt:373-380`, `docs/SHARE_PREVIEWS_2026-11-28.md`, `common/deletion.py:443-446` |
| P4 | Videos in My media and long videos | Only photos described | Library videos kept as the original file until deleted; 5 s working clip up to 14 days; whole phone video for one video only, about 7 days after last use; long-video copy 7 days, results 30; internal text digest 30 days; videos are NOT stripped of hidden data | `docs/MEDIA_VIDEOS_RAW_2026-11-29.md` sections 1, 2, 9; `vidup_stack.py:35,94`; `library_video_raw.py:112`; `lv_stack.py:46,110-112`; `lv/digest.py:39`, `lv_digest_stack.py:47,96` |
| P4b | Retention table | 15 rows | 22 rows: adds the periods above, dictation records 40 days, public link copy, purchase and invoice records, AI choice record, feedback. Kept: 2 days uploads, 7 days working files, 14 days logs, 35 days backups, 90 days workflow history and safety, 2 years free-credit record, 8 days IP counts | `backend_stack.py:102-109,204`, tables above |
| P5 | AI processing consent | Not mentioned | New section 5: the person is asked before content is sent, the screen lists the kinds of service, what each gets, "not used to train"; no means no video; withdraw in Settings, AI processing; a record of the choice is kept | Audit E3 (Apple 5.1.2(i)). NOT BUILT yet: the text must match the screen being built |
| P6 | Hosting | "Production servers are in the United States (AWS Oregon)" | Region comes from `facts.ts` (now Ireland); transfers section names US providers | `GO_LIVE_CHECKLIST` section 0 says prod moves to the QA account in eu-west-1; `backend/stages.json` still says prod us-west-2. MUST be settled before publishing |
| P7 | Use ratings and marketing emails | Section 17 said every request gets a 1 to 5 rating, summaries per account, offers by email | Removed. The text now says we do not build a profile for marketing | The feature is not in the code (no rating field in `common/intake.py` or `request_intake.py`; tracker R140 "Not built"). Audit C9, 5.1.2(ii) and (iii). Old text is in git (commit 2f7ed556) if you build it later with a consent line |
| P8 | Purchases | "No payment feature exists yet" | New section 10: store or Stripe takes payment; we get a confirmation, never a card number; checkout choices recorded on the web; invoices kept as tax law requires | PAYMENTS_DESIGN sections 3.8, 5.3, 5.4 (design, not built) |
| P9 | Children | One paragraph, 16+ | Adds family media: photos of children only with parent permission, no names or ages asked, no face recognition, never for ads or a profile, sexualising content refused and reported | No face recognition anywhere (grep: no Rekognition or face code); `common/safety.py`; Terms section 10 already had the parent clause |
| P10 | Platform words | "iPhone and Android apps", "on iPhone ... on Android ..." | "our apps", "your phone's own dictation, by Apple or Google depending on the phone" | Audit C11, E18, Apple 2.3.10 |
| P11 | Photo limit | "up to 500 per video" | "as many as your plan allows" | Audit C5; `plans.py` `photos_per_video` |
| P12 | Account deletion | Section 13 text | Lists library videos, long-video copies, digests, public links, plan records; warns that store subscriptions are not cancelled; purchase records stay | `docs/ACCOUNT_DELETION.md` sections 5, 9; `common/deletion.py:44-58,443-481` |
| P13 | Free credit timing | "the daily free credit" | "free credits and usage reports" | `plans.py` `weekly_allowance` True; `sf_launcher.py:531` |
| P14 | Feedback | kinds idea, problem, other | adds "a report about a video" | Audit E4 (not built) |

### Terms of service (24 sections; the old Credits section became sections 5 to 8)

| # | Topic | Old | New | Evidence |
|---|---|---|---|---|
| T1 | Price list | "1 credit per started minute, more for 4K" | Public table: 1080p 10 a minute, 12 from minute 4 (to 12 min); 4K 60 a minute; long videos watched 1 a minute, at least 3 each; first 20 attachments free then 1 per 7; rounded up once; minimum 10; worked example (36 credits) | `CREDIT_CALCULATOR_DESIGN` section 1, `GO_LIVE_CHECKLIST` section 0, `common/pricing.py`, `plans.py` knobs. 4K figure is OPEN, see 2.9 |
| T2 | Price shown is price charged | Implicit | Stated, and a later list change never changes a started video | `pricing.py` price token; design section 2 |
| T3 | 10 second window, later cancel | Not there | 10 seconds free cancel; after that you pay for work already started, the app shows the number first; failure and safety stop refunded; unusable long video refunded | `CREDIT_CALCULATOR_DESIGN` sections 3 and 4. NOT BUILT (design) |
| T4 | Edits | "Editing is free" | Charged by the same list for the part made again, with a minimum, price shown first | `GO_LIVE_CHECKLIST` section 2 ("edit pricing", in progress). Code today: edits free (60 a day). No number written |
| T5 | Free credits | Welcome credits 30 days, "daily free credit" | Welcome credits 30 days, weekly allowance, may differ by platform, same discretion and anti-abuse text | `plans.py` `welcome_valid_days`, `weekly_allowance`, `free_web` |
| T6 | Plans | Not there | Free, Pro (300 a month, 5 min), Max (1,200 a month, 12 min, 4K); allowance not bought credits; four weekly parts; Pro unused end monthly, Max carry one month up to 2,400; ends or refunded removes plan credits, bought stay | `plans.py` `PLANS`, `plan_weekly_release`; `wallet.py` |
| T7 | Buying, renewal, cancel, refunds | "Buying credits is not available yet" | Channels, auto-renewal, cancel where bought, store subscription not cancelled by deleting the account, price rises, one plan per account, packs never expire, pointer to the refund page, consumer rights kept | PAYMENTS_DESIGN 2.1, 3.8, 5.3, 5.4; audit C6 |
| T8 | Commercial use | Everyone may use videos for business | Free plan: personal use and watermark; commercial needs Pro or Max | `docs/PLANS.md` table ("Use: personal / commercial"), `plans.py` `commercial_use`. Owner choice, see 2.10 |
| T9 | Stores | Names Apple and Google | "an app store"; Apple beneficiary clause kept; Apple's standard EULA applies to the licence | Audit C12, 2.3.10 |
| T10 | Reporting | Email "Notice" only | "Report this video" in the apps, review aim 2 working days, email kept | Audit E4 (not built); `support.ts` |
| T11 | Minimum age | 16, parent permission under 18 | Unchanged | `legal.ts` MIN_AGE 16 (owner, 26 Nov); audit A2, B1 |
| T12 | Cross references | sections 8, 9, 15 | 11, 12, 18 (also in `support.ts`) | |

### Refund and withdrawal policy (new), subscription strings (new), deletion page, support page

| # | Topic | New | Evidence |
|---|---|---|---|
| R1 | Refund page | Per channel: store purchases refunded by the store; web: full refund of unused credits within 14 days in every country; UK and EU withdrawal wording with the two checkout statements; what happens to credits after a refund (unused removed, never below zero, no debt, "Refund adjustment", reversals restored, repeated refunds after use reviewed); cancelling a plan; legal rights; how to ask | PAYMENTS_DESIGN 3.8, 5.3 (recommended text used as written, extended) |
| S1 | Purchase screen strings | `subscription.ts`: plan and allowance lines, neutral renewal line, store-specific charge and cancel lines (iPhone strings never name Google or the web, Android strings never name Apple or the web, test enforces it), Subscribe, Manage, Restore, Terms (EULA), Privacy, "bought outside this app", delete warning, "credits you buy never expire", the two web checkout boxes, "Withdraw from this purchase" | PAYMENTS_DESIGN 4.1, 4.2, 4.5; Apple page https://developer.apple.com/app-store/subscriptions/ (read today: name, duration, content, full renewal price most prominent, restore, links to Terms and Privacy); ASRG 3.1.2(c) |
| D1 | Deletion page | Adds "Before you delete" (store subscriptions, web subscription cancelled at once, ask for the 14 day refund first, credits lost), library videos, long-video copies, public links, payment records | `docs/ACCOUNT_DELETION.md`; PAYMENTS_DESIGN 3.8 (Stripe cancel and the app warning are NOT BUILT) |
| D2 | Support page | Report in the app, Terms section 18 | |

## 2. Open legal choices for the owner (my recommendation for each)

1. **Seller entity and address.** Text says Agilegency Ltd, company 16838077, ICO ZC137157, address "c/o SG Accounting, Wimborne" (from `legal.ts`). Recommend: confirm this one company sells on all three channels and is the Apple and Google seller; confirm the c/o accountant address may be shown publicly (stores publish it as trader address). Also decide Stripe **Managed Payments** (Stripe is seller of record: Terms and refund page would change) or Stripe Tax (we stay seller). PAYMENTS_DESIGN Q1 recommends applying for Managed Payments.
2. **Governing law.** England and Wales, consumers keep home-country rights. Recommend keep.
3. **Minimum age.** 16, parent permission under 18. Recommend keep and align the store forms (Apple age rating, Play target audience 16-17 and 18+). Texas, Utah and Louisiana age rules are a separate owner decision (audit A2).
4. **EULA.** Recommend Apple's standard EULA in App Store Connect, with our Terms linked in the app (the Terms now say Apple's standard agreement also applies to the iPhone licence). A custom EULA must meet Apple's minimum terms, which I could not read.
5. **Withdrawal waiver and 14-day refund.** Recommend adopt the PAYMENTS_DESIGN 5.3 text as written (two unticked boxes, plus the 14-day refund so we do not rely on the waiver alone, because a July 2026 EU court ruling narrows the digital waiver; secondary source).
6. **Marketing use of data.** Recommend leave use ratings and marketing email OUT of the launch policy (the feature does not exist; Apple 5.1.2 asks for permission). If you build it, add a consent line to the AI consent screen and restore the old section.
7. **Provider "no training" statements.** The texts rely on each provider's own terms and say "according to AWS" and "OpenAI states". Needs written confirmation before launch: OpenAI (API data not used for training; retention of audio and picture sheets); Tavily (its policy lets it use queries; recommend a no-retention agreement or replacing it); Cohere and Anthropic via Bedrock (AWS terms); **AWS Polly and Transcribe**: from memory, AWS may use content processed by some AI services to improve them unless the organisation sets the AI services opt-out policy (UNVERIFIED, I could not open the AWS terms): check and set it, otherwise the "we do not train" sentence is not safe for narration text and long-video sound.
8. **Hosting region** (Ireland in the text). Decide and make `backend/stages.json` and `facts.ts` agree.
9. **4K price.** Checklist and your list say 60 a minute. The R258 design, the knobs and `pricing.py` say 30 (minutes 1 to 3) and 50 (minute 4 on); with the knobs unset today it is 30. I wrote 60 (`PRICE.p4k`). Pick one; it is one number.
10. **Free plan is personal use only.** From PLANS.md. Recommend keep (a reason to buy Pro) but it removes a freedom the old terms gave.
11. **Website account deletion.** Email route kept (Play prefers a web request path; audit E14 proposes a form). Recommend build the form.
12. **Effective date.** `EFFECTIVE` in `legal.ts` is still 27 November 2026. Bump it on the day of publishing.
13. **Refund page and the iPhone app.** The page describes web purchases. Recommend do not link it from the iPhone app (Apple 3.1.1(a)); link it from the website footer (done), checkout and Android. The Terms mention that the website sells; if a reviewer objects, remove those words from Terms sections 7 and 8.
14. **Refunds after use.** "Repeated refunds after use may lead us to review the account, and pause purchases" comes from the design's strike rule. Recommend keep; confirm.

## 3. Questions for the lawyer

1. Is a UK company with EU users required to appoint an EU representative (and a UK one for the EU entity, if any)? Is naming the ICO enough?
2. The withdrawal wording and the two checkout boxes: valid for UK (reg. 37) and EU (Art. 16(m)) for credits and generated videos, which may be "service" not "content" (Sky Österreich, C-234/25 as reported)? Is our 14-day refund of unused credits a safe fallback?
3. How long must purchase and tax records be kept (the text says "as long as tax and accounting law requires")? Does it differ for Stripe Managed Payments?
4. Legal basis and wording for sending content to OpenAI, Tavily and the AWS services under UK and EU GDPR, and consent text for the AI screen (is "contract and permission" right, or consent only?). Transfers: are provider terms enough without our own addenda?
5. Photos and videos of children in family media, with a 16+ service: is parent-permission wording enough, and is the age-rating and Texas, Utah, Louisiana position safe?
6. Terms: liability cap (greater of 12 months paid and GBP 100), the light indemnity, the consumer carve-outs, and the "pay for work already started" cancel rule as a fair term for consumers.
7. Auto-renewal and price-rise wording against UK and EU subscription rules and the US state auto-renewal laws; the Apple and Google store wording (24 hour sentence in `subscription.ts` is Apple's usual template from memory).
8. The Free plan "personal use only" restriction and the free-credit anti-abuse clauses.
9. Automated safety decisions (pause, hold) under GDPR Art. 22 and the appeal promise; reporting child sexual abuse material as the text says.
10. DMCA agent registration if US users (Terms section 18); copyright notice procedure.
11. Is it acceptable that a terms page read from the iPhone app mentions that the website sells subscriptions?

**Added 30 Nov (R275, experimental features).** The terms gained a section "Experimental features" (after "AI-generated videos"): the Cartoon style is labelled Experimental where it is chosen, results can vary, normal credits apply, a failed video is not charged, statutory rights are untouched. Question for the lawyer: for a paid feature whose quality we say can vary, is the label at the point of choice plus this section enough in the UK (Consumer Rights Act 2015, digital content of satisfactory quality) and in the EU (Directive 2019/770, article 8(5): the consumer must be specifically informed and accept the deviation expressly and separately), or do we need a one-time explicit acceptance the first time someone picks an experimental style? Owner choice pending: a credits-back option for experimental videos the customer is unhappy with (lead recommends yes, about 3 a month).

## 4. Claims I could not verify (all are flagged where they sit)

1. Library videos are uploaded untouched, so hidden data (place, time) stays in the file: the doc says so, I did not test on a device.
2. "Better dictation audio is held only in memory": code docstring, not a runtime test.
3. OpenAI, Anthropic and Cohere via Bedrock, Tavily, Google, and AWS Polly and Transcribe terms (no training, retention): not re-read from the providers today (section 2.7).
4. The window, staged cancel, edit pricing, "Report this video", the AI consent screen and Settings row, the delete-account subscription warning and Stripe cancel on deletion, web checkout, withdrawal button, claw-back: the texts describe the designs; none is built on this branch.
5. Apple's 24 hour renewal sentence and the store refund and cancel steps are from memory and general knowledge; Apple's subscriptions page has no mandatory wording (read today).
6. The optional web share link is live only if the share stack is deployed on prod; the policy describes it as available on the website.
7. Step Functions 90 day history and PITR 35 days: from the code and docs, not re-checked on AWS.
8. Whether the production stage ends up in Ireland or Oregon.
9. The weekly release of plan credits is a knob (`plan_weekly_release`, default on).

## 5. Where the lead's list and the code differ

Retention: all four lead facts confirmed (uploads 2 days `backend_stack.py:108`; library items until deleted; transient video 7 days after last use, a knob, `library_video_raw.py:112`; digests 30 days `lv/digest.py:39`). Differences: 4K is 30 or 50, not 60, in the design and knobs; the checklist's prod region (eu-west-1) differs from `stages.json` (us-west-2); use ratings, edit pricing, the window and staged cancel are not in the code; library video originals are 20 GB per file, not 2 GB (R216).
