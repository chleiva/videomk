# GDPR in plain words: the lawyer list explained

Date: 1 December 2026. Owner: the founder (Agilegency Ltd). Review date: 1 March 2027, or sooner if the product changes. Status: **draft for legal review**. I am not a lawyer. This is the best practice I could find from official sources, written so a lawyer can check it in one hour.

Decisions already taken (1 Dec 2026) and being built on branch `r351-consent-age`, not yet live: photo time and place are **off by default** and asked once on the first upload; the minimum age is **18**; marketing email is **opt-in with proof**; the AI permission is switched to **required** once the store builds are out. These documents assume them.

Sources: ICO and EDPB pages, EUR-Lex, provider legal pages. The "Sources and what I could not read" list is at the end. Prices are rough and marked.

## The one-minute version

| What | Mandatory? | Who does it | Time | Cost (rough) |
|---|---|---|---|---|
| ICO registration and yearly fee (UK) | **Mandatory** (looks done: reference ZC137157 is in our code; confirm it is paid) | Founder | 15 minutes a year | GBP 52 (tier 1) or GBP 78 (tier 2), GBP 5 off by direct debit. Read on ico.org.uk 1 Dec 2026 |
| EU representative (Art. 27) | **Mandatory, most likely** (we offer to EU residents, have no EU office) | A paid service; founder signs | 1 to 3 weeks | Unsure: low hundreds to low thousands of EUR a year. Get three quotes |
| UK representative | **Not needed** (we are in the UK) | n/a | n/a | 0 |
| Agreements with providers (DPAs) | **Mandatory** (Art. 28) | Founder, mostly online clicks | 1 to 2 days in total | 0 for most; Tavily and Apple are open items |
| International transfers | **Mandatory** (a tool for each US provider) | Founder + lawyer check | part of the DPA work | 0 |
| Record of processing (Art. 30) | **Mandatory** for us | Done: file `01` | review yearly | 0 |
| DPIA (Art. 35) and legitimate-interest assessment | **Mandatory for the rating/profiling and recommended for AI on photos and videos** | Draft: file `02`; founder signs | before the rating is built | 0 (lawyer review optional) |
| Data subject rights process | **Mandatory** | Runbook: file `04` | one month per request | 0 |
| Breach process | **Mandatory** | Runbook: file `04` | 72 hours to tell the ICO | 0 |
| DPO | **Not needed** | n/a | n/a | 0 |
| Age and children | **Mandatory to be consistent** | Code on `r351-consent-age` | in progress | 0 |
| Cookies | **Not needed as a banner** (nothing non-essential); a notice is good practice | Done | n/a | 0 |
| Marketing email | **Mandatory: opt-in proof** before any offer | Standard: file `06` | before the first offer | 0 |
| Retention and deletion | **Mandatory** | Schedule: file `03` | fix the gaps listed there | engineering time |
| Policy and terms | **Mandatory** | Live; update for age 18 and the gaps | each change | lawyer, optional |
| One hour with a data-protection lawyer | Recommended | Founder books; brief in file `07` | 1 hour + a few days | Unsure: about GBP 200 to 500 an hour in the UK. Get a quote |

## The items, one by one

### 1. ICO registration and the data protection fee (UK)
- **What it is.** In the UK, a company that handles personal data must pay a yearly fee to the regulator (the ICO). It is a tax-like fee, not a licence.
- **Applies to us?** Yes. Agilegency Ltd decides why and how personal data is used. Our code records ICO reference ZC137157 (`frontend/src/data/legal.ts`), so the first registration appears to be done. I could not check the ICO public register.
- **Mandatory?** Yes, unless an exemption applies. None looks likely for a company running an app.
- **Cost.** Read on the ICO fee page on 1 December 2026: tier 1 (turnover up to GBP 632,000, or 10 staff or fewer) GBP 52; tier 2 (up to GBP 36 million or up to 250 staff) GBP 78; tier 3 GBP 3,763. A direct debit takes GBP 5 off. We are almost certainly tier 1. Fees can change: check the page before paying.
- **Who and how long.** The founder, online, once a year. Put a calendar reminder 30 days before the renewal date.
- **If skipped.** A fixed penalty. A search result (not read in full) says GBP 400, 600 or 4,000 by tier. The ICO can also fine more for repeated failure. It is also embarrassing in a store review.

### 2. EU representative (GDPR Article 27) and the UK question
- **What it is.** If you sell to people in the EU but have no office in the EU, the EU GDPR says you must name a person or company in the EU who the EU authorities and EU users can contact on your behalf. They are a post box, not a lawyer for you.
- **Applies to us?** Yes, most likely. The policy speaks to EU users, the apps are in Spanish and other EU languages, and prices will be in euros. Our servers are in Ireland, but renting servers (AWS is our processor) does not make us established there. The EDPB guidelines on territorial scope (Guidelines 3/2018) cover this; I could only read the title page, not the text (the PDF would not convert). Confirm with the lawyer.
- **The other direction.** A UK representative (UK GDPR Art. 27) is for companies **outside** the UK that sell to the UK. We are a UK company, so we do **not** need one.
- **Mandatory?** Yes if the above holds. The only escape in Art. 27(2) is for occasional processing with no large-scale sensitive data and low risk. A consumer app is not occasional.
- **Cost.** I did not look up prices. From general knowledge, EU representative services charge a yearly fee, about a few hundred to a couple of thousand euros. Confirm with quotes. Do not trust this number.
- **Who and how long.** A paid service (several exist; the lawyer may suggest one). A contract and one line in the privacy policy. One to three weeks.
- **Lead authority.** Without a main office in the EU, there is no single "lead" authority. Any EU country's regulator can act. The lawyer should confirm. See file `07`.
- **If skipped.** EU regulators can fine for it. Realistically the risk for a small new app is low, but it is an easy box to tick and it is the first thing a regulator checks.

### 3. Data processing agreements (DPAs) with providers
- **What it is.** When another company handles personal data for us (hosting, speech, payments), the law requires a written contract with set terms (GDPR Art. 28). That contract is the "DPA". Big providers include it in their normal terms, often with no signature needed.
- **Applies to us?** Yes, for every provider that receives personal data. The full list with the link or the status for each is in file `05`. In short:

| Provider | Where the DPA is | Status |
|---|---|---|
| AWS (hosting, Bedrock, Polly, Transcribe, Cognito, SES) | Part of the AWS Service Terms (page read 1 Dec 2026, summary by the tool) | Applies automatically; **download and file a copy** |
| Anthropic Claude and Cohere via Bedrock | Not separate: they run inside AWS, model makers have no access to prompts (AWS Bedrock page read 1 Dec 2026) | Covered by the AWS DPA |
| OpenAI (speech to text, moderation) | openai.com/policies/data-processing-addendum, "I agree" or use of services (read 1 Dec 2026) | **TO DO: accept online**, ask whether the account has the DPA |
| Stripe | stripe.com/legal/dpa, part of the Stripe agreement (read 1 Dec 2026) | Applies when the Stripe account is opened |
| Google Gemini API (library clips, generic descriptions only) | Gemini API terms: paid services run under the processor DPA; unpaid services may use prompts to improve products (read 1 Dec 2026) | **TO DO: check the key is on a paid, billing-linked project** |
| Tavily (web search) | No DPA page found | **TO DO: email Tavily for a DPA or zero-retention terms, or drop it** |
| Apple, Google (sign-in, app stores, billing) | Their own developer terms | Largely independent controllers; **TO DO: confirm with the lawyer** |
| Stock libraries (Pexels, Pixabay, Unsplash, Openverse, NASA, Wikimedia) | None needed if only search words are sent, no personal data | Confirm the search words never contain names |

- **Mandatory?** Yes. **Cost:** 0 for most. **Time:** a day or two. **If skipped:** you are in breach of Art. 28, and the "we have safeguards" sentence in our policy would be untrue.

### 4. International transfers (UK or EU data going to the US)
- **What it is.** Sending personal data outside the UK or EU needs a legal route. There are three common ones:
  1. **The UK-US data bridge and the EU-US Data Privacy Framework (DPF).** If the US company is on the official DPF list (and, for UK data, signed up to the "UK Extension"), you can send data with no extra paperwork. Source: GOV.UK factsheet for UK organisations (read 1 Dec 2026).
  2. **Standard contractual clauses (SCCs).** Pre-approved contract terms, usually built into the provider's DPA. The UK adds a short "addendum" or uses the UK IDTA.
  3. **A transfer risk assessment**, needed only if you use route 2 and not route 1 (GOV.UK page says "may also need").
- **Who is certified?** The official list at dataprivacyframework.gov is a script-driven page that my tools could not read. A search result that quoted the official record reports **Amazon Web Services, Inc. active in the EU-US DPF and the UK Extension** (UK Extension from 10 August 2023, next renewal 1 February 2027). I did not read the page myself. **Stripe, Google, Apple, OpenAI, Anthropic, Tavily, Cohere: not checked. TO DO: search each by name on dataprivacyframework.gov/list and write down the status and date.** If one is not on the list, its DPA's SCCs (Stripe and OpenAI both state SCCs and the UK addendum) carry the transfer.
- **Mandatory?** Yes: every transfer needs one route. **Cost:** 0. **Time:** one hour to check the list. **If skipped:** the transfer is unlawful, and the policy sentence about safeguards is untrue.

### 5. Record of processing activities (Art. 30)
- **What it is.** A written table of what personal data you handle, why, who gets it, how long you keep it. It is the map for everything else.
- **Do we need it?** Companies under 250 staff are exempt **unless** the processing is not occasional, or risky, or uses sensitive data. Source: ICO "Who needs to document their processing activities" (search result, not read in full). Ours is regular (accounts, videos, billing every day), so **yes**. It is also the easiest way to answer a regulator.
- **Done:** file `01`. **Cost:** 0. **Review:** every year and at each new feature. **If skipped:** a regulator can fine for it; practical risk is lower than for other items, but a lawyer will ask for it first.

### 6. DPIA (Art. 35) and the legitimate-interest assessment
- **DPIA, what it is.** A written risk check you do **before** starting processing that is likely to be high risk. It says what you do, why, what could go wrong for people, and how you reduce it.
- **Applies to us?** Yes for two things. (a) The planned "use rating": an AI rates each request 1 to 5 and keeps a summary per account to decide offers. That is profiling. The ICO list says a DPIA is needed for large-scale profiling and for innovative technology such as AI when combined with another factor (ICO page read 1 Dec 2026). (b) Sending photos, videos and voice to AI models. Prudent to cover it. **Important fact: the use rating is not built.** The live privacy policy says we do not build a marketing profile. The DPIA is therefore written to be signed **before** it is built.
- **Legitimate-interest assessment (LIA).** A three-step note (purpose, necessity, balancing) you need when you rely on "legitimate interests" as the legal basis. An earlier draft is `docs/LIA_USAGE_SCORING_2026-11-27.md`; file `02` contains the updated one.
- **Mandatory?** DPIA: yes for the rating. LIA: yes for each legitimate-interest use. **Cost:** 0. **If skipped:** fines up to a high maximum exist, but more important, you cannot show the owner's "risk assessment on file".

### 7. Data subject rights (access, deletion, export, objection) and the one-month deadline
- **What it is.** People can ask what you hold about them (access), ask for a copy they can move (export), ask you to fix, delete or stop using their data (objection). You must answer **within one month**, free. It can be extended by two months for complex requests, with notice (ICO guidance; the exact ICO page returned an error, so confirm).
- **What we have.** Account deletion exists and is tested (`docs/ACCOUNT_DELETION.md`). Access and export: **no self-service export exists today.** The policy says to ask by email. File `04` has a manual procedure and says what a real export would take. Objection to rating: the rating does not exist yet.
- **Mandatory?** Yes. **Cost:** staff time. **If skipped:** the most common source of complaints to regulators.

### 8. Breach notification (72 hours)
- **What it is.** If personal data is lost, stolen or exposed, you must tell the ICO within 72 hours of becoming aware (unless unlikely to risk people). If the risk is high, tell the people too. Record every breach. Source: ICO breach guide (read 1 Dec 2026).
- **Mandatory?** Yes. **Done:** runbook and templates in file `04`. **If skipped:** fine for late reporting and a worse outcome from the breach.

### 9. Do we need a Data Protection Officer (DPO)?
- **Not needed.** A DPO is required for public bodies, for large-scale regular monitoring of people, or large-scale sensitive data. We are small, do not monitor people at large scale, and do not process sensitive categories on purpose (photos of people are not "special category" by themselves; the policy says we do not identify anyone from a picture). Revisit if the user base grows to hundreds of thousands or if we add face or voice identification. Name a contact for data questions anyway (`hello@videomk.com`, later `privacy@videomk.com`). Mark: **Not needed**.

### 10. Children and age
- **Decision:** minimum age **18** (no 16 or 17 year old customers). Being implemented: terms, privacy, sign-up age confirmation, store age ratings.
- **Why it helps:** a service for adults only is simpler. The ICO's children's code applies to services likely to be used by under-18s; an ICO opinion says that for a service that is not for children and is age-restricted, the focus is on preventing access (search result, not read in full). So we must make the 18 limit real, not just a sentence. A tick box saying "I am 18 or over" is the norm; a lawyer should confirm it is enough. Family photos of children uploaded by adults are covered in the policy and the DPIA.
- **Mandatory:** the limit must match everywhere. **If skipped:** the 16 versus 18 mismatch is a store-review and regulator risk.

### 11. Cookies and local storage
- **Result of the audit (R350):** the marketing site sets no cookie and no storage. The web app stores sign-in, language, theme, Create choices: all strictly necessary or chosen by the user, so no opt-in banner is required. A short notice is mounted and honest. The sign-in page (Amazon Cognito) sets its own cookies. **Not needed: consent banner. Recommended: keep the notice.** If analytics or ads are ever added, a consent banner with equal Accept and Reject becomes mandatory.

### 12. Marketing emails (PECR and GDPR)
- **Rule:** in the UK (PECR) and EU you may email marketing only to people who agreed, or to existing customers about similar products with a simple opt-out at every email (soft opt-in). The ICO page says the guidance is under review after the Data (Use and Access) Act 2025 (read 1 Dec 2026).
- **Decision:** opt-in only, off by default, with proof. **Proof means** a record of who, when, which wording version, which screen, which email, and a double opt-in click. Standard in file `06`. Nothing is sent today: no marketing email feature exists. **Mandatory before the first offer.**

### 13. Retention and deletion
- **Rule:** keep data no longer than needed, and say how long. File `03` lists every store with the real number from the code and every place where the privacy policy and reality differ. The biggest: AWS keeps workflow records (which contain request text) for 90 days and we cannot delete them earlier; the payment tables are not yet covered by account deletion; feedback is kept without an end date.

### 14. Security measures
- **Rule:** appropriate technical and organisational measures (Art. 32). Evidence: HTTPS, encryption at rest, private buckets, per-account checks, short-lived links, least-privilege roles, admin audit log kept 400 days, point-in-time backups 35 days on production tables. Missing: written staff and access rules, a yearly restore test, MFA proof for the AWS account. **Mandatory; mostly done; write down the rest in file `04` section F.**

### 15. Privacy policy and terms
- **Mandatory.** Live since 1 December 2026. Must be updated for: age 18, photo place default off, marketing opt-in, EU representative name, the rating (only when it is built), retention gaps (file `03`). The `r351-consent-age` branch changes the text; check the result against files `01` and `03`.

## Where the owner's list differs from my reading
- "Agreements with AWS and OpenAI": AWS is automatic; OpenAI is an online acceptance. Anthropic is not a separate party because it is used through AWS.
- "Deletion": the process exists. What is missing is export and clean-up of AWS-held 90-day records.

## Sources and what I could not read
Read on 1 December 2026 (the fetch tool returned a summary, not always the full page): ICO data protection fee guide; ICO personal data breaches guide; ICO DPIA "when do we need" page; ICO email marketing (PECR) page; ICO automated decision-making page; GOV.UK UK-US data bridge factsheet; AWS GDPR Center; AWS Bedrock data protection page; Stripe DPA; OpenAI DPA; Google Cloud DPA (first 100,000 characters); Gemini API additional terms.
Search results only (not opened): ICO documentation and Art. 30 exemption wording; ICO children's code scope; AWS DPF certification record; late-payment penalty amounts.
Could not read: the Data Privacy Framework list (script-driven page); EDPB Guidelines 3/2018 text; EUR-Lex GDPR text (I rely on my knowledge of Art. 27, 28, 30, 35); Tavily DPA (page not found); Apple and Cohere terms; ICO right-of-access timing page (error 404).
