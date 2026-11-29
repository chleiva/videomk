// R218: the one forced token refresh the capabilities request makes after a 401. Offline or a sign-in server error is a connection problem (the tokens stay); only a refresh token the
// sign-in server no longer accepts ends the session.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { refreshAuthorizationNow } from "./auth";

const idToken = `h.${btoa(JSON.stringify({ sub: "user-9" }))}.s`;
const mem = () => { const m = new Map<string, string>(); return { m, getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };
let store: ReturnType<typeof mem>;
const signedIn = () => store.setItem("vmk_auth_tokens", JSON.stringify({ access_token: "a", id_token: "old.x.y", refresh_token: "r", expires_at: Date.now() + 3600_000 }));

describe("refreshAuthorizationNow", () => {
  beforeEach(() => { store = mem(); vi.stubGlobal("localStorage", store); });
  afterEach(() => vi.unstubAllGlobals());

  it("is null when there is nothing to refresh with", async () => { expect(await refreshAuthorizationNow()).toBeNull(); });

  it("returns the new header and keeps the new tokens (and the old refresh token)", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ access_token: "a2", id_token: idToken, expires_in: 3600 }), { status: 200 })));
    expect(await refreshAuthorizationNow()).toEqual({ Authorization: `Bearer ${idToken}`, userId: "user-9" });
    expect(JSON.parse(store.m.get("vmk_auth_tokens")!)).toMatchObject({ id_token: idToken, refresh_token: "r" });
  });

  it("a refresh token the server no longer accepts ends the session (null, tokens removed)", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"error":"invalid_grant"}', { status: 400 })));
    expect(await refreshAuthorizationNow()).toBeNull();
    expect(store.m.has("vmk_auth_tokens")).toBe(false);
  });

  it("offline or a sign-in server error THROWS and keeps the session: that is a connection problem, not a sign-out", async () => {
    signedIn();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(refreshAuthorizationNow()).rejects.toThrow();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 503 })));
    await expect(refreshAuthorizationNow()).rejects.toThrow();
    expect(store.m.has("vmk_auth_tokens")).toBe(true);
  });
});
