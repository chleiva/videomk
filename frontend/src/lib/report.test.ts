import { describe, expect, it } from "vitest";
import { REPORT_REASONS, REPORT_TEXT_MAX, buildReportRequest, clampReportText, reportTextLength } from "./feedback";
import { canSend, editText, finishSend, initialReport, pickReason, reportErrorKey, startSend } from "./report";
import { EN as en, ES as es } from "../i18n/catalog";

const ID = "9f3c2b1a-aaaa-bbbb";

describe("the report body", () => {
  it("is the content_report contract of the apps, with app web and the menu as context", () => {
    expect(buildReportRequest({ videoId: ID, reason: "harmful", text: "  It shows my address \n ", locale: "es" })).toEqual({ kind: "content_report", video_id: ID, reason: "harmful", text: "It shows my address", app: "web", locale: "es", context: "video_menu" });
  });
  it("leaves the text out when empty or only blanks, and the locale when unknown", () => {
    expect(buildReportRequest({ videoId: ID, reason: "other", text: "   " })).toEqual({ kind: "content_report", video_id: ID, reason: "other", app: "web", context: "video_menu" });
    expect(buildReportRequest({ videoId: ID, reason: "other", locale: "fr" as any })).not.toHaveProperty("locale");
  });
  it("offers exactly the four reasons of the server, in the apps' order", () => {
    expect([...REPORT_REASONS]).toEqual(["harmful", "misleading", "privacy", "other"]);
    for (const r of REPORT_REASONS) expect(buildReportRequest({ videoId: ID, reason: r })?.reason).toBe(r);
  });
  it("refuses what the server would: no reason, an unknown reason, a video id of the wrong shape", () => {
    expect(buildReportRequest({ videoId: ID, reason: null })).toBeNull();
    expect(buildReportRequest({ videoId: ID, reason: "spam" as any })).toBeNull();
    expect(buildReportRequest({ videoId: "", reason: "other" })).toBeNull();
    expect(buildReportRequest({ videoId: "short", reason: "other" })).toBeNull();
    expect(buildReportRequest({ videoId: "a/b/c/d/e/f/g/h", reason: "other" })).toBeNull();
    expect(buildReportRequest({ videoId: "x".repeat(81), reason: "other" })).toBeNull();
  });
  it("cuts the text at 1000 characters (by characters, not UTF-16 halves) and strips control characters", () => {
    expect(buildReportRequest({ videoId: ID, reason: "other", text: "a".repeat(1500) })?.text).toHaveLength(1000);
    const emoji = "😀".repeat(1200);
    expect([...(buildReportRequest({ videoId: ID, reason: "other", text: emoji })?.text ?? "")]).toHaveLength(1000);
    expect(buildReportRequest({ videoId: ID, reason: "other", text: "a\u0000b‮ c" })?.text).toBe("ab c");
  });
});

describe("the counter", () => {
  it("counts characters as a person does, and the field keeps at most 1000", () => {
    expect(reportTextLength("")).toBe(0);
    expect(reportTextLength("hola")).toBe(4);
    expect(reportTextLength("😀😀")).toBe(2);
    expect(REPORT_TEXT_MAX).toBe(1000);
    expect(reportTextLength(clampReportText("b".repeat(2000)))).toBe(1000);
    expect(clampReportText("short")).toBe("short");
  });
});

describe("the form", () => {
  it("opens with nothing chosen, nothing typed, and cannot be sent", () => {
    const s = initialReport();
    expect(s).toEqual({ reason: null, text: "", stage: { k: "editing" } });
    expect(canSend(s)).toBe(false);
    expect(startSend(s)).toBe(s);   // Send without a reason does nothing
  });
  it("one reason makes it sendable; choosing the chosen one again keeps it (a report always has a reason); another replaces it", () => {
    let s = pickReason(initialReport(), "privacy");
    expect(canSend(s)).toBe(true);
    s = pickReason(s, "privacy");
    expect(s.reason).toBe("privacy");
    s = pickReason(s, "other");
    expect(s.reason).toBe("other");
  });
  it("the text is optional and capped while typing", () => {
    let s = pickReason(initialReport(), "harmful");
    s = editText(s, "x".repeat(1200));
    expect(reportTextLength(s.text)).toBe(1000);
    expect(canSend(s)).toBe(true);
    expect(canSend(editText(pickReason(initialReport(), "harmful"), ""))).toBe(true);
  });
  it("sends once: sending blocks a second send and edits; sent is final", () => {
    let s = pickReason(initialReport(), "misleading");
    s = editText(s, "wrong facts");
    const sending = startSend(s);
    expect(sending.stage).toEqual({ k: "sending" });
    expect(canSend(sending)).toBe(false);
    expect(startSend(sending)).toBe(sending);
    expect(editText(sending, "changed")).toBe(sending);
    expect(pickReason(sending, "other")).toBe(sending);
    const done = finishSend(sending, { ok: true });
    expect(done.stage).toEqual({ k: "sent" });
    expect(canSend(done)).toBe(false);
    expect(editText(done, "more")).toBe(done);
  });
  it("a failure keeps the typed text and the reason and can be sent again; editing clears the error line", () => {
    let s = editText(pickReason(initialReport(), "privacy"), "my street is visible");
    s = finishSend(startSend(s), { ok: false, failure: "network" });
    expect(s).toMatchObject({ reason: "privacy", text: "my street is visible", stage: { k: "failed", failure: "network" } });
    expect(canSend(s)).toBe(true);
    const edited = editText(s, "my street is visible at 0:12");
    expect(edited.stage).toEqual({ k: "editing" });
    expect(edited.text).toBe("my street is visible at 0:12");
    expect(pickReason(s, "other").stage).toEqual({ k: "editing" });
  });
  it("says what went wrong in plain words, a lost session is not a generic failure", () => {
    expect(reportErrorKey("network")).toBe("watch.report_err_offline");
    expect(reportErrorKey("rate")).toBe("watch.report_err_rate_limited");
    expect(reportErrorKey("invalid")).toBe("watch.report_err_invalid");
    expect(reportErrorKey("error")).toBe("watch.report_err_failed");
    expect(reportErrorKey("auth")).toBe("api.session_expired");
    for (const f of ["network", "rate", "invalid", "error", "auth"] as const) { expect(en[reportErrorKey(f)]).toBeTruthy(); expect(es[reportErrorKey(f)]).toBeTruthy(); }
  });
  it("has the sheet's words in both languages as the apps have them", () => {
    expect(en["watch.report"]).toBe("Report this video");
    expect(es["watch.report"]).toBe("Denunciar este video");
    expect(en["watch.report_thanks_body"]).toBe("We received your report. A person will review it within 2 working days.");
    expect(es["watch.report_reason_privacy"]).toBe("La privacidad de alguien");
  });
});
