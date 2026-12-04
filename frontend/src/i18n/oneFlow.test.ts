// R250: Create is ONE flow. Guards over the message catalogues (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md section 7, items 3, 6, 15, 36): no "summary" anywhere a person reads, none of the removed
// 5-second / sound-question / upload-question / "not used" copy, the new cx.* copy exists in both languages, and every cx.* key is used by the code.
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { BY_AREA, EN, ES } from "./catalog";
import { placeholderNames } from "../lib/i18n";

const APP_AREAS = ["app-create", "app-library", "app-player"] as const;   // the signed-in app (the legal pages of the marketing site keep their own words: "En resumen")
const entries = (lang: "en" | "es") => APP_AREAS.flatMap((a) => Object.entries(BY_AREA[a][lang]));

describe("no string says summary (any language, any app screen)", () => {
  it("English: no 'summar*' (summary, summarize, summarization) in any value of the app", () => {
    expect(entries("en").filter(([, v]) => /summar/i.test(v)).map(([k]) => k)).toEqual([]);
  });
  it("Spanish: no resumen, resumir, resumido (the word 'Resume' of 'Resume upload' is a different word and English)", () => {
    expect(entries("es").filter(([, v]) => /\bresum(en|enes|ir|ido|ida|iendo|imos|iremos)\b/i.test(v)).map(([k]) => k)).toEqual([]);
  });
  it("and no key of the app is named for a summary either", () => {
    for (const lang of ["en", "es"] as const) expect(entries(lang).filter(([k]) => /summar/i.test(k) && !k.startsWith("deck.")).map(([k]) => k)).toEqual([]);
  });
});

describe("the removed copy is gone from both languages", () => {
  const keys = Object.keys(EN);
  it("the 5-second world: no 'first 5 seconds', no 'which seconds', no 5-second copies", () => {
    for (const cat of [EN, ES]) for (const [k, v] of Object.entries(cat)) {
      if (!/^(create|media|upload|cx)\./.test(k)) continue;
      expect(/\b5[- ]?(s\b|sec)|five second|first 5|primeros 5|5 seg|5-second/i.test(v), `${k}: ${v}`).toBe(false);
    }
  });
  it("the per-clip sound question, the privacy paragraph about copies, the upload question and the size dialog do not exist", () => {
    const gone = keys.filter((k) => /^create\.clip_(sound|first5|privacy|trim_note|choose_first|pre_too_long|use_line|max|no_sound_used)/.test(k) || /^media\.v_big_/.test(k));
    expect(gone).toEqual([]);
  });
  it("no copy says media is not used, set aside or limited", () => {
    for (const cat of [EN, ES]) for (const [k, v] of Object.entries(cat)) if (/^(create|cx)\./.test(k)) expect(/not used when you|set aside|aren't used|no se usan|Photos are not used/i.test(v), `${k}: ${v}`).toBe(false);
  });
  it("no copy asks whether to upload ('Upload this video?', 'Nothing is charged until the upload finishes')", () => {
    for (const cat of [EN, ES]) for (const [k, v] of Object.entries(cat)) expect(/upload this video\?|nothing is charged until the upload|no se cobra nada hasta que termine la subida|¿subir este video|¿agregar \{n\} video/i.test(v), `${k}: ${v}`).toBe(false);
  });
});

describe("the new copy (cx.*)", () => {
  const cx = Object.keys(EN).filter((k) => k.startsWith("cx."));
  it("exists in English and Spanish with the same placeholders, and is not empty", () => {
    expect(cx.length).toBeGreaterThan(60);
    const ph = (s: string) => placeholderNames(s).join(",");
    for (const k of cx) { expect(ES[k], k).toBeTruthy(); expect(ph(ES[k]), k).toBe(ph(EN[k])); }
  });
  it("carries the spec's words", () => {
    expect(EN["cx.menu.library"]).toBe("My VideoMK media"); expect(EN["cx.opt.sound"]).toBe("Use the sound of my videos"); expect(ES["cx.opt.sound"]).toBe("Usar el sonido de mis videos");
    expect(EN["cx.up.keep_open"]).toBe("Keep this tab open"); expect(EN["cx.grid.title"]).toBe("Photos and videos"); expect(ES["cx.grid.title"]).toBe("Fotos y videos");
    expect(EN["cx.fit"]).toBe("That's a lot for {length}. Some won't make it in."); expect(ES["cx.fit"]).toBe("Es mucho para {length}. Parte no cabrá.");
    expect(EN["cx.need_credits"]).toBe("You need {needed, plural, one {# credit} other {# credits}} and have {balance}."); expect(EN["cx.get_credits"]).toBe("Get credits"); expect(EN["cx.see_plans"]).toBe("See plans");
  });
  it("every cx.* key is used somewhere in the code (no dead copy)", () => {
    const files: string[] = [];
    const walk = (d: string) => { for (const n of readdirSync(d)) { const p = join(d, n); if (statSync(p).isDirectory()) walk(p); else if (/\.(ts|tsx)$/.test(n) && !/\.test\./.test(n)) files.push(p); } };
    walk(join(__dirname, ".."));
    const src = files.map((f) => readFileSync(f, "utf8")).join("\n");
    const dead = cx.filter((k) => !src.includes(`"${k}"`) && !src.includes(`"${k.replace(/\.\d$/, "")}`));
    expect(dead).toEqual([]);
  });
});
