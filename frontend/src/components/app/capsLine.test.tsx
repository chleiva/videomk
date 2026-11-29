// R218: the options line, drawn: a real button with a 48 px target, the sentence, one polite status region that is always in the page and says a failure once.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import CapsLine, { SpokenCaps, spokenCaps } from "./CapsLine";
import { capsNotice } from "../../lib/capsLoad";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const failed = capsNotice("failed", false, "server")!;

describe("CapsLine", () => {
  it("a failure is the true sentence with Try again as a proper button", () => {
    const m = html(<CapsLine notice={failed} t={en} onTryAgain={() => {}} />);
    expect(m).toContain("The options did not load: our server had a problem, not your connection.");
    expect(m).toMatch(/<button type="button" class="caps-retry"[^>]*>Try again<\/button>/);
    expect(m).toContain('data-problem="server"');
  });
  it("in Spanish the same line is Spanish, with Reintentar", () => {
    const m = html(<CapsLine notice={capsNotice("failed", true, "connection")!} t={es} onTryAgain={() => {}} />);
    expect(m).toContain("No pudimos actualizar las opciones"); expect(m).toContain(">Reintentar</button>");
  });
  it("Loading options… has no button (nothing to press while a try is out)", () => {
    const m = html(<CapsLine notice={capsNotice("loading", false, "server")!} t={en} onTryAgain={() => {}} />);
    expect(m).toContain("Loading options…"); expect(m).not.toContain("<button");
  });
  it("a sign-in problem says sign in and offers Try again", () => {
    const m = html(<CapsLine notice={capsNotice("failed", false, "signin")!} t={en} onTryAgain={() => {}} />);
    expect(m).toContain("Please sign in again to load the options."); expect(m).toContain("Try again");
  });
  it("the Try again target is 48 px and the line wraps on a phone", () => {
    const css = readFileSync(new URL("../../styles/app-b.css", import.meta.url), "utf8");
    expect(css).toMatch(/\.caps-retry \{[^}]*min-height: 3rem;[^}]*min-width: 3rem/);
    expect(css).toMatch(/\.caps-line \{[^}]*flex-wrap: wrap/);
  });
});

describe("the polite status region", () => {
  it("is always in the page, polite, and holds the text it is given", () => {
    expect(html(<SpokenCaps text="" />)).toMatch(/role="status" aria-live="polite"[^>]*><\/div>/);
    expect(html(<SpokenCaps text="x" />)).toContain(">x</div>");
  });
  it("says a failure when it appears, stays quiet for the quiet tries, and empties when the line is gone", () => {
    const loading = capsNotice("loading", false, "server")!;
    let said = spokenCaps("", failed, en);
    expect(said).toBe(en("create.caps_failed_server"));
    said = spokenCaps(said, loading, en); expect(said).toBe(en("create.caps_failed_server"));   // not "Loading options…", and not said again
    expect(spokenCaps(said, null, en)).toBe("");
    expect(spokenCaps("", loading, en)).toBe("");
    expect(spokenCaps(en("create.caps_failed_server"), capsNotice("failed", false, "signin"), en)).toBe(en("create.caps_failed_signin"));   // another reason: said
  });
});
