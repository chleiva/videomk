// The video look: one chosen, enforced look per video (docs/CREATE_API.md "Video look (chosen and enforced)"). Auto, Real, Whiteboard, Cartoon; Cartoon has a cast
// of 1 to 3 characters (2 or 3 = a conversation) and may have the hand-drawn board. Everything shown comes from `capabilities.looks`: the tiles, the previews, the cast.
// Pure functions (tested in looks.test.ts). Decoding is lenient: a server that sends less, or nothing, leaves the app exactly as it was before the picker.

import { parseRefundCaps } from "./experimentalRefund";
import type { RefundCaps } from "./experimentalRefund";

export interface LookExtra { id: string; label: string; note?: string; available: boolean }
export interface LookOption {
  id: string; label: string; note?: string; preview?: string;
  available: boolean; allowed: boolean; requires_plan: string | null;
  with_photos: boolean; with_deck: boolean; min_seconds: number;
  aspects: string[] | null; best_aspects: string[] | null;   // null: the server did not say (then every shape is fine)
  cast: boolean; extras: LookExtra[];
  honours: string[] | null;   // R197: the Options sections this look can show ("colors", "background"); null: the server did not say (an older one): Colors is shown, as before
}
export interface CastMember { id: string; name: string; role?: string; kind?: "person" | "animal"; topic?: string; thumbnail?: string }
export interface CastCaps {
  min: number; max: number;
  auto: { label?: string; note?: string };
  conversation: { from: number; min_seconds: number; note?: string } | null;
  members: CastMember[];
}
/** `withMedia` (R246, `capabilities.looks_with_media`): a chosen look is kept with the person's photos and videos attached; the picker then never dims, resets or relabels a look because of them. */
export interface LooksCaps { default: string; options: LookOption[]; cast: CastCaps | null; withMedia: boolean; ingredients?: IngredientCaps; sketchStyles?: SketchStyleCaps; sets?: SetOption[] }

// R538 (docs/ANIMATION_SETS_BUILD_R538.md): the two animation sets of the cartoon look, `capabilities.looks.sets` (only while the server's knob `animation_sets_on` is on). The picker shows
// Presenters as its own tile next to Cartoon (a tile of ours, id "presenters", that the server knows as `look: cartoon` + `cast_set: presenters`); each set has its own characters and
// its own Background list. A server without `sets` leaves the picker exactly as it was.
export type SetId = "cartoon" | "presenters";
export interface SetOption { id: SetId; label: string; note?: string; castTitle?: string; cast: string[]; available: boolean }
export const PRESENTERS = "presenters";
/** The look the server knows: our Presenters tile is the cartoon look. */
export const serverLook = (id: string): string => (id === PRESENTERS ? "cartoon" : id);

// R359 (docs/MIX_LOOK_R359.md "Contract for the UI"): the second step of Real and Whiteboard: the ingredients (several = a mix) and the sketch style. TEMPORARY plain list: the one-sheet Create design replaces it.
export interface IngredientOption { id: string; label: string; note?: string; available: boolean; lockedWithMedia: boolean }
export interface IngredientCaps { looks: string[]; title?: string; defaults: Record<string, string[]>; options: IngredientOption[]; mixAvailable: boolean; mixNote?: string }
export interface SketchStyleCaps { default: string; title?: string; options: { id: string; label: string; note?: string }[] }

/** What the person chose. `cast` and `extras` only mean something for a look that lists them. */
export interface LookChoice { look: string; cast: "auto" | string[]; extras: string[]; ingredients?: string[]; sketch_style?: string }
export const AUTO: LookChoice = { look: "auto", cast: "auto", extras: [] };

const str = (v: unknown, max = 160): string | undefined => { const s = typeof v === "string" ? v.trim() : ""; return s ? s.slice(0, max) : undefined; };
const ids = (v: unknown): string[] | null => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : null);
/** A picture from the server is drawn only when it is an image data URI or an https link (never script, never another scheme). */
export function safeImage(v: unknown): string | undefined {
  return typeof v === "string" && (/^data:image\/(jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(v) || /^https:\/\/[^\s"'<>]+$/.test(v)) ? v : undefined;
}

/** `capabilities.looks` -> the picker's data, or undefined when the server has no chosen looks yet (then today's behaviour stays). */
export function parseLooks(raw: unknown, topLevelFlag = false): LooksCaps | undefined {
  const look = (raw as any)?.look;
  if (!look || typeof look !== "object" || !Array.isArray(look.options)) return undefined;
  const seen = new Set<string>();
  const options: LookOption[] = look.options.flatMap((o: any): LookOption[] => {
    const id = str(o?.id, 40), label = str(o?.label, 40);
    if (!id || !label || seen.has(id)) return [];
    seen.add(id);
    const extras: LookExtra[] = (Array.isArray(o.extras) ? o.extras : []).flatMap((e: any): LookExtra[] => {
      const eid = str(e?.id, 40), el = str(e?.label, 60);
      return eid && el ? [{ id: eid, label: el, note: str(e?.note), available: e?.available !== false }] : [];
    });
    const min = Number(o.min_seconds);
    return [{
      id, label, note: str(o.note), preview: safeImage(o.preview),
      available: o.available !== false, allowed: o.allowed !== false, requires_plan: str(o.requires_plan, 40) ?? null,
      with_photos: o.with_photos !== false, with_deck: o.with_deck !== false, min_seconds: Number.isFinite(min) && min > 0 ? min : 0,
      aspects: ids(o.aspects), best_aspects: ids(o.best_aspects), cast: o.cast === true, extras, honours: ids(o.honours),
    }];
  }).slice(0, 4);   // at most four tiles
  if (!options.some((o) => o.id === "auto") || options.length < 2) return undefined;   // nothing to choose between
  const withMedia = topLevelFlag || (raw as any)?.looks_with_media === true || look.looks_with_media === true;
  const sets = parseSets((raw as any)?.sets);
  const cartoon = options.find((o) => o.id === "cartoon");
  if (sets && cartoon) {   // R538: Cartoon takes its set's name and line; Presenters is a tile of its own right after it (the same look on the server)
    const c = sets.find((s) => s.id === "cartoon"), p = sets.find((s) => s.id === PRESENTERS);
    if (c) Object.assign(cartoon, { label: c.label, note: c.note ?? cartoon.note });
    if (p && p.available) options.splice(options.indexOf(cartoon) + 1, 0, { ...cartoon, id: PRESENTERS, label: p.label, note: p.note, preview: undefined, extras: cartoon.extras.map((e) => ({ ...e })) });
  }
  return { default: options.some((o) => o.id === look.default) ? look.default : "auto", options, cast: parseCast((raw as any)?.cast), withMedia, ...parseSketch(raw), ...(sets && cartoon ? { sets } : {}) };
}

function parseSets(raw: any): SetOption[] | undefined {
  if (!raw || typeof raw !== "object" || raw.available === false || !Array.isArray(raw.options)) return undefined;
  const out: SetOption[] = raw.options.flatMap((o: any): SetOption[] => {
    const id = o?.id === "cartoon" || o?.id === PRESENTERS ? (o.id as SetId) : null, label = str(o?.label, 40);
    return id && label ? [{ id, label, note: str(o.note), castTitle: str(o.cast_title, 40), cast: ids(o.cast) ?? [], available: o.available !== false }] : [];
  });
  return out.some((s) => s.id === "cartoon") ? out : undefined;
}

/** The set a choice stands on, or null (another look, or a server without sets). */
export function setOf(choice: Pick<LookChoice, "look">, caps: LooksCaps | undefined): SetId | null {
  if (!caps?.sets) return null;
  return choice.look === PRESENTERS ? PRESENTERS : choice.look === "cartoon" ? "cartoon" : null;
}
/** The characters a set may pick, in the set's order (Cartoon: the animals first); null: every member (no sets). */
export function setCast(choice: Pick<LookChoice, "look">, caps: LooksCaps | undefined): string[] | null {
  const s = setOf(choice, caps);
  return s ? caps!.sets!.find((x) => x.id === s)?.cast ?? [] : null;
}

function parseSketch(raw: any): { ingredients?: IngredientCaps; sketchStyles?: SketchStyleCaps } {
  const out: { ingredients?: IngredientCaps; sketchStyles?: SketchStyleCaps } = {};
  const i = raw?.ingredients;
  if (i && typeof i === "object" && Array.isArray(i.options)) {
    const options = i.options.flatMap((o: any): IngredientOption[] => { const id = str(o?.id, 40), label = str(o?.label, 60); return id && label ? [{ id, label, note: str(o.note), available: o.available !== false, lockedWithMedia: o.locked_with_media === true }] : []; });
    const defaults: Record<string, string[]> = {};
    if (i.defaults && typeof i.defaults === "object") for (const [k, v] of Object.entries(i.defaults)) defaults[k] = ids(v) ?? [];
    if (options.length) out.ingredients = { looks: ids(i.looks) ?? ["real", "whiteboard"], title: str(i.title, 60), defaults, options, mixAvailable: i.mix?.available !== false, mixNote: str(i.mix?.note) };
  }
  const s = raw?.sketch_style;
  if (s && typeof s === "object" && Array.isArray(s.options)) {
    const options = s.options.flatMap((o: any) => { const id = str(o?.id, 20), label = str(o?.label, 40); return id && label ? [{ id, label, note: str(o.note) }] : []; });
    if (options.length) out.sketchStyles = { default: str(s.default, 20) ?? "paper", title: str(s.title, 60), options };
  }
  return out;
}

/** The ingredients ticked now: the person's, else the look's defaults. Only Real and Whiteboard have them. */
export function ingredientsOf(choice: LookChoice, caps: LooksCaps): string[] | null {
  const c = caps.ingredients;
  if (!c || !c.looks.includes(choice.look)) return null;
  return choice.ingredients ?? c.defaults[choice.look] ?? [];
}
/** Ticking an ingredient. The last one cannot be turned off; the person's own media is locked on while media is attached (`ctx.photos`). Sketch alone is Whiteboard, anything with a stock one Real or a mix (the server decides). */
export function toggleIngredient(choice: LookChoice, id: string, caps: LooksCaps, ctx: LookContext = { photos: false, deck: false }): LookChoice {
  const now = ingredientsOf(choice, caps), opt = caps.ingredients?.options.find((o) => o.id === id);
  if (!now || !opt || !opt.available || (opt.lockedWithMedia && ctx.photos)) return choice;
  const next = now.includes(id) ? now.filter((x) => x !== id) : [...now, id];
  return next.length ? { ...choice, ingredients: next } : choice;
}
export function chooseSketchStyle(choice: LookChoice, id: string, caps: LooksCaps): LookChoice {
  return caps.sketchStyles?.options.some((o) => o.id === id) ? { ...choice, sketch_style: id } : choice;
}
export const showsSketchStyle = (choice: LookChoice, caps: LooksCaps): boolean => choice.look === "whiteboard" || !!ingredientsOf(choice, caps)?.includes("sketch");

function parseCast(raw: any): CastCaps | null {
  if (!raw || typeof raw !== "object" || raw.available === false || !Array.isArray(raw.members)) return null;
  const seen = new Set<string>();
  const members: CastMember[] = raw.members.flatMap((m: any): CastMember[] => {
    const id = str(m?.id, 40), name = str(m?.name, 40);
    if (!id || !name || id === "auto" || seen.has(id)) return [];
    seen.add(id);
    return [{ id, name, role: str(m.role, 60), kind: m.kind === "person" || m.kind === "animal" ? m.kind : undefined, topic: str(m.topic, 60), thumbnail: safeImage(m.thumbnail) }];
  });
  if (!members.length) return null;
  const max = Math.max(1, Math.min(members.length, Number.isFinite(Number(raw.max)) && Number(raw.max) >= 1 ? Math.floor(Number(raw.max)) : 3));
  const c = raw.conversation, from = Number(c?.from), cmin = Number(c?.min_seconds);
  return {
    min: 1, max,
    auto: { label: str(raw.auto?.label, 40), note: str(raw.auto?.note) },
    conversation: c && typeof c === "object" ? { from: Number.isFinite(from) && from >= 2 ? Math.floor(from) : 2, min_seconds: Number.isFinite(cmin) && cmin > 0 ? cmin : 0, note: str(c.note) } : null,
    members,
  };
}

export const optionOf = (caps: LooksCaps | undefined, id: string): LookOption | undefined => caps?.options.find((o) => o.id === id);
/** People first, then animals, each in the server's order (the picker groups them). R538: with a set, only the set's characters, in the set's order (one group). */
export function castGroups(cast: CastCaps | null, only: string[] | null = null): CastMember[][] {
  if (!cast) return [];
  if (only) { const g = only.flatMap((id) => cast.members.find((m) => m.id === id) ?? []); return g.length ? [g] : []; }
  const people = cast.members.filter((m) => m.kind !== "animal"), animals = cast.members.filter((m) => m.kind === "animal");
  return [people, animals].filter((g) => g.length);
}

// ---------------------------------------------------------------- R275: the looks that carry the small "Experimental" tag (docs/EXPERIMENTAL_FEATURES_2026-11-30.md)
/** `capabilities.experimental`: the looks the owner has not signed off yet, the server's word for the tag and one calm line per look. Label only: it never changes what is sent or what it costs. */
export interface ExperimentalCaps { looks: string[]; label?: string; notes: Record<string, string>; refund?: RefundCaps; cutouts?: string[] }   // R364: `cutouts` = the person cut-out modes (key, person) that carry the tag   // R277: `refund` is present only while the server offers the one-time refund
/** What this page uses while the server says nothing (an older server, or capabilities not loaded): cartoon. A server that sends an empty list means no tag at all. */
export const BUNDLED_EXPERIMENTAL: ExperimentalCaps = { looks: ["cartoon"], notes: {} };
/** Undefined when the field is missing or not readable (the caller then uses the bundled list); an empty `looks` list is a real answer: nothing is experimental. */
export function parseExperimental(raw: unknown): ExperimentalCaps | undefined {
  const r = raw as any;
  if (!r || typeof r !== "object" || !Array.isArray(r.looks)) return undefined;
  const looks = [...new Set((r.looks as unknown[]).flatMap((x) => { const v = str(x, 40); return v && !/\s/.test(v) ? [v] : []; }))];
  const notes: Record<string, string> = {};
  if (r.notes && typeof r.notes === "object") for (const [k, v] of Object.entries(r.notes)) { const n = str(v, 120); if (n && looks.includes(k)) notes[k] = n; }
  const refund = parseRefundCaps(r.refund);
  const cutouts = Array.isArray(r.cutouts) ? [...new Set((r.cutouts as unknown[]).flatMap((x) => (x === "key" || x === "person" ? [x] : [])))] : undefined;
  return { looks, ...(cutouts ? { cutouts } : {}), ...(str(r.label, 32) ? { label: str(r.label, 32) } : {}), notes, ...(refund ? { refund } : {}) };
}
export const isExperimental = (look: string | null | undefined, x: ExperimentalCaps | undefined = BUNDLED_EXPERIMENTAL): boolean => !!look && x.looks.includes(look);
/** R364: does this person cut-out mode carry the Experimental tag? The server's `experimental.cutouts`; a server that says nothing about it: Person only (the server's own default). */
export const isCutoutExperimental = (id: string, x: ExperimentalCaps | undefined): boolean => (x?.cutouts ?? ["person"]).includes(id);
/** The tag's word: the server's, else ours (`own`, from the page's catalog). */
export const experimentalLabel = (x: ExperimentalCaps | undefined, own: string): string => x?.label ?? own;
/** The one calm line while an experimental look is chosen: the server's, else ours with the look's name. Null for any other look. */
/**
 * Owner decision 4 Dec 2026 (R511): the look tiles carry NO "Experimental" chip (Cartoon, Mix) and no "Cartoon is experimental. Results can vary." or "Mix is experimental: ..."
 * line under them, on every picker of Create. Only the visible words go: the server's list still drives the refund of R277/R412 ("Get my credits back" in Info), the tag in a
 * finished video's Details, templates and the cut-out / polish / soften tags. Set true to bring the look chips back.
 */
export const LOOK_TAGS_SHOWN = false;

export function experimentalLine(look: string, lookName: string, x: ExperimentalCaps | undefined, own: (name: string) => string): string | null {
  const e = x ?? BUNDLED_EXPERIMENTAL;
  return isExperimental(look, e) ? e.notes[look] ?? own(lookName) : null;
}

// ---------------------------------------------------------------- what the picker offers
export interface LookContext { photos: boolean; deck: boolean }
/** The look gate of the old server (media attached restricts the looks): off as soon as the server says `looks_with_media`; then attaching or removing media never touches the look (spec 3 and 7: items 36 to 38). */
const photosGate = (caps: LooksCaps | undefined, ctx: LookContext): boolean => ctx.photos && !caps?.withMedia;
export type TileState = "ok" | "locked" | "photos" | "deck";   // locked: the plan; photos / deck: not made from what is attached
export interface Tile { option: LookOption; state: TileState }
/** The tiles to draw, in the server's order. Only a look this stage does not have is hidden. One the plan does not allow, or that is not made from the attached
 *  photos or deck, STAYS in its place, dimmed, with the reason where its note was: the grid never changes shape. Auto can always be chosen. */
export function tiles(caps: LooksCaps, ctx: LookContext): Tile[] {
  return caps.options.filter((o) => o.id === "auto" || o.available).map((o) => ({
    option: o,
    state: o.id === "auto" ? "ok" : photosGate(caps, ctx) && !o.with_photos ? "photos" : ctx.deck && !o.with_deck ? "deck" : o.allowed ? "ok" : "locked",
  }));
}

/** Keeps a choice inside what the server lists right now. `reset` says why a chosen look fell back to Auto (photos or a deck were attached afterwards). */
export function normalizeChoice(choice: LookChoice | null | undefined, caps: LooksCaps | undefined, ctx: LookContext = { photos: false, deck: false }): { choice: LookChoice; reset: "photos" | "deck" | null } {
  let look = choice?.look ?? "auto";
  if (caps && choice) {   // R538: Presenters is the cartoon look on a server without sets; a saved cartoon whose first character is a presenter (an older draft) stands on the Presenters tile
    const presenters = caps.sets?.find((s) => s.id === PRESENTERS)?.cast ?? [];
    if (look === PRESENTERS && !caps.sets) look = "cartoon";
    else if (look === "cartoon" && caps.sets && Array.isArray(choice.cast) && presenters.includes(choice.cast[0]) && optionOf(caps, PRESENTERS)) look = PRESENTERS;
  }
  const o = caps && choice ? optionOf(caps, look) : undefined;
  if (!caps || !choice || !o || o.id === "auto") return { choice: AUTO, reset: null };
  if (!o.available || !o.allowed) return { choice: AUTO, reset: null };
  if (photosGate(caps, ctx) && !o.with_photos) return { choice: AUTO, reset: "photos" };
  if (ctx.deck && !o.with_deck) return { choice: AUTO, reset: "deck" };
  let cast: LookChoice["cast"] = "auto";
  if (o.cast && caps.cast && Array.isArray(choice.cast)) {
    const only = setCast({ look: o.id }, caps);   // R538: a set keeps only its own characters
    const known = [...new Set(choice.cast)].filter((id) => caps.cast!.members.some((m) => m.id === id) && (!only || only.includes(id))).slice(0, caps.cast.max);
    if (known.length) cast = known;
  }
  const extras = [...new Set(Array.isArray(choice.extras) ? choice.extras : [])].filter((id) => o.extras.some((e) => e.id === id && e.available));
  const ing = caps.ingredients && caps.ingredients.looks.includes(o.id) && Array.isArray(choice.ingredients)
    ? [...new Set(choice.ingredients)].filter((id) => caps.ingredients!.options.some((x) => x.id === id && x.available)) : [];
  const style = choice.sketch_style && caps.sketchStyles?.options.some((x) => x.id === choice.sketch_style) ? choice.sketch_style : undefined;
  return { choice: { look: o.id, cast, extras, ...(ing.length ? { ingredients: ing } : {}), ...(style ? { sketch_style: style } : {}) }, reset: null };
}

/** Choosing a tile. Returns the same choice when the tile cannot be chosen (locked, hidden). Cast and extras start again at their defaults for another look. */
export function chooseLook(choice: LookChoice, id: string, caps: LooksCaps, ctx: LookContext = { photos: false, deck: false }): LookChoice {
  if (choice.look === id) return choice;
  const t = tiles(caps, ctx).find((x) => x.option.id === id);
  return t && t.state === "ok" ? { look: id, cast: "auto", extras: [] } : choice;
}

/** Ticking a face: "auto" clears the picks; a face is added up to `max` (a fourth is ignored) or removed; none left means Auto again. */
export function toggleCast(choice: LookChoice, id: string, caps: LooksCaps): LookChoice {
  const cast = caps.cast;
  if (!cast || !optionOf(caps, choice.look)?.cast) return choice;
  if (id === "auto") return { ...choice, cast: "auto" };
  if (!cast.members.some((m) => m.id === id)) return choice;
  const only = setCast(choice, caps);
  if (only && !only.includes(id)) return choice;   // R538: characters are picked from one set
  const now = Array.isArray(choice.cast) ? choice.cast : [];
  if (now.includes(id)) { const rest = now.filter((x) => x !== id); return { ...choice, cast: rest.length ? rest : "auto" }; }
  return now.length >= cast.max ? choice : { ...choice, cast: [...now, id] };
}
export const castCount = (c: LookChoice): number => (Array.isArray(c.cast) ? c.cast.length : 0);
export const castFull = (c: LookChoice, caps: LooksCaps): boolean => !!caps.cast && castCount(c) >= caps.cast.max;
export const isConversation = (c: LookChoice, caps: LooksCaps): boolean => !!caps.cast?.conversation && castCount(c) >= caps.cast.conversation.from;

export function toggleExtra(choice: LookChoice, id: string, caps: LooksCaps): LookChoice {
  if (!optionOf(caps, choice.look)?.extras.some((e) => e.id === id && e.available)) return choice;
  return { ...choice, extras: choice.extras.includes(id) ? choice.extras.filter((x) => x !== id) : [...choice.extras, id] };
}

// ---------------------------------------------------------------- what is sent
/** The keys for `generate` and for `options` of `brief`: nothing at all on Auto; `look`; `cast` only as a list of ids; `extras` only when one is on. */
export function lookRequest(choice: LookChoice | null | undefined, caps: LooksCaps | undefined, ctx: LookContext = { photos: false, deck: false }): { look?: string; cast?: string[]; extras?: string[]; ingredients?: string[]; sketch_style?: string; cast_set?: SetId } {
  const c = normalizeChoice(choice, caps, ctx).choice;
  if (c.look === "auto") return {};
  const sketch = c.look === "whiteboard" || !!c.ingredients?.includes("sketch");   // R359: ingredients and the style are sent only when the person picked them
  const set = setOf(c, caps);   // R538: the set is sent with the cartoon look (Cartoon or Presenters), never the tile's own id
  return { look: serverLook(c.look), ...(set ? { cast_set: set } : {}), ...(Array.isArray(c.cast) && c.cast.length ? { cast: c.cast } : {}), ...(c.extras.length ? { extras: c.extras } : {}), ...(c.ingredients?.length ? { ingredients: c.ingredients } : {}), ...(sketch && c.sketch_style ? { sketch_style: c.sketch_style } : {}) };
}

// ---------------------------------------------------------------- what the pill and the hints say
/** The pill: the look's own label and the faces picked (drawn as small pictures; `names` is what a screen reader hears). */
export function pillOf(choice: LookChoice, caps: LooksCaps): { label: string; faces: CastMember[]; names: string } {
  const o = optionOf(caps, choice.look) ?? optionOf(caps, "auto")!;
  const faces = o.cast && Array.isArray(choice.cast) ? choice.cast.flatMap((id) => caps.cast?.members.find((m) => m.id === id) ?? []) : [];
  return { label: o.label, faces, names: faces.map((m) => m.name).join(", ") };
}

export interface LookHints { minSeconds: number | null; conversationSeconds: number | null; bestAspects: string[] | null }
/** Gentle advice for the chosen look against the chosen length and shape: never a block (the server adapts and says so).
 *  minSeconds: the look needs a longer video; conversationSeconds: a conversation was picked for a video too short for one; bestAspects: where it looks best. */
export function lookHints(choice: LookChoice, caps: LooksCaps | undefined, seconds: number, aspect: string): LookHints {
  const o = caps ? optionOf(caps, choice.look) : undefined;
  if (!caps || !o || o.id === "auto") return { minSeconds: null, conversationSeconds: null, bestAspects: null };
  const conv = caps.cast?.conversation;
  return {
    minSeconds: o.min_seconds > seconds + 1e-6 ? o.min_seconds : null,
    conversationSeconds: conv && isConversation(choice, caps) && conv.min_seconds > seconds + 1e-6 ? conv.min_seconds : null,
    bestAspects: o.best_aspects && o.best_aspects.length && !o.best_aspects.includes(aspect) ? o.best_aspects : null,
  };
}
/** The shortest preset that is long enough for `seconds` (and inside the plan when a limit is given), or null. */
export function presetFor(seconds: number, presets: number[], planMaxSeconds?: number | null): number | null {
  return presets.find((m) => m * 60 + 1e-6 >= seconds && (planMaxSeconds == null || m * 60 <= planMaxSeconds + 1e-6)) ?? null;
}

// ---------------------------------------------------------------- remembered on this device (a convenience; never needed to work)
const KEY = "vmk_look_choice";
export function parseSavedLook(raw: string | null | undefined): LookChoice | null {
  try {
    const v = JSON.parse(String(raw));
    if (!v || typeof v.look !== "string") return null;
    return { look: v.look.slice(0, 40), cast: Array.isArray(v.cast) ? v.cast.filter((x: unknown) => typeof x === "string").slice(0, 3) : "auto", extras: Array.isArray(v.extras) ? v.extras.filter((x: unknown) => typeof x === "string").slice(0, 4) : [] };
  } catch { return null; }
}
export function loadLook(): LookChoice | null { try { return parseSavedLook(localStorage.getItem(KEY)); } catch { return null; } }
export function saveLook(c: LookChoice): void { try { localStorage.setItem(KEY, JSON.stringify(c)); } catch { /* private mode: the choice lasts for this visit */ } }

// ---------------------------------------------------------------- what the answers say (`note`, `look` on brief and on the 202 of generate; both optional)
export interface LookAnswer { note?: string; chosen?: string; applied?: string; enforced?: boolean; reason?: string }
export function parseLookAnswer(body: unknown): LookAnswer | null {
  const b = body as any, l = b?.look && typeof b.look === "object" ? b.look : null;
  const out: LookAnswer = {
    ...(str(b?.note, 300) ? { note: str(b.note, 300) } : {}),
    ...(str(l?.chosen, 40) ? { chosen: str(l.chosen, 40) } : {}), ...(str(l?.applied, 40) ? { applied: str(l.applied, 40) } : {}),
    ...(typeof l?.enforced === "boolean" ? { enforced: l.enforced } : {}), ...(str(l?.reason, 40) ? { reason: str(l.reason, 40) } : {}),
  };
  return Object.keys(out).length ? out : null;
}

// ---------------------------------------------------------------- the video record's `look` (list items and GET video; additive, optional)
export interface VideoLook { chosen?: string; applied: string; recipe?: string; cast: string[]; extras: string[]; why?: string; by?: "you" | "auto" }
export function parseVideoLook(raw: unknown): VideoLook | null {
  const r = raw as any;
  const applied = str(r?.applied, 40);
  if (!applied) return null;
  return {
    applied, ...(str(r.chosen, 40) ? { chosen: str(r.chosen, 40) } : {}), ...(str(r.recipe, 40) ? { recipe: str(r.recipe, 40) } : {}),
    cast: (ids(r.cast) ?? []).slice(0, 3), extras: (ids(r.extras) ?? []).slice(0, 4),
    ...(str(r.why, 240) ? { why: str(r.why, 240) } : {}), ...(r.by === "you" || r.by === "auto" ? { by: r.by } : {}),
  };
}

/** R197 (docs/LOOK_AWARE_OPTIONS_DESIGN.md): can the chosen look show Colors? A control that cannot change the video is not on the sheet, and its choice is never sent. An older server (no `honours`): yes. */
export function colorsApply(choice: LookChoice, caps?: LooksCaps): boolean {
  const h = caps ? optionOf(caps, choice.look)?.honours : null;
  return !h || h.includes("colors");
}
