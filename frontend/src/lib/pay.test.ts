import { describe, expect, it } from "vitest";
import { NO_VIEW, checkoutBody, cleanBase, confirmWithdraw, getOptions, getPlanView, isStripeUrl, money, openPortal, parseOptions, parsePlanView, planReady, price, quoteWithdraw, returnState, skuFor, startCheckout, stateLine } from "./pay";
import type { Deps } from "./pay";

const BASE = "https://pay.example.com";
const PLANS = [
  { id: "free", name: "Free", limits: { credits_per_month: 0 } },
  { id: "pro", name: "Pro", limits: { credits_per_month: 300, max_seconds: 300 }, price_usd: { monthly: 14.99, yearly: 149.99 }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", limits: { credits_per_month: 2000, max_seconds: 720 }, price_usd: { monthly: 100.00, yearly: 1000.00 }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const ON = { purchases: { apple: false, google: false, web: true, api_base: BASE }, plan: { id: "free", name: "Free", state: "active" }, plans: PLANS };

describe("the plan view: nothing new unless the server says the web may buy", () => {
  it("garbage, an empty answer and a server without the switch all mean no", () => {
    for (const b of [undefined, null, "x", 3, {}, { plans: PLANS }, { purchases: { web: false, api_base: BASE }, plans: PLANS }, { purchases: { web: true }, plans: PLANS }]) {
      const v = parsePlanView(b);
      expect(v.webOn).toBe(false); expect(v.options).toEqual([]);
    }
    expect(parsePlanView(null)).toEqual(NO_VIEW);
  });
  it("an address that is not https is never used", () => {
    expect(parsePlanView({ ...ON, purchases: { web: true, api_base: "http://pay.example.com" } }).webOn).toBe(false);
    expect(parsePlanView({ ...ON, purchases: { web: true, api_base: "javascript:alert(1)" } }).webOn).toBe(false);
    expect(cleanBase("https://a.example/x/")).toBe("https://a.example/x"); expect(cleanBase("https://has space.example")).toBeNull(); expect(cleanBase("")).toBeNull();
  });
  it("on: the paid plans with their credits, prices and web products, never Free", () => {
    const v = parsePlanView(ON);
    expect(v.webOn).toBe(true); expect(v.apiBase).toBe(BASE);
    expect(v.options.map((o) => o.id)).toEqual(["pro", "max"]);
    expect(v.options[0]).toMatchObject({ name: "Pro", creditsPerMonth: 300, priceMonth: 14.99, priceYear: 149.99, skuMonth: "pro_monthly", skuYear: "pro_yearly" });
    expect(skuFor(v.options[1], true)).toBe("max_yearly"); expect(skuFor(v.options[1], false)).toBe("max_monthly"); expect(skuFor(undefined, true)).toBeNull();
    expect(v.current).toMatchObject({ id: "free", state: "active" });
  });
  it("a plan without web products is not offered", () => {
    expect(parsePlanView({ ...ON, plans: [{ id: "pro", name: "Pro", limits: {}, products: { apple: {} } }] }).options).toEqual([]);
  });
});

describe("only Stripe's own pages are ever followed", () => {
  it("accepts checkout and portal hosts over https and nothing else", () => {
    for (const u of ["https://checkout.stripe.com/c/pay/cs_test_1", "https://billing.stripe.com/p/session/x", "https://stripe.com/x"]) expect(isStripeUrl(u)).toBe(true);
    for (const u of ["http://checkout.stripe.com/x", "https://checkout.stripe.com.evil.example/x", "https://evilstripe.com/x", "javascript:alert(1)", "data:text/html,x", "", null, undefined, 5, "https://evil.example/https://stripe.com"]) expect(isStripeUrl(u)).toBe(false);
  });
});

describe("the consent: both boxes, the current text, nothing pre-ticked", () => {
  const consent = { version: "v1", boxes: ["a", "b"], refundPolicy: "p" };
  it("needs both boxes ticked and sends the version", () => {
    expect(checkoutBody("pro_monthly", consent, [false, false])).toBeNull();
    expect(checkoutBody("pro_monthly", consent, [true, false])).toBeNull();
    expect(checkoutBody("pro_monthly", consent, [true])).toBeNull();
    expect(checkoutBody("pro_monthly", null, [true, true])).toBeNull();
    expect(checkoutBody("pro_monthly", consent, [true, true])).toEqual({ sku: "pro_monthly", consent: { version: "v1", boxes: [true, true] } });
  });
  it("parses the options of the server: live, two boxes, the withdrawal", () => {
    const o = parseOptions({ live: true, consent: { version: "v1", boxes: ["a", "b"], refund_policy: "text" }, managed_by: "web", can_manage: true, withdraw: { eligible: true, until: "2027-01-29T08:00:00Z", refund_minor: 1499, currency: "usd", reason: null } });
    expect(o).toMatchObject({ consent: { version: "v1", boxes: ["a", "b"], refundPolicy: "text" }, managedBy: "web", canManage: true, withdraw: { eligible: true, refundMinor: 1499, currency: "usd" } });
    expect(parseOptions({ live: false })).toBeNull(); expect(parseOptions(null)).toBeNull();
    expect(parseOptions({ live: true, consent: { version: "v1", boxes: ["only one"] } })!.consent).toBeNull();   // a half consent is no consent: the button stays off
  });
});

describe("words and numbers", () => {
  it("money comes from minor units in the person's language", () => {
    expect(money(1499, "usd", "en")).toBe("$14.99"); expect(money(1499, "usd", "es")).toMatch(/14,99/); expect(money(0, null, "en")).toBe("$0"); expect(money(2000, "usd", "en")).toBe("$20"); expect(money(1849, "gbp", "en")).toBe("£18.49"); expect(money(9199, "gbp", "en")).toBe("£91.99");
    expect(price(149.99, "en")).toBe("$149.99"); expect(price(20, "en")).toBe("$20"); expect(price(null, "en")).toBeNull();
  });
  it("says where the plan is", () => {
    const cur = (o: object) => ({ id: "pro", name: "Pro", state: "active", managedBy: "web", renews: true, periodEnd: null, interval: "month", ...o });
    expect(stateLine(null)).toBe("free"); expect(stateLine(cur({ id: "free", managedBy: null }))).toBe("free");
    expect(stateLine(cur({}))).toBe("active_renews"); expect(stateLine(cur({ renews: false }))).toBe("active_ends"); expect(stateLine(cur({ state: "grace" }))).toBe("grace");
    expect(stateLine(cur({ managedBy: "google" }))).toBe("elsewhere"); expect(stateLine(cur({ id: "free", state: "hold", managedBy: null }))).toBe("hold"); expect(stateLine(cur({ id: "free", state: "refunded" }))).toBe("ended");
  });
  it("reads the return address and knows when the plan has arrived", () => {
    expect(returnState("?result=success&session_id=cs_1")).toBe("success"); expect(returnState("?result=cancel")).toBe("cancel"); expect(returnState("?result=x")).toBe("none"); expect(returnState("")).toBe("none");
    expect(planReady(parsePlanView(ON))).toBe(false);
    expect(planReady(parsePlanView({ ...ON, plan: { id: "pro", name: "Pro", state: "active" } }))).toBe(true);
    expect(planReady(parsePlanView({ ...ON, plan: { id: "pro", name: "Pro", state: "expired" } }))).toBe(false);
  });
});

function deps(answer: (url: string, init?: RequestInit) => { status: number; body?: unknown } | Error, userId: string | null = "u1"): { d: Deps; calls: { url: string; init?: RequestInit }[] } {
  const calls: { url: string; init?: RequestInit }[] = [];
  return { calls, d: { auth: async () => ({ Authorization: "Bearer tok", userId }), headers: () => ({ "X-Locale": "es" }),
    fetch: async (url, init) => { calls.push({ url, init }); const a = answer(url, init); if (a instanceof Error) throw a; return new Response(a.body === undefined ? null : JSON.stringify(a.body), { status: a.status }); } } };
}

describe("the calls to the pay API", () => {
  it("the plan view reads GET .../plan with the token and the language", async () => {
    const { d, calls } = deps(() => ({ status: 200, body: ON }));
    expect((await getPlanView(d)).webOn).toBe(true);
    expect(calls[0].url).toMatch(/\/users\/u1\/plan$/); expect((calls[0].init!.headers as any).Authorization).toBe("Bearer tok");
    expect(await getPlanView(deps(() => ({ status: 500 })).d)).toEqual(NO_VIEW); expect(await getPlanView(deps(() => new TypeError("x")).d)).toEqual(NO_VIEW); expect(await getPlanView(deps(() => ({ status: 200 }), null).d)).toEqual(NO_VIEW);
  });
  it("checkout posts the sku and the consent and returns only a Stripe url", async () => {
    const { d, calls } = deps(() => ({ status: 200, body: { url: "https://checkout.stripe.com/c/pay/cs_1" } }));
    const r = await startCheckout(BASE, { sku: "pro_monthly", consent: { version: "v1", boxes: [true, true] } }, d);
    expect(r).toEqual({ ok: true, data: "https://checkout.stripe.com/c/pay/cs_1" });
    expect(calls[0].url).toBe(`${BASE}/users/u1/purchases/web/checkout`); expect(calls[0].init!.method).toBe("POST"); expect(JSON.parse(calls[0].init!.body as string)).toEqual({ sku: "pro_monthly", consent: { version: "v1", boxes: [true, true] } });
    const evil = await startCheckout(BASE, { sku: "pro_monthly", consent: {} }, deps(() => ({ status: 200, body: { url: "https://evil.example/pay" } })).d);
    expect(evil).toMatchObject({ ok: false, code: "bad_answer" });
  });
  it("a refusal keeps the server's code, its words and who manages the plan", async () => {
    const r = await startCheckout(BASE, { sku: "x", consent: {} }, deps(() => ({ status: 409, body: { code: "plan_managed_elsewhere", message: "Your plan was bought outside this app.", managed_by: "google" } })).d);
    expect(r).toEqual({ ok: false, status: 409, code: "plan_managed_elsewhere", message: "Your plan was bought outside this app.", managedBy: "google" });
    expect(await openPortal(BASE, deps(() => ({ status: 501, body: { code: "purchases_unavailable" } })).d)).toMatchObject({ ok: false, status: 501, code: "purchases_unavailable" });
    expect(await openPortal(BASE, deps(() => new TypeError("net")).d)).toMatchObject({ ok: false, code: "network" });
    expect(await openPortal(BASE, deps(() => ({ status: 200, body: {} }), null).d)).toMatchObject({ ok: false, code: "signin" });
    expect(await openPortal("http://insecure.example", deps(() => ({ status: 200, body: {} })).d)).toMatchObject({ ok: false, code: "no_api" });
  });
  it("options, the withdrawal quote and the confirmed withdrawal", async () => {
    const o = await getOptions(BASE, deps(() => ({ status: 200, body: { live: true, consent: { version: "v1", boxes: ["a", "b"], refund_policy: "p" }, withdraw: { eligible: false, reason: "no_web_plan" } } })).d);
    expect(o.ok && o.data.consent?.version).toBe("v1");
    const { d, calls } = deps((url, init) => ({ status: 200, body: JSON.parse(init!.body as string).confirm ? { refunded_minor: 1000, currency: "usd" } : { eligible: true, refund_minor: 1000, currency: "usd", until: "2027-02-01T00:00:00Z" } }));
    const q = await quoteWithdraw(BASE, d);
    expect(q.ok && q.data).toMatchObject({ eligible: true, refundMinor: 1000 });
    const c = await confirmWithdraw(BASE, d);
    expect(c).toEqual({ ok: true, data: { refundedMinor: 1000, currency: "usd" } });
    expect(calls.map((x) => JSON.parse(x.init!.body as string).confirm)).toEqual([false, true]);
  });
});
