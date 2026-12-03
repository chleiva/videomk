# R427: sourcing v2, more real and correctly licensed pictures for videos with no upload (build log of slices S4 and S5)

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
3. Openverse with relaxed filters and up to three deterministic query variants (S4, `engine/query_rewrite.py`), one variant after the other, the next only when the one before gave nothing the reviewer accepted.
4. The last-resort source (Unsplash, on-frame credit), exactly as before.
5. Nothing verified: the R424 repair (map, merge, backdrop) takes over.
Each group is shown to the existing reviewer (`stock.review_photos`, Haiku vision) on its own, in that order; the first picture the reviewer accepts wins; only the picture it chose is downloaded (nothing nobody looked at is used; a
failing reviewer fails closed). At most 4 reviewer calls per picture (`WATERFALL_MAX_REVIEWS`), the last one kept in reserve for the last-resort source. Candidates of every group are kept (40 at most) for the editor's "choose another".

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
a vertical or square video, `aspect_ratio=wide`; added: `extension=jpg,jpeg,png`. Checked on the result (`relaxed_fits`): long side at least 1400 and short side at least 800 (the old bar was width 1600); a landscape video keeps the old shape bar (width
over height at least 1.3), a vertical video takes portrait, square and landscape pictures (0.5 to 2.4) and shows the portrait ones first, a square video 0.75 to 1.8; vector and animated files (svg, gif, tif) never. Each relaxed candidate carries its rights record
(`license_url`, rank A public domain or CC0, B CC BY, S CC BY-SA) into the ledger entry (`stock.ledger_entry`); legacy candidates have none of these fields and their entry is unchanged byte for byte.

**Cost**: query rewrite 0; Openverse calls are free; the reviewer calls are the existing Haiku checks (a fraction of a cent each), at most 4 per picture instead of 1 to 2.

**Tests** `backend/tests/test_sourcing_v2_r427.py` (S4 part): rewrite table and properties (300 random queries: bounded, no repeat, never raises), entity rules, the two saved plans, knob defaults per stage, licence set (nc/nd/sa never),
URL parameters with and without the knob, size and shape table, portrait first, rights record, the waterfall (variant order, no second review for pictures already seen, the last-resort reserve, fail closed, only the chosen picture downloaded,
a failing source never blocks), knob off = legacy call, the beat step passes the frame's shape only with the knob on.
