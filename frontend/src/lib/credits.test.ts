import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { railCard } from "./credits";
import { parsePlanState } from "./plan";
import { translate } from "./i18n";

// R443: the rail's credit card. A Free account with nothing to spend reads "0 credits" / "30 free on Dec 10 · See\u00a0plans" and the card opens the plans page.
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const at = Date.UTC(2026, 11, 10, 12) / 1000;
const free = parsePlanState({ plan: { id: "free", name: "Free" }, free: { available: false, reason: "app_only" } });
const pro = parsePlanState({ plan: { id: "pro", name: "Pro" } });

describe("the rail's credit card", () => {
  it("free, nothing to spend, a refill coming: two clear lines and a link to the plans page", () => {
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: at, next_free_credits: 30, plans: free }, en, "en")).toEqual({ n: "0 credits", sub: "30 free on Dec 10 · See\u00a0plans", href: "/wallet/plans" });
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: at, next_free_credits: 30, plans: free }, es, "es")).toEqual({ n: "0 créditos", sub: "30 gratis el 10 dic · Ver\u00a0planes", href: "/wallet/plans" });
  });
  it("free, nothing to spend, no refill date: just 'See plans'; a date without an amount keeps the server's wording", () => {
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: null, plans: free }, en, "en")).toEqual({ n: "0 credits", sub: "See\u00a0plans", href: "/wallet/plans" });
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: at, plans: free }, en, "en").sub).toBe("Next free credit: Dec 10 · See\u00a0plans");
  });
  it("credits to spend: the earlier card (the amount, the next free line), linking to Credits", () => {
    expect(railCard({ unlimited: false, balance: 12, next_daily_at: at, next_free_credits: 30, plans: free }, en, "en")).toEqual({ n: "12 credits", sub: "30 free credits on December 10", href: "/wallet" });
    expect(railCard({ unlimited: false, balance: 1, next_daily_at: null }, en, "en")).toEqual({ n: "1 credit", sub: "", href: "/wallet" });
  });
  it("a paid plan out of credits or an older server without plans: the earlier 'No credits left'", () => {
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: null, plans: pro }, en, "en")).toEqual({ n: "No credits left", sub: "", href: "/wallet" });
    expect(railCard({ unlimited: false, balance: 0, next_daily_at: at, next_free_credits: 4 }, en, "en")).toEqual({ n: "No credits left", sub: "4 free credits on December 10", href: "/wallet" });
  });
  it("unlimited", () => {
    expect(railCard({ unlimited: true, balance: 0, next_daily_at: at, plans: free }, en, "en")).toEqual({ n: "Unlimited", sub: "", href: "/wallet" });
  });
  it("the layout asks this function and sets the link", () => {
    const layout = readFileSync(join(__dirname, "../layouts/AppLayout.astro"), "utf8");
    expect(layout).toContain("const card = railCard(w, t, getLocale());");
    expect(layout).toContain("data-credits-n]\")!.textContent = card.n;"); expect(layout).toContain("data-credits-sub]\")!.textContent = card.sub;"); expect(layout).toContain("(box as HTMLAnchorElement).href = card.href;");
  });
});
