// My media (docs/MEDIA_LIBRARY.md, docs/MEDIA_VIDEOS_RAW_2026-11-29.md, docs/WEB_REDESIGN_2026.md 6.3): photos AND videos. Search by meaning, the All | Photos | Videos filter with counts, filters,
// collections, a square grid, one Add menu (Photos, Videos), drop-anywhere upload with one calm banner. A video is stored AS IT IS, with no question: any number of files at once, each its own tile
// with its own progress, retry and failure (lib/rawVideos.ts). The 5 seconds and the sound are asked later, in Create. A floating selection bar (Make a video, Add to collection, Delete), the
// viewer, smart organise after a big upload, a one-time privacy note, the storage meter.
import "../../styles/app-b.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState, Spinner, useToast } from "../ui";
import { Dialog } from "../ui/Dialog";
import { AIcon as Icon } from "./icons";
import { Menu } from "./Menu";
import KindFilter from "./KindFilter";
import MediaGrid from "./MediaGrid";
import MediaViewer from "./MediaViewer";
import OrganizeSheet from "./OrganizeSheet";
import { PendingGrid, PendingNotes } from "./PendingVideos";
import Shortcuts from "./Shortcuts";
import UploadBanner from "./UploadBanner";
import { useLibrary } from "./useLibrary";
import { useUploadQueue } from "./useUploadQueue";
import { useRawAdder } from "./useRawAdder";
import { AiConsentHost } from "./AiConsent";
import { PhotoMetaHost } from "./PhotoMetaConsent";
import { askBeforeUpload } from "../../lib/consentsApi";
import { aiConsent, requestAiConsent } from "../../lib/aiConsentApi";
import { addToCollection, createCollection, deleteCollection, deletePhotos, emptySelection, formatBytes, maxSelect, pendingIds, SETTLE_DELAYS_MS, storageTone } from "../../lib/library";
import { DEFAULT_MAX_FILE_BYTES, DEFAULT_MAX_SECONDS } from "../../lib/library";
import type { Photo, Selection } from "../../lib/library";
import { getCapabilities } from "../../lib/create";
import type { Capabilities } from "../../lib/create";
import { planName } from "../../lib/plan";
import { filesFromDrop } from "../../lib/droppedFiles";
import { addGate, blockedWords, deleteTitleKey, kindTally, videoRoom } from "../../lib/mediaVideos";
import { deviceAccept, pictureFiles } from "../../lib/upload";
import { libraryDeps } from "../../lib/uploadDeps";
import { looksLikeVideo } from "../../lib/videoClips";
import { useLocale } from "../../lib/useLocale";

const HANDOFF = "vmk_compose_library";
const SELECTION = "vmk_media_selection";   // the ticked photos survive the trip to Create and back (cleared when the video is sent or the selection is closed)
const PRIVACY_KEY = "vmk_media_privacy_seen";
const ORGANIZE_FROM = 30;   // batches under 30 photos never prompt

export default function MediaPage() {
  const { t, locale } = useLocale();
  const lib = useLibrary();
  const up = useUploadQueue(libraryDeps);
  const toast = useToast();
  const [caps, setCaps] = useState<Capabilities | null>(null);
  useEffect(() => { let alive = true; void getCapabilities().then((c) => { if (alive) setCaps(c); }); return () => { alive = false; }; }, []);
  const vcaps = caps?.video_upload;
  const refreshRef = useRef(lib.refresh);
  const readyRef = useRef<(items: Photo[]) => Promise<void>>(async () => {});
  const sumLimits = lib.summary?.videos;
  const limits = useMemo(() => ({ maxBytes: sumLimits?.maxFileBytes ?? DEFAULT_MAX_FILE_BYTES, maxSeconds: sumLimits?.maxSeconds ?? DEFAULT_MAX_SECONDS }), [sumLimits?.maxFileBytes, sumLimits?.maxSeconds]);
  const vids = useRawAdder((items) => readyRef.current(items), limits);
  const [sel, setSelRaw] = useState<Selection>(() => { try { const ids = JSON.parse(sessionStorage.getItem(SELECTION) || "null"); return Array.isArray(ids) && ids.length ? { ids: ids.filter((x) => typeof x === "string").slice(0, maxSelect()), anchor: null } : emptySelection; } catch { return emptySelection; } });
  const setSel = useCallback((next: Selection) => { setSelRaw(next); try { if (next.ids.length) sessionStorage.setItem(SELECTION, JSON.stringify(next.ids)); else sessionStorage.removeItem(SELECTION); } catch { /* private mode */ } }, []);
  const [selectMode, setSelectMode] = useState(() => sel.ids.length > 0);   // Select: tiles tick instead of opening; it ends with Done, the close (x), or when the video is sent
  const [viewer, setViewer] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<string[] | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [organize, setOrganize] = useState<string | null | false>(false);
  const [newName, setNewName] = useState<string | null>(null);
  const [pendingAdd, setPendingAdd] = useState<string[] | null>(null);   // a new collection is being created for these items
  const [privacy, setPrivacy] = useState(() => { try { return localStorage.getItem(PRIVACY_KEY) !== "1"; } catch { return false; } });
  const input = useRef<HTMLInputElement>(null);
  const videoInput = useRef<HTMLInputElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const batchStart = useRef<string | null>(null);
  const depth = useRef(0);
  const doneRef = useRef(0);
  refreshRef.current = lib.refresh;

  const sum = lib.summary;
  const gate = useMemo(() => addGate(sum?.videos, vcaps, { readOnly: sum?.read_only }), [sum, vcaps]);
  const gateRef = useRef(gate); gateRef.current = gate;
  const nameOfPlan = (id: string | null | undefined) => planName(caps?.plans, id);

  // ---- the "/" shortcut focuses the search
  useEffect(() => {
    const on = (e: Event) => { e.preventDefault(); search.current?.focus(); };
    window.addEventListener("vmk:search", on);
    return () => window.removeEventListener("vmk:search", on);
  }, []);

  // ---- adding photos: button, drop anywhere (folders too), paste. Videos in the same drop go the video way.
  const addPhotos = useCallback((files: File[]) => {
    const pics = pictureFiles(files);
    if (!pics.length) return;
    if (up.summary.finished >= up.summary.total) { up.queue.clearFinished(); batchStart.current = new Date(Date.now() - 60000).toISOString().slice(0, 19); }
    else if (!batchStart.current) batchStart.current = new Date(Date.now() - 60000).toISOString().slice(0, 19);
    up.queue.add(pics);
  }, [up.queue, up.summary.finished, up.summary.total]);

  /** Videos are stored as they are: no question, no trim. Any number of files; the server answers for each one (its limits, the plan's room), so nothing is cut down here. */
  const addVideos = useCallback((files: File[]) => {
    if (!files.length) return;
    const g = gateRef.current;
    if (g.state === "blocked") { toast.show(blockedWords(g, t, sum, nameOfPlan(g.plan))); return; }
    if (g.state !== "ok") return;
    if (kindRef.current === "photo") lib.setKind("all");   // the new videos would not show under Photos
    // R250: no question before uploading, at any size: files over the per-file limit are refused by the adder at once with their own sentence, the rest go up now
    vids.adder.add(files);
  }, [t, sum, caps, vids.adder, limits.maxBytes]); // eslint-disable-line react-hooks/exhaustive-deps

  const addNow = useCallback((files: File[]) => { addPhotos(files); const v = files.filter((f) => looksLikeVideo(f) && !pictureFiles([f]).length); if (v.length) addVideos(v); }, [addPhotos, addVideos]);
  // R269: adding photos or videos to My media asks the AI data consent first (once): they are described, checked and fingerprinted by AI services. "Not now": nothing is read, kept or sent.
  const addNowRef = useRef(addNow); addNowRef.current = addNow;
  const addVideosRef = useRef(addVideos); addVideosRef.current = addVideos;
  const whenAllowed = useCallback((files: File[], go: (f: File[]) => void) => {
    if (!files.length) return;
    const next = () => { void askBeforeUpload(files).then(() => go(files)); };   // R351: the first upload with time or place data asks about them (once); the upload goes on whatever the answer
    if (aiConsent.isGranted) { next(); return; }
    void requestAiConsent().then((ok) => { if (ok) next(); });
  }, []);
  const add = useCallback((files: File[]) => whenAllowed(files, (f) => addNowRef.current(f)), [whenAllowed]);
  const addVideosAsk = useCallback((files: File[]) => whenAllowed(files, (f) => addVideosRef.current(f)), [whenAllowed]);

  useEffect(() => {
    const over = (e: DragEvent) => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); } };
    const enter = (e: DragEvent) => { if (e.dataTransfer?.types.includes("Files")) { depth.current++; setDragging(true); } };
    const leave = () => { depth.current = Math.max(0, depth.current - 1); if (depth.current === 0) setDragging(false); };
    const drop = (e: DragEvent) => { if (!e.dataTransfer?.types.includes("Files")) return; e.preventDefault(); depth.current = 0; setDragging(false); void filesFromDrop(e.dataTransfer).then(add); };
    const paste = (e: ClipboardEvent) => { const f = Array.from(e.clipboardData?.files ?? []); if (f.length && !(e.target as HTMLElement | null)?.closest("input,textarea")) { e.preventDefault(); add(f); } };
    window.addEventListener("dragover", over); window.addEventListener("dragenter", enter); window.addEventListener("dragleave", leave); window.addEventListener("drop", drop); window.addEventListener("paste", paste);
    return () => { window.removeEventListener("dragover", over); window.removeEventListener("dragenter", enter); window.removeEventListener("dragleave", leave); window.removeEventListener("drop", drop); window.removeEventListener("paste", paste); };
  }, [add]);

  // ---- after an upload the server lists a photo a moment after it took the file: look again until every new photo is there (or about a minute has passed)
  const itemsRef = useRef(lib.items); itemsRef.current = lib.items;
  const kindRef = useRef(lib.kind); kindRef.current = lib.kind;
  const browsing = useRef(true); browsing.current = !lib.query.trim() && lib.filter.kind === "all";   // a search or a filter shows its own list: nothing to wait for there
  const settleRun = useRef(0);
  const [settling, setSettling] = useState(0);   // how many new photos are still on their way to the grid
  useEffect(() => () => { settleRun.current = -1; }, []);
  const settle = useCallback(async (ids: string[]) => {
    const my = ++settleRun.current;
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    for (const ms of SETTLE_DELAYS_MS) {
      if (ms) await wait(ms);
      if (settleRun.current !== my) return;
      await refreshRef.current();
      await wait(80);   // let the list state land
      if (settleRun.current !== my) return;
      const left = browsing.current ? pendingIds(ids, itemsRef.current).length : 0;
      setSettling(left);
      if (!left) return;
    }
    setSettling(0);
  }, []);

  // ---- videos that became ready together: ONE reload of the list for the group. The list may take a moment to show a new item, so look again a couple of times (the tiles wait) and let the
  // slower settle() above finish the rest in the background.
  readyRef.current = async (items: Photo[]) => {
    const ids = items.map((p) => p.id);
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    for (const ms of [0, 900, 1800]) {
      if (ms) await wait(ms);
      await refreshRef.current();
      await wait(80);
      if (!browsing.current || pendingIds(ids, itemsRef.current).length === 0) return;
    }
    void settle(ids);
  };

  // ---- when the queue finishes: refresh, and offer to organise a big batch
  useEffect(() => {
    const s = up.summary;
    if (s.total === 0 || s.finished < s.total || s.active > 0) return;
    if (doneRef.current === s.done + s.duplicates + s.failed + s.total) return;
    doneRef.current = s.done + s.duplicates + s.failed + s.total;
    void settle(up.queue.readyIds());
    if (s.done >= ORGANIZE_FROM && lib.summary?.organize === "ask") setOrganize(batchStart.current);
    else if (s.done >= ORGANIZE_FROM && lib.summary?.organize === "always") setOrganize(batchStart.current);
  }, [up.summary]); // eslint-disable-line react-hooks/exhaustive-deps

  // a finished upload with nothing to fix says so for a few seconds, then leaves (it must not sit over the page; anything that needs attention stays)
  useEffect(() => {
    const s = up.summary;
    if (s.total === 0 || s.finished < s.total || s.failed || s.noSpace || s.unsupported) return;
    const id = window.setTimeout(() => up.queue.clearFinished(), 6000);
    return () => window.clearTimeout(id);
  }, [up.summary, up.queue]);

  const order = useMemo(() => lib.items.map((p) => p.id), [lib.items]);
  const selecting = sel.ids.length > 0;
  const endSelect = () => { setSel(emptySelection); setSelectMode(false); };
  const filterOn = lib.filter.kind !== "all";
  const storagePct = sum && sum.limit_bytes > 0 ? sum.used_bytes / sum.limit_bytes : 0;
  const tone = sum ? storageTone(sum) : "ok";
  const years = sum?.years.slice(0, 3) ?? [];
  const places = sum?.places.slice(0, 3) ?? [];
  const inCollection = lib.filter.kind === "collection" ? sum?.collections.find((c) => c.id === (lib.filter as any).value) : undefined;
  const tally = useMemo(() => kindTally(sel.ids, lib.items), [sel.ids, lib.items]);
  const room = videoRoom(tally.photos + tally.videos, maxSelect());   // R230: photos and videos are ONE total, the account's number from the server
  const toggleFilter = (f: Parameters<typeof lib.setFilter>[0]) => { const cur = lib.filter; lib.setFilter(cur.kind === f.kind && (cur as any).value === (f as any).value ? { kind: "all" } : f); };

  function makeVideo(ids: string[]) {
    const byId = new Map(lib.items.map((p) => [p.id, p] as const));
    const picks = ids.map((id) => byId.get(id)).filter(Boolean).map((p) => ({ id: p!.id, thumb_url: p!.thumb_url, kind: p!.kind, ...(p!.kind === "video" ? { duration: p!.duration, hasAudio: p!.hasAudio, ...(!p!.original ? { legacy: true } : {}) } : {}) }));
    try { sessionStorage.setItem(HANDOFF, JSON.stringify(picks.slice(0, maxSelect()))); } catch { /* full: the composer opens without them */ }
    location.assign("/new");
  }
  async function doDelete(ids: string[]) {
    setDeleting(true);
    const ok = await deletePhotos(ids);
    setDeleting(false); setConfirm(null);
    if (ok) { setSel(emptySelection); setSelectMode(false); setViewer(null); await lib.refresh(); }   // the selection is gone with its items: the page is back to browsing
    else toast.show(t("media.delete_error"));
  }
  async function addTo(cid: string, ids: string[], name: string) {
    const ok = await addToCollection(cid, ids);
    if (ok) { toast.show(t("media.collection_added", { name })); setSel(emptySelection); void lib.loadSummary(); } else toast.show(t("media.collection_error"));
  }
  async function createAndAdd() {
    const name = newName?.trim(); const ids = pendingAdd ?? [];
    setNewName(null); setPendingAdd(null);
    if (!name) return;
    const c = await createCollection(name);
    if (!c) { toast.show(t("media.collection_error")); return; }
    if (ids.length) await addTo(c.id, ids, c.name); else void lib.loadSummary();
  }

  // ---- the Add control: one button; with videos on offer it opens a small menu (Photos, Videos), else it adds photos straight away
  const videosOffered = gate.state === "ok" || gate.state === "blocked";
  const blockedLine = gate.state === "blocked" ? blockedWords(gate, t, sum, nameOfPlan(gate.plan)) : "";
  function addControl(primary = false) {
    const cls = `btn ${primary ? "btn-primary" : "btn-tonal"}`;
    if (!videosOffered) return <button type="button" className={cls} onClick={() => input.current?.click()} disabled={sum?.read_only}><Icon name="addphoto" size={18} />{t("media.add_photos")}</button>;
    return (
      <Menu label={t("media.add")} triggerClass={cls} trigger={<><Icon name="plus" size={18} />{t("media.add")}<Icon name="chevdown" size={16} /></>} align="end"
        items={[
          { id: "photos", label: <span className="mmenu-l"><Icon name="addphoto" size={20} />{t("media.v_menu_photos")}</span>, disabled: sum?.read_only },
          { id: "videos", disabled: gate.state === "blocked", label: <span className="mmenu-l mmenu-two"><Icon name="videoadd" size={20} /><span><span>{t("media.v_menu_videos")}</span>{blockedLine && <small className="clip-menu-why">{blockedLine}</small>}</span></span> },
        ]}
        onPick={(id) => { if (id === "photos") input.current?.click(); else videoInput.current?.click(); }} />
    );
  }

  const counts = lib.counts;
  const emptyOf = (k: typeof lib.kind) => k === "video" ? { title: t("media.v_empty_videos_title"), body: gate.state === "blocked" ? blockedLine : gate.state === "paused" ? t("media.v_paused_note") : t("media.v_empty_videos_body"), action: gate.state === "ok" ? <button type="button" className="btn btn-primary" onClick={() => videoInput.current?.click()}><Icon name="videoadd" size={18} />{t("media.v_empty_videos_action")}</button> : undefined }
    : k === "photo" ? { title: t("media.v_empty_photos_title"), body: t("media.v_empty_photos_body"), action: <button type="button" className="btn btn-primary" onClick={() => input.current?.click()} disabled={sum?.read_only}><Icon name="addphoto" size={18} />{t("media.v_empty_photos_action")}</button> }
    : { title: t("media.empty_title"), body: t("media.empty_body"), action: addControl(true) };
  const noMatch = lib.kind === "video" ? { title: t("media.v_no_match_videos") } : lib.kind === "photo" ? { title: t("media.v_no_match_photos") } : { title: t("media.no_match"), body: t("media.no_match_body") };
  const pendingOn = vids.snap.tiles.length > 0;

  let body: React.ReactNode;
  if (lib.error === "search" && lib.items.length === 0 && lib.query.trim()) body = <EmptyState title={t("media.search_error")} action={<button type="button" className="btn btn-primary" onClick={() => void lib.refresh()}>{t("gen.retry")}</button>} />;
  else if (lib.error === "load" && lib.items.length === 0) body = <EmptyState title={t("media.load_error")} action={<button type="button" className="btn btn-primary" onClick={() => void lib.refresh()}>{t("gen.retry")}</button>} />;
  else if (settling > 0 && lib.items.length === 0 && !lib.query && !filterOn) body = <div className="mgrid" role="status" aria-label={t("gen.loading")}>{Array.from({ length: Math.min(settling, 24) }, (_, i) => <div key={i} className="mtile skeleton" />)}</div>;
  else if (lib.loading && lib.items.length === 0) body = <div className="mgrid" role="status" aria-label={t("gen.loading")}>{Array.from({ length: 12 }, (_, i) => <div key={i} className="mtile skeleton" />)}</div>;
  else if (!lib.query && !filterOn && lib.items.length === 0) body = pendingOn ? null : <EmptyState {...emptyOf(lib.kind)} />;
  else if (lib.items.length === 0) body = <EmptyState {...noMatch} />;
  else body = <MediaGrid items={lib.items} grouped={!lib.query.trim() && lib.filter.kind !== "collection"} selection={sel} onSelection={setSel} onOpen={(id) => setViewer(order.indexOf(id))} selectOnly={selectMode} max={maxSelect()} hasMore={lib.more} onMore={lib.loadMore} />;

  const confirmTally = confirm ? kindTally(confirm, lib.items) : { photos: 0, videos: 0 };
  const dt = confirm ? deleteTitleKey(confirmTally.photos || (confirmTally.videos ? 0 : confirm.length), confirmTally.videos) : null;
  const hasAny = lib.items.length > 0;

  return (
    <section className="page mpage">
      <header className="page-head">
        <h1 className="h1">{t("media.title")}</h1>
        <div className="page-tools">
          <div className="search-pill is-open msearch" role="search"><Icon name="search" size={18} /><input ref={search} type="search" value={lib.query} placeholder={t("media.search_ph")} aria-label={t("media.search_label")} onChange={(e) => lib.setQuery(e.target.value)} />{lib.searching && <Spinner />}</div>
          {hasAny && <button type="button" className="btn btn-quiet" aria-pressed={selectMode} onClick={() => (selectMode ? endSelect() : setSelectMode(true))}>{t(selectMode ? "media.select_done" : "media.select")}</button>}
          {addControl()}
        </div>
        <input ref={input} type="file" hidden tabIndex={-1} accept={deviceAccept(videosOffered)} multiple onChange={(e) => { add(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        {videosOffered && <input ref={videoInput} type="file" hidden tabIndex={-1} multiple accept="video/mp4,video/quicktime,video/webm,video/x-m4v,.mp4,.m4v,.mov,.webm" onChange={(e) => { addVideosAsk(Array.from(e.target.files ?? [])); e.target.value = ""; }} />}
      </header>

      {privacy && <p className="privacy-note"><span>{t("media.privacy")}</span><button type="button" className="btn btn-line btn-sm" onClick={() => { setPrivacy(false); try { localStorage.setItem(PRIVACY_KEY, "1"); } catch { /* private mode */ } }}>{t("media.privacy_dismiss")}</button></p>}
      {sum?.read_only && <p className="notice notice-warn" role="status">{t("media.read_only")}</p>}
      {(up.summary.storageFull || (sum && tone === "full" && !sum.read_only)) && <p className="notice notice-warn" role="status"><span><strong>{t("media.storage_full")}</strong> {t("media.storage_full_body")}</span></p>}
      <UploadBanner queue={up.queue} summary={up.summary} onDismiss={() => up.queue.clearFinished()} />

      {sum && storagePct >= 0.5 && <p className={`storage tone-${tone}`} aria-label={t("media.storage_a11y", { used: formatBytes(sum.used_bytes, locale), limit: formatBytes(sum.limit_bytes, locale) })}><span className="storage-bar" aria-hidden="true"><i style={{ width: `${Math.min(100, Math.round(storagePct * 100))}%` }} /></span><span>{t("media.storage", { used: formatBytes(sum.used_bytes, locale), limit: formatBytes(sum.limit_bytes, locale) })}</span></p>}

      <div className="mkind-bar"><KindFilter value={lib.kind} counts={counts} onChange={lib.setKind} /></div>
      {lib.chips.length > 0 && <div className="chips mchips" aria-live="polite">{lib.chips.map((c) => <button key={c.label} type="button" className="chip is-on" aria-label={t("media.chip_remove", { label: c.label })} onClick={() => lib.dropChip(c.label)}>{c.label}<Icon name="close" size={14} /></button>)}</div>}

      {!lib.query && sum && (years.length > 0 || places.length > 0 || sum.collections.length > 0) && (
        <div className="chips mfilters" role="group" aria-label={t("media.filter_collections")}>
          {years.map((y) => <button key={y.year} type="button" className="chip" aria-pressed={lib.filter.kind === "year" && (lib.filter as any).value === y.year} onClick={() => toggleFilter({ kind: "year", value: y.year })}>{y.year}</button>)}
          {places.map((p) => <button key={p.name} type="button" className="chip" aria-pressed={lib.filter.kind === "place" && (lib.filter as any).value === p.name} onClick={() => toggleFilter({ kind: "place", value: p.name })}>{p.name.split(",")[0]}</button>)}
          {sum.collections.map((c) => <button key={c.id} type="button" className="chip" aria-pressed={lib.filter.kind === "collection" && (lib.filter as any).value === c.id} onClick={() => toggleFilter({ kind: "collection", value: c.id })}>{c.emoji ? `${c.emoji} ` : ""}{c.name}<span className="chip-count">{c.counts ? (lib.kind === "all" ? c.counts.all : c.counts[lib.kind]) : c.count}</span></button>)}
          <button type="button" className="chip chip-add" onClick={() => { setPendingAdd([]); setNewName(""); }}><Icon name="folder" size={16} />{t("media.new_collection")}</button>
        </div>
      )}
      {inCollection && <p className="coll-bar"><span>{inCollection.name}</span><button type="button" className="btn btn-line btn-sm" onClick={async () => { if (await deleteCollection(inCollection.id)) { lib.setFilter({ kind: "all" }); void lib.loadSummary(); } else toast.show(t("media.collection_error")); }}>{t("media.collection_delete")}</button></p>}

      <PendingGrid snap={vids.snap} adder={vids.adder} t={t} />
      <PendingNotes snap={vids.snap} adder={vids.adder} limits={{ maxBytes: limits.maxBytes, maxMinutes: Math.round(limits.maxSeconds / 60), plan: nameOfPlan(vcaps?.requiresPlan) ?? undefined }} />

      {body}

      {(selecting || selectMode) && (
        <div className="selbar" role="toolbar" aria-label={t("media.selected_n", { n: sel.ids.length })}>
          <span className="selbar-n" role="status">{t("media.selected_n", { n: sel.ids.length })}</span>
          <Menu label={t("media.add_to_collection")} triggerClass="icon-btn" trigger={<Icon name="folderplus" size={22} />} align="end"
            items={[...(sum?.collections ?? []).map((c) => ({ id: c.id, label: `${c.emoji ? c.emoji + " " : ""}${c.name}`, disabled: !selecting })), { id: "__new", label: t("media.new_collection"), disabled: !selecting }]}
            onPick={(id) => { if (id === "__new") { setPendingAdd(sel.ids); setNewName(""); } else void addTo(id, sel.ids, sum?.collections.find((c) => c.id === id)?.name ?? ""); }} />
          <button type="button" className="icon-btn selbar-del" aria-label={t("media.delete")} disabled={!selecting} onClick={() => setConfirm(sel.ids)}><Icon name="trash" size={22} /></button>
          <button type="button" className="btn btn-primary selbar-go" disabled={!selecting || !room.fits} aria-describedby={!room.fits ? "selbar-room" : undefined} onClick={() => makeVideo(sel.ids)}><Icon name="newvideo" size={18} />{t("media.make_video_n", { n: sel.ids.length })}</button>
          <button type="button" className="icon-btn" aria-label={t("media.clear_selection")} onClick={endSelect}><Icon name="close" size={20} /></button>
          {!room.fits && <p id="selbar-room" className="selbar-room is-over" role="status">{t("media.v_room_over", { n: room.room })}{sum?.can_upgrade && <> <a className="cost-link" href="/wallet/">{t("media.v_see_plans")}</a></>}</p>}
        </div>
      )}

      {viewer !== null && lib.items[viewer] && <MediaViewer items={lib.items} index={viewer} onIndex={setViewer} onClose={() => setViewer(null)} onMakeVideo={(p) => makeVideo([p.id])} onDelete={(p) => setConfirm([p.id])}
        collections={sum?.collections ?? []} onAddToCollection={(cid, p) => void addTo(cid, [p.id], sum?.collections.find((c) => c.id === cid)?.name ?? "")} onNewCollection={(p) => { setPendingAdd([p.id]); setNewName(""); }} />}
      {confirm && dt && <Dialog title={t(dt.key, dt.params)} danger busy={deleting} confirmLabel={t("media.delete")} cancelLabel={t("media.cancel")} onCancel={() => setConfirm(null)} onConfirm={() => void doDelete(confirm)}>{t("media.delete_body")}</Dialog>}
      {newName !== null && (
        <Dialog title={t("media.new_collection")} confirmLabel={t("media.create")} cancelLabel={t("media.cancel")} onCancel={() => { setNewName(null); setPendingAdd(null); }} onConfirm={() => void createAndAdd()}>
          <input className="field" data-autofocus autoFocus maxLength={40} aria-label={t("media.collection_name")} placeholder={t("media.collection_name")} value={newName} onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void createAndAdd(); } }} />
        </Dialog>
      )}
      {organize !== false && <OrganizeSheet since={organize ?? undefined} onClose={() => setOrganize(false)} onDone={() => { setOrganize(false); toast.show(t("library.organize_done")); void lib.refresh(); }} />}
      {dragging && <div className="drop-veil" aria-hidden="true"><div className="drop-card"><Icon name="upload" size={32} /><p>{t("media.drop_here")}</p></div></div>}
      {toast.node}
      <AiConsentHost />
      <PhotoMetaHost />
      <Shortcuts />
    </section>
  );
}
