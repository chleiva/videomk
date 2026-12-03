> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch03_prompt.md) · [next](ch05_media.md)

# Chapter 4. Looks, characters and backgrounds

Every VideoMK video has ONE look for its whole length. The look is decided before the script is written and is then enforced: after the script exists, VideoMK checks every scene and converts any scene that does not fit the look (same narration, different picture). A look never makes a video fail and is never a reason to refuse a request.

The looks are **Auto**, **Real**, **Whiteboard** (also called Sketch or Sketchboard in the apps), **Cartoon**, and **Mix** (real pictures plus sketch boards).

How to read the status labels in this chapter: "LIVE" means the code on the main branch of 3 Dec 2026 has it and the production stage has its switch on. All the look switches (whiteboard, cartoon characters, cartoon scenes, animated backgrounds, 3D loops, per-character languages, nine languages) are on for both QA and production in the stage file. Whether production is actually running that exact code could not be checked from the repository. Several finer behaviours hang on runtime settings ("knobs") stored outside the repository; where a knob decides, the chapter gives the code default and says "prod: unconfirmed".

Three rules to remember before the detail:

1. **Cartoon is only ever chosen in the form.** No words in the prompt ("as a cartoon", "explained by a fox", "dibujos animados") and no automatic decision makes a cartoon video.
2. **Auto only chooses between Real and Whiteboard.**
3. **A deck (PowerPoint/PDF) always wins**: the video is made from the slides. Your own photos and videos do NOT override a look you chose.

---

## 4.1 The look choice

### Look (`look`)
**What it does:** sets the visual identity of the whole video.
**How you set it:** the Look control on web, iPhone and Android (picture tiles); API field `look`; for Real and Whiteboard also words in the prompt (4.9). Auto if you do nothing.
**Values:**

| Value | Tile (EN / ES) | Tile note | What you get |
|---|---|---|---|
| `auto` | Auto / Auto | "Picked for your topic" | VideoMK decides between Real and Whiteboard (4.2) |
| `real` | Real / Real | "Photos and footage" | Stock photos and stock video with drawn titles, lists, charts, maps (4.3) |
| `whiteboard` | Whiteboard / Pizarra (phones and the newer web sheet say "Sketch") | "Drawn by hand" | The whole video drawn and written by a marker (4.4) |
| `cartoon` | Cartoon / Animado | "Characters explain it" | Cartoon characters present in a cartoon world (4.6). The API also accepts `presenters` and `characters` as other names for `cartoon` |
| Mix | Mix / Mezcla (a tile on phones and the newer web sheet; on the older web picker you tick ingredients) | | Real scenes and sketch boards in one video (4.5). Sent as `look: "real"` with `ingredients` |

**If you say nothing:** `auto`.
**Limits and interactions:**
* Shortest video for every look: 15 seconds. A cartoon conversation needs 20 s, a Mix 60 s, three spoken languages 30 s.
* No look needs a paid plan. A tile is locked only if your plan's longest video is shorter than the look's minimum.
* Sending `cast` or `extras` without a look means Cartoon. Sending `ingredients` without a look means Whiteboard if the only ingredient is `sketch`, otherwise Real.
* Wrong values are refused with HTTP 400 and nothing is charged: an unknown look; `cast` with a look other than cartoon; `ingredients` with cartoon; `sketch_style` without a sketch.
* With a deck attached, the Whiteboard and Cartoon tiles are not offered; if sent anyway the video is made from the slides and you are told "Made from your slides: the {look} look is not used with a presentation."
* Credits: a runtime price setting (`price_floor`, default off; prod: unconfirmed) can price looks differently (whiteboard 3, cartoon 2, real 2 credits per minute) and, when on, also stops Auto from picking Whiteboard unless the request was priced as Whiteboard. See the pricing chapter.
**What you are told:** before the video starts, the answer says which look was chosen and which will be applied, plus one sentence if something had to be adapted. The finished video's details show the look, who chose it (you, your words, or Auto) and one sentence of why.
**Status:** LIVE.

### Older fields that still work (`style`, `presenter`)
Kept for older apps. `style` accepts `auto`, `real`, `whiteboard`, `cartoon`; `presenter` accepts `auto`, `none` or one character id. `look` wins if both are sent.
* `style: "real"` and `style: "whiteboard"` are the same as the look.
* `style: "cartoon"` is the full Cartoon look (a character in every scene). It is NOT "a video with some cartoon scenes", whatever older texts say.
* `presenter: "<character id>"` is the Cartoon look with that one character.
* `presenter: "none"` together with `style: "cartoon"` cancels the cartoon without telling you (you get an Auto video). Together with `look: "cartoon"` it only stops VideoMK reading character names from your prompt.
**Status:** LIVE (API; older apps).

---

## 4.2 Auto

**What it does:** VideoMK commits to one look for the whole video, with a one-sentence reason.
**How it decides, in order:**
1. A deck: the slides video. "Made from your slides."
2. Your own photos or videos attached and no look chosen: the real photo/clip story. "Made from your own photos."
3. You asked for Real or Whiteboard in words: that look ("You asked for this look in your request.").
4. Otherwise Real is always possible. Whiteboard is also possible only when ALL of these hold:
   * the kind of video (VideoMK classifies each request) is an explainer/education, science, how-to tutorial, finance/business, health/wellbeing or kids/family video, and is not news, product marketing, history story, true crime, biography, recap or travel;
   * the request is not about current events;
   * you did not choose a Colors theme (any of the three, even Paper);
   * you did not ask for a moving or 3D background in words;
   * the look is not being held back by the price setting above.
5. If both are possible, one small AI call picks. It is told: Real is the default, right for real things and for adult or professional audiences; Whiteboard is right for HOW something works or WHY (a process, a mechanism, steps, causes, numbers); when both fit, prefer the one that shows the subject most truthfully. It reads your request, the kind of video, audience and tone (from the clarifying questions), platform and length. If the call fails twice: Real.
**What you see explaining the choice:** in the video's details, for example "Real pictures tell this topic best." / "A process like this is clearest drawn step by step." (Spanish: "Las imágenes reales cuentan mejor este tema." / "Un proceso así se entiende mejor dibujado paso a paso.").
**Also automatic:** a Real video of one minute or more may get a few hand-drawn board scenes (4.5, "Board scenes in normal videos").
**Never:** Auto never produces a cartoon, whatever the topic or audience.
**Status:** LIVE / AUTO.

### Your first video is a 30-second sketch
**What it does:** if this is your first video, with no media, no deck, no look chosen and a length of 45 s or less, VideoMK makes it 30 seconds long in the Whiteboard look, unless your words ask for another look. The one-tap "second video" repeats the same idea in the other look (Real).
**Limits:** choosing any look, attaching anything, or asking for more than 45 s makes it a normal video. On phones the first video is vertical (9:16), which is the weakest shape for boards (4.4).
**Status:** LIVE on QA and production (AUTO).

---

## 4.3 Real

**What the viewer sees:** stock photographs and stock video clips, with VideoMK's own titles, lists, charts, maps and diagrams, under one colour theme and one background. No cartoon scene and no character, anywhere.
**How you set it:** tile Real; `look: "real"`; `style: "real"`; or words (4.9). Real words beat whiteboard and cartoon words.
**What is enforced:** any cartoon or character scene is replaced by an ordinary scene showing the same thing.
**Second step:** ingredients (4.5): stock videos, stock photos, your own media; adding Sketchboard makes it a Mix.
**Board scenes:** a Real video of a minute or more can still contain hand-drawn boards (4.5). This happens even if you unticked Sketchboard and even if you wrote "no animations".
**Honours:** Colors and Background (4.10).
**Status:** LIVE.

---

## 4.4 Whiteboard (Sketch)

**What the viewer sees:** every narrated moment is a board. A drawn marker (never a human hand) draws simple pictures and writes short words, numbers and arrows while the narrator speaks. Each thing is finished just as the narrator says its word. A board is one composed picture: about 8 to 12 drawings and phrases, shared by two (sometimes three) consecutive narration steps, on screen roughly 15 to 20 seconds. The camera shows each board whole and still, pans to the next board (0.8 s), and at the end pulls back to show all boards side by side like one big whiteboard (up to 9 boards). No stock photos, no clips, no ordinary chart scenes: numbers become hand-drawn bar or line charts.
**How you set it:** tile Whiteboard/Sketch (web, iPhone, Android); `look: "whiteboard"`; `style: "whiteboard"`; `ingredients: ["sketch"]`; words (4.9); or Auto / the first-video rule.
**What is enforced:** every scene is a board and at least 80 % of the running time is drawn. One exception: a real picture may stay where it is clearly the better way to show a moment, at most one per 30 seconds, never the opening or closing scene, never two in a row.
**Details you cannot set (VideoMK decides):**

| Thing | What happens | Status |
|---|---|---|
| What is drawn | Only drawings from a library of 354 simple objects (transport, places, home and food, animals, health, science, people, money, business, symbols, technology, nature, faces...). You cannot pick a drawing; you can only name things in your prompt. If no drawing fits, the WORD is written in a box instead | AUTO |
| Drawings made on demand | For Max-plan and test accounts, up to 6 missing drawings per video can be generated and added to the library. Never with your own photos or a deck; never people, brands, flags, maps, text | QA ONLY (prod: off per the deployment notes; unconfirmed) / PLAN: Max |
| Ink colours | Black writing; blue, red, orange, green (also purple, grey) for emphasis, arrows and marks. No setting; "use green ink" in a prompt has no dedicated effect | AUTO |
| Handwriting | One neat handwriting font. A second "casual" handwriting, a highlighter and a green chalkboard exist in code but nothing can reach them | OFF |
| Pen pacing | The pen starts before each word (about 2 s for a drawing, 1 s for writing). If the pen would rest for more than about 1.6 s, an underline, circle, tick or box is added so the board never looks dead | AUTO |
| Layout by shape | 16:9: flow left to right, title on top. 9:16 and 4:5: flow top to bottom, 1 to 3 words per line. 1:1: no special guidance. Tall boards are the weakest | AUTO |
| Quality repairs | Overlapping things are moved, shrunk or removed; thin boards get larger text or extra key words; failing boards are redrawn up to twice. A board that still fails is shipped anyway | AUTO |
| Bigger board layout | A newer layout that gives the board more of the frame | QA ONLY |
| Theme, background, music | The theme is forced to Paper (light captions and end card). Colors and Background choices are accepted and silently ignored. Captions, music and voice follow your normal settings. There is no pen sound | AUTO |

**Best shapes:** 16:9 and 1:1 are recommended; all four shapes work.
**Chosen vs Auto:** when YOU choose Whiteboard it is made for any topic (a city, a biography). The topic limits in 4.2 apply only to Auto.
**Status:** LIVE.

### Sketch style (`sketch_style`)
**What it does:** changes the paper and ink of every board.
**How you set it:** a "Sketch style" row under the Whiteboard tile and whenever Sketchboard is an ingredient, on web, iPhone and Android; API field `sketch_style`. There are no prompt words for it: writing "neon", "blackboard" or "lightboard" does nothing.
**Values:**

| Value | Label EN / ES | What you get |
|---|---|---|
| `paper` | Paper / Papel | Marker on off-white paper, dark inks, pastel fills |
| `night` | Night / Noche | Light inks on a dark slate board |
| `neon` | Neon / Neón | Glowing outline drawings on pure black; the pen is a bright dot; nothing blinks |

**If you say nothing:** `paper` (VideoMK's default).
**Limits and interactions:** only with Whiteboard or the Sketchboard ingredient (otherwise a 400). With Night or Neon, every other card and the captions of the same video go dark too, and no moving background is drawn. It does not apply to the small board beside cartoon characters (that one is always paper).
**Status:** LIVE.

---

## 4.5 Ingredients, Mix, and board scenes in normal videos

### Ingredients (`ingredients`)
**What it does:** says what a Real or Whiteboard video is made from.
**How you set it:** the second step under the Real and Whiteboard tiles ("What goes in your video" / "Qué lleva tu video") on web, iPhone and Android; API field `ingredients` (a list).
**Values:**

| Value | Label EN / ES | Meaning |
|---|---|---|
| `stock_video` | Stock videos / Videos de archivo | Real footage from the library |
| `stock_photo` | Stock photos / Fotos de archivo | Real photographs from the library |
| `own_media` | Your photos and videos / Tus fotos y videos | On and locked whenever you attach media; ignored when nothing is attached |
| `sketch` | Sketchboard / Pizarra de bocetos | Hand-drawn boards |

**If you say nothing:** Real = stock videos + stock photos + your media; Whiteboard = sketch only.
**Limits and interactions:** at least one ingredient. Sketch alone is the Whiteboard look. No sketch is the Real look limited to the kinds you ticked (an unticked kind is not used). Sketch plus anything real is a Mix. Not available with Cartoon (400).
**Status:** LIVE.

### Mix
**What the viewer sees:** real footage or photos for things you can see, hand-drawn boards for how things work, in one timeline. The video keeps its own colours, captions, music and end card.
**How you set it:** tick Sketchboard plus at least one real ingredient, or tap the Mix tile (phones, newer web sheet).
**How VideoMK decides which scenes are boards:** the script writer may choose boards; then code converts the most "explainable" scenes (diagrams, steps, flows, lists, definitions, sentences with "how", "why", "because", "process", "cómo", "por qué"...) until about 40 % of scenes are boards. Never more than 55 %, never more than 2 boards in a row, at least one real scene between groups. Pictures, clips, maps, charts, quotes and any scene carrying your own media are never turned into boards. An explainer topic may open with a sketch; anything else opens with a real picture.
**Limits and interactions:**
* Needs 60 seconds. Shorter: real ingredients only, with the note "A mix of sketches and real pictures needs 60 s or more, so this video uses the real pictures only."
* Never with a deck.
* A short video or section with fewer than 6 narration steps gets no boards at all, and a board that cannot be drawn cleanly becomes a normal list or card. In both cases the video is still reported as a Mix and nothing tells you.
* The one-time experimental refund (4.6) does not cover Mix.
**Status:** LIVE, EXPERIMENTAL ("Mix is experimental: real pictures for what you can see, sketches for how it works."). iPhone and Android show the tag; the newer web sheet shows only the note.

### Board scenes in normal videos
**What it does:** in a Real or Auto-chosen-Real video of one minute or more, the script writer may use a hand-drawn board for a moment that is best explained by drawing.
**How you set it:** you cannot. No field, no tile, no words.
**Limits:** at most a quarter of the scenes, 2 board steps per minute, 12 per video; a board lasts 1 to 3 steps; at least 2 other scenes between boards; never the first scene. Not when you attached your own media, not with a deck.
**Status:** AUTO. On by default (`board_scenes_in_any_video`; prod: unconfirmed, a runtime setting decides).

---

## 4.6 Cartoon

**What the viewer sees:** one to three flat cartoon characters stand in a cartoon place and explain the topic. Beside them is the content: a card with a heading and up to four short points that appear as they are spoken, a small bar chart, a picture, your own photo or video on a screen, or a hand-drawn board. The character speaks the narration in its own voice, with mouth movement, blinks, breathing and gestures driven by the words.
**How you set it:** ONLY in the form: tile Cartoon (web, iPhone, Android), `look: "cartoon"`, a `cast` list, `extras: ["board"]`, or the older `style: "cartoon"` / `presenter: "<id>"`.
**What is enforced:** every scene shows the character(s). At most 20 % of the time may be full-screen cartoon scenery without a character, never first or last, never two in a row. A character is on screen at least 80 % of the time. Anything else the script produced (photo, list, chart) becomes "character beside that content".
**If you only write it in the prompt:** you get a normal video. If your words name a cartoon ("as a cartoon", "dibujos animados"), the answer says "Made as a narrated explainer with animated backgrounds. For a cartoon video, choose the Cartoon style." If your words only mention characters ("explained by a fox"), there is no note at all.
**Topic:** a cartoon you select is made for any topic, news included.
**Best shapes:** 16:9, 1:1, 4:5. Vertical works but has very few places to stand (see "Places").
**Honours:** Colors only (it tints the drawn ground and the panels). A Background choice is not shown.
**Status:** LIVE, EXPERIMENTAL. The tile and the finished video carry an "Experimental" tag and the line "Cartoon is experimental. Results can vary." Normal credits are charged. A one-time credits-back for an unhappy experimental result exists but is off by default (`experimental_refund_on`; prod: unconfirmed).

### Characters (`cast`)
**What it does:** chooses who presents. One character presents; two or three hold a conversation.
**How you set it:** tap faces under the Cartoon tile (web, iPhone, Android), up to 3; API `cast`: `"auto"` or a list of 1 to 3 different ids (a single bare string is refused; send `["fox"]`).
**If you say nothing:** `auto`: VideoMK casts by topic (below). With cast on auto, characters your prompt puts in front of the camera still win: "a fox and a bear explain how bees make honey", "explained by an owl", "un zorro y un oso explican...". An animal that is only the topic ("how bears hibernate") is not cast.

**The cast:**

| id | Name | Role (EN / ES) | Kind | Suits (label in the picker) | Looks like | English voice | Voice in other languages |
|---|---|---|---|---|---|---|---|
| `ines` | Inés | Teacher / Profesora | person | Learning | senior woman, white-grey hair, round glasses, rose cardigan | Ruth (woman, US) | a woman's voice |
| `david` | David | Engineer / Ingeniero | person | Technology | young man, mustard hoodie, headphones | Matthew (man, US) | a man's voice |
| `priya` | Priya | Doctor / Doctora | person | Health | woman, white lab coat, stethoscope | Kiara (woman, Indian English) | a woman's voice |
| `mateo` | Mateo | Chef / Chef | person | Food | man with short beard, chef shirt, green apron | Stephen (man, US) | a man's voice |
| `fox` | Fox | Guide for children / Guía para niños | animal | For children | orange fox, teal scarf, navy waistcoat | Joanna (woman, US) | a woman's voice |
| `owl` | Otto | Owl professor / Búho profesor | animal | Science and history | brown owl, gold glasses, tweed waistcoat, bow tie | Brian (man, British) | a man's voice |
| `bear` | Bruno | Caring bear / Oso cariñoso | animal | Feelings and bedtime | honey-brown bear, teal jumper | Stephen (man, US) | a man's voice |
| `cat` | Mika | Curious cat / Gata curiosa | animal | How things work | grey tabby, orange hoodie | Olivia (woman, Australian) | a woman's voice |
| `parrot` | Paco | Travelling parrot / Loro viajero | animal | Travel and languages | scarlet macaw, yellow neckerchief | Nate (man, US) | a man's voice |
| `turtle` | Tula | Wise turtle / Tortuga sabia | animal | Nature | green turtle, small backpack | Amy (woman, British) | a woman's voice |

Voices: in English each character has a fixed, hand-picked voice (a second choice is used if two characters of one video share the first). In other languages the character gets a voice of its gender, different from the other characters, all from ONE regional accent matched to the viewer's region (for example Lupe and Carlos for Latin America, Lucia and Sergio for Spain). In a cartoon video the narrator's voice IS the character's voice.

**Automatic casting (cast `auto`):**
* Children's or fun video: an animal, by topic words: Bruno the bear (feelings, health, bedtime, teeth), Mika the cat (technology, machines, "how ... works"), Paco the parrot (languages, travel, countries, fun facts), Tula the turtle (nature, sea, forests, recycling, step by step), Otto the owl (school, science, history, numbers, space, dinosaurs); if no topic decides, Paco in a Spanish children's video and Fox everywhere else.
* Any other video: a person: Mateo for food and cooking, Priya for health and medicine, David for software and technology, otherwise Inés.
* Conversation partners: Fox with Otto, Otto with Fox, Bruno with Fox, Mika with Otto, Paco with Tula, Tula with Paco, Inés with David, David with Inés, Priya with Inés, Mateo with Priya. A third: Bruno (for Fox or Otto), Otto (for Bruno or Tula), Fox (for Mika or Paco), Priya (for Inés or David), David (for Priya), Inés (for Mateo). People and animals are not mixed unless you pick them so.
**Status:** LIVE (with the Cartoon look).

### Hidden extra cast (five human presenters)
`amara` (Executive host), `elena` (Senior analyst), `daniel` (Keynote speaker), `kenji` (Product lead), `samuel` (Mentor): flat-vector adults for serious presentations, with office backdrops. They are never listed in any picker and never cast automatically. On QA the API accepts them by id; on production the id is refused as unknown.
**Status:** QA ONLY, API only.

### One presenter
The character is in every scene and speaks the whole narration in the first person. It greets you and asks the video's question in the first scene, and sums up and says goodbye in the last. Ordinal words (first, second, third), contrasts (but, on the other hand) and pointing words (look, this, here) in the script become gestures.
**Status:** LIVE.

### Conversation (two or three characters)
**What the viewer sees and hears:** all the characters are on screen together for the whole video. The script is a dialogue between exactly those characters, with no narrator: one line per scene of about 8 to 18 words (about 6 seconds), each in its own voice, never the same speaker three lines in a row. Roles follow the order you picked: the first asks the questions a curious viewer would ask, the second explains, the third adds an everyday example or a gentle joke. They use each other's names. Content appears about every second line; a line that shows nothing new keeps the previous card on screen. Listeners keep their mouths closed, turn toward the speaker, nod, and fold their hands.
**How you get one:** pick 2 or 3 faces. With cast on auto, VideoMK makes a 2-character conversation by itself only for a children's or fun video of 30 s or more.
**Limits:** needs 20 seconds. Shorter: the first character presents alone and you are told "One character presents. A conversation needs 20 s or more."
**Word triggers ("two characters talking", "three animals", "a conversation"):** these are read only with the older `style: "cartoon"` field, not with the Cartoon tile. With the tile, pick the faces.
**Status:** LIVE.

### Board beside the characters (`extras: ["board"]`)
**What it does:** the content beside the characters is a hand-drawn board (4 to 7 things per scene, at most 8) drawn in time with the speaker's words. The characters do not draw it. Your own photo or video, when a scene has one, takes the board's place.
**How you set it:** switch "Characters explain at a board" / "Los personajes explican en una pizarra" under the Cartoon tile (web, iPhone, Android); API `extras: ["board"]`.
**Limits:** always paper style; one board per scene (no shared boards, no final pull-back).
**Status:** LIVE.

### Places (where the characters stand)
**What it does:** behind the characters is a cartoon place from a catalog of 157 flat illustrated scenes (nature, city, history, space, kids, sport, energy, medicine, tech, weather and more) with gentle motion: drifting clouds, swaying plants, bobbing boats, twinkling lights, rising smoke, waving flags.
**How you set it:** you cannot name a place. It is searched by the meaning of your request, with neighbouring places as a fallback (a sea topic also looks for beaches and coasts, a history topic for castles and old towns).
**Limits (important):**
* Only 59 of the 157 scenes have ground a character can stand on. By shape: about 55 places for one character in 16:9, about 52 in 1:1, **only 2 in 9:16 and 3 in 4:5**. Most vertical cartoon videos therefore use those few places or the drawn ground.
* If nothing fits, the characters stand on a ground drawn by code: a meadow with sky, sun or moon, hills and clouds, or (for sea, beach, lake and river topics) a beach with sea behind. Dark themes give dusk, the Paper theme gives day. A sea topic in 9:16 or 4:5 always gets the drawn beach.
* 1:1 shows the middle 56 % of a landscape scene; 4:5 shows the middle 70 % of a tall scene.
* One presenter changes place in longer videos (6 or more scenes, at most 3 places). A conversation stays in one place and changes once, at a chapter break, from 10 scenes on.
* Three scenes with rotating wind turbines and one lighthouse scene are withheld.
**Status:** AUTO.

### Framing, movement and gestures
VideoMK decides all of it; there is no setting.
* **Framing.** Two layout versions exist (`cartoon_layout`). The older one shows figures from the waist up in some wide layouts; the newer one always shows whole figures, larger, with the content given more room, and adds smoother movement between scenes, letter-based mouth shapes and more frequent gestures. QA uses the newer one; prod: unconfirmed (last recorded as the older one).
* **Entering.** A character steps in from its side at the start, then stays.
* **Idle life.** Breathing, irregular blinks, shifting weight, swaying tails.
* **Mouth.** Three mouth shapes driven by the timing of each spoken word.
* **Gestures** come from the words, at most one meaningful gesture per sentence:

| Gesture | Triggered by (examples; lists exist in EN and ES, thinner in DE, FR, PT, IT, NL) |
|---|---|
| Wave | a greeting in the first sentence (hello, hi, welcome / hola, bienvenidos) or a goodbye in the last (bye, thanks / adiós, gracias) |
| Count on fingers (1 to 3) | first, second, third / primero, segundo, tercero; a list "a, b and c"; the numbers two or three |
| Compare with two hands | but, however, instead, versus, on the other hand / pero, sino, aunque, sin embargo, en cambio |
| Shrug | any question |
| Present with an open hand | this, these, here, look, see, watch / aquí, mira, este, esta, fíjate |
| Thumb up | great, perfect, exactly, excellent / genial, perfecto, excelente, exacto |
| Open palms (emphasis) | very, really, important, never, always, must, remember / muy, importante, nunca, siempre, recuerda; or a sentence ending in "!" |
| Chop, and open-palm "offer" | no, not, never, nothing; I, we, our (newer layout only) |
| Small beat | stressed words with no other gesture |

Nobody points with a finger. Counting stops at three.
**Status:** AUTO (newer layout and motion: QA ONLY; prod: unconfirmed).

### Your own photos and videos in a cartoon video
The look is kept. Your photo or video is shown whole, in a rounded screen that takes the picture's own shape, as the biggest and brightest thing in the frame. The cartoon world dims and blurs behind it and the character becomes a smaller guide beside or under it. A video moment plays once and holds its last frame; several photos of one moment share the scene and cross-fade. Nothing is cropped onto faces.
**Status:** LIVE (AUTO layout).

---

## 4.7 Characters that speak different languages

### Language per character (`cast` entries with `language`)
**What it does:** in a cartoon conversation, each character speaks its OWN language, taking turns, each with a voice of that language. The video keeps one main language (title, description, end card, translation line).
**How you set it:** API only. No control exists on web, iPhone or Android today. Send, for example, `"cast": ["fox", {"id": "bear", "language": "de"}, {"id": "owl", "language": "it"}]`. Inside a cartoon you selected in the form, words also work: "a French fox and a German bear" (a language name within four words of a character word), or a general phrase such as "different languages", "each in their own language", "in three languages", "bilingual", "idiomas diferentes", "cada uno en su idioma" (similar phrases are read in French, German, Italian, Portuguese, Dutch, Polish and Finnish). If you name no languages, VideoMK picks them (in the order English, Spanish, French, German, Italian, Portuguese, Dutch, Polish, Finnish, skipping the main language) and tells you which.
**Values:** the nine languages and their voices:

| Language | Women's voices | Men's voices |
|---|---|---|
| English `en` | 13 | 8 |
| Spanish `es` | Lucia (Spain), Mia (Mexico), Lupe (US) | Sergio (Spain), Andrés (Mexico), Carlos, Pedro (US) |
| French `fr` | Isabelle, Gabrielle, Ambre, Céline, Léa | Liam, Florian, Rémi |
| German `de` | Hannah, Sabrina, Tina, Vicki | Daniel, Lennart |
| Italian `it` | Beatrice, Bianca | Lorenzo |
| Portuguese `pt` | Camila, Carolina | Leo |
| Dutch `nl` | Lisa, Laura | none |
| Polish `pl` | Ewa, Ola | none |
| Finnish `fi` | Suvi | none |

**If you say nothing:** everyone speaks the video's language.
**Limits and interactions:**
* Needs the Cartoon look selected in the form, 2 or 3 characters, and 20 s (two languages) or 30 s (three). Several languages in the prompt alone never create a cartoon.
* At most 3 languages. A "say hello in five languages" request is reduced to one language per character.
* Dutch, Polish and Finnish have only women's voices. VideoMK gives them to women characters first; a male character that gets one speaks with a woman's voice and you are told.
* Not with your own photos attached: the video is then made in one language.
* Never a refusal. Where it cannot be done the video is made in one language and a note says why:
  * "Characters that speak their own language are coming soon here, so everyone speaks the video's language."
  * "Characters speak their own language only in the cartoon look, so the video is made in one language."
  * "One character cannot take turns with itself, so the video is made in one language. Choose two or three characters."
  * "Three languages need 30 s or more, so two characters speak their own language and the third speaks the video's."
  * "Not available yet, so left out: {languages}." (for a language VideoMK does not have, for example Japanese)
* Refused with a 400: a language not in the list, the same character twice.
**Status:** LIVE on the server for QA and production; API only (no app control).

### Translation line (`translation`)
**What it does:** shows a smaller row with the line in the video's main language under lines spoken in another language.
**How you set it:** API only.
**Values:** `auto`: under every line that is not in the main language, even if captions are off. `on`: under every line that has a translation. `off`: never.
**If you say nothing:** `auto`.
**Status:** LIVE, API only.

---

## 4.8 Each look with your photos, video clips or a deck

| You attach | Auto | Real | Whiteboard | Cartoon |
|---|---|---|---|---|
| Photos | The real photo story | The photo story; "Your photos and videos" is on and locked | Look kept. Boards carry the narration; your photos appear as short silent stills (about 2.5 s each, or grids of four) between boards, only as many as fit the length. They are not drawn on the boards and not narrated | Look kept. Photos shown on the screen beside the characters (4.6) |
| Video clips | The real clip story | Same as photos | Unconfirmed: the whiteboard scene menu has no clip scene and the code raises an error when attached clips are missing from the finished script. This combination may fail; it was not run | Look kept. Clips play on the screen beside the characters |
| Photos or clips + Sketchboard ticked as an ingredient | | Becomes a Mix (60 s or more); scenes with your media are never turned into boards | | |
| A deck | Slides video | Slides video | Not applied: slides video, with a note | Not applied: slides video, with a note |

Also: with your own photos attached there is no moving background (4.10), no per-character languages, and no drawings made on demand.

---

## 4.9 Words in the prompt that choose a look

Only English and Spanish wording is recognised for looks.

| You want | Words that work | Notes |
|---|---|---|
| Real | "real footage", "real photos / pictures / images / videos", "stock footage", "photorealistic", "live action", "documentary footage", "no cartoons", "no animations", "no illustrations", "without cartoons"; "imágenes reales", "fotos reales", "metraje real", "vídeos reales", "sin dibujos", "sin caricaturas", "sin animaciones", "no quiero dibujos" | Wins over all other look words |
| Whiteboard | "whiteboard", "white board video", "whiteboard style / animation / explainer", "draw it on a board", "hand-drawn video / style / explainer", "marker drawings", "doodle video", "sketch video / style"; "estilo pizarra", "en pizarra", "tipo pizarrón", "pizarra blanca", "vídeo de pizarra", "dibujado a mano", "estilo boceto" | Works for any topic when asked this way |
| Cartoon or characters | none | Reported back to you, never applied. Select Cartoon in the form |
| No characters | "no presenter", "without characters", "sin personajes" | Has no practical effect today, since characters only appear when you select Cartoon |
| Sketch style (night, neon) | none | Form or API only |
| A background | see 4.10 | |

Traps:
* **"No whiteboard please" selects the Whiteboard look.** The word "whiteboard" is matched and the negative is not read. To avoid drawings, write "real footage" instead. "Sin pizarra" is simply ignored; "sin dibujos" correctly means Real.
* "Blackboard", "chalkboard", "lightboard" and "sketchboard" on its own do not select anything.
* A whiteboard request about news: the note you get before the video may say "the whiteboard look is not used for news and real events", but the video is made as a whiteboard anyway.

---

## 4.10 Colours and backgrounds

### Colors (`theme`)
**What it does:** sets the colour theme: background colours, text and card colours, caption bar, and which moving backgrounds are allowed.
**How you set it:** Options "Colors" on web, iPhone and Android (Auto + three); API `theme`.
**Values:** `midnight` (dark navy to indigo, white text), `paper` (cream, dark ink; the only light theme), `sunrise` (deep purple to magenta, warm white text).
**If you say nothing:** the script writer picks one of the three.
**Limits and interactions:** Whiteboard forces Paper and ignores your choice silently. Sketch styles Night and Neon replace it with a dark theme. Under Auto, choosing ANY Colors value removes Whiteboard from what Auto may pick. A background colour wish (below) sets the theme only if you did not choose one.
**Status:** LIVE.

### Background
**What it does:** one background for the whole video, visible behind scenes that leave the frame open (titles, text, lists, quotes, numbers, diagrams, charts). Full-screen photos, footage, cartoon scenes and character scenes cover it, so a footage-heavy video shows little of it.
**How you set it:** there is no API field. iPhone and Android have an Options "Background" row; it works by adding a phrase to your prompt. Web has no Background control: type the phrase. If you do nothing, VideoMK picks by the mood of the topic.

**The kinds of background:**

| Kind | What the viewer sees | Status |
|---|---|---|
| Still | A two-colour gradient of the theme with two soft glows that drift very slowly (it is not completely frozen) | LIVE |
| Animated (six styles) | `gas`: slow satin nebula (calm science, space, tech, ideas). `aurora`: curtains of light (nature, weather, oceans, travel). `smoke`: dark with thin wisps (serious, news, finance, tense). `bokeh`: soft floating discs (lists, how-to, lifestyle, kids). `mesh`: broad moving colour fields (design, product, business). `lava`: glowing blobs that merge and split (energy, sport, music). You cannot ask for a style by name. Speed follows the mood (calm slower, tense faster) | LIVE / AUTO |
| 3D loops (four) | `gas-brand-dark` "Purple 3D gas": blue-violet gas on navy black. `gas-ember-dark` "Warm 3D embers": orange embers and smoke on warm black, the liveliest. `gas-aurora-dark` "Green 3D aurora": teal-green veils on deep sea black. `gas-brand-light` "Light 3D gas": lavender gas on paper white, for dark text. Each is a 10-second seamless loop; softer in vertical video (a centre crop is enlarged) and in 4K (the 1080p file is enlarged) | LIVE |
| Blurred real picture under text scenes | In a Real video, text scenes sit on a blurred, darkened photo or clip frame from the same video instead of the abstract background | QA ONLY (AUTO) |

Which loop can go with which Colors: Midnight takes the purple or green loop, Sunrise only the warm one, Paper only the light one.

**The exact phrases** (these are what the phone chips add; you can type them):

| You want | English | Spanish | Side effect |
|---|---|---|---|
| Purple 3D gas | "with a purple 3D background" | "con un fondo 3D morado" | sets Midnight if you chose no Colors |
| Warm 3D embers | "with a warm 3D background" | "con un fondo 3D cálido" | sets Sunrise |
| Green 3D aurora | "with a green 3D background" | "con un fondo 3D verde" | sets Midnight |
| Light 3D gas | "with a light 3D background" | "con un fondo 3D claro" | sets Paper |
| Any moving background | "with an animated background" | "con un fondo animado" | VideoMK picks which |
| Still background | "no moving background" | "con fondo fijo" | |

Other wording that works: the text must contain "background", "backdrop" or "fondo". Still: "still / static / plain / fixed / simple background", "without a moving background", "fondo fijo / estático / liso / sin movimiento". Moving: "animated / moving / smoke / gas / nebula / flowing background", "fondo animado / en movimiento / de humo". 3D: "3D" near the word background. Colour words directly before "background" (or after "fondo"): purple, violet, blue, indigo (morado, violeta, azul, lila) = purple loop; warm, orange, fire, red, amber (cálido, naranja, fuego, rojo, ámbar) = warm loop; green, teal, turquoise, emerald (verde, turquesa, esmeralda) = green loop; light, white, bright, pale (claro, blanco, luminoso) = light loop.

**Surprises:**
* **A colour word alone asks for a moving 3D loop.** "A blue background" gives the purple 3D loop. "Plain white background" gives the MOVING light gas loop and the Paper theme (the word "white" sits next to "background", so "plain" is not read). "A red background" gives the ember loop and the Sunrise theme. "With a still, blue background" gives the purple loop (the comma breaks "still").
* "Dark background", "black background", "fondo oscuro" and "no background" do nothing.
* "A simple background" means a still one.
* If you chose Colors that cannot carry the loop you asked for (Sunrise plus "purple 3D background"), you silently get an animated gas in the nearest allowed colour. The phone apps prevent this pair; web and API do not.
* The phrase stays in the request the script writer reads, so the narration may occasionally mention the background.

**When the video keeps a still background (in priority order):**
1. Your own photos are attached, or the video is a Whiteboard: no moving background, and background words are not read. (The check looks at photos only; a request with only your own video clips may still get a moving background, although the apps say own media keeps a still one.)
2. You wrote the "no moving background" words.
3. You named a colour or "3D": that loop, even in a chart-heavy video.
4. You asked for "an animated background": a moving one for sure, VideoMK picks which.
5. No words, and half or more of the scenes are charts, tables, maps, code or equations: still (a moving background would compete with the numbers).
6. Otherwise VideoMK picks by mood (one small AI call; if it fails: calm = aurora, bright = bokeh, tense = smoke).
Sketch styles Night and Neon also have no moving background. Under Auto, asking for a moving or 3D background limits Auto to the Real look.

**What each look does with Colors and Background:** Auto and Real use both. Whiteboard uses neither. Cartoon uses Colors only. The apps hide the controls a look cannot use; the server accepts and ignores them without a message.
**Status:** LIVE.

---

## 4.11 Not available

| Thing | Status |
|---|---|
| Cartoon scenes sprinkled into ordinary videos (the old "20 %, 40 % for kids, 60 % if asked" behaviour) | OFF (code remains, nothing can reach it) |
| A presenter character in "about one scene in three" of a normal video | OFF (same) |
| One character saying the same words in several languages (phrasebook) | PLANNED |
| Realistic 3D avatars | PLANNED (research only) |
| A real hand holding the pen; casual handwriting; chalkboard | OFF / PLANNED |
| Alternative ways to stage your media in a cartoon (split screen, full-bleed with a round narrator window) | PLANNED (only the "hero" staging and the earlier one exist) |

---

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Look (`look`) | Web, iPhone, Android tiles; API | `auto` | LIVE |
| Auto's choice (Real or Whiteboard) | automatic | Real unless the topic is an explainer and nothing blocks Whiteboard | AUTO |
| First video = 30 s sketch | automatic | on | LIVE (QA and prod) |
| Real / Whiteboard by words | prompt (EN, ES) | none | LIVE |
| Legacy `style`, `presenter` | API | `auto` | LIVE (older apps) |
| Ingredients (`ingredients`) | Web, iPhone, Android; API | Real: stock videos + photos + own media; Whiteboard: sketch | LIVE |
| Mix | Mix tile or ingredients; API | off | LIVE, EXPERIMENTAL |
| Sketch style (`sketch_style`) | Web, iPhone, Android; API | `paper` | LIVE |
| Board scenes in normal videos | automatic | on | AUTO; prod: unconfirmed |
| Drawing library, ink, handwriting, pacing, camera | automatic | | AUTO |
| Drawings made on demand | automatic | off | QA ONLY, PLAN: Max |
| Bigger sketchboard layout | automatic | | QA ONLY |
| Cartoon look | Web, iPhone, Android tile; API | off | LIVE, EXPERIMENTAL |
| Cast (`cast`) | faces under Cartoon; API | `auto` (by topic) | LIVE |
| Conversation (2 or 3 characters) | pick faces; API | one presenter (two for kids/fun videos of 30 s+) | LIVE |
| Board beside characters (`extras: ["board"]`) | switch under Cartoon; API | off | LIVE |
| Hidden human presenters | API by id | off | QA ONLY |
| Cartoon place / drawn ground | automatic, by topic | | AUTO |
| Cartoon framing and motion version | automatic | older layout by code default | QA: newer; prod: unconfirmed |
| Gestures, mouth, idle life | automatic, from the words | | AUTO |
| Own media staging in cartoon | automatic | "hero" screen | AUTO |
| Language per character | API; words inside a selected cartoon | video's language | LIVE, API only |
| Translation line (`translation`) | API | `auto` | LIVE, API only |
| Colors (`theme`) | Web, iPhone, Android; API | script writer picks | LIVE |
| Background | iPhone, Android chips (add words); words in the prompt | VideoMK picks by mood | LIVE |
| Animated background style | automatic | by mood | AUTO |
| 3D loop | words / chips; else automatic | by mood and theme | LIVE |
| Blurred real picture under text scenes | automatic | | QA ONLY |
| Experimental tag list | runtime setting | Cartoon | LIVE |
| One-time experimental refund | runtime setting | off | OFF by default; prod: unconfirmed |

---

## Combinations

Precedence, highest first:
1. Safety and plan limits (other chapters).
2. A deck: always the slides video; Whiteboard and Cartoon are not applied.
3. A look chosen in the form (`look`, `cast`, `extras`, `ingredients`, `sketch_style`), then the older `style` / `presenter`.
4. Words for Real, then words for Whiteboard.
5. The first-video rule (30 s sketch).
6. Auto (Real or Whiteboard).

What conflicts with what:
* Cartoon + ingredients or sketch style: refused (400). Cast + Real or Whiteboard: refused (400).
* Whiteboard + Colors or Background: accepted, ignored.
* Cartoon + Background: accepted, not visible.
* Auto + any Colors choice, or + a moving-background wish: Auto can no longer pick Whiteboard.
* Mix under 60 s: real ingredients only. Conversation under 20 s: one presenter. Three languages under 30 s: the third character speaks the main language.
* Per-character languages + anything but a form-selected Cartoon with 2 or 3 characters: one language, with a note.
* Own photos + moving background: still background. Own photos + per-character languages: one language.
* Real words + whiteboard words in one prompt: Real.
* A named 3D background + Colors that cannot carry it: animated gas instead, silently.
* Own media + Auto: always the real photo/clip story; own media + a chosen look: the look is kept.

---

## Known gaps in this area

* **Negative whiteboard wording backfires.** "No whiteboard please" produces a whiteboard video. Creators expect the opposite. (Prompt word reading.)
* **Colour words trigger moving 3D backgrounds.** "Plain white background" gives a moving loop and changes the theme; "dark background" does nothing. (Background word reading.)
* **Per-character languages and the translation line have no control in any app**, although the server advertises them with "Choose one per character". Reachable by API or by typing languages after selecting Cartoon. (Apps.)
* **Whiteboard with your own video clips may fail**; with photos they appear only as silent stills between boards, which may not be what a creator expects from "any look takes your media". (Whiteboard + own media; not run.)
* **Vertical cartoon has almost no places**: 2 backdrops in 9:16, 3 in 4:5; most vertical cartoon videos stand on the drawn meadow or beach. (Cartoon catalog.)
* **Board scenes ignore your ingredient choice**: a Real video with Sketchboard unticked, or with "no animations" in the prompt, can still contain hand-drawn boards. (Board scenes.)
* **A Mix can silently contain no boards** (short sections, failed boards) and is still reported as a Mix. Two different reason codes exist for "mix too short". (Mix.)
* **Conversation and board words work on one path only**: "two characters talking" or "on a board" are read with the old `style: "cartoon"` field but not with the Cartoon tile. (Cartoon wording.)
* **Stale wording shown to creators and in docs**: the older style option still says Auto uses "cartoon scenes only where they suit the topic" and Cartoon "adds animated cartoon scenes"; internal docs still say whiteboard, cartoon and presenters are off in production; a deck request can receive a sentence about "your own photos". (Texts and docs.)
* **The pre-video note can contradict the video**: a whiteboard wish on a news topic is announced as "not used" and then made. (Notes.)
* **Auto is narrowed without telling you**: picking any Colors, or pricing settings, removes Whiteboard from Auto. (Auto.)
* **QA and production can differ in cartoon layout and motion**, and the live values of several runtime settings (board scenes, price floor, experimental list, cartoon layout) cannot be confirmed from the repository. (Operations.)

---

## Try it

These show the range the code supports. They were not run.

1. Prompt "How does a vaccine train the immune system?", Look Auto, no Colors, 1 minute, 16:9. Expected: Auto may pick Whiteboard ("A process like this is clearest drawn step by step."); otherwise Real, possibly with a few board scenes.
2. Look Cartoon, faces Fox and Otto, board switch on, prompt "Why is the sea salty?", 45 s, 16:9. Expected: a two-character conversation with a hand-drawn board between them, on a water backdrop or the drawn beach; Experimental tag.
3. Look Real, ingredients Stock videos + Stock photos + Sketchboard, Sketch style Night, prompt "How compound interest works", 90 s. Expected: a Mix: real scenes plus dark-board sketches for the mechanism (about 40 % boards); other cards go dark.
4. API: `{"prompt": "Why do we have seasons?", "look": "cartoon", "cast": ["fox", {"id": "bear", "language": "de"}], "translation": "auto", "target_minutes": 0.75}`. Expected: Fox speaks the video's language, Bruno speaks German with a German man's voice, and a translation line appears under the German lines.
5. Prompt "Five tips for better sleep, with a green 3D background", Look Real, no Colors. Expected: the green aurora 3D loop behind the text scenes and the Midnight theme.

Evidence: notes/D_looks_and_characters.md
