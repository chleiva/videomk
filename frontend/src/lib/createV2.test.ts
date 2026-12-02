import { describe, expect, it } from "vitest";
import { AUTO, chooseSketchStyle, lookRequest, parseLooks } from "./looks";
import { LOOKS_FIXTURE } from "./looks.fixture";
import { polishRequest, polishShown, tightenRequest, tightenShown, softenRequest, softenShown, DEFAULT_EXTRA, EDIT_FIELDS_ON, MUSIC_FIELD_ON, changedCount, chipParts, chipText, chooseTile, duplicatesLine, extraRequest, isLastIngredient, keyboardOpen, mixOffered, resolveFlag, shortName, showsCutout, showsIngredients, showsSketchStyleV2, tickIngredient, tileOf, v2Tiles } from "./createV2";
import { translate } from "./i18n";

const body = {
  ...LOOKS_FIXTURE,
  ingredients: { param: "ingredients", default: "auto", looks: ["real", "whiteboard"], title: "What goes in your video", defaults: { real: ["stock_video", "stock_photo", "own_media"], whiteboard: ["sketch"] },
    options: [
      { id: "stock_video", label: "Stock videos", available: true, locked_with_media: false }, { id: "stock_photo", label: "Stock photos", available: true, locked_with_media: false },
      { id: "own_media", label: "Your photos and videos", available: true, locked_with_media: true }, { id: "sketch", label: "Sketchboard", available: true, locked_with_media: false }],
    mix: { available: true, experimental: true, note: "Mix is experimental" } },
  sketch_style: { param: "sketch_style", default: "paper", title: "Sketch style", options: [{ id: "paper", label: "Paper" }, { id: "night", label: "Night" }, { id: "neon", label: "Neon" }] },
};
const caps = parseLooks(body)!, plain = parseLooks(LOOKS_FIXTURE)!;
const none = { photos: false, deck: false }, media = { photos: true, deck: false };
const labels = { auto: "Auto", real: "Real", sketch: "Sketch", mix: "Mix", cartoon: "Cartoon" };

describe("createV2 flag", () => {
  it("is off in the shipped bundle, on in dev, on with the build variable; the query and the stored choice win, in that order", () => {
    expect(resolveFlag({ dev: false, build: undefined, query: null, stored: null })).toEqual({ on: false, remember: null });
    expect(resolveFlag({ dev: true, build: undefined, query: null, stored: null }).on).toBe(true);
    expect(resolveFlag({ dev: false, build: "1", query: null, stored: null }).on).toBe(true);
    expect(resolveFlag({ dev: true, build: "1", query: null, stored: "0" }).on).toBe(false);
    expect(resolveFlag({ dev: false, build: undefined, query: "1", stored: "0" })).toEqual({ on: true, remember: "1" });
    expect(resolveFlag({ dev: true, build: undefined, query: "0", stored: "1" })).toEqual({ on: false, remember: "0" });
    expect(resolveFlag({ dev: false, build: undefined, query: "yes", stored: "maybe" }).on).toBe(false);   // anything but 1 and 0 means nothing
  });
});

describe("the five look tiles", () => {
  const tiles = (c = caps, ctx = none) => v2Tiles(c, ctx, labels, () => "ok", (l) => l === "cartoon");
  it("Auto, Real, Sketch, Mix, Cartoon in that order; Whiteboard is Sketch in the UI; only Cartoon is tagged", () => {
    const t = tiles();
    expect(t.map((x) => x.id)).toEqual(["auto", "real", "sketch", "mix", "cartoon"]);
    expect(t.map((x) => x.look)).toEqual(["auto", "real", "whiteboard", "real", "cartoon"]);
    expect(t.filter((x) => x.experimental).map((x) => x.id)).toEqual(["cartoon"]);
  });
  it("a server without ingredients has no Mix tile (it could not be asked for); the others stay", () => {
    expect(mixOffered(plain)).toBe(false);
    expect(tiles(plain).map((x) => x.id)).toEqual(["auto", "real", "sketch", "cartoon"]);
  });
  it("Mix is hidden when the server says the mix is not available or the sketchboard is off", () => {
    expect(mixOffered(parseLooks({ ...body, ingredients: { ...body.ingredients, mix: { available: false } } })!)).toBe(false);
    expect(mixOffered(parseLooks({ ...body, ingredients: { ...body.ingredients, options: body.ingredients.options.map((o) => (o.id === "sketch" ? { ...o, available: false } : o)) } })!)).toBe(false);
  });
  it("choosing Mix sends Real with the sketchboard and the stock ingredients; with media attached own media rides along", () => {
    const m = chooseTile(AUTO, "mix", caps, none);
    expect(tileOf(m, caps)).toBe("mix");
    expect(lookRequest(m, caps, none)).toEqual({ look: "real", ingredients: ["stock_video", "stock_photo", "sketch"] });
    expect(lookRequest(chooseTile(AUTO, "mix", caps, media), caps, media)).toEqual({ look: "real", ingredients: ["stock_video", "stock_photo", "sketch", "own_media"] });
  });
  it("Sketch is the whiteboard look; Real and Auto send what they always sent (Auto: nothing)", () => {
    expect(lookRequest(chooseTile(AUTO, "sketch", caps, none), caps, none)).toEqual({ look: "whiteboard" });
    expect(lookRequest(chooseTile(AUTO, "real", caps, none), caps, none)).toEqual({ look: "real" });
    expect(lookRequest(chooseTile(chooseTile(AUTO, "sketch", caps, none), "auto", caps, none), caps, none)).toEqual({});
  });
  it("ticking the sketchboard under Real makes a Mix automatically; unticking the rest makes it Sketch; no sketchboard is Real again", () => {
    const real = chooseTile(AUTO, "real", caps, none);
    const mix = tickIngredient(real, "sketch", caps, none);
    expect(tileOf(mix, caps)).toBe("mix");
    expect(lookRequest(mix, caps, none)).toEqual({ look: "real", ingredients: ["stock_video", "stock_photo", "own_media", "sketch"] });
    let c = mix; for (const id of ["stock_video", "stock_photo", "own_media"]) c = tickIngredient(c, id, caps, none);
    expect(tileOf(c, caps)).toBe("sketch"); expect(c.look).toBe("whiteboard");
    const fromSketch = tickIngredient(chooseTile(AUTO, "sketch", caps, none), "stock_photo", caps, none);
    expect(tileOf(fromSketch, caps)).toBe("mix");
  });
  it("leaving Mix for Real or Sketch gives the plain look; the chosen style is kept for the next sketch", () => {
    const styled = chooseSketchStyle(chooseTile(AUTO, "mix", caps, none), "neon", caps);
    expect(lookRequest(chooseTile(styled, "real", caps, none), caps, none)).toEqual({ look: "real" });
    expect(lookRequest(chooseTile(styled, "sketch", caps, none), caps, none)).toEqual({ look: "whiteboard", sketch_style: "neon" });
    expect(lookRequest(styled, caps, none)).toMatchObject({ look: "real", sketch_style: "neon" });
  });
  it("the last ingredient cannot be turned off and says why; own media stays on while media is attached", () => {
    const sk = chooseTile(AUTO, "sketch", caps, none);
    expect(isLastIngredient(sk, "sketch", caps)).toBe(true);
    expect(tickIngredient(sk, "sketch", caps, none)).toBe(sk);
    const real = chooseTile(AUTO, "real", caps, media);
    expect(tickIngredient(real, "own_media", caps, media)).toBe(real);
  });
  it("what shows under which tile: ingredients for Real, Sketch, Mix only; style with a sketchboard; cut-out only with a video and a sketchboard", () => {
    const c = (id: "auto" | "real" | "sketch" | "mix" | "cartoon") => chooseTile(AUTO, id, caps, none);
    expect(["auto", "real", "sketch", "mix", "cartoon"].map((id) => showsIngredients(c(id as never), caps))).toEqual([false, true, true, true, false]);
    expect(["auto", "real", "sketch", "mix", "cartoon"].map((id) => showsSketchStyleV2(c(id as never), caps))).toEqual([false, false, true, true, false]);
    expect(showsCutout(true, c("sketch"), caps)).toBe(true); expect(showsCutout(false, c("sketch"), caps)).toBe(false); expect(showsCutout(true, c("real"), caps)).toBe(false);
  });
});

describe("the summary chip", () => {
  const changed = (n: number) => `${n} changed`;
  it("defaults say only format and length (Auto look is omitted)", () => {
    expect(chipText(chipParts({ format: "Shorts", length: "about 30 s", look: null, style: null, changed: 0 }, changed))).toBe("Shorts · about 30 s");
  });
  it("shows the look and style, and N changed for non-default extras", () => {
    expect(chipText(chipParts({ format: "YouTube", length: "2 min", look: "Sketch", style: "neon", changed: 0 }, changed))).toBe("YouTube · 2 min · Sketch neon");
    expect(chipText(chipParts({ format: "Shorts", length: "about 30 s", look: "Mix", style: "Paper", changed: 2 }, changed))).toBe("Shorts · about 30 s · Mix Paper · 2 changed");
  });
  it("uses the short platform name, never cut mid-word", () => {
    expect(shortName("Shorts · Reels · TikTok")).toBe("Shorts"); expect(shortName("YouTube")).toBe("YouTube"); expect(shortName("Instagram / Facebook")).toBe("Instagram");
  });
  it("counts what is not at its default", () => {
    const base = { captions: true, coldOpen: false, language: "auto", watermarkChanged: false, fourK: false, soundOff: false, music: "auto" as const, cutout: "off" as const, split: false };
    expect(changedCount(base)).toBe(0);
    expect(changedCount({ ...base, captions: false, coldOpen: true, fourK: true })).toBe(3);
    expect(changedCount({ ...base, language: "es", music: "off", cutout: "person", split: true, soundOff: true, watermarkChanged: true, colorsChanged: true })).toBe(7);
  });
  it("Spanish names the same parts", () => {
    expect(translate("cx2.chip.changed", "es", { n: 2 })).toBe("2 cambios"); expect(translate("cx2.look.sketch", "es")).toBe("Boceto"); expect(translate("cx2.look.mix", "es")).toBe("Mixto");
  });
});

describe("typed request fields (music R363, cutout and layout R364)", () => {
  it("the switches are on: main takes `music`, `cutout` and `layout` as top-level fields", () => {
    expect(MUSIC_FIELD_ON).toBe(true); expect(EDIT_FIELDS_ON).toBe(true);
    expect(extraRequest({ music: "off", cutout: "person", split: true }, { hasVideo: true, sketch: true })).toEqual({ music: "off", cutout: "person", layout: "split" });
  });
  it("only what the person changed is sent, never inside `edit`; cut-out and layout only for a video with a sketchboard", () => {
    expect(extraRequest(DEFAULT_EXTRA, { hasVideo: true, sketch: true })).toEqual({});
    expect(extraRequest({ music: "auto", cutout: "key", split: false }, { hasVideo: true, sketch: true })).toEqual({ cutout: "key" });
    expect(extraRequest({ music: "off", cutout: "off", split: true }, { hasVideo: true, sketch: true })).toEqual({ music: "off", layout: "split" });
    expect(extraRequest({ music: "auto", cutout: "key", split: true }, { hasVideo: false, sketch: true })).toEqual({});
    expect(extraRequest({ music: "auto", cutout: "key", split: true }, { hasVideo: true, sketch: false })).toEqual({});
    expect(extraRequest({ music: "off", cutout: "key", split: true }, { hasVideo: false, sketch: false })).toEqual({ music: "off" });
    for (const x of [{ music: "off", cutout: "person", split: true }, DEFAULT_EXTRA] as const) expect(JSON.stringify(extraRequest(x, { hasVideo: true, sketch: true }))).not.toContain("edit");
  });
  it("the switches can still be turned off by a caller (musicOn / editOn false send nothing)", () => {
    expect(extraRequest({ music: "off", cutout: "person", split: true }, { musicOn: false, editOn: false, hasVideo: true, sketch: true })).toEqual({});
  });
});

describe("keyboard and tray", () => {
  it("the keyboard is open when the visual viewport is clearly shorter", () => {
    expect(keyboardOpen(800, 800)).toBe(false); expect(keyboardOpen(800, 740)).toBe(false); expect(keyboardOpen(800, 450)).toBe(true); expect(keyboardOpen(0, 0)).toBe(false);
  });
  it("duplicates skipped: a quiet line, none for zero, plural in both languages", () => {
    const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p), es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
    expect(duplicatesLine(0, en)).toBeNull(); expect(duplicatesLine(1, en)).toBe("1 duplicate skipped"); expect(duplicatesLine(2, en)).toBe("2 duplicates skipped"); expect(duplicatesLine(2, es)).toBe("2 duplicados omitidos");
  });
});

describe("Soften skin (R392): the typed top-level `soften`, Experimental, free, own recording only", () => {
  const ok = { hasVideo: true, available: true };
  it("is offered only with a video and when the server lists it (the sound does not matter)", () => {
    expect(softenShown(ok)).toBe(true);
    expect(softenShown({ ...ok, hasVideo: false })).toBe(false);
    expect(softenShown({ ...ok, available: false })).toBe(false);
  });
  it("sends `soften: on` only when chosen and offered; Off and every other case send nothing", () => {
    expect(softenRequest(true, ok)).toEqual({ soften: "on" });
    expect(softenRequest(false, ok)).toEqual({});
    expect(softenRequest(true, { ...ok, hasVideo: false })).toEqual({});
    expect(softenRequest(true, { ...ok, available: false })).toEqual({});
    expect(DEFAULT_EXTRA.soften).toBe(false);
  });
  it("counts as one changed setting", () => {
    const base = { captions: true, coldOpen: false, language: "auto", watermarkChanged: false, fourK: false, soundOff: false, music: "auto" as const, cutout: "off" as const, split: false };
    expect(changedCount({ ...base, soften: true })).toBe(1);
    expect(changedCount({ ...base, soften: false })).toBe(0);
  });
});

describe("Polish my voice (R378): the typed top-level `voice_polish`, free, own recording only", () => {
  const ok = { hasVideo: true, soundOn: true, available: true };
  it("is offered only with a video, with its sound kept, and when the server lists it", () => {
    expect(polishShown(ok)).toBe(true);
    expect(polishShown({ ...ok, hasVideo: false })).toBe(false);
    expect(polishShown({ ...ok, soundOn: false })).toBe(false);
    expect(polishShown({ ...ok, available: false })).toBe(false);
  });
  it("sends `voice_polish: on` only when chosen and offered; Off and every other case send nothing", () => {
    expect(polishRequest(true, ok)).toEqual({ voice_polish: "on" });
    expect(polishRequest(false, ok)).toEqual({});
    expect(polishRequest(true, { ...ok, hasVideo: false })).toEqual({});
    expect(polishRequest(true, { ...ok, soundOn: false })).toEqual({});
    expect(polishRequest(true, { ...ok, available: false })).toEqual({});
    expect(DEFAULT_EXTRA.polish).toBe(false);
  });
  it("counts as one changed setting", () => {
    const base = { captions: true, coldOpen: false, language: "auto", watermarkChanged: false, fourK: false, soundOff: false, music: "auto" as const, cutout: "off" as const, split: false };
    expect(changedCount(base)).toBe(0);
    expect(changedCount({ ...base, polish: true })).toBe(1);
  });
});

describe("Trim pauses and fillers (R388): sub-switch of Polish, typed `voice_polish_tighten`", () => {
  const ok = { hasVideo: true, soundOn: true, available: true, tightenAvailable: true };
  it("is shown only while Polish is on, offered, and the server lists tighten", () => {
    expect(tightenShown(true, ok)).toBe(true);
    expect(tightenShown(false, ok)).toBe(false);
    expect(tightenShown(true, { ...ok, tightenAvailable: false })).toBe(false);
    expect(tightenShown(true, { ...ok, tightenAvailable: undefined })).toBe(false);
    expect(tightenShown(true, { ...ok, hasVideo: false })).toBe(false);
    expect(tightenShown(true, { ...ok, available: false })).toBe(false);
  });
  it("sends `voice_polish_tighten: on` only when chosen and shown; never without Polish", () => {
    expect(tightenRequest(true, true, ok)).toEqual({ voice_polish_tighten: "on" });
    expect(tightenRequest(true, false, ok)).toEqual({});
    expect(tightenRequest(false, true, ok)).toEqual({});
    expect(tightenRequest(true, true, { ...ok, tightenAvailable: false })).toEqual({});
    expect(DEFAULT_EXTRA.tighten).toBe(false);
  });
});
