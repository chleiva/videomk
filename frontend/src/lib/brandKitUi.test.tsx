// Settings > Brand and Create's "Use my brand" row (docs/BRAND_KIT.md section 10): what shows when, labels for assistive tech, both languages, and that screens without a brand are unchanged.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import BrandSettings, { BrandEditor } from "../components/app/BrandSettings";
import { parseBrand } from "./brandKit";
import type { BrandView } from "./brandKit";
import { translate } from "./i18n";
import { BRAND_CAPS as caps, BRAND_SAVED as savedRaw, YELLOW, GREEN, PAPER_TITLE } from "./brandKit.fixture";   // (the colours live in a .ts file: no literal colour may stand in a .tsx file, tests included: styles/tokens.test.ts)

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const empty = parseBrand({ brand: { exists: false, has_logo: false }, capabilities: caps })!;
const saved = parseBrand({ brand: savedRaw, capabilities: caps })!;
const noop = () => {};
const group = (t: typeof en, initial: BrandView | null, open = false) => html(<BrandSettings t={t} initial={initial} initialOpen={open} />);
const editor = (t: typeof en, view: BrandView, over: Partial<Parameters<typeof BrandEditor>[0]> = {}) =>
  html(<BrandEditor t={t} view={view} draft={view.settings} hex={view.settings.colour} busy={false} confirming={false} onDraft={noop} onHex={noop} onPickLogo={noop} onDropLogo={noop} onSave={noop} onAskRemove={noop} onRemove={noop} onCancelRemove={noop} {...over} />);

describe("the row in Settings", () => {
  it("is absent where the server has no brand kit", () => {
    expect(group(en, null)).toBe("");
  });
  it("is one collapsed row with a quiet note before anything is saved", () => {
    const h = group(en, empty);
    expect(h).toContain('aria-expanded="false"');
    expect(h).toContain('aria-controls="brand-editor"');
    expect(h).toContain("Brand");
    expect(h).toContain("Set up");
    expect(h).toContain(en("settings.brand.note_empty"));
    expect(h).not.toContain('data-testid="brand-editor"');   // progressive disclosure: nothing else until the row is opened
  });
  it("shows the saved colour and font on the row", () => {
    const h = group(en, saved);
    expect(h).toContain(`background:${YELLOW}`);
    expect(h).toContain("Playfair Display");
    expect(h).toContain(en("settings.brand.note_on"));
    expect(h).not.toContain("Set up");
  });
  it("opens in place, in Spanish too", () => {
    const h = group(es, saved, true);
    expect(h).toContain('aria-expanded="true"');
    expect(h).toContain('data-testid="brand-editor"');
    expect(h).toContain("Color de marca");
    expect(h).toContain("Frase de cierre");
    expect(h).not.toContain("settings.brand.");   // no key leaks as text
  });
});

describe("the editor", () => {
  it("labels every control", () => {
    const h = editor(en, saved);
    expect(h).toMatch(/<input type="color"[^>]*aria-label="Pick a colour"/);
    expect(h).toMatch(/<label class="label" for="[^"]+">Brand colour<\/label>/);
    expect(h).toMatch(/role="radiogroup" aria-labelledby="[^"]+"/);
    expect((h.match(/role="radio"/g) ?? []).length).toBe(3);
    expect(h).toMatch(/role="radio" aria-checked="true"[^>]*>Playfair Display</);
    expect((h.match(/role="switch"/g) ?? []).length).toBe(1);   // the closing card; the corner logo is not offered on this plan
    expect(h).toMatch(/role="switch" aria-checked="true" aria-labelledby="[^"]+"/);
    expect(h).toContain('alt="Your logo"');
    expect(h).toContain("Change logo");
    expect(h).toContain("Remove logo");
    expect(h).toContain("42 characters left");
  });
  it("shows what each background draws and says when the colour was adjusted", () => {
    const h = editor(en, saved);
    expect(h).toContain('data-testid="brand-preview"');
    expect(h).toContain(`color:${PAPER_TITLE}`);   // the readable title colour on the light background, as the server computed it
    expect(h).toContain(en("settings.brand.adjusted"));
    expect(editor(en, saved, { draft: { ...saved.settings, colour: GREEN } })).not.toContain('data-testid="brand-preview"');   // an unsaved colour has no preview yet: never a stale one
  });
  it("starts empty with one clear action and no remove", () => {
    const h = editor(en, empty);
    expect(h).toContain("Save brand");
    expect(h).toContain("Choose logo");
    expect(h).not.toContain("Remove brand");
    expect(h).not.toContain('data-testid="brand-preview"');
    expect(h).toContain("60 characters left");
  });
  it("says what is wrong with a colour and blocks the save", () => {
    const h = editor(en, saved, { draft: { ...saved.settings, colour: "blue" }, hex: "blue" });
    expect(h).toContain('aria-invalid="true"');
    expect(h).toMatch(/role="alert"[^>]*>Use a hex code/);
    expect(h).toMatch(/<button[^>]*disabled=""[^>]*>Save<\/button>/);
  });
  it("hides the closing line when the card is off, and offers the corner logo only where the plan has it", () => {
    expect(editor(en, saved, { draft: { ...saved.settings, closing_card: false } })).not.toContain("Closing line");
    const max = { ...saved, corner_logo_available: true };
    const h = editor(en, max);
    expect((h.match(/role="switch"/g) ?? []).length).toBe(2);
    expect(h).toContain("Logo in the corner");
    expect(editor(en, { ...max, has_logo: false, logo_url: null })).toContain("Add a logo first.");
  });
  it("asks once, in place, before removing", () => {
    expect(editor(en, saved)).toContain("Remove brand");
    const h = editor(en, saved, { confirming: true });
    expect(h).toContain("Remove your brand and logo?");
    expect(h).toContain(">Keep<");
    expect(h).not.toContain(">Remove brand<");
  });
  it("locks every control while saving", () => {
    const h = editor(en, saved, { busy: true });
    expect(h).toContain('aria-busy="true"');
    expect((h.match(/<input[^>]*disabled=""/g) ?? []).length).toBeGreaterThanOrEqual(3);
  });
});

// ---------------------------------------------------------------- Create: one quiet row in the Video settings sheet, only for an account with a brand
import { SettingsSheet } from "../components/app/SettingsSheet";
import type { SettingsSheetProps } from "../components/app/SettingsSheet";
import { AUTO, parseLooks } from "./looks";
import { LOOKS_FIXTURE } from "./looks.fixture";
import { DEFAULT_EXTRA } from "./createV2";

const sheetProps = (t: typeof en, over: Partial<SettingsSheetProps> = {}): SettingsSheetProps => ({
  t, onClose: noop, summary: "Now: Shorts · about 30 s", ctx: { photos: false, deck: false }, looks: parseLooks(LOOKS_FIXTURE)!, choice: AUTO, onChoice: noop, isExperimental: () => false, cutoutExperimental: () => false, lookWhy: () => "why", colors: null,
  hasVideo: false, soundOn: true, onSound: noop, extra: DEFAULT_EXTRA, onExtra: noop, formats: [{ id: "shorts", label: "Shorts", aspect: "9:16", checked: true }], onFormat: noop,
  lengths: [{ id: "auto", label: "Auto", checked: true }], onLength: noop, sizeNote: null, languages: [], language: "auto", onLanguage: noop,
  captions: true, onCaptions: noop, coldOpen: false, onColdOpen: noop, coldHint: "hint", quality: [{ id: "1080p", label: "1080p" }], resolution: "1080p", onResolution: noop, moreCredits: false, onReset: noop, ...over,
});

describe("Create: Use my brand", () => {
  it("leaves the sheet exactly as it was for an account without a brand", () => {
    const before = html(<SettingsSheet {...sheetProps(en)} />);
    expect(before).not.toContain("brand-row");
    expect(html(<SettingsSheet {...sheetProps(en, { brand: null })} />)).toBe(before);
  });
  it("adds ONE switch to Extras, on by default, with its hint tied to it", () => {
    const h = html(<SettingsSheet {...sheetProps(en, { brand: { on: true, onChange: noop } })} />);
    expect((h.match(/data-testid="brand-row"/g) ?? []).length).toBe(1);
    expect(h).toMatch(/<label class="opt-row" for="vs-brand"><span>Use my brand<\/span><input id="vs-brand" type="checkbox" role="switch" class="vm-switch" aria-describedby="vs-brand-h" checked=""\/>/);
    expect(h).toContain('id="vs-brand-h">Your colour, font and closing card. Change them in Settings.');
    expect(h.indexOf('id="vs-h-extras"')).toBeLessThan(h.indexOf("brand-row"));   // in Extras, after its heading
    expect(h.indexOf("brand-row")).toBeLessThan(h.indexOf("vs-reset"));
    const off = html(<SettingsSheet {...sheetProps(es, { brand: { on: false, onChange: noop } })} />);
    expect(off).toContain("Usar mi marca");
    expect(off).not.toMatch(/id="vs-brand"[^>]*checked/);
  });
});
