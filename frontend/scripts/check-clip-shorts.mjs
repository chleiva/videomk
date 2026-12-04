// docs/CLIP_SHORTS.md (W3.3): real-browser check of "Make shorts" on the watch page of a recording-led video. Phone 390 and desktop 1440, light and dark, English and Spanish.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with the shapes the server code answers (backend/tests/test_clip_shorts.py): nothing leaves
// this machine, no model, USD 0. System Chrome.
//   usage: node scripts/check-clip-shorts.mjs   (env: BASE=http://localhost:4361  OUT=<dir>  MODE=after|before  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
// MODE=before: the watch page as it is today (the knob off answers `shorts: null`: exactly the page before this change).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4361";
const OUT = process.env.OUT || "scratchpad/clip-shorts";
const MODE = process.env.MODE || "after";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const CAPS = { aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [], languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3] }, max_photos: 500, plan_max_photos: 500, intake: true,
  quote: true, pricing: { model: "v1", credit_scale: 10, quote_required: false, quote_path: "videos/quote" }, prompt_max_chars: 10000, paste_to_file_chars: 5000 };
const WALLET = (balance) => ({ balance, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false });
// The moments as the server answers them (the recorded Sonnet answer on the 10-minute interview fixture; preview times moved inside the 28 s sample clip the page plays)
const CLIPS = {
  en: [["Humans or robots for space exploration?", "Clear debate with a concrete statistic and a complete conclusion: use both.", 78, 523.5, 572.93, 4.0],
       ["Can we grow all our own food in space?", "Answers a curious question with vivid detail and a funny closing joke about calories.", 72, 215.07, 262.8, 9.0],
       ["Growing human organs and 3D printing meat in space", "Surprising facts about organs grown in microgravity and printed meat.", 80, 299.13, 358.93, 14.0],
       ["How astronauts trade food on the space station", "Relatable story about food swaps between countries and why variety beats boredom.", 65, 85.87, 140.53, 19.0],
       ["How soon could we live on Mars?", "Direct answer with timelines and a clear opinion on resupply versus terraforming.", 60, 403.33, 460.5, 24.0]],
  es: [["¿Humanos o robots para explorar el espacio?", "Un debate claro con un dato concreto y una conclusión completa: usar los dos.", 78, 523.5, 572.93, 4.0],
       ["¿Podemos cultivar toda nuestra comida en el espacio?", "Responde una pregunta curiosa con detalles vivos y un chiste final sobre las calorías.", 72, 215.07, 262.8, 9.0],
       ["Órganos humanos y carne impresa en 3D en el espacio", "Datos sorprendentes sobre órganos que crecen en microgravedad y carne impresa.", 80, 299.13, 358.93, 14.0],
       ["Cómo intercambian comida los astronautas en la estación", "Una historia cercana sobre comida entre países y por qué la variedad gana al aburrimiento.", 65, 85.87, 140.53, 19.0],
       ["¿Cuándo podremos vivir en Marte?", "Una respuesta directa con plazos y una opinión clara sobre reabastecer o terraformar.", 60, 403.33, 460.5, 24.0]],
};
const OFFER = (loc, balance) => ({ shorts: { video_id: "v1", status: "ready", select_credits: 2, balance, unlimited: false, captions: true, how: "model", language: "en",
  clips: CLIPS[loc].map(([title, why, hook, a, b, pt], i) => ({ id: `c${i + 1}`, start_s: a, end_s: b, seconds: Math.round((b - a) * 100) / 100, title, why, hook, source: "model", credits: 3, preview_t: pt })) } });
const VIDEO = (loc) => ({ url: `${BASE}/samples/forest.mp4`, title: loc === "es" ? "Entrevista: comer en el espacio" : "Interview: eating in space", description: "", status: "COMPLETE", aspect: "16:9",
  prompt: loc === "es" ? "Mi entrevista entera, con subtítulos" : "Keep my whole interview, add subtitles", delivery_state: "as_asked", delivery: [] });

async function open(browser, { width, height, scheme = "light", locale = "en-US", shorts = "ready", balance = 120, delay = 0 }) {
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
    if (q.endsWith("/videos/generate")) return json(body?.shorts ? { message: "workflow started", videos: body.shorts.clips.map((c, i) => ({ video_id: `s${i}`, clip: c })), credits: 8 } : { video_id: "v-new" }, 202);
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, plan: WALLET(balance).plan, free: WALLET(balance).free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET(balance));
    if (q.endsWith("/videos/quote")) {
      if (body?.reuse_of) return json({ reuse: null, reason: "recording" });   // a recording-led video is never reused (W3.2): the chips stay the shortcut
      if (body?.shorts_of) {
        if (shorts === "off") return json({ shorts: null, reason: "off" });
        if (body.peek) return json({ shorts: { video_id: "v1", status: "available" } });
        if (delay) await new Promise((r) => setTimeout(r, delay));
        if (shorts === "none") return json({ shorts: { video_id: "v1", status: "none", reason: "not_found", clips: [], select_credits: 0, balance, unlimited: false, captions: true } });
        if (shorts === "error") return json({ message: "Service Unavailable" }, 503);
        return json(OFFER(loc, balance));
      }
      return json({ credits: 10, balance, enough: true, minutes: 1, lines: [], credits_lines: [], price_token: "q", price_token_expires_at: "2099-01-01T00:00:00Z" });
    }
    if (/\/videos\/v1$/.test(q)) return json(VIDEO(loc));
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + "/watch?id=v1");
  await page.addStyleTag({ content: ".consent-note, astro-dev-toolbar { display: none !important; }" });
  await page.waitForSelector(".watch-title");
  await page.waitForSelector("video", { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(700);
  return { ctx, page, errors, bodies, loc };
}

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${ok ? "" : extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const smallTargets = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].map((el) => { const r = el.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5 ? `${String(el.className).slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}` : null; }).filter(Boolean), sel);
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
      const el = n.parentElement; if (!el.getClientRects().length || el.classList.contains("sr-only-vmk") || el.closest(".btn-primary") || el.closest(".shorts-thumb")) continue;   // the filled button: its own tokens; the length badge sits on the picture with its own dark plate
      const fg = rgba(getComputedStyle(el).color), bg = bgOf(el); const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) bad.push(`${String(el.className || el.tagName).slice(0, 30)} ${ratio.toFixed(2)}`);
    }
  }
  return bad;
}, sel);

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
const toSide = (page, width) => (width < 700 ? page.evaluate(() => document.querySelector("[data-testid=make-another]")?.scrollIntoView({ block: "center" })) : Promise.resolve());
const seek = (page) => page.evaluate(() => Promise.all([...document.querySelectorAll(".shorts-thumb video")].map((v) => new Promise((r) => { if (v.readyState >= 2) return r(); v.addEventListener("loadeddata", r, { once: true }); setTimeout(r, 3000); }))));

for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    for (const locale of ["en-US", "es-ES"]) {
      const loc = locale.slice(0, 2), tag = `${size}_${scheme}_${loc}`;
      const shot = async (page, name) => { await page.waitForTimeout(450); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.jpg`), type: "jpeg", quality: 80 }); };
      if (MODE === "before") {
        const { ctx, page } = await open(browser, { width, height, scheme, locale, shorts: "off" });
        await toSide(page, width); await shot(page, "before_watch"); await ctx.close();
        continue;
      }
      const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale, delay: 900 });
      try {
        await page.waitForSelector("[data-testid=make-shorts]", { timeout: 6000 });
        const chips = await page.locator("[data-testid=make-another] .chip").allInnerTexts();
        note(`${tag} watch: Make shorts takes the place of "Make it a Short" (its re-planned twin), the two others keep their order`, chips.length === 3 && chips[0] === (loc === "es" ? "Hacer shorts" : "Make shorts") && (await page.locator("[data-testid=another-shape]").count()) === 0 && (await page.locator("[data-testid=make-another] .chip").nth(2).getAttribute("href")) === "/new?from=v1", JSON.stringify(chips));
        note(`${tag} watch: asked with peek only (no model call before a tap)`, bodies.filter((b) => b.body.shorts_of === "v1").length === 1 && bodies.find((b) => b.body.shorts_of)?.body.peek === true);
        note(`${tag} watch: no sideways scroll`, await noOverflow(page));
        const tg = await smallTargets(page, "[data-testid=make-another] .chip"); note(`${tag} watch: chips are 44 pt targets`, tg.length === 0, tg.join("|"));
        await toSide(page, width); await shot(page, "after_watch");
        await page.click("[data-testid=make-shorts]");
        await page.waitForSelector("[data-testid=shorts-finding]");
        await shot(page, "after_sheet_finding");
        await page.waitForSelector("[data-testid=shorts-list]", { timeout: 8000 });
        await seek(page);
        note(`${tag} sheet: five moments, the two strongest ticked`, (await page.locator(".shorts-clip").count()) === 5 && (await page.locator(".shorts-clip.is-on").count()) === 2);
        const make = await page.locator("[data-testid=shorts-make]").innerText();
        note(`${tag} sheet: the button says 2 shorts and 8 credits (3 + 3 + 2 once)`, /2/.test(make) && /8/.test(make), make);
        const tg2 = await smallTargets(page, ".shorts-clip, .shorts-toggle .switch, [data-testid=shorts-make]");
        note(`${tag} sheet: 44 pt targets`, tg2.filter((x) => !x.startsWith("switch")).length === 0, tg2.join("|"));
        const lc = await lowContrast(page, "[data-testid=shorts-sheet]"); note(`${tag} sheet: text 4.5:1`, lc.length === 0, lc.join("|"));
        note(`${tag} sheet: no sideways scroll`, await noOverflow(page));
        await page.evaluate(() => document.activeElement?.blur());
        await shot(page, "after_sheet_pick");
        await page.locator(".shorts-clip[data-id=c3]").click();
        const make3 = await page.locator("[data-testid=shorts-make]").innerText();
        note(`${tag} sheet: ticking a third adds its 3 credits`, /3/.test(make3) && /11/.test(make3), make3);
        await page.locator(".shorts-clip[data-id=c3]").click();
        await page.click("[data-testid=shorts-make]");
        await page.waitForSelector("[data-testid=shorts-sheet] [data-testid=credit-confirm]");
        const cc = await page.locator("[data-testid=shorts-sheet] .cc-title").innerText();
        note(`${tag} confirm: the credit card says ${loc === "es" ? "Tus shorts usarán 8 créditos" : "Your shorts will use 8 credits"}`, cc.includes(loc === "es" ? "Tus shorts usarán 8 créditos" : "Your shorts will use 8 credits"), cc);
        await page.click("[data-testid=shorts-sheet] .cc-pause");
        await shot(page, "after_sheet_confirm");
        await page.click("[data-testid=shorts-sheet] .cc-actions .btn-primary");   // Start now
        await page.waitForSelector("[data-testid=shorts-started]", { timeout: 8000 });
        const g = bodies.find((b) => b.path.endsWith("/videos/generate"));
        note(`${tag} start: sends the two ticked clips in the server's order, captions on, no title card, the 8 credits shown`,
          !!g && JSON.stringify(g.body.shorts) === JSON.stringify({ from: "v1", clips: ["c1", "c2"], captions: true, title_card: false }) && g.body.credits === 8 && /^[0-9a-f-]{8,}/.test(g.body.client_request_id || ""), JSON.stringify(g?.body));
        await shot(page, "after_sheet_started");
        note(`${tag} no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
      await ctx.close();
    }
  }
}

if (MODE !== "before") {
  for (const [state, scheme, locale] of [["none", "light", "en-US"], ["error", "dark", "es-ES"], ["off", "light", "en-US"]]) {
    const { ctx, page, errors } = await open(browser, { width: 390, height: 844, scheme, locale, shorts: state });
    const tag = `390x844_${scheme}_${locale.slice(0, 2)}`;
    if (state === "off") {
      note("knob off: no Make shorts chip, the three chips as before", (await page.locator("[data-testid=make-shorts]").count()) === 0 && (await page.locator("[data-testid=make-another] .chip").count()) === 3 && errors.length === 0);
    } else {
      await page.click("[data-testid=make-shorts]");
      await page.waitForSelector(`[data-testid=shorts-${state}]`, { timeout: 6000 });
      note(`${state}: its own calm state and a way out`, (await page.locator(`[data-testid=shorts-${state}] .btn-primary`).count()) === 1 && errors.length === 0);
      await page.waitForTimeout(400);
      await page.screenshot({ path: path.join(OUT, `after_sheet_${state}_${tag}.jpg`), type: "jpeg", quality: 80 });
    }
    await ctx.close();
  }
  {
    const { ctx, page, errors, bodies } = await open(browser, { width: 390, height: 844, balance: 4 });
    await page.click("[data-testid=make-shorts]");
    await page.waitForSelector("[data-testid=shorts-list]");
    await page.click("[data-testid=shorts-make]");
    await page.waitForSelector("[data-testid=credit-short]");
    note("not enough credits: the short card, Get credits, nothing starts", (await page.locator("[data-testid=credit-short] a[href='/wallet']").count()) === 1 && !bodies.some((b) => b.path.endsWith("/videos/generate")) && errors.length === 0);
    await page.waitForTimeout(500);
    await page.screenshot({ path: path.join(OUT, "after_sheet_short_390x844_light_en.jpg"), type: "jpeg", quality: 80 });
    await ctx.close();
  }
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
