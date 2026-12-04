// The server's quote (R248, docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md): ONE price, the time estimate, what fits the chosen length, the plan's limits, and a signed price token that Create
// sends back. Pure parts (parse, state machine, what the button shows) and a small client with an injected network and clock (debounced, a stale answer is dropped, the last good value stays),
// tested in quote.test.ts. The network call itself is at the bottom.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import type { Capacity } from "./attach";
import { isTemplateError, parseSuggestion, parseTemplateAnswer } from "./templates";
import type { Suggestion, TemplateAnswer } from "./templates";

export interface PricingCaps { model: string; creditScale: number; quoteRequired: boolean }
/** `capabilities.pricing`: absent on an older server (then nothing is required and the local price stands). */
export function parsePricing(raw: any): PricingCaps | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const scale = Number(raw.credit_scale);
  return { model: typeof raw.model === "string" ? raw.model : "v1", creditScale: Number.isFinite(scale) && scale > 0 ? scale : 1, quoteRequired: raw.quote_required === true };
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

export interface QuoteIssue { code: string; message: string; requiresPlan: string | null; canUpgrade: boolean }
/** R283 `auto` of a quote that asked for `target_minutes: "auto"`: the length the server picked and why (docs/AUTO_LENGTH_2026-11-30.md). Absent on a quote for a number of minutes. */
export interface AutoQuote { minutes: number; seconds: number; reason: string; cappedBy: string | null; askedSeconds: number | null }
export function parseAuto(raw: any): AutoQuote | null {
  const m = num(raw?.minutes);
  if (m == null || m <= 0) return null;
  return { minutes: m, seconds: num(raw?.seconds) ?? Math.round(m * 60), reason: typeof raw?.reason === "string" ? raw.reason : "media", cappedBy: typeof raw?.capped_by === "string" && raw.capped_by ? raw.capped_by : null, askedSeconds: num(raw?.asked_seconds) };
}
export interface Quote {
  credits: number; auto: AutoQuote | null; etaHigh: number | null; capacity: Capacity | null; maxTotal: number | null; maxMinutes: number | null; plan: string | null;
  issues: QuoteIssue[]; allowed: boolean; enough: boolean | null; balance: number | null; token: string | null; unlimited: boolean;
  /** R398: what the server expanded for a template request (notes such as `template_hard_kept`), and its quiet suggestion; both only when present */
  template?: TemplateAnswer; templateSuggestion?: Suggestion;
  /** R408: what the server decided for the attached document (role and mode with their source) and what its pages cost: the chip shows the mode and the calculator line the credits */
  documents?: { id: string; role: "deck" | "reference"; mode: "verbatim" | "brief" | null; pages: number; words: number; credits: number }[];
}
function parseDocuments(raw: any): NonNullable<Quote["documents"]> {
  return (Array.isArray(raw) ? raw : []).flatMap((d: any) => (d && typeof d.id === "string" && (d.role === "deck" || d.role === "reference")
    ? [{ id: d.id, role: d.role, mode: d.mode === "verbatim" || d.mode === "brief" ? d.mode : null, pages: Math.max(0, Math.round(num(d.pages) ?? 0)), words: Math.max(0, Math.round(num(d.words) ?? 0)), credits: Math.max(0, Math.round(num(d.credits) ?? 0)) }] : [])).slice(0, 1) as NonNullable<Quote["documents"]>;
}
/** The quote answer, read leniently: anything without a usable `credits` is not a quote (the page then keeps the last good one or the local price). */
export function parseQuote(b: any): Quote | null {
  const credits = num(b?.credits);
  if (credits == null || credits < 0) return null;
  const cap = b?.capacity && typeof b.capacity === "object" ? b.capacity : null;
  const issues: QuoteIssue[] = (Array.isArray(b?.issues) ? b.issues : []).flatMap((i: any): QuoteIssue[] => (i && typeof i.message === "string" && i.message ? [{ code: typeof i.code === "string" ? i.code : "", message: i.message, requiresPlan: typeof i.requires_plan === "string" && i.requires_plan ? i.requires_plan : null, canUpgrade: i.can_upgrade === true }] : []));
  return {
    credits: Math.ceil(credits), auto: parseAuto(b?.auto), etaHigh: num(b?.eta_seconds?.high),
    capacity: cap ? { fits_all: cap.fits_all === false ? false : cap.fits_all === true ? true : undefined, suggested_minutes: num(cap.suggested_minutes), would_leave_out: num(cap.would_leave_out) ?? undefined } : null,
    maxTotal: num(b?.limits?.max_total), maxMinutes: num(b?.limits?.max_minutes), plan: typeof b?.limits?.plan === "string" ? b.limits.plan : null,
    issues, allowed: b?.allowed !== false && issues.length === 0, enough: typeof b?.enough === "boolean" ? b.enough : null, balance: num(b?.balance),
    token: typeof b?.price_token === "string" && b.price_token ? b.price_token : null, unlimited: b?.unlimited === true,
    ...(parseDocuments(b?.documents).length ? { documents: parseDocuments(b?.documents) } : {}),
    ...(parseTemplateAnswer(b?.template) ? { template: parseTemplateAnswer(b?.template)! } : {}), ...(parseSuggestion(b?.template_suggestion) ? { templateSuggestion: parseSuggestion(b?.template_suggestion)! } : {}),
  };
}

// ---------------------------------------------------------------- the request
export interface QuoteInput {
  minutes: number; resolution: string;
  /** R283: ask for the Auto length (`target_minutes: "auto"`); `prompt` is the request text, which can name a length ("a 2 minute video"). `minutes` is then only the fallback shown while the answer is on its way. */
  auto?: boolean; prompt?: string;
  /** R408: the attached document as the typed `documents` field (the server resolves its role and mode and prices its pages; the words steer the mode, so the prompt is sent with it). */
  documents?: { id: string; role: "reference"; mode: string }[];
  /** R475: the address of the page the attached text was read from (the same field Create takes). */
  web_address?: string;
  /** Ready photo ids (direct uploads), the My media entries, the ready clip ids. */
  media: string[]; library: unknown[]; clips: string[];
  /** Attachments the server cannot read yet (still uploading): their count and the seconds of each video. */
  declaredPhotos: number; declaredVideos: number[];
  /** R364: the person's cut-out (key | person) and split layout (only when chosen): the same top-level fields Create takes, so the price shows them and the token binds them. */
  cutout?: "key" | "person"; layout?: "split";
  /** R378: "Polish my voice" (only when chosen): free, but the price token binds to the choice, so the quote and Create must carry the same field. */
  voice_polish?: "on";
  /** R388: "Trim pauses and fillers" (only with voice_polish on): free, price token bound too. */
  voice_polish_tighten?: "on";
  /** R392: "Soften skin" (only when chosen, Experimental): free, but the price token binds to the choice, so the quote and Create must carry the same field. */
  soften?: "on";
  /** R426: a named visual style (editorial | documentary | social; never "auto"): free, but the price token binds to the choice, so the quote and Create must carry the same field. */
  visual_style?: string;
}
/** The body of POST .../videos/quote. Same fields Create takes; `declared` only when something is still on its way. */
export function quoteBody(i: QuoteInput): Record<string, unknown> {
  return {
    target_minutes: i.auto ? "auto" : i.minutes, resolution: i.resolution, ...((i.auto || i.documents?.length) && i.prompt?.trim() ? { prompt: i.prompt.trim().slice(0, 10000) } : {}), ...(i.documents?.length ? { documents: i.documents } : {}), ...(i.documents?.length && i.web_address ? { web_address: i.web_address } : {}),
    ...(i.media.length ? { media: i.media } : {}), ...(i.library.length ? { library_media: i.library } : {}), ...(i.clips.length ? { video_assets: i.clips } : {}),
    ...(i.cutout ? { cutout: i.cutout } : {}), ...(i.layout ? { layout: i.layout } : {}), ...(i.voice_polish ? { voice_polish: i.voice_polish } : {}), ...(i.voice_polish_tighten ? { voice_polish_tighten: i.voice_polish_tighten } : {}), ...(i.soften ? { soften: i.soften } : {}), ...(i.visual_style ? { visual_style: i.visual_style } : {}),
    ...(i.declaredPhotos > 0 || i.declaredVideos.length ? { declared: { photos: i.declaredPhotos, videos: i.declaredVideos.map((s) => Math.max(0, Math.round(s))) } } : {}),
  };
}
export const quoteKey = (body: Record<string, unknown>): string => JSON.stringify(body);

// ---------------------------------------------------------------- the state machine
/** `quote` is the last GOOD answer and stays while a newer one is asked for; `key` is the request the screen is on now; `stale`: the quote is for an older request. */
export interface QuoteState { phase: "idle" | "loading" | "ready" | "error"; quote: Quote | null; quoteKey: string | null; key: string | null; stale: boolean; /** R398: a 400 template_* answer for the request on screen (the page says it inline) */ templateError?: { code: string; message?: string } }
export const quoteStart: QuoteState = { phase: "idle", quote: null, quoteKey: null, key: null, stale: false };
export type QuoteEvent =
  | { type: "ask"; key: string } | { type: "ok"; key: string; quote: Quote } | { type: "fail"; key: string; templateError?: { code: string; message?: string } }
  /** A 409 price_changed told us the number now: it replaces the shown price until the next quote arrives. */
  | { type: "changed"; credits: number };

const withoutError = (s: QuoteState): QuoteState => { if (!s.templateError) return s; const { templateError: _x, ...rest } = s; return rest; };
export function quoteReduce(s: QuoteState, e: QuoteEvent): QuoteState {
  switch (e.type) {
    case "ask": return { ...withoutError(s), key: e.key, phase: s.quoteKey === e.key && s.quote ? "ready" : "loading", stale: !!s.quote && s.quoteKey !== e.key };
    case "ok": return e.key !== s.key ? s : { phase: "ready", quote: e.quote, quoteKey: e.key, key: s.key, stale: false };   // an answer for an older request is dropped
    case "fail": return e.key !== s.key ? s : { ...withoutError(s), phase: "error", stale: !!s.quote && s.quoteKey !== e.key, ...(e.templateError ? { templateError: e.templateError } : {}) };
    case "changed": return { ...s, quote: s.quote ? { ...s.quote, credits: e.credits, token: null } : null };
  }
}

/** The number on the Create button: the quote's (the last good one while a new one is on its way), else the local price, else nothing ("…" while loading, no number when the quote is required and failed). */
export function priceShown(s: QuoteState, local: number, o: { quoteOn: boolean; required: boolean }): { credits: number | null; loading: boolean } {
  if (!o.quoteOn) return { credits: local, loading: false };
  if (s.quote) return { credits: s.quote.credits, loading: false };
  if (o.required) return { credits: null, loading: s.phase !== "error" };
  return { credits: local, loading: false };
}
/** The token for Create: only the quote of the request on screen now, never a stale one. */
export const tokenFor = (s: QuoteState): string | null => (s.quote && !s.stale && s.quoteKey === s.key && s.phase === "ready" ? s.quote.token : null);

// ---------------------------------------------------------------- the client
export interface QuoteDeps {
  post(body: Record<string, unknown>, signal: AbortSignal): Promise<{ ok: true; body: any } | { ok: false; status: number; body?: any }>;
  setTimer(fn: () => void, ms: number): unknown; clearTimer(id: unknown): void;
}
export const QUOTE_DEBOUNCE_MS = 400;

export class QuoteClient {
  private state: QuoteState = quoteStart;
  private listeners = new Set<() => void>();
  private timer: unknown = null;
  private ctl: AbortController | null = null;
  private lastBody: Record<string, unknown> | null = null;
  private pending: Promise<void> = Promise.resolve();
  private resolvePending: (() => void) | null = null;
  constructor(private deps: QuoteDeps, private debounceMs = QUOTE_DEBOUNCE_MS) {}
  subscribe(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  snapshot(): QuoteState { return this.state; }
  private apply(e: QuoteEvent) { this.state = quoteReduce(this.state, e); for (const l of this.listeners) l(); }

  /** The screen asks for this request's quote: debounced; the one in flight for an older request is cancelled and its answer is never used. */
  ask(body: Record<string, unknown>): void {
    const key = quoteKey(body);
    if (key === this.state.key) return;
    this.cancel();
    this.apply({ type: "ask", key });
    this.lastBody = body;
    if (this.state.phase === "ready") return;
    this.pending = new Promise<void>((r) => { this.resolvePending = r; });
    this.timer = this.deps.setTimer(() => { this.timer = null; void this.fire(body, key); }, this.debounceMs);
  }
  /** Ask now (the tap on Create and a 409 must not wait for the debounce). Resolves when the answer for the current request is in or has failed. */
  async flush(): Promise<void> {
    if (this.timer != null) { this.deps.clearTimer(this.timer); this.timer = null; if (this.lastBody && this.state.key) void this.fire(this.lastBody, this.state.key); }
    await this.pending;
  }
  private cancel() { if (this.timer != null) { this.deps.clearTimer(this.timer); this.timer = null; } this.ctl?.abort(); this.ctl = null; this.resolvePending?.(); this.resolvePending = null; }
  /** Forget the current request so the same one is asked again (after a 409). */
  refresh(body: Record<string, unknown>): void { this.cancel(); this.state = { ...this.state, key: null, quoteKey: null }; this.ask(body); }
  changed(credits: number): void { this.apply({ type: "changed", credits }); }

  private async fire(body: Record<string, unknown>, key: string): Promise<void> {
    this.ctl?.abort();
    const ctl = (this.ctl = new AbortController());
    try {
      const r = await this.deps.post(body, ctl.signal);
      if (ctl.signal.aborted) return;
      const q = r.ok ? parseQuote(r.body) : null;
      const te = !r.ok && r.status === 400 && isTemplateError(r.body?.code) ? { code: r.body.code as string, ...(typeof r.body.message === "string" ? { message: r.body.message as string } : {}) } : undefined;
      this.apply(q ? { type: "ok", key, quote: q } : { type: "fail", key, ...(te ? { templateError: te } : {}) });
    } catch {
      if (!ctl.signal.aborted) this.apply({ type: "fail", key });
    } finally { if (this.ctl === ctl) { this.resolvePending?.(); this.resolvePending = null; } }
  }
}

/** The real network: the person's own quote, with their session. Never throws: a refusal or a lost connection is `ok: false` (the page falls back to the local price). */
export const browserQuoteDeps: QuoteDeps = {
  async post(body, signal) {
    try {
      const { Authorization, userId } = await getAuthorizationHeader();
      if (!userId) return { ok: false, status: 401 };
      const res = await fetch(apiGateway.quote(userId), { method: "POST", signal, headers: { "Content-Type": "application/json", Authorization, ...currentLocaleHeaders() }, body: JSON.stringify(body) });
      if (!res.ok) { let body: any; if (res.status === 400) { try { body = await res.json(); } catch { /* not json */ } } return { ok: false, status: res.status, ...(body ? { body } : {}) }; }
      return { ok: true, body: await res.json() };
    } catch { return { ok: false, status: 0 }; }
  },
  setTimer: (fn, ms) => setTimeout(fn, ms), clearTimer: (id) => clearTimeout(id as any),
};
