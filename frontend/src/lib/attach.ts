// Create is ONE flow for photos and videos (R250, docs/WEB_CREATE_ONE_FLOW_2026-11-30.md, spec docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md sections 3 and 7).
// The rules of the attached area, pure and tested (attach.test.ts): ONE list of items in the order they were attached, ONE counter, ONE quiet status, the total cap, what a drop, a paste or a
// file chooser brings, the grid's selection with Undo, the time line's rounding and the "too much for this length" line. No React, no network, no clock here.
import { looksLikeVideo } from "./videoClips";
import { IMAGE_EXT } from "./upload";

type T = (k: string, p?: Record<string, string | number>) => string;
export type Kind = "photo" | "video";
/** uploading: bytes going up; preparing: being read or cut on this device, or made ready by the server; waiting: its turn has not come; failed: did not work (the reason is `reason`). */
export type ItemStatus = "ready" | "uploading" | "preparing" | "waiting" | "failed";
export interface AttachItem {
  /** Stable for the life of the item (the order of attaching never changes it). */
  id: string; kind: Kind; status: ItemStatus; pct: number;
  /** Seconds, for a video when known. */
  duration?: number; thumb?: string; name?: string; source: "device" | "library";
  /** An i18n key of the reason when failed, and whether Try again can help. */
  reason?: string; retry?: boolean;
}

// ---------------------------------------------------------------- the counter and the status
export function tally(items: readonly Pick<AttachItem, "kind">[]): { photos: number; videos: number; total: number } {
  const videos = items.filter((i) => i.kind === "video").length;
  return { photos: items.length - videos, videos, total: items.length };
}

/** "75 photos · 22 videos": a kind that has none is left out; nothing at all for an empty list. `t` is the catalogue (plural keys cx.count.photos / cx.count.videos). */
export function counterText(items: readonly Pick<AttachItem, "kind">[], t: T): string {
  const c = tally(items);
  return [c.photos > 0 ? t("cx.count.photos", { n: c.photos }) : "", c.videos > 0 ? t("cx.count.videos", { n: c.videos }) : ""].filter(Boolean).join(" · ");
}

/** The cap shows only from 90% of it ("450 of 500"), and "· Full" at the cap; before that the count alone (the 100 badge of the old build is gone). */
export function capText(total: number, cap: number, t: T): string | null {
  if (cap <= 0 || total < Math.floor(cap * 0.9)) return null;
  return t(total >= cap ? "cx.count.full" : "cx.count.cap", { n: total, max: cap });
}

export type Status =
  | { kind: "none" }
  | { kind: "uploading"; pct: number }
  | { kind: "preparing"; done: number; total: number }
  | { kind: "failed"; n: number };

/** The ONE status line: what is going on (uploading wins over preparing), else how many did not upload, else nothing. Overall percentage over everything that did not fail. */
export function statusOf(items: readonly AttachItem[]): Status {
  const live = items.filter((i) => i.status !== "failed");
  const active = live.filter((i) => i.status !== "ready");
  if (active.length) {
    const sending = active.some((i) => i.status === "uploading" || i.status === "waiting");
    if (!sending) {
      const prep = active.filter((i) => i.status === "preparing");
      return { kind: "preparing", done: live.length - prep.length, total: live.length };
    }
    const sum = live.reduce((n, i) => n + (i.status === "ready" ? 100 : i.status === "uploading" ? Math.max(0, Math.min(99, i.pct)) : 0), 0);
    return { kind: "uploading", pct: Math.min(99, Math.floor(sum / live.length)) };
  }
  const bad = items.filter((i) => i.status === "failed").length;
  return bad ? { kind: "failed", n: bad } : { kind: "none" };
}
/** Something is still going up or being made ready: the tab asks before it closes (and nothing else is asked). */
export const inFlight = (items: readonly AttachItem[]): boolean => items.some((i) => i.status !== "ready" && i.status !== "failed");
export const failedCount = (items: readonly AttachItem[]): number => items.filter((i) => i.status === "failed").length;

/** The status as one sentence (the live region reads this). */
export function statusText(s: Status, t: T): string {
  return s.kind === "uploading" ? t("cx.up.progress", { pct: s.pct }) : s.kind === "preparing" ? t("cx.up.prep", { done: s.done, total: s.total }) : s.kind === "failed" ? t("cx.up.failed", { n: s.n }) : "";
}
/** The screen reader hears the status at 25, 50, 75, 100 percent and on any change of kind, never every percent. */
export function announceKey(s: Status): string {
  if (s.kind === "uploading") return `u${Math.floor(s.pct / 25) * 25}`;
  return s.kind === "none" ? "" : s.kind === "preparing" ? "p" : `f${s.n}`;
}

// ---------------------------------------------------------------- the total cap
/** How many more may be attached: the server's number for this account (one total for photos and videos), never below 0. */
export const roomLeft = (cap: number, attached: number): number => Math.max(0, cap - attached);

export type CapNote = { kind: "added"; added: number; cap: number } | { kind: "plan"; cap: number };
export interface Intake { picks: { file: File; kind: Kind }[]; skipped: number; left: number; note: CapNote | null }

/**
 * What a file chooser, a drop or a paste brought: pictures and (where videos are offered) videos, in the order given, up to the room left. Anything else (a sidecar file, a document) is
 * ignored quietly. When more came than fits, what fits is added and ONE note says so: "Added 120. 500 is the most in one video." (or the plan's own number, when it is lower than the maximum).
 */
export function intake(files: readonly File[], o: { room: number; cap: number; technicalMax?: number; videos: boolean }): Intake {
  const usable: { file: File; kind: Kind }[] = [];
  let skipped = 0;
  for (const f of files) {
    if (f.type.startsWith("image/") || IMAGE_EXT.test(f.name)) usable.push({ file: f, kind: "photo" });
    else if (o.videos && looksLikeVideo(f)) usable.push({ file: f, kind: "video" });
    else skipped++;
  }
  const take = usable.slice(0, Math.max(0, o.room));
  const left = usable.length - take.length;
  const lowerThanMax = o.technicalMax != null && o.cap < o.technicalMax;
  const note: CapNote | null = left > 0 ? (take.length === 0 && lowerThanMax ? { kind: "plan", cap: o.cap } : { kind: "added", added: take.length, cap: o.cap }) : null;
  return { picks: take, skipped, left, note };
}

/** Pictures on the clipboard (a screenshot, "copy image"): files first, then file items. Text pastes return nothing, so the text goes into the prompt as usual. */
export function pastedFiles(data: { files?: ArrayLike<File> | null; items?: ArrayLike<{ kind: string; getAsFile(): File | null }> | null } | null | undefined): File[] {
  if (!data) return [];
  const files = Array.from(data.files ?? []);
  if (files.length) return files;
  const out: File[] = [];
  for (const it of Array.from(data.items ?? [])) { if (it.kind === "file") { const f = it.getAsFile(); if (f) out.push(f); } }
  return out;
}
/** Is a drag carrying files (not text or a link)? Only then the page shows "Drop to add". */
export const dragHasFiles = (dt: { types?: ArrayLike<string> } | null | undefined): boolean => !!dt?.types && Array.from(dt.types).includes("Files");

// ---------------------------------------------------------------- the grid: filter, selection, remove with Undo
export type Filter = "all" | "photo" | "video";
export function filterItems<T extends Pick<AttachItem, "kind">>(items: readonly T[], f: Filter): T[] { return f === "all" ? [...items] : items.filter((i) => i.kind === f); }
export function filterCounts(items: readonly Pick<AttachItem, "kind">[]): Record<Filter, number> { const c = tally(items); return { all: c.total, photo: c.photos, video: c.videos }; }

export interface GridState { selecting: boolean; selected: string[]; filter: Filter }
export const gridStart: GridState = { selecting: false, selected: [], filter: "all" };
export type GridAction =
  | { type: "select-mode" } | { type: "done" } | { type: "toggle"; id: string } | { type: "all"; ids: string[] } | { type: "filter"; filter: Filter } | { type: "drop"; ids: string[] };

/** The grid's state machine: Select (or a long press) enters selection; a tap toggles; Select all takes the current filter; Done ends it; removed ids leave the selection. */
export function gridReduce(s: GridState, a: GridAction): GridState {
  switch (a.type) {
    case "select-mode": return { ...s, selecting: true };
    case "done": return { ...s, selecting: false, selected: [] };
    case "toggle": return { ...s, selecting: true, selected: s.selected.includes(a.id) ? s.selected.filter((x) => x !== a.id) : [...s.selected, a.id] };
    case "all": return { ...s, selecting: true, selected: [...new Set([...s.selected, ...a.ids])] };
    case "filter": return { ...s, filter: a.filter };
    case "drop": return { ...s, selected: s.selected.filter((x) => !a.ids.includes(x)) };
  }
}
/** Select all is a toggle in effect: when everything in view is already selected the button offers nothing more (it stays, selected). */
export const allSelected = (visible: readonly { id: string }[], selected: readonly string[]): boolean => visible.length > 0 && visible.every((i) => selected.includes(i.id));

/** Removing is soft until the Undo window ends: a removed id is hidden (it leaves the list, the counts and the request); Undo shows it again at its old place because the list order never changes. */
export const UNDO_MS = 6000;
export const visibleItems = <T extends { id: string }>(items: readonly T[], hidden: ReadonlySet<string>): T[] => items.filter((i) => !hidden.has(i.id));
export function removeBatch(hidden: ReadonlySet<string>, ids: readonly string[]): Set<string> { return new Set([...hidden, ...ids]); }
export function undoBatch(hidden: ReadonlySet<string>, ids: readonly string[]): Set<string> { const n = new Set(hidden); for (const id of ids) n.delete(id); return n; }

/** The unified list in the order of attaching: `order` is the ids in that order, `byId` what each source says now. An id whose source forgot it (removed for good) simply drops out. */
export function orderItems(order: readonly string[], byId: ReadonlyMap<string, AttachItem>): AttachItem[] { return order.flatMap((id) => { const i = byId.get(id); return i ? [i] : []; }); }

// ---------------------------------------------------------------- the time line (spec 3.9)
export type EtaParts = { kind: "min"; n: number } | { kind: "hmin"; h: number; m: number } | { kind: "h"; h: number };
/**
 * "Takes about 12 min": from the upper end of the server's estimate (`eta_seconds.high`, never the optimistic end), nothing under 3 minutes; 3 to 10 min in whole minutes rounded up, 10 to 60
 * to the next 5 minutes, an hour and more to the next 15 minutes. One value, never a range.
 */
export function etaParts(seconds: number | null | undefined): EtaParts | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 180) return null;
  const min = seconds / 60;
  let m: number;
  if (min <= 10) m = Math.ceil(min - 1e-9);
  else if (min <= 60) m = Math.ceil(min / 5 - 1e-9) * 5;
  else m = Math.ceil(min / 15 - 1e-9) * 15;
  if (m < 60) return { kind: "min", n: m };
  const h = Math.floor(m / 60), r = m % 60;
  return r === 0 ? { kind: "h", h } : { kind: "hmin", h, m: r };
}
export function etaWords(seconds: number | null | undefined, t: T): string | null {
  const p = etaParts(seconds);
  if (!p) return null;
  return t("cx.eta", { value: p.kind === "min" ? t("cx.eta.min", { n: p.n }) : p.kind === "h" ? t("cx.eta.h", { h: p.h }) : t("cx.eta.hmin", { h: p.h, m: p.m }) });
}

// ---------------------------------------------------------------- more than fits the chosen length (spec 3.10)
export interface Capacity { fits_all?: boolean; suggested_minutes?: number | null; would_leave_out?: number }
export interface FitLine { suggested: number | null }
/** One calm line when the attachments do not fit the chosen length, with the length that holds them all (when the plan makes it). Nothing when everything fits or the server did not say. */
export function fitLine(c: Capacity | null | undefined, presets: readonly number[], planMaxMinutes?: number | null): FitLine | null {
  if (!c || c.fits_all !== false) return null;
  const s = typeof c.suggested_minutes === "number" && c.suggested_minutes > 0 ? c.suggested_minutes : null;
  const ok = s != null && (planMaxMinutes == null || s <= planMaxMinutes + 1e-9) && presets.some((p) => Math.abs(p - s) < 1e-9);
  return { suggested: ok ? s : null };
}

// ---------------------------------------------------------------- Create with media only, the examples
/** Create is active with media and an empty prompt; with nothing attached it needs words. */
export const hasWords = (text: string, items: readonly unknown[], deck = false): boolean => text.trim().length > 0 || items.length > 0 || deck;
/** The three example prompts show only when media is attached and the prompt is empty (they type into the prompt, never send). */
export const showExamples = (text: string, items: readonly unknown[]): boolean => items.length > 0 && text.trim().length === 0;

// ---------------------------------------------------------------- the picker's room line
export const libraryRoom = (room: number, selected: number): number => Math.max(0, room - selected);

// ---------------------------------------------------------------- what a tile says to a screen reader (spec section 4)
const clock = (sec: number): string => { const s = Math.max(1, Math.round(sec)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
/** "Photo 3 of 97" / "Video, 0:14, uploading 72 percent" / "Video, 0:20, did not upload. Press to try again". `index` is 1-based. */
export function tileLabel(i: Pick<AttachItem, "kind" | "status" | "pct" | "duration" | "retry" | "reason">, index: number, total: number, t: T): string {
  const base = i.kind === "photo" ? t("cx.tile.photo", { i: index, n: total }) : i.duration && i.duration > 0 ? t("cx.tile.video_dur", { d: clock(i.duration) }) : t("cx.tile.video");
  const state = i.status === "uploading" ? t("cx.tile.uploading", { pct: Math.max(0, Math.min(99, Math.round(i.pct))) }) : i.status === "preparing" ? t("cx.tile.preparing") : i.status === "waiting" ? t("cx.tile.waiting") : i.status === "failed" ? t("cx.tile.failed") : "";
  const why = i.status === "failed" ? (i.retry ? `. ${t("cx.tile.retry")}` : i.reason ? `. ${t(i.reason)}` : "") : "";
  return `${base}${state ? `, ${state}` : ""}${why}`;
}
export const durationBadge = clock;
