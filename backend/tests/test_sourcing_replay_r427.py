"""R427 (docs/SOURCING_V2_R427.md). The recovery replay: the picture scenes that the R424 fixtures lose (the saved 'All about india' plan: 1 of 6; the reconstructed 'Explain WW2' plan: 7 of 17) are searched
again by the new routes on the RECORDED answers of the public Wikipedia, Wikimedia Commons and Openverse APIs (tests/fixtures/sourcing_v2_r427/http.json.gz, recorded by scripts/sourcing_v2_record_r427.py).
No network (an unrecorded request fails the test), no model (the reviewer is a stand-in that takes the first picture it is shown)."""
import importlib.util
import io
import os

import pytest
from PIL import Image

from common import ai_knobs
from engine import assets, media_trace, stock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("sourcing_v2_replay_r427", os.path.join(HERE, "..", "scripts", "sourcing_v2_replay_r427.py"))
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


@pytest.fixture(scope="module")
def result():
    return replay.run()


def test_nothing_is_fetched_that_was_not_recorded(result):
    assert result["unrecorded"] == []


def test_the_indian_subcontinent_scene_gets_the_nasa_satellite_picture(result):
    r = result["india_plan"]
    assert r["lost"] == 1 and r["recovered"] == 1 and r["recovered_by_wiki"] == 1
    row = r["rows"][0]
    assert row["query"] == "Indian subcontinent from space" and row["wiki"][0] == "Indian Subcontinent.jpg" and len(row["wiki"]) == 6
    assert row["wiki_trace"]["out"] == "hit" and row["wiki_trace"]["ent"] == "Indian subcontinent"


def test_recovery_numbers_on_the_two_fixtures(result):
    w = result["ww2_plan"]
    assert (result["india_plan"]["lost"], result["india_plan"]["recovered"]) == (1, 1)
    assert (w["lost"], w["recovered"], w["recovered_by_wiki"], w["recovered_by_openverse_only"]) == (7, 6, 5, 1)
    per = {r["id"]: (len(r["wiki"]), len(r["openverse"])) for r in w["rows"]}
    assert per == {"b01": (2, 2), "b02": (6, 19), "b04": (0, 0), "b05": (0, 13), "b12": (5, 0), "b16": (6, 1), "b17": (1, 1)}


def test_the_scene_without_a_name_is_left_to_the_repair_and_the_hitler_portrait_never_uses_a_restricted_file(result):
    rows = {r["id"]: r for r in result["ww2_plan"]["rows"]}
    assert rows["b04"]["wiki"] == [] and rows["b04"]["openverse"] == [] and rows["b04"]["recovered"] is False   # "1930s dictator speech crowd": no name, no free picture: R424 repairs it
    b05 = rows["b05"]
    assert b05["wiki"] == [] and b05["wiki_trace"]["out"] == "no_free_file" and "restricted" in b05["wiki_trace"]["why"]   # Commons marks the Nazi-era files `Restrictions: nazi`: none is used


def test_every_wikipedia_candidate_of_the_replay_has_an_allowed_licence_an_author_or_public_domain_and_a_complete_record():
    import json
    http = replay.load_http()
    from engine import wiki_media
    for name in ("india_plan", "ww2_plan"):
        for s in replay.lost_scenes(name):
            for c in wiki_media.candidates(s["query"], s["alt"], s["narration"], aspect=s["aspect"], fetch=lambda u, headers=None: http[u]):
                assert c["rank"] in ("A", "B") and c["license"] and c["license_url"] is not None
                assert c["rank"] == "A" or c["creator"] != "Unknown"                              # a credit is owed to someone: a CC BY file without an author is dropped
                assert c["thumb_url"].startswith("https://upload.wikimedia.org/") and c["landing_url"].startswith("https://commons.wikimedia.org/wiki/File:")
                assert not any(x in c["license"].lower() for x in ("nc", "nd", "sa", "gfdl"))
                e = stock.ledger_entry(c)
                assert e["attribution"] and e["landing_url"] and e["license"] and e["rank"] == c["rank"] and e["entity"]
                json.dumps(stock.public_meta(c))


def test_the_waterfall_end_to_end_on_the_recorded_answers_with_a_reviewer_that_takes_the_first_picture():
    ai_knobs.set({"sourcing_v2_on": True})
    http = replay.load_http()
    asked = []

    def fetch(url, headers=None):
        asked.append(url)
        if url not in http:
            raise AssertionError("unrecorded request " + url)
        return http[url]

    def jpeg(url, **kw):
        b = io.BytesIO()
        Image.new("RGB", (1920, 1080), (80, 110, 140)).save(b, "JPEG")
        return b.getvalue()

    shown = []

    def first(group, narration, alt, query, *, fetch_bytes_fn=None):
        shown.append(group[0]["provider"])
        return 0, "fits", 0.0, list(range(len(group)))

    got = {}
    for name in ("india_plan", "ww2_plan"):
        for s in replay.lost_scenes(name):
            media_trace.begin()
            r = stock.scout_reviewed(s["query"], s["narration"], s["alt"], fetch_json_fn=fetch, fetch_bytes_fn=jpeg, review=first, aspect=s["aspect"])
            tr = media_trace.end(bool(r and r.get("jpeg")))
            got[s["id"]] = (r.get("chosen") if r and r.get("jpeg") else None, tr)
    chosen = {k: v[0] for k, v in got.items()}
    assert chosen["3dedf265"] == "wikimedia:Indian Subcontinent.jpg"
    assert chosen["b04"] is None                                                                           # no name, nothing free: the R424 repair takes this one
    assert sum(1 for k, v in chosen.items() if v) == 7 and sum(1 for k, v in chosen.items() if v and v.startswith("wikimedia:")) == 6   # 8 lost scenes: 7 have a picture for the reviewer's first look
    assert chosen["b05"].startswith("openverse:")                                                          # the portrait of the dictator comes from the relaxed Openverse search
    tr = got["b05"][1]
    assert tr["q"][:3] == ["Hitler portrait", "Adolf Hitler portrait", "Adolf Hitler"] and tr["src"]["wiki"]["out"] == "no_free_file" and tr["src"]["review"]["via"] == "openverse"
    assert got["3dedf265"][1]["src"].get("openverse") is None                                              # the Wikipedia picture was taken: Openverse was not even asked
    assert all(u in http for u in asked)                                                                   # nothing outside the recording was asked


def test_licences_of_the_openverse_candidates_of_the_replay_are_only_cc0_pdm_by():
    http = replay.load_http()
    for name in ("india_plan", "ww2_plan"):
        for s in replay.lost_scenes(name):
            for v in replay.query_rewrite.variants(s["query"], s["alt"], s["narration"]):
                for c in stock.openverse_search(v, lambda u, headers=None: http[u], relaxed={"aspect": s["aspect"], "by_sa": False}):
                    assert c["license"].lower().split()[0] in ("cc0", "pdm", "by") and c["rank"] in ("A", "B") and assets.allowed_licenses()
