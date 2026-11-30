// Videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md R185, docs/MEDIA_VIDEOS_RAW_2026-11-29.md R186): the pure logic of the page (the kind filter, counts, labels, the add gate, selection rules).
// The queue that adds videos is lib/rawVideos.ts.
// Wording rule (same as clips): nothing here, or in the strings it picks, ever says check, scan, verify, safe, safety or review.
import { isVideo } from "./library";
import type { KindCounts, KindFilter, Photo, Summary, VideoLimits } from "./library";
import type { VideoUploadCaps } from "./videoClips";

// ---------------------------------------------------------------- the kind filter: remembered for the session, "All" by default
export const KIND_KEY = "vmk_media_kind";
export const KINDS: readonly KindFilter[] = ["all", "photo", "video"];
export const isKind = (v: unknown): v is KindFilter => v === "all" || v === "photo" || v === "video";
type Store = Pick<Storage, "getItem" | "setItem">;
export function readKind(store?: Store | null): KindFilter {
  try { const v = (store ?? sessionStorage).getItem(KIND_KEY); return isKind(v) ? v : "all"; } catch { return "all"; }
}
export function writeKind(kind: KindFilter, store?: Store | null): void {
  try { (store ?? sessionStorage).setItem(KIND_KEY, kind); } catch { /* private mode: the choice lasts until the page closes */ }
}

/** Arrow keys, Home and End in the segmented filter (a radiogroup: the arrows select, like a native one). */
export function nextKind(current: KindFilter, key: string): KindFilter | null {
  const i = KINDS.indexOf(current);
  if (key === "ArrowRight" || key === "ArrowDown") return KINDS[(i + 1) % KINDS.length];
  if (key === "ArrowLeft" || key === "ArrowUp") return KINDS[(i - 1 + KINDS.length) % KINDS.length];
  if (key === "Home") return KINDS[0];
  if (key === "End") return KINDS[KINDS.length - 1];
  return null;
}

/** "128", then "1.2k" above 999 (Spanish "1,2 mil" through the language's own compact form). */
export function formatCount(n: number, locale = "en"): string {
  const v = Math.max(0, Math.floor(n));
  if (v <= 999) return String(v);
  try { return new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(v).replace(/^(\d.*)K$/, "$1k"); } catch { return `${Math.round(v / 100) / 10}k`; }
}
/** The number the segment shows for a kind. */
export const countOf = (c: KindCounts | undefined, kind: KindFilter): number => (c ? (kind === "all" ? c.all : c[kind]) : 0);

/** "0:04": whole seconds, at least 1 for any clip with a length. */
export function formatDuration(sec: number | undefined): string {
  const s = sec == null || !Number.isFinite(sec) || sec <= 0 ? 0 : Math.max(1, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
export const wholeSeconds = (sec: number | undefined): number => (sec == null || !Number.isFinite(sec) || sec <= 0 ? 1 : Math.max(1, Math.round(sec)));

// ---------------------------------------------------------------- selection by kind
export function kindTally(ids: readonly string[], items: readonly Pick<Photo, "id" | "kind">[]): { photos: number; videos: number } {
  const by = new Map(items.map((p) => [p.id, p.kind] as const));
  let photos = 0, videos = 0;
  for (const id of ids) { const k = by.get(id); if (k === "video") videos++; else if (k) photos++; }
  return { photos, videos };
}
/** The ids kept within a cap per kind and, when given, a total over both kinds, in the order given (so the newest pick is the one dropped). */
export function limitByKind(ids: readonly string[], items: readonly Pick<Photo, "id" | "kind">[], max: { photos: number; videos: number }, total = Infinity): { ids: string[]; droppedVideos: boolean; droppedPhotos: boolean } {
  const by = new Map(items.map((p) => [p.id, p.kind] as const));
  let ph = 0, vi = 0, droppedVideos = false, droppedPhotos = false;
  const out: string[] = [];
  for (const id of ids) {
    const video = by.get(id) === "video";
    if (out.length >= total) { if (video) droppedVideos = true; else droppedPhotos = true; continue; }   // R230: photos and videos share ONE total (`total`), whatever the kind
    if (video) { if (vi < max.videos) { vi++; out.push(id); } else droppedVideos = true; }
    else if (ph < max.photos) { ph++; out.push(id); } else droppedPhotos = true;
  }
  return { ids: out, droppedVideos, droppedPhotos };
}
/** "Make a video" with videos in the selection: how many fit in one video on this plan. */
export function videoRoom(selectedVideos: number, perVideo: number): { fits: boolean; room: number } {
  const room = Math.max(0, perVideo);
  return { fits: selectedVideos <= room, room };
}

/** Whether a preview may play by itself: never with reduced motion or data-saver (the poster with a play button stays). */
export function autoplayAllowed(env: { reducedMotion?: boolean; saveData?: boolean } = {}): boolean {
  let reduced = env.reducedMotion, save = env.saveData;
  try { if (reduced === undefined) reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { reduced = false; }
  try { if (save === undefined) save = (navigator as any)?.connection?.saveData === true; } catch { save = false; }
  return !reduced && !save;
}

// ---------------------------------------------------------------- the Add menu: shown, explained or hidden
// Adding a video to My media stores the file as it is (R186): it takes no clip of the day, so the clip counts of Create do not apply here and an account with no daily limit never meets
// "come back tomorrow". What decides: the library's own answer (`summary.videos`: enabled, paused, can_add) and, for the plan's right, `capabilities.video_upload`. Everything else (file limits,
// the plan's number and bytes of videos, the daily ceiling) is the server's answer for each file, shown for that file only.
export type AddGate =
  | { state: "hidden" }                                              // not offered here: the menu has no Videos item
  | { state: "paused" }                                              // switched off for a while: no Videos item, the empty state says so
  | { state: "blocked"; reason: "full" | "storage" | "plan"; plan?: string | null }   // the item stays and says why
  | { state: "ok" };

export function addGate(videos: VideoLimits | undefined, caps: Partial<VideoUploadCaps> | undefined, o: { readOnly?: boolean } = {}): AddGate {
  if (!videos || !videos.enabled) return { state: "hidden" };
  if (videos.paused || caps?.paused) return { state: "paused" };
  if (o.readOnly) return { state: "blocked", reason: "storage" };
  if (caps && !caps.available && caps.requiresPlan) return { state: "blocked", reason: "plan", plan: caps.requiresPlan };
  if (!videos.can_add) {
    if (videos.limit_bytes > 0 && videos.used_bytes >= videos.limit_bytes && !(videos.limit_items > 0 && videos.used_items >= videos.limit_items)) return { state: "blocked", reason: "storage" };
    return { state: "blocked", reason: "full" };
  }
  return { state: "ok" };
}

// ---------------------------------------------------------------- tile words (the strings are keys of the app-library catalogue)
type T = (k: string, v?: Record<string, string | number>) => string;
/** The date a tile shows and says: the day taken, else the day added. */
export function dateWords(p: Pick<Photo, "taken" | "added">, locale: string): string {
  const d = new Date(p.taken || p.added || "");
  if (Number.isNaN(d.getTime())) return "";
  try { return new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: p.taken ? "UTC" : undefined }).format(d); } catch { return ""; }
}
/** "4 seconds", "1 min 5 s": the length as it is said (an original can be ten minutes long). */
export function durationWords(sec: number | undefined, t: T): string {
  const s = wholeSeconds(sec);
  return s < 60 ? t("media.v_seconds", { n: s }) : t("media.v_minutes_seconds", { m: Math.floor(s / 60), s: s % 60 });
}
/** Whether the speaker shows on a tile and in the facts: an original says "has sound"; an older 5-second copy says "sound kept". */
export const soundShown = (p: Pick<Photo, "original" | "hasAudio" | "sound">): boolean => (p.original ? p.hasAudio === true : p.sound === true);

/** What a screen reader says for a tile: "Photo, 14 July 2024, Phuket" / "Video, 4 seconds, with sound, 14 July 2024. Waves roll onto a beach." The poster's alt is the same sentence. */
export function tileLabel(p: Photo, locale: string, t: T): string {
  const when = dateWords(p, locale);
  if (!isVideo(p)) return [t("media.v_photo_word"), [when, p.place].filter(Boolean).join(", ")].filter(Boolean).join(", ");
  const parts = [t("media.v_video_word"), durationWords(p.duration, t), ...(soundShown(p) ? [t("media.v_with_sound")] : []), ...(when ? [when] : [])].join(", ");
  return p.description ? `${parts}. ${p.description}` : parts;
}

/** "Delete 3 photos and 1 video?": the title for any mix (the other cases are the plain plurals). */
export function deleteTitleKey(photos: number, videos: number): { key: string; params: Record<string, number> } {
  if (photos > 0 && videos > 0) return { key: "media.v_delete_both", params: { photos, videos } };
  if (videos > 0) return { key: "media.v_delete_videos", params: { n: videos } };
  return { key: "media.delete_title", params: { n: photos } };
}
/** "Add 4 (1 video)" on the picker's confirm button. */
export function pickerUseKey(photos: number, videos: number): { key: string; params: Record<string, number> } {
  return videos > 0 ? { key: "media.v_picker_use", params: { n: photos + videos, videos } } : { key: "media.picker_use", params: { n: photos } };
}

/** The limit line shown in place of "Add a video" when adding is blocked (summary numbers, the plan's name). */
export function blockedWords(g: Extract<AddGate, { state: "blocked" }>, t: T, s: Pick<Summary, "videos" | "can_upgrade"> | null, planName?: string | null): string {
  if (g.reason === "full") return t(s?.can_upgrade ? "media.v_full_upgrade" : "media.v_full", { n: s?.videos.limit_items ?? 0 });
  if (g.reason === "storage") return t("media.v_err_storage");
  return planName || g.plan ? t("media.v_err_plan_named", { plan: planName ?? g.plan ?? "" }) : t("media.v_err_plan");
}

