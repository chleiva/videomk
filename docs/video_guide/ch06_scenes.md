> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch05_media.md) · [next](ch07_voice_music_sound.md)

# Chapter 6. What a video is made of: scenes, themes, captions, motion

A VideoMK video is a row of **scenes**. Each scene shows one idea for a few seconds while the voice says it. Internally a scene belongs to a **beat**: one idea, its narration, and one picture. The **planner** (the model step that writes the beats) picks a scene type for each beat from a menu. Code then checks the result, enforces limits and repairs what is broken.

You never pick a scene type on the Create form. You steer with the words of your request, the look, the length, the shape, and a few typed settings (Colors, Subtitles, Style, Motion). After the video exists, the editor can change any scene.

**About the status labels in this chapter.** Several picture features are controlled by runtime switches. Their code default is ON in QA and OFF in production. A stored setting can override the default without a deploy, and that stored value cannot be read from the repository. Those features are marked **QA ONLY (prod: unconfirmed)**. What decides it: the stored configuration of the production stage (`plans_admin.py config get`).

---

## 6.1 How a scene type gets chosen

**What it does:** decides what kind of picture each beat gets.
**How you set it:** automatic. VideoMK decides from your request, the look, the length, your media and the switches of the stage. There is no API field that names a scene type at Create time.
**If you say nothing:** the planner uses the plain types first (photo, clip, list, title, chart, timeline, number, quote) and a specialised type "only where it makes the idea clearer", about one beat in four at most.
**Status:** AUTO.

### The menu the planner chooses from

| Kind of video | Scene types on the menu |
|---|---|
| Normal video (real look), a minute or more | The 10 plain types and 26 specialised ones (sections 6.2.1 to 6.2.10) |
| Normal video, a minute or more, no own media, no deck | The same, plus a hand-drawn board scene (`whiteboard`) as an insert |
| Video made from your own photos | The same, plus `photo_frame`, `photo_collage`, `chapter_card` |
| Under a minute (short-form), no own photos | Only `title`, `bullets`, `stat`, `quote`, `image`, `gallery`, `clip`, `counter`, `kinetic_text`, `checklist`. `code` is kept for a coding topic. `map` is added where maps v2 is on |
| Whiteboard look | Only `whiteboard` |
| Cartoon look | Only `presenter`, plus `vector_scene` when cartoon landscapes are offered |
| Deck to video | `slide` (one per slide) |

Menu filters:
* Stock photos not allowed (photo density 0, own media only, or the stock-photo ingredient left out): `image`, `gallery` and `annotated_image` leave the menu. Your own photos still use `image` and `gallery`.
* Stock footage not allowed (current events, own media only, or the stock-video ingredient left out): `clip` leaves the menu, unless you attached your own clips.

### Rules the planner is given
* Beat 1 is never a title card or chapter card. It opens on a picture, a clip or a number.
* Never the same scene type more than twice in a row.
* The picture shows what is being said at that moment. On screen go key words, numbers and labels, never the narrated sentence.
* When a scene shows several items, the narration names them in the order shown. Each item appears when it is spoken.
* What your request says about pictures ("many photos", "only photos", "footage", "no text cards") wins over these defaults.
* Under a minute: at most 2 or 3 different scene types, a new picture about every 4 seconds, no pauses, a list of at most three items.

### What code enforces afterwards (silently)
| Rule | What happens |
|---|---|
| Per-video budgets | `kinetic_text` 3, `code` 4, `equation` 3, `annotated_image` 3, `map` 3 (5 in a long video and 2 in a short one where maps v2 is on). Any extra becomes a title card |
| Broken content | A scene whose content fails its checks becomes a title card showing the first short sentence of its narration (10 words at most) |
| Opening | A new real-look video that still opens on a title card: the card becomes a photo of the subject, else the same line as big words (`kinetic_text`) |
| Stock photo budget | 10 stock photos per minute by default and at most. A gallery counts each photo. Over budget: the gallery is trimmed, then scenes become title cards. Your own photos never count. A short video may carry up to one photo per 1.5 seconds |
| Clip and long narration | A stock clip under more than 36 spoken words (45 for a montage) becomes a still photo. A montage needs about 6 words per clip, else it is reduced |
| Missing media | Gallery with one photo found: a single photo. No photo: title card. Clip with no footage: a still photo, else a title card. Photo not found: title card. Where the media invariant is on (QA ONLY), the scene is repaired instead: a place becomes a map, or the beat borrows a neighbour's picture, or it gets a real background |
| Board inserts | In a normal video: at most a quarter of the beats, 2 per minute, 12 per video, runs of 1 to 3 beats, two other scenes between boards, never beat 1. A board that fails becomes a diagram or a list |

### How every scene adapts to the shape of the video
All 43 scene types have their own layout for 16:9, 9:16, 1:1 and 4:5. No scene is shown as a small framed landscape card. The word "Beta" next to 9:16, 1:1 and 4:5 in production is only a label on the format choice.

| Shape | Canvas (design units) | Area scenes may use, subtitles on | Text size vs landscape |
|---|---|---|---|
| 16:9 | 1920 x 1080 | x 140 to 1780, y 70 to 800 | 1.00 |
| 9:16 | 1080 x 1920 | x 72 to 1008, y 310 to 1385 | 1.22 |
| 1:1 | 1080 x 1080 | x 80 to 1000, y 150 to 840 | 1.12 |
| 4:5 | 1080 x 1350 | x 80 to 1000, y 150 to 1080 | 1.15 |

In 9:16 a strip 130 units wide on the right, low on the frame, is kept clear for the platform's buttons. Typical re-flows in tall and square frames: side by side becomes stacked, left-to-right flows run top to bottom, a bar chart with more than 5 categories becomes horizontal rows, timelines run down a spine on the left.

---

## 6.2 The 43 scene types

"How to get it" says what makes the planner choose the type. Nothing here is guaranteed by words alone, except where noted. Limits are enforced by code.

### 6.2.1 Plain types (always on the normal menu)

| Name (`id`) | What the viewer sees | When it is used / how to get it | Limits | Status |
|---|---|---|---|---|
| Title card (`title`) | A large centred heading, an accent bar, a subtitle. It enters as one calm motion | Chapter openers and section breaks. Also the universal fallback card and the closing card | Title 70 characters, subtitle 110. Never the first scene. May be a pause | LIVE |
| List (`bullets`) | A heading and 2 to 5 short points. Each point appears as it is spoken and the one being said is lit. Five looks: `rail` (numbered discs on a rail, the default), `spotlight` (huge type, one line lit), `icons` (rows with an icon tile), `cards` (a card grid), `keywords` ("Keyword: explanation") | Lists and key points. The planner picks the look and the colour; you cannot set them | Heading 50, items 80 characters each (cut at a word). Colours: `indigo coral teal amber emerald violet rose sky` or the theme colour. An icon is used only when a word of the item names one; otherwise the list is numbered | LIVE |
| Flow diagram (`diagram`) | Boxes joined by arrows that draw on in order. The box being narrated is lit. Arrow labels sit as small chips. Four looks: `cards` (default), `pills`, `ladder`, `stack` | Processes, causes and effects, architectures. Name the steps in order in your request | 2 to 8 boxes (the planner is asked for 3 to 7), label 60 characters, up to 12 arrows, arrow label 40. Landscape: left to right, 4 columns then a second row. Tall and square: top to bottom | LIVE (redesigned variants: section 6.7) |
| Chart (`chart`) | Bars that grow, or a line that draws, with values. The first value is on screen within 1.2 seconds | Real numbers from the research notes or your request. Give the numbers in the prompt | `bar` or `line` only. 2 to 8 values, label 16, unit 6. Values more than 50 times apart are discouraged | LIVE |
| Timeline (`timeline`) | A line with dots and dated cards, each appearing when spoken | History, sequences over time. Give dates | 2 to 6 events, date 12 characters, label 80. The whole label is always shown | LIVE |
| Big number (`stat`) | One number that counts up, with a label. A percentage from 0 to 100 gets a ring | One striking number from the notes or your request | Value 12 characters (number and unit), label 70. A year ("1969") or "1 in 5" is shown as written, not counted. May be a pause | LIVE |
| Quote (`quote`) | A large quotation mark, the quote, a short rule and who said it | Only real, well-known quotes that are in the notes or your request | Text 180, attribution 50. May be a pause | LIVE |
| Photo (`image`) | One photograph filling the frame with a slow push-in, a dark fade at the bottom for the subtitles, a small credit top right, optionally one big word | Named places, objects, kinds of people. Also one of your own photos | Search words 2 to 6. Big word 24 characters. May be a pause | LIVE |
| Photo sequence (`gallery`) | 2 to 6 photos one after another inside one beat. Each cuts in when its subject is named, with a 0.6 second dissolve and alternating slow moves | Narration that names or compares several places or things; a mood montage | 2 to 6 photos, each at least 1.6 seconds. May be a pause | LIVE |
| Footage (`clip`) | Stock video filling the frame behind the voice, with a slow push-in. A montage plays 2 to 4 short clips with a quick dissolve. Footage never loops | Things that move: places, nature, animals, weather, cooking, people at work. Never a named person, place, brand or number. Not for current events. Also your own clips | Single clip for 10 to 18 words, montage for 20 to 45. Own clips: `fill`, `fit` (whole over a blurred copy) or `card`; they can start later, freeze on a frame, play backwards or repeat, and then play without their own sound. May be a pause | LIVE |

Photos are never cropped onto a face. One of your own photos that would lose more than about 28% to a crop is shown whole over a blurred, darkened copy of itself. In tall and square frames a stock photo is cropped around its most detailed area, not its centre. In a 4K video, footage too small to fill the frame is shown in a rounded window over a glow of itself.

### 6.2.2 Text
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| One big sentence (`kinetic_text`) | One sentence, large and centred, with one word or phrase bigger in the accent colour. The whole sentence comes in at once | A thesis, a rule, a punchline, "the one sentence to remember" | 140 characters, at least 2 words. 3 per video | LIVE |
| Definition (`definition`) | A card: the term, its plain definition, then origin and example rows | Ask what a term means or where a word comes from | Term 40, definition 160, origin 80, example 100 | LIVE |
| Counting number (`counter`) | A big number that counts up (or down from a start value) in about 1.5 seconds, with unit, label and an optional change line ("+12% vs 2020") | One headline figure, a growth, a total | Unit 8, prefix 4, label 70, change line 24 | LIVE |

### 6.2.3 Lists
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Checklist (`checklist`) | Rows ticked off one by one; a "no" shows a cross | Requirements, dos and don'ts, what is included | 2 to 6 items, 70 characters | LIVE |
| Ranking (`ranking`) | A countdown: the last place appears first, number 1 last and emphasised | "Top 5 ...", a countdown | 3 to 7 items, label 40, value 14, note 60 | LIVE |
| Table (`table`) | A clean grid, rows appearing in order; one row or cell can pulse | Specs, prices, schedules | 2 to 4 columns, 2 to 6 rows, cell 22 characters | LIVE |

### 6.2.4 Compare
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Versus (`versus`) | Two things side by side, matching rows one by one, an optional verdict and winner | "X versus Y", "compare A and B" | Exactly two sides, 2 to 5 rows, row values 30 characters, verdict 80. A winner only if the narration declares one | LIVE |
| 2x2 matrix (`matrix`) | Two labelled axes and items placed in the four quadrants | Options judged on two qualities (cost against value) | 2 to 8 items, labels 24 | LIVE |

### 6.2.5 Data (numbers only from the notes or your request)
| Name (`id`) | What the viewer sees | Limits | Status |
|---|---|---|---|
| Pie or donut (`pie`) | Slices appear with their share; the largest is lifted; a donut shows the total in the middle | 2 to 6 positive parts | LIVE |
| Area trend (`area`) | One filled line drawing left to right; the last value is called out | 3 to 8 points | LIVE |
| Stacked bars (`stacked`) | Stacked bars with a legend and the total above each | 3 to 8 categories, 2 to 4 series, no negative values | LIVE |
| Scatter (`scatter`) | Points popping in on two labelled axes | 3 to 12 points | LIVE |
| Bar race (`bar_race`) | Horizontal bars that grow and change rank as the periods advance, with a big period label | 3 to 10 periods, 3 to 8 series | LIVE |
| Same-scale comparison (`scale_compare`) | Things drawn to one scale (heights, areas, sizes). Values more than 50 times apart get a marked break | 2 to 6 items | LIVE |
| Pictogram (`pictogram`) | A grid of icons where some light up, beside "1 in 5" or "20%" | 10 to 100 icons; `person`, `dot`, `square`, `heart` or `house` | LIVE |

### 6.2.6 Process
| Name (`id`) | What the viewer sees | Limits | Status |
|---|---|---|---|
| Steps (`steps`) | Numbered cards; each lights as it is named, earlier ones stay muted | 3 to 6 steps, label 40, detail 80 | LIVE |
| Funnel (`funnel`) | Stages that narrow from top to bottom, a value inside each | 3 to 5 stages | LIVE |
| Flowchart (`flowchart`) | Boxes and arrows laid out automatically; decisions are diamonds with labelled branches | 3 to 8 boxes | LIVE |
| Sequence diagram (`sequence`) | Lifelines for people or systems and numbered arrows between them | 2 to 4 actors, 3 to 8 messages | LIVE |

### 6.2.7 Maps
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Map (`map`) | A map drawn in the video's colours. Five modes: `focus` (frames 1 to 4 places), `regions` (countries or states filled in, with a "Borders as of today" line), `points` (pins with labels), `route` (stops joined by a line that grows along the journey with a moving head), `arcs` (curved connections with arrowheads). Each place lights up when it is named | Name places, a journey, a spread or connections in your request | Up to 12 regions, 8 pins, 8 stops, 8 arcs. 3 maps per video. Names only: no street maps, no historical borders, no colour-scale maps, no spinning globe. Ambiguous names ("Georgia") are refused and the scene becomes a title card. Not on the short-form menu | LIVE |
| Maps v2 | The map fills the whole frame, the subject glows, coasts, lakes and rivers are drawn, the camera flies in from the region, pins drop with a bounce. 5 maps in a long video, 2 in a short one, and maps are allowed under a minute as a 2 to 4 second insert | Automatic where the switch is on | | QA ONLY (prod: unconfirmed) |
| Locator globe | A small globe in a corner of a photo or clip scene showing where the named place is. VideoMK adds it when the narration names a place; it can also turn a text scene about "where" into a map | Automatic. At most 4 per video, one per 25 seconds, never with a big word | | QA ONLY (prod: unconfirmed) |

### 6.2.8 Code and maths
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Code (`code`) | A dark editor window. The code types on, then each explained step lights its lines with a note. Modes: `code`, `terminal` (commands typed, output shown), `diff` (added lines green, removed red) | A coding tutorial; paste the snippet in your request | 18 lines of 70 columns, 900 characters, 5 steps. 4 per video, at least 5 seconds. The window is dark in every theme | LIVE |
| Equation (`equation`) | Typeset formulas (fractions, powers, roots, sums, integrals) shown one after another | A standard formula or a derivation | 1 to 4 formulas of 80 characters, plain notation, no LaTeX. A formula that cannot be read turns the scene into a title card. 3 per video | LIVE |

### 6.2.9 People and sources
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Headline (`headline`) | 1 to 3 news-headline cards with outlet, date and source | News topics with research. Each headline is checked word for word against a cited source; if none passes, the scene becomes a title card | 140 characters each | LIVE |
| Chat (`dialogue`) | Chat bubbles, one colour and initial per speaker, typing dots before each bubble | A question and answer, an interview, a myth and its reply | 2 to 6 turns, 2 or 3 speakers, 120 characters a turn | LIVE |
| Presenter (`presenter`) | A cartoon character beside a card with points, a small chart, a picture, a hand-drawn board, or your own photo or video. Two or three characters for a conversation | Only in a cartoon video (chapter on looks) | Heading 48, up to 4 points, up to 5 bars, up to 8 board items | LIVE, EXPERIMENTAL |

### 6.2.10 Media
| Name (`id`) | What the viewer sees | How to get it | Limits | Status |
|---|---|---|---|---|
| Icon cards (`icons`) | 2 to 6 cards, each with a hand-drawn drawing and a label. A card with no fitting drawing shows its number in clean type; an unrelated symbol is never used | Features or categories that each have an obvious everyday symbol | Label 24, sub-line 40. Two other card looks exist (photo cards, type-only cards) but nothing lets you choose them | LIVE (card look: AUTO) |
| Labelled photo (`annotated_image`) | A real photo with numbered pins on its parts and a legend | "Show the parts of ..." | 2 to 4 labels. A pin is kept only when two checks agree on where it is; with no pin left it is a plain photo. Never faces. 3 per video | LIVE |
| Board (`whiteboard`) | A marker draws simple pictures, writes words, adds arrows, underlines, circles, ticks and small hand-drawn charts. The camera pans between boards and pulls back at the end | The whiteboard look, or automatically as an insert in a normal video | Up to 20 items per board. Paper, night or neon sheet (chapter on looks) | LIVE |
| Cartoon landscape (`vector_scene`) | A flat cartoon setting with drifting layers, clouds and small moving things; no people, no text | Only inside a cartoon video: one beat in five at most, never first, last or twice in a row | 4 to 12 seconds | LIVE, EXPERIMENTAL |
| Slide (`slide`) | One slide of your deck, whole, over a blurred copy of itself, with a gentle push toward the part being discussed while the rest dims | Deck to video only | | LIVE |

### 6.2.11 Scenes for your own photos
| Name (`id`) | What the viewer sees | Limits | Status |
|---|---|---|---|
| Framed photo (`photo_frame`) | One of your photos, whole, as a framed piece with a slow 5% zoom, a title and a date chip. Frames: `polaroid` (default), `matte`, `tilted`, `film`, `pinned` | Title 50, subtitle 80, date 30 | LIVE |
| Collage (`photo_collage`) | 3 to 9 of your photos together, appearing one by one. Layouts: `mosaic`, `polaroids`, `grid`, `filmstrip`, `stack` | At least 4 seconds. VideoMK picks the layout: polaroids up to 4 photos, grid for 7 or more of one orientation, else mosaic | LIVE |
| Chapter opener (`chapter_card`) | A full-screen opener: a small uppercase line, a title, a subtitle, optionally one of your photos blurred behind | Only in a story with 3 or more chapters | LIVE |

VideoMK groups your photos into moments: one photo (photo or framed photo), 2 to 5 shown one after another (photo sequence), 3 to 9 shown together (collage). More than 5 in one moment is always a collage. Count about one second of video per photo.

**Not available as scenes:** split screen (it exists only for videos led by your own recording), colour-scale maps, gauges, treemaps, function plots, person profile cards, before/after wipes, AI-generated illustrations.

---

## 6.3 Colors (`theme`)

**What it does:** sets the background, the text colours, the accent colours, the cards and the subtitle chip of the whole video.
**How you set it:** "Colors" in the Create options on web, iPhone and Android; API field `theme`; the editor afterwards. A background wish in the prompt can also set it (see below).
**Values:**

| Value | What you get |
|---|---|
| `midnight` | Dark navy to indigo background, white text, indigo and cyan accents |
| `paper` | Warm off-white background, dark ink text, rose and blue accents, white cards |
| `sunrise` | Deep purple to magenta background, cream text, orange and yellow accents |

**If you say nothing:** the planner picks one of the three. Anything unusable becomes `midnight`. A deck video starts on `midnight`.
**Limits and interactions:**
* A whiteboard video is always on `paper`. The apps hide Colors for it; the API accepts the field and ignores it without an error.
* If you chose no colours and your prompt asks for a coloured background, the theme follows: a light background gives `paper`, a warm one `sunrise`, purple, blue or green gives `midnight`.
* With the look on Auto, choosing Colors rules out the whiteboard look.
* An unknown value is refused: "'theme' must be one of: midnight, paper, sunrise".
* Fonts do not change with the theme and you cannot choose them. Scene text and subtitles use Inter; code uses a monospace face; equations a maths face; headline cards a serif face.
* Lists and diagrams may take one of 8 accent colours of their own, chosen by the planner.
* A video whose boards are drawn in the night or neon sketch style gets a matching dark set of colours for all its cards. VideoMK decides; it is not a Colors choice.

**Status:** LIVE.

---

## 6.4 Subtitles (`captions`)

**What it does:** burns the spoken words into the picture, karaoke style.
**How you set it:** "Subtitles" switch on web, iPhone and Android; API field `captions` (true or false); the editor afterwards.
**What the viewer sees:** a rounded dark chip with the sentence being spoken. Words already said are white, the current word is in the theme's highlight colour, words to come are dimmed. One style only: you cannot choose the font, colour, size or position.
**If you say nothing:** on.

| Shape | Where the chip sits | Type size | Words per page |
|---|---|---|---|
| 16:9 | Bottom band, chip ends at 1010 of 1080 | 46 | 11 |
| 9:16 | Above the platform zone, chip ends at 1600 of 1920 | 58 | 7 |
| 1:1 | Chip ends at 1020 of 1080 | 50 | 8 |
| 4:5 | Chip ends at 1290 of 1350 | 52 | 8 |

**Limits and interactions:**
* Two lines at most in tall and square frames; the text shrinks before it would run to a third line. A very long word shrinks the page and is never drawn past the frame.
* A page breaks at the end of a sentence or clause where it can.
* With subtitles off, scenes use the freed space, so the same video is laid out slightly differently.
* No subtitles appear on pause beats, on the closing card, on the thumbnail, or while your own clip plays with its own speech.
* A wrong type is refused: "'captions' must be true or false".
* Numbers on screen follow the video's language: 1,250.5 in English; 1250,5 and 12 345,6 in Spanish, French, German, Italian, Portuguese, Dutch, Polish and Finnish.

**Status:** LIVE.

### Translation line (`translation`)
**What it does:** in a conversation where characters speak different languages, shows a smaller row under the subtitles with the line in the video's main language.
**Values:** `auto` (under lines in another language), `on` (under every line), `off`.
**Limits and interactions:** it shows even when Subtitles are off. With it, the subtitle is a little smaller and its pages shorter. Two lines at most, then "...".
**Status:** LIVE (only in multilingual conversations; chapter on languages).

### Subtitle variants VideoMK applies by itself
| Variant | What changes | Status |
|---|---|---|
| One-line subtitles in 9:16 | In cartoon layout v2 and sketchboard layout v3, 9:16 subtitles are one line of at most 4 words and end where the platform's own zone begins (TikTok, Reels, Shorts: 320 from the bottom) | QA ONLY for sketchboard v3 (prod: unconfirmed); cartoon v2 is OFF by default |
| Pop subtitles | In the Dynamic motion style: 1 to 3 words at a time, larger, with a spring pop and a yellow key word. Latin alphabets only; other scripts keep the normal style | OFF (section 6.6) |
| Contrast guarantee | The chip and word colours are tuned to the picture under them so every word stays readable | QA ONLY (prod: unconfirmed) |
| Scene words in the video's language | Words scenes draw themselves ("Origin", "Example", "Total", "Source:", "Borders as of today") appear in the video's language (EN ES FR DE PT IT NL PL FI). Without it they are English in every video | QA ONLY (prod: unconfirmed) |

---

## 6.5 Motion in the normal ("Calm") video

All of this is automatic. **Status: AUTO, LIVE.**

| Behaviour | What the viewer sees |
|---|---|
| Change of scene | One transition: a 0.4 second crossfade. Consecutive panels of one board cut without it. There are no wipes, slides or zoom transitions, and you cannot choose one |
| End of the video | The last scene holds 1.4 seconds longer and the final 0.7 seconds fade to black. A separate closing card may follow (section 6.8) |
| Photos | A slow push-in (to 114%) for a single photo. A photo sequence alternates push-in and slow pans. Framed photos zoom 5%, footage 6%, slides at most 8% |
| Headlines | Titles, quotes, big sentences, big numbers and section headings fade in and rise slightly in half a second at the start of the scene, line by line at most. They never wait for the voice and never appear word by word |
| Items tied to the voice | List items, diagram boxes, chart bars, timeline events, map places, steps, table rows and photo cuts appear just before the word that names them (0.15 seconds), at least 0.3 seconds apart. The first item is on screen within 1 second, so a scene is never empty |
| Parts arriving | A quick fade with a small overshoot; arrows draw on; a faint dot grid drifts behind lists and diagrams |
| Number count-ups | Big numbers start at 20% of their value the moment the scene starts, settle on the exact value in about 1.5 seconds, then hold. No frame ever reads "0" |
| Text fit | Text is shrunk first, then a long word is broken with a hyphen, then cut with "...". It is never drawn past its box |
| Big word on a picture | One word of the subject (24 characters) in white with a soft shadow, over a photo, sequence or clip. The planner adds it rarely. Words about the pause itself ("silence", "pausa") are dropped |
| Credit | The photo or clip credit sits small at the top right |

### Reduced motion (`reduced_motion`)
**What it does:** the apps send it when your device asks for less motion. It forces the Calm style and draws style overlays and redesigned flows at rest, with fades only.
**Status:** LIVE (its visible effect depends on the features below being on).

---

## 6.6 Motion (`motion_style`)

**What it does:** switches picture scenes to a fast, beat-driven style.
**How you set it:** "Motion: Calm / Dynamic" row in Create, shown only when the server offers it; API field `motion_style`.
**Values:**

| Value | What you get |
|---|---|
| `calm` | Everything in section 6.5 |
| `dynamic` | For photos, collages and stock clips: the picture whole over a blurred copy, a camera that never rests, a punch-in on every cut, a pulse on the beat, cuts snapped to the music, a short white flash on cuts, vignette and film grain, sticker-style labels, pop subtitles. Transitions into picture scenes: hard cut (40%), whip (25%), zoom-through (25%), glitch (10%, at most one per 10 seconds). Text scenes, charts, boards, maps and your own clips stay as in Calm |

**If you say nothing:** `calm`.
**Limits and interactions:** asking for `dynamic` where it is not offered is refused: "The dynamic motion style is not available yet". `reduced_motion` forces Calm. No extra credits.
**Status:** OFF by default on every stage, EXPERIMENTAL (prod: unconfirmed; the stored setting `motion_dynamic_enabled` decides).

---

## 6.7 Style (`visual_style`) and the automatic picture layers

### Style (`visual_style`)
**What it does:** adds designed overlays to a normal (real look) video so it reads less like text on a wallpaper.
**How you set it:** "Style" row in Create, shown only when the server offers it; API field `visual_style`.
**Values:**

| Value | Title scenes | Label on photos and clips | Chapter header | Small label above numbers, quotes, definitions | Glass panel under short lists |
|---|---|---|---|---|---|
| `editorial` | Left-aligned block | One quiet line, 6 words, at most one per 25 s | Half-width plate, 2.6 s | Yes | Yes |
| `documentary` | Left-aligned block | A strap with an accent bar, 8 words, one per 12 s | Full-width, 3 s | Yes | Yes |
| `social` | Centred capitals with a highlight chip | A sticker, 4 words, one per 8 s | Sticker, 2 s | No | No |
| `auto` | VideoMK decides: `social` for a 9:16 short (under a minute, or made for Shorts, TikTok, Reels); `editorial` for LinkedIn and X and for news, finance, health, biography, comparison, deck, recap and product topics; `documentary` otherwise | | | | |

**If you say nothing:** `auto`.
**Limits and interactions:** only for the real look; never on whiteboard, cartoon, night or neon videos. The photo label is the short description the planner wrote for the picture. Where the feature is off, the field is accepted and does nothing; no error is returned. No extra credits. A named style is never changed by the server.
**Status:** QA ONLY (prod: unconfirmed).

### Layers VideoMK adds by itself
| Layer | What the viewer sees | Status |
|---|---|---|
| Real backgrounds under text scenes | Titles, quotes, numbers, definitions, lists, tables, timelines, steps and charts sit on a blurred, darkened, slowly drifting copy of the video's own nearest photo (else a frame of its own clip, else a 3D loop, else a moving dark background). The scene switches to light-on-dark text | QA ONLY (prod: unconfirmed) |
| No placeholder cards | "Image unavailable" cards are never drawn; a scene that lost its picture is repaired first | QA ONLY (prod: unconfirmed) |
| Redesigned flows (flow v2) | A `diagram` that is a chain, a star or a loop is drawn as a winding journey, a ribbon timeline, a staircase, a hub or loop, story cards, or frosted chips over a background. VideoMK picks from the content, the shape and the style. The planner's look and colour are ignored | QA ONLY (prod: unconfirmed) |
| Text contrast | The big word, the credit, pop words and the thumbnail title get a local dark veil or blur where the picture is light or busy; the big word moves to the calmest third | QA ONLY (prod: unconfirmed) |
| Pacing repair and denser pictures | A stretch of more than 10 seconds with no picture is filled from the nearest picture. Visual topics of a minute or more are planned at one scene per about 7 seconds instead of 10 | QA ONLY (prod: unconfirmed) |
| Moving backgrounds behind text scenes | A slow gas, smoke, aurora or 3D loop in the theme's colours (chapter on looks) | LIVE |

**Stated plainly:** by code default, a production video today has none of the first five layers and no Style overlays. Text scenes sit on the theme's plain gradient, diagrams and maps use the older designs, a missing picture becomes a title card, and scene labels are English. The same request on QA looks clearly richer.

---

## 6.8 Titles, closing card, thumbnail

| Item | What happens | Your control | Status |
|---|---|---|---|
| Video title | The planner writes it (60 characters). Fallback: the first five words of the narration | Your request; the editor | LIVE |
| Chapter titles | Kept as chapter markers. Drawn on screen only as a chapter opener (own-photo stories) or a Style chapter header | Indirect | LIVE / QA ONLY |
| Lower thirds | Only as Style overlays | Style row | QA ONLY (prod: unconfirmed) |
| Closing card | "Made with VideoMK" and "videomk.com" in the video's colours, shape and language, added after the content. It depends on the watermark setting (chapter on watermark) | Watermark setting | LIVE |
| Thumbnail in the apps and web player | A frame of the finished video, about a fifth of the way in (between 2.5 and 4 seconds when the video is long enough). A blank frame is skipped. No title is added | None. You cannot upload or pick one | AUTO, LIVE |
| Link-preview card (1200 x 630) | Built from the same frame. Landscape: the frame with the title and the VideoMK mark. Vertical or square: a title panel on the left, the whole frame on the right | The title only | AUTO, LIVE |
| Designed cover as the first frames of the video | Would hold a designed cover on frame 0 and dissolve into the opening | None | OFF |
| Scene previews in the editor | One small and one large frame per scene, cut from the finished video | None | AUTO, LIVE |

---

## 6.9 Pauses and pacing

### Pause beat
**What it does:** holds a picture for a few seconds with music only. No voice, no subtitles.
**How you set it:** automatic at Create time; the planner must name a reason (a number that needs a moment, a beautiful picture, a change of section, the line before the key line). In the editor you can add a pause or change its length.
**Limits and interactions:** only on a photo, sequence, clip, title, quote or big number. 2.5 to 8 seconds (4 by default). Never the first or last beat, never two in a row, at most one beat in four (one in three in own-photo videos). None under a minute, none in conversations. Most explainers get none. A pause inside a beat's narration is not possible.
**Status:** AUTO, LIVE.

### Pacing facts
| Fact | Value |
|---|---|
| Scene length | The length of its narration plus 0.40 s before and 0.55 s after. Never under 2.8 s |
| When the script runs long | Those silences shrink (to 0.22 and 0.25 s) before anything else |
| When the script runs short | The video is never shorter than you asked. Each spoken scene is held up to 1.6 s longer, then pauses are lengthened, then the last scene up to 2.5 s |
| Scenes per video | About one per 10 seconds from a minute up; one per 14 seconds in own-photo videos; 2 at 15 s, 3 at 30 s, 4 at 45 s |
| Words per beat | 6 to 70 |
| Own-photo videos (real look) | Open with 2.5 s and end with 3.5 s of music and pictures only (1 s and 1.5 s under a minute) |

---

## 6.10 What you can influence, and how

### By words in your request (the planner reads them; not guaranteed unless marked "code")
* **More pictures, fewer cards:** "many photos", "only photos", "use footage", "video clips", "no text cards".
* **Content that calls for a type:** a comparison of two things, a top N, the steps of a procedure, a route or named places, a code snippet, a formula, a definition, shares of a whole, dated events, a quote, a statistic. The planner uses the type only when the narration names what it shows.
* **Your own facts:** numbers, quotes, dates and code you write in the request may be shown on screen.
* **Background (code; English and Spanish):** "with a purple 3D background" / "con un fondo 3D morado" (also blue, violet); "warm 3D background" / "fondo 3D cálido" (orange, fire, red); "green" / "verde" (teal, aurora); "light" / "claro" (white, bright); "animated background" / "fondo animado"; "still background" / "fondo fijo" / "sin fondo animado". The colour word must sit right next to "background" or "fondo".
* **Look (code; English and Spanish):** "whiteboard", "pizarra", "cartoon", "dibujos animados", "explained by a fox", "real footage", "sin dibujos" (chapter on looks).
* **Language of the request:** sets the video language, and so the number format and, where on, the scene labels.

Words cannot choose: the subtitle style, a font, a transition, the look or colour of a list or diagram, a thumbnail, or a specific scene type with certainty.

### By a typed setting
| Setting | Field | Effect on the picture |
|---|---|---|
| Colors | `theme` | Section 6.3 |
| Subtitles | `captions` | Section 6.4 |
| Style | `visual_style` | Section 6.7 |
| Motion | `motion_style`, `reduced_motion` | Sections 6.5, 6.6 |
| Format | `aspect`, `resolution`, `platform` | The layout of every scene; the platform decides Auto style |
| Length | `target_minutes` | Under a minute: the short menu |
| Look, ingredients, cast, sketch style | `look`, `ingredients`, `cast`, `extras`, `sketch_style` | Which family of scenes is used at all |
| Photo density | `max_images_per_minute` (0 to 10) | The stock photo budget; 0 removes stock photo scenes |
| Your media | `media`, `library_media` | Unlocks the own-photo scenes and own clips |
| Translation line | `translation` | Section 6.4 |
| Editor, after creation | `set_scene`, `pick_image`, `set_hold`, `insert`, `delete`, `move`, `set_meta`, `set_chapter` | Change a scene's type and content, swap a photo, add or change a pause, change title, colours, subtitles |

### Not at all (VideoMK decides)
The scene type of each beat; list and diagram look and colour; icons; the card look of icon cards; the flow variant; map mode, camera and labels; locator globes; when each item appears; headline motion; the crossfade; the direction of photo moves; crop versus whole photo; text sizes and wrapping; subtitle pages and position; backgrounds under text scenes; the wording of photo labels; the thumbnail; the closing card; every fallback and repair.

---

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Scene type per beat (43 types) | Not settable; words steer; editor after | Planner decides | AUTO, LIVE |
| Scene menu by look, length, media | Look, length, media | Normal menu | AUTO, LIVE |
| Per-video budgets (kinetic 3, code 4, equation 3, labelled photo 3, map 3) | Not settable | As listed | AUTO, LIVE |
| Opening never a title card | Not settable | On for new real-look videos | AUTO, LIVE |
| Stock photo budget | `max_images_per_minute` | 10 per minute | LIVE |
| Board inserts in a normal video | Not settable | On | AUTO, LIVE |
| List look and colour (`style`, `accent`) | Not settable | Planner decides; `rail`, theme colour | AUTO, LIVE |
| Diagram look (`cards pills ladder stack`) | Not settable | `cards` | AUTO, LIVE |
| Chart kind (`bar`, `line`) | Not settable | `bar` | AUTO, LIVE |
| Map mode (`focus regions points route arcs`) | Not settable | Planner decides | AUTO, LIVE |
| Maps v2 and locator globe | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Photo frame and collage layout | Not settable | `polaroid`; collage by photo count | AUTO, LIVE |
| Icon card look (`illustration photo type`) | Not settable | `illustration` | AUTO, LIVE |
| Own clip placement and effects (`fit`, `start`, `freeze`, `reverse`, `loop`) | Planner; editor | `fill`, no effect | AUTO, LIVE |
| Colors (`theme`) | Create options, API, editor | Planner picks; else `midnight` | LIVE |
| Dark card colours for night / neon sketch videos | Via sketch style | Paper | AUTO, LIVE |
| Fonts | Not settable | Inter | AUTO, LIVE |
| Subtitles (`captions`) | Create switch, API, editor | On | LIVE |
| Subtitle style, size, position | Not settable | One style per shape | AUTO, LIVE |
| Translation line (`translation`) | API / conversation options | `auto` | LIVE |
| One-line 9:16 subtitles | Not settable | Off | QA ONLY (prod: unconfirmed) |
| Scene words in the video's language | Not settable | English | QA ONLY (prod: unconfirmed) |
| Number format by language | Language of the video | Follows language | AUTO, LIVE |
| Transition between scenes | Not settable | 0.4 s crossfade | AUTO, LIVE |
| Photo moves, headline motion, item reveals, count-ups | Not settable | As in 6.5 | AUTO, LIVE |
| Big word on a picture | Not settable | Rare | AUTO, LIVE |
| Reduced motion (`reduced_motion`) | Device setting via app, API | Off | LIVE |
| Motion (`motion_style`) | Create row when offered, API | `calm` | OFF, EXPERIMENTAL (prod: unconfirmed) |
| Style (`visual_style`) | Create row when offered, API | `auto` | QA ONLY (prod: unconfirmed) |
| Real backgrounds under text scenes | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| No placeholder cards (media invariant) | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Redesigned flows (flow v2) | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Text contrast guarantee | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Pacing repair, 7-second scenes | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Moving backgrounds | Prompt words; automatic | VideoMK decides | LIVE |
| Video title | Request; editor | Planner writes | LIVE |
| Closing card | Watermark setting | Per plan | LIVE |
| Thumbnail | Not settable | Frame about 20% in | AUTO, LIVE |
| Link-preview card | Not settable | Frame plus title and mark | AUTO, LIVE |
| Designed cover as first frames | Not settable | Off | OFF |
| Pause beats | Editor after creation | Rare; none under a minute | AUTO, LIVE |
| Silences around speech, length stretch | Not settable | 0.40 s / 0.55 s | AUTO, LIVE |

## Combinations

Precedence, strongest first:
1. **Safety and validity.** Content that fails its checks becomes a title card, whatever was planned.
2. **The look.** Whiteboard: only boards, always `paper`, no moving background, no Style overlays. Cartoon: only presenter scenes and cartoon landscapes, no Style overlays. Night or neon sketch style: its own dark colours, no moving background, no real backgrounds, no flow v2.
3. **Your typed settings.** Colors beat the planner's theme. A named Style is never changed. `reduced_motion` beats `motion_style: dynamic`.
4. **Words in the request.** A background colour wish sets the theme only when you chose no Colors. Picture wishes ("only photos") beat the menu's defaults.
5. **The planner's choices.** Scene type, list and diagram look, big word.
6. **Automatic repairs.** Budgets, opening rule, missing-media fallbacks.

Other interactions:
* Under a minute, most specialised scenes are unavailable regardless of what you ask.
* Photo density 0 removes stock photo scenes but keeps your own photos.
* Current-events topics get no stock footage; a planned clip becomes a photo.
* Subtitles off changes scene layout (more room) and does not remove the translation line.
* Style `auto` becomes `social` only for 9:16 short-form.
* Flow v2 ignores the planner's diagram look and colour.
* Dynamic motion never touches your own clips, text scenes, charts, boards or maps.
* With Auto look, choosing Colors excludes whiteboard; asking for a moving or 3D background allows only the real look.

## Known gaps in this area

* **Production looks plainer than QA.** Nine picture features (Style overlays, real backgrounds, no-placeholder repair, flow v2, maps v2, text contrast, localized scene labels, denser sourcing, sketchboard layout v3) are off in production by code default. Whether a stored setting has turned any on cannot be confirmed from the repository. Decide and record the go-live state of each.
* **A planned chart, map or equation can silently become a text card.** A creator expects the visual; when its content fails a check or exceeds a budget, they get a title card with the first words of the narration and no notice.
* **Scene labels are English in non-English videos in production.** "ORIGIN", "EXAMPLE", "Total", "Source:" and "Image unavailable" appear in English in a Spanish video unless the label switch is on.
* **Style is accepted and ignored where it is off; Motion is refused.** An API caller sending `visual_style` to production gets no effect and no error, while `motion_style: dynamic` returns an error. The two behave inconsistently.
* **One transition, one photo move.** Normal videos only crossfade, and single photos only push in. Other photo moves exist in the renderer but nothing can select them.
* **No control over the thumbnail.** It is a frame about a fifth of the way in. A creator cannot pick or upload one, and the frame carries no title.
* **Some instructions given to the planner are out of date.** The planner is still told that the big sentence and the chapter opener appear "word by word", and is given tighter limits than code accepts (diagram labels 26 against 60 characters, timeline labels 55 against 80). It may write shorter text than the scene can show.
* **Icon card looks cannot be chosen, and the photo-card default cannot trigger.** The automatic rule checks an ingredient name that does not match the real ingredient ids, so cards are always drawings or type.
* **Subtitles off does not mean no text at the bottom.** In a multilingual conversation the translation line still shows.
* **Style labels above numbers and quotes exist only in English and Spanish** unless the label switch is also on; a French video with Style on would show English labels.
* **Dynamic pop subtitles are Latin-only,** so one video can mix two subtitle styles.
* **Several internal documents describe an older engine** (framed fallback for 28 elements, word-by-word text, 3 maps always, a designed cover as the thumbnail). They should not be used as reference.

## Try it

None of these were run. Each states what the code supports.

1. **Prompt:** "The history of the Eiffel Tower, with the key dates and how tall it is compared with other towers." **Settings:** 2 minutes, 16:9, Colors Auto. **Expect:** photos and photo sequences of the tower, a `timeline` of dated events, possibly a `scale_compare` or `chart` for heights if the notes give numbers, crossfades between scenes.
2. **Prompt:** "From Lisbon to Porto to Santiago de Compostela: a five-day route, what to see in each stop." **Settings:** 90 seconds, 9:16. **Expect:** a `map` in route mode with the line growing from stop to stop as each is named, then photos or clips per stop; at most 3 maps.
3. **Prompt:** "Python list comprehensions explained with this example: squares = [n*n for n in range(10)]". **Settings:** 1 minute, 16:9, Colors Midnight. **Expect:** a `code` scene that types the snippet and lights lines step by step (dark window), plus lists or steps; midnight colours throughout.
4. **Prompt:** "Three reasons to drink more water. Only photos and video, no text cards." **Settings:** 30 seconds, 9:16, Subtitles on. **Expect:** the short-form menu: clips, photos or photo sequences on nearly every beat, two-line karaoke subtitles above the platform zone, no pauses, no diagrams or charts.
5. **Prompt:** "iPhone versus Pixel for photography: compare them point by point, with a light background." **Settings:** 2 minutes, 1:1, Colors not chosen. **Expect:** a `versus` scene with the two sides stacked for the square frame, the `paper` theme because of "light background", and a light moving background behind text scenes where backgrounds are on.

Evidence: notes/C_scenes_and_elements.md
