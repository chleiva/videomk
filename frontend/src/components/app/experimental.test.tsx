// R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the small "Experimental" tag is server driven. Cartoon carries it by default, an empty list removes it, a server that
// sends nothing gets the bundled list, and the line under the picker names the look. Label only: nothing here changes what is sent.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { LookPanel } from "./LookPicker";
import { AUTO, BUNDLED_EXPERIMENTAL, experimentalLine, isCutoutExperimental, isExperimental, lookRequest, parseExperimental, parseLooks } from "../../lib/looks";
import type { ExperimentalCaps, LookChoice } from "../../lib/looks";
import { LOOKS_FIXTURE } from "../../lib/looks.fixture";
import { parseCapabilities } from "../../lib/create";
import { normalizeItem as parseTask } from "../../lib/videos";
import { translate } from "../../lib/i18n";

const caps = parseLooks(LOOKS_FIXTURE)!;
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const panel = (choice: LookChoice, experimental?: ExperimentalCaps, t = en) =>
  html(<LookPanel caps={caps} choice={choice} ctx={{ photos: false, deck: false }} planName={() => null} onChange={() => {}} onDone={() => {}} t={t} experimental={experimental} />);
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;
const CARTOON: LookChoice = { look: "cartoon", cast: "auto", extras: [] };

describe("the tag on the style picker", () => {
  it("with no server field the bundled list tags Cartoon and nothing else", () => {
    const m = panel(AUTO);
    expect(count(m, /data-testid="exp-tag-/g)).toBe(1); expect(m).toContain('data-testid="exp-tag-cartoon"'); expect(m).toContain(">Experimental<");
    expect(m).not.toContain('data-testid="exp-line"');   // Auto is chosen: no line
  });
  it("an empty list from the server removes the tag and the line", () => {
    const none: ExperimentalCaps = { looks: [], notes: {} };
    expect(panel(CARTOON, none)).not.toContain("Experimental");
  });
  it("another look can carry the tag with no release", () => {
    const m = panel(AUTO, { looks: ["whiteboard"], notes: {} });
    expect(m).toContain('data-testid="exp-tag-whiteboard"'); expect(m).not.toContain('data-testid="exp-tag-cartoon"');
  });
  it("the tag is part of the tile's own text, so a screen reader hears the look and then Experimental", () => {
    const m = panel(AUTO);
    expect(m).toMatch(/<button[^>]*data-look="cartoon"[\s\S]*?Cartoon<span class="plan-tag look-exp"[^>]*>Experimental<\/span>/);
  });
  it("the server's own word for the tag is used", () => {
    expect(panel(AUTO, { looks: ["cartoon"], label: "Experimental", notes: {} })).toContain(">Experimental<");
    expect(panel(AUTO, { looks: ["cartoon"], label: "Lab", notes: {} })).toContain(">Lab<");
  });
});

describe("the calm line", () => {
  it("shows under the tiles while Cartoon is chosen, in English and in Spanish", () => {
    expect(panel(CARTOON)).toContain("Cartoon is experimental. Results can vary.");
    expect(panel(CARTOON, undefined, es)).toContain("Cartoon es experimental. Los resultados pueden variar.");
  });
  it("is the server's sentence when it sends one", () => {
    expect(panel(CARTOON, { looks: ["cartoon"], notes: { cartoon: "Animado es experimental. Los resultados pueden variar." } })).toContain("Animado es experimental. Los resultados pueden variar.");
  });
  it("is absent for a look that is not experimental, and short and plain in both languages", () => {
    expect(panel({ look: "real", cast: "auto", extras: [] })).not.toContain("is experimental");
    const banned = /\b(beta|preview|test|coming soon|próximamente|prueba)\b|[—–]/i;
    for (const t of [en, es]) { const w = t("create.experimental_note", { look: "Cartoon" }); expect(w.length).toBeLessThan(60); expect(w).not.toMatch(banned); expect(t("create.experimental")).not.toMatch(banned); }
  });
  it("no dialog, no question, no button comes with it", () => {
    const m = panel(CARTOON);
    expect(m).not.toMatch(/confirm|are you sure|\?/i);
    expect(count(m, /<p class="look-exp-line"/g)).toBe(1);
  });
});

describe("reading capabilities.experimental", () => {
  it("decodes the server's block", () => {
    expect(parseExperimental({ looks: ["cartoon", "cartoon", " "], label: "Experimental", notes: { cartoon: "x. y.", real: "z" }, note: "x. y." })).toEqual({ looks: ["cartoon"], label: "Experimental", notes: { cartoon: "x. y." } });
  });
  it("a missing or unreadable field is undefined (the bundled list applies); an empty list is a real answer", () => {
    for (const bad of [undefined, null, "cartoon", 3, [], {}, { looks: "cartoon" }]) expect(parseExperimental(bad)).toBeUndefined();
    expect(parseExperimental({ looks: [] })).toEqual({ looks: [], notes: {} });
    expect(isExperimental("cartoon", undefined)).toBe(true); expect(isExperimental("cartoon", { looks: [], notes: {} })).toBe(false); expect(BUNDLED_EXPERIMENTAL.looks).toEqual(["cartoon"]);
  });
  it("is carried on the parsed capabilities, and absent when the server says nothing", () => {
    const base = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p" }], lengths: { min_minutes: 1, max_minutes: 5, presets: [1, 2] } };
    expect(parseCapabilities({ ...base, experimental: { looks: ["cartoon"], notes: {} } })!.experimental).toEqual({ looks: ["cartoon"], notes: {} });
    expect(parseCapabilities(base)!.experimental).toBeUndefined();
    expect(parseCapabilities({ ...base, experimental: { looks: [] } })!.experimental).toEqual({ looks: [], notes: {} });
  });
  it("the line helper names the look and is empty for other looks", () => {
    expect(experimentalLine("cartoon", "Cartoon", undefined, (n) => `${n} is experimental.`)).toBe("Cartoon is experimental.");
    expect(experimentalLine("real", "Real", undefined, (n) => n)).toBeNull();
    expect(experimentalLine("cartoon", "Cartoon", { looks: [], notes: {} }, (n) => n)).toBeNull();
  });
  it("changes nothing in what is sent", () => {
    expect(lookRequest(CARTOON, caps)).toEqual({ look: "cartoon" });
  });
});

describe("the video record", () => {
  it("carries experimental only when the server says true", () => {
    expect(parseTask({ video_id: "a", status: "COMPLETED", experimental: true, look: { applied: "cartoon" } })?.experimental).toBe(true);
    expect(parseTask({ video_id: "b", status: "COMPLETED", look: { applied: "real" } })?.experimental).toBeUndefined();
    expect(parseTask({ video_id: "c", status: "COMPLETED", experimental: "yes" })?.experimental).toBeUndefined();
  });
});

describe("R364: the person cut-out carries the server's Experimental tag", () => {
  it("reads experimental.cutouts; a server that says nothing keeps Person only", () => {
    expect(parseExperimental({ looks: ["cartoon"], cutouts: ["person", "bogus", "person"] })!.cutouts).toEqual(["person"]);
    expect(parseExperimental({ looks: ["cartoon"] })!.cutouts).toBeUndefined();
    expect(isCutoutExperimental("person", undefined)).toBe(true); expect(isCutoutExperimental("key", undefined)).toBe(false);
    expect(isCutoutExperimental("person", { looks: [], notes: {}, cutouts: [] })).toBe(false);
    expect(isCutoutExperimental("key", { looks: [], notes: {}, cutouts: ["key", "person"] })).toBe(true);
  });
});
