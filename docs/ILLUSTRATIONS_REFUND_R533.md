# R533: the illustrations line comes back when it is not used

Owner, 4 Dec 2026: "for anything you want to charge up front, you need to refund it if not generated."

Context: the pictures choice (R521, `docs/PICTURES_CHOICE_BUILD_R521.md` section 7) charges a line of its own, `credits.line.illustrations`,
UP FRONT at the cap of 3 generated illustrations: ceil(3 x USD 0.05 / USD 0.15) = 1 credit at x1, 10 in the app. Only Max, test and unlimited
accounts, knob `pictures_choice_on` on, a request that may get generated pictures (not sketch or cartoon, pictures not Off, no own media, not a deck).
Before R533 nothing gave any of it back. Built offline, USD 0, no live call, no deploy, no knob change.

## 1. The rule

**For the customer, one sentence:** "You pay only for the drawn pictures your video really shows; the rest of that line comes back when the video is ready."

    returned = floor(line x (3 - shown) / 3)

* `line` = the ledger credits of the line inside this attempt's charge (row `illus_line`, written by Create from the same price the quote showed).
* `shown` = pictures generated for THIS video that the finished video still shows (0 to 3).

| Pictures shown | Back at x10 (the app, line 10) | Back at x1 (line 1) | Kept at x10 | Real cost of what is shown |
|---|---|---|---|---|
| 0 | 10 | 1 | 0 | USD 0 |
| 1 | 6 | 0 | 4 = USD 0.06 | USD 0.05 |
| 2 | 3 | 0 | 7 = USD 0.105 | USD 0.10 |
| 3 | 0 | 0 | 10 = USD 0.15 | USD 0.15 |

Why this rule (R358, typical margin): the line is priced so one credit covers USD 0.15 of real cost. Returning per unused slot, rounded DOWN, keeps
`ceil(line x shown / 3)` credits, which always covers `shown x USD 0.05` at every scale (a test runs it for scales 1, 2, 5, 10, 100). Rounding down is the
rule every partial return already follows (`common/dropped_parts.py`: a person never gets back more than the part they paid for). The ledger's smallest
unit is 1 ledger credit: at x10 (the app) the partial return is exact to the unit; at x1 (where the knob `credit_scale` is still 1) only a video that shows
no generated picture gets its 1 credit back. No new unit, no fractions, no change to the ledger's invariants.

**What counts as shown:** a picture the engine generated (or paid to generate) for this video whose file is still in the finished timeline.

* A picture our catalog already had (a library hit) cost nothing and is not one; it is labelled "Illustration" on screen but is not paid by this line.
* A generated picture that the verifier rejected, that the pacing / repeat / repair guards dropped or replaced, or that came too late, is not shown: its
  slot comes back. Its generation cost stays ours (see decision 1).
* A beat resumed after a failure keeps the mark of a picture it generated in the first run (the per-beat claim state `done` / `duplicate`).

## 2. When and how (exactly once)

1. Create (`sf_launcher.py`): when the price holds the line, the row keeps `illus_line` = the line in ledger credits, never more than the charge.
2. The beat step (`engine/handlers/beat_handler.py`, `engine/image_ondemand.py`): a generated picture marks its beat media `illustration_made` (shown on
   the beat) and `illustration_paid` (paid for this video, used or not); gallery shots carry the same marks.
3. Finalize, first render only (`engine/handlers/finalize_handler.py`): for a row with `illus_line`, `illus_made` (shown) and `illus_generated` (paid) are
   written WITH the COMPLETE status; then the engine asks the launcher (it holds the wallet) through the `edit_op` `illustrations_refund`. Every other video
   reads nothing more and is exactly as before.
4. The money (`common/illustrations_refund.settle`): ONE DynamoDB transaction with the bucket updates (a bucket that ended meanwhile: a 24 hour make-good,
   as every other video return), the ledger return and the video row update, conditioned on: the row is COMPLETE and the caller's, no
   `illus_refund_at` yet, not `refunded`, no goodwill refund, and the partial-return record unchanged since it was read. The row gets `illus_refund_at`,
   `illus_refund_credits`, `illus_refund_made`, `illus_refund_line`; when credits move, they join `parts_returned_n` / `parts_returned_takes`, so a later full
   refund (`wallet.refund_video`), the goodwill refund (`experimental_refund.returnable`) and the staged cancel (`stage_cancel.net_charged`) return only the rest.
   A video that showed all 3 gets the marker with 0 (settled, nothing moves).

| Case | What happens |
|---|---|
| 0 generated or 0 shown | the whole line back (10 at x10, 1 at x1) |
| 1 shown | 6 back at x10; 0 at x1 |
| 2 shown | 3 back at x10; 0 at x1 |
| 3 shown | nothing back; marker with 0 |
| generation failed halfway, video completed | only the pictures shown count; the rest back |
| a second finalize, a Step Functions re-run, a double event | the marker (and the ledger's once-only id) answers `already`; nothing twice |
| resume after a failure (same attempt) | counted at its finalize; a beat resumed keeps its generated mark |
| "Try again" (a new attempt) | the marks of the last attempt are cleared (`video_retry.STALE_ATTRS`); a row that re-pays what it paid (v2, price look, reuse, shorts) counts its line again, rescaled like `quote_api.retry_credits`; a v1 row is charged the length only, so no line and nothing back |
| failed or cancelled video | the full refund already returned everything (`refunded`): nothing more, ever |
| cancel racing the refund | the transaction's conditions let exactly one win; tested both orders |
| knob off, own media, sketch/cartoon, pictures Off, Free/Pro | no line was charged (`illus_line` absent): nothing to return, no marker |
| unlimited / test account | charged nothing (empty charge; R358: test cost): nothing returned |
| plan + bought credits, grace window | the credits go back to the bucket that lives longest (bought before plan), as `dropped_parts.take_from`; a passed grace window changes nothing |
| a failure in the bookkeeping | one log line `ILLUSTRATIONS_REFUND_FAILED` / `ILLUSTRATIONS_REFUND_CALL_FAILED`; nothing half-done; the row keeps `illus_made`, so `settle(video_id)` can be run again |

## 3. Where it shows

* **Ledger** (`common/ledger.py`): one return row, reason `illustrations_unused`, id `r-c-<video>[-r<n>]-i`, attached to the video's charge (`returned`
  goes up, the charge's status does not change, the video stays counted as made). Receipt words: `credits.reason.illustrations_unused`
  "Drawn pictures we did not need" / "Ilustraciones que no necesitamos" (`common/pricing_labels.py`; the apps' string files need the same key).
* **Delivery record** (`common/delivery.view`, from the row, never stored twice): title "Drawn pictures" / "Ilustraciones"; line
  - none shown: "We did not need the drawn pictures, so 10 credits came back to your balance." / "No necesitamos las ilustraciones, así que te devolvimos 10 créditos."
  - some shown: "Your video shows 1 of the drawn pictures; the unused part, 6 credits, came back to your balance." / "Tu video muestra 1 de las ilustraciones; la parte no usada, 6 créditos, volvió a tu saldo."
  Status `applied` (information: it never turns the video "adapted").
* **Quote** (honest): the line's label now says it: "Illustrations made for ideas that have no photograph (the ones not used are returned)" /
  "Ilustraciones hechas para ideas que no tienen fotografía (las que no se usan se devuelven)". No number in the label (the R262 rule).
* **Margin report** (`backend/scripts/margin_report.py`): `facts().charged` takes the returned part off the video's revenue; the ILLUSTRATIONS line adds
  "after the R533 returns: N videos charged X credits (x1), M got Y back; kept Z = USD .. against USD .. of generations: ok / OVER". Its per-video cost
  now reads `illus_generated` (paid generations, used or not) when the row has it, else the old `media_stats.pictures.illustrations`.

## 4. Tests and evidence

`backend/tests/test_illustrations_refund_r533.py` (37 tests, moto, USD 0): the rule at every scale and the R358 cover; what counts as shown (generated
and shown, generated and dropped, catalog hit, rejected, gallery shot, cap); the engine marks and the resumed beat; finalize reads nothing without the
line; 0/1/2/3 at x10 and x1; no line / no count / not finished / not the owner; unlimited; cancel first; refund first then a full refund (exactly the
charge in total); cancel landing between read and write; an earlier partial return merged; never more than the attempt holds; plan + bought buckets with
a grace window; retry v1 / v2 (and `_repays` equals `quote_api.retry_credits`); STALE_ATTRS; the edit op (owner only, once); never raises; the ledger row;
the reason words; the quote label; the delivery words EN/ES; the margin report; Create on a real Max account (moto launcher) keeps `illus_line`, knob off none.
Every test fails on the code before R533 (the module, the row field, the op and the words did not exist). Evidence labels: see the tracker row R533.

## 5. Decisions for the owner

1. **Generated but not shown: whose cost?** Built: the customer is refunded per picture NOT SHOWN (a generated picture the guards dropped is refunded;
   its USD 0.05 stays ours). The alternative is "refund only what was not generated" (the owner's literal words: we keep the line for a picture we paid
   for even if the video did not use it). Recommendation: keep it as built. It is simpler to explain ("you pay for what your video shows"), the worst case
   is USD 0.15 a video (3 generations, none shown), and the margin report now shows the real waste (`OVER` on the after-returns line) so the line can be
   raised if it ever matters.
2. **Partial returns at x1.** At `credit_scale` 1 the line is 1 credit, so 1 or 2 pictures shown return nothing (the ledger has no smaller unit). At x10
   (the app's scale; QA runs `credit_scale` 1 today, production prices at x10 per `docs/DEPLOY_LOG_2026-12-04d.md`) the return is exact per picture.
   Recommendation: nothing to do; it is exact wherever the scale is 10. On QA (x1, where the line is on) expect only the 0-shown case to return.

## 6. Not done here / risks

* The apps' string files need `credits.reason.illustrations_unused` (the server sends the code; the receipt shows the server's words where it reads them).
* A generation still running when the beat stopped waiting (the job's deadline passed) may finish after the beat: it is neither marked paid nor shown;
  the margin line under-counts that rare waste.
* If the launcher cannot be invoked at finalize, the line stays charged; the row keeps `illus_made` without `illus_refund_at`, which a nightly sweep or
  `illustrations_refund.settle(video_id)` can settle later (no sweep is built).
* `parts_returned_*` is shared with the dropped-parts, cut-out, second-voice and extra-scenes returns. Those need no partial return before them
  (`attribute_not_exists(parts_returned_n)`) and they all run BEFORE finalize, so they are never blocked by this one; none of them can occur on a video
  that has the illustrations line (own media excludes the line) except the extra-scenes and cut-out returns of an edit director video, which is own media.
