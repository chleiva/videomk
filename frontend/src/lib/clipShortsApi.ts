// The calls of "Make shorts" (docs/CLIP_SHORTS.md): whether a finished video can give shorts (no model call), its moments (one selection call the first time, kept by the
// server), and making the ticked ones.
import { authedCall } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";
import { parseShorts, shortsOutcome } from "./clipShorts";
import type { ShortsOffer, ShortsStart } from "./clipShorts";

const json = (r: Response) => r.json().catch(() => ({}));

async function quote(body: Record<string, unknown>): Promise<{ ok: boolean; offer: ShortsOffer | null }> {
  try {
    const { res } = await authedCall((a) => fetch(apiGateway.quote(a.userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization: a.Authorization, ...currentLocaleHeaders() }, body: JSON.stringify(body) }));
    return { ok: res.ok, offer: res.ok ? parseShorts(await json(res)) : null };
  } catch { return { ok: false, offer: null }; }
}

/** POST videos/quote {shorts_of, peek}: null = show nothing (knob off, not a recording, an older server, a failure). Never a model call. */
export async function peekShorts(videoId: string): Promise<ShortsOffer | null> {
  return (await quote({ shorts_of: videoId, peek: true })).offer;
}

/** POST videos/quote {shorts_of}: the moments ("ready"), none found ("none"), or `error` when the call failed (the sheet offers Try again). */
export async function getShorts(videoId: string): Promise<ShortsOffer | { status: "error" }> {
  const r = await quote({ shorts_of: videoId });
  return r.offer && r.offer.status !== "available" ? r.offer : { status: "error" };
}

/** POST videos/generate {shorts}: the ticked clips, for the price the sheet showed (never more: 409 price_changed otherwise). */
export async function startShorts(videoId: string, clips: string[], opts: { captions: boolean; titleCard: boolean }, credits: number, requestId: string): Promise<ShortsStart> {
  try {
    const { res } = await authedCall((a) => fetch(apiGateway.generateVideo(a.userId), { method: "POST", headers: { "Content-Type": "application/json", Authorization: a.Authorization, ...currentLocaleHeaders() },
      body: JSON.stringify({ shorts: { from: videoId, clips, captions: opts.captions, title_card: opts.titleCard }, credits, client_request_id: requestId }) }));
    return shortsOutcome(res.status, await json(res));
  } catch { return { ok: false, kind: "error" }; }
}
