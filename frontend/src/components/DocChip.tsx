// R407 / R408: the attached text of a video (a pasted text, a .txt/.md/.rtf/.docx, or a PDF that reads as text) as ONE quiet chip in the Create sheet: what it is, how it will be used, a switch
// between "Use as script" (narrate as written) and "Use as notes" (tell the story from it), preview, edit (a pasted text), remove. Nothing here blocks Create and nothing asks a question: the
// defaults just work (the text is the story, the photos are the pictures). The journey (upload, read, status) is `useDeck` with the document types (lib/deck.ts).
import { useEffect, useRef, useState } from "react";
import { Icon, Spinner } from "./ui";
import type { DeckState } from "../lib/deck";
import { docProblemKey, isPastedFile, previewOf } from "../lib/docs";
import type { DocMode } from "../lib/docs";
import { useLocale } from "../lib/useLocale";

export interface DocChipProps {
  state: DeckState;
  /** the pasted text (kept in memory for the preview and the edit); null for a file the person chose */
  pasted: { text: string } | null;
  /** the first part of a plain text file, read in the browser for the preview; null when there is none (Word, PDF) */
  preview: string | null;
  /** what the person chose; "auto" shows the server's reading (`resolved`) */
  mode: DocMode;
  /** the mode the server decided for this request (the quote), or null before the first quote */
  resolved: "verbatim" | "brief" | null;
  onMode: (m: DocMode) => void;
  /** a PDF the server read as slides too can be used as slides (not with photos attached) */
  canSlides: boolean;
  onSlides: () => void;
  onRemove: () => void;
  onRetry: () => void;
  onChooseOther: () => void;
  onKeepWaiting: (id: string) => void;
  /** the edited pasted text: the new text goes through the same journey (read again) */
  onSaveText: (text: string) => void;
}

export default function DocChip(p: DocChipProps) {
  const { t } = useLocale();
  const root = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<"" | "preview" | "edit">("");
  const [draft, setDraft] = useState(p.pasted?.text ?? "");
  const first = useRef(true);
  useEffect(() => { setDraft(p.pasted?.text ?? ""); setOpen(""); }, [p.pasted?.text]);
  // the button that was pressed disappears with each step: move focus to the new state (a keyboard or screen reader user is never lost)
  useEffect(() => { if (first.current) { first.current = false; return; } if (p.state.k !== "uploading") root.current?.focus(); }, [p.state.k]);
  const s = p.state;
  const shown: DocMode = p.mode === "auto" ? (p.resolved ?? "brief") : p.mode;

  if (s.k === "idle") return null;
  if (s.k === "uploading") {
    return (
      <section className="deck doc-chip" aria-label={t("deck.doc.reading")}>
        <div className="deck-card" ref={root} tabIndex={-1}>
          <div className="deck-file"><span className="deck-icon"><Icon name="slides" size={22} /></span><strong>{t("deck.uploading", { name: p.pasted ? t("deck.doc.pasted", { n: p.pasted.text.length.toLocaleString(), c: p.pasted.text.length }) : s.name })}</strong></div>
          <div className="deck-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={s.pct} aria-label={t("deck.progress", { pct: s.pct })} style={{ ["--p" as any]: `${s.pct}%` }}><i /></div>
          <div className="deck-actions"><button type="button" className="btn btn-line btn-sm" onClick={p.onRemove}>{t("deck.cancel")}</button></div>
        </div>
      </section>
    );
  }
  if (s.k === "processing") {
    return (
      <section className="deck doc-chip" aria-label={t("deck.doc.reading")}>
        <div className="deck-card" ref={root} tabIndex={-1} role="status">
          <div className="deck-file"><Spinner /><strong>{t("deck.doc.reading")}</strong></div>
          <div className="deck-bar is-wait" aria-hidden="true"><i /></div>
          <div className="deck-actions"><button type="button" className="btn btn-line btn-sm" onClick={p.onRemove}>{t("deck.cancel")}</button></div>
        </div>
      </section>
    );
  }
  if (s.k === "error") {
    const key = docProblemKey(s.code);
    const retry = key === "deck.err.upload_failed" || key === "deck.err.network";
    return (
      <section className="deck doc-chip" aria-label={t("deck.doc.reading")}>
        <div className="deck-card" ref={root} tabIndex={-1}>
          <p className="notice notice-warn" role="alert"><span>{t(key, { mb: 20, slides: 200 })}</span></p>
          <p className="caption">{t("create.nothing_charged")}</p>
          <div className="deck-actions">
            {s.code === "poll_timeout" && s.id && <button type="button" className="btn btn-primary btn-sm" onClick={() => p.onKeepWaiting(s.id!)}>{t("deck.act.keep_waiting")}</button>}
            {retry && <button type="button" className="btn btn-primary btn-sm" onClick={p.onRetry}>{t("deck.act.retry")}</button>}
            <button type="button" className={`btn btn-sm ${retry ? "btn-line" : "btn-primary"}`} onClick={p.onChooseOther}>{t("deck.act.choose_other")}</button>
            <button type="button" className="btn btn-line btn-sm" onClick={p.onRemove}>{t("deck.doc.remove")}</button>
          </div>
        </div>
      </section>
    );
  }
  // ready
  const doc = s.doc;
  const pages = doc?.pages ?? 1, words = doc?.words ?? 0, credits = doc?.credits ?? 0;
  const title = p.pasted || isPastedFile(s.name) ? t("deck.doc.pasted", { n: (p.pasted?.text.length ?? doc?.chars ?? 0).toLocaleString(), c: p.pasted?.text.length ?? doc?.chars ?? 0 }) : s.name;
  const body = p.pasted?.text ?? p.preview;
  return (
    <section className="deck doc-chip" aria-label={title} data-testid="doc-chip">
      <div className="deck-card" ref={root} tabIndex={-1} role="status">
        <div className="deck-file">
          <span className="deck-icon" style={{ color: "var(--success)", background: "var(--success-container)" }}><Icon name="check" size={22} /></span>
          <div className="min-w-0"><strong className="block truncate">{title}</strong><p className="muted">{t("deck.doc.facts", { words: words.toLocaleString(), w: words, pages })}</p></div>
        </div>
        <div className="seg doc-mode" role="group" aria-label={t("deck.doc.mode_label")}>
          <button type="button" className={`btn btn-sm ${shown === "verbatim" ? "btn-primary" : "btn-line"}`} aria-pressed={shown === "verbatim"} onClick={() => p.onMode("verbatim")}>{t("deck.doc.script")}</button>{" "}
          <button type="button" className={`btn btn-sm ${shown === "brief" ? "btn-primary" : "btn-line"}`} aria-pressed={shown === "brief"} onClick={() => p.onMode("brief")}>{t("deck.doc.notes")}</button>
        </div>
        <p className="caption" data-testid="doc-hint">{t(shown === "verbatim" ? "deck.doc.script_hint" : "deck.doc.notes_hint")}</p>
        <p className="caption" data-testid="doc-cost">{credits > 0 ? t("deck.doc.cost", { pages, credits }) : t("deck.doc.included", { pages })}</p>
        {open === "preview" && body && <p className="doc-preview" data-testid="doc-preview">{previewOf(body, 600)}</p>}
        {open === "edit" && p.pasted && (
          <div className="doc-edit">
            <label className="sr-only-vmk" htmlFor="doc-edit-text">{t("deck.doc.edit_label")}</label>
            <textarea id="doc-edit-text" className="field" rows={8} value={draft} onChange={(e) => setDraft(e.target.value)} />
            <div className="deck-actions"><button type="button" className="btn btn-primary btn-sm" disabled={!draft.trim()} onClick={() => { setOpen(""); p.onSaveText(draft); }}>{t("deck.doc.save")}</button></div>
          </div>
        )}
        <div className="deck-actions">
          {body && open !== "edit" && <button type="button" className="btn btn-line btn-sm" aria-expanded={open === "preview"} onClick={() => setOpen(open === "preview" ? "" : "preview")}>{open === "preview" ? t("deck.doc.hide") : t("deck.doc.preview")}</button>}
          {p.pasted && open !== "edit" && <button type="button" className="btn btn-line btn-sm" onClick={() => setOpen("edit")}>{t("deck.doc.edit")}</button>}
          {p.canSlides && <button type="button" className="btn btn-line btn-sm" onClick={p.onSlides}>{t("deck.doc.as_slides")}</button>}
          <button type="button" className="btn btn-line btn-sm" onClick={p.onRemove}>{t("deck.doc.remove")}</button>
        </div>
      </div>
    </section>
  );
}
