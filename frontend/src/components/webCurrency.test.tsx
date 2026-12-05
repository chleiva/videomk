import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { PlansOverview, PlansView, freeLine } from "./PlansPage";
import type { ViewProps } from "./PlansPage";
import { checkoutBody, currenciesOf, currencyForRegion, effectiveCurrency, parsePlanView, parsePrices, priceIn, regionOf, startCurrency } from "../lib/pay";
import { translate } from "../lib/i18n";

// R555: real prices in the visitor's currency, from the server's catalogue; whole amounts without ".00"; nothing invented here.
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const plans = [
  { id: "free", name: "Free", limits: { credits_per_month: 0, max_seconds: 60, resolutions: ["720p"] } },
  { id: "pro", name: "Pro", limits: { credits_per_month: 300 }, price_usd: { monthly: 20, yearly: 200 }, prices: { monthly: { usd: 2000, gbp: 1849 }, yearly: { usd: 20000 } }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", limits: { credits_per_month: 2000 }, price_usd: { monthly: 100, yearly: 1000 }, prices: { monthly: { usd: 10000, gbp: 9199 }, yearly: { usd: 100000 } }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const off = { web: false, apple: false, google: false };
const view = (purchases: object = off) => parsePlanView({ purchases, plan: { id: "free", name: "Free", state: "active" }, plans });

describe("currencies", () => {
  it("parses the server's amounts, keeps USD as the base and drops anything that is not whole minor units", () => {
    expect(parsePrices(plans[1])).toEqual({ month: { usd: 2000, gbp: 1849 }, year: { usd: 20000 } });
    expect(parsePrices({ price_usd: { monthly: 20 }, prices: { monthly: { gbp: 18.49, eur: -1, jpy5: 3, xx: "y" } } }).month).toEqual({ usd: 2000 });
    expect(parsePrices({}).month).toEqual({});
  });
  it("the region of the browser decides the starting currency, only among currencies the catalogue offers", () => {
    expect(regionOf(["en-GB", "en"])).toBe("GB"); expect(regionOf(["en", "es"])).toBeNull(); expect(regionOf(["de-DE"])).toBe("DE");
    expect([currencyForRegion("GB"), currencyForRegion("fr"), currencyForRegion("US"), currencyForRegion(null)]).toEqual(["gbp", "eur", "usd", "usd"]);
    expect(startCurrency(["usd", "gbp"], ["en-GB"])).toBe("gbp");
    expect(startCurrency(["usd", "gbp"], ["de-DE"])).toBe("usd");   // no EUR amounts configured: dollars
    expect(startCurrency(["usd"], ["en-GB"])).toBe("usd");
    expect(startCurrency(["usd", "gbp"], ["en-US"], "gbp")).toBe("gbp");   // a choice made on the page wins
  });
  it("a plan with no amount in the chosen currency is shown, and bought, in USD", () => {
    const p = parsePrices(plans[1]);
    expect(priceIn(p.month, "gbp", "en")).toBe("£18.49"); expect(priceIn(p.year, "gbp", "en")).toBe("$200");
    expect(effectiveCurrency(p.month, "gbp")).toBe("gbp"); expect(effectiveCurrency(p.year, "gbp")).toBe("usd"); expect(priceIn({}, "gbp", "en")).toBeNull();
    expect(currenciesOf([p.month, p.year])).toEqual(["usd", "gbp"]);
  });
  it("the checkout body carries the currency only when it is not the USD base", () => {
    const c = { version: "v1", boxes: ["a", "b"], refundPolicy: "" };
    expect(checkoutBody("pro_monthly", c, [true, true], "gbp")).toEqual({ sku: "pro_monthly", consent: { version: "v1", boxes: [true, true] }, currency: "gbp" });
    expect(checkoutBody("pro_monthly", c, [true, true], "usd")).toEqual({ sku: "pro_monthly", consent: { version: "v1", boxes: [true, true] } });
    expect(checkoutBody("pro_monthly", c, [true, false], "gbp")).toBeNull();
  });
});

describe("the plans pages in pounds", () => {
  const page = (cur: string, v = view()) => html(<PlansOverview t={en} locale="en" view={v} free={freeLine(30)} currency={cur} />);
  it("the overview: £0, £18.49, £91.99 in GBP, $0, $20, $100 in USD, and a switcher because two currencies are sold", () => {
    const g = page("gbp");
    expect(g).toContain("£0 a month"); expect(g).toContain("£18.49 a month"); expect(g).toContain("£91.99 a month"); expect(g).toContain('data-testid="currency-switch"');
    const u = page("usd");
    expect(u).toContain("$0 a month"); expect(u).toContain("$20 a month"); expect(u).toContain("$100 a month"); expect(u).not.toMatch(/\.00/);
  });
  it("USD only: no switcher", () => {
    const only = parsePlanView({ purchases: off, plan: { id: "free", name: "Free", state: "active" }, plans: plans.map((p) => ({ ...p, prices: undefined })) });
    expect(page("usd", only)).not.toContain("currency-switch");
  });
  it("the Free line says 'coming soon' only when no store is live and no channel sells; a selling channel makes it the plain line", () => {
    expect(page("usd")).toContain("Free videos will be made in the VideoMK app, coming soon.");
    const m = page("usd", view({ web: false, apple: false, google: true }));
    expect(m).toContain("Free videos are made in the VideoMK app."); expect(m).not.toContain("coming soon"); expect(m).toContain("Paid plans are bought in the VideoMK app, not on the web.");
  });
  it("the buying page lists the plans in the chosen currency and the switcher is there", () => {
    const v = parsePlanView({ purchases: { web: true, api_base: "https://pay.example.com" }, plan: { id: "free", name: "Free", state: "active" }, plans });
    const props: ViewProps = { t: en, locale: "en", view: v, options: null, yearly: false, selected: "pro", ticked: [false, false], busy: "", error: null, confirming: false, withdrawn: null, currency: "gbp",
      onYearly() {}, onSelect() {}, onTick() {}, onCheckout() {}, onPortal() {}, onWithdrawAsk() {}, onWithdrawYes() {}, onWithdrawNo() {}, onCurrency() {} };
    const m = html(<PlansView {...props} />);
    expect(m).toContain("£18.49 a month"); expect(m).toContain("£91.99 a month"); expect(m).toContain('data-testid="currency-switch"');
    expect(html(<PlansView {...props} yearly />)).toContain("$200 a year");   // no GBP yearly amount configured: dollars, never an invented one
  });
});
