// R407 / R408: text documents as script or notes (docs/REFERENCE_DOCUMENTS_R404.md slice 1) and the paste that becomes an attached text file (docs/PROMPT_PASTE_ATTACH_R407.md).
// Pure functions (tested in docs.test.ts); Composer.tsx does the effects. The server decides the role of a PDF after reading it; nothing here looks inside a file.
import type { DocCaps } from "./create";
import { extensionOf } from "./deck";
import type { DeckFormat, PickResult } from "./deck";

/** Types the server reads as script or notes (a PDF is listed in `caps.formats` too: its role is decided after reading). */
export const DOC_EXTS = ["docx", "txt", "md", "rtf"] as const;
/** Recognised but not readable: the calm "save it as Word or PDF" line (R404 section 6). */
export const DOC_UNSUPPORTED = ["doc", "odt", "pages", "wps"];
export const DOC_MIME: Record<string, string> = {
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", txt: "text/plain", md: "text/markdown", rtf: "application/rtf", pdf: "application/pdf",
};

/** Is this file a document the server can read as script or notes (by extension, or by MIME when the extension is missing)? Only when the server lists documents. */
export function isDocFile(f: { name: string; type?: string }, caps: DocCaps | undefined): boolean {
  if (!caps) return false;
  const ext = extensionOf(f.name);
  if (ext) return (caps.formats as string[]).includes(ext) || DOC_UNSUPPORTED.includes(ext);
  const mime = (f.type || "").toLowerCase();
  return (caps.formats as string[]).some((x) => DOC_MIME[x] === mime);
}

/** `accept` additions for the one attach control: the document types the server lists. */
export function docAccept(caps: DocCaps | undefined): string[] {
  return caps ? caps.formats.flatMap((f) => [`.${f}`, DOC_MIME[f]]).filter(Boolean) : [];
}

export type DocPick = { ok: true; format: string } | { ok: false; problem: "empty" | "too_large" | "unsupported" };

/** Local checks before upload (the server checks again, by content). */
export function checkDocFile(file: { name: string; size: number; type?: string }, caps: DocCaps): DocPick {
  const ext = extensionOf(file.name);
  const byExt = (caps.formats as string[]).includes(ext) ? ext : "";
  const byMime = !ext ? (caps.formats as string[]).find((x) => DOC_MIME[x] === (file.type || "").toLowerCase()) ?? "" : "";
  const fmt = byExt || byMime;
  if (!fmt) return { ok: false, problem: "unsupported" };
  if (file.size <= 0) return { ok: false, problem: "empty" };
  if (file.size > caps.max_mb * 1024 * 1024 && fmt !== "pdf") return { ok: false, problem: "too_large" };
  return { ok: true, format: fmt };
}

/** The server's error code (or a local problem) to the i18n key of its calm sentence and whether choosing another file is the way on. */
export function docProblemKey(code: string): string {
  switch (code) {
    case "doc_too_large": case "too_large": case "deck_too_large": return "deck.doc.err.too_large";
    case "doc_no_text": return "deck.doc.err.no_text";
    case "doc_empty": case "empty": return "deck.doc.err.empty";
    case "doc_encrypted": case "deck_encrypted": return "deck.doc.err.encrypted";
    case "doc_macro": case "deck_macro": return "deck.doc.err.macro";
    case "doc_unsafe": case "deck_unsafe": return "deck.doc.err.unsafe";
    case "doc_corrupt": case "deck_corrupt": return "deck.doc.err.corrupt";
    case "doc_unsupported": case "unsupported": case "deck_unsupported": return "deck.doc.err.unsupported";
    case "poll_timeout": return "deck.err.slow";
    case "upload_failed": return "deck.err.upload_failed";
    case "too_many_decks": return "deck.err.too_many_decks";
    case "auth": return "api.session_expired";
    default: return "deck.err.network";
  }
}

// ---------------------------------------------------------------- paste becomes an attached text file
/** The paste threshold when the server does not say (capabilities.paste_to_file_chars). */
export const PASTED_NAME = "pasted-text.txt";

/** Should this paste become an attached file? Only plain text longer than the threshold, and only when the server offers documents. The text already in the box is kept as it is. */
export function shouldConvertPaste(pasted: string, threshold: number, docsOffered: boolean): boolean {
  return docsOffered && pasted.replace(/\s+/g, " ").trim().length > threshold;
}

/** The text as a file the server reads like any .txt (UTF-8, no BOM). */
export function pastedFile(text: string): File {
  return new File([text], PASTED_NAME, { type: "text/plain" });
}

export const isPastedFile = (name: string) => name === PASTED_NAME;

/** The first part of a text for the chip's preview (whitespace collapsed, cut at a word, never more than `n` characters plus an ellipsis). */
export function previewOf(text: string, n = 360): string {
  const t = text.replace(/\s+/g, " ").trim();
  if (t.length <= n) return t;
  const cut = t.slice(0, n), sp = cut.lastIndexOf(" ");
  return (sp > n * 0.6 ? cut.slice(0, sp) : cut) + "…";
}

/** What the paste leaves in the box: the person's own text from before the paste (the prompt stays short for their own instruction). */
export function afterPaste(before: string, selStart: number, selEnd: number): string {
  return before.slice(0, selStart) + before.slice(selEnd);
}

// ---------------------------------------------------------------- the request
export type DocMode = "auto" | "verbatim" | "brief";
export interface DocRef { id: string; role: "reference"; mode: DocMode }
/** The typed `documents` field for quote and generate. `mode: "auto"` lets the server decide (the person's words, else the story from the text). */
export function documentsField(doc: { id: string } | null, mode: DocMode): { documents?: DocRef[] } {
  return doc ? { documents: [{ id: doc.id, role: "reference", mode }] } : {};
}

/** The checker the document slot's journey uses (`useDeck(caps, docCheck)`): its caps are the document limits dressed as deck limits (`max_slides` = pages). */
export function docCheck(file: { name: string; size: number; type?: string }, caps: { formats: string[]; max_mb: number; max_slides: number }): PickResult {
  const r = checkDocFile(file, { formats: caps.formats, max_mb: caps.max_mb, max_pages: caps.max_slides, max_chars: 0 });
  return r.ok ? { ok: true, format: r.format as DeckFormat } : { ok: false, problem: r.problem };
}
