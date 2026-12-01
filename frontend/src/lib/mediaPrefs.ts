// "Use the time and place of my photos and videos": whether the browser reads the capture time and the position from a photo's Exif BEFORE it is re-encoded.
// R351: ONE switch, OFF until the person says yes (the first-upload sheet or Settings), kept on the SERVER with the wording version (lib/consents.ts). The old Settings keys
// (vmk_pref_photo_dates, vmk_pref_photo_locations) are never read again: a default-on switch was not consent. Unknown (not loaded, offline, an older server) is OFF.
import { consents } from "./consentsApi";

export const photoDates = (): boolean => consents.photoMeta;
export const photoLocations = (): boolean => consents.photoMeta;
