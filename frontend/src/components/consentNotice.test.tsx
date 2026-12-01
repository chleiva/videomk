import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { ConsentNotice } from "./ConsentToast";
import { translate } from "../lib/i18n";
import { NON_ESSENTIAL, CHOICE_KEY, CONSENT_VERSION, allowsNonEssential, asksForChoice, readChoice, saveChoice, shouldShowNotice } from "../lib/consentNotice";

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m }; };
const tt = (l: "en" | "es") => (k: string) => translate(k, l);

describe("R350 storage notice: the logic", () => {
  it("shows until it has been seen, then not again", () => {
    const s = mem();
    expect(shouldShowNotice(s)).toBe(true);
    saveChoice("acknowledged", s, 1700000000000);
    expect(readChoice(s)).toBe("acknowledged");
    expect(shouldShowNotice(s)).toBe(false);
    expect(s.m.get("consent.timestamp")).toBe("1700000000000");
    expect(s.m.get("consent.version")).toBe(String(CONSENT_VERSION));
  });
  it("asks again when the version changed or the value is unknown", () => {
    const s = mem();
    saveChoice("necessary_only", s);
    s.setItem("consent.version", "0");
    expect(shouldShowNotice(s)).toBe(true);
    s.setItem("consent.version", String(CONSENT_VERSION)); s.setItem(CHOICE_KEY, "yes please");
    expect(readChoice(s)).toBeNull();
  });
  it("works without storage (private mode): the notice shows, nothing throws", () => {
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(shouldShowNotice(broken)).toBe(true);
    expect(() => saveChoice("acknowledged", broken)).not.toThrow();
    expect(shouldShowNotice(null)).toBe(true);
  });
  it("today there is nothing non-essential, so the notice only informs and never grants more", () => {
    expect(NON_ESSENTIAL).toEqual([]);
    expect(asksForChoice()).toBe(false);
    const s = mem(); saveChoice("accepted_all", s);
    expect(allowsNonEssential(s)).toBe(false);   // with no category, "accept all" opens nothing
  });
});

describe.each(["en", "es"] as const)("R350 storage notice: the markup (%s)", (l) => {
  const info = html(<ConsentNotice t={tt(l)} privacyHref="https://videomk.com/privacy/" ask={false} onChoose={() => {}} />);
  const ask = html(<ConsentNotice t={tt(l)} privacyHref="https://videomk.com/privacy/" ask={true} onChoose={() => {}} />);
  it("is a labelled, non-modal region with a title, text and a link to the privacy page", () => {
    expect(info).toContain('role="region"');
    expect(info).not.toContain("aria-modal");
    expect(info).toContain('aria-labelledby="consent-note-title"');
    expect(info).toContain('href="https://videomk.com/privacy/"');
    expect(info).toContain(translate("consent.title", l));
  });
  it("informs with one button when nothing needs a choice", () => {
    expect((info.match(/<button/g) ?? []).length).toBe(1);
    expect(info).toContain(translate("consent.ok", l));
  });
  it("when a category is added: two buttons of the same kind, reject first", () => {
    const b = ask.match(/<button[^>]*class="([^"]*)"/g) ?? [];
    expect(b.length).toBe(2);
    expect(b[0].match(/class="([^"]*)"/)![1]).toBe(b[1].match(/class="([^"]*)"/)![1]);
    expect(ask.indexOf(translate("consent.reject", l))).toBeLessThan(ask.indexOf(translate("consent.accept", l)));
  });
  it("makes no claim the product does not keep: no 'only sign-in' wording", () => {
    expect(translate("consent.body", l)).not.toMatch(/solo lo que mantiene|only what keeps you signed in/i);
  });
});

describe("R350: nothing in the website source talks to a tracker or a third-party font host", () => {
  const files: string[] = [];
  const walk = (d: string) => { for (const n of readdirSync(d)) { const p = join(d, n); if (statSync(p).isDirectory()) walk(p); else if (/\.(astro|tsx?|css|html|mjs)$/.test(n) && !/\.test\./.test(n)) files.push(p); } };
  walk(join(__dirname, ".."));
  it("has no analytics, ad, error-reporting or Google Fonts hosts", () => {
    const bad = /(googletagmanager|google-analytics|doubleclick\.net|fonts\.googleapis|fonts\.gstatic|facebook\.net|connect\.facebook|hotjar|segment\.(io|com)|mixpanel|sentry\.io|plausible\.io|posthog|clarity\.ms|youtube\.com\/embed|player\.vimeo)/i;
    const hits = files.filter((f) => bad.test(readFileSync(f, "utf8")));
    expect(hits).toEqual([]);
  });
});
