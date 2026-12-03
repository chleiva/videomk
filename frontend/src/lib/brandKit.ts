// The brand kit's logic for the web app (docs/BRAND_KIT.md): what Settings shows and saves, and Create's one switch. Pure functions first (tested), the calls below.
// The server validates every field again; what is here only keeps a person from sending something that will be refused.
import { getAuthorizationHeader } from "./auth";
import { API_BASE } from "./config";
import { currentLocaleHeaders } from "./i18n";

export interface BrandFont { id: string; label: string; kind: string }
export interface BrandPreview { background: string; accent: string; title: string; adjusted: boolean }
export interface BrandSettings { colour: string; font: string; closing_card: boolean; line: string; corner_logo: boolean }
export interface BrandView {
  exists: boolean; settings: BrandSettings; has_logo: boolean; logo_url: string | null;
  preview: Record<string, BrandPreview> | null;
  fonts: BrandFont[]; line_max: number; corner_logo_available: boolean; logo: { max_bytes: number; types: string[] };
}

export const DEFAULT_COLOUR = "#4b45e0";   // the app's own primary: only what the picker starts on, never saved unless the person saves
const HEX = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

/** "#1A73E8", "1a73e8", " #abc " -> "#1a73e8" / "#aabbcc"; null for anything that is not a hex colour. */
export function normaliseColour(raw: unknown): string | null {
  let s = String(raw ?? "").trim();
  if (s && !s.startsWith("#")) s = "#" + s;
  if (!HEX.test(s)) return null;
  s = s.slice(1).toLowerCase();
  if (s.length === 3) s = s.split("").map((ch) => ch + ch).join("");
  return "#" + s;
}

/** The closing line as it will be saved: one line, no control characters, at most `max` characters. */
export function cleanLine(raw: string, max: number): string {
  // eslint-disable-next-line no-control-regex
  return Array.from(raw.replace(/[\u0000-\u001f\u007f-\u009f​-‏‪-‮⁦-⁩]/g, " ").replace(/\s+/g, " ").replace(/^\s+/, "")).slice(0, max).join("");
}

/** What Settings shows from GET .../watermark?kit=brand; null when the server does not have the feature (the section is then hidden). */
export function parseBrand(raw: any): BrandView | null {
  const b = raw?.brand, c = raw?.capabilities;
  if (!b || typeof b !== "object" || !c || typeof c !== "object" || !Array.isArray(c.fonts)) return null;
  const fonts: BrandFont[] = c.fonts.filter((f: any) => f && typeof f.id === "string" && typeof f.label === "string").map((f: any) => ({ id: f.id, label: f.label, kind: typeof f.kind === "string" ? f.kind : "sans" }));
  if (!fonts.length) return null;
  const lineMax = Number(c.line_max), maxBytes = Number(c.logo?.max_bytes);
  const max = Number.isFinite(lineMax) && lineMax > 0 ? lineMax : 60;
  const font = fonts.some((f) => f.id === b.font) ? b.font : (fonts.some((f) => f.id === c.default_font) ? c.default_font : fonts[0].id);
  let preview: Record<string, BrandPreview> | null = null;
  if (b.preview && typeof b.preview === "object") {
    preview = {};
    for (const [k, v] of Object.entries<any>(b.preview)) {
      const bg = normaliseColour(v?.background), accent = normaliseColour(v?.accent), title = normaliseColour(v?.title);
      if (bg && accent && title) preview[k] = { background: bg, accent, title, adjusted: v.adjusted === true };
    }
    if (!Object.keys(preview).length) preview = null;
  }
  return {
    exists: b.exists === true,
    settings: { colour: normaliseColour(b.colour) ?? DEFAULT_COLOUR, font, closing_card: b.closing_card !== false, line: typeof b.line === "string" ? cleanLine(b.line, max) : "", corner_logo: b.corner_logo === true },
    has_logo: b.has_logo === true, logo_url: typeof b.logo_url === "string" && /^https:\/\//.test(b.logo_url) ? b.logo_url : null,
    preview, fonts, line_max: max, corner_logo_available: c.corner_logo?.available === true,
    logo: { max_bytes: Number.isFinite(maxBytes) && maxBytes > 0 ? maxBytes : 2 * 1024 * 1024, types: Array.isArray(c.logo?.types) ? c.logo.types.map(String) : ["image/png", "image/jpeg", "image/svg+xml"] },
  };
}

/** `capabilities.brand` for Create: is there a saved brand (the switch is shown only then), and is it on unless turned off. Absent on an older server: no switch. */
export interface BrandCaps { exists: boolean; default_on: boolean }
export function parseBrandCaps(raw: any): BrandCaps | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  return { exists: raw.exists === true, default_on: raw.default_on !== false };
}

/** What a create request carries for the brand: nothing while the saved brand applies; `brand: false` only when the person turned it off for this video. */
export function brandRequest(caps: BrandCaps | undefined, on: boolean | undefined): { brand?: false } {
  return caps?.exists && on === false ? { brand: false } : {};
}

/** Why the form cannot be saved yet, or null. */
export function brandProblem(s: BrandSettings, v: Pick<BrandView, "fonts" | "line_max">): "colour" | "font" | "line" | null {
  if (!normaliseColour(s.colour)) return "colour";
  if (!v.fonts.some((f) => f.id === s.font)) return "font";
  return Array.from(s.line).length > v.line_max ? "line" : null;
}

/** The CSS font stack that stands for a brand font in the settings preview (the video is drawn with the real face on the server). */
export function previewFontFamily(kind: string): string {
  if (kind === "serif") return 'Georgia, "Times New Roman", serif';
  if (kind === "mono") return 'ui-monospace, "SF Mono", Menlo, Consolas, monospace';
  if (kind === "hand") return '"Bradley Hand", "Segoe Print", "Comic Sans MS", cursive';
  return "inherit";
}

// ---------------------------------------------------------------- the calls (the watermark's routes with ?kit=brand: docs/BRAND_KIT.md section 3)
const url = (userId: string, tail = "") => `${API_BASE}/users/${encodeURIComponent(userId)}/watermark${tail}?kit=brand`;

async function call(method: string, tail: string, body?: unknown): Promise<{ status: number; body: any }> {
  const { Authorization, userId } = await getAuthorizationHeader();
  if (!userId) return { status: 401, body: {} };
  try {
    const res = await fetch(url(userId, tail), { method, headers: { "Content-Type": "application/json", Authorization, ...currentLocaleHeaders() }, body: body === undefined ? undefined : JSON.stringify(body) });
    let b: any = {};
    try { b = await res.json(); } catch { /* no body */ }
    return { status: res.status, body: b };
  } catch {
    return { status: 0, body: {} };
  }
}

export type BrandResult = { ok: true; view: BrandView | null } | { ok: false; message: string };
const done = (r: { status: number; body: any }): BrandResult => r.status === 200 ? { ok: true, view: parseBrand(r.body) } : { ok: false, message: typeof r.body?.message === "string" ? r.body.message : "" };

export async function loadBrand(): Promise<BrandView | null> {
  const r = await call("GET", "");
  return r.status === 200 ? parseBrand(r.body) : null;
}
export const saveBrand = async (s: BrandSettings): Promise<BrandResult> => done(await call("PUT", "", s));
export const removeBrand = async (): Promise<BrandResult> => done(await call("DELETE", ""));
export const uploadBrandLogo = async (base64: string): Promise<BrandResult> => done(await call("PUT", "/logo", { data: base64 }));
export const removeBrandLogo = async (): Promise<BrandResult> => done(await call("DELETE", "/logo"));
