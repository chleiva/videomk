// The real calls and the page-wide instance of the R351 consents (rules and state machine: consents.ts, pure and tested). Never throws: every outcome is a typed result.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import { ConsentsController, consentsResult, giveBody } from "./consents";
import type { ConsentKind, ConsentsApi, ConsentsLocal, Result } from "./consents";

let lastUser: string | null = null;

async function call(method: "GET" | "PUT" | "DELETE", query: string, body?: unknown): Promise<Result> {
  let a: { Authorization: string; userId: string | null };
  try { a = await getAuthorizationHeader(); } catch { return { kind: "network" }; }
  if (!a.userId) return { kind: "unauthorized" };
  lastUser = a.userId;
  try {
    const res = await fetch(`${apiGateway.aiConsent(a.userId)}?kind=${query}`, {
      method,
      headers: { Authorization: a.Authorization, ...currentLocaleHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    let json: unknown = null;
    try { json = await res.json(); } catch { /* an empty or non-JSON answer */ }
    return consentsResult(res.status, json);
  } catch { return { kind: "network" }; }
}

export const realConsentsApi: ConsentsApi = {
  status: () => call("GET", "all"),
  give: (kind: ConsentKind) => call("PUT", kind, giveBody(kind)),
  withdraw: (kind) => call("DELETE", kind),
};

const store = (): Storage | null => { try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; } };
const ASKED = (u: string) => `vmk_photo_meta_asked|${u.toLowerCase()}`;
const PENDING = "vmk_terms_pending";

export const localConsents: ConsentsLocal = {
  asked(u) { try { return !!u && store()?.getItem(ASKED(u)) === "1"; } catch { return false; } },
  markAsked(u) { try { if (u) store()?.setItem(ASKED(u), "1"); } catch { /* blocked: the question may come once more */ } },
  termsPending() { try { return store()?.getItem(PENDING) === "1"; } catch { return false; } },
  setTermsPending(on) { try { if (on) store()?.setItem(PENDING, "1"); else store()?.removeItem(PENDING); } catch { /* blocked */ } },
};

/** The one controller of this page. */
export const consents = new ConsentsController(realConsentsApi, () => lastUser, localConsents);

/** Does a batch include a photo or video that carries when or where it was taken? Videos: assumed yes (the container holds a date). A picture: read on the device only, nothing leaves it. */
export async function hasTimeOrPlace(files: File[], isVideo: (f: File) => boolean, readHead: (f: File) => Promise<ArrayBuffer>, exif: (b: ArrayBuffer) => { taken?: string; lat?: number; lon?: number }): Promise<boolean> {
  for (const f of files) {
    if (isVideo(f)) return true;
    try { const m = exif(await readHead(f)); if (m.taken || m.lat !== undefined) return true; } catch { /* unreadable: no data */ }
  }
  return false;
}

/** Before an upload: asks the first-time question when the batch has time or place data. Always resolves; the upload goes on whatever the answer. */
export async function askBeforeUpload(files: File[]): Promise<void> {
  try {
    const { looksLikeVideo } = await import("./videoClips");
    const { readExif } = await import("./exif");
    await consents.ensureKnown();   // unknown is OFF: never read a place before the server has said yes
    if (consents.photoMeta) return;
    if (!(await hasTimeOrPlace(files, (f) => looksLikeVideo(f), (f) => f.slice(0, 256 * 1024).arrayBuffer(), (b) => readExif(b, { dates: true, locations: true })))) return;
    await consents.askFirstTime();
  } catch { /* the app works without it */ }
}
