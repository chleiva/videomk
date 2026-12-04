// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): what the creator SEES of the request.
//   Before Create: the review answer's `understood` list, at most four quiet lines ("No music", "Plain background", "Cartoon is chosen from Style") and at most one offer
//     ("Make it for TikTok (9:16)?" with Use). Nobody has to reply. The server words them (English and Spanish); this file only reads them and decides what a tap does.
//   On the finished video: the `delivery` list of `GET video`, as "What we did with your request": made as asked (one calm line, details on a tap) or adapted (the lines open).
// Pure: no network, no DOM. Anything missing or malformed means "nothing to show", never an error.
import { normalize, platformOf } from "./create";
import type { Capabilities, Form } from "./create";
import { CONFIRM_SECONDS } from "./creditConfirm";

export type UnderstoodKind = "applied" | "noted" | "setting" | "not_available" | "offer" | "ask";
export interface OfferChange { platform?: string; aspect?: string }
/** AI flow slice 7 (docs/SCRIPT_MODE.md): the creator's answer to "Use your text as written?", sent as `script_mode` with the review, the quote and Create. "auto": not answered. */
export type ScriptAnswer = "auto" | "as_written" | "about";
export interface AskAnswer { id: "as_written" | "about"; label: string }
export interface UnderstoodLine { code: string; kind: UnderstoodKind; line: string; source: "words" | "form" | "inferred"; action?: string; apply?: OfferChange; answers?: AskAnswer[] }

export const MAX_UNDERSTOOD = 4;
const KINDS: readonly UnderstoodKind[] = ["applied", "noted", "setting", "not_available", "offer", "ask"];
const ANSWERS: readonly AskAnswer["id"][] = ["as_written", "about"];
const short = (v: unknown, max: number): string => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "");

/** The review's `understood` as the page uses it: known kinds only, one line per code, at most four, at most ONE offer (and an offer needs its change and its button word). */
export function parseUnderstood(raw: unknown): UnderstoodLine[] {
  if (!Array.isArray(raw)) return [];
  const out: UnderstoodLine[] = [];
  for (const r of raw) {
    if (!r || typeof r !== "object") continue;
    const x = r as Record<string, unknown>;
    const code = short(x.code, 60), line = short(x.line, 90), kind = x.kind as UnderstoodKind;
    if (!code || !line || !KINDS.includes(kind) || out.some((o) => o.code === code)) continue;
    const base: UnderstoodLine = { code, kind, line, source: x.source === "form" ? "form" : x.source === "inferred" ? "inferred" : "words" };
    const answers: AskAnswer[] = [];
    for (const a of Array.isArray(x.answers) ? x.answers : []) {   // slice 7: the answers of the script-mode question, each a known form change
      const y = a && typeof a === "object" ? (a as Record<string, unknown>) : {};
      const id = (y.id ?? (y.apply as Record<string, unknown> | undefined)?.script_mode) as AskAnswer["id"];
      const label = short(y.label, 32);
      if (ANSWERS.includes(id) && label && !answers.some((o) => o.id === id)) answers.push({ id, label });
    }
    if (kind === "ask") {   // ONE question with exactly its two answers ("As written", "Make a video about it"); anything else is no question
      if (answers.length !== 2 || out.some((o) => o.kind === "ask" || o.answers)) continue;
      out.push({ ...base, answers });
    } else if (code === "script.too_long") {   // a text longer than the longest video: the one way on is "Make a video about it" (Create refuses the text as written)
      out.push(answers.length === 1 && answers[0].id === "about" && !out.some((o) => o.answers) ? { ...base, answers } : base);
    } else if (kind === "offer") {
      const a = x.apply && typeof x.apply === "object" ? (x.apply as Record<string, unknown>) : {};
      const apply: OfferChange = { ...(short(a.platform, 24) ? { platform: short(a.platform, 24) } : {}), ...(short(a.aspect, 8) ? { aspect: short(a.aspect, 8) } : {}) };
      const action = short(x.action, 20);
      if (!action || (!apply.platform && !apply.aspect) || out.some((o) => o.kind === "offer")) continue;
      out.push({ ...base, action, apply });
    } else out.push(base);
    if (out.length === MAX_UNDERSTOOD) break;
  }
  return out;
}

/** The form after the offer's tap, or null when the tap would change nothing here (the platform or shape is not offered on this stage, or the form already says it).
 *  Only the platform and the shape move: the length and the quality the person chose stay (unlike picking a platform in the menu, which also suggests a length). */
export function applyOffer(f: Form, c: Capabilities, change: OfferChange | undefined): Form | null {
  if (!change) return null;
  const ready = (id: string) => c.aspects.some((a) => a.ready && a.id === id);
  let next: Form | null = null;
  if (change.platform) {
    const p = platformOf(c, change.platform);
    if (!p || p.id === "other" || !ready(p.aspect)) return null;
    next = normalize({ ...f, platform: p.id, aspect: p.aspect }, c);
    if (next.platform !== p.id || next.aspect !== p.aspect) return null;
  } else if (change.aspect) {
    if (!ready(change.aspect)) return null;
    next = normalize({ ...f, aspect: change.aspect }, c);
    if (next.aspect !== change.aspect) return null;
  }
  return next && (next.platform !== f.platform || next.aspect !== f.aspect) ? next : null;
}

/** The lines worth showing for THIS form: an offer whose tap would change nothing is dropped (a line with a button that does nothing is worse than no line). */
export function usableLines(lines: UnderstoodLine[] | undefined, f: Form, c: Capabilities): UnderstoodLine[] {
  return (lines ?? []).filter((l) => l.kind !== "offer" || applyOffer(f, c, l.apply) !== null);
}

/** Slice 7: the card waits for the answer while the question is shown: the countdown never ends a question by itself (no silent rewrite of the creator's text). */
export const waitsForAnswer = (lines: UnderstoodLine[] | undefined): boolean => (lines ?? []).some((l) => !!l.answers?.length);
/** The answers the waiting card shows (its own buttons), in the card's order: the filled one last. */
export const cardAnswers = (lines: UnderstoodLine[] | undefined): AskAnswer[] => [...((lines ?? []).find((l) => l.answers?.length)?.answers ?? [])].reverse();

/** The countdown of the credit confirmation gets one more second per line shown (five seconds is enough for one number, not for a number and four lines). At most 9 s. */
export function confirmSecondsWith(lines: number): number {
  return CONFIRM_SECONDS + Math.max(0, Math.min(MAX_UNDERSTOOD, Math.floor(lines) || 0));
}

// ---------------------------------------------------------------- the finished video: "What we did with your request"
export type DeliveryStatus = "applied" | "adapted" | "not_available" | "not_checked" | "ignored";
export interface DeliveryRow { status: DeliveryStatus; title: string; line: string | null }
export interface DeliveryView { state: "as_asked" | "adapted"; rows: DeliveryRow[] }

export const MAX_DELIVERY_ROWS = 8;
const STATUSES: readonly DeliveryStatus[] = ["applied", "adapted", "not_available", "not_checked", "ignored"];
const CHANGED = (s: DeliveryStatus) => s === "adapted" || s === "not_available";
const RANK = (s: DeliveryStatus) => (CHANGED(s) ? 0 : s === "applied" ? 1 : 2);   // what changed first, then what was done as asked, then information

/** The video body's `delivery` (docs/CREATE_API.md "Delivery record") as rows: what was asked (`title`) and, when it was not simply done, what happened and why (`line`).
 *  null when the video has no record (made before this, the knob off) or nothing in it can be said plainly: the page then shows nothing at all. */
export function parseDelivery(body: unknown): DeliveryView | null {
  const raw = body && typeof body === "object" ? (body as Record<string, unknown>).delivery : null;
  if (!Array.isArray(raw) || !raw.length) return null;
  const rows: DeliveryRow[] = [];
  for (const r of raw) {
    if (!r || typeof r !== "object") continue;
    const x = r as Record<string, unknown>;
    const status = x.status as DeliveryStatus;
    if (!STATUSES.includes(status)) continue;
    const title = short(x.title, 80), line = short(x.line, 240);
    const row: DeliveryRow | null = status === "applied" ? (title ? { status, title, line: null } : null) : title || line ? { status, title: title || line, line: title && line ? line : null } : null;   // done as asked: the wish says it all
    if (row && !rows.some((o) => o.title === row.title && o.line === row.line)) rows.push(row);
  }
  if (!rows.length) return null;
  const shown = rows.map((r, i) => ({ r, i })).sort((a, b) => RANK(a.r.status) - RANK(b.r.status) || a.i - b.i).map((x) => x.r).slice(0, MAX_DELIVERY_ROWS);
  return { state: shown.some((r) => CHANGED(r.status)) ? "adapted" : "as_asked", rows: shown };
}
