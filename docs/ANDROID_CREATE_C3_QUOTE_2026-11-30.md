# Android Create: the server quote and eager uploads (R249, slices A and C3, 30 Nov 2026)

**Status: BUILT NOT RELEASED.** Branch `android-create-c3-quote` (from `0ab95a7b`, the merge of R248). No backend change, no deploy, no bundle, **spend USD 0.00** (one throwaway QA user to read the quote route, no video created, deleted afterwards; one headless emulator `pi35`, shut down after). Specs followed: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (3.6, 3.9 to 3.12, 3.14 to 3.16, 4, 7), `docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md`, `docs/ONE_FLOW_S0_2026-11-30.md`; builds on `docs/ANDROID_CREATE_C0C2_2026-11-30.md`.

Owner's rule that rules this slice: ONE flow, no questions, no warnings, uploads start by themselves, one price, one time estimate.

## 1. What was built

### A. The quote (works with `pricing_model` v1 today and v2 / x10 later, with no new build)

| Piece | Where | What it does |
|---|---|---|
| Contract | `core/Quote.kt` | `PricingCaps` (`capabilities.pricing`), `QuoteResult` (credits, balance, enough, eta high/low, capacity, limits, issues, token), `QuoteInputs` (the request body). Capabilities carry `quote` and `pricing`. |
| State machine | `core/QuoteController.kt` | Debounce 400 ms after the LAST change; a new question cancels the one in flight; an answer to an old question is never shown; the last good answer stays while the next is on its way; a failure is "failed" (no retry loop; `refresh()` asks again at once). 6 JVM tests of the machine, 14 of the rules and the calls. |
| Rules | `core/Quote.kt` `QuoteRules` | ONE price (server, else the phone's own), `enough` from the server's answer, the time line from `eta.high`, the fit line, the plan limit line, the credits words that follow `credit_scale`. All pure. |
| Wiring | `ui/ComposerViewModel.kt` | `snapshotFlow` over the inputs (length, resolution, look, My media ids, ready clips, declared photos and video lengths); `price`, `quoteToken`, `fit`, `limit`, `priceNotice`. |
| Screen | `ui/CreateScreen.kt` | The number on **Create** and its "Ready, costs N credits" state; "..." while the first price of a server that needs the quote is coming; **Get credits** when the balance cannot pay (spec 3.11); the time line; ONE calm line (a surface card, text colour, one action) for: the price that changed, a price that cannot be had, a plan limit, what does not fit. |
| Create | `core/Api.kt`, `GenerateBody.kt`, `CreateQueue.kt`, `AppViewModel.kt` | `price_token` is sent with Create and kept in the saved request; **409 `price_changed`** is `ApiError.PriceChanged`: while Create is still held on screen it is shown in place ("The price is now 8 credits. Tap Create to go on."), the quote is refreshed and the next tap goes; after Create let go it ends the card as "Edit and send again". |
| Result | `core/Models.kt`, `ui/VideoDetailScreen.kt` | A COMPLETE video with `left_out_line` shows the server's line once, quiet, under the title (spec 3.14). `left_out {count}` is read too. |

How the screen decides (one place, `QuoteRules.price`):

* `capabilities.quote` false (older server): the phone's own number, exactly as before. Nothing in A is used.
* quote on, answer current: the server's `credits`; `enough`, `balance` from the same answer.
* quote on, first answer on its way: `pricing.quote_required` false shows the phone's number (v1: the same number, no flicker); true shows "...".
* quote failed: false falls back to the phone's number **silently**; true shows the honest retry line ("We couldn't get the price." + Try again) and Create waits. A failure with an old answer on screen never shows the old number.
* Create never sends a token of a price that is being refreshed or failed (the server then simply charges the price at that moment, as for a released app).

**Declared counts.** Everything on the phone that is not a server id yet goes in `declared {photos, videos:[seconds]}`: all phone photos (uploaded or not: the count is what the price needs) and phone videos still on their way (each at most `used_seconds`, an unknown length counts as `used_seconds`). My media items go by id in `library_media` exactly as Create sends them; ready clips by id in `video_assets`.

### B. C3 eager uploads

| Piece | Where | What it does |
|---|---|---|
| Queue | `core/PhotoUploads.kt` | A prepared JPEG is a **file** of the draft (`files/create_draft/`), never a byte array held for the draft. The queue reads one file only when its upload starts: **three at a time, in the order attached**, three tries (a lost connection is no try), Try again, removal cancels and deletes the file, `take()` hands photos to a Create with the ids already got. Per-photo state: Queued, Waiting(Wi-Fi or connection), Uploading, Done, Failed. 15 JVM tests. |
| Journal | `FilePhotoJournal` | One JSON file beside the photos (atomic write, debounced): after a kill the draft photos come back in their old order; photos with a fresh id are Done, the rest go up again. An id older than 36 h is not trusted (see contract finding 1). Files nobody remembers are removed at start. The draft belongs to the account that made it: another account never finds it, never sends it, and its files are removed. |
| Network rule | `core/UploadGate.kt`, `data/NetworkMonitor.kt` | ONE object for photos, phone clips, saved Create requests and My media videos. Offline: "Waiting for connection", resumes by itself. Metered (mobile data): **more than 100 MB still to send in total waits for Wi-Fi**, quiet "Waiting for Wi-Fi" and one tap **Use mobile data** (this session, for what is queued, forgotten when nothing is left); smaller just goes. Photos still being prepared count 0.8 MB each, so a big pick is held from its first photo. Settings row "Uploads on mobile data" (Wait for Wi-Fi for big files / Always upload). No modal, no sheet, no toast anywhere. |
| Strip, grid, status | `core/CreateAttach.kt`, `ui/AttachUi.kt` | Tile states: bar while it goes (a photo has no honest percent: a full still bar and "uploading" for TalkBack), dimmed hourglass in line, Wi-Fi-off / cloud-off mark when held, red ring and "!" on failure (tap = Try again). One status ("Uploading 61%", "Waiting for Wi-Fi", "Waiting for connection", "N didn't upload", in that priority: the one with a button first) and one trailing action (Use mobile data, Try again, Trim). The grid sheet shows the same Wi-Fi line with its tap. |
| Create while uploading | `core/CreateQueue.kt`, `ui/AppViewModel.kt` | Create does not wait for photos. The request copies the draft files (streamed, never read into memory), keeps the id of every photo already up, sends only the rest, and shows on Videos as "Uploading k of n" first. If the rest is a lot on mobile data the card says **Waiting for Wi-Fi** with **Use mobile data** and Remove. The draft's files are deleted only after the request has saved its own copies (a refused Create leaves the draft whole). |
| My media | `data/RawVideoController.kt`, `ui/MediaVideosUi.kt` | The last upload question of the app is gone: `RawOfferSheet`, `RawOfferHost`, `RawOffer`, `RawAdvice`, `RawVideoRules.CONFIRM_BYTES` and all `mvid_offer_*` strings (en + es). A pick uploads by itself; on mobile data more than 100 MB waits for Wi-Fi (the existing tile line "Waiting for Wi-Fi") with the same **Use mobile data**. |
| Memory | | 500 photos: before, 100 to 500 MB of prepared JPEGs in RAM; now at most three files are read at a time (about 3 to 6 MB), plus a 192 px preview per photo (about 70 KB: about 35 MB at 500; not hidden: this is the only per-photo memory). |

### C. Leftovers of R245

* **Strip in true attach order** across photos, My media items and videos: one counter (`attachSeq`) taken in the picker's own order BEFORE the two paths split a pick; `CreateAttach.inAttachOrder`. (R245 deviation 1 closed.)
* A photo tile in the strip opens the **grid sheet scrolled to that photo** (R245 deviation 3: no separate viewer was built; the grid is the viewer).

## 2. The server contract as read, and what QA really answers

`scripts/r249_quote_probe.py` (free, no video): a throwaway Cognito user, `capabilities` and five quotes, 66 checks of every field this client reads; **all 66 pass against QA** (recorded `r249-qa-quote-probe`, artifact `quote_probe.json`). Findings to know (none needed a workaround; nothing was silently bent):

| # | Finding | Effect |
|---|---|---|
| 1 | **Unused uploads expire after 2 days, not 7**: `backend_stack.py` has the S3 lifecycle rule `expire-orphan-uploads` (prefix `uploads/`, 2 days); the spec (3.6) and R240 say 7. | A draft id is trusted for 36 hours; an older one is sent again. If the server keeps 7 days, raise `PhotoUploadQueue.STALE_MILLIS`. |
| 2 | **No delete call for an uploaded photo** (`POST uploads` is the only route). | Removing a photo deletes the local file and cancels the upload; a photo already up stays on the server until the 2-day rule removes it. Each slot also counts against `UPLOAD_PHOTOS_PER_DAY` (2,500 per UTC day): photos removed or sent again use quota. |
| 3 | `issues[]` carries **one** issue (the first the plan check meets: length before photos), not all. | One calm line, as designed. A request that breaks two plan limits shows the second after the first is fixed. |
| 4 | `capacity.suggested_minutes` is `null` when the plan's longest length is shorter than the smallest length that fits (Free: 97 attachments at 30 s). | The fit line shows without its button (the line is still true). |
| 5 | `capacity` ignores the plan's item cap (`limits.max_total`); both can be true at once. | One extra line at a time: the limit first. |
| 6 | `can_upgrade` is `false` on QA (purchases are not live). | "See plans" shows only where the server says it can be followed. |
| 7 | The server's own `plan_photos` message reads "photos and videos together ... Pro lets you use up to 200". | The app uses its own words (spec 3.11: "Your Free plan allows 30 in one video.") from `issue.limit.photos_per_video` and `plan`. |
| 8 | QA's Free plan makes videos up to 0:45 (the docs say 30 s). | None (read from the quote). |
| 9 | Not exercised live: Create with a token and the 409 (no video may be created, USD 0). | Covered by the contract text, the server code read (`price_for_create`) and JVM + emulator tests with the fake server; the first QA run of S4 should look at one. |

## 3. Deviations from the spec, and why

| # | Spec | Built | Why |
|---|---|---|---|
| 1 | Create before uploads end, for every kind of item | For **photos** (and a waiting-for-Wi-Fi request) yes. A phone **video** still has to be ready before Create (the existing gate says so) | A clip's upload and the server's preparation live in the composer's `ClipController`, in its ViewModel scope; handing them to the saved request needs the clip pipeline in the app scope (a runner that also waits for a clip to be ready). Not a rewrite for this slice; the first thing C3b should do. The owner's 75 photos + 22 videos case therefore still waits for the 22 clips; the 75 photos do not. |
| 2 | Uploads resume after a kill "from the last part" | A killed app finds its **photos** again and sends the rest; no foreground service: while the app is not running nothing goes up (the saved Create request does, through WorkManager, as before) | `PhotoUploader` sends a photo in one POST (no parts); a service is C4/C5 and needs the notification copy. |
| 3 | Estimate hidden under 3 min | Shown also with nothing attached (the server sends one for every video) | Spec 3.9: "Time = one line above the chips"; the rounding table is unchanged. |
| 4 | Fit line only for a length the person chose (not Auto) | Shown for any length | The length chip has no Auto yet (R245 deviation 8). It is one line, never blocks Create. |
| 5 | Wi-Fi hold counts everything to send | Photos still being prepared count 0.8 MB each; clips count once cut; a request counts its files without an id | Sizes are not known earlier. |
| 6 | "Skip them" after Create | Not built | C4 (the card detail). |

## 4. Credits words that changed or stay

Changed (all on Create, Options and the Summary sheet):

* `CreditsExplainer` / Create's cost sheet ("How credits work"): follows `pricing`: today's sentence (v1, scale 1), the same with the scale (`cx_cost_minute`, `cx_cost_example`: "10 credits make up to 1 minute of video, rounded up."), or one sentence for v2 (`cx_cost_v2`: the price shows on Create and depends on the length and what is attached). The 4K line is hidden for v2.
* The length menu's per-length number: the phone's number times `credit_scale` for v1; for v2 with something attached no number (the one price is on Create); plain v2 equals v1.
* Not enough credits: `composer_needs_credits` ("Needs N credits, you have M") is replaced by the spec's `cx_need_credits` ("You need N credits and have M.") and the only fix is Create becoming **Get credits**, when the price is the server's (a shorter length's phone price would be wrong).
* The Summary sheet's Create price is the same ONE price.
* Deleted: `options_cost_note`, `options_cost_note_balance` ("Each started minute costs 1 credit."): unused, and wrong after the flip.

Left alone, listed so the flip owner can find them (wallet and marketing, not Create): `wallet_pricing_note`, `wallet_how_short`, `wallet_cost_minute`, `wallet_cost_example`, `wallet_cost_4k` (wallet screen), `lib_first_sub` ("About 30 seconds, 1 credit."), `Lengths.credits` and `CreateOptions.credits` (the fallback rule, comment says it), the store listing text.

## 5. Tests

* JVM, new: `QuoteTest` 20, `PhotoUploadQueueTest` 15, `CreateQueueEagerTest` 8. Changed: `CreateAttachTest` (status percent is the share of the phone's items that are up), `RawLargeVideosTest` (the add sheet is gone: its tests replaced by the shared rule), `StringsGuardTest` (no `mvid_offer_*`).
* Full `:app:testDebugUnitTest`: **892 tests, 0 failed** (base 850; +42: `QuoteTest` 20, `PhotoUploadQueueTest` 15, `CreateQueueEagerTest` 8, minus the tests of the deleted add sheet, plus the rewritten ones). Recorded as `android-unit-full`.
* `:app:compileDebugKotlin`, `:app:compileReleaseKotlin`, `:app:compileDebugAndroidTestKotlin`: green (recorded `android-compile-debug-release-androidtest`).
* Instrumented (emulator `pi35`, fake server `fake_quote`, `fake_upload`, `fake_net`, `fake_price_changed`, `fake_leftout`, no account, no network): `CreateQuoteUiTest` 11 tests pass (dark; `captures` is the screenshot taker) and R245's `CreateOneFlowUiTest` 6 still pass: price and time line, the fit line with "Use 5 min" and its disappearance, an older server keeps the phone's hint, the plan limit line, waiting for Wi-Fi with one tap and no dialog, waiting for connection and recovery, "3 didn't upload" with Try again, Create while uploads run and the card waiting for Wi-Fi, the 409 line in place and the next tap going through, the left-out line once. `captures` in light, 200% text and Spanish.
* QA probe against the real route: 66 of 66 checks.

## 6. Screenshots (`docs/media/r249/`, emulator, each under 300 KB) against the mockups

| Shot | Mockup | Matches / differs |
|---|---|---|
| `r249_01_price_time_dark` | 02 | Matches: price on Create from the quote (3), one time line "Takes about 8 min. You can leave the app." (eta high 450 s), no price line. Differs: the strip of 40 photos is 64 dp tiles (as R245). |
| `r249_02_fit_use_dark`, `_02b_..._light`, `_02c_..._text200_dark` | 10 | Matches: ONE calm surface card "That's a lot for 2 min. Some won't make it in." with one tonal button "Use 5 min" on its end, time line under it, never red or yellow. At 200% the button drops under the words and the dock stays. Differs: the text wraps by width (the mock puts a line break after the first sentence); the server suggests 5 min here (the mock's 6 is the mock's own number). |
| `r249_03_plan_limit_dark` | (spec 3.11) | "Your Free plan allows 30 in one video." with "See plans". |
| `r249_04_waiting_wifi_dark`, `_04b_..._light`, `_04c_..._es_dark` | 12 | Matches: Wi-Fi-off mark on the held tiles, "· Waiting for Wi-Fi" after the counter, "Use mobile data" at the end, no dialog. Differs: the first tile is up already (it started before the rest were counted in this synthetic test; the real flow counts the preparing photos from the first one). |
| `r249_05_waiting_connection_dark` | (spec 3.15) | "Waiting for connection", nothing to tap. |
| `r249_06_upload_failed_dark`, `_06b_..._light`, `_06c_..._text200_dark` | 11 | Matches: red ring and "!" on the three tiles, "· 3 didn't upload" and "Try again" in the one row. |
| `r249_07_pending_wifi_dark` | 12 (card) | The request on Videos at once: "Waiting for Wi-Fi", "Use mobile data" and Remove. The cards under it are the fake server's own canned videos. |
| `r249_08_price_changed_dark` | (spec 3.12) | Create stayed, one calm line "The price is now 8 credits. Tap Create to go on.", the button shows 8, no dialog. |
| `r249_09_left_out_line_dark` | (spec 3.14) | The server's line once, quiet, under the title. |

## 7. Acceptance (spec section 7), re-marked

| # | Item | Result |
|---|---|---|
| 12 | Per-item state in strip and grid; tapping a failed tile retries | **pass**, now with Wi-Fi and connection marks (was: not yet) |
| 13 | One status plus one action; no warning cards | pass |
| 15 | No upload confirmation, Create and My media | **pass** (the My media add sheet and its strings are gone) |
| 16 | Uploads start when attached | **pass for photos** (and phone videos, as before) |
| 17 | Metered and Wi-Fi hold, "Use mobile data", no modal | **pass** (photos, clips, saved requests, My media videos; threshold 100 MB; Settings row) |
| 18 | Create before uploads end, Videos row at once with "Uploading" first | **pass for photos**; phone videos still wait for ready (deviation 1) |
| 19 | Kill and resume | **partial**: photos come back and continue when the app runs; no background service for them (deviation 2) |
| 20 | Discard or remove cancels the upload and deletes the copy | pass for the local file and clips; the server copy of a photo has no delete call (finding 2) |
| 21 | One price, one time line | **pass** with the quote |
| 22 | Time line rounding, "You can leave the app." | pass (now fed by `eta.high`) |
| 24 | One calm line with "Use N min" | **pass** (from `capacity`; any length, deviation 4) |
| 30 | "You need N credits and have M." and Get credits | **pass** (with the server's price) |
| 31 | `left_out_line` shown once | **pass** ("What we used" sheet and "Make it longer": C4) |
| 32 | 48 dp, TalkBack labels, polite announcements | pass by construction: new lines are polite live regions, tiles say "waiting for Wi-Fi" / "uploading"; no TalkBack run |
| 33 | 200% text | pass (screenshots) |
| 3 | No "summary" string | pass (guard test) |
| 27 to 29 | Videos row phases, notifications, failure lines | not yet (C4); the pending card has the first phase |

## 8. Known gaps and notes for the next slices

* **C3b (small, first)**: move `ClipController`'s pipeline to the app scope so a Create can hand over clips still uploading or being prepared (the runner waits for each to be ready); then "Create before uploads end" is true for the owner's 75 + 22. Add a WorkManager upload for the draft's photos if the app should keep sending while it is closed (a foreground service of type dataSync, notification `cx.notify.up`).
* **C4**: the pending card has "Uploading k of n" and "Waiting for Wi-Fi"; phases, the 30-minute "Your video is waiting for Wi-Fi" notification, "Skip them", "What we used" and "Make it longer" are not built. `QueuedCreate.waitingWifi` and `PendingVideo.State.WaitingWifi` are the hooks; `UploadGate.totalLeft()` is the byte count for "3.4 GB · about 6 min left".
* A photo's upload has no percent (one POST): if progress per photo matters, `PhotoUploader.post` needs a counting request body.
* The first 100 MB of a pick on mobile data: the preparing photos are counted at an estimate; a pick whose real JPEGs are much smaller than 0.8 MB is held a little longer than needed.

### For the iOS and web agents (what they can copy)

* The quote rules are in `core/Quote.kt` and `QuoteTest.kt` as pure functions: `price` (server number, else local, "..." and the retry line only when `quote_required`), `enough`, `fit` (shown only when `capacity.would_leave_out > 0`, button from `suggested_minutes` when the plan makes it), `limit` (plan items in the spec's words, other issues in the server's, then the balance), `etaSeconds` = `eta.high`. The state machine is 40 lines (`QuoteController`): debounce 400 ms after the last change, cancel the stale request, keep the last good answer, one `refresh()` for the retry and after a 409.
* Request shape: `target_minutes`, `resolution`, `style` (only a style wish, not a chosen look), My media ids, ready clip ids, and `declared {photos, videos:[seconds]}` for everything else; send `price_token` with Create only when the quote is current; a 409 `price_changed {credits}` is shown in place and the next tap sends the refreshed token.
* The network rule (`UploadGate`): offline = wait; metered and more than 100 MB left in total = wait for Wi-Fi unless the person tapped Use mobile data this session or chose Always; forget the tap when nothing is left. The queue (`PhotoUploadQueue`): FIFO, three at a time, three tries that a lost connection does not count, ids older than 36 h not trusted. The web cannot do the Wi-Fi part (no reliable signal, as the spec says).
