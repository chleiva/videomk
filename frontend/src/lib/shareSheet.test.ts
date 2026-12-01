import { describe, expect, it } from "vitest";
import { askTurnOff, choicesFor, defaultChoice, dismissFailure, finishCreate, finishTurnOff, keepOn, stageFromLoad, startCreate, startTurnOff, stageStatusKey } from "./shareSheet";
import type { LinkStage } from "./shareSheet";

const URL = "https://share.example.com/AbCdEfGhIjKlMnOpQrSt_-";
const on = { ok: true as const, state: { shared: true as const, url: URL } };
const off = { ok: true as const, state: { shared: false as const } };

describe("the three choices", () => {
  it("lists the link first (the default), then the file, then Download for the owner only", () => {
    expect(choicesFor({ linkAvailable: true, owner: true })).toEqual(["link", "file", "download"]);
    expect(choicesFor({ linkAvailable: true, owner: false })).toEqual(["link", "file"]);
    expect(defaultChoice(choicesFor({ linkAvailable: true, owner: true }))).toBe("link");
  });
  it("offers no link where the share service does not exist, and then the file is the default", () => {
    expect(choicesFor({ linkAvailable: false, owner: true })).toEqual(["file", "download"]);
    expect(defaultChoice(choicesFor({ linkAvailable: false, owner: false }))).toBe("file");
  });
});

describe("the link stages", () => {
  it("opens as on or off from what the server says, and as a failed load that offers Try again", () => {
    expect(stageFromLoad(on)).toEqual({ k: "on", url: URL });
    expect(stageFromLoad(off)).toEqual({ k: "off", wasOn: false });
    const f = stageFromLoad({ ok: false, kind: "error" });
    expect(f).toMatchObject({ k: "failed", why: "load" });
    expect(dismissFailure(f)).toEqual({ k: "off", wasOn: false });
  });
  it("creates only from off", () => {
    expect(startCreate({ k: "off", wasOn: false })).toEqual({ k: "creating" });
    for (const s of [{ k: "on", url: URL }, { k: "loading" }, { k: "creating" }] as LinkStage[]) expect(startCreate(s)).toBe(s);   // a second tap while creating, or on an existing link, changes nothing
    expect(finishCreate({ k: "creating" }, on)).toEqual({ k: "on", url: URL });
    expect(finishCreate({ k: "creating" }, { ok: false, kind: "not_ready" })).toMatchObject({ k: "failed", why: "not_ready", back: { k: "off" } });
    expect(finishCreate({ k: "creating" }, { ok: false, kind: "notice" })).toMatchObject({ k: "failed", why: "create" });
    expect(finishCreate({ k: "on", url: URL }, off)).toEqual({ k: "on", url: URL });
  });
  it("turning off asks once, with a way back, and revokes nothing until the second tap", () => {
    const a = askTurnOff({ k: "on", url: URL });
    expect(a).toEqual({ k: "confirmOff", url: URL });
    expect(keepOn(a)).toEqual({ k: "on", url: URL });
    expect(startTurnOff({ k: "on", url: URL })).toEqual({ k: "on", url: URL });   // no revoke without the confirmation
    expect(startTurnOff(a)).toEqual({ k: "turningOff", url: URL });
    expect(finishTurnOff({ k: "turningOff", url: URL }, off)).toEqual({ k: "off", wasOn: true });
  });
  it("never pretends a failed turn-off worked: the link stays shown as on", () => {
    const f = finishTurnOff({ k: "turningOff", url: URL }, { ok: false, kind: "error" });
    expect(f).toMatchObject({ k: "failed", why: "turnoff", back: { k: "on", url: URL } });
    expect(dismissFailure(f)).toEqual({ k: "on", url: URL });
  });
  it("a turned-off link offers a NEW link (wasOn), and the status words follow the stage", () => {
    expect(finishTurnOff({ k: "turningOff", url: URL }, off)).toEqual({ k: "off", wasOn: true });
    expect(stageStatusKey({ k: "on", url: URL })).toBe("share.status_on");
    expect(stageStatusKey({ k: "off", wasOn: true })).toBe("share.status_off");
    expect(stageStatusKey({ k: "loading" })).toBeNull();
  });
});
