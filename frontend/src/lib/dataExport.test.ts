import { describe, expect, it } from "vitest";
import { exportFileName, mapExportAnswer } from "./dataExport";
import { EN, ES } from "../i18n/catalog";

describe("download my data", () => {
  it("a 200 with a document becomes a pretty JSON file and lists what was cut", () => {
    const r = mapExportAnswer(200, { format: "videomk-data-export-1", videos: [], truncated: ["videos"] });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(JSON.parse(r.json).format).toBe("videomk-data-export-1");
      expect(r.truncated).toEqual(["videos"]);
      expect(r.json).toContain("\n  ");
    }
    const plain = mapExportAnswer(200, { format: "x" });
    expect(plain.ok && plain.truncated).toEqual([]);
  });
  it("maps the failures to the messages the page shows", () => {
    expect(mapExportAnswer(429, { message: "x" })).toEqual({ ok: false, kind: "limit" });
    expect(mapExportAnswer(401, {})).toEqual({ ok: false, kind: "auth" });
    expect(mapExportAnswer(403, {})).toEqual({ ok: false, kind: "auth" });
    expect(mapExportAnswer(500, {})).toEqual({ ok: false, kind: "error" });
    expect(mapExportAnswer(200, null)).toEqual({ ok: false, kind: "error" });
  });
  it("the file name has a date and no personal data", () => {
    expect(exportFileName(new Date("2026-12-01T10:00:00Z"))).toBe("videomk-my-data-2026-12-01.json");
  });
  it("the page texts exist in both languages", () => {
    for (const k of ["settings.export", "settings.export_hint", "settings.export_done", "settings.export_partial", "settings.export_limit", "settings.export_error", "settings.export_signin"]) {
      expect(EN[k], k).toBeTruthy();
      expect(ES[k], k).toBeTruthy();
    }
  });
});
