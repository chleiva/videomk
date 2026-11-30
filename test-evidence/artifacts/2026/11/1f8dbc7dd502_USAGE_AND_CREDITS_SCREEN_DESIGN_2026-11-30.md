# Credits screen and usage reports (R261, design only, 30 Nov 2026)

**Status: DESIGN DONE, NOT BUILT.** Document and mockups only: no app code, no backend code, no deploy, no paid call (spend USD 0.00). Built on R258 (`docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md`: price list in x10 credits, committed price, receipt, internal accounting), R248 (`docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md`), `docs/CREDITS.md`, `docs/PLANS.md`. Labels: **R** read in code, **M** measured on QA (read-only, aggregates only), **E** estimate, **W** read on a public web page (search result or page, see links).

**Owner (30 Nov 2026, verbatim):** "We might need to review this screen as well, and we need also to provide the user with proper usage reports. Think of what Cursor or Claude or OpenAI are doing in their applications. We need to provide proper usage reports." (with a screenshot of the Android Credits sheet: `999 credits` under a header chip showing an infinity sign, `Plan: Videos up to 12 min, 4K: Max`, `Welcome credits: Expire Dec 24, 2026: 2`, `1 min = 1 credit. Free credits expire; bought credits never do. 4K = 3x.`, `Pro and Max plans are coming soon.`)

## 0. The answer in one paragraph

Turn the Credits sheet into a small **Credits screen** that answers three questions in this order: how many do I have, when does some of it end, what did it cost me. Add **one new place, Usage**, with two tabs: **Activity** (a statement: one row per video, edit, return, grant or expiry; tap a row for its receipt) and **Summary** (a month or a custom period: credits used, videos, minutes, returned, what they were used for, a weekly bar chart with a table alternative). The phone stays light (this month, full Activity, receipts, alerts, CSV); the website gets the fuller **Credits and usage** page (custom periods, daily chart, filters, print to PDF). The server needs one thing it does not have: a **ledger row for every credit movement**, written in the same DynamoDB transaction as the wallet change, with the price lines stored at charge time. It fits the existing wallet table (no new table, no new index, 0 to 2 new API Gateway resources of the 28 left). The first step is a **no-backend honest fix of today's sheet** (section 6, Q0): one number for unlimited accounts, no "Max" next to "coming soon", and a sentence that cannot go stale.

## 1. Critique of today's Credits sheet (Android `WalletScreen.kt`, `strings_ux2.xml`, `strings_pass2.xml`; iOS `WalletView.swift`; web `WalletPage.tsx`)

| # | What the owner's screenshot shows | What is wrong or unclear | Cause (R) | Fix |
|---|---|---|---|---|
| 1 | Header chip shows an infinity sign, the sheet says **999 credits** | Two numbers for one fact. 999 is not a balance; it is `UNLIMITED_DISPLAY` that the server sends so old builds "still let it send" (`wallet.py`). | The chip uses `w.unlimited`; the sheet uses `w.unlimited && BuildConfig.DEBUG` (`WalletScreen.kt` line 69, comment "a debug-build thing only"), so a release build falls back to the raw 999. | One rule everywhere: `unlimited` true shows the word **Unlimited** (screen readers say "Unlimited credits"); never show 999. Web already shows the infinity sign and word. |
| 2 | `Plan: Videos up to 12 min, 4K` value **Max** | A test account is on "the rights of Max" (`entitlements.public`: `test_account: true`), so the row claims a plan that cannot be bought. | Plan name is shown as is. | For `test_account` show **Account: Test** with the same limits line. |
| 3 | `Pro and Max plans are coming soon.` below a row that says Max | Contradiction on the same screen. Also shown to every account whenever `can_upgrade` is false, including Max and test accounts. | Condition is `plan != null && !canUpgrade` (no check of which plan). | Show only on the Free plan, as one dim row "Buy credits or a plan: not available yet" (no dead button). |
| 4 | `1 min = 1 credit.` | Stale as soon as R258 ships: a video also costs for photos, long videos we watch and the 4K tiers (30 and 50 a minute, not 3x). It is only true for a plain 1080p minute today. | `wallet_how_short`, `wallet_how_4k`; the web has the same in `credits.row_minute`, `credits.row_4k`. | Replace with a sentence with no number that can go stale; after R258 B1 show the server's own rate ("A 1 minute video is 10 credits") and link "How credits are priced". |
| 5 | `4K = 3x.` | Wrong after R258 (30 for minutes 1 to 3, 50 for 4 to 12). | `fourKMultiplier` argument. | Remove; the price list shows 4K. |
| 6 | Welcome credits `Expire Dec 24, 2026: 2` | Correct, but the sheet never says which credits are spent first, and a person with 5 buckets sees no "next to end". | Rows only. | One calm line: "Next to end: 20 welcome credits, on Dec 24." plus "The ones that end first are used first." |
| 7 | (not on screen) | **No history.** A balance that goes down with no row is the main source of distrust. There is no way to see what a video cost, what came back, or when credits arrived. | The wallet stores buckets (`remaining`), not movements (section 5). | Usage: Activity and receipts. |
| 8 | (not on screen) | No way to see a month, no export, no alert when credits run low. | None exist. | Sections 4.2 to 4.6. |
| 9 | Presented as a bottom sheet | A sheet is right for "how many"; it is too small for a list, a chart and a receipt. | `ModalBottomSheet`. | Credits becomes a pushed screen (iOS: sheet with a navigation stack and a large detent). |
| 10 | Hero number is not tied to buckets | "999" or "50" and then rows that do not add up when a bucket is hidden (a Free account's free credits read 0 on the web: `plans.free.reason`). | Server rule. | Rows always add up to the hero; a hidden bucket is explained with the server's own sentence. |

## 2. Benchmark (public pages only; no design copied)

Honest note on sources: the Cursor, Runway and OpenAI-ChatGPT facts come from search-result summaries and community posts because the official pages answered 403 or redirected when fetched; marked **W2** and to be re-read before we quote any of it. Claude and the OpenAI API dashboard pages were read (**W1**).

| Product | Balance and limits | Usage over time | Per-item detail | Resets | Export | Alerts |
|---|---|---|---|---|---|---|
| **Cursor** (dashboard Usage page) W2 | Included usage and on-demand spend limit per month | A usage page with a date range and an events table | One row per request, type column "included" or "on demand" | Billing cycle | **CSV of events** (forum: in Aug 2026 the cost column briefly disappeared from it, which broke people's reconciliation) | **Spend alerts at a lower threshold; they notify, they do not stop** (hard per-user limits were retired for alerts) |
| **Claude** (claude.ai Settings, Usage) W1 | "Current session" (5 hours) and "Weekly limit", shown as bars | Console Usage and Cost pages: charts, group by model, key, workspace; data about a day late | Console: per model and workspace, no per-conversation | Reset times named; a "limit reset" can be given, with an expiry date shown | **CSV export on the Cost page** | Console: spend limits per workspace; a "blocked by a spend limit" panel |
| **OpenAI** (API Usage dashboard; ChatGPT personal analytics) W1/W2 | Spend view shows spend-limit values; ChatGPT shows credits used, remaining allowance, reset | Charts by day, hour or minute; group by project, user, model; **aggregated, not per request**; one year back | Per-request usage only in the API response | Dashboard in **UTC** | **Activity CSV and Cost CSV** (full UTC days, 31-day files) | Not on the usage page |
| **Runway** (credits; consumer video) W2 | Balance on Plans and Billing; plan credits used first, bought credits never end; credits shared in a workspace | A **usage table of the last 30 days** "including where and how each credit was used" | One row per generation | Monthly refresh date | Not found | **Auto refill** at a threshold (a refill, not an alert) |

**Principles for a phone-first consumer app (8)**

| # | Principle | Evidence | What it means here |
|---|---|---|---|
| 1 | One number, one calm sentence about when some of it ends | Claude: usage bars with a named reset | Hero number + "Next to end: 20 welcome credits, on Dec 24." |
| 2 | The price before, the receipt after, from the same function | Cursor and OpenAI users dispute totals when events and bills differ; Runway has a "credit discrepancy" help page | R258 quote, Why sheet and receipt; the ledger stores the lines used |
| 3 | Credits never change without a row | Runway usage table "where and how each credit was used"; Cursor events | Ledger: every grant, charge, return and expiry is a row |
| 4 | Summaries aggregate; detail is one tap away; the phone is light, the desktop is full | OpenAI: aggregated dashboard + CSV for depth | Phone: month + Activity. Web: custom periods, filters, print |
| 5 | Name the reset and the clock | OpenAI is UTC-only and people compare against local logs; Claude names resets | Everything in the person's local date and time; a day counter is the local day stored with the event |
| 6 | Alerts tell; they never block | Cursor spend alerts | Low-balance and big-spend alerts are notifications only |
| 7 | Exports are boring and stable | Cursor lost a column | Fixed column set (section 5.6), credits always present, versioned header |
| 8 | What is shown equals what is enforced | OpenAI/Codex community reports of a meter that disagrees with the block | One server source for balance, limits and resets; apps never compute |

Links: Claude limits [support.claude.com/en/articles/17007452-about-limit-resets](https://support.claude.com/en/articles/17007452-about-limit-resets); Claude Console [support.claude.com/en/articles/9534590-cost-and-usage-reporting-in-the-console](https://support.claude.com/en/articles/9534590-cost-and-usage-reporting-in-the-console) and [platform.claude.com/docs/en/build-with-claude/usage-cost-api](https://platform.claude.com/docs/en/build-with-claude/usage-cost-api); OpenAI API usage dashboard [help.openai.com/en/articles/10478918-api-usage-dashboard](https://help.openai.com/en/articles/10478918-api-usage-dashboard), export [help.openai.com/en/articles/20001072](https://help.openai.com/en/articles/20001072), ChatGPT/Codex personal usage [help.openai.com/en/articles/20001478](https://help.openai.com/en/articles/20001478-reviewing-codex-usage-and-using-personal-analytics-in-chatgpt-desktop); Cursor CSV change [forum.cursor.com/t/dashboard-export-usage-events-csv-no-longer-exports-cost/167193](https://forum.cursor.com/t/dashboard-export-usage-events-csv-no-longer-exports-cost/167193) (community, W2); Runway [help.runwayml.com/hc/en-us/articles/15124877443219-How-do-credits-work](https://help.runwayml.com/hc/en-us/articles/15124877443219-How-do-credits-work) and [.../26116703542803](https://help.runwayml.com/hc/en-us/articles/26116703542803-How-to-troubleshoot-a-credit-discrepancy) (W2).

## 3. The new Credits screen

Phone, minimalist: one scroll, five blocks. Standards: Material 3 (top app bar, list items, 48 dp targets), iOS HIG (large title, inset grouped list), WCAG 2.2 AA (4.5:1 text, 24 px targets minimum, we use 48; status is text plus icon, never colour alone; no timed content; reflows at 200 % text). Mockups 01, 02 (light), 03 (unlimited), 11 (200 % text), 12 (price sheet).

| Block | Content | Rule |
|---|---|---|
| 1 Balance | Bolt, big number, "credits", then ONE calm line | Line = the soonest-ending bucket with credits left: "Next to end: 20 welcome credits, on Dec 24." Today: "12 credits end tonight." Nothing ends: "None of your credits end." |
| 2 What you have | One row per bucket: name, "Ends Fri, Dec 4" (or "Never ends"), amount; footer "The ones that end first are used first. Bought credits never end." | Rows add up to the hero. Weekly row also says what arrives next ("40 more arrive then"). Soonest-ending first (the spending order, R: `wallet.charge`). |
| 3 Plan | "Plan: Free, Videos up to 30 seconds, 1080p" opens the existing plan screen | Pro/Max: "Renews Dec 14" and "Managed in the App Store / Google Play" when `plan.managed_by` is a store. Test account: "Account: Test". |
| 4 Activity and usage | Two recent rows, "See all" (Usage, Activity tab); one row "This month: 30 credits used, 3 videos" (Usage, Summary tab) | Hidden for a new account with no rows ("Nothing yet. Your first video will show here."). |
| 5 Pricing and getting credits | "How credits are priced: A 1 minute video is 10 credits" (opens the R258 price list with the small calculator, mock 12); "Buy credits or a plan" | While `can_upgrade` is false (PURCHASES_LIVE false, no store products) the row is dim text: "Not available yet. It will appear here when it opens." No button that leads nowhere (the PLANS rule "no app may show a buy button"). When live: a normal row opening the store flow. |

States (same layout, different content):

| State | Hero | Calm line | Differences |
|---|---|---|---|
| Free, credits | 50 | Next to end... | Mock 01 |
| Free, none left | 0 | "You are out of credits. 40 weekly credits arrive Fri, Dec 4." | Server sentence from `plans.free.message` when free videos are paused; never "no credits" above a positive number |
| Pro/Max (purchases live or admin-set) | 143 | Next to end: 118 plan credits, Dec 14 | Plan credits arrive weekly (R178: 75 x 4); row "75 more arrive Mon, Dec 7"; bought credits row "Never ends" |
| **Unlimited / test** | **Unlimited** | "Test account. Your videos don't use credits." | No bucket rows, no buy row, no "coming soon"; Activity rows show "Not charged" and "Would cost 36 credits"; summary "would have cost 412". Production ignores the flag (`ALLOW_UNLIMITED_ACCOUNTS=0`), so this state exists on test systems only. Mock 03 |
| Credits being set aside | hero unchanged | "36 set aside for a video in progress" (R258 section 7 risk 6) | Row in Activity with chip "Making" |

**Copy, English and Spanish** (keys follow the apps' `wallet.*`; all strings come from the apps' string files, numbers from the server):

| Key | EN | ES |
|---|---|---|
| credits.title | Credits | Créditos |
| credits.next_end | Next to end: 20 welcome credits, on Dec 24. | Los próximos en vencer: 20 créditos de bienvenida, el 24 dic. |
| credits.next_tonight / none_end | 12 credits end tonight. / None of your credits end. | Hoy vencen 12 créditos. / Ninguno de tus créditos vence. |
| credits.order | The ones that end first are used first. Bought credits never end. | Se usan primero los que vencen antes. Los créditos comprados no vencen. |
| bucket.weekly / welcome / plan / paid / returned | Weekly credits / Welcome credits / Plan credits / Bought credits / Returned credits | Créditos semanales / Créditos de bienvenida / Créditos del plan / Créditos comprados / Créditos devueltos |
| bucket.ends / ends_more / never | Ends Fri, Dec 4 / Ends Fri, Dec 4 · 40 more arrive then / Never ends | Vence el vie 4 dic / Vence el vie 4 dic · ese día llegan 40 más / No vence |
| plan.free_line | Videos up to 30 seconds · 1080p | Videos de hasta 30 segundos · 1080p |
| activity.title / see_all | Activity / See all | Actividad / Ver todo |
| month.row | This month: 30 credits used · 3 videos | Este mes: 30 créditos usados · 3 videos |
| price.row / price.sub | How credits are priced / A 1 minute video is 10 credits | Cómo se calculan los créditos / Un video de 1 minuto cuesta 10 créditos |
| buy.off | Buy credits or a plan. Not available yet. It will appear here when it opens. | Comprar créditos o un plan. Aún no está disponible. Aparecerá aquí cuando se abra. |
| unlimited.hero / line | Unlimited / Test account. Your videos don't use credits. | Sin límite / Cuenta de prueba. Tus videos no usan créditos. |
| unlimited.would | Would cost 36 credits | Costaría 36 créditos |
| empty | Nothing yet. Your first video will show here. | Todavía nada. Tu primer video aparecerá aquí. |

## 4. Usage reports

### 4.1 What goes where (app vs website)

| Piece | Phone app | Website (desktop width) | Why |
|---|---|---|---|
| Balance, expiry, plan | yes | yes | needed at the moment of making a video |
| Activity (statement) | yes, full history, 25 rows a page, filters All / Videos / Edits / Returned | yes, table with date, item, kind, credits, status, returned, receipt | people check "what did that cost" on the phone where they made it |
| Receipt | yes | yes (printable) | same data |
| Summary | **this month and previous months**, weekly bars, table link, 5 categories | any period (custom range), **daily** chart, table, compare to previous period | custom ranges and tables need a keyboard and width; the benchmarks (Claude Console, OpenAI, Cursor, Runway Plans and Billing) are all web |
| Limits that reset | only when near | same | |
| Export | CSV (save or emailed link) | CSV and **Print to PDF** | statement-style PDF is a desk task |
| Alerts and monthly summary settings | yes (Settings, Credit alerts) | yes | alerts arrive on the phone |
| Team / workspace | no | yes (4.7) | admin work |

### 4.2 Activity (mockups 04 dark, 05 light, 06 receipt)

One row per credit movement. Rows are grouped by local day. Newest first; cursor pagination.

| Row kind | Title (personal, owner only) | Second line | Amount | Chip (text + icon, never colour alone) |
|---|---|---|---|---|
| Video | video title (until titled: first words of the request, as the card does) | "3 min · 1080p · 60 photos" | −36 | Making, Done, Stopped, Returned |
| Video stopped | title | "36 set aside · 15 returned" | −21 (net) | Stopped |
| Video failed, returned in full | title | "We couldn't finish it · 10 returned" | 0 | Returned |
| Edit | video title | "3 scenes re-made" (priced per second re-made, with a minimum; extra length at the per-minute rate) | −8 | Edit |
| Long video summary (the separate `lv` product, today 1 credit per started 5 minutes) | title | "Summary of a 20 min video" | −40 | Summary |
| Grant | "Plan credits", "Weekly credits", "Welcome credits", "Bought credits", "From VideoMK support" | "Weekly release" | +75 | Added |
| Expiry | "Plan credits ended" | "Not used before the plan date" | −12 | Ended |
| Unlimited account | title | "Would cost 36 credits" | 0 | Not charged |

Tap a row: the **receipt** (R258 mock 07 extended): title, date and time, number, status chip; lines (video minutes x rate, long videos, photos and clips, rounding), "Price when you tapped Create" (the committed price), "Returned" with the reason in plain words and the time, **You paid**, **Paid from** (which bucket: matters because a return goes back to the same bucket), links: Open the video (greyed with a reason if it was not made or was deleted), How credits are priced, **Ask about this charge** (opens the support form with the receipt number filled in). Footer: "Prices are saved when you tap Create. A later price change never changes this receipt." Deleted video: the row stays with "Deleted video" and the credits history is unchanged.

Rules: the statement is a record, so a row is never removed (deleting a video keeps its credits row); a return appears **on the charge's row** (no second row), so "each video/edit/cancel/refund as one row" holds; a late return (Try again after failure, a support make-good) adds its own row dated when it happened. A row never shows a cost in dollars.

### 4.3 Summary (mockup 07; web 08)

| Item | Definition | Source |
|---|---|---|
| Credits used | charged minus returned in the period (net) | day counters |
| Returned | credits returned in the period | day counters |
| Videos made | videos that finished in the period (counted once, when `done`) | day counters |
| Minutes of video | billed minutes of those videos | day counters |
| What they were used for | five categories: **New videos** (lines 1 and 2 of R258), **Video summaries** (the `lv` product), **Edits**, **Long videos we watched** (line 3), **Photos and clips** (line 4); sum = credits used | `lines` stored with each charge |
| Chart | credits used per **week** for a month or 30 days (5 bars with the value on top and the week under it; the open week is hatched and labelled "so far", so meaning is text and pattern, not colour); per **day** on the web; "View as table" under it (data table alternative, same numbers, reachable by screen reader, the bars themselves are one labelled group) | day counters |
| Periods | this month, last 30 days, a past month (arrows), custom (web) | |
| What is left, what ends next | one row "143 credits left, 118 plan credits end Dec 14" linking to Credits | wallet |

### 4.4 Limits that reset (shown only when near)

Not a section people live in: a calm card (icon, text, a bar with the numbers also as text) appears at the bottom of Summary and as one row on Credits **only when 80 % or more is used**: "Edits today: 52 of 60. Resets at midnight, your time." Sources that exist today: daily video count (`UsageTable`, `DAILY_VIDEO_LIMIT`), clip analysis per day, edits per day (60), dictation seconds per day (`plan.limits.stt_seconds_per_day`), long-video jobs per day (`lv_plan.daily_jobs`), uploads/storage (`storage_bytes`, My media). The server returns `limits: [{key, used, max, resets_at}]` and the app shows a row only when `used/max >= 0.8` (knob). Exact keys to confirm at build.

### 4.5 Export and monthly summary

| Piece | Design | Why |
|---|---|---|
| Export sheet (mock 10) | Period picker; "Include video titles" (off by default: keeps the file free of the person's own words); **Save the file** (CSV, system share/save) and **Email me a link** | CSV opens anywhere; benchmarks all export CSV |
| Email | A short email to the verified account address: "Your statement is ready", opening the web page after sign-in; the file is never attached | A mailbox is not a safe place for a 12-month statement |
| PDF | Web: "Print" with a print stylesheet (the browser makes the PDF, no backend). A server PDF later, when purchases are live and a business needs invoices | zero cost now |
| Monthly summary | Opt-in. Day 1: a notification "November: 214 credits used, 9 videos. 143 left." v1 is **lazy** (shown as a card on Activity the first time the app opens in the new month, plus the push if opted in); an email version needs an SES sending identity in production and a scheduled job, parked (question 3) | no scan of users: nothing enumerates "all opted-in users" today |

### 4.6 Alerts (mock 09)

| Alert | Default | Wording (EN / ES) | Rule |
|---|---|---|---|
| Low balance | **On**, at 30 credits (choices 20 / 30 / 50 / 100) | "18 credits left" / "Te quedan 18 créditos". Body: "A 1 minute video is 10 credits. Open Credits to see what ends when." / "Un video de 1 minuto cuesta 10 créditos. Abre Créditos para ver qué vence y cuándo." | Evaluated at the charge, once per crossing (`alerts.low_sent` flag in the wallet META item, cleared when the balance rises above the threshold). Not sent to unlimited accounts. |
| Big spending | **Off** (choices 100 / 300 / 500 in a day) | "You've used 320 credits today." / "Hoy usaste 320 créditos." | Evaluated at the charge. The per-video price is already confirmed on Create (R258), so this is for a day's total. |
| Expiring soon | On, in-app line only | the Credits calm line | no push (no spam) |
| Monthly summary | Opt-in | 4.5 | |

Footer on the screen: "Alerts only tell you. They never stop a video. You can change or turn them off any time." / "Los avisos solo te informan. Nunca detienen un video. Puedes cambiarlos o apagarlos cuando quieras." The big-spend and low-balance preferences are stored on the account (the server evaluates them).

### 4.7 Team or workspace accounts (what would change)

The wallet becomes a workspace wallet and every ledger row gains `actor` (who) and `workspace_id`. Activity gains a Member column and filter, Summary gains "by member" and "by project", receipts show who started it, the export adds the member, and alerts go to admins. Roles: a member sees their own rows, an admin sees all. It is **web-first** (admin tasks, tables), the phone shows the member's own usage. The ledger shape in section 5 already carries `actor`, so adding it later is additive; nothing else in this design needs to change.

## 5. Data contract

### 5.1 What exists today (R, QA read-only M)

| Where | What is recorded | Enough for a statement? |
|---|---|---|
| `WalletTable` (HASH `user_id`, RANGE `sk`, TTL `ttl`) | **Buckets** `B#<expiry>#<kind>#<id>`: `kind, remaining, granted, expires_at, created_at, credit_scale`, TTL = expiry + 7 days; `META` (welcome state etc.); `PLAN#<plan>#<anchor>#<k>` (once-only plan grants); `REF#<id>` (`credits, at` per purchase); `LVCHG#<job>#<video>` and `LVREF#...` (long-video summary charge breakdown and once-only refund, TTL 120 days). M: 101 items on QA, no `LVCHG#` left, 52 live buckets. | **No.** `remaining` is a balance, not a movement; grants vanish a week after they expire; no refund time, amount or reason. |
| `VideosTable` (HASH `video_id`; `GSI_UserVideos` user_id + created_at, ALL projection; `GSI_UsageDay`) | per video: `credits_charged`, `charge` (JSON of exact buckets taken), `refunded` (bool), `kept_credits`, `cancelled_at`, `cancel_reason`, `resolution`, `credits_multiplier`, `status`, `created_at`, `usage_day`, many internal cost fields (never shown). M: 342 rows. | Partly: a video's charge and whether it was refunded. No refund time or amount, no price lines, edits are free today so no rows. |
| `UsageTable` (user_id + day, TTL 3 days) | daily counters for limits | For 4.4 only |
| `GET /users/{u}/wallet` | `balance`, `unlimited`, `buckets[{kind, remaining, expires_at}]`, `plan{...limits, locked}`, `free`, `can_upgrade`, `next_free_credit_at`, `rules` | Balance side only |

### 5.2 What must be recorded (maps to R258 section 6 fields)

A **ledger item** in the same table and partition: `sk = L#<epoch_ms, 13 digits>#<id>`; written **in the same `TransactWriteItems`** as the bucket change (charge: bucket updates + ledger put + day counter; return: bucket updates + the update of the charge's ledger item + day counter). One ledger item is small (under 1 KB).

| Field | Meaning | R258 / existing field |
|---|---|---|
| `id`, `at`, `day` (local `YYYY-MM-DD` from `X-Timezone`, as the daily credit already does) | identity and time | new |
| `type` | `charge`, `grant`, `expire`, `return` (late, standalone), `adjust` (support) | new |
| `subject` | `video`, `edit`, `summary`, `plan`, `welcome`, `weekly`, `purchase`, `support`; `video_id` or `job_id` | `video_id` exists |
| `credits` | signed, in the ledger scale; `scale` = `credit_scale` of the row (older rows are multiplied on read so a x10 flip never rewrites history) | `credits_charged`, `credit_scale` |
| `lines` | `[{key, units, unit, rate, credits}]`, `rounding`, `rates_version`: **stored at charge time**, so a later price change never rewrites a receipt | R258 `quote.lines`, `rates_version` |
| `committed` | price fixed at accept | R258 `committed_credits` |
| `buckets` | `[{kind, n}]` paid from | `charge` JSON |
| `returned`, `returned_at`, `reason` | credits returned and why (code: `stopped`, `failed`, `part_dropped`, `window_cancel`, `make_good`), updated on this item by the return transaction | `refunded`, `kept_credits`, R258 `returned_credits`, `returned_parts` |
| `status` | `making`, `done`, `stopped`, `returned`, `not_charged` | derived |
| `minutes` | billed minutes | `n_attach` etc. already on the video |
| `would_cost` | unlimited accounts: charge 0, this is the price | new |
| `actor`, `workspace_id` | future teams | absent now |
| `ttl` | `at` + 25 months | new |

R258's **charged** credits = committed minus returned minus kept: derived, not stored twice. The video row keeps R258's fields for the engine and the admin Money page; the ledger copy is what the person sees.

**Day counters:** `D#<local day>` items in the same partition, updated by `ADD` in the same transaction: `used_video, used_edit, used_summary, used_long, used_items, returned, videos, minutes` (flat attributes). The Summary reads at most 31 items for a month whatever the number of events. Videos and minutes are added once when the video finishes (guarded by a flag on the video row, like `refunded`).

**Idempotency:** the ledger put is conditional on a deterministic id (`<video_id>#charge`, `<video_id>#return`), so a replay (R257 `client_request_id`, a repeated settle step) cannot double-count; this also gives the return the once-only guarantee that today needs a flag on another table.

**Backfill (one script, dry-run by default):** for each wallet user, query `GSI_UserVideos`, write one charge item per video with `credits_charged` and, when `refunded`, a return with `at` = the video's last update and `reason: "failed"` (lines absent: the receipt says "Itemised receipts start on <date>"). Grants are not backfilled (their rows were deleted by TTL); the feed shows a first row "Earlier activity shows videos only."

### 5.3 Endpoints (owner only: path user must equal the token's `sub`, as `wallet_api` does; `Cache-Control: no-store`)

Zero new Lambda and zero new table. To protect the 500-resource limit (main stack **472 used**) the views are served by the **existing** `GET /users/{u}/wallet` with a `view` discriminator (the R186 and R258 precedent), plus one `POST` on the same resource.

| Call | Answer | New resources |
|---|---|---|
| `GET .../wallet` (exists) | adds `next_expiry {at, credits, kind}`, `limits[{key, used, max, resets_at}]` (only those at or above the knob), `alerts {low_balance{on, at}, big_spend{on, per_day}, monthly{push, email}}`, `usage {videos, ledger_since}`; for unlimited: `unlimited: true` and clients **ignore** `balance` (stays 999 for old builds) | 0 |
| `GET .../wallet?view=activity&limit=25&cursor=&type=` | `{items[{id, at, type, subject, title, credits, status, returned, sub, video_id, scale}], next_cursor, since}`; cursor = opaque signed `sk` of the last item (the partition is always the caller's) | 0 |
| `GET .../wallet?view=receipt&id=` | `{id, at, title, status, lines, rounding, committed, returned, returns[{at, credits, reason}], paid, buckets, video_id, rates_version, number}` | 0 |
| `GET .../wallet?view=summary&from=&to=` | `{period, used, returned, videos, minutes, by_category{}, series[{start, end, used, returned}], granularity: "day"|"week", left, next_expiry, limits}` | 0 |
| `POST .../wallet` `{action:"export", from, to, format:"csv", delivery:"file"|"email", include_titles}` | `{url, expires_at}` (file) or `{queued: true}` (email); synchronous up to 12 months or 20,000 rows, else 413 "choose a shorter period" | +1 method (about 2 with CORS) |
| `POST .../wallet` `{action:"alerts", ...}` | the saved preferences | 0 |

Alternative if the owner prefers clean URLs (`/wallet/activity`, `/wallet/summary`, `/wallet/receipts/{id}`, `/wallet/exports`): about 4 resources per route, **about 12 to 16**, 472 to about 488 of 500. Fits, but spends most of the headroom; not recommended.

### 5.4 CSV (fixed columns, versioned)

`version, id, date_local, time_utc, kind, title (blank unless asked), video_id, status, credits, returned, paid, price_committed, lines (a short text per line), paid_from, receipt_url`. Credits is always present (the Cursor lesson), UTC and local are both given, columns are only ever appended.

### 5.5 Retention and privacy

| Item | Rule |
|---|---|
| Retention | ledger and day counters 25 months (`ttl`), enough for a year-on-year comparison; the export reads the same range; deletion of the account removes the whole wallet partition already (`ACCOUNT_DELETION.md` step 5 covers `L#` and `D#` with the other prefixes) |
| Titles | not copied into the ledger (it holds `video_id` only); the feed joins the title from the video row at read time (one `BatchGetItem` of 25), so a rename or deletion is reflected and a deleted video shows "Deleted video" |
| Who sees it | owner only, same check as the wallet; no admin route returns a person's titles; logs never contain titles |
| Exports | built in the same Lambda, written to `exports/<random>/` in the existing assets bucket, **signed URL valid 15 minutes**, object removed after 1 day by a lifecycle rule (a rule inside the existing bucket, not a new resource); the email carries a link to the signed-in web page, never the file |
| Not exposed | cost, margin and any `c_*` field; only credits |
| Unlimited accounts | `would_cost` only |

### 5.6 Cost of serving (E, eu-west-1 on-demand about USD 0.28 per million read units and 1.4 per million write units)

| Operation | Reads or writes | Cost |
|---|---|---|
| Activity page (25 items, one `Query` on the caller's partition, no scan) | about 3 RCU, plus 25 video rows by `BatchGetItem` (rows up to 12 KB each: up to 75 RCU eventually consistent) | USD 0.00002 a page; 10,000 pages a day about USD 0.2 |
| Receipt | 1 `GetItem` | negligible |
| Summary | one `Query` of at most 31 day counters (about 1 RCU) | negligible |
| Write path | one extra put and one counter update per charge or return, inside the existing transaction: about 8 write units a video instead of 2 to 4 | about USD 0.00001 a video |
| Storage | about 1 KB a row, 40 rows a month for a heavy person, 25 months = about 1 MB | under USD 0.0003 a month per heavy user |
| Export | one Query of up to 20,000 rows (about 10 MB read, about 1,300 RCU) plus an S3 put | under USD 0.001 |
| Resources | **0 tables, 0 indexes, 0 Lambdas**; 0 to 2 API resources; IAM statements for S3 put and SES send are added to existing roles; no EventBridge rule in v1 | 472 of 500 stays (about 474) |

Risks: (1) a counter that drifts from the ledger: counters are written only in the transaction that writes the item, and a nightly check compares the day counters of the last 2 days with the ledger for a sample of users (alarm, not a fix); (2) a filter on `type` reads rows it then drops: the server loops up to 4 pages, at most 100 rows read per call; (3) a stopped video's later return changes an old row: the row keeps its date, the receipt shows the return's time; (4) the transaction limit is 100 items (a charge touches at most about 6).

## 6. Build slices (S under a day, M two to four days, L about a week, per surface)

**Quick honest fix of today's sheet (Q0, no backend, ship in the next client build):**

| # | Change | Where | Size |
|---|---|---|---|
| Q0a | One rule for unlimited: use `w.unlimited` (drop `&& BuildConfig.DEBUG`), show **Unlimited** (spoken "Unlimited credits"), never 999 | Android `WalletScreen.kt` (line 69); check iOS `WalletView.swift` and web `WalletPage.tsx` (the web already shows the infinity sign and word) | S x 3 |
| Q0b | Plan row for `plan.test_account`: "Account: Test" instead of "Plan: Max" | same files | S |
| Q0c | "Pro and Max plans are coming soon" only when the plan is Free, as a dim row; never for Max or test | `plans_coming_soon` condition | S |
| Q0d | Replace `1 min = 1 credit. Free credits expire; bought credits never do. 4K = 3x.` with: **"You see the price before you start. Free credits end on the date shown; bought credits never end."** / "Ves el precio antes de empezar. Los créditos gratis vencen en la fecha indicada; los comprados no vencen." Remove the 4K sentence. (Strings `wallet_how_short`, `wallet_how_4k`; web `credits.row_minute`, `credits.row_4k`.) | string files | S |
| Q0e | UI tests: unlimited shows the word and no digits; test account shows no plan name | existing UI tests | S |

**Then, aligned with the calculator build (R258: B1 pricing lines, B2 grace, B3 staged cancel, B4 receipt fields, A1/A2 clients, F the x10 flip):**

| Order | Slice | Size | Ships dark how | Verification (no model, USD 0) |
|---|---|---|---|---|
| 1 | **U1 ledger write path**: ledger item and day counters in `charge`, `refund`, `refund_video`, grants, expiry sweep, `lv_credits`; backfill script (dry run) | M (server) | knob `ledger_on` off; with it on, rows are written but nothing reads them | moto tests: replay, concurrency, return after expiry, scale 1 and 10 |
| 2 | **U2 read API**: `view=activity`, `view=receipt`; `capabilities.usage` | S | `capabilities.usage: false` until clients exist | contract tests, cursor, owner-only 403 |
| 3 | **C1 Credits screen v2 and Q0 folded in** | M x 3 (Android, iOS, web) | released with the R258 clients (A1/A2) | UI tests, 200 % text, TalkBack/VoiceOver, light and dark screenshots |
| 4 | **A1 Activity and receipt** | M x 3 | follows `capabilities.usage` | same |
| 5 | **U3 summary view** + **S1 Summary** | S (server), M web, S x 2 phones | | golden day-counter vectors |
| 6 | **U4 export** (CSV, signed link, lifecycle rule) + **E1 export sheet** | S server, S x 3 | | the file's columns against a fixture |
| 7 | **U5 alerts** (prefs, evaluation at charge, push) + **N1 settings screen** | M server (push channel is the dependency: Firebase push is approved, not built), S x 3 | alerts off until the push channel exists | unit tests on thresholds and the "once per crossing" flag |
| 8 | **W1 web Usage page** (period, daily chart, table, filters, print stylesheet) | L | behind `capabilities.usage` | screenshots, keyboard and screen-reader pass |
| later | monthly email (SES sending, scheduled job), server PDF, team view | parked | | |

Order rationale: receipts first because R258 promises them; Activity before Summary because it is the trust fix; export and alerts are not needed to be honest, so they follow.

## 7. Questions for the owner (5), each with my recommendation

| # | Question | Recommendation |
|---|---|---|
| 1 | Add the **ledger** (a row for every credit movement, in the wallet table), or build Activity only from the videos table? | **Ledger.** Videos alone cannot show grants, expiries, partial returns, edits or the time of a return, and the summary would be approximate. Cost is a few cents a month and 0 new resources. Accept that history before the launch date shows videos only. |
| 2 | How much belongs on the phone? | **Phone: Credits, full Activity, receipts, this month's Summary, alerts, CSV. Website: custom periods, daily chart, filters, print to PDF** (and teams later). The phone answers "what did that cost"; the desktop is for reviewing. |
| 3 | Alert defaults and the monthly summary | **Low balance on at 30 credits (push only); big spending off; monthly summary opt-in, shown in the app first, email later** (email needs production SES sending and a scheduled job; nothing enumerates opted-in users today, so no scan). |
| 4 | Unlimited (staff and test) accounts: show the real price as "would cost"? | **Yes** ("Not charged, would cost 36"): staff see what a test really costs, and it is honest. Production ignores the flag, so customers never see this. |
| 5 | Retention and export format | **25 months in app and export; CSV on phone and web, print-to-PDF on web, no server PDF until purchases are live; titles off by default in exports.** |

## 8. Mockups (`docs/media/r261/`, 412 x 915 at 2x, web 1280 x 860 at 2x, each under 300 KB; source and generator in `src/`)

Numbers are in the x10 ledger of R258. The Free account (01, 02, 11) is today's real customer; the Pro account (04 to 08) is **preview data** for how the same layout looks at volume. Edit prices are illustrative (the edit rate is not set).

| File | What |
|---|---|
| `r261_01_credits_dark.jpg`, `r261_02_credits_light.jpg` | Credits screen, Free account |
| `r261_03_credits_unlimited_dark.jpg` | Unlimited (test) account, truthful |
| `r261_04_activity_dark.jpg`, `r261_05_activity_light.jpg` | Usage, Activity tab |
| `r261_06_receipt_dark.jpg` | Receipt of a stopped video |
| `r261_07_summary_dark.jpg` | Usage, Summary tab (month, weekly bars, categories) |
| `r261_08_web_usage_dark.jpg` | Website Credits and usage page |
| `r261_09_alerts_dark.jpg` | Credit alerts settings with the low-balance notification |
| `r261_10_export_dark.jpg` | Export sheet |
| `r261_11_credits_text200_dark.jpg` | Credits screen at 200 % text |
| `r261_12_pricing_sheet_dark.jpg` | "How credits are priced" with the small calculator |

Not verified: iOS `WalletView.swift` was grepped, not read in full; the exact edit price and the exact limit keys are for the build; the Cursor, Runway and ChatGPT facts are from search summaries (section 2).
