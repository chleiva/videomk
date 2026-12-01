# R353 code notes: GDPR engineering fixes (1 Dec 2026)

Branch `r353-gdpr`. Backend and web only. **Engineering note, not legal advice.** Nothing deployed, nothing applied to AWS. Spend: USD 0 (no AWS or model call; moto and fixtures only).

## 1. No request text or coordinates in the Step Functions input
* `backend/lambdas/common/exec_input.py`: `PERSONAL = prompt, brief, media_meta`. `strip()` removes them from every input we start a **video generate** workflow with (launcher, "Try again", resume of a planning failure, plan retry after backoff, first-video replan). `hydrate()` puts them back in the **Plan step** (`plan_handler.handler`), the only step that reads them, from the video record (`prompt`, `request_json`/`request_z`). An input that still carries them (an execution started before the deploy) wins, so nothing in flight breaks.
* The state machine itself is unchanged: its JSONPaths and Choice states never name those keys (a test scans `engine_v2.py`, `backend_stack.py`, `deck.py`). **No CDK or IAM change was needed**: the plan function already has read/write on the Videos table.
* A request over 150 KB used to be read back from the workflow history; it is now stored compressed on the record (`request_z`, up to 300 KB). `load_request` reads either; the history fallback stays for old videos only.
* Edit workflows (`editor_apply`) never carried text or coordinates. The long-video stack (`lv_api`) was not changed (its input holds ids and options, no request text: not re-audited here).
* Tests: `tests/test_gdpr_r353.py` (strip, hydrate, compression, AST audit that every `start_execution` of a generate workflow goes through `strip`, AST check that the Plan step hydrates before reading the prompt), and the updated `test_video_retry.py`, `test_video_recovery.py`, `test_hardening.py`, `test_first_video.py`, `test_r255_...py`.
* Executions started before the deploy keep the text 90 days (AWS offers no delete). The privacy and delete pages now say so.

## 2. Feedback retention: 24 months
`common/feedback.RETENTION_DAYS = 730`; `ttl` set on every new item; the table gets `time_to_live_attribute="ttl"` (`feedback_loop.py`). Account deletion is unchanged: the text stays under the one-way code until its own `ttl`. Old rows: `backend/scripts/feedback_ttl_backfill.py` (dry run by default; writes only `ttl`). Policy text says "up to 24 months".

## 3. Account deletion over payments data
* Wallet, ledger rows, `META`, `REF#` and entitlements were already deleted (wallet step; flags step). New step **`payments`** (`common/deletion.step_payments`, in `STEPS` and `DATA_STEPS`, so it also runs in the final recheck and in `inventory` as `pay_rows`):
  1. one filtered Scan of the pay table for `user_id = <user>` or `RL#<user>#...` (no index finds checkout, refund, strike and counter rows; the table is small: orders, subscriptions, links; event ids expire in 90 days), plus direct keys `LINK#USER#`, `LINK#CUS#<customer>`, `LINK#APPLE#USER#`, `USR#`;
  2. every order (`ORD#`) and subscription (`SUB#`) of a real purchase first leaves a **tax record** under `TAX#<hashed account reference>` (the same keyed hash as the safety records; sort key = the original key);
  3. then all person rows are deleted. Idempotent.
* **Tax record design (minimal, pseudonymised):** kept: kind, channel, provider order or subscription id, our sku, currency, amount (order amount, subscription's last payment), refunded amount, payment date, country (from the checkout proof). **Not kept:** account id, provider customer id, e-mail, consent proof and locale, credits, plan state, links. The provider id lets a bookkeeper match the provider's own invoice, which Stripe and the stores keep. Provider test purchases (env `test` or `sandbox`) leave nothing.
* **Retention: 7 years from the payment** (`TAX_KEEP_DAYS = 7 * 365`, DynamoDB TTL on `ttl`; the pay table already has TTL). Reasoning: UK company accounting records are normally 6 years from the end of the accounting period; 7 covers the period end. **The accountant must confirm (open question).** The retention schedule row 37, the privacy page ("7 years from the payment") and `docs/ACCOUNT_DELETION.md` are updated.
* Wiring: the pay stack is a sibling stack; the main stack learns its table **by name only**: `-c payTable=<PayTableName output>` (new context, off by default: no env var, no IAM). With it the deletion worker gets `Scan/GetItem/DeleteItem/BatchWriteItem` on that table and `PutItem` **only for keys `TAX#*`** (IAM `dynamodb:LeadingKeys`). `pay_stack.ACCOUNT_DELETION_COVERS` lists the pay table and `test_pay_cdk_r279.py` fails if the pay stack gains a table that is not listed.
* Known limits: strikes are deleted with the account (a refund abuser could reset them: decide whether to keep a hashed strike count). Backups: prod pay table has 35-day point-in-time recovery, so person rows can remain 35 days (already in the policy). Sub-id of a Google subscription may be the purchase token (provider id, not personal in itself).
* Tests: `tests/test_gdpr_r353.py` (rows gone, tax records exactly these fields, no account id or customer id in them, B untouched, sandbox leaves none, idempotent, skipped without `PAY_TABLE`), `test_account_deletion_cdk.py` (payTable off by default, exact rights), `test_pay_cdk_r279.py`.

## 4. Data export
* `common/data_export.py` and **`GET /users/{user_id}/account`** (function `account_api`, Cognito; the path user must equal the token's `sub`, else 403, no claims 401). Content: profile claims, videos (Query on `GSI_UserVideos`), My media records (not duplicate-hash rows), wallet and ledger, the four consent records; max 5 a day (`export:<user>` counter, added to the deletion's usage prefixes); cut to fit the 6 MB API limit with `truncated` naming what was cut. Reads are `Query` only (no Scan), listed in the stack with exact tables.
* **API resource cost: +1 method on the existing `account` resource and its preflight (about 4 CloudFormation resources). The main stack is at 483/500 on QA and 490/500 on prod: check headroom before deploying** (no new path was added on purpose).
* Staff script `backend/scripts/export_my_data.py` (zip: `export.json`, `files.json`, optional `--files`; adds the Cognito profile and the pay-stack rows; counts only on screen; `--self-test` runs on moto with no AWS).
* Web: Settings row "Download my data" (`frontend/src/lib/dataExport.ts`, `SettingsPage.tsx`, texts in `app-player.en|es.json`, tests `dataExport.test.ts`). iOS and Android: not done (out of scope).
* Not in the export (documented in the runbook and the module): files (script only), safety records, feedback text, pay-stack records (script only), counters.

## 5. AWS AI services opt-out
Written only: `docs/gdpr/runbooks/ai-services-opt-out.md` (CLI steps, policy JSON, verification, rollback). **The lead applies it in the AWS Organizations management account.** Service list and syntax are from memory of the AWS docs: verify first.

## 6. Policy text
`frontend/src/data/legal/privacy(.es).ts` and `delete(.es).ts`: inbound mail 7 days; logs 30 days for uploads, long video, **payments and email forwarding**; **400 days** for the cloud security log (CloudTrail), 430 for the admin audit trail; feedback up to 24 months; purchase records 7 years (minimal record after deletion); Step Functions row says what new executions hold. `legal.test.ts` has a test per fact in both languages. **Support mailbox rule: left open (TODO marker in `03_RETENTION_SCHEDULE.md` 2.3 and in `privacy.ts`); the policy keeps "as long as needed" for support messages.**

## What the lead must deploy (order)
1. Main stack (`videomk-<stage>`): launcher, retry, plan (exec input), account API route and IAM, deletion worker, feedback table TTL. Add `-c payTable=<name>` only after the pay stack exists. Check the 500-resource headroom first.
2. Pay stack: no change except `ACCOUNT_DELETION_COVERS` (code only); no redeploy needed for this branch.
3. Web (frontend): Settings button and the policy pages. **Publish the policy pages after the backend is live** (they describe the new behaviour).
4. Optionally run `feedback_ttl_backfill.py` (dry run first), and apply the AI opt-out runbook.

## Open questions
1. Tax retention period (7 years chosen) and which fields: accountant.
2. Support mailbox rule: owner (marked TODO).
3. Strikes after deletion: keep a hashed count or accept the reset.
4. Apps (iOS, Android): a "Download my data" row calling the same route.
5. Old (pre-deploy) executions: 90 days, disclosed; ask AWS Support about a shorter history.
