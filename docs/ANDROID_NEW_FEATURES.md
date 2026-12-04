# Android: the web's new features, built natively (4 Dec 2026)

Built by the Android build agent in one sequential mobile job (the only mobile build running), Kotlin and Jetpack Compose on the app's own kit (`VmkRow`, `VmkGroup`, `PrimaryButton`,
`TonalButton`, `TextAction`, `GlassIconButton`, `SheetHeader`, the Video settings sheet, the credit card of R340). The twin of `docs/IOS_NEW_FEATURES.md`: same rules, same server contracts,
same English and Spanish words. Every feature is shown only when the server says it is available; against an older server (absent keys) the app is exactly what it was.

**Play internal testing: versionCode 484786** (4 Dec 2026, 18:40Z, QA backend, same flags and signer as 484785; track answers `[484786]`). Built from `1ba28be7`: Korean and Japanese
selectable in Settings > Language (`AppLocale`, `locales_config.xml`, dictation `ko-KR`/`ja-JP`, sign-in `lang=ko|ja`), and Dynamic motion greyed with the reason under reduced
motion (R530 patch). Not yet checked on an emulator in ko/ja (docs/I18N_KO_JA_MOBILE_NOTES.md lists what to look at).

**Play internal testing: versionCode 484785** (QA backend, `-PvmkReleaseBackend=qa -PvmkCreateV2=true`, signed with the upload key, SHA1 29:D5:E6:37...), uploaded with `fastlane supply`
at 11:01Z on 4 Dec 2026 and confirmed on the internal track (`google_play_track_version_codes` answers `[484785]`). Built from `08b05329`.

## Per-feature status

| # | Feature | Status | Where |
|---|---|---|---|
| 1 | Consent wording v2 (R462) | Done, verified live: the switch in Settings > Photos sends `version: 2`; QA stored version 2 (then withdrawn again); a PUT with version 1 answers 409 `consent_version` | `core/Consents.kt` (already 2), `NewFeaturesTest` |
| 2 | Understood lines + "What we did with your request" | Done, verified live (lines, offer Use re-reviews). The delivery record was drawn from the real server fixture (debug hook): no video of the two test accounts has a record yet | `core/Understood.kt`, `ui/CreditConfirmCard.kt` (`UnderstoodBlock`), `ui/MakeAnotherUi.kt` (`DeliverySection`) |
| 3 | Brand kit: Settings > Brand and "Use my brand" | Done, verified live (GET, PUT with preview and the adjusted sentence, DELETE with confirmation; the test account was put back to no brand). Logo upload not exercised on the emulator (no logo file in its gallery) | `core/BrandKit.kt`, `ui/BrandSettingsScreen.kt`, `ui/VideoSettingsSheet.kt`, `ui/OptionsSheet.kt` |
| 4 | Web address ("Use this page") | Done, verified live (es.wikipedia "Masa madre", 1,481 words; a refused read shows the refusal card) | `core/WebLink.kt`, `ui/LinkUi.kt`, `ComposerViewModel.onLinkPaste` |
| 5 | Voice picker, No narration, Pace, Mood and Track with bundled samples | Done, verified live; samples play offline from `assets/previews/` | `core/SoundChoice.kt`, `ui/SoundPickers.kt`, `app/build.gradle.kts` (`vmkPreviewAssets`) |
| 6 | Script mode ("Use your text as written?") | Done, verified live in Spanish (the question, As written re-reviewed, the line "Tu texto, tal como está (30 s)") | `core/Understood.kt`, `ui/CreditConfirmCard.kt`, `ComposerViewModel.answerScript` |
| 7 | Make another (shortcut via the draft; reuse in another shape or language) | Done, verified live (Create filled from `GET videos/{id}/draft`; the real reuse offer, its lines and both sheets). No reuse started (spend cap) | `core/MakeAnother.kt`, `ui/MakeAnotherUi.kt` (`ReuseSheet`), `ComposerViewModel.makeAnother` |
| 8 | Make shorts (peek, find, tick, price, make) | Done, verified live up to the countdown (the stored moments of a recording-led video, frames of the finished video). No short made (spend cap) | `core/MakeAnother.kt`, `ui/MakeAnotherUi.kt` (`ShortsSheet`) |
| + | Dictation: no recognizer beep (owner defect on 484784) | Done; mute/restore verified on the emulator; the real earcon cannot be heard on the emulator (see below) | `core/EarconMute.kt`, `data/DictationController.kt`, `core/LiveText.kt` |

### How it behaves (the differences from iOS are only platform ones)
* **Request plumbing**: `CreateOptions` gains `sound`, `brandOn`, `scriptMode`, `webAddress`; `OptionsRules.forRequest` makes them send-ready (`CreateExtras.sendReady`: a voice of another language, a mood with Music Off, the brand switch without a saved brand, an unknown script answer are never sent). `GenerateBody`, the review's `options`, the quote (`script_mode`, `web_address`) and the saved Create queue carry them. A request that chooses nothing is byte for byte the request of before.
* **Credit card**: "We understood" between the bar and the buttons; countdown 5 s + 1 per line (TalkBack keeps its 10 s); a question makes the card wait (no line, bar, Pause, Start now; As written filled first, Make a video about it outlined, Cancel quiet); leaving the app never answers it; a changed text forgets the answer.
* **Sound**: Voice and Mood open in place (radio marks, never colour alone), one `MediaPlayer` for the sheet (a new sample stops the old, the same button stops it, closing the row or the sheet or leaving the app stops it, a missing file has no button), Pace is a Material 3 segmented control hidden with No narration. A language with fewer than two voices keeps the old read-only row.
* **Brand**: Android has no system colour picker, so the page has a hex field with its own error line, a swatch and a seven-colour palette (each swatch is a 48 dp radio with "Colour #1A73E8" for TalkBack). Fonts are drawn in a stand-in of their face. Logo from the photo picker (re-encoded to PNG, at most 1024 px) or Files (PNG/JPEG/SVG checked by content, 2 MB).
* **Link**: only a paste that is exactly one public address; typing never triggers it; the page and an attached text replace each other; Create waits while the page is read and a read page is enough to create.
* **Make another**: with the reuse offer the language chip names the language the offer would make (it knows the video's own language), the sheets start their countdown on open (a touch on a choice pauses it; Cancel closes), "Make a new version in Create instead" fills Create from the draft. "Make shorts" comes first and hides "As a Short" of a wide video.

## Dictation beep (owner defect, build 484784)
* **Cause** (from the code): `DictationController` restarts the system recognizer after every pause (to keep listening through pauses), and the Google recognizer plays its start/stop sound on every `startListening` / end.
* **Fix**: (1) `EarconMute` mutes the streams the sound plays on (music; notification and system where the phone allows it without Do Not Disturb access; no permission is asked) for the dictation session, only those that were audible, and gives them back 1.5 s after the session ends (stop, error, idle), at once on cancel and when the screen goes away; what it muted is written down first, so a killed app gives it back at its next start. (2) The on-device recognizer (Android 12+) is preferred with or without the shared audio (it usually plays no sound); the long silence settings are kept.
* **Verified on the emulator** (`adb shell dumpsys audio`): music and notification muted while listening; restored at once on Cancel, 1.5 s after Stop, and after a force-stop while listening at the next app start. **The real beep cannot be heard on the emulator.** Owner check on the phone: dictate with pauses of a few seconds; expected: no beep, and music/notification volume is back right after you stop.
* **Plan B** if a beep persists on some phone: remove the restarts: one long on-device session (no `startListening` per pause), or feed our own captured audio (the R291 pipe) to the on-device recognizer continuously so the recognizer never restarts.
* iOS has no equivalent: it uses `SFSpeechRecognizer` (`VideoMK/Dictation.swift`) and plays no system sounds.

## Tests and evidence
* Baseline before any change: `./gradlew testDebugUnitTest` **1517 passed** on `657aa659` (the R485 Backdrop files compiled unchanged; `BackdropTest` passed).
* After: **1546 passed** (recorded as `android-unit` by `android-build-agent`). New: `NewFeaturesTest` (20 tests on the real QA fixtures `capabilities_qa_2026_12_04_{en,es}.json` and `understood_fixture.json`, the same files as iOS: parsers, rules, request bodies, every listed sample is a bundled file, the queue keeps the new choices, consent version 2), `EarconMuteTest` (7, including failure paths and a killed app); `LiveTextTest` updated (on-device preferred). Two existing tests changed: `ComposerLogicTest` (canSend rule kept verbatim) and `LookAwareOptionsTest` (follows R511's picker title "My VideoMK media" / "Mi biblioteca de VideoMK", changed by the lead in `d13c79cb`).
* Emulator `pi35` against QA: 25 screenshots in `test-evidence/artifacts/2026/12/*_android_nf_*.jpg` (record `android-new-features-emulator`): light and dark, English and Spanish, font scale 1.0 and 2.0.

## Critique (looked at every screenshot)
* Good: each feature uses the app's existing language: the credit card keeps its shape and gains quiet lines; the pickers open in place with radio marks and round sample buttons; the brand page is a plain settings page with the app's back bar and the platform's dialog; the link card is the twin of the attached-text chip; reuse and shorts end in the same countdown card as Create. Dark, Spanish and 200 % read naturally (rows wrap, buttons stack).
* Fixed while looking: Create stayed disabled with a read page and an empty box; the shorts sheet kept the height of its loading state so the "Make 2 shorts" bar was below the screen (now full height from the first frame); the reuse sheet showed a statement as a button (now the countdown starts on open, as on iOS and the web); Start now sat in the middle (now on the right like Create's card); in the Spanish app an English video offered "En inglés" while the line said Español (the chip now follows the offer); the closing line was below the corner logo row (now under its switch); the palette wrapped to a second row; the word count was not grouped; idle sample buttons were black.
* Not perfect yet: the language reuse lead says "se traduce al Español" with the server's capitalised label; the refused-link sentence for a missing Wikipedia page was the generic "could not reach the page" (the server answered without a code we know; the card itself is right); the corner logo switch without a logo is a greyed switch with "Add a logo first." rather than hidden; SVG logos are not previewed (Coil without the SVG decoder) but upload fine.

## Known gaps
* No reuse video and no short were started on QA (spend cap): the start calls and their answers are unit-tested against the contract.
* The delivery section was only seen with the real server fixture (debug hook `vmk_debug_open video:<id>:delivery`), because no video of the test accounts has a delivery record.
* Brand logo upload was not exercised on the emulator.
* The share-intent text path for links does not exist (the app has no text share target).
* The real recognizer beep can only be checked on a phone (see above).

## How to test (debug build only; none of this is in a release build)
* `files/debug_hold` or `--es vmk_debug_hold 1`: the credit card's countdown is frozen and Start now, leaving the app, Create's send, a reuse and shorts start nothing. Screenshots never start a paid video.
* `--es vmk_debug_open sound:voice,mood | extras | create | brand | settings | video:<id>[:delivery]`, `--es vmk_debug_link https://...` (as if pasted), `--es vmk_debug_prompt '<text>'`.
* Unit: `cd mobile/android && ./gradlew testDebugUnitTest` (needs `frontend/public/previews` in the checkout; the bundle copies it at build time).

## Android-only strings (Spanish written here)
`brandkit_swatch_desc` ("Colour %1$s" / "Color %1$s") and `brandkit_preview_sample` ("Aa"). Every other new string is the iOS catalog's English and Spanish (`res/values*/strings_newfeatures.xml`).

## R485 Kotlin files
`core/Backdrop.kt` and `ui/BackdropPicker.kt` compiled unchanged in the first build (no compile fixes were needed); the lead's R511 changes (`d13c79cb`) also compiled unchanged.

## Spend
6 review calls on QA (about USD 0.01 to 0.02 in total), one free page read, free brand and quote calls. No video, no short, no reuse.
