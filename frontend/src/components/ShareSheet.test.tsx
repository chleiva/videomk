import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import ShareSheet, { LinkPanel } from "./ShareSheet";
import { translate } from "../lib/i18n";
import type { LinkStage } from "../lib/shareSheet";

const URL = "https://share.example.com/AbCdEfGhIjKlMnOpQrSt_-";
const noop = () => {};
const panel = (stage: LinkStage, extra: Record<string, unknown> = {}) =>
  html(<LinkPanel stage={stage} url={"url" in stage ? stage.url : stage.k === "failed" && "url" in stage.back ? stage.back.url : undefined} onCreate={noop} onCopy={noop} onShare={noop} onAsk={noop} onKeep={noop} onTurnOff={noop} onRetry={noop} nativeShare {...extra} />);
const NOTICE = "Anyone with this link can watch this video. They can’t download it. You can turn the link off at any time.";

describe("the share sheet", () => {
  const m = html(<ShareSheet videoId="v1" title="How coffee is made" fileUrl="https://f.example/x.mp4" linkAvailable owner onSave={noop} onClose={noop} />);
  it("is a labelled modal dialog titled Share", () => {
    expect(m).toContain('role="dialog"'); expect(m).toContain('aria-modal="true"'); expect(m).toContain('aria-labelledby="share-title"'); expect(m).toContain(">Share<");
  });
  it("has the three choices as radios in a labelled group, the link first, chosen and recommended", () => {
    expect((m.match(/name="share-choice"/g) ?? []).length).toBe(3);
    expect(m).toContain('role="radiogroup"');
    expect(m.indexOf("Share link")).toBeLessThan(m.indexOf("Share video file"));
    expect(m.indexOf("Share video file")).toBeLessThan(m.indexOf(">Download"));
    expect(m).toMatch(/value="link"[^>]*checked|checked[^>]*value="link"/);
    expect(m).toContain("Recommended");
    expect(m).toContain("They can’t download it.");
  });
  it("shows the warning before anything is created, and reads the link's state on open (checking)", () => {
    expect(m).toContain(NOTICE); expect(m).toContain('data-testid="share-notice"'); expect(m).toContain("Checking the link…");
  });
  it("a non-owner gets no Download choice, and no link choice where the share service is missing", () => {
    expect(html(<ShareSheet videoId="v1" title="t" fileUrl={null} linkAvailable owner={false} onSave={noop} onClose={noop} />)).not.toContain('value="download"');
    const nolink = html(<ShareSheet videoId="v1" title="t" fileUrl={null} linkAvailable={false} owner onSave={noop} onClose={noop} />);
    expect(nolink).not.toContain('value="link"'); expect(nolink).toContain('value="file"'); expect(nolink).toContain('value="download"');
  });
});

describe("the link panel in each state", () => {
  it("off, never made: the warning, 'Link is off', and Create link", () => {
    const p = panel({ k: "off", wasOn: false });
    expect(p).toContain(NOTICE); expect(p).toContain("Link is off"); expect(p).toContain(">Create link<"); expect(p).not.toContain("Create new link");
    expect(p).not.toContain("share-url");
  });
  it("off after turning it off: 'Link is off' and Create new link (the warning is still on screen)", () => {
    const p = panel({ k: "off", wasOn: true });
    expect(p).toContain(NOTICE); expect(p).toContain("Link is off"); expect(p).toContain(">Create new link<");
  });
  it("on: the link, Copy, Share and Turn off link, with the warning and 'Link is on'", () => {
    const p = panel({ k: "on", url: URL });
    expect(p).toContain(NOTICE); expect(p).toContain("Link is on"); expect(p).toContain(`value="${URL}"`); expect(p).toContain("readOnly=\"\"");
    for (const w of [">Copy<", ">Share<", ">Turn off link<"]) expect(p).toContain(w);
    expect(p).not.toContain("Create");
  });
  it("on, Share hidden where the browser has no share sheet", () => {
    expect(panel({ k: "on", url: URL }, { nativeShare: false })).not.toContain(">Share<");
  });
  it("the confirmation is not a trap: both answers are plain buttons of the same size, Keep link on comes first and has the focus", () => {
    const p = panel({ k: "confirmOff", url: URL });
    expect(p).toContain("Turn off this link?"); expect(p).toContain("Anyone who has the link will no longer be able to watch this video. You can create a new link later.");
    expect(p.indexOf("Keep link on")).toBeLessThan(p.indexOf("Turn off link")); expect(p).toContain('data-autofocus=""');
    expect(p).not.toContain("share-url");
  });
  it("creating and turning off show their busy words and block the buttons", () => {
    expect(panel({ k: "creating" })).toContain("Creating link…");
    const t = panel({ k: "turningOff", url: URL });
    expect(t).toContain("Turning off…"); expect(t).toContain('aria-busy="true"'); expect(t).toContain("disabled");
  });
  it("a failed turn-off says the link is STILL on, and offers Try again", () => {
    const p = panel({ k: "failed", why: "turnoff", back: { k: "on", url: URL } });
    expect(p).toContain('role="alert"'); expect(p).toContain("It is still on."); expect(p).toContain("Try again"); expect(p).toContain("Link is on");
  });
  it("a video that is not ready cannot be retried", () => {
    const p = panel({ k: "failed", why: "not_ready", back: { k: "off", wasOn: false } });
    expect(p).toContain("The video is not ready to share yet."); expect(p).not.toContain("Try again");
  });
});

describe("Spanish", () => {
  it("has every sheet word and the warning in Spanish", () => {
    const keys = ["share.title", "share.opt_link", "share.opt_file", "share.opt_download", "share.notice", "share.status_on", "share.status_off", "share.create", "share.create_new", "share.copy", "share.turn_off", "share.confirm_title",
      "share.confirm_body", "share.keep_on", "share.err_turnoff"];
    for (const k of keys) { expect(translate(k, "es")).not.toBe(k); expect(translate(k, "es")).not.toBe(translate(k, "en")); }
    expect(translate("share.notice", "es")).toBe("Cualquiera con este enlace puede ver este video. No puede descargarlo. Puedes desactivar el enlace cuando quieras.");
  });
});
