// R350: the storage notice of the web app (app.videomk.com). It tells people what the site keeps on their device and remembers that they saw it.
// What the site stores today is all strictly necessary or chosen by the person (sign-in tokens, language, theme, Create choices), so the notice only INFORMS
// (EU ePrivacy Art. 5(3) and UK PECR reg. 6 exempt such storage from consent). If non-essential storage (analytics, advertising, a third-party embed) is ever
// added, list its category in NON_ESSENTIAL below: the notice then asks, with "Necessary only" and "Accept all" equally prominent, and nothing non-essential
// may be set before `allowsNonEssential()` is true. Do NOT add a category without a lawyer's review of the policy and the wording (docs/PRIVACY_CONSENT_AUDIT_R350.md).

export const NON_ESSENTIAL: readonly string[] = [];

export type ConsentChoice = "acknowledged" | "necessary_only" | "accepted_all";
export const CHOICE_KEY = "consent.choice";
export const CHOICE_TS = "consent.timestamp";
export const CHOICE_VERSION_KEY = "consent.version";
/** Raise when the categories or the wording change in a way that needs a fresh answer. */
export const CONSENT_VERSION = 1;

type Store = Pick<Storage, "getItem" | "setItem">;
const defaultStore = (): Store | null => { try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; } };

export const asksForChoice = (): boolean => NON_ESSENTIAL.length > 0;

export function readChoice(store: Store | null = defaultStore()): ConsentChoice | null {
  try {
    if (!store) return null;
    const v = store.getItem(CHOICE_KEY);
    if (v !== "acknowledged" && v !== "necessary_only" && v !== "accepted_all") return null;
    if (store.getItem(CHOICE_VERSION_KEY) !== String(CONSENT_VERSION)) return null;
    return v;
  } catch { return null; }
}

/** Show the notice until the person has answered (or, in inform-only mode, has seen it) for the current version. */
export const shouldShowNotice = (store: Store | null = defaultStore()): boolean => readChoice(store) === null;

export function saveChoice(choice: ConsentChoice, store: Store | null = defaultStore(), now: number = Date.now()): void {
  try {
    if (!store) return;
    store.setItem(CHOICE_KEY, choice);
    store.setItem(CHOICE_TS, String(now));
    store.setItem(CHOICE_VERSION_KEY, String(CONSENT_VERSION));
  } catch { /* private mode: the notice shows again next visit */ }
}

/** The one gate for non-essential storage. Without an explicit "accept all" the answer is no. */
export const allowsNonEssential = (store: Store | null = defaultStore()): boolean => asksForChoice() && readChoice(store) === "accepted_all";
