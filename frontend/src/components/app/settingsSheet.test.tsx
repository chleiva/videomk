// The ONE Video settings sheet (R363, behind createV2): sections, what shows when, wording EN/ES, reading order, no credit number.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { SettingsSheet } from "./SettingsSheet";
import type { SettingsSheetProps } from "./SettingsSheet";
import { AUTO, parseLooks } from "../../lib/looks";
import type { LookChoice } from "../../lib/looks";
import { LOOKS_FIXTURE } from "../../lib/looks.fixture";
import { chooseTile, DEFAULT_EXTRA } from "../../lib/createV2";
import { translate } from "../../lib/i18n";

const body = {
  ...LOOKS_FIXTURE,
  ingredients: { param: "ingredients", default: "auto", looks: ["real", "whiteboard"], title: "What goes in your video", defaults: { real: ["stock_video", "stock_photo", "own_media"], whiteboard: ["sketch"] },
    options: [
      { id: "stock_video", label: "Stock videos", available: true, locked_with_media: false }, { id: "stock_photo", label: "Stock photos", available: true, locked_with_media: false },
      { id: "own_media", label: "Your photos and videos", available: true, locked_with_media: true }, { id: "sketch", label: "Sketchboard", available: true, locked_with_media: false }],
    mix: { available: true, experimental: true, note: "Mix is experimental: real pictures for what you can see." } },
  sketch_style: { param: "sketch_style", default: "paper", title: "Sketch style", options: [{ id: "paper", label: "Paper", note: "Marker on white paper" }, { id: "night", label: "Night" }, { id: "neon", label: "Neon" }] },
};
const caps = parseLooks(body)!;
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const none = { photos: false, deck: false }, media = { photos: true, deck: false };

const props = (over: Partial<SettingsSheetProps> = {}): SettingsSheetProps => ({
  t: en, onClose: () => {}, summary: "Now: Shorts · about 30 s", ctx: none, looks: caps, choice: AUTO, onChoice: () => {}, isExperimental: (l) => l === "cartoon", cutoutExperimental: (id) => id === "person", lookWhy: () => "why", colors: null,
  hasVideo: false, soundOn: true, onSound: () => {}, extra: DEFAULT_EXTRA, onExtra: () => {},
  formats: [{ id: "shorts", label: "Shorts", aspect: "9:16", checked: true }, { id: "youtube", label: "YouTube", aspect: "16:9", checked: false }, { id: "ig", label: "Instagram", aspect: "4:5", checked: false }],
  onFormat: () => {}, lengths: [{ id: "auto", label: "Auto", checked: true, detail: <span>about 30 s</span> }, { id: "1", label: "1 min", checked: false }, { id: "12", label: "12 min", checked: false, disabled: true }], onLength: () => {}, sizeNote: null,
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], language: "auto", onLanguage: () => {},
  captions: true, onCaptions: () => {}, coldOpen: false, onColdOpen: () => {}, coldHint: "hint",
  quality: [{ id: "1080p", label: "1080p" }, { id: "4k", label: "4K" }], resolution: "1080p", onResolution: () => {}, moreCredits: false, onReset: () => {}, ...over,
});
const sheet = (over: Partial<SettingsSheetProps> = {}) => html(<SettingsSheet {...props(over)} />);
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;
const pick = (look: Parameters<typeof chooseTile>[1], ctx = none, base: LookChoice = AUTO) => chooseTile(base, look, caps, ctx);

describe("settings sheet: shape", () => {
  it("is ONE modal dialog with a title, Done, a live summary and four jump chips; focus goes to the title", () => {
    const m = sheet();
    expect(count(m, /role="dialog"/g)).toBe(1); expect(m).toContain('aria-modal="true"'); expect(m).toContain('aria-labelledby="vs-title"');
    expect(m).toMatch(/id="vs-title"[^>]*data-autofocus/); expect(m).toContain(">Video settings<"); expect(m).toContain(">Done<");
    expect(m).toMatch(/data-testid="settings-live"[^>]*>Now: Shorts · about 30 s</); expect(m).toContain('role="status"');
    expect(count(m, /class="vs-jump-chip"/g)).toBe(4);
  });
  it("sections come in the spec order: Look, (recording), Size and length, Sound, Extras", () => {
    const m = sheet({ hasVideo: true, choice: pick("sketch") });
    const at = ["vs-sec-look", "vs-sec-recording", "vs-sec-size", "vs-sec-sound", "vs-sec-extras"].map((id) => m.indexOf(`id="${id}"`));
    expect(at.every((n) => n > 0)).toBe(true); expect([...at].sort((a, b) => a - b)).toEqual(at);
  });
  it("jump chips come before the sections and sit under the summary line (reading order)", () => {
    const m = sheet();
    expect(m.indexOf("vs-title")).toBeLessThan(m.indexOf("vs-live")); expect(m.indexOf("vs-live")).toBeLessThan(m.indexOf("vs-jump")); expect(m.indexOf("vs-jump")).toBeLessThan(m.indexOf("vs-sec-look"));
  });
});

describe("settings sheet: Look", () => {
  it("five tiles as a radio group, Auto selected, Mix its own tile, no Experimental chip on any look (R511, owner 4 Dec 2026)", () => {
    const m = sheet();
    expect(m).toContain('role="radiogroup"'); expect(count(m, /data-tile="/g)).toBe(5);
    expect(["auto", "real", "sketch", "mix", "cartoon"].map((id) => m.indexOf(`data-tile="${id}"`)).every((n, i, a) => n > 0 && (i === 0 || n > a[i - 1]))).toBe(true);
    expect(m).toMatch(/data-tile="auto"[^>]*aria-checked="true"/); expect(count(m, /aria-checked="true"/g)).toBeGreaterThanOrEqual(1);
    expect(count(m, /class="vs-exp"/g)).toBe(0); expect(m).not.toContain("Experimental"); expect(m).toContain(">Sketch<"); expect(m).not.toContain("Whiteboard");
    expect(m).toContain("We choose the mix from your idea");
  });
  it("no ingredient chips, style or cast under Auto", () => {
    const m = sheet();
    expect(m).not.toContain('data-testid="ingredients"'); expect(m).not.toContain('data-testid="sketch-style"'); expect(m).not.toContain('data-testid="cast"');
  });
  it("Real: ingredient chips as checkboxes with the defaults ticked, no style", () => {
    const m = sheet({ choice: pick("real") });
    expect(m).toContain('data-testid="ingredients"'); expect(count(m, /type="checkbox"[^>]*checked/g)).toBeGreaterThanOrEqual(2); expect(m).not.toContain('data-testid="sketch-style"');
    expect(m).toContain("What goes in your video");
  });
  it("own media is dimmed with the reason until media is attached, then locked on with its reason", () => {
    const off = sheet({ choice: pick("real") });
    expect(off).toMatch(/data-ingredient="own_media"[\s\S]*?Add photos or videos first/);
    const on = sheet({ choice: pick("real", media), ctx: media });
    expect(on).toMatch(/data-ingredient="own_media"[\s\S]*?On while your media is attached/);
  });
  it("Sketch: the style swatches (Paper, Night, Neon as radios, Paper selected) and a preview, and the last-ingredient line", () => {
    const m = sheet({ choice: pick("sketch") });
    expect(m).toContain('data-testid="sketch-style"'); expect(count(m, /data-style="/g)).toBe(3); expect(m).toMatch(/data-style="paper"[^>]*|aria-checked="true"[^>]*data-style="paper"/);
    expect(m).toContain("vs-prev-paper"); expect(m).toContain("Keep at least one ingredient"); expect(m).toContain("Marker on white paper");
  });
  it("a chosen neon style draws the neon preview", () => {
    expect(sheet({ choice: { ...pick("sketch"), sketch_style: "neon" } })).toContain("vs-prev-neon");
  });
  it("Mix: the ingredients and the style; the server's 'Mix is experimental' note is not shown (R511)", () => {
    const m = sheet({ choice: pick("mix") });
    expect(m).not.toContain('data-testid="mix-note"'); expect(m).not.toContain("Mix is experimental"); expect(m).toContain('data-testid="ingredients"'); expect(m).toContain('data-testid="sketch-style"');
    expect(m).toMatch(/data-tile="mix"[^>]*aria-checked="true"/);
  });
  it("Cartoon: the cast row and the board switch, no ingredients", () => {
    const m = sheet({ choice: { look: "cartoon", cast: "auto", extras: [] } });
    expect(m).toContain('data-testid="cast"'); expect(m).toContain("Hand-drawn board"); expect(m).not.toContain('data-testid="ingredients"');
  });
  it("a tile blocked by something the person can fix stays, dimmed, with the reason", () => {
    const m = sheet({ ctx: { photos: false, deck: true }, lookWhy: (s) => (s === "deck" ? "Not made from a presentation" : "x") });
    expect(m).toMatch(/data-tile="sketch"[^>]*aria-disabled="true"/); expect(m).toContain("Not made from a presentation");
  });
  it("a server without ingredients still draws the four tiles and no Mix", () => {
    const m = sheet({ looks: parseLooks(LOOKS_FIXTURE)!, choice: AUTO });
    expect(count(m, /data-tile="/g)).toBe(4); expect(m).not.toContain('data-tile="mix"');
  });
  it("an older server (no looks): the Colors row stays in Look, no tiles", () => {
    const m = sheet({ looks: undefined, colors: { title: "Colors", value: "auto", options: [{ id: "auto", label: "Auto" }, { id: "paper", label: "Paper" }], onChange: () => {} } });
    expect(m).not.toContain("data-tile="); expect(m).toContain('data-testid="colors"');
  });
});

describe("settings sheet: Your recording", () => {
  it("absent without a video", () => { expect(sheet()).not.toContain('data-testid="recording"'); });
  it("with a video: keep the sound; no cut-out under Auto or Real", () => {
    const m = sheet({ hasVideo: true });
    expect(m).toContain('data-testid="recording"'); expect(m).toContain("Keep the original sound"); expect(m).not.toContain('data-testid="cutout"');
    expect(sheet({ hasVideo: true, choice: pick("real") })).not.toContain('data-testid="cutout"');
  });
  it("with a video and a sketchboard: cut-out Off / Cut out / Person, split layout, all live; Experimental only where the server says so", () => {
    const m = sheet({ hasVideo: true, choice: pick("sketch") });
    const cut = m.slice(m.indexOf('data-testid="cutout"'), m.indexOf("vs-sec-size"));
    expect(m).toContain('data-testid="cutout"'); expect(m).toContain(">Off<"); expect(m).toContain(">Cut out<"); expect(m).toMatch(/Person<small>Experimental<\/small>/); expect(m).toContain("Video beside the board");
    expect(m).not.toContain("Coming soon"); expect(count(cut, /disabled=""/g)).toBe(0);
    expect(cut).not.toMatch(/Cut out<small>/);
    const keyToo = sheet({ hasVideo: true, choice: pick("sketch"), cutoutExperimental: () => true });
    expect(keyToo).toMatch(/Cut out<small>Experimental<\/small>/);
    expect(sheet({ hasVideo: true, choice: pick("sketch"), cutoutExperimental: () => false })).not.toMatch(/Person<small>/);
  });
});

describe("settings sheet: Size and length, Sound, Extras", () => {
  it("format tiles with a glyph and length chips with Auto first; a limited length stays, dimmed", () => {
    const m = sheet();
    expect(count(m, /data-format="/g)).toBe(3); expect(m).toMatch(/aria-checked="true"[^>]*data-length="auto"/); expect(m).toContain("about 30 s"); expect(m).toMatch(/aria-disabled="true"[^>]*data-length="12"/);
    expect(m.indexOf("data-format")).toBeLessThan(m.indexOf("data-length"));
  });
  it("a platform limit is one calm line", () => { expect(sheet({ sizeNote: "YouTube allows up to 12 min." })).toContain("YouTube allows up to 12 min."); });
  it("Sound: narration language first, Voice chosen for you, Music Auto / Off are live", () => {
    const m = sheet();
    const s = m.slice(m.indexOf('id="vs-sec-sound"'), m.indexOf('id="vs-sec-extras"'));
    expect(s.indexOf("Narration language")).toBeLessThan(s.indexOf("Voice")); expect(s).toContain("Chosen for you"); expect(s).toContain(">Auto<"); expect(s).toContain(">Off<");
    expect(count(s, /disabled=""/g)).toBe(0); expect(s).not.toContain("Coming soon");
  });
  it("Extras: subtitles, best moment, quality, reset; 4K says 'uses more credits' with no number", () => {
    const m = sheet({ moreCredits: true, resolution: "4k" });
    expect(m).toContain("Subtitles"); expect(m).toContain("Start with the best moment"); expect(m).toContain("4K uses more credits and takes longer."); expect(m).toContain("Reset to suggested");
    expect(m).not.toMatch(/\d\s*[x×]/); expect(m).not.toMatch(/\d+ credits/);
    expect(sheet()).not.toContain("uses more credits");
  });
  it("the cut-out note never carries a number either", () => { for (const k of ["cx2.cut.note", "cx2.extras.4k"]) for (const l of [en, es]) expect(l(k)).not.toMatch(/\d+\s*(x|×|créditos|credits)/); });
});

describe("settings sheet: Spanish and accessibility", () => {
  it("draws in Spanish", () => {
    const m = sheet({ t: es, hasVideo: true, choice: pick("sketch") });
    for (const w of ["Ajustes del video", "Listo", "Estilo", "Boceto", "Mixto", "Tu grabación", "Tamaño y duración", "Sonido", "Extras", "Mantener el sonido original", "Mostrarme en la pizarra", "Recortar", "Persona", "Restablecer lo sugerido", "Idioma de la narración"]) expect(m).toContain(w);
    expect(m).not.toContain("Video settings");
  });
  it("every EN key of the sheet has its Spanish twin (no English leaks)", () => {
    for (const k of ["cx2.title", "cx2.done", "cx2.sec.look", "cx2.look.note.auto", "cx2.look.note.mix", "cx2.ing.last", "cx2.style.paper", "cx2.cut.split", "cx2.extras.4k", "cx2.dupes", "cx2.coach", "cx2.chip.a11y", "settings.better_title"]) expect(translate(k, "es")).not.toBe(translate(k, "en"));
  });
  it("groups have labels, selection is spoken (aria-checked), dimmed items have a described reason", () => {
    const m = sheet({ choice: pick("sketch") });
    expect(m).toContain('aria-label="Look"'); expect(m).toContain('aria-labelledby="vs-fmt-l"'); expect(m).toContain('aria-labelledby="vs-len-l"'); expect(m).toContain('aria-labelledby="vs-style-l"');
    expect(m).toMatch(/data-ingredient="own_media"[\s\S]*?aria-describedby="vs-ing-own_media"/);
  });
  it("no credit number anywhere on the sheet", () => { expect(sheet({ hasVideo: true, choice: pick("mix") })).not.toMatch(/\b\d+ credits?\b/i); });
});

describe("settings sheet: Polish my voice (R378)", () => {
  it("is in Sound, only when the video includes the person's own recording (polishOffered), with one short line", () => {
    const m = sheet({ hasVideo: true, polishOffered: true });
    const sound = m.slice(m.indexOf('id="vs-sec-sound"'), m.indexOf('id="vs-sec-extras"'));
    expect(sound).toContain('data-testid="polish-row"'); expect(sound).toContain("Polish my voice"); expect(sound).toContain("Cleaner, even, broadcast-level sound");
    expect(sound).toMatch(/id="vs-polish"[^>]*role="switch"/); expect(sound).toMatch(/for="vs-polish"/); expect(sound).toContain('aria-describedby="vs-polish-h"');
    expect(sound.indexOf("music-row")).toBeLessThan(sound.indexOf("polish-row"));
  });
  it("is absent without a video, without the server flag, or when the sound is not kept", () => {
    expect(sheet()).not.toContain("polish-row");
    expect(sheet({ hasVideo: true })).not.toContain("polish-row");
    expect(sheet({ hasVideo: true, polishOffered: false })).not.toContain("Polish my voice");
  });
  it("reflects the choice and reads in Spanish", () => {
    expect(sheet({ hasVideo: true, polishOffered: true, extra: { ...DEFAULT_EXTRA, polish: true } })).toMatch(/id="vs-polish"[^>]*checked=""/);
    expect(sheet({ hasVideo: true, polishOffered: true })).not.toMatch(/id="vs-polish"[^>]*checked=""/);
    const m = sheet({ t: es, hasVideo: true, polishOffered: true });
    expect(m).toContain("Mejorar mi voz"); expect(m).toContain("Sonido más limpio, parejo y de nivel profesional");
  });
});

describe("settings sheet: Experimental label and Trim pauses and fillers (R388)", () => {
  const snd = (m: string) => m.slice(m.indexOf('id="vs-sec-sound"'), m.indexOf('id="vs-sec-extras"'));
  it("labels Polish my voice Experimental (EN and ES)", () => {
    const en = snd(sheet({ hasVideo: true, polishOffered: true }));
    expect(en).toMatch(/Polish my voice<small class="vs-exp">Experimental<\/small>/);
    expect(snd(sheet({ t: es, hasVideo: true, polishOffered: true }))).toMatch(/Mejorar mi voz<small class="vs-exp">Experimental<\/small>/);
  });
  it("shows the tighten sub-switch only when tightenOffered, with one honest line", () => {
    expect(snd(sheet({ hasVideo: true, polishOffered: true }))).not.toContain("tighten-row");
    const m = snd(sheet({ hasVideo: true, polishOffered: true, tightenOffered: true }));
    expect(m).toContain('data-testid="tighten-row"'); expect(m).toContain("Trim pauses and fillers"); expect(m).toContain("Cuts long pauses and words like um and eh");
    expect(m).toMatch(/id="vs-tighten"[^>]*role="switch"/); expect(m.indexOf("polish-row")).toBeLessThan(m.indexOf("tighten-row"));
    const e = snd(sheet({ t: es, hasVideo: true, polishOffered: true, tightenOffered: true }));
    expect(e).toContain("Recortar pausas y muletillas"); expect(e).toContain("Corta pausas largas y palabras como um y eh");
    expect(snd(sheet({ hasVideo: true, polishOffered: true, tightenOffered: true, extra: { ...DEFAULT_EXTRA, tighten: true } }))).toMatch(/id="vs-tighten"[^>]*checked=""/);
  });
});

describe("settings sheet: Soften skin (R392)", () => {
  it("is under Your recording, only when softenOffered, with the Experimental label and one short line", () => {
    const m = sheet({ hasVideo: true, softenOffered: true });
    const rec = m.slice(m.indexOf('id="vs-sec-recording"'), m.indexOf('id="vs-sec-size"'));
    expect(rec).toContain('data-testid="soften-row"'); expect(rec).toContain("Soften skin"); expect(rec).toContain("Experimental"); expect(rec).toContain("Gentle skin smoothing, natural look");
    expect(rec).toMatch(/id="vs-soften"[^>]*role="switch"/); expect(rec).toContain('aria-describedby="vs-soften-h"');
  });
  it("is absent without the server flag, and reflects the choice and reads in Spanish", () => {
    expect(sheet({ hasVideo: true })).not.toContain("soften-row");
    expect(sheet({ hasVideo: true, softenOffered: true, extra: { ...DEFAULT_EXTRA, soften: true } })).toMatch(/id="vs-soften"[^>]*checked=""/);
    expect(sheet({ hasVideo: true, softenOffered: true })).not.toMatch(/id="vs-soften"[^>]*checked=""/);
    const m = sheet({ t: es, hasVideo: true, softenOffered: true });
    expect(m).toContain("Suavizar piel"); expect(m).toContain("Suavizado discreto, aspecto natural");
  });
});

describe("settings sheet: Motion (R530)", () => {
  it("says in plain words what each motion style does, without promising cuts on the beat; EN and ES", () => {
    const calm = sheet({ motionOffered: true });
    expect(calm).toContain('data-testid="motion-note"'); expect(calm).toContain("Gentle, steady motion.");
    const dynamic = sheet({ motionOffered: true, extra: { ...DEFAULT_EXTRA, motion: "dynamic" } });
    expect(dynamic).toContain("text that springs in on every scene"); expect(dynamic).toContain("Your own clips and recordings stay as filmed"); expect(dynamic).toContain("a recording gets only the pop captions");
    expect(dynamic).not.toMatch(/on the beat/i);
    const esm = sheet({ t: es, motionOffered: true, extra: { ...DEFAULT_EXTRA, motion: "dynamic" } });
    expect(esm).toContain("Tus propios clips y grabaciones no cambian");
    expect(sheet()).not.toContain('data-testid="motion-note"');
  });
  it("greys Dynamic out only when the device asks for reduced motion, and says why (R530)", () => {
    const red = sheet({ motionOffered: true, motionReduced: true });
    expect(red).toMatch(/<button[^>]*aria-disabled="true"[^>]*disabled=""[^>]*>Dynamic/);
    expect(red).toContain("Your device asks for reduced motion, so your video is made Calm.");
    expect(sheet({ motionOffered: true })).not.toContain('aria-disabled="true" disabled="" class="vm-seg-item">Dynamic');
  });
});
