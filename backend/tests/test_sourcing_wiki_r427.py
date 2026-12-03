"""R427 (docs/SOURCING_V2_R427.md). Slice S5: the Wikipedia and Wikimedia Commons entity route (engine/wiki_media.py). Deterministic: a fake of the two APIs (invented pages and files in the real answer shapes),
no network. The recorded real answers are replayed in test_sourcing_replay_r427.py."""
import io
import json
import urllib.parse

import pytest
from PIL import Image

from common import ai_knobs
from engine import media_trace, netsafe, query_rewrite as qr, stock, wiki_media as wm
from engine.netsafe import FetchError


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    media_trace.bind(None)
    yield
    ai_knobs.set({})
    media_trace.bind(None)


# ----------------------------------------------------------------------------- a fake of the two APIs
def meta(license="cc-by-4.0", short="CC BY 4.0", artist="Jane Doe", restrictions="", nonfree="", name="A photo", url="https://creativecommons.org/licenses/by/4.0", desc=""):
    f = lambda v: {"value": v, "source": "x"}   # noqa: E731
    m = {"License": f(license), "LicenseShortName": f(short), "LicenseUrl": f(url), "Artist": f(artist), "ObjectName": f(name), "ImageDescription": f(desc)}
    if restrictions:
        m["Restrictions"] = f(restrictions)
    if nonfree:
        m["NonFree"] = f(nonfree)
    return m


def fpage(fname, w=3000, h=2000, mime="image/jpeg", index=1, **kw):
    n = fname.replace(" ", "_")
    return {"pageid": abs(hash(fname)) % 10**6, "ns": 6, "title": "File:" + fname, "index": index, "imageinfo": [{
        "url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{n}", "thumburl": f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{n}/500px-{n}", "width": w, "height": h, "mime": mime,
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{n}", "extmetadata": meta(**kw)}]}


def apage(title, description="", lead="", disambig=False, living=False, missing=False, index=1):
    p = {"pageid": abs(hash(title)) % 10**6, "ns": 0, "title": title, "index": index, "description": description}
    if missing:
        return {"ns": 0, "title": title, "missing": True}
    if lead:
        p["pageimage"] = lead
    if disambig:
        p["pageprops"] = {"disambiguation": ""}
    if living:
        p["categories"] = [{"ns": 14, "title": "Category:Living people"}]
    return p


class FakeWiki:
    """articles: {title: page}; redirects: {typed title: target title}; search: {phrase: [titles]}; commons: {file title: page}; file_search: {term: [file titles]}."""

    def __init__(self):
        self.articles, self.redirects, self.search, self.commons, self.file_search, self.urls = {}, {}, {}, {}, {}, []
        self.fail = None

    def __call__(self, url, headers=None):
        self.urls.append(url)
        if self.fail:
            raise self.fail
        u = urllib.parse.urlparse(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.netloc == "en.wikipedia.org":
            if "titles" in q:
                t = self.redirects.get(q["titles"], q["titles"])
                return {"query": {"pages": [self.articles.get(t, apage(q["titles"], missing=True))]}}
            hits = [dict(self.articles[t], index=i + 1) for i, t in enumerate(self.search.get(q["gsrsearch"], []))]
            return {"query": {"pages": hits}} if hits else {"batchcomplete": True}
        assert u.netloc == "commons.wikimedia.org"
        if "titles" in q:
            return {"query": {"pages": [self.commons[t] for t in q["titles"].split("|") if t in self.commons]}}
        term = q["gsrsearch"].replace(" filetype:bitmap", "")
        hits = [dict(self.commons[t], index=i + 1) for i, t in enumerate(self.file_search.get(term, []))]
        return {"query": {"pages": hits}} if hits else {"batchcomplete": True}

    def add_file(self, fname, **kw):
        p = fpage(fname, **kw)
        self.commons[p["title"]] = p
        return p["title"]

    def add_article(self, title, **kw):   # noqa: D102
        self.articles[title] = apage(title, **kw)


def cands(fake, query, alt="", narration="", **kw):
    return wm.candidates(query, alt, narration, fetch=fake, **kw)


# ----------------------------------------------------------------------------- licence
@pytest.mark.parametrize("kw,ok,rank", [
    (dict(license="cc0", short="CC0", artist=""), True, "A"),
    (dict(license="pd", short="Public domain", artist="NASA"), True, "A"),
    (dict(license="pd-usgov-nasa", short="PD-USGov-NASA", artist=""), True, "A"),
    (dict(license="pd-old-100", short="PD-old-100", artist=""), True, "A"),
    (dict(license="cc-by-4.0", short="CC BY 4.0"), True, "B"),
    (dict(license="cc-by-2.0", short="CC BY 2.0"), True, "B"),
    (dict(license="cc-by-3.0-de", short="CC BY 3.0 DE"), True, "B"),
    (dict(license="cc-by-sa-4.0", short="CC BY-SA 4.0"), False, "S"),
    (dict(license="cc-by-nc-4.0", short="CC BY-NC 4.0"), False, ""),
    (dict(license="cc-by-nd-4.0", short="CC BY-ND 4.0"), False, ""),
    (dict(license="cc-by-nc-sa-3.0", short="CC BY-NC-SA 3.0"), False, ""),
    (dict(license="gfdl", short="GFDL"), False, ""),
    (dict(license="", short="Copyrighted free use"), False, ""),
    (dict(license="", short="Fair use"), False, ""),
    (dict(license="", short=""), False, ""),
    (dict(license="pd-textlogo", short="PD-textlogo"), False, ""),
    (dict(license="pd-ineligible", short="PD-ineligible"), False, ""),
    (dict(license="cc-by-4.0", short="CC BY 4.0", restrictions="trademarked"), False, ""),
    (dict(license="cc0", short="CC0", restrictions="personality"), False, ""),
    (dict(license="cc-by-4.0", short="CC BY 4.0", nonfree="true"), False, ""),
])
def test_the_licence_set_cc0_public_domain_cc_by_and_nothing_with_a_restriction(kw, ok, rank):
    lic, why = wm.classify(meta(**kw))
    assert (lic is not None) is ok and (why == "" if ok else why)
    if ok:
        assert lic["rank"] == rank


def test_cc_by_sa_only_behind_its_knob_and_nc_nd_never():
    m = meta(license="cc-by-sa-4.0", short="CC BY-SA 4.0")
    assert wm.classify(m)[1] == "by_sa_off" and wm.classify(m, allow_by_sa=True)[0]["rank"] == "S"
    for lic, short in (("cc-by-nc-4.0", "CC BY-NC 4.0"), ("cc-by-nd-4.0", "CC BY-ND 4.0"), ("cc-by-nc-sa-4.0", "CC BY-NC-SA 4.0")):
        assert wm.classify(meta(license=lic, short=short), allow_by_sa=True)[0] is None


def test_the_credit_names_title_author_licence_with_its_page_and_the_source():
    lic, _ = wm.classify(meta())
    a = wm.attribution("Harbour at dawn", "Jane Doe", lic, "https://commons.wikimedia.org/wiki/File:X.jpg")
    assert a == '"Harbour at dawn" by Jane Doe, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0), via Wikimedia Commons https://commons.wikimedia.org/wiki/File:X.jpg'


def test_an_artist_field_of_html_becomes_plain_text_and_a_cc_by_file_without_an_author_is_dropped():
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town", lead="Lead.jpg")
    f.add_file("Lead.jpg", artist='<a href="//commons.wikimedia.org/wiki/User:Z" title="User:Z">Zed &amp; Co</a>')
    f.add_file("Anon.jpg", artist="")
    f.file_search["Harbour Town"] = ["File:Anon.jpg"]
    out = cands(f, "Harbour Town sunrise", aspect="16:9")
    assert [c["id"] for c in out] == ["Lead.jpg"] and out[0]["creator"] == "Zed & Co"


# ----------------------------------------------------------------------------- the file's own checks
def test_only_bitmaps_wikimedia_hosts_and_the_size_bar_pass():
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town", lead="Lead.svg")
    f.add_file("Lead.svg", mime="image/svg+xml", license="cc0", short="CC0", artist="")
    f.add_file("Small Harbour Town.jpg", w=900, h=600)
    f.add_file("Tall Harbour Town.jpg", w=900, h=2400)
    f.add_file("Good Harbour Town.jpg")
    gif = f.add_file("Anim Harbour Town.gif", mime="image/gif")
    f.file_search["Harbour Town"] = ["File:Small Harbour Town.jpg", "File:Tall Harbour Town.jpg", "File:Good Harbour Town.jpg", gif]
    out = cands(f, "Harbour Town", aspect="16:9")
    assert [c["id"] for c in out] == ["Good Harbour Town.jpg"]
    out = cands(f, "Harbour Town", aspect="9:16")
    assert [c["id"] for c in out] == ["Good Harbour Town.jpg"]        # 900x2400: ratio 0.375 is too thin even for a vertical video
    evil = fpage("Evil Harbour Town.jpg")
    evil["imageinfo"][0]["url"] = "https://evil.example/x.jpg"
    f.commons[evil["title"]] = evil
    f.file_search["Harbour Town"] = ["File:Evil Harbour Town.jpg"]
    assert cands(f, "Harbour Town", aspect="16:9") == []


def test_a_candidate_has_wikimedias_own_renderings_and_the_whole_rights_record():
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town", lead="Lead Harbour Town.jpg")
    f.add_file("Lead Harbour Town.jpg", w=4000, h=2500, name="Harbour Town at dawn", artist="Jane Doe")
    c = cands(f, "Harbour Town", aspect="16:9")[0]
    n = "Lead_Harbour_Town.jpg"
    assert c["provider"] == "wikimedia" and c["thumb_url"] == f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{n}/500px-{n}" and c["full_url"].endswith(f"/1920px-{n}") and c["full_alt"].endswith("/" + n)
    assert (c["license"], c["license_url"], c["rank"], c["entity"], c["creator"], c["alt"]) == ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0", "B", "Harbour Town", "Jane Doe", "Harbour Town at dawn")
    assert c["landing_url"] == f"https://commons.wikimedia.org/wiki/File:{n}" and c["attribution"].startswith('"Harbour Town at dawn" by Jane Doe, CC BY 4.0')
    big = cands(f, "Harbour Town", aspect="16:9", big=True)[0]
    assert big["full_url"].endswith(f"/3840px-{n}")
    e = stock.ledger_entry(c)
    assert e["source"] == "wikimedia" and e["rank"] == "B" and e["entity"] == "Harbour Town" and e["license_url"] and e["creator"] == "Jane Doe" and e["landing_url"] and e["attribution"]
    assert stock.credit_line(c) == "Photo: Jane Doe (CC BY 4.0)"


def test_the_lead_image_comes_first_then_the_files_that_match_the_scenes_other_words():
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town", lead="Lead Harbour Town.jpg")
    f.add_file("Lead Harbour Town.jpg", license="cc0", short="CC0", artist="")
    t1 = f.add_file("Harbour Town market.jpg")
    t2 = f.add_file("Harbour Town aerial satellite view.jpg")
    t3 = f.add_file("Other place.jpg")                       # does not say the entity: dropped
    f.file_search["Harbour Town"] = [t1, t2, t3]
    out = cands(f, "Harbour Town satellite", "Satellite view of the town", aspect="16:9")
    assert [c["id"] for c in out] == ["Lead Harbour Town.jpg", "Harbour Town aerial satellite view.jpg", "Harbour Town market.jpg"]


def test_at_most_six_candidates_and_a_file_is_listed_once():
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town", lead="Harbour Town 0.jpg")
    names = [f.add_file(f"Harbour Town {i}.jpg") for i in range(12)]
    f.file_search["Harbour Town"] = names
    out = cands(f, "Harbour Town", aspect="16:9")
    assert len(out) == wm.MAX_CANDIDATES and len({c["id"] for c in out}) == len(out)


# ----------------------------------------------------------------------------- entity matching: no look-alikes
@pytest.mark.parametrize("title,phrase,years,ok", [
    ("Paris, Texas", "Paris Texas", [], True),
    ("Paris, Texas", "Paris", [], False),
    ("Paris", "Paris", [], True),
    ("Siege of Warsaw (1939)", "Warsaw", ["1939"], True),
    ("Siege of Warsaw (1939)", "Warsaw", [], False),
    ("Warsaw Uprising", "Warsaw", ["1939"], False),
    ("Molotov–Ribbentrop Pact", "Molotov-Ribbentrop", [], True),
    ("Battle of Stalingrad", "Stalingrad", [], False),
    ("Battle of Britain", "Battle of Britain", [], True),
    ("Adolf Hitler", "Hitler", [], False),
    ("USS Missouri (BB-63)", "USS Missouri", [], True),
    ("Washington, D.C.", "Washington", [], False),
])
def test_a_search_hit_is_taken_only_when_its_title_says_the_entity(title, phrase, years, ok):
    assert wm.title_matches(title, phrase, years) is ok


def phrase_ctx(phrase, *texts):
    toks = tuple(phrase.split())
    return toks, wm._context_words(toks, *texts)


def test_a_disambiguation_page_is_never_an_article_and_the_scenes_words_choose_between_the_real_ones():
    f = FakeWiki()
    f.add_article("Mercury", description="Topics referred to by the same term", disambig=True)
    f.add_article("Mercury (planet)", description="Smallest planet of the Solar System", lead="M.jpg")
    f.add_article("Mercury (element)", description="Chemical element, symbol Hg")
    f.search["Mercury"] = ["Mercury", "Mercury (planet)", "Mercury (element)"]
    cl = wm.Client(f, gap=0)
    toks, ctx = phrase_ctx("Mercury", "Mercury melting point", "Melting point of mercury", "The chemical element is a liquid metal.")
    art, why = wm.resolve(cl, "Mercury", toks, ctx, [])
    assert art["title"] == "Mercury (element)"                      # the page called "Mercury" is a disambiguation page and is skipped; the scene is about the metal
    toks, ctx = phrase_ctx("Mercury", "Mercury orbit", "The smallest planet of the Solar System", "")
    assert wm.resolve(cl, "Mercury", toks, ctx, [])[0]["title"] == "Mercury (planet)"
    toks, ctx = phrase_ctx("Mercury", "Mercury", "", "It was named in Rome.")
    art, why = wm.resolve(cl, "Mercury", toks, ctx, [])
    assert art is None and why == "ambiguous"                       # nothing in the scene says which: no picture is better than the wrong one


def test_several_articles_with_one_title_the_scenes_own_words_choose_and_only_a_clear_winner():
    f = FakeWiki()
    f.add_article("USS Missouri", description="Topics referred to by the same term", disambig=True)
    f.add_article("USS Missouri (BB-63)", description="Iowa-class battleship", lead="BB63.jpg")
    f.add_article("USS Missouri (1841)", description="Steam frigate of the United States Navy")
    f.add_article("USS Missouri (SSN-780)", description="Virginia-class submarine")
    f.search["USS Missouri"] = ["USS Missouri (1841)", "USS Missouri (BB-63)", "USS Missouri (SSN-780)"]
    toks = ("USS", "Missouri")
    cl = wm.Client(f, gap=0)
    ctx = wm._context_words(toks, "USS Missouri 1945", "The surrender ceremony on USS Missouri", "Japan surrendered aboard a battleship in Tokyo Bay.")
    art, _ = wm.resolve(cl, "USS Missouri", toks, ctx, ["1945"])
    assert art["title"] == "USS Missouri (BB-63)"
    ctx2 = wm._context_words(toks, "USS Missouri", "A warship", "A ship sailed.")
    assert wm.resolve(cl, "USS Missouri", toks, ctx2, [])[0] is None   # nothing in the scene tells them apart


def test_a_redirect_is_taken_as_the_same_thing_unless_a_single_word_leads_to_something_the_scene_never_mentions():
    f = FakeWiki()
    f.add_article("Adolf Hitler", description="Leader of Germany from 1933 to 1945", lead="H.jpg")
    f.redirects["Hitler"] = "Adolf Hitler"
    f.add_article("Volgograd", description="City in southern Russia", lead="V.jpg")
    f.redirects["Stalingrad"] = "Volgograd"
    cl = wm.Client(f, gap=0)
    toks, ctx = phrase_ctx("Hitler", "Hitler portrait", "Portrait of Adolf Hitler", "Hitler had come to power in 1933.")
    assert wm.resolve(cl, "Hitler", toks, ctx, [])[0]["title"] == "Adolf Hitler"
    toks, ctx = phrase_ctx("Stalingrad", "Stalingrad ruins", "Ruins of Stalingrad", "At Stalingrad the Red Army turned the tide.")
    art, why = wm.resolve(cl, "Stalingrad", toks, ctx, [])
    assert art is None and why in ("lookalike", "missing", "ambiguous")   # Volgograd today is not the picture of the ruins of 1942
    toks, ctx = phrase_ctx("Stalingrad", "Stalingrad", "", "Stalingrad is now a city in Russia.")
    assert wm.resolve(cl, "Stalingrad", toks, ctx, [])[0]["title"] == "Volgograd"   # when the scene does say so, it is the same thing


def test_a_missing_article_is_none_and_nothing_is_asked_of_commons():
    f = FakeWiki()
    out = cands(f, "Zorbland castle", "", "")
    assert out == [] and all("wikipedia" in u for u in f.urls)


# ----------------------------------------------------------------------------- people
def person_world(living=True, desc="American actor (born 1970)"):
    f = FakeWiki()
    f.add_article("Jane Roe", description=desc, lead="Jane Roe 2019.jpg", living=living)
    f.add_file("Jane Roe 2019.jpg", artist="Photographer A")
    other = f.add_file("Crowd at a premiere.jpg")
    portrait = f.add_file("Jane Roe at the premiere.jpg", artist="Photographer B")
    f.file_search["Jane Roe"] = [other, portrait]
    return f


def test_a_living_person_gets_pictures_only_when_the_narration_names_them_and_the_trace_flags_it():
    f = person_world()
    media_trace.begin()
    out = cands(f, "Jane Roe portrait", "Portrait of Jane Roe", "A famous actor spoke at the event.", aspect="16:9")
    tr = media_trace.end(bool(out))
    assert out == [] and tr["src"]["wiki"]["out"] == "living_blocked" and tr["src"]["wiki"]["living"] == 1
    assert not any("commons.wikimedia.org" in u for u in f.urls)                  # not even a Commons search for them
    media_trace.begin()
    out = cands(f, "Jane Roe portrait", "Portrait of Jane Roe", "Jane Roe spoke at the event.", aspect="16:9")
    tr = media_trace.end(bool(out))
    assert [c["id"] for c in out] == ["Jane Roe 2019.jpg", "Jane Roe at the premiere.jpg"]    # the lead portrait and the file that names her; the crowd picture is dropped
    assert tr["src"]["wiki"]["living"] == 1 and tr["src"]["wiki"]["out"] == "hit"


def test_the_surname_alone_in_the_narration_names_them_and_a_birth_without_a_death_counts_as_living():
    f = person_world(living=False, desc="British singer (born 1956)")
    assert cands(f, "Jane Roe", "", "Roe sang the anthem.", aspect="16:9")
    assert cands(f, "Jane Roe", "", "A singer sang the anthem.", aspect="16:9") == []
    f2 = person_world(living=False, desc="German politician (1889–1945)")
    assert cands(f2, "Jane Roe", "", "A politician spoke.", aspect="16:9")          # dead: no restriction beyond the licence


# ----------------------------------------------------------------------------- the route
def test_a_failing_api_is_a_note_in_the_trace_and_an_empty_list_never_an_exception():
    f = FakeWiki()
    f.fail = FetchError("boom", status=500)
    media_trace.begin()
    assert wm.candidates("Harbour Town", "", "", fetch=lambda u, headers=None: (_ for _ in ()).throw(FetchError("boom", status=404))) == []
    tr = media_trace.end(False)
    assert tr["src"]["wiki"]["out"] == "error"
    f.fail = ValueError("garbage")
    assert cands(f, "Harbour Town") == []                                           # even an unexpected error


def test_at_most_two_entities_and_three_lookups_per_picture():
    f = FakeWiki()
    out = cands(f, "Alpha Beta Gamma Delta", "Epsilon Zeta and Eta Theta", "Iota Kappa")
    assert out == [] and sum(1 for u in f.urls if "titles=" in u) + sum(1 for u in f.urls if "generator=search" in u and "wikipedia" in u) <= 6
    assert len([u for u in f.urls if "titles=" in u]) <= wm.MAX_LOOKUPS


def test_a_scene_without_a_name_asks_nothing():
    f = FakeWiki()
    assert cands(f, "1930s dictator speech crowd", "A dictator speaking to a crowd", "The war grew out of the politics of the thirties.") == [] and f.urls == []


def test_an_entity_with_two_phrases_tries_the_longer_one_first():
    f = FakeWiki()
    f.add_article("Indian Army", description="Land warfare branch of the Indian Armed Forces", lead="IA.jpg")
    f.add_file("IA.jpg", license="cc0", short="CC0", artist="")
    f.redirects["Indian army"] = "Indian Army"
    out = cands(f, "Indian army soldiers parade", "Indian army troops marching in a parade", "Britain merged the old armies into one Army of India.", aspect="16:9")
    assert [c["id"] for c in out] == ["IA.jpg"] and "titles=Indian+army" in f.urls[0]


# ----------------------------------------------------------------------------- the polite client
def test_the_client_caches_answers_and_a_nothing_for_less_time():
    t = [0.0]
    f = FakeWiki()
    f.add_article("Harbour Town", description="Town")
    cl = wm.Client(f, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), gap=0.0)
    a = cl.get(wm.WIKI_API, {"action": "query", "titles": "Harbour Town"})
    cl.get(wm.WIKI_API, {"action": "query", "titles": "Harbour Town"})
    assert len(f.urls) == 1 and a["query"]["pages"][0]["title"] == "Harbour Town"
    t[0] += wm.TTL_S + 1
    cl.get(wm.WIKI_API, {"action": "query", "titles": "Harbour Town"})
    assert len(f.urls) == 2
    cl.get(wm.WIKI_API, {"action": "query", "generator": "search", "gsrsearch": "nothing"})
    t[0] += wm.TTL_NEG_S + 1
    cl.get(wm.WIKI_API, {"action": "query", "generator": "search", "gsrsearch": "nothing"})
    assert len(f.urls) == 4


def test_requests_are_spaced_one_at_a_time_and_a_busy_server_is_waited_for_then_given_up_on():
    t = [100.0]
    slept = []
    f = FakeWiki()
    f.add_article("A", description="x")
    f.add_article("B", description="x")
    cl = wm.Client(f, clock=lambda: t[0], sleep=lambda s: (slept.append(round(s, 3)), t.__setitem__(0, t[0] + s)), gap=0.25)
    cl.get(wm.WIKI_API, {"action": "query", "titles": "A"})
    cl.get(wm.WIKI_API, {"action": "query", "titles": "B"})
    assert slept and slept[0] == pytest.approx(0.25, abs=0.01) and cl.calls == 2
    calls = []

    def busy(url):
        calls.append(url)
        raise FetchError("fetch failed: HTTPError 429", status=429, retry_after=2.0 if len(calls) < 3 else None)

    cl2 = wm.Client(busy, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), gap=0.0)
    with pytest.raises(FetchError):
        cl2.get(wm.WIKI_API, {"action": "query", "titles": "A"})
    assert 2 <= len(calls) <= 3                                                      # backoff, at most three tries
    cl3 = wm.Client(lambda u: {"error": {"code": "ratelimited"}}, gap=0.0)
    with pytest.raises(FetchError):
        cl3.get(wm.WIKI_API, {"action": "query", "titles": "A"})


def test_the_default_client_sends_the_descriptive_user_agent_of_every_outbound_request(monkeypatch):
    seen = {}

    class R:
        def read(self, n=-1):
            return b'{"query": {"pages": []}}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(req, timeout=0):
        seen["ua"] = req.get_header("User-agent")
        seen["url"] = req.full_url
        return R()

    monkeypatch.setattr(netsafe, "_check_public_https", lambda url: None)
    monkeypatch.setattr(netsafe._opener, "open", fake_open)
    monkeypatch.setenv("HTTP_USER_AGENT", "videomk/1.0 (https://example.test; owner@example.test)")
    cl = wm.Client(gap=0.0)
    cl.get(wm.WIKI_API, {"action": "query", "titles": "X"})
    assert seen["ua"].startswith("videomk/1.0 (") and seen["url"].startswith("https://en.wikipedia.org/w/api.php?") and "format=json" in seen["url"]


# ----------------------------------------------------------------------------- inside the waterfall
JPEG = None


def _jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (90, 120, 150)).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def waterfall(monkeypatch):
    class W:
        pass
    w = W()
    w.fake = FakeWiki()
    w.ov, w.shown, w.verdict, w.asked = [], [], (lambda g: 0), []
    monkeypatch.setattr(stock, "openverse_search", lambda q, fetch=None, key="", relaxed=None: (w.asked.append(q), [dict(c) for c in w.ov])[1])
    monkeypatch.setattr(stock, "unsplash_search", lambda *a, **k: [])
    monkeypatch.setattr(wm, "_default", wm.Client(w.fake, gap=0.0))

    def review(group, narration, alt, query, *, fetch_bytes_fn=None):
        w.shown.append([c["id"] for c in group])
        v = w.verdict(group)
        return v, "because", 0.001, list(range(len(group)))

    w.run = lambda q, alt="", n="", **kw: stock.scout_reviewed(q, n, alt, fetch_bytes_fn=lambda url, **k: _jpeg(), review=review, aspect=kw.pop("aspect", "9:16"), **kw)
    return w


def test_the_wikipedia_route_is_asked_first_and_its_picture_carries_its_credit_into_the_ledger(waterfall):
    ai_knobs.set({"sourcing_v2_on": True})
    f = waterfall.fake
    f.add_article("Indian subcontinent", description="Region in South Asia", lead="Map.svg")
    f.add_file("Map.svg", mime="image/svg+xml", license="cc0", short="CC0", artist="")
    f.add_file("Indian Subcontinent.jpg", w=2225, h=2185, license="pd", short="Public domain", artist="NASA", name="Indian Subcontinent")
    f.file_search["Indian subcontinent"] = ["File:Indian Subcontinent.jpg"]
    media_trace.begin()
    out = waterfall.run("Indian subcontinent from space", "Satellite view of India and South Asia", "It stretches roughly 3,200 kilometres from north to south.")
    tr = media_trace.end(True)
    assert out["chosen"] == "wikimedia:Indian Subcontinent.jpg" and out["credit"] == "Photo: NASA (Public domain)" and waterfall.asked == []     # Openverse was never asked
    e = out["entry"]
    assert (e["source"], e["creator"], e["license"], e["rank"], e["entity"]) == ("wikimedia", "NASA", "Public domain", "A", "Indian subcontinent") and "commons.wikimedia.org/wiki/File:Indian_Subcontinent.jpg" in e["landing_url"]
    assert e["attribution"].startswith('"Indian Subcontinent" by NASA, Public domain') and "via Wikimedia Commons" in e["attribution"]
    assert tr["src"]["wiki"]["out"] == "hit" and tr["src"]["wiki"]["cands"] == 1 and tr["src"]["review"]["via"] == "wiki"
    from engine import assets
    block = assets.credits_block([e], [])
    assert "Image credits:" in block and "NASA" in block and "https://commons.wikimedia.org/wiki/File:Indian_Subcontinent.jpg" in block   # the existing credit path writes it into the description


def test_when_the_reviewer_turns_the_wikipedia_pictures_down_openverse_is_asked_next(waterfall):
    ai_knobs.set({"sourcing_v2_on": True})
    f = waterfall.fake
    f.add_article("Harbour Town", description="Town", lead="Lead.jpg")
    f.add_file("Lead.jpg", license="cc0", short="CC0", artist="")
    waterfall.ov = [{"provider": "openverse", "id": "o1", "thumb_url": "https://t/o1", "full_url": "https://f/o1", "width": 3000, "height": 2000, "creator": "Bob", "creator_url": "", "landing_url": "",
                     "license": "BY 4.0", "alt": "", "download_location": "", "attribution": "x"}]
    waterfall.verdict = lambda g: None if g[0]["id"].startswith("Lead") else 0
    out = waterfall.run("Harbour Town", "", "")
    assert out["chosen"] == "openverse:o1" and waterfall.shown == [["Lead.jpg"], ["o1"]] and waterfall.asked == ["Harbour Town"]


def test_with_the_knob_off_the_wikipedia_route_is_never_asked(waterfall, monkeypatch):
    monkeypatch.setattr(wm, "candidates", lambda *a, **k: pytest.fail("the wiki route ran with the knob off"))
    monkeypatch.setattr(stock, "gather", lambda *a, **k: [])
    assert waterfall.run("Harbour Town", "", "") is None


def test_the_by_sa_knob_opens_share_alike_files_only_with_v2_on(waterfall):
    ai_knobs.set({"sourcing_v2_on": True})
    f = waterfall.fake
    f.add_article("Harbour Town", description="Town", lead="Lead.jpg")
    f.add_file("Lead.jpg", license="cc-by-sa-4.0", short="CC BY-SA 4.0", artist="Jane")
    assert waterfall.run("Harbour Town", "", "") is None and waterfall.shown == []
    ai_knobs.set({"sourcing_v2_on": True, "sourcing_allow_by_sa": True})
    wm._default.cache.clear()
    out = waterfall.run("Harbour Town", "", "")
    assert out["chosen"] == "wikimedia:Lead.jpg" and out["entry"]["rank"] == "S" and out["entry"]["license"] == "CC BY-SA 4.0"
