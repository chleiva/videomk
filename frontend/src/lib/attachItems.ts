// The three sources of an attachment (photos going up, videos of this computer being cut and sent, My media items) as ONE kind of item for the attached area (lib/attach.ts). Pure.
import type { AttachItem } from "./attach";
import type { PrepItem } from "./clipPrep";
import type { LibClip } from "./libraryClips";
import type { UploadItem } from "./upload";
import type { ClipItem } from "./videoClips";
import type { KeptTile } from "./rawVideos";
import { wholeReasonKey, wholeStatus } from "./wholeRules";

/** A photo of this computer: queued is waiting its turn, preparing/uploading say so, done and duplicate are ready; a cancelled one is not an item any more. */
export function fromPhoto(i: UploadItem, thumb?: string): AttachItem | null {
  if (i.state === "cancelled") return null;
  const base = { kind: "photo" as const, source: "device" as const, thumb, name: i.name, pct: i.pct };
  switch (i.state) {
    case "queued": return { ...base, id: `p:${i.key}`, status: "waiting" };
    case "preparing": return { ...base, id: `p:${i.key}`, status: "preparing" };
    case "uploading": return { ...base, id: `p:${i.key}`, status: "uploading" };
    case "done": case "duplicate": return { ...base, id: `p:${i.key}`, status: "ready", pct: 100 };
    case "failed": return { ...base, id: `p:${i.key}`, status: "failed", retry: true, reason: "cx.item.up_failed" };
    case "no_space": return { ...base, id: `p:${i.key}`, status: "failed", retry: false, reason: "cx.item.no_space" };
    default: return { ...base, id: `p:${i.key}`, status: "failed", retry: false, reason: "cx.item.photo_unreadable" };   // unsupported
  }
}

/** A video that is being read or cut on this computer, or could not be made ready. */
export function fromPrep(p: PrepItem): AttachItem {
  const base = { id: p.key, kind: "video" as const, source: "device" as const, thumb: p.poster, name: p.name, duration: p.duration, pct: p.pct };
  if (p.state === "preparing") return { ...base, status: "preparing" };
  return { ...base, status: "failed", retry: p.reason === "cut", reason: p.reason === "too_big" ? "cx.item.cant_cut" : p.reason === "cut" ? "cx.item.cut_failed" : "cx.item.unreadable" };
}

/** A video handed to the uploader: waiting its turn, being read (hashing), going up, or being made ready by the server (analysing). `id` is the page's own id (the preparer's key), kept for life. */
export function fromClip(i: ClipItem, id: string): AttachItem {
  const base = { id, kind: "video" as const, source: "device" as const, thumb: i.poster ?? i.clip?.thumbUrl, name: i.name, duration: i.duration ?? i.clip?.sourceDuration ?? i.clip?.duration, pct: i.pct };
  switch (i.state) {
    case "queued": return { ...base, status: "waiting" };
    case "hashing": return { ...base, status: "preparing", pct: 0 };
    case "uploading": return { ...base, status: "uploading" };
    case "analysing": return { ...base, status: "preparing", pct: 0 };
    case "ready": return { ...base, status: "ready", pct: 100 };
    case "failed": return { ...base, status: "failed", retry: i.failure?.retry === true, reason: i.failure?.kind === "plan" || i.failure?.kind === "quota" || i.failure?.kind === "paused" ? "cx.item.not_allowed" : "cx.item.up_failed" };
    default: return { ...base, status: "failed", retry: false, reason: "cx.item.unreadable" };   // rejected, cancelled
  }
}

/** R315: a video that goes up whole (the file as it is, in parts). The same four states as on Android: waiting, uploading with the real share of the bytes, ready, did not upload. */
export function fromWhole(w: KeptTile, id: string): AttachItem {
  const s = wholeStatus(w.stage, w.pct);
  const base = { id, kind: "video" as const, source: "device" as const, thumb: w.poster, name: w.name, duration: w.duration, pct: s.pct };
  if (s.status !== "failed") return { ...base, status: s.status };
  return { ...base, status: "failed", retry: w.failure?.retry === true, reason: wholeReasonKey(w.failure) };
}

/** A My media item: a photo is ready; a video is ready once the server made it ready (`lib`), preparing until then, failed when it could not be (retry when it can be tried again). Without the video feature there is nothing to prepare. */
export function fromLib(p: { id: string; thumb_url: string; kind?: "photo" | "video"; duration?: number; legacy?: boolean }, lib: LibClip | undefined, canPrepare: boolean): AttachItem {
  const base = { id: `l:${p.id}`, kind: p.kind === "video" ? ("video" as const) : ("photo" as const), source: "library" as const, thumb: p.thumb_url || undefined, duration: p.duration, pct: 100 };
  if (p.kind !== "video" || p.legacy || !canPrepare) return { ...base, status: "ready" };
  if (!lib || lib.status === "preparing") return { ...base, status: "preparing", pct: 0 };
  if (lib.status === "failed") return { ...base, status: "failed", retry: lib.failure?.retry === true, reason: lib.failure?.kind === "gone" ? "cx.item.gone" : "cx.item.up_failed" };
  return { ...base, status: "ready" };
}

/** `left_out_line` of GET video, only when something was left out (the server sends the sentence only then, and only for a completed video). Nothing otherwise: never a warning. */
export function leftOutLine(body: any): string | null {
  const line = typeof body?.left_out_line === "string" ? body.left_out_line.trim() : "";
  const n = typeof body?.left_out?.count === "number" ? body.left_out.count : line ? 1 : 0;
  return line && n > 0 ? line.slice(0, 300) : null;
}
