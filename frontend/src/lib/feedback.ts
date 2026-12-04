// Send feedback (docs/FEEDBACK.md): POST /users/{userId}/feedback. The request builder and the status mapping are pure (tested); `sendFeedback` is the fetch around them.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { LOCALES, currentLocaleHeaders, getLocale } from "./i18n";
import type { Locale } from "./i18n";

export const TEXT_MIN = 3;
export const TEXT_MAX = 2000;
export const KINDS = ["idea", "problem", "other"] as const;
export type Kind = (typeof KINDS)[number];
export const CONTEXTS = ["settings", "after_video", "rating_prompt", "report"] as const;

export interface FeedbackBody { text: string; kind?: Kind; app: "web"; locale?: Locale; context?: string }

/** Control characters out (a newline stays, the server keeps it), surrounding space trimmed. */
export function cleanText(raw: string): string {
  return String(raw ?? "").replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f​-‏‪-‮⁦-⁩﻿]/g, "").trim();
}

export function textProblem(raw: string): "short" | "long" | null {
  const n = [...cleanText(raw)].length;
  return n < TEXT_MIN ? "short" : n > TEXT_MAX ? "long" : null;
}

/** The context we may send: only the known ones (it comes from a query string). */
export function contextFrom(search: string): string {
  const q = new URLSearchParams(search);
  const v = q.get("from") ?? "";
  const from = (CONTEXTS as readonly string[]).includes(v) ? v : "settings";
  const video = q.get("video") ?? "";
  // a video id (letters, digits, dashes) rides along for "after_video" and "report", so the message can be read next to the video it is about
  return (from === "after_video" || from === "report") && /^[\w-]{1,40}$/.test(video) ? `${from}:${video}` : from;
}

/** The topic the page opens with (`?kind=problem` from "Report this video"); anything else leaves it unchosen. */
export function kindFrom(search: string): Kind | null {
  const v = new URLSearchParams(search).get("kind") ?? "";
  return (KINDS as readonly string[]).includes(v) ? (v as Kind) : null;
}

/** The request body, or null when the text is not sendable. */
export function buildFeedbackRequest(input: { text: string; kind?: Kind | null; locale?: Locale; context?: string }): FeedbackBody | null {
  const text = cleanText(input.text);
  if (textProblem(text)) return null;
  const body: FeedbackBody = { text, app: "web" };
  if (input.kind && (KINDS as readonly string[]).includes(input.kind)) body.kind = input.kind;
  if (input.locale && (LOCALES as readonly string[]).includes(input.locale)) body.locale = input.locale;   // ko and ja need the server of 4 Dec 2026 (common/feedback.LOCALES)
  if (input.context) body.context = input.context.slice(0, 64);
  return body;
}

export type FeedbackFailure = "invalid" | "rate" | "auth" | "error" | "network";
export type FeedbackResult = { ok: true } | { ok: false; failure: FeedbackFailure };

export function failureFor(status: number): FeedbackFailure {
  if (status === 400) return "invalid";
  if (status === 429) return "rate";
  if (status === 401 || status === 403) return "auth";
  return "error";
}

export async function sendFeedback(input: { text: string; kind?: Kind | null; context?: string }): Promise<FeedbackResult> {
  const body = buildFeedbackRequest({ ...input, locale: getLocale() });
  if (!body) return { ok: false, failure: "invalid" };
  const { Authorization, userId } = await getAuthorizationHeader();
  if (!userId) return { ok: false, failure: "auth" };
  try {
    const res = await fetch(apiGateway.feedback(userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization, ...currentLocaleHeaders() }, body: JSON.stringify(body) });
    return res.ok ? { ok: true } : { ok: false, failure: failureFor(res.status) };
  } catch {
    return { ok: false, failure: "network" };
  }
}

// ---------------------------------------------------------------- "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md, docs/FEEDBACK.md section 8)
// The same route as feedback: POST /users/{userId}/feedback {"kind": "content_report", "video_id", "reason", "text"?: <= 1000, "app": "web", "locale", "context": "video_menu"} -> 202.
// A person reads every report within 2 working days. The reason is required and never preselected; the text is optional.
export const REPORT_REASONS = ["harmful", "misleading", "privacy", "other"] as const;
export type ReportReason = (typeof REPORT_REASONS)[number];
export const REPORT_TEXT_MAX = 1000;
const VIDEO_ID = /^[A-Za-z0-9_-]{8,80}$/;

export interface ReportBody { kind: "content_report"; video_id: string; reason: ReportReason; text?: string; app: "web"; locale?: Locale; context: "video_menu" }

/** What the field keeps: a long paste is cut (by characters, not by UTF-16 halves), not refused. */
export function clampReportText(raw: string): string {
  const chars = [...String(raw ?? "")];
  return chars.length > REPORT_TEXT_MAX ? chars.slice(0, REPORT_TEXT_MAX).join("") : String(raw ?? "");
}
/** The counter's number: characters as a person counts them. */
export const reportTextLength = (raw: string): number => [...String(raw ?? "")].length;

/** The request body, or null when it is not sendable (no known reason, or an id the server would refuse). The text is left out when empty. */
export function buildReportRequest(input: { videoId: string; reason: ReportReason | null | undefined; text?: string; locale?: Locale }): ReportBody | null {
  if (!input.reason || !(REPORT_REASONS as readonly string[]).includes(input.reason) || !VIDEO_ID.test(String(input.videoId ?? ""))) return null;
  const text = cleanText(clampReportText(input.text ?? ""));
  const body: ReportBody = { kind: "content_report", video_id: input.videoId, reason: input.reason, app: "web", context: "video_menu" };
  if (text) body.text = text;
  if (input.locale === "en" || input.locale === "es") body.locale = input.locale;
  return body;
}

export async function sendReport(input: { videoId: string; reason: ReportReason | null; text?: string }): Promise<FeedbackResult> {
  const body = buildReportRequest({ ...input, locale: getLocale() });
  if (!body) return { ok: false, failure: "invalid" };
  const { Authorization, userId } = await getAuthorizationHeader();
  if (!userId) return { ok: false, failure: "auth" };
  try {
    const res = await fetch(apiGateway.feedback(userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization, ...currentLocaleHeaders() }, body: JSON.stringify(body) });
    return res.ok ? { ok: true } : { ok: false, failure: failureFor(res.status) };
  } catch {
    return { ok: false, failure: "network" };
  }
}
