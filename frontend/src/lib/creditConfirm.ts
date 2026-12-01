// R340: the credits confirmation shown AFTER the first review (docs/CREDIT_CONFIRM_R340.md). Pure parts only: what the review's `credits` block means, the countdown state machine and its timings.
// The component (components/app/CreditConfirm.tsx) only draws this state; the page decides what happens at "start" and "cancel". Nothing here stops a video because the person did not answer:
// the countdown ends in "start", and the only reason to stop is not enough credits (decided by the review, before any work).

/** Seconds before the video starts by itself. Short enough never to feel like a wait, long enough to read one line and reach Cancel. */
export const CONFIRM_SECONDS = 5;
/** Tick of the countdown: 100 ms keeps the bar smooth (a 120 ms linear transition bridges the steps) and the number exact. Reduced motion ticks once a second: it only changes the number. */
export const TICK_MS = 100;
export const TICK_REDUCED_MS = 1000;

export interface ExtraScenes { credits: number; baseCredits: number; refundIfNone: boolean }
/** The `credits` block of the review (backend/lambdas/video_brief.py `review_credits`). `token` is what Create takes: the number shown is the number charged. */
export interface ReviewCredits { credits: number; baseCredits: number; extra: ExtraScenes | null; balance: number | null; enough: boolean | null; unlimited: boolean; token: string | null }

const whole = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.ceil(v) : null);

/** Read leniently: without a usable `credits` there is no confirmation to show and Create simply goes on (a server that predates R340, or a price that could not be worked out). */
export function parseReviewCredits(raw: any): ReviewCredits | null {
  const credits = whole(raw?.credits);
  if (credits == null) return null;
  const x = raw?.extra_scenes && typeof raw.extra_scenes === "object" ? raw.extra_scenes : null;
  const extraCredits = whole(x?.credits);
  const extra = x && extraCredits ? { credits: extraCredits, baseCredits: whole(x.base_credits) ?? Math.max(0, credits - extraCredits), refundIfNone: x.refund_if_none === true } : null;
  return {
    credits, baseCredits: extra ? extra.baseCredits : credits, extra, balance: typeof raw?.balance === "number" ? raw.balance : null,
    enough: typeof raw?.enough === "boolean" ? raw.enough : null, unlimited: raw?.unlimited === true, token: typeof raw?.price_token === "string" && raw.price_token ? raw.price_token : null,
  };
}

// ---------------------------------------------------------------- the countdown
export type ConfirmPhase = "counting" | "paused" | "started" | "cancelled";
export interface ConfirmState { phase: ConfirmPhase; totalMs: number; remainingMs: number; why: "timer" | "now" | "left" | null }
/** Reduced motion shortens nothing: it only draws no bar. A screen reader gets at least 10 s (or pauses on focus, see the component): the countdown is never a timing trap (WCAG 2.2.1). */
export function confirmSeconds(o: { assistive?: boolean; seconds?: number } = {}): number {
  const base = o.seconds && o.seconds > 0 ? o.seconds : CONFIRM_SECONDS;
  return o.assistive ? Math.max(10, base) : base;
}
export const confirmStart = (seconds: number = CONFIRM_SECONDS): ConfirmState => ({ phase: "counting", totalMs: Math.round(seconds * 1000), remainingMs: Math.round(seconds * 1000), why: null });
export type ConfirmEvent =
  | { type: "tick"; dtMs: number }
  | { type: "pause" } | { type: "resume" }
  /** "Start now". */ | { type: "now" }
  | { type: "cancel" }
  /** The page or app was left while the countdown ran: the video starts right away (never lost, never waiting for a screen nobody sees). */
  | { type: "left" };

export function confirmReduce(s: ConfirmState, e: ConfirmEvent): ConfirmState {
  if (s.phase === "started" || s.phase === "cancelled") return s;   // settled: nothing changes it
  switch (e.type) {
    case "tick": {
      if (s.phase !== "counting") return s;
      const remainingMs = Math.max(0, s.remainingMs - Math.max(0, e.dtMs));
      return remainingMs === 0 ? { ...s, phase: "started", remainingMs: 0, why: "timer" } : { ...s, remainingMs };
    }
    case "pause": return s.phase === "counting" ? { ...s, phase: "paused" } : s;
    case "resume": return s.phase === "paused" ? { ...s, phase: "counting" } : s;
    case "now": return { ...s, phase: "started", why: "now" };
    case "left": return { ...s, phase: "started", why: "left" };
    case "cancel": return { ...s, phase: "cancelled" };
  }
}
/** Whole seconds left, rounded up: "Starts in 5 s" until the last tenth, never "0 s" while it is still running. */
export const secondsLeft = (s: ConfirmState): number => Math.ceil(s.remainingMs / 1000);
/** 1 at the start, 0 at the end: the bar's width (it drains). */
export const drained = (s: ConfirmState): number => (s.totalMs > 0 ? Math.min(1, Math.max(0, s.remainingMs / s.totalMs)) : 0);
