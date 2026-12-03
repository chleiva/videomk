// R443 (copy updated in R445: "the app is coming soon" while no store is live, "Get the app" when one is): real-browser check of the screens a FREE account meets on the web (docs/WEB_FREE_LOCK_R443.md): the locked Create screen, the empty Videos page, the plans page and the rail's credit card.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with invented data (nothing leaves this machine, USD 0). System Chrome, no browser download.
//   usage: node scripts/check-web-locked.mjs   (env: BASE=http://localhost:4333  OUT=<dir for the screenshots>  TAG=nostores|stores  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
//   TAG says which build the dev server is: "nostores" (no PUBLIC_*_STORE_URL: today on production) or "stores" (both set, badge artwork present: the state after the apps are published).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* try the next place */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const BASE = process.env.BASE || "http://localhost:4333";
const TAG = process.env.TAG || "nostores";
const OUT = process.env.OUT || "scratchpad/web_apps_coming_r445";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const DEC10 = Date.UTC(2026, 11, 10, 12) / 1000;
const svg = (id) => `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${id.length * 53 % 360},55%,70%)"/><stop offset="1" stop-color="hsl(${(id.length * 53 + 60) % 360},45%,38%)"/></linearGradient></defs><rect width="320" height="180" fill="url(#g)"/></svg>`;
const PLANS = [
  { id: "free", name: "Free", rank: 0, limits: { max_seconds: 60, resolutions: ["720p", "1080p"], credits_per_month: 0 } },
  { id: "pro", name: "Pro", rank: 1, limits: { max_seconds: 300, resolutions: ["720p", "1080p"], credits_per_month: 300 }, price_usd: { monthly: 20, yearly: 200 }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", rank: 2, limits: { max_seconds: 720, resolutions: ["720p", "1080p", "2160p"], credits_per_month: 2000 }, price_usd: { monthly: 100, yearly: 1000 }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Spanish" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: false,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" },
};
const ACCOUNTS = {
  free_app_only: { balance: 0, unlimited: false, buckets: [], next_daily_at: DEC10, next_free_credits: 30, plan: { id: "free", name: "Free", limits: { max_seconds: 60 }, plans: [{ id: "free", name: "Free" }, { id: "pro", name: "Pro" }, { id: "max", name: "Max" }] }, free: { available: false, reason: "app_only", message: "Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan.", credits_left: 0 }, free_creation: "welcome", can_upgrade: false },
  free_30: { balance: 30, unlimited: false, buckets: [{ kind: "signup", remaining: 30, expires_at: null }], next_daily_at: DEC10, next_free_credits: 30, plan: { id: "free", name: "Free", limits: { max_seconds: 60 } }, free: { available: false, reason: "app_only", credits_left: 30 }, free_creation: "welcome", can_upgrade: false },
  pro: { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false },
};

async function open(browser, { width, height, scheme = "light", locale = "en-US", account = "free_app_only", purchases = { web: false, apple: false, google: false }, path: p0 = "/new" }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 1, reducedMotion: "reduce" });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); } catch { /* none */ } }, [TOKENS]);
  const calls = [];
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    calls.push(`${m} ${u.hostname}${u.pathname}`);
    if (u.hostname === "t.example.test") return route.fulfill({ status: 200, contentType: "image/svg+xml", body: svg(u.pathname.split("/").pop()) });
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b) => route.fulfill({ status: 200, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const q = u.pathname;
    if (q.endsWith("/capabilities")) return json({ ...CAPS, plan: ACCOUNTS[account].plan, free: ACCOUNTS[account].free, free_creation: ACCOUNTS[account].free_creation, can_upgrade: false });
    if (q.endsWith("/wallet")) return json(ACCOUNTS[account]);
    if (q.endsWith("/plan") && !q.includes("/videos/")) return json({ plan: { ...ACCOUNTS[account].plan, state: "active" }, plans: PLANS, free_creation: "welcome", can_upgrade: false, purchases });
    if (q.endsWith("/gallery")) return json({ videos: ["forest", "city", "tips"].map((id, i) => ({ id, title: ["How a forest breathes", "A city at night", "Three focus tips"][i], aspect: i === 2 ? "9:16" : "16:9", seconds: 20 + i * 8, video_url: "https://cdn.example.test/" + id + ".mp4", poster_url: `https://t.example.test/${id}.svg` })) });
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + p0);
  await page.addStyleTag({ content: ".consent-note { display: none !important; }" });   // the first-visit consent toast sits over the page; it is not what is tested
  return { ctx, page, errors, calls };
}

const SOON = "The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there.";
const SOON_ES = "La app de VideoMK llegará pronto a la App Store y a Google Play. Los videos gratis y los planes de pago estarán disponibles allí.";
const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
// every piece of visible text inside `sel` is at least 14 px
const smallText = (page, sel) => page.evaluate((s) => {
  const root = document.querySelector(s); if (!root) return ["missing"];
  const bad = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement, cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || !el.getClientRects().length) continue;
    if (parseFloat(cs.fontSize) < 13.99) bad.push(`${el.tagName}.${el.className} ${cs.fontSize}: ${n.textContent.trim().slice(0, 30)}`);
  }
  return bad;
}, sel);
const inView = (page, sel) => page.locator(sel).first().evaluate((el) => { const r = el.getBoundingClientRect(); return r.top >= 0 && r.bottom <= window.innerHeight + 1 && r.left >= 0 && r.right <= window.innerWidth + 1; });

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    const tag = `${TAG}_${size}_${scheme}`;
    // ---- locked Create
    {
      const { ctx, page, errors, calls } = await open(browser, { width, height, scheme });
      try {
        await page.waitForSelector(".lock-card");
        await page.waitForSelector(".show-tile", { timeout: 4000 }).catch(() => {});
        await page.waitForTimeout(250);
        const txt = await page.locator("main").innerText();
        note(`${tag} create: headline, why, credits line`, (TAG === "nostores" ? /Free videos will be made in the app/.test(txt) && txt.includes(SOON) && !/sign in with the same account|on your phone/i.test(txt) : /Get the VideoMK app/.test(txt) && /free accounts create in the app/.test(txt) && !/coming soon/i.test(txt)) && /You have 0 credits now\. You get 30 free credits on December 10\./.test(txt), "");
        note(`${tag} create: See plans goes to /wallet/plans`, (await page.locator('[data-act="plans"]').getAttribute("href")) === "/wallet/plans");
        note(`${tag} create: no form, no textarea (never a silent lock)`, (await page.locator("textarea, form").count()) === 0);
        note(`${tag} create: no checkout anywhere on the page`, (await page.locator("main button:not([aria-label]), main input, a[href*='stripe'], a[href*='checkout']").count()) === 0 && !/checkout|subscribe|buy now/i.test(txt));
        note(`${tag} create: no horizontal scroll`, await noOverflow(page));
        const small = await smallText(page, ".page.compose"); note(`${tag} create: all text 14 px or more`, small.length === 0, small.slice(0, 3).join(" | "));
        const stores = await page.locator("[data-store]").count();
        if (TAG === "nostores") {
          note(`${tag} create: no store badge, no QR, no link to a store; the coming-soon sentence`, stores === 0 && (await page.locator(".getapp-qr, .getapp, img[src*='badges'], a[href*='apps.apple.com'], a[href*='play.google.com']").count()) === 0 && txt.includes(SOON));
        } else {
          note(`${tag} create: both badges, App Store first`, stores === 2 && (await page.locator("[data-store]").first().getAttribute("data-store")) === "app-store");
          const qrVisible = await page.locator(".getapp-qr").first().isVisible();
          note(`${tag} create: QR ${width >= 768 ? "visible on wide screens" : "hidden on phones"}`, qrVisible === (width >= 768));
          if (qrVisible) await page.locator(".getapp-qr .qr").screenshot({ path: path.join(OUT, `qr_${tag}.png`) });   // decoded by check-qr.py --png (OpenCV): the drawn code, as the browser shows it, must say the site's address
          const badgeH =await page.locator(".store-badge img").first().evaluate((el) => el.getBoundingClientRect().height);
          note(`${tag} create: badge at least 40 px tall (${Math.round(badgeH)})`, badgeH >= 40);
        }
        note(`${tag} create: See plans is in the first screen`, await inView(page, '[data-act="plans"]'));
        note(`${tag} create: only the mocked API was called`, calls.every((c) => /backend\.videomk\.com|t\.example\.test|cdn\.example\.test|login\.videomk\.com/.test(c)), calls.slice(0, 2).join(","));
        note(`${tag} create: no page errors`, errors.length === 0, errors.join("|"));
        await page.screenshot({ path: path.join(OUT, `create_${tag}.png`), fullPage: size === "390x844" });
        if (TAG === "nostores") {   // the sidebar chip (wide screens)
          if (width >= 1000) {
            const chip = page.locator("[data-credits]");
            await chip.waitFor({ state: "visible", timeout: 4000 });
            const chipTxt = (await chip.innerText()).replace(/\s+/g, " ").trim();
            note(`${tag} chip: two lines "0 credits" / "30 free on Dec 10 · See plans"`, /^0 credits 30 free on Dec 10 · See plans$/.test(chipTxt), chipTxt);
            note(`${tag} chip: links to the plans page`, (await chip.getAttribute("href")) === "/wallet/plans");
            await chip.screenshot({ path: path.join(OUT, `chip_${tag}.png`) });
          }
        }
      } catch (e) { note(`${tag} create crashed`, false, String(e).split("\n")[0].slice(0, 160)); }
      await ctx.close();
    }
    // ---- Videos empty state
    {
      const { ctx, page, errors } = await open(browser, { width, height, scheme, path: "/generations" });
      try {
        await page.waitForSelector(".lock-empty", { timeout: 6000 });
        const txt = await page.locator("main").innerText();
        note(`${tag} videos: the app guidance instead of Make my first video`, (TAG === "nostores" ? /Free videos will be made in the app/.test(txt) && txt.includes(SOON) : /Get the VideoMK app/.test(txt) && (await page.locator(".lock-empty [data-store]").count()) === 2) && !/Make my first video/.test(txt) && (await page.locator('main a[href="/new"].btn').count()) === 0);
        note(`${tag} videos: See plans`, (await page.locator('.lock-empty [data-act="plans"]').getAttribute("href")) === "/wallet/plans");
        note(`${tag} videos: no horizontal scroll`, await noOverflow(page));
        note(`${tag} videos: no page errors`, errors.length === 0, errors.join("|"));
        await page.screenshot({ path: path.join(OUT, `videos_${tag}.png`) });
      } catch (e) { note(`${tag} videos crashed`, false, String(e).split("\n")[0].slice(0, 160)); }
      await ctx.close();
    }
    // ---- plans page (nothing on sale)
    {
      const { ctx, page, errors } = await open(browser, { width, height, scheme, path: "/wallet/plans" });
      try {
        await page.waitForSelector(".plan-cards", { timeout: 6000 });
        const txt = await page.locator("main").innerText();
        note(`${tag} plans: the honest state for the app (${TAG})`, TAG === "nostores"
          ? /Plans will be available in the app when it launches/.test(txt) && txt.includes(SOON) && /Nothing is on sale yet/.test(txt) && !/on the web/i.test(txt) && (await page.locator(".plan-state [data-store]").count()) === 0
          : /Plans will open in the app/.test(txt) && /Get the VideoMK app/.test(txt) && (await page.locator(".plan-state [data-store]").count()) === 2);
        note(`${tag} plans: See plans leads here; back link only, nothing to buy`, (await page.locator(".plans a[href]").evaluateAll((as) => as.map((a) => a.getAttribute("href")).filter((h) => !/^\/wallet$|apps\.apple\.com|play\.google\.com/.test(h)))).length === 0);
        note(`${tag} plans: Free, Pro, Max with the server's numbers`, /Free/.test(txt) && /300 credits a month/.test(txt) && /2000 credits a month/.test(txt) && /\$20\.00 a month/.test(txt) && /\$100\.00 a month/.test(txt), "");
        const controls = await page.locator(".plans button, .plans input, .plans form").evaluateAll((els) => els.map((e) => e.outerHTML.slice(0, 80)));
        note(`${tag} plans: no checkout (no button, input or form)`, controls.length === 0 && !/checkout|subscribe here|continue to payment/i.test(txt), controls.join(" | "));
        note(`${tag} plans: no horizontal scroll`, await noOverflow(page));
        const small = await smallText(page, "main"); note(`${tag} plans: all text 14 px or more`, small.length === 0, small.slice(0, 3).join(" | "));
        note(`${tag} plans: no page errors`, errors.length === 0, errors.join("|"));
        await page.screenshot({ path: path.join(OUT, `plans_${tag}.png`), fullPage: true });
      } catch (e) { note(`${tag} plans crashed`, false, String(e).split("\n")[0].slice(0, 160)); }
      await ctx.close();
    }
  }
}

if (TAG === "nostores") {
  // Spanish, a phone and a desktop
  for (const [size, width, height] of SIZES) {
    const { ctx, page } = await open(browser, { width, height, locale: "es-ES" });
    try {
      await page.waitForSelector(".lock-card");
      await page.waitForTimeout(300);
      const txt = await page.locator("main").innerText();
      note(`es_${size} create: Spanish headline, why and credits`, /Los videos gratis se harán en la app/.test(txt) && txt.includes(SOON_ES) && /Ahora tienes 0 créditos\. Recibes 30 créditos gratis el 10 de diciembre\./.test(txt), "");
      note(`es_${size} create: Spanish See plans`, /Ver planes/.test(txt));
      await page.screenshot({ path: path.join(OUT, `create_es_${size}.png`), fullPage: size === "390x844" });
    } catch (e) { note(`es_${size} crashed`, false, String(e).split("\n")[0].slice(0, 160)); }
    await ctx.close();
  }
  // a free account whose 30 welcome credits cannot be spent on the web is locked too (the form would only be refused)
  {
    const { ctx, page } = await open(browser, { width: 390, height: 844, account: "free_30" });
    try {
      await page.waitForSelector(".lock-card");
      const txt = await page.locator("main").innerText();
      note("free account with 30 credits: locked, says so", /You have 30 credits now\./.test(txt) && (await page.locator("textarea").count()) === 0);
    } catch (e) { note("free_30 crashed", false, String(e).split("\n")[0].slice(0, 160)); }
    await ctx.close();
  }
  // a paid account still gets the form, and the empty Videos page keeps its button
  {
    const { ctx, page } = await open(browser, { width: 1440, height: 900, account: "pro" });
    try {
      await page.waitForSelector("textarea#create-text");
      note("paid account: Create shows the form, no lock", (await page.locator(".lock-card").count()) === 0);
      await page.goto(BASE + "/generations");
      await page.waitForSelector('main a[href="/new"].btn', { timeout: 6000 });
      note("paid account: Videos empty state keeps Make my first video", /Make my first video/.test(await page.locator("main").innerText()));
      const chip = (await page.locator("[data-credits]").innerText()).replace(/\s+/g, " ").trim();
      note("paid account: rail card unchanged", /^120 credits/.test(chip), chip);
    } catch (e) { note("paid crashed", false, String(e).split("\n")[0].slice(0, 160)); }
    await ctx.close();
  }
  // purchases open on the web: the plans page is the checkout page
  {
    const { ctx, page } = await open(browser, { width: 1440, height: 900, path: "/wallet/plans", purchases: { web: true, apple: false, google: false, api_base: "https://pay.example.test" } });
    try {
      await page.waitForTimeout(1500);
      const txt = await page.locator("main").innerText();
      note("web purchases on: plans page offers the checkout and says so", /You can subscribe here on the web\./.test(txt) && /Pro/.test(txt), "");
    } catch (e) { note("web-on crashed", false, String(e).split("\n")[0].slice(0, 160)); }
    await ctx.close();
  }
}
await browser.close();
const bad = results.filter((r) => !r.ok);
console.log(`${results.length - bad.length}/${results.length} checks passed`);
process.exit(bad.length ? 1 : 0);
