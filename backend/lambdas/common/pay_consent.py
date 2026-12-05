"""The web checkout's consent (R279, docs/PAYMENTS_DESIGN_2026-11-30.md section 5.3): two unticked boxes, both required, before the person is sent to Stripe, and the proof we keep.

UK Consumer Contracts Regulations 2013 reg. 37 and EU Directive 2011/83/EU Art. 16(m): digital content may start inside the cancellation period only with the person's prior express consent AND
their acknowledgment that the right to cancel is lost. Because a July 2026 court ruling reads the waiver strictly, the web ALSO gives a 14-day refund of unused credits in every country
(common/pay_engine.withdraw_quote). Not legal advice: one lawyer reads these texts before the first live charge (design Q4, A18).

The texts are served by the pay API (GET .../purchases/web/options) so the page shows exactly the version the server records. Change a text = new VERSION.
"""
from typing import Any, Dict, List, Optional

VERSION = "2026-12-03.1"   # was "2026-11-30.1": the same two texts with the brand written "videomk" in box 1 (docs/BRAND.md: "VideoMK", as the published refund policy already quotes it); a text change, so a new version

BOXES: List[Dict[str, Dict[str, str]]] = [
    {"en": "I want my credits and plan to start now, and I agree that VideoMK can begin providing the service immediately.",
     "es": "Quiero que mis créditos y mi plan empiecen ahora y acepto que VideoMK comience a prestar el servicio de inmediato.",
     "ko": "크레딧과 요금제가 지금 바로 시작되기를 원하며, VideoMK가 즉시 서비스 제공을 시작하는 것에 동의합니다.",
     "ja": "クレジットとプランを今すぐ開始することを希望し、VideoMKが直ちにサービスの提供を開始することに同意します。"},
    {"en": "I understand that once I use credits or the service has been provided, I lose my right to cancel for those credits and that service.",
     "es": "Entiendo que, cuando use créditos o el servicio se haya prestado, pierdo mi derecho de desistimiento respecto de esos créditos y ese servicio.",
     "ko": "크레딧을 사용하거나 서비스가 제공된 후에는 해당 크레딧과 해당 서비스에 대한 청약철회 권리를 잃게 된다는 것을 이해합니다.",
     "ja": "クレジットを使用した後、またはサービスが提供された後は、当該クレジットおよび当該サービスについてキャンセル（撤回）する権利を失うことを理解しています。"},
]

REFUND_POLICY = {
    "en": ("Web purchases: you can ask for a full refund of credits you have not used within 14 days of buying, in any country, from the Plan page or at hello@videomk.com. "
           "Credits already used are not refunded, except where the law says otherwise or the service did not work. If you cancel a plan, it stays active until the end of the period you paid for and does not renew. "
           "Purchases made in the App Store or Google Play are refunded by Apple or Google under their rules: use your store's order history. Credits from a refunded purchase are removed from your wallet when they are still unused. On the web you pay by card through Stripe, the seller of record, which handles tax: the prices shown include tax. We review each refund request."),
    "es": ("Compras en la web: puedes pedir el reembolso completo de los créditos que no hayas usado dentro de los 14 días posteriores a la compra, en cualquier país, desde la página del plan o en hello@videomk.com. "
           "Los créditos ya usados no se reembolsan, salvo que la ley diga otra cosa o que el servicio no haya funcionado. Si cancelas un plan, sigue activo hasta el final del periodo que pagaste y no se renueva. "
           "Las compras hechas en App Store o Google Play las reembolsan Apple o Google según sus reglas: usa el historial de pedidos de tu tienda. Los créditos de una compra reembolsada se quitan de tu monedero cuando aún no se han usado. En la web pagas con tarjeta a través de Stripe, el vendedor registrado, que se ocupa de los impuestos: los precios mostrados incluyen impuestos. Revisamos cada solicitud de reembolso."),
    "ko": ("웹 구매: 어느 국가에서든 구매 후 14일 이내에 사용하지 않은 크레딧의 전액 환불을 요금제 페이지 또는 hello@videomk.com에서 요청할 수 있습니다. "
           "이미 사용한 크레딧은 법률이 달리 정하는 경우나 서비스가 작동하지 않은 경우를 제외하고 환불되지 않습니다. 요금제를 해지하면 결제한 기간이 끝날 때까지 유지되며 갱신되지 않습니다. "
           "App Store 또는 Google Play에서 한 구매는 Apple 또는 Google이 자체 규정에 따라 환불합니다. 스토어의 주문 내역을 이용해 주세요. 환불된 구매의 크레딧은 아직 사용하지 않은 경우 지갑에서 제거됩니다. 웹에서는 판매자(seller of record)인 Stripe를 통해 카드로 결제하며 Stripe가 세금을 처리합니다. 표시된 가격에는 세금이 포함되어 있습니다. 환불 요청은 회사가 검토합니다."),
    "ja": ("ウェブでの購入：どの国からでも、購入から14日以内であれば、未使用のクレジットの全額返金をプランのページまたは hello@videomk.com から請求できます。"
           "すでに使用したクレジットは、法律で別段の定めがある場合またはサービスが機能しなかった場合を除き、返金されません。プランを解約した場合、支払済みの期間の終了まで有効で、更新はされません。"
           "App StoreまたはGoogle Playでの購入は、AppleまたはGoogleが各社の規定に従って返金します。ストアの注文履歴をご利用ください。返金された購入のクレジットは、未使用の場合ウォレットから削除されます。ウェブでは、販売者（seller of record）であるStripeを通じてカードで支払い、税金はStripeが処理します。表示される価格には税金が含まれます。返金のご請求は当社が審査します。"),
}


# The short line Stripe's own Checkout page shows above the pay button (Stripe `custom_text.submit.message`, at most 1200 characters): the 14-day promise and how to cancel, where the money is taken.
CHECKOUT_NOTE = {
    "en": ("14-day refund: within 14 days of buying you can get back the credits you have not used (Plan page or hello@videomk.com). "
           "Cancel any time from Manage subscription: the plan stays active to the end of the period you paid for and does not renew."),
    "es": ("Reembolso de 14 días: dentro de los 14 días posteriores a la compra puedes recuperar los créditos que no hayas usado (página del plan o hello@videomk.com). "
           "Cancela cuando quieras desde Gestionar suscripción: el plan sigue activo hasta el final del periodo pagado y no se renueva."),
    "ko": ("14일 환불: 구매 후 14일 이내에 사용하지 않은 크레딧을 환불받을 수 있습니다(요금제 페이지 또는 hello@videomk.com). "
           "구독 관리에서 언제든지 해지할 수 있습니다. 요금제는 결제한 기간이 끝날 때까지 유지되며 갱신되지 않습니다."),
    "ja": ("14日間の返金：購入から14日以内であれば、未使用のクレジットの返金を受けられます（プランのページまたは hello@videomk.com）。"
           "サブスクリプションの管理からいつでも解約できます。プランは支払済みの期間の終了まで有効で、更新はされません。"),
}


def checkout_note(locale: Optional[str]) -> str:
    return CHECKOUT_NOTE[lang(locale)]


def lang(locale: Optional[str]) -> str:
    """'es', 'ko', 'ja' or 'en' (anything else). Also the Stripe Checkout `locale`, which accepts all four."""
    l = str(locale or "").lower()
    return "es" if l.startswith("es") else "ko" if l.startswith("ko") else "ja" if l.startswith("ja") else "en"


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
