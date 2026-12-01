// R340: the confirmation drawn (markup, accessibility, reduced motion, both languages). The countdown itself is tested with fake timers in lib/creditConfirm.test.ts.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { CreditConfirm, CreditShort } from "./CreditConfirm";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const noop = () => {};
const draw = (o: Partial<Parameters<typeof CreditConfirm>[0]> = {}, t = en) => html(<CreditConfirm credits={9} reducedMotion={false} t={t} onStart={noop} onCancel={noop} {...o} />);

describe("the confirmation", () => {
  it("says the credits once, as a polite status, with the count down in text only for the eye", () => {
    const m = draw();
    expect(m).toContain("This video will use 9 credits");
    expect(m).toContain('role="status"'); expect(m).toContain('role="group"');
    expect(m).toMatch(/<p class="cc-sub" aria-hidden="true"[^>]*>Starts in 5 s<\/p>/);   // the ticking text is hidden from a screen reader: no chatter
    expect(m).toContain("It starts by itself in 5 seconds. Move to a button to pause.");   // said once, with how to get more time
    expect(m).toContain('data-phase="counting"');
  });
  it("three real buttons: Cancel, Pause, Start now; none steals focus on arrival", () => {
    const m = draw();
    expect((m.match(/<button/g) ?? []).length).toBe(3);
    for (const w of ["Cancel", "Pause", "Start now"]) expect(m).toContain(`>${w}</button>`);
    expect(m).not.toContain("autofocus"); expect(m).not.toContain("autoFocus"); expect(m).not.toContain('aria-modal');
    expect(m).toContain('aria-pressed="false"');
  });
  it("the bar is drawn, full at the start, and hidden from assistive technology", () => {
    const m = draw();
    expect(m).toMatch(/class="cc-bar" aria-hidden="true"[^>]*><span style="transform:scaleX\(1\.000\)"/);
  });
  it("reduced motion: no bar at all, the number still counts", () => {
    const m = draw({ reducedMotion: true });
    expect(m).not.toContain("cc-bar"); expect(m).toContain('data-reduced="1"'); expect(m).toContain("Starts in 5 s");
  });
  it("a longer time (screen reader setting) shows its own number", () => {
    expect(draw({ seconds: 10 })).toContain("Starts in 10 s");
  });
  it("the extra-scenes line shows the base and the extra apart, and says they come back if none are needed", () => {
    const m = draw({ credits: 9, extra: { credits: 2, baseCredits: 7, refundIfNone: true } });
    expect(m).toContain("7 + 2 for extra scenes."); expect(m).toContain("Refunded if none are needed.");
    expect(draw()).not.toContain("cc-extra");
  });
  it("Spanish, singular and plural", () => {
    const m = draw({ credits: 1 }, es);
    expect(m).toContain("Este video usará 1 crédito"); expect(m).toContain("Empieza en 5 s"); expect(m).toContain(">Cancelar</button>"); expect(m).toContain(">Empezar ya</button>");
  });
});

describe("not enough credits", () => {
  it("says what is needed and what there is, offers credits and the way back, before any work", () => {
    const m = html(<CreditShort needed={9} balance={4} t={en} onEdit={noop} />);
    expect(m).toContain("You need 9 credits and have 4"); expect(m).toContain("Nothing was started and nothing was used."); expect(m).toContain("Get credits"); expect(m).toContain("Edit request");
    expect(m).toContain('data-testid="credit-short"');
    expect(html(<CreditShort needed={9} balance={4} t={es} onEdit={noop} />)).toContain("Necesitas 9 créditos y tienes 4");
  });
});
