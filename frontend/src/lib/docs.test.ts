import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { parseDocCaps } from "./create";
import { parseDeckStatus, deckReducer } from "./deck";
import { afterPaste, checkDocFile, docAccept, docCheck, docProblemKey, documentsField, isDocFile, pastedFile, previewOf, shouldConvertPaste, PASTED_NAME } from "./docs";
import { attachAccept, isDeckFile, planFiles, routeFiles } from "./attachRoute";
import { parseQuote, quoteBody } from "./quote";
import i18nEn from "../i18n/app-create.en.json";
import i18nEs from "../i18n/app-create.es.json";

const deckCaps = { max_mb: 50, max_slides: 60, formats: ["pptx", "pdf"] };
const docCaps = parseDocCaps({ formats: ["docx", "txt", "md", "rtf", "pdf"], max_mb: 20, max_pages: 200, max_chars: 300000 })!;
const f = (name: string, type = "") => ({ name, type }) as File;
const now = { attached: 0, deckActive: false };

describe("R408: a text PDF with photos is NEVER the deck question", () => {
  it("the old rule: any PDF is a presentation (kept where the server offers no documents)", () => {
    expect(isDeckFile(f("trip.pdf"), deckCaps)).toBe(true);
    expect(planFiles([f("trip.pdf"), f("a.jpg", "image/jpeg")], deckCaps, now).k).toBe("ask");
  });
  it("with documents offered a PDF is read first: no dialog, the photos go in, the PDF becomes the text", () => {
    expect(isDeckFile(f("trip.pdf"), deckCaps, docCaps)).toBe(false);
    const p = planFiles([f("trip.pdf", "application/pdf"), f("a.jpg", "image/jpeg"), f("b.jpg", "image/jpeg")], deckCaps, now, docCaps);
    expect(p.k).toBe("doc");
    if (p.k === "doc") { expect(p.file.name).toBe("trip.pdf"); expect(p.media.map((m) => m.name)).toEqual(["a.jpg", "b.jpg"]); }
  });
  it("a PowerPoint is still always a presentation, with or without documents", () => {
    expect(isDeckFile(f("deck.pptx"), deckCaps, docCaps)).toBe(true);
    expect(planFiles([f("deck.pptx"), f("a.jpg", "image/jpeg")], deckCaps, now, docCaps).k).toBe("ask");
    expect(planFiles([f("deck.pptx")], deckCaps, now, docCaps).k).toBe("deck");
  });
  it("Word, text, Markdown and RTF are documents: alone or with photos, even with a presentation in place the answer is one calm line", () => {
    for (const n of ["story.docx", "story.TXT", "story.md", "story.rtf"]) expect(planFiles([f(n)], deckCaps, now, docCaps).k).toBe("doc");
    expect(planFiles([f("story.txt")], deckCaps, { attached: 3, deckActive: false }, docCaps).k).toBe("doc");
    expect(planFiles([f("story.txt")], deckCaps, { attached: 0, deckActive: true }, docCaps).k).toBe("doc_blocked_by_deck");
    expect(planFiles([f("story.txt")], deckCaps, { attached: 0, deckActive: false, docActive: true }, docCaps)).toMatchObject({ k: "doc", replaced: true });
  });
  it("the last document wins; the old formats get the calm line through the document slot", () => {
    expect(routeFiles([f("a.txt"), f("b.docx")], deckCaps, docCaps).docs.map((x) => x.name)).toEqual(["a.txt", "b.docx"]);
    expect(isDocFile(f("old.doc"), docCaps)).toBe(true);
    expect(checkDocFile({ name: "old.doc", size: 10 }, docCaps)).toEqual({ ok: false, problem: "unsupported" });
    expect(docProblemKey("unsupported")).toBe("deck.doc.err.unsupported");
  });
  it("media alone and no documents on offer: exactly as before", () => {
    expect(planFiles([f("a.jpg", "image/jpeg")], deckCaps, now, docCaps)).toMatchObject({ k: "media" });
    expect(planFiles([f("story.txt")], deckCaps, now).k).toBe("media");   // an old server: the file is handled as it always was
  });
  it("the one attach control accepts the document types the server lists", () => {
    const a = attachAccept(true, deckCaps, docCaps);
    for (const x of [".docx", ".txt", ".md", ".rtf", ".pdf", ".pptx", "image/*", "video/*"]) expect(a).toContain(x);
    expect(attachAccept(true, deckCaps)).not.toContain(".docx");
    expect(docAccept(undefined)).toEqual([]);
  });
});

describe("local checks", () => {
  it("size, empty and type", () => {
    expect(checkDocFile({ name: "a.txt", size: 100 }, docCaps)).toEqual({ ok: true, format: "txt" });
    expect(checkDocFile({ name: "a.txt", size: 0 }, docCaps)).toEqual({ ok: false, problem: "empty" });
    expect(checkDocFile({ name: "a.txt", size: 21 * 1024 * 1024 }, docCaps)).toEqual({ ok: false, problem: "too_large" });
    expect(checkDocFile({ name: "a.pdf", size: 30 * 1024 * 1024 }, docCaps)).toEqual({ ok: true, format: "pdf" });   // a PDF may still be a presentation: the server limits it
    expect(checkDocFile({ name: "noext", size: 5, type: "text/plain" }, docCaps)).toEqual({ ok: true, format: "txt" });
    expect(docCheck({ name: "a.md", size: 5 }, { formats: docCaps.formats, max_mb: 50, max_slides: 200 })).toEqual({ ok: true, format: "md" });
  });
  it("every error code of the converter has a sentence in both languages", () => {
    const codes = ["doc_too_large", "doc_no_text", "doc_empty", "doc_encrypted", "doc_macro", "doc_unsafe", "doc_corrupt", "doc_unsupported", "poll_timeout", "upload_failed", "network"];
    for (const c of codes) { const k = docProblemKey(c); expect((i18nEn as any)[k] ?? (i18nEn as any)[k], k).toBeTruthy(); expect((i18nEs as any)[k], k).toBeTruthy(); }
  });
  it("every new key exists in both languages", () => {
    const keys = Object.keys(i18nEn).filter((k) => k.startsWith("deck.doc."));
    expect(keys.length).toBeGreaterThan(25);
    for (const k of keys) { expect((i18nEs as any)[k], k).toBeTruthy(); }
  });
});

describe("paste becomes an attached text (R407)", () => {
  it("converts only a long plain paste, only when documents are on offer", () => {
    const long = "word ".repeat(1200);   // 6,000 characters
    expect(shouldConvertPaste(long, 5000, true)).toBe(true);
    expect(shouldConvertPaste(long, 5000, false)).toBe(false);
    expect(shouldConvertPaste("a short note ".repeat(20), 5000, true)).toBe(false);
    expect(shouldConvertPaste("x".repeat(4848), 4000, true)).toBe(true);        // the owner's wife: 4,848 characters
    expect(shouldConvertPaste(" ".repeat(9000) + "hi", 5000, true)).toBe(false);   // blanks do not count
  });
  it("the text becomes a UTF-8 .txt and the box keeps the person's own words", async () => {
    const file = pastedFile("Él dijo: «hola».");
    expect(file.name).toBe(PASTED_NAME);
    expect(file.type).toBe("text/plain");
    expect(await file.text()).toBe("Él dijo: «hola».");
    expect(afterPaste("Make it funny. PASTE Thanks", 15, 20)).toBe("Make it funny.  Thanks");
    expect(afterPaste("abc", 3, 3)).toBe("abc");
  });
  it("the preview is a short, word-cut start", () => {
    expect(previewOf("  one   two\nthree ")).toBe("one two three");
    const p = previewOf("lorem ipsum ".repeat(100), 50);
    expect(p.length).toBeLessThanOrEqual(51);
    expect(p.endsWith("…")).toBe(true);
  });
  it("the typed field carries the id, the reference role and the mode", () => {
    expect(documentsField(null, "auto")).toEqual({});
    expect(documentsField({ id: "d".repeat(16) }, "verbatim")).toEqual({ documents: [{ id: "d".repeat(16), role: "reference", mode: "verbatim" }] });
    expect(quoteBody({ minutes: 1, resolution: "1080p", prompt: "tell it", media: [], library: [], clips: [], declaredPhotos: 0, declaredVideos: [], documents: [{ id: "d".repeat(16), role: "reference", mode: "auto" }] }))
      .toMatchObject({ documents: [{ id: "d".repeat(16), role: "reference", mode: "auto" }], prompt: "tell it" });
  });
  it("the Composer converts a paste through the ONE threshold of the server, never a number of its own", () => {
    const src = readFileSync(new URL("../components/app/Composer.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/shouldConvertPaste\(text, c\.paste_to_file \?\? DEFAULT_PASTE_TO_FILE, !!docCaps\)/);
    expect(src).toMatch(/onPaste=\{onPasteText\}/);
    expect(src).not.toMatch(/maxLength=\{1500\}|maxLength: 1500/);
  });
});

describe("status and quote of a document", () => {
  it("a ready document has no slides but its facts; an old deck is as before", () => {
    const d = parseDeckStatus({ status: "ready", slides: 0, kind: "document", doc: { role_suggested: "reference", pages: 6, words: 2100, chars: 12000, has_text: true, can_deck: false, credits: 0 } });
    expect(d).toMatchObject({ status: "ready", slides: 0, kind: "document", doc: { pages: 6, words: 2100, credits: 0, role_suggested: "reference" } });
    expect(parseDeckStatus({ status: "ready", slides: 10, suggested_minutes: 3, suggested_credits: 30 })).toMatchObject({ status: "ready", slides: 10 });
    expect((parseDeckStatus({ status: "ready", slides: 10, suggested_minutes: 3, suggested_credits: 30 }) as any).doc).toBeUndefined();
    expect(parseDeckStatus({ status: "ready", slides: 0 }).status).toBe("processing");   // nothing usable: keep waiting, never a ready card with nothing in it
    expect(parseDeckStatus({ status: "failed", code: "doc_macro" })).toMatchObject({ status: "failed", code: "doc_macro" });
  });
  it("a prepared PDF moves to the presentation slot without a second upload", () => {
    const s = deckReducer({ k: "idle" }, { t: "adopt", id: "a".repeat(16), name: "x.pdf", info: { slides: 12, suggested_minutes: 3, suggested_credits: 30, kind: "deck" } });
    expect(s).toMatchObject({ k: "ready", id: "a".repeat(16), name: "x.pdf", slides: 12 });
  });
  it("the quote carries what the server decided", () => {
    const q = parseQuote({ credits: 40, documents: [{ id: "d".repeat(16), role: "reference", mode: "verbatim", pages: 100, words: 40000, credits: 9, role_source: "signals" }] });
    expect(q?.documents).toEqual([{ id: "d".repeat(16), role: "reference", mode: "verbatim", pages: 100, words: 40000, credits: 9 }]);
    expect(parseQuote({ credits: 40 })?.documents).toBeUndefined();
  });
  it("the document caps are read only when complete", () => {
    expect(parseDocCaps(undefined)).toBeUndefined();
    expect(parseDocCaps({ formats: ["exe"], max_mb: 20, max_pages: 200 })).toBeUndefined();
    expect(docCaps).toMatchObject({ max_mb: 20, max_pages: 200, max_chars: 300000 });
  });
});
