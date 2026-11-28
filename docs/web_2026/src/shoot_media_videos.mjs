// Screenshots of My media with VIDEOS (R185) against a MOCKED API: node shoot_media_videos.mjs <outdir> [only-substring]
// Needs the built app served on BASE (astro preview, default http://127.0.0.1:4399). Nothing here talks to AWS.
import fs from "fs";
import path from "path";
import { BASE, IMG, SIZES, chromium, mk, mp4s, setup, tokens } from "./media_videos_mock.mjs";
const OUT = process.argv[2] || "shots", ONLY = process.argv[3] || "";
fs.mkdirSync(OUT, { recursive: true });
const J = (name, combos, extra = {}) => ({ name, combos, ...extra });
const MAIN = [["d1440", "light", "en"], ["d1440", "dark", "en"], ["p390", "light", "en"], ["p390", "dark", "en"]];
const ES = [["d1440", "light", "es"], ["p390", "light", "es"]];
const photosOnly = mk(30, 0);
const jobs = [
  J("all", [...MAIN, ["p320", "light", "en"], ["t820", "light", "en"]]),
  J("all_es", ES),
  J("filter_videos", MAIN, { actions: [{ click: "[data-kind=video]" }, { wait: 700 }] }),
  J("filter_videos_es", ES, { actions: [{ click: "[data-kind=video]" }, { wait: 700 }] }),
  J("filter_photos", [["d1440", "light", "en"], ["p390", "dark", "en"]], { actions: [{ click: "[data-kind=photo]" }, { wait: 700 }] }),
  J("empty_videos", [["d1440", "light", "en"], ["p390", "light", "en"], ["p390", "dark", "es"]], { s: { items: photosOnly }, actions: [{ click: "[data-kind=video]" }, { wait: 700 }] }),
  J("empty_videos_full", [["p390", "light", "en"]], { s: { items: photosOnly, full: true, canUpgrade: true }, actions: [{ click: "[data-kind=video]" }, { wait: 700 }] }),
  J("empty_videos_paused", [["d1440", "light", "en"]], { s: { items: photosOnly, paused: true }, actions: [{ click: "[data-kind=video]" }, { wait: 700 }] }),
  J("empty_all", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { items: [] } }),
  J("search_all", [["d1440", "light", "en"], ["p390", "light", "en"]], { actions: [{ type: ["input[type=search]", "cat on the sofa"] }, { wait: 1000 }] }),
  J("search_videos", [["d1440", "light", "en"]], { actions: [{ click: "[data-kind=video]" }, { type: ["input[type=search]", "cat on the sofa"] }, { wait: 1000 }] }),
  J("search_photos_none", [["p390", "light", "en"]], { actions: [{ click: "[data-kind=photo]" }, { type: ["input[type=search]", "cat on the sofa"] }, { wait: 1000 }] }),
  J("add_menu", [["d1440", "light", "en"], ["p390", "dark", "en"], ["p390", "light", "es"]], { actions: [{ click: "button[aria-label=Add], button[aria-label=Añadir]" }, { wait: 300 }] }),
  J("add_menu_full", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { full: true, canUpgrade: true }, actions: [{ click: "button[aria-label=Add]" }, { wait: 300 }] }),
  J("add_paused", [["d1440", "light", "en"]], { s: { paused: true } }),
  J("hover_preview", [["d1440", "light", "en"]], { actions: [{ click: "[data-kind=video]" }, { wait: 500 }, { hover: ".mtile:nth-child(2)" }, { wait: 2200 }] }),
  J("keyboard_focus", [["d1440", "light", "en"], ["p390", "dark", "en"]], { actions: [{ focus: "[data-kind=video]" }, { key: "Tab" }, { wait: 300 }] }),
  J("viewer_video", [["d1440", "light", "en"], ["d1440", "dark", "en"], ["p390", "light", "en"], ["p390", "dark", "en"]], { actions: [{ click: "[data-kind=video]" }, { wait: 500 }, { click: ".mtile:nth-child(1) .mtile-btn" }, { wait: 1200 }, { click: ".vlines-btn" }, { wait: 300 }] }),
  J("viewer_video_es", ES, { actions: [{ click: "[data-kind=video]" }, { wait: 500 }, { click: ".mtile:nth-child(1) .mtile-btn" }, { wait: 1200 }, { click: ".vlines-btn" }, { wait: 300 }] }),
  J("viewer_photo", [["d1440", "light", "en"]], { actions: [{ click: "[data-kind=photo]" }, { wait: 500 }, { click: ".mtile:nth-child(3) .mtile-btn" }, { wait: 900 }] }),
  J("selected_mixed", [["d1440", "light", "en"], ["p390", "light", "en"], ["p390", "dark", "en"]], { actions: [{ click: ".mtile:nth-child(1) .mtile-check" }, { click: ".mtile:nth-child(2) .mtile-check" }, { click: ".mtile:nth-child(3) .mtile-check" }, { wait: 300 }] }),
  J("selected_videos_over", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { canUpgrade: true }, actions: [{ click: "[data-kind=video]" }, { wait: 500 }, { nth: [".mtile-check", 0] }, { nth: [".mtile-check", 1] }, { nth: [".mtile-check", 2] }, { nth: [".mtile-check", 3] }, { nth: [".mtile-check", 4] }, { wait: 300 }] }),
  J("delete_confirm", [["d1440", "light", "en"], ["p390", "light", "es"]], { actions: [{ click: ".mtile:nth-child(1) .mtile-check" }, { click: ".mtile:nth-child(2) .mtile-check" }, { click: ".mtile:nth-child(3) .mtile-check" }, { click: ".selbar-del" }, { wait: 300 }] }),
  J("clip_dialog", [["d1440", "light", "en"], ["p390", "dark", "en"], ["p390", "light", "es"]], { actions: [{ clip: "a.mp4" }, { wait: 1500 }] }),
  J("adding_progress", [["d1440", "light", "en"], ["d1440", "dark", "en"], ["p390", "light", "en"], ["p390", "dark", "es"]], { s: { holdUpload: true }, actions: [{ clip: "a.mp4" }, { wait: 1200 }, { clickText: "No, silent|No, en silencio" }, { click: ".clip-actions .btn-primary" }, { wait: 1800 }] }),
  J("adding_preparing", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { polls: 99 }, actions: [{ clip: "a.mp4" }, { wait: 1200 }, { clickText: "No, silent" }, { click: ".clip-actions .btn-primary" }, { wait: 3500 }] }),
  J("adding_done", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { polls: 1 }, actions: [{ clip: "a.mp4" }, { wait: 1200 }, { clickText: "No, silent" }, { click: ".clip-actions .btn-primary" }, { wait: 5500 }] }),
  J("adding_failed_full", [["d1440", "light", "en"], ["p390", "light", "en"]], { s: { polls: 1, keepFail: true, canUpgrade: true }, actions: [{ clip: "a.mp4" }, { wait: 1200 }, { clickText: "No, silent" }, { click: ".clip-actions .btn-primary" }, { wait: 5500 }] }),
  J("composer_picker", [["d1440", "light", "en"], ["p390", "dark", "en"]], { path: "/new/", actions: [{ click: "button[aria-label='Add photos or a video'], button[aria-label='Add media']" }, { wait: 200 }, { menu: "My media" }, { wait: 1200 }, { click: ".picker .mtile:nth-child(1) .mtile-btn" }, { click: ".picker .mtile:nth-child(2) .mtile-btn" }, { wait: 300 }] }),
];
const browser = await chromium.launch({ channel: "chrome" });
const report = [];
for (const j of jobs) {
  if (ONLY && !j.name.includes(ONLY)) continue;
  for (const [sz, scheme, locale] of j.combos) {
    const [w, h] = SIZES[sz];
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: scheme, locale: locale === "es" ? "es-ES" : "en-US", deviceScaleFactor: 1 });
    await ctx.addInitScript(([t, loc, hold]) => {
      try { localStorage.setItem("vmk_auth_tokens", JSON.stringify(t)); if (loc) localStorage.setItem("vmk_locale", loc); localStorage.setItem("vmk_media_privacy_seen", "1"); } catch {}
      if (hold) { // S3 upload that reaches 60 % and waits (a real XHR cannot be slowed by a mock)
        const open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.open = function (m, u, ...r) { this.__u = String(u); return open.call(this, m, u, ...r); };
        XMLHttpRequest.prototype.send = function (b) { if (/s3\.amazonaws\.com/.test(this.__u || "")) { const x = this; setTimeout(() => x.upload.onprogress?.({ lengthComputable: true, loaded: 6, total: 10 }), 100); return; } return send.call(this, b); };
      }
    }, [tokens, locale === "es" ? "es" : "en", !!(j.s || {}).holdUpload]);
    const s = { ...(j.s || {}) };
    await setup(ctx, s);
    const page = await ctx.newPage();
    const errs = [];
    page.on("console", (m) => { if (m.type() === "error") errs.push(m.text().slice(0, 200)); });
    page.on("pageerror", (e) => errs.push("pageerror " + String(e).slice(0, 200)));
    try {
      await page.goto(BASE + (j.path || "/media/"), { waitUntil: "networkidle", timeout: 25000 });
      await page.waitForTimeout(1000);
      for (const a of j.actions || []) {
        if (a.click) await page.locator(a.click).first().click({ timeout: 5000 });
        if (a.clickText) await page.locator("label.clip-choice", { hasText: new RegExp(a.clickText) }).first().click({ timeout: 5000 });
        if (a.nth) await page.locator(a.nth[0]).nth(a.nth[1]).click({ timeout: 5000 });
        if (a.hover) await page.locator(a.hover).first().hover({ timeout: 5000 });
        if (a.menu) await page.getByRole("menuitem", { name: new RegExp(a.menu) }).first().click({ timeout: 5000 });
        if (a.focus) await page.locator(a.focus).first().focus();
        if (a.key) await page.keyboard.press(a.key);
        if (a.type) { const l = page.locator(a.type[0]).first(); await l.focus(); await l.pressSequentially(a.type[1], { delay: 15 }); }
        if (a.clip) await page.locator("input[type=file][accept*='video']").first().setInputFiles({ name: a.clip, mimeType: "video/mp4", buffer: fs.readFileSync(path.join(IMG, mp4s[0])) });
        if (a.wait) await page.waitForTimeout(a.wait);
      }
      const file = path.join(OUT, `${j.name}__${sz}__${scheme}${locale === "es" ? "__es" : ""}.png`);
      await page.screenshot({ path: file, fullPage: false });
      const st = s.state;
      report.push(`${path.basename(file)} ${errs.length ? "ERR " + errs.join(" | ") : "ok"}${st?.lists ? " lists=" + JSON.stringify(st.lists.slice(0, 3)) : ""}${st?.keeps ? " keeps=" + JSON.stringify(st.keeps) : ""}`);
    } catch (e) { report.push(`${j.name} ${sz} FAILED ${String(e).slice(0, 200)}`); }
    await ctx.close();
  }
}
await browser.close();
console.log(report.join("\n"));
