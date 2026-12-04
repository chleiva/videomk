// R485 (docs/BACKGROUND_PICKER_R485.md): the Background choice beside the characters: Automatic (nothing is sent: today's video), one of the server's backdrops (a small
// picture per frame shape) or the creator's own picture (from this device, through the Create upload road, or from My media). Everything drawn comes from
// `capabilities.looks.backdrop`; a server that says nothing leaves Create exactly as it was. Pure functions (tested in backdrop.test.ts); the one upload helper takes its
// network as an argument.
import { safeImage } from "./looks";
import { UploadQueue } from "./upload";
import type { QueueDeps } from "./upload";

export interface BackdropOption { id: string; label: string; thumbnails: Record<string, string> }
export interface StageShape { ground: number; figure: [number, number]; board: [number, number, number, number] }
export interface BackdropCaps {
  title?: string; note?: string; auto: { label?: string; note?: string };
  options: BackdropOption[];
  custom: { label?: string; note?: string; minShortSide: number; softShortSide: number; safe: number } | null;   // null: "My own picture" is not offered here
  stage: Record<string, StageShape>;
}
export type BackdropSource = "upload" | "library";
/** The creator's own picture once it has an id on the server. `url` is only for the preview on this device (an object URL or the library thumbnail). */
export interface OwnPicture { media: string; from: BackdropSource; url: string; w: number; h: number }
export interface BackdropChoice { id: string; own?: OwnPicture }
export const AUTO_BACKDROP: BackdropChoice = { id: "auto" };
export const CUSTOM = "custom";

const str = (v: unknown, max = 160): string | undefined => { const s = typeof v === "string" ? v.trim() : ""; return s ? s.slice(0, max) : undefined; };
const share = (v: unknown, fallback: number): number => { const n = Number(v); return Number.isFinite(n) && n > 0 && n <= 1 ? n : fallback; };
const num = (v: unknown, fallback: number): number => { const n = Number(v); return Number.isFinite(n) && n > 0 ? Math.floor(n) : fallback; };

/** `capabilities.looks` -> the Background choice, or undefined when the server does not offer it (then no control is drawn and nothing is sent). */
export function parseBackdrop(looks: unknown): BackdropCaps | undefined {
  const raw = (looks as any)?.backdrop;
  if (!raw || typeof raw !== "object" || raw.available !== true || !Array.isArray(raw.options)) return undefined;
  const seen = new Set<string>();
  const options: BackdropOption[] = raw.options.flatMap((o: any): BackdropOption[] => {
    const id = str(o?.id, 40), label = str(o?.label, 40);
    if (!id || !label || id === "auto" || id === CUSTOM || !/^[a-z0-9_]+$/.test(id) || seen.has(id)) return [];
    seen.add(id);
    const thumbnails: Record<string, string> = {};
    if (o.thumbnails && typeof o.thumbnails === "object") for (const [k, v] of Object.entries(o.thumbnails)) { const u = safeImage(v); if (u) thumbnails[k] = u; }
    return [{ id, label, thumbnails }];
  }).slice(0, 8);
  const c = raw.custom;
  const custom = c && typeof c === "object" && c.available === true
    ? { label: str(c.label, 40), note: str(c.note), minShortSide: num(c.min_short_side, 360), softShortSide: num(c.soft_short_side, 720), safe: share(c.safe, 0.88) } : null;
  if (!options.length && !custom) return undefined;
  const stage: Record<string, StageShape> = {};
  if (raw.stage && typeof raw.stage === "object") for (const [k, v] of Object.entries(raw.stage as Record<string, any>)) {
    const b = Array.isArray(v?.board) ? v.board.map(Number) : [], f = Array.isArray(v?.figure) ? v.figure.map(Number) : [];
    if (b.length === 4 && f.length === 2 && [...b, ...f, Number(v.ground)].every((n) => Number.isFinite(n) && n >= 0 && n <= 1)) stage[k] = { ground: Number(v.ground), figure: [f[0], f[1]], board: [b[0], b[1], b[2], b[3]] };
  }
  return { title: str(raw.title, 40), note: str(raw.note), auto: { label: str(raw.auto?.label, 40), note: str(raw.auto?.note) }, options, custom, stage };
}

/** Keeps a choice inside what the server offers now. An own picture needs its id; without one the choice is Automatic. */
export function normalizeBackdrop(choice: BackdropChoice | null | undefined, caps: BackdropCaps | undefined): BackdropChoice {
  if (!caps || !choice || choice.id === "auto") return AUTO_BACKDROP;
  if (choice.id === CUSTOM) return caps.custom && choice.own && /^[0-9a-f]{16}$/.test(choice.own.media) ? { id: CUSTOM, own: choice.own } : AUTO_BACKDROP;
  return caps.options.some((o) => o.id === choice.id) ? { id: choice.id } : AUTO_BACKDROP;
}

/** The key for `generate`, for `options` of `brief` and for the price check: nothing at all on Automatic. */
export function backdropRequest(choice: BackdropChoice | null | undefined, caps: BackdropCaps | undefined): { backdrop?: string | { id: "custom"; media: string; from: BackdropSource } } {
  const c = normalizeBackdrop(choice, caps);
  if (c.id === "auto") return {};
  return c.id === CUSTOM && c.own ? { backdrop: { id: "custom", media: c.own.media, from: c.own.from } } : { backdrop: c.id };
}
/** What makes two requests differ for the price check (an own picture counts as one attached picture). */
export const backdropKey = (choice: BackdropChoice | null | undefined, caps: BackdropCaps | undefined): string => JSON.stringify(backdropRequest(choice, caps).backdrop ?? "");

/** The small picture of a backdrop for the video's frame shape (its own shape first; then any, so a tile is never empty). */
export function thumbnailFor(o: BackdropOption, aspect: string): string | undefined {
  return o.thumbnails[aspect] ?? o.thumbnails["16:9"] ?? Object.values(o.thumbnails)[0];
}
export function labelOf(choice: BackdropChoice, caps: BackdropCaps, own: { auto: string; custom: string }): string {
  if (choice.id === CUSTOM) return caps.custom?.label ?? own.custom;
  return caps.options.find((o) => o.id === choice.id)?.label ?? caps.auto.label ?? own.auto;
}

export type SizeVerdict = "ok" | "soft" | "too_small";
/** The server's own numbers (common/stage_background.size_verdict): under `minShortSide` the picture is refused with a message, under `softShortSide` it is used and may look soft. */
export function sizeVerdict(w: number, h: number, caps: BackdropCaps): SizeVerdict {
  const short = Math.min(Math.floor(w), Math.floor(h)), c = caps.custom;
  if (!c || !Number.isFinite(short) || short < c.minShortSide) return "too_small";
  return short < c.softShortSide ? "soft" : "ok";
}

/** What the look does with a background: behind the characters, softly behind text scenes, or nothing (the whiteboard draws on its own paper). */
export type Shown = "stage" | "text" | "none" | "either";
export function shownFor(look: string): Shown { return look === "cartoon" ? "stage" : look === "whiteboard" ? "none" : look === "real" ? "text" : "either"; }

// ---------------------------------------------------------------- the preview (how it will look behind the character, before the video is made)
export const ASPECT_RATIO: Record<string, number> = { "16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1, "4:5": 4 / 5 };
const VISIBLE = 0.893;   // the middle share of the composed picture that is on screen at the first frame (the stage draws it a little larger than the frame)
export interface Box { left: number; top: number; width: number; height: number }   // percentages of the preview box
export interface PreviewLayout { ratio: number; picture: Box | null; board: Box | null; figure: { left: number; bottom: number; height: number } | null }
/** Where things sit in the preview, in percent of the frame. `own`: the creator's picture is placed WHOLE (its own shape, never stretched, never cut) as the server fits it:
 *  as large as the always-visible middle allows, centred, over a blurred copy of itself. The board and the figure come from the server's stage geometry of this shape. */
export function previewLayout(aspect: string, caps: BackdropCaps, own?: { w: number; h: number } | null): PreviewLayout {
  const ratio = ASPECT_RATIO[aspect] ?? ASPECT_RATIO["16:9"], st = caps.stage[aspect];
  let picture: Box | null = null;
  if (own && own.w > 0 && own.h > 0) {
    const fill = Math.min(1, (caps.custom?.safe ?? 0.88) / VISIBLE), pr = own.w / own.h;
    const width = pr >= ratio ? fill : fill * pr / ratio, height = pr >= ratio ? fill * ratio / pr : fill;
    picture = { left: (1 - width) * 50, top: (1 - height) * 50, width: width * 100, height: height * 100 };
  }
  const board = st ? { left: st.board[0] * 100, top: st.board[1] * 100, width: (st.board[2] - st.board[0]) * 100, height: (st.board[3] - st.board[1]) * 100 } : null;
  const figure = st ? { left: st.figure[0] * 100, bottom: (1 - st.ground) * 100, height: st.figure[1] * 100 } : null;
  return { ratio, picture, board, figure };
}

// ---------------------------------------------------------------- remembered on this device (a backdrop only: a picture's id belongs to one upload)
const KEY = "vmk_backdrop";
export function loadBackdrop(): BackdropChoice | null {
  try { const v = localStorage.getItem(KEY); return v && /^[a-z0-9_]{1,40}$/.test(v) && v !== CUSTOM ? { id: v } : null; } catch { return null; }
}
export function saveBackdrop(c: BackdropChoice): void {
  try { if (c.id === CUSTOM) return; if (c.id === "auto") localStorage.removeItem(KEY); else localStorage.setItem(KEY, c.id); } catch { /* private mode: the choice lasts for this visit */ }
}

// ---------------------------------------------------------------- the creator's own picture from this device
export type OwnResult = { ok: true; own: OwnPicture; soft: boolean } | { ok: false; reason: "too_small" | "unsupported" | "failed" };
export interface OwnDeps { measure(file: File): Promise<{ w: number; h: number } | null>; queue: QueueDeps; objectUrl(file: File): string }
/** One picture through the Create upload road (the same queue, preparation and limits as every attached photo: upright, at most 2048 px, JPEG, no metadata). Checked for size
 *  BEFORE anything is uploaded, so a picture that is too small costs nothing and gets its message at once. */
export async function addOwnPicture(file: File, caps: BackdropCaps, deps: OwnDeps): Promise<OwnResult> {
  const size = await deps.measure(file).catch(() => null);
  if (!size) return { ok: false, reason: "unsupported" };
  const verdict = sizeVerdict(size.w, size.h, caps);
  if (verdict === "too_small") return { ok: false, reason: "too_small" };
  const q = new UploadQueue({ ...deps.queue, concurrency: 1 });
  const done = new Promise<OwnResult>((resolve) => {
    const check = () => {
      const it = q.snapshot().items[0];
      if (!it) return;
      if ((it.state === "done" || it.state === "duplicate") && it.id) resolve({ ok: true, own: { media: it.id, from: "upload", url: deps.objectUrl(file), w: size.w, h: size.h }, soft: verdict === "soft" });
      else if (it.state === "unsupported") resolve({ ok: false, reason: "unsupported" });
      else if (it.state === "failed" || it.state === "no_space" || it.state === "cancelled") resolve({ ok: false, reason: "failed" });
    };
    q.subscribe(check);
  });
  q.add([file]);
  return done;
}
/** A picture chosen in My media (the existing picker): a photo only. */
export function ownFromLibrary(p: { id: string; kind?: string; thumb_url: string; w: number; h: number }, caps: BackdropCaps): OwnResult {
  if (p.kind === "video" || !/^[0-9a-f]{16}$/.test(p.id)) return { ok: false, reason: "unsupported" };
  const verdict = sizeVerdict(p.w, p.h, caps);
  if (verdict === "too_small") return { ok: false, reason: "too_small" };
  return { ok: true, own: { media: p.id, from: "library", url: p.thumb_url, w: p.w, h: p.h }, soft: verdict === "soft" };
}
