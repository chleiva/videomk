// Wording gates for videos (the tile, the notes, the dialogs and the "Add a video" sheet were replaced in R250 by the one attached area: tests in lib/attach.test.ts and attachDock.test.tsx).
import { describe, expect, it } from "vitest";
import { translate } from "../../lib/i18n";
import { BY_AREA } from "../../i18n/catalog";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);

// the clip's processing is never described as a check, in any language of the catalogue
describe("wording gate", () => {
  it("no video upload string in any language says check, scan, verify, safe or review", () => {
    const forbidden = /\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|compru|revis|escane|segur|analiz|chequ)/i;
    const { en, es } = BY_AREA["app-create"];
    for (const [lang, cat] of [["en", en], ["es", es]] as const) {
      const keys = Object.keys(cat).filter((k) => k.startsWith("create.clip_") || k.startsWith("cx."));
      expect(keys.length, lang).toBeGreaterThan(60);
      for (const k of keys) expect(forbidden.test(cat[k]), `${lang} ${k}: ${cat[k]}`).toBe(false);
    }
  });
});

// the same rule for videos in My media (R185): every string of the media and upload areas (new or old), the sentences made for each failure, and the Add menu's limit lines
describe("wording gate: videos in My media", () => {
  const forbidden = /\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|moderat|compru|revis|escane|segur|analiz|chequ)/i;
  it("no media.* or upload.* string, in either language, says check, scan, verify, safe or review", () => {
    const { en, es } = BY_AREA["app-library"];
    for (const [lang, cat] of [["en", en], ["es", es]] as const) {
      const keys = Object.keys(cat).filter((k) => k.startsWith("media.") || k.startsWith("upload."));
      expect(keys.filter((k) => k.startsWith("media.v_")).length, lang).toBeGreaterThan(60);
      for (const k of keys) expect(forbidden.test(cat[k]), `${lang} ${k}: ${cat[k]}`).toBe(false);
    }
  });
  it("neither does any sentence made for a failure, a limit or a state (adding to My media, and a My media video in Create)", async () => {
    const { blockedWords, tileLabel, durationWords } = await import("../../lib/mediaVideos");
    const { rawFailureWords } = await import("../../lib/rawVideos");
    const { libFailureWords } = await import("../../lib/libraryClips");
    const { finishedLine, summaryLine } = await import("./PendingVideos");
    const kinds = ["type", "empty", "too_big", "too_long", "upload", "processing", "full", "storage", "adds", "paused", "plan", "rejected", "bad_request", "error"] as const;
    const libKinds = ["network", "check_failed", "too_big", "bad_request", "quota", "paused", "plan", "safety", "rejected", "error", "gone"] as const;
    for (const t of [en, es]) {
      for (const kind of kinds) for (const canUpgrade of [false, true]) { const w = rawFailureWords({ kind, retry: false, canUpgrade }, t, { maxBytes: 20_000_000_000, maxMinutes: 240, plan: "Pro", n: 10 }); expect(forbidden.test(w), `${kind}: ${w}`).toBe(false); expect(w.length).toBeGreaterThan(10); }
      for (const kind of libKinds) for (const canUpgrade of [false, true]) { const w = libFailureWords({ kind, retry: false, canUpgrade }, t); expect(forbidden.test(w), `${kind}: ${w}`).toBe(false); expect(w.length).toBeGreaterThan(10); }
      for (const reason of ["full", "storage", "plan"] as const) for (const can of [false, true]) { const w = blockedWords({ state: "blocked", reason, plan: "pro" }, t, { videos: { enabled: true, paused: false, limit_items: 10, used_items: 10, limit_bytes: 1, used_bytes: 1, can_add: false, maxFileBytes: 1, maxSeconds: 600, usedSeconds: 5 }, can_upgrade: can }, "Pro"); expect(forbidden.test(w), `${reason}: ${w}`).toBe(false); }
      for (const s of [{ active: 3, added: 0, already: 0 }, { active: 3, added: 2, already: 0 }, { active: 0, added: 5, already: 2 }, { active: 0, added: 2, already: 2 }]) expect(forbidden.test(summaryLine(s, t)) || forbidden.test(finishedLine(s, t))).toBe(false);
      expect(forbidden.test(tileLabel({ id: "v", kind: "video", added: "2026-01-01T00:00:00Z", w: 1, h: 1, bytes: 1, thumb_url: "", collections: [], duration: 154, original: true, hasAudio: true }, "en", t))).toBe(false);
      expect(forbidden.test(durationWords(154, t))).toBe(false);
    }
  });
  it("no create.lib_* string, in either language, says check, scan, verify, safe or review", () => {
    const { en: ce, es: cs } = BY_AREA["app-create"];
    for (const [lang, cat] of [["en", ce], ["es", cs]] as const) {
      const keys = Object.keys(cat).filter((k) => k.startsWith("create.lib_"));
      expect(keys.length, lang).toBeGreaterThanOrEqual(2);
      for (const k of keys) expect(forbidden.test(cat[k]), `${lang} ${k}: ${cat[k]}`).toBe(false);
    }
  });
});
