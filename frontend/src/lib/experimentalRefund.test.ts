// R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): reading the server's refund status, the one rule for the row, what the call answers, and the exact words in both languages.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { VideoRefund } from "./experimentalRefund";
import { noteRefundLineSeen, parseRefundCaps, parseVideoRefund, refundLineSeen, refundOutcome, refundView, REFUND_LINE_SHOWS, showRefundLine } from "./experimentalRefund";
import { parseExperimental } from "./looks";
import { normalizeItem } from "./videos";
import { translate } from "./i18n";
import en from "../i18n/app-player.en.json";
import es from "../i18n/app-player.es.json";
import cen from "../i18n/app-create.en.json";
import ces from "../i18n/app-create.es.json";

const WIRE = { state: "offer", credits: 3, until: "2026-12-14T10:00:00Z", features: ["cutout_person"], names: "Person cut-out", body: "Person cut-out is still experimental. We will give you the credits for this video back, one time.",
  confirm_body: "This is a one-time courtesy for the experimental Person cut-out. Your video stays in your library, marked as refunded." } as const;
const OFFER: Extract<VideoRefund, { state: "offer" }> = { state: "offer", credits: 3, until: "2026-12-14T10:00:00Z", features: ["cutout_person"], names: "Person cut-out", body: WIRE.body, confirmBody: WIRE.confirm_body };
const USED = { at: "2026-12-01T09:30:00Z", credits: 3 };

describe("reading the status", () => {
  it("capabilities.experimental.refund: absent means off, used is null until the account took it", () => {
    expect(parseRefundCaps(undefined)).toBeUndefined();
    expect(parseRefundCaps("on")).toBeUndefined();
    expect(parseRefundCaps({ days: 14, used: null })).toEqual({ days: 14, used: null });
    expect(parseRefundCaps({ days: 14, used: USED })).toEqual({ days: 14, used: USED });
    expect(parseRefundCaps({ used: { at: "yesterday", credits: 2 } })).toEqual({ days: 14, used: null });   // a date the page cannot read is not "used"
  });
  it("is carried by parseExperimental, and a server without it leaves it out", () => {
    expect(parseExperimental({ looks: ["cartoon"], refund: { days: 14, used: null } })!.refund).toEqual({ days: 14, used: null });
    expect(parseExperimental({ looks: ["cartoon"] })!.refund).toBeUndefined();
  });
  it("the video record's offer and refunded state", () => {
    expect(parseVideoRefund(WIRE)).toEqual(OFFER);
    // R412: an offer that does not name the real feature is never shown (an older server sends none), whatever else it says
    expect(parseVideoRefund({ state: "offer", credits: 3, until: WIRE.until })).toBeUndefined();
    expect(parseVideoRefund({ ...WIRE, features: [] })).toBeUndefined();
    expect(parseVideoRefund({ ...WIRE, names: "" })).toBeUndefined();
    expect(parseVideoRefund({ ...WIRE, body: undefined })).toBeUndefined();
    expect(parseVideoRefund({ state: "refunded", credits: 3, at: "2026-12-01T09:30:00Z" })).toEqual({ state: "refunded", credits: 3, at: "2026-12-01T09:30:00Z" });
    for (const bad of [undefined, null, 3, {}, { state: "offer" }, { state: "offer", credits: 0 }, { state: "refunded", credits: 3 }, { state: "x", credits: 3 }]) expect(parseVideoRefund(bad)).toBeUndefined();
  });
  it("the list item keeps the field, and a list refresh sees it change", () => {
    expect(normalizeItem({ video_id: "v1", status: "COMPLETE", experimental: true, experimental_refund: WIRE })!.experimental_refund).toEqual(OFFER);
    expect(normalizeItem({ video_id: "v1", status: "COMPLETE" })!.experimental_refund).toBeUndefined();
  });
});

describe("the one rule for the row", () => {
  const caps = { days: 14, used: null };
  it("an offer needs an experimental video, the switch on, the account unused and the server's offer for this video", () => {
    expect(refundView(true, caps, OFFER)).toEqual({ kind: "offer", credits: 3, names: "Person cut-out", body: OFFER.body, confirmBody: OFFER.confirmBody });
    expect(refundView(false, caps, OFFER)).toBeNull();                      // not an experimental video
    expect(refundView(true, undefined, OFFER)).toBeNull();                  // the switch is off (no refund block)
    expect(refundView(true, caps, undefined)).toBeNull();                   // outside the days, a video that cost nothing, an older server
  });
  it("once the account used it, every experimental video says so, with the date", () => {
    expect(refundView(true, { days: 14, used: USED }, OFFER)).toEqual({ kind: "used", at: USED.at });
    expect(refundView(true, { days: 14, used: USED }, undefined)).toEqual({ kind: "used", at: USED.at });
    expect(refundView(false, { days: 14, used: USED }, undefined)).toBeNull();
  });
  it("the refunded video shows its own date", () => {
    expect(refundView(true, caps, { state: "refunded", credits: 3, at: "2026-12-02T00:00:00Z" })).toEqual({ kind: "used", at: "2026-12-02T00:00:00Z" });
  });
});

describe("what the call answers", () => {
  it("200 is success (also a second tap of the same video)", () => {
    expect(refundOutcome(200, { ok: true, credits: 3, at: "2026-12-01T09:30:00Z", already: true })).toEqual({ ok: true, credits: 3, at: "2026-12-01T09:30:00Z" });
  });
  it("409 already_used, 404, the switch off and a failure are told apart", () => {
    expect(refundOutcome(409, { code: "already_used", message: "m" })).toEqual({ ok: false, kind: "used", message: "m" });
    expect(refundOutcome(404, { code: "not_found" })).toMatchObject({ ok: false, kind: "gone" });
    expect(refundOutcome(409, { code: "experimental_refund_off", message: "m" })).toMatchObject({ ok: false, kind: "unavailable", message: "m" });
    expect(refundOutcome(409, { code: "window_over" })).toMatchObject({ kind: "unavailable" });
    expect(refundOutcome(500, null)).toEqual({ ok: false, kind: "error", message: undefined });
  });
});

describe("the line under the picker", () => {
  afterEach(() => { try { localStorage.clear(); } catch { /* none */ } });
  it("shows only for an experimental look, once the refund is used, and only the first few times", () => {
    const used = { days: 14, used: USED };
    expect(showRefundLine(true, used, 0)).toBe(true);
    expect(showRefundLine(false, used, 0)).toBe(false);
    expect(showRefundLine(true, { days: 14, used: null }, 0)).toBe(false);
    expect(showRefundLine(true, undefined, 0)).toBe(false);
    expect(showRefundLine(true, used, REFUND_LINE_SHOWS)).toBe(false);
  });
  it("counts the times it was shown", () => {
    const store: Record<string, string> = {};
    vi.stubGlobal("localStorage", { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } });
    expect(refundLineSeen()).toBe(0); noteRefundLineSeen(); noteRefundLineSeen(); expect(refundLineSeen()).toBe(2);
    vi.unstubAllGlobals();
  });
});

describe("the words", () => {
  const E = en as Record<string, string>, S = es as Record<string, string>;
  const t = (k: string, l: "en" | "es", p?: Record<string, string | number>) => translate(k, l, p);
  it("English, exactly", () => {
    expect(t("watch.xref_title", "en")).toBe("Not what you hoped for?");
    expect(t("watch.xref_action", "en")).toBe("Get my credits back");
    expect(t("watch.xref_confirm_title", "en", { n: 3 })).toBe("Get 3 credits back?");
    expect(t("watch.xref_confirm_title", "en", { n: 1 })).toBe("Get 1 credit back?");
    expect([t("watch.xref_confirm", "en"), t("watch.xref_keep", "en")]).toEqual(["Get my credits back", "Keep as is"]);
    expect(t("watch.xref_done", "en", { n: 3, names: "Person cut-out" })).toBe("Done. 3 credits are back in your balance. Thank you for trying Person cut-out while we improve it.");
    expect(t("watch.xref_done", "en", { n: 1, names: "Cartoon" })).toBe("Done. 1 credit is back in your balance. Thank you for trying Cartoon while we improve it.");
    expect(t("watch.xref_used", "en", { date: "1 Dec 2026" })).toBe("One-time refund for an experimental feature used on 1 Dec 2026.");
    expect(t("create.xref_used_line", "en")).toBe("You have used your one-time Cartoon refund. From here, Cartoon videos use credits like any other video. We keep improving it.");
  });
  it("Spanish, exactly (the style is Animado)", () => {
    expect(t("watch.xref_title", "es")).toBe("¿No salió como esperabas?");
    expect(t("watch.xref_action", "es")).toBe("Recuperar mis créditos");
    expect(t("watch.xref_confirm_title", "es", { n: 3 })).toBe("¿Recuperar 3 créditos?");
    expect(t("watch.xref_confirm_title", "es", { n: 1 })).toBe("¿Recuperar 1 crédito?");
    expect([t("watch.xref_confirm", "es"), t("watch.xref_keep", "es")]).toEqual(["Recuperar mis créditos", "Dejarlo así"]);
    expect(t("watch.xref_done", "es", { n: 3, names: "Animado" })).toBe("Listo. 3 créditos volvieron a tu saldo. Gracias por probar Animado mientras lo mejoramos.");
    expect(t("watch.xref_done", "es", { n: 1, names: "Animado" })).toBe("Listo. 1 crédito volvió a tu saldo. Gracias por probar Animado mientras lo mejoramos.");
    expect(t("watch.xref_used", "es", { date: "1 dic 2026" })).toBe("Devolución única por una función experimental usada el 1 dic 2026.");
    expect(t("create.xref_used_line", "es")).toBe("Ya usaste tu devolución única de Animado. Desde ahora, los videos Animado usan créditos como cualquier otro video. Seguimos mejorándolo.");
  });
  it("never blames, never says no refunds, no dashes as punctuation", () => {
    const all = [...Object.entries(E).filter(([k]) => k.startsWith("watch.xref")), ...Object.entries(S).filter(([k]) => k.startsWith("watch.xref")),
      ["a", (cen as Record<string, string>)["create.xref_used_line"]], ["b", (ces as Record<string, string>)["create.xref_used_line"]]];
    expect(all.length).toBe(18);
    for (const [k, v] of all) {
      expect(v, k).not.toMatch(/[—–]| - /);
      expect(v.toLowerCase(), k).not.toMatch(/cost is on you|won't refund|will not refund|already know the quality|no refunds|no hay reembolsos|corre por tu cuenta|ya conoces la calidad/);
    }
  });
});
