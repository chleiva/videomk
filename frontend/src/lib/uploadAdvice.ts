// What a big add says before it starts (R216, docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md): the size, how long it will take on THIS connection, and a calm word about mobile data.
// Pure and DOM-free except `browserSpeedStore` / `connectionHint`, which are thin and wrapped in try/catch. Nothing here invents a number: with no measured speed there is no time line.
import { sizeWords } from "./rawVideos";

/** From this many bytes (all the files of one add together) the person is asked once before anything is sent. Small adds stay frictionless. */
export const CONFIRM_BYTES = 1_000_000_000;
/** Weight of the newest measurement in the moving average of the upload speed. */
export const SPEED_ALPHA = 0.3;
export const SPEED_KEY = "vmk_upload_bps";

export interface SpeedStore { get(): number | null; set(bytesPerSecond: number): void }

/** The moving average after one more measurement: `bytes` went up in `ms`. A measurement that says nothing (no time, no bytes) leaves the average alone. */
export function nextSpeed(previous: number | null, bytes: number, ms: number): number | null {
  if (!(bytes > 0) || !(ms > 0)) return previous;
  const now = (bytes / ms) * 1000;
  if (!Number.isFinite(now) || now <= 0) return previous;
  return previous && previous > 0 ? previous * (1 - SPEED_ALPHA) + now * SPEED_ALPHA : now;
}

/** Records a measurement into a store and returns the new average. */
export function recordSpeed(store: SpeedStore, bytes: number, ms: number): number | null {
  let prev: number | null = null;
  try { prev = store.get(); } catch { prev = null; }
  const next = nextSpeed(prev, bytes, ms);
  if (next != null && next !== prev) { try { store.set(next); } catch { /* storage is a convenience */ } }
  return next;
}

/** The store in localStorage (a private window or blocked storage simply remembers nothing). */
export const browserSpeedStore: SpeedStore = {
  get() { try { const v = Number(localStorage.getItem(SPEED_KEY)); return Number.isFinite(v) && v > 0 ? v : null; } catch { return null; } },
  set(v) { try { localStorage.setItem(SPEED_KEY, String(Math.round(v))); } catch { /* private mode */ } },
};

type T = (k: string, v?: Record<string, string | number>) => string;

/** "Under a minute", "About 25 min", "About 2 h 10 min" (through the catalog, so Spanish says "Unos 25 min con esta conexión"). Null without a measured speed. */
export function estimateWords(totalBytes: number, bytesPerSecond: number | null | undefined, t: T): string | null {
  if (!(bytesPerSecond && bytesPerSecond > 0) || !(totalBytes > 0)) return null;
  const minutes = Math.ceil(totalBytes / bytesPerSecond / 60);
  if (minutes < 1 || totalBytes / bytesPerSecond < 60) return t("media.v_est_under_minute");
  // round to 5 minutes above half an hour: a precise-looking "37 min" would claim more than a moving average knows
  const m = minutes > 30 ? Math.ceil(minutes / 5) * 5 : minutes;
  const h = Math.floor(m / 60), r = m % 60;
  if (h === 0) return t("media.v_est_min", { n: m });
  return r === 0 ? t("media.v_est_h", { h }) : t("media.v_est_hmin", { h, m: r });
}

export interface Advice { needsConfirm: boolean; sizeText: string; estimateText: string | null; count: number }
/** Whether the add should be confirmed first, and the words for the dialog. `count` files with `totalBytes` in all. */
export function advice(o: { totalBytes: number; count: number; bytesPerSecond?: number | null }, t: T): Advice {
  return { needsConfirm: o.totalBytes >= CONFIRM_BYTES, sizeText: sizeWords(o.totalBytes), estimateText: estimateWords(o.totalBytes, o.bytesPerSecond, t), count: o.count };
}

/** Does the browser say the line is mobile data or that the person asked to save data? (Chrome-family only; `false` where the API does not exist: never required.) */
export function onMobileData(nav: any = typeof navigator === "undefined" ? undefined : navigator): boolean {
  try { const c = nav?.connection; return !!c && (c.type === "cellular" || c.saveData === true); } catch { return false; }
}
