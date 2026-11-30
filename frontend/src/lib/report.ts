// The "Report this video" sheet's logic (R269 web), the twin of Android's ReportFlow: one reason (required, never preselected, choosing the chosen one again keeps it), an optional text,
// one send at a time, the typed text kept on every failure. Pure: tested in report.test.ts. The network call is `sendReport` in feedback.ts.
import { clampReportText } from "./feedback";
import type { FeedbackFailure, ReportReason } from "./feedback";

export type ReportStage = { k: "editing" } | { k: "sending" } | { k: "sent" } | { k: "failed"; failure: FeedbackFailure };
export interface ReportState { reason: ReportReason | null; text: string; stage: ReportStage }

export const initialReport = (): ReportState => ({ reason: null, text: "", stage: { k: "editing" } });

export const canSend = (s: ReportState): boolean => s.reason !== null && s.stage.k !== "sending" && s.stage.k !== "sent";

export function pickReason(s: ReportState, r: ReportReason): ReportState {
  return s.stage.k === "sending" || s.stage.k === "sent" ? s : { ...s, reason: r, stage: s.stage.k === "failed" ? { k: "editing" } : s.stage };
}
export function editText(s: ReportState, text: string): ReportState {
  return s.stage.k === "sending" || s.stage.k === "sent" ? s : { ...s, text: clampReportText(text), stage: s.stage.k === "failed" ? { k: "editing" } : s.stage };
}
/** The tap on Send: the state while the call is out, or the same state when nothing can be sent. */
export function startSend(s: ReportState): ReportState { return canSend(s) ? { ...s, stage: { k: "sending" } } : s; }
export function finishSend(s: ReportState, result: { ok: true } | { ok: false; failure: FeedbackFailure }): ReportState {
  return { ...s, stage: result.ok ? { k: "sent" } : { k: "failed", failure: result.failure } };
}

/** The catalogue key of the sentence for a failed report. */
export function reportErrorKey(f: FeedbackFailure): string {
  switch (f) {
    case "network": return "watch.report_err_offline";
    case "rate": return "watch.report_err_rate_limited";
    case "invalid": return "watch.report_err_invalid";
    case "auth": return "api.session_expired";
    default: return "watch.report_err_failed";
  }
}
