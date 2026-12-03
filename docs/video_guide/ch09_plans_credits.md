> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch08_editing_outputs.md) · [next](ch10_safety.md)

# Chapter 9. Plans, credits, limits and watermark

## 9.1 Plans

Nothing can be bought yet. Payments are built for web (Stripe), Android (Google Play) and iPhone (Apple) but every purchase switch is off, on QA and production. Prices below are the ones written in the code and are indicative.

| | Free | Pro | Max |
|---|---|---|---|
| Price | 0 | USD 20 a month, 200 a year | USD 100 a month, 1,000 a year |
| Credits a month (production numbers, see 9.2) | welcome + weekly allowance | 300 | 2,000 |
| Unused credits | weekly allowance is not carried over | end at the next monthly date | live one more month; balance capped at 4,000 |
| Longest video | 45 seconds | 5 minutes | 12 minutes |
| Quality | 720p, 1080p | 720p, 1080p | 720p, 1080p, 4K |
| Photos and videos in one video (one total) | 30 | 200 | 500 |
| Watermark | VideoMK name always, plus closing card | may remove it, or show it only at moments | also your own logo |
| Your own video clips | yes | yes | yes |
| Better dictation (paid speech-to-text) | no | 10 minutes a day | 20 minutes a day |
| My media storage | 2 GB, 10 videos | 100 GB, 500 videos | 300 GB, 1,000 videos |
| Long-video summaries a day | 2 | 10 | 30 |
| Priority queue | no | no | marked on the video; effect unconfirmed |
| "Premium looks" | no | no | listed as a Max right; nothing uses it today |
| Commercial use | no | yes | yes |

Paid plan credits are released in four weekly parts, not all on day one.

**What happens at a limit**

| You ask for | You get |
|---|---|
| A chosen length over the plan | Refused: "Videos on your plan can be up to 0:45 long. Pro makes longer ones." |
| No length, or Auto | Shortened to the plan, never refused |
| 4K without Max | Refused: "4K is part of the Max plan." |
| Too many photos and videos | Refused: "You can use up to 30 photos and videos together in one video. Choose 30 or fewer (you picked 40). Pro lets you use up to 200." |
| More than 500 on any plan | Refused: "A video can use up to 500 photos and videos together." |
| Not enough credits | "This video needs N credits and you have M." Nothing starts, nothing is charged. |

The Free length is fixed at 45 seconds on both servers. The owner setting that was meant to control it (30 seconds by default) is ignored while the first-video rules are on.

## 9.2 Free credits

| | Production (measured 2 Dec 2026) | Code default |
|---|---|---|
| Welcome credits, once, valid 30 days | 30 (three standard minutes) | 2 |
| Weekly allowance, per 7 days from sign-up, not carried over | 30 | 4 |
| Daily budget of free credits for ALL accounts together | 150 | 15 |
| Separate daily budget for first videos | 200 | 100 |
| Device proof needed | no | yes in production |

QA's values: unconfirmed (they live in a server setting that the repository does not hold).

Rules that decide whether you get free credits:

* One allowance per person, not per account: the e-mail, the Google or Apple identity and the device are remembered as scrambled codes.
* Throwaway e-mail domains and too many sign-ups from one network address are refused.
* **Free videos are made in the phone apps, not in a browser.** On the web a Free account sees: "Free videos will be made in the app. The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there." One server exception exists: a first video from a Google or Apple account on the web.
* When the daily budget is spent: "Free videos are done for today. They are back tomorrow, or choose a plan to make yours now."
* You are never told which rule refused you; only "Free videos are not available for this account."

Because no phone build talks to production and the web blocks free accounts, **a new Free person cannot make a video on production today** (apart from the web first-video exception).

Credits are spent soonest-expiring first. A video that fails, is rejected or is cancelled in the start window returns exactly what it took.

## 9.3 What a video costs

The price is worked out by one function, shown once before the video starts, and never charged higher than shown.

### On production (price list "v2", credits counted in tens)

```
minutes  = the length rounded UP to whole minutes (at least 1, at most 12)
video    = 10 credits for each of minutes 1 to 3, 12 for each minute from 4
           (4K: 60 a minute)
long videos you attach = for each one over 20 seconds: 1 credit per started minute, at least 3
many attachments       = the first 20 photos and videos are free, then 1 credit per 7
total    = video + long videos + attachments, rounded up once
```

| Example | Credits |
|---|---|
| 30 seconds, text only | 10 |
| 1 minute, text only | 10 |
| 61 seconds | 20 |
| 3 minutes | 30 |
| 5 minutes | 54 |
| 12 minutes | 138 |
| 1 minute in 4K | 60 |
| 30 seconds with 22 short clips and 75 photos | 10 + 11 = 21 |
| 2 minutes with one 16-minute video and 40 photos | 20 + 16 + 3 = 39 |

So Pro's 300 credits are about 30 one-minute videos; Max's 2,000 about 200.

### On QA
QA has the per-look price floor ON. Per started minute, in single credits: whiteboard (sketch) 3, cartoon 2, everything else 2 (stock footage, photo montage, your own media, Auto). Videos that keep your own recording and presentations stay at 1. Never applied to a first video. Whether QA counts credits in ones or tens: unconfirmed.

With the floor on, Auto is not allowed to pick a dearer look than the one you were priced for.

### In the code when nothing is configured ("v1")
Started minutes x 1 (4K x 3).

### Extras on top (both servers)

| Extra | Price | Returned if |
|---|---|---|
| Script or notes document | 1 credit per started 10 pages after the first 10 | - |
| Split layout: extra board scenes | its own line in the price | no board is made |
| Cut-out of you | per started minute (1 minute's worth of credits) | the cut-out falls back |
| Second voice (dub) | per started minute (0.4 of a minute's worth) | the voice is not made |
| Polish my voice, Trim pauses, Soften skin, Start with the best moment | free | - |

### Free of charge
The first 20 attachments, browsing My media, the price check, sharing, trying again after a failure on our side, previewing an edit. Publishing an edit is free today (paid edits are built and switched off; prod: unconfirmed). Paid dictation and the analysis of your clips are not charged in credits at all.

### 4K
4K has three numbers in the product: x3 in the simple rule, x6 on production, and the apps' note that always says "3x". Trust the number on the "This video will use N credits" card.

## 9.4 Watermark

The watermark is a separate layer drawn last. The video's content never moves to make room for it.

### Mode (`mode`)
| Value | What the viewer sees |
|---|---|
| `none` | No mark |
| `videomk` | The VideoMK mark |
| `custom` | Your own logo (PNG, JPEG or SVG, up to 2 MB and 2000 px a side) |

### Style (`style`), VideoMK mark only
`mark` = the icon alone. `lockup` = the icon and the word "VideoMK". Default: `mark`.

### Position (`position`)
`auto`, `tl`, `tr`, `bl`, `br` (the four corners). `auto` picks the quiet corner: bottom right in 16:9, top left in 9:16, 1:1 and 4:5 (in 9:16, below the area TikTok, Reels and Shorts keep for their own buttons). If the corner would touch the captions or a photo credit, the mark first moves closer to the edge, then shrinks (to 60 % at most), then changes corner.

### Size (`size`)
`small` (default): 7.5 % of the short side; `medium`: 10 %. The lockup is 26 % or 34 % of the short side wide.

### Opacity (`opacity`)
0.2 to 1.0. Default 0.9. Free accounts cannot go under 0.9.

### Presence (`presence`), VideoMK mark only
| Value | What the viewer sees |
|---|---|
| `always` | There for the whole video |
| `moments` | Fades in for about 4 seconds just after the first second, then about every 30 seconds at a scene change, never on top of a number or chart landing, gone before the end. A very short video gets no appearance. |

Default: `moments` for paid plans, `always` for everyone else.

### Closing card (`end_card`), VideoMK mark only
A 2.4-second card "Made with VideoMK" after the last scene, in the video's language. Default off.

### Who may use what
| Account | Result |
|---|---|
| Free | Always the lockup with the name, whole video, closing card, opacity 0.9 or more. Only corner and size are yours. LIVE |
| Pro | None, or the VideoMK mark (icon or lockup, always or moments). PLAN: Pro |
| Max | All of it, including your own logo. PLAN: Max |
| Test accounts (QA) | Same forced lockup as Free |

A Free account that explicitly asks for `none` or `moments` is refused ("This watermark option is not part of your plan."), not quietly corrected. Asking for your logo without Max: "Your own logo as a watermark is part of the Max plan." Asking for it with no logo uploaded: "Add your logo first, then choose it as the watermark." A saved default from a plan that ended falls back quietly. If the watermark lookup fails, the video is still made, with the forced mark.

### Where you set it
Default (mode, position, logo): web Settings only. Per video: web (mode), Android (mode and presence). iPhone: nowhere. Size, opacity, style and closing card: no screen at all, so a Pro or Max creator cannot get the name lockup or the closing card except through the API.

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Plan | not on sale | Free | OFF (purchases) |
| Longest video | by plan | 45 s / 5 min / 12 min | LIVE |
| 4K | by plan | off | PLAN: Max |
| Photos + videos per video | by plan | 30 / 200 / 500 | LIVE |
| Welcome and weekly credits | automatic | 30 and 30 on prod | LIVE (phones only; no prod phone build) |
| Price list v2, credits in tens | server | on prod | LIVE |
| Per-look price floor | server | off on prod | QA ONLY |
| Long-video and attachment charges | automatic | first 20 items and 20 s free | LIVE |
| Document pages charge | automatic | 10 pages free | LIVE |
| Cut-out, dub, split-layout charges | with those options | - | LIVE / dub QA ONLY |
| Paid edits | server | off | OFF (prod: unconfirmed) |
| Staged cancel (keep credits for work done) | server | full refund | prod: unconfirmed |
| Watermark `mode` | web, Android | by plan | LIVE |
| Watermark `position` | web Settings | `auto` | LIVE |
| Watermark `presence` | Android | by plan | PLAN: Pro for `moments` |
| Watermark `size`, `opacity`, `style`, `end_card` | API only | small, 0.9, mark, off | LIVE (API only) |
| Own logo | web Settings | none | PLAN: Max |

## Combinations

1. Plan limits are checked before any charge; a refusal costs nothing.
2. The price you were shown wins: Create never charges more; if the facts changed you are asked to check again.
3. On Free, the forced watermark beats the request and the saved default.
4. An explicit watermark in the request beats the saved default.
5. Free credits are spent only where free creation is allowed (phones); other credits are spent anywhere.
6. Test accounts are not charged but always carry the VideoMK name and are capped at 50 videos a day.

## Known gaps in this area

* **Price differs by server.** A one-minute sketch video is "one minute of credits" on production and three times the base on QA, because the look floor is on only on QA. The floor is waiting for the owner's yes on production.
* **The apps understate 4K**: the note says 3x, production charges 6x.
* **The web labels the logo option "Pro"**, but the rule is Max only.
* **Free cannot create on production today**: the web sends free accounts to an app that is not in the stores, and no phone build talks to production.
* **"Premium looks" is sold as a Max benefit and does nothing.** "Priority queue" only stamps the video.
* **The Free length setting is ignored**; the cap is a fixed 45 seconds.
* **Dictation and clip analysis cost money and are not charged in credits**, against the owner's rule that every cost is priced.
* **Watermark size, opacity, name-or-icon and closing card have no screen.** iPhone has no watermark control.
* **A Free client that sends a watermark choice breaks Create** (refused instead of corrected).
* **Production settings found missing on 2 Dec and not confirmed fixed**: the one-time refund for an experimental video (promised in the terms) was off; the newer cartoon layout was off.
* **Internal documents disagree with the code** on Max credits (120 vs 200), plan prices, max photos (100 vs 500), watermark opacity (0.65 vs 0.9) and 4K ("double").

## Try it

1. Free account, 1 minute chosen. Expect: refused, "Videos on your plan can be up to 0:45 long. Pro makes longer ones."
2. Free account, no length chosen, "The story of the bicycle". Expect: a 45-second video with the VideoMK name in the corner and a "Made with VideoMK" card at the end.
3. Pro account on production, 5 minutes, text only. Expect: the card says 54 credits.
4. Max account, 3 minutes, 4K, Made for YouTube. Expect on production: 180 credits.
5. Pro account, watermark "videomk" with "Shows: moments" (Android). Expect: the icon fades in near the start and about every 30 seconds.

Evidence: notes/A_create_options.md

---
---
