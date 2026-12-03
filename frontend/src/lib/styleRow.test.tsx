// R426 (docs/STYLE_ROW_R426.md): the Style row of the Create settings sheet and the typed `visual_style` request field.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { SettingsSheet } from "../components/app/SettingsSheet";
import type { SettingsSheetProps } from "../components/app/SettingsSheet";
import { AUTO, parseLooks } from "./looks";
import { LOOKS_FIXTURE } from "./looks.fixture";
import { DEFAULT_EXTRA, VISUAL_STYLES, styleRequest } from "./createV2";
import { parseVisualStyleCaps } from "./create";
import { quoteBody } from "./quote";
import { translate } from "./i18n";

describe("styleRequest", () => {
  it("sends nothing when the row is not offered, whatever the person chose or the device asks", () => {
    expect(styleRequest({ style: "documentary" }, { available: false, reduced: true })).toEqual({});
  });
  it("auto and no choice send no style; a named style is sent as chosen", () => {
    expect(styleRequest({}, { available: true, reduced: false })).toEqual({});
    expect(styleRequest({ style: "auto" }, { available: true, reduced: false })).toEqual({});
    for (const s of ["editorial", "documentary", "social"] as const) expect(styleRequest({ style: s }, { available: true, reduced: false })).toEqual({ visual_style: s });
  });
  it("reduced motion goes along with every request while the row is offered (a style stays, its motion goes)", () => {
    expect(styleRequest({}, { available: true, reduced: true })).toEqual({ reduced_motion: true });
    expect(styleRequest({ style: "social" }, { available: true, reduced: true })).toEqual({ visual_style: "social", reduced_motion: true });
  });
  it("the four values are the server's", () => expect(VISUAL_STYLES).toEqual(["auto", "editorial", "documentary", "social"]));
});

describe("capabilities and the quote", () => {
  it("the row is offered only when the server says available: true", () => {
    expect(parseVisualStyleCaps({ available: true, options: [] })).toEqual({ available: true });
    for (const raw of [undefined, null, {}, { available: false }, { available: "true" }, "x"]) expect(parseVisualStyleCaps(raw)).toBeUndefined();
  });
  it("the quote carries the named style so the price token binds to it, and nothing otherwise", () => {
    const base = { minutes: 1, resolution: "1080p", media: [], library: [], clips: [], declaredPhotos: 0, declaredVideos: [] };
    expect(quoteBody({ ...base, visual_style: "documentary" })).toMatchObject({ visual_style: "documentary" });
    expect("visual_style" in quoteBody(base)).toBe(false);
  });
});

const caps = parseLooks({ ...LOOKS_FIXTURE })!;
const props = (over: Partial<SettingsSheetProps> = {}): SettingsSheetProps => ({
  t: (k, p) => translate(k, "en", p), onClose: () => {}, summary: "Now", ctx: { photos: false, deck: false }, looks: caps, choice: AUTO, onChoice: () => {}, isExperimental: () => false, cutoutExperimental: () => false, lookWhy: () => "why", colors: null,
  hasVideo: false, soundOn: true, onSound: () => {}, extra: DEFAULT_EXTRA, onExtra: () => {},
  formats: [{ id: "shorts", label: "Shorts", aspect: "9:16", checked: true }], onFormat: () => {}, lengths: [{ id: "auto", label: "Auto", checked: true }], onLength: () => {}, sizeNote: null,
  languages: [{ id: "en", label: "English" }], language: "auto", onLanguage: () => {}, captions: true, onCaptions: () => {}, coldOpen: false, onColdOpen: () => {}, coldHint: "hint",
  quality: [{ id: "1080p", label: "1080p" }], resolution: "1080p", onResolution: () => {}, moreCredits: false, onReset: () => {}, ...over,
});

describe("settings sheet: the Style row", () => {
  it("is absent unless the server offers it", () => {
    expect(html(<SettingsSheet {...props()} />)).not.toContain('data-testid="style-row"');
  });
  it("shows four options with Auto selected, in English and in Spanish, with a one-line note", () => {
    const m = html(<SettingsSheet {...props({ styleOffered: true })} />);
    expect(m).toContain('data-testid="style-row"');
    for (const w of [">Style<", ">Auto<", ">Editorial<", ">Documentary<", ">Social<", "We pick the look that fits your video."]) expect(m).toContain(w);
    const es = html(<SettingsSheet {...props({ styleOffered: true, t: (k, p) => translate(k, "es", p) })} />);
    for (const w of [">Estilo<", ">Documental<", "Elegimos el aspecto"]) expect(es).toContain(w);
  });
  it("shows the note of the chosen style", () => {
    const m = html(<SettingsSheet {...props({ styleOffered: true, extra: { ...DEFAULT_EXTRA, style: "documentary" } })} />);
    expect(m).toContain("Name strips on pictures and chapter titles.");
  });
});
