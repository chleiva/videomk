// Behaviour checks of raw videos in My media and in Create (R186) in a real browser against the MOCKED API: node check_raw_media.mjs   (the built app served on BASE; Chrome via playwright-core).
// Nothing here talks to AWS. Prints PASS/FAIL per check; exit code 1 on any FAIL.
import fs from "fs";
import path from "path";
import { BASE, IMG, chromium, mk, mp4s, setup, tokens } from "./media_videos_mock.mjs";
const browser = await chromium.launch({ channel: "chrome" });
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${extra ? " " + extra : ""}`); };
const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*", "access-control-expose-headers": "ETag" };
const mp4 = fs.readFileSync(path.join(IMG, "cartoon_6_wheat_field_tractor.mp4"));   // small (about 200 KB): 25 of them go through the file chooser
const files = (n, prefix = "clip") => Array.from({ length: n }, (_, i) => ({ name: `${prefix}${String(i).padStart(2, "0")}.mp4`, mimeType: "video/mp4", buffer: Buffer.concat([mp4, Buffer.from([i])]) }));

async function open(s = {}, o = {}) {
  const ctx = await browser.newContext({ viewport: { width: o.w ?? 1280, height: o.h ?? 900 }, colorScheme: "light", locale: "en-US" });
  await ctx.addInitScript(([t, hand]) => { localStorage.setItem("vmk_auth_tokens", JSON.stringify(t)); localStorage.setItem("vmk_media_privacy_seen", "1"); if (hand && !sessionStorage.getItem("seeded")) { sessionStorage.setItem("vmk_compose_library", JSON.stringify(hand)); sessionStorage.setItem("seeded", "1"); } }, [tokens, o.handoff ?? null]);
  const st = { ...s }; await setup(ctx, st);
  const m = st.state; Object.assign(m, { slotCalls: [], completes: [], posts: [], polls: [], prepares: [], generates: [], generateCalls: 0, rv: {}, ...s.init });
  // the raw API (registered after the shared mock: it wins; everything else falls through to it)
  await ctx.route(/media-bucket\.s3\.amazonaws\.com/, async (r) => {
    if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: CORS });
    const body = r.request().postData() || ""; const key = /raw\/(rv\d+)\//.exec(body)?.[1] ?? "";
    m.posts.push(key);
    if (key === s.failUploadOnce && !m.failedOnce) { m.failedOnce = true; return r.fulfill({ status: 500, headers: CORS, body: "x" }); }
    return r.fulfill({ status: 204, headers: CORS });
  });
  await ctx.route(/backend\.videomk\.com/, async (route) => {
    const req = route.request(), u = req.url(), meth = req.method();
    const json = (o, status = 200) => route.fulfill({ status, contentType: "application/json", headers: CORS, body: JSON.stringify(o) });
    if (meth === "OPTIONS") return route.fallback();
    if (meth === "POST" && /\/library\/items$/.test(u)) {
      const b = JSON.parse(req.postData() || "{}"); if (!Array.isArray(b.items)) return route.fallback();
      m.slotCalls.push(b.items);
      return json({ items: b.items.map((it, i) => {
        const n = m.slotCalls.flat().length - b.items.length + i;
        if (s.slotError && s.slotError[n]) return { index: i, status: "error", ...s.slotError[n] };
        return { index: i, status: "upload", id: `rv${n}`, expires_in: 7200, upload: { type: "post", url: "https://media-bucket.s3.amazonaws.com/", fields: { key: `raw/rv${n}/original.mp4` } } };
      }) });
    }
    const done = /\/library\/items\/(rv\d+)$/.exec(u);
    if (meth === "POST" && done) { m.completes.push(done[1]); m.rv[done[1]] = { at: 0 }; return json({ status: "processing", id: done[1] }, 202); }
    if (meth === "GET" && /\/library\/items\?/.test(u) && new URL(u).searchParams.get("ids")) {
      const ids = new URL(u).searchParams.get("ids").split(","); m.polls.push(ids);
      return json({ items: ids.map((id) => {
        const r = m.rv[id]; if (!r) return { id, status: "not_found" };
        r.at++;
        if (r.at < 3) return { id, status: "processing" };
        const item = { id, kind: "video", original: true, added: new Date().toISOString(), w: 1920, h: 1080, bytes: mp4.length, duration: 154, has_audio: true, sound: false, description: "", used_seconds: 5, thumb_url: `https://thumbs.test/${Number(id.slice(2)) % 20}.jpg`, collections: [] };
        if (!m.items.some((x) => x.id === id)) m.items.unshift({ ...item, taken: item.added });
        return { id, status: "ready", item };
      }) });
    }
    if (u.endsWith("/videos/generate")) { m.generateCalls++; const b = JSON.parse(req.postData() || "{}"); m.generates.push(b); if (s.firstGenerate409 && m.generateCalls === 1) return json({ code: "video_preparing", message: "Your video is still being prepared." }, 409); return json({ video_id: "new1" }, 202); }
    return route.fallback();
  });
  await ctx.route(/vid\.test/, async (route) => {
    const req = route.request(), u = req.url();
    if (req.method() === "POST" && /from-library$/.test(u)) { const b = JSON.parse(req.postData() || "{}"); m.prepares.push(b); return route.fulfill({ status: 202, contentType: "application/json", headers: CORS, body: JSON.stringify({ clip: { id: `lc${m.prepares.length}`, status: "analysing" } }) }); }
    if (req.method() === "GET" && /video-uploads\/lc\d+$/.test(u)) { m.cp = (m.cp ?? 0) + 1; const id = /(lc\d+)$/.exec(u)[1]; return route.fulfill({ status: 200, contentType: "application/json", headers: CORS, body: JSON.stringify({ clip: m.cp < 2 ? { id, status: "analysing" } : { id, status: "ready", ready: true, duration: 5, width: 1280, height: 720 } }) }); }
    return route.fallback();
  });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.log("PAGEERROR", e.message));
  await page.goto(BASE + (o.path || "/media/"), { waitUntil: "networkidle" });
  await page.waitForTimeout(700);
  return { ctx, page, m };
}
const pickVideos = async (page, list) => { await page.getByRole("button", { name: "Add", exact: true }).click(); await page.waitForTimeout(150); const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.getByRole("menuitem", { name: /Videos/ }).click()]); await chooser.setFiles(list); };

// 1. the owner's case: 25 videos at once, no question, one slot call, per-item failure and retry, everything else added
{
  const { ctx, page, m } = await open({ slotError: { 3: { code: "library_videos_full", message: "Your videos are full (10 videos). Pro holds more." }, 5: { code: "unsupported_type", message: "That file is not a video we can use." } }, failUploadOnce: "rv7" });
  await pickVideos(page, files(25));
  await page.waitForTimeout(300);
  check("no question: no dialog opens when videos are picked", (await page.getByRole("dialog").count()) === 0);
  check("a tile for each of the 25 files at once", (await page.locator(".mpend").count()) === 25);
  check("ONE call asks for the 25 slots", m.slotCalls.length === 1 && m.slotCalls[0].length === 25 && m.slotCalls[0].every((x) => x.size_bytes > 0 && x.content_type === "video/mp4" && /^[0-9a-f]{64}$/.test(x.sha256)));
  await page.waitForFunction(() => document.querySelectorAll(".mpend.is-uploading, .mpend.is-waiting, .mpend.is-processing, .mpend.is-saving").length === 0, null, { timeout: 30000 });
  await page.waitForTimeout(800);
  const bad = await page.locator(".mpend-bad-row").allInnerTexts();
  check("three files did not make it, each with its own line", bad.length === 3, JSON.stringify(bad));
  check("the full-library line is the server's sentence; the type line is the server's; the broken upload says what failed", bad.some((x) => /clip03\.mp4.*Your videos are full/.test(x)) && bad.some((x) => /clip05\.mp4.*not a video we can use/.test(x)) && bad.some((x) => /clip07\.mp4.*upload stopped/.test(x)));
  check("22 videos are in the library; one poll call asked for many at once", (await page.locator("[data-kind=video]").innerText()).includes("30") && m.polls.some((p) => p.length > 1) && m.polls.length < 22, `${await page.locator("[data-kind=video]").innerText()} polls=${m.polls.length}`);
  check("only the retryable one has Try again; Try all again is not offered for one", (await page.getByRole("button", { name: "Try again", exact: true }).count()) === 1);
  const slotsBefore = m.slotCalls.length;
  await page.locator(".mpend-bad-row").filter({ hasText: "clip07.mp4" }).getByRole("button", { name: "Try again" }).click();
  await page.waitForFunction(() => document.querySelectorAll(".mpend-bad-row").length === 2 && document.querySelectorAll(".mpend.is-uploading, .mpend.is-waiting, .mpend.is-processing, .mpend.is-saving").length === 0, null, { timeout: 20000 });
  check("Try again on the broken upload sends only that file's upload again (no new slot), then it settles", m.slotCalls.length === slotsBefore && m.posts.filter((k) => k === "rv7").length === 2 && m.completes.includes("rv7"));
  const line = (await page.locator(".mpend-line").innerText()).trim();
  check("when the retried file settled, the line said what was added", /1 video added/.test(line), JSON.stringify(line));
  await page.screenshot({ path: "/tmp/raw_media_25.png" });
  await ctx.close();
}
// 2. a video in the library plays; an original shows its length, "Has sound" and the 5-second note; a browser that cannot play shows the poster and a download
{
  const items = mk(6, 3).map((x, i) => (x.kind === "video" ? { ...x, original: true, duration: 154, has_audio: true, used_seconds: 5 } : x));
  const { ctx, page } = await open({ items });
  await page.locator("[data-kind=video]").click(); await page.waitForTimeout(500);
  await page.locator(".mtile-btn").first().click(); await page.waitForTimeout(900);
  const t = await page.locator(".vfacts").innerText();
  check("viewer facts: 2 min 34 s, Has sound", /2 min 34 s/.test(t) && /Has sound/.test(t), t.replace(/\n/g, " "));
  check("note: only 5 seconds are used", (await page.locator(".vused").count()) === 1);
  check("a player with controls, not muted, not looping, not started by itself", await page.locator("video.viewer-video").evaluate((v) => v.controls && !v.muted && !v.loop && !v.autoplay));
  check("a Download link is offered", (await page.getByRole("link", { name: "Download" }).count()) >= 1);
  await ctx.close();
  const b = await open({ items });
  await b.ctx.route(/media\.test\/v\//, (r) => r.fulfill({ status: 200, contentType: "video/mp4", headers: CORS, body: "not a video" }));
  await b.page.locator("[data-kind=video]").click(); await b.page.waitForTimeout(500);
  await b.page.locator(".mtile-btn").first().click(); await b.page.waitForTimeout(1500);
  check("a file the browser cannot play: the poster, one sentence and Download instead of a broken player", (await b.page.locator(".viewer-nopl").count()) === 1 && /can’t play this video/.test(await b.page.locator(".viewer-nopl").innerText()));
  await b.page.screenshot({ path: "/tmp/raw_media_cannot_play.png" });
  await b.ctx.close();
}
// 3. unlimited account: no clips left today never blocks adding to My media
{
  const { ctx, page } = await open({ caps: { video_upload: { enabled: true, available: true, paused: false, clips_per_day: 500, clips_left_today: 0, clips_per_video: 6, max_bytes: 157286400, used_seconds: 5, formats: ["video/mp4"], api_url: "https://vid.test/prod" } } });
  await page.getByRole("button", { name: "Add", exact: true }).click(); await page.waitForTimeout(150);
  const item = page.getByRole("menuitem", { name: /Videos/ });
  check("the Videos item is enabled and says nothing about tomorrow", (await item.isEnabled()) && !/tomorrow/i.test(await item.innerText()), await item.innerText());
  await ctx.close();
}
// 4. Create: a My media video asks which 5 seconds and the sound, prepares, and goes out as {id, start, sound}; a 409 prepares again and sends once more
{
  const hand = [{ id: "ph1", thumb_url: "https://thumbs.test/1.jpg", kind: "photo" }, { id: "rv1", thumb_url: "https://thumbs.test/2.jpg", kind: "video", duration: 154, hasAudio: true }];
  const { ctx, page, m } = await open({ firstGenerate409: true }, { path: "/new/", handoff: hand });
  await page.waitForTimeout(1200);
  const dlg = page.getByRole("dialog");
  check("the dialog asks which seconds (a range) and the sound question; No is chosen", (await dlg.count()) === 1 && (await dlg.locator("input[type=range]").count()) === 1 && (await dlg.locator("input[name=lib-sound]").nth(1).isChecked()));
  await dlg.locator("input[type=range]").focus(); for (let i = 0; i < 25; i++) await page.keyboard.press("ArrowRight");
  check("the range moves with the keyboard (1 s steps in a long video) and says its time", /0:25/.test(await dlg.locator(".lib-time").innerText()), await dlg.locator(".lib-time").innerText());
  await dlg.locator("input[name=lib-sound]").first().check();
  await page.screenshot({ path: "/tmp/raw_media_create_sheet.png" });
  await dlg.getByRole("button", { name: "Use these seconds" }).click();
  await page.waitForTimeout(300);
  check("prepare is asked with the video, the start and the sound", m.prepares.length === 1 && m.prepares[0].library_id === "rv1" && m.prepares[0].start === 25 && m.prepares[0].sound === true, JSON.stringify(m.prepares));
  check("the tile says Preparing, and Create waits", (await page.locator(".attach.is-lib-preparing").count()) === 1 || (await page.locator(".attach.is-lib-ready").count()) === 1);
  await page.waitForFunction(() => document.querySelectorAll(".attach.is-lib-ready").length === 1, null, { timeout: 15000 });
  check("ready: the tile shows the chosen span", /0:25–0:30/.test(await page.locator(".attach.is-libvideo .clip-chip").innerText()), await page.locator(".attach.is-libvideo .clip-chip").innerText());
  await page.locator("#create-text").fill("A day by the sea with my family and our dog");
  await page.getByRole("button", { name: /^Create/ }).first().click();
  await page.waitForFunction(() => true); await page.waitForTimeout(4500);
  const g = m.generates.at(-1) ?? {};
  check("generate carried library_media: the photo as an id, the video as {id, start, sound}", JSON.stringify(g.library_media) === JSON.stringify(["ph1", { id: "rv1", start: 25, sound: true }]), JSON.stringify(g.library_media));
  check("the 409 'preparing' made it prepare again and send the same request once more", m.generateCalls === 2 && m.prepares.length === 2, `generates=${m.generateCalls} prepares=${m.prepares.length}`);
  check("the check request counted the photo (media_count 1)", (m.briefs ?? []).at(-1)?.media_count === 1, JSON.stringify((m.briefs ?? []).map((b) => b.media_count)));
  await ctx.close();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
await browser.close();
process.exit(failed.length ? 1 : 0);
