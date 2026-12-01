// The real network behind the RawAdder (lib/rawVideos.ts): the library's own routes (POST /items, GET /items?ids=, POST /items/{id}) and the files straight to S3. Never shows a raw error:
// the callers show the server's `message` (already in the person's language) or our own sentence.
import { isExpectedS3Url, uploadToSlot } from "./deck";
import { libraryCall } from "./library";
import { parseLinksAnswer, parsePoll, parseSlotAnswer, parseSlotError, rawFail } from "./rawVideos";
import type { CompleteResult, LinksResult, PartResult, PollEntry, Probed, RawDeps, SlotsResult } from "./rawVideos";
import { parsePhoto } from "./library";
import type { Photo } from "./library";
import { probeVideo } from "./localVideo";
import { sha256Hex } from "./videoClipDeps";
import { fingerprintBlob } from "./fingerprint";
import { browserSpeedStore, recordSpeed } from "./uploadAdvice";

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** One part: a PUT of the exact bytes to the signed link. The part's ETag header (exposed by the bucket's CORS rule) is what "complete" needs. */
export function putPart(url: string, part: Blob, onProgress: (loaded: number) => void, signal: AbortSignal): Promise<PartResult> {
  return new Promise((resolve) => {
    if (!isExpectedS3Url(url)) return resolve({ ok: false, code: "failed" });
    const xhr = new XMLHttpRequest();
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded); };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) { const etag = xhr.getResponseHeader("ETag"); return resolve(etag ? { ok: true, etag } : { ok: false, code: "failed" }); }
      resolve({ ok: false, code: "failed", expired: xhr.status === 403 });
    };
    xhr.onerror = () => resolve({ ok: false, code: "failed" });
    xhr.ontimeout = () => resolve({ ok: false, code: "failed" });
    xhr.onabort = () => resolve({ ok: false, code: "aborted" });
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    if (signal.aborted) return resolve({ ok: false, code: "aborted" });
    xhr.open("PUT", url);
    xhr.send(part);
  });
}

export function rawVideoDeps(onReady: (items: Photo[]) => Promise<void> | void): RawDeps {
  return {
    sleep, now: () => Date.now(), onReady,
    onSpeed: (bytes, ms) => { recordSpeed(browserSpeedStore, bytes, ms); },   // the moving average behind "about 25 min on this connection"
    async sha256(file) { return sha256Hex(file); },
    async fingerprint(file) { return fingerprintBlob(file); },
    async slots(items): Promise<SlotsResult> {
      const r = await libraryCall("/items", { body: { items } });
      if (r.status === 0) return { ok: false, failure: rawFail("upload") };
      if (!r.ok || !Array.isArray(r.body?.items)) return { ok: false, failure: parseSlotError(r.body?.code ?? r.body?.error, r.status, r.body) };
      const by = new Map<number, unknown>();
      r.body.items.forEach((a: any, i: number) => by.set(typeof a?.index === "number" ? a.index : i, a));
      return { ok: true, answers: items.map((_, i) => parseSlotAnswer(by.get(i))) };
    },
    post: (plan, file, onProgress, signal) => uploadToSlot({ id: "", url: plan.url, fields: plan.fields }, file, onProgress, signal).then((r) => (r.ok ? { ok: true as const } : { ok: false as const, code: r.code === "aborted" ? ("aborted" as const) : ("failed" as const) })),
    putPart,
    async complete(id, parts): Promise<CompleteResult> {
      const r = await libraryCall(`/items/${encodeURIComponent(id)}`, { body: parts ? { parts } : {} });
      if (r.status === 0) return { ok: false, failure: rawFail("upload") };
      if (r.status === 202 || (r.ok && r.body?.status === "processing")) return { ok: true, status: "processing" };
      if (r.ok && r.body?.status === "ready") return { ok: true, status: "ready", item: parsePhoto(r.body.item) };
      if (r.ok) return { ok: true, status: "processing" };
      const code = r.body?.code ?? r.body?.error;
      if (code === "unfinished") return { ok: false, reupload: true, failure: rawFail("upload") };
      if (r.status === 502) return { ok: false, failure: rawFail("processing") };
      return { ok: false, failure: parseSlotError(code, r.status, r.body) };
    },
    async links(id): Promise<LinksResult> {   // R216: fresh links for the slot the server already holds (same id, same space, no hash)
      const r = await libraryCall(`/items/${encodeURIComponent(id)}`, { body: { links: true } });
      return parseLinksAnswer(r.status, r.body);
    },
    async poll(ids): Promise<PollEntry[] | null> {
      const r = await libraryCall(`/items?ids=${ids.map(encodeURIComponent).join(",")}`);
      return r.ok ? parsePoll(r.body) : null;
    },
    async probe(file) {
      const p = await probeVideo(file);
      return { duration: p.duration, poster: p.poster, aspect: p.aspect };
    },
    revoke(url) { try { URL.revokeObjectURL(url); } catch { /* nothing to free */ } },
  };
}

/**
 * R315: the network behind the whole videos of Create (a RawAdder with `transient` and `keep`). The same routes and the same S3 uploads as My media; nothing is reloaded when a video is
 * ready (it is not in My media), and the first look at the file (length, sound, poster) was already taken when it was attached: `known` hands it over, so a file is never opened twice.
 */
export function wholeVideoDeps(known: { get(file: File): Probed | undefined }): RawDeps {
  return { ...rawVideoDeps(() => {}), async probe(file) { return known.get(file) ?? null; } };
}

