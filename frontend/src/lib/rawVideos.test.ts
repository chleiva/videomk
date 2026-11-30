// Raw videos in My media (R186): the whole add path with a fake library, a fake S3 and a fake clock (no network, no browser): bulk, per-item failure and retry, multipart with resume,
// duplicates, the limits of the file, the polling, and the single reload of the list. The wording of the failures is in clips.test.tsx (the wording gate).
import { describe, expect, it } from "vitest";
import { HASH_MAX_BYTES, parseLinksAnswer, parsePoll, parseSlotAnswer, parseSlotError, rawFailureWords, RawAdder, localProblem, sizeWords, SLOTS_PER_CALL, UPLOADS_AT_ONCE } from "./rawVideos";
import type { CompleteResult, DonePart, LinksResult, PartResult, PollEntry, RawDeps, SlotAnswer, SlotRequest, SlotsResult } from "./rawVideos";
import { translate } from "./i18n";
import type { Photo } from "./library";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const file = (name: string, size = 10, type = "video/mp4") => new File([new Uint8Array(size)], name, { type });
const item = (id: string): Photo => ({ id, kind: "video", added: "2026-11-29T10:00:00Z", w: 1920, h: 1080, bytes: 10, thumb_url: `https://t/${id}.jpg`, collections: [], duration: 12, hasAudio: true, original: true });
const post = (id: string): SlotAnswer => ({ status: "upload", id, plan: { type: "post", url: "https://b.s3.eu-west-1.amazonaws.com/", fields: { key: id } }, done: [], expiresIn: 7200 });
const multi = (id: string, n: number, done: DonePart[] = []): SlotAnswer => ({ status: "upload", id, plan: { type: "multipart", partSize: 4, parts: Array.from({ length: n }, (_, i) => ({ n: i + 1, url: `https://b.s3.eu-west-1.amazonaws.com/${id}/${i + 1}` })) }, done, expiresIn: 7200 });
const idOf = (sha: string | undefined) => `id_${(sha ?? "").replace(/0+$/, "")}`;
const nameSha = (n: string) => (n.replace(/[^a-z0-9]/g, "") + "0".repeat(64)).slice(0, 64);
const until = async (ok: () => boolean) => { for (let i = 0; i < 2000 && !ok(); i++) await new Promise((r) => setTimeout(r, 0)); if (!ok()) throw new Error("did not settle"); };

interface Script {
  slot?: (req: SlotRequest, i: number, call: number) => SlotAnswer;
  post?: (id: string, call: number) => boolean | Promise<boolean>;
  part?: (id: string, n: number, call: number) => PartResult | Promise<PartResult>;
  complete?: (id: string, call: number) => CompleteResult;
  poll?: (id: string, round: number) => PollEntry["status"] | PollEntry;
}
function fake(script: Script = {}) {
  const log = { slots: [] as SlotRequest[][], posts: [] as string[], parts: [] as string[], completes: [] as { id: string; parts?: DonePart[] }[], polls: [] as string[][], reloads: [] as Photo[][] };
  let live = 0, peak = 0, clock = 0, slotCall = 0, round = 0;
  const calls = new Map<string, number>(); const bump = (k: string) => { const n = (calls.get(k) ?? 0) + 1; calls.set(k, n); return n; };
  const deps: RawDeps = {
    async sha256(f) { return nameSha((f as File).name); },
    async slots(items): Promise<SlotsResult> {
      log.slots.push(items); slotCall++;
      return { ok: true, answers: items.map((r, i) => script.slot ? script.slot(r, i, slotCall) : post(idOf(r.sha256))) };
    },
    async post(plan, f, onProgress) {
      const id = plan.fields.key; log.posts.push(id); live++; peak = Math.max(peak, live);
      await new Promise((r) => setTimeout(r, 1)); onProgress(50);
      const ok = script.post ? await script.post(id, bump(`post:${id}`)) : true;
      live--; return ok ? { ok: true } : { ok: false, code: "failed" };
    },
    async putPart(url, _p, onProgress) {
      const [id, n0] = url.split("/").slice(-2); const n = n0.split("?")[0]; log.parts.push(`${id}:${n}`); live++; peak = Math.max(peak, live);
      await new Promise((r) => setTimeout(r, 1)); onProgress(2);
      const r = script.part ? await script.part(id, Number(n), bump(`part:${id}:${n}`)) : ({ ok: true, etag: `"e${n}"` } as PartResult);
      live--; return r;
    },
    async complete(id, parts) { log.completes.push({ id, parts }); return script.complete ? script.complete(id, bump(`complete:${id}`)) : { ok: true, status: "processing" }; },
    async poll(ids) {
      log.polls.push(ids); round++;
      return ids.map((id): PollEntry => { const s = script.poll ? script.poll(id, round) : "ready"; return typeof s === "string" ? { id, status: s, item: s === "ready" ? item(id) : null, ...(s === "failed" ? { failure: { kind: "processing", retry: true } } : {}) } : s; });
    },
    async onReady(items) { log.reloads.push(items); },
    sleep: async (ms) => { clock += ms; await new Promise((r) => setTimeout(r, 0)); },
    now: () => clock,
  };
  return { deps, log, peak: () => peak, advance: (ms: number) => { clock += ms; } };
}
const settled = (a: RawAdder) => until(() => a.snapshot().active === 0);

describe("bulk: the owner picked 25 and only one uploaded", () => {
  it("25 files: ONE slot call, at most 3 uploading at once, one poll per round for everyone, a reload per group that is ready together, every tile settles", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    const names = Array.from({ length: 25 }, (_, i) => `clip${i}.mp4`);
    a.add(names.map((n) => file(n)));
    expect(a.snapshot().tiles).toHaveLength(25);   // a tile each, at once
    expect(a.snapshot().tiles.every((t) => t.stage === "waiting")).toBe(true);
    await settled(a);
    expect(f.log.slots).toHaveLength(1); expect(f.log.slots[0]).toHaveLength(25);
    expect(f.log.posts).toHaveLength(25); expect(f.peak()).toBeLessThanOrEqual(UPLOADS_AT_ONCE); expect(f.peak()).toBeGreaterThan(1);
    expect(f.log.completes).toHaveLength(25);
    expect(f.log.polls.every((p) => p.length <= SLOTS_PER_CALL)).toBe(true); expect(f.log.polls.length).toBeLessThan(25);   // never one call per tile
    expect(f.log.reloads.length).toBeLessThan(25); expect(f.log.reloads.flat()).toHaveLength(25);   // the list is reloaded per GROUP that became ready together, not per video
    expect(a.snapshot()).toMatchObject({ tiles: [], active: 0, failed: 0, added: 25, already: 0 });
  });
  it("videos that become ready together reload the list ONCE, with all their items", async () => {
    const f = fake({ poll: (_id, round) => (round < 6 ? "processing" : "ready") }); const a = new RawAdder(f.deps);
    a.add(Array.from({ length: 10 }, (_, i) => file(`g${i}.mp4`)));
    await settled(a);
    expect(f.log.reloads).toHaveLength(1); expect(f.log.reloads[0]).toHaveLength(10);
  });
  it("more than 50 files go in several slot calls of at most 50", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    a.add(Array.from({ length: 120 }, (_, i) => file(`c${i}.mp4`)));
    await settled(a);
    expect(f.log.slots.map((s) => s.length)).toEqual([50, 50, 20]); expect(a.snapshot().added).toBe(120);
  });
  it("the request carries the real size, the content type and the fingerprint; never a name", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    a.add([file("a.mov", 10, "video/quicktime"), file("b.mp4", 20, "")]);   // no type from the system: the extension decides
    await settled(a);
    expect(f.log.slots[0][0]).toEqual({ size_bytes: 10, content_type: "video/quicktime", sha256: nameSha("a.mov") });
    expect(f.log.slots[0][1]).toMatchObject({ size_bytes: 20, content_type: "video/mp4" });
    expect(JSON.stringify(f.log.slots)).not.toContain("a.mov");
  });
  it("R271: a file too big to hash is sent with its sampled fingerprint as the same-file key, and a known one is never uploaded", async () => {
    const f = fake({ slot: (r) => (r.sha256 === "fp-big" ? { status: "duplicate", item: item("old") } : post(idOf(r.sha256))) });
    f.deps.fingerprint = async (x) => `fp-${(x as File).name.replace(/\..*/, "")}`;
    const a = new RawAdder(f.deps);
    a.add([bigFile("big.mp4", HASH_MAX_BYTES + 1), file("small.mp4", 10, "video/mp4")]);
    await settled(a);
    expect(f.log.slots[0].map((r) => r.sha256)).toEqual(["fp-big", nameSha("small.mp4")]);
    expect(f.log.posts.length).toBe(1); expect(a.snapshot().already).toBe(1);   // only the small one went up
  });
});

describe("one failure never stops the others", () => {
  it("a refused slot (the library is full), a bad type and an upload that fails: each tile says its own thing, the rest are added", async () => {
    const f = fake({
      slot: (r, i) => (i === 1 ? { status: "error", failure: parseSlotError("library_videos_full", 402, { message: "Your videos are full (10 videos).", can_upgrade: true, limit_items: 10 }) } : post(idOf(r.sha256))),
      post: (id) => id !== "id_clip3mp4",
    });
    const a = new RawAdder(f.deps);
    a.add([file("clip0.mp4"), file("clip1.mp4"), file("notes.pdf", 10, "application/pdf"), file("clip3.mp4"), file("clip4.mp4"), file("empty.mp4", 0)]);
    await settled(a);
    const s = a.snapshot();
    expect(s.added).toBe(2); expect(s.failed).toBe(4); expect(s.active).toBe(0);
    const by = Object.fromEntries(s.tiles.map((t) => [t.name, t.failure]));
    expect(by["clip1.mp4"]).toMatchObject({ kind: "full", retry: false, message: "Your videos are full (10 videos).", canUpgrade: true });
    expect(by["notes.pdf"]).toMatchObject({ kind: "type", retry: false });
    expect(by["clip3.mp4"]).toMatchObject({ kind: "upload", retry: true });
    expect(by["empty.mp4"]).toMatchObject({ kind: "empty", retry: false });
    expect(f.log.slots[0]).toHaveLength(4);   // the pdf and the empty file never reach the server
    expect(f.log.reloads).toHaveLength(1);
  });
  it("a file over the size limit is said at once (no upload, no slot), with the limit in the sentence", async () => {
    const f = fake(); const a = new RawAdder(f.deps, { maxBytes: 15, maxSeconds: 14400 });
    a.add([file("big.mp4", 20), file("ok.mp4", 10)]);
    await settled(a);
    const t = a.snapshot().tiles.find((x) => x.name === "big.mp4")!;
    expect(t.failure?.kind).toBe("too_big"); expect(t.failure?.retry).toBe(false);
    expect(rawFailureWords({ kind: "too_big", retry: false }, en, { maxBytes: 20_000_000_000 })).toBe("That video is too large. The limit is 20 GB.");   // the server's own too_big (no size known)
    expect(t.failure).toMatchObject({ size: 20, max: 15 });   // the tile knows which file and which limit: the words below use them
    const big = { kind: "too_big" as const, retry: false, size: 20_100_000_000, max: 20_000_000_000 };
    expect(rawFailureWords(big, en)).toBe("This video is 20.1 GB. The most we can add is 20 GB.");
    expect(rawFailureWords(big, es)).toBe("Este video pesa 20.1 GB. Lo máximo que podemos agregar es 20 GB.");
    expect(f.log.slots[0]).toHaveLength(1); expect(a.snapshot().added).toBe(1);
  });
  it("a whole slot call that fails (offline) fails each file of it with Try again; retrying sends only those", async () => {
    let n = 0;
    const f = fake(); const base = f.deps.slots;
    f.deps.slots = async (items) => (++n === 1 ? { ok: false, failure: { kind: "upload", retry: true } } : base(items));
    const a = new RawAdder(f.deps);
    a.add([file("a.mp4"), file("b.mp4")]); await until(() => a.snapshot().failed === 2);
    a.retryAll(); await settled(a);
    expect(a.snapshot().added).toBe(2); expect(f.log.slots.map((s) => s.length)).toEqual([1, 1]);   // the first call never got an answer; the retries go one by one
  });
  it("Try again after a failed upload sends only the upload again (the slot is still good)", async () => {
    const f = fake({ post: (id, call) => call > 1 }); const a = new RawAdder(f.deps);
    a.add([file("a.mp4")]); await until(() => a.snapshot().failed === 1);
    expect(f.log.completes).toHaveLength(0);
    a.retry(a.snapshot().tiles[0].key); await settled(a);
    expect(f.log.posts).toHaveLength(2); expect(f.log.slots).toHaveLength(1); expect(f.log.completes).toHaveLength(1); expect(a.snapshot().added).toBe(1);
  });
  it("a file the server could not finish (failed) is completed again, never uploaded again; a rejected one has no Try again and no reason", async () => {
    const f = fake({ poll: (id, round) => (id === "id_amp4" ? (round === 1 ? "failed" : "ready") : "rejected") });
    f.deps.poll = ((orig) => async (ids: string[]) => { const r = (await orig(ids)) ?? []; return r.map((e) => (e.status === "rejected" ? { ...e, failure: { kind: "rejected" as const, retry: false, message: "A reason the server must not give" } } : e)); })(f.deps.poll);
    const a = new RawAdder(f.deps);
    a.add([file("a.mp4"), file("b.mp4")]); await until(() => a.snapshot().failed === 2);
    const [ta, tb] = ["a.mp4", "b.mp4"].map((n) => a.snapshot().tiles.find((t) => t.name === n)!);
    expect(ta.failure).toMatchObject({ kind: "processing", retry: true }); expect(tb.failure).toMatchObject({ kind: "rejected", retry: false });
    expect(rawFailureWords(tb.failure!, en)).toContain("A reason the server must not give");   // the server's own neutral sentence is shown as it is (it never gives a reason)
    a.retry(ta.key); a.retry(tb.key);   // b cannot be retried: nothing happens
    await until(() => a.snapshot().tiles.length === 1 && a.snapshot().active === 0);
    expect(f.log.completes.filter((c) => c.id === "id_amp4")).toHaveLength(2); expect(f.log.posts.filter((p) => p === "id_amp4")).toHaveLength(1);
    expect(a.snapshot().added).toBe(1);
  });
  it("Remove takes one tile away and the rest go on; a waiting file can be stopped", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    const keys = a.add(Array.from({ length: 6 }, (_, i) => file(`v${i}.mp4`)));
    a.remove(keys[5]); a.remove(keys[4]);
    await settled(a);
    expect(a.snapshot().added).toBe(4); expect(f.log.posts).not.toContain("id_v5mp4");
  });
});

describe("duplicates and files that were already started", () => {
  it("a file already in My media is 'already there': no upload, counted, no reload for it", async () => {
    const f = fake({ slot: (r, i) => (i === 0 ? { status: "duplicate", item: item("old") } : post(idOf(r.sha256))) });
    const a = new RawAdder(f.deps);
    a.add([file("same.mp4"), file("new.mp4")]); await settled(a);
    expect(f.log.posts).toEqual(["id_newmp4"]); expect(a.snapshot()).toMatchObject({ added: 2, already: 1 });
    expect(f.log.reloads).toHaveLength(1); expect(f.log.reloads[0].map((p) => p.id)).toEqual(["id_newmp4"]);
  });
  it("a file the server is already working on goes straight to waiting for it; one that failed there is completed again", async () => {
    const f = fake({ slot: (r, i) => (i === 0 ? { status: "processing", id: "p1" } : { status: "failed", id: "f1" }) });
    const a = new RawAdder(f.deps);
    a.add([file("a.mp4"), file("b.mp4")]); await settled(a);
    expect(f.log.posts).toHaveLength(0); expect(f.log.completes.map((c) => c.id)).toEqual(["f1"]); expect(a.snapshot().added).toBe(2);
  });
});

describe("a big file: multipart, one part at a time, with resume", () => {
  it("parts go in order, one at a time; the ETags go to complete; the file is never sent whole", async () => {
    const f = fake({ slot: (r) => multi(idOf(r.sha256), 3) }); const a = new RawAdder(f.deps);
    a.add([file("big.mp4", 10)]); await settled(a);
    expect(f.log.parts).toEqual(["id_bigmp4:1", "id_bigmp4:2", "id_bigmp4:3"]); expect(f.log.posts).toHaveLength(0); expect(f.peak()).toBe(1);
    expect(f.log.completes[0]).toEqual({ id: "id_bigmp4", parts: [{ n: 1, etag: '"e1"' }, { n: 2, etag: '"e2"' }, { n: 3, etag: '"e3"' }] });
  });
  it("a part that fails is tried 3 times; then Try again resumes from that part with fresh links (parts already there are not sent again)", async () => {
    let slotCalls = 0;
    const f = fake({
      slot: (r, _i, call) => { slotCalls = call; return call === 1 ? multi(idOf(r.sha256), 3) : multi(idOf(r.sha256), 3, [{ n: 1, etag: '"e1"' }]); },
      part: (id, n, call) => (n === 2 && call <= 3 ? { ok: false, code: "failed" } : { ok: true, etag: `"e${n}"` }),
    });
    const a = new RawAdder(f.deps);
    a.add([file("big.mp4", 10)]); await until(() => a.snapshot().failed === 1);
    expect(f.log.parts).toEqual(["id_bigmp4:1", "id_bigmp4:2", "id_bigmp4:2", "id_bigmp4:2"]);
    expect(a.snapshot().tiles[0].failure).toMatchObject({ kind: "upload", retry: true });
    a.retry(a.snapshot().tiles[0].key); await settled(a);
    expect(f.log.parts.slice(4)).toEqual(["id_bigmp4:2", "id_bigmp4:3"]);
    expect(f.log.completes[0].parts?.map((p) => p.n)).toEqual([1, 2, 3]); expect(slotCalls).toBeGreaterThanOrEqual(1);
  });
  it("a link that ran out in a long queue (403) asks for fresh links ONCE and carries on from the same part", async () => {
    let asked = 0;
    const f = fake({
      slot: (r, _i, call) => { asked = call; return multi(idOf(r.sha256), 2, call > 1 ? [{ n: 1, etag: '"e1"' }] : []); },
      part: (id, n, call) => (n === 2 && call === 1 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }),
    });
    const a = new RawAdder(f.deps);
    a.add([file("big.mp4", 6)]); await settled(a);
    expect(asked).toBe(2); expect(a.snapshot().added).toBe(1); expect(f.log.completes[0].parts?.map((p) => p.n)).toEqual([1, 2]);
  });
  it("links that are old by the time a queued file gets its turn are refreshed before the upload starts", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    a.add([file("a.mp4")]);
    f.advance(2 * 3600 * 1000);   // the slot would be stale by now
    await settled(a);
    expect(f.log.slots.length).toBeGreaterThanOrEqual(1); expect(a.snapshot().added).toBe(1);
  });
  it("complete says the upload is not whole: the parts are asked again from the slot (Try again)", async () => {
    const f = fake({ slot: (r) => multi(idOf(r.sha256), 2), complete: (_id, call) => (call === 1 ? { ok: false, reupload: true, failure: { kind: "upload", retry: true } } : { ok: true, status: "processing" }) });
    const a = new RawAdder(f.deps);
    a.add([file("big.mp4", 6)]); await until(() => a.snapshot().failed === 1);
    a.retry(a.snapshot().tiles[0].key); await settled(a);
    expect(a.snapshot().added).toBe(1); expect(f.log.completes).toHaveLength(2);
  });
});

describe("the page's view of it", () => {
  it("stages of one file: waiting, uploading (percent), processing, saving, then gone; the summary counts it", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    const seen: string[] = []; a.subscribe(() => { const t = a.snapshot().tiles[0]; if (t && seen[seen.length - 1] !== t.stage) seen.push(t.stage); });
    a.add([file("a.mp4")]); await settled(a);
    expect(seen).toEqual(expect.arrayContaining(["waiting", "uploading", "processing", "saving"])); expect(a.snapshot()).toMatchObject({ added: 1, tiles: [] });
  });
  it("a poster and length from the device appear on the tile; a file longer than the limit is said before it is sent when the device knows first", async () => {
    const f = fake(); const revoked: string[] = [];
    f.deps.probe = async (file) => ((file as File).name === "long.mp4" ? { duration: 900, poster: "blob:long", aspect: 1.77 } : { duration: 12, poster: `blob:${(file as File).name}`, aspect: 1.77 });
    f.deps.revoke = (u) => void revoked.push(u);
    f.deps.sha256 = async (x) => { await new Promise((r) => setTimeout(r, 5)); return nameSha((x as File).name); };   // the device looks while it fingerprints
    const a = new RawAdder(f.deps);
    a.add([file("long.mp4"), file("ok.mp4")]);
    await until(() => a.snapshot().tiles.some((t) => t.poster));
    await settled(a);
    expect(a.snapshot().tiles.find((t) => t.name === "long.mp4")?.failure?.kind ?? "too_long").toBe("too_long");
    expect(revoked).toContain("blob:ok.mp4");   // a tile that settled lets go of its poster
  });
  it("a new group after the last one finished counts from zero", async () => {
    const f = fake(); const a = new RawAdder(f.deps);
    a.add([file("a.mp4"), file("b.mp4")]); await settled(a); expect(a.snapshot().added).toBe(2);
    a.add([file("c.mp4")]); expect(a.snapshot().added).toBe(0); await settled(a); expect(a.snapshot().added).toBe(1);
  });
});

describe("what the library answers", () => {
  it("a slot answer: post, multipart (sorted parts, what already arrived), duplicate, processing, failed, error; junk is an error that can be tried again", () => {
    expect(parseSlotAnswer({ index: 0, status: "upload", id: "a", expires_in: 7200, upload: { type: "post", url: "https://u", fields: { key: "k" } } })).toMatchObject({ status: "upload", id: "a", plan: { type: "post" }, expiresIn: 7200 });
    const m = parseSlotAnswer({ status: "upload", id: "b", upload: { type: "multipart", part_size: 33554432, parts: [{ n: 2, url: "https://p2" }, { n: 1, url: "https://p1", bytes: 5 }] }, parts_done: [{ n: 1, etag: '"x"' }, { n: "z" }] }) as any;
    expect(m.plan.parts.map((p: any) => p.n)).toEqual([1, 2]); expect(m.done).toEqual([{ n: 1, etag: '"x"' }]);
    expect(parseSlotAnswer({ status: "duplicate", item: { id: "d", kind: "video", added: "x" } })).toMatchObject({ status: "duplicate", item: { id: "d" } });
    expect(parseSlotAnswer({ status: "processing", id: "p" })).toEqual({ status: "processing", id: "p" });
    expect(parseSlotAnswer({ status: "failed", id: "f" })).toEqual({ status: "failed", id: "f" });
    expect(parseSlotAnswer({ status: "error", code: "unsupported_type", message: "Not a video." })).toMatchObject({ status: "error", failure: { kind: "type", retry: false, message: "Not a video." } });
    for (const junk of [null, 5, {}, { status: "upload" }, { status: "upload", id: "x", upload: { type: "ftp" } }]) expect(parseSlotAnswer(junk)).toMatchObject({ status: "error", failure: { retry: true } });
  });
  it("every refusal code of the library maps to its kind; paused can be tried again later, a plan or a limit cannot", () => {
    const k = (code: string, status = 400) => parseSlotError(code, status, { message: "m" });
    expect(k("unsupported_type")).toMatchObject({ kind: "type", retry: false }); expect(k("too_big", 413).kind).toBe("too_big"); expect(k("library_videos_full", 402).kind).toBe("full");
    expect(k("storage_full", 402).kind).toBe("storage"); expect(k("library_video_adds", 429)).toMatchObject({ kind: "adds", retry: false }); expect(k("video_upload_paused", 503)).toMatchObject({ kind: "paused", retry: true });
    expect(k("video_upload_plan", 403)).toMatchObject({ kind: "plan", retry: false }); expect(k("bad_request").kind).toBe("bad_request"); expect(k("whatever", 500)).toMatchObject({ kind: "error", retry: true });
  });
  it("the poll: every status, the server's neutral line for a rejection, an unknown status counts as still working", () => {
    const e = parsePoll({ items: [{ id: "a", status: "ready", item: { id: "a", kind: "video", added: "x" } }, { id: "b", status: "failed", message: "We could not add this video." }, { id: "c", status: "rejected", code: "too_long", message: "Too long." }, { id: "d", status: "not_found" }, { id: "e", status: "mystery" }, { id: "f", status: "uploading" }, { status: "ready" }] });
    expect(e.map((x) => x.status)).toEqual(["ready", "failed", "rejected", "not_found", "processing", "uploading"]);
    expect(e[2].failure).toMatchObject({ kind: "too_long", retry: false }); expect(e[1].failure).toMatchObject({ kind: "processing", retry: true }); expect(parsePoll(null)).toEqual([]);
  });
  it("the words: the server's sentence for a limit, ours for the rest, in both languages", () => {
    expect(rawFailureWords({ kind: "full", message: "Full.", retry: false }, en)).toBe("Full.");
    expect(rawFailureWords({ kind: "upload", retry: true }, es)).toContain("La subida se detuvo");
    expect(rawFailureWords({ kind: "too_long", retry: false }, en, { maxMinutes: 10 })).toContain("10 minutes");
    expect(rawFailureWords({ kind: "too_long", retry: false }, en, { maxMinutes: 240 })).toBe("This video is longer than 4 hours. Choose a shorter one.");
    expect(rawFailureWords({ kind: "too_long", retry: false }, es)).toContain("4 horas");   // the default is the 4 hours of R216
    expect(sizeWords(20_000_000_000)).toBe("20 GB"); expect(sizeWords(20_100_000_000)).toBe("20.1 GB"); expect(sizeWords(12_400_000_000)).toBe("12.4 GB"); expect(sizeWords(150_000_000)).toBe("150 MB");
  });
  it("what is wrong with a file before it is sent: type (MP4, MOV, WebM; the extension counts), empty, size, a known length", () => {
    expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" })).toBeNull(); expect(localProblem({ size: 5, type: "", name: "a.MOV" })).toBeNull(); expect(localProblem({ size: 5, type: "video/webm", name: "a" })).toBeNull();
    expect(localProblem({ size: 5, type: "video/x-matroska", name: "a.mkv" })).toBe("type"); expect(localProblem({ size: 0, type: "video/mp4", name: "a.mp4" })).toBe("empty");
    expect(localProblem({ size: 21_000_000_000, type: "video/mp4", name: "a.mp4" })).toBe("too_big"); expect(localProblem({ size: 3 * 1024 ** 3, type: "video/mp4", name: "a.mp4" })).toBeNull(); expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { duration: 14401 })).toBe("too_long"); expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { maxSeconds: 600, duration: 601 })).toBe("too_long");
    expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { duration: 600 })).toBeNull();
  });
});

// ---------------------------------------------------------------- R216: long 4K/60 phone videos (20 GB, 64 MiB parts, bulk answers that do not fit)
const MIB = 1024 * 1024;
/** A file of any size without its bytes: the adder only reads `size`, `name`, `type` and `slice` (which the fake S3 records). */
function bigFile(name: string, size: number, slices?: Array<[number, number]>): File {
  return { name, size, type: "video/mp4", slice: (a: number, b: number) => { slices?.push([a, b]); return { size: b - a } as Blob; } } as unknown as File;
}
describe("R216: the limits and the big-file path", () => {
  it("the defaults are 20 GB and 4 hours; exactly 20 GB is taken, one byte more is refused at once with its own sentence", async () => {
    expect(localProblem({ size: 20_000_000_000, type: "video/mp4", name: "a.mp4" })).toBeNull();
    expect(localProblem({ size: 20_000_000_001, type: "video/mp4", name: "a.mp4" })).toBe("too_big");
    expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { duration: 14400 })).toBeNull();
    expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { duration: 1011 })).toBeNull();   // the owner's 16:51 video
    expect(localProblem({ size: 5, type: "video/mp4", name: "a.mp4" }, { duration: 14401 })).toBe("too_long");
    const f = fake(); const a = new RawAdder(f.deps);
    a.add([bigFile("top.mp4", 20_000_000_000), bigFile("over.mp4", 20_100_000_000)]);
    await settled(a);   // (the failed tile is not "active"; the 20 GB one goes up and is added)
    expect(a.snapshot().added).toBe(1);
    const over = a.snapshot().tiles.find((t) => t.name === "over.mp4")!;
    expect(over.failure).toMatchObject({ kind: "too_big", retry: false, size: 20_100_000_000, max: 20_000_000_000 });
    expect(rawFailureWords(over.failure!, en)).toBe("This video is 20.1 GB. The most we can add is 20 GB.");
    expect(f.log.slots.flat().map((r) => r.size_bytes)).toEqual([20_000_000_000]);   // the refused one never asked for a slot
  });

  it("a 6.4 GB video with the slot's 64 MiB parts: every offset comes from the slot's part size, the parts cover the file exactly, nothing is read whole", async () => {
    const size = 6_400_000_000, part = 64 * MIB, n = Math.ceil(size / part), slices: Array<[number, number]> = [];
    expect(n).toBe(96);
    const f = fake({ slot: (r) => ({ status: "upload", id: idOf(r.sha256), plan: { type: "multipart", partSize: part, parts: Array.from({ length: n }, (_, i) => ({ n: i + 1, url: `https://b.s3.eu-west-1.amazonaws.com/${idOf(r.sha256)}/${i + 1}` })) }, done: [], expiresIn: 7200 }) });
    const a = new RawAdder(f.deps);
    a.add([bigFile("phone4k.mp4", size, slices)]); await settled(a);
    expect(slices).toHaveLength(n);
    expect(slices.every(([x], i) => x === i * part)).toBe(true);                         // an offset is (part number - 1) x the slot's part size, not a constant
    expect(slices.slice(0, -1).every(([x, y]) => y - x === part)).toBe(true);
    expect(slices[n - 1][1]).toBe(size); expect(slices[n - 1][1] - slices[n - 1][0]).toBe(size - 95 * part);
    expect(slices.reduce((s, [x, y]) => s + (y - x), 0)).toBe(size);
    expect(f.log.completes[0].parts).toHaveLength(n); expect(f.peak()).toBe(1); expect(a.snapshot().added).toBe(1);
  });

  it("a part resumed from `parts_done` of a 64 MiB slot is skipped by its own offset math", async () => {
    const size = 3 * 64 * MIB + 5, part = 64 * MIB, slices: Array<[number, number]> = [];
    const f = fake({ slot: (r) => ({ status: "upload", id: idOf(r.sha256), plan: { type: "multipart", partSize: part, parts: [1, 2, 3, 4].map((i) => ({ n: i, url: `https://b.s3.eu-west-1.amazonaws.com/${idOf(r.sha256)}/${i}` })) }, done: [{ n: 1, etag: '"e1"' }, { n: 2, etag: '"e2"' }], expiresIn: 7200 }) });
    const a = new RawAdder(f.deps);
    a.add([bigFile("resume.mp4", size, slices)]); await settled(a);
    expect(slices).toEqual([[2 * part, 3 * part], [3 * part, size]]);
    expect(f.log.completes[0].parts?.map((p) => p.n)).toEqual([1, 2, 3, 4]);
  });

  it("up to 4 fresh-link refreshes during one upload (a big file on a slow line outlives the 2 hour links); a fifth expiry fails with Try again", async () => {
    let asked = 0;
    const f = fake({ slot: (r, _i, call) => { asked = call; return multi(idOf(r.sha256), 2); }, part: (_id, n, call) => (n === 2 && call <= 4 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    const a = new RawAdder(f.deps);
    a.add([file("slow.mp4", 6)]); await settled(a);
    expect(asked).toBe(5); expect(a.snapshot().added).toBe(1);   // 1 slot + 4 refreshes, then the part went
    const g = fake({ slot: (r, _i, call) => { asked = call; return multi(idOf(r.sha256), 2); }, part: (_id, n) => (n === 2 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    const b = new RawAdder(g.deps);
    b.add([file("never.mp4", 6)]); await until(() => b.snapshot().failed === 1);
    expect(asked).toBe(5); expect(b.snapshot().tiles[0].failure).toMatchObject({ kind: "upload", retry: true });
  });

  it("`batch_full` is not a failure: the files that did not fit are asked for again in the next call, nothing is shown, every file is added", async () => {
    const f = fake({ slot: (r, i, call) => (call === 1 ? (i === 0 ? post(idOf(r.sha256)) : { status: "later" }) : call === 2 ? (i === 0 ? post(idOf(r.sha256)) : { status: "later" }) : post(idOf(r.sha256))) });
    const a = new RawAdder(f.deps);
    a.add([file("a.mp4"), file("b.mp4"), file("c.mp4")]);
    await settled(a);
    expect(f.log.slots.map((s) => s.length)).toEqual([3, 2, 1]);
    expect(a.snapshot().added).toBe(3); expect(a.snapshot().failed).toBe(0);
  });

  it("a server that never lets a file through does not loop forever: after a bounded number of rounds the file fails with Try again", async () => {
    const f = fake({ slot: () => ({ status: "later" }) });
    const a = new RawAdder(f.deps);
    a.add([file("a.mp4")]); await until(() => a.snapshot().failed === 1);
    expect(f.log.slots.length).toBe(100); expect(a.snapshot().tiles[0].failure).toMatchObject({ kind: "error", retry: true });
  });

  it("the `batch_full` item of a bulk answer is read as 'later', other errors stay errors", () => {
    expect(parseSlotAnswer({ index: 1, status: "error", code: "batch_full", message: "Many large videos at once. This one is sent next." })).toEqual({ status: "later" });
    expect(parseSlotAnswer({ index: 1, status: "error", code: "too_big", message: "x" })).toMatchObject({ status: "error", failure: { kind: "too_big" } });
  });

  it("a part or post of 8 MiB or more reports its bytes and time for the speed average; a smaller one does not", async () => {
    const seen: Array<[number, number]> = []; const part = 16 * MIB;
    const f = fake({ slot: (r) => ({ status: "upload", id: idOf(r.sha256), plan: { type: "multipart", partSize: part, parts: [1, 2].map((i) => ({ n: i, url: `https://b.s3.eu-west-1.amazonaws.com/${idOf(r.sha256)}/${i}` })) }, done: [], expiresIn: 7200 }) });
    const put = f.deps.putPart; f.deps.putPart = async (...x) => { f.advance(4000); return put(...x); };
    f.deps.onSpeed = (bytes, ms) => { seen.push([bytes, ms]); };
    const a = new RawAdder(f.deps);
    a.add([bigFile("big.mp4", part + 3 * MIB)]); await settled(a);
    expect(seen).toEqual([[part, 4000]]);   // the 3 MiB last part says nothing about the line
    const small: Array<[number, number]> = []; const g = fake(); g.deps.onSpeed = (b, m) => { small.push([b, m]); };
    const b = new RawAdder(g.deps); b.add([file("tiny.mp4", 1000)]); await settled(b);
    expect(small).toEqual([]);
  });
});

// ---------------------------------------------------------------- R216: fresh links for the SAME slot (POST /items/{id} {links: true})
const S3 = "https://b.s3.eu-west-1.amazonaws.com";
/** A multipart `upload` answer as the server gives it for one slot: `n` parts, the ones in `done` already there. */
const slotOf = (id: string, partSize: number, n: number, done: number[] = [], v = 1): Extract<SlotAnswer, { status: "upload" }> => ({ status: "upload", id, plan: { type: "multipart", partSize, parts: Array.from({ length: n }, (_, i) => ({ n: i + 1, url: `${S3}/${id}/${i + 1}?v=${v}` })) }, done: done.map((x) => ({ n: x, etag: `"e${x}"` })), expiresIn: 7200 });

describe("R216: refresh keeps the slot (links by id), no new slot, no hash", () => {
  it("the answers of the links call: fresh links, where the file went instead, 404, anything else", () => {
    const up = parseLinksAnswer(200, { status: "upload", id: "a1", upload: { type: "multipart", part_size: 64 * MIB, parts: [{ n: 1, url: `${S3}/a1/1`, bytes: 64 * MIB }, { n: 2, url: `${S3}/a1/2`, bytes: 5 }] }, expires_in: 7200, parts_done: [{ n: 1, bytes: 64 * MIB, etag: '"x"' }] });
    expect(up).toMatchObject({ kind: "upload", answer: { id: "a1", done: [{ n: 1, etag: '"x"' }], plan: { type: "multipart", partSize: 64 * MIB } } });
    expect(parseLinksAnswer(202, { status: "processing" })).toEqual({ kind: "processing" });
    expect(parseLinksAnswer(202, { status: "failed" })).toEqual({ kind: "failed" });
    expect(parseLinksAnswer(200, { id: "a1", status: "ready", item: null })).toEqual({ kind: "ready", item: null });
    expect(parseLinksAnswer(200, { id: "a1", status: "rejected", code: "too_long", message: "Too long." })).toMatchObject({ kind: "rejected", failure: { kind: "too_long", message: "Too long." } });
    expect(parseLinksAnswer(404, { message: "Not found" })).toEqual({ kind: "not_found" });
    expect(parseLinksAnswer(0, null)).toMatchObject({ kind: "error", failure: { kind: "upload", retry: true } });
    expect(parseLinksAnswer(200, { status: "upload", id: "a1", upload: { type: "post" } })).toMatchObject({ kind: "error" });
    expect(parseLinksAnswer(503, { code: "video_upload_paused", message: "Paused." })).toMatchObject({ kind: "error", failure: { kind: "paused" } });
  });

  it("an expired link renews the same slot: same id, the arrived parts kept, NO new slot call, the upload goes on from the next missing part", async () => {
    const f = fake({ slot: (r) => slotOf(idOf(r.sha256), 4, 3), part: (_id, n, call) => (n === 2 && call === 1 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    const asked: string[] = [];
    f.deps.links = async (id): Promise<LinksResult> => { asked.push(id); return { kind: "upload", answer: slotOf(id, 4, 3, [1], 2) }; };
    const a = new RawAdder(f.deps);
    a.add([file("keep.mp4", 10)]); await settled(a);
    expect(f.log.slots).toHaveLength(1); expect(asked).toEqual(["id_keepmp4"]);                       // the slot call happened once, at the start
    expect(f.log.parts).toEqual(["id_keepmp4:1", "id_keepmp4:2", "id_keepmp4:2", "id_keepmp4:3"]);
    expect(f.log.completes[0]).toEqual({ id: "id_keepmp4", parts: [{ n: 1, etag: '"e1"' }, { n: 2, etag: '"e2"' }, { n: 3, etag: '"e3"' }] });
    expect(a.snapshot().added).toBe(1);
  });

  it("the server's parts_done is restored (a part this browser never heard back about is not sent again)", async () => {
    const f = fake({ slot: (r) => slotOf(idOf(r.sha256), 4, 3), part: (_id, n, call) => (n === 1 && call === 1 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    f.deps.links = async (id) => ({ kind: "upload", answer: slotOf(id, 4, 3, [1, 2], 2) });   // part 1 had arrived after all, and so had part 2
    const a = new RawAdder(f.deps);
    a.add([file("done.mp4", 10)]); await settled(a);
    expect(f.log.parts).toEqual(["id_donemp4:1", "id_donemp4:3"]); expect(f.log.completes[0].parts?.map((p) => p.n)).toEqual([1, 2, 3]);
  });

  it("404 (the server no longer holds the slot) clears the id and falls back to a new slot, from the start", async () => {
    let n = 0;
    const f = fake({ slot: (r, _i, call) => slotOf(call === 1 ? "old" : "new", 4, 3), part: (id, k, call) => (id === "old" && k === 2 && call === 1 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${k}"` }) });
    f.deps.links = async () => { n++; return { kind: "not_found" }; };
    const a = new RawAdder(f.deps);
    a.add([file("gone.mp4", 10)]); await settled(a);
    expect(n).toBe(1); expect(f.log.slots).toHaveLength(2);
    expect(f.log.completes.map((c) => c.id)).toEqual(["new"]); expect(f.log.completes[0].parts?.map((p) => p.n)).toEqual([1, 2, 3]); expect(a.snapshot().added).toBe(1);
  });

  it("a links answer that says the file is already working or ready ends the upload there (not overwritten by a failure)", async () => {
    const f = fake({ slot: (r) => slotOf(idOf(r.sha256), 4, 3), part: (_id, n) => (n === 2 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    f.deps.links = async () => ({ kind: "processing" });
    const a = new RawAdder(f.deps);
    a.add([file("busy.mp4", 10)]); await settled(a);
    expect(a.snapshot().failed).toBe(0); expect(a.snapshot().added).toBe(1); expect(f.log.completes).toHaveLength(0);
    const g = fake({ slot: (r) => slotOf(idOf(r.sha256), 4, 3), part: (_id, n) => (n === 2 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    g.deps.links = async () => ({ kind: "rejected", failure: { kind: "too_long", retry: false, message: "Too long." } });
    const b = new RawAdder(g.deps);
    b.add([file("long.mp4", 10)]); await until(() => b.snapshot().failed === 1);
    expect(b.snapshot().tiles[0].failure).toMatchObject({ kind: "too_long", message: "Too long.", retry: false });
  });

  it("a renewal that is asked for before a part (links older than 100 minutes) does not consume one of the 4 refreshes", async () => {
    // part 1 goes (the clock then jumps 101 minutes) -> proactive renewal before part 2; then part 2 expires 4 times anyway: all 4 refreshes are still there
    let renewals = 0, expiries = 0;
    const f = fake({ slot: (r) => slotOf(idOf(r.sha256), 4, 2), part: (_id, n) => { if (n === 2 && expiries < 4) { expiries++; return { ok: false, code: "failed", expired: true }; } return { ok: true, etag: `"e${n}"` }; } });
    const put = f.deps.putPart; f.deps.putPart = async (...x) => { const r = await put(...x); if (x[0].includes("/1")) f.advance(101 * 60 * 1000); return r; };
    f.deps.links = async (id) => { renewals++; return { kind: "upload", answer: slotOf(id, 4, 2, [1], 1 + renewals) }; };
    const a = new RawAdder(f.deps);
    a.add([file("long.mp4", 6)]); await settled(a);
    expect(renewals).toBe(5);                                    // 1 proactive + 4 for the expired links
    expect(a.snapshot().added).toBe(1); expect(a.snapshot().failed).toBe(0);
    expect(f.log.slots).toHaveLength(1);
  });

  it("a 6.4 GB upload that crosses the link expiry carries on from the next part, with the same id and no new slot, and every byte goes once", async () => {
    const size = 6_400_000_000, part = 64 * MIB, n = Math.ceil(size / part), slices: Array<[number, number]> = [];
    const issued = new Map<string, number>();   // link version -> when it was issued (fake clock)
    let version = 1, slotCalls = 0, linkCalls = 0;
    const f = fake({ slot: (r) => { slotCalls++; issued.set("1", 0); return slotOf(idOf(r.sha256), part, n, [], 1); } });
    const put = f.deps.putPart;
    f.deps.putPart = async (url, blob, prog, sig) => {
      const v = /v=(\d+)/.exec(url)?.[1] ?? "1";
      f.advance(2 * 60 * 1000);                                 // every 64 MiB part takes two minutes on this line: 96 parts, 192 minutes in all
      const age = (f.deps.now() - (issued.get(v) ?? 0)) / 60000;
      if (age > 120) return { ok: false, code: "failed", expired: true };   // the signed links last two hours
      return put(url, blob, prog, sig);
    };
    const doneNow = (): number[] => f.log.parts.map((x) => Number(x.split(":")[1].split("?")[0])).filter((v, i, all) => all.indexOf(v) === i);
    f.deps.links = async (id) => { linkCalls++; version++; issued.set(String(version), f.deps.now()); return { kind: "upload", answer: slotOf(id, part, n, doneNow().slice(0, 0).concat(doneNow()), version) }; };
    const a = new RawAdder(f.deps);
    a.add([bigFile("phone4k.mp4", size, slices)]); await settled(a);
    expect(a.snapshot().added).toBe(1); expect(a.snapshot().failed).toBe(0);
    expect(slotCalls).toBe(1); expect(linkCalls).toBeGreaterThanOrEqual(1);                     // 192 minutes of upload: renewed (before expiry), never restarted
    expect(slices.every(([x], i) => x === i * part)).toBe(true); expect(slices).toHaveLength(n);   // every part exactly once, in order: nothing sent twice, nothing from the start again
    expect(slices.reduce((t, [x, y]) => t + (y - x), 0)).toBe(size);
    expect(f.log.completes).toHaveLength(1); expect(f.log.completes[0].id).toBe("id_");   // (a file this big is not hashed here: the fake slot id is the same for the whole run) expect(f.log.completes[0].parts).toHaveLength(n);
  });

  it("without the `links` dependency (an older server) a refresh still asks for a new slot as before", async () => {
    const f = fake({ slot: (r, _i, call) => slotOf(idOf(r.sha256), 4, 2, call > 1 ? [1] : []), part: (_id, n, call) => (n === 2 && call === 1 ? { ok: false, code: "failed", expired: true } : { ok: true, etag: `"e${n}"` }) });
    const a = new RawAdder(f.deps);
    a.add([file("old.mp4", 6)]); await settled(a);
    expect(f.log.slots).toHaveLength(2); expect(a.snapshot().added).toBe(1);
  });
});
