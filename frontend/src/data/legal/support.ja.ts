// Machine translation by Claude (4 Dec 2026) of the English draft of 1 December 2026; not reviewed by a native speaker or a lawyer; the English text prevails.
import type { LegalContent } from "./types";
import { CONTACT_EMAIL, SITE } from "../legal";

export function jaSupport(): LegalContent {
	const glance = [`ヘルプ、プライバシーに関するご請求、アカウントの削除、動画の報告は ${CONTACT_EMAIL} までメールでご連絡ください。`, "アカウントのメールアドレスと、動画に関するお問い合わせの場合はその動画のタイトルをご記載ください。"];
	const sections = [
		{ title: "ヘルプ", paras: [`${CONTACT_EMAIL} 宛てに連絡すること。当社は通常、二営業日以内に返信する。`, "使用しているアプリまたはデバイス、アカウントのメールアドレス（パスワードは不要）、および発生した事象を記載すること。動画に関するお問い合わせの場合は、その動画のタイトルを添えること。"] },
		{ title: "動画の報告", paras: ["VideoMKで作成された動画が有害、違法または権利侵害であると思われる場合は、当社のアプリまたはウェブサイトの動画のメニューにある「この動画を報告」、共有された動画のページにある「報告」リンクを利用するか、件名を「Notice」として、動画のタイトルと問題点をメールで送ること。当社はこれを確認し、利用規約に違反する場合は当該動画を削除する。著作権に関する通知は、利用規約の第19条に従うものとする。"] },
		{ title: "動画の作成が一時停止または保留された場合、またはリクエストが誤って停止された場合", paras: [`アカウントのメールアドレスから ${CONTACT_EMAIL} までメールを送ること。担当者が確認し、誤りであった場合は一時停止または保留を解除する。`] },
		{ title: "利用者のデータとアカウント", paras: [`プライバシーポリシーは ${SITE}/ja/privacy に、利用規約は ${SITE}/ja/terms に掲載している。アカウントとデータを削除するには、${SITE}/ja/delete-account を参照すること。プライバシーに関するあらゆる請求（データの写し、訂正、異議）は、${CONTACT_EMAIL} までメールで行うこと。`] },
	];
	return { title: "サポート", intro: "VideoMKへのお問い合わせ方法です。", glance, sections };
}
