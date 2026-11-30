// R270: the numbers and places that the legal pages quote, in ONE file, so the English and Spanish pages cannot disagree and a
// change of price list or hosting is one edit. DRAFT for the owner's sign-off (docs/LEGAL_SIGNOFF_2026-11-30.md): each value says where it comes from.

// Where the production servers run. OWNER/LEAD TO CONFIRM BEFORE PUBLISHING: docs/GO_LIVE_CHECKLIST_2026-11-30.md section 0 says production moves to a new stage in
// the account that has AI model access (eu-west-1, Ireland); backend/stages.json still says prod = us-west-2 (Oregon). The text must match what is deployed.
export const HOSTING = { en: "Ireland (AWS Europe, Ireland)", es: "Irlanda (AWS Europa, Irlanda)" };
// Narration is made by Amazon Polly in us-east-1 (docs/DEPLOY.md "Polly ... us-east-1": the generative voice is not offered in eu-west-1).
export const POLLY_REGION = { en: "AWS US East (N. Virginia)", es: "AWS US East (Virginia del Norte)" };

// The public price list, in credits of the finer ledger (10 credits = 1 credit of before 30 Nov 2026).
// Source: docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md section 1, docs/GO_LIVE_CHECKLIST_2026-11-30.md section 0 ("approved") and backend/lambdas/common/pricing.py + plans.py knobs.
// OPEN: the checklist says 4K is 60 a minute; the design and the knobs say 30 a minute (minutes 1 to 3) and 50 (minute 4 on). The owner must pick one.
export const PRICE = {
	p1080: 10,           // a started minute of 1080p, minutes 1 to 3 (knob credits_per_output_minute)
	p1080Long: 12,       // from minute 4 (knob credits_per_output_minute_long, launch value 12)
	longFromMinute: 4,
	p4k: 60,             // 4K a started minute (OPEN, see above)
	maxMinutes: 12,      // the longest video that is priced (pricing.MAX_MINUTES)
	sourceMinute: 1,     // a started minute of a long video we watch (knob source_minute_credits)
	sourceMin: 3,        // least for one long video (knob source_min_credits)
	sourceFreeSeconds: 20, // a video of at most this long is an attachment, not a long video (knob source_free_seconds)
	attachFree: 20,      // photos and videos together that cost nothing (knob attachments_free)
	attachPer: 7,        // above that, 1 credit per started block of this many (knob attachments_per_credit)
	minCharge: 10,       // the least a video costs: one started minute at 1080p
};
export const WINDOW_SECONDS = 10;   // the free cancel window after Create (docs/CREDIT_CALCULATOR_DESIGN section 3, knob grace_s)

// Plans: credits a month and the one carry-over rule (plans.PLANS: Pro 30 and Max 120 in the old unit, x10; Max rollover 1 month, cap 240 x10).
// Storage per plan: plans.PLANS storage_bytes (Pro 100 GB, Max 300 GB).
export const PLAN = { proCredits: 300, maxCredits: 1200, maxCap: 2400, proMinutes: 5, maxMinutes: 12, proStorageGb: 100, maxStorageGb: 300 };

export const WITHDRAW_DAYS = 14;    // the 14-day refund of unused credits on web purchases (docs/PAYMENTS_DESIGN_2026-11-30.md section 5.3)
export const WELCOME_DAYS = 30;     // welcome credits expire after this many days (plans knob welcome_valid_days)
export const KEEP = {
	preparedClipDays: 14,   // the short working clip made from a phone or library video (backend/vidup_stack.py KEPT_DAYS)
	transientVideoDays: 7,  // a whole phone video attached to one video only (common/library_video_raw.TRANSIENT_DAYS), counted from its last use
	longOriginalDays: 7,    // long-video stack: uploaded original and work files (backend/lv_stack.py ORIGINAL_DAYS, WORK_DAYS)
	longResultDays: 30,     // long-video stack: result files (lv_stack.py RESULT_DAYS)
	digestDays: 30,         // the internal text digest of a long video (lv/digest.py CACHE_DAYS)
	dictationDays: 40,      // length, model and cost of a Better dictation (common/dictation.TTL_S)
};
