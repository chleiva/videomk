// R485 (docs/BACKGROUND_PICKER_R485.md): the Background surface drawn against the server's contract: the tiles, the frame shape of the small pictures, the own-picture
// actions and messages, the preview behind the chosen character, accessibility (radio group, one tab stop, labels) and both languages.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { BackdropPanel, revealTarget } from "./BackdropPicker";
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

// R485b: what the first look in a real browser (QA, 4 Dec 2026) found; screenshots in docs/media/r485b/.
describe("Background: found in the browser (R485b)", () => {
  const css = readFileSync(new URL("../../styles/backdrop.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rule = (sel: string) => { const i = css.indexOf(`${sel} {`); expect(i, sel).toBeGreaterThanOrEqual(0); return css.slice(i, css.indexOf("}", i)); };
  it("a wide video's small picture IS 16:9 (it was 93 x 72: a fixed height cut the sides off); tall and square shapes keep one height", () => {
    const pic = rule(".bg-pic");
    expect(pic).toContain("aspect-ratio: 16 / 9"); expect(pic).not.toMatch(/[^-]height:/);
    const img = rule(".bg-pic img, .bg-pic .look-ph");
    expect(img).toContain("width: 100%"); expect(img).toContain("height: 100%"); expect(img).toContain("object-fit: cover");
    const tall = rule('.bg-pic[data-aspect="9:16"], .bg-pic[data-aspect="1:1"], .bg-pic[data-aspect="4:5"]');
    expect(tall).toContain("aspect-ratio: auto"); expect(tall).toContain("height: 4.5rem");
    for (const [a, r] of [["9:16", "9 / 16"], ["1:1", "1"], ["4:5", "4 / 5"]]) {
      const one = rule(`.bg-pic[data-aspect="${a}"] img, .bg-pic[data-aspect="${a}"] .look-ph`);
      expect(one).toContain(`aspect-ratio: ${r};`); expect(one).toContain("width: auto"); expect(one).toContain("max-width: 100%");
    }
  });
  it("the chosen character stands on the floor row: the face has a body under it (a face alone floated in the air)", () => {
    const m = panel({ id: "meeting_glass" }, { presenters: [{ name: "Amara", thumbnail: "data:image/png;base64,AAAA" }] });
    expect(m).toMatch(/class="bg-figure"[^>]*><img src="data:image\/png;base64,AAAA"[^>]*><span class="bg-body"><\/span><\/span>/);
    expect(rule(".bg-body")).toContain("flex: 1 1 auto");   // the body fills the figure box down to its bottom edge, which is the server's ground line
    expect(rule(".bg-figure img")).toContain("flex: none");
    expect(panel({ id: "meeting_glass" })).not.toContain("bg-body");   // no character chosen: the neutral figure, as before
  });
  it("a look without characters (Real) shows the picture softly behind text: no character and no board that the video will not have", () => {
    const m = panel({ id: "home_office_cosy" }, { look: "real", presenters: [{ name: "Amara", thumbnail: "data:image/png;base64,AAAA" }] });
    expect(m).toContain('data-testid="bg-preview"'); expect(m).toContain('data-testid="bg-veil"'); expect(count(m, /class="bg-text-line"/g)).toBe(3);
    expect(m).not.toContain("bg-figure"); expect(m).not.toContain("bg-board"); expect(m).not.toContain("behind Amara");
    expect(m).toContain('aria-label="Preview of the background Home office softly behind the text"');
    const spanish = html(<BackdropPanel caps={caps} choice={{ id: "home_office_cosy" }} aspect="16:9" look="real" presenters={[]} t={es} onChoose={() => {}} onDevice={() => {}} onLibrary={() => {}} onRemove={() => {}} onDone={() => {}} />);
    expect(spanish).toContain("suave, detrás del texto");
    for (const look of ["cartoon", "auto"]) { const k = panel({ id: "home_office_cosy" }, { look }); expect(k).toContain("bg-figure"); expect(k).toContain("bg-board"); expect(k).not.toContain("bg-veil"); }
  });
  it("the preview is brought into view when a background is chosen (it opened below the window's edge on a laptop)", () => {
    const preview = { id: "preview" }, withPreview = { querySelector: (q: string) => (q === ".bg-preview" ? preview : null) }, without = { querySelector: () => null };
    expect(revealTarget(withPreview)).toBe(preview); expect(revealTarget(without)).toBe(without); expect(revealTarget(null)).toBeNull();
    const src = readFileSync(new URL("./BackdropPicker.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/revealTarget\(panel\.current\)\?\.scrollIntoView\?\.\(\{ block: "nearest"/);
    expect(src).toMatch(/\}, \[open, shownId, aspect, look\]\);/);   // on opening, on every choice, and when the frame shape or the look changes what is drawn
    expect(rule(".bg-preview")).toContain("scroll-margin");
  });
  it("Create does not scroll sideways at 1280 px: the glow stays inside the page up to 1296 px", () => {
    const app = readFileSync(new URL("../../styles/app-b.css", import.meta.url), "utf8");
    expect(app).toMatch(/@media \(min-width: 48rem\) and \(max-width: 80\.99rem\) \{\s*\.app-shell \.compose-aura \{ inset: 3rem 0 auto 0; \}/);
  });
});

describe("Background: both languages, and the styles", () => {
  it("every string of the control exists in English and Spanish, with the same placeholders", () => {
    const keys = Object.keys(EN).filter((k) => k.startsWith("create.bg_"));
    expect(keys.length).toBe(22);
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
