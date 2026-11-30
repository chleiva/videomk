// Videos in My media (R185): the kind filter, counts, labels, the Add gate, selection rules, and the whole "clip uploaded, then kept in My media" path with a fake clip server and a fake
// library (no network, no browser, no real clock).
import { describe, expect, it, vi } from "vitest";
import {
  addGate, autoplayAllowed, blockedWords, countOf, dateWords, deleteTitleKey, durationWords, formatCount, formatDuration, isKind, kindTally, KIND_KEY, limitByKind, nextKind,
  pickerUseKey, readKind, soundShown, tileLabel, videoRoom, wholeSeconds, writeKind,
} from "./mediaVideos";
import type { AddGate } from "./mediaVideos";
import { createUrlCache, PREVIEW_TTL_MS } from "./previewCache";
import { parseVideoUploadCaps } from "./videoClips";
import { parsePhoto, parseVideoLimits } from "./library";
import type { Photo } from "./library";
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
    // R230: photos and videos share ONE total whatever the kind (the owner: "the same number in total, any number"); the newest pick is the one dropped
    expect(limitByKind(["a", "c", "d", "e"], items, { photos: 9, videos: 9 }, 3)).toEqual({ ids: ["a", "c", "d"], droppedVideos: true, droppedPhotos: false });
    expect(limitByKind(["a", "b", "c", "d", "e"], items, { photos: 50, videos: 50 }, 4)).toMatchObject({ ids: ["a", "b", "c", "d"] });
    expect(limitByKind(["a", "c", "d", "e"], items, { photos: 9, videos: 9 })).toMatchObject({ ids: ["a", "c", "d", "e"] });   // no total given: as before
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

describe("the Add menu: hidden, paused, explained or open (raw videos take no clip of the day)", () => {
  const caps = parseVideoUploadCaps({ enabled: true, available: true, paused: false, clips_per_day: 10, clips_left_today: 9, clips_per_video: 4, max_bytes: 150 * 1048576, used_seconds: 5, formats: ["video/mp4"], api_url: "https://v.test/p" })!;
  const lim = (o: Record<string, unknown> = {}) => parseVideoLimits({ enabled: true, paused: false, limit_items: 10, used_items: 2, limit_bytes: 1e8, used_bytes: 1e7, can_add: true, ...o });
  it("not enabled: no Videos item at all; the capabilities block is not needed to add", () => {
    expect(addGate(lim({ enabled: false }), caps)).toEqual({ state: "hidden" });
    expect(addGate(undefined, caps)).toEqual({ state: "hidden" });
    expect(addGate(lim(), undefined)).toEqual({ state: "ok" });
  });
  it("paused (either switch): no Videos item, the empty state says so", () => {
    expect(addGate(lim({ paused: true }), caps)).toEqual({ state: "paused" });
    expect(addGate(lim(), { ...caps, paused: true, available: false })).toEqual({ state: "paused" });
  });
  it("full, no space, plan: the item stays and says why", () => {
    expect(addGate(lim({ used_items: 10, can_add: false }), caps)).toEqual({ state: "blocked", reason: "full" });
    expect(addGate(lim({ used_bytes: 1e8, can_add: false }), caps)).toEqual({ state: "blocked", reason: "storage" });
    expect(addGate(lim(), caps, { readOnly: true })).toEqual({ state: "blocked", reason: "storage" });
    expect(addGate(lim({ can_add: false }), caps)).toEqual({ state: "blocked", reason: "full" });
    expect(addGate(lim(), { ...caps, available: false, requiresPlan: "pro" })).toEqual({ state: "blocked", reason: "plan", plan: "pro" });
  });
  it("never 'back tomorrow' from the clips of the day: no clips left today does not stop adding to My media (unlimited accounts, and everyone: raw adds take no clip)", () => {
    expect(addGate(lim(), { ...caps, available: false, clipsLeftToday: 0 })).toEqual({ state: "ok" });
    expect(addGate(lim(), { ...caps, clipsPerDay: 500, clipsLeftToday: 0 })).toEqual({ state: "ok" });
  });
  it("the server's own numbers decide, not the plan's: an unlimited account (limit 5000) is open however many videos it has", () => {
    expect(addGate(lim({ limit_items: 5000, used_items: 900, limit_bytes: 1e12, used_bytes: 5e10 }), caps)).toEqual({ state: "ok" });
  });
  it("the limit lines: the library's own sentence, with Pro only when the plan can change", () => {
    const g = (reason: "full" | "storage" | "plan", plan?: string): Extract<AddGate, { state: "blocked" }> => ({ state: "blocked", reason, plan });
    const s = (can: boolean) => ({ videos: lim(), can_upgrade: can });
    expect(blockedWords(g("full"), en, s(true) as any)).toBe("Your videos are full (10 videos). Pro holds more. You can also delete some.");
    expect(blockedWords(g("full"), en, s(false) as any)).toBe("Your videos are full (10 videos). You can delete some to add more.");
    expect(blockedWords(g("storage"), en, null)).toContain("storage is full");
    expect(blockedWords(g("plan", "pro"), en, null, "Pro")).toBe("Adding videos needs the Pro plan.");
  });
});

describe("lengths and sound of an original", () => {
  it("seconds up to a minute, then minutes and seconds, in both languages", () => {
    expect(durationWords(4, en)).toBe("4 seconds"); expect(durationWords(59.6, en)).toBe("1 min 0 s"); expect(durationWords(155, en)).toBe("2 min 35 s"); expect(durationWords(155, es)).toBe("2 min 35 s");
    expect(formatDuration(155)).toBe("2:35");
  });
  it("an original says 'has sound'; an older 5-second copy says 'sound kept'", () => {
    expect(soundShown({ original: true, hasAudio: true, sound: false })).toBe(true);
    expect(soundShown({ original: true, hasAudio: false, sound: false })).toBe(false);
    expect(soundShown({ hasAudio: true, sound: false })).toBe(false);
    expect(soundShown({ hasAudio: true, sound: true })).toBe(true);
    expect(tileLabel(video({ original: true, hasAudio: true, duration: 75 }), "en", en)).toBe("Video, 1 min 15 s, with sound, July 14, 2026. Waves roll onto a beach.");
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
  it("an original keeps its facts, the per-file limits come with the summary, and the defaults hold when an older server sends none", () => {
    expect(parsePhoto({ id: "v", kind: "video", added: "x", duration: 154.2, has_audio: true, original: true, used_seconds: 5, thumb_url: "https://t" })).toMatchObject({ original: true, usedSeconds: 5, duration: 154.2 });
    expect(parseVideoLimits({ enabled: true, limit_items: 10, can_add: true, max_file_bytes: 20000000000, max_seconds: 14400, used_seconds: 5 })).toMatchObject({ maxFileBytes: 20000000000, maxSeconds: 14400, usedSeconds: 5 });
    expect(parseVideoLimits({ enabled: true, can_add: true })).toMatchObject({ maxFileBytes: 20_000_000_000, maxSeconds: 14400, usedSeconds: 15 });
  });
  it("a video keeps its length, sound and one-line description; a photo has none of them", () => {
    expect(parsePhoto({ id: "v", kind: "video", added: "x", duration: 4.2, has_audio: true, sound: true, description: "  Waves.  ", thumb_url: "https://t" })).toMatchObject({ kind: "video", duration: 4.2, hasAudio: true, sound: true, description: "Waves." });
    const p = parsePhoto({ id: "p", added: "x", duration: 9, description: "no" })!;
    expect(p.kind).toBe("photo"); expect(p.duration).toBeUndefined(); expect(p.description).toBeUndefined();
  });
});
