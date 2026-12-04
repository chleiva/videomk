// AI flow slice 5 (docs/UNDERSTOOD_LINES.md), drawn: the quiet "We understood" lines inside the credit confirmation, and "What we did with your request" on a finished video.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import fx from "../../lib/understood.fixture.json";
import { UnderstoodLines, spokenUnderstood } from "./UnderstoodLines";
import { CreditConfirm } from "./CreditConfirm";
import DeliveryNote from "../DeliveryNote";
import { parseDelivery, parseUnderstood } from "../../lib/understood";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const U = fx.understood, D = fx.delivery;
const count = (m: string, re: RegExp) => (m.match(re) || []).length;

describe("We understood", () => {
  it("no lines draws nothing at all", () => {
    expect(html(<UnderstoodLines lines={[]} t={en} />)).toBe("");
  });
  it("one line: a labelled group with one item and no button", () => {
    const m = html(<UnderstoodLines lines={parseUnderstood(U.one.en.understood)} t={en} />);
    expect(m).toContain('role="group" aria-label="We understood"');
    expect(count(m, /<li /g)).toBe(1); expect(m).toContain(">No music</span>"); expect(m).not.toContain("<button");
  });
  it("four lines in Spanish, in the server's order", () => {
    const m = html(<UnderstoodLines lines={parseUnderstood(U.four.es.understood)} t={es} />);
    expect(m).toContain('aria-label="Entendimos"');
    expect([...m.matchAll(/class="understood-text">([^<]+)</g)].map((x) => x[1])).toEqual(["Sin música", "Sin subtítulos", "Fondo liso claro", "En formato de lista de 5"]);
  });
  it("the offer is the only line with a button, a real one with the server's word", () => {
    const m = html(<UnderstoodLines lines={parseUnderstood(U.mixed.en.understood)} t={en} onUse={() => {}} />);
    expect(count(m, /<button /g)).toBe(1);
    expect(m).toMatch(/<li class="understood-line is-offer"[^>]*>.*Make it for TikTok \(9:16\)\?<\/span><button type="button" class="understood-use"[^>]*>Use<\/button><\/span><\/li>/);
    expect(m).toContain('class="understood-line is-not_available" data-code="look.cartoon_in_style"');
  });
  it("marks are decorative; the lines are said once by the page's polite region", () => {
    const lines = parseUnderstood(U.offer.en.understood);
    expect(html(<UnderstoodLines lines={lines} t={en} />)).not.toMatch(/aria-live|role="status"/);
    expect(spokenUnderstood(lines, en)).toBe("We understood: No music. Make it for TikTok (9:16)?");
    expect(spokenUnderstood(parseUnderstood(U.four.es.understood), es)).toBe("Entendimos: Sin música. Sin subtítulos. Fondo liso claro. En formato de lista de 5.");
    expect(spokenUnderstood([], en)).toBe("");
  });
  it("sits inside the credit confirmation, after the bar and before the buttons; without lines the card is what it was", () => {
    const card = (kids?: any) => html(<CreditConfirm credits={3} t={en} reducedMotion={false} onStart={() => {}} onCancel={() => {}}>{kids}</CreditConfirm>);
    const m = card(<UnderstoodLines lines={parseUnderstood(U.one.en.understood)} t={en} />);
    expect(m.indexOf('class="cc-bar"')).toBeLessThan(m.indexOf('class="understood"'));
    expect(m.indexOf('class="understood"')).toBeLessThan(m.indexOf('class="cc-actions"'));
    expect(card(<UnderstoodLines lines={[]} t={en} />)).toBe(card());
  });
});

describe("What we did with your request", () => {
  it("made as asked: one calm line, closed, the rows there for a tap", () => {
    const m = html(<DeliveryNote view={parseDelivery(D.as_asked.en)!} t={en} />);
    expect(m).toContain('data-state="as_asked"'); expect(m).toContain(">What we did with your request</h2>");
    expect(m).toMatch(/<button type="button" class="did-summary" aria-expanded="false" aria-controls="[^"]+"/);
    expect(m).toContain(">Made as you asked</span>");
    expect(m).toMatch(/<ul id="[^"]+" class="did-list" role="list" hidden="">/);
    expect(count(m, /<li /g)).toBe(3);   // one row for the background, worded as Create words it ("Plain light background")
  });
  it("adapted: open by itself, what changed first with its reason, the status said to a screen reader", () => {
    const m = html(<DeliveryNote view={parseDelivery(D.adapted.en)!} t={en} />);
    expect(m).toContain('data-state="adapted"'); expect(m).toContain('aria-expanded="true"'); expect(m).toContain(">Made with a few changes</span>");
    expect(m).not.toContain('hidden=""');
    expect(m).toMatch(/<li class="did-row is-adapted"[^>]*>.*<span class="sr-only-vmk">Adapted: <\/span>Whiteboard look<\/span><span class="did-row-line">The look you asked for is not available here yet\.<\/span>/);
    expect(m.indexOf("Whiteboard look")).toBeLessThan(m.indexOf("No music"));
  });
  it("in Spanish", () => {
    const m = html(<DeliveryNote view={parseDelivery(D.adapted.es)!} t={es} />);
    expect(m).toContain(">Qué hicimos con tu solicitud</h2>"); expect(m).toContain(">Hecho con algunos cambios</span>"); expect(m).toContain("Adaptado: </span>Estilo pizarra");
    expect(html(<DeliveryNote view={parseDelivery(D.as_asked.es)!} t={es} />)).toContain(">Hecho como lo pediste</span>");
  });
  it("every status has its spoken word in both languages", () => {
    for (const s of ["applied", "adapted", "not_available", "not_checked", "ignored"]) for (const t of [en, es]) expect(t(`watch.did_st.${s}`)).not.toContain("watch.");
  });
});

describe("the stylesheet", () => {
  const css = readFileSync(new URL("../../styles/understood.css", import.meta.url), "utf8");
  it("uses tokens only, a 44 px target for the two controls, a focus ring, and rests under reduced motion", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).toMatch(/\.understood-use \{[^}]*min-height: var\(--min-touch\)[^}]*min-width: var\(--min-touch\)/);
    expect(css).toMatch(/\.did-summary \{[^}]*min-height: var\(--min-touch\)/);
    expect(css).toMatch(/\.understood-use:focus-visible/); expect(css).toMatch(/\.did-summary:focus-visible/);
    expect(css).toMatch(/prefers-reduced-motion: reduce/);
  });
});

describe("Script mode: the one question (slice 7, docs/SCRIPT_MODE.md)", () => {
  const S = fx.understood as Record<string, Record<string, { understood: unknown }>>;
  const ask = (t = en, loc: "en" | "es" = "en") => parseUnderstood(S.script_ask[loc].understood);
  const card = (waiting: boolean, t = en, loc: "en" | "es" = "en") => html(<CreditConfirm credits={4} t={t} reducedMotion={false} waiting={waiting} answers={[...ask(t, loc)[0].answers!].reverse()} onAnswer={() => {}} onStart={() => {}} onCancel={() => {}}>
    <UnderstoodLines lines={waiting ? ask(t, loc) : []} t={t} /></CreditConfirm>);
  it("the question is a line of its own (no 'We understood' caption over it alone) that names the card's answer group", () => {
    const m = html(<UnderstoodLines lines={ask()} t={en} />);
    expect(m).not.toContain("understood-title"); expect(m).toContain('aria-label="We understood"');
    expect(m).toContain('<li class="understood-line is-ask" data-code="script.ask" data-source="inferred">');
    expect(m).toContain('<span class="understood-text" id="cc-question">Use your text as written?</span>');
    expect(m).not.toContain("<button");
  });
  it("while it waits the card's buttons are Cancel and the two answers (the last one filled); no bar, no Pause, no Start now; the line says why", () => {
    const m = card(true);
    expect(m).not.toContain("cc-bar"); expect(m).not.toContain(">Pause</button>"); expect(m).not.toContain(">Start now</button>");
    expect(m).toContain('<div class="cc-actions is-asking" role="group" aria-labelledby="cc-question">');
    expect([...m.matchAll(/<button type="button" class="([^"]+)"[^>]*>([^<]+)<\/button>/g)].map((x) => [x[1], x[2]])).toEqual([
      ["btn btn-line btn-sm cc-cancel", "Cancel"], ["btn btn-sm cc-answer btn-line", "Make a video about it"], ["btn btn-sm cc-answer btn-primary", "As written"]]);
    expect(m).toMatch(/<p class="cc-sub" aria-hidden="true"[^>]*>Choose an answer to continue<\/p>/);
    const e = card(true, es, "es");
    expect(e).toContain(">Elige una respuesta para seguir</p>"); expect(e).toContain(">Hacer un video sobre él</button>"); expect(e).toContain(">Tal como está</button>");
  });
  it("a text too long to use as written has ONE way on: the line under the title says so (not 'Choose an answer'), in English and Spanish", () => {
    const one = (t = en) => html(<CreditConfirm credits={4} t={t} reducedMotion={false} waiting answers={[{ id: "about", label: t("create.confirm_cancel") }]} onAnswer={() => {}} onStart={() => {}} onCancel={() => {}} />);
    expect(one()).toMatch(/<p class="cc-sub" aria-hidden="true"[^>]*>Shorten your text, or make a video about it<\/p>/); expect(one()).not.toContain("Choose an answer");
    expect(one(es)).toContain(">Acorta tu texto o haz un video sobre él</p>");
  });
  it("answered (or no question) the card is the card of before: the answers never show", () => {
    const m = card(false);
    expect(m).toContain(">Start now</button>"); expect(m).not.toContain("cc-answer"); expect(m).not.toContain("is-asking");
  });
  it("on a phone the answers are full width, the filled one first, and Cancel is a quiet line under them", () => {
    const css = readFileSync(new URL("../../styles/credit-confirm.css", import.meta.url), "utf8");
    expect(css).toMatch(/\.cc-actions\.is-asking \{ grid-template-columns: minmax\(0, 1fr\); \}/);
    expect(css).toMatch(/\.cc-actions\.is-asking > \.btn-primary \{ order: 1; \}/); expect(css).toMatch(/\.cc-actions\.is-asking > \.cc-cancel \{ order: 3;/);
  });
});
