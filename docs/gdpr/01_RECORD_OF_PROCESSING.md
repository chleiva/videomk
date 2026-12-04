# Record of processing activities (GDPR Art. 30 and UK GDPR Art. 30)

Date: 1 December 2026. Owner: founder, Agilegency Ltd. Review date: 1 March 2027, then every 12 months and at every new feature. Status: **draft for legal review** (not legal advice).
Built from the code on `origin/main` at `1783b2bb` and the published privacy policy (1 Dec 2026). Decisions taken 1 Dec 2026 and **being implemented on `r351-consent-age`, not live**: photo time and place off by default and asked on first upload; minimum age 18; marketing email opt-in with proof; AI permission required once builds are out. Where this file says "after r351" it means those changes.

## 1. Controller

| Item | Value |
|---|---|
| Controller | Agilegency Ltd, company number 16838077, registered office c/o SG Accounting, 1 Cedar Office Park, Cobham Road, Wimborne, BH21 7SB, United Kingdom |
| Contact for data questions | hello@videomk.com (mail arrives in the founder's mailbox; see activity 11) |
| ICO registration | Reference ZC137157 (from `frontend/src/data/legal.ts`; not checked on the ICO register) |
| Data protection officer | None (not required; see `00_PLAIN_WORDS_GUIDE.md` item 9) |
| EU representative (Art. 27) | **TO DO: appoint** and add name and address here |
| Joint controllers | None |
| Where servers are | Production stage `prod` runs in AWS account 552357225438, region eu-west-1 (Ireland) (`backend/stages.json`). The marketing website, DNS and inbound mail are in the older AWS account 464863885161 (us-east-1 for site and mail; see `docs/DEPLOY.md`) |

## 2. How to read the tables

People ("data subjects"): **U** = adult app users (age 18 after r351), **T** = third parties who appear in a user's photos, videos, voice or text, **E** = people who email support, **V** = website visitors.
Retention numbers come from the code; where the policy differs, `03_RETENTION_SCHEDULE.md` says so.
Security measures common to all activities (not repeated): HTTPS only; encryption at rest (S3-managed keys, DynamoDB default); private buckets with public access blocked; every API call checked against the signed-in account (path user must equal token `sub`); short-lived presigned links; per-function least-privilege roles; production resources retained on deletion of the stack; deletion protection on the user pool; admin console with passkey, audit log 400 days. Details in `04_...` section F.
Processor regions: see `05_PROCESSOR_AND_TRANSFER_REGISTER.md`.

## 3. Activities

### A1. Account and sign-in
| Field | Content |
|---|---|
| Purpose | Create and recognise the account; sign in; account email (verification, reset) |
| People | U |
| Data | Email address, Cognito user id (`sub`), password (stored by Cognito as a hash, never readable by us), email-verified flag; for Google or Apple sign-in: the provider's identity id and email (Apple may give a private relay address). **No name is requested or stored** (R302) |
| Recipients (processors) | AWS: Cognito, SES (sign-up and reset email from no-reply@videomk.com), region eu-west-1. Google or Apple as independent providers when chosen |
| Transfers | AWS inside eu-west-1. Google and Apple: US companies acting for themselves |
| Retention | While the account exists. On deletion: Cognito user deleted last, 65 to 75 minutes after the request (`ACCOUNT_DELETION.md`) |
| Legal basis | Contract (Art. 6(1)(b)) |

### A2. Video requests and generation
| Field | Content |
|---|---|
| Purpose | Turn a typed or spoken request, options and answers into a narrated video |
| People | U; T if named or shown |
| Data | Request text, options (length, look, language, subtitles), answers to clarifying questions, edits, the plan (script), narration audio, finished video, source list and credits, time zone, request time, cost fields |
| Recipients | AWS: Bedrock (Anthropic Claude Sonnet 5.5 and Haiku 5.5 through global inference profiles, which AWS may route to any commercial region), Polly (narration text, us-east-1), Step Functions, Lambda, S3, DynamoDB. Tavily (a web query up to 200 characters, no account data). Stock sites (search words only). OpenAI and Google (Gemini) only for generic library images and clips described without personal data |
| Transfers | Bedrock global profiles: possibly outside UK and EEA; Polly in US; Tavily and OpenAI US. See `05` |
| Retention | Videos, narration, plan, request text: until the user deletes them or the account. Working files 7 days (S3 tag rule). Orphan uploads 2 days. Step Functions execution history (contains the request text and options): **90 days after the run, not deletable earlier** (AWS). CloudWatch logs 14 days. Prompt tap (audit capture of model requests): off by default, test accounts only, working files 7 days, never customers |
| Legal basis | Contract. The AI-sending permission is asked first (app-store rules and transparency). **Question for lawyer:** whether to call that permission GDPR consent or a transparency step on top of contract (consent that cannot be refused without losing the service is not "freely given") |

### A3. Media library (My media) and uploads
| Field | Content |
|---|---|
| Purpose | Store the user's photos and videos, find them by description, reuse them in videos |
| People | U; T (faces and places in pictures; no face recognition is run) |
| Data | Original photos and videos, previews, a numeric embedding of each photo and of each video preview, short written description (after first use), collections, date taken, place name if allowed, search words (used to answer; not stored per docs) |
| Recipients | AWS S3, S3 Vectors, DynamoDB, Bedrock (Cohere Embed for fingerprints, Claude for descriptions and safety). OpenAI moderation (a contact sheet of pictures from a video) |
| Transfers | Cohere through Bedrock in EU-geography AWS regions. Claude through global profiles. OpenAI US |
| Retention | Until the user deletes the item or the account. Working clip 14 days. A long video attached to one video only: about 7 days after last use. Long-video analysis: copy and work files 7 days, results 30 days; text digest 30 days. Photo originals removed once the clean copy is made; unused uploads 2 days. Backups: production tables 35 days (point-in-time recovery) |
| Legal basis | Contract. For pictures of third parties: our legitimate interest in providing the service the user asked for (the household exemption covers the user, not us as the service provider). **Lawyer to confirm** |

### A4. Photo and video time and place (consent)
| Field | Content |
|---|---|
| Purpose | Put a story in order and name places ("Phuket, Thailand") |
| People | U; T |
| Data | Time taken; place rounded to about 1 km on the device; place name made on our servers from our own map data (no third party receives it) |
| Recipients | AWS only |
| Retention | Place name and time stay with the video. Rounded coordinates stay in the stored request copy (until the video is deleted) and in the Step Functions history (90 days). Not in the video plan |
| Legal basis | **Consent** (Art. 6(1)(a)), after r351: **off by default**, asked on the first upload (wording version 2 since 4 Dec 2026, R462: "With the time and place of your photos and videos, your video can tell the story day by day and name the places you visited."; `docs/CONSENT_WORDING_R462.md`) with Allow and Not now, stored with version and timestamp, withdrawable in Settings. Today (before r351 ships) the apps default to on: that is not valid consent; fix is in progress |
| Open point | Video files are uploaded untouched and may carry hidden place and time. Reading it "only when allowed" must apply to server-side reading too (lawyer and engineer to confirm) |

### A5. AI rating of requests (profiling) , PLANNED, NOT BUILT
| Field | Content |
|---|---|
| Status | **Not in the code on `origin/main`** (no rating field in `common/intake.py` or `request_intake.py`; tracker R140). The live privacy policy says we do not build a marketing profile. Must not start until the DPIA (`02`) is signed and the policy is updated |
| Purpose | Rate the kind of use 1 to 5 to find good prospects and decide offers or extra credits. A person decides outreach |
| People | U |
| Data | A number 1 to 5, a broad kind of use, counts; a rolling summary per account. No free-text reasoning, no sensitive inferences |
| Recipients | Computed in the same Bedrock call as the safety check (Claude Haiku 5.5); read by admins only through the admin report |
| Retention (design) | Each rating 12 months at most; summary while the account exists; both deleted on objection and on account deletion; never put in the Step Functions input or logs |
| Legal basis | Legitimate interest (Art. 6(1)(f)) with opt-out and objection honoured; marketing messages only on consent (A12) |

### A6. Request check and safety screening
| Field | Content |
|---|---|
| Purpose | Refuse prohibited requests, protect people, enforce the rules, report where the law requires |
| People | U; T |
| Data | Request text and attached pictures (to the model); on a stop: category, severity, time, first 160 characters, one-way fingerprint of the request, tied to the account. Pause (24 hours) and hold (until review) states in the admin-only flags table |
| Recipients | AWS Bedrock (Claude Haiku 5.5, second opinion Sonnet 5.5). OpenAI moderation for pictures from videos |
| Retention | Stop records 90 days (table TTL). On deletion re-keyed to a scrambled reference for the rest of the 90 days (`ACCOUNT_DELETION.md` section 6). Production backups up to 35 days more |
| Legal basis | Legitimate interest (preventing harm and abuse); legal obligation where the law requires action (for example reporting child sexual abuse material) |
| Automated decision | The stop and 24-hour pause are automatic; a hold, suspension and closure are reviewed by a person. See `02` section 7 |
| Zero-tolerance categories (R513, 4 Dec 2026) | A stop in one of five categories holds the account at once: sexual content involving minors, practical help for violence or attacks (including mass-casualty weapons), support for terrorism or violent extremism, human trafficking, targeting a private person. The stored record is the same as for any stop (category, severity, time, 160 characters, fingerprint, 90 days); no new field and no longer retention |
| Safety judge (R509, knob `safety_judge_on`, off by default) | Only when the model check failed and the word screen flagged the request: one more Claude call on Bedrock reads the request text (same processor as the request check, nothing new stored). A soft refusal and an "ok" store nothing; a stop is stored as above. Logs carry the category, the decision and a confidence, never the words |
| Amazon Bedrock Guardrails (R523, knobs `guardrails_on`, `guardrails_output_on` and their shadow variants, all off by default; `docs/GUARDRAILS_DESIGN.md`) | AWS's managed safety classifier (same processor, AWS Bedrock; no model provider involved). INPUT: the request text, the answers, up to 4,000 characters of an attached document or web page (its start plus samples), a clip's transcript and the machine-written descriptions of attached clips. OUTPUT: the texts of the finished script (narration, on-screen texts, titles, picture search words). No images are sent. Processed through the EU cross-Region guardrail profile: the text may be processed in eu-central-1, eu-west-1, eu-west-3 or eu-north-1 (all EU; the same EU routing the Claude calls already use); the guardrail configuration stays in eu-west-1. We store nothing new: a hit is decided by the safety judge and a stop is stored exactly as above; logs carry the policy names, confidence levels, decision and cost, never the words. AWS retention of guardrail inputs is not stated in the AWS pages read on 4 Dec 2026 (Bedrock does not share content with model providers): to confirm before switching on (open item in the design) |

### A7. Free-credit abuse prevention and device checks
| Field | Content |
|---|---|
| Purpose | One set of free credits per person; stop bots |
| People | U |
| Data | Salted HMAC of normalised email, of the Google or Apple identity and of the app device key (no account id); counts of sign-ups per IP address and network block (hash); App Attest, DeviceCheck or Play Integrity verdict and an installation key; a disposable-email domain check against a public list |
| Recipients | AWS (DynamoDB, Secrets Manager for the key). Apple or Google for the device verdict |
| Retention | Free-credit record 2 years (`claim_retention_days` 730), kept after account deletion, no backup on purpose. IP counters up to 8 days |
| Legal basis | Legitimate interest. **Lawyer:** is 2 years proportionate? (see LIA open point) |

### A8. Feedback
| Field | Content |
|---|---|
| Purpose | Learn from users; handle reports of videos |
| People | U |
| Data | Message text as written, kind, app and version, language, screen, time, account id |
| Recipients | AWS DynamoDB, SES (daily email to the founder with a shortened code, not the address; region eu-west-1) |
| Retention | **No end date** (table has no TTL; retained). On account deletion the row is kept with the account id replaced by a one-way code; the text stays. Proposed: 24 months (see `03`) |
| Legal basis | Legitimate interest |

### A9. Billing and credits (Stripe, Apple, Google)
| Field | Content |
|---|---|
| Status | Credits and the wallet are live (free credits). **Paid purchases are not on sale** (`PURCHASES_LIVE` false). The pay stack (Stripe web, Google Play, Apple) is built but not switched on |
| Purpose | Keep credit balances right; when live: take payment, subscriptions, refunds, tax records |
| People | U |
| Data | Credit buckets and ledger rows (reason, amount, time); plan and renewal; when live: order or transaction ids, product, status, Stripe customer id, checkout choices (immediate start and withdrawal acknowledgement with wording and time). Never card numbers |
| Recipients | AWS (DynamoDB wallet, pay table, SQS, Lambda). Stripe on the web; Apple and Google in their stores |
| Retention | Wallet rows deleted at account deletion. Ledger rows removed by TTL after 25 months (`ledger_retention_months`). Pay events 90 days. **Gap:** the pay table (subscriptions, orders, links) is not in the account-deletion coverage list. When payments go live, decide what tax records to keep (UK companies normally keep accounting records 6 years: confirm) and delete the rest |
| Legal basis | Contract; legal obligation for invoices and tax; legitimate interest for fraud and refund abuse |

### A10. Notifications
| Field | Content |
|---|---|
| Purpose | Tell the user when a video is ready |
| Data | **Local notifications only** on iPhone and Android, scheduled on the device; no push token, no Firebase or APNs registration in the code (audit R350). Nothing is sent from our servers |
| Recipients | None |
| Retention | On the device |
| Legal basis | Contract (feature the user switched on); operating-system permission. If Firebase push is added (approved in principle 29 Nov), this entry, the policy and the store forms must change first |

### A11. Support email
| Field | Content |
|---|---|
| Purpose | Answer people who write to hello@videomk.com |
| People | E (users and non-users) |
| Data | Sender address, name if given, message and attachments |
| Recipients | AWS SES inbound (old account, us-east-1) stores the raw mail in S3 and forwards a copy to the founder's mailbox at agilegency.com. **The mailbox provider is not recorded: TO DO** |
| Retention | Raw mail in S3 7 days. Mailbox copy: no rule. Proposed: delete support threads 24 months after the last message |
| Legal basis | Legitimate interest and contract (answering the person) |

### A12. Marketing email (PLANNED, NOT BUILT)
| Field | Content |
|---|---|
| Status | No marketing email feature exists. Nothing is sent. Standard in `06` |
| Data (design) | Email, consent record (wording version, time, source, double opt-in click, IP and user-agent hash), unsubscribe time |
| Retention | Consent proof kept while subscribed and 6 years after withdrawal (limitation period; proposed, lawyer to confirm). Suppression entry kept as long as needed to honour the unsubscribe |
| Legal basis | Consent (PECR reg. 22 and GDPR Art. 6(1)(a)); soft opt-in not relied on |

### A13. Logs and security
| Field | Content |
|---|---|
| Purpose | Keep the service secure and fix faults; protect against abuse |
| People | U, V, E |
| Data | CloudWatch logs (user id, no email address by design), IP address as seen by AWS front ends (API Gateway, CloudFront, Cognito, WAF), CloudTrail management events (staff and role actions), admin console audit log |
| Recipients | AWS (CloudWatch, CloudTrail, WAF) |
| Retention | CloudWatch 14 days for most functions; 30 days for video upload, long-video analysis, payments, inbound mail forwarder; 3 months for admin tool logs; CloudTrail 400 days; admin audit log 400 days locked (+30). No API Gateway or CloudFront access logs were found in the CDK code |
| Legal basis | Legitimate interest (security); legal obligation for some records |

### A14. Dictation (voice)
| Field | Content |
|---|---|
| Purpose | Turn a spoken request into text |
| People | U; T if heard |
| Data | Free plan: phone or browser speech engine (Apple, Google or browser maker); we get text only. Pro and Max "Better dictation": the recording goes to OpenAI for transcription, held in memory only. We keep length, model, language and cost for 40 days (`dictation.TTL_S`). Video sound: if the user chooses, sound of a short clip goes to OpenAI; long videos go to Amazon Transcribe in our account |
| Recipients | OpenAI (US), Amazon Transcribe, Apple or Google |
| Retention | Recording: not stored. Metadata 40 days. Transcribe jobs and files deleted when done |
| Legal basis | Contract, plus the AI permission and the operating-system microphone permission. Voice is personal data but not special category unless used to identify (we do not) |

### A15. Account deletion and requests
| Field | Content |
|---|---|
| Purpose | Honour deletion and rights requests |
| Data | Deletion job (account id and step times); Apple revoke state; for safety, the re-keyed record (A6) |
| Recipients | AWS (SQS, DynamoDB). Apple (revoke token) when switched on |
| Retention | Job record 30 days after finishing (TTL). Safety and free-credit records as above. Data not deletable by us: Step Functions history 90 days, backups 35 days, provider records |
| Legal basis | Legal obligation (Art. 17) |

### A16. AI consent record
| Field | Content |
|---|---|
| Data | Version, time, platform, app version (one item per account in the usage table) |
| Retention | Until withdrawal (then removed) or account deletion |
| Legal basis | Legal obligation (accountability, Art. 7(1)). After r351 the same pattern is used for the photo time and place consent |

### A17. Website (marketing) and the web app
| Field | Content |
|---|---|
| Data | Visitor IP and request seen by CloudFront and S3 (old AWS account); browser storage on the web app: tokens, language, theme, Create choices, notice flag. No cookies of ours, no analytics, no third-party requests (audit R350) |
| Retention | Browser storage until cleared or sign-out; server logs not found |
| Legal basis | Necessary storage (ePrivacy Art. 5(3) exemption); legitimate interest |

## 4. Special categories and criminal-offence data
Not collected on purpose. Request text and pictures can contain anything the user chooses (health, beliefs, etc.). The rating (A5) must not infer or store such categories. Safety stops record a category such as "child sexual content", "terrorism support" or "human trafficking" (R513) tied to an account: this may amount to criminal-offence-related data (Art. 10). **Lawyer to confirm** the basis for those records (legal obligation and legitimate interest with safeguards).

## 5. Gaps found while writing this record
1. Pay table missing from deletion coverage (A9).
2. Feedback has no retention end (A8).
3. Support mailbox retention and provider unrecorded (A11).
4. Photo time and place default on in apps today (A4) until r351 ships.
5. Policy retention table lacks payments logs (30 days), inbound mail (7 days), CloudTrail (400 days).
6. EU representative not appointed.
