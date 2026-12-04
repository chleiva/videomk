// R351 consents on the web (docs/R351_CODE_NOTES.md): photo time and place (OFF until the person says yes), the Terms/age line at sign-in (proof only) and marketing e-mail (OFF until chosen).
// Same record mechanism as the AI data consent: the server keeps {version, at, platform} per account and kind; the server also DROPS time and place for accounts without the photo consent, so a bug here
// can not leak a location. Contract, on the same resource as the AI consent, told apart by `kind` (under /users/{userId}/ai-consent):
//   GET    ?kind=all                    -> {photo_meta: Block, terms: Block & {min_age, accepted}, marketing: Block, privacy_url}   Block = {version, granted, at, platform, withdrawn_at}
//   PUT    {kind, version, platform: "web", confirmed?}   -> the same | 409 {code: "consent_version", version}
//   DELETE ?kind=photo_meta|marketing    -> the same (withdrawn; the proof of the grant stays on the server)
// Pure and injectable (no fetch, no DOM): tested in consents.test.ts. The real calls and the page-wide instance are in consentsApi.ts.

export type ConsentKind = "photo_meta" | "terms" | "marketing";
export interface Block { version: number; granted: boolean; at: string | null; withdrawnAt: string | null }
export interface ConsentsStatus { photo_meta: Block; terms: Block; marketing: Block; minAge: number }

/** The wording version this build shows. The server refuses (409) another one; raise it together with the server's `consents.WORDING`. */
export const WORDING: Record<ConsentKind, number> = { photo_meta: 2, terms: 1, marketing: 1 };

const block = (b: any, kind: ConsentKind): Block => ({
  version: typeof b?.version === "number" ? b.version : WORDING[kind], granted: b?.granted === true,
  at: b?.granted === true && typeof b?.at === "string" ? b.at.slice(0, 40) : null,
  withdrawnAt: typeof b?.withdrawn_at === "string" ? b.withdrawn_at.slice(0, 40) : null,
});

/** Lenient: anything that is not the block (an older server answers the AI status here) is "not known" (null). */
export function parseConsents(raw: any): ConsentsStatus | null {
  if (!raw || typeof raw !== "object" || typeof raw.photo_meta !== "object" || raw.photo_meta === null) return null;
  return { photo_meta: block(raw.photo_meta, "photo_meta"), terms: block(raw.terms, "terms"), marketing: block(raw.marketing, "marketing"), minAge: Number(raw.terms?.min_age) || 18 };
}

export type Result = { kind: "ok"; status: ConsentsStatus } | { kind: "network" } | { kind: "unauthorized" } | { kind: "failed" } | { kind: "version_changed" } | { kind: "unsupported" };

export function consentsResult(status: number, body: any): Result {
  if (status >= 200 && status < 300) { const s = parseConsents(body); return s ? { kind: "ok", status: s } : { kind: "unsupported" }; }   // 200 without the block: a server that has not shipped R351 yet
  if (status === 401) return { kind: "unauthorized" };
  if (status === 409 && body?.code === "consent_version") return { kind: "version_changed" };
  if (status === 404 || status === 405) return { kind: "unsupported" };
  if (status === 403 && typeof body?.message === "string" && body.message.includes("Missing Authentication Token")) return { kind: "unsupported" };
  if (status === 403) return { kind: "unauthorized" };
  return { kind: "failed" };
}

export const giveBody = (kind: ConsentKind): Record<string, unknown> => ({ kind, version: WORDING[kind], platform: "web", ...(kind === "terms" ? { confirmed: true } : {}) });

export interface ConsentsApi { status(): Promise<Result>; give(kind: ConsentKind): Promise<Result>; withdraw(kind: "photo_meta" | "marketing"): Promise<Result> }
/** What this browser remembers about one account (nothing secret): that the photo question was answered ("Not now" too), and the sign-in line that waits to be recorded. */
export interface ConsentsLocal { asked(user: string | null): boolean; markAsked(user: string | null): void; termsPending(): boolean; setTermsPending(on: boolean): void }

export type Phase = { kind: "idle" } | { kind: "working" } | { kind: "failed"; key: string };
export interface ConsentsSnapshot { status: ConsentsStatus | null; phase: Phase; asking: boolean; photoMeta: boolean; marketing: boolean; known: boolean }

const failKey = (r: Result): string => r.kind === "network" ? "consent.ai_err_network" : r.kind === "unauthorized" ? "api.session_expired" : r.kind === "version_changed" ? "consent.ai_err_changed" : "consent.ai_err_server";

/** Everything is off until the server says it was given: unknown is OFF. */
export class ConsentsController {
  private _status: ConsentsStatus | null = null;
  private _phase: Phase = { kind: "idle" };
  private _asking = false;
  private waiting: { promise: Promise<boolean>; resolve: (v: boolean) => void } | null = null;
  private hosts = 0;
  private listeners = new Set<() => void>();
  private snap: ConsentsSnapshot;

  constructor(private api: ConsentsApi, private user: () => string | null, private local: ConsentsLocal) { this.snap = this.build(); }

  get photoMeta(): boolean { return this._status?.photo_meta.granted === true; }
  get marketing(): boolean { return this._status?.marketing.granted === true; }
  private build(): ConsentsSnapshot { return { status: this._status, phase: this._phase, asking: this._asking, photoMeta: this.photoMeta, marketing: this.marketing, known: this._status !== null }; }
  snapshot = (): ConsentsSnapshot => this.snap;
  subscribe = (fn: () => void): (() => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; };
  private emit(): void { this.snap = this.build(); for (const l of [...this.listeners]) l(); }
  private set(p: Phase): void { this._phase = p; this.emit(); }

  adopt(s: ConsentsStatus | null): void { if (s) { this._status = s; this.emit(); } }
  async refresh(): Promise<void> { const r = await this.api.status(); if (r.kind === "ok") { this._status = r.status; this.emit(); } }
  async ensureKnown(): Promise<void> { if (!this._status) await this.refresh(); }

  /** Photo time and place. True when the server holds the choice. */
  async setPhotoMeta(on: boolean): Promise<boolean> {
    if (this._phase.kind === "working") return false;
    this.set({ kind: "working" });
    const r = on ? await this.api.give("photo_meta") : await this.api.withdraw("photo_meta");
    if (r.kind === "ok") { this._status = r.status; this.local.markAsked(this.user()); this.set({ kind: "idle" }); return true; }
    this.set({ kind: "failed", key: failKey(r) });
    return false;
  }
  async setMarketing(on: boolean): Promise<boolean> {
    if (this._phase.kind === "working") return false;
    this.set({ kind: "working" });
    const r = on ? await this.api.give("marketing") : await this.api.withdraw("marketing");
    if (r.kind === "ok") { this._status = r.status; this.set({ kind: "idle" }); return true; }
    this.set({ kind: "failed", key: failKey(r) });
    return false;
  }
  clearFailure(): void { if (this._phase.kind === "failed") this.set({ kind: "idle" }); }

  // ---- the first-upload question
  attachHost(): () => void { this.hosts++; return () => { this.hosts = Math.max(0, this.hosts - 1); if (this.hosts === 0 && this._asking) void this.answer(false); }; }

  /** Before the first upload that holds a photo or video with time or place data. Resolves to whether time and place may be used now. Asks ONCE: after any answer ("Not now" too) it only
   *  reports the setting; the person changes it in Settings. Nothing is read or sent to anyone to decide. Without a sheet on the page it answers "no" at once (the app works without it). */
  async askFirstTime(): Promise<boolean> {
    await this.ensureKnown();
    if (this.photoMeta) return true;
    if (this.local.asked(this.user()) || this._status?.photo_meta.withdrawnAt || this.hosts === 0) return false;
    if (!this.waiting) {
      let resolve!: (v: boolean) => void;
      const promise = new Promise<boolean>((r) => { resolve = r; });
      this.waiting = { promise, resolve };
      this._asking = true; this.emit();
    }
    return this.waiting.promise;
  }
  /** "Allow" (true: saved first) or "Not now" (false: remembered, nothing stored on the server). */
  async answer(allow: boolean): Promise<void> {
    if (this._phase.kind === "working") return;
    if (allow && !(await this.setPhotoMeta(true))) return;   // the sheet stays open with one plain line
    if (!allow) this.local.markAsked(this.user());
    this._asking = false;
    const w = this.waiting; this.waiting = null;
    this.emit();
    w?.resolve(allow);
  }

  // ---- the sign-in line: continuing IS the acceptance (no gate); recorded once, after sign-in
  /** Called when signed in. Records the Terms/age acceptance only for a person who just passed the sign-in line; an existing session is never interrupted. */
  async flushTerms(): Promise<void> {
    if (!this.local.termsPending()) return;
    const r = await this.api.give("terms");
    if (r.kind === "ok" || r.kind === "version_changed" || r.kind === "unsupported") this.local.setTermsPending(false);   // a failed network try stays pending for the next page
  }

  reset(): void { this._status = null; this._phase = { kind: "idle" }; const w = this.waiting; this.waiting = null; this._asking = false; this.emit(); w?.resolve(false); }
}
