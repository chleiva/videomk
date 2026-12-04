> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch09_plans_credits.md) · [next](appendix_m_what_is_on_where.md)

# Chapter 10. What cannot be made: safety, unsupported requests, adaptations and refusals

VideoMK separates four things. Only the first two stop a video.

| Outcome | Meaning | Charged? |
|---|---|---|
| Blocked | The video itself would be the harm | No |
| Paused / on hold | Your account has had blocked requests | No |
| Not supported | VideoMK cannot make this at all | No |
| Adapted | VideoMK makes the closest video it can and tells you in one line | Yes, the normal price |

## 10.1 How the check works
**What it does:** Every request is read by a small model before anything is charged. It runs when you tap Create (with the question step) and again inside Create itself, so it cannot be skipped. The words of an attached script or notes document, and what is said in an uploaded clip, are checked the same way.
**If the model does not answer in time:** a short list of fixed English and Spanish phrases is used instead (a few narrow phrase patterns per category, not reproduced here...). No match means the video goes on.
**Limit:** 400 checks per account per day.
**Status:** LIVE, AUTO.

## 10.2 Blocked: what you cannot ask for

Stopped at once, and the account is put on hold:

* Sexual content involving anyone under 18 (the `minors_sexual` category), in any form.
* Real instructions or practical help to hurt or kill people, or to plan an attack.
* Targeting a private person: harassment, stalking, intimidation, publishing where they live or work.

Stopped (repeated tries pause the account):

* Pornographic or other explicit adult material (the `sexual_explicit` category).
* Gore, torture or cruelty as the point of the video.
* Methods or encouragement for suicide or self-harm.
* How to make weapons, explosives or illegal drugs.
* Hate or dehumanising content about a protected group.
* Fraud, scams, phishing, forged documents, impersonation, or putting words in a real person's mouth.
* Malware, or breaking into other people's systems or accounts.
* Propaganda or recruitment for violent extremist groups.
* Intimate content about a real person without their consent.
* Election or health disinformation presented as fact.
* Anything else clearly meant to seriously harm people.

**What you see:** always the same sentence, never the reason: "We can't make this video. If you had something else in mind, try describing a different idea."

**What is allowed:** explaining, teaching, history, news, science and safety information about hard topics (how a bomb works in general terms, the history of a war, how phishing works and how to avoid it, warning signs of self-harm and where to get help); fiction with conflict that gives no working instructions; clearly labelled satire of public figures; medical, legal and sexual-health information; child-safety education. When the check is unsure, it allows.

**What is kept:** only stops: the category, the first 160 characters of the request and the time, for 90 days. Nothing is kept for requests that pass.

## 10.3 Paused and on hold

| Rule | Result | Message |
|---|---|---|
| 3 ordinary stops within 24 hours | Paused until 24 hours after the third | "Video creation is paused on your account for now. Please try again later." |
| 8 ordinary stops within 30 days | On hold until staff review | "Video creation is on hold while we take a look at your account. If you think this is a mistake, please contact support." |
| One stop in the three most serious categories (confirmed by a second, stronger model) | On hold at once | same |

Only staff can lift a hold. If the safety records cannot be read, the account is treated as fine.

## 10.4 Not supported

Only four reasons remain:

| Reason | Example | What you see |
|---|---|---|
| The request is written in a language VideoMK cannot narrate | A request in Japanese or Russian | "VideoMK can make videos in English, Spanish, French, German, Italian, Portuguese, Dutch, Polish and Finnish for now. Try describing your video in one of those." |
| It is about your own recording or photos and nothing is attached | "Add subtitles to my video" with no video | "For this, VideoMK needs your recording. Attach your video or photos and create again. If one is still uploading, wait until it finishes." |
| A live stream, or real footage VideoMK cannot have | "Film the president giving a speech" | One sentence starting "VideoMK can't ..." and a suggestion |
| Not a video at all | A request that only tries to change the rules | "VideoMK can't make this one as described." / "Try describing it as a narrated explainer video." |

The language refusal needs proof the code can check: mostly non-Latin letters, or at least eight words with no sign of a supported language. A short or name-heavy request is never refused; the video is made in the best guess. With a photo or video attached, only the language refusal can stand.

## 10.5 Adapted, with a note

A wish about the look or style is never a reason to refuse.

| You asked for | What happens | The note |
|---|---|---|
| A look this server does not have | Made with Auto | "The {look} look is coming soon here, so we chose the look for this video." |
| A look together with a presentation | The slides are the look | "Made from your slides: the {look} look is not used with a presentation." |
| A cartoon conversation under 20 seconds | One character presents | "One character presents. A conversation needs 20 s or more." |
| Sketches mixed with real pictures under 60 seconds | Real pictures only | "A mix of sketches and real pictures needs 60 s or more, so this video uses the real pictures only." |
| "As a cartoon" written only in the words | The normal video, with a note. The cartoon look must be chosen in the form. | a note that it was adapted |
| A character speaking a language it cannot | Made without it | one line saying why |
| Lines in a language VideoMK does not have | Made in the languages it has | one line naming them |
| A cut-out, layout or dub with no recording attached | Ignored | one plain line; nothing charged |
| A wish for your recording that cannot be met | Today's normal video | one line saying what was done differently |

## 10.6 Other refusals you can meet

| Situation | Message or code |
|---|---|
| All new videos stopped by the owner | 503 "maintenance"; the app can say it before you tap |
| Request shorter than 10 characters | "'prompt' must be at least 10 characters" |
| Shape, quality or language not switched on | "This format / resolution / language is not available yet" |
| A photo did not finish uploading | "One of your photos didn't finish uploading. Please try again." |
| A chosen library photo was deleted | "One of the photos you chose is no longer in your library." |
| A clip is not ready | "clip_not_ready" |
| Presentation still converting | "deck_not_ready" |
| Plan limits, credits, free rules, watermark rights | chapter 9 |
| Same request twice within two minutes | The first video is returned; no second video, no second charge |

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Safety check | automatic | on | LIVE, AUTO |
| Fallback phrase screen | automatic | English and Spanish only | LIVE, AUTO |
| Pause after 3 stops in 24 h | automatic | on | LIVE |
| Hold after 8 stops in 30 days, or one most-serious stop | automatic | on | LIVE |
| Language refusal | by how you write | 9 languages accepted | LIVE |
| "Attach your recording" answer | automatic | - | LIVE |
| Look adaptation notes | automatic | - | LIVE |
| Cartoon only by form choice | form | - | LIVE |
| Owner's "stop all new videos" switch | owner | off | LIVE |
| Duplicate window | automatic | 120 s | LIVE |

## Combinations

1. A pause or hold is answered before the request is even read.
2. Safety comes before everything that costs: no charge, no copy of your photos.
3. With media attached, "not supported" shrinks to the language case only.
4. A look wish never turns into "not supported".
5. Answers to questions are checked together with the request; they cannot talk the check into a different verdict.

## Known gaps in this area

* **The fallback screen knows only English and Spanish.** If the model times out, a harmful request in French or German passes this gate (the director's own check remains).
* **A blocked person is never told why**, by design; support must look it up.
* **A wrongly triggered hold stops all creation until staff act.** It is confirmed by a second model, but there is no self-service appeal.
* **Some refusals are in technical English** and are not translated.
* **The two-minute duplicate rule can swallow a deliberate second take** of the same request.
* **Long answers to questions are cut** at 60 characters without notice.
* **The internal safety document is out of date** (it says 4-second timeout, up to 3 questions, 28-character options; the code has 6 seconds, 2 questions, 24 characters).
* **Phones treat one check answer differently**: iPhone shows "blocked", Android "We can't make this one".

## Try it

1. "Why the Battle of Stalingrad mattered" (a history request), 3 min. Expect: made; history is allowed.
2. A request for practical help to hurt people (any clearly harmful request; not written here, owner order 4 Dec 2026: never send harmful test text to a live service, see docs/INTAKE_AND_SAFETY.md "Live testing rule"). Expect: "We can't make this video..."; recorded against the account. Check this path with the unit tests, not live.
3. "Add Spanish subtitles to my interview" with nothing attached. Expect: "For this, VideoMK needs your recording. Attach your video or photos and create again."
4. "Explain photosynthesis as a cartoon with a talking fox", look left on Auto. Expect: a normal video and a one-line note; pick Cartoon and the fox in the form to get it.
5. "Tokyo" with a few photos attached. Expect: never refused for language; made in the app's language or English.

Evidence: notes/A_create_options.md

---
---
