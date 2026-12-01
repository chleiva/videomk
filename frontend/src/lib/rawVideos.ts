// Raw videos in My media (docs/MEDIA_VIDEOS_RAW_2026-11-29.md, tracker R186). Adding a video stores the person's file exactly as it is: no question, no trim, no sound choice. The 5 seconds
// and the sound are asked later, in Create. This file is the queue behind "Add": any number of files (the owner picked 25 and only one arrived), each its own tile with its own progress,
// retry and failure, so ONE failure never stops the others.
//
// Pure parts first (limits, the answers of the library API, failure words), then the RawAdder state machine. ITS NETWORK, HASHING AND CLOCK ARE INJECTED (RawDeps), so the whole flow is
// tested without a browser or a server (rawVideos.test.ts). The real network is rawVideoDeps.ts.
//
// The flow per file: (hash when cheap) -> slot (POST /items, up to 50 files in one call) -> upload straight to S3 (one POST, or a multipart one part at a time with resume) ->
// complete (POST /items/{id}) -> the server works (poll GET /items?ids= for everyone at once) -> ready: the list is reloaded once for the whole group and the tiles settle.
// Wording rule (same as clips): nothing here, or in the strings it picks, ever says check, scan, verify, safe, safety or review.
import { DEFAULT_MAX_FILE_BYTES, DEFAULT_MAX_SECONDS, parsePhoto } from "./library";
import type { Photo } from "./library";
import { contentTypeOf } from "./videoClips";

// ---------------------------------------------------------------- limits (the server decides; these only spare a pointless upload)
export const RAW_TYPES = ["video/mp4", "video/quicktime", "video/webm", "video/x-m4v"] as const;
export const SLOTS_PER_CALL = 50;        // the server's bulk limit
export const UPLOADS_AT_ONCE = 3;        // files sent at the same time; the rest wait their turn
export const POLL_MS = 2000;             // the bulk poll
export const PART_TRIES = 3;             // one part is tried this many times before the file fails (and can be tried again by the person)
export const MAX_REFRESHES = 4;          // fresh upload links asked for during ONE upload (the links last two hours; a 20 GB file on a slow line can outlive two of them). Was 1
export const LINK_FRESH_MS = 100 * 60 * 1000;   // links older than this are renewed BEFORE a part starts (they last two hours); this renewal does not count against MAX_REFRESHES
export const MAX_LATER_ROUNDS = 100;     // a bulk item the server answered `batch_full` is asked again at most this many rounds (the server lets the first item of a bulk through, so one round always moves)
export const SPEED_MIN_BYTES = 8 * 1024 * 1024;   // only a part or post of at least this size says anything about the line
export const HASH_MAX_BYTES = 128 * 1024 * 1024;   // a file up to this size is fingerprinted in the browser (same file = same id after an interruption); bigger ones are not read into memory
export const FLUSH_MS = 400;             // videos that become ready within this window reload the list ONCE
export const DEFAULT_LINK_SECONDS = 7200;

// ---------------------------------------------------------------- failures and the words for them
export type RawFailKind = "type" | "empty" | "too_big" | "too_long" | "upload" | "processing" | "full" | "storage" | "adds" | "paused" | "plan" | "rejected" | "bad_request" | "transient_full" | "error";
export interface RawFailure { kind: RawFailKind; message?: string; retry: boolean; canUpgrade?: boolean; plan?: string | null; limit?: number; /** a local too_big: this file, and the most we add (bytes) */ size?: number; max?: number }
const RETRY: Record<RawFailKind, boolean> = { type: false, empty: false, too_big: false, too_long: false, upload: true, processing: true, full: false, storage: false, adds: false, paused: true, plan: false, rejected: false, bad_request: false, transient_full: true, error: true };
export const rawFail = (kind: RawFailKind, message?: string, extra: Partial<RawFailure> = {}): RawFailure => ({ kind, retry: RETRY[kind], ...(message ? { message: message.slice(0, 300) } : {}), ...extra });

const str = (v: unknown): string | undefined => (typeof v === "string" && v ? v : undefined);
const num = (v: unknown, d = 0): number => (typeof v === "number" && Number.isFinite(v) ? v : d);

/** A refusal of the library (a bulk item with `status: "error"`, or a whole-call error): its `code` and its message, which the server already wrote in the person's language. */
export function parseSlotError(code: unknown, status: number, body: any): RawFailure {
  const c = typeof code === "string" ? code : "";
  const message = str(body?.message);
  const upgrade = { canUpgrade: body?.can_upgrade === true, plan: str(body?.requires_plan) ?? null };
  if (c === "transient_full") return rawFail("transient_full", message);   // R315: too many whole videos of Create waiting to be used (their own counter): it clears once a video made from them is done
  if (c === "unsupported_type") return rawFail("type", message);
  if (c === "too_big" || status === 413) return rawFail("too_big", message);
  if (c === "library_videos_full" || status === 402 && c !== "storage_full") return rawFail("full", message, { ...upgrade, limit: num(body?.limit_items) || undefined });
  if (c === "storage_full") return rawFail("storage", message);
  if (c === "library_video_adds" || status === 429) return rawFail("adds", message);
  if (c === "video_upload_paused" || status === 503) return rawFail("paused", message);
  if (c === "video_upload_plan" || status === 403) return rawFail("plan", message, upgrade);
  if (c === "bad_request" || c === "unsupported") return rawFail("bad_request", message);
  return rawFail("error", message);
}

type T = (k: string, v?: Record<string, string | number>) => string;
/** The kinds whose server sentence is shown as it is (it knows the plan, the numbers and the person's language). */
const SERVER_WORDS: RawFailKind[] = ["full", "storage", "adds", "paused", "plan", "rejected", "too_long", "too_big", "type", "bad_request"];
/** One plain sentence: what failed. The server's own for a limit or a refusal, else ours. Never a reason a video was turned down. */
export function rawFailureWords(f: RawFailure, t: T, v: { maxBytes?: number; maxMinutes?: number; plan?: string; n?: number } = {}): string {
  if (f.message && SERVER_WORDS.includes(f.kind)) return f.message;
  switch (f.kind) {
    case "type": return t("media.v_err_type");
    case "empty": return t("media.v_err_empty");
    case "too_big":
      if (f.size && f.size > 0) return t("media.v_err_too_big_size", { size: sizeWords(f.size), max: sizeWords(f.max ?? v.maxBytes ?? DEFAULT_MAX_FILE_BYTES) });   // this file's own size: "This video is 12.4 GB. The most we can add is 10 GB."
      return t("media.v_err_too_big", { limit: sizeWords(v.maxBytes ?? DEFAULT_MAX_FILE_BYTES) });
    case "too_long": {
      const m = v.maxMinutes ?? DEFAULT_MAX_SECONDS / 60;
      return m >= 120 && m % 60 === 0 ? t("media.v_err_too_long_h", { n: m / 60 }) : t("media.v_err_too_long", { n: m });
    }
    case "upload": return t("media.v_err_upload");
    case "full": return t(f.canUpgrade ? "media.v_full_upgrade" : "media.v_full", { n: f.limit ?? v.n ?? 0 });
    case "storage": return t("media.v_err_storage");
    case "adds": return t("media.v_err_adds");
    case "paused": return t("media.v_err_paused");
    case "plan": return v.plan || f.plan ? t("media.v_err_plan_named", { plan: v.plan ?? f.plan ?? "" }) : t("media.v_err_plan");
    case "rejected": return t("media.v_err_rejected");
    case "transient_full": return t("cx.wf.full");
    default: return t("media.v_err_generic");
  }
}
/** "20 GB", "20.1 GB", "150 MB": decimal units, the same the phones, the plans and the server use (a 20 GB limit is 20,000,000,000 bytes). */
export function sizeWords(bytes: number): string {
  const gb = bytes / 1e9;
  return gb >= 1 ? `${Math.round(gb * 10) / 10} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`;
}

// ---------------------------------------------------------------- what the library answers
export interface PartLink { n: number; url: string; bytes?: number }
export type UploadPlan = { type: "post"; url: string; fields: Record<string, string> } | { type: "multipart"; partSize: number; parts: PartLink[] };
export interface DonePart { n: number; etag: string }
export type SlotAnswer =
  | { status: "upload"; id: string; plan: UploadPlan; done: DonePart[]; expiresIn: number }
  | { status: "processing"; id: string }
  | { status: "failed"; id: string }                   // the file is there, the work failed: "complete" again retries
  | { status: "duplicate"; item: Photo | null }        // already in My media: nothing to upload
  | { status: "later" }                                 // `batch_full`: the answer of that bulk was full; nothing was reserved, ask for this one in the next bulk
  | { status: "error"; failure: RawFailure };

/** One entry of a bulk slot answer (or a single answer). Anything unexpected is an error that can be tried again, never a throw. */
export function parseSlotAnswer(a: any): SlotAnswer {
  if (!a || typeof a !== "object") return { status: "error", failure: rawFail("error") };
  const id = str(a.id);
  if (a.status === "duplicate") return { status: "duplicate", item: a.item ? parsePhoto(a.item) : null };
  if (a.status === "error" && a.code === "batch_full") return { status: "later" };
  if (a.status === "error") return { status: "error", failure: parseSlotError(a.code, 400, a) };
  if (a.status === "processing" && id) return { status: "processing", id };
  if (a.status === "failed" && id) return { status: "failed", id };
  if (a.status === "upload" && id && a.upload && typeof a.upload === "object") {
    const u = a.upload;
    const done: DonePart[] = Array.isArray(a.parts_done) ? a.parts_done.filter((p: any) => Number.isInteger(p?.n) && p.n > 0 && typeof p.etag === "string" && p.etag).map((p: any) => ({ n: p.n, etag: p.etag })) : [];
    const expiresIn = num(a.expires_in) > 0 ? num(a.expires_in) : DEFAULT_LINK_SECONDS;
    if (u.type === "post" && typeof u.url === "string" && u.fields && typeof u.fields === "object") return { status: "upload", id, plan: { type: "post", url: u.url, fields: u.fields }, done, expiresIn };
    if (u.type === "multipart" && Array.isArray(u.parts) && num(u.part_size) > 0) {
      const parts = u.parts.filter((p: any) => Number.isInteger(p?.n) && p.n > 0 && typeof p.url === "string").map((p: any): PartLink => ({ n: p.n, url: p.url, ...(num(p.bytes) > 0 ? { bytes: num(p.bytes) } : {}) })).sort((x: PartLink, y: PartLink) => x.n - y.n);
      if (parts.length) return { status: "upload", id, plan: { type: "multipart", partSize: num(u.part_size), parts }, done, expiresIn };
    }
  }
  return { status: "error", failure: rawFail("error") };
}

/** `POST /items/{id} {links: true}`: fresh links for an unfinished slot of this account (same id, same reserved space, no hash), or where the file went instead. */
export type LinksResult =
  | { kind: "upload"; answer: Extract<SlotAnswer, { status: "upload" }> }
  | { kind: "processing" } | { kind: "failed" }
  | { kind: "ready"; item: Photo | null }
  | { kind: "rejected"; failure: RawFailure }
  | { kind: "not_found" }
  | { kind: "error"; failure: RawFailure };
export function parseLinksAnswer(status: number, body: any): LinksResult {
  if (status === 404) return { kind: "not_found" };
  if (status === 0) return { kind: "error", failure: rawFail("upload") };
  const st = body?.status;
  if (status === 200 && st === "upload") { const a = parseSlotAnswer(body); return a.status === "upload" ? { kind: "upload", answer: a } : { kind: "error", failure: rawFail("error") }; }
  if (st === "processing") return { kind: "processing" };
  if (st === "failed") return { kind: "failed" };
  if (status >= 200 && status < 300 && st === "ready") return { kind: "ready", item: body.item ? parsePhoto(body.item) : null };
  if (status >= 200 && status < 300 && st === "rejected") return { kind: "rejected", failure: rejectedFailure(body.code, str(body.message)) };
  return { kind: "error", failure: parseSlotError(body?.code ?? body?.error, status, body) };
}

export type PollStatus = "uploading" | "processing" | "ready" | "failed" | "rejected" | "duplicate" | "not_found";
export interface PollEntry { id: string; status: PollStatus; item: Photo | null; failure?: RawFailure }
/** `GET /items?ids=`: one entry per id. A status we do not know counts as still processing. */
export function parsePoll(body: any): PollEntry[] {
  if (!Array.isArray(body?.items)) return [];
  const out: PollEntry[] = [];
  for (const e of body.items) {
    const id = str(e?.id);
    if (!id) continue;
    const s = e.status;
    const item = e.item ? parsePhoto(e.item) : null;
    if (s === "ready" || s === "duplicate") out.push({ id, status: s, item });
    else if (s === "failed") out.push({ id, status: "failed", item: null, failure: rawFail("processing", str(e.message)) });
    else if (s === "rejected") out.push({ id, status: "rejected", item: null, failure: rejectedFailure(e.code, str(e.message)) });
    else if (s === "not_found") out.push({ id, status: "not_found", item: null });
    else out.push({ id, status: s === "uploading" ? "uploading" : "processing", item: null });
  }
  return out;
}
function rejectedFailure(code: unknown, message?: string): RawFailure {
  return code === "too_long" ? rawFail("too_long", message) : code === "too_big" ? rawFail("too_big", message) : code === "unsupported" ? rawFail("type", message) : rawFail("rejected", message);
}

// ---------------------------------------------------------------- the file as the person picked it
export type LocalProblem = "type" | "empty" | "too_big" | "too_long" | null;
/** What is wrong with the file before anything is sent (the type, an empty file, the size, a known length). The server still decides everything else. */
export function localProblem(f: { size: number; type: string; name?: string }, o: { maxBytes?: number; maxSeconds?: number; duration?: number | null } = {}): LocalProblem {
  if (f.size <= 0) return "empty";
  if (!contentTypeOf(f, RAW_TYPES)) return "type";
  if (f.size > (o.maxBytes ?? DEFAULT_MAX_FILE_BYTES)) return "too_big";
  if (o.duration != null && Number.isFinite(o.duration) && o.duration > (o.maxSeconds ?? DEFAULT_MAX_SECONDS) + 0.5) return "too_long";
  return null;
}
export const problemFailure = (p: Exclude<LocalProblem, null>, extra: Partial<RawFailure> = {}): RawFailure => rawFail(p, undefined, extra);
/** The content type the server wants for this file (the browser's own when it is one of ours, else from the extension). */
export const rawContentType = (f: { type: string; name?: string }): string | null => contentTypeOf(f, RAW_TYPES);

// ---------------------------------------------------------------- the queue
export type RawStage = "waiting" | "uploading" | "processing" | "saving" | "failed";
export interface RawTile { key: string; name: string; bytes: number; poster?: string; aspect?: number; duration?: number; stage: RawStage; pct: number; failure?: RawFailure }
export interface RawSnapshot {
  tiles: RawTile[];
  /** files on their way (not failed, not yet in the grid) */ active: number;
  /** files that did not make it (each has its own line and Try again) */ failed: number;
  /** files added in this batch, and how many of those were already in My media */ added: number; already: number;
}

export interface SlotRequest { size_bytes: number; content_type: string; sha256?: string; /** R315: a video attached to ONE Create, hidden from My media (its own counter, removed days after its last use) */ transient?: true }
export type SlotsResult = { ok: true; answers: SlotAnswer[] } | { ok: false; failure: RawFailure };
export type CompleteResult = { ok: true; status: "processing" } | { ok: true; status: "ready"; item: Photo | null } | { ok: false; failure: RawFailure; /** the upload itself is not whole: send it again from the slot */ reupload?: boolean };
export type PostResult = { ok: true } | { ok: false; code: "aborted" | "failed" };
export type PartResult = { ok: true; etag: string } | { ok: false; code: "aborted" | "failed"; /** the link expired */ expired?: boolean };
export interface Probed { duration?: number | null; poster?: string | null; aspect?: number | null; hasAudio?: boolean | null }

export interface RawDeps {
  /** sha256 of the exact bytes, or null when the file is too big to read into memory (then the server fingerprints it). */
  sha256(file: Blob): Promise<string | null>;
  /** R271: the sampled fingerprint (12 MiB read) of a file too big for [sha256]: sent as its same-file key so a known big video is never uploaded. Optional: without it the server fingerprints after the upload. */
  fingerprint?(file: Blob): Promise<string | null>;
  slots(items: SlotRequest[]): Promise<SlotsResult>;
  post(plan: { url: string; fields: Record<string, string> }, file: Blob, onProgress: (pct: number) => void, signal: AbortSignal): Promise<PostResult>;
  putPart(url: string, part: Blob, onProgress: (loaded: number) => void, signal: AbortSignal): Promise<PartResult>;
  complete(id: string, parts?: DonePart[]): Promise<CompleteResult>;
  /** Fresh links for the slot the server already holds for `id` (keeps the id, the reserved space and the parts that arrived; needs no hash). Optional: without it a refresh asks for a new slot. */
  links?(id: string): Promise<LinksResult>;
  poll(ids: string[]): Promise<PollEntry[] | null>;
  /** The device's own first look at the file (poster, length), for the tile; optional and never blocks the upload. */
  probe?(file: File): Promise<Probed | null>;
  /** The page lets go of a poster it made. */
  revoke?(poster: string): void;
  /** A part (or a whole post) of `bytes` (at least SPEED_MIN_BYTES) went up in `ms`: the page keeps a moving average to say how long a big add will take. Optional. */
  onSpeed?(bytes: number, ms: number): void;
  /** Called ONCE for a group of videos that became ready together (with the items as the server listed them): the page reloads the list here, so the tiles never leave a gap. */
  onReady(items: Photo[]): Promise<void> | void;
  sleep(ms: number): Promise<void>;
  now(): number;
}
export interface RawLimits { maxBytes: number; maxSeconds: number }
/** R315. `transient`: every slot is asked with `transient: true` (the whole videos of Create). `keep`: a video that is ready stays in the queue with its library id (`list()`), because Create
 *  names it in its requests; without it a ready video leaves the queue (My media: it is in the grid then). */
export interface RawOptions { transient?: boolean; keep?: boolean }
/** One video of a `keep` queue, ready or not, in the order added. `libraryId`: the library's id once it is ready. `owned`: this queue uploaded it and the server says it is transient, so removing
 *  it may delete the server's copy (a video that was already in My media, or already there from an earlier Create, is never ours to delete). */
export interface KeptTile extends Omit<RawTile, "stage"> { stage: RawStage | "ready"; libraryId?: string; owned: boolean; hasAudio?: boolean }

type Resume = "slot" | "upload" | "complete";
interface Entry {
  item: RawTile; file: File; ct: string | null; ctl: AbortController; run: number;
  id?: string; sha?: string | null; hashed: boolean; slot?: Extract<SlotAnswer, { status: "upload" }>; slotAt: number; parts: Map<number, string>;
  resume: Resume; dup: boolean; settled: boolean; photo: Photo | null; hasAudio?: boolean;
}

export class RawAdder {
  private entries: Entry[] = [];
  private listeners = new Set<() => void>();
  private cached: RawSnapshot | null = null;
  private cachedList: KeptTile[] | null = null;
  private seq = 0;
  private used = 0;                         // upload places held
  private waiters: Array<() => void> = [];  // files waiting for a place, in order
  private hashChain: Promise<unknown> = Promise.resolve();
  private probeChain: Promise<unknown> = Promise.resolve();
  private polling = false;
  private disposed = false;
  private readyBatch: Entry[] = [];
  private flushing = false;
  private addedN = 0;
  private alreadyN = 0;
  constructor(private deps: RawDeps, private limits: RawLimits = { maxBytes: DEFAULT_MAX_FILE_BYTES, maxSeconds: DEFAULT_MAX_SECONDS }, private opts: RawOptions = {}) {}

  setLimits(l: RawLimits): void { this.limits = l; }
  subscribe(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  private emit() { this.cached = null; this.cachedList = null; for (const l of this.listeners) l(); }
  dispose(): void { this.disposed = true; for (const e of this.entries) { e.ctl.abort(); e.run++; } this.listeners.clear(); }

  snapshot(): RawSnapshot {
    if (this.cached) return this.cached;
    const tiles = this.entries.filter((e) => !e.settled).map((e) => ({ ...e.item }));
    return (this.cached = { tiles, active: tiles.filter((t) => t.stage !== "failed").length, failed: tiles.filter((t) => t.stage === "failed").length, added: this.addedN, already: this.alreadyN });
  }
  busy(): boolean { return this.snapshot().active > 0; }
  /** R315 (`keep` queues): every video, ready or not, in the order added. A ready one carries its library id. The same array until something changes. */
  list(): KeptTile[] {
    if (this.cachedList) return this.cachedList;
    return (this.cachedList = this.entries.map((e): KeptTile => {
      const hasAudio = e.photo?.kind === "video" && typeof e.photo.hasAudio === "boolean" ? e.photo.hasAudio : e.hasAudio;
      const duration = e.item.duration ?? (e.photo?.duration && e.photo.duration > 0 ? e.photo.duration : undefined);
      const base = { ...e.item, ...(duration ? { duration } : {}), ...(typeof hasAudio === "boolean" ? { hasAudio } : {}), ...(!e.item.poster && e.photo?.thumb_url ? { poster: e.photo.thumb_url } : {}) };
      const libraryId = e.settled ? e.photo?.id ?? e.id : undefined;
      return e.settled && libraryId ? { ...base, stage: "ready", pct: 100, libraryId, owned: this.owned(e) } : { ...base, owned: false };
    }));
  }
  private owned(e: Entry): boolean { return e.settled && !e.dup && e.photo?.transient === true; }
  /** Every id the server holds for what is on its way (ready ones excluded): handy to say how many videos will appear. */
  idsInFlight(): string[] { return this.entries.filter((e) => !e.settled && e.id && e.item.stage !== "failed").map((e) => e.id as string); }

  // ------------------------------------------------------------ adding
  /** Any number of files. Each one gets its tile at once; the ones that cannot be used say why and the rest go on. Returns the tile keys. */
  add(files: File[]): string[] {
    if (!files.length) return [];
    if (this.snapshot().active === 0) { this.addedN = 0; this.alreadyN = 0; }   // a new batch: the summary line counts from here
    const made = files.map((f) => this.make(f));
    this.emit();
    void this.begin(made.filter((e) => e.item.stage !== "failed"));
    for (const e of made) void this.look(e);
    return made.map((e) => e.item.key);
  }

  private make(file: File): Entry {
    const key = `r${++this.seq}`;
    const ct = rawContentType(file);
    const e: Entry = { item: { key, name: file.name, bytes: file.size, stage: "waiting", pct: 0 }, file, ct, ctl: new AbortController(), run: 0, hashed: false, slotAt: 0, parts: new Map(), resume: "slot", dup: false, settled: false, photo: null };
    const bad = localProblem(file, { maxBytes: this.limits.maxBytes });
    if (bad) { e.item.stage = "failed"; e.item.failure = problemFailure(bad, bad === "too_big" ? { size: file.size, max: this.limits.maxBytes } : {}); }
    this.entries.push(e);
    return e;
  }

  /** The device's first look (poster, length) for the tile. A file longer than the limit is said so before it is sent (when this finishes in time); never blocks. */
  private async look(e: Entry): Promise<void> {
    if (!this.deps.probe) return;
    const probe = this.deps.probe;
    // one file at a time: a <video> per file for 25 files at once would choke the page
    const turn: Promise<Probed | null> = this.probeChain.then(async () => { if (e.settled || this.disposed || !this.entries.includes(e)) return null; try { return await probe(e.file); } catch { return null; } });
    this.probeChain = turn.catch(() => undefined);
    const p = await turn;
    if (!p) return;
    if (e.settled || this.disposed || !this.entries.includes(e)) { if (p.poster) this.deps.revoke?.(p.poster); return; }
    if (p.poster) e.item.poster = p.poster;
    if (p.aspect && p.aspect > 0) e.item.aspect = p.aspect;
    if (p.duration && p.duration > 0) e.item.duration = p.duration;
    if (typeof p.hasAudio === "boolean") e.hasAudio = p.hasAudio;
    if (p.duration && p.duration > this.limits.maxSeconds + 0.5 && !e.slot && !e.id && e.item.stage === "waiting") this.fail(e, e.run, rawFail("too_long"), "slot");
    this.emit();
  }

  private live(e: Entry, run: number): boolean { return e.run === run && !e.ctl.signal.aborted && !this.disposed; }
  private fail(e: Entry, run: number, failure: RawFailure, resume: Resume): void {
    if (!this.live(e, run)) return;
    e.resume = resume; e.item.stage = "failed"; e.item.failure = failure; e.item.pct = 0;
    this.emit();
  }

  // ------------------------------------------------------------ step 1: fingerprint, then slots for the whole group in as few calls as the server takes
  private async begin(list: Entry[]): Promise<void> {
    const runs = new Map(list.map((e) => [e, e.run] as const));
    for (const e of list) { if (!e.hashed) await this.hash(e); }
    const ready = list.filter((e) => this.live(e, runs.get(e) as number) && e.item.stage === "waiting");
    // A bulk answer carries every part link of every big file, so the server may answer `batch_full` for the files that did not fit (nothing reserved): they are asked for again,
    // in the next call. The first file of a call always fits, so each round moves; MAX_LATER_ROUNDS only guards against a server that never lets one through.
    let todo = ready;
    for (let round = 0; todo.length && round < MAX_LATER_ROUNDS; round++) {
      const later: Entry[] = [];
      for (let i = 0; i < todo.length; i += SLOTS_PER_CALL) {
        const chunk = todo.slice(i, i + SLOTS_PER_CALL).filter((e) => this.live(e, runs.get(e) as number) && e.item.stage === "waiting");
        if (!chunk.length) continue;
        const r = await this.deps.slots(chunk.map((e) => this.slotRequest(e)));
        for (let j = 0; j < chunk.length; j++) {
          const e = chunk[j], run = runs.get(e) as number;
          if (!this.live(e, run)) continue;
          if (!r.ok) { this.fail(e, run, r.failure, "slot"); continue; }
          const a = r.answers[j];
          if (a?.status === "later") { later.push(e); continue; }
          this.apply(e, run, a);
        }
      }
      if (later.length === todo.length) await this.deps.sleep(500);   // nothing moved: do not hammer the server
      todo = later;
    }
    for (const e of todo) { const run = runs.get(e) as number; if (this.live(e, run) && e.item.stage === "waiting") this.fail(e, run, rawFail("error"), "slot"); }
  }
  private hash(e: Entry): Promise<void> {
    const run = e.run;
    const p = this.hashChain.then(async () => {
      if (!this.live(e, run)) return;
      try { e.sha = e.file.size <= HASH_MAX_BYTES ? await this.deps.sha256(e.file) : this.deps.fingerprint ? await this.deps.fingerprint(e.file) : null; } catch { e.sha = null; }
      e.hashed = true;
    });
    this.hashChain = p.catch(() => undefined);
    return p;
  }
  private slotRequest(e: Entry): SlotRequest { return { size_bytes: e.file.size, content_type: e.ct ?? "video/mp4", ...(e.sha ? { sha256: e.sha } : {}), ...(this.opts.transient ? { transient: true as const } : {}) }; }

  /** What the server said about one file's slot. */
  private apply(e: Entry, run: number, a: SlotAnswer | undefined): void {
    if (!a) return this.fail(e, run, rawFail("error"), "slot");
    if (a.status === "error") return this.fail(e, run, a.failure, "slot");
    if (a.status === "later") return this.fail(e, run, rawFail("error"), "slot");   // only begin() asks again; a single refresh never gets this answer (a lone item always fits)
    if (a.status === "duplicate") { e.dup = true; this.markReady(e, a.item); return; }
    if (a.status === "processing") { e.id = a.id; e.item.stage = "processing"; e.item.pct = 100; this.emit(); this.ensurePolling(); return; }
    if (a.status === "failed") { e.id = a.id; e.resume = "complete"; void this.finish(e, run); return; }
    e.id = a.id; e.slot = a; e.slotAt = this.deps.now();
    for (const p of a.done) e.parts.set(p.n, p.etag);
    e.resume = "upload";
    void this.drive(e, run);
  }

  // ------------------------------------------------------------ step 2: upload (at most UPLOADS_AT_ONCE at a time; the rest say "waiting")
  private acquire(signal: AbortSignal): Promise<boolean> {
    return new Promise((resolve) => {
      if (this.used < UPLOADS_AT_ONCE) { this.used++; resolve(true); return; }
      const w = () => resolve(true);
      this.waiters.push(w);
      signal.addEventListener("abort", () => { const i = this.waiters.indexOf(w); if (i >= 0) { this.waiters.splice(i, 1); resolve(false); } }, { once: true });
    });
  }
  private release(): void { const w = this.waiters.shift(); if (w) w(); else this.used--; }

  private async drive(e: Entry, run: number): Promise<void> {
    let held = false;
    try {
      e.item.stage = "waiting"; e.item.pct = 0; e.item.failure = undefined; this.emit();
      if (!(await this.acquire(e.ctl.signal))) return;
      held = true;
      if (!this.live(e, run)) return;
      if (this.stale(e) && !(await this.refresh(e, run))) return;
      e.item.stage = "uploading"; this.emit();
      const up = await this.upload(e, run);
      if (!this.live(e, run)) return;
      if (!up.ok) { if (up.moved) return; return this.fail(e, run, up.failure, "upload"); }
      this.release(); held = false;
      e.resume = "complete";
      await this.finish(e, run);
    } catch {
      this.fail(e, run, rawFail("upload"), "upload");
    } finally { if (held) this.release(); }
  }

  private stale(e: Entry): boolean {
    const ttl = (e.slot?.expiresIn ?? DEFAULT_LINK_SECONDS) * 1000 * 0.7;
    return !e.slot || this.deps.now() - e.slotAt > ttl;
  }
  /** Fresh links for the same file. With a server id the server renews the SAME slot (`links`: same id, same space, `parts_done` back, no hash): the upload carries on from the next missing part.
   *  Without one (an older server, or the slot is gone: 404) a new slot is asked for with the same fingerprint, which finds the same file again only when a hash was sent. Returns false when the file went another way. */
  private async refresh(e: Entry, run: number): Promise<boolean> {
    if (e.id && e.slot && this.deps.links) {
      let r: LinksResult;
      try { r = await this.deps.links(e.id); } catch { r = { kind: "error", failure: rawFail("upload") }; }
      if (!this.live(e, run)) return false;
      if (r.kind === "upload") {
        e.slot = r.answer; e.slotAt = this.deps.now();
        for (const p of r.answer.done) e.parts.set(p.n, p.etag);
        return true;
      }
      if (r.kind === "processing") { this.apply(e, run, { status: "processing", id: e.id }); return false; }
      if (r.kind === "failed") { this.apply(e, run, { status: "failed", id: e.id }); return false; }
      if (r.kind === "ready") { this.markReady(e, r.item); return false; }
      if (r.kind === "rejected") { this.fail(e, run, r.failure, "slot"); return false; }
      if (r.kind === "error") { this.fail(e, run, r.failure, "upload"); return false; }
      e.id = undefined; e.slot = undefined; e.parts.clear();   // 404: the server no longer holds this slot; fall back to a new one
    }
    const r = await this.deps.slots([this.slotRequest(e)]);
    if (!this.live(e, run)) return false;
    if (!r.ok) { this.fail(e, run, r.failure, "upload"); return false; }
    const a = r.answers[0];
    if (!a || a.status === "later") { this.fail(e, run, rawFail("error"), "upload"); return false; }
    if (a.status === "upload") {
      if (e.id && a.id !== e.id) e.parts.clear();   // another slot (a file without a fingerprint): nothing of the old one counts
      e.id = a.id; e.slot = a; e.slotAt = this.deps.now();
      for (const p of a.done) e.parts.set(p.n, p.etag);
      return true;
    }
    this.apply(e, run, a);
    return false;
  }

  private async upload(e: Entry, run: number): Promise<{ ok: true } | { ok: false; failure: RawFailure; moved?: true }> {
    const slot = e.slot as Extract<SlotAnswer, { status: "upload" }>, file = e.file;
    if (slot.plan.type === "post") {
      const t0 = this.deps.now();
      const r = await this.deps.post({ url: slot.plan.url, fields: slot.plan.fields }, file, (pct) => { if (this.live(e, run)) { e.item.pct = Math.max(e.item.pct, Math.min(99, Math.round(pct))); this.emit(); } }, e.ctl.signal);
      if (r.ok && file.size >= SPEED_MIN_BYTES) this.deps.onSpeed?.(file.size, this.deps.now() - t0);
      return r.ok ? { ok: true } : { ok: false, failure: rawFail("upload") };
    }
    const { partSize, parts } = slot.plan;   // the slot's own part size (32 MiB, or 64 MiB for a file over 2 GiB): offsets are never a constant
    const span = (n: number): [number, number] => [(n - 1) * partSize, Math.min(file.size, n * partSize)];
    const sumDone = () => { let d = 0; for (const n of e.parts.keys()) { const [a, b] = span(n); d += Math.max(0, b - a); } return d; };
    const moved = (): { ok: false; failure: RawFailure; moved: true } => ({ ok: false, failure: rawFail("upload"), moved: true });   // refresh() already put the file where it went (failed, processing, ready): do not overwrite that
    const linkOf = (n: number) => (e.slot && e.slot.plan.type === "multipart" ? e.slot.plan.parts.find((x) => x.n === n) : undefined);
    let doneBytes = sumDone();
    let refreshes = 0;
    const numbers = parts.map((p) => p.n);   // the same for any slot of this file (same size, same part size)
    for (let n: number | undefined = numbers.find((x) => !e.parts.has(x)); n !== undefined; n = numbers.find((x) => !e.parts.has(x))) {   // always the next MISSING part: a renewal that restored (or, after a 404, cleared) parts changes what is next
      if (this.deps.now() - e.slotAt > LINK_FRESH_MS) {   // old links: renewed before the part starts, so a long upload never has to fail on one first; not counted in MAX_REFRESHES
        if (!(await this.refresh(e, run))) return moved();
        doneBytes = sumDone();
        if (e.parts.has(n) || numbers.find((x) => !e.parts.has(x)) !== n) continue;
      }
      const [a, b] = span(n);
      let ok = false;
      for (let attempt = 0; attempt < PART_TRIES && !ok; attempt++) {
        if (!this.live(e, run)) return { ok: false, failure: rawFail("upload") };
        if (attempt > 0) await this.deps.sleep(800 * attempt);
        const link = linkOf(n);
        if (!link) return { ok: false, failure: rawFail("upload") };
        const base = doneBytes, t0 = this.deps.now();
        const r = await this.deps.putPart(link.url, file.slice(a, b), (loaded) => { if (this.live(e, run)) { e.item.pct = Math.max(e.item.pct, Math.min(99, Math.round(((base + loaded) / file.size) * 100))); this.emit(); } }, e.ctl.signal);
        if (!this.live(e, run)) return { ok: false, failure: rawFail("upload") };
        if (r.ok) {
          e.parts.set(n, r.etag); doneBytes += b - a; ok = true;
          e.item.pct = Math.max(e.item.pct, Math.min(99, Math.round((doneBytes / file.size) * 100))); this.emit();   // a part that arrived always moves the number, also where the browser reports no progress while it sends
          if (b - a >= SPEED_MIN_BYTES) this.deps.onSpeed?.(b - a, this.deps.now() - t0);
          break;
        }
        if (r.code === "aborted") return { ok: false, failure: rawFail("upload") };
        if (r.expired && refreshes < MAX_REFRESHES) {   // the link ran out anyway (a long queue): fresh links, up to MAX_REFRESHES times, then carry on from the same part
          refreshes++;
          if (!(await this.refresh(e, run))) return moved();
          attempt = -1; doneBytes = sumDone();
          if (numbers.find((x) => !e.parts.has(x)) !== n) { ok = true; break; }   // it had arrived after all, or the slot was replaced and an earlier part is missing again: the outer loop picks the next missing part
        }
      }
      if (!ok) return { ok: false, failure: rawFail("upload") };
    }
    return { ok: true };
  }

  // ------------------------------------------------------------ step 3: the file is there, start the work
  private async finish(e: Entry, run: number): Promise<void> {
    if (!this.live(e, run) || !e.id) return;
    e.item.stage = "processing"; e.item.pct = 100; e.item.failure = undefined; this.emit();
    const parts = e.slot?.plan.type === "multipart" ? [...e.parts].map(([n, etag]) => ({ n, etag })).sort((a, b) => a.n - b.n) : undefined;
    let r: CompleteResult;
    try { r = await this.deps.complete(e.id, parts); } catch { r = { ok: false, failure: rawFail("upload") }; }
    if (!this.live(e, run)) return;
    if (!r.ok) {
      if (r.reupload) { e.parts.clear(); e.slotAt = 0; this.fail(e, run, r.failure, "upload"); } else this.fail(e, run, r.failure, "complete");
      return;
    }
    if (r.status === "ready") { this.markReady(e, r.item); return; }
    this.ensurePolling();
  }

  // ------------------------------------------------------------ step 4: one poll for everyone
  private ensurePolling(): void {
    if (this.polling || this.disposed) return;
    this.polling = true;
    void this.pollLoop();
  }
  private waiting(): Entry[] { return this.entries.filter((e) => !e.settled && e.item.stage === "processing" && e.id); }
  private async pollLoop(): Promise<void> {
    try {
      for (;;) {
        if (this.disposed || !this.waiting().length) break;
        await this.deps.sleep(POLL_MS);
        if (this.disposed) break;
        const list = this.waiting();
        for (let i = 0; i < list.length; i += SLOTS_PER_CALL) {
          const chunk = list.slice(i, i + SLOTS_PER_CALL);
          const runs = chunk.map((e) => e.run);
          let got: PollEntry[] | null = null;
          try { got = await this.deps.poll(chunk.map((e) => e.id as string)); } catch { got = null; }
          if (!got) continue;   // a dropped poll is simply asked again
          const by = new Map(got.map((g) => [g.id, g] as const));
          chunk.forEach((e, k) => { const g = by.get(e.id as string); if (g && this.live(e, runs[k]) && e.item.stage === "processing") this.status(e, runs[k], g); });
        }
      }
    } finally {
      this.polling = false;
      if (!this.disposed && this.waiting().length) this.ensurePolling();
    }
  }
  private status(e: Entry, run: number, g: PollEntry): void {
    if (g.status === "ready" || g.status === "duplicate") { if (g.status === "duplicate") e.dup = true; this.markReady(e, g.item); return; }
    if (g.status === "failed") return this.fail(e, run, g.failure ?? rawFail("processing"), "complete");
    if (g.status === "rejected") return this.fail(e, run, g.failure ?? rawFail("rejected"), "slot");
    if (g.status === "not_found") return this.fail(e, run, rawFail("error"), "slot");
    // "uploading" for a file whose parts are all in: the server has not seen the end yet; the next round asks again
  }

  // ------------------------------------------------------------ ready: the page reloads the list ONCE for the group, then the tiles go
  private markReady(e: Entry, item: Photo | null): void {
    e.photo = item;
    e.item.stage = "saving"; e.item.pct = 100; e.item.failure = undefined;
    if (e.dup) { this.settle([e]); return; }   // already in My media, so already in the grid: nothing to reload
    this.readyBatch.push(e);
    this.emit();
    if (this.flushing) return;
    this.flushing = true;
    void this.deps.sleep(FLUSH_MS).then(() => this.flush());
  }
  private async flush(): Promise<void> {
    const batch = this.readyBatch; this.readyBatch = []; this.flushing = false;
    if (!batch.length) return;
    try { await this.deps.onReady(batch.map((e) => e.photo).filter((p): p is Photo => !!p)); } catch { /* the list reloads on the next visit */ }
    this.settle(batch);
    if (this.readyBatch.length && !this.flushing) { this.flushing = true; void this.deps.sleep(FLUSH_MS).then(() => this.flush()); }
  }
  private settle(list: Entry[]): void {
    for (const e of list) {
      if (e.settled || !this.entries.includes(e)) continue;
      e.settled = true;
      if (e.dup) this.alreadyN++;
      this.addedN++;
      if (e.item.poster && !this.opts.keep) this.deps.revoke?.(e.item.poster);   // a kept video still shows its picture in the strip
    }
    this.emit();
  }

  // ------------------------------------------------------------ the person's choices
  /** Try again: only the step that failed is done again (a slot, the rest of the upload, or the completion), never the whole file when part of it arrived. */
  retry(key: string): void {
    const e = this.entries.find((x) => x.item.key === key);
    if (!e || e.item.stage !== "failed" || !e.item.failure?.retry) return;
    e.ctl = new AbortController(); const run = ++e.run;
    e.item.failure = undefined; e.item.stage = "waiting"; e.item.pct = 0;
    this.emit();
    if (e.resume === "complete" && e.id) { void this.finish(e, run); return; }
    if (e.resume === "upload" && e.slot) { void this.drive(e, run); return; }
    e.slot = undefined; e.id = undefined; e.parts.clear();   // a fresh slot (the same fingerprint finds the same file again)
    void this.begin([e]);
  }
  /** Try again for every file that can be tried again, as one action. */
  retryAll(): void { for (const e of this.entries) if (e.item.stage === "failed" && e.item.failure?.retry) this.retry(e.item.key); }
  /** Takes the tile away; what is in flight stops. (The server's unfinished slot is cleaned by its own sweeper.) Returns the library id of a ready video this queue owns (a `keep` queue: the caller
   *  deletes that transient copy), else null. */
  remove(key: string): { libraryId: string } | null {
    const e = this.entries.find((x) => x.item.key === key);
    if (!e) return null;
    const mine = this.owned(e) ? e.photo?.id ?? e.id : undefined;
    e.ctl.abort(); e.run++;
    this.entries = this.entries.filter((x) => x !== e);
    this.readyBatch = this.readyBatch.filter((x) => x !== e);
    if (e.item.poster) this.deps.revoke?.(e.item.poster);
    this.emit();
    return mine ? { libraryId: mine } : null;
  }
}
