// The three calls of "Make another" (docs/MAKE_ANOTHER.md): the reuse offer of a finished video, starting a reuse, and the stored request Create is filled from.
import { authedCall } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import { parseDraft, parseReuse, reuseOutcome } from "./makeAnother";
import type { Draft, ReuseKind, ReuseOffer, ReuseStart } from "./makeAnother";

const json = (r: Response) => r.json().catch(() => ({}));

/** POST videos/quote {reuse_of}: null when the server does not offer it (knob off, an older server, a failure: the chips stay the shortcut, nothing is said). */
export async function getReuseOffer(videoId: string): Promise<ReuseOffer | null> {
  try {
    const { res } = await authedCall((a) => fetch(apiGateway.quote(a.userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization: a.Authorization, ...currentLocaleHeaders() }, body: JSON.stringify({ reuse_of: videoId }) }));
    return res.ok ? parseReuse(await json(res)) : null;
  } catch { return null; }
}

/** POST videos/generate {reuse}: the same video in another shape or language, for the price the sheet showed (never more: 409 price_changed otherwise). */
export async function startReuse(videoId: string, kind: ReuseKind, to: string, credits: number, requestId: string): Promise<ReuseStart> {
  try {
    const { res } = await authedCall((a) => fetch(apiGateway.generateVideo(a.userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization: a.Authorization, ...currentLocaleHeaders() },
      body: JSON.stringify({ reuse: { from: videoId, kind, ...(kind === "shape" ? { aspect: to } : { language: to }) }, credits, client_request_id: requestId }) }));
    return reuseOutcome(res.status, await json(res));
  } catch { return { ok: false, kind: "error" }; }
}

/** GET videos/{id}/draft: the whole request of a finished video (R257), what Create is filled in with. Null when it cannot be read (Create then opens with the words only). */
export async function getDraft(videoId: string): Promise<Draft | null> {
  try {
    const { res } = await authedCall((a) => fetch(`${apiGateway.getVideo(a.userId, videoId)}/draft`, { headers: { Authorization: a.Authorization, ...currentLocaleHeaders() } }));
    return res.ok ? parseDraft(await json(res)) : null;
  } catch { return null; }
}
