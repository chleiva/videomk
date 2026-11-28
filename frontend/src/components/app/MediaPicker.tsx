// "From My media" in the composer: the same grid with search, the All | Photos | Videos filter with counts, select up to what still fits in the video (photos and videos each have their own room),
// Use N ("Use 4 (1 video)"). Photos from the person's prompt: a prompt like "my holidays in Thailand 2024" can be searched first (the search box starts with it when the composer passes one).
import { useState } from "react";
import { Sheet, Spinner } from "../ui";
import { AIcon as Icon } from "./icons";
import KindFilter from "./KindFilter";
import MediaGrid from "./MediaGrid";
import { useLibrary } from "./useLibrary";
import { emptySelection } from "../../lib/library";
import type { Photo, Selection } from "../../lib/library";
import { kindTally, limitByKind, pickerUseKey } from "../../lib/mediaVideos";
import { useLocale } from "../../lib/useLocale";

export default function MediaPicker({ max, maxVideos = 0, onClose, onUse, initialQuery = "" }: { max: number; maxVideos?: number; onClose: () => void; onUse: (p: Photo[]) => void; initialQuery?: string }) {
  const { t } = useLocale();
  const lib = useLibrary();
  const [sel, setSel] = useState<Selection>(emptySelection);
  const [known, setKnown] = useState<Photo[]>([]);   // what was shown when it was ticked: a tick survives a new search or filter
  const [dropped, setDropped] = useState<"video" | "photo" | null>(null);
  const caps = { photos: max, videos: maxVideos };
  const all = [...lib.items, ...known.filter((k) => !lib.items.some((p) => p.id === k.id))];
  const picked = sel.ids.map((id) => all.find((p) => p.id === id)).filter(Boolean) as Photo[];
  const tally = kindTally(sel.ids, all);
  const empty = !lib.loading && lib.items.length === 0 && !lib.query && lib.kind === "all";
  // the grid asks this before any change: the ticks that fit, oldest first; the one that does not is said
  const accept = (next: Selection): Selection => {
    const r = limitByKind(next.ids, all, caps);
    setDropped(r.droppedVideos ? "video" : r.droppedPhotos ? "photo" : null);
    return { ids: r.ids, anchor: next.anchor };
  };
  const choose = (s: Selection) => { setSel(s); setKnown((k) => [...k, ...lib.items.filter((p) => s.ids.includes(p.id) && !k.some((x) => x.id === p.id))]); };
  const use = pickerUseKey(tally.photos, tally.videos);
  const selectAll = () => choose(lib.items.length ? accept({ ids: lib.items.map((p) => p.id), anchor: lib.items[0].id }) : emptySelection);
  return (
    <Sheet title={t("media.v_picker_title")} onClose={onClose}>
      <div className="picker">
        <div className="search-pill is-open picker-search" role="search"><Icon name="search" size={18} /><input type="search" value={lib.query} placeholder={t("media.search_ph")} aria-label={t("media.search_label")} onChange={(e) => lib.setQuery(e.target.value)} /></div>
        <KindFilter className="picker-kind" value={lib.kind} counts={lib.counts} onChange={lib.setKind} />
        {initialQuery.trim().length >= 8 && !lib.query && <div className="chips"><button type="button" className="chip" onClick={() => lib.setQuery(initialQuery.trim())}><Icon name="sparkle" size={16} />{t("media.from_prompt")}</button></div>}
        {lib.chips.length > 0 && <div className="chips">{lib.chips.map((c) => <button key={c.label} type="button" className="chip is-on" aria-label={t("media.chip_remove", { label: c.label })} onClick={() => lib.dropChip(c.label)}>{c.label}<Icon name="close" size={14} /></button>)}</div>}
        <div className="picker-body">
          {lib.loading && lib.items.length === 0 ? <p className="muted" role="status"><Spinner /> {t("gen.loading")}</p>
            : empty ? <p className="muted">{t("media.empty_body")} <a href="/media">{t("media.title")}</a></p>
            : lib.items.length === 0 ? <p className="muted">{t(lib.kind === "video" ? (lib.query ? "media.v_no_match_videos" : "media.v_empty_videos_title") : lib.kind === "photo" ? (lib.query ? "media.v_no_match_photos" : "media.v_empty_photos_title") : "media.no_match")}</p>
            : <MediaGrid items={lib.items} grouped={!lib.query.trim()} selection={sel} onSelection={choose} canSelect={accept} selectOnly max={max + maxVideos} hasMore={lib.more} onMore={lib.loadMore} />}
        </div>
        <div className="dialog-actions">
          {dropped === "video" && <p className="hint" role="status">{t("media.v_max_videos", { n: maxVideos })}</p>}
          {dropped === "photo" && <p className="hint" role="status">{t("media.max_select", { n: max })}</p>}
          <button type="button" className="btn btn-line btn-sm" onClick={selectAll} disabled={lib.items.length === 0}>{t("media.select_all")}</button>
          <button type="button" className="btn btn-primary btn-sm" disabled={picked.length === 0} onClick={() => onUse(picked)}>{t(use.key, use.params)}</button>
        </div>
      </div>
    </Sheet>
  );
}
