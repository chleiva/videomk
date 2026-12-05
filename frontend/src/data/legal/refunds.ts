import type { LegalContent, Locale } from "./types";
import { CONTACT_EMAIL, SITE } from "../legal";
import { EXPERIMENTAL, WITHDRAW_DAYS } from "./facts";
import { esRefunds } from "./refunds.es";
import { jaRefunds } from "./refunds.ja";
import { koRefunds } from "./refunds.ko";

// Published 1 December 2026 (R310, changelog docs/LEGAL_PUBLISHED_2026-12-01.md). Basis: docs/PAYMENTS_DESIGN_2026-11-30.md sections 3.8 and 5.3 (recommended text; one lawyer reads it before the first live charge).
// This page describes the website checkout too, so do not link it from the iPhone app (docs/LEGAL_SIGNOFF_2026-11-30.md).
function en(): LegalContent {
	const glance = [
		"Paid plans are sold through Google Play on Android and on our website by card through Stripe; purchases on iPhone are not available yet. The purchase rules on this page apply to every purchase.",
		"Where you bought decides who refunds you. A purchase in an app store is refunded by the store. A purchase on our website is refunded by us.",
		`On our website you can ask for a full refund of credits you have not used within ${WITHDRAW_DAYS} days of buying, in any country.`,
		"Credits already used for videos are not refunded, except where the law says so or the service did not work.",
		"A video that fails on our side, or that you cancel while it is being made, gets its credits back. That is separate from buying credits.",
		"Cancelling a plan stops the next renewal. The plan stays active until the end of the period you paid for.",
	];
	const sections = [
		{ title: "Credits spent on videos (everywhere)", bullets: [
			"If a video fails on our side, or our safety check stops it, the credits it used are returned.",
			"If you cancel a video while it is being made, the credits it used are returned.",
			`Experimental features (today the Cartoon style): if you are not happy with a finished video, you can get back the credits it cost, once per account, from the video’s page and within ${EXPERIMENTAL.days} days of the video being finished. Credits that had already expired come back as credits that last ${EXPERIMENTAL.creditDays} days. After that one time, experimental videos use credits like any other video.`,
			"Credits that come back return to where they came from. If they had already expired, a failed or cancelled video returns them as credits that last 24 hours.",
			"The Terms (credits and the price list) explain these rules in full."] },
		{ title: "Purchases in an app store", paras: [
			"Apple and Google sell and charge for purchases made in their app stores, so they decide refunds under their own rules. To ask for a refund, find the purchase in your store account’s order history and request it there. We cannot refund a store purchase ourselves.",
			"If the store refunds your purchase, we remove the unused credits or the plan from your account as soon as the store tells us. If something went wrong with a purchase, email us and we will help."] },
		{ title: "Purchases on our website", paras: [
			`You can ask for a full refund of credits you have not used within ${WITHDRAW_DAYS} days of buying, in any country, from the Plan page of the website or at ${CONTACT_EMAIL}. Credits already used are not refunded, except where the law says otherwise or the service did not work.`,
			"If you cancel a plan, it stays active until the end of the period you paid for and does not renew. Cancel in the billing portal: the Manage subscription button on the Plan page of the website.",
			"On the website you pay by card on Stripe’s hosted checkout page. Stripe is the seller of record and handles the tax; the prices shown include tax. We review every refund request and answer by email.",
			"The refund goes back to the payment method you used. How long it takes to show up depends on your bank or card company."] },
		{ title: "Your right to withdraw (UK and EU)", paras: [
			`If you live in the UK or the EU you normally have the right to withdraw from an online purchase within ${WITHDRAW_DAYS} days without giving a reason. For digital content and services, that right ends once we have started providing them if you asked us to start at once and understood that you would lose the right.`,
			"So that you can ask for it, our checkout on the website asks you to agree to two statements before you pay, and keeps a record of your agreement:",
		], bullets: [
			"“I want my credits and plan to start now, and I agree that VideoMK can begin providing the service immediately.”",
			"“I understand that once I use credits or the service has been provided, I lose my right to cancel for those credits and that service.”"],
			after: [`We do not rely on these statements alone: whatever they say, we refund credits you have not used within ${WITHDRAW_DAYS} days of buying on our website. While the ${WITHDRAW_DAYS} days run, the Plan page of the website shows a button, “Withdraw from this purchase”, followed by a confirm step.`] },
		{ title: "What happens to your credits after a refund", bullets: [
			"Credits from a refunded purchase that are still unused are removed from your balance.",
			"If a refunded plan ends, the unused plan credits are removed too. Credits you bought separately stay.",
			"If you have already used some of the credits, we remove what is left. Your balance never goes below zero and you do not owe us the difference. Your Usage page shows a line called Refund adjustment with the number.",
			"If a payment is disputed with your bank and the dispute is lost, the same rules apply. If a refund or dispute is reversed in your favour, we put back what we removed.",
			"Asking for repeated refunds after using the credits may lead us to review the account, and to pause purchases or video creation while we do."] },
		{ title: "Cancelling a plan", paras: [
			"You cancel where you bought: in your store account’s subscription settings for a store purchase, or in the billing portal (Manage subscription on the Plan page of the website) for a website purchase. Cancelling stops the next renewal. There is no refund for the rest of a period you have already paid for, except as this policy or the law says. Deleting your account or the app does not cancel a subscription bought in a store."] },
		{ title: "Your legal rights", paras: [
			"Nothing on this page takes away rights the law gives you as a consumer, including any right to a refund or to cancel within a set period."] },
		{ title: "How to ask", paras: [
			`Email ${CONTACT_EMAIL} with the subject “Refund”, from the address on your account. Tell us which purchase it is: the date and, if you have it, the order or invoice number. We usually reply within two working days. More about us and our terms: ${SITE}/terms.`] },
	];
	return { title: "Refund and withdrawal policy", intro: "How to get a refund for credits and plans, depending on where you bought them.", glance, sections };
}

export function getRefunds(locale: Locale): LegalContent {
	return locale === "es" ? esRefunds() : locale === "ko" ? koRefunds() : locale === "ja" ? jaRefunds() : en();   // ko, ja: machine translation, English prevails
}
