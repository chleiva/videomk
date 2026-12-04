// The Create form's logic (docs/CREATE_API.md): what the server offers (capabilities), the choices, the price, the request check (brief) and the options sent to generate.
// Pure functions first (tested in create.test.ts); the network calls below. The web works with only what capabilities lists; with none it falls back to 16:9 and 1080p.
import { getAuthorizationHeader, refreshAuthorizationNow } from "./auth";
import { readCapsCache, requestCaps, saveCapsCache } from "./capsLoad";
import type { KV } from "./capsLoad";
import { apiGateway } from "./config";
import { currentLocaleHeaders, getLocale, withUnit } from "./i18n";
import { AUTO, colorsApply, lookRequest, normalizeChoice, parseExperimental, parseLooks } from "./looks";
import { parseBackdrop } from "./backdrop";
import { parseSoundCaps } from "./soundPicker";
import type { SoundCaps } from "./soundPicker";
import type { BackdropCaps } from "./backdrop";
import type { ExperimentalCaps } from "./looks";
import type { LookChoice, LookContext, LooksCaps } from "./looks";
import { lengthLock, parseLengthLimits, parsePlanState } from "./plan";
import type { LengthLimits, PlanState } from "./plan";
import { parseDictationCaps } from "./betterDictation";
import { parseConsentStatus } from "./aiConsent";
import type { AiConsentStatus } from "./aiConsent";
import { aiConsent } from "./aiConsentApi";
import type { DictationCaps } from "./betterDictation";
import { parseVideoUploadCaps } from "./videoClips";
import { parsePricing } from "./quote";
import type { PricingCaps } from "./quote";
import { libraryEntryId } from "./libraryClips";
import { maxVideoPhotos, setPhotoLimit } from "./photoLimit";
import type { LibraryMediaEntry } from "./libraryClips";
import type { VideoUploadCaps } from "./videoClips";

export interface Aspect { id: string; label: string; ready: boolean; beta?: boolean }
export interface Resolution { id: string; label: string; credits_multiplier: number; aspects: string[]; note?: string; available?: boolean; requires_plan?: string | null }   // available false: the plan does not make it (shown locked with the plan's name)
export interface Platform { id: string; label: string; aspect: string; resolution: string; recommended_minutes: number; max_minutes: number | null; other_aspects?: string[]; note?: string; supports_4k?: boolean; note_4k?: string | null }
export interface Capabilities {
  aspects: Aspect[]; resolutions: Resolution[]; platforms: Platform[]; languages: { id: string; label: string }[];
  lengths: { min_minutes: number; max_minutes: number; presets: number[]; auto?: boolean }; max_photos?: number; plan_max_photos?: number; intake?: boolean; deck?: DeckCaps; watermark?: WatermarkCaps; brand?: BrandCaps;
  web_address?: WebCaps;   // R475: a pasted link is read by the server and becomes the source text of the video; absent: links stay plain text in the prompt
  documents?: DocCaps;   // R408: texts that can be attached as script or notes (docx, txt, md, rtf, and a PDF whose role the server decides); absent: no document attach
  prompt_max?: number; paste_to_file?: number;   // R407: the longest request text and the paste length that becomes an attached text file (server knobs; absent on an older server: DEFAULT_PROMPT_MAX / DEFAULT_PASTE_TO_FILE)
  sound?: SoundCaps;   // R476 / R477: the Voice and Music pickers (`voice.by_language`, `music.moods`, `music.tracks`); absent: the rows stay "Chosen for you" and Auto / Off
  backdrop?: BackdropCaps;  // R485: the Background choice beside the characters (`looks.backdrop`); absent: not offered, nothing is drawn or sent
  looks?: LooksCaps;        // the chosen, enforced look (docs/CREATE_API.md "Video look"); absent on a server without it: the Look pill is then the colour theme, as before
  experimental?: ExperimentalCaps;   // R275: the looks that carry the small "Experimental" tag; absent: the bundled list (cartoon). Label only
  limits?: LengthLimits;    // the plan's longest video and the lengths over it (docs/PLANS.md); absent: no plan limit
  plans?: PlanState;        // plan, free, can_upgrade
  dictation?: DictationCaps;   // Better dictation (Pro, Max): docs/BETTER_DICTATION_CLIENTS_2026-11-28.md
  video_recovery?: VideoRecoveryCaps;   // continue a failed video from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md); absent or not available: the old "Try again" only
  soften?: SoftenCaps;   // R392: "Soften skin" (Experimental, free, own recording only); absent: no switch
  visual_style?: VisualStyleCaps;   // R426: the Style row (auto | editorial | documentary | social) is offered only where the server says `available`; absent: no row
  motion_style?: MotionStyleCaps;   // R341: the Dynamic motion style is offered (only where the server says `available`); absent: no row
  voice_polish?: VoicePolishCaps;   // R378: "Polish my voice" is offered (free, own recording only); absent: no switch
  video_upload?: VideoUploadCaps;   // the person's own clips (docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md); absent: no "Add a video"
  quote?: boolean;                  // R248: POST .../videos/quote exists: the price, the time and the fit come from the server (absent: the local price)
  pricing?: PricingCaps;            // R248: `quote_required` true means the number is the server's alone (the local rule is not used)
  aiConsent?: AiConsentStatus;      // R269: the AI data consent block (version, whether this account agreed, the providers, the privacy page); absent on a server without it
  templates?: TemplatesCaps;        // R398: the template gallery (docs/TEMPLATES_R387.md); present only when the server has templates ENABLED and lists at least one: absent changes nothing on the page
  first_video?: FirstVideoCaps;     // R196: the five starter ideas of a person's first video (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md); absent where the server has the policy off
}

/** `capabilities.first_video`: the starter ideas (title = the chip, prompt = what goes in the field, both in the app language) and whether this person may still make a first video here. */
export interface FirstVideoStarter { id: string; title: string; prompt: string; tag?: string }
export interface FirstVideoCaps { active: boolean; starters: FirstVideoStarter[] }
export function parseFirstVideoCaps(raw: any): FirstVideoCaps | undefined {
  if (!raw || typeof raw !== "object" || raw.enabled === false) return undefined;
  const seen = new Set<string>();
  const starters: FirstVideoStarter[] = [];
  for (const s of Array.isArray(raw.starters) ? raw.starters : []) {
    const id = typeof s?.id === "string" ? s.id.trim() : "", prompt = typeof s?.prompt === "string" ? s.prompt.trim() : "";
    if (!id || !prompt || seen.has(id)) continue;
    seen.add(id);
    starters.push({ id, prompt, title: typeof s.title === "string" && s.title.trim() ? s.title.trim() : prompt, ...(typeof s.tag === "string" && s.tag.trim() ? { tag: s.tag.trim() } : {}) });
  }
  return { active: raw.eligible === true && raw.allowed_here === true && starters.length > 0, starters };
}

/** `capabilities.watermark` (docs/WATERMARK.md): present only where the stack has the feature on. Modes carry `available` (false: locked or hidden) and `requires`. */
export interface WatermarkMode { id: "none" | "videomk" | "custom"; label: string; available: boolean; requires?: string }
export interface WatermarkCaps { modes: WatermarkMode[]; forced: boolean; premium: boolean }
export function parseWatermarkCaps(raw: any): WatermarkCaps | undefined {
  if (!raw || !Array.isArray(raw.modes)) return undefined;
  const modes: WatermarkMode[] = raw.modes.filter((m: any) => m && (m.id === "none" || m.id === "videomk" || m.id === "custom") && typeof m.label === "string")
    .map((m: any) => ({ id: m.id, label: m.label, available: m.available !== false, requires: typeof m.requires === "string" ? m.requires : undefined }));
  return modes.length ? { modes, forced: raw.forced === true, premium: raw.premium === true } : undefined;
}
/** The scene style the person can pick for this video (docs/VECTOR_SCENE_POLICY.md section 7): auto sends nothing. */
export type SceneStyle = "auto" | "cartoon" | "real";
export const LOOKS = ["auto", "midnight", "paper", "sunrise"] as const;
export type Look = (typeof LOOKS)[number];
export type WatermarkChoice = "none" | "videomk" | "custom";

/** `capabilities.deck`: present only when the server enables decks (docs/CREATE_API.md). */
export interface DeckCaps { max_mb: number; max_slides: number; formats: string[] }
export function parseDeckCaps(raw: any): DeckCaps | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const formats = Array.isArray(raw.formats) ? raw.formats.filter((f: unknown) => f === "pptx" || f === "pdf") : [];
  const max_mb = Number(raw.max_mb), max_slides = Number(raw.max_slides);
  if (!formats.length || !Number.isFinite(max_mb) || max_mb <= 0 || !Number.isFinite(max_slides) || max_slides <= 0) return undefined;
  return { max_mb, max_slides, formats };
}

/** `capabilities.web_address` (R475, docs/WEB_ADDRESS_INPUT.md): present only when the server reads pasted links. */
export interface WebCaps { min_words: number; per_day: number }
export function parseWebCaps(raw: any): WebCaps | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const n = (v: any, d: number) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Math.round(Number(v)) : d);
  return { min_words: n(raw.min_words, 80), per_day: n(raw.per_day, 40) };
}

/** `capabilities.documents` (R408): present only when the server enables decks (the same converter reads documents). */
export interface DocCaps { formats: string[]; max_mb: number; max_pages: number; max_chars: number }
export function parseDocCaps(raw: any): DocCaps | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const formats = Array.isArray(raw.formats) ? raw.formats.filter((f: unknown) => typeof f === "string" && ["docx", "txt", "md", "rtf", "pdf"].includes(f)) : [];
  const n = (v: any) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : 0);
  if (!formats.length || !n(raw.max_mb) || !n(raw.max_pages)) return undefined;
  return { formats, max_mb: n(raw.max_mb), max_pages: n(raw.max_pages), max_chars: n(raw.max_chars) || 300000 };
}

/** What the form offers when the server cannot say (not deployed yet, offline): 16:9, 1080p, a few lengths, no request check. */
export const FALLBACK_CAPS: Capabilities = {
  aspects: [{ id: "16:9", label: "Landscape", ready: true }],
  resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }],
  platforms: [], languages: [],
  lengths: { min_minutes: 0.25, max_minutes: 12, presets: [0.5, 1, 2, 3, 5] }, intake: false,
};

export interface Form {
  text: string; platform: string; aspect: string; resolution: string; minutes: number; captions: boolean; language: string;
  coldOpen?: boolean;   // "Start with the best moment": off by default; `cold_open: true` is sent only when on
  brand?: boolean;      // "Use my brand" (docs/BRAND_KIT.md): on unless turned off for this video; `brand: false` is sent only then, and only when the account has a brand
  look: Look; scenes: SceneStyle; watermark: WatermarkChoice | null;   // look (the colour theme) auto and scenes auto send nothing; watermark null = the saved default applies (nothing is sent)
  pick: LookChoice;   // the video look chosen in the picker: Auto sends nothing
}

const readyAspects = (c: Capabilities) => c.aspects.filter((a) => a.ready);

export function platformOf(c: Capabilities, id: string): Platform | undefined { return c.platforms.find((p) => p.id === id); }
export function resolutionOf(c: Capabilities, id: string): Resolution | undefined { return c.resolutions.find((r) => r.id === id); }

/** The resolutions the chosen aspect can be made in (the pair must not be offered otherwise). */
export function resolutionsFor(c: Capabilities, aspect: string): Resolution[] { return c.resolutions.filter((r) => !r.aspects || r.aspects.includes(aspect)); }
/** The same, without the ones the plan locks: what may actually be chosen. */
const openResolutions = (c: Capabilities, aspect: string): Resolution[] => resolutionsFor(c, aspect).filter((r) => r.available !== false);
/** The longest preset the plan makes (null: no plan limit, or no preset fits). */
export function planMaxPreset(c: Capabilities): number | null {
  if (!c.limits) return null;
  const ok = c.lengths.presets.filter((m) => !lengthLock(m, c.limits));
  return ok.length < c.lengths.presets.length && ok.length ? Math.max(...ok) : null;
}

/** What the Options popover offers as quality: the aspect's resolutions, without the paid-up ones on a platform that does not show them (YouTube and general keep 4K). */
export function qualityChoices(c: Capabilities, f: Pick<Form, "aspect" | "platform">): Resolution[] {
  const plat = platformOf(c, f.platform);
  return resolutionsFor(c, f.aspect).filter((r) => r.credits_multiplier <= 1 || !plat || plat.supports_4k !== false);
}

/** Keeps every choice inside what the server lists; a choice that is no longer offered moves to the nearest valid one. */
export function normalize(f: Form, c: Capabilities): Form {
  const out = { ...f };
  const aspects = readyAspects(c);
  if (!aspects.some((a) => a.id === out.aspect)) out.aspect = aspects[0]?.id ?? "16:9";
  const res = openResolutions(c, out.aspect).length ? openResolutions(c, out.aspect) : resolutionsFor(c, out.aspect);   // a resolution the plan locks is never kept
  if (!res.some((r) => r.id === out.resolution)) out.resolution = res.find((r) => r.id === "1080p")?.id ?? res[res.length - 1]?.id ?? "1080p";
  if (c.platforms.length && !platformOf(c, out.platform)) out.platform = (platformOf(c, "other") ?? c.platforms[0]).id;
  out.minutes = clampMinutes(out.minutes, c);
  if (lengthLock(out.minutes, c.limits)) out.minutes = planMaxPreset(c) ?? out.minutes;   // over the plan's longest video: the longest it makes
  out.pick = normalizeChoice(out.pick, c.looks).choice;
  if (out.language !== "auto" && !c.languages.some((l) => l.id === out.language)) out.language = "auto";
  if (!LOOKS.includes(out.look)) out.look = "auto";
  if (out.scenes !== "cartoon" && out.scenes !== "real") out.scenes = "auto";
  if (out.watermark !== null && !(c.watermark?.modes.find((m) => m.id === out.watermark)?.available)) out.watermark = null;
  // 4K is offered for the platforms that show it (YouTube, general): a platform that does not (supports_4k false) never keeps a 4K choice
  const plat = platformOf(c, out.platform);
  if (plat && plat.supports_4k === false && (resolutionOf(c, out.resolution)?.credits_multiplier ?? 1) > 1) out.resolution = resolutionsFor(c, out.aspect).find((r) => r.id === plat.resolution)?.id ?? resolutionsFor(c, out.aspect).find((r) => r.credits_multiplier === 1)?.id ?? out.resolution;
  return out;
}

export function clampMinutes(m: number, c: Capabilities): number {
  const { min_minutes: lo, max_minutes: hi, presets } = c.lengths;
  if (!Number.isFinite(m)) return presets.includes(1) ? 1 : presets[0] ?? lo;
  return Math.min(hi, Math.max(lo, m));
}

export function defaultForm(c: Capabilities, saved?: Partial<Form> | null): Form {
  const p = platformOf(c, saved?.platform ?? "other") ?? platformOf(c, "other") ?? c.platforms[0];
  const base: Form = { text: "", platform: p?.id ?? "other", aspect: p?.aspect ?? "16:9", resolution: p?.resolution ?? "1080p", minutes: p?.recommended_minutes ?? 1, captions: true, language: "auto", look: "auto", scenes: "auto", watermark: null, pick: AUTO };
  return normalize({ ...base, ...(saved ?? {}), text: "" }, c);
}

/** Picking a platform preselects its format, resolution and recommended length (the person can still change each). */
export function selectPlatform(f: Form, c: Capabilities, id: string): Form {
  const p = platformOf(c, id);
  if (!p) return f;
  return normalize({ ...f, platform: id, aspect: p.aspect, resolution: p.resolution, minutes: p.recommended_minutes }, c);
}

/** The price before the tap: started minutes (at least 1) times the resolution's multiplier, the same number the server charges. */
export function creditsFor(minutes: number, resolution: string, c: Capabilities): number {
  const mult = resolutionOf(c, resolution)?.credits_multiplier ?? 1;
  return Math.max(1, Math.min(c.lengths.max_minutes, Math.ceil(Math.round(minutes * 1e6) / 1e6))) * mult;
}

/** 4K chosen on a platform that does not show 4K: the server's sentence (a recommendation, never a block). */
export function fourKAdvice(f: Form, c: Capabilities): string | null {
  const r = resolutionOf(c, f.resolution);
  const p = platformOf(c, f.platform);
  return r && r.credits_multiplier > 1 && p && p.supports_4k === false && p.note_4k ? p.note_4k : null;
}

/** "15 s", "45 s", "1 min", "2 min": same abbreviations in English and Spanish (docs/I18N.md rule 7); 45초 / 45秒 in Korean and Japanese. */
export function lengthLabel(minutes: number): string {
  return minutes < 1 ? withUnit(Math.round(minutes * 60), "s") : withUnit(Number.isInteger(minutes) ? minutes : Math.round(minutes * 10) / 10, "min");
}

/** A soft limit of the platform ("TikTok videos can be longer"): true when the chosen length is above it. */
export function overPlatformLimit(f: Form, c: Capabilities): number | null {
  const p = platformOf(c, f.platform);
  return p?.max_minutes != null && f.minutes > p.max_minutes ? p.max_minutes : null;
}

/** The fields generate and brief accept next to the prompt. With no capabilities from the server nothing but the length is sent. */
export function buildOptions(f: Form, c: Capabilities, live: boolean, ctx?: LookContext): Record<string, unknown> {
  if (!live) return { target_minutes: f.minutes };
  return {
    platform: f.platform, aspect: f.aspect, resolution: f.resolution, captions: f.captions, language: f.language, target_minutes: f.minutes,
    ...(f.look !== "auto" && colorsApply(f.pick, c.looks) ? { theme: f.look } : {}),   // a look that is drawn on paper (Whiteboard) ignores Colors: a kept choice is not sent (R197)
    ...(c.looks ? lookRequest(f.pick, c.looks, ctx) : f.scenes !== "auto" ? { style: f.scenes } : {}),   // the picker replaces the older `style`: with it only look, cast, extras are sent
    ...(f.coldOpen === true ? { cold_open: true } : {}),   // never sent as false
    ...(f.watermark && c.watermark ? { watermark: { mode: f.watermark } } : {}),   // only when the person changed it for this video: otherwise the saved default applies
    ...brandRequest(c.brand, f.brand),   // the saved brand applies by default: only "off for this video" is ever sent
  };
}

// ---------------------------------------------------------------- the composer's summary pills and the length menu
/** Text of each of the three pills: For, Length, Look. */
export function pillValues(f: Form, c: Capabilities, otherLabel: string): { for: string; length: string; look: Look } {
  const p = platformOf(c, f.platform);
  return { for: p && p.id !== "other" ? p.label : otherLabel, length: lengthLabel(f.minutes), look: f.look };
}

/** Rows of the Length menu: each preset with its credit price, greyed over the platform's soft limit. */
export function lengthMenu(c: Capabilities, f: Pick<Form, "platform" | "resolution">): { minutes: number; credits: number; over: boolean; locked: { requires: string | null } | false }[] {
  const max = platformOf(c, f.platform)?.max_minutes ?? null;
  return c.lengths.presets.map((m) => ({ minutes: m, credits: creditsFor(m, f.resolution, c), over: max != null && m > max, locked: lengthLock(m, c.limits) }));
}

// ---------------------------------------------------------------- photos in a video (docs/PHOTOS.md): the generate body carries them
/** About 51 photos per minute fit (collages show several at once). Returns how many fit in `minutes`, and the shortest length that holds `n` photos in the presets. */
export const photoCapacity = (minutes: number): number => Math.floor(51 * minutes);
export function minutesForPhotos(n: number, c: Capabilities): number | null { return c.lengths.presets.find((m) => photoCapacity(m) >= n) ?? null; }

/** `media` (direct uploads of this video), `library_media` (My media: a plain id for a photo, `{id, start, sound}` for a video, whose 5 seconds and sound were chosen in Create) and `media_meta`
 *  (capture time and position per direct id), at most `maxVideoPhotos()` photos in all (the account's limit from the server). Each id once. */
export function mediaExtras(direct: string[], library: LibraryMediaEntry[], meta: Record<string, { taken?: string; lat?: number; lon?: number }> = {}): Record<string, unknown> {
  const max = maxVideoPhotos(), d = direct.slice(0, max), seen = new Set<string>();
  const l = library.filter((e) => { const id = libraryEntryId(e); if (d.includes(id) || seen.has(id)) return false; seen.add(id); return true; }).slice(0, Math.max(0, max - d.length));
  const m: Record<string, unknown> = {};
  for (const id of d) if (meta[id] && Object.keys(meta[id]).length) m[id] = meta[id];   // library photos already carry their date and place on the server
  return { ...(d.length ? { media: d } : {}), ...(l.length ? { library_media: l } : {}), ...(Object.keys(m).length ? { media_meta: m } : {}) };
}

// ---------------------------------------------------------------- saved choices (never the text)
const KEY = "vmk_create_defaults";
export function loadSaved(): Partial<Form> | null {
  try { const v = JSON.parse(localStorage.getItem(KEY) || "null"); return v && typeof v === "object" ? v : null; } catch { return null; }
}
export function saveChoices(f: Form): void {
  try { const { text: _t, ...rest } = f; localStorage.setItem(KEY, JSON.stringify(rest)); } catch { /* private mode */ }
}

import { parseReviewCredits } from "./creditConfirm";
import { isTemplateError, parseTemplateAnswer, parseTemplates } from "./templates";
import type { TemplateAnswer, TemplatesCaps } from "./templates";
import type { ReviewCredits } from "./creditConfirm";
import { brandRequest, parseBrandCaps } from "./brandKit";
import { parseUnderstood } from "./understood";
import type { UnderstoodLine } from "./understood";
import type { BrandCaps } from "./brandKit";

// ---------------------------------------------------------------- request check (brief)
export interface Question { id: string; text: string; options: { id: string; label: string }[]; allow_other?: boolean }
export type Answer = { id: string; option?: string; text?: string; skip?: boolean };
export type BriefOutcome =
  | { status: "ok"; brief?: Record<string, string>; note?: string; /** R398: the template's notes (`template_hard_kept`), only for a template request */ template?: TemplateAnswer; /** R340: the credits of this review and the token Create takes (only when the request carried `credits_for`) */ credits?: ReviewCredits; /** AI flow slice 5: the quiet "we understood" lines of this review (lib/understood.ts); absent on an older server or when nothing was understood in a non-default way */ understood?: UnderstoodLine[] }   // note: a look that was adapted (optional; never a reason to stop)
  | { status: "needs_credits"; needed: number; balance: number; credits?: ReviewCredits }   // R340: decided by the review, before any work
  | { status: "questions"; questions: Question[] }
  | { status: "not_supported"; message?: string; suggestion?: string; /** R314: "needs_media" = the request is about the person's own recording and nothing is attached */ reason?: string }
  | { status: "blocked"; message?: string }
  | { status: "template_error"; code: string; message?: string }   // R398: 400 template_*: the template of the request cannot be used (the page says why, inline)
  | { status: "paused"; message?: string; retryAfter?: number };

/** Parses the brief response; anything unexpected counts as ok with no brief (the check must never stop a request by itself failing). */
export function parseBrief(httpStatus: number, body: any): BriefOutcome {
  if (httpStatus === 429 && body?.status === "paused") return { status: "paused", message: body.message, retryAfter: typeof body.retry_after === "number" ? body.retry_after : undefined };
  if (body?.status === "questions" && Array.isArray(body.questions) && body.questions.length) {
    const questions: Question[] = body.questions.slice(0, 3).filter((q: any) => q && typeof q.id === "string" && typeof q.text === "string" && Array.isArray(q.options))
      .map((q: any) => ({ id: q.id, text: q.text, allow_other: q.allow_other === true, options: q.options.filter((o: any) => o && typeof o.id === "string" && typeof o.label === "string").slice(0, 5) }));
    if (questions.length) return { status: "questions", questions };
  }
  if (body?.status === "not_supported") {
    const suggestion = typeof body.suggestion === "string" && body.suggestion.trim() ? body.suggestion : undefined;   // an empty suggestion is not shown at all
    return { status: "not_supported", message: body.message, ...(suggestion ? { suggestion } : {}), ...(body.reason === "needs_media" ? { reason: "needs_media" } : {}) };
  }
  if (body?.status === "blocked") return { status: "blocked", message: body.message };
  if (httpStatus === 400 && isTemplateError(body?.code)) return { status: "template_error", code: body.code, ...(typeof body.message === "string" ? { message: body.message } : {}) };
  const tpl = parseTemplateAnswer(body?.template);
  const tplPart = tpl ? { template: tpl } : {};
  const note = typeof body?.note === "string" && body.note.trim() ? { note: body.note.trim().slice(0, 300) } : {};
  const rc = parseReviewCredits(body?.credits);
  if (body?.status === "needs_credits" && typeof body.needed === "number") return { status: "needs_credits", needed: Math.ceil(body.needed), balance: typeof body.balance === "number" ? body.balance : 0, ...(rc ? { credits: rc } : {}) };
  const credits = rc ? { credits: rc } : {};
  const und = body?.status === "ok" ? parseUnderstood(body.understood) : [];
  const understood = und.length ? { understood: und } : {};
  if (body?.status === "ok" && body.brief && typeof body.brief === "object") return { status: "ok", brief: body.brief, ...note, ...credits, ...tplPart, ...understood };
  return { status: "ok", ...(body?.status === "ok" ? { ...note, ...credits, ...tplPart, ...understood } : {}) };
}

/** The capabilities body as the form uses it. The newer parts (looks, plan limits) are read leniently: missing or malformed means "not offered", never an error. */
export interface VideoRecoveryCaps { available: boolean; max_resumes: number }
export function parseVideoRecoveryCaps(raw: any): VideoRecoveryCaps | undefined {
  if (!raw || typeof raw !== "object" || raw.available !== true) return undefined;
  const n = Number(raw.max_resumes);
  return { available: true, max_resumes: Number.isFinite(n) && n > 0 ? Math.floor(n) : 3 };
}
/** R426: `capabilities.visual_style` ({param, available, options}): the settings row `Style` is shown only when `available` is true. */
export interface VisualStyleCaps { available: true }
export function parseVisualStyleCaps(raw: any): VisualStyleCaps | undefined {
  return raw && typeof raw === "object" && raw.available === true ? { available: true } : undefined;
}
/** R341: `capabilities.motion_style` ({param, available, options}): the settings row `Motion: Calm / Dynamic` is shown only when `available` is true. */
export interface MotionStyleCaps { available: true }
export function parseMotionStyleCaps(raw: any): MotionStyleCaps | undefined {
  return raw && typeof raw === "object" && raw.available === true ? { available: true } : undefined;
}
/** R378: `capabilities.voice_polish` (free "Polish my voice": a typed `voice_polish` request field, only with the person's own recording). Shown only when the server says `available`; anything else: not offered. */
export interface VoicePolishCaps { available: true; tighten?: { available: true } }   // R388: `tighten` (typed `voice_polish_tighten`): the second, sub-switch, only when the server lists it
export function parseVoicePolishCaps(raw: any): VoicePolishCaps | undefined {
  return raw && typeof raw === "object" && raw.available === true ? { available: true, ...(raw.tighten && raw.tighten.available === true ? { tighten: { available: true as const } } : {}) } : undefined;
}
/** R392: `capabilities.soften` (free, Experimental "Soften skin": a typed `soften` request field, only with the person's own recording). Shown only when the server says `available`; anything else: not offered. */
export interface SoftenCaps { available: true }
export function parseSoftenCaps(raw: any): SoftenCaps | undefined {
  return raw && typeof raw === "object" && raw.available === true ? { available: true } : undefined;
}
/** R407: `prompt_max_chars` and `paste_to_file_chars` of the capabilities (positive whole numbers only; anything else: the built-in fallback applies). */
export const DEFAULT_PROMPT_MAX = 10000, DEFAULT_PASTE_TO_FILE = 5000;
export function parsePromptCaps(b: any): { prompt_max?: number; paste_to_file?: number } {
  const ok = (n: any) => typeof n === "number" && Number.isInteger(n) && n >= 1000 && n <= 100000;
  return { ...(ok(b?.prompt_max_chars) ? { prompt_max: b.prompt_max_chars } : {}), ...(ok(b?.paste_to_file_chars) ? { paste_to_file: b.paste_to_file_chars } : {}) };
}
export function parseCapabilities(b: any): Capabilities | null {
  if (!Array.isArray(b?.aspects) || !Array.isArray(b?.resolutions) || !b?.lengths?.presets?.length) return null;
  const limits = parseLengthLimits(b.lengths), plans = parsePlanState(b);
  setPhotoLimit(b.max_photos, b.plan_max_photos);   // every path that reads the capabilities (network or the copy on this device) sets the one photo limit of the page
  return {
    aspects: b.aspects, resolutions: b.resolutions, platforms: Array.isArray(b.platforms) ? b.platforms : [], languages: Array.isArray(b.languages) ? b.languages : [], lengths: b.lengths,
    max_photos: b.max_photos, plan_max_photos: typeof b.plan_max_photos === "number" ? b.plan_max_photos : undefined, intake: b.intake !== false, ...parsePromptCaps(b), deck: parseDeckCaps(b.deck), ...(parseDocCaps(b.documents) ? { documents: parseDocCaps(b.documents)! } : {}), ...(parseWebCaps(b.web_address) ? { web_address: parseWebCaps(b.web_address)! } : {}), watermark: parseWatermarkCaps(b.watermark), ...(parseBrandCaps(b.brand) ? { brand: parseBrandCaps(b.brand) } : {}),
    looks: parseLooks(b.looks, b.looks_with_media === true), ...(parseBackdrop(b.looks) ? { backdrop: parseBackdrop(b.looks) } : {}), ...(parseExperimental(b.experimental) ? { experimental: parseExperimental(b.experimental) } : {}), ...(limits.planMaxSeconds != null || limits.locked.length ? { limits } : {}), ...(plans.plan || plans.free ? { plans } : {}), dictation: parseDictationCaps(b.dictation),
    video_upload: parseVideoUploadCaps(b.video_upload), ...(parseVisualStyleCaps(b.visual_style) ? { visual_style: parseVisualStyleCaps(b.visual_style) } : {}), ...(parseMotionStyleCaps(b.motion_style) ? { motion_style: parseMotionStyleCaps(b.motion_style) } : {}), ...(parseVoicePolishCaps(b.voice_polish) ? { voice_polish: parseVoicePolishCaps(b.voice_polish) } : {}), ...(parseSoftenCaps(b.soften) ? { soften: parseSoftenCaps(b.soften) } : {}), ...(parseSoundCaps(b.voice, b.music) ? { sound: parseSoundCaps(b.voice, b.music) } : {}), video_recovery: parseVideoRecoveryCaps(b.video_recovery), first_video: parseFirstVideoCaps(b.first_video), ...(parseTemplates(b.templates) ? { templates: parseTemplates(b.templates)! } : {}), ...(parseConsentStatus(b.ai_consent) ? { aiConsent: parseConsentStatus(b.ai_consent)! } : {}), ...(b.quote === true ? { quote: true } : {}), pricing: parsePricing(b.pricing),
  };
}

/** How many fresh server answers this page got (any caller): a late failure of one load is never shown over a screen another call has answered (R218). */
let freshCapsAnswers = 0;
export const freshCapsCount = (): number => freshCapsAnswers;

/** One request for the capabilities that says why it failed (R218: a `CapsError` with "connection", "server" or "signin"). A 401 refreshes the token once and asks again. A good answer is kept on this device for this account and language. */
export async function fetchCapabilities(): Promise<Capabilities> {
  const { caps, body, userId } = await requestCaps<Capabilities>({
    auth: getAuthorizationHeader,
    refresh: refreshAuthorizationNow,
    get: (userId, Authorization) => fetch(apiGateway.capabilities(userId), { headers: { Authorization, ...currentLocaleHeaders() } }),
    parse: parseCapabilities,
  });
  freshCapsAnswers++;
  aiConsent.adoptIfUnknown(caps.aiConsent ?? null);   // R269: the consent status rides along with the options: no extra call (a call's own answer is newer than this one)
  saveCapsCache(capsStore(), userId, getLocale(), body);
  return caps;
}

/** The capabilities, or null when they could not be had (the other pages ask this way; Create uses `fetchCapabilities` through the loader and says why). */
export async function getCapabilities(): Promise<Capabilities | null> {
  try { return await fetchCapabilities(); } catch { return null; }
}

const capsStore = (): KV | null => { try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; } };

/** The copy of the last good answer kept on this device for this account and language (already parsed), or null. */
export async function cachedCapabilities(): Promise<Capabilities | null> {
  try {
    const { userId } = await getAuthorizationHeader();
    const raw = userId ? readCapsCache(capsStore(), userId, getLocale()) : null;
    return raw ? parseCapabilities(JSON.parse(raw)) : null;
  } catch { return null; }
}

/** The key of one Create: the same text, options (length and resolution included), clips and brief keep the request id after a lost answer; any other length is a new request. */
export function requestKey(text: string, sent: Record<string, unknown>, brief?: Record<string, string> | null): string { return JSON.stringify([text, sent, brief ?? null]); }

/** The request check. Called when the person taps Create, before generate. Any failure or a response slower than 8 s is "ok, no brief". `extra` is `videoAssetsExtra(...)`: the READY clip ids as `video_assets` (nothing when there are none), the same ids and cap as generate.
 *  `mediaCount` is how many PHOTOS are attached (direct and from My media): the server reads "my own pictures are the brief" from it (no clarifying question, a photo look), so a constant 0 asked questions the photos already answered. */
export async function checkRequest(prompt: string, options: Record<string, unknown>, answers: Answer[], extra: Record<string, unknown> = {}, mediaCount = 0): Promise<BriefOutcome> {
  try {
    const { Authorization, userId } = await getAuthorizationHeader();
    if (!userId) return { status: "ok" };
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 8000);
    try {
      const res = await fetch(apiGateway.brief(userId), { method: "POST", signal: ctl.signal, headers: { "Content-Type": "application/json", Authorization, ...currentLocaleHeaders() }, body: JSON.stringify({ prompt, options, media_count: Number.isFinite(mediaCount) ? Math.max(0, Math.floor(mediaCount)) : 0, ...extra, answers }) });
      let body: any = {};
      try { body = await res.json(); } catch { /* not json */ }
      if (!res.ok && res.status !== 429) return body?.status === "blocked" ? parseBrief(200, body) : { status: "ok" };
      return parseBrief(res.status, body);
    } finally { clearTimeout(timer); }
  } catch {
    return { status: "ok" };
  }
}
