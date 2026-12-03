// R429 W0 (D2): the picture option never prints alt text (the owner saw "Map of-Bengal-326-bc-gangaridai"), reserves its box, and keeps its credit line in every state.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { PictureTileView, creditLine } from "./PictureTile";
import type { TileState } from "./PictureTile";
import { translate } from "../lib/i18n";

const pic = { provider: "openverse", thumb_url: "https://example.com/thumbs/Map_of-Bengal-326-bc-gangaridai.jpg", creator: "tidewatch", license: "CC BY 4.0" };
const labelsFor = (l: "en" | "es") => ({ loading: translate("scene.pic_loading", l), error: translate("scene.err_img", l), alt: translate("scene.candidate_alt", l) });
const draw = (state: TileState, active = false, l: "en" | "es" = "en") => html(<PictureTileView pic={pic} state={state} active={active} onPick={() => {}} labels={labelsFor(l)} />);

describe("picture tile states", () => {
  it("loading: a reserved box with a skeleton, the picture hidden until it has loaded, the credit line already there", () => {
    const m = draw("loading");
    expect(m).toContain('class="pic-box"');
    expect(m).toContain('aria-busy="true"');
    expect(m).toContain("pic-skeleton");
    expect(m).toContain('data-loaded="false"');
    expect(m).toContain("Loading picture…");
    expect(m).toContain("tidewatch · CC BY 4.0");
  });
  it("loaded: the picture is shown, no skeleton, no missing tile", () => {
    const m = draw("loaded");
    expect(m).toContain('data-loaded="true"');
    expect(m).not.toContain("pic-skeleton");
    expect(m).not.toContain("pic-missing");
    expect(m).toContain('aria-busy="false"');
  });
  it("error: no <img> at all (so no alt text can print), a labelled tile instead, still a button the person can choose, credit line kept", () => {
    const m = draw("error");
    expect(m).not.toContain("<img");
    expect(m).toContain("pic-missing");
    expect(m).toContain("Couldn’t show this picture");
    expect(m).toMatch(/<button type="button"[^>]*aria-pressed="false"/);
    expect(m).not.toContain("disabled");
    expect(m).toContain("tidewatch · CC BY 4.0");
  });
  it("in every state the file name of the picture is nowhere in the text a person reads or hears", () => {
    for (const s of ["loading", "loaded", "error"] as const) {
      const m = draw(s);
      const visible = m.replace(/<img[^>]*>/g, "").replace(/<[^>]+>/g, " ");   // text nodes only
      expect(visible, s).not.toMatch(/Bengal|gangaridai|Map of/i);
      expect(m.replace(/ src="[^"]*"/, ""), s).not.toMatch(/Bengal|gangaridai/);   // not in alt, title or aria-label either
    }
  });
  it("the picture's alt is a short generic phrase and the button is named by its credit", () => {
    const m = draw("loading");
    expect(m).toContain('alt="Picture option"');
    expect(m).toContain('aria-label="tidewatch · CC BY 4.0"');
  });
  it("the chosen tile says so with aria-pressed and a class, not only colour", () => {
    expect(draw("loaded", true)).toContain('aria-pressed="true"');
    expect(draw("loaded", true)).toContain("pic-tile is-on");
    expect(draw("loaded", false)).not.toContain("is-on");
  });
  it("is Spanish in Spanish", () => {
    const m = draw("error", false, "es");
    expect(m).toContain("No se pudo mostrar esta imagen");
    expect(draw("loading", false, "es")).toContain("Cargando imagen…");
  });
  it("Unsplash shows its own name instead of a licence", () => {
    expect(creditLine({ provider: "unsplash", creator: "Mara Quill", license: "Unsplash License" })).toBe("Mara Quill · Unsplash");
    expect(creditLine(pic)).toBe("tidewatch · CC BY 4.0");
  });
});

describe("picture tile source rules", () => {
  const css = readFileSync(new URL("../styles/app.css", import.meta.url), "utf8");
  it("the box keeps 16:9 and the shimmer stops for reduced motion", () => {
    expect(css).toMatch(/\.pic-box\s*\{[^}]*aspect-ratio:\s*16 \/ 9/);
    expect(css).toMatch(/prefers-reduced-motion: reduce\)\s*\{[^}]*\.pic-skeleton\s*\{\s*animation:\s*none/);
  });
  it("the stage takes the video's shape from --ar and the overlay lives inside it", () => {
    expect(css).toMatch(/\.editor-stage\s*\{[^}]*calc\(72dvh \* var\(--ar/);
    const editor = readFileSync(new URL("./Editor.tsx", import.meta.url), "utf8");
    expect(editor).toMatch(/className="editor-stage"[\s\S]*<RenderingOverlay/);
    expect(editor).toContain('["--ar" as any]');
  });
});
