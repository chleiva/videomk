# R422: a scene that needs a picture must never become a bare text card (forensics, audit, sourcing design)

Owner screenshot, 3 Dec 2026: a QA vertical video shows only the words "Satellite view of India and South Asia" on a pale background. No satellite image, nothing.
Owner: "this is a terrible experience", "that is where agentic AI should find the image", titles are fine but belong over a background video or photo, "this sort of fallback cannot happen".
This document is investigation and design only. Spend: USD 0 live (no model, speech, image or render call, no new video; AWS read-only on QA; web research by search and fetch; three free
unauthenticated GETs to the NASA and Wikimedia public APIs to prove feasibility). One deterministic test documents the gap (`backend/tests/test_media_fallback_invariant_r422.py`).

## Summary

| | |
|---|---|
| Video | QA, owner account, 3 Dec 2026 09:04 UTC, 9:16, planner v3, prompt "All about india", 19 beats, 183 s, id `eaa239b2-2afd-5aee-a5db-947a0b7b268b` |
| The scene | Beat 2 (`3dedf265`): planned as an `image` scene (`image_query` "Indian subcontinent from space", `alt` "Satellite view of India and South Asia"). The timeline shows it as a `title` scene whose text is the alt |
| Root cause | The sourcing step found nothing it could trust (our catalog best score 0.255 against a floor of 0.35; Openverse gave 2 candidates, both irrelevant; Unsplash gave 0; no query rewrite; no NASA or Wikimedia search by concept; no map re-type) and `timeline.py` then silently converts a missing picture into a title card. Nothing between the beat step and the renderer checks that a picture scene still has a picture |
| Scale | This video: 6 picture scenes planned, 1 fell back to a title card (17 %), 5 real; only 5 of 19 scenes (26 %) show real media. Same morning, "Explain WW2": 17 planned picture scenes, 7 fell back (41 %). Since 1 Dec on the owner's QA account: 121 planned picture scenes, 10 fell back (8 %), 8 of those 10 in these two videos |
| Missing invariant | "A picture scene either has a verified asset, or is retyped, merged or given a real backdrop BEFORE render; the renderer never receives a bare card for it". A check with that intent exists (`first_gate` check `no_fallback_card`) but only for a person's first video and only after the render money is spent |
| Recommendation | Media contract + ranked sourcing waterfall (own catalog, entity and concept-aware free open sources including NASA and Wikimedia, query rewrite, licence-filtered stock, AI image last, web image search only licence-filtered and off by default) + Haiku vision check + a hard pre-render check with repair + real backdrops under every title-like scene |
| Cost | About +1 to +3 US cents per video (today the whole stock step costs 0.6 cent on the India video and 1.5 cents on WW2) |

## Part 1. Forensics (QA, read-only)

### 1.1 Finding the video
The owner's account `f2a57474-...` has two videos created at 09:01 and 09:04 UTC on 3 Dec. The 9:16 one titled "India: 55,000 Years of People on One Map" (prompt "All about india") has the plan, timeline,
`assets/` and CloudWatch trail below. Files read (not copied into the repo): `generation/v2/<id>/plan_r1.json`, `timeline_r1.json`, `assets/cands_*.json`; table `videomk-qa-VideosTable`, `videomk-qa-ImageCatalogDemandTable`;
log group `/aws/lambda/v2_beat` (QA's functions are not prefixed). Scratch copies live in the scratchpad, not in the repo.

### 1.2 What the plan said (19 beats)
| Type | Beats | Real media in the final video |
|---|---|---|
| `image` (4) | 2 (satellite), 6 (Andaman), 12 (army parade), 15 (Darjeeling) | 3 photos; beat 2 became a `title` |
| `clip` (2) | 3 (coast), 9 (drought) | 2 stock clips |
| `map` (2), `timeline` (2), `stat` (3), `definition` (2), `bullets`, `versus`, `title`, `kinetic_text` | 11 | none, all drawn scenes over the animated background |

So the plan itself asked for pictures in only 6 of 19 beats (look note: families graphics 0.675, media 0.325). The planner menu says "Photographs are for named people, places and things, clips for motion and atmosphere, charts, diagrams and text for numbers and ideas" (`v3/prompts/menu.py`), and this topic was grounded on Wikipedia text, so it wrote numbers, timelines and definitions. The result is "mostly titles and graphics, few photos" before any sourcing failure happens. One more fact: beat 1, a `stat`, and beat 18 (a stat and a kinetic text) are, by design, graphics.

### 1.3 What happened to beat 2 (log lines from `/aws/lambda/v2_beat`, 09:05:22 to 09:05:24)
1. `IMAGE_DECISION {"outcome": "filter:proper noun", "query": "Indian subcontinent from space"}`. The image-on-demand path (AI image made for the library, flag on, `CLIPS_ON_DEMAND=1`) refuses any search with a proper noun ("Indian" counts), so the AI path never ran. The same refusal hit all four image beats of this video ("Andaman", "Darjeeling", "Indian army").
2. Catalog: `ImageCatalogDemandTable` row, phrase "indian subcontinent from space", outcome `none`, best score 0.255 (floor `CATALOG_MIN_SCORE` 0.35). The catalog has 121 items on QA in total. The other three queries: Andaman 0.344 (just under the floor), Darjeeling 0.219, army 0.208. Nothing reached the Haiku check.
3. Stock: one query, no rewrite. `cands_3dedf265.json` holds exactly 2 candidates, both Openverse, both Wikimedia files: a Bengal map SVG and "Mugger crocodile on the opposite bank". Unsplash returned none. (We do not log the raw count before our own filters: Openverse hits are kept only if licence is cc0, pdm or by, width at least 1600 and width/height at least 1.3, so portrait and square images never pass even for a 9:16 video.)
4. `reviewer rejected all 2 candidates for 'Indian subcontinent from space': Photo shows a crocodile on a riverbank, not a satellite view of South Asia.` The review was right to reject. The failure is that nothing came after it.
5. `make_photo` returned `no_photo: true`. `timeline.build_timeline` (lines 183 to 188 of `timeline.py`) then wrote `stype, props = "title", {"title": alt or image_query}`. The renderer drew a title over the director's pale bokeh background. No warning field reaches the app, no repair, no log line with a stable name (a grep for the fallback finds nothing).

### 1.4 The other three picture beats and the clips
Andaman: catalog 0.344 (miss), Openverse 18 + Unsplash 8 candidates, the reviewer chose a Commons photo (credit "Photo: Vyacheslav Argenberg (BY 4.0)"). Darjeeling: 2 Openverse + 8 Unsplash, picked a Commons photo. Army parade: Unsplash only (9). Clips: Pixabay, credits "Video: Roy-Images / Pixabay" and "Video: Amirirani / Pixabay". Total stock spend of the whole video `c_stock` USD 0.0062: sourcing is cheap, the budget to try harder exists.

### 1.5 Fallback counts
Method: for every completed v3 video on the owner's QA account since 1 Dec (51 rows), compare the plan's scene types with the timeline's (script in the scratchpad `tally.py`; read-only S3 gets).

| Video (3 Dec) | Beats | Picture scenes planned | Fell back to a title card | Real media scenes in the final video |
|---|---|---|---|---|
| India (this one) | 19 | 6 | 1 | 5 (26 % of scenes) |
| Explain WW2 (16:9) | 50 | 17 | 7 | 10 (20 %) |
| All v3 videos since 1 Dec (51 videos, 482 beats) | 482 | 121 | 10 (8 %) | 111 |

Note that many videos plan no picture at all (the 482 beats hold only 121 picture scenes, 25 %), so "few photos" is mostly a planning choice, and fallbacks are the part the owner can no longer accept.

WW2 shows the patterns that repeat (log lines, same morning): `reviewer rejected all N candidates` for Warsaw 1939, Molotov-Ribbentrop signing, 1930s dictator, Hitler portrait, Pearl Harbor, Tokyo tribunal, USS Missouri; `reviewer rejected all 18 clips` for "fighter jet takeoff runway" and "empty snowy city street winter"; `CLIP_DECISION kill_switch` (on-demand clips are off on QA); `IMAGE_DECISION` filters: digits (years), proper noun, news, identity, `policy:war_weapons`. Stock photo libraries are poor for specific history, and our own pre-filters (right for AI generation) close the other door.

### 1.6 What could not be observed
No log shows the Openverse result count before our filters, no per-source hit counts, no wrong-media rate, and nothing marks a scene as a fallback in the timeline. These are metrics to add (part 4).

## Part 2. Code audit: every place a visual scene can degrade to text

Paths are under `backend/lambdas/engine/` and the numbers are line numbers at commit `ad9bb5ed`.

| # | Where | Trigger | What the user sees | Silent? |
|---|---|---|---|---|
| 1 | `timeline.py:183-188` image branch | `make_photo` found no asset: catalog miss, stock empty, reviewer rejected all, reviewer error (fail closed, F19), download failed | `title` with text = alt (this video) | Yes |
| 2 | `timeline.py:169-176` clip branch | no clip passed the frame check and `make_clip`'s own still-photo fallback also found nothing | `title` of alt or clip_query | Yes |
| 3 | `beat_handler.make_clip` last lines | no stock clip: tries a still photo (`make_photo`) | a still instead of footage; then row 1 if that fails | Yes (a different scene type, no flag) |
| 4 | `timeline.py:157-168` gallery | fewer than 2 photos found | one photo as `image`, or a `title` | Yes |
| 5 | `make_photo` with `own_media_only` | person chose own media only | `title` (by design, but still bare) | Warned in plan (`own_media`) |
| 6 | `stock.scout_reviewed` | reviewer error or reject-all returns `jpeg: None`; the candidates are saved for the editor only | row 1 | Yes (log only) |
| 7 | `stock.openverse_search` filters | licence not in `assets.ALLOWED_LICENSES` (cc0, pdm, by: so by-sa is dropped), width under 1600, ratio under 1.3 (no portrait for 9:16) | fewer candidates, often none | Yes |
| 8 | `catalog_pick.try_catalog` | score under `CATALOG_MIN_SCORE` 0.35, item not approved, vision "no" | stock path; the miss is logged to the demand table | Logged, not surfaced |
| 9 | `image_ondemand.begin`, `clip_brief.pre_filter` | query has a proper noun, year digits, news, identity, policy words; flag off; `kill_switch`; edit; own photos | no AI image (right for named things); `IMAGE_DECISION` log | Log only |
| 10 | `plan.enforce_image_budget` | more picture scenes than the photo budget | `_fallback_scene`: a `title` of the narration's first clause | Warning string only |
| 11 | `plan.enforce_elements` | element over its `max_per_video` (map 3, annotated, code 4) | `title` | Warning string only |
| 12 | `plan.py` sanitize/validate (about 641, 670, 682, 813) | scene props invalid (a `versus` with one row, unknown asset) | `title` via `_fallback_scene`; only some get one repair call (`quality.repair_scenes`) | Warning |
| 13 | `scenes/elements/*` `prepare` then `fallback` | `map` cannot resolve a place (`ResolveError`) | `title` of the map title or first name (`maps.fallback`) | Yes |
| 14 | `photo_layouts.collage_fallback`, `frame_fallback` | person's photo ids unknown | `title` | Yes |
| 15 | `presenter._fallback` | picture could not be fetched | the same presenter scene without the picture | Yes |
| 16 | `people_media.annotated_fallback` | annotated image failed | an `image` scene, then row 1 if it has no asset | Yes |
| 17 | `whiteboard._fallback` | element failed | `title` of the first written word | Yes |
| 18 | `viz_scenes.draw_image` `_placeholder` | at render, asset key missing or unreadable in S3 | a card with the alt text (a text card at the last moment) | Yes |
| 19 | Planning (`v3/prompts/menu.py`, `enforce_opening`) | planner prefers numbers and text over pictures for text-grounded topics; beat 1 title rewritten to image or kinetic | few photos by choice; opening may remain a title if the budget is gone | Plan warning |
| 20 | Card looks (`card_style.py`, `_cards_v2.py`, R376) | confidence under `CONFIDENCE_MIN` 0.6 or fewer than half the cards have a picture | a deliberate type card scene (never a stray glyph) | By design |
| 21 | Board drawing rule (R384) | a drawing (stop sign, warning) not asked for by the words | the drawing is dropped, the label stays | By design |
| 22 | `clip_gate`, `clips.scout_*` | strict frame check rejects every clip | row 2 or 3 | Yes |

Rows 20 and 21 are the right philosophy for glyphs and drawings ("a stray glyph is worse than the fallback") and are designed typographic scenes. The bug is that the same philosophy was applied to photo scenes, where the fallback is not a design but an unfinished scene: a card whose text is an alt string such as "Satellite view of ...", which describes a picture instead of saying anything.

### What exists as a guard, and where it stops
`first_gate.post_render` check `no_fallback_card` (first video only, `FIRST_VIDEO_POLICY`) lists scenes whose plan type was image, clip, gallery or annotated_image and whose timeline type is `title`. It runs on the finished MP4 in Finalize, after the speech and render were paid, only for a person's first or one-tap second video, and the answer is "regenerate once or refuse". This video was not a first video, so no check ran. `looks.share` is a look-level check ("real" needs 100 % of the time in the look) and does not look at pictures.

### The missing invariant
"MEDIA CONTRACT: a beat whose planned scene needs media (`image`, `clip`, `gallery`, `annotated_image`, a presenter or card with `image_query`) leaves the beat stage in exactly one state: (a) a verified asset with its licence record, (b) retyped to a scene that needs no photo and is designed (a `map` for a place, a `stat`, `kinetic_text`) with a real backdrop, (c) merged: the neighbour's verified media continues under this narration, or (d) it carries a real backdrop under its text. The timeline builder and the renderer REFUSE to receive a picture beat in any other state, and a pre-render check fails the plan (repair, then re-plan) instead of degrading." Narration is never dropped (the voice still has to say it), so "drop the scene" means "merge the picture duty into a neighbour and keep the audio".

## Part 3. Sourcing design

### 3.1 Principles
1. Verified or nothing: no picture is used that a vision check did not confirm against the scene's intent (keep the existing fail-closed rule).
2. Free and rights-clear first; each asset keeps a rights record (source, URL, licence, creator, attribution text, retrieved-at, hash, verifier verdict).
3. Concept first, words second: classify what the scene needs (a named place, a map-like view, a person-type, a historic event, an abstract idea) and route to the sources that can have it, instead of one generic text query to two engines.
4. Stop conditions: a per-scene cap of searches and a per-video media budget; the cache makes repeats free.
5. When nothing can be found, change the scene (retype, merge), never ship a placeholder.

### 3.2 Concept router (deterministic first, Haiku only to rewrite)
Rules, no model: `satellite|from space|earth from orbit|aerial of <country>|map of` plus a place resolvable by `scenes/elements/_resolve.py` (the geodata already used by the `map` element: `assets/geo/*.npz`, `places.json.gz`) means the Earth-imagery route (3.3 tier 2) and, if nothing verifies, the `map` element (focus on India and neighbours; drawn from our geodata, no rights issue, verified by construction). A named person, event or object routes to the entity route (Wikipedia lead image and Commons category). A year or historic event routes to archives (Library of Congress, Smithsonian, Europeana, Wikimedia history categories) and, if none, to a deliberate typographic-over-footage design (no stock photo pretending to be 1939). An abstract idea routes to concept b-roll (generic stock clip of the setting) or a deliberate type scene over a real backdrop.

One Haiku call at medium effort (the owner floor, `model_roles.floor_effort`) rewrites the failing query into up to 3 alternatives in English with synonyms and a broader and a narrower form ("India from space", "South Asia satellite image", "Indian subcontinent Landsat"), only when the first pass verified nothing. Expected cost: a fraction of a cent (the whole stock step of the India video, 8 searches with reviews, was USD 0.0062).

### 3.3 Waterfall (ranked; stop at the first verified hit)

| Tier | Source | Why here | Licence and terms (verified by fetch unless marked) | Cost |
|---|---|---|---|---|
| 0 | Our catalog and vector library, our own earlier stock picks (cache), user media | free, already cleared | our own records; lower the floor only with the vision check as the safety (today floor 0.35, Andaman missed at 0.344) | cents of embedding at ingest only |
| 1 | Wikipedia and Wikimedia Commons by ENTITY: the article's lead image (`pageimages`) for the named entity, then Commons search with `extmetadata` (LicenseShortName, Artist, Credit, Restrictions) | the grounding step already read the Wikipedia article (the plan's `sources` list holds them with "CC BY-SA 4.0"); every file has machine-readable licence data | Commons files are free-licence or public domain, reuse needs attribution as the licence says; third-party rights (trademarks, personality, panorama) are separate. Etiquette: descriptive User-Agent with contact, sequential requests, backoff ([API:Etiquette](https://www.mediawiki.org/wiki/API:Etiquette)). Verified live in this task: Commons search "India satellite image NASA" returned files tagged Public domain with Artist NASA | free |
| 2 | Public-domain archives by CONCEPT: NASA Image and Video Library (`images-api.nasa.gov/search?q=...&media_type=image`, no key), NASA Earth Observatory and Blue Marble, NOAA, USGS, ESA open data, Library of Congress, Smithsonian Open Access, Europeana | the exact need of this video: the NASA search "india satellite" returned 38 images in one unauthenticated call (PIA10621 Delhi, PIA03428 Aerosols over India, ...) | NASA content is generally not subject to copyright in the US; acknowledge NASA as source; do not use logos or imply endorsement; third-party material in NASA pages stays copyrighted and is marked; identifiable people in commercial uses may need permission ([NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/)). Note the page's rule on AI outputs: do not credit NASA as source of information in AI products and do not imply review. Smithsonian (CC0, key through api.data.gov), Europeana and Library of Congress: NOT verified here (page blocked or silent); read their terms before building those adapters | free (key signup only where noted; the build slice must not sign up without the lead) |
| 3 | Openverse (all sources behind it, today's adapter) with the filters relaxed: allow by-sa (decision 5.4), accept portrait and square for vertical, width floor 1200 for a background, `category=photograph` | already integrated | Openverse aggregates Wikimedia, Flickr and others and returns a licence per item ([API](https://api.openverse.org/v1/)); anonymous page_size limit 20 is in our code; the rate numbers were not readable in the fetch | free |
| 4 | Unsplash, Pexels, Pixabay (photos and clips) | polished imagery, large pools; Unsplash is already last resort because of on-frame credit | Unsplash API: credit Unsplash and the photographer each display, use returned URLs, report downloads ([terms](https://unsplash.com/api-terms)); Pexels: 200 requests per hour and 20,000 per month by default, prominent link to Pexels and credit the photographer, no copying Pexels' core function ([docs](https://www.pexels.com/api/documentation/)); Pixabay: 100 requests per 60 s, cache results 24 h, no permanent hotlinking (download first), no systematic mass downloads ([docs](https://pixabay.com/api/docs/)). Credits are already drawn as "Photo: X / Unsplash" and "Video: X / Pixabay" | free |
| 5 | Flickr Commons (via Openverse or its API) | cultural institutions' archives | "No known copyright restrictions" is not a licence and carries no warranty; the user must analyse the law ([Flickr Commons](https://www.flickr.com/commons/usage/)). Mark as `unknown_rights` unless Openverse reports a licence | free |
| 6 | AI-generated image | last resort and only for generic, non-factual subjects (not a place, a person or an event: a fake "satellite image of India" would be misleading) | existing path (`image_ondemand`, OpenAI image, USD 0.0442 per image in code). Label: `ai_generated` in the rights record, a "AI-generated image" credit line on the frame or the info sheet. EU AI Act Article 50(4) deployer disclosure for AI content resembling real places or events applies from 2 Aug 2026; machine-readable marking (50(2)) moved to 2 Dec 2026 for existing systems ([summary of the Digital Omnibus outcome](https://cms.law/en/esp/legal-updates/eu-ai-act-developments-key-political-agreement-on-the-digital-omnibus-on-ai-implementation-timeline-and-transparency-consultation); confirm with counsel) | about 4.4 cents (caps apply) |
| 7 | Web image search (see 3.4) | only after 0 to 6, licence-filtered, default OFF | see 3.4 | see 3.4 |
| 8 | No media found: change the scene (3.6) | the contract | none | free |

The order within a tier uses a per-source relevance score from the Haiku check (3.5) and a rights rank: A public domain or CC0 (no on-frame credit required, still recorded), B CC BY (credit on frame, already done), C stock-site licence (credit and terms above), D unknown rights (never auto-used; see 3.4), E AI-generated (labelled).

### 3.4 Web image search: what is realistic and what is legal
Facts (fetched):
- **Bing Image Search API**: retired. Public Bing Search and Bing Custom Search APIs were retired on 11 Aug 2025; Microsoft's replacement, Grounding with Bing Search for Azure AI Agents, returns LLM answers, not raw image results ([Microsoft notice](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement), search results page checked). Not an option.
- **Google Programmable Search JSON API**: 100 free queries per day, then USD 5 per 1,000 up to 10,000 per day, BUT closed to new customers and discontinued on 1 Jan 2027 ([Google overview](https://developers.google.com/custom-search/v1/overview)). It supports `searchType=image` and a `rights` filter (`cc_publicdomain`, `cc_attribute`, `cc_sharealike`, `cc_noncommercial`, `cc_nonderived`) ([reference](https://developers.google.com/custom-search/v1/reference/rest/v1/cse/list)); the page gives no accuracy statement for the filter. Not an option for a build that starts now.
- **Brave Search API**: USD 5 per 1,000 requests, USD 5 free credits a month, 50 queries per second, image endpoint `/res/v1/images/search`; storing results needs a custom plan with storage rights ([Brave](https://brave.com/search/api/)). The licence data of results: none.
- **SerpAPI-style scrapers**: plans USD 25 for 1,000 searches to USD 150 for 15,000, 250 free per month ([SerpAPI pricing](https://serpapi.com/pricing)). They scrape search engines; the page offers Legal Shield only on paid tiers; terms-of-service and copyright exposure sit with us. Not recommended.

Legal position (our reading, for the lead and counsel, not legal advice): a search result is not a licence. Almost every image a general web index returns is under copyright and the index tells us nothing about permission. Using one in a published video is a copy and a public performance by us (as the platform producing the file) and by the user. The licence filter of Google (when it existed) was crowd-sourced metadata, not a warranty, and Flickr Commons itself says "no known restrictions" gives no guarantee. Therefore: no unfiltered web image search, ever, in the automatic path.

What we can responsibly do:
1. Search only sources with machine-readable licence data (tiers 1 to 5). These cover the open web's reusable images; Openverse is itself a licence-filtered search over many collections.
2. If a general web search is added later (Brave, the only live API with images), use it only to FIND the page and then read the licence from the page (Commons, a government site, a CC statement), accepting an image only when the licence is machine-confirmed. Everything else is `unknown_rights` and is not auto-used.
3. Record per asset: source name, landing URL, licence name and URL, creator, attribution text, retrieved-at, content hash, who verified it (rule or model), rights rank A to E.
4. Show a "Media sources and rights" list on the video info sheet (part of the existing credit lines; keep them in the YouTube description) with one line per asset and a warning chip when any asset is rank D or E.
5. Terms clause: the user is responsible for the rights of media they add and for the use of the video when they publish; we state which kinds of media (public domain, CC BY, AI-generated) are in the video; takedown contact and a "replace this picture" action in the editor that re-runs the waterfall excluding that asset.
6. Before a public share (not a private link), warn if any asset is rank D or E, or has an attribution that the platform will not display (for BY: credit on the frame or in the description). This hooks the share screen, which already exists.
Recommended default: no web image search in this build (decision 5.1).

### 3.5 Relevance verification (so a wrong image is never used)
- Keep the present reviewer (`stock.REVIEW_SYSTEM`, picks 1 of up to 6 or rejects all) and the catalog verifier. Both run on Haiku at medium effort per the owner rule (`llm.REVIEW_MODEL`, `effort="medium"`).
- Add a one-image yes/no check for any candidate that came from a concept route (NASA, archives): "does this image show <intent> for the viewer; is it a map, diagram, chart or text-heavy page that would read badly as a full-screen photo; does it contain a logo, watermark or identifiable private person". Fail closed.
- Optional cheaper first pass without a model: CLIP-style similarity between the intent text and the candidate thumbnail with stored vectors (Cohere Embed v4 via Bedrock as the owner prefers; the catalog already stores vectors). A candidate under a floor is not sent to Haiku; one above a high floor still goes to Haiku (fail closed). Calibrate the floors from the demand-table history (238 rows) offline, no live call.
- Technical checks, deterministic: size, sharpness, aspect fit (for 9:16 crop with `focus_point`), not blank, bottom-calm area (the existing `calm_bottom` idea).
- Wrong-media rate is a metric (4.5), sampled by the existing admin review.

### 3.6 When no media verifies: change the scene, never degrade it
In order, all before render and with narration untouched:
1. **Retype by concept**: place or "where/how big/neighbours" becomes the `map` element (it already exists, budget 3 per video; resolved from our geodata). The India scene becomes a map focused on the subcontinent with the neighbours coloured.
2. **Merge**: the previous (or next) verified picture or clip continues under this beat with a different Ken Burns move or crop; the scene boundary disappears (an `image` hold extension). Uses media that already passed verification.
3. **Typographic scene over a real backdrop** (3.7). Only when the words are the point (a number, a quote, a name) and the planner or the router says so.
4. **Silent dedupe**: never two bare scenes in a row; the check below counts them.
5. If everything above fails (should not happen): fail the plan into the repair path.

### 3.7 Real backgrounds under title, stat, quote, definition, kinetic text and other text scenes
Today every text scene sits on the director's `background` (procedural bokeh or the 3D gas loops in `bg_loops.py`: a pale gradient with soft motion). It looks like the screenshot. Proposal, in order of preference per scene, chosen up front by the plan and never at render time:
1. **Topical backdrop from the video's own verified media**: a blurred, darkened, slowly moving crop of the nearest verified photo or clip frame in the same chapter (already licensed, on topic, free; credit already on the frame of the source scene). A scrim and a contrast check keep the text above 4.5 to 1 (the same method as `docs/BACKGROUNDS_ANIMATED.md` text safety).
2. **A clip from the video's stock pool** (clips fetched and gate-checked for other beats but not used, or short generic loops: "clouds moving", "city lights", "water surface" chosen by the topic's mood), played muted and loop-safe.
3. **`backgrounds/` loops** (the Blender gas loops already in the assets bucket) when the topic has no visual identity.
4. **Procedural background** only as the last, and never alone for more than two scenes in a row.
Implementation: one prop on text scenes, `backdrop: {kind: photo|clip|loop|gradient, asset, dim, blur}`, set by a deterministic `assign_backdrops(plan, timeline)` pass; the draw code reuses `draw_image`'s fill and the clip decoder. The renderer rule: a text scene derived from a degraded picture scene MUST have a photo or clip backdrop or it is rejected by the contract.

### 3.8 Geographic and entity handling
- Resolve entities and places with the existing resolver; ask Wikipedia and Commons for the entity's own category ("Satellite pictures of India", "Maps of South Asia") instead of free text.
- NASA Earth Observatory, Blue Marble and Landsat/MODIS composites are public-domain-style US government works: the 2002 Blue Marble composite and the 2012 Suomi NPP "Blue Marble" Western and Eastern Hemisphere images exist ([Wikipedia: Blue Marble](https://en.wikipedia.org/wiki/Blue_Marble); the licence status of each file must be read from NASA or its Commons file page, the article does not state it). The Eastern Hemisphere image would cover India.
- A curated seed list in the catalog (50 to 100 of the most used Earth, continent, ocean, planet, space and map visuals from NASA and Commons, each verified once by a human and stored with its rights record) makes the common concepts instant and free for every later video. This is a one-off task, not per video.
- Abstract concepts (freedom, fairness, "politics is lively"): never search for the word. Route to concept b-roll of the setting, or a designed type scene over a topical backdrop (3.7), or the planner's own chart/diagram.

### 3.9 Budget and cache
- Per video: at most 3 search rounds per picture scene (original, rewritten, concept route), at most 40 verifier images in total, at most USD 0.05 live media cost excluding AI images (today USD 0.006 to 0.015); AI images keep their separate caps and the USD 1.00 agent rule applies to tests.
- Cache key: normalized intent (query + concept class + aspect). Store verified picks and verified rejects ("this source's top result for this intent is wrong") in the catalog tables with a TTL, so the same concept in another video costs nothing. Pixabay requires caching results for 24 h anyway.
- Saved candidate sets (`cands_*.json`) already exist per beat; add the rejected reason and the per-source counts to them.

## Part 4. Implementation plan

### Slices (days are focused build days for one engineer, including tests)
| Slice | What | Days | Live cost to test |
|---|---|---|---|
| S0 Telemetry | stable log events and a `media` block in the plan and timeline per picture scene: route taken, per-source raw and filtered counts, verifier verdicts, final state (verified, retyped, merged, backdrop, fallback), rights rank; admin rollup of fallback rate | 1 | 0 |
| S1 Contract and hard check | `media_contract.check(plan, beat_info)` after the beat stage in the timeline handler; fails the plan for any picture beat in an invalid state; applies to ALL videos (first_gate keeps its extras); wire into repair (S2) and, as the last resort, `merge`/`retype`; flip the xfail test; knob `media_contract` observe (log only) then enforce | 2 | 0 |
| S2 Repair without a model | retype place scenes to `map`; merge with the neighbour's verified media; assign backdrops (3.7) | 3 | 0 (fixtures: the saved India plan and the WW2 plan stripped of personal data) |
| S3 Real backdrops for text scenes | `backdrop` prop, draw code, scrim and contrast check, plan pass; look tests with local stills | 3 | 0 (local render of stills) |
| S4 Query rewrite and relaxed filters | Haiku rewrite on a miss; portrait and square allowed for vertical; width floor and by-sa per decision 5.4; Openverse category and mature filters | 2 | recorded model outputs only |
| S5 Wikipedia/Commons entity route | pageimages and Commons search adapters with `extmetadata`, rights record, etiquette (User-Agent, sequential, backoff) | 2 | 0 (recorded HTTP fixtures) |
| S6 NASA and public archives | NASA Image Library adapter (and Earth Observatory), then LoC and Smithsonian after their terms are read; concept router rules | 3 | 0 (recorded fixtures) |
| S7 Verification upgrades | concept-route yes/no check; optional embedding pre-filter with stored vectors; negative-result cache | 2 | recorded outputs |
| S8 Rights UI and terms | rights record on the video row, "Media sources and rights" on the info sheet and share warning, Terms clause, takedown and "replace picture"; app work in `mobile/` and `frontend/` | 4 | 0 |
| S9 Seed catalog of common concepts | curate 50 to 100 rights-cleared Earth, space, map and region visuals (human review) | 2 | 0 to 1 US dollar embeddings (needs lead's cap) |
| S10 Optional web search (only if the owner says yes) | Brave adapter, find-the-page-then-read-the-licence, rank D handling | 3 | under USD 0.10 |
Total without S10: about 24 days. The minimum that ends the owner's complaint is S0 + S1 + S2 + S3 (9 days), because it guarantees no bare card even before sourcing improves.

### Cost per video (US cents, estimates from today's `c_stock`)
- Today: India 0.6 cent, WW2 1.5 cents for the whole stock step.
- After S4 to S7: +1 to 3 cents on a 6 to 17 picture-scene video (extra searches are free; extra Haiku checks and one rewrite call are fractions of a cent each; a cache hit costs 0). AI image: 4.4 cents only when chosen, unchanged.
- Pricing follows cost (owner rule): the margin table has room; no credit change needed for these amounts.

### Tests (deterministic, fixtures, no live calls)
1. The invariant test of this task (`test_media_fallback_invariant_r422.py`): a picture beat with no asset is not a bare title in the timeline (xfail now).
2. A fixture plan from the saved India plan (scene types and queries only) and a "nothing found" `beat_info`: every picture scene ends verified, retyped to `map`, merged or backdropped.
3. Router table tests: "satellite view of India" goes to the Earth route then `map`; "Hitler 1933 portrait" goes to the entity route and never to AI; "freedom" goes to concept b-roll; a year-only query never reaches the stock reviewer.
4. Adapter tests from recorded Commons, NASA and Openverse JSON (licences, extmetadata, attribution strings, rank assignment, by-sa handling).
5. Rights rules: rank D and E never auto-used; the credit line for each rank; share warning when D or E.
6. Backdrop render tests: stills for 16:9 and 9:16, contrast at least 4.5 to 1 on 20 sample frames.
7. Property test: for random plans and random asset-found masks, the contract output never contains a bare picture scene.
8. Budget and cache tests: search count caps, cache hit returns without any fetch.

### Rollout behind knobs (runtime knobs, as `ai_knobs`)
`media_contract` (off, observe, enforce), `media_backdrops` (off, on), `media_rewrite` (off, on), `media_sources` (list: catalog, wiki, public_archives, openverse, stock), `media_by_sa`, `media_web_search` (off), `media_budget`. QA: observe for a day (S0 and S1 log only), then enforce, then each source one at a time. Prod only after the owner reviews 2 QA videos (rule: at most 1 to 2 real videos per verification).

### Metrics
Percentage of scenes with real media (target 40 % or more for footage look; 100 % of picture scenes), fallback rate (target 0 bare cards; today 8 % of picture scenes, 17 % to 41 % on the two videos of 3 Dec), repaired rate by route (retype, merge, backdrop), wrong-media rate (sampled review; target under 2 %), sources used and rights rank mix, cost per video, cache hit rate, time added to the beat step.

### The hard post-plan check (fails the plan, triggers repair or re-plan)
Where: right after the beat step, before `build_timeline` (the timeline handler), plus a repeat in `timeline.build_timeline` as an assertion. Rule: for every beat whose plan type is in the picture set, the state must be one of `verified`, `retyped_designed`, `merged`, `backdropped`. Any beat in `no_asset` fails the check with code `MediaContractViolation`. Repair order: (1) deterministic retype or merge (S2), (2) one re-run of the beat with the rewrite and relaxed routes, (3) re-plan only those beats (one small call), (4) fail the video with refund (not expected). It also forbids a text-only scene whose text equals the alt of a picture scene, and more than 2 consecutive scenes without media or backdrop. The first-video gate keeps `no_fallback_card` as a second line of defence on the MP4.

## Part 5. Decisions for the owner (max 5)

1. **Web image search.** Options: (a) none, (b) licence-confirmed only via Brave (find the page, read the licence), (c) general web search. Recommendation: (a) now, (b) later if open sources still leave gaps. Reason: search results are not licensed media; the only live image API is Brave (USD 5 per 1,000, storage needs a special plan); Bing is retired and Google closes on 1 Jan 2027; (c) puts copyright infringement exposure on every published video.
2. **Dropped scenes.** Because the narration must still be spoken, "drop the scene" is implemented as merge with a neighbour's verified media or a map or a real backdrop. Recommendation: approve this meaning; a video never gets shorter or loses words.
3. **Title scenes everywhere get a real backdrop, and a media density target** (topical blurred media, then clip, then 3D loop, then procedural; Part 6 targets 6 real media per minute on vertical footage videos and 4 on 16:9, average shot 5 to 7 s, against 1.4 per minute and 9.7 s today). Recommendation: yes to both, default on for all looks that use text scenes; the plain pale gradient only for a deliberate minimal style; measure on QA for a week then adjust the targets.
4. **Licence and credit policy.** Allow CC BY-SA (today dropped) and relax size and aspect for backgrounds, show a "Media sources and rights" list and warn before public sharing when rights are unknown or the licence needs a credit the platform will not show. Recommendation: allow BY-SA only for stills used as a whole picture with the credit on the frame or description and counsel's yes; public domain, CC0 and CC BY stay the default; Terms clause that the user is responsible for rights when publishing; takedown path.
5. **Budget and AI images.** Per-video media budget of USD 0.05 excluding AI images; AI image generation stays for generic non-factual subjects only, labelled as AI-generated; never for places, people or events. Recommendation: approve, plus the one-off seed catalog (slice S9, under USD 1) and a build order of S0 to S3 first (9 days) then sources.

## Part 6. Media density: more photos and clips when the user uploads nothing (owner follow-up, 3 Dec 2026)

### 6.a Density today (QA, read-only, numbers only)
Method: the 15 completed v3 videos of the QA accounts since 27 Nov with the `footage` recipe, no uploaded photo or clip, 30 s or longer (script `density.py` in the scratchpad; saved plan and timeline per video, nothing copied into the repo). A "real media scene" is an `image`, `clip` or `gallery` scene that kept its asset; a gallery counts each photo as a media item.

| Measure | Value (15 videos, 51 minutes in total) |
|---|---|
| Scenes per minute | 6.2 (range 5.8 to 7.9) |
| Average shot length | 9.7 s (range 7.6 to 10.2 s) |
| Scenes with real media | 56 of 315 = 18 % (per video 0 % to 100 %; videos of 3 minutes or more: 0, 0, 5, 5, 13, 15, 20, 26, 33 %) |
| Media items per minute | 1.4 (per video 0 to 7.8; the 3-minute-plus videos 0 to 2.7) |
| Media items per media scene | 1.2 (only 5 galleries and montages in the sample) |
| Motion style | 14 calm, 1 dynamic (the India video: same 9.5 s average shot) |

Reading: the video shows a new shot every 10 s and a real picture in fewer than one scene in five. The ceiling is not the budget (`MAX_IMAGES_PER_MINUTE` is 10, used 1.4) and not the cut floor (`MIN_SCENE` 2.8 s): it is the planner's choices (one beat per idea of about 25 words, text and number scenes for text-grounded topics) plus the fallbacks of Part 1 (8 % of picture scenes lost). The "dynamic" mode snaps cuts between silent scenes only; it does not add cuts inside a spoken beat.

### 6.b Levers
Everything below is deterministic where possible, uses the free sources first, and keeps the owner's rules: fail-closed relevance, never crop faces (a photo of a person is shown whole or `contain`ed, never zoomed into a face for variety), credits and rights records as in Part 3.

1. **Shorter shots by splitting inside a beat (no extra narration, no new beat).** A 10 s image beat becomes a 2 to 4 picture `gallery` (2.5 to 5 s each; the type already exists and syncs each photo to the words that name it). A long clip beat becomes a `clip_queries` montage (one clip per 8 to 12 words; exists). Rule: a beat of N words with only text or one picture gets `max(1, round(words / 9))` pictures when sources have them. Target average shot 4 to 6 s on footage videos, 6 to 8 s on explainer videos.
2. **B-roll for every spoken noun.** Deterministic extraction per sentence: concrete nouns and named entities from the narration with a small rule set (capitalised spans, a concrete-noun lexicon built from our catalog tags and Commons categories, stop-word and abstractness filters; no model). Each noun phrase becomes a search intent routed by the concept router (3.2) so "Darjeeling", "tea plantation", "coastline" each get their own picture inside the beat, shown when the word is spoken (the sync already anchors gallery items to words). Abstract sentences get no noun search (see 3.8).
3. **2 to 4 media in one scene.** Existing and planned layouts: gallery (sequence), split (two pictures), picture-in-picture, sticker stack and collage are in `scenes/elements/photo_layouts.py` and `presenter` (all today accept the person's photos; the build opens them to verified stock pictures through the same slot contract in `scenes/media_slot.py`). Use for comparisons and lists ("three seas": three pictures), one picture per named item. Cap 4 per scene so each stays readable on a phone.
4. **Backdrops under text and data scenes (Part 3.7)**: a stat, definition, timeline or bullet scene gets a dimmed, blurred or slow-moving real picture or clip behind it. This raises "media on screen" from 18 % of scenes to nearly 100 % at zero extra search cost (it reuses the video's own verified media), and it is the fastest density gain.
5. **Free stock video, more of it.** Sources and terms (fetched):
   | Source | Terms | API | Notes |
   |---|---|---|---|
   | Pexels Videos | free, commercial use, no attribution required, no selling unaltered copies, no implied endorsement ([licence](https://www.pexels.com/license/)); API 200 requests per hour, 20,000 per month by default, link to Pexels and photographer credit ([docs](https://www.pexels.com/api/documentation/)) | yes, key | in use |
   | Pixabay Videos | Content License: free, no attribution needed, no standalone redistribution, no trademarks in commercial products, no misleading use ([summary](https://pixabay.com/service/license-summary/)); API 100 requests per 60 s, cache 24 h, download the videos to our server ([docs](https://pixabay.com/api/docs/)) | yes, key | in use |
   | Coverr | free for commercial projects, no attribution on normal downloads, but free (Demo) API apps must credit Coverr and the creator; no AI training use; call the download-stats endpoint when a video is selected ([licence](https://coverr.co/license)) | yes (REST), free Demo tier | new, strong for atmospheric b-roll |
   | NASA video | media_type=video on `images-api.nasa.gov`; guidelines as in 3.3 | yes, no key for the library search (verified for images) | space, Earth, science |
   | Wikimedia Commons video | free licences with per-file `extmetadata`, attribution per licence | yes (same API, filetype video) | webm and ogv: transcode once; many clips are short and low resolution; verify |
   | Internet Archive (Prelinger and other public-domain collections) | per-item rights fields; the collection page did not state terms in the fetch, so read each item's rights metadata and accept only public domain or CC0 items | yes (advanced search API) | history footage (1930s to 1970s); rank D unless the item says public domain |
   | Mixkit | has a "Free" and a "Restricted" video licence; the terms were NOT readable in the fetch ([licence page](https://mixkit.co/license/)); no API seen | not confirmed | read the licence page by hand before use |
   | Videvo | Attribution Licence needs credit; CC BY 3.0 clips need credit; the service may have moved to Magnific and one directory lists it as discontinued, status unclear ([help](https://help.videvo.net/article/28-videvo-attribution-license)) | unclear | skip until confirmed |
   | Our own `backgrounds/` loops and bg_loops (Blender gas, procedural) | ours | n/a | abstract b-roll for mood scenes, also the backdrop of tier 3 in 3.7 |
   Clip pool per beat today is 18 candidates and 5 tries (`stock_clip_pool`, `stock_clip_tries`) and the whole-pool reject rate is high on history (Part 1.5): adding Coverr, NASA and Commons widens the pool for place, nature and space subjects; a clip needs no face crop, so it avoids the never-crop-faces issue.
6. **Motion on stills.** Ken Burns exists (`ken_burns` in, out, left, right). Add a subtle 2.5D parallax or slow rotation only where a depth map is cheap (not required; skip depth models in v1). A gallery of 3 stills at 3.3 s each feels faster than one still at 10 s with the same sources.
7. **Maps, charts and diagrams are media too.** `map`, `chart`, `timeline`, `diagram` already fill scenes with drawn visuals from our data (no rights, no search, no cost). Count them in a separate density figure ("drawn visual scenes") so the target says "at least X real media per minute AND no scene without a real or drawn visual". Place and size beats retype to `map` (Part 3.6).
8. **AI-generated stills**: labelled last resort for generic non-factual subjects only (Part 3.3, tier 6), about 4.4 cents each in code, so at most 1 to 2 per video and only through the existing allowance and caps.
9. **AI video generation: cost reality.** Aggregator pages (not official price pages, they disagree) quote about USD 0.03 to 0.15 per second for the cheaper first-party tiers (a Veo lite tier at 0.03 to 0.05 for 720p, Veo fast 0.10 to 0.15, Sora 2 about 0.10, Kling about 0.11, Runway about 0.12) and 0.70 or more for premium tiers ([price compilation](https://invideo.io/blog/ai-video-model-pricing), [another](https://apiframe.ai/blog/ai-video-api-pricing-2026)); one source says the Sora API shuts down on 24 Sep 2026 (unconfirmed). A 5 s hero clip costs 15 to 75 cents before retries; a 3-minute video with a clip every 10 s would add USD 2.70 to 13.50. That is far above the stock step (0.6 to 1.5 cents) and above the credit margin for a 2 credit per minute class. Recommendation: not now; at most a future "hero shot" option for the opening only, behind its own credit price, labelled AI-generated (the on-demand clip library already makes generated clips with caps; keep it as is).
10. **Reuse across scenes.** The same verified picture may return later in the video with a different crop and motion when it is a place, object or landscape, never when it contains a person's face (never-crop-faces rule: a face photo is shown whole or not repeated). Cap: once per video, not within 3 scenes.

### 6.c Per-video media budget and the concept cache (extends 3.9)
- Budget: at most 12 search rounds and 40 verifier images per video (already in 3.9); the number of media scenes is NOT capped below the density target. The cap of 10 photos per minute stays as a ceiling.
- Cache key: normalized concept (noun phrase or intent + class + aspect), value: ranked verified candidates and verified rejects with source, rights record and thumbnail embedding. TTL 90 days (Pixabay requires 24 h; Wikimedia and NASA assets are stable). A repeated concept ("coastline", "tea plantation", "city night") costs no search and no vision call. Over time the catalog grows from real demand (the demand table already records misses: 199 of 238 rows are `none`, a ready to-do list for the seed catalog S9).
- Within a video, one search per concept even when 3 scenes name it; the batch below shares candidates across scenes.

### 6.d Minimum density rule and the targeted re-search (not a re-plan)
Targets (media items per minute that actually show real or drawn visuals; media includes backdrops only as a separate figure):
| Video type | Real photos and clips per minute | Max average shot | Max consecutive scenes without a real or backdropped picture |
|---|---|---|---|
| Footage, 9:16 and 4:5 (short form) | at least 6 | 5 s | 2 |
| Footage, 16:9 explainer | at least 4 | 7 s | 2 |
| Long (5 minutes or more) | at least 3 | 8 s | 3 |
| Whiteboard, cartoon, recording-led | own rules (not measured here) | n/a | n/a |
These are proposals to calibrate on QA: today 1.4 per minute and 9.7 s.
Check (`media_density.check(plan, assets)`, deterministic, runs with the media contract after the beat stage): computes media per minute, average shot, longest run of bare scenes. A shortfall does NOT re-run the planner. It produces a repair list in this order, each step stopping when the target is met: (1) assign backdrops to bare text scenes (free); (2) split long picture or clip beats into galleries or montages using the extracted nouns (targeted search for those scenes only); (3) add a noun picture to the longest bare run (targeted search for the single concept); (4) after two failed searches accept the shortfall and log it (never fabricate). Cost is bounded by the budget in 6.c. Re-planning is reserved for contract violations (Part 4).

### 6.e Saving model calls (verification at the lowest call count)
Order of cheapness, each stage cutting what the next stage sees:
1. Cache hit: zero calls.
2. Metadata ranking first, no vision: rank all candidates of a scene by embedding similarity between the intent and the candidate's title, tags, caption and Commons category text (one batched embedding call per video covering every candidate of every scene; Cohere Embed v4 via Bedrock as the owner prefers; stored vectors reused through the cache). Drop the bottom 70 %.
3. Optionally the thumbnail embedding (stored once per cached candidate) for the shortlist, as the catalog already does for its own images.
4. ONE vision call per scene on a contact sheet of the shortlist of at most 4 to 6 thumbnails (this is what `stock.llm_review` already does), at Haiku medium effort; and when several scenes still need picking, batch up to 4 scenes (each with its own sheet) in one call with a JSON array answer. Never a call per candidate. Today's cost for the India video's whole stock step was USD 0.0062, so even 3 times that stays under 2 cents.
5. A single confirmation only for concept-route candidates (NASA and archives), folded into step 4 as a yes/no field.
Deterministic checks (size, sharpness, aspect fit, no text-heavy page via cheap edge density, no logo list) run before any model.

### 6.f Cost per video and expected quality gain, per lever (estimates, USD cents; the baseline stock step is 0.6 to 1.5 cents)
| Lever | Added cost per 3-minute video | Density effect | Quality gain | Risk |
|---|---|---|---|---|
| Backdrops under text scenes (3.7) | 0 | media on screen from 18 % to about 100 % of scenes | high: ends the "plain card" look | contrast, handled by scrim and check |
| Splitting beats into galleries and montages | +0.5 to 1 (more searches, one shared batch review) | scenes per minute stay, shots per minute x2 to x3 | high: pace and variety | wrong pictures if verification is weak |
| Noun B-roll (deterministic nouns) | +0.5 to 1.5 | media per minute 1.4 to 4 to 6 | high: picture matches the word | abstract nouns (skip rules) |
| More free video sources (Coverr, NASA, Commons, Archive) | 0 | larger clip pool, fewer fallbacks | medium to high for place, nature, space, history | rights per source, transcode of webm |
| Free archives for stills (3.3 tiers 1 to 2) | 0 | fewer misses | high for named places and events | attribution lines |
| Query rewrite on miss (3.2) | +0.1 to 0.3 | recovers a share of the 8 % fallbacks | medium | none |
| Concept cache | saves 30 to 60 % of searches after warm-up (to be measured) | none | none | stale rejects, TTL |
| Metadata-first ranking and batched verification | saves about half of the vision tokens | none | none | metadata is poor for some sources, then fall to vision |
| Ken Burns variety, light parallax | 0 | none | small | render time |
| AI stills (labelled) | +4.4 per image, 1 to 2 per video max | small | medium for generic subjects | looks synthetic, labelling duty |
| AI video (hero only, future) | +15 to 75 per 5 s clip | tiny | high for one shot | cost, labelling, retries |
Expected total for the free-first set (first five rows plus cache and ranking): about +1 to 3 cents per video.

### 6.g Ranked recommendation
1. Backdrops under every text and data scene (lever 4). Zero cost, biggest visible change, needs only the S3 slice of Part 4.
2. The media contract, repair and the density check (Parts 3.6 and 6.d): density is enforced and fallbacks cannot recur.
3. Noun B-roll plus splitting long beats into galleries and montages, using free sources first (lever 1 and 2, sources of 3.3).
4. Widen the free video pool (Coverr, NASA, Commons, Internet Archive items with confirmed public-domain rights); verify Mixkit and Videvo terms by hand before adding them.
5. Concept cache and batched verification so that the extra density costs cents.
6. Labelled AI stills as the last resort for generic subjects; AI video only as a priced "hero shot" later, if ever.
Slices to add to Part 4: S11 density metrics and check (1.5 days), S12 noun extraction and gallery splitting (3 days), S13 free video sources adapters (Coverr, NASA video, Commons video, Internet Archive; 3 days; Coverr needs a free key signup that the lead must approve), S14 concept cache and batched ranking (2.5 days). Total additional 10 days; tests as in Part 4 with recorded HTTP and model fixtures, USD 0 live.
Owner decision added to Part 5 (merged into decision 3 so the list stays at five): density target (proposed 6 real media per minute on vertical footage videos and 4 on 16:9) and shot length (5 to 7 s), with the recommendation to approve both and measure on QA for a week.

## Sources fetched or searched in this task
- NASA media guidelines: https://www.nasa.gov/nasa-brand-center/images-and-media/
- NASA Image and Video Library (free GET, search "india satellite", 38 hits): https://images-api.nasa.gov/search
- Wikimedia API etiquette: https://www.mediawiki.org/wiki/API:Etiquette ; Commons API (free GET, `extmetadata`): https://commons.wikimedia.org/w/api.php
- Unsplash API terms: https://unsplash.com/api-terms
- Pexels API: https://www.pexels.com/api/documentation/
- Pixabay API: https://pixabay.com/api/docs/
- Openverse API (topics only, numbers not readable): https://api.openverse.org/v1/
- Google Programmable Search JSON API: https://developers.google.com/custom-search/v1/overview and https://developers.google.com/custom-search/v1/reference/rest/v1/cse/list
- Bing Search APIs retirement: https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement (via search results; also https://www.theregister.com/2025/05/15/bing_search_apis_retired/)
- Brave Search API: https://brave.com/search/api/
- SerpAPI pricing: https://serpapi.com/pricing
- Flickr Commons usage: https://www.flickr.com/commons/usage/
- Blue Marble: https://en.wikipedia.org/wiki/Blue_Marble
- EU AI Act Article 50 timing (law-firm summaries via search): https://cms.law/en/esp/legal-updates/eu-ai-act-developments-key-political-agreement-on-the-digital-omnibus-on-ai-implementation-timeline-and-transparency-consultation
- Not verified (page blocked or silent): Smithsonian Open Access developer page (403), Library of Congress API limits, Europeana terms, Openverse rate numbers, NASA API key limits. Read these before building those adapters.
- Part 6 additions: Pexels licence https://www.pexels.com/license/ ; Pixabay licence summary https://pixabay.com/service/license-summary/ ; Coverr licence and API terms https://coverr.co/license ; Videvo attribution licence (search result, status unclear) https://help.videvo.net/article/28-videvo-attribution-license ; AI video price compilations (aggregators, not official price pages) https://invideo.io/blog/ai-video-model-pricing and https://apiframe.ai/blog/ai-video-api-pricing-2026 . Not readable in the fetch: Mixkit licence text, Internet Archive rights statement of the Prelinger collection.
- Density numbers in 6.a come from read-only gets of QA plans and timelines (scripts in the scratchpad `media_sourcing_r422/`), no media copied.
