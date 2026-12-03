// R398: the template UI as drawn (static markup): the entry link, the gallery grid and the detail, the Experimental tag, the strip with Change this, the slot tiles, the suggestion line, the notes; EN and ES,
// semantics (real buttons, a named list, role=status), 44 px targets and reduced motion in the CSS, and the quote client's template error. Rules are in lib/templates.test.ts.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup as html } from "react-dom/server";
import { ExpTag, PreviewSlot, SlotTiles, StartFromLink, SuggestionLine, TemplateDetail, TemplateGallery, TemplateNote, TemplateStrip } from "./Templates";
import { SettingsSheet } from "./SettingsSheet";
import type { SettingsSheetProps } from "./SettingsSheet";
import { emptyAttachSlots, parseTemplates } from "../../lib/templates";
import type { TplItem } from "../../lib/templates";
import { parseBrief } from "../../lib/create";
import { QuoteClient, quoteReduce, quoteStart } from "../../lib/quote";
import { DEFAULT_EXTRA } from "../../lib/createV2";
import { AUTO } from "../../lib/looks";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const CAT = JSON.parse(readFileSync(join(__dirname, "../../../../backend/lambdas/common/data/templates_catalog.json"), "utf8")) as { templates: any[] };
const items = (lang: "en" | "es", preview: any = { image: null, loop: null, placeholder: true }): TplItem[] => parseTemplates({
  enabled: true, items: CAT.templates.map((t) => ({ id: t.id, version: 1, order: t.order, name: t.name[lang], promise: t.promise[lang], gated: false, experimental: !!t.experimental, slots: t.slots.map((s: any) => ({ id: s.id, kind: s.kind, required: s.required, min: s.min, max: s.max, label: s.label[lang] })), settings: t.settings, changeable: t.changeable, scaffold: t.scaffold[lang], keywords: [], preview })),
})!.items;
const EN = items("en"), ES = items("es");
const aspect = (a: string) => (a === "16:9" ? "Landscape" : a === "9:16" ? "Vertical" : a);
const noop = () => {};
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;
const gallery = (list = EN, t = en, startId?: string) => html(<TemplateGallery items={list} t={t} aspectName={aspect} onUse={noop} onClose={noop} startId={startId} />);

describe("the entry", () => {
  it("a quiet link with its words in EN and ES, a real button", () => {
    expect(html(<StartFromLink t={en} onOpen={noop} />)).toMatch(/<button type="button" class="tpl-start"[^>]*>.*Start from a template<\/button>/);
    expect(html(<StartFromLink t={es} onOpen={noop} />)).toContain("Empezar desde una plantilla");
  });
});

describe("the gallery sheet", () => {
  it("one modal dialog titled Start from..., a named list of six cards that are real buttons", () => {
    const m = gallery();
    expect(count(m, /role="dialog"/g)).toBe(1); expect(m).toContain('aria-modal="true"'); expect(m).toContain(">Start from…<");
    expect(m).toContain('aria-label="Templates"'); expect(count(m, /<li>/g)).toBe(EN.length); expect(count(m, /<button type="button" class="tpl-card"/g)).toBe(EN.length);
    expect(m).toContain("A template sets the settings. You write only the content.");
  });
  it("each card shows the name and the promise (its accessible name), the drawing is decorative", () => {
    const m = gallery();
    expect(m).toMatch(/data-testid="tpl-card-family_trip"[\s\S]*?Family trip[\s\S]*?Your photos and clips, told as a story/);
    expect(m).not.toMatch(/<img[^>]*alt="[^"]+"/);
    expect(m).toContain('aria-hidden="true"');
  });
  it("the Experimental tag is on Talking head on black and on no other template (the same small tag as the look tiles)", () => {
    const m = gallery();
    expect(count(m, /data-testid="tpl-exp-/g)).toBe(1); expect(m).toContain('data-testid="tpl-exp-lightboard"'); expect(m).toContain('class="vs-exp"'); expect(m).toContain(">Experimental<");
    expect(html(<ExpTag t={es} id="x" />)).toContain(">Experimental<");
  });
  it("Spanish names, promises and title", () => {
    const m = gallery(ES, es);
    expect(m).toContain(">Empezar desde…<"); expect(m).toContain("Tú hablando sobre negro"); expect(m).toContain("Una plantilla fija los ajustes.");
  });
  it("a real still replaces the placeholder drawing", () => {
    const m = gallery(items("en", { image: "https://cdn.example/lb.jpg", loop: null, placeholder: false }));
    expect(count(m, /<img class="tpl-img" src="https:\/\/cdn.example\/lb.jpg" alt=""/g)).toBe(EN.length);
  });
});

describe("the template detail", () => {
  it("title is the template; preview slot says coming soon for a placeholder; what you need, what it sets, example, Use this template and Cancel", () => {
    const m = gallery(EN, en, "lightboard");
    expect(m).toContain(">Talking head on black<"); expect(m).toContain('data-testid="tpl-preview"'); expect(m).toContain("Preview coming soon");
    expect(m).toMatch(/data-testid="tpl-needs"[\s\S]*?A video of you talking[\s\S]*?Your name \(optional\)[\s\S]*?Your role \(optional\)/);
    expect(m).toMatch(/data-testid="tpl-sets"[\s\S]*?Look[\s\S]*?Sketchboard · Neon[\s\S]*?Cut me out[\s\S]*?Person/);
    expect(m).toContain("Use my recording. Show what I say next to me and keep my voice."); expect(m).toContain(">Use this template<"); expect(m).toContain(">Cancel<"); expect(m).toContain(">Experimental<");
    expect(m).toContain("Change anything you like, or ask for it in words.");
  });
  it("Spanish detail", () => {
    const m = gallery(ES, es, "family_trip");
    expect(m).toContain(">Usar esta plantilla<"); expect(m).toContain(">Cancelar<"); expect(m).toContain("Necesitas"); expect(m).toContain("Vista previa próximamente");
  });
  it("a loop preview has a pause control; a placeholder has none; the loop is muted and hidden from screen readers", () => {
    const real = items("en", { image: "https://cdn.example/a.jpg", loop: "https://cdn.example/a.mp4", placeholder: false })[0];
    const m = html(<PreviewSlot item={real} t={en} />);
    expect(m).toContain("<video"); expect(m).toContain("muted"); expect(m).toContain('aria-hidden="true"'); expect(m).toContain(">Pause preview<"); expect(m).toContain("Preview of Talking head on black");
    expect(html(<PreviewSlot item={EN[0]} t={en} />)).not.toContain("<video");
    expect(html(<PreviewSlot item={EN[0]} t={en} />)).not.toContain("Pause preview");
  });
  it("the detail alone (direct): Back goes to the grid", () => {
    expect(html(<TemplateDetail item={EN[2]} t={en} aspectName={aspect} onUse={noop} onBack={noop} onCancel={noop} />)).toContain(">Back<");
  });
});

describe("the Create screen pieces", () => {
  it("the strip says Started from, the Experimental tag, Remove template, and at most three Change this rows that name their field", () => {
    const m = html(<TemplateStrip item={EN[0]} t={en} fieldLabel={(f) => en(`tpl.field.${f}`)} onChange={noop} onRemove={noop} />);
    expect(m).toContain("Started from Talking head on black"); expect(m).toContain(">Experimental<"); expect(m).toContain(">Remove template<");
    expect(m).toContain('role="group" aria-label="Change this"'); expect(count(m, /class="tpl-chg"/g)).toBe(3); expect(m).toContain("Change: Sketch style"); expect(m).toContain("Change: Cut me out"); expect(m).toContain("Change: Music");
    expect(m).toContain("Music: Off · Background: Black with neon drawings");   // R409: what will be used, in plain words
    for (const it of EN) expect(count(html(<TemplateStrip item={it} t={en} fieldLabel={(f) => f} onChange={noop} onRemove={noop} />), /class="tpl-chg"/g)).toBeLessThanOrEqual(3);
  });
  it("the strip of a template that is not Experimental has no tag", () => {
    expect(html(<TemplateStrip item={EN[1]} t={en} fieldLabel={(f) => f} onChange={noop} onRemove={noop} />)).not.toContain("Experimental");
  });
  it("slot tiles: a dashed button with the slot's own label, for the empty required attach slots only", () => {
    const m = html(<SlotTiles slots={emptyAttachSlots(EN[0], { photos: 0, videos: 0, total: 0, deck: false, text: "" })} t={en} onAdd={noop} />);
    expect(m).toContain('data-testid="tpl-slot-video"'); expect(m).toContain("A video of you talking"); expect(m).toContain('aria-label="Add: A video of you talking"');
    expect(html(<SlotTiles slots={[]} t={en} onAdd={noop} />)).toBe("");
  });
  it("the suggestion line: polite status, the words, Use and No thanks (EN and ES), no autofocus", () => {
    const m = html(<SuggestionLine line="Looks like a presentation. Use Slides to video?" t={en} onUse={noop} onNo={noop} />);
    expect(m).toContain('role="status"'); expect(m).toContain("Looks like a presentation. Use Slides to video?"); expect(m).toContain(">Use<"); expect(m).toContain(">No thanks<"); expect(m).not.toContain("autofocus");
    const e = html(<SuggestionLine line="Parece una presentación. ¿Usar Presentación a vídeo?" t={es} onUse={noop} onNo={noop} />);
    expect(e).toContain(">Usar<"); expect(e).toContain(">No, gracias<");
  });
  it("one quiet line for notes and for what is missing", () => {
    expect(html(<TemplateNote text="You set the length yourself, so I kept it." />)).toContain('data-testid="tpl-notes"');
    expect(html(<TemplateNote tone="block" text="Fill in [topic], then create." />)).toContain('data-testid="tpl-block"');
  });
});

describe("the settings sheet while a template is chosen", () => {
  const base = (over: Partial<SettingsSheetProps> = {}): SettingsSheetProps => ({
    t: en, onClose: noop, summary: "x", ctx: { photos: false, deck: false }, choice: AUTO, onChoice: noop, isExperimental: () => false, cutoutExperimental: () => false, lookWhy: () => "", colors: null,
    hasVideo: false, soundOn: true, onSound: noop, extra: DEFAULT_EXTRA, onExtra: noop, formats: [], onFormat: noop, lengths: [], onLength: noop, languages: [], language: "auto", onLanguage: noop,
    captions: true, onCaptions: noop, coldOpen: false, onColdOpen: noop, coldHint: "", quality: [], resolution: "1080p", onResolution: noop, moreCredits: false, onReset: noop, ...over,
  });
  it("without the new props the sheet is exactly what it was; with `top` the started-from row sits first in the body", () => {
    const plain = html(<SettingsSheet {...base()} />);
    expect(html(<SettingsSheet {...base({ top: undefined, jumpTo: undefined })} />)).toBe(plain);
    const m = html(<SettingsSheet {...base({ top: <div data-testid="tpl-top">Started from X</div> })} />);
    expect(m.indexOf("tpl-top")).toBeGreaterThan(m.indexOf("vs-body")); expect(m.indexOf("tpl-top")).toBeLessThan(m.indexOf("vs-sec-look"));
  });
});

describe("the request check and the quote say template errors", () => {
  it("the check keeps a 400 template_* answer as its own outcome (it used to count as ok)", () => {
    expect(parseBrief(400, { code: "template_slot_missing", message: "This template needs: A video of you talking.", slot: "video" })).toEqual({ status: "template_error", code: "template_slot_missing", message: "This template needs: A video of you talking." });
    expect(parseBrief(400, { message: "boom" })).toEqual({ status: "ok" });
    expect(parseBrief(200, { status: "ok", template: { id: "lightboard", notes: [{ key: "template_hard_kept", text: "Kept." }] } })).toMatchObject({ status: "ok", template: { id: "lightboard", notes: [{ text: "Kept." }] } });
    expect(parseBrief(200, { status: "ok" })).toEqual({ status: "ok" });
  });
  it("the quote state keeps the template error of the request on screen and clears it on the next ask", () => {
    let s = quoteReduce(quoteStart, { type: "ask", key: "a" });
    s = quoteReduce(s, { type: "fail", key: "a", templateError: { code: "template_unknown", message: "That template is not available." } });
    expect(s.templateError).toEqual({ code: "template_unknown", message: "That template is not available." }); expect(s.phase).toBe("error");
    expect("templateError" in quoteReduce(s, { type: "ask", key: "b" })).toBe(false);
    expect("templateError" in quoteReduce(quoteStart, { type: "fail", key: "x" })).toBe(false);
  });
  it("the client reads the 400 body of a template error from the network layer", async () => {
    const c = new QuoteClient({ post: async () => ({ ok: false, status: 400, body: { code: "template_version_old", message: "Updated.", current_version: 2 } }), setTimer: (fn) => { fn(); return 1; }, clearTimer: () => {} }, 0);
    c.ask({ x: 1 }); await c.flush();
    expect(c.snapshot().templateError).toEqual({ code: "template_version_old", message: "Updated." });
    const d = new QuoteClient({ post: async () => ({ ok: false, status: 400, body: { message: "other" } }), setTimer: (fn) => { fn(); return 1; }, clearTimer: () => {} }, 0);
    d.ask({ y: 1 }); await d.flush();
    expect("templateError" in d.snapshot()).toBe(false);
  });
});

describe("CSS: 44 px targets, tokens only, reduced motion", () => {
  const css = readFileSync(join(__dirname, "../../styles/templates.css"), "utf8");
  const rule = (sel: string) => css.split("\n").find((l) => l.startsWith(sel + " {") || l.startsWith(sel + ", ")) ?? "";
  it("every control class is at least --min-touch tall", () => {
    for (const sel of [".tpl-start", ".tpl-card", ".tpl-back", ".tpl-remove", ".tpl-chg", ".tpl-slot", ".tpl-pause", ".tpl-reset"]) expect(rule(sel), sel).toContain("min-height: var(--min-touch)");
    expect(css).toMatch(/\.tpl-sug-use, \.tpl-sug-no \{[^}]*min-height: var\(--min-touch\)/);
  });
  it("no raw colours, and the fade is switched off under prefers-reduced-motion", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,6}\b/);
    expect(css).toMatch(/prefers-reduced-motion: reduce\) \{ \.tpl-suggest \{ animation: none; \} \}/);
    expect(css).toContain("focus-visible");
  });
});
