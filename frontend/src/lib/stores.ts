// The store pages of the phone apps. A store is linked ONLY when its page exists: the build sets PUBLIC_APP_STORE_URL / PUBLIC_PLAY_STORE_URL
// (scripts/site.sh passes them through); unset means "not published yet" and the site says nothing about that store (R309, audit H06).
const env = import.meta.env as Record<string, string | undefined>;
const url = (v: string | undefined): string => (v && /^https:\/\/(apps\.apple\.com|play\.google\.com)\//.test(v) ? v : "");
export const IOS_URL = url(env.PUBLIC_APP_STORE_URL);
export const ANDROID_URL = url(env.PUBLIC_PLAY_STORE_URL);
export const HAS_STORE = !!(IOS_URL || ANDROID_URL);

// ---------------------------------------------------------------- the web app's "get the app" screens (R443)
// One list of the stores that EXIST, with the badge artwork that exists. Pure functions take their inputs so the tests can try every state.
export type StoreId = "app-store" | "google-play";
export interface LiveStore { id: StoreId; url: string }
/** The files of public/badges at build time (astro.config.mjs defines `__BADGE_FILES__`); empty where the folder does not exist (tests, dev). */
declare const __BADGE_FILES__: string[] | undefined;
export const BADGE_FILES: string[] = typeof __BADGE_FILES__ !== "undefined" ? __BADGE_FILES__ : [];

/** The stores whose page exists, App Store first (Apple's rule). Unset = not published = not listed: the web never points at a store that is not live. */
export function liveStores(ios: string = IOS_URL, android: string = ANDROID_URL): LiveStore[] {
  return [...(ios ? [{ id: "app-store" as const, url: ios }] : []), ...(android ? [{ id: "google-play" as const, url: android }] : [])];
}
/** The official artwork file for a store in a language, or null when it was not supplied (the caller then draws a plain text button, never a home-made badge). */
export function badgeFile(id: StoreId, locale: string, files: readonly string[] = BADGE_FILES): string | null {
  const name = id === "app-store" ? `app-store-${locale === "es" ? "es" : "en"}.svg` : `google-play-${locale === "es" ? "es" : "en"}.png`;
  return files.includes(name) ? name : null;
}
/** Where a phone camera should go: the store page when exactly one store is live, the site's home (which shows both badges) when both are, nothing when none is (no QR for a page that has nothing to get). */
export function appDownloadUrl(stores: readonly LiveStore[], home: string): string | null {
  return stores.length === 1 ? stores[0].url : stores.length > 1 ? home : null;
}
