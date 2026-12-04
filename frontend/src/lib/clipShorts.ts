// "Make shorts" from a creator's own recording (docs/CLIP_SHORTS.md, W3.3). Pure functions: tested in clipShorts.test.ts.
//
// The server (POST videos/quote {shorts_of}; knob clip_shorts_on) proposes up to five moments of a finished recording-led video, each 20 to 60 s on whole sentences, with a
// title and a one-line reason. The creator ticks the ones to make; each becomes its own 9:16 video: the recording itself shown whole, its own sound, the words as captions.
// The price is the server's: each clip carries its credits and a make adds the selection's credits once (`select_credits`).

export interface ShortClip { id: string; startS: number; endS: number; seconds: number; title: string; why: string; hook: number; credits: number; previewT: number | null }
export type ShortsOffer =
  | { status: "available"; videoId: string }
  | { status: "ready"; videoId: string; clips: ShortClip[]; selectCredits: number; balance: number; unlimited: boolean }
  | { status: "none"; videoId: string; reason: string };
export type ShortsStart =
  | { ok: true; videos: { videoId: string; clip: string }[]; credits: number; stopped: string | null }
  | { ok: false; kind: "price"; credits: number }
  | { ok: false; kind: "credits"; needed: number; balance: number }
  | { ok: false; kind: "gone" | "error" | "off" };

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
export const MAX_DEFAULT_TICKED = 2;   // the first ticks: the strongest moments, never all five (each short is paid)
const STRONG_HOOK = 70;

function clip(v: any): ShortClip | null {
  const id = str(v?.id), s = num(v?.start_s), e = num(v?.end_s), credits = num(v?.credits);
  if (!/^c\d+$/.test(id) || s === null || e === null || e <= s || credits === null || credits < 1) return null;
  const title = str(v.title).trim();
  if (!title) return null;
  const p = num(v.preview_t);
  return { id, startS: s, endS: e, seconds: num(v.seconds) ?? Math.round((e - s) * 100) / 100, title, why: str(v.why).trim(), hook: Math.max(0, Math.min(100, num(v.hook) ?? 0)),
    credits: Math.ceil(credits), previewT: p !== null && p >= 0 ? p : null };
}

/** The server's answer, or null (knob off, an older server, a video that cannot give shorts, anything unreadable): the page then shows nothing at all. */
export function parseShorts(body: any): ShortsOffer | null {
  const s = body?.shorts;
  if (!s || typeof s !== "object" || typeof s.video_id !== "string" || !s.video_id) return null;
  if (s.status === "available") return { status: "available", videoId: s.video_id };
  if (s.status === "none") return { status: "none", videoId: s.video_id, reason: str(s.reason) || "not_found" };
  if (s.status !== "ready") return null;
  const clips = (Array.isArray(s.clips) ? s.clips : []).map(clip).filter((c: ShortClip | null): c is ShortClip => c !== null);
  if (!clips.length) return { status: "none", videoId: s.video_id, reason: "not_found" };
  return { status: "ready", videoId: s.video_id, clips, selectCredits: Math.max(0, Math.ceil(num(s.select_credits) ?? 0)), balance: num(s.balance) ?? 0, unlimited: s.unlimited === true };
}

/** The clips ticked when the list opens: the strong ones (hook >= 70) in the server's order (best first), at most MAX_DEFAULT_TICKED; at least the first. */
export function defaultTicked(clips: ShortClip[]): string[] {
  const strong = clips.filter((c) => c.hook >= STRONG_HOOK).slice(0, MAX_DEFAULT_TICKED).map((c) => c.id);
  return strong.length ? strong : clips.slice(0, 1).map((c) => c.id);
}

/** What a make of the ticked clips costs: their credits plus the selection's once (0 when nothing is ticked). Exactly the server's common/clip_shorts.price. */
export function totalCredits(offer: { clips: ShortClip[]; selectCredits: number }, ticked: string[]): number {
  const chosen = offer.clips.filter((c) => ticked.includes(c.id));
  return chosen.length ? chosen.reduce((n, c) => n + c.credits, 0) + offer.selectCredits : 0;
}

/** The ticked ids in the server's order (the order the shorts are made in). */
export function orderedTicked(clips: ShortClip[], ticked: string[]): string[] {
  return clips.filter((c) => ticked.includes(c.id)).map((c) => c.id);
}

/** 0:42 · 1:05 · 12:03 (a length or a place in the recording). */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** The answer of POST videos/generate {shorts}. */
export function shortsOutcome(status: number, body: any): ShortsStart {
  if (status === 202 && Array.isArray(body?.videos) && body.videos.length) {
    const videos = body.videos.filter((v: any) => typeof v?.video_id === "string").map((v: any) => ({ videoId: v.video_id, clip: str(v.clip) }));
    if (videos.length) return { ok: true, videos, credits: num(body.credits) ?? 0, stopped: str(body.stopped) || null };
  }
  if (status === 409 && body?.code === "price_changed" && num(body.credits)) return { ok: false, kind: "price", credits: Math.ceil(body.credits) };
  if (status === 402) return { ok: false, kind: "credits", needed: num(body?.needed) ?? 0, balance: num(body?.balance) ?? 0 };
  if (status === 409 && body?.reason === "off") return { ok: false, kind: "off" };
  if (status === 409 || status === 404) return { ok: false, kind: "gone" };
  return { ok: false, kind: "error" };
}
