# Stripe event fixtures (R444)

Each file is one webhook event plus what Stripe would answer when the pay stack re-reads it (`stripe_now`) and what the entitlement must be afterwards (`expect`). They are written by hand from Stripe's documented object shapes for API 2025-03-31.basil (no Stripe call was made). Replace them with captures from `stripe trigger` / the Dashboard (Developers > Events, copy the JSON) once QA test keys exist; the test `tests/test_pay_stripe_fixtures_r444.py` replays whatever is in this folder in file-name order.
Ids are made up (`..QfxTest..`). `refund_*` and `dispute_*` files use their own scenario (see the test).
