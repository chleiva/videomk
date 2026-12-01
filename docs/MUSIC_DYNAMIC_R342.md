# Dynamic music library, R342 (1 Dec 2026)

Branch `r342-music`. Owner's ask: the soundtracks are slow and sleepy, quiet, and all sound the same; use the music API for a modern, fast, energetic set for the new dynamic mode. Not deployed, not published to any catalogue.

## 1. Audit of the 40 existing tracks (USD 0)

Source: the 40 published tracks (drafts in the owner's `backend/music-draft`, assumed identical to what `publish` uploaded to QA, not compared with the bucket; read only, copied to a scratchpad). Measured offline with `backend/scripts/music_analyze.py` (numpy, scipy, ffmpeg; no new dependency in any Lambda).

**Verdict in numbers**
- **Slow and sleepy: yes.** By the tempo each brief asked for (median 97 bpm): 21 of 40 are under 100 bpm, 16 under 90, only 6 reach 120 bpm or more, one is above 130. By energy: 25 of 40 are energy 1-3 (3 at 1, 11 at 2, 11 at 3), 13 at 4, only 2 at 5. The round-1 and round-2 briefs also told the model "steady and unobtrusive under a narrator, no sudden loud moments, gentle intro, fade-friendly ending, about two minutes": the library was designed to be background wallpaper.
- **Quiet at the source: no.** All 40 files are loud: integrated loudness -11.2 to -13.5 LUFS (median -12.3). The quietness comes from the mix (below), not from the tracks.
- **Quiet in the mix: yes.** `library.level` brings every track to RMS 0.09, then `music_volume` 0.2 (-14 dB) and a side-chain duck (ratio 10) apply. Measured on the invented Spanish clip (`rec_es_test.mp4`, 40 s) with a real library-style track: the music sits **19.9 dB under the voice while the voice speaks and 13.5 dB under it in pauses**, final mix -13.4 LUFS (the whole mix is levelled to -14 LUFS, so the voice stays at the target and the music is what is small). For comparison the edit director's bed is 22 dB under the voice. A bed 20 dB down is felt more than heard, which is right for an explainer and wrong for a dynamic video.
- **"All sound the same": partly.** On the 7 features measured (tempo, brightness, onset density, loudness, dynamic range, pulse clarity, low-end share) the old tracks are not clones: mean pairwise distance 1.40 (z units), 22% of pairs closer than 1.0. But they cluster in one region: median spectral centroid 1230 Hz (dull, soft timbres: pads, piano, strings, felt drums), median 97 bpm, 14 of 40 at energy 1-2. Feature distance cannot hear melody or genre, so the plain reading is: the library has variety of mood inside a narrow band of "calm warm acoustic and ambient", and nothing in it is modern pop-electronic, house, trap, future bass or drum and bass. That fits the owner's ear.
- Tempo caveat: the automatic tempo estimate is unreliable for beatless or half-time music (pads and piano come out at double speed, 9 of 40 differ from the brief by about an octave; 26 of 40 agree within 6%). The table shows both; the statistics above use the brief tempo.

Old tracks (sorted by brief bpm). `measured*` = automatic estimate, often an octave or 3:2 off for slow and beatless tracks.

| id | s | energy | brief bpm | measured* | centroid Hz | onsets/s | LUFS | dyn range dB |
|---|---|---|---|---|---|---|---|---|
| meditative-drone | 118 | 1 | 50 | 121 | 1051 | 9.26 | -11.8 | 12.5 |
| cinematic-rise | 118 | 3 | 60 | 120 | 841 | 8.4 | -12.5 | 6.5 |
| calm-pad-dawn | 120 | 1 | 62 | 124 | 651 | 8.33 | -11.9 | 14.3 |
| history-solemn | 117 | 2 | 64 | 117 | 961 | 8.78 | -11.7 | 10.0 |
| dreamy-bells | 114 | 1 | 66 | 136 | 1328 | 7.19 | -11.4 | 8.1 |
| mystery-night | 118 | 2 | 68 | 134 | 537 | 4.1 | -12.7 | 22.6 |
| nature-strings | 112 | 2 | 70 | 121 | 1035 | 7.29 | -11.2 | 14.1 |
| noir-slow-jazz | 120 | 2 | 70 | 70 | 998 | 4.83 | -12.0 | 14.8 |
| soft-piano-memory | 118 | 2 | 72 | 148 | 859 | 6.6 | -11.8 | 9.6 |
| hopeful-ambient-piano | 147 | 2 | 74 | 150 | 985 | 6.55 | -11.6 | 17.8 |
| documentary-wonder | 109 | 2 | 76 | 152 | 1189 | 5.98 | -11.9 | 11.9 |
| lofi-evening | 126 | 2 | 78 | 78 | 1148 | 2.67 | -13.3 | 13.0 |
| east-asian-serene | 117 | 2 | 80 | 82 | 1186 | 6.37 | -11.6 | 13.1 |
| jazz-cafe | 120 | 2 | 84 | 83 | 975 | 2.87 | -12.8 | 7.8 |
| space-synth-wonder | 117 | 3 | 84 | 110 | 1062 | 7.18 | -12.4 | 10.5 |
| acoustic-warm | 115 | 3 | 88 | 88 | 1240 | 3.14 | -12.2 | 9.6 |
| deep-focus-electronic | 119 | 2 | 90 | 90 | 939 | 3.56 | -13.4 | 8.7 |
| boom-bap-beat | 117 | 4 | 92 | 92 | 1106 | 2.96 | -13.2 | 15.5 |
| mediterranean-sun | 121 | 3 | 92 | 92 | 1281 | 4.25 | -12.2 | 7.9 |
| tense-pulse | 118 | 3 | 96 | 76 | 1181 | 6.02 | -13.5 | 14.5 |
| inspire-build | 122 | 4 | 98 | 120 | 1229 | 5.23 | -12.0 | 11.3 |
| baroque-strings-light | 122 | 3 | 100 | 102 | 1361 | 6.44 | -11.6 | 7.2 |
| bossa-nova-sunny | 120 | 3 | 100 | 105 | 1323 | 5.48 | -12.2 | 6.5 |
| bright-pluck-morning | 119 | 3 | 100 | 104 | 1842 | 3.83 | -12.3 | 10.4 |
| electro-chill | 114 | 3 | 100 | 105 | 991 | 4.05 | -13.0 | 14.0 |
| synthwave-drive | 116 | 4 | 104 | 103 | 1600 | 4.77 | -12.8 | 13.9 |
| uplifting-business | 118 | 3 | 104 | 104 | 1703 | 4.74 | -12.6 | 11.2 |
| funk-groove | 122 | 4 | 108 | 112 | 2070 | 4.62 | -12.1 | 16.5 |
| minimal-tech | 114 | 3 | 108 | 106 | 618 | 2.69 | -13.3 | 15.2 |
| afrobeat-sunny | 117 | 4 | 112 | 110 | 1741 | 3.91 | -13.3 | 11.4 |
| sitcom-quirky | 121 | 4 | 112 | 110 | 1230 | 4.76 | -12.3 | 6.0 |
| travel-folk | 117 | 4 | 112 | 112 | 1462 | 4.85 | -12.0 | 9.1 |
| indie-pop-sunshine | 120 | 4 | 116 | 78 | 1930 | 5.76 | -12.5 | 4.1 |
| playful-kids | 122 | 4 | 118 | 120 | 1235 | 5.11 | -12.0 | 11.4 |
| newsroom-pulse | 120 | 4 | 120 | 120 | 2017 | 3.59 | -13.4 | 16.2 |
| rock-guitar-light | 115 | 4 | 120 | 120 | 1579 | 3.49 | -12.2 | 15.4 |
| driving-electro-pop | 127 | 5 | 124 | 124 | 2098 | 4.21 | -13.1 | 8.9 |
| chiptune-adventure | 117 | 4 | 126 | 120 | 2029 | 3.92 | -12.5 | 12.2 |
| cinematic-percussive-drive | 144 | 5 | 128 | 123 | 1284 | 6.75 | -13.3 | 13.3 |
| swing-jazz-upbeat | 123 | 4 | 138 | 134 | 1272 | 4.31 | -12.7 | 4.2 |

## 2. New briefs (22)

Written in `scripts/music_library.py` (`DYNAMIC`, `list --set dynamic`). Common brief (replaces the "unobtrusive" one): instrumental, no vocals, no lyrics, no choir, no spoken words, no sound effects, no named artists or songs (licence note in MUSIC.md), mixed loud and punchy, strong transient drums, beat inside two bars, no ambient intro, clean ending on a hit, not a fade. Each brief gives a structure, tempo, key and length.

Lengths: the API (Lyria 3.5, `lyria-3.5`) returns a full song; the length is steered only by the prompt, there is no length parameter. Asking for "about 60 / 45 / 90 seconds" gave 58-70 s tracks in practice (see table 3). Legacy `lyria-3-clip-preview` makes 30 s at USD 0.04 (not used). A video longer than the track loops it on bar lines (section 5c). The existing path (`library.fit`) loops with 3 s equal-power crossfades, which smears the beat; it stays the fallback for tracks without a grid.

| id | bpm | energy | structure | good for | brief |
|---|---|---|---|---|---|
| pop-electro-bounce | 124 | 5 | intro 2 bars, build 8, drop 16, outro | photos, product, montage | Upbeat pop-electronic: bouncy plucked synth hook, claps, four-on-the-floor kick, sidechained chords. Structure: 2-bar intro with hook, 8-bar build with snare roll, 16-bar full drop, short outro. 124 bpm, C major, about 60 seconds. |
| house-peak-hour | 126 | 5 | intro 2 bars, build 8, drop 16, outro | montage, sports, photos | Modern house track: pumping sidechained bass, off-beat open hats, piano stab chords, rising white-noise sweep before the drop. 126 bpm, A minor, 2-bar kick intro, 8-bar build, long drop, about 60 seconds. |
| future-bass-lift | 150 | 5 | intro 2 bars, build 8, drop 16, outro | montage, sports, photos | Future bass instrumental: detuned supersaw chord swells, chopped bright plucks, punchy half-time snare, big wobbling bass drop. 150 bpm (half-time feel), E major, build 8 bars then drop, about 60 seconds. |
| trap-hype-beat | 140 | 5 | intro 2 bars, build 4, drop 12, outro | sports, product, montage | Modern trap instrumental: booming 808 bass, rolling hi-hat triplets, hard snare, dark bell melody, a short beat-drop silence before the drop. 140 bpm (70 half-time), F minor, about 45 seconds. |
| hiphop-street-groove | 96 | 4 | intro 2 bars, verse-groove, hook, outro | speaker, product | Punchy modern hip-hop instrumental: crisp snare, deep bass, chopped keys, vinyl-free clean drums, confident head-nod groove with a bright hook. 96 bpm, G minor, about 60 seconds. |
| dnb-light-rush | 168 | 5 | intro 2 bars, build 4, drop 16, outro | sports, montage | Light liquid drum-and-bass: fast breakbeat, rolling sub bass, bright pads and a catchy plucked hook, 168 bpm, D minor, 8-bar build then drop, about 45 seconds. |
| synthwave-neon-run | 118 | 4 | intro 2 bars, build, drop, outro | product, montage | Upbeat retro-wave: gated snare, pulsing analog bass, shimmering arpeggios, big lead melody, 118 bpm, A minor, driving and nostalgic, drums from bar one, about 60 seconds. |
| disco-funk-strut | 116 | 5 | intro 2 bars, groove, break, final chorus, outro | comedy, photos, speaker | Modern disco-funk: slap and octave bass, wah guitar, tight hi-hat 16ths, strings and bright horn stabs, hand claps, 116 bpm, D minor, joyful and danceable, about 60 seconds. |
| indie-pop-drive | 128 | 4 | intro 2 bars, verse, build, big chorus, outro | photos, speaker, montage | Fast indie-pop instrumental: strummed bright electric guitars, driving live drums with tambourine, bouncy bass, handclaps and glockenspiel hook, 128 bpm, G major, big chorus feel, about 60 seconds. |
| afro-latin-pop | 104 | 4 | intro 2 bars, groove, break, final groove, outro | photos, speaker, comedy | Modern afrobeats and latin pop instrumental: dembow-style pulse with shakers and congas, plucked guitar riff, warm bass and bright marimba accents, 104 bpm, A minor, sunny and rhythmic, about 60 seconds. |
| tech-promo-pulse | 122 | 4 | intro 2 bars, build 8, drop 16, outro | product, speaker | Energetic corporate tech promo: pulsing synth bass, crisp claps, bright arpeggio, rising build and a confident full-band drop with piano chords, 122 bpm, F# minor, polished and optimistic, about 60 seconds. |
| lofi-fast-study | 90 | 3 | intro 2 bars, loop sections, outro | speaker, photos | Upbeat lo-fi hip hop with crisp drums (not sleepy), warm Rhodes chords, bouncy bass and a light jazzy guitar lick, 90 bpm, Eb major, mixed fairly loud with clear snare, about 60 seconds. |
| trailer-build-drop | 130 | 5 | intro 2 bars, build 12, silence 1, drop 12, hit | sports, product, montage | Cinematic trailer build with a drop: pounding taiko and tom hits, riser with pulsing strings, a one-bar silence, then a massive hybrid-orchestral and electronic drop with a heavy kick. 130 bpm, C minor, about 60 seconds. |
| quirky-comedy-bounce | 120 | 4 | intro 2 bars, bounce, break, bounce, outro | comedy, photos | Playful quirky comedic instrumental: pizzicato strings, bouncy tuba and upright bass, xylophone, finger snaps and a cheeky clarinet, with stop-start breaks, 120 bpm, F major, fun and bright, about 45 seconds. |
| folk-pop-stomp | 122 | 4 | intro 2 bars, verse, build, chorus, outro | photos, speaker | Upbeat acoustic folk-pop: fast strummed acoustic guitar, stomp and clap, banjo and mandolin accents, driving kick drum, bright sing-along lead (instrumental), 122 bpm, D major, big final chorus, about 60 seconds. |
| sports-stadium-anthem | 128 | 5 | intro 2 bars, build 4, drop 16, hit | sports, montage | Stadium sports-hype instrumental: stomp-stomp-clap, distorted guitar power chords, big electronic kick, brass stabs and a chant-like synth lead (no vocals), 128 bpm, E minor, relentless, about 45 seconds. |
| viral-montage-snap | 132 | 5 | intro 1 bar, build 4, drop 8, break 1, drop 8 | montage, photos, product | Trendy short-form montage beat: snappy snare, bouncy pitched-up vocal-free chops, glitchy synth stabs, sub bass hits and tight stop-start edits with clear one-beat breaks, 132 bpm, B minor, about 45 seconds. |
| tropical-house-sun | 110 | 4 | intro 2 bars, build, drop, outro | photos, speaker | Tropical house: bright marimba and plucked synth hook, steel-drum colours, soft side-chained pads, a bouncy kick and claps, 110 bpm, G major, sunny and breezy but upbeat, about 60 seconds. |
| rock-garage-energy | 138 | 4 | intro 2 bars, riff, build, final riff, hit | sports, montage, product | Fast energetic garage-rock instrumental: crunchy guitar riff, driving live drums with crash accents, punchy bass, a guitar-lead hook, 138 bpm, A major, about 45 seconds. |
| electro-swing-pop | 124 | 5 | intro 2 bars, A, break, B, outro | comedy, photos, montage | Modern electro-swing: upbeat swing horns and clarinet over a four-on-the-floor electronic beat, walking bass and claps, 124 bpm, F minor, jaunty and danceable, about 60 seconds. |
| uplift-corporate-fast | 126 | 4 | intro 2 bars, 3 build-and-lift cycles, final chorus, outro | speaker, product, photos | Fast uplifting corporate pop: bright piano and plucks, building claps, driving drums with a bright snare, shimmering synth lead and a triumphant final chorus, 126 bpm, D major, about 90 seconds. |
| chill-pop-groove | 100 | 3 | intro 2 bars, groove, lift, outro | speaker, photos | Modern chill-pop instrumental with a clear groove: finger-snap and soft clap backbeat, warm bass, plucked electric guitar, light synth pads, 100 bpm, A major, mixed loud enough for a vlog, about 60 seconds. |

## 3. Generated tracks and measured features

Spend: pricing page (aistudio.google.com/docs/pricing, read 1 Dec 2026): Lyria 3.5 USD 0.08 per song. One track first (pop-electro-bounce: 67 s, 125 bpm against 124 asked, -13.0 LUFS, drums from bar 1: matches), then the other 21 one after the other (no parallel calls, no retries needed, no failure). **22 tracks x USD 0.08 = USD 1.76** (cap 3.00). No speech, Polly or Bedrock calls, no S3 writes, no other AWS use.

| id | s | energy | brief bpm | bpm | tempo check | centroid Hz | onsets/s | LUFS | first drops (s) | grid hit |
|---|---|---|---|---|---|---|---|---|---|---|
| pop-electro-bounce | 67 | 5 | 124 | 125 | ok | 2371 | 4.66 | -13.0 | 39.35, 47.01 | 1.27 |
| house-peak-hour | 67 | 5 | 126 | 130 | ok | 2760 | 5.19 | -13.1 | 28.2, 35.59 | 1.71 |
| future-bass-lift | 67 | 5 | 150 | 150 | ok | 2681 | 5.85 | -12.3 | 12.44, 39.63 | 1.89 |
| trap-hype-beat | 58 | 5 | 140 | 144 | guided | 2251 | 3.74 | -12.8 | 5.43, 12.09, 28.76 | 1.16 |
| hiphop-street-groove | 62 | 4 | 96 | 94 | ok | 2268 | 3.94 | -13.0 | 5.29 | 2.1 |
| dnb-light-rush | 60 | 5 | 168 | 169 | guided | 2761 | 7.0 | -12.3 | 11.61, 22.99 | 1.09 |
| synthwave-neon-run | 70 | 4 | 118 | 115 | ok | 2555 | 6.65 | -12.3 | 17.24 | 1.38 |
| disco-funk-strut | 66 | 5 | 116 | 115 | ok | 2584 | 6.67 | -11.1 | 4.27 | 1.4 |
| indie-pop-drive | 60 | 4 | 128 | 123 | ok | 2732 | 5.5 | -12.1 | 44.41 | 1.63 |
| afro-latin-pop | 62 | 4 | 104 | 106 | ok | 2168 | 4.98 | -12.2 | 4.62 | 1.09 |
| tech-promo-pulse | 65 | 4 | 122 | 120 | ok | 2182 | 5.09 | -12.2 | 7.82, 31.71 | 1.12 |
| lofi-fast-study | 61 | 3 | 90 | 91 | ok | 1787 | 3.96 | -12.5 | 7.95 | 1.75 |
| trailer-build-drop | 67 | 5 | 130 | 140 | guided | 2176 | 5.24 | -13.1 | 6.9, 13.75, 20.61 | 1.61 |
| quirky-comedy-bounce | 70 | 4 | 120 | 126 | ok | 1551 | 4.58 | -12.4 | 5.81, 22.93 | 1.5 |
| folk-pop-stomp | 65 | 4 | 122 | 124 | ok | 2288 | 6.39 | -11.4 | 7.43, 44.08 | 1.14 |
| sports-stadium-anthem | 62 | 5 | 128 | 128 | ok | 2791 | 7.04 | -12.5 | 15.51 | 1.64 |
| viral-montage-snap | 67 | 5 | 132 | 130 | ok | 2928 | 5.35 | -12.5 | 7.8, 35.53, 50.31 | 1.24 |
| tropical-house-sun | 64 | 4 | 110 | 110 | ok | 2772 | 4.61 | -12.6 | 35.78 | 1.22 |
| rock-garage-energy | 74 | 4 | 138 | 136 | ok | 2577 | 8.31 | -11.5 | 4.9 | 1.26 |
| electro-swing-pop | 62 | 5 | 124 | 132 | ok | 2658 | 5.13 | -11.8 | 3.65 | 1.09 |
| uplift-corporate-fast | 95 | 4 | 126 | 125 | ok | 2554 | 5.09 | -11.6 | 23.58, 52.32, 69.56 | 1.37 |
| chill-pop-groove | 66 | 3 | 100 | 102 | ok | 1777 | 3.44 | -12.0 | 9.42 | 1.81 |

Reading: tempo check `ok` = the unconstrained estimate agrees with the brief within 6%. `guided` (trap-hype-beat, dnb-light-rush, trailer-build-drop) = the free estimate lands on 2/3 or half of the brief (swing and half-time ambiguity), so the grid was estimated near the brief tempo; trailer-build-drop came out at 140 against 130 asked. `grid hit` = onset energy on the grid beats divided by the energy between them: median 1.38, 16 of 22 at 1.2 or more; the 6 weak ones (below 1.2: trap-hype-beat, dnb-light-rush, afro-latin-pop, tech-promo-pulse, folk-pop-stomp, electro-swing-pop) are marked `beat_grid: weak` in the catalogue and the dynamic mode should use their beats for gentle zooms only, not hard cuts. Energy was set from the brief and checked by a heuristic (tempo, onsets, brightness, low end): 16 of 22 agree exactly, the other 6 differ by one level (heuristic 4 for pop-electro-bounce where the brief says 5; 5 for synthwave-neon-run, indie-pop-drive and rock-garage-energy where it says 4; 4 for lofi-fast-study and chill-pop-groove where it says 3), so every new track is energy 3-5 and 19 of 22 are 4 or 5.
**Not verified:** vocals. There is no vocal detector here and nobody listened; the prompt forbids them. The listening page is the check. Drops are detected as a bar at least 3 dB louder than the 2 bars before it; trailer and house tracks have clear ones, constant-energy tracks only an occasional one.

Catalogue entries (same fields as before plus `beats`, `downbeats`, `drops`, `lufs`, `bpm`, `brief_bpm`, `tempo_check`, `beat_grid`, `grid_hit`, `good_for`): `docs/music_dynamic_r342_catalog.json` (33 kB; the mp3 files are not in the repo). `engine/library.clean_catalog` now keeps the optional analysis fields and drops malformed ones.

## 4. Old against new (ear-proxy verdict)

| set | n | median bpm | under 100 bpm | 120 bpm or more | centroid Hz | onsets/s | LUFS | dyn range dB | low-end share |
|---|---|---|---|---|---|---|---|---|---|
| old (brief bpm) | 40 | 97 | 21 | 6 | 1230 | 4.8 | -12.3 | 11.4 | 0.24 |
| new | 22 | 125 | 2 | 15 | 2554 | 5.2 | -12.3 | 12.2 | 0.19 |

- **Faster: yes.** Median tempo 97 to 125 bpm; 2 of 22 under 100 bpm (a 94 bpm hip-hop groove and a 91 bpm upbeat lo-fi, wanted on purpose for talking videos) against 21 of 40.
- **Brighter and more modern: yes.** Spectral centroid doubles (1230 to 2554 Hz): hats, claps, synth leads and strummed guitars instead of pads and felt piano.
- **Louder: no difference at the source** (both -12.3 LUFS median). The loudness gain for dynamic videos comes from the mix change, section 5b.
- **More note density: not really** (4.8 vs 5.2 onsets per second; the old number is inflated by reverb tails and arpeggios, so it does not separate the sets).
- **Different from each other: less than hoped.** Inside the new set the mean pair distance is 0.99 (old set 1.40) and 56% of pairs are closer than 1.0, because I deliberately packed it into the fast, bright region. 9 of 22 new tracks have an old neighbour as close as the typical old-to-old nearest neighbour (chiptune-adventure, funk-groove, afrobeat-sunny, travel-folk, rock-guitar-light, bright-pluck-morning: the fast tail of the old library), so the real gain is in the other 13. These features cannot hear genre; by brief the new set spans pop-electro, house, future bass, trap, hip-hop, drum and bass, synthwave, disco-funk, indie pop, afro-latin, tech promo, lo-fi, trailer, comedy, folk-pop, stadium, montage, tropical house, garage rock, electro swing, corporate and chill pop. Whether they really differ is for the owner's ear on the listening page, and a model can still return two similar-sounding tracks for different briefs.

## 5. What is wired (code, tests; nothing deployed)

All in `backend/lambdas/engine/music_pick.py` (numpy only) unless noted.
a. **Selection** `music_for(mode, mood, duration_s, seed, tracks, recent=())`. Dynamic: energy 4 or more and bpm 100 or more (tracks with a beat grid preferred), ordered by: not among the last 6 used (`RECENT_N`), mood or `good_for` tag match, a track that needs at most 3 loops for this length, then a seeded hash of video id and track id (deterministic, spread over the whole set: 30 video ids gave 17 distinct tracks, no repeat within 6). Other modes: energy 3 or less, only as a fallback; **the planner's own choice still wins in calm mode**, nothing changes there. `apply_to_plan(plan, mode, seed, tracks, ...)` sets `plan["music"] = {track, grid}` for dynamic (keeps an energetic planner choice, replaces a calm one) and does nothing for calm. `pick_sequence` is the helper the tests use. Open: the "last N used" list must come from somewhere (a plans-table or Videos query); the function takes it as an argument and nothing persists it yet.
b. **Mix level** `music_volume_for(mode)`: calm 0.2 (unchanged), dynamic 0.5; `pipeline.make_audio` now takes `music_volume=None` meaning "by mode" (`timeline["motion_style"]` or `["mode"]`), same side-chain duck, same final -14 LUFS levelling. Measured (invented 40 s Spanish clip, pop-electro-bounce, voice levelled as the pipeline does; speech-to-music during speech / music in pauses relative to the speech):

| music_volume | music under the voice while it speaks | music in pauses | final mix |
|---|---|---|---|
| 0.2 (today) | 19.9 dB | -13.5 dB | -13.4 LUFS |
| 0.35 | 16.0 dB | -8.7 dB | -13.5 LUFS |
| **0.5 (dynamic)** | **13.2 dB** | **-5.6 dB** | -13.5 LUFS |
| 0.7 | 10.4 dB | -2.6 dB | -13.6 LUFS |

0.5 keeps the voice about 13 dB above the music while it speaks (the music is clearly audible, speech stays on top; below 10 dB I would worry about intelligibility for non-native listeners) and brings the music to within 6 dB of the voice in pauses. This is a measurement, not an ear test: the owner should confirm on a real dynamic video. The -14 LUFS target holds at every level.
c. **Looping on the beat grid** `loop_layout(track, duration_s)` + `render_layout(samples, layout, duration_s)`: the track plays once (intro heard once), then the loop section repeats from the first bar line to the last bar line that leaves 80 ms of audio after it, so every pass is a whole number of bars and joins sit on bar lines with an 80 ms equal-power overlap. A track long enough plays straight. No grid: `grid: False`, caller falls back to `library.fit`. `music.resolve` carries a segment `grid`, `music.render` uses it. Real check: house-peak-hour (68 s) looped to 150 s: grid hit ratio on the output 1.95 (the beats stay on the grid across the joins).
d. **Beat times in output seconds** `beat_times(track, duration_s, offset_s)` returns `beats` and `downbeats` of the track as it plays in the video (loops and offset included); `snap_to_beat(t, beats, max_shift_s)` for cuts and zooms.
e. `scripts/music_library.py`: `list --set dynamic`, `generate` (per-brief common text, `MUSIC_DRAFT` env var for the draft folder), new `analyze` (writes beats, downbeats, drops, lufs, bpm and energy check into the draft catalogue), `publish --merge` (additive: keeps every live track, replaces only the ids published). Without `--merge` publish still REPLACES the catalogue by the draft's tracks.
f. Planner prompt: `library.prompt_list` lists every catalogue track, so once the 22 are published the calm planner will see them too (fine; they carry honest descriptions and tags).

Tests: `backend/tests/test_music_dynamic_r342.py`, 13 tests (selection by energy and bpm, determinism and spread, last-N avoidance, mood tags, calm unchanged, loop joins on bar lines with an even grid, rendered impulses within 4 ms of the grid and no click at the joins, long and gridless tracks, beat times and snapping, resolve and render with a grid, catalogue field cleaning, music level by mode, and a real ffmpeg mix of synthetic speech and music at the calm and dynamic levels). Pre-existing failure, not from this work: `test_music_images.py::test_the_planner_passes_the_rate_to_the_model_and_enforces_it_on_the_answer` fails identically on a clean tree.

## 6. Publish plan (not done)

I did not publish. `publish` writes the shared QA bucket and its catalogue file that the live QA planner reads, which would change the music of every QA video at once; the owner said to publish himself, and without `--merge` it would also replace the existing 40 tracks. To publish, from `backend/` with the drafts in place (the 22 mp3 files, analysed catalogue, and `GEMINI_API_KEY` not needed):
```
MUSIC_DRAFT=<folder with the 22 mp3 files and catalog.json> python scripts/music_library.py publish --profile qa --merge
```
`--merge` is additive. The drafts are in the scratchpad (`.../scratchpad/r342/draft`, 34 MB, not in the repo); delete tracks you dislike from that folder before publishing. Production: same command with the production profile, after the dynamic mode ships. Licence and SynthID notes in MUSIC.md section "The curated library" apply unchanged.

## 7. Open decisions
1. Listen to the page and cut the tracks you do not like (vocals, sameness, too sleepy). Regenerating one costs USD 0.08.
2. Dynamic music level 0.5 (13 dB under the voice): confirm by ear on a real video.
3. Where the "last 6 tracks used" list lives (the function takes it as input).
4. Weak-grid tracks (6 of 22): use only for soft zooms, or regenerate with a clearer pulse.
5. 22 tracks of 45-90 s: for a 3-minute dynamic video one track loops 2-3 times; a mid-video track change (the existing `changes`) works with grids too (not tested end to end).
6. The tempo estimate is automatic; three tracks are tempo-ambiguous (see section 3).
