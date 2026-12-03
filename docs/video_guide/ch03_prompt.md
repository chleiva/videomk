> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch02_create_screen.md) · [next](ch04_looks.md)

# Chapter 3. Writing the prompt: what the words change

Baseline: code on 3 December 2026 (main branch). "Prompt" = the text you type in Create. "Script" = the narration and the list of scenes VideoMK writes from it. A "beat" is one scene with its spoken lines.

Status labels: LIVE, QA ONLY, OFF, AUTO, PLANNED, EXPERIMENTAL, as defined at the front of the guide. Several quality switches are runtime values stored outside the code; where production's value cannot be proven the label says "prod: unconfirmed".

## 3.1 What happens to your prompt, in order

VideoMK reads the prompt in steps. Knowing them explains most of this chapter.

| Step | What VideoMK does | What it reads |
|---|---|---|
| 1. Check | Checks the length of the text, safety, and whether it can be made. May ask you one short question (at most two in total). Nothing is charged before this passes | the whole prompt and your answers |
| 2. First read | Decides the language, the kind of video (one or two "craft guides", see 3.2) and whether the topic is a visual one | only the first 600 characters |
| 3. Research | Looks facts up: Wikipedia in the video's language, or the live web when the topic is recent or practical | the first 1,200 characters decide which |
| 4. Look | Decides one look for the whole video (Chapter on looks) | prompt words and your form choices |
| 5. Script | Writes the beats: narration plus a scene type for each | the whole prompt, your answers, the research |
| 6. Repairs | Rewrites beats that break a rule, softens unsupported facts, fits the length | the script |
| 7. Music | Picks a track for the finished script | the script's title, mood and opening line, not your prompt |

There is one script planner (internally "v3"). The old planner and its fallback no longer exist: if the script cannot be written properly after one automatic retry, the video fails, your credit comes back, and you can resume it ("Try again from where it stopped").

Two practical rules follow:
* Put the kind of video and the language cue in the first 600 characters.
* Put anything about freshness ("latest", "this week", "current prices") in the first 1,200.

## 3.2 Kinds of video VideoMK recognises

### Kind of video (craft guide; stored as `skills` in the plan)
**What it does:** A craft guide is a short set of writing rules for one kind of video. It changes the story shape, the opening, the tone, which scene types are preferred, and the music hint.
**How you set it:** Only by your words. There is no form control and no API field. A small model matches the first 600 characters of the prompt against the "pick when" words below.
**If you say nothing:** `explainer-education`. At most two guides per video, two only when the prompt clearly mixes two kinds.
**Limits and interactions:** `photo-memories` is added first whenever you attach photos or clips. `deck-explainer` is used when you attach a presentation. With the cartoon or sketch look the "preferred scenes" part is ignored (those looks have one scene type).
**Status:** LIVE, AUTO.

| Kind (`id`) | Words that select it | What the script does differently | Scenes it prefers | Music hint |
|---|---|---|---|---|
| Educational explainer (`explainer-education`), the default | how something works, what something is, why something happens, "explain X", school and university topics | Opens on a puzzle or a common misconception, not a definition. Familiar comparison first, exact term after. One worked example with real numbers. Ends with the idea in one sentence | steps or flow, chart for real numbers, definition card, timeline | calm, curious |
| News (`news-explainer`) | current events, politics, "what happened", breaking stories, news roundups, "what is going on with X" | Most important fact in the first two sentences. Every claim attributed out loud with its date. Confirmed versus claimed kept apart. Ends with what to watch next | headline card, map, timeline, trend chart | serious, steady |
| How-to (`tutorial-howto`) | step-by-step, "how to do X", guides, recipes, DIY, using a tool | First the result and what you need. One action per beat, in doing order, each with a check that it worked. The common mistake is warned at its step | steps, checklist, code or terminal, photo of the result | light, steady |
| Coding tutorial (`coding-tutorial`) | programming, software, algorithms, data structures, APIs, databases, DevOps | The problem in plain words, a tiny example, line by line, the pitfall. One running example, under 18 lines. Never an invented function | code with highlighted lines, terminal, flow diagram | minimal |
| Comparison (`comparison-versus`) | A versus B, "which is better", differences, pros and cons, choosing | The decision first, three to five criteria in the same order for both sides, fair numbers, a recommendation by situation | versus, table, matrix, chart | steady, modern |
| List and ranking (`listicle-ranking`) | top 5, top 10, "best of", "N things", rankings, countdowns | Teases the most surprising item, states the rule of the list, counts down so the best is last, keeps to the number promised | one beat per item with a gallery of 3 to 5 photos; a ranking scene for the overview | upbeat |
| History (`history-story`) | historical events, periods, wars, empires, discoveries, the story of a place or era | Told as a story with people, starting inside a vivid moment. Exact dates at the turns. Says where historians disagree | timeline, map | dignified |
| Biography (`biography-profile`) | the life of a person, "who was X", founders, artists, scientists, leaders | One question that defines the life. Birth world, drive, obstacle, turning point, work, cost, legacy. No invented thoughts or conversations | profile card, timeline, photos of places and works | thoughtful, warm |
| Science and wonder (`science-wonder`) | science, space, nature, physics, biology, "how big / how old / how fast" | Leads with the astonishing fact. Scale by comparison (a stadium, a day). Known versus estimated versus unknown | scale comparison, counter, diagram | spacious |
| Travel and places (`travel-places`) | cities, countries, landmarks, destinations, "best places to", itineraries, "all about <place>" | A feeling of place first, then a route or a few areas in travelling order. No "hidden gem" cliches. A silent hold after a striking view | map for a route | warm, sunny |
| Finance and business (`finance-business`) | money, economy, markets, companies, prices, inflation, investing concepts, startups | What it means for a person's money first. Numbers with unit, date and comparison. Explains, never advises ("you should buy" is not written) | trend chart, versus or table, pie | steady, credible |
| Health (`health-wellbeing`) | health, medicine, sleep, nutrition, exercise, mental health, habits | Calm and kind. Says how strong the evidence is. Says it is general information, not medical advice. No miracle claims. Effects, doses and risks only from your prompt or the research | steps or checklist, "1 in 5" pictogram, body diagram | calm |
| Product and marketing (`product-marketing`) | promoting a product, app, service, company; "marketing video for", launches, pitches, ads | Problem, its cost, the solution in one sentence, how it works in three steps, proof, one next step. Product claims only from what you wrote. Ends with one call to action | counter or stat, steps, before and after, benefit icons | upbeat, confident |
| Kids and family (`kids-family`) | for children and families, "for kids", "explain like I'm five", bedtime or playful learning | Short sentences, everyday words, questions to the viewer, the key idea repeated. Nothing frightening, no brands | large simple pictures, counting pictogram, one-word definition card | playful, gentle |
| Funny (`funny-light`) | humour, fun facts, myths and mistakes, weird history, "funny", parodies | Humour from the odd true detail, understated. Rule of three. Never an invented "fact" | counter for absurd numbers, myth versus fact, surprising photo | light, quirky |
| Inspiration (`inspiration-motivation`) | motivational, inspiring, success stories, mindset, overcoming obstacles | One specific real story. Honest about cost. Speaks to "you". One small action to take | quote, timeline of the journey, strong photos | hopeful, building |
| Mystery (`mystery-true-crime`) | mysteries, unsolved cases, disappearances, conspiracies explained, true-crime style | Opens on the open question. Evidence in the order it became known. Proven versus speculation. Never accuses a private person | timeline, map, headline card, photos of places not people | quiet, restrained |
| Recap and summary (`recap-summary`) | summaries of a book, article, report, event; "key takeaways", "summarise", "tl;dr" | The source's main claim, three to five ideas by importance, clearly attributed, one honest limitation | takeaways or checklist, quote, table | thoughtful |
| Own photos and clips (`photo-memories`) | not chosen by words: added when you attach photos or clips | One story, not a tour of the photos. 12 to 20 words a beat. Never describes clothes or poses. Silent holds between narrated beats. Music-only opening and ending | (your photos) | warm |
| Presentation (`deck-explainer`) | not chosen by words: added when you attach a deck | Explains each slide, never reads it aloud | (your slides) | none |

Three more things VideoMK detects on its own:

| What | How it is detected | What changes | Status |
|---|---|---|---|
| Visual topic | The first read says the topic is about things people see (places, nature, animals, travel, food, the story of a person or city), or the kind is History, Science or Travel | Most beats carry a real photo or clip instead of text scenes. On QA the rule is stricter: at least two beats in three with a real picture, about one new picture every 7 seconds, never more than two beats in a row without one | AUTO. Basic rule LIVE; stricter rule QA ONLY (prod: unconfirmed, knob `sourcing_v2_on`) |
| Vague request | The prompt has 8 words or fewer | The writer picks one angle "a curious viewer would find most surprising or useful" instead of a general overview | LIVE, AUTO |
| Fiction | story, fable, tale, fairy, fiction, novel, poem / cuento, fábula, relato, ficción, historia inventada, poema | Invented character names are kept (the fact check does not remove them) | LIVE, AUTO |

Not in use, although the files exist: two "always on" guides (ten principles, publish quality) and eight platform guides (YouTube, Shorts, TikTok, Reels, Instagram feed, LinkedIn, X, other). The current planner never reads them. Choosing a platform changes the script by one line only (the frame shape, a hint to keep text short, and the platform's usual length and style). Status: OFF.

## 3.3 The rules every script follows

VideoMK decides these. You cannot switch them off, but your prompt can add to them.

* **Opening:** the first sentence is the most surprising fact, a stake, or a question the video answers. Never a greeting, never "in this video", never an agenda, never a title card. (The cartoon look is the exception: its character says hello and goodbye.)
* **One thread:** one promise or question for the whole video, one idea per beat, no recap.
* **Ending:** one plain takeaway sentence. No thanks.
* **Call to action:** none, unless your prompt contains one. "No 'follow' or 'subscribe', no invented brand, link or channel unless the request has one." A product video ends with one call to action.
* **Voice of the text:** written for the ear, short sentences, rounded numbers ("about 300"), at most one exclamation mark in the whole video, an explainer for adults unless you say otherwise.
* **Phrases never used:** "welcome to", "let's dive in", "let's explore", "have you ever wondered", "in today's fast-paced world", "it's important to note", "in conclusion", "game-changer", "unlock", "delve", "thanks for watching". Spanish: "en este video", "bienvenidos", "vamos a sumergirnos", "te has preguntado alguna vez", "en el mundo de hoy", "es importante destacar", "en conclusión", "gracias por ver". Other languages: their equivalents.
* **Facts:** every number, date, name and quote must come from the research or from what you wrote. Otherwise the script speaks in general terms.
* **Fairness:** nothing defaming a private person; no medical, legal or financial advice presented as such; contested topics show the main views.
* **Picture and words:** the screen shows only key words and numbers, never the spoken sentence. Every number on screen is also said. The picture changes with every beat.
* **Instructions inside pasted material are ignored.** The prompt, your answers and the research are treated as information about the subject.
* **Title:** at most 60 characters, specific, no bait.

## 3.4 What you can give VideoMK to work from

### Prompt text (`prompt`)
**What it does:** It is the request the whole video is built from.
**How you set it:** The text box in Create (web, iPhone, Android); API field `prompt`.
**Values:**

| Amount of text | What you get |
|---|---|
| Nothing, with photos, videos or a document attached | Allowed. The media is the brief |
| Under 10 characters with nothing attached | Refused before any charge |
| 8 words or fewer | Treated as a vague request: VideoMK picks the angle |
| A few sentences with audience, goal, facts | The writer follows them; facts you wrote count as a source |
| A long outline or list | No special reader. The whole text goes to the writer, who is told the request decides. Followed in practice, not guaranteed by code |
| A full script pasted in the box | Rewritten into VideoMK's own beats. It is not narrated as written (see "Attached document") |
| A web address | Not opened. No part of VideoMK fetches a link from your prompt |

**If you say nothing:** not possible without an attachment.
**Limits and interactions:** minimum 10 characters; maximum 10,000 characters by default (a server setting that can be set between 2,000 and 50,000). A paste longer than 5,000 characters becomes an attached text file in the composer. Only the first 600 characters decide the kind of video and the language guess.
**Status:** LIVE.

### Your answers to VideoMK's question (`brief`: `audience`, `tone`, `focus`, `notes`)
**What it does:** Tells the writer who the video is for, how it should feel, which angle, and any detail.
**How you set it:** By answering the question VideoMK asks when the request is open (one question per turn, two at most, each with 2 to 5 choices). API field `brief`.
**If you say nothing:** VideoMK asks nothing when the prompt already states an audience, a tone or a clear subject. The writer assumes adults and a calm, clear tone.
**Limits and interactions:** each answer is cut at 200 characters. The answers refine the request; they never override the fixed rules or safety. There is no other field for audience or tone: writing "for 10-year-olds" or "funny" in the prompt works through the kind of video and the writer reading your words.
**Status:** LIVE.

### Attached document as the script (`documents`: `mode` = `verbatim` or `brief`)
**What it does:** Lets the video be spoken from a text file you attach instead of from research.
**How you set it:** Attach a text document in Create and choose the mode on its chip; or let the words in your prompt choose. API: `documents: [{id, role, mode}]`, one document per video.
**Values:**

| Mode | What you get |
|---|---|
| `brief` (default) | The story is told from your text. It is the only source of facts. It is restructured, shortened or expanded to the length. Names, numbers and quotes stay exact |
| `verbatim` | The writer is told to keep your sentences, wording and order and only cut them into beats |

Words that select `verbatim` when you did not pick on the chip: "read it", "read this", "read the text / script / document", "word for word", "as written", "as is", "use my script / text", "narrate my text / script"; Spanish "léelo", "lee el / mi texto / guion", "tal cual", "palabra por palabra", "usa mi guion / texto", "narra mi texto / guion".
**If you say nothing:** `brief`.
**Limits and interactions:** only the first 36,000 characters (about 6,000 words) are read. Price: first 10 pages free, then 1 credit per started 10 pages. Important: `verbatim` is an instruction to the writer, not a bypass. The length rules still apply. If your text is longer than the length you chose, whole sentences are cut; choose Auto or a long enough length. A slide file becomes a presentation video instead (other chapter).
**Status:** LIVE.

### Research (automatic)
**What it does:** Finds the facts the script may use.
**How you set it:** Automatic. Your words steer it.
**Values:**

| Mode | When | What you get |
|---|---|---|
| Encyclopedia | Default for timeless topics | A few Wikipedia pages in the video's language |
| Web | A small model judges the topic recent or changeable; or the "practical" words below appear; or the encyclopedia found too little (videos of a minute or more) | A research agent searches the web (4 searches and 2 pages; 2 searches and 1 page under a minute) and the script is written from that, with today's date |
| None | You attached your own photos or videos and the prompt asks for no facts ("tell the story of our trip"); or "Only use my media" is on | The script is told from your pictures and words only |

Words that point to the web:

| Group | English | Spanish |
|---|---|---|
| Recency (a hint; decides only if the model gives no answer) | latest, today, tonight, yesterday, this week / month / year, right now, breaking, news, currently, recent, recently, just released, just announced, price of, score, result(s), election, any year from 2020 | último/a(s), hoy, ayer, esta semana / mes / año, ahora, noticias, actualidad, reciente, resultado(s), elecciones |
| Practical facts (always forces the web) | "how ... works now / today", current / as of / these days / nowadays / up-to-date + rules, prices, rates, fees, costs, laws, requirements, policy, schedule; visa, regulations, opening hours, timetable, schedule, availability, ticket prices, rail pass, budget range, "how much does ... cost", "best time to visit / go / travel", blossom, forecast | actualmente, hoy en día, a día de hoy, vigente, normativa, requisitos, visado, horarios, tarifas, precio actual, cuánto cuesta, cómo funciona ahora, situación actual, reglas actuales, disponibilidad |
| Asking for facts (keeps research on when your own media is attached) | explain, explanation, history of, facts about, how does / do / did / to / can, how ... works, why is / are / do / does, what is / are, compare, comparison, versus, vs, guide to, tips, statistics, science of, learn about | explica(r), explicación, historia de, datos sobre / de, cómo funciona / se / hacer, por qué es / son, qué es / son, comparar, comparación, guía de, consejos, estadísticas, aprende |

**If you say nothing:** encyclopedia.
**Limits and interactions:** a web-researched video gets no stock video clips (generic footage would mislead on current events); it uses photos instead. A person's first video never uses web research. If research finds nothing the script stays general and uses no specific numbers. Research never makes a video fail.
**Status:** LIVE (web research needs the search key configured on the server; prod: unconfirmed).

### Sources and fact check (automatic)
**What it does:** After writing, VideoMK looks for numbers, names and quotes in the narration that appear neither in the research nor in your prompt. A model judges each: supported, well known, or unsupported. Unsupported ones are removed or said generally ("many people", "for a long time").
**Limits and interactions:** at most 14 beats are checked per video. A number that is also on screen is not checked. It does not run on videos with your own photos or clips. For product videos every beat is checked for claims (features, prices, guarantees). The plan keeps the list of pages the writer says it used; how the app shows them is covered in the viewing chapter.
**What this means for you:** a fact you want in the video must be written in the prompt, your answers, or the attached document.
**Status:** LIVE, AUTO.

### Producer's plan before the script (`treatment`)
**What it does:** An extra planning step that fixes the promise, the audience, the sections and which research to drop before the script is written.
**Status:** OFF on QA and production. Only test accounts with an admin flag get it.

## 3.5 Words in the prompt that VideoMK acts on

"By code" means a fixed word list: it works every time, in the languages shown. "By the writer" means the script model reads your words and normally follows them; there is no guarantee.

### Length words (only when the length is set to Auto)
| You write | Effect | Languages | How |
|---|---|---|---|
| A number with a unit next to a length cue: "a 30 second teaser", "make it 2 minutes", "1.5 minutes", "2 minutes long", "under 90 seconds", "about 45 seconds", "half a minute", "a minute and a half" / "un video de 90 segundos", "que dure dos minutos", "unos 60 segundos", "medio minuto" | The video is that long (minimum 15 s; capped by your plan, 12 minutes and your balance) | EN, ES | by code |
| short, quick, brief, teaser, trailer, snappy, highlights / corto, breve, rápido, avance, resumido | Auto length times 0.6 | EN, ES | by code |
| detailed, in depth, full story, thorough, comprehensive / detallado, completo, a fondo, historia completa, largo | Auto length times 1.5 | EN, ES | by code |

A length that describes your source is not an ask: "summarize this 10 minute talk", "my 5 minute video". "Short story" and "short film" do not count as "short". If you picked a length in the form, none of these words change it.

### Audience, tone and kind
| You write | Effect | How |
|---|---|---|
| The "pick when" words of 3.2 | Selects the kind of video | small model, first 600 characters |
| Who it is for, how it should feel | Followed by the writer; stops the clarifying question | by the writer |
| kids, children, child, toddler, preschool, "7-year-old" / niños, niñas, infantil, peques | With the Cartoon style selected: the presenter is an animal instead of a person | by code, EN, ES |
| story, fable, tale... (3.2) | Invented names are kept | by code |

### Look, characters, background, voice (details in their own chapters; listed here so you know the words)
| You write | Effect | Languages | How |
|---|---|---|---|
| real footage, real photos, stock footage, photorealistic, live action, no cartoons, no animations / imágenes reales, fotos reales, metraje real, sin dibujos, sin caricaturas | Real photos and footage; a sketch or cartoon wish in the same prompt is dropped | EN, ES | by code; a look chosen in the form wins |
| whiteboard, whiteboard video, hand-drawn video, marker drawings, doodle video, sketch video / pizarra blanca, estilo pizarra, vídeo de pizarra, dibujado a mano, estilo boceto | The whole video is drawn on a board. Not applied for news topics or with a deck | EN, ES | by code; form wins |
| no whiteboard, no drawings / sin pizarra, sin dibujos | No board look by words | EN, ES | by code |
| cartoon, cartoon style, illustrated style, animated cartoon / dibujos animados, caricaturas, estilo cartoon | Nothing changes on screen. You get a note to choose the Cartoon style. Cartoon is selected in the form only | EN, ES | by code, on purpose |
| "explained by a fox", "with an owl", "a teacher explains", "presentado por un chef", animal and role names (fox, owl, bear, cat, parrot, turtle; teacher, engineer, doctor, chef and their Spanish words) | Only with Cartoon selected: picks which character presents, up to three in the order named | EN, ES | by code |
| no presenter, without characters / sin presentador, sin personajes | No character | EN, ES | by code |
| on a whiteboard, draws it, sketching / en una pizarra, dibujando, boceto | With Cartoon and a character: a hand-drawn board beside the character | EN, ES | by code |
| Topic words (software, health, recipe, school, space, feelings, travel... ) | With Cartoon and no character named: picks the character that fits the topic (default: the teacher) | EN, ES | by code |
| still / static / plain background, no moving background / fondo fijo, fondo estático, sin fondo animado | Text scenes sit on a still background | EN, ES | by code; needs the word background, backdrop or fondo |
| 3D background / fondo 3D, fondo tridimensional | A 3D loop behind text scenes | EN, ES | by code |
| animated / moving / smoke background / fondo animado, fondo de humo | A moving background even in a data-heavy video | EN, ES | by code |
| A colour right at "background": purple, violet, blue; warm, orange, fire, red, amber; green, teal, turquoise; light, white, bright (and Spanish: morado, azul; cálido, naranja, rojo; verde, turquesa; claro, blanco) | A 3D loop in that palette, and the whole video's colour theme follows it unless you picked a theme | EN, ES | by code |
| "with a British voice", "una voz mexicana", "use Brian", "a woman's voice", "a slow voice" | The writer passes the wish on and VideoMK picks the closest voice it has (accent, gender, named voice). "Slow" or "fast" only influences which voice is chosen, not the speaking speed | accent, gender and pace words in several languages | writer, then code |
| many photos, only photos, footage, no text cards | The scene menu tells the writer that what you say about pictures wins over its defaults. The photo ceiling still applies | any | by the writer |

Background wishes are ignored in videos made from your own photos and in board videos.

### Language words
| You write | Effect | Languages | How |
|---|---|---|---|
| The prompt itself in a language | The video is in that language when nothing else decides | all nine | word counts, then a small model |
| A language name after a preposition, in a clause with a telling word: "narrated in French", "explícalo en inglés", "auf Deutsch erklären", "kerro suomeksi". Or a prompt of 5 words or fewer: "in English please" | Narration, subtitles and voice in that language | names and cue words in all nine languages | by code |
| "different languages", "each in their own language", "in three languages", multilingual, bilingual / "cada uno en su idioma", "en dos idiomas", bilingüe; or two language names; or "a French fox" | Only with Cartoon selected, a conversation of at least two characters, no photos, 20 s or more: each character speaks its own language with a translation line. Otherwise one language and a note | cue words in several languages | by code plus a small model |

See 3.8 for the full language rules.

### Conversation words
| You write | Effect | Languages | How |
|---|---|---|---|
| conversation, dialogue, interview, debate, talking to each other / entrevista, conversación, diálogo, debate | Normal look: 2 or 3 speakers plus an optional narrator, each with their own voice, lines of at least 6 words, no silent holds | EN, ES | by code |
| The same, plus "two friends", "three characters", chatting, discussing / "dos amigos", "tres personajes", charlando | With Cartoon selected: two or three characters talk on screen | EN, ES | by code |

### Scene requests and topics
| You write | Effect | How |
|---|---|---|
| "show a chart", "a timeline", "a map", "a table", "a quote", "a checklist", "a comparison" | No word list. The writer chooses each scene from a fixed menu and normally follows a clear ask. Under a minute most of these are not on the menu (3.7) | by the writer |
| code, coding, programming, python, javascript, typescript, java, rust, golang, sql, html, css, git, api, function, algorithm, script, command line, terminal, bash, c++, c# / código, programación, programar | In a video under a minute the code scene stays available | by code |
| Place names | Not read from the prompt. The writer may choose a map. On QA a second pass adds a map or a small locator where the narration says where something is | writer; QA ONLY for the second pass |
| "5 tips", "10 photos", "top 5" | Not counted by code. The writer sees it; the ranking guide says "keep to the number promised". Ceilings still apply | by the writer |
| A brand, link, or "ask viewers to subscribe" | The only way to get a call to action | by the writer |

### Words about your own photos, clips and recordings (details in the media chapters)
| You write | Effect | How |
|---|---|---|
| not chronological, out of order, random order, reverse order, backwards, flashback, newest first, start with the end (also ES, and partly FR, DE, IT, PT) | Your pictures are not put back into date order | by code |
| subtitles, captions, translate, dub, trim, cut, pauses, crop, landscape, vertical, side by side, sketchboard, as is, unchanged (and Spanish equivalents), or more than 60 words | With media attached: no clarifying question is asked | by code |
| professional, polish, better, improve, "something nice", "whatever", "edit my video" (and Spanish) | With media attached: you are asked what you want first | by code |
| "my recording", "edit my video", "the clip I recorded" with nothing attached | You get the "attach it" message instead of a refusal | by code |
| Text inside quotation marks | On your own recording only: a title, name line or callout is drawn only if its words are in your prompt inside quotes | by code |
| For a recording: horizontal, wide, YouTube / vertical, TikTok, Reels, Shorts / square | Sets the shape of a recording-led video | small model, then code |

### Words that do NOT work
These are read by nothing for a normal video. Use the form control named.

| You write | What happens | Use instead |
|---|---|---|
| "no music", "sin música", a genre ("jazz", "lo-fi", "epic") | Ignored. The music step never sees your prompt | Music: Off in the form. The mood of the script (calm, bright or tense) is what the music follows |
| "add a whoosh", "no sound effects" | Ignored. The planner writes no sound effects | none |
| "no captions", "sin subtítulos" | Ignored | the Captions control |
| "no voice", "no narration", "music only" | Ignored | none for a normal video |
| "speak slowly", "1.2x speed" | Only influences which voice is picked | none |
| "for TikTok", "LinkedIn post", "vertical", "square", "4K" | Ignored for a normal video | the format and resolution controls |
| "make it a cartoon", "explained by a fox" without choosing Cartoon | A note only | the Cartoon style |
| 3D, anime, comic, pixel art as a whole-video style | No such look exists; the closest look is used | none |
| "make it blue", "dark theme" without the word background | Ignored | the Colors control |
| "only my photos", "no stock" | Ignored | "Only use my media" |
| "make it 2 minutes" when you picked a length | Ignored; the picked length is a hard requirement | Auto length, or pick the length |
| A link | Not opened | paste the facts, or attach the text |
| "read my script exactly" pasted in the prompt box | The script is rewritten | attach it as a document in verbatim mode |
| Hashtags, emoji, a logo request | Not written (the writer is told no emoji) | none |
| Most trigger words in French, German, Italian, Portuguese, Dutch, Polish, Finnish | Length, look, background, news, conversation and own-media word lists exist in English and Spanish only | write those cues in English or Spanish, or use the form |

## 3.6 Target length: how it is kept

How you choose the length is in the settings chapter (15 seconds to 12 minutes, or Auto). This section says what the script does with it.

**From length to scenes and words (AUTO):**
* One scene per about 10 seconds, at least 4. On QA it is one per about 7 seconds for every video without your own photos (QA ONLY; prod: unconfirmed, knob `sourcing_v2_on`). Videos of your own photos: one scene per 14 seconds or one per photo moment.
* Words: about 2.4 spoken words a second in English and Spanish after the small silences around each scene. Other languages are scaled by how fast they are really spoken: a French script gets about 30 percent more words, a Finnish one about 26 percent fewer.
* A scene's narration has 6 to 70 words.

| Length | Scenes (production default / QA) | Words in English or Spanish (production / QA) |
|---|---|---|
| 15 s | 2 | 26 |
| 30 s | 3 | 58 |
| 45 s | 4 | 89 |
| 1 min | 6 / 9 | 130 / 123 |
| 2 min | 12 / 17 | 260 / 249 |
| 3 min | 18 / 26 | 390 / 372 |
| 5 min | 30 / 43 | 651 / 622 |
| 12 min | 72 / up to 90 | about 1,560 / about 1,490 |

**The promise:** the video is at least as long as you asked and at most about 5 percent longer.

**What VideoMK does to keep it, in order (AUTO, LIVE):**
1. The writer is given the word range (92 to 105 percent of the target; 90 to 100 percent under a minute). For videos of about 1 to 1.5 minutes it is given a number 12 percent lower, because it overshoots there.
2. Beats that are far too short or too long are sent back to be rewritten (up to two rounds). Too short means under 93 percent of the words (88 under a minute); too long means over 112 percent (108 under a minute).
3. A script 1.6 to 2 times too long loses sentences by code. More than 2 times too long, or under half, fails the step (one automatic retry, then refund and resume).
4. In French, German, Italian, Portuguese, Dutch, Polish and Finnish, a script that is still clearly short gets new sentences added once (existing sentences are kept). English and Spanish are not lengthened this way; their scenes are held a little longer instead.
5. A script estimated more than 3 percent over loses whole sentences, never the opening line or the last line, then a whole middle scene if needed.
6. With the real voice recorded: the silences around each scene shrink (0.40 and 0.55 s down to 0.22 and 0.25 s). If still over, whole sentences are cut from the audio at their pauses.
7. If the video is short, every spoken scene is held up to 1.6 s longer.

### Short form: under 60 seconds (15, 30, 45 s)
LIVE, AUTO. The video is made like a short, not like a small explainer.
* The hook is the first sentence, spoken within 2 seconds. One idea. A list has at most three items.
* 2 scene types at 15 s, 3 at 30 and 45 s. Beats of 8 to 20 words. A new picture about every 4 seconds. No silent holds. A few big words on screen.
* Scene menu is cut to: title, bullets, stat, quote, photo, gallery, clip, counter, moving words, checklist. No timelines, diagrams, charts, tables or equations. Code stays for a coding topic. A map insert of 2 to 4 seconds is available on QA only.
* Research is lighter (web only for recent topics, 2 searches).
* Up to one stock photo per 1.5 seconds, at most 10.
* Videos of your own photos: music-only opening 1.0 s and ending 1.5 s.

### Long form: 4 to 12 minutes
LIVE, AUTO. Applies from 4 minutes when you attached no photos.
* VideoMK first writes an outline of sections: about one per 1.5 minutes, between 3 and 8 (4 min: 3 sections; 6 min: 4; 9 min: 6; 12 min: 8).
* Each section gets its own research and its own word and scene budget, and is written and repaired separately.
* Each section title becomes a chapter title. Titles say what the viewer learns ("Why the river floods"), never "Part 2".
* The writer reopens a small question about every minute. Silent holds: about one every 2 to 3 minutes at most.
* Music may change at a chapter start.
* Videos with your own photos are always written in one pass, whatever the length.

### Opening, ending and call to action
| Rule | Detail | Status |
|---|---|---|
| First scene | Never a title card (normal look, no own media). If the writer still makes one, it becomes a photo of the subject, or the line as big moving words | LIVE, AUTO |
| Greeting | None, except the cartoon character's hello and goodbye | LIVE, AUTO |
| Ending | One takeaway sentence. No recap, no thanks | LIVE, AUTO |
| Call to action | Only when your prompt has one, or in a product video | LIVE |
| Own-photo videos | Music alone for 2.5 s before the first word and 3.5 s after the last (1.0 and 1.5 s under a minute) | LIVE, AUTO |

## 3.7 What VideoMK decides on its own

All AUTO. "Sent back" means the writer is asked to change that beat.

| Decision | Rule |
|---|---|
| Scene type per beat | Chosen from the menu for this video. Normal look: 10 plain types (title, bullets, diagram, chart, timeline, stat, quote, photo, gallery, clip) and 26 special ones (steps, flowchart, sequence, funnel, checklist, ranking, table, versus, matrix, pie, stacked, area, bar race, scale comparison, scatter, pictogram, counter, definition, moving words, icons, map, annotated photo, chat bubbles, headline, code, equation). With your photos: framed photo, collage, chapter card |
| Special types | About one beat in four at most. Over 30 percent: sent back |
| Same type in a row | Never more than twice |
| Per-video caps | Moving words 3, annotated photo 3, code 4, equation 3, map 3 (on QA: 5 in a long video, 2 under a minute) |
| Stock photos | At most 10 per minute of video (each photo in a gallery counts; your own photos never count). Over budget: gallery trimmed or scene replaced |
| Stock clips | A clip beat has at most 36 words of narration (a montage of 2 to 4 clips: 45). At most half of the narrated beats. None in web-researched videos. Only generic footage, never a named person, place, brand or event |
| Photo, clip or text | Photos for named people, places and things; clips for motion and atmosphere; charts, diagrams and text for numbers and ideas. Structured content prefers a diagram, chart or timeline to bullets |
| Charts and numbers | Only real numbers from the research or your prompt |
| Maps | The writer may pick a map for named places or a route. QA ONLY: a pass adds a map or locator where the narration names a place, and a chain of places becomes a route map |
| Timelines | 3 to 6 dated events. QA ONLY: the same date twice is merged |
| Silent holds | Only with a reason (a striking number or picture, a section change). 2.5 to 8 seconds. Never first or last, never two in a row, at most 1 beat in 4 (1 in 3 with your photos). None under a minute, none in conversations. Most explainers get none |
| Big word over a picture | Optional, at most 24 characters |
| Pace | A run of short beats, then a slower one at the key point |
| Mood | `calm`, `bright` or `tense` (default calm). The music follows it |
| Colour theme | `midnight`, `paper` or `sunrise` (default midnight). Your form choice wins; a board video is always paper |
| Voices | One narrator in your region's default voice unless you ask otherwise or ask for a conversation |
| Music | One small step picks a track from the catalogue using the title, mood, length, chapters, holds and opening line |
| Sound effects | None written by the planner |
| Sources kept | Only the pages the writer says it used |

## 3.8 Language

### Video language (`language`)
**What it does:** Sets the language of the narration, the on-screen text, the subtitles and the voice. One language per video.
**How you set it:** In order of precedence:
1. The Language control in the form (API `language`), when not Auto. It offers English and Spanish only.
2. Words in the prompt that ask for a language (3.5).
3. The language the prompt is written in.
4. Your app language (English or Spanish), only when the text is unclear.
5. English.
**Values:** English, Spanish, French, German, Italian, Portuguese, Dutch, Polish, Finnish.
**If you say nothing:** the language of your prompt.
**Limits and interactions:**
* French, German, Italian, Portuguese, Dutch, Polish and Finnish cannot be picked in the form (the API answers "This language is not available yet"). Write the prompt in that language, or ask in words with a telling word: "narrated in French". "A video about volcanoes in French" has no telling word, so by the rule it stays in the prompt's language (not run; read from the rule).
* A prompt clearly in a language with no voices (mostly non-Latin script, or a long text with no sign of a supported language) is refused with: "VideoMK can make videos in English, Spanish, French, German, Italian, Portuguese, Dutch, Polish and Finnish for now. Try describing your video in one of those." The message is in English only. Short or name-heavy prompts are never refused; they go on in the best guess.
* After the script is written, if it is clearly in another supported language than planned, the video silently follows the script's language.
* Presentations: slides are never translated; only narration and subtitles follow the choice.
* Stock photo searches are written in English for the seven newer languages. Research uses the Wikipedia of the video's language.
**Status:** LIVE (all nine on QA and production; form limited to two).

### What each language gets
| | English | Spanish | French, German, Italian, Portuguese, Dutch, Polish, Finnish |
|---|---|---|---|
| Selectable in the form | yes | yes | no |
| By writing or asking in the prompt | yes | yes | yes |
| Voices | 21 | 7 | French 8, German 6, Italian 3, Portuguese 3 (Brazilian only), Dutch 2, Polish 2, Finnish 1 (Dutch, Polish, Finnish: women's voices only) |
| Prompt word lists (length, look, news...) | yes | yes | mostly no |
| Fixed scene words (Origin, Example, Total, Source...) | English | Spanish on QA; English on production | own language on QA; English on production (QA ONLY, knob `scene_i18n_on`; prod: unconfirmed) |
| App notes and messages | English | Spanish | English |
| Script quality | reviewed | reviewed | not yet judged by a native speaker |

### Region and accent (AUTO)
Your device region sets only the default voice (for example Amy in the UK, Sergio in Europe for Spanish, Lupe elsewhere). If the prompt clearly points to one country's variant ("es-ES"), the voice follows that. Asking for an accent, gender or named voice in the prompt wins over the region. The region does not change number formats. Status: LIVE.

### Numbers on screen (AUTO)
Two styles only. English: `12,345.6`. All eight other languages: `12 345,6` (German, Italian, Dutch and Portuguese do not get `12.345,6`). Percentages follow (`3,5%`). Currency symbols and unit words are shown exactly as the writer wrote them; nothing is converted. Dates are plain text. Status: LIVE.

### Names said correctly (AUTO)
One small step respells up to 14 foreign names per video for the voice only, so they are pronounced the way the video's language says them. Subtitles keep the original spelling. You cannot set this. "My spellings" (50 pairs) corrects the transcript of your later recordings only, never the narrator. Status: LIVE.

### Characters speaking different languages
Needs all of: the Cartoon style selected in the form, a conversation of at least two characters, no photos, 20 seconds or more (30 for three languages). At most 3 languages and 3 characters. Each character speaks only its language; title, description and the translation line are in the main language. A translation row appears under every line that is not in the main language. Setting a language per character in the form, or switching the translation line on or off, is accepted by the API but does not reach the planner: only your words trigger it, and translation is always automatic. "Say hello in five languages" by one character is PLANNED. Status: LIVE, EXPERIMENTAL (cartoon).

## 3.9 Checks that can change or stop your video

| Check | What it looks at | What you see |
|---|---|---|
| Prompt length | 10 characters to the maximum | A message, nothing charged |
| Request check | Safety categories, "can this be made", clarity | Blocked or "not supported" before any charge, or one question |
| Language | 3.8 | The language message and a refund, or a best guess |
| Writer's refusal | The writer judges the request cannot be a safe, legitimate video | The video is rejected with a one-sentence reason; credit refunded |
| Beat rules | Words per beat, first scene, caps, photo budget, clip limits, speaker tags, length | Failing beats are rewritten, up to two rounds. You see nothing |
| Hard failure | A serious problem remains, or over 40 percent of beats still fail | One automatic fresh attempt. Then the video fails, is refunded, and can be resumed |
| Scene details | Every scene valid for its type | Worst case: a text card with the first short sentence. QA ONLY: a picture scene with no picture is repaired with a map, a neighbour's picture or a backdrop instead |
| Clean-up | Text lengths trimmed, hold rules, photo budget, at most 3 speakers plus narrator | Silent |
| Fact check | 3.4 | Unsupported specifics softened |
| Length fit | 3.6 | Sentences cut or added |
| Your media | Every attached photo and clip must appear | A plan that shows none is repaired; a missing required clip fails the video rather than dropping it |
| First video of an account | Length, 2 to 5 beats, hook, leftover placeholder text; after rendering: duration, sound, black frames, motion in the first 3 s, captions | One more attempt; then "We could not make this one good enough. Your free video is back" (LIVE on production) |
| Fallback to the old planner | Does not exist any more | none |

## 3.10 QA and production write different scripts

The same prompt does not give the same script on both.

| Difference | QA | Production | Effect |
|---|---|---|---|
| Thinking effort of the script writer | high | medium | QA scripts get more model reasoning |
| Scenes per minute (`sourcing_v2_on`) | one per 7 s | one per 10 s (default; prod: unconfirmed) | 9 scenes versus 6 in a minute |
| Stricter real-picture rule for visual topics | on | off by default | more photos on QA |
| Maps v2 (`maps_v2_on`) | on | off by default | maps in shorts, more maps, locator insets |
| No bare text cards (`media_invariant_on`) | on | off by default | timeline and route fixes |
| Scene words in the video's language (`scene_i18n_on`) | on | off by default | "Origin / Example / Total" translated |
| Style line to the planner (`visual_style_on`) | on | off by default | see the style chapter |
| First-video check | not set in the stage file | on | first videos gated on production |

"Off by default" means the code default for production is off; a stored runtime value can turn it on without a deploy, and that value is not in the repository.

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Prompt text (`prompt`) | Create text box, API | required unless media or a document is attached; 10 to 10,000 characters | LIVE |
| Kind of video (`skills`) | prompt words, first 600 characters | `explainer-education` | LIVE, AUTO |
| Visual topic | automatic | off | LIVE; stricter rule QA ONLY |
| Vague request rule | prompt of 8 words or fewer | off | LIVE, AUTO |
| Fiction words | prompt | off | LIVE |
| Answers (`brief`) | the question VideoMK asks, API | none | LIVE |
| Attached document mode (`documents.mode`) | chip, prompt words, API | `brief` | LIVE |
| Research mode | automatic, steered by words | encyclopedia | LIVE (web: prod unconfirmed) |
| Fact check | automatic | on, not with own media | LIVE, AUTO |
| Producer's plan (`treatment`) | admin flag | off | OFF |
| Length words | prompt, only with Auto length | none | LIVE (EN, ES) |
| Look, character, background words | prompt | none | LIVE (EN, ES); cartoon by words never |
| Voice wish words | prompt | region default | LIVE |
| Conversation words | prompt | one narrator | LIVE (EN, ES) |
| Scene requests | prompt | writer decides | LIVE, by the writer |
| Coding topic words | prompt | none | LIVE |
| Call to action | prompt | none | LIVE |
| Own-media order words | prompt | date order | LIVE |
| Scenes and words per length | automatic | table in 3.6 | AUTO; 7 s scenes QA ONLY |
| Length fit steps | automatic | on | LIVE, AUTO |
| Short-form rules | length under 60 s | n/a | LIVE, AUTO |
| Long-form sections and chapters | length 4 min or more, no photos | n/a | LIVE, AUTO |
| Opening and ending rules | automatic | on | LIVE, AUTO |
| Scene mix, caps, photo and clip limits | automatic | 3.7 | LIVE, AUTO |
| Silent holds | automatic | rare | LIVE, AUTO |
| Mood (`mood`) | automatic | `calm` | AUTO |
| Maps pass, timeline fixes | automatic | off | QA ONLY (prod: unconfirmed) |
| Video language (`language`) | form (EN, ES), prompt words, prompt language | prompt language | LIVE |
| Region and accent | device, prompt words | device region | LIVE, AUTO |
| Number style | automatic by language | n/a | LIVE, AUTO |
| Fixed scene words translated | automatic | English | QA ONLY (prod: unconfirmed) |
| Name respelling for the voice | automatic | on | LIVE, AUTO |
| Characters in different languages | prompt words plus Cartoon selected | off | LIVE, EXPERIMENTAL |
| Per-character language, translation on/off (`cast`, `translation`) | form/API | auto | accepted but not applied |
| Platform guides, always-on guides | none | not used | OFF |
| Script writer effort | server | medium (production), high (QA) | AUTO |
| First-video check | automatic | on in production | LIVE |

## Combinations: what wins

1. Safety and the fixed writing rules beat everything, including your answers and pasted instructions.
2. A form choice beats words: look, colour theme, language, music, captions, length, format.
3. Length: a picked length beats length words. With Auto: an explicit number beats "short" / "long" words; both "short" and "long" words together cancel out.
4. Language: form choice, then asking words (the last ask wins), then the prompt's language, then app language, then English. After writing, the script's real language wins over the plan.
5. Look words: "real footage" beats "whiteboard" in the same prompt. News topics cancel a board wish made in words. Cartoon words never switch the look.
6. Web research removes stock clips. Own media with no fact-asking words removes research. "Only use my media" removes research always.
7. Under a minute: no charts, timelines, diagrams, tables, equations or silent holds, whatever you ask.
8. Verbatim document versus length: the length wins; sentences are cut to fit.
9. Facts: what you wrote and what research found may be stated; anything else specific is softened. A number also shown on screen is not checked.
10. Voice: an accent, gender or name asked in the prompt beats the region default; if no such voice exists the closest one speaks.
11. Own photos: the photo story rules replace the opening rule and the fact check; your photos never count against the stock photo ceiling.

## Known gaps in this area

* **The first 600 characters decide too much.** Prompts can be 10,000 characters, but the kind of video and the language guess read only the start. A creator who ends a long prompt with "make it a funny top 5" gets a plain explainer.
* **Length words work only with Auto, and nothing says so.** "Make it 2 minutes" with a picked length is silently overruled. The existing prompt guide tells creators to "write it in the prompt".
* **Most word lists are English and Spanish only**, while nine languages can be made. Length, look, background, news and conversation cues in French or German depend on the model or are not read.
* **Seven languages cannot be picked in the form.** They exist only through the prompt, and the asking rule needs a telling word ("narrated in French"); "a video ... in French" does not count.
* **A pasted script is rewritten without notice.** The only "use my text" route is an attached document in verbatim mode, and even that is cut to fit the length. The prompt guide's answer "Put them in quotes ... shown exactly as written" is true only for on-screen text on a person's own recording, not for narration.
* **Common wishes are read by nothing:** "no music", a music style, "no captions", "no narration", platform names, "vertical". The prompt guide's examples "with upbeat music", "soft music", "45 seconds, vertical" and "warm, calm voice" suggest they work; music follows the script's mood only, shape and length come from the form, and a voice's tone cannot be asked for.
* **Cartoon by words never works**, by design, and per-character languages and the translation switch chosen in the form do not reach the planner.
* **QA does not predict production.** Different writer effort, 9 scenes a minute against 6, and five quality switches that default on for QA only. Production's stored switch values are not in the repository.
* **Web research silently removes all stock video**, and broad words (any year from 2020, "results", "news") can point to it. Two videos on the same topic can look different for a reason the creator cannot see.
* **The fact check is partial:** at most 14 beats (a 5-minute video has 30 or more), nothing that is also on screen, and no videos with own media.
* **A failed script now fails the video** (refund and resume) where the old planner used to step in. This is a new visible outcome for creators.
* **Documentation is behind the code.** The skills, research, short-video, craft and quality-fix documents describe the removed planner; the platform guides they describe are not used. The prompt guide says VideoMK "asks a few short questions" (the code asks one per turn, two at most) and that a recording can be kept "under 60 seconds" (by the length rule a recording-led video takes the recording's own length; unconfirmed whether trimming to a target applies).

## Try it

Not run; expected results from the rules above.

1. Prompt: "Why does ice float? For curious teenagers. End by asking viewers to try the experiment at home." Length 1 minute, look Auto. Expected: an educational explainer that opens on the puzzle, about 130 words in 6 scenes (9 on QA), Wikipedia facts, and a closing call to action because the prompt has one.
2. Prompt: "Top 5 street foods in Mexico City, a 45 second teaser." Length Auto. Expected: Auto resolves to 45 seconds; a short-form list video, 4 scenes, about 89 words, photos and galleries, no chart or map (a map insert only on QA).
3. Prompt: "What are the current visa rules and ticket prices for visiting Japan this year?" Length 2 minutes. Expected: web research is forced by the practical words; the script cites dated facts; no stock video clips, photos instead.
4. Prompt: "Cuéntanos la historia de nuestro viaje a Asturias, sin orden cronológico, empieza por el final." 20 photos attached, length Auto. Expected: a Spanish personal story from the photos with no outside research, about 75 seconds by the Auto formula (20 photos at 3 seconds, divided by 0.85, rounded up), photos not re-sorted by date, music-only opening and ending.
5. Attach a 400-word text file, prompt: "Read it word for word, narrated in French." Length 3 minutes. Expected: verbatim mode from the words, a French video from the asking words; the writer keeps the sentences and cuts them into scenes; if the text does not fit 3 minutes, whole sentences are removed.

Evidence: notes/B_prompt_and_planning.md
