// The media grid: square tiles for photos and videos, month headers on the timeline, lazy images, selection by checkbox, shift-click range, Ctrl/Cmd-click toggle, Space on a tile,
// and drag across tiles in selection mode. A tile opens the viewer unless the person is selecting. content-visibility keeps a very long timeline cheap to draw; the page loads more as the
// end scrolls into view.
// A VIDEO tile is its poster with a play badge, a length chip ("0:04", "2:35") and a small speaker when the video has sound. Hovering it (mouse), holding it (touch) or pressing its Preview
// button plays the stored copy muted and looping in the tile; with reduced motion or data-saver nothing plays by itself (the Preview button still does, it is the person's own action).
import { useEffect, useMemo, useRef, useState } from "react";
import { AIcon as Icon } from "./icons";
import { getItem, groupByMonth, idsBetween, isVideo, monthLabel, selectClick } from "../../lib/library";
import type { Photo, Selection } from "../../lib/library";
import { autoplayAllowed, formatDuration, soundShown, tileLabel } from "../../lib/mediaVideos";
import { createUrlCache } from "../../lib/previewCache";
import { useLocale } from "../../lib/useLocale";

export function photoLabel(p: Photo, locale: string): string {
  const d = new Date(p.taken || p.added || "");
  let when = "";
  if (!Number.isNaN(d.getTime())) { try { when = new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: p.taken ? "UTC" : undefined }).format(d); } catch { when = ""; } }
  return [when, p.place].filter(Boolean).join(", ") || "·";
}

const previews = createUrlCache(async (id) => (await getItem(id))?.url ?? null);
const HOVER_MS = 350, HOLD_MS = 480;

/** The muted looping copy, over the poster; fades in once the first frame is there. */
function TilePreview({ id }: { id: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [on, setOn] = useState(false);
  useEffect(() => { let alive = true; void previews.get(id).then((u) => { if (alive) setUrl(u); }); return () => { alive = false; }; }, [id]);
  if (!url) return <span className="mtile-busy" aria-hidden="true" />;
  return <video className={`mtile-vid ${on ? "is-on" : ""}`} src={url} muted loop playsInline autoPlay preload="auto" aria-hidden="true" tabIndex={-1} onPlaying={() => setOn(true)} onError={() => previews.forget(id)} />;
}

export default function MediaGrid({ items, grouped, selection, onSelection, onOpen, selectOnly = false, max, onMore, hasMore, canSelect }: {
  items: Photo[]; grouped: boolean; selection: Selection; onSelection: (s: Selection) => void; onOpen?: (id: string) => void; selectOnly?: boolean; max: number; onMore?: () => void; hasMore?: boolean;
  /** A kind-aware cap (the picker): returns the selection it accepts. */
  canSelect?: (next: Selection) => Selection;
}) {
  const { t, locale } = useLocale();
  const order = useMemo(() => items.map((p) => p.id), [items]);
  const groups = useMemo(() => (grouped ? groupByMonth(items) : [{ key: "all", year: 0, month: 0, items }]), [items, grouped]);
  const selecting = selection.ids.length > 0;
  const drag = useRef<{ start: string; base: string[] } | null>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const held = useRef<string | null>(null);   // a touch hold that started a preview: the click that follows is not an "open"
  const set = (s: Selection) => onSelection(canSelect ? canSelect(s) : s);

  useEffect(() => {
    const end = () => { drag.current = null; if (held.current) { setPreviewId(null); setTimeout(() => { held.current = null; }, 80); } window.clearTimeout(timer.current); };
    window.addEventListener("pointerup", end); window.addEventListener("pointercancel", end);
    return () => { window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end); window.clearTimeout(timer.current); };
  }, []);
  useEffect(() => {
    if (!hasMore || !onMore || !sentinel.current || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((e) => { if (e[0]?.isIntersecting) onMore(); }, { rootMargin: "600px" });
    io.observe(sentinel.current);
    return () => io.disconnect();
  }, [hasMore, onMore, items.length]);
  useEffect(() => { if (previewId && !items.some((p) => p.id === previewId)) setPreviewId(null); }, [items, previewId]);

  const toggle = (id: string, range: boolean) => set(selectClick(selection, order, id, range, max));
  const click = (e: React.MouseEvent, id: string) => {
    if (held.current === id) { e.preventDefault(); return; }
    if (selectOnly || selecting || e.shiftKey || e.metaKey || e.ctrlKey) { e.preventDefault(); toggle(id, e.shiftKey); return; }
    onOpen?.(id);
  };
  const onDown = (e: React.PointerEvent, p: Photo) => {
    if (e.pointerType === "mouse" && e.button === 0 && (selecting || selectOnly) && !(e.target as HTMLElement).closest(".mtile-check")) drag.current = { start: p.id, base: selection.ids };
    if (e.pointerType === "touch" && isVideo(p) && autoplayAllowed()) { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => { held.current = p.id; setPreviewId(p.id); }, HOLD_MS); }
  };
  const onEnter = (e: React.PointerEvent, p: Photo) => {
    const d = drag.current;
    if (d && d.start !== p.id) { set({ ids: [...new Set([...d.base, ...idsBetween(order, d.start, p.id)])].slice(0, max), anchor: d.start }); return; }
    if (e.pointerType === "mouse" && isVideo(p) && !d && autoplayAllowed()) { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setPreviewId(p.id), HOVER_MS); }
  };
  const onLeave = (e: React.PointerEvent, p: Photo) => {
    if (e.pointerType !== "mouse") return;
    window.clearTimeout(timer.current);
    const a = document.activeElement as HTMLElement | null;
    const byKeyboard = !!a?.classList.contains("mtile-prev") && a.closest("[data-tile]")?.getAttribute("data-tile") === p.id;   // started with the Preview button: it stops with the button
    setPreviewId((cur) => (cur === p.id && !byKeyboard ? null : cur));
  };
  const onKeyDown = (e: React.KeyboardEvent, id: string) => { if (e.key === " " && !e.repeat) { e.preventDefault(); toggle(id, e.shiftKey); } };   // Enter opens, Space selects

  return (
    <div className="mgrid-wrap">
      {groups.map((g) => {
        const label = grouped ? monthLabel(g, locale) ?? t("media.undated") : null;
        const nv = g.items.filter(isVideo).length, np = g.items.length - nv;
        const count = [np > 0 || nv === 0 ? t("media.photos_n", { n: np }) : "", nv > 0 ? t("media.v_videos_n", { n: nv }) : ""].filter(Boolean).join(", ");
        return (
          <section key={g.key} aria-label={label ?? undefined}>
            {label && <h2 className="mhead"><span>{label}</span><span className="mhead-n">{count}</span></h2>}
            <div className="mgrid" role="list">
              {g.items.map((p) => {
                const on = selection.ids.includes(p.id);
                const lbl = tileLabel(p, locale, t);
                const vid = isVideo(p);
                const playing = vid && previewId === p.id;
                return (
                  <div key={p.id} role="listitem" data-tile={p.id} className={`mtile ${on ? "is-on" : ""} ${vid ? "is-video" : ""} ${playing ? "is-previewing" : ""}`}
                    onPointerDown={(e) => onDown(e, p)} onPointerEnter={(e) => onEnter(e, p)} onPointerLeave={(e) => onLeave(e, p)} onContextMenu={vid ? (e) => { if (held.current === p.id) e.preventDefault(); } : undefined}>
                    <button type="button" className="mtile-btn" aria-label={on ? `${lbl}${lbl.endsWith(".") ? " " : ", "}${t("media.photo_selected")}` : lbl} aria-pressed={selectOnly || selecting ? on : undefined} onClick={(e) => click(e, p.id)} onKeyDown={(e) => onKeyDown(e, p.id)} onKeyUp={(e) => { if (e.key === " ") e.preventDefault(); }}>
                      {p.thumb_url ? <img src={p.thumb_url} alt={vid ? lbl : ""} loading="lazy" decoding="async" draggable={false} /> : <span className="mtile-ph" />}
                      {playing && <TilePreview id={p.id} />}
                      {vid && (
                        <>
                          <span className="mtile-play" aria-hidden="true"><Icon name="play" size={14} /></span>
                          <span className="mtile-meta" aria-hidden="true">
                            <span className="mtile-dur">{formatDuration(p.duration)}</span>
                            {soundShown(p) && <span className="mtile-snd"><Icon name="volume" size={12} /></span>}
                          </span>
                        </>
                      )}
                    </button>
                    {!selectOnly && <button type="button" className="mtile-check" aria-label={`${t("media.selected_n", { n: 1 })}: ${lbl}`} aria-pressed={on} onClick={(e) => { e.stopPropagation(); toggle(p.id, e.shiftKey); }}><Icon name="check" size={16} /></button>}
                    {selectOnly && on && <span className="mtile-tick" aria-hidden="true"><Icon name="check" size={16} /></span>}
                    {vid && <button type="button" className="mtile-prev" aria-label={t("media.v_preview_of", { label: lbl })} aria-pressed={playing} title={t(playing ? "media.v_preview_stop" : "media.v_preview")}
                      onClick={(e) => { e.stopPropagation(); setPreviewId(playing ? null : p.id); }} onBlur={() => setPreviewId((cur) => (cur === p.id ? null : cur))}><Icon name={playing ? "stop" : "play"} size={playing ? 12 : 14} /></button>}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
      {hasMore && <div ref={sentinel} className="mgrid-more" aria-hidden="true" />}
    </div>
  );
}
