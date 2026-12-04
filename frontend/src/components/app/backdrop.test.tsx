// R485 (docs/BACKGROUND_PICKER_R485.md): the Background surface drawn against the server's contract: the tiles, the frame shape of the small pictures, the own-picture
// actions and messages, the preview behind the chosen character, accessibility (radio group, one tab stop, labels) and both languages.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { BackdropPanel } from "./BackdropPicker";
import type { BackdropPanelProps } from "./BackdropPicker";
import { AUTO_BACKDROP, parseBackdrop } from "../../lib/backdrop";
import type { BackdropChoice } from "../../lib/backdrop";
import { BACKDROP_FIXTURE } from "../../lib/backdrop.fixture";
import { translate } from "../../lib/i18n";
import { EN, ES } from "../../i18n/catalog";

const caps = parseBackdrop({ backdrop: BACKDROP_FIXTURE })!;
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const own = { media: "0123456789abcdef", from: "upload" as const, url: "blob:mine", w: 3200, h: 800 };
const panel = (choice: BackdropChoice = AUTO_BACKDROP, over: Partial<BackdropPanelProps> = {}) =>
  html(<BackdropPanel caps={caps} choice={choice} aspect="16:9" look="cartoon" presenters={[]} t={en} onChoose={() => {}} onDevice={() => {}} onLibrary={() => {}} onRemove={() => {}} onDone={() => {}} {...over} />);
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;

describe("Background: the tiles", () => {
  it("Automatic first and chosen, the five backdrops with their names, then My own picture: one radio group", () => {
    const m = panel();
    expect(m).toContain('role="radiogroup"'); expect(m).toContain('aria-labelledby="bg-title"'); expect(count(m, /role="radio"/g)).toBe(7);
    const order = ["auto", "office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral", "custom"].map((id) => m.indexOf(`data-bg="${id}"`));
    expect(order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1]))).toBe(true);
    for (const name of ["Automatic", "Office", "Glass meeting room", "Home office", "Loft", "Studio", "My own picture"]) expect(m).toContain(`>${name}<`);
    expect(m).toMatch(/data-bg="auto" aria-checked="true"/); expect(count(m, /aria-checked="true"/g)).toBe(1);
  });
  it("one tab stop in the group: the chosen tile; selection is shown one way", () => {
    const m = panel({ id: "coworking_loft" });
    expect(count(m, /data-bg="[a-z_]+"[^>]*tabindex="0"/g)).toBe(1); expect(m).toMatch(/data-bg="coworking_loft" aria-checked="true" tabindex="0"/); expect(count(m, /bg-tile is-on/g)).toBe(1);
  });
  it("the small pictures carry the video's frame shape", () => {
    for (const aspect of ["16:9", "9:16", "1:1", "4:5"]) expect(count(panel(AUTO_BACKDROP, { aspect }), new RegExp(`class="bg-pic" data-aspect="${aspect}"`, "g"))).toBe(7);
    expect(count(panel(), /<img src="data:image\/jpeg/g)).toBe(5);   // Automatic and an empty own picture are not photos
  });
  it("without My own picture on the server there are six tiles and no own-picture actions", () => {
    const c = parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, custom: { available: false } } })!;
    const m = panel(AUTO_BACKDROP, { caps: c });
    expect(count(m, /role="radio"/g)).toBe(6); expect(m).not.toContain('data-testid="bg-own"');
  });
});

describe("Background: what it does, said plainly", () => {
  it("behind the characters; softly behind text without characters; nothing for the whiteboard", () => {
    expect(panel(AUTO_BACKDROP, { look: "cartoon" })).toContain("Shown behind your characters.");
    expect(panel(AUTO_BACKDROP, { look: "real" })).toContain("Without characters, the background sits softly behind the text scenes.");
    const wb = panel({ id: "studio_neutral" }, { look: "whiteboard" });
    expect(wb).toContain("The Whiteboard look draws on its own paper, so it shows no background."); expect(wb).not.toContain('data-testid="bg-preview"');
    expect(panel(AUTO_BACKDROP, { look: "auto" })).toContain(BACKDROP_FIXTURE.note);
  });
});

describe("Background: my own picture", () => {
  it("chosen without a picture: where to get one, and the rule that it is shown whole", () => {
    const m = panel({ id: "custom" });
    expect(m).toContain('data-testid="bg-device"'); expect(m).toContain('data-testid="bg-library"'); expect(m).not.toContain('data-testid="bg-remove"');
    expect(m).toContain("From this device"); expect(m).toContain("From your library"); expect(m).toContain("never cut or stretched");
  });
  it("with a picture: it is the tile, it can be removed (back to Automatic), and it counts as one attached picture", () => {
    const m = panel({ id: "custom", own });
    expect(m).toMatch(/data-bg="custom" aria-checked="true"/); expect(m).toContain('<img src="blob:mine"'); expect(m).toContain('data-testid="bg-remove"'); expect(m).toContain("Remove my picture");
    expect(m).toContain("Your picture is shown whole: nothing is cut or stretched."); expect(m).toContain("It counts as one attached picture.");
  });
  it("the messages: adding, too small, unreadable, soft; in a live region", () => {
    expect(panel({ id: "custom" }, { busy: true })).toMatch(/role="status" aria-live="polite"[^>]*>Adding your picture…/);
    expect(panel({ id: "custom" }, { busy: true })).toMatch(/data-testid="bg-device" disabled=""/);
    expect(panel(AUTO_BACKDROP, { problem: en("create.bg_too_small", { n: 360 }) })).toContain("This picture is too small for a background. Choose one with at least 360 pixels on its short side.");
    expect(panel({ id: "custom", own }, { soft: true })).toContain("It is a small picture and may look soft.");
  });
});

describe("Background: the preview", () => {
  it("a backdrop behind the chosen character, in the frame's shape, with a text alternative", () => {
    const m = panel({ id: "meeting_glass" }, { aspect: "9:16", presenters: [{ name: "Amara", thumbnail: "data:image/png;base64,AAAA" }] });
    expect(m).toContain('data-testid="bg-preview" data-aspect="9:16"'); expect(m).toContain("aspect-ratio:0.5625");
    expect(m).toContain('aria-label="Preview of the background Glass meeting room behind Amara"'); expect(m).toContain('<img src="data:image/png;base64,AAAA"');
    expect(m).toContain("bg-board"); expect(m).not.toContain('data-testid="bg-whole"');
  });
  it("an own picture is drawn whole over a blurred copy of itself: a very wide strip in a tall frame keeps its shape", () => {
    const m = panel({ id: "custom", own }, { aspect: "9:16" });
    expect(m).toContain("bg-fill bg-fill-blur");
    const st = /data-testid="bg-whole"[^>]*style="([^"]+)"/.exec(m)![1];
    const v = Object.fromEntries(st.split(";").map((x) => x.split(":"))) as Record<string, string>;
    const w = parseFloat(v.width), h = parseFloat(v.height);
    expect(w).toBeGreaterThan(98); expect((w / 100) * (9 / 16) / (h / 100)).toBeCloseTo(4, 1);   // 3200 x 800 stays 4 : 1
    expect(parseFloat(v.left) * 2 + w).toBeCloseTo(100, 1); expect(parseFloat(v.top) * 2 + h).toBeCloseTo(100, 1);
  });
  it("no character chosen: a neutral figure and the words 'a character'", () => {
    const m = panel({ id: "studio_neutral" });
    expect(m).toContain("bg-figure-ph"); expect(m).toContain("behind a character");
  });
  it("Automatic has no preview (we choose the place)", () => { expect(panel()).not.toContain('data-testid="bg-preview"'); });
});

describe("Background: both languages, and the styles", () => {
  it("every string of the control exists in English and Spanish, with the same placeholders", () => {
    const keys = Object.keys(EN).filter((k) => k.startsWith("create.bg_"));
    expect(keys.length).toBe(21);
    for (const k of keys) { expect(ES[k], k).toBeTruthy(); expect((ES[k].match(/\{[a-z]+/g) ?? []).sort()).toEqual((EN[k].match(/\{[a-z]+/g) ?? []).sort()); }
    const m = html(<BackdropPanel caps={caps} choice={{ id: "custom", own }} aspect="16:9" look="cartoon" presenters={[]} t={es} onChoose={() => {}} onDevice={() => {}} onLibrary={() => {}} onRemove={() => {}} onDone={() => {}} />);
    expect(m).toContain("Quitar mi imagen"); expect(m).toContain("Tu imagen se muestra entera: nada se recorta ni se estira."); expect(m).toContain("Desde este dispositivo");
  });
  it("the styles use the theme's tokens (dark mode follows), keep a visible focus ring and fit a 360 px screen", () => {
    const css = readFileSync(new URL("../../styles/backdrop.css", import.meta.url), "utf8");
    expect(css).toContain(".bg-tile:focus-visible { outline: 3px solid var(--focus)");
    expect(css).toMatch(/\.bg-tiles \{[^}]*repeat\(auto-fill, minmax\(5\.25rem, 1fr\)\)/);   // three tiles a row at 360 px (5.25rem = 84 px), more when there is room
    expect(css).toContain("min-height: var(--min-touch)");
    const colours = css.replace(/\/\*[\s\S]*?\*\//g, "").match(/#[0-9a-fA-F]{3,8}\b/g) ?? [];
    expect(colours).toEqual([]);   // no fixed hex colours: surfaces and text come from the tokens
    for (const token of ["var(--surface-3)", "var(--text)", "var(--primary)", "var(--outline)"]) expect(css).toContain(token);
  });
});
