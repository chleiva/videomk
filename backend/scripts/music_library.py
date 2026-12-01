#!/usr/bin/env python3
"""Build the curated background-music library with Google's Lyria 3.5 (Gemini API): generate, listen, approve, publish.

  pip install google-genai                      # once (the script imports it only when generating)
  export GEMINI_API_KEY=...                     # or GEMINI_API_KEY=... in the repo's .env (create it at https://aistudio.google.com/apikey; Lyria needs a paid tier)
  python scripts/music_library.py list                              # the 24 briefs
  python scripts/music_library.py generate [--only id,id] [--budget 3.00]   # about $0.08 per track; writes drafts to ./music-draft/
  (listen to music-draft/*.mp3; delete or regenerate the ones you do not like, edit descriptions in music-draft/catalog.json)
  python scripts/music_library.py publish --profile qa [--only id,id]       # uploads the approved tracks and the catalogue to s3://<assets bucket>/music/

The catalogue's `description` is what the planner reads to choose a track, so it says what to EXPECT (mood, instruments, energy, what it suits). Edit it freely.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

COST_PER_TRACK = 0.08          # Lyria 3.5, per song, from the pricing page (check it before a big run)
MODEL = "lyria-3.5"
COMMON = ("Instrumental background music for an explainer video. No vocals, no lyrics, no spoken words, no sound effects. Steady and unobtrusive under a narrator's voice: "
          "no sudden loud moments, no abrupt endings, a gentle intro and a fade-friendly ending. About two minutes. ")

# id, title, mood tags, energy 1-5, bpm, key, brief (what to make), description (what the planner reads: what to expect and what it suits)
BRIEFS = [
    ("calm-pad-dawn", "Calm pad, dawn", ["calm", "reflective"], 1, 62, "A minor", "Slow weightless ambient synth pads with a few soft bell notes, 62 bpm, A minor, spacious reverb, no drums.",
     "Slow, weightless ambient pads with a few soft bell notes, no drums. Very quiet and spacious: science, nature, meditation, long explanations."),
    ("soft-piano-memory", "Soft piano, memory", ["emotional", "thoughtful"], 2, 72, "C major", "Gentle felt piano arpeggios over a warm string pad, 72 bpm, C major, tender and nostalgic.",
     "Gentle felt-piano arpeggios over warm strings, tender and a little nostalgic. History, people, personal stories, reflection."),
    ("lofi-evening", "Lo-fi evening", ["relaxed", "modern"], 2, 78, "D dorian", "Mellow lo-fi hip hop with dusty drums, warm Rhodes chords and a soft bass, 78 bpm, relaxed swing.",
     "Mellow lo-fi: dusty drums, warm electric piano, soft bass, relaxed swing. Everyday topics, culture, modern life, study and how-to."),
    ("bright-pluck-morning", "Bright plucks, morning", ["upbeat", "positive"], 3, 100, "G major", "Upbeat bright major-key plucked strings and light claps, 100 bpm, optimistic and clean.",
     "Upbeat, bright plucked strings and light claps, optimistic and clean. Tips, learning, kids, positive news, everyday science."),
    ("cinematic-rise", "Cinematic rise", ["tense", "epic"], 3, 60, "D minor", "Deep drones and slowly building cinematic strings with sparse low hits, 60 bpm, d minor, restrained and spacious, no loud climax.",
     "Deep drones and slowly building strings, sparse low hits, never loud. Documentary, space, mystery, big ideas, stakes."),
    ("tense-pulse", "Tense pulse", ["tense", "urgent"], 3, 96, "E minor", "Dark pulsing synth bass, ticking hi-hats and low strings, 96 bpm, e minor, suspenseful but restrained.",
     "Dark pulsing bass with ticking hats and low strings, suspenseful but restrained. News, risk, finance, problems, thrillers."),
    ("acoustic-warm", "Acoustic warm", ["warm", "human"], 3, 88, "D major", "Warm fingerpicked and strummed acoustic guitar with a light shaker groove and soft upright bass, 88 bpm, D major, friendly.",
     "Warm strummed and fingerpicked acoustic guitar, light shaker, soft bass. Travel, food, family, nature, human stories."),
    ("minimal-tech", "Minimal tech", ["clean", "modern"], 3, 108, "F minor", "Clean minimal electronic music: sparse bell-like arpeggios, a soft steady kick and subtle sub bass, 108 bpm, f minor.",
     "Clean, minimal electronic: sparse bell-like arpeggios, soft steady kick. Technology, software, data, engineering."),
    ("uplifting-business", "Uplifting business", ["uplifting", "motivating"], 3, 104, "C major", "Uplifting corporate pop instrumental with bright piano, plucks, handclaps and a steady beat, 104 bpm, C major, builds gently.",
     "Uplifting and steady: bright piano, plucks, handclaps, gentle build. Business, progress, achievements, product stories."),
    ("dreamy-bells", "Dreamy bells", ["wonder", "gentle"], 1, 66, "F major", "Music-box bells and celesta over airy pads, 66 bpm, F major, magical and gentle, no drums.",
     "Music-box bells and celesta over airy pads, magical and gentle, no drums. Wonder, space, childhood, fairy-tale stories."),
    ("nature-strings", "Nature strings", ["calm", "organic"], 2, 70, "E major", "Calm organic chamber strings with soft flute and harp, 70 bpm, e major, open and breathing like a landscape.",
     "Calm chamber strings with flute and harp, open like a landscape. Nature, wildlife, geography, travel scenery."),
    ("travel-folk", "Travel folk", ["adventurous", "warm"], 4, 112, "A major", "Light upbeat folk instrumental with acoustic guitar, mandolin, soft stomp and clap rhythm, 112 bpm, A major, adventurous and sunny.",
     "Sunny upbeat folk: acoustic guitar, mandolin, soft stomp and clap. Travel, adventure, cultures, road trips."),
    ("mediterranean-sun", "Mediterranean sun", ["warm", "romantic"], 3, 92, "E minor", "Warm Mediterranean instrumental with nylon-string guitar, soft hand percussion and a light accordion, 92 bpm, e minor, sunlit.",
     "Sunlit nylon-string guitar with soft hand percussion and a touch of accordion. Southern Europe, food, cities, holidays."),
    ("jazz-cafe", "Jazz cafe", ["relaxed", "sophisticated"], 2, 84, "Bb major", "Soft late-night jazz trio instrumental: brushed drums, upright bass and gentle piano, 84 bpm, Bb major, unhurried.",
     "Late-night jazz trio: brushed drums, upright bass, gentle piano, unhurried. Culture, design, food, city life, interviews."),
    ("documentary-wonder", "Documentary wonder", ["curious", "uplifting"], 2, 76, "G major", "Gentle documentary underscore with warm strings, soft piano and light percussion, 76 bpm, G major, curious and wide-eyed.",
     "Gentle documentary underscore: warm strings, soft piano, light percussion, curious and wide-eyed. Science and discovery explainers."),
    ("history-solemn", "History, solemn", ["serious", "reflective"], 2, 64, "D minor", "Solemn reflective underscore with low cello, soft piano and distant pads, 64 bpm, d minor, dignified, no drums.",
     "Solemn and dignified: low cello, soft piano, distant pads, no drums. History, war and memory, serious subjects."),
    ("inspire-build", "Inspire, building", ["inspiring", "hopeful"], 4, 98, "E major", "Inspirational instrumental that builds slowly from piano to light strings and soft drums, 98 bpm, E major, hopeful, never bombastic.",
     "Hopeful, slowly building from piano to strings and soft drums, never bombastic. Success stories, motivation, the takeaway of a talk."),
    ("playful-kids", "Playful", ["playful", "light"], 4, 118, "C major", "Playful light instrumental with pizzicato strings, xylophone and a bouncy bass, 118 bpm, C major, cheerful and whimsical.",
     "Cheerful and whimsical: pizzicato strings, xylophone, bouncy bass. Kids, fun facts, light-hearted explainers."),
    ("mystery-night", "Mystery, night", ["mysterious", "dark"], 2, 68, "C# minor", "Mysterious night underscore: muted piano, soft low synth drone, subtle textures, 68 bpm, c sharp minor, creeping but quiet.",
     "Quiet, creeping mystery: muted piano, low drone, subtle textures. Unsolved questions, the unknown, true-crime-style explainers."),
    ("electro-chill", "Electro chill", ["chill", "modern"], 3, 100, "A minor", "Chilled electronic instrumental with warm synth chords, soft side-chained pads and a light beat, 100 bpm, a minor, smooth.",
     "Smooth chilled electronic: warm synth chords, soft pads, light beat. Technology, startups, modern culture."),
    ("hopeful-ambient-piano", "Hopeful ambient piano", ["hopeful", "calm"], 2, 74, "Eb major", "Ambient piano with a slowly evolving string pad and soft reverb tails, 74 bpm, Eb major, hopeful and open.",
     "Hopeful ambient piano over a slow string pad. Health, wellbeing, the future, positive closing moments."),
    ("meditative-drone", "Meditative drone", ["calm", "still"], 1, 50, "C major", "Meditative evolving drone with singing bowls and very soft pads, no rhythm, no melody, slow and still.",
     "Almost still: evolving drone, singing bowls, very soft pads, no rhythm. Silent beats, breathing and mindfulness, minimal narration."),
    # ---- round 2 (2026-11-24): more dynamic and more varied, after the first round turned out calm-heavy (nothing above 118 bpm, no groove- or percussion-led tracks)
    ("driving-electro-pop", "Driving electro pop", ["energetic", "modern"], 5, 124, "F# minor", "Driving modern electro-pop instrumental: four-on-the-floor kick, bright plucked synth arpeggios, side-chained pads and a rolling bass, 124 bpm, f sharp minor, energetic and propulsive but clean and steady, no drops.",
     "Driving four-on-the-floor electro pop with bright synth plucks and rolling bass: propulsive and modern, steady energy. Product launches, innovation, fast-moving tech, countdowns and top-10 lists."),
    ("indie-pop-sunshine", "Indie pop sunshine", ["upbeat", "fresh"], 4, 116, "A major", "Bright indie-pop instrumental: clean jangly electric guitar, handclaps, bouncy bass, glockenspiel accents and live drums, 116 bpm, A major, sunny and fresh.",
     "Bright indie pop: jangly guitar, handclaps, bouncy bass, glockenspiel. Lifestyle, tips and hacks, creators, youth culture, feel-good explainers."),
    ("funk-groove", "Funk groove", ["groovy", "fun"], 4, 108, "E minor", "Tight instrumental funk groove: slap bass, clean wah-wah rhythm guitar, crisp drums and short muted horn stabs, 108 bpm, e minor, groovy but light.",
     "Groovy funk: slap bass, wah guitar, tight drums, light horn stabs. Fun facts, music and culture, design, quirky history, lighter business topics."),
    ("boom-bap-beat", "Boom-bap beat", ["urban", "confident"], 4, 92, "G minor", "Instrumental boom-bap hip hop beat: punchy dusty drums, warm Rhodes chords, deep bass and vinyl crackle, 92 bpm, g minor, confident head-nod groove.",
     "Confident head-nod hip-hop beat: punchy dusty drums, Rhodes, deep bass. Urban culture, money and markets, street history, sneaker and fashion stories."),
    ("synthwave-drive", "Synthwave drive", ["retro", "driving"], 4, 104, "A minor", "Retro synthwave instrumental: gated snare, pulsing analog bass, shimmering arpeggiated synths and warm pads, 104 bpm, a minor, nostalgic and driving.",
     "Retro 80s synthwave: pulsing bass, shimmering arpeggios, gated drums. Tech and gaming history, cars, the 80s and 90s, sci-fi, the future."),
    ("cinematic-percussive-drive", "Cinematic percussive drive", ["epic", "intense"], 5, 128, "C minor", "Intense cinematic hybrid-orchestral instrumental: driving taiko-style percussion, repeating low string ostinato and rising brass textures, 128 bpm, c minor, relentless forward motion, steady level, no huge crescendo.",
     "Driving percussion and a relentless string ostinato: intense, high stakes, steady level. Sports, space race, wars and rivalries, disasters, big battles of ideas."),
    ("rock-guitar-light", "Rock guitar, light", ["energetic", "bold"], 4, 120, "E major", "Light energetic instrumental rock: overdriven but clean-ish electric guitar riff, live drums with a steady backbeat and a driving bass, 120 bpm, E major, bold but not loud.",
     "Light, energetic rock: a clean riff, steady backbeat, driving bass. Sports, startups and challengers, cars, courage and competition."),
    ("bossa-nova-sunny", "Bossa nova, sunny", ["relaxed", "warm"], 3, 100, "D major", "Sunny bossa nova instrumental: nylon-string guitar with the classic syncopated rhythm, soft brushed percussion, upright bass and a little flute, 100 bpm, D major.",
     "Sunny bossa nova: syncopated nylon guitar, brushes, upright bass. Food and drink, Brazil and Latin culture, beaches, easy lifestyle topics."),
    ("afrobeat-sunny", "Afrobeat, sunny", ["rhythmic", "joyful"], 4, 112, "G major", "Joyful instrumental Afrobeat-inspired groove: interlocking clean guitar plucks, layered hand percussion, a rolling bass and bright mallet accents, 112 bpm, G major, steady and warm.",
     "Joyful interlocking guitars and layered percussion with a rolling bass. World cultures, music and dance, markets and cities, celebration, growth."),
    ("swing-jazz-upbeat", "Swing jazz, upbeat", ["jaunty", "nostalgic"], 4, 138, "F major", "Upbeat instrumental swing: walking upright bass, swing drums with brushes, bright piano and a light clarinet, 138 bpm, F major, jaunty and good-humoured.",
     "Jaunty swing with walking bass, clarinet and bright piano. The 1920s to 40s, history with a smile, trivia, cities like New York and Paris, quirky stories."),
    ("baroque-strings-light", "Baroque strings, light", ["elegant", "clever"], 3, 100, "G major", "Elegant light baroque-style instrumental: harpsichord and pizzicato strings with a flowing violin line, 100 bpm, G major, orderly and clever, not heavy.",
     "Elegant harpsichord and strings in a baroque style: orderly and clever. European history, science and mathematics, art, architecture, royalty."),
    ("newsroom-pulse", "Newsroom pulse", ["urgent", "informative"], 4, 120, "D minor", "Modern newsroom instrumental: a steady ticking pulse, low synth bass, punchy staccato strings and crisp percussion, 120 bpm, d minor, urgent but not alarming, consistent level.",
     "A steady ticking pulse, staccato strings and crisp percussion: urgent but not alarming. News roundups, current affairs, politics and economy, explainers about what just happened."),
    ("space-synth-wonder", "Space synth wonder", ["awe", "futuristic"], 3, 84, "B minor", "Futuristic space-themed instrumental: slowly evolving analog synth pads, soft pulsing arpeggios, deep sub bass and a few airy lead notes, 84 bpm, b minor, awe-inspiring and wide.",
     "Evolving synth pads, soft pulsing arpeggios, deep bass: vast and futuristic. Space, physics, artificial intelligence, the far future, science fiction."),
    ("east-asian-serene", "East Asian, serene", ["serene", "elegant"], 2, 80, "D minor", "Serene instrumental with East Asian-inspired colours: plucked zither-style strings, soft bamboo flute, gentle taiko-like low drum touches and warm pads, 80 bpm, pentatonic, d minor, calm and refined.",
     "Plucked zither strings, bamboo flute and warm pads, calm and refined. East Asia, tea, gardens and philosophy, travel in Japan and China, mindful topics."),
    # ---- round 2b: topics the first 37 briefs did not serve (coding and deep focus, comedy, noir mystery, retro gaming)
    ("deep-focus-electronic", "Deep focus electronic", ["focused", "steady"], 2, 90, "A minor", "Minimal deep-focus electronic instrumental: a soft steady pulse, muted warm bass, sparse airy synth textures and a very quiet hi-hat, 90 bpm, a minor, almost no melody, constant and unobtrusive so it never competes with speech.",
     "Steady minimal electronic with almost no melody: it stays out of the way. Coding and programming, software and data tutorials, study, long technical explanations."),
    ("sitcom-quirky", "Sitcom quirky", ["funny", "light"], 4, 112, "F major", "Light comic sitcom-style instrumental: pizzicato strings, clarinet, bouncy upright bass, finger snaps and a muted trombone, 112 bpm, F major, cheeky and good-humoured, steady level.",
     "Cheeky and light: pizzicato, clarinet, bouncy bass, finger snaps. Funny explainers, myths and mistakes, awkward situations, parodies, everyday absurdities."),
    ("noir-slow-jazz", "Noir slow jazz", ["mysterious", "smoky"], 2, 70, "E minor", "Slow smoky noir jazz instrumental: muted trumpet, brushed drums, upright bass and a lonely piano, 70 bpm, e minor, late night and mysterious.",
     "Smoky noir: muted trumpet, brushes, lonely piano. True crime and unsolved cases, detective stories, scandals, dark history of cities."),
    ("chiptune-adventure", "Chiptune adventure", ["playful", "retro"], 4, 126, "C major", "Upbeat chiptune video-game instrumental: 8-bit square and triangle wave melodies, a bouncy bass, light noise drums, 126 bpm, C major, adventurous and nostalgic, no harsh sounds.",
     "8-bit game music: bouncy, nostalgic and adventurous. Video games and their history, retro tech, programming for fun, quests and challenges, playful tech topics."),
]
SPEC = {b[0]: dict(zip(("id", "title", "mood", "energy", "bpm", "key", "brief", "description"), b)) for b in BRIEFS}
# ---- round 3 (R342, 2026-12-01): the DYNAMIC set. The owner found the library slow and sleepy: only 11 of 40 briefs were 110 bpm or more and the briefs asked for "unobtrusive, no sudden loud moments, gentle intro".
# These ask for the opposite: fast, punchy, loud, drums from the first beat, a build and a drop, a clean ending. Fields after the description: good_for tags, structure, target length in seconds.
DYNAMIC_COMMON = ("Instrumental modern background music for a short-form social video. No vocals, no lyrics, no choir, no spoken words, no sound effects, no named artists or songs imitated. "
                  "Mixed loud and punchy like a finished streaming-era release: full-spectrum, strong clear transient drums, tight low end, bright top end, no long ambient intro, no slow fade-in, "
                  "the beat starts within the first two bars. Ends cleanly on a final hit or a short tail, not a long fade. ")
DYNAMIC = [
    ("pop-electro-bounce", "Pop electro bounce", ["upbeat", "bright"], 5, 124, "C major", "Upbeat pop-electronic: bouncy plucked synth hook, claps, four-on-the-floor kick, sidechained chords. Structure: 2-bar intro with hook, 8-bar build with snare roll, 16-bar full drop, short outro. 124 bpm, C major, about 60 seconds.",
     "Bright upbeat pop-electronic with a bouncy synth hook, claps and a four-on-the-floor kick: feel-good, fast and punchy, a build into a full drop. Photo montages, tips and hacks, product reveals, creators.", ["photos", "product", "montage"], "intro 2 bars, build 8, drop 16, outro", 60),
    ("house-peak-hour", "House, peak hour", ["energetic", "club"], 5, 126, "A minor", "Modern house track: pumping sidechained bass, off-beat open hats, piano stab chords, rising white-noise sweep before the drop. 126 bpm, A minor, 2-bar kick intro, 8-bar build, long drop, about 60 seconds.",
     "Modern house: pumping bass, off-beat hats, piano stabs, a riser into a big drop. Travel montages, nightlife and city, fast cuts, hype openers.", ["montage", "sports", "photos"], "intro 2 bars, build 8, drop 16, outro", 60),
    ("future-bass-lift", "Future bass lift", ["euphoric", "bright"], 5, 150, "E major", "Future bass instrumental: detuned supersaw chord swells, chopped bright plucks, punchy half-time snare, big wobbling bass drop. 150 bpm (half-time feel), E major, build 8 bars then drop, about 60 seconds.",
     "Euphoric future bass: supersaw chords, chopped plucks, half-time snare and a big drop. Highlight reels, gaming, celebrations, fast visual transitions.", ["montage", "sports", "photos"], "intro 2 bars, build 8, drop 16, outro", 60),
    ("trap-hype-beat", "Trap hype beat", ["hype", "urban"], 5, 140, "F minor", "Modern trap instrumental: booming 808 bass, rolling hi-hat triplets, hard snare, dark bell melody, a short beat-drop silence before the drop. 140 bpm (70 half-time), F minor, about 45 seconds.",
     "Hard trap beat: 808 bass, rolling hats, dark bell hook, a drop. Sneakers and fashion, sports hype, product teasers, bold statements.", ["sports", "product", "montage"], "intro 2 bars, build 4, drop 12, outro", 45),
    ("hiphop-street-groove", "Hip-hop street groove", ["confident", "urban"], 4, 96, "G minor", "Punchy modern hip-hop instrumental: crisp snare, deep bass, chopped keys, vinyl-free clean drums, confident head-nod groove with a bright hook. 96 bpm, G minor, about 60 seconds.",
     "Confident modern hip-hop groove with crisp snare and deep bass: bold but light enough to talk over. Speaker clips, interviews, culture, money and markets.", ["speaker", "product"], "intro 2 bars, verse-groove, hook, outro", 60),
    ("dnb-light-rush", "Drum and bass, light", ["fast", "kinetic"], 5, 168, "D minor", "Light liquid drum-and-bass: fast breakbeat, rolling sub bass, bright pads and a catchy plucked hook, 168 bpm, D minor, 8-bar build then drop, about 45 seconds.",
     "Fast, kinetic drum and bass with a rolling bass and bright hook. Sports, action, tech speed demos, quick-cut montages.", ["sports", "montage"], "intro 2 bars, build 4, drop 16, outro", 45),
    ("synthwave-neon-run", "Synthwave neon run", ["retro", "driving"], 4, 118, "A minor", "Upbeat retro-wave: gated snare, pulsing analog bass, shimmering arpeggios, big lead melody, 118 bpm, A minor, driving and nostalgic, drums from bar one, about 60 seconds.",
     "Fast retro synthwave with a big lead melody and pulsing bass. Tech and gaming, cars, sci-fi, 80s and 90s nostalgia, the future.", ["product", "montage"], "intro 2 bars, build, drop, outro", 60),
    ("disco-funk-strut", "Disco funk strut", ["groovy", "joyful"], 5, 116, "D minor", "Modern disco-funk: slap and octave bass, wah guitar, tight hi-hat 16ths, strings and bright horn stabs, hand claps, 116 bpm, D minor, joyful and danceable, about 60 seconds.",
     "Joyful disco-funk with slap bass, wah guitar and horn stabs: danceable and fun. Fun facts, fashion, celebrations, lighter business stories.", ["comedy", "photos", "speaker"], "intro 2 bars, groove, break, final chorus, outro", 60),
    ("indie-pop-drive", "Indie pop drive", ["upbeat", "fresh"], 4, 128, "G major", "Fast indie-pop instrumental: strummed bright electric guitars, driving live drums with tambourine, bouncy bass, handclaps and glockenspiel hook, 128 bpm, G major, big chorus feel, about 60 seconds.",
     "Fast bright indie pop with strummed guitars, tambourine and a glockenspiel hook. Lifestyle, travel, creators, feel-good stories.", ["photos", "speaker", "montage"], "intro 2 bars, verse, build, big chorus, outro", 60),
    ("afro-latin-pop", "Afro-latin pop", ["rhythmic", "joyful"], 4, 104, "A minor", "Modern afrobeats and latin pop instrumental: dembow-style pulse with shakers and congas, plucked guitar riff, warm bass and bright marimba accents, 104 bpm, A minor, sunny and rhythmic, about 60 seconds.",
     "Sunny afro-latin pop with shakers, congas and a plucked guitar riff. World cultures, food, beaches, dance, celebrations, Spanish-speaking audiences.", ["photos", "speaker", "comedy"], "intro 2 bars, groove, break, final groove, outro", 60),
    ("tech-promo-pulse", "Tech promo pulse", ["modern", "confident"], 4, 122, "F# minor", "Energetic corporate tech promo: pulsing synth bass, crisp claps, bright arpeggio, rising build and a confident full-band drop with piano chords, 122 bpm, F# minor, polished and optimistic, about 60 seconds.",
     "Polished tech promo: pulsing bass, crisp claps, bright arpeggio and a confident drop. Product launches, software, startups, data stories.", ["product", "speaker"], "intro 2 bars, build 8, drop 16, outro", 60),
    ("lofi-fast-study", "Lo-fi, upbeat", ["chill", "bouncy"], 3, 90, "Eb major", "Upbeat lo-fi hip hop with crisp drums (not sleepy), warm Rhodes chords, bouncy bass and a light jazzy guitar lick, 90 bpm, Eb major, mixed fairly loud with clear snare, about 60 seconds.",
     "Bouncy lo-fi with crisp drums and warm Rhodes: relaxed but awake, not sleepy. Tutorials, speaker clips, everyday topics.", ["speaker", "photos"], "intro 2 bars, loop sections, outro", 60),
    ("trailer-build-drop", "Trailer build and drop", ["epic", "intense"], 5, 130, "C minor", "Cinematic trailer build with a drop: pounding taiko and tom hits, riser with pulsing strings, a one-bar silence, then a massive hybrid-orchestral and electronic drop with a heavy kick. 130 bpm, C minor, about 60 seconds.",
     "Trailer-style build with a big drop: taiko, riser, a breath of silence, then a heavy hybrid drop. Reveals, openers, dramatic announcements, sports finals.", ["sports", "product", "montage"], "intro 2 bars, build 12, silence 1, drop 12, hit", 60),
    ("quirky-comedy-bounce", "Quirky comedy bounce", ["funny", "playful"], 4, 120, "F major", "Playful quirky comedic instrumental: pizzicato strings, bouncy tuba and upright bass, xylophone, finger snaps and a cheeky clarinet, with stop-start breaks, 120 bpm, F major, fun and bright, about 45 seconds.",
     "Cheeky quirky bounce with pizzicato, xylophone, tuba and stop-start breaks. Comedy, myths and mistakes, parodies, light fun facts.", ["comedy", "photos"], "intro 2 bars, bounce, break, bounce, outro", 45),
    ("folk-pop-stomp", "Folk-pop stomp", ["warm", "uplifting"], 4, 122, "D major", "Upbeat acoustic folk-pop: fast strummed acoustic guitar, stomp and clap, banjo and mandolin accents, driving kick drum, bright sing-along lead (instrumental), 122 bpm, D major, big final chorus, about 60 seconds.",
     "Sunny stomp-and-clap folk-pop with strummed guitars and banjo. Travel, family, nature adventures, community stories.", ["photos", "speaker"], "intro 2 bars, verse, build, chorus, outro", 60),
    ("sports-stadium-anthem", "Sports stadium anthem", ["hype", "bold"], 5, 128, "E minor", "Stadium sports-hype instrumental: stomp-stomp-clap, distorted guitar power chords, big electronic kick, brass stabs and a chant-like synth lead (no vocals), 128 bpm, E minor, relentless, about 45 seconds.",
     "Stadium hype: stomp-clap, power chords, brass stabs and a driving kick. Sports, fitness, competitions, challenge and comeback stories.", ["sports", "montage"], "intro 2 bars, build 4, drop 16, hit", 45),
    ("viral-montage-snap", "Viral montage snap", ["fast", "catchy"], 5, 132, "B minor", "Trendy short-form montage beat: snappy snare, bouncy pitched-up vocal-free chops, glitchy synth stabs, sub bass hits and tight stop-start edits with clear one-beat breaks, 132 bpm, B minor, about 45 seconds.",
     "Snappy trendy montage beat with stop-start breaks and glitchy stabs: made for quick cuts that land on the beat. Transitions, before-and-after, lists, fast photo sequences.", ["montage", "photos", "product"], "intro 1 bar, build 4, drop 8, break 1, drop 8", 45),
    ("tropical-house-sun", "Tropical house sun", ["sunny", "smooth"], 4, 110, "G major", "Tropical house: bright marimba and plucked synth hook, steel-drum colours, soft side-chained pads, a bouncy kick and claps, 110 bpm, G major, sunny and breezy but upbeat, about 60 seconds.",
     "Sunny tropical house with a marimba hook and bouncy kick: breezy but upbeat. Travel, food, summer, lifestyle, vlogs.", ["photos", "speaker"], "intro 2 bars, build, drop, outro", 60),
    ("rock-garage-energy", "Garage rock energy", ["bold", "raw"], 4, 138, "A major", "Fast energetic garage-rock instrumental: crunchy guitar riff, driving live drums with crash accents, punchy bass, a guitar-lead hook, 138 bpm, A major, about 45 seconds.",
     "Fast crunchy garage rock with a driving riff and crashing drums. Startups and challengers, cars, action, courage and competition.", ["sports", "montage", "product"], "intro 2 bars, riff, build, final riff, hit", 45),
    ("electro-swing-pop", "Electro swing pop", ["jaunty", "fun"], 5, 124, "F minor", "Modern electro-swing: upbeat swing horns and clarinet over a four-on-the-floor electronic beat, walking bass and claps, 124 bpm, F minor, jaunty and danceable, about 60 seconds.",
     "Jaunty electro swing: swing horns over a dance beat. History with a smile, trivia, fashion, cities, light comedy.", ["comedy", "photos", "montage"], "intro 2 bars, A, break, B, outro", 60),
    ("uplift-corporate-fast", "Uplifting corporate, fast", ["optimistic", "motivating"], 4, 126, "D major", "Fast uplifting corporate pop: bright piano and plucks, building claps, driving drums with a bright snare, shimmering synth lead and a triumphant final chorus, 126 bpm, D major, about 90 seconds.",
     "Fast, bright and motivating: piano, plucks, claps and a triumphant chorus; works as a longer bed. Business progress, achievements, explainers that need energy for 90 seconds.", ["speaker", "product", "photos"], "intro 2 bars, 3 build-and-lift cycles, final chorus, outro", 90),
    ("chill-pop-groove", "Chill pop groove", ["smooth", "modern"], 3, 100, "A major", "Modern chill-pop instrumental with a clear groove: finger-snap and soft clap backbeat, warm bass, plucked electric guitar, light synth pads, 100 bpm, A major, mixed loud enough for a vlog, about 60 seconds.",
     "Smooth modern chill-pop with a clear snap-and-clap groove: calmer than the rest of this set but still moving. Talking-head and speaker videos, explainers.", ["speaker", "photos"], "intro 2 bars, groove, lift, outro", 60),
]
SPEC.update({d[0]: {**dict(zip(("id", "title", "mood", "energy", "bpm", "key", "brief", "description", "good_for", "structure", "target_s"), d)), "common": DYNAMIC_COMMON, "set": "dynamic"} for d in DYNAMIC})
DRAFT = os.environ.get("MUSIC_DRAFT") or os.path.join(os.getcwd(), "music-draft")   # MUSIC_DRAFT: keep a run's drafts elsewhere (R342 uses the scratchpad)


def load_dotenv_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if key:
        return key
    for d in (os.getcwd(), os.path.join(os.path.dirname(__file__), "..", ".."), os.path.join(os.path.dirname(__file__), "..")):
        p = os.path.join(d, ".env")
        if os.path.isfile(p):
            for line in open(p):
                m = re.match(r"\s*GEMINI_API_KEY\s*=\s*['\"]?([^'\"\s#]+)", line)
                if m:
                    return m.group(1)
    return ""


def duration_of(path: str) -> float:
    from engine import media

    return media.ffprobe_duration(path)


def generate_one(client, spec: dict) -> bytes:
    prompt = f"{spec.get('common', COMMON)}{spec['brief']}"
    try:
        interaction = client.interactions.create(model=MODEL, input=prompt)
    except TypeError:  # an SDK version that takes the request as one object
        interaction = client.interactions.create(request={"model": MODEL, "input": prompt})
    return base64.b64decode(interaction.output_audio.data)


def cmd_list(a) -> None:
    for s in SPEC.values():
        if getattr(a, "set", "") and s.get("set", "calm") != a.set:
            continue
        print(f"{s['id']:24s} energy {s['energy']} {s['bpm']:3d} bpm {s['key']:9s} {s['description'][:78]}")
    print(f"\n{len(SPEC)} briefs in all, about ${len(SPEC) * COST_PER_TRACK:.2f} to generate them all.")


def cmd_generate(a) -> int:
    key = load_dotenv_key()
    if not key:
        print("No GEMINI_API_KEY (environment or .env). Create one at https://aistudio.google.com/apikey and link a paid billing account: Lyria has no free tier.", file=sys.stderr)
        return 2
    try:
        from google import genai
    except ImportError:
        print("pip install google-genai", file=sys.stderr)
        return 2
    client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})   # Lyria 3.5 is served on v1beta
    ids = [i for i in (a.only.split(",") if a.only else SPEC) if i]
    unknown = [i for i in ids if i not in SPEC]
    if unknown:
        print("unknown ids:", unknown, file=sys.stderr)
        return 2
    os.makedirs(DRAFT, exist_ok=True)
    cat_path = os.path.join(DRAFT, "catalog.json")
    catalog = json.load(open(cat_path)) if os.path.isfile(cat_path) else {"version": 1, "tracks": []}
    known = {t["id"]: t for t in catalog["tracks"]}
    spent = 0.0
    for tid in ids:
        out = os.path.join(DRAFT, f"{tid}.mp3")
        if os.path.isfile(out) and not a.force:
            print(f"{tid}: already generated (use --force to make it again)")
            continue
        if spent + COST_PER_TRACK > a.budget:
            print(f"stopping: the next track would pass the ${a.budget:.2f} budget")
            break
        spec = SPEC[tid]
        print(f"{tid}: generating...", flush=True)
        for attempt in (1, 2):
            try:
                audio = generate_one(client, spec)
                break
            except Exception as e:
                print(f"   attempt {attempt} failed: {type(e).__name__}: {str(e)[:200]}")
                audio = b""
                time.sleep(4)
        if not audio:
            continue
        with open(out, "wb") as fh:
            fh.write(audio)
        spent += COST_PER_TRACK
        secs = round(duration_of(out), 1)
        known[tid] = {"id": tid, "title": spec["title"], "description": spec["description"], "mood": spec["mood"], "energy": spec["energy"], "bpm": spec["bpm"], "key": spec["key"], "seconds": secs,
                      "good_for": spec.get("good_for", []), "structure": spec.get("structure", ""), "prompt": spec["brief"], "source": f"Google Lyria 3.5 (Gemini API), generated {time.strftime('%Y-%m-%d')}, SynthID-watermarked"}
        print(f"   {secs:.0f} s -> {out}")
        catalog["tracks"] = [known[k] for k in SPEC if k in known]
        json.dump(catalog, open(cat_path, "w"), indent=1)
    print(f"done. about ${spent:.2f} spent. Listen to {DRAFT}/*.mp3, delete the ones you do not want, then publish.")
    return 0


def energy_from_features(f: dict) -> int:
    """Energy 1-5 from what is measured (tempo, onset density, brightness, loudness range of the pulse), so the brief's energy can be checked: it is a heuristic, not a truth."""
    bpm = f["bpm"] if f["bpm"] >= 85 else f["bpm"] * 2 if f.get("pulse_clarity", 0) > 0.55 and f["bpm"] < 85 else f["bpm"]
    score = 0.35 * min(bpm / 140.0, 1.2) + 0.25 * min(f["onsets_per_s"] / 6.0, 1.2) + 0.25 * min(f["centroid_hz"] / 2200.0, 1.2) + 0.15 * min(f["low_share"] / 0.25, 1.2)
    return int(min(5, max(1, round(1 + score * 4.2 - 0.4))))


def cmd_analyze(a) -> int:
    """Offline: measure each draft track (scripts/music_analyze.py) and write `beats`, `downbeats`, `drops`, `lufs`, `bpm_exact`, `energy_measured` into the draft catalogue."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import music_analyze as ma

    cat_path = os.path.join(DRAFT, "catalog.json")
    catalog = json.load(open(cat_path))
    only = set(a.only.split(",")) if a.only else None
    for t in catalog["tracks"]:
        path = os.path.join(DRAFT, t["id"] + ".mp3")
        if not os.path.isfile(path) or (only and t["id"] not in only):
            continue
        f = ma.analyze(path, hint_bpm=t.get("bpm"))
        t.update(beats=[round(x, 2) for x in f["beats"]], downbeats=[round(x, 2) for x in f["downbeats"]], drops=f["drops"], lufs=f["lufs"], bpm_exact=f["bpm"],
                 bpm_free=f["bpm_free"], energy_measured=energy_from_features(f), centroid_hz=f["centroid_hz"], onsets_per_s=f["onsets_per_s"])
        print(f"{t['id']:26s} {f['bpm']:6.1f} bpm (free {f['bpm_free']:5.1f})  {f['lufs']:6.1f} LUFS  energy brief {t['energy']} measured {t['energy_measured']}  drops {[d['t'] for d in f['drops']]}")
    json.dump(catalog, open(cat_path, "w"), indent=1)
    return 0


def cmd_publish(a) -> int:
    import boto3

    cat_path = os.path.join(DRAFT, "catalog.json")
    if not os.path.isfile(cat_path):
        print("nothing to publish: run generate first", file=sys.stderr)
        return 2
    catalog = json.load(open(cat_path))
    only = set(a.only.split(",")) if a.only else None
    tracks = [t for t in catalog["tracks"] if os.path.isfile(os.path.join(DRAFT, t["id"] + ".mp3")) and (only is None or t["id"] in only)]
    if not tracks:
        print("no approved tracks (a track is approved when its mp3 is still in the draft folder)", file=sys.stderr)
        return 2
    s = boto3.Session(profile_name=a.profile, region_name=a.region)
    bucket = a.bucket or f"videomk-{a.profile}-{s.client('sts').get_caller_identity()['Account']}"
    s3 = s.client("s3")
    for t in tracks:
        s3.upload_file(os.path.join(DRAFT, t["id"] + ".mp3"), bucket, f"music/{t['id']}.mp3", ExtraArgs={"ContentType": "audio/mpeg"})
        print("uploaded", t["id"])
    strip = lambda t: {k: v for k, v in t.items() if k not in ("prompt", "source", "structure")}   # noqa: E731
    merged = [strip(t) for t in tracks]
    if a.merge:   # R342: ADDITIVE publish: keep every track already in the live catalogue, replace only the ids published now (without --merge the catalogue becomes exactly the draft's tracks)
        try:
            live = json.loads(s3.get_object(Bucket=bucket, Key="music/catalog.json")["Body"].read()).get("tracks", [])
        except Exception as e:   # noqa: BLE001
            print("cannot read the live catalogue, nothing published:", type(e).__name__, file=sys.stderr)
            return 2
        new_ids = {t["id"] for t in merged}
        merged = [t for t in live if t.get("id") not in new_ids] + merged
    public = {"version": 1, "tracks": merged}   # the planner never needs the prompt or provenance
    s3.put_object(Bucket=bucket, Key="music/catalog.json", Body=json.dumps(public, indent=1).encode(), ContentType="application/json")
    json.dump({"version": 1, "tracks": tracks}, open(os.path.join(DRAFT, "published.json"), "w"), indent=1)   # the full record, with prompts and provenance, stays with you
    print(f"published {len(tracks)} tracks ({len(merged)} in the catalogue) to s3://{bucket}/music/")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").add_argument("--set", default="", help="calm or dynamic")
    g = sub.add_parser("generate")
    g.add_argument("--only", default="")
    g.add_argument("--budget", type=float, default=3.0)
    g.add_argument("--force", action="store_true")
    an = sub.add_parser("analyze")
    an.add_argument("--only", default="")
    p = sub.add_parser("publish")
    p.add_argument("--profile", default="qa")
    p.add_argument("--region", default="eu-west-1")
    p.add_argument("--bucket", default="")
    p.add_argument("--only", default="")
    p.add_argument("--merge", action="store_true", help="add to the live catalogue instead of replacing it")
    a = ap.parse_args()
    return {"list": lambda: cmd_list(a) or 0, "generate": lambda: cmd_generate(a), "analyze": lambda: cmd_analyze(a), "publish": lambda: cmd_publish(a)}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
