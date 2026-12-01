# R315 live upload check against QA (lead's go, 1 Dec 2026): the web app from origin/main on localhost:4321, signed in as the QA reviewer account, two synthetic videos.
# NO Create, no generation. Nothing secret is printed or stored: the password is read from its file and typed into the hosted sign-in page; tokens, signed links and headers are never logged
# (S3 requests are logged as method + part number + status only). Usage: python3 live.py <media dir> <out dir> <api base>
import json, os, re, sys, time
from playwright.sync_api import sync_playwright

MEDIA, OUT, API = sys.argv[1], sys.argv[2], sys.argv[3].rstrip("/")
BASE = "http://localhost:4321"
SMALL, BIG = f"{MEDIA}/r315_small_25s.mp4", f"{MEDIA}/r315_big_30s.mp4"
_c = json.load(open(os.path.expanduser("~/.videomk-review-accounts")))["qa"]["google"]
EMAIL, _PW = _c["email"], _c["password"]
T0 = time.time()
now = lambda: round(time.time() - T0, 2)
ev, pending = [], []          # what happened on the wire (no links, no headers); API responses whose body is still to be read
report = {"steps": {}}


other = {"generate": 0, "brief": 0, "quote": 0}


def on_request(req):
    u = req.url
    for k in other:
        if u.startswith(API) and u.split("?")[0].endswith(f"/videos/{k}"):
            other[k] += 1
    if "/library/items" in u and u.startswith(API):
        body = None
        try:
            body = req.post_data_json if req.method == "POST" else None
        except Exception:
            body = None
        if isinstance(body, dict) and "items" in body:
            body = {"items": [{k: (v[:8] + "..." if k == "sha256" else v) for k, v in i.items()} for i in body["items"]]}
        ev.append({"t": now(), "k": "api>", "m": req.method, "p": u[len(API):].split("/library", 1)[1].split("&")[0][:60], "body": body})
    elif re.search(r"\.s3[.-][a-z0-9-]*\.?amazonaws\.com", u) and req.method in ("PUT", "POST"):
        m = re.search(r"partNumber=(\d+)", u)
        ev.append({"t": now(), "k": "s3>", "m": req.method, "part": int(m.group(1)) if m else None})


def on_response(resp):
    req, u = resp.request, resp.url
    if "/library/items" in u and u.startswith(API):
        pending.append((now(), req.method, u[len(API):].split("/library", 1)[1].split("&")[0][:60], resp))
    elif re.search(r"\.s3[.-][a-z0-9-]*\.?amazonaws\.com", u) and req.method in ("PUT", "POST"):
        m = re.search(r"partNumber=(\d+)", u)
        h = resp.headers
        ev.append({"t": now(), "k": "s3<", "m": req.method, "part": int(m.group(1)) if m else None, "status": resp.status, "etag": bool(h.get("etag")),
                   "exposes_etag": "etag" in (h.get("access-control-expose-headers") or "").lower(), "allow_origin": h.get("access-control-allow-origin")})


def on_failed(req):
    u = req.url
    if re.search(r"\.s3[.-][a-z0-9-]*\.?amazonaws\.com", u) and req.method in ("PUT", "POST"):
        m = re.search(r"partNumber=(\d+)", u)
        ev.append({"t": now(), "k": "s3x", "m": req.method, "part": int(m.group(1)) if m else None, "why": (req.failure or "")[:40]})


def slim(method, path, status, b):
    """An API answer without links: statuses, ids, counts."""
    if not isinstance(b, dict):
        return {"status": status}
    if isinstance(b.get("items"), list) and method == "POST" and path == "/items":
        out = []
        for a in b["items"]:
            up = a.get("upload") or {}
            out.append({"status": a.get("status"), "id": a.get("id"), "code": a.get("code"), "type": up.get("type"), "part_size": up.get("part_size"), "parts": len(up.get("parts") or []) or None,
                        "parts_done": sorted(p.get("n") for p in a.get("parts_done") or []) if "parts_done" in a else None, "expires_in": a.get("expires_in")})
        return {"http": status, "items": out}
    if isinstance(b.get("items"), list):
        return {"http": status, "items": [{"id": a.get("id"), "status": a.get("status"), "code": a.get("code"), "transient": (a.get("item") or {}).get("transient"), "duration": (a.get("item") or {}).get("duration"),
                                           "has_audio": (a.get("item") or {}).get("has_audio"), "bytes": (a.get("item") or {}).get("bytes")} for a in b["items"]][:6]}
    return {"http": status, **{k: b.get(k) for k in ("status", "id", "code", "deleted") if k in b}}


def drain():
    while pending:
        t, method, path, resp = pending.pop(0)
        try:
            b = resp.json()
        except Exception:
            b = None
        ev.append({"t": t, "k": "api<", "m": method, "p": path, "ans": slim(method, path, resp.status, b)})


def labels(page):
    try:
        return [x.get_attribute("aria-label") or (x.locator("button").first.get_attribute("aria-label") if x.locator("button").count() else "") or "" for x in page.locator(".dock-strip [role=listitem]").all()]
    except Exception:
        return []


def api_get(page, path):
    """A read with the page's own session (the token never leaves the page)."""
    return page.evaluate("""async ([api, path]) => {
      const t = JSON.parse(localStorage.getItem('vmk_auth_tokens') || 'null'); if (!t) return {error: 'no session'};
      const sub = JSON.parse(atob(t.id_token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub;
      const r = await fetch(`${api}/users/${encodeURIComponent(sub)}/library${path}`, {headers: {Authorization: `Bearer ${t.id_token}`}});
      let b = {}; try { b = await r.json(); } catch (e) {}
      return {http: r.status, items: Array.isArray(b.items) ? b.items.map((i) => ({id: i.id, status: i.status, kind: i.kind, transient: i.transient ?? (i.item || {}).transient, duration: (i.item || {}).duration, has_audio: (i.item || {}).has_audio, bytes: (i.item || {}).bytes})) : null};
    }""", [API, path])


def attach(page, path):
    mark = len(ev)
    page.set_input_files("input[type=file][multiple]", [path])
    try:
        page.wait_for_selector("[data-testid=ai-consent-sheet]", timeout=2500)
        report["consent_sheet_shown"] = True
        page.locator("[data-testid=ai-consent-sheet] .aic-actions button").first.click()   # the AI data consent of the reviewer account (asked once, before the first video is added)
    except Exception:
        pass
    return mark


def wait_ready(page, mark, timeout_s, shot=None, stop_after_parts=None):
    """Follows one upload. Returns what was seen. `stop_after_parts`: return as soon as that many parts have arrived (for the reload test)."""
    seen, t_start, shot_done = [], time.time(), False
    while time.time() - t_start < timeout_s:
        drain()
        mine = ev[mark:]
        ls = " | ".join(labels(page))
        if ls and (not seen or seen[-1][1] != ls):
            seen.append((now(), ls))
        if shot and not shot_done and "uploading" in ls:
            try:
                page.locator(".dock").first.screenshot(path=shot); shot_done = True
            except Exception:
                pass
        parts_ok = [e for e in mine if e["k"] == "s3<" and e["status"] in (200, 204)]
        if stop_after_parts and len(parts_ok) >= stop_after_parts:
            return {"seen": seen, "events": mine, "state": "stopped"}
        ready = any(e["k"] == "api<" and e["m"] == "GET" and any(i.get("status") in ("ready", "duplicate") for i in (e["ans"].get("items") or [])) for e in mine) or \
            any(e["k"] == "api<" and e["m"] == "POST" and (e["ans"].get("status") == "ready" or any(i.get("status") == "duplicate" for i in (e["ans"].get("items") or []))) for e in mine)
        if ready and ls and not re.search(r"uploading|getting ready|waiting|did not upload", ls):
            return {"seen": seen, "events": mine, "state": "ready"}
        if "did not upload" in ls:
            return {"seen": seen, "events": mine, "state": "failed", "hint": page.locator("#create-hint").first.inner_text() if page.locator("#create-hint").count() else ""}
        page.wait_for_timeout(200)
    return {"seen": seen, "events": ev[mark:], "state": "timeout"}


def summarize(r, size):
    e = r["events"]
    slot = next((x for x in e if x["k"] == "api>" and x["m"] == "POST" and x["p"] == "/items"), None)
    slot_ans = next((x for x in e if x["k"] == "api<" and x["m"] == "POST" and x["p"] == "/items"), None)
    s3_out, s3_in, s3_x = [x for x in e if x["k"] == "s3>"], [x for x in e if x["k"] == "s3<"], [x for x in e if x["k"] == "s3x"]
    comp = next((x for x in e if x["k"] == "api>" and x["m"] == "POST" and re.match(r"^/items/[0-9a-f]+$", x["p"]) and not (x["body"] or {}).get("links")), None)
    comp_ans = next((x for x in e if x["k"] == "api<" and x["m"] == "POST" and re.match(r"^/items/[0-9a-f]+$", x["p"])), None)
    polls = [x for x in e if x["k"] == "api<" and x["m"] == "GET"]
    ready = next((x for x in polls if any(i.get("status") in ("ready", "duplicate") for i in (x["ans"].get("items") or []))), None)
    up_s = (s3_in[-1]["t"] - s3_out[0]["t"]) if s3_out and s3_in else None
    sent = size if not slot_ans or not (slot_ans["ans"]["items"][0].get("parts_done")) else None
    return {
        "state": r["state"], "slot_body": slot["body"] if slot else None, "slot_answer": slot_ans["ans"] if slot_ans else None,
        "s3_sent": [f"{x['m']}{' part ' + str(x['part']) if x['part'] else ''}" for x in s3_out], "s3_answers": [{k: x[k] for k in ("part", "status", "etag", "exposes_etag", "allow_origin")} for x in s3_in], "s3_failed": s3_x,
        "complete_body_parts": [p.get("n") for p in ((comp or {}).get("body") or {}).get("parts", [])] if comp else None, "complete_etags_sent": all(bool(p.get("etag")) for p in ((comp or {}).get("body") or {}).get("parts", [])) if comp else None,
        "complete_answer": comp_ans["ans"] if comp_ans else None, "poll_statuses": [i.get("status") for x in polls for i in (x["ans"].get("items") or [])], "ready_item": (ready["ans"]["items"][0] if ready else None),
        "upload_seconds": round(up_s, 1) if up_s else None, "upload_mbit_s": round(size * 8 / up_s / 1e6, 1) if up_s and sent else None,
        "complete_to_ready_s": round(ready["t"] - comp["t"], 1) if ready and comp else None, "attach_to_ready_s": round(ready["t"] - e[0]["t"], 1) if ready and e else None,
        "strip": [s for _, s in r["seen"]][-8:], **({"hint": r["hint"]} if r.get("hint") else {}),
    }


def remove_and_confirm(page, mid):
    mark = len(ev)
    page.click(".dock-count"); page.wait_for_selector(".agrid")
    page.click(".agrid-top .agrid-link"); page.click(".agrid-cell"); page.click(".agrid-remove")
    t = time.time(); deleted = None
    while time.time() - t < 15 and not deleted:
        drain()
        deleted = next((x for x in ev[mark:] if x["k"] == "api<" and x["p"] == "/items/delete"), None)
        page.wait_for_timeout(250)
    page.wait_for_timeout(1200)
    after = api_get(page, f"/items?ids={mid}")
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    page.wait_for_timeout(300)
    return {"delete_call": deleted["ans"] if deleted else None, "delete_body": next((x["body"] for x in ev[mark:] if x["k"] == "api>" and x["p"] == "/items/delete"), None), "read_after": after,
            "gone": bool(after.get("items")) and all(i.get("status") == "not_found" for i in after["items"])}


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    ctx = browser.new_context(viewport={"width": 1180, "height": 900}, locale="en-US")
    page = ctx.new_page()
    page.on("dialog", lambda d: d.accept())
    errors = []
    page.on("console", lambda m: errors.append(re.sub(r"\?[^\s'\"]+", "?<cut>", m.text)[:200]) if m.type == "error" and "auth" not in m.text.lower() else None)
    signed_in = False
    try:
        # ---- 1. sign in through the hosted page (nothing of it is logged or pictured)
        page.goto(f"{BASE}/new", wait_until="domcontentloaded")
        page.wait_for_url(re.compile(r"amazoncognito\.com|/signin"), timeout=40000)
        if "/signin" in page.url:
            page.click('button[data-provider="email"]')
            page.wait_for_url(re.compile(r"amazoncognito\.com"), timeout=40000)
        page.locator('input[name="username"]:visible').first.fill(EMAIL)
        page.locator('input[name="password"]:visible').first.fill(_PW)
        page.locator('input[name="signInSubmitButton"]:visible, button[type="submit"]:visible').first.click()
        page.wait_for_url(re.compile(r"^http://localhost:4321/(?!auth/callback)"), timeout=60000)
        if "/new" not in page.url:
            page.goto(f"{BASE}/new", wait_until="domcontentloaded")
        page.wait_for_selector("#create-text", timeout=60000)
        report["steps"]["1_sign_in"] = "pass"; signed_in = True
        page.on("request", on_request); page.on("response", on_response); page.on("requestfailed", on_failed)
        page.wait_for_timeout(2500)   # capabilities
        caps = page.evaluate("""async ([api]) => { const t = JSON.parse(localStorage.getItem('vmk_auth_tokens')); const sub = JSON.parse(atob(t.id_token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub;
          const r = await fetch(`${api}/users/${encodeURIComponent(sub)}/capabilities`, {headers: {Authorization: `Bearer ${t.id_token}`}}); const b = await r.json(); const v = b.video_upload || {};
          return {http: r.status, whole_file: v.whole_file, prepare_after_create: v.prepare_after_create, limits: v.whole_file_limits, available: v.available, ai_consent: b.ai_consent ? {required: b.ai_consent.required, consented: b.ai_consent.consented} : null}; }""", [API])
        report["capabilities"] = caps
        before = api_get(page, "/items?kind=video")
        report["library_videos_before"] = len(before.get("items") or [])

        # ---- 3a. the small video: one presigned POST
        m = attach(page, SMALL)
        r = wait_ready(page, m, 240, shot=f"{OUT}/live_small_uploading.png")
        s = summarize(r, os.path.getsize(SMALL)); report["small"] = s
        sid = (s.get("ready_item") or {}).get("id") or ((s.get("slot_answer") or {}).get("items") or [{}])[0].get("id")
        if r["state"] == "ready" and sid:
            page.locator(".dock").first.screenshot(path=f"{OUT}/live_small_ready.png")
            report["small"]["in_my_media_list"] = any(i.get("id") == sid for i in (api_get(page, "/items?kind=video").get("items") or []))
            report["small"]["removed"] = remove_and_confirm(page, sid)
        report["steps"]["3a_small_attach_ready_remove"] = "pass" if r["state"] == "ready" and report["small"].get("removed", {}).get("gone") else "fail"

        # ---- 3b. the big video: real multipart
        m = attach(page, BIG)
        r = wait_ready(page, m, 1500, shot=f"{OUT}/live_big_uploading.png")
        s = summarize(r, os.path.getsize(BIG)); report["big"] = s
        bid = (s.get("ready_item") or {}).get("id") or ((s.get("slot_answer") or {}).get("items") or [{}])[0].get("id")
        if r["state"] == "ready" and bid:
            report["big"]["removed"] = remove_and_confirm(page, bid)
        report["steps"]["3b_big_multipart_ready_remove"] = "pass" if r["state"] == "ready" and report["big"].get("removed", {}).get("gone") and (s.get("slot_answer") or {}).get("items", [{}])[0].get("type") == "multipart" else "fail"

        # ---- 3c. reload mid-upload, attach the same file again: it carries on from the parts that arrived
        m = attach(page, BIG)
        r1 = wait_ready(page, m, 900, stop_after_parts=1)
        arrived = sorted(e["part"] for e in r1["events"] if e["k"] == "s3<" and e["status"] == 200 and e["part"])
        first_slot = next((x["ans"] for x in r1["events"] if x["k"] == "api<" and x["m"] == "POST" and x["p"] == "/items"), None)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#create-text", timeout=60000)
        page.wait_for_timeout(2500)
        strip_after_reload = labels(page)
        m2 = attach(page, BIG)
        r2 = wait_ready(page, m2, 1500)
        s2 = summarize(r2, os.path.getsize(BIG))
        done = ((s2.get("slot_answer") or {}).get("items") or [{}])[0].get("parts_done") or []
        resent = sorted({int(x.split("part ")[1]) for x in s2["s3_sent"] if "part " in x})
        same_id = ((first_slot or {}).get("items") or [{}])[0].get("id") == ((s2.get("slot_answer") or {}).get("items") or [{}])[0].get("id")
        report["resume"] = {"first_slot": first_slot, "parts_arrived_before_reload": arrived, "strip_after_reload": strip_after_reload, "second": s2, "same_slot_id": same_id,
                            "parts_done_in_second_slot": done, "parts_sent_after_reload": resent, "skipped_what_arrived": bool(done) and not (set(done) & set(resent))}
        rid = (s2.get("ready_item") or {}).get("id") or ((s2.get("slot_answer") or {}).get("items") or [{}])[0].get("id")
        if r2["state"] == "ready" and rid:
            report["resume"]["removed"] = remove_and_confirm(page, rid)
        report["steps"]["3c_reload_resume_remove"] = "pass" if r2["state"] == "ready" and same_id and report["resume"]["skipped_what_arrived"] and report["resume"].get("removed", {}).get("gone") else "fail"
        report["library_videos_after"] = len(api_get(page, "/items?kind=video").get("items") or [])
    except Exception as e:
        report["error"] = type(e).__name__ + (": " + re.sub(r"\?[^\s'\"]+", "?<cut>", re.sub(r"\s+", " ", str(e)))[:240] if signed_in else " during sign-in (details withheld)")
        report["where"] = page.url.split("?")[0][:80]
        if not signed_in:
            report["steps"]["1_sign_in"] = "fail"
    report["page_errors"] = errors[:8]
    report["other_calls"] = {**other, "note": "the page asks the price (quote) by itself when attachments change: a read, nothing is charged; the script never taps Create"}
    browser.close()
print(json.dumps(report, indent=1))
