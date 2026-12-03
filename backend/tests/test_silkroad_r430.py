"""R430 (docs/SILKROAD_FINDINGS_R430.md): what the owner's Silk Road QA video taught. Deterministic and offline: the saved plan of that video (tests/fixtures/silkroad_r430), invented pictures, stubbed
searches and a stubbed reviewer; no model, no network, USD 0.

Pinned: the maps of a place-heavy history video resolve (Xi'an, Hexi Corridor, empires pinned on their capitals) with Wikidata blocked; a pin that cannot be placed is left out instead of losing the map; one
picture is not every backdrop (cap, never in a row, never next to its own sharp scene, never a diagram or an illustration); a timeline with one date twice is merged or becomes a title; a chain of empires is a
route map; the reviewer's second choices (an illustration, a diagram) are used only when nothing exact exists; a long run of names has a broader name to search; a visual video of a minute has 9 beats; and
with the knobs off every one of these is exactly what it was."""
import copy
import io
import json
import os
import sys

import pytest
from PIL import Image

from common import ai_knobs
from engine import backdrop_plan, media_trace, plan as plan_mod, query_rewrite as qr, scene_checks_r430 as checks, stock, style_plan
from engine.scenes.elements import _resolve as R, maps
from engine.scenes.registry import PrepareCtx
from engine.stock import FetchError

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import silkroad_replay_r430 as replay  # noqa: E402


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    from engine import qa_defects_r449 as q9
    monkeypatch.setattr(q9, "PACE_MAX_S", 1e9)   # R449: the pacing repair (a title scene becomes a picture) is tested in test_qa_defects_r449.py; this replay counts the text cards of the video as R430 made them
    ai_knobs.set({})
    monkeypatch.setattr(R, "_http_json", lambda *a, **k: (_ for _ in ()).throw(R.ResolveError("no network in tests")))
    yield
    ai_knobs.set({})


def on(**kw):
    ai_knobs.set({"sourcing_v2_on": True, "maps_v2_on": True, "media_invariant_on": True, **kw})


def ctx():
    return PrepareCtx(video_id="t", beat_id="b", narration="", duration=9.0, sources=[], language="en", region=None, media_items=[], frame={}, video_assets=[])


# ----------------------------------------------------------------------------- 1. maps
@pytest.mark.parametrize("name", ["Xi'an", "Chang'an", "Hexi Corridor", "Taklamakan Desert", "Pamir Mountains", "Bactria", "Sogdia", "Han", "Kushan", "Parthia", "Rome's eastern provinces", "Constantinople", "Merv", "Palmyra"])
def test_the_places_of_the_silk_road_resolve_offline_for_a_v2_map(name):
    e = R.resolve_marine(name, "point")
    assert e["t"] == "point" and -180 <= e["lon"] <= 180 and -90 <= e["lat"] <= 90
    assert R.resolve_marine(name, "any")["t"] == "frame"


def test_a_v1_map_resolves_exactly_what_it_did_before_the_gazetteer_is_not_read_by_resolve_offline():
    with pytest.raises(R.NotFound):
        R.resolve_offline("Xi'an", "point")
    with pytest.raises(R.ResolveError):
        maps.prepare({"mode": "route", "stops": ["Xi'an", "Venice"]}, ctx())     # knob off: the saved QA failure, byte for byte


def test_the_two_maps_of_the_owners_video_prepare_with_the_network_blocked():
    on()
    plan = replay.load()["plan"]
    for b in plan["beats"]:
        if b["scene"]["type"] == "map":
            patch = maps.prepare(dict(b["scene"]["props"]), ctx())
            clean = maps.sanitize({**b["scene"]["props"], **patch})
            assert len(clean["resolved"]) == len(maps.needed(clean)) and patch["v2"] is True


def test_a_pin_that_cannot_be_placed_is_left_out_when_two_places_remain_else_the_map_falls_back():
    on()
    out = maps.prepare({"mode": "points", "points": ["Cairo", "Zzyzx Qwerty", "Paris"]}, ctx())
    assert [p["name"] for p in out["points"]] == ["Cairo", "Paris"] and "point|Zzyzx Qwerty" not in out["resolved"]
    out = maps.prepare({"mode": "route", "stops": ["Paris", "Zzyzx Qwerty", "Lyon"]}, ctx())
    assert out["stops"] == ["Paris", "Lyon"]
    with pytest.raises(R.ResolveError):
        maps.prepare({"mode": "route", "stops": ["Paris", "Zzyzx Qwerty"]}, ctx())
    ai_knobs.set({})                                                           # knob off: any unplaceable name loses the map, as before
    with pytest.raises(R.ResolveError):
        maps.prepare({"mode": "points", "points": ["Cairo", "Zzyzx Qwerty", "Paris"]}, ctx())


# ----------------------------------------------------------------------------- 2. backdrops
def sc(i, typ, **props):
    return {"id": "b%d" % i, "type": typ, "start": float(i) * 4, "duration": 4.0, "props": props}


def plan_for(n, **kw):
    return {"mood": "calm", "beats": [{"id": "b%d" % i, "narration": "x"} for i in range(n)], **kw}


def bds(scenes):
    return [(s["props"].get("backdrop") or {}).get("kind") for s in scenes]


def test_one_picture_is_not_every_backdrop_with_one_photo_it_backs_no_scene_it_is_shown_sharp_once():
    scenes = [sc(0, "title", title="a"), sc(1, "title", title="b"), sc(2, "image", asset="p0"), sc(3, "title", title="c"), sc(4, "title", title="d"), sc(5, "timeline", title="e")]
    old = copy.deepcopy(scenes)
    backdrop_plan.assign(old, plan_for(6), all_text=True)
    assert bds(old) == ["photo", "photo", None, "photo", "photo", "photo"]       # before: the same picture behind every text scene
    backdrop_plan.assign(scenes, plan_for(6), all_text=True, spread=True)
    kinds = bds(scenes)
    assert "photo" not in kinds and kinds[2] is None and all(k in ("gradient", "loop") for i, k in enumerate(kinds) if i != 2)
    two = [sc(0, "image", asset="p0"), sc(1, "title", title="a"), sc(2, "title", title="b"), sc(3, "title", title="c"), sc(4, "image", asset="p4"), sc(5, "title", title="d")]
    backdrop_plan.assign(two, plan_for(6), all_text=True, spread=True)
    k2 = bds(two)
    used = [s_["props"]["backdrop"]["asset"] for s_ in two if (s_["props"].get("backdrop") or {}).get("kind") == "photo"]
    sharp = {"p0": 0, "p4": 4}
    assert sorted(used) == ["p0", "p4"]                                           # two pictures: one use each
    assert all(abs(i - sharp[s_["props"]["backdrop"]["asset"]]) >= 2 for i, s_ in enumerate(two) if (s_["props"].get("backdrop") or {}).get("kind") == "photo")   # never next to its own sharp scene


def test_with_three_pictures_each_backs_at_most_two_scenes_and_never_two_in_a_row():
    scenes = [sc(0, "image", asset="p0"), sc(1, "title", title="a"), sc(2, "title", title="b"), sc(3, "image", asset="p3"), sc(4, "title", title="c"), sc(5, "title", title="d"), sc(6, "image", asset="p6"),
              sc(7, "title", title="e"), sc(8, "title", title="f"), sc(9, "title", title="g"), sc(10, "title", title="h")]
    backdrop_plan.assign(scenes, plan_for(11), all_text=True, spread=True)
    used = [(s["props"]["backdrop"].get("asset"), i) for i, s in enumerate(scenes) if s.get("type") == "title"]
    counts = {}
    for a, i in used:
        if a:
            counts[a] = counts.get(a, 0) + 1
    assert max(counts.values()) <= 2
    for (a1, i1), (a2, i2) in zip(used, used[1:]):
        assert not (a1 and a1 == a2 and i2 - i1 <= 1)
    assert any(a is None for a, _ in used)                                      # the spare ones got a loop or the procedural background


def test_a_picture_marked_as_a_diagram_a_map_a_drawing_or_an_illustration_is_never_a_backdrop():
    for kind in ("diagram", "map", "drawing", "illustrative"):
        scenes = [sc(0, "image", asset="p0", pic_kind=kind), sc(1, "title", title="a"), sc(2, "title", title="b"), sc(3, "title", title="c")]
        backdrop_plan.assign(scenes, plan_for(4), all_text=True, spread=True)
        assert all(k != "photo" for k in bds(scenes[1:])), kind
        s2 = [sc(0, "image", asset="p0", pic_kind=kind), sc(1, "title", title="a")]
        backdrop_plan.assign(s2, plan_for(2), all_text=True)                    # (the mark is honoured with the policy off too: it only exists with the knob on)
        assert bds(s2)[1] != "photo"


def test_the_fallback_background_keeps_to_the_palette_of_the_videos_own_background():
    scenes = [sc(0, "title", title="a")]
    backdrop_plan.assign(scenes, plan_for(1, background={"style": "gas", "palette": "ocean"}), all_text=True, spread=True)
    assert scenes[0]["props"]["backdrop"]["kind"] == "gradient" and scenes[0]["props"]["backdrop"]["palette"] == "ocean"
    from engine import backdrop
    assert backdrop.gradient_spec(scenes[0]["props"]["backdrop"]).palette == "ocean"
    assert backdrop.gradient_spec({"kind": "gradient", "seed": 3}).palette == "midnight"           # no palette: as before
    off = [sc(0, "title", title="a")]
    backdrop_plan.assign(off, plan_for(1, background={"palette": "ocean"}), all_text=True)
    assert "palette" not in off[0]["props"]["backdrop"]                                             # policy off: the backdrop dict is what it was


# ----------------------------------------------------------------------------- 3. scene checks
def beat(typ, **props):
    return {"narration": "n", "scene": {"type": typ, "props": props}}


def test_a_timeline_with_one_date_twice_becomes_a_title_with_the_date_as_its_second_line():
    beats = [beat("timeline", title="The sea wins, the land road fades", events=[{"date": "Mid-15th c.", "label": "The sea had won"}, {"date": "Mid-15th c.", "label": "The land road faded"}])]
    rep = checks.fix_timelines(beats)
    assert rep == {"timelines_merged": 0, "timelines_retyped": 1}
    assert beats[0]["scene"] == {"type": "title", "props": {"title": "The sea wins, the land road fades", "subtitle": "Mid-15th c."}}


def test_a_timeline_keeps_its_distinct_dates_and_merges_only_the_repeats():
    beats = [beat("timeline", title="t", events=[{"date": "114 BCE", "label": "a"}, {"date": "1453", "label": "b"}, {"date": "1453", "label": "c"}]),
             beat("timeline", title="u", events=[{"date": "1", "label": "a"}, {"date": "2", "label": "b"}])]
    keep = copy.deepcopy(beats[1])
    rep = checks.fix_timelines(beats)
    assert rep == {"timelines_merged": 1, "timelines_retyped": 0}
    assert beats[0]["scene"]["props"]["events"] == [{"date": "114 BCE", "label": "a"}, {"date": "1453", "label": "b; c"}] and beats[1] == keep


def chain(*labels):
    ids = [str(i) for i in range(len(labels))]
    return {"title": "Along the road", "nodes": [{"id": i, "label": l} for i, l in zip(ids, labels)], "edges": [[a, b] for a, b in zip(ids, ids[1:])], "style": "pills"}


def test_a_chain_of_empires_and_a_port_is_a_route_map_a_chain_of_ideas_stays_a_diagram():
    on()
    beats = [beat("title", title="x"), beat("diagram", **chain("Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice")), beat("title", title="y")]
    rep = checks.flow_to_route(beats)
    assert rep == {"flows_to_route": 1, "flows_kept": 0}
    sc_ = beats[1]["scene"]
    assert sc_["type"] == "map" and sc_["props"]["mode"] == "route" and sc_["props"]["stops"] == ["Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice"] and sc_["props"]["v2"] is True
    assert len(sc_["props"]["resolved"]) == 5
    ideas = [beat("diagram", **chain("Plan", "Build", "Test", "Ship"))]
    assert checks.flow_to_route(ideas)["flows_kept"] == 1 and ideas[0]["scene"]["type"] == "diagram"
    branching = chain("Han", "Kushan", "Parthia")
    branching["edges"] = [["0", "1"], ["0", "2"]]
    b2 = [beat("diagram", **branching)]
    assert checks.flow_to_route(b2) == {"flows_to_route": 0, "flows_kept": 0} and b2[0]["scene"]["type"] == "diagram"


def test_a_route_is_not_made_between_two_maps_nor_past_the_cap_and_the_pass_never_raises():
    maps_ = [beat("map", mode="route", stops=["Paris", "Lyon"])]
    beats = maps_ + [beat("diagram", **chain("Han", "Kushan", "Parthia"))] + copy.deepcopy(maps_)
    assert checks.flow_to_route(beats)["flows_kept"] == 1
    many = [beat("map", mode="route", stops=["Paris", "Lyon"]), beat("title", title="a")] * 5 + [beat("diagram", **chain("Han", "Kushan", "Parthia")), beat("title", title="z")]
    assert checks.flow_to_route(many, short=False)["flows_kept"] == 1
    assert checks.settle([{"scene": None}, {"narration": "x"}], short=False) is not None


def test_the_director_pass_is_behind_the_media_invariant_knob():
    assert checks.enabled() is False
    on()
    assert checks.enabled() is True


# ----------------------------------------------------------------------------- 4. the reviewer and the waterfall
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
    class W:
        pass
    w = W()
    w.ov, w.unsplash, w.shown, w.verdicts = {}, [], [], []
    monkeypatch.setattr(stock, "_wiki_group", lambda q, n, a, **kw: [])
    monkeypatch.setattr(stock, "openverse_search", lambda q, fetch=None, key="", relaxed=None: [dict(c) for c in w.ov.get(q, [])])
    monkeypatch.setattr(stock, "unsplash_search", lambda q, key, fetch, **kw: [dict(c) for c in w.unsplash])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)

    def review(group, narration, alt, query, *, fetch_bytes_fn=None):
        w.shown.append([c["id"] for c in group])
        pick = w.verdicts.pop(0) if w.verdicts else None
        if pick is None:
            return None, "none", 0.001, list(range(len(group)))
        idx, verdict = pick
        group[idx]["_verdict"] = verdict
        return idx, "because", 0.001, list(range(len(group)))

    w.run = lambda **kw: stock.scout_reviewed("traditional Arab dhow Arabian Sea", "Arab sailors ran the Maritime Silk Road.", "Dhow, Arabian Sea", unsplash_key="k", fetch_bytes_fn=lambda u, **k: JPEG, review=review, aspect="16:9", **kw)
    return w


def variants():
    return qr.variants("traditional Arab dhow Arabian Sea", "Dhow, Arabian Sea", "Arab sailors ran the Maritime Silk Road.", broaden=True)


ILLUSTRATIVE = {"fit": "illustrative", "kind": "photo"}
EXACT = {"fit": "exact", "kind": "photo"}


def test_an_illustration_is_a_second_choice_the_search_goes_on_and_a_better_picture_wins(world):
    on()
    v = variants()
    world.ov = {v[0]: [cand("openverse", 1, id="hotel")], v[1]: [cand("openverse", 2, id="museum-dhow")]}
    world.verdicts = [(0, ILLUSTRATIVE), (0, EXACT)]
    out = world.run()
    assert out["chosen"] == "openverse:museum-dhow" and "pic_kind" not in out and len(world.shown) == 2


def test_with_nothing_exact_anywhere_the_second_choice_is_used_and_marked(world):
    on()
    world.ov = {"traditional Arab dhow Arabian Sea": [cand("openverse", 1, id="hotel")]}
    world.verdicts = [(0, ILLUSTRATIVE)]
    media_trace.begin()
    out = world.run()
    tr = media_trace.end(True)
    assert out["chosen"] == "openverse:hotel" and out["pic_kind"] == "illustrative" and out["jpeg"]
    assert tr["src"]["review"]["out"] == "picked_second" and tr["src"]["review"]["kind"] == "illustrative"
    assert len(world.shown) <= stock.WATERFALL_MAX_REVIEWS


def test_a_diagram_loses_to_an_illustrative_photograph_and_a_drawing_is_used_only_when_all_else_is_rejected(world):
    on()
    v = variants()
    world.ov = {v[0]: [cand("openverse", 1, id="plan")], v[1]: [cand("openverse", 2, id="hotel")]}
    world.verdicts = [(0, {"fit": "exact", "kind": "diagram"}), (0, ILLUSTRATIVE)]
    out = world.run()
    assert out["chosen"] == "openverse:hotel" and out["pic_kind"] == "illustrative"
    world.verdicts = [(0, {"fit": "exact", "kind": "drawing"})]
    world.ov = {variants()[0]: [cand("openverse", 1, id="plan")]}
    out = world.run()
    assert out["pic_kind"] == "drawing"


def test_an_exact_photograph_ends_the_search_at_once_and_a_reviewer_that_never_says_fit_means_exact(world):
    on()
    world.ov = {"traditional Arab dhow Arabian Sea": [cand("openverse", 1, id="dhow")]}
    world.verdicts = [(0, EXACT)]
    out = world.run()
    assert out["chosen"] == "openverse:dhow" and "pic_kind" not in out and len(world.shown) == 1
    assert stock.verdict_kind(None) == "" and stock.verdict_kind({}) == ""
    assert stock.parse_review_v2('{"choice": 2, "reason": "x"}', 3) == (1, "x", {"fit": "exact", "kind": "photo"})
    assert stock.parse_review_v2('{"choice": 1, "fit": "illustrative", "kind": "Diagram", "reason": "x"}', 3)[2] == {"fit": "illustrative", "kind": "diagram"}
    assert stock.parse_review_v2('{"choice": 0, "fit": "weird", "kind": "weird", "reason": "x"}', 3) == (None, "x", {"fit": "exact", "kind": "photo"})


def test_the_reviewer_is_asked_with_the_new_rules_only_when_the_knob_is_on(monkeypatch):
    seen = []
    monkeypatch.setattr(stock, "llm_review", lambda cands, n, a, q, **kw: seen.append(kw.get("system")) or (None, "", 0.0, []))
    stock.review_photos([], "n", "a", "q")
    on()
    stock.review_photos([], "n", "a", "q")
    assert seen[0] is None and seen[1] is stock.REVIEW_SYSTEM_V2
    assert "PHOTOGRAPH" in stock.REVIEW_SYSTEM_V2 and "diagram" in stock.REVIEW_SYSTEM_V2 and "period" in stock.REVIEW_SYSTEM_V2 and "illustrative" in stock.REVIEW_SYSTEM_V2
    assert "fit" not in stock.REVIEW_SYSTEM and "diagram" not in stock.REVIEW_SYSTEM


def test_the_llm_review_stores_the_verdict_on_the_chosen_candidate_and_the_old_prompt_stores_nothing(monkeypatch):
    cs = [cand("openverse", 1), cand("openverse", 2)]
    monkeypatch.setattr(stock, "_thumb_jpeg", lambda raw: raw)
    complete = lambda system, user, **kw: ('{"choice": 2, "fit": "illustrative", "kind": "photo", "reason": "r"}', {"cost_usd": 0.001})   # noqa: E731
    idx, reason, cost, shown = stock.llm_review(cs, "n", "a", "q", fetch_bytes_fn=lambda u, **k: b"x", complete=complete, system=stock.REVIEW_SYSTEM_V2)
    assert idx == 1 and cs[1]["_verdict"] == {"fit": "illustrative", "kind": "photo"} and "_verdict" not in cs[0]
    cs2 = [cand("openverse", 1)]
    stock.llm_review(cs2, "n", "a", "q", fetch_bytes_fn=lambda u, **k: b"x", complete=lambda s, u, **kw: ('{"choice": 1, "reason": "r"}', {"cost_usd": 0.001}))
    assert "_verdict" not in cs2[0]
    assert "_verdict" not in stock.public_meta({**cs[1]})


def test_candidates_whose_title_says_diagram_drawing_or_map_come_after_the_photographs():
    group = [cand("openverse", 1, alt="Apollo-Saturn V vehicle configuration diagram"), cand("openverse", 2, alt="Apollo 11 Saturn V launch"), cand("openverse", 3, id="Saturn V line drawing.svg"),
             cand("openverse", 4, alt="Liftoff of Apollo 11"), cand("openverse", 5, alt="Map of the Silk Road")]
    assert [c["id"] for c in stock.photos_first(group)] == ["o2", "o4", "o1", "Saturn V line drawing.svg", "o5"]
    assert stock.photos_first([]) == []
    assert [c["id"] for c in stock.photos_first([cand("openverse", 1), cand("openverse", 2)])] == ["o1", "o2"]


def test_a_second_choice_picture_says_so_in_its_lower_third_and_only_the_illustrative_one_does():
    scenes = [sc(0, "image", asset="a", alt="Dhow", pic_kind="illustrative"), sc(8, "image", asset="b", alt="Dhow", pic_kind="diagram"), sc(16, "image", asset="c", alt="Dhow")]
    for s in scenes:
        s["duration"] = 8.0
        s["start"] = s["start"] * 10
    plan = {"visual_style": "documentary", "beats": [{"id": s["id"], "narration": "x"} for s in scenes]}
    style_plan.assign(scenes, plan)
    lts = [(s["props"].get("overlay") or {}).get("lt") for s in scenes]
    assert lts[0] and lts[0]["b"] == "Illustrative image"
    assert not lts[1] or "b" not in lts[1]
    assert not lts[2] or "b" not in lts[2]


# ----------------------------------------------------------------------------- 5. names, density
def test_a_long_run_of_names_has_a_broader_name_to_search():
    e = qr.entities("Han Great Wall Gansu desert", "Han Great Wall, Gansu desert", "Around 114 BCE, the Han extended the Great Wall.")[0]
    assert qr.broader(e) == ["Han Great Wall", "Great Wall"]
    e2 = qr.entities("Arabian Sea Indian Ocean dhow", "Arabian Sea Indian Ocean", "")[0]
    assert qr.broader(e2) == ["Arabian Sea", "Indian Ocean"]
    short = qr.entities("Great Wall", "", "")[0]
    assert qr.broader(short) == []


def test_the_third_variant_is_the_broader_name_only_when_asked_and_only_when_the_ladder_had_a_gap():
    args = ("Han Great Wall Gansu desert", "Han Great Wall, Gansu desert", "Around 114 BCE, the Han extended the Great Wall.")
    assert qr.variants(*args) == ["Han Great Wall Gansu desert", "Han Great Wall Gansu"]
    assert qr.variants(*args, broaden=True) == ["Han Great Wall Gansu desert", "Han Great Wall Gansu", "Great Wall"]
    full = ("traditional Arab dhow Arabian Sea", "Dhow, Arabian Sea", "")
    assert qr.variants(*full) == qr.variants(*full, broaden=True) and len(qr.variants(*full)) == 3


def test_the_wikipedia_route_tries_the_sub_names_when_the_full_names_found_nothing():
    from engine import wiki_media
    asked = []

    def fetch(url, *a, **k):
        asked.append(url)
        return {"query": {"search": [], "pages": {}}}
    out = wiki_media.candidates("Han Great Wall Gansu desert", "Han Great Wall, Gansu desert", "The Han extended the Great Wall.", aspect="16:9", fetch=fetch)
    assert out == []
    phrases = " ".join(asked)
    assert "Great+Wall" in phrases and len(asked) <= 2 * (wiki_media.MAX_LOOKUPS + wiki_media.MAX_BROAD_LOOKUPS)


def test_a_visual_video_of_a_minute_has_nine_beats_not_six_with_the_knob_and_longer_ones_scale():
    assert [plan_mod.expected_beats(m) for m in (1.0, 2.0, 3.0)] == [6, 12, 18]
    assert plan_mod.expected_beats(1.0, 4) == 4 and plan_mod.expected_beats(0.5) == 3
    ai_knobs.set({"sourcing_v2_on": True})
    assert [plan_mod.expected_beats(m) for m in (1.0, 2.0, 3.0)] == [9, 17, 26]
    assert plan_mod.expected_beats(1.0, 4) == 4 and plan_mod.expected_beats(0.5) == 3           # the person's photos and short-form keep their own rhythm


def test_the_visual_topic_note_says_the_density_and_the_rule_for_maps_diagrams_and_timelines_only_with_the_knob():
    from engine.v3.prompts import genres
    from engine.v3.prompts.case import Case
    off = genres._visual_note(Case())
    ai_knobs.set({"sourcing_v2_on": True})
    new = genres._visual_note(Case())
    assert off.startswith("VISUAL TOPIC: most beats carry a real picture") and off != new
    assert "every 7 seconds" in new and "never for a list of places or empires" in new and "three or more different dates" in new


# ----------------------------------------------------------------------------- 6. the replay of the owner's video
def test_the_replay_of_the_owners_video_before_and_after():
    rep = replay.main()
    b, a, ai = rep["before"], rep["after_dhow_exact"], rep["after_dhow_illustrative"]
    assert (b["maps"], b["distinct_pictures"], b["photo_backdrops"], b["text_cards"]) == (0, 1, 4, 5)       # what QA made: the same photo behind four scenes, no map, five text cards
    assert rep["scene_checks"] == {"timelines_merged": 0, "timelines_retyped": 1, "flows_to_route": 1, "flows_kept": 0}
    assert rep["maps_failed_after"] == [] and rep["beat_types_after"] == ["map", "image", "map", "map", "image", "title"]
    assert (a["maps"], a["photo_backdrops"], a["text_cards"], a["distinct_pictures"]) == (3, 0, 2, 1)       # one picture is shown sharp once, not blurred behind the other scenes
    assert ai["photo_backdrops"] == 0 and ai["backdrop_kinds"].get("gradient") == 2                        # an illustration is never reused: the procedural background fits the topic
    assert rep["expected_beats_60s"] == {"before": 6, "after": 9}
    assert rep["queries"]["cb46acc8"]["after"][-1] == "Great Wall"
