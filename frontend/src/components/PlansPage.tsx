// Plans (R279, docs/PAYMENTS_SLICE1_2026-11-30.md): choose Pro or Max, say yes to the two consent boxes, go to Stripe Checkout; manage the plan in Stripe's portal; withdraw within 14 days.
// Shown only when the server says purchases are live for the web (GET .../plan: purchases.web); with the switch off this page says plans cannot be bought here yet and nothing is called.
// Calm and short: one decision, no timers, no pre-ticked boxes. The price shown is the catalogue's; Stripe's page shows the price charged. The server decides every right.
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { getWallet } from "../lib/api";
import { PLAN_FACTS } from "../lib/planFacts";
import { confirmWithdraw, checkoutBody, currenciesOf, effectiveCurrency, getOptions, getPlanView, money, openPortal, planReady, priceIn, quoteWithdraw, skuFor, startCheckout, startCurrency, stateLine } from "../lib/pay";
import type { PayConsent, PayOptions, PlanCard, PlanOption, PlanView, Withdraw } from "../lib/pay";
import { useLocale } from "../lib/useLocale";
import { BADGE_FILES, liveStores } from "../lib/stores";
import type { LiveStore } from "../lib/stores";
import { siteUrl } from "../lib/links";
import { withUnit } from "../lib/i18n";
import type { Locale } from "../lib/i18n";
import GetTheApp from "./app/GetTheApp";
import { Skeleton } from "./ui/Skeleton";
import "../styles/app-b.css";

type T = (key: string, params?: Record<string, string | number>) => string;

export interface ViewProps {
  t: T; locale: string; view: PlanView; options: PayOptions | null; yearly: boolean; selected: string | null; ticked: boolean[]; busy: "" | "checkout" | "portal" | "withdraw"; error: string | null;
  confirming: boolean; withdrawn: string | null; currency?: string; onCurrency?(c: string): void; onYearly(v: boolean): void; onSelect(id: string): void; onTick(i: number, v: boolean): void; onCheckout(): void; onPortal(): void;
  onWithdrawAsk(): void; onWithdrawYes(): void; onWithdrawNo(): void;
}

const date = (iso: string | null, locale: string) => (iso ? new Intl.DateTimeFormat(locale, { dateStyle: "long" }).format(new Date(iso)) : "");

export function CurrentLine({ t, locale, view }: Pick<ViewProps, "t" | "locale" | "view">): ReactNode {
  const line = stateLine(view.current);
  const cur = view.current;
  const when = date(cur?.periodEnd ?? null, locale);
  const text = line === "active_renews" || line === "active_ends" ? t(`wallet.pay_state_${line}`, { plan: cur?.name ?? "", date: when }) : line === "grace" ? t("wallet.pay_state_grace", { date: when }) : t(`wallet.pay_state_${line}`);
  return <p className="credits-line" role="status" data-state={line}>{text}</p>;
}

/** A small switcher, only when the catalogue is sold in more than one currency (R555). The choice lasts for the visit; nothing is stored in the browser. */
export function CurrencySwitch({ t, currencies, current, onPick }: { t: T; currencies: string[]; current: string; onPick(c: string): void }) {
  if (currencies.length < 2) return null;
  return (
    <div className="seg" role="group" aria-label={t("wallet.pay_currency")} data-testid="currency-switch">
      {currencies.map((c) => <button key={c} type="button" className={`seg-btn${c === current ? " is-on" : ""}`} aria-pressed={c === current} onClick={() => onPick(c)}>{c.toUpperCase()}</button>)}
    </div>
  );
}

function PlanRow({ t, locale, o, yearly, on, currency = "usd", onSelect }: { t: T; locale: string; o: PlanOption; yearly: boolean; on: boolean; currency?: string; onSelect(): void }) {
  const p = priceIn(yearly ? o.prices.year : o.prices.month, currency, locale);
  return (
    <label className={`plan-row${on ? " is-on" : ""}`}>
      <input type="radio" name="plan" value={o.id} checked={on} onChange={onSelect} />
      <span className="plan-row-main"><strong>{o.name}</strong>{o.creditsPerMonth !== null && <span className="caption">{t("wallet.pay_credits_month", { n: o.creditsPerMonth })}</span>}</span>
      {p && <span className="plan-row-price">{t(yearly ? "wallet.pay_price_year" : "wallet.pay_price_month", { price: p })}</span>}
    </label>
  );
}

export function PlansView(p: ViewProps) {
  const { t, locale, view, options } = p;
  const cur = view.current;
  const paid = planReady(view);
  const mine = paid && cur?.managedBy === "web";
  const buyable = !paid || (cur?.state === "hold");   // a second plan is never offered while one is active; the server refuses it too (409)
  const opt = view.options.find((o) => o.id === p.selected);
  const consent: PayConsent | null = options?.consent ?? null;
  const money_cur = p.currency ?? "usd";
  const ready = checkoutBody(skuFor(opt, p.yearly) ?? "", consent, p.ticked) !== null && !!skuFor(opt, p.yearly);
  const w: Withdraw | undefined = options?.withdraw;
  return (
    <section className="page page-narrow credits plans">
      <h1 className="h1">{t("wallet.pay_title")}</h1>
      <CurrentLine t={t} locale={locale} view={view} />
      {buyable && view.options.length > 0 && <p className="plan-state" role="status" data-state="web">{t("wallet.cmp_state_web")}</p>}
      {p.error && <p className="notice notice-bad mt-6" role="alert">{p.error}</p>}
      {p.withdrawn && <p className="notice mt-6" role="status">{p.withdrawn}</p>}

      {(mine || options?.canManage) && (
        <div className="credits-actions">
          <button type="button" className="btn btn-tonal" disabled={p.busy !== ""} onClick={p.onPortal}>{p.busy === "portal" ? t("wallet.pay_manage_busy") : t("wallet.pay_manage")}</button>
        </div>
      )}

      {buyable && view.options.length > 0 && (
        <>
          <div className="seg" role="group" aria-label={t("wallet.pay_period")}>
            <button type="button" className={`seg-btn${!p.yearly ? " is-on" : ""}`} aria-pressed={!p.yearly} onClick={() => p.onYearly(false)}>{t("wallet.pay_monthly")}</button>
            <button type="button" className={`seg-btn${p.yearly ? " is-on" : ""}`} aria-pressed={p.yearly} onClick={() => p.onYearly(true)}>{t("wallet.pay_yearly")}</button>
          </div>
          <CurrencySwitch t={t} currencies={currenciesOf(view.options.flatMap((o) => [o.prices.month, o.prices.year]))} current={money_cur} onPick={(c) => p.onCurrency?.(c)} />
          <fieldset className="plan-list">
            <legend className="sr-only">{t("wallet.pay_choose")}</legend>
            {view.options.map((o) => <PlanRow key={o.id} t={t} locale={locale} o={o} yearly={p.yearly} on={p.selected === o.id} currency={money_cur} onSelect={() => p.onSelect(o.id)} />)}
          </fieldset>
          {opt && consent && (
            <div className="plan-consent" role="group" aria-label={t("wallet.pay_consent_title")}>
              <h2 className="h3">{t("wallet.pay_consent_title")}</h2>
              {consent.boxes.map((b, i) => (
                <label key={i} className="check"><input type="checkbox" checked={p.ticked[i] === true} onChange={(e) => p.onTick(i, e.target.checked)} /><span>{b}</span></label>
              ))}
              {!ready && <p className="caption" id="plan-tick-hint">{t("wallet.pay_tick_both")}</p>}
              <p className="caption" data-testid="plan-tax-note">{t("wallet.pay_tax_note")}</p>
              <p className="caption">{t("wallet.pay_renewal")}</p>
              <button type="button" className="btn btn-primary" disabled={!ready || p.busy !== ""} aria-describedby={ready ? undefined : "plan-tick-hint"} onClick={p.onCheckout}>
                {p.busy === "checkout" ? t("wallet.pay_continue_busy") : t("wallet.pay_continue")}
              </button>
            </div>
          )}
        </>
      )}

      {w?.eligible && (
        <div className="plan-withdraw">
          <p className="caption">{t("wallet.pay_withdraw_until", { date: date(w.until, locale) })}</p>
          {!p.confirming
            ? <button type="button" className="btn btn-tonal" disabled={p.busy !== ""} onClick={p.onWithdrawAsk}>{t("wallet.pay_withdraw")}</button>
            : (
              <div role="alertdialog" aria-label={t("wallet.pay_withdraw")}>
                <p>{t("wallet.pay_withdraw_confirm", { amount: money(w.refundMinor ?? 0, w.currency, locale) })}</p>
                <div className="credits-actions">
                  <button type="button" className="btn btn-primary" disabled={p.busy !== ""} onClick={p.onWithdrawYes}>{p.busy === "withdraw" ? t("wallet.pay_withdraw_busy") : t("wallet.pay_withdraw_yes")}</button>
                  <button type="button" className="btn btn-tonal" disabled={p.busy !== ""} onClick={p.onWithdrawNo}>{t("wallet.pay_withdraw_no")}</button>
                </div>
              </div>
            )}
        </div>
      )}

      {consent?.refundPolicy && (
        <details className="plan-policy"><summary>{t("wallet.pay_refund_title")}</summary><p>{consent.refundPolicy}</p></details>
      )}
      <p><a href="/wallet">{t("wallet.pay_back")}</a></p>
    </section>
  );
}

/** The Free plan's line: what the server says it gives (the wallet's next free credits), else the generated plan facts (the numbers the server enforces: lib/planFacts.ts). */
export interface FreeLine { n: number; cadence: "week" | "day" }
export const freeLine = (walletFree: number | null | undefined, f = PLAN_FACTS): FreeLine => ({ n: walletFree && walletFree > 0 ? walletFree : f.free.recurring_credits, cadence: f.free.cadence === "daily" ? "day" : "week" });

const seconds = (s: number) => (s < 60 ? withUnit(Math.round(s), "s") : withUnit(Math.round((s / 60) * 10) / 10, "min"));

/** Where a paid plan can be bought today, as the server says: the web, the apps, or nowhere yet. */
export function buyState(view: PlanView): "web" | "app" | "soon" { return view.webOn ? "web" : view.channels.apple || view.channels.google ? "app" : "soon"; }

function Card({ t, locale, c, view, free, storeLive, currency }: { t: T; locale: string; c: PlanCard; view: PlanView; free: FreeLine; storeLive: boolean; currency: string }) {
  const isFree = c.id === "free";
  const mine = view.current?.id === c.id;
  const buy = buyState(view);
  const appLive = storeLive || view.channels.apple || view.channels.google;   // R555: the server's own flags count too: a channel that sells is a channel that is live
  const credits = isFree ? t(free.cadence === "day" ? "wallet.cmp_free_day" : "wallet.cmp_free_week", { n: free.n }) : c.creditsPerMonth !== null ? t("wallet.pay_credits_month", { n: c.creditsPerMonth }) : null;
  const p = isFree ? money(0, currency, locale) : priceIn(c.prices.month, currency, locale);   // Free costs nothing: said as a price, like the others
  return (
    <li className={`plan-card${mine ? " is-mine" : ""}`} data-plan={c.id} data-buy={isFree ? "free" : buy}>
      <div className="plan-card-head"><h2 className="h3">{c.name}</h2>{mine && <span className="plan-chip">{t("wallet.cmp_yours")}</span>}</div>
      <p className="plan-card-price">{p ? t("wallet.pay_price_month", { price: p }) : ""}</p>
      <ul className="plan-card-facts">
        {credits && <li>{credits}</li>}
        {c.maxSeconds !== null && <li>{t("wallet.plan_length", { length: seconds(c.maxSeconds) })}</li>}
        {c.maxResolution && <li>{t("wallet.cmp_res", { res: c.maxResolution })}</li>}
      </ul>
      <p className="plan-card-buy">{isFree ? t(appLive ? "wallet.cmp_free_where" : "wallet.cmp_free_where_soon") : t(buy === "web" ? "wallet.cmp_buy_web" : buy === "app" || appLive ? "wallet.cmp_buy_app" : "wallet.cmp_buy_soon")}</p>
    </li>
  );
}

/** The plans page while nothing can be bought on the web (R443, R445): Free, Pro and Max with the server's own numbers, and ONE honest state. No checkout, no notify button (there is no such mechanism),
 *  no date we do not have. Three states of the app: no store live ("Plans will be available in the app when it launches"; nothing to download), a store live but nothing on sale yet ("Plans will open in the app" and
 *  the official badges), and the apps selling (`purchases.apple` / `google`: "bought in the app, not on the web"). The stores come from the build (lib/stores.ts), so a store going live changes this page by itself. */
export function PlansOverview({ t, locale, view, free, stores = [], files = [], home = "", currency = "usd", onCurrency }: { t: T; locale: string; view: PlanView; free: FreeLine; stores?: readonly LiveStore[]; files?: readonly string[]; home?: string; currency?: string; onCurrency?(c: string): void }) {
  const buy = buyState(view);
  const storeLive = stores.length > 0;
  const currencies = currenciesOf(view.catalog.flatMap((c) => [c.prices.month, c.prices.year]));
  return (
    <section className="page page-narrow credits plans">
      <h1 className="h1">{t("wallet.pay_title")}</h1>
      <CurrentLine t={t} locale={locale} view={view} />
      <div className="plan-state" role="status" data-state={buy} data-stores={storeLive ? "live" : "none"}>
        {buy === "soon"
          ? <><strong>{t(storeLive ? "wallet.cmp_live_title" : "wallet.cmp_soon_title")}</strong><p>{t(storeLive ? "wallet.cmp_live_body" : "wallet.cmp_soon_body")}</p></>
          : <p>{t("wallet.cmp_state_app")}</p>}
        {storeLive && <GetTheApp stores={stores} files={files} locale={locale} home={home} t={t} />}
      </div>
      <CurrencySwitch t={t} currencies={currencies} current={currency} onPick={(c) => onCurrency?.(c)} />
      <ul className="plan-cards" aria-label={t("wallet.cmp_list")}>
        {view.catalog.map((c) => <Card key={c.id} t={t} locale={locale} c={c} view={view} free={free} storeLive={storeLive} currency={currency} />)}
      </ul>
      <p><a href="/wallet">{t("wallet.pay_back")}</a></p>
    </section>
  );
}

export default function PlansPage() {
  const { t, locale } = useLocale();
  const [view, setView] = useState<PlanView | null | undefined>(undefined);
  const [options, setOptions] = useState<PayOptions | null>(null);
  const [yearly, setYearly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [ticked, setTicked] = useState<boolean[]>([false, false]);
  const [busy, setBusy] = useState<"" | "checkout" | "portal" | "withdraw">("");
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [withdrawn, setWithdrawn] = useState<string | null>(null);
  const [walletFree, setWalletFree] = useState<number | null>(null);
  const [currency, setCurrencyState] = useState<string | null>(null);   // R555: null until the catalogue is read; then the browser's region, else USD

  const load = async () => {
    setView(undefined);
    const v = await getPlanView();
    setView(v);
    setCurrencyState((cur) => cur ?? startCurrency(currenciesOf([...v.catalog, ...v.options].flatMap((c) => [c.prices.month, c.prices.year]))));
    if (!v.webOn) void getWallet().then((w) => setWalletFree(w?.next_free_credits ?? null));
    if (v.webOn && v.apiBase) { const o = await getOptions(v.apiBase); if (o.ok) setOptions(o.data); else if (o.code !== "purchases_unavailable") setError(o.message ?? t("wallet.pay_load_error")); }
    if (v.options.length && !selected) setSelected(v.options[0].id);
  };
  useEffect(() => { void load(); }, []);

  const fail = (r: { code: string; message: string | null }) => setError(r.code === "signin" ? t("wallet.pay_signin") : r.message ?? t("wallet.pay_error"));
  const pickCurrency = (c: string) => { setCurrencyState(c); };
  const go = (url: string) => { window.location.assign(url); };

  const view2 = view ?? null;
  if (view === undefined) return <section className="page page-narrow credits" role="status" aria-label={t("gen.loading")}><Skeleton width="10rem" height="3rem" /></section>;
  if (view2 && !view2.webOn && view2.catalog.length > 0) return <PlansOverview t={t} locale={locale} view={view2} free={freeLine(walletFree)} stores={liveStores()} files={BADGE_FILES} home={siteUrl("/", locale as Locale)} currency={currency ?? "usd"} onCurrency={pickCurrency} />;   // R443: the plans with the server's numbers and the honest state
  if (!view2 || !view2.webOn || !view2.apiBase) {   // the switch is off (or the page could not be read): nothing can be bought here
    return <section className="page page-narrow credits"><h1 className="h1">{t("wallet.pay_title")}</h1><p className="credits-line" role="status">{view2 ? t("wallet.pay_off") : t("wallet.pay_load_error")}</p><p><a href="/wallet">{t("wallet.pay_back")}</a></p></section>;
  }
  const base = view2.apiBase;
  const opt = view2.options.find((o) => o.id === selected);
  return (
    <PlansView
      t={t} locale={locale} view={view2} options={options} yearly={yearly} selected={selected} ticked={ticked} busy={busy} error={error} confirming={confirming} withdrawn={withdrawn} currency={currency ?? "usd"} onCurrency={pickCurrency}
      onYearly={setYearly} onSelect={(id) => { setSelected(id); setTicked([false, false]); }} onTick={(i, v) => setTicked((a) => a.map((x, j) => (j === i ? v : x)))}
      onCheckout={async () => {
        const body = checkoutBody(skuFor(opt, yearly) ?? "", options?.consent ?? null, ticked, opt ? effectiveCurrency(yearly ? opt.prices.year : opt.prices.month, currency ?? "usd") : "usd");
        if (!body) return;
        setError(null); setBusy("checkout");
        const r = await startCheckout(base, body);
        if (r.ok) { go(r.data); return; }
        setBusy(""); fail(r);
      }}
      onPortal={async () => { setError(null); setBusy("portal"); const r = await openPortal(base); if (r.ok) { go(r.data); return; } setBusy(""); fail(r); }}
      onWithdrawAsk={async () => { setError(null); const r = await quoteWithdraw(base); if (r.ok && r.data.eligible) { setOptions((o) => (o ? { ...o, withdraw: r.data } : o)); setConfirming(true); } else if (!r.ok) fail(r); else void load(); }}
      onWithdrawNo={() => setConfirming(false)}
      onWithdrawYes={async () => {
        setError(null); setBusy("withdraw");
        const r = await confirmWithdraw(base);
        setBusy(""); setConfirming(false);
        if (!r.ok) { fail(r); return; }
        setWithdrawn(t("wallet.pay_withdrawn", { amount: money(r.data.refundedMinor, r.data.currency, locale) }));
        void load();
      }}
    />
  );
}
