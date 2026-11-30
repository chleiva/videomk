import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import ReportSheet from "./ReportSheet";
import { AiConsentSettings, AiConsentHost } from "./app/AiConsent";
import { aiConsent } from "../lib/aiConsentApi";
import { startOutcome } from "../lib/api";
import { dictationOutcome, betterErrorKey } from "../lib/betterDictation";
import { resumeOutcome, retryOutcome } from "../lib/videos";
import { failureKey, parseRefusal } from "../lib/videoClips";
import { parsePrepareRefusal, libFailureKey } from "../lib/libraryClips";
import { parseCapabilities } from "../lib/create";
import { FALLBACK_CAPS } from "../lib/create";

describe("Report this video: the sheet", () => {
  const m = html(<ReportSheet videoId="9f3c2b1a-aaaa-bbbb" onClose={() => {}} />);
  it("is a labelled modal dialog with the title of the apps", () => {
    expect(m).toContain('role="dialog"');
    expect(m).toContain('aria-modal="true"');
    expect(m).toContain('aria-labelledby="report-title"');
    expect(m).toContain('id="report-title"');
    expect(m).toContain("Report this video");
  });
  it("has four reasons as native radios in a labelled group, none chosen", () => {
    expect((m.match(/type="radio"/g) ?? []).length).toBe(4);
    expect(m).not.toContain("checked");
    expect(m).toContain("<legend>What is the problem?</legend>");
    for (const w of ["Offensive or harmful", "Wrong or misleading", "Someone’s privacy", "Something else"]) expect(m).toContain(w);
    for (const v of ["harmful", "misleading", "privacy", "other"]) expect(m).toContain(`value="${v}"`);
  });
  it("has an optional text with a label, a limit of 1000 and a counter that starts at 0", () => {
    expect(m).toContain('for="report-text"');
    expect(m).toContain('id="report-text"');
    expect(m).toContain('maxLength="1000"');
    expect(m).toContain("0 / 1000");
    expect(m).toContain('aria-describedby="report-count"');
  });
  it("cannot be sent yet: Send is announced as unavailable and says why", () => {
    expect(m).toContain('aria-disabled="true"');
    expect(m).toContain('aria-describedby="report-hint"');
    expect(m).toContain("Choose what the problem is to send.");
    expect(m).toContain("Send report");
  });
});

describe("AI data use: the Settings sheet", () => {
  it("not agreed: says Not allowed, offers Agree, never Withdraw", () => {
    aiConsent.reset();
    aiConsent.adopt({ required: false, version: 1, consented: false, consentedAt: null, providers: [], privacyUrl: null });
    const m = html(<AiConsentSettings onClose={() => {}} />);
    expect(m).toContain("AI data use");
    expect(m).toContain("Not allowed");
    expect(m).toContain("You have not allowed this yet.");
    expect(m).toContain(">Agree<");
    expect(m).not.toContain("Withdraw permission");
    // the four lines, the three bundled providers' names and the Privacy Policy link that opens in a new tab
    expect(m).toContain("To make a video, VideoMK sends what you type or say");
    expect(m).toContain("The services we use are Amazon Web Services, OpenAI and Tavily.");
    expect(m).toContain("They write and narrate your video");
    expect(m).toContain("We do not use your content to train AI models.");
    expect(m).toContain('target="_blank"');
    expect(m).toContain('rel="noopener noreferrer"');
    expect(m).toContain("Read the Privacy Policy");
    expect(m).toContain('aria-expanded="false"');
  });
  it("agreed: says Allowed with the date and offers Withdraw permission", () => {
    aiConsent.adopt({ required: true, version: 1, consented: true, consentedAt: "2026-11-30T09:15:00Z", providers: [], privacyUrl: "https://videomk.com/privacy" });
    const m = html(<AiConsentSettings onClose={() => {}} />);
    expect(m).toContain("Allowed");
    expect(m).toMatch(/You allowed this on [^<]*2026\./);
    expect(m).toContain("Withdraw permission");
    expect(m).toContain('href="https://videomk.com/privacy"');
    aiConsent.reset();
  });
  it("the first-use host draws nothing until something asks", () => {
    aiConsent.reset();
    expect(html(<AiConsentHost />)).toBe("");
  });
});

describe("a 403 ai_consent_required is the consent, never a sign-out or a generic failure", () => {
  const refusal = { code: "ai_consent_required", message: "Please agree first.", version: 1 };
  it("Create (generate)", () => {
    const r = startOutcome(403, refusal);
    expect(r).toMatchObject({ ok: false, kind: "consent", code: "ai_consent_required" });
    expect(startOutcome(403, { code: "plan_length" })).toMatchObject({ kind: "plan" });   // the plan lines are as they were
    expect(startOutcome(403, {})).toMatchObject({ kind: "auth" });                          // a plain 403 is still the session
  });
  it("Better dictation: the words the browser heard stay, nothing is shown, the next use asks", () => {
    expect(dictationOutcome(403, refusal)).toMatchObject({ ok: false, kind: "consent" });
    expect(betterErrorKey("consent")).toBeNull();
    expect(dictationOutcome(403, {})).toMatchObject({ kind: "auth" });
  });
  it("Try again and Continue are never 'not supported'", () => {
    expect(retryOutcome(403, refusal)).toMatchObject({ ok: false, kind: "consent" });
    expect(resumeOutcome(403, refusal)).toMatchObject({ ok: false, kind: "consent" });
    expect(retryOutcome(403, {})).toMatchObject({ kind: "unsupported" });
    expect(resumeOutcome(403, {})).toMatchObject({ kind: "unsupported" });
  });
  it("adding a video (analyse, from library) is never a plan line", () => {
    expect(parseRefusal(403, refusal)).toMatchObject({ kind: "consent", retry: false });
    expect(parseRefusal(403, { code: "video_upload_plan" })).toMatchObject({ kind: "plan" });
    expect(parsePrepareRefusal(403, refusal)).toMatchObject({ kind: "consent" });
    expect(failureKey({ kind: "consent" })).toBe("consent.ai_err_required");
    expect(libFailureKey({ kind: "consent" })).toBe("consent.ai_err_required");
  });
});

describe("capabilities carry the consent block", () => {
  const base = { aspects: [{ id: "16:9", label: "16:9", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }], lengths: { min_minutes: 1, max_minutes: 5, presets: [1] } };
  it("is read when present and absent otherwise", () => {
    expect(parseCapabilities({ ...base, ai_consent: { required: false, version: 2, consented: false, providers: [] } })?.aiConsent).toMatchObject({ version: 2, consented: false });
    expect(parseCapabilities(base)).not.toHaveProperty("aiConsent");
    expect(FALLBACK_CAPS).not.toHaveProperty("aiConsent");
  });
});
