// AI data consent on the web (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md). The same rules as Android (`AiConsent.kt`) and iPhone: before anything of the person's goes to an outside AI
// provider the page says what is sent, to whom and why, and asks once. Contract (all under /users/{userId}, same token and headers as every call):
//   GET    ai-consent                  -> 200 {required, version, consented, consent: {version, at, platform, app_version} | null, providers: [{id, name, what}], privacy_url}
//   PUT    ai-consent {version, platform: "web"} -> 200 the same status | 409 {code: "ai_consent_version", version}
//   DELETE ai-consent                  -> 200 the same status (withdrawn)
// The same block comes in `capabilities.ai_consent`. With `required` on, generate / retry / resume, Better dictation and the video analysis answer 403 {code: "ai_consent_required"}
// until the account agreed to the current `version`; the page never treats that as a sign-out: the next action shows the sheet.
// Pure and injectable (no fetch, no storage, no DOM): tested in aiConsent.test.ts. The real calls and the page-wide instance are in aiConsentApi.ts.

export interface AiProvider { id: string; name: string; what: string }

export interface AiConsentStatus {
  required: boolean;
  version: number;
  consented: boolean;
  /** When the person agreed (ISO 8601, from the server). */
  consentedAt: string | null;
  providers: AiProvider[];
  privacyUrl: string | null;
}

/** Lenient, like the apps: anything without a version and a `consented` flag is "not known" (null): the page then asks the server, or uses the bundled copy. */
export function parseConsentStatus(raw: any): AiConsentStatus | null {
  if (!raw || typeof raw !== "object") return null;
  const v = Number(raw.version);
  if (typeof raw.version !== "number" || !Number.isFinite(v) || v < 1 || v >= 100_000) return null;
  if (typeof raw.consented !== "boolean") return null;
  const at = raw.consented && typeof raw.consent?.at === "string" && raw.consent.at ? String(raw.consent.at).slice(0, 40) : null;
  const providers: AiProvider[] = [];
  for (const p of Array.isArray(raw.providers) ? raw.providers.slice(0, 12) : []) {
    if (!p || typeof p.id !== "string" || typeof p.name !== "string" || !p.name || typeof p.what !== "string" || !p.what) continue;
    providers.push({ id: p.id, name: p.name, what: p.what });
  }
  return {
    required: raw.required === true, version: Math.floor(v), consented: raw.consented, consentedAt: at, providers,
    privacyUrl: typeof raw.privacy_url === "string" && raw.privacy_url.startsWith("https://") ? raw.privacy_url : null,
  };
}

/** The bundled copy of the provider list (what the server's list says today): the names, and the catalogue key of each one's line. Used only until the server's own list is known. */
export const FALLBACK_PROVIDERS: { id: string; name: string; key: string }[] = [
  { id: "aws", name: "Amazon Web Services", key: "consent.ai_p_aws" },
  { id: "openai", name: "OpenAI", key: "consent.ai_p_openai" },
  { id: "tavily", name: "Tavily", key: "consent.ai_p_tavily" },
];
type T = (k: string, v?: Record<string, string | number>) => string;
export function fallbackProviders(t: T): AiProvider[] { return FALLBACK_PROVIDERS.map((p) => ({ id: p.id, name: p.name, what: t(p.key) })); }
/** What the sheet lists: the server's providers, or the bundled copy while the server has not said. */
export function shownProviders(status: AiConsentStatus | null, t: T): AiProvider[] { return status && status.providers.length ? status.providers : fallbackProviders(t); }

/** "Amazon Web Services, OpenAI and Tavily" in the page's language. */
export function providerNames(providers: AiProvider[], t: T): string {
  const n = providers.map((p) => p.name);
  return n.length === 0 ? "" : n.length === 1 ? n[0] : t("consent.ai_list_and", { first: n.slice(0, -1).join(", "), last: n[n.length - 1] });
}

/** "30 November 2026" in the page's language, or null when the date is unknown. */
export function agreedDate(iso: string | null | undefined, locale: string): string | null {
  const ms = iso ? Date.parse(iso) : NaN;
  if (!Number.isFinite(ms)) return null;
  try { return new Intl.DateTimeFormat(locale, { dateStyle: "long" }).format(new Date(ms)); } catch { return null; }
}

// ---------------------------------------------------------------- what the server answered

export type ConsentResult =
  | { kind: "ok"; status: AiConsentStatus }
  | { kind: "network" }
  | { kind: "unauthorized" }
  | { kind: "failed" }
  /** 409 `ai_consent_version`: the text agreed to is not the current one; the sheet shows again with the current text. */
  | { kind: "version_changed" }
  /** A server without the route: the page asks anyway and keeps the answer in this browser. */
  | { kind: "unsupported" };

/** What the server answered to GET / PUT / DELETE ai-consent (pure). */
export function consentResult(status: number, body: any): ConsentResult {
  const o = body && typeof body === "object" ? body : null;
  if (status >= 200 && status < 300) { const s = parseConsentStatus(o); return s ? { kind: "ok", status: s } : { kind: "failed" }; }
  if (status === 401) return { kind: "unauthorized" };
  if (status === 409 && o?.code === "ai_consent_version") return { kind: "version_changed" };
  // a bare 403 / 404 / 405 is API Gateway saying the server has no such route ("Missing Authentication Token")
  if (status === 403 && typeof o?.message === "string" && o.message.includes("Missing Authentication Token")) return { kind: "unsupported" };
  if (status === 404 || status === 405) return { kind: "unsupported" };
  if (status === 403) return { kind: "unauthorized" };
  return { kind: "failed" };
}

/** The body of PUT: the version the sheet showed and the platform. */
export function giveBody(version: number): { version: number; platform: "web" } { return { version, platform: "web" }; }

/** True when a refusal of a request is the consent one (403 with this code): never a sign-out, never a plan line. */
export function isConsentRefusal(status: number, body: any): boolean { return status === 403 && !!body && typeof body === "object" && body.code === "ai_consent_required"; }

/** The catalogue key of the sentence for a failed save. */
export function failureKeyFor(r: ConsentResult): string {
  switch (r.kind) {
    case "network": return "consent.ai_err_network";
    case "unauthorized": return "api.session_expired";
    case "version_changed": return "consent.ai_err_changed";
    default: return "consent.ai_err_server";
  }
}

// ---------------------------------------------------------------- the state behind the sheet and the Settings row

export interface ConsentApi {
  status(): Promise<ConsentResult>;
  give(version: number): Promise<ConsentResult>;
  withdraw(): Promise<ConsentResult>;
}
/** The agreement of a person on a server that has no consent route yet: kept in this browser, per account (nothing secret), so the sheet still shows only once. */
export interface ConsentLocal { agreed(user: string | null): boolean; record(user: string | null): void; forget(user: string | null): void }

export type ConsentPhase = { kind: "idle" } | { kind: "working" } | { kind: "failed"; key: string };

export interface ConsentSnapshot {
  status: AiConsentStatus | null;
  phase: ConsentPhase;
  /** True while the first-use sheet should be on screen. */
  asking: boolean;
  /** The server has no consent route (an older one): the answer is kept in this browser. */
  unsupported: boolean;
  granted: boolean;
  /** The server (or its absence) has answered at least once. */
  known: boolean;
  version: number;
}

/**
 * One instance per page. Every entry point that would send the person's content to an AI provider asks `request()` first: it answers true when the person agreed (now or before),
 * false for "Not now" (nothing is sent). One sheet at a time: a second asker waits for the same answer.
 */
export class ConsentController {
  private _status: AiConsentStatus | null = null;
  private _phase: ConsentPhase = { kind: "idle" };
  private _unsupported = false;
  private _asking = false;
  private waiting: { promise: Promise<boolean>; resolve: (v: boolean) => void } | null = null;
  private hosts = 0;
  private listeners = new Set<() => void>();
  private snap: ConsentSnapshot;

  constructor(private api: ConsentApi, private user: () => string | null, private local: ConsentLocal) { this.snap = this.build(); }

  // ---- reading
  get status(): AiConsentStatus | null { return this._status; }
  get version(): number { return this._status?.version ?? 1; }
  get unsupported(): boolean { return this._unsupported; }
  /** Agreed to the current text. Unknown is NOT agreed: `request()` asks the server first. (With the server switch off the apps ask all the same: the first-use sheet.) */
  get isGranted(): boolean { return this._status ? this._status.consented : this._unsupported && this.local.agreed(this.user()); }
  get isKnown(): boolean { return this._status !== null || this._unsupported; }
  private build(): ConsentSnapshot {
    return { status: this._status, phase: this._phase, asking: this._asking, unsupported: this._unsupported, granted: this.isGranted, known: this.isKnown, version: this.version };
  }
  snapshot = (): ConsentSnapshot => this.snap;
  subscribe = (fn: () => void): (() => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; };
  private emit(): void { this.snap = this.build(); for (const l of [...this.listeners]) l(); }

  // ---- what the server said
  /** From `capabilities.ai_consent`. */
  adopt(s: AiConsentStatus | null): void { if (s) { this._status = s; this._unsupported = false; this.emit(); } }
  /** From a fresh capabilities answer: only when nothing is known yet (a later answer may be a minute old; what a call said last is newer). */
  adoptIfUnknown(s: AiConsentStatus | null): void { if (!this.isKnown) this.adopt(s); }

  /** Asks the server when nothing is known yet (a failed capabilities load, an older server). A network failure leaves it unknown: the sheet then asks and says if saving fails. */
  async ensureKnown(): Promise<void> { if (!this.isKnown) await this.refresh(); }

  async refresh(): Promise<void> {
    const r = await this.api.status();
    if (r.kind === "ok") { this._status = r.status; this._unsupported = false; this.emit(); }
    else if (r.kind === "unsupported") { this._unsupported = true; this.emit(); }
  }

  // ---- the sheet
  /** A page that shows the first-use sheet registers itself here; without one nothing could answer, so `request()` answers "not now" at once (nothing is sent). */
  attachHost(): () => void {
    this.hosts++;
    return () => { this.hosts = Math.max(0, this.hosts - 1); if (this.hosts === 0 && this._asking) this.decide(false); };
  }

  async request(): Promise<boolean> {
    await this.ensureKnown();
    if (this.isGranted) return true;
    if (this.hosts === 0) return false;
    if (!this.waiting) {
      let resolve!: (v: boolean) => void;
      const promise = new Promise<boolean>((r) => { resolve = r; });
      this.waiting = { promise, resolve };
      this._asking = true; this.emit();
    }
    return this.waiting.promise;
  }

  /** The sheet's answer: true after "Agree and continue" saved, false for "Not now" (or closing it). Nothing is sent to the server for "Not now". */
  decide(agreed: boolean): void {
    this._asking = false;
    const w = this.waiting; this.waiting = null;
    if (this._phase.kind === "failed") this._phase = { kind: "idle" };
    this.emit();
    w?.resolve(agreed);
  }

  private set(phase: ConsentPhase): void { this._phase = phase; this.emit(); }

  /** "Agree and continue". True when it is saved. The sheet stays open on any failure, with one plain line. */
  async agree(): Promise<boolean> {
    if (this._phase.kind === "working") return false;
    this.set({ kind: "working" });
    const r = await this.api.give(this.version);
    if (r.kind === "ok") { this._status = r.status; this._unsupported = false; this.set({ kind: "idle" }); return true; }
    if (r.kind === "unsupported") { this.local.record(this.user()); this._unsupported = true; this._status = null; this.set({ kind: "idle" }); return true; }
    if (r.kind === "version_changed") { await this.refresh(); this.set({ kind: "failed", key: failureKeyFor(r) }); return false; }
    this.set({ kind: "failed", key: failureKeyFor(r) });
    return false;
  }

  /** "Withdraw permission". True when the server (or this browser) no longer holds the agreement. */
  async withdraw(): Promise<boolean> {
    if (this._phase.kind === "working") return false;
    this.set({ kind: "working" });
    if (this._unsupported) { this.local.forget(this.user()); this.set({ kind: "idle" }); return true; }
    const r = await this.api.withdraw();
    if (r.kind === "ok") { this._status = r.status; this.set({ kind: "idle" }); return true; }
    if (r.kind === "unsupported") { this.local.forget(this.user()); this._unsupported = true; this._status = null; this.set({ kind: "idle" }); return true; }
    this.set({ kind: "failed", key: failureKeyFor(r) });
    return false;
  }

  /** The server refused a request for the consent (403 `ai_consent_required`): what the page believed is wrong (withdrawn elsewhere, a new version); the next action asks again. */
  serverRefused(): void {
    if (this._status) this._status = { ...this._status, consented: false, consentedAt: null };
    this.local.forget(this.user());
    this.emit();
  }

  clearFailure(): void { if (this._phase.kind === "failed") this.set({ kind: "idle" }); }

  /** Sign out or account deletion: nothing about the account stays in memory. */
  reset(): void {
    this._status = null; this._unsupported = false; this._phase = { kind: "idle" };
    const w = this.waiting; this.waiting = null; this._asking = false;
    this.emit();
    w?.resolve(false);
  }
}
