# R552: credits come back when the same paid cycle is active again; one live balance on every web surface

Owner rule (5 Dec 2026, firm): a paying customer never sees zero credits or a wrong balance because of timing or any bug of ours. Follows R551 (`docs/NEVER_ZERO_CREDITS_R551.md`).

## 1. What happened to the owner's account (prod, user 82c5e444, Google licence-tester Max)

Read from the rows (read-only), by the lead:
* Entitlement: plan max, state active, env test, period 08:52:12 to 08:57:03 UTC, renews true. Log: `plan:max` 08:27:05, 08:32, 08:37, `expired` 08:42:09, `plan:max` 08:47:15, 08:52:12.
* Wallet: the Max bundle granted at 08:27:05 (2000 ledger units) has `revoked=2000`, `revoked_at` 08:42:09, `remaining 0`. The grant markers `PLAN#max#<anchor>#0000` exist, so the plan coming back at 08:47 granted nothing: ACTIVE MAX WITH ZERO CREDITS.

Why (proven by replay, `tests/test_restore_after_lapse.py`, fake Google, both ledger scales): a licence-tester token ends at its sixth renewal. Play sends EXPIRED for that token first; the linked token that replaces it is known to us only seconds or minutes later (the owner's log: five minutes). In between, nothing is live: the record goes `expired` and `ensure_plan_grants` revokes the plan bucket. When the linked token arrives, the plan is active again with the SAME anchor (a linked token of the same plan inherits it, on purpose: no credit farming by cancelling and buying again), the month marker already exists, and nothing was granted again. The sidebar showed 2000 because it had read the wallet before 08:42 and never read it again (section 5).

Proven: the replay above; the rows. Inferred: the order "EXPIRED first, linked token later" (taken from the 08:42:09 to 08:47:15 gap in the entitlement log; no Play payload was dumped).

## 2. Does the R551 code in production still revoke? Yes

R551 protects against OUR clock, a late renewal, an outage, and a replacing purchase that is already known but has no end date. It does not cover the case above: the old token really is EXPIRED by Google and the replacement is not known yet, so `project` finds nothing live and the plan credits are revoked. The replay failed on the R551 code in all 8 variants (end date present or not, gap 5 s or 300 s, both scales). The 08:42:09 revoke was not only "old code": the new code would have done the same.

## 3. The root fix (this change)

1. `wallet.revoke_plan_credits(why=...)` writes `revoked_why` on the bucket: `lapse` (the plan ended or was held by the store's word) or `refund` (every refund, dispute, revoke and withdrawal path; also the default).
2. `wallet.restore_lapsed_plan_credits` runs at the start of `ensure_plan_grants` for an ACTIVE plan (so on every wallet read and after every pay update), while the never-zero knob is on. It gives back the revoked, still unspent credits of the buckets that are: this plan, this anchor, revoked with `why=lapse`, not past their own end date. At most what was revoked (spent credits stay spent: a revoked bucket has nothing left to spend), within the plan's cap, conditional write (idempotent), a `PLAN_CREDITS_RESTORED` log line. The grant markers are untouched, so there is never more than one bundle per paid cycle.
3. Refund, void, REVOKED, dispute, withdrawal: revoked with `why=refund`, never restored automatically (the explicit reversal paths, `reverse_plan_refund`, keep working as before). A real expiry still ends the plan and takes the credits; they come back only if the same cycle is active again.
4. A subscription that Google re-links with a NEW anchor (the predecessor row is unknown to us, or a plan change): grants follow Google's real billing periods and the new anchor gets its own bundle by the normal rules (cap applies). Old-anchor buckets are not restored on top (that would be two bundles for one paid period). Credits already granted for the paid period do not vanish through this path because the lapse path above does not run for a swap whose replacement is known (R551), and a swap whose replacement comes later is restored (same anchor).
5. Still true: for the minutes between the real EXPIRED and the linked token the account IS on Free with zero plan credits, because Google says so. It is not a paying customer in that window. A short "settle" period before revoking was considered and not built: it would contradict "real expiry ends it" and every existing expiry test. Say so if the owner wants it.

## 4. Repair for accounts already affected

`backend/scripts/restore_lapsed_credits.py <email|user id> --stage prod [--apply]`: one account, dry run by default, prod asks to type `prod`. Refuses when the plan is not an active store plan now, when the plan log shows a refund or revoke, or when a bucket was revoked for a refund-type reason. Buckets revoked before this fix have no reason: only this script accepts them. Same limits as the automatic restore. Run DRY on the owner's account (result in the deploy log); applied only as stated there.

## 5. Web balance: why the sidebar said 2000 and the quote said 0

Both read live buckets (`GET .../wallet` sums spendable buckets; the create review's `needs_credits` carries the server's live balance). The difference was TIME: `AppLayout.astro` read the wallet once when the page opened and never again, so the card kept the 2000 read before the revoke, while the gate asked the server at the moment of Create. Create's own copy of the wallet was also read once.
Fix: `frontend/src/lib/walletSync.ts` (`watchWallet`, `walletChanged`): the sidebar card and Create re-read the wallet when the tab comes back, every 60 s while visible, and on an announced change; a refusal for credits ("You need N and have M") announces itself. Test: `src/lib/walletSync.test.ts`. The app pill uses the same endpoint; no change was made in the apps and its refresh policy was not audited here.

## 6. Tests

`backend/tests/test_restore_after_lapse.py` (replay of the owner's sequence in both swap shapes and both gaps; spent credits stay spent; idempotent; never a second bundle; real expiry stays ended; refund bucket not restored; legacy buckets only by the script, dry run writes nothing; other anchor and ended bucket not restored; knob off restores nothing) and `test_restore_after_lapse_sweep.py` (80 seeded random sequences per scale over renew, swap with and without end date, late renewal, expiry, revoke, refund, duplicates, out-of-order end messages, spending; invariants checked after every step: never more than one bundle granted per cycle, never credits out of nothing, an active paid cycle shows exactly granted minus spent, a refunded or revoked plan has no credits and no rights). The sweep found nothing to fix in the code beyond the lapse restore itself; sequences that start a NEW purchase after a refund are outside it by design (a real new payment is a new cycle).

## 7. Not proven / residual

* No Play payload was dumped: the swap order is inferred from timestamps.
* A swap whose linked token is never reported to us leaves the account on Free (correct: we cannot tell); the sweep re-reads rows we know, not tokens we have never seen.
* Restoring needs a wallet read or a pay update to run (any wallet read does it).
* The apps (iOS, Android) were not changed.
