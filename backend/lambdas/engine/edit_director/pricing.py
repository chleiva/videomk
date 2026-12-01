"""R328, the quote and charge rule for an edit-director video (proposal, pure, nothing calls it yet; docs/EDIT_DIRECTOR_R328.md section 6).

Rules:
  1. NOTHING VISIBLE DELIVERED, NOTHING CHARGED. If the EDL would add no visible operation that a renderer can make today (`counts.visible_ready == 0`), or the wish asked for no change (`as_is`), the charge is 0
     and the person reads one plain line: what was and was not done. Nothing is silently passed through at a price.
  2. THE BASE is today's price: one credit per started minute of the finished video (`common/pricing`, `quote_api.price_of`). The baseline polish bundle (captions, title, colour, loudness, end card, pause
     cuts) needs no new model or render call beyond the recording render, so it stays inside the base.
  3. THE SUPPLEMENT pays for cutaways and the one director call. It is sized BEFORE Create from the length alone (price shown = price charged): the most cutaways the limits allow for that length, each at its
     P90 cost, plus the director call's ceiling, times the R321 margin (2.0), divided by the net USD of a credit, rounded up ONCE. It applies only when a cutaway renderer is ready and the wish allows
     cutaways. It is refunded in full when the finished video holds no cutaway (the director chose none, or every one failed): the person never pays for a cutaway they did not get.
  4. PLAIN LINES. Whenever any asked-for or open-wish operation is `planned` (no renderer yet) the answer carries the two lists (done, not available yet) so the app can say them.
"""
import math
from typing import Any, Dict, List, Sequence

from . import cutaways as cw

MARGIN = 2.0                # R321: price at least 2x real cost, including retries (the P90 table already includes repair rounds)
NET_USD_PER_CREDIT = 0.236  # the worst net value of a credit (docs/WHITEBOARD_PRICING_R321.md): Max yearly
RETRY_FACTOR = 1.0          # the per-kind P90 costs (cutaways.USD_P90) already include one repair round (R317: 0.03 to 0.10 for a few boards with one rewrite), so no second inflation; raise it if the live measure says otherwise
MODEL_P90_USD = 0.03        # E: a 1 to 2 minute talk is about 2 to 3 thousand input tokens and 400 out (the call is capped at cw.MODEL_CEILING_USD = 0.05); replace with the measured P90
CUTAWAY_KINDS_READY = ("picture_cutaway", "board_cutaway", "chart_cutaway")


def cap_cutaways(duration_s: float) -> int:
    return cw.limits_for(duration_s)["max_count"]


def supplement_credits(duration_s: float, ready_renderers: Sequence[str]) -> int:
    """Credits for cutaways + the director call, from the length alone. 0 when no cutaway renderer is ready."""
    ready = [r for r in CUTAWAY_KINDS_READY if r in set(ready_renderers)]
    n = cap_cutaways(duration_s)
    if not ready or n == 0:
        return 0
    worst = max(cw.USD_P90[k] for k in cw.KINDS if cw.RENDERER_OF[k] in ready)
    usd = (n * worst * RETRY_FACTOR) + MODEL_P90_USD
    return int(math.ceil(MARGIN * usd / NET_USD_PER_CREDIT - 1e-9))


def quote(edl: Dict[str, Any], base_credits: int, ready_renderers: Sequence[str], delivered_cutaways: int = -1) -> Dict[str, Any]:
    """-> {charge, base, supplement, refund_if_no_cutaway, reason, done, not_available, lines}. `delivered_cutaways` (-1 = not known yet, the quote at Create) is the number in the finished video."""
    c = edl.get("counts") or {}
    ops = edl.get("ops") or []
    done = sorted({o["op"] for o in ops if o["status"] == "ready" and o["visible"]})
    pending = sorted({o["op"] for o in ops if o["status"] != "ready" and o["visible"]})
    if edl.get("pass_through_reason") == "asked":
        return {"charge": 0, "base": 0, "supplement": 0, "refund_if_no_cutaway": 0, "reason": "as_is_asked", "done": [], "not_available": [], "lines": ["edit.as_is_free"]}
    if c.get("visible_ready", 0) == 0:
        return {"charge": 0, "base": 0, "supplement": 0, "refund_if_no_cutaway": 0, "reason": "nothing_visible", "done": [], "not_available": pending, "lines": ["edit.nothing_added_free"] + (["edit.not_available_yet"] if pending else [])}
    has_cut_op = any(o["op"] == "cutaway" for o in ops) or edl.get("cutaways", {}).get("why") == "no_model" or bool(edl.get("cutaways", {}).get("source") not in (None, "none"))
    wants_cut = edl.get("cutaways", {}).get("source") != "none" or (edl.get("wish", {}).get("typed", {}).get("illustrate") is True)
    sup = supplement_credits(float(edl.get("duration_total") or edl.get("duration_out") or 0), ready_renderers) if (wants_cut and has_cut_op) else 0
    if delivered_cutaways == 0:
        sup = 0
    lines: List[str] = ["edit.added"]
    if pending:
        lines.append("edit.not_available_yet")
    return {"charge": int(base_credits) + sup, "base": int(base_credits), "supplement": sup, "refund_if_no_cutaway": sup, "reason": "ok", "done": done, "not_available": pending, "lines": lines}
