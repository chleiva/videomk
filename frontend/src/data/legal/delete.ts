import type { LegalContent, Locale } from "./types";
import { CONTACT_EMAIL } from "../legal";
import { WITHDRAW_DAYS } from "./facts";
import { esDelete } from "./delete.es";
import { jaDelete } from "./delete.ja";
import { koDelete } from "./delete.ko";

// Published 1 December 2026 (R310, changelog docs/LEGAL_PUBLISHED_2026-12-01.md): checked against docs/ACCOUNT_DELETION.md and backend/lambdas/common/deletion.py (see docs/LEGAL_SIGNOFF_2026-11-30.md).
function en(): LegalContent {
	const glance = ["The quickest way is in our apps or in the web app (app.videomk.com): Settings, Delete account.", "If you cannot sign in, email us from the address on your account and we do it for you.", "Deleting removes your videos, photos, My media library, credits, plan records and sign-in. It cannot be undone.", "Deleting your account does not cancel a subscription bought in an app store. Cancel it there first, or billing continues.", "A few copies disappear on their own timetable (up to 90 days): see \"What can remain for a while\"."];
	const sections = [
		{ title: "Before you delete", paras: ["The points below about subscriptions and purchases apply to paid plans."], bullets: [
			"Subscriptions bought in an app store: we cannot cancel them for you. Cancel the subscription in your store account first. If you do not cancel, the store keeps charging you.",
			"Subscriptions bought on our website: deleting your account does not cancel the subscription. Cancel it first in the billing portal (Manage subscription on the Plan page), or the card keeps being charged.",
			`If you bought on our website in the last ${WITHDRAW_DAYS} days and want a refund of credits you have not used, ask first: deleting the account removes your credits, so we can no longer see what is unused. The Refund and withdrawal policy explains how.`,
			"Credits you have left, free, plan or bought, are lost when the account is deleted. Use them first if you want them."] },
		{ title: "Delete your account in our apps or on the website", bullets: [
			"Open VideoMK (an app, or app.videomk.com in a browser), go to Settings, then Delete account, and confirm. For your security we ask you to sign in again first.",
			"We delete your videos, narration and photos, your My media library (photos and videos, with their previews, fingerprints and working clips), copies and descriptions of long videos, public links to your videos, your credit balance and history, your plan records and the plan behind each video. This cannot be undone.",
			"Your data is removed within minutes. Your sign-in is switched off straight away and removed completely within about an hour or two; until then you cannot use it, and you should wait that long before signing up again with the same email.",
			"If you signed in with Apple, the app also asks Apple to stop sharing your account with VideoMK, and you can check it any time in your iPhone’s Settings under your name, Sign in with Apple. If you signed in with Google, you can remove VideoMK in your Google Account under Security, Third-party access."] },
		{ title: "If you cannot sign in", bullets: [
			`Email ${CONTACT_EMAIL} from the address you use to sign in to VideoMK, with the subject “Delete my VideoMK account”.`,
			"If you signed in with Apple and chose Hide My Email, write from the account email shown in the app (Settings), because we cannot find your account from Apple’s private relay address.",
			"We may ask you to confirm it is you, for example by replying to a message we send to that address. We finish within 30 days and confirm by email."] },
		{ title: "What can remain for a while", paras: [
			"Some copies are outside our control or kept for a fixed time, and then disappear by themselves:",
		], bullets: [
			"Workflow records kept by AWS for each video (since this change only your video number and its settings; for older videos also the text of your request and options) are removed by AWS 90 days after the video was made. We cannot delete them sooner.",
			"Database backups can hold deleted data for up to 35 days.",
			"Technical logs are deleted after 14 days for most of the service and after 30 days for video uploads, long-video analysis, payments and email forwarding. Logs of our internal admin tool are kept for 3 months, and its audit trail of staff actions for up to 430 days. The security log of staff and system actions on our cloud account is kept for 400 days. Emails sent to our support address are kept in raw form for 7 days. Logs hold your account id but not your email address.",
			"If our safety check stopped a request of yours, a short record (type of reason, time, the first 160 characters and a fingerprint of the request) is kept for the rest of its 90 days under a scrambled reference, not your account details.",
			"Records of payments that the law requires us to keep, such as invoices and tax records, are kept for as long as the law requires, apart from your profile. Stripe keeps its own customer and payment records, and purchases in an app store stay in the store’s records.",
			"Free credits are not restored if you sign up again: deleting your account removes your balance. To make sure of that, we keep a salted, one-way fingerprint of your email address, of your Google or Apple sign-in identity and of the app’s device key for 2 years from the day the free credits were given. It holds no account details and cannot be turned back into them, and it is used solely to stop free credits being collected twice."] },
		{ title: "Delete only some of your data", paras: [`You do not have to delete your account to delete data. In our apps and on the website you can delete any video and any photo or video in My media; the apps can also delete everything in My media at once. To have anything else deleted, or if you cannot do it yourself, email ${CONTACT_EMAIL} from the address on your account and say what to delete (for a video, its title).`] },
	];
	return { title: "Delete your account", intro: "How to delete your VideoMK account and data.", glance, sections };
}

export function getDelete(locale: Locale): LegalContent {
	return locale === "es" ? esDelete() : locale === "ko" ? koDelete() : locale === "ja" ? jaDelete() : en();   // ko, ja: machine translation, English prevails
}
