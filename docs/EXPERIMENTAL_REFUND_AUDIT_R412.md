# Experimental refund: audit, policy and fix (R412), 3 Dec 2026

Status: audited (read-only), server and web fixed behind the existing knob, tested with fake AWS. Spend USD 0.00 (no model, speech or render call, no prod change, no new resource). The phones are NOT changed: the spec is at the end.
Number note: the brief said R410 (steps cards) and R411 (templates plain prompts) were taken; this is R412.

Owner concern (Android Info sheet, 3 Dec 2026): a video that is not a cartoon (his own recording, template "Talking head on black", two sketchboards beside the speaker) showed "Not what you hoped for? Cartoon is still experimental. We will give you the credits for this video back, one time." with a "Get my credits back" button for 3 credits.

## 1. What happened on the owner's video

Two separate defects, one visible and one hidden.

1. Wrong wording (certain). The text "Cartoon is still experimental" is a fixed string in all three clients (`watch.xref_body` on web, `xref_body` in `strings_xref.xml`, the iOS equivalent). It never looked at what the video used. The server's own sentences had the same fault in a quieter form: `_look_name()` answered "Cartoon" whenever the record had no `look.applied`, so a refusal such as "You used your one-time Cartoon refund" would also have named Cartoon for a non-cartoon video.
2. Eligibility (probable, to confirm on the QA row). The screenshot shows the child cut out of his background. That is the person cut-out (`edit_cutout_mode = person`), which R360 marks Experimental (`experimental_cutouts`, default `person`). `experimental.of_item` has returned `experimental: true` for such a video since R360, and `experimental_refund.check` then accepted it: so the offer was legitimate under the rules as built, but nothing told the person WHY. I did not read the QA video row (read-only AWS was not needed for the fix); whoever confirms should look at `edit_cutout_mode` and `look.applied` on that video.

Nothing the owner described (a non-experimental video being offered) was found: an ordinary Talking head video with no experimental feature was already refused (`not_experimental`). It is now pinned by a test.

## 2. Audit of the whole feature

Files: `backend/lambdas/common/experimental_refund.py` (rule and money), `common/experimental.py` (what is experimental), `video_retry.py` (route: `POST .../videos/{id}/cancel` with `{"action": "experimental_refund"}`), `get_video.py` and `list_videos.py` (the offer on the video), `capabilities_api.py` (`experimental.refund` status), `common/ledger.py` (`experimental_refund` is a goodwill return reason), `usage_api.py` (`goodwill: true`), web `WatchPage.tsx` and `lib/experimentalRefund.ts`, Android `VideoDetailScreen.kt`, iOS `VideoDetailView.swift` plus `ExperimentalRefund.swift`, docs `EXPERIMENTAL_REFUND_ONCE_2026-11-30.md`, tracker rows R275, R277, R278, terms "Experimental features" (`frontend/src/data/legal`, `docs/LEGAL_PUBLISHED_2026-12-01.md`).

| Question | Finding |
|---|---|
| Knob | `experimental_refund_on` default OFF, `experimental_refund_days` default 14 (1 to 90). Off: no field anywhere and the route answers 409 `experimental_refund_off`. Unchanged. |
| What made a video eligible before | `look.applied` in `experimental_looks` (today cartoon) OR `edit_cutout_mode` in `experimental_cutouts` (person). NOT Soften skin, NOT the second voice, NOT Polish my voice, NOT the template Experimental flag. The phones also needed the video's `experimental: true` tag to show the row. |
| What makes it eligible now | `experimental.features_of_item(item)`: look in `experimental_looks`; cut-out in `experimental_cutouts` and not returned (`edit_scenes_refunded`); second voice (`edit_route.dub`) while `dub_experimental` is on and its line was not returned (`edit_dub_refunded`); Soften skin (`edit_route.soften`, always Experimental). Read from the video's own row, never from a client. Empty list: no offer, no tag, typed refusal. |
| Not covered on purpose | Polish my voice (the server does not flag it experimental; R388 asked for an Experimental toggle on the phones only), the template Experimental tag (the catalog is being changed by others and the video row does not store the template id; see "Open" below). |
| Amount | Exactly the video's recorded charge: the `charge` breakdown on the row (ledger units, the unit of the balance and of the quote), less what a late stop kept (`kept_credits`) and what a dropped source already returned (`parts_returned_takes`). It is not recomputed from a price. Credits of later paid edits and revisions are not part of it. The owner's "3": the apps print this number as is, so the video's charge was 3 ledger units. If the live scale were 10 the sheet would say 30 for a 30 unit charge (new test with `credit_scale` 10 proves 30 charged, 30 shown, 30 returned). There is no conversion step that could turn 30 into 3 or 3 into 30. Which scale QA runs, and why the charge is 3, I could not see without reading QA; the charge includes every line of the video (cut-out line, extra scenes), not only the experimental line. |
| Once per video | The video row gets `exp_refund_at`, `exp_refund_credits`, `exp_refund_features` inside the same transaction, conditional on `attribute_not_exists(exp_refund_at) AND attribute_not_exists(refunded)`. A repeat answers 200 `already: true` with the saved numbers. |
| Once per user | STRICTER than the brief's "once per video, plus a rolling cap": it is ONCE PER ACCOUNT FOR LIFE (`XR#experimental` record in the wallet partition, conditional put) plus a claim per sign-in identity (`x#` + HMAC of email and federated id, free-claims table, kept `claim_retention_days`, 730 by default). Two taps, two devices and a re-created account with the same email all fail: tests exist (R277). No per-day cap is needed. |
| Atomic and idempotent | One DynamoDB transaction: account record, identity claims, bucket updates (`remaining + n`, bucket must exist and be unexpired), ledger return row, video mark (owner, status COMPLETE). A delete that wins the race cancels the whole transaction. |
| After the video was shared, downloaded, edited or fixed (R406) | No check on any of these. The video stays COMPLETE, is not watermarked, locked or hidden and stays shareable and downloadable. A paid revision keeps the original charge and the refund mark; asking again answers `already`; another video is refused `already_used`. A revision made BEFORE the refund changes nothing about eligibility (features come from the original request fields). |
| Free and welcome credits | Go back to the bucket they came from (welcome, weekly, plan). A bucket that ended meanwhile is replaced by a `refund` bucket valid 30 days, so expired free credits come back for 30 days (bounded by the video's charge; documented in the terms as "credits that had expired come back for 30 days"). Balances never exceed granted plus bought, because a return is at most the charge. |
| Unlimited and tester accounts | Charged 0, so `nothing_to_return`, no offer. Tested. |
| Repeated claims through edits, retries, revisions | Edits and revisions: see above, no. RETRY: found a gap. A retry is a new charge on the same row; the old `exp_refund_at` stayed on the row. With my new double refund guard (below) that would have blocked the failure refund of the retry, so `_clear_attempt` now removes the three goodwill fields; the account record still blocks a second goodwill refund. |
| Double refund of the same charge (found) | `wallet.refund_video` (failure, rejection, cancel, edit "nothing visible") was guarded only by the `refunded` flag; the goodwill refund does not set it. A later failure refund of the same attempt would have returned the same charge a second time. Now `refund_video` also refuses when `exp_refund_at` exists. The other order (failure refund first, goodwill after) was already safe (`nothing_to_return`). |
| Race, double tap | Safe, tested in R277 (double tap, stale read of two devices, delete race). |
| Exact credit types | Yes, each bucket gets its own part back. |
| Stale app data | The apps draw the row from the list item and cached capabilities. The server decides again on every tap and answers a typed error; the web clients remove the row on `already_used` and on the other 409s. With the new rule, a stale row for an ineligible video gets 409 `not_experimental`. |
| What happens to the video | Kept, available, marked `refunded` on the video record (`experimental_refund.state = refunded` with the features). No watermark, no lock. |
| Stats and refund reports (R356) | The ledger return row has its own reason `experimental_refund` with `goodwill: true` in the receipt and the usage views, and the day counter keeps the video as made, so it can be separated from failure refunds in reports. I did not find test-account handling specific to this reason; test and unlimited accounts are charged 0 so they produce no return. Not verified beyond that. |
| Terms clause | "Once per account, ... a video made with an experimental feature, within 14 days ... credits that had expired come back for 30 days" (legal pages, `facts.ts` `EXPERIMENTAL`). The clause already says "experimental feature"; the app words now match it. |
| Tracker/docs | R275 (label), R277 (refund), R278 (Auto never picks Cartoon), docs `EXPERIMENTAL_REFUND_ONCE_2026-11-30.md`, `EXPERIMENTAL_FEATURES_2026-11-30.md`. This file is R412. |

### Top risks, ranked

1. Wrong feature named to the customer (all three clients said Cartoon for everything). Fixed on server and web; phones pending.
2. The refund could cover a video whose experimental feature was only Soften skin or the second voice with no sheet naming it, and phones would have shown nothing; now explicit and named.
3. Double refund of one charge through the failure path after a goodwill refund. Fixed.
4. Retry after a goodwill refund would have been blocked from its own failure refund (side effect of fix 3). Fixed in `_clear_attempt`.
5. The identity claim expires after 730 days; an account re-created with the same email after that could ask again. Owner decision: keep (privacy) or write the claim with no expiry (the existing note in the R277 doc).
6. Whole video charge is returned even when the experimental feature is only a small free option (Soften skin). Policy question, see below.
7. Expired free credits come back for 30 days (small gain for the person, bounded).
8. The Create line `create.xref_used_line` still says "Cartoon" and shows for any experimental look chosen (only Cartoon today). Left as is; it only appears after the refund is used. A word change when a second experimental look exists.

## 3. Recommended policy

1. Eligible only when the video's own record lists at least one experimental feature (look in `experimental_looks`, person cut-out, second voice, Soften skin, later the template tag) AND the sheet names it: "Soften skin is still experimental.", "Person cut-out is still experimental.", "Cartoon is still experimental.", "Person cut-out and Soften skin are still experimental." Never the word Cartoon for another video; never a button when the list is empty.
2. One refund per account for life (the current rule). Do not loosen. If the owner later wants more, the safest widening is one per 90 days with a lifetime ceiling of three, a new knob pair (`experimental_refund_max_per_user`, `experimental_refund_every_days`) and a counter in the account record; not built, because the current default is already the strictest and a knob that can only loosen adds risk without being asked.
3. One refund per video, claimed atomically; a repeat shows the saved numbers.
4. The video is KEPT and marked refunded; no second refund through edits, revisions or retries (the account record blocks it). No watermark or lock: the person may still have a good use for it, and a lock would feel like a punishment. Owner may choose to add a watermark later; it is a separate switch.
5. The amount (in the app's credits) is shown on the button dialog before confirming: "Get 3 credits back?" plus the sentence naming the feature and "Your video stays in your library, marked as refunded."
6. Window 14 days from the first finish (unchanged).
7. Amount: the whole charge of the video (unchanged). Alternative if the owner prefers: only the lines of the experimental features. Not built.

### Exact wording (server builds it, English and Spanish)

`{names}` is the feature name list from the app's own picker names ("Cartoon", "Person cut-out", "Second voice", "Soften skin"; Spanish "Animado", "Recorte de la persona", "Segunda voz", "Suavizar piel"), joined with "and" / "y".

| Where | English | Spanish |
|---|---|---|
| Sheet title (fixed) | Not what you hoped for? | ¿No salió como esperabas? |
| Sheet body, one feature | Person cut-out is still experimental. We will give you the credits for this video back, one time. | Recorte de la persona todavía es experimental. Te devolvemos los créditos de este video, una sola vez. |
| Sheet body, several | Person cut-out and Soften skin are still experimental. We will give you the credits for this video back, one time. | Recorte de la persona y Suavizar piel todavía son experimentales. Te devolvemos los créditos de este video, una sola vez. |
| Dialog title (fixed, amount before confirming) | Get {n} credits back? (1: Get 1 credit back?) | ¿Recuperar {n} créditos? (1: ¿Recuperar 1 crédito?) |
| Dialog body | This is a one-time courtesy for the experimental features this video used: {names}. Your video stays in your library, marked as refunded. After this, videos with these features use credits like any other video. (one: "this feature") | Es un gesto de una sola vez por las funciones experimentales que usó este video: {names}. Tu video se queda en tu biblioteca, marcado como devuelto. Después, los videos con estas funciones usan créditos como cualquier otro video. (one: "esta función") |
| Buttons | Get my credits back / Keep as is | Recuperar mis créditos / Dejarlo así |
| Done (server `message`) | Done. {n} credits are back in your balance. Thank you for trying {names} while we improve it. | Listo. {n} créditos volvieron a tu saldo. Gracias por probar {names} mientras lo mejoramos. |
| Used line on later videos (client, fixed) | One-time refund for an experimental feature used on {date}. | Devolución única por una función experimental usada el {date}. |
| Refusal `not_experimental` | This courtesy is for videos made with a feature marked Experimental, and this video did not use one. | Este gesto es para videos hechos con una función marcada como Experimental, y este video no usó ninguna. |
| Refusal `already_used` | You used your one-time refund for an experimental feature on {date}. From here, videos made with experimental features use credits like any other video. | Usaste tu devolución única por una función experimental el {date}. Desde ahora, los videos hechos con funciones experimentales usan créditos como cualquier otro video. |

## 4. What changed (all behind `experimental_refund_on`, default OFF, no prod value touched)

Backend:
- `common/experimental.py`: `features_of_item`, `feature_name`, `names_text`; `of_item` (the `experimental` tag) now follows the feature list.
- `common/experimental_refund.py`: eligibility from `features_of_item`; the offer carries `features`, `names`, `body`, `confirm_body` in the request language; refusals and "done" name the real features (the `_look_name` Cartoon default is gone); the features are saved on the account record and on the video (`exp_refund_features`); the answer carries `features`.
- `common/i18n.py`: keys `xref.and`, `xref.sheet_body`, `xref.confirm_body` (EN, ES); `xref.not_experimental`, `xref.used`, `xref.used_undated` reworded without Cartoon.
- `common/wallet.py` `refund_video`: refuses when the goodwill mark exists. `video_retry.py` `_clear_attempt`: a retry removes the goodwill fields of the old attempt.
- `get_video.py`, `list_videos.py`: pass the request language to the offer.
- No new resource, no IAM, no stack change.

Web:
- `lib/experimentalRefund.ts`: an offer is parsed only when it names its features (features, names, body, confirm text); no names, no row. The row text and the dialog text are the server's.
- `WatchPage.tsx`: shows the server's body and dialog text, and the server's "done" message. `i18n/app-player.{en,es}.json`: the Cartoon-specific keys are removed or take `{names}`.

Not changed: Android, iOS, templates catalog, engine, anything others are working on.

## 5. Tests

New: `backend/tests/test_experimental_refund_r412.py` (16): the owner's case (Talking head, no experimental feature: no tag, no offer, typed 409 `not_experimental`, preview refused, Spanish); the same video with the person cut-out (offer names Person cut-out, never Cartoon, English and Spanish, refund answer names it); key cut-out only when the knob lists it; a cut-out or second voice that was returned is not "used"; cartoon video names Cartoon; Soften skin, second voice and several together (plural wording, knob taking the label off the second voice); double claim and concurrent claim with a stale read; edit after the refund (a revision) and a second video; no second return through `refund_video`; failure refund first leaves nothing for goodwill; amount equals the charge at `credit_scale` 10 and from the same buckets; welcome credits go back to the welcome bucket; unlimited or tester account (charge 0); knob off; retry clears the old goodwill mark.
Updated: `test_experimental_refund_r277.py` (strings), `frontend/src/lib/experimentalRefund.test.ts`.
Run (recorded with `scripts/record_test_run.py --by refund-audit --label ...`): refund R277 and R412, experimental R275, auto hold R278, wallet, edit refund R333, split refund R346, refund unit R361, ledger R262 (three files), credits scale migration, credit confirm R340, usage API R262, video retry, stage cancel R264, grace R264, i18n, soften R392, dubbing R365, cut-out failsoft R374, edit fields R364, long-video credits, plan price per credit, hardening, cartoon only when asked R319; web vitest for the refund file.
Known failures that are NOT from this change: `test_i18n.py::test_capabilities_handler_spanish_and_english` and `test_experimental_r275.py::test_capabilities_say_which_looks_are_experimental_with_a_calm_line` (the expected capability objects predate `soften`, `lengths.auto` and `cutouts`); web `planFacts`, `catalog share.title` and the two 14 px source rules.

## 6. What the phones need (a separate agent does Android and iOS)

The server now sends in `experimental_refund` (list item and single video), when the knob is on and the video qualifies:
`{"state": "offer", "credits": n, "until": ISO, "features": ["cutout_person"], "names": "Person cut-out", "body": "...", "confirm_body": "..."}` (texts in the request language, taken from the `X-Locale` header the apps already send). Refunded: `{"state": "refunded", "credits", "at", "features"?}`. Answer of the POST: `{"ok", "already", "credits", "at", "features", "message"}`.

Rules for each phone:
1. Show the row ONLY when the offer is present AND `features` is not empty AND `names`, `body` and `confirm_body` are non-empty. Otherwise show nothing (an older server sends none of it, and then no button is the right answer).
2. Row body = `body`; dialog body = `confirm_body`; after success show the POST's `message`. Dialog title stays "Get {n} credits back?" with the offer's credits.
3. Remove these keys and their uses: Android `xref_body`, `xref_confirm_body` and the Cartoon text in `xref_done` (use `%1$s` names or the server message); iOS the same three; change `xref_used` to "One-time refund for an experimental feature used on %1$s." and Spanish "Devolución única por una función experimental usada el %1$s." Keep `xref_title`, `xref_action`, `xref_confirm`, `xref_keep`, `xref_error`.
4. The client tag `experimental` is now true also for a video with the person cut-out, second voice or Soften skin; the phones already read it, nothing to change except not requiring the look to be Cartoon anywhere.
5. Treat 409 `not_experimental` like the other 409s: drop the row, show the server sentence.
6. The Create line (`xref_line`) still says Cartoon; keep it only for the Cartoon look until a second experimental look exists.
7. Keys exposed for naming if a phone prefers local text: ids `cartoon`, `cutout_person`, `cutout_key`, `dub`, `soften` (and any look id) with names Cartoon / Person cut-out / Second voice / Soften skin and Animado / Recorte de la persona / Segunda voz / Suavizar piel; the server list is the authority.

## 7. Open

- Confirm the owner's QA video row (`edit_cutout_mode`, `look.applied`, `charge`) and QA's `credit_scale`; I did not read QA.
- Template Experimental tag: the video row does not store the template id (only the notes of the request), so a template-only flag cannot make a video eligible yet. When the template flag should count, store `template_id` on the row at launch and add `template:<id>` to `features_of_item`.
- Identity claim expiry (730 days), and whether Polish my voice should count as experimental on the server.
- A paid revision before the refund is not examined (the original request decides).
