// The numbers the public pages state about credits and plans. They come from ONE generated file (src/data/plan-facts.json, written by
// backend/scripts/gen_plan_facts.py from the plan definitions the server enforces): no page and no catalogue string carries its own copy.
// planFacts.test.ts fails when the file and backend/lambdas/common/plans.py disagree, or when a marketing string hard-codes a credit number.
import facts from "../data/plan-facts.json";
import { translate } from "./i18n";
import type { Locale } from "./i18n";

export const PLAN_FACTS = facts;
export type PlanFacts = typeof facts;

/** "Each video uses credits. [...] New accounts get 30 credits, then 30 free every week." in the words that fit what the server gives. Never a credits-per-minute rate (owner decision 4 Dec 2026). */
export function freeOffer(locale: Locale, f: PlanFacts = facts): string {
  const key = f.free.recurring_credits <= 0 ? "pricing.body_once" : f.free.cadence === "weekly" ? "pricing.body" : "pricing.body_daily";
  return translate(key, locale, { welcome: f.free.welcome_credits, recurring: f.free.recurring_credits });
}

/** Every parameter a marketing string may ask for, so a page never types a number. */
export function marketingParams(locale: Locale, f: PlanFacts = facts): Record<string, string | number> {
  return { offer: freeOffer(locale, f), k4: f.multiplier_4k, minutes: f.max_minutes, max: f.plans.max.attachments_per_video, free: f.plans.free.attachments_per_video, welcome: f.free.welcome_credits, recurring: f.free.recurring_credits };
}
