// The library calls for videos (docs/MEDIA_VIDEOS_2026-11-28.md section 7): every list, search and collection call carries `kind`; counts, video limits, the single item with its link and
// lines, keep a clip, delete photos and videos together. A fake fetch stands in for the server.
import { afterEach, describe, expect, it, vi } from "vitest";
vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));
vi.mock("./config", () => ({ API_BASE: "https://api.test" }));
import { deletePhotos, getItem, getPhoto, keepClip, listItems, listQueryString, parseCounts, parseKeep, parseLines, parseSearch, parseSummary, parseVideoLimits, searchLibrary, searchPhotos } from "./library";

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const stub = (...answers: Response[]) => { const m = vi.fn(); for (const a of answers) m.mockResolvedValueOnce(a); m.mockResolvedValue(reply({})); vi.stubGlobal("fetch", m); return m; };
const url = (m: ReturnType<typeof vi.fn>, i = 0) => new URL(m.mock.calls[i][0]);
const sent = (m: ReturnType<typeof vi.fn>, i = 0) => JSON.parse(m.mock.calls[i][1].body);
afterEach(() => vi.unstubAllGlobals());

describe("every list and search call sends the kind", () => {
  it("the list always has `kind` (all by default; photo, video, all as asked) and `counts=1` only when asked", async () => {
    expect(new URLSearchParams(listQueryString()).get("kind")).toBe("all");
    expect(new URLSearchParams(listQueryString({ kind: "video", counts: true, collection: "c1", cursor: "x" })).toString()).toBe("limit=60&kind=video&cursor=x&collection=c1&counts=1");
    const m = stub(reply({ items: [{ id: "v", kind: "video", added: "x", duration: 4 }, { id: "p", added: "x" }], cursor: "n", counts: { photo: 1, video: 1, all: 2, exact: true } }));
    const r = await listItems({ kind: "video", counts: true });
    expect(url(m).pathname).toBe("/users/u1/library/items"); expect(url(m).searchParams.get("kind")).toBe("video"); expect(url(m).searchParams.get("counts")).toBe("1");
    expect(r.items.map((i) => i.kind)).toEqual(["video", "photo"]); expect(r.cursor).toBe("n"); expect(r.counts).toEqual({ photo: 1, video: 1, all: 2, exact: true });
    const m2 = stub(reply({ items: [] })); await listItems(); expect(url(m2).searchParams.get("kind")).toBe("all"); expect(url(m2).searchParams.has("counts")).toBe(false);
  });
  it("search carries kind and returns the counts of what the question matched", async () => {
    const m = stub(reply({ items: [{ id: "v", kind: "video", added: "x" }], understood: { chips: [{ kind: "topic", label: "cat" }] }, mode: "semantic", counts: { photo: 2, video: 1, all: 3, exact: true } }));
    const r = await searchLibrary("cat on the sofa", { kind: "video", drop: ["cat"] });
    expect(sent(m)).toMatchObject({ query: "cat on the sofa", kind: "video", drop: ["cat"] });
    expect(r?.counts).toEqual({ photo: 2, video: 1, all: 3, exact: true }); expect(r?.items[0].kind).toBe("video");
    const m2 = stub(reply({ items: [] })); await searchPhotos("x"); expect(sent(m2).kind).toBe("all");
  });
});

describe("summary: counts and the room for videos", () => {
  const base = { plan: "pro", limit_bytes: 1e11, used_bytes: 5, count: 3 };
  it("counts come from `counts`; without them the photos alone; `count` stays photos", () => {
    expect(parseSummary({ ...base, counts: { photo: 120, video: 8, all: 128 } })!.counts).toEqual({ photo: 120, video: 8, all: 128 });
    expect(parseSummary(base)!.counts).toEqual({ photo: 3, video: 0, all: 3 });
    expect(parseSummary({ ...base, counts: { photo: 1, video: 2 } })!.counts.all).toBe(3);
    expect(parseSummary({ ...base, counts: { photo: 120, video: 8, all: 128 } })!.count).toBe(3);
  });
  it("videos {enabled, paused, limits, can_add}: not enabled or missing means off; paused is never addable", () => {
    expect(parseSummary(base)!.videos).toMatchObject({ enabled: false, can_add: false });
    expect(parseVideoLimits({ enabled: true, paused: false, limit_items: 500, used_items: 8, limit_bytes: 5e9, used_bytes: 4e7, can_add: true })).toMatchObject({ enabled: true, paused: false, limit_items: 500, used_items: 8, limit_bytes: 5e9, used_bytes: 4e7, can_add: true });
    expect(parseVideoLimits({ enabled: true, paused: true, can_add: true }).can_add).toBe(false);
    expect(parseVideoLimits({ enabled: false, can_add: true })).toMatchObject({ enabled: false, can_add: false });
  });
  it("a collection carries its counts by kind", () => { expect(parseSummary({ ...base, collections: [{ id: "c", name: "Holiday", count: 4, counts: { photo: 3, video: 1, all: 4 } }] })!.collections[0].counts).toEqual({ photo: 3, video: 1, all: 4 }); });
  it("counts and lines are read leniently", () => {
    expect(parseCounts("x")).toBeUndefined(); expect(parseCounts({ photo: -2, video: "a" })).toEqual({ photo: 0, video: 0, all: 0 });
    expect(parseLines(["A", " B ", "", 3, { text: "C" }, { line: "D" }, "E", "F"])).toEqual(["A", "B", "C", "D", "E"]); expect(parseLines(undefined)).toEqual([]);
    expect(parseSearch({ items: [], counts: { photo: 1, video: 1, all: 2 } }).counts).toEqual({ photo: 1, video: 1, all: 2 });
  });
});

describe("one item: the signed link and the lines", () => {
  it("a video gives its mp4 link and the per-second lines; a photo its picture link; no link means nothing to show", async () => {
    stub(reply({ item: { id: "v", kind: "video", added: "x", duration: 4, url: "https://m/v.mp4", lines: ["Waves reach the shore", "Foam spreads"] } }));
    const d = await getItem("v");
    expect(d).toMatchObject({ url: "https://m/v.mp4", lines: ["Waves reach the shore", "Foam spreads"], item: { kind: "video", duration: 4 } });
    stub(reply({ id: "p", added: "x", url: "https://m/p.jpg" })); expect(await getPhoto("p")).toMatchObject({ id: "p", kind: "photo", url: "https://m/p.jpg" });
    stub(reply({ item: { id: "v", kind: "video", added: "x" } })); expect(await getItem("v")).toBeNull();
    stub(reply({}, 404)); expect(await getItem("v")).toBeNull();
  });
});

describe("keep a clip in My media: POST /library/items { clip_id }", () => {
  it("sends the clip id (and the capture time when there is one) and reads added or duplicate with the item", async () => {
    const m = stub(reply({ status: "added", item: { id: "lib1", kind: "video", added: "x", duration: 4, thumb_url: "https://t" } }));
    const r = await keepClip("clip1");
    expect(url(m).pathname).toBe("/users/u1/library/items"); expect(m.mock.calls[0][1].method).toBe("POST"); expect(sent(m)).toEqual({ clip_id: "clip1" });
    expect(r).toMatchObject({ ok: true, status: "added", item: { id: "lib1", kind: "video" } });
    const m2 = stub(reply({ status: "duplicate", item: { id: "lib1", kind: "video", added: "x" } })); expect(await keepClip("clip1", "2026-07-14T10:00:00")).toMatchObject({ ok: true, status: "duplicate" }); expect(sent(m2)).toEqual({ clip_id: "clip1", taken: "2026-07-14T10:00:00" });
  });
  it("one answer per row of the spec: 400 clip_not_ready, 402 videos full or storage full, 403 plan, 503 paused, 502 keep_failed", () => {
    expect(parseKeep(400, { code: "clip_not_ready" })).toMatchObject({ ok: false, kind: "not_ready", retry: false });
    expect(parseKeep(402, { code: "library_videos_full", message: "Your videos are full (10 videos).", requires_plan: "pro" })).toMatchObject({ kind: "videos_full", message: "Your videos are full (10 videos).", canUpgrade: true, retry: false });
    expect(parseKeep(402, { code: "storage_full" })).toMatchObject({ kind: "storage_full", retry: false });
    expect(parseKeep(403, { code: "video_upload_plan", requires_plan: "pro" })).toMatchObject({ kind: "plan", retry: false });
    expect(parseKeep(503, { code: "video_upload_paused" })).toMatchObject({ kind: "paused", retry: false });
    expect(parseKeep(502, { code: "keep_failed" })).toMatchObject({ kind: "keep_failed", retry: true });
    expect(parseKeep(503, {})).toMatchObject({ kind: "keep_failed", retry: true });   // busy: try again
    expect(parseKeep(500, null)).toMatchObject({ kind: "error", retry: true });
    expect(parseKeep(200, { status: "added" })).toEqual({ ok: true, status: "added", item: null });
  });
  it("a lost connection can be tried again", async () => { vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline"))); expect(await keepClip("c")).toMatchObject({ ok: false, kind: "network", retry: true }); });
});

describe("delete photos and videos together", () => {
  it("one list of ids, at most 100 per call", async () => {
    const m = stub(reply({}), reply({}));
    expect(await deletePhotos([...Array.from({ length: 100 }, (_, i) => `p${i}`), "v1"])).toBe(true);
    expect(url(m, 0).pathname).toBe("/users/u1/library/items/delete"); expect(sent(m, 0).ids).toHaveLength(100); expect(sent(m, 1).ids).toEqual(["v1"]);
    stub(reply({}, 500)); expect(await deletePhotos(["p1", "v1"])).toBe(false);
  });
});
