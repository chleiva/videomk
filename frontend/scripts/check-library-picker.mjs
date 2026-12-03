// R439: real-browser check of the "VideoMK library" picker on Create: the footer (count + Add) must be inside the viewport with no scrolling and still after scrolling the grid.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with 60 invented items (nothing leaves this machine, USD 0). System Chrome, no browser download.
//   usage: node scripts/check-library-picker.mjs   (env: BASE=http://localhost:4327  OUT=<dir for the screenshots>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* try the next place */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4327";
const OUT = process.env.OUT || "scratchpad/library_picker_fix";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const hue = (s) => { let h = 7; for (const c of String(s)) h = (h * 131 + c.charCodeAt(0) * 17) % 997; return (h * 37) % 360; };
const svg = (id) => { const h = hue(id); return `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="hsl(${h},55%,72%)"/><stop offset="1" stop-color="hsl(${(h + 40) % 360},45%,38%)"/></linearGradient></defs><rect width="240" height="240" fill="url(#g)"/><circle cx="${60 + (h % 120)}" cy="70" r="22" fill="hsla(0,0%,100%,.7)"/><path d="M0 190 L70 120 L120 170 L170 110 L240 200 L240 240 L0 240Z" fill="hsla(${h},30%,25%,.55)"/></svg>`; };
const LIB = Array.from({ length: 60 }, (_, i) => ({ id: "m" + i, kind: i % 8 === 7 ? "video" : "photo", taken: `2026-${String(12 - (i % 4)).padStart(2, "0")}-10T10:00:00`, added: "2026-12-01T10:00:00", w: 1920, h: 1080, bytes: 3e6, thumb_url: `https://t.example.test/m${i}.svg`, collections: [], duration: 6 + (i % 40), has_audio: true, original: true }));
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Spanish" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: false,
  looks: { look: { param: "look", default: "auto", enforced: true, options: [{ id: "auto", label: "Auto", note: "", available: true, allowed: true, requires_plan: null, with_photos: true, with_deck: true, min_seconds: 0, aspects: ["16:9", "9:16"], best_aspects: null, cast: false, extras: [], honours: null }] }, cast: null, looks_with_media: true },
  looks_with_media: true, quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" },
  video_upload: { enabled: true, available: true, paused: false, clips_per_day: 500, clips_left_today: 500, clips_per_video: 500, max_bytes: 225 * 1048576, used_seconds: 0, formats: ["video/mp4"], api_url: "https://vu.example.test/api" },
  first_video: { enabled: true, eligible: false, allowed_here: true, starters: [] },
  templates: { enabled: true, available: true, items: [
    { id: "talk", version: 1, order: 1, name: "Talking head on black", promise: "Your own recording, with subtitles and pictures.", gated: false, experimental: false, settings: { look: "real", aspect: "16:9", music: "soft", subtitles: "on" }, changeable: ["look", "aspect"],
      slots: [{ id: "v", kind: "video_own", required: true, label: "Your recording" }, { id: "p", kind: "photos_clips", required: false, label: "Pictures to show" }, { id: "t", kind: "text", required: false, label: "A few notes" }], scaffold: "Today I want to tell you about the three things I learned this year and why they matter to anyone starting out.", keywords: ["talk"], preview: { image: null, loop: null, placeholder: true } },
    { id: "photos", version: 1, order: 2, name: "Photo story", promise: "Your photos, told as a story.", gated: false, experimental: false, settings: { look: "real", aspect: "16:9" }, changeable: ["aspect"], slots: [{ id: "p", kind: "photos_clips", required: true, label: "Your photos" }], scaffold: "", keywords: [], preview: { image: null, loop: null, placeholder: true } },
  ] },
};

async function open(browser, { width, height, scheme = "light", locale = "en-US", picker = true }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 1, reducedMotion: "reduce" });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); } catch { /* none */ } }, [TOKENS]);
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    if (u.hostname === "t.example.test") return route.fulfill({ status: 200, contentType: "image/svg+xml", body: svg(u.pathname.split("/").pop().replace(".svg", "")) });
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b) => route.fulfill({ status: 200, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const p = u.pathname;
    if (p.endsWith("/capabilities")) return json(CAPS);
    if (p.endsWith("/wallet")) return json({ balance: 40, unlimited: false, buckets: [], next_daily_at: null, plans: { plan: { id: "pro", name: "Pro" }, free: false, can_upgrade: false } });
    if (p.endsWith("/library/items")) { const kind = u.searchParams.get("kind") || "all"; return json({ items: LIB.filter((i) => kind === "all" || i.kind === kind), counts: { photo: LIB.filter((i) => i.kind === "photo").length, video: LIB.filter((i) => i.kind === "video").length, all: LIB.length } }); }
    if (p.endsWith("/library/summary")) return json({ plan: "pro", limit_bytes: 1e11, used_bytes: 1e9, read_only: false, count: LIB.length, counts: { photo: 53, video: 7, all: 60 }, can_upgrade: false, videos: { enabled: true, paused: false } });
    if (/\/videos$/.test(p)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + "/new");
  await page.waitForSelector("textarea#create-text");
  await page.addStyleTag({ content: ".consent-note { display: none !important; }" });   // the first-visit consent toast sits over the composer; it is not what is tested
  await page.fill("textarea#create-text", "My holidays in Thailand 2024 with the family");   // 8+ characters: the "photos from your prompt" chip shows
  if (!picker) return { ctx, page, errors };
  await page.getByRole("button", { name: /Add photos, videos or a presentation|Agregar fotos, videos o una presentación/ }).click();
  await page.getByRole("menuitem", { name: /VideoMK library|Biblioteca de VideoMK/ }).click();
  await page.waitForSelector(".picker .mtile-btn");
  await page.waitForTimeout(400);
  return { ctx, page, errors };
}

const inView = (page, sel) => page.evaluate((s) => {
  const el = document.querySelector(s); if (!el) return { ok: false, why: "missing" };
  const r = el.getBoundingClientRect(), vv = window.visualViewport, h = vv ? vv.height : window.innerHeight, w = vv ? vv.width : window.innerWidth;
  return { ok: r.top >= -0.5 && r.left >= -0.5 && r.bottom <= h + 0.5 && r.right <= w + 0.5 && r.height > 0, top: Math.round(r.top), bottom: Math.round(r.bottom), vh: Math.round(h) };
}, sel);
const scrollGrid = (page) => page.evaluate(() => {
  const sc = [document.querySelector(".picker-body"), document.querySelector(".picker-scroll")].filter((e) => e && e.scrollHeight > e.clientHeight + 1).pop();
  if (sc) sc.scrollTop = sc.scrollHeight; return !!sc;
});
const lastTileClear = (page) => page.evaluate(() => {
  const tiles = [...document.querySelectorAll(".picker .mtile")], last = tiles[tiles.length - 1], foot = document.querySelector(".picker .dialog-actions");
  if (!last || !foot) return false;
  return last.getBoundingClientRect().bottom <= foot.getBoundingClientRect().top + 0.5;
});

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const SIZES = [["360x640", 360, 640], ["390x844", 390, 844], ["768x1024", 768, 1024], ["1440x900", 1440, 900]];
for (const [tag, width, height] of SIZES) {
  const { ctx, page, errors } = await open(browser, { width, height });
  try {
  const tiles = page.locator(".picker .mtile-btn");
  const empty = await inView(page, ".picker .dialog-actions .btn-primary");
  note(`${tag} Add inside the viewport, nothing scrolled`, empty.ok, JSON.stringify(empty));
  note(`${tag} Add disabled with nothing selected`, await page.locator(".picker .dialog-actions .btn-primary").isDisabled({ timeout: 3000 }));
  note(`${tag} header stays in view`, (await inView(page, ".sheet-head")).ok);
  await page.screenshot({ path: path.join(OUT, `picker_${tag}_empty.png`) });
  for (const i of [0, 1, 2]) await tiles.nth(i).click();
  await page.waitForTimeout(150);
  note(`${tag} live count says 3 selected`, /3 selected/.test(await page.locator(".picker-count").innerText({ timeout: 3000 })), await page.locator(".picker-count").innerText({ timeout: 3000 }));
  note(`${tag} Add enabled and reads "Add 3"`, !(await page.locator(".picker .dialog-actions .btn-primary").isDisabled({ timeout: 3000 })) && /Add 3/.test(await page.locator(".picker .dialog-actions .btn-primary").innerText({ timeout: 3000 })));
  const before = await inView(page, ".picker .dialog-actions .btn-primary");
  const scrolled = await scrollGrid(page);
  await page.waitForTimeout(150);
  const after = await inView(page, ".picker .dialog-actions .btn-primary");
  note(`${tag} Add inside the viewport after scrolling the grid (grid scrolled: ${scrolled})`, before.ok && after.ok && (await inView(page, ".sheet-head")).ok, JSON.stringify(after));
  note(`${tag} last grid row clear of the footer`, await lastTileClear(page));
  await page.screenshot({ path: path.join(OUT, `picker_${tag}_scrolled.png`) });
  note(`${tag} no page errors`, errors.length === 0, errors.join("|"));
  } catch (e) { note(`${tag} check crashed`, false, String(e).split("\n")[0].slice(0, 150)); }
  await ctx.close();
}

// the template detail sheet (Use this template is a primary action at the end of a long sheet: same question, is it in view?)
for (const [tag, width, height] of [["tpl_360x640", 360, 640], ["tpl_1440x900", 1440, 900]]) {
  const { ctx, page } = await open(browser, { width, height, picker: false });
  try {
    await page.getByRole("button", { name: /Start from a template/ }).click();
    await page.getByTestId("tpl-card-talk").click();
    await page.waitForSelector('[data-testid="tpl-use"]');
    await page.waitForTimeout(200);
    const a = await inView(page, '[data-testid="tpl-use"]');
    note(`${tag} "Use this template" inside the viewport, nothing scrolled`, a.ok, JSON.stringify(a));
    await page.screenshot({ path: path.join(OUT, `${tag}.png`) });
  } catch (e) { note(`${tag} check crashed`, false, String(e).split("\n")[0].slice(0, 150)); }
  await ctx.close();
}

// dark + Spanish, and the short windows: a 600 px wide landscape phone (600x360) and a phone with its keyboard up (search focused, 390x420 visible)
for (const [tag, o] of [["360x640_dark_es", { width: 360, height: 640, scheme: "dark", locale: "es-ES" }], ["600x360_landscape", { width: 600, height: 360 }], ["390x420_keyboard_search", { width: 390, height: 420 }]]) {
  const { ctx, page } = await open(browser, o);
  if (tag.includes("keyboard")) await page.locator('.picker input[type="search"]').focus();
  for (const i of [0, 1, 2]) await page.locator(".picker .mtile-btn").nth(i).click();
  const a = await inView(page, ".picker .dialog-actions .btn-primary"); await scrollGrid(page); await page.waitForTimeout(150); const z = await inView(page, ".picker .dialog-actions .btn-primary");
  note(`${tag} Add inside the viewport before and after scrolling`, a.ok && z.ok && (await inView(page, ".sheet-head")).ok, JSON.stringify(z));
  note(`${tag} last grid row clear of the footer`, await lastTileClear(page));
  if (tag.endsWith("es")) note(`${tag} Spanish count and Add`, /3 seleccionados/.test(await page.locator(".picker-count").innerText({ timeout: 3000 })) && /Agregar 3/.test(await page.locator(".picker .dialog-actions .btn-primary").innerText({ timeout: 3000 })), `${await page.locator(".picker-count").innerText({ timeout: 3000 })} / ${await page.locator(".picker .dialog-actions .btn-primary").innerText({ timeout: 3000 })}`);
  await page.screenshot({ path: path.join(OUT, `picker_${tag}.png`) });
  await ctx.close();
}
await browser.close();
const bad = results.filter((r) => !r.ok);
console.log(`${results.length - bad.length}/${results.length} checks passed`);
process.exit(bad.length ? 1 : 0);
