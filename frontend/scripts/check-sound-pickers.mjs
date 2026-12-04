// R476 / R477 (docs/VOICE_MUSIC_PICKER.md): real-browser check of the Voice row and the Mood row in the Video settings sheet, and of two polish fixes (the hint's "Got it"
// on a phone, the focus mark of a blocked link). Before (a server without the pickers: the sheet as it was) and after; phone 390 and desktop 1440, light and dark; Spanish;
// large text; keyboard; a sample playing, a sample that cannot be played, and a sample that still plays after the connection drops.
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with invented data (nothing leaves this machine, no model, no speech, USD 0). The
// samples are the static files the app ships (public/previews/). System Chrome.
//   usage: node scripts/check-sound-pickers.mjs   (env: BASE=http://localhost:4351  OUT=<dir for the screenshots>  PLAYWRIGHT_DIR=<dir that holds node_modules/playwright>)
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
const BASE = process.env.BASE || "http://localhost:4351";
const OUT = process.env.OUT || "scratchpad/sound_pickers";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
fs.mkdirSync(OUT, { recursive: true });

const MAN = JSON.parse(fs.readFileSync(path.join(HERE, "../public/previews/manifest.json"), "utf8"));
const REGION = { en: { "en-US": "United States", "en-GB": "United Kingdom", "es-US": "Latin America", "es-ES": "Spain", "fr-FR": "France", "fr-CA": "Canada", "de-DE": "Germany", "de-AT": "Austria", "it-IT": "Italy", "pt-BR": "Brazil", "nl-BE": "Belgium", "nl-NL": "Netherlands", "pl-PL": "Poland" },
  es: { "en-US": "Estados Unidos", "en-GB": "Reino Unido", "es-US": "Latinoamérica", "es-ES": "España", "fr-FR": "Francia", "fr-CA": "Canadá", "de-DE": "Alemania", "de-AT": "Austria", "it-IT": "Italia", "pt-BR": "Brasil", "nl-BE": "Bélgica", "nl-NL": "Países Bajos", "pl-PL": "Polonia" } };
const MOOD = { en: { auto: "Any", calm: "Calm", warm: "Warm", upbeat: "Upbeat", inspiring: "Inspiring", dramatic: "Dramatic", modern: "Modern" }, es: { auto: "Cualquiera", calm: "Tranquila", warm: "Cálida", upbeat: "Alegre", inspiring: "Inspiradora", dramatic: "Dramática", modern: "Moderna" } };
// the server's answer (backend/lambdas/common/sound_choice.py `capabilities`), rebuilt from the bundled manifest
const soundCaps = (loc) => ({
  voice: { chosen_for_you: true, options: [], title: loc === "es" ? "Voz" : "Voice", param: "voice", default: "auto", auto_label: loc === "es" ? "Elegida por nosotros" : "Chosen for you",
    by_language: Object.fromEntries(Object.entries(MAN.voices).map(([lang, vs]) => [lang, vs.map((v) => ({ id: v.id, name: v.id, gender: v.gender, locale: v.locale, label: `${loc === "es" ? (v.gender === "female" ? "Mujer" : "Hombre") : (v.gender === "female" ? "Woman" : "Man")} · ${REGION[loc][v.locale]}`, preview: v.preview }))])) },
  music: { param: "music", default: "auto", title: loc === "es" ? "Música" : "Music", options: [{ id: "auto", label: "Auto" }, { id: "off", label: "Off" }],
    moods: { param: "music_mood", default: "auto", title: loc === "es" ? "Ambiente" : "Mood", options: ["auto", ...MAN.moods].map((m) => ({ id: m, label: MOOD[loc][m] })) },
    tracks: { param: "music_track", default: "auto", title: loc === "es" ? "Pista" : "Track", options: MAN.tracks } },
});
const OLD_SOUND = { voice: { chosen_for_you: true, options: [], title: "Voice", note: "Chosen for you to fit the video" }, music: { param: "music", default: "auto", title: "Music", options: [{ id: "auto", label: "Auto" }, { id: "off", label: "Off" }] } };

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }, { id: "fr", label: "Français" }, { id: "fi", label: "Suomi" }],
  lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: false,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" },
  deck: { max_mb: 50, max_slides: 60, formats: ["pptx", "pdf"] }, documents: { formats: ["docx", "txt", "md", "rtf", "pdf"], max_mb: 20, max_pages: 200, max_chars: 300000 },
  web_address: { max_mb: 2, min_words: 80, max_chars: 300000, per_day: 40, types: ["html", "text"] }, prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "pro", name: "Pro", limits: { max_seconds: 300, resolutions: ["720p", "1080p"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };

async function open(browser, { width, height, scheme = "light", locale = "en-US", pickers = true, coach = false, failPreview = null, fontScale = 1 }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 2, reducedMotion: "reduce", hasTouch: width < 700 });
  await ctx.addInitScript(([tok, seen]) => { try { localStorage.setItem("vmk_auth_tokens", tok); if (seen) localStorage.setItem("vmk_v2_coach", "1"); } catch { /* none */ } }, [TOKENS, !coach]);
  const bodies = [], previews = [];
  const loc = locale.startsWith("es") ? "es" : "en";
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") {
      if (u.pathname.startsWith("/previews/")) { previews.push(u.pathname); if (failPreview && u.pathname.includes(failPreview)) return route.abort("failed"); }
      return route.continue();
    }
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b, status = 200) => route.fulfill({ status, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const q = u.pathname;
    let body = null;
    try { body = JSON.parse(route.request().postData() || "null"); } catch { /* not json */ }
    if (body) bodies.push({ path: q, body });
    const CONSENT = { version: 1, consented: true, consent: { at: "2026-12-01T10:00:00Z" }, providers: [] };   // the AI consent was given earlier on this account: Create goes straight on
    if (q.endsWith("/ai-consent")) return json(CONSENT);
    if (q.endsWith("/videos/generate")) return json({ video_id: "v-invented-1", status: "STARTED_PROCESSING" });
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, ...(pickers ? soundCaps(loc) : OLD_SOUND), plan: WALLET.plan, free: WALLET.free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET);
    if (q.endsWith("/decks") && m === "POST" && body?.format === "web") return json({ code: "web_blocked", message: "x" }, 422);
    if (q.endsWith("/videos/quote")) return json({ credits: 10, balance: 120, enough: true, minutes: 1, lines: [], credits_lines: [] });
    if (/\/videos$/.test(q)) return json({ videos: [] });
    return json({});
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(BASE + "/new");
  await page.addStyleTag({ content: `.consent-note { display: none !important; }${fontScale !== 1 ? ` html { font-size: ${fontScale * 100}% !important; }` : ""}` });
  await page.waitForSelector("#create-text");
  await page.waitForFunction(() => !document.querySelector(".caps-line.is-loading"), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(700);
  return { ctx, page, errors, bodies, previews };
}
async function openSheet(page) {
  await page.click("[data-testid=summary-chip]");
  await page.waitForSelector("[data-testid=settings-sheet]");
  await page.evaluate(() => document.querySelector("#vs-sec-sound")?.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(250);
}
const toSound = (page, block = "start") => page.evaluate((b) => document.querySelector("#vs-sec-sound")?.scrollIntoView({ block: b }), block);

const results = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && [...document.querySelectorAll(".vs-body, .sp-list, .sp-body")].every((e) => e.scrollWidth <= e.clientWidth + 1));
const smallTargets = (page, sel) => page.evaluate((s) => [...document.querySelectorAll(s)].map((el) => { const r = el.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5 ? `${el.className.toString().slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}` : null; }).filter(Boolean), sel);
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
      const el = n.parentElement; if (!el.getClientRects().length) continue;
      const fg = rgba(getComputedStyle(el).color), bg = bgOf(el);
      const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (ratio < 4.5) bad.push(`${el.className || el.tagName} ${ratio.toFixed(2)}`);
    }
  }
  return bad;
}, sel);
// where the rows of the Sound section sit, measured from the section's own top (the sheet may be scrolled differently)
const layoutOf = (page) => page.evaluate(() => { const top = document.querySelector("#vs-sec-sound").getBoundingClientRect().top; const box = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y - top), Math.round(r.width), Math.round(r.height)].join(","); }; return { language: box("#vs-lang"), voice: box("[data-testid=voice-row]"), music: box("[data-testid=music-row]") }; });
const overflowing = (page) => page.evaluate(() => [...document.querySelectorAll("[data-testid=settings-sheet] *")].filter((e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== "visible").map((e) => `${e.tagName}.${String(e.className).slice(0, 24)} ${e.scrollWidth}>${e.clientWidth}`).slice(0, 5).join(" | ") + (document.documentElement.scrollWidth > window.innerWidth + 1 ? " | page" : ""));
const rectOf = (page, sel) => page.evaluate((s) => { const el = document.querySelector(s); if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; }, sel);

const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
const SIZES = [["390x844", 390, 844], ["1440x900", 1440, 900]];
for (const scheme of ["light", "dark"]) {
  for (const [size, width, height] of SIZES) {
    const tag = `${size}_${scheme}`;
    const shot = async (page, name) => { await page.waitForTimeout(180); await page.screenshot({ path: path.join(OUT, `${name}_${tag}.png`) }); };
    let before = null;
    // ---- before: a server without the pickers. The Sound section is what it always was
    {
      const { ctx, page, errors } = await open(browser, { width, height, scheme, pickers: false });
      try {
        await openSheet(page);
        const txt = (await page.locator("#vs-sec-sound").innerText()).replace(/\s+/g, " ");
        note(`${tag} before: Voice is the plain line "Chosen for you", Music Auto / Off, no Mood row`, /Voice Chosen for you/.test(txt) && /Auto/.test(txt) && (await page.locator("[data-testid=mood-row]").count()) === 0 && (await page.locator(".sp-head").count()) === 0, txt.slice(0, 90));
        before = await layoutOf(page);
        await shot(page, "before_sound");
        note(`${tag} before: no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} before crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
      await ctx.close();
    }
    // ---- after: closed, then the voice list, then the mood and its tracks
    {
      const { ctx, page, errors, bodies, previews } = await open(browser, { width, height, scheme });
      try {
        await page.fill("#create-text", "How do tides work? A one-minute video for the school newsletter.");
        await openSheet(page);
        const after = await layoutOf(page);
        note(`${tag} closed: nothing above moved (language, voice row and music row sit where they sat; the voice row has the same height)`, !!before && JSON.stringify(before) === JSON.stringify(after), JSON.stringify({ before, after }).slice(0, 200));
        note(`${tag} closed: two rows that open (Voice, Mood), both collapsed, no list, still one dialog`, (await page.locator(".sp-head[aria-expanded=false]").count()) === 2 && (await page.locator(".sp-list").count()) === 0 && (await page.locator("[role=dialog]").count()) === 1);
        note(`${tag} closed: no sample was fetched before a list was opened`, previews.length === 0, previews.join(","));
        await shot(page, "after_closed");

        // the voice list, with the keyboard
        await page.focus("#vs-lang"); await page.keyboard.press("Tab");   // with the keyboard: the row after the language menu
        const onRow = await page.evaluate(() => document.activeElement?.getAttribute("data-testid") === "voice-head");
        const ring = onRow && await page.evaluate(() => { const cs = getComputedStyle(document.activeElement); return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2; });
        await page.keyboard.press("Enter");
        await page.waitForSelector("[data-testid=voice-list]");
        note(`${tag} voice: Enter opens the row in place (aria-expanded, a visible focus ring on the row, no new dialog)`, ring && (await page.getAttribute("[data-testid=voice-head]", "aria-expanded")) === "true" && (await page.locator("[role=dialog]").count()) === 1);
        const names = await page.locator("[data-testid=voice-list] .sp-name").allInnerTexts();
        note(`${tag} voice: "Chosen for you" first and selected, then the three English voices`, names.join("|") === "Chosen for you|Ruth|Matthew|Amy" && (await page.getAttribute("[data-testid=voice-list] [data-pick=auto]", "aria-checked")) === "true", names.join("|"));
        await page.waitForTimeout(500);
        note(`${tag} voice: opening the list fetched its three samples once (they then play from memory)`, previews.filter((p) => p.startsWith("/previews/voice/en/")).length === 3 && previews.every((p) => p.startsWith("/previews/voice/en/")), previews.join(","));
        await page.keyboard.press("Tab");   // the chosen item of the group
        await page.keyboard.press("ArrowDown"); await page.keyboard.press("ArrowDown");
        await page.keyboard.press("Space");
        note(`${tag} voice: arrow keys move, Space chooses (Matthew); the closed value follows`, (await page.getAttribute("[data-testid=voice-list] [data-pick=Matthew]", "aria-checked")) === "true" && /Matthew/.test(await page.locator("[data-testid=voice-head]").innerText()));
        const small = await smallTargets(page, "[data-testid=voice-row] button"); note(`${tag} voice: every target is 44 pt or more`, small.length === 0, small.join(" | "));
        // a sample plays; another one stops it
        await page.click("[data-play=Ruth]");
        await page.waitForSelector("[data-play=Ruth][data-status=playing]", { timeout: 4000 });
        const audible = await page.evaluate(() => new Promise((res) => setTimeout(() => res(true), 300)));
        note(`${tag} voice: the sample plays (the button becomes Stop, pressed, named)`, audible && (await page.getAttribute("[data-play=Ruth]", "aria-pressed")) === "true" && (await page.getAttribute("[data-play=Ruth]", "aria-label")) === "Stop the sample of Ruth");
        await shot(page, "after_voice_open");
        await page.click("[data-play=Amy]");
        await page.waitForSelector("[data-play=Amy][data-status=playing]", { timeout: 4000 });
        note(`${tag} voice: starting another sample stops the first (one at a time)`, (await page.getAttribute("[data-play=Ruth]", "data-status")) === "idle");
        await page.click("[data-play=Amy]");
        note(`${tag} voice: the same button stops it`, (await page.getAttribute("[data-play=Amy]", "data-status")) === "idle");
        // offline after the list was opened: the sample still plays
        await ctx.setOffline(true);
        await page.click("[data-play=Matthew]");
        const offlineOk = await page.waitForSelector("[data-play=Matthew][data-status=playing]", { timeout: 4000 }).then(() => true).catch(() => false);
        note(`${tag} voice: with the connection gone the sample still plays (kept in memory when the list opened)`, offlineOk);
        await page.click("[data-play=Matthew]").catch(() => {});
        await ctx.setOffline(false);
        const lc = await lowContrast(page, "[data-testid=voice-row]"); note(`${tag} voice: text contrast 4.5:1 or more`, lc.length === 0, lc.join(" | "));
        const st = await smallText(page, "[data-testid=voice-row]"); note(`${tag} voice: all text 14 px or more`, st.length === 0, st.join(" | "));
        note(`${tag} voice: no horizontal scroll`, await noOverflow(page));

        // the mood row
        await page.click("[data-testid=voice-head]");   // close the voices
        note(`${tag} voice: closing the row removes the list and keeps the choice`, (await page.locator("[data-testid=voice-list]").count()) === 0 && /Matthew/.test(await page.locator("[data-testid=voice-head]").innerText()));
        await page.click("[data-testid=mood-head]");
        await page.waitForSelector("[data-testid=mood-list]");
        note(`${tag} mood: seven moods, Any selected, no track list yet`, (await page.locator("[data-mood]").count()) === 7 && (await page.getAttribute("[data-mood=auto]", "aria-checked")) === "true" && (await page.locator("[data-kind=track]").count()) === 0);
        await page.click("[data-mood=warm]");
        await page.waitForSelector("[data-kind=track]");
        const tracks = await page.locator("[data-testid=mood-list] .sp-name").allInnerTexts();
        note(`${tag} mood: Warm shows its tracks, "Chosen for you" first (${tracks.length - 1} tracks)`, tracks[0] === "Chosen for you" && tracks.length === 8 && tracks.includes("Jazz cafe"), tracks.join("|").slice(0, 120));
        await page.click("[data-pick=jazz-cafe]");
        note(`${tag} mood: choosing a track; the closed value reads "Warm · Jazz cafe"`, /Warm · Jazz cafe/.test(await page.locator("[data-testid=mood-head]").innerText()));
        await page.click("[data-play=jazz-cafe]");
        await page.waitForSelector("[data-play=jazz-cafe][data-status=playing]", { timeout: 4000 });
        note(`${tag} mood: a track sample plays`, true);
        await page.evaluate(() => document.querySelector("[data-testid=mood-row]")?.scrollIntoView({ block: "start" }));
        await shot(page, "after_mood_open");
        await page.click("[data-play=jazz-cafe]");
        const smallM = await smallTargets(page, "[data-testid=mood-row] button"); note(`${tag} mood: every target is 44 pt or more`, smallM.length === 0, smallM.join(" | "));
        const lcM = await lowContrast(page, "[data-testid=mood-row]"); note(`${tag} mood: text contrast 4.5:1 or more`, lcM.length === 0, lcM.join(" | "));
        note(`${tag} mood: no horizontal scroll`, await noOverflow(page));
        // Music Off hides the mood row; Auto brings it back with the choice
        await page.click("[data-testid=music-row] [role=radio]:nth-child(2)");
        const hidden = (await page.locator("[data-testid=mood-row]").count()) === 0;
        await page.click("[data-testid=music-row] [role=radio]:nth-child(1)");
        note(`${tag} mood: Music Off hides the row, Auto brings it back with the choice kept`, hidden && /Warm · Jazz cafe/.test(await page.locator("[data-testid=mood-head]").innerText()));
        // Done: the summary counts both, and the price request carries the three fields
        await page.keyboard.press("Escape");
        await page.waitForTimeout(600);
        const chip = (await page.locator("[data-testid=summary-chip]").innerText()).replace(/\s+/g, " ");
        note(`${tag} summary: the chip says 2 changed (voice, music)`, /2 changed/.test(chip), chip);
        await page.click("button.compose-go");
        let sent = null;
        for (let i = 0; i < 48 && !sent; i++) {   // the first Create on a device asks for the AI consent once; then the credits card counts down (or "Start now")
          await page.waitForTimeout(250);
          sent = bodies.find((b) => b.path.endsWith("/videos/generate")) ?? null;
          if (sent) break;
          for (const label of [/Agree and continue/, /Start now/]) await page.locator("button", { hasText: label }).first().click({ timeout: 150 }).catch(() => {});
          if (i === 8) await page.click("button.compose-go", { timeout: 300 }).catch(() => {});
        }
        note(`${tag} request: Create sends voice, music_mood and music_track (and no music: off)`, !!sent && sent.body.voice === "Matthew" && sent.body.music_mood === "warm" && sent.body.music_track === "jazz-cafe" && sent.body.music === undefined, JSON.stringify({ v: sent?.body?.voice, m: sent?.body?.music_mood, t: sent?.body?.music_track, paths: sent ? "" : [...new Set(bodies.map((b) => b.path.split("/").pop()))].join(",") }));
        note(`${tag} after: no page errors`, errors.length === 0, errors.join("|"));
      } catch (e) { note(`${tag} after crashed`, false, String(e).split("\n")[0].slice(0, 240)); }
      await ctx.close();
    }
  }
}

// ---- once each ---------------------------------------------------------------------------------------------------------------------------------
// a sample that cannot be loaded: the row says so, quietly, and nothing breaks
{
  const { ctx, page, errors } = await open(browser, { width: 390, height: 844, failPreview: "/voice/en/Amy.mp3" });
  try {
    await openSheet(page);
    await page.click("[data-testid=voice-head]"); await page.waitForSelector("[data-testid=voice-list]"); await page.waitForTimeout(400);
    await page.click("[data-play=Amy]");
    await page.waitForSelector("[data-play=Amy][data-status=error]", { timeout: 5000 });
    const line = await page.locator("[data-testid=voice-line]").innerText();
    note("error: a sample that cannot be played says so in the line under the list (a polite live region), the other samples still work", /could not be played/.test(line) && (await page.getAttribute("[data-testid=voice-line]", "aria-live")) === "polite" && errors.length === 0, line);
    await page.screenshot({ path: path.join(OUT, "after_sample_error_390x844_light.png") });
    await page.click("[data-play=Ruth]");
    await page.waitForSelector("[data-play=Ruth][data-status=playing]", { timeout: 4000 });
    note("error: after it, another sample plays and the line goes back to the hint", /Voices for videos in English/.test(await page.locator("[data-testid=voice-line]").innerText()));
  } catch (e) { note("error state crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
// Spanish, dark, with the Spanish voices; the narration language chosen in the form changes the list; Finnish has no picker
{
  const { ctx, page } = await open(browser, { width: 390, height: 844, scheme: "dark", locale: "es-ES" });
  try {
    await openSheet(page);
    await page.click("[data-testid=voice-head]"); await page.waitForSelector("[data-testid=voice-list]");
    const txt = (await page.locator("[data-testid=voice-row]").innerText()).replace(/\s+/g, " ");
    note("Spanish: the Spanish voices, every string translated", /Voz/.test(txt) && /Elegida por nosotros/.test(txt) && /Lupe/.test(txt) && /Mujer · Latinoamérica/.test(txt) && /Hombre · España/.test(txt) && /Voces para videos en Español/.test(txt) && !/Chosen|Voice|sample/.test(txt), txt.slice(0, 160));
    note("Spanish: the sample button is named in Spanish", (await page.getAttribute("[data-play=Lupe]", "aria-label")) === "Escuchar una muestra de Lupe");
    await page.click("[data-pick=Sergio]");
    await page.click("[data-testid=mood-head]"); await page.click("[data-mood=calm]");
    await page.evaluate(() => document.querySelector("#vs-sec-sound")?.scrollIntoView({ block: "start" }));
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(OUT, "after_es_open_390x844_dark.png") });
    note("Spanish: no horizontal scroll with both rows open", await noOverflow(page));
    await page.selectOption("#vs-lang", "fr");
    await page.waitForTimeout(150);
    const fr = await page.locator("[data-testid=voice-list] .sp-name").allInnerTexts();
    note("language: choosing French in the form lists the French voices and forgets the Spanish one", fr.join("|") === "Elegida por nosotros|Ambre|Florian|Gabrielle" && (await page.getAttribute("[data-testid=voice-list] [data-pick=auto]", "aria-checked")) === "true" && /Voces para videos en Français\.$/.test((await page.locator("[data-testid=voice-line]").innerText()).trim()), fr.join("|"));
    await page.selectOption("#vs-lang", "fi");
    await page.waitForTimeout(150);
    note("language: Finnish has one voice, so the row is the plain line again (no button, no list)", (await page.locator("[data-testid=voice-head]").count()) === 0 && /Voz\s+Elegida por nosotros/.test(await page.locator("[data-testid=voice-row]").innerText()));
  } catch (e) { note("Spanish crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
// large text (200 %): rows wrap, nothing is cut, no horizontal scroll
{
  const { ctx, page } = await open(browser, { width: 390, height: 844, fontScale: 2 });
  try {
    await openSheet(page);
    await page.click("[data-testid=voice-head]"); await page.waitForSelector("[data-testid=voice-list]");
    await page.click("[data-testid=mood-head]"); await page.click("[data-mood=upbeat]");
    await page.evaluate(() => document.querySelector("[data-testid=voice-row]")?.scrollIntoView({ block: "start" }));
    await page.waitForTimeout(200);
    const cut = await page.evaluate(() => [...document.querySelectorAll(".sp-name, .sp-sub, .sp-head-value, .sp-line")].filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1).length);
    note("large text (200 %): no horizontal scroll and no text cut off", (await noOverflow(page)) && cut === 0, `cut ${cut} ${await overflowing(page)}`);
    await page.screenshot({ path: path.join(OUT, "after_large_text_390x844_light.png") });
  } catch (e) { note("large text crashed", false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
// polish (b): the hint above the summary chip on a phone: "Got it" stays on one line. Before = the same page with the earlier rule put back.
for (const [name, locale] of [["en", "en-US"], ["es", "es-ES"]]) {
  const { ctx, page } = await open(browser, { width: 390, height: 844, coach: true, locale });
  try {
    await page.waitForSelector("[data-testid=coach]");
    const lines = () => page.evaluate(() => { const b = document.querySelector("[data-testid=coach] button"); const r = document.createRange(); r.selectNodeContents(b); return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size; });
    const now = await lines(), box = await rectOf(page, "[data-testid=coach] button");
    const st = await page.addStyleTag({ content: ".v2-coach > span { flex: initial !important; min-width: auto !important; } .v2-coach button { flex: initial !important; white-space: normal !important; }" });
    const was = await lines();
    if (name === "en") await page.locator("[data-testid=coach]").screenshot({ path: path.join(OUT, "polish_coach_before_390x844_light.png") });
    await st.evaluate((el) => el.remove());
    await page.waitForTimeout(100);
    if (name === "en") await page.locator("[data-testid=coach]").screenshot({ path: path.join(OUT, "polish_coach_after_390x844_light.png") });
    note(`hint (${name}): the dismiss button is on one line and 44 pt high (it was on ${was} line${was > 1 ? "s" : ""} with the earlier rule)`, now === 1 && box.h >= 44 && (await noOverflow(page)), `now ${now} line, ${box.w}x${box.h}`);
  } catch (e) { note(`hint ${name} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
// polish (a): a blocked link. The card gets the focus by code (so a screen reader lands on the reason); it shows a hairline, not the heavy ring. The buttons keep the ring.
for (const scheme of ["light", "dark"]) {
  const { ctx, page } = await open(browser, { width: 390, height: 844, scheme });
  try {
    await page.focus("#create-text");
    await page.keyboard.press("Tab"); await page.keyboard.press("Shift+Tab");   // the keyboard is the last thing used, as after a paste with the keys
    await page.evaluate((t) => { const el = document.querySelector("#create-text"); el.focus(); const dt = new DataTransfer(); dt.setData("text/plain", t); el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true })); }, "https://harbourcourier.example.org/news/2026/street-trees-plan");
    await page.waitForSelector("[data-testid=link-chip][data-state=error]", { timeout: 5000 });
    await page.waitForTimeout(200);
    const got = await page.evaluate(() => { const el = document.querySelector(".link-chip-row"); const cs = getComputedStyle(el); return { focused: document.activeElement === el, visible: el.matches(":focus-visible"), width: parseFloat(cs.outlineWidth), style: cs.outlineStyle }; });
    const st = await page.addStyleTag({ content: ".link-chip-row:focus-visible { outline: 3px solid var(--focus) !important; outline-offset: 2px !important; }" });
    await page.locator("[data-testid=link-chip]").screenshot({ path: path.join(OUT, `polish_link_blocked_before_390x844_${scheme}.png`) });
    await st.evaluate((el) => el.remove());
    await page.waitForTimeout(100);
    await page.locator("[data-testid=link-chip]").screenshot({ path: path.join(OUT, `polish_link_blocked_after_390x844_${scheme}.png`) });
    note(`blocked link (${scheme}): the card holds the focus and shows at most a 1 px hairline (it was a 3 px ring)`, got.focused && (!got.visible || got.width <= 1.01), JSON.stringify(got));
    await page.keyboard.press("Tab");
    const btn = await page.evaluate(() => { const cs = getComputedStyle(document.activeElement); return { tag: document.activeElement.tagName, w: parseFloat(cs.outlineWidth), s: cs.outlineStyle }; });
    note(`blocked link (${scheme}): the next Tab is the remove button, with the app's usual 3 px ring`, btn.tag === "BUTTON" && btn.w >= 3 && btn.s !== "none", JSON.stringify(btn));
  } catch (e) { note(`blocked link ${scheme} crashed`, false, String(e).split("\n")[0].slice(0, 200)); }
  await ctx.close();
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
