import type { LegalContent } from "./types";
import { CONTACT_EMAIL } from "../legal";
import { WITHDRAW_DAYS } from "./facts";

// Publicado el 1 de diciembre de 2026 (R310, registro de cambios en docs/LEGAL_PUBLISHED_2026-12-01.md; misma estructura y mismas cifras que delete.ts; el inglés prevalece).
export function esDelete(): LegalContent {
	const glance = ["Lo más rápido es hacerlo en nuestras apps o en la app web (app.videomk.com): Ajustes, Eliminar cuenta.", "Si no puedes iniciar sesión, escríbenos desde el correo de tu cuenta y lo hacemos por ti.", "Al eliminar se borran tus videos, fotos, tu biblioteca Mi biblioteca, créditos, registros del plan e inicio de sesión. No se puede deshacer.", "Eliminar tu cuenta no cancela una suscripción comprada en una tienda de aplicaciones. Cancélala antes allí, o el cobro continuará.", "Algunas copias desaparecen solas según su propio plazo (hasta 90 días): consulta \"Lo que puede permanecer un tiempo\"."];
	const sections = [
		{ title: "Antes de eliminar", paras: ["Los puntos siguientes sobre suscripciones y compras se aplican a los planes de pago."], bullets: [
			"Suscripciones compradas en una tienda de aplicaciones: no podemos cancelarlas por ti. Cancela antes la suscripción en tu cuenta de la tienda. Si no la cancelas, la tienda sigue cobrándote.",
			"Suscripciones compradas en nuestro sitio web: eliminar tu cuenta no cancela la suscripción. Cancélala antes en el portal de facturación (Gestionar suscripción, en la página Plan), o se seguirá cobrando a tu tarjeta.",
			`Si compraste en nuestro sitio web en los últimos ${WITHDRAW_DAYS} días y quieres el reembolso de los créditos que no hayas usado, pídelo antes: al eliminar la cuenta se borran tus créditos y ya no podemos ver cuáles están sin usar. La Política de reembolsos y desistimiento explica cómo.`,
			"Los créditos que te queden, gratuitos, del plan o comprados, se pierden al eliminar la cuenta. Úsalos antes si los quieres."] },
		{ title: "Eliminar tu cuenta en nuestras apps o en el sitio web", bullets: [
			"Abre VideoMK (una app, o app.videomk.com en un navegador), ve a Ajustes, luego a Eliminar cuenta, y confirma. Por tu seguridad, antes te pedimos que inicies sesión de nuevo.",
			"Eliminamos tus videos, narración y fotos, tu biblioteca Mi biblioteca (fotos y videos, con sus vistas previas, huellas y clips de trabajo), las copias y descripciones de videos largos, los enlaces públicos a tus videos, tu saldo e historial de créditos, tus registros del plan y el plan de cada video. No se puede deshacer.",
			"Tus datos se eliminan en pocos minutos. Tu inicio de sesión se desactiva de inmediato y se elimina por completo en una o dos horas aproximadamente; hasta entonces no puedes usarlo, y conviene esperar ese tiempo antes de registrarte de nuevo con el mismo correo.",
			"Si iniciaste sesión con Apple, la app también le pide a Apple que deje de compartir tu cuenta con VideoMK, y puedes comprobarlo en cualquier momento en Ajustes del iPhone, bajo tu nombre, Iniciar sesión con Apple. Si iniciaste sesión con Google, puedes quitar VideoMK en tu cuenta de Google, en Seguridad, Acceso de terceros."] },
		{ title: "Si no puedes iniciar sesión", bullets: [
			`Escribe a ${CONTACT_EMAIL} desde la dirección con la que inicias sesión en VideoMK, con el asunto “Eliminar mi cuenta de VideoMK”.`,
			"Si iniciaste sesión con Apple y elegiste Ocultar mi correo, escribe desde el correo de la cuenta que aparece en la app (Ajustes), porque no podemos encontrar tu cuenta a partir de la dirección de retransmisión privada de Apple.",
			"Podemos pedirte que confirmes que eres tú, por ejemplo respondiendo a un mensaje que enviemos a esa dirección. Terminamos en un plazo de 30 días y te lo confirmamos por correo."] },
		{ title: "Lo que puede permanecer un tiempo", paras: [
			"Algunas copias quedan fuera de nuestro control o se conservan durante un plazo fijo, y después desaparecen solas:",
		], bullets: [
			"Los registros del flujo de trabajo que AWS conserva de cada video (desde este cambio solo el número de tu video y sus ajustes; en los videos más antiguos también el texto de tu petición y las opciones) los elimina AWS 90 días después de que se creó el video. No podemos eliminarlos antes.",
			"Las copias de seguridad de la base de datos pueden conservar datos eliminados hasta 35 días.",
			"Los registros técnicos se eliminan a los 14 días en la mayor parte del servicio y a los 30 días en el caso de las subidas de videos, del análisis de videos largos, de los pagos y del reenvío de correo. Los registros de nuestra herramienta interna de administración se conservan 3 meses, y su registro de auditoría de las acciones del personal, hasta 430 días. El registro de seguridad de las acciones del personal y del sistema en nuestra cuenta en la nube se conserva 400 días. Los correos enviados a nuestra dirección de soporte se guardan en bruto 7 días. Los registros contienen el identificador de tu cuenta, pero no tu correo.",
			"Si nuestro control de seguridad detuvo una petición tuya, se conserva un registro breve (tipo de motivo, hora, los primeros 160 caracteres y una huella de la petición) durante el resto de sus 90 días bajo una referencia codificada, no con los datos de tu cuenta.",
			"Los registros de pagos que la ley nos obliga a conservar, como facturas y registros fiscales, se conservan el tiempo que exija la ley, separados de tu perfil. Stripe conserva sus propios registros de cliente y de pagos, y las compras en una tienda de aplicaciones permanecen en los registros de la tienda.",
			"Los créditos gratuitos no se restituyen si te registras de nuevo: al eliminar tu cuenta se elimina tu saldo. Para garantizarlo, conservamos una huella irreversible y con sal de tu correo electrónico, de tu identidad de inicio de sesión de Google o Apple y de la clave de dispositivo de la app durante 2 años desde el día en que se concedieron los créditos gratuitos. No contiene datos de la cuenta ni puede convertirse de nuevo en ellos, y se usa únicamente para evitar que los créditos gratuitos se obtengan dos veces."] },
		{ title: "Eliminar solo algunos de tus datos", paras: [`No tienes que eliminar tu cuenta para eliminar datos. En nuestras apps y en el sitio web puedes eliminar cualquier video y cualquier foto o video de Mi biblioteca; las apps también pueden eliminar todo Mi biblioteca de una vez. Para que eliminemos cualquier otra cosa, o si no puedes hacerlo tú mismo, escribe a ${CONTACT_EMAIL} desde la dirección de tu cuenta e indica qué eliminar (si es un video, su título).`] },
	];
	return { title: "Eliminar tu cuenta", intro: "Cómo eliminar tu cuenta de VideoMK y tus datos.", glance, sections };
}
