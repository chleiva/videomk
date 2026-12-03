// The brand kit's web logic (docs/BRAND_KIT.md): reading the server's answer defensively, what may be saved, and Create's one switch.
import { describe, expect, it } from "vitest";
import { brandProblem, brandRequest, cleanLine, normaliseColour, parseBrand, parseBrandCaps, previewFontFamily } from "./brandKit";
import { buildOptions, parseCapabilities } from "./create";
import { changedCount } from "./createV2";
import { EN, ES } from "../i18n/catalog";

const caps = { fonts: [{ id: "inter", label: "Inter", kind: "sans" }, { id: "playfair", label: "Playfair Display", kind: "serif" }, { id: 5 }, null], default_font: "inter", line_max: 60, logo: { max_bytes: 1000, types: ["image/png"] }, corner_logo: { available: false, requires_plan: "max" } };
const saved = { exists: true, colour: "#1A73E8", font: "playfair", closing_card: true, line: "Visit acme.example", corner_logo: false, has_logo: true, logo_url: "https://bucket.example/logo.png?sig=1",
  preview: { midnight: { background: "#0a0e20", accent: "#2379e9", title: "#5d9cef", adjusted: true }, paper: { background: "#fbf8f3", accent: "#1a73e8", title: "#1564cc", adjusted: true }, broken: { background: "x" } } };

describe("colours and the closing line", () => {
  it("accepts hex colours only, with or without the hash, and normalises them", () => {
    expect(normaliseColour("#1A73E8")).toBe("#1a73e8");
    expect(normaliseColour(" 1a73e8 ")).toBe("#1a73e8");
    expect(normaliseColour("#abc")).toBe("#aabbcc");
    for (const bad of ["", "red", "#12345", "#gggggg", "rgb(1,2,3)", "#fff;background:url(x)", null, undefined, 12]) expect(normaliseColour(bad)).toBeNull();
  });
  it("keeps the line plain, on one line and inside the limit", () => {
    expect(cleanLine("Visit\n\tacme.example", 60)).toBe("Visit acme.example");
    expect(cleanLine("a‮b​c", 60)).toBe("a b c");
    expect(Array.from(cleanLine("é".repeat(80), 60)).length).toBe(60);
    expect(cleanLine("  hello ", 60)).toBe("hello ");   // a trailing space stays while typing
  });
});

describe("the server's answer", () => {
  it("reads a saved brand", () => {
    const v = parseBrand({ brand: saved, capabilities: caps })!;
    expect(v.exists).toBe(true);
    expect(v.settings).toEqual({ colour: "#1a73e8", font: "playfair", closing_card: true, line: "Visit acme.example", corner_logo: false });
    expect(v.fonts.map((f) => f.id)).toEqual(["inter", "playfair"]);
    expect(v.has_logo && v.logo_url).toBe("https://bucket.example/logo.png?sig=1");
    expect(Object.keys(v.preview!)).toEqual(["midnight", "paper"]);   // an entry that is not three colours is dropped
    expect(v.logo).toEqual({ max_bytes: 1000, types: ["image/png"] });
    expect(v.corner_logo_available).toBe(false);
  });
  it("gives sensible defaults before anything is saved", () => {
    const v = parseBrand({ brand: { exists: false, has_logo: false }, capabilities: caps })!;
    expect(v.exists).toBe(false);
    expect(v.settings).toEqual({ colour: "#4b45e0", font: "inter", closing_card: true, line: "", corner_logo: false });
    expect(v.logo_url).toBeNull();
    expect(v.preview).toBeNull();
  });
  it("is null (the section is hidden) when the server has no brand kit", () => {
    expect(parseBrand({})).toBeNull();
    expect(parseBrand({ watermark: {}, capabilities: { modes: [] } })).toBeNull();
    expect(parseBrand({ brand: {}, capabilities: { fonts: [] } })).toBeNull();
    expect(parseBrand(null)).toBeNull();
  });
  it("never trusts odd values", () => {
    const v = parseBrand({ brand: { ...saved, colour: "javascript:alert(1)", font: "nope", line: "x".repeat(200), logo_url: "javascript:alert(1)" }, capabilities: { ...caps, line_max: -3, logo: {} } })!;
    expect(v.settings.colour).toBe("#4b45e0");
    expect(v.settings.font).toBe("inter");
    expect(v.settings.line.length).toBe(60);
    expect(v.logo_url).toBeNull();
    expect(v.logo.max_bytes).toBe(2 * 1024 * 1024);
  });
  it("says why a draft cannot be saved", () => {
    const v = parseBrand({ brand: saved, capabilities: caps })!;
    expect(brandProblem(v.settings, v)).toBeNull();
    expect(brandProblem({ ...v.settings, colour: "blue" }, v)).toBe("colour");
    expect(brandProblem({ ...v.settings, font: "comic" }, v)).toBe("font");
    expect(brandProblem({ ...v.settings, line: "x".repeat(61) }, v)).toBe("line");
  });
  it("stands in for the fonts with system faces only (nothing is downloaded)", () => {
    for (const k of ["serif", "mono", "hand", "sans", "other"]) expect(previewFontFamily(k)).not.toMatch(/url|http/);
    expect(previewFontFamily("sans")).toBe("inherit");
  });
});

describe("Create's switch", () => {
  const body = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }], lengths: { min_minutes: 0.25, max_minutes: 12, presets: [1] } };
  const form = { text: "x", platform: "other", aspect: "16:9", resolution: "1080p", minutes: 1, captions: true, language: "auto", look: "auto", scenes: "auto", watermark: null, pick: { look: "auto" } } as any;
  it("is offered only when the account has a brand", () => {
    expect(parseBrandCaps(undefined)).toBeUndefined();
    expect(parseBrandCaps({ exists: false })).toEqual({ exists: false, default_on: true });
    expect(parseCapabilities(body)!.brand).toBeUndefined();   // an older server: no switch
    expect(parseCapabilities({ ...body, brand: { exists: true, default_on: true, fonts: [] } })!.brand).toEqual({ exists: true, default_on: true });
  });
  it("sends nothing while the saved brand applies and `brand: false` only when turned off", () => {
    const yes = { exists: true, default_on: true }, no = { exists: false, default_on: false };
    expect(brandRequest(yes, undefined)).toEqual({});
    expect(brandRequest(yes, true)).toEqual({});
    expect(brandRequest(yes, false)).toEqual({ brand: false });
    expect(brandRequest(no, false)).toEqual({});
    expect(brandRequest(undefined, false)).toEqual({});
    const c = parseCapabilities({ ...body, brand: { exists: true } })!;
    expect("brand" in buildOptions(form, c, true)).toBe(false);
    expect(buildOptions({ ...form, brand: false }, c, true).brand).toBe(false);
    expect("brand" in buildOptions({ ...form, brand: false }, parseCapabilities(body)!, true)).toBe(false);
    expect("brand" in buildOptions({ ...form, brand: false }, c, false)).toBe(false);   // no capabilities from the server: nothing but the length
  });
  it("counts as a changed extra when it is off, so nothing is hidden silently", () => {
    const base = { captions: true, coldOpen: false, language: "auto", watermarkChanged: false, fourK: false, soundOff: false, music: "auto", cutout: "off", split: false } as any;
    expect(changedCount(base)).toBe(0);
    expect(changedCount({ ...base, brandOff: true })).toBe(1);
  });
});

describe("words", () => {
  it("every brand string is in English and Spanish, and none is empty", () => {
    const keys = Object.keys(EN).filter((k) => k.startsWith("settings.brand.") || k.startsWith("create.brand_"));
    expect(keys.length).toBeGreaterThanOrEqual(30);
    for (const k of keys) { expect(ES[k], k).toBeTruthy(); expect(EN[k], k).toBeTruthy(); }
    expect(ES["create.brand_title"]).not.toBe(EN["create.brand_title"]);
  });
});
