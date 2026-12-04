// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): reading the review's `understood` lines and the video's `delivery` record. The server answers are the REAL ones of the server
// code (understood.fixture.json, written by backend/scripts/understood_fixture.py), so the two sides cannot drift apart unnoticed.
import { describe, expect, it } from "vitest";
import fx from "./understood.fixture.json";
import { FALLBACK_CAPS, defaultForm, normalize, parseBrief } from "./create";
import type { Capabilities } from "./create";
import { MAX_DELIVERY_ROWS, MAX_UNDERSTOOD, applyOffer, confirmSecondsWith, parseDelivery, parseUnderstood, usableLines } from "./understood";

const caps: Capabilities = {
  ...FALLBACK_CAPS,
  aspects: [{ id: "16:9", label: "Landscape", ready: true }, { id: "9:16", label: "Vertical", ready: true }, { id: "1:1", label: "Square", ready: false }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9", "9:16", "1:1"] }],
  platforms: [{ id: "youtube", label: "YouTube", aspect: "16:9", resolution: "1080p", recommended_minutes: 3, max_minutes: null, supports_4k: true, note_4k: null },
    { id: "tiktok", label: "TikTok", aspect: "9:16", resolution: "1080p", recommended_minutes: 0.5, max_minutes: 30, supports_4k: false, note_4k: null },
    { id: "other", label: "Just a video", aspect: "16:9", resolution: "1080p", recommended_minutes: 3, max_minutes: null, supports_4k: true, note_4k: null }],
  lengths: { min_minutes: 0.25, max_minutes: 12, presets: [0.5, 1, 2, 3] },
};
const form = (patch = {}) => normalize({ ...defaultForm(caps, null), platform: "other", aspect: "16:9", minutes: 2, ...patch }, caps);
const U = fx.understood, D = fx.delivery;

describe("the review's understood lines", () => {
  it("reads the server's lines as they are, in both languages", () => {
    expect(parseUnderstood(U.four.en.understood).map((l) => l.line)).toEqual(["No music", "No captions", "Plain light background", "Made as a list of 5"]);
    expect(parseUnderstood(U.four.es.understood).map((l) => l.line)).toEqual(["Sin música", "Sin subtítulos", "Fondo liso claro", "En formato de lista de 5"]);
    expect(parseUnderstood(U.one.en.understood)).toEqual([{ code: "music.off", kind: "applied", line: "No music", source: "words" }]);
    expect(parseUnderstood(U.setting.en.understood)).toEqual([{ code: "captions.off.setting", kind: "setting", line: "No captions (your setting)", source: "form" }]);
    expect(parseUnderstood(U.none.en.understood)).toEqual([]);
  });
  it("an offer carries its button word and the form change", () => {
    const offer = parseUnderstood(U.offer.es.understood)[1];
    expect(offer).toEqual({ code: "offer.platform.tiktok", kind: "offer", line: "¿Hacerlo para TikTok (9:16)?", source: "words", action: "Usar", apply: { platform: "tiktok", aspect: "9:16" } });
  });
  it("anything missing or malformed is nothing to show, never an error", () => {
    for (const bad of [undefined, null, "x", 3, {}, [null, 1, "a", {}], [{ code: "a" }], [{ code: "a", line: "A", kind: "new_kind" }], [{ code: "o", line: "Make it?", kind: "offer" }], [{ code: "o", line: "Make it?", kind: "offer", action: "Use", apply: {} }]]) expect(parseUnderstood(bad)).toEqual([]);
  });
  it("at most four lines, one per code, at most one offer, long text cut", () => {
    const many = Array.from({ length: 9 }, (_, i) => ({ code: `c${i}`, kind: "applied", line: `Line ${i}`, source: "words" }));
    expect(parseUnderstood(many)).toHaveLength(MAX_UNDERSTOOD);
    expect(parseUnderstood([many[0], many[0], many[1]]).map((l) => l.code)).toEqual(["c0", "c1"]);
    const o = (code: string) => ({ code, kind: "offer", line: "Make it vertical?", action: "Use", apply: { aspect: "9:16" }, source: "words" });
    expect(parseUnderstood([o("a"), o("b")]).map((l) => l.code)).toEqual(["a"]);
    expect(parseUnderstood([{ code: "x", kind: "applied", line: "y".repeat(400) }])[0].line).toHaveLength(90);
  });
  it("the review answer carries them only when it lets the video go on", () => {
    const ok = parseBrief(200, { status: "ok", brief: {}, understood: U.four.en.understood });
    expect(ok.status === "ok" && ok.understood?.length).toBe(4);
    const plain = parseBrief(200, { status: "ok", brief: {} });
    expect(plain).toEqual({ status: "ok", brief: {} });                                   // an older server, or nothing understood: the answer is what it always was
    expect(parseBrief(200, { status: "ok", brief: {}, understood: [] })).toEqual({ status: "ok", brief: {} });
    expect("understood" in parseBrief(200, { status: "questions", questions: [{ id: "a", text: "Who?", options: [{ id: "k", label: "Kids" }] }], understood: U.one.en.understood })).toBe(false);
    expect("understood" in parseBrief(500, { understood: U.one.en.understood })).toBe(false);   // the check failed: never show anything
  });
});

describe("the offer: Use changes the platform and the shape, nothing else", () => {
  it("applies the platform with its shape and keeps the length and the quality the person chose", () => {
    const f = form({ minutes: 2 });
    const next = applyOffer(f, caps, { platform: "tiktok", aspect: "9:16" })!;
    expect([next.platform, next.aspect, next.minutes, next.resolution, next.text]).toEqual(["tiktok", "9:16", 2, f.resolution, f.text]);
    expect(applyOffer(f, caps, { aspect: "9:16" })).toMatchObject({ platform: "other", aspect: "9:16", minutes: 2 });
  });
  it("is null when the tap would change nothing or the stage does not offer it", () => {
    expect(applyOffer(form({ platform: "tiktok", aspect: "9:16" }), caps, { platform: "tiktok", aspect: "9:16" })).toBeNull();
    expect(applyOffer(form({ aspect: "9:16" }), caps, { aspect: "9:16" })).toBeNull();
    expect(applyOffer(form(), caps, { platform: "reels", aspect: "9:16" })).toBeNull();     // not a platform of this stage
    expect(applyOffer(form(), caps, { aspect: "1:1" })).toBeNull();                         // a shape that is not ready
    expect(applyOffer(form(), caps, { platform: "other" })).toBeNull();
    expect(applyOffer(form(), caps, undefined)).toBeNull();
    expect(applyOffer(form(), caps, {})).toBeNull();
  });
  it("an offer that would do nothing is not shown; the other lines stay", () => {
    const lines = parseUnderstood(U.offer.en.understood);
    expect(usableLines(lines, form(), caps).map((l) => l.kind)).toEqual(["applied", "offer"]);
    expect(usableLines(lines, form({ platform: "tiktok", aspect: "9:16" }), caps).map((l) => l.kind)).toEqual(["applied"]);
    expect(usableLines(undefined, form(), caps)).toEqual([]);
  });
  it("the countdown gets one second per line, nine at most", () => {
    expect([0, 1, 4, 9, -2, NaN].map(confirmSecondsWith)).toEqual([5, 6, 9, 9, 5, 5]);
  });
});

describe("the finished video: What we did with your request", () => {
  it("made as asked: every wish is a row, the wish says it all", () => {
    const v = parseDelivery(D.as_asked.en)!;
    expect(v.state).toBe("as_asked");
    expect(v.rows).toEqual(["No music", "No captions", "Plain background", "Light background"].map((title) => ({ status: "applied", title, line: null })));
    expect(parseDelivery(D.as_asked.es)!.rows.map((r) => r.title)).toEqual(["Sin música", "Sin subtítulos", "Fondo liso", "Fondo claro"]);
  });
  it("adapted: what changed comes first with its reason, then what was done, then information", () => {
    const v = parseDelivery(D.adapted.en)!;
    expect(v.state).toBe("adapted");
    expect(v.rows.map((r) => [r.status, r.title])).toEqual([["adapted", "Whiteboard look"], ["adapted", "Scenes"], ["applied", "No music"], ["not_checked", "Made as a list of 5"]]);
    expect(v.rows[0].line).toBe("The look you asked for is not available here yet.");
    expect(v.rows[2].line).toBeNull();
    expect(parseDelivery(D.adapted.es)!.rows[1]).toEqual({ status: "adapted", title: "Escenas", line: "Una escena de tipo gráfico no se pudo dibujar bien y se muestra como tarjeta de texto." });
  });
  it("information alone is still made as asked", () => {
    expect(parseDelivery(D.info_only.en)).toEqual({ state: "as_asked", rows: [{ status: "not_checked", title: "Facts", line: "Facts were not checked for this video." }] });
  });
  it("no record, or nothing that can be said plainly: nothing at all", () => {
    for (const bad of [D.none.en, null, undefined, "x", { delivery: [] }, { delivery: "x" }, { delivery: [{ field: "other", status: "adapted" }] }, { delivery: [{ status: "applied", line: "Music: none." }] }, { delivery: [{ status: "new", title: "A" }] }]) expect(parseDelivery(bad)).toBeNull();
  });
  it("a row without a title uses its sentence; the same row twice is one; at most eight", () => {
    expect(parseDelivery({ delivery: [{ status: "adapted", line: "A scene was shortened." }] })!.rows).toEqual([{ status: "adapted", title: "A scene was shortened.", line: null }]);
    expect(parseDelivery({ delivery: [{ status: "adapted", title: "Scenes", line: "x" }, { status: "adapted", title: "Scenes", line: "x" }] })!.rows).toHaveLength(1);
    expect(parseDelivery({ delivery: Array.from({ length: 20 }, (_, i) => ({ status: "applied", title: `T${i}` })) })!.rows).toHaveLength(MAX_DELIVERY_ROWS);
  });
});
