"""R427 (docs/SOURCING_V2_R427.md). Slice S4: the deterministic query rewrite, the relaxed Openverse filters with the documented licence set, and the sourcing waterfall (knob `sourcing_v2_on`).
Deterministic: no model, no network (the searches, the reviewer and the downloads are stand-ins), saved plan text only (tests/fixtures/media_invariant_r424)."""
import io
import json
import os
import random
import string

import pytest
from PIL import Image

from common import ai_knobs, plans
from engine import assets, media_trace, query_rewrite as qr, stock
from engine.netsafe import FetchError

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424")


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


def on(**kw):
    ai_knobs.set({"sourcing_v2_on": True, **kw})


def beats_of(name):
    p = json.load(open(os.path.join(FIX, name + ".json")))
    return [(b["scene"]["props"]["image_query"], b["scene"]["props"].get("alt", ""), b.get("narration", "")) for b in p["beats"] if b["scene"]["type"] == "image"]


# ----------------------------------------------------------------------------- the rewrite
@pytest.mark.parametrize("query,alt,narration,expected", [
    ("Indian subcontinent from space", "Satellite view of India and South Asia", "It stretches roughly 3,200 kilometres from north to south.", ["Indian subcontinent from space", "Indian subcontinent space", "Indian subcontinent"]),
    ("Andaman Islands tropical beach", "Sandy beach in the Andaman Islands", "Far out in the ocean, the Andaman and Nicobar Islands sit southeast.", ["Andaman Islands tropical beach", "Andaman Islands beach", "Andaman Islands"]),
    ("Indian army soldiers parade", "Indian army troops marching in a parade", "Britain merged the old armies into one Army of India.", ["Indian army soldiers parade", "Indian army soldiers", "Indian army"]),
    ("Warsaw 1939", "Warsaw in September 1939", "In September 1939 Germany invaded Poland.", ["Warsaw 1939", "Warsaw"]),
    ("Hitler portrait", "Portrait of Adolf Hitler", "Hitler had come to power in 1933.", ["Hitler portrait", "Adolf Hitler portrait", "Adolf Hitler"]),
    ("1930s dictator speech crowd", "A dictator speaking to a crowd", "The war grew out of the politics of the nineteen thirties.", ["1930s dictator speech crowd", "dictator speech crowd", "dictator speaking"]),
    ("USS Missouri 1945", "The surrender ceremony on USS Missouri", "Japan surrendered aboard a battleship in Tokyo Bay.", ["USS Missouri 1945", "USS Missouri"]),
    ("Berlin 1945 ruins", "Ruins of Berlin", "Europe lay in ruins and was divided.", ["Berlin 1945 ruins", "Berlin ruins", "Berlin"]),
])
def test_the_rewrite_keeps_the_entity_and_drops_what_kills_recall(query, alt, narration, expected):
    assert qr.variants(query, alt, narration) == expected


def test_a_lone_capital_at_the_start_is_a_name_only_when_it_is_never_written_in_lower_case():
    names = lambda q, a="", n="": [e.text for e in qr.entities(q, a, n)]   # noqa: E731
    assert "Sandy" not in names("Sandy beach", "Sandy beach in the Andaman Islands")          # a common word (adjective list)
    assert "Tea" not in names("Tea garden terraces", "Tea garden", "Darjeeling tea became its first indication")   # written in lower case in the narration
    assert names("Darjeeling tea plantation hills") == ["Darjeeling"]
    assert names("Warsaw 1939") == ["Warsaw"]                                                  # the whole query bar the year
    assert names("The war began", "", "In September 1939 Germany invaded Poland.") == []        # a month is a qualifier, an entity found only in the narration is not returned
    assert qr.entities("Pearl Harbor", "", "On seven December 1941 Japan attacked Pearl Harbor.")[0].count == 2


def test_years_are_qualifiers_not_entities_and_the_alt_runs_lose_their_leading_common_word():
    assert [e.text for e in qr.entities("Berlin 1945 ruins", "Ruins of Berlin")] == ["Berlin"]
    assert qr.years("Berlin 1945 ruins and 1930s crowds") == ["1945", "1930s"]
    assert [e.text for e in qr.entities("x", "Portrait of Adolf Hitler")] == ["Adolf Hitler"]


def test_names_match_across_accents_hyphens_and_dashes():
    assert qr.norm("Molotov–Ribbentrop Pact") == qr.norm("Molotov-Ribbentrop pact") == "molotov ribbentrop pact"
    assert qr.norm("Zoë São Paulo") == "zoe sao paulo"


def test_the_rewrite_is_bounded_never_repeats_never_empty_and_never_raises():
    rng = random.Random(427)
    words = ["India", "satellite", "view", "of", "Paris", "1939", "beautiful", "the", "Hitler", "portrait", "sea", "Mount", "Everest", "", "x"]
    for _ in range(300):
        q = " ".join(rng.choice(words) for _ in range(rng.randint(0, 9)))
        a = " ".join(rng.choice(words) for _ in range(rng.randint(0, 6)))
        v = qr.variants(q, a, a + " " + q)
        assert len(v) <= qr.MAX_VARIANTS and len({qr.norm(x) for x in v}) == len(v) and all(len(x) <= 120 for x in v)
        assert not q.strip() or v[0] == " ".join(q.split())
    assert qr.variants("", "", "") == []
    junk = "".join(rng.choice(string.printable) for _ in range(500))
    assert len(qr.variants(junk, junk, junk)) <= 3


def test_every_picture_query_of_the_two_saved_plans_gets_the_original_first_and_at_most_three():
    for plan in ("india_plan", "ww2_plan"):
        for q, a, n in beats_of(plan):
            v = qr.variants(q, a, n)
            assert v[0] == q and 1 <= len(v) <= 3


# ----------------------------------------------------------------------------- knobs
def test_the_knobs_default_to_the_stage_and_by_sa_is_off_everywhere(monkeypatch):
    monkeypatch.delenv("PLANS_SOURCING_V2_DEFAULT", raising=False)
    c = plans.clean_config({})
    assert c["sourcing_v2_on"] is False and c["sourcing_allow_by_sa"] is False   # no variable at all: off (production, tests, scripts)
    monkeypatch.setenv("PLANS_SOURCING_V2_DEFAULT", "1")
    c = plans.clean_config({})
    assert c["sourcing_v2_on"] is True and c["sourcing_allow_by_sa"] is False   # QA: v2 on, share-alike still off
    assert plans.clean_config({"sourcing_v2_on": False})["sourcing_v2_on"] is False   # a stored value wins
    monkeypatch.setenv("PLANS_SOURCING_V2_DEFAULT", "0")
    assert plans.clean_config({})["sourcing_v2_on"] is False and plans.clean_config({"sourcing_v2_on": True})["sourcing_v2_on"] is True


def test_the_knobs_travel_with_the_plan_and_only_a_real_true_switches_anything():
    assert ai_knobs.from_config({"sourcing_v2_on": True, "sourcing_allow_by_sa": False}) == {"sourcing_v2_on": True}
    assert ai_knobs.from_config({"sourcing_v2_on": "yes", "sourcing_allow_by_sa": 1}) == {}
    ai_knobs.set({"sourcing_v2_on": True, "sourcing_allow_by_sa": True})
    assert ai_knobs.on("sourcing_v2_on") and ai_knobs.on("sourcing_allow_by_sa")


def test_the_stage_default_is_on_for_qa_and_off_for_production():
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plans_feature.py")).read()
    assert 'env["PLANS_SOURCING_V2_DEFAULT"] = "0" if is_prod else "1"' in src
    adm = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "plans_admin.py")).read()
    assert adm.count("PLANS_SOURCING_V2_DEFAULT") == 2


# ----------------------------------------------------------------------------- relaxed Openverse filters
def ov(i, lic="by", w=3000, h=2000, filetype="jpg", url=None, **kw):
    return {"id": f"o{i}", "title": f"Title {i}", "url": url or f"https://img.example/{i}.jpg", "thumbnail": f"https://img.example/t{i}.jpg", "license": lic, "license_version": "4.0", "license_url": f"https://creativecommons.org/licenses/{lic}/4.0/",
            "creator": f"Bob {i}", "foreign_landing_url": f"https://example.org/{i}", "attribution": f'"Title {i}" by Bob {i} is licensed under {lic}', "width": w, "height": h, "filetype": filetype, **kw}


def run_ov(results, aspect="9:16", by_sa=False, query="q"):
    urls = []
    out = stock.openverse_search(query, lambda u, headers=None: (urls.append(u), {"results": results})[1], relaxed={"aspect": aspect, "by_sa": by_sa})
    return out, urls


def test_the_documented_licence_set_cc0_pdm_by_and_never_nc_nd_or_sa_without_its_knob():
    rs = [ov(1, "cc0"), ov(2, "pdm"), ov(3, "by"), ov(4, "by-sa"), ov(5, "by-nc"), ov(6, "by-nd"), ov(7, "by-nc-sa"), ov(8, "nc-sampling+"), ov(9, "sampling+")]
    out, urls = run_ov(rs)
    assert [c["id"] for c in out] == ["o1", "o2", "o3"] and "license=cc0%2Cpdm%2Cby&" in urls[0] and "license_type=commercial" in urls[0] and "mature=false" in urls[0]
    out, urls = run_ov(rs, by_sa=True)
    assert [c["id"] for c in out] == ["o1", "o2", "o3", "o4"] and "license=cc0%2Cpdm%2Cby%2Cby-sa&" in urls[0]
    assert assets.allowed_licenses() == ("cc0", "pdm", "by") and assets.allowed_licenses(True)[-1] == "by-sa"
    for lic in ("by-nc", "by-nd", "by-nc-nd", "by-nc-sa"):   # never, whatever the knob says
        assert run_ov([ov(1, lic)], by_sa=True)[0] == []


def test_the_relaxed_query_drops_the_size_filter_and_the_wide_filter_unless_the_video_is_landscape():
    _, vertical = run_ov([ov(1)], aspect="9:16")
    _, landscape = run_ov([ov(1)], aspect="16:9")
    _, legacy = [None, []]
    assert "size=large" not in vertical[0] and "aspect_ratio" not in vertical[0] and "extension=jpg%2Cjpeg%2Cpng" in vertical[0]
    assert "aspect_ratio=wide" in landscape[0] and "size=large" not in landscape[0]
    urls = []
    stock.openverse_search("q", lambda u, headers=None: (urls.append(u), {"results": []})[1])   # no `relaxed`: today's query, byte for byte
    assert "size=large" in urls[0] and "aspect_ratio=wide" in urls[0] and "extension" not in urls[0] and "license=cc0%2Cpdm%2Cby&" in urls[0]


@pytest.mark.parametrize("w,h,orient,ok", [
    (3000, 2000, "landscape", True), (1400, 800, "landscape", True), (1399, 900, "landscape", False), (1500, 799, "landscape", False), (2000, 1590, "landscape", True), (2000, 1650, "landscape", False),   # 1.26 passes, 1.21 does not
    
    (1200, 1800, "landscape", False),   # a portrait picture on a landscape video would be a thin slice
    (1200, 1800, "vertical", True), (2000, 2000, "vertical", True), (3000, 2000, "vertical", True), (900, 2400, "vertical", False), (790, 1500, "vertical", False),   # the short side must reach 800, the long side 1400
    (1500, 1500, "square", True), (3000, 1000, "square", False), (0, 0, "vertical", False),
])
def test_the_size_and_shape_bar(w, h, orient, ok):
    assert stock.relaxed_fits(w, h, orient) is ok


def test_a_vertical_video_gets_its_portrait_pictures_first_and_no_vector_file_at_all():
    rs = [ov(1, w=3000, h=2000), ov(2, w=1500, h=2200), ov(3, w=3000, h=2000, filetype="svg"), ov(4, w=2000, h=3000), ov(5, w=3000, h=2000, filetype="gif")]
    out, _ = run_ov(rs, aspect="9:16")
    assert [c["id"] for c in out] == ["o2", "o4", "o1"]
    out, _ = run_ov(rs, aspect="16:9")
    assert [c["id"] for c in out] == ["o1"]   # a landscape video: width over height 1.25 or more


def test_the_relaxed_candidate_carries_its_rights_record_and_the_legacy_one_does_not():
    out, _ = run_ov([ov(1, "cc0"), ov(2, "by"), ov(3, "by-sa")], by_sa=True)
    assert [c["rank"] for c in out] == ["A", "B", "S"] and out[1]["license_url"].startswith("https://creativecommons.org/")
    e = stock.ledger_entry(out[1])
    assert e["rank"] == "B" and e["license_url"] == out[1]["license_url"] and e["source"] == "openverse" and e["creator"] == "Bob 2" and e["attribution"]
    legacy = {"provider": "openverse", "id": "x", "alt": "t", "creator": "c", "license": "BY 4.0", "landing_url": "u", "attribution": "a"}
    assert stock.ledger_entry(legacy) == {"source": "openverse", "id": "x", "title": "t", "creator": "c", "license": "BY 4.0", "license_url": "", "landing_url": "u", "attribution": "a"}   # unchanged, byte for byte
    assert set(stock.public_meta(legacy)) == {"provider", "id", "thumb_url", "full_url", "width", "height", "creator", "creator_url", "landing_url", "license", "alt", "download_location", "attribution"}
    assert stock.public_meta(out[1])["rank"] == "B" and stock.public_meta(out[1])["license_url"]


# ----------------------------------------------------------------------------- the waterfall
def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (120, 150, 180)).save(b, "JPEG")
    return b.getvalue()


JPEG = _jpeg()


def cand(provider, i, **kw):
    base = {"provider": provider, "id": f"{provider[0]}{i}", "thumb_url": f"https://t/{provider}{i}", "full_url": f"https://f/{provider}{i}", "width": 3000, "height": 2000, "creator": f"Ana {i}", "creator_url": "",
            "landing_url": "", "license": "BY 4.0", "alt": "", "download_location": "", "attribution": "x"}
    return {**base, **kw}


@pytest.fixture
def world(monkeypatch):
    """`w.ov[query]`: what Openverse gives for a query (a list or an exception). `w.unsplash`. `w.verdict(group)`: the reviewer's choice. `w.asked`: [(source, query)]. `w.shown`: the groups the reviewer saw."""
    class W:
        pass
    w = W()
    w.ov, w.unsplash, w.asked, w.shown, w.broken, w.relaxed = {}, [], [], [], set(), []
    w.verdict = lambda group: 0

    def openverse(q, fetch=None, key="", relaxed=None):
        w.asked.append(("openverse", q))
        w.relaxed.append(relaxed)
        r = w.ov.get(q, [])
        if isinstance(r, Exception):
            raise r
        return [dict(c) for c in r]

    w.wiki = []
    w.wiki_calls = []
    monkeypatch.setattr(stock, "_wiki_group", lambda q, n, a, **kw: (w.wiki_calls.append((q, kw)), [dict(c) for c in w.wiki])[1])   # the Wikipedia route has its own tests (test_sourcing_wiki_r427.py): no network here
    w.archive, w.archive_calls = [], []
    monkeypatch.setattr(stock, "_archive_group", lambda q, n, a, **kw: (w.archive_calls.append((q, kw)), [dict(c) for c in w.archive])[1])   # the archives (S6) have their own tests (test_sourcing_archives_r427.py): no network here
    monkeypatch.setattr(stock, "openverse_search", openverse)
    monkeypatch.setattr(stock, "unsplash_search", lambda q, key, fetch, **kw: (w.asked.append(("unsplash", q)), [dict(c) for c in w.unsplash])[1])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)

    def review(group, narration, alt, query, *, fetch_bytes_fn=None):
        w.shown.append([c["id"] for c in group])
        v = w.verdict(group)
        if isinstance(v, Exception):
            raise v
        return v, "because", 0.001, list(range(len(group)))

    def fetch_bytes(url, **kw):
        if url in w.broken:
            raise FetchError("gone")
        return JPEG

    w.run = lambda query="Indian subcontinent from space", narration="It stretches roughly 3,200 kilometres.", alt="Satellite view of India", **kw: stock.scout_reviewed(
        query, narration, alt, unsplash_key="k", fetch_bytes_fn=fetch_bytes, review=kw.pop("review", review), **kw)
    return w


def test_with_the_knob_off_nothing_changes_the_legacy_search_runs_and_no_relaxed_filter_is_sent(world, monkeypatch):
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1)]}
    out = world.run(aspect="9:16")
    assert out["chosen"] == "openverse:o1" and world.relaxed == [None] and world.asked[0] == ("openverse", "Indian subcontinent from space")
    assert media_trace.current() is None
    assert "rank" not in out["entry"] and "license_url" in out["entry"]


def test_with_the_knob_on_the_original_query_goes_first_with_the_relaxed_filters_and_a_good_pick_ends_the_search(world):
    on()
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1, rank="B", license_url="https://cc/by")]}
    media_trace.begin()
    out = world.run(aspect="9:16")
    tr = media_trace.end(True)
    assert out["chosen"] == "openverse:o1" and world.asked == [("openverse", "Indian subcontinent from space")] and world.relaxed == [{"aspect": "9:16", "by_sa": False}]
    assert tr["q"] == ["Indian subcontinent from space", "Indian subcontinent space", "Indian subcontinent"]            # the variants are in the trace (S0)
    assert tr["src"]["openverse"]["cands"] == 1 and tr["src"]["openverse"]["relaxed"] is True and tr["src"]["review"]["via"] == "openverse" and tr["src"]["rewrite"]["n"] == 3
    assert out["entry"]["rank"] == "B" and out["review"]["cost_usd"] == pytest.approx(0.001)


def test_the_next_variant_is_asked_only_when_the_one_before_gave_nothing_the_reviewer_accepted(world):
    on()
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1)], "Indian subcontinent space": [cand("openverse", 2)], "Indian subcontinent": [cand("openverse", 3)]}
    world.verdict = lambda g: None if g[0]["id"] != "o3" else 0
    out = world.run()
    assert out["chosen"] == "openverse:o3" and [q for s, q in world.asked] == ["Indian subcontinent from space", "Indian subcontinent space", "Indian subcontinent"]
    assert world.shown == [["o1"], ["o2"], ["o3"]] and out["review"]["cost_usd"] == pytest.approx(0.003)


def test_a_variant_that_gives_only_pictures_already_seen_costs_no_second_review(world):
    on()
    same = [cand("openverse", 1)]
    world.ov = {"Indian subcontinent from space": same, "Indian subcontinent space": same, "Indian subcontinent": [cand("openverse", 9)]}
    world.verdict = lambda g: None if g[0]["id"] == "o1" else 0
    out = world.run()
    assert out["chosen"] == "openverse:o9" and world.shown == [["o1"], ["o9"]]


def test_the_last_resort_source_is_reached_only_when_nothing_else_suits_and_always_gets_its_review(world):
    on()
    world.ov = {q: [cand("openverse", i)] for i, q in enumerate(["Indian subcontinent from space", "Indian subcontinent space", "Indian subcontinent"], 1)}
    world.unsplash = [cand("unsplash", 1, license="Unsplash License", attribution="Photo by Ana 1 on Unsplash")]
    world.verdict = lambda g: None if g[0]["provider"] == "openverse" else 0
    out = world.run()
    assert out["chosen"] == "unsplash:u1" and out["credit"] == "Photo: Ana 1 / Unsplash"
    assert len(world.shown) == stock.WATERFALL_MAX_REVIEWS and world.shown[-1] == ["u1"]                     # three openverse variants, then the review kept in reserve for the last-resort source
    assert [s for s, _ in world.asked].count("openverse") == 3


def test_nothing_suitable_anywhere_is_rejected_all_with_every_candidate_kept_for_the_editor(world):
    on()
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1), cand("openverse", 2)]}
    world.unsplash = [cand("unsplash", 1)]
    world.verdict = lambda g: None
    media_trace.begin()
    out = world.run()
    tr = media_trace.end(False)
    assert out["jpeg"] is None and out["rejected_all"] is True and [c["id"] for c in out["candidates"]] == ["o1", "o2", "u1"] and "review_failed" not in out
    assert tr["src"]["review"]["out"] == "rejected_all" and tr["out"] == "lost"


def test_a_failing_reviewer_fails_closed_nothing_nobody_checked_is_used(world):
    on()
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1)]}
    world.verdict = lambda g: RuntimeError("model down")
    out = world.run()
    assert out["jpeg"] is None and out["review_failed"] is True and out["review"]["source"] == "review_failed"


def test_only_the_picture_the_reviewer_chose_is_downloaded_a_broken_one_moves_on_to_the_next_round(world):
    on()
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1), cand("openverse", 2)], "Indian subcontinent space": [cand("openverse", 3)]}
    world.verdict = lambda g: 1 if len(g) == 2 else 0
    world.broken = {"https://f/openverse2"}
    out = world.run()
    assert out["chosen"] == "openverse:o3" and world.shown == [["o1", "o2"], ["o3"]]


def test_a_source_that_fails_never_blocks_the_search(world):
    on()
    world.ov = {"Indian subcontinent from space": FetchError("504"), "Indian subcontinent space": [cand("openverse", 2)]}
    media_trace.begin()
    out = world.run()
    tr = media_trace.end(True)
    assert out["chosen"] == "openverse:o2" and tr["src"]["openverse"]["err"] == 1


def test_no_candidates_at_all_is_none_like_before_and_the_trace_says_why(world):
    on()
    media_trace.begin()
    assert world.run() is None
    tr = media_trace.end(False)
    assert tr["src"]["review"]["out"] == "no_candidates" and tr["att"] >= 4


def test_the_by_sa_knob_reaches_the_search(world):
    on(sourcing_allow_by_sa=True)
    world.ov = {"Indian subcontinent from space": [cand("openverse", 1)]}
    world.run(aspect="16:9")
    assert world.relaxed[0] == {"aspect": "16:9", "by_sa": True}


def test_the_beat_step_gives_the_waterfall_the_frames_shape_only_when_the_knob_is_on(monkeypatch):
    from engine.handlers import beat_handler
    seen = []
    monkeypatch.setattr(beat_handler.stock, "scout_reviewed", lambda *a, **k: (seen.append(k), None)[1])
    monkeypatch.setattr(beat_handler, "get_secret_param", lambda *a, **k: "")
    monkeypatch.setattr(beat_handler.catalog_pick.catalog, "enabled", lambda: False)
    monkeypatch.setattr(beat_handler.clip_config, "flag", lambda: False)
    monkeypatch.setattr(beat_handler.awsio, "put_json", lambda *a, **k: None)
    plan = {"frame": {"aspect": "9:16"}, "beats": []}
    beat = {"id": "b1", "narration": "x", "scene": {"type": "image", "props": {"image_query": "q", "alt": "a"}}}
    beat_handler.make_photo(plan, beat, "vid", "cost_usd")
    on()
    beat_handler.make_photo(plan, beat, "vid", "cost_usd")
    assert "aspect" not in seen[0] and seen[1]["aspect"] == "9:16"
