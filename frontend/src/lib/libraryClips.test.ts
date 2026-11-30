// A My media video used in Create: the two questions' answers go to prepare, the clip is polled like a phone-picked one, and library_media carries {id, start, sound}. All with a fake server and clock.
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setPhotoLimit } from "./photoLimit";
// R241: the limit holds 500 until the server speaks; these tests are about a 100-photo account
beforeEach(() => { setPhotoLimit(100, 100); });
afterEach(() => { setPhotoLimit(); });
import { clampStart, clockWords, DEFAULT_CHOICE, libFailureWords, libraryEntry, LibraryClips, maxStart, parsePrepareRefusal, prepareOutcome, spanWords } from "./libraryClips";
import type { LibraryClipDeps, PrepareResult } from "./libraryClips";
import { mediaExtras } from "./create";
import { videoAssetsExtra } from "./videoClips";
import type { Clip, GetResult } from "./videoClips";
import { translate } from "./i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const clip = (o: Partial<Clip> = {}): Clip => ({ id: "c1", status: "ready", ready: true, useAudio: false, ...o });
const until = async (ok: () => boolean) => { for (let i = 0; i < 1000 && !ok(); i++) await new Promise((r) => setTimeout(r, 0)); if (!ok()) throw new Error("did not settle"); };
function fake(script: { prepare?: (req: { library_id: string; start: number; sound: boolean }, n: number) => PrepareResult; get?: GetResult[] } = {}) {
  const calls: { library_id: string; start: number; sound: boolean }[] = []; const gets: string[] = []; let t = 0;
  const deps: LibraryClipDeps = {
    async prepare(req) { calls.push(req); return script.prepare ? script.prepare(req, calls.length) : { ok: true, clip: clip() }; },
    async getClip(id) { gets.push(id); const g = script.get; return g && g.length > 1 ? g.shift()! : g?.[0] ?? { ok: true, clip: clip({ id }) }; },
    async sleep(ms) { t += ms; await Promise.resolve(); }, now: () => t,
  };
  return { deps, calls, gets, advance: (ms: number) => { t += ms; } };
}

describe("the choice: which seconds", () => {
  it("the latest start leaves at least 1 second; one decimal; never NaN or negative", () => {
    expect(maxStart(30)).toBe(29); expect(maxStart(5.5)).toBe(4.5); expect(maxStart(1)).toBe(0); expect(maxStart(undefined)).toBe(0); expect(maxStart(600)).toBe(599);
    expect(clampStart(7.26, 30)).toBe(7.3); expect(clampStart(99, 30)).toBe(29); expect(clampStart(-3, 30)).toBe(0); expect(clampStart(Number.NaN, 30)).toBe(0); expect(clampStart(5, undefined)).toBe(0);
  });
  it("the default is the start, with no sound", () => { expect(DEFAULT_CHOICE).toEqual({ start: 0, sound: false }); });
  it("moments are said as m:ss; the span never passes the end of the video", () => {
    expect(clockWords(0)).toBe("0:00"); expect(clockWords(7)).toBe("0:07"); expect(clockWords(65.5)).toBe("1:05.5");
    expect(spanWords({ start: 7, sound: false }, 5, 60)).toEqual({ from: "0:07", to: "0:12" }); expect(spanWords({ start: 3, sound: false }, 5, 6)).toEqual({ from: "0:03", to: "0:06" });
  });
});

describe("library_media in the Create request", () => {
  it("a photo is its id; a video is {id, start, sound} (start within the video, sound a real boolean)", () => {
    const e = [ "p1", libraryEntry("v1", { start: 1.5, sound: true }, 30), libraryEntry("v2", DEFAULT_CHOICE, 30), libraryEntry("v3", { start: 99, sound: false }, 12) ];
    expect(e).toEqual(["p1", { id: "v1", start: 1.5, sound: true }, { id: "v2", start: 0, sound: false }, { id: "v3", start: 11, sound: false }]);
    expect(mediaExtras([], e)).toEqual({ library_media: e });
  });
  it("each id once (a photo already uploaded directly is not sent twice; the first entry of a video wins), and at most 100 photos in all", () => {
    expect((mediaExtras(["a"], ["a", "b", { id: "b", start: 1, sound: true }, { id: "v", start: 2, sound: false }]) as any).library_media).toEqual(["b", { id: "v", start: 2, sound: false }]);
    expect((mediaExtras([], Array.from({ length: 130 }, (_, i) => `p${i}`)) as any).library_media).toHaveLength(100);
    expect(mediaExtras([], [])).toEqual({});
  });
  it("the clip assets of Create are untouched next to it", () => { expect(videoAssetsExtra(["c1"])).toEqual({ video_assets: ["c1"] }); });
});

describe("preparing the cut", () => {
  it("asks the server with the video, the start and the sound; a cached cut answers ready at once (nothing is polled)", async () => {
    const f = fake(); const p = new LibraryClips(f.deps);
    p.prepare("v1", { start: 2.4, sound: true }, 30);
    expect(p.snapshot().v1).toMatchObject({ status: "preparing", choice: { start: 2.4, sound: true } }); expect(p.busy()).toBe(true);
    await until(() => p.snapshot().v1.status === "ready");
    expect(f.calls).toEqual([{ library_id: "v1", start: 2.4, sound: true }]); expect(f.gets).toHaveLength(0); expect(p.snapshot().v1.clipId).toBe("c1"); expect(p.busy()).toBe(false);
  });
  it("202 while it is made: polls the clip like a phone-picked one until ready", async () => {
    const f = fake({ prepare: () => ({ ok: true, clip: clip({ status: "analysing", ready: false }) }), get: [{ ok: true, clip: clip({ status: "analysing", ready: false }) }, { ok: false }, { ok: true, clip: clip() }] });
    const p = new LibraryClips(f.deps);
    p.prepare("v1", DEFAULT_CHOICE, 30); await until(() => p.snapshot().v1.status === "ready");
    expect(f.gets).toEqual(["c1", "c1", "c1"]);   // a dropped poll is asked again
  });
  it("the same choice again does nothing; another start or another sound is a new cut (the old one stops)", async () => {
    const f = fake(); const p = new LibraryClips(f.deps);
    p.prepare("v1", DEFAULT_CHOICE, 30); await until(() => p.snapshot().v1.status === "ready");
    p.prepare("v1", { start: 0, sound: false }, 30); expect(f.calls).toHaveLength(1);
    p.prepare("v1", { start: 4, sound: false }, 30); expect(p.snapshot().v1.status).toBe("preparing");
    await until(() => p.snapshot().v1.status === "ready");
    p.prepare("v1", { start: 4, sound: true }, 30); await until(() => p.snapshot().v1.status === "ready");
    expect(f.calls.map((c) => [c.start, c.sound])).toEqual([[0, false], [4, false], [4, true]]);
  });
  it("two videos prepare independently: one failing does not touch the other", async () => {
    const f = fake({ prepare: (r) => (r.library_id === "bad" ? { ok: false, failure: { kind: "gone", retry: false } } : { ok: true, clip: clip({ id: `c-${r.library_id}` }) }) });
    const p = new LibraryClips(f.deps);
    p.prepare("good", DEFAULT_CHOICE, 30); p.prepare("bad", DEFAULT_CHOICE, 30);
    await until(() => !p.busy());
    expect(p.snapshot().good).toMatchObject({ status: "ready", clipId: "c-good" }); expect(p.snapshot().bad).toMatchObject({ status: "failed", failure: { kind: "gone", retry: false } });
  });
  it("a refusal can be tried again when it makes sense (Try again keeps the choice); a rejected cut cannot", async () => {
    let n = 0;
    const f = fake({ prepare: () => (++n === 1 ? { ok: false, failure: { kind: "network", retry: true } } : { ok: true, clip: clip() }) });
    const p = new LibraryClips(f.deps);
    p.prepare("v1", { start: 3, sound: false }, 30); await until(() => p.snapshot().v1.status === "failed");
    p.retry("v1"); await until(() => p.snapshot().v1.status === "ready");
    expect(f.calls.map((c) => c.start)).toEqual([3, 3]);
    const g = fake({ prepare: () => ({ ok: true, clip: clip({ status: "rejected", ready: false, message: "no" }) }) }); const q = new LibraryClips(g.deps);
    q.prepare("v1", DEFAULT_CHOICE, 30); await until(() => q.snapshot().v1.status === "failed");
    expect(q.snapshot().v1.failure).toMatchObject({ kind: "rejected", retry: false }); q.retry("v1"); expect(g.calls).toHaveLength(1);
  });
  it("still preparing after 45 s says so; it gives up after 10 minutes with a failure that can be tried again", async () => {
    const f = fake({ prepare: () => ({ ok: true, clip: clip({ status: "analysing", ready: false }) }), get: [{ ok: true, clip: clip({ status: "analysing", ready: false }) }] });
    const p = new LibraryClips(f.deps);
    p.prepare("v1", DEFAULT_CHOICE, 30);
    await until(() => p.snapshot().v1.slow === true);
    await until(() => p.snapshot().v1.status === "failed");
    expect(p.snapshot().v1.failure).toMatchObject({ kind: "check_failed", retry: true });
  });
  it("after a 409 (not ready): ask again for every video and wait; true when all are ready, false when one is not", async () => {
    const f = fake(); const p = new LibraryClips(f.deps);
    p.prepare("v1", { start: 1, sound: true }, 30); p.prepare("v2", DEFAULT_CHOICE, 30); await until(() => !p.busy());
    expect(await p.reprepare(["v1", "v2"])).toBe(true);
    expect(f.calls.slice(2).map((c) => [c.library_id, c.start, c.sound])).toEqual([["v1", 1, true], ["v2", 0, false]]);
    const g = fake({ prepare: (_r, n) => (n > 1 ? { ok: false, failure: { kind: "gone", retry: false } } : { ok: true, clip: clip() }) }); const q = new LibraryClips(g.deps);
    q.prepare("v1", DEFAULT_CHOICE, 30); await until(() => !q.busy()); expect(await q.reprepare(["v1"])).toBe(false);
  });
  it("a video that leaves the draft stops being prepared and is forgotten", async () => {
    const f = fake({ prepare: () => ({ ok: true, clip: clip({ status: "analysing", ready: false }) }), get: [{ ok: true, clip: clip({ status: "analysing", ready: false }) }] });
    const p = new LibraryClips(f.deps);
    p.prepare("v1", DEFAULT_CHOICE, 30); await until(() => f.gets.length > 0); p.forget("v1");
    expect(p.snapshot().v1).toBeUndefined(); const n = f.gets.length; await new Promise((r) => setTimeout(r, 5)); expect(f.gets.length).toBeLessThanOrEqual(n + 1); expect(p.busy()).toBe(false);
  });
});

describe("what the prepare call answers", () => {
  it("200 and 202 carry the clip; the refusals are the clip refusals; a video no longer in My media is its own case", () => {
    expect(prepareOutcome(200, { clip: { id: "c1", status: "ready", ready: true } })).toMatchObject({ ok: true, clip: { id: "c1", ready: true } });
    expect(prepareOutcome(202, { clip: { id: "c2", status: "analysing" } })).toMatchObject({ ok: true, clip: { id: "c2", ready: false } });
    expect(prepareOutcome(200, {})).toMatchObject({ ok: false, failure: { kind: "error", retry: true } });
    expect(parsePrepareRefusal(404, { code: "not_found", message: "x" })).toMatchObject({ kind: "gone", retry: false });
    expect(parsePrepareRefusal(429, { code: "video_upload_quota", message: "Come back tomorrow.", can_upgrade: true })).toMatchObject({ kind: "quota", message: "Come back tomorrow.", canUpgrade: true });
    expect(parsePrepareRefusal(403, { code: "video_upload_plan", requires_plan: "pro" })).toMatchObject({ kind: "plan", plan: "pro", retry: false });
    expect(parsePrepareRefusal(503, { code: "video_upload_paused" })).toMatchObject({ kind: "paused" });
    expect(parsePrepareRefusal(400, { code: "bad_request" })).toMatchObject({ kind: "bad_request", retry: false });
  });
  it("the words: the server's own sentence for a limit, ours for the rest; both languages", () => {
    expect(libFailureWords({ kind: "quota", message: "Server words.", retry: false }, en)).toBe("Server words.");
    expect(libFailureWords({ kind: "gone", retry: false }, en)).toContain("no longer in My media"); expect(libFailureWords({ kind: "gone", retry: false }, es)).toContain("ya no está en Mis medios");
    expect(libFailureWords({ kind: "network", retry: true }, en)).toContain("upload stopped");
  });
});
