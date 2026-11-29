// R218: Create's options (GET /capabilities) on the web, the way Android (R217) and iOS have them: the line says WHY they did not load, the page keeps asking by itself, and the line
// ends the moment one try works. On 2026-11-29 QA's capabilities Lambda could not start (an import error: HTTP 502) for about nine hours and the apps said "Check your connection".
// Pure and injectable (no fetch, no clock, no storage of its own): tested in capsLoad.test.ts. The network call that uses it is `fetchCapabilities` in create.ts.

/** Why the options could not be loaded. connection: no network or a timeout. server: the server answered with an error or something unusable (5xx, 429, 404, a body that is not the options): our side. signin: the session is no longer accepted even after one token refresh. */
export type CapsProblem = "connection" | "server" | "signin";
export type CapsPhase = "loading" | "ready" | "failed";

/** A failed try with its reason. */
export class CapsError extends Error {
  constructor(readonly problem: CapsProblem) { super(`capabilities: ${problem}`); }
}

/** What a thrown thing means. A CapsError says it itself; a fetch that never got an answer (TypeError, AbortError) is the connection; anything else is ours. */
export function classifyCaps(e: unknown): CapsProblem {
  if (e instanceof CapsError) return e.problem;
  if (e instanceof TypeError || (typeof DOMException !== "undefined" && e instanceof DOMException)) return "connection";
  return "server";
}

/** The quick tries after a failure: 2, 5 and 12 seconds; then it goes on asking by itself, quietly (about 10 minutes in all). */
export const QUICK_RETRY_MS = [2_000, 5_000, 12_000];
export const SLOW_RETRY_MS = [30_000, 30_000, 30_000, 60_000, 60_000, 60_000, 120_000, 120_000, 120_000];

export interface CapsNotice {
  phase: "loading" | "failed";
  /** An earlier good answer is on screen (the last one kept). */
  kept: boolean;
  problem: CapsProblem;
  /** The i18n key of the sentence. A server or sign-in problem never says "check your connection". */
  key: string;
  /** Try again is offered whenever something failed. */
  tryAgain: boolean;
}

/** The one line under the form while the options are not (all) there, or null. `problem`: the reason of the failure still open (null before any and after a success). "Loading options…" is the line only while a quiet try is out after a failure (the first request has the page's own loading state). */
export function capsNotice(phase: CapsPhase, fromServer: boolean, problem: CapsProblem | null): CapsNotice | null {
  if (phase === "loading") return problem && !fromServer ? { phase: "loading", kept: false, problem, key: "create.caps_loading", tryAgain: false } : null;
  if (phase === "ready") return null;
  const p = problem ?? "connection";
  const key = p === "signin" ? "create.caps_failed_signin"
    : p === "server" ? (fromServer ? "create.caps_failed_server_kept" : "create.caps_failed_server")
    : fromServer ? "create.caps_failed_kept" : "create.caps_failed";
  return { phase: "failed", kept: fromServer, problem: p, key, tryAgain: true };
}

// ---- the copy kept on this device (per account and language)

export interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }
export const capsCacheKey = (userId: string, locale: string): string => `vmk_caps|${userId.toLowerCase()}|${locale.toLowerCase().slice(0, 2)}`;

/** The raw body of the last good answer for this account and language, or null (never throws: a blocked storage is just no copy). Only the answer is stored: no token, no prompt. */
export function readCapsCache(store: KV | null, userId: string, locale: string): string | null {
  try { return store?.getItem(capsCacheKey(userId, locale)) ?? null; } catch { return null; }
}
export function saveCapsCache(store: KV | null, userId: string, locale: string, body: string): void {
  try { store?.setItem(capsCacheKey(userId, locale), body); } catch { /* full or blocked: the next answer is simply not kept */ }
}

// ---- the loader

export interface CapsLoadIO<C> {
  /** The copy kept on this device, already read (null: none). */
  cached: () => C | null;
  /** Asks the server once; throws what went wrong (a CapsError, or a fetch error). */
  fetch: () => Promise<C>;
  /** Is a server answer (fresh or kept) on screen already. */
  hasAnswer: () => boolean;
  showCached: (c: C) => void;
  apply: (c: C) => void;
  setPhase: (p: CapsPhase) => void;
  setProblem: (p: CapsProblem | null) => void;
  /** How many fresh server answers any caller got so far: one that arrived while this load was failing means the failure is not shown. */
  freshAnswers: () => number;
  /** False once a newer load started or the page left: this one stops without touching anything. */
  isCurrent: () => boolean;
  wait: (ms: number) => Promise<void>;
  quick?: number[];
  slow?: number[];
}

/**
 * The last good answer is shown AT ONCE, the server is asked, a failure is tried again after 2, 5 and 12 seconds, and when it still fails the state says so ("failed", with the true
 * problem) while whatever was on screen STAYS; then it keeps asking by itself until one answer works. A refused session (401 after the one token refresh) says so at once and stops.
 */
export async function loadCaps<C>(io: CapsLoadIO<C>): Promise<void> {
  const quick = io.quick ?? QUICK_RETRY_MS, slow = io.slow ?? SLOW_RETRY_MS;
  const cached = io.cached();
  if (cached && !io.hasAnswer()) io.showCached(cached);
  io.setPhase(io.hasAnswer() || cached ? "ready" : "loading");
  const fresh0 = io.freshAnswers();
  let last: CapsProblem = "connection";
  const succeeded = (c: C) => { io.apply(c); io.setProblem(null); io.setPhase("ready"); };
  const fail = (why: CapsProblem) => { if (io.freshAnswers() !== fresh0) { io.setProblem(null); io.setPhase("ready"); } else { io.setProblem(why); io.setPhase("failed"); } };

  for (let tries = 0; ; tries++) {
    if (!io.isCurrent()) return;
    try { succeeded(await io.fetch()); return; } catch (e) {
      if (!io.isCurrent()) return;
      last = classifyCaps(e);
      if (last === "signin") { fail(last); return; }   // the session is not accepted (after the one refresh): asking again in seconds cannot help
      if (tries >= quick.length) break;
      await io.wait(quick[tries]);
    }
  }
  fail(last);   // still failing: say so (with Try again) and keep asking by itself
  for (const gap of slow) {
    await io.wait(gap);
    if (!io.isCurrent()) return;
    if (io.freshAnswers() !== fresh0) { io.setProblem(null); io.setPhase("ready"); return; }
    if (!io.hasAnswer()) io.setPhase("loading");   // visible: "Loading options…" while this try is out, then the line again if it fails
    try { succeeded(await io.fetch()); return; } catch (e) {
      if (!io.isCurrent()) return;
      last = classifyCaps(e);
      fail(last);
      if (last === "signin") return;
    }
  }
}

// ---- the request

export interface CapsRequestDeps<C> {
  /** The authorization for the call (signed out: the page goes to sign-in and this never returns). */
  auth: () => Promise<{ Authorization: string; userId: string | null }>;
  /** A new token now. null: it cannot be renewed (signed out). Throws when the sign-in server could not be reached. */
  refresh: () => Promise<{ Authorization: string; userId: string | null } | null>;
  get: (userId: string, Authorization: string) => Promise<Response>;
  /** The parsed body becomes the options, or null when it is not the options. */
  parse: (body: any) => C | null;
}

/** One GET of the capabilities. 401: the token is refreshed once and the same call sent again; a second 401 (or a session that cannot be renewed) is "signin". No network is "connection". Anything else wrong is "server". */
export async function requestCaps<C>(d: CapsRequestDeps<C>): Promise<{ caps: C; body: string; userId: string }> {
  const first = await d.auth();
  if (!first.userId) throw new CapsError("signin");
  let a = { Authorization: first.Authorization, userId: first.userId };
  let res: Response;
  try { res = await d.get(a.userId, a.Authorization); } catch { throw new CapsError("connection"); }
  if (res.status === 401) {
    let next: { Authorization: string; userId: string | null } | null;
    try { next = await d.refresh(); } catch { throw new CapsError("connection"); }
    if (!next?.userId) throw new CapsError("signin");
    a = { Authorization: next.Authorization, userId: next.userId };
    try { res = await d.get(next.userId, next.Authorization); } catch { throw new CapsError("connection"); }
    if (res.status === 401) throw new CapsError("signin");
  }
  if (!res.ok) throw new CapsError("server");
  let body: string;
  try { body = await res.text(); } catch { throw new CapsError("connection"); }   // the connection dropped while the answer was coming
  let json: any;
  try { json = JSON.parse(body); } catch { throw new CapsError("server"); }
  const caps = d.parse(json);
  if (!caps) throw new CapsError("server");   // a 200 whose body is not the options
  return { caps, body, userId: a.userId };
}
