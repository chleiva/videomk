// "Photos and videos": every attached item in one dialog (R250, spec 3.5 and section 5 for the web). Filter All / Photos / Videos with counts, Select (or a long press, or Space on a tile) starts
// selection, Select all takes the current filter, "Remove N" is immediate with "Removed N · Undo" (no confirmation, no "Remove all"), "N of M" from the server's cap, "2 didn't upload · Try again".
// Keyboard: arrows move between tiles (one tab stop), Space toggles, Ctrl/Cmd+A selects all in view, Delete or Backspace removes the selected, Escape closes (Sheet). Rules: lib/attach.ts.
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { Sheet } from "../ui";
import { allSelected, failedCount, filterCounts, filterItems, gridReduce, gridStart, tally } from "../../lib/attach";
import type { AttachItem } from "../../lib/attach";
import { AttachTile, UndoBar } from "./AttachDock";
import KindFilter from "./KindFilter";

type T = (k: string, v?: Record<string, string | number>) => string;
const HOLD_MS = 480;

export default function AttachGrid({ items, cap, t, onClose, onRemove, onRetry, undo, onUndo }: {
  items: AttachItem[]; cap: number; t: T; onClose: () => void;
  /** Removes these ids (soft: the page hides them for six seconds so Undo can bring them back). */
  onRemove: (ids: string[]) => void; onRetry: () => void;
  undo: { n: number } | null; onUndo: () => void;
}) {
  const [g, dispatch] = useReducer(gridReduce, gridStart);
  const visible = useMemo(() => filterItems(items, g.filter), [items, g.filter]);
  const counts = useMemo(() => filterCounts(items), [items]);
  const total = tally(items).total;
  const [focusId, setFocusId] = useState<string | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const hold = useRef<number | undefined>(undefined);
  const held = useRef(false);
  // an id that left the list (removed) leaves the selection too
  useEffect(() => { const gone = g.selected.filter((id) => !items.some((i) => i.id === id)); if (gone.length) dispatch({ type: "drop", ids: gone }); }, [items, g.selected]);
  useEffect(() => () => window.clearTimeout(hold.current), []);
  const stableClose = useCallback(onClose, []); // eslint-disable-line react-hooks/exhaustive-deps -- Sheet re-focuses when this changes: keep one identity
  const failed = failedCount(items);
  const stop = focusId && visible.some((i) => i.id === focusId) ? focusId : visible[0]?.id ?? null;

  const remove = () => {
    const ids = g.selected.filter((id) => items.some((i) => i.id === id));
    if (!ids.length) return;
    const at = visible.findIndex((i) => ids.includes(i.id));
    const next = visible.find((i, k) => k > at && !ids.includes(i.id)) ?? [...visible].reverse().find((i) => !ids.includes(i.id));
    onRemove(ids); dispatch({ type: "drop", ids }); setFocusId(next?.id ?? null);
    requestAnimationFrame(() => (next ? list.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(next.id)}"]`) : list.current)?.focus());
  };
  const toggle = (id: string) => dispatch({ type: "toggle", id });
  const key = (e: React.KeyboardEvent, id: string) => {
    const els = Array.from(list.current?.querySelectorAll<HTMLElement>('[role="option"]') ?? []);
    const i = els.findIndex((el) => el.dataset.id === id);
    const cols = Math.max(1, els.filter((el) => el.offsetTop === els[0]?.offsetTop).length);
    const go = (n: number) => { const el = els[Math.max(0, Math.min(els.length - 1, n))]; if (el) { e.preventDefault(); setFocusId(el.dataset.id ?? null); el.focus(); } };
    if (e.key === "ArrowRight") go(i + 1); else if (e.key === "ArrowLeft") go(i - 1); else if (e.key === "ArrowDown") go(i + cols); else if (e.key === "ArrowUp") go(i - cols);
    else if (e.key === "Home") go(0); else if (e.key === "End") go(els.length - 1);
    else if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggle(id); }
    else if ((e.key === "a" || e.key === "A") && (e.metaKey || e.ctrlKey)) { e.preventDefault(); dispatch({ type: "all", ids: visible.map((v) => v.id) }); }
    else if ((e.key === "Delete" || e.key === "Backspace") && g.selected.length) { e.preventDefault(); remove(); }
  };
  const press = (e: React.PointerEvent, id: string) => {
    if (e.pointerType === "mouse") return;
    held.current = false; window.clearTimeout(hold.current);
    hold.current = window.setTimeout(() => { held.current = true; dispatch({ type: "toggle", id }); }, HOLD_MS);
  };
  const release = () => window.clearTimeout(hold.current);
  const click = (it: AttachItem) => {
    if (held.current) { held.current = false; return; }
    if (g.selecting) toggle(it.id); else if (it.status === "failed" && it.retry) onRetry();
  };
  const n = g.selected.length;
  const undoNow = () => { onUndo(); requestAnimationFrame(() => list.current?.querySelector<HTMLElement>('[tabindex="0"]')?.focus()); };   // the Undo line goes: focus goes back to the grid

  return (
    <Sheet title={g.selecting ? t("cx.grid.selected", { n }) : t("cx.grid.title")} onClose={stableClose} className="sheet-grid">
      <div className="agrid">
        <div className="agrid-top">
          <p className="agrid-sub">{t("cx.grid.sub", { n: total, max: cap })}</p>
          {g.selecting ? <button type="button" className="agrid-link" onClick={() => dispatch({ type: "done" })}>{t("cx.grid.done")}</button>
            : <button type="button" className="agrid-link" disabled={!total} onClick={() => dispatch({ type: "select-mode" })}>{t("cx.grid.select")}</button>}
        </div>
        <KindFilterCx value={g.filter} counts={counts} t={t} onChange={(f) => dispatch({ type: "filter", filter: f })} />
        {failed > 0 && <p className="agrid-failed" role="status"><span aria-hidden="true">!</span> {t("cx.up.failed", { n: failed })} <button type="button" className="agrid-link" onClick={onRetry}>{t("cx.up.retry")}</button></p>}
        {visible.length === 0 ? <p className="muted agrid-empty">{t("cx.grid.empty")}</p> : (
          <div ref={list} className="agrid-tiles" role="listbox" aria-multiselectable="true" aria-label={t("cx.grid.title")} tabIndex={-1}>
            {visible.map((it) => {
              const idx = items.findIndex((x) => x.id === it.id);
              return (
                <div key={it.id} className="agrid-cell" onPointerDown={(e) => press(e, it.id)} onPointerUp={release} onPointerCancel={release} onPointerLeave={release} onClick={() => click(it)} onContextMenu={(e) => { if (held.current) e.preventDefault(); }}>
                  <AttachTile grid role="option" item={it} index={idx + 1} total={items.length} t={t} selected={g.selected.includes(it.id)} selectMode={g.selecting} tabIndex={it.id === stop ? 0 : -1} onKey={(e) => key(e, it.id)} />
                </div>
              );
            })}
          </div>
        )}
        {undo && <UndoBar n={undo.n} t={t} onUndo={undoNow} />}
        {g.selecting && (
          <div className="agrid-bar">
            <button type="button" className="agrid-link" disabled={allSelected(visible, g.selected)} onClick={() => dispatch({ type: "all", ids: visible.map((v) => v.id) })}>{t("cx.grid.select_all", { n: visible.length })}</button>
            <button type="button" className="btn btn-danger btn-sm agrid-remove" disabled={n === 0} onClick={remove}>{t("cx.grid.remove", { n })}</button>
          </div>
        )}
      </div>
    </Sheet>
  );
}

/** All / Photos / Videos with counts (the library's radio group, with the words of this dialog). */
function KindFilterCx({ value, counts, onChange }: { value: "all" | "photo" | "video"; counts: Record<"all" | "photo" | "video", number>; t: T; onChange: (f: "all" | "photo" | "video") => void }) {
  return <KindFilter value={value} counts={counts as never} onChange={onChange} className="agrid-kind" />;
}
