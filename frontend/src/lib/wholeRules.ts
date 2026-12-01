// R315: a video of this computer longer than the light threshold goes up WHOLE, exactly as the Android app sends it (R253): a hidden "transient" My media video through the library's own
// raw-video upload (`transient: true` on the slot), never cut in the browser. The contract is in docs/WEB_WHOLE_VIDEO_UPLOAD_R315.md. This file is the PURE part (no imports, no network, no
// clock): what the server offers, which video goes whole, how a whole video is named in the brief, the quote and the Create request. The queue itself is the RawAdder (lib/rawVideos.ts) with
// `transient` and `keep`; the React binding is components/app/useWholeVideos.ts. Tested in wholeRules.test.ts.

// ---------------------------------------------------------------- what the server offers (`capabilities.video_upload`)
/** `whole_file` and `whole_file_limits`: the same numbers the Android app reads (core/VideoClip.kt WholeFileLimits). Decimal bytes, whole seconds. */
export interface WholeCaps { wholeFile: boolean; maxBytes: number; maxSeconds: number; lightSeconds: number; transientDays: number; transientBytes: number }
export const WHOLE_DEFAULTS: WholeCaps = { wholeFile: false, maxBytes: 20_000_000_000, maxSeconds: 4 * 3600, lightSeconds: 20, transientDays: 7, transientBytes: 20_000_000_000 };

const pos = (v: unknown, d: number): number => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : d);
/** Read leniently: a server without the field (or with the knob off) is "not offered"; a limit it does not send keeps the default. */
export function parseWholeCaps(videoUpload: any): WholeCaps {
  const l = videoUpload && typeof videoUpload === "object" && videoUpload.whole_file_limits && typeof videoUpload.whole_file_limits === "object" ? videoUpload.whole_file_limits : {};
  const d = WHOLE_DEFAULTS;
  return {
    wholeFile: videoUpload?.whole_file === true, maxBytes: pos(l.max_bytes, d.maxBytes), maxSeconds: pos(l.max_seconds, d.maxSeconds), lightSeconds: pos(l.light_seconds, d.lightSeconds),
    transientDays: pos(l.transient_days, d.transientDays), transientBytes: pos(l.transient_bytes, d.transientBytes),
  };
}

// ---------------------------------------------------------------- which video goes whole
/** Android's rule (WholeRules.isWhole): only where the server says `whole_file`, and only when the video is LONGER than the light threshold. A length the browser cannot read goes whole too
 *  (it cannot be cut here either; the server reads it). */
export function isWhole(caps: Pick<WholeCaps, "wholeFile" | "lightSeconds"> | null | undefined, durationSeconds: number | null | undefined): boolean {
  if (!caps || !caps.wholeFile) return false;
  if (durationSeconds == null || !Number.isFinite(durationSeconds) || durationSeconds <= 0) return true;
  return durationSeconds > caps.lightSeconds;
}

/**
 * The route of one attached video. `typeOk`: the library takes this file type (else the clip path says why it cannot be used). `clipRoom`: how many more clips the clip path takes today:
 * with none left a short video goes up whole too, so it is never refused for that (Android: `routeVideos`).
 */
export function routeOf(caps: Pick<WholeCaps, "wholeFile" | "lightSeconds"> | null | undefined, v: { duration: number | null | undefined; typeOk: boolean }, clipRoom: number): "whole" | "clip" {
  if (!caps?.wholeFile || !v.typeOk) return "clip";
  return isWhole(caps, v.duration) || clipRoom <= 0 ? "whole" : "clip";
}

/**
 * How many videos a file chooser, a drop or a paste may bring now. Without whole files: today's rule (the clip gate must be open, then the clips left). With whole files the day's clip count
 * does not hold a video back (it goes whole): the room is the room of the video itself; only a pause or a plan that has no videos still closes the door.
 */
export function videoRoom(o: { wholeFile: boolean; gateOpen: boolean; gateReason?: "paused" | "quota" | "plan"; clipRoom: number; room: number }): number {
  if (o.wholeFile && (o.gateOpen || o.gateReason === "quota")) return Math.max(0, o.room);
  return o.gateOpen ? Math.max(0, o.clipRoom) : 0;
}

// ---------------------------------------------------------------- how a whole video is named in the requests
/** A whole video that is ready is a library video: `{id, start: 0, sound}` in `library_media` (brief, quote, generate), as Android sends it (LibraryChoice(0.0, sound of videos AND it has sound)). */
export function wholeEntry(libraryId: string, soundOn: boolean, hasAudio: boolean | null | undefined): { id: string; start: number; sound: boolean } {
  return { id: libraryId, start: 0, sound: soundOn === true && hasAudio !== false };
}

/** `prepare_after_create: true` next to `library_media` that names a video, where the server prepares after Create (capabilities `video_upload.prepare_after_create`). Without it the
 *  launcher answers 409 for a video with no prepared cut and never understands a long one whole. Android and iOS send it with every `library_media`. */
export function prepareAfterCreate(serverPrepares: boolean, library: readonly unknown[]): Record<string, unknown> {
  return serverPrepares && library.some((e) => !!e && typeof e === "object") ? { prepare_after_create: true } : {};
}

/** A My media video that the server understands whole (longer than the light threshold, where whole files are on): no cut is prepared for it at attach time; it rides on `prepare_after_create`. */
export function libraryRidesWhole(caps: (Pick<WholeCaps, "wholeFile" | "lightSeconds"> & { prepareAfterCreate?: boolean }) | null | undefined, v: { kind?: string; legacy?: boolean; duration?: number }): boolean {
  return !!caps?.wholeFile && caps.prepareAfterCreate === true && v.kind === "video" && !v.legacy && typeof v.duration === "number" && Number.isFinite(v.duration) && v.duration > caps.lightSeconds;
}

/** `videos_pending` of the brief (docs/CREATE_API.md, R314): attached videos that have no id the server can read yet (waiting, going up, being made ready). 0 to 100; nothing when there are none. */
export function videosPendingExtra(items: readonly { kind: string; status: string }[]): Record<string, unknown> {
  const n = items.filter((i) => i.kind === "video" && i.status !== "ready" && i.status !== "failed").length;
  return n > 0 ? { videos_pending: Math.min(100, n) } : {};
}

/** What the quote is told about a whole video still on its way: its REAL length (the server understands it whole), never the used seconds of a clip. `fallback` when the length is not known. */
export const declaredWholeSeconds = (duration: number | null | undefined, fallback: number): number => (duration != null && Number.isFinite(duration) && duration > 0 ? duration : fallback);

// ---------------------------------------------------------------- the tile and the words of a failure
export type WholeStage = "waiting" | "uploading" | "processing" | "saving" | "failed" | "ready";
export interface WholeFailureLike { kind: string; retry: boolean; message?: string; size?: number; max?: number }
/** The four states the strip shows, the same as Android's tile: waiting, sending with the real share of the bytes, ready, failed (with or without Try again). The server working on it reads "preparing". */
export function wholeStatus(stage: WholeStage, pct: number): { status: "ready" | "uploading" | "preparing" | "waiting" | "failed"; pct: number } {
  switch (stage) {
    case "ready": return { status: "ready", pct: 100 };
    case "uploading": return { status: "uploading", pct: Math.max(0, Math.min(99, Math.round(pct))) };
    case "processing": case "saving": return { status: "preparing", pct: 0 };
    case "failed": return { status: "failed", pct: 0 };
    default: return { status: "waiting", pct: 0 };
  }
}
/** The catalogue key a failed tile says to a screen reader when Try again cannot help (no placeholders: a tile's reason is a plain sentence). */
export function wholeReasonKey(f: Pick<WholeFailureLike, "kind"> | undefined): string {
  switch (f?.kind) {
    case "too_big": return "cx.item.wf_too_big";
    case "too_long": return "cx.item.wf_too_long";
    case "type": case "empty": case "bad_request": return "cx.item.unreadable";
    case "plan": case "paused": case "adds": case "full": case "storage": case "transient_full": return "cx.item.not_allowed";
    default: return "cx.item.up_failed";
  }
}

type T = (k: string, v?: Record<string, string | number>) => string;
/** "12 min", "4 h", "5 h 10 min": the words of the time line (`cx.eta.*`); under a minute "1 min". */
export function lengthWords(seconds: number, t: T): string {
  const minutes = Math.max(1, Math.ceil(seconds / 60)), h = Math.floor(minutes / 60), m = minutes % 60;
  return h === 0 ? t("cx.eta.min", { n: m }) : m === 0 ? t("cx.eta.h", { h }) : t("cx.eta.hmin", { h, m });
}
const sizeWords = (bytes: number): string => { const gb = bytes / 1e9; return gb >= 1 ? `${Math.round(gb * 10) / 10} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`; };
/**
 * ONE plain sentence for the line under the prompt when a whole video cannot be used, or null when the tile's own mark and Try again say enough (a lost connection, a slow server).
 * A limit says its numbers; a refusal the server worded (plan, pause, the day's adds) is shown as it is.
 */
export function wholeFailureLine(f: WholeFailureLike | undefined, v: { bytes: number; duration?: number }, caps: Pick<WholeCaps, "maxBytes" | "maxSeconds">, t: T): string | null {
  if (!f) return null;
  if (f.kind === "too_big") return t("cx.wf.too_big", { size: sizeWords(f.size ?? v.bytes), max: sizeWords(f.max ?? caps.maxBytes) });
  if (f.kind === "too_long") return v.duration && v.duration > 0 ? t("cx.wf.too_long", { length: lengthWords(v.duration, t), max: lengthWords(caps.maxSeconds, t) }) : f.message ?? t("cx.item.wf_too_long");
  if (f.kind === "transient_full") return t("cx.wf.full");
  if (f.kind === "type" || f.kind === "empty" || f.kind === "bad_request") return t("cx.item.unreadable");
  if (f.kind === "plan" || f.kind === "paused" || f.kind === "adds" || f.kind === "full" || f.kind === "storage" || f.kind === "rejected") return f.message ?? t("cx.item.not_allowed");
  return null;
}

/** Create is not started while a whole video of the draft did not upload: the recording is never left out silently. The person tries again or removes it. */
export const blocksCreate = (wholes: readonly { stage: WholeStage }[]): boolean => wholes.some((w) => w.stage === "failed");

// ---------------------------------------------------------------- the request check said "attach your recording"
/** The title of the sheet when the request check stops a request. `reason: "needs_media"` (R314): the request is about the person's own recording and nothing is attached. */
export function stopTitleKey(kind: "not_supported" | "blocked" | "paused", reason?: string): string {
  if (kind === "paused") return "create.paused_title";
  return kind === "not_supported" && reason === "needs_media" ? "create.needs_media_title" : "create.cant_make_title";
}
