// R250: the server quote on the web (R248 API): parse, the request, the state machine, what the button shows, the debounced client, 409 price_changed, the capability flags.
import { describe, expect, it } from "vitest";
import { QUOTE_DEBOUNCE_MS, QuoteClient, parsePricing, parseQuote, priceShown, quoteBody, quoteKey, quoteReduce, quoteStart, tokenFor } from "./quote";
import type { Quote, QuoteDeps, QuoteState } from "./quote";
import { parseCapabilities } from "./create";
import { startOutcome } from "./api";

const answer = (o: Record<string, unknown> = {}) => ({
  credits: 5, credits_parts: [], minutes: 4, resolution: "1080p", model: "v2", balance: 40, enough: true, unlimited: false, eta_seconds: { low: 400, high: 720 },
  capacity: { fits_all: false, photos_fit: 60, clips_fit: 10, would_leave_out: 27, suggested_minutes: 6 }, limits: { max_total: 500, plan: "pro", max_seconds: 600, max_minutes: 10, photos_per_video: 500 },
  attachments: { photos: 75, videos: 22, sources: 0 }, allowed: true, issues: [], price_token: "q1.p.s", price_token_expires_at: "2026-11-30T12:00:00Z", ...o,
});
const input = { minutes: 4, resolution: "1080p", media: ["a", "b"], library: [{ id: "l1", start: 0, sound: true }], clips: ["c1"], declaredPhotos: 3, declaredVideos: [14.4, 20] };

describe("the quote answer", () => {
  it("reads credits, the upper end of the time, the fit, the limits, the token", () => {
    const q = parseQuote(answer())!;
    expect(q).toMatchObject({ credits: 5, etaHigh: 720, maxTotal: 500, maxMinutes: 10, plan: "pro", allowed: true, enough: true, balance: 40, token: "q1.p.s", unlimited: false });
    expect(q.capacity).toEqual({ fits_all: false, suggested_minutes: 6, would_leave_out: 27 });
  });
  it("credits are whole (rounded up); a body without usable credits is not a quote", () => {
    expect(parseQuote(answer({ credits: 2.1 }))!.credits).toBe(3);
    for (const bad of [null, {}, { credits: "5" }, { credits: -1 }, { credits: NaN }]) expect(parseQuote(bad)).toBeNull();
  });
  it("plan-limit issues carry the server's own sentence and whether there is an upgrade; one without a sentence is ignored", () => {
    const q = parseQuote(answer({ allowed: false, issues: [{ code: "plan_photos", message: "Your Free plan allows 30 in one video.", requires_plan: "pro", can_upgrade: true }, { code: "x" }] }))!;
    expect(q.issues).toEqual([{ code: "plan_photos", message: "Your Free plan allows 30 in one video.", requiresPlan: "pro", canUpgrade: true }]); expect(q.allowed).toBe(false);
  });
  it("a quote with no time, no capacity and no token still parses (everything optional)", () => {
    const q = parseQuote({ credits: 2 })!; expect(q).toMatchObject({ etaHigh: null, capacity: null, token: null, enough: null, issues: [] });
  });
});

describe("the request", () => {
  it("the Create fields that matter, plus `declared` for what is still going up", () => {
    expect(quoteBody(input)).toEqual({ target_minutes: 4, resolution: "1080p", media: ["a", "b"], library_media: [{ id: "l1", start: 0, sound: true }], video_assets: ["c1"], declared: { photos: 3, videos: [14, 20] } });
  });
  it("nothing attached: only the length and the resolution; `declared` only when something is on its way", () => {
    expect(quoteBody({ minutes: 1, resolution: "1080p", media: [], library: [], clips: [], declaredPhotos: 0, declaredVideos: [] })).toEqual({ target_minutes: 1, resolution: "1080p" });
    const base = { minutes: 1, resolution: "1080p", media: [], library: [], clips: ["c1"], declaredPhotos: 0, declaredVideos: [] };   // R364: the person's cut-out and split layout are top-level quote fields, only when chosen
    expect(quoteBody({ ...base, cutout: "person", layout: "split" })).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"], cutout: "person", layout: "split" });
    expect(quoteBody({ ...base, voice_polish: "on" })).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"], voice_polish: "on" });   // R378: free, but the price token binds to it
    expect(quoteBody({ ...base })).not.toHaveProperty("voice_polish");
    expect(quoteBody({ ...base, voice_polish: "on", voice_polish_tighten: "on" })).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"], voice_polish: "on", voice_polish_tighten: "on" });   // R388: the tighten choice binds the token too
    expect(quoteBody({ ...base })).not.toHaveProperty("voice_polish_tighten");
    expect(quoteBody({ ...base, soften: "on" })).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"], soften: "on" });   // R392: free, Experimental; the token binds to the choice
    expect(quoteBody({ ...base })).not.toHaveProperty("soften");
    expect(quoteBody({ ...base, layout: "split" })).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"], layout: "split" });
    expect(quoteBody(base)).toEqual({ target_minutes: 1, resolution: "1080p", video_assets: ["c1"] });
    expect(quoteKey(quoteBody(input))).toBe(quoteKey(quoteBody({ ...input })));
  });
});

describe("the state machine: the last good value stays, a stale answer is dropped", () => {
  const q = (credits: number): Quote => parseQuote(answer({ credits }))!;
  const run = (events: Parameters<typeof quoteReduce>[1][]): QuoteState => events.reduce(quoteReduce, quoteStart);
  it("ask -> loading; the answer for the request on screen -> ready", () => {
    expect(run([{ type: "ask", key: "A" }])).toMatchObject({ phase: "loading", quote: null });
    expect(run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }])).toMatchObject({ phase: "ready", quote: { credits: 5 }, stale: false });
  });
  it("a newer request keeps the last good quote (marked stale) while it loads; the answer of the OLD request arriving late is ignored", () => {
    const s = run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }, { type: "ask", key: "B" }]);
    expect(s).toMatchObject({ phase: "loading", stale: true, quote: { credits: 5 } });
    expect(run([{ type: "ask", key: "A" }, { type: "ask", key: "B" }, { type: "ok", key: "A", quote: q(99) }]).quote).toBeNull();
    expect(run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }, { type: "ask", key: "B" }, { type: "ok", key: "B", quote: q(7) }])).toMatchObject({ phase: "ready", stale: false, quote: { credits: 7 } });
  });
  it("a failure keeps the last good quote; asking again for a request that was answered is ready at once", () => {
    const s = run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }, { type: "ask", key: "B" }, { type: "fail", key: "B" }]);
    expect(s).toMatchObject({ phase: "error", quote: { credits: 5 }, stale: true });
    expect(run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }, { type: "ask", key: "A" }]).phase).toBe("ready");
    expect(run([{ type: "ask", key: "A" }, { type: "fail", key: "B" }]).phase).toBe("loading");   // a failure of an older request does nothing
  });
  it("a 409 price_changed replaces the number and drops the token until the next quote", () => {
    const s = run([{ type: "ask", key: "A" }, { type: "ok", key: "A", quote: q(5) }, { type: "changed", credits: 8 }]);
    expect(s.quote).toMatchObject({ credits: 8, token: null }); expect(tokenFor(s)).toBeNull();
  });
});

describe("what the Create button shows", () => {
  const ready = (credits: number): QuoteState => quoteReduce(quoteReduce(quoteStart, { type: "ask", key: "A" }), { type: "ok", key: "A", quote: parseQuote(answer({ credits }))! });
  it("with no quote on the server: the local price, always", () => { expect(priceShown(quoteStart, 3, { quoteOn: false, required: false })).toEqual({ credits: 3, loading: false }); });
  it("the quote's number when there is one (the last good one while a new one loads)", () => {
    expect(priceShown(ready(5), 3, { quoteOn: true, required: false })).toEqual({ credits: 5, loading: false });
    expect(priceShown(quoteReduce(ready(5), { type: "ask", key: "B" }), 3, { quoteOn: true, required: true })).toEqual({ credits: 5, loading: false });
  });
  it("no quote yet: the local price (silent fallback), unless the server requires the quote: then '…' while loading and no number if it failed", () => {
    const loading = quoteReduce(quoteStart, { type: "ask", key: "A" });
    expect(priceShown(loading, 3, { quoteOn: true, required: false })).toEqual({ credits: 3, loading: false });
    expect(priceShown(loading, 3, { quoteOn: true, required: true })).toEqual({ credits: null, loading: true });
    expect(priceShown(quoteReduce(loading, { type: "fail", key: "A" }), 3, { quoteOn: true, required: true })).toEqual({ credits: null, loading: false });
  });
  it("the token goes with Create only from the quote of the request on screen", () => {
    expect(tokenFor(ready(5))).toBe("q1.p.s");
    expect(tokenFor(quoteReduce(ready(5), { type: "ask", key: "B" }))).toBeNull();
    expect(tokenFor(quoteStart)).toBeNull();
  });
});

describe("the client: debounced, cancelled when stale", () => {
  function rig() {
    let now = 0; const timers = new Map<number, { at: number; fn: () => void }>(); let id = 0;
    const calls: { body: Record<string, unknown>; signal: AbortSignal; resolve: (r: any) => void }[] = [];
    const deps: QuoteDeps = {
      post: (body, signal) => new Promise((resolve) => calls.push({ body, signal, resolve })),
      setTimer: (fn, ms) => { const i = ++id; timers.set(i, { at: now + ms, fn }); return i; }, clearTimer: (i) => { timers.delete(i as number); },
    };
    const tick = (ms: number) => { now += ms; for (const [i, t] of [...timers]) if (t.at <= now) { timers.delete(i); t.fn(); } };
    return { deps, calls, tick };
  }
  const flushMicro = () => new Promise((r) => setTimeout(r, 0));
  it("a burst of changes asks the server once, after the pause, for the last one", async () => {
    const { deps, calls, tick } = rig(); const c = new QuoteClient(deps);
    c.ask({ n: 1 }); tick(100); c.ask({ n: 2 }); tick(100); c.ask({ n: 3 });
    expect(calls).toHaveLength(0);
    tick(QUOTE_DEBOUNCE_MS);
    expect(calls).toHaveLength(1); expect(calls[0].body).toEqual({ n: 3 });
  });
  it("an answer for a request that was replaced is never used; the in-flight one is aborted", async () => {
    const { deps, calls, tick } = rig(); const c = new QuoteClient(deps);
    c.ask({ n: 1 }); tick(QUOTE_DEBOUNCE_MS); c.ask({ n: 2 });
    expect(calls[0].signal.aborted).toBe(true);
    calls[0].resolve({ ok: true, body: answer({ credits: 99 }) }); await flushMicro();
    expect(c.snapshot().quote).toBeNull();
    tick(QUOTE_DEBOUNCE_MS); calls[1].resolve({ ok: true, body: answer({ credits: 7 }) }); await flushMicro();
    expect(c.snapshot()).toMatchObject({ phase: "ready", quote: { credits: 7 } });
  });
  it("the same request is not asked twice; a failure keeps the last good value; flush asks now (the tap on Create)", async () => {
    const { deps, calls, tick } = rig(); const c = new QuoteClient(deps);
    c.ask({ n: 1 }); tick(QUOTE_DEBOUNCE_MS); calls[0].resolve({ ok: true, body: answer({ credits: 5 }) }); await flushMicro();
    c.ask({ n: 1 }); tick(QUOTE_DEBOUNCE_MS * 2); expect(calls).toHaveLength(1);
    c.ask({ n: 2 }); tick(QUOTE_DEBOUNCE_MS); calls[1].resolve({ ok: false, status: 500 }); await flushMicro();
    expect(c.snapshot()).toMatchObject({ phase: "error", quote: { credits: 5 } });
    c.ask({ n: 3 }); const done = c.flush(); expect(calls).toHaveLength(3);   // flushed without waiting for the pause
    calls[2].resolve({ ok: true, body: answer({ credits: 9 }) }); await done;
    expect(c.snapshot()).toMatchObject({ phase: "ready", quote: { credits: 9 } });
  });
  it("after a 409 the same request is asked again for a fresh token", async () => {
    const { deps, calls, tick } = rig(); const c = new QuoteClient(deps);
    c.ask({ n: 1 }); tick(QUOTE_DEBOUNCE_MS); calls[0].resolve({ ok: true, body: answer({ credits: 5, price_token: "old" }) }); await flushMicro();
    c.changed(8); expect(c.snapshot().quote).toMatchObject({ credits: 8, token: null });
    c.refresh({ n: 1 }); tick(QUOTE_DEBOUNCE_MS); expect(calls).toHaveLength(2);
    calls[1].resolve({ ok: true, body: answer({ credits: 8, price_token: "new" }) }); await flushMicro();
    expect(tokenFor(c.snapshot())).toBe("new");
  });
});

describe("capabilities: the quote, the pricing block and the look flag", () => {
  const base = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }], lengths: { min_minutes: 0.5, max_minutes: 12, presets: [1, 2] } };
  it("quote true and pricing.quote_required are read; an older server has neither", () => {
    expect(parseCapabilities({ ...base, quote: true, pricing: { model: "v2", credit_scale: 10, quote_required: true, quote_path: "videos/quote" } })).toMatchObject({ quote: true, pricing: { model: "v2", creditScale: 10, quoteRequired: true } });
    const old = parseCapabilities(base)!; expect(old.quote).toBeUndefined(); expect(old.pricing).toBeUndefined();
    expect(parsePricing(null)).toBeUndefined(); expect(parsePricing({})).toEqual({ model: "v1", creditScale: 1, quoteRequired: false });
  });
  it("looks_with_media is read at the top level and inside looks", () => {
    const look = { look: { default: "auto", options: [{ id: "auto", label: "Auto" }, { id: "cartoon", label: "Cartoon", with_photos: true }] } };
    expect(parseCapabilities({ ...base, looks: look, looks_with_media: true })!.looks!.withMedia).toBe(true);
    expect(parseCapabilities({ ...base, looks: { ...look, looks_with_media: true } })!.looks!.withMedia).toBe(true);
    expect(parseCapabilities({ ...base, looks: look })!.looks!.withMedia).toBe(false);
  });
});

describe("Create's answer 409 price_changed", () => {
  it("is its own outcome with the new number, what was shown and why; nothing else is mistaken for it", () => {
    expect(startOutcome(409, { code: "price_changed", message: "m", credits: 8, quoted: 5, reason: "changed" })).toMatchObject({ ok: false, kind: "price_changed", credits: 8, quoted: 5, reason: "changed" });
    expect(startOutcome(409, { code: "video_preparing", message: "m" })).toMatchObject({ kind: "invalid", code: "video_preparing" });
    expect(startOutcome(409, { code: "price_changed", message: "m" })).toMatchObject({ kind: "invalid" });
    expect(startOutcome(200, { video_id: "v1" })).toMatchObject({ ok: true, videoId: "v1" });
  });
});
