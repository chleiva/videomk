// The mocked API and the data behind the My media (videos) screenshots and checks (R185). Needs playwright-core with Chrome and pictures/clips in IMGDIR (jpg posters, mp4 clips). Nothing here talks to AWS.
export { chromium };
import { chromium } from "/Users/chleiva/code/incident-command-agent/node_modules/playwright-core/index.mjs";
import fs from "fs";
import path from "path";
export const BASE = process.env.BASE || "http://127.0.0.1:4399";
export const IMG = process.env.IMGDIR || "/Users/chleiva/Downloads/videomk-looks/web";
export const jpgs = fs.readdirSync(IMG).filter((f) => f.endsWith(".jpg") && fs.statSync(path.join(IMG, f)).size < 400000).slice(0, 60);
export const mp4s = fs.readdirSync(IMG).filter((f) => f.startsWith("3d-loop") && f.endsWith(".mp4"));
export const SIZES = { d1440: [1440, 900], t820: [820, 1000], p390: [390, 844], p320: [320, 640] };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
export const tokens = { access_token: "a", id_token: `${b64({ alg: "none" })}.${b64({ sub: "user-1" })}.x`, refresh_token: "r", expires_at: Date.now() + 5 * 3600e3 };
const now = Date.now(), iso = (h) => new Date(now - h * 3600e3).toISOString();
const T = (i) => `https://thumbs.test/${i % jpgs.length}.jpg`;
const DESC = ["Waves roll onto a sandy beach at sunset.", "A cat stretches on a grey sofa and yawns.", "Children run through a field of tall grass.", "A red tram climbs a steep street in the rain.", "Steam rises from a coffee cup on a wooden table.", "A gull hovers over the harbour and drops away.", "Someone pours olive oil over a fresh salad.", "Mountain peaks glow pink above the clouds."];
const LINES = [["Waves reach the shore", "Foam spreads over the sand", "The sun touches the water", "Light turns orange", "A bird crosses the sky"], ["A cat lies on a sofa", "It stretches its front legs", "It yawns widely", "It settles again"], ["Children appear in tall grass", "They run towards the camera", "One of them laughs"]];
const vid = (i) => ({ id: `vd${i}`, kind: "video", taken: `2026-0${1 + (i % 6)}-${10 + (i % 17)}T10:00:00`, added: iso(i * 7), w: i % 3 === 0 ? 1080 : 1920, h: i % 3 === 0 ? 1920 : 1080, bytes: 3.2e6 + i * 2e5, duration: [4, 5, 3.2, 5, 4.6, 2, 5, 4][i % 8], has_audio: i % 2 === 0, sound: i % 4 === 0, description: DESC[i % 8], thumb_url: T(i + 5), collections: i === 1 ? ["c1"] : [] });
const photo = (i) => ({ id: `ph${i}`, kind: "photo", taken: `2026-0${1 + (i % 6)}-${10 + (i % 17)}T10:00:00`, added: iso(i), place: i % 4 === 0 ? "Phuket, Thailand" : undefined, w: 1600, h: 1200, bytes: 1.4e6, thumb_url: T(i), collections: [] });
export const mk = (np, nv) => { const p = Array.from({ length: np }, (_, i) => photo(i)), v = Array.from({ length: nv }, (_, i) => vid(i)); return [...p, ...v].sort((a, b) => (b.taken || b.added).localeCompare(a.taken || a.added)); };
export const caps = (extra = {}) => ({
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }, { id: "1:1", label: "Square", ready: true }, { id: "4:5", label: "Portrait", ready: true }],
  resolutions: [{ id: "720p", label: "720p", credits_multiplier: 1, aspects: ["16:9", "9:16", "1:1", "4:5"] }, { id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16", "1:1", "4:5"] }],
  platforms: [{ id: "youtube", label: "YouTube", aspect: "16:9", resolution: "1080p", recommended_minutes: 5, max_minutes: null, supports_4k: false }],
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [0.25, 0.5, 1, 2, 3, 5] }, max_photos: 100, intake: true,
  watermark: { modes: [{ id: "none", label: "None", available: true }], forced: false, premium: false },
  video_upload: { enabled: true, available: true, paused: false, clips_per_day: 10, clips_left_today: 9, clips_per_video: 4, max_bytes: 157286400, used_seconds: 5, formats: ["video/mp4", "video/quicktime", "video/webm"], api_url: "https://vid.test/prod" }, ...extra });
export const summary = (s) => {
  const all = s.items;
  const nv = all.filter((x) => x.kind === "video").length, np = all.length - nv;
  const v = s.noVideos ? { enabled: false } : { enabled: true, paused: !!s.paused, limit_items: s.full ? nv : 500, used_items: nv, limit_bytes: 5e9, used_bytes: nv * 4e6, can_add: !s.full && !s.paused };
  return { plan: "free", limit_bytes: 2e9, used_bytes: 0.9e9, read_only: false, count: np, counts: { photo: np, video: nv, all: np + nv }, videos: v, can_upgrade: !!s.canUpgrade, years: [{ year: 2026, count: np + nv }], places: [{ name: "Phuket, Thailand", country: "Thailand", count: 12 }],
    collections: [{ id: "c1", name: "Holiday", emoji: "🌴", count: 5, counts: { photo: 4, video: 1, all: 5 } }, { id: "c2", name: "Family", count: 8, counts: { photo: 8, video: 0, all: 8 } }], prefs: { organize: "never" } };
};
const MIME = { ".jpg": "image/jpeg", ".mp4": "video/mp4" };
export async function setup(ctx, s) {
  const items = s.items ?? mk(40, 8);
  const st = { items: [...items], kept: 0, polls: 0 };
  s.state = st;
  await ctx.route(/thumbs\.test/, (r) => { const n = Number(r.request().url().split("/").pop().replace(".jpg", "")); r.fulfill({ status: 200, contentType: "image/jpeg", body: fs.readFileSync(path.join(IMG, jpgs[n % jpgs.length])), headers: { "access-control-allow-origin": "*" } }); });
  await ctx.route(/media\.test\/v\//, (r) => { const n = Number(/vd(\d+)/.exec(r.request().url())?.[1] ?? 0); const f = path.join(IMG, mp4s[n % mp4s.length]); r.fulfill({ status: 200, contentType: "video/mp4", body: fs.readFileSync(f), headers: { "access-control-allow-origin": "*", "accept-ranges": "none" } }); });
  await ctx.route(/\.s3\.amazonaws\.com/, async (r) => { if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } }); await r.fulfill({ status: 204, headers: { "access-control-allow-origin": "*" } }); });
  await ctx.route(/vid\.test/, async (route) => {
    const req = route.request(), u = req.url(), m = req.method();
    const json = (o, status = 200) => route.fulfill({ status, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(o) });
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
    if (/video-uploads$/.test(u) && m === "POST") return json({ id: "clip1", upload: { url: "https://vid-bucket.s3.amazonaws.com/", fields: { key: "clips/user-1/clip1/in.mp4" } } }, 201);
    if (/\/analyse$/.test(u)) return json({ clip: { id: "clip1", status: "analysing" } }, 202);
    if (/video-uploads\/clip1$/.test(u) && m === "GET") { st.polls++; return st.polls < (s.polls ?? 2) ? json({ clip: { id: "clip1", status: "analysing" } }) : json({ clip: { id: "clip1", status: "ready", ready: true, duration: 4, width: 1280, height: 720, has_audio: true, audio_used: false } }); }
    return json({}, 404);
  });
  await ctx.route(/backend\.videomk\.com/, async (route) => {
    const req = route.request(), u = req.url(), m = req.method();
    const json = (o, status = 200) => route.fulfill({ status, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(o) });
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
    if (u.includes("/videos/brief")) { (st.briefs ??= []).push(JSON.parse(req.postData() || "{}")); return json({ status: "ok" }); }
    if (u.endsWith("/videos/generate")) { (st.generates ??= []).push(JSON.parse(req.postData() || "{}")); return json({ video_id: "new1" }); }
    if (u.includes("/capabilities")) return json(caps(s.caps));
    if (u.includes("/wallet")) return json({ balance: 12, unlimited: false, buckets: [], next_daily_at: null });
    if (u.includes("/library/summary")) return json(summary({ ...s, items: st.items }));
    if (u.includes("/library/search")) { const b = JSON.parse(req.postData() || "{}"); (st.searches ??= []).push(b); const hit = st.items.filter((x) => (x.description || "").toLowerCase().includes("cat") || (x.place && b.query.toLowerCase().includes("thai"))); const pick = hit.filter((x) => b.kind === "all" || x.kind === b.kind); return json({ understood: { chips: [{ kind: "topic", label: b.query }] }, items: pick, mode: "semantic", counts: { photo: hit.filter((x) => x.kind === "photo").length, video: hit.filter((x) => x.kind === "video").length, all: hit.length, exact: true } }); }
    if (u.includes("/library/items/delete")) { const b = JSON.parse(req.postData() || "{}"); (st.deletes ??= []).push(b.ids); st.items = st.items.filter((x) => !b.ids.includes(x.id)); return json({}); }
    if (m === "POST" && /\/library\/items$/.test(u)) { const b = JSON.parse(req.postData() || "{}"); (st.keeps ??= []).push(b); if (s.keepFail) return json({ code: "library_videos_full", message: "Your videos are full (10 videos). Pro holds more. You can also delete some.", requires_plan: "pro" }, 402); const nv = { ...vid(20 + st.kept), id: `vdnew${++st.kept}`, taken: undefined, added: iso(0), thumb_url: T(9), description: "A test clip you just added." }; st.items.unshift(nv); return json({ status: "added", item: nv }); }
    const one = /\/library\/items\/([^/?]+)$/.exec(u.split("?")[0]);
    if (one && m === "GET") { const it = st.items.find((x) => x.id === one[1]); if (!it) return json({}, 404); return json({ item: { ...it, url: it.kind === "video" ? `https://media.test/v/${it.id}.mp4` : T(3), ...(it.kind === "video" ? { lines: LINES[Number(it.id.replace(/\D/g, "")) % 3] } : {}) } }); }
    if (u.includes("/library/items")) { const q = new URL(u).searchParams; (st.lists ??= []).push(q.toString()); const k = q.get("kind") || "photo"; let list = st.items.filter((x) => k === "all" || x.kind === k); if (q.get("collection")) list = list.filter((x) => x.collections.includes(q.get("collection"))); const body = { items: list }; if (q.get("counts")) body.counts = { photo: st.items.filter((x) => x.kind === "photo").length, video: st.items.filter((x) => x.kind === "video").length, all: st.items.length, exact: true }; return json(body); }
    if (u.includes("/library/collections")) return json({ collections: summary({ ...s, items: st.items }).collections });
    return json({}, 404);
  });
}
