# Android release smoke (R286, 30 Nov 2026)

Debug builds and unit tests cannot catch R8, manifest-merge or release-only faults, so every Android build that goes to Play is smoke-tested as the signed, minified APK first.

## Before every upload to Play (signed-out smoke, about 40 seconds)

```
/tmp/build_android_apk.sh <versionCode>            # signed, minified release APK
mobile/android/scripts/release-smoke.sh /tmp/vmk-and-build/mobile/android/app/build/outputs/apk/release/app-release.apk 20
```

It installs the APK, clears app data, starts the app from the launcher intent, waits (default 20 s), then asserts: the process is alive the whole time, `MainActivity` is in front, `dumpsys activity exit-info` has no new crash / native crash / ANR / low-memory exit, and logcat has no `FATAL EXCEPTION` or `ANR in`. Exit 0 pass, 1 fail (it prints the fatal stack). `--keep-data` as the third argument keeps the saved state, which is how to test an upgrade over an older build. It needs no credentials and prints no secret.

The signed-out run does NOT cover a saved upload queue. Signed-in and queue scenarios (below) were run by hand on 30 Nov 2026 and are not scripted, because signing in goes through the Cognito hosted page in Chrome.

## What the R286 investigation found

Owner report: the app "opens for 1 or 2 seconds and closes", from a notification and from the launcher, with hundreds of videos in the upload queue; no crash dialog.

Reproduced on the release build 480999 (emulator API 35, signed in, queue saved): every launch died about 1.5 s after the first frame; exit-info `reason=4 (APP CRASH(EXCEPTION))`, thread `OkHttp Dispatcher`. Retraced with the build's mapping file: `RawSourceGone` thrown by `UriRawSource.open` inside `OkRawUploader$PartBody.writeTo`. Cause: the part upload reads the phone's file inside an OkHttp request body, which runs on OkHttp's dispatcher thread. For any exception that is not an `IOException` OkHttp cancels the call and re-throws it on that thread, uncaught, so the process ends. `RawSourceGone` was a plain `Exception`. It is thrown when the file cannot be opened: the original was deleted or moved, or the picker's read grant is gone (Android keeps at most 512 persisted grants per app and drops the oldest; the app's `takePersistableUriPermission` is wrapped in `runCatching`, so a failure is silent). The queue resumes at every launch, so every launch hit the same video and died again. Every notification tap is the same explicit `MainActivity` intent (no extras), so a notification tap and the launcher take the same path.

Trigger used: deleting the source files (`rm` in Movies) while their upload was running; the system then refuses the document URI ("Permission Denial ... MANAGE_DOCUMENTS"). The grant-cap route was NOT tested; it ends in the same code.

Fix (commit 35e3792c): `RawSourceGone` is an `IOException`; both request bodies wrap any other exception into an `IOException` (`ioOnly`). The queue then marks that one video "file gone" (tile text: "This video is not on your phone any more"). Proven on release build 481000 installed over the crashing state: starts, stays alive, three tiles show "not added", no new exit. Regression test `RawSourceGoneCrashTest` (real uploader, local server, fails if an exception escapes on any thread): 4 of 4 fail without the change, pass with it.

## Scenarios run on the release build (emulator `pi35`, API 35, signed in with a throwaway QA account)

| Scenario | Result |
| --- | --- |
| (a) signed-in cold start, force-stop and start | alive, no crash |
| (b) 40, then 23, then 13 generated videos through "Choose many at once" (two of 119 MB, three of 634 MB) | queue works; one video of the first batch ended "We could not add this video" (not investigated, not a process death) |
| (c) background during upload, 50 s | foreground service `dataSync` started from the background and ran, notification shown, process alive |
| (d) force-stop during upload, reopen | resumes from the saved part (46 percent), no crash |
| (e) tap the upload notification | opens MainActivity, upload continues |
| (f) notification permission revoked | system ends the process (exit-info `PERMISSION CHANGE`, normal); on restart the foreground service still runs without the permission |
| (g) upgrade 480620 to 480999 with a saved queue | old queue file migrated into the journal, 40 videos carried on, still signed in |
| file deleted while queued | CRASH on every launch (the finding above), fixed in 481000 |
| (h) 10 minutes with the screen off, `UploadResumeWorker` started from the background | NOT run |

Emulator note: `adb emu network speed` at 1 and 4 Mbit/s made every upload fail with "No connection" within seconds although ping worked; the app recovered with "Try again" at full speed. That throttle is too crude to hold a queue open, so long uploads used three 634 MB files (valid MP4 plus a padding box).

## Other candidates found by reading, not reproduced

- `RawUploadService.onStartCommand`: `startForeground` is inside try/catch (stops itself), `onTimeout` stops cleanly: no crash path found.
- `UploadResumeWorker.setForeground` and `CreateQueueWork` line 50 are inside `runCatching`; started from the background Android may refuse, then it runs as an ordinary job. Not driven for real.
- `ClipFormBody` and `DeckFormBody` read app-private files (their failures are `IOException`); not changed.
- WorkManager uses the default initializer, no custom `Configuration.Provider`: no mismatch possible.
- No `exitProcess`, `System.exit` or `killProcess` in the app; `finish()` only in `FullScreenPlayerActivity`.
