import { describe, expect, it } from "vitest";
import { draftPatch, initialChoice, languageTarget, parseDraft, parseReuse, remakeHref, reuseLines, reuseOutcome, shapeTarget } from "./makeAnother";
import { translate } from "./i18n";
const tFor = (loc: "en" | "es") => (k: string, v?: Record<string, string | number>) => translate(k, loc, v);

// the server's own answers (backend/tests/test_video_reuse.py: test_the_quote_of_a_finished_video, test_the_draft_carries_the_brief_of_the_first_video)
const OFFER = { reuse: { video_id: "v1", seconds: 46, resolution: "1080p",
  shape: { available: true, credits: 4, from: "16:9", options: [{ id: "9:16", label: "Vertical" }, { id: "1:1", label: "Square" }, { id: "4:5", label: "Portrait" }], minutes: 1 },
  language: { available: true, credits: 8, from: "en", options: [{ id: "es", label: "Español" }, { id: "fr", label: "Français" }, { id: "de", label: "Deutsch" }], minutes: 1 },
  balance: 120, unlimited: false } };
const DRAFT = { video_id: "v1", status: "COMPLETE", prompt: "The Apollo 11 mission in one minute",
  options: { target_minutes: 1, aspect: "16:9", platform: "youtube", language: "en", voice: "en-amy", pace: "slower", music_mood: "calm", captions: false, theme: "midnight", look: "real", backdrop: { id: "forest" } },
  library_items: [{ id: "a".repeat(16), kind: "photo", thumb_url: "https://x/t.jpg" }, { id: "b".repeat(16), kind: "video", duration: 12.5, has_audio: true, thumb_url: "https://x/v.jpg" }],
  library_picks: {}, clips: [], phone_photos: 2, gone: 1, total: 5, complete: false };

describe("the reuse offer (W3.2)", () => {
  it("reads the server's offer", () => {
    const o = parseReuse(OFFER)!;
    expect(o.shape).toEqual({ available: true, credits: 4, from: "16:9", options: OFFER.reuse.shape.options, minutes: 1 });
    expect(o.language.available && o.language.options.map((x) => x.id)).toEqual(["es", "fr", "de"]);
    expect(o.balance).toBe(120);
  });
  it("is null when nothing can be reused, the knob is off or the answer is odd: the chips stay the shortcut", () => {
    expect(parseReuse({ reuse: null, reason: "off" })).toBeNull();
    expect(parseReuse({})).toBeNull();
    expect(parseReuse({ reuse: { ...OFFER.reuse, shape: { available: false, reason: "characters" }, language: { available: false, reason: "characters" } } })).toBeNull();
    expect(parseReuse({ reuse: { ...OFFER.reuse, shape: { available: true, credits: 0, options: [{ id: "9:16" }] } } })!.shape.available).toBe(false);   // never a free reuse by accident
  });
  it("offers a Short for a wide video and a landscape version for a tall one", () => {
    expect(shapeTarget("16:9")).toEqual({ aspect: "9:16", labelKey: "watch.another_short" });
    expect(shapeTarget("1:1").aspect).toBe("9:16");
    expect(shapeTarget("9:16")).toEqual({ aspect: "16:9", labelKey: "watch.another_wide" });
    expect(shapeTarget(null).aspect).toBe("9:16");
  });
  it("the language chip: the other of English and Spanish, or the first language offered", () => {
    const o = parseReuse(OFFER)!;
    expect(languageTarget("en", o)).toBe("es");
    expect(languageTarget("es", o)).toBe("es");   // the video is English already: Spanish is what is offered
    expect(languageTarget("es", null)).toBe("en");
    expect(languageTarget("en", null)).toBe("es");
  });
  it("the sheet starts on the chip's choice when it is offered", () => {
    const o = parseReuse(OFFER)!;
    expect(initialChoice(o.shape, "9:16")).toBe("9:16");
    expect(initialChoice(o.shape, "16:9")).toBe("9:16");
    expect(initialChoice({ available: false, reason: "x" }, "9:16")).toBeNull();
  });
  it("one quiet line per offer, in both languages", () => {
    const o = parseReuse(OFFER)!;
    expect(reuseLines(o, tFor("en"), { shape: "Short", language: "Spanish" })).toEqual(["Short: same pictures and script · 4 credits", "Spanish: same pictures, new voice · 8 credits"]);
    expect(reuseLines(o, tFor("es"), { shape: "Short", language: "Español" })).toEqual(["Short: mismas imágenes y guion · 4 créditos", "Español: mismas imágenes, nueva voz · 8 créditos"]);
    expect(reuseLines(null, tFor("en"), { shape: "", language: "" })).toEqual([]);
  });
  it("what starting a reuse answered", () => {
    expect(reuseOutcome(202, { video_id: "new" })).toEqual({ ok: true, videoId: "new" });
    expect(reuseOutcome(409, { code: "price_changed", credits: 5 })).toMatchObject({ ok: false, kind: "price", credits: 5 });
    expect(reuseOutcome(409, { code: "reuse_unavailable" })).toMatchObject({ ok: false, kind: "gone" });
    expect(reuseOutcome(402, { message: "This video needs 8 credits and you have 3." })).toMatchObject({ ok: false, kind: "credits" });
    expect(reuseOutcome(500, {})).toMatchObject({ ok: false, kind: "error" });
  });
});

describe("the shortcut (W2.3): Create filled in from the video", () => {
  it("links carry the video and the one change only (Create reads the rest itself)", () => {
    expect(remakeHref("v1", { aspect: "9:16", minutes: 0.5 })).toBe("/new?from=v1&aspect=9%3A16&minutes=0.5");
    expect(remakeHref("v1", { language: "es" })).toBe("/new?from=v1&language=es");
    expect(remakeHref("v1")).toBe("/new?from=v1");
  });
  it("the draft becomes Create's state with the chip's change on top", () => {
    const d = parseDraft(DRAFT)!;
    expect(d.items).toEqual([{ id: "a".repeat(16), thumb_url: "https://x/t.jpg", kind: "photo" }, { id: "b".repeat(16), thumb_url: "https://x/v.jpg", kind: "video", duration: 12.5, hasAudio: true }]);
    expect(d.phonePhotos + d.gone).toBe(3);
    const p = draftPatch(d, { aspect: "9:16", minutes: 0.5 });
    expect(p.form).toEqual({ aspect: "9:16", platform: "youtube", language: "en", minutes: 0.5, captions: false, look: "midnight", pick: { look: "real", cast: "auto", extras: [] } });
    expect(p.extra).toEqual({ voice: "en-amy", mood: "calm", pace: "slower" });
    expect(p.backdrop).toEqual({ id: "forest" });
  });
  it("another language drops the voice of the first language, keeps everything else", () => {
    const p = draftPatch(parseDraft(DRAFT)!, { language: "es" });
    expect(p.form.language).toBe("es");
    expect(p.extra.voice).toBeUndefined();
    expect(p.extra.pace).toBe("slower");
  });
  it("an odd draft is ignored (Create opens as it always did)", () => {
    expect(parseDraft(null)).toBeNull();
    expect(parseDraft({ options: {} })).toBeNull();
    expect(draftPatch(parseDraft({ prompt: "x", options: { aspect: 3, music: "off" } })!, {})).toEqual({ form: {}, extra: { music: "off" }, backdrop: null });
  });
});
