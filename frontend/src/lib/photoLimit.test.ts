import { afterEach, describe, expect, it } from "vitest";
import { mediaExtras, parseCapabilities } from "./create";
import { maxSelect, selectAll } from "./library";
import { DEFAULT_MAX_PHOTOS, maxVideoPhotos, nearLimit, photoLimitOf, setPhotoLimit } from "./photoLimit";

const caps = (extra: Record<string, unknown>) => ({
  aspects: [{ id: "16:9", label: "Landscape", ready: true, beta: false }], resolutions: [{ id: "1080p", label: "1080p" }], platforms: [], languages: [],
  lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1, 2, 3] }, ...extra,
});

afterEach(() => { setPhotoLimit(); });

describe("the photo limit follows the server (R230)", () => {
  it("is the plan's number, never above the technical maximum, and the technical maximum (500) while the server says nothing", () => {
    expect(maxVideoPhotos()).toBe(DEFAULT_MAX_PHOTOS);
    expect(photoLimitOf(300, 30)).toBe(30);
    expect(photoLimitOf(300, 200)).toBe(200);
    expect(photoLimitOf(300, 999)).toBe(300);
    expect(photoLimitOf(300, undefined)).toBe(300);
    expect(photoLimitOf(undefined, undefined)).toBe(500);
    expect(photoLimitOf("x", -4)).toBe(500);                       // garbage is "not said"
    expect(photoLimitOf(100, 10)).toBe(10);                        // an older server: its own plan number now counts (Free 10)
  });
  it("reading the capabilities sets it for the whole page (composer, My media, request body)", () => {
    parseCapabilities(caps({ max_photos: 300, plan_max_photos: 200 }));
    expect(maxVideoPhotos()).toBe(200);
    const direct = Array.from({ length: 150 }, (_, i) => `d${i}`), lib = Array.from({ length: 150 }, (_, i) => `l${i}`);
    const e = mediaExtras(direct, lib) as any;
    expect(e.media).toHaveLength(150); expect(e.library_media).toHaveLength(50);   // 200 together
    expect(selectAll(Array.from({ length: 400 }, (_, i) => `p${i}`)).ids).toHaveLength(200);
    expect(maxSelect()).toBe(200);
    parseCapabilities(caps({ max_photos: 300, plan_max_photos: 300 }));            // an unlimited account
    expect(maxVideoPhotos()).toBe(300);
  });
  it("shows 'n of max' only near the limit", () => {
    expect(nearLimit(84, 200)).toBe(false); expect(nearLimit(160, 200)).toBe(true); expect(nearLimit(0, 200)).toBe(false); expect(nearLimit(25, 30)).toBe(true);
  });
});
