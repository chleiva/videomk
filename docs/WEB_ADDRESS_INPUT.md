# Web address as input (R475, delivery plan W1.2)

Status, 4 Dec 2026: built and tested on main, **not deployed**. No live call was made (USD 0). One real QA video from a real link is left for the lead after the deploy (cap USD 0.50).

A creator pastes a link (a blog post, an article, a docs page, a product page) and gets a video made from it. The page's main text becomes the **source text** of the video, exactly like an attached document. This file is the design, the security model, the limits, the data rules, the API and the notes for the phone apps.

## 1. What the creator sees (web app)

1. They paste a link into the Create box. A link pasted **on its own** turns into one quiet chip under the box; the box keeps their own words ("a one-minute video for our newsletter"). A sentence that happens to contain a link stays a sentence.
2. The chip says "Reading the page…" with the site name, then **"Use this page"** with the page's title, the site and the word count. One remove button (44 pt). No dialog, no question.
3. A page we cannot use says why in one plain line in the same chip, with "Nothing was charged": behind a subscription, needs a sign-in, the site asks automated readers to stay away, too little text, only works inside a browser, not found, too large, a file and not a page, the site did not answer (this one offers "Try again").
4. Create works as with an attached text. A long page shows what its pages cost before Create.

One source text per video: a link replaces an attached text and the other way round (the same slot). A link is not offered while a presentation is attached. Photos and videos can be attached next to a link (they are the pictures).

Screenshots (local dev server, system Chrome, every API call mocked, phone 390 px and desktop 1440 px, light and dark, English and Spanish): `test-evidence/artifacts/2026/12/*web_link_r475*` (see the evidence record `web-link-browser-r475`). Script: `frontend/scripts/check-web-link.mjs`.

## 2. How it works

```
paste  ->  POST /users/{user}/decks {format: "web", url}          (decks_api.web_page, the existing decks function)
             normalize + validate the address                      common/web_source.normalize -> engine/netsafe.check_page_url
             fresh stored copy (15 min)?  -> answer it, no fetch   common/web_source.prepare
             daily count (40 pages a person)
             robots.txt of the site                                common/web_source.robots_allows
             GET the page, strict fetcher                          engine/netsafe.fetch_page
             main text, title, site, date, language                common/web_extract.extract (standard library only)
             is it really a page of text?                          common/web_source.judge
             store text.json + status.json (format "web")          uploads/<user>/decks/<id>/   (the attached-document shape)
           <- {deck: {id, status: "ready", kind: "document", doc: {pages, words, credits}, source: {url, title, site, published, lang}}}
create ->  documents: [{id, role: "reference"}] and/or web_address: "<url>"
             launcher: common/documents.parse / resolve            no network here; the id comes from the address
             quote, price token, safety gate on the text           unchanged document code
             planner: one fenced <document_data source="web"> block (engine/handlers/plan_handler.attach_documents)
```

**Reuse.** Nothing downstream is new. A read page is a reference document: the quote (`quote_api`), the price token, the safety gate on document text (`sf_launcher.document_safety`), the planner block (`documents.planner_text`), the two-day expiry and account deletion all run the code attached documents already use. New code: the strict fetcher, the extractor, the glue (`common/web_source.py`), one branch in `decks_api.create`.

**No new stack resource.** The fetch runs in the decks API function (already there with `deckToVideo`), which is not in the converter's no-route VPC, so it reaches the internet the same way the engine's fetches do (stock pictures, archives). Its timeout went from 15 to 28 s (the API allows 29). It reads the runtime knobs through its own default policy. Main stack: 420 resources on QA and 427 on production, before and after. No layer change: the extractor uses `html.parser` from the standard library.

**The document id is the address.** `id = sha256("web\n" + normalized address)[:16]` under the person's own prefix. "The same link again" is therefore the same document: the chip, the price check and Create read one stored text, and a link read less than 15 minutes ago is not fetched again. After 15 minutes a new paste reads the page again (it may have changed). Create accepts the stored text for as long as it exists (two days).

**Extraction** (`common/web_extract.py`, no model, no dependency): the page becomes a small tree; scripts, styles, forms, navigation, footers, asides, frames, media and everything hidden are dropped while parsing; paragraphs give points to their parents, link-heavy blocks and blocks named like comments, sharing, related stories, cookie or sign-up boxes lose; `<article>` and `<main>` get a bonus; the winner is written in reading order (headings as `## …`, paragraphs, list items, table rows, code blocks). When a page ships its full text as structured data (`articleBody`) and shows less as markup, the data is used. Title, site, date and language come from the page's metadata and are cleaned to short plain lines. Pages in Windows-1252, ISO-8859-x, Shift_JIS, UTF-16 and unlabelled pages are decoded (BOM, header, meta tag, then UTF-8, then Windows-1252).

**Thin or blocked pages are refused, never made into a video** (`web_source.judge`, in this order): the page says "noai"; it moved us to a sign-in address or is a password form with little text; a "verify you are human" page; paywall metadata or "subscribe to keep reading" with under 300 words; fewer than 80 words (with "turn on JavaScript" or an empty app shell: "only works inside a browser"; else "too little text"). An HTTP error status is never read as a page, whatever words the error page has.

## 3. Security model

The address is typed by a person but points anywhere, so the fetch is treated as hostile input end to end.

| Risk | What stops it | Where |
|---|---|---|
| Reaching our own network (SSRF): cloud metadata 169.254.169.254, loopback, private ranges | Only `http`/`https`, only ports 80/443, no user or password in the address, **no IP-literal host in any spelling** (dotted, one number, hex, octal, short, IPv6), no internal names (`.internal`, `.local`, `localhost`, …). The name is resolved **once**; **every** answer must be a public address; the socket connects to exactly that checked address | `netsafe.check_page_url`, `resolve_public`, `_pinned_transport` |
| IPv6 wrappers around a private IPv4 address | v4-mapped, v4-compatible, 6to4, NAT64 and Teredo addresses are unwrapped and judged by the inner address; unique-local, link-local, site-local, multicast, documentation and reserved ranges are refused; carrier NAT 100.64/10 too | `netsafe.ip_is_public` |
| DNS rebinding (public at the check, private at the connect) | There is no second lookup: the connection is pinned to the checked address, TLS still verifies the certificate against the host name | `_PinnedHTTPS` |
| Redirect to a private address | Redirects are followed by hand, at most 3, and every hop passes all checks above again; https never falls back to http | `fetch_page` |
| Huge answers, gzip bombs | 2 MB as downloaded (declared length and real count), 6 MB after unpacking, each inflate step capped, so a bomb costs at most one cap of memory | `_read_capped` |
| Slow sites | 6 s per socket step, 12 s for the page, 4 s for robots.txt, 20 s in all | `fetch_page`, `web_source.read_page` |
| Wrong content | Only `text/html`, `application/xhtml+xml`, `text/plain`. A PDF or Word link gets "this is a file: download it and attach it" (the file route has the sandboxed converter; the web route never opens files) | `fetch_page` |
| Tracking, credentials | No cookies (none stored, none sent, not even between redirects), no Authorization, no Referer; the User-Agent says who we are (`videomk/1.0 …`) | `fetch_page` |
| Abuse as a fetch proxy | Signed-in people only, their own prefix only, 40 pages a day each; the answer never contains the page text (only title, site, counts), so the route cannot be used to read internal or external pages back | `decks_api.web_page` |
| Parser abuse | Node and depth caps, iterative tree walks, no recursion on page depth; text capped at 300,000 characters | `web_extract` |
| Prompt injection | See below | |
| Markup in titles (XSS) | Title and site are cleaned to plain text on the server and again in the browser, and rendered as text | `web_extract.one_line`, `webLink.parseSource`, `LinkChip` |

**Prompt-injection hygiene.** The page is untrusted data and can never change rules:

- **Hidden text is never read**: `hidden`, `aria-hidden`, `display:none`, `visibility:hidden`, zero font size or opacity, off-screen positioning, screen-reader-only classes, comments, scripts, `<noscript>`, `<template>`. Zero-width characters, direction overrides and Unicode "tag" characters are removed.
- The text goes to the planner inside the **one fenced `<document_data>` block** documents already use; fence-like tags inside the text are removed (`documents.fence_clean`), so the page cannot close the block or pose as the request.
- The page's own title, site, date and address go **inside** the fence. The line before the fence is our fixed sentence and holds nothing that came from the page. It says the block is data, that the person's request wins, and that settings, voice, length, price and safety rules cannot be changed from inside.
- The safety gate reads the page text before any charge, as for documents.
- Codecs that transform text (UTF-7 and similar) are never honoured, so markup cannot hide from the extractor.
- The Creative Brief takes the source from the typed field only, never from words in the request or the page.

Visible text that tries to instruct the model stays in the block as what it is: text of the page. The fence and the fixed line are the defence, as for any uploaded document.

**Logs.** The address, the title and the text are never logged: outcome code, word count, time.

## 4. robots.txt, paywalls, copyright

- **robots.txt is respected** (RFC 9309) for the agent `videomk` and `*`. No file or a 4xx: allowed. A 5xx or no answer: the page is not fetched and the creator is told the site did not answer. A `noai` / `noimageai` robots meta tag or `X-Robots-Tag` header is also a refusal.
- **Paywalls and sign-in walls are not worked around.** We fetch as an anonymous reader with no cookies; what an anonymous reader does not get, we do not use. The creator is told to paste the text they have the right to use.
- **Copyright position.** A video made from a page is a **transformation with attribution**: the page is always retold in new words at the length asked ("brief" mode). "Narrate it word for word" is **not offered for web pages**, even when the words ask for it (it is offered for a creator's own attached text). The planner is told to keep names, numbers and dates exact, to quote only short marked passages, and to name the source once by its site name. The video row keeps the address, title and site (`documents_used[0].source`) and the delivery record has a `Source` line, so the apps can show "Source: <site>".
- **The page's pictures are never used.** Only text is extracted and stored; no image address survives extraction (tested). Pictures come from the creator's own media and the licensed sources the engine already uses.
- The creator remains responsible for having the right to make a video from the page (the Terms' content clause covers what they submit; a sentence naming links is an open point for the lead, section 9).

## 5. Limits

| Limit | Value | Where |
|---|---|---|
| Address | http/https, ports 80/443, at most 2,000 characters, a public host name | `netsafe.check_page_url` |
| Redirects | 3 | `netsafe.PAGE_MAX_REDIRECTS` |
| Size | 2 MB downloaded, 6 MB unpacked | `netsafe.PAGE_MAX_BYTES`, `PAGE_MAX_UNPACKED` |
| Time | 20 s in all | `web_source.TOTAL_S` |
| Types | HTML, XHTML, plain text | `netsafe.PAGE_TYPES` |
| Least text | 80 words | `web_source.MIN_WORDS` |
| Most text kept | 300,000 characters (a longer page is cut, not refused); the planner reads the first 36,000 (knob `doc_planner_max_chars`), like a document | `web_extract.MAX_TEXT_CHARS` |
| Pages a day | 40 per person (cache hits are free); env `WEB_PAGES_PER_DAY` | `decks_api.DAILY_WEB` |
| Cache | 15 minutes per person and address | `web_source.CACHE_S` |
| Sources per video | 1 (a link or a document) | `documents.MAX_DOCUMENTS` |
| Switch | knob `web_address_on` (default on; `plans_admin.py config set web_address_on false` hides the capability and refuses new reads at once, no deploy); needs `deckToVideo` on the stage | `web_source.enabled` |

## 6. Cost and credits (R358)

- **Fetching and extracting costs no model call.** It is a few seconds of the decks function: well under USD 0.0001 a page. Nothing is charged for a read, and nothing for any refusal.
- **The planner reads the page exactly as it reads an attached document**, so the price is the document price, by length: a page of text is 450 words; the first 10 pages (about 4,500 words) are included, then **1 credit per started 10 pages** (knobs `doc_free_pages`, `doc_pages_per_credit`). A 9,000-word long read costs 1 extra credit, a 45,000-word page 9. The chip shows this before Create, the quote has it as the existing `documents` line and the price token binds it.
- The planner's cost is bounded like a document's: it reads at most 36,000 characters, whatever the page length. No new cost column and no new margin-report line are needed: there is no new paid path; the plan step's cost is inside `cost_usd` as before.
- Tested: `test_a_page_costs_what_a_document_of_its_length_costs` (page and credit table), `test_a_long_page_is_cut_at_the_document_limit_not_refused`, and the route test (credits in the answer).

## 7. Data, retention, GDPR

- **What is stored:** the extracted text, its counts and headings, and the source facts (address, final address, title, site, date, language, fetch time), in `uploads/<user>/decks/<id>/text.json` and `status.json`. Never the HTML, never pictures, never cookies.
- **How long:** the same as attached documents: the two-day lifecycle rule of `uploads/`. The video row keeps `documents_used[0].source` (address, title, site) with the video, as it keeps the request text.
- **Deletion:** `uploads/<user>/` and the video rows are already covered by account deletion (`account_deletion.COVERED_BUCKETS`, tested in `test_deck_cdk.py`); the daily counter `web:<user>` expires by its TTL after three days.
- **Personal data:** a public page can contain personal data of third parties. We process it only at the creator's request, to make their video, keep the text two days, and do not build any index or profile from it. A pasted address can itself reveal an interest of the creator: it is stored only in their own files and video row, is never logged, and is not put in the workflow input (the workflow sees the document id, the kind and the site name).
- **Outbound request:** the site sees our server's address and User-Agent, never the creator's address, cookies or identity.

## 8. API

Contract in `docs/CREATE_API.md` ("Web address as the source of a video"). In short:

- `capabilities.web_address`: `{max_mb, min_words, max_chars, per_day, types}`; absent = do not offer links.
- `POST /users/{user}/decks` with `{"format": "web", "url": "https://…"}` → 200 `{deck: {id, status: "ready", format: "web", kind: "document", slides: 0, doc: {role_suggested: "reference", pages, words, chars, has_text, can_deck: false, credits}, source: {url, title, site, published, lang}}}`. Refusals: `{code, message}` with `web_bad_address` / `web_not_public` (400), `web_too_many` (429, `Retry-After`), `web_unavailable` (404), every other `web_*` code 422. `message` is localized (X-Locale).
- `GET /users/{user}/decks/{id}` answers the same document, with `source`.
- Create and quote: `web_address: "https://…"` (validated; never fetched there) and/or `documents: [{id, role: "reference"}]` with the id from the read. Both together are fine when they name the same page. A link that was never read or has expired: `deck_missing` (read it again). The quote's `documents[0]` gains `source` and always says `mode: "brief"`, `mode_source: "web"`.
- Creative Brief: field `source` = `web_page` (from the typed field); delivery record line `Source: web page, <site>`.

## 9. Open points

1. **One real QA video** from a real link after the deploy (lead; at most USD 0.50; program cap USD 5.00).
2. **Showing the source to viewers.** The planner is asked to name the site once; whether it does so reliably needs that one live video. A fixed "Source: <site>" line under the video in the apps (from `documents_used[0].source`) is a small follow-up and is the reliable form of attribution.
3. **Terms wording**: one sentence that a creator must have the right to use a page they link, and that we retell and attribute. Needs the owner or counsel.
4. **PDF links** are refused with "attach the file". Routing them into the converter is possible (2 MB cap would apply) but was left out to keep the web route free of file parsing.
5. **Pages that need JavaScript** are refused. Rendering them would need a headless browser: a new function, real cost and a larger attack surface. Not planned.
6. `engine/netsafe.fetch_bytes` (stock, archives, search) still uses the older check-then-connect helper. It only talks to a fixed list of services, but it could move to the pinned connection in a follow-up.
7. Links inside a sentence ("make a video about https://…") stay text. A quiet "use this page?" offer is a possible follow-up.

## 10. Notes for the phone apps (no build was made)

Both apps already have the attached-text chip and the `decks` journey (R408). The link is the same slot with a shorter journey. Exact changes:

**Shared rules (both platforms)**
- Offer links only when `capabilities.web_address` is present.
- A paste (or a share-sheet text) that is exactly one `http(s)` address, with no spaces, no user/password, no port, a host with a dot that is not an IP address or a local name → do not insert it in the prompt; start the link journey. Anything else: today's behaviour.
- Journey: state `reading` (show "Reading the page…" and the host without `www.`) → `POST /users/{user}/decks` body `{"format":"web","url":<pasted>}` with the usual auth and `X-Locale` headers, timeout 35 s → 200: state `ready` with `deck.id`, `deck.doc` (same parser as documents) and `deck.source`; non-200: state `error` with `code` (fallbacks: 401/403 `auth`, 404 `web_unavailable`, 429 `web_too_many`, else `network`). No polling, no upload.
- Ready chip: kicker "Use this page", title = `source.title` (2 lines at most), line "`{site}` · `{words}` words", when `doc.credits > 0` the cost line, one remove button (44 pt, label "Remove the page"). **No** script/notes switch and no preview for a link.
- Error chip: the sentence for the code, then "`{site}` · Nothing was charged.", remove button; "Try again" only for `web_site_error`, `web_timeout`, `deck_missing`, `deck_not_ready`, `network`.
- Quote and Create bodies: `documents: [{id, role: "reference", mode: "auto"}]` plus `web_address: <pasted address>`. A Create/quote refusal with `deck_missing` puts the chip in the `expired` error with "Try again" (reads the page again).
- One source per video: a link replaces an attached text and the reverse; no link while a presentation is attached.
- Accessibility: announce "Reading the page at {site}" and "Web page attached: {title}"; after remove, focus returns to the prompt. Dark mode: the chip uses the surface-2 / primary-container / warning-container tokens of the document chip.
- Strings: the 26 keys `deck.link.*` of `frontend/src/i18n/app-create.en.json` / `.es.json` (same English and Spanish text; add the other app languages through the usual string process).

**iOS** (`mobile/ios`): add `web_address` to the capabilities model; a `LinkSource` struct (`url, title, site, published, lang`) and `readLink(url:)` beside the decks client; a `.reading(name:)` case in the document journey's state; `LinkChipView` beside the document chip view; paste detection in the prompt field's `onPasteCommand` / `UIPasteboard` change handler and in the share extension's text path; `webAddress` in the quote and generate request encoders. Tests in the core package for the sole-link rule, the answer parser and the code-to-string table (mirror `frontend/src/lib/webLink.test.tsx`).

**Android** (`mobile/android`): the same pieces: capabilities field, `LinkSource` data class and `readLink` in the decks repository, a `Reading` state in the document journey, a `LinkChip` composable beside the document chip, paste detection in the prompt `TextField` (`onValueChange` diff or `OnReceiveContentListener`) and the share-intent text path, `web_address` in the quote and generate bodies, the same unit tests.

## 11. Tests and evidence

- `backend/tests/test_web_address_r475.py`: 291 cases, no network (fake resolver and transport; pages in `backend/tests/fixtures/web/`, written for these tests in the shape of a news article, a blog post, a docs page, a product page, a paywall stub, a JavaScript shell, a soft 404, a login wall, an injection page; the huge page, the gzip bomb and the non-UTF-8 pages are built in the test). SSRF matrix: 55 non-public or invalid addresses directly and 53 of them again behind a host name, 51 refused address spellings, internal names, mixed DNS answers, rebinding, the pinned connection, 12 redirect targets, chains, loops.
- `backend/tests/test_deck_cdk.py::test_the_decks_api_can_read_a_pasted_link_without_any_new_resource`.
- `frontend/src/lib/webLink.test.tsx` (19) and `frontend/scripts/check-web-link.mjs` (86 browser checks: paste, reading, ready, refusal, remove and focus, 44 pt target, contrast 4.5:1, 14 px text, no horizontal scroll, the request body, Spanish).
- Records in `test-evidence/` by `web-address-r475-agent`.

## 12. Why this shape

- **A document, not a new source type**: every rule a creator's text already obeys (price, safety, fence, expiry, deletion) applies with no second implementation to keep in step.
- **The server fetches, never the browser**: one place to enforce the security model, no cross-site requests from the app, the same behaviour on web and phones.
- **Read at paste time, not at Create**: the creator sees the title and any refusal before they pay, and Create never waits on someone else's server.
- **Deterministic extraction**: free, testable on recorded pages, and nothing a page says can steer it.
- **Retell, never recite**: the honest product and the safer legal position.
