# Legal texts published on 1 December 2026 (R310)

Owner decision, 1 Dec 2026: publish the corrected texts. Pages: `/privacy`, `/terms`, `/refunds` (new), `/support`, `/delete-account`, English and Spanish (`/es/...`). "Last updated" on every page: 1 December 2026. Source: `frontend/src/data/legal/` (numbers in `facts.ts`, which now reads the generated `plan-facts.json`). Base: branch `legal-drafts` (R270, R275), merged into `r310-web-live`.

Not a lawyer's review. The open questions for the lawyer and the evidence table stay in `docs/LEGAL_SIGNOFF_2026-11-30.md`. This file lists only what was changed on the day of publishing so that each page says what the service does today (the live stage is `qa`, eu-west-1). No legal term was invented: sentences were corrected, narrowed or removed.

## 1. Drafting markers

No drafting marker, lawyer question or placeholder was visible on any built page (checked on the built HTML of all ten pages: no "draft", "open", "to confirm", "lawyer", "TODO", brackets). The markers were code comments only. Removed from the code: "R270 draft for the owner's sign-off" (five English and five Spanish files) and, in `facts.ts`, "OWNER/LEAD TO CONFIRM BEFORE PUBLISHING" (hosting) and "OPEN: ... the owner must pick one" (4K price).

## 2. Changes of substance (English and Spanish alike)

| # | Page | Draft said | Published text says | Why (what the code does today) |
|---|---|---|---|---|
| 1 | Terms 5, glance | Price list of the x10 ledger: 10 credits a minute, 12 from minute 4, 4K 60, long videos 1 a minute, attachments 1 per 7 after 20, minimum 10 | 1 credit for each started minute up to 12 minutes; 4K 3 credits a minute; attachments no extra credits; example 2 min 10 s = 3 credits (9 in 4K) | Live knobs: `pricing_model` v1, `credit_scale` 1 (`common/pricing.py`, `wallet.py`, `engine/format_options.py`). The x10 list is not switched on |
| 2 | Terms 5 | Edits charged by the list with a minimum | Edits are free; a daily limit applies | `edit_pricing_on` false; 60 edits a day |
| 3 | Terms 6, Refunds 1 | 10 seconds to cancel for free; a later cancel pays for work already started; credits for an unusable long video returned | A video you cancel while it is being made gets its credits back. The window, the partial charge and the long-video sentence are removed | No client sends `grace`; `cancel_policy` is `full`; long videos are not charged under v1 |
| 4 | Terms 6 | "welcome credits", "may get a small weekly allowance" | Today: 2 welcome credits (30 days), 4 free credits a week on the Free plan | `plan-facts.json` (generated from `plans.py`) |
| 5 | Terms 7, 8, glance; Refunds glance; Privacy 4 (Stripe row), 10; Delete "Before you delete" | Plans and purchases described as available | One sentence added in each place: paid plans and credit packs are not on sale yet; the rules apply from the day they are. Plan numbers are today's: Pro 30 credits a month, Max 120, Max cap 240 | `PURCHASES_LIVE` false; capabilities `purchases` all false; no pay stack on the stage |
| 6 | Terms 14 (Experimental), Refunds 1 | No credits-back rule | Once per account, from the video's page, within 14 days of the video being finished, the credits it cost come back; credits that had expired come back for 30 days | `experimental_refund_on` true on the stage (`common/experimental_refund.py`) |
| 7 | Terms 18, Support | Report in the apps' video menu | Also on the website (video menu) and the Report link on a shared video's page | `WatchPage.tsx`, `share/share_report.py` |
| 8 | Terms 3; Privacy glance, 15; Delete glance and section 2 | "The website has no delete button yet" | Delete account is in Settings in the apps and on the website | `SettingsPage.tsx`, `lib/account.ts` |
| 9 | Delete "Before you delete" | "The app shows a button that opens your store's subscription page before it deletes your account" | Sentence removed | Not built |
| 10 | Delete, last section; Privacy 15 | "Delete only some videos" | "Delete only some of your data": delete videos and My media items in the apps or on the website, or email hello@videomk.com and say what to delete | Owner's brief; the apps and the web have the item deletes |
| 11 | Privacy 2, 9 | "From Google we receive your name ..."; "Apple sends your name ..."; "show your name" | We do not ask Google or Apple for a name and do not collect or store one | R302: scopes `openid email`, mapping email only (`backend/social_auth.py`) |
| 12 | Privacy glance, 2 | Place: "on by default", read "on your phone"; coordinates "not kept in your video record" | Read on your device from the photo's own data and from nowhere else, only when the Settings switch is on (apps: on until turned off; website: off until turned on); rounded to about 1 km; not put in the video's plan, but they remain in the stored copy of the request (deleted with the video) and in the 90-day workflow record | `lib/exif.ts`, `lib/settings.ts`; `sf_launcher.py` keeps `request_json` with the rounded values. Code fix on the same day: the web uploader read two keys that nothing wrote, so the Settings switches had no effect on the web; it now reads the Settings keys (`lib/mediaPrefs.ts`, test added) |
| 13 | Privacy 6 | (not said) | Photos added to My media get a preview and a fingerprint; they are described and safety-checked when used in a video. Videos are checked and described at first use, not when added | `media_analysis_mode` lazy on the stage |
| 14 | Privacy 4, 7 | Phone dictation only | Phone or browser dictation (Apple, Google or the browser's maker); Better dictation from the app or the website | The web has both (`lib/dictation.ts`, `betterDictation.ts`) |
| 15 | Privacy 4 | Cohere "in our region"; OpenAI (3) and Gemini "descriptions that we write, never your content" | Cohere: AWS regions of the same part of the world (Europe). OpenAI (3) and Gemini: a generic description of a scene, written by us or by our AI from a scene of a video after names, numbers and brands are removed; never the prompt, photos, videos or account details | Bedrock geographic inference profile; on-demand library images are on (`/videomk/qa/clips/config`), built from a generalised brief (`engine/clip_brief.py`) |
| 16 | Privacy 2, 5, 12 | "We keep a record of your choice" | A record is kept when you agree; it is removed if you withdraw | `common/ai_consent.py` |
| 17 | Privacy 12, Delete | Logs 14 days; demand log "while it helps"; "Database backups (production)" | Logs 14 days for most of the service, 30 days for video uploads and long-video analysis, 3 months for the internal admin tool's logs, up to 430 days for its audit trail of staff actions; demand log up to 12 months; "Database backups, where we keep them" | Log retention per stack; `admin_stack.py` AUDIT_DAYS 400 + 30; `catalog_privacy.py` |
| 18 | Privacy 17 | Browser storage holds "a draft of the prompt" and "a note that you have seen the cookie notice" | Sign-in tokens, language, display and Create choices, Settings switches and the prompts of the videos made in this browser. No cookie notice is mentioned | `lib/prompts.ts`; the notice component is not used by any page |
| 19 | Privacy glance, 11 | "Our production servers" | "Our servers" (Ireland) | The live stage is `qa` in eu-west-1 |
| 20 | Privacy 3 | Consent for photo time and place "given by leaving the Settings switches on" | "given through the Settings switches" | Website default is off |
| 22 | Privacy 5 | Withdraw "in Settings, under AI processing" | "in Settings, under AI data use" (Spanish: "Uso de datos con IA") | The row's name in the web app and both phone apps; seen in the live Settings page |
| 21 | All | Last updated 27 November 2026 | 1 December 2026 / 1 de diciembre de 2026 | `data/legal.ts` |

Also: `/refunds` and `/es/refunds` are built, in the sitemap and in the footer (Legal column); app.videomk.com redirects `/refunds` to videomk.com.

## 3. Known gaps between the texts and the product (not fixed today)

1. Minimum age 16: stated in the Terms and the Privacy Policy; no age confirmation exists at sign-up.
2. AI permission: the apps and the website ask before content is sent; the server does not yet refuse a request without it (`ai_consent_required` off).
3. Delete page: "subscriptions bought on our website are cancelled at once when the account is deleted" describes the design; the Stripe cancel is not built. It must be built before web purchases are switched on.
4. Refund page, sections 2 to 6, and the Terms sections 7 and 8 describe purchases that are not on sale; re-read both on the day purchases go live (and the price list, if the x10 ledger is switched on).
5. Free credits on the web: the text says free credits "may differ between our apps and the website" and may be refused where we see abuse; a web account can be refused the free credits by the per-address limits.
6. The questions for the lawyer in `docs/LEGAL_SIGNOFF_2026-11-30.md` section 3 are all still open; provider "no training" statements (section 2.7 there) are not re-confirmed.
7. Spanish, privacy section 9: two sentences are in the reverse order of the English (same content).
8. "We do not use your content to train AI models": `docs/GO_LIVE_CHECKLIST_2026-11-30.md` section 5 says the AWS "AI services opt-out" policy is off for the organisation, so AWS may use narration text (Polly) and long-video sound (Transcribe) to improve those services. The published policy relies on each provider's terms and says so; the owner should switch the opt-out on (checklist item, owner approves).
