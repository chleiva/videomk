// Templates on the web (R398; design docs/TEMPLATES_R387.md, backend docs "Slice 1 built", add-in-5-minutes docs/TEMPLATES_ADD_IN_5_MINUTES.md).
// A template is DATA from `capabilities.templates` (items with slots, settings, changeable, scaffold, keywords, preview, experimental). The page draws a gallery from it, applies the template's
// settings to the Create state, tracks which settings the PERSON changed afterwards (`touched`), and sends `template: {id, version, touched}` plus ONLY the touched settings as ordinary top-level
// fields (the server fills the rest and answers 400 `template_untouched_value` for an untouched one). Pure functions only: no React, no network, no clock (tested in templates.test.ts).
// With templates off (`enabled` false, no items, or the Create v2 flag off) NOTHING here is used and every request is byte-for-byte what it was before.
import type { LookChoice, LooksCaps } from "./looks";
import { ingredientsOf } from "./looks";

type T = (k: string, p?: Record<string, string | number>) => string;

// ---------------------------------------------------------------- capabilities.templates
export interface TplSlot { id: string; kind: "video_own" | "photos_clips" | "deck" | "text" | "number" | string; required: boolean; min?: number; max?: number; maxChars?: number; label: string }
export interface TplPreview { image: string | null; loop: string | null; placeholder: boolean }
export interface TplItem {
  id: string; version: number; order: number; name: string; promise: string; gated: boolean; experimental: boolean;
  slots: TplSlot[]; settings: Record<string, unknown>; changeable: string[]; scaffold: string; keywords: string[]; preview: TplPreview;
}
export interface TemplatesCaps { items: TplItem[] }

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const httpsUrl = (v: unknown): string | null => (typeof v === "string" && /^https:\/\/[^\s"'<>]+$/.test(v) ? v : null);   // a preview address is drawn only when it is an https link

function parseItem(r: any): TplItem | null {
  if (!r || typeof r !== "object" || !str(r.id) || typeof r.version !== "number" || !str(r.name) || !r.settings || typeof r.settings !== "object" || Array.isArray(r.settings)) return null;
  const slots: TplSlot[] = (Array.isArray(r.slots) ? r.slots : []).flatMap((s: any): TplSlot[] => (s && str(s.id) && str(s.kind) ? [{
    id: s.id, kind: s.kind, required: s.required === true, label: str(s.label) || s.id,
    ...(typeof s.min === "number" ? { min: s.min } : {}), ...(typeof s.max === "number" ? { max: s.max } : {}), ...(typeof s.max_chars === "number" ? { maxChars: s.max_chars } : {}),
  }] : []));
  const pv = r.preview && typeof r.preview === "object" ? r.preview : {};
  return {
    id: r.id, version: r.version, order: typeof r.order === "number" ? r.order : 0, name: r.name, promise: str(r.promise), gated: r.gated === true, experimental: r.experimental === true,
    slots, settings: r.settings, changeable: (Array.isArray(r.changeable) ? r.changeable : []).filter((x: unknown): x is string => typeof x === "string" && x in r.settings).slice(0, 3),
    scaffold: str(r.scaffold), keywords: (Array.isArray(r.keywords) ? r.keywords : []).filter((x: unknown): x is string => typeof x === "string"),
    preview: { image: httpsUrl(pv.image), loop: httpsUrl(pv.loop), placeholder: pv.placeholder === true || (!httpsUrl(pv.image) && !httpsUrl(pv.loop)) },
  };
}
/** `capabilities.templates`, read leniently. Anything but `enabled: true` with at least one usable item is "not offered" (undefined), so a server with the knob off changes nothing on the page. */
export function parseTemplates(raw: any): TemplatesCaps | undefined {
  if (!raw || typeof raw !== "object" || raw.enabled !== true || !Array.isArray(raw.items)) return undefined;
  const seen = new Set<string>();
  const items = raw.items.map(parseItem).filter((i: TplItem | null): i is TplItem => !!i && !seen.has(i.id) && !!seen.add(i.id)).sort((a: TplItem, b: TplItem) => a.order - b.order);
  return items.length ? { items } : undefined;
}
/** The one question every entry point asks: are templates offered here? (the server says so, there is something to list, and the Create v2 sheet exists for "Change this"). */
export const templatesOffered = (caps: TemplatesCaps | undefined, v2: boolean): boolean => v2 && !!caps && caps.items.length > 0;
export const findTemplate = (caps: TemplatesCaps | undefined, id: string | null | undefined): TplItem | null => (caps && id ? caps.items.find((i) => i.id === id) ?? null : null);

// ---------------------------------------------------------------- settings -> request fields
/** setting name -> the top-level request field(s) it fills (the server's ACTIVE table, common/templates.py). */
export const FIELDS_OF: Record<string, string[]> = {
  look: ["look"], ingredients: ["ingredients"], sketch_style: ["sketch_style"], layout: ["layout"], cutout: ["cutout"], voice_polish: ["voice_polish"],
  aspect: ["aspect"], length: ["target_minutes"], music: ["music"], captions: ["captions"], own_media_only: ["own_media_only"],
};
export interface TemplateRequest { id: string; version: number; touched: string[] }
export const templateObject = (item: TplItem, touched: readonly string[]): TemplateRequest => ({ id: item.id, version: item.version, touched: [...new Set(touched)].filter((n) => n in item.settings).sort() });

/** `body` with every field of an UNTOUCHED template setting removed (the server fills it; sending it is a 400). Fields the template does not govern stay. Used for the request check's `options`. */
export function stripUntouched<B extends Record<string, unknown>>(body: B, item: TplItem, touched: readonly string[]): Record<string, unknown> {
  const hard = new Set(touched);
  const out: Record<string, unknown> = { ...body };
  for (const name of Object.keys(item.settings)) {
    if (hard.has(name)) continue;
    for (const f of FIELDS_OF[name] ?? []) delete out[f];
  }
  return out;
}
/** The touched settings' fields as the page holds them in `options` (aspect, captions, a look ...): the quote must carry them too, or its expansion (and the price token bound to it) would differ from Create's. */
export function touchedFields(options: Record<string, unknown>, item: TplItem, touched: readonly string[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const name of touched) if (name in item.settings) for (const f of FIELDS_OF[name] ?? []) if (options[f] !== undefined) out[f] = options[f];
  return out;
}
/** The request body for a template video: untouched settings removed, and the template object added. Used for the quote, `credits_for` and Create, so the three agree. */
export const withTemplate = <B extends Record<string, unknown>>(body: B, item: TplItem, touched: readonly string[]): Record<string, unknown> => ({ ...stripUntouched(body, item, touched), template: templateObject(item, touched) });

/** The one place the three requests (quote, request check, Create) pass through: with no template it returns the SAME object, so a page with templates off sends exactly what it always did. */
export const requestFor = <B extends Record<string, unknown>>(item: TplItem | null, touched: readonly string[], body: B): B | Record<string, unknown> => (item ? withTemplate(body, item, touched) : body);

const sameList = (a: readonly string[] | undefined, b: readonly string[] | undefined) => JSON.stringify([...(a ?? [])].sort()) === JSON.stringify([...(b ?? [])].sort());
/** Which settings the person changed in the look picker, comparing the choice with the one the template started from. Only names the template governs. */
export function touchedFromPick(item: TplItem, base: LookChoice, now: LookChoice): string[] {
  const out: string[] = [];
  if (now.look !== base.look) out.push("look");
  if (!sameList(now.ingredients, base.ingredients)) out.push("ingredients");
  if ((now.sketch_style ?? "") !== (base.sketch_style ?? "")) out.push("sketch_style");
  return out.filter((n) => n in item.settings);
}
/** The look choice a template starts with (its look, ingredients and sketch style), checked against what the server lists; null: the template does not set a look (the person's own stays). */
export function pickFor(item: TplItem, looks: LooksCaps | undefined): LookChoice | null {
  const s = item.settings;
  if (typeof s.look !== "string" && !Array.isArray(s.ingredients) && typeof s.sketch_style !== "string") return null;
  const choice: LookChoice = {
    look: typeof s.look === "string" ? s.look : "auto", cast: "auto", extras: [],
    ...(Array.isArray(s.ingredients) ? { ingredients: s.ingredients.filter((x): x is string => typeof x === "string") } : {}),
    ...(typeof s.sketch_style === "string" ? { sketch_style: s.sketch_style } : {}),
  };
  if (looks && choice.look !== "auto" && !looks.options.some((o) => o.id === choice.look)) return null;   // a look this server does not list: leave the person's own
  if (looks && choice.ingredients) { const ing = ingredientsOf(choice, looks); if (!ing) delete choice.ingredients; }
  return choice;
}

// ---------------------------------------------------------------- the chip and the detail rows
const LEN_RE = /^(\d+(?:\.\d+)?) ?(s|min)$/;
/** "about 30 s", "about 1 min", "your recording's length": the length the template asks for, in words. */
export function lengthText(value: unknown, t: T): string {
  if (value === "recording") return t("tpl.len.recording");
  if (value === "auto_by_media") return t("tpl.len.media");
  if (value === "deck_suggested") return t("tpl.len.deck");
  const m = typeof value === "string" ? LEN_RE.exec(value) : null;
  return m ? t("tpl.len.about", { n: `${m[1]} ${m[2]}` }) : t("tpl.len.auto");
}
/** "Talking head on black · about 30 s": what the summary chip says while a template is chosen. */
export const chipLabel = (item: TplItem, t: T): string => `${item.name} · ${lengthText(item.settings.length, t)}`;

const STYLE_KEY: Record<string, string> = { neon: "tpl.val.neon", paper: "tpl.val.paper", night: "tpl.val.night" };
/** The "It sets" rows of the detail: a plain label and value per setting the person would recognise. Settings with no plain words are left out. */
export function settingRows(item: TplItem, t: T, aspectName: (id: string) => string): { field: string; label: string; value: string }[] {
  const s = item.settings, rows: { field: string; label: string; value: string }[] = [];
  const row = (field: string, value: string) => rows.push({ field, label: t(`tpl.field.${field}`), value });
  if (s.look !== undefined || s.sketch_style !== undefined) {
    const base = s.look === "whiteboard" ? t("tpl.val.sketchboard") : s.look === "real" ? t("tpl.val.real") : s.look === "cartoon" ? t("tpl.val.cartoon") : t("tpl.val.auto");
    const style = typeof s.sketch_style === "string" && STYLE_KEY[s.sketch_style] ? t(STYLE_KEY[s.sketch_style]) : "";
    row("look", style ? `${base} · ${style}` : base);
  }
  if (s.own_media_only === true) row("own_media_only", t("tpl.val.own_media"));
  if (s.layout !== undefined) row("layout", s.layout === "split" ? t("tpl.val.split") : t("tpl.val.auto"));
  if (s.cutout !== undefined) row("cutout", s.cutout === "person" ? t("tpl.val.person") : s.cutout === "key" ? t("tpl.val.key") : t("tpl.val.off"));
  if (s.voice_polish === "on") row("voice_polish", t("tpl.val.polished"));
  if (typeof s.aspect === "string") row("aspect", aspectName(s.aspect));
  if (s.length !== undefined) row("length", lengthText(s.length, t));
  if (s.music !== undefined) row("music", s.music === "off" ? t("tpl.val.off") : t("tpl.val.auto"));
  if (s.captions !== undefined) row("captions", s.captions === true ? t("tpl.val.on") : t("tpl.val.off"));
  return rows;
}
/** R409: "Music: Off · Background: Black with neon drawings": what the template will use, in plain words (a sketch look names its board; any other look says it is chosen for the video). */
export function soundLine(item: TplItem, t: T): string {
  const s = item.settings;
  const music = s.music === "off" ? t("tpl.val.off") : t("tpl.val.music_auto");
  const board = s.look === "whiteboard" || (Array.isArray(s.ingredients) && s.ingredients.includes("sketch")) || s.sketch_style !== undefined;
  const bg = board ? t(s.sketch_style === "neon" ? "tpl.bg.neon" : s.sketch_style === "night" ? "tpl.bg.night" : "tpl.bg.paper") : s.look === "real" ? t("tpl.bg.own") : t("tpl.bg.auto");
  return t("tpl.sound_line", { music, bg });
}
/** The settings sheet section a "Change this" row opens. */
export function sectionOf(field: string): "look" | "recording" | "size" | "sound" | "extras" {
  if (field === "cutout" || field === "layout" || field === "voice_polish") return "recording";
  if (field === "aspect" || field === "length") return "size";
  if (field === "music") return "sound";
  if (field === "captions") return "extras";
  return "look";
}

// ---------------------------------------------------------------- the scaffold: editable [placeholders]
const PH_RE = /\[[^\[\]\n]{1,60}\]/g;
export const placeholdersOf = (scaffold: string): string[] => [...new Set(scaffold.match(PH_RE) ?? [])];
/** The first placeholder of the scaffold that is still in the text (a bracket the person typed themselves never counts). */
export function unreplaced(text: string, scaffold: string): string | null {
  return placeholdersOf(scaffold).find((p) => text.includes(p)) ?? null;
}
/** The range of the next placeholder at or after `from` (wrapping once), so typing replaces it; null when none is left. */
export function nextBlank(text: string, scaffold: string, from = 0): { start: number; end: number } | null {
  const own = new Set(placeholdersOf(scaffold));
  const all = [...text.matchAll(PH_RE)].filter((m) => own.has(m[0])).map((m) => ({ start: m.index!, end: m.index! + m[0].length }));
  return all.find((r) => r.start >= from) ?? all[0] ?? null;
}
/** Choosing a template: the scaffold fills an EMPTY prompt (never overwrites what was typed); a prompt that still holds the previous template's untouched scaffold is replaced. */
export function scaffoldInsert(text: string, scaffold: string, previous: string | null): { text: string; inserted: string | null } {
  if (!scaffold) return { text, inserted: null };
  if (text.trim() === "" || (previous !== null && text === previous)) return { text: scaffold, inserted: scaffold };
  return { text, inserted: null };
}
/** Removing a template takes out the scaffold it inserted, but only while it is untouched. */
export const scaffoldRemove = (text: string, inserted: string | null): string => (inserted !== null && text === inserted ? "" : text);

// ---------------------------------------------------------------- what is still missing (blocks Create inline, never a modal)
export interface AttachCounts { photos: number; videos: number; total: number; deck: boolean; text: string }
export type TplBlock =
  | { kind: "slot"; slot: TplSlot; have: number; need: number }
  | { kind: "placeholder"; token: string };
/** The first unmet required slot (a video, photos and clips, a presentation, a required text), then the first unreplaced placeholder; null: nothing stands in the way. */
export function templateBlock(item: TplItem, c: AttachCounts): TplBlock | null {
  for (const slot of item.slots) {
    if (!slot.required) continue;
    const need = Math.max(slot.min ?? 1, 1);
    const have = slot.kind === "video_own" ? c.videos : slot.kind === "photos_clips" ? c.total : slot.kind === "deck" ? (c.deck ? 1 : 0) : slot.kind === "text" ? (c.text.trim() ? 1 : 0) : null;
    if (have === null) continue;   // a number slot is never required in the catalog; nothing to count
    if (have < need) return { kind: "slot", slot, have, need };
  }
  const token = unreplaced(c.text, item.scaffold);
  return token ? { kind: "placeholder", token } : null;
}
/** The plain line for a block: "A video of you talking is needed. Nothing is charged until then." / "Fill in [audience], then create." */
export function blockLine(b: TplBlock, t: T): string {
  if (b.kind === "placeholder") return t("tpl.fill_in", { name: b.token });
  return b.have > 0 && b.need > 1 ? t("tpl.need_more", { label: b.slot.label, have: b.have, need: b.need }) : t("tpl.need_slot", { label: b.slot.label });
}
/** The attach slots still empty (they become dashed "add" tiles in the tray). */
export const emptyAttachSlots = (item: TplItem, c: AttachCounts): TplSlot[] => item.slots.filter((s) => s.required && ((s.kind === "video_own" && c.videos < 1) || (s.kind === "photos_clips" && c.total < Math.max(s.min ?? 1, 1)) || (s.kind === "deck" && !c.deck)));

// ---------------------------------------------------------------- the server's answers: notes, suggestion, errors
export interface TemplateNote { key: string; text: string; fields: string[] }
export interface TemplateAnswer { id: string; notes: TemplateNote[]; adaptation: string | null }
/** `template` in a quote, brief or Create answer: {id, version, touched, experimental, notes[], adaptation}. */
export function parseTemplateAnswer(raw: any): TemplateAnswer | null {
  if (!raw || typeof raw !== "object" || !str(raw.id)) return null;
  const notes: TemplateNote[] = (Array.isArray(raw.notes) ? raw.notes : []).flatMap((n: any): TemplateNote[] => (n && str(n.text).trim() ? [{ key: str(n.key), text: n.text.trim().slice(0, 300), fields: Array.isArray(n.fields) ? n.fields.filter((x: unknown): x is string => typeof x === "string") : [] }] : []));
  return { id: raw.id, notes, adaptation: typeof raw.adaptation === "string" ? raw.adaptation : null };
}
/** One quiet line for the notes (the first one; the server sends few). */
export const noteLine = (a: TemplateAnswer | null | undefined): string | null => a?.notes[0]?.text ?? null;

export interface Suggestion { template: string; rule: string; line: string }
/** `template_suggestion` of a quote: {template, rule, line} (the line is already in the app's language). */
export function parseSuggestion(raw: any): Suggestion | null {
  return raw && typeof raw === "object" && str(raw.template) && str(raw.line).trim() ? { template: raw.template, rule: str(raw.rule), line: raw.line.trim() } : null;
}

export const TEMPLATE_ERRORS = ["template_invalid", "template_unknown", "template_version_old", "template_touched_invalid", "template_untouched_value", "template_slot_missing", "template_slot_too_many", "template_slot_kind"] as const;
export const isTemplateError = (code: unknown): code is (typeof TEMPLATE_ERRORS)[number] => typeof code === "string" && (TEMPLATE_ERRORS as readonly string[]).includes(code);
/** A template_* error as one plain inline line: the server's own sentence (already in the app's language), else the page's. `clear`: the choice cannot be used as it is (unknown, old or malformed), so the template is dropped and the
 *  person starts again from the gallery; a slot error keeps the template (they add what is missing). */
export function templateErrorLine(code: string, message: string | undefined, t: T): { text: string; clear: boolean } | null {
  if (!isTemplateError(code)) return null;
  const clear = !(code === "template_slot_missing" || code === "template_slot_too_many" || code === "template_slot_kind");
  return { text: message?.trim() || t(`tpl.err.${code.slice("template_".length)}`), clear };
}

// ---------------------------------------------------------------- suggestions (a port of common/template_suggest.py: same rules, same vectors)
export interface SuggestFacts { photos: number; decks: number; videos: { duration_s: number; has_speech: boolean | null }[] }
export interface SuggestOpts { available?: readonly string[]; chosen?: string | null; touched?: boolean; dismissed?: readonly string[]; uploading?: boolean }
export const MIN_WORDS_T1 = 4, MIN_SCORE = 3, MIN_MARGIN = 1.5, VIDEO_MIN_S = 15, VIDEO_MAX_S = 600, FAMILY_MIN = 8, FAMILY_MAX = 500, FAMILY_MIN_PHOTOS = 5, SPEECH_VIDEOS_MAX = 2;
const RULE_TEMPLATE: Record<string, string> = { A1: "slides", A2: "lightboard", A3: "family_trip" };

export function normalise(text: unknown): string {
  const t = String(text ?? "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
  return t.replace(/[^a-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean).join(" ");
}
/** 1 per single-word keyword hit, 2 per phrase hit. A keyword of 5+ letters matches a word that STARTS with it; a shorter one must be the whole word. */
export function lexicalScores(prompt: string, items: readonly Pick<TplItem, "id" | "keywords">[], ids?: ReadonlySet<string>): Record<string, number> {
  const text = normalise(prompt), words = text.split(" ").filter(Boolean), out: Record<string, number> = {};
  for (const it of items) {
    if (ids && !ids.has(it.id)) continue;
    const seen = new Set<string>();
    let score = 0;
    for (const kw of it.keywords) {
      const k = normalise(kw);
      if (!k || seen.has(k)) continue;
      let hit: boolean, pts: number;
      if (k.includes(" ")) { hit = new RegExp(`(^| )${k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(text); pts = 2; }
      else { hit = words.some((w) => w === k || (k.length >= 5 && w.startsWith(k))); pts = 1; }
      if (hit) { seen.add(k); score += pts; }
    }
    out[it.id] = score;
  }
  return out;
}
export interface SuggestItem extends Pick<TplItem, "id" | "keywords" | "slots" | "name"> { }
export interface SuggestResult { template: string; rule: "A1" | "A2" | "A3" | "T1" }
/** Which template to suggest, pure and deterministic; never face detection (A2 uses speech, length and one video only; the page has no transcript, so `has_speech` is null there and A2 comes from the server's quote). */
export function suggestTemplate(facts: SuggestFacts | null | undefined, prompt: unknown, items: readonly SuggestItem[], o: SuggestOpts = {}): SuggestResult | null {
  if (o.chosen || o.touched || o.uploading) return null;
  const ids = new Set(items.map((i) => i.id)), ok = o.available ? new Set([...ids].filter((i) => o.available!.includes(i))) : ids, dismissed = new Set(o.dismissed ?? []);
  const allowed = (id: string) => ok.has(id) && !dismissed.has(id);
  const photos = Math.max(0, Math.floor(facts?.photos ?? 0)), decks = Math.max(0, Math.floor(facts?.decks ?? 0)), videos = facts?.videos ?? [], total = photos + videos.length;
  let match: SuggestResult["rule"] | null = null;
  if (decks === 1 && total === 0) match = "A1";
  else if (decks === 0 && videos.length === 1 && photos === 0) {
    const v = videos[0];
    if (v.duration_s >= VIDEO_MIN_S && v.duration_s <= VIDEO_MAX_S && v.has_speech === true) match = "A2";
  } else if (decks === 0 && total >= FAMILY_MIN && total <= FAMILY_MAX && photos >= FAMILY_MIN_PHOTOS && videos.filter((v) => v.has_speech === true).length <= SPEECH_VIDEOS_MAX) match = "A3";
  if (match) return allowed(RULE_TEMPLATE[match]) ? { template: RULE_TEMPLATE[match], rule: match } : null;   // an attachment rule decides (attachments beat words), even when its template is not offered
  const attached = decks + total > 0;
  const fits = (t: SuggestItem): boolean => {
    if (!attached) return true;
    for (const sl of t.slots) {
      if (!sl.required) continue;
      const need = sl.min ?? 1, have = sl.kind === "deck" ? decks : sl.kind === "video_own" ? videos.length : sl.kind === "photos_clips" ? total : null;
      if (have !== null && have < need) return false;
    }
    return true;
  };
  const cands = new Set(items.filter((t) => allowed(t.id) && fits(t)).map((t) => t.id));
  if (normalise(prompt).split(" ").filter(Boolean).length < MIN_WORDS_T1) return null;
  const ranked = Object.entries(lexicalScores(String(prompt ?? ""), items, cands)).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  if (!ranked.length || ranked[0][1] < MIN_SCORE) return null;
  const second = ranked.length > 1 ? ranked[1][1] : 0;
  return ranked[0][1] - second < MIN_MARGIN ? null : { template: ranked[0][0], rule: "T1" };
}
/** The quiet line for a local suggestion, in the app's language (the server's quote brings its own line). */
export const suggestionLine = (r: SuggestResult, name: string, t: T): string => t(`tpl.sug.${r.rule}`, { name });

/** What the page knows of the attachments (no transcript on the page: `has_speech` is null, so A2 is left to the server). */
export function factsOf(counts: { photos: number; videos: { duration?: number }[]; deck: boolean }): SuggestFacts {
  return { photos: counts.photos, decks: counts.deck ? 1 : 0, videos: counts.videos.map((v) => ({ duration_s: v.duration ?? 0, has_speech: null })) };
}

// ---------------------------------------------------------------- "No thanks" lasts for the session (sessionStorage; never the server)
export const DISMISS_KEY = "vmk_tpl_dismissed";
export interface KV { getItem(k: string): string | null; setItem(k: string, v: string): void }
const store = (): KV | null => { try { return typeof sessionStorage === "undefined" ? null : sessionStorage; } catch { return null; } };
export function readDismissed(kv: KV | null = store()): string[] {
  try { const a = JSON.parse(kv?.getItem(DISMISS_KEY) ?? "[]"); return Array.isArray(a) ? a.filter((x): x is string => typeof x === "string") : []; } catch { return []; }
}
export function addDismissed(id: string, kv: KV | null = store()): string[] {
  const next = [...new Set([...readDismissed(kv), id])];
  try { kv?.setItem(DISMISS_KEY, JSON.stringify(next)); } catch { /* private mode: remembered in memory for this page only */ }
  return next;
}
