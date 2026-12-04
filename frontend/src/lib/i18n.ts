// Locale logic for the web app (docs/I18N.md). English is the default; any es-* is Spanish, ko-* Korean, ja-* Japanese (4 Dec 2026, machine-translated:
// docs/I18N_KO_JA_REVIEW.md); anything else is English.
// Selection order: the person's saved choice > the browser's languages > English. Pure functions first (tested), browser glue below.
import { EN as en, ES as es, KO as ko, JA as ja } from "../i18n/catalog";

export type Locale = "en" | "es" | "ko" | "ja";
export const LOCALES: readonly Locale[] = ["en", "es", "ko", "ja"];
/** Each language's name in its own language (the Settings menu and the footer switcher). */
export const LOCALE_NAMES: Record<Locale, string> = { en: "English", es: "Español", ko: "한국어", ja: "日本語" };
/** Locales whose public pages live under a prefix (/es/, /ko/, /ja/); English has none. */
export const PREFIXED: readonly Locale[] = ["es", "ko", "ja"];
/** Korean and Japanese: CJK text (fonts, line breaking, no letter-spacing; src/styles). */
export const isCjk = (l: Locale): boolean => l === "ko" || l === "ja";
export const DEFAULT_LOCALE: Locale = "en";
export const STORAGE_KEY = "vmk_locale";
export const LOCALE_EVENT = "vmk-locale";

const CATALOG: Record<Locale, Record<string, string>> = { en, es, ko, ja };

/** 'es', 'es-MX', 'es_419', 'ES' -> 'es'; 'en-GB' -> 'en'; 'ko-KR' -> 'ko'; 'ja-JP' -> 'ja'; anything else -> null. */
export function normalizeLocale(tag: unknown): Locale | null {
  const primary = String(tag ?? "").trim().toLowerCase().replace(/_/g, "-").split("-")[0];
  return (LOCALES as readonly string[]).includes(primary) ? (primary as Locale) : null;
}

/** saved choice > first supported browser language > English. Unknown saved values are ignored. */
export function pickLocale(saved?: string | null, languages?: readonly string[] | null): Locale {
  const s = normalizeLocale(saved);
  if (s) return s;
  for (const l of languages ?? []) {
    const n = normalizeLocale(l);
    if (n) return n;
  }
  return DEFAULT_LOCALE;
}

// `one` is optional: Korean and Japanese have no plural forms, their blocks carry only `other` (docs/I18N_KO_JA_GLOSSARY.md)
const PLURAL = /\{(\w+),\s*plural,\s*(?:one\s*\{([^{}]*)\}\s*)?other\s*\{([^{}]*)\}\s*\}/g;

/** `{name}` placeholders and `{n, plural, one {# x} other {# xs}}` (one/other only; `#` is the number). Missing params stay visible as `{name}`. */
export function format(text: string, locale: Locale, params: Record<string, string | number> = {}): string {
  const rules = new Intl.PluralRules(locale);
  const out = text.replace(PLURAL, (_m, name: string, one: string | undefined, other: string) => {
    const n = Number(params[name] ?? 0);
    return (one !== undefined && rules.select(n) === "one" ? one : other).replace(/#/g, String(n));
  });
  return out.replace(/\{(\w+)\}/g, (m, name: string) => (name in params ? String(params[name]) : m));
}

/** The placeholder names of a text, sorted and unique; a plural block counts as its number's name (its branch texts are words, not names). For the EN/ES parity tests. */
export function placeholderNames(text: string): string[] {
  return [...new Set([...text.replace(PLURAL, (_m, name: string) => `{${name}}`).matchAll(/\{(\w+)/g)].map((m) => m[1]))].sort();
}

/** The text for `key`; English when the locale lacks it; the key itself when neither has it. */
export function translate(key: string, locale: Locale, params?: Record<string, string | number>): string {
  const text = CATALOG[locale]?.[key] ?? CATALOG.en[key] ?? key;
  return format(text, locale, params);
}

// ---------------------------------------------------------------- routing: /es/, /ko/, /ja/ for the other languages' pages, / for English

const prefixOf = (p: string): Locale | null => PREFIXED.find((l) => p === "/" + l || p.startsWith("/" + l + "/")) ?? null;

/** The same page in another locale: '/privacy/' <-> '/es/privacy/' <-> '/ja/privacy/', '/' <-> '/ko/', '/es' -> '/'. Query and hash are kept. */
export function pathForLocale(path: string, locale: Locale): string {
  const m = /^([^?#]*)([?#].*)?$/.exec(path) as RegExpExecArray;
  let p = m[1] || "/";
  const rest = m[2] ?? "";
  const from = prefixOf(p);
  if (from) p = p.slice(from.length + 1) || "/";
  if (!p.startsWith("/")) p = "/" + p;
  if (locale !== "en") p = p === "/" ? `/${locale}/` : `/${locale}` + p;
  return p + rest;
}

/** The locale a path is written in (the /es/, /ko/, /ja/ prefix), else null (the app pages have no prefix: they follow the saved choice). */
export function localeOfPath(path: string): Locale | null {
  return prefixOf(path) ?? (path === "/" || /^\/(privacy|terms|refunds|support|delete-account)(\/|$)/.test(path) ? "en" : null);
}

/** The headers every API call carries so the server answers in the person's language (docs/CREATE_API.md). */
export const localeHeaders = (locale: Locale): Record<string, string> => ({ "X-Locale": locale });

// ---------------------------------------------------------------- browser glue (never throws; works without storage)
export function savedLocale(): Locale | null {
  try {
    return normalizeLocale(localStorage.getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

/** The locale of this browser: saved choice, else the browser languages, else English. */
export function getLocale(): Locale {
  if (typeof window === "undefined") return DEFAULT_LOCALE;
  return pickLocale(savedLocale(), typeof navigator !== "undefined" ? (navigator.languages?.length ? navigator.languages : [navigator.language]) : []);
}

/** Remember the choice and tell every listener (React components, the footer) to redraw. */
export function setLocale(locale: Locale): void {
  try {
    localStorage.setItem(STORAGE_KEY, locale);
  } catch {
    /* private mode: the choice lasts until reload */
  }
  if (typeof window !== "undefined") {
    document.documentElement.lang = locale;
    document.documentElement.classList.toggle("cjk", isCjk(locale));
    window.dispatchEvent(new CustomEvent(LOCALE_EVENT, { detail: locale }));
  }
}

/** A number with a time unit: "45 s", "2 min" in English and Spanish (docs/I18N.md rule 7); "45초", "2분" in Korean and "45秒", "2分" in Japanese (no space). */
export function withUnit(value: number | string, unit: "s" | "min", locale: Locale = getLocale()): string {
  if (locale === "ko") return `${value}${unit === "s" ? "초" : "분"}`;
  if (locale === "ja") return `${value}${unit === "s" ? "秒" : "分"}`;
  return `${value} ${unit}`;
}

/** t() for code outside React: reads the browser's locale at call time. */
export const t = (key: string, params?: Record<string, string | number>): string => translate(key, getLocale(), params);

/** Headers for a fetch made now. */
export const currentLocaleHeaders = (): Record<string, string> => localeHeaders(getLocale());
