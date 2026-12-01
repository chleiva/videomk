"""Credits as a PURE function of the timeline (R340: the number is known after the plan, before any work starts; R321/R322: never under 2x the real cost, retries included).

    usd  = render (per started minute, by resolution and by whether the compositor is needed) + the priced elements the timeline holds (board items, pictures, charts ...) + the planning agent's own ceiling
    units = max( base units of the started minutes , ceil( MARGIN x usd / net USD of one unit ) )         (a ledger unit is 1/10 of a credit)

The USD figures are P90 ESTIMATES (label E) taken from docs/COST_AND_PRICING_AUDIT_2026-12-01.md and the tool catalogue; the live table replaces them (`price_table`) once measured. No I/O: the same timeline always
gives the same number, so the quote and the charge cannot disagree.
"""
import math
from typing import Any, Dict, List, Optional

from .schema import Timeline

SCALE = 10                    # ledger units per credit (the x10 ledger)
BASE_UNITS_PER_MIN = 10       # today's price: one credit per started minute
RES_MULT = {"720p": 1, "1080p": 1, "2160p": 3}
MARGIN = 2.0
NET_USD_PER_CREDIT = 0.236    # the worst net value of a credit (docs/WHITEBOARD_PRICING_R321.md)
AGENT_USD_P90 = 0.15          # E: the planning agent's ceiling per video (4 to 6 turns of the strong model; docs/AGENTIC_VIDEO_ARCHITECTURE_R343.md section 2.4)

# E, USD P90. composed_render_min: per started minute when any chunk needs the compositor (more than one panel or an animation); plain_render_min: a single full-frame source (today's recording render).
PRICE_TABLE: Dict[str, float] = {
    "plain_render_min": 0.18, "composed_render_min": 0.22, "res_2160p_mult": 3.0,
    "board_item": 0.004, "picture_stock": 0.01, "picture_generated": 0.04, "chart": 0.01, "captions": 0.0, "music": 0.0, "title": 0.0,
}


def _minutes(duration: float) -> int:
    return max(1, math.ceil(duration / 60.0 - 1e-9))


def usd(tl: Timeline, table: Optional[Dict[str, float]] = None, agent_usd: float = AGENT_USD_P90) -> Dict[str, Any]:
    t = dict(PRICE_TABLE, **(table or {}))
    mins = _minutes(tl.duration)
    composed = tl.layout != "full" or any(c.anim for c in tl.clips()) or any(c.kind in ("board", "title", "lower_third", "sticker") for c in tl.clips())
    mult = t["res_2160p_mult"] if tl.resolution == "2160p" else 1.0
    lines: List[Dict[str, Any]] = [{"what": "render", "n": mins, "usd": round(mins * (t["composed_render_min"] if composed else t["plain_render_min"]) * mult, 4)}]
    items = sum(len(c.props.get("items") or []) for c in tl.clips("board"))
    if items:
        lines.append({"what": "board_item", "n": items, "usd": round(items * t["board_item"], 4)})
    for kind, key in (("chart", "chart"), ("captions", "captions"), ("music", "music"), ("title", "title")):
        n = len(tl.clips(kind))
        if n and t[key]:
            lines.append({"what": key, "n": n, "usd": round(n * t[key], 4)})
    pics = tl.clips("picture")
    gen = sum(1 for c in pics if not (tl.sources.get(c.src) and tl.sources[c.src].own) and c.props.get("query"))
    stock = len(pics) - gen
    if gen:
        lines.append({"what": "picture_generated", "n": gen, "usd": round(gen * t["picture_generated"], 4)})
    if stock:
        lines.append({"what": "picture_stock", "n": stock, "usd": round(stock * t["picture_stock"], 4)})
    if agent_usd:
        lines.append({"what": "agent", "n": 1, "usd": round(agent_usd, 4)})
    return {"usd": round(sum(l["usd"] for l in lines), 4), "lines": lines, "composed": composed, "minutes": mins}


def units(tl: Timeline, table: Optional[Dict[str, float]] = None, agent_usd: float = AGENT_USD_P90, margin: float = MARGIN) -> Dict[str, Any]:
    """{units, credits (units / SCALE, what the person is told), usd (the internal cost estimate), base_units, lines}."""
    c = usd(tl, table, agent_usd)
    base = c["minutes"] * BASE_UNITS_PER_MIN * RES_MULT.get(tl.resolution, 1)
    floor = math.ceil(margin * c["usd"] / (NET_USD_PER_CREDIT / SCALE) - 1e-9)
    u = max(base, floor)
    return {"units": u, "credits": round(u / SCALE, 1), "usd": c["usd"], "base_units": base, "floor_units": floor, "lines": c["lines"], "composed": c["composed"]}
