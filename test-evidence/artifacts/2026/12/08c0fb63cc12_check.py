# R315 local browser check: the web Composer in a real browser against a FAKE back end (every request that is not the local dev server is answered here or aborted: nothing reaches QA or prod).
# Invented token (unsigned, sub "u-test-1"), invented synthetic videos (ffmpeg testsrc). Usage: python3 check.py <base url> <dir with long25.mp4, short8.mp4> <out dir> [scenario]
import base64, json, re, sys, time
from playwright.sync_api import sync_playwright

BASE, MEDIA, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
SCEN = sys.argv[4] if len(sys.argv) > 4 else "upload"
API, VID, S3 = "https://api.invalid.test", "https://vid.invalid.test", "https://vmk-media.s3.eu-west-1.amazonaws.com"
U = "u-test-1"
b64 = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
ID_TOKEN = f"{b64({'alg': 'none'})}.{b64({'sub': U})}.x"
TOKENS = {"access_token": "a", "id_token": ID_TOKEN, "expires_at": int(time.time() * 1000) + 3600_000}
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS", "Access-Control-Expose-Headers": "ETag"}
CAPS = {
    "aspects": [{"id": "16:9", "label": "Landscape", "ready": True}, {"id": "9:16", "label": "Portrait", "ready": True}],
    "resolutions": [{"id": "1080p", "label": "1080p", "credits_multiplier": 1, "aspects": ["16:9", "9:16"]}],
    "platforms": [{"id": "other", "label": "Just a video", "aspect": "16:9", "resolution": "1080p", "recommended_minutes": 1, "max_minutes": None}],
    "languages": [], "lengths": {"min_minutes": 0.25, "max_minutes": 12, "presets": [0.5, 1, 2, 3, 5]}, "max_photos": 500, "intake": True, "quote": True,
    "ai_consent": {"required": True, "version": 1, "consented": True, "consent": {"at": "2026-12-01T10:00:00Z"}, "providers": []},
    "video_upload": {"enabled": True, "available": True, "paused": False, "clips_per_day": 10, "clips_left_today": 9, "clips_per_video": 500, "max_bytes": 235929600, "used_seconds": 15,
                     "formats": ["video/mp4", "video/quicktime", "video/webm"], "api_url": VID, "requires_plan": None, "prepare_after_create": True, "whole_file": True, "understands_long_videos": True,
                     "whole_file_limits": {"max_bytes": 20000000000, "max_seconds": 14400, "light_seconds": 20, "transient_days": 7, "transient_bytes": 20000000000, "upload": "library_raw_multipart", "flag": "transient"}},
}
PART = 400_000
log = {"calls": [], "slot_bodies": [], "puts": [], "complete": [], "polls": 0, "deletes": [], "brief": [], "quote": [], "generate": [], "clip_slots": [], "aborted": []}
state = {"size": {}, "fail_part2": SCEN == "retry", "polls": {}}


def item(mid):
    return {"id": mid, "kind": "video", "original": True, "added": "2026-12-01T10:00:00Z", "w": 640, "h": 360, "bytes": state["size"].get(mid, 0), "duration": 25.0, "has_audio": True, "sound": False,
            "description": "", "used_seconds": 15, "thumb_url": "", "collections": [], "transient": True}


def handle(route):
    req = route.request
    url, method = req.url, req.method
    if url.startswith(BASE):
        return route.continue_()
    if url.startswith("data:") or url.startswith("blob:"):
        return route.continue_()
    if method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS)
    body = None
    try:
        body = req.post_data_json if req.post_data and req.headers.get("content-type", "").startswith("application/json") else None
    except Exception:
        body = None
    def js(status, obj):
        return route.fulfill(status=status, headers={**CORS, "Content-Type": "application/json"}, body=json.dumps(obj))
    if url.startswith(S3):
        if method == "PUT":
            n = int(re.search(r"partNumber=(\d+)", url).group(1))
            size = len(req.post_data_buffer or b"")
            log["puts"].append({"n": n, "bytes": size})
            if n == 2 and state["fail_part2"]:
                state["fail_part2"] = False
                return route.abort("connectionreset")
            time.sleep(0.5)
            return route.fulfill(status=200, headers={**CORS, "ETag": f'"etag{n}"'}, body="")
        return route.fulfill(status=204, headers=CORS)
    path = url.split("?")[0]
    log["calls"].append(f"{method} {url[:140]}")
    if path == f"{API}/users/{U}/capabilities":
        return js(200, CAPS)
    if path == f"{API}/users/{U}/wallet":
        return js(200, {"balance": 40, "unlimited": False, "buckets": []})
    if path == f"{API}/users/{U}/videos" and method == "GET":
        return js(200, {"items": [{"video_id": "v0", "status": "complete"}]})
    if path == f"{API}/users/{U}/videos/quote":
        log["quote"].append(body)
        return js(200, {"credits": 2, "eta_seconds": {"high": 240}, "allowed": True, "enough": True, "balance": 40, "price_token": "tok-1", "capacity": {"fits_all": True}})
    if path == f"{API}/users/{U}/videos/brief":
        log["brief"].append(body)
        if SCEN == "needs_media":
            return js(200, {"status": "not_supported", "reason": "needs_media", "message": "For this, VideoMK needs your recording. Attach your video or photos and create again.", "suggestion": ""})
        return js(200, {"status": "ok", "brief": {}})
    if path == f"{API}/users/{U}/videos/generate":
        log["generate"].append(body)
        return js(202, {"video_id": "vid-new-1", "status": "queued"})
    lib = f"{API}/users/{U}/library"
    if path == f"{lib}/items" and method == "POST":
        log["slot_bodies"].append(body)
        if SCEN == "full":
            return js(200, {"items": [{"index": i, "status": "error", "code": "transient_full", "message": "Too many videos waiting to be used. Try again after your video is made.", "limit_bytes": 20000000000} for i, _ in enumerate(body["items"])]})
        out = []
        for i, r in enumerate(body["items"]):
            mid = f"a1b2c3d4e5f6071{len(state['size'])}"
            state["size"][mid] = r["size_bytes"]
            parts = [{"n": k + 1, "url": f"{S3}/library/{U}/{mid}.mp4?partNumber={k + 1}&X-Amz-Signature=fake", "bytes": min(PART, r["size_bytes"] - k * PART)} for k in range(-(-r["size_bytes"] // PART))]
            out.append({"index": i, "status": "upload", "id": mid, "expires_in": 7200, "upload": {"type": "multipart", "part_size": PART, "parts": parts}})
        return js(200, {"items": out})
    if path == f"{lib}/items/delete":
        log["deletes"].append(body)
        return js(200, {"deleted": len(body.get("ids", []))})
    m = re.match(rf"{re.escape(lib)}/items/([0-9a-f]+)$", path)
    if m and method == "POST":
        log["complete"].append({"id": m.group(1), **(body or {})})
        return js(202, {"status": "processing", "id": m.group(1)})
    if path == f"{lib}/items" and method == "GET" and "ids=" in url:
        log["polls"] += 1
        ids = url.split("ids=")[1].split(",")
        out = []
        for mid in ids:
            state["polls"][mid] = state["polls"].get(mid, 0) + 1
            out.append({"id": mid, "status": "ready", "item": item(mid)} if state["polls"][mid] >= 2 else {"id": mid, "status": "processing"})
        return js(200, {"items": out})
    if url.startswith(VID):
        if method == "POST" and path.endswith("/video-uploads"):
            log["clip_slots"].append(body)
            return js(503, {"code": "video_upload_paused", "message": "Adding video clips is paused for a while."})   # the clip path is not what is checked here: it only has to be the path taken
        return js(404, {})
    log["aborted"].append(f"{method} {url[:160]}")
    return js(404, {})


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 1180, "height": 900}, locale="en-US")
    ctx.add_init_script(f"try {{ localStorage.setItem('vmk_auth_tokens', JSON.stringify({json.dumps(TOKENS)})); }} catch (e) {{}}")
    ctx.route("**/*", handle)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text[:300]}") if m.type == "error" else None)
    page.goto(f"{BASE}/new", wait_until="domcontentloaded")
    page.wait_for_selector("#create-text", timeout=60000)
    out = {"scenario": SCEN}
    if SCEN == "needs_media":
        page.fill("#create-text", "Add subtitles to my recording of the talk")
        page.click("button.compose-go")
        page.wait_for_selector("[role=dialog] h2, .sheet h2, dialog h2", timeout=15000)
        out["sheet_title"] = page.locator("[role=dialog] h2, .sheet h2, dialog h2").first.inner_text()
        out["sheet_text"] = page.locator("[role=dialog], .sheet, dialog").first.inner_text()[:400]
        out["brief_body"] = log["brief"][-1]
        page.screenshot(path=f"{OUT}/needs_media.png")
    else:
        page.set_input_files("input[type=file][multiple]", [f"{MEDIA}/long25.mp4"] if SCEN == "remove" else [f"{MEDIA}/long25.mp4", f"{MEDIA}/short8.mp4"])
        seen = []
        t0 = time.time()
        shot = False
        while time.time() - t0 < 60:
            labels = [x.get_attribute("aria-label") or "" for x in page.locator(".atile, [role=listitem]").all()]
            dock = page.locator(".attach-dock, .dock").first.inner_text() if page.locator(".attach-dock, .dock").count() else ""
            snap = " | ".join(labels) + " || " + dock.replace("\n", " ")
            if not seen or seen[-1] != snap:
                seen.append(snap)
            if not shot and "ploading" in snap and len(log["puts"]) >= 1:
                page.screenshot(path=f"{OUT}/{SCEN}_uploading.png"); shot = True
            if SCEN == "full" and time.time() - t0 > 4:
                out["hint_after_fail"] = page.locator("#create-hint").first.inner_text()
                break
            if log["polls"] >= 2 and any("ready" in s or True for s in seen) and time.time() - t0 > 6 and len(log["complete"]) >= 1 and state["polls"] and all(v >= 2 for v in state["polls"].values()):
                break
            page.wait_for_timeout(150)
        page.wait_for_timeout(1200)
        out["strip_states"] = seen[-12:]
        page.screenshot(path=f"{OUT}/{SCEN}_ready.png")
        if SCEN == "remove":
            page.click(".dock-count"); page.wait_for_selector(".agrid")
            page.click(".agrid-top .agrid-link"); page.click(".agrid-cell"); page.click(".agrid-remove")
            page.wait_for_timeout(7500)   # the Undo window (6 s) ends: the removal is final
            out["after_remove_items"] = page.locator(".agrid-cell").count()
            page.screenshot(path=f"{OUT}/{SCEN}_removed.png")
        else:
            page.fill("#create-text", "Keep my whole talk and add subtitles in Spanish")
            page.wait_for_timeout(900)
            page.click("button.compose-go")
        try:
            if SCEN == "remove": raise RuntimeError("no Create in this scenario")
            page.wait_for_url("**/generations**", timeout=20000)
            out["navigated"] = page.url.replace(BASE, "")
        except Exception as e:
            out["navigated"] = f"no ({str(e)[:120]})"
            page.screenshot(path=f"{OUT}/{SCEN}_after_create.png")
            out["hint"] = page.locator("#create-hint").first.inner_text() if page.locator("#create-hint").count() else ""
    out.update({"slot_bodies": log["slot_bodies"], "puts": log["puts"], "complete": log["complete"], "polls": log["polls"], "deletes": log["deletes"], "clip_slots": log["clip_slots"],
                "brief": log["brief"], "quote_last": log["quote"][-1] if log["quote"] else None, "quotes": len(log["quote"]), "generate": log["generate"], "unknown_calls": log["aborted"], "page_errors": errors[:12]})
    print(json.dumps(out, indent=1)[:9000])
    browser.close()
