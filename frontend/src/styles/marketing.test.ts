import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { contrast } from "./tokens.test";

// The marketing sheet keeps to its own tokens (R309, audit H16): one type scale, two radii, motion of transform and opacity only, every selector written once.
const css = readFileSync(join(__dirname, "marketing.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const tokens = readFileSync(join(__dirname, "tokens.css"), "utf8");
const shell = readFileSync(join(__dirname, "shell.css"), "utf8");
const decls = (prop: string): string[] => [...css.matchAll(new RegExp(`(?:^|[;{\\s])${prop}:\\s*([^;}]+)`, "g"))].map((m) => m[1].trim());

describe("marketing.css", () => {
  it("defines the type scale, the spacing, the two radii and the motion numbers as custom properties", () => {
    for (const t of ["--mk-hero", "--mk-section", "--mk-band", "--mk-card", "--mk-lead", "--mk-body", "--mk-caption", "--mk-pad", "--mk-gutter", "--mk-width", "--mk-gap", "--mk-r-card", "--mk-r-media"]) expect(css, t).toContain(`${t}:`);
    expect(css).toContain("--mk-r-card: 1.75rem");    // 28 px cards
    expect(css).toContain("--mk-r-media: 2.25rem");   // 36 px hero media
    expect(css).toContain("--mk-body: 1.0625rem");    // 17 px body: the 14 px grey body copy is gone
    expect(css).toMatch(/--mk-press: 120ms; --mk-hover: 240ms; --mk-sheet: 320ms; --mk-reveal: 600ms; --mk-stagger: 80ms; --mk-rise: 24px/);
    expect(css).toContain("--mk-out: cubic-bezier(0.2, 0.8, 0.2, 1)");
    expect(css).toContain("--mk-inout: cubic-bezier(0.4, 0, 0.2, 1)");
  });
  it("no raw font size: every size is a marketing token", () => {
    for (const v of decls("font-size")) expect(v, `font-size: ${v}`).toMatch(/^var\(--mk-(hero|section|band|card|lead|field|body|caption)\)$/);
    for (const v of decls("font")) expect(v).toBe("inherit");
  });
  it("weights are 400, 600 and 700 only", () => {
    for (const v of decls("font-weight")) expect(["400", "600", "700"]).toContain(v);
  });
  it("two radii (cards, media) plus the pill, the small thumbnail and percentages for icons", () => {
    for (const v of decls("border-radius")) expect(v, `border-radius: ${v}`).toMatch(/^(var\(--mk-r-card\)|var\(--mk-r-media\)|var\(--radius-pill\)|var\(--radius-thumb\)|\d+(\.\d+)?%)$/);
  });
  it("only transform and opacity move, with the token durations and curves", () => {
    for (const v of decls("transition")) {
      if (v === "none" || v === "none !important") continue;
      for (const part of v.split(/,(?![^(]*\))/)) expect(part.trim(), `transition: ${v}`).toMatch(/^(transform|opacity) var\(--mk-(press|hover|sheet|reveal)\) var\(--mk-(out|inout)\)$/);
    }
    for (const frames of css.matchAll(/@keyframes [\w-]+ \{([^@]*?\})\s*\}/g)) for (const d of frames[1].matchAll(/([\w-]+):/g)) expect(["opacity", "transform"]).toContain(d[1]);
    expect(decls("will-change").every((v) => /^(transform|opacity)(, (transform|opacity))?$/.test(v))).toBe(true);
  });
  it("no selector is written twice at the top level (the old file had 37)", () => {
    const top = css.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "").replace(/@keyframes[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
    const seen = new Map<string, number>();
    for (const m of top.matchAll(/(?:^|\})\s*([^{}]+?)\s*\{/g)) for (const sel of m[1].split(",").map((x) => x.trim())) seen.set(sel, (seen.get(sel) ?? 0) + 1);
    const twice = [...seen].filter(([s, n]) => n > 1 && s !== "html.marketing").map(([s]) => s);
    expect(twice).toEqual([]);
  });
  it("reduced motion: no animation, no transition; the sticky scene needs the class only the head script sets", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{[\s\S]*animation: none !important; transition: none !important;/);
    for (const m of css.matchAll(/([^{}]*)\{[^{}]*position: sticky[^{}]*\}/g)) expect(m[1]).toContain(".mk-motion");
    for (const m of css.matchAll(/([^{}]*)\{[^{}]*opacity: 0;[^{}]*\}/g)) if (!m[1].includes("%") && !m[1].includes("from")) expect(m[1], "hidden-until-revealed content must depend on .mk-motion").toContain(".mk-motion");
    const landing = readFileSync(join(__dirname, "../components/Landing.astro"), "utf8");
    expect(landing).toMatch(/prefers-reduced-motion: reduce\)"\)\.matches[^<]*classList\.add\("mk-motion"\)/);
    expect(landing).toContain('{passive:true}');                       // the scroll listener never blocks scrolling
    expect(landing).not.toMatch(/preventDefault|scrollTo\(|scrollIntoView|wheel/);   // no scroll hijacking
  });
});

describe("contrast fixes of the audit (section 4.4)", () => {
  const light = (name: string) => new RegExp(`${name}: (#[0-9a-f]{6})`).exec(tokens)![1];
  const dark = (name: string) => new RegExp(`${name}: (#[0-9a-f]{6})`).exec(tokens.slice(tokens.indexOf(':root[data-theme="dark"]')))![1];
  it("the headline gradient ends at 3:1 or better on the light page (large text)", () => {
    expect(contrast(light("--headline-3"), light("--background"))).toBeGreaterThanOrEqual(3);
    expect(contrast(dark("--headline-3"), dark("--background"))).toBeGreaterThanOrEqual(3);
  });
  it("the rail's line about free credits is 4.5:1 on the card in every state, light and dark", () => {
    expect(shell).toMatch(/\.app-credits-sub \{[^}]*color: var\(--text-secondary\)/);
    for (const get of [light, dark]) for (const bg of ["--surface-2", "--surface-3"]) expect(contrast(get("--text-secondary"), get(bg)), bg).toBeGreaterThanOrEqual(4.5);
  });
});

describe("sign-in does not shift (audit J08: CLS 0.22 on phones, measured 0.003 after)", () => {
  it("the tools row keeps the height it has once the theme switch is shown, and the two rewritten texts keep room for three lines", () => {
    expect(shell).toMatch(/\.app-bare-tools \{ min-height: 4\.5rem; align-items: center; \}/);
    const page = readFileSync(join(__dirname, "../pages/signin.astro"), "utf8");
    expect(page).toMatch(/\.signin h1 \{ min-height: calc\(3 \* var\(--lh-tight\) \* 1em\)/);
    expect(page).toMatch(/\.signin \.fine \{ min-height: calc\(3 \* var\(--lh-body\) \* 1em\)/);
  });
});
