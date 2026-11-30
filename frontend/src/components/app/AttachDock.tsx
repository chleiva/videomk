// The attached area of Create (R250, spec 3.1 and 3.5): a strip of tiles in the order they were attached, ONE counter row ("75 photos · 22 videos ›") that opens the grid dialog, ONE quiet status
// ("Uploading 61%", "2 didn't upload") with at most ONE trailing action (Try again), and the "Removed 4 · Undo" line. No warning cards, no per-video lines. Rules are in lib/attach.ts.
import "../../styles/create-flow.css";
import { announceKey, capText, counterText, statusOf, statusText, tileLabel, tally } from "../../lib/attach";
import type { AttachItem } from "../../lib/attach";
import { AIcon as Icon } from "./icons";
import { Spinner } from "../ui";
import { durationBadge } from "../../lib/attach";
import { useEffect, useState } from "react";

type T = (k: string, v?: Record<string, string | number>) => string;

/** One tile: the picture, a play glyph and a length for a video, and its state (uploading bar, waiting, failed ring and "!") that never relies on colour alone. A failed tile that can be retried IS the button. */
export function AttachTile({ item, index, total, t, onRetry, selected, selectMode, tabIndex, role = "listitem", onKey, grid }: {
  item: AttachItem; index: number; total: number; t: T; onRetry?: () => void; selected?: boolean; selectMode?: boolean; tabIndex?: number; role?: "listitem" | "option";
  onKey?: (e: React.KeyboardEvent) => void; grid?: boolean;
}) {
  const label = tileLabel(item, index, total, t);
  const failed = item.status === "failed";
  const inner = (
    <>
      {item.thumb ? <img src={item.thumb} alt="" loading="lazy" decoding="async" draggable={false} /> : <span className="atile-ph" aria-hidden="true"><Icon name={item.kind === "video" ? "film" : "image"} size={20} /></span>}
      {item.kind === "video" && <span className="atile-meta" aria-hidden="true"><Icon name="play" size={10} />{item.duration ? <span>{durationBadge(item.duration)}</span> : null}</span>}
      {item.status === "uploading" && <i className="atile-bar" aria-hidden="true"><b style={{ width: `${Math.max(3, Math.min(100, item.pct))}%` }} /></i>}
      {item.status === "preparing" && <span className="atile-state" aria-hidden="true">{item.pct > 0 ? <i className="atile-bar"><b style={{ width: `${item.pct}%` }} /></i> : <Spinner />}</span>}
      {item.status === "waiting" && <span className="atile-state" aria-hidden="true"><Icon name="clock" size={18} /></span>}
      {failed && <span className="atile-bad" aria-hidden="true">!</span>}
      {selectMode && <span className={`atile-check ${selected ? "is-on" : ""}`} aria-hidden="true">{selected ? <Icon name="check" size={14} /> : null}</span>}
    </>
  );
  const cls = `atile ${grid ? "is-grid" : ""} is-${item.status} ${item.kind === "video" ? "is-video" : ""} ${selected ? "is-selected" : ""}`;
  if (grid) return <div role={role} aria-label={label} aria-selected={selectMode ? !!selected : undefined} tabIndex={tabIndex} data-id={item.id} className={cls} onKeyDown={onKey}>{inner}</div>;
  if (failed && item.retry && onRetry) return <div role="listitem" className={cls}><button type="button" className="atile-btn" aria-label={label} onClick={onRetry}>{inner}</button></div>;
  return <div role="listitem" aria-label={label} className={cls}>{inner}</div>;
}

/** Strip, counter row, status, trailing action. Hidden when nothing is attached. */
export function AttachDock({ items, cap, t, onOpenGrid, onRetry, onAdd, canAdd, keepOpen, quote }: {
  items: AttachItem[]; cap: number; t: T; onOpenGrid: () => void; onRetry: () => void; onAdd: () => void; canAdd: boolean; keepOpen: boolean;
  /** What the quote says about the attachments (a short calm line) is not here: the dock shows only the counter, the status and one action. */
  quote?: never;
}) {
  const status = statusOf(items);
  const counter = counterText(items, t);
  const cap2 = capText(tally(items).total, cap, t);
  const [said, setSaid] = useState("");
  const key = announceKey(status);
  useEffect(() => { if (key) setSaid(statusText(status, t)); else setSaid(""); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [key]);
  if (!items.length) return null;
  const line = statusText(status, t);
  const bad = items.filter((i) => i.status === "failed" && i.retry).length;
  return (
    <div className="dock">
      <div className="dock-strip" role="list" tabIndex={0} aria-label={t("cx.strip.a11y", { counter })}>
        {items.map((it, i) => <AttachTile key={it.id} item={it} index={i + 1} total={items.length} t={t} onRetry={onRetry} />)}
        {canAdd && <div role="listitem" className="atile-add-li"><button type="button" className="atile-add" aria-label={t("cx.attach.a11y")} onClick={onAdd}><Icon name="plus" size={22} /></button></div>}
      </div>
      <div className="dock-row">
        <button type="button" className="dock-count" aria-haspopup="dialog" aria-label={t("cx.count.a11y", { counter: cap2 ? `${counter}, ${cap2}` : counter })} onClick={onOpenGrid}>
          <span>{counter}</span>{cap2 && <span className="dock-cap"> · {cap2}</span>}<Icon name="right" size={16} className="dock-chev" />
        </button>
        {line && <span className={`dock-status ${status.kind === "failed" ? "is-bad" : ""}`} aria-hidden="true">· {line}{status.kind !== "failed" && keepOpen ? ` · ${t("cx.up.keep_open")}` : ""}</span>}
        {bad > 0 && <button type="button" className="dock-action" onClick={onRetry}>{t("cx.up.retry")}</button>}
        <span className="sr-only-vmk" role="status" aria-live="polite">{said}</span>
      </div>
    </div>
  );
}

/** "Removed 4 · Undo": one line, six seconds, never a dialog. */
export function UndoBar({ n, t, onUndo }: { n: number; t: T; onUndo: () => void }) {
  return (
    <div className="undo" role="status">
      <span>{t("cx.grid.removed", { n })}</span>
      <button type="button" className="undo-btn" onClick={onUndo}>{t("cx.undo")}</button>
    </div>
  );
}

/** The drop target: while files are dragged over the page, one calm layer says "Drop to add" (it never blocks the drop itself). */
export function DropOverlay({ show, t }: { show: boolean; t: T }) {
  if (!show) return null;
  return <div className="drop-overlay" aria-hidden="true" data-testid="drop-overlay"><div className="drop-card"><Icon name="addphoto" size={32} /><span>{t("cx.drop")}</span></div></div>;
}
