// The message catalogue, split by AREA so parallel work never edits the same JSON file (docs/WEB_REDESIGN_2026.md, WP0).
//   common       shell, footer, theme, nav, time, status, validation, consent        (owner: shell / WP0)
//   marketing    landing page and the public legal pages                              (owner: package A)
//   auth         sign-in and the OAuth callback                                       (owner: package C)
//   app-create   Create, questions, decks (presentation to video)                     (owner: package B)
//   app-library  Videos list, Making card, media library, collections, upload        (owner: package B)
//   app-player   player, editor, credits/wallet, settings, feedback                   (owner: package C)
// A key's first segment (`gen.title` -> `gen`) must belong to exactly one area (areas.json lists the segments); catalog.test.ts enforces it, the
// EN/ES/KO/JA key parity and the placeholder parity of every area. Add new keys to your own area's `<area>.en.json` AND `<area>.es.json`.
import areas from "./areas.json";
import commonEn from "./common.en.json";
import commonEs from "./common.es.json";
import marketingEn from "./marketing.en.json";
import marketingEs from "./marketing.es.json";
import authEn from "./auth.en.json";
import authEs from "./auth.es.json";
import createEn from "./app-create.en.json";
import createEs from "./app-create.es.json";
import libraryEn from "./app-library.en.json";
import libraryEs from "./app-library.es.json";
import playerEn from "./app-player.en.json";
import playerEs from "./app-player.es.json";
// Korean and Japanese (4 Dec 2026): machine translation by Claude, not natively reviewed (docs/I18N_KO_JA_REVIEW.md)
import commonKo from "./common.ko.json";
import commonJa from "./common.ja.json";
import marketingKo from "./marketing.ko.json";
import marketingJa from "./marketing.ja.json";
import authKo from "./auth.ko.json";
import authJa from "./auth.ja.json";
import createKo from "./app-create.ko.json";
import createJa from "./app-create.ja.json";
import libraryKo from "./app-library.ko.json";
import libraryJa from "./app-library.ja.json";
import playerKo from "./app-player.ko.json";
import playerJa from "./app-player.ja.json";

export type Area = "common" | "marketing" | "auth" | "app-create" | "app-library" | "app-player";
export const AREA_PREFIXES: Record<Area, string[]> = areas as Record<Area, string[]>;
export const BY_AREA: Record<Area, { en: Record<string, string>; es: Record<string, string>; ko: Record<string, string>; ja: Record<string, string> }> = {
  common: { en: commonEn, es: commonEs, ko: commonKo, ja: commonJa },
  marketing: { en: marketingEn, es: marketingEs, ko: marketingKo, ja: marketingJa },
  auth: { en: authEn, es: authEs, ko: authKo, ja: authJa },
  "app-create": { en: createEn, es: createEs, ko: createKo, ja: createJa },
  "app-library": { en: libraryEn, es: libraryEs, ko: libraryKo, ja: libraryJa },
  "app-player": { en: playerEn, es: playerEs, ko: playerKo, ja: playerJa },
};
export const EN: Record<string, string> = Object.assign({}, ...Object.values(BY_AREA).map((a) => a.en));
export const ES: Record<string, string> = Object.assign({}, ...Object.values(BY_AREA).map((a) => a.es));
export const KO: Record<string, string> = Object.assign({}, ...Object.values(BY_AREA).map((a) => a.ko));
export const JA: Record<string, string> = Object.assign({}, ...Object.values(BY_AREA).map((a) => a.ja));
