"""The price floor: a video is never sold under `margin` times what its kind really costs (R321, docs/WHITEBOARD_PRICING_R321.md).

Owner, 1 Dec 2026: "Everything should cost at least 2x of the real cost. And in the real cost we need to take into account these retries as well."

ONE rule for every kind of video, ONE table that feeds it. Pure, no I/O, nothing heavy (`common/pricing.price` calls it):

    credits of the video part = max( today's credits x min_multiplier ,  margin x p90_usd_per_started_minute x started minutes / net USD of one credit )

  * `margin`                       knob `price_floor_margin` (2.0)
  * the table                      knob `price_floor_table`: {price class: {"mult": min_multiplier, "hd": P90 USD per started minute up to 1080p, "4k": the same at 4K}}
  * net USD of one credit          knob `net_credit_value_usd` (0.354, the worst paid credit), divided by the ledger scale
  * the switch                     knob `price_floor`: 'off' (default, DARK: nothing below runs and every price is exactly what it was) or 'on'

A PRICE CLASS is what the cost was measured for. Today the only class is the look `whiteboard` (the sketch look): P90 of cost_usd + c_render per started minute on QA, retries, repair rounds
and cut-off model calls included (they are in `c_script`), plus an allowance for what the row does not track (the plan function's own compute, failed render attempts). A class that is not in
the table has no floor: its price does not move. The audit of the other looks and products (R322) adds rows to the table; nothing else has to change.

`class_for_request` answers the hard part: which class a request is priced as BEFORE the video starts (the quote and Create call the same function), and `hold` keeps the price honest for
Auto: a look that has a floor and was not priced is not offered to the planner (`options["auto_hold"]`, the R278 mechanism), so Auto cannot pick a dearer look after the person saw a price.
"""
import json
import math
from typing import Any, Dict, List, Optional

MODES = ("off", "on")
DEFAULT_MARGIN = 2.0
# M: QA videos table, 1 Dec 2026 (docs/WHITEBOARD_PRICING_R321.md section 1). whiteboard up to 1080p: P90 0.270 per started minute (n = 49; 0.262 on the 18 rows that carry c_render) + 0.02 for
# what is not tracked (E) = 0.29. 4K: P90 0.358 (n = 3, max 0.369) + 0.02 = 0.38. `mult` 2: the owner's "minimum 2x" of today's credits.
DEFAULT_TABLE: Dict[str, Dict[str, float]] = {"whiteboard": {"mult": 2.0, "hd": 0.29, "4k": 0.38}}
HOLDABLE = ("whiteboard", "cartoon")   # the classes that are looks Auto may pick (engine/art_direction.candidates): only these can be held back
EPS = 1e-9


def clean_table(value: Any) -> Dict[str, Dict[str, float]]:
    """The knob's clean value or ValueError: {class: {"mult": 1..20, "hd": 0..100, "4k": 0..100}}; a JSON text is read (the admin script passes text). At most 40 classes."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("price_floor_table must be a JSON object") from None
    if not isinstance(value, dict) or len(value) > 40:
        raise ValueError("price_floor_table must be an object of at most 40 price classes")
    out: Dict[str, Dict[str, float]] = {}
    for name, row in value.items():
        if not isinstance(name, str) or not (1 <= len(name) <= 40) or not all(c.isalnum() or c in "_-:" for c in name) or not isinstance(row, dict) or set(row) - {"mult", "hd", "4k"}:
            raise ValueError("price_floor_table: each class is {mult, hd, 4k}")
        clean = {}
        for key, lo, hi, default in (("mult", 1.0, 20.0, 1.0), ("hd", 0.0, 100.0, 0.0), ("4k", 0.0, 100.0, 0.0)):
            v = row.get(key, default)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= float(v) <= hi):
                raise ValueError(f"price_floor_table: {name}.{key} must be from {lo:g} to {hi:g}")
            clean[key] = float(v)
        out[name.lower()] = clean
    return out


def enabled(cfg: Optional[Dict[str, Any]]) -> bool:
    return bool(cfg) and cfg.get("price_floor") == "on"


def rule(price_class: Any, cfg: Optional[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    """The floor of a price class under these knobs: {"mult", "hd", "4k", "margin"}; None while the switch is off or the class has no row (its price does not move)."""
    if not enabled(cfg) or not isinstance(price_class, str):
        return None
    table = cfg.get("price_floor_table")
    row = (table if isinstance(table, dict) else DEFAULT_TABLE).get(price_class)
    if not isinstance(row, dict):
        return None
    try:
        margin = float(cfg.get("price_floor_margin", DEFAULT_MARGIN))
    except (TypeError, ValueError):
        margin = DEFAULT_MARGIN
    return {"mult": max(1.0, float(row.get("mult") or 1.0)), "hd": max(0.0, float(row.get("hd") or 0.0)), "4k": max(0.0, float(row.get("4k") or 0.0)), "margin": max(1.0, margin)}


def floor_credits(base_credits: float, minutes: int, four_k: bool, r: Dict[str, float], net_credit_usd: float) -> Dict[str, Any]:
    """THE arithmetic, in ledger credits, not rounded (the caller rounds up once): the video part of `minutes` started minutes that costs `base_credits` today.
    -> {"credits": the floored video part, "by": "multiplier" | "cost" (which side decided), "need": the cost side, "p90_usd_per_min", "min_multiplier", "margin", "net_credit_usd"}"""
    p90 = r["4k"] if four_k else r["hd"]
    need = (r["margin"] * p90 * int(minutes) / net_credit_usd) if net_credit_usd > 0 else 0.0
    by_mult = float(base_credits) * r["mult"]
    return {"credits": max(by_mult, need), "by": "cost" if need > by_mult + EPS else "multiplier", "need": round(need, 4), "p90_usd_per_min": p90, "min_multiplier": r["mult"], "margin": r["margin"],
            "net_credit_usd": round(net_credit_usd, 6)}


def version_part(cfg: Optional[Dict[str, Any]]) -> List[Any]:
    """What `pricing.rates_version` adds while the floor is on (empty while it is off: the fingerprint of today's price list does not change)."""
    if not enabled(cfg):
        return []
    table = cfg.get("price_floor_table") if isinstance(cfg.get("price_floor_table"), dict) else DEFAULT_TABLE
    return ["floor", float(cfg.get("price_floor_margin", DEFAULT_MARGIN)), sorted((k, sorted(v.items())) for k, v in table.items())]


def expected_revenue_ratio(credits: int, cost_usd: float, net_credit_usd: float) -> float:
    """Revenue over cost of one video, the admin console's 'unprofitable' arithmetic (engine/costs.py: paid credits x the net value of a credit against cost_usd + c_render)."""
    return (int(credits) * float(net_credit_usd) / float(cost_usd)) if cost_usd > 0 else math.inf


# ------------------------------------------------------------------------------------------------ which class a request is priced as
def class_for_request(prompt: Any, options: Optional[Dict[str, Any]], cfg: Optional[Dict[str, Any]], read: Optional[Dict[str, Any]] = None, *, first_video: bool = False) -> Optional[str]:
    """The price class of a request before the video starts, or None (today's price). The quote and Create call THIS function with the same request, so they agree.

    A request is priced as `whiteboard` when the person chose that look (the picker's `look`, the older `style`) or asked for it in words: the product's own reading before the video starts
    (`common/looks.resolve`, the one that already tells the person which look the video gets; `read` is the request check's reading, known at Create only). Never for:
      * a first video or its one-tap second video (`first_video`: the product chose the look and gives the video away; it stays a free 30 s video);
      * a request with a deck (its own pages are the look);
      * Auto with no such wish: the video is priced as today and `hold` keeps the planner from choosing the look.
    None while the switch is off or the class has no row."""
    o = options or {}
    if not enabled(cfg) or first_video or o.get("deck"):   # `first_video` is the launcher's own decision (common/first_video.decide), never a field of the request
        return None
    try:
        from common import look_choice, looks
        chosen = look_choice.from_legacy(o)
        if chosen:
            look = chosen["look"] if look_choice.available(chosen["look"]) else None
            if look == "real" and look_choice.is_mix(chosen.get("ingredients")) and look_choice.available("whiteboard"):
                look = "whiteboard"   # R359: a mix draws boards (the dearer step): it is priced as the sketch class, never under it
        else:
            look = looks.resolve(prompt, o.get("style"), model=read, presenter=o.get("presenter"), deck=False)["style"]
    except Exception:   # noqa: BLE001 - a reading problem never stops a quote or a video: today's price, and `hold` then keeps the look away
        return None
    return look if look in HOLDABLE and rule(look, cfg) is not None else None


def hold(price_class: Optional[str], options: Optional[Dict[str, Any]], cfg: Optional[Dict[str, Any]], held: Optional[List[str]] = None, *, first_video: bool = False) -> List[str]:
    """The looks the planner must not be offered under Auto (`options["auto_hold"]`, read by engine/art_direction.candidates): what was already held (R278, experimental looks) plus every look
    that has a floor and is NOT the class this request was priced as. So the price the person saw cannot be undercut by a later choice. Unchanged while the switch is off and for a first video
    (it is free and the product picks its look)."""
    out = list(held or [])
    if not enabled(cfg) or first_video:
        return out
    for look in HOLDABLE:
        if look != price_class and look not in out and rule(look, cfg) is not None:
            out.append(look)
    return out
