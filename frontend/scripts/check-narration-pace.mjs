// AI flow slice 8 (docs/NARRATION_PACE.md): real-browser check of "No narration" (the last item of the Voice list) and the Pace row under Voice in the Video settings sheet,
// and of the slice 7 polish (the script card's line when a text is too long to use as written). Before (a server with the knobs off: the sheet as it was) and after;
// phone 390 and desktop 1440, light and dark, English and Spanish. The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with invented data
// (nothing leaves this machine, no model, no speech, USD 0). The Astro dev toolbar (a dev-server overlay, never in a build) is hidden. System Chrome.
//   usage: node scripts/check-narration-pace.mjs   (env: BASE=http://localhost:4361  OUT=<dir>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const req = createRequire(import.meta.url);
const pwPaths = [process.env.PLAYWRIGHT_DIR, "/Users/chleiva/code/incident-command-agent"].filter(Boolean);
let chromium;
for (const p of [null, ...pwPaths]) { try { ({ chromium } = p ? createRequire(path.join(p, "x.js"))("playwright") : req("playwright")); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright not found: set PLAYWRIGHT_DIR"); process.exit(2); }

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.BASE || "http://localhost:4361";
const OUT = process.env.OUT || "scratchpad/narration_pace";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const MAN = JSON.parse(fs.readFileSync(path.join(HERE, "../public/previews/manifest.json"), "utf8"));
const FX = JSON.parse(fs.readFileSync(path.join(HERE, "../src/lib/understood.fixture.json"), "utf8"));
const T = {
  en: { voice: "Voice", auto: "Chosen for you", woman: "Woman", man: "Man", none: "No narration", noneNote: "Music, pictures and captions", pace: "Pace", slower: "Slower", normal: "Normal", faster: "Faster", us: "United States", gb: "United Kingdom" },
  es: { voice: "Voz", auto: "Elegida por nosotros", woman: "Mujer", man: "Hombre", none: "Sin narración", noneNote: "Música, imágenes y subtítulos", pace: "Ritmo", slower: "Más lento", normal: "Normal", faster: "Más rápido", us: "Estados Unidos", gb: "Reino Unido" },
};
const REG = { "en-US": { en: "United States", es: "Estados Unidos" }, "en-GB": { en: "United Kingdom", es: "Reino Unido" }, "es-US": { en: "Latin America", es: "Latinoamérica" }, "es-ES": { en: "Spain", es: "España" } };
const MOODS = { en: { auto: "Any", calm: "Calm", warm: "Warm", upbeat: "Upbeat", inspiring: "Inspiring", dramatic: "Dramatic", modern: "Modern", title: "Mood" },
  es: { auto: "Cualquiera", calm: "Tranquila", warm: "Cálida", upbeat: "Alegre", inspiring: "Inspiradora", dramatic: "Dramática", modern: "Moderna", title: "Ambiente" } };
// the server's answer (backend/lambdas/common/sound_choice.py `capabilities`), with or without the two knobs of slice 8
const soundCaps = (loc, knobs) => ({
  voice: { chosen_for_you: true, options: [], title: T[loc].voice, param: "voice", default: "auto", auto_label: T[loc].auto,
    by_language: Object.fromEntries(Object.entries(MAN.voices).map(([lang, vs]) => [lang, vs.map((v) => ({ id: v.id, name: v.id, gender: v.gender, locale: v.locale, label: `${v.gender === "female" ? T[loc].woman : T[loc].man} · ${(REG[v.locale] || REG["en-US"])[loc]}`, preview: v.preview }))])),
    ...(knobs ? { no_narration: { id: "none", label: T[loc].none, note: T[loc].noneNote },
                  pace: { param: "pace", default: "normal", title: T[loc].pace, options: ["slower", "normal", "faster"].map((id) => ({ id, label: T[loc][id] })) } } : {}) },
  music: { param: "music", default: "auto", title: loc === "es" ? "Música" : "Music", options: [{ id: "auto", label: "Auto" }, { id: "off", label: "Off" }],
    moods: { param: "music_mood", default: "auto", title: MOODS[loc].title, options: ["auto", ...MAN.moods].map((m) => ({ id: m, label: MOODS[loc][m] })) }, tracks: { param: "music_track", default: "auto", title: "Track", options: MAN.tracks } },
});
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: true,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" }, prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 720, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };
const CREDITS = (n) => ({ credits: n, base_credits: n, balance: 120, enough: true, unlimited: false, price_token: "t", price_token_expires_at: "2099-01-01T00:00:00Z", lines: [], minutes: 1 });

async function open(browser, { width, height, scheme, locale, knobs, scenario = null }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 2, reducedMotion: "reduce", hasTouch: width < 700 });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); localStorage.setItem("vmk_v2_coach", "1"); } catch { /* none */ } }, [TOKENS]);
  const loc = locale.startsWith("es") ? "es" : "en";
  const bodies = [];
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (process.env.DEBUG && u.hostname !== "localhost") console.log("REQ", m, u.pathname);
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
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, ...soundCaps(loc, knobs), plan: WALLET.plan, free: WALLET.free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET);
    if (q.endsWith("/videos/quote")) return json({ credits: 3, balance: 120, enough: true, minutes: 1, lines: [], credits_lines: [] });
    if (q.endsWith("/videos/brief")) { const fx = FX.understood[scenario || "none"]?.[loc] ?? { understood: [] }; return json({ status: "ok", brief: {}, credits: { ...CREDITS(3), ...(fx.script_mode ? { script_mode: fx.script_mode } : {}) }, understood: fx.understood }); }
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + "/new");
  await page.addStyleTag({ content: ".consent-note { display: none !important; } astro-dev-toolbar { display: none !important; }" });
  await page.waitForSelector("#create-text");
  await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(600);
  return { ctx, page, errors, bodies };
}
async function openSheet(page) {
  await page.click("[data-testid=summary-chip]");
  await page.waitForSelector("[data-testid=settings-sheet]");
  await page.evaluate(() => document.querySelector("#vs-sec-sound")?.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(250);
}
const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && [...document.querySelectorAll(".vs-body, .sp-list, .sp-body, .vm-seg")].every((e) => e.scrollWidth <= e.clientWidth + 1));
const smallTargets = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].map((el) => { const r = el.getBoundingClientRect(); return r.height < 43.5 ? `${el.className.toString().slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}` : null; }).filter(Boolean), sel);

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
for (const scheme of ["light", "dark"]) for (const [size, width, height] of [["390x844", 390, 844], ["1440x900", 1440, 900]]) for (const locale of ["en-US", "es-ES"]) {
  const loc = locale.slice(0, 2), tag = `${size}_${scheme}_${loc}`;
  if (ONLY && !tag.includes(ONLY)) continue;
  const shot = async (page, name) => { await page.waitForTimeout(150); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.png`) }); };
  // ---- before: the knobs off. The Voice list and the Sound section are what they were
  {
    const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, knobs: false });
    try {
      await openSheet(page);
      await page.click("[data-testid=voice-head]"); await page.waitForSelector("[data-testid=voice-list]");
      note(`${tag} before: no 'No narration', no Pace row`, (await page.locator("[data-pick=none]").count()) === 0 && (await page.locator("[data-testid=pace-row]").count()) === 0);
      await shot(page, "np_before_voice_open");
      note(`${tag} before: no page errors`, errors.length === 0, errors.join("|"));
    } catch (e) { note(`${tag} before crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
    await ctx.close();
  }
  // ---- after: the knobs on
  {
    const { ctx, page, errors, bodies } = await open(browser, { width, height, scheme, locale, knobs: true });
    try {
      await page.fill("#create-text", loc === "es" ? "Cómo funcionan las mareas, para el boletín escolar." : "How do tides work? A one-minute video for the school newsletter.");
      await openSheet(page);
      const order = await page.evaluate(() => ["voice-head", "pace-row", "music-row"].map((t) => document.querySelector(`[data-testid=${t}]`)?.getBoundingClientRect().top ?? -1));
      note(`${tag} after: Pace sits under Voice and above Music`, order.every((y) => y >= 0) && order[0] < order[1] && order[1] < order[2], order.join(","));
      const segs = await page.locator("[data-testid=pace-row] [role=radio]").allInnerTexts();
      note(`${tag} after: Pace has three steps, Normal chosen`, segs.join("|") === [T[loc].slower, T[loc].normal, T[loc].faster].join("|") && (await page.getAttribute(`[data-testid=pace-row] [role=radio]:nth-child(2)`, "aria-checked")) === "true", segs.join("|"));
      const hs = await page.evaluate(() => ["pace-row", "music-row"].map((t) => Math.round(document.querySelector(`[data-testid=${t}] .vm-seg-item`).getBoundingClientRect().height)));
      note(`${tag} after: Pace steps are the same control and height as Music Auto / Off (the sheet's segmented style)`, hs[0] === hs[1], hs.join(" vs "));
      await shot(page, "np_after_closed");
      await page.click("[data-testid=voice-head]"); await page.waitForSelector("[data-testid=voice-list]");
      const names = await page.locator("[data-testid=voice-list] .sp-name").allInnerTexts();
      note(`${tag} after: 'No narration' is the LAST voice item`, names[names.length - 1] === T[loc].none && names.length === 5, names.join("|"));
      note(`${tag} after: no horizontal overflow`, await noOverflow(page));
      await shot(page, "np_after_voice_open");
      await page.click("[data-testid=pace-row] [role=radio]:nth-child(1)");
      note(`${tag} after: choosing Slower marks it`, (await page.getAttribute("[data-testid=pace-row] [role=radio]:nth-child(1)", "aria-checked")) === "true");
      await page.click("[data-pick=none]");
      await page.waitForTimeout(150);
      note(`${tag} after: No narration chosen: the row says it, Pace hides (nothing to pace), the line under the list says the captions stay`, (await page.locator("[data-testid=pace-row]").count()) === 0 && (await page.locator("[data-testid=voice-head]").innerText()).includes(T[loc].none) && /subt|Caption/i.test(await page.locator("[data-testid=voice-line]").innerText()));
      await shot(page, "np_after_none_chosen");
      // the request carries voice: none and no pace
      await page.keyboard.press("Escape"); await page.waitForTimeout(300);
      await page.click("button.compose-go").catch(() => {});
      await page.waitForTimeout(900);
      const brief = bodies.filter((b) => b.path.endsWith("/videos/brief")).pop();
      if (brief) note(`${tag} after: the review request says voice none and no pace`, brief.body?.options?.voice === "none" && !("pace" in (brief.body?.options ?? {})), JSON.stringify(brief.body?.options ?? {}).slice(0, 160));
      note(`${tag} after: no page errors`, errors.length === 0, errors.join("|"));
    } catch (e) { note(`${tag} after crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
    await ctx.close();
  }
  // ---- slice 7 polish: the script card when the text is too long (one way on)
  if (size === "390x844" || scheme === "light") {
    const { ctx, page, errors } = await open(browser, { width, height, scheme, locale, knobs: true, scenario: "script_too_long" });
    try {
      await page.fill("#create-text", FX.understood.script_ask[loc].prompt);
      await page.waitForTimeout(300);
      await page.click("button.compose-go").catch(() => {});
      await page.waitForSelector("[data-testid=credit-confirm]", { timeout: 8000 }).catch(async (e) => { await page.screenshot({ path: path.join(OUT, `debug_${tag}.png`) }); throw e; });
      const sub = await page.locator("[data-testid=cc-sub]").innerText();
      note(`${tag} script card: the line says the one way on`, sub === (loc === "es" ? "Acorta tu texto o haz un video sobre él" : "Shorten your text, or make a video about it"), sub);
      await page.locator("[data-testid=credit-confirm]").scrollIntoViewIfNeeded();
      await shot(page, "np_script_too_long");
      note(`${tag} script card: no page errors`, errors.length === 0, errors.join("|"));
    } catch (e) { note(`${tag} script card crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
    await ctx.close();
  }
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
