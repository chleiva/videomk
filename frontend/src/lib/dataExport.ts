// "Download my data" (R353, GDPR Art. 15 and 20): GET /users/{id}/account answers with the signed-in person's own data as JSON; this turns it into a file the browser saves.
// The pure parts (the answer mapping and the file name) are tested in dataExport.test.ts. The server only ever reads the caller's own id (the path user must be the token's sub).
import { getAuthorizationHeader } from "./auth";
import { API_BASE } from "./config";
import { currentLocaleHeaders } from "./i18n";

export type ExportResult =
  | { ok: true; json: string; truncated: string[] }
  | { ok: false; kind: "limit" | "auth" | "network" | "error" };

/** Maps the answer to what the page does next (pure: the response was read by the caller). */
export function mapExportAnswer(status: number, body: unknown): ExportResult {
  if (status === 200 && body && typeof body === "object") {
    const t = (body as { truncated?: unknown }).truncated;
    return { ok: true, json: JSON.stringify(body, null, 2), truncated: Array.isArray(t) ? t.map(String) : [] };
  }
  if (status === 429) return { ok: false, kind: "limit" };
  if (status === 401 || status === 403) return { ok: false, kind: "auth" };
  return { ok: false, kind: "error" };
}

/** The saved file's name: the date only, never an id or an address. */
export const exportFileName = (now: Date = new Date()): string => `videomk-my-data-${now.toISOString().slice(0, 10)}.json`;

/** The request. Never throws: every outcome is a typed result. */
export async function requestExport(): Promise<ExportResult> {
  let a: { Authorization: string; userId: string | null };
  try { a = await getAuthorizationHeader(); } catch { return { ok: false, kind: "network" }; }
  if (!a.userId) return { ok: false, kind: "auth" };
  try {
    const res = await fetch(`${API_BASE}/users/${encodeURIComponent(a.userId)}/account`, { method: "GET", headers: { Authorization: a.Authorization, ...currentLocaleHeaders() } });
    let body: unknown = null;
    try { body = await res.json(); } catch { /* no body */ }
    return mapExportAnswer(res.status, body);
  } catch {
    return { ok: false, kind: "network" };
  }
}

/** Hands the JSON to the browser as a download (a Blob link: nothing is stored or sent anywhere). */
export function saveJson(json: string, name: string): void {
  const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
