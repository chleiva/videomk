"""The payments catalogue (R279, docs/PAYMENTS_DESIGN_2026-11-30.md section 2.5): which products exist, per channel, and what each one gives.

ONE table, read from the SSM parameter PAY_CATALOG_PARAM (JSON, validated on load, falls back to DEFAULT knob by knob and SKU by SKU, like plans.config()), so a new SKU, a retired SKU or
a pack amount needs no deploy and no app release. Prices never come from here: the store sheet or Stripe Checkout shows them.

Plan credits are NOT in this table: they come from `plans.PLANS` (single source, already aware of `credit_scale`). A pack's `credits_ref` is in the reference x10 unit and the engine
grants `credits_ref * credit_scale / 10` (integer), so the x10 flip stays consistent.
"""
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

from common import plans

logger = logging.getLogger()

PLAN_RANK = {"free": 0, "pro": 1, "max": 2}

DEFAULT: Dict[str, Any] = {
    "version": 1,
    "skus": {
        "pro_monthly": {"kind": "plan", "plan": "pro", "interval": "month", "active": True, "apple": "com.videomk.app.pro.monthly", "google": {"product": "videomk_pro", "base_plan": "monthly"}, "stripe": "pro_monthly"},
        "pro_yearly": {"kind": "plan", "plan": "pro", "interval": "year", "active": True, "apple": "com.videomk.app.pro.yearly", "google": {"product": "videomk_pro", "base_plan": "yearly"}, "stripe": "pro_yearly"},
        "max_monthly": {"kind": "plan", "plan": "max", "interval": "month", "active": True, "apple": "com.videomk.app.max.monthly", "google": {"product": "videomk_max", "base_plan": "monthly"}, "stripe": "max_monthly"},
        "max_yearly": {"kind": "plan", "plan": "max", "interval": "year", "active": True, "apple": "com.videomk.app.max.yearly", "google": {"product": "videomk_max", "base_plan": "yearly"}, "stripe": "max_yearly"},
        "credits_200": {"kind": "pack", "credits_ref": 200, "active": False, "apple": "com.videomk.app.credits.200", "google": {"product": "videomk_credits_200"}, "stripe": "credits_200"},
        "credits_450": {"kind": "pack", "credits_ref": 450, "active": False, "apple": "com.videomk.app.credits.450", "google": {"product": "videomk_credits_450"}, "stripe": "credits_450"},
    },
}

_cache: Dict[str, Any] = {"at": 0.0, "raw": None}
_override: Optional[Dict[str, Any]] = None
_ssm = None


def set_catalog(values: Optional[Dict[str, Any]]) -> None:
    """Tests: use this catalogue instead of the parameter (None: back to the parameter)."""
    global _override
    _override = values
    _cache.update({"at": 0.0, "raw": None})


def _clean_sku(sku_id: str, raw: Any, base: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    out = dict(base or {})
    out.update({k: v for k, v in raw.items() if k in ("kind", "plan", "interval", "active", "apple", "google", "stripe", "credits_ref")})
    kind = out.get("kind")
    if kind == "plan":
        if out.get("plan") not in plans.PLANS or out.get("plan") == "free" or out.get("interval") not in ("month", "year"):
            return None
    elif kind == "pack":
        try:
            if int(out.get("credits_ref")) <= 0:
                return None
            out["credits_ref"] = int(out["credits_ref"])
        except (TypeError, ValueError):
            return None
    else:
        return None
    out["active"] = bool(out.get("active"))
    if not isinstance(out.get("stripe"), str) or not out["stripe"]:
        out["stripe"] = sku_id
    return out


def clean(raw: Any) -> Dict[str, Any]:
    skus = {k: dict(v) for k, v in DEFAULT["skus"].items()}
    for sku_id, v in ((raw or {}).get("skus") or {}).items() if isinstance(raw, dict) else []:
        cleaned = _clean_sku(str(sku_id), v, skus.get(str(sku_id)))
        if cleaned is None:
            logger.error("PAY_CATALOG_INVALID %s (the default is used)", sku_id)
            continue
        skus[str(sku_id)] = cleaned
    return {"version": 1, "skus": skus}


def _read_raw() -> Dict[str, Any]:
    global _ssm
    name = os.environ.get("PAY_CATALOG_PARAM")
    if not name:
        return {}
    if _ssm is None:
        import boto3
        _ssm = boto3.client("ssm")
    try:
        return json.loads(_ssm.get_parameter(Name=name)["Parameter"]["Value"] or "{}")
    except _ssm.exceptions.ParameterNotFound:
        return {}


def catalog(now: Optional[float] = None) -> Dict[str, Any]:
    if _override is not None:
        return clean(_override)
    now = time.time() if now is None else now
    if _cache["raw"] is None or now - _cache["at"] > float(os.environ.get("PAY_CATALOG_TTL", "60")):
        try:
            _cache["raw"] = _read_raw()
        except Exception:   # noqa: BLE001 - the catalogue must never stop a webhook
            logger.exception("PAY_CATALOG_READ_FAILED (keeping %s)", "the last good values" if _cache["raw"] is not None else "the defaults")
            _cache["raw"] = _cache["raw"] if _cache["raw"] is not None else {}
        _cache["at"] = now
    return clean(_cache["raw"])


def sku(sku_id: str) -> Optional[Dict[str, Any]]:
    s = catalog()["skus"].get(sku_id)
    return {"id": sku_id, **s} if s else None


def by_stripe_key(lookup_key: str) -> Optional[Dict[str, Any]]:
    """The SKU whose Stripe price `lookup_key` this is (retired SKUs too: a renewal of a product that is no longer for sale must still be understood)."""
    for sku_id, s in catalog()["skus"].items():
        if s.get("stripe") == lookup_key:
            return {"id": sku_id, **s}
    return None


def by_google(product: str, base_plan: Optional[str]) -> Optional[Dict[str, Any]]:
    """The plan SKU sold as Play subscription `product` with base plan `base_plan` (retired SKUs too: a renewal of a plan that is no longer for sale must still be understood)."""
    for sku_id, s in catalog()["skus"].items():
        g = s.get("google") or {}
        if s.get("kind") == "plan" and g.get("product") == product and g.get("base_plan") == base_plan:
            return {"id": sku_id, **s}
    return None


def by_apple(product_id: str) -> Optional[Dict[str, Any]]:
    """The plan SKU sold as App Store product `product_id` (retired SKUs too: a renewal of a plan that is no longer for sale must still be understood)."""
    for sku_id, s in catalog()["skus"].items():
        if s.get("kind") == "plan" and s.get("apple") == product_id:
            return {"id": sku_id, **s}
    return None


def google_products() -> List[str]:
    return sorted({(s.get("google") or {}).get("product") for s in catalog()["skus"].values() if s.get("kind") == "plan" and (s.get("google") or {}).get("product")})


def rank(sku_row: Dict[str, Any]) -> int:
    """Upgrade order (docs section 2.1): max yearly 4, max monthly 3, pro yearly 2, pro monthly 1, so every move to a higher plan or from monthly to yearly is an upgrade."""
    if sku_row.get("kind") != "plan":
        return 0
    return PLAN_RANK[sku_row["plan"]] * 2 - (0 if sku_row["interval"] == "year" else 1)


def pack_credits(sku_row: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> int:
    """Credits a pack gives in the live ledger unit: credits_ref (reference x10 unit) x credit_scale / 10, whole credits."""
    return int(int(sku_row["credits_ref"]) * plans.credit_scale(cfg) // 10)


def active_plan_skus() -> List[Dict[str, Any]]:
    return [{"id": k, **v} for k, v in catalog()["skus"].items() if v["kind"] == "plan" and v["active"]]


# ----------------------------------------------------------------------------- R555: the web price in the visitor's currency
# Amounts live in plans.config()["price_options"] (one source for the main API that shows them and the pay stack that checks them); USD is the base.
EUROZONE = frozenset("AT BE HR CY EE FI FR DE GR IE IT LV LT LU MT NL PT SK SI ES".split())


def currency_for_country(country: Optional[str]) -> str:
    """The currency a visitor from `country` would expect: GBP for the UK, EUR for the euro area, else USD."""
    c = (country or "").strip().upper()[:2]
    return "gbp" if c in ("GB", "UK") else "eur" if c in EUROZONE else "usd"


def sku_prices(sku_row: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """{"usd": 2000, "gbp": 1849} in minor units for a plan SKU (empty for a pack: packs have no fixed price here)."""
    if sku_row.get("kind") != "plan":
        return {}
    return dict(plans.price_table(sku_row["plan"], cfg)["yearly" if sku_row["interval"] == "year" else "monthly"])


def checkout_currency(sku_row: Dict[str, Any], wanted: Optional[str], country: Optional[str], cfg: Optional[Dict[str, Any]] = None) -> str:
    """The currency of a Checkout: the one asked for when the SKU is sold in it, else the one the country suggests when it is, else usd (the base). Never a currency with no configured amount."""
    have = sku_prices(sku_row, cfg)
    for c in ((wanted or "").strip().lower(), currency_for_country(country)):
        if c in have:
            return c
    return "usd"
