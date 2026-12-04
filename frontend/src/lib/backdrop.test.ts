// R485 (docs/BACKGROUND_PICKER_R485.md): the Background choice: what the server offers, what is sent, the size rule of an own picture, the preview's geometry and the
// one-picture upload, all without a browser or a network.
import { describe, expect, it } from "vitest";
import { AUTO_BACKDROP, addOwnPicture, backdropKey, backdropRequest, labelOf, normalizeBackdrop, ownFromLibrary, parseBackdrop, previewLayout, shownFor, sizeVerdict, thumbnailFor } from "./backdrop";
import type { BackdropCaps, OwnDeps } from "./backdrop";
import { buildOptions, parseCapabilities } from "./create";
import type { QueueDeps } from "./upload";
import { BACKDROP_FIXTURE, BACKDROP_JPEG, BACKDROP_SHAPES } from "./backdrop.fixture";

const JPEG = BACKDROP_JPEG, SHAPES = BACKDROP_SHAPES;
const caps = parseBackdrop({ backdrop: BACKDROP_FIXTURE })!;
const MID = "0123456789abcdef";
const own = { media: MID, from: "upload" as const, url: "blob:x", w: 1600, h: 1200 };

describe("what the server offers", () => {
  it("the five backdrops in the server's order with a picture per frame shape, Automatic and My own picture", () => {
    expect(caps.options.map((o) => o.id)).toEqual(["office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"]);
    expect(caps.options.map((o) => o.label)).toEqual(["Office", "Glass meeting room", "Home office", "Loft", "Studio"]);
    for (const o of caps.options) expect(Object.keys(o.thumbnails).sort()).toEqual([...SHAPES].sort());
    expect(caps.custom).toMatchObject({ minShortSide: 360, softShortSide: 720, safe: 0.88 });
    expect(Object.keys(caps.stage).sort()).toEqual([...SHAPES].sort());
  });
  it("a server that says nothing, or says not available, draws nothing", () => {
    expect(parseBackdrop(undefined)).toBeUndefined(); expect(parseBackdrop({})).toBeUndefined();
    expect(parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, available: false } })).toBeUndefined();
    expect(parseBackdrop({ backdrop: { available: true, options: [] } })).toBeUndefined();
  });
  it("My own picture is offered only when the server says so", () => {
    expect(parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, custom: { ...BACKDROP_FIXTURE.custom, available: false } } })!.custom).toBeNull();
  });
  it("a picture from the server is drawn only when it is an image data URI or https; junk ids are dropped", () => {
    const c = parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, options: [{ id: "office_bright", label: "Office", thumbnails: { "16:9": "javascript:alert(1)", "9:16": JPEG } }, { id: "auto", label: "x" }, { id: "custom", label: "x" }, { id: "Bad Id", label: "x" }, { id: "no_label" }] } })!;
    expect(c.options).toHaveLength(1); expect(c.options[0].thumbnails).toEqual({ "9:16": JPEG });
  });
  it("the capabilities carry it into the form, and stay as they were without it", () => {
    const base = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1 }], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1] } };
    expect(parseCapabilities({ ...base, looks: { backdrop: BACKDROP_FIXTURE } })!.backdrop!.options).toHaveLength(5);
    expect("backdrop" in parseCapabilities(base)!).toBe(false);
  });
});

describe("what is sent", () => {
  it("Automatic sends nothing at all", () => {
    expect(backdropRequest(AUTO_BACKDROP, caps)).toEqual({}); expect(backdropRequest(null, caps)).toEqual({}); expect(backdropRequest({ id: "office_bright" }, undefined)).toEqual({});
  });
  it("a backdrop is sent by its id; one the server no longer lists goes back to Automatic", () => {
    expect(backdropRequest({ id: "coworking_loft" }, caps)).toEqual({ backdrop: "coworking_loft" });
    expect(backdropRequest({ id: "beach" }, caps)).toEqual({}); expect(normalizeBackdrop({ id: "beach" }, caps)).toEqual(AUTO_BACKDROP);
  });
  it("an own picture is sent with its id and where it came from, and only once it has an id", () => {
    expect(backdropRequest({ id: "custom", own }, caps)).toEqual({ backdrop: { id: "custom", media: MID, from: "upload" } });
    expect(backdropRequest({ id: "custom" }, caps)).toEqual({});
    expect(backdropRequest({ id: "custom", own: { ...own, media: "nope" } }, caps)).toEqual({});
    const noCustom = parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, custom: { available: false } } })!;
    expect(backdropRequest({ id: "custom", own }, noCustom)).toEqual({});
  });
  it("it is independent of the look and the cast: the look's own keys are untouched", () => {
    const c = parseCapabilities({ aspects: [{ id: "16:9", label: "L", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1 }], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1] }, looks: { backdrop: BACKDROP_FIXTURE } })!;
    const f = { text: "x", platform: "other", aspect: "16:9", resolution: "1080p", minutes: 1, captions: true, language: "auto", look: "auto" as const, scenes: "auto" as const, watermark: null, pick: { look: "auto", cast: "auto" as const, extras: [] } };
    const o = { ...buildOptions(f, c, true), ...backdropRequest({ id: "studio_neutral" }, c.backdrop) };
    expect(o.backdrop).toBe("studio_neutral"); expect("look" in o).toBe(false); expect("cast" in o).toBe(false);
  });
  it("the price check sees a change of background (an own picture is one attached picture)", () => {
    const keys = [backdropKey(AUTO_BACKDROP, caps), backdropKey({ id: "office_bright" }, caps), backdropKey({ id: "custom", own }, caps), backdropKey({ id: "custom", own: { ...own, media: "f".repeat(16) } }, caps)];
    expect(new Set(keys).size).toBe(4);
  });
});

describe("the tiles and the words", () => {
  it("the small picture has the video's frame shape; a missing shape falls back so a tile is never empty", () => {
    const o = { id: "x", label: "X", thumbnails: { "16:9": "a", "9:16": "b" } };
    expect(thumbnailFor(o, "9:16")).toBe("b"); expect(thumbnailFor(o, "4:5")).toBe("a"); expect(thumbnailFor({ ...o, thumbnails: { "1:1": "c" } }, "9:16")).toBe("c");
    expect(thumbnailFor({ ...o, thumbnails: {} }, "9:16")).toBeUndefined();
  });
  it("the pill names the choice", () => {
    const words = { auto: "Automatic", custom: "My own picture" };
    expect(labelOf(AUTO_BACKDROP, caps, words)).toBe("Automatic"); expect(labelOf({ id: "meeting_glass" }, caps, words)).toBe("Glass meeting room"); expect(labelOf({ id: "custom", own }, caps, words)).toBe("My own picture");
  });
  it("what a look does with a background is said honestly", () => {
    expect(shownFor("cartoon")).toBe("stage"); expect(shownFor("real")).toBe("text"); expect(shownFor("whiteboard")).toBe("none"); expect(shownFor("auto")).toBe("either");
  });
});

describe("an own picture: the size rule", () => {
  it("too small is refused, small is used with a note, the rest is fine (the server's numbers)", () => {
    expect([[359, 2000], [360, 360], [719, 4000], [720, 720], [4000, 3000]].map(([w, h]) => sizeVerdict(w, h, caps))).toEqual(["too_small", "soft", "soft", "ok", "ok"]);
    expect(sizeVerdict(NaN, 100, caps)).toBe("too_small");
  });
  it("a picture from My media: a photo only, with the same size rule", () => {
    expect(ownFromLibrary({ id: MID, kind: "photo", thumb_url: "https://x/t.jpg", w: 2048, h: 1365 }, caps)).toEqual({ ok: true, soft: false, own: { media: MID, from: "library", url: "https://x/t.jpg", w: 2048, h: 1365 } });
    expect(ownFromLibrary({ id: MID, kind: "video", thumb_url: "u", w: 1920, h: 1080 }, caps)).toEqual({ ok: false, reason: "unsupported" });
    expect(ownFromLibrary({ id: MID, kind: "photo", thumb_url: "u", w: 300, h: 300 }, caps)).toEqual({ ok: false, reason: "too_small" });
    expect(ownFromLibrary({ id: MID, kind: "photo", thumb_url: "u", w: 500, h: 400 }, caps)).toMatchObject({ ok: true, soft: true });
  });
});

describe("the preview: the picture whole, never stretched, never cut", () => {
  const SAMPLES: Record<string, [number, number]> = { wide_strip: [3200, 800], tall: [1080, 2400], square: [1600, 1600], low_res: [480, 400], same_shape: [1920, 1080] };
  for (const [name, [w, h]] of Object.entries(SAMPLES)) for (const aspect of SHAPES) {
    it(`${name} in ${aspect}`, () => {
      const lay = previewLayout(aspect, caps, { w, h }), p = lay.picture!;
      const shown = (p.width / 100) * lay.ratio / (p.height / 100);   // the shape the box has on screen
      expect(Math.abs(shown - w / h) / (w / h)).toBeLessThan(0.001);   // its own shape
      expect(p.left).toBeGreaterThanOrEqual(0); expect(p.top).toBeGreaterThanOrEqual(0); expect(p.left + p.width).toBeLessThanOrEqual(100.0001); expect(p.top + p.height).toBeLessThanOrEqual(100.0001);   // whole, inside the frame
      expect(Math.abs(p.left * 2 + p.width - 100)).toBeLessThan(0.001); expect(Math.abs(p.top * 2 + p.height - 100)).toBeLessThan(0.001);   // centred
      expect(Math.max(p.width, p.height)).toBeGreaterThan(98);   // as large as that allows
    });
  }
  it("the board and the character stand where the server's stage puts them, in every shape", () => {
    for (const aspect of SHAPES) {
      const lay = previewLayout(aspect, caps), st = BACKDROP_FIXTURE.stage[aspect];
      expect(lay.picture).toBeNull();
      expect(lay.board!.left).toBeCloseTo(st.board[0] * 100); expect(lay.board!.height).toBeCloseTo((st.board[3] - st.board[1]) * 100);
      expect(lay.figure!.bottom).toBeCloseTo((1 - st.ground) * 100); expect(lay.figure!.height).toBeCloseTo(st.figure[1] * 100);
      expect(lay.figure!.bottom + lay.figure!.height).toBeLessThanOrEqual(100);
    }
    expect(previewLayout("16:9", { ...caps, stage: {} }).board).toBeNull();
  });
});

describe("an own picture from this device: one upload through the Create upload road", () => {
  const file = (name = "room.jpg") => new File([new Uint8Array(1200)], name, { type: "image/jpeg" });
  const queue = (over: Partial<QueueDeps> = {}, log: string[] = []): QueueDeps => ({
    prepare: async () => { log.push("prepare"); return { blob: new Blob([new Uint8Array(900)]), sha256: "a".repeat(64), meta: {} }; },
    requestSlot: async () => { log.push("slot"); return { ok: true, slot: { status: "upload", id: MID, url: "https://s3/x", fields: {} } }; },
    post: async () => { log.push("post"); return { ok: true }; },
    sleep: async () => {}, maxAttempts: 1, ...over,
  });
  const deps = (size: { w: number; h: number } | null, q: QueueDeps): OwnDeps => ({ measure: async () => size, queue: q, objectUrl: () => "blob:preview" });

  it("uploads once and answers with the id, the size and a preview address", async () => {
    const log: string[] = [];
    expect(await addOwnPicture(file(), caps, deps({ w: 1600, h: 1200 }, queue({}, log)))).toEqual({ ok: true, soft: false, own: { media: MID, from: "upload", url: "blob:preview", w: 1600, h: 1200 } });
    expect(log).toEqual(["prepare", "slot", "post"]);
  });
  it("a picture that is too small is refused BEFORE anything is uploaded", async () => {
    const log: string[] = [];
    expect(await addOwnPicture(file(), caps, deps({ w: 320, h: 240 }, queue({}, log)))).toEqual({ ok: false, reason: "too_small" });
    expect(log).toEqual([]);
  });
  it("a small picture is used and flagged soft", async () => {
    expect(await addOwnPicture(file(), caps, deps({ w: 480, h: 400 }, queue()))).toMatchObject({ ok: true, soft: true });
  });
  it("a file that is not a readable picture says so (before and after the browser tried)", async () => {
    expect(await addOwnPicture(file("notes.pdf"), caps, deps(null, queue()))).toEqual({ ok: false, reason: "unsupported" });
    expect(await addOwnPicture(file(), caps, deps({ w: 1600, h: 1200 }, queue({ prepare: async () => null })))).toEqual({ ok: false, reason: "unsupported" });
  });
  it("a failed upload or a refused slot is a plain failure, never a half choice", async () => {
    expect(await addOwnPicture(file(), caps, deps({ w: 1600, h: 1200 }, queue({ post: async () => ({ ok: false, code: "failed" }) })))).toEqual({ ok: false, reason: "failed" });
    expect(await addOwnPicture(file(), caps, deps({ w: 1600, h: 1200 }, queue({ requestSlot: async () => ({ ok: true, slot: { status: "rejected" } }) })))).toEqual({ ok: false, reason: "failed" });
  });
});
