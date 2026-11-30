# Library search fix (R273, 30 Nov 2026)

Owner, Android QA build 479411: "I want to search for Switzerland or Wengen or snow peaks in Switzerland, and it just doesn't work. ... I even tried month, May ... It should be doing a quick hybrid search across all the vectors, using metadata filtering together with the vectors."

**Status: server fix and Android fix BUILT AND TESTED, NOT DEPLOYED.** Deploy: the backend stack that holds `library_api` (QA: `videomk-qa`, Lambda `library_api` only; `library_search.py` is imported by `library_api`, `library_ingest` and `library_video` but only `library_api` runs `search()`). No new env var, no schema change, no new permission. Spend USD 0.01.

## Causes (all measured; numbers only, nothing of the owner's content was read)

1. **The search reached the server and succeeded; the server answered with the whole timeline.** The owner's account made 13 searches on 30 Nov (daily cap 400, so no 429). API Gateway 5XX = 0 between 11:30 and 11:55 UTC, 4XX = 1 (not attributable: the library API logs nothing per request); `library_api` Lambda durations 1.2 to 3.6 s for five invocations around 11:36 to 11:44, the rest under 0.3 s.
2. **Why "switzerland" and "Wengen" showed the timeline.** The small model reads a question into text, dates and places, and places may only come from the library's own places. The owner's library has **0 of 259 items with a place** (country or place key), while 254 have a capture date: the photos came in without GPS. So "switzerland" is not a known place, and the model's own rule says "leave text empty when the question only names a place". Measured with the real model: `switzerland`, `Wengen` -> `{"text": "", "from": null, "to": null, "places": []}`. No text and no filter means "timeline mode with no filters": all 257 items newest first with the full counts (All 257, Photos 224, Videos 33), exactly the screenshot. The same on the deployed API with my test account (8 pictures, no location): mode `timeline`, 8 of 8, no chips.
3. **"snow peaks in Switzerland" works but weakly:** the model answers text "snow-capped mountain peaks", no place, so a pure vector search runs (works, but a date or place filter that matches nothing hid everything: "snow peaks in March 2030" returned 0 on the deployed API).
4. **"May":** the model reads it as 2026-05-01 to 2026-05-31 and the server answers the filtered timeline correctly (the owner's library has 162 items taken in May 2026; my test account got exactly its May pictures). I could not reproduce "May does nothing" on the server. If the screen really showed no change, the client was the only thing left; see 6. Without the model, "May" used to become the search text "may" (fixed).
5. **Vectors are fine:** the owner's account has 257 vectors for 257 ready items (224 photos + 33 videos), 0 items flagged "no vector"; the whole QA index is 371 vectors. Embeddings are written at ingest (Cohere Embed v4), my test uploads got 8 of 8.
6. **Client (Android, shared by the picker sheet and the Media tab: one `MediaViewModel`, one `MediaSearchBar`):** typing already searched after a 400 ms pause, but (a) the keyboard's Search key did nothing, (b) while a question ran and when it **failed**, the old timeline stayed on screen (a failure only set a 4 second notice), (c) a refresh of the timeline (poller, pull, screen return) could paint the timeline back over a typed question, (d) a slow older answer could overwrite a newer one, (e) the spinner could stay on after a cancelled search. The collection chips do not interfere (tapping one clears the search by design). iOS already shows an honest failed state, debounces and clears photos on failure; the web kept the old list on a failed search (fixed, small).

## What changed

Server (`backend/lambdas/common/library_search.py`):
- A word no filter explains (not a stop or generic word, not a year or month, not part of a known place) is searched as meaning: `switzerland`, `Wengen` now run a vector search with `understood.text` and a topic chip. A generic question ("my photos and holidays") is still the timeline.
- A place or date filter that would leave nothing is let go (place first, then dates) and the words are searched as meaning; `understood.relaxed` names what was let go and those chips disappear.
- Collections: a collection whose name words are in the question (or the question's content words are in its name) comes first, ahead of video-description literal hits and the vectors, as a removable chip (kind `collection`; dropping by label works). Only the caller's own collections are read.
- Video literal hits now also run when the text came from the fallback.
- Without the model: months are read by pattern (a month without a year is its latest one up to today) instead of becoming text.
- The parse prompt now says a place not in the list stays in `text` (code does not depend on it).
- Known limit: a month with no year picks the latest such month; "May" in a year with no May photos is an honest empty timeline with a date chip.

Android: Search key asks now; grid is empty (skeleton) while a question runs; a failure shows "The search did not work" with the server's message and "Try again", the question stays in the field; the timeline never paints over a typed question; stale answers are ignored; spinner reset on clear; one line "Nothing matched X, so these are the closest matches." when the server let a filter go (en and es). Web: failed search shows the existing `media.search_error` text with a retry (page and picker).

## Verification

- Backend: `backend/tests/test_library_search_r273.py` (11 tests, moto, fake embedder, fake parser) plus the 40 library tests: 51 pass.
- Android: `MediaSearchViewModelTest` (10 tests: answer replaces list and counts, failure state and no repaint by refresh/pull, loading state, empty answer, stale answer, clear, chip drop keeps kind, `relaxed` parsing, debounce fires once, picker shares the path) with the Media, Media videos and waits, Localization and Strings tests: 92 pass. No Compose UI test (no device here): the Search key wiring and the new states in `MediaBody` are compile-checked only.
- Live on QA, throwaway user, 8 stock pictures (alps, beach, cat), no location, 7 questions x 2 states, deployed API vs this checkout on the same table, vectors and models (`scripts/r273_live_library_search.py`): before, `switzerland` and `Wengen` = timeline 8 of 8, `snow peaks in March 2030` = 0; after, all semantic with the alps pictures first, a collection called Wengen (holding a beach and a cat picture) first for `Wengen`, the 2030 date let go. Latency 0.6 to 1.9 s deployed, 0.8 to 2.2 s locally (the small-model parse is about half of it).
- Not verified: the owner's real library results (not touched), whether Cohere ranks Swiss peaks above other mountains on his photos, the web change (no vitest here; `tsc` shows no error in the three files), iOS (no change).

## Location data on Android (options, nothing broad added)

The Android docs (developer.android.com/training/data-storage/shared/media) say: with scoped storage "the system hides location information by default"; to read unredacted EXIF the app (targeting Android 10+) must declare `ACCESS_MEDIA_LOCATION`, request it at runtime, and open the photo through `MediaStore.setRequireOriginal(uri)`; "there is no guarantee" the app has access, it needs the person's explicit consent. The photo picker page says nothing about location. The app today declares no such permission and reads EXIF from the picked copy, which fits 0 of 259 places with dates present. Not stated in the docs, so unverified: whether `setRequireOriginal` works on photo picker URIs.
1. `ACCESS_MEDIA_LOCATION`: a runtime permission, no store restriction I could read here; affects only location inside files the person already picked. Needs a device test on picker URIs first.
2. Server-side place from the picture at ingest (small vision model on the thumbnail, country level only): about a tenth of a cent per photo, wrong sometimes, needs the consent sheet.
3. Do neither now: meaning search now finds "snow peaks" and the place word as meaning; collections named like places cover the rest.
Recommendation: 3 now, then test 1 on one device (a 10 minute experiment); 2 only if 1 fails.

## What is left

Deploy `library_api`. Month words without a year across all years; searching inside a collection chip; Compose UI test for the Search key; web test run; the parse model costs about half the latency (could be skipped when the question has no date word and no known place).
