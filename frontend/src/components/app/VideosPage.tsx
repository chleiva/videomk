// Videos: a grid of real thumbnails (the making card first), a search pill, a New video button. No per-card buttons: the card opens the video, the ... menu holds the rest.
import "../../styles/app-b.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { EmptyState, Spinner, Thumb, useToast } from "../ui";
import { Dialog } from "../ui/Dialog";
import { AIcon as Icon } from "./icons";
import { Menu } from "./Menu";
import Shortcuts from "./Shortcuts";
import { useVideos } from "./useVideos";
import { AiConsentHost } from "./AiConsent";
import { aiConsentRefused, requestAiConsent } from "../../lib/aiConsentApi";
import { APP_PATHS, appUrl, siteUrl } from "../../lib/links";
import { LockedEmpty } from "./CreateLocked";
import { useCreateGate } from "./useCreateGate";
import { BADGE_FILES, liveStores } from "../../lib/stores";
import FilmStrip from "./FilmStrip";
import FixWordSheet from "./FixWordSheet";
import { agoParts, cardChips, cardTitle, editAndSendUrl, failedCardModel, filterVideos, formatDuration, isMaking, makingInfo, minutesLeft, sceneCounter, stripTiles } from "../../lib/videos";
import type { CardChip, ResumeOutcome, RetryOutcome, TaskItem } from "../../lib/videos";
import { promptFor } from "../../lib/prompts";
import { useLocale } from "../../lib/useLocale";

function ago(iso: string | null | undefined, tr: (k: string, p?: Record<string, number>) => string): string | null {
  const a = agoParts(iso);
  return a ? tr(a.key, a.params) : null;
}

/** length, shape and when: what the video is, in a few small words (failed and in-progress cards). */
function Chips({ chips, className }: { chips: CardChip[]; className: string }) {
  const { t } = useLocale();
  if (!chips.length) return null;
  return <ul className={className}>{chips.map((c) => <li key={c.kind}>{t(c.key, c.params as Record<string, number>)}</li>)}</ul>;
}

const UNDO_MS = 6000;
export const DELETE_HANDOFF = "vmk_delete_handoff";
const STEPS = ["making.step.script", "making.step.voice", "making.step.pictures", "making.step.final_cut"];
/** The video being made: one wide banner over the grid (design bar: the wait is a story, not a spinner). Title, one live line, the scenes filling a film strip, the time left.
 *  The strip and the live line come from the optional `making` object (docs/CREATE_API.md); a server that does not send it gets the four steps, as before. */
function MakingBanner({ v, sceneThumbs, onCancel }: { v: TaskItem; sceneThumbs: Record<string, string>; onCancel: (v: TaskItem) => void }) {
  const { t } = useLocale();
  const info = makingInfo(v.stage);
  const mins = minutesLeft(v.eta_seconds);
  const eta = mins === null ? null : mins <= 0 ? t("making.eta_under_minute") : t("making.eta_short", { n: mins });
  const scene = sceneCounter(v.making);
  const tiles = stripTiles(v.making, sceneThumbs, v.id);
  const live = v.making?.live_line || t(`making.line.${info.line}`);
  const line = scene && v.making?.live_line ? `${t("making.scene_counter", scene)} · ${live}` : scene ? `${t("making.scene_counter", scene)} · ${t(`making.line.${info.line}`)}` : live;
  const title = cardTitle(v) || promptFor(v.id) || t("gen.untitled");   // the server's title or first words of the request; else the sentence typed in this browser; never a bare "Untitled video" when something is known
  const chips = useMemo(() => cardChips(v), [v]);
  return (
    <div className="mkb" role="group" aria-label={t("making.a11y", { title, stage: line })}>
      <div className="mkb-text">
        <p className="mkb-title">{title}</p>
        <Chips chips={chips} className="mkb-chips" />
        <p className="mkb-line" role="status"><Icon name="sparkle" size={18} /><span>{line}</span></p>
      </div>
      {tiles.length > 0 ? <FilmStrip tiles={tiles} className="mkb-strip" /> : (
        <ol className="mkb-steps" aria-hidden="true">
          {STEPS.map((k, i) => <li key={k} className={i < info.current ? "is-done" : i === info.current ? "is-now" : ""}><span>{t(k)}</span></li>)}
        </ol>
      )}
      <div className="mkb-end">
        {eta && <p className="mkb-eta">{eta}</p>}
        <button type="button" className="mkb-cancel" aria-label={t("making.cancel_a11y", { title })} onClick={() => onCancel(v)}>{t("making.cancel")}</button>
      </div>
    </div>
  );
}

function Card({ v, thumb, onCopied, onRetry, onResume, onRemove, onDelete, onFixWord }: { v: TaskItem; thumb?: string; onCopied: () => void; onRetry: (id: string) => Promise<void>; onResume: (id: string) => Promise<void>; onRemove: (id: string) => Promise<void>; onDelete: (id: string) => void; onFixWord: (id: string) => void }) {
  const { t } = useLocale();
  const [busy, setBusy] = useState<"retry" | "resume" | "remove" | null>(null);
  const act = async (what: "retry" | "resume" | "remove") => { if (busy) return; setBusy(what); try { await (what === "retry" ? onRetry(v.id) : what === "resume" ? onResume(v.id) : onRemove(v.id)); } finally { setBusy(null); } };
  const failed = v.status === "error" || v.status === "rejected";
  const model = useMemo(() => (failed ? failedCardModel(v) : null), [v, failed]);
  const title = (model ? model.title : cardTitle(v)) || t("gen.untitled");
  const dur = formatDuration(v.duration_s);
  const remember = () => { const u = v.video_url || v.download_url; if (u?.startsWith("http")) { try { sessionStorage.setItem(`vmk_play_url_${v.id}`, u); } catch { /* full */ } } };
  const watch = `${APP_PATHS.watch}?id=${encodeURIComponent(v.id)}`;
  const items = [
    ...(v.editable && v.status === "complete" ? [{ id: "edit", label: t("gen.edit"), href: `${APP_PATHS.edit}?id=${encodeURIComponent(v.id)}` }] : []),
    ...(v.can_fix_word && v.status === "complete" ? [{ id: "fix_word", label: t("fix.menu") }] : []),   // R406
    ...(v.status === "complete" ? [{ id: "copy", label: t("gen.copy_link") }] : []),
    ...(v.status === "complete" && v.download_url ? [{ id: "download", label: t("gen.download"), href: v.download_url }] : []),
    ...(v.status === "complete" ? [{ id: "delete", label: t("gen.delete"), danger: true }] : []),
  ];
  const copy = async () => { try { await navigator.clipboard.writeText(appUrl(APP_PATHS.watch, { id: v.id })); onCopied(); } catch { /* clipboard blocked */ } };
  return (
    <article className={`vtile ${failed ? "is-failed" : ""}`}>
      {failed ? (
        <div className="vtile-fail">
          <p className="vtile-title">{title}</p>
          <Chips chips={model!.chips} className="vtile-chips" />
          <p className="vtile-stopped">{v.status === "rejected" ? (v.reject_reason || t("gen.rejected_default")) : model!.message ?? t(model!.whatStopped!)}</p>
          {model!.chargedLine && <p className="muted vtile-charged">{t(model!.chargedLine)}</p>}
          <div className="vtile-actions">
            {model!.primary.kind !== "none" && (
              <div className="vtile-primary">
                {model!.primary.kind === "edit"
                  ? <a className="btn btn-tonal btn-sm" href={editAndSendUrl(v)} aria-disabled={busy !== null || undefined}><Icon name="edit" size={16} />{t(model!.primary.labelKey!)}</a>
                  : <button type="button" className="btn btn-tonal btn-sm" disabled={busy !== null} aria-busy={busy === "retry" || busy === "resume"} onClick={() => void act(model!.primary.kind === "resume" ? "resume" : "retry")}>{busy === "retry" || busy === "resume" ? <Spinner /> : <Icon name="retry" size={16} />}{t(model!.primary.labelKey!)}</button>}
                {model!.primary.hintKey && <p className="vtile-hint">{t(model!.primary.hintKey)}</p>}
              </div>
            )}
            <button type="button" className="btn btn-line btn-sm" disabled={busy !== null} aria-busy={busy === "remove"} onClick={() => void act("remove")}>{busy === "remove" && <Spinner />}{t("gen.remove")}</button>
          </div>
        </div>
      ) : (
        <a href={watch} onClick={remember} className="vtile-link" aria-label={dur ? t("gen.watch_duration", { title, duration: dur }) : t("gen.watch", { title })}>
          <span className="vtile-thumb"><Thumb id={v.id} src={thumb} fallback={[v.preview_gif_url, v.cover_url]} duration={dur} />{v.aspect && v.aspect !== "16:9" && <span className="asp">{v.aspect}</span>}</span>
          <p className="vtile-title">{title}</p>
          <p className="vtile-meta">{[ago(v.created_at, t), v.aspect || "16:9"].filter(Boolean).join(" · ")}</p>
        </a>
      )}
      {items.length > 0 && <Menu className="vtile-menu" triggerClass="icon-btn vtile-more" label={t("gen.more")} trigger={<Icon name="dots" size={20} />} items={items} align="end" onPick={(id) => { if (id === "copy") void copy(); else if (id === "fix_word") onFixWord(v.id); else if (id === "delete") onDelete(v.id); }} />}
    </article>
  );
}

export default function VideosPage() {
  const { t, locale } = useLocale();
  const gate = useCreateGate();
  const { items, thumbs, sceneThumbs, state, reload, retry, resume, remove, cancel, hide, unhide, destroy } = useVideos();
  const [fixing, setFixing] = useState<string | null>(null);                               // R406: the video whose "A word or name is wrong" sheet is open
  const [stopping, setStopping] = useState<{ v: TaskItem; busy: boolean } | null>(null);   // "Stop making this video?"
  const pending = useRef<{ id: string; timer: number } | null>(null);                      // the video waiting out its Undo time
  const [q, setQ] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const toast = useToast();

  useEffect(() => {   // right after creating a video the composer sends us here with ?started=1: one calm line, then the address is cleaned
    const u = new URL(location.href);
    if (u.searchParams.get("new") === "1") { u.pathname = "/new"; u.searchParams.delete("new"); location.replace(u.pathname + u.search); return; }   // old links: /generations?new=1&prompt=...
    if (u.searchParams.get("started") === "1") { toast.show(t("gen.started")); u.searchParams.delete("started"); history.replaceState(null, "", u.pathname + (u.search || "")); }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {   // "/" focuses the search (Shortcuts asks the page; answering with preventDefault means "handled")
    const on = (e: Event) => { e.preventDefault(); input.current?.focus(); };
    window.addEventListener("vmk:search", on);
    return () => window.removeEventListener("vmk:search", on);
  }, []);

  const RETRY_KEY: Record<Exclude<RetryOutcome, { ok: true }>["kind"], string> = { attachments: "gen.retry_attachments", limit: "gen.retry_limit", rejected: "gen.retry_rejected", credits: "gen.retry_credits", gone: "gen.retry_gone", unsupported: "gen.retry_unsupported", paused: "gen.retry_error", consent: "consent.ai_err_required", error: "gen.retry_error" };
  // R269: a 403 ai_consent_required is never "not supported": the sheet asks, and when the person agrees the same call goes again (Not now: nothing is sent)
  const onRetry = async (id: string) => { let out = await retry(id); if (!out.ok && out.kind === "consent") { aiConsentRefused(); if (await requestAiConsent()) out = await retry(id); } if (out.ok) { toast.show(t("gen.retry_started")); window.scrollTo({ top: 0, behavior: "smooth" }); } else toast.show(out.message || t(RETRY_KEY[out.kind])); };
  const RESUME_KEY: Record<Exclude<ResumeOutcome, { ok: true }>["kind"], string> = { not_failed: "gen.resume_not_failed", not_resumable: "gen.resume_not_resumable", resume_limit: "gen.resume_limit", gone: "gen.retry_gone", unsupported: "gen.resume_unsupported", maintenance: "gen.resume_error", consent: "consent.ai_err_required", error: "gen.resume_error" };
  const onResume = async (id: string) => { let out = await resume(id); if (!out.ok && out.kind === "consent") { aiConsentRefused(); if (await requestAiConsent()) out = await resume(id); } if (out.ok) { toast.show(t("gen.resume_started")); window.scrollTo({ top: 0, behavior: "smooth" }); } else toast.show(out.message || t(RESUME_KEY[out.kind])); };
  const onRemove = async (id: string) => { toast.show(t((await remove(id)) ? "gen.removed" : "gen.remove_error")); };

  // ---- cancel a video that is being made: one question, then the credits are back
  const CANCEL_KEY: Record<Exclude<Awaited<ReturnType<typeof cancel>>, { ok: true }>["kind"], string> = { try_again: "making.cancel_error", done: "making.cancel_done", gone: "gen.retry_gone", unsupported: "making.cancel_unsupported", error: "making.cancel_error" };
  const stop = async () => {
    if (!stopping || stopping.busy) return;
    setStopping({ ...stopping, busy: true });
    const out = await cancel(stopping.v.id);
    setStopping(null);
    toast.show(out.ok ? (out.refunded > 0 ? t("making.cancelled_refund", { n: out.refunded }) : t("making.cancelled")) : out.kind === "done" || out.kind === "unsupported" ? t(CANCEL_KEY[out.kind]) : out.message || t(CANCEL_KEY[out.kind]));
  };

  // ---- delete a finished video: it leaves at once, "Deleted · Undo" for a few seconds, and only then is it really deleted (the server has no bin)
  const commit = (keepalive = false) => {
    const p = pending.current;
    if (!p) return;
    pending.current = null; window.clearTimeout(p.timer);
    void destroy(p.id, keepalive).then((out) => { if (!out.ok) toast.show(out.message || t("gen.delete_error")); });
  };
  const undo = () => { const p = pending.current; if (!p) return; pending.current = null; window.clearTimeout(p.timer); unhide(p.id); toast.show(null, 1); };
  const onDelete = (id: string) => {
    commit();   // an earlier delete is final now: one Undo at a time
    hide(id);
    pending.current = { id, timer: window.setTimeout(() => commit(), UNDO_MS) };
    toast.show(<><span>{t("gen.deleted")}</span><span className="toast-sep" aria-hidden="true">·</span><button type="button" onClick={undo}>{t("gen.undo")}</button></>, UNDO_MS);
  };
  useEffect(() => {
    const leave = () => commit(true);   // leaving before the Undo time is over: the delete is sent now, and survives the navigation
    window.addEventListener("pagehide", leave);
    let id: string | null = null;   // the Watch page's "Delete video" hands the video over and comes here, so there is ONE place that deletes and one Undo
    try { id = sessionStorage.getItem(DELETE_HANDOFF); sessionStorage.removeItem(DELETE_HANDOFF); } catch { /* private mode */ }
    if (id) onDelete(id);
    return () => { window.removeEventListener("pagehide", leave); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const making = useMemo(() => items.filter(isMaking), [items]);
  const rest = useMemo(() => filterVideos(items.filter((i) => !isMaking(i)), q), [items, q]);
  const showMaking = !q.trim();

  let body: React.ReactNode;
  if (state === "loading") {
    body = <div className="vgrid" role="status" aria-label={t("gen.loading")}>{[0, 1, 2, 3].map((i) => <div key={i} className="vtile"><div className="skeleton vskel" /><div className="skeleton vskel-line" /></div>)}</div>;
  } else if (state === "error" && items.length === 0) {
    body = <EmptyState title={t("gen.load_error")} action={<button type="button" className="btn btn-primary" onClick={reload}>{t("gen.retry")}</button>} />;
  } else if (items.length === 0) {
    body = gate.state === "locked" && gate.lock
      ? <LockedEmpty lock={gate.lock} credits={gate.wallet} t={t} locale={locale} stores={liveStores()} files={BADGE_FILES} home={siteUrl("/", locale)} />   // R443: a free web account is told what to do, not sent to a button that leads to a lock
      : <EmptyState title={t("gen.empty_title")} body={t("gen.empty_body")} action={gate.state === "open" ? <a href="/new" className="btn btn-primary">{t("gen.empty_cta")}</a> : undefined} />;   // no button until the wallet is read: it would flash and then change
  } else {
    body = (
      <>
        {showMaking && making.map((m) => <MakingBanner key={m.id} v={m} sceneThumbs={sceneThumbs} onCancel={(v) => setStopping({ v, busy: false })} />)}
        <div className="vgrid">
          {rest.map((v) => <Card key={v.id} v={v} thumb={thumbs[v.id]} onCopied={() => toast.show(t("gen.link_copied"))} onRetry={onRetry} onResume={onResume} onRemove={onRemove} onDelete={onDelete} onFixWord={setFixing} />)}
        </div>
        {q.trim() && rest.length === 0 && <p className="muted vempty" role="status">{t("gen.search_none", { q: q.trim() })}</p>}
      </>
    );
  }

  return (
    <section className="page vpage">
      <header className="page-head">
        <h1 className="h1">{t("gen.nav_label")}</h1>
        <div className="page-tools">
          {items.length > 0 && <div className="search-pill is-open vsearch" role="search"><Icon name="search" size={18} /><input ref={input} type="search" value={q} placeholder={t("gen.search")} aria-label={t("gen.search_ph")} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setQ(""); }} /></div>}
          {!(state === "ready" && items.length === 0) && <a href="/new" className="btn btn-primary vnew"><Icon name="newvideo" size={18} />{t("gen.new_video")}</a>}
        </div>
      </header>
      {body}
      {fixing && <FixWordSheet videoId={fixing} onClose={() => setFixing(null)} onStarted={() => void reload()} />}
      {stopping && <Dialog title={t("making.cancel_title")} confirmLabel={t("making.cancel_stop")} cancelLabel={t("making.cancel_keep")} danger busy={stopping.busy} onConfirm={() => void stop()} onCancel={() => { if (!stopping.busy) setStopping(null); }}>{t("making.cancel_body")}</Dialog>}
      {toast.node}
      <AiConsentHost />
      <Shortcuts />
    </section>
  );
}
