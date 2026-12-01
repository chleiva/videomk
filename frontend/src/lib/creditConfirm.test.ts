// R340: the credits confirmation after the first review: the review's credits block, the countdown (fake timers), the brief answers, strings in both languages, and the rules of the page
// (no number before the review, a token only from the review, a 409 re-reviews by itself). Pure logic: the component only draws it (components/app/creditConfirm.test.tsx).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { CONFIRM_SECONDS, TICK_MS, confirmReduce, confirmSeconds, confirmStart, drained, parseReviewCredits, secondsLeft } from "./creditConfirm";
import type { ConfirmEvent, ConfirmState } from "./creditConfirm";
import { parseBrief } from "./create";
import { startOutcome } from "./api";
import { translate } from "./i18n";

const block = (o: Record<string, unknown> = {}) => ({ credits: 9, base_credits: 9, extra_scenes: null, balance: 40, enough: true, unlimited: false, price_token: "q1.p.s", ...o });

describe("the credits of the review", () => {
  it("reads the final credits, the extra-scenes line apart from the base, the balance and the token", () => {
    expect(parseReviewCredits(block())).toEqual({ credits: 9, baseCredits: 9, extra: null, balance: 40, enough: true, unlimited: false, token: "q1.p.s" });
    const x = parseReviewCredits(block({ credits: 9, extra_scenes: { credits: 2, base_credits: 7, refund_if_none: true } }))!;
    expect(x.baseCredits).toBe(7); expect(x.extra).toEqual({ credits: 2, baseCredits: 7, refundIfNone: true });
  });
  it("whole credits, rounded up; nothing usable is no confirmation (Create just goes on)", () => {
    expect(parseReviewCredits(block({ credits: 2.1 }))!.credits).toBe(3);
    for (const bad of [null, {}, { credits: "9" }, { credits: -1 }, { credits: NaN }]) expect(parseReviewCredits(bad)).toBeNull();
    expect(parseReviewCredits(block({ price_token: "" }))!.token).toBeNull();
  });
});

describe("the brief answers", () => {
  it("ok carries the credits only when the server sent them; a server that predates it reads as before", () => {
    expect(parseBrief(200, { status: "ok", brief: { a: "b" }, credits: block() })).toMatchObject({ status: "ok", brief: { a: "b" }, credits: { credits: 9, token: "q1.p.s" } });
    expect(parseBrief(200, { status: "ok", brief: { a: "b" } })).toEqual({ status: "ok", brief: { a: "b" } });
    expect(parseBrief(200, { status: "ok" })).toEqual({ status: "ok" });
  });
  it("needs_credits is its own answer with the numbers", () => {
    expect(parseBrief(200, { status: "needs_credits", needed: 9, balance: 4, credits: block({ enough: false }) })).toMatchObject({ status: "needs_credits", needed: 9, balance: 4, credits: { enough: false } });
    expect(parseBrief(200, { status: "needs_credits", needed: 9 })).toMatchObject({ status: "needs_credits", needed: 9, balance: 0 });
  });
  it("a 409 price_changed is still read (an old or inconsistent token) so the page can review again", () => {
    expect(startOutcome(409, { code: "price_changed", credits: 3, quoted: 1, reason: "changed", message: "m" })).toMatchObject({ ok: false, kind: "price_changed", credits: 3 });
  });
});

describe("the countdown", () => {
  const run = (s: ConfirmState, ...es: ConfirmEvent[]) => es.reduce(confirmReduce, s);
  it("5 seconds by default, draining from 1 to 0, 'Starts in 5 s' until the last tenth", () => {
    expect(CONFIRM_SECONDS).toBe(5);
    let s = confirmStart();
    expect([s.phase, secondsLeft(s), drained(s)]).toEqual(["counting", 5, 1]);
    s = run(s, { type: "tick", dtMs: 100 });
    expect(secondsLeft(s)).toBe(5);
    s = run(s, { type: "tick", dtMs: 900 });
    expect(secondsLeft(s)).toBe(4);
    s = run(s, { type: "tick", dtMs: 3999 });
    expect([s.phase, secondsLeft(s)]).toEqual(["counting", 1]);
    s = run(s, { type: "tick", dtMs: 1 });
    expect(s).toMatchObject({ phase: "started", why: "timer", remainingMs: 0 }); expect(drained(s)).toBe(0);
  });
  it("Pause holds the clock, Resume goes on; ticks while paused change nothing", () => {
    let s = run(confirmStart(), { type: "tick", dtMs: 2000 }, { type: "pause" });
    const held = s.remainingMs;
    s = run(s, { type: "tick", dtMs: 60000 });
    expect([s.phase, s.remainingMs]).toEqual(["paused", held]);
    s = run(s, { type: "resume" }, { type: "tick", dtMs: 3000 });
    expect(s.phase).toBe("started");
  });
  it("Start now, leaving the page and Cancel settle it once; nothing changes it afterwards", () => {
    expect(run(confirmStart(), { type: "now" })).toMatchObject({ phase: "started", why: "now" });
    expect(run(confirmStart(), { type: "left" })).toMatchObject({ phase: "started", why: "left" });
    const c = run(confirmStart(), { type: "cancel" });
    expect(c.phase).toBe("cancelled");
    expect(run(c, { type: "now" }, { type: "tick", dtMs: 99999 }, { type: "left" }).phase).toBe("cancelled");
    expect(run(confirmStart(), { type: "now" }, { type: "cancel" }).phase).toBe("started");   // the video is on its way: a late Cancel does not pretend to stop it
  });
  it("a screen reader gets at least 10 seconds; the default and a longer setting are kept", () => {
    expect(confirmSeconds()).toBe(5); expect(confirmSeconds({ assistive: true })).toBe(10); expect(confirmSeconds({ assistive: true, seconds: 20 })).toBe(20); expect(confirmSeconds({ seconds: 8 })).toBe(8);
  });
  describe("with the timers the page uses (fake clock)", () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });
    function drive() {
      let s = confirmStart(); const started = vi.fn(); let last = Date.now();
      const id = setInterval(() => { const now = Date.now(); s = confirmReduce(s, { type: "tick", dtMs: now - last }); last = now; if (s.phase === "started") { clearInterval(id); started(s.why); } }, TICK_MS);
      return { get s() { return s; }, started, stop: () => clearInterval(id) };
    }
    it("goes on by itself after 5 s, once, never earlier", () => {
      const d = drive();
      vi.advanceTimersByTime(4900); expect(d.started).not.toHaveBeenCalled(); expect(secondsLeft(d.s)).toBe(1);
      vi.advanceTimersByTime(200); expect(d.started).toHaveBeenCalledTimes(1); expect(d.started).toHaveBeenCalledWith("timer");
      vi.advanceTimersByTime(10000); expect(d.started).toHaveBeenCalledTimes(1);
    });
    it("a throttled background timer cannot make it late: the elapsed time is real", () => {
      const d = drive();
      vi.setSystemTime(Date.now() + 5200); vi.advanceTimersByTime(TICK_MS);
      expect(d.started).toHaveBeenCalledWith("timer");
    });
  });
});

describe("strings and rules", () => {
  const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
  const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
  it("English and Spanish: credits wording only, singular and plural", () => {
    expect(en("create.confirm_title", { n: 9 })).toBe("This video will use 9 credits"); expect(en("create.confirm_title", { n: 1 })).toBe("This video will use 1 credit");
    expect(es("create.confirm_title", { n: 9 })).toBe("Este video usará 9 créditos"); expect(es("create.confirm_title", { n: 1 })).toBe("Este video usará 1 crédito");
    expect(en("create.confirm_starts_in", { n: 5 })).toBe("Starts in 5 s"); expect(es("create.confirm_starts_in", { n: 5 })).toBe("Empieza en 5 s");
    expect([en("create.confirm_cancel"), en("create.confirm_start_now"), en("create.confirm_pause"), en("create.confirm_resume")]).toEqual(["Cancel", "Start now", "Pause", "Resume"]);
    expect([es("create.confirm_cancel"), es("create.confirm_start_now"), es("create.confirm_pause"), es("create.confirm_resume")]).toEqual(["Cancelar", "Empezar ya", "Pausa", "Seguir"]);
    expect(en("create.confirm_short_title", { needed: 9, balance: 4 })).toBe("You need 9 credits and have 4"); expect(es("create.confirm_short_title", { needed: 9, balance: 4 })).toBe("Necesitas 9 créditos y tienes 4");
    for (const k of ["create.confirm_title", "create.confirm_starts_in", "create.confirm_paused", "create.confirm_sr_hint", "create.confirm_extra", "create.confirm_extra_refund", "create.confirm_short_title", "create.confirm_short_body", "create.confirm_short_edit", "create.confirm_ready"]) {
      for (const text of [en(k, { n: 3, base: 1, extra: 2, needed: 3, balance: 1 }), es(k, { n: 3, base: 1, extra: 2, needed: 3, balance: 1 })]) expect(text).not.toMatch(/\b(price|cost|precio|cuesta|costo)\b/i);
    }
  });
  const composer = readFileSync(new URL("../components/app/Composer.tsx", import.meta.url), "utf8");
  it("the Create button shows no number and the form shows no credits before the review", () => {
    expect(composer).not.toContain("go-cost"); expect(composer).not.toContain("priceShown"); expect(composer).not.toContain("create.first_caption"); expect(composer).not.toContain("cx.price.loading");
  });
  it("Create gets the token of the review only, never the pre-review quote's", () => {
    expect(composer).toContain("const token = reviewToken;"); expect(composer).not.toMatch(/tokenFor\(qc\.snapshot\(\)\)\s*:\s*null/);
    expect(composer).toContain("credits_for"); expect(composer).toContain("await rereview()");
  });
});
