// R315: a recording goes up WHOLE from the browser, at the wire: the REAL network code (lib/rawVideoDeps.ts: the library's routes through fetch, the parts through XMLHttpRequest) against a
// fake library and a fake S3. What is checked: the slot asks for `transient: true`, the file is sliced into the slot's parts and never sent as one body, a part that fails is sent again and
// only that part, Try again and fresh links carry on from the next missing part, the statuses of the poll, what a ready video is in the queue, and what removing one may delete.
// The routing of an attached video (whole or clip) is at the end. Invented content: the "video" is 20 numbered bytes.
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));
vi.mock("./config", () => ({ API_BASE: "https://api.test", apiGateway: {} }));

import { ClipPrep } from "./clipPrep";
import type { ClipInput } from "./videoClips";
import { parseVideoUploadCaps } from "./videoClips";
import type { Probe } from "./localVideo";
import { wholeVideoDeps } from "./rawVideoDeps";
import { PART_TRIES, RawAdder, UPLOADS_AT_ONCE, parsePoll, parseSlotAnswer, parseSlotError, rawContentType } from "./rawVideos";
import type { Probed, RawDeps } from "./rawVideos";
import { parseWholeCaps, routeOf } from "./wholeRules";

const S3 = "https://vmk-media.s3.eu-west-1.amazonaws.com";
const LIB = "https://api.test/users/u1/library";
const bytes = (n: number, from = 0) => Uint8Array.from({ length: n }, (_, i) => (from + i) % 251);
const video = (name = "talk.mp4", size = 20, type = "video/mp4") => new File([bytes(size)], name, { type });
const until = async (ok: () => boolean) => { for (let i = 0; i < 4000 && !ok(); i++) await new Promise((r) => setTimeout(r, 0)); if (!ok()) throw new Error("did not settle"); };
const libItem = (id: string, o: Record<string, unknown> = {}) => ({ id, kind: "video", original: true, added: "2026-12-01T10:00:00Z", w: 1080, h: 1920, bytes: 20, duration: 85, has_audio: true, thumb_url: `https://t.example/${id}.jpg`, collections: [], transient: true, ...o });

type PartFate = "ok" | "drop" | 403 | "hang";
interface World {
  partSize: number;
  /** what the slot call answers for one item (default: a multipart slot `vid1`) */ slot?: (req: any, call: number) => any;
  /** what happens to PUT number `attempt` (1-based) of part `n` */ part?: (n: number, attempt: number) => PartFate;
  /** the status the poll answers */ poll?: (id: string, round: number) => any;
  /** parts the library says have arrived when fresh links are asked for */ arrived?: () => number[];
  complete?: (id: string, call: number) => { status: number; body: any };
  /** milliseconds one part takes (so uploads overlap) */ slow?: number;
  /** the browser reports no progress while a part is sent */ quiet?: boolean;
}
function world(w: World) {
  const log = { slots: [] as any[], puts: [] as { n: number; body: number[] }[], completes: [] as any[], links: 0, polls: 0, deletes: [] as string[][], aborted: [] as string[], urls: [] as string[] };
  let live = 0, peak = 0, slotCalls = 0, round = 0;
  const attempts = new Map<number, number>(), completeCalls = new Map<string, number>();
  const multipart = (id: string, size: number, done: number[] = []) => ({ status: "upload", id, expires_in: 7200, upload: { type: "multipart", part_size: w.partSize, parts: Array.from({ length: Math.ceil(size / w.partSize) }, (_, i) => ({ n: i + 1, url: `${S3}/library/u1/${id}.mp4?partNumber=${i + 1}&X-Amz-Signature=s` })) }, ...(done.length ? { parts_done: done.map((n) => ({ n, bytes: w.partSize, etag: `"e${n}"` })) } : {}) });
  const sizes = new Map<string, number>();
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input), method = init?.method ?? "GET", body = init?.body ? JSON.parse(init.body as string) : undefined;
    log.urls.push(`${method} ${url}`);
    if (url === `${LIB}/items` && method === "POST") {
      slotCalls++; log.slots.push(body);
      return json(200, { items: body.items.map((r: any, index: number) => { const a = w.slot ? w.slot(r, slotCalls) : multipart("vid1", r.size_bytes); if (a?.id) sizes.set(a.id, r.size_bytes); return { index, ...a }; }) });
    }
    if (url === `${LIB}/items/delete` && method === "POST") { log.deletes.push(body.ids); return json(200, { deleted: body.ids.length }); }
    const one = /\/items\/([^/?]+)$/.exec(url);
    if (one && method === "POST" && body?.links === true) { log.links++; return json(200, multipart(one[1], sizes.get(one[1]) ?? 20, w.arrived ? w.arrived() : [])); }
    if (one && method === "POST") {
      const n = (completeCalls.get(one[1]) ?? 0) + 1; completeCalls.set(one[1], n); log.completes.push({ id: one[1], ...body });
      const r = w.complete ? w.complete(one[1], n) : { status: 202, body: { id: one[1], status: "processing" } };
      return json(r.status, r.body);
    }
    if (url.startsWith(`${LIB}/items?ids=`)) { log.polls++; round++; const ids = decodeURIComponent(url.split("ids=")[1]).split(","); return json(200, { items: ids.map((id) => (w.poll ? w.poll(id, round) : { id, status: "ready", item: libItem(id) })) }); }
    return json(404, {});
  });
  class FakeXhr {
    upload: { onprogress: ((e: any) => void) | null } = { onprogress: null };
    onload: (() => void) | null = null; onerror: (() => void) | null = null; ontimeout: (() => void) | null = null; onabort: (() => void) | null = null;
    status = 0; private url = ""; private etag: string | null = null; private over = false;
    open(method: string, url: string) { if (method !== "PUT") throw new Error("a part is a PUT"); this.url = url; }
    getResponseHeader(name: string) { return name === "ETag" ? this.etag : null; }
    abort() { if (this.over) return; this.over = true; live--; log.aborted.push(this.url); this.onabort?.(); }
    send(part: Blob) {
      live++; peak = Math.max(peak, live);
      const n = Number(new URL(this.url).searchParams.get("partNumber")), attempt = (attempts.get(n) ?? 0) + 1; attempts.set(n, attempt);
      void part.arrayBuffer().then(async (buf) => {
        if (w.slow) await new Promise((r) => setTimeout(r, w.slow));
        if (this.over) return;
        log.puts.push({ n, body: [...new Uint8Array(buf)] });
        const fate = w.part ? w.part(n, attempt) : "ok";
        if (fate === "hang") return;
        this.over = true; live--;
        if (!w.quiet) this.upload.onprogress?.({ lengthComputable: true, loaded: buf.byteLength });
        if (fate === "drop") return this.onerror?.();
        if (fate === 403) { this.status = 403; return this.onload?.(); }
        this.status = 200; this.etag = `"e${n}"`; this.onload?.();
      });
    }
  }
  vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("XMLHttpRequest", FakeXhr);
  const known = new Map<File, Probed>();
  let clock = 0;
  const deps: RawDeps = { ...wholeVideoDeps(known), sleep: async (ms) => { clock += ms; await new Promise((r) => setTimeout(r, 0)); }, now: () => clock };   // the real calls; only the waiting is skipped
  const queue = new RawAdder(deps, { maxBytes: 20_000_000_000, maxSeconds: 14_400 }, { transient: true, keep: true });
  const add = (f: File, probe: Probed = { duration: 85, hasAudio: true }) => { known.set(f, probe); return queue.add([f])[0]; };
  return { log, queue, add, peak: () => peak, ready: () => until(() => queue.list().every((t) => t.stage === "ready" || t.stage === "failed")) };
}

afterEach(() => vi.unstubAllGlobals());

describe("a recording goes up whole, in parts, as a transient library video", () => {
  it("the slot asks for transient: true; the file is sliced into the slot's parts (never one body); the ETags complete it; the poll says ready; the queue keeps it with its library id", async () => {
    const w = world({ partSize: 8 });
    const key = w.add(video());
    await w.ready();
    // 1. the slot: the library's own route, one item, `transient: true`, the fingerprint of the exact bytes
    expect(w.log.urls[0]).toBe(`POST ${LIB}/items`);
    expect(w.log.slots).toHaveLength(1);
    expect(w.log.slots[0].items).toEqual([{ size_bytes: 20, content_type: "video/mp4", sha256: expect.stringMatching(/^[0-9a-f]{64}$/), transient: true }]);
    // 2. the parts: bytes 0-7, 8-15, 16-19 of the file, in order, one at a time
    expect(w.log.puts).toEqual([{ n: 1, body: [...bytes(8, 0)] }, { n: 2, body: [...bytes(8, 8)] }, { n: 3, body: [...bytes(4, 16)] }]);
    expect(w.peak()).toBe(1);
    // 3. the completion carries every part's ETag, in order
    expect(w.log.completes).toEqual([{ id: "vid1", parts: [{ n: 1, etag: '"e1"' }, { n: 2, etag: '"e2"' }, { n: 3, etag: '"e3"' }] }]);
    // 4. ready: it stays in the queue (Create names it), with the id of the library item; it is ours (transient, uploaded here)
    expect(w.log.polls).toBeGreaterThan(0);
    expect(w.queue.list()).toEqual([expect.objectContaining({ key, stage: "ready", pct: 100, libraryId: "vid1", owned: true, hasAudio: true, duration: 85, name: "talk.mp4", bytes: 20 })]);
    expect(w.queue.snapshot().active).toBe(0);
  });

  it("a part that fails on the network is sent again, and only that part", async () => {
    const w = world({ partSize: 8, part: (n, attempt) => (n === 2 && attempt === 1 ? "drop" : "ok") });
    w.add(video());
    await w.ready();
    expect(w.log.puts.map((p) => p.n)).toEqual([1, 2, 2, 3]);
    expect(w.log.puts[1].body).toEqual(w.log.puts[2].body);   // the same bytes again
    expect(w.queue.list()[0].stage).toBe("ready");
    expect(w.log.completes[0].parts).toHaveLength(3);
  });

  it(`after ${PART_TRIES} tries of one part the video says it did not upload; Try again carries on from the next MISSING part (what arrived is not sent twice)`, async () => {
    let heal = false;
    const w = world({ partSize: 8, part: (n) => (n === 2 && !heal ? "drop" : "ok") });
    const key = w.add(video());
    await w.ready();
    expect(w.queue.list()[0]).toMatchObject({ stage: "failed", failure: { kind: "upload", retry: true } });
    expect(w.log.puts.map((p) => p.n)).toEqual([1, 2, 2, 2]);
    expect(w.log.completes).toHaveLength(0);
    heal = true;
    w.queue.retry(key);
    await w.ready();
    expect(w.log.puts.map((p) => p.n)).toEqual([1, 2, 2, 2, 2, 3]);   // part 1 stayed where it was
    expect(w.log.slots).toHaveLength(1);                               // the same slot: no new one was asked for
    expect(w.queue.list()[0]).toMatchObject({ stage: "ready", libraryId: "vid1" });
  });

  it("a link that ran out (403) asks for fresh links of the SAME slot and carries on with what the library says has arrived", async () => {
    const w = world({ partSize: 8, part: (n, attempt) => (n === 2 && attempt === 1 ? 403 : "ok"), arrived: () => [1] });
    w.add(video());
    await w.ready();
    expect(w.log.links).toBe(1);
    expect(w.log.urls).toContain(`POST ${LIB}/items/vid1`);
    expect(w.log.puts.map((p) => p.n)).toEqual([1, 2, 2, 3]);
    expect(w.log.slots).toHaveLength(1);
    expect(w.queue.list()[0].stage).toBe("ready");
  });

  it("the tile's number is the real share of the bytes that arrived, also where the browser reports no progress while a part is sent", async () => {
    const w = world({ partSize: 8, quiet: true, part: (n) => (n === 3 ? "hang" : "ok") });
    w.add(video());
    await until(() => w.log.puts.length === 3);
    expect(w.queue.list()[0]).toMatchObject({ stage: "uploading", pct: 80 });   // 16 of 20 bytes are there
  });

  it("removing a video that is going up stops its part at once and nothing is completed", async () => {
    const w = world({ partSize: 8, part: (n) => (n === 2 ? "hang" : "ok") });
    const key = w.add(video());
    await until(() => w.log.puts.length === 2);
    expect(w.queue.remove(key)).toBeNull();   // not ready yet: nothing of ours to delete (the unfinished slot is cleaned by the library's own sweeper)
    await new Promise((r) => setTimeout(r, 5));
    expect(w.log.aborted).toHaveLength(1);
    expect(w.log.completes).toHaveLength(0);
    expect(w.queue.list()).toEqual([]);
  });

  it(`several recordings: at most ${UPLOADS_AT_ONCE} are sent at the same time, each one part at a time`, async () => {
    const w = world({ partSize: 8, slow: 3, slot: (r, _c) => ({ status: "upload", id: `v${r.size_bytes}`, expires_in: 7200, upload: { type: "multipart", part_size: 8, parts: Array.from({ length: Math.ceil(r.size_bytes / 8) }, (_, i) => ({ n: i + 1, url: `${S3}/library/u1/v${r.size_bytes}.mp4?partNumber=${i + 1}` })) } }) });
    for (let i = 0; i < 6; i++) w.add(video(`take${i}.mp4`, 17 + i));
    await w.ready();
    expect(w.queue.list().map((t) => t.stage)).toEqual(Array(6).fill("ready"));
    expect(w.peak()).toBeLessThanOrEqual(UPLOADS_AT_ONCE);
    expect(w.peak()).toBeGreaterThan(1);
  });
});

describe("the statuses of a whole video", () => {
  it("the poll: uploading and processing keep waiting, ready settles, failed can be finished again, rejected cannot, a length over the limit says so", () => {
    const p = parsePoll({ items: [
      { id: "a", status: "uploading" }, { id: "b", status: "processing" }, { id: "c", status: "ready", item: libItem("c") }, { id: "d", status: "failed" },
      { id: "e", status: "rejected", code: "too_long", message: "This video is longer than 4 hours." }, { id: "f", status: "rejected" }, { id: "g", status: "not_found" }, { id: "h", status: "duplicate", item: libItem("h2", { transient: undefined }) }, { id: "i", status: "something_new" },
    ] });
    expect(p.map((e) => e.status)).toEqual(["uploading", "processing", "ready", "failed", "rejected", "rejected", "not_found", "duplicate", "processing"]);
    expect(p[2].item).toMatchObject({ id: "c", kind: "video", duration: 85, hasAudio: true, transient: true });
    expect(p[3].failure).toMatchObject({ kind: "processing", retry: true });
    expect(p[4].failure).toMatchObject({ kind: "too_long", retry: false, message: "This video is longer than 4 hours." });
    expect(p[5].failure).toMatchObject({ kind: "rejected", retry: false });
    expect(p[7].item?.transient).toBeUndefined();
  });
  it("the server works on it, cannot finish, and Try again asks it to finish the SAME file (no byte is sent again)", async () => {
    let fine = false;
    const w = world({ partSize: 8, poll: (id) => (fine ? { id, status: "ready", item: libItem(id) } : { id, status: "failed" }) });
    const key = w.add(video());
    await w.ready();
    expect(w.queue.list()[0]).toMatchObject({ stage: "failed", failure: { kind: "processing", retry: true } });
    fine = true; w.queue.retry(key);
    await w.ready();
    expect(w.log.puts).toHaveLength(3); expect(w.log.completes).toHaveLength(2);
    expect(w.queue.list()[0].stage).toBe("ready");
  });
  it("402 transient_full (too many whole videos waiting to be used) is its own failure and can be tried again; the other refusals keep their meaning", () => {
    expect(parseSlotError("transient_full", 402, { message: "Too many videos waiting to be used." })).toMatchObject({ kind: "transient_full", retry: true });
    expect(parseSlotAnswer({ index: 0, status: "error", code: "transient_full", message: "Too many videos waiting to be used.", limit_bytes: 20_000_000_000 })).toMatchObject({ status: "error", failure: { kind: "transient_full", retry: true } });
    expect(parseSlotError("library_videos_full", 402, {}).kind).toBe("full");
    expect(parseSlotError("storage_full", 402, {}).kind).toBe("storage");
    expect(parseSlotError("too_big", 413, {}).kind).toBe("too_big");
    expect(parseSlotError("video_upload_plan", 403, {}).kind).toBe("plan");
    expect(parseSlotError("video_upload_paused", 503, {}).kind).toBe("paused");
    expect(parseSlotError("library_video_adds", 429, {}).kind).toBe("adds");
  });
  it("a refused slot shows on the tile at once and nothing is uploaded", async () => {
    const w = world({ partSize: 8, slot: () => ({ status: "error", code: "transient_full", message: "Too many videos waiting to be used." }) });
    w.add(video());
    await w.ready();
    expect(w.queue.list()[0]).toMatchObject({ stage: "failed", failure: { kind: "transient_full", retry: true } });
    expect(w.log.puts).toHaveLength(0);
  });
  it("a file over the largest size, or a recording longer than the longest, fails on this device with no call at all", async () => {
    const w = world({ partSize: 8 });
    w.queue.setLimits({ maxBytes: 16, maxSeconds: 14_400 });
    w.add(video("big.mp4", 20));
    w.queue.setLimits({ maxBytes: 20_000_000_000, maxSeconds: 14_400 });
    w.add(video("long.mp4", 20), { duration: 5 * 3600 });
    await w.ready();
    expect(w.queue.list().map((t) => [t.stage, t.failure?.kind, t.failure?.retry])).toEqual([["failed", "too_big", false], ["failed", "too_long", false]]);
    expect(w.queue.list()[0].failure).toMatchObject({ size: 20, max: 16 });
    expect(w.log.puts).toHaveLength(0); expect(w.log.completes).toHaveLength(0);
  });
});

describe("what removing a whole video may delete", () => {
  it("a video this draft uploaded (the server says transient) is ours: remove returns its library id, so the page deletes that copy", async () => {
    const w = world({ partSize: 8 });
    const key = w.add(video());
    await w.ready();
    expect(w.queue.remove(key)).toEqual({ libraryId: "vid1" });
    expect(w.queue.list()).toEqual([]);
  });
  it("the same file was already in My media: nothing is uploaded, it is used from there, and removing it never deletes it", async () => {
    const w = world({ partSize: 8, slot: () => ({ status: "duplicate", item: libItem("kept9", { transient: undefined }) }) });
    const key = w.add(video());
    await w.ready();
    expect(w.log.puts).toHaveLength(0);
    expect(w.queue.list()[0]).toMatchObject({ stage: "ready", libraryId: "kept9", owned: false });
    expect(w.queue.remove(key)).toBeNull();
  });
  it("a transient copy that was already there (an earlier Create may still be reading it) is not ours either", async () => {
    const w = world({ partSize: 8, slot: () => ({ status: "duplicate", item: libItem("old7") }) });
    const key = w.add(video());
    await w.ready();
    expect(w.queue.list()[0]).toMatchObject({ stage: "ready", libraryId: "old7", owned: false });
    expect(w.queue.remove(key)).toBeNull();
  });
  it("a My media queue (no `transient`, no `keep`) is what it was: no flag on the slot, a ready video leaves the queue", async () => {
    const w = world({ partSize: 8 });
    const plain = new RawAdder({ ...wholeVideoDeps(new Map()), sleep: async () => { await new Promise((r) => setTimeout(r, 0)); }, now: () => 0 });
    plain.add([video()]);
    await until(() => plain.snapshot().active === 0);
    expect("transient" in w.log.slots[0].items[0]).toBe(false);
    expect(plain.snapshot().tiles).toEqual([]);
  });
});

describe("an attached video: whole or clip", () => {
  const caps = parseVideoUploadCaps({ enabled: true, available: true, clips_per_day: 10, clips_left_today: 9, clips_per_video: 500, max_bytes: 225 * 1048576, used_seconds: 15, api_url: "https://vid.example.com", prepare_after_create: true, whole_file: true, whole_file_limits: { light_seconds: 20 } })!;
  const probeOf = (duration: number | null): Probe => ({ duration, width: 1080, height: 1920, hasAudio: true, poster: null, posterBlob: null, aspect: 9 / 16 });
  function prep(whole: boolean, clipRoom = 5) {
    const clips: ClipInput[] = [], wholes: { file: File; probe: Probe }[] = []; let trims = 0;
    const lengths: Record<string, number | null> = { "talk.mp4": 85, "wave.mp4": 12, "edge.mp4": 20, "odd.mov": null, "film.mkv": 600 };
    const p = new ClipPrep({
      probe: async (f) => probeOf(lengths[f.name] ?? null), trim: async () => { trims++; return { ok: false as const, reason: "failed" as const }; }, canTrim: () => true, caps: () => caps, sound: () => true,
      hand: (input) => { clips.push(input); return `c${clips.length}`; },
      ...(whole ? { whole: { wants: (file: File, probe: Probe) => routeOf(parseWholeCaps({ whole_file: true, whole_file_limits: { light_seconds: 20 } }), { duration: probe.duration, typeOk: !!rawContentType(file) }, clipRoom) === "whole", hand: (file: File, probe: Probe) => { wholes.push({ file, probe }); return `r${wholes.length}`; } } } : {}),
    });
    return { p, clips, wholes, trims: () => trims };
  }
  const settle = (p: ClipPrep, keys: string[]) => until(() => keys.every((k) => p.clipKeyOf(k) || p.wholeKeyOf(k) || p.snapshot().items.find((i) => i.key === k)?.state === "failed"));

  it("an 85 s recording is handed over WHOLE (the very same file, not cut, not recorded again); a 12 s one and one of exactly 20 s keep the clip path", async () => {
    const x = prep(true); const talk = video("talk.mp4", 64), wave = video("wave.mp4", 32), edge = video("edge.mp4", 32);
    const keys = x.p.add([talk, wave, edge]);
    await settle(x.p, keys);
    expect(x.wholes).toHaveLength(1); expect(x.wholes[0].file).toBe(talk); expect(x.wholes[0].probe.duration).toBe(85);
    expect(x.p.wholeKeyOf(keys[0])).toBe("r1"); expect(x.p.clipKeyOf(keys[0])).toBeUndefined();
    expect(x.clips.map((c) => c.name)).toEqual(["wave.mp4", "edge.mp4"]); expect(x.clips[0].blob).toBe(wave);
    expect(x.p.wholeKeyOf(keys[1])).toBeUndefined(); expect(x.p.clipKeyOf(keys[1])).toBe("c1");
    expect(x.trims()).toBe(0);
    expect(x.p.snapshot().items).toEqual([]);   // each is shown by the queue it went to
  });
  it("a video the browser cannot read the length of goes whole; with no clips left today a short one goes whole too", async () => {
    const x = prep(true); const keys = x.p.add([video("odd.mov", 32, "video/quicktime")]);
    await settle(x.p, keys);
    expect(x.wholes.map((w) => w.file.name)).toEqual(["odd.mov"]);
    const y = prep(true, 0); const k2 = y.p.add([video("wave.mp4", 32)]);
    await settle(y.p, k2);
    expect(y.wholes.map((w) => w.file.name)).toEqual(["wave.mp4"]); expect(y.clips).toHaveLength(0);
  });
  it("a file type the library does not take is not sent whole: the clip path says it cannot be used", async () => {
    const x = prep(true); const keys = x.p.add([video("film.mkv", 32, "video/x-matroska")]);
    await settle(x.p, keys);
    expect(x.wholes).toHaveLength(0);
    expect(x.p.snapshot().items[0]).toMatchObject({ state: "failed", reason: "type" });
  });
  it("where the server does not offer whole files every video keeps today's path", async () => {
    const x = prep(false); const keys = x.p.add([video("talk.mp4", 64)]);
    await settle(x.p, keys);
    expect(x.wholes).toHaveLength(0); expect(x.clips.map((c) => c.name)).toEqual(["talk.mp4"]);
  });
});
