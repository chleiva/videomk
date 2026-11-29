import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));
vi.mock("./config", () => ({ apiGateway: { brief: (u: string) => `https://api.test/users/${u}/videos/brief`, capabilities: (u: string) => `https://api.test/users/${u}/capabilities`, generateVideo: (u: string) => `https://api.test/users/${u}/videos/generate` } }));

import { buildOptions, checkRequest, defaultForm, normalize, requestKey, FALLBACK_CAPS } from "./create";
import { startOutcome } from "./api";
import type { Capabilities } from "./create";
import { videoAssetsExtra } from "./videoClips";
import { startGeneration } from "./api";

// the chips of the server: 15 s, 30 s, 45 s, 1, 2, 3, 5, 8, 12 min
const CHIPS = [0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12];
const caps: Capabilities = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }, { id: "2160p", label: "4K", credits_multiplier: 3, aspects: ["16:9"] }],
  platforms: [{ id: "other", label: "Just a video", aspect: "16:9", resolution: "1080p", recommended_minutes: 1, max_minutes: null, supports_4k: true, note_4k: null }],
  languages: [],
  lengths: { min_minutes: 0.25, max_minutes: 12, presets: CHIPS },
};

const ok = () => new Response(JSON.stringify({ status: "ok", brief: {} }), { status: 200 });
const bodyOf = (m: ReturnType<typeof vi.fn>, i = 0) => JSON.parse((m.mock.calls[i][1] as RequestInit).body as string);

describe("the clarifying-question call carries the ready clips (video_assets)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends the ready clip ids, with the same cap as generate", async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok()); vi.stubGlobal("fetch", fetchMock);
    await checkRequest("A day at the fair with my kids", { target_minutes: 0.5 }, [], videoAssetsExtra(["c1", "c2", "c1", "c3"], 2));
    expect(bodyOf(fetchMock)).toMatchObject({ video_assets: ["c1", "c2"], media_count: 0, answers: [], options: { target_minutes: 0.5 } });
  });

  it("sends none when there are no clips, and again on a later turn next to all the answers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok()); vi.stubGlobal("fetch", fetchMock);
    await checkRequest("A day at the fair with my kids", {}, [], videoAssetsExtra([]));
    expect("video_assets" in bodyOf(fetchMock, 0)).toBe(false);
    await checkRequest("A day at the fair with my kids", {}, [{ id: "tone", skip: true }] as never, videoAssetsExtra(["c1"]));
    expect(bodyOf(fetchMock, 1).video_assets).toEqual(["c1"]);
    expect(bodyOf(fetchMock, 1).answers).toHaveLength(1);
  });

  it("media_count is the number of PHOTOS attached (it was always 0 when photos were attached), floored and never negative", async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok()); vi.stubGlobal("fetch", fetchMock);
    await checkRequest("A day at the fair with my kids", {}, [], {}, 7);
    expect(bodyOf(fetchMock, 0).media_count).toBe(7);
    await checkRequest("A day at the fair with my kids", {}, [], {}, 2.9);
    expect(bodyOf(fetchMock, 1).media_count).toBe(2);
    await checkRequest("A day at the fair with my kids", {}, [], {}, -4);
    expect(bodyOf(fetchMock, 2).media_count).toBe(0);
    await checkRequest("A day at the fair with my kids", {}, [], { library_media: [{ id: "v1", start: 1, sound: false }] }, 3);
    expect(bodyOf(fetchMock, 3)).toMatchObject({ media_count: 3, library_media: [{ id: "v1", start: 1, sound: false }] });
  });

  it("a request made without the argument is the request it always was", async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok()); vi.stubGlobal("fetch", fetchMock);
    await checkRequest("A day at the fair with my kids", {}, []);
    expect(Object.keys(bodyOf(fetchMock)).sort()).toEqual(["answers", "media_count", "options", "prompt"]);
  });
});

describe("every length chip arrives as chosen", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("form -> options -> check -> generate keeps the chip, at 4K as well", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response(JSON.stringify({ status: "ok", video_id: "v1" }), { status: 202 })); vi.stubGlobal("fetch", fetchMock);
    let n = 0;
    for (const m of CHIPS) {
      const f = normalize({ ...defaultForm(caps), resolution: "2160p", minutes: m }, caps);
      expect(f.minutes).toBe(m);
      const o = buildOptions(f, caps, true);
      expect(o).toMatchObject({ target_minutes: m, resolution: "2160p" });
      await checkRequest("A day at the fair with my kids", o, [], videoAssetsExtra(["c1"]));
      expect(bodyOf(fetchMock, n).options.target_minutes).toBe(m);
      await startGeneration("A day at the fair with my kids", "req-12345678", { ...o, ...videoAssetsExtra(["c1", "c2"]) });
      expect(bodyOf(fetchMock, n + 1)).toMatchObject({ target_minutes: m, resolution: "2160p", video_assets: ["c1", "c2"], client_request_id: "req-12345678" });
      n += 2;
    }
  });

  it("the request key (idempotency) is the same for the same chip and different for every other chip", () => {
    const keys = CHIPS.map((m) => requestKey("A day at the fair", buildOptions(normalize({ ...defaultForm(caps), minutes: m }, caps), caps, true), null));
    expect(new Set(keys).size).toBe(CHIPS.length);
    CHIPS.forEach((m, i) => expect(requestKey("A day at the fair", buildOptions(normalize({ ...defaultForm(caps), minutes: m }, caps), caps, true), null)).toBe(keys[i]));
    expect(requestKey("A day at the fair", { target_minutes: 0.5 }, null)).not.toBe(requestKey("A day at the fair", { target_minutes: 0.5, video_assets: ["c1"] }, null));
  });

  it("the built-in fallback chips are kept too (30 s stays 0.5)", () => {
    for (const m of FALLBACK_CAPS.lengths.presets) expect(normalize({ ...defaultForm(FALLBACK_CAPS), minutes: m }, FALLBACK_CAPS).minutes).toBe(m);
    expect(buildOptions(normalize({ ...defaultForm(FALLBACK_CAPS), minutes: 0.5 }, FALLBACK_CAPS), FALLBACK_CAPS, false)).toEqual({ target_minutes: 0.5 });
  });
});

describe("generate says a My media video's cut is not ready", () => {
  it("409 video_preparing and video_not_prepared are 'invalid' answers that carry their code, so Create can prepare again and send once more", () => {
    for (const code of ["video_preparing", "video_not_prepared"]) expect(startOutcome(409, { code, message: "m" })).toMatchObject({ ok: false, kind: "invalid", code });
  });
});
