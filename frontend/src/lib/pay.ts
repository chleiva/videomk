// Buying on the web (R279, docs/PAYMENTS_SLICE1_2026-11-30.md): Stripe Checkout and the Customer Portal through the pay stack's API. Everything here is DARK until the server says
// `purchases.web` is true (GET .../plan): with the switch off nothing in this file runs and the web looks as it always did.
// Pure functions (tested in pay.test.ts) first; the network calls at the end. The server decides everything that matters (the plan, the price, the credits, who may buy); the page only
// shows what the server sends and sends the person's consent back. No price or amount is invented here, no secret is held here.
import { getAuthorizationHeader } from "./auth";
import { currentLocaleHeaders } from "./i18n";
import { apiGateway } from "./config";

/** Minor units per lowercase currency code ({ usd: 2000, gbp: 1849 }): what the server's catalogue says the plan costs in each currency it is sold in (R555). USD is always the base. */
export type Prices = Record<string, number>;
export interface PlanPrices { month: Prices; year: Prices }
export interface PlanOption { id: string; name: string; creditsPerMonth: number | null; maxSeconds: number | null; priceMonth: number | null; priceYear: number | null; prices: PlanPrices; skuMonth: string | null; skuYear: string | null }
export interface CurrentPlan { id: string; name: string; state: string; managedBy: string | null; renews: boolean; periodEnd: string | null; interval: string | null }
/** One plan of the server's catalogue for the comparison (R443): all three, Free included, whether or not anything can be bought. Credits are what the server sends (already in the ledger unit: `credit_scale` applied). */
export interface PlanCard { id: string; name: string; creditsPerMonth: number | null; maxSeconds: number | null; maxResolution: string | null; priceMonth: number | null; priceYear: number | null; prices: PlanPrices }
/** Where a plan can be bought right now, as the server says (`purchases` of GET .../plan): the web needs the pay address too (webOn), the stores are the apps' own. */
export interface Channels { web: boolean; apple: boolean; google: boolean }
export interface PlanView { webOn: boolean; apiBase: string | null; current: CurrentPlan | null; options: PlanOption[]; catalog: PlanCard[]; channels: Channels }
export const NO_VIEW: PlanView = { webOn: false, apiBase: null, current: null, options: [], catalog: [], channels: { web: false, apple: false, google: false } };

const text = (v: unknown, max = 200): string | null => { const s = typeof v === "string" ? v.trim() : ""; return s ? s.slice(0, max) : null; };
const num = (v: unknown): number | null => { const n = Number(v); return v !== null && v !== "" && Number.isFinite(n) && n >= 0 ? n : null; };

/** The per-currency amounts of one plan from the server (`prices`), always with the USD base from `price_usd` when the server sent only that. Bad entries are dropped: never an amount that is not a positive whole number of minor units. */
export function parsePrices(x: any): PlanPrices {
  const one = (by: any, usd: unknown): Prices => {
    const out: Prices = {};
    const base = num(usd);
    if (base !== null && base > 0) out.usd = Math.round(base * 100);
    for (const [c, v] of Object.entries(by && typeof by === "object" ? by : {})) {
      const n = Number(v);
      if (/^[a-z]{3}$/.test(c) && Number.isInteger(n) && n > 0) out[c] = n;
    }
    return out;
  };
  return { month: one(x?.prices?.monthly, x?.price_usd?.monthly), year: one(x?.prices?.yearly, x?.price_usd?.yearly) };
}

/** Only an https address is ever called or followed. */
export function cleanBase(v: unknown): string | null {
  const s = text(v, 300);
  if (!s || !/^https:\/\/[^\s/]+(\/[^\s]*)?$/.test(s)) return null;
  return s.replace(/\/+$/, "");
}

/** GET .../plan: is the web allowed to buy, where is the pay API, which plan does the person have, what is on offer. Anything missing or malformed means "no": the page then shows nothing new. */
export function parsePlanView(body: unknown): PlanView {
  const b = body as any;
  if (!b || typeof b !== "object") return NO_VIEW;
  const apiBase = cleanBase(b.purchases?.api_base);
  const webOn = b.purchases?.web === true && apiBase !== null;
  const p = b.plan && typeof b.plan === "object" ? b.plan : null;
  const id = text(p?.id, 40);
  const current: CurrentPlan | null = id ? { id, name: text(p.name, 40) ?? id, state: text(p.state, 20) ?? "active", managedBy: text(p.managed_by, 20), renews: p.renews === true, periodEnd: text(p.period_end, 40), interval: text(p.interval, 10) } : null;
  const options: PlanOption[] = (Array.isArray(b.plans) ? b.plans : []).flatMap((x: any): PlanOption[] => {
    const pid = text(x?.id, 40);
    const web = x?.products?.web;
    if (!pid || pid === "free" || !web) return [];
    return [{ id: pid, name: text(x.name, 40) ?? pid, creditsPerMonth: num(x.limits?.credits_per_month), maxSeconds: num(x.limits?.max_seconds), priceMonth: num(x.price_usd?.monthly), priceYear: num(x.price_usd?.yearly), prices: parsePrices(x), skuMonth: text(web.monthly, 40), skuYear: text(web.yearly, 40) }];
  });
  const RES = ["720p", "1080p", "2160p"];
  const catalog: PlanCard[] = (Array.isArray(b.plans) ? b.plans : []).flatMap((x: any): PlanCard[] => {
    const pid = text(x?.id, 40);
    if (!pid) return [];
    const res = (Array.isArray(x.limits?.resolutions) ? x.limits.resolutions : []).filter((r: unknown): r is string => typeof r === "string").sort((a: string, c: string) => RES.indexOf(a) - RES.indexOf(c));
    return [{ id: pid, name: text(x.name, 40) ?? pid, creditsPerMonth: num(x.limits?.credits_per_month), maxSeconds: num(x.limits?.max_seconds), maxResolution: res.length ? res[res.length - 1] : null, priceMonth: num(x.price_usd?.monthly), priceYear: num(x.price_usd?.yearly), prices: parsePrices(x) }];
  });
  const channels: Channels = { web: webOn, apple: b.purchases?.apple === true, google: b.purchases?.google === true };
  return { webOn, apiBase, current, options: webOn ? options : [], catalog, channels };
}

/** Where may the person be sent to pay or to manage? Only Stripe's own hosts, over https: a bad answer never becomes a redirect. */
export function isStripeUrl(u: unknown): u is string {
  try {
    const url = new URL(String(u));
    return url.protocol === "https:" && (url.hostname === "stripe.com" || url.hostname.endsWith(".stripe.com"));
  } catch { return false; }
}

export interface PayConsent { version: string; boxes: string[]; refundPolicy: string }
export interface Withdraw { eligible: boolean; until: string | null; refundMinor: number | null; currency: string | null; reason: string | null }
export interface PayOptions { consent: PayConsent | null; managedBy: string | null; canManage: boolean; withdraw: Withdraw }

export function parseOptions(body: unknown): PayOptions | null {
  const b = body as any;
  if (!b || typeof b !== "object" || b.live !== true) return null;
  const c = b.consent;
  const boxes = Array.isArray(c?.boxes) ? c.boxes.filter((x: unknown) => typeof x === "string" && x.trim()).map((x: string) => x.slice(0, 600)) : [];
  const consent = text(c?.version, 40) && boxes.length === 2 ? { version: text(c.version, 40) as string, boxes, refundPolicy: text(c.refund_policy, 3000) ?? "" } : null;
  const w = b.withdraw ?? {};
  return { consent, managedBy: text(b.managed_by, 20), canManage: b.can_manage === true,
    withdraw: { eligible: w.eligible === true, until: text(w.until, 40), refundMinor: num(w.refund_minor), currency: text(w.currency, 3), reason: text(w.reason, 40) } };
}

/** The body of POST .../checkout: the sku and the consent of the current text version, both boxes ticked. Null while a box is not ticked: the button stays off. */
export function checkoutBody(sku: string, consent: PayConsent | null, ticked: boolean[], currency?: string): { sku: string; consent: { version: string; boxes: boolean[] }; currency?: string } | null {
  if (!consent || ticked.length !== consent.boxes.length || !ticked.every((x) => x === true)) return null;
  return { sku, consent: { version: consent.version, boxes: ticked.map(() => true) }, ...(currency && currency !== "usd" ? { currency } : {}) };
}

export function skuFor(opt: PlanOption | undefined, yearly: boolean): string | null { return opt ? (yearly ? opt.skuYear : opt.skuMonth) : null; }

/** Money from Stripe's integer minor units (all two-decimal currencies we sell in). */
export function money(minor: number, currency: string | null, locale: string): string {
  const cur = (currency || "usd").toUpperCase();
  const whole = minor % 100 === 0;   // R555: "$20", never "$20.00"; real cents stay ("£18.49")
  try { return new Intl.NumberFormat(locale, { style: "currency", currency: cur, ...(whole ? { minimumFractionDigits: 0, maximumFractionDigits: 0 } : {}) }).format(minor / 100); } catch { return `${whole ? String(minor / 100) : (minor / 100).toFixed(2)} ${cur}`; }
}
export function price(usd: number | null, locale: string): string | null { return usd === null ? null : money(Math.round(usd * 100), "usd", locale); }

// ---------------------------------------------------------------- the visitor's currency (R555)
const EURO = new Set("AT BE HR CY EE FI FR DE GR IE IT LV LT LU MT NL PT SK SI ES".split(" "));
/** The region of the first browser language that names one ("en-GB" -> "GB"), or null. */
export function regionOf(langs: readonly string[]): string | null {
  for (const l of langs) { const m = /^[a-z]{2,3}[-_]([A-Za-z]{2})\b/.exec(String(l)); if (m) return m[1].toUpperCase(); }
  return null;
}
/** The currency a person from this region would expect (the same rule as the server's): pounds in the UK, euros in the euro area, else dollars. */
export function currencyForRegion(region: string | null): string { const r = (region || "").toUpperCase(); return r === "GB" || r === "UK" ? "gbp" : EURO.has(r) ? "eur" : "usd"; }
/** The currencies at least one of these prices is quoted in, USD first. */
export function currenciesOf(all: readonly Prices[]): string[] {
  const set = new Set<string>(["usd"]);
  for (const p of all) for (const c of Object.keys(p)) set.add(c);
  return ["usd", ...[...set].filter((c) => c !== "usd").sort()];
}
/** The currency a plan is really sold in for this choice: the chosen one when the plan has an amount in it, else the USD base. */
export function effectiveCurrency(prices: Prices, wanted: string): string { return prices[wanted] ? wanted : "usd"; }
/** "£18.49" / "$20" for a plan in the chosen currency (falls back to the USD base; null when there is no price at all). */
export function priceIn(prices: Prices, wanted: string, locale: string): string | null {
  const c = effectiveCurrency(prices, wanted);
  return prices[c] ? money(prices[c], c, locale) : null;
}
/** The starting currency: a choice made earlier on the page (none is kept in the browser), else the region of the browser's language, kept only when some plan is sold in it. */
export function startCurrency(available: readonly string[], langs: readonly string[] = typeof navigator !== "undefined" ? navigator.languages ?? [navigator.language] : [], saved: string | null = null): string {
  for (const c of [saved, currencyForRegion(regionOf(langs))]) if (c && available.includes(c)) return c;
  return "usd";
}

export type StateLine = "active_renews" | "active_ends" | "grace" | "hold" | "elsewhere" | "free" | "ended";
/** Which sentence says where the plan is (the words are in the catalogue). */
export function stateLine(cur: CurrentPlan | null): StateLine {
  if (!cur || cur.id === "free") return cur && ["hold", "expired", "refunded", "revoked"].includes(cur.state) ? (cur.state === "hold" ? "hold" : "ended") : "free";
  if (cur.managedBy && cur.managedBy !== "web") return "elsewhere";
  if (cur.state === "grace") return "grace";
  return cur.renews ? "active_renews" : "active_ends";
}

export type ReturnState = "success" | "cancel" | "none";
export function returnState(search: string): ReturnState {
  const r = new URLSearchParams(search).get("result");
  return r === "success" ? "success" : r === "cancel" ? "cancel" : "none";
}

/** Is the plan there yet? (After Checkout the webhook has to arrive first.) */
export function planReady(view: PlanView): boolean { return !!view.current && view.current.id !== "free" && ["active", "grace"].includes(view.current.state); }

// ---------------------------------------------------------------- the pay API
export type PayResult<T> = { ok: true; data: T } | { ok: false; status: number; code: string; message: string | null; managedBy: string | null };
/** What the calls need from outside: the person's token, fetch, the language headers. The real ones by default; tests pass fakes. */
export interface Deps { auth: () => Promise<{ Authorization: string; userId: string | null }>; fetch: (url: string, init?: RequestInit) => Promise<Response>; headers: () => Record<string, string> }
const real: Deps = { auth: () => getAuthorizationHeader(), fetch: (url, init) => fetch(url, init), headers: () => currentLocaleHeaders() };

async function authed(d: Deps): Promise<{ Authorization: string; userId: string } | null> {
  const { Authorization, userId } = await d.auth();
  return userId ? { Authorization, userId } : null;
}

export async function getPlanView(d: Deps = real): Promise<PlanView> {
  try {
    const a = await authed(d);
    if (!a) return NO_VIEW;
    const res = await d.fetch(apiGateway.accountPlan(a.userId), { headers: { Authorization: a.Authorization, ...d.headers() } });
    return res.ok ? parsePlanView(await res.json()) : NO_VIEW;
  } catch { return NO_VIEW; }
}

async function payCall<T>(d: Deps, apiBase: string, action: string, method: "GET" | "POST", body: unknown, parse: (b: unknown) => T | null): Promise<PayResult<T>> {
  const fail = (status: number, code = "network", message: string | null = null, managedBy: string | null = null): PayResult<T> => ({ ok: false, status, code, message, managedBy });
  const base = cleanBase(apiBase);
  if (!base) return fail(0, "no_api");
  try {
    const a = await authed(d);
    if (!a) return fail(401, "signin");
    const res = await d.fetch(`${base}/users/${encodeURIComponent(a.userId)}/purchases/web/${action}`, {
      method, headers: { Authorization: a.Authorization, ...(method === "POST" ? { "Content-Type": "application/json" } : {}), ...d.headers() }, ...(method === "POST" ? { body: JSON.stringify(body ?? {}) } : {}),
    });
    let b: any = null;
    try { b = await res.json(); } catch { /* an empty or broken answer is an error below */ }
    if (!res.ok) return fail(res.status, text(b?.code, 40) ?? "error", text(b?.message, 300), text(b?.managed_by, 20));
    const data = parse(b);
    return data === null ? fail(res.status, "bad_answer") : { ok: true, data };
  } catch { return fail(0); }
}

const url = (b: any) => (isStripeUrl(b?.url) ? (b.url as string) : null);
export const getOptions = (apiBase: string, d: Deps = real) => payCall(d, apiBase, "options", "GET", null, parseOptions);
export const startCheckout = (apiBase: string, body: { sku: string; consent: unknown }, d: Deps = real) => payCall(d, apiBase, "checkout", "POST", body, url);
export const openPortal = (apiBase: string, d: Deps = real) => payCall(d, apiBase, "portal", "POST", {}, url);
export const quoteWithdraw = (apiBase: string, d: Deps = real) => payCall(d, apiBase, "withdraw", "POST", { confirm: false }, (b: any) => parseOptions({ live: true, consent: null, withdraw: b })?.withdraw ?? null);
export const confirmWithdraw = (apiBase: string, d: Deps = real) => payCall(d, apiBase, "withdraw", "POST", { confirm: true }, (b: any) => (num(b?.refunded_minor) !== null ? { refundedMinor: num(b.refunded_minor) as number, currency: text(b.currency, 3) } : null));
