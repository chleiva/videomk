# Upload optimise (R435): a smaller copy of a video attached to ONE Create, made on the phone before it is sent

**Tracker row: R435b** (the id R435 was also given to the Sketchboard layout v3 row; this document keeps the R435 name the lead gave it).

**Status (3 Dec 2026): Android built and tested; server contract (knob, capabilities, record) built. iOS and web: contract only (section 9).** Owner order: a video made FROM local files must upload much faster without losing what the engine needs; a file added to MY MEDIA is never touched. Spend: USD 0 (no model, speech, image or render call, no video made on QA or prod). Labels: **M** measured by a record in `docs/` or on this Mac, **R** read in code, **L** public list or spec figure, **E** my estimate (assumption stated).

**Shipped (3 Dec 2026):** merged to main at `7ac35e68`; **QA backend deployed** (stack `videomk-qa`, UPDATE_COMPLETE 15:43Z; `capabilities_api` has `PLANS_UPLOAD_OPTIMISE_DEFAULT=1`, no stored value, so `upload_optimise_on` is ON on QA by the stage default; production stays OFF). **Android QA release build 484784** (versionName 0.1.0, `-PvmkReleaseBackend=qa -PvmkCreateV2=true`) uploaded to **Play internal testing** at 15:47Z ("Successfully finished the upload to Google Play"). Nothing touched production or the production Play draft. No new AWS resource.

## 1. The rules (owner, binding) and how each is kept

| Rule | How it is kept |
|---|---|
| Only a video made FROM local files (Create) is optimised | Only the transient whole-video controller (`RawVideoController(name = "whole-videos", transient = true)`) owns an `UploadPrep`; the My media controller has none (`prep == null`). The slot note `optimised` is sent only with `transient: true`, and the server ignores it for a library slot (tested both ways). |
| My media uploads stay byte-identical to the original | Nothing in `MediaUploadController`, `RawVideoController(raw-videos)` or the web path changes. `RawInit.toJson` never writes `optimised` for a non-transient slot even on an item that carries one. |
| Never below what the output needs, never upscale | Section 4: long side at most the frame's, short side never below the frame's, one scale factor, aspect kept, even sizes. |
| Frame rate kept, cap 60 | `fps = min(source, 60)`; 120 fps slow motion gets a `FrameDropEffect` to 60; 60 and below keep every frame. |
| Audio copied untouched | No audio effect: Media3 Transformer passes the AAC samples through. The device test compares the SHA-256 of every audio sample of the source and the copy. |
| HDR / 10-bit / Dolby Vision: keep or skip, never break colours | **Skipped** (reason `hdr`): PQ, HLG, Dolby Vision and 10-bit profiles are detected from the track format. The server already tone-maps a PQ/HLG original in the render; a phone-side tone map is not attempted. |
| Skip when already efficient, small, encoder missing or slow | Reasons `efficient` (source bitrate <= 1.3x the copy's), `small` (< 25 MiB), `no_encoder` (no HARDWARE HEVC or H.264 encoder that takes the size, frame rate and bitrate; also a hot phone, low battery or battery saver), `no_gain` (estimated encode + send is not at most 80 % of sending the original, from THIS phone's measured upload speed and learned encode speed), `space`. A copy that turns out too slow is stopped by a give-up rule (section 6). |
| Any error falls back to the original | `UploadPrep.giveUp` deletes the copy and `skipPrep` hands the original to the queue: the slot, hash and bytes are exactly what they were. A copy the system later clears is replaced by the original (`revertCopy`), never a "file gone" failure. |
| Never block the person | The tile is there at once. The copy is made in the background, one at a time, from the moment the video is attached (while the person types), with a progress number on the tile and Cancel (removing the tile stops and deletes the copy). Videos before it are already uploading. |
| Capture time, place, rotation read from the ORIGINAL | `addKnown` reads them from the original (gallery date, container date, `ACCESS_MEDIA_LOCATION` through `MediaOriginal`) before anything else, and marks `whenChecked`; the copy never feeds `VideoFilmed` (`item.origUri ?: item.uri`). The copy then gets the original's creation time (or none) and loses any location atom (section 5). |
| Never detect or crop faces | Untouched: the copy is a whole-frame scale, no crop, no detection. |
| Engine behaviour and pricing unchanged | Section 7: the credits follow length, output resolution and counts; the note is never read by the quote, the plan gate, the engine or the price (a test greps for it). |

## 2. Phase A: where the two minutes go

### 2.1 The path, read from the code (R)
1. **Attach** (`ComposerViewModel.routeVideos`): a phone video of 20 s or less takes the clip path (cut by remux to the server's `used_seconds`, the cut is the upload, at most 150 MB). A longer one (any length up to 4 h, 20 GB) goes **whole**: `RawVideoController.addKnown` makes a transient My media item and **the upload starts at once**, before the person has typed the request. The request is saved on the phone and waits on the uploads (`MediaWaits`), so "submitting took 2 minutes" is the wait for the video that was attached a moment before Create.
2. **Before the slot**: the capture time and place come from the original (header reads, ms). A file up to 150 MB is hashed in full (a read at flash speed, about 1 s); a bigger one sends the sampled `vmkfp1` fingerprint (three 4 MiB reads, ms). One bulk `POST /library/items` gives the slot (one call per up to 50 videos, 129 ms server side **M**, `docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md` 8b).
3. **Bytes**: multipart, **32 MiB parts, ONE PART AT A TIME per video over one HTTP connection** (`RawVideoRules.PARALLEL = 3` is three VIDEOS at a time, not three parts), 64 KB reads, no copy of the file. Links are renewed by id when older than 100 minutes. Resume from the last part that arrived survives a kill. There is no per-part parallelism, no transfer acceleration and no compression of anything.
4. **After the last byte**: one `complete` call, then the server's analysis (probe, poster, three frames, silent verdict, no transcript in `lazy` mode), polled every 2 s; Create can go only when the item is `ready`.
5. **Create** sends the request; the engine reads the video later, by ranged reads from S3.

### 2.2 Numbers
**The owner's real file on QA, 1 Dec 2026 (M, `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md` section 2):** 2160x3840 portrait, 85.06 s, **652 MB = 61 Mbit/s** (HEVC). Upload 11:31:48 to 11:32:50 = **62 s (84 Mbit/s effective)**; the analysis worker ready 11:33:16, **26 s after the last byte**; first call that needed it 4 s later. So about 62 s upload + 26 s server + a few seconds of calls and waits: the bytes are about **two thirds of the wait**, the server's analysis about a quarter. (A 2-minute wait is that file on a slower line, or a longer recording: the same video at 25 Mbit/s would take 209 s to send.)

**Phone bitrates (E: from public phone spec sheets and the owner's file; the app reads the real size, none of this is assumed in code):**
| Recording | Typical bitrate | 60 s | send at 10 / 25 / 50 / 100 Mbit/s |
|---|---|---|---|
| 1080p30 H.264 | 10 to 17 Mbit/s | 105 MB | 84 / 34 / 17 / 8 s |
| 1080p60 H.264 | 20 to 28 | 180 MB | 144 / 58 / 29 / 14 s |
| 4K30 H.264 or HEVC (Android) | 45 to 60 | 375 MB | 300 / 120 / 60 / 30 s |
| 4K30 HEVC (the owner's, iPhone-class) | 61 **M** | 458 MB | 366 / 146 / 73 / 37 s |
| 4K60 HEVC | 90 to 130 | 825 MB | 660 / 264 / 132 / 66 s |
| HDR 10-bit or Dolby Vision | +20 to 40 % on the above | | (skipped by the optimiser) |

**The biggest levers, in order (what they are worth, honestly):**
1. **Fewer bytes (this slice).** A 1080p HEVC copy at about 10 Mbit/s is **5 to 6.6x smaller** than a 4K recording. Wall time = encode + send the copy, so the gain depends on the line and on the phone's hardware encoder (table in section 6): about **3 to 5x faster on a 15 to 25 Mbit/s line**, about 1.6 to 2.3x on the owner's 84 Mbit/s line, nothing on a 150 Mbit/s line (then the app skips, by its own measurement). The encode overlaps the person typing.
2. **One part at a time over one connection.** A single TCP stream often cannot fill a mobile or distant link; three or four parts in flight is the usual 1.5 to 3x on such links. **Not measured, not changed here** (it touches the resume and ETag rules of every upload): the next slice, section 9.
3. **The server's 26 s analysis wait** after the last byte (lazy mode already keeps it that short). A smaller file does not shorten it. Making Create not wait for `ready` is a server rule, not an app one.
4. Not levers: the hash (about 1 s, or 12 MiB), the slot call (0.13 s), the presign round trips (one per bulk), the 2 s poll. Resumability is fine and untouched.

## 3. What the engine really uses from a user video (R)
| Use | What it reads | Needs from the upload |
|---|---|---|
| Recording-led render (own recording kept whole, R314) | ffmpeg straight from the original: `fps=30` (a 60 fps source is halved first), scale or crop to the output frame (720p / 1080p / **2160p** frame, short side 720 / 1080 / 2160), chunks of 10 s (6 s for 4K) | At least the output frame in pixels; HDR tags intact (tone-mapped in the render); the frame rate it halves; the audio as recorded |
| Story path (moments of a long video, clips) | Moments cut with a long edge of **1920** (`lv/cutlist.py`), the 5 s clip copy is at most 1080p-class and 30 fps (`vidup.MEZZ_*`), also in a 4K video | 1920 long side is enough |
| Cut-out (matting), `person` / `key` | Per frame at a working size, **long side at most 720**, mask upscaled to the panel (`docs/VIDEO_MATTING_R344.md`) | Any copy at least 720 on the long side; edges are the model's, not the source's |
| Soften (R392) | Working size 720; the change is a delta upsampled onto the FULL-resolution frame, so untouched pixels are bit-identical (`docs/SOFTEN_R392.md`) | The frame it is rendered at: a copy at the output's size loses nothing |
| Speech to text, words, captions | The audio track only | Audio untouched (passthrough) |
| Library add analysis | Index, first 5 s and three frames by ranged reads | Anything decodable |
| Mask guard, face rules | Frames at the working size; **no face detection, no head crop** (owner rule) | Unchanged |

So the copy is sized for the OUTPUT: **720p -> 1280, 1080p -> 1920, 2160p -> 3840 long side.** The resolution served is the one **selected in Create when the copy is made** (default 1080p; 4K only where the server offers it and the person picked it), else the highest the account can choose, else 1080p (`UploadOptimise.profileResolution`). The copy is made once, so if the person later picks a HIGHER output than a copy was made for, the app says so once ("set Upload quality to Original and attach again for a full-size source"; `UploadOptimise.outgrown`). Why this is safe enough: the story path never draws more than 1920 pixels of a person's video on the long side, even in a 4K video (`lv/cutlist.py` `MAX_LONG_EDGE`, the 1080p clip copy), so only a recording kept whole inside a 4K video can notice, and 4K needs an explicit pick (it costs 3x the credits and is offered for YouTube and "other"). QA offers 2160p, so a Max or unlimited account that picks 4K gets the 4K profile (2.4x smaller, 24.9 Mbit/s); everyone else gets the 6x 1080p copy. **Follow-up:** re-send the original automatically when the output is raised after a copy was made (section 9).

## 4. The decision (one function, the same on every platform)
Reference: `backend/lambdas/common/upload_optimise.py` `decide`. Android: `core/UploadOptimise.kt`. **Golden vectors:** `backend/tests/fixtures/upload_optimise_vectors.json` (25 cases, written by `backend/scripts/upload_optimise_vectors_r435.py`); the server test pins them and the Android JVM test reads the same file, so a client cannot drift. iOS and web must pass the same file.

Inputs: displayed size (rotation applied), fps, duration, size on disk, HDR flag, the output resolution to serve, whether a HARDWARE HEVC / H.264 encoder takes the target, measured uplink (bit/s), learned encode speed, free space.

```
skip "off"        the knob or the person's choice says no
skip "hdr"        PQ, HLG, Dolby Vision or a 10-bit profile
skip "small"      size < 25 MiB
skip "unknown"    no size, length or picture size
codec = hevc if a hardware HEVC encoder takes it, else avc, else skip "no_encoder"
(w, h) = scale by min(1, max(longFrame / longSide, shortFrame / shortSide)), even numbers      # never up, never below the frame's short side
fps    = min(source, 60)
target = bpp[res] * (avc ? 1.6 : 1) * w * h * 30 * (fps / 30) ^ 0.75        # bpp hevc: 720p 0.18, 1080p 0.16, 2160p 0.10
skip "efficient"  source bitrate <= 1.3 * target
bitrate = min(target, 0.8 * source bitrate)                                  # never bigger than the source
t_orig = size / uplink ; t_copy = duration / encodeRealtime + bitrate * duration / uplink      # defaults 20 Mbit/s and 3x realtime until the phone has learned its own
skip "no_gain"    t_copy > 0.8 * t_orig
skip "space"      free < 1.25 * copy + 50 MiB
```

### Profile table (HEVC, 30 fps; H.264 x1.6; 60 fps x1.68)
| Output served | Long side | Short side kept at least | HEVC bitrate | Share of a 4K 61 Mbit/s source |
|---|---|---|---|---|
| 720p | 1280 | 720 | 5.0 Mbit/s | 1/12 |
| **1080p** | **1920** | **1080** | **10.0 Mbit/s** (1080p60: 16.7) | **1/6** |
| **2160p** | **3840** | **2160** | **24.9 Mbit/s** (4K60: 41.8) | **1/2.4** |
Examples (vectors): 2160x3840 61 Mbit/s 85 s -> 1080x1920 at 10.0 Mbit/s, 106 MB (6.1x); 4K60 100 Mbit/s -> 1920x1080 60 fps at 16.7 Mbit/s (6x); 4:3 4000x3000 -> 1920x1440; 21:9 3440x1440 -> 2580x1080; 1080p30 12 Mbit/s -> skipped as efficient; HDR -> skipped. The numbers are the server's (`capabilities.upload_optimise.tuning`) and the apps clamp what they read (bpp 0.07 to 0.40) so a bad answer can never make the copy poor.

**Quality evidence (M, this Mac, section 8):** 1080p HEVC at 10 Mbit/s against the source scaled to 1080p: VMAF 97.1 on a calm 4K source and 95.0 on a worst-case noise source.

## 5. Metadata rules (tested)
A re-encode writes a NEW file: the platform muxer stamps it "made now" and may or may not carry the place. The server reads a video's capture time from the container only when the phone did not send one (and only with the person's time and place consent), and a place only when the phone sent none. So:
1. Time, zone and place are read from the **original** at attach and travel in the slot exactly as before (`taken`, `src`, `tz`, `lat`, `lon`); the copy never feeds that read.
2. **`Mp4Header.patchCreation`** writes the ORIGINAL's container creation time (from `MediaMetadataRetriever` DATE) into the movie, track and media headers of the copy in place, or **0 ("unknown") when the original had none: never "now".** No picture or sound byte is touched.
3. **`Mp4Header.stripLocation`** turns every `©xyz` atom (`udta` and `udta/meta/ilst`) into a `free` atom of the same size: the copy carries no place; the rounded place is sent separately, only when the person allowed it. (Apple's `mdta` location key is for the iOS slice.)
4. **Rotation / display aspect:** the plan is for the picture AS SHOWN; Transformer applies the rotation to the frames and writes the matching orientation; the guard rejects a copy whose displayed size differs from the plan by more than 2 px, and the device test checks a rotated source.
5. Tests: `UploadOptimiseTest` (header read, patch, null time, strip, nested strip, ffmpeg-written files), `UploadPrepTest` (patch and strip run BEFORE the queue sees the copy; taken, src, tz, lat, lon equal before and after; the slot carries them), `UploadOptimiseDeviceTest` (a rotated 4K file with a GPS tag and a creation time).

## 6. Android: what ships
**Library:** Media3 Transformer 1.11.1, already in the app for the clip cut (`TransformerCut`): **no new dependency, no APK growth.** minSdk 26 (Transformer supports it); targetSdk 36.

**Files:**
| File | What |
|---|---|
| `core/UploadOptimise.kt` | `decide`, `outSize`, `targetBitrate`, tuning (clamped), caps, the person's choice, learned speed, one progress number |
| `core/UploadPrep.kt` | the glue over ports: `mark` (decide before the queue sees the item), `launch` (one copy at a time), the checks, the header fixes, `giveUp`, `cancel`; `OptimiseGuard` (accept, tooSlow) |
| `core/Mp4Header.kt` | creation time, rotation, location read and fixed in place |
| `core/RawVideoQueue.kt` | `RawItem.prep / prepPercent / opt / origUri`; `beginPrep / prepProgress / finishPrep / skipPrep / revertCopy`; a preparing item gets no slot and no byte; saved without the copy flag (a restart sends the original) |
| `data/UploadOptimiser.kt` | `TransformerEncoder` (hardware encoders only, HEVC or H.264, VBR, 1 s GOP, `setEncoderPerformanceParameters(max, 1)` for offline speed, `Presentation` scale, `FrameDropEffect` above 60 fps, no audio effect), `AndroidOptimiseMedia` (facts and checks from headers), `EncoderProbe`, `UploadQualityStore`, `EncodeSpeedStore` |
| `data/RawVideoController.kt` | wires `prep` for the transient controller only; copies live in `files/whole-videos/opt/` and are deleted when nothing points to them |
| `ui/VideoSettingsSheet.kt`, `ui/ComposerViewModel.kt`, `ui/AttachUi.kt`, `core/CreateAttach.kt`, strings en/es | the row, the "Preparing" tile state |

**Flow:** attach -> facts from the headers (ms) -> `decide` -> if a copy pays, the item is queued as *preparing* (tile ring = the copy's share of the whole wait) -> `TransformerEncoder` (progress twice a second) -> checks -> header fixes -> `finishPrep`: the copy IS the video (its size, its hash) -> slot with `optimised {orig_bytes, profile, w, h}` -> parts. **Checks before a copy replaces the original:** at most 90 % of the original's size, length within max(1 s, 2 %), the sound still there, displayed size within 2 px of the plan. **Give-up rule:** after 15 s, if the projected making plus sending the copy exceeds 95 % of sending the original, or nothing was produced, the work stops and the original goes. One copy at a time; hot phone, low battery or battery saver: no copy.

**Settings (Phase B):**
* Server: knob `upload_optimise_on` (`common/plans.py` `KNOBS`, bool, **None = stage default**, `PLANS_UPLOAD_OPTIMISE_DEFAULT` set in `plans_feature.py`: **"1" on QA, "0" in production**, a stored value always wins; `plans_admin.py config set upload_optimise_on true`, both `config` and `report` set the same default). `capabilities.upload_optimise = {available, default: "optimised", title, note, options, tuning}` in the Create options payload (`capabilities_api.py`, en/es in `i18n.py`). It is NOT in `ai_knobs.py`: that registry only carries what the ENGINE reads, and nothing in the engine reads this (a test greps `engine/`).
* Client: Create settings sheet row **Upload quality: Optimised (faster, recommended) / Original**, default Optimised, a one-line note (en: "Optimised sends a lighter copy of videos you attach here, so they upload faster and look the same in your video. Your Media library always keeps the original." es: the same in Spanish), shown only where the server says `available`. A phone setting, never sent with the request.
* Record: the slot carries `optimised`; the library row keeps `opt {orig_b, prof, w, h}` (transient rows only); Create copies a summary onto the video row as `src_opt {n, orig_bytes, bytes, profiles}` for support. Nothing else reads it.

## 7. Billing and engine are unchanged (tested)
`test_billing_inputs_do_not_change_with_or_without_the_optimised_marker`: the quote's facts for a library item are `dur`, `aud`, `raw`, `hash`; an optimised copy keeps the same `dur` (the encoder keeps every frame's time), so `collect_facts`, the price fingerprint and the credits at 720p, 1080p and 2160p are equal with and without the marker, and the size, picture size and `opt` of the row are not inputs. `test_nothing_that_prices_plans_or_renders_reads_the_note` greps the pricing, plan-gate, understanding and every `engine/` module. Source minutes come from the server's own probe of the file it receives (the same duration). 4K pricing follows the OUTPUT resolution only.
**One honest side effect:** a phone video that is already in My media and is picked again from the gallery is no longer recognised as the same file (the hash is of the copy), so the copy is uploaded instead of reusing the library item. Attach it from My media to reuse it.

## 8. Measured here, and what it does NOT show
**This Mac and the emulator are NOT a phone.** Encode TIMES from the emulator (software codecs) say nothing about a phone's hardware encoder; what the device test measures is the SHAPE of the result. Numbers: see the evidence note of the run (`test-evidence/`) and the table filled in at the end of this section.
**Expected phone times (L + E, caveats):** hardware HEVC encoders of current flagships (Snapdragon 8 Gen 2 and 3, Tensor G3 and later, Dimensity 9300, Exynos 2400) encode 4K at 60 fps and faster in real time (vendor specs); an offline Transformer export from a 4K source to 1080p is limited by the decode, the GL scale and the encoder together: **3 to 5x real time on flagships, 1.5 to 3x on a mid-range phone, about 1x or less on an entry phone** (E from Media3 issue reports and device reviews; no phone measured). The app assumes 3x until it has learned its own speed and then uses the learned one, so a slow phone stops optimising by itself after the first copy.

| Owner's 85 s, 652 MB file -> 106 MB copy | send original | encode 1.5x | encode 3x | encode 5x |
|---|---|---|---|---|
| 8 Mbit/s uplink | 652 s | 163 s (4.0x) | 134 s (4.9x) | 123 s (5.3x) |
| 15 | 348 s | 113 s (3.1x) | 85 s (4.1x) | 74 s (4.7x) |
| 25 | 209 s | 91 s (2.3x) | 62 s (3.4x) | 51 s (4.1x) |
| 50 | 104 s | 74 s (1.4x) | 45 s (2.3x) | 34 s (3.1x) |
| 84 (the owner's measured) | 62 s | 67 s (0.9x) | 38 s (1.6x) | 27 s (2.3x) |
| 150 | 35 s | 62 s (0.6x) | 34 s (1.0x) | 23 s (1.5x) |
The right-hand cells overlap the person typing the request (the copy starts at attach), so the felt wait is shorter than the table.

**Quality (M, this Mac, hardware HEVC through VideoToolbox, the closest thing here to a phone's encoder).** Two 8 s synthetic 4K30 sources (no real footage on this Mac), each scaled to 1080p with Lanczos as the reference, then the 1080p HEVC copy at the profile's 10 Mbit/s and at 14:
| Source | HEVC 10 Mbit/s | HEVC 14 Mbit/s |
|---|---|---|
| calm (test pattern with mild grain) | **VMAF 97.1** (lowest frame 95.1), SSIM 0.992 | VMAF 97.5, SSIM 0.993 |
| stress (heavy temporal noise, a 1 Gbit/s source: the worst case for any encoder) | **VMAF 95.0** (lowest frame 91.1) | n/a |
VMAF above 93 is the usual "not told apart at normal viewing" line. Honest limits: synthetic sources, a Mac encoder, not a phone's; real phone footage and the owner's eyes (section 11) are the real test. The profile keeps 10 Mbit/s as the default; the server can raise it without an app release (`tuning.bpp_hevc`).

**On the emulator (software codecs, 2 GB RAM; `UploadOptimiseDeviceTest`, 9 tests, all pass, recorded as `android-device-upload-optimise`):**
| Check | Result |
|---|---|
| 1080p30 clip at 40.8 Mbit/s, 10 s, 51.0 MB, noise heavy | copy **13.2 MB (x3.9)**, plan 1920x1080 HEVC 9.95 Mbit/s, length 10.02 s kept, frame rate 29.93 -> 29.91, **audio samples SHA-256 identical (passed through)** |
| Encode time on the emulator | 26 to 100 s for 10 s of video (0.1 to 0.4x real time, software codecs, a busy Mac): **not a phone, ignore** |
| 4K clip (3840x2160, 30 fps, 20 s, 60.6 Mbit/s, 151.6 MB) | facts read right (3840x2160, 30 fps, SDR); the decision is a 1920x1080 HEVC copy at 9.95 Mbit/s = about 25.9 MB (**5.9x smaller**). The emulator was killed by Android's low-memory killer when it tried to ENCODE this 4K clip (2 GB RAM): a phone has the memory, so the 4K encode itself is left for the owner's phone |
| HDR10 4K clip (PQ, 10-bit, BT.2020) | recognised as HDR, skipped (`hdr`) |
| Portrait recording stored 1920x1080 with rotation, a creation time and a GPS atom | the copy keeps the shown shape (portrait), takes the original's time, and carries no place. On this emulator Media3 1.11.1 already kept the creation time and the rotation and dropped the place; `patchCreation` and `stripLocation` run anyway as the guarantee (idempotent) |
| Broken source file | fails fast as a failure (no crash, no copy) |
| Cancel after 0.8 s | the export stops and returns within seconds |
| Give-up hook | the export stops, the original is the answer |
JVM tests (no device): `UploadOptimiseTest` 19 and `UploadPrepTest` 20 pass; the whole Android JVM suite passes (`android-jvm-full`). Backend: `test_upload_optimise_r435.py` 17 pass; the related suites (raw videos, plans, quote, lazy quote, digest moments, admin console, capabilities) pass except three failures that **exist on main without this change** (`test_plans.py::test_photos_per_video_follow_the_plan`, `::test_an_unlimited_account_is_held_only_by_the_technical_maximum`, and `test_repo_ledger_is_intact`: the ledger chain break at line 1181 is the owner's decision).


## 9. Contract for iOS and web, and the follow-up slices
**Same rules, same vectors.** Both read `capabilities.upload_optimise` (`available`, `tuning`), keep a local "Upload quality" choice (default Optimised), apply the decision function above (pass `upload_optimise_vectors.json`), skip HDR / Dolby Vision / 10-bit, copy the audio untouched, patch the creation time and drop the place, send `optimised {orig_bytes, profile, w, h}` ONLY in the slot of a transient video, and fall back to the original on any error. My media uploads are never touched.

**iOS (slice, about 3 to 4 days + a device pass):** `AVAssetExportSession` with `AVAssetExportPresetHEVC1920x1080` / `HEVC3840x2160` (hardware VideoToolbox; preset by output served), or `AVAssetWriter` + `VTCompressionSession` when the bitrate must be exact (`AVVideoAverageBitRateKey`, `AVVideoExpectedSourceFrameRateKey`, 1 s key frames); audio via `AVAssetWriterInput` passthrough (`outputSettings: nil`) or the preset's passthrough; `shouldOptimizeForNetworkUse` for moov first; detect HDR with `AVAssetTrack.mediaCharacteristics` (`containsHDRVideo`), `formatDescriptions` extensions (transfer function PQ/HLG, Dolby Vision `dvcC`) and 10-bit by pixel format; iPhone creation time and `com.apple.quicktime.creationdate` / location live in `mdta` metadata items: copy the creation date, drop the location item; progress through `AVAssetExportSession.progress`; run in a background task (`beginBackgroundTask`), cancel with `cancelExport()`. Hooks: the transient queue of `RawVideoQueue.swift` (preparing state, `beginPrep / finishPrep / skipPrep` equivalents) and the existing capture-time read from the original. The iPhone's own 4K HEVC 10-bit HDR default (Dolby Vision on newer models) means many iPhone recordings are SKIPPED until a tone-mapped HEVC 8-bit path is decided (open question 2).
**Web (slice, about 3 days, optional):** WebCodecs `VideoEncoder` (HEVC where `isConfigSupported` says hardware, else H.264) with `mp4-muxer` or `mediabunny`, audio passthrough by copying the encoded chunks, in a Worker with progress and Cancel, only for transient attachments over 25 MB, only on desktop Chromium and Safari where `VideoEncoder` reports `hardwareAcceleration: "prefer-hardware"`; otherwise send the original (today's behaviour). The browser path has no background upload, so the tab must stay open: say so as today. Effort is low value until web recordings are common.
**Android follow-ups (small):** (a) re-send the original automatically (drop the uploaded copy, queue the original again) when the output is raised above a copy's profile after the fact, instead of only telling the person (1 to 2 days); (b) parallel parts for ONE video, 3 or 4 in flight, ETags and resume unchanged (2 to 3 days, measure first: it may beat this feature on slow mobile lines); (c) a tone-mapped HEVC 8-bit path for HDR where Transformer's tone mapping is verified on a device (2 days + devices); (d) overlap encode and send with a fragmented MP4 (research); (e) hold the Wi-Fi-only rule against the COPY's size, not the original's (today the original's size decides, which is the cautious side).

## 10. Risks
* **Hardware encoder quality varies by SoC** at a fixed bitrate (some under-deliver on fast motion). The 1.0x bpp margins and VBR with 1 s key frames are the guard; the give-up rule and the size/length/sound/size checks catch a failed copy, not a poor-looking one. The owner's A/B (section 11) is the real test.
* **Emulator is not a phone:** no hardware time was measured; the 3x default and the learning rule are the mitigation.
* **Foreground service:** the queue's data-sync service keeps the app alive during the copy; Android 15 limits that service's time (it resumes when the app opens, and an unfinished copy restarts as the original).
* **HEVC in MP4** is read by the server's ffmpeg (the owner's own file was HEVC) but not by every old browser: the copy is hidden (transient) and never played to a person.
* **Heat and battery:** one copy at a time, none when hot, low or in battery saver.
* **Storage:** the copy needs about 1.25x its size free; below that the original is sent.
* **A picked duplicate of a My media video** is uploaded again (section 7).

## 11. What the owner should test (Android, QA build)
1. Settings > Video settings: **Upload quality** shows Optimised (selected) and Original. 2. Record one minute in 4K (60 s is about 375 to 460 MB). Attach it in Create: the tile shows a ring that moves while the copy is made, then keeps moving as it is sent. Note the time from attaching to "ready" and the size (the notification and the quote show it). 3. Do it again with **Original** and compare the time. 4. Make both videos and compare the look: the optimised one must look the same at the output size. 5. Remove the tile while it prepares: it stops at once. 6. A video already in the library, attached from Media, is not touched.
