// R371: ONE attach control. A file picked, dropped or pasted is routed by TYPE: pictures and videos to the media flow, a presentation to the deck flow.
// Pure functions (tested in attachRoute.test.ts); Composer.tsx does the effects.
import type { DeckCaps } from "./create";
import { extensionOf } from "./deck";

const DECK_MIME: Record<string, string> = { pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation", pdf: "application/pdf" };
/** Formats that are NOT accepted but are recognised, so the person gets the calm "export it first" line instead of a silent photo failure. */
const LEGACY = ["ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx"];

/** Is this file a presentation (by its extension, or the PowerPoint / PDF MIME type when the extension is missing)? Only when the server offers presentations. */
export function isDeckFile(f: { name: string; type?: string }, caps: DeckCaps | undefined): boolean {
  if (!caps) return false;
  const ext = extensionOf(f.name);
  if ((caps.formats as string[]).includes(ext) || LEGACY.includes(ext)) return true;
  const mime = (f.type || "").toLowerCase();
  return !ext && (caps.formats as string[]).some((x) => DECK_MIME[x] === mime);
}

/** The `accept` attribute of the ONE file input: pictures, videos (when offered) and the presentation types the server lists. */
export function attachAccept(videosOffered: boolean, caps: DeckCaps | undefined): string {
  const media = videosOffered ? "image/*,video/*" : "image/*";
  const deck = caps ? caps.formats.flatMap((f) => [`.${f}`, DECK_MIME[f]]).filter(Boolean) : [];
  return [media, ...deck].join(",");
}

export interface Routed {
  media: File[];
  /** the presentation to use (the last one when several came: it replaces the earlier ones) */
  deck: File | null;
  /** more than one presentation came in this selection */
  extraDecks: number;
}

export function routeFiles(list: File[], caps: DeckCaps | undefined): Routed {
  const media: File[] = [], decks: File[] = [];
  for (const f of list) (isDeckFile(f, caps) ? decks : media).push(f);
  return { media, deck: decks.length ? decks[decks.length - 1] : null, extraDecks: Math.max(0, decks.length - 1) };
}

/** What to do with a selection, given what is already attached. One answer, never silent. */
export type Plan =
  | { k: "media"; files: File[] }                                  // no presentation: exactly as before
  | { k: "deck"; file: File; replaced: boolean }                   // a presentation alone (replaces the one already there)
  | { k: "ask"; file: File; media: File[] }                        // a presentation together with photos/videos: ask which to use
  | { k: "blocked_by_media"; file: File }                          // a presentation while photos/videos are already attached
  | { k: "deck_blocks_media"; n: number };                         // photos/videos while a presentation is in place (the presentation is its own video)

export function planFiles(list: File[], caps: DeckCaps | undefined, now: { attached: number; deckActive: boolean }): Plan {
  const r = routeFiles(list, caps);
  if (!r.deck) return now.deckActive && r.media.length ? { k: "deck_blocks_media", n: r.media.length } : { k: "media", files: r.media };
  if (r.media.length) return now.attached > 0 || now.deckActive ? { k: "deck_blocks_media", n: r.media.length } : { k: "ask", file: r.deck, media: r.media };
  if (now.attached > 0) return { k: "blocked_by_media", file: r.deck };
  return { k: "deck", file: r.deck, replaced: now.deckActive };
}
