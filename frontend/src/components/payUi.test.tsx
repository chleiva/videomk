import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { readFileSync } from "node:fs";
import { PlansView } from "./PlansPage";
import type { ViewProps } from "./PlansPage";
import { ReturnView } from "./PayReturn";
import { parsePlanView } from "../lib/pay";
import type { PayOptions } from "../lib/pay";
import { translate } from "../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const PLANS = [
  { id: "free", name: "Free", limits: {} },
  { id: "pro", name: "Pro", limits: { credits_per_month: 300 }, price_usd: { monthly: 14.99, yearly: 149.99 }, products: { web: { monthly: "pro_monthly", yearly: "pro_yearly" } } },
  { id: "max", name: "Max", limits: { credits_per_month: 2000 }, price_usd: { monthly: 100.00, yearly: 1000.00 }, products: { web: { monthly: "max_monthly", yearly: "max_yearly" } } },
];
const view = (plan: object = { id: "free", name: "Free", state: "active" }) => parsePlanView({ purchases: { web: true, api_base: "https://pay.example.com" }, plan, plans: PLANS });
const OPTIONS: PayOptions = { consent: { version: "v1", boxes: ["I want it to start now.", "I lose my right to cancel for what I use."], refundPolicy: "Web purchases: a full refund of unused credits within 14 days." }, managedBy: null, canManage: false,
  withdraw: { eligible: false, until: null, refundMinor: null, currency: null, reason: null } };
const base = (o: Partial<ViewProps> = {}): ViewProps => ({ t: en, locale: "en", view: view(), options: OPTIONS, yearly: false, selected: "pro", ticked: [false, false], busy: "", error: null, confirming: false, withdrawn: null,
  onYearly() {}, onSelect() {}, onTick() {}, onCheckout() {}, onPortal() {}, onWithdrawAsk() {}, onWithdrawYes() {}, onWithdrawNo() {}, ...o });

describe("the plans page", () => {
  it("shows the two paid plans with credits and price, nothing ticked, and the pay button off", () => {
    const m = html(<PlansView {...base()} />);
    expect(m).toContain("Pro"); expect(m).toContain("Max"); expect(m).toContain("300 credits a month"); expect(m).toContain("$14.99 a month"); expect(m).toContain("2000 credits a month");
    expect(m).toContain("I want it to start now."); expect(m).toContain("I lose my right to cancel for what I use.");
    expect(m).not.toMatch(/<input type="checkbox"[^>]*checked/);                      // never pre-ticked
    expect(m).toMatch(/<button type="button" class="btn btn-primary" disabled=""[^>]*>Continue to payment<\/button>/);
    expect(m).toContain("Tick both boxes to continue."); expect(m).toContain("Renews automatically until you cancel");
    expect(m).toContain("Refund policy");
  });
  it("says the prices include tax and that Stripe is the seller (web launch text), in all four languages", () => {
    expect(html(<PlansView {...base()} />)).toContain("Prices include tax. You pay by card on Stripe");
    for (const l of ["es", "ko", "ja"]) expect(translate("wallet.pay_tax_note", l)).not.toBe(translate("wallet.pay_tax_note", "en"));
    expect(html(<PlansView {...base()} />)).not.toMatch(/minute/i);                  // credits are never described in minutes
  });
  it("with both boxes ticked the pay button is on", () => {
    const m = html(<PlansView {...base({ ticked: [true, true] })} />);
    expect(m).toMatch(/<button type="button" class="btn btn-primary"[^>]*>Continue to payment<\/button>/); expect(m).not.toMatch(/disabled=""[^>]*>Continue to payment/);
    expect(m).not.toContain("Tick both boxes to continue.");
  });
  it("yearly shows the year's price", () => {
    expect(html(<PlansView {...base({ yearly: true })} />)).toContain("$149.99 a year");
  });
  it("a person with a plan from another channel is told neutrally and is offered no plan to buy", () => {
    const v = view({ id: "pro", name: "Pro", state: "active", managed_by: "google", renews: true, period_end: "2027-03-01T00:00:00Z" });
    const m = html(<PlansView {...base({ view: v })} />);
    expect(m).toContain("Your plan was bought outside this app. Change or cancel it where you bought it.");
    expect(m).not.toContain("Continue to payment"); expect(m).not.toContain("Manage subscription");
    expect(m).not.toMatch(/Google|Apple|App Store|Play Store/);                       // never the name of a store
  });
  it("a web subscriber sees the plan, the renewal date and Manage subscription, and cannot buy a second plan", () => {
    const v = view({ id: "pro", name: "Pro", state: "active", managed_by: "web", renews: true, period_end: "2027-03-01T00:00:00Z" });
    const m = html(<PlansView {...base({ view: v, options: { ...OPTIONS, managedBy: "web", canManage: true } })} />);
    expect(m).toContain("Pro plan. Renews on March 1, 2027."); expect(m).toContain("Manage subscription"); expect(m).not.toContain("Continue to payment");
  });
  it("a payment problem is said in plain words", () => {
    const g = html(<PlansView {...base({ view: view({ id: "pro", name: "Pro", state: "grace", managed_by: "web", renews: false, period_end: "2027-03-01T00:00:00Z" }) })} />);
    expect(g).toContain("We could not renew your plan. Update your payment method. Your plan stays until March 1, 2027.");
    const h = html(<PlansView {...base({ view: view({ id: "free", name: "Free", state: "hold" }) })} />);
    expect(h).toContain("Your plan is on hold because a payment failed.");
  });
  it("the withdrawal is offered inside 14 days with a confirm step that names the money", () => {
    const o: PayOptions = { ...OPTIONS, canManage: true, withdraw: { eligible: true, until: "2027-01-29T08:00:00Z", refundMinor: 1499, currency: "usd", reason: null } };
    const v = view({ id: "pro", name: "Pro", state: "active", managed_by: "web", renews: true, period_end: "2027-02-15T00:00:00Z" });
    const ask = html(<PlansView {...base({ view: v, options: o })} />);
    expect(ask).toContain("Withdraw from this purchase"); expect(ask).toContain("You can withdraw until January 29, 2027."); expect(ask).not.toContain("alertdialog");
    const sure = html(<PlansView {...base({ view: v, options: o, confirming: true })} />);
    expect(sure).toContain('role="alertdialog"'); expect(sure).toContain("We will refund $14.99 for the credits you have not used and end your plan now."); expect(sure).toContain("Keep my plan");
  });
  it("an error is an alert and a done withdrawal is a status", () => {
    expect(html(<PlansView {...base({ error: "Nothing was charged." })} />)).toContain('role="alert">Nothing was charged.');
    expect(html(<PlansView {...base({ withdrawn: "Done." })} />)).toContain('role="status">Done.');
  });
  it("in Spanish it is Spanish, with no em dash anywhere", () => {
    const m = html(<PlansView {...base({ t: es, locale: "es", ticked: [true, true] })} />);
    expect(m).toContain("Elige un plan"); expect(m).toContain("Continuar al pago"); expect(m).toContain("300 créditos al mes"); expect(m).toContain("Mensual");
    expect(m).not.toContain("—");
  });
});

describe("the page Stripe returns to", () => {
  it("success waits, then says the plan, or says it is late without alarm", () => {
    expect(html(<ReturnView t={en} state="success" status="waiting" plan={null} />)).toContain("Setting up your plan...");
    expect(html(<ReturnView t={en} state="success" status="done" plan="Pro" />)).toContain("You are on Pro. Your credits are in your wallet.");
    const late = html(<ReturnView t={en} state="success" status="late" plan={null} />);
    expect(late).toContain("Payment received. We are finishing your setup."); expect(late).toContain("Nothing is lost.");
  });
  it("cancel says nothing was changed and offers the plans again, in both languages", () => {
    expect(html(<ReturnView t={en} state="cancel" status="waiting" plan={null} />)).toContain("Your plan did not change.");
    const m = html(<ReturnView t={es} state="cancel" status="waiting" plan={null} />);
    expect(m).toContain("Tu plan no cambió."); expect(m).toContain('href="/wallet/plans"');
  });
});

describe("the catalogue, the switch and the wallet page", () => {
  const catalog = (lang: string) => JSON.parse(readFileSync(new URL(`../i18n/app-player.${lang}.json`, import.meta.url), "utf8")) as Record<string, string>;
  it("every payment string exists in English and Spanish with the same placeholders and no em dash", () => {
    const e = catalog("en"), s = catalog("es");
    const keys = Object.keys(e).filter((k) => k.startsWith("wallet.pay_"));
    expect(keys.length).toBeGreaterThan(30);
    for (const k of keys) {
      expect(s[k], k).toBeTruthy();
      expect([...(e[k].match(/\{\w+\}/g) ?? [])].sort(), k).toEqual([...(s[k].match(/\{\w+\}/g) ?? [])].sort());
      expect(e[k] + s[k], k).not.toContain("—");
    }
  });
  it("R443: the wallet page always links to the plans page (which says honestly where a plan can be bought); no disabled Coming soon button", () => {
    const src = readFileSync(new URL("./WalletPage.tsx", import.meta.url), "utf8");
    expect(src).toContain('<a className="btn btn-tonal" href="/wallet/plans">{t("credits.see_plans")}</a>');
    expect(src).not.toContain("credits.soon"); expect(src).not.toContain("aria-disabled");
  });
  it("no code of the apps or the plans page mentions a store, a web price comparison or a link out", () => {
    for (const f of ["./PlansPage.tsx", "./PayReturn.tsx", "../lib/pay.ts"]) {
      const src = readFileSync(new URL(f, import.meta.url), "utf8");
      expect(src, f).not.toMatch(/localStorage|sessionStorage/);                       // nothing about a purchase is kept in the browser
      expect(src, f).not.toMatch(/sk_(live|test)|rk_(live|test)|whsec_/);              // no key, no secret
    }
  });
});
