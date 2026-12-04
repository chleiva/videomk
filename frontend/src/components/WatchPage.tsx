// The watch page (docs/WEB_REDESIGN_2026.md, docs/UX_2026_REDESIGN.md 4.1): the video, one caption line, ONE row of icons (Share, Save, Edit, Info, More).
// "Make another" lives on the end card and in More. No labels around the player. Logic in lib/player.ts.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Player from "./Player";
import type { PlayerMeta } from "./Player";
import { PIcon } from "./PlayerIcons";
import { AIcon } from "./app/icons";
import FilmStrip from "./app/FilmStrip";
import ReportSheet from "./ReportSheet";
import ShareSheet from "./ShareSheet";
import { Sheet, Spinner, useToast } from "./ui";
import { IconButton } from "./ui/IconButton";
import { Button } from "./ui/Button";
import { Dialog } from "./ui/Dialog";
import { cancelVideo, requestExperimentalRefund } from "../lib/api";
import { parseVideoRefund, refundView } from "../lib/experimentalRefund";
import type { VideoRefund } from "../lib/experimentalRefund";
import { getCapabilities } from "../lib/create";
import { experimentalLabel, parseVideoLook } from "../lib/looks";
import { leftOutLine } from "../lib/attachItems";
import type { ExperimentalCaps, LooksCaps, VideoLook } from "../lib/looks";
import { authedCall, getAuthorizationHeader } from "../lib/auth";
import { apiGateway } from "../lib/config";
import { currentLocaleHeaders } from "../lib/i18n";
import { aspectLabel, aspectRatioOf, metaLine, safeFileName } from "../lib/player";
import { pickPrompt, promptFor } from "../lib/prompts";
import { shareAvailable } from "../lib/share";
import { parseMaking, sceneCounter, stableSceneThumbs, stripTiles } from "../lib/videos";
import type { Making } from "../lib/videos";
import { useLocale } from "../lib/useLocale";
import DeliveryNote from "./DeliveryNote";   // AI flow slice 5: "What we did with your request"
import { parseDelivery } from "../lib/understood";
import type { DeliveryView } from "../lib/understood";

const POLL_MS = 5000;   // while the video is being made this page follows it (same call, same pace as the list)

interface Known { experimental?: boolean; experimental_refund?: VideoRefund; title?: string; editable?: boolean; duration_s?: number | null; preview_gif_url?: string | null; cover_url?: string | null; look?: VideoLook | null; aspect?: string | null }
const DELETE_HANDOFF = "vmk_delete_handoff";   // read by the Videos page, which deletes with "Deleted · Undo" (one place deletes)

/** "Whiteboard", "Cartoon · Fox, Bear · Hand-drawn board": the look the video got, in the server's own words when capabilities has them. */
export function lookSummary(look: VideoLook, caps: LooksCaps | null | undefined): string {
  const o = caps?.options.find((x) => x.id === look.applied);
  const name = o?.label ?? look.applied.charAt(0).toUpperCase() + look.applied.slice(1);
  const cast = look.cast.map((id) => caps?.cast?.members.find((m) => m.id === id)?.name ?? id.charAt(0).toUpperCase() + id.slice(1)).join(", ");
  const extras = look.extras.flatMap((id) => o?.extras.find((e) => e.id === id)?.label ?? []).join(", ");
  return [name, cast, extras].filter(Boolean).join(" · ");
}
type View = { state: "loading" } | { state: "error" } | { state: "making"; making: Making | null } | { state: "failed" } | { state: "ready"; url: string };

/** What the list already told us about this video (title, editable, duration), from the session cache the list writes. */
function known(id: string): Known {
  try { const items = JSON.parse(sessionStorage.getItem("vmk_tasks") || "[]"); return (Array.isArray(items) ? items : []).find((x: any) => x?.id === id) || {}; } catch { return {}; }
}

export default function WatchPage() {
  const { t, locale } = useLocale();
  const id = useMemo(() => new URLSearchParams(location.search).get("id") || "", []);
  const info = useMemo(() => known(id), [id]);
  const [view, setView] = useState<View>({ state: "loading" });
  const [title, setTitle] = useState(info.title || "");
  const [description, setDescription] = useState("");
  const [prompt, setPrompt] = useState<string | null>(() => promptFor(id));
  const [sceneThumbs, setSceneThumbs] = useState<Record<string, string>>({});
  const [meta, setMeta] = useState<PlayerMeta | null>(null);
  const [sheet, setSheet] = useState(false);
  const [menu, setMenu] = useState(false);
  const [reporting, setReporting] = useState(false);   // R269: the "Report this video" sheet
  const [tries, setTries] = useState(0);
  const [look, setLook] = useState<VideoLook | null>(info.look ?? null);   // the look the video got (the record's `look`; absent on an older server)
  const [experimental, setExperimental] = useState<boolean>(info.experimental === true);   // R275: the record says its look is experimental: a small tag in Details
  const [expCaps, setExpCaps] = useState<ExperimentalCaps | undefined>(undefined);          // the server's word for the tag, read with the looks when Details opens
  const [xref, setXref] = useState<VideoRefund | undefined>(info.experimental_refund);        // R277: this video's one-time goodwill refund (an offer, or refunded); absent while the server does not offer it
  const [xrefAsk, setXrefAsk] = useState<"ask" | "busy" | null>(null);
  const [looks, setLooks] = useState<LooksCaps | null>(null);              // the names of looks and characters, read when Details opens
  const [stopping, setStopping] = useState<"ask" | "busy" | null>(null);
  const [leftOut, setLeftOut] = useState<string | null>(null);   // R250: what the server says about what was left out, once the video is done (nothing when everything was used)
  const [did, setDid] = useState<DeliveryView | null>(null);     // AI flow slice 5: the delivery record of a finished video, as rows (null: no record, nothing is drawn)
  const toast = useToast();
  const menuRef = useRef<HTMLDivElement>(null);
  const moreRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!id) { setView({ state: "error" }); return; }
    let alive = true, timer: number | undefined;
    setView({ state: "loading" });
    const load = async (first: boolean) => {
      try {
        const { res: r } = await authedCall((a) => fetch(apiGateway.getVideo(a.userId, id), { headers: { Authorization: a.Authorization, ...currentLocaleHeaders() } }));   // R442: a 401 refreshes once, then asks to sign in
        if (!alive) return;
        if (r.status === 409) {
          let b: any = null; try { b = await r.json(); } catch { /* no body */ }
          if (!alive) return;
          const st = String(b?.status || "").toUpperCase();
          if (st === "ERROR" || st === "FAILED" || st === "REJECTED" || st === "CANCELLED") { setView({ state: "failed" }); return; }
          const making = parseMaking(b?.making);   // optional (docs/CREATE_API.md "Making status"): without it the page says "Still being made" as before
          setSceneThumbs((p) => stableSceneThumbs(p, [{ id, making }]));
          setView({ state: "making", making });
          timer = window.setTimeout(() => void load(false), POLL_MS);   // follow it until it is ready: the player then appears by itself
          return;
        }
        if (!r.ok) throw new Error(String(r.status));
        const j = await r.json();
        if (!alive) return;
        if (typeof j?.title === "string" && j.title.trim()) setTitle(j.title);
        if (typeof j?.description === "string") setDescription(j.description);
        setPrompt((p) => pickPrompt(j?.prompt, p));
        setLook((l) => parseVideoLook(j?.look) ?? l);
        if (j?.experimental === true) setExperimental(true);
        setXref(parseVideoRefund(j?.experimental_refund));
        setLeftOut(leftOutLine(j));
        setDid(parseDelivery(j));
        if (typeof j?.url === "string") setView({ state: "ready", url: j.url });
        else setView({ state: "error" });
      } catch {
        if (!alive) return;
        if (first) setView({ state: "error" }); else timer = window.setTimeout(() => void load(false), POLL_MS * 2);   // one missed poll is not an error screen
      }
    };
    void load(true);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [id, tries]);

  // the More menu: closes with Escape or a click outside, focus goes back to its button
  useEffect(() => {
    if (!menu) return;
    const away = (e: MouseEvent) => { if (!menuRef.current?.contains(e.target as Node) && !moreRef.current?.contains(e.target as Node)) setMenu(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { setMenu(false); moreRef.current?.focus(); } };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", key);
    menuRef.current?.querySelector<HTMLElement>("a,button")?.focus();
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", key); };
  }, [menu]);

  const shown = title || t("gen.untitled");
  const url = view.state === "ready" ? view.url : null;
  const ratio = meta ? aspectLabel(meta.width, meta.height) : null;
  const ar = meta && meta.width > 0 && meta.height > 0 ? meta.width / meta.height : aspectRatioOf(info.aspect) ?? 16 / 9;   // R442: before the player knows the pixels, the list's shape (a 9:16 video is a tall box while it loads or says it could not load, not a wide pane)
  const caption = metaLine(meta?.duration || info.duration_s || null, meta?.width || 0, meta?.height || 0);

  // Share (R349, docs/SHARE_LINK_R349.md): one sheet with three choices, Share link (default), Share video file, Download. The link needs the share service (build setting) and is the owner's.
  const [sharing, setSharing] = useState(false);
  const canLink = shareAvailable() && info.editable !== false;

  // Save: ask for the attachment link (the server names the file) and let the browser download it; the page stays.
  const [saving, setSaving] = useState(false);
  const save = useCallback(async () => {
    if (saving) return;
    setSaving(true);
    try {
      const { Authorization, userId } = await getAuthorizationHeader();
      if (!userId) return;
      const r = await fetch(`${apiGateway.getVideo(userId, id)}?download=1`, { headers: { Authorization, ...currentLocaleHeaders() } });
      const j = r.ok ? await r.json() : null;
      if (typeof j?.url !== "string") throw new Error("no url");
      const a = document.createElement("a");
      a.href = j.url; a.download = safeFileName(shown); a.rel = "noopener"; document.body.appendChild(a); a.click(); a.remove();
    } catch { toast.show(t("watch.load_error")); }
    finally { setSaving(false); }
  }, [id, saving, shown, t, toast]);

  useEffect(() => { if (!sheet || !look || looks) return; let alive = true; void getCapabilities().then((c) => { if (alive && c?.looks) setLooks(c.looks); if (alive) setExpCaps(c?.experimental); }); return () => { alive = false; }; }, [sheet, look, looks]);

  // R277: the one-time courtesy for an experimental video. One row in Details, ONE confirmation, then a calm line. The server decides (switch, days, whether this account used it).
  const rv = refundView(experimental, expCaps?.refund, xref);
  const takeRefund = async () => {
    if (xrefAsk === "busy") return;
    setXrefAsk("busy");
    const out = await requestExperimentalRefund(id);
    setXrefAsk(null);
    if (out.ok) {
      const at = out.at ?? new Date().toISOString();
      setXref({ state: "refunded", credits: out.credits, at });
      setExpCaps((c) => ({ ...(c ?? { looks: [], notes: {} }), refund: { days: c?.refund?.days ?? 14, used: { at, credits: out.credits } } }));
      toast.show(out.message || t("watch.xref_done", { n: out.credits, names: rv?.kind === "offer" ? rv.names : "" }));   // R412: the server's own sentence names the real feature
      return;
    }
    if (out.kind === "used" || out.kind === "unavailable") setXref(undefined);   // it is not on offer any more: the row goes, the server's own sentence says why
    toast.show(out.message || t("watch.xref_error"));
  };

  // Cancel while it is being made: one question, the credits come back, then the list (where it can be tried again or removed)
  const stop = async () => {
    if (stopping === "busy") return;
    setStopping("busy");
    const out = await cancelVideo(id);
    setStopping(null);
    if (out.ok) { location.assign("/generations"); return; }
    if (out.kind === "done") { setTries((n) => n + 1); toast.show(t("making.cancel_done")); return; }
    toast.show(out.kind === "unsupported" ? t("making.cancel_unsupported") : out.kind === "gone" ? t("gen.retry_gone") : out.message || t("making.cancel_error"));
  };
  // Delete: the Videos page does it, with "Deleted · Undo"
  const del = () => { try { sessionStorage.setItem(DELETE_HANDOFF, id); } catch { return; } location.assign("/generations"); };

  const copyInfo = async () => {
    try { await navigator.clipboard.writeText(description); toast.show(t("watch.copied")); } catch { toast.show(t("watch.share_failed")); }
  };

  const newHref = "/new";
  // "Make another": the same subject, pre-filled in Create with one thing changed (the person still presses Create; nothing is made from here)
  const otherLang = locale === "es" ? "en" : "es";
  const subject = (prompt || shown).slice(0, 500);
  const againHref = (o: { aspect?: string; minutes?: number; language?: string }) => `/new?${new URLSearchParams({ prompt: subject, ...(o.aspect ? { aspect: o.aspect } : {}), ...(o.minutes ? { minutes: String(o.minutes) } : {}), ...(o.language ? { language: o.language } : {}) }).toString()}`;
  const feedbackHref = `/feedback?from=after_video&video=${encodeURIComponent(id)}`;

  return (
    <section className="watch">
      <a className="watch-back" href="/generations" onClick={(e) => { if (document.referrer.startsWith(location.origin) && history.length > 1) { e.preventDefault(); history.back(); } }}><PIcon name="back" size={20} /><span>{t("watch.back_short")}</span></a>
      <div className="watch-grid">
        <div className="watch-main">
          <div className="watch-stage" style={{ ["--ar" as any]: String(ar) }} data-aspect={ratio ?? undefined}>
            {view.state === "ready" && url ? (
              <Player src={url} title={shown} poster={info.cover_url || info.preview_gif_url} onMeta={setMeta} newVideoHref={newHref} />
            ) : (
              <div className={`watch-state ${view.state === "making" ? "" : "is-shaped"}`} role={view.state === "loading" || view.state === "making" ? "status" : "alert"}>
                {view.state === "loading" && <Spinner />}
                {view.state === "making" && (() => {
                  const scene = sceneCounter(view.making);
                  return (
                    <div className="watch-making">
                      <p className="watch-making-line"><AIcon name="sparkle" size={18} /><span>{view.making?.live_line || t("watch.making")}</span></p>
                      <FilmStrip tiles={stripTiles(view.making, sceneThumbs, id)} className="watch-strip" />
                      {scene && <p className="watch-making-count">{t("making.scene_counter", scene)}</p>}
                      {view.making?.narration_line && <p className="watch-making-says">“{view.making.narration_line}”</p>}
                      <p className="watch-making-leave">{t("making.leave_promise")}</p>
                      <button type="button" className="mkb-cancel" onClick={() => setStopping("ask")}>{t("making.cancel")}</button>
                    </div>
                  );
                })()}
                {view.state === "error" && <><p>{t("watch.load_error")}</p><Button variant="tonal" onClick={() => setTries((n) => n + 1)}>{t("watch.retry")}</Button></>}
                {view.state === "failed" && <><p>{t("watch.failed")}</p><a className="btn btn-tonal" href="/generations">{t("watch.back")}</a></>}
              </div>
            )}
          </div>
          <div className="watch-under">
            <div className="watch-head">
              <h1 className="watch-title" title={shown}>{shown}</h1>
              {caption && <p className="watch-meta">{caption}</p>}
              {leftOut && view.state === "ready" && <p className="watch-meta watch-leftout" data-testid="left-out-line">{leftOut}</p>}
            </div>
            <div className="watch-actions" role="toolbar" aria-label={shown}>
              <button type="button" className="btn btn-primary watch-share" onClick={() => setSharing(true)} disabled={!url}><PIcon name="share" size={20} />{t("watch.share")}</button>
              <IconButton label={t("watch.save")} className="action" onClick={save} disabled={!url || saving}>{saving ? <Spinner /> : <PIcon name="download" />}</IconButton>
              {info.editable && <a className="icon-btn action" href={`/edit?id=${encodeURIComponent(id)}`} aria-label={t("watch.edit")} title={t("watch.edit")}><PIcon name="edit" /></a>}
              <span className="menu-anchor">
                <button ref={moreRef} type="button" className="icon-btn action" onClick={() => setMenu((m) => !m)} aria-label={t("watch.more")} title={t("watch.more")} aria-haspopup="menu" aria-expanded={menu}><PIcon name="more" /></button>
                {menu && (
                  <div ref={menuRef} className="menu" role="menu" aria-label={t("watch.more")}>
                    <button role="menuitem" type="button" onClick={() => { setMenu(false); setSheet(true); }} disabled={!url}><PIcon name="info" size={20} />{t("watch.info")}</button>
                    <a role="menuitem" href={feedbackHref}><PIcon name="chat" size={20} />{t("watch.feedback")}</a>
                    {url && <button role="menuitem" type="button" onClick={() => { setMenu(false); setReporting(true); }}><PIcon name="flag" size={20} />{t("watch.report")}</button>}
                    {url && <button role="menuitem" type="button" className="is-danger" onClick={() => { setMenu(false); del(); }}><AIcon name="trash" size={20} />{t("watch.delete")}</button>}
                  </div>
                )}
              </span>
            </div>
          </div>
        </div>
        <aside className="watch-side">
          {prompt && (
            <div className="watch-prompt">
              <p className="eyebrow">{t("watch.prompt")}</p>
              <p className="watch-prompt-text">{prompt}</p>
              <a className="watch-prompt-again" href={`/new?${new URLSearchParams({ prompt: prompt.slice(0, 500) }).toString()}`}>{t("watch.prompt_again")}</a>
            </div>
          )}
          {did && view.state === "ready" && <DeliveryNote view={did} t={t} />}
          <p className="eyebrow">{t("watch.another")}</p>
          <div className="watch-chips">
            <a className="chip" href={againHref({ aspect: "9:16", minutes: 0.5 })}><AIcon name="sparkle" size={15} />{t("watch.another_short")}</a>
            <a className="chip" href={againHref({ language: otherLang })}><AIcon name="sparkle" size={15} />{t(otherLang === "es" ? "watch.another_es" : "watch.another_en")}</a>
            <a className="chip" href={againHref({})}><AIcon name="sparkle" size={15} />{t("watch.another_again")}</a>
          </div>
        </aside>
      </div>

      {sheet && (
        <Sheet title={t("watch.info_title")} onClose={() => setSheet(false)}>
          <div className="info-body">
            {look && (
              <div className="info-look">
                <p className="eyebrow">{t("watch.look")}</p>
                <p className="info-look-name">{lookSummary(look, looks)}{look.by === "auto" && <span className="muted"> · {t("watch.look_auto")}</span>}{experimental && <span className="plan-tag look-exp" data-testid="info-experimental">{experimentalLabel(expCaps, t("create.experimental"))}</span>}</p>
                {look.why && <p className="muted">{look.why}</p>}
              </div>
            )}
            {rv?.kind === "offer" && (
              <div className="info-refund" data-testid="xref-offer">
                <p className="info-refund-title">{t("watch.xref_title")}</p>
                <p className="muted">{rv.body}</p>
                <Button variant="tonal" small onClick={() => setXrefAsk("ask")}>{t("watch.xref_action")}</Button>
              </div>
            )}
            {rv?.kind === "used" && <p className="muted info-refund" data-testid="xref-used">{t("watch.xref_used", { date: new Date(rv.at).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" }) })}</p>}
            {description ? (
              <>
                <pre className="info-text">{description}</pre>
                <Button variant="tonal" small icon={<PIcon name="copy" size={18} />} onClick={copyInfo}>{t("watch.copy")}</Button>
              </>
            ) : !look && <p className="muted">{t("watch.info_empty")}</p>}
          </div>
        </Sheet>
      )}
      {xrefAsk && rv?.kind === "offer" && <Dialog title={t("watch.xref_confirm_title", { n: rv.credits })} confirmLabel={t("watch.xref_confirm")} cancelLabel={t("watch.xref_keep")} busy={xrefAsk === "busy"} onConfirm={() => void takeRefund()} onCancel={() => { if (xrefAsk !== "busy") setXrefAsk(null); }}>{rv.confirmBody}</Dialog>}
      {stopping && <Dialog title={t("making.cancel_title")} confirmLabel={t("making.cancel_stop")} cancelLabel={t("making.cancel_keep")} danger busy={stopping === "busy"} onConfirm={() => void stop()} onCancel={() => { if (stopping !== "busy") setStopping(null); }}>{t("making.cancel_body")}</Dialog>}
      {sharing && <ShareSheet videoId={id} title={shown} fileUrl={url} linkAvailable={canLink} owner={info.editable !== false} saving={saving} onSave={save} onClose={() => setSharing(false)} />}
      {reporting && <ReportSheet videoId={id} onClose={() => { setReporting(false); setTimeout(() => moreRef.current?.focus(), 0); }} />}
      {toast.node}
    </section>
  );
}
