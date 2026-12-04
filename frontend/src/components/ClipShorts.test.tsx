import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { ShortsSheet } from "./ClipShorts";
import { translate } from "../lib/i18n";
import { parseShorts } from "../lib/clipShorts";

const noop = () => {};
const OFFER = parseShorts({ shorts: { video_id: "v1", status: "ready", select_credits: 2, balance: 40, unlimited: false, clips: [
  { id: "c1", start_s: 523.5, end_s: 572.9, seconds: 49.4, title: "Humans or robots for space exploration?", why: "A clear debate with a complete conclusion", hook: 78, credits: 3, preview_t: 524.1 },
  { id: "c2", start_s: 215.1, end_s: 262.8, seconds: 47.7, title: "Can we grow all our own food in space?", why: "", hook: 40, credits: 3, preview_t: null },
] } });
if (OFFER?.status !== "ready") throw new Error("fixture");
const sheet = (loc: "en" | "es", first = OFFER) => html(<ShortsSheet videoId="v1" videoUrl="https://f.example/v.mp4?sig=1" first={first} t={(k, v) => translate(k, loc, v)} onClose={noop} onOffer={noop} />);

describe("the Make shorts sheet", () => {
  it("is a labelled modal dialog with the lead and one row per moment", () => {
    const m = sheet("en");
    expect(m).toContain('role="dialog"'); expect(m).toContain('aria-labelledby="shorts-title"'); expect(m).toContain(">Make shorts<");
    expect(m).toContain("shown whole, with your own words as captions");
    expect((m.match(/type="checkbox"/g) ?? []).length).toBe(2);
    expect(m).toContain("Humans or robots for space exploration?"); expect(m).toContain("0:49 · from 8:44"); expect(m).toContain("3 credits");
  });
  it("ticks the strong moment, prices it with the selection once, and shows a frame of the finished video at the moment", () => {
    const m = sheet("en");
    expect(m).toMatch(/class="shorts-clip is-on" data-id="c1"/); expect(m).toMatch(/class="shorts-clip" data-id="c2"/);
    expect(m).toContain("Make 1 short"); expect(m).toContain("5 credits");
    expect(m).toContain('src="https://f.example/v.mp4?sig=1#t=524.1"');
    expect(m).toContain("Each short is its own video. The price includes finding the moments.");
  });
  it("captions on and the title card off, as switches", () => {
    const m = sheet("en");
    expect(m).toMatch(/role="switch" aria-checked="true" aria-labelledby="shorts-captions"/);
    expect(m).toMatch(/role="switch" aria-checked="false" aria-labelledby="shorts-titlecard"/);
  });
  it("without moments yet it says it is finding them, and nothing is used", () => {
    const m = sheet("en", null as any);
    expect(m).toContain('data-phase="finding"'); expect(m).toContain("Finding the best moments…"); expect(m).toContain("Nothing is used yet.");
    expect(m).not.toContain('type="checkbox"');
  });
  it("speaks Spanish", () => {
    const m = sheet("es");
    expect(m).toContain(">Hacer shorts<"); expect(m).toContain("Hacer 1 short"); expect(m).toContain("0:49 · desde 8:44"); expect(m).toContain("Subtítulos"); expect(m).toContain("5 créditos");
  });
});
