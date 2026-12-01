import { afterEach, describe, expect, it, vi } from "vitest";
import { photoDates, photoLocations } from "./mediaPrefs";
import { consents } from "./consentsApi";
import { parseConsents } from "./consents";

// R351: the uploader reads the time and place only when the SERVER-backed consent says yes. Unknown, old keys and the old default are all OFF.
afterEach(() => { vi.unstubAllGlobals(); consents.reset(); });

describe("photo time and place read by the uploader", () => {
	it("default: both off (unknown is off)", () => { expect(photoDates()).toBe(false); expect(photoLocations()).toBe(false); });
	it("old Settings keys are never read: a default-on or ticked old switch is not consent", () => {
		vi.stubGlobal("localStorage", { getItem: (k: string) => (k.startsWith("vmk_pref_photo") ? "1" : null), setItem: () => {}, removeItem: () => {} });
		expect(photoDates()).toBe(false); expect(photoLocations()).toBe(false);
	});
	it("on only after the server says it was given, off again after withdrawal", () => {
		consents.adopt(parseConsents({ photo_meta: { granted: true, at: "2026-12-01T10:00:00Z", version: 1 }, terms: {}, marketing: {} }));
		expect(photoDates()).toBe(true); expect(photoLocations()).toBe(true);
		consents.adopt(parseConsents({ photo_meta: { granted: false, withdrawn_at: "2026-12-02T10:00:00Z", version: 1 }, terms: {}, marketing: {} }));
		expect(photoDates()).toBe(false);
	});
});
