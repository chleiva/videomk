// R475 (docs/WEB_ADDRESS_INPUT.md): real-browser check of the pasted link in the Create composer: before (the server does not offer links: a pasted address stays text),
// reading, ready ("Use this page" + the page title), a page we cannot use (plain reason), remove, Spanish; phone and desktop, light and dark.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with invented data (nothing leaves this machine, no page is fetched, USD 0). System Chrome.
//   usage: node scripts/check-web-link.mjs   (env: BASE=http://localhost:4347  OUT=<dir for the screenshots>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* try the next place */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4347";
const OUT = process.env.OUT || "scratchpad/web_link_r475";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const LINK = "https://harbourcourier.example.org/news/2026/street-trees-plan";
const DOC_ID = "0123456789abcdef";
const SOURCE = { url: LINK, title: "City approves plan to plant 40,000 street trees by 2030", site: "The Harbour Courier", published: "2026-10-14", lang: "en" };
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Spanish" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: false,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" },
  deck: { max_mb: 50, max_slides: 60, formats: ["pptx", "pdf"] }, documents: { formats: ["docx", "txt", "md", "rtf", "pdf"], max_mb: 20, max_pages: 200, max_chars: 300000 },
  prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WEB = { max_mb: 2, min_words: 80, max_chars: 300000, per_day: 40, types: ["html", "text"] };
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };

async function open(browser, { width, height, scheme = "light", locale = "en-US", links = true, answer = "ready" }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 2, reducedMotion: "reduce", hasTouch: width < 700 });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); } catch { /* none */ } }, [TOKENS]);
  const calls = [], bodies = [];
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    calls.push(`${m} ${u.hostname}${u.pathname}`);
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b, status = 200) => route.fulfill({ status, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const q = u.pathname;
    let body = null;
    try { body = JSON.parse(route.request().postData() || "null"); } catch { /* not json */ }
    if (body) bodies.push({ path: q, body });
    if (q.endsWith("/capabilities")) return json({ ...CAPS, ...(links ? { web_address: WEB } : {}), plan: WALLET.plan, free: WALLET.free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET);
    if (q.endsWith("/decks") && m === "POST" && body?.format === "web") {
      await new Promise((r) => setTimeout(r, 900));   // long enough to see "Reading the page"
      if (answer === "blocked") return json({ code: "web_blocked", message: "x" }, 422);
      if (answer === "timeout") return json({ code: "web_timeout", message: "x" }, 422);
      if (answer === "long") return json({ deck: { id: DOC_ID, status: "ready", format: "web", slides: 0, kind: "document", doc: { role_suggested: "reference", pages: 21, words: 9240, chars: 56000, has_text: true, can_deck: false, credits: 2 }, source: { ...SOURCE, title: "The complete field guide to street trees: species, planting distances, watering, pruning and what goes wrong in the first five years" } } });
      return json({ deck: { id: DOC_ID, status: "ready", format: "web", slides: 0, kind: "document", doc: { role_suggested: "reference", pages: 1, words: 307, chars: 1900, has_text: true, can_deck: false, credits: 0 }, source: SOURCE } });
    }
    if (q.endsWith("/videos/quote")) return json({ credits: 10, balance: 120, enough: true, minutes: 1, lines: [], credits_lines: [], ...(body?.documents ? { documents: [{ id: DOC_ID, role: "reference", role_source: "type", mode: "brief", mode_source: "web", pages: 1, words: 307, credits: 0, source: SOURCE }] } : {}) });
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + "/new");
  await page.addStyleTag({ content: ".consent-note { display: none !important; }" });   // the first-visit consent toast sits over the composer; it is not what is tested
  await page.waitForSelector("#create-text");
  await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(700);   // capabilities arrive and the composer goes live
  return { ctx, page, errors, calls, bodies };
}

const paste = (page, text) => page.evaluate((t) => {
  const el = document.querySelector("#create-text"); el.focus();
  const dt = new DataTransfer(); dt.setData("text/plain", t);
  const ev = new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true });
  el.dispatchEvent(ev);
  return ev.defaultPrevented;
}, text);

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const smallText = (page, sel) => page.evaluate((s) => {
  const root = document.querySelector(s); if (!root) return ["missing"];
  const bad = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement, cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || !el.getClientRects().length) continue;
    if (parseFloat(cs.fontSize) < 13.99) bad.push(`${el.tagName}.${el.className} ${cs.fontSize}`);
  }
  return bad;
}, sel);
// WCAG contrast of every text node inside `sel` against the nearest opaque background
const lowContrast = (page, sel) => page.evaluate((s) => {
  const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const cv = document.createElement("canvas"); cv.width = cv.height = 1; const cx = cv.getContext("2d", { willReadFrequently: true });
  const rgba = (str) => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = "#000"; cx.fillStyle = str; cx.fillRect(0, 0, 1, 1); const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const bgOf = (el) => { let base = [255, 255, 255]; const chain = []; for (let e = el; e; e = e.parentElement) chain.unshift(e); for (const e of chain) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3] > 0) base = [0, 1, 2].map((i) => c[i] * c[3] + base[i] * (1 - c[3])); } return base; };
  const root = document.querySelector(s); if (!root) return ["missing"];
  const bad = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement; if (!el.getClientRects().length) continue;
    const fg = rgba(getComputedStyle(el).color), bg = bgOf(el);
    const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < 4.5) bad.push(`${el.className || el.tagName} ${ratio.toFixed(2)}`);
  }
  return bad;
}, sel);

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    const tag = `${size}_${scheme}`;
    const shot = async (page, name) => { await page.waitForTimeout(150); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.png`) }); };
    // ---- before: the server does not offer links (an older server, or the switch off): a pasted address is plain text, as it always was
    {
      const { ctx, page, errors } = await open(browser, { width, height, scheme, links: false });
      try {
        const prevented = await paste(page, LINK);
        note(`${tag} before: without the capability a pasted link is left alone (no chip, the paste is not taken over)`, prevented === false && (await page.locator("[data-testid=link-chip]").count()) === 0);
        await page.fill("#create-text", LINK);
        await shot(page, "before_link_as_text");
        note(`${tag} before: no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} before crashed`, false, String(e).split("\n")[0].slice(0, 160)); }
      await ctx.close();
    }
    // ---- after: reading, then ready
    {
      const { ctx, page, errors, calls, bodies } = await open(browser, { width, height, scheme });
      try {
        await page.fill("#create-text", "A one-minute video for the neighbourhood newsletter.");
        const prevented = await paste(page, LINK);
        const chip = page.locator("[data-testid=link-chip]");
        await chip.waitFor({ state: "visible", timeout: 3000 });
        note(`${tag} paste: taken over, the box keeps the person's own words (the address is not typed into it)`, prevented === true && (await page.inputValue("#create-text")) === "A one-minute video for the neighbourhood newsletter.");
        note(`${tag} reading: the chip says so, with the site`, (await chip.getAttribute("data-state")) === "reading" && /Reading the page/.test(await chip.innerText()) && /harbourcourier\.example\.org/.test(await chip.innerText()));
        await shot(page, "after_reading");
        await page.waitForSelector("[data-testid=link-chip][data-state=ready]", { timeout: 5000 });
        const txt = (await chip.innerText()).replace(/\s+/g, " ");
        note(`${tag} ready: "Use this page", the title, the site and the words`, /Use this page/.test(txt) && txt.includes(SOURCE.title) && /The Harbour Courier · 307 words/.test(txt), txt.slice(0, 120));
        note(`${tag} ready: no dialog opened, no question asked`, (await page.locator("[role=dialog], dialog[open]").count()) === 0 && (await chip.locator("button").count()) === 1);
        const x = await chip.locator("button").first().evaluate((el) => { const r = el.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), el.getAttribute("aria-label")]; });
        note(`${tag} ready: the remove button is 44 pt and has a name (${x.join(",")})`, x[0] >= 44 && x[1] >= 44 && x[2] === "Remove the page");
        note(`${tag} ready: no horizontal scroll`, await noOverflow(page));
        const small = await smallText(page, "[data-testid=link-chip]"); note(`${tag} ready: all chip text 14 px or more`, small.length === 0, small.join(" | "));
        const lc = await lowContrast(page, "[data-testid=link-chip]"); note(`${tag} ready: chip text contrast 4.5:1 or more`, lc.length === 0, lc.join(" | "));
        const inside = await chip.evaluate((el) => { const r = el.getBoundingClientRect(), f = el.closest("form").getBoundingClientRect(); return r.left >= f.left - 1 && r.right <= f.right + 1; });
        note(`${tag} ready: the chip sits inside the composer card`, inside);
        await page.waitForTimeout(900);   // the quote follows the attached text
        const quote = bodies.filter((b) => b.path.endsWith("/videos/quote")).pop();
        note(`${tag} request: the quote carries web_address and the same document id`, !!quote && quote.body.web_address === LINK && quote.body.documents?.[0]?.id === DOC_ID && quote.body.documents[0].role === "reference", JSON.stringify(quote?.body ?? {}).slice(0, 160));
        note(`${tag} request: the page itself was never requested by the browser`, calls.every((c) => !/harbourcourier/.test(c)), calls.filter((c) => /harbourcourier/.test(c)).join(","));
        await shot(page, "after_ready");
        // keyboard: the remove button is reachable and focus returns to the box
        await chip.locator("button").focus();
        const ring = await chip.locator("button").evaluate((el) => getComputedStyle(el).outlineStyle !== "none" || getComputedStyle(el).boxShadow !== "none");
        await page.keyboard.press("Enter");
        await page.waitForTimeout(200);
        note(`${tag} remove: the chip is gone, the words stay, focus is back in the box`, (await page.locator("[data-testid=link-chip]").count()) === 0 && (await page.inputValue("#create-text")).startsWith("A one-minute video") && (await page.evaluate(() => document.activeElement?.id)) === "create-text", `focus ring ${ring}`);
        await shot(page, "after_removed");
        note(`${tag} after: no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} after crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
      await ctx.close();
    }
    // ---- a page we cannot use: the reason in plain words, in the chip
    {
      const { ctx, page, errors } = await open(browser, { width, height, scheme, answer: "blocked" });
      try {
        await paste(page, LINK);
        await page.waitForSelector("[data-testid=link-chip][data-state=error]", { timeout: 5000 });
        const chip = page.locator("[data-testid=link-chip]");
        const txt = (await chip.innerText()).replace(/\s+/g, " ");
        note(`${tag} blocked: plain reason, "Nothing was charged", no retry, no dialog`, /behind a subscription or blocks automated readers/.test(txt) && /Nothing was charged/.test(txt) && (await chip.locator("button").count()) === 1 && (await page.locator("[role=dialog]").count()) === 0, txt.slice(0, 140));
        note(`${tag} blocked: announced to a screen reader`, (await chip.locator("[role=alert]").count()) === 1);
        const lc = await lowContrast(page, "[data-testid=link-chip]"); note(`${tag} blocked: text contrast 4.5:1 or more`, lc.length === 0, lc.join(" | "));
        note(`${tag} blocked: no horizontal scroll`, await noOverflow(page));
        await shot(page, "after_blocked");
        note(`${tag} blocked: no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} blocked crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
      await ctx.close();
    }
  }
}
// ---- once: a slow site offers "Try again"; a long page says what its pages cost; Spanish
{
  const { ctx, page } = await open(browser, { width: 390, height: 844, answer: "timeout" });
  try {
    await paste(page, LINK);
    await page.waitForSelector("[data-testid=link-chip][data-state=error]", { timeout: 5000 });
    const chip = page.locator("[data-testid=link-chip]");
    note("slow site: the reason and a Try again button of 44 pt", /took too long/.test(await chip.innerText()) && (await chip.locator("button", { hasText: "Try again" }).evaluate((el) => el.getBoundingClientRect().height)) >= 44);
    await page.screenshot({ path: path.join(OUT, "after_timeout_390x844_light.png") });
  } catch (e) { note("slow site crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
{
  const { ctx, page } = await open(browser, { width: 390, height: 844, answer: "long", scheme: "dark" });
  try {
    await paste(page, LINK);
    await page.waitForSelector("[data-testid=link-chip][data-state=ready]", { timeout: 5000 });
    const chip = page.locator("[data-testid=link-chip]");
    const txt = (await chip.innerText()).replace(/\s+/g, " ");
    const lines = await chip.locator(".link-chip-title").evaluate((el) => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)));
    note("long page: the cost of its pages is said; a long title is cut to two lines", /Long page: 21 pages, 2 credits/.test(txt) && lines <= 2 && (await noOverflow(page)), `${lines} lines`);
    await page.screenshot({ path: path.join(OUT, "after_long_page_390x844_dark.png") });
  } catch (e) { note("long page crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
for (const answer of ["ready", "blocked"]) {
  const { ctx, page } = await open(browser, { width: 390, height: 844, locale: "es-ES", answer });
  try {
    await paste(page, LINK);
    await page.waitForSelector(`[data-testid=link-chip][data-state=${answer === "ready" ? "ready" : "error"}]`, { timeout: 5000 });
    const txt = (await page.locator("[data-testid=link-chip]").innerText()).replace(/\s+/g, " ");
    note(`Spanish ${answer}: the chip speaks Spanish`, answer === "ready" ? /Usar esta página/.test(txt) && /307 palabras/.test(txt) : /detrás de una suscripción/.test(txt) && /No se cobró nada|no se cobr/i.test(txt), txt.slice(0, 120));
    note(`Spanish ${answer}: no horizontal scroll`, await noOverflow(page));
    await page.screenshot({ path: path.join(OUT, `after_${answer}_es_390x844_light.png`) });
  } catch (e) { note(`Spanish ${answer} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} passed, ${failed.length} failed`);
process.exit(failed.length ? 1 : 0);
