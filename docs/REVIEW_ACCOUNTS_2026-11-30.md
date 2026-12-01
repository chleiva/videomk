# Reviewer accounts for the stores (R299, 30 Nov 2026)

Google Play (and later Apple) need a sign-in for their reviewers. This is a normal customer account made for that, not an unlimited one. One script makes and keeps it: `backend/scripts/review_account.py`.

## What the account is

- One account per store and stage: `review-google@videomk.com`, `review-apple@videomk.com`. They are made by an admin and marked verified. **There is no mailbox behind them, so "Forgot your password?" by email does not work.** The way to change a password is `reset-password` (below).
- Sign-in: email and password on the hosted sign-in page (the same page and the same app client the Android and iPhone apps use: authorization code with PKCE). No two-factor step, no forced password change, no code by email or phone.
- A normal paid plan: **Max**, the top plan, set by an admin and never renewed by a store (1 Dec 2026: it was Pro on 30 Nov; Google makes the owner certify that the sign-in "provides full access to all the features and content within this app, including premium or paid content", and Pro has no 4K, no videos over 5 minutes, no premium looks, no priority queue and no custom watermark). No unlimited, staff, test or owner flag, no premium watermark override, no group, no cap exemption. `status` checks every flag the code knows (the account-flags table: `unlimited` and `watermark_custom` and any other key; the plan record's test-account state; the wallet's unlimited reading and the 999 display value; Cognito groups and custom attributes) and prints PROBLEMS if any applies. `--plan pro` is still possible.
- **One line the owner can rely on: Max unlocks every feature that needs a plan (4K, videos up to 12 minutes, premium looks, custom watermark, priority queue, the largest library), and this account has the Max plan, so nothing is locked for the reviewer.** `status` reads the server's own answer for the account (capabilities) and fails if any of these is missing.
- The password: generated once (22 characters, letters and digits without the look-alikes, a few easy symbols), kept **only** in `/Users/chleiva/.videomk-review-accounts` (JSON, mode 600, one entry per stage and store, outside the repo). The script never prints it. Open the file yourself to copy it into the store console.
- Two sample videos (30 seconds each, "A short video about how rainbows form" and "How a forest breathes", look Real) are made once by `ensure --with-samples`, so a reviewer sees a filled Videos list at once and can try Report and Delete on them.

## Where it stands (QA, 30 Nov 2026)

`review-google@videomk.com` exists on QA: **Max**, 100 credits (raised from 20 by the owner on 1 Dec 2026), no flag, no release due until the plan record ends (2027-03-01), sign-in proved through the hosted page. Samples made as that account: `b2181a7d-fede-5fd8-8efe-ebee34061abe` (3.9 minutes, USD 0.056) and `44a7d491-e6bd-5fdb-bfc6-b8f2621a2e68` (4.1 minutes, USD 0.046). The Apple account was not created (the owner asked for Google only for now).

## Limits and what it can cost us

The balance is **set** to 100 credits by `ensure` and `topup` (set to, never added to). All of it sits in one plan credit bucket that lasts as long as the plan record.

**The balance cannot grow by itself.** Max releases 120 credits a month in four weekly parts of 30, up to a cap of 240, so left alone the account would climb far above 20 (USD 9 a week, USD 36 a month at the worst price below). The grant function (`common/wallet.ensure_plan_grants`) releases a month only if its once-only marker `PLAN#max#<anchor>#<cycle>` is missing. `ensure` and `topup` write that marker, with zero credits, for every monthly cycle that starts before the plan record ends (the same row the function writes itself when the cap leaves nothing to give). Data only, this account only, no product code. `status` prints "next release: none" and reports a problem if any cycle is not marked. A unit test runs the real grant function against such a record for 90 days, in both weekly and monthly release modes, and a control run without the markers shows that it does release credits. When the plan record ends (90 days after `ensure`) the account becomes Free and its plan credits are removed, so `status` warns 14 days before and `ensure` renews it (a new record with new markers).

What Max allows: 720p, 1080p and 4K, videos up to 12 minutes, up to 500 photos and clips per video, 25 clip analyses a day, 1,200 seconds of dictation a day, 300 GB of library. A video costs one credit per started minute at 720p or 1080p; **4K costs 3 credits per started minute on QA** (read from the server's `credits_multiplier`; `docs/FOUR_K.md`), so 20 credits is at most 20 minutes of HD video, or six minutes of 4K.

Worst case if every credit is used at the dearest allowed setting: **USD 30.00** (100 credits at USD 0.30; accepted by the owner, 1 Dec 2026). The dearest credit measured is a one-minute 1080p video: cost 0.160 mean, 0.243 p90, 0.298 max (`docs/CREDITS_VS_COST_AUDIT_2026-11-30.md` row 1). A 4K minute costs more but takes 3 credits, so each credit is cheaper: a 12-minute 4K cartoon cost USD 6.50 of render on x86 and about USD 3.90 on ARM (`docs/RENDER_RIGHTSIZE_2026-11-30.md`, range 3.8 to 4.6) plus USD 1.58 of models and speech and about 0.3 of finishing, so about USD 5.8 (up to 6.5) for 36 credits, about USD 0.16 to 0.18 a credit. Credits are not the only cost: side paths have their own daily caps and are small (dictation about USD 0.05 to 0.10 a day, clip reading up to about USD 0.30 to 0.75 a day, 30 long-video jobs a day, which charge credits).

If the markers were ever missing, the worst case would be 30 credits a week (USD 9.00) and 120 a month (USD 36.00), with the balance capped at 240 (USD 72.00 at a time). `status` says "DUE" and fails if that happens.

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
2. Read the status: no PROBLEMS, sign-in `ok`, balance 100, plan Max active with an end date more than 14 days away, next release none, all Max rights present, videos 2.
3. If you changed the password (`reset-password`), paste the new one from the file into the console.
4. Use the same account on the Pre-launch report.

## When a reviewer deletes the account

Google tests "Delete account". The app starts the normal account deletion: the data goes within minutes and the sign-in within about an hour or two. Until the sign-in is gone `ensure` stops with the sentence "The account is being deleted right now"; run it again after that. It then creates the account again with the **same email and the same password** (the file entry is kept), sets Max and 20 credits, and signs in once. Add `--with-samples` to make the two sample videos again (they are made only when the account has no video).

`delete` starts the same deletion by hand (`--now` runs the steps here without waiting; `--forget-password` also removes the file entry).

## What this does not prove

- Prod: the stage does not exist yet, so nothing was created there. The code takes the stack name from the stage and the apps' hosted page address from the stack's `AuthDomain` output; the first prod run is the proof.
- The Apple account: the `--store apple` path is in the script (same code, other email), but no Apple account was created and it was not run against AWS.
- The flow of a reviewer who deletes the account and the script's re-creation was tested in unit form only (the deletion job check), not by deleting the live account.
- Premium looks: the server turns the plan flag on for Max (`capabilities.plan.limits.premium_looks`), as `docs/PLANS.md` says the engine may not render anything different yet; the reviewer is not locked out of it.
- No video was made on Max (4K or longer than 5 minutes) for this change; the rights are read from the server's answer and the plan table, not by making a 4K video.
