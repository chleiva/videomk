// R475 (docs/WEB_ADDRESS_INPUT.md): a pasted link as ONE quiet chip in the Create composer: "Use this page", the page's title once the server has read it, the site and
// the word count, and a remove button. No dialog and no question: reading starts with the paste, a page we cannot use says why in one plain line, right here.
// The journey is the document slot's (`useDeck().beginLink`); the title and the site are the server's cleaned plain text and are rendered as text.
import { useEffect, useRef } from "react";
import { Icon, Spinner } from "./ui";
import type { DeckState } from "../lib/deck";
import { hostOf, linkCanRetry, linkProblemKey } from "../lib/webLink";
import type { LinkSource } from "../lib/webLink";
import { useLocale } from "../lib/useLocale";

export interface LinkChipProps {
  state: DeckState;
  /** the address the person pasted */
  url: string;
  /** what the server found (title, site); null until the page is read */
  source: LinkSource | null;
  onRemove: () => void;
  onRetry: () => void;
}

const LinkIcon = ({ size = 20 }: { size?: number }) => (
  <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.2 1.2" /><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.2-1.2" />
  </svg>
);

export default function LinkChip(p: LinkChipProps) {
  const { t } = useLocale();
  const root = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  const s = p.state;
  // the chip changes under the person's hands (reading, then ready or a reason): a keyboard or screen reader user lands on the new state
  useEffect(() => { if (first.current) { first.current = false; return; } if (s.k === "error") root.current?.focus(); }, [s.k]);
  const site = p.source?.site || hostOf(p.url);
  if (s.k === "idle") return null;

  const remove = (
    <button type="button" className="icon-btn link-chip-x" aria-label={t("deck.link.remove")} title={t("deck.link.remove")} onClick={p.onRemove}><Icon name="close" size={18} /></button>
  );

  if (s.k === "uploading" || s.k === "processing") {
    return (
      <section className="link-chip" aria-label={t("deck.link.label")} data-testid="link-chip" data-state="reading">
        <div className="link-chip-row" ref={root} tabIndex={-1} role="status">
          <span className="link-chip-icon"><Spinner /></span>
          <div className="link-chip-text"><strong>{t("deck.link.reading")}</strong><span className="muted">{site}</span></div>
          {remove}
        </div>
      </section>
    );
  }
  if (s.k === "error") {
    const retry = linkCanRetry(s.code);
    return (
      <section className="link-chip is-error" aria-label={t("deck.link.label")} data-testid="link-chip" data-state="error">
        <div className="link-chip-row" ref={root} tabIndex={-1}>
          <span className="link-chip-icon is-warn"><Icon name="info" size={20} /></span>
          <div className="link-chip-text"><p className="link-chip-msg" role="alert">{t(linkProblemKey(s.code))}</p><span className="muted">{site ? `${site} · ` : ""}{t("create.nothing_charged")}</span></div>
          {remove}
        </div>
        {retry && <div className="link-chip-actions"><button type="button" className="btn btn-line btn-sm" onClick={p.onRetry}>{t("deck.act.retry")}</button></div>}
      </section>
    );
  }
  const words = s.doc?.words ?? 0, pages = s.doc?.pages ?? 1, credits = s.doc?.credits ?? 0;
  const title = p.source?.title || s.name || site;
  return (
    <section className="link-chip is-ready" aria-label={t("deck.link.a11y_ready", { title })} data-testid="link-chip" data-state="ready">
      <div className="link-chip-row" ref={root} tabIndex={-1} role="status">
        <span className="link-chip-icon is-ok"><LinkIcon /></span>
        <div className="link-chip-text">
          <span className="link-chip-kicker">{t("deck.link.use")}</span>
          <strong className="link-chip-title">{title}</strong>
          <span className="muted">{t("deck.link.facts", { site, words: words.toLocaleString(), w: words })}</span>
          {credits > 0 && <span className="muted" data-testid="link-cost">{t("deck.link.cost", { pages, credits })}</span>}
        </div>
        {remove}
      </div>
    </section>
  );
}
