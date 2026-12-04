import { describe, expect, it } from "vitest";
import { EN as en, ES as es } from "../i18n/catalog";
import { format, localeHeaders, placeholderNames, localeOfPath, normalizeLocale, pathForLocale, pickLocale, translate } from "./i18n";

describe("normalizeLocale", () => {
  it("maps every es-* to es and en-* to en", () => {
    for (const t of ["es", "ES", "es-ES", "es-MX", "es_419", " es-AR "]) expect(normalizeLocale(t)).toBe("es");
    for (const t of ["en", "en-GB", "EN_us"]) expect(normalizeLocale(t)).toBe("en");
  });
  it("rejects everything else", () => {
    for (const t of ["fr", "fr-FR", "", null, undefined, 5, "esperanto", "zh-Hans"]) expect(normalizeLocale(t)).toBeNull();
  });
});

describe("pickLocale", () => {
  it("saved choice beats the browser", () => {
    expect(pickLocale("en", ["es-ES"])).toBe("en");
    expect(pickLocale("es", ["en-US"])).toBe("es");
  });
  it("browser languages in order; first supported wins", () => {
    expect(pickLocale(null, ["es-MX", "en"])).toBe("es");
    expect(pickLocale(null, ["fr-FR", "es", "en"])).toBe("es");
    expect(pickLocale(undefined, ["en-US", "es"])).toBe("en");
  });
  it("falls back to English; an invalid saved value is ignored", () => {
    expect(pickLocale(null, ["fr", "de"])).toBe("en");
    expect(pickLocale("klingon", ["es"])).toBe("es");
    expect(pickLocale(null, [])).toBe("en");
    expect(pickLocale()).toBe("en");
  });
});

describe("format and translate", () => {
  it("fills placeholders and plurals", () => {
    expect(format("Hi {name}", "en", { name: "Ana" })).toBe("Hi Ana");
    expect(translate("time.minutes", "en", { n: 1 })).toBe("1 min ago");
    expect(translate("time.minutes", "en", { n: 5 })).toBe("5 mins ago");
    expect(translate("time.days", "es", { n: 1 })).toBe("hace 1 día");
    expect(translate("time.days", "es", { n: 3 })).toBe("hace 3 días");
    expect(translate("editor.preview_changes", "es", { count: 2 })).toBe("Ver 2 cambios");
    expect(translate("questions.step", "es", { current: 1, total: 3 })).toBe("Paso 1 de 3");
  });
  it("keeps a missing placeholder visible and falls back to English for a missing key", () => {
    expect(format("a {x} b", "en")).toBe("a {x} b");
    expect(translate("no.such.key", "es")).toBe("no.such.key");
  });
});

describe("counting strings: singular for one, plural for the rest", () => {
  const T = (k: string, l: "en" | "es", p: Record<string, string | number>) => translate(k, l, p);
  it("the summary chip: '1 cambio', '2 cambios' (English '1 changed' reads right either way)", () => {
    expect(T("cx2.chip.changed", "es", { n: 1 })).toBe("1 cambio"); expect(T("cx2.chip.changed", "es", { n: 2 })).toBe("2 cambios"); expect(T("cx2.chip.changed", "es", { n: 0 })).toBe("0 cambios");
    expect(T("cx2.chip.changed", "en", { n: 1 })).toBe("1 changed"); expect(T("cx2.chip.changed", "en", { n: 3 })).toBe("3 changed");
  });
  it("credits, seconds, minutes, hours, parts", () => {
    expect(T("create.not_enough", "en", { needed: 1, balance: 0 })).toBe("This video needs 1 credit and you have 0.");
    expect(T("create.not_enough", "es", { needed: 4, balance: 1 })).toBe("Este video necesita 4 créditos y tienes 1.");
    expect(T("cx.need_credits", "es", { needed: 1, balance: 0 })).toBe("Necesitas 1 crédito y tienes 0.");
    expect(T("cx.need_credits", "en", { needed: 2, balance: 0 })).toBe("You need 2 credits and have 0.");
    expect(T("create.confirm_sr_hint", "en", { n: 1 })).toBe("It starts by itself in 1 second. Move to a button to pause.");
    expect(T("create.confirm_sr_hint", "es", { n: 5 })).toBe("Empieza solo en 5 segundos. Ve a un botón para pausar.");
    expect(T("create.voice_soon_a11y", "es", { s: 1 })).toBe("La grabación se detiene en 1 segundo");
    expect(T("media.v_err_too_long", "en", { n: 1 })).toBe("This video is longer than 1 minute. Choose a shorter one.");
    expect(T("media.v_err_too_long_h", "es", { n: 1 })).toBe("Este video dura más de 1 hora. Elige uno más corto.");
    expect(T("media.v_used_note", "en", { n: 60 })).toBe("Only 60 seconds of a video are used. You choose which ones when you make a video.");
    expect(T("editor.progress.parts", "en", { done: 1, total: 1 })).toBe("1 of 1 part"); expect(T("editor.progress.parts", "es", { done: 1, total: 3 })).toBe("1 de 3 partes");
    expect(T("wallet.pay_credits_month", "es", { n: 30 })).toBe("30 créditos al mes"); expect(T("wallet.pay_credits_month", "en", { n: 1 })).toBe("1 credit a month");
    expect(T("gen.credits_pill_a11y", "es", { n: 1 })).toBe("Te queda 1 crédito"); expect(T("gen.credits_pill_a11y", "en", { n: 7 })).toBe("7 credits left");
  });
  it("Spanish verbs and adjectives agree with the count", () => {
    expect(T("create.left", "es", { n: 1 })).toBe("te queda 1"); expect(T("create.left", "es", { n: 11 })).toBe("te quedan 11");
    expect(T("cx.grid.selected", "es", { n: 1 })).toBe("1 seleccionado"); expect(T("cx.grid.selected", "es", { n: 4 })).toBe("4 seleccionados");
    expect(T("media.selected_n", "es", { n: 1 })).toBe("1 elegida"); expect(T("gen.selected_n", "es", { n: 2 })).toBe("2 seleccionados");
    expect(T("cx.grid.removed", "es", { n: 1 })).toBe("Se quitó 1"); expect(T("cx.grid.removed", "es", { n: 4 })).toBe("Se quitaron 4");
    expect(T("cx.removed.a11y", "es", { n: 1 })).toBe("Se quitó 1. Puedes deshacer."); expect(T("cx.restored.a11y", "es", { n: 1 })).toBe("Se restauró 1.");
    expect(T("cx.lib.room", "es", { n: 1 })).toBe("Cabe 1 más"); expect(T("cx.lib.room", "es", { n: 3 })).toBe("Caben 3 más");
    expect(T("cx.cap.added", "es", { added: 1, max: 500 })).toBe("Se agregó 1. 500 es el máximo en un video.");
    expect(T("cx.added.a11y", "es", { counter: "1 foto" })).toBe("Agregamos 1 foto.");
    expect(T("media.v_adding_progress", "es", { n: 3, done: 1 })).toBe("Agregando 3 videos, 1 listo");
    expect(T("media.v_added_some", "es", { n: 2, already: 1 })).toBe("2 videos agregados, 1 ya estaba en Mis medios");
  });
  it("documents and pages: the shown number keeps its grouping, the word follows the raw count", () => {
    expect(T("deck.doc.pasted", "en", { n: (1).toLocaleString("en"), c: 1 })).toBe("Pasted text, 1 character");
    expect(T("deck.doc.pasted", "es", { n: "5.400", c: 5400 })).toBe("Texto pegado, 5.400 caracteres");
    expect(T("deck.doc.facts", "en", { words: "1,200", w: 1200, pages: 1 })).toBe("1,200 words, about 1 page");
    expect(T("deck.doc.facts", "es", { words: "1", w: 1, pages: 1 })).toBe("1 palabra, una página");
    expect(T("deck.doc.facts", "es", { words: "9.000", w: 9000, pages: 18 })).toBe("9.000 palabras, unas 18 páginas");
    expect(T("deck.doc.included", "en", { pages: 1 })).toBe("Document: 1 page, included");
    expect(T("deck.doc.cost", "es", { pages: 11, credits: 1 })).toBe("Documento: 11 páginas, 1 crédito por las páginas después de las 10 primeras");
    expect(T("deck.link.facts", "en", { site: "example.org", words: "1", w: 1 })).toBe("example.org · 1 word");
    expect(T("deck.link.cost", "en", { pages: 12, credits: 2 })).toBe("Long page: 12 pages, 2 credits for the pages after the first 10");
  });
  it("placeholderNames: a plural block is its number's name, branch words are not names", () => {
    expect(placeholderNames("{n, plural, one {te queda #} other {te quedan #}}")).toEqual(["n"]);
    expect(placeholderNames("{words} {w, plural, one {palabra} other {palabras}}, {pages}")).toEqual(["pages", "w", "words"]);
    expect(placeholderNames("{n, plural, one {x} few {y} other {z}}")).toContain("n");   // a form the formatter does not support is still visible to the parity test
  });
});

describe("paths and headers", () => {
  it("maps a path to the other locale and back", () => {
    expect(pathForLocale("/privacy/", "es")).toBe("/es/privacy/");
    expect(pathForLocale("/es/privacy/", "en")).toBe("/privacy/");
    expect(pathForLocale("/", "es")).toBe("/es/");
    expect(pathForLocale("/es/", "en")).toBe("/");
    expect(pathForLocale("/es", "en")).toBe("/");
    expect(pathForLocale("/es/terms", "es")).toBe("/es/terms");
    expect(pathForLocale("/terms?x=1#a", "es")).toBe("/es/terms?x=1#a");
    expect(pathForLocale("/estimate", "es")).toBe("/es/estimate");   // not an /es/ prefix
  });
  it("knows which paths carry their own language", () => {
    expect(localeOfPath("/es/support/")).toBe("es");
    expect(localeOfPath("/support/")).toBe("en");
    expect(localeOfPath("/generations/index.html")).toBeNull();
  });
  it("sends X-Locale", () => expect(localeHeaders("es")).toEqual({ "X-Locale": "es" }));
});

describe("catalog parity", () => {
  const ph = (s: string) => placeholderNames(s).join(",");
  it("has the same keys and placeholders in both languages", () => {
    expect(Object.keys(es).sort()).toEqual(Object.keys(en).sort());
    for (const k of Object.keys(en)) {
      expect(ph((es as any)[k]), k).toBe(ph((en as any)[k]));
      expect((es as any)[k].trim(), k).not.toBe("");
    }
  });
});

// Korean and Japanese (4 Dec 2026): four interface languages; ICU plurals with only `other`; /ko/ and /ja/ pages.
describe("Korean and Japanese", () => {
  it("normalizes ko-* and ja-* and keeps unknown languages English", () => {
    expect(["ko", "ko-KR", "KO_kr", "ja", "ja-JP", "ja_JP"].map(normalizeLocale)).toEqual(["ko", "ko", "ko", "ja", "ja", "ja"]);
    expect(pickLocale(null, ["zh-CN", "ja-JP", "en"])).toBe("ja");
    expect(pickLocale("ko", ["es"])).toBe("ko");
    expect(pickLocale(null, ["zh-Hant"])).toBe("en");
  });
  it("formats an other-only plural for every number and still picks `one` in English", () => {
    expect(format("{n, plural, other {#개}} 남음", "ko", { n: 1 })).toBe("1개 남음");
    expect(format("{n, plural, other {#本}}", "ja", { n: 0 })).toBe("0本");
    expect(format("{n, plural, one {# credit} other {# credits}}", "en", { n: 1 })).toBe("1 credit");
    expect(placeholderNames("{n, plural, other {#개}} {title}")).toEqual(["n", "title"]);
  });
  it("routes /ko/ and /ja/ pages", () => {
    expect(pathForLocale("/privacy/", "ko")).toBe("/ko/privacy/");
    expect(pathForLocale("/ja/terms/?a=1", "es")).toBe("/es/terms/?a=1");
    expect(pathForLocale("/ko/", "en")).toBe("/");
    expect(pathForLocale("/", "ja")).toBe("/ja/");
    expect(localeOfPath("/ja/support/")).toBe("ja");
    expect(localeOfPath("/ko")).toBe("ko");
    expect(localeOfPath("/kotlin")).toBe(null);
  });
  it("translates a key in all four languages", () => {
    for (const l of ["ko", "ja"] as const) expect(translate("settings.language", l)).not.toBe(translate("settings.language", "en"));
  });
});
