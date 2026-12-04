// Machine translation by Claude (4 Dec 2026) of the English draft of 1 December 2026; not reviewed by a native speaker or a lawyer; the English text prevails.
import type { LegalContent } from "./types";
import { CONTACT_EMAIL, SITE } from "../legal";

export function koSupport(): LegalContent {
	const glance = [`도움 요청, 개인정보 관련 요청, 계정 삭제 또는 동영상 신고는 ${CONTACT_EMAIL}로 이메일을 보내 주시기 바랍니다.`, "계정의 이메일 주소와, 동영상에 관한 문의라면 그 동영상의 제목을 함께 적어 주시기 바랍니다."];
	const sections = [
		{ title: "도움 받기", paras: [`${CONTACT_EMAIL}로 문의하시기 바랍니다. 회사는 보통 영업일 기준 이틀 이내에 답변합니다.`, "사용하는 앱 또는 기기, 계정의 이메일 주소(비밀번호는 제외) 및 발생한 상황을 알려 주시기 바랍니다. 동영상에 관한 문의라면 그 동영상의 제목을 함께 적어 주시기 바랍니다."] },
		{ title: "동영상 신고", paras: ["VideoMK로 만든 동영상이 유해하거나 불법이거나 권리를 침해한다고 생각되면, 회사의 앱 또는 웹사이트에서 동영상 메뉴의 ‘이 동영상 신고’를 이용하거나, 공유된 동영상 페이지의 ‘신고’ 링크를 이용하거나, 제목을 “Notice”로 하여 동영상의 제목과 문제 내용을 이메일로 보내 주시기 바랍니다. 회사는 이를 검토하여 이용약관을 위반한 경우 해당 동영상을 삭제합니다. 저작권 관련 통지는 이용약관 제19조를 따라야 합니다."] },
		{ title: "동영상 만들기가 일시 중지 또는 보류되었거나 요청이 잘못 중단된 경우", paras: [`계정의 이메일 주소에서 ${CONTACT_EMAIL}로 이메일을 보내 주시기 바랍니다. 담당자가 직접 확인하고, 잘못된 조치였다면 일시 중지 또는 보류를 해제합니다.`] },
		{ title: "이용자의 데이터와 계정", paras: [`개인정보 처리방침은 ${SITE}/ko/privacy에서, 이용약관은 ${SITE}/ko/terms에서 확인할 수 있습니다. 계정과 데이터를 삭제하려면 ${SITE}/ko/delete-account를 참조하시기 바랍니다. 개인정보와 관련된 모든 요청(데이터 사본, 정정, 처리 반대)은 ${CONTACT_EMAIL}로 이메일을 보내 주시기 바랍니다.`] },
	];
	return { title: "지원", intro: "VideoMK에 문의하는 방법입니다.", glance, sections };
}
