// Machine translation by Claude (4 Dec 2026) of the English draft of the subscription copy (R270); not reviewed by a native speaker or a lawyer; the English text prevails.
// Same store rules as subscription.ts: the Apple strings never name Google or the website, the Google strings never name Apple or the website,
// the shared strings name no store and no website, and a plan is a monthly allowance of credits. App register: Korean 해요체, Japanese です・ます.
// pro, max, cap: the plan numbers already formatted by the caller (as getSubscriptionCopy does).
import type { SubscriptionCopy } from "./subscription";
import { PLAN, WITHDRAW_DAYS } from "./facts";

export function koSubscriptionCopy(pro: string, max: string, cap: string): SubscriptionCopy {
	return {
		includes: {
			pro: `Pro. 매월 ${pro}크레딧, 매주 나누어 지급돼요. 최대 ${PLAN.proMinutes}분 길이의 동영상. 워터마크 없음. 내 미디어 저장 공간 ${PLAN.proStorageGb} GB.`,
			max: `Max. 매월 ${max}크레딧, 매주 나누어 지급돼요. 최대 ${PLAN.maxMinutes}분 길이의 동영상, 4K 지원. 워터마크 없음 또는 내 로고 사용. 내 미디어 저장 공간 ${PLAN.maxStorageGb} GB.`,
		},
		allowance: {
			pro: "요금제 크레딧은 매월 포함된 제공량이에요. 사용하지 않은 크레딧은 그달이 끝나면 소멸해요.",
			max: `요금제 크레딧은 매월 포함된 제공량이에요. 사용하지 않은 크레딧은 한 달 동안 이월되며, 최대 ${cap}크레딧까지 이월돼요.`,
		},
		renewal: { month: "해지할 때까지 매월 자동으로 갱신돼요.", year: "해지할 때까지 매년 자동으로 갱신돼요." },
		apple: {
			charge: "구매를 확인하면 Apple 계정으로 요금이 청구돼요. 현재 기간이 끝나기 최소 24시간 전에 해지하지 않으면 구독이 자동으로 갱신되며, 갱신 요금은 기간이 끝나기 전 24시간 이내에 계정으로 청구돼요.",
			cancel: "Apple 계정 설정의 구독에서 언제든지 구독을 관리하거나 해지할 수 있어요. 앱을 삭제해도 구독은 해지되지 않아요.",
		},
		google: {
			charge: "구매를 확인하면 Google Play 계정으로 요금이 청구돼요. 해지할 때까지 구독이 자동으로 갱신돼요.",
			cancel: "Google Play 구독 페이지에서 언제든지 해지할 수 있어요. 앱을 삭제해도 구독은 해지되지 않아요.",
		},
		web: {
			charge: "지금 요금이 청구되고, 이후 각 기간이 시작될 때마다 청구돼요. 해지할 때까지 자동으로 갱신돼요.",
			cancel: "요금제 페이지에서 언제든지 해지할 수 있어요. 요금제는 결제한 기간이 끝날 때까지 유지돼요.",
			refund: `환불 및 청약철회 정책을 확인해 주세요. 사용하지 않은 크레딧은 ${WITHDRAW_DAYS}일 이내에 전액 환불돼요.`,
		},
		buttons: { subscribe: "구독하기", manage: "구독 관리", restore: "구매 복원", termsApple: "이용약관(EULA)", terms: "이용약관", privacy: "개인정보 처리방침" },
		managedElsewhere: "이 요금제는 이 앱 밖에서 구매했어요. 구매한 곳에서 변경하거나 해지해 주세요.",
		deleteWarning: "계정을 삭제해도 구독은 해지되지 않아요. 해지할 때까지 스토어에서 요금이 계속 청구돼요.",
		packs: "구매한 크레딧은 만료되지 않아요.",
		checkout: {
			consent1: "내 크레딧과 요금제가 지금 시작되기를 원하며, VideoMK가 즉시 서비스 제공을 시작하는 데 동의합니다.",
			consent2: "크레딧을 사용하거나 서비스가 제공되면 해당 크레딧과 서비스에 대한 청약철회권을 잃는다는 것을 이해합니다.",
			withdraw: "이 구매 철회",
		},
	};
}

export function jaSubscriptionCopy(pro: string, max: string, cap: string): SubscriptionCopy {
	return {
		includes: {
			pro: `Pro。毎月${pro}クレジット、毎週分けて付与されます。最長${PLAN.proMinutes}分の動画。ウォーターマークなし。マイメディアの保存容量${PLAN.proStorageGb} GB。`,
			max: `Max。毎月${max}クレジット、毎週分けて付与されます。最長${PLAN.maxMinutes}分の動画、4K対応。ウォーターマークなし、または独自のロゴ。マイメディアの保存容量${PLAN.maxStorageGb} GB。`,
		},
		allowance: {
			pro: "プランのクレジットは、毎月含まれる付与分です。使わなかったクレジットは、その月の終わりに失効します。",
			max: `プランのクレジットは、毎月含まれる付与分です。使わなかったクレジットは翌月に限り繰り越され、上限は${cap}クレジットです。`,
		},
		renewal: { month: "解約するまで毎月自動的に更新されます。", year: "解約するまで毎年自動的に更新されます。" },
		apple: {
			charge: "お支払いは購入の確定時にAppleアカウントに請求されます。現在の期間が終了する24時間以上前に解約しない限り、サブスクリプションは自動的に更新され、更新料金は期間終了前の24時間以内にアカウントに請求されます。",
			cancel: "Appleアカウント設定の「サブスクリプション」から、いつでもサブスクリプションを管理または解約できます。アプリを削除しても解約されません。",
		},
		google: {
			charge: "お支払いは購入の確定時にGoogle Playアカウントに請求されます。サブスクリプションは解約するまで自動的に更新されます。",
			cancel: "Google Playの定期購入ページから、いつでも解約できます。アプリを削除しても解約されません。",
		},
		web: {
			charge: "今すぐ請求され、その後は各期間の開始時に請求されます。解約するまで自動的に更新されます。",
			cancel: "プランページからいつでも解約できます。プランは、お支払い済みの期間の終了まで有効です。",
			refund: `「返金および撤回に関するポリシー」をご覧ください。未使用のクレジットは${WITHDRAW_DAYS}日以内であれば全額返金されます。`,
		},
		buttons: { subscribe: "登録する", manage: "サブスクリプションを管理", restore: "購入を復元", termsApple: "利用規約（EULA）", terms: "利用規約", privacy: "プライバシーポリシー" },
		managedElsewhere: "このプランはこのアプリ以外で購入されました。購入した場所で変更または解約してください。",
		deleteWarning: "アカウントを削除しても、サブスクリプションは解約されません。解約するまで、ストアでの請求が続きます。",
		packs: "購入したクレジットに有効期限はありません。",
		checkout: {
			consent1: "クレジットとプランを今すぐ開始することを希望し、VideoMKが直ちにサービスの提供を開始することに同意します。",
			consent2: "クレジットを使用した場合またはサービスが提供された場合、当該クレジットおよび当該サービスについて撤回する権利を失うことを理解しています。",
			withdraw: "この購入を撤回",
		},
	};
}
