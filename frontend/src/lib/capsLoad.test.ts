// R218 (29 Nov 2026): QA's capabilities Lambda could not start (an import error, HTTP 502) for about nine hours and the apps said "Check your connection". The web now says the true reason,
// keeps asking by itself and ends the line on the first success, like Android (R217) and iOS. No network, clock or storage here: every dependency is a stub.
import { describe, expect, it } from "vitest";
import { CapsError, QUICK_RETRY_MS, SLOW_RETRY_MS, capsCacheKey, capsNotice, classifyCaps, loadCaps, readCapsCache, requestCaps, saveCapsCache } from "./capsLoad";
import type { CapsLoadIO, CapsPhase, CapsProblem, KV } from "./capsLoad";
import { translate } from "./i18n";

type C = { id: string; fromServer: boolean };
const GOOD: C = { id: "good", fromServer: true };
const boom = (p: CapsProblem) => () => Promise.reject(new CapsError(p));

/** The screen's side of the loader: what it was told, in order. */
function screen(script: Array<() => Promise<C>>, o: { cache?: C | null; slow?: number[] } = {}) {
  const s = { caps: null as C | null, phases: [] as CapsPhase[], problems: [] as Array<CapsProblem | null>, fresh: 0, waits: [] as number[], calls: 0, onWait: (_ms: number) => {}, current: true };
  const io: CapsLoadIO<C> = {
    cached: () => o.cache ?? null,
    fetch: () => { s.calls++; const step = script.length > 1 ? script.shift()! : script[0]; return step(); },
    hasAnswer: () => s.caps !== null,
    showCached: (c) => { s.caps = c; },
    apply: (c) => { s.caps = c; s.fresh++; },
    setPhase: (p) => s.phases.push(p),
    setProblem: (p) => s.problems.push(p),
    freshAnswers: () => s.fresh,
    isCurrent: () => s.current,
    wait: async (ms) => { s.waits.push(ms); s.onWait(ms); },
    slow: o.slow ?? [],
  };
  return { s, io };
}

describe("what a failed try means", () => {
  it("says what happened instead of always blaming the connection", () => {
    expect(classifyCaps(new TypeError("Failed to fetch"))).toBe("connection");
    expect(classifyCaps(new DOMException("aborted", "AbortError"))).toBe("connection");
    expect(classifyCaps(new CapsError("server"))).toBe("server");
    expect(classifyCaps(new CapsError("signin"))).toBe("signin");
    expect(classifyCaps(new SyntaxError("not json"))).toBe("server");
  });
  it("has the documented schedule: 2, 5, 12 s, then 30 s x3, 60 s x3, 120 s x3", () => {
    expect(QUICK_RETRY_MS).toEqual([2000, 5000, 12000]);
    expect(SLOW_RETRY_MS).toEqual([30e3, 30e3, 30e3, 60e3, 60e3, 60e3, 120e3, 120e3, 120e3]);
  });
});

describe("the line", () => {
  it("is the true sentence; a server or sign-in problem never says check your connection", () => {
    expect(capsNotice("failed", false, "connection")?.key).toBe("create.caps_failed");
    expect(capsNotice("failed", true, "connection")?.key).toBe("create.caps_failed_kept");
    expect(capsNotice("failed", false, "server")?.key).toBe("create.caps_failed_server");
    expect(capsNotice("failed", true, "server")?.key).toBe("create.caps_failed_server_kept");
    expect(capsNotice("failed", true, "signin")?.key).toBe("create.caps_failed_signin");
    expect(capsNotice("failed", false, "signin")?.key).toBe("create.caps_failed_signin");
    expect(capsNotice("ready", true, null)).toBeNull();
    expect(capsNotice("failed", false, "server")?.tryAgain).toBe(true);
  });
  it("Loading options… is the line only while a quiet try is out after a failure, and never over a good answer", () => {
    expect(capsNotice("loading", false, null)).toBeNull();
    expect(capsNotice("loading", false, "server")).toMatchObject({ key: "create.caps_loading", tryAgain: false });
    expect(capsNotice("loading", true, "server")).toBeNull();
  });
  it("every sentence exists in English and Spanish, with the true reason and without a wrong blame", () => {
    for (const l of ["en", "es"] as const) {
      const t = (k: string) => translate(k, l);
      for (const k of ["create.caps_loading", "create.caps_failed", "create.caps_failed_kept", "create.caps_failed_server", "create.caps_failed_server_kept", "create.caps_failed_signin", "create.caps_try_again"]) expect(t(k), `${l} ${k}`).not.toBe(k);
      expect(t("create.caps_failed_server")).toMatch(l === "en" ? /not your connection/ : /no tu conexión/);
      expect(t("create.caps_failed_server_kept")).toMatch(l === "en" ? /last ones we have/ : /últimas que tenemos/);
      expect(t("create.caps_failed_server")).not.toMatch(/check your connection|revisa tu conexión/i);
      expect(t("create.caps_failed_signin")).not.toMatch(/connect|conexi/i);
    }
    expect(translate("create.caps_failed", "en")).toBe("We couldn't load the options. Check your connection, then tap Try again.");
    expect(translate("create.caps_try_again", "es")).toBe("Reintentar");   // the sentences say "toca Reintentar"
  });
});

describe("the loader", () => {
  it("a server that keeps answering with an error is a server problem, not a connection one", async () => {
    const { s, io } = screen([boom("server")]); await loadCaps(io);
    expect(s.phases.at(-1)).toBe("failed"); expect(s.problems.at(-1)).toBe("server"); expect(s.waits).toEqual([2000, 5000, 12000]); expect(s.caps).toBeNull();
  });
  it("a refused session says sign in at once, without waiting through the retries, and keeps the good answer", async () => {
    const { s, io } = screen([boom("signin")], { slow: [30_000] }); s.caps = GOOD;
    await loadCaps(io);
    expect(s.calls).toBe(1); expect(s.waits).toEqual([]); expect(s.phases.at(-1)).toBe("failed"); expect(s.problems.at(-1)).toBe("signin"); expect(s.caps).toBe(GOOD);
  });
  it("after the quick tries it keeps asking by itself, shows Loading while a try is out, and ends the line when one works", async () => {
    const { s, io } = screen([boom("server"), boom("server"), boom("server"), boom("server"), boom("connection"), () => Promise.resolve(GOOD)], { slow: [30_000, 30_000, 60_000] });
    await loadCaps(io);
    expect(s.waits).toEqual([2000, 5000, 12000, 30_000, 30_000]);   // the 60 s gap was never needed
    expect(s.calls).toBe(6); expect(s.caps).toBe(GOOD); expect(s.phases.at(-1)).toBe("ready"); expect(s.problems.at(-1)).toBeNull();
    expect(s.phases).toEqual(["loading", "failed", "loading", "failed", "loading", "ready"]);   // the line, "Loading options…", the line, "Loading options…", gone
    expect(s.problems.at(-2)).toBe("connection");   // the last failed try was a network one: the line followed what happened
  });
  it("with a good answer on screen the quiet tries do not flash Loading over it", async () => {
    const { s, io } = screen([boom("server"), boom("server"), boom("server"), boom("server"), () => Promise.resolve(GOOD)], { slow: [30_000] }); s.caps = GOOD;
    await loadCaps(io);
    expect(s.phases).not.toContain("loading"); expect(s.phases.at(-1)).toBe("ready");
  });
  it("the copy kept on this device is shown at once, is not a fresh answer, and the line says these are the last ones", async () => {
    const { s, io } = screen([boom("server")], { cache: GOOD }); await loadCaps(io);
    expect(s.caps).toBe(GOOD); expect(s.phases[0]).toBe("ready"); expect(s.phases.at(-1)).toBe("failed"); expect(s.fresh).toBe(0);
    expect(capsNotice("failed", s.caps !== null, "server")?.key).toBe("create.caps_failed_server_kept");
  });
  it("the quiet tries are finite and the line stays when they all fail", async () => {
    const { s, io } = screen([boom("server")], { slow: [30_000, 60_000] }); await loadCaps(io);
    expect(s.calls).toBe(4 + 2); expect(s.phases.at(-1)).toBe("failed"); expect(s.problems.at(-1)).toBe("server");
  });
  it("a fresh answer another caller got meanwhile ends the line and stops the quiet tries; a failure that ends after one is not shown", async () => {
    const a = screen([boom("server")], { slow: [30_000, 60_000] });
    a.s.onWait = (ms) => { if (ms === 30_000) a.s.fresh++; };
    await loadCaps(a.io);
    expect(a.s.calls).toBe(4); expect(a.s.phases.at(-1)).toBe("ready"); expect(a.s.problems.at(-1)).toBeNull();
    const b = screen([boom("connection")]);
    b.s.onWait = (ms) => { if (ms === 12_000) b.s.fresh++; };
    await loadCaps(b.io);
    expect(b.s.phases.at(-1)).toBe("ready");
  });
  it("a load that was replaced (Try again, the page left) stops without touching the screen", async () => {
    const { s, io } = screen([boom("server")]); s.current = false;
    await loadCaps(io);
    expect(s.calls).toBe(0); expect(s.phases).toEqual(["loading"]); expect(s.problems).toEqual([]);
    const second = screen([boom("server")], { slow: [30_000] });
    second.s.onWait = (ms) => { if (ms === 5000) second.s.current = false; };
    await loadCaps(second.io);
    expect(second.s.calls).toBe(2); expect(second.s.problems).toEqual([]);
  });
});

describe("the copy kept on this device", () => {
  const mem = (): KV & { m: Map<string, string> } => { const m = new Map<string, string>(); return { m, getItem: (k) => m.get(k) ?? null, setItem: (k, v) => void m.set(k, v) }; };
  it("is one entry per account and language, and another account or language never reads it", () => {
    const st = mem(); saveCapsCache(st, "User-1", "en", '{"a":1}');
    expect(readCapsCache(st, "user-1", "en-US")).toBe('{"a":1}');
    expect(readCapsCache(st, "user-1", "es")).toBeNull(); expect(readCapsCache(st, "user-2", "en")).toBeNull();
    expect(capsCacheKey("User-1", "ES-mx")).toBe("vmk_caps|user-1|es");
  });
  it("never throws when the storage is blocked or full", () => {
    const bad: KV = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("full"); } };
    expect(readCapsCache(bad, "u", "en")).toBeNull(); expect(() => saveCapsCache(bad, "u", "en", "{}")).not.toThrow();
    expect(readCapsCache(null, "u", "en")).toBeNull();
  });
});

describe("the request", () => {
  const ok = (body: unknown = { ok: true }) => new Response(JSON.stringify(body), { status: 200 });
  const deps = (gets: Array<() => Response | Promise<Response>>, o: { refresh?: () => Promise<{ Authorization: string; userId: string | null } | null>; userId?: string | null } = {}) => {
    const seen: string[] = []; let refreshed = 0;
    return { seen, refreshed: () => refreshed, d: {
      auth: async () => ({ Authorization: "Bearer old", userId: o.userId === undefined ? "u1" : o.userId }),
      refresh: async () => { refreshed++; return o.refresh ? o.refresh() : { Authorization: "Bearer new", userId: "u1" }; },
      get: async (_u: string, a: string) => { seen.push(a); const g = gets.length > 1 ? gets.shift()! : gets[0]; return g(); },
      parse: (b: any) => (b?.ok ? ({ id: "parsed", fromServer: true } as C) : null),
    } };
  };
  const problem = async (d: ReturnType<typeof deps>["d"]) => { try { await requestCaps(d); return null; } catch (e) { return classifyCaps(e); } };

  it("a good answer comes back with its raw body and the account", async () => {
    const x = deps([() => ok()]);
    expect(await requestCaps(x.d)).toEqual({ caps: { id: "parsed", fromServer: true }, body: '{"ok":true}', userId: "u1" });
  });
  it("a 401 refreshes the token ONCE and asks again with the new one", async () => {
    const x = deps([() => new Response("", { status: 401 }), () => ok()]);
    expect((await requestCaps(x.d)).caps.id).toBe("parsed");
    expect(x.refreshed()).toBe(1); expect(x.seen).toEqual(["Bearer old", "Bearer new"]);
  });
  it("a token still refused after the one refresh is a sign-in problem (not a server or connection one)", async () => {
    const x = deps([() => new Response("", { status: 401 })]);
    expect(await problem(x.d)).toBe("signin"); expect(x.refreshed()).toBe(1); expect(x.seen.length).toBe(2);
  });
  it("a session that cannot be renewed is sign-in; a sign-in server that cannot be reached is a connection problem", async () => {
    expect(await problem(deps([() => new Response("", { status: 401 })], { refresh: async () => null }).d)).toBe("signin");
    expect(await problem(deps([() => new Response("", { status: 401 })], { refresh: async () => { throw new TypeError("offline"); } }).d)).toBe("connection");
    expect(await problem(deps([() => ok()], { userId: null }).d)).toBe("signin");
  });
  it("a bad gateway, 429, 404 and a 200 that is not the options are server problems", async () => {
    for (const status of [502, 500, 503, 429, 404]) expect(await problem(deps([() => new Response('{"message":"Internal server error"}', { status })]).d), String(status)).toBe("server");
    expect(await problem(deps([() => new Response("<html>nope</html>", { status: 200 })]).d)).toBe("server");
    expect(await problem(deps([() => ok({ nope: 1 })]).d)).toBe("server");
  });
  it("no network (the fetch itself failed, or the body never arrived) is a connection problem", async () => {
    expect(await problem(deps([() => { throw new TypeError("Failed to fetch"); }]).d)).toBe("connection");
    expect(await problem(deps([() => ({ status: 200, ok: true, text: () => Promise.reject(new TypeError("dropped")) }) as unknown as Response]).d)).toBe("connection");
  });
});
