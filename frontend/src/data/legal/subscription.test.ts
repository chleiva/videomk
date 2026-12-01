import { describe, expect, it } from "vitest";
import { getSubscriptionCopy } from "./subscription";

const flat = (o: unknown): string[] => (typeof o === "string" ? [o] : Object.values(o as object).flatMap(flat));
const digits = (o: unknown) => flat(o).join(" ").replace(/(\d)[,.](\d{3})/g, "$1$2").match(/\d+/g)?.sort().join(",");

describe("subscription copy (purchase screens)", () => {
	const en = getSubscriptionCopy("en"), es = getSubscriptionCopy("es");
	it("has the same keys and the same numbers in both languages", () => {
		expect(Object.keys(es)).toEqual(Object.keys(en));
		expect(flat(es).length).toBe(flat(en).length);
		expect(digits(es)).toBe(digits(en));
	});
	it("never names the other platform or the website inside a store's own strings (Apple 2.3.10, 3.1.1(a); Play Payments)", () => {
		for (const l of [en, es]) {
			const apple = flat(l.apple).join(" ").toLowerCase(), google = flat(l.google).join(" ").toLowerCase();
			for (const w of ["google", "android", "play store", "stripe", "videomk.com", "website", "sitio web"]) expect(apple, w).not.toContain(w);
			for (const w of ["apple", "iphone", "app store", "stripe", "videomk.com", "website", "sitio web"]) expect(google, w).not.toContain(w);
			const shared = flat([l.includes, l.allowance, l.renewal, l.buttons, l.managedElsewhere, l.deleteWarning, l.packs]).join(" ").toLowerCase();
			for (const w of ["apple", "google", "stripe", "website", "sitio web", "web"]) expect(shared, w).not.toContain(w);
		}
	});
	it("describes a plan as an allowance, never as credits you buy each month", () => {
		expect(en.includes.pro).toContain("300 credits a month");
		expect(en.includes.max).toContain("1,200 credits a month");
		expect(en.allowance.max).toContain("2,400");
	});
});
