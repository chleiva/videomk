# Auto length (R283), 30 Nov 2026

Owner, 30 Nov 2026: "A new feature that I think is very important, mainly when we talk about photos and videos that we are uploading. Automatically suggesting the duration of the video would be amazing. So instead of the user having to select 5 minutes, 3 minutes, which is fine, there is an option for auto: the recommended duration for the video based on all the photos and all the videos and what is the ask. The auto won't provide any clue of what the spend is at the beginning, so it will calculate it first."

Status: built and tested on branch `auto-length`, **not deployed**. Spend: USD 0.00 (no model, speech or render call; owner rule R182). Zero new AWS resources: it rides on the quote route, the capabilities route and Create.

## 1. What it does

* A length choice **Auto** next to the presets on Android, iPhone and web. It is the default once at least one photo or video is attached (own media or My media); with nothing attached the preset the person had stays, and Auto can still be picked.
* The recommendation is a formula, not a model. It reads facts the server already has at quote time and answers a number of minutes. From then on that number is exactly what the person would have picked: the planner receives `target_minutes` as a plain number, nothing is added to any prompt.
* The price is known before Create. `POST .../videos/quote` with `target_minutes: "auto"` answers the length and the usual credits, breakdown, time estimate and fit for that length. The apps show "Auto · about 2 min" on the Length pill and the credits where the price is shown today.

## 2. The formula (`backend/lambdas/common/auto_length.py`)

```
seconds = ( photos x PHOTO_S  +  sum of short clips' screen time  +  long videos x LONG_SHOW_S ) / SHARE
```
then, in this order: the request's own length wins (section 4); soft words move it x0.6 or x1.5; at least 30 s; rounded UP to 5 s steps up to a minute and 15 s steps above (a need up to 4 %, and at most 5 s, over a whole minute snaps DOWN to it, because credits are per started minute); never above the plan's longest video, the cap knob or 12 minutes; never above what the balance pays.

| Constant | Value | Where it comes from |
|---|---|---|
| `SHARE` | 0.85 | `engine/clip_capacity.SHARE` = `engine/curate.SHARE_FOR_PHOTOS`: of a video's seconds, pictures may fill 85 %; the rest is titles and narration without pictures. A test keeps the three equal. |
| `PHOTO_S` | 3.0 s (knob `auto_length_photo_s`, 1 to 10) | `engine/curate.DENSE_SPP` = 3.0: below 3 s a photo the engine squeezes photos into collages (`curate.pace`: dense), from 3 s it shows them one by one or in short sequences. The engine's own capacity rule (`curate.max_used`, 1.0 s a photo) is the density at which collages carry everything; that is the tightest fit, not a natural pace. Judgment: the pace of "balanced". Two live cartoon runs fit 14 of 14 items in 45 s (2.7 s an item), which is where 2.5 s a photo would land; 3.0 is the engine's own boundary, so it is the number we can name. |
| clip screen time | its length, 2.5 to 6 s; the whole clip (up to 20 s) when people speak in it | `common/vidup.clip_screen_seconds` (`CLIP_SLOT_S` 6, a clip is never shown shorter than 2.5 s). Speech is known for the person's own clip records; a My media video is counted without speech. |
| `LONG_SHOW_S` | per long video (over 20 s): `max(3, round(0.6 x moments)) x 8 s`, moments = the digest's own count estimate (`quote_api.Facts.assets`: 3 at 20 s, 8 at 5 minutes, 12 at 16 minutes) | 8 s a moment is the quote's own estimate. `LONG_SHARE` 0.6 is a judgment from the recorded runs: of 10 offered moments the story showed 3 to 9 (R251, R254 case 3). Where the server does not understand long videos (knob off) a long video is a short clip of its first seconds, like today. |
| floor | 30 s | A story needs a beginning and an end; the first-video sketch and the deck minimum (`deck_limits.MIN_AUTO_MINUTES`) are 30 s too. |
| steps | 5 s, then 15 s | Presets alone (15 s, 30 s, 45 s, 1, 2, 3, 5, 8, 12 min) would jump from 3 to 5 minutes. The credit price only changes at whole minutes, so a finer step inside a minute is free. |
| caps | plan, `auto_length_max_minutes` (default 12), 12 minutes | The plan's longest video (`plans.rights`), the technical maximum (`sf_launcher.MAX_MINUTES`). 500 photos want 29.5 minutes: Auto proposes the cap and the planner chooses the best media, as today. `capped_by` says which cap held it back. |
| no media, no ask | `DEFAULT_TARGET_MINUTES` (3) | Today's default, shortened to the plan like Create does. |

Examples (photos only): 5 photos 30 s, 10 photos 40 s, 20 photos 1:15, 30 photos 2:00, 50 photos 3:00, 100 photos 6:00, 200 photos 12:00 (the cap).

What was left out on purpose:

* **The look.** The capacity rules (`clip_capacity`, `curate`) have no look input, so a look factor would be a guess. The two cartoon runs on record used 14 of 14 items in 45 s and 3 of 4 in 30 s: the 4 photo case left one out because the presenter story had four beats, not because of the length. Auto is the same for every look. The look still changes the time estimate in the quote, as before.
* **Narration words.** The engine writes about 12 words a beat (2.63 words a second in English: `engine/length.WORDS_PER_S`) and a beat is shown 3 to 6 s; that is inside the 85 % share, so narration does not add a term.

## 3. Validation against the recorded runs

`backend/scripts/auto_length_validate.py` prints this table from `backend/tests/fixtures/auto_length/recorded_runs.json` (11 recorded QA runs with attachments, neutral CC0 content). "Capacity fits" is the engine's own rule (`pricing.capacity`, what the quote shows as `fits_all`). "Tightest length that fits" is the shortest 5 or 15 s step where that rule says everything fits (1 s a photo).

| run | items | asked | left out then | Auto | capacity fits at asked | capacity fits at Auto | tightest length that fits | s per item at Auto |
|---|---|---|---|---|---|---|---|---|
| r254_case1 | 42 | 1:00 | 10 | 4:00 | no | yes | 2:45 | 4.9 |
| r256_live | 75 | 2:00 | 21 | 6:00 | no | yes | 3:30 | 4.1 |
| r256b_live | 75 | 2:00 | 17 | 6:00 | no | yes | 3:30 | 4.1 |
| r243_mix | 102 | 1:00 | 76 | 7:30 | no | yes | 4:30 | 3.8 |
| hero_cartoon_a | 14 | 0:45 | 0 | 0:55 | yes | yes | 0:30 | 3.3 |
| hero_cartoon_b | 14 | 0:45 | 0 | 0:55 | yes | yes | 0:30 | 3.3 |
| hero_cartoon_small | 4 | 0:30 | 1 | 0:30 | yes | yes | 0:30 | 6.4 |
| r251_live | 12 | 2:00 | 1 | 2:45 | yes | yes | 0:30 | 11.7 |
| r251_rerun | 12 | 2:00 | 1 | 2:45 | yes | yes | 0:30 | 11.7 |
| r254_case2 | 9 | 1:00 | 3 | 1:30 | yes | yes | 0:30 | 8.5 |
| r254_case3 | 1 | 2:00 | 0 | 1:00 | yes | yes | 0:30 | 51.0 |

Reading it:

* Where the person asked for too little and the video left media out (42 items in 1:00 left 10 out; 75 items in 2:00 left 21 and 17 out; 102 items in 1:00 left 76 out), Auto recommends 4:00, 6:00 and 7:30, and the engine's capacity rule says everything fits at each. Auto is 1.45 to 1.7 times the tightest length that fits: that margin is the natural pace (3 s a photo instead of 1 s).
* Where the asked length was already enough (hero cartoon, 14 items in 45 s, nothing left out) Auto says 0:55, 10 s above what fit. For 4 photos it says 0:30 (the floor), the asked length.
* Long videos: 10 photos and two long videos (2:00 asked, one left out) get 2:45; one 10 minute video with 8 photos (1:00 asked, 3 left out) gets 1:30; one 10 minute broadcast alone (2:00 asked, 9 moments used) gets 1:00. The long-video constant is a judgment (3 to 9 of 10 moments were shown in the recorded runs).
* Sensitivity of the one soft constant: at 2.5 s a photo the same runs would be 3:45, 5:30, 6:45, 0:45 (hero), 2:45, 1:30; at 4 s 4:30, 7:00, 9:00, 1:15, 3:00, 1:45. Set it with `plans_admin.py config set auto_length_photo_s 2.5`.
* Auto never proposes more than 8 minutes for these. For 300 photos or more it proposes the cap (`capped_by: "plan"` on Max, whose longest video is 12 minutes, or `"max"` for an unlimited account).

The recorded runs say what left media out at the length asked; they do not say what a person would have wanted. That is not verified (section 8).

## 4. The ask (the request text)

An explicit length in the request wins: "a 30 second teaser", "make it 2 minutes", "a minute and a half video", "video under 45 seconds", "un video de 90 segundos", "que dure dos minutos", "medio minuto", "duracion 3 minutos". There was no existing deterministic parser (the request check, `common/intake.py`, only reads the form words, and the planner leaves the words of the request to the model), so `auto_length.asked_seconds` is new, deterministic and lives only here; it is not a second classifier of anything else and the planner prompt is untouched.

A duration that describes the SOURCE is not an ask: "summarize this 10 minute talk", "my 5 minute video", "30 seconds of footage", "2 minutes of silence", "este video de 10 minutos". The number must follow a cue of length ("video of", "make it", "under", "lasting", "duracion") or sit right before a video noun or "long", and must not follow "this", "my", "the" or precede "of". The ask is clamped to 15 s and to the plan and 12 minutes (`capped_by`, with `recommended_minutes` keeping what was asked).

Soft words nudge, from a small list in the module (data at its top): short (`short quick brief teaser trailer snappy highlights`, `corto corta breve rapido rapida avance`) x0.6; long (`detailed in depth full story thorough comprehensive`, `detallado detallada completo completa a fondo largo`) x1.5; both or none: no nudge; "short story", "short film" and similar are not nudges. An explicit length beats a soft word. The nudge is reported (`nudge`).

## 5. API

Capabilities: `lengths.auto: true|false` (knob `auto_length_on`). An older server has no field: the clients hide Auto.

Quote request: `target_minutes: "auto"` (the only spelling; every other value is validated as before, `length` is not used) and an optional `prompt` (the request text; max 2000 characters read). Everything else as before (`media`, `library_media`, `video_assets`, `declared`, `resolution`, `style`, `deck`).

Quote answer: all the usual fields for the resolved length (`minutes` is the resolved number), plus

```
"auto": {"minutes": 2.0, "seconds": 120, "recommended_minutes": 2.0, "reason": "media|asked|no_media|deck|off",
         "capped_by": null|"plan"|"max"|"setting"|"balance"|"price_limit", "nudge": null|"short"|"long", "asked_seconds": null|90,
         "enabled": true, "facts": {"photos": 30, "clips": 0, "long_videos": 0, "source_seconds": 0.0, "picture_seconds": 90.0}}
```

* `reason`: `asked` (the request names a length), `media` (the formula), `no_media` (nothing attached, nothing asked: the default length), `deck` (a presentation: the deck's own rule `deck_limits.auto_minutes`, about 25 s a slide, shortened to the plan and the balance; an explicit ask still wins), `off` (the knob is off: the default length, not an error).
* `capped_by: "balance"`: the balance cannot pay the recommended length, so the answer is the longest friendly length it covers (never fails silently; at a balance of 0 it is 30 s and `enough` says false, the same 402 as any Create). `price_limit`: above `quote_max_credits`.
* `recommended_minutes` is the number before the plan and balance caps; `minutes` is what the quote prices.
* Media still uploading: the clients send `declared` (counts and device durations); the answer uses them and changes when the facts arrive. The number may change before Create is tapped; never after the charge.

Create: `target_minutes: "auto"`. The launcher resolves it ONCE, before anything else uses the length, with `quote_api.resolve_auto` (the same function and facts as the quote: the attachments as the person's records say, before My media videos become clips). From there it is a plain number: the plan gate shortens it (a server-chosen length is never refused, like a deck's), the request is stored with the number, and the charge is the existing rule (`price_for_create`: R264 grace window, `quote_max_credits`, the `price_token`). If the facts changed between the quote and Create so that the resolved length costs more than the token quoted, Create answers the existing `409 price_changed` with the new number and charges nothing; the app shows the new number and the person taps again (nothing new for the clients). The video row keeps `auto_length: true`, `auto_minutes_recommended`, `auto_minutes_resolved`, `auto_reason` and `auto_capped_by`; the 202 answer carries `auto: {minutes, recommended_minutes, reason, capped_by}`. With nothing attached and nothing asked the length stays unset, so the first-video rules and the server default apply exactly as for a request without a length. Old clients (a number of minutes, or none) are untouched: no new field on the row, none in the answer.

## 6. What each client shows

* The Length menu gets **Auto** first (only where `lengths.auto` is true, a quote exists and no presentation is attached). Picked or default, the pill reads "Auto" until the first answer, then "Auto · about 2 min" (Spanish "Auto · unos 2 min"); lengths between whole minutes read "1:15 min". The menu row reads "Auto · about 2 min · 3 credits" while Auto is chosen. The presets still work; picking one ends Auto for this draft.
* One line under the pills while Auto is chosen: "VideoMK picks the length that fits your photos and videos." (Spanish "VideoMK elige la duración que se ajusta a tus fotos y videos."). Instead, when it applies: "Your request says 1:30 min, so that is the length.", "Your plan's longest video is 5 min.", "Shortened to what your credits cover." On the iPhone the line shows only when no other calm line (limit, fit) is there.
* The price on Create is the quote's credits, as before. The fit line and the plan limit use Auto's number. The request check (brief) gets the number.
* No dialogs, no questions, no dashes as punctuation (the middle dot is a separator).
* Web: `frontend/src/lib/autoLength.ts`, `Composer.tsx`, `quote.ts`; Android: `core/AutoLength.kt`, `Quote.kt`, `GenerateBody.kt`, `ComposerViewModel.kt`, `CreateScreen.kt`; iPhone: `AutoLength.swift`, `Quote.swift`, `GenerateBody.swift`, `CreateModel.swift`, `CreateView.swift`. Strings in all three catalogues in English and Spanish.
* Android and iPhone keep the Auto choice in the queued request (`autoLength`) so a request that waits for uploads still says auto when it is sent.

## 7. The knobs (`plans_admin.py config set`)

| Knob | Default | Does |
|---|---|---|
| `auto_length_on` | true | The whole feature. Off: capabilities say `lengths.auto: false` (the apps hide Auto on their next capabilities answer) and a request that still sends auto gets today's default length (`reason: off`). |
| `auto_length_photo_s` | 3.0 (1 to 10) | Seconds a photo is shown at the natural pace. |
| `auto_length_max_minutes` | 12 (0.5 to 12) | The longest length Auto proposes. Set 8 to keep Auto from proposing more than 8 minutes for a huge library; the plan's own maximum still applies. |

## 8. Tests and what is not verified

Backend `tests/test_auto_length_r283.py` (86 cases: the formula table, each cap, EN and ES asks, sources that are not asks, soft words, the knobs, the engine constants kept equal, the 11 recorded runs, the quote with auto (shape, credits equal to the same request with the resolved minutes, plan and balance caps, knob off), Create (resolved once, stored, charged like the fixed length, 409 when dearer than the token, balance cap, old clients unchanged), a deck, capabilities). Changed: `tests/test_create_options.py` (`lengths.auto`). Web `autoLength.test.ts`; Android `AutoLengthTest`; iPhone `AutoLengthTests`.

Not verified:

* Against a real person: whether 3 s a photo is the length they would choose. The validation says Auto fits everything the engine's own rule fits and is 1.45 to 1.7 times that tightest length; it does not say people prefer it. One knob moves it.
* Live: no QA call was made (USD 0). The quote and Create paths ran against moto fixtures, the real functions and the recorded runs; no deployed server answered `target_minutes: "auto"`.
* The clients were built and unit-tested, not driven on a device or in a browser: the Length menu with Auto first, the label updating while photos are added, TalkBack and VoiceOver reading of the pill and the note were not exercised.
* Library videos and clips with speech: a My media video is counted without speech (the server does not know it at quote time), so a spoken one can need more screen time than Auto planned.
* The long-video share (0.6) is a judgment from three recorded runs.
* The request-text parser covers English and Spanish only (the other nine languages the engine supports get the formula but not their own "2 minutes" phrasing).
* Pre-existing, found on the way and fixed in `Quote.swift`: on the iPhone the quote reader took the numbers 0 and 1 for booleans (`NSNumber(1) is Bool` is true on Apple platforms), so a quote of exactly 1 credit, a balance of 0 or a length of 1.0 was dropped as unusable (silent fallback to the phone's price). Four other backend suites (`test_plans.py` two cases, `test_first_video.py` one, `test_deck.py` one) fail on `main` before this change; they are untouched.
