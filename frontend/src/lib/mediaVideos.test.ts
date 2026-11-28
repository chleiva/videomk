// Videos in My media (R185): the kind filter, counts, labels, the Add gate, selection rules, and the whole "clip uploaded, then kept in My media" path with a fake clip server and a fake
// library (no network, no browser, no real clock).
import { describe, expect, it, vi } from "vitest";
import {
  VideoAdder, addGate, autoplayAllowed, blockedWords, countOf, dateWords, deleteTitleKey, failureWords, formatCount, formatDuration, isKind, kindTally, KIND_KEY, limitByKind, nextKind,
  pickerUseKey, readKind, tileLabel, videoRoom, wholeSeconds, writeKind,
} from "./mediaVideos";
import type { AddGate } from "./mediaVideos";
import { createUrlCache, PREVIEW_TTL_MS } from "./previewCache";
import { ClipUploader, parseVideoUploadCaps } from "./videoClips";
import type { AnalyseResult, Clip, ClipDeps, GetResult, SlotResult } from "./videoClips";
import { parsePhoto, parseVideoLimits } from "./library";
import type { KeepResult, Photo } from "./library";
import { translate } from "./i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const video = (o: Partial<Photo> = {}): Photo => ({ id: "v1", kind: "video", taken: "2026-07-14T10:00:00", added: "2026-07-15T10:00:00Z", w: 1280, h: 720, bytes: 3e6, thumb_url: "https://t/v1.jpg", collections: [], duration: 4, hasAudio: true, sound: false, description: "Waves roll onto a beach.", ...o });
const photo = (o: Partial<Photo> = {}): Photo => ({ id: "p1", kind: "photo", taken: "2026-07-14T10:00:00", added: "2026-07-15T10:00:00Z", place: "Phuket, Thailand", w: 1, h: 1, bytes: 1, thumb_url: "https://t/p1.jpg", collections: [], ...o });

describe("the kind filter is remembered for the session", () => {
  const store = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m }; };
  it("All by default; the last choice comes back; junk and a store that throws mean All", () => {
    const s = store();
    expect(readKind(s)).toBe("all");
    writeKind("video", s); expect(s.m.get(KIND_KEY)).toBe("video"); expect(readKind(s)).toBe("video");
    s.m.set(KIND_KEY, "everything"); expect(readKind(s)).toBe("all");
    const bad = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); } };
    expect(readKind(bad)).toBe("all"); expect(() => writeKind("photo", bad)).not.toThrow();
    expect(isKind("photo") && isKind("video") && isKind("all") && !isKind("x")).toBe(true);
  });
  it("arrow keys, Home and End move through All, Photos, Videos and wrap", () => {
    expect(nextKind("all", "ArrowRight")).toBe("photo"); expect(nextKind("video", "ArrowRight")).toBe("all"); expect(nextKind("all", "ArrowLeft")).toBe("video");
    expect(nextKind("photo", "Home")).toBe("all"); expect(nextKind("photo", "End")).toBe("video"); expect(nextKind("photo", "a")).toBeNull();
  });
});

describe("counts and lengths", () => {
  it("counts: plain up to 999, then 1.2k style, in the person's language", () => {
    expect(formatCount(0)).toBe("0"); expect(formatCount(999)).toBe("999"); expect(formatCount(1000)).toBe("1k"); expect(formatCount(1234)).toBe("1.2k"); expect(formatCount(12500)).toBe("12.5k");
    expect(formatCount(1234, "es")).toMatch(/^1,2/);
  });
  it("the segment shows the count of its kind", () => {
    const c = { photo: 120, video: 8, all: 128 };
    expect(countOf(c, "all")).toBe(128); expect(countOf(c, "photo")).toBe(120); expect(countOf(c, "video")).toBe(8); expect(countOf(undefined, "video")).toBe(0);
  });
  it("0:04 chip: whole seconds, never 0:00 for a clip with a length", () => {
    expect(formatDuration(4)).toBe("0:04"); expect(formatDuration(4.6)).toBe("0:05"); expect(formatDuration(0.2)).toBe("0:01"); expect(formatDuration(undefined)).toBe("0:00"); expect(formatDuration(75)).toBe("1:15");
    expect(wholeSeconds(4.4)).toBe(4); expect(wholeSeconds(0)).toBe(1);
  });
});

describe("what a screen reader says for a tile", () => {
  it("photo: Photo, date, place; video: Video, seconds, with sound (only when kept), date, then the one line", () => {
    expect(tileLabel(photo(), "en", en)).toBe("Photo, July 14, 2026, Phuket, Thailand");
    expect(tileLabel(video(), "en", en)).toBe("Video, 4 seconds, July 14, 2026. Waves roll onto a beach.");
    expect(tileLabel(video({ sound: true, duration: 1, description: undefined }), "en", en)).toBe("Video, 1 second, with sound, July 14, 2026");
    expect(tileLabel(video({ sound: true }), "es", es)).toBe("Video, 4 segundos, con sonido, 14 de julio de 2026. Waves roll onto a beach.");
    expect(tileLabel(photo({ taken: undefined, added: "" , place: undefined }), "en", en)).toBe("Photo");
    expect(dateWords(video(), "en")).toBe("July 14, 2026");
  });
});

describe("selection by kind", () => {
  const items = [photo({ id: "a" }), photo({ id: "b" }), video({ id: "c" }), video({ id: "d" }), video({ id: "e" })];
  it("tallies photos and videos in a selection", () => { expect(kindTally(["a", "c", "d", "zzz"], items)).toEqual({ photos: 1, videos: 2 }); });
  it("caps each kind on its own and drops the newest tick; says which kind it dropped", () => {
    expect(limitByKind(["a", "c", "d", "e"], items, { photos: 5, videos: 2 })).toEqual({ ids: ["a", "c", "d"], droppedVideos: true, droppedPhotos: false });
    expect(limitByKind(["a", "b", "c"], items, { photos: 1, videos: 0 })).toEqual({ ids: ["a"], droppedVideos: true, droppedPhotos: true });
    expect(limitByKind(["a", "b"], items, { photos: 5, videos: 0 })).toEqual({ ids: ["a", "b"], droppedVideos: false, droppedPhotos: false });
  });
  it("how many videos fit in one video on the plan", () => {
    expect(videoRoom(2, 4)).toEqual({ fits: true, room: 4 }); expect(videoRoom(5, 4)).toEqual({ fits: false, room: 4 }); expect(videoRoom(1, 0)).toEqual({ fits: false, room: 0 });
  });
  it("delete says the numbers by kind; the picker button adds '(1 video)' only with videos", () => {
    expect(en(...(Object.values(deleteTitleKey(3, 1)) as [string, Record<string, number>]))).toBe("Delete 3 photos and 1 video?");
    expect(es(...(Object.values(deleteTitleKey(1, 2)) as [string, Record<string, number>]))).toBe("¿Eliminar 1 foto y 2 videos?");
    expect(en(...(Object.values(deleteTitleKey(0, 1)) as [string, Record<string, number>]))).toBe("Delete 1 video?");
    expect(en(...(Object.values(deleteTitleKey(2, 0)) as [string, Record<string, number>]))).toBe("Delete 2 photos?");
    const u = pickerUseKey(3, 1); expect(en(u.key, u.params)).toBe("Use 4 (1 video)");
    const p = pickerUseKey(3, 0); expect(en(p.key, p.params)).toBe("Use 3");
  });
  it("nothing plays by itself with reduced motion or data-saver", () => {
    expect(autoplayAllowed({ reducedMotion: false, saveData: false })).toBe(true);
    expect(autoplayAllowed({ reducedMotion: true })).toBe(false); expect(autoplayAllowed({ saveData: true })).toBe(false);
  });
});

describe("the Add menu: hidden, paused, explained or open", () => {
  const caps = parseVideoUploadCaps({ enabled: true, available: true, paused: false, clips_per_day: 10, clips_left_today: 9, clips_per_video: 4, max_bytes: 150 * 1048576, used_seconds: 5, formats: ["video/mp4"], api_url: "https://v.test/p" })!;
  const lim = (o: Record<string, unknown> = {}) => parseVideoLimits({ enabled: true, paused: false, limit_items: 10, used_items: 2, limit_bytes: 1e8, used_bytes: 1e7, can_add: true, ...o });
  it("not enabled, or no clip address: no Videos item at all", () => {
    expect(addGate(lim({ enabled: false }), caps)).toEqual({ state: "hidden" });
    expect(addGate(undefined, caps)).toEqual({ state: "hidden" });
    expect(addGate(lim(), undefined)).toEqual({ state: "hidden" });
  });
  it("paused (either switch): no Videos item, the empty state says so", () => {
    expect(addGate(lim({ paused: true }), caps)).toEqual({ state: "paused" });
    expect(addGate(lim(), { ...caps, paused: true, available: false })).toEqual({ state: "paused" });
  });
  it("full, no space, no clips today, plan: the item stays and says why", () => {
    expect(addGate(lim({ used_items: 10, can_add: false }), caps)).toEqual({ state: "blocked", reason: "full" });
    expect(addGate(lim({ used_bytes: 1e8, can_add: false }), caps)).toEqual({ state: "blocked", reason: "storage" });
    expect(addGate(lim(), caps, { readOnly: true })).toEqual({ state: "blocked", reason: "storage" });
    expect(addGate(lim({ can_add: false }), caps)).toEqual({ state: "blocked", reason: "full" });
    expect(addGate(lim(), { ...caps, available: false, clipsLeftToday: 0 })).toMatchObject({ state: "blocked", reason: "quota" });
    expect(addGate(lim(), { ...caps, available: false, requiresPlan: "pro" })).toEqual({ state: "blocked", reason: "plan", plan: "pro" });
  });
  it("open: room is the smaller of the library's room and today's clips, less what is on its way", () => {
    expect(addGate(lim(), caps)).toEqual({ state: "ok", room: 8 });
    expect(addGate(lim({ used_items: 9 }), caps)).toEqual({ state: "ok", room: 1 });
    expect(addGate(lim(), { ...caps, clipsLeftToday: 3 }, { live: 1 })).toEqual({ state: "ok", room: 2 });
    expect(addGate(lim(), { ...caps, clipsLeftToday: 1 }, { live: 1 })).toMatchObject({ state: "blocked", reason: "quota" });
    expect(addGate(lim({ used_items: 9 }), caps, { live: 1 })).toMatchObject({ state: "blocked", reason: "full" });
  });
  it("the limit lines: the library's own sentence, with Pro only when the plan can change", () => {
    const g = (reason: "full" | "storage" | "quota" | "plan", plan?: string): Extract<AddGate, { state: "blocked" }> => ({ state: "blocked", reason, plan });
    const s = (can: boolean) => ({ videos: lim(), can_upgrade: can });
    expect(blockedWords(g("full"), en, s(true) as any)).toBe("Your videos are full (10 videos). Pro holds more. You can also delete some.");
    expect(blockedWords(g("full"), en, s(false) as any)).toBe("Your videos are full (10 videos). You can delete some to add more.");
    expect(blockedWords(g("storage"), en, null)).toContain("storage is full");
    expect(blockedWords(g("quota"), en, null)).toBe("You have added today's clips. They come back tomorrow.");
    expect(blockedWords(g("plan", "pro"), en, null, "Pro")).toBe("Adding videos needs the Pro plan.");
  });
});

describe("why a video could not be added", () => {
  it("the server's own sentence for a limit, our own for anything else, never a reason a clip was turned down", () => {
    expect(failureWords({ kind: "videos_full", message: "Your videos are full (10 videos). Pro holds more.", retry: false }, en)).toBe("Your videos are full (10 videos). Pro holds more.");
    expect(failureWords({ kind: "quota", retry: false }, en)).toBe("You have added today's clips. They come back tomorrow.");
    expect(failureWords({ kind: "rejected", message: "A reason the server must not give", retry: false }, en)).toBe("We couldn’t use this video. Try a different one.");
    expect(failureWords({ kind: "network", retry: true }, en)).toBe("We could not add this video. Try again, or choose another.");
    expect(failureWords({ kind: "too_big", retry: false }, en, { limit: "150 MB" })).toBe("That video is too large. The limit is 150 MB.");
    expect(failureWords({ kind: "paused", retry: false }, es)).toContain("pausa");
  });
});

describe("a library video's signed link", () => {
  it("one request for everyone asking at once; kept 8 minutes, then asked again; a miss is not kept", async () => {
    let t = 0; const fetchUrl = vi.fn(async (id: string) => (id === "none" ? null : `https://m/${id}?sig=${fetchUrl.mock.calls.length}`));
    const c = createUrlCache(fetchUrl, () => t);
    const [a, b] = await Promise.all([c.get("v1"), c.get("v1")]);
    expect(a).toBe(b); expect(fetchUrl).toHaveBeenCalledTimes(1);
    t = PREVIEW_TTL_MS - 1; await c.get("v1"); expect(fetchUrl).toHaveBeenCalledTimes(1);
    t = PREVIEW_TTL_MS + 1; await c.get("v1"); expect(fetchUrl).toHaveBeenCalledTimes(2);
    expect(await c.get("none")).toBeNull(); await c.get("none"); expect(fetchUrl).toHaveBeenCalledTimes(4);
    c.forget("v1"); await c.get("v1"); expect(fetchUrl).toHaveBeenCalledTimes(5);
    expect(PREVIEW_TTL_MS).toBeLessThan(10 * 60 * 1000);   // the link is valid for ten minutes
  });
});

describe("the poster of a video and its facts as the server sends them", () => {
  it("a video keeps its length, sound and one-line description; a photo has none of them", () => {
    expect(parsePhoto({ id: "v", kind: "video", added: "x", duration: 4.2, has_audio: true, sound: true, description: "  Waves.  ", thumb_url: "https://t" })).toMatchObject({ kind: "video", duration: 4.2, hasAudio: true, sound: true, description: "Waves." });
    const p = parsePhoto({ id: "p", added: "x", duration: 9, description: "no" })!;
    expect(p.kind).toBe("photo"); expect(p.duration).toBeUndefined(); expect(p.description).toBeUndefined();
  });
});

// ---------------------------------------------------------------- the clip, then My media
const readyClip = (id: string): Clip => ({ id, status: "ready", ready: true, useAudio: false, duration: 4, aspect: 16 / 9 });
function fakeClips(script: { analyse?: AnalyseResult; get?: GetResult[]; slot?: SlotResult } = {}) {
  const calls: string[] = []; let n = 0; const clock = { t: 0 };
  const deps: ClipDeps = {
    async sha256() { return "h".repeat(64); },
    async createSlot() { calls.push("slot"); return script.slot ?? { kind: "slot", id: `c${++n}`, url: "https://b.s3.eu-west-1.amazonaws.com/", fields: { key: "k" } }; },
    async post(_s, _b, onProgress) { onProgress(60); return { ok: true }; },
    async analyse() { calls.push("analyse"); return script.analyse ?? { ok: true, clip: { id: "x", status: "analysing", ready: false, useAudio: false } }; },
    async getClip(id) { calls.push("get"); const g = script.get; return g && g.length > 1 ? g.shift()! : g?.[0] ?? { ok: true, clip: readyClip(id) }; },
    async remove(id) { calls.push(`remove:${id}`); },
    async sleep(ms) { clock.t += ms; await Promise.resolve(); },
    now: () => clock.t,
  };
  return { deps, calls };
}
const input = () => ({ blob: new Blob([new Uint8Array(2000)]), name: "a.mp4", contentType: "video/mp4", useAudio: false, poster: "blob:p" });
const flush = async (until: () => boolean) => { for (let i = 0; i < 300 && !until(); i++) await new Promise((r) => setTimeout(r, 0)); };
const added = (item?: Photo): KeepResult => ({ ok: true, status: "added", item: item ?? video({ id: "lib1" }) });

describe("VideoAdder: a ready clip is kept in My media", () => {
  it("tiles appear at once, show Adding all the way, and go away only after the list was reloaded", async () => {
    const f = fakeClips({ get: [{ ok: true, clip: { id: "c1", status: "analysing", ready: false, useAudio: false } }, { ok: true, clip: readyClip("c1") }] });
    const order: string[] = [];
    const keep = vi.fn(async (id: string) => { order.push(`keep:${id}`); return added(); });
    const onKept = vi.fn(async () => { order.push("reload"); await Promise.resolve(); });
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept });
    const stages: string[] = [];
    a.subscribe(() => { const t = a.snapshot().tiles[0]; if (t && stages[stages.length - 1] !== t.stage) stages.push(t.stage); });
    u.add(input());
    expect(a.snapshot().tiles).toHaveLength(1); expect(a.snapshot().tiles[0]).toMatchObject({ poster: "blob:p", name: "a.mp4" }); expect(a.busy()).toBe(true);
    await flush(() => a.snapshot().added === 1);
    expect(keep).toHaveBeenCalledTimes(1); expect(keep).toHaveBeenCalledWith("c1");
    expect(order).toEqual(["keep:c1", "reload"]);
    expect(stages).toEqual(expect.arrayContaining(["uploading", "preparing", "saving"]));
    expect(a.snapshot()).toMatchObject({ tiles: [], active: 0, added: 1, failed: 0 }); expect(a.busy()).toBe(false);
  });
  it("a file already in My media answers duplicate and counts as added (no second keep)", async () => {
    const f = fakeClips({ slot: { kind: "duplicate", clip: { ...readyClip("c9"), kept: true, libraryId: "lib9" } } });
    const keep = vi.fn(async (): Promise<KeepResult> => ({ ok: true, status: "duplicate", item: video({ id: "lib9" }) }));
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept: async () => {} });
    u.add(input()); await flush(() => a.snapshot().added === 1);
    expect(keep).toHaveBeenCalledTimes(1); expect(a.snapshot().added).toBe(1);
    u.add(input()); await flush(() => a.snapshot().added === 2); expect(keep).toHaveBeenCalledTimes(2);
  });
  it("a limit stops it with the server's words; no retry; Remove takes the tile away (the clip is deleted)", async () => {
    const f = fakeClips();
    const keep = vi.fn(async (): Promise<KeepResult> => ({ ok: false, kind: "videos_full", message: "Your videos are full (10 videos).", canUpgrade: true, retry: false }));
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept: async () => {} });
    const key = u.add(input());
    await flush(() => a.snapshot().failed === 1);
    const t = a.snapshot().tiles[0];
    expect(t).toMatchObject({ stage: "failed", failure: { kind: "videos_full", message: "Your videos are full (10 videos).", retry: false } });
    a.retry(key); expect(keep).toHaveBeenCalledTimes(1);   // nothing to try again
    a.remove(key); expect(a.snapshot().tiles).toEqual([]); expect(f.calls).toContain("remove:c1");
  });
  it("a save that failed for a moment is tried again with the same clip (no new upload)", async () => {
    const f = fakeClips();
    const keep = vi.fn<(id: string) => Promise<KeepResult>>().mockResolvedValueOnce({ ok: false, kind: "keep_failed", canUpgrade: false, retry: true }).mockResolvedValueOnce(added());
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept: async () => {} });
    const key = u.add(input());
    await flush(() => a.snapshot().failed === 1);
    expect(a.snapshot().tiles[0].failure).toMatchObject({ kind: "keep_failed", retry: true });
    a.retry(key); await flush(() => a.snapshot().added === 1);
    expect(keep).toHaveBeenCalledTimes(2); expect(keep).toHaveBeenLastCalledWith("c1"); expect(f.calls.filter((c) => c === "slot")).toHaveLength(1);
  });
  it("a thrown error while saving is a network failure that can be tried again", async () => {
    const f = fakeClips();
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep: async () => { throw new Error("offline"); }, onKept: async () => {} });
    u.add(input()); await flush(() => a.snapshot().failed === 1);
    expect(a.snapshot().tiles[0].failure).toMatchObject({ kind: "network", retry: true });
  });
  it("an upload that was refused shows the refusal (quota, plan, paused) and can be removed", async () => {
    const f = fakeClips({ slot: { kind: "refused", failure: { kind: "quota", message: "You have added today's clips.", retry: false } } });
    const keep = vi.fn();
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept: async () => {} });
    u.add(input()); await flush(() => a.snapshot().failed === 1);
    expect(a.snapshot().tiles[0]).toMatchObject({ stage: "failed", failure: { kind: "quota", message: "You have added today's clips." } }); expect(keep).not.toHaveBeenCalled();
  });
  it("a tile removed while it is being saved is not shown again, and the page is not told it was added", async () => {
    const f = fakeClips();
    let release: (r: KeepResult) => void = () => {};
    const keep = vi.fn(() => new Promise<KeepResult>((r) => { release = r; }));
    const onKept = vi.fn();
    const u = new ClipUploader(f.deps), a = new VideoAdder(u, { keep, onKept });
    const key = u.add(input()); await flush(() => keep.mock.calls.length === 1);
    a.remove(key); release(added()); await new Promise((r) => setTimeout(r, 5));
    expect(onKept).not.toHaveBeenCalled(); expect(a.snapshot().tiles).toEqual([]);
  });
});
