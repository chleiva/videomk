// R406, "A word or name is wrong" (docs/FIX_A_WORD_R406.md): the person gives wrong -> right on a finished video; the server changes the text everywhere it is shown (captions, board labels, titles,
// narration of a voiced video) and re-renders only what changed. One call: POST /users/{u}/videos/{v}/edits with the op `fix_word` (preview = `quote: true`, nothing is written or charged).
// Types and pure helpers first (tested in fixWord.test.ts); the network calls below.
import { getAuthorizationHeader } from "./auth";
import { apiGateway } from "./config";
import { currentLocaleHeaders } from "./i18n";

export const MAX_TERM = 40;

/** Where the word was found, by kind (the server counts places, not word rows). */
export type Places = Partial<Record<"captions" | "board" | "titles" | "narration" | "cards" | "other", number>>;

export interface FixPreview {
  rev: number;                 // the revision the preview was made on: send it back with the confirm
  wrong: string; right: string;
  total: number; places: Places;
  free: boolean;               // no credits for this fix
  freeLeft: number; freePerVideo: number;
  credits: number; token: string | null;   // the price of a fix that is not free (a quote token, as for any edit)
  revoiceLines: number;        // voiced videos: lines that are spoken again (the voice is asked again only if the spoken form changes)
  audioKept: boolean;          // true: the recording's own sound is unchanged (only text on screen changes)
  warnings: string[];          // e.g. "dub_not_changed": a translated voice keeps saying it as before
}

export class FixError extends Error {
  constructor(public status: number, public code: string, message: string, public overflow?: { where: string; limit: number; text: string }[]) { super(message); }
}

/** The same checks as the server (the server decides; this saves a round trip): letters (any language), digits, space, hyphen, apostrophe, full stop; 1 to MAX_TERM characters; at least one letter. Returns an error key or null. */
export function validateTerm(raw: string): "fix.err_empty" | "fix.err_chars" | "fix.err_long" | null {
  const s = raw.normalize("NFC").trim().replace(/\s+/g, " ");
  if (!s) return "fix.err_empty";
  if ([...s].length > MAX_TERM) return "fix.err_long";
  if (!/^[\p{L}\p{N} .'’-]+$/u.test(s) || !/\p{L}/u.test(s) || /\.\./.test(s) || /http|www\./i.test(s)) return "fix.err_chars";
  return null;
}

/** Accent- and case-insensitive equality (the server treats Matías, MATÍAS and matias as one word). */
export function sameWord(a: string, b: string): boolean {
  const f = (x: string) => x.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
  return f(a) === f(b);
}

/** The sheet can confirm when both words pass and the two are different. */
export function canPreview(wrong: string, right: string): boolean {
  return validateTerm(wrong) === null && validateTerm(right) === null && wrong.trim() !== right.trim();
}

const ORDER: (keyof Places)[] = ["captions", "board", "titles", "narration", "cards", "other"];

/** "12 places: 9 in captions, 2 in board text, 1 in titles", from the server's counts. `tr` is the app's translate function. */
export function placesLine(total: number, places: Places, tr: (key: string, params?: Record<string, string | number>) => string): string {
  const parts = ORDER.filter((k) => (places[k] ?? 0) > 0).map((k) => tr(`fix.in_${k}`, { n: places[k] as number }));
  return `${tr("fix.places", { n: total })}${parts.length ? `: ${parts.join(", ")}` : ""}`;
}

export function parsePreview(b: any): FixPreview | null {
  const f = b?.fix_word;
  if (!f || typeof f !== "object" || typeof f.total !== "number") return null;
  const q = b.edit_quote ?? {};
  return {
    rev: typeof b.rev === "number" ? b.rev : 0, wrong: String(f.wrong ?? ""), right: String(f.right ?? ""), total: f.total, places: f.places && typeof f.places === "object" ? f.places : {},
    free: f.free !== false, freeLeft: Number(f.free_left ?? 0), freePerVideo: Number(f.free_per_video ?? 0),
    credits: Number(q.credits ?? 0), token: typeof q.token === "string" ? q.token : null,
    revoiceLines: Number(f.revoice?.lines ?? 0), audioKept: f.kind === "recording" || f.spoken_same === true, warnings: Array.isArray(f.warnings) ? f.warnings.map(String) : [],
  };
}

async function post(videoId: string, body: Record<string, unknown>): Promise<any> {
  const { Authorization, userId } = await getAuthorizationHeader();
  if (!userId) throw new FixError(401, "unauthorized", "Sign in");
  const res = await fetch(apiGateway.edits(userId, videoId), { method: "POST", headers: { Authorization, "Content-Type": "application/json", ...currentLocaleHeaders() }, body: JSON.stringify(body), cache: "no-store" });
  let data: any = {};
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new FixError(res.status, String(data.code ?? "error"), String(data.message ?? ""), Array.isArray(data.overflow) ? data.overflow : undefined);
  return data;
}

/** Step 1: how many places would change, and what it costs. Writes nothing, charges nothing. */
export async function previewFix(videoId: string, wrong: string, right: string): Promise<FixPreview> {
  const p = parsePreview(await post(videoId, { ops: [{ op: "fix_word", wrong, right }], mode: "final", quote: true }));
  if (!p) throw new FixError(500, "error", "");
  return p;
}

/** Step 2: do it. `rev` and `token` are the preview's (a fix that is not free needs the token). `remember`: save the pair for the person's future videos (off unless the person turned it on). */
export async function confirmFix(videoId: string, p: FixPreview, remember: boolean): Promise<{ rev: number; remembered: boolean }> {
  const b = await post(videoId, { base_rev: p.rev, ops: [{ op: "fix_word", wrong: p.wrong, right: p.right, ...(remember ? { remember: true } : {}) }], mode: "final", ...(p.token ? { price_token: p.token } : {}) });
  return { rev: Number(b.rev ?? 0), remembered: b.fix_word?.remembered === true };
}

/** Undo the last fix: a new revision with the old text; free; the cached pictures are reused. */
export async function undoFix(videoId: string, rev: number): Promise<number> {
  const b = await post(videoId, { base_rev: rev, ops: [{ op: "fix_word_undo" }], mode: "final" });
  return Number(b.rev ?? 0);
}

/** The person's saved spellings (library summary `spellings`) and their deletion (library prefs). */
export interface SavedSpelling { wrong: string; right: string }
export const parseSpellings = (b: any): SavedSpelling[] => (Array.isArray(b?.spellings) ? b.spellings.filter((x: any) => typeof x?.wrong === "string" && typeof x?.right === "string") : []);
