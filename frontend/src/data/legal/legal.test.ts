import { describe, expect, it } from "vitest";
import { getDelete } from "./delete";
import { getPrivacy } from "./privacy";
import { getRefunds } from "./refunds";
import { getSupport } from "./support";
import { getTerms } from "./terms";
import type { LegalContent, Section } from "./types";

const pages: Record<string, (l: "en" | "es") => LegalContent> = { privacy: getPrivacy, terms: getTerms, refunds: getRefunds, support: getSupport, delete: getDelete };
const nums = (s: Section) => (JSON.stringify(s).match(/\d+/g) ?? []).sort().join(",");
// the unit of a number in running text may differ ("2 días" / "2 days"), so compare the digits only

describe.each(Object.entries(pages))("legal page %s", (_name, get) => {
	const en = get("en"), es = get("es");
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
	it("keeps every number (periods, limits, section references)", () => {
		es.sections.forEach((s, i) => expect(nums(s), `section ${i + 1}`).toBe(nums(en.sections[i])));
		expect(es.glance.join(" ").match(/\d+/g)?.sort()).toEqual(en.glance.join(" ").match(/\d+/g)?.sort());
	});
	it("uses the neutral Spanish glossary", () => {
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
	});
	it("delete page: logs 30 days with payments, security log 400 days, support mail 7 days", () => {
		for (const l of ["en", "es"] as const) {
			const t = flat(getDelete(l));
			expect(t, l).toMatch(/30 (days|días)[^"]*(payments|pagos)/);
			expect(t, l).toMatch(/400 (days|días)/);
			expect(t, l).toMatch(/7 (days|días)/);
		}
	});
});
