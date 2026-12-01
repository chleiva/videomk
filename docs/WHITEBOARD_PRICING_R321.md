# Sketch (whiteboard) price: at least 2x its real cost (R321, 1 Dec 2026)

## Verdict (10 lines)

1. A sketch video costs us about as much as it earns today: **USD 0.22 per started minute at the median, 0.27 at P90** (1080p, n = 49), against **0.236** net per credit. 11 of 52 lost money; only 10 of 52 earned 2x.
2. The alert video (8 min, 1080p, 8 credits, cost 1.92) was **not an outlier per minute** (0.239 a minute): the look is under-priced at every length, the self-check loop only made it visible.
3. New rule, look-independent, in one place (`common/price_floor.py`): **credits of the video part = max(today's credits x min multiplier, margin x P90 cost per started minute x minutes / net value of a credit)**, rounded up once.
4. First row of its table, the sketch look: multiplier 2, P90 0.29 (1080p and below) and 0.38 (4K), margin 2. Result at 1080p: **3, 3, 5, 8, 13, 20, 30 credits** for 30 s, 1, 2, 3, 5, 8, 12 min (today 1, 1, 2, 3, 5, 8, 12). At 4K: exactly twice today (6 a minute).
5. Both readings of the owner's words hold for every length and resolution (property test): price >= 2x P90 cost, and price >= 2x today's credits.
6. The alert video would have been charged 20 credits = USD 4.72 against 1.92: **2.46x** (today 0.98x).
7. Every other look, the first free video, sources and attachments: **unchanged**. The cost audit (R322) adds rows to the same table; no redesign.
8. Auto after the quote: **the look decision moves before the price.** A request that was not priced as a sketch is not offered the sketch look by the planner (the existing `auto_hold` data), so Auto cannot turn an 8-credit quote into a sketch video. A person who wants a sketch picks it or says it, and sees its price first.
9. Honest with today's apps, no release needed: if the quote did not know the look (Android and web do not send it), Create answers the existing 409 `price_changed` with the number; the apps already show "The price is now N credits. Tap Create to go on."; the second tap is charged that number.
10. Built DARK behind three knobs (`price_floor` off). Not deployed, knob not touched. USD 0.00 spent; QA read-only (one scan of the videos table).

## 1. What was measured (QA videos table, read-only, 1 Dec 2026)

370 rows. Kept: 351 complete, not refunded (excluded: 16 not complete, 3 refunded). 142 of them carry the look stamp (`look.applied`); the 209 older rows without it are listed as "no stamp". Every QA video is a test video of ours (sketch rows: plan `test` 25, `pro` 14, `max` 10, `free` 3; 2 first videos); there are no customers. Total = `cost_usd` + `c_render`. Revenue = credits charged x 0.236 (the admin console's 'unprofitable' arithmetic, free credits counted as paid here to compare prices). `c_render` exists only on rows since 28 Nov; "with render" columns use those rows only.

| Look, resolution | n | minutes | credits | cost_usd | c_render | total | USD per actual minute p50 / p90 / max | revenue / cost p50 (lowest) | under 1x | under 2x |
|---|---|---|---|---|---|---|---|---|---|---|
| **whiteboard, all rows** | 52 | 60.1 | 75 | 12.71 | 1.57 (21 rows) | 14.28 | 0.237 / 0.305 / 0.531 | 1.31 (0.75) | 11 | 42 |
| whiteboard 1080p, with render | 18 | 24.6 | 28 | 5.33 | 0.56 | 5.89 | 0.237 / 0.293 / 0.390 | 1.08 (0.79) | 7 | 14 |
| whiteboard 4K, with render | 3 | 4.6 | 10 | 0.67 | 1.02 | 1.69 | 0.363 / 0.497 / 0.531 | 1.50 (1.28) | 0 | 3 |
| real 1080p, with render | 27 | 48.7 | 54 | 5.18 | 2.21 | 7.39 | 0.149 / 0.218 / 0.269 | 1.99 (1.21) | 0 | 14 |
| real 4K, with render | 8 | 27.5 | 84 | 2.90 | 9.22 | 12.13 | 0.376 / 0.541 / 0.577 | 1.77 (1.21) | 0 | 6 |
| cartoon 1080p, with render | 23 | 45.1 | 50 | 4.86 | 5.05 | 9.90 | 0.221 / 0.302 / 0.405 | 1.30 (0.66) | 1 | 19 |
| cartoon 4K, with render | 6 | 22.2 | 66 | 2.13 | 13.06 | 15.19 | 0.686 / 0.772 / 0.852 | 1.02 (0.82) | 2 | 5 |
| no stamp (older), render unknown | 209 | 430.3 | 412 | 34.80 | n/a | 34.80 | 0.073 / 0.180 / 0.383 | 2.99 (0.78) | 1 | 30 of 178 |

**Per STARTED minute** (what a credit pays for; a 45 s video is billed one minute), the number the price is sized on:

| Class | n | p50 | p90 | max | credits per minute needed for 2x at 0.236 (p90) |
|---|---|---|---|---|---|
| whiteboard up to 1080p, rows with render | 18 | 0.218 | 0.262 | 0.298 | 2.22 |
| whiteboard up to 1080p, all rows (render estimated 0.03 a minute where missing) | 49 | 0.214 | **0.270** | 0.344 | 2.29 |
| whiteboard 4K | 3 | 0.314 | **0.358** | 0.369 | 3.04 (today's 4K is 3 a minute) |
| real 1080p / 4K (for R322) | 27 / 8 | 0.118 / 0.388 | 0.181 / 0.474 | 0.194 / 0.583 | 1.53 / 4.02 |
| cartoon 1080p / 4K (for R322) | 23 / 6 | 0.181 / 0.697 | 0.221 / 0.801 | 0.356 / 0.861 | 1.87 / 6.79 |

By length the sketch cost per minute is flat: up to 1 min 0.233 (n = 15), 1 to 3 min 0.241 (n = 2), 8 min 0.239 (n = 1). No sketch video between 3 and 6 minutes exists on QA.

**The board step against the rest** (the 6 sketch rows that carry `v3_stages`; stages `s2*` and `s2r*`): board 2.08 of 4.27 USD = 49 %. Board USD per actual minute p50 0.102, p90 0.149, max 0.154; everything else p50 0.106, p90 0.249. Repair and retry rounds alone (`s2r*`, `+retry`): 0.65 of the alert video's 1.92 (34 %), 0.19 of 0.72 and 0.20 of 1.11 on the two next longest.

**Who picked the look:** 29 of the 52 sketch videos were chosen by the person, **23 by Auto** (38 % of all stamped Auto decisions: real 35, whiteboard 23, cartoon 2). The alert video was an Auto pick after an 8-credit quote.

### What "real cost" includes, and what the rows miss

Counted in `cost_usd` / `c_script` (so in every number above): a model call cut off at its token limit AND its `+retry`; an answer that did not parse and was asked again; every repair round (`s1r*`, `s2r.board.fix*`); a planner stage that failed; speech including failed beat attempts; the request check of an accepted request.

NOT counted on the row (read in code, not measured):

| Paid work | Why it is missing |
|---|---|
| A model call that raised (throttle, 5xx, a read timeout Bedrock may still bill) and the SDK's own second attempt | no usage is returned, nothing reaches the ledger |
| A plan function killed by its 15 minute timeout | its spend lives in memory and is written only at the end; the resume replays the checkpoint at cost 0 |
| Lambda compute of plan (4 GB, up to 15 min), beats, audio, timeline, launcher | only render chunks and finalize are metered (`c_render`) |
| A failed, timed-out or out-of-memory render chunk attempt; cold starts; request fees | `add_render` runs only after a chunk succeeds; wall time, not billed time |
| The earlier attempt after "Try again" | moved to `cost_usd_before`, its render discarded; not in the console's total |
| Edits after completion | `cost_r<n>`, outside the total |
| Step Functions transitions, DynamoDB, S3, CloudFront, logs; the request check of a refused request; the quote | never attributed to a video |

For the sketch look the largest of these is the plan function's own compute: the alert video's plan step ran 762 s at 4 GB, about USD 0.04 (0.005 a minute). The table therefore carries **+0.02 per minute** on top of the measured P90 (estimate): 0.27 -> **0.29**, 0.358 -> **0.38**. The audit (R322) should replace the allowance with a measurement.

## 2. The options

| | (a) look multiplier x2 | (b) per-minute rate from the P90 cost | (c) per board / per beat |
|---|---|---|---|
| Price of 1 min 1080p | 2 credits = 0.472 | 3 credits = 0.708 | not known before the plan exists |
| 2x of P90 cost (0.29 x 2 = 0.58 a minute)? | **No** (1.63x at P90, 2.2x at the median) | Yes | Yes in principle |
| 2x of today's credits? | Yes | Not by itself at 4K if the cost were lower | No guarantee |
| Follows a cost change (R320 cap, a cheaper model)? | No, a constant | Yes: change one number | Yes |
| Can be quoted before Create? | Yes | Yes | **No**: boards and beats are the planner's output; "price shown = price charged" would need an estimate plus a refund, or a second confirmation |
| Works for other looks and products? | One constant each, unrelated to cost | Yes: one row each | No |

**Recommendation: (a) and (b) together as ONE rule, the higher of the two**, which is exactly the owner's two sentences:

```
video part = max( today's credits x mult ,  margin x p90_usd_per_started_minute x started minutes / net USD of a credit )      rounded up once, with the rest of the price
```

`margin` 2.0 (knob `price_floor_margin`), net 0.236 (knob `net_credit_value_usd`, the worst paid credit), and one table (knob `price_floor_table`): `{"whiteboard": {"mult": 2.0, "hd": 0.29, "4k": 0.38}}`. A class with no row has no floor. When R320's spend cap lowers the P90, lower `hd`; the x2 side keeps the price from falling under twice today's.

(c) is rejected: it cannot be quoted, and the measured cost per minute is flat enough (0.23 to 0.24 at every length) that minutes already describe it.

## 3. Old and new price of a sketch video (pricing v1, today's ledger; credits)

| Length | 720p / 1080p today | 720p / 1080p new | USD net new | 2x P90 cost | 4K today | 4K new | USD net new | 2x P90 cost |
|---|---|---|---|---|---|---|---|---|
| 30 s | 1 | **3** | 0.708 | 0.58 | 3 | **6** | 1.416 | 0.76 |
| 1 min | 1 | **3** | 0.708 | 0.58 | 3 | **6** | 1.416 | 0.76 |
| 2 min | 2 | **5** | 1.180 | 1.16 | 6 | **12** | 2.832 | 1.52 |
| 3 min | 3 | **8** | 1.888 | 1.74 | 9 | **18** | 4.248 | 2.28 |
| 5 min | 5 | **13** | 3.068 | 2.90 | 15 | **30** | 7.080 | 3.80 |
| 8 min | 8 | **20** | 4.720 | 4.64 | 24 | **48** | 11.328 | 6.08 |
| 12 min | 12 | **30** | 7.080 | 6.96 | 36 | **72** | 16.992 | 9.12 |

720p is priced as 1080p (the same class, as today). At 1080p the cost side decides (2.46 credits a minute, about 2.5x today); at 4K twice today's credits is already above 2x the P90 cost, so the multiplier decides. Under pricing v2 with the x10 ledger the same rule gives 25 credits for 1 min (today 10) and 120 for 1 min of 4K (today 60); sources and attachments are added on top, unchanged.

**Unchanged:** real, cartoon (with or without its board), Auto that does not become a sketch, decks, edits, long-video sources, attachments, the first free video and its one-tap second video (a 30 s sketch the product gives away: measured cost 0.10 and 0.11, marketing, as today), every price while the knob is off.

## 4. The hard part: Auto can choose the sketch look after the quote

Today the quote does not know the look at all (it reads `style` only for the time estimate), and the look is settled inside the planner (`engine/art_direction`): the person's field, then their words, then Auto's own pick among the candidates. 23 of 52 sketch videos were Auto picks.

| Option | The person sees | We earn on an Auto sketch | Cost of being wrong |
|---|---|---|---|
| Charge as quoted and absorb | today's price | 0.236 a minute against 0.22 to 0.27 cost | 38 % of Auto videos sold at about cost (0.236 earned against 0.22 to 0.27 spent per minute, where the target is 0.58), and the alert keeps firing |
| Quote Auto at the higher of the two prices | 3 credits for every Auto minute | 2x always | 62 % of Auto videos (the real ones) pay 3x what they pay now for nothing; Auto becomes the dear choice |
| Resolve Auto's look with a model before the quote | the true price | 2x | a paid call per quote (quotes are free and refetched on every change), and the planner could still decide otherwise |
| **Move the decision earlier: a look with a floor is only made when the request was priced as it (recommended, built)** | the true price | 2x on every sketch video | Auto no longer surprises with a sketch; the person who wants one picks it or says it |

How it works (all in `common/price_floor.py`, called by the quote and by Create with the same request):

* `class_for_request` prices a request as `whiteboard` when the person chose the look (`look` or the older `style`) or their words ask for it (the reading the product already uses to tell the person which look they get, `common/looks.resolve`; at Create also the request check's reading). Never for a first video or a deck.
* `hold` adds every look that has a floor and was NOT priced to `options["auto_hold"]` (the R278 data filter the planner already obeys). So under Auto with no sketch wish the planner picks among the other looks, and the quote stays true. No engine file is touched.
* When Create prices the request higher than the quote it was sent (the app did not send the look or the words to the quote), or there is no token at all: **409 `price_changed`** with the number, nothing charged, and the number is remembered as shown for the life of a quote (usage table, keyed by account and the request's price facts). The same request sent again is charged that number (`price_rule: shown`). A different request is told its own price first. If the memory cannot be written or read, the answer is 409 again, never a silent charge.
* The row keeps `price_look` and `price_floor_by`; `look.applied` against `price_look` shows any mismatch.

What stays imperfect (both rare, both visible on the row):
* The planner reads words with its own code. A request it makes as a sketch although the launcher did not price it as one (or the reverse: priced as a sketch, made as a cartoon with a board) is possible where the two readings differ. Follow-up, in the engine's lane: after the plan, return the difference when `price_look` was paid and `look.applied` is another look (the ledger already has the reason `lower_use`), and alarm on the reverse.
* Auto loses the sketch look as a free choice. If the owner wants Auto to keep it, the alternative is the second row of the table above (dearer Auto for everyone); it is one line in `hold`.

## 5. Plans and allowances (not changed; listed)

A plan's credits buy fewer sketch minutes. Allowances are in credits and stay as they are.

| Plan | Credits | Sketch videos they buy today | With the floor |
|---|---|---|---|
| Free | welcome credits + the recurring free credits (knobs); longest video 60 s | 1 credit each | 3 credits each: where the welcome credits are 2 (the QA setting in the 30 Nov audit) they alone no longer buy a chosen sketch video; a week's 4 buys one. The first free video is exempt and stays a 30 s sketch |
| Pro, 30 a month, up to 5 min | 30 one-minute or 6 five-minute | 10 one-minute or 2 five-minute (13 each) |
| Max, 120 a month, up to 12 min | 120 one-minute, 15 eight-minute or 10 twelve-minute | 40 one-minute, 6 eight-minute (20) or 4 twelve-minute (30) |

Other consequences: "Try again" on a sketch video charges what the row paid (also after the knob is turned off again). A failed or cancelled sketch video returns what it was charged (the stored charge, unchanged code). Auto length shortens to what the balance can pay at the sketch price. The alarm thresholds (`engine/costs.py`) are sized on minutes, not credits: unchanged. The console's 'unprofitable' test uses credits charged x 0.236, so it follows the new price by itself.

## 6. What the apps and the website show

The server is enough for the price to be honest (section 4). What reads better with a small app change, in order of value:

1. **Android and web: send the chosen look in the quote body and make it part of the quote key** (iOS already sends it as `style`, and re-quotes when the look changes). Then the button shows 3 before the tap, with no 409 step.
2. All three: send the request text to the quote always (today only under Auto length), so a sketch asked for in words is priced before the tap.
3. All three compute "1 credit per minute" on the device for the length menu and as a fallback while the quote loads (Android `core/Lengths.kt`, iOS `VideoMKCore/Models.swift`, web `lib/create.ts`): with a sketch look chosen these rows are too low. They should be hidden or read from the quote for a look that has `price_look`.
4. Copy that says a credit is a minute: the wallet line in each app ("1 minute costs 1 credit"), `frontend/src/i18n/marketing.{en,es}.json` (lines 61, 87, 88), `frontend/src/data/legal/terms.ts` (lines 12, 31 to 37). Before the knob goes on in production they need "sketch videos cost more" and the terms a clause. `plan-facts.json` (generated by `backend/scripts/gen_plan_facts.py`) holds no look price and `--check` passes unchanged; no public number changes while the knob is off.
5. The quote now answers `price_look: "whiteboard"` and a line `look_whiteboard` ("Sketch look" / "Estilo dibujado") in `credits_lines`, for a "Why N credits?" sheet.

## 7. What is built, and how to turn it on

* `backend/lambdas/common/price_floor.py` (new): the rule, the table, the price class of a request, the hold.
* `common/pricing.py`: `price(..., look=)` applies the floor to the video part in both models; `floor`, a line and a part in the result; the look is part of the price fingerprint only when a floor applied.
* `common/plans.py`: knobs `price_floor` (off | on), `price_floor_margin` (2.0), `price_floor_table`. `common/pricing_labels.py`: the line's words.
* `quote_api.py`: the quote prices the class; Create charges it, with the 409-then-shown rule; the row stamps; retry.
* `sf_launcher.py` (4 small edits): the import, the class and the hold after the experimental hold, `look=` on the charge and the ledger movement, `look=` on Auto length.
* Tests: `backend/tests/test_whiteboard_pricing_r321.py` (17).

Deploy (code only, no new resource, no IAM change): the main stack of the stage, `videomk-qa` (`backend/scripts/deploy.sh qa`); it carries the launcher (quote, Create, retry) and the capabilities function. Then, to turn it on and off on QA:

```
python backend/scripts/plans_admin.py config set price_floor on --stage qa
python backend/scripts/plans_admin.py config reset price_floor --stage qa          # back to off
python backend/scripts/plans_admin.py config set price_floor_table '{"whiteboard": {"mult": 2.0, "hd": 0.29, "4k": 0.38}}' --stage qa     # only to change the numbers
```
