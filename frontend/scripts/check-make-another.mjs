// docs/MAKE_ANOTHER.md (W2.3 + W3.2): real-browser check of "Make another" on the watch page and of Create filled in from a video. Phone 390 and desktop 1440, light and dark,
// English and Spanish. The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with the shapes the server code answers (backend/tests/test_video_reuse.py):
// nothing leaves this machine, no model, USD 0. System Chrome.
//   usage: node scripts/check-make-another.mjs   (env: BASE=http://localhost:4353  OUT=<dir>  MODE=after|before  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
// MODE=before runs only the watch-page screenshots (against a server of the code before this change).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4353";
const OUT = process.env.OUT || "scratchpad/make-another";
const MODE = process.env.MODE || "after";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const P = (id, label, aspect, minutes, max) => ({ id, label, aspect, resolution: "1080p", recommended_minutes: minutes, max_minutes: max, supports_4k: false, note_4k: null });
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }, { id: "1:1", label: "Square", ready: true }, { id: "4:5", label: "Portrait", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16", "1:1", "4:5"] }],
  platforms: [P("youtube", "YouTube", "16:9", 3, null), P("tiktok", "TikTok", "9:16", 0.5, 30), P("other", "Just a video", "16:9", 3, null)],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }, { id: "fr", label: "Français" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: true,
  quote: true, pricing: { model: "v1", credit_scale: 10, quote_required: false, quote_path: "videos/quote" }, prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WALLET = (balance) => ({ balance, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false });
const LANGS = [["es", "Español"], ["fr", "Français"], ["de", "Deutsch"], ["it", "Italiano"], ["pt", "Português (Brasil)"], ["nl", "Nederlands"], ["pl", "Polski"], ["fi", "Suomi"]];
const OFFER = (balance) => ({ reuse: { video_id: "v1", seconds: 46, resolution: "1080p",
  shape: { available: true, credits: 4, from: "16:9", options: [{ id: "9:16", label: "Vertical" }, { id: "1:1", label: "Square" }, { id: "4:5", label: "Portrait" }], minutes: 1 },
  language: { available: true, credits: 8, from: "en", options: LANGS.map(([id, label]) => ({ id, label })), minutes: 1 }, balance, unlimited: false } });
const VIDEO = (loc) => ({ url: `${BASE}/samples/forest.mp4`, title: loc === "es" ? "Apolo 11 en un minuto" : "Apollo 11 in one minute", description: "", status: "COMPLETE",
  prompt: loc === "es" ? "La misión Apolo 11 en un minuto, con fotos reales y sin música" : "The Apollo 11 mission in one minute, real photos, no music",
  delivery: [{ field: "music", status: "applied", source: "words", asked: "no music", title: loc === "es" ? "Sin música" : "No music", line: loc === "es" ? "Música: ninguna." : "Music: none." }], delivery_state: "as_asked" });
const DRAFT = (loc) => ({ video_id: "v1", status: "COMPLETE", prompt: VIDEO(loc).prompt, options: { target_minutes: 1, aspect: "16:9", platform: "other", language: "en", captions: true, music: "off", look: "real" },
  library_items: [{ id: "a".repeat(16), kind: "photo", thumb_url: `${BASE}/samples/forest.webp` }], library_picks: {}, clips: [], phone_photos: 1, gone: 0, total: 2, complete: false });

async function open(browser, { width, height, scheme = "light", locale = "en-US", where = "watch", offer = "both", balance = 120 }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: width < 700 ? 2 : 1, hasTouch: width < 700 });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); localStorage.setItem("vmk_v2_coach", "1"); } catch { /* none */ } }, [TOKENS]);
  const bodies = [];
  const loc = locale.startsWith("es") ? "es" : "en";
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b, status = 200) => route.fulfill({ status, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const q = u.pathname;
    let body = null;
    try { body = JSON.parse(route.request().postData() || "null"); } catch { /* not json */ }
    if (body) bodies.push({ path: q, body });
    const CONSENT = { version: 1, consented: true, consent: { at: "2026-12-01T10:00:00Z" }, providers: [] };
    if (q.endsWith("/ai-consent")) return json(CONSENT);
    if (q.endsWith("/videos/generate")) return json(body?.reuse ? { video_id: "v-new", credits: 4, message: "workflow started" } : { video_id: "v-new", status: "STARTED_PROCESSING" }, 202);
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, plan: WALLET(balance).plan, free: WALLET(balance).free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET(balance));
    if (q.endsWith("/videos/quote")) {
      if (body?.reuse_of) {
        if (offer === "off") return json({ reuse: null, reason: "off" });
        const o = OFFER(balance);
        if (offer === "shape") o.reuse.language = { available: false, reason: "own_script" };
        return json(o);
      }
      return json({ credits: 10, balance, enough: true, minutes: 1, lines: [], credits_lines: [], price_token: "q", price_token_expires_at: "2099-01-01T00:00:00Z" });
    }
    if (q.endsWith("/videos/brief")) return json({ status: "ok", brief: {}, credits: { credits: 10, base_credits: 10, balance, enough: true, unlimited: false, price_token: "t", price_token_expires_at: "2099-01-01T00:00:00Z", lines: [], minutes: 1 } });
    if (/\/videos\/v1\/draft$/.test(q)) return json(DRAFT(loc));
    if (/\/videos\/v1$/.test(q)) return json(VIDEO(loc));
    if (/\/videos\/v-new$/.test(q)) return json({ status: "PLOT_CREATION", making: { phase: "planning" } }, 409);
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + (where === "watch" ? "/watch?id=v1" : "/new?from=v1&aspect=9%3A16&minutes=0.5"));
  await page.addStyleTag({ content: ".consent-note, astro-dev-toolbar { display: none !important; }" });
  if (where === "watch") { await page.waitForSelector(".watch-title"); await page.waitForSelector("video", { timeout: 8000 }).catch(() => {}); }
  else { await page.waitForSelector("#create-text"); await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {}); }
  await page.waitForTimeout(700);
  return { ctx, page, errors, bodies, loc };
}

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${ok ? "" : extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const smallTargets = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].map((el) => { const r = el.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5 ? `${String(el.className).slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}` : null; }).filter(Boolean), sel);
const smallText = (page, sel) => page.evaluate((s) => {
  const bad = [];
  for (const root of document.querySelectorAll(s)) {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) { if (!n.textContent.trim()) continue; const el = n.parentElement, cs = getComputedStyle(el); if (!el.getClientRects().length || el.classList.contains("sr-only-vmk")) continue; if (parseFloat(cs.fontSize) < 13.99) bad.push(`${el.tagName}.${el.className} ${cs.fontSize}`); }
  }
  return bad;
}, sel);
const lowContrast = (page, sel) => page.evaluate((s) => {
  const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const cv = document.createElement("canvas"); cv.width = cv.height = 1; const cx = cv.getContext("2d", { willReadFrequently: true });
  const rgba = (str) => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = "#000"; cx.fillStyle = str; cx.fillRect(0, 0, 1, 1); const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const bgOf = (el) => { let base = [255, 255, 255]; const chain = []; for (let e = el; e; e = e.parentElement) chain.unshift(e); for (const e of chain) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3] > 0) base = [0, 1, 2].map((i) => c[i] * c[3] + base[i] * (1 - c[3])); } return base; };
  const bad = [];
  for (const root of document.querySelectorAll(s)) {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!n.textContent.trim()) continue;
      const el = n.parentElement; if (!el.getClientRects().length || el.classList.contains("sr-only-vmk") || el.closest(".btn-primary")) continue;   // the filled button is a gradient (background-image): measured by its own design tokens, not here
      const fg = rgba(getComputedStyle(el).color), bg = bgOf(el); const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) bad.push(`${String(el.className || el.tagName).slice(0, 30)} ${ratio.toFixed(2)}`);
    }
  }
  return bad;
}, sel);

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
const toSide = (page, width) => (width < 700 ? page.evaluate(() => document.querySelector(".watch-side .eyebrow:last-of-type, [data-testid=make-another]")?.scrollIntoView({ block: "center" })) : Promise.resolve());

for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    for (const locale of ["en-US", "es-ES"]) {
      const loc = locale.slice(0, 2), tag = `${size}_${scheme}_${loc}`;
      const shot = async (page, name) => { await page.waitForTimeout(450); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.jpg`), type: "jpeg", quality: 80 }); };
      if (MODE === "before") {
        const { ctx, page } = await open(browser, { width, height, scheme, locale });
        await toSide(page, width); await shot(page, "before_watch"); await ctx.close();
        continue;
      }
      // ---- the watch page, the reuse offered
      {
        const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale });
        try {
          await page.waitForSelector("[data-testid=reuse-lines] li", { timeout: 6000 });
          const lines = (await page.locator("[data-testid=reuse-lines] li").allInnerTexts()).map((x) => x.replace(/\u00a0/g, " "));
          const want = loc === "es" ? ["Short: mismas imágenes y guion · 4 créditos", "Español: mismas imágenes, nueva voz · 8 créditos"] : ["Short: same pictures and script · 4 credits", "Spanish: same pictures, new voice · 8 credits"];
          note(`${tag} watch: one quiet line per offer, the server's credits`, JSON.stringify(lines) === JSON.stringify(want), JSON.stringify(lines));
          note(`${tag} watch: the three chips keep their place and order`, (await page.locator("[data-testid=make-another] .chip").count()) === 3 && (await page.locator("[data-testid=make-another] .chip").nth(2).getAttribute("href")) === "/new?from=v1");
          note(`${tag} watch: asked once, with the video id`, bodies.filter((b) => b.body.reuse_of === "v1").length === 1);
          note(`${tag} watch: no sideways scroll`, await noOverflow(page));
          const st = await smallText(page, "[data-testid=reuse-lines]"); note(`${tag} watch: no text under 14 px`, st.length === 0, st.join("|"));
          const lc = await lowContrast(page, "[data-testid=reuse-lines], [data-testid=make-another]"); note(`${tag} watch: text 4.5:1`, lc.length === 0, lc.join("|"));
          const tg = await smallTargets(page, "[data-testid=make-another] .chip"); note(`${tag} watch: chips are 44 pt targets`, tg.length === 0, tg.join("|"));
          await toSide(page, width); await shot(page, "after_watch");
          // the shape sheet
          await page.click("[data-testid=another-shape]");
          await page.waitForSelector("[data-testid=reuse-sheet] [data-testid=credit-confirm]");
          const title = await page.locator("[data-testid=reuse-sheet] .cc-title").innerText();
          note(`${tag} shape sheet: the credit card says ${loc === "es" ? "4 créditos" : "4 credits"}`, /4/.test(title), title);
          note(`${tag} shape sheet: 9:16 is preselected among the three shapes`, (await page.locator("[data-testid=reuse-sheet] [role=radio][aria-checked=true]").getAttribute("data-id")) === "9:16" && (await page.locator("[data-testid=reuse-sheet] [role=radio]").count()) === 3);
          await page.locator("[data-testid=reuse-sheet] [role=radio][data-id='1:1']").click();
          note(`${tag} shape sheet: choosing pauses the countdown (focus in the card)`, (await page.getAttribute("[data-testid=reuse-sheet] [data-testid=credit-confirm]", "data-phase")) === "paused");
          const tg2 = await smallTargets(page, "[data-testid=reuse-sheet] [role=radio], .reuse-alt"); note(`${tag} shape sheet: 44 pt targets`, tg2.length === 0, tg2.join("|"));
          const lc2 = await lowContrast(page, "[data-testid=reuse-sheet]"); note(`${tag} shape sheet: text 4.5:1`, lc2.length === 0, lc2.join("|"));
          await page.evaluate(() => document.activeElement?.blur());
          await shot(page, "after_sheet_shape");
          await page.click("[data-testid=reuse-sheet] .cc-actions .btn-primary");   // Start now
          await page.waitForURL(/\/watch\?id=v-new/, { timeout: 8000 });
          const g = bodies.find((b) => b.path.endsWith("/videos/generate"));
          note(`${tag} shape sheet: Start now sends the reuse (1:1, the 4 credits shown) and opens the new video`, !!g && g.body.reuse?.kind === "shape" && g.body.reuse.aspect === "1:1" && g.body.credits === 4 && /^[0-9a-f-]{8,}/.test(g.body.client_request_id || ""), JSON.stringify(g?.body));
          note(`${tag} watch: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} watch crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- the language sheet (more languages), and Cancel
      {
        const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale });
        try {
          await page.waitForSelector("[data-testid=reuse-lines] li", { timeout: 6000 });
          await page.click("[data-testid=another-language]");
          await page.waitForSelector("[data-testid=reuse-sheet][data-kind=language] [data-testid=credit-confirm]");
          note(`${tag} language sheet: Spanish preselected, 4 languages shown, the rest behind one button`, (await page.locator("[data-testid=reuse-sheet] [role=radio][aria-checked=true]").getAttribute("data-id")) === "es" && (await page.locator("[data-testid=reuse-sheet] [role=radio]").count()) === 4 && (await page.locator(".reuse-more").count()) === 1);
          await page.click(".reuse-more");
          note(`${tag} language sheet: all eight languages after More`, (await page.locator("[data-testid=reuse-sheet] [role=radio]").count()) === 8);
          await page.evaluate(() => document.activeElement?.blur());
          await page.mouse.move(2, 2);   // the pointer left over the "More" button hovered the language that took its place ("Finnish" looked dimmed in round 4's screenshot)
          note(`${tag} language sheet: every language chip looks the same (none greyed)`, (await page.locator("[data-testid=reuse-sheet] [role=radio][aria-checked=false]").evaluateAll((els) => new Set(els.map((e) => getComputedStyle(e).backgroundColor + "|" + getComputedStyle(e).opacity)).size)) === 1);
          await shot(page, "after_sheet_language");
          await page.click("[data-testid=reuse-sheet] .cc-actions .cc-cancel");
          await page.waitForTimeout(300);
          note(`${tag} language sheet: Cancel closes it and starts nothing`, (await page.locator("[data-testid=reuse-sheet]").count()) === 0 && !bodies.some((b) => b.path.endsWith("/videos/generate")));
          note(`${tag} language: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} language crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- Create filled in from the video (the shortcut)
      {
        const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, where: "new" });
        try {
          await page.waitForFunction(() => (document.querySelector("#create-text")?.value || "").length > 10, null, { timeout: 6000 });
          const text = await page.inputValue("#create-text");
          note(`${tag} create from video: the words of the video are in the box`, text.startsWith(loc === "es" ? "La misión Apolo 11" : "The Apollo 11 mission"), text);
          const hint = await page.locator("#create-hint").innerText().catch(() => "");
          note(`${tag} create from video: one calm line says it was filled in and that one item is no longer here`, /Apollo|video/i.test(hint) && /1|Una|One/.test(hint), hint);
          note(`${tag} create from video: no sideways scroll`, await noOverflow(page));
          await shot(page, "after_create_from_video");
          note(`${tag} create: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} create crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
    }
  }
}

if (MODE !== "before") {
  // ---- once: the knob off (an older server): the chips are the shortcut and nothing more is said; not enough credits; a shape-only offer
  {
    const { ctx, page, errors } = await open(browser, { width: 390, height: 844, offer: "off" });
    await page.waitForTimeout(800);
    note("knob off: no lines, the chips open Create filled in", (await page.locator("[data-testid=reuse-lines]").count()) === 0 && (await page.locator("[data-testid=another-shape]").getAttribute("href")) === "/new?from=v1&aspect=9%3A16&minutes=0.5" && errors.length === 0);
    await toSide(page, 390); await page.screenshot({ path: path.join(OUT, "after_watch_knob_off_390x844_light_en.jpg"), type: "jpeg", quality: 80 });
    await ctx.close();
  }
  {
    const { ctx, page, errors } = await open(browser, { width: 390, height: 844, balance: 2 });
    await page.waitForSelector("[data-testid=reuse-lines] li", { timeout: 6000 });
    await page.click("[data-testid=another-language]");
    await page.waitForSelector("[data-testid=credit-short]");
    note("not enough credits: the short card, Get credits, nothing starts", (await page.locator("[data-testid=credit-short] a[href='/wallet']").count()) === 1 && errors.length === 0);
    await page.waitForTimeout(700);
    await page.screenshot({ path: path.join(OUT, "after_sheet_short_390x844_light_en.jpg"), type: "jpeg", quality: 80 });
    await ctx.close();
  }
  {
    const { ctx, page } = await open(browser, { width: 390, height: 844, offer: "shape", scheme: "dark", locale: "es-ES" });
    await page.waitForSelector("[data-testid=reuse-lines] li", { timeout: 6000 });
    note("a shape-only offer: one line, the language chip opens Create", (await page.locator("[data-testid=reuse-lines] li").count()) === 1 && (await page.locator("[data-testid=another-language]").getAttribute("href")) === "/new?from=v1&language=en");
    await ctx.close();
  }
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
