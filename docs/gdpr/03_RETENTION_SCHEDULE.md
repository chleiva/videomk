# Retention schedule

Date: 1 December 2026. Owner: founder, Agilegency Ltd. Review date: 1 March 2027, then every 12 months. Status: **draft for legal review** (not legal advice).
Numbers are from the CDK stacks and code on `origin/main` (`1783b2bb`), not from the deployed accounts (I made no AWS call). Published policy = `frontend/src/data/legal/privacy.ts`, 1 Dec 2026. Decisions in progress on `r351-consent-age` (age 18, photo place default off, marketing opt-in) are assumed.
Rule (UK GDPR Art. 5(1)(e), EU same): keep personal data no longer than needed, and say how long.

## 1. The schedule

"Policy?" says whether the live policy states the same period. **MISMATCH** rows are explained in section 2.

| # | What | Where | How long (code) | Why we keep it | How it is deleted | Policy? |
|---|---|---|---|---|---|---|
| 1 | Account (email, id, hashed password) | Cognito | While account exists | Contract | Account deletion step 12, 65 to 75 minutes after request | Yes |
| 2 | Videos, narration, plan, request text | S3 `videos/`, `generation/v2/`, DynamoDB videos table | Until user deletes video or account | Contract | User delete; deletion steps 3 and 4 | Yes |
| 3 | Working files (clips, audio mixes, segments) | S3, tag `retention=working` | 7 days | Rebuild on edit | S3 lifecycle `expire-working-files` | Yes |
| 4 | Unused uploads | S3 `uploads/` | 2 days | Safety net | Lifecycle `expire-orphan-uploads` | Yes |
| 5 | My media photos and videos, previews, fingerprints, descriptions, collections | S3 media bucket, S3 Vectors, DynamoDB media table | Until user deletes item or account | Contract | User delete; deletion step 3 | Yes |
| 6 | Working clip cut from a library or phone video | vidup bucket `clips/` | 14 days (`KEPT_DAYS`) | Reuse in the same video | Lifecycle | Yes |
| 7 | Phone video originals in analysis | vidup bucket `in/` | 1 day (`ORIGINAL_DAYS`), worker also deletes | Analysis | Lifecycle and worker | Not stated (policy says copy 7 days for long-video stack; this is a different, shorter rule) |
| 8 | Long video transient copy | media library | About 7 days after last use | Reuse | Sweeper | Yes |
| 9 | Long-video stack: original and work files; results | lv bucket `orig/`, `work/`, `res/` | 7 days; 7 days; 30 days | Analysis; user download | Lifecycle | Yes |
| 10 | Long-video text digest and moment pictures | digest bucket `dg/`, table TTL | 30 days | Avoid repeat work | Lifecycle + TTL | Yes |
| 11 | Dictation metadata (length, model, language, cost) | Usage table | 40 days | Billing and limits | TTL | Yes |
| 12 | Daily quota counters | Usage table | 3 days after the day | Limits | TTL | Not stated (fine, counters) |
| 13 | AI consent record | Usage table `aiconsent:` | Until withdrawal or deletion | Proof (Art. 7(1)) | Withdrawal route; deletion step 6 | Yes |
| 14 | Credit wallet rows | Wallet table | While account exists | Contract | Deletion step 5 | Yes |
| 15 | Credit ledger rows and day counters | Wallet table partition | 25 months (`ledger_retention_months`) or until deletion | Receipts and disputes | TTL; deleted with the partition | Not stated |
| 16 | Safety stop records | SafetyTable | 90 days | Escalation, appeal | TTL; on deletion re-keyed to a scrambled reference, original expiry kept | Yes |
| 17 | Safety hold and cleared-at | Flags table (`safety:<sub>`) | Until cleared or account deleted | Enforcement | Deletion step 7 | Yes (gap: hold lost at deletion) |
| 18 | Free-credit record (salted hashes) | Free-claims table | 2 years (`claim_retention_days` 730); not backed up | Stop repeat claims | TTL | Yes |
| 19 | IP and network-block counters | Usage table | Up to 8 days | Abuse limits | TTL | Yes |
| 20 | Feedback | Feedback table | **24 months** (`ttl` = written + 730 days, R353: `common/feedback.RETENTION_DAYS`); after account deletion kept until the same date with account id replaced. Rows written before R353 have no `ttl` until `scripts/feedback_ttl_backfill.py` is run | Product learning | DynamoDB TTL | Yes after the policy change (R353) |
| 21 | Feedback daily email | SES to founder | Founder's mailbox | Read once | Manual | Not stated |
| 22 | Workflow records | AWS Step Functions history | 90 days after run; **cannot be deleted earlier** | AWS rule | AWS | Yes, but see 2.1 |
| 23 | Logs (most functions) | CloudWatch | 14 days (`TWO_WEEKS`) | Faults | Automatic | Yes |
| 24 | Logs: video upload, long-video, payments, mail forwarder, tracer, Step Functions logs of lv | CloudWatch | 30 days (`ONE_MONTH`) | Faults | Automatic | Partly: payments and mail forwarder not named |
| 25 | Logs: admin tool | CloudWatch | 3 months | Security | Automatic | Yes |
| 26 | Admin audit trail | S3 Object Lock (compliance) | 400 days locked, deleted at 430 | Security evidence | Lifecycle | Yes (430) |
| 27 | CloudTrail (staff and role actions, may contain account ids or email in admin calls) | S3 trail bucket (only if the guard stack has `trail`) | 400 days; old versions 30 days | Security | Lifecycle | Not stated |
| 28 | Database backups (point-in-time) | DynamoDB production tables: videos, wallet, flags, safety, media, intake, admin, payments | 35 days | Disaster recovery | Automatic | Yes |
| 29 | Deletion job record | Deletion table | 30 days after finish; no backup | Proof and retry | TTL | Yes |
| 30 | Deletion queue messages | SQS | 4 days; dead-letter 14 days | Delivery | Automatic | Not stated |
| 31 | Inbound support mail, raw | S3 mail bucket (old account) | 7 days | Forwarding | Lifecycle | **Not stated** |
| 32 | Support threads in founder's mailbox | agilegency.com mailbox | No rule | Answer people | Manual | MISMATCH: "as long as needed" with no limit |
| 33 | Public share link copy | Share bucket | Until user stops sharing, deletes video or account | Feature | Deletion step 4 | Yes |
| 34 | Library demand log (generic phrases) | Catalog table | Up to 12 months | Choose library content | TTL | Yes |
| 35 | Admin rollups, failure and costly-video rows (no prompt) | Admin tables | 90 days (rows); daily rollups | Run the business | TTL | Not stated |
| 36 | Prompt tap (test accounts only, off by default) | S3 working files or one log line | 7 days; log 14 days | AI audit | Lifecycle | n/a (never customers) |
| 37 | Pay table: subscriptions, orders, customer links, strikes | Pay stack DynamoDB, **not deployed on stages yet** | Events 90 days; person rows until account deletion; after deletion only the minimal `TAX#` record, **7 years** from the payment (R353, TTL) | Billing, tax | `step_payments` of the deletion worker (needs `-c payTable=<name>` on the main stack) | Yes after the policy change (R353) |
| 38 | Stripe, Apple, Google records | Their systems | Their policies | Tax, disputes | Them | Yes |
| 39 | Marketing consent proof (planned) | New table | Proposed: while subscribed + 6 years | Proof | Planned sweeper | To add |
| 40 | Website server logs | CloudFront or S3 (old account) | Not found in CDK | n/a | n/a | Confirm none |

## 2. Where reality and the policy differ, and the fix

### 2.1 Step Functions history, 90 days (row 22)
**Fix (1) DONE in R353** (`common/exec_input.py`): new executions carry ids and switches only; the request text, brief and photo capture time and place live in the video record and the Plan step reads them back. Executions started before the deploy still hold them for their 90 days. Original finding follows.
Reality: each execution's input holds the request text, options and, for photos, the capture time and rounded place. AWS keeps it 90 days and offers no delete call (AWS quotas page, read earlier in `docs/LEGAL_DRAFT_NOTES.md`). The policy states this honestly, but it conflicts with erasure on request and with "Delete everything".
Fix, in order of strength: (1) stop putting the prompt and coordinates in the execution input; pass only the video id and read the request from our own table (engineering; lets deletion work); (2) until then keep the disclosure and tell the user in the delete page, as now; (3) ask AWS Support whether a shorter history is possible (the earlier note says 30 days on request: unconfirmed). Lawyer: is disclosure enough under Art. 17 when deletion is technically impossible for 90 days ("beyond use")?

### 2.2 Feedback has no end date (row 20)
**DONE in R353 (value chosen: 24 months, TTL attribute `ttl`, 730 days from the day written).** On account deletion the text stays until that same date with the one-way code (the existing step is unchanged: it never touches `ttl`); the person can still ask for earlier deletion of a message. Old rows: run the dry-run backfill script. Original finding follows. Reality: kept forever; after account deletion the text stays with a one-way code. Free text can contain personal data, so the code does not make it anonymous.
Fix: add a TTL (proposed 24 months) or a yearly sweep; say "up to 24 months" in the policy; on account deletion either delete the text or keep it only for that 24-month window.

### 2.3 Support mail (rows 31 and 32)
**TODO (owner decision pending, R353 does not decide it): the rule for support threads in the founder's mailbox (limit, clean-up, provider).** The public policy keeps its "as long as needed to help you" line for support messages and states only the facts that are engineering-enforced: inbound mail 7 days raw.
Reality: raw mail 7 days in S3 (not in policy); copies live in a personal mailbox with no limit; the mailbox provider is not recorded.
Fix: add "inbound email: 7 days raw; our copy of a support conversation 24 months after the last message" to the policy; set a mailbox rule or a yearly clean-up; write the mailbox provider into `05`.

### 2.4 Payments logs and CloudTrail (rows 24 and 27)
Reality: payments, mail forwarder and tracer logs are 30 days; CloudTrail 400 days (staff and role actions; calls such as `AdminDeleteUser` carry an email or username in the request).
Fix: policy sentence "30 days for video uploads, long-video analysis, payments and email forwarding; 400 days for staff-action security logs".

### 2.5 Purchase records (row 37; policy section 10)
Reality: policy says purchase and invoice records are kept after account deletion as tax law requires. Code: the wallet rows are deleted at account deletion; the pay table is not in the deletion list and has no TTL except events; `docs/ACCOUNT_DELETION.md` says "decide when real purchases arrive". Nothing is on sale yet, so no data exists today.
Fix before the first sale: decide the tax record set (UK company accounting records are normally kept for 6 years: lawyer or accountant to confirm; Stripe also keeps its own). Keep a minimal accounting record (invoice number, date, amount, tax, country, Stripe customer id) separate from the user account, delete the rest, add the pay table to `common/deletion.py` coverage and the CDK guard test. Update policy section 10 and the delete page.

### 2.6 Safety hold lost on deletion (row 17)
Reality: a person on hold who deletes the account leaves the hold behind (owner decision recorded in `ACCOUNT_DELETION.md` section 9). Not a retention difference but an evasion route.
Fix: lawyer to say if a keyed-hash tombstone for held accounts is acceptable; otherwise leave as is.

### 2.7 Photo place and age (rows 2, 22)
After r351: place off by default. Rounded coordinates already stored for earlier users stay in request copies and 90-day history. Fix: engineering to stop storing coordinates in the request copy once the name is made; keep only place name and time.

### 2.8 Free-credit record 2 years (row 18)
Disclosed. Lawyer to judge proportionality. Safe fallback: 12 months (change `claim_retention_days`).

### 2.9 Ratings (planned)
Not stored now. When built: 12 months per rating; summary while the account exists; deleted on objection and deletion (design in `02`).

### 2.10 TTL delay
DynamoDB TTL removes items after expiry, not at the exact second; AWS documents typical deletion within a few days (from general knowledge, not read here). The policy periods are "up to" numbers; add "plus a short technical delay" or accept.

## 3. Sweeps and checks to run
| Check | How | Cadence |
|---|---|---|
| Table TTL settings match this schedule | `cdk synth` and read stacks; or `aws dynamodb describe-time-to-live` per table (needs AWS access, not run here) | Each quarter |
| S3 lifecycle rules present | `cdk diff` shows no drift | Each deploy |
| Backups 35 days | `describe-continuous-backups` | Each quarter |
| New table or bucket has an owner row here | Existing guard test `test_account_deletion_cdk.py` fails the build if a store is neither cleaned nor exempt; extend it with a retention comment | Each build |
| Feedback and mail clean-up | Calendar item | Yearly |

## 4. Proposed policy changes (for the `r351-consent-age` text owner)
1. Add rows: inbound email 7 days; support conversation 24 months; feedback up to 24 months; payments and mail logs 30 days; CloudTrail 400 days.
2. Replace "as long as needed" lines with numbers.
3. After r351: say photo time and place are not collected unless allowed.
4. Add the EU representative and the rating section only when each is real.
