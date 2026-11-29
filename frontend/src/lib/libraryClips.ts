// A video from My media used in Create (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6 and 11). The library holds the whole file; a video uses only 5 seconds of it, so the two questions are asked
// HERE, once per attached video: which 5 seconds (default: from the start) and whether to use its sound (default: no). Then the server PREPARES the cut
// (POST .../video-uploads/from-library {library_id, start, sound}): 200 with the clip when it was made before (cached by video + start + sound), 202 while it is being made (poll the same
// GET video-uploads/{clip_id} as for a phone-picked clip). Create sends `library_media` with {id, start, sound} for the video and the plain id for a photo.
// The network, clock and sleeping are INJECTED (LibraryClipDeps): the whole flow is tested without a browser (libraryClips.test.ts). Wording: never check, scan, verify, safe or review.
import { failureKey, parseClip, parseRefusal, POLL_GIVE_UP_MS, POLL_NOTICE_MS, pollDelay } from "./videoClips";
import type { Clip, FailKind, Failure, GetResult } from "./videoClips";

export interface LibChoice { start: number; sound: boolean }
export const DEFAULT_CHOICE: LibChoice = { start: 0, sound: false };
export const START_STEP = 0.1;

/** The latest start that still leaves at least 1 second of the video (the server's rule); 0 when the video is about that short. One decimal. */
export function maxStart(duration: number | undefined): number {
  if (duration == null || !Number.isFinite(duration) || duration <= 1) return 0;
  return Math.max(0, Math.floor((duration - 1) * 10) / 10);
}
/** A start the server accepts: 0 up to maxStart, one decimal, never NaN. */
export function clampStart(start: number, duration: number | undefined): number {
  const v = Number.isFinite(start) ? start : 0;
  return Math.min(maxStart(duration), Math.max(0, Math.round(v * 10) / 10));
}
/** "0:07", "1:05.5": a moment in the video. */
export function clockWords(sec: number): string {
  const v = Math.max(0, Math.round(sec * 10) / 10);
  const m = Math.floor(v / 60), s = v - m * 60;
  const whole = Math.floor(s), frac = Math.round((s - whole) * 10);
  return `${m}:${String(whole).padStart(2, "0")}${frac ? `.${frac}` : ""}`;
}
/** The moments a choice uses: "0:07 to 0:12" (the end never passes the end of the video). */
export function spanWords(c: LibChoice, used: number, duration?: number): { from: string; to: string } {
  const end = c.start + used;
  return { from: clockWords(c.start), to: clockWords(duration && duration > 0 ? Math.min(end, duration) : end) };
}

// ---------------------------------------------------------------- the entry of `library_media`
export type LibraryMediaEntry = string | { id: string; start: number; sound: boolean };
export const libraryEntry = (id: string, c: LibChoice, duration?: number): LibraryMediaEntry => ({ id, start: clampStart(c.start, duration), sound: c.sound === true });
export const libraryEntryId = (e: LibraryMediaEntry): string => (typeof e === "string" ? e : e.id);

// ---------------------------------------------------------------- failures
export type LibFailKind = FailKind | "gone";
export interface LibFailure { kind: LibFailKind; message?: string; retry: boolean; plan?: string | null; canUpgrade?: boolean }
const str = (v: unknown, max = 300) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : undefined);
/** What the prepare call answered when it said no. A video that is no longer in My media is its own case (it cannot be tried again). */
export function parsePrepareRefusal(status: number, body: any): LibFailure {
  body = body && typeof body === "object" ? body : {};
  const code = typeof body.code === "string" ? body.code : typeof body.error === "string" ? body.error : "";
  if (status === 404 || code === "not_found") return { kind: "gone", message: str(body.message), retry: false };
  const f: Failure = parseRefusal(status, body);
  return { kind: f.kind, message: f.message, retry: f.retry, plan: f.plan, canUpgrade: f.canUpgrade };
}
/** The catalogue key of the sentence for a failure (the server's own `message` is shown instead when it sent one for a limit). */
export function libFailureKey(f: Pick<LibFailure, "kind" | "canUpgrade">): string {
  return f.kind === "gone" ? "create.lib_err_gone" : failureKey({ kind: f.kind, canUpgrade: f.canUpgrade });
}
const SERVER_WORDS: LibFailKind[] = ["quota", "plan", "paused", "safety"];
export function libFailureWords(f: LibFailure, t: (k: string, v?: Record<string, string | number>) => string): string {
  return f.message && SERVER_WORDS.includes(f.kind) ? f.message : t(libFailureKey(f));
}

// ---------------------------------------------------------------- the preparer
export type LibStatus = "preparing" | "ready" | "failed";
export interface LibClip { status: LibStatus; choice: LibChoice; clipId?: string; failure?: LibFailure; /** taking longer than usual */ slow?: boolean }
export type PrepareResult = { ok: true; clip: Clip } | { ok: false; failure: LibFailure };
export interface LibraryClipDeps {
  prepare(req: { library_id: string; start: number; sound: boolean }): Promise<PrepareResult>;
  getClip(id: string): Promise<GetResult>;
  sleep(ms: number): Promise<void>;
  now(): number;
}
interface Slot { clip: LibClip; ctl: AbortController; run: number; duration?: number }

export class LibraryClips {
  private slots = new Map<string, Slot>();
  private listeners = new Set<() => void>();
  private cached: Record<string, LibClip> | null = null;
  constructor(private deps: LibraryClipDeps) {}

  subscribe(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  private emit() { this.cached = null; for (const l of this.listeners) l(); }
  snapshot(): Record<string, LibClip> {
    if (this.cached) return this.cached;
    const out: Record<string, LibClip> = {};
    for (const [id, s] of this.slots) out[id] = { ...s.clip };
    return (this.cached = out);
  }
  get(id: string): LibClip | undefined { return this.slots.get(id)?.clip; }
  /** Something is still being prepared (Create waits for it, as for a clip that is uploading). */
  busy(): boolean { for (const s of this.slots.values()) if (s.clip.status === "preparing") return true; return false; }

  /** Asks the server to prepare these 5 seconds of the video (again when the choice changed). The same choice for a video already ready or being prepared does nothing. */
  prepare(id: string, choice: LibChoice, duration?: number): void {
    const c: LibChoice = { start: clampStart(choice.start, duration), sound: choice.sound === true };
    const cur = this.slots.get(id);
    if (cur && cur.clip.status !== "failed" && cur.clip.choice.start === c.start && cur.clip.choice.sound === c.sound) return;
    cur?.ctl.abort();
    const slot: Slot = { clip: { status: "preparing", choice: c }, ctl: new AbortController(), run: (cur?.run ?? 0) + 1, duration };
    this.slots.set(id, slot);
    this.emit();
    void this.run(id, slot);
  }
  /** Try again with the same choice (a failure that can be tried again). */
  retry(id: string): void {
    const s = this.slots.get(id);
    if (!s || s.clip.status !== "failed" || !s.clip.failure?.retry) return;
    this.prepare(id, s.clip.choice, s.duration);
  }
  /** After a 409 from Create ("the cut is not ready"): ask again for every video (cached ones answer at once) and wait until each is ready or failed. Resolves true when all are ready. */
  async reprepare(ids: string[]): Promise<boolean> {
    for (const id of ids) {
      const s = this.slots.get(id);
      if (!s) continue;
      const c = s.clip.choice, d = s.duration;
      s.ctl.abort();
      this.slots.delete(id);
      this.prepare(id, c, d);
    }
    return this.settled(ids);
  }
  /** Resolves when none of these is still preparing; true when every one is ready. */
  settled(ids: string[]): Promise<boolean> {
    const done = () => ids.every((id) => this.slots.get(id)?.clip.status !== "preparing");
    const ok = () => ids.every((id) => this.slots.get(id)?.clip.status === "ready");
    if (done()) return Promise.resolve(ok());
    return new Promise((resolve) => { const off = this.subscribe(() => { if (done()) { off(); resolve(ok()); } }); });
  }
  /** The video left the draft: whatever is in flight stops (the prepared cut keeps for its 14 days). */
  forget(id: string): void { const s = this.slots.get(id); if (!s) return; s.ctl.abort(); this.slots.delete(id); this.emit(); }

  private live(id: string, s: Slot): boolean { return this.slots.get(id) === s && !s.ctl.signal.aborted; }
  private set(id: string, s: Slot, patch: Partial<LibClip>): void { if (!this.live(id, s)) return; Object.assign(s.clip, patch); this.emit(); }

  private async run(id: string, s: Slot): Promise<void> {
    const d = this.deps;
    let r: PrepareResult;
    try { r = await d.prepare({ library_id: id, start: s.clip.choice.start, sound: s.clip.choice.sound }); } catch { r = { ok: false, failure: { kind: "network", retry: true } }; }
    if (!this.live(id, s)) return;
    if (!r.ok) return this.set(id, s, { status: "failed", failure: r.failure });
    if (this.settle(id, s, r.clip)) return;
    const t0 = d.now();
    for (;;) {
      const elapsed = d.now() - t0;
      if (elapsed >= POLL_GIVE_UP_MS) return this.set(id, s, { status: "failed", failure: { kind: "check_failed", retry: true } });
      await d.sleep(pollDelay(elapsed));
      if (!this.live(id, s)) return;
      if (d.now() - t0 >= POLL_NOTICE_MS && !s.clip.slow) this.set(id, s, { slow: true });
      const g = await d.getClip(s.clip.clipId ?? "");
      if (!this.live(id, s)) return;
      if (!g.ok) { if (g.notFound) return this.set(id, s, { status: "failed", failure: { kind: "check_failed", retry: true } }); continue; }   // a dropped poll is asked again
      if (this.settle(id, s, g.clip)) return;
    }
  }
  /** True when the clip is final (ready or failed); false when it is still being made (its id is kept for the poll). */
  private settle(id: string, s: Slot, clip: Clip): boolean {
    if (clip.ready || clip.status === "ready") { this.set(id, s, { status: "ready", clipId: clip.id, slow: false, failure: undefined }); return true; }
    if (clip.status === "rejected" || clip.code === "rejected") { this.set(id, s, { status: "failed", clipId: clip.id, failure: { kind: "rejected", message: clip.message, retry: false } }); return true; }
    if (clip.status === "failed" || clip.code === "check_failed") { this.set(id, s, { status: "failed", clipId: clip.id, failure: { kind: "check_failed", message: clip.message, retry: true } }); return true; }
    this.set(id, s, { clipId: clip.id });
    return false;
  }
}

/** The `prepare` answer as a result (pure: tested). 200 and 202 carry `{clip}`; the rest is a refusal. */
export function prepareOutcome(status: number, body: any): PrepareResult {
  if (status === 200 || status === 202) {
    const clip = parseClip(body);
    return clip ? { ok: true, clip } : { ok: false, failure: { kind: "error", retry: true } };
  }
  return { ok: false, failure: parsePrepareRefusal(status, body) };
}
