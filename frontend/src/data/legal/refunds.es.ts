import type { LegalContent } from "./types";
import { CONTACT_EMAIL, SITE } from "../legal";
import { EXPERIMENTAL, WITHDRAW_DAYS } from "./facts";

// Publicado el 1 de diciembre de 2026 (R310, registro de cambios en docs/LEGAL_PUBLISHED_2026-12-01.md; misma estructura y mismas cifras que refunds.ts; el inglés prevalece).
export function esRefunds(): LegalContent {
	const glance = [
		"Los planes de pago se venden en Android a través de Google Play y en nuestro sitio web con tarjeta a través de Stripe; las compras en iPhone todavía no están disponibles. Las reglas de compra de esta página se aplican a toda compra.",
		"Dónde compraste decide quién te reembolsa. Una compra en una tienda de aplicaciones la reembolsa la tienda. Una compra en nuestro sitio web la reembolsamos nosotros.",
		`En nuestro sitio web puedes pedir el reembolso completo de los créditos que no hayas usado en un plazo de ${WITHDRAW_DAYS} días desde la compra, en cualquier país.`,
		"Los créditos que ya se usaron en videos no se reembolsan, salvo que lo diga la ley o que el servicio no haya funcionado.",
		"Un video que falla por nuestra parte, o que cancelas mientras se está creando, recupera sus créditos. Eso es aparte de la compra de créditos.",
		"Cancelar un plan detiene la siguiente renovación. El plan sigue activo hasta el final del periodo que pagaste.",
	];
	const sections = [
		{ title: "Créditos gastados en videos (en todas partes)", bullets: [
			"Si un video falla por nuestra parte, o lo detiene nuestro control de seguridad, se devuelven los créditos que usó.",
			"Si cancelas un video mientras se está creando, se devuelven los créditos que usó.",
			`Funciones experimentales (hoy, el estilo Animado): si no estás conforme con un video terminado, puedes recuperar los créditos que costó, una vez por cuenta, desde la página del video y en un plazo de ${EXPERIMENTAL.days} días desde que el video se terminó. Los créditos que ya habían caducado vuelven como créditos que duran ${EXPERIMENTAL.creditDays} días. Después de esa única vez, los videos experimentales usan créditos como cualquier otro video.`,
			"Los créditos que se devuelven vuelven al lugar del que salieron. Si ya habían caducado, un video fallido o cancelado los devuelve como créditos que duran 24 horas.",
			"Los Términos (créditos y lista de precios) explican estas reglas por completo."] },
		{ title: "Compras en una tienda de aplicaciones", paras: [
			"Apple y Google venden y cobran las compras hechas en sus tiendas de aplicaciones, así que ellos deciden los reembolsos según sus propias normas. Para pedir un reembolso, busca la compra en el historial de pedidos de tu cuenta de la tienda y pídelo allí. Nosotros no podemos reembolsar una compra de una tienda.",
			"Si la tienda reembolsa tu compra, retiramos de tu cuenta los créditos sin usar o el plan en cuanto la tienda nos lo comunica. Si algo salió mal con una compra, escríbenos y te ayudaremos."] },
		{ title: "Compras en nuestro sitio web", paras: [
			`Puedes pedir el reembolso completo de los créditos que no hayas usado en un plazo de ${WITHDRAW_DAYS} días desde la compra, en cualquier país, desde la página Plan del sitio web o en ${CONTACT_EMAIL}. Los créditos ya usados no se reembolsan, salvo que la ley diga otra cosa o que el servicio no haya funcionado.`,
			"Si cancelas un plan, sigue activo hasta el final del periodo que pagaste y no se renueva. Cancela en el portal de facturación: el botón Gestionar suscripción de la página Plan del sitio web.",
			"En el sitio web pagas con tarjeta en la página de pago alojada por Stripe. Stripe es el vendedor registrado y se ocupa de los impuestos; los precios mostrados incluyen impuestos. Revisamos cada solicitud de reembolso y respondemos por correo.",
			"El reembolso vuelve al medio de pago que usaste. Lo que tarda en aparecer depende de tu banco o de la empresa de tu tarjeta."] },
		{ title: "Tu derecho de desistimiento (Reino Unido y UE)", paras: [
			`Si vives en el Reino Unido o en la UE, normalmente tienes derecho a desistir de una compra en línea en un plazo de ${WITHDRAW_DAYS} días sin dar ningún motivo. En el caso de contenidos y servicios digitales, ese derecho termina cuando hemos empezado a prestarlos si pediste que empezáramos de inmediato y entendiste que perderías el derecho.`,
			"Para que puedas pedirlo, nuestro pago en el sitio web te pide que aceptes dos declaraciones antes de pagar, y guarda un registro de tu aceptación:",
		], bullets: [
			"“Quiero que mis créditos y mi plan empiecen ahora y acepto que VideoMK comience a prestar el servicio de inmediato.”",
			"“Entiendo que, cuando use créditos o el servicio se haya prestado, pierdo mi derecho de desistimiento respecto de esos créditos y ese servicio.”"],
			after: [`No nos basamos solo en estas declaraciones: digan lo que digan, reembolsamos los créditos que no hayas usado en un plazo de ${WITHDRAW_DAYS} días desde la compra en nuestro sitio web. Mientras corren los ${WITHDRAW_DAYS} días, la página Plan del sitio web muestra un botón, “Desistir de esta compra”, seguido de un paso de confirmación.`] },
		{ title: "Qué pasa con tus créditos después de un reembolso", bullets: [
			"Los créditos de una compra reembolsada que aún no se han usado se retiran de tu saldo.",
			"Si un plan reembolsado termina, también se retiran los créditos del plan sin usar. Los créditos que compraste aparte se quedan.",
			"Si ya has usado una parte de los créditos, retiramos lo que queda. Tu saldo nunca baja de cero y no nos debes la diferencia. Tu página de Uso muestra una línea llamada Ajuste por reembolso con el número.",
			"Si un pago se disputa con tu banco y la disputa se pierde, se aplican las mismas reglas. Si un reembolso o una disputa se revierte a tu favor, devolvemos lo que retiramos.",
			"Pedir reembolsos repetidos después de usar los créditos puede llevarnos a revisar la cuenta y a pausar las compras o la creación de videos mientras lo hacemos."] },
		{ title: "Cancelar un plan", paras: [
			"Cancelas donde compraste: en los ajustes de suscripciones de tu cuenta de la tienda si compraste en una tienda, o en el portal de facturación (Gestionar suscripción, en la página Plan del sitio web) si compraste en el sitio web. Cancelar detiene la siguiente renovación. No hay reembolso por el resto de un periodo que ya has pagado, salvo lo que diga esta política o la ley. Eliminar tu cuenta o la app no cancela una suscripción comprada en una tienda."] },
		{ title: "Tus derechos legales", paras: [
			"Nada de esta página te quita los derechos que te da la ley como consumidor, incluido cualquier derecho a un reembolso o a cancelar dentro de un plazo determinado."] },
		{ title: "Cómo pedirlo", paras: [
			`Escribe a ${CONTACT_EMAIL} con el asunto “Refund”, desde la dirección de tu cuenta. Dinos de qué compra se trata: la fecha y, si lo tienes, el número de pedido o de factura. Normalmente respondemos en dos días hábiles. Más sobre nosotros y nuestros términos: ${SITE}/es/terms.`] },
	];
	return { title: "Política de reembolsos y desistimiento", intro: "Cómo obtener el reembolso de créditos y planes, según dónde los compraste.", glance, sections };
}
