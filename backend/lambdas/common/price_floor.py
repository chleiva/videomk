"""The price floor: a video is never sold under `margin` times what its kind really costs (R321, docs/WHITEBOARD_PRICING_R321.md).

Owner, 1 Dec 2026: "Everything should cost at least 2x of the real cost. And in the real cost we need to take into account these retries as well."

ONE rule for every kind of video, ONE table that feeds it. Pure, no I/O, nothing heavy (`common/pricing.price` calls it):

    credits of the video part = max( today's credits x min_multiplier ,  per_min x credit_scale x started minutes ,  margin x p90_usd_per_started_minute x started minutes / net USD of one credit )

  * `margin`                       knob `price_floor_margin` (2.0)
  * the table                      knob `price_floor_table`: {price class: {"mult": min_multiplier, "per_min": credits per started minute at scale 1 (R358, whole numbers), "hd": P90 USD per started minute up to 1080p, "4k": the same at 4K}}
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
CLASSES = ("whiteboard", "cartoon", "real")   # the price classes a request can be priced as (R358, 3 Dec 2026): the two looks Auto may pick, and `real` = every other story look (stock footage, photo montage, own media)
# R358 table, 3 Dec 2026 (docs/COST_LEVERS_2026-11-28.md section 8; owner: "round up to the next integer: when we say 2.11, make it 3").
# `per_min` = ledger credits of a STARTED minute AT THE x1 SCALE; the live price is per_min x credit_scale (3 is 30 on production, where credit_scale is 10). Integers by the owner's rule:
#   whiteboard 2.11 -> 3, cartoon 1.78 -> 2, real stock 1.27 -> 2, photo montage 1.14 -> 2 (one `real` class). Recording-led and decks have no class: 1 a minute, as before.
# `hd` / `4k` = P90 USD per started minute (M: QA videos table, docs/PRICING_MARGIN_R358.md section 1, + 0.03 for the Haiku floor and SCRIPT_EFFORT=high, E): the COST side of the floor. The rule is
# max(today's credits x mult, per_min x scale x minutes, margin x P90 x minutes / net credit). `mult` 1: R321's "2x today" is replaced by `per_min`; the 4K price stays today's (3x, or the v2 knob) unless the cost side lifts it.
DEFAULT_TABLE: Dict[str, Dict[str, float]] = {
    "whiteboard": {"mult": 1.0, "per_min": 3.0, "hd": 0.32, "4k": 0.41},
    "cartoon": {"mult": 1.0, "per_min": 2.0, "hd": 0.27, "4k": 0.75},
    "real": {"mult": 1.0, "per_min": 2.0, "hd": 0.19, "4k": 0.52},
}
HOLDABLE = ("whiteboard", "cartoon")   # the classes that are looks Auto may pick (engine/art_direction.candidates): only these can be held back
EPS = 1e-9


def clean_table(value: Any) -> Dict[str, Dict[str, float]]:
    """The knob's clean value or ValueError: {class: {"mult": 1..20, "per_min": 0..100, "hd": 0..100, "4k": 0..100}}; a JSON text is read (the admin script passes text). At most 40 classes."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("price_floor_table must be a JSON object") from None
    if not isinstance(value, dict) or len(value) > 40:
        raise ValueError("price_floor_table must be an object of at most 40 price classes")
    out: Dict[str, Dict[str, float]] = {}
    for name, row in value.items():
        if not isinstance(name, str) or not (1 <= len(name) <= 40) or not all(c.isalnum() or c in "_-:" for c in name) or not isinstance(row, dict) or set(row) - {"mult", "per_min", "hd", "4k"}:
            raise ValueError("price_floor_table: each class is {mult, per_min, hd, 4k}")
        clean = {}
        for key, lo, hi, default in (("mult", 1.0, 20.0, 1.0), ("per_min", 0.0, 100.0, 0.0), ("hd", 0.0, 100.0, 0.0), ("4k", 0.0, 100.0, 0.0)):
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
    return {"mult": max(1.0, float(row.get("mult") or 1.0)), "per_min": max(0.0, float(row.get("per_min") or 0.0)), "hd": max(0.0, float(row.get("hd") or 0.0)), "4k": max(0.0, float(row.get("4k") or 0.0)), "margin": max(1.0, margin)}


def floor_credits(base_credits: float, minutes: int, four_k: bool, r: Dict[str, float], net_credit_usd: float, scale: int = 1) -> Dict[str, Any]:
    """THE arithmetic, in ledger credits, not rounded (the caller rounds up once): the video part of `minutes` started minutes that costs `base_credits` today.
    credits = max(base x mult, per_min x scale x minutes, margin x P90 x minutes / net credit)     (`scale` = the ledger scale; the table's per_min is written at scale 1)
    -> {"credits": the floored video part, "by": "multiplier" | "per_minute" | "cost" (which side decided), "need": the cost side, "per_minute": the table rate in ledger credits, "p90_usd_per_min",
        "min_multiplier", "margin", "net_credit_usd"}"""
    p90 = r["4k"] if four_k else r["hd"]
    need = (r["margin"] * p90 * int(minutes) / net_credit_usd) if net_credit_usd > 0 else 0.0
    by_mult = float(base_credits) * r["mult"]
    rate = float(r.get("per_min") or 0.0) * max(1, int(scale))
    by_rate = rate * int(minutes)
    by = "cost" if need > max(by_mult, by_rate) + EPS else ("per_minute" if by_rate > by_mult + EPS else "multiplier")
    return {"credits": max(by_mult, by_rate, need), "by": by, "need": round(need, 4), "per_minute": round(rate, 4), "p90_usd_per_min": p90, "min_multiplier": r["mult"], "margin": r["margin"],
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
    Likewise `cartoon`. R358 (3 Dec 2026): every other request with a story look, Auto with no wish included, is the class `real` (the planner is held off the dearer looks by `hold`, so the
    price shown cannot be undercut). A recording-led video (the callers pass no class) and a deck have no class: today's price.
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
    if look in HOLDABLE:
        return look if rule(look, cfg) is not None else None
    return "real" if rule("real", cfg) is not None else None   # R358: Auto with no wish, the real look, stock footage and the person's own photos and videos are ONE class (the planner is held off the dearer looks by `hold`)


RECORDING_CLASSES = ("recording", "recording_boards")   # R358 follow-up: classes of a video that keeps the person's OWN recording and voice (no generated narration)


def recording_class(route: Optional[Dict[str, Any]], cfg: Optional[Dict[str, Any]]) -> Optional[str]:
    """DATA-DRIVEN price class of a recording-led route (the quote and Create call this with the resolved route): `recording_boards` when the person's own audio carries sketchboard scenes or the director's
    pictures (a split layout, or cutaways), else `recording`. None unless the table HAS a row for that class (the default table has none: a recording-led video stays 1 a minute, as before), so pricing the
    own-audio sketch separately is one `plans_admin.py config set price_floor_table ...` (e.g. add "recording_boards": {"per_min": 2, "hd": 0.05, "4k": 0.1}), no code change."""
    if not enabled(cfg) or not isinstance(route, dict) or route.get("route") != "recording":
        return None
    boards = bool(route.get("split")) or bool((route.get("director") or {}).get("cutaways"))
    for name in (("recording_boards", "recording") if boards else ("recording",)):
        if rule(name, cfg) is not None:
            return name
    return None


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
