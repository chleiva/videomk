// R283 Auto length on the web: when Auto is offered and chosen, the quote request and answer, the label, the fallback for a server without the flag, a preset chosen by hand.
import { describe, expect, it } from "vitest";
import { autoLengthLabel, autoMinutes, autoNoteKey, autoOffered, autoPill, autoSelected } from "./autoLength";
import { parseAuto, parseQuote, quoteBody, quoteKey, quoteReduce, quoteStart } from "./quote";
import { FALLBACK_CAPS, parseCapabilities } from "./create";
import { translate } from "./i18n";

const answer = (auto: Record<string, unknown> | null, o: Record<string, unknown> = {}) => ({ credits: 3, minutes: 2, ...(auto ? { auto } : {}), ...o });
const A2 = { minutes: 2, seconds: 120, reason: "media", capped_by: null, asked_seconds: null };
const input = { minutes: 3, resolution: "1080p", media: ["a"], library: [], clips: [], declaredPhotos: 0, declaredVideos: [] };
const caps = (auto?: boolean) => ({ lengths: { min_minutes: 0.25, max_minutes: 12, presets: [0.5, 1, 2], ...(auto === undefined ? {} : { auto }) } });

describe("when Auto is offered", () => {
  it("only where the server says so and there is a quote", () => {
    expect(autoOffered(caps(true), true)).toBe(true);
    expect(autoOffered(caps(false), true)).toBe(false);   // the knob is off
    expect(autoOffered(caps(), true)).toBe(false);        // an older server has no field: Auto is hidden
    expect(autoOffered(caps(true), false)).toBe(false);   // no quote, no number
    expect(autoOffered(FALLBACK_CAPS, true)).toBe(false);
  });
  it("the capabilities answer keeps the flag", () => {
    const b = { aspects: [{ id: "16:9", label: "L", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1, 2], auto: true } };
    expect(parseCapabilities(b)!.lengths.auto).toBe(true);
    expect(parseCapabilities({ ...b, lengths: { ...b.lengths, auto: undefined } })!.lengths.auto).toBeUndefined();
  });
});

describe("what is chosen", () => {
  it("Auto is the default with something attached, the preset stays with nothing attached", () => {
    expect(autoSelected(true, null, 3)).toBe(true);
    expect(autoSelected(true, null, 0)).toBe(false);
  });
  it("a choice made by hand always wins, and a preset still works", () => {
    expect(autoSelected(true, false, 5)).toBe(false);   // a preset picked: stays a preset whatever is attached
    expect(autoSelected(true, true, 0)).toBe(true);     // Auto picked with nothing attached
    expect(autoSelected(false, true, 5)).toBe(false);   // not offered: never
    expect(autoSelected(false, null, 5)).toBe(false);
  });
});

describe("the request and the answer", () => {
  it("asks for target_minutes auto with the request text, and a preset sends its number as before", () => {
    expect(quoteBody({ ...input, auto: true, prompt: "  a 2 minute video of Paris " })).toEqual({ target_minutes: "auto", resolution: "1080p", prompt: "a 2 minute video of Paris", media: ["a"] });
    expect(quoteBody({ ...input, auto: true, prompt: "   " })).toEqual({ target_minutes: "auto", resolution: "1080p", media: ["a"] });
    expect(quoteBody({ ...input, auto: false, prompt: "ignored" })).toEqual({ target_minutes: 3, resolution: "1080p", media: ["a"] });
    expect(quoteBody(input)).toEqual({ target_minutes: 3, resolution: "1080p", media: ["a"] });
  });
  it("another request text is another quote (the ask can name a length)", () => {
    expect(quoteKey(quoteBody({ ...input, auto: true, prompt: "a" }))).not.toBe(quoteKey(quoteBody({ ...input, auto: true, prompt: "b" })));
  });
  it("reads the server's number and why, and a quote for a preset has none", () => {
    expect(parseQuote(answer(A2))!.auto).toEqual({ minutes: 2, seconds: 120, reason: "media", cappedBy: null, askedSeconds: null });
    expect(parseQuote(answer({ ...A2, minutes: 1.5, seconds: 90, reason: "asked", asked_seconds: 90 }))!.auto).toMatchObject({ reason: "asked", askedSeconds: 90 });
    expect(parseQuote(answer(null))!.auto).toBeNull();
    expect(parseAuto({ minutes: 0 })).toBeNull(); expect(parseAuto(null)).toBeNull(); expect(parseAuto({ minutes: "2" })).toBeNull();
  });
  it("the label follows the quote: plain Auto first, about N once it is in, the new number when it changes, the last good one while a new one is on its way", () => {
    let s = quoteReduce(quoteStart, { type: "ask", key: "k1" });
    expect(autoPill(true, s.quote)).toEqual({ key: "create.length_auto" });
    s = quoteReduce(s, { type: "ok", key: "k1", quote: parseQuote(answer(A2))! });
    expect(autoPill(true, s.quote)).toEqual({ key: "create.length_auto_about", minutes: 2 });
    s = quoteReduce(s, { type: "ask", key: "k2" });   // a photo was added: a new quote is asked for, the last number stays
    expect(autoPill(true, s.quote)).toEqual({ key: "create.length_auto_about", minutes: 2 });
    s = quoteReduce(s, { type: "ok", key: "k2", quote: parseQuote(answer({ ...A2, minutes: 3, seconds: 180 }))! });
    expect(autoPill(true, s.quote)).toEqual({ key: "create.length_auto_about", minutes: 3 });
    expect(autoPill(false, s.quote)).toBeNull();
  });
  it("the page works with Auto's number, or the form's own length when Auto is not chosen or not answered yet", () => {
    const q = parseQuote(answer(A2))!;
    expect(autoMinutes(true, q, 5)).toBe(2);
    expect(autoMinutes(false, q, 5)).toBe(5);
    expect(autoMinutes(true, null, 5)).toBe(5);
    expect(autoMinutes(true, parseQuote(answer(null))!, 5)).toBe(5);
  });
});

describe("how Auto names a length", () => {
  it("seconds under a minute, whole minutes, and minutes and seconds between", () => {
    expect([0.5, 0.75, 1, 1.25, 1.5, 2.25, 12].map(autoLengthLabel)).toEqual(["30 s", "45 s", "1 min", "1:15 min", "1:30 min", "2:15 min", "12 min"]);
  });
});

describe("the line under the pills", () => {
  it("says what Auto does, or the one thing that held it back", () => {
    expect(autoNoteKey(null)).toEqual({ key: "create.length_auto_note", withLength: false });
    expect(autoNoteKey(parseAuto(A2))).toEqual({ key: "create.length_auto_note", withLength: false });
    expect(autoNoteKey(parseAuto({ ...A2, reason: "asked", asked_seconds: 90 }))).toEqual({ key: "create.length_auto_asked", withLength: true });
    expect(autoNoteKey(parseAuto({ ...A2, capped_by: "balance" }))).toEqual({ key: "create.length_auto_balance", withLength: false });
    expect(autoNoteKey(parseAuto({ ...A2, capped_by: "plan" }))).toEqual({ key: "create.length_auto_plan", withLength: true });
  });
  it("the words exist in English and Spanish, plain, with no dashes as punctuation", () => {
    for (const k of ["create.length_auto", "create.length_auto_about", "create.length_auto_menu", "create.length_auto_note", "create.length_auto_asked", "create.length_auto_plan", "create.length_auto_balance"]) {
      for (const lang of ["en", "es"] as const) {
        const s = translate(k, lang, { length: "2 min" });
        expect(s).not.toBe(k); expect(s).not.toMatch(/ [-–—] |[–—]/);
      }
    }
    expect(translate("create.length_auto_note", "en")).toBe("VideoMK picks the length that fits your photos and videos.");
    expect(translate("create.length_auto_about", "en", { length: "2 min" })).toBe("Auto · about 2 min");
    expect(translate("create.length_auto_about", "es", { length: "2 min" })).toBe("Auto · unos 2 min");
  });
});
