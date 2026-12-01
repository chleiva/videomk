# R340: no credits before the review, a confirmation after it

Owner rule (1 Dec 2026): never guess the credits of a video before it has been reviewed. "This will cost 1 credit" followed by "it is 6" is a bad experience, and the `409 price_changed` that followed even showed up as "Didn't finish" in the Videos list.
So: **Create shows no number.** The credits come from the first review. When the review is done and the credits are known, if the person is still on the screen, a calm bar says **"This video will use 9 credits"**, drains for 5 seconds, and the video starts by itself. They can Cancel (nothing charged) or Start now. **The only reason work stops is not enough credits.** Nobody has to reply.

All user-facing money words are "credits". Never "price" or "cost" in copy.

Status of this run: the **backend contract and the web are built** (branch `r340-credit-confirm`). **iOS and Android are specified below, not written.**

---------------------------------------------------------------------------------------------------

## 1. The flow

```
 form ──tap Create──▶ reviewing ──review done──▶ confirm (5 s) ──timer / Start now──▶ submitting ──202──▶ Videos
   ▲                    │  │                       │   │
   │                    │  └─ questions ──answers──┘   └─ Cancel ──▶ form (words and media intact, nothing charged)
   │                    ├─ blocked / not supported ──▶ stop panel (as today)
   │                    ├─ needs_credits ──▶ short ("You need 9 credits and have 4", top-up, Edit request)
   │                    └─ review slow / failed ──▶ goes on without a number (see 3.6)
   └──────────────── 409 price_changed ◀── submitting: review again silently, show the new number in the same confirmation
```

Order with the other work: **ask (r338) -> answers -> review -> credits confirmation -> start.** The questions come first; the confirmation only appears after the last answer, from the review of the final request.

What the person sees, in order:

1. They tap **Create** (no number on it). The composer bar becomes the existing capsule "Checking your request..." with Cancel.
2. The review finishes. The capsule is replaced, in the same place, by the confirmation card.
3. Five seconds later the card gives way to the existing "Starting your video..." capsule, and the Videos screen opens as today.

---------------------------------------------------------------------------------------------------

## 2. Where credits show (and where they do not)

| Place | Before the review | After the review |
|---|---|---|
| Create button | **no number** (word "Create" only; web also drops the bolt) | n/a |
| Length / Auto menu rows | no credits (decks keep their own known number) | n/a |
| Line under the composer ("2 credits, you have 11", "price is now...") | **removed** | n/a |
| Low balance caption | "N credits left" only when the balance is 2 or less (a fact about the wallet, not about this video) | same |
| Confirmation card | n/a | "This video will use N credits" (+ breakdown line when extra scenes apply) |
| Videos list / video details | n/a | "Uses N credits" small line only on a video that exists (after the charge), as today |
| Wallet balance chip (header/rail) | stays | stays |

Extra scenes (R333): when the review's route adds the director's extra scenes, the card adds one quiet line: **"7 + 2 for extra scenes. Refunded if none are needed."** (the server says `refund_if_none`). The big number is always the total.

---------------------------------------------------------------------------------------------------

## 3. States (exact)

### 3.1 Reviewing
Existing capsule: spinner, "Checking your request...", **Cancel**. Cancel returns to the form untouched (a stale answer is dropped: `checkRun`). Announce once (VoiceOver/TalkBack/`role=status`): "Checking your request".

### 3.2 Confirm
Card in the composer bar's slot, not a dialog. Contents, top to bottom:
- Title (one line, 19 px semibold, tabular numbers): **This video will use 9 credits** (the number settles in once: 280 ms fade + scale 0.94 to 1).
- Optional line: extra scenes breakdown (3 lines at most on a phone).
- Sub line (secondary text, tabular): **Starts in 5 s** (whole seconds, rounded up; never "0 s" while running). While paused: **Paused**.
- Bar: 4 px, full width, gradient `--gradient-start -> --gradient-end` on `--surface-3`, **drains left to right, linear**, updates every 100 ms with a 120 ms linear transition so it looks continuous. No spinner, no bounce, no layout jump (the card has a fixed structure; only the bar width and one number change).
- Actions: **Cancel** (outline), **Pause** (quiet text, left), **Start now** (primary). 44 px targets.

The form above is locked (inert) while the card shows, so the request cannot change under a number that was just computed.

### 3.3 Cancelled
Cancel, Escape (web), back gesture (Android predictive back / iOS swipe-back of the sheet) -> the form returns with the words, the pictures and the videos exactly as they were. Nothing was charged and nothing was started. Focus goes to the prompt. One light haptic. No toast.

### 3.4 Not enough credits (`short`)
Decided **by the review, before any work**. The card is replaced by: **"You need 9 credits and have 4"** + "Nothing was started and nothing was used. Your request is kept." + **Get credits** (primary, to the credits/top-up screen) + **Edit request** (back to the form). No countdown. Warning container tint (not red: it is not an error). Unlimited accounts are never stopped.

### 3.5 Offline / slow review
The review call has an 8 s limit (existing). If it does not answer (offline, timeout, error) the app does what it always did: goes on **without a number** (Create accepts a request without a token and charges the price at that moment; the wallet still protects the balance). No error, no confirmation. (A confirmation needs a real number; showing a made-up one is exactly what we removed.) The person sees "Starting your video..." directly. If Create itself then answers `needs credits` (402) the existing refusal text with the top-up link appears on the form.

### 3.6 Review failed
Same as 3.5. A blocked or unsupported request is a normal answer (stop panel), not a failure.

### 3.7 App backgrounded or closed while the countdown runs
The work **starts right away, without the wait** (never lose the video; nobody is watching a countdown). Web: `visibilitychange` to hidden and `pagehide` start it. iOS/Android: on scene `inactive`/`background` (or `onStop`) the countdown completes immediately and the request is handed to the queue. If the person comes back, the Videos screen shows the video making. The charge happens at start, exactly like a normal Create; there is no "pending confirmation" state to resume. If the process is killed before the call goes out, the saved request (existing queue) sends it on next launch with the review's token; if that token has expired the queue re-reviews silently (section 5.4).

### 3.8 409 `price_changed` (token expired or inconsistent)
Rare now. Nothing was charged and **no row exists**. The app reviews again by itself (same words, same answers), and shows the **new number in the same confirmation** (a new 5 s countdown with the new number; the title announcement carries the new credits). At most 2 silent re-reviews per tap, then the generic "could not start" line on the form. **Never a "Didn't finish" item.**

---------------------------------------------------------------------------------------------------

## 4. Timings, motion, accessibility

| Item | Value |
|---|---|
| Countdown | **5 s** by default (`CONFIRM_SECONDS`). 10 s was rejected: a long wait before every video is the very thing we are avoiding. Enough to read one line and reach Cancel. |
| Tick | 100 ms (bar), real elapsed time (a throttled timer cannot make it late) |
| Entrance | 280 ms ease-out (fade + 6 px rise); number settles once |
| Reduced motion | no bar at all, no entrance, no settle; fade <= 120 ms; the sub line counts **"Starts in 5 s", "4 s"...** once per second |
| Screen reader running | the credits are announced **once** (polite status), plus one sentence: "It starts by itself in N seconds. Move to a button to pause." The ticking text is hidden from AT (no chatter). **Mobile: with VoiceOver/TalkBack on, the countdown is 10 s** (`confirmSeconds(assistive: true)`). |
| Not a timing trap (WCAG 2.2.1 Timing Adjustable, 2.2.2 Pause) | three ways out: **Cancel**, **Start now** (no wait), **Pause** (until Resume). Web: moving keyboard focus into the card **pauses automatically**; it resumes when focus leaves (unless Pause was pressed). |
| Keyboard (web) | Tab order: Cancel, Pause, Start now. Escape = Cancel. Focus is **not** moved on arrival (no focus trap, not a modal) |
| Dynamic type / zoom | 17-19 px title scales with Dynamic Type / rem; the card wraps; the actions stack to a 2-column grid under 30 rem with Pause on its own row |
| Contrast | text on `--surface-2`: primary text 15.9:1, secondary 5.0:1 (tokens.test.ts computes every pair); the bar is decorative (the number is the information) |
| Haptics (mobile) | appear: none (silent, not disruptive). Start now / timer start: `.send` (the same one Create uses). Cancel: `.selection`. short: `.warning` once. |
| Sound | none |

---------------------------------------------------------------------------------------------------

## 5. Copy (English / Spanish)

| Key (web) | English | Spanish |
|---|---|---|
| `create.confirm_title` | This video will use {n, plural, one {# credit} other {# credits}} | Este video usará {n, plural, one {# crédito} other {# créditos}} |
| `create.confirm_starts_in` | Starts in {n} s | Empieza en {n} s |
| `create.confirm_paused` | Paused | En pausa |
| `create.confirm_sr_hint` | It starts by itself in {n} seconds. Move to a button to pause. | Empieza solo en {n} segundos. Ve a un botón para pausar. |
| `create.confirm_extra` | {base} + {extra} for extra scenes. | {base} + {extra} por escenas extra. |
| `create.confirm_extra_refund` | Refunded if none are needed. | Se devuelven si no hacen falta. |
| `create.confirm_cancel` | Cancel | Cancelar |
| `create.confirm_pause` / `_resume` | Pause / Resume | Pausa / Seguir |
| `create.confirm_start_now` | Start now | Empezar ya |
| `create.confirm_short_title` | You need {needed, plural, one {# credit} other {# credits}} and have {balance} | Necesitas {needed, plural, one {# crédito} other {# créditos}} y tienes {balance} |
| `create.confirm_short_body` | Nothing was started and nothing was used. Your request is kept. | No se empezó nada ni se usó nada. Tu solicitud sigue ahí. |
| `create.confirm_short_edit` | Edit request | Editar solicitud |
| `create.confirm_ready` (Create button's accessible state) | Ready. | Listo. |

Removed from the web catalogue: `cx.price_changed` ("The price is now...") and `cx.price.loading`. The server's own `plan.price_changed` text (409 body) is still sent for released apps but is never shown by the new apps. Mobile uses its own string tables with the same wording (iOS `tr("create.confirm.*")`, Android `strings.xml` `create_confirm_*`).

---------------------------------------------------------------------------------------------------

## 6. Design system and HIG notes

- **Not a modal.** A confirmation here is informational with an automatic default, so it is an **inline card in the composer's slot** (web, Android) and an **inline card (not a sheet) on iOS**: HIG says alerts/sheets are for decisions that need an answer; this needs none. Nothing dims, no focus trap.
- Progress: a **determinate linear progress** (HIG "Progress indicators": use determinate when the duration is known), draining, no spinner. The existing "Checking your request" capsule keeps its indeterminate spinner (duration unknown).
- Destructive vs default: Cancel is the secondary (outline) button; the default action is the automatic start, and Start now is the primary. Cancel is not red (it destroys nothing).
- Tokens only (web `tokens.css`, iOS `Theme`, Android `DesignTokens`): `--surface-2`, `--outline`, `--radius-card` (16), `--gradient-start/end`, `--text`, `--text-secondary`, `--surface-3`, `--warning-container`, motion `dur-insert` 280, `dur-reduced` 120, `--ease`. No raw hex.
- Safe areas: the card sits inside the composer card, which already respects the keyboard and home indicator; on iOS the sheet's bottom safe area is kept. Minimum touch 44 pt/dp.
- Dynamic Type: all text uses the role fonts (`title3`, `subhead`); layouts wrap, never truncate the credits number.
- Dark mode: same tokens; the short state uses the warning container.
- Mock: `docs/credit_confirm_r340_mock.html` is a standalone page that animates the card (open it in a browser; `?reduced=1`, `?dark=1`, `?short=1`).

Wireframe (phone, confirm):

```
┌───────────────────────────────────┐
│ A short video about how to brew…  │
│                                   │
│ ┌───────────────────────────────┐ │
│ │ This video will use 9 credits │ │
│ │ Starts in 4 s                 │ │
│ │ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░    │ │
│ │ [ Cancel ]    [ Start now ]   │ │
│ │            Pause              │ │
│ └───────────────────────────────┘ │
└───────────────────────────────────┘
```
short:
```
│ ┌───────────────────────────────┐ │
│ │ You need 9 credits and have 4 │ │
│ │ Nothing was started and       │ │
│ │ nothing was used. Request kept│ │
│ │ [ Edit request ] [Get credits]│ │
│ └───────────────────────────────┘ │
```

---------------------------------------------------------------------------------------------------

## 7. Backend contract (built)

### 7.1 The brief carries the credits
`POST /users/{id}/videos/brief` accepts an optional **`credits_for`**: the flat body the app would send to the quote (`target_minutes` or `"auto"`, `resolution`, `media`, `library_media`, `video_assets`, `declared`). The brief runs the request check first (it writes the edit memo as today), **then prices the request in the same call** with the quote's own function (`quote_api.handler`, in process; no second round trip) and returns:

```json
{ "status": "ok", "brief": {...},
  "credits": { "credits": 9, "base_credits": 7,
               "extra_scenes": {"credits": 2, "base_credits": 7, "refund_if_none": true},
               "lines": [...], "breakdown": {...}, "minutes": 1.4177,
               "balance": 40, "enough": true, "unlimited": false,
               "price_token": "q1....", "price_token_expires_at": "...",
               "issues": [], "allowed": true, "edit_route": {...}, "auto": {...} } }
```
- Applies to **every** `ok` path: the full check, the round-two option-taps shortcut, and the rate-limited fallback.
- **Not enough credits** is its own answer, before any work: `{"status": "needs_credits", "message": "...", "needed": 9, "balance": 4, "credits": {... "enough": false}, "brief": {...}}` (HTTP 200). Unlimited accounts never get it.
- A price that cannot be worked out (any error in the quote) just omits `credits`: the review is never blocked by it, and the app goes on without a token (as Create always allowed).
- Apps that do not send `credits_for` get exactly the answers they always got (no `credits` key). Tests: `backend/tests/test_credit_confirm_r340.py`.
- Questions (r338): `status: "questions"` carries no credits. After the answers the brief is called again and the final `ok` carries them.

### 7.2 Create accepts that token
`price_token` from the review is the same signed token the quote issued (binds account, credits, model, scale, fingerprint, expiry). Create's rules are unchanged: with a valid token and the same facts it charges at most the quoted credits. Because the brief wrote the edit memo and priced with it, Create (which reads the same memo) arrives at the same route and the same number: **no `price_changed` for a number the person was just shown** (test: review says 2, Create with its token answers 202 and charges 2; extra-scenes case likewise).

### 7.3 When 409 still happens
Only for a token that is expired beyond the cap rule, inconsistent, tampered or another account's. It is answered **before any row, charge or execution** (verified: `usage.release_recent`, no `_register_intent`, no `start_execution`; test asserts the Videos table is empty). The app must handle it per 3.8 and must never create a local failed item.

### 7.4 The quote endpoint
`POST .../videos/quote` stays (the apps still use it for the **time estimate, what fits, the plan's limits and Auto length**: none of those is credits). Its credits fields are **no longer displayed** anywhere before the review. Clients drop their use of `quote.credits` and of the quote's `price_token` for Create. (It is also the source of the confirmation for a media-only request, see 7.5.)

### 7.5 Requests with no words
A request with media and an empty prompt has no request check (so no brief call). Its credits are the **quote asked fresh at the tap** (same function, same token), shown in the same confirmation. There is no review that can change the route for such a request, so the number is final.

### 7.6 Coordination
- `r338-ask-when-unclear`: questions come before the confirmation (7.1). The hook is one function, `video_brief._done` (the answer that lets the video go on); r338's changes to `intake.check` do not touch it.
- `r339-director-fixes`: the extra-scenes line (`edit_extra_scenes`) is passed through as `extra_scenes` unchanged; its refund logic stays on the server.
- Marked hook points: `video_brief.py` ("R340 hook"), `frontend/src/lib/creditConfirm.ts`, `Composer.tsx` ("R340" comments).

---------------------------------------------------------------------------------------------------

## 8. Web (built)

Files: `frontend/src/lib/creditConfirm.ts` (parse the credits block, the countdown state machine), `frontend/src/components/app/CreditConfirm.tsx` (`CreditConfirm`, `CreditShort`), `frontend/src/styles/credit-confirm.css`, strings in `app-create.{en,es}.json`, `Composer.tsx` wiring, `lib/create.ts` (`ok.credits`, `needs_credits`).
Stages added to the composer: `confirm` and `short`. `proceed()` asks the review with `credits_for` (`reviewExtra()`), `goOn()` shows the card, `generate(brief, attempt, token)` sends the review's token, `rereview()` handles 409. A server that predates R340 answers without `credits`: `goOn` goes straight to Create.
Tests: `frontend/src/lib/creditConfirm.test.ts` (parse, brief answers, countdown with fake timers, strings, page rules), `frontend/src/components/app/creditConfirm.test.tsx` (markup, a11y attributes, reduced motion, both languages).

---------------------------------------------------------------------------------------------------

## 9. iOS implementation spec (SwiftUI) for the next agent

Files: `mobile/ios/VideoMK/CreateView.swift`, `CreateModel.swift`, `AppModel.swift`, `Packages/VideoMKCore/Sources/VideoMKCore/{APIClient,CreateQueue,Quote}.swift`, new `CreditConfirm.swift` (view) and `Packages/VideoMKCore/.../CreditConfirmRules.swift` (pure logic), strings in the string table next to `create.checking_your_request`.

### 9.1 Core (pure, testable without UI)
- `ReviewCredits { credits, baseCredits, extra: ExtraScenes?, balance, enough: Bool?, unlimited, token }`, parsed from the brief's `credits` (lenient, as the web `parseReviewCredits`).
- `BriefOutcome`: add `.ok(brief, note, credits: ReviewCredits?)` and `.needsCredits(needed, balance)`.
- `APIClient.checkBrief(...)`: send `credits_for` = the quote body (reuse `Quote.body(...)` from the existing quote request) when `caps.quote` is on.
- `ConfirmCountdown` (value type, no timers inside): `start(seconds)`, `tick(dt)`, `pause()`, `resume()`, `startNow()`, `cancel()`, `leftApp()`; `secondsLeft`, `drained`; same semantics as `confirmReduce` (settled states are final; a late Cancel after Start is a no-op). `seconds = assistive ? max(10, 5) : 5`.
- `CreateQueue` (the saved request): **`.priceChanged` is no longer deterministic/terminal.** Today `QueueVerdict.of(.priceChanged) == .terminal(message: "The price is now ...", editable: true)` is what makes the "Didn't finish" row. New rule: on `.priceChanged` the queue (a) never marks the item failed, (b) re-reviews silently (brief with `credits_for`), (c) if enough credits sends once more with the new token, (d) if not enough, the item goes to a **"Needs credits"** state (not "Didn't finish") with Get credits. At most 2 silent attempts, then it waits as "Waiting to start" and retries on next launch. Remove the copy `cx.price.changed` ("The price is now N credits. Tap Create to go on.") from every user path.
- `AppModel.submit(... held: true ...)`: pass the review's token as `priceToken`; **stop passing `create.priceToken`** (the pre-review quote's). `model.heldPriceChanged` and `create.refreshQuote()` after a 409 are replaced by the re-review in 9.3.

### 9.2 State machine (`CreateModel.Stage`)
Add `.confirm(ReviewCredits, brief: [String:String]?)` and `.short(needed: Int, balance: Int)`.
```
.form --tap--> .checking --ok+credits--> .confirm --timer/startNow/leftApp--> start(brief, token) --> (accepted) dismiss
                    |                         |--cancel--> .form
                    |--needsCredits--> .short --edit--> .form ; --getCredits--> credits screen
                    |--ok, no credits--> start(brief, nil)      (3.5/3.6)
                    '--questions--> .questions --last answer--> .checking (same path)
start --409--> re-review (max 2) --> .confirm (new number)
```
`CreateView.start(_ brief:)` already does `create.stage = .form; create.beginStart()`: the confirm's completion calls it with the token. `tapCreate` keeps `Haptics.play(.send)` at the tap; **move it** to the confirm's start (Start now / timer) so the tap itself is silent and the "send" feeling comes when the work really starts.

### 9.3 UI
- `CreditConfirmCard` replaces the capsule/composer-bar area when `stage == .confirm` (same position as the existing capsule: `create.capsule`), **not a sheet** (a sheet would hide the request and needs a decision; this does not). If the card must live in a sheet context (iPad popover Create), use `.presentationDetents([.height(220)])` with `.presentationDragIndicator(.hidden)` and `interactiveDismissDisabled(false)` where drag-down = Cancel.
- Layout: `VStack(alignment: .leading, spacing: Theme.Space.s)`: title `Text(tr("create.confirm.title", n)).font(.role(.title3)).monospacedDigit()`, optional extra line, sub line, `ConfirmBar`, `HStack { Cancel (outline) ; Pause (plain) ; Spacer ; Start now (primary) }`; below `dynamicTypeSize >= .accessibility1` the buttons stack vertically.
- `ConfirmBar`: a `Capsule` track (`Theme.surface3`, height 4) and a gradient `Capsule` with `.scaleEffect(x: drained, anchor: .leading)`; driven by `TimelineView(.animation)` (not a Timer) reading the countdown model, `animation(.linear(duration: 0.1))`. **Reduce Motion** (`@Environment(\.accessibilityReduceMotion)`): do not draw the bar; the sub line counts per second with `.contentTransition(.numericText())` disabled.
- Number settle: `.transition(.scale(0.94).combined(with: .opacity))` once, `Theme.Motion.insert`; reduced -> opacity only 0.12 s.
- Backgrounding: `@Environment(\.scenePhase)`: `.inactive` or `.background` while counting -> `countdown.leftApp()` -> start immediately. Never wait.
- Accessibility: card is `.accessibilityElement(children: .contain)`; on appear `UIAccessibility.post(.announcement, tr("create.confirm.announce", n, seconds))` ("This video will use 9 credits. It starts in 10 seconds. Cancel or Start now."), **once**. The ticking text is `.accessibilityHidden(true)`. If `UIAccessibility.isVoiceOverRunning` or Switch Control: 10 s, and when VoiceOver focus lands on any control the countdown pauses (`accessibilityFocused` binding), resumes when focus leaves unless Pause was chosen. Buttons are real `Button`s with labels; Pause is a toggle (`accessibilityAddTraits(.isToggle)` with value). `accessibilityAction(.escape)` (two-finger Z) = Cancel.
- Haptics (existing `Haptics`): appear none; start `.send`; cancel `.selection`; short `.warning`.
- `short`: card with warning container, `Get credits` opens the existing credits screen (`model.openCredits()`); VoiceOver announces the title once.
- Create button: remove the credit number and the "..." loading state (`showsPrice`, `price.display` in the button area near line 863); the button accessibility value becomes "Ready". Remove the lines `QuoteRules.limitText`/`fitText` that mention credits where they are about this video's credits (keep length fit and plan limits). Length rows (`QuoteRules.lengthRowCredits`) no longer show credits (decks excepted). Remove the first-run "2 credits. You have 11." caption.

### 9.4 Tests to write
- Core: `ReviewCredits` parsing (extra scenes, rounding up, missing token); `BriefOutcome` for ok+credits, needs_credits, old server; `credits_for` body equals the quote body.
- `ConfirmCountdown`: 5 s, pause/resume, startNow, cancel, leftApp, settled-is-final, assistive 10 s, rounding ("5" until the first 100 ms is gone, never "0" while running).
- `CreateQueue`: `.priceChanged` is never `.terminal`; re-review path sends once with the new token; not enough credits -> "Needs credits" row, never "Didn't finish"; max 2 attempts.
- `CreateModel` stage transitions listed in 9.2 (including questions -> checking -> confirm, cancel returns with text, photos, clips intact, short).
- Copy: English and Spanish strings, plural, no "price"/"cost" in `create.confirm.*`.
- UI (XCUITest, fake clock via launch argument): confirm appears after the review, no number on Create, auto-starts at 5 s, Cancel returns to the form with the same text, Reduce Motion shows no bar, VoiceOver hint, scenePhase background starts immediately.

---------------------------------------------------------------------------------------------------

## 10. Android implementation spec (Compose) for the next agent

Files: `core/CreateQueue.kt`, `core/Api.kt`, `core/Json.kt` (parsing), `core/CreateLogic.kt`, `ui/ComposerViewModel.kt`, `ui/CreateScreen.kt`, `ui/AppViewModel.kt` (submit/queue), new `core/CreditConfirm.kt` (pure) and `ui/CreditConfirmCard.kt`, strings `values/strings.xml` and `values-es/strings.xml`.

### 10.1 Core
- `ReviewCredits`, `BriefOutcome.Ok(credits)` / `NeedsCredits(needed, balance)`, `credits_for` in the brief request (same body as `QuoteRequest`), exactly as iOS 9.1.
- `ConfirmCountdown` (pure Kotlin, injected clock): `tick(dtMs)`, `pause()`, `resume()`, `startNow()`, `cancel()`, `leftApp()`, `secondsLeft`, `drained`; `confirmSeconds(assistive)`.
- `CreateQueue.kt` line 148: `e is ApiError.PriceChanged` is currently in the `deterministic` list (terminal, editable): that is the "Didn't finish" row. Remove it from there; `PriceChanged` triggers the silent re-review; not enough credits -> a "Needs credits" state with Get credits; at most 2 attempts.
- `AppViewModel` lines 474/528/865 (`intent.keep(...)`, `dismissPending(id, keepWaits = true)` on `PriceChanged`): keep the request id (so a retry cannot bill twice) but route to the re-review instead of `SubmitOutcome.Stopped(PriceChanged)`. `ComposerViewModel.onPriceChanged` (`priceNotice = e.credits; quote.refresh()`) is replaced by `reReview()`.
- Send `price_token` from the review only; drop the quote's token.

### 10.2 ViewModel state machine (`ComposerViewModel`)
Add stages `Confirm(credits, brief)` and `Short(needed, balance)` to the existing stage events (`E.SendFailed` etc. stay). Transitions as iOS 9.2. `priceNotice` and the price line are removed. Start from the confirm calls the existing submit path. Cancel is an event that returns to the form with the draft untouched.

### 10.3 UI
- `CreditConfirmCard` inside `CreateScreen` in the place of the composer bar (same slot as the "checking" capsule), a `Surface(shape = RoundedCornerShape(16.dp), color = surface2, border = outline)` with: title `titleMedium` (tabular nums via `fontFeatureSettings = "tnum"`), optional extra line, sub line, `ConfirmBar`, `Row { OutlinedButton(Cancel); TextButton(Pause); Spacer; Button(Start now) }`; on narrow widths or font scale >= 1.3 buttons stack.
- `ConfirmBar`: `Box` track (4.dp, `surface3`) + gradient `Box(Modifier.fillMaxWidth(drained))` with `animateFloatAsState(tween(100, easing = LinearEasing))`. Reduced motion (`Settings.Global.ANIMATOR_DURATION_SCALE == 0f` or the app's existing reduced-motion helper): no bar, per-second number.
- Clock: a `LaunchedEffect(stage)` loop with `delay(100)` using `SystemClock.elapsedRealtime()` deltas.
- **Predictive back** (`BackHandler` / `PredictiveBackHandler`): back while `Confirm` = Cancel (return to the form), with the standard back animation on the card (scale down 0.9, fade); back while `Short` = Edit request.
- Lifecycle: `LifecycleEventObserver` `ON_STOP` while counting -> `leftApp()` -> start immediately (the submit goes through the existing queue, which survives the process).
- **TalkBack**: card is `Modifier.semantics(mergeDescendants = false)`; on appear `view.announceForAccessibility(...)` once or `liveRegion = LiveRegionMode.Polite` on the title only ("This video will use 9 credits. It starts in 10 seconds. Cancel or Start now."); the ticking text has `Modifier.clearAndSetSemantics {}`. With TalkBack/Switch Access on (`AccessibilityManager.isTouchExplorationEnabled`), 10 s and the countdown pauses while accessibility focus is inside the card; Pause is a `Role.Switch` with state description. Touch targets 48.dp.
- Haptics (`HapticFeedback`): none on appear; `CONFIRM` on start; `SEGMENT_TICK`/`CLOCK_TICK` on cancel; `REJECT` on short.
- Create button: remove the credit number (`price` rendering in `CreateScreen`), the loading dots and the first-run price caption; length rows without credits.

### 10.4 Tests to write
- JVM unit: `ReviewCredits` parsing; `BriefOutcome`; `ConfirmCountdown` (same cases as iOS); `CreateQueue` (`PriceChanged` never terminal, re-review once, needs-credits state, 2 attempts); `ComposerViewModel` stage transitions incl. questions -> confirm, cancel keeps draft, short, 409 -> re-review -> new number, background -> immediate start; `AppViewModelTest` (a 409 creates no pending/failed item; the id is kept).
- Strings: en/es parity for `create_confirm_*`; no "price"/"cost".
- Compose UI test (`CreateQuoteUiTest` successor, fake clock): no number on Create; confirm shows after the review; auto-starts; Cancel returns text and media; reduced motion has no bar; semantics: title announced once, ticking text hidden; back = cancel.

---------------------------------------------------------------------------------------------------

## 11. What only a live check or the apps can prove
- The real review latency on QA with a recording (the confirmation appears after it; typical review is 1-3 s).
- That a recording's route change (1 -> 2/3/4 credits) now shows the final number in the card and Create charges exactly that.
- VoiceOver/TalkBack behaviour, haptics, predictive back, scene-phase handling.
- That no released app breaks: apps that do not send `credits_for` are untouched (tested), and they keep the old 409 flow until updated.
