#!/usr/bin/env python3
"""Writes the golden price vectors (R262): `backend/tests/fixtures/price_vectors.json`, from `common/pricing.price()` with the LAUNCH knobs of docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md section 1
(12 for 1080p minutes 4 and up; 4K is 60 a minute, flat: multiplier 6, no separate long rate, owner 30 Nov 2026). The server tests check the file against the function; the Android, iOS and web clients check their own implementation (or just their rendering of `lines`) against the same file,
so no client can disagree with the server. Pure: no AWS, no model, no network. The numbers of ex1 to ex10 are the doc's worked examples (checked by hand in tests/test_price_lines_r262.py).

  python backend/scripts/gen_price_vectors.py            # prints the file's JSON
  python backend/scripts/gen_price_vectors.py --write    # rewrites tests/fixtures/price_vectors.json
"""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "lambdas"))

from common import pricing  # noqa: E402

LAUNCH = {"credits_per_output_minute": 10.0, "credits_per_output_minute_long": 12.0, "credits_4k_per_minute_long": 60.0, "credits_4k_multiplier": 6.0, "source_free_seconds": 20, "source_minute_credits": 1.0,
          "source_min_credits": 3.0, "source_max_minutes": 240, "attachments_free": 20, "attachments_per_credit": 7.0, "quote_max_credits": 800.0}

EDGES = [   # the places where a client most easily goes wrong
    pricing._ex("e01_one_minute_exact", 1), pricing._ex("e02_one_second_over", 1.0167), pricing._ex("e03_three_minutes", 3), pricing._ex("e04_four_minutes_first_long_minute", 4),
    pricing._ex("e05_asked_more_than_twelve", 30), pricing._ex("e06_4k_three", 3, four_k=True), pricing._ex("e07_4k_four", 4, four_k=True),
    pricing._ex("e08_source_exactly_free", 1, videos=[20]), pricing._ex("e09_source_just_over_free_pays_the_minimum", 1, videos=[20.5]), pricing._ex("e10_source_2_min_pays_the_minimum", 1, videos=[120]),
    pricing._ex("e11_source_4_min", 1, videos=[240]), pricing._ex("e12_source_over_the_cap", 1, videos=[3600 * 6]),
    pricing._ex("e13_20_attachments_free", 1, photos=20), pricing._ex("e14_21_attachments_one_block", 1, photos=21), pricing._ex("e15_27_attachments_one_block", 1, photos=27),
    pricing._ex("e16_28_attachments_two_blocks", 1, photos=28), pricing._ex("e17_short_videos_count_as_attachments", 1, photos=10, videos=[10] * 15),
    pricing._ex("e18_long_video_counts_as_attachment_too", 1, photos=20, videos=[600]),
]


def build() -> dict:
    cases = []
    for ex in pricing.EXAMPLES + EDGES:
        row = {"id": ex["id"], "input": {"minutes": ex["minutes"], "four_k": bool(ex["four_k"]), "photos": ex["photos"], "source_seconds": ex["source_seconds"]}}
        for scale in (10, 1):
            cfg = {**LAUNCH, "credit_scale": scale, "pricing_model": "v2"}
            r = pricing.example_price(ex, cfg)
            row[f"scale{scale}"] = {"credits": r["credits"], "rounding": r["rounding"],
                                    "lines": [{k: ln[k] for k in ("key", "quantity", "unit", "per", "rate", "credits")} for ln in r["lines"]]}
        v1 = {f"scale{sc}": pricing.price(ex["minutes"], multiplier=3.0 if ex["four_k"] else 1.0, model="v1", v1_multiplier=3.0 if ex["four_k"] else 1.0, cfg={**LAUNCH, "credit_scale": sc})["credits"] for sc in (10, 1)}
        row["v1"] = v1
        cases.append(row)
    return {"version": 1, "about": "Golden price vectors of the R262 price list. `scale10` = the x10 ledger (the knobs are literally the credits), `scale1` = today's ledger (rounded up once), `v1` = the dark model "
                                   "(started minutes x 3 for 4K x scale; no attachments or sources). `lines[].credits` are before the single rounding; `rounding` is the difference to the total.",
            "knobs": LAUNCH, "formula": ["minutes = clamp(ceil(asked minutes), 1, 12)", "video = min(minutes, 3) x rate1 + max(0, minutes - 3) x rate2   (1080p: 10 and 12, 4K: 60 and 60)",
                                         "sources = sum over attached videos longer than 20 s of max(3, ceil(seconds / 60))   (at most 240 minutes each)",
                                         "items = ceil(max(0, photos + all attached videos - 20) / 7)", "credits = max(1, ceil((video + sources + items) x credit_scale / 10))   (rounded up ONCE)"],
            "cases": cases}


if __name__ == "__main__":
    text = json.dumps(build(), indent=1, sort_keys=False) + "\n"
    if "--write" in sys.argv:
        path = os.path.join(ROOT, "tests", "fixtures", "price_vectors.json")
        open(path, "w").write(text)
        print("wrote", path, len(build()["cases"]), "cases")
    else:
        print(text)
