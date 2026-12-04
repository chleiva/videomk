# R536: two animation sets, Cartoon and Presenters (phase 1: findings and design, 4 Dec 2026)

Owner feedback (4 Dec 2026, after a cartoon video with the new backgrounds), condensed: "All the other backgrounds are not displayed. Did you delete them? I want TWO types. One for
formal things (office, work, presentation: animated PRESENTERS with office backgrounds). The other is CARTOON animation, for children and other videos: the animated backgrounds and
characters we had before. With AUTO the type follows the request: children, fun, story -> cartoon; a serious or business topic explained by animated characters -> presenters. The
selector shows BOTH as separate types. Find a name for the second one."

Phase 1 is read-only: no live call, no deploy, no knob change, no engine edit. Spend USD 0.00. Evidence: the code on `origin/main` at `4ba6da76`, `git log` of the catalog, three
faceless mock-ups (section 6).

## 1. Answer first

* **Nothing was deleted and nothing old was hidden.** The cartoon catalog had 157 scenes on 30 Nov (`4f4f2727`); it has 183 today. Since then only items were ADDED (the 20 office
  rooms of R437 and the 6 tall drawn places of R458). No item was removed, none was newly retired (`disabled: true` is still only `tall_lighthouse_cliff`, retired before 30 Nov), and
  no `knob`, shape or motion of an old item changed. The only asset deletion since 30 Nov is the face-detection model (`yunet`, R354), which is not a background. The ten cast
  characters are all in `engine/assets/vector_characters/` and in `engine/presenter_policy.CAST`.
* **Why the owner sees none of them:** the Background picker of R485 (`common/stage_background.capabilities` -> `capabilities.looks.backdrop`) lists exactly **Automatic + the five
  business rooms** (`BACKDROPS = office_bright, meeting_glass, home_office_cosy, coworking_loft, studio_neutral`), the same list for every look and every cast. The 157 + 6 cartoon
  places were never offered as tiles: they are reached only through **Automatic**, where the engine searches the catalog by the topic (`engine/art_direction.stand_backdrops`). So
  on a Cartoon video the picker shows five offices and an "Automatic" tile, which reads as "the old backgrounds are gone".
* **A real gap behind the feeling (from the code, not yet seen in a video):** the two worlds are not separated anywhere. The 20 office items are ordinary catalog items with
  `knob: presenter_backdrops_on` (on in QA), so under Automatic a fox on a business topic can be placed in the glass meeting room, and a human presenter on a nature topic can stand in
  a cartoon forest. A chosen office room is forced for any cast (`engine/stage_backdrop.force`). And `art_direction.fill_cast` pairs a single human with Inés (an old cartoon person)
  when a second speaker is needed, because the humans have no partner of their own.

## 2. Inventory of the cartoon world

### 2.1 Characters

| set today | ids | where | can a person pick it | cast by itself (cast = auto) |
|---|---|---|---|---|
| the old ten: six animals | fox, owl (Otto), bear (Bruno), cat (Mika), parrot (Paco), turtle (Tula) | `engine/assets/vector_characters/<id>/`, `engine/presenter_policy.CAST` | yes, look Cartoon (QA and prod) | yes, in children's and fun videos (kids-family, funny-light, or child words), by topic words |
| the old ten: four people | ines (teacher), david (engineer), priya (doctor), mateo (chef) | same | yes | yes, every other topic (topic words, then the kind of video, else Inés) |
| R436 human presenters | amara, elena, daniel, kenji, samuel | same folder; registry `common/presenter_humans.py` | only while knob `presenter_humans_on` (QA on, prod off) | **never** (their topic words can never match) |
| early rig demo (27 Nov) | leo, mia, nora, sam | same folder | no (not in the cast; demo and neck tests only) | no |

### 2.2 Backgrounds (183 catalog items + 3 demo scenes)

| group | count | files | knob | status | proposed set |
|---|---|---|---|---|---|
| original cartoon catalog (abstract, agriculture, city, education, energy, finance, history, home, kids, medicine, nature, science, seasons, space, sport, tech, transport, travel, weather) | 157 | catalog bucket `v/<id>/` (layered SVG, fetched once per container by `common/vector_catalog.fetch_package`) | none | 156 live, 1 retired (`tall_lighthouse_cliff`); 3 have a `rotate` motion and are never a stand (`vector_policy.HELD_BACK_MOTION`) | Cartoon |
| R458 tall drawn places (city street, forest clearing, moon, classroom, harbour quay, mountain village) | 6 | in the code: `engine/assets/tall_backdrops/<id>/` | none | on main, live wherever the engine is deployed | Cartoon |
| R437 presenter rooms (open office, glass meeting room, cosy home office, co-working loft, neutral studio) x 4 shapes | 20 | in the code: `engine/assets/presenter_backdrops/<id>/` | `presenter_backdrops_on` (catalog) and `stage_background_on` (picker) | hidden in prod, visible in QA | Presenters |
| creator's own picture (R485) | - | stored with the video (`cbg_<shape>_<media>`) | `custom_background_on` | off everywhere | Presenters first (later both) |
| demo scenes `forest_path`, `mountain_cabin`, `seaside` | 3 | `engine/assets/vector_scenes/` | - | not in the catalog index (early demo of the scene renderer) | none |
| drawn floors (meadow `stand_zone.PROC_ID`, beach `stand_zone.BEACH_ID`) | 2 | drawn by code | - | live: the fallback when no catalog place holds the cast (CARTOON_GROUND, SEA_BACKDROP_2) | Cartoon |

Every catalog item is listed one by one in the appendix (section 9). Stage geometry: `common/vector_stand_zones.json` (185 zones), `common/vector_stage_plans.json`; search vectors
in `common/vector_catalog_index.json` (Cohere Embed v4).

### 2.3 Knobs and filters

* `presenter_humans_on` (R436): the five humans may be named in `cast`; off = 400 "unknown value", not listed in capabilities.
* `presenter_backdrops_on` (R437): `vector_catalog.load_index` lists an item that carries `knob` only while that knob is on for the run. Off = the catalog exactly as on 30 Nov.
* `stage_background_on` (R485): the Background picker and the request field `backdrop`. Default follows `PLANS_PRESENTER_BACKDROPS_DEFAULT` (QA "1", prod "0").
* `custom_background_on`: "My own picture" (a paid photo review: off).
* Production today: all four off, so production shows no picker and casts only the old ten.

## 3. How the look and the cast are chosen today

* **Tiles.** The apps show Auto / Real / Sketch / Mix / Cartoon. On the wire: `look` = `auto | real | whiteboard | cartoon` (`common/look_choice.LOOKS`); Mix is `real` or
  `whiteboard` plus `ingredients`. `presenters` and `characters` are accepted as old names for `cartoon` (`look_choice.ALIASES`); no current client sends them (checked in web, iOS,
  Android sources). The server label of `cartoon` is "Illustrated" / "Ilustradas"; the new Create screens (Android `v2_tile_cartoon`, iOS CreateV2) show "Cartoon".
* **Cast.** `cast` = `"auto"` or 1 to 3 ids (`look_choice.parse`), cartoon only. Choosing a cast or the board IS choosing Cartoon. The launcher (`sf_launcher.validate_options`)
  accepts the old ten always and a human only while `presenter_humans_on` is on. Capabilities list `looks.cast.members` as one flat list (the humans after the ten while the knob is on).
* **Auto look.** `engine/art_direction._decide`: an explicit look is taken as it is. Under Auto, `candidates` offers only `footage` and (for process-like kinds of video) `whiteboard`;
  one small model call picks among them with a one-sentence reason. **Auto never produces a cartoon** (R319, owner 1 Dec: "Auto never offers a cartoon direction"; R323: cartoon is
  chosen in the form only, never by words), and a last gate turns any cartoon recipe under Auto into footage. So today a "formal topic with animated characters" under Auto becomes
  real footage (or a sketch); the request's words "explained by animated presenters" are not read.
* **Cast = auto inside Cartoon.** `presenter_policy.cast`: a children's or fun video (skill `kids-family` / `funny-light`, or child words) gets an animal by its topic words (else the
  fox; the parrot in Spanish); every other video gets one of the four old people by topic words (doctor, engineer, chef), then by the kind of video, else Inés. Signals: the
  producer's skill ids (already chosen by the request check, no new call) and regex word lists in English and Spanish. Tone and audience are not read here.
* **Backdrop inside Cartoon.** `art_direction.policies` -> `stand_backdrops`: from the catalog items whose stand zone holds this cast in this shape, rank by the topic (Cohere search
  of the request, the director's scene line and neighbouring places: the sea also searches beach and coast); a match of `CREDIBLE` or better wins, else a neutral open place (meadow,
  park), else the drawn floor. A sea topic only stands at water. A chosen `backdrop` (R485) replaces the list with the one room when its stage holds the cast.
* **How the humans got onto office rooms (R437/R484).** Not by a rule. The rooms rank high for business words and are forced when picked in the Background choice; nothing ties
  the humans to the rooms or the old ten to the drawn places.

## 4. The crash the owner hit

Another agent is investigating the failed video "Entrepreneurs explain their formula...". From the selection code only: every function on this path is written not to raise
(`stage_backdrop.force` returns False when the room cannot hold the cast and the art direction's own list stays; `stand_backdrops` never returns empty; `fill_cast` always returns at
least one id; `second_place` returns None when there is one place). A plural business topic ("entrepreneurs explain") is a likely conversation of 2 to 3 characters; if a human was
picked with a forced room, the visible risks are a mixed cast (a human paired with Inés) or one room for both places, not an exception. I did not read logs (no live call); this
note does not duplicate the other agent's work.

## 5. Design: two types, Cartoon and Presenters

### 5.1 Names

| candidate | for | against |
|---|---|---|
| **Presenters** (es **Presentadores**) | short (fits a tile in every language), says what you get: a person who presents; matches the owner's own words ("animated PRESENTERS"), the code (R436 "human presenters") and the cast picker title "Who presents" | the old wire alias `look: presenters` meant cartoon (no client sends it; the contract text must be updated) |
| Animated presenters (es Presentadores animados) | most precise | too long for a tile in de/fi/pl; keep it as the one-line description |
| Presentation (es Presentación) | familiar | collides with decks and slides (`deck-explainer`, "Made from your slides"); people will expect a PowerPoint |
| Office animation (es Animación de oficina) | names the rooms | too narrow (studio, home office, own picture later); sounds like a template |

**Recommendation: tile "Presenters" / "Presentadores"**, description "Animated people explain it: for work, training and serious topics" / "Personas animadas lo explican: para
el trabajo, la formación y temas serios". Keep **"Cartoon" / "Dibujos animados"** with "Fun characters in drawn places: for children, stories and fun" / "Personajes divertidos en
lugares dibujados: para niños, cuentos y diversión" (and align the server label, today "Illustrated"). Other languages: fr Présentateurs / Dessin animé, de Moderatoren / Zeichentrick,
it Presentatori / Cartone animato, pt Apresentadores / Desenho animado, nl Presentatoren / Tekenfilm, pl Prezenterzy / Kreskówka, fi Juontajat / Piirretty, ko 발표자 / 만화,
ja プレゼンター / アニメ (to be checked by the language review of each catalog).

### 5.2 What each set contains

| | Cartoon | Presenters |
|---|---|---|
| characters | the old ten: fox, owl, bear, cat, parrot, turtle, Inés, David, Priya, Mateo | the five humans: Amara, Elena, Daniel, Kenji, Samuel |
| places, Automatic | the 162 drawn catalog places + the drawn meadow and beach floors (the office rooms are excluded) | the five rooms only, chosen by topic (home office for remote work, meeting room for meetings and sales, loft for start-ups, office for teams, studio otherwise) |
| places, picked | Automatic first; then a curated row of about 8 drawn places per shape (forest, harbour/sea, city street, classroom, space/moon, mountain village, farm, castle) with thumbnails | the five rooms; "My own picture" when `custom_background_on` is approved |
| board | the hand-drawn board (as today) | the same board, or the room's own screen |
| Auto cast | today's rule (animals for children and fun, the four people otherwise) | by topic words: business -> Amara, research -> Elena, economy and finance -> Daniel, product and tech -> Kenji, careers and HR -> Samuel; a partner of the same set for 2 to 3 |

Mixing sets in one cast is refused for new clients ("pick characters from one set"). An old client that sends a mixed cast keeps working: the set of the first id decides the places.

### 5.3 Contract (keep old clients working)

* Request: keep `look: "cartoon"` on the wire for both (every engine check keys on it: `LOOK_OF`, `enforce`, `HONOURS`, `BEST_ASPECTS`, iOS `Backdrop.shown`) and add
  **`cast_set`: `"cartoon" | "presenters"`**. Absent (every old app, saved draft, edit and "make another"): derived, in this order: the cast ids (any human -> presenters, any of the
  ten -> cartoon), else **cartoon** (exactly today's behaviour, so calm pins and the owner's liked videos do not move). The new Presenters tile sends `look: cartoon, cast_set:
  presenters`. A cast that contradicts `cast_set` is a 400 with a plain message.
* Capabilities: `looks.look.options` gains `{"id": "presenters", "of": "cartoon", "cast_set": "presenters", ...}` only for clients that send the new client version (or a new list
  `looks.sets`), so an old app never sees a tile it cannot send. `looks.cast.members` gains `"set": "cartoon" | "presenters"` per member plus `looks.cast.sets` (ordered groups).
  `looks.backdrop` gains `by_set: {cartoon: {auto, options[]}, presenters: {auto, options[], custom}}`; the flat `options` stays (the five rooms) for old apps.
* Creative Brief: a field `cast_set` (source `form` when picked, `auto` with the reason when derived). Record line in the delivery record: "Look: Presenters (chosen automatically
  because the topic is business)" / "Look: Cartoon (you chose it)" / "Estilo: Presentadores (elegido automáticamente porque el tema es de negocios)".
* Knob: `animation_sets_on` (off = byte-identical behaviour). Presenters in production also needs `presenter_humans_on`, `presenter_backdrops_on` and `stage_background_on`.

### 5.4 The Auto rule

Two different Autos exist; the owner's wish applies differently to each (question 1):

* **Set Auto** (the request is an animation, the set is not given: an old client's Cartoon with `cast: auto`, or the Auto tile once allowed to animate). Deterministic, no model
  call, never overrides an explicit choice (R519):
  1. Explicit `cast_set`, or cast ids -> that set.
  2. Children: skill `kids-family`, or a children word in the request, or the brief's audience = children -> **Cartoon** (wins over a business topic: "explain money to kids" is
     Cartoon).
  3. Fun or story for children: skill `funny-light`, or story/fairy-tale words -> **Cartoon**.
  4. Work and serious: skills `finance-business`, `product-marketing`, `news-explainer`, `health-wellbeing`, `coding-tutorial`, `platform-linkedin`, `comparison-versus`, or a work
     word -> **Presenters**.
  5. Tie or nothing: the request check's own tone/audience reading (already paid, no new call); still nothing -> Cartoon on the old-client path (today), Presenters on the new Auto path
     only with a positive work signal (else the Auto tile stays real/sketch).
* **Look Auto** (the Auto tile). Today R319/R323: never an animation. The owner's sentence ("a serious topic explained by animated characters -> presenters") needs the words
  "animated characters / presenters / cartoon" to be read again. Recommendation: allow it narrowly: Auto may choose an animation only when the request ASKS for animated
  characters in words (a regex list, 9 languages), then the set rule above decides Cartoon or Presenters. A children's topic alone does not make Auto a cartoon (R319 stays
  for that case).

Word lists (stems, matched case-insensitively at a word start; Polish and Finnish by stem because of their endings; Korean and Japanese use the skill ids and the brief's English
gloss until a native list exists). A data file `common/animation_sets.json`, pinned by a fixture test of 3 prompts per language per set:

| lang | children / fun / story -> Cartoon | work / serious -> Presenters |
|---|---|---|
| en | kid, child, children, toddler, preschool, bedtime, fairy tale, storytime, cartoon, funny, playful | business, company, team, employee, onboarding, training, compliance, sales, marketing, finance, investor, startup, entrepreneur, strategy, meeting, client, customer, report, career, interview, leadership, economy |
| es | niño, niña, infantil, peques, cuento, fábula, dibujos, divertido, gracioso | empresa, negocio, equipo, empleado, incorporación, formación, capacitación, cumplimiento, ventas, finanzas, inversor, emprendedor, estrategia, reunión, cliente, informe, carrera, entrevista, liderazgo, economía |
| fr | enfant, maternelle, conte, dessin animé, amusant, drôle | entreprise, affaires, équipe, salarié, formation, intégration, conformité, ventes, finance, investisseur, entrepreneur, stratégie, réunion, client, rapport, carrière, entretien, économie |
| de | kind, kinder, kita, märchen, gute-nacht, zeichentrick, lustig | unternehmen, firma, geschäft, team, mitarbeiter, schulung, onboarding, compliance, vertrieb, finanzen, investor, gründer, strategie, besprechung, kunde, bericht, karriere, vorstellungsgespräch, wirtschaft |
| it | bambin, bimbi, favola, fiaba, cartone animato, divertente, buffo | azienda, impresa, affari, squadra, dipendent, formazione, conformità, vendite, finanza, investitor, imprenditor, strategia, riunione, client, rapporto, carriera, colloquio, economia |
| pt | criança, infantil, conto, fábula, desenho animado, divertido, engraçado | empresa, negócio, equipe, equipa, funcionário, colaborador, treinamento, formação, conformidade, vendas, finanças, investidor, empreendedor, estratégia, reunião, cliente, relatório, carreira, entrevista, economia |
| nl | kind, kinderen, kleuter, sprookje, verhaaltje, tekenfilm, grappig | bedrijf, zakelijk, team, medewerker, training, onboarding, verkoop, financiën, investeerder, ondernemer, strategie, vergadering, klant, rapport, carrière, sollicitatie, economie |
| pl | dzieci, dzieck, przedszkol, bajk, baśń, kreskówk, zabawn, śmieszn | firm, biznes, zespoł, zespół, pracownik, szkoleni, wdrożeni, sprzedaż, finans, inwestor, przedsiębiorc, strategi, spotkani, klient, raport, karier, rozmow kwalifikacyjn, gospodark |
| fi | lapsi, lapset, lasten, satu, iltasatu, piirretty, hausk | yritys, yrityk, liiketoimin, tiimi, työntekij, koulutus, perehdy, myynti, talous, sijoittaj, yrittäjä, strategia, kokous, asiaka, raportti, ura, työhaastattelu |

Words that ask for an animation at all (only for the narrow Look-Auto rule): en animated, cartoon, characters, presenter, avatar; es animado, dibujos, personajes, presentador; fr
animé, personnages, présentateur; de animiert, Figuren, Moderator; it animato, personaggi, presentatore; pt animado, personagens, apresentador; nl geanimeerd, personages,
presentator; pl animowan, postaci, prezenter; fi animoitu, hahmo, juontaja.

### 5.5 The selector per look (mock-ups in section 6)

* Look step: six tiles (Auto, Real, Sketch, Mix, Cartoon, Presenters), each with an icon and one line; no Experimental chip.
* Cartoon chosen: "Characters" row (Auto + the ten, animals first), Background row (Automatic + curated drawn places). Line: "Automatic: we choose a drawn place that fits the topic."
* Presenters chosen: "Who presents" row (Auto + the five, each with its topic), Background row (Automatic + the five rooms, own picture later). Line: "Your presenter stands in the
  meeting room in every scene."
* Real / Sketch / Mix: unchanged (R485's soft picture behind text scenes stays with the rooms; whiteboard shows none).

### 5.6 Price, migration, effort, risk

* **Credits: no change.** Both sets are the same render path (SVG characters on a stage); no new model, speech or image call. The rooms are JPEG files shipped in the code. The
  own picture keeps its R485 price (one attached picture). The margin report needs no new line; a test pins "same quote for Cartoon and Presenters at equal length".
* **Migration.** Saved drafts, edits, "make another" and templates carry `look: cartoon` and maybe `cast`; with `cast_set` absent they derive the set from the cast (or Cartoon).
  Nothing is rewritten in storage. A draft that saved an office `backdrop` with an animal cast keeps it (explicit choice, R519) but the new picker no longer offers that pair.
* **Effort** (one builder each, after approval):

| part | work | estimate |
|---|---|---|
| server | `cast_set` in look_choice/launcher/brief, capabilities grouping and `by_set`, set rule + word file, `stand_backdrops` filter by set, rooms-by-topic for Presenters, human auto-cast and partners, delivery line, i18n en/es/ko/ja, tests and new calm pins per set | 2 days |
| web | sixth tile, grouped cast rows, backdrop row per set, strings | 1 day |
| iOS | `CreateV2` tile enum (hard-coded today), `Backdrop.shown`, grouped cast, strings; needs a build and review | 1.5 days |
| Android | `LookPicker.kt`, `VideoSettingsSheet.kt`, Experimental list, strings; needs a build | 1.5 days |
| curated cartoon places with thumbnails per shape (optional second step) | pick ~8 per shape that hold 1 to 3 characters, thumbnails from the catalog, `looks.backdrop.by_set.cartoon.options` | 1 day |

* **Risk.** With `animation_sets_on` off nothing changes (prod today: all presenter knobs off). With it on: the cartoon Automatic search loses the 20 office rooms; that can only
  change QA videos whose topic ranked an office first (business topics), which is the intended fix. The calm pins (`calm_golden_*`) run with the presenter knobs at their test
  defaults; each pin is re-run with the knob off (must be byte-identical) and two new pins are added (a fox on a children's topic, Amara on a business topic). The videos the owner
  likes (old ten on drawn places) keep their path: absent `cast_set` = Cartoon, the same search minus the rooms.

## 6. Mock-ups (faceless, rendered locally from HTML, no model)

`docs/animation_sets_r536/1_look_tiles.png` (six tiles, Presenters selected), `2_presenters_selected.png` (the five humans as faceless figures, the four room thumbnails from the
shipped R485 thumbnails), `3_cartoon_selected.png` (animals as faceless shapes, four R458 drawn places from their shipped thumbnails). Built by a throw-away script from
`common/stage_background_thumbs.json` and `engine/assets/tall_backdrops/*/thumb.jpg`; screenshots by headless Chrome at 390 x 844.

## 7. Open questions for the owner (with recommendation)

1. **May the Auto tile make an animated video by itself?** Your rule of 1 Dec (R319/R323) says never. Recommendation: only when the request asks for animated characters in words;
   then the topic picks Cartoon or Presenters. A children's topic alone stays real or sketch.
2. **Name:** "Presenters" / "Presentadores" for the tile (with "Animated people explain it" under it), and "Cartoon" / "Dibujos animados". Recommendation: yes.
3. **Production:** the Presenters tile needs the five humans and the five rooms approved for production (`presenter_humans_on`, `presenter_backdrops_on`, `stage_background_on`).
   Recommendation: build behind `animation_sets_on`, show you two QA videos (one per set, about USD 0.30 to 0.60 of render), then switch production on together.

## 8. Evidence of this phase

* Catalog diff 30 Nov (`4f4f2727`) -> now: removed none, added 26 (20 R437 + 6 R458), retired unchanged (`tall_lighthouse_cliff`), no knob/shape/motion change on an old item.
* `git log --since=2026-11-30 --diff-filter=D` on `engine/assets` and the catalog files: only `engine/assets/yunet/*` (R354).
* Spend: USD 0.00 (no model, speech, render or AWS call).

## 9. Appendix: every catalog item

| category | id | title | shapes | motion | where the files live | knob | status | proposed set |
|---|---|---|---|---|---|---|---|---|
| abstract | `abstract_desert_moon` | Desert moon | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| abstract | `abstract_dunes_minimal` | Minimal dunes | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| abstract | `abstract_misty_lake_minimal` | Minimal misty lake | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| abstract | `abstract_mountain_layers` | Layered mountains | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| abstract | `abstract_waves_geometric` | Geometric waves | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `dairy_farm_barn` | Dairy farm | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `greenhouse_rows` | Greenhouse rows | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `rice_terraces` | Rice terraces | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `tall_sunflower_field` | Sunflower field (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `vineyard_hills` | Vineyard hills | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| agriculture | `wheat_field_tractor` | Wheat field | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `city_skyline_day` | City skyline by day | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `city_skyline_dusk` | City skyline at dusk | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `harbour_boats` | Harbour with boats | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `old_town_street` | Old town street | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `skyscraper_district` | Financial district towers | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `stone_bridge_river` | Stone bridge over river | 16:9 | bob, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `suburb_street_morning` | Suburban street | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| city | `tall_city_street` | City street (vertical) | 9:16 | drift | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| city | `tall_city_tower` | City tower and sky (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `classroom_window_view` | Classroom window view | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `home_garden_backyard` | Backyard garden | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `kitchen_window_garden` | Kitchen window with garden | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `library_interior_view` | Library interior | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `study_desk_window` | Study desk with window | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| education | `tall_classroom` | Classroom (vertical) | 9:16 | - | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| energy | `cooling_tower_steam` | Cooling tower | 16:9 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `desert_solar_plant` | Desert solar plant | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `ev_charging_street` | EV charging street | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `geothermal_steam` | Geothermal plant | 16:9 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `hydro_dam` | Hydroelectric dam | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `offshore_wind_farm` | Offshore wind farm | 16:9 | bob, drift, rotate, wiggle | catalog bucket `v/<id>/` | - | live; not used as a stand (rotate motion held back) | Cartoon |
| energy | `power_lines_sunset` | Power lines at sunset | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| energy | `tall_wind_turbines_vertical` | Wind turbines (vertical) | 9:16 | drift, rotate | catalog bucket `v/<id>/` | - | live; not used as a stand (rotate motion held back) | Cartoon |
| finance | `bank_building` | Classic bank building | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `coin_hills_whimsical` | Coin hills | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `container_port_cranes` | Container port | 16:9 | bob, drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `financial_district_night` | Financial district at night | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `market_square_stalls` | Market square | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `office_tower_dusk` | Office towers at dusk | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `stock_exchange_facade` | Exchange building | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| finance | `tall_skyline_vertical` | Skyline (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `cave_valley_stone_age` | Stone age cave valley | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `dutch_windmill_polder` | Dutch windmill | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `egypt_pyramids_desert` | Pyramids in the desert | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `greek_temple_ruins` | Greek temple ruins | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `japanese_pagoda_garden` | Pagoda garden | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `medieval_castle_hill` | Medieval castle on a hill | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `medieval_village_street` | Medieval village street | 16:9 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `old_harbour_fort` | Harbour fort | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `roman_aqueduct` | Roman aqueduct | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `silk_road_oasis` | Silk road caravan camp | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `tall_castle_tower` | Castle tower (vertical) | 9:16 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| history | `viking_fjord` | Viking ship in a fjord | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `bedroom_window_morning` | Bedroom window | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `campus_quad_autumn` | Campus quad | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `library_entrance_hall` | Library hall | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `living_room_plants` | Living room | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `playground_empty` | Playground | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `school_building_exterior` | School building | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `science_museum_exterior` | Science museum | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| home | `tall_home_garden_vertical` | Home garden (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `candy_hills` | Candy hills | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `cloud_kingdom` | Cloud kingdom | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `forest_cottage_kids` | Forest cottage | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `pirate_cove_island` | Pirate cove | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `rainbow_meadow` | Rainbow meadow | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `snowman_field_kids` | Snowman field | 16:9 | rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `space_playground_kids` | Space playground | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `tall_rainbow_vertical` | Rainbow (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `toy_village` | Toy village | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| kids | `underwater_castle_kids` | Underwater castle | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `dna_lab_window` | Lab window view | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `health_clinic_garden` | Clinic garden | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `hospital_exterior` | Hospital building | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `microscope_lab_bench` | Lab bench with microscope | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `pharmacy_street` | Pharmacy storefront | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `research_lab_dusk` | Research lab at dusk | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `spa_stones_pond` | Wellness pond | 16:9 | drift, rise, twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| medicine | `tall_hospital_tower` | Hospital (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `autumn_forest_path` | Autumn forest path | 16:9 | sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `coast_cliffs` | Sea cliffs and coast | 16:9 | drift, sway, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `desert_canyon` | Desert canyon sunset | 16:9 | sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `flower_meadow` | Flower meadow hills | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `mountain_lake` | Mountain lake at dawn | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `pine_forest_valley` | Pine forest valley | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `river_valley_morning` | River valley at sunrise | 16:9 | sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `savanna_acacia` | African savanna | 16:9 | sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `snowy_peaks_cabin` | Snowy peaks with cabin | 16:9 | rise, sway, twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `tall_forest_clearing` | Forest clearing (vertical) | 9:16 | drift, sway | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| nature | `tall_forest_trail` | Forest trail (vertical) | 9:16 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `tall_lighthouse_cliff` | Lighthouse on a cliff (vertical) | 9:16 | drift, sway, wiggle | catalog bucket `v/<id>/` | - | retired (`disabled: true`) | Cartoon |
| nature | `tropical_beach` | Tropical beach with palms | 16:9 | bob, drift, sway, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| nature | `waterfall_jungle` | Jungle waterfall | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `alien_planet_surface` | Alien planet surface | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `deep_ocean_reef` | Coral reef underwater | 16:9 | bob, drift, sway, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `farmland_patchwork` | Farmland patchwork | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `glacier_arctic` | Arctic glacier | 16:9 | sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `moon_base_surface` | Moon surface and Earth | 16:9 | sway, twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `observatory_night` | Observatory under the stars | 16:9 | sway, twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| science | `tall_moon_surface` | Moon surface (vertical) | 9:16 | - | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| science | `volcano_island` | Volcano island | 16:9 | flicker, rise, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| seasons | `spring_orchard` | Spring orchard | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| seasons | `winter_village` | Winter village | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `galaxy_planets_view` | Planets and galaxy | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `mars_surface_rover` | Mars surface | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `space_station_earth` | Space station over Earth | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `submarine_deep_sea` | Submarine in the deep | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `tall_ocean_lighthouse_night` | Night lighthouse (vertical) | 9:16 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `tall_rocket_vertical` | Rocket launch (vertical) | 9:16 | flicker, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `tall_space_vertical` | Space view (vertical) | 9:16 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| space | `telescope_hill_stars` | Telescope on a hill | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `basketball_court_park` | Outdoor basketball court | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `cycling_road_hills` | Cycling road | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `football_stadium` | Football stadium | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `running_track` | Running track | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `skate_park` | Skate park | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `ski_slope_lifts` | Ski slope | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `swimming_pool` | Swimming pool | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| sport | `tennis_court` | Tennis court | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `circuit_board_city` | Circuit board city | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `data_center_landscape` | Data center landscape | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `factory_skyline` | Factory and industry | 16:9 | drift, rise, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `laboratory_building` | Science laboratory | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `modern_office_exterior` | Modern office building | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `robotics_lab_window` | Robotics lab window | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `rooftop_city_view` | Rooftop city view | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `satellite_dish_field` | Satellite dish field | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `server_corridor` | Server corridor | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `smart_city_day` | Smart city | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `solar_wind_farm` | Solar and wind farm | 16:9 | drift, rotate | catalog bucket `v/<id>/` | - | live; not used as a stand (rotate motion held back) | Cartoon |
| tech | `tall_future_city_vertical` | Future city (vertical) | 9:16 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| tech | `workshop_exterior` | Workshop and garage | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `airport_runway_plane` | Airport runway | 16:9 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `bicycle_lane_city` | City bicycle lane | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `cargo_ship_sea` | Cargo ship at sea | 16:9 | bob, drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `highway_interchange` | Highway interchange | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `railway_station_platform` | Railway station | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `rocket_launch_pad` | Rocket launch pad | 16:9 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `suspension_bridge_traffic` | Suspension bridge | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| transport | `tall_train_viaduct` | Train on a viaduct (vertical) | 9:16 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| travel | `airport_apron_sky` | Airport and planes | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| travel | `camping_lake_night` | Camping by the lake | 16:9 | flicker, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| travel | `road_trip_highway` | Road trip highway | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| travel | `tall_harbour_quay` | Harbour quay (vertical) | 9:16 | bob, drift | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| travel | `tall_mountain_village` | Mountain village (vertical) | 9:16 | drift | code: engine/assets/tall_backdrops/ | - | live | Cartoon |
| travel | `train_through_hills` | Train through the hills | 16:9 | drift, sway | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `autumn_lake_reflection` | Autumn lake | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `canyon_river_rafting` | Canyon river | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `cherry_blossom_temple` | Cherry blossom path | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `iceberg_sea_polar` | Iceberg sea | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `mangrove_coast` | Mangrove coast | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `misty_lake_dawn` | Misty lake at dawn | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `mountain_pass_road` | Mountain pass | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `savanna_sunset_acacia` | Savanna sunset | 16:9 | - | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `snowy_forest_night` | Snowy forest at night | 16:9 | rise, twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `spring_hills_flowers` | Spring hills | 16:9 | drift | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `sunrise_over_ocean` | Sunrise over the ocean | 16:9 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `tall_snow_peak_vertical` | Snow peak (vertical) | 9:16 | drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `tall_sunset_beach_vertical` | Sunset beach (vertical) | 9:16 | bob, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `tall_waterfall_forest` | Waterfall (vertical) | 9:16 | drift, rise | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `thunderstorm_plains` | Storm over plains | 16:9 | twinkle | catalog bucket `v/<id>/` | - | live | Cartoon |
| weather | `tropical_river_jungle` | Tropical river | 16:9 | bob, drift, wiggle | catalog bucket `v/<id>/` | - | live | Cartoon |
| business | `coworking_loft_16x9` | Creative co-working studio (16:9) | 16:9 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `coworking_loft_1x1` | Creative co-working studio (1:1) | 1:1 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `coworking_loft_4x5` | Creative co-working studio (4:5) | 4:5 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `coworking_loft_9x16` | Creative co-working studio (9:16) | 9:16 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `home_office_cosy_16x9` | Cosy home office (16:9) | 16:9 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `home_office_cosy_1x1` | Cosy home office (1:1) | 1:1 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `home_office_cosy_4x5` | Cosy home office (4:5) | 4:5 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `home_office_cosy_9x16` | Cosy home office (9:16) | 9:16 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `meeting_glass_16x9` | Glass meeting room with city skyline (16:9) | 16:9 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `meeting_glass_1x1` | Glass meeting room with city skyline (1:1) | 1:1 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `meeting_glass_4x5` | Glass meeting room with city skyline (4:5) | 4:5 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `meeting_glass_9x16` | Glass meeting room with city skyline (9:16) | 9:16 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `office_bright_16x9` | Bright open office (16:9) | 16:9 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `office_bright_1x1` | Bright open office (1:1) | 1:1 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `office_bright_4x5` | Bright open office (4:5) | 4:5 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `office_bright_9x16` | Bright open office (9:16) | 9:16 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `studio_neutral_16x9` | Minimal neutral studio (16:9) | 16:9 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `studio_neutral_1x1` | Minimal neutral studio (1:1) | 1:1 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `studio_neutral_4x5` | Minimal neutral studio (4:5) | 4:5 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |
| business | `studio_neutral_9x16` | Minimal neutral studio (9:16) | 9:16 | - | code: engine/assets/presenter_backdrops/ | presenter_backdrops_on | hidden unless knob on (QA on, prod off) | Presenters |

