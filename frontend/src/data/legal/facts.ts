// The numbers and places that the legal pages quote, in ONE file, so the English and Spanish pages cannot disagree. Published 1 December 2026 (R310,
// docs/LEGAL_PUBLISHED_2026-12-01.md): the values are what the live service does on that day. Credit numbers come from the generated plan facts
// (src/data/plan-facts.json, written by backend/scripts/gen_plan_facts.py from backend/lambdas/common/plans.py), never typed here.
import planFacts from "../plan-facts.json";

// Where the servers run: the live stage is in AWS eu-west-1 (backend/stages.json).
export const HOSTING = { en: "Ireland (AWS Europe, Ireland)", es: "Irlanda (AWS Europa, Irlanda)" };
// Narration is made by Amazon Polly in us-east-1 (docs/DEPLOY.md "Polly ... us-east-1": the generative voice is not offered in eu-west-1).
export const POLLY_REGION = { en: "AWS US East (N. Virginia)", es: "AWS US East (Virginia del Norte)" };

// The public price list as it is charged today (pricing model v1, ledger scale 1: backend/lambdas/common/pricing.py, wallet.py): one credit per started minute,
// 4K times engine/format_options.MULTIPLIER_4K. Attachments, long source videos and edits cost nothing extra today. When the price list changes, change the Terms with it.
export const PRICE = {
	perMinute: planFacts.credits_per_minute_by_look.real,   // ledger credits for a started minute of 1080p of the standard video (real footage, photos, cartoon at R358: 2 x the ledger scale, 20 on production)
	sketch: planFacts.credits_per_minute_by_look.whiteboard,   // the sketch (whiteboard) look: 3 x the ledger scale (R358, whole numbers)
	cartoon: planFacts.credits_per_minute_by_look.cartoon,
	recording: planFacts.credits_per_minute_by_look.recording_and_decks,   // a video that keeps your recording, and a presentation: 1 x the ledger scale
	k4: planFacts.multiplier_4k * planFacts.credits_per_minute,   // ledger credits for a started minute of 4K
	maxMinutes: planFacts.max_minutes,               // the longest video that is priced
};
// Free credits (plans.py knobs welcome_credits, free_weekly_credits, welcome_valid_days)
export const FREE = { welcome: planFacts.free.welcome_credits, weekly: planFacts.free.recurring_credits };

// Plans: credits a month and the one carry-over rule (plans.PLANS; Max rollover 1 month, cap 240). Storage per plan: plans.PLANS storage_bytes (Pro 100 GB, Max 300 GB).
export const PLAN = { proCredits: planFacts.plans.pro.credits_per_month, maxCredits: planFacts.plans.max.credits_per_month, maxCap: planFacts.max_plan_credits,
	proMinutes: planFacts.plans.pro.max_seconds / 60, maxMinutes: planFacts.plans.max.max_seconds / 60, proStorageGb: 100, maxStorageGb: 300 };

// The one-time credits back for an experimental video (common/experimental_refund.py; knobs experimental_refund_days, refund bucket 30 days)
export const EXPERIMENTAL = { days: 14, creditDays: 30 };

export const WITHDRAW_DAYS = 14;    // the 14-day refund of unused credits on web purchases (docs/PAYMENTS_DESIGN_2026-11-30.md section 5.3)
export const WELCOME_DAYS = planFacts.free.welcome_valid_days;     // welcome credits expire after this many days (plans knob welcome_valid_days)
export const KEEP = {
	preparedClipDays: 14,   // the short working clip made from a phone or library video (backend/vidup_stack.py KEPT_DAYS)
	transientVideoDays: 7,  // a whole phone video attached to one video only (common/library_video_raw.TRANSIENT_DAYS), counted from its last use
	longOriginalDays: 7,    // long-video stack: uploaded original and work files (backend/lv_stack.py ORIGINAL_DAYS, WORK_DAYS)
	longResultDays: 30,     // long-video stack: result files (lv_stack.py RESULT_DAYS)
	digestDays: 30,         // the internal text digest of a long video (lv/digest.py CACHE_DAYS)
	dictationDays: 40,      // length, model and cost of a Better dictation (common/dictation.TTL_S)
};
