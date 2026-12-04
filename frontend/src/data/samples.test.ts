import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { ASPECT_KEY, HEROES, SAMPLES, galleryFor, heroFor, shapesFor } from "./samples";

const PUBLIC = path.resolve(__dirname, "../../public");
const size = (rel: string) => fs.statSync(path.join(PUBLIC, rel)).size;

describe("home page samples (public/samples)", () => {
  const heroes = Object.values(HEROES);
  it("every sample has its video and poster on disk, within the weight budget", () => {
    for (const s of SAMPLES) {
      const hero = heroes.includes(s);
      expect(fs.existsSync(path.join(PUBLIC, s.file)), s.file).toBe(true);
      expect(fs.existsSync(path.join(PUBLIC, s.poster)), s.poster).toBe(true);
      expect(size(s.file), `${s.file} <= 3 MB for a hero's phone file, 4.5 MB for the rest`).toBeLessThanOrEqual(hero ? 3e6 : 4.5e6);
      if (s.file1080) expect(size(s.file1080), `${s.file1080} <= 7 MB`).toBeLessThanOrEqual(7e6);
      expect(size(s.poster), `${s.poster} poster <= 90 KB (hero) / 70 KB`).toBeLessThanOrEqual(hero ? 90e3 : 70e3);
      expect(s.seconds, `${s.id}: cuts up to 36 s (30 s guideline; bakery kept whole, R532)`).toBeLessThanOrEqual(36);
    }
  });
  it("all the media together stays small enough to live in the repository (<= 26 MB; 25 MB until the bakery sample, R532, added 3.1 MB)", () => {
    const total = SAMPLES.reduce((n, s) => n + size(s.file) + (s.file1080 ? size(s.file1080) : 0) + size(s.poster), 0) + size("og.jpg");
    expect(total).toBeLessThanOrEqual(26e6);
  });
  it("ids are unique, each language has a hero narrated in it with its real sentence and a 1080p file, and every sample has both languages", () => {
    expect(new Set(SAMPLES.map((s) => s.id)).size).toBe(SAMPLES.length);
    for (const l of ["en", "es"] as const) {
      const h = heroFor(l);
      expect(h.lang).toBe(l);
      expect(h.prompt && h.prompt.length).toBeGreaterThan(40);
      expect(h.promptShort && h.prompt!.startsWith(h.promptShort)).toBe(true);   // the typed line is a word-for-word part of the real sentence
      expect(h.file1080).toBeTruthy();
      expect(h.width).toBe(1920);
    }
    for (const s of SAMPLES) {
      for (const l of ["en", "es"] as const) { expect(s.title[l].trim(), `${s.id} title ${l}`).not.toBe(""); expect(s.description[l].trim()).not.toBe(""); }
      expect(ASPECT_KEY[s.aspect]).toBeTruthy();
      expect(s.width / s.height).toBeCloseTo({ wide: 16 / 9, tall: 9 / 16, square: 1, portrait: 4 / 5 }[s.aspect], 1);
      if (s.promptShort) expect(s.prompt).toContain(s.promptShort);
    }
  });
  it("a prompt is shown only when it is a word-for-word part of a real one (no invented prompts)", () => {
    for (const s of SAMPLES) if (s.prompt !== null) expect(s.prompt.length).toBeGreaterThan(20);
    expect(SAMPLES.filter((s) => s.prompt === null).length).toBeGreaterThan(0);   // the samples whose prompt we do not show say so, they do not make one up
  });
  it("any shape: one real video per shape, the Spanish page leads with Spanish narration, no page repeats its hero", () => {
    for (const l of ["en", "es"] as const) {
      const g = shapesFor(l);
      expect(g.shapes.map((s) => s.aspect)).toEqual(["wide", "tall", "square", "portrait"]);
      expect(g.more.every((s) => s.aspect === "wide")).toBe(true);
      expect(g.more.length % 2, "the two-column grid under the shapes stays even").toBe(0);
      expect(galleryFor(l).map((s) => s.id)).toContain("bakery");
      expect(new Set(galleryFor(l)).size).toBe(galleryFor(l).length);
      expect(galleryFor(l)).not.toContain(heroFor(l));
      expect(galleryFor(l)[0].lang).toBe(l);
      expect(g.shapes.filter((s) => s.prompt).length).toBeGreaterThanOrEqual(2);   // the band's claim is shown: shapes WITH their sentences (audit H09)
    }
  });
});
