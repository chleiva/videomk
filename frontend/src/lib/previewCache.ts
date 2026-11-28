// Signed links for the muted looping preview of a library video. GET /library/items/{id} gives a link valid for 10 minutes; a hover must not ask again and again, so a link is kept
// for 8 minutes per id (never longer: an expired link would show a broken tile) and one request serves everyone asking at the same moment. The network is injected (tested in mediaVideos.test.ts).
export const PREVIEW_TTL_MS = 8 * 60 * 1000;

export interface UrlCache { get(id: string): Promise<string | null>; forget(id: string): void }

export function createUrlCache(fetchUrl: (id: string) => Promise<string | null>, now: () => number = Date.now, ttl = PREVIEW_TTL_MS): UrlCache {
  const done = new Map<string, { url: string; at: number }>();
  const inflight = new Map<string, Promise<string | null>>();
  return {
    get(id) {
      const hit = done.get(id);
      if (hit && now() - hit.at < ttl) return Promise.resolve(hit.url);
      const wait = inflight.get(id);
      if (wait) return wait;
      const p = fetchUrl(id).then((url) => { if (url) done.set(id, { url, at: now() }); return url; }, () => null).finally(() => { inflight.delete(id); });
      inflight.set(id, p);
      return p;
    },
    forget(id) { done.delete(id); },
  };
}
