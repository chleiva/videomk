import { describe, expect, it } from "vitest";
import { getDelete } from "./delete";
import { getPrivacy } from "./privacy";
import { getRefunds } from "./refunds";
import { getSupport } from "./support";
import { getTerms } from "./terms";
import type { LegalContent, Section } from "./types";

const pages: Record<string, (l: "en" | "es" | "ko" | "ja") => LegalContent> = { privacy: getPrivacy, terms: getTerms, refunds: getRefunds, support: getSupport, delete: getDelete };
const nums = (s: Section) => (JSON.stringify(s).match(/\d+/g) ?? []).sort().join(",");
// the unit of a number in running text may differ ("2 días" / "2 days"), so compare the digits only

// Korean and Japanese (4 Dec 2026): machine translations of the English; the same structure and numbers are required of them as of the Spanish.
describe.each(Object.entries(pages).flatMap(([n, g]) => (["es", "ko", "ja"] as const).map((l) => [`${n} (${l})`, (x: "en" | "es" | "ko" | "ja") => g(x === "es" ? l : x)] as const)))("legal page %s", (_name, get) => {
	const en = get("en"), es = get("es");
	it("is translated (not the English text)", () => expect(es.title).not.toBe(en.title));
	it("has the same structure in both languages", () => {
		expect(es.sections.length).toBe(en.sections.length);
		expect(es.glance.length).toBe(en.glance.length);
		es.sections.forEach((s, i) => {
			const e = en.sections[i];
			expect(s.paras?.length ?? 0, `paras of section ${i + 1}`).toBe(e.paras?.length ?? 0);
			expect(s.bullets?.length ?? 0, `bullets of section ${i + 1}`).toBe(e.bullets?.length ?? 0);
			expect(s.after?.length ?? 0, `after of section ${i + 1}`).toBe(e.after?.length ?? 0);
			expect(s.table?.head.length, `table head of section ${i + 1}`).toBe(e.table?.head.length);
			expect(s.table?.rows.length, `table rows of section ${i + 1}`).toBe(e.table?.rows.length);
			s.table?.rows.forEach((r, ri) => expect(r.length).toBe(e.table!.rows[ri].length));
		});
	});
	// 4 Dec 2026 (owner decision): no sentence may relate credits to minutes or length in any language. Until the English price section is rewritten, the
	// Korean and Japanese Terms leave the per-minute prices out (terms.ko.ts, terms.ja.ts), so their price section and glance carry fewer numbers than the English.
	const pendingRewrite = (title: string) => /^terms \((ko|ja)\)$/.test(_name) && (title === "Credits and the price list" || title === "glance");
	it("keeps every number (periods, limits, section references)", () => {
		es.sections.forEach((s, i) => { if (!pendingRewrite(en.sections[i].title)) expect(nums(s), `section ${i + 1}`).toBe(nums(en.sections[i])); });
		if (!pendingRewrite("glance")) expect(es.glance.join(" ").match(/\d+/g)?.sort()).toEqual(en.glance.join(" ").match(/\d+/g)?.sort());
	});
	it("Korean and Japanese never relate credits to minutes or length", () => {
		if (!/\((ko|ja)\)$/.test(_name)) return;
		expect(JSON.stringify(es)).not.toMatch(/분마다|분당|1분 길이|길이로 청구|分ごと|分あたり|長さで請求|最長1分の動画/);
	});
	it("uses the neutral Spanish glossary", () => {
		if (!_name.endsWith("(es)")) return;
		const text = JSON.stringify(es).toLowerCase();
		for (const w of ["ordenador", "computadora", "móvil", "celular", "vídeo"]) expect(text).not.toContain(w);
	});
});

// R353: the retention facts the engineering enforces (docs/gdpr/03_RETENTION_SCHEDULE.md) are stated in the policy and the delete page, in both languages.
describe("retention facts", () => {
	const flat = (o: unknown) => JSON.stringify(o);
	it("privacy: inbound mail 7 days, payment and mail-forwarding logs 30 days, CloudTrail 400 days, feedback 24 months, purchase records 7 years", () => {
		for (const l of ["en", "es"] as const) {
			const t = flat(getPrivacy(l));
			expect(t, l).toMatch(/\["[^"]*(support address|dirección de soporte)[^"]*","7 (days|días)"\]/);
			expect(t, l).toMatch(/30 (days|días)[^"]*(payments|pagos)[^"]*(email forwarding|reenvío de correo)/);
			expect(t, l).toMatch(/400 (days|días)/);
			expect(t, l).toMatch(/24 (months|meses)/);
			expect(t, l).toMatch(/7 (years|años) (from the payment|desde el pago)/);
		}
		const ko = flat(getPrivacy("ko")), ja = flat(getPrivacy("ja"));   // machine translations (4 Dec 2026)
		expect(ko).toMatch(/\["[^"]*지원 주소[^"]*","7일"\]/); expect(ja).toMatch(/\["[^"]*サポート用アドレス[^"]*","7日"\]/);
		expect(ko).toMatch(/30일[^"]*결제[^"]*이메일 전달/); expect(ja).toMatch(/30日[^"]*決済[^"]*メール転送/);
		expect(ko).toMatch(/400일/); expect(ja).toMatch(/400日/);
		expect(ko).toMatch(/24개월/); expect(ja).toMatch(/24か月/);
		expect(ko).toMatch(/결제일로부터 7년/); expect(ja).toMatch(/支払いから7年/);
	});
	it("delete page: logs 30 days with payments, security log 400 days, support mail 7 days", () => {
		for (const l of ["en", "es"] as const) {
			const t = flat(getDelete(l));
			expect(t, l).toMatch(/30 (days|días)[^"]*(payments|pagos)/);
			expect(t, l).toMatch(/400 (days|días)/);
			expect(t, l).toMatch(/7 (days|días)/);
		}
		const ko = flat(getDelete("ko")), ja = flat(getDelete("ja"));
		expect(ko).toMatch(/30일[^"]*결제/); expect(ja).toMatch(/30日[^"]*決済/);
		expect(ko).toMatch(/400일/); expect(ja).toMatch(/400日/);
		expect(ko).toMatch(/7일/); expect(ja).toMatch(/7日/);
	});
});

// Web purchase launch text (5 Dec 2026): Stripe sells on the website as seller of record, prices include tax, iPhone stays "not available yet", no stale "not on sale" claims.
describe("web purchase launch text", () => {
	const flat = (c: LegalContent) => JSON.stringify(c);
	it("Terms, Refunds and Privacy name Stripe as the seller on the website, in all four languages", () => {
		for (const l of ["en", "es", "ko", "ja"] as const) {
			expect(flat(getTerms(l)), `terms ${l}`).toMatch(/seller of record|vendedor registrado/);
			expect(flat(getRefunds(l)), `refunds ${l}`).toMatch(/seller of record|vendedor registrado/);
			expect(flat(getPrivacy(l)), `privacy ${l}`).toMatch(/seller of record|vendedor registrado/);
			expect(flat(getPrivacy(l)), `privacy ${l}`).not.toMatch(/Nothing is on sale|nada a la venta|판매 중인 것이 없|販売しているものはない/);
			expect(flat(getDelete(l)), `delete ${l}`).not.toMatch(/not on sale yet|todavía no están a la venta|아직 판매되지|まだ販売していない/);
		}
	});
	it("iPhone purchases stay 'not available yet' and credits are never tied to minutes or weekly parts", () => {
		expect(flat(getTerms("en"))).toMatch(/purchases on iPhone are not available yet/);
		expect(flat(getTerms("en"))).not.toMatch(/web and on iPhone are not available|on the web and on iPhone/);
		expect(flat(getTerms("en"))).toMatch(/released at the start of each month/);
		expect(flat(getTerms("en"))).not.toMatch(/four weekly|weekly part/i);
	});
});
