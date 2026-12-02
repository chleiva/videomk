// R401: the quiet fidelity line next to a ready deck, and the static PDF tip on the empty deck picker (EN and ES).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import DeckPicker from "./DeckPicker";
import { fidelityNote, parseDeckStatus, parseFidelity } from "../lib/deck";
import { EN, ES } from "../i18n/catalog";
import { translate } from "../lib/i18n";

const caps = { max_mb: 50, max_slides: 60, formats: ["pptx", "pdf"] as ("pptx" | "pdf")[] };
const noop = () => {};
const deckWith = (state: any) => ({ state, begin: noop, cancel: noop, keepWaiting: noop, retry: noop, reportError: noop }) as any;
const ready = (fidelity?: any) => ({ k: "ready", name: "talk.pptx", id: "d1", slides: 12, suggested_minutes: 4, suggested_credits: 4, fidelity });

describe("deck fidelity: parsing", () => {
  it("forces types, drops markup and bounds the lists", () => {
    expect(parseFidelity({ warn: true, fonts_missing: ["Euclid <b>Circular", 4, "", "A".repeat(90), "B", "C", "D"], slides_at_risk: [2, "3", 0, 5.5, 7], animations: 1 }))
      .toEqual({ warn: true, fonts_missing: ["Euclid bCircular", "A".repeat(40), "B"], slides_at_risk: [2, 7], animations: false });
    expect(parseFidelity(undefined)).toBeUndefined();
    expect(parseFidelity({ warn: "true" })?.warn).toBe(false);
  });
  it("is carried by the ready status and absent on decks processed before", () => {
    const s: any = parseDeckStatus({ status: "ready", slides: 3, suggested_minutes: 1, suggested_credits: 1, fidelity: { warn: true, fonts_missing: ["Gotham"], slides_at_risk: [1], animations: true } });
    expect(s.fidelity).toEqual({ warn: true, fonts_missing: ["Gotham"], slides_at_risk: [1], animations: true });
    expect("fidelity" in (parseDeckStatus({ status: "ready", slides: 3 }) as any)).toBe(false);
  });
  it("the note names the first missing font, or is general, or absent (animations alone never warn)", () => {
    expect(fidelityNote({ warn: true, fonts_missing: ["Gotham", "X"], slides_at_risk: [], animations: false })).toEqual({ key: "deck.fidelity.warn_font", params: { font: "Gotham" } });
    expect(fidelityNote({ warn: true, fonts_missing: [], slides_at_risk: [2], animations: false })).toEqual({ key: "deck.fidelity.warn", params: {} });
    expect(fidelityNote({ warn: false, fonts_missing: [], slides_at_risk: [], animations: true })).toBeNull();
    expect(fidelityNote(undefined)).toBeNull();
  });
});

describe("deck fidelity: what the person sees", () => {
  it("a ready deck with a missing font shows one quiet line (no blocking control added)", () => {
    const m = html(<DeckPicker caps={caps} deck={deckWith(ready({ warn: true, fonts_missing: ["Euclid Circular A"], slides_at_risk: [2], animations: true }))} />);
    expect(m).toContain("font Euclid Circular A is missing");
    expect(m).toContain("export it as PDF from PowerPoint");
    expect(m).toContain("Animations are not included");
    expect(m.match(/deck-fidelity/g)?.length).toBe(1);
    expect(m.match(/<button/g)?.length).toBe(2);   // still just "change file" and "remove": nothing blocks, nothing to confirm
  });
  it("a ready deck with nothing to say shows no line", () => {
    expect(html(<DeckPicker caps={caps} deck={deckWith(ready({ warn: false, fonts_missing: [], slides_at_risk: [], animations: true }))} />)).not.toContain("deck-fidelity");
    expect(html(<DeckPicker caps={caps} deck={deckWith(ready())} />)).not.toContain("deck-fidelity");
  });
  it("the empty picker carries the static PDF tip when PowerPoint is accepted, and not for a PDF-only stage", () => {
    expect(html(<DeckPicker caps={caps} deck={deckWith({ k: "idle" })} />)).toContain("export your deck as PDF from PowerPoint");
    expect(html(<DeckPicker caps={{ ...caps, formats: ["pdf"] }} deck={deckWith({ k: "idle" })} />)).not.toContain("deck-tip");
  });
});

describe("deck fidelity: strings", () => {
  it("exist in English and Spanish with the same placeholders", () => {
    for (const k of ["deck.fidelity.warn_font", "deck.fidelity.warn", "deck.fidelity.pdf_tip"]) {
      expect(EN[k], k).toBeTruthy();
      expect(ES[k], k).toBeTruthy();
      expect((EN[k].match(/\{\w+\}/g) ?? []).sort()).toEqual((ES[k].match(/\{\w+\}/g) ?? []).sort());
    }
    expect(translate("deck.fidelity.warn_font", "es", { font: "Gotham" })).toContain("falta la fuente Gotham");
    expect(ES["deck.fidelity.pdf_tip"]).toContain("PDF");
  });
});
