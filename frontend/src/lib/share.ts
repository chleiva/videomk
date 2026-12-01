// Share a video by link (R349, docs/SHARE_LINK_R349.md; first design docs/SHARE_PREVIEWS_2026-11-28.md): the owner makes the link (after the warning), can see it, and can turn it off at any time.
// Anyone with the link can WATCH (no download, no file address); the link stops working at once when it is turned off.
// The share API lives in its own small stack; its address is a build-time setting (PUBLIC_SHARE_API_BASE). Empty: the feature is hidden.
import { getAuthorizationHeader } from "./auth";

const env = (import.meta as any).env ?? {};
export const SHARE_API_BASE: string = String(env.PUBLIC_SHARE_API_BASE || "").replace(/\/+$/, "");

/** The version of the warning the person saw ("Anyone with this link can watch this video..."); the server refuses to create a link without it. */
export const NOTICE_VERSION = "v1";

export type ShareState = { shared: false } | { shared: true; url: string; createdAt?: number };
export type ShareResult = { ok: true; state: ShareState } | { ok: false; kind: "unavailable" | "not_ready" | "auth" | "notice" | "error" };

export const shareAvailable = (base: string = SHARE_API_BASE): boolean => /^https:\/\//.test(base);

export const shareUrlFor = (userId: string, videoId: string, base: string = SHARE_API_BASE) => `${base}/users/${encodeURIComponent(userId)}/videos/${encodeURIComponent(videoId)}/share`;

/** A public share address is only ever an https address with a 22 character token (never anything else the server might say). */
export const isShareUrl = (u: unknown): u is string => typeof u === "string" && /^https:\/\/[a-z0-9.-]+\/[A-Za-z0-9_-]{22}$/.test(u);

/** Maps an answer of the share API (pure). */
export function mapShareAnswer(status: number, body: any): ShareResult {
  if (status === 200 && body?.shared === true && isShareUrl(body.url)) return { ok: true, state: { shared: true, url: body.url, ...(Number.isFinite(body.created_at) ? { createdAt: Number(body.created_at) } : {}) } };
  if (status === 200 && body?.shared === false) return { ok: true, state: { shared: false } };
  if (status === 400 && body?.code === "notice_required") return { ok: false, kind: "notice" };
  if (status === 409) return { ok: false, kind: "not_ready" };
  if (status === 401 || status === 403) return { ok: false, kind: "auth" };
  return { ok: false, kind: "error" };
}

async function call(method: "GET" | "POST" | "DELETE", videoId: string, base: string = SHARE_API_BASE, payload?: Record<string, unknown>): Promise<ShareResult> {
  if (!shareAvailable(base)) return { ok: false, kind: "unavailable" };
  try {
    const { Authorization, userId } = await getAuthorizationHeader();
    if (!userId) return { ok: false, kind: "auth" };
    const res = await fetch(shareUrlFor(userId, videoId, base), { method, headers: { "Content-Type": "application/json", Authorization }, ...(payload ? { body: JSON.stringify(payload) } : {}) });   // R310: only the two headers the share API's preflight allows (backend/share_stack.py); X-Locale made every browser refuse the call, and the API does not read it
    let body: any = null;
    try { body = await res.json(); } catch { /* no body */ }
    return mapShareAnswer(res.status, body);
  } catch {
    return { ok: false, kind: "error" };
  }
}

export const getShare = (videoId: string, base: string = SHARE_API_BASE) => call("GET", videoId, base);
/** Make the link. Call it only AFTER the warning was on screen: the body says so (`notice`), and the server refuses without it. `replace` turns the old link off first. */
export const createShare = (videoId: string, opts: { replace?: boolean } = {}, base: string = SHARE_API_BASE) => call("POST", videoId, base, { notice: NOTICE_VERSION, ...(opts.replace ? { replace: true } : {}) });
export const revokeShare = async (videoId: string, base: string = SHARE_API_BASE): Promise<ShareResult> => {
  const r = await call("DELETE", videoId, base);
  return r.ok ? { ok: true, state: { shared: false } } : r;
};
