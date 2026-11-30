// The real calls and the page-wide instance of the AI data consent (R269). The rules and the state machine are in aiConsent.ts (pure, tested); this file is the fetch around them.
// Never throws but for the sign-in redirect: every outcome is a typed result. A browser storage that is blocked just means the "agreed" answer is not kept on a server without the route.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import { ConsentController, consentResult, giveBody } from "./aiConsent";
import type { ConsentApi, ConsentLocal, ConsentResult } from "./aiConsent";

let lastUser: string | null = null;

async function call(method: "GET" | "PUT" | "DELETE", body?: unknown): Promise<ConsentResult> {
  let a: { Authorization: string; userId: string | null };
  try { a = await getAuthorizationHeader(); } catch { return { kind: "network" }; }
  if (!a.userId) return { kind: "unauthorized" };
  lastUser = a.userId;
  try {
    const res = await fetch(apiGateway.aiConsent(a.userId), {
      method,
      headers: { Authorization: a.Authorization, ...currentLocaleHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    let json: unknown = null;
    try { json = await res.json(); } catch { /* an empty or non-JSON answer */ }
    return consentResult(res.status, json);
  } catch {
    return { kind: "network" };
  }
}

export const realConsentApi: ConsentApi = {
  status: () => call("GET"),
  give: (version) => call("PUT", giveBody(version)),
  withdraw: () => call("DELETE"),
};

const KEY = (user: string) => `vmk_ai_consent|${user.toLowerCase()}`;
const store = (): Storage | null => { try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; } };

export const localConsent: ConsentLocal = {
  agreed(user) { try { return !!user && store()?.getItem(KEY(user)) === "1"; } catch { return false; } },
  record(user) { try { if (user) store()?.setItem(KEY(user), "1"); } catch { /* blocked or full: the sheet shows again next time */ } },
  forget(user) { try { if (user) store()?.removeItem(KEY(user)); } catch { /* blocked */ } },
};

/** The one controller of this page. */
export const aiConsent = new ConsentController(realConsentApi, () => lastUser, localConsent);

/** What every entry point asks before it sends anything of the person's to an AI provider: true when they agreed (now or before), false for "Not now". */
export const requestAiConsent = (): Promise<boolean> => aiConsent.request();
/** The server refused a request for the consent (403 `ai_consent_required`): the next action asks again. */
export const aiConsentRefused = (): void => aiConsent.serverRefused();
