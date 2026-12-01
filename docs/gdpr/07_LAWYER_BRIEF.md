# Brief for a data-protection lawyer (one hour)

Date: 1 December 2026. Owner: founder, Agilegency Ltd. Review date: update before the call. Status: **draft for legal review**. Prepared by an engineering and compliance analyst, not a lawyer. Everything below is a claim for you to check, not a conclusion.

## 1. In one paragraph
VideoMK (Agilegency Ltd, company number 16838077, England and Wales) is an app for iPhone, Android and web that turns a typed or spoken request, plus optional photos and videos, into a narrated video using AI models. Customers are worldwide, including the UK and EU. Adults only (18+, decided 1 Dec 2026). Production runs on AWS in Ireland (eu-west-1). We are pre-launch: free credits only; paid plans (Stripe on the web, Apple and Google in the apps) are built but not on sale. ICO reference ZC137157 appears in our code (not checked on the register). We have no EU office and no EU representative yet.

## 2. Facts that matter
1. **Providers.** AWS (hosting, Bedrock with Anthropic Claude and Cohere, Polly in us-east-1, Transcribe, Cognito, SES). OpenAI (speech to text, image safety moderation). Tavily (web search, query up to 200 characters, no account data). Google Gemini (generic scene text only). Stripe, Apple, Google (billing, sign-in). Stock sites (search words only). Register: `05_PROCESSOR_AND_TRANSFER_REGISTER.md`.
2. **Claude via Bedrock global profiles** may be processed in any AWS commercial region. AWS says model makers have no access to prompts.
3. **User content.** Photos (stripped of hidden data on the device), videos (uploaded as they are), voice (Better dictation to OpenAI, not stored), text. No face recognition. We say we do not train models on user content.
4. **Photo time and place.** Rounded to about 1 km on the device; decision taken: off by default, asked once at first upload, consent record kept (being built, not live; apps default to on today).
5. **AI permission sheet** before the first send; withdrawable; server enforcement still off, planned.
6. **Safety screening** of every request by an AI model (Haiku 5.5, second opinion Sonnet 5.5). Stops are recorded for 90 days (category, time, first 160 characters, fingerprint). Rules: any serious category gives an automatic hold; three stops in 24 hours give an automatic 24-hour pause; eight in 30 days give a hold for review; closure only by a person; appeal by email.
7. **"Use rating" (profiling), not built.** Plan: the same AI call rates each request 1 to 5 for the kind of use; per-account summary; admin-only; a person decides offers or extra credits. Published policy currently says we do not build a marketing profile. DPIA and LIA drafted: `02`.
8. **Free-credit record:** salted hashes of email, Google or Apple identity, app device key; kept 2 years, also after account deletion; no account id.
9. **Deletion** works end to end (apps, web, email route); the sign-in disappears in about 65 to 75 minutes. AWS Step Functions history (contains the request text) is kept by AWS for 90 days and cannot be deleted earlier; backups 35 days. **No data export exists.**
10. **Marketing email:** none exists; opt-in with double opt-in and proof is the decided standard: `06`.
11. **Support mail** (hello@videomk.com) is received by AWS SES in the older AWS account in us-east-1, stored 7 days, and forwarded to the founder's own mailbox.
12. **No cookies or analytics** on the marketing site; the web app stores only sign-in and user choices; the apps have no analytics, ad or crash SDK; local notifications only.

## 3. What we have done
Published privacy policy and terms (EN and ES, 1 Dec 2026) with legal-basis table and retention table; engineering audit of consent and cookies (R350: `docs/PRIVACY_CONSENT_AUDIT_R350.md`); earlier legitimate-interest assessment (`docs/LIA_USAGE_SCORING_2026-11-27.md`); account deletion flow with Apple revoke; AI consent sheet; and, in `docs/gdpr/`: plain-words guide (`00`), record of processing (`01`), DPIA and LIA (`02`), retention schedule (`03`), rights and breach runbook (`04`), processor and transfer register (`05`), consent standard (`06`).

## 4. Questions (in order of importance)

### A. Establishment, representative, authority
1. Do we need an **EU representative** under Art. 27 EU GDPR? Our view: yes (EU users, EU languages, euro prices, no EU establishment; servers in Ireland do not create one). Any reason to say otherwise?
2. Which providers would you recommend for the representative role, and what should the contract and the policy sentence say? We have not priced any; please suggest two or three to compare (we know the market has several paid services; none checked).
3. With no EU establishment, is there **no lead authority** (no one-stop-shop), so each EU authority is competent? What does that mean for breach notifications and complaints?
4. UK: we are a UK controller, so we believe no UK representative is needed. Confirm. Is the ICO registration (fee tier 1) correct for our size?

### B. Regulatory scope beyond GDPR ("which other rules apply?")
5. Which of these apply, and what must we do for each: UK PECR and the Data (Use and Access) Act 2025 changes to PECR; EU ePrivacy Directive; the EU AI Act (Art. 5 prohibitions and transparency duties for AI-generated video: we label AI content where platforms ask; do we need an on-screen label?); the UK Online Safety Act or EU Digital Services Act for videos users share by public link; consumer-law information duties for digital content (14-day withdrawal waiver wording); US state privacy laws (thresholds) and California.
6. Does the December 2026 amendment to AI Act Art. 5 (reported as banning AI that generates child sexual abuse material and non-consensual intimate imagery) require anything of our safety check? (We read this only on a reproduction of the text, not EUR-Lex.)

### C. Lawful bases and profiling
7. **Profiling lawfulness.** Is legitimate interest a sound basis for the planned 1 to 5 use rating, given it targets offers? Is consent safer, especially for EU users and marketing-related profiling? Any condition we have missed in the DPIA safeguards?
8. **Article 22 (UK as amended by the DUAA, and EU).** Is anything solely automated with a legal or similarly significant effect? Our assessment (`02` section 7): the safety refusal and 24-hour pause are automatic but probably not significant; a hold is automatic in trigger but reviewed by a person; closure is human. Is the human-review path enough? Under the new UK Arts. 22A to 22D, what notice and contest rights must we publish?
9. **AI sending: contract or consent?** We rely on contract for the core service and ask a permission on top (store rules). Should we describe it as consent in the policy? Does the permission need to be freely refusable?
10. **Photo time and place:** is consent the right basis, and does "off by default, asked once" meet Art. 7? Does the rule cover place and time hidden in video files?
11. **Third parties in photos and videos** (including children photographed by an adult user): what basis and what wording do we need? Any duty to those people?
12. **Criminal-offence data (Art. 10):** our safety stop records name categories such as sexual content involving minors. Basis and safeguards?
13. **Free-credit record kept 2 years after deletion:** proportionate, or reduce to 12 months? Do device markers (App Attest, DeviceCheck, Play Integrity) need more than our disclosure (PECR regulation 6 on information stored on a device)?

### D. Transfers
14. **UK to US:** can we rely on the UK-US data bridge for each US provider on the DPF list, and on the IDTA or UK Addendum for others? Do you need a transfer risk assessment for any? Which providers do you expect to be certified (we have only a search-result record for AWS)?
15. **EU to US with no EU establishment:** how does the EU-US DPF help us, if at all, since our company is in the UK?
16. **Bedrock global inference profiles:** is processing in any AWS region acceptable, or should we move Claude to a UK or EU-only profile?
17. **Provider terms we could not confirm:** Tavily (no DPA found; it calls itself a controller): do we need a controller-to-controller arrangement, or must we drop it? OpenAI: 30-day abuse-monitoring retention and the DPA acceptance route. Gemini API: paid versus unpaid terms. Apple and Google: is any DPA needed?

### E. Children and age
18. **Age 18 decision.** Is a self-declaration at sign-up plus 18+ store ratings enough? Does the ICO children's code or the new "children's higher protection matters" duty apply to an 18+ service that people under 18 may still reach?
19. Terms and policy wording for family photos of children uploaded by adults.

### F. Records and deletion
20. **Erasure versus the 90-day AWS Step Functions history** and 35-day backups: is disclosure plus "beyond use" enough, or must we change the architecture (we propose to stop putting the request text and coordinates in the workflow input)?
21. **Purchase records** when payments start: what must we keep and for how long (accounting records), and how do we reconcile with erasure? Do you advise Stripe Managed Payments (merchant of record)?
22. **Safety hold left behind after account deletion:** may we keep a keyed hash to stop evasion?
23. **Retention of consent proof, feedback and support mail:** are 6 years, 24 months and 24 months defensible?

### G. Rights and breaches
24. Is our manual export procedure acceptable, or is a self-service export expected? Time limits and extensions in practice?
25. Breach reporting: to the ICO within 72 hours; to EU authorities too? Through which route?

### H. Documents
26. Please review the privacy policy and terms against `01` and `03` and tell us what must change before the first paid sale.

## 5. Documents attached (all in `docs/gdpr/` unless noted)
`00_PLAIN_WORDS_GUIDE.md`, `01_RECORD_OF_PROCESSING.md`, `02_DPIA_AI_RATING_AND_PROFILING.md`, `03_RETENTION_SCHEDULE.md`, `04_DATA_SUBJECT_REQUESTS_AND_BREACH_RUNBOOK.md`, `05_PROCESSOR_AND_TRANSFER_REGISTER.md`, `06_MARKETING_AND_CONSENT_RECORDS.md`; plus `frontend/src/data/legal/privacy.ts` and `terms.ts`, `docs/PRIVACY_CONSENT_AUDIT_R350.md`, `docs/LIA_USAGE_SCORING_2026-11-27.md`, `docs/ACCOUNT_DELETION.md`, `docs/INTAKE_AND_SAFETY.md`, `docs/LEGAL_SIGNOFF_2026-11-30.md`.

## 6. What the analyst could not verify
The DPF list (script-driven page); EDPB territorial scope guidelines text; EUR-Lex GDPR and AI Act text; Tavily, Apple, Cohere and Google Play terms; AWS Service Terms text; whether the ICO register shows our entry; deployed AWS settings (no AWS access used).
