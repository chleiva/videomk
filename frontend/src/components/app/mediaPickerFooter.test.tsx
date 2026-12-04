// R439: the library picker's footer (count + Add) must always be in view: a column inside the sheet, the grid is the only part that scrolls, the footer is a sibling of the scrolling part.
// The real-browser proof (60 invented items at 360x640, 390x844, 768x1024, 1440x900) is frontend/scripts/check-library-picker.mjs.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import MediaPicker from "./MediaPicker";
import { SHORT_PX, fitFor } from "./usePickerFit";
import en from "../../i18n/app-create.en.json";
import es from "../../i18n/app-create.es.json";

const css = (f: string) => readFileSync(join(__dirname, "../../styles", f), "utf8");
const rule = (text: string, selector: string): string => {
  const i = text.indexOf("\n" + selector + " {");
  if (i < 0) throw new Error("missing rule " + selector);
  return text.slice(i, text.indexOf("}", i));
};

describe("library picker markup", () => {
  const m = html(<MediaPicker max={10} onClose={() => {}} onUse={() => {}} initialQuery="my holidays in Thailand" />);
  it("puts the footer after the scrolling part, with a live count and a disabled Add when nothing is selected", () => {
    expect(m).toContain("picker-sheet");
    expect(m.indexOf("picker-top")).toBeLessThan(m.indexOf("picker-body"));
    expect(m.indexOf("picker-body")).toBeLessThan(m.indexOf("picker-foot"));
    expect(m).toMatch(/class="picker-count"[^>]*role="status"[^>]*aria-live="polite">0 selected</);
    expect(m).toMatch(/<button[^>]*class="btn btn-primary btn-sm picker-add"[^>]*disabled=""[^>]*>Add 0</);
  });
  it("keeps the keyboard order: search, filters, prompt chip, grid, Select all, Add", () => {
    const at = (s: string) => m.indexOf(s);
    expect(at('type="search"')).toBeLessThan(at("Photos from your prompt"));
    expect(at("Photos from your prompt")).toBeLessThan(at("picker-body"));
    expect(at("picker-body")).toBeLessThan(at("Select all"));
    expect(at("Select all")).toBeLessThan(at("picker-add"));
  });
});

describe("library picker styles", () => {
  const b = css("app-b.css");
  it("is a column: the sheet does not scroll, only the grid does, the footer never shrinks and carries the bottom inset", () => {
    const sheet = rule(b, ".sheet.picker-sheet");
    expect(sheet).toContain("display: flex"); expect(sheet).toContain("flex-direction: column"); expect(sheet).toContain("overflow: hidden");
    expect(rule(b, ".picker-body")).toMatch(/overflow-y: auto/);
    expect(rule(b, ".picker-body")).toMatch(/flex: 1 1 auto/);
    const foot = rule(b, ".picker-sheet .picker-foot");
    expect(foot).toContain("flex: none"); expect(foot).toContain("env(safe-area-inset-bottom)"); expect(foot).toContain("background: var(--surface)");
    expect(b).not.toMatch(/\.picker-body \{ max-height: 52dvh/);   // the old cap that pushed the footer below the fold
  });
  it("tracks the visual viewport (on-screen keyboard) and lets the filters scroll on a low window", () => {
    expect(rule(b, ".sheet.picker-sheet")).toContain("var(--vvh");
    expect(b).toContain(".picker-sheet.is-short .picker-scroll");
  });
  it("has a clear disabled Add and uses tokens only for type size (14 px or more)", () => {
    expect(rule(b, ".picker-sheet .picker-foot .picker-add:disabled")).toContain("var(--surface-2)");
    for (const sel of [".picker-count", ".picker-room"]) expect(rule(b, sel)).toMatch(/font-size: var\(--fs-(footnote|subhead)\)/);
  });
  it("template detail: the Use this template bar sticks to the bottom of the sheet", () => {
    const r = rule(css("templates.css"), ".tpl-actions");
    expect(r).toContain("position: sticky"); expect(r).toContain("bottom: 0"); expect(r).toContain("env(safe-area-inset-bottom)");
  });
});

describe("visual viewport fit", () => {
  it("a keyboard-shrunk viewport is short and shrunk; a plain tall window is neither", () => {
    expect(fitFor({ height: 420, offsetTop: 0 }, 844)).toEqual({ height: 420, top: 0, short: true, shrunk: true });
    expect(fitFor({ height: 844, offsetTop: 0 }, 844)).toMatchObject({ short: false, shrunk: false });
    expect(fitFor(null, 360)).toMatchObject({ height: 360, short: true, shrunk: false });
    expect(SHORT_PX).toBe(576);
  });
});

describe("picker strings", () => {
  it("the count exists in English and Spanish", () => {
    expect((en as Record<string, string>)["cx.grid.selected"]).toBe("{n} selected");
    expect((es as Record<string, string>)["cx.grid.selected"]).toBe("{n, plural, one {# seleccionado} other {# seleccionados}}");
  });
});
