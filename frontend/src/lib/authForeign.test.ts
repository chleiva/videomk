// R442: the web build was switched from the QA back end to the production one while this browser still held the QA sign-in and a copy of the QA video list. The server answers 401 to a token of
// another sign-in, the list kept showing its cached cards without pictures, and a video opened with "Couldn't load this video". Now: a token of another app client is never sent (the person signs in
// again), a 401 refreshes once and asks again, and a session that cannot be renewed goes to sign-in.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./config", async (orig) => ({ ...(await orig<typeof import("./config")>()), COGNITO_CLIENT_ID: "web-client" }));
import { authedCall, getTokensIfAvailable, tokensAreForeign } from "./auth";

const tok = (claims: Record<string, unknown>) => `h.${btoa(JSON.stringify(claims))}.s`;
const mem = () => { const m = new Map<string, string>(); return { m, getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };
let local: ReturnType<typeof mem>, session: ReturnType<typeof mem>, assign: ReturnType<typeof vi.fn>;
const signIn = (claims: Record<string, unknown>, expiresIn = 3600_000) => local.setItem("vmk_auth_tokens", JSON.stringify({ access_token: "a", id_token: tok(claims), refresh_token: "r", expires_at: Date.now() + expiresIn }));
const answer = (status: number, body: unknown = {}) => new Response(JSON.stringify(body), { status });

describe("tokens of another sign-in (R442)", () => {
  beforeEach(() => {
    local = mem(); session = mem(); assign = vi.fn();
    vi.stubGlobal("localStorage", local); vi.stubGlobal("sessionStorage", session);
    vi.stubGlobal("location", { pathname: "/generations", search: "", origin: "https://app.videomk.com", hostname: "app.videomk.com", assign });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("tokensAreForeign: only a different `aud` counts; no aud or garbage is trusted as before", () => {
    expect(tokensAreForeign({ id_token: tok({ sub: "u", aud: "web-client" }) })).toBe(false);
    expect(tokensAreForeign({ id_token: tok({ sub: "u", aud: "7g62qa-client" }) })).toBe(true);
    expect(tokensAreForeign({ id_token: tok({ sub: "u" }) })).toBe(false);
    expect(tokensAreForeign({ id_token: "not-a-token" })).toBe(false);
  });

  it("a foreign session is no session: tokens and the cached video list are removed, nothing is sent", async () => {
    signIn({ sub: "u", aud: "7g62qa-client" });
    session.setItem("vmk_tasks", "[{\"id\":\"x\"}]");
    expect(await getTokensIfAvailable()).toBeNull();
    expect(local.m.has("vmk_auth_tokens")).toBe(false);
    expect(session.m.has("vmk_tasks")).toBe(false);
  });

  it("a session of this client is kept", async () => {
    signIn({ sub: "u", aud: "web-client" });
    expect((await getTokensIfAvailable())?.refresh_token).toBe("r");
  });
});

describe("authedCall (R442)", () => {
  beforeEach(() => {
    local = mem(); session = mem(); assign = vi.fn();
    vi.stubGlobal("localStorage", local); vi.stubGlobal("sessionStorage", session);
    vi.stubGlobal("location", { pathname: "/generations", search: "", origin: "https://app.videomk.com", hostname: "app.videomk.com", assign });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("an answer other than 401 is returned as it is, with the header that was used", async () => {
    signIn({ sub: "user-1", aud: "web-client" });
    const call = vi.fn().mockResolvedValue(answer(200, { items: [] }));
    const out = await authedCall(call);
    expect(out.res.status).toBe(200);
    expect(out.userId).toBe("user-1");
    expect(call).toHaveBeenCalledTimes(1);
  });

  it("a 401 refreshes the token once and asks again with the new one", async () => {
    signIn({ sub: "user-1", aud: "web-client" });
    const fresh = tok({ sub: "user-1", aud: "web-client", n: 2 });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(200, { access_token: "a2", id_token: fresh, expires_in: 3600 })));   // the sign-in server's refresh answer
    const call = vi.fn().mockResolvedValueOnce(answer(401)).mockResolvedValueOnce(answer(200));
    const out = await authedCall(call);
    expect(call).toHaveBeenCalledTimes(2);
    expect(call.mock.calls[1][0].Authorization).toBe(`Bearer ${fresh}`);
    expect(out.res.status).toBe(200);
  });

  it("a 401 that cannot be renewed sends the person to sign in (no answer is returned)", async () => {
    signIn({ sub: "user-1", aud: "web-client" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(400, { error: "invalid_grant" })));
    const call = vi.fn().mockResolvedValue(answer(401));
    let settled = false;
    void authedCall(call).then(() => { settled = true; }, () => { settled = true; });
    await new Promise((r) => setTimeout(r, 30));
    expect(assign).toHaveBeenCalled();
    expect(local.m.has("vmk_auth_tokens")).toBe(false);
    expect(settled).toBe(false);
  });
});
