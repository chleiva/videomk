import type { Locale } from "./types";
import { PLAN, WITHDRAW_DAYS } from "./facts";
import { jaSubscriptionCopy, koSubscriptionCopy } from "./subscription.koja";

// R270 draft: the subscription summary for the purchase screens (iPhone, Android, web) and the short strings the app stores ask for near the buy button.
// NOT a web page. The apps and the website copy these strings. Rules for whoever builds the screens (docs/PAYMENTS_DESIGN_2026-11-30.md sections 4.1 and 4.5):
//  * the price and the period come from the store (or Stripe), never from a string here; the amount billed is the most prominent price on the screen;
//  * the iPhone strings never name Google or the website, the Android strings never name Apple or the website, and neither app mentions buying on the web (Apple 3.1.1(a) and 2.3.10, Play Payments policy);
//  * a plan is described as a monthly allowance of credits, never as "buy 300 credits a month".
// Placeholders: {price} the store's price string, {date} a renewal date.
export interface SubscriptionCopy {
	includes: { pro: string; max: string };
	allowance: { pro: string; max: string };
	renewal: { month: string; year: string };
	apple: { charge: string; cancel: string };
	google: { charge: string; cancel: string };
	web: { charge: string; cancel: string; refund: string };
	buttons: { subscribe: string; manage: string; restore: string; termsApple: string; terms: string; privacy: string };
	managedElsewhere: string;
	deleteWarning: string;
	packs: string;
	checkout: { consent1: string; consent2: string; withdraw: string };
}

const n = (x: number, l: Locale) => (l === "en" || l === "ko" || l === "ja" ? x.toLocaleString("en-US") : String(x));   // Korean and Japanese group thousands with commas too

export function getSubscriptionCopy(l: Locale): SubscriptionCopy {
	const pro = n(PLAN.proCredits, l), max = n(PLAN.maxCredits, l), cap = n(PLAN.maxCap, l);
	if (l === "ko") return koSubscriptionCopy(pro, max, cap);   // machine translation (4 Dec 2026), English prevails
	if (l === "ja") return jaSubscriptionCopy(pro, max, cap);
	if (l === "es") return {
		includes: {
			pro: `Pro. ${pro} créditos al mes, liberados cada semana. Videos de hasta ${PLAN.proMinutes} minutos. Sin marca de agua. ${PLAN.proStorageGb} GB de almacenamiento en Mi biblioteca.`,
			max: `Max. ${max} créditos al mes, liberados cada semana. Videos de hasta ${PLAN.maxMinutes} minutos y en 4K. Sin marca de agua o con tu propio logotipo. ${PLAN.maxStorageGb} GB de almacenamiento en Mi biblioteca.`,
		},
		allowance: {
			pro: "Los créditos del plan son una asignación mensual incluida. Los que no uses terminan cuando termina el mes.",
			max: `Los créditos del plan son una asignación mensual incluida. Los que no uses pasan al mes siguiente, hasta ${cap} créditos.`,
		},
		renewal: { month: "Se renueva automáticamente cada mes hasta que lo canceles.", year: "Se renueva automáticamente cada año hasta que lo canceles." },
		apple: {
			charge: "El pago se carga a tu cuenta de Apple al confirmar la compra. La suscripción se renueva automáticamente salvo que la canceles al menos 24 horas antes del final del periodo actual, y el cargo de la renovación se hace en las 24 horas anteriores al final del periodo.",
			cancel: "Gestiona o cancela tu suscripción en cualquier momento en los ajustes de tu cuenta de Apple, en Suscripciones. Eliminar la app no la cancela.",
		},
		google: {
			charge: "El pago se carga a tu cuenta de Google Play al confirmar la compra. La suscripción se renueva automáticamente hasta que la canceles.",
			cancel: "Cancela en cualquier momento en la página de suscripciones de Google Play. Eliminar la app no la cancela.",
		},
		web: {
			charge: "Se te cobra ahora y después al inicio de cada periodo. Se renueva automáticamente hasta que la canceles.",
			cancel: "Cancela en cualquier momento en la página Plan. El plan sigue activo hasta el final del periodo que pagaste.",
			refund: `Consulta la Política de reembolsos y desistimiento: reembolso completo de los créditos sin usar en un plazo de ${WITHDRAW_DAYS} días.`,
		},
		buttons: { subscribe: "Suscribirme", manage: "Gestionar suscripción", restore: "Restaurar compras", termsApple: "Términos de uso (EULA)", terms: "Términos de uso", privacy: "Política de privacidad" },
		managedElsewhere: "Tu plan se compró fuera de esta app. Cámbialo o cancélalo donde lo compraste.",
		deleteWarning: "Eliminar tu cuenta no cancela tu suscripción. El cobro continúa en la tienda hasta que la canceles.",
		packs: "Los créditos que compras nunca caducan.",
		checkout: {
			consent1: "Quiero que mis créditos y mi plan empiecen ahora y acepto que VideoMK comience a prestar el servicio de inmediato.",
			consent2: "Entiendo que, cuando use créditos o el servicio se haya prestado, pierdo mi derecho de desistimiento respecto de esos créditos y ese servicio.",
			withdraw: "Desistir de esta compra",
		},
	};
	return {
		includes: {
			pro: `Pro. ${pro} credits a month, released every week. Videos up to ${PLAN.proMinutes} minutes. No watermark. ${PLAN.proStorageGb} GB of My media storage.`,
			max: `Max. ${max} credits a month, released every week. Videos up to ${PLAN.maxMinutes} minutes and in 4K. No watermark, or your own logo. ${PLAN.maxStorageGb} GB of My media storage.`,
		},
		allowance: {
			pro: "Plan credits are an included monthly allowance. Credits you do not use end when the month ends.",
			max: `Plan credits are an included monthly allowance. Credits you do not use carry over for one month, up to ${cap} credits.`,
		},
		renewal: { month: "Renews automatically every month until you cancel.", year: "Renews automatically every year until you cancel." },
		apple: {
			charge: "Payment is charged to your Apple Account at confirmation of purchase. The subscription renews automatically unless you cancel at least 24 hours before the end of the current period, and your account is charged for the renewal within 24 hours before the period ends.",
			cancel: "Manage or cancel your subscription any time in your Apple Account settings, under Subscriptions. Deleting the app does not cancel it.",
		},
		google: {
			charge: "Payment is charged to your Google Play account at confirmation of purchase. The subscription renews automatically until you cancel.",
			cancel: "Cancel any time on your Google Play subscriptions page. Deleting the app does not cancel it.",
		},
		web: {
			charge: "You are charged now and then at the start of each period. It renews automatically until you cancel.",
			cancel: "Cancel any time on the Plan page. The plan stays active until the end of the period you paid for.",
			refund: `See the Refund and withdrawal policy: a full refund of unused credits within ${WITHDRAW_DAYS} days.`,
		},
		buttons: { subscribe: "Subscribe", manage: "Manage subscription", restore: "Restore purchases", termsApple: "Terms of Use (EULA)", terms: "Terms of Use", privacy: "Privacy Policy" },
		managedElsewhere: "Your plan was bought outside this app. Change or cancel it where you bought it.",
		deleteWarning: "Deleting your account does not cancel your subscription. Billing continues in the store until you cancel.",
		packs: "Credits you buy never expire.",
		checkout: {
			consent1: "I want my credits and plan to start now, and I agree that VideoMK can begin providing the service immediately.",
			consent2: "I understand that once I use credits or the service has been provided, I lose my right to cancel for those credits and that service.",
			withdraw: "Withdraw from this purchase",
		},
	};
}
