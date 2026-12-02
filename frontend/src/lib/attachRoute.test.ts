import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { EN as en, ES as es } from "../i18n/catalog";
import { attachAccept, isDeckFile, planFiles, routeFiles } from "./attachRoute";

const caps = { max_mb: 50, max_slides: 60, formats: ["pptx", "pdf"] };
const PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation";
const f = (name: string, type = "") => new File(["x"], name, { type });
const none = { attached: 0, deckActive: false };

describe("one attach input accepts pictures, videos and the presentation types the server lists", () => {
  it("lists media and only the offered presentation formats", () => {
    expect(attachAccept(true, caps)).toBe(`image/*,video/*,.pptx,${PPTX},.pdf,application/pdf`);
    expect(attachAccept(false, { ...caps, formats: ["pptx"] })).toBe(`image/*,.pptx,${PPTX}`);
    expect(attachAccept(true, undefined)).toBe("image/*,video/*");
  });
});

describe("routing by type", () => {
  it("recognises presentations by extension (any case), by MIME without extension, and old formats for the calm export-first line", () => {
    expect(isDeckFile(f("Q3.PPTX"), caps)).toBe(true);
    expect(isDeckFile(f("notes.pdf"), caps)).toBe(true);
    expect(isDeckFile(f("deck", PPTX), caps)).toBe(true);
    expect(isDeckFile(f("old.ppt"), caps)).toBe(true);
    expect(isDeckFile(f("a.key"), caps)).toBe(true);
    expect(isDeckFile(f("photo.jpg", "image/jpeg"), caps)).toBe(false);
    expect(isDeckFile(f("clip.mp4", "video/mp4"), caps)).toBe(false);
  });
  it("a server that does not offer presentations routes everything to media (as before)", () => {
    expect(isDeckFile(f("Q3.pptx"), undefined)).toBe(false);
    expect(planFiles([f("Q3.pptx")], undefined, none)).toMatchObject({ k: "media" });
  });
  it("pdf is not a presentation when the server lists only pptx", () => {
    expect(isDeckFile(f("a.pdf"), { ...caps, formats: ["pptx"] })).toBe(false);
  });
  it("images and videos only: exactly the media flow", () => {
    const l = [f("a.jpg", "image/jpeg"), f("b.mp4", "video/mp4")];
    expect(planFiles(l, caps, none)).toEqual({ k: "media", files: l });
  });
  it("a presentation alone goes to the deck flow", () => {
    const d = f("Q3.pptx");
    expect(planFiles([d], caps, none)).toEqual({ k: "deck", file: d, replaced: false });
  });
  it("a second presentation replaces the first (flagged so a plain note is shown)", () => {
    const d = f("B.pptx");
    expect(planFiles([d], caps, { attached: 0, deckActive: true })).toEqual({ k: "deck", file: d, replaced: true });
  });
  it("several presentations in one selection: the last one wins", () => {
    const r = routeFiles([f("a.pptx"), f("b.pdf")], caps);
    expect(r.deck?.name).toBe("b.pdf"); expect(r.extraDecks).toBe(1);
  });
});

describe("mixed selection", () => {
  it("a presentation with photos or videos asks which to use, never drops anything silently", () => {
    const d = f("Q3.pptx"), m = [f("a.jpg", "image/jpeg"), f("b.mp4", "video/mp4")];
    expect(planFiles([m[0], d, m[1]], caps, none)).toEqual({ k: "ask", file: d, media: m });
  });
  it("a presentation while media is already attached says so (no silent failure)", () => {
    const d = f("Q3.pptx");
    expect(planFiles([d], caps, { attached: 3, deckActive: false })).toEqual({ k: "blocked_by_media", file: d });
  });
  it("photos dropped while a presentation is in place say so", () => {
    expect(planFiles([f("a.jpg", "image/jpeg")], caps, { attached: 0, deckActive: true })).toEqual({ k: "deck_blocks_media", n: 1 });
  });
});

const composer = readFileSync(new URL("../components/app/Composer.tsx", import.meta.url), "utf8");
describe("Composer wiring (drop, paste, picker and menus)", () => {
  it("no separate presentation entry remains in any attach menu or in Options", () => {
    expect(composer).not.toContain("deck.add_title");
    expect(composer).not.toContain("deckInput");
    expect(composer).not.toMatch(/id: "deck"/);
  });
  it("picker, drop and paste all go through the one router", () => {
    expect(composer).toContain("attachAccept(");
    expect(composer).toContain("planFiles(");
    expect(composer).toMatch(/filesFromDrop\(e\.dataTransfer, 1000\)\.then\(\(l\) => addRef\.current\(l\)\)/);
    expect(composer).toMatch(/pastedFiles\(e\.clipboardData\)[\s\S]{0,80}addRef\.current\(l\)/);
  });
  it("the attach button name is the same in EN and ES and says presentation", () => {
    expect(en["cx.attach.a11y"]).toBe("Add photos, videos or a presentation");
    expect(es["cx.attach.a11y"]).toBe("Agregar fotos, videos o una presentación");
    for (const k of ["deck.one_deck_recognised.a11y", "deck.one_deck_replaced", "deck.one_mixed", "deck.one_use_deck", "deck.one_use_media", "deck.one_deck_needs_empty", "deck.one_media_with_deck"]) {
      expect(en[k], k).toBeTruthy(); expect(es[k], k).toBeTruthy();
    }
  });
});
