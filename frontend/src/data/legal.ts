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
export const effective = (l: "en" | "es") => (l === "es" ? EFFECTIVE_ES : EFFECTIVE);
