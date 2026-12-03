// R442: real-browser check of the Videos grid and the video page after the web build was pointed at another back end than the one the browser had signed in to.
//   mock mode (default, USD 0, nothing leaves this machine): every API call is answered in the browser with invented data.
//   real mode (TOKENS_FILE=<json of a QA TEST account's tokens, kept outside the repo>): reads that account's list and one video from the QA API (read only, no video is made), checks that the pictures load
//   and that the player gets a frame.
// The dev server (astro dev) is open on BASE and was started with PUBLIC_COGNITO_CLIENT_ID=CLIENT_ID. System Chrome, no browser download.
//   usage: node scripts/check-videos-grid-r442.mjs   (env: BASE=http://localhost:4442  CLIENT_ID=<web client id>  TOKENS_FILE=...  PLAYWRIGHT_DIR=...)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4442";
const CLIENT_ID = process.env.CLIENT_ID || "web-client-r442";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const idToken = (aud, n = 1) => `${b64({ alg: "none" })}.${b64({ sub: "user-1", aud, n })}.x`;
const tokens = (aud) => JSON.stringify({ access_token: "a", id_token: idToken(aud), refresh_token: "r", expires_at: Date.now() + 36e5 });
const svg = (c) => `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="${c}"/></svg>`;
const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };

const item = (id, o = {}) => ({ video_id: id, status: "COMPLETE", title: "Video " + id, duration_s: 42, created_at: new Date(Date.now() - 36e5).toISOString(), aspect: "16:9", ...o });
const browser = await chromium.launch({ executablePath: CHROME, headless: true });

async function open({ tok, cache, api, images }) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
  await ctx.addInitScript(([t, c]) => { try { if (t) localStorage.setItem("vmk_auth_tokens", t); if (c) sessionStorage.setItem("vmk_tasks", c); localStorage.setItem("vmk_locale", "en"); } catch { /* none */ } }, [tok, cache ? JSON.stringify(cache.map(({ video_id, ...r }) => ({ id: video_id, ...r, status: "complete" }))) : null]);   // the session copy of the list is the NORMALISED shape (id, status "complete")
  const seen = [];
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    if (u.hostname === "img.example.test") { const f = images?.[u.pathname]; return f === 404 || !f ? route.fulfill({ status: 404, body: "" }) : route.fulfill({ status: 200, contentType: "image/svg+xml", body: svg(f) }); }
    if (process.env.DEBUG) console.log(m, u.hostname, u.pathname);
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: CORS, body: "" });
    if (/amazoncognito\.com$/.test(u.hostname)) return api("token", route, u, m, seen);
    return api("api", route, u, m, seen);
  });
  const page = await ctx.newPage();
  const errors = []; page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  return { ctx, page, errors, seen };
}
const json = (route, body, status = 200) => route.fulfill({ status, contentType: "application/json", headers: CORS, body: JSON.stringify(body) });
const quiet = (route, u) => /capabilities|wallet|ai-consent/.test(u.pathname) ? json(route, {}) : null;

// 1) the session of ANOTHER sign-in (QA client) while this build talks to production: no request carries it, the cached cards are gone, the person is sent to sign in
{
  const cache = [item("a1"), item("a2", { aspect: "9:16" })];
  const { ctx, page, seen } = await open({ tok: tokens("some-other-client"), cache, api: (k, route, u, m, s) => { if (k === "api") s.push(m + " " + u.pathname + " auth=" + !!route.request().headers().authorization); return k === "api" ? (quiet(route, u) ?? json(route, { items: [] })) : json(route, {}, 400); } });
  await page.goto(BASE + "/generations").catch(() => {});
  await page.waitForURL((u) => !u.pathname.startsWith("/generations"), { timeout: 8000 }).catch(() => {});
  note("another sign-in's session: the person is sent to sign in", !new URL(page.url()).pathname.startsWith("/generations"), page.url().replace(/\?.*/, ""));
  note("another sign-in's session: no list request carried its token", !seen.some((x) => /\/videos/.test(x)), seen.join(" | "));   // (the session copy of the list is cleared by signOut: unit test authForeign)
  await ctx.close();
}

// 2) a 401 on the list (token refused although it looks valid): one refresh, one repeat, the grid is shown
{
  let lists = 0, refreshed = false;
  const { ctx, page } = await open({
    tok: tokens(CLIENT_ID), cache: [item("c1")], images: { "/c1.gif": "#335" },
    api: (k, route, u, m) => {
      if (k === "token") { refreshed = true; return json(route, { access_token: "a2", id_token: idToken(CLIENT_ID, 2), expires_in: 3600 }); }
      const q = quiet(route, u); if (q) return q;
      if (/\/videos$/.test(u.pathname)) { lists++; return route.request().headers().authorization?.includes(idToken(CLIENT_ID, 2)) ? json(route, { items: [item("c1", { preview_gif_url: "https://img.example.test/c1.gif" })] }) : json(route, { message: "Unauthorized" }, 401); }
      return json(route, {});
    },
  });
  await page.goto(BASE + "/generations");
  await page.waitForSelector(".thumb img", { timeout: 8000 }).catch(() => {});
  note("401 on the list: refreshed once and asked again", refreshed && lists === 2, `lists=${lists}`);
  note("401 on the list: the picture is on the card", await page.locator(".thumb img").count().then((n) => n === 1));
  await ctx.close();
}

// 3) pictures: the gif, then the list's fresh gif, then the cover; both gone = the gradient (never a broken image)
for (const [name, imgs, want] of [["gif ok", { "/g.gif": "#a33", "/c.jpg": "#3a3" }, "g.gif"], ["gif gone, cover ok", { "/c.jpg": "#3a3" }, "c.jpg"], ["both gone", {}, null]]) {
  const { ctx, page } = await open({
    tok: tokens(CLIENT_ID), images: imgs,
    api: (k, route, u) => quiet(route, u) ?? (/\/videos$/.test(u.pathname) ? json(route, { items: [item("p1", { preview_gif_url: "https://img.example.test/g.gif", cover_url: "https://img.example.test/c.jpg" })] }) : json(route, {})),
  });
  await page.goto(BASE + "/generations");
  await page.waitForSelector(".vtile", { timeout: 8000 });
  await page.waitForTimeout(700);
  const shown = await page.evaluate(() => { const i = document.querySelector(".thumb img"); return i ? { src: i.src, ok: i.complete && i.naturalWidth > 0 } : null; });
  note(`picture fallback (${name})`, want ? !!shown && shown.src.endsWith(want) && shown.ok : shown === null, JSON.stringify(shown));
  await ctx.close();
}

// 4) a 9:16 video that could not be loaded: the pane is tall and narrow, says so, and Try again asks the server again
{
  let asks = 0;
  const { ctx, page } = await open({
    tok: tokens(CLIENT_ID), cache: [item("v9", { aspect: "9:16" })],
    api: (k, route, u) => { const q = quiet(route, u); if (q) return q; if (/\/videos\/v9$/.test(u.pathname)) { asks++; return json(route, { message: "boom" }, 500); } return json(route, { items: [item("v9", { aspect: "9:16" })] }); },
  });
  await page.goto(BASE + "/watch?id=v9");
  await page.waitForSelector(".watch-state button", { timeout: 8000 });
  const box = await page.locator(".watch-state").boundingBox();
  note("9:16 error pane is tall and narrow (ratio 0.5625)", !!box && Math.abs(box.width / box.height - 0.5625) < 0.03 && box.height > box.width, JSON.stringify(box));
  await page.getByRole("button", { name: /Try again/ }).click();
  await page.waitForTimeout(600);
  note("Try again asks the server again", asks >= 2, `asks=${asks}`);
  await ctx.close();
}
{
  const { ctx, page } = await open({ tok: tokens(CLIENT_ID), api: (k, route, u) => quiet(route, u) ?? json(route, { message: "boom" }, 500) });
  await page.goto(BASE + "/watch?id=unknown");
  await page.waitForSelector(".watch-state button", { timeout: 8000 });
  const box = await page.locator(".watch-state").boundingBox();
  note("unknown shape keeps the 16:9 pane", !!box && Math.abs(box.width / box.height - 16 / 9) < 0.03, JSON.stringify(box));
  await ctx.close();
}

// 5) real mode: the QA test account's own list and one video, read only
if (process.env.TOKENS_FILE) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const tok = fs.readFileSync(process.env.TOKENS_FILE, "utf8");
  await ctx.addInitScript((t) => { try { localStorage.setItem("vmk_auth_tokens", t); localStorage.setItem("vmk_locale", "en"); } catch { /* none */ } }, tok);
  const page = await ctx.newPage(); const bad = [];
  page.on("response", (r) => { if (r.status() >= 400 && !/dev-toolbar/.test(r.url())) bad.push(r.status() + " " + new URL(r.url()).hostname); });
  await page.goto(BASE + "/generations");
  await page.waitForSelector(".vtile", { timeout: 15000 });
  await page.waitForTimeout(2500);
  const imgs = await page.evaluate(() => [...document.querySelectorAll(".thumb img")].map((i) => i.complete && i.naturalWidth > 0));
  note("real QA account: every card has its picture", imgs.length > 0 && imgs.every(Boolean), `${imgs.length} cards`);
  await page.locator(".vtile-link").first().click();
  await page.waitForSelector("video", { timeout: 15000 });
  await page.waitForFunction(() => { const v = document.querySelector("video"); return v && v.readyState >= 2 && v.videoWidth > 0; }, null, { timeout: 30000 }).catch(() => {});
  const vid = await page.evaluate(() => { const v = document.querySelector("video"); return { ready: v.readyState, w: v.videoWidth, h: v.videoHeight, err: v.error?.code ?? null }; });
  note("real QA account: the player gets a frame", vid.ready >= 2 && vid.w > 0 && !vid.err, JSON.stringify(vid));
  note("real QA account: no 4xx/5xx answers", bad.length === 0, bad.join(","));
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`${results.length - failed}/${results.length} passed`);
process.exit(failed ? 1 : 0);
