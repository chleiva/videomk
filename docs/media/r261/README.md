# R261 mockups: Credits screen and usage reports

Design only (30 Nov 2026). Source: `src/gen.py` (HTML), `src/shoot.sh` (headless Chrome, 2x), tokens from R242/R258 (`src/style.css`) plus `src/extra.css`. Text only, no real people or titles. Numbers use the x10 ledger of R258.
Document: `docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md`.

| File | What |
|---|---|
| r261_01_credits_dark.jpg, r261_02_credits_light.jpg | Credits screen, Free account (today's real customer) |
| r261_03_credits_unlimited_dark.jpg | Unlimited (test) account, shown truthfully |
| r261_04_activity_dark.jpg, r261_05_activity_light.jpg | Usage, Activity tab (Pro preview data) |
| r261_06_receipt_dark.jpg | Receipt of a stopped video |
| r261_07_summary_dark.jpg | Usage, Summary tab |
| r261_08_web_usage_dark.jpg | Website Credits and usage page (1280 x 860) |
| r261_09_alerts_dark.jpg | Credit alerts settings and the low-balance notification |
| r261_10_export_dark.jpg | Export sheet |
| r261_11_credits_text200_dark.jpg | Credits screen at 200 % text |
| r261_12_pricing_sheet_dark.jpg | How credits are priced, with the small calculator |

Regenerate: `cd src && python3 gen.py && ./shoot.sh` (needs Google Chrome and a Python with Pillow).
