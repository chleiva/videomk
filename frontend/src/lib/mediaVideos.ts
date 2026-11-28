// Videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md, R185). Pure logic first (the kind filter, counts, labels, the add gate, selection rules), then the VideoAdder: a thin layer over the
// Create clip pipeline (ClipUploader) that keeps each clip in the library once it is ready. Its network is INJECTED, so the whole path is tested without a browser (mediaVideos.test.ts).
// Wording rule (same as clips): nothing here, or in the strings it picks, ever says check, scan, verify, safe, safety or review.
import { isVideo, parseKeep } from "./library";
import type { KeepFailKind, KeepResult, KindCounts, KindFilter, Photo, Summary, VideoLimits } from "./library";
import { videoGate } from "./videoClips";
import type { ClipItem, ClipUploader, VideoUploadCaps } from "./videoClips";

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
/** The ids kept within a cap per kind, in the order given (so the newest pick is the one dropped). */
export function limitByKind(ids: readonly string[], items: readonly Pick<Photo, "id" | "kind">[], max: { photos: number; videos: number }): { ids: string[]; droppedVideos: boolean; droppedPhotos: boolean } {
  const by = new Map(items.map((p) => [p.id, p.kind] as const));
  let ph = 0, vi = 0, droppedVideos = false, droppedPhotos = false;
  const out: string[] = [];
  for (const id of ids) {
    if (by.get(id) === "video") { if (vi < max.videos) { vi++; out.push(id); } else droppedVideos = true; }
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
export type AddGate =
  | { state: "hidden" }                                              // not offered here: the menu has no Videos item
  | { state: "paused" }                                              // switched off for a while: no Videos item, the empty state says so
  | { state: "blocked"; reason: "full" | "storage" | "quota" | "plan"; plan?: string | null }   // the item stays and says why
  | { state: "ok"; room: number };                                   // how many videos can be added now

export function addGate(videos: VideoLimits | undefined, caps: VideoUploadCaps | undefined, o: { readOnly?: boolean; live?: number } = {}): AddGate {
  if (!videos || !videos.enabled || !caps) return { state: "hidden" };
  if (videos.paused || caps.paused) return { state: "paused" };
  if (o.readOnly) return { state: "blocked", reason: "storage" };
  if (videos.limit_items > 0 && videos.used_items >= videos.limit_items) return { state: "blocked", reason: "full" };
  if (videos.limit_bytes > 0 && videos.used_bytes >= videos.limit_bytes) return { state: "blocked", reason: "storage" };
  if (!videos.can_add) return { state: "blocked", reason: "full" };
  const g = videoGate(caps);
  if (!g.open) return g.reason === "paused" ? { state: "paused" } : { state: "blocked", reason: g.reason, plan: g.plan };
  const live = o.live ?? 0;
  const libRoom = videos.limit_items > 0 ? videos.limit_items - videos.used_items - live : Infinity;
  const dayRoom = caps.clipsPerDay > 0 ? caps.clipsLeftToday - live : Infinity;
  const room = Math.floor(Math.min(libRoom, dayRoom));
  if (room <= 0) return libRoom <= 0 ? { state: "blocked", reason: "full" } : { state: "blocked", reason: "quota" };
  return { state: "ok", room: Number.isFinite(room) ? room : 99 };
}

// ---------------------------------------------------------------- tile words (the strings are keys of the app-library catalogue)
type T = (k: string, v?: Record<string, string | number>) => string;
/** The date a tile shows and says: the day taken, else the day added. */
export function dateWords(p: Pick<Photo, "taken" | "added">, locale: string): string {
  const d = new Date(p.taken || p.added || "");
  if (Number.isNaN(d.getTime())) return "";
  try { return new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: p.taken ? "UTC" : undefined }).format(d); } catch { return ""; }
}
/** What a screen reader says for a tile: "Photo, 14 July 2024, Phuket" / "Video, 4 seconds, with sound, 14 July 2024. Waves roll onto a beach." The poster's alt is the same sentence. */
export function tileLabel(p: Photo, locale: string, t: T): string {
  const when = dateWords(p, locale);
  if (!isVideo(p)) return [t("media.v_photo_word"), [when, p.place].filter(Boolean).join(", ")].filter(Boolean).join(", ");
  const parts = [t("media.v_video_word"), t("media.v_seconds", { n: wholeSeconds(p.duration) }), ...(p.sound ? [t("media.v_with_sound")] : []), ...(when ? [when] : [])].join(", ");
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

// ---------------------------------------------------------------- why a video could not be added
export interface AddFailure { kind: "network" | "check_failed" | "too_big" | "bad_request" | "quota" | "paused" | "plan" | "safety" | "rejected" | "error" | KeepFailKind; message?: string; retry: boolean; plan?: string | null; canUpgrade?: boolean }
/** One sentence for the person: the server's own (already in their language) when it sent one for a limit, else ours. Never a reason a clip was turned down. */
export function failureWords(f: AddFailure, t: T, v: { limit?: string; plan?: string; n?: number } = {}): string {
  const server = (f.message && ["quota", "plan", "paused", "videos_full", "storage_full", "safety"].includes(f.kind)) ? f.message : undefined;
  if (server) return server;
  switch (f.kind) {
    case "quota": return t("media.v_err_quota");
    case "plan": return v.plan ? t("media.v_err_plan_named", { plan: v.plan }) : t("media.v_err_plan");
    case "paused": case "safety": return t("media.v_err_paused");
    case "videos_full": return t(f.canUpgrade ? "media.v_full_upgrade" : "media.v_full", { n: v.n ?? 0 });
    case "storage_full": return t("media.v_err_storage");
    case "too_big": return t("media.v_err_too_big", { limit: v.limit ?? "150 MB" });
    case "rejected": return t("media.v_err_rejected");
    default: return t("media.v_err_generic");
  }
}
/** The limit line shown in place of "Add a video" when adding is blocked (summary numbers, the plan's name). */
export function blockedWords(g: Extract<AddGate, { state: "blocked" }>, t: T, s: Pick<Summary, "videos" | "can_upgrade"> | null, planName?: string | null): string {
  if (g.reason === "full") return t(s?.can_upgrade ? "media.v_full_upgrade" : "media.v_full", { n: s?.videos.limit_items ?? 0 });
  if (g.reason === "storage") return t("media.v_err_storage");
  if (g.reason === "quota") return t("media.v_err_quota");
  return planName || g.plan ? t("media.v_err_plan_named", { plan: planName ?? g.plan ?? "" }) : t("media.v_err_plan");
}

// ---------------------------------------------------------------- the VideoAdder: clip uploaded, then kept in My media
export type TileStage = "waiting" | "uploading" | "preparing" | "saving" | "failed";
export interface AddTile { key: string; name: string; poster?: string; aspect?: number; stage: TileStage; pct: number; sound: boolean; failure?: AddFailure }
export interface AdderSnapshot { tiles: AddTile[]; /** clips on their way (not failed) */ active: number; /** clips kept since the page opened */ added: number; failed: number }

export interface AdderDeps {
  keep(clipId: string): Promise<KeepResult>;
  /** Called after a clip is kept, before its tile goes away: the page reloads the list here, so the tile never leaves a gap. */
  onKept(r: Extract<KeepResult, { ok: true }>): Promise<void> | void;
}

type Phase = { k: "keeping" } | { k: "failed"; failure: AddFailure } | { k: "kept" };

export class VideoAdder {
  private phases = new Map<string, Phase>();   // by ClipItem.key
  private listeners = new Set<() => void>();
  private cached: AdderSnapshot | null = null;
  private addedN = 0;
  private off: () => void;
  constructor(private uploader: ClipUploader, private deps: AdderDeps) {
    this.off = uploader.subscribe(() => this.reconcile());
  }
  dispose(): void { this.off(); this.listeners.clear(); }

  subscribe(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  private emit() { this.cached = null; for (const l of this.listeners) l(); }

  snapshot(): AdderSnapshot {
    if (this.cached) return this.cached;
    const tiles: AddTile[] = [];
    for (const i of this.uploader.snapshot().items) {
      const ph = this.phases.get(i.key);
      if (ph?.k === "kept" || i.state === "cancelled") continue;
      tiles.push(this.tileOf(i, ph));
    }
    return (this.cached = { tiles, active: tiles.filter((x) => x.stage !== "failed").length, added: this.addedN, failed: tiles.filter((x) => x.stage === "failed").length });
  }

  private tileOf(i: ClipItem, ph?: Phase): AddTile {
    const base = { key: i.key, name: i.name, poster: i.poster, aspect: i.aspect, sound: i.useAudio };
    if (ph?.k === "failed") return { ...base, stage: "failed", pct: 0, failure: ph.failure };
    if (i.state === "failed" || i.state === "rejected") return { ...base, stage: "failed", pct: 0, failure: { kind: i.failure?.kind ?? "error", message: i.failure?.message, retry: i.failure?.retry ?? false, plan: i.failure?.plan, canUpgrade: i.failure?.canUpgrade } };
    if (i.state === "queued") return { ...base, stage: "waiting", pct: 0 };
    if (i.state === "uploading") return { ...base, stage: "uploading", pct: i.pct };
    if (i.state === "ready") return { ...base, stage: "saving", pct: 100 };
    return { ...base, stage: "preparing", pct: i.state === "analysing" ? 100 : 0 };
  }

  /** A clip that became ready is moved into My media once (an answer of `duplicate` counts as added). */
  private reconcile(): void {
    for (const i of this.uploader.snapshot().items) {
      if (i.state === "ready" && i.id && !this.phases.has(i.key)) void this.keep(i.key, i.id);
    }
    this.emit();
  }

  private async keep(key: string, clipId: string): Promise<void> {
    this.phases.set(key, { k: "keeping" });
    let r: KeepResult;
    try { r = await this.deps.keep(clipId); } catch { r = { ok: false, kind: "network", canUpgrade: false, retry: true }; }
    if (!this.uploader.snapshot().items.some((x) => x.key === key)) { this.phases.delete(key); this.emit(); return; }   // removed while it was being saved
    if (!r.ok) { this.phases.set(key, { k: "failed", failure: { kind: r.kind, message: r.message, retry: r.retry, canUpgrade: r.canUpgrade } }); this.emit(); return; }
    try { await this.deps.onKept(r); } catch { /* the list reloads on the next visit */ }
    this.phases.set(key, { k: "kept" });
    this.addedN++;
    this.emit();
  }

  /** Try again: a failed upload gets a fresh slot; a clip that could not be saved is saved again. */
  retry(key: string): void {
    const ph = this.phases.get(key);
    if (ph?.k === "failed") {
      if (!ph.failure.retry) return;
      const clipId = this.uploader.snapshot().items.find((x) => x.key === key)?.id;
      if (!clipId) return;
      void this.keep(key, clipId); this.emit();
      return;
    }
    this.uploader.retry(key);
  }
  /** Take the tile away (cancels what is on its way; a clip the server holds is deleted by the uploader, best effort). */
  remove(key: string): void { this.phases.delete(key); this.uploader.remove(key); this.emit(); }
  busy(): boolean { return this.snapshot().active > 0; }
}

export { parseKeep };
