// R371: ONE attach control. A file picked, dropped or pasted is routed by TYPE: pictures and videos to the media flow, a presentation to the deck flow.
// Pure functions (tested in attachRoute.test.ts); Composer.tsx does the effects.
import type { DeckCaps, DocCaps } from "./create";
import { extensionOf } from "./deck";
import { docAccept, isDocFile } from "./docs";

const DECK_MIME: Record<string, string> = { pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation", pdf: "application/pdf" };
/** Formats that are NOT accepted but are recognised, so the person gets the calm "export it first" line instead of a silent photo failure. */
const LEGACY = ["ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx"];

/** Is this file a presentation (by its extension, or the PowerPoint / PDF MIME type when the extension is missing)? Only when the server offers presentations. */
export function isDeckFile(f: { name: string; type?: string }, caps: DeckCaps | undefined, docs?: DocCaps): boolean {
  if (!caps) return false;
  const ext = extensionOf(f.name);
  // R408: where the server reads documents, a PDF is NOT a presentation until the server has read it (page shape, words, producer): the old rule called every PDF a deck, which asked
  // "A presentation is its own video ... which should we use?" for a text PDF attached with photos. A .pptx is still always a presentation.
  if (docs && (ext === "pdf" || (!ext && (f.type || "").toLowerCase() === DECK_MIME.pdf))) return false;
  if ((caps.formats as string[]).includes(ext) || LEGACY.includes(ext)) return true;
  const mime = (f.type || "").toLowerCase();
  return !ext && (caps.formats as string[]).some((x) => DECK_MIME[x] === mime);
}

/**
 * R511 (owner, 4 Dec 2026): the attach rows are named by WHAT they bring, the same words as the phones ("Photos and videos", "Documents", "My VideoMK media"). The web has ONE file
 * chooser for everything, so its first row names what that chooser takes: "Photos, videos and documents", or less when the server offers less (docs/ATTACH_MENU_R511.md).
 */
export function uploadLabelKey(videosOffered: boolean, docsOffered: boolean): string {
  if (videosOffered) return docsOffered ? "cx.menu.upload" : "cx.menu.upload_media";
  return docsOffered ? "cx.menu.upload_photos_docs" : "cx.menu.upload_photos";
}

/** The `accept` attribute of the ONE file input: pictures, videos (when offered) and the presentation types the server lists. */
export function attachAccept(videosOffered: boolean, caps: DeckCaps | undefined, docs?: DocCaps): string {
  const media = videosOffered ? "image/*,video/*" : "image/*";
  const deck = caps ? caps.formats.flatMap((f) => [`.${f}`, DECK_MIME[f]]).filter(Boolean) : [];
  return [...new Set([media, ...deck, ...docAccept(docs)])].join(",");
}

export interface Routed {
  media: File[];
  /** the presentation to use (the last one when several came: it replaces the earlier ones) */
  deck: File | null;
  /** more than one presentation came in this selection */
  extraDecks: number;
  /** R408: documents (text files, and PDFs the server reads first): the last one is used */
  docs: File[];
}

export function routeFiles(list: File[], caps: DeckCaps | undefined, docs?: DocCaps): Routed {
  const media: File[] = [], decks: File[] = [], texts: File[] = [];
  for (const f of list) (isDeckFile(f, caps, docs) ? decks : isDocFile(f, docs) ? texts : media).push(f);
  return { media, deck: decks.length ? decks[decks.length - 1] : null, extraDecks: Math.max(0, decks.length - 1), docs: texts };
}

/** What to do with a selection, given what is already attached. One answer, never silent. */
export type Plan =
  | { k: "media"; files: File[] }                                  // no presentation: exactly as before
  | { k: "deck"; file: File; replaced: boolean }                   // a presentation alone (replaces the one already there)
  | { k: "ask"; file: File; media: File[] }                        // a presentation together with photos/videos: ask which to use
  | { k: "blocked_by_media"; file: File }                          // a presentation while photos/videos are already attached
  | { k: "deck_blocks_media"; n: number }                         // photos/videos while a presentation is in place (the presentation is its own video)
  | { k: "doc"; file: File; media: File[]; replaced: boolean }    // R408: a document (script or notes): never a question, never blocks photos; the media in the same selection go in as usual
  | { k: "doc_blocked_by_deck"; media: File[] };                  // R408: a document while a presentation is in place (one source of words per video in this slice): one calm line, the media still go in

export function planFiles(list: File[], caps: DeckCaps | undefined, now: { attached: number; deckActive: boolean; docActive?: boolean }, docs?: DocCaps): Plan {
  const r = routeFiles(list, caps, docs);
  if (!r.deck && r.docs.length) return now.deckActive ? { k: "doc_blocked_by_deck", media: r.media } : { k: "doc", file: r.docs[r.docs.length - 1], media: r.media, replaced: now.docActive === true };
  if (!r.deck) return now.deckActive && r.media.length ? { k: "deck_blocks_media", n: r.media.length } : { k: "media", files: r.media };
  if (r.media.length) return now.attached > 0 || now.deckActive ? { k: "deck_blocks_media", n: r.media.length } : { k: "ask", file: r.deck, media: r.media };
  if (now.attached > 0) return { k: "blocked_by_media", file: r.deck };
  return { k: "deck", file: r.deck, replaced: now.deckActive };
}
