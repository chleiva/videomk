// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): real-browser check of the quiet "We understood" lines (Create, inside the credit confirmation) and of "What we did with your
// request" (the watch page). Before (a server without the lines: the pages as they were) and after; phone 390 and desktop 1440, light and dark, English and Spanish;
// large text; keyboard; reduced motion; a failed review.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser. The server answers are the REAL ones of the server code
// (src/lib/understood.fixture.json, written by backend/scripts/understood_fixture.py): nothing leaves this machine, no model, USD 0. System Chrome.
//   usage: node scripts/check-understood.mjs   (env: BASE=http://localhost:4352  OUT=<dir for the screenshots>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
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
const OUT = process.env.OUT || "scratchpad/understood";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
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
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };
const CREDITS = { credits: 3, base_credits: 3, balance: 120, enough: true, unlimited: false, price_token: "tok-invented", price_token_expires_at: "2099-01-01T00:00:00Z", lines: [], minutes: 1 };
const VIDEO = (loc) => ({ url: `${BASE}/samples/forest.mp4`, title: loc === "es" ? "Cómo funcionan las mareas" : "How tides work", description: "", status: "COMPLETE",
  prompt: loc === "es" ? "La vida de Marie Curie como video de pizarra, los 5 momentos clave, sin música" : "The life of Marie Curie as a whiteboard video, top 5 moments, no music" });

/** scenario: Create = a key of FX.understood, or "before" (a server without the lines), or "fail" (the review fails). Watch = a key of FX.delivery. */
async function open(browser, { width, height, scheme = "light", locale = "en-US", scenario = "none", page: where = "new", fontScale = 1, reduced = false }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: width < 700 ? 2 : 1, reducedMotion: reduced ? "reduce" : "no-preference", hasTouch: width < 700 });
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
      if (scenario === "fail") return json({ message: "boom" }, 500);
      const base = { status: "ok", brief: {}, credits: CREDITS };
      if (scenario === "before") return json(base);
      let lines = FX.understood[scenario][loc].understood;
      if (body?.options?.platform === "tiktok") lines = lines.filter((l) => l.kind !== "offer");   // what the server answers once the form says TikTok: no offer (tests/test_understood_lines.py)
      return json(lines.length ? { ...base, understood: lines } : base);
    }
    if (/\/videos\/v1$/.test(q)) return json({ ...VIDEO(loc), ...(FX.delivery[scenario]?.[loc] ?? {}) });
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + (where === "watch" ? "/watch?id=v1" : "/new"));
  await page.addStyleTag({ content: `.consent-note { display: none !important; }${fontScale !== 1 ? ` html { font-size: ${fontScale * 100}% !important; }` : ""}` });
  if (where === "watch") { await page.waitForSelector(".watch-title"); await page.waitForSelector("video", { timeout: 8000 }).catch(() => {}); }
  else { await page.waitForSelector("#create-text"); await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {}); }
  await page.waitForTimeout(600);
  return { ctx, page, errors, bodies, loc };
}

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${ok ? "" : extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const insideParent = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].every((el) => { const r = el.getBoundingClientRect(), p = el.parentElement.getBoundingClientRect(); return r.left >= p.left - 1 && r.right <= p.right + 1; }), sel);
const smallTargets = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].map((el) => { const r = el.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5 ? `${String(el.className).slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}` : null; }).filter(Boolean), sel);
const smallText = (page, sel) => page.evaluate((s) => {
  const bad = [];
  for (const root of document.querySelectorAll(s)) {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!n.textContent.trim()) continue;
      const el = n.parentElement, cs = getComputedStyle(el);
      if (!el.getClientRects().length || el.classList.contains("sr-only-vmk")) continue;
      if (parseFloat(cs.fontSize) < 13.99) bad.push(`${el.tagName}.${el.className} ${cs.fontSize}`);
    }
  }
  return bad;
}, sel);
const lowContrast = (page, sel) => page.evaluate((s) => {
  const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const cv = document.createElement("canvas"); cv.width = cv.height = 1; const cx = cv.getContext("2d", { willReadFrequently: true });
  const rgba = (str) => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = "#000"; cx.fillStyle = str; cx.fillRect(0, 0, 1, 1); const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const bgOf = (el) => { let base = [255, 255, 255]; const chain = []; for (let e = el; e; e = e.parentElement) chain.unshift(e); for (const e of chain) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3] > 0) base = [0, 1, 2].map((i) => c[i] * c[3] + base[i] * (1 - c[3])); } return base; };
  const bad = [];
  const check = (el, fg, min, what) => { const bg = bgOf(el); const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); if (ratio < min) bad.push(`${what} ${String(el.className || el.tagName).slice(0, 30)} ${ratio.toFixed(2)}`); };
  for (const root of document.querySelectorAll(s)) {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!n.textContent.trim()) continue;
      const el = n.parentElement; if (!el.getClientRects().length || el.classList.contains("sr-only-vmk")) continue;
      check(el, rgba(getComputedStyle(el).color), 4.5, "text");
    }
    for (const svg of root.querySelectorAll("svg")) if (svg.getClientRects().length) check(svg, rgba(getComputedStyle(svg).color), 3, "mark");   // shapes: 3:1
  }
  return bad;
}, sel);
const cardHeight = (page) => page.evaluate(() => Math.round(document.querySelector("[data-testid=credit-confirm]").getBoundingClientRect().height));
const topHeight = (page) => page.evaluate(() => Math.round(document.querySelector(".composer-top").getBoundingClientRect().height));

async function toConfirm(page, text) {
  await page.fill("#create-text", text);
  await page.waitForTimeout(250);
  const before = await topHeight(page);
  await page.click("button.compose-go");
  await page.waitForSelector("[data-testid=credit-confirm]", { timeout: 8000 });
  return before;
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
const WORDS = { en: { title: "We understood", did: "What we did with your request", asked: "Made as you asked", adapted: "Made with a few changes", use: "Use" },
  es: { title: "Entendimos", did: "Qué hicimos con tu solicitud", asked: "Hecho como lo pediste", adapted: "Hecho con algunos cambios", use: "Usar" } };

for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    for (const locale of ["en-US", "es-ES"]) {
      const loc = locale.slice(0, 2), W = WORDS[loc], tag = `${size}_${scheme}_${loc}`;
      const shot = async (page, name) => { await page.waitForTimeout(420); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.jpg`), type: "jpeg", quality: 80 }); };
      // ================================================================ Create
      let beforeCard = null;
      for (const scenario of ["before", "none", "one", "four", "offer", "mixed", "setting"]) {
        const fx = scenario === "before" ? FX.understood.none[loc] : FX.understood[scenario][loc];
        const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale, scenario });
        try {
          const topBefore = await toConfirm(page, fx.prompt);
          const n = await page.locator("[data-testid=understood] li").count();
          const want = scenario === "before" ? [] : fx.understood.map((l) => l.line);
          const got = await page.locator(".understood-text").allInnerTexts();
          note(`${tag} create ${scenario}: ${want.length} line(s), the server's words in its order`, n === want.length && JSON.stringify(got) === JSON.stringify(want), JSON.stringify(got));
          note(`${tag} create ${scenario}: the prompt and everything above the card did not move`, (await topHeight(page)) === topBefore, `${topBefore} -> ${await topHeight(page)}`);
          const secs = await page.locator("[data-testid=cc-sub]").innerText();
          note(`${tag} create ${scenario}: the countdown is 5 s plus one per line (${5 + want.length})`, new RegExp(`\\b${5 + want.length}\\b`).test(secs), secs);
          await shot(page, `create_${scenario}`);
          if (scenario === "before") {
            beforeCard = await cardHeight(page);
            const row = await page.evaluate(() => { const b = [...document.querySelectorAll(".cc-actions .btn-line, .cc-actions .btn-primary")].map((e) => e.getBoundingClientRect()); return b.length === 2 && Math.abs(b[0].top - b[1].top) < 1 && b[0].right <= b[1].left; });
            note(`${tag} create before: the card as it always was (Cancel and Start now on one row, no lines)`, row && n === 0);
          }
          if (scenario === "none") note(`${tag} create none: no block, and the card is exactly the card of before`, (await page.locator("[data-testid=understood]").count()) === 0 && (await cardHeight(page)) === beforeCard, `${beforeCard} vs ${await cardHeight(page)}`);
          if (want.length) {
            note(`${tag} create ${scenario}: a labelled group ("${W.title}"), no dialog, nothing blocks`, (await page.getAttribute("[data-testid=understood]", "aria-label")) === W.title && (await page.locator("[role=dialog], [aria-modal=true]").count()) === 0);
            const said = await page.evaluate(() => [...document.querySelectorAll(".composer-top [role=status][aria-live=polite]")].map((e) => e.textContent).join(" "));
            note(`${tag} create ${scenario}: said once by the page's polite region`, said.includes(`${W.title}: ${want[0]}`), said.slice(0, 120));
            note(`${tag} create ${scenario}: no sideways scroll, every line inside the card`, (await noOverflow(page)) && (await insideParent(page, ".understood-line")));
            const st = await smallText(page, "[data-testid=understood]"); note(`${tag} create ${scenario}: no text under 14 px`, st.length === 0, st.join(" | "));
            const lc = await lowContrast(page, "[data-testid=understood]"); note(`${tag} create ${scenario}: text 4.5:1 and marks 3:1 or better`, lc.length === 0, lc.join(" | "));
            note(`${tag} create ${scenario}: ${want.some((_, i) => fx.understood[i].kind === "offer") ? "one button (the offer)" : "no button in the lines"}`, (await page.locator("[data-testid=understood] button").count()) === fx.understood.filter((l) => l.kind === "offer").length);
          }
          if (scenario === "offer") {
            const small = await smallTargets(page, "[data-testid=understood-use]"); note(`${tag} create offer: Use is 44 pt or more`, small.length === 0, small.join(" | "));
            // keyboard: Tab from the prompt reaches Use; the countdown rests while it has the focus; the ring shows
            await page.focus("#create-text");
            let reached = false;
            for (let i = 0; i < 12 && !reached; i++) { await page.keyboard.press("Tab"); reached = await page.evaluate(() => document.activeElement?.getAttribute("data-testid") === "understood-use"); }
            const ring = reached && await page.evaluate(() => { const cs = getComputedStyle(document.activeElement); return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2; });
            note(`${tag} create offer: the keyboard reaches Use (focus ring), and the countdown rests while it is there`, reached && ring && (await page.getAttribute("[data-testid=credit-confirm]", "data-phase")) === "paused");
            await shot(page, "create_offer_focus");
            const reviews = () => bodies.filter((b) => b.path.endsWith("/videos/brief"));
            const first = reviews().length;
            await page.keyboard.press("Enter");
            await page.waitForFunction(() => document.querySelector("[data-testid=credit-confirm]") && !document.querySelector("[data-testid=understood-use]"), null, { timeout: 8000 });
            const again = reviews()[reviews().length - 1]?.body;
            note(`${tag} create offer: Use changes the form (TikTok, 9:16) and reviews again; the length is the one chosen`, reviews().length === first + 1 && again.options.platform === "tiktok" && again.options.aspect === "9:16" && again.options.target_minutes === reviews()[0].body.options.target_minutes, JSON.stringify(again?.options));
            note(`${tag} create offer: the confirmation is back with the other line and no offer; nothing was started`, (await page.locator(".understood-text").allInnerTexts()).join("|") === fx.understood.filter((l) => l.kind !== "offer").map((l) => l.line).join("|") && !bodies.some((b) => b.path.endsWith("/videos/generate")));
            await shot(page, "create_offer_used");
            await page.click(".cc-actions .btn-line");   // Cancel: the form comes back, with the new shape kept
            await page.waitForSelector("[data-testid=summary-chip]");
            const chip = await page.locator("[data-testid=summary-chip]").innerText();
            note(`${tag} create offer: after Cancel the form is back and says TikTok; no lines stay on the form`, /TikTok/.test(chip) && (await page.locator("[data-testid=understood]").count()) === 0, chip);
          }
          if (scenario === "four") {
            await page.click(".cc-actions .btn-primary");   // Start now
            await page.waitForTimeout(500);
            const g = bodies.find((b) => b.path.endsWith("/videos/generate"));
            note(`${tag} create four: Start now makes the video with the review's token (nobody had to reply)`, !!g && g.body.price_token === "tok-invented", JSON.stringify(g?.body).slice(0, 120));
          }
          note(`${tag} create ${scenario}: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} create ${scenario} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
      // ================================================================ the watch page
      for (const scenario of ["none", "as_asked", "adapted"]) {
        const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, scenario, page: "watch" });
        try {
          const there = await page.locator("[data-testid=delivery-note]").count();
          if (scenario === "none") {
            note(`${tag} watch none (an older video): no section at all`, there === 0);
            if (width < 700) await page.evaluate(() => document.querySelector(".watch-side")?.scrollIntoView({ block: "start" }));
            await shot(page, "watch_none");
          } else {
            const rows = FX.delivery[scenario][loc].delivery;
            await page.evaluate(() => document.querySelector("[data-testid=delivery-note]").scrollIntoView({ block: "center" }));
            const open0 = await page.getAttribute("[data-testid=delivery-toggle]", "aria-expanded");
            const head = (await page.locator(".did-title").innerText()).toLowerCase() === W.did.toLowerCase() && (await page.locator(".did-summary-text").innerText()) === (scenario === "adapted" ? W.adapted : W.asked);
            note(`${tag} watch ${scenario}: the title and the one calm line`, there === 1 && head);
            note(`${tag} watch ${scenario}: ${scenario === "adapted" ? "open by itself" : "closed by default"}`, open0 === (scenario === "adapted" ? "true" : "false") && (await page.locator(".did-list").isVisible()) === (scenario === "adapted"));
            await shot(page, `watch_${scenario}`);
            const small = await smallTargets(page, "[data-testid=delivery-toggle]"); note(`${tag} watch ${scenario}: the row is a 44 pt target`, small.length === 0, small.join(" | "));
            // keyboard: the row is a button; Enter opens and closes it
            await page.focus("[data-testid=delivery-toggle]");
            await page.keyboard.press("Enter");
            const open1 = await page.getAttribute("[data-testid=delivery-toggle]", "aria-expanded");
            note(`${tag} watch ${scenario}: Enter toggles it (aria-expanded follows, the list shows or hides)`, open1 !== open0 && (await page.locator(".did-list").isVisible()) === (open1 === "true"));
            if (open1 !== "true") await page.keyboard.press("Enter");
            await page.evaluate(() => document.activeElement?.blur());
            if (scenario === "as_asked") { await page.evaluate(() => document.querySelector("[data-testid=delivery-note]").scrollIntoView({ block: "center" })); await shot(page, "watch_as_asked_open"); }
            const titles = await page.locator(".did-row-title").evaluateAll((els) => els.map((e) => [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("")));
            const changed = rows.filter((r) => ["adapted", "not_available"].includes(r.status)).map((r) => r.title);
            note(`${tag} watch ${scenario}: every row of the record, what changed first`, titles.length === rows.length && JSON.stringify(titles.slice(0, changed.length)) === JSON.stringify(changed), JSON.stringify(titles));
            note(`${tag} watch ${scenario}: no sideways scroll, rows inside the section`, (await noOverflow(page)) && (await insideParent(page, ".did-row")));
            const st = await smallText(page, "[data-testid=delivery-note]"); note(`${tag} watch ${scenario}: no text under 14 px`, st.length === 0, st.join(" | "));
            const lc = await lowContrast(page, "[data-testid=delivery-note]"); note(`${tag} watch ${scenario}: text 4.5:1 and marks 3:1 or better`, lc.length === 0, lc.join(" | "));
          }
          note(`${tag} watch ${scenario}: no page errors`, errors.length === 0, errors.join("|"));
        } catch (e) { note(`${tag} watch ${scenario} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
        await ctx.close();
      }
    }
  }
}

// ---- once: a failed review shows nothing and never stops Create; large text; reduced motion
{
  const { ctx, page, errors, bodies } = await open(browser, { width: 390, height: 844, scenario: "fail" });
  try {
    await page.fill("#create-text", FX.understood.four.en.prompt);
    await page.click("button.compose-go");
    await page.waitForFunction(() => true, null, { timeout: 1000 });
    await page.waitForTimeout(1500);
    note("failed review: nothing is shown and Create goes on as it always did", (await page.locator("[data-testid=understood]").count()) === 0 && bodies.some((b) => b.path.endsWith("/videos/generate")) && errors.length === 0, errors.join("|"));
  } catch (e) { note("failed review crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
// large text (150 %) and reduced motion, on a phone, in Spanish (the longer language). The page is measured against ITSELF without the lines ("before"), so what is
// checked is what this slice adds: the lines must not make anything wider or push anything out.
const pageWidth = (page) => page.evaluate(() => document.documentElement.scrollWidth);
const rightOf = (page, sel) => page.evaluate((s) => Math.round(document.querySelector(s).getBoundingClientRect().right), sel);
for (const [name, opts] of [["large text 150 %", { fontScale: 1.5 }], ["reduced motion", { reduced: true }]]) {
  const file = name.startsWith("large") ? "large_text" : "reduced_motion";
  let base = null;
  {
    const { ctx, page } = await open(browser, { width: 390, height: 844, scenario: "before", locale: "es-ES", ...opts });
    try { await toConfirm(page, FX.understood.mixed.es.prompt); await page.waitForTimeout(300); base = { page: await pageWidth(page), card: await rightOf(page, "[data-testid=credit-confirm]") }; } catch { /* reported below */ }
    await ctx.close();
  }
  {
    const { ctx, page, errors } = await open(browser, { width: 390, height: 844, scenario: "mixed", locale: "es-ES", ...opts });
    try {
      await toConfirm(page, FX.understood.mixed.es.prompt);
      await page.waitForTimeout(420);
      await page.evaluate(() => document.querySelector("[data-testid=credit-confirm]").scrollIntoView({ block: "end" }));
      await page.screenshot({ path: path.join(OUT, `create_mixed_${file}_390x844_light_es.jpg`), type: "jpeg", quality: 80 });
      const anim = await page.evaluate(() => getComputedStyle(document.querySelector("[data-testid=credit-confirm]")).animationName);
      const now = { page: await pageWidth(page), card: await rightOf(page, "[data-testid=credit-confirm]") };
      const inCard = await page.evaluate(() => { const c = document.querySelector("[data-testid=credit-confirm]").getBoundingClientRect(); return [...document.querySelectorAll(".understood, .understood-line, .understood-text, .understood-use, .cc-bar, .cc-actions .btn")].every((el) => { const r = el.getBoundingClientRect(); return r.right <= c.right + 1 && r.left >= c.left - 1; }); });
      note(`${name}: four Spanish lines, the offer, the bar and the buttons stay inside the card, and the card is no wider than without the lines`, !!base && now.page === base.page && now.card === base.card && inCard && errors.length === 0, JSON.stringify({ base, now, inCard }));
      note(`${name}: Use is 44 pt or more`, (await smallTargets(page, "[data-testid=understood-use]")).length === 0);
      if (opts.reduced) note("reduced motion: the card (and the lines in it) only fades, no bar is drawn", anim === "vmk-fade" && (await page.locator("[data-testid=cc-bar]").count()) === 0, anim);
    } catch (e) { note(`${name} create crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
    await ctx.close();
  }
  let wbase = null;
  {
    const { ctx, page } = await open(browser, { width: 390, height: 844, scenario: "none", locale: "es-ES", page: "watch", ...opts });
    try { wbase = await pageWidth(page); } catch { /* reported below */ }
    await ctx.close();
  }
  {
    const { ctx, page, errors } = await open(browser, { width: 390, height: 844, scenario: "adapted", locale: "es-ES", page: "watch", ...opts });
    try {
      await page.evaluate(() => document.querySelector("[data-testid=delivery-note]").scrollIntoView({ block: "center" }));
      await page.waitForTimeout(420);
      await page.screenshot({ path: path.join(OUT, `watch_adapted_${file}_390x844_light_es.jpg`), type: "jpeg", quality: 80 });
      note(`${name}: the adapted record fits a phone in Spanish (rows inside the section, the page no wider than without it)`, (await pageWidth(page)) === wbase && (await insideParent(page, ".did-row")) && errors.length === 0, `${wbase} -> ${await pageWidth(page)}`);
      if (opts.reduced) note("reduced motion: the chevron only takes the short reduced fade", (await page.evaluate(() => getComputedStyle(document.querySelector(".did-chevron")).transitionDuration)) === "0.12s");   // the app's one reduced fade (global.css), never the 200 ms turn
    } catch (e) { note(`${name} watch crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
    await ctx.close();
  }
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
