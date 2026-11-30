// My media's data: the summary (storage, years, places, collections, video room), the timeline (paged), a meaning search with removable chips, a filter (year, place, collection)
// and the kind filter (All, Photos, Videos). Every list and search call carries the kind (an app that sends none gets photos only). The counts under the segmented filter come from
// `summary.counts` while browsing, and from the search answer or `items?counts=1` while searching or filtering. The choice of kind is remembered for the session.
import { useCallback, useEffect, useRef, useState } from "react";
import { getSummary, listItems, searchLibrary } from "../../lib/library";
import type { Chip, KindCounts, KindFilter, Photo, Summary } from "../../lib/library";
import { readKind, writeKind } from "../../lib/mediaVideos";

export type Filter = { kind: "all" } | { kind: "year"; value: number } | { kind: "place"; value: string } | { kind: "collection"; value: string };
export interface LibState {
  summary: Summary | null; items: Photo[]; more: boolean; loading: boolean; error: "none" | "load" | "search";
  query: string; chips: Chip[]; filter: Filter; searching: boolean; kind: KindFilter; counts: KindCounts | undefined;
}

export function useLibrary(opts: { enabled?: boolean; remember?: boolean } = {}) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [items, setItems] = useState<Photo[]>([]);
  const [cursor, setCursor] = useState<string | undefined>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<LibState["error"]>("none");
  const [query, setQueryRaw] = useState("");
  const [chips, setChips] = useState<Chip[]>([]);
  const [dropped, setDropped] = useState<string[]>([]);
  const [filter, setFilterRaw] = useState<Filter>({ kind: "all" });
  const [kind, setKindRaw] = useState<KindFilter>(() => (opts.remember === false ? "all" : readKind()));
  const [viewCounts, setViewCounts] = useState<KindCounts | undefined>();   // counts of the search or filter being shown; undefined: the summary's
  const [searching, setSearching] = useState(false);
  const run = useRef(0);   // a newer request makes older answers irrelevant
  const kindRef = useRef(kind); kindRef.current = kind;

  const loadSummary = useCallback(async () => { const s = await getSummary(); if (s) setSummary(s); return s; }, []);

  const loadPage = useCallback(async (f: Filter, k: KindFilter, after?: string) => {
    const my = ++run.current;
    if (!after) setLoading(true);
    const q = { cursor: after, kind: k, ...(f.kind === "all" ? {} : { counts: true }), ...(f.kind === "collection" ? { collection: f.value } : f.kind === "place" ? { place: f.value } : f.kind === "year" ? { from: `${f.value}-01-01`, to: `${f.value}-12-31` } : {}) };
    const r = await listItems(q);
    if (run.current !== my) return;
    if (!r.ok) { setError("load"); setLoading(false); return; }
    setError("none"); setItems((prev) => (after ? [...prev, ...r.items.filter((p) => !prev.some((x) => x.id === p.id))] : r.items)); setCursor(r.cursor); setLoading(false);
    if (!after) setViewCounts(f.kind === "all" ? undefined : r.counts);
  }, []);

  const runSearch = useCallback(async (text: string, drop: string[], k: KindFilter) => {
    const my = ++run.current;
    setSearching(true); setLoading(true);
    const r = await searchLibrary(text, { kind: k, drop });
    if (run.current !== my) return;
    setSearching(false); setLoading(false);
    if (!r) { setError("search"); setItems([]); setChips([]); setCursor(undefined); setViewCounts(undefined); return; }   // R273: a failed search shows its own state, never the old list as if it were the answer
    setError("none"); setItems(r.items); setChips(r.chips); setCursor(undefined); setViewCounts(r.counts);
  }, []);

  const refresh = useCallback(async () => { await loadSummary(); if (query.trim()) await runSearch(query.trim(), dropped, kind); else await loadPage(filter, kind); }, [loadSummary, loadPage, runSearch, query, dropped, filter, kind]);

  useEffect(() => { if (opts.enabled === false) return; void loadSummary(); void loadPage({ kind: "all" }, kindRef.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // typing runs a search after a short pause; emptying the box returns to the timeline
  useEffect(() => {
    if (opts.enabled === false) return;
    if (!query.trim()) { setChips([]); setDropped([]); return; }
    const t = setTimeout(() => { setDropped([]); void runSearch(query.trim(), [], kindRef.current); }, 350);
    return () => clearTimeout(t);
  }, [query]); // eslint-disable-line react-hooks/exhaustive-deps

  const setQuery = useCallback((q: string) => {
    setQueryRaw(q);
    if (!q.trim()) { setChips([]); setDropped([]); setViewCounts(undefined); void loadPage(filter, kindRef.current); }
  }, [loadPage, filter]);
  const setFilter = useCallback((f: Filter) => { setFilterRaw(f); setQueryRaw(""); setChips([]); setDropped([]); void loadPage(f, kindRef.current); }, [loadPage]);
  /** The segmented filter: the list (or the search) is asked again for the new kind; the choice is kept for the session. */
  const setKind = useCallback((k: KindFilter) => {
    setKindRaw(k); kindRef.current = k;
    if (opts.remember !== false) writeKind(k);
    if (query.trim()) void runSearch(query.trim(), dropped, k); else void loadPage(filter, k);
  }, [query, dropped, filter, loadPage, runSearch, opts.remember]);
  const dropChip = useCallback((label: string) => { const d = [...dropped, label]; setDropped(d); void runSearch(query.trim(), d, kind); }, [dropped, query, runSearch, kind]);
  const loadMore = useCallback(() => { if (cursor && !loading) void loadPage(filter, kind, cursor); }, [cursor, loading, loadPage, filter, kind]);

  const counts = viewCounts ?? summary?.counts;
  return { summary, items, more: !!cursor, loading, error, query, chips, filter, searching, kind, counts, setQuery, setFilter, setKind, dropChip, loadMore, refresh, loadSummary };
}
