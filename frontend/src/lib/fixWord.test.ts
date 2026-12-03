import { describe, expect, it } from "vitest";
import { translate } from "./i18n";
import { canPreview, parsePreview, parseSpellings, placesLine, sameWord, validateTerm } from "./fixWord";
import { normalizeItem } from "./videos";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);

describe("the typed words (the server decides; this saves a round trip)", () => {
  it("accepts names in any language and refuses markup, escapes and length", () => {
    for (const ok of ["Mattia", "Matías", "Jean-Luc", "O'Brien", "St. John", "Zoë 2", "Ana María"]) expect(validateTerm(ok)).toBeNull();
    expect(validateTerm("")).toBe("fix.err_empty");
    expect(validateTerm("   ")).toBe("fix.err_empty");
    for (const bad of ["<b>x</b>", "Mat%{x}", "a:b", "a\\b", "a/b", "a;b", "\"x\"", "123", "a_b", "http", "a..b", "a&b"]) expect(validateTerm(bad)).toBe("fix.err_chars");
    expect(validateTerm("a".repeat(41))).toBe("fix.err_long");
  });
  it("needs two different words; accents and capitals do not make a difference when finding", () => {
    expect(canPreview("Matías", "Mattia")).toBe(true);
    expect(canPreview("Matías", "Matías")).toBe(false);
    expect(canPreview("", "Mattia")).toBe(false);
    expect(sameWord("Matías", "MATIAS")).toBe(true);
    expect(sameWord("Matías", "Mattia")).toBe(false);
  });
});

describe("the preview", () => {
  const body = { rev: 3, fix_word: { wrong: "Matías", right: "Mattia", kind: "recording", total: 12, places: { captions: 9, board: 2, titles: 1 }, free: true, free_left: 2, free_per_video: 3, warnings: ["dub_not_changed"] }, edit_quote: { credits: 0, token: null } };
  it("reads the server's counts, price and notes", () => {
    const p = parsePreview(body)!;
    expect(p).toMatchObject({ rev: 3, total: 12, free: true, freeLeft: 2, credits: 0, token: null, audioKept: true, warnings: ["dub_not_changed"] });
    expect(parsePreview({})).toBeNull();
    expect(parsePreview({ fix_word: { total: 4, free: false }, edit_quote: { credits: 1, token: "q1.x" } })).toMatchObject({ free: false, credits: 1, token: "q1.x", audioKept: false });
  });
  it("says how many places change before the person confirms, in both languages", () => {
    const p = parsePreview(body)!;
    expect(placesLine(p.total, p.places, en)).toBe("12 places will change: 9 in captions, 2 in board text, 1 in titles");
    expect(placesLine(1, { captions: 1 }, en)).toBe("1 place will change: 1 in captions");
    expect(placesLine(p.total, p.places, es)).toBe("12 sitios van a cambiar: 9 en subtítulos, 2 en el texto de la pizarra, 1 en títulos");
  });
});

describe("the list and the saved spellings", () => {
  it("offers the fix only where the server says so", () => {
    expect(normalizeItem({ video_id: "a", status: "COMPLETE", can_fix_word: true })!.can_fix_word).toBe(true);
    expect(normalizeItem({ video_id: "a", status: "COMPLETE" })!.can_fix_word).toBeUndefined();
  });
  it("reads the spellings the person asked us to remember", () => {
    expect(parseSpellings({ spellings: [{ wrong: "Matías", right: "Mattia" }, { wrong: 1 }, null] })).toEqual([{ wrong: "Matías", right: "Mattia" }]);
    expect(parseSpellings({})).toEqual([]);
  });
});
