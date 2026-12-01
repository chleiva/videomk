import { describe, expect, it } from "vitest";
import { AUTO, chooseLook, chooseSketchStyle, ingredientsOf, lookRequest, normalizeChoice, parseLooks, showsSketchStyle, toggleIngredient } from "./looks";
import { LOOKS_FIXTURE } from "./looks.fixture";

// R359 (docs/MIX_LOOK_R359.md "Contract for the UI"): ingredients and the sketch style, exactly as capabilities.looks sends them.
const body = {
  ...LOOKS_FIXTURE,
  ingredients: { param: "ingredients", default: "auto", looks: ["real", "whiteboard"], title: "What goes in your video", defaults: { real: ["stock_video", "stock_photo", "own_media"], whiteboard: ["sketch"] },
    options: [
      { id: "stock_video", label: "Stock videos", available: true, locked_with_media: false }, { id: "stock_photo", label: "Stock photos", available: true, locked_with_media: false },
      { id: "own_media", label: "Your photos and videos", available: true, locked_with_media: true }, { id: "sketch", label: "Sketchboard", available: true, locked_with_media: false }],
    mix: { available: true, experimental: true, note: "Mix is experimental" } },
  sketch_style: { param: "sketch_style", default: "paper", title: "Sketch style", options: [{ id: "paper", label: "Paper" }, { id: "night", label: "Night" }, { id: "neon", label: "Neon" }] },
};
const caps = parseLooks(body)!;
const none = { photos: false, deck: false };
const real = chooseLook(AUTO, "real", caps, none);

describe("ingredients and sketch style", () => {
  it("are decoded, and a server without them leaves the picker as it was", () => {
    expect(caps.ingredients!.options.map((o) => o.id)).toEqual(["stock_video", "stock_photo", "own_media", "sketch"]);
    expect(caps.sketchStyles!.options.map((o) => o.id)).toEqual(["paper", "night", "neon"]);
    expect(parseLooks(LOOKS_FIXTURE)!.ingredients).toBeUndefined();
  });
  it("show the look's defaults until the person picks, and nothing is sent until then", () => {
    expect(ingredientsOf(real, caps)).toEqual(["stock_video", "stock_photo", "own_media"]);
    expect(ingredientsOf(chooseLook(AUTO, "whiteboard", caps, none), caps)).toEqual(["sketch"]);
    expect(ingredientsOf(AUTO, caps)).toBeNull();
    expect(lookRequest(real, caps, none)).toEqual({ look: "real" });
  });
  it("a mix is Real with the sketch ticked; the style is sent only with a sketch", () => {
    const mix = toggleIngredient(real, "sketch", caps, none);
    expect(lookRequest(mix, caps, none)).toEqual({ look: "real", ingredients: ["stock_video", "stock_photo", "own_media", "sketch"] });
    expect(showsSketchStyle(mix, caps)).toBe(true);
    const styled = chooseSketchStyle(mix, "neon", caps);
    expect(lookRequest(styled, caps, none)).toMatchObject({ sketch_style: "neon" });
    expect(lookRequest(chooseSketchStyle(real, "neon", caps), caps, none)).toEqual({ look: "real" });
    expect(lookRequest(chooseSketchStyle(chooseLook(AUTO, "whiteboard", caps, none), "night", caps), caps, none)).toEqual({ look: "whiteboard", sketch_style: "night" });
  });
  it("the last ingredient stays, own media is locked while media is attached, an unknown one is ignored", () => {
    let c = toggleIngredient(toggleIngredient(real, "stock_video", caps, none), "stock_photo", caps, none);
    c = toggleIngredient(c, "own_media", caps, none);
    expect(ingredientsOf(c, caps)).toEqual(["own_media"]);
    expect(ingredientsOf(toggleIngredient(c, "own_media", caps, none), caps)).toEqual(["own_media"]);
    expect(toggleIngredient(real, "own_media", caps, { photos: true, deck: false })).toBe(real);
    expect(toggleIngredient(real, "cartoon", caps, none)).toBe(real);
  });
  it("survive normalisation, and Cartoon has none", () => {
    const mix = chooseSketchStyle(toggleIngredient(real, "sketch", caps, none), "night", caps);
    expect(normalizeChoice(mix, caps).choice).toMatchObject({ look: "real", sketch_style: "night" });
    expect(ingredientsOf(chooseLook(AUTO, "cartoon", caps, none), caps)).toBeNull();
    expect(lookRequest({ look: "cartoon", cast: "auto", extras: [], ingredients: ["sketch"] }, caps, none)).toEqual({ look: "cartoon" });
  });
});
