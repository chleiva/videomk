"""The web checkout's consent (R276, docs/PAYMENTS_DESIGN_2026-11-30.md section 5.3): two unticked boxes, both required, before the person is sent to Stripe, and the proof we keep.

UK Consumer Contracts Regulations 2013 reg. 37 and EU Directive 2011/83/EU Art. 16(m): digital content may start inside the cancellation period only with the person's prior express consent AND
their acknowledgment that the right to cancel is lost. Because a July 2026 court ruling reads the waiver strictly, the web ALSO gives a 14-day refund of unused credits in every country
(common/pay_engine.withdraw_quote). Not legal advice: one lawyer reads these texts before the first live charge (design Q4, A18).

The texts are served by the pay API (GET .../purchases/web/options) so the page shows exactly the version the server records. Change a text = new VERSION.
"""
from typing import Any, Dict, List, Optional

VERSION = "2026-11-30.1"

BOXES: List[Dict[str, Dict[str, str]]] = [
    {"en": "I want my credits and plan to start now, and I agree that videomk can begin providing the service immediately.",
     "es": "Quiero que mis créditos y mi plan empiecen ahora y acepto que videomk comience a prestar el servicio de inmediato."},
    {"en": "I understand that once I use credits or the service has been provided, I lose my right to cancel for those credits and that service.",
     "es": "Entiendo que, cuando use créditos o el servicio se haya prestado, pierdo mi derecho de desistimiento respecto de esos créditos y ese servicio."},
]

REFUND_POLICY = {
    "en": ("Web purchases: you can ask for a full refund of credits you have not used within 14 days of buying, in any country, from the Plan page or at hello@videomk.com. "
           "Credits already used are not refunded, except where the law says otherwise or the service did not work. If you cancel a plan, it stays active until the end of the period you paid for and does not renew. "
           "Purchases made in the App Store or Google Play are refunded by Apple or Google under their rules: use your store's order history. Credits from a refunded purchase are removed from your wallet when they are still unused."),
    "es": ("Compras en la web: puedes pedir el reembolso completo de los créditos que no hayas usado dentro de los 14 días posteriores a la compra, en cualquier país, desde la página del plan o en hello@videomk.com. "
           "Los créditos ya usados no se reembolsan, salvo que la ley diga otra cosa o que el servicio no haya funcionado. Si cancelas un plan, sigue activo hasta el final del periodo que pagaste y no se renueva. "
           "Las compras hechas en App Store o Google Play las reembolsan Apple o Google según sus reglas: usa el historial de pedidos de tu tienda. Los créditos de una compra reembolsada se quitan de tu monedero cuando aún no se han usado."),
}


def lang(locale: Optional[str]) -> str:
    return "es" if str(locale or "").lower().startswith("es") else "en"


def texts(locale: Optional[str]) -> Dict[str, Any]:
    l = lang(locale)
    return {"version": VERSION, "boxes": [b[l] for b in BOXES], "refund_policy": REFUND_POLICY[l]}


def check(consent: Any) -> Optional[Dict[str, Any]]:
    """The cleaned consent record when BOTH boxes were ticked on the current text version, else None. Input: {"version": ..., "boxes": [true, true]}."""
    if not isinstance(consent, dict) or consent.get("version") != VERSION:
        return None
    boxes = consent.get("boxes")
    if not isinstance(boxes, list) or len(boxes) != len(BOXES) or not all(b is True for b in boxes):
        return None
    return {"version": VERSION, "boxes": [True] * len(BOXES)}
