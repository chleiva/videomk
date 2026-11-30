# Reviewer accounts for the stores (R299, 30 Nov 2026)

Google Play (and later Apple) need a sign-in for their reviewers. This is a normal customer account made for that, not an unlimited one. One script makes and keeps it: `backend/scripts/review_account.py`.

## What the account is

- One account per store and stage: `review-google@videomk.com`, `review-apple@videomk.com`. They are made by an admin and marked verified. **There is no mailbox behind them, so "Forgot your password?" by email does not work.** The way to change a password is `reset-password` (below).
- Sign-in: email and password on the hosted sign-in page (the same page and the same app client the Android and iPhone apps use: authorization code with PKCE). No two-factor step, no forced password change, no code by email or phone.
- A normal paid plan: **Pro**, set by an admin, never renewed by a store. No unlimited, staff, test or owner flag, no premium watermark override, no group, no cap exemption. `status` checks every flag the code knows (the account-flags table: `unlimited` and `watermark_custom` and any other key; the plan record's test-account state; the wallet's unlimited reading and the 999 display value; Cognito groups and custom attributes) and prints PROBLEMS if any applies.
- The password: generated once (22 characters, letters and digits without the look-alikes, a few easy symbols), kept **only** in `/Users/chleiva/.videomk-review-accounts` (JSON, mode 600, one entry per stage and store, outside the repo). The script never prints it. Open the file yourself to copy it into the store console.
- Two sample videos (30 seconds each, "A short video about how rainbows form" and "How a forest breathes", look Real) are made once by `ensure --with-samples`, so a reviewer sees a filled Videos list at once and can try Report and Delete on them.

## Where it stands (QA, 30 Nov 2026)

`review-google@videomk.com` exists on QA: Pro, 20 credits, no flag, sign-in proved through the hosted page. Samples made as that account: `b2181a7d-fede-5fd8-8efe-ebee34061abe` (3.9 minutes, USD 0.056) and `44a7d491-e6bd-5fdb-bfc6-b8f2621a2e68` (4.1 minutes, USD 0.046). The Apple account was not created (the owner asked for Google only for now).

## Limits and what it can cost us

The balance is **set** to 20 credits by `ensure` and `topup` (set to, never added to). All of it sits in the Pro plan's own credit buckets, so the plan's cap (30) bounds it at any moment. Pro releases 30 credits a month in four weekly parts, only up to that cap: if a reviewer uses credits, up to 10 of them come back over a month, and the balance can sit anywhere up to 30. `topup` sets it back to 20.

What Pro allows: 720p and 1080p only (**no 4K**), videos up to 5 minutes, up to 200 photos per video, 10 clip analyses a day, 600 seconds of dictation a day. A video costs one credit per started minute, so 20 credits is at most 20 videos of up to a minute, or four 5-minute videos.

Worst case if every credit is used at the dearest allowed setting: USD 0.30 per credit (the dearest measured credit is a one-minute 1080p video: cost 0.160 mean, 0.243 p90, 0.298 max, `docs/CREDITS_VS_COST_AUDIT_2026-11-30.md` row 1; longer videos cost less per credit; cartoon renders at 0.089 USD a minute against 0.035 for real footage, `docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md` section 1).

| | Credits | Worst case |
|---|---|---|
| Held after `ensure` or `topup` | 20 | USD 6.00 |
| The most the plan lets it hold at once | 30 | USD 9.00 |
| What the plan releases in a month | 30 | USD 9.00 a month, only if all are used |

Side paths with their own daily caps are small: dictation about USD 0.05 a day, clip reading up to about USD 0.30 a day. The plan record ends after 90 days and `ensure` renews it when fewer than 14 days are left; when it ends the account becomes Free and its plan credits are removed.

## Commands

All from the repo root with the QA profile; add `--stage prod` once the prod stack exists (the script stops with one sentence while it does not, and prod asks you to type `prod` before it changes anything).

```
AWS_PROFILE=qa python backend/scripts/review_account.py ensure          --stage qa --store google [--with-samples]
AWS_PROFILE=qa python backend/scripts/review_account.py status          --stage qa --store google
AWS_PROFILE=qa python backend/scripts/review_account.py topup           --stage qa --store google
AWS_PROFILE=qa python backend/scripts/review_account.py reset-password  --stage qa --store google
AWS_PROFILE=qa python backend/scripts/review_account.py delete          --stage qa --store google [--now] [--forget-password]
```

`ensure` is safe to repeat: it creates the user if missing (or puts an existing one back: verified, permanent password, no MFA, enabled), sets the plan and the balance, removes the two admin flags if somebody set them, and proves the sign-in with one real sign-in through the hosted page. `status` reads everything, signs in once, and prints the email, plan, balance, flags check, whether sign-in works, the number of videos, the password file path (not the password) and the worst case.

## Before every store submission

1. `ensure --stage <stage> --store <store>` then `status --stage <stage> --store <store>`.
2. Read the status: no PROBLEMS, sign-in `ok`, balance 20, plan Pro active, videos 2.
3. If you changed the password (`reset-password`), paste the new one from the file into the console.
4. Use the same account on the Pre-launch report.

## When a reviewer deletes the account

Google tests "Delete account". The app starts the normal account deletion: the data goes within minutes and the sign-in within about an hour or two. Until the sign-in is gone `ensure` stops with the sentence "The account is being deleted right now"; run it again after that. It then creates the account again with the **same email and the same password** (the file entry is kept), sets Pro and 20 credits, and signs in once. Add `--with-samples` to make the two sample videos again (they are made only when the account has no video).

`delete` starts the same deletion by hand (`--now` runs the steps here without waiting; `--forget-password` also removes the file entry).

## What this does not prove

- Prod: the stage does not exist yet, so nothing was created there. The code takes the stack name from the stage and the apps' hosted page address from the stack's `AuthDomain` output; the first prod run is the proof.
- The Apple account: the `--store apple` path is in the script (same code, other email), but no Apple account was created and it was not run against AWS.
- The flow of a reviewer who deletes the account and the script's re-creation was tested in unit form only (the deletion job check), not by deleting the live account.
