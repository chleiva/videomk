"""R427 (docs/SOURCING_V2_R427.md). Slice S6: the public-domain archive routes (engine/archive_media.py): NASA Image and Video Library, Library of Congress, Smithsonian Open Access.
Deterministic: invented records in the real answer shapes (the NASA and Smithsonian shapes were read from live answers; the Library of Congress shape is CONSTRUCTED from its documented API, its live API
answers this client with a Cloudflare bot challenge, so no real answer could be recorded), no network. The recorded real answers are replayed in test_sourcing_replay_r427.py."""
import io

import pytest
from PIL import Image

from common import ai_knobs
from engine import archive_media as am, media_trace, stock
from engine.netsafe import FetchError


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


# ----------------------------------------------------------------------------- the router
@pytest.mark.parametrize("query,alt,expected", [
    ("Indian subcontinent from space", "Satellite view of India", ["nasa"]),
    ("Apollo 11 lunar module 1969", "", ["nasa", "loc", "smithsonian"]),       # a space subject of 1969: all three archives know it
    ("Apollo 11 lunar module", "", ["nasa"]),
    ("Hubble deep field galaxies", "", ["nasa"]),
    ("hurricane seen by satellite", "", ["nasa"]),
    ("Earth science laboratory", "", ["nasa"]),                                 # two weak space-and-science words together
    ("Warsaw 1939", "", ["loc", "smithsonian"]),
    ("1930s dictator speech crowd", "", ["loc", "smithsonian"]),
    ("Hitler portrait", "", ["loc", "smithsonian"]),
    ("Molotov-Ribbentrop signing", "", ["loc", "smithsonian"]),
    ("Pearl Harbor", "", ["loc", "smithsonian"]),
    ("Tokyo tribunal", "", ["loc", "smithsonian"]),
    ("Civil Rights march", "", ["loc", "smithsonian"]),
    ("folk art quilt", "", ["smithsonian"]),                                    # a cultural subject: Smithsonian only
    ("musical instruments museum", "", ["smithsonian"]),
    # nothing here may open an archive
    ("Andaman Islands tropical beach", "", []),
    ("Darjeeling tea plantation", "", []),
    ("busy city street at night", "", []),
    ("freedom", "", []),
    ("office meeting", "", []),
    ("open space office", "", []),                                              # "space" alone is not a space subject
    ("down to earth", "", []),
    ("Mumbai skyline 2024", "", []),                                            # a recent year is not history
    ("smartphone product launch", "", []),
    ("", "", []),
])
def test_the_router_opens_an_archive_only_for_the_subjects_it_knows(query, alt, expected):
    assert am.route(query, alt) == expected


def test_the_narration_never_opens_an_archive_and_a_year_only_counts_before_1990():
    assert am.route("Andaman Islands beach", "") == []
    assert am.route("city street 1989", "") == ["loc", "smithsonian"] and am.route("city street 1990", "") == []


def test_an_unrelated_scene_makes_no_request_and_leaves_no_trace():
    calls = []
    media_trace.begin()
    out = am.candidates("Andaman Islands tropical beach", "Sandy beach", "A narration about the war and the moon.", fetch=lambda u, headers=None: calls.append(u))
    tr = media_trace.end()
    assert out == [] and calls == [] and tr["src"] == {}


# ----------------------------------------------------------------------------- NASA
def nitem(nid="PIA00001", title="A view of Mars", desc="A view of Mars from orbit.", creator=None, photographer=None, center="JPL", media="image", keywords=("mars",), links=None):
    d = {"center": center, "date_created": "2020-01-01T00:00:00Z", "description": desc, "media_type": media, "nasa_id": nid, "title": title, "keywords": list(keywords)}
    if creator:
        d["secondary_creator"] = creator
    if photographer:
        d["photographer"] = photographer
    base = f"https://images-assets.nasa.gov/image/{nid}/{nid}"
    lk = links if links is not None else [
        {"href": f"{base}~thumb.jpg", "rel": "preview", "render": "image", "width": 639, "height": 359, "size": 60000},
        {"href": f"{base}~medium.jpg", "rel": "alternate", "render": "image", "width": 1279, "height": 718, "size": 200000},
        {"href": f"{base}~large.jpg", "rel": "alternate", "render": "image", "width": 1920, "height": 1078, "size": 400000},
        {"href": f"{base}~orig.jpg", "rel": "canonical", "render": "image", "width": 4928, "height": 2768, "size": 2400000}]
    return {"href": f"{base}/collection.json", "data": [d], "links": lk}


@pytest.mark.parametrize("kw,ok,why", [
    ({}, "NASA", ""),                                                           # no credit field, a NASA centre: NASA
    ({"creator": "NASA/JPL"}, "NASA/JPL", ""),
    ({"creator": "NASA/JPL-Caltech"}, "NASA/JPL-Caltech", ""),
    ({"photographer": "NASA/Ben Smegelsky", "center": "KSC"}, "NASA/Ben Smegelsky", ""),   # a person behind a NASA unit
    ({"photographer": "ISS67", "center": "JSC"}, "NASA/ISS67", ""),
    ({"creator": "NASA/GSFC/METI/ERSDAC/JAROS"}, None, "third_party"),            # a Japanese partner: third party
    ({"creator": "NASA, ESA, and the Hubble Heritage Team"}, None, "third_party"),
    ({"creator": "NASA/JPL/Cornell University"}, None, "third_party"),
    ({"creator": "Jane Doe"}, None, "third_party"),                               # a person with no NASA unit
    ({"creator": "NASA/Acme Aerospace Inc"}, None, "third_party"),
    ({"desc": "Image credit: ESA/Hubble. A galaxy."}, None, "third_party"),
    ({"desc": "<b>Credit: NASA/Goddard Space Flight Center/Reto Stockli</b>  A day of clouds."}, "NASA/Goddard Space Flight Center/Reto Stockli", ""),
    ({"desc": "Photo copyright 2019 Acme. Used with permission."}, None, "flagged"),
    ({"desc": "The mission logo is shown."}, None, "flagged"),
    ({"desc": "Image reproduced by permission of the artist."}, None, "flagged"),
    ({"desc": "Courtesy of Getty Images."}, None, "flagged"),
    ({"title": "Official portrait of astronaut Jane Roe"}, None, "people"),
    ({"center": "XYZ"}, None, "third_party"),                                      # no credit and no NASA centre
    ({"media": "video"}, None, "not_image"),
])
def test_nasa_rights_table(kw, ok, why):
    kw = dict(kw)
    desc = kw.pop("desc", "A view of Mars from orbit.")
    media = kw.pop("media", "image")
    item = nitem(desc=desc, media=media, **kw)
    credit, reason = am.nasa_rights(item["data"][0])
    assert credit == ok and reason == why


def test_a_nasa_candidate_has_the_full_rights_record_and_the_attribution_of_s5():
    c, why = am.nasa_candidate(nitem(nid="iss069e003192", title="The Himalayas and Mount Everest in Nepal", creator="NASA", center="JSC"), "Himalayas", "landscape", False)
    assert why == "" and c["provider"] == "nasa" and c["rank"] == "A" and c["license"] == "Public domain" and c["license_url"].startswith("https://www.nasa.gov/")
    assert c["landing_url"] == "https://images.nasa.gov/details/iss069e003192" and c["creator"] == "NASA" and c["entity"] == "Himalayas"
    assert c["thumb_url"].endswith("~thumb.jpg") and c["full_url"].endswith("~large.jpg") and c["full_alt"].endswith("~orig.jpg") and (c["width"], c["height"]) == (1920, 1078)
    assert c["attribution"].startswith('"The Himalayas and Mount Everest in Nepal" by NASA, Public domain (https://www.nasa.gov/nasa-brand-center/images-and-media/), via NASA Image and Video Library https://images.nasa.gov/details/iss069e003192')
    e = stock.ledger_entry(c)
    assert e["source"] == "nasa" and e["rank"] == "A" and e["attribution"] and e["landing_url"] and e["license"] == "Public domain" and e["entity"] == "Himalayas"
    assert stock.credit_line(c) == "Photo: NASA (Public domain)"
    assert stock.public_meta(c)["rank"] == "A"


def test_a_4k_video_asks_for_the_original_first_and_a_huge_original_is_never_used():
    c, _ = am.nasa_candidate(nitem(), "Mars", "landscape", True)
    assert c["full_url"].endswith("~orig.jpg") and c["full_alt"].endswith("~large.jpg") and (c["width"], c["height"]) == (4928, 2768)
    huge = nitem(links=[{"href": "https://images-assets.nasa.gov/image/X/X~thumb.jpg", "rel": "preview", "render": "image", "width": 600, "height": 400, "size": 50000},
                        {"href": "https://images-assets.nasa.gov/image/X/X~large.jpg", "rel": "alternate", "render": "image", "width": 1920, "height": 1280, "size": 500000},
                        {"href": "https://images-assets.nasa.gov/image/X/X~orig.jpg", "rel": "canonical", "render": "image", "width": 9000, "height": 6000, "size": 60_000_000}])
    c, _ = am.nasa_candidate(huge, "Mars", "landscape", True)
    assert c["full_url"].endswith("~large.jpg") and c["full_alt"] == ""


def test_nasa_size_shape_and_host_checks():
    small = nitem(links=[{"href": "https://images-assets.nasa.gov/image/X/X~thumb.jpg", "rel": "preview", "render": "image", "width": 600, "height": 400, "size": 5000},
                         {"href": "https://images-assets.nasa.gov/image/X/X~large.jpg", "rel": "alternate", "render": "image", "width": 1200, "height": 800, "size": 5000}])
    assert am.nasa_candidate(small, "Mars", "landscape", False) == (None, "size_or_shape")
    tall = nitem(links=[{"href": "https://images-assets.nasa.gov/image/X/X~large.jpg", "rel": "alternate", "render": "image", "width": 1000, "height": 1920, "size": 5000}])
    assert am.nasa_candidate(tall, "Mars", "landscape", False)[1] == "size_or_shape" and am.nasa_candidate(tall, "Mars", "vertical", False)[0] is not None
    foreign = nitem(links=[{"href": "https://example.com/x~large.jpg", "rel": "alternate", "render": "image", "width": 1920, "height": 1080, "size": 5000}])
    assert am.nasa_candidate(foreign, "Mars", "landscape", False) == (None, "no_image")


def test_a_raw_file_number_is_not_a_title():
    c, _ = am.nasa_candidate(nitem(nid="iss068e036000", title="iss068e036000", desc="iss068e036000 (Jan. 2, 2023) --- The city lights of Mumbai are pictured from the station. More text."), "Mumbai", "landscape", False)
    assert c["alt"] == "The city lights of Mumbai are pictured from the station."


def nasa_answer(items):
    return {"collection": {"version": "1.0", "items": items, "metadata": {"total_hits": len(items)}}}


def test_the_nasa_search_keeps_only_what_says_the_name_and_is_free_to_use_and_counts_why():
    items = [nitem("A1", "The Himalayas from the station", "Himalayas and the Indian subcontinent.", creator="NASA", center="JSC"),
             nitem("A2", "Indian subcontinent", "A pass over the Indian subcontinent.", creator="NASA/METI/ERSDAC"),
             nitem("A3", "Crab nebula", "A nebula.", creator="NASA"),
             nitem("A4", "Nights over the Indian subcontinent", "City lights of the Indian subcontinent.", photographer="NASA/Jane Roe", center="JSC")]
    cl = am.Client(lambda u: nasa_answer(items), gap=0.0)
    got, why, raw = am.nasa_search(cl, "Indian subcontinent space", ["Indian subcontinent"], "landscape", False)
    assert [c["id"] for c in got] == ["A1", "A4"] and raw == 4 and why == {"third_party": 1, "off_topic": 1}


# ----------------------------------------------------------------------------- Smithsonian
def si_row(unit="NMAH", title="Pearl Harbor poster", access="CC0", media_access="CC0", rights=("No known copyright restrictions", "Proper usage is the responsibility of the user."), w=3000, h=2000,
           typ="Images", record="nmah_1", ids="NMAH-1", maker="Doe, Jane"):
    ft = {"name": [{"label": "Artist", "content": maker}], "objectRights": [{"label": "Restrictions & Rights", "content": r} for r in rights]} if rights else {"name": [{"label": "Artist", "content": maker}]}
    return {"id": "ld1-" + record, "title": title, "unitCode": unit, "type": "edanmdm", "content": {"freetext": ft, "indexedStructured": {"topic": ["World War II"]},
            "descriptiveNonRepeating": {"title": {"label": "title", "content": title}, "record_ID": record, "unit_code": unit, "data_source": "National Museum of American History",
                                        "record_link": "http://n2t.net/ark:/65665/xyz", "metadata_usage": {"access": access},
                                        "online_media": {"mediaCount": 1, "media": [{"type": typ, "idsId": ids, "usage": {"access": media_access}, "width": w, "height": h,
                                                                                    "content": "https://ids.si.edu/ids/deliveryService?id=" + ids}]}}}}


@pytest.mark.parametrize("kw,ok", [
    ({}, True),
    ({"rights": ("Public Domain", "Proper usage is the responsibility of the user.")}, True),
    ({"rights": None}, True),                                                   # a record with no rights text but CC0 on record and media
    ({"access": "Usage conditions apply"}, False),
    ({"media_access": "Usage conditions apply"}, False),
    ({"unit": "NMNHBOTANY"}, False),                                            # specimens of natural history: not these routes
    ({"unit": "NMAI"}, False),                                                  # the Museum of the American Indian: not used
    ({"rights": ("Copyright held by the artist",)}, False),
    ({"rights": ("No known copyright restrictions", "Permission required for commercial use")}, False),
    ({"typ": "Audio"}, False),
    ({"w": 1000, "h": 700}, False),                                             # too small
])
def test_smithsonian_rights_table(kw, ok):
    c, why = am.si_candidate(si_row(**kw), "Pearl Harbor", "landscape")
    assert (c is not None) is ok, why


def test_a_smithsonian_candidate_has_the_full_rights_record():
    c, _ = am.si_candidate(si_row(), "Pearl Harbor", "landscape")
    assert c["provider"] == "smithsonian" and c["rank"] == "A" and c["license"] == "CC0" and c["license_url"] == am.CC0_URL and c["landing_url"] == "https://n2t.net/ark:/65665/xyz"
    assert c["thumb_url"] == "https://ids.si.edu/ids/deliveryService?id=NMAH-1&max=500" and c["full_url"].endswith("&max=2000") and c["creator"] == "National Museum of American History"
    assert c["attribution"] == '"Pearl Harbor poster, Doe, Jane" by National Museum of American History, CC0 (https://creativecommons.org/publicdomain/zero/1.0/), via Smithsonian Open Access https://n2t.net/ark:/65665/xyz'
    assert stock.credit_line(c) == "Photo: National Museum of American History (CC0)" and stock.ledger_entry(c)["rank"] == "A"


def test_the_smithsonian_search_quotes_a_name_asks_for_pictures_only_and_needs_a_key():
    urls = []

    def fetch(u, headers=None):
        urls.append(u)
        return {"response": {"rows": [si_row(title="Pearl Harbor poster"), si_row(title="Other", record="r2", ids="NMAH-2", unit="NMNHBOTANY")], "rowCount": 2}}
    cl = am.Client(fetch, gap=0.0)
    got, why, raw = am.si_search(cl, "Pearl Harbor", ["Pearl Harbor"], "landscape", "KEY")
    assert 'q=%22pearl+harbor%22+AND+online_visual_material%3Atrue' in urls[0] and "api_key=KEY" in urls[0]
    assert [c["id"].split("/")[0] for c in got] == ["nmah_1"] and why == {"off_topic": 1} and raw == 2   # the specimen does not say "Pearl Harbor"
    urls.clear()
    media_trace.begin()
    assert am.candidates("Pearl Harbor", "", "", fetch=fetch, smithsonian_key="", client=am.Client(lambda u, headers=None: (_ for _ in ()).throw(FetchError("x", status=403)), gap=0.0)) == []
    tr = media_trace.end()
    assert urls == []   # the Smithsonian route is skipped without a key
    assert tr["src"]["smithsonian"]["out"] == "no_key"


# ----------------------------------------------------------------------------- Library of Congress (a constructed shape: see the module docstring of this test file)
def loc_rec(rights="No known restrictions on publication.", title="Warsaw after the bombing", img=None, contributor=("Doe, John, photographer",), rid="http://www.loc.gov/item/2017877453/", where="rights_advisory"):
    r = {"id": rid, "title": title, "date": "1939", "contributor": list(contributor), "description": ["Ruins of Warsaw, 1939."], "subject": ["Warsaw (Poland)"],
         "image_url": img if img is not None else ["https://tile.loc.gov/storage-services/service/pnp/x/x_150px.jpg", "https://tile.loc.gov/storage-services/service/pnp/x/x_1024px.jpg"]}
    if rights is not None:
        r[where] = rights
    return r


@pytest.mark.parametrize("rights,ok", [
    ("No known restrictions on publication.", True),
    ("Public domain", True),
    (["No known restrictions on publication. For information, see Farm Security Administration/Office of War Information Black-and-White Negatives"], True),
    ("<p>No known restrictions on publication.</p>", True),
    ("Publication may be restricted. For information, see Rights and Restrictions Information.", False),
    ("Copyright by the photographer. No known restrictions on publication of this reproduction.", False),
    ("Rights status not evaluated.", False),
    ("No known restrictions on publication, but permission is needed for commercial use.", False),
    ("", False),
    (None, False),
])
def test_loc_rights_table(rights, ok):
    c, why = am.loc_candidate(loc_rec(rights=rights), "Warsaw")
    assert (c is not None) is ok, why


def test_a_loc_candidate_has_the_rights_record_and_an_unknown_size_that_the_download_checks():
    c, _ = am.loc_candidate(loc_rec(), "Warsaw")
    assert c["provider"] == "loc" and c["rank"] == "A" and c["dims_unknown"] is True and c["landing_url"] == "https://www.loc.gov/item/2017877453/"
    assert c["thumb_url"].endswith("x_150px.jpg") and c["full_url"].endswith("x_1024px.jpg") and c["creator"] == "Doe, John" and c["license"] == "No known restrictions on publication"
    assert c["attribution"].startswith('"Warsaw after the bombing" by Doe, John, No known restrictions on publication (') and c["attribution"].endswith("via Library of Congress https://www.loc.gov/item/2017877453/")
    assert am.loc_candidate(loc_rec(img=["https://evil.example/x.jpg", "https://tile.loc.gov/y.tif"]), "Warsaw") == (None, "no_image")
    assert am.loc_candidate(loc_rec(rid="http://evil.example/item/1/"), "Warsaw") == (None, "no_landing")
    assert am.loc_candidate(loc_rec(rights=None, where="rights"), "Warsaw")[1] == "no_rights"
    assert am.loc_candidate({**loc_rec(rights=None), "item": {"rights_advisory": "No known restrictions on publication."}}, "Warsaw")[0] is not None   # the statement may sit on the result's `item`


# ----------------------------------------------------------------------------- the client
def test_a_refusal_pauses_the_host_without_a_retry_loop_and_never_blocks_the_others():
    calls = []

    def fetch(u, headers=None):
        calls.append(u)
        if "loc.gov" in u:
            raise FetchError("fetch failed: HTTPError 403", status=403)
        return {"collection": {"items": []}}
    cl = am.Client(fetch, gap=0.0)
    with pytest.raises(FetchError):
        cl.get("https://www.loc.gov/photos/?q=a")
    with pytest.raises(FetchError):
        cl.get("https://www.loc.gov/photos/?q=b")
    assert [u for u in calls if "loc.gov" in u] == ["https://www.loc.gov/photos/?q=a"]   # one request, no retry (a 403 is final), then the host is left alone
    assert cl.get("https://images-api.nasa.gov/search?q=a") == {"collection": {"items": []}}


def test_a_429_is_retried_at_most_three_times_then_the_host_rests_and_answers_are_cached():
    calls = []

    def fetch(u, headers=None):
        calls.append(u)
        raise FetchError("fetch failed: HTTPError 429", status=429)
    cl = am.Client(fetch, sleep=lambda s: None, gap=0.0)
    with pytest.raises(FetchError):
        cl.get("https://api.si.edu/x")
    assert len(calls) == 3
    with pytest.raises(FetchError):
        cl.get("https://api.si.edu/x?other")
    assert len(calls) == 3
    ok = am.Client(lambda u, headers=None: (calls.append(u), {"a": 1})[1], gap=0.0)
    n = len(calls)
    ok.get("https://images-api.nasa.gov/s")
    ok.get("https://images-api.nasa.gov/s")
    assert len(calls) == n + 1


def test_an_answer_that_is_not_json_pauses_the_host_too():
    calls = []

    def fetch(u, headers=None):
        calls.append(u)
        raise ValueError("Expecting value")   # a challenge page served with 200
    cl = am.Client(fetch, gap=0.0)
    for _ in range(2):
        with pytest.raises(FetchError):
            cl.get("https://www.loc.gov/photos/?q=a")
    assert len(calls) == 1


def test_the_default_client_is_shared_and_a_given_fetch_gets_its_own():
    from engine import netsafe
    assert am.client_for(None) is am.client_for(netsafe.fetch_json)
    f = lambda u, headers=None: {}   # noqa: E731
    assert am.client_for(f) is not am.client_for(None) and am.client_for(f) is not am.client_for(f)


# ----------------------------------------------------------------------------- the route
def fake_world(items=None, si_rows=None, loc_recs=None, loc_status=0):
    urls = []

    def fetch(u, headers=None):
        urls.append(u)
        if u.startswith(am.NASA_SEARCH):
            return nasa_answer(items or [])
        if u.startswith(am.SI_SEARCH):
            return {"response": {"rows": si_rows or []}}
        if u.startswith(am.LOC_SEARCH):
            if loc_status:
                raise FetchError("blocked", status=loc_status)
            return {"results": loc_recs or []}
        raise AssertionError("unexpected " + u)
    return fetch, urls


def test_the_route_interleaves_the_archives_traces_each_and_is_capped():
    nasa_items = [nitem(f"N{i}", "Apollo 11 lunar module", "The Apollo 11 lunar module.", creator="NASA") for i in range(8)]
    si_rows = [si_row(title="Apollo 11 command module", record=f"r{i}", ids=f"NASM-{i}", unit="NASM") for i in range(6)]
    loc_recs = [loc_rec(title="Apollo 11 launch", rid=f"http://www.loc.gov/item/{i}/") for i in range(3)]
    for r in loc_recs:
        r["subject"] = ["Apollo 11"]
        r["description"] = ["Apollo 11."]
    fetch, urls = fake_world(nasa_items, si_rows, loc_recs)
    media_trace.begin()
    out = am.candidates("Apollo 11 lunar module 1969", "", "", fetch=fetch, smithsonian_key="K")
    tr = media_trace.end()
    assert [c["provider"] for c in out] == ["nasa", "loc", "smithsonian", "nasa", "loc", "smithsonian", "nasa", "loc"] and len(out) == am.MAX_CANDIDATES   # one of each in turn, nobody crowds the rest out
    assert tr["src"]["nasa"] == {"calls": 1, "out": "hit", "raw": 8, "cands": am.PER_ROUTE["nasa"]} and tr["src"]["smithsonian"]["cands"] == 4 and tr["src"]["loc"]["cands"] == 3
    assert len(urls) == 3                                               # one search per route: each found something at once


def test_the_second_search_is_the_original_query_and_a_route_that_finds_nothing_says_why():
    fetch, urls = fake_world(items=[nitem("A", "Crab nebula", "A nebula.", creator="NASA")])
    media_trace.begin()
    out = am.candidates("Indian subcontinent from space", "Satellite view of India", "", fetch=fetch)
    tr = media_trace.end()
    assert out == [] and len(urls) == 2 and "Indian+subcontinent+space" in urls[0] and "Indian+subcontinent+from+space" in urls[1]
    assert tr["src"]["nasa"]["out"] == "no_free_item" and tr["src"]["nasa"]["why"] == "off_topic" and tr["src"]["nasa"].get("cands", 0) == 0


def test_loc_blocked_is_traced_and_the_other_routes_still_run():
    si_rows = [si_row(title="Warsaw poster", ids="NMAH-9")]
    fetch, urls = fake_world(si_rows=si_rows, loc_status=403)
    media_trace.begin()
    out = am.candidates("Warsaw 1939", "", "", fetch=fetch, smithsonian_key="K", client=am.Client(fetch, gap=0.0))
    tr = media_trace.end()
    assert [c["provider"] for c in out] == ["smithsonian"] and tr["src"]["loc"]["out"] == "blocked" and tr["src"]["smithsonian"]["out"] == "hit"
    assert len([u for u in urls if u.startswith(am.LOC_SEARCH)]) == 1   # asked once, then left alone


def test_the_route_never_raises_and_never_logs_the_key(caplog):
    def boom(u, headers=None):
        raise RuntimeError("secret-key-in-" + u)
    out = am.candidates("Pearl Harbor", "", "", fetch=boom, smithsonian_key="SECRETKEY")
    assert out == [] and "SECRETKEY" not in caplog.text


# ----------------------------------------------------------------------------- the waterfall
JPEG = io.BytesIO()
Image.new("RGB", (1920, 1080), (90, 120, 150)).save(JPEG, "JPEG")
JPEG = JPEG.getvalue()


def small_jpeg():
    b = io.BytesIO()
    Image.new("RGB", (640, 400), (90, 120, 150)).save(b, "JPEG")
    return b.getvalue()


def acand(provider="nasa", i=1, **kw):
    base = {"provider": provider, "id": f"{provider}{i}", "thumb_url": f"https://t/{provider}{i}", "full_url": f"https://f/{provider}{i}", "width": 3000, "height": 2000, "creator": "NASA", "creator_url": "",
            "landing_url": "https://l/x", "license": "Public domain", "license_url": "https://nasa", "alt": "t", "download_location": "", "attribution": "x", "rank": "A", "entity": "E"}
    return {**base, **kw}


@pytest.fixture
def world(monkeypatch):
    class W:
        pass
    w = W()
    w.wiki, w.archive, w.ov, w.unsplash, w.shown, w.order, w.keys, w.bytes = [], [], [], [], [], [], [], JPEG
    w.verdict = lambda group: 0
    monkeypatch.setattr(stock, "_wiki_group", lambda q, n, a, **kw: (w.order.append("wiki"), [dict(c) for c in w.wiki])[1])
    monkeypatch.setattr(stock, "_archive_group", lambda q, n, a, **kw: (w.order.append("archive"), w.keys.append(kw.get("smithsonian_key")), [dict(c) for c in w.archive])[2])
    w.ov_calls = 0

    def openverse(q, fetch=None, key="", relaxed=None):   # each variant gets other pictures (one already seen is not shown twice)
        w.order.append("openverse")
        w.ov_calls += 1
        return [dict(c, id=c["id"] + ("" if w.ov_calls == 1 else f"v{w.ov_calls}")) for c in w.ov]
    monkeypatch.setattr(stock, "openverse_search", openverse)
    monkeypatch.setattr(stock, "unsplash_search", lambda q, key, fetch, **kw: (w.order.append("unsplash"), [dict(c) for c in w.unsplash])[1])
    monkeypatch.setattr(stock, "track_download", lambda *a, **k: True)

    def review(group, narration, alt, query, *, fetch_bytes_fn=None):
        w.shown.append([c["id"] for c in group])
        return w.verdict(group), "because", 0.001, list(range(len(group)))

    w.run = lambda query="Pearl Harbor", **kw: stock.scout_reviewed(query, "Narration.", "", unsplash_key="k", fetch_bytes_fn=lambda u, **k: w.bytes(u) if callable(w.bytes) else w.bytes, review=review, aspect="16:9", **kw)
    return w


def on():
    ai_knobs.set({"sourcing_v2_on": True})


def test_the_archive_group_comes_after_wikipedia_and_before_openverse_and_a_good_pick_ends_the_search(world):
    on()
    world.archive = [acand("nasa", 1)]
    world.ov = [acand("openverse", 1)]
    media_trace.begin()
    out = world.run(smithsonian_key="SIKEY")
    tr = media_trace.end(True)
    assert world.order == ["wiki", "archive"] and out["chosen"] == "nasa:nasa1" and world.keys == ["SIKEY"]
    assert out["entry"]["source"] == "nasa" and out["entry"]["rank"] == "A" and out["credit"] == "Photo: NASA (Public domain)" and tr["src"]["review"]["via"] == "archive"
    assert [c["provider"] for c in out["candidates"]] == ["nasa"]


def test_wikipedia_first_the_archives_are_not_even_asked_when_the_reviewer_took_a_commons_picture(world):
    on()
    world.wiki = [acand("wikimedia", 1)]
    world.archive = [acand("nasa", 1)]
    assert world.run()["chosen"] == "wikimedia:wikimedia1" and world.order == ["wiki"]


def test_a_rejected_archive_group_goes_on_to_openverse_with_one_review_more_in_the_cap(world):
    on()
    world.archive = [acand("nasa", 1)]
    world.ov = [acand("openverse", 1)]
    world.unsplash = [acand("unsplash", 1)]
    world.verdict = lambda group: None if group[0]["provider"] in ("nasa",) else 0
    out = world.run()
    assert out["chosen"] == "openverse:openverse1" and world.order == ["wiki", "archive", "openverse"] and world.shown == [["nasa1"], ["openverse1"]]
    # everything rejected: archive + three Openverse variants + the reserved last-resort review = 5 calls (4 without an archive group)
    world.shown.clear()
    world.verdict = lambda group: None
    world.run("Indian subcontinent from space")
    assert len(world.shown) == stock.WATERFALL_MAX_REVIEWS + 1 and world.shown[-1] == ["unsplash1"] and world.shown[0] == ["nasa1"]


def test_without_an_archive_group_the_cap_is_what_it_was(world):
    on()
    world.ov = [acand("openverse", 1)]
    world.unsplash = [acand("unsplash", 1)]
    world.verdict = lambda group: None
    world.run("Indian subcontinent from space")
    assert len(world.shown) == stock.WATERFALL_MAX_REVIEWS and world.order[:2] == ["wiki", "archive"]


def test_with_the_knob_off_the_archives_are_never_asked_and_the_key_is_not_read(world):
    world.ov = [acand("openverse", 1)]
    out = world.run(smithsonian_key="SIKEY")
    assert "archive" not in world.order and out["chosen"] == "openverse:openverse1"


def test_an_archive_picture_of_unknown_size_is_checked_on_the_picture_itself(world):
    on()
    world.archive = [acand("loc", 1, dims_unknown=True, width=0, height=0)]
    world.ov = [acand("openverse", 1)]
    world.bytes = lambda u: small_jpeg() if "loc" in u else JPEG   # (R464: only the archive's file is the small one; a 640x400 file from any source is now refused, it would be enlarged three times)
    media_trace.begin()
    out = world.run()
    tr = media_trace.end()
    assert out["chosen"] == "openverse:openverse1" and tr["src"]["review"]["via"] == "openverse"   # the archive picture is 640x400: refused, the search goes on
    world.bytes = JPEG
    out = world.run()
    assert out["chosen"] == "loc:loc1"


def test_the_real_archive_group_makes_no_request_for_an_unrelated_scene():
    calls = []
    assert stock._archive_group("Andaman Islands tropical beach", "n", "a", aspect="16:9", big=False, fetch=lambda u, headers=None: calls.append(u), smithsonian_key="K") == [] and calls == []


def test_the_smithsonian_key_name_is_the_one_the_beat_function_may_already_read():
    assert stock.SMITHSONIAN_KEY_PARAM == "/videomk/smithsonian_api_key" and stock.SMITHSONIAN_KEY_PARAM.endswith("_api_key")
