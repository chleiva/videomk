# R427: sourcing v2, more real and correctly licensed pictures for videos with no upload (build log of slices S4, S5 and S6)

Owner order (R422/R424 follow-up, 3 Dec 2026): more real, correctly licensed pictures when the person uploads nothing, with copyright awareness. The design is `docs/MEDIA_SOURCING_FALLBACK_R422.md` (tiers 1 and 3 of the
waterfall); the safety net that exists when sourcing still finds nothing is `docs/MEDIA_INVARIANT_R424.md` (retype, merge, backdrop). Sourcing slices reduce how many scenes need that repair.
Spend: USD 0 live (no model, speech, image or render-service call, no new video). The only network use was a handful of manual GETs to the free public Wikipedia, Wikimedia Commons and Openverse APIs to record fixtures
(S5 section lists them); every test runs on recorded or invented data with no network.

Knobs (runtime, `plans_admin.py config set <knob> true|false`, no deploy; they travel in the request's and the plan's `ai` like the R308 and R424 knobs, so a request or an edit without them runs exactly as before):

| Knob | Default QA | Default prod | What it switches |
|---|---|---|---|
| `sourcing_v2_on` | ON (stage default `PLANS_SOURCING_V2_DEFAULT` in `plans_feature.py`) | OFF | the picture waterfall below; off = today's search, byte for byte |
| `sourcing_allow_by_sa` | OFF | OFF | also CC BY-SA pictures (Openverse and Commons). OFF everywhere pending counsel; read only while `sourcing_v2_on` is on |

## The waterfall (per picture beat, `stock.scout_waterfall`)
1. Our catalog (beat step, unchanged: `catalog_pick.try_catalog`).
2. Wikipedia and Wikimedia Commons by the NAMED thing of the scene (S5, `engine/wiki_media.py`).
3. Public-domain archives for the subjects they know (S6, `engine/archive_media.py`): NASA Image and Video Library, Library of Congress, Smithsonian Open Access; a scene no route is for never touches them.
4. Openverse with relaxed filters and up to three deterministic query variants (S4, `engine/query_rewrite.py`), one variant after the other, the next only when the one before gave nothing the reviewer accepted.
5. The last-resort source (Unsplash, on-frame credit), exactly as before.
6. Nothing verified: the R424 repair (map, merge, backdrop) takes over.
Each group is shown to the existing reviewer (`stock.review_photos`, Haiku vision) on its own, in that order; the first picture the reviewer accepts wins; only the picture it chose is downloaded (nothing nobody looked at is used; a
failing reviewer fails closed). At most 4 reviewer calls per picture (`WATERFALL_MAX_REVIEWS`), the last one kept in reserve for the last-resort source; 5 when an archive group was shown (S6: the archive group has a review of its own on top, so
a routed scene does not lose an Openverse variant). Candidates of every group are kept (40 at most) for the editor's "choose another".

## S4 query rewrite and relaxed Openverse filters
**Rewrite** (`engine/query_rewrite.py`, a pure function, no model): `variants(query, alt, narration)` gives at most three queries, the original first.
Entity detection: a run of capitalised words (joined by "of", "de", ...) in the query and the alt; the narration only confirms. A lone capitalised word that starts a text ("Sandy beach", "Tea garden", "Darjeeling tea") is a name
only when it is never written in lower case anywhere in the three texts and is not a common word, so "Darjeeling" stays and "Sandy" and "Tea" go; years and months are qualifiers, never entities; a run that starts a sentence loses its
leading common word ("Portrait of Adolf Hitler" is "Adolf Hitler", "Ruins of Berlin" is "Berlin").
Variants: (1) the original, (2) the best entity plus up to two qualifiers with adjectives that kill recall dropped (`KILLERS`: tropical, sandy, beautiful, aerial, historic, view, shot, ...) and years dropped, (3) the entity alone
(with the word that follows a lone capital: "Indian army"). With no entity: the content words of the query, then of the alt. Examples (the saved plans): "Indian subcontinent from space" gives `Indian subcontinent space`, `Indian subcontinent`;
"Andaman Islands tropical beach" gives `Andaman Islands beach`, `Andaman Islands`; "Hitler portrait" gives `Adolf Hitler portrait`, `Adolf Hitler`; "1930s dictator speech crowd" gives `dictator speech crowd`, `dictator speaking`.
Every variant tried is written to the S0 trace (`media["search"]["q"]`, up to six now; the legacy search never wrote more than two) with `rewrite {n}`.

**Relaxed Openverse filters** (`assets.search_relaxed`, `stock.openverse_search(..., relaxed=...)`): the licence set is documented in one place (`assets.allowed_licenses`): CC0, PDM, CC BY; CC BY-SA only behind `sourcing_allow_by_sa` (default OFF everywhere
pending counsel); NC, ND and NC-SA are never accepted whatever the knob says (the API filter and a second check on every result). `license_type=commercial` and `mature=false` stay. Removed: the server-side `size=large` and, for
a vertical or square video, `aspect_ratio=wide`; added: `extension=jpg,jpeg,png`. Checked on the result (`relaxed_fits`): long side at least 1400 and short side at least 800 (the old bar was width 1600); a landscape video needs width over height of at least 1.25 (the old bar was 1.3; historic photographs are often 5:4, and at 1.25 a 16:9 frame still shows 70 percent of the height; found while replaying the WW2 fixture), a vertical video takes portrait, square and landscape pictures (0.5 to 2.4) and shows the portrait ones first, a square video 0.75 to 1.8; vector and animated files (svg, gif, tif) never. Each relaxed candidate carries its rights record
(`license_url`, rank A public domain or CC0, B CC BY, S CC BY-SA) into the ledger entry (`stock.ledger_entry`); legacy candidates have none of these fields and their entry is unchanged byte for byte.

**Cost**: query rewrite 0; Openverse calls are free; the reviewer calls are the existing Haiku checks (a fraction of a cent each), at most 4 per picture instead of 1 to 2.

**Tests** `backend/tests/test_sourcing_v2_r427.py` (S4 part): rewrite table and properties (300 random queries: bounded, no repeat, never raises), entity rules, the two saved plans, knob defaults per stage, licence set (nc/nd/sa never),
URL parameters with and without the knob, size and shape table, portrait first, rights record, the waterfall (variant order, no second review for pictures already seen, the last-resort reserve, fail closed, only the chosen picture downloaded,
a failing source never blocks), knob off = legacy call, the beat step passes the frame's shape only with the knob on.

## S5 Wikipedia and Wikimedia Commons by named entity (`engine/wiki_media.py`)
**Route** (`wiki_media.candidates`, called first by `stock.scout_waterfall`): the entities of the scene (`query_rewrite.entities`: capitalised names of the query and the alt; the narration only confirms) -> the Wikipedia ARTICLE each one names (`resolve`)
-> the article's lead image and the Commons files found for the article's title (`files`) -> only files with an allowed machine-readable licence (`classify`). At most 2 entities, 3 lookups, 8 files read and 6 candidates per picture. The candidates go to the same
reviewer as every other source; this module only decides that a picture may be used and is about the named thing, never that it is right (the reviewer stays the gate).

**Entity matching (no look-alikes)**
- A disambiguation page ("USS Missouri", "Mercury") is never an article (`pageprops.disambiguation`).
- A title typed directly is taken (Wikipedia's redirect is an editorial "same thing": "Hitler" is "Adolf Hitler"), except a single word whose article shares nothing with the scene's words: "Stalingrad" redirects to Volgograd, a modern city, which is not the picture of the ruins of 1942.
- A search hit is taken only when its title says the entity (`title_matches`: equals the phrase without its bracket, or holds every word, the scene's year if any, and the phrase is at least half of the title's words; "Paris" never matches "Paris, Texas"), and, among several (the three "USS Missouri"
  ships), only the one whose short description shares the most words with the scene, strictly more than the others; no clear winner means no article ("ambiguous").
- Commons files found by text are kept only when the file's own title or description says every word of the entity ("18th century flora in Indian subcontinent" passes for the subcontinent, "Other place" does not); the lead image is always kept; the scene's other words (space, satellite, attack) only rank the files.
- People: a living person (category "Living people", or a description that says "born" without a death) gets pictures only when the NARRATION names them (full name or surname), only files whose name carries the surname, and the trace records `living=1` (`out=living_blocked` when the narration does not). A private individual has
  no article, so there is nothing to look up. The reviewer keeps rejecting "identifiable private individuals as the main subject".

**Licence and attribution**
- Allowed: CC0, public domain (any `pd*` licence except logos and "ineligible"), CC BY any version and port; CC BY-SA only with `sourcing_allow_by_sa` (OFF everywhere pending counsel). Never NC, ND, GFDL, "fair use", "copyrighted free use" or unknown. A file with any `Restrictions` value (trademarked, personality,
  insignia, `nazi`, ...) or `NonFree` is never used (Commons marks Nazi-era files `Restrictions: nazi`: the Hitler portrait scene gets nothing from Commons and the R424 repair or Openverse takes it). A CC BY file needs a named author (else dropped). JPEG and PNG only (no SVG map, no GIF); the file must live on upload.wikimedia.org with its page on commons.wikimedia.org.
- Stored: the candidate carries `creator` (the Artist field as plain text), `license` (short name), `license_url`, `landing_url` (the Commons file page = the source URL), `attribution` (`"Title" by Author, CC BY 4.0 (licence page), via Wikimedia Commons <file page>`), `rank` (A public domain or CC0, B CC BY, S CC BY-SA) and `entity`.
  The chosen candidate's ledger entry (`stock.ledger_entry`) is stored in the beat's media (`ledger`), flows into the timeline's `ledger` and from there into the video description through the EXISTING path (`assets.credits_block`: "Image credits:" with the attribution and the file page), and the on-frame credit is the existing
  `credit_line` ("Photo: NASA (Public domain)"). The editor's candidate list carries the same fields (`public_meta`).
- NOT done (follow-up, slice S8 of the R422 plan): the "Media sources and rights" screen in the app, the share warning for rank D/E, the Terms clause, takedown and "replace this picture". The rights record is already complete in the ledger so those only read it.

**Etiquette**: the descriptive User-Agent of `netsafe.user_agent()` on every request (the deployment's `HTTP_USER_AGENT` with the owner's contact; Wikimedia asks for a contact, the owner supplies it), ONE request at a time (a lock) with a 0.25 s gap, backoff on 429 and 5xx honouring Retry-After (at most 3 tries, 20 s), reads only, an in-memory cache
(answers an hour, a "nothing" ten minutes: an entity named by three scenes costs one set of calls). A failure of the API is a trace note and an empty list, never an exception and never a lost video. There is no cross-container cache: that needs a table (no new AWS resource was allowed); the per-container cache is what exists.

**Trace** (S0): `src.wiki {calls, ent, out: hit|no_free_file|missing|disambig|lookalike|ambiguous|living_blocked|error, cands, why: the reasons files were dropped, living}`, `src.review.via: wiki|openverse|unsplash`, `q`: every variant tried.

**Fixtures and probes**: `backend/scripts/sourcing_v2_record_r427.py` ran once by hand (the real code with a recording fetch): 44 GETs, 1.5 s apart, no key, to en.wikipedia.org, commons.wikimedia.org and api.openverse.org (plus 3 design probes before it), a 429 from Commons once after about 35 requests (the client's backoff handled it in
production terms; the recorder waited and went on). No image was downloaded: a first attempt at a handful of thumbnails for a visual check got a 429 from upload.wikimedia.org and was not repeated. Recorded: `backend/tests/fixtures/sourcing_v2_r427/http.json.gz` (85 KB).

**Recovery replay** (`backend/scripts/sourcing_v2_replay_r427.py`, offline on the recorded answers; the reviewer is NOT replayed, that is the paid part). A scene is "recovered" when the new routes have at least one picture for the reviewer to look at:

| Fixture | Lost picture scenes | With a Wikipedia/Commons picture | Openverse relaxed only | Recovered | Left to the R424 repair |
|---|---|---|---|---|---|
| Saved "All about india" plan (9:16) | 1 | 1 (the NASA "Indian Subcontinent.jpg", public domain, first of 6) | 0 | 1 of 1 | 0 |
| Reconstructed "Explain WW2" plan (16:9) | 7 | 5 | 1 | 6 of 7 | 1 ("1930s dictator speech crowd": no name, no free picture) |

Per scene (Wikipedia candidates / Openverse relaxed candidates): Warsaw 1939 (2 / 2), Molotov-Ribbentrop (6 / 19), 1930s dictator crowd (0 / 0), Hitler portrait (0 / 13: all Nazi-era Commons files carry `Restrictions: nazi`, the portraits that are free are CC BY-SA 3.0 and need the knob; Openverse has CC0 and CC BY ones), Pearl Harbor (5 / 0), USS Missouri (6 / 1),
Tokyo tribunal (1 / 1). The end-to-end replay of `stock.scout_reviewed` with the knob on and a stand-in reviewer that takes the first picture gives a picture for 7 of the 8 lost scenes (6 from Wikimedia Commons, 1 from Openverse). Honest limits: (a) candidates are not verdicts: the real reviewer will turn some down (the first Pearl Harbor and "Indian subcontinent"
files include modern or off-topic ones; the waterfall then moves on to Openverse and Unsplash and, at the end, the R424 repair), (b) the old search's candidates are an upper bound taken from the same raw answers, they were mostly off-topic (the old reviewer rejected all of them on the owner's video), (c) the fixtures are two videos, one reconstructed.

**Cost**: Wikipedia, Commons and Openverse calls are free; at most 4 reviewer calls per picture (existing Haiku checks) instead of 1 to 2; no new AWS resource; no live model call in this work (USD 0).

**Tests**: `test_sourcing_wiki_r427.py` (licence table, NC/ND/SA/GFDL/restrictions, credit text, bitmap/host/size checks, rights record, ranking, cap, title matching, disambiguation, redirects, look-alikes, living and private people, failures, the polite client, the waterfall with the route), `test_sourcing_replay_r427.py` (the recorded answers: numbers above,
licence invariants on every candidate, end to end), `test_sourcing_v2_r427.py` (S4). Calm pins `test_calm_golden_r341.py` and `test_calm_golden_text_scenes_r424.py` stay green, each in its own process.

## S6 Public-domain archives: NASA, Library of Congress, Smithsonian Open Access (`engine/archive_media.py`)
Same knob (`sourcing_v2_on`, no new one); with it off nothing here runs (the call and the result are byte for byte what they were; the Smithsonian key is not even read). Candidate shape, ledger entry, credit line, rank A and S0 trace are those of S5.
Position: after Wikipedia/Commons (a Commons picture the reviewer takes ends the search first), before Openverse. The archive candidates are ONE group with a reviewer call of its own; the cap of reviewer calls is 4, or 5 when an archive group was shown (so a routed scene keeps its Openverse variants).

**Router** (`route(query, alt)`, pure, deterministic, decided from the QUERY and ALT words only, never the narration): `nasa` for space and science cues (astronaut, satellite, orbit, planets, galaxy, hurricane, "from space", "solar system", aerospace ...; a weak word such as space,
earth, sun, science only in pairs: "open space office" and "down to earth" open nothing); `loc` and `smithsonian` for historical cues (a year before 1990 or a decade, war, treaty, tribunal, named historical people and places: Hitler, Pearl Harbor, Normandy ...); `smithsonian` alone for cultural and museum cues (folk art, quilt,
sculpture, musical instrument). Most scenes ("Andaman Islands tropical beach", "Darjeeling tea plantation", "busy city street", "freedom", "Mumbai skyline 2024") match nothing: no request, no trace line. Per route at most 2 searches (the entity variant, then the original query), results kept only when the record's own text says the scene's name
(or half of its words when there is no name).

**Licence handling, per record (anything unclear is dropped and counted in the trace `why`)**
- NASA (`images-api.nasa.gov`, no key): the credit (`secondary_creator`, `photographer`, a "Credit:" line of the description) may name only NASA, its centres, JPL, USGS, NOAA and the like; a person's name is fine behind a NASA unit ("NASA/Ben Smegelsky"); an expedition number ("ISS67") is credited as NASA/ISS67. ESA, JAXA, METI, a university, a company or a bare person means a third party: dropped
  (`third_party`). Text that mentions copyright, a copyright sign, permission, a licence, courtesy of a non-NASA party, a logo, insignia, emblem, mission patch, a model release or a stock agency: dropped (`flagged`). A portrait or official photo of a person: dropped (`people`; NASA reserves astronaut likenesses). No credit field and a NASA centre code: NASA.
  Only JPEG or PNG on `images-assets.nasa.gov`; the 1920 rendering is used (the original first for a 4K video, never over 12 MB). Stored: licence "Public domain", licence page = NASA's media guidelines, attribution `"Title" by NASA/JPL, Public domain (guidelines URL), via NASA Image and Video Library <details page>`, on frame "Photo: NASA/JPL (Public domain)".
- Library of Congress (`www.loc.gov/photos/?fo=json`): only an item whose rights statement (any of `rights_advisory`, `rights`, `rights_information`, on the result or its `item`) says "no known restrictions" or "public domain" and nothing restrictive besides (copyright, permission, licence, "restricted", privacy, publicity ...); no statement = dropped. The API gives no pixel size, so the
  size and shape bar is applied to the downloaded picture (`dims_unknown`, in `stock.scout_waterfall`). **Not verified live**: from this machine every loc.gov request, including the documented JSON API, answered HTTP 403 with a Cloudflare bot challenge (`cf-mitigated: challenge`). It was NOT worked around. The adapter is built to the documented result shape and tested on an invented record in that shape; the client leaves a host that answers 403
  or 429 alone for ten minutes, so a blocked loc.gov costs one request per container. Whether it works from the Lambda network, with a registered key or with another endpoint is the open item below.
- Smithsonian Open Access (`api.si.edu/openaccess`): only media whose `usage.access` is CC0 on a record whose own `metadata_usage` is CC0, from the museums of history, art and culture (NMAH, NPG, NASM, NMAAHC, SAAM, Cooper Hewitt, Freer|Sackler, Postal Museum, Archives ...; never natural-history specimens, never the Museum of the American Indian), and whose "Restrictions & Rights" text
  carries no copyright claim ("No known copyright restrictions" and "Proper usage is the responsibility of the user" are fine). Stored: CC0, CC0 deed as licence page, attribution `"Title, maker" by <museum>, CC0 (deed), via Smithsonian Open Access <record>`; thumbnails and the 2000 px file come from the Smithsonian image delivery service of the record's own `idsId`.
  **Needs a key**: api.data.gov (free). The route reads the optional SecureString `/videomk/smithsonian_api_key` (`stock.SMITHSONIAN_KEY_PARAM`; the beat function's role already reads `/videomk/*_api_key`, no IAM or stack change, no new AWS resource) and is skipped with the trace note `no_key` until the owner stores one. The public `DEMO_KEY` is never used in production.

**Etiquette**: the descriptive User-Agent (`videomk/1.0 (hello@videomk.com)` in the recordings), one request at a time with a 0.5 s gap, backoff on 5xx and 429 (3 tries), answers cached an hour, at most 2 searches per route per picture; the key never appears in a log line.
**Trace** (S0): `src.nasa|loc|smithsonian {calls, out: hit|none|no_free_item|blocked|error|no_key, raw: records returned, cands, why}`, `src.review.via: archive`.

**Probes and fixtures (USD 0)**: 5 manual GETs to explore the answer shapes (NASA x5, Smithsonian x2 on DEMO_KEY, loc.gov x2 which were refused), then `backend/scripts/sourcing_v2_record_s6.py` ran the real code with a recording fetch: 12 GETs 1.5 s apart (2 NASA, 8 Smithsonian, 1 loc.gov refused; 1 more Smithsonian got the 429), stopped at the first 429 of the DEMO_KEY (a few requests an hour; two later single attempts, the last one 55 minutes after, still got 429; nothing looped, then I stopped probing).
Recorded: `backend/tests/fixtures/sourcing_v2_r427/http_s6.json.gz` (11 answers: NASA, Smithsonian and the loc.gov 403). Three Smithsonian searches are not in it (USS Missouri, Tokyo tribunal, the second Molotov-Ribbentrop query): they count as "no archive candidate" in the replay.

**Recovery replay** (`scripts/sourcing_v2_replay_r427.py`, offline; reviewer not replayed):
| Fixture | Lost picture scenes | Recovered before S6 (S5) | Recovered with S6 | Archive candidates |
|---|---|---|---|---|
| Saved "All about india" plan (9:16) | 1 | 1 of 1 | 1 of 1 | 5 NASA (ISS photographs of the subcontinent, public domain) next to the 6 Commons candidates |
| Reconstructed "Explain WW2" plan (16:9) | 7 | 6 of 7 | 6 of 7 | Warsaw 1939: 1 Smithsonian; Pearl Harbor: 4 Smithsonian; none for the other five (Hitler portrait and the 1930s crowd: Smithsonian has no matching CC0 picture; loc.gov blocked) |
Honest reading: the archives do not recover an additional lost scene on these two fixtures (the scene they were meant for, "1930s dictator speech crowd", needs the Library of Congress, which is blocked from here). They add public-domain candidates for 3 scenes (the reviewer sees them only when Commons gave nothing it accepted), and the NASA route is the clean public-domain route for space scenes
whenever Commons has nothing. Smithsonian hits are museum objects (cards, posters, buttons) more than photographs: the reviewer will turn many down.

**Cost**: all three APIs are free; at most one extra reviewer call (a fraction of a cent) per routed picture; no live model call (USD 0).
**Tests**: `test_sourcing_archives_r427.py` (router table with negatives, NASA rights table, Smithsonian rights table, LoC rights table on an invented record, record and attribution, client pause on 403 and 429, route interleave and trace, the waterfall order, the cap, the size check on a picture of unknown size, knob off), `test_sourcing_replay_r427.py` (S6 numbers and licence invariants on the recorded answers).
**Open items**: (1) loc.gov is behind a bot challenge from here: ask the owner whether to register for a Library of Congress key or use the Lambda network, then record a real fixture; (2) the owner stores a free api.data.gov key as `/videomk/smithsonian_api_key` to switch the Smithsonian route on; (3) three Smithsonian searches to record once the DEMO_KEY (or the real key) allows.
