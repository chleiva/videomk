// R398: templates on the web, the pure rules (lib/templates.ts): visibility, selection state, scaffold insertion, touched tracking and payload, slot validation, the suggestion rules (the 40 vectors of
// backend/tests/test_template_suggest_r393.py ported), dismissal, notes and error mapping, and that with templates off nothing changes.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseCapabilities } from "./create";
import { buildOptions, FALLBACK_CAPS } from "./create";
import { extraRequest, DEFAULT_EXTRA } from "./createV2";
import { parseQuote, quoteBody } from "./quote";
import { AUTO, parseLooks } from "./looks";
import { LOOKS_FIXTURE } from "./looks.fixture";
import { translate } from "./i18n";
import {
  DISMISS_KEY, FIELDS_OF, addDismissed, blockLine, chipLabel, emptyAttachSlots, factsOf, findTemplate, lengthText, lexicalScores, nextBlank, noteLine, normalise, parseSuggestion, parseTemplateAnswer, parseTemplates,
  pickFor, placeholdersOf, readDismissed, requestFor, scaffoldInsert, scaffoldRemove, sectionOf, settingRows, stripUntouched, suggestTemplate, suggestionLine, templateBlock, templateErrorLine, templateObject, templatesOffered,
  touchedFromPick, unreplaced, withTemplate,
} from "./templates";
import type { SuggestFacts, SuggestItem, TplItem } from "./templates";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);

// the real catalog the server serves (the page gets it from capabilities, in ONE language)
const CAT = JSON.parse(readFileSync(join(__dirname, "../../../backend/lambdas/common/data/templates_catalog.json"), "utf8")) as { templates: any[] };
const caps = (lang: "en" | "es" = "en", extra: Record<string, unknown> = {}) => ({
  enabled: true, available: true, items: CAT.templates.map((t) => ({
    id: t.id, version: t.version, order: t.order, name: t.name[lang], promise: t.promise[lang], gated: t.gated, experimental: !!t.experimental,
    slots: t.slots.map((s: any) => ({ id: s.id, kind: s.kind, required: s.required, ...(s.min !== undefined ? { min: s.min } : {}), ...(s.max !== undefined ? { max: s.max } : {}), label: s.label[lang] })),
    settings: t.settings, changeable: t.changeable, scaffold: t.scaffold[lang], keywords: t.keywords[lang], preview: { image: null, loop: null, placeholder: true },
  })), ...extra,
});
const ITEMS = parseTemplates(caps())!.items;
const get = (id: string): TplItem => ITEMS.find((i) => i.id === id)!;

describe("visibility: the gallery exists only where the server lists templates", () => {
  it("six items from the catalog, in order, with their slots, settings and the Experimental flag", () => {
    expect(ITEMS.map((i) => i.id)).toEqual(CAT.templates.map((t) => t.id)); expect(ITEMS.slice(0, 6).map((i) => i.id)).toEqual(["lightboard", "family_trip", "slides", "explainer", "quick_tips", "promo"]);
    expect(get("lightboard").experimental).toBe(true); expect(get("slides").experimental).toBe(false);
    expect(get("lightboard").slots[0]).toMatchObject({ id: "video", kind: "video_own", required: true });
    expect(get("lightboard").changeable).toEqual(["sketch_style", "cutout", "music"]);
  });
  it("enabled false, no items, no `templates` block, or garbage: not offered (undefined)", () => {
    expect(parseTemplates(undefined)).toBeUndefined(); expect(parseTemplates(null)).toBeUndefined(); expect(parseTemplates("x")).toBeUndefined();
    expect(parseTemplates({ ...caps(), enabled: false })).toBeUndefined();
    expect(parseTemplates({ ...caps(), enabled: undefined })).toBeUndefined();
    expect(parseTemplates({ ...caps(), items: [] })).toBeUndefined();
    expect(parseTemplates({ enabled: true, items: [{ id: "x" }, null, 3] })).toBeUndefined();
  });
  it("an item without settings, a duplicate id, or a preview that is not https is repaired or dropped", () => {
    const p = parseTemplates({ enabled: true, items: [{ ...caps().items[0], preview: { image: "javascript:alert(1)", loop: "http://x/y.mp4", placeholder: false } }, caps().items[0], { ...caps().items[1], settings: undefined }] })!;
    expect(p.items.length).toBe(1);
    expect(p.items[0].preview).toEqual({ image: null, loop: null, placeholder: true });
  });
  it("a real https still is kept and is no longer a placeholder", () => {
    const p = parseTemplates({ enabled: true, items: [{ ...caps().items[0], preview: { image: "https://cdn.example/a.jpg", loop: "https://cdn.example/a.mp4", placeholder: false } }] })!;
    expect(p.items[0].preview).toEqual({ image: "https://cdn.example/a.jpg", loop: "https://cdn.example/a.mp4", placeholder: false });
  });
  it("templatesOffered needs the server's list AND the v2 sheet (Change this opens it)", () => {
    const c = parseTemplates(caps());
    expect(templatesOffered(c, true)).toBe(true); expect(templatesOffered(c, false)).toBe(false); expect(templatesOffered(undefined, true)).toBe(false);
  });
  it("capabilities: `templates` is a key only when enabled with items; otherwise the parsed caps are exactly what they were", () => {
    const base = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1 }], lengths: { min_minutes: 1, max_minutes: 5, presets: [1, 2] } };
    const off = parseCapabilities({ ...base, templates: { available: false, enabled: false, items: [] } })!;
    const off2 = parseCapabilities({ ...base, templates: { ...caps(), enabled: false } })!;
    const none = parseCapabilities(base)!;
    expect("templates" in off).toBe(false); expect(off).toEqual(none); expect(off2).toEqual(none);
    expect(parseCapabilities({ ...base, templates: caps() })!.templates!.items.length).toBe(CAT.templates.length);
  });
  it("the localised names reach the gallery and the chip (ES)", () => {
    const es6 = parseTemplates(caps("es"))!.items;
    expect(es6[0].name).toBe("Tú hablando sobre negro"); expect(chipLabel(es6[0], es)).toBe("Tú hablando sobre negro · la duración de tu grabación");
  });
});

describe("the chip and the rows", () => {
  it("chip: name and length in words", () => {
    expect(chipLabel(get("lightboard"), en)).toBe("Talking head on black · your recording's length");
    expect(chipLabel(get("promo"), en)).toBe("Product promo · about 30 s");
    expect(chipLabel(get("explainer"), en)).toBe("Sketchboard explainer · about 1 min");
    expect(chipLabel(get("slides"), en)).toBe("Slides to video · length from the deck");
    expect(lengthText("45 s", es)).toBe("unos 45 s"); expect(lengthText(undefined, en)).toBe("length chosen for you");
  });
  it("the detail's 'It sets' rows are plain words per setting, in both languages", () => {
    const rows = settingRows(get("lightboard"), en, (a) => (a === "16:9" ? "Landscape" : a));
    expect(rows.map((r) => [r.label, r.value])).toEqual([["Look", "Sketchboard · Neon"], ["Layout", "You beside the board"], ["Cut me out", "Person"], ["Voice", "Your own, polished"], ["Shape", "Landscape"], ["Length", "your recording's length"], ["Music", "Off"], ["Subtitles", "On"]]);
    expect(settingRows(get("lightboard"), es, (a) => a)[0]).toEqual({ field: "look", label: "Estilo", value: "Pizarra · Neón" });
    expect(settingRows(get("family_trip"), en, (a) => a).some((r) => r.field === "own_media_only")).toBe(true);
  });
  it("each Change this field opens the section it lives in", () => {
    expect(["sketch_style", "look", "cutout", "layout", "voice_polish", "length", "aspect", "music", "captions"].map(sectionOf)).toEqual(["look", "look", "recording", "recording", "recording", "size", "size", "sound", "extras"]);
  });
});

describe("selection state: what choosing a template sets", () => {
  const looks = parseLooks({
    ...LOOKS_FIXTURE,
    ingredients: { param: "ingredients", default: "auto", looks: ["real", "whiteboard"], title: "x", defaults: { real: ["stock_video", "stock_photo", "own_media"], whiteboard: ["sketch"] },
      options: [{ id: "stock_video", label: "a", available: true, locked_with_media: false }, { id: "own_media", label: "b", available: true, locked_with_media: true }, { id: "sketch", label: "c", available: true, locked_with_media: false }], mix: { available: true } },
    sketch_style: { param: "sketch_style", default: "paper", title: "s", options: [{ id: "paper", label: "Paper" }, { id: "neon", label: "Neon" }] },
  })!;
  it("the look choice is the template's look, ingredients and sketch style", () => {
    expect(pickFor(get("lightboard"), looks)).toEqual({ look: "whiteboard", cast: "auto", extras: [], ingredients: ["sketch"], sketch_style: "neon" });
    expect(pickFor(get("explainer"), looks)!.sketch_style).toBe("paper");
  });
  it("a template with look auto and nothing else sets Auto; one that names a look this server lacks leaves the person's own", () => {
    expect(pickFor(get("slides"), looks)).toEqual({ look: "auto", cast: "auto", extras: [] });
    expect(pickFor({ ...get("promo"), settings: { look: "hologram" } }, looks)).toBeNull();
    expect(pickFor({ ...get("promo"), settings: { aspect: "9:16" } }, looks)).toBeNull();   // no look setting at all
  });
  it("findTemplate by id (a withdrawn id is null: the page drops the choice)", () => {
    const c = parseTemplates(caps())!;
    expect(findTemplate(c, "slides")!.name).toBe("Slides to video"); expect(findTemplate(c, "gone")).toBeNull(); expect(findTemplate(undefined, "slides")).toBeNull(); expect(findTemplate(c, null)).toBeNull();
  });
});

describe("scaffold insertion", () => {
  const sc = get("lightboard").scaffold;
  const BR = "I explain [topic] to [audience]. Draw.";   // the machinery still handles a bracketed scaffold (an older or custom catalog); the shipped catalog has none (R409)
  it("R409: no shipped scaffold has a [placeholder], in either language, and none is long", () => {
    for (const lang of ["en", "es"] as const) for (const t of CAT.templates) { expect(t.scaffold[lang]).not.toMatch(/[\[\]]/); expect(t.scaffold[lang].length).toBeLessThanOrEqual(160); expect(placeholdersOf(t.scaffold[lang])).toEqual([]); }
  });
  it("placeholders are the [bracketed] words of a scaffold", () => { expect(placeholdersOf(BR)).toEqual(["[topic]", "[audience]"]); });
  it("an EMPTY prompt gets the scaffold; typed text is never overwritten", () => {
    expect(scaffoldInsert("", sc, null)).toEqual({ text: sc, inserted: sc });
    expect(scaffoldInsert("   ", sc, null)).toEqual({ text: sc, inserted: sc });
    expect(scaffoldInsert("my own words", sc, null)).toEqual({ text: "my own words", inserted: null });
  });
  it("switching templates replaces the previous template's UNTOUCHED scaffold only", () => {
    expect(scaffoldInsert(sc, get("promo").scaffold, sc)).toEqual({ text: get("promo").scaffold, inserted: get("promo").scaffold });
    expect(scaffoldInsert(sc + " edited", get("promo").scaffold, sc)).toEqual({ text: sc + " edited", inserted: null });
  });
  it("removing a template takes out an untouched scaffold, never the person's words", () => {
    expect(scaffoldRemove(sc, sc)).toBe(""); expect(scaffoldRemove(sc + "!", sc)).toBe(sc + "!"); expect(scaffoldRemove("hello", null)).toBe("hello");
  });
  it("the first blank is selected, Tab goes to the next, and none is left when all are replaced", () => {
    const t = BR;
    expect(nextBlank(t, BR, 0)).toEqual({ start: 10, end: 17 });
    expect(nextBlank(t, BR, 17)).toEqual({ start: 21, end: 31 });
    expect(nextBlank(t, BR, 31)).toEqual({ start: 10, end: 17 });   // wraps (the page only follows it when it is after the cursor)
    expect(nextBlank("I explain sleep to teens.", BR, 0)).toBeNull();
    expect(nextBlank(sc, sc, 0)).toBeNull();   // the shipped scaffold has no blank at all
  });
  it("a bracket the person typed themselves is not a placeholder", () => {
    expect(unreplaced("see [note] and [topic]", BR)).toBe("[topic]"); expect(unreplaced("see [note]", BR)).toBeNull();
    expect(nextBlank("[note] only", BR, 0)).toBeNull();
  });
});

describe("slot validation (inline, never a modal)", () => {
  const none = { photos: 0, videos: 0, total: 0, deck: false, text: "" };
  it("Talking head needs a video of you; a photo does not count; the line says so and that nothing is charged", () => {
    const b = templateBlock(get("lightboard"), { ...none, photos: 2, total: 2, text: "hello" })!;
    expect(b).toMatchObject({ kind: "slot", have: 0, need: 1 }); expect(blockLine(b, en)).toBe("A video of you talking is needed. Nothing is charged until then.");
    expect(templateBlock(get("lightboard"), { ...none, videos: 1, total: 1, text: "hello" })).toBeNull();
  });
  it("Family trip needs 8 photos or clips, and says how many there are", () => {
    const b = templateBlock(get("family_trip"), { ...none, photos: 3, total: 3, text: "x" })!;
    expect(b).toMatchObject({ kind: "slot", have: 3, need: 8 }); expect(blockLine(b, en)).toContain("you have 3, this template needs 8");
    expect(blockLine(b, es)).toContain("tienes 3");
    expect(templateBlock(get("family_trip"), { ...none, photos: 8, total: 8, text: "x" })).toBeNull();
    expect(templateBlock(get("family_trip"), { ...none, photos: 5, videos: 3, total: 8, text: "x" })).toBeNull();   // clips count
  });
  it("Slides needs the presentation", () => {
    expect(templateBlock(get("slides"), { ...none, text: "x" })).toMatchObject({ kind: "slot", slot: { id: "deck" } });
    expect(templateBlock(get("slides"), { ...none, deck: true, text: "" })).toBeNull();
  });
  it("a required text slot (the idea) needs words; optional slots (name, role, count) never block", () => {
    expect(templateBlock(get("explainer"), none)).toMatchObject({ kind: "slot", slot: { id: "topic" } });
    expect(templateBlock(get("explainer"), { ...none, text: "how tides work" })).toBeNull();
    expect(templateBlock(get("lightboard"), { ...none, videos: 1, total: 1 })).toBeNull();
  });
  it("an unreplaced [placeholder] of the scaffold blocks with 'Fill in [audience]'; replaced, it does not", () => {
    const it0 = { ...get("explainer"), scaffold: "Explain [topic] to [audience]." };   // a bracketed scaffold still blocks (older catalog); the shipped one never does
    const b = templateBlock(it0, { ...none, text: it0.scaffold })!;
    expect(b).toEqual({ kind: "placeholder", token: "[topic]" }); expect(blockLine(b, en)).toBe("Fill in [topic], then create.");
    expect(templateBlock(it0, { ...none, text: "Explain tides to kids." })).toBeNull();
    expect(templateBlock(it0, { ...none, text: "Explain tides to [audience]." })).toEqual({ kind: "placeholder", token: "[audience]" });
  });
  it("R409: every shipped scaffold, untouched, is creatable once its attachments are there (no blank to fill)", () => {
    const have = { photos: 20, videos: 1, total: 21, deck: true };
    for (const it of ITEMS) expect(templateBlock(it, { ...have, text: it.scaffold }), it.id).toBeNull();
  });
  it("a missing slot comes before a placeholder; empty attach slots become tiles", () => {
    expect(templateBlock(get("lightboard"), { ...none, text: get("lightboard").scaffold })!.kind).toBe("slot");
    expect(emptyAttachSlots(get("lightboard"), none).map((s) => s.id)).toEqual(["video"]);
    expect(emptyAttachSlots(get("lightboard"), { ...none, videos: 1, total: 1 })).toEqual([]);
    expect(emptyAttachSlots(get("explainer"), none)).toEqual([]);   // a text slot is not an attach tile
    expect(emptyAttachSlots(get("family_trip"), { ...none, total: 8, photos: 8 })).toEqual([]);
  });
});

describe("touched tracking and the payload", () => {
  const lb = get("lightboard");
  const looks = parseLooks({ ...LOOKS_FIXTURE })!;
  it("only fields the person changed are touched; names the template does not govern are ignored", () => {
    const base = { look: "whiteboard", cast: "auto" as const, extras: [], ingredients: ["sketch"], sketch_style: "neon" };
    expect(touchedFromPick(lb, base, { ...base, sketch_style: "paper" })).toEqual(["sketch_style"]);
    expect(touchedFromPick(lb, base, base)).toEqual([]);
    expect(touchedFromPick(lb, base, { look: "real", cast: "auto", extras: [], ingredients: ["stock_video", "own_media"], sketch_style: "neon" })).toEqual(["look", "ingredients"]);
    expect(touchedFromPick(get("slides"), AUTO, { ...AUTO, look: "real", sketch_style: "neon" })).toEqual(["look"]);   // slides governs no sketch style
    expect(looks).toBeTruthy();
  });
  it("the template object lists only touched setting names the template has, sorted, once", () => {
    expect(templateObject(lb, ["cutout", "cutout", "sketch_style", "bogus"])).toEqual({ id: "lightboard", version: 2, touched: ["cutout", "sketch_style"] });
    expect(templateObject(lb, [])).toEqual({ id: "lightboard", version: 2, touched: [] });
  });
  // the fields the web builds for Talking head on black: buildOptions (aspect, captions, length ...), the typed extras and the media
  const caps0 = { ...FALLBACK_CAPS, looks: undefined };
  const form: any = { text: "x", platform: "other", aspect: "16:9", resolution: "1080p", minutes: 2, captions: true, language: "auto", look: "auto", scenes: "auto", watermark: null, pick: AUTO };
  const options = { ...buildOptions(form, caps0 as any, true), ...extraRequest({ ...DEFAULT_EXTRA, cutout: "person", split: true }, { hasVideo: true, sketch: true }), voice_polish: "on", target_minutes: "auto", look: "whiteboard", ingredients: ["sketch"], sketch_style: "neon" };
  it("untouched template settings are removed from the request: nothing the server fills is sent (it would be a 400)", () => {
    const out = stripUntouched(options, lb, []);
    for (const f of ["aspect", "captions", "target_minutes", "look", "ingredients", "sketch_style", "layout", "cutout", "voice_polish"]) expect(out, f).not.toHaveProperty(f);
    expect(out).toMatchObject({ platform: "other", resolution: "1080p", language: "auto" });   // what the template does not govern stays
  });
  it("a touched setting is sent as an ordinary top-level field, and only that one", () => {
    const out = withTemplate(options, lb, ["cutout"]);
    expect(out).toMatchObject({ cutout: "person", template: { id: "lightboard", version: 2, touched: ["cutout"] } });
    for (const f of ["aspect", "captions", "target_minutes", "look", "ingredients", "sketch_style", "layout", "voice_polish"]) expect(out, f).not.toHaveProperty(f);
  });
  it("a touched value the person turned to the default (nothing sent) stays absent: the server then uses the plain default, not the template's", () => {
    const { cutout: _c, ...noCut } = options as Record<string, unknown>;
    const out = withTemplate(noCut, lb, ["cutout"]);
    expect(out).not.toHaveProperty("cutout"); expect((out.template as any).touched).toEqual(["cutout"]);
  });
  it("every FIELDS_OF name matches the server's table, and every catalog setting has one", () => {
    for (const t of CAT.templates) for (const name of Object.keys(t.settings)) expect(FIELDS_OF[name], `${t.id}.${name}`).toBeTruthy();
    expect(FIELDS_OF.length).toEqual(["target_minutes"]);
  });
  it("the quote carries the template and the touched fields only (same shape as Create and the check)", () => {
    const q = quoteBody({ minutes: 2, resolution: "1080p", auto: true, prompt: "hi", media: [], library: [], clips: ["c1"], declaredPhotos: 0, declaredVideos: [], cutout: "person", layout: "split", voice_polish: "on" });
    const out = withTemplate(q, lb, ["cutout"]) as any;
    expect(out).toEqual({ resolution: "1080p", prompt: "hi", video_assets: ["c1"], cutout: "person", template: { id: "lightboard", version: 2, touched: ["cutout"] } });
  });
  it("with no template the request is the very same object (flag off, or a template removed)", () => {
    const q = quoteBody({ minutes: 2, resolution: "1080p", media: ["a"], library: [], clips: [], declaredPhotos: 0, declaredVideos: [] });
    expect(requestFor(null, [], q)).toBe(q);
    expect(requestFor(lb, ["cutout"], q)).not.toBe(q);
  });
});

describe("the server's answers: notes, suggestion, errors", () => {
  it("a quote carries template notes and the suggestion; absent they are absent (the quote is what it was)", () => {
    const q = parseQuote({ credits: 3, template: { id: "lightboard", version: 1, touched: ["cutout"], experimental: true, adaptation: "planned", notes: [{ key: "template_hard_kept", text: "You set the cut-out yourself, so I kept it.", fields: ["cutout"] }] }, template_suggestion: { template: "slides", rule: "A1", line: "Looks like a presentation. Use Slides to video?" } })!;
    expect(q.template).toEqual({ id: "lightboard", notes: [{ key: "template_hard_kept", text: "You set the cut-out yourself, so I kept it.", fields: ["cutout"] }], adaptation: "planned" });
    expect(noteLine(q.template)).toBe("You set the cut-out yourself, so I kept it."); expect(q.templateSuggestion).toEqual({ template: "slides", rule: "A1", line: "Looks like a presentation. Use Slides to video?" });
    const plain = parseQuote({ credits: 3 })!;
    expect("template" in plain).toBe(false); expect("templateSuggestion" in plain).toBe(false);
  });
  it("malformed answers are ignored", () => {
    expect(parseTemplateAnswer(null)).toBeNull(); expect(parseTemplateAnswer({ id: "x", notes: [{ text: " " }, 4] })!.notes).toEqual([]); expect(parseSuggestion({ template: "x" })).toBeNull(); expect(noteLine(null)).toBeNull();
  });
  it("template_* codes become one plain inline line: the server's sentence, else ours; unknown or old choices are dropped, slot errors keep the template", () => {
    expect(templateErrorLine("template_slot_missing", "This template needs: A video of you talking.", en)).toEqual({ text: "This template needs: A video of you talking.", clear: false });
    expect(templateErrorLine("template_slot_too_many", undefined, en)!.text).toBe("There is more attached than this template takes.");
    expect(templateErrorLine("template_version_old", "Esta plantilla se actualizó.", es)).toEqual({ text: "Esta plantilla se actualizó.", clear: true });
    for (const code of ["template_invalid", "template_unknown", "template_touched_invalid", "template_untouched_value"]) expect(templateErrorLine(code, "", en)!.clear, code).toBe(true);
    expect(templateErrorLine("template_slot_kind", "", es)!.text).toBe("Esta plantilla no funciona con lo que has adjuntado.");
    expect(templateErrorLine("plan_limit", "x", en)).toBeNull(); expect(templateErrorLine("", "x", en)).toBeNull();
  });
});

// ---------------------------------------------------------------- the suggestion rules: the vectors of backend/tests/test_template_suggest_r393.py
const SUG: SuggestItem[] = CAT.templates.map((t) => ({ id: t.id, name: t.name.en, keywords: [...t.keywords.en, ...t.keywords.es], slots: t.slots.map((s: any) => ({ id: s.id, kind: s.kind, required: s.required, ...(s.min !== undefined ? { min: s.min } : {}), label: s.label.en })) }));
const V = (d: number, sp: boolean | null) => ({ duration_s: d, has_speech: sp });
type Att = Partial<SuggestFacts>;
const VECTORS: [Att, string, Record<string, unknown>, string | null, string | null][] = [
  [{ decks: 1 }, "", {}, "slides", "A1"],
  [{ decks: 1, photos: 2 }, "", {}, null, null],
  [{ decks: 2 }, "", {}, null, null],
  [{ videos: [V(45, true)] }, "", {}, "lightboard", "A2"],
  [{ videos: [V(14, true)] }, "", {}, null, null],
  [{ videos: [V(601, true)] }, "", {}, null, null],
  [{ videos: [V(45, null)] }, "", {}, null, null],
  [{ videos: [V(45, false)] }, "", {}, null, null],
  [{ photos: 9 }, "", {}, "family_trip", "A3"],
  [{ photos: 5, videos: [V(10, false), V(8, false), V(7, false)] }, "", {}, "family_trip", "A3"],
  [{ photos: 6, videos: [V(20, true), V(20, true), V(20, true)] }, "", {}, null, null],
  [{ photos: 4, videos: Array(4).fill(V(10, false)) }, "", {}, null, null],
  [{ photos: 501 }, "", {}, null, null],
  [{ photos: 3 }, "", {}, null, null],
  [{}, "", {}, null, null],
  [{}, "make tips", {}, null, null],
  [{}, "top 5 tips and tricks to sleep better every night", {}, "quick_tips", "T1"],
  [{}, "consejos y trucos: cosas para ahorrar dinero cada mes", {}, "quick_tips", "T1"],
  [{}, "Our family trip to Italy, memories of the holiday", {}, "family_trip", "T1"],
  [{}, "viaje en familia: recuerdos de las vacaciones", {}, "family_trip", "T1"],
  [{}, "I want a talking head on black with neon drawings", {}, "lightboard", "T1"],
  [{}, "explícame cómo funciona la fotosíntesis en una pizarra", {}, "explainer", "T1"],
  [{}, "turn my powerpoint presentation slides into a video", {}, "slides", "T1"],
  [{}, "a new day, a good start, we add more", {}, null, null],
  [{}, "hello there this is something completely unrelated", {}, null, null],
  [{}, "family trip holiday with tips tricks habits", {}, null, null],
  [{ photos: 3 }, "top 5 tips and tricks to sleep better every night", {}, "quick_tips", "T1"],
  [{ photos: 3 }, "turn my powerpoint presentation slides into a video", {}, null, null],
  [{ decks: 1 }, "top 5 tips and tricks to sleep better", {}, "slides", "A1"],
  [{}, "top 5 tips and tricks to sleep better every night", { chosen: "slides" }, null, null],
  [{}, "top 5 tips and tricks to sleep better every night", { touched: true }, null, null],
  [{}, "top 5 tips and tricks to sleep better every night", { uploading: true }, null, null],
  [{}, "top 5 tips and tricks to sleep better every night", { dismissed: ["quick_tips"] }, null, null],
  [{}, "top 5 tips and tricks to sleep better every night", { available: ["slides"] }, null, null],
  [{ decks: 1 }, "", { available: ["family_trip"] }, null, null],
];
describe("suggestions: the 36 vectors of the server's pure function, ported", () => {
  it.each(VECTORS)("%j %j %j -> %s %s", (att, prompt, kw, tpl, rule) => {
    const got = suggestTemplate({ photos: 0, decks: 0, videos: [], ...att }, prompt, SUG, kw as any);
    expect(got?.template ?? null).toBe(tpl); expect(got?.rule ?? null).toBe(rule);
  });
  it("is deterministic and the line is in the app's language", () => {
    const a = suggestTemplate({ photos: 9, decks: 0, videos: [] }, "x", SUG)!;
    expect(suggestTemplate({ photos: 9, decks: 0, videos: [] }, "x", SUG)).toEqual(a);
    expect(suggestionLine(a, "Family trip", en)).toBe("Looks like a set of memories. Tell it as a story with Family trip?"); expect(suggestionLine({ template: "slides", rule: "A1" }, "Slides to video", en)).toBe("Looks like a presentation. Use Slides to video?");
    expect(suggestionLine({ template: "slides", rule: "A1" }, "Presentación a vídeo", es)).toBe("Parece una presentación. ¿Usar Presentación a vídeo?");
  });
  it("normalise strips accents and punctuation; a short keyword must be the whole word", () => {
    expect(normalise("¡Cómo funciona, la FOTOsíntesis!")).toBe("como funciona la fotosintesis");
    expect(lexicalScores("a new day, we add more", SUG).quick_tips).toBe(0);
  });
  it("the page has no transcript: its facts carry has_speech null, so a lone video is NOT offered Talking head locally (the server's quote does)", () => {
    const f = factsOf({ photos: 0, videos: [{ duration: 45 }], deck: false });
    expect(f.videos).toEqual([{ duration_s: 45, has_speech: null }]);
    expect(suggestTemplate(f, "", SUG)).toBeNull();
    expect(factsOf({ photos: 9, videos: [], deck: false })).toEqual({ photos: 9, decks: 0, videos: [] });
    expect(factsOf({ photos: 0, videos: [], deck: true }).decks).toBe(1);
  });
  it("the suggestion code has no face detection anywhere", () => {
    const src = readFileSync(join(__dirname, "templates.ts"), "utf8").toLowerCase();
    expect(src.replace(/never face detection|no face detection/g, "")).not.toMatch(/\bfaces?\b|facial/);
  });
});

describe("'No thanks' lasts for the session", () => {
  const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };
  it("remembers each template once, in sessionStorage terms", () => {
    const kv = mem();
    expect(readDismissed(kv)).toEqual([]);
    expect(addDismissed("slides", kv)).toEqual(["slides"]); expect(addDismissed("slides", kv)).toEqual(["slides"]); expect(addDismissed("promo", kv)).toEqual(["slides", "promo"]);
    expect(readDismissed(kv)).toEqual(["slides", "promo"]); expect(JSON.parse(kv.getItem(DISMISS_KEY)!)).toEqual(["slides", "promo"]);
    expect(suggestTemplate({ photos: 0, decks: 1, videos: [] }, "", SUG, { dismissed: readDismissed(kv) })).toBeNull();
  });
  it("a private window (storage missing, throwing or full) never breaks the page", () => {
    expect(readDismissed(null)).toEqual([]); expect(addDismissed("slides", null)).toEqual(["slides"]);
    const bad = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("full"); } };
    expect(readDismissed(bad)).toEqual([]); expect(addDismissed("slides", bad)).toEqual(["slides"]);
    expect(readDismissed({ getItem: () => "not json", setItem: () => {} })).toEqual([]);
  });
});
