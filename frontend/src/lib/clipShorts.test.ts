import { describe, expect, it } from "vitest";
import { clock, defaultTicked, orderedTicked, parseShorts, shortsOutcome, totalCredits } from "./clipShorts";

const SERVER = { shorts: { video_id: "v1", status: "ready", select_credits: 2, balance: 40, unlimited: false, captions: true, how: "model", language: "en",
  clips: [
    { id: "c1", start_s: 523.5, end_s: 572.93, seconds: 49.43, title: "Humans or robots for space exploration?", why: "A clear debate", hook: 78, source: "model", credits: 3, preview_t: 524.1 },
    { id: "c2", start_s: 215.07, end_s: 262.8, seconds: 47.73, title: "Can we grow all our own food in space?", why: "", hook: 72, source: "model", credits: 3, preview_t: null },
    { id: "c3", start_s: 299.13, end_s: 358.93, seconds: 59.8, title: "Growing organs in space", why: "Surprising", hook: 80, source: "model", credits: 3, preview_t: 299.7 },
    { id: "bad", start_s: 1, end_s: 30, title: "x", credits: 3 },
    { id: "c9", start_s: 40, end_s: 30, title: "reversed", credits: 3 },
  ] } };

describe("parseShorts", () => {
  it("reads the server's offer and drops what it cannot use", () => {
    const o = parseShorts(SERVER);
    expect(o?.status).toBe("ready");
    if (o?.status !== "ready") return;
    expect(o.clips.map((c) => c.id)).toEqual(["c1", "c2", "c3"]);
    expect(o.clips[1].previewT).toBeNull();
    expect(o.selectCredits).toBe(2);
  });
  it("peek, none and nothing", () => {
    expect(parseShorts({ shorts: { video_id: "v1", status: "available" } })).toEqual({ status: "available", videoId: "v1" });
    expect(parseShorts({ shorts: { video_id: "v1", status: "none", reason: "too_short" } })).toEqual({ status: "none", videoId: "v1", reason: "too_short" });
    expect(parseShorts({ shorts: { video_id: "v1", status: "ready", clips: [] } })).toEqual({ status: "none", videoId: "v1", reason: "not_found" });
    expect(parseShorts({ shorts: null, reason: "off" })).toBeNull();
    expect(parseShorts({})).toBeNull();
    expect(parseShorts({ shorts: { status: "ready" } })).toBeNull();
  });
});

describe("price and ticks", () => {
  const o = parseShorts(SERVER);
  if (o?.status !== "ready") throw new Error("fixture");
  it("ticks the strongest moments first, at most two", () => {
    expect(defaultTicked(o.clips)).toEqual(["c1", "c2"]);
    expect(defaultTicked(o.clips.map((c) => ({ ...c, hook: 10 })))).toEqual(["c1"]);
  });
  it("adds the selection once, nothing when nothing is ticked", () => {
    expect(totalCredits(o, ["c1"])).toBe(5);
    expect(totalCredits(o, ["c1", "c3"])).toBe(8);
    expect(totalCredits(o, [])).toBe(0);
  });
  it("keeps the server's order", () => { expect(orderedTicked(o.clips, ["c3", "c1"])).toEqual(["c1", "c3"]); });
  it("clock", () => { expect([clock(0), clock(49.43), clock(65), clock(723.4)]).toEqual(["0:00", "0:49", "1:05", "12:03"]); });
});

describe("shortsOutcome", () => {
  it("maps the server's answers", () => {
    expect(shortsOutcome(202, { videos: [{ video_id: "a", clip: "c1" }], credits: 5 })).toEqual({ ok: true, videos: [{ videoId: "a", clip: "c1" }], credits: 5, stopped: null });
    expect(shortsOutcome(202, { videos: [{ video_id: "a", clip: "c1" }], credits: 5, stopped: "credits" })).toMatchObject({ ok: true, stopped: "credits" });
    expect(shortsOutcome(409, { code: "price_changed", credits: 9 })).toEqual({ ok: false, kind: "price", credits: 9 });
    expect(shortsOutcome(402, { needed: 8, balance: 2 })).toEqual({ ok: false, kind: "credits", needed: 8, balance: 2 });
    expect(shortsOutcome(409, { code: "shorts_unavailable", reason: "off" })).toEqual({ ok: false, kind: "off" });
    expect(shortsOutcome(409, { code: "shorts_unavailable", reason: "not_offered" })).toEqual({ ok: false, kind: "gone" });
    expect(shortsOutcome(500, {})).toEqual({ ok: false, kind: "error" });
  });
});
