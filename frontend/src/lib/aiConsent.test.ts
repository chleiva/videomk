import { describe, expect, it } from "vitest";
import { ConsentController, agreedDate, consentResult, failureKeyFor, giveBody, isConsentRefusal, parseConsentStatus, providerNames, shownProviders } from "./aiConsent";
import type { AiConsentStatus, ConsentApi, ConsentLocal, ConsentResult } from "./aiConsent";
import { localConsent } from "./aiConsentApi";
import { EN as en, ES as es } from "../i18n/catalog";
import { translate } from "./i18n";

const AT = "2026-11-30T09:15:00Z";
const status = (o: Partial<AiConsentStatus> = {}): AiConsentStatus => ({ required: true, version: 1, consented: false, consentedAt: null, providers: [], privacyUrl: null, ...o });
const ok = (o: Partial<AiConsentStatus> = {}): ConsentResult => ({ kind: "ok", status: status(o) });
const t = (k: string, v?: Record<string, string | number>) => (v ? `${k}:${JSON.stringify(v)}` : k);

/** A fake server: it answers from a queue per call and counts what it was asked. */
function fake(answers: { status?: ConsentResult[]; give?: ConsentResult[]; withdraw?: ConsentResult[] } = {}) {
  const calls = { status: 0, give: [] as number[], withdraw: 0 };
  const q = { status: [...(answers.status ?? [])], give: [...(answers.give ?? [])], withdraw: [...(answers.withdraw ?? [])] };
  const next = (list: ConsentResult[], dflt: ConsentResult) => list.length > 1 ? list.shift()! : list[0] ?? dflt;
  const api: ConsentApi = {
    status: async () => { calls.status++; return next(q.status, { kind: "failed" }); },
    give: async (v) => { calls.give.push(v); return next(q.give, { kind: "failed" }); },
    withdraw: async () => { calls.withdraw++; return next(q.withdraw, { kind: "failed" }); },
  };
  return { api, calls };
}
function memory(): ConsentLocal & { data: Set<string> } {
  const data = new Set<string>();
  return { data, agreed: (u) => !!u && data.has(u), record: (u) => { if (u) data.add(u); }, forget: (u) => { if (u) data.delete(u); } };
}
const make = (api: ConsentApi, local = memory(), host = true) => {
  const c = new ConsentController(api, () => "user-1", local);
  if (host) c.attachHost();
  return { c, local };
};
const tick = () => new Promise((r) => setTimeout(r, 0));

describe("parseConsentStatus", () => {
  const raw = { required: true, version: 2, consented: true, consent: { version: 2, at: AT, platform: "ios" }, providers: [{ id: "aws", name: "Amazon Web Services", what: "Writes." }, { id: "x" }, null], privacy_url: "https://videomk.com/privacy" };
  it("reads the server block and drops providers without a name or a line", () => {
    expect(parseConsentStatus(raw)).toEqual({ required: true, version: 2, consented: true, consentedAt: AT, providers: [{ id: "aws", name: "Amazon Web Services", what: "Writes." }], privacyUrl: "https://videomk.com/privacy" });
  });
  it("is lenient: no version or no consented flag is 'not known'; the date only counts when agreed; the privacy link must be https", () => {
    expect(parseConsentStatus(null)).toBeNull();
    expect(parseConsentStatus({ consented: true })).toBeNull();
    expect(parseConsentStatus({ version: 1 })).toBeNull();
    expect(parseConsentStatus({ version: 0, consented: false })).toBeNull();
    expect(parseConsentStatus({ ...raw, consented: false })?.consentedAt).toBeNull();
    expect(parseConsentStatus({ ...raw, privacy_url: "http://x.test" })?.privacyUrl).toBeNull();
    expect(parseConsentStatus({ version: 1, consented: false })).toMatchObject({ required: false, providers: [] });
  });
});

describe("the answers of the server", () => {
  const body = { version: 1, consented: false };
  it("200 is the status; an unreadable 200 is a failure", () => {
    expect(consentResult(200, body)).toEqual({ kind: "ok", status: status({ required: false }) });
    expect(consentResult(200, { nope: 1 })).toEqual({ kind: "failed" });
  });
  it("401 and a plain 403 are the session; 409 ai_consent_version is a new text; a server without the route is 'unsupported' (404, 405, 403 Missing Authentication Token)", () => {
    expect(consentResult(401, {})).toEqual({ kind: "unauthorized" });
    expect(consentResult(403, { message: "Forbidden" })).toEqual({ kind: "unauthorized" });
    expect(consentResult(409, { code: "ai_consent_version", version: 2 })).toEqual({ kind: "version_changed" });
    expect(consentResult(409, { code: "other" })).toEqual({ kind: "failed" });
    expect(consentResult(404, null)).toEqual({ kind: "unsupported" });
    expect(consentResult(405, null)).toEqual({ kind: "unsupported" });
    expect(consentResult(403, { message: "Missing Authentication Token" })).toEqual({ kind: "unsupported" });
    expect(consentResult(500, null)).toEqual({ kind: "failed" });
  });
  it("PUT sends the version the sheet showed and platform web, nothing else", () => {
    expect(giveBody(3)).toEqual({ version: 3, platform: "web" });
  });
  it("a 403 ai_consent_required is the consent refusal, and only that one", () => {
    expect(isConsentRefusal(403, { code: "ai_consent_required", message: "x", version: 1 })).toBe(true);
    expect(isConsentRefusal(403, { code: "plan_length" })).toBe(false);
    expect(isConsentRefusal(401, { code: "ai_consent_required" })).toBe(false);
    expect(isConsentRefusal(403, null)).toBe(false);
  });
});

describe("first use", () => {
  it("not agreed yet: the sheet opens, Agree saves the version shown and answers true", async () => {
    const f = fake({ status: [ok()], give: [ok({ consented: true, consentedAt: AT })] });
    const { c } = make(f.api);
    const asked = c.request();
    await tick();
    expect(c.snapshot().asking).toBe(true);
    expect(await c.agree()).toBe(true);
    c.decide(true);
    expect(await asked).toBe(true);
    expect(f.calls.give).toEqual([1]);
    expect(c.isGranted).toBe(true);
    expect(c.snapshot().asking).toBe(false);
    expect(await c.request()).toBe(true);   // never again
  });
  it("already agreed (the capabilities block): nothing is asked and nothing is called", async () => {
    const f = fake();
    const { c } = make(f.api);
    c.adoptIfUnknown(status({ consented: true, consentedAt: AT }));
    expect(await c.request()).toBe(true);
    expect(f.calls.status).toBe(0);
    expect(c.snapshot().asking).toBe(false);
  });
  it("the server switch off with no record: the apps still ask once (required false changes nothing here)", async () => {
    const f = fake({ status: [ok({ required: false })] });
    const { c } = make(f.api);
    const asked = c.request();
    await tick();
    expect(c.snapshot().asking).toBe(true);
    c.decide(false);
    expect(await asked).toBe(false);
  });
  it("a later capabilities answer never overwrites what a call said last", async () => {
    const f = fake({ status: [ok({ version: 4 })] });
    const { c } = make(f.api);
    await c.refresh();
    c.adoptIfUnknown(status({ version: 1, consented: true }));
    expect(c.version).toBe(4);
    expect(c.isGranted).toBe(false);
  });
  it("two askers at once share one sheet and one answer", async () => {
    const { c } = make(fake({ status: [ok()] }).api);
    const a = c.request(), b = c.request();
    await tick();
    c.decide(false);
    expect([await a, await b]).toEqual([false, false]);
  });
  it("with no sheet on the page nothing can answer: 'not now' at once, nothing sent", async () => {
    const f = fake({ status: [ok()] });
    const { c } = make(f.api, memory(), false);
    expect(await c.request()).toBe(false);
    expect(f.calls.give).toEqual([]);
    expect(c.snapshot().asking).toBe(false);
  });
  it("a sheet that goes away while asking answers 'not now'", async () => {
    const f = fake({ status: [ok()] });
    const c = new ConsentController(f.api, () => "u", memory());
    const detach = c.attachHost();
    const asked = c.request();
    await tick();
    detach();
    expect(await asked).toBe(false);
  });
});

describe("Not now", () => {
  it("sends nothing, keeps nothing, and asks again the next time", async () => {
    const f = fake({ status: [ok()] });
    const { c, local } = make(f.api);
    const first = c.request();
    await tick();
    c.decide(false);
    expect(await first).toBe(false);
    expect(f.calls.give).toEqual([]);
    expect(f.calls.withdraw).toBe(0);
    expect(local.data.size).toBe(0);
    expect(c.isGranted).toBe(false);
    const second = c.request();
    await tick();
    expect(c.snapshot().asking).toBe(true);   // asks again
    c.decide(false);
    expect(await second).toBe(false);
  });
});

describe("a save that fails keeps the sheet open with one plain line", () => {
  it("a lost connection says so and a second try works", async () => {
    const f = fake({ status: [ok()], give: [{ kind: "network" }, ok({ consented: true, consentedAt: AT })] });
    const { c } = make(f.api);
    const asked = c.request();
    await tick();
    expect(await c.agree()).toBe(false);
    expect(c.snapshot().phase).toEqual({ kind: "failed", key: "consent.ai_err_network" });
    expect(c.snapshot().asking).toBe(true);
    expect(await c.agree()).toBe(true);
    c.decide(true);
    expect(await asked).toBe(true);
    expect(c.snapshot().phase).toEqual({ kind: "idle" });
  });
  it("an expired session and a server error have their own words, never a sign-out", () => {
    expect(failureKeyFor({ kind: "unauthorized" })).toBe("api.session_expired");
    expect(failureKeyFor({ kind: "failed" })).toBe("consent.ai_err_server");
    expect(failureKeyFor({ kind: "network" })).toBe("consent.ai_err_network");
  });
  it("a second tap while saving does nothing", async () => {
    let release!: (r: ConsentResult) => void;
    const api: ConsentApi = { status: async () => ok(), give: () => new Promise((r) => { release = r; }), withdraw: async () => ok() };
    const { c } = make(api);
    void c.request();
    await tick();
    const first = c.agree();
    expect(await c.agree()).toBe(false);
    release(ok({ consented: true }));
    expect(await first).toBe(true);
  });
});

describe("the server refuses with 403 ai_consent_required", () => {
  it("what the page believed is dropped: the next action shows the sheet", async () => {
    const f = fake({ status: [ok()] });
    const { c, local } = make(f.api);
    c.adopt(status({ consented: true, consentedAt: AT }));
    local.record("user-1");
    expect(c.isGranted).toBe(true);
    c.serverRefused();
    expect(c.isGranted).toBe(false);
    expect(local.data.size).toBe(0);
    const asked = c.request();
    await tick();
    expect(c.snapshot().asking).toBe(true);
    c.decide(false);
    expect(await asked).toBe(false);
  });
});

describe("a new text version (409 ai_consent_version)", () => {
  it("reads the new version, says the text changed, and the next Agree sends the new version", async () => {
    const f = fake({ status: [ok({ version: 1 }), ok({ version: 2 })], give: [{ kind: "version_changed" }, ok({ version: 2, consented: true, consentedAt: AT })] });
    const { c } = make(f.api);
    const asked = c.request();
    await tick();
    expect(await c.agree()).toBe(false);
    expect(f.calls.give).toEqual([1]);
    expect(c.version).toBe(2);
    expect(c.snapshot().phase).toEqual({ kind: "failed", key: "consent.ai_err_changed" });
    expect(await c.agree()).toBe(true);
    expect(f.calls.give).toEqual([1, 2]);
    c.decide(true);
    expect(await asked).toBe(true);
  });
});

describe("withdraw", () => {
  it("the server record goes, the status says not allowed, and the next action asks again", async () => {
    const f = fake({ withdraw: [ok({ consented: false })], status: [ok()] });
    const { c } = make(f.api);
    c.adopt(status({ consented: true, consentedAt: AT }));
    expect(await c.withdraw()).toBe(true);
    expect(f.calls.withdraw).toBe(1);
    expect(c.isGranted).toBe(false);
    expect(c.snapshot().status?.consentedAt).toBeNull();
    const asked = c.request();
    await tick();
    expect(c.snapshot().asking).toBe(true);
    c.decide(false);
    await asked;
  });
  it("a failed withdraw keeps the permission and says why", async () => {
    const f = fake({ withdraw: [{ kind: "network" }] });
    const { c } = make(f.api);
    c.adopt(status({ consented: true, consentedAt: AT }));
    expect(await c.withdraw()).toBe(false);
    expect(c.isGranted).toBe(true);
    expect(c.snapshot().phase).toEqual({ kind: "failed", key: "consent.ai_err_network" });
  });
});

describe("a server without the consent route", () => {
  it("asks all the same, keeps the answer per account in this browser, and never asks that account again", async () => {
    const f = fake({ status: [{ kind: "unsupported" }], give: [{ kind: "unsupported" }] });
    const local = memory();
    const first = new ConsentController(f.api, () => "user-1", local); first.attachHost();
    const asked = first.request();
    await tick();
    expect(first.snapshot().asking).toBe(true);
    expect(await first.agree()).toBe(true);
    first.decide(true);
    expect(await asked).toBe(true);
    expect(local.data.has("user-1")).toBe(true);
    expect(first.isGranted).toBe(true);
    // a new page load: the server is asked, says it has no route, and the kept answer is read
    const again = new ConsentController(fake({ status: [{ kind: "unsupported" }] }).api, () => "user-1", local); again.attachHost();
    expect(await again.request()).toBe(true);
    expect(again.snapshot().asking).toBe(false);
    // another account on the same browser is asked
    const other = new ConsentController(fake({ status: [{ kind: "unsupported" }] }).api, () => "user-2", local); other.attachHost();
    const askedOther = other.request();
    await tick();
    expect(other.snapshot().asking).toBe(true);
    other.decide(false);
    expect(await askedOther).toBe(false);
  });
  it("withdraw forgets the kept answer", async () => {
    const f = fake({ status: [{ kind: "unsupported" }] });
    const local = memory(); local.record("user-1");
    const { c } = make(f.api, local);
    await c.refresh();
    expect(c.isGranted).toBe(true);
    expect(await c.withdraw()).toBe(true);
    expect(local.data.size).toBe(0);
    expect(c.isGranted).toBe(false);
  });
  it("a server that loses its route later (404 on withdraw) is treated the same", async () => {
    const { c, local } = make(fake({ withdraw: [{ kind: "unsupported" }] }).api);
    local.record("user-1");
    c.adopt(status({ consented: true }));
    expect(await c.withdraw()).toBe(true);
    expect(local.data.size).toBe(0);
  });
  it("a blocked browser storage never throws and just means the sheet shows next time", () => {
    // the node test environment has no localStorage: every call must be a quiet no-op
    expect(() => localConsent.record("u")).not.toThrow();
    expect(localConsent.agreed("u")).toBe(false);
    expect(() => localConsent.forget("u")).not.toThrow();
    const g = globalThis as any; const saved = Object.getOwnPropertyDescriptor(g, "localStorage");
    Object.defineProperty(g, "localStorage", { configurable: true, get() { throw new Error("blocked"); } });
    try {
      expect(() => localConsent.record("u")).not.toThrow();
      expect(localConsent.agreed("u")).toBe(false);
    } finally { if (saved) Object.defineProperty(g, "localStorage", saved); else delete g.localStorage; }
  });
});

describe("what the sheet says", () => {
  it("lists the server's providers, or the bundled copy until the server has said", () => {
    expect(shownProviders(null, t).map((p) => p.name)).toEqual(["Amazon Web Services", "OpenAI", "Tavily"]);
    expect(shownProviders(status(), t)[0].what).toBe("consent.ai_p_aws");
    expect(shownProviders(status({ providers: [{ id: "z", name: "Zed", what: "Does z." }] }), t)).toEqual([{ id: "z", name: "Zed", what: "Does z." }]);
  });
  it("names them in a sentence", () => {
    expect(providerNames([], t)).toBe("");
    expect(providerNames([{ id: "a", name: "A", what: "w" }], t)).toBe("A");
    const three = shownProviders(null, t);
    expect(providerNames(three, (k, v) => translate(k, "en", v))).toBe("Amazon Web Services, OpenAI and Tavily");
    expect(providerNames(three, (k, v) => translate(k, "es", v))).toBe("Amazon Web Services, OpenAI y Tavily");
  });
  it("writes the date of the agreement in the page's language", () => {
    expect(agreedDate(AT, "en")).toMatch(/November.*2026|2026.*November/);   // the day depends on the time zone of the machine
    expect(agreedDate(AT, "es")).toMatch(/noviembre/);
    expect(agreedDate(null, "en")).toBeNull();
    expect(agreedDate("not a date", "en")).toBeNull();
  });
  it("has every string in both languages, in the apps' words", () => {
    const keys = Object.keys(en).filter((k) => k.startsWith("consent.ai_") || k.startsWith("settings.ai_") || k.startsWith("watch.report_"));
    expect(keys.length).toBeGreaterThan(40);
    for (const k of keys) expect((es as any)[k], k).toBeTruthy();
    expect(en["consent.ai_title"]).toBe("Your content and AI");
    expect(en["consent.ai_agree"]).toBe("Agree and continue");
    expect(en["consent.ai_not_now"]).toBe("Not now");
    expect(es["consent.ai_agree"]).toBe("Aceptar y continuar");
    expect(es["consent.ai_not_now"]).toBe("Ahora no");
    expect(en["settings.ai_withdraw"]).toBe("Withdraw permission");
    expect(es["settings.ai_withdraw"]).toBe("Retirar permiso");
  });
});
