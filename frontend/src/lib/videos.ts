// The video list: item shape, normalisation of the API payload, day groups (Today / Yesterday / Earlier, as in the apps' DayGroup) and the making progress.
import { parseVideoLook } from "./looks";
import { isConsentRefusal } from "./aiConsent";
import type { VideoLook } from "./looks";
import { parseVideoRefund } from "./experimentalRefund";
import type { VideoRefund } from "./experimentalRefund";

export type Status = "queued" | "running" | "complete" | "error" | "rejected";
export type Stage = "starting" | "writing" | "deck_reading" | "deck_writing" | "assets" | "storyboard" | "rendering";

export interface TaskItem {
  id: string;
  title?: string;
  status: Status;
  stage?: Stage;
  editable?: boolean;
  can_fix_word?: boolean;   // R406: the server offers "A word or name is wrong" on this video (docs/FIX_A_WORD_R406.md)
  reject_reason?: string | null;
  eta_seconds?: number | null;
  created_at?: string | null;
  download_url?: string | null;
  preview_gif_url?: string | null;
  cover_url?: string | null;   // the designed cover JPEG in the video's own shape (engine/cover.py): the poster; absent on older videos
  duration_s?: number | null;
  video_url?: string | null;
  aspect?: string | null;   // "9:16", "1:1", "4:5" (absent: 16:9)
  can_retry?: boolean;   // a failed video the server will run again as the SAME item (POST .../retry)
  look?: VideoLook | null;   // the look the video got (docs/CREATE_API.md "The video record"); absent on older servers and before the plan exists
  experimental?: boolean;   // R275: the server says the look this video got is experimental (a small tag in its details); absent: no tag
  experimental_refund?: VideoRefund;   // R277: the one-time goodwill refund of this video: an offer, or the fact that it was refunded; absent with the switch off
  cancelled?: boolean;   // stopped by the person (CANCELLED): credits came back, it can be tried again or removed
  making?: Making | null;   // what is known about the video being made (scenes done, one live line); absent on older servers and before the plan exists
  // docs/VIDEO_RECOVERY_2026-11-29.md: every field below is optional; an older server sends none of them and the card is the old one.
  title_or_preview?: string | null;   // the title, else the first words of the person's own request
  charged?: boolean;                  // false once a failed or cancelled video was refunded
  requested_minutes?: number | null;  // the length asked for (a video not finished yet has no duration_s)
  requested_aspect?: string | null;
  resumable?: boolean;                // FAILED: it can continue from where it stopped (POST .../resume), at no charge
  failed_stage?: FailedStage | null;
  resumes_left?: number | null;
  // R199 / R257 (backend common/failure_kinds.py), the same contract the Android card follows (core/Recovery.kt): what a FAILED video may do next and the friendly sentence to show. Absent on older servers.
  retry_kind?: RetryKind;
  user_message?: string;
  gate_failed?: boolean;              // the first-video quality gate refused the result: the free video is back
  retry_refused?: boolean;            // the server said `can_retry: false` in so many words (absent is not a refusal: an older server says nothing)
}
export type RetryKind = "try_again" | "continue" | "edit" | "none";
export type FailedStage = "planning" | "producing" | "finishing";

// ---------------------------------------------------------------- the optional `making` object (docs/CREATE_API.md "Making status")
export interface MakingScene { index: number; done: boolean; thumb_url?: string }
export interface Making { scene_total?: number; scene_done?: number; live_line?: string; narration_line?: string; scenes?: MakingScene[] }

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const count = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.floor(v) : undefined);
const line = (v: unknown, max: number): string | undefined => { const s = typeof v === "string" ? v.trim() : ""; return s ? s.slice(0, max) : undefined; };

/** Every field is optional and anything malformed is dropped, never thrown: a server that sends less (or nothing) still gets a working screen. null when nothing usable is left. */
export function parseMaking(raw: unknown): Making | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  const seen = new Set<number>();
  const scenes = (Array.isArray(r.scenes) ? r.scenes : []).flatMap((x): MakingScene[] => {
    const index = count((x as any)?.index);
    if (!index || seen.has(index)) return [];
    seen.add(index);
    const u = (x as any)?.thumb_url;
    const done = (x as any)?.done === true;
    return [{ index, done, ...(done && typeof u === "string" && /^https:\/\//.test(u) ? { thumb_url: u } : {}) }];
  }).sort((a, b) => a.index - b.index).slice(0, 200);
  let total = count(r.scene_total), done = count(r.scene_done);
  if (total === undefined && scenes.length) total = scenes.length;
  if (done === undefined && scenes.length) done = scenes.filter((x) => x.done).length;
  if (total !== undefined && done !== undefined) done = Math.min(done, total);
  const out: Making = {
    ...(total ? { scene_total: total } : {}), ...(total && done !== undefined ? { scene_done: done } : {}),
    ...(line(r.live_line, 120) ? { live_line: line(r.live_line, 120) } : {}), ...(line(r.narration_line, 240) ? { narration_line: line(r.narration_line, 240) } : {}),
    ...(scenes.length ? { scenes } : {}),
  };
  return Object.keys(out).length ? out : null;
}

/** "Scene 5 of 9": the scene in work is the one after the last finished. null when the server did not say, and once every scene is done (the render and the
 *  finishing touches have no scene in work: seen against QA, "Scene 3 of 3 · Putting the scenes together" read as if the third scene were still being made). */
export function sceneCounter(m: Making | null | undefined): { index: number; total: number } | null {
  if (!m?.scene_total) return null;
  const done = m.scene_done ?? 0;
  return done >= m.scene_total ? null : { index: done + 1, total: m.scene_total };
}

export interface StripTile { index: number; state: "done" | "now" | "todo"; thumb?: string }
/** The film strip: one tile per planned scene in story order. Scenes do not finish in order, so "now" is the first one not done. Without a scene list the counts draw plain tiles. */
export function stripTiles(m: Making | null | undefined, thumbs: Record<string, string> = {}, videoId = ""): StripTile[] {
  if (!m) return [];
  const total = m.scene_total ?? m.scenes?.length ?? 0;
  if (!total) return [];
  const by = new Map((m.scenes ?? []).map((x) => [x.index, x] as const));
  const tiles: StripTile[] = [];
  let nowSet = false;
  for (let i = 1; i <= total; i++) {
    const sc = by.get(i);
    const done = sc ? sc.done : i <= (m.scene_done ?? 0);
    const thumb = done ? thumbs[sceneKey(videoId, i)] ?? sc?.thumb_url : undefined;
    if (done) tiles.push({ index: i, state: "done", ...(thumb ? { thumb } : {}) });
    else if (!nowSet) { nowSet = true; tiles.push({ index: i, state: "now" }); }
    else tiles.push({ index: i, state: "todo" });
  }
  return tiles;
}

export const sceneKey = (videoId: string, index: number) => `${videoId}#${index}`;
/** A scene's picture link is signed for minutes and changes on every poll; the picture does not. Keep the first link per video and scene so a poll never reloads a tile. */
export function stableSceneThumbs(prev: Record<string, string>, items: { id: string; making?: Making | null }[]): Record<string, string> {
  let next = prev;
  for (const it of items) for (const sc of it.making?.scenes ?? []) {
    const k = sceneKey(it.id, sc.index);
    if (sc.thumb_url && !next[k]) { if (next === prev) next = { ...prev }; next[k] = sc.thumb_url; }
  }
  return next;
}
/** For the session cache: the private, short-lived scene links are never stored (docs/CREATE_API.md); the counts and the line are. */
export function withoutSceneLinks(items: TaskItem[]): TaskItem[] {
  return items.map((i) => (i.making?.scenes?.some((x) => x.thumb_url) ? { ...i, making: { ...i.making, scenes: i.making.scenes.map(({ thumb_url: _u, ...rest }) => rest) } } : i));
}
const sameMaking = (a: Making | null | undefined, b: Making | null | undefined): boolean => {
  if (!a || !b) return !a && !b;
  return a.scene_total === b.scene_total && a.scene_done === b.scene_done && a.live_line === b.live_line && a.narration_line === b.narration_line
    && (a.scenes?.length ?? 0) === (b.scenes?.length ?? 0) && (a.scenes ?? []).every((x, i) => x.done === b.scenes![i].done && x.index === b.scenes![i].index && !!x.thumb_url === !!b.scenes![i].thumb_url);
};

const STATUS: Record<string, [Status, Stage?]> = {
  STARTED_PROCESSING: ["running", "starting"],
  PLOT_CREATION: ["running", "writing"],
  ASSETS_CREATION: ["running", "assets"],
  STORYBOARD_CREATION: ["running", "storyboard"],
  RENDERING: ["running", "rendering"],
  COMPLETE: ["complete"],
  ERROR: ["error"],
  FAILED: ["error"],
  CANCELLED: ["error"],
  REJECTED: ["rejected"],
};

export function s3ToHttps(uri: string | null | undefined): string | null {
  if (!uri || typeof uri !== "string") return null;
  const m = uri.match(/^s3:\/\/([^/]+)\/(.+)$/);
  if (!m) return uri;
  const [, bucket, key] = m;
  return bucket === "videomk.com" ? `https://videomk.com/${key}` : `https://${bucket}.s3.amazonaws.com/${key}`;
}

const PLACEHOLDER_TITLES = new Set(["untitled", "untitled video", "sin titulo", "video sin titulo"]);
const isPlaceholderTitle = (t: unknown): boolean => typeof t !== "string" || !t.trim() || PLACEHOLDER_TITLES.has(fold(t.trim()));
const minutesAsked = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) && v > 0 && v <= 240 ? v : undefined);

/** The optional recovery fields of one item; anything missing or malformed is left out, never thrown. */
function recoveryFields(it: any): Partial<TaskItem> {
  const st = it?.failed_stage;
  const left = count(it?.resumes_left);
  const asked = minutesAsked(it?.requested_minutes);
  return {
    ...(line(it?.title_or_preview, 200) ? { title_or_preview: line(it.title_or_preview, 200) } : {}),
    ...(typeof it?.charged === "boolean" ? { charged: it.charged } : {}),
    ...(asked ? { requested_minutes: asked } : {}),
    ...(typeof it?.requested_aspect === "string" && /^\d+:\d+$/.test(it.requested_aspect) ? { requested_aspect: it.requested_aspect } : {}),
    ...(typeof it?.resumable === "boolean" ? { resumable: it.resumable } : {}),
    ...(st === "planning" || st === "producing" || st === "finishing" ? { failed_stage: st as FailedStage } : {}),
    ...(left !== undefined ? { resumes_left: left } : {}),
    ...(it?.retry_kind === "try_again" || it?.retry_kind === "continue" || it?.retry_kind === "edit" || it?.retry_kind === "none" ? { retry_kind: it.retry_kind as RetryKind } : {}),
    ...(line(it?.user_message, 300) ? { user_message: line(it.user_message, 300) } : {}),
    ...(it?.gate_failed === true ? { gate_failed: true } : {}),
    ...(it?.can_retry === false ? { retry_refused: true } : {}),
  };
}

/** One list item from the API (null when it has no id). Unknown statuses count as queued. */
export function normalizeItem(it: any): TaskItem | null {
  const id: string | undefined = it?.video_id || it?.id;
  if (!id) return null;
  let [status, stage] = STATUS[(it?.status || "").toString().toUpperCase()] ?? ["queued", "starting"];
  // A video made from a presentation reports `stage` while the deck is read and the story written (docs/CREATE_API.md); it is ignored afterwards.
  if (stage === "writing" && (it?.stage === "deck_reading" || it?.stage === "deck_writing")) stage = it.stage;
  return {
    id, status, stage: status === "queued" || status === "running" ? stage : undefined,
    title: it?.title,
    editable: it?.editable === true,
    ...(it?.can_fix_word === true ? { can_fix_word: true } : {}),   // R406: "A word or name is wrong" is offered (a finished video with a saved plan, recording-led or not)
    reject_reason: typeof it?.reject_reason === "string" ? it.reject_reason : null,
    download_url: s3ToHttps(it?.video_uri) || it?.download_url || null,
    eta_seconds: typeof it?.eta_seconds === "number" ? it.eta_seconds : null,
    preview_gif_url: (it?.preview_gif_url as string | null) || s3ToHttps(it?.preview_gif_uri) || null,
    cover_url: typeof it?.cover_url === "string" ? it.cover_url : null,
    created_at: typeof it?.created_at === "string" ? it.created_at : null,
    duration_s: typeof it?.duration_s === "number" ? it.duration_s : null,
    video_url: typeof it?.video_url === "string" ? it.video_url : null,
    can_retry: it?.can_retry === true,
    ...recoveryFields(it),
    aspect: typeof it?.aspect === "string" && /^\d+:\d+$/.test(it.aspect) ? it.aspect : null,
    making: status === "queued" || status === "running" ? parseMaking(it?.making) : null,
    ...(parseVideoLook(it?.look) ? { look: parseVideoLook(it.look) } : {}),
    ...(it?.experimental === true ? { experimental: true } : {}),
    ...(parseVideoRefund(it?.experimental_refund) ? { experimental_refund: parseVideoRefund(it.experimental_refund) } : {}),
    ...((it?.status || "").toString().toUpperCase() === "CANCELLED" ? { cancelled: true } : {}),
  };
}

export const isMaking = (t: TaskItem) => t.status === "running" || t.status === "queued";

export function formatDuration(s?: number | null): string | null {
  if (!s || s <= 0) return null;
  return `${Math.floor(s / 60)}:${Math.floor(s % 60).toString().padStart(2, "0")}`;
}

// ---------------------------------------------------------------- day groups
export type DayGroup = "today" | "yesterday" | "earlier";
const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** A video without a (valid) date goes to Earlier. */
export function dayGroupOf(iso: string | null | undefined, now: Date = new Date()): DayGroup {
  if (!iso) return "earlier";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "earlier";
  if (sameDay(d, now)) return "today";
  const y = new Date(now); y.setDate(y.getDate() - 1);
  return sameDay(d, y) ? "yesterday" : "earlier";
}

/** Keeps the input order inside each group; empty groups are dropped. */
export function groupByDay<T extends { created_at?: string | null }>(items: T[], now: Date = new Date()): { group: DayGroup; items: T[] }[] {
  return (["today", "yesterday", "earlier"] as const)
    .map((group) => ({ group, items: items.filter((i) => dayGroupOf(i.created_at, now) === group) }))
    .filter((g) => g.items.length > 0);
}

// ---------------------------------------------------------------- making progress (four steps: script, voice, pictures, final cut)
export interface MakingInfo { segments: number[]; current: number; line: "starting" | "writing" | "deck_reading" | "deck_writing" | "voice_visuals" | "rendering" }

/** The server reports stages, not scenes (so there is no scene counter yet); the bar is an honest estimate of the four steps. */
export function makingInfo(stage: Stage | undefined): MakingInfo {
  switch (stage) {
    case "writing": return { segments: [0.6, 0, 0, 0], current: 0, line: "writing" };
    case "deck_reading": return { segments: [0.2, 0, 0, 0], current: 0, line: "deck_reading" };
    case "deck_writing": return { segments: [0.65, 0, 0, 0], current: 0, line: "deck_writing" };
    case "assets": return { segments: [1, 0.5, 0.3, 0], current: 1, line: "voice_visuals" };
    case "storyboard": return { segments: [1, 1, 0.6, 0], current: 2, line: "voice_visuals" };
    case "rendering": return { segments: [1, 1, 1, 0.5], current: 3, line: "rendering" };
    default: return { segments: [0.1, 0, 0, 0], current: 0, line: "starting" };
  }
}

/** A stable look for a thumbnail placeholder (0..3), from the id. */
export function placeholderTone(id: string): number {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return h % 4;
}

/** Whole minutes left for the card ("about 2 min"), or null while there is no estimate. Under a minute is 0. */
export function minutesLeft(etaSeconds: number | null | undefined): number | null {
  return typeof etaSeconds === "number" && etaSeconds >= 0 ? Math.floor((etaSeconds + 59) / 60) : null;
}

// ---------------------------------------------------------------- the redesigned list: search and a flicker-free thumbnail
/** Videos whose title (or, before there is one, the words of the request) contains every word of the query (case and accents ignored). An empty query keeps all. */
export function filterVideos<T extends { title?: string; title_or_preview?: string | null }>(items: T[], q: string): T[] {
  const words = fold(q).split(/\s+/).filter(Boolean);
  if (!words.length) return items;
  return items.filter((i) => { const t = fold(`${i.title ?? ""} ${i.title_or_preview ?? ""}`); return words.every((w) => t.includes(w)); });
}

/** Presigned thumbnail links change on every poll (new signature); the picture behind an id does not. Keeping the first link per id stops the list from re-requesting and flashing. */
export function stableThumbs(prev: Record<string, string>, items: { id: string; preview_gif_url?: string | null }[]): Record<string, string> {
  const next = { ...prev };
  for (const i of items) if (i.preview_gif_url && !next[i.id]) next[i.id] = i.preview_gif_url;
  return next;
}

/** Keeps the previous object for items whose visible fields did not change, so React skips them: a poll that changes one card redraws one card. */
export function reuseUnchanged(prev: TaskItem[], next: TaskItem[]): TaskItem[] {
  const by = new Map(prev.map((p) => [p.id, p] as const));
  return next.map((n) => {
    const p = by.get(n.id);
    if (!p) return n;
    const same = p.status === n.status && p.stage === n.stage && p.title === n.title && p.eta_seconds === n.eta_seconds && p.duration_s === n.duration_s && p.editable === n.editable
      && p.reject_reason === n.reject_reason && (p.preview_gif_url ? true : !n.preview_gif_url) && p.created_at === n.created_at && p.can_retry === n.can_retry && sameMaking(p.making, n.making)
      && !!p.cancelled === !!n.cancelled && p.title_or_preview === n.title_or_preview && p.charged === n.charged && p.requested_minutes === n.requested_minutes && p.requested_aspect === n.requested_aspect
      && p.resumable === n.resumable && p.retry_kind === n.retry_kind && p.user_message === n.user_message && !!p.gate_failed === !!n.gate_failed && !!p.retry_refused === !!n.retry_refused && p.failed_stage === n.failed_stage && p.resumes_left === n.resumes_left && JSON.stringify(p.look ?? null) === JSON.stringify(n.look ?? null) && !!p.experimental === !!n.experimental && JSON.stringify(p.experimental_refund ?? null) === JSON.stringify(n.experimental_refund ?? null);
    return same ? p : n;
  });
}

/** Poll delay: quick while something is being made (5 s, 8 s, 12 s ... up to 30 s), none when everything is finished or the tab is hidden. */
export function nextPollMs(attempt: number, anyMaking: boolean, hidden: boolean): number | null {
  if (!anyMaking || hidden) return null;
  return Math.min(30000, 5000 + attempt * 3000);
}

// ---------------------------------------------------------------- try again / remove (docs/CREATE_API.md "Retry a video")
/** What the retry route answered, as the list needs it. "Try again" reuses the SAME video: it never creates a second item and never resends a request without its photos. */
export type RetryOutcome =
  | { ok: true }                                                      // 202 restarted, or 200 already running
  | { ok: false; kind: "attachments" | "limit" | "rejected" | "credits" | "gone" | "unsupported" | "paused" | "consent" | "error"; message?: string };

export function retryOutcome(status: number, body: any): RetryOutcome {
  const message = typeof body?.message === "string" ? body.message : undefined;
  if (status === 200 || status === 202) return { ok: true };
  if (status === 402) return { ok: false, kind: "credits", message };
  if (status === 429) return { ok: false, kind: "paused", message };
  if (status === 409) {
    const code = String(body?.code ?? "");
    if (code === "attachments_unavailable") return { ok: false, kind: "attachments", message };
    if (code === "retry_limit") return { ok: false, kind: "limit", message };
    if (code === "rejected") return { ok: false, kind: "rejected", message };
    return { ok: false, kind: "error", message };
  }
  if (status === 404) return body?.code === "not_found" ? { ok: false, kind: "gone", message } : { ok: false, kind: "unsupported" };   // an older server has no such route: say so, never resend without the photos
  if (isConsentRefusal(status, body)) return { ok: false, kind: "consent", message };   // R269: the sheet asks and the call is sent again; never "not supported"
  if (status === 403 || status === 405) return { ok: false, kind: "unsupported" };
  return { ok: false, kind: "error", message };
}

/** The list right after a retry was accepted: the same item, now being made (first in the list until the next poll brings the server's view). */
export function markRetrying(items: TaskItem[], id: string): TaskItem[] {
  return items.map((i) => (i.id === id ? { ...i, status: "running" as Status, stage: "starting" as Stage, can_retry: false, reject_reason: null } : i));
}

// ---------------------------------------------------------------- cancel while making / delete a finished video (docs/CREATE_API.md "Cancel", "Delete")
/** What the cancel route answered. "try_again": the video moved a step between the server's read and write: the same call is sent once more. "done": it finished (or failed)
 *  meanwhile, so there is nothing to cancel and the list is refreshed. */
export type CancelOutcome =
  | { ok: true; refunded: number }
  | { ok: false; kind: "try_again" | "done" | "gone" | "unsupported" | "error"; message?: string };

export function cancelOutcome(status: number, body: any): CancelOutcome {
  const message = typeof body?.message === "string" ? body.message : undefined;
  if (status === 200) return { ok: true, refunded: typeof body?.refunded === "number" && body.refunded > 0 ? Math.floor(body.refunded) : 0 };
  if (status === 409) return body?.code === "try_again" ? { ok: false, kind: "try_again", message } : body?.code === "not_cancellable" ? { ok: false, kind: "done", message } : { ok: false, kind: "error", message };
  if (status === 404) return body?.code === "not_found" ? { ok: false, kind: "gone", message } : { ok: false, kind: "unsupported" };   // an older server has no such route
  if (status === 403 || status === 405) return { ok: false, kind: "unsupported" };
  return { ok: false, kind: "error", message };
}
/** The list right after a cancel: the same item, now stopped (it can be tried again or removed). The next poll brings `can_retry` from the server. */
export function markCancelled(items: TaskItem[], id: string): TaskItem[] {
  return items.map((i) => (i.id === id ? { ...i, status: "error" as Status, stage: undefined, making: null, cancelled: true } : i));
}

/** What DELETE answered. A repeated delete answers 404 not_found, which is success (the card goes). "making": cancel it first. "busy": an edit is rendering. */
export type DeleteOutcome = { ok: true } | { ok: false; kind: "making" | "busy" | "error"; message?: string };
export function deleteOutcome(status: number, body: any): DeleteOutcome {
  const message = typeof body?.message === "string" ? body.message : undefined;
  if ((status >= 200 && status < 300) || status === 404) return { ok: true };
  if (status === 409) return { ok: false, kind: body?.code === "not_deletable" ? "making" : body?.code === "busy" ? "busy" : "error", message };
  return { ok: false, kind: "error", message };
}

// ---------------------------------------------------------------- continue from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md section 3.2)
/** What the resume route answered. 202 and 200 "already running" are both success: the same card is being made again, at no charge (so there is no 402).
 *  "not_resumable" and "resume_limit": the card falls back to "Start again". "not_failed": it is not stopped any more, so the list is refreshed. */
export type ResumeOutcome =
  | { ok: true; resumes_left?: number }
  | { ok: false; kind: "not_failed" | "not_resumable" | "resume_limit" | "gone" | "unsupported" | "maintenance" | "consent" | "error"; message?: string };

export function resumeOutcome(status: number, body: any): ResumeOutcome {
  const message = typeof body?.message === "string" ? body.message : undefined;
  if (status === 202 || status === 200) { const left = count(body?.resumes_left); return { ok: true, ...(left !== undefined ? { resumes_left: left } : {}) }; }
  if (status === 409) {
    const code = String(body?.code ?? "");
    if (code === "not_failed" || code === "not_resumable" || code === "resume_limit") return { ok: false, kind: code, message };
    return { ok: false, kind: "error", message };
  }
  if (status === 404) return body?.code === "not_found" ? { ok: false, kind: "gone", message } : { ok: false, kind: "unsupported" };   // an older server has no such route
  if (isConsentRefusal(status, body)) return { ok: false, kind: "consent", message };   // R269
  if (status === 403 || status === 405) return { ok: false, kind: "unsupported" };
  if (status === 503) return { ok: false, kind: "maintenance", message };
  return { ok: false, kind: "error", message };
}

/** The list right after a resume was accepted: the same item, being made again (the next poll brings the server's view). */
export function markResuming(items: TaskItem[], id: string, resumesLeft?: number): TaskItem[] {
  return items.map((i) => (i.id === id ? { ...i, status: "running" as Status, stage: "assets" as Stage, can_retry: false, resumable: false, failed_stage: null, reject_reason: null, ...(resumesLeft !== undefined ? { resumes_left: resumesLeft } : {}) } : i));
}
/** The server said it cannot continue (or the continues are used up): the card offers "Start again" instead, whatever the list said before. */
export function markNotResumable(items: TaskItem[], id: string): TaskItem[] {
  return items.map((i) => (i.id === id ? { ...i, resumable: false, can_retry: true } : i));
}

// ---------------------------------------------------------------- the failed / in-progress card: what the video is, what stopped, what the button does
export interface CardChip { kind: "length" | "shape" | "when"; key: string; params?: Record<string, number | string> }
export type PrimaryKind = "resume" | "start_again" | "edit" | "none";
export interface FailedCardModel {
  title: string | null;                 // null: nothing is known about the video; the card shows its own "Untitled" line
  chips: CardChip[];
  whatStopped: string | null;           // i18n key; null for a rejected video (its own reason is shown) and when the server sent its own sentence
  message: string | null;               // the server's friendly sentence (`user_message`), shown instead of whatStopped
  chargedLine: string | null;           // i18n key: "You weren't charged."
  primary: { kind: PrimaryKind; labelKey: string | null; hintKey: string | null };
}

/** The best name for a card: the server's title_or_preview, else a real title (never the placeholder "Untitled video"), else null. */
export function cardTitle(v: Pick<TaskItem, "title" | "title_or_preview">): string | null {
  if (!isPlaceholderTitle(v.title_or_preview)) return v.title_or_preview!.trim();
  if (!isPlaceholderTitle(v.title)) return v.title!.trim();
  return null;
}

/** "Hours ago" as an i18n key and count, from the same units the list uses (common area: time.*). */
export function agoParts(iso: string | null | undefined, now: Date = new Date()): { key: string; params?: { n: number } } | null {
  if (!iso) return null;
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return null;
  const min = Math.floor(Math.max(0, now.getTime() - then) / 60000);
  if (min < 1) return { key: "time.just_now" };
  if (min < 60) return { key: "time.minutes", params: { n: min } };
  const hr = Math.floor(min / 60);
  if (hr < 24) return { key: "time.hours", params: { n: hr } };
  const day = Math.floor(hr / 24);
  if (day < 30) return { key: "time.days", params: { n: day } };
  const mon = Math.floor(day / 30);
  return mon < 12 ? { key: "time.months", params: { n: mon } } : { key: "time.years", params: { n: Math.floor(mon / 12) } };
}

const SHAPE_KEY: Record<string, string> = { "16:9": "gen.shape_wide", "9:16": "gen.shape_tall", "1:1": "gen.shape_square", "4:5": "gen.shape_portrait" };

/** The chips of a failed or in-progress card: length (what it made, else what was asked), shape, and when it was asked for. Whatever is not known is left out. */
export function cardChips(v: TaskItem, now: Date = new Date()): CardChip[] {
  const chips: CardChip[] = [];
  const secs = v.duration_s && v.duration_s > 0 ? v.duration_s : v.requested_minutes ? v.requested_minutes * 60 : 0;
  if (secs > 0) chips.push(secs < 60 ? { kind: "length", key: "gen.chip_sec", params: { n: Math.max(1, Math.round(secs)) } } : { kind: "length", key: "gen.chip_min", params: { n: Math.round(secs / 60) } });
  const aspect = v.requested_aspect || v.aspect;
  if (aspect) chips.push({ kind: "shape", key: SHAPE_KEY[aspect] ?? "gen.shape_other", params: { ratio: aspect } });
  const ago = agoParts(v.created_at, now);
  if (ago) chips.push({ kind: "when", key: ago.key, ...(ago.params ? { params: ago.params } : {}) });
  return chips;
}

const EDIT = { kind: "edit" as const, labelKey: "gen.edit_send", hintKey: "gen.edit_send_hint" };

/** Everything a failed card says, from the item alone. The rules are the Android card's (mobile/android core/Recovery.kt `FailedCardPresentation.make`), so the two never disagree:
 *  - a server that names `retry_kind` decides: `try_again` re-sends the SAME request as the same item (POST .../retry), `continue` resumes it at no charge, `edit` opens Create with the
 *    person's words (the same request would fail the same way); `none` or `can_retry: false` still leave a way forward (R257, no hard stops): Edit and send again;
 *  - a refused request (REJECTED) is never re-sent as it is: Edit and send again;
 *  - a server without the recovery fields gets the old wording ("We couldn't finish this video") and the old button.
 *  Remove is always there next to it (the card draws it). */
export function failedCardModel(v: TaskItem, now: Date = new Date()): FailedCardModel {
  const rejected = v.status === "rejected";
  const legacy = v.failed_stage == null && v.resumable === undefined && v.charged === undefined && !v.title_or_preview && !v.retry_kind && !v.user_message;
  const message = !rejected && !v.cancelled && v.user_message ? v.user_message : null;
  const whatStopped = rejected || message ? null
    : v.cancelled ? "gen.cancelled_detail"
    : v.gate_failed ? "gen.first_gate_failed"
    : v.failed_stage ? `gen.failed_${v.failed_stage}`
    : legacy ? "gen.error_detail"
    : "gen.failed_unknown";
  const chargedLine = !rejected && !v.cancelled && v.charged === false ? "gen.not_charged" : null;
  const failed = v.status === "error" && !v.cancelled;
  const resume = { kind: "resume" as const, labelKey: "gen.resume", hintKey: "gen.resume_hint" };
  const again = { kind: "start_again" as const, labelKey: "gen.retry", hintKey: null };
  let primary: FailedCardModel["primary"];
  if (rejected) primary = EDIT;
  else if (failed && v.retry_kind) primary = v.retry_refused || v.retry_kind === "none" || v.retry_kind === "edit" ? EDIT : v.retry_kind === "continue" ? resume : again;
  else if (failed && v.resumable === true) primary = resume;
  else if (v.status === "error" && v.can_retry) primary = legacy ? again : { kind: "start_again" as const, labelKey: "gen.start_again", hintKey: "gen.start_again_hint" };
  else if (failed && !legacy) primary = EDIT;
  else primary = { kind: "none" as const, labelKey: null, hintKey: null };
  return { title: cardTitle(v), chips: cardChips(v, now), whatStopped, message, chargedLine, primary };
}

/** Where "Edit and send again" goes: Create with the person's own words, shape and length filled in (the app's own page; the words are whatever the card shows). */
export function editAndSendUrl(v: TaskItem): string {
  const q = new URLSearchParams();
  const words = cardTitle(v);
  if (words) q.set("prompt", words.slice(0, 500));
  const aspect = v.requested_aspect || v.aspect;
  if (aspect) q.set("aspect", aspect);
  if (v.requested_minutes) q.set("minutes", String(v.requested_minutes));
  const s = q.toString();
  return s ? `/new?${s}` : "/new";
}
