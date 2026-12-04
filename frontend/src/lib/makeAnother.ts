// "Make another" on a finished video (docs/MAKE_ANOTHER.md, W2.3 and W3.2). Pure functions: tested in makeAnother.test.ts.
//
// W2.3 the shortcut: every chip opens Create filled in with the SAME request (the words, the My media items that still exist, every choice of the first video: shape, length,
//   language, voice, pace, music, look, background) and the one thing the chip changes. Create then shows its price as usual and nothing starts until the person says so.
// W3.2 the reuse: when the server offers it (POST videos/quote {reuse_of}; knob video_reuse_on), "Make it a Short" and "<language> version" make the SAME video again from
//   its stored plan: a new shape is a render only, a new language one translation and a new voice. Its own, smaller price is shown first, in the credit card pattern.
import type { Capabilities, Form } from "./create";
import type { SettingsExtra } from "./createV2";

export type ReuseKind = "shape" | "language";
export interface ReuseOption { id: string; label: string }
export type ReusePart = { available: true; credits: number; from: string; options: ReuseOption[]; minutes: number } | { available: false; reason: string };
export interface ReuseOffer { videoId: string; seconds: number; shape: ReusePart; language: ReusePart; balance: number; unlimited: boolean }

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function part(v: any): ReusePart {
  if (!v || typeof v !== "object" || v.available !== true) return { available: false, reason: str(v?.reason) || "off" };
  const credits = num(v.credits);
  const options: ReuseOption[] = Array.isArray(v.options) ? v.options.filter((o: any) => typeof o?.id === "string" && o.id).map((o: any) => ({ id: o.id, label: str(o.label) || o.id })) : [];
  if (credits === null || credits < 1 || !options.length) return { available: false, reason: "invalid" };
  return { available: true, credits: Math.ceil(credits), from: str(v.from), options, minutes: num(v.minutes) ?? 1 };
}

/** The server's offer, or null (an older server, the knob off, anything unreadable): the chips then stay the shortcut, with nothing more said. */
export function parseReuse(body: any): ReuseOffer | null {
  const r = body?.reuse;
  if (!r || typeof r !== "object" || typeof r.video_id !== "string") return null;
  const out: ReuseOffer = { videoId: r.video_id, seconds: num(r.seconds) ?? 0, shape: part(r.shape), language: part(r.language), balance: num(r.balance) ?? 0, unlimited: r.unlimited === true };
  return out.shape.available || out.language.available ? out : null;
}

export const TALL = new Set(["9:16", "4:5"]);
/** What the shape chip offers: a Short (vertical) for a wide or square video, a landscape version for a tall one. */
export function shapeTarget(fromAspect: string | null | undefined): { aspect: string; labelKey: string } {
  return TALL.has(String(fromAspect)) ? { aspect: "16:9", labelKey: "watch.another_wide" } : { aspect: "9:16", labelKey: "watch.another_short" };
}

/** The language chip: the other of English and Spanish from the app's language (the chip the page always had); with a reuse offer, the first language it offers when that one is not. */
export function languageTarget(locale: string, offer: ReuseOffer | null, videoLanguage?: string | null): string {
  const pref = locale === "en" ? "es" : "en";   // Korean and Japanese apps (4 Dec 2026): English first, like Spanish
  const lang = offer && offer.language.available ? offer.language : null;
  if (!lang) return pref === videoLanguage ? (locale === "en" ? "en" : "es") : pref;
  return lang.options.some((o) => o.id === pref) ? pref : lang.options[0].id;
}

/** The option the reuse sheet starts on: the chip's own choice when the server offers it, else the first one it offers. */
export function initialChoice(p: ReusePart, wanted: string): string | null {
  if (!p.available) return null;
  return p.options.some((o) => o.id === wanted) ? wanted : p.options[0].id;
}

/** Create, filled in from this video, with one thing changed (W2.3). `from` is all Create needs: it reads the whole request itself (GET videos/{id}/draft). */
export function remakeHref(videoId: string, change: { aspect?: string; minutes?: number; language?: string } = {}): string {
  const q = new URLSearchParams({ from: videoId });
  if (change.aspect) q.set("aspect", change.aspect);
  if (change.minutes) q.set("minutes", String(change.minutes));
  if (change.language) q.set("language", change.language);
  return `/new?${q.toString()}`;
}

// ---------------------------------------------------------------------------------------------------- the draft (GET videos/{id}/draft) -> Create
export interface DraftItem { id: string; thumb_url: string; kind?: "photo" | "video"; duration?: number; hasAudio?: boolean }
export interface Draft { prompt: string; options: Record<string, unknown>; items: DraftItem[]; phonePhotos: number; gone: number; deckUsed: boolean }

export function parseDraft(body: any): Draft | null {
  if (!body || typeof body !== "object" || typeof body.prompt !== "string") return null;
  const items: DraftItem[] = (Array.isArray(body.library_items) ? body.library_items : []).filter((m: any) => typeof m?.id === "string").map((m: any): DraftItem => ({
    id: m.id, thumb_url: str(m.thumb_url), ...(m.kind === "video" ? { kind: "video" as const, ...(num(m.duration) !== null ? { duration: num(m.duration)! } : {}), ...(typeof m.has_audio === "boolean" ? { hasAudio: m.has_audio } : {}) } : { kind: "photo" as const }),
  }));
  return { prompt: body.prompt, options: body.options && typeof body.options === "object" ? body.options : {}, items, phonePhotos: num(body.phone_photos) ?? 0, gone: num(body.gone) ?? 0, deckUsed: body.deck_used === true };
}

export interface DraftPatch { form: Partial<Form>; extra: Partial<SettingsExtra>; backdrop: { id: string; media?: string; from?: string } | null }

/** The choices of the first video as Create's state, with the chip's change on top. Anything the server no longer offers is left to Create's own `normalize`. */
export function draftPatch(d: Draft, change: { aspect?: string | null; minutes?: number | null; language?: string | null }): DraftPatch {
  const o = d.options;
  const form: Partial<Form> = {};
  for (const k of ["aspect", "platform", "resolution", "language"] as const) if (typeof o[k] === "string") (form as any)[k] = o[k];
  if (typeof o.target_minutes === "number" && o.target_minutes > 0) form.minutes = o.target_minutes;
  if (typeof o.captions === "boolean") form.captions = o.captions;
  if (typeof o.theme === "string") form.look = o.theme as Form["look"];
  // (R538: Presenters is the cartoon look with `cast_set`; Create's normalize maps it back where the server has no sets)
  if (typeof o.look === "string") form.pick = { look: o.look === "cartoon" && o.cast_set === "presenters" ? "presenters" : o.look, cast: Array.isArray(o.cast) ? (o.cast as string[]) : "auto", extras: Array.isArray(o.extras) ? (o.extras as string[]) : [],
    ...(Array.isArray(o.ingredients) ? { ingredients: o.ingredients as string[] } : {}), ...(typeof o.sketch_style === "string" ? { sketch_style: o.sketch_style } : {}) };
  if (change.aspect) form.aspect = change.aspect;
  if (change.minutes) form.minutes = change.minutes;
  if (change.language) form.language = change.language;
  const extra: Partial<SettingsExtra> = {};
  if (o.music === "off") extra.music = "off";
  if (typeof o.voice === "string" && !(change.language && change.language !== o.language)) extra.voice = o.voice;   // a voice of the first video's language does not speak the new one
  if (typeof o.music_mood === "string") extra.mood = o.music_mood;
  if (typeof o.music_track === "string") extra.track = o.music_track;
  if (typeof o.pace === "string") extra.pace = o.pace;
  if (o.motion_style === "dynamic") extra.motion = "dynamic" as SettingsExtra["motion"];
  if (typeof o.visual_style === "string") extra.style = o.visual_style as SettingsExtra["style"];
  const b = o.backdrop as any;
  const backdrop = b && typeof b === "object" && typeof b.id === "string" ? { id: b.id, ...(typeof b.media === "string" ? { media: b.media } : {}), ...(typeof b.from === "string" ? { from: b.from } : {}) } : null;
  return { form, extra, backdrop };
}

/** The quiet lines under the chips when the server offers the reuse (none when it does not): "Short: same pictures and script, new shape · 4 credits". */
export function reuseLines(offer: ReuseOffer | null, t: (k: string, v?: Record<string, string | number>) => string, names: { shape: string; language: string }): string[] {
  if (!offer) return [];
  const out: string[] = [];
  if (offer.shape.available) out.push(t("watch.reuse_shape_line", { shape: names.shape, n: offer.shape.credits }));
  if (offer.language.available) out.push(t("watch.reuse_language_line", { language: names.language, n: offer.language.credits }));
  return out;
}

/** The words of a shape in this app: "Vertical", "Square", ... (the label keys of Create's own shape names). */
export const SHAPE_KEYS: Record<string, string> = { "16:9": "watch.shape_wide", "9:16": "watch.shape_tall", "1:1": "watch.shape_square", "4:5": "watch.shape_portrait" };

export type ReuseStart = { ok: true; videoId: string } | { ok: false; kind: "credits" | "price" | "gone" | "error"; credits?: number; message?: string };
/** What POST generate {reuse} answered, for the sheet. */
export function reuseOutcome(status: number, body: any): ReuseStart {
  if (status >= 200 && status < 300 && typeof body?.video_id === "string") return { ok: true, videoId: body.video_id };
  if (status === 402) return { ok: false, kind: "credits", message: str(body?.message) };
  if (status === 409 && body?.code === "price_changed" && typeof body.credits === "number") return { ok: false, kind: "price", credits: body.credits, message: str(body.message) };
  if (status === 409 || status === 404) return { ok: false, kind: "gone", message: str(body?.message) };
  return { ok: false, kind: "error", message: str(body?.message) };
}

/** Used by Create: true when its options were built and the draft can be laid on top. */
export const capsReady = (c: Capabilities | null): c is Capabilities => !!c && Array.isArray(c.aspects);
