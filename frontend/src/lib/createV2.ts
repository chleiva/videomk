// Create screen v2, "one chip, one sheet" (R362 Alt A, built in R363; docs/CREATE_UX_R362.md). ONE flag (`createV2`) switches the whole redesign: the summary chip, the Video settings sheet and
// its sections, the tray rules. Pure functions only here (tested in createV2.test.ts); the sheet is components/app/SettingsSheet.tsx.
//
// The flag: OFF in the shipped bundle, ON in dev (`astro dev`), ON for a build with PUBLIC_CREATE_V2=1, and switchable per browser: open the app with `?createV2=1` (off: `?createV2=0`);
// the choice is remembered in localStorage (`vmk_create_v2`). No server involved.
import { chooseLook, ingredientsOf, optionOf, toggleIngredient } from "./looks";
import type { LookChoice, LookContext, LooksCaps } from "./looks";

// ---------------------------------------------------------------- the flag
export const FLAG_KEY = "vmk_create_v2";
export interface FlagInputs { dev: boolean; build: string | undefined; query: string | null; stored: string | null }
/** Query beats the stored choice, which beats the build default (`PUBLIC_CREATE_V2`), which beats dev. Only "1" and "0" mean anything. */
export function resolveFlag({ dev, build, query, stored }: FlagInputs): { on: boolean; remember: "1" | "0" | null } {
  if (query === "1" || query === "0") return { on: query === "1", remember: query };
  if (stored === "1" || stored === "0") return { on: stored === "1", remember: null };
  if (build === "1" || build === "0") return { on: build === "1", remember: null };
  return { on: dev, remember: null };
}
export function createV2On(): boolean {
  try {
    const env = (import.meta as unknown as { env?: Record<string, string | boolean | undefined> }).env ?? {};
    let query: string | null = null, stored: string | null = null;
    if (typeof location !== "undefined") query = new URLSearchParams(location.search).get("createV2");
    try { stored = typeof localStorage !== "undefined" ? localStorage.getItem(FLAG_KEY) : null; } catch { /* private mode */ }
    const r = resolveFlag({ dev: env.DEV === true, build: typeof env.PUBLIC_CREATE_V2 === "string" ? env.PUBLIC_CREATE_V2 : undefined, query, stored });
    if (r.remember) { try { localStorage.setItem(FLAG_KEY, r.remember); } catch { /* the choice lasts for this visit */ } }
    return r.on;
  } catch { return false; }
}

// ---------------------------------------------------------------- engine switches that are not on main yet (the controls show disabled, behind the flag)
/** `music` as a typed request field: not on main (the engine flag is a separate task). While false the Music control is dimmed ("coming soon") and nothing is sent. */
export const MUSIC_FIELD_ON = false;
/** `edit.cutout` / `edit.layout` as typed request fields: main reads them from the request check only and drops `edit` from the body (sf_launcher), so the controls are dimmed and nothing is sent. */
export const EDIT_FIELDS_ON = false;

export type Music = "auto" | "off";
export type Cutout = "off" | "key" | "person";
export interface SettingsExtra { music: Music; cutout: Cutout; split: boolean }
export const DEFAULT_EXTRA: SettingsExtra = { music: "auto", cutout: "off", split: false };

/** The extra request keys. `music: "off"` only when the engine takes it and the person turned it off; `edit` only for a video with a sketchboard, and only what was changed. */
export function extraRequest(x: SettingsExtra, o: { musicOn?: boolean; editOn?: boolean; hasVideo: boolean; sketch: boolean }): { music?: "off"; edit?: { cutout?: Cutout; layout?: "split" } } {
  const out: { music?: "off"; edit?: { cutout?: Cutout; layout?: "split" } } = {};
  if ((o.musicOn ?? MUSIC_FIELD_ON) && x.music === "off") out.music = "off";
  if ((o.editOn ?? EDIT_FIELDS_ON) && o.hasVideo && o.sketch) {
    const edit: { cutout?: Cutout; layout?: "split" } = {};
    if (x.cutout !== "off") edit.cutout = x.cutout;
    if (x.split) edit.layout = "split";
    if (Object.keys(edit).length) out.edit = edit;
  }
  return out;
}

// ---------------------------------------------------------------- the five look tiles: Auto, Real, Sketch, Mix, Cartoon
export type TileId = "auto" | "real" | "sketch" | "mix" | "cartoon";
export interface V2Tile { id: TileId; look: string; label: string; note?: string; state: "ok" | "locked" | "photos" | "deck"; experimental: boolean }
const SERVER_LOOK: Record<TileId, string> = { auto: "auto", real: "real", sketch: "whiteboard", mix: "real", cartoon: "cartoon" };

const hasSketch = (ids: string[] | null | undefined) => !!ids?.includes("sketch");
const hasStock = (ids: string[] | null | undefined) => !!ids?.some((x) => x !== "sketch");
/** Which tile the choice stands on. A mix is the sketchboard with at least one other ingredient, under either server look. */
export function tileOf(choice: LookChoice, caps: LooksCaps): TileId {
  if (choice.look === "auto") return "auto";
  if (choice.look === "cartoon") return "cartoon";
  const ing = ingredientsOf(choice, caps);
  if (ing && hasSketch(ing) && hasStock(ing)) return "mix";
  return choice.look === "whiteboard" ? "sketch" : "real";
}
/** Mix is offered only where the server lists ingredients with a sketchboard that is available and a stock one besides. */
export function mixOffered(caps: LooksCaps): boolean {
  const i = caps.ingredients;
  if (!i) return false;
  const sk = i.options.find((o) => o.id === "sketch");
  return !!sk && sk.available && i.mixAvailable && i.options.some((o) => o.id !== "sketch" && o.available) && i.looks.includes("real");
}
/** The tiles to draw, from `capabilities.looks`: the server's tiles (a look the server does not list is absent) with the UI names, and Mix as its own tile after Sketch. */
export function v2Tiles(caps: LooksCaps, ctx: LookContext, labels: Record<TileId, string>, tileState: (id: string) => V2Tile["state"], experimental: (look: string) => boolean): V2Tile[] {
  const out: V2Tile[] = [];
  for (const id of ["auto", "real", "sketch", "mix", "cartoon"] as TileId[]) {
    if (id === "mix") { if (mixOffered(caps) && optionOf(caps, "real")) out.push({ id, look: "real", label: labels.mix, state: tileState("real"), experimental: false }); continue; }
    const o = optionOf(caps, SERVER_LOOK[id]);
    if (!o || (id !== "auto" && !o.available)) continue;
    out.push({ id, look: o.id, label: labels[id], note: o.note, state: id === "auto" ? "ok" : tileState(o.id), experimental: experimental(o.id) });
  }
  return out;
}
/** The ingredients a Mix starts with: the sketchboard, stock videos and stock photos (the person's own media when attached), each only if the server has it available. */
export function mixStart(caps: LooksCaps, ctx: LookContext): string[] {
  const avail = new Set((caps.ingredients?.options ?? []).filter((o) => o.available).map((o) => o.id));
  return ["stock_video", "stock_photo", "sketch", ...(ctx.photos ? ["own_media"] : [])].filter((id) => avail.has(id));
}
export function chooseTile(choice: LookChoice, id: TileId, caps: LooksCaps, ctx: LookContext): LookChoice {
  const style = choice.sketch_style ? { sketch_style: choice.sketch_style } : {};
  if (id === "mix") return mixOffered(caps) ? { look: "real", cast: "auto", extras: [], ingredients: mixStart(caps, ctx), ...style } : choice;
  if (tileOf(choice, caps) === id) return choice;
  const next = chooseLook(choice, SERVER_LOOK[id], caps, ctx);
  if (next !== choice) return id === "sketch" ? { ...next, ...style } : next;
  if (choice.look === SERVER_LOOK[id]) return { look: choice.look, cast: "auto", extras: [], ...style };   // on that server look but showing as Mix: back to the plain look
  return choice;
}
/** Ticking an ingredient and keeping the look in step: the sketchboard alone is Sketch, the sketchboard with another one is Mix (look "real"), no sketchboard is Real. */
export function tickIngredient(choice: LookChoice, id: string, caps: LooksCaps, ctx: LookContext): LookChoice {
  const t = toggleIngredient(choice, id, caps, ctx);
  if (t === choice) return choice;
  const ing = t.ingredients ?? [];
  return { ...t, look: hasSketch(ing) && !hasStock(ing) ? "whiteboard" : "real" };
}
/** Is a tick refused only because it is the last one? (the sheet then says "Keep at least one ingredient") */
export function isLastIngredient(choice: LookChoice, id: string, caps: LooksCaps): boolean {
  const now = ingredientsOf(choice, caps);
  return !!now && now.length === 1 && now[0] === id;
}
/** Ingredient chips show for Real, Sketch and Mix (hidden under Auto and Cartoon, and when the server lists none). */
export const showsIngredients = (choice: LookChoice, caps: LooksCaps): boolean => !!caps.ingredients && ingredientsOf(choice, caps) !== null;
export const showsSketchStyleV2 = (choice: LookChoice, caps: LooksCaps): boolean => !!caps.sketchStyles && (choice.look === "whiteboard" || hasSketch(ingredientsOf(choice, caps)));
/** The cut-out and split rows: a video is attached and the sketchboard is in the video. */
export const showsCutout = (hasVideo: boolean, choice: LookChoice, caps: LooksCaps | undefined): boolean => hasVideo && !!caps && showsSketchStyleV2(choice, caps);

// ---------------------------------------------------------------- the summary chip
/** The short name of a platform: "Shorts · Reels · TikTok" is "Shorts"; never cut mid-word. */
export const shortName = (label: string): string => (label.split(/\s*[·•|,/]\s*/)[0] || label).trim();
export interface ChipInput { format: string; length: string; look: string | null; style: string | null; changed: number }
/** `{format} . {length} . {look and style if not Auto} . N changed`. Auto look says nothing. */
export function chipParts(i: ChipInput, changedLabel: (n: number) => string): string[] {
  return [shortName(i.format), i.length, ...(i.look ? [i.style ? `${i.look} ${i.style}` : i.look] : []), ...(i.changed > 0 ? [changedLabel(i.changed)] : [])];
}
export const chipText = (parts: string[]): string => parts.join(" · ");
export interface ChangedInput { captions: boolean; coldOpen: boolean; language: string; watermarkChanged: boolean; fourK: boolean; soundOff: boolean; music: Music; cutout: Cutout; split: boolean; qualityChanged?: boolean; colorsChanged?: boolean }
/** Extras that are not at their defaults, so nothing is hidden silently ("2 changed"). */
export function changedCount(i: ChangedInput): number {
  return [!i.captions, i.coldOpen, i.language !== "auto", i.watermarkChanged, i.fourK || !!i.qualityChanged, !!i.colorsChanged, i.soundOff, i.music === "off", i.cutout !== "off", i.split].filter(Boolean).length;
}

// ---------------------------------------------------------------- the keyboard
/** The visual viewport is clearly shorter than the layout viewport: the on-screen keyboard is open (the tray then collapses to one row). */
export function keyboardOpen(layoutHeight: number, visualHeight: number): boolean {
  return layoutHeight > 0 && visualHeight > 0 && layoutHeight - visualHeight > Math.max(120, layoutHeight * 0.15);
}

/** "N duplicates skipped": the quiet line under the tray (none for zero). */
export const duplicatesLine = (n: number, t: (k: string, p?: Record<string, string | number>) => string): string | null => (n > 0 ? t("cx2.dupes", { n }) : null);
