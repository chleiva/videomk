# Plan changes and cheap credits: what happened to the owner's account, every abuse path, the fix (R548, 5 Dec 2026)

Owner question: on prod, a licence tester bought Pro, upgraded to Max, went back to Pro, and the app still showed a Max-sized balance. Can people cheat and get many credits for little money?

Short answer: yes, in two ways that cost us real money, both small per person and both bounded. Both are closed by two new knobs, built and tested, ON on QA, OFF on production until the owner says. Nothing here was deployed to production and no Google call was made (AWS reads only).

## 1. What happened to the owner's account (read from the prod tables)

Account `82c5e444...` (5 purchase tokens, all `env: test`). Times UTC, credits in the app's x10 units.

| When | What Play said | What we granted |
|---|---|---|
| 4 Dec 23:46 | first Pro token | revoked 23:49 (Play revoked it): the plan credits then held (75) were removed |
| 4 Dec 23:47 | second Pro token, test renewals every 5 minutes (7 of them) | 75 at once (first weekly part), 225 at 23:52 when the weekly release was switched off: one bundle of 300 for 7 renewals (renewals do not grant again); 225 of it usable after the revoke |
| 5 Dec 00:22 | that Pro token expired | the 300 unused plan credits were removed (plan ended) |
| 5 Dec 00:54:07 | a NEW Max token (no linked token: it was bought after Pro had ended, so this was a fresh purchase, not an upgrade) | 2,000 at once (weekly release off) |
| 5 Dec 00:54:43 (36 s later) | a Pro token linked to the Max token; Max marked replaced | Pro's bundle: 0, because the 2,000 Max credits already fill Pro's cap of 300. The 2,000 Max credits were NOT removed |

Final state: plan Pro, 2,000 Max credits (expire 5 Feb), no Pro credits. So the balance is exactly what the code does today:
* it is "expected by the design" in the narrow sense that credits keep their own end date after a plan change (written for upgrades: Pro's unused credits survive a move to Max);
* it is a leak in the downgrade direction: Max credits stay under a Pro plan for up to two months, and Pro's own bundle is refused because the cap counts them. In production a real downgrade is deferred to the renewal, so Max would first have been paid for a month; but the unspent part of that month then also survives under Pro.
* Notification order matters today: if Play's message about the old Max token is processed first, nothing is live for a moment and the Max credits ARE removed (tested in `test_pay_google_r280.py`); if the Pro token comes first, they stay. The fix makes both orders end the same.

Two more findings in the same data:
* the new Pro row has no `period_end` (a plan with no end date; the engine would grant a bundle every month until another message corrected it). Cause unknown (a half-formed Play answer for the replacement). Fixed by the guard: a live state without an expiry grants nothing until Play sends one.
* the Max sub was marked ended after 36 s: Play ended the replaced token at once for the tester, so we cannot tell from our table whether Play applied the downgrade at the renewal or immediately. The app asks for `DEFERRED`; check in Play Console order history.

## 2. Every sequence, with numbers

Prices: Pro USD 20, Max USD 100 (Play keeps about 15 %). One credit covers about USD 0.15 of real cost (R358): Pro bundle 30 credits = USD 4.50, Max bundle 200 credits = USD 30. "Cost to us" is the real cost of the credits if they are all used, not the credit value. Every row is a test in `backend/tests/test_plan_change_abuse_r548.py` (both ledger scales).

| # | Scenario | What the abuser pays | Credits gained | Real cost to us | Closed? |
|---|---|---|---|---|---|
| a | Buy Max, whole bundle at once (weekly release is off on prod), spend it, ask Play for a refund | 0 after the refund | 200 (2,000 shown) | up to USD 30 per refunded purchase. Refund removes only what is left; spent credits are gone, balance never goes negative, 1 strike (review at 2, pause flag at 3, a person applies it) | Partly. `plan_first_cycle_weekly` cuts it to USD 7.50 (a quarter in week one). Pro: USD 4.50 or 1.05 |
| b | Pro, then upgrade to Max one day before Pro's billing date (Play charges the price difference prorated) | about USD 2.60 (80 x 1/31) | Max's WHOLE bundle: 200 (on top of Pro's 30) | USD 30 for USD 2.60 | Yes with `plan_abuse_guard_on`: first Max bundle is the share left (3 % = 6 credits). Mid-month: half. Right after buying Pro: whole (the whole difference was paid) |
| b2 | Same, every month: pay Pro, upgrade late, cancel Max, buy Pro again (Max credits survive because Pro is live) | about USD 22.60 a month | 230 a month | USD 34.50 for USD 19 net | Yes (b plus the downgrade trim in c) |
| c | Max, then Pro, then Max again (loop) | Pro 20 + about 80 for the upgrade, about USD 100 per loop | Pro's bundle is refused (cap counts Max credits); Max +200; stock can reach the cap 400 | the leftover came from a Max month that was paid; no gain above the cap | Fair as it stands. The guard trims leftover above Pro's cap at the downgrade (an honest Max-to-Pro person keeps 30, loses the rest) |
| c2 | Max, replaced by Pro at once (the owner's case) | USD 100 (or a test purchase: 0) | 2,000 Max credits kept under Pro | up to USD 30 | Yes: trimmed to Pro's cap 30 (300 shown), whatever the order of Play's messages |
| d | Cancel and resubscribe, new token each time | a full month each time | 30 or 200, once per paid month | none | No hole. A linked resubscribe keeps the anchor (no second bundle); a new token after the end is a new paid month and the old credits were removed; two live tokens of one plan: the second finds the cap full |
| e | Several Google accounts per person, or one Google account on many VideoMK accounts, or a purchase linked to another account | one full price each | one bundle each | none | No hole. A purchase carries the account's own obfuscated id: another account's token is refused (409 `belongs_to_another_account`), none at all is refused and refunded by Play in 3 days. Making many free accounts is a separate subject (free grants, device proof) |
| f | Grace period: renewal payment fails, Play keeps the plan and moves `expiryTime` | 0 for that month | the bundle of the unpaid month: 30 or 200 | USD 4.50 or USD 30, once per subscription (on hold the unused rest is removed) | Yes with the guard: no bundle for the month that began at the failing renewal until Play says it was paid; months before it still catch up |
| g | Licence tester, renewal every 5 minutes | testers only | one bundle per monthly date, not per renewal (7 renewals = 1 bundle) | none | Not a hole; noted |
| h | Refund after spending (same as a) | 0 | up to a bundle | USD 30 Max, USD 4.50 Pro, per cycle and per purchase | See a. A chargeback weeks later removes what is left; with weekly parts only the released parts could have been spent |
| i | Play answer with no end date | the first month | a bundle every month with no end | grows | Yes with the guard: grants nothing until an end date arrives |

Web (Stripe) and Apple move the same subscription row to a higher plan (no new token); the same prorating rule is applied there (tested).

## 3. The fixes (two knobs, nothing else changed)

`plan_abuse_guard_on` (stage default: QA on, production off; a stored value wins):
1. **Upgrade inside a paid month**: the first bundle of the new plan is `bundle x (days left of the billing period / days in it)`, the same share Play charges. At a renewal, or right after buying, it is the whole bundle. Pro's unused credits stay (they were paid for).
2. **Downgrade**: after the plan drops, plan credits of the higher plan above the new plan's cap are removed (Max to Pro: down to 30, shown 300). Credits of the new plan are untouched. Idempotent, runs on the next wallet read.
3. **Grace**: no bundle for the month that began at the renewal whose payment is failing.
4. **No end date**: a Play answer that says active without an expiry grants nothing.

`plan_first_cycle_weekly` (same stage default): the first month of a NEW purchase (no linked token) is released in four weekly parts even though the weekly release is off; every later month comes whole. The apps' "next release" line follows it.

Where: `common/pay_engine.py` (decides the share once, when a subscription is first seen or moves up; stored on the subscription row and the entitlement as `first_pct` and `first_cycle`), `common/wallet.py` (`ensure_plan_grants`, `_trim_higher_plan_credits`, `next_plan_release`), `common/pay_google.py` (`state_of`), `common/entitlements.py` (carries the two fields), `common/plans.py`, `plans_feature.py`, `pay_stack.py` (the pay Lambdas grant the credits, so they get the stage defaults), `scripts/plans_admin.py`, `env_parity.json`, `docs/ENV_PARITY.md`, `docs/PLANS.md`.

Trade-offs in plain words:
* The upgrade share is fair to honest people (they paid the prorated price) and removes the "pay USD 2.60, get USD 30 of credits" gap. A person who upgrades on the last day gets almost no extra credits this month and a whole bundle at the next renewal.
* The downgrade trim takes away unspent Max credits above 30 when someone moves to Pro. That is the harshest part for an honest customer. Mitigation to consider in the app: say "unused Max credits above 300 end when your plan changes to Pro" on the downgrade screen. Offered as a switch of its own if the owner prefers (it is part of the guard knob today).
* Weekly first month: a new Max buyer sees 500 of 2,000 on day one. It lowers the refund loss to USD 7.50 a purchase. It is a visible change for every new subscriber, so it is a separate knob; the owner removed the weekly release on 4 Dec, which suggests leaving this one OFF unless refunds become a problem.
* Not built (judged not needed): a per-user cap of grants per 30 days. Every grant path now follows money paid, and the stock is already capped (Pro 30, Max 400). Refund fraud is limited by Google (refund window and its own abuse rules), the strike counter, and the knob above.

## 4. Recommendation

* Turn `plan_abuse_guard_on` ON in production before the Google review (after the next prod deploy carries this code): there are no customers to lose credits, licence testers see sensible numbers, and it closes b, b2, c2, f, i. `plans_admin.py config set plan_abuse_guard_on true --stage prod`.
* Leave `plan_first_cycle_weekly` OFF in production for now (UX cost, USD 22.50 less loss per refunded Max purchase). Revisit after the first refunds are seen.
* QA: code defaults make both knobs ON; QA is not deployed by this change (see below).
* Check in Play Console what the Max to Pro change did for the tester (deferred or at once) and why the Pro row had no end date.

## 5. Not done, and why

* No QA deploy: the engine runs in the pay stack (`videomk-qa-pay`) as well as the main stack, and `qa2.sh` deploys the main stack only; the deploy worktree is dirty and on an older commit. The lead deploys both stacks (code only, no schema change). Until then QA and prod run the old rules.
* No live call to Google, no purchase, no change to any table.
