import { afterEach, describe, expect, it, vi } from "vitest";
import { photoDates, photoLocations } from "./mediaPrefs";

// R310: the uploader must obey the Settings switches (the privacy policy says the place is sent only when the switch is on).
function store(values: Record<string, string>) {
	vi.stubGlobal("localStorage", { getItem: (k: string) => (k in values ? values[k] : null), setItem: () => {}, removeItem: () => {} });
}
afterEach(() => vi.unstubAllGlobals());

describe("photo switches read by the uploader", () => {
	it("default: dates on, place off", () => { store({}); expect(photoDates()).toBe(true); expect(photoLocations()).toBe(false); });
	it("follows the keys the Settings page writes", () => {
		store({ vmk_pref_photo_dates: "0", vmk_pref_photo_locations: "1" });
		expect(photoDates()).toBe(false); expect(photoLocations()).toBe(true);
	});
	it("ignores the old keys nothing wrote", () => { store({ vmk_photo_locations: "1" }); expect(photoLocations()).toBe(false); });
});
