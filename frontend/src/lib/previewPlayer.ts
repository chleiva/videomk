// R476 / R477: ONE audio element for every preview of the Voice and Music pickers, so two samples never play at once. A tiny store (no dependency): the rows subscribe and
// draw play / loading / stop / "could not play". The files are static and same-origin (public/previews/): `warm` fetches the few files of an opened list into memory, so they
// play at once and keep playing when the connection drops after the sheet was opened. Nothing here calls the API.
export type PreviewStatus = "idle" | "loading" | "playing" | "error";
export interface PreviewState { src: string | null; status: PreviewStatus }

const IDLE: PreviewState = { src: null, status: "idle" };
let state: PreviewState = IDLE;
let audio: HTMLAudioElement | null = null;
const listeners = new Set<() => void>();
const blobs = new Map<string, string>();     // src -> object URL of the file already fetched
const warming = new Set<string>();
export const WARM_MAX_BYTES = 2_000_000;      // the most that is ever kept in memory (a list is a few files of 25 to 80 kB)
let warmBytes = 0;

const set = (next: PreviewState) => { state = next; listeners.forEach((l) => l()); };
export const subscribe = (l: () => void): (() => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
export const snapshot = (): PreviewState => state;
export const statusOf = (s: PreviewState, src: string | undefined): PreviewStatus => (src && s.src === src ? s.status : "idle");

/** Stops whatever plays. Called when another sample starts, when a list closes and when the sheet goes away. */
export function stop(): void {
  if (audio) { audio.onplaying = audio.onended = audio.onerror = audio.onpause = null; try { audio.pause(); } catch { /* already stopped */ } audio = null; }
  if (state !== IDLE) set(IDLE);
}

export interface PlayDeps { make?: () => HTMLAudioElement }
/** Plays `src` (stopping any other sample); the same `src` again stops it. A file that cannot be loaded or played ends in `error` for that row, never an exception. */
export function toggle(src: string, deps: PlayDeps = {}): void {
  const same = state.src === src && (state.status === "playing" || state.status === "loading");
  stop();
  if (same) return;
  let el: HTMLAudioElement;
  try { el = deps.make ? deps.make() : new Audio(); } catch { set({ src, status: "error" }); return; }
  audio = el;
  set({ src, status: "loading" });
  const mine = () => audio === el;
  el.preload = "auto";
  el.onplaying = () => { if (mine()) set({ src, status: "playing" }); };
  el.onended = () => { if (mine()) { audio = null; set(IDLE); } };
  el.onerror = () => { if (mine()) { audio = null; set({ src, status: "error" }); } };
  el.src = blobs.get(src) ?? src;
  let started: Promise<void> | undefined;
  try { started = el.play() as Promise<void> | undefined; } catch { started = Promise.reject(new Error("play")); }
  started?.catch?.(() => { if (mine()) { audio = null; set({ src, status: "error" }); } });
}

/** Fetches the files of a list that just opened (best effort, never an error on screen): they then start at once and need no connection. Skipped when the person asked the
 * browser to save data, and once the small memory budget is used. */
export function warm(srcs: (string | undefined)[], deps: { fetch?: typeof fetch; saveData?: boolean } = {}): void {
  const get = deps.fetch ?? (typeof fetch === "function" ? fetch : undefined);
  const save = deps.saveData ?? (typeof navigator !== "undefined" && (navigator as unknown as { connection?: { saveData?: boolean } }).connection?.saveData === true);
  if (!get || save || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return;
  for (const src of srcs) {
    if (!src || blobs.has(src) || warming.has(src) || warmBytes >= WARM_MAX_BYTES) continue;
    warming.add(src);
    get(src).then((r) => (r.ok ? r.blob() : null)).then((b) => {
      if (b && b.size > 0 && warmBytes + b.size <= WARM_MAX_BYTES) { warmBytes += b.size; blobs.set(src, URL.createObjectURL(b)); }
    }).catch(() => { /* offline or missing: the row plays from the network when asked, or says it cannot */ }).finally(() => warming.delete(src));
  }
}
export const isWarm = (src: string): boolean => blobs.has(src);
/** Tests only. */
export function resetPreviews(): void { stop(); blobs.clear(); warming.clear(); warmBytes = 0; }
