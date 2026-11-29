# Long videos by plan: the switch, the daily limits and what they can cost (R222, 29 Nov 2026)

Three runtime knobs per plan in the plans config (the same SSM parameter and the same admin script as every other plan knob: `backend/scripts/plans_admin.py config show|set|reset`, live within a minute, no deploy). The numbers are knobs, not constants in code: `common/plans.py` `KNOBS`; the long-video reading of them is `common/lv_plan.py`.

| Knob | Default | Meaning |
|---|---|---|
| `lv_enabled_free`, `lv_enabled_pro`, `lv_enabled_max` | true, true, true | `false`: quote, start and resume answer **403 `plan_no_long_video`** for that plan (a person without the feature sees no price), and capabilities `long_video.enabled` is false. Status, list and cancel keep working, so a job that already runs finishes and its person can still read, cancel and download it. |
| `lv_jobs_per_day_free`, `_pro`, `_max` | 2, 10, 30 | Jobs one person may START per UTC day. The next start is **429 `daily_limit`** with `limit`, `plan`, `resets_at` (the next 00:00 UTC) and `resets_in_seconds`. A refused or failed start, and a repeated request (same `client_request_id`), do not count. |

Unlimited (staff/test) accounts are never held by the plan table: always enabled, the daily limit of Max. With plans switched off (`PLANS_ENABLED=0`) long videos are on and the stack setting below decides.

**The stack setting `-c lvJobsPerDay=N` (env `LV_JOBS_PER_DAY` of the `lv` functions) is now only an upper bound** on every plan's limit (`min(plan, N)`), and it is **absent by default** (it used to be 10 for everyone). If the QA stack is redeployed with `-c lvJobsPerDay=10` it would cap Max at 10: do not pass it unless a lower ceiling is wanted. When the launcher cannot say what the plan is (an older main-stack deploy, or unreachable), the stack falls back to the old behaviour: enabled, the stack setting or 10. The switch itself can never be bypassed that way: the launcher's reserve (`lv_reserve`) checks it too, so a start that slipped past the plan check is refused before anything is charged.

## Why 2 / 10 / 30

Our cost of one job (`lv.pricing.estimate_cost`, 720p class, with its safety factors; the measured 2-hour job of R211 was USD 1.004 against an estimate of 1.09):

| Plan | Longest video | Credits for it | Our cost of that job | Daily limit | Worst day if every job is the longest video | Credits that day needs | Same day with 1-credit (5 minute) videos |
|---|---|---|---|---|---|---|---|
| Free | 5 min | 1 | about USD 0.06 | 2 | USD 0.12 | 2 | USD 0.12 |
| Pro | 30 min | 6 | about USD 0.28 | 10 | USD 2.80 | 60 | USD 0.61 |
| Max | 120 min | 24 | about USD 1.09 | 30 | USD 32.8 | 720 | USD 1.83 |

How to read it:
* **Credits are the real limit; the daily limit is a backstop** (against a stuck app, a script, a refund loop: a failed job gives its credits back and costs us what it ran). The worst-day column is theoretical: Pro needs 60 credits (two months of the 30-credit bundle) to run ten 30-minute videos in a day, Max needs 720 credits (six months of the bundle, about USD 240 of packs) to run thirty 2-hour videos. Real exposure per person per month is bounded by the credits they hold: a Pro bundle (30 credits) is at most five 30-minute jobs, about USD 1.40 of cost against USD 14.99.
* **Free 2**: the Free plan has a few credits a week (4 in the weekly allowance) and a global free budget, so two a day is a ceiling that is never the binding rule for an honest person; it caps a free abuser at USD 0.12 a day.
* **Pro 10**: ten short or medium videos in a day is a normal heavy day (a podcast per session); ten 30-minute ones is already a bundle and a half.
* **Max 30**: the person who summarises meetings and lectures all day; 30 jobs of average length (30 minutes, USD 0.28) is USD 8.4 a day at the absolute limit of the cost caps, in practice far less because each credit is paid for.
* The per-job hard cost cap (`0.05 + 0.025 USD per source minute`), the per-day USD alarm (25) and the safety pause (3 safety stops in 24 hours) are unchanged.

The owner can change any of this live: for example `plans_admin.py config set lv_jobs_per_day_free 1`, or `config set lv_enabled_free false` to switch long videos off for Free only (the apps then show a locked entry that names Pro).
