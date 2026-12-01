// R315: the pure rules of the whole videos of Create (the web sends a recording exactly as the Android app does): what the server offers, which video goes whole, how it is named in the
// brief, the quote and the Create request, the four states of its tile, the words of a failure, and the "Attach your recording" title. Invented, neutral content only.
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));
vi.mock("./config", () => ({ API_BASE: "https://api.test", apiGateway: { brief: (u: string) => `https://api.test/users/${u}/videos/brief`, capabilities: (u: string) => `https://api.test/users/${u}/capabilities`, generateVideo: (u: string) => `https://api.test/users/${u}/videos/generate` } }));

import {
  WHOLE_DEFAULTS, blocksCreate, declaredWholeSeconds, isWhole, lengthWords, libraryRidesWhole, parseWholeCaps, prepareAfterCreate, routeOf, stopTitleKey, videoRoom, videosPendingExtra, wholeEntry,
  wholeFailureLine, wholeReasonKey, wholeStatus,
} from "./wholeRules";
import { fromWhole } from "./attachItems";
import { checkRequest, mediaExtras, parseBrief } from "./create";
import { translate } from "./i18n";
import { quoteBody } from "./quote";
import type { KeptTile } from "./rawVideos";
import { parseVideoUploadCaps } from "./videoClips";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const RAW = { enabled: true, available: true, clips_per_day: 10, clips_left_today: 9, clips_per_video: 500, max_bytes: 225 * 1048576, used_seconds: 15, api_url: "https://vid.example.com", prepare_after_create: true, whole_file: true,
  whole_file_limits: { max_bytes: 20_000_000_000, max_seconds: 14_400, light_seconds: 20, transient_days: 7, transient_bytes: 20_000_000_000, upload: "library_raw_multipart", flag: "transient" } };
const ON = parseWholeCaps(RAW);
const tile = (o: Partial<KeptTile> = {}): KeptTile => ({ key: "r1", name: "walk.mp4", bytes: 300_000_000, stage: "uploading", pct: 42, owned: false, ...o });

describe("what the server offers (capabilities.video_upload.whole_file)", () => {
  it("reads whole_file and its limits, the same fields the Android app reads", () => {
    expect(ON).toEqual({ wholeFile: true, maxBytes: 20_000_000_000, maxSeconds: 14_400, lightSeconds: 20, transientDays: 7, transientBytes: 20_000_000_000 });
    const c = parseVideoUploadCaps(RAW)!;
    expect(c.whole).toEqual(ON); expect(c.prepareAfterCreate).toBe(true);
  });
  it("a server without the field, or with the knob off, does not offer it; a missing limit keeps the default (20 GB, 4 h, 20 s, 7 days)", () => {
    expect(parseWholeCaps(undefined)).toEqual(WHOLE_DEFAULTS);
    expect(parseWholeCaps({ whole_file: false, whole_file_limits: RAW.whole_file_limits }).wholeFile).toBe(false);
    expect(parseWholeCaps({ whole_file: "yes" }).wholeFile).toBe(false);
    expect(parseWholeCaps({ whole_file: true, whole_file_limits: { light_seconds: 0, max_seconds: -1, max_bytes: "big" } })).toEqual({ ...WHOLE_DEFAULTS, wholeFile: true });
    expect(parseWholeCaps({ whole_file: true, whole_file_limits: { light_seconds: 30 } }).lightSeconds).toBe(30);   // the threshold is the server's number, never a constant of the page
    const older = parseVideoUploadCaps({ ...RAW, whole_file: undefined, whole_file_limits: undefined, prepare_after_create: undefined })!;
    expect(older.whole.wholeFile).toBe(false); expect(older.prepareAfterCreate).toBe(false);
  });
});

describe("the threshold: which video goes up whole", () => {
  it("longer than the light threshold goes whole; at the threshold or under keeps today's path", () => {
    expect(isWhole(ON, 20.01)).toBe(true); expect(isWhole(ON, 85)).toBe(true); expect(isWhole(ON, 3 * 3600)).toBe(true);
    expect(isWhole(ON, 20)).toBe(false); expect(isWhole(ON, 19.9)).toBe(false); expect(isWhole(ON, 4)).toBe(false);
  });
  it("a length the browser cannot read goes whole (it cannot be cut here either)", () => {
    expect(isWhole(ON, null)).toBe(true); expect(isWhole(ON, undefined)).toBe(true); expect(isWhole(ON, NaN)).toBe(true); expect(isWhole(ON, 0)).toBe(true);
  });
  it("never where the server does not say whole_file", () => {
    expect(isWhole({ ...ON, wholeFile: false }, 85)).toBe(false); expect(isWhole(null, 85)).toBe(false); expect(isWhole(undefined, null)).toBe(false);
  });
  it("the route: a long video whole, a short one a clip; with no clip left today a short one goes whole too (never refused for that); a type the library does not take keeps the clip path, which says why", () => {
    expect(routeOf(ON, { duration: 85, typeOk: true }, 5)).toBe("whole");
    expect(routeOf(ON, { duration: 12, typeOk: true }, 5)).toBe("clip");
    expect(routeOf(ON, { duration: 12, typeOk: true }, 0)).toBe("whole");
    expect(routeOf(ON, { duration: 85, typeOk: false }, 5)).toBe("clip");
    expect(routeOf({ ...ON, wholeFile: false }, { duration: 85, typeOk: true }, 0)).toBe("clip");
    expect(routeOf(null, { duration: null, typeOk: true }, 0)).toBe("clip");
  });
  it("how many videos may be attached: with whole files the day's clips do not close the door; a pause or a plan without videos still does", () => {
    expect(videoRoom({ wholeFile: true, gateOpen: true, clipRoom: 2, room: 40 })).toBe(40);
    expect(videoRoom({ wholeFile: true, gateOpen: false, gateReason: "quota", clipRoom: 0, room: 40 })).toBe(40);
    expect(videoRoom({ wholeFile: true, gateOpen: false, gateReason: "paused", clipRoom: 0, room: 40 })).toBe(0);
    expect(videoRoom({ wholeFile: true, gateOpen: false, gateReason: "plan", clipRoom: 0, room: 40 })).toBe(0);
    expect(videoRoom({ wholeFile: false, gateOpen: true, clipRoom: 2, room: 40 })).toBe(2);   // today's rule, unchanged
    expect(videoRoom({ wholeFile: false, gateOpen: false, gateReason: "quota", clipRoom: 0, room: 40 })).toBe(0);
  });
});

describe("how a whole video is named in the requests", () => {
  it("ready: a library video {id, start: 0, sound}; the sound follows the switch and whether the file has any", () => {
    expect(wholeEntry("a1b2c3d4e5f60718", true, true)).toEqual({ id: "a1b2c3d4e5f60718", start: 0, sound: true });
    expect(wholeEntry("a1b2c3d4e5f60718", true, undefined)).toEqual({ id: "a1b2c3d4e5f60718", start: 0, sound: true });
    expect(wholeEntry("a1b2c3d4e5f60718", true, false).sound).toBe(false);
    expect(wholeEntry("a1b2c3d4e5f60718", false, true).sound).toBe(false);
  });
  it("Create sends prepare_after_create next to a library VIDEO where the server prepares after Create, and never otherwise", () => {
    const lib = [wholeEntry("a1b2c3d4e5f60718", true, true)];
    expect(prepareAfterCreate(true, lib)).toEqual({ prepare_after_create: true });
    expect(prepareAfterCreate(false, lib)).toEqual({});
    expect(prepareAfterCreate(true, ["p1", "p2"])).toEqual({});   // photos only: plain ids
    expect(prepareAfterCreate(true, [])).toEqual({});
    expect({ ...mediaExtras([], lib), ...prepareAfterCreate(true, lib) }).toEqual({ library_media: [{ id: "a1b2c3d4e5f60718", start: 0, sound: true }], prepare_after_create: true });
  });
  it("a My media video longer than the threshold rides whole (no cut is made for it here); a short one, an older copy or a server without whole files keeps the cut", () => {
    const caps = { ...ON, prepareAfterCreate: true };
    expect(libraryRidesWhole(caps, { kind: "video", duration: 85 })).toBe(true);
    expect(libraryRidesWhole(caps, { kind: "video", duration: 20 })).toBe(false);
    expect(libraryRidesWhole(caps, { kind: "video" })).toBe(false);   // a length we do not know: today's path, which is always right
    expect(libraryRidesWhole(caps, { kind: "video", duration: 85, legacy: true })).toBe(false);
    expect(libraryRidesWhole(caps, { kind: "photo", duration: 85 })).toBe(false);
    expect(libraryRidesWhole({ ...caps, prepareAfterCreate: false }, { kind: "video", duration: 85 })).toBe(false);
    expect(libraryRidesWhole({ ...caps, wholeFile: false }, { kind: "video", duration: 85 })).toBe(false);
    expect(libraryRidesWhole(null, { kind: "video", duration: 85 })).toBe(false);
  });
  it("the quote: a whole video still on its way is declared with its REAL length; a ready one is a library entry", () => {
    expect(declaredWholeSeconds(85.4, 15)).toBe(85.4); expect(declaredWholeSeconds(null, 15)).toBe(15); expect(declaredWholeSeconds(0, 15)).toBe(15);
    const body = quoteBody({ minutes: 1, resolution: "1080p", media: [], library: [wholeEntry("a1b2c3d4e5f60718", true, true)], clips: [], declaredPhotos: 0, declaredVideos: [declaredWholeSeconds(185.2, 15)] });
    expect(body).toMatchObject({ library_media: [{ id: "a1b2c3d4e5f60718", start: 0, sound: true }], declared: { photos: 0, videos: [185] } });
  });
});

describe("the brief: videos_pending and the ready whole videos", () => {
  afterEach(() => vi.unstubAllGlobals());
  const item = (kind: string, status: string) => ({ kind, status });

  it("videos_pending counts attached videos with no id yet (waiting, uploading, preparing): never photos, never ready or failed ones; nothing when there are none; at most 100", () => {
    expect(videosPendingExtra([item("video", "uploading"), item("video", "waiting"), item("video", "preparing"), item("video", "ready"), item("video", "failed"), item("photo", "uploading")])).toEqual({ videos_pending: 3 });
    expect(videosPendingExtra([item("video", "ready"), item("photo", "waiting")])).toEqual({});
    expect(videosPendingExtra([])).toEqual({});
    expect(videosPendingExtra(Array.from({ length: 140 }, () => item("video", "uploading")))).toEqual({ videos_pending: 100 });
  });
  it("the body of the request check carries the ready whole video as library_media and videos_pending for the ones still going up", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: "ok", brief: {} }), { status: 200 })); vi.stubGlobal("fetch", fetchMock);
    const extra = { library_media: [wholeEntry("a1b2c3d4e5f60718", true, true)], ...videosPendingExtra([item("video", "ready"), item("video", "uploading"), item("video", "uploading")]) };
    await checkRequest("Keep my whole talk and add subtitles", { target_minutes: 2 }, [], extra, 3);
    const body = JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string);
    expect(body).toMatchObject({ prompt: "Keep my whole talk and add subtitles", media_count: 3, videos_pending: 2, library_media: [{ id: "a1b2c3d4e5f60718", start: 0, sound: true }], answers: [] });
    expect(Number.isInteger(body.videos_pending)).toBe(true);
  });
  it("with nothing pending the field is not sent at all (the request it always was)", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: "ok", brief: {} }), { status: 200 })); vi.stubGlobal("fetch", fetchMock);
    await checkRequest("A walk by the river", {}, [], { ...videosPendingExtra([item("video", "ready")]) }, 1);
    expect("videos_pending" in JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string)).toBe(false);
  });
});

describe("the request check says: attach your recording (reason needs_media)", () => {
  it("parseBrief keeps the reason and drops an empty suggestion", () => {
    expect(parseBrief(200, { status: "not_supported", reason: "needs_media", message: "For this, VideoMK needs your recording.", suggestion: "" })).toEqual({ status: "not_supported", reason: "needs_media", message: "For this, VideoMK needs your recording." });
    expect(parseBrief(200, { status: "not_supported", message: "m", suggestion: "   " })).toEqual({ status: "not_supported", message: "m" });
    expect(parseBrief(200, { status: "not_supported", message: "m", suggestion: "Try a recipe video." })).toEqual({ status: "not_supported", message: "m", suggestion: "Try a recipe video." });
    expect(parseBrief(200, { status: "not_supported", reason: "something_new", message: "m" })).toEqual({ status: "not_supported", message: "m" });   // an unknown reason is not a title
  });
  it("the title is 'Attach your recording' (es: 'Adjunta tu grabación'), not 'We can't make this one'; every other stop keeps its title", () => {
    expect(stopTitleKey("not_supported", "needs_media")).toBe("create.needs_media_title");
    expect(en(stopTitleKey("not_supported", "needs_media"))).toBe("Attach your recording");
    expect(es(stopTitleKey("not_supported", "needs_media"))).toBe("Adjunta tu grabación");
    expect(stopTitleKey("not_supported")).toBe("create.cant_make_title");
    expect(stopTitleKey("blocked", "needs_media")).toBe("create.cant_make_title");
    expect(stopTitleKey("paused", "needs_media")).toBe("create.paused_title");
  });
});

describe("the tile: the same four states as on Android", () => {
  it("waiting, uploading with the real share of the bytes, preparing while the server works, ready, did not upload", () => {
    expect(wholeStatus("waiting", 0)).toEqual({ status: "waiting", pct: 0 });
    expect(wholeStatus("uploading", 42.4)).toEqual({ status: "uploading", pct: 42 });
    expect(wholeStatus("uploading", 250)).toEqual({ status: "uploading", pct: 99 });   // never 100 before the server has it
    expect(wholeStatus("processing", 100)).toEqual({ status: "preparing", pct: 0 });
    expect(wholeStatus("saving", 100)).toEqual({ status: "preparing", pct: 0 });
    expect(wholeStatus("ready", 100)).toEqual({ status: "ready", pct: 100 });
    expect(wholeStatus("failed", 37)).toEqual({ status: "failed", pct: 0 });
  });
  it("as an item of the attached area: a video of this computer, with its length, its picture and Try again only when that can help", () => {
    expect(fromWhole(tile({ duration: 85, poster: "blob:p" }), "v3")).toEqual({ id: "v3", kind: "video", source: "device", thumb: "blob:p", name: "walk.mp4", duration: 85, pct: 42, status: "uploading" });
    expect(fromWhole(tile({ stage: "ready", pct: 100, libraryId: "a1b2c3d4e5f60718", owned: true }), "v3")).toMatchObject({ id: "v3", status: "ready", pct: 100 });
    expect(fromWhole(tile({ stage: "failed", failure: { kind: "upload", retry: true } }), "v3")).toMatchObject({ status: "failed", retry: true, reason: "cx.item.up_failed" });
    expect(fromWhole(tile({ stage: "failed", failure: { kind: "too_big", retry: false } }), "v3")).toMatchObject({ status: "failed", retry: false, reason: "cx.item.wf_too_big" });
  });
  it("every reason is a sentence both languages have", () => {
    for (const kind of ["too_big", "too_long", "type", "empty", "bad_request", "plan", "paused", "adds", "full", "storage", "transient_full", "upload", "processing", "rejected", "error"]) {
      const k = wholeReasonKey({ kind });
      expect(en(k), kind).not.toBe(k); expect(es(k), kind).not.toBe(k);
    }
    expect(wholeReasonKey(undefined)).toBe("cx.item.up_failed");
  });
});

describe("the one line under the prompt when a whole video cannot be used", () => {
  const v = { bytes: 24_600_000_000, duration: 5 * 3600 + 10 * 60 };
  it("too big says this file's size and the most we take; too long its length and the longest", () => {
    expect(wholeFailureLine({ kind: "too_big", retry: false, size: 24_600_000_000, max: 20_000_000_000 }, v, ON, en)).toBe("This video is 24.6 GB. The most we can use is 20 GB.");
    expect(wholeFailureLine({ kind: "too_big", retry: false }, v, ON, es)).toBe("Este video pesa 24.6 GB. Lo máximo que podemos usar es 20 GB.");
    expect(wholeFailureLine({ kind: "too_long", retry: false }, v, ON, en)).toBe("This video is 5 h 10 min. The most we can use is 4 h.");
    expect(wholeFailureLine({ kind: "too_long", retry: false }, v, ON, es)).toBe("Este video dura 5 h 10 min. Lo máximo que podemos usar es 4 h.");
    expect(wholeFailureLine({ kind: "too_long", retry: false, message: "Too long for now." }, { bytes: 1 }, ON, en)).toBe("Too long for now.");   // the server measured it: its own sentence
  });
  it("too many whole videos waiting (402 transient_full): the app's own words in both languages", () => {
    expect(wholeFailureLine({ kind: "transient_full", retry: true, message: "Too many videos waiting to be used." }, v, ON, en)).toBe("You have a lot of videos waiting to be used. Try again after your video is made.");
    expect(wholeFailureLine({ kind: "transient_full", retry: true }, v, ON, es)).toBe("Tienes muchos videos esperando ser usados. Vuelve a intentarlo cuando tu video esté listo.");
  });
  it("a limit the server worded is shown as it is; a lost connection or a slow server says nothing here (the tile and Try again do)", () => {
    expect(wholeFailureLine({ kind: "plan", retry: false, message: "Videos are part of Pro." }, v, ON, en)).toBe("Videos are part of Pro.");
    expect(wholeFailureLine({ kind: "paused", retry: true }, v, ON, en)).toBe(en("cx.item.not_allowed"));
    expect(wholeFailureLine({ kind: "type", retry: false }, v, ON, en)).toBe(en("cx.item.unreadable"));
    expect(wholeFailureLine({ kind: "upload", retry: true }, v, ON, en)).toBeNull();
    expect(wholeFailureLine({ kind: "processing", retry: true }, v, ON, en)).toBeNull();
    expect(wholeFailureLine({ kind: "error", retry: true }, v, ON, en)).toBeNull();
    expect(wholeFailureLine(undefined, v, ON, en)).toBeNull();
  });
  it("lengths in the words of the time line", () => {
    expect(lengthWords(40, en)).toBe("1 min"); expect(lengthWords(12 * 60, en)).toBe("12 min"); expect(lengthWords(4 * 3600, en)).toBe("4 h"); expect(lengthWords(5 * 3600 + 601, en)).toBe("5 h 11 min");
  });
  it("no sentence says check, scan, verify, safe or review", () => {
    for (const k of ["cx.wf.too_big", "cx.wf.too_long", "cx.wf.full", "cx.wf.failed", "cx.wf.take_out", "cx.item.wf_too_big", "cx.item.wf_too_long", "create.needs_media_title"])
      for (const say of [en, es]) expect(/check|scan|verif|safe|review|segur|revis|analiz/i.test(say(k, { size: "1 GB", max: "2 GB", length: "1 min" })), k).toBe(false);
  });
});

describe("a recording that is attached is never left out silently", () => {
  it("Create does not start while a whole video did not upload; waiting, going up or ready ones do not stop it here (Create waits for the uploads by itself)", () => {
    expect(blocksCreate([{ stage: "ready" }, { stage: "failed" }])).toBe(true);
    expect(blocksCreate([{ stage: "ready" }, { stage: "uploading" }, { stage: "processing" }, { stage: "waiting" }])).toBe(false);
    expect(blocksCreate([])).toBe(false);
    expect(en("cx.wf.failed")).toBe("A video didn't upload. Try again, or remove it.");
    expect(es("cx.wf.failed")).toBe("Un video no se subió. Reinténtalo o quítalo.");
  });
});
