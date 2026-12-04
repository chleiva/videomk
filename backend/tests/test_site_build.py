"""The public website build (scripts/site.sh build): English at /, Spanish at /es/, hreflang pairs, a language switcher, no broken internal links, no app script.

Builds into a scratch folder (SITE_OUT / SITE_ASTRO_OUT): no AWS account is touched. Skipped when node or the frontend dependencies are not installed."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PAGES = ["privacy", "terms", "refunds", "support", "delete-account"]

pytestmark = pytest.mark.skipif(not shutil.which("npx") or not os.path.isdir(os.path.join(ROOT, "frontend", "node_modules")), reason="node and frontend dependencies needed")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    base = tmp_path_factory.mktemp("site")
    env = {**os.environ, "SITE_OUT": str(base / "out"), "SITE_ASTRO_OUT": str(base / "astro")}
    r = subprocess.run(["bash", os.path.join(ROOT, "backend", "scripts", "site.sh"), "build"], cwd=os.path.join(ROOT, "backend"), env=env, capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr[-2000:]
    return str(base / "out")


def read(site, rel):
    return open(os.path.join(site, rel), encoding="utf-8").read()


def test_both_languages_of_every_public_page_are_published(site):
    for p in PAGES:
        for prefix in ("", "es/", "ko/", "ja/"):
            assert os.path.isfile(os.path.join(site, prefix, p, "index.html")), f"{prefix}{p}"
    for l in ("ko", "ja"):   # Korean and Japanese (4 Dec 2026, machine translation): their pages carry their lang and the notice that the English prevails
        assert f'<html lang="{l}"' in read(site, f"{l}/index.html")[:300] and f'<html lang="{l}"' in read(site, f"{l}/terms/index.html")
        assert 'class="legal-mt-note"' in read(site, f"{l}/privacy/index.html") and f'hreflang="{l}"' in read(site, "terms/index.html")
    assert os.path.isfile(os.path.join(site, "es", "index.html")) and os.path.isfile(os.path.join(site, "index.html"))
    assert 'lang="es"' in read(site, "es/index.html")[:200] and 'lang="en"' in read(site, "index.html")[:200]
    for p in PAGES:
        assert '<html lang="es"' in read(site, f"es/{p}/index.html") and '<html lang="en"' in read(site, f"{p}/index.html")


def test_hreflang_pairs_are_reciprocal(site):
    for p in [""] + [f"{x}/" for x in PAGES]:
        en, es = read(site, f"{p}index.html"), read(site, f"es/{p}index.html")
        en_url, es_url = f"https://videomk.com/{p}", f"https://videomk.com/es/{p}"
        for html in (en, es):   # each language lists both, plus x-default = English
            assert f'hreflang="en" href="{en_url}"' in html and f'hreflang="es" href="{es_url}"' in html and f'hreflang="x-default" href="{en_url}"' in html
        assert f'rel="canonical" href="{en_url}"' in en and f'rel="canonical" href="{es_url}"' in es
    sm = read(site, "sitemap.xml")
    assert sm.count("<url>") == 24 and "https://videomk.com/ko/terms/" in sm and 'hreflang="ja"' in sm and "https://videomk.com/es/privacy/" in sm and 'hreflang="es"' in sm


def test_spanish_pages_are_spanish_and_have_the_switcher(site):
    for p in PAGES:
        es = read(site, f"es/{p}/index.html")
        assert "Saltar al contenido" in es and "Eliminar cuenta" in es and 'data-lang-option="en"' in es and 'href="/%s/"' % p in es   # the switcher points back to the English page
        assert "prevalece la versión en inglés" in es
        en = read(site, f"{p}/index.html")
        assert "Skip to content" in en and 'data-lang-option="es"' in en and 'href="/es/%s/"' % p in en and "the English version prevails" in en
    assert "Privacidad" in read(site, "es/index.html") and re.search(r'href="/es/privacy/?"', read(site, "es/index.html"))


def test_no_app_script_on_public_pages(site):
    """No sign-in or app code on the public pages. The only scripts left are inline blocks marked data-keep: the layout's menu (every page) and, on the home page, the motion switch
    in the head, the JSON-LD, the hero script and the page script (videos, reveals, dictation)."""
    for root, _dirs, files in os.walk(site):
        for f in files:
            if f.endswith(".html"):
                html = open(os.path.join(root, f), encoding="utf-8").read()
                for tag in re.findall(r"<script[^>]*>", html):
                    assert "data-keep" in tag, (os.path.join(root, f), tag)
                    assert "src=" not in tag and 'type="module"' not in tag
                for body in re.findall(r"<script[^>]*data-keep[^>]*>(.*?)</script>", html, flags=re.S):
                    assert "import " not in body and "localStorage" not in body and "oauth" not in body.lower()
                    assert "http" not in body.replace("https://schema.org", "").replace("https://videomk.com", "") or "application/ld+json" in html   # no third-party address in a script


def test_home_page_meets_the_google_brand_checks_and_the_budget(site):
    """docs/WEB_REDESIGN_2026.md section 10: the app name, the logo, what it does, and visible links to the Privacy Policy and Terms, in the HTML itself."""
    for prefix, lang in (("", "en"), ("es/", "es")):
        html = read(site, f"{prefix}index.html")
        assert html.count("<h1") == 1 and "VideoMK" in html and 'alt="' in html
        assert 'rel="icon"' in html and "icon-192.png" in html          # the logo is on the page
        assert re.search(rf'href="/{prefix}privacy/?"', html) and re.search(rf'href="/{prefix}terms/?"', html)   # visible links to the policy and the terms
        assert 'property="og:image" content="https://videomk.com/og.jpg"' in html and "application/ld+json" in html and '"SoftwareApplication"' in html
        assert len(re.findall(r"<script", html)) == 5 and html.count("data-keep") == 5     # motion switch, JSON-LD, hero, page, menu: nothing else
        scripts = re.findall(r"<script data-keep>(.*?)</script>", html, flags=re.S)
        assert sum(len(x.encode()) for x in scripts) < 6_500                                # all the page's script together (R309 budget: about 3 KB of motion on top of the 3 KB player)
        assert "location.replace" not in html and 'http-equiv="refresh"' not in html        # no redirect away from the home page
        assert "Agilegency Ltd" in html and "16838077" in html
        videos = re.findall(r"<video[^>]*>", html)
        assert len(videos) >= 6
        for v in videos:   # poster first, nothing downloaded until it is on screen, a name for screen readers
            assert "poster=" in v and 'preload="none"' in v and "aria-label=" in v and "autoplay" not in v
        # only the first video (the hero, the largest thing on the first screen) carries its poster in the HTML; the others wait in data-poster until they are near the screen
        assert ' poster="' in videos[0] and all(' poster="' not in v and 'data-poster="' in v for v in videos[1:])
        hero_poster = re.search(r' poster="([^"]+)"', videos[0]).group(1)
        assert 'rel="preload" as="image" href="' + hero_poster + '"' in html
        # the hero is narrated in the page's language and has a 1080p file for wide screens and a 720p one for phones (audit H08, S01)
        hero = re.search(r"<video[^>]*data-hero-video.*?</video>", html, re.S).group(0)
        assert ("bolsa" if lang == "es" else "volcano") in hero and re.search(r'<source src="/samples/\w+-1080\.mp4"[^>]*media="\(min-width: 48rem\)"', hero) and len(re.findall(r"<source", hero)) == 2
        for src in re.findall(r'(?:src|poster)="(/samples/[^"]+)"', html):
            assert os.path.isfile(os.path.join(site, src.lstrip("/"))), src
        for img in re.findall(r"<img[^>]*>", html):
            assert "alt=" in img
        assert len(html.encode()) < 60_000   # the page itself stays light; the media loads lazily
    # the headline is set on two lines (design bar: the second line carries the gradient), so it is read as the heading's text, not as one run of HTML
    def headline(html):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1))).strip()
    assert headline(read(site, "es/index.html")) == "Descríbelo. Obtén el video." and headline(read(site, "index.html")) == "Describe it. Get the video."
    assert os.path.isfile(os.path.join(site, "og.jpg")) and os.path.isdir(os.path.join(site, "samples"))


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", " ", html, flags=re.S)))


def test_home_page_states_the_numbers_of_the_plans_and_nothing_else(site):
    """R309, the credits-truth test on the BUILT pages: the text says what frontend/src/data/plan-facts.json (generated from the plans) says."""
    import json
    f = json.load(open(os.path.join(ROOT, "frontend", "src", "data", "plan-facts.json"), encoding="utf-8"))
    w, r, k4 = f["free"]["welcome_credits"], f["free"]["recurring_credits"], f["multiplier_4k"]
    en, es = _text(read(site, "index.html")), _text(read(site, "es/index.html"))
    assert f"New accounts get {w} credit" in en and f"then {r} free every {'week' if f['free']['cadence'] == 'weekly' else 'day'}" in en
    assert f"reciben {w} crédito" in es and f"{r} gratis cada {'semana' if f['free']['cadence'] == 'weekly' else 'día'}" in es
    assert "A 4K video uses more credits than the same video in 1080p" in en and "Un video en 4K usa más créditos" in es   # no ratio (lead correction 4 Dec 2026)
    assert f"{k4} times" not in en and f"{k4} veces" not in es
    assert f"{f['max_minutes']} minutes long with the Max plan" in en and f"up to {f['plans']['max']['attachments_per_video']} in one video with Max" in en
    for html in (en, es):
        for bad in ("5 credits", "5 créditos", "every day" if f["free"]["cadence"] == "weekly" else "every week", "cada día" if f["free"]["cadence"] == "weekly" else "cada semana", "Up to 100 photos", "or a presentation", "o una presentación"):
            assert bad not in html, bad
        # every "N credits" on the page is one of the plan's own numbers: the free credits or a plan's monthly allowance, never a per-minute rate
        allowances = {p["credits_per_month"] for p in f["plans"].values() if p["credits_per_month"]}
        for n in re.findall(r"(\d+) (?:free )?(?:credits?|créditos?)", html):
            assert int(n) in {w, r, 1} | allowances, n


def test_no_built_page_relates_credits_to_minutes(site):
    """Owner decision 4 Dec 2026: no public page (any language) says how many credits a minute of video takes; the app shows each video's exact
    credits before it starts. The same sentence rule as the catalog guard (tests/test_no_credit_minute_wording.py), here on the built HTML."""
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    from test_no_credit_minute_wording import unallowed_sentences
    pages = [os.path.join(dp, n) for dp, _, ns in os.walk(site) for n in ns if n.endswith(".html")]
    assert len(pages) > 10
    def blocks(html):   # one line per table cell, list item, paragraph and heading: a plan table's '300 credits a month' and '5 minutes' are separate cells
        html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
        return re.sub(r"<[^>]+>", " ", re.sub(r"</(?:td|th|tr|li|p|h\d|dt|dd|div|summary)>|<br\s*/?>", "\n", html))
    bad = {os.path.relpath(p, site): v for p in pages if (v := unallowed_sentences(blocks(read(site, os.path.relpath(p, site))), os.path.relpath(p, site)))}
    assert not bad, bad


def test_navigation_menu_footer_and_store_links(site):
    """R309: a fixed bar with the section links and Create, a menu for phones that works without script, a site-map footer with distinct landmark names; a store is linked only when it exists."""
    for prefix, names in (("", ("Main", "Menu", "Footer")), ("es/", ("Principal", "Menú", "Pie de página"))):
        for page in ("index.html", "privacy/index.html"):
            html = read(site, prefix + page)
            labels = re.findall(r'<nav[^>]*aria-label="([^"]+)"', html)
            assert labels == list(names), (prefix + page, labels)                      # three navigation landmarks, three different names (audit H19)
            assert '<details class="mk-menu"' in html and "<summary aria-label=" in html
            for anchor in ("gallery", "how", "pricing", "faq"):
                assert re.search(rf'href="(/{prefix})?#{anchor}"', html), (page, anchor)
            assert html.count('class="mk-foot-col"') == 4
            assert "apps.apple.com" not in html and "play.google.com" not in html and "mk-badge" not in html and "trademarks of Apple" not in html   # no store link is set in this build
    home = read(site, "index.html")
    for anchor in ("gallery", "how", "pricing", "faq"):
        assert f'id="{anchor}"' in home
    assert "data-theme-switch" not in home   # the dead theme switch is gone from the public pages (audit H21)


def test_privacy_tables_can_be_reached_by_keyboard(site):
    """Audit L01: a table that scrolls sideways on a phone is a focusable, named region."""
    for prefix in ("", "es/"):
        html = read(site, f"{prefix}privacy/index.html")
        boxes = re.findall(r'<div class="[^"]*overflow-x-auto[^"]*"[^>]*>', html)
        assert boxes and all('tabindex="0"' in b and 'role="region"' in b and "aria-label=" in b for b in boxes)


def _resolves(site, href):
    """The CloudFront rewrite of site_stack.py: a folder path serves its index.html."""
    path = href.split("#")[0].split("?")[0]
    if not path.startswith("/"):
        return True
    rel = path.lstrip("/")
    candidates = [rel] if "." in os.path.basename(rel) else [os.path.join(rel, "index.html")]
    return any(os.path.isfile(os.path.join(site, c)) for c in candidates)


def test_no_broken_internal_links(site):
    seen = 0
    for root, _dirs, files in os.walk(site):
        for f in files:
            if not f.endswith(".html"):
                continue
            html = open(os.path.join(root, f), encoding="utf-8").read()
            for href in re.findall(r'(?:href|src)="([^"]+)"', html):
                if href.startswith(("http", "mailto:", "#", "data:")):
                    continue
                seen += 1
                assert _resolves(site, href), f"{os.path.join(root, f)}: broken {href}"
    assert seen > 50
