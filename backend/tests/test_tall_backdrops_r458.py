"""R458: the six TALL cartoon backdrops drawn in code (docs/TALL_BACKDROPS_R458.md; scripts/tall_backdrops_r458_art.py, scripts/tall_backdrops_r458_build.py).

They ship with the engine code, hold one to three characters and a board in 9:16 and in 4:5, keep their lower 40 percent free of objects, and are found for their topic by their own
keywords until their search vectors exist. Deterministic: no model, no network, USD 0.00.
"""
import json
import os
import sys

import pytest

from common import vector_catalog as vc
from engine import art_direction as ad, stage_plan, stand_zone as sz, vector_policy as vp

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, SCRIPTS)
import tall_backdrops_r458_art as art  # noqa: E402
import tall_backdrops_r458_build as tb  # noqa: E402

IDS = list(tb.ORDER)
TOPICS = {   # a request a creator could type -> the backdrop it names
    "How a city street comes alive in the morning": "tall_city_street", "Cómo cuidar el bosque y sus animales": "tall_forest_clearing",
    "Why the moon has craters and how rockets get there": "tall_moon_surface", "Five study tips before an exam at school": "tall_classroom",
    "A day in a fishing harbour with boats": "tall_harbour_quay", "Life in a small mountain village": "tall_mountain_village",
}


def embed(_q):
    return [1.0] + [0.0] * 1023


@pytest.fixture
def pending(monkeypatch):
    """The six items as they were before their search vectors were made (4 Dec 2026, `tall_backdrops_r458_build.py --vectors`): no vectors, found by keywords. The keyword road stays for the next
    item that ships before its vectors, so it is tested on this copy; the shipped index now carries the real vectors (see test_the_shipped_items_have_their_search_vectors)."""
    real = vc.load_index

    def load(*a, **k):
        idx = real(*a, **k)
        return {**idx, "items": [{**it, "vi": [], "vt": []} if it["id"] in IDS else it for it in idx["items"]]}
    monkeypatch.setattr(vc, "load_index", load)


def test_the_shipped_items_have_their_search_vectors():
    items = {it["id"]: it for it in vc.load_index(hidden=True)["items"]}
    dim = vc.load_index(hidden=True)["dim"]
    for sid in IDS:
        assert len(items[sid]["vi"]) == dim == len(items[sid]["vt"]) and items[sid].get("vectors") != "pending", sid


def test_six_backdrops_ship_with_the_code_and_are_what_the_code_draws():
    assert len(IDS) == 6 and tb.check() == 0
    total = 0
    for sid in IDS:
        folder = os.path.join(tb.ASSETS, sid)
        man = json.load(open(os.path.join(folder, "manifest.json")))
        assert man["aspect"] == [9, 16] and man["source_size"] == [1080, 1920] and 3 <= len(man["layers"]) <= 8
        assert [lay["z"] for lay in man["layers"]][0] == 0.0 and any(lay["z"] == 0.4 and lay["name"] in ("ground", "floor") for lay in man["layers"])   # the ground is at the depth the stand maths assume
        meta = json.load(open(os.path.join(folder, "meta.json")))
        assert meta["provenance"]["model"] == "none" and "no generated picture" in meta["provenance"]["source"] and meta["aspects"] == ["9:16"]
        for lay in man["layers"]:
            svg = open(os.path.join(folder, lay["file"]), encoding="utf-8").read()
            assert svg.startswith("<svg") and "<image" not in svg and "<text" not in svg and "href" not in svg       # shapes only: no embedded picture, no text, no link
        total += sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder))
    assert total < 400 * 1024                                                                     # the six packages together, inside the code zip


def test_the_catalog_lists_them_for_the_tall_shape_and_the_old_items_are_untouched():
    items = {it["id"]: it for it in vc.load_index(hidden=True)["items"]}
    assert len(items) == 183
    for sid in IDS:
        it = items[sid]
        assert it["aspects"] == ["9:16"] and not it.get("knob") and not it.get("disabled") and it["keywords"] and "rotate" not in it["motion"]
        assert vp.SCENE_SHAPE["4:5"] == "9:16"                                                    # so 4:5 takes them as a centre crop


@pytest.mark.parametrize("sid", IDS)
def test_one_to_three_characters_and_a_board_stand_on_it_in_both_tall_shapes(sid):
    z = sz.entry(sid)
    assert z["native"] == "9:16" and z["hazards"] == [] and z["ground"][0][0][1] == tb.GROUND_TOP > art.GY / art.H
    for aspect in ("9:16", "4:5"):
        for n in (1, 2, 3):
            assert sz.holds(sid, aspect, n)
            q = stage_plan.quality(sid, aspect, n)
            assert q and q["rel"] >= stage_plan.REL_FULL                                          # full-size figures, not shrunk to fit
            lay = sz.layout_for(sz._cast_props(sid, n), aspect)
            assert not lay.get("unplaced") and stage_plan.layout_problems(sid, aspect, lay) == []
    for aspect in ("16:9", "1:1"):
        assert not sz.holds(sid, aspect, 1)                                                       # never stretched to a wide shape
    plan = {"beats": [{"scene": {"type": "presenter", "props": sz._cast_props(sid, 3)}}]}
    assert sz.violations(plan, "9:16") == [] and sz.violations(plan, "4:5") == []


@pytest.mark.parametrize("sid", IDS)
def test_the_lower_forty_percent_is_flat_empty_ground(sid):
    """Below the stand zone's top there is no object: no dark outline of the scenery (only the pale texture of the floor), across the whole width."""
    import numpy as np

    im = np.asarray(tb.flat(sid, (270, 480)).convert("L"), dtype=float)
    low = im[int(480 * 0.64):, :]
    assert (low < 95).mean() < 0.002, f"{sid}: something dark stands on the ground"
    assert low.std() < 22                                                                         # calm: captions sit on it


def test_a_pending_item_is_found_by_its_keywords_without_a_model(pending):
    assert vc.keyword_score("a city street", ["city", "street"]) == vc.KEYWORD_MORE > vc.KEYWORD_ONE == vc.keyword_score("my City!", ["city"]) > vc.MIN_SCORE
    assert vc.keyword_score("electricity", ["city"]) == 0.0 and vc.keyword_score("city", None) == 0.0 and vc.keyword_score("", ["city"]) == 0.0   # whole words only
    for text, want in TOPICS.items():
        got = [r["id"] for r in vc.search(text, "9:16", 3, embed=embed) if r["id"] in IDS]
        assert got and got[0] == want, (text, got)
    assert not [r for r in vc.search("quarterly tax filing for freelancers", "9:16", 50, embed=embed) if r["id"] in IDS]
    assert not [r for r in vc.search("a city street", "16:9", 50, embed=embed) if r["id"] in IDS]   # tall only


def test_an_item_with_vectors_is_never_scored_by_keywords(monkeypatch):
    idx = {"dim": 2, "items": [{"id": "tall_x", "title": "X", "category": "c", "mood": "m", "aspects": ["9:16"], "keywords": ["city"], "vi": [0.0, 1.0], "vt": [0.0, 1.0]}]}
    monkeypatch.setattr(vc, "load_index", lambda *a, **k: idx)
    assert vc.search("city", "9:16", 5, embed=lambda q: [1.0, 0.0], min_score=0.2) == []


@pytest.mark.parametrize("text,want", list(TOPICS.items()))
def test_the_cast_of_a_tall_cartoon_stands_in_the_place_its_topic_names(text, want, pending):
    def search(q, aspect, k):
        return vc.search(q, aspect=vp.SCENE_SHAPE[aspect], k=k, embed=embed, min_score=0.0)
    for aspect in ("9:16", "4:5"):
        pol = vp.Policy(False, "cartoon", "no_catalog_match", aspect=aspect, search=search)
        assert ad.stand_backdrops(pol, text, aspect, 3, None)[0] == want
