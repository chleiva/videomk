"""R429 W0 browser check (D1 to D6) against invented fixtures. No network beyond localhost; every API call and media file is served by Playwright route mocks.
Run: /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 check_w0.py  (needs `astro dev --port 4399` running in frontend/ and the installed Google Chrome)."""
import base64, json, os, re, sys, time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
SHOTS = os.path.join(HERE, "shots")
BASE = "http://127.0.0.1:4399"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def jwt():
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{b({'alg': 'none'})}.{b({'sub': 'user-demo', 'email': 'demo@example.com'})}.x"


def poster(i, big=True):
    return {"small": f"https://media.test/{'poster_tall' if big else 'poster_wide'}.png", "large": f"https://media.test/{'poster_tall' if big else 'poster_wide'}.png", "t0": i * 2.0, "t1": i * 2.0 + 2.0, "w": 720, "h": 1280}


def plan(aspect="16:9", draft=False, tall=False):
    cands = [
        {"provider": "openverse", "id": "ok1", "thumb_url": "https://media.test/harbour.png", "creator": "tidewatch", "license": "CC BY 4.0", "alt": "Harbour at dawn", "width": 640, "height": 360},
        {"provider": "openverse", "id": "bad1", "thumb_url": "https://media.test/missing/Map_of-Tidewater-Bay-1790-chart.jpg", "creator": "quillmaker", "license": "CC BY-SA 3.0", "alt": "Map of-Tidewater-Bay-1790-chart", "width": 640, "height": 360},
        {"provider": "openverse", "id": "slow1", "thumb_url": "https://media.test/slow/cove.png", "creator": "northpier", "license": "CC0", "alt": "Cove at low tide", "width": 640, "height": 360},
        {"provider": "unsplash", "id": "ok2", "thumb_url": "https://media.test/cove.png", "creator": "Mara Quill", "license": "Unsplash License", "alt": "Quiet cove", "width": 640, "height": 360},
        {"provider": "openverse", "id": "bad2", "thumb_url": "https://media.test/missing/Lighthouse_Reef-Log-1802.jpg", "creator": "reefreader", "license": "CC BY 4.0", "alt": "Lighthouse Reef-Log-1802", "width": 640, "height": 360},
    ]
    words = "The harbour wakes before the town does and the first boats slip out into pale water"
    beats = [
        {"id": "aaaaaaa1", "narration": words, "scene": {"type": "image", "props": {"image_query": "harbour at dawn", "alt": "harbour"}}, "photo": {"url": None, "credit": "tidewatch", "chosen": "openverse:ok1", "no_photo": False}, "candidates": cands, "duration": 6.2, "silent": False, "hold": None, "poster": poster(0, tall)},
        {"id": "aaaaaaa2", "narration": "Fishing here is older than any map of the coast and the families remember every season", "scene": {"type": "title", "props": {"title": "Life on the quay", "subtitle": ""}}, "duration": 5.1, "silent": False, "hold": None, "poster": poster(1, tall)},
        {"id": "aaaaaaa3", "narration": "Watch the nets come in over the rail while the gulls argue about who gets the first share", "scene": {"type": "clip", "props": {"clip_query": "fishing nets", "alt": "nets"}}, "clip": {"has_clip": True, "segments": 1, "queries": ["fishing nets"]}, "duration": 6.0, "silent": False, "hold": None, "poster": poster(2, tall)},
        {"id": "aaaaaaa4", "narration": "The old chart shows every shoal and every channel the pilots used to bring the cargo in", "scene": {"type": "map", "props": {"place": "Tidewater Bay"}}, "duration": 6.5, "silent": False, "hold": None, "poster": poster(3, tall)},
        {"id": "aaaaaaa5", "narration": "", "silent": True, "hold": 4.0, "scene": {"type": "image", "props": {"image_query": "empty quay at night", "alt": "quay"}}, "photo": {"url": None, "no_photo": False}, "candidates": [], "duration": 4.0, "poster": poster(4, tall)},
        {"id": "aaaaaaa6", "narration": "A few lines on the board are enough to explain how the tide moves through the narrow gap", "scene": {"type": "whiteboard", "props": {"steps": ["a", "b"]}}, "duration": 7.0, "silent": False, "hold": None, "poster": poster(5, tall)},
    ]
    return {
        "video_id": "v1", "rev": 4 if draft else 3, "status": "READY", "edit_state": "READY", "edit_mode": None, "edit_error": None, "progress": None,
        "frame": {"aspect": aspect, "resolution": "1080p", "width": 1080, "height": 1920 if aspect == "9:16" else 608},
        "title": "Harbour mornings", "description": "", "theme": "midnight", "mood": "calm", "captions": True, "voice": "Joanna", "voices": {},
        "beats": beats, "chapters": [], "final": {"url": "https://media.test/%s.mp4" % ("tall" if tall else "wide"), "rev": 3},
        "preview": {"url": ("https://media.test/%s.mp4" % ("tall" if tall else "wide")) if draft else None, "rev": 4 if draft else None},
        "limits": {"max_beats": 40, "min_words": 6, "max_words": 70}, "scene_types": ["title", "bullets", "clip", "map"],
    }


class Mock:
    def __init__(self):
        self.plan = plan()
        self.posts = []
        self.pending = []

    def release(self):
        for r in self.pending:
            r.fulfill(path=os.path.join(ASSETS, "cove.png"), content_type="image/png")
        self.pending = []

    def attach(self, ctx):
        def backend(route, request):
            u = request.url
            if request.method == "GET" and re.search(r"/users/[^/]+/videos/[^/]+/plan$", u):
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(self.plan))
            if request.method == "POST" and u.endswith("/edits"):
                self.posts.append(json.loads(request.post_data or "{}"))
                return route.fulfill(status=200, content_type="application/json", body="{}")
            return route.fulfill(status=404, content_type="application/json", body="{}")

        def media(route, request):
            u = request.url
            if "/missing/" in u:
                return route.fulfill(status=404, body="nope")
            if "/slow/" in u:
                self.pending.append(route)   # held until the check has seen the loading state
                return
            name = u.split("media.test/")[1].split("?")[0]
            ctype = "video/mp4" if name.endswith(".mp4") else "image/png"
            return route.fulfill(path=os.path.join(ASSETS, name), content_type=ctype)

        ctx.route("https://backend.videomk.com/**", backend)
        ctx.route("https://login.videomk.com/**", lambda r, q: r.fulfill(status=400, body="{}"))
        ctx.route("https://media.test/**", media)


def new_page(p, mock, locale="en", width=1440, height=900):
    browser = p.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": width, "height": height}, locale=locale, color_scheme="light")
    tok = json.dumps({"access_token": "a", "id_token": jwt(), "refresh_token": "r", "expires_at": int(time.time() * 1000) + 3_600_000})
    ctx.add_init_script(f"localStorage.setItem('vmk_auth_tokens', {json.dumps(tok)}); localStorage.setItem('vmk_locale', '{locale}');")
    mock.attach(ctx)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return browser, ctx, page, errors


def open_editor(page):
    page.goto(f"{BASE}/edit/?id=v1", wait_until="domcontentloaded")
    page.wait_for_selector(".editor-grid", timeout=60000)
    ok = page.get_by_role("button", name="OK")
    if ok.count():
        ok.first.click()


def box_ratio(page, sel):
    b = page.locator(sel).first.bounding_box()
    return b["width"] / b["height"], b


def run():
    with sync_playwright() as p:
        # ------------------------------------------------------------- S1: 16:9, published only, English
        mock = Mock()
        browser, ctx, page, errors = new_page(p, mock)
        open_editor(page)
        page.wait_for_timeout(500)
        body = page.inner_text("body")
        chips = [c.strip() for c in page.locator(".scene-top .badge-neutral").all_inner_texts()]
        check("D1 chips are plain words for all six scenes", chips == ["Picture", "Title", "Video clip", "Map", "Picture", "Whiteboard"], str(chips))
        check("D1 no raw key anywhere on the page", "editor.scene_type" not in body and "editor." not in body.replace("editor.videomk", ""), "")
        tabs = page.locator("[role=tab]")
        t_draft, t_pub = tabs.nth(0), tabs.nth(1)
        check("D3 Draft tab reads 'No draft yet', is disabled and not selected", t_draft.inner_text().strip() == "No draft yet" and t_draft.is_disabled() and t_draft.get_attribute("aria-selected") == "false", t_draft.inner_text())
        check("D3 Published tab is the selected one and has no revision number", t_pub.get_attribute("aria-selected") == "true" and t_pub.inner_text().strip() == "Published", t_pub.inner_text())
        check("D3 no 'r1' / '(r3)' / 'Revision' leak in the page or tooltips", not re.search(r"\(r\d+\)|\br\d\b|Revision", body) and not page.locator("[title*='Revision']").count(), "")
        vsrc = page.locator(".editor-video video").get_attribute("src")
        check("D3 the stage plays the published video", vsrc.endswith("/wide.mp4"), vsrc)
        r, b = box_ratio(page, ".editor-stage .player")
        check("D4 16:9 stage is about 1.78", abs(r - 16 / 9) < 0.03, f"{r:.3f} {b['width']:.0f}x{b['height']:.0f}")
        check("D4 first frame is a poster, not white", (page.locator(".editor-video video").get_attribute("poster") or "").endswith("poster_wide.png") or (page.locator(".editor-video video").get_attribute("poster") or "").endswith("poster_tall.png"), page.locator(".editor-video video").get_attribute("poster"))
        check("D6 silent pause card says so", "Silent pause · 4 s" in page.locator(".editor-scenes").inner_text())
        page.screenshot(path=f"{SHOTS}/w0_01_wide_published_en.png")

        # D6: edit another scene; the preview must be allowed with a silent pause in the video
        page.locator(".scene-main").nth(1).click()
        page.fill("#narr", "Fishing here is older than any map of the coast and every family remembers each season well")
        page.wait_for_timeout(300)
        prev = page.locator(".editor-actions button").first
        check("D6 Preview is enabled with a silent pause in the video", not prev.is_disabled(), prev.inner_text())
        check("D6 no 'fix the highlighted scenes' hint", page.locator(".hint-bad[role=status]").count() == 0)
        check("D6 the silent scene is not marked 'needs attention'", "needs attention" not in page.locator(".scene-main").nth(4).inner_text())
        page.locator(".scene-main").nth(4).click()
        check("D6 silent scene inspector: note instead of a narration box", page.locator("[data-testid=silent-note]").count() == 1 and page.locator("#narr").count() == 0)
        page.screenshot(path=f"{SHOTS}/w0_02_silent_pause.png")

        # D5: a clip scene
        page.locator(".scene-main").nth(2).click()
        check("D5 clip scene has no layout select", page.locator("#stype").count() == 0)
        ro = page.locator("[data-testid=scene-readonly]")
        check("D5 read-only layout label shows 'Video clip' (not 'Title' or any wrong value)", ro.inner_text().strip() == "Video clip", ro.inner_text())
        check("D5 plain note: the scene is made from your words", "made from your words" in page.inner_text(".editor-inspector"))
        page.screenshot(path=f"{SHOTS}/w0_03_clip_readonly.png")
        page.fill("#narr", "Watch the nets come over the rail while the gulls argue about the first share of the catch")
        page.wait_for_timeout(300)
        page.locator(".editor-actions button").first.click()
        page.wait_for_timeout(500)
        ops = (mock.posts[-1] if mock.posts else {}).get("ops", [])
        kinds = [(o["op"], o.get("id")) for o in ops]
        check("D5 only the words are sent for the clip scene (no set_scene, scene not replaced)", ("set_narration", "aaaaaaa3") in kinds and not any(o["op"] == "set_scene" and o.get("id") == "aaaaaaa3" for o in ops), str(kinds))
        check("existing: 40-ops cap and base_rev are untouched in the request", mock.posts and mock.posts[-1].get("base_rev") == 3 and mock.posts[-1].get("mode") == "preview" and len(ops) <= 40, str(mock.posts[-1] if mock.posts else None)[:120])
        # a map scene too
        page.locator(".scene-main").nth(3).click()
        check("D5 map scene has no layout select either", page.locator("#stype").count() == 0 and page.locator("[data-testid=scene-readonly]").inner_text().strip() == "Map")
        # an editable scene keeps its select, with the plain note and the right value
        page.locator(".scene-main").nth(1).click()
        check("an editable scene keeps its layout select with the right value", page.locator("#stype").input_value() == "title")
        check("the select lists 8 plain labels", page.locator("#stype option").all_inner_texts() == ["Title", "List", "Steps", "Chart", "Timeline", "Key number", "Quote", "Picture"], str(page.locator("#stype option").all_inner_texts()))
        check("the label is 'Layout' not 'Visual'", page.locator("label[for=stype]").inner_text().strip() == "Layout")

        # D2: the picker
        page.locator(".scene-main").nth(0).click()
        page.wait_for_selector(".pic-tile")
        page.wait_for_timeout(700)
        states = page.locator(".pic-tile").evaluate_all("els => els.map(e => e.dataset.state)")
        check("D2 five tiles: some loading, some loaded, some failed at the same time", states.count("loading") >= 1 and states.count("loaded") >= 2 and states.count("error") == 2, str(states))
        page.screenshot(path=f"{SHOTS}/w0_04_picker_loading_error.png")
        vis = page.inner_text(".editor-inspector")
        check("D2 no file name / alt text on screen", not re.search(r"Tidewater|Reef-Log|Map of", vis), "")
        check("D2 failed tiles say 'Couldn’t show this picture' and have no <img>", page.locator(".pic-tile[data-state=error] .pic-missing").count() == 2 and page.locator(".pic-tile[data-state=error] img").count() == 0)
        check("D2 every tile shows its credit line in every state", all(("·" in t) for t in page.locator(".pic-credit").all_inner_texts()) and page.locator(".pic-credit").count() == 5, str(page.locator(".pic-credit").all_inner_texts()))
        boxes = page.locator(".pic-box").evaluate_all("els => els.map(e => { const r = e.getBoundingClientRect(); return r.width / r.height; })")
        check("D2 every tile keeps its 16:9 box in all states", all(abs(x - 16 / 9) < 0.02 for x in boxes), str([round(x, 2) for x in boxes]))
        # a failed tile is still choosable: pick_image goes out for it
        page.locator(".pic-tile[data-state=error]").first.click()
        check("D2 a failed tile can still be chosen", page.locator(".pic-tile[data-state=error]").first.get_attribute("aria-pressed") == "true")
        mock.release()
        page.wait_for_timeout(800)
        states2 = page.locator(".pic-tile").evaluate_all("els => els.map(e => e.dataset.state)")
        check("D2 the slow picture ends loaded", states2.count("loading") == 0 and states2.count("loaded") == 3, str(states2))
        check("D2 wording: 'Describe the picture' and 'Find another picture'", "Describe the picture" in vis and "Find another picture" in vis)
        page.screenshot(path=f"{SHOTS}/w0_05_picker_settled.png")
        page.locator(".editor-actions button").first.click()
        page.wait_for_timeout(500)
        ops2 = mock.posts[-1].get("ops", [])
        check("D2 choosing the failed tile sends pick_image", any(o["op"] == "pick_image" and o["candidate"] == "openverse:bad1" for o in ops2), str([o["op"] for o in ops2]))
        check("no page errors in S1", not errors, str(errors)[:200])

        # aspect ratios for the stage: 9:16, 1:1, 4:5
        for aspect, want in (("9:16", 9 / 16), ("1:1", 1.0), ("4:5", 0.8)):
            mock.plan = plan(aspect=aspect, tall=(aspect == "9:16"))
            open_editor(page)
            page.wait_for_timeout(300)
            r, b = box_ratio(page, ".editor-stage .player")
            cont = page.locator(".editor-video").bounding_box()
            check(f"D4 {aspect} stage has the video's shape", abs(r - want) < 0.03 and b["width"] <= cont["width"] + 1, f"{r:.3f} stage {b['width']:.0f}x{b['height']:.0f} in pane {cont['width']:.0f}")
        mock.plan = plan(aspect="9:16", tall=True)
        open_editor(page)
        page.wait_for_timeout(800)
        r, b = box_ratio(page, ".editor-stage .player")
        cont = page.locator(".editor-video").bounding_box()
        check("D4 9:16 stage is a tall box of the video's own shape (not a thin strip in a wide box)", b["width"] >= 300 and b["height"] >= 560 and abs(b["width"] / b["height"] - 9 / 16) < 0.03, f"{b['width']:.0f}x{b['height']:.0f} in pane {cont['width']:.0f}")
        check("D4 poster is the selected scene's picture", (page.locator(".editor-video video").get_attribute("poster") or "").endswith("poster_tall.png"))
        page.screenshot(path=f"{SHOTS}/w0_06_tall_published.png")
        ctx.close(); browser.close()

        # ------------------------------------------------------------- S2: 9:16 with a draft (both tabs work)
        mock = Mock(); mock.plan = plan(aspect="9:16", draft=True, tall=True)
        browser, ctx, page, errors = new_page(p, mock)
        open_editor(page)
        tabs = page.locator("[role=tab]")
        check("D3 with a draft the first tab reads 'Draft' (no revision number) and is enabled", tabs.nth(0).inner_text().strip() == "Draft" and not tabs.nth(0).is_disabled(), tabs.nth(0).inner_text())
        check("D3 with a draft it is the selected tab and plays the draft", tabs.nth(0).get_attribute("aria-selected") == "true")
        tabs.nth(1).click(); page.wait_for_timeout(300)
        check("D3 switching to Published selects it", tabs.nth(1).get_attribute("aria-selected") == "true" and tabs.nth(0).get_attribute("aria-selected") == "false")
        r, b = box_ratio(page, ".editor-stage .player")
        check("D4 9:16 draft/published stage keeps its shape", abs(r - 9 / 16) < 0.03, f"{r:.3f}")
        page.screenshot(path=f"{SHOTS}/w0_07_tall_draft_tabs.png")
        check("no page errors in S2", not errors, str(errors)[:200])
        ctx.close(); browser.close()

        # ------------------------------------------------------------- S3: Spanish
        mock = Mock()
        browser, ctx, page, errors = new_page(p, mock, locale="es")
        open_editor(page)
        page.wait_for_timeout(500)
        chips = [c.strip() for c in page.locator(".scene-top .badge-neutral").all_inner_texts()]
        check("D1 Spanish chips", chips == ["Imagen", "Título", "Clip de video", "Mapa", "Imagen", "Pizarra"], str(chips))
        tabs = page.locator("[role=tab]")
        check("D3 Spanish: 'Aún no hay borrador' / 'Publicado'", tabs.nth(0).inner_text().strip() == "Aún no hay borrador" and tabs.nth(1).inner_text().strip() == "Publicado", tabs.nth(0).inner_text())
        check("D1 no raw key in Spanish", "editor." not in page.inner_text("body"))
        page.locator(".scene-main").nth(2).click()
        check("D5 Spanish read-only note", "se hace a partir de tus palabras" in page.inner_text(".editor-inspector"))
        page.screenshot(path=f"{SHOTS}/w0_08_spanish_clip_readonly.png")
        ctx.close(); browser.close()

    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)} passed, {len(bad)} failed")
    with open(f"{HERE}/check_w0_result.json", "w") as f:
        json.dump([{"name": n, "ok": ok, "detail": d} for n, ok, d in results], f, indent=1, ensure_ascii=False)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run())
