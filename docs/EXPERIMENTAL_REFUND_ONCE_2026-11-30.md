# Experimental Cartoon: one-time credits back (R277) and "Auto never picks it" (R278), 30 Nov 2026

Status: built and unit-tested on branch `experimental-refund-once` (from `5e22c90b`, the tip of `ccr-3c41ecff-680028`). Not deployed. Spend: USD 0.00 (no model, speech or render call, no AWS write). Builds on R275 (`docs/EXPERIMENTAL_FEATURES_2026-11-30.md`: the knob `experimental_looks`, the `experimental: true` flag, the tag).

Owner words, 30 Nov 2026.

- R277: "Credits back for unhappy experimental results... So only once. We refund experimental results only once. If the customer tries again, we need to show a message... Of course, look for nice words, a nice way to say this. Earn customer trust. Always."
- R278: "If the request explicitly asks for cartoon mode, yes. If not, don't auto pick it, because it is at the moment experimental. Only if the user explicitly asks for it."

---

## R277: the refund

### The rules

A person can get the credits of ONE experimental video back, once for the account, when all of this is true:

1. The knob `experimental_refund_on` is on (default OFF).
2. The video is theirs, FINISHED (`COMPLETE`), and experimental now (the look it got is in `experimental_looks`).
3. It was charged credits (more than 0). Unlimited and staff accounts are charged nothing, so they have nothing to get back.
4. It finished less than `experimental_refund_days` ago (default 14).
5. The account never used the refund, and neither did an earlier account with the same sign-in (see "Once means once").

What happens: the credits that video cost go back to the buckets they came from (plan credits to the plan bucket, bought credits to the bought bucket) in one DynamoDB transaction. The video stays in the library. After that the person is told once ("Done...") and the details of every later experimental video say "One-time Cartoon refund used on {date}."

Only the credits of the video's own charge come back (less anything a late stop kept or a dropped source already returned). Credits of later paid edits are not part of it.

What does not happen: nothing is taken away from any right the law or a store gives. No text says "no refunds". The refund is a courtesy on top.

### Once means once

One transaction writes everything together, so two taps, two devices or a repeat after a lost answer cannot both win:

| Item | Table | Purpose |
|---|---|---|
| `XR#experimental` (`video_id`, `credits`, `at`), conditional put `attribute_not_exists` | wallet table, the person's own partition | the account's one use. Deleted with the account (the whole partition is). |
| `x#` + HMAC(normalised email), `x#` + HMAC(federated id) (conditional put) | free-claims table (`PlansFreeClaimsTable`, same salt, same retention as the free-allowance claims) | a re-created account with the same sign-in cannot get a second refund. Salted hashes only, no account id, no address. |
| bucket updates (`remaining + n`, condition: bucket exists and has not ended) | wallet table | the credits go home |
| ledger return row (reason `experimental_refund`), once-only pointer, rollup on the charge row, day counter | wallet table | R262 usage and receipts |
| `exp_refund_at`, `exp_refund_credits` on the video row, condition: same owner, status `COMPLETE`, not refunded | videos table | the video's own fact. A delete that wins the race makes the whole transaction fail: nothing is refunded for a video that is gone. |

A repeat for the same video answers 200 with the same numbers and `"already": true`. Another video answers 409 `already_used`. Deleting the refunded video does not give the person another try.

If a bucket the video took from has ended meanwhile (a welcome, weekly or plan bucket can end inside the 14 days), that part goes into a `refund` bucket valid 30 days, not the 24 hour make-good of the failure refund (a goodwill refund must not vanish overnight).

### API shape (zero new resources)

The refund is an action on an existing route and function: `POST /users/{user_id}/videos/{video_id}/cancel` (launcher function, which already has the wallet, videos and claims access) with body `{"action": "experimental_refund"}`. Without `action` the route is the old cancel, untouched (a finished video still answers 409 `not_cancellable`). `{"action": "experimental_refund", "preview": true}` answers what would happen and changes nothing.

Answers (all `Cache-Control: no-store`):

| Status | Body | When |
|---|---|---|
| 200 | `{"ok": true, "already": false, "video_id", "credits": 5, "at": ISO, "used": {"at", "credits"}, "message": "Done. 5 credits are back in your balance. Thank you for trying Cartoon while we improve it."}` | refunded now (`already: true` on a repeat) |
| 200 (preview) | `{"ok": true, "available": true, "credits": 5, "until": ISO}` or `{"available": false, "already": true, ...}` | preview |
| 404 `not_found` | | not theirs, or deleted (the same answer, so ids cannot be probed) |
| 409 `experimental_refund_off` | polite sentence | knob off |
| 409 `not_finished`, `not_experimental`, `nothing_to_return`, `window_over`, `already_used`, `try_again` | polite sentence in the request language | see the strings below |

The status the clients need rides on payloads they already load:

- `GET /users/{id}/capabilities`: `experimental.refund = {"days": 14, "used": null | {"at": ISO, "credits": n}}`. The block is ABSENT while the knob is off (the apps then offer and say nothing).
- The video record, in the list item AND the single video: `experimental_refund = {"state": "offer", "credits": n, "until": ISO}` while this video could be refunded (knob on, qualifies, window open), or `{"state": "refunded", "credits": n, "at": ISO}` once it was. Absent otherwise.
- Usage API (R262): the charge row and the receipt carry `goodwill: true` when part of the price came back as a goodwill refund; `returns[].reason` is `experimental_refund`. The video stays counted as made (no `videos -1` on the day counter).

An app offers when ALL agree: the video is `experimental`, `capabilities.experimental.refund` exists with `used` null, and the video says `state: offer`. If the account used it, every experimental video shows the "used" line instead.

Main stack resource count: unchanged (no change to `backend_stack.py` or `plans_feature.py`): QA stays at 483 of 500, prod at 490. The IAM and environment the route needs already exist on the launcher (wallet table read/write, videos table read/write, free-claims table read/write, the deletion key for the HMAC).

### Knobs and how to switch on

```
python backend/scripts/plans_admin.py config set experimental_refund_on true --stage qa     # switch on (default off)
python backend/scripts/plans_admin.py config set experimental_refund_days 14 --stage qa    # the window (1 to 90, default 14)
python backend/scripts/plans_admin.py config set experimental_refund_on false --stage prod # off again: nothing is offered, the route refuses politely
```

Live within about a minute, no deploy, no app release. The offer follows `experimental_looks`: taking Cartoon out of that list ends the courtesy for it too.

### Exact strings

The apps bundle these (the style name follows the app language: Cartoon / Animado); the server's own answers use the same words with the video's own look name. English first.

| Where | English | Spanish |
|---|---|---|
| Details row, title | Not what you hoped for? | ¿No salió como esperabas? |
| Details row, body | Cartoon is still experimental. We will give you the credits for this video back, one time. | Animado todavía es experimental. Te devolvemos los créditos de este video, una sola vez. |
| Details row, action | Get my credits back | Recuperar mis créditos |
| Confirmation, title | Get {n} credits back? (1: Get 1 credit back?) | ¿Recuperar {n} créditos? (1: ¿Recuperar 1 crédito?) |
| Confirmation, body | This is a one-time courtesy for the experimental Cartoon style. Your video stays in your library. After this, Cartoon videos use credits like any other video. | Es un gesto de una sola vez por el estilo Animado, que es experimental. Tu video se queda en tu biblioteca. Después, los videos Animado usan créditos como cualquier otro video. |
| Confirmation, buttons | Get my credits back / Keep as is | Recuperar mis créditos / Dejarlo así |
| After | Done. {n} credits are back in your balance. Thank you for trying Cartoon while we improve it. (1: Done. 1 credit is back in your balance. ...) | Listo. {n} créditos volvieron a tu saldo. Gracias por probar Animado mientras lo mejoramos. (1: Listo. 1 crédito volvió a tu saldo. ...) |
| Details of later experimental videos, where the offer was | One-time Cartoon refund used on {date}. | Devolución única de Animado usada el {date}. |
| Create, under the picker, when Cartoon is chosen after use | You have used your one-time Cartoon refund. From here, Cartoon videos use credits like any other video. We keep improving it. | Ya usaste tu devolución única de Animado. Desde ahora, los videos Animado usan créditos como cualquier otro video. Seguimos mejorándolo. |
| Network or other failure | That did not go through. Please try again. | No se pudo completar. Inténtalo de nuevo. |

Server refusals (request language; `{look}` is the video's look name, `{date}` like "30 Nov 2026" / "30 nov 2026"):

| Code | English | Spanish |
|---|---|---|
| `experimental_refund_off` | Credits back for experimental styles is not available right now. | Ahora mismo no está disponible la devolución de créditos de los estilos experimentales. |
| `not_finished` | This video is not finished yet. | Este video todavía no está terminado. |
| `not_experimental` | This courtesy is for videos made in an experimental style. | Este gesto es para videos hechos en un estilo experimental. |
| `nothing_to_return` | This video did not use credits, so there is nothing to give back. | Este video no usó créditos, así que no hay nada que devolver. |
| `window_over` | You can ask for this within 14 days of a video being ready, and that time has passed for this one. | Puedes pedirlo durante 14 días después de que el video esté listo, y ese tiempo ya pasó para este. |
| `already_used` | You used your one-time Cartoon refund on {date}. From here, Cartoon videos use credits like any other video. | Usaste tu devolución única de Animado el {date}. Desde ahora, los videos Animado usan créditos como cualquier otro video. |
| `already_used` (no date: an earlier account with the same sign-in) | Your one-time Cartoon refund is already used. From here, Cartoon videos use credits like any other video. | Tu devolución única de Animado ya está usada. Desde ahora, los videos Animado usan créditos como cualquier otro video. |
| `try_again` | That did not go through. Please try again. | No se pudo completar. Inténtalo de nuevo. |

How the owner's words were turned into calm ones: "the cost is on you", "we won't refund again" and "you already know the quality" do not appear anywhere (a test checks it in both languages). The message says what is true and what happens next: it was a courtesy, once, and from here Cartoon costs credits like any other video. No dashes as punctuation. The first line of the row was changed from "so your first one is on us" (it could be read as "your first video is free") to a sentence that says what is offered.

### Where it shows

- Web: the Details sheet of the watch page (`WatchPage.tsx`, `lib/experimentalRefund.ts`), one Dialog for the confirmation, a toast for "Done". Create (`Composer.tsx`): a calm line under the pills.
- Android: the Info sheet (`VideoDetailScreen.kt`), one Material 3 AlertDialog, the app's snackbar for "Done"; Create (`CreateScreen.kt`, `RefundUsedLine`).
- iPhone: the Info sheet (`VideoDetailView.swift`), one `confirmationDialog`, the app's info toast; Create (`CreateView.swift`, `RefundUsedLine`).
- The Create line shows the first 3 times Cartoon is chosen on a phone after the refund was used, then stays quiet (the person was told; a counter on the device). No dialog anywhere except the one confirmation of the refund itself.
- Screen readers: the row is one group; the date line is plain text; the confirmation is the platform's own dialog.

### Proposed sentence for the terms, "Experimental features" section (NOT edited in `frontend/src/data/legal/`)

English: "As a courtesy, we give the credits back once per account for a video made with an experimental feature, if you ask within 14 days of the video being ready. This does not limit any right you have under the law or under the terms of the app store you bought from."

Español: "Como cortesía, devolvemos los créditos una vez por cuenta de un video hecho con una función experimental, si lo pides dentro de los 14 días después de que el video esté listo. Esto no limita ningún derecho que tengas por ley ni según las condiciones de la tienda de aplicaciones donde compraste."

(The number of days must follow `experimental_refund_days`.)

### Differences from the lead's design, and decisions

1. Route: the action rides on the cancel route (the brief allowed "an action on an existing video route"). The feedback route was rejected: its function has no wallet, videos or claims access, and giving it that is new infrastructure.
2. "For life": the claim hash is kept `claim_retention_days` (730 days by default), like the free-allowance claims it reuses, not forever. After that a re-created account with the same sign-in could ask again. The account's own record is for life. Decision for the lead: keep (privacy, one retention rule), or write the claim without `ttl`.
3. The window starts from a new stamp, `completed_at`, written when a video FIRST finishes (`finalize_handler`, first render only). Older videos use `last_rendered_at`, then the request time. An edit moves `last_rendered_at`, not `completed_at`.
4. Ledger: no new row type. The refund is a return on the video's charge with its own reason `experimental_refund` (attached to the charge row, listed in `returns`, flagged `goodwill`), written in the same transaction. The day counter keeps the video as made.
5. The strings name Cartoon / Animado. If another look joins `experimental_looks`, the bundled client strings still say Cartoon (the server's answers use the video's own look name). Making them take the look name is a small change per client.
6. The confirmation is the platform's own dialog (Dialog on web, AlertDialog on Android, `confirmationDialog` on iPhone), not a custom bottom sheet.
7. Unlimited and staff accounts: nothing to return, so the offer never shows for their videos.

---

## R278: Auto never picks an experimental look unless the request asks for it

> Superseded for cartoon by R319 (1 Dec 2026, docs/BOARD_SCENES_ANY_VIDEO_R317.md): Auto NEVER picks cartoon, experimental or not, whatever `experimental_looks` holds. Cartoon exists only when the person SELECTED it in the form (R323, same day: never by words, never by the request check's reading; `common/experimental.asked_looks` no longer returns `cartoon`, so cartoon words do not lift its hold). The hold below still applies to any other look listed in the knob, and the whiteboard can still be asked for in words.

### The rule

With the style on Auto, a look listed in `experimental_looks` (cartoon today) is offered to the planner ONLY if the person's own words ask for it. It is data, not a prompt rule: the launcher decides, writes `options["auto_hold"] = ["cartoon"]` into the video's request, and `engine/art_direction.candidates()` leaves the held looks out of the directions Auto may choose from. The planner's instructions (`AUTO_SYSTEM`) are byte for byte what they were (a test pins it); the list it is given is shorter.

"Asks for it" is the one reading the product already has, nothing new: `common/looks.wishes()` (cartoon, cartoons, "dibujos animados", "caricaturas", animated characters, a cartoon presenter, a mascot, animals that explain, "explained by a fox", "con personajes animados", English and Spanish; "no cartoons" wins) plus the request check's own `look` reading (`intake` scope `safety_look`, `common/looks.clean_model_look`). `common/experimental.auto_hold()` combines them.

When nothing changes:

- The person picked a look themselves (`look`, `cast`, `extras`, the older `style`, or a presenter by name): `auto_hold` is not written.
- The knob `experimental_looks` is empty: `auto_hold` is not written; today's behaviour exactly.
- The request asks for cartoon: `auto_hold` is not written; the engine's `asked()` takes the cartoon recipe as before (a serious topic still keeps its real pictures, as before).
- A client cannot send its own `auto_hold` (the launcher removes it first). A "Try again" keeps the stored value, so the same request is made the same way.

Only `cartoon` and `whiteboard` can be held (`auto` is not a look the planner picks; `real` is never held). If whiteboard is ever listed in `experimental_looks`, it is held the same way, and the first-video default sketch look (R196) is no longer chosen for the person.

### Every path where Auto could end in a cartoon scene

| Path | What it does today | Under the rule |
|---|---|---|
| `art_direction.candidates()` -> `choose_auto()` -> recipes `presenter`, `conversation`, `presenter_board` | the ONLY door from Auto into a cartoon video: a presenter character in every scene, two characters talking, a character at a hand-drawn board | held: the three recipes are not offered. A model that names one anyway is not obeyed (not in the list). |
| Cartoon backdrop scenes (`vector_policy.decide`, scenes of type `vector_scene`) | only called from `art_direction.policies` and only for a cartoon recipe (`style` forced to cartoon) | follows the recipe: no cartoon recipe, no backdrops |
| Presenter characters (`presenter_policy.Policy(True ...)`) | built only for a cartoon recipe | follows the recipe |
| The hand-drawn board beside characters (`_board`) | part of `presenter_board` and `conversation_board` | follows the recipe |
| Mixed videos (some scenes cartoon, some real) | cannot happen: ONE look per video, and `art_direction.enforce` converts any scene outside the look (a `vector_scene` or `presenter` in a footage or whiteboard video becomes the look's own scene with the same narration) | unchanged and consistent |
| Animated and 3D moving backgrounds (`BG_ANIMATED`, `BG_LOOPS`, `background_wish`) | procedural backgrounds behind text scenes, offered for footage only; not the cartoon look | not affected: they are not cartoon scenes |
| Characters that speak different languages (`polyglot`) | the request itself asks for characters; `shape_options` sets the cartoon look | treated as asked (an explicit request), unchanged |
| First-video sketch look and the one-tap second video (R196) | whiteboard and real, never cartoon (unless the person's own `style` in the follow-up body) | not cartoon; whiteboard guarded if it were ever experimental |
| Decks, long-video summaries, edits | footage, or no look decision at all (edits keep the plan's look) | not affected |
| `presenter_policy.decide`, `whiteboard_policy.decide`, `vector_policy.decide` as stand-alone Auto deciders | no caller other than `art_direction` (grep) | not reachable |

### What Auto gives instead

Before: `kids-family` gets `footage, whiteboard, presenter, conversation, presenter_board`; `funny-light` and `tutorial-howto` and `coding-tutorial` also get presenter recipes (`AUTO_SKILLS` of the presenter policy: kids-family, funny-light, tutorial-howto, coding-tutorial).
After, request does not ask for cartoon: `kids-family` gets `footage, whiteboard` (a drawn board video or real pictures, the director decides); `tutorial-howto` gets `footage, whiteboard`; `coding-tutorial` and `funny-light` get `footage` (one candidate: no model call, a plain coherent video). So a kids' story with no word about cartoon now becomes a whiteboard or real-pictures video, not characters. A topic that never offered cartoon is untouched (`explainer-education` stays `footage, whiteboard`).

The owner decides whether that is what he wants for children's content. The way to get cartoon back for those topics without a deploy is to take it out of the experimental list (`experimental_looks ""`), which also removes the label and the refund offer for it.

### Where it is in the code

- `common/experimental.py`: `asked_looks()`, `chose()`, `auto_hold()`.
- `sf_launcher.py`: after the request check, `options["auto_hold"]` (never from the body).
- `engine/handlers/plan_handler.py`: passes `auto_hold` to the planner options. `engine/art_direction.py`: `_without_held()` inside `candidates()`.
- `common/first_video.py`: the default sketch look is skipped when that look is experimental.
- No planner prompt, no IAM, no new function.

---

## Tests

Backend (fake AWS, no model, nothing paid):

- `backend/tests/test_experimental_refund_r277.py` (27): plan plus bought credits come back to their own buckets; a double tap; a second video refused; two devices at once (the transaction's condition, with a stale read); refund then delete; a delete before the refund; a delete that wins the race; a video that cost 0 and keeps the offer for another; a late stop that kept part; a part already returned for a dropped source; the knob off (route, record fields, capabilities) and the default; outside the window and the knob moving it; a look that is not experimental and a look added to the knob; another person's video (404, preview 404, path 403); not finished; already refunded by a failure; an ended bucket replaced by a 30 day bucket; a re-created account with the same sign-in (dots and plus tag do not make a new person; hashes only); capabilities and the single video answer follow the refund; preview; the ordinary cancel untouched; the ledger (one return row of its own reason, the video stays counted, a repeat writes no second row); the usage views say goodwill; the strings (no blame, no dashes, both languages).
- `backend/tests/test_auto_hold_r278.py` (38): asks cartoon -> offered (10 requests, English and Spanish); does not ask -> held (8); the request check's own reading with a fake check; empty knob -> today's list; explicit choices change nothing; only listed looks held; a broken knob read never holds or raises; the candidate lists per topic; the hold is data (the system prompt is unchanged, a model that insists on a held recipe is not obeyed); one candidate -> no model call and no cartoon; an engine-side choice survives a stray hold; junk hold ignored; through `engine/v3/small.art_direction`; the first-video guard; the launcher stamps, omits and cannot be spoofed, and stores it for "Try again".
- Updated: `test_hardening.py` (the launcher's payload now carries `auto_hold` for a request that does not ask for cartoon), `test_i18n.py` (the `xref.` prefix is tested in the R277 file).
- Web `frontend/src/lib/experimentalRefund.test.ts`. Android `ExperimentalRefundTest.kt` and two tests in `AppViewModelTest.kt`. iPhone `ExperimentalRefundTests.swift`; `scripts/check_strings.py` and `check_literals.py`; the app target builds for the simulator.
- Records in `test-evidence/` (run through `scripts/record_test_run.py --by r277-agent`).

## Not verified

- Nothing was run against QA or any real account: no real transaction on real DynamoDB. The transaction (`TransactWriteItems` across the wallet, videos and free-claims tables) is exercised by moto, which implements the conditions but not the throughput or the 100-item limit (a refund uses about 8 items). IAM was reasoned from the existing launcher policy (`wallet_table`, `videos_table`, `rw_claims`, `read_key`), not synthesised for this change (no CDK file changed).
- No screenshot of the row, the confirmation or the Create line on any device or browser. No VoiceOver, TalkBack or screen reader pass, no contrast measurement (the row reuses each client's body text, secondary text and tonal button). The iPhone and Android confirmation dialogs were compiled, not run.
- The web Details row and dialog have no render test (the watch page has none); the rule, the parsing and the words are tested as pure code. Android and iPhone views are compiled and covered by rule tests only.
- Credit scale: the refund adds the stored breakdown (`charge`) as is, like the existing failure refund. While `credit_scale` is 1 (today) this is exact; across a scale migration an old charge would need the same conversion the failure refund would need.
- Auto: the effect on real planner output (what a kids' topic looks like now) was not seen; tested only as the list the planner is offered. The request check's live reading of a cartoon wish was not exercised (a fake check was used).
- Not deployed, so none of the clients has seen a real `experimental_refund` or `refund` block.
- Pre-existing failures seen and not caused here: `tests/test_plans.py::test_photos_per_video_follow_the_plan` and `::test_an_unlimited_account_is_held_only_by_the_technical_maximum` (fail on the base commit too).
