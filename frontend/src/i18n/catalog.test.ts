import { describe, expect, it } from "vitest";
import { AREA_PREFIXES, BY_AREA, EN, ES, JA, KO } from "./catalog";
import type { Area } from "./catalog";
import { placeholderNames } from "../lib/i18n";
import pending from "../../../scripts/i18n_koja_pending.json";   // keys left out of ko/ja until the English rewrite (no credit-minute relation)

const areas = Object.keys(BY_AREA) as Area[];
const ph = (s: string) => placeholderNames(s).join(",");

describe("per-area catalogue", () => {
  it.each(areas)("%s: English and Spanish have the same keys, placeholders and no empty text", (a) => {
    const { en, es } = BY_AREA[a];
    expect(Object.keys(es).sort()).toEqual(Object.keys(en).sort());
    for (const k of Object.keys(en)) {
      expect(ph(es[k]), k).toBe(ph(en[k]));
      expect(es[k].trim(), k).not.toBe("");
    }
  });
  // Korean and Japanese (4 Dec 2026): the same keys and placeholders; plural blocks carry only `other` (no plural forms in either language)
  it.each(areas)("%s: Korean and Japanese have the same keys, placeholders, other-only plurals and no empty text", (a) => {
    const { en, ko, ja } = BY_AREA[a];
    for (const [lang, cat] of [["ko", ko], ["ja", ja]] as const) {
      expect(Object.keys(cat).sort(), lang).toEqual(Object.keys(en).filter((k) => !pending.web.includes(k)).sort());
      for (const k of Object.keys(en).filter((x) => !pending.web.includes(x))) {
        expect(ph(cat[k]), `${lang} ${k}`).toBe(ph(en[k]));
        expect(cat[k].trim(), `${lang} ${k}`).not.toBe("");
        expect(cat[k], `${lang} ${k}: one branch`).not.toMatch(/plural,\s*one\s*\{/);
      }
    }
  });
  it.each(areas)("%s: every key starts with a segment the area owns", (a) => {
    for (const k of Object.keys(BY_AREA[a].en)) expect(AREA_PREFIXES[a], `${k} in ${a}`).toContain(k.split(".")[0]);
  });
  it("a segment belongs to one area only, and no key is defined twice", () => {
    const seen = new Map<string, Area>();
    for (const a of areas) for (const p of AREA_PREFIXES[a]) { expect(seen.has(p), `${p} owned twice`).toBe(false); seen.set(p, a); }
    expect(Object.keys(EN).length).toBe(areas.reduce((n, a) => n + Object.keys(BY_AREA[a].en).length, 0));
    expect(Object.keys(ES).length).toBe(Object.keys(EN).length);
    expect(Object.keys(KO).length).toBe(Object.keys(EN).length - pending.web.length);
    expect(Object.keys(JA).length).toBe(Object.keys(EN).length - pending.web.length);
  });
});
