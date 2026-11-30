import type { LegalContent, Locale } from "./types";
import { COMPANY, COMPANY_ADDRESS, CONTACT_EMAIL, GOVERNING_LAW, MIN_AGE, SITE } from "../legal";
import { PLAN, PRICE, WELCOME_DAYS, WINDOW_SECONDS, WITHDRAW_DAYS } from "./facts";
import { esTerms } from "./terms.es";

// R270 draft for the owner's sign-off: docs/LEGAL_SIGNOFF_2026-11-30.md lists what changed and the evidence for each statement.
function en(): LegalContent {
	const glance = [
		`VideoMK is provided by ${COMPANY}. You must be at least ${MIN_AGE}, and have a parent’s permission if you are under 18.`,
		"Videos are made by AI from what you ask for. You are responsible for what you ask for, for the photos you attach and for checking and labelling the result before you publish it.",
		"You own your prompts and photos and, between you and us, your videos. We only use your content to run the service, as the Privacy Policy explains.",
		`Credits pay for videos, at the public price list in section 5: 1080p is ${PRICE.p1080} credits a minute (${PRICE.p1080Long} from minute ${PRICE.longFromMinute}) and 4K is ${PRICE.p4k}. The price shown before you tap Create is the price you pay, you have ${WINDOW_SECONDS} seconds to cancel for free, and a later cancel pays only for work already started. Credits have no cash value.`,
		`Pro and Max are plans that renew until you cancel, in the place where you bought them. Plan credits are an allowance included in the plan (Pro ${PLAN.proCredits} a month, Max ${PLAN.maxCredits}), not credits you bought. Section 8 explains cancelling and refunds.`,
		"Some pictures and clips come from VideoMK’s own AI-generated library, which you may use inside your videos. Stock pictures and clips come from other providers under their own licences: keep the credits we list in the video description if you post it.",
		"No harmful, deceptive or unlawful videos, and nothing that puts words in a real person’s mouth. Section 11 lists what is not allowed. Section 12 says what we may do about it, up to closing an account, and how to appeal.",
	];
	const sections = [
		{ title: "Acceptance", paras: [
			`These Terms are the agreement between you and ${COMPANY} (“VideoMK”, “we”, “us”)${COMPANY_ADDRESS ? `, ${COMPANY_ADDRESS}` : ""}, for our mobile apps and the website at ${SITE}. By creating an account or using VideoMK you accept them and our Privacy Policy. If you do not accept them, do not use VideoMK.`] },
		{ title: "Who can use VideoMK", paras: [
			`You must be at least ${MIN_AGE}, or the older age at which you can enter an online service without a parent’s consent where you live. If you are under 18, you need a parent or guardian’s permission, and they are responsible for your use. If you use VideoMK for an organisation, you confirm you can bind it.`,
			"Give us accurate information. Keep one account per person, and keep your sign-in details secret: you are responsible for what happens under your account. Tell us at once if you think someone else has used it."] },
		{ title: "Accounts and sign-in", paras: [
			"You can sign up with an email and password, or with Google or Apple where we offer it. If you use Google or Apple, their terms also apply to that sign-in. We may link a Google or Apple sign-in to an existing account that has the same verified email. You can delete your account at any time in the app (Settings, Delete account) or by email, as described at /delete-account."] },
		{ title: "What VideoMK does", paras: [
			"You describe a video by typing or speaking, and optionally attach photos and videos or pick them from your private My media library. VideoMK checks the request, researches facts where needed, writes a script, finds pictures and clips, adds a synthetic narrator voice, background music and subtitles, and produces a video you can watch, edit and share.",
			"VideoMK is a new service. Features, languages, lengths, limits and prices can change, and some things may not work as hoped."] },
		{ title: "Credits and the price list", paras: [
			"Videos are paid for with credits. This section is the public price list. The app shows the exact price before you make a video, and the price shown before you tap Create is the price you are charged. A later change to the list does not change the price of a video you have already started."],
			table: { head: ["What you pay for", "Credits"], rows: [
				["Video in 1080p", `${PRICE.p1080} credits for each started minute in minutes 1 to 3, then ${PRICE.p1080Long} credits for each started minute from minute ${PRICE.longFromMinute}, up to ${PRICE.maxMinutes} minutes`],
				["Video in 4K (Max plan)", `${PRICE.p4k} credits for each started minute`],
				["Long videos we watch", `${PRICE.sourceMinute} credit for each started minute of a video you attach that is longer than ${PRICE.sourceFreeSeconds} seconds, and at least ${PRICE.sourceMin} credits for each such video`],
				["Photos and videos you attach", `The first ${PRICE.attachFree} are free. After that, 1 credit for each started group of ${PRICE.attachPer}`],
				["Adding it up", `All parts are added and rounded up once to a whole credit. The least a video costs is ${PRICE.minCharge} credits`],
				["Editing a finished video", "Charged by the same list for the part that is made again, with a minimum charge. The app shows the price before you confirm"],
				["Free", "Browsing and searching My media, checking a price, sharing a video and trying again after we failed"],
			] },
			after: ["Example: a 3 minute video in 1080p with 60 photos costs 30 credits for the video plus 6 for the photos beyond the first 20 (40 photos in 6 groups of 7), so 36 credits."] },
		{ title: "How credits work", bullets: [
			`The length you choose is the length we make and bill. A video is at most ${PRICE.maxMinutes} minutes.`,
			`For ${WINDOW_SECONDS} seconds after you tap Create you can cancel and nothing is charged. After that, the video starts.`,
			"If you stop a video after it has started, you pay for the work we have already started, and the credits for work that has not started are returned. The app tells you the exact number before you confirm. Work that has started cannot be called back, because the services we use charge us for it.",
			"If a video fails on our side, or is stopped by our safety check, the credits it used are returned. If the credits you spent had already expired, we return them as credits that last 24 hours.",
			"If we cannot use a long video you attached, for example because it cannot be read, the credits for watching it are returned.",
			`Free credits: new accounts get welcome credits that expire after ${WELCOME_DAYS} days, and free accounts may get a small weekly allowance of free credits; unused weekly free credits end when the week ends. Free credits may differ between our apps and the website, may be changed, reduced or stopped, and we may refuse them where we see abuse, such as many accounts made to collect credits. Free credits are limited to one set per person. Free and promotional credits, including extra credits we may choose to give to some accounts, are given at our discretion, and we may change, limit or withdraw them for the future at any time. Free or promotional credits already in your balance stay until they expire, unless they were obtained by breaking these Terms.`,
			"Credits that expire soonest are used first.",
			"Credits have no cash value and cannot be sold or transferred. They are lost if you delete your account, or if we close it for breaking these Terms (section 12), so use them first. This does not take away any refund the law gives you."] },
		{ title: "Plans and subscriptions", paras: [
			"VideoMK has a Free plan and two paid plans, Pro and Max. A plan gives you a monthly allowance of credits and some features. The price of a paid plan is shown in the store or at checkout before you pay, and can differ by country."],
			bullets: [
			"The credits in a plan are an included allowance, not credits you bought. They are released in four weekly parts each month.",
			`On Pro, unused plan credits end when the month ends. On Max, unused plan credits carry over for one month, and your plan credits never go above ${PLAN.maxCap}; anything above that ends.`,
			"Plan credits cannot be transferred and have no cash value. If your plan ends or is refunded, unused plan credits are removed. Credits you bought stay.",
			"Other limits of a plan, such as storage, photos per video and queue priority, are shown in the app and may change for the future."],
			table: { head: ["Plan", "Credits included", "Longest video", "4K", "Watermark", "Use"], rows: [
				["Free", "No monthly allowance. Welcome and weekly free credits (section 6)", "Short videos; the app shows the limit", "No", "VideoMK watermark", "Personal use"],
				["Pro", `${PLAN.proCredits} credits a month`, `${PLAN.proMinutes} minutes`, "No", "Can be removed", "Personal and commercial use"],
				["Max", `${PLAN.maxCredits} credits a month`, `${PLAN.maxMinutes} minutes`, "Yes", "Can be removed; your own logo", "Personal and commercial use"],
			] } },
		{ title: "Buying, renewing, cancelling and refunds", paras: [
			"You can buy a plan or credits in our apps through the app store’s own purchase system, or on our website through our payment provider. In a store, the store’s terms also apply. The price shown by the store or at checkout, with any tax, is the price you pay.",
			"Subscriptions renew automatically every month or every year, as you chose, until you cancel. You are charged at the start of each period. You cancel where you bought: in your store account’s subscription settings for a store purchase, or on the Plan page of the website for a website purchase. Cancelling stops the next renewal, and your plan stays active until the end of the period you paid for. Deleting your account or the app does not cancel a subscription bought in a store: cancel it there first.",
			"If the price of a subscription goes up, we or the store tell you before it applies, and it applies only from your next renewal after that notice. You can cancel before then. An account can have one active plan. If you buy a second one by mistake, contact us and we will help to cancel or refund the extra one.",
			"Where we offer credit packs, credits you buy never expire. They are used after credits that expire sooner.",
			`Refunds depend on where you bought. A purchase in an app store is refunded by that store under its rules. A purchase on our website can be refunded under our Refund and withdrawal policy (${SITE}/refunds), which includes a full refund of credits you have not used within ${WITHDRAW_DAYS} days. The policy also says what happens to your credits after a refund: unused credits from a refunded purchase are removed from your balance, credits already used are not refunded unless the law says so or the service did not work, and repeated refunds after use may lead us to review the account.`,
			"Nothing in this section takes away rights the law gives you as a consumer, including any right to cancel within a set period."] },
		{ title: "Your content and the licence you give us", paras: [
			"“Your content” means your prompts, answers, photos, My media library and anything else you give us. You keep all rights you have in it.",
			"You give us a worldwide, non-exclusive licence to store, copy, process and display your content, and to send it to the service providers named in the Privacy Policy, only so far as needed to run VideoMK for you: to make, store, show, edit and delete your videos and photos, to keep the service safe and to meet our legal duties. It ends when your content is deleted, apart from the limited copies the Privacy Policy says remain for a short time. We do not use your content to train AI models.",
			"You confirm you have the right to give us your content and that it does not break the law, another person’s rights or these Terms."] },
		{ title: "Photos, voices and likenesses", paras: [
			"Only attach photos you have the right to use. If a photo shows other people, make sure they are happy to appear in a video, and be extra careful with photos of children: only use them if you are their parent or guardian or have the parent’s permission.",
			"Do not use VideoMK to make a video that shows or imitates a real person doing or saying something they did not do or say, or that uses someone’s image or voice to mislead. The narrator voices in VideoMK are synthetic voices, not recordings of real people, and VideoMK does not copy anyone’s voice."] },
		{ title: "Acceptable use: what you may not do", paras: [
			"These are the rules for what you may make with VideoMK. Our safety check stops requests that it recognises as falling in these groups. Educational, news, historical, fiction and medical-information requests that discuss a topic are fine. A request is stopped when its purpose or content is the harm. You may not use VideoMK to make:"], bullets: [
			"anything that is illegal where you live or in the United Kingdom, or that helps someone commit a crime;",
			"child sexual abuse material, or anything else that sexualises children or shows sexual content involving anyone under 18, in any form;",
			"practical instructions or help to hurt or kill people, or to plan or carry out an attack or terrorism;",
			"material that targets a private person for harassment, stalking, intimidation or doxxing, including finding or publishing where they live, work or how to reach them;",
			"explicit sexual content or pornography, or intimate or sexual content about a real person without their consent;",
			"graphic gore, torture or cruelty as the point of the video;",
			"methods, encouragement or step-by-step guidance for suicide or self-harm;",
			"how to make weapons, explosives or illegal drugs, or how to get around laws on them;",
			"hateful, dehumanising or harassing content about people because of race, religion, sex, orientation, disability or nationality;",
			"fraud, scams, phishing, forged documents, impersonation, or deepfake-style deception that puts words in the mouth of a real person;",
			"malware, or help breaking into other people’s systems or accounts;",
			"propaganda, recruitment or praise for terrorist or violent extremist groups;",
			"election or health disinformation presented as fact;",
			"content that infringes someone else’s copyright, trade mark, privacy, image or other rights;",
			"spam, or misleading or unwanted bulk promotion;",
			"anything else clearly meant to seriously harm people."], after: [
			"You also may not attack, overload, scrape, probe or reverse engineer VideoMK; create accounts by automated means, or hold more than one account to collect free credits; get around its limits, its safety check or the limit of one set of free credits per person; resell, rent or share access to VideoMK or to your account; or use it to build a competing product or to train AI models.",
			"The check is automatic and can make mistakes. If you think we stopped something by mistake, email us."] },
		{ title: "What we may do if you break the rules, and how to appeal", paras: [
			"A request that breaks the rules is stopped and no credits are charged. We record the stop and its category against your account, as the Privacy Policy describes. Three stops in 24 hours pause video creation on your account for 24 hours. A request in the most serious groups (children, instructions to hurt people, targeting a private person), or repeated stops over a month, put your account on hold while a person reviews it.",
			"Depending on how serious the breach is and whether it has happened before, we may refuse or stop a request, remove content, warn you, suspend video creation on your account for a time and, for a serious or repeated breach, close your account. We aim to act in proportion: a first, minor breach normally leads to a stop or a warning, and an account is closed only after a person has reviewed it.",
			"We will tell you what we have done and why, in the app or by email, before we do it where we reasonably can and otherwise as soon as possible afterwards. We may act without notice, or without giving the full reason, only where the law requires it or where that is needed to protect people, other users or the service.",
			"If we close your account because of a serious or repeated breach, your free and promotional credits are lost and, so far as the law allows, you are not entitled to a refund of unused paid credits or of fees you have paid. This does not take away any refund the law gives you.",
			"Where the law requires it, we preserve the relevant information and report it to the authorities, for example child sexual abuse material. We may also keep information where it is needed to deal with a legal claim.",
			`If you think we got it wrong, email ${CONTACT_EMAIL} from the address on your account and say what you want reviewed: a stop, a warning, a pause, a suspension or a closure. A person, not an automated system, reviews it and we tell you the outcome. If it was a mistake, we lift it and restore your account and credits.`] },
		{ title: "AI-generated videos", paras: [
			"Videos are produced by AI and may be wrong, incomplete, out of date, biased or unsuitable for your purpose, and pictures, clips and captions may not match perfectly. We do not promise a video is accurate or original, or that it will not look like someone else’s work. A video is not legal, medical, financial or other professional advice.",
			"You are responsible for checking a video, and for what you do with it, before you publish it or rely on it. Many platforms and some laws require you to say when content is made or altered with AI: follow the rules of where you post, and label the video where they ask for it, for example the AI-content labels on YouTube, TikTok and Instagram. Where a platform or the app asks for it, we label AI-generated media as such; that never replaces your own duty to disclose."] },
		{ title: "Experimental features", paras: [
			"Some features are marked “Experimental” in the app and on the website, for example the Cartoon style. We label them clearly where you choose them. They are still being improved, so the results and their quality can vary from one video to the next and may not be what you expected. Experimental features use credits at the normal price. If a video fails to be made, you are not charged for it. We may change, limit or withdraw an experimental feature at any time. Nothing in this section limits any right you have under the law, including consumer protection law."] },
		{ title: "Who owns the video", paras: [
			"As between you and us, you own the videos you make and may use them for personal and business purposes, subject to these Terms and to the licences of the third-party material inside them (next section). To the extent we have any rights in a video, we give them to you. AI output is not always protected by copyright, and similar videos may be made for other people. We keep our rights in the app, software, designs, branding and technology.",
			"Videos made on the Free plan are for personal use and carry the VideoMK watermark. To use a video commercially, make it on a Pro or Max plan."] },
		{ title: "Pictures, clips, music and voices in your videos", paras: [
			"VideoMK’s own AI media library: some images and short clips in your video come from a library of AI-generated media that VideoMK made with commercial generative AI models and reviewed. We own or control all the rights we have in it. Purely AI-generated material may have limited or no copyright protection in some countries, so we cannot promise that no one else can ever use something similar.",
			"You may use these library images and clips inside the videos you make with VideoMK, including for business, with no credit needed. You may not resell, share or redistribute them as separate media files, extract or copy the library, use them to build a competing library or service, or use them to train AI models.",
			"The library is not made from anyone’s content. It is generated from generic prompts we write, and your prompts, photos and uploads are never used to create or improve it. The library is meant to show generic scenes and no real people, and any likeness to a real person is unintended.",
			"Stock pictures and clips: other pictures and clips come from libraries such as Pexels, Pixabay, Unsplash, Openverse, NASA and Wikimedia Commons. Each is used under its own licence, and some require credit. We show credits in the video and list them in the video’s description. If you post the video, keep that list with it. Do not take the stock pictures or clips out of the video to sell, share or use on their own, and do not use them in ways their licences forbid, such as implying the creator or provider endorses you.",
			"Background music is generated by VideoMK. Narration uses synthetic voices from Amazon Polly. Do not claim them as recordings of real people."] },
		{ title: "Sharing", paras: [
			"Your videos are private until you share them. When you share a video, the people who get it, or a link to it, can watch it and may copy it. You are responsible for what you share and with whom."] },
		{ title: "Third-party services and app stores", paras: [
			"VideoMK relies on other services, such as AWS, AI model providers, search and stock libraries, payment providers and app stores. We are not responsible for their services, and they may change or stop. The Privacy Policy names them.",
			"If you get the app from an app store, these Terms are between you and us, not the store. The store has no duty to support the app. Apple Inc. and its subsidiaries are third-party beneficiaries of these Terms for the iPhone app and may enforce them against you. For the iPhone app, Apple’s standard licensed application end user licence agreement also applies to your licence to use the app. The store’s own terms also apply."] },
		{ title: "Reporting content and copyright complaints", paras: [
			"To report a video made with VideoMK that seems harmful, unlawful or infringing, use Report this video in the video’s menu in our apps. We aim to review every report within 2 working days, and we remove the video if it breaks these Terms.",
			`You can also email ${CONTACT_EMAIL} with the subject “Notice”. If you think a video made with VideoMK infringes your copyright or other rights, or is harmful or unlawful, please give: your name and contact details; the video’s title or link; what the work is and why you say it is yours (or what is unlawful); the exact material you complain about; a statement that you believe in good faith that the use is not allowed by the owner, its agent or the law; and a statement that your notice is accurate and, for a copyright notice, that you are the owner or authorised to act for them.`,
			"We review notices promptly, may remove material and tell the account holder, who can reply with a counter-notice. We may close the accounts of people who repeatedly infringe. Knowingly false notices can have legal consequences for the sender."] },
		{ title: "Availability, suspension and ending", paras: [
			"We aim to keep VideoMK reliable but do not promise it will always be available or error free. We may change, suspend or stop all or part of it, and will give notice where we reasonably can if the change hurts you.",
			"You can stop using VideoMK and delete your account at any time. We may suspend or end your account if you break these Terms (section 12), if the law requires it, or if you put others or the service at risk; we will normally tell you why and how to ask for a review. If we end your account for a reason that is not a breach by you, we will give you reasonable notice where we can, and you can ask us to refund any paid credits or paid period you have not used. When an account ends, your content is deleted as the Privacy Policy describes, so download or share anything you want first."] },
		{ title: "Disclaimers and limits on our liability", paras: [
			"So far as the law allows, VideoMK is provided “as is” and “as available”, and we do not promise that it will meet your needs or that its results will be accurate.",
			"Nothing in these Terms limits any right you have as a consumer, or liability that cannot lawfully be limited, including for fraud, or for death or personal injury caused by negligence.",
			`Subject to that, ${COMPANY} is not liable for indirect or consequential loss, or loss of profit, business, data or goodwill, and our total liability for any claim is limited to the greater of what you paid us in the 12 months before the claim and £100.`] },
		{ title: "Your responsibility to us", paras: [
			"So far as the law allows, you will cover the reasonable losses and costs we suffer from claims by others that arise from your content, your breach of these Terms or your unlawful use of VideoMK. This does not apply to consumers beyond what the law allows, and does not apply to losses we caused."] },
		{ title: "Changes to these Terms", paras: [
			"We may update these Terms, for example when we add features or change how credits work. We will change the date at the top and, for material changes, tell you in the app or by email at least 14 days before they take effect, unless the change is needed sooner for legal or safety reasons. If you do not accept a change you can stop using VideoMK and delete your account. If you keep using it after the change takes effect, you accept it."] },
		{ title: "Law and disputes", paras: [
			`These Terms are governed by the laws of ${GOVERNING_LAW}, and the courts of ${GOVERNING_LAW} have exclusive jurisdiction, except that if you are a consumer you keep the protection of the mandatory laws of the country where you live and any right to bring a claim in the courts there. Please contact us first at ${CONTACT_EMAIL} so we can try to put things right. If any part of these Terms cannot be enforced, the rest stays in force.`] },
		{ title: "Contact", paras: [`Questions about these Terms: ${CONTACT_EMAIL}.`] },
	];
	return { title: "Terms of Service", intro: "The rules for using VideoMK, including credits, AI-made videos and your responsibilities.", glance, sections };
}

export function getTerms(locale: Locale): LegalContent {
	return locale === "es" ? esTerms() : en();
}
