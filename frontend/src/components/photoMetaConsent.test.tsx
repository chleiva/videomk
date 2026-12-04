import { afterEach, describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { PhotoMetaHost } from "./app/PhotoMetaConsent";
import { consents } from "../lib/consentsApi";
import { parseConsents } from "../lib/consents";
import { translate } from "../lib/i18n";

afterEach(() => consents.reset());
const asking = () => { consents.adopt(parseConsents({ photo_meta: { granted: false }, terms: {}, marketing: {} })); const off = consents.attachHost(); void consents.askFirstTime(); return off; };

describe("R351 first-upload sheet", () => {
  it("is closed until the first upload asks", () => { expect(html(<PhotoMetaHost />)).toBe(""); });
  it("when asking: a labelled dialog with the owner's question, the why, what we never do, two equal buttons and the privacy link; no checkbox", async () => {
    const off = asking(); await new Promise((r) => setTimeout(r, 0));
    const m = html(<PhotoMetaHost />);
    expect(m).toContain('role="dialog"'); expect(m).toContain("your video can tell the story day by day and name the places you visited.");
    expect(m).toContain("never sell it"); expect(m).toContain("rounded to about 1 km"); expect(m).toContain("switch it off in Settings at any time");
    expect(m).toContain(">Allow<"); expect(m).toContain(">Not now<");
    const buttons = [...m.matchAll(/<button[^>]*class="([^"]*)"[^>]*>(?:(?!<\/button>).)*?(Allow|Not now)</gs)];
    expect(buttons.length).toBe(2); expect(new Set(buttons.map((b) => b[1].replace(/\s*is-busy\s*/, ""))).size).toBe(1);   // the same class: equal weight
    expect(m).not.toContain('type="checkbox"'); expect(m).not.toContain("checked");
    expect(m).toContain("/privacy");
    off();
  });
  it("the text is in Spanish too and keeps the same pieces", () => {
    expect(translate("consent.photo_ask", "es")).toContain("contar la historia día a día");
    expect(translate("consent.photo_title", "es")).toBe("¿Usar la hora y el lugar de tus fotos?");
    expect(translate("consent.photo_not", "es")).toContain("Nunca lo vendemos");
    expect(translate("consent.photo_allow", "es")).toBe("Permitir");
  });
  it("the source never reads the old default-on keys and no consent is pre-ticked", () => {
    const src = readFileSync("src/lib/mediaPrefs.ts", "utf8") + readFileSync("src/lib/consents.ts", "utf8");
    expect(src.replace(/\/\/.*$/gm, "")).not.toMatch(/vmk_pref_photo/); expect(src).not.toMatch(/defaultChecked|checked:\s*true/);
  });
});
