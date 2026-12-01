import { describe, expect, it } from "vitest";
import { MIN_AGE } from "../legal";
import { getTerms } from "./terms";
import { getPrivacy } from "./privacy";
import { translate } from "../../lib/i18n";

// R351 (owner, 1 Dec 2026): 18 and over. One constant; every sentence follows it; the sign-in line says it.
const flat = (x: unknown): string => JSON.stringify(x);
describe("minimum age 18", () => {
	it("is one constant and it is 18", () => { expect(MIN_AGE).toBe(18); });
	it("terms and privacy (en, es) say 18 and no longer 16 or 'with a parent's permission'", () => {
		for (const l of ["en", "es"] as const) {
			const t = flat(getTerms(l)), p = flat(getPrivacy(l));
			expect(t).toContain("18"); expect(p).toContain("18");
			expect(t).not.toMatch(/ 16\b/); expect(p).not.toMatch(/up to 16|hasta 16/);
			expect(t).not.toMatch(/parent’s permission if you are under 18|permiso de tus padres si eres menor de 18/);
		}
	});
	it("the sign-in line carries the age and the two links", () => {
		for (const l of ["en", "es"] as const) { const s = translate("signin.fine", l); expect(s).toContain("18"); expect(s).toContain("{terms}"); expect(s).toContain("{privacy}"); }
	});
});
