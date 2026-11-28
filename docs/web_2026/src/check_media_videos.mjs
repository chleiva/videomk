// Behaviour checks of My media with videos in a real browser against the MOCKED API (R185): node check_media_videos.mjs   (app served on BASE). Prints PASS/FAIL per check; exit code 1 on any FAIL.
import fs from "fs";
import path from "path";
import { BASE, IMG, chromium, mk, mp4s, setup, tokens } from "./media_videos_mock.mjs";
const browser = await chromium.launch({ channel: "chrome" });
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${extra ? " " + extra : ""}`); };
async function open(s = {}, o = {}) {
  const ctx = await browser.newContext({ viewport: { width: o.w ?? 1280, height: o.h ?? 900 }, colorScheme: "light", locale: "en-US", reducedMotion: o.reduced ? "reduce" : "no-preference", hasTouch: !!o.touch });
  await ctx.addInitScript(([t]) => { localStorage.setItem("vmk_auth_tokens", JSON.stringify(t)); localStorage.setItem("vmk_media_privacy_seen", "1"); }, [tokens]);
  const st = { ...s }; await setup(ctx, st);
  const page = await ctx.newPage();
  await page.goto(BASE + (o.path || "/media/"), { waitUntil: "networkidle" });
  await page.waitForTimeout(700);
  return { ctx, page, st: st.state };
}
const kinds = (st) => (st.lists || []).map((q) => new URLSearchParams(q).get("kind"));

// 1. every list call carries the kind; the counts under the filter come from the summary
{
  const { ctx, page, st } = await open();
  check("list calls send kind=all by default", kinds(st).every((k) => k === "all") && kinds(st).length > 0, JSON.stringify(st.lists));
  check("counts shown from summary.counts", (await page.locator("[data-kind=video]").innerText()).replace(/\s+/g, " ") === "Videos 8" && (await page.locator("[data-kind=all]").innerText()).replace(/\s+/g, " ") === "All 48");
  // 2. radiogroup: arrows select, Home/End, tab stop, remembered per session
  await page.locator("[data-kind=all]").focus();
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(400);
  check("ArrowRight selects Photos and asks kind=photo", (await page.locator("[data-kind=photo]").getAttribute("aria-checked")) === "true" && kinds(st).at(-1) === "photo" && (await page.evaluate(() => document.activeElement?.getAttribute("data-kind"))) === "photo");
  await page.keyboard.press("End"); await page.waitForTimeout(400);
  check("End selects Videos; only the selected one is in the tab order", (await page.locator("[data-kind=video]").getAttribute("aria-checked")) === "true" && (await page.locator("[role=radio][tabindex='0']").count()) === 1);
  await page.reload({ waitUntil: "networkidle" }); await page.waitForTimeout(500);
  check("the choice is remembered for the session (reload keeps Videos, first list asks kind=video)", (await page.locator("[data-kind=video]").getAttribute("aria-checked")) === "true" && kinds(st).at(-1) === "video", JSON.stringify(kinds(st)));
  // 3. search respects the filter
  await page.locator("input[type=search]").fill("cat on the sofa"); await page.waitForTimeout(1100);
  check("search sends kind=video and shows the counts of the answer", st.searches?.at(-1)?.kind === "video" && (await page.locator("[data-kind=all]").innerText()).replace(/\s+/g, " ") === "All 1", JSON.stringify(st.searches?.at(-1)));
  await page.keyboard.press("Home"); // focus is in the search box: no change
  await ctx.close();
}
// 4. keyboard on tiles: Enter opens, Space selects; Preview button
{
  const { ctx, page } = await open();
  const first = page.locator(".mtile-btn").first();
  await first.focus(); await page.keyboard.press("Space"); await page.waitForTimeout(200);
  check("Space on a tile selects it", (await first.getAttribute("aria-pressed")) === "true" && (await page.locator(".selbar").count()) === 1);
  await page.keyboard.press("Escape").catch(() => {});
  await page.locator(".selbar .icon-btn[aria-label=Clear]").click();
  await first.focus(); await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  check("Enter on a tile opens the viewer", (await page.locator("[role=dialog]").count()) === 1);
  await ctx.close();
}
// 5. the muted looping preview: hover plays; reduced motion never starts by itself; the Preview button does
{
  const { ctx, page } = await open();
  await page.locator("[data-kind=video]").click(); await page.waitForTimeout(500);
  await page.locator(".mtile.is-video").first().hover(); await page.waitForTimeout(1800);
  const v = await page.evaluate(() => { const x = document.querySelector(".mtile-vid"); return x ? { muted: x.muted, loop: x.loop, playing: !x.paused && x.currentTime > 0 } : null; });
  check("hover plays a muted looping copy in the tile", !!v && v.muted && v.loop && v.playing, JSON.stringify(v));
  await ctx.close();
  const r = await open({}, { reduced: true });
  await r.page.locator("[data-kind=video]").click(); await r.page.waitForTimeout(500);
  await r.page.locator(".mtile.is-video").first().hover(); await r.page.waitForTimeout(1500);
  check("reduced motion: hover does not start a preview", (await r.page.locator(".mtile-vid").count()) === 0);
  await r.page.locator(".mtile.is-video").first().hover(); await r.page.locator(".mtile-prev").first().click(); await r.page.waitForTimeout(1500);
  check("reduced motion: the Preview button (the person's own action) does", (await r.page.locator(".mtile-vid").count()) === 1);
  await r.ctx.close();
}
// 6. the Add menu follows summary.videos
{
  const a = await open();
  await a.page.getByRole("button", { name: "Add", exact: true }).click(); await a.page.waitForTimeout(200);
  check("Add menu offers Photos and Videos", (await a.page.getByRole("menuitem").allInnerTexts()).map((x) => x.trim()).join("|") === "Photos|Videos");
  await a.ctx.close();
  const p = await open({ paused: true });
  check("paused: no menu, a plain Add photos button, no Videos item", (await p.page.getByRole("button", { name: "Add photos" }).count()) === 1 && (await p.page.getByRole("menuitem").count()) === 0);
  await p.ctx.close();
  const n = await open({ noVideos: true });
  check("not enabled: no Videos item; the filter stays", (await n.page.getByRole("button", { name: "Add photos" }).count()) === 1 && (await n.page.locator("[data-kind=video]").count()) === 1);
  await n.ctx.close();
  const f = await open({ full: true, canUpgrade: true });
  await f.page.getByRole("button", { name: "Add", exact: true }).click();
  const item = f.page.getByRole("menuitem", { name: /Videos/ });
  check("full: the Videos item stays, says why, and does not open the picker", (await item.innerText()).includes("Your videos are full (8 videos). Pro holds more. You can also delete some.") && (await item.getAttribute("aria-disabled")) === "true");
  await f.ctx.close();
}
// 7. adding a video: Add -> Videos -> dialog (sound question) -> Adding tile -> kept (POST /library/items {clip_id}) -> in the grid; counts follow
{
  const { ctx, page, st } = await open({ polls: 2 });
  await page.locator("input[type=file][accept*='video']").setInputFiles({ name: "a.mp4", mimeType: "video/mp4", buffer: fs.readFileSync(path.join(IMG, mp4s[0])) });
  await page.waitForTimeout(1200);
  check("the sound question is asked once, for the clip, before anything is uploaded", (await page.locator("label.clip-choice").count()) === 2 && !st.keeps);
  await page.locator("label.clip-choice", { hasText: "No, silent" }).click(); await page.locator(".clip-actions .btn-primary").click();
  await page.waitForTimeout(700);
  check("a tile appears at once and says Adding", (await page.locator(".mpend").count()) === 1 && /Adding 1 video/.test(await page.locator(".mpend-line").innerText()));
  await page.waitForTimeout(5000);
  check("kept with the clip id, then settled into the grid, counts updated", JSON.stringify(st.keeps) === JSON.stringify([{ clip_id: "clip1" }]) && (await page.locator(".mpend").count()) === 0 && (await page.locator("[data-kind=video]").innerText()).replace(/\s+/g, " ") === "Videos 9", JSON.stringify(st.keeps));
  await ctx.close();
}
// 8. delete photos and videos together; numbers by kind
{
  const { ctx, page, st } = await open();
  await page.locator(".mtile-check").nth(0).click(); await page.locator(".mtile-check").nth(4).click(); await page.waitForTimeout(200);
  await page.locator(".selbar-del").click(); await page.waitForTimeout(300);
  const title = await page.locator("[role=dialog] h2").innerText();
  check("delete confirms with the numbers by kind", /^Delete 1 photo and 1 video\?$/.test(title), title);
  await page.getByRole("button", { name: "Delete", exact: true }).last().click(); await page.waitForTimeout(800);
  check("one delete call carries both ids", st.deletes?.length === 1 && st.deletes[0].length === 2 && st.deletes[0].some((i) => i.startsWith("vd")) && st.deletes[0].some((i) => i.startsWith("ph")), JSON.stringify(st.deletes));
  await ctx.close();
}
// 9. Use in a video: videos and photos go to Create as library_media; the request check carries the video ids
{
  const { ctx, page, st } = await open({}, { w: 1280 });
  await page.locator("[data-kind=video]").click(); await page.waitForTimeout(500);
  await page.locator(".mtile-check").nth(0).click(); await page.waitForTimeout(200);
  const note = await page.locator("#selbar-room").innerText();
  check("selected videos say how many fit in one video", /fits? in a video on this plan/.test(note), note);
  await page.getByRole("button", { name: /Make a video/ }).click(); await page.waitForURL(/\/new/, { timeout: 8000 }); await page.waitForTimeout(1200);
  check("the Create strip shows the video (play badge, 0:0x chip)", (await page.locator(".attach.is-libvideo .clip-play").count()) === 1 && /0:0\d/.test(await page.locator(".attach.is-libvideo .clip-chip").innerText()));
  await page.locator("#create-text").fill("A day at the beach with my cat, relaxed and warm"); await page.waitForTimeout(300);
  await page.locator(".compose-go, button[type=submit]").first().click(); await page.waitForTimeout(1500);
  const lib = st.generates?.at(-1)?.library_media, b = st.briefs?.at(-1)?.library_media;
  check("generate carries the library video in library_media; the request check carries it too", Array.isArray(lib) && lib.length === 1 && lib[0].startsWith("vd") && JSON.stringify(b) === JSON.stringify(lib), JSON.stringify({ lib, b, gens: st.generates?.length }));
  await ctx.close();
}
// 10. Keep in my media on a clip uploaded in Create
{
  const { ctx, page, st } = await open({ polls: 2 }, { path: "/new/" });
  await page.locator("input[type=file][accept*='video']").setInputFiles({ name: "b.mp4", mimeType: "video/mp4", buffer: fs.readFileSync(path.join(IMG, mp4s[0])) });
  await page.waitForTimeout(1200);
  await page.locator("label.clip-choice", { hasText: "No, silent" }).click(); await page.locator(".clip-actions .btn-primary").click(); await page.waitForTimeout(4500);
  const keep = page.getByRole("button", { name: "Keep in my media" });
  check("a ready clip offers Keep in my media", (await keep.count()) === 1);
  await keep.click(); await page.waitForTimeout(800);
  check("Keep posts {clip_id} and turns into In My media", JSON.stringify(st.keeps) === JSON.stringify([{ clip_id: "clip1" }]) && (await page.getByText("In My media").count()) === 1, JSON.stringify(st.keeps));
  await ctx.close();
}
await browser.close();
const bad = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - bad} passed, ${bad} failed`);
process.exit(bad ? 1 : 0);
