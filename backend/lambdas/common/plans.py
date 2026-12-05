"""Plans (docs/PLANS.md): THE one place that says what Free, Pro and Max are, and the owner's runtime knobs that contain the cost of the free plan.

  PLANS            the ladder approved on 2026-11-27 (limits, credits, rights). Everything else (launcher, wallet, capabilities, library, watermark) reads it from here.
  config()         the knobs, read from ONE SSM parameter (PLANS_CONFIG_PARAM, a JSON object) with a short cache, so the owner changes them without a deploy
                   (`scripts/plans_admin.py config set <knob> <value>`). A missing, unreadable or invalid value falls back to DEFAULTS, knob by knob.
  rights(plan)     what a plan may do right now (the Free plan's length and resolution come from the knobs).
  check_create()   the launcher's enforcement of length, resolution and photos; PlanError carries the localized 403.

Switched on by the stack (PLANS_ENABLED=1, backend/plans_feature.py; `-c plans=0` removes it). Off: nothing here is consulted and every account behaves as before.
No store purchases yet: `PURCHASES_LIVE` is False, so every answer says `can_upgrade: false` (phase 2, docs/PLANS.md).
"""
import json
import logging
import os
import re
import time
from typing import Any, Dict, Iterator, List, Optional

from common.photo_ids import MAX_PHOTOS as TECHNICAL_MAX_PHOTOS   # the most photos ONE video can take, for every account (R230)

logger = logging.getLogger()

PURCHASES_LIVE = False   # phase 2 flips this (store verification and webhooks exist); until then no app may show a buy button
GB = 1_000_000_000
MB = 1_000_000
ORDER = ("free", "pro", "max")
FREE_POLICY_MAX_SECONDS = 45   # the Free length cap where FIRST_VIDEO_POLICY=1 (rights()); the knob `free_max_seconds` is ignored there

# The approved ladder. `max_seconds` of Free is the plan's ceiling; the ACTIVE free cap is the knob `free_max_seconds` (rights()).
PLANS: Dict[str, Dict[str, Any]] = {
    "free": {"id": "free", "name": "Free", "rank": 0, "credits_per_month": 0, "rollover_months": 0, "credits_cap": 0, "max_seconds": 60,
             "resolutions": ["720p", "1080p"], "watermark_modes": ["videomk"], "watermark_forced": True, "storage_bytes": 2 * GB, "photos_per_video": 30,
             "priority_queue": False, "premium_looks": False, "commercial_use": False, "stt_premium": False, "stt_seconds_per_day": 0,
             "video_upload": True, "video_clips_per_day": 3, "video_clips_per_video": 30,
             "library_videos": 10, "library_video_bytes": 1 * GB},
    "pro": {"id": "pro", "name": "Pro", "rank": 1, "credits_per_month": 30, "rollover_months": 0, "credits_cap": 30, "max_seconds": 300,
            "resolutions": ["720p", "1080p"], "watermark_modes": ["none", "videomk", "moments"], "watermark_forced": False, "storage_bytes": 100 * GB, "photos_per_video": 200,
            "priority_queue": False, "premium_looks": False, "commercial_use": True, "stt_premium": True, "stt_seconds_per_day": 600,
            "video_upload": True, "video_clips_per_day": 10, "video_clips_per_video": 200,
            "library_videos": 500, "library_video_bytes": 60 * GB},   # R216: was 20 GB (three 6 GB phone videos); the library total stays 100 GB
    "max": {"id": "max", "name": "Max", "rank": 2, "credits_per_month": 200, "rollover_months": 1, "credits_cap": 400, "max_seconds": 720,
            "resolutions": ["720p", "1080p", "2160p"], "watermark_modes": ["none", "videomk", "moments", "custom"], "watermark_forced": False, "storage_bytes": 300 * GB, "photos_per_video": TECHNICAL_MAX_PHOTOS,
            "priority_queue": True, "premium_looks": True, "commercial_use": True, "stt_premium": True, "stt_seconds_per_day": 1200,
            "video_upload": True, "video_clips_per_day": 25, "video_clips_per_video": TECHNICAL_MAX_PHOTOS,
            "library_videos": 1000, "library_video_bytes": 200 * GB},   # R216: was 50 GB; the library total stays 300 GB
}
# What the apps need to show a paywall later (docs/PLANS_PROPOSAL_2026-11-27.md section 5.6). Prices are the US base; the stores are the source of truth once products exist.
PRICES_USD = {"pro": {"monthly": 20.00, "yearly": 200.00}, "max": {"monthly": 100.00, "yearly": 1000.00}}
PRODUCTS = {
    "pro": {"apple": {"monthly": "com.videomk.app.pro.monthly", "yearly": "com.videomk.app.pro.yearly"}, "google": {"subscription": "videomk_pro", "monthly": "monthly", "yearly": "yearly"},
            "web": {"monthly": "pro_monthly", "yearly": "pro_yearly"}},
    "max": {"apple": {"monthly": "com.videomk.app.max.monthly", "yearly": "com.videomk.app.max.yearly"}, "google": {"subscription": "videomk_max", "monthly": "monthly", "yearly": "yearly"},
            "web": {"monthly": "max_monthly", "yearly": "max_yearly"}},
}
RESOLUTION_ORDER = ("720p", "1080p", "2160p")
# R555: the currencies besides USD a plan can be sold in on the web. The amounts are NOT here: they are the runtime knob `price_options` (whole minor units, filled from the Play Console so a customer pays
# the same on every channel). USD stays the base (PRICES_USD).
PRICE_CURRENCIES = ("gbp", "eur")
PRICE_INTERVALS = ("monthly", "yearly")

# ----------------------------------------------------------------------------- the knobs
# name: (default, kind, lowest, highest). Documented one by one in docs/PLANS.md ("Config knobs"); `scripts/plans_admin.py config` shows and sets them.
KNOBS: Dict[str, tuple] = {
    "enforce": (True, "bool", None, None),                       # the plan limits at the launcher (length, resolution, watermark, photos). False: limits are reported but not enforced
    "free_max_seconds": (30, "int", 15, 720),                    # longest video a Free account may make
    "free_max_resolution": ("1080p", "resolution", None, None),  # highest resolution on Free
    "welcome_credits": (2, "int", 0, 500),                        # one-time welcome allowance (0 = none)
    "welcome_valid_days": (30, "int", 1, 365),
    "free_daily_credits": (0, "int", 0, 100),                    # the recurring free credit (0 = off)
    "free_credit_cadence": ("daily", "cadence", None, None),     # 'daily', or 'weekly' = at most free_credits_per_week claim days in a calendar week
    "free_credits_per_week": (3, "int", 1, 7),
    "weekly_allowance": (True, "bool", None, None),              # R178: Free gets `free_weekly_credits` per 7-day window counted from the signup day (UTC); unused ones are not carried. True replaces the recurring daily credit; False = the daily/cadence knobs above
    "free_weekly_credits": (4, "int", 0, 500),
    "plan_weekly_release": (True, "bool", None, None),           # R178: a paid plan's monthly bundle is released in four weekly parts (exact total, remainder in week 4); False = the whole bundle at the start of the month
    "eta_freeze": (False, "bool", None, None),                   # R259: true = the time estimate uses the fitted numbers only (the daily self-calibration is kept but ignored; docs/ETA_CALCULATOR_2026-11-30.md)
    "eta_cal": ({}, "eta_cal", None, None),                      # R259: written by the daily calibration (common/eta_cal.py): per bucket and phase factors in [0.6, 1.8]; `config set` may clear it with {}
    "free_daily_budget_credits": (15, "int", 0, 1_000_000),      # ALL free credits spent by ALL accounts in one UTC day; reached = free creation pauses until 00:00 UTC. 0 = no free creation at all
    "free_budget_unlimited": (False, "bool", None, None),        # True switches the global budget off (no ceiling)
    "first_video_daily_budget": (100, "int", 0, 1_000_000),      # R196: free credits ALL accounts may spend on a person's FIRST video in one UTC day (a separate counter from the global budget above; docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md). Reached = new first videos are refused with a plain message until 00:00 UTC. 0 = none. Only read where the first-video policy is on
    "cost_per_credit_usd": (0.15, "float", 0.0, 10.0),           # measured p50 (docs/PLANS_PROPOSAL_2026-11-27.md): only used to SHOW dollars next to credits
    "free_monthly_videos_cap": (0, "int", 0, 1000),              # per account and calendar month (UTC), videos paid with free credits. 0 = no cap
    "free_web": (False, "bool", None, None),                     # may the WEB grant or spend free credits? (a browser cannot be attested)
    "require_device_proof": (None, "bool", None, None),          # None = the stage default (PLANS_REQUIRE_DEVICE_PROOF_DEFAULT: 1 in production, 0 elsewhere)
    "device_proof_ios": (True, "bool", None, None),              # accept iOS App Attest (needs the device API deployed: -c deviceProof=1)
    "device_check_ios": (False, "bool", None, None),             # Apple DeviceCheck's two bits (needs the owner's DeviceCheck key: not available yet)
    "device_proof_android": (False, "bool", None, None),         # Play Integrity (needs the Play Console link and a service account: not available yet)
    "device_pass_minutes": (15, "int", 1, 1440),                 # how long one verified proof lets the account spend free credits
    "block_disposable_email": (True, "bool", None, None),
    "email_domain_deny": ([], "domains", None, None),            # extra domains that get no free allowance
    "email_domain_allow": ([], "domains", None, None),           # domains taken OUT of the shipped disposable list
    "claims_per_ip_day": (3, "int", 0, 100000),                  # free allowances claimed from one IP address in a UTC day (0 = no limit)
    "claims_per_ip_block_day": (10, "int", 0, 100000),           # ... from one /24 (IPv4) or /48 (IPv6)
    "signups_per_ip_hour": (5, "int", 0, 100000),                # accounts first seen from one IP address in an hour
    "stt_enabled": (True, "bool", None, None),                   # kill switch of paid dictation (docs/SPEECH_TO_TEXT_2026-11-28.md); False: POST .../dictation answers 503 `dictation_paused` and the apps use the phone's engine
    "stt_max_clip_seconds": (360, "int", 5, 900),                # longest single dictation clip (the app's limit too)
    "stt_global_daily_seconds": (100000, "int", 0, 100_000_000), # ALL paid dictation of ALL accounts in one UTC day (100000 s = about $7.50); reached = paused until 00:00 UTC. 0 = none
    "vidup_enabled": (True, "bool", None, None),                 # kill switch of video upload (docs/VIDEO_UPLOAD_2026-11-28.md); False: new uploads answer 503 `video_upload_paused`. The ops item `stop_video_upload` does the same from the admin console
    "vidup_retired": (False, "bool", None, None),                # R227 (R226 retirement of the 5-second clip path, step 1 and the compatibility story of step 3 in docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md). OFF by default: nothing changes. True: capabilities.video_upload says enabled:false, available:false, requires_plan:null; the clip API (POST .../video-uploads, .../from-library, .../analyse) and a Create request with `video_assets` / a library video answer 503 `video_upload_paused` ("Adding video clips is paused for a while. Photos still work."). Photos, My media, status/list/delete of existing clips and every string released apps match are untouched. The lead flips it when the new Create flow ships; no deploy
    "vidup_global_daily_usd": (5.0, "float", 0.0, 100000.0),     # ALL clip analysis of ALL accounts in one UTC day, worst case reserved per clip (about $0.03); reached = paused until 00:00 UTC. 0 = none
    "vidup_user_daily_usd_pro": (2.0, "float", 0.0, 100000.0),   # R397 (owner, 2 Dec 2026): the paid analysis of uploaded videos (safety check, description, transcription) ONE paying account may start in a UTC day, worst case reserved per clip, settled to the real cost. Reached = that account's NEW analyses wait until 00:00 UTC (stored, never lost; `upload_daily_limit`); the global ceiling above still applies on top. 0 = no per-account cap. Staff / unlimited accounts are exempt
    "vidup_user_daily_usd_max": (5.0, "float", 0.0, 100000.0),   # R397 (owner): Max
    "vidup_user_daily_usd_free": (0.5, "float", 0.0, 100000.0),  # R397: Free (and a lapsed paid plan). The owner did not say a number: 0.5 was chosen by the lead (a small allowance, about 16 clips at the worst case). 0 = no cap
    "video_clip_seconds": (15, "int", 3, 20),                    # R243 (docs/ONE_FLOW_S0_2026-11-30.md): how many seconds of each phone / My media video a clip uses (capabilities.video_upload.used_seconds: released apps cut that much on the phone, the server cuts the same from My media). Was the constant 5. 20 is the engine's clip ceiling (engine/clips.MAX_CLIP_SECONDS). No deploy
    "video_understanding": (True, "bool", None, None),           # R251 (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md): a library video longer than 20 s in a Create request is UNDERSTOOD (a digest of what it shows and says, the producer picks its moments). Where the stack has the digest service (-c videoDigest=1); False = every video takes the clip path (the first `video_clip_seconds`). Live in a minute, no deploy
    "understand_max_wait_s": (1200, "int", 60, 7200),            # R251: how long Create waits for the digests of the long videos (a 2-hour source takes minutes); a source not ready by then is used the way a library video always was (its first seconds). No deploy
    "transient_video_days": (7, "int", 1, 60),                   # R251: a phone video of any length attached to ONE Create (`transient: true` on the My media raw-video upload) is removed this many days after it was last used. No deploy
    "transient_video_gb": (20, "int", 1, 200),                   # R251: the bytes of an account's transient videos at once: their own counter, NOT the library's storage and NOT the plan's video caps. No deploy
    "video_clips_per_day_free": (None, "int", 1, 5000),          # R243: clip analyses one account may START per UTC day, by plan. None = the plan table's number (Free 3, Pro 10, Max 25). Every NEW clip counts, a reused one does not. Proposed for the one-flow Create: Pro 100, Max 500 (an unlimited account has 500 already). No deploy
    "video_clips_per_day_pro": (None, "int", 1, 5000),
    "video_clips_per_day_max": (None, "int", 1, 5000),
    "lv_enabled_free": (True, "bool", None, None),               # R222: long-video summaries per plan (docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md section 7). False: quote, start and resume answer 403 `plan_no_long_video` for that plan; capabilities `long_video.enabled` turns false. No deploy
    "lv_enabled_pro": (True, "bool", None, None),
    "lv_enabled_max": (True, "bool", None, None),
    "lv_jobs_per_day_free": (2, "int", 1, 1000),                 # R222: long-video jobs one person may START per UTC day, by plan (cost exposure: docs/LONG_VIDEO_PLAN_LIMITS_2026-11-29.md). Refused with 429 `daily_limit`. The lv stack's own LV_JOBS_PER_DAY, when set, is an upper bound on top
    "lv_jobs_per_day_pro": (10, "int", 1, 1000),
    "lv_jobs_per_day_max": (30, "int", 1, 1000),
    "photos_per_video_free": (30, "int", 1, TECHNICAL_MAX_PHOTOS),   # R230: photos one video may use, by plan (docs/MANY_PHOTOS_2026-11-29.md). Over it: 403 `plan_photos` with the number in the message. Capped by the technical maximum (common/photo_ids.MAX_PHOTOS); unlimited/test accounts only have that maximum. No deploy
    "photos_per_video_pro": (200, "int", 1, TECHNICAL_MAX_PHOTOS),
    "photos_per_video_max": (TECHNICAL_MAX_PHOTOS, "int", 1, TECHNICAL_MAX_PHOTOS),
    "claim_retention_days": (730, "int", 30, 3650),              # how long a free-allowance claim (a salted hash, nothing else) is kept
    # ---- R248 (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md): the price of a video, the quote and the ledger scale. Every number below is a runtime knob (no deploy). DARK by default: `pricing_model` v1 charges exactly what it always did.
    "pricing_model": ("v1", "pricing_model", None, None),        # 'v1' (default): 1 credit per started minute, x the 4K multiplier, x credit_scale: what released apps compute on the phone. 'v2': + source minutes + attachments (common/pricing.py). Flip only after apps read POST .../videos/quote
    "credit_scale": (1, "int", 1, 1000),                         # the LEDGER unit: 1 = today's credits, 10 = every balance, grant and price x10 (scripts: backend/scripts/credits_scale_migration.py moves the wallet rows and this knob together). Plan grants (code table) follow it at read time
    "credits_per_output_minute": (10.0, "float", 0.0, 10000.0),  # v2: credits per started minute of video at 1080p, in REFERENCE units (scale 10): the live price is value x credit_scale / 10, rounded up once
    "credits_4k_multiplier": (6.0, "float", 1.0, 100.0),         # v2: the multiplier of 4K on the output part only: 6 x 10 = 60 reference credits per started minute, FLAT for every minute (owner, 30 Nov 2026: rendering is 72 % of a 4K video's cost). v1 keeps engine.format_options.MULTIPLIER_4K = 3 until the flip
    "credits_per_output_minute_long": (0.0, "float", 0.0, 10000.0),   # R262 (price list v3, R258): reference credits per started minute from minute 4 (minutes 4 to 12) at 1080p. 0 = the same rate as minutes 1 to 3 (today's), so nothing changes until it is set (launch value 12)
    "credits_4k_per_minute_long": (0.0, "float", 0.0, 10000.0),   # R262: reference credits per started minute from minute 4 at 4K, absolute (not x the multiplier). 0 = the 4K rate of minutes 1 to 3 (base rate x credits_4k_multiplier = 60 at launch: 4K is flat); set it only to make minutes 4 and up differ
    "source_free_seconds": (20, "int", 0, 3600),                 # v2: a video of at most this long is an attachment only; longer is a SOURCE (priced by its minutes)
    "source_minute_credits": (1.0, "float", 0.0, 10000.0),       # v2: reference credits per started minute of a source (0.75 = 60 % margin, 1.0 = 70 %, 1.5 = 80 %: docs/CREDITS_VS_COST_AUDIT_2026-11-30.md section 3)
    "source_min_credits": (3.0, "float", 0.0, 10000.0),          # v2: the least a source over source_free_seconds pays (its fixed part)
    "source_max_minutes": (240, "int", 1, 100000),               # v2: minutes of one source that are priced (4 hours)
    "prompt_max_chars": (10000, "int", 2000, 50000),             # R407: the longest request text (the ONE prompt limit, published in capabilities; common/prompt_limits.py; the API edge keeps only the 50,000 ceiling)
    "paste_to_file_chars": (5000, "int", 1000, 50000),           # R407: a paste longer than this becomes an attached text file in the composer (published in capabilities; kept below prompt_max_chars)
    "doc_free_pages": (10, "int", 0, 200),                       # R408: pages of attached documents that cost nothing (R404 section 5)
    "doc_pages_per_credit": (10, "int", 1, 200),                 # R408: then 1 credit per started this-many pages (R404: 1 per started 10 pages)
    "doc_planner_max_chars": (36000, "int", 2000, 300000),       # R408: the most characters of an attached document the planner reads (about 6,000 words); the rest is not used until the long-document slice (map and reduce)
    "sound_picker_on": (True, "bool", None, None),               # R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice and Music pickers of Create (`capabilities.voice.by_language`, `capabilities.music.moods` / `.tracks`); false hides them at once (the typed fields stay accepted)
    "web_address_on": (True, "bool", None, None),                # R475 (docs/WEB_ADDRESS_INPUT.md): a pasted link is read as a reference document (`capabilities.web_address`, POST .../decks {format: "web"}); false switches the reading off at once (links already read stay usable for their two days)
    "attachments_free": (20, "int", 0, 500),                     # v2: photos and videos together that cost nothing
    "attachments_per_credit": (7.0, "float", 0.1, 100000.0),     # v2: above attachments_free, one reference credit per started block of this many
    "quote_max_credits": (1000.0, "float", 1.0, 1000000.0),       # v2: a price above this (reference units) is refused with a plain message. R262: 600 -> 800; 30 Nov 2026: 800 -> 1000 because a 12 minute 4K video is now 720 before extras
    "quote_token_ttl_s": (600, "int", 30, 86400),                # how long a price token is valid
    "quote_analysis_concurrency": (5, "int", 1, 500),            # the ETA model: analysis workers that run at once (QA 20, prod 5: keep in step with vidupConcurrency)
    "net_credit_value_usd": (0.354, "float", 0.0, 100.0),        # what a PAID credit of scale 1 nets after the store fee (the lowest paid credit: Max yearly 1000/12/200 x 0.85 = 0.354; Pro yearly 200/12/30 x 0.85 = 0.472; Max credit price is 25 percent below Pro, owner 1 Dec 2026): the R199 'unprofitable' check. Was the gross 0.278
    # ---- R321 (docs/WHITEBOARD_PRICING_R321.md, common/price_floor.py): no video is sold under `price_floor_margin` x what its kind really costs. DARK by default: 'off' prices everything exactly as before
    "price_floor": ("off", "price_floor", None, None),             # 'off' (default) | 'on': the floor of every price class in `price_floor_table` applies to the quote and to Create, and Auto is not offered a look that has a floor unless the request was priced as it
    "price_floor_margin": (2.0, "float", 1.0, 10.0),             # the owner's rule (1 Dec 2026): price >= this x the P90 real cost (retries and repair rounds included)
    "price_floor_table": ({"whiteboard": {"mult": 1.0, "per_min": 3.0, "hd": 0.32, "4k": 0.41}, "cartoon": {"mult": 1.0, "per_min": 2.0, "hd": 0.27, "4k": 0.75}, "real": {"mult": 1.0, "per_min": 2.0, "hd": 0.19, "4k": 0.52}}, "price_floor_table", None, None),   # R358 (3 Dec 2026, owner: round the per-minute credits UP to whole numbers): {price class: {mult: at least this x today's credits, per_min: credits per STARTED minute at scale 1 (x credit_scale live: 3 = 30 on prod), hd / 4k: P90 USD per started minute}}; JSON; a class without a row keeps today's price. whiteboard 3, cartoon 2, real (stock, montage, own media, Auto) 2; recording-led and decks have no class (1)
    "cost_alarm_counts_extras": (True, "bool", None, None),      # R199 thresholds also see the video's attachments and source minutes (recorded on the row at Create); False = length only, as before
    "late_cancel_policy": (False, "bool", None, None),           # OFF by default: a cancel after the render started refunds in full. True: only `late_cancel_free_per_day` such cancels a day refund in full, the next ones keep back `late_cancel_keep_share` of the credits
    "late_cancel_free_per_day": (3, "int", 0, 1000),
    "late_cancel_keep_share": (0.5, "float", 0.0, 1.0),          # the sunk part: render, speech and script are about 90 % of a video's cost, the render alone about half (audit section 1)
    # ---- R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): the 10 second window, staged cancel and edit pricing. DARK: only a request that says `grace` (new apps) gets a window and the v3 cancel rules; edit pricing and the edit length rule are OFF
    "grace_seconds": (10, "int", 0, 120),                        # R264: the window after Create in which nothing paid starts and a cancel is free. 0 = no window (a request with `grace` still gets the v3 rules). Only requests that send `grace: true` get it
    "grace_hold_max_s": (600, "int", 30, 3600),                  # R264: a held start (the person opened "Why N credits?") that nobody answers for this long ends as a FREE cancel (reason window_cancel), never as a start
    "cancel_policy": ("full", "cancel_policy", None, None),      # R264: 'full' (default: a cancel returns everything, as today) or 'staged' (pay for work started). Applies only to rows made with `grace` (pay_rules v3); flip together with pricing_model v2
    "cancel_stage_shares": ({}, "stage_shares", None, None),     # R264: {class: [writing, voices, making]} percents of the video part per stage (classes hd_1, hd_3, hd_4, 4k_3, 4k_4: engine measured shares, common/stage_cancel.DEFAULT_SHARES); {} = the defaults. No deploy
    "edit_pricing_on": (False, "bool", None, None),              # R264: True: a Publish of an edit costs credits (common/edit_pricing.py); the preview stays free. False = edits are free as they always were
    "edit_length_rule_on": (False, "bool", None, None),          # R264: True: an edit cannot push the video past the plan's maximum length nor past the growth the knobs below allow (400 `edit_too_long`)
    "edit_scene_credits": (2.0, "float", 0.0, 1000.0),           # R264: reference credits (x10 ledger) per scene that was changed (new words, picture or look) and must be rendered again, at 1080p; 4K pays this x credits_4k_multiplier / 1 like the video minute does
    "edit_cap_share": (0.6, "float", 0.0, 100.0),                  # R264: the scenes line of an edit never costs more than this share of making a NEW video of the same length (a look change re-renders everything: it must not cost more than a new video)
    "edit_voice_credits": (0.5, "float", 0.0, 1000.0),           # R264: per scene whose voice only changed (same words and picture: speech only, no new render)
    "edit_min_credits": (10.0, "float", 0.0, 10000.0),           # R264: the least a chargeable edit costs, reference credits (10 = 1 of today's credits)
    "fix_word_free_per_video": (3, "int", 0, 50),                # R406: "a word or name is wrong" (docs/FIX_A_WORD_R406.md): this many fixes per video are free (the real cost of one is a few cents of render, plus a cent of voice for a spoken line); later ones pay the usual edit price with the minimum. An undo is always free
    "edit_words_per_s": (0.0, "float", 0.0, 10.0),               # R264: 0 = the speech estimator of the engine (engine/length.py); a number overrides it (words a second) for the added-length part
    "edit_free_growth_pct": (25, "int", 0, 1000),                # R264: while edits are free: the video may grow to the original plus this percent
    "edit_max_multiple": (2.0, "float", 1.0, 20.0),              # R264: while edits are paid: the video may grow to this multiple of the original (never above the plan's maximum)
    "edit_growth_floor_s": (60, "int", 0, 3600),                 # R264: a very short video may always grow by this many seconds (within the plan's maximum)
    # ---- R262 (docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md): the credits ledger and the usage API. DARK: both off, a released app sees nothing different
    "ledger_on": (False, "bool", None, None),                    # True: every credit movement also writes ONE ledger row in the same DynamoDB transaction as the wallet change (common/ledger.py). Off: the wallet code is byte-for-byte what it was
    "usage_api_on": (False, "bool", None, None),                 # True: GET /users/{id}/usage/{activity,receipt/{id},summary} answer (404 otherwise); `capabilities.usage` follows it
    "ledger_retention_months": (25, "int", 1, 120),              # ledger rows and day counters are removed by the table's TTL this many months after they were written
    # ---- R269 (docs/AI_CONSENT_AND_REPORT_2026-11-30.md): permission to send a person's content to AI providers. DARK: nothing is refused until `ai_consent_required` is true
    "ai_consent_version": (1, "int", 1, 1000),                   # R269: the version of the consent text and provider list a person must have agreed to. Raise it to ask everybody again at their next action. No deploy
    "ai_consent_required": (False, "bool", None, None),          # R269: True: generate, retry, resume, Better dictation and the video-upload analysis answer 403 `ai_consent_required` until the account agreed to the current version. False: never refused (released builds keep working); the apps ask anyway
    # ---- R279 (docs/PAYMENTS_SLICE1_2026-11-30.md): payments. DARK: every purchase switch is OFF, so production deploys with purchases off and each channel is switched on alone (`plans_admin.py config set purchases_web_on true`). No deploy
    "purchases_web_on": (False, "bool", None, None),             # R279: True: the web may buy (Stripe Checkout and Customer Portal on the pay stack). GET .../plan says purchases.web true and the plans page shows its buttons. False: nothing changes, the purchase routes answer as before
    "purchases_google_on": (False, "bool", None, None),          # R280: the same switch for Google Play (Play Billing on the pay stack). GET .../plan says purchases.google true (with api_base) only when this is on AND pay_api_base is set; the Android app shows its plans screen only then
    "purchases_apple_on": (False, "bool", None, None),           # R282: the same switch for Apple (StoreKit 2 on the pay stack). GET .../plan says purchases.apple true (with api_base) only when this is on AND pay_api_base is set; the iOS app shows its plans screen only then
    "auto_length_on": (True, "bool", None, None),                # R283: True: the length choice "Auto" is offered (capabilities `lengths.auto`) and the quote and Create resolve `target_minutes: "auto"` from the attachments and the request (common/auto_length.py). False: Auto is hidden and a request that still sends it gets today's default length
    "auto_length_photo_s": (3.0, "float", 1.0, 10.0),            # R283: seconds a photo is shown at the natural pace Auto plans for (3.0 = engine.curate.DENSE_SPP, where photos stop sharing the screen)
    "auto_length_max_minutes": (12.0, "float", 0.5, 12.0),       # R283: the longest length Auto proposes (12 = the product maximum; set 8 to keep Auto from proposing more than 8 minutes for a huge library, the plan's own maximum still applies)
    # ---- R285 (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md): when a video of My media is READ (safety verdict, description). Flip with `plans_admin.py config set media_analysis_mode lazy`, no deploy.
    "media_analysis_mode": ("eager", "media_mode", None, None),  # R285: 'eager' (default: today: a video added to My media is checked at ADD, under the day's analysis budget) or 'lazy' (adding stores the file, facts, poster and one picture embedding and nothing else; the safety verdict and the description run once, at FIRST USE in a video)
    "media_safety_version": (1, "int", 1, 1000),                 # R285: the version of the safety policy a verdict was given under (`safety: {v}` on the item). Bump it to have every item checked again, lazily, at its next use only. Items checked at add under eager count as version 1
    "lazy_read_factor": (2.0, "float", 1.0, 20.0),               # R285: with lazy, a request with many unread videos reads at most this many times what the video's length can show (length x 0.85 / 6 s a clip); the person's own picks are always read
    "lazy_read_min": (8, "int", 0, 500),                         # R285: ... and never fewer than this many unread videos (a short video with a few videos still reads them all)
    "price_options": ({}, "price_options", None, None),          # R555: the web price in other currencies, whole minor units, e.g. {"pro": {"monthly": {"gbp": 1849}, "yearly": {"gbp": 18499}}, "max": {...}}; currencies gbp and eur; USD (the base) is PRICES_USD. Must match the Play Console prices. Empty = USD only. `plans_admin.py config set price_options '<json>'`, then pay_stripe_setup.py adds them to the Stripe prices (docs/WEB_CURRENCY_R555.md)
    "pay_api_base": ("", "url", None, None),                     # R279: the pay stack's API address (its ApiUrl output), returned as purchases.api_base so the web knows where to call. Empty = no pay stack
    "pay_tax_mode": ("managed", "tax_mode", None, None),         # R444 (owner, 3 Dec 2026: Agilegency Ltd UK sells, Stripe Managed Payments): 'managed' = Stripe is the merchant of record (Managed Payments must be active on the Stripe account); 'stripe_tax' = plain Checkout with automatic tax, we are the seller. Never switches by itself
    "past_due_grace_days": (7, "int", 0, 60),                    # R279: a card payment that fails keeps the plan this many days (state grace), then the plan is on hold
    "refund_strikes_review": (2, "int", 1, 100),                 # R279: refunds that found credits already spent: at this many the account is flagged for a person to look at
    "refund_strikes_pause": (3, "int", 1, 100),                  # R279: at this many the account is flagged for a pause (a person applies it: no function may write the flags table)
    # ---- R548 (docs/PLAN_CHANGE_ABUSE_R548.md): plan changes may not give more credits than were paid for. None = the stage default (PLANS_PLAN_ABUSE_GUARD_DEFAULT / PLANS_FIRST_CYCLE_WEEKLY_DEFAULT: "1" on QA, "0" in production until the owner approves)
    "plan_abuse_guard_on": (None, "bool", None, None),           # R548: (1) the first bundle after an upgrade inside a paid month is only the share of the month that is left (what Play charges is prorated the same way); (2) after a downgrade the plan credits of the higher plan above the new plan's cap are removed; (3) no new monthly bundle while a renewal payment is failing (grace). Off: today's behaviour
    "plan_first_cycle_weekly": (None, "bool", None, None),       # R548: the FIRST month of a NEW purchase is released in four weekly parts even when plan_weekly_release is off (later months at once): a refund in the first days finds at most a quarter of the bundle spent
    # ---- R551 (docs/NEVER_ZERO_CREDITS_R551.md): a paying customer never loses the plan or the plan credits because of OUR clock, a delay, an outage or an out-of-order message. None = the stage default (PLANS_NEVER_ZERO_DEFAULT: "1" everywhere)
    "never_zero_on": (None, "bool", None, None),                 # R551: ON: a store-managed plan (Google, Apple, web) is never ended because period_end passed; it ends only when the store says it ended (the sweep re-reads the store), a store that cannot be reached keeps the plan and raises an alarm, a purchase without an end date yet (pending) never takes the old plan away, and a plan on hold keeps the credits it already has. Off: the clock decides (the behaviour before R551)
    "expiry_recheck_minutes": (60, "int", 5, 1440),              # R551: at most one re-read of the store per overdue subscription in this many minutes (the sweep runs every 30 minutes; the limit keeps us a polite client of Google)
    # ---- R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the looks that carry the "Experimental" label in the apps. Label only: nothing else changes (price, planner, flow)
    "speech_variant_lock": (False, "bool", None, None),          # R297 (30 Nov 2026): OFF by default. True: a Spanish video uses ONE variant (es-ES, es-MX or es-US) for every speaker, chosen from the whole cast (engine/voices.video_locale; docs/VOICE_LANGUAGE_2026-11-30.md). Off: who gets which voice is exactly what it always was (a third speaker in Spain may take an es-US voice). The language guard (a voice of another language is always repaired) does not depend on it
    "cutout_credits_per_minute": (10.0, "float", 0.0, 1000.0),   # R360 (owner rule R358: a paid path has its own credit line): the person cut-out (`edit.cutout` person or key) of a split video, ledger credits per STARTED output minute AT THE x10 REFERENCE SCALE (10 = 1 credit-minute); scaled with the ledger like the other knobs. Own line in the quote; returned when the cut-out falls back to the plain panel. 0 = free
    "motion_dynamic_enabled": (False, "bool", None, None),       # R341: True: the DYNAMIC motion style is offered (`capabilities.motion_style.available`) and a request for `motion_style: dynamic` is accepted (beat-synced cuts, punch-ins, flash, grain, pop captions; no paid call, no credit change). OFF by default (production); switch on for QA with `plans_admin.py config set motion_dynamic_enabled true`
    "maps_v2_on": (None, "bool", None, None),                   # R425 (slice S3, docs/VISUAL_QUALITY_R423.md): True: maps v2 for no-upload videos: `map` is offered in short-form videos too, up to 5 map scenes in a long video (2 in a short one), a deterministic place-noun pass adds a map scene or a small locator inset where the narration names a place (engine/place_nouns.py), and the map scene draws full-bleed with the subject outlined, coast and rivers, a fly-in camera and collision-free labels. No paid call, no credit change. None = the stage default (PLANS_MAPS_V2_DEFAULT: "1" on QA, "0" in production until the lead flips it with `plans_admin.py config set maps_v2_on true`; a stored value always wins). Travels with the `ai_*` knobs (common/ai_knobs.py)
    "cutout_person_enabled": (True, "bool", None, None),         # R374 SAFETY SWITCH. The bundled selfie models were rewritten to builtin ops only (R374: the originals need MediaPipe's custom op `Convolution2DTransposeBias`, unresolved by the Lambda's LiteRT), so it is ON. Set False to switch the `person` cut-out off at once: capabilities.cutout lists only off and key, a request for `person` is made as the plain panel with a plain note and is NOT charged
    "dub_enabled": (False, "bool", None, None),                  # R365: True: a second-language voice (`dub`, Create settings) is made and charged. OFF until the lead's one live check (translation + Polly) has passed; off: a request for a second voice keeps today's line (subtitles only, "dub_later") and nothing is charged
    "dub_credits_per_minute": (4.0, "float", 0.0, 1000.0),       # R365 (owner rule R358: a paid path has its own credit line): the second voice, ledger credits per STARTED minute of the video AT THE x10 REFERENCE SCALE (10 = 1 credit-minute). Sized from the code's own cost model engine/recording_dub.cost_per_minute_usd (about USD 0.038 a minute: Polly generative + translation + mix) x 1.3 / 0.15 = 0.33 credit -> 4. Own line `edit_dub` in the quote; returned when the voice cannot be made. 0 = free
    # ---- 4 Dec 2026 (owner order: every voice at the best Polly engine; docs/VOICE_MUSIC_PICKER.md "Long-form voices and their price"): OFF until the lead flips it (`plans_admin.py config set voice_longform_on true`); off = every voice, quote and charge byte for byte as before.
    "voice_longform_on": (False, "bool", None, None),             # True: the voices Polly offers in its LONG-FORM engine (Ruth, Danielle, Gregory, Patrick en-US; Alba, Raul es-ES; us-east-1 only) speak with it (engine/voices.engine_of) and the picker offers the long-form Spain voices; a video the quote expects to speak long-form pays `longform_credits_per_minute` on top (quote_api.with_longform)
    "longform_credits_per_minute": (10.0, "float", 0.0, 1000.0),  # R358: the long-form voice surcharge, ledger credits per STARTED minute of the video AT THE x10 REFERENCE SCALE (10 = 1 credit-minute at scale 1). Long-form USD 100 vs generative 30 per 1M characters (list, 4 Dec 2026): P90 1,100 characters a spoken minute x 1.5 (register retakes, repair rounds) x USD 70 per 1M = USD 0.1155 extra a minute; 10 = 0.354 net a minute at the lowest paid credit, 67 % margin (tests/test_longform_price.py)
    # ---- 4 Dec 2026 (owner order: Korean and Japanese narration; docs/LANGUAGES.md "Korean and Japanese"): OFF until the lead flips it (`plans_admin.py config set narration_cjk_on true`) after the deploy; off = the nine languages, byte for byte as before.
    "narration_cjk_on": (False, "bool", None, None),              # True: Korean (Seoyeon, Hyunduk, generative) and Japanese (Kazuha, Takumi, Tomoko, neural: Polly has no better Japanese engine) are narration languages: detection, capabilities `languages`, voices and previews, character budgets, CJK fonts (Noto Sans KR/JP), kinsoku line breaking (engine/voices.enabled, engine/cjk_text.py)
    "voice_polish_enabled": (True, "bool", None, None),           # R378: True: "Polish my voice" (`voice_polish` on) is made for a video that keeps the person's own recording: ffmpeg filters + RNNoise, no model call, no charge (engine/voice_polish.py). False: the field is accepted and ignored, `capabilities.voice_polish.available` is false
    "voice_polish_tighten_enabled": (True, "bool", None, None), # R388 (2 Dec 2026): default TRUE (the per-video choice stays OFF: nothing is cut unless the person turns on "Trim pauses and fillers"). R378 slice 2: True: `voice_polish_tighten` on cuts the person's fillers (um, eh) and dead pauses with the existing clean cut (engine/recording_cut.py). It changes what is said, so OFF until the owner decides; no charge
    "templates_enabled": (False, "bool", None, None),             # R393: True: `capabilities.templates` lists the templates of this stage and `template` in a request is accepted (docs/TEMPLATES_R387.md "slice 1 built"). OFF until QA is set up; the catalog itself is config (S3 copy per stage)
    "templates_gated_on": ([], "template_ids", None, None),      # R393: ids of GATED templates (catalog `gated: true`) whose golden sample passed on this stage: only these are listed and accepted. Empty: every gated template is hidden
    "templates_off": ([], "template_ids", None, None),           # R393: kill list: ids hidden at once on this stage (gated or not), whatever the catalog says
    "soften_enabled": (True, "bool", None, None),                # R392: True: "Soften skin" (`soften` on, Experimental, free) is made for a video that keeps the person's own recording (engine/soften.py: deterministic numpy, no model). Off: the field is accepted and ignored
    "dub_experimental": (True, "bool", None, None),              # R365 (R275 mechanism): the second voice carries the Experimental label in the apps (`capabilities.dub.experimental`) until the owner is happy with it
    "experimental_cutouts": (["person"], "cutouts", None, None),   # R360 (R275 mechanism): the cut-out modes (key, person) that carry the Experimental label (hair is weak with `person`; `key` is plain chroma keying). Empty ("") removes the label
    "experimental_looks": (["cartoon"], "looks", None, None),    # R275: comma list of look ids (auto, real, whiteboard, cartoon). Default cartoon. Empty ("") removes every label with no app release
    # ---- R277/R278 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): one goodwill refund per account for an experimental video; and Auto never picks an experimental look unless the request asks for it
    "experimental_refund_on": (False, "bool", None, None),       # R277: True: a finished experimental video can be refunded ONCE per account (POST .../videos/{id}/cancel with {"action": "experimental_refund"}); the offer rides on capabilities and the video record. False (default): nothing is offered and the route answers politely
    "experimental_refund_days": (14, "int", 1, 90),              # R277: how many days after a video finished the person can ask for the refund
    # ---- R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md): the order of the person's photos and videos in time, the moments, the repeats. Default ON (QA); False = the old order and no enforcement. No deploy
    "timeline_order_on": (True, "bool", None, None),             # R296: True: photos and videos are put in capture-time order by ONE rule (common/timeline.py), grouped into moments (one header with the date), same-moment shots collapsed to one, and the plan is repaired in code (a picture once, scenes in time order). False: the order the planner always had (the launcher tells the plan step with options.timeline_off)
    # ---- R333 (docs/EDIT_DIRECTOR_R328.md "R333, what is wired"): the edit director on a person's own recording. Default ON (QA, owner 1 Dec 2026); false = exactly the earlier path (whole_only note, no director, no supplement)
    "edit_director": (True, "bool", None, None),                 # R333: True: an open polish wish on a recording-led request (illustrate or music asked) is made by the edit director (pause cuts, titles, chapters in the share text, music bed). The KILL SWITCH: `plans_admin.py config set edit_director false` (no deploy)
    "edit_director_cutaways": (True, "bool", None, None),        # R333: True: the director also shows pictures over the recording (stock, reviewed) and the quote has the extra-scenes line. False: no cutaway is made or priced (the other operations stay on)
    # ---- R306 (docs/CARTOON_LAYOUT_AND_MOTION_2026-12-01.md): the cartoon look's layout table and character motion. No deploy: `plans_admin.py config set cartoon_layout v2`
    "cartoon_layout": ("v1", "cartoon_layout", None, None),      # R306: 'v1' (default: every cartoon video is laid out and animated exactly as before) or 'v2' (new videos get the deterministic layout table of engine/cartoon_layout.py and the motion v2 of engine/character_gestures.py). Only 'v2' is written into a new video's plan; existing videos and their edits keep what they were made with
    # ---- R305 (docs/PROMPT_TAP_2026-12-01.md): the AI audit's prompt tap. BOTH must say so: the switch on AND the account on the list. Default: nobody, ever.
    "prompt_tap_on": (False, "bool", None, None),                # True: the model requests of videos made by the accounts in `prompt_tap_users` are recorded as sent (7 days, the video's own folder). Never for anyone else
    "prompt_tap_users": ([], "users", None, None),               # the allow list: account ids (Cognito sub) of throwaway test accounts, at most 10. Never a customer
    # ---- R308 (docs/AI_QUICK_WINS_2026-12-01.md): the audit's quick wins, one switch each (common/ai_knobs.py). The launcher writes the ones that are on into each new request; false = that change is off for new videos. No deploy
    "ai_repair_as_new_request": (True, "bool", None, None),      # F1: a beat-sheet repair and a board repair are small requests of their own: no first exchange sent again, no cache entry written
    "ai_thinking_off": (True, "bool", None, None),               # F8: the Haiku pickers and describers answer without thinking first (stock pick, clip checks, catalogue pick, clip brief, pronounce). Not the safety calls
    "ai_thinking_off_photo_sheets": (False, "bool", None, None), # F24: the same for the photo contact sheets. OFF: that call also gives the photo safety flag, which needs its own check on pictures first
    "ai_parallel_props": (True, "bool", None, None),             # F6: the props groups and the board pass of one unit run at the same time (at most 4 calls; a long staged video keeps its sections' own parallelism)
    "ai_parallel_prep": (True, "bool", None, None),              # F26: s0, the encyclopedia queries and the fetch start while the photo sheets are read
    "ai_parallel_finish": (True, "bool", None, None),            # F7: background, music and pronounce run at the same time
    "ai_word_target_bias": (0.12, "float", 0.0, 0.4),            # F4: the share by which the word target GIVEN to the writer is lowered, only for a topic video of about 1 to 1.5 minutes (measured: it writes 1.38x the count there; 1.06x at 3 minutes and on target in short-form, which are not lowered; photo videos not measured, not lowered). 0 = off. The length checks keep the true target
    "ai_sentence_trim": (True, "bool", None, None),              # F4: a beat over the word limit is cut at a sentence end instead of at word 70
    "ai_schema_prose_off": (False, "bool", None, None),          # F14: the beat-sheet prompt no longer spells out the JSON shape that the output schema enforces (the meaning of each field stays). OFF: it saves about 130 input tokens a call (USD 0.0003) and 3 replays at 3 minutes wrote 323 to 349 words against 357 and 414 with the shape: not told apart from noise, so it waits for the eval set
    "ai_s1_cache_staged_only": (True, "bool", None, None),       # F25: the beat-sheet prefix is written to the prompt cache only for a video written in sections (the later sections read it); a single-call video pays no cache surcharge
    "ai_skip_encyclopedia_personal": (True, "bool", None, None), # F23: no encyclopedia notes for a personal story made from the person's own photos and videos (the same rule that already skips web research: engine/researcher.skip_reason)
    # ---- R359 (docs/MIX_LOOK_R359.md "Generosity"): more and better stock candidates. 0 = today's number (the code default); the proposed values are in the doc. No deploy: `plans_admin.py config set stock_clip_pool 16`
    "stock_clip_pool": (0.0, "float", 0.0, 24.0),                # R359: footage candidates the reviewer sees per scene (today 12): 12 to 24; 0 = 12
    "stock_clip_tries": (0.0, "float", 0.0, 6.0),                # R359: downloads + strict checks tried per footage scene before it falls back to a photo (today 3): 3 to 6; 0 = 3
    "stock_verify_min_score": (0.0, "float", 0.0, 7.0),          # R359: the strict footage check's pass score (today 7 of 10): 5 or 6 lets a clearly related clip through; 0 = 7
    "stock_photo_pool": (0.0, "float", 0.0, 10.0),               # R359: photo candidates the reviewer is shown per photo (today 6): 6 to 10; 0 = 6
    "stock_images_per_minute": (0.0, "float", 0.0, 16.0),        # R359: stock photographs per video minute (today 10): 10 to 16; 0 = 10
    # ---- R377 (docs/VIDEO_MATTING_R344.md, section 8): the pale fringe of the old wall around a cut-out person. 0 = the code default; 0.01 = off. No deploy: `plans_admin.py config set cutout_edge_choke_px 1.5`
    "cutout_edge_choke_px": (0.0, "float", 0.0, 4.0),            # R377: px the person's mask is pulled in from the model's edge at working size (default 1.0); 0 = 1.0
    "cutout_edge_decontam": (0.0, "float", 0.0, 1.0),            # R377: 0..1 how far the edge pixels are decided by their own colour (wall or person; default 1.0); 0 = 1.0
    # ---- R491 (docs/CUTOUT_QUALITY_R491.md): the better person cut-out. None = the stage default (PLANS_CUTOUT_V2_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs; the plan step writes it into the split layer (`matte: v2`), so the render chunks of one video all decide the same way. No deploy: `plans_admin.py config set cutout_v2_on true`
    "cutout_v2_on": (None, "bool", None, None),                  # R491: `cutout=person` uses Google's multiclass selfie model (Apache-2.0, bundled, 16 MB) instead of the 250 KB one, drops small background islands, fills pin holes, and reads the edge from the picture (guided filter). No paid call; about 3x the mask's compute (still inside the cut-out's credit line, see the doc). Off: the mask of before, byte for byte
    # ---- R521 (docs/PICTURES_CHOICE_BUILD_R521.md, the R519 design the owner approved on 4 Dec 2026): the creator's picture choice. None = the stage default (PLANS_PICTURES_CHOICE_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs (common/ai_knobs.py)
    "pictures_choice_on": (None, "bool", None, None),            # R521: True: Pictures On / Off / Auto (common/pictures_choice.py): the form field `pictures`, the Real tile, Mix, stock ingredients, attached media and the words set it; On = a picture floor checked in the beat-sheet repair rounds (1 in 2, 2 in 3 for visual topics), generic labelled clips in web videos, an illustrations price line for accounts that can generate; Off = no photographs, clips or generated pictures (our drawn graphics stay); Auto = On for every real-look topic except a short code list. False: today's planner, byte for byte
    # ---- R536 (docs/ANIMATION_SETS_BUILD_R538.md, the R536 design the owner approved on 4 Dec 2026): two animation sets, Cartoon and Presenters. None = the stage default (PLANS_ANIMATION_SETS_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs (common/ai_knobs.py)
    "animation_sets_on": (None, "bool", None, None),             # R536: True: the request field `cast_set` (cartoon | presenters), the Auto rule between the two sets (words asking for animated characters, then the topic), the per-set cast, partners and Background lists (drawn places for Cartoon, rooms for Presenters; Automatic never mixes them). False: today's behaviour, byte for byte
    "ai_describe_schema": (True, "bool", None, None),            # F18: the clip description on upload is asked for with an output schema and thinking off (no broken JSON, no paid retry)
    # ---- R317 (docs/BOARD_SCENES_ANY_VIDEO_R317.md): hand-drawn board scenes inside a general video. Travels with the `ai_*` knobs (common/ai_knobs.py). No deploy: `plans_admin.py config set board_scenes_in_any_video false`
    "board_scenes_in_any_video": (True, "bool", None, None),     # R317: True: the scene menu of a general (real-look) video of a minute or more has the board entry; the beats that choose it go through the board step, inside deterministic limits (engine/board_scenes.py), and fall back to a normal scene when it fails. False: a board exists only in a whiteboard video, as before
    # ---- R424 (docs/MEDIA_INVARIANT_R424.md): a scene that needs a picture never renders as a bare text card. None = the stage default (PLANS_MEDIA_INVARIANT_DEFAULT / PLANS_TEXT_BACKDROPS_DEFAULT: "1" on QA, "0" in production until the lead flips them). Travel with the `ai_*` knobs. No deploy: `plans_admin.py config set media_invariant_on true`
    "media_invariant_on": (None, "bool", None, None),            # R424 S1/S2: the pre-render check lists every picture scene without verified media (before any render money is spent) and repairs it without a model: a place becomes the map element, else it merges with a neighbour's verified picture, else it carries a real backdrop. Off: today's timeline (a missing picture becomes a title card)
    "text_backdrops_on": (None, "bool", None, None),             # R424 S3: a real, darkened, blurred background (the video's own verified media, else a shipped 3D loop, else a moving procedural one) under title, quote, stat, definition, list, table, timeline, chart and kinetic-text scenes. Off: today's pale backgrounds, byte for byte
    # ---- R426 (docs/STYLE_ROW_R426.md): the Style row (auto | editorial | documentary | social) and its overlay vocabulary. None = the stage default (PLANS_VISUAL_STYLE_DEFAULT: "1" on QA, "0" in production). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set visual_style_on true`
    "visual_style_on": (None, "bool", None, None),               # R426: the visual style of a no-upload video (glass panels under lists, lower thirds on pictures, chapter headers, kickers, title layouts) and `capabilities.visual_style.available`. Off: today's look, byte for byte
    # ---- R427 (docs/SOURCING_V2_R427.md): more real, correctly licensed pictures for videos with no upload. sourcing_v2_on: None = the stage default (PLANS_SOURCING_V2_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set sourcing_v2_on true`
    "upload_optimise_on": (None, "bool", None, None),            # R435 (docs/UPLOAD_OPTIMISE_R435.md): True: `capabilities.upload_optimise.available` and the apps may make a smaller copy of a video attached to ONE Create before sending it (My media uploads stay the original). None = the stage default (PLANS_UPLOAD_OPTIMISE_DEFAULT: "1" on QA, "0" in production until the lead flips it). Pure client behaviour: the engine, the quote and the price never read it. No deploy: `plans_admin.py config set upload_optimise_on true`
    "sourcing_v2_on": (None, "bool", None, None),                # R427 S4/S5: a picture is looked for in this order: our catalog, Wikipedia/Wikimedia Commons by the NAMED thing in the scene (machine-readable licence, author kept), Openverse with relaxed filters and 2-3 deterministic query variants, the other stock sources; the reviewer stays the gate. Off: today's search, byte for byte
    # ---- R432 (docs/TEXT_CONTRAST_R432.md): text over a picture is always readable. None = the stage default (PLANS_TEXT_CONTRAST_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set text_contrast_on true`
    "text_contrast_on": (None, "bool", None, None),             # R432: the big word, the credit line and dynamic mode's pop texts over a photograph or clip get a measured contrast guarantee (WCAG 4.5:1, 3:1 for large text): a soft local scrim, a frosted blur where the picture is busy, the big word in the calmest third. No paid call. Off: today's frames, byte for byte
    # ---- R434 (docs/SKETCHBOARD_LAYOUT_R434.md): the sketchboard layout v3 (one stable, larger stage for every sketchboard video, with a cast and without; the shoes turned to the front). None = the stage default (PLANS_SKETCHBOARD_V3_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set sketchboard_layout_v3_on true`
    "sketchboard_layout_v3_on": (None, "bool", None, None),      # R434: a video that is mostly boards (whiteboard scenes, or cartoon scenes with a board) is laid out by engine/sketchboard_layout.py: characters of ONE size on one baseline at the bottom, one larger board, front-facing shoes; no cast: a larger board box. Off: today's layout, byte for byte
    # ---- R436 (docs/PRESENTER_CHARACTERS_R436.md): the five human presenters of the corporate-illustration family are HIDDEN until the owner approves them. None = the stage default (PLANS_PRESENTER_HUMANS_DEFAULT: "1" on QA, "0" in production). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set presenter_humans_on true`
    "presenter_humans_on": (None, "bool", None, None),           # R436: a request may name amara, elena, daniel, kenji or samuel (`presenter`, `cast`) only while this is on; off: refused as an unknown value, not listed in capabilities, never cast by topic
    # ---- R437 (docs/PRESENTER_BACKDROPS_R437.md): five business-casual photo-like backdrops for the presenter and sketchboard videos (open office, glass meeting room, home office, co-working loft, neutral studio), hidden from the catalog until the owner approves. None = the stage default (PLANS_PRESENTER_BACKDROPS_DEFAULT: "1" on QA, "0" in production). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set presenter_backdrops_on true`
    # ---- R485 (docs/BACKGROUND_PICKER_R485.md): the creator chooses the stage background. None = the stage default (the picker follows PLANS_PRESENTER_BACKDROPS_DEFAULT: on QA, off in production; the own picture is off everywhere until the lead confirms its price rule)
    "stage_background_on": (None, "bool", None, None),      # R485: Create offers the Background choice (Automatic, the five backdrops) and the request field `backdrop` is accepted
    "custom_background_on": (None, "bool", None, None),     # R485: "My own picture" as the background (one photo review call per video: counted as one attached picture)
    "presenter_backdrops_on": (None, "bool", None, None),   # R437: the catalog offers the presenter backdrops (common/vector_catalog.load_index lists them only with this knob); off: the catalog is exactly what it was
    # ---- R447 (docs/SCENE_I18N_R447.md): the labels engine scenes draw are in the video's language, and a definition's example/origin is shown as such only when it is one. None = the stage default (PLANS_SCENE_I18N_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set scene_i18n_on true`
    "scene_i18n_on": (None, "bool", None, None),                 # R447: scene labels (definition footer ORIGIN / EXAMPLE and the other fixed English words) in the plan's language (EN ES FR DE PT IT, else English), the definition misuse guard (engine/scene_i18n.py), the planner's definition line. No paid call. Off: today's frames and prompt, byte for byte
    # ---- R537 (docs/LANGUAGES.md "Numbers on screen"): numbers in drawn free text follow the video's language. None = the stage default (PLANS_NUMBER_LOCALISE_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy to flip: `plans_admin.py config set number_localise_on true`
    # ---- R559 (docs/BRIEF_READER_R559.md): the brief reader. None = the stage default (PLANS_BRIEF_READER_DEFAULT: "1" on EVERY stage, the owner wants it on in production). Travels with the `ai_*` knobs. Flip: `plans_admin.py config set brief_reader_on false`.
    "brief_reader_on": (None, "bool", None, None),               # R559: ONE small model call at intake splits the request into instructions (never spoken or captioned), the creator's own narration (verbatim, span found by code), the topic and the facts; it may ask up to 3 clarifying questions; a deterministic reading is the fallback; a safety net after the script removes any line that reads an instruction. common/brief_reader.py. False: everything as before
    "number_localise_on": (None, "bool", None, None),            # R537: a stat card, a big word over a picture, chart / table / timeline / map labels and kickers write their numbers the way the video's language does (engine/number_localise.py); no paid call. Off: today's timeline, byte for byte
    # ---- R431 (docs/FLOW_V2_R431.md): flow scenes (diagram) as a journey, ribbon, staircase, hub or loop, story cards or glass chips. None = the stage default (PLANS_FLOW_V2_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set flow_v2_on true`
    "flow_v2_on": (None, "bool", None, None),                    # R431: the `diagram` scene is laid out by engine/scenes/flow_v2.py (variant chosen from the content, the frame and the style by engine/flow_plan.py). Off: today's diagram, byte for byte
    # ---- R541 (docs/DIAGRAM_V3_R541.md): diagram v3. None = the stage default (PLANS_DIAGRAM_V3_ON_DEFAULT: "1" on QA, "0" in production until the lead flips it). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set diagram_v3_on true`
    "diagram_v3_on": (None, "bool", None, None),                 # R541: diagrams, versus, lists and icon rows are drawn with a hero, cards, thick tracks and the active item lit, on frosted cards over a relevant picture (engine/scenes/diagram_v3.py, engine/diagram_v3_plan.py); the planner refuses a weak diagram. Off: today's timeline and frames, byte for byte
    # ---- R556 (docs/WATERMARK_MADE_WITH_R556.md): the VideoMK lockup carries a small 'Made with' line over its word. None = the stage default (PLANS_WATERMARK_MADE_WITH_ON_DEFAULT: "1" on QA, "0" in production until the owner has seen samples). Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set watermark_made_with_on true`
    "watermark_made_with_on": (None, "bool", None, None),        # R556: the lockup of the 'videomk' mode (forced on Free, lockup style, 'moments') shows 'Made with' (the video's language) over 'VideoMK', right-aligned, smaller and lighter, same box and corner (engine/watermark.py). 'none' and 'custom' unchanged. Off: today's output, byte for byte
    "sourcing_allow_by_sa": (False, "bool", None, None),         # R427: also use CC BY-SA pictures (Openverse, Commons), credit on the frame and in the description. OFF everywhere pending counsel; only read while sourcing_v2_on is on. Never NC, never ND, never GFDL
    # ---- R428 (docs/SFX_LIBRARY_R428.md): the sound-effects library. OFF on QA and in production until the owner has listened to a sample. Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set sfx_library_on true`
    "sfx_library_on": (False, "bool", None, None),               # R428: True: a video gets a few clean library effects (a soft impact or transition at a chapter start; with the Social style also a tick, a shutter, a pin, a marker stroke, typing) at most one per 12 s, never in the first 2 s, never in loud speech, 8 dB under the speech level and ducked 12 dB under narration; Editorial style, reduced motion and "effects off" are silence. Off: the sound of today, byte for byte
    # ---- R461 (docs/FACT_CHECK_COVERAGE_R461.md): the grounding check on EVERY beat. OFF everywhere: it adds paid model calls (one Haiku call, and at most one Sonnet rewrite, per 14 beats past the first 14) and R358 wants its credit price settled first. Travels with the `ai_*` knobs. No deploy: `plans_admin.py config set grounding_all_beats_on true`.
    "grounding_all_beats_on": (False, "bool", None, None),       # R461: True: the grounding check covers every beat of the script in batches of 14 (it was: the 14 beats with the most candidates, the rest unchecked)
    # ---- docs/AI_FLOW_REDESIGN.md slices 1 and 2. Both OFF on QA and in production until the lead flips them. They travel with the `ai_*` knobs. No deploy: `plans_admin.py config set delivery_record_on true`.
    "delivery_record_on": (False, "bool", None, None),           # slice 1: True: the plan step builds the delivery record (asked, delivered, why; common/delivery.py), stores it with the plan and on the video row; GET video returns `delivery`. False: nothing is built or returned
    "creative_brief_on": (False, "bool", None, None),            # slice 2: True: the request's wishes are read ONCE into the Creative Brief (common/creative_brief.py; negation understood, background colour and motion separate), resolved with the form by code and read by every stage. False: the old keyword readers, byte for byte
    "creative_brief_model_on": (False, "bool", None, None),      # slices 3 and 4: True (and creative_brief_on true): the request reading call (common/brief_reading.py): one small structured model call beside the safety check reads the WHOLE request into the brief (evidence quote and confidence per field; kept 30 minutes for Create), the keyword rules are only its fallback, the plan step's first small call and look classifiers are answered from it (no second payment) and no small step cuts the request at 600 characters. Cost: `c_brief` on the video (margin report line; P90 guard USD 0.005). OFF until the lead has verified it on QA: `plans_admin.py config set creative_brief_model_on true`
    "enumeration_check_on": (False, "bool", None, None),         # A14 (R525): True (with creative_brief_on and degrade_ladder_on): what the creator enumerated ("six companies - Amazon, Apple, ...": a count and the named items) is read (the request reading call's `enumeration` field, about 40 more output tokens; keyword fallback EN/ES) and checked against the script inside the existing two repair rounds (another count, a named item left out, an item added; never hard), recorded in the delivery record (`enumeration`) and shown before Create ("6 companies: Amazon, Apple ..."). Script mode only records. False: byte for byte as before. No deploy: `plans_admin.py config set enumeration_check_on true`
    "degrade_ladder_on": (False, "bool", None, None),            # slice 6 (R470): True: brief problems join the two repair rounds (with creative_brief_on), the degrade ladder replaces the silent text card for charts, maps, equations and diagrams, and a valid script within 10 % of its length is delivered with a note (beyond: one more repair round, then fail and refund). engine/degrade.py. Shown to the creator only with delivery_record_on. OFF
    # ---- docs/SCRIPT_MODE.md (AI flow slice 7, R471): the creator's own text narrated as written. OFF on QA and in production until the lead flips it. No deploy: `plans_admin.py config set script_mode_on true`.
    "script_mode_on": (False, "bool", None, None),               # slice 7: True: a text the creator declares ("use my text as written", "palabra por palabra", a document marked Script, or the answer As written) is narrated word for word, split into beats by code; the length and the price follow the text (shown before Create); a text that only looks like a script gets ONE question before Create. common/script_mode.py. False: everything as before
    # ---- docs/NARRATION_PACE.md (AI flow slice 8): No narration and Pace. OFF on QA and in production until the lead flips them. No deploy: `plans_admin.py config set <knob> true`.
    "narration_off_on": (False, "bool", None, None),             # slice 8: True: "No narration" is offered (the last item of the Voice list, `voice: "none"`) and understood in words ("no voiceover", "sin narración"): music and pictures only, the captions carry the words (forced on), the length is the reading time of the script; same credit price. False: "not possible yet", as before
    "pace_on": (False, "bool", None, None),                      # slice 8: True: Pace (slower / normal / faster) is offered under Voice and understood in words ("slowly", "despacio"); the speech is time-stretched by about 15 % (pitch kept) and every length, word time and caption is measured on the stretched audio. False: "not possible yet", the speaking speed is fixed as before
    # ---- docs/MAKE_ANOTHER.md (W3.2, R480): the same finished video in another shape or language from its stored plan (no planning call; a new shape is a render, a new language one translation call
    # and new speech). OFF on QA and in production until the lead flips it; the apps then offer the plain shortcut (Create opened with the same request). No deploy: `plans_admin.py config set video_reuse_on true`.
    "video_reuse_on": (False, "bool", None, None),               # W3.2: True: the watch page's "Make another" offers the reuse with its own price (POST .../videos/quote `reuse_of`, POST .../videos/generate `reuse`). False: the shortcut only
    "reuse_render_units_per_minute": (2.4, "float", 0.1, 100.0), # W3.2 (R358): reference credits per started minute of a reuse at 720p/1080p: render P90 0.0290 + pictures found again P90 0.0056 = USD 0.0346 / 0.015 (docs/MAKE_ANOTHER.md section 3)
    "reuse_render_4k_units_per_minute": (23.4, "float", 1.0, 1000.0),   # W3.2 (R358): the same at 4K: render P90 0.3442 + 0.0056 = USD 0.3498 / 0.015
    "reuse_language_units_per_minute": (3.5, "float", 0.1, 100.0),      # W3.2 (R358): a new language adds speech P90 0.0212 + translation 0.0150 x 2 (one repair call) = USD 0.0512 / 0.015 per started minute of 1.25 x the length
    "reuse_fixed_units": (1.4, "float", 0.0, 100.0),             # W3.2 (R358): per reuse: the untracked steps USD 0.02 + the safety check of translated words P90 0.00043 = USD 0.0204 / 0.015
    # W3.3 (docs/CLIP_SHORTS.md): "Make shorts" from a finished recording-led video. OFF until the lead flips it (`plans_admin.py config set clip_shorts_on true`): the watch page then offers it.
    "clip_shorts_on": (False, "bool", None, None),               # W3.3: True: POST .../videos/quote `shorts_of` proposes the moments (one selection call per video, kept on its row), POST .../videos/generate `shorts` makes the ticked ones
    "shorts_render_units_per_minute": (1.6, "float", 0.1, 100.0),   # W3.3 (R358): reference credits per started minute of a short at 720p/1080p: recording-led render P90 USD 0.0233 a started minute (n 17) / 0.015
    "shorts_render_4k_units_per_minute": (6.5, "float", 1.0, 1000.0),   # W3.3 (R358): the same at 4K: worst row 0.0741 x 1.3 (n 3) = 0.0964 / 0.015
    "shorts_fixed_units": (1.4, "float", 0.0, 100.0),            # W3.3 (R358): per short: the untracked steps USD 0.02 (plan, timeline, finalize with the closing card) / 0.015
    "shorts_select_units": (1.5, "float", 0.0, 100.0),           # W3.3 (R358): per make: the selection call, Sonnet low, USD 0.0137 for 10 minutes measured -> 12 minutes x 1.3 = 0.0214 / 0.015
    # ---- R500 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md): the short-form English/Spanish word budget at the MEASURED speaking rate (the flat +15 % failed its QA check, deploy log 04c). OFF on QA and in production until the lead has deployed it and run the paid check of the doc. No deploy to flip: `plans_admin.py config set short_budget_up_on true`.
    "short_budget_up_on": (False, "bool", None, None),           # R500: True: a short-form (15, 30, 45 s) English or Spanish video with no uploaded photos is counted at the measured rate of short explainers (engine/plan.SHORT_WORDS_PER_S en 3.15 since the round 5 QA re-check, es 3.2 words a second, x the pace) for SHORT_SPEECH_SHARE (0.80) of the length (30 s: 75 words in English, 76 in Spanish, instead of 58), the length checks use the same number and Sergio/Carlos are not lengthened; the speech then fills about 0.8 of the asked length instead of 0.66 to 0.70. The video length is unchanged (the timeline still stretches to it and fit_script still cuts past 3 %). False: the budget of before, byte for byte
    # ---- R509 (docs/INTAKE_AND_SAFETY.md "Two stages when the model check is down"): the safety judge. OFF until the lead flips it (`plans_admin.py config set safety_judge_on true`); off = the deterministic fallback of before, byte for byte.
    "safety_judge_on": (False, "bool", None, None),             # R509: True: a request the deterministic screen flags while the model check is down is decided in two stages (common/safety_judge.py): catastrophic phrases stop (and hold) by the rule; the rest go to one small structured judge call (ok -> goes on, refuse_soft -> polite refusal with no record, zero_tolerance -> stop and hold after the second opinion); judge unavailable -> polite refusal, never a hold on a keyword alone
    # ---- R523 (docs/GUARDRAILS_DESIGN.md): Amazon Bedrock Guardrails (Standard tier) as the multilingual first stage. All OFF until the lead has deployed the guardrail and flips them (`plans_admin.py config set <knob> true`).
    "guardrails_on": (False, "bool", None, None),                # R523: True: every request text (prompt, answers, attached document sample, clip descriptions) is also read by the guardrail (source INPUT, in parallel with the model check); a hit is never acted on alone: it goes to the safety judge (common/safety_judge.py) and only a judge verdict confirmed by the second opinion holds an account; with the guardrail answering, the multilingual keyword rules no longer run (only the minimal English/Spanish rules and the catastrophic phrases when the guardrail is unreachable). False: today's check, byte for byte
    "guardrails_shadow_on": (False, "bool", None, None),         # R523: True (and guardrails_on False): the guardrail is called and what it WOULD do is logged (GUARDRAIL_SHADOW, categories only), nothing acts on it; calibration on real traffic. Costs about USD 0.0003 a request
    "guardrails_output_on": (False, "bool", None, None),         # R523: True: the finished plan (narration, on-screen texts, titles, picture queries and prompts) is read by the guardrail (source OUTPUT) before speech, search and render; a flagged scene gets ONE rewrite (never in script mode), still flagged -> the video fails with the polite refusal and is refunded; never a strike or hold
    "guardrails_output_shadow_on": (False, "bool", None, None),  # R523: True (and guardrails_output_on False): the plan is read and the result logged (GUARDRAIL_OUTPUT_SHADOW), nothing acts on it
}
CADENCES = ("daily", "weekly")
PRICING_MODELS = ("v1", "v2")
LOOK_IDS = ("auto", "real", "whiteboard", "cartoon")   # the same ids as common/look_choice.LOOKS (kept here so plans stays import-light)

_cache: Dict[str, Any] = {"at": 0.0, "raw": None}
_override: Optional[Dict[str, Any]] = None
_ssm = None


def unlimited_stt_seconds() -> int:
    """The daily dictation ceiling of unlimited test accounts: ONE number for the dictation service and for what capabilities show."""
    return int(os.environ.get("UNLIMITED_DAILY_STT_SECONDS", "7200"))


def enabled() -> bool:
    return os.environ.get("PLANS_ENABLED", "0") == "1"


def set_config(values: Optional[Dict[str, Any]]) -> None:
    """Tests and scripts: use these raw values instead of the SSM parameter (None: back to the parameter)."""
    global _override
    _override = values
    _cache.update({"at": 0.0, "raw": None})


def _coerce(name: str, value: Any) -> Any:
    """The clean value of one knob, or raises ValueError. Used for the stored parameter (bad -> default) and by the admin script (bad -> refused)."""
    default, kind, lo, hi = KNOBS[name]
    if kind == "bool":
        if value is None and default is None:
            return None
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "1", "on", "yes", "false", "0", "off", "no"):
            return value.strip().lower() in ("true", "1", "on", "yes")
        raise ValueError(f"{name} must be true or false")
    if kind in ("int", "float"):
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a number")
        try:
            v = int(value) if kind == "int" else float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number") from None
        if kind == "int" and float(value) != v:
            raise ValueError(f"{name} must be a whole number")
        if not (lo <= v <= hi):
            raise ValueError(f"{name} must be from {lo} to {hi}")
        return v
    if kind == "resolution":
        if value not in RESOLUTION_ORDER:
            raise ValueError(f"{name} must be one of {', '.join(RESOLUTION_ORDER)}")
        return value
    if kind == "pricing_model":
        if value not in PRICING_MODELS:
            raise ValueError(f"{name} must be one of {', '.join(PRICING_MODELS)}")
        return value
    if kind == "price_floor":
        if value not in ("off", "on"):
            raise ValueError(f"{name} must be off or on")
        return value
    if kind == "price_floor_table":
        from common import price_floor
        return price_floor.clean_table(value)
    if kind == "cartoon_layout":
        if value not in ("v1", "v2"):
            raise ValueError(f"{name} must be v1 or v2")
        return value
    if kind == "media_mode":
        if value not in ("eager", "lazy"):
            raise ValueError(f"{name} must be eager or lazy")
        return value
    if kind == "cancel_policy":
        if value not in ("full", "staged"):
            raise ValueError(f"{name} must be full or staged")
        return value
    if kind == "stage_shares":
        from common import stage_cancel
        if isinstance(value, str):   # the admin script passes JSON text
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError(f"{name} must be a JSON object") from None
        if not isinstance(value, dict):
            raise ValueError(f"{name} must be an object")
        return stage_cancel.clean_shares(value)
    if kind == "url":
        v = str(value or "").strip().rstrip("/")
        if v and not (v.startswith("https://") and " " not in v and len(v) <= 300):
            raise ValueError(f"{name} must be an https address or empty")
        return v
    if kind == "price_options":
        if isinstance(value, str):   # the admin script passes JSON text
            try:
                value = json.loads(value or "{}")
            except ValueError:
                raise ValueError(f"{name} must be a JSON object") from None
        if not isinstance(value, dict):
            raise ValueError(f"{name} must be an object")
        out: Dict[str, Any] = {}
        for plan, by_interval in value.items():
            if plan not in PRICES_USD or not isinstance(by_interval, dict):
                raise ValueError(f"{name}: unknown plan {plan!r} (use {', '.join(PRICES_USD)})")
            for interval, by_cur in by_interval.items():
                if interval not in PRICE_INTERVALS or not isinstance(by_cur, dict):
                    raise ValueError(f"{name}: {plan} interval must be monthly or yearly")
                for cur, minor in by_cur.items():
                    if cur not in PRICE_CURRENCIES:
                        raise ValueError(f"{name}: currency must be one of {', '.join(PRICE_CURRENCIES)}")
                    if isinstance(minor, bool) or not isinstance(minor, int) or not (100 <= minor <= 10_000_000):
                        raise ValueError(f"{name}: {plan} {interval} {cur} must be a whole number of minor units (pence, cents) from 100 to 10000000")
                    out.setdefault(plan, {}).setdefault(interval, {})[cur] = minor
        return out
    if kind == "tax_mode":
        if value not in ("stripe_tax", "managed"):
            raise ValueError(f"{name} must be stripe_tax or managed")
        return value
    if kind == "cadence":
        if value not in CADENCES:
            raise ValueError(f"{name} must be one of {', '.join(CADENCES)}")
        return value
    if kind == "eta_cal":
        from common import eta
        if not isinstance(value, dict) or len(json.dumps(value, default=str)) > 3000:
            raise ValueError(f"{name} must be an object")
        scale = eta.clean_cal(value)
        n = value.get("n") if isinstance(value.get("n"), dict) else {}
        return {"v": 1, "at": str(value.get("at") or "")[:32], "n": {b: int(n.get(b) or 0) for b in scale}, "scale": scale} if scale else {}
    if kind == "looks":
        if isinstance(value, str):
            value = [x for x in value.replace(",", " ").split() if x]
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError(f"{name} must be a list of looks")
        ids = [x.strip().lower() for x in value]
        bad = [x for x in ids if x not in LOOK_IDS]
        if bad:
            raise ValueError(f"{name} must be a list of: {', '.join(LOOK_IDS)}")
        return sorted(set(ids))
    if kind == "cutouts":
        if isinstance(value, str):
            value = [x for x in value.replace(",", " ").split() if x]
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value) or any(x.strip().lower() not in ("key", "person") for x in value):
            raise ValueError(f"{name} must be a list of: key, person")
        return sorted(set(x.strip().lower() for x in value))
    if kind == "template_ids":   # R393: template ids (lowercase letters, digits, _)
        if isinstance(value, str):
            value = [x for x in value.replace(",", " ").split() if x]
        if not isinstance(value, list) or len(value) > 50 or not all(isinstance(x, str) and re.match(r"^[a-z][a-z0-9_]{1,39}$", x.strip().lower()) for x in value):
            raise ValueError(f"{name} must be a list of template ids")
        return sorted({x.strip().lower() for x in value})
    if kind == "users":
        if isinstance(value, str):
            value = [x for x in value.replace(",", " ").split() if x]
        if not isinstance(value, list) or len(value) > 10 or not all(isinstance(x, str) and 8 <= len(x) <= 80 and all(c.isalnum() or c in "-_:." for c in x) for x in value):
            raise ValueError(f"{name} must be a list of at most 10 account ids")
        return sorted(set(value))
    if kind == "domains":
        if isinstance(value, str):
            value = [x for x in value.replace(",", " ").split() if x]
        if not isinstance(value, list) or len(value) > 2000 or not all(isinstance(x, str) and 3 <= len(x) <= 253 and "." in x and "@" not in x for x in value):
            raise ValueError(f"{name} must be a list of domain names")
        return sorted({x.strip().lower() for x in value})
    raise ValueError(name)


def clean_config(raw: Any) -> Dict[str, Any]:
    out = {k: (list(v[0]) if isinstance(v[0], list) else dict(v[0]) if isinstance(v[0], dict) else v[0]) for k, v in KNOBS.items()}
    for k, v in (raw.items() if isinstance(raw, dict) else []):
        if k in KNOBS:
            try:
                out[k] = _coerce(k, v)
            except ValueError as e:
                logger.error("PLANS_CONFIG_INVALID %s (the default is used)", e)
    if out["require_device_proof"] is None:
        out["require_device_proof"] = os.environ.get("PLANS_REQUIRE_DEVICE_PROOF_DEFAULT", "1") != "0"   # unset: the strict answer
    for knob, env in (("media_invariant_on", "PLANS_MEDIA_INVARIANT_DEFAULT"), ("text_backdrops_on", "PLANS_TEXT_BACKDROPS_DEFAULT"), ("maps_v2_on", "PLANS_MAPS_V2_DEFAULT"), ("visual_style_on", "PLANS_VISUAL_STYLE_DEFAULT")):   # (R425: maps_v2_on the same way)   # R424: unset = the stage default; no variable at all = off (production, tests, scripts)
        if out[knob] is None:
            out[knob] = os.environ.get(env, "0") == "1"
    if out["text_contrast_on"] is None:   # R432: the same, as a statement of its own (the stage default PLANS_TEXT_CONTRAST_DEFAULT: "1" on QA, "0" in production)
        out["text_contrast_on"] = os.environ.get("PLANS_TEXT_CONTRAST_DEFAULT", "0") == "1"
    if out["sketchboard_layout_v3_on"] is None:   # R434: the same, as a statement of its own (the stage default PLANS_SKETCHBOARD_V3_DEFAULT: "1" on QA, "0" in production)
        out["sketchboard_layout_v3_on"] = os.environ.get("PLANS_SKETCHBOARD_V3_DEFAULT", "0") == "1"
    if out["presenter_humans_on"] is None:   # R436: the same, as a statement of its own (the stage default PLANS_PRESENTER_HUMANS_DEFAULT: "1" on QA, "0" in production)
        out["presenter_humans_on"] = os.environ.get("PLANS_PRESENTER_HUMANS_DEFAULT", "0") == "1"
    if out["stage_background_on"] is None:   # R485: the Background choice follows the stage default of the backdrops it offers
        out["stage_background_on"] = os.environ.get("PLANS_PRESENTER_BACKDROPS_DEFAULT", "0") == "1"
    if out["custom_background_on"] is None:   # R485: off until set (a paid review call: R358)
        out["custom_background_on"] = False
    if out["presenter_backdrops_on"] is None:   # R437: the same, as a statement of its own (the stage default PLANS_PRESENTER_BACKDROPS_DEFAULT: "1" on QA, "0" in production)
        out["presenter_backdrops_on"] = os.environ.get("PLANS_PRESENTER_BACKDROPS_DEFAULT", "0") == "1"
    if out["cutout_v2_on"] is None:   # R491: the same, as a statement of its own (the stage default PLANS_CUTOUT_V2_DEFAULT: "1" on QA, "0" in production)
        out["cutout_v2_on"] = os.environ.get("PLANS_CUTOUT_V2_DEFAULT", "0") == "1"
    if out["pictures_choice_on"] is None:   # R521: the same, as a statement of its own (the stage default PLANS_PICTURES_CHOICE_DEFAULT: "1" on QA, "0" in production)
        out["pictures_choice_on"] = os.environ.get("PLANS_PICTURES_CHOICE_DEFAULT", "0") == "1"
    if out["animation_sets_on"] is None:   # R536: the same, as a statement of its own (the stage default PLANS_ANIMATION_SETS_DEFAULT: "1" on QA, "0" in production)
        out["animation_sets_on"] = os.environ.get("PLANS_ANIMATION_SETS_DEFAULT", "0") == "1"
    if out["scene_i18n_on"] is None:   # R447: the same, as a statement of its own (the stage default PLANS_SCENE_I18N_DEFAULT: "1" on QA, "0" in production)
        out["scene_i18n_on"] = os.environ.get("PLANS_SCENE_I18N_DEFAULT", "0") == "1"
    if out["plan_abuse_guard_on"] is None:   # R548: the stage default (PLANS_PLAN_ABUSE_GUARD_DEFAULT: "1" on QA, "0" in production)
        out["plan_abuse_guard_on"] = os.environ.get("PLANS_PLAN_ABUSE_GUARD_DEFAULT", "0") == "1"
    if out["never_zero_on"] is None:   # R551: the stage default (PLANS_NEVER_ZERO_DEFAULT: "1" on every stage, the owner wants it on in production)
        out["never_zero_on"] = os.environ.get("PLANS_NEVER_ZERO_DEFAULT", "0") == "1"
    if out["plan_first_cycle_weekly"] is None:   # R548: the same (PLANS_FIRST_CYCLE_WEEKLY_DEFAULT)
        out["plan_first_cycle_weekly"] = os.environ.get("PLANS_FIRST_CYCLE_WEEKLY_DEFAULT", "0") == "1"
    if out["brief_reader_on"] is None:   # R559: the stage default (PLANS_BRIEF_READER_DEFAULT: "1" on every stage)
        out["brief_reader_on"] = os.environ.get("PLANS_BRIEF_READER_DEFAULT", "0") == "1"
    if out["number_localise_on"] is None:   # R537: the same, as a statement of its own (the stage default PLANS_NUMBER_LOCALISE_DEFAULT: "1" on QA, "0" in production)
        out["number_localise_on"] = os.environ.get("PLANS_NUMBER_LOCALISE_DEFAULT", "0") == "1"
    if out["upload_optimise_on"] is None:   # R435: the same, as a statement of its own (the stage default PLANS_UPLOAD_OPTIMISE_DEFAULT: "1" on QA, "0" in production)
        out["upload_optimise_on"] = os.environ.get("PLANS_UPLOAD_OPTIMISE_DEFAULT", "0") == "1"
    if out["sourcing_v2_on"] is None:   # R427: the same, as a statement of its own (the stage default PLANS_SOURCING_V2_DEFAULT: "1" on QA, "0" in production)
        out["sourcing_v2_on"] = os.environ.get("PLANS_SOURCING_V2_DEFAULT", "0") == "1"
    if out["flow_v2_on"] is None:   # R431: the same, as a statement of its own (the stage default PLANS_FLOW_V2_DEFAULT: "1" on QA, "0" in production)
        out["flow_v2_on"] = os.environ.get("PLANS_FLOW_V2_DEFAULT", "0") == "1"
    if out["diagram_v3_on"] is None:   # R541: the same (the stage default PLANS_DIAGRAM_V3_ON_DEFAULT: "1" on QA, "0" in production)
        out["diagram_v3_on"] = os.environ.get("PLANS_DIAGRAM_V3_ON_DEFAULT", "0") == "1"
    if out["watermark_made_with_on"] is None:   # R556: the same (the stage default PLANS_WATERMARK_MADE_WITH_ON_DEFAULT: "1" on QA, "0" in production)
        out["watermark_made_with_on"] = os.environ.get("PLANS_WATERMARK_MADE_WITH_ON_DEFAULT", "0") == "1"
    return out


def _read_raw() -> Dict[str, Any]:
    global _ssm
    name = os.environ.get("PLANS_CONFIG_PARAM")
    if not name:
        return {}
    if _ssm is None:
        import boto3
        _ssm = boto3.client("ssm")
    try:
        return json.loads(_ssm.get_parameter(Name=name)["Parameter"]["Value"] or "{}")
    except _ssm.exceptions.ParameterNotFound:   # never set: every default (the admin script creates the parameter on the first `config set`)
        return {}


def config(now: Optional[float] = None) -> Dict[str, Any]:
    """The knobs, cleaned. Cached for PLANS_CONFIG_TTL seconds (default 60) per warm function; a read failure keeps the last good values (or the defaults)."""
    if _override is not None:
        return clean_config(_override)
    now = time.time() if now is None else now
    ttl = float(os.environ.get("PLANS_CONFIG_TTL", "60"))
    if _cache["raw"] is None or now - _cache["at"] > ttl:
        try:
            _cache["raw"] = _read_raw()
        except Exception:   # noqa: BLE001 - the knobs must never stop a request
            logger.exception("PLANS_CONFIG_READ_FAILED (keeping %s)", "the last good values" if _cache["raw"] is not None else "the defaults")
            _cache["raw"] = _cache["raw"] if _cache["raw"] is not None else {}
        _cache["at"] = now
    return clean_config(_cache["raw"])


# ----------------------------------------------------------------------------- rights
def rights(plan: str, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What `plan` may do now: the definition, with the Free plan's length and resolution taken from the knobs."""
    out = dict(PLANS.get(plan) or PLANS["free"])
    out["resolutions"], out["watermark_modes"] = list(out["resolutions"]), list(out["watermark_modes"])
    cfg = config() if cfg is None else cfg
    out["photos_per_video"] = min(TECHNICAL_MAX_PHOTOS, int(cfg.get(f"photos_per_video_{out['id']}", KNOBS[f"photos_per_video_{out['id']}"][0])))   # R230: from the runtime knobs
    day_knob = cfg.get(f"video_clips_per_day_{out['id']}")   # R243: a runtime number for the daily clip analyses, when one is set
    if day_knob is not None:
        out["video_clips_per_day"] = int(day_knob)
    out["credits_per_month"], out["credits_cap"] = scaled(out["credits_per_month"], cfg), scaled(out["credits_cap"], cfg)   # R248: the plan table is in today's credits; the ledger scale (knob credit_scale, 1 until the migration) applies at read time
    out["video_clips_per_video"] = out["photos_per_video"]   # R230: photos and videos share ONE total per video (the owner: "the same number in total, any number"); the clips' own per-video table is gone
    out["lv_enabled"], out["lv_jobs_per_day"] = bool(cfg.get(f"lv_enabled_{out['id']}", True)), int(cfg.get(f"lv_jobs_per_day_{out['id']}", KNOBS[f"lv_jobs_per_day_{out['id']}"][0]))   # R222: long videos by plan, from the runtime knobs
    if out["id"] == "free":
        out["max_seconds"] = int(cfg["free_max_seconds"])
        if os.environ.get("FIRST_VIDEO_POLICY", "0") == "1":   # R196 (owner, 29 Nov 2026): where the first-video policy is on, EVERY Free video is at most 45 s asked (the finished video is about 3 s longer, so never over a minute); Pro 60 s and up
            out["max_seconds"] = FREE_POLICY_MAX_SECONDS
        top = RESOLUTION_ORDER.index(cfg["free_max_resolution"])
        out["resolutions"] = [r for r in RESOLUTION_ORDER if RESOLUTION_ORDER.index(r) <= top and r != "2160p"] or ["720p"]
    return out


def lowest_plan(test, cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """The cheapest plan whose rights pass `test` (what an upgrade prompt names), or None when no plan allows it."""
    for p in ORDER:
        if test(rights(p, cfg)):
            return p
    return None


def purchases_view(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """R279: what the apps and the web are told about buying, per channel. Default: nothing can be bought anywhere. `web` is true only when the switch `purchases_web_on` is on AND the pay stack's address
    (`pay_api_base`) is known, and then `api_base` says where to call. Google follows `purchases_google_on` (R280, same rule as the web). Apple follows `purchases_apple_on` (R282, same rule). `can_upgrade` (the
    mobile apps' flag) is NOT touched: the apps never learn of the web."""
    cfg = config() if cfg is None else cfg
    web = bool(cfg.get("purchases_web_on")) and bool(cfg.get("pay_api_base"))
    google = bool(cfg.get("purchases_google_on")) and bool(cfg.get("pay_api_base"))   # R280: Google Play follows its own switch, and needs the pay stack's address too
    apple = bool(cfg.get("purchases_apple_on")) and bool(cfg.get("pay_api_base"))     # R282: Apple follows its own switch, same rule (the iOS app shows its plans screen, and asks StoreKit for products, only then)
    return {"apple": apple, "google": google, "web": web, **({"api_base": str(cfg["pay_api_base"])} if (web or google or apple) else {})}


def credit_scale(cfg: Optional[Dict[str, Any]] = None) -> int:
    """The ledger scale in force (knob `credit_scale`: 1 until the x10 migration). Never below 1."""
    cfg = config() if cfg is None else cfg
    try:
        return max(1, int(cfg.get("credit_scale", 1)))
    except (TypeError, ValueError):
        return 1


def scaled(credits: Any, cfg: Optional[Dict[str, Any]] = None) -> int:
    """`credits` of the code tables (in today's credits: the plan grants and caps) in the live ledger unit."""
    return int(credits) * credit_scale(cfg)


def pricing_model(cfg: Optional[Dict[str, Any]] = None) -> str:
    cfg = config() if cfg is None else cfg
    return "v2" if cfg.get("pricing_model") == "v2" else "v1"


def usd(credits: float, cfg: Optional[Dict[str, Any]] = None) -> float:
    cfg = config() if cfg is None else cfg
    return round(float(credits) * float(cfg["cost_per_credit_usd"]), 2)


def user_tag(user: Any) -> str:
    """The first 6 hex characters of the SHA-256 of an account id: enough to follow one account through the logs, never the id itself."""
    import hashlib
    return hashlib.sha256(str(user).encode("utf-8")).hexdigest()[:6] if user else ""


def log_clip_refusal(path: str, code: str, *, user: Any = "", plan: str = "", unlimited: Optional[bool] = None, status: Optional[int] = None) -> None:
    """ONE structured log line for every refusal of a video-clip request (R209): which code, the plan, whether the account is unlimited, WHO (6 hex characters of a hash, never the id,
    never a token) and which code path said no. `unlimited` None: read the flag (a refusal is rare, so the extra read is fine; an unreadable flag is logged as false)."""
    import json
    if unlimited is None:
        try:
            from common import wallet
            unlimited = bool(user) and wallet.is_unlimited(str(user))
        except Exception:   # noqa: BLE001 - tracing never stops an answer
            unlimited = False
    logger.warning("VIDEO_CLIP_REFUSED %s", json.dumps({"code": code, "plan": plan, "unlimited": bool(unlimited), "user": user_tag(user), "path": path, **({"status": status} if status else {})}, sort_keys=True))


class PlanError(Exception):
    """A refusal by plan: HTTP status, stable `code`, the message key (common/i18n) and what the apps need for the upgrade prompt."""

    def __init__(self, code: str, key: str, *, status: int = 403, plan: str = "free", requires_plan: Optional[str] = None, feature: str = "", limit: Optional[Dict[str, Any]] = None, **params: Any):
        super().__init__(code)
        self.code, self.key, self.status, self.plan, self.requires_plan, self.feature, self.limit, self.params = code, key, status, plan, requires_plan, feature, limit or {}, params

    def body(self, locale: Optional[str]) -> Dict[str, Any]:
        from common import i18n
        names = {"plan_name": PLANS[self.requires_plan]["name"] if self.requires_plan else ""}
        key = self.key if self.requires_plan or f"{self.key}.top" not in i18n.EN else f"{self.key}.top"   # nothing to upgrade to: say only the limit
        return {"code": self.code, "message": i18n.t(key, locale, **{**names, **self.params}), "feature": self.feature, "plan": self.plan, "requires_plan": self.requires_plan,
                "limit": self.limit, "can_upgrade": PURCHASES_LIVE}


def _minutes_text(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def violations(options: Dict[str, Any], plan: str, cfg: Optional[Dict[str, Any]] = None, *, default_minutes: float = 3.0, unlimited: bool = False, user: str = "") -> Iterator[PlanError]:
    """The launcher's plan gate for one create request, as a sequence of every limit it breaks, in this stable order: length, resolution, video upload, photos and videos in total (`check_create` raises the first;
    the quote, R254, returns all of them). Changes `options` only to pick a default the plan allows.
    Length: an explicit length over the plan's longest video is refused; no length given = the server default, shortened to the plan's longest.
    Resolution: an explicit one the plan lacks is refused; none given = the default, or the plan's best when the default is above it.
    Photos: more than the plan's photos per video is refused. Premium looks: `premium_looks: true` is added for plans that have them (the engine reads it).
    `unlimited` (staff and test accounts): Max's rights, and video clips are never held by the plan table (the same rule as vidup.check and the capabilities answer, R209). `user` is only for the log line."""
    cfg = config() if cfg is None else cfg
    r = rights(plan, cfg)
    if not cfg["enforce"]:
        return
    cap = int(r["max_seconds"])
    asked = options.get("target_minutes")
    if asked is None:
        options["target_minutes"] = min(float(default_minutes), cap / 60.0)
    elif float(asked) * 60.0 > cap + 1e-6:
        need = lowest_plan(lambda x: float(asked) * 60.0 <= x["max_seconds"] + 1e-6, cfg)
        yield PlanError("plan_length", "plan.length", plan=plan, requires_plan=need, feature="length", limit={"max_seconds": cap, "max_minutes": round(cap / 60.0, 4)}, max=_minutes_text(cap))
    res = options.get("resolution")
    if res is None:
        if "1080p" not in r["resolutions"]:
            options["resolution"] = r["resolutions"][-1]
    elif res not in r["resolutions"]:
        need = lowest_plan(lambda x: res in x["resolutions"], cfg)
        yield PlanError("plan_resolution", "plan.resolution", plan=plan, requires_plan=need, feature="resolution", limit={"resolutions": r["resolutions"]}, resolution="4K" if res == "2160p" else res)
    photos = len(options.get("media") or []) + len(options.get("library_media") or [])
    clips = len(options.get("video_assets") or [])   # includes the library videos still to be prepared (prepare_media.count_pending)
    if clips and not unlimited and not r.get("video_upload", True):
        log_clip_refusal("plans.check_create", "plan_video_upload", user=user, plan=plan, unlimited=unlimited, status=403)
        yield PlanError("plan_video_upload", "plan.video_upload", plan=plan, requires_plan=lowest_plan(lambda x: x["video_upload"], cfg), feature="video_upload")
    total = photos + clips   # R230: photos and videos are ONE total; the plan's number (an unlimited/test account: only the technical maximum, never a plan cap)
    room = TECHNICAL_MAX_PHOTOS if unlimited else int(r["photos_per_video"])
    if total > room:
        above = ORDER[ORDER.index(plan) + 1:] if plan in ORDER else ORDER[1:]   # only a HIGHER plan can be offered, and only when it really allows this many (knobs may be set oddly)
        need = next((p for p in above if total <= rights(p, cfg)["photos_per_video"] and not unlimited), None)
        more = rights(need, cfg)["photos_per_video"] if need else room
        if clips:
            log_clip_refusal("plans.check_create", "plan_photos_total", user=user, plan=plan, unlimited=unlimited, status=403)
        yield PlanError("plan_photos", "plan.media" if clips else "plan.photos", plan=plan, requires_plan=need, feature="photos", limit={"photos_per_video": room}, max=room, picked=total, more=more)
    if r["premium_looks"]:
        options["premium_looks"] = True


def check_create(options: Dict[str, Any], plan: str, cfg: Optional[Dict[str, Any]] = None, *, default_minutes: float = 3.0, unlimited: bool = False, user: str = "") -> None:
    """The launcher's plan gate for one create request: raises the FIRST limit `violations` finds (PlanError, the localized 403); changes `options` only to pick a default the plan allows."""
    for e in violations(options, plan, cfg, default_minutes=default_minutes, unlimited=unlimited, user=user):
        raise e


def public_limits(r: Dict[str, Any]) -> Dict[str, Any]:
    return {"max_seconds": r["max_seconds"], "max_minutes": round(r["max_seconds"] / 60.0, 4), "resolutions": r["resolutions"], "watermark_modes": r["watermark_modes"],
            "watermark_forced": r["watermark_forced"], "storage_bytes": r["storage_bytes"], "photos_per_video": r["photos_per_video"], "priority_queue": r["priority_queue"],
            "premium_looks": r["premium_looks"], "commercial_use": r["commercial_use"], "credits_per_month": r["credits_per_month"], "rollover_months": r["rollover_months"],
            "credits_cap": r["credits_cap"], "stt_premium": r["stt_premium"], "stt_seconds_per_day": r["stt_seconds_per_day"],
            "video_upload": r["video_upload"], "video_clips_per_day": r["video_clips_per_day"], "video_clips_per_video": r["video_clips_per_video"],
            "library_videos": r["library_videos"], "library_video_bytes": r["library_video_bytes"]}


def locked(plan: str, cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """What this plan cannot do and the cheapest plan that can: the apps put that plan's name on the tile (for example 'Max' on 4K) and open the paywall there."""
    cfg = config() if cfg is None else cfg
    mine, out = rights(plan, cfg), []
    longest = mine["max_seconds"]
    for p in ORDER[ORDER.index(mine["id"]) + 1:]:
        theirs = rights(p, cfg)
        seen = {(x["feature"], str(x.get("value"))) for x in out}

        def add(feature: str, value: Any, **extra: Any) -> None:
            if (feature, str(value)) not in seen:
                out.append({"feature": feature, "value": value, "requires_plan": p, **extra})
        if theirs["max_seconds"] > longest:   # "videos longer than over_seconds, up to max_seconds, need this plan"
            add("length", theirs["max_seconds"], over_seconds=longest, max_seconds=theirs["max_seconds"])
            longest = theirs["max_seconds"]
        for res in theirs["resolutions"]:
            if res not in mine["resolutions"]:
                add("resolution", res)
        for mode in theirs["watermark_modes"]:
            if mode not in mine["watermark_modes"]:
                add("watermark", mode)
        if theirs["storage_bytes"] > mine["storage_bytes"]:
            add("storage", theirs["storage_bytes"])
        if theirs["photos_per_video"] > mine["photos_per_video"]:
            add("photos", theirs["photos_per_video"])
        for flag in ("priority_queue", "premium_looks", "commercial_use", "stt_premium"):
            if theirs[flag] and not mine[flag]:
                add(flag, True)
    return out


def price_table(plan: str, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, int]]:
    """R555: {"monthly": {"usd": 2000, "gbp": 1849}, "yearly": {...}} in minor units: the USD base from PRICES_USD plus the amounts of the knob `price_options` (a currency with no amount is simply not offered)."""
    cfg = config() if cfg is None else cfg
    extra = (cfg.get("price_options") or {}).get(plan) or {}
    return {iv: {"usd": int(round(PRICES_USD[plan][iv] * 100)), **{c: int(m) for c, m in (extra.get(iv) or {}).items() if c in PRICE_CURRENCIES}} for iv in PRICE_INTERVALS}


def catalog(cfg: Optional[Dict[str, Any]] = None, locale: Optional[str] = None) -> List[Dict[str, Any]]:
    """The three plans as the paywall needs them (ids, numbers, product ids). Prices are indicative until the stores answer."""
    cfg = config() if cfg is None else cfg
    out = []
    for p in ORDER:
        r = rights(p, cfg)
        out.append({"id": p, "name": r["name"], "rank": r["rank"], "limits": public_limits(r), **({"price_usd": PRICES_USD[p], "prices": price_table(p, cfg), "products": PRODUCTS[p]} if p in PRICES_USD else {})})
    return out
