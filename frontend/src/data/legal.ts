// The only place the legal identity and contact live: change it here and every page follows.
export const COMPANY = "Agilegency Ltd";
export const CONTACT_EMAIL = "hello@videomk.com";
export const EFFECTIVE = "1 December 2026";
export const SITE = "videomk.com";
// Optional: when set, shown next to the company name in the Privacy Policy and Terms. Leave "" until you have them.
export const COMPANY_ADDRESS = "c/o SG Accounting, 1 Cedar Office Park, Cobham Road, Wimborne, BH21 7SB, United Kingdom";
export const COMPANY_NUMBER = "16838077";
export const ICO_REFERENCE = "ZC137157";   // ICO data protection register entry for the company
// Law and courts named in the Terms (consumers keep the rights of the country where they live).
export const GOVERNING_LAW = "England and Wales";
// Data protection authority the Privacy Policy names for complaints.
export const REGULATOR = "the Information Commissioner’s Office (ICO) in the UK, or your local data protection authority";
export const MIN_AGE = 18;   // R351 (owner, 1 Dec 2026): 18 and over. The sign-in line says it; the server keeps the acceptance (backend common/consents.py, kind `terms`, MIN_AGE there)
export const RETENTION_DAYS = { safety: 90, logs: 14, working: 7, uploads: 2, workflowHistory: 90, backups: 35 };
// Spanish versions of the values above (the Spanish legal pages; English prevails in case of conflict).
export const EFFECTIVE_ES = "1 de diciembre de 2026";
export const REGULATOR_ES = "la Information Commissioner’s Office (ICO) del Reino Unido, o tu autoridad local de protección de datos";
export const GOVERNING_LAW_ES = "Inglaterra y Gales";
// Korean and Japanese pages (4 Dec 2026): machine translation of the English, not reviewed; the English prevails.
export const EFFECTIVE_KO = "2026년 12월 1일";
export const EFFECTIVE_JA = "2026年12月1日";
export const effective = (l: "en" | "es" | "ko" | "ja") => (l === "es" ? EFFECTIVE_ES : l === "ko" ? EFFECTIVE_KO : l === "ja" ? EFFECTIVE_JA : EFFECTIVE);
// Terms and Privacy were updated on 4 Dec 2026 (web pages, brand kit, script mode, shorts and versions, zero tolerance: docs/LEGAL_DRAFT_2026-12-04.md). The other legal pages keep EFFECTIVE.
// The Terms acceptance version (frontend/src/lib/consents.ts WORDING.terms and the server's consents.WORDING) was NOT raised: raising it asks every account to accept again (a lead decision).
export const TERMS_PRIVACY_UPDATED = "4 December 2026";
export const TERMS_PRIVACY_UPDATED_ES = "4 de diciembre de 2026";
export const TERMS_PRIVACY_UPDATED_KO = "2026년 12월 4일";
export const TERMS_PRIVACY_UPDATED_JA = "2026年12月4日";
export const updatedTermsPrivacy = (l: "en" | "es" | "ko" | "ja") => (l === "es" ? TERMS_PRIVACY_UPDATED_ES : l === "ko" ? TERMS_PRIVACY_UPDATED_KO : l === "ja" ? TERMS_PRIVACY_UPDATED_JA : TERMS_PRIVACY_UPDATED);
