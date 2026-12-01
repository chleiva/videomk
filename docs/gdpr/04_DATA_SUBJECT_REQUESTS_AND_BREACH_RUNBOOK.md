# Runbooks: data subject requests and personal data breaches

Date: 1 December 2026. Owner: founder, Agilegency Ltd. Review date: 1 March 2027 and after every real request or incident. Status: **draft for legal review** (not legal advice).
Tools named here exist in the repo at `origin/main` (`1783b2bb`) unless marked **DOES NOT EXIST**. Staff commands need AWS admin credentials for the stage (`AWS_PROFILE=qa`, production runs in the same account: `backend/stages.json`). Never paste an email address or token into a chat, ticket or log.

## Ground rules for every request
| Rule | Detail |
|---|---|
| Deadline | **One month** from receiving the request, free of charge. May be extended by up to two further months for complex or numerous requests, if we tell the person within the first month and say why (UK GDPR and GDPR Art. 12(3); ICO right-of-access timing page returned an error when I tried to read it, so confirm on ico.org.uk) |
| Log | Record every request in a simple sheet: date received, who, what, identity checked, date answered, outcome. Keep the log 3 years (proposed) |
| Identity | Reply only to the email on the account (or, if hidden via Apple, ask the app to show the account email). If unsure, ask them to send the request from inside the signed-in app. Never reveal whether an address has an account to someone who writes from another address |
| Who | Founder (or the named deputy). Reply from `hello@videomk.com` |
| Third parties | Do not include other people's data (for example another user's name) in an export |
| Complaint | In every refusal or partial answer, say the person may complain to the ICO (UK) or their local authority and may go to court |

---

## A. Access and export (Art. 15 and 20)
**Status (R353): a self-service export exists** (web Settings, "Download my data", `GET /users/{user_id}/account`: JSON of profile, videos, media records, wallet and ledger, consents; five a day; only the signed-in person's own data) **and a staff script** `backend/scripts/export_my_data.py` (zip with the same JSON plus the pay-stack rows and, with `--files`, the files). For an emailed request after verifying identity run the script (`--self-test` needs no AWS). The manual procedure below remains as the fallback. Estimated effort per request by hand: 1 to 3 hours.

### A1. Steps
1. Check identity (ground rules). Log the date.
2. Find the account id (`sub`): `AWS_PROFILE=qa python backend/scripts/account_admin.py show <email>` prints the job and the account; or Cognito console, user pool, search by email.
3. Collect from each store (the same list the deletion worker covers, `backend/lambdas/common/deletion.py` and `docs/ACCOUNT_DELETION.md` section 5):

| Data | Where | How |
|---|---|---|
| Email, sign-in method | Cognito user pool | Console or `aws cognito-idp admin-get-user` |
| Videos list and settings | Videos table, index `GSI_UserVideos` | Query by `user_id` |
| Finished videos, narration, plans (request text is inside the plan or `request_json`) | S3 `videos/<sub>/`, `generation/v2/<video>/` | Copy the files |
| My media | Media table partition `user_id=<sub>`; S3 media bucket `o/<sub>/`, `t/<sub>/` | Query and copy |
| Credits | Wallet table partition `<sub>` (buckets, ledger rows `L#`) | Query |
| Usage records, AI consent record, dictation metadata | Usage table prefixes in `USAGE_PREFIXES` | Query |
| Safety stops and hold state | SafetyTable by `user_id`; Flags table `safety:<sub>`; `AWS_PROFILE=qa python backend/scripts/safety_admin.py show <email>` | Run the command |
| Feedback | Feedback table, index `GSI_User` | Query |
| Support emails | Founder's mailbox | Search by address |
| Ratings (when built) | The rating table | Query |
| NOT findable by account | Free-credit record (salted hashes, no account id) | Say so: we cannot link it to the person without their identifiers; if they give their email we can compute the hash and confirm whether a record exists (admin script needed) |

4. Remove anything about other people (support notes naming staff are fine to include; check).
5. Put the data in a ZIP: JSON for tables, original files for photos, videos and narration. Send by a time-limited link (a presigned S3 link of 24 hours from an admin bucket) or an encrypted attachment; give the password by a different channel.
6. Reply with: what we hold, why, who receives it (policy section 4), how long we keep it, their other rights, the right to complain. Log the date.
7. Portability (Art. 20) is satisfied by the JSON and original files (structured, commonly used, machine-readable).

### A2. What a real export would take
**BUILT in R353 (apps for iOS and Android still lack the button):** `backend/scripts/export_my_data.py` and the web button. Original estimate follows. Build: a read-only script that reuses the enumeration in `common/deletion.py` (every store the deletion worker cleans is, by the guard test, listed there), writes `export.zip` (JSON per table, files per S3 prefix, a README), and a presigned download. Estimate 1 to 2 days of engineering plus tests with fake AWS (the deletion tests give the pattern). A self-service version (a button, a queue, an email with a link, rate-limited and re-authenticated like deletion) is 3 to 5 days. Recommendation: build the script first; add the button only if requests become frequent.

---

## B. Deletion (Art. 17)
**Self-service exists** in the apps and on the website: Settings, Delete account, type `DELETE`, recent sign-in within 10 minutes (`docs/ACCOUNT_DELETION.md`). Staff route for email requests.

### B1. Steps
1. Check identity. If the request comes by email from the account address, treat it as written confirmation.
2. Start the deletion: `AWS_PROFILE=qa python backend/scripts/account_admin.py delete <email>` (add the production confirmation when asked).
3. Watch: `... account_admin.py show <email>` until the job is `done`. If it shows `stuck`: `... account_admin.py retry <email>`; to finish by hand with your credentials: `... account_admin.py complete <email> [--now]`.
4. Tell the person: data is removed within minutes; the sign-in disappears about 65 to 75 minutes after the request; what remains and for how long (policy section 12 and `03_RETENTION_SCHEDULE.md`): Step Functions history up to 90 days, backups up to 35 days, safety records re-keyed for the rest of 90 days, free-credit record 2 years, purchase records as tax law requires, feedback (to be limited), provider records (Apple, Google, Stripe).
5. Apple users: if the answer said `revoke_available`, remind them to finish the Apple step or remove videomk under Apple ID settings.
6. Paid store subscriptions are **not** cancelled by deletion: tell them to cancel in the store.
7. Partial deletion (some videos or photos): they can delete items in the apps; or staff delete by id. Log it.
8. Log the date. Done.

### B2. Refusals and limits
Refuse or limit only where the law allows (legal claims, legal obligation). Say which and why.

---

## C. Objection to profiling and to legitimate-interest processing (Art. 21)
**Rating is not built.** When built (`02` section 8): an account flag stops rating and deletes ratings and summary. Until then there is nothing to switch off: tell the person we do not rate requests today.
For other legitimate-interest uses (safety, free-credit record, feedback): consider the objection; if there are compelling grounds (for example abuse prevention), explain; a person reviews. **Objection to direct marketing is absolute: stop at once** (section F of `06`).
Steps: log; check which processing; stop or explain within one month; confirm in writing.

## D. Withdrawal of consent
| Consent | How the user withdraws | Staff action |
|---|---|---|
| AI processing permission | Settings, AI data use, Withdraw (`DELETE /users/{id}/ai-consent`); the record is removed | If asked by email: remove the item `aiconsent:<sub>` in the usage table, or ask the person to use Settings. With the server knob on, requests are then refused with 403 |
| Photo time and place (after r351) | Settings switch off | If by email: the person must use Settings; staff cannot change a client-side setting; delete the stored place names of their videos on request |
| Marketing email | Unsubscribe link in each email or Settings | See `06`; process within 48 hours, aim for immediate |
| Video sound | Do not choose it for a video | n/a |
Withdrawal does not undo earlier lawful processing and does not delete data: say so, and offer deletion (B).

## E. Rectification (Art. 16)
Email can be changed by the user in sign-in settings, or by staff in Cognito (admin console) after identity check. Other data (video text) is edited by the user. Feedback or support text: ask which line to change; edit or delete. Log it.

## F. Security measures on file (Art. 32)
Done: HTTPS only; encryption at rest; private storage; per-account authorization; short-lived links; least-privilege roles; admin console behind a passkey with an audit log kept 400 days; backups (35 days, production); alarms on failures and the dead-letter queue. To write down and do: (1) a one-page staff and access rule (who has AWS admin; MFA on root and admin users; no shared logins); (2) a yearly check that a backup can be restored; (3) attach an alarm action to the deletion alarms (`ACCOUNT_DELETION.md` section 8 says none is attached); (4) a list of devices that hold production credentials.

---

## G. Personal data breach runbook (Art. 33 and 34)

**Definition.** A breach is loss, theft, unauthorised access, alteration or disclosure of personal data (for example a public bucket, a leaked key, a wrong email, a stolen laptop with credentials). ICO breach guide, read 1 Dec 2026: report a notifiable breach to the ICO "without undue delay, but not later than 72 hours after becoming aware of it"; tell individuals "as soon as possible" if the risk is high; record every breach whether or not it is reported.

### G1. Detect
Sources: AWS GuardDuty or billing anomalies (if on), CloudTrail, the guard stack alarms (alert topic email), user reports to hello@videomk.com, provider notices (AWS, Stripe, OpenAI, Tavily), the pay alarms (bad signatures, DLQ). Anyone who suspects a breach emails the founder with the subject "BREACH" at once. **The 72-hour clock starts when we become aware**, so write the time down.

### G2. Contain (first hours)
| Cause | Action |
|---|---|
| Leaked key or token | Rotate it now: Secrets Manager or SSM, API keys of OpenAI, Tavily, Gemini, Stripe; Apple key; Cognito app client secrets. Revoke sessions: `AdminUserGlobalSignOut` for affected users |
| Public bucket or link | Block public access; invalidate CloudFront; delete share copies |
| Compromised admin or AWS user | Disable the user, rotate credentials, review CloudTrail |
| Wrong email sent | Contact the unintended recipient, ask for deletion |
| Provider incident | Follow the provider's guidance; ask what data was affected |
Preserve evidence: do not delete logs (CloudWatch 14 to 30 days: export now). Note every action and time.

### G3. Assess (within 24 hours)
Fill the log: what happened, when, when found, which data, which people, how many, country of residence (UK, EU), cause, controls that failed.
Risk to people: **Unlikely** (for example an encrypted device, one row exposed to a trusted party): record only; **Risk** (any exposure of emails, prompts, photos, videos, or credits data): report to the ICO; **High risk** (photos or videos of people, voice, private prompts, anything that could cause fraud, distress or harm): also tell the individuals.
Our high-risk examples: user photos or videos exposed publicly; prompts exposed; Cognito user list with emails exposed; payment links or Stripe customer data. Low-risk examples: a counter table, anonymised metrics.

### G4. Notify the ICO (within 72 hours)
Use the ICO online breach reporting form (`ico.org.uk`, "Report a breach"); the helpline number is on that page (confirm there; I did not read it). Required content (ICO guide read 1 Dec 2026): nature of the breach, with approximate numbers of people and records; contact point; likely consequences; measures taken or planned. If we are late, explain why. If not everything is known, report what we know and follow up.
**EU users.** We have no EU establishment, so the one-stop-shop does not apply and we may owe notice to each EU authority where affected people live, through the EU representative once appointed. **Lawyer to confirm.**
Also tell: the AWS account contact (if AWS-side), the payments provider (if payment data), and insurers if any.

### G5. Notify individuals (if high risk, "without undue delay")
Plain words, no jargon: what happened, what data, what it could mean for them, what we did, what they should do, a contact, the right to complain. Send by email from `hello@videomk.com`; use the in-app banner if email is not possible.

### G6. Record and learn
Add to the breach log (kept 5 years proposed): facts, effects, actions, decision to report or not and why, lessons. Fix root cause, update this runbook and `02`.

### G7. Template: first message to the ICO (short form)
> Subject: Personal data breach report, Agilegency Ltd (ICO reference ZC137157)
> We became aware at [time, date UTC]. What happened: [two sentences]. Data involved: [types]. People affected: approximately [number] in [countries]. Likely consequences: [text]. What we have done: [containment]. What we will do next: [steps]. Contact: [name, email, phone]. We will send an update by [date].

### G8. Template: message to affected people
> Subject: Important: a security problem that may affect your VideoMK data
> Hello,
> On [date] we found that [what happened, in plain words]. This may have exposed [data types, e.g. the email address on your account and the videos you made between X and Y]. We have [what we did]. What this could mean for you: [for example you could receive unwanted emails]. What you can do: [change your password, be careful with unexpected messages, delete the affected videos]. If you have questions, write to hello@videomk.com and a person will answer. You may complain to the Information Commissioner's Office (ico.org.uk) or your local data protection authority.
> We are sorry. Agilegency Ltd (VideoMK)

### G9. Contact sheet (fill in)
| Who | Name | Phone | Email |
|---|---|---|---|
| Founder / decision maker | | | |
| Deputy | | | |
| Lawyer | | | |
| EU representative | TO DO | | |
| AWS support | Console case | | |
| ICO | Online form | See ico.org.uk | |

## H. Test the runbook
Once a year (and before payments go live): a one-hour table-top with a made-up breach; time the steps; fix gaps. Do it with a test account for A (export by hand) and B (deletion on `qa`).
