// AI flow slice 7 (docs/SCRIPT_MODE.md): real-browser check of script mode on Create. The ONE question "Use your text as written?" inside the credit confirmation, its two
// answers, the price that follows the text, the line "Your text, as written (33 s)", a text declared in words, a text longer than the longest video, and the finished video's
// "What we did with your request". Before (a server without script mode: the card as it is today) and after; phone 390 and desktop 1440, light and dark, English and Spanish;
// large text; keyboard.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with the REAL answers of the server code (src/lib/understood.fixture.json, written by
// backend/scripts/understood_fixture.py): nothing leaves this machine, no model, USD 0. System Chrome.
//   usage: node scripts/check-script-mode.mjs   (env: BASE=http://localhost:4352  OUT=<dir for the screenshots>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* try the next place */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.BASE || "http://localhost:4352";
const OUT = process.env.OUT || "scratchpad/script-mode";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const ONLY = process.env.ONLY || "";   // e.g. "390x844_light_en" to draw one combination while iterating
fs.mkdirSync(OUT, { recursive: true });
const FX = JSON.parse(fs.readFileSync(path.join(HERE, "../src/lib/understood.fixture.json"), "utf8"));

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const P = (id, label, aspect, minutes, max) => ({ id, label, aspect, resolution: "1080p", recommended_minutes: minutes, max_minutes: max, supports_4k: false, note_4k: null });
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }, { id: "1:1", label: "Square", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16", "1:1"] }],
  platforms: [P("youtube", "YouTube", "16:9", 3, null), P("tiktok", "TikTok", "9:16", 0.5, 30), P("other", "Just a video", "16:9", 3, null)],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: true,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" }, prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 720, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };
const CREDITS = (n, token) => ({ credits: n, base_credits: n, balance: 120, enough: true, unlimited: false, price_token: token, price_token_expires_at: "2099-01-01T00:00:00Z", lines: [], minutes: 1 });
const VIDEO = (loc) => ({ url: `${BASE}/samples/forest.mp4`, title: loc === "es" ? "Nuestra panadería" : "Our bakery", description: "", status: "COMPLETE", prompt: FX.understood.script_ask[loc].prompt });

/** scenario: "before" (a server without script mode), "script_ask", "script_words", "script_too_long". A review that carries `script_mode: as_written` gets the fixture
 *  "script_as_written" and a dearer price (the length follows the text). Watch: a key of FX.delivery. */
async function open(browser, { width, height, scheme = "light", locale = "en-US", scenario = "script_ask", page: where = "new", fontScale = 1 }) {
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
    if (q.endsWith("/videos/generate")) return json({ video_id: "v-invented-1", status: "STARTED_PROCESSING" });
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, plan: WALLET.plan, free: WALLET.free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET);
    if (q.endsWith("/videos/quote")) return json({ credits: 3, balance: 120, enough: true, minutes: 1, lines: [], credits_lines: [], price_token: "q", price_token_expires_at: "2099-01-01T00:00:00Z" });
    if (q.endsWith("/videos/brief")) {
      if (scenario === "before") return json({ status: "ok", brief: {}, credits: CREDITS(3, "tok-before") });
      const asWritten = body?.options?.script_mode === "as_written" && body?.credits_for?.script_mode === "as_written";
      const fx = FX.understood[asWritten ? "script_as_written" : scenario][loc];
      const credits = asWritten || scenario === "script_words" ? CREDITS(4, "tok-as-written") : CREDITS(3, "tok-ask");
      return json({ status: "ok", brief: {}, credits: { ...credits, script_mode: fx.script_mode }, understood: fx.understood });
    }
    if (/\/videos\/v1$/.test(q)) return json({ ...VIDEO(loc), ...(FX.delivery[scenario]?.[loc] ?? {}) });
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + (where === "watch" ? "/watch?id=v1" : "/new"));
  await page.addStyleTag({ content: `.consent-note { display: none !important; } astro-dev-toolbar { display: none !important; }${fontScale !== 1 ? ` html { font-size: ${fontScale * 100}% !important; }` : ""}` });
  if (where === "watch") { await page.waitForSelector(".watch-title"); await page.waitForSelector("video", { timeout: 8000 }).catch(() => {}); }
  else { await page.waitForSelector("#create-text"); await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {}); }
  await page.waitForTimeout(600);
  return { ctx, page, errors, bodies, loc };
}

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${ok ? "" : extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const insideCard = (page) => page.evaluate(() => { const c = document.querySelector("[data-testid=credit-confirm]").getBoundingClientRect(); return [...document.querySelectorAll(".understood, .understood-line, .understood-text, .cc-actions .btn")].every((el) => { const r = el.getBoundingClientRect(); return r.right <= c.right + 1 && r.left >= c.left - 1; }); });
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
      const el = n.parentElement; if (!el.getClientRects().length || el.classList.contains("sr-only-vmk")) continue;
      const a = lum(rgba(getComputedStyle(el).color)), b = lum(bgOf(el)), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) bad.push(`${String(el.className || el.tagName).slice(0, 30)} ${ratio.toFixed(2)}`);
    }
  }
  return bad;
}, sel);
const title = (page) => page.locator(".cc-count").innerText();
const reviews = (bodies) => bodies.filter((b) => b.path.endsWith("/videos/brief"));
const generated = (bodies) => bodies.filter((b) => b.path.endsWith("/videos/generate"));

async function toConfirm(page, text) {
  await page.fill("#create-text", text);
  await page.waitForTimeout(250);
  await page.click("button.compose-go");
  await page.waitForSelector("[data-testid=credit-confirm]", { timeout: 8000 });
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
const W = { en: { credits: (n) => `This video will use ${n} credits`, choose: "Choose an answer to continue" }, es: { credits: (n) => `Este video usará ${n} créditos`, choose: "Elige una respuesta para seguir" } };

for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    for (const locale of ["en-US", "es-ES"]) {
      const loc = locale.slice(0, 2), tag = `${size}_${scheme}_${loc}`;
      if (ONLY && ONLY !== tag) continue;
      const shot = async (page, name) => { await page.waitForTimeout(420); await page.evaluate(() => document.querySelector("[data-testid=credit-confirm], [data-testid=delivery-note]")?.scrollIntoView({ block: "center" })); await page.screenshot({ path: path.join(OUT, `script_${name}_${tag}.jpg`), type: "jpeg", quality: 80 }); };
      const text = FX.understood.script_ask[loc].prompt;
      // ---- before: a server without script mode (today's card for the same text)
      {
        const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, scenario: "before" });
        try {
          await toConfirm(page, text);
          note(`${tag} before: today's card, no lines, Start now there`, (await page.locator("[data-testid=understood]").count()) === 0 && (await page.locator(".cc-actions .btn-primary").count()) === 1 && errors.length === 0, errors.join("|"));
          await shot(page, "before");
        } catch (e) { note(`${tag} before crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- the question, then As written
      {
        const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale, scenario: "script_ask" });
        try {
          await toConfirm(page, text);
          const q = FX.understood.script_ask[loc].understood[0];
          note(`${tag} ask: the question and its two answers, in the server's words`, (await page.locator(".understood-line.is-ask .understood-text").innerText()) === q.line
            && JSON.stringify(await page.locator(".cc-answer").allInnerTexts()) === JSON.stringify(q.answers.map((a) => a.label).reverse()));
          note(`${tag} ask: the card waits (no bar, no Pause, no Start now; "${W[loc].choose}")`, (await page.locator("[data-testid=cc-bar]").count()) === 0 && (await page.locator(".cc-pause").count()) === 0 && (await page.locator(".cc-actions .btn-primary:not(.cc-answer)").count()) === 0
            && (await page.locator("[data-testid=cc-sub]").innerText()) === W[loc].choose && (await page.getAttribute("[data-testid=credit-confirm]", "data-phase")) === "paused");
          note(`${tag} ask: answers are 44 pt or more, inside the card, no sideways scroll`, (await smallTargets(page, ".cc-answer, .cc-cancel")).length === 0 && (await insideCard(page)) && (await noOverflow(page)));
          const lc = await lowContrast(page, "[data-testid=understood], .cc-main, .cc-actions .btn-line"); note(`${tag} ask: text 4.5:1 or better (the filled button is the app's own gradient button)`, lc.length === 0, lc.join(" | "));
          await shot(page, "ask");
          await page.waitForTimeout(width < 700 ? 6500 : 1000);   // longer than the 6 s countdown: nothing starts while the question waits
          note(`${tag} ask: nothing starts while the question waits`, generated(bodies).length === 0);
          const before = await title(page);
          await page.click("[data-testid=understood-answer-as_written]");
          await page.waitForFunction(() => document.querySelector(".understood-line.is-applied"), null, { timeout: 8000 });
          const last = reviews(bodies)[reviews(bodies).length - 1].body;
          note(`${tag} as written: the request is reviewed again with the answer (options and credits_for)`, reviews(bodies).length === 2 && last.options.script_mode === "as_written" && last.credits_for.script_mode === "as_written", JSON.stringify(last.options).slice(0, 160));
          const after = await title(page);
          note(`${tag} as written: the price that follows the text is visible (${before} -> ${after})`, before === W[loc].credits(3) && after === W[loc].credits(4));
          note(`${tag} as written: the line says it, the countdown runs, Start now is back`, (await page.locator(".understood-text").allInnerTexts()).join("|") === FX.understood.script_as_written[loc].understood[0].line
            && (await page.locator(".cc-actions .btn-primary").count()) === 1 && /\d/.test(await page.locator("[data-testid=cc-sub]").innerText()));
          await shot(page, "as_written");
          await page.click(".cc-actions .btn-primary");
          await page.waitForTimeout(500);
          const g = generated(bodies)[0]?.body;
          note(`${tag} as written: Create carries the answer and the token of the new price`, !!g && g.script_mode === "as_written" && g.price_token === "tok-as-written", JSON.stringify(g).slice(0, 160));
          note(`${tag} as written: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} ask/as written crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- the question, then Make a video about it (keyboard)
      {
        const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale, scenario: "script_ask" });
        try {
          await toConfirm(page, text);
          await page.focus("#create-text");
          let reached = false;
          for (let i = 0; i < 14 && !reached; i++) { await page.keyboard.press("Tab"); reached = await page.evaluate(() => document.activeElement?.classList.contains("cc-answer")); }
          const ring = reached && await page.evaluate(() => { const cs = getComputedStyle(document.activeElement); return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2; });
          note(`${tag} about: the keyboard reaches the answers with a focus ring`, reached && ring);
          if (scheme === "light") await shot(page, "ask_focus");
          await page.locator("[data-testid=understood-answer-about]").focus();
          await page.keyboard.press("Enter");
          await page.waitForFunction(() => !document.querySelector(".understood-line.is-ask"), null, { timeout: 4000 });
          await page.evaluate(() => document.activeElement?.blur());
          await page.waitForTimeout(300);
          note(`${tag} about: the question goes, no second review, the price stays, the countdown runs`, reviews(bodies).length === 1 && (await title(page)) === W[loc].credits(3)
            && (await page.locator(".cc-actions .btn-primary").count()) === 1 && (await page.getAttribute("[data-testid=credit-confirm]", "data-phase")) === "counting");
          await shot(page, "about");
          await page.click(".cc-actions .btn-primary");
          await page.waitForTimeout(500);
          const g = generated(bodies)[0]?.body;
          note(`${tag} about: Create carries script_mode about and the review's token`, !!g && g.script_mode === "about" && g.price_token === "tok-ask", JSON.stringify(g).slice(0, 160));
          note(`${tag} about: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} about crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- declared in words, and a text too long for the longest video
      for (const scenario of ["script_words", "script_too_long"]) {
        const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, scenario });
        try {
          await toConfirm(page, scenario === "script_words" ? FX.understood.script_words[loc].prompt : text);
          const want = FX.understood[scenario][loc].understood.map((l) => l.line);
          note(`${tag} ${scenario}: the lines are the server's (${want.join(" | ")})`, JSON.stringify(await page.locator(".understood-text").allInnerTexts()) === JSON.stringify(want));
          note(`${tag} ${scenario}: inside the card, no sideways scroll, no page errors`, (await insideCard(page)) && (await noOverflow(page)) && errors.length === 0, errors.join("|"));
          await shot(page, scenario.replace("script_", ""));
          if (scenario === "script_too_long") {   // the text as written cannot be made: the card waits, its one way on is "Make a video about it"
            note(`${tag} too long: the card waits with one answer and Cancel (no Start now)`, JSON.stringify(await page.locator(".cc-answer").allInnerTexts()) === JSON.stringify([FX.understood.script_too_long[loc].understood[0].answers[0].label])
              && (await page.locator(".cc-pause").count()) === 0 && (await page.getAttribute("[data-testid=credit-confirm]", "data-phase")) === "paused");
            await page.click("[data-testid=understood-answer-about]");
            await page.waitForTimeout(300);
            note(`${tag} too long: Make a video about it removes the line and the countdown runs`, (await page.locator("[data-testid=understood]").count()) === 0 && (await page.getAttribute("[data-testid=credit-confirm]", "data-phase")) === "counting");
          }
        } catch (e) { note(`${tag} ${scenario} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ---- the finished video
      {
        const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, scenario: "script_as_written", page: "watch" });
        try {
          await page.evaluate(() => document.querySelector("[data-testid=delivery-note]").scrollIntoView({ block: "center" }));
          await page.click("[data-testid=delivery-toggle]");
          await page.waitForTimeout(200);
          const rows = await page.locator(".did-row-title").allInnerTexts();
          note(`${tag} watch: made as asked, the row says "${FX.delivery.script_as_written[loc].delivery[0].title}"`, rows.some((r) => r.includes(FX.delivery.script_as_written[loc].delivery[0].title)) && errors.length === 0, JSON.stringify(rows));
          await shot(page, "watch");
        } catch (e) { note(`${tag} watch crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
    }
  }
}
// ---- once: large text (150 %), Spanish, phone: the answers stack, nothing leaves the card
if (!ONLY) {
  const { ctx, page, errors } = await open(browser, { width: 390, height: 844, locale: "es-ES", scenario: "script_ask", fontScale: 1.5 });
  try {
    await toConfirm(page, FX.understood.script_ask.es.prompt);
    await page.evaluate(() => document.querySelector("[data-testid=credit-confirm]").scrollIntoView({ block: "end" }));
    await page.waitForTimeout(420);
    await page.screenshot({ path: path.join(OUT, "script_ask_large_text_390x844_light_es.jpg"), type: "jpeg", quality: 80 });
    note("large text 150 %: the question and both answers stay inside the card, no sideways scroll", (await insideCard(page)) && (await noOverflow(page)) && errors.length === 0, errors.join("|"));
  } catch (e) { note("large text crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
