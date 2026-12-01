// The two photo switches of Settings ("Use photo dates", "Use photo locations"): whether the browser reads the capture time and the position from a photo's Exif BEFORE
// it is re-encoded. R310: ONE store for them, the Settings page's own (lib/settings.ts `readPref`: vmk_pref_photo_dates, on by default; vmk_pref_photo_locations, OFF until
// the person turns it on). Before R310 this file read two keys nothing wrote, so the place was always sent whatever the Settings switch said.
import { readPref } from "./settings";

export const photoDates = (): boolean => readPref("photoDates");
export const photoLocations = (): boolean => readPref("photoLocations");
