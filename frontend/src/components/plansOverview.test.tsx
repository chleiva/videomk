import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { PlansOverview, PlansView, buyState, freeLine } from "./PlansPage";
import type { ViewProps } from "./PlansPage";
import { parsePlanView } from "../lib/pay";
import { translate } from "../lib/i18n";

// R443: the plans page while nothing can be bought on the web. Free, Pro and Max with the numbers the SERVER sends (credits already in the ledger unit), and one honest sentence about where a plan can be bought.
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const mk = (scale: number) => [
  { id: "free", name: "Free", limits: { credits_per_month: 0, max_seconds: 60, resolutions: ["720p", "1080p"] } },
  { id: "pro", name: "Pro", limits: { credits_per_month: 30 * scale, max_seconds: 300, resolutions: ["720p", "1080p"] }, price_usd: { monthly: 20, yearly: 200 }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", limits: { credits_per_month: 200 * scale, max_seconds: 720, resolutions: ["720p", "1080p", "2160p"] }, price_usd: { monthly: 100, yearly: 1000 }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const view = (purchases: object, scale = 10, plan: object = { id: "free", name: "Free", state: "active" }) => parsePlanView({ purchases, plan, plans: mk(scale) });
const off = { web: false, apple: false, google: false };
const page = (v = view(off), t = en, locale = "en", free = freeLine(30)) => html(<PlansOverview t={t} locale={locale} view={v} free={free} />);

describe("the plans overview", () => {
  it("nothing on sale anywhere: Free, Pro and Max with real numbers and the plain 'opening soon' state, no checkout and no notify button", () => {
    const m = page();
    expect(m).toContain('data-plan="free"'); expect(m).toContain('data-plan="pro"'); expect(m).toContain('data-plan="max"');
    expect(m).toContain("$20.00 a month"); expect(m).toContain("$100.00 a month"); expect(m).toContain("$0.00 a month");   // Free is said as a price too
    expect(m).toContain("300 credits a month"); expect(m).toContain("2000 credits a month");   // 30 and 200 at the server's ledger scale 10: never typed here
    expect(m).toContain("30 free credits a week"); expect(m).toContain("Videos up to 5 min"); expect(m).toContain("Videos up to 12 min"); expect(m).toContain("Up to 2160p");
    expect(m).toContain("Plans will be available in the app when it launches"); expect(m).toContain("Nothing is on sale yet, so nothing can be charged.");
    expect(m).toContain('data-state="soon"'); expect(count(m, /In the app, when it launches/g)).toBe(2);
    expect(m).toContain("Free videos will be made in the VideoMK app, coming soon.");
    expect(m).not.toMatch(/<form|<input|<button|Continue to payment|checkbox|notify|Notify|get notified/i);
  });
  it("credits follow the server's scale (scale 1: 30 and 200), never a copy of ours", () => {
    const m = page(view(off, 1));
    expect(m).toContain("30 credits a month"); expect(m).toContain("200 credits a month"); expect(m).not.toContain("300 credits");
  });
  it("the Free line is the wallet's own count when it has one, else the generated facts", () => {
    expect(freeLine(4)).toEqual({ n: 4, cadence: "week" });
    expect(freeLine(null).n).toBeGreaterThan(0); expect(freeLine(0).cadence).toBe("week");
    expect(freeLine(null, { free: { recurring_credits: 2, cadence: "daily" } } as any)).toEqual({ n: 2, cadence: "day" });
    expect(page(view(off), en, "en", { n: 2, cadence: "day" })).toContain("2 free credits a day");
  });
  it("stores can sell but the web cannot: paid plans are bought in the app", () => {
    const v = view({ web: false, apple: true, google: false });
    expect(buyState(v)).toBe("app");
    const m = page(v);
    expect(m).toContain("Paid plans are bought in the VideoMK app, not on the web."); expect(m).toContain("In the VideoMK app"); expect(m).not.toContain("when it launches");
  });
  it("the current plan is marked", () => {
    expect(page(view(off, 10, { id: "free", name: "Free", state: "active" }))).toMatch(/data-plan="free"[^>]*><div class="plan-card-head"><h2 class="h3">Free<\/h2><span class="plan-chip">Your plan<\/span>/);
  });
  it("Spanish", () => {
    const m = page(view(off), es, "es", freeLine(30));
    expect(m).toContain("Los planes estarán disponibles en la app cuando se lance"); expect(m).toContain("30 créditos gratis a la semana"); expect(m).toContain("300 créditos") ; expect(m).toContain("En la app, cuando se lance"); expect(m).toMatch(/0,00\s*US\$ al mes/);
  });
  it("with the web switch ON the page is the checkout page and says so in one line", () => {
    const v = view({ web: true, api_base: "https://pay.example.com" });
    expect(buyState(v)).toBe("web");
    const props: ViewProps = { t: en, locale: "en", view: v, options: null, yearly: false, selected: "pro", ticked: [false, false], busy: "", error: null, confirming: false, withdrawn: null,
      onYearly() {}, onSelect() {}, onTick() {}, onCheckout() {}, onPortal() {}, onWithdrawAsk() {}, onWithdrawYes() {}, onWithdrawNo() {} };
    const m = html(<PlansView {...props} />);
    expect(m).toContain("You can subscribe here on the web."); expect(m).toContain("$20.00 a month");
  });
});

describe("the plan view carries the whole catalogue and where plans can be bought", () => {
  it("catalogue of all three, even when nothing can be bought; channels from the server", () => {
    const v = view({ web: false, apple: false, google: true });
    expect(v.catalog.map((c) => c.id)).toEqual(["free", "pro", "max"]);
    expect(v.catalog[1]).toMatchObject({ creditsPerMonth: 300, maxSeconds: 300, maxResolution: "1080p", priceMonth: 20, priceYear: 200 });
    expect(v.catalog[2].maxResolution).toBe("2160p");
    expect(v.options).toEqual([]);   // no web checkout option while the switch is off
    expect(v.channels).toEqual({ web: false, apple: false, google: true });
  });
  it("a server without plans: nothing invented", () => {
    expect(parsePlanView({}).catalog).toEqual([]); expect(parsePlanView(null).channels).toEqual({ web: false, apple: false, google: false });
  });
});

function count(s: string, re: RegExp) { return (s.match(re) ?? []).length; }
