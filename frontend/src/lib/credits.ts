// What the app says about the next free credits. ONE function for the rail's card and the Credits page (R309, audit P01: the rail said "One more free tomorrow"
// while the page said "Next free credit: December 8"). Both read the wallet's own fields; nothing here knows a cadence or an amount.
import type { Wallet } from "./api";

export type T = (key: string, params?: Record<string, string | number>) => string;

/** "4 free credits on December 8" when the server says how many, "Next free credit: December 8" when it only says when, "" when there is nothing to promise. */
export function nextFreeLine(w: Pick<Wallet, "unlimited" | "next_daily_at" | "next_free_credits">, t: T, locale: string): string {
  if (w.unlimited || !w.next_daily_at) return "";
  const date = new Intl.DateTimeFormat(locale, { day: "numeric", month: "long" }).format(new Date(w.next_daily_at * 1000));
  return w.next_free_credits && w.next_free_credits > 0 ? t("credits.next_free_n", { n: w.next_free_credits, date }) : t("credits.next_free", { date });
}

/** The rail's credit card (R443): two lines and where it goes. A Free account with nothing to spend reads "0 credits" / "30 free on Dec 10 · See plans" and the card opens the plans page (a bare
 *  "No credits left" told a free web account nothing about what to do). Every other account keeps the earlier card. Pure: the layout script and the tests call the same function. */
export function railCard(w: Pick<Wallet, "unlimited" | "balance" | "next_daily_at" | "next_free_credits" | "plans">, t: T, locale: string): { n: string; sub: string; href: string } {
  if (w.unlimited) return { n: t("credits.unlimited"), sub: "", href: "/wallet" };
  if (w.balance > 0) return { n: t("shell.credits_n", { n: w.balance }), sub: nextFreeLine(w, t, locale), href: "/wallet" };
  if (w.plans?.plan?.id !== "free") return { n: t("shell.credits_none"), sub: nextFreeLine(w, t, locale), href: "/wallet" };
  const date = w.next_daily_at ? new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(w.next_daily_at * 1000)) : "";
  const plans = t("shell.credits_plans");
  const sub = !date ? plans : w.next_free_credits && w.next_free_credits > 0 ? t("shell.credits_refill", { n: w.next_free_credits, date }) : `${t("credits.next_free", { date })} · ${plans}`;
  return { n: t("shell.credits_zero"), sub, href: "/wallet/plans" };
}

/** The 4K multiplier the server charges right now (capabilities.resolutions), or null when 4K is not offered or the options did not load: the row is then left out, never guessed. */
export function multiplier4k(caps: { resolutions?: { id: string; credits_multiplier: number }[] } | null | undefined): number | null {
  const m = caps?.resolutions?.find((r) => r.id === "2160p")?.credits_multiplier;
  return typeof m === "number" && m > 1 ? m : null;
}
