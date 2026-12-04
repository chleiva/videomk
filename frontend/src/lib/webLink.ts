// R475 (docs/WEB_ADDRESS_INPUT.md): a pasted link becomes the source of the video. Pure functions first (tested in webLink.test.ts); `readLink` is the one network call.
// The server reads the page (never the browser: no cross-site request leaves this page), keeps only its main text for two days like an attached document, and answers the
// chip's facts: the page title, the site, how many words, what the pages cost. Nothing about the link is logged or stored in the browser.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import { parseDocInfo } from "./deck";
import type { CallResult, DeckReady } from "./deck";

export type { WebCaps } from "./create";
export { parseWebCaps } from "./create";

const MAX_URL = 2000;

/** The pasted text when it is exactly ONE web address and nothing else (a link pasted on its own), else null. A sentence that contains a link stays a sentence. */
export function soleUrl(pasted: string): string | null {
  const t = (pasted || "").trim();
  if (!t || t.length > MAX_URL || /\s/.test(t) || !/^https?:\/\//i.test(t)) return null;
  let u: URL;
  try { u = new URL(t); } catch { return null; }
  if ((u.protocol !== "https:" && u.protocol !== "http:") || u.username || u.password || u.port) return null;
  const h = u.hostname.toLowerCase();
  // a name with a dot, not an IP address in any spelling, not a local name: the server checks again and for real (it resolves the name); this only avoids a pointless round trip
  if (!h.includes(".") || h.startsWith("[") || /^[0-9.x]+$/i.test(h) || /^(0x[0-9a-f]*|\d+)(\.(0x[0-9a-f]*|\d+))*$/i.test(h) || /\.(local|localhost|internal|lan|home|corp|test|invalid|example)$/.test(h) || h === "localhost") return null;
  return t;
}

/** The site of an address for the chip while the page is being read ("example.com"), "" when it cannot be told. */
export function hostOf(url: string): string {
  try { const h = new URL(url).hostname.toLowerCase(); return h.startsWith("www.") ? h.slice(4) : h; } catch { return ""; }
}

/** Where the text came from, as the server cleaned it (plain text; shown as text, never as markup). */
export interface LinkSource { url: string; title: string; site: string; published: string; lang: string }
export function parseSource(b: any): LinkSource | undefined {
  if (!b || typeof b !== "object" || typeof b.url !== "string" || !/^https?:\/\//.test(b.url)) return undefined;
  const s = (v: any, n: number) => (typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f<>]/g, " ").replace(/\s+/g, " ").trim().slice(0, n) : "");
  return { url: b.url.slice(0, MAX_URL), title: s(b.title, 200), site: s(b.site, 80) || hostOf(b.url), published: /^\d{4}-\d{2}-\d{2}$/.test(b.published) ? b.published : "", lang: s(b.lang, 3) };
}

export interface LinkReady { id: string; info: DeckReady; source: LinkSource }
/** Pure: the body of POST .../decks {format: "web"} to the chip's facts; null for anything unexpected. */
export function parseLinkAnswer(b: any): LinkReady | null {
  const d = b?.deck;
  const doc = parseDocInfo(d?.doc), source = parseSource(d?.source);
  if (!d || typeof d.id !== "string" || !/^[0-9a-f]{16}$/.test(d.id) || d.status !== "ready" || !doc || !source) return null;
  return { id: d.id, info: { slides: 0, suggested_minutes: 1, suggested_credits: 0, kind: "document", doc: { ...doc, role_suggested: "reference", can_deck: false } }, source };
}

/** The server's code (or the client's own: `network`, `auth`, `deck_missing`) to the i18n key of its plain sentence. */
export function linkProblemKey(code: string): string {
  switch (code) {
    case "web_bad_address": return "deck.link.err.bad_address";
    case "web_not_public": return "deck.link.err.not_public";
    case "web_robots": return "deck.link.err.robots";
    case "web_blocked": return "deck.link.err.blocked";
    case "web_sign_in": return "deck.link.err.sign_in";
    case "web_not_found": return "deck.link.err.not_found";
    case "web_site_error": return "deck.link.err.site_error";
    case "web_timeout": return "deck.link.err.timeout";
    case "web_too_large": return "deck.link.err.too_large";
    case "web_unsupported": return "deck.link.err.unsupported";
    case "web_is_file": return "deck.link.err.is_file";
    case "web_thin": return "deck.link.err.thin";
    case "web_needs_js": return "deck.link.err.needs_js";
    case "web_too_many": case "too_many_decks": return "deck.link.err.too_many";
    case "web_unavailable": case "unavailable": return "deck.link.err.unavailable";
    case "deck_missing": case "deck_not_ready": return "deck.link.err.expired";
    case "auth": return "api.session_expired";
    default: return "deck.err.network";
  }
}
/** Is reading the same link again worth offering? (The site may answer next time, or the stored text ran out.) */
export const linkCanRetry = (code: string) => ["web_site_error", "web_timeout", "deck_missing", "deck_not_ready", "network"].includes(code) || linkProblemKey(code) === "deck.err.network";

/** The extra field of quote and generate: the address itself, typed (the server validates it and finds the text it already read; the `documents` entry carries the same id). */
export function webAddressField(link: { url: string } | null): { web_address?: string } {
  return link ? { web_address: link.url } : {};
}

/** Ask the server to read the page. One call; the answer is the ready chip or a plain reason. Nothing is charged for any outcome. */
export async function readLink(url: string, signal?: AbortSignal): Promise<CallResult<LinkReady>> {
  try {
    const { Authorization, userId } = await getAuthorizationHeader();
    if (!userId) return { ok: false, code: "auth" };
    const res = await fetch(apiGateway.decks(userId), { method: "POST", signal, headers: { Authorization, "Content-Type": "application/json", ...currentLocaleHeaders() }, body: JSON.stringify({ format: "web", url }) });
    let b: any = {};
    try { b = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) {
      const code = typeof b?.code === "string" ? b.code : res.status === 401 || res.status === 403 ? "auth" : res.status === 404 ? "web_unavailable" : res.status === 429 ? "web_too_many" : "network";
      return { ok: false, code, message: typeof b?.message === "string" ? b.message : undefined };
    }
    const v = parseLinkAnswer(b);
    return v ? { ok: true, value: v } : { ok: false, code: "network" };
  } catch { return { ok: false, code: "network" }; }
}
