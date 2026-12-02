# Create draft: stale text and 11 videos (R373)

Owner report, 2 Dec 2026, Android: "New video" opened Create with an old long prompt ("Use my recording as a whiteboard lesson. Cut me out on a black background...") and 11 videos he had not just picked, Auto length "about 5:15 min".

## Root cause (Android)

Nothing ever ended a draft except sending it or deleting its words. Three layers kept it alive with no age limit.

1. **The composer is one in-memory object per app run.** `ComposerViewModel` (`ui/ComposerViewModel.kt`) holds `text`, `options`, `photos`, `library`, `clips`, `draftWhole`, `lengthPick`. The close X and Back call `onClose()` only (`CreateScreen.close()`, comment: "back is never destructive and never asks: the draft stays for the next visit"). Opening Create from "New video" (`FloatingBar.onNew`, `LibraryScreen.newVideo`) calls `openCreate()`, which reset only the options and `lengthChosen`, never the text or attachments. So the draft written days ago (app kept in the background, never killed) was simply still there. `lengthPick` (Auto) was never reset either.
2. **Draft files survive a killed app with no age.** `restoreDraft()` (called from `init` and `openCreate`) re-attached every photo in `filesDir/create_draft` (journal) and, through `restoreWhole()`, every whole video of the app's whole-video queue (`container.wholeVideos.queue`) that no saved request had taken. That is where the 11 videos came from: whole videos picked in an earlier session and never sent stay in that queue (it keeps uploading them), and each restart put them back into whatever Create the person opened next. Auto length then asked the server for a quote over 11 videos (5:15 min).
3. **A new pick merged with the old draft.** The picker, `addLibrary` (My media "Make a video": `makeVideoFrom` called `addLibrary` then `openCreate`), the remix, the starter ideas and "Edit and send again" all added to what was there. Only the R357 de-duplication prevented exact repeats.

What was already right: after the 202 / queued, `clearAfterSend()` clears text, photos, library, clips, whole videos, review state (`takeForSend`, `create()` Accepted branch). The bug was not "not cleared after a start", it was "never cleared otherwise".

There is no "Share to VideoMK" entry on Android (no `ACTION_SEND` receiver for media in the manifest or code), so nothing to change there; it would have to call `startFresh`.

## Fix (Android)

New pure rule `core/DraftPolicy.kt` (unit-tested in `DraftPolicyTest`):

- `DraftPolicy.MAX_AGE_MILLIS` = 30 minutes; `isYoung(leftAt, now)`.
- `onOpen(entry, hasDraft, leftAt, now)` returns `Clean`, `DropSilently` or `OfferContinue`. `NewVideo` with a draft left under 30 min ago: offer. Older, or nobody left it (unknown age): drop silently. `Prefilled` (My media "Make a video", remix, "Edit and send again", example, starter idea): always drop, then start with the new content.
- `afterStart` = everything empty. `trayForPick` = a pick never merges with restored items unless the person tapped Continue; the same item is never in twice (R357). `restoreAll(meta, now, attachmentsOnDisk)` = a restore is all or nothing.

`ComposerViewModel`:
- `markLeft()` (close X, Back, app to the background `ON_STOP` while Create is shown): stamps the leave time and stores `DraftMeta` (time, words, options as `CreatePrefs` json) in SharedPreferences `create_draft_meta`. An unanswered banner does not renew the age. `markReturned()` (`ON_START`): the draft is in use again, no age.
- `openCreate()` (New video) applies `DraftPolicy.onOpen`. Offer: sets `draftOffer`, keeps everything as it is. Otherwise `resetOptions()` (options, `lengthChosen`, `lengthPick`, touched).
- `startFresh(stored)` = `dropDraft()` + `openCreate()`; used by `makeVideoFrom`, remix, edit-and-send-again, examples, starters (`Root.kt`, `LibraryScreen.kt`). The add happens after the clean start.
- `continueDraft()` / `startNewDraft()`: the banner's two buttons. Start new drops memory, files, whole-video uploads, stored meta.
- `restoreDraft()` (cold start): nothing is attached by itself any more. If a young `DraftMeta` and files exist, they wait as a pending draft and the banner is shown on Create; Continue brings back words, options and photos and whole videos together. Anything else (too old, files without a left draft such as the 11 videos, other account) is removed: photo files deleted, journal cleared, untaken whole videos removed from the queue (upload stops).
- `clearAfterSend()` additionally clears the offer, the leave time, the stored meta and `lengthPick`.
- `CreateScreen`: `DraftBanner` ("Continue your draft?", buttons "Continue" and "Start new", neither focused or automatic, polite live region) above the scroll area; while it shows, the content is locked and dimmed (`locked || draftOffer`) so nothing can be typed or attached, hence never mixed. Strings in `values` and `values-es`.
- The X: it keeps the draft as a young draft (simplest; no dialog), as Back already did.

Limits: a cold restore brings back options from the remembered defaults format (`CreatePrefs`), which does not carry the Auto-length flag, so Auto is re-derived from what is attached. A draft is only stored when the person leaves (X, Back, background); a kill while typing in the foreground loses the words and, by the all-or-nothing rule, the files too.

## iPhone audit (not changed)

Same bug, worse in one way. `CreateModel.open(...)` (`mobile/ios/VideoMK/CreateModel.swift`): "A draft ... is kept: closing never asks" and `if prefill == nil, ..., hasEdits { return }`, so a plain New video keeps the old words, photos, clips and whole videos with no age. `photos.restoreDraft()` (`PhotoAttachments.swift`) and `WholeVideos.restoreDraft(taken:)` bring back files from disk after a restart with no age; the prompt itself is memory only. Prefilled opens (examples, Make another, Try again) already start fresh. After a start `clearAfterSend` clears everything. Needs the same `DraftPolicy` port (a separate task; more than a few lines with the banner UI).

## Web audit (not changed)

No bug. `Composer.tsx` keeps the draft only in React state of the `/new` page: no draft in `localStorage`, `sessionStorage` or IndexedDB (only `vmk_v2_coach`, `vmk_compose_library` and `vmk_media_selection`). The My media handoff (`vmk_compose_library`) is read once and removed (`readHandoff`), the selection key is removed after a send. A reload or a new visit to `/new` starts clean; the draft is lost on reload (acceptable, no stale content).

## Needs a device check

Banner on a real phone: leave Create with text via X, reopen within 30 min (banner, Continue brings words, options, attachments back; Start new empties); reopen after 30 min (clean); kill the app with a left draft and reopen (banner, then Continue or Start new); My media "Make a video" with an old draft (clean, only the picked items); TalkBack reading of the banner; leftover whole videos from an old session are removed after a restart.
