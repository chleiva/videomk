// R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the small "Experimental" tag is server driven. Cartoon carries it by default, an empty list removes it, a server that
// sends nothing gets the bundled list, and the line under the picker names the look. Label only: nothing here changes what is sent.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { LookPanel } from "./LookPicker";
import { AUTO, BUNDLED_EXPERIMENTAL, LOOK_TAGS_SHOWN, experimentalLine, isCutoutExperimental, isExperimental, lookRequest, parseExperimental, parseLooks } from "../../lib/looks";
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

// R511 (owner, 4 Dec 2026): the look tiles show NO "Experimental" chip and no line under them, whatever the server lists (LOOK_TAGS_SHOWN is false).
// The server's list still drives the refund (R277/R412) and the tag in a finished video's Details; the helpers below keep working for that.
describe("the look picker shows no Experimental chip and no line (R511)", () => {
  it("the switch is off", () => { expect(LOOK_TAGS_SHOWN).toBe(false); });
  it("no chip on any tile, with the bundled list, the server's list or the server's own word", () => {
    for (const x of [undefined, { looks: ["cartoon"], notes: {} }, { looks: ["cartoon", "whiteboard"], label: "Lab", notes: {} }] as (ExperimentalCaps | undefined)[]) {
      const m = panel(AUTO, x);
      expect(count(m, /data-testid="exp-tag-/g)).toBe(0); expect(m).not.toContain("Experimental"); expect(m).not.toContain(">Lab<");
    }
  });
  it("no 'Cartoon is experimental' line while Cartoon is chosen, in English and in Spanish, nor the server's sentence", () => {
    expect(panel(CARTOON)).not.toContain("is experimental"); expect(panel(CARTOON)).not.toContain('data-testid="exp-line"');
    expect(panel(CARTOON, undefined, es)).not.toContain("es experimental");
    expect(panel(CARTOON, { looks: ["cartoon"], notes: { cartoon: "Animado es experimental. Los resultados pueden variar." } })).not.toContain("Animado es experimental");
    expect(count(panel(CARTOON), /<p class="look-exp-line"/g)).toBe(0);
  });
  it("the words stay in the catalog, short and plain, for the day the owner brings the chip back", () => {
    const banned = /\b(beta|preview|test|coming soon|próximamente|prueba)\b|[—–]/i;
    for (const t of [en, es]) { const w = t("create.experimental_note", { look: "Cartoon" }); expect(w.length).toBeLessThan(60); expect(w).not.toMatch(banned); expect(t("create.experimental")).not.toMatch(banned); }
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
