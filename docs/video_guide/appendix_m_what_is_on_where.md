> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch10_safety.md) · [next](appendix_x_master_matrix.md)

# Appendix M. What is on where

> **The web and the phones do not use the same server.**
> * **Web app (app.videomk.com) -> PRODUCTION.** Production runs older server code (version `a0f57435`, 3 Dec midday) than the main code line, and its newer quality switches are off.
> * **iPhone (TestFlight) and Android (test builds) -> QA.** QA runs the main code line with the newer switches on. No phone build is configured for production; a plain store build would show "not configured".
> * So the same request gives a different video, and a different price, on the web than on a phone.
> * Production had 0 real users on 2 Dec, and sign-up e-mails could not reach the public yet.
>
> Values marked "measured" come from a read of the live servers on 2 Dec 2026. Many settings live on the server, outside the code, and can be changed without a release; where no record exists the cell says unconfirmed.

## M.1 Deploy switches

| What it controls | Code default | QA | PROD |
|---|---|---|---|
| Shapes accepted | 16:9 only | all four | all four |
| Shapes marked beta | none | 9:16, 1:1, 4:5 | same |
| 4K offered | no | yes | yes |
| Languages the form can force | en, es | en, es | en, es |
| Languages a video can be narrated in | en, es | 9 | 9 |
| Characters each in their own language | off | on | on |
| Question step | off | on | on |
| Cartoon scenes | off | on | on |
| Whiteboard / sketch look | off | on | on |
| Cartoon cast (presenters) | off | on | on |
| Animated backgrounds | off | on | on |
| 3D loop backgrounds | off | on | on, but the loop files were missing on 2 Dec |
| Plans and limits | on | on | on |
| Watermark feature | on | on | on |
| Presentations and documents | off | on | on |
| Own video clips, prepare after Create, start window plumbing | off | on | on |
| Long videos understood | off | on | on |
| Own image catalog | off | on | on, but empty on 2 Dec |
| Generated clips and object cut-outs | off | on | off on 2 Dec (settings file missing) |
| "Try again from where it stopped" | QA only | on | on |
| First-video rules (and Free 45 s) | QA only | on | on |
| Default length | 3 min | 3 min | 3 min |
| Script model effort | - | high | standard |
| Test accounts that are not charged | - | allowed | not allowed |
| Safety gate | on | on | on |

## M.2 Server settings (changeable without a release)

| What it controls | Code default | QA | PROD |
|---|---|---|---|
| Price model | v1 | unconfirmed | v2 (measured) |
| Credits counted in | ones | unconfirmed | tens (measured) |
| 4K price | x3 | - | 60 a minute (measured) |
| Per-look price floor | off | on | off |
| Plan limits enforced | yes | - | yes (measured) |
| Welcome / weekly / daily budget / first-video budget | 2 / 4 / 15 / 100 | unconfirmed | 30 / 30 / 150 / 200 (measured) |
| Free videos from a browser | no | a value is set (unconfirmed which) | no |
| Device proof for free credits | by stage | no | no (measured) |
| Photos + videos per video by plan | 30 / 200 / 500 | default | default |
| Seconds used of a short clip | 15 | default | default |
| When attached media is analysed | at upload | lazily | at upload |
| Auto length | on | on | on |
| Longest request text | 10,000 | default | default |
| Start window seconds | 10 | - | - (no client uses it) |
| What a stop returns | everything | unconfirmed | unconfirmed |
| Paid edits | off | unconfirmed | unconfirmed |
| Usage screen data | off | unconfirmed | on (measured) |
| AI data consent required | no | no | no (measured) |
| Buying a plan (web / Google / Apple) | off | off | off |
| Templates | off | unconfirmed (seen in use on QA) | unconfirmed, expected off |
| Dynamic motion | off | on | off |
| Second voice (dub) | off | on | off |
| Person cut-out | on | on | on |
| Polish my voice, Trim pauses, Soften skin | on | on | on |
| "Experimental" tag on | cartoon, person cut-out, dub | same | same |
| One-time refund for an experimental video | off | on | off on 2 Dec |
| Cartoon layout | v1 | v2 | v1 on 2 Dec |
| Chronological order of dated media | on | on | on |
| Sketch scenes inside other looks | on | on | on |
| Wider stock search | off | - | set (measured) |
| Daily budget for clip analysis | USD 5 | USD 25 | USD 5 |
| Paid dictation | on | on | on |
| Long-video summaries | on | on | on |
| Sound-effects library | off | off | off |

## M.3 Quality switches that are on for QA and off for production by default

A stored value overrides the default; none was recorded for production.

| Switch | What a creator would notice |
|---|---|
| Picture guarantee | A scene that needs a picture never shows as a bare text card |
| Real backdrops for text scenes | Text sits on a real picture instead of a plain colour |
| Maps v2 | Maps in short videos too, more of them, full-bleed |
| Style row (`visual_style`) | Editorial / Documentary / Social overlays |
| Text contrast guarantee | Big words over pictures stay readable |
| Sourcing v2 | More real, correctly licensed pictures |
| Sketchboard layout v3 | One stable, larger stage; characters keep their size |
| Human presenters | Five human characters in the cast |
| Presenter backdrops | Office and studio rooms behind presenters |
| Scene labels in the video's language | "EXAMPLE" becomes "EJEMPLO" in a Spanish video |
| Flow v2 | Flow diagrams drawn as journeys, ribbons, stairs, hubs |
| Upload optimiser | Android sends a smaller copy of attached videos |

Production's deployed code does not contain the Style row, the upload optimiser or the human presenters at all.

## M.4 By client

| | Web (PROD) | iPhone (QA) | Android (QA) |
|---|---|---|---|
| Newer quality switches (M.3) | off | on | on |
| Price | v2 in tens, no look floor | QA rules, look floor on | same as iPhone |
| Free account can create | no ("made in the app"), except a first video with Google or Apple sign-in | yes | yes |
| Dynamic motion, dub | not offered | motion yes, dub no | motion yes, dub shown but broken |
| Cartoon layout | v1 | v2 | v2 |
| Generated clips, image catalog, 3D loops | missing on 2 Dec | on | on |
| Only use my media | never | default on | default on |
| Regional accent | no | yes | yes |

## M.5 Emergency switches (owner)
Stop all new videos; stop video upload; stop long-video summaries. All off.

## Known gaps

* The live server settings are not recorded anywhere in the repository; the 2 Dec read is the last evidence. A dated export of both servers' settings should be attached to this guide.
* The requirements tracker still marks many live features as "not deployed".
* Production's missing pieces from 2 Dec (loops, catalog, generated clips, cartoon layout, experimental refund, lazy analysis) are not confirmed fixed.
* The main checkout on the owner's Mac is 1,151 commits behind the main code line; anything read from it describes 28 Nov.

Evidence: notes/A_create_options.md (section 6), docs/PRODUCTION_SWITCH_R389.md, docs/WEB_PROD_SWITCH_R441.md, docs/WEB_PROD_PUBLISH_R446.md
