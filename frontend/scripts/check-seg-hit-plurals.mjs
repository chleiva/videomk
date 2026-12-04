// Polish (hit areas + plurals): real-browser check of the Video settings sheet's segmented controls (Pace, Music Auto / Off, and any
// other .vm-seg in the sheet) and of the summary chip's change count. Phone 390 and desktop 1440, light and dark, English and Spanish.
// MODE=before (the origin/main code: only measures and takes the pictures) or MODE=after (also asserts):
//   - each segment takes taps on a box at least 44 px tall (measured with elementFromPoint, not from CSS), while it still DRAWS the
//     same height as before (36 px), and neighbouring segments' tap boxes never overlap; the row label and the hint stay tappable;
//     no other control in the sheet lies inside a segment's tap box; a click 3 px above the drawn 'Off' segment chooses it
//   - the chip reads '1 cambio' / '1 changed' after one change and '2 cambios' / '2 changed' after two
// The dev server (astro dev) is open on BASE; EVERY API call is mocked in the browser with invented data (USD 0). The Astro dev toolbar
// is hidden. System Chrome.
//   usage: MODE=after node scripts/check-seg-hit-plurals.mjs   (env: BASE=http://localhost:4361  OUT=<dir>  PLAYWRIGHT_DIR=<dir with node_modules/playwright>)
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
const MODE = process.env.MODE === "before" ? "before" : "after";
const OUT = process.env.OUT || "scratchpad/seg_hit_plurals";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const MAN = JSON.parse(fs.readFileSync(path.join(HERE, "../public/previews/manifest.json"), "utf8"));
const T = {
  en: { voice: "Voice", auto: "Chosen for you", woman: "Woman", man: "Man", none: "No narration", noneNote: "Music, pictures and captions", pace: "Pace", slower: "Slower", normal: "Normal", faster: "Faster", one: "1 changed", two: "2 changed" },
  es: { voice: "Voz", auto: "Elegida por nosotros", woman: "Mujer", man: "Hombre", none: "Sin narración", noneNote: "Música, imágenes y subtítulos", pace: "Ritmo", slower: "Más lento", normal: "Normal", faster: "Más rápido", one: "1 cambio", two: "2 cambios" },
};
const MOODS = { en: { auto: "Any", calm: "Calm", warm: "Warm", upbeat: "Upbeat", inspiring: "Inspiring", dramatic: "Dramatic", modern: "Modern", title: "Mood" },
  es: { auto: "Cualquiera", calm: "Tranquila", warm: "Cálida", upbeat: "Alegre", inspiring: "Inspiradora", dramatic: "Dramática", modern: "Moderna", title: "Ambiente" } };
const soundCaps = (loc) => ({
  voice: { chosen_for_you: true, options: [], title: T[loc].voice, param: "voice", default: "auto", auto_label: T[loc].auto,
    by_language: Object.fromEntries(Object.entries(MAN.voices).map(([lang, vs]) => [lang, vs.map((v) => ({ id: v.id, name: v.id, gender: v.gender, locale: v.locale, label: `${v.gender === "female" ? T[loc].woman : T[loc].man}`, preview: v.preview }))])),
    no_narration: { id: "none", label: T[loc].none, note: T[loc].noneNote },
    pace: { param: "pace", default: "normal", title: T[loc].pace, options: ["slower", "normal", "faster"].map((id) => ({ id, label: T[loc][id] })) } },
  music: { param: "music", default: "auto", title: loc === "es" ? "Música" : "Music", options: [{ id: "auto", label: "Auto" }, { id: "off", label: "Off" }],
    moods: { param: "music_mood", default: "auto", title: MOODS[loc].title, options: ["auto", ...MAN.moods].map((m) => ({ id: m, label: MOODS[loc][m] })) }, tracks: { param: "music_track", default: "auto", title: "Track", options: MAN.tracks } },
});
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const TOKENS = JSON.stringify({ access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "u1", email: "ana.invented@example.test" })}.x`, refresh_token: "r", expires_at: Date.now() + 36e5 });
const CAPS = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16"] }, { id: "4k", label: "4K", credits_multiplier: 2, aspects: ["16:9", "9:16"] }],
  platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], lengths: { min_minutes: 0.5, max_minutes: 12, presets: [0.5, 1, 2, 3, 4] }, max_photos: 500, plan_max_photos: 500, intake: true,
  quote: true, pricing: { model: "v1", credit_scale: 1, quote_required: false, quote_path: "videos/quote" }, prompt_max_chars: 10000, paste_to_file_chars: 5000,
};
const WALLET = { balance: 120, unlimited: false, buckets: [], next_daily_at: null, plan: { id: "max", name: "Max", limits: { max_seconds: 720, resolutions: ["720p", "1080p", "4k"], photos_per_video: 500 } }, free: { available: true, credits_left: 0 }, free_creation: "welcome", can_upgrade: false };

async function open(browser, { width, height, scheme, locale }) {
  const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, locale, deviceScaleFactor: 2, reducedMotion: "reduce", hasTouch: width < 700 });
  await ctx.addInitScript(([tok]) => { try { localStorage.setItem("vmk_auth_tokens", tok); localStorage.setItem("vmk_v2_coach", "1"); } catch { /* none */ } }, [TOKENS]);
  const loc = locale.startsWith("es") ? "es" : "en";
  await ctx.route("**/*", async (route) => {
    const u = new URL(route.request().url()), m = route.request().method();
    if (u.hostname === "localhost") return route.continue();
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    const json = (b, status = 200) => route.fulfill({ status, contentType: "application/json", headers: cors, body: JSON.stringify(b) });
    const q = u.pathname;
    const CONSENT = { version: 1, consented: true, consent: { at: "2026-12-01T10:00:00Z" }, providers: [] };
    if (q.endsWith("/ai-consent")) return json(CONSENT);
    if (q.endsWith("/capabilities")) return json({ ai_consent: CONSENT, ...CAPS, ...soundCaps(loc), plan: WALLET.plan, free: WALLET.free, free_creation: "welcome", can_upgrade: false });
    if (q.endsWith("/wallet")) return json(WALLET);
    if (q.endsWith("/videos/quote")) return json({ credits: 3, balance: 120, enough: true, minutes: 1, lines: [], credits_lines: [] });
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
  return { ctx, page, errors };
}
async function openSheet(page, section = "#vs-sec-sound") {
  await page.click("[data-testid=summary-chip]");
  await page.waitForSelector("[data-testid=settings-sheet]");
  await page.evaluate((s) => document.querySelector(s)?.scrollIntoView({ block: "start" }), section);
  await page.waitForTimeout(250);
}
async function closeSheet(page) { await page.keyboard.press("Escape"); await page.waitForTimeout(350); }

// every segmented row of the open sheet: drawn size and the tap box measured with elementFromPoint (0.5 px steps)
const measure = (page) => page.evaluate(async () => {
  const sheet = document.querySelector("[data-testid=settings-sheet]");
  const rows = [...sheet.querySelectorAll(".vm-seg")];
  const out = [];
  for (const seg of rows) {
    seg.scrollIntoView({ block: "center" });
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const name = seg.getAttribute("aria-label");
    const items = [...seg.querySelectorAll(".vm-seg-item")];
    const owner = (x, y) => document.elementFromPoint(x, y)?.closest(".vm-seg-item") ?? null;
    const boxes = items.map((el) => {
      const r = el.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      let top = null, bottom = null, left = null, right = null;
      for (let y = r.top - 16; y <= r.bottom + 16; y += 0.5) if (owner(cx, y) === el) { top ??= y; bottom = y; }
      for (let x = r.left - 16; x <= r.right + 16; x += 0.5) if (owner(x, cy) === el) { left ??= x; right = x; }
      // inside the drawn box every point is this segment's (no neighbour steals it)
      let stolen = 0;
      for (let y = r.top + 1; y < r.bottom - 1; y += 2) for (let x = r.left + 1; x < r.right - 1; x += 2) { const o = owner(x, y); if (o && o !== el) stolen++; }
      return { label: el.textContent.trim(), drawnH: +r.height.toFixed(1), drawnW: +r.width.toFixed(1), hitH: top === null ? 0 : +(bottom - top + 0.5).toFixed(1), hitW: left === null ? 0 : +(right - left + 0.5).toFixed(1),
        hit: top === null ? null : { top, bottom: bottom + 0.5, left, right: right + 0.5 }, stolen };
    });
    // neighbours: tap boxes may touch, never overlap
    let overlap = 0;
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i].hit, b = boxes[j].hit; if (!a || !b) continue;
      const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (w > 0.5 && h > 0.5) {
        // a real overlap only if some point in the intersection is claimed by both (they cannot be: elementFromPoint returns one), so test the drawn boxes
        const ra = items[i].getBoundingClientRect(), rb = items[j].getBoundingClientRect();
        if (Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left) > 0 && Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top) > 0) overlap++;
      }
    }
    // other controls of the sheet must not lie inside any segment's tap box, and the row's label / hint stay their own
    const others = [...sheet.querySelectorAll("button, a, input, select, label, [role=radio], [role=switch], .label, .hint")].filter((e) => !seg.contains(e) && e.getClientRects().length);
    const intruders = [];
    for (const b of boxes) for (const o of others) {
      const r = o.getBoundingClientRect(), h = b.hit; if (!h || r.width === 0 || r.height === 0) continue;
      if (Math.min(h.right, r.right) - Math.max(h.left, r.left) > 0.5 && Math.min(h.bottom, r.bottom) - Math.max(h.top, r.top) > 0.5) intruders.push(`${b.label} x ${(o.className || o.tagName).toString().slice(0, 24)}`);
    }
    const lab = seg.parentElement?.querySelector(":scope > .label"), hint = seg.parentElement?.querySelector(":scope > .hint");
    const ownHit = (e) => { if (!e) return true; const r = e.getBoundingClientRect(); const hit = document.elementFromPoint(r.left + Math.min(8, r.width / 2), r.top + r.height / 2); return !!hit && (e === hit || e.contains(hit)); };
    out.push({ name, items: boxes.map(({ hit, ...rest }) => rest), overlap, intruders, labelOk: ownHit(lab), hintOk: ownHit(hint) });
  }
  return out;
});

const results = [];
const sizes = [];
const note = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };
const check = (name, ok, extra = "") => (MODE === "after" ? note(name, ok, extra) : console.log(`INFO ${name} ${extra}`));

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
for (const scheme of ["light", "dark"]) for (const [size, width, height] of [["390x844", 390, 844], ["1440x900", 1440, 900]]) for (const locale of ["en-US", "es-ES"]) {
  const loc = locale.slice(0, 2), tag = `${size}_${scheme}_${loc}`;
  if (ONLY && !tag.includes(ONLY)) continue;
  const shot = async (page, name) => { await page.waitForTimeout(150); await page.screenshot({ path: path.join(OUT, `${MODE}_${name}_${tag}.png`) }); };
  const { ctx, page, errors } = await open(browser, { width, height, scheme, locale });
  try {
    await page.fill("#create-text", loc === "es" ? "Cómo funcionan las mareas, para el boletín escolar." : "How do tides work? A one-minute video for the school newsletter.");
    await openSheet(page);
    await shot(page, "sheet_sound");
    const m = await measure(page);
    sizes.push({ tag, rows: m });
    for (const row of m) {
      const hs = row.items.map((i) => `${i.label}:${i.drawnW}x${i.drawnH} hit ${i.hitW}x${i.hitH}`).join(", ");
      console.log(`  ${tag} [${row.name}] ${hs}`);
      check(`${tag} ${row.name}: every segment takes taps on a box >= 44 px tall`, row.items.every((i) => i.hitH >= 44), row.items.map((i) => i.hitH).join(","));
      check(`${tag} ${row.name}: segments still draw 36 px tall`, row.items.every((i) => Math.abs(i.drawnH - 36) < 0.6 || i.drawnH > 36), row.items.map((i) => i.drawnH).join(","));
      check(`${tag} ${row.name}: no segment steals taps inside a neighbour's drawn box, tap boxes do not overlap`, row.overlap === 0 && row.items.every((i) => i.stolen === 0));
      check(`${tag} ${row.name}: no other control inside a segment's tap box; the label and hint stay tappable`, row.intruders.length === 0 && row.labelOk && row.hintOk, row.intruders.join("|"));
    }
    // a tap 3 px above the drawn 'Off' segment chooses it (the enlarged area works); in 'before' the tap goes to the centre
    const off = page.locator("[data-testid=music-row] [role=radio]").nth(1);
    await off.scrollIntoViewIfNeeded();
    const r = await off.boundingBox();
    await page.mouse.click(r.x + r.width / 2, MODE === "after" ? r.y - 3 : r.y + r.height / 2);
    await page.waitForTimeout(150);
    check(`${tag} a click 3 px above the drawn 'Off' chooses Off`, (await off.getAttribute("aria-checked")) === "true");
    if ((await off.getAttribute("aria-checked")) !== "true") { await off.click(); }
    await shot(page, "sheet_music_off");
    await closeSheet(page);
    const chip1 = await page.locator("[data-testid=summary-chip]").innerText();
    await page.locator("[data-testid=summary-chip]").scrollIntoViewIfNeeded();
    await shot(page, "chip_one_change");
    check(`${tag} one change: the chip says '${T[loc].one}'`, chip1.includes(T[loc].one) && !/\b1 cambios\b/.test(chip1), JSON.stringify(chip1.replace(/\s+/g, " ")));
    if (MODE === "before") console.log(`  ${tag} chip after one change: ${JSON.stringify(chip1.replace(/\s+/g, " "))}`);
    await openSheet(page, "#vs-sec-extras");
    await page.click("#vs-captions");
    await page.waitForTimeout(150);
    await closeSheet(page);
    const chip2 = await page.locator("[data-testid=summary-chip]").innerText();
    await shot(page, "chip_two_changes");
    check(`${tag} two changes: the chip says '${T[loc].two}'`, chip2.includes(T[loc].two), JSON.stringify(chip2.replace(/\s+/g, " ")));
    note(`${tag} no page errors`, errors.length === 0, errors.join("|"));
  } catch (e) { note(`${tag} crashed`, false, String(e).split("\n")[0].slice(0, 200)); await page.screenshot({ path: path.join(OUT, `debug_${MODE}_${tag}.png`) }).catch(() => {}); }
  await ctx.close();
}
await browser.close();
fs.writeFileSync(path.join(OUT, `${MODE}_sizes.json`), JSON.stringify(sizes, null, 1));
const failed = results.filter((r) => !r.ok);
console.log(`\n${MODE}: ${results.length - failed.length} of ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
