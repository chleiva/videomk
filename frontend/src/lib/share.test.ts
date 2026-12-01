import { describe, expect, it, vi } from "vitest";
import { NOTICE_VERSION, createShare, getShare, isShareUrl, mapShareAnswer, revokeShare, shareAvailable, shareUrlFor } from "./share";

const TOKEN = "AbCdEfGhIjKlMnOpQrSt_-";
describe("share links", () => {
  it("is hidden until the share API address is set, and only https counts", () => {
    expect(shareAvailable("")).toBe(false);
    expect(shareAvailable("http://x.example")).toBe(false);
    expect(shareAvailable("https://x.execute-api.eu-west-1.amazonaws.com")).toBe(true);
  });
  it("builds the per-video address with the ids encoded", () => {
    expect(shareUrlFor("u 1", "v/2", "https://api.example")).toBe("https://api.example/users/u%201/videos/v%2F2/share");
  });
  it("accepts only a real share address", () => {
    expect(isShareUrl(`https://share.example.com/${TOKEN}`)).toBe(true);
    for (const bad of ["http://share.example.com/" + TOKEN, "https://share.example.com/short", `https://share.example.com/${TOKEN}/x`, "javascript:alert(1)", null, 5]) expect(isShareUrl(bad)).toBe(false);
  });
  it("maps the answers", () => {
    expect(mapShareAnswer(200, { shared: true, token: TOKEN, url: `https://d1.cloudfront.net/${TOKEN}` })).toEqual({ ok: true, state: { shared: true, url: `https://d1.cloudfront.net/${TOKEN}` } });
    expect(mapShareAnswer(200, { shared: true, url: `https://d1.cloudfront.net/${TOKEN}`, created_at: 1764590000 })).toEqual({ ok: true, state: { shared: true, url: `https://d1.cloudfront.net/${TOKEN}`, createdAt: 1764590000 } });
    expect(mapShareAnswer(400, { code: "notice_required" })).toEqual({ ok: false, kind: "notice" });
    expect(mapShareAnswer(200, { shared: true, url: "https://evil.example/x" })).toEqual({ ok: false, kind: "error" });
    expect(mapShareAnswer(200, { shared: false })).toEqual({ ok: true, state: { shared: false } });
    expect(mapShareAnswer(409, { code: "not_ready" })).toEqual({ ok: false, kind: "not_ready" });
    expect(mapShareAnswer(403, {})).toEqual({ ok: false, kind: "auth" });
    expect(mapShareAnswer(500, {})).toEqual({ ok: false, kind: "error" });
  });
});

vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));

describe("the link is created only with the warning acknowledged", () => {
  it("sends the notice version in the body of every create, and `replace` only when asked", async () => {
    const calls: any[] = [];
    vi.stubGlobal("fetch", async (url: string, init: any) => { calls.push({ url, init }); return { status: 200, json: async () => ({ shared: false }) }; });
    const B = "https://api.example";
    await createShare("v1", {}, B);
    await createShare("v1", { replace: true }, B);
    await getShare("v1", B);
    await revokeShare("v1", B);
    expect(NOTICE_VERSION).toBe("v1");
    expect(JSON.parse(calls[0].init.body)).toEqual({ notice: "v1" });
    expect(JSON.parse(calls[1].init.body)).toEqual({ notice: "v1", replace: true });
    expect(calls[2].init.body).toBeUndefined();
    expect(calls.map((c) => c.init.method)).toEqual(["POST", "POST", "GET", "DELETE"]);
    expect(calls.every((c) => c.url === "https://api.example/users/u1/videos/v1/share")).toBe(true);
    vi.unstubAllGlobals();
  });
  it("does nothing without the share service address", async () => {
    expect(await createShare("v1", {}, "")).toEqual({ ok: false, kind: "unavailable" });
  });
});
