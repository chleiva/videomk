# DPIA and legitimate-interest assessment: AI rating of requests, profiling, and AI processing of photos, videos and voice

Date: 1 December 2026. Owner: founder, Agilegency Ltd (controller). Review date: before the rating is built; then 1 June 2027 and at every change to the rating, the models or the providers. Status: **draft for legal review** (not legal advice). Follows the ICO DPIA structure (ICO "When do we need to do a DPIA" page read 1 Dec 2026; the ICO "How do we do a DPIA" page and the EDPB/WP248 guidelines were not read in full: structure from the ICO template as I know it. A lawyer or the ICO template should be used to check it).
Decisions taken 1 Dec 2026, being built on `r351-consent-age` and **not yet live**: minimum age 18; photo time and place off by default; marketing email opt-in with proof; AI permission required.

## 0. The most important fact

**The "use rating" does not exist in the code today.** There is no rating field in `common/intake.py`, `request_intake.py` or `video_brief.py` on `origin/main` (checked 1 Dec 2026), tracker R140 says "approved, queued, not built", and the published privacy policy (1 Dec 2026) says we do not build a marketing profile. This DPIA is therefore written **before** the feature, as the law intends. **Do not build or switch on the rating until section 11 is signed and the privacy policy is updated and users informed.** Parts of the DPIA that cover things that do exist (AI on photos and videos, voice, safety blocking, free-credit record) describe the live system.

## 1. Why a DPIA (screening)

The ICO says a DPIA is required where processing is likely to cause high risk, and lists processing types that always need one, including large-scale profiling, "innovative technologies" (AI) combined with another risk criterion, data matching, tracking, and targeting children or other vulnerable people (page read 1 Dec 2026).

| Trigger | Applies? |
|---|---|
| Profiling / evaluation of personal aspects | Yes (the rating) |
| Innovative technology (AI models on content) | Yes |
| Automated decisions with significant effect | Possibly the safety stop (section 7) |
| Special category data on purpose | No |
| Large scale | Not yet; planned growth |
| Children | Not intended: minimum age 18 |
| Vulnerable people | Possible (people uploading family photos) |
Conclusion: do a DPIA for (1) the rating and (2) AI processing of the user's photos, videos and voice, and record the safety screen inside it.

## 2. Description of the processing

### 2.1 Nature: the data flows (from the code)

**Flow 1: request check (live).** The user taps Create. `POST /users/{id}/videos/brief` (`video_brief.py`) makes one call to Claude Haiku 5.5 through Amazon Bedrock with the request text (and the safety text of attached media): returns `{block, unsupported, questions}`. The code (`common/intake.py`, `common/safety.py`) validates the answer. A zero-tolerance verdict is confirmed by a second call (Sonnet 5.5). If the model is unavailable the code falls back to a fixed pattern screen. Rate limit 400 checks per account per day. Source: `docs/INTAKE_AND_SAFETY.md`.

**Flow 2: safety record (live).** Only stops are recorded in SafetyTable: account id, time, category, severity, source (model or fallback), first 160 characters, a request fingerprint, TTL 90 days. Passed requests leave no record. Enforcement is computed from the table: any zero-tolerance stop gives a hold; 3 standard stops in 24 hours give a 24-hour pause; 8 in 30 days give a hold for review; staff can hold or clear (`backend/scripts/safety_admin.py`). Closure is by a person only (policy and Terms 9). Visible to: staff with AWS credentials and the admin console (reasons required to open a prompt: design `ADMIN_CONSOLE_DESIGN_2026-11-28.md` section 2.5).

**Flow 3: generation (live).** Request text, options and, if attached, thumbnails of photos (ten to a sheet), pictures from videos, short speech snippets go to Claude on Bedrock to write and check the script and describe media; narration text goes to Polly (us-east-1); the video is rendered in AWS Lambda; Tavily receives a web query up to 200 characters when research is needed; OpenAI receives a contact sheet of pictures for moderation, dictation recordings and short clip sound for transcription; Cohere Embed (Bedrock) turns photos and search words into numeric fingerprints. Photo files are stripped of hidden data on the device; video files are uploaded as they are.

**Flow 4: voice (live).** Better dictation (paid plans): the recording goes app to our server to OpenAI, held in memory only; we keep length, model, language, cost for 40 days. Free plan: the phone's or browser's own recogniser; we get only text.

**Flow 5: the rating (planned).** In the same Bedrock call as the request check, the model also returns a number 1 to 5 for the kind and seriousness of use (5 proper business or publishing use; 1 a throwaway test). The code stores the number, a broad kind of use and counts, plus a rolling per-account summary. Only the admin report reads it. A person decides whom to contact with offers or extra credits. Design: `docs/LIA_USAGE_SCORING_2026-11-27.md` section 2.5.

**Flow 6: free-credit record (live).** Salted HMAC of normalised email, Google or Apple identity and device key, no account id, 2 years.

### 2.2 Scope
- Data subjects: adult users (18+, after r351); third parties who appear in uploads (family, friends, strangers).
- Volume: small today (pre-launch); designed for growth to many thousands.
- Retention: see `03_RETENTION_SCHEDULE.md`.
- Special-category data: not sought. Pictures and text may reveal it by themselves. The rating must not output or store it.
- Criminal-offence data: safety stop records may name categories such as sexual content involving minors; kept 90 days, admin-only.

### 2.3 Context
Adults making videos about their work, travel and families. People would expect the provider to check content for safety and to use AI to make the video. They may **not** expect each request to be rated for commercial value. That gap is closed only by plain notice (policy section and in-app) and an opt-out. There is no vulnerable group by design; family photos of children are possible and covered in section 6.

### 2.4 Purposes
1. Make the video (contract).
2. Keep the service safe and lawful (legitimate interest; legal obligation).
3. Understand how the service is used and reward good users (rating; legitimate interest; marketing messages only with consent).
4. Stop repeat claims of free credits (legitimate interest).

## 3. Consultation
Users have not been consulted. Proposed: a short line at the AI permission screen and a notice before any rating starts (the Terms promise 14 days' notice of material changes). The lawyer's hour (`07_LAWYER_BRIEF.md`) is the external consultation. Processors' documentation: AWS Bedrock data protection page (read 1 Dec 2026: model providers have no access to prompts or completions; abuse detection page not read).

## 4. Necessity and proportionality

| Question | Answer |
|---|---|
| Lawful basis | Table in `01_RECORD_OF_PROCESSING.md`. Rating: legitimate interest. Photo time and place: consent. AI sending: contract plus the permission |
| Does it achieve the purpose? | Yes for 1 and 2. For 3, the rating gives a per-account signal that aggregate counts cannot |
| Less intrusive way? | Asking users what they use it for (planned, as complement); counting videos only; a person reading prompts (more intrusive). Rejected as not equal or worse |
| Data minimisation | Rating reuses text already processed; stores a number, a kind and counts, no free-text reasoning. Safety stops store 160 characters, not the request. No face recognition anywhere in the code (checked: no Rekognition or face code) |
| Quality | Model errors are possible. Rating has no adverse effect. Safety stops can be wrong: appeal route and human review |
| Transparency | Privacy policy (to add a rating section on launch); AI consent sheet; Terms section on safety |
| Rights support | Deletion built. Export not built (`04`). Objection to rating: to build (flag that stops rating and deletes ratings). Human review of stops by email |
| Processors | AWS (DPA automatic), OpenAI (accept online), Tavily (no DPA found), Google Gemini only for generic descriptions (paid terms needed) |
| International transfers | `05` |
| Training | No use of user content to train models. Risk: AWS "AI services opt-out" policy for the organisation was noted as off for Polly and Transcribe (`docs/LEGAL_PUBLISHED_2026-12-01.md` section 3.8). **Switch it on** (owner decision) |

## 5. Legitimate-interest assessment (ICO three-part test)

ICO sources read 1 Dec 2026 via the earlier assessment (`docs/LIA_USAGE_SCORING_2026-11-27.md`, pages fetched 27 Nov); I did not refetch them.

### 5.1 Rating (planned)
- **Purpose test.** Commercial interest: know who has a real use, where to spend free credits, what to build. Lawful, specific, real. Direct marketing is a recognised purpose; profiling to target it must be stated specifically.
- **Necessity test.** A per-account signal is needed for "which accounts to talk to". Aggregates do not do that. Data is minimal. Not necessary for any purpose in a way that justifies sensitive or free-text profiling: stored fields are limited.
- **Balancing test.** Impact low: only benefits (offers, extra credits), no price, quality, limit or enforcement effect. Harms: feeling watched, unwanted marketing, unequal gifts, wrong rating. Mitigations: notice, easy objection, deletion, admin-only access, human decides outreach, no sensitive inference, 12-month retention, separation from enforcement. Adults only. **Result:** acceptable if the safeguards in section 8 are built. Right to object to profiling for direct marketing is absolute: honour every objection. Email offers use consent, not legitimate interest.
- **Open point:** EU authorities take a stricter line on profiling for marketing; for EU users consent may be needed (lawyer).

### 5.2 Safety screening and abuse records
Result as in the earlier assessment: interest in preventing harm and fraud is real; records are minimal and short; human review of holds and closures; impact higher than rating because outcomes can be adverse. Acceptable with safeguards. Also consider the "recognised legitimate interest" (crime prevention) under the Data (Use and Access) Act 2025: lawyer to say whether it applies.

### 5.3 AI processing of photos, videos and voice
- **Purpose:** the service the user asked for. Basis is contract, so no LIA is strictly needed for the core flow; an LIA is recorded for the parts beyond contract: moderation by OpenAI, the 90-day Step Functions history, safety checks of pictures.
- **Necessity:** a video from photos needs a model to look at them. No on-device alternative for the quality.
- **Balancing:** users choose uploads; third parties in pictures have no relationship with us (risk): mitigated by no identification, no face recognition, no use beyond the video, deletion on request.

## 6. Risks to individuals

Scale: likelihood Remote / Possible / Probable; severity Minimal / Significant / Severe; overall Low / Medium / High.

| # | Risk | L | S | Overall |
|---|---|---|---|---|
| R1 | Rating is wrong or unfair, a user is overlooked for offers | Probable | Minimal | Low |
| R2 | Rating infers or exposes sensitive topics (health, beliefs) from request text | Possible | Significant | **Medium** |
| R3 | Users do not know they are rated (loss of trust, transparency failure) | Probable | Significant | **Medium** |
| R4 | Rating leaks into price, limits or enforcement later ("function creep") | Possible | Significant | **Medium** |
| R5 | Rating or summary kept in records we cannot delete (Step Functions 90-day history, logs) | Possible | Significant | **Medium** |
| R6 | Safety stop wrongly blocks or pauses a legitimate user (false positive), or a hold stays after deletion | Possible | Significant | **Medium** |
| R7 | Automated stop treated as a decision "with similarly significant effect" without safeguards | Remote | Significant | Low-Medium |
| R8 | Photos or videos of third parties, including children, processed without their knowledge | Probable | Significant | **Medium** |
| R9 | Hidden place and time in uploaded video files read without consent | Possible | Significant | **Medium** |
| R10 | Voice recordings kept or reused (Better dictation) | Remote | Significant | Low |
| R11 | A provider uses content to train or keeps it (Tavily may use queries; unpaid Gemini terms; Polly/Transcribe opt-out off) | Possible | Significant | **Medium** |
| R12 | Transfers to the US or any AWS region by Bedrock global profile with no tool recorded | Possible | Significant | **Medium** until `05` is complete |
| R13 | Breach exposes prompts, photos, videos | Remote | Severe | **Medium** |
| R14 | A staff member browses prompts or photos | Remote | Significant | Low-Medium |
| R15 | Under-18 users despite the limit | Possible | Significant | **Medium** until age confirmation ships |
| R16 | Free-credit record kept 2 years after deletion (erasure complaint) | Possible | Minimal | Low |
| R17 | Marketing sent without valid opt-in | Possible (if built badly) | Significant | **Medium** |
| R18 | Rights requests not answered in one month (no export) | Possible | Significant | **Medium** |

## 7. Automated decision-making (Art. 22)

**Rule.** The ICO page (read 1 Dec 2026) says Art. 22(1) gives the right not to be subject to a decision based solely on automated processing, including profiling, that has a legal or similarly significant effect. It says "the decision must have a serious impact"; examples are automatic refusal of an online credit application or e-recruiting without human intervention. Allowed only if necessary for a contract, authorised by law, or with explicit consent, and with safeguards (human intervention, explanation, a way to challenge). The page does not mention the Data (Use and Access) Act 2025. My understanding (not read from an official source) is that the Act replaced Art. 22 in UK law with Articles 22A to 22D, restricting only "significant decisions" and special category data, with safeguards of information, representations, human intervention and a way to contest. **Lawyer to confirm** both the UK and EU positions.

| Decision | Solely automated? | Legal or similarly significant effect? | Assessment | Human path |
|---|---|---|---|---|
| Rating 1 to 5 | Rating yes; use of it no (a person decides outreach) | No: gifts and offers only | Outside Art. 22 provided rating never drives price, limits, quality or enforcement | n/a |
| Safety **refusal** of a request | Yes | Low: one request is refused, nothing charged, a fixed neutral sentence | Probably not significant. One-off refusal of a free creative service | User may email for human review; staff `safety_admin.py show/clear` |
| **24-hour pause** after 3 stops in 24 hours | Yes (computed) | Low: short pause of creating videos | Probably not significant, but it is the nearest to the line | Same email route; staff can clear |
| **Hold** (zero-tolerance or 8 stops in 30 days) | Automatic trigger, but a person reviews: "hold for review", cleared by staff | Moderate: the account cannot create videos until review (paid users might lose service) | Treat as a significant decision: it is **not** solely automated because a person reviews, but add notice and a time target for review | Review by staff within 2 working days (target); appeal by email |
| **Suspension and closure** | No: a person decides | Significant | Human decision | Appeal in Terms 9; answered by a person |
| No free credits (free-credit record match) | Yes | Low: free gift not granted again | Not significant | Email review |

Conclusion: nothing in the live or planned design is solely automated with a legal or similarly significant effect, **provided** holds are reviewed by a person and the human-review path is published and honoured. Safeguards to confirm in the product: tell the user that a pause or hold happened and why in neutral words (the apps show a fixed sentence today: category never shown; consider giving the category on request), and answer review requests within the one-month rights deadline, target 2 working days.

EU AI Act note: Regulation (EU) 2024/1689 Art. 5(1)(c) prohibits social scoring that leads to detrimental treatment. The rating leads only to offers and never to detriment, so it stays outside (reading in `docs/LIA_USAGE_SCORING_2026-11-27.md` section 4; EUR-Lex was empty for the earlier agent; unconfirmed).

## 8. Measures to reduce risk

| Risk | Measure | Owner | Status |
|---|---|---|---|
| R1, R3 | Plain notice before rating starts; rating section in the policy; in-app line at the AI permission screen; 14 days' notice | Founder; r351 branch | To do (rating not built) |
| R2 | Model told not to infer sensitive categories; output restricted to a number, a broad kind and counts; test with sensitive prompts before launch (recorded fixtures, no live cost) | Engineer | To do |
| R3, R18 | Opt-out and objection: account flag that stops rating and deletes ratings and summary; honoured by email | Engineer | To do |
| R4 | Rating never an input to price, limits, queue, quality or enforcement; enforcement never an input to rating; code test that fails if they are joined | Engineer | To do |
| R5 | Rating and summary stored in their own table, never in the Step Functions input or logs; add to the account-deletion coverage guard | Engineer | To do |
| R6, R7 | Human review of holds, suspensions and closures; audit log; target 2 working days; appeal path published; watch `SAFETY_HOLD` lines; fallback screen is narrow | Founder | Partly live |
| R8 | No face recognition; no identification; parent or guardian wording in Terms; deletion on request; use only to make the video | Live | Live |
| R9 | Apply the photo time and place choice to videos too (strip or ignore hidden place and time unless allowed) | Engineer | To do; confirm on a device |
| R10 | Not stored; length, model, language, cost 40 days | Live | Live |
| R11 | Switch on the AWS AI-services opt-out; DPA or zero-retention terms from Tavily, or drop it; Gemini key on paid billing; "no training" sentences checked against each provider's terms | Founder | To do |
| R12 | Complete `05` (DPF list check per provider; DPA copies filed); say in the policy that Claude may run in other AWS regions (done) | Founder | In progress |
| R13 | Breach runbook (`04`); backups; least privilege; consider MFA review of AWS root and admin | Founder | Runbook drafted |
| R14 | Prompt text opened only after a reason and a fresh passkey, logged; no staff tool lists photos | Live (admin design) | Confirm built |
| R15 | Age 18 confirmation at sign-up; store ratings 18+ | r351 branch | In progress |
| R16 | 2 years kept with disclosure; ask lawyer; consider 12 months | Lawyer | Open |
| R17 | `06` standard; double opt-in; no email feature without it | Engineer | To do |
| R18 | Manual export procedure (`04` section A); build a real export if requests appear | Founder, engineer | Manual only |

## 9. Residual risk
After measures, with the rating built to section 8: R1, R3 to R5 Low; R2 Low-Medium (model behaviour cannot be proven perfect: test and monitor); R6 Low-Medium; R8 Medium (we cannot control who appears in a picture: accepted, disclosed); R11, R12 Low once the to-dos are done; R13 Low-Medium. **No residual risk is High**, so prior consultation with the ICO (Art. 36) is not expected to be needed. If the lawyer disagrees on R8 or R2, reconsider.

## 10. Conclusion
- The AI processing of photos, videos and voice, and the safety screen, can continue with the listed measures. Complete R9, R11, R12, R15 first.
- The **rating may be built only if** the safeguards in section 8 for R1 to R5 are built and tested, the policy is updated, existing users are told, and this DPIA is signed. Otherwise do not build it.
- Email offers need the opt-in proof in `06` regardless.
- Review this DPIA when anything in section 2 changes.

## 11. Sign-off

| Role | Name | Decision | Date | Notes |
|---|---|---|---|---|
| Founder (controller) | | Accept / accept with changes / reject | | |
| Technical owner (engineering) | | Measures in section 8 built and tested: yes / no | | |
| Legal adviser | | Reviewed: yes / no | | |
| Data protection contact | | Advice recorded | | |
Next review date: ________
