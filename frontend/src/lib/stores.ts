// The store pages of the phone apps. A store is linked ONLY when its page exists: the build sets PUBLIC_APP_STORE_URL / PUBLIC_PLAY_STORE_URL
// (scripts/site.sh passes them through); unset means "not published yet" and the site says nothing about that store (R309, audit H06).
const env = import.meta.env as Record<string, string | undefined>;
const url = (v: string | undefined): string => (v && /^https:\/\/(apps\.apple\.com|play\.google\.com)\//.test(v) ? v : "");
export const IOS_URL = url(env.PUBLIC_APP_STORE_URL);
export const ANDROID_URL = url(env.PUBLIC_PLAY_STORE_URL);
export const HAS_STORE = !!(IOS_URL || ANDROID_URL);
