// R250: a video attached on this computer goes from the file to the upload with no question: read, cut when bigger or longer than the API takes (the server's used_seconds, any length), handed over at once.
// Also: the three sources as ONE kind of item, and the sound switch re-making clips already added.
import { describe, expect, it } from "vitest";
import { ClipPrep } from "./clipPrep";
import type { PrepDeps } from "./clipPrep";
import { fromClip, fromLib, fromPhoto, fromPrep, leftOutLine } from "./attachItems";
import { ClipUploader, DEFAULT_USED_SECONDS, parseVideoUploadCaps } from "./videoClips";
import type { ClipDeps, ClipInput, ClipItem, VideoUploadCaps } from "./videoClips";
import type { Probe } from "./localVideo";

const MB = 1024 * 1024;
const caps = (o: Record<string, unknown> = {}): VideoUploadCaps => parseVideoUploadCaps({ enabled: true, available: true, clips_per_video: 500, max_bytes: 225 * MB, used_seconds: 15, formats: ["video/mp4", "video/quicktime", "video/webm"], api_url: "https://api.example.test/v", ...o })!;
const file = (name: string, size: number, type = "video/mp4") => ({ name, size, type, slice: () => new Blob() } as unknown as File);
const probe = (o: Partial<Probe> = {}): Probe => ({ duration: 20, width: 1920, height: 1080, hasAudio: true, poster: null, posterBlob: null, aspect: 16 / 9, ...o });
const tick = () => new Promise((r) => setTimeout(r, 0));

function rig(o: { probe?: (f: File) => Promise<Probe>; trim?: PrepDeps["trim"]; canTrim?: boolean; caps?: VideoUploadCaps; sound?: boolean } = {}) {
  const handed: ClipInput[] = []; const trims: { seconds: number; withAudio: boolean }[] = [];
  const deps: PrepDeps = {
    probe: o.probe ?? (async () => probe()),
    trim: o.trim ?? (async (_f, t) => { trims.push({ seconds: t.seconds, withAudio: t.withAudio }); t.onProgress(50); return { ok: true, blob: new Blob([new Uint8Array(10)]), contentType: "video/webm" }; }),
    canTrim: () => o.canTrim ?? true, caps: () => o.caps ?? caps(), sound: () => o.sound ?? true, hand: (input) => { handed.push(input); return `c${handed.length}`; },
  };
  return { prep: new ClipPrep(deps), handed, trims };
}

describe("a video of this computer: no question, any length", () => {
  it("within the allowance it goes up as it is, with the sound switch's choice and what the browser saw", async () => {
    const { prep, handed } = rig();
    const [k] = prep.add([file("a.mp4", 100 * MB)]); await tick();
    expect(handed).toHaveLength(1); expect(handed[0]).toMatchObject({ name: "a.mp4", useAudio: true, trimmedLocally: false, contentType: "video/mp4", duration: 20, hasAudio: true });
    expect(prep.clipKeyOf(k)).toBe("c1"); expect(prep.snapshot().items).toEqual([]);   // handed over: the uploader owns it now
  });
  it("a 20 minute video is a normal video: the browser cuts the first used_seconds (the server's number, 15), nothing is refused for its length", async () => {
    const { prep, handed, trims } = rig({ probe: async () => probe({ duration: 20 * 60 }) });
    prep.add([file("long.mp4", 90 * MB)]); await tick(); await tick();
    expect(trims).toEqual([{ seconds: 15, withAudio: true }]); expect(handed[0]).toMatchObject({ trimmedLocally: true, contentType: "video/webm" });
  });
  it("a file over the upload allowance is cut whatever its length; the cut follows the server's number when it changes (12 here, not a constant)", async () => {
    const { prep, trims } = rig({ caps: caps({ used_seconds: 12 }) });
    prep.add([file("big.mp4", 1500 * MB)]); await tick(); await tick();
    expect(trims[0].seconds).toBe(12);
    expect(DEFAULT_USED_SECONDS).toBe(15); expect(caps({ used_seconds: undefined }).usedSeconds).toBe(15); expect(caps({ used_seconds: 20 }).usedSeconds).toBe(20);
  });
  it("sound: a video the browser saw has no sound is sent without it; the switch off sends none", async () => {
    const a = rig({ probe: async () => probe({ hasAudio: false }) }); a.prep.add([file("a.mp4", MB)]); await tick(); expect(a.handed[0].useAudio).toBe(false);
    const b = rig({ sound: false }); b.prep.add([file("b.mp4", MB)]); await tick(); expect(b.handed[0].useAudio).toBe(false);
  });
  it("cuts run one at a time (a cut plays the video in real time), in the order attached", async () => {
    let running = 0, peak = 0; const order: string[] = [];
    const { prep } = rig({ probe: async () => probe({ duration: 900 }), trim: async (f) => { running++; peak = Math.max(peak, running); await tick(); order.push((f as any).name); running--; return { ok: true, blob: new Blob([new Uint8Array(4)]), contentType: "video/webm" }; } });
    prep.add([file("1.mp4", MB), file("2.mp4", MB), file("3.mp4", MB)]); for (let i = 0; i < 12; i++) await tick();
    expect(peak).toBe(1); expect(order).toEqual(["1.mp4", "2.mp4", "3.mp4"]);
  });
  it("what cannot be used says so with the reason and is not sent: not a video we read, empty, a browser that cannot cut a big file", async () => {
    const a = rig(); a.prep.add([file("x.avi", MB, "video/x-msvideo")]); await tick();
    expect(a.prep.snapshot().items[0]).toMatchObject({ state: "failed", reason: "type" }); expect(a.handed).toHaveLength(0);
    const b = rig(); b.prep.add([file("e.mp4", 0)]); await tick(); expect(b.prep.snapshot().items[0]).toMatchObject({ state: "failed", reason: "empty" });
    const c = rig({ canTrim: false }); c.prep.add([file("big.mp4", 1500 * MB)]); await tick(); expect(c.prep.snapshot().items[0]).toMatchObject({ state: "failed", reason: "too_big" });
  });
  it("a cut that failed can be tried again; a refused file cannot; removing stops it", async () => {
    let ok = false;
    const { prep, handed } = rig({ probe: async () => probe({ duration: 900 }), trim: async () => (ok ? { ok: true, blob: new Blob([new Uint8Array(4)]), contentType: "video/webm" } : { ok: false, reason: "failed" }) });
    const [k] = prep.add([file("a.mp4", MB)]); await tick(); await tick();
    expect(prep.snapshot().items[0]).toMatchObject({ state: "failed", reason: "cut" });
    ok = true; prep.retry(k); await tick(); await tick(); expect(handed).toHaveLength(1);
    const { prep: p2 } = rig(); const [k2] = p2.add([file("b.mp4", MB)]); p2.remove(k2); await tick(); expect(p2.keys()).toEqual([]);
  });
  it("files get their keys at once, in the order given (the strip shows them in place before anything is read)", () => {
    const { prep } = rig({ probe: () => new Promise(() => {}) });
    expect(prep.add([file("a.mp4", MB), file("b.mp4", MB)])).toEqual(["v1", "v2"]); expect(prep.snapshot().items.map((i) => i.state)).toEqual(["preparing", "preparing"]);
  });
});

describe("the three sources as one kind of item", () => {
  const photo = (state: string, o: Record<string, unknown> = {}) => fromPhoto({ key: "k1", name: "a.jpg", state, pct: 40, bytes: 1, attempts: 0, ...o } as any, "blob:t");
  it("photos: queued waits, uploading has its percent, done and duplicate are ready, failures say whether Try again can help, cancelled is not an item", () => {
    expect(photo("queued")).toMatchObject({ id: "p:k1", kind: "photo", status: "waiting", thumb: "blob:t" });
    expect(photo("uploading")).toMatchObject({ status: "uploading", pct: 40 }); expect(photo("preparing")).toMatchObject({ status: "preparing" });
    expect(photo("done")).toMatchObject({ status: "ready", pct: 100 }); expect(photo("duplicate")).toMatchObject({ status: "ready" });
    expect(photo("failed")).toMatchObject({ status: "failed", retry: true }); expect(photo("unsupported")).toMatchObject({ status: "failed", retry: false, reason: "cx.item.photo_unreadable" }); expect(photo("no_space")).toMatchObject({ retry: false, reason: "cx.item.no_space" });
    expect(photo("cancelled")).toBeNull();
  });
  const clip = (state: ClipItem["state"], o: Partial<ClipItem> = {}) => fromClip({ key: "c1", name: "a.mp4", state, pct: 30, useAudio: true, bytes: 1, slow: false, duration: 14, ...o } as ClipItem, "v1");
  it("videos going up: waiting, preparing (hashing, and the server making it ready), uploading, ready; the page's own id stays", () => {
    expect(clip("queued")).toMatchObject({ id: "v1", kind: "video", status: "waiting", duration: 14 }); expect(clip("hashing")).toMatchObject({ status: "preparing" }); expect(clip("analysing")).toMatchObject({ status: "preparing" });
    expect(clip("uploading")).toMatchObject({ status: "uploading", pct: 30 }); expect(clip("ready")).toMatchObject({ status: "ready", pct: 100 });
    expect(clip("failed", { failure: { kind: "network", retry: true } })).toMatchObject({ status: "failed", retry: true }); expect(clip("failed", { failure: { kind: "plan", retry: false } })).toMatchObject({ retry: false, reason: "cx.item.not_allowed" });
    expect(clip("rejected")).toMatchObject({ status: "failed", retry: false });
  });
  it("a video in preparation or refused on this computer", () => {
    expect(fromPrep({ key: "v3", name: "a.mp4", state: "preparing", pct: 20, duration: 30 })).toMatchObject({ id: "v3", status: "preparing", duration: 30 });
    expect(fromPrep({ key: "v3", name: "a.mp4", state: "failed", pct: 0, reason: "cut" })).toMatchObject({ status: "failed", retry: true, reason: "cx.item.cut_failed" });
    expect(fromPrep({ key: "v3", name: "a.mp4", state: "failed", pct: 0, reason: "type" })).toMatchObject({ retry: false, reason: "cx.item.unreadable" });
  });
  it("My media: a photo is ready; a video is ready once the server made it ready; a failure says Try again only when it can help", () => {
    const v = { id: "m1", thumb_url: "https://t/m1.jpg", kind: "video" as const, duration: 154 };
    expect(fromLib({ id: "m0", thumb_url: "", kind: "photo" }, undefined, true)).toMatchObject({ id: "l:m0", kind: "photo", status: "ready", source: "library" });
    expect(fromLib(v, undefined, true)).toMatchObject({ kind: "video", status: "preparing", duration: 154 });
    expect(fromLib(v, { status: "preparing", choice: { start: 0, sound: true } }, true).status).toBe("preparing");
    expect(fromLib(v, { status: "ready", choice: { start: 0, sound: true } }, true).status).toBe("ready");
    expect(fromLib(v, { status: "failed", choice: { start: 0, sound: true }, failure: { kind: "network", retry: true } }, true)).toMatchObject({ status: "failed", retry: true });
    expect(fromLib(v, { status: "failed", choice: { start: 0, sound: true }, failure: { kind: "gone", retry: false } }, true)).toMatchObject({ retry: false, reason: "cx.item.gone" });
    expect(fromLib(v, undefined, false).status).toBe("ready");   // nothing to prepare without the video feature
    expect(fromLib({ ...v, legacy: true }, undefined, true).status).toBe("ready");
  });
});

describe("the sound switch re-makes clips already added", () => {
  function deps() {
    const slots: { sound: boolean }[] = []; const removed: string[] = [];
    const d: ClipDeps = {
      sha256: async () => "h", createSlot: async (req) => { slots.push({ sound: req.use_audio }); return { kind: "slot", id: `id${slots.length}`, url: "https://s3/x", fields: {} }; },
      post: async () => ({ ok: true }), analyse: async (id) => ({ ok: true, clip: { id, status: "ready", ready: true, useAudio: slots[slots.length - 1].sound } }),
      getClip: async () => ({ ok: false }), remove: async (id) => { removed.push(id); }, sleep: async () => {}, now: () => 0,
    };
    return { d, slots, removed };
  }
  const input = (o: Partial<ClipInput> = {}): ClipInput => ({ blob: new Blob([new Uint8Array(8)]), name: "a.mp4", contentType: "video/mp4", useAudio: true, ...o });
  it("a clip sent with sound is sent again without it (and the first copy is deleted); one the browser saw has no sound is left alone", async () => {
    const { d, slots, removed } = deps(); const u = new ClipUploader(d);
    u.add(input()); u.add(input({ name: "silent.mp4", hasAudio: false, useAudio: false })); u.add(input({ name: "c.mp4" }));
    for (let i = 0; i < 20; i++) await tick();
    expect(slots.map((s) => s.sound)).toEqual([true, false, true]);
    expect(u.setSound(false)).toBe(2);
    for (let i = 0; i < 20; i++) await tick();
    expect(slots.map((s) => s.sound)).toEqual([true, false, true, false, false]); expect(removed).toEqual(["id1", "id3"]);
    expect(u.snapshot().items.every((i) => i.state === "ready" && i.useAudio === false)).toBe(true);
    expect(u.setSound(false)).toBe(0);   // nothing differs now
  });
});

describe("after completion: what was left out, one quiet line (spec 3.14, docs/ONE_FLOW_S0_2026-11-30.md)", () => {
  it("shows the server's sentence only when something was left out; nothing when everything was used or the server sent nothing", () => {
    const line = "Your video uses 26 of your 102 photos and videos, the ones that fit its length best.";
    expect(leftOutLine({ left_out: { count: 76 }, left_out_line: line })).toBe(line);
    expect(leftOutLine({ left_out: { count: 0 }, left_out_line: line })).toBeNull();
    expect(leftOutLine({ used: { total: 5 } })).toBeNull(); expect(leftOutLine({ left_out_line: "" })).toBeNull(); expect(leftOutLine(null)).toBeNull();
    expect(leftOutLine({ left_out_line: line })).toBe(line);   // a line without a count is still the server's word
  });
});
