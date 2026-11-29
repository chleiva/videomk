// The clip tile, the notes under the strip and the "Add a video" dialog, drawn for each state (static markup; the browser run is in docs/VIDEO_UPLOAD_WEB_2026-11-28.md).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import ClipSheet from "./ClipSheet";
import { ClipNotes, ClipTile, tileState } from "./ClipTile";
import { parseVideoUploadCaps } from "../../lib/videoClips";
import type { ClipItem } from "../../lib/videoClips";
import { translate } from "../../lib/i18n";
import { BY_AREA } from "../../i18n/catalog";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const caps = parseVideoUploadCaps({ enabled: true, available: true, clips_per_video: 2, max_bytes: 25 * 1024 * 1024, used_seconds: 5, formats: ["video/mp4", "video/quicktime", "video/webm"], api_url: "https://v.test/prod" })!;
const base: ClipItem = { key: "c1", name: "a.mp4", state: "ready", pct: 100, useAudio: true, bytes: 1, slow: false, poster: "blob:x", aspect: 16 / 9, clip: { id: "c1", status: "ready", ready: true, useAudio: true, duration: 5, audioUsed: true, aspect: 16 / 9 } };
const tile = (o: Partial<ClipItem>, t = en) => html(<ClipTile item={{ ...base, ...o }} t={t} onRemove={() => {}} />);
const notes = (items: Partial<ClipItem>[], t = en) => html(<ClipNotes items={items.map((o) => ({ ...base, ...o }))} t={t} onRetry={() => {}} onRemove={() => {}} />);

describe("clip tile", () => {
  it("ready: poster, play badge, the 5 s chip and the sound badge, with words for a screen reader and a remove button", () => {
    const m = tile({});
    expect(m).toContain("clip-play"); expect(m).toContain(">5 s<"); expect(m).toContain("clip-snd"); expect(m).toContain('aria-label="Remove video"'); expect(m).toContain("Video, Ready, 5 s, Sound on");
    expect(m).toContain("--clip-a:1.777"); expect(m).toContain('<img src="blob:x" alt=""');
  });
  it("a portrait clip is narrower than a landscape one (its own shape), the shape is clamped", () => {
    expect(tile({ aspect: 9 / 16 })).toContain("--clip-a:0.6"); expect(tile({ aspect: 5 })).toContain("--clip-a:2");
  });
  it("uploading shows the real percentage and a bar; preparing shows a shimmer, never a number; neither has the play badge", () => {
    const up = tile({ state: "uploading", pct: 42, clip: undefined });
    expect(up).toContain("42%"); expect(up).toContain("clip-bar"); expect(up).not.toContain("clip-play"); expect(up).toContain("Uploading 42%");
    const ck = tile({ state: "analysing", clip: undefined });
    expect(ck).toContain("clip-shimmer"); expect(ck).not.toContain("spinner"); expect(ck).toContain("Preparing your video");
    expect(tile({ state: "queued", clip: undefined })).toContain("Waiting its turn");
  });
  it("a failed clip is marked and spoken; no sound badge when the sound was not used", () => {
    expect(tile({ state: "failed", failure: { kind: "network", retry: true }, clip: undefined })).toContain("attach-bad");
    expect(tile({ clip: { ...base.clip!, audioUsed: false } })).not.toContain("clip-snd");
    expect(tileState({ ...base, state: "rejected" }, en)).toBe("A video could not be added");
  });
  it("Spanish words", () => { expect(tile({}, es)).toContain("Quitar video"); expect(tile({ state: "analysing" }, es)).toContain("Preparando tu video"); });
});

describe("notes under the strip", () => {
  it("nothing to say, nothing shown", () => expect(notes([{}])).toBe(""));
  it("while preparing: one calm line; several clips say how many; when slow: only the hint, in the calm style (no error colours)", () => {
    expect(notes([{ state: "analysing" }])).toContain("Preparing your clip…");
    expect(notes([{ state: "analysing" }, { state: "analysing", key: "c2" }, { state: "ready", key: "c3" }])).toContain("Preparing 2 clips…");
    expect(notes([{ state: "uploading", pct: 40, clip: undefined }, { state: "queued", key: "c2", clip: undefined }])).toContain("Uploading 2 clips…");
    expect(notes([{ state: "uploading", pct: 40, clip: undefined }])).toContain("Uploading 40%");
    expect(notes([{ state: "queued", clip: undefined }])).toContain("Waiting…");
    const slow = notes([{ state: "analysing", slow: true }]);
    expect(slow).toContain("Still preparing. This clip is taking a little longer."); expect(slow).toContain("clip-calm"); expect(slow).not.toContain("clip-bad"); expect(slow).not.toContain("Preparing your clip…"); expect(slow).not.toContain("warning");
    expect(notes([{ state: "analysing", slow: true }, { state: "analysing", slow: true, key: "c2" }])).toContain("These clips are taking a little longer.");
  });
  it("network failure: our sentence, Try again and Remove; the server's sentence is used when it sends one", () => {
    const m = notes([{ state: "failed", failure: { kind: "network", retry: true }, clip: undefined }]);
    expect(m).toContain("The upload stopped. Make sure you are online and try again."); expect(m).toContain("Try again"); expect(m).toContain("Remove video");
    expect(notes([{ state: "failed", failure: { kind: "plan", retry: false, message: "Video clips are part of Pro." }, clip: undefined }])).toContain("Video clips are part of Pro.");
  });
  it("rejected: generic wording, no Try again, a Help link, never a reason", () => {
    const m = notes([{ state: "rejected", failure: { kind: "rejected", retry: false }, clip: undefined }]);
    expect(m).toContain("We couldn&#x27;t use this clip. Try a different one."); expect(m).not.toContain("Try again"); expect(m).toContain("/support/");
  });
  it("ready clip facts: first 5 seconds used; sound could not be used", () => {
    const m = notes([{ clip: { ...base.clip!, trimmed: true, audioUsed: false, audioState: "unscreened" } }]);
    expect(m).toContain("First 5 seconds used"); expect(m).toContain("We used your video without its sound.");
  });
});

const file = (name: string, type: string, size = 5_000_000) => new File([new Uint8Array(8)], name, { type, lastModified: 0 }) as File & { size: number };
const sheet = (f: File | File[], t = en) => html(<ClipSheet files={Array.isArray(f) ? f : [f]} caps={caps} t={t} onCancel={() => {}} onChooseAnother={() => {}} onAdd={() => {}} onDone={() => {}} />);

describe("Add a video dialog", () => {
  it("asks the sound question with no default, explains transcription, shows the notice and the privacy line; Add is not ready yet", () => {
    const m = sheet(file("a.mp4", "video/mp4"));
    expect(m).toContain("Only the first 5 seconds of a video are used."); expect(m).toContain("Use this video’s own sound?");
    expect(m).toContain("Yes, use its sound"); expect(m).toContain("No, silent"); expect(m).not.toContain("checked");
    expect(m).toContain("We keep a small 5-second copy of your video"); expect(m).toContain("Each clip appears where your story talks about it."); expect(m).toContain('aria-disabled="true"'); expect(m).toContain(">Add video<");
    expect(m).not.toContain("turn the words into text");   // the helper appears once Yes is chosen
  });
  it("several videos: one dialog, one sound question for all, a row each; files that cannot be used are left out and said", () => {
    const m = sheet([file("a.mp4", "video/mp4"), file("b.mov", "video/quicktime"), file("c.png", "image/png")]);
    expect(m).toContain("Add 2 videos"); expect(m).toContain(">Add 2 videos<"); expect(m).toContain("Use these videos’ own sound?"); expect(m).toContain("a.mp4"); expect(m).toContain("b.mov"); expect(m).not.toContain(">c.png<");
    expect(m).toContain("One file can’t be used and was left out."); expect((m.match(/Yes, use its sound/g) ?? []).length).toBe(1);
  });
  it("a file that is not a video we can use is blocked with one clear line and a way out", () => {
    const m = sheet(file("a.png", "image/png"));
    expect(m).toContain("That file is not a video we can use."); expect(m).toContain("Choose another video"); expect(m).not.toContain("clip-q");
  });
  it("Spanish", () => { const m = sheet(file("a.mp4", "video/mp4"), es); expect(m).toContain("Solo se usan los primeros 5 segundos"); expect(m).toContain("Sí, usar su sonido"); expect(m).toContain("No, en silencio"); });
});

// the clip's processing is never described as a check, in any language of the catalogue
describe("wording gate", () => {
  it("no video upload string in any language says check, scan, verify, safe or review", () => {
    const forbidden = /\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|compru|revis|escane|segur|analiz|chequ)/i;
    const { en, es } = BY_AREA["app-create"];
    for (const [lang, cat] of [["en", en], ["es", es]] as const) {
      const keys = Object.keys(cat).filter((k) => k.startsWith("create.clip_") || k === "create.add_video" || k === "create.record_video" || k === "create.recent_clips");
      expect(keys.length, lang).toBeGreaterThan(50);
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
      expect(keys.length, lang).toBeGreaterThanOrEqual(19);
      for (const k of keys) expect(forbidden.test(cat[k]), `${lang} ${k}: ${cat[k]}`).toBe(false);
    }
  });
});
