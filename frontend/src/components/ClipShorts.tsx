// "Make shorts" on the watch page of a finished recording-led video (docs/CLIP_SHORTS.md, W3.3). One quiet chip in the "Make another" group, shown only when the server says the
// video can give shorts (POST videos/quote {shorts_of, peek}: no model call). The chip opens a sheet: the server finds the moments (one selection call the first time), the creator
// ticks the ones to make (each a 9:16 short: the recording itself, whole, with its own words as captions), sees the price, and confirms in the credit card used everywhere else.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Sheet, Spinner } from "./ui";
import { AIcon } from "./app/icons";
import { CreditConfirm, CreditShort } from "./app/CreditConfirm";
import "../styles/credit-confirm.css";
import { clock, defaultTicked, orderedTicked, totalCredits } from "../lib/clipShorts";
import type { ShortClip, ShortsOffer } from "../lib/clipShorts";
import { getShorts, peekShorts, startShorts } from "../lib/clipShortsApi";
import { newRequestId } from "../lib/api";

type T = (key: string, vars?: Record<string, string | number>) => string;
type Ready = Extract<ShortsOffer, { status: "ready" }>;
type Phase = "finding" | "pick" | "none" | "error" | "confirm" | "busy" | "short" | "started" | "failed";

/** The chip (null when the video cannot give shorts) and the sheet it opens. */
export function useClipShorts({ videoId, ready, videoUrl, t }: { videoId: string; ready: boolean; videoUrl: string | null; t: T }): { chip: ReactNode; sheet: ReactNode } {
  const [offer, setOffer] = useState<ShortsOffer | null>(null);
  const [open, setOpen] = useState(false);
  const asked = useRef(false);
  useEffect(() => {
    if (!ready || !videoId || asked.current) return;
    asked.current = true;
    let alive = true;
    void peekShorts(videoId).then((o) => { if (alive) setOffer(o); });
    return () => { alive = false; };
  }, [ready, videoId]);
  const chip = offer && (offer.status === "available" || offer.status === "ready")
    ? <button type="button" className="chip" data-testid="make-shorts" aria-haspopup="dialog" onClick={() => setOpen(true)}><AIcon name="scissors" size={15} />{t("watch.shorts_chip")}</button>
    : null;
  const sheet = open && offer ? <ShortsSheet videoId={videoId} videoUrl={videoUrl} first={offer.status === "ready" ? offer : null} t={t} onClose={() => setOpen(false)} onOffer={setOffer} /> : null;
  return { chip, sheet };
}

export function ShortsSheet({ videoId, videoUrl, first, t, onClose, onOffer }: { videoId: string; videoUrl: string | null; first: Ready | null; t: T; onClose: () => void; onOffer: (o: ShortsOffer) => void }) {
  const [offer, setOffer] = useState<Ready | null>(first);
  const [phase, setPhase] = useState<Phase>(first ? "pick" : "finding");
  const [ticked, setTicked] = useState<string[]>(() => (first ? defaultTicked(first.clips) : []));
  const [captions, setCaptions] = useState(true);
  const [titleCard, setTitleCard] = useState(false);
  const [credits, setCredits] = useState(0);
  const [msg, setMsg] = useState("");
  const [started, setStarted] = useState(0);
  const [round, setRound] = useState(0);
  const rid = useRef(newRequestId());

  const find = useCallback(async () => {
    setPhase("finding");
    const o = await getShorts(videoId);
    if (o.status === "ready") { setOffer(o); setTicked(defaultTicked(o.clips)); onOffer(o); setPhase("pick"); return; }
    setPhase(o.status === "none" ? "none" : "error");
  }, [videoId, onOffer]);
  useEffect(() => { if (!first) void find(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const total = offer ? totalCredits(offer, ticked) : 0;
  const go = useCallback(async () => {
    if (!offer) return;
    setPhase("busy");
    const ids = orderedTicked(offer.clips, ticked);
    const out = await startShorts(videoId, ids, { captions, titleCard }, credits, rid.current);
    if (out.ok) { setStarted(out.videos.length); setMsg(out.stopped && out.videos.length < ids.length ? t("watch.shorts_partial", { n: out.videos.length }) : ""); setPhase("started"); return; }
    if (out.kind === "price") { setCredits(out.credits); setMsg(t("watch.reuse_price_changed", { n: out.credits })); setRound((r) => r + 1); setPhase("confirm"); return; }
    if (out.kind === "credits") { setPhase("short"); return; }
    setMsg(out.kind === "gone" || out.kind === "off" ? t("watch.shorts_gone") : t("watch.reuse_error"));
    setPhase("failed");
  }, [offer, ticked, videoId, captions, titleCard, credits, t]);

  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {   // the card or the closing state replaces the button at the end of the list: bring it into view (a phone shows only part of the list)
    if (phase === "confirm" || phase === "short" || phase === "started" || phase === "failed") body.current?.querySelector("[data-testid=credit-confirm], [data-testid=credit-short], .shorts-state")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [phase]);
  const toggle = (id: string) => setTicked((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));
  const n = ticked.length;
  const balanceShort = !!offer && !offer.unlimited && offer.balance < total;

  return (
    <Sheet title={t("watch.shorts_title")} onClose={onClose} className="shorts-sheet" labelledBy="shorts-title">
      <div ref={body} className="shorts-body" data-testid="shorts-sheet" data-phase={phase}>
        {phase !== "started" && phase !== "busy" && <p className="shorts-lead">{t("watch.shorts_lead")}</p>}

        {phase === "finding" && (
          <div className="shorts-finding" role="status" data-testid="shorts-finding">
            <p className="shorts-finding-line"><Spinner />{t("watch.shorts_finding")}</p>
            <p className="shorts-finding-sub">{t("watch.shorts_finding_sub")}</p>
            <div className="shorts-skeleton" aria-hidden="true">{[0, 1, 2].map((i) => <span key={i}><i /><b /></span>)}</div>
          </div>
        )}

        {phase === "none" && (
          <div className="shorts-state" data-testid="shorts-none">
            <p className="shorts-state-title">{t("watch.shorts_none_title")}</p>
            <p className="shorts-state-body">{t("watch.shorts_none_body")}</p>
            <div className="cc-actions"><button type="button" className="btn btn-primary btn-sm" data-autofocus onClick={onClose}>{t("watch.shorts_done")}</button></div>
          </div>
        )}

        {phase === "error" && (
          <div className="shorts-state" role="alert" data-testid="shorts-error">
            <p className="shorts-state-body">{t("watch.shorts_error")}</p>
            <div className="cc-actions">
              <button type="button" className="btn btn-line btn-sm" onClick={onClose}>{t("gen.close")}</button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => void find()}>{t("watch.shorts_try_again")}</button>
            </div>
          </div>
        )}

        {offer && (phase === "pick" || phase === "confirm" || phase === "short") && (
          <>
            <fieldset className="shorts-list" disabled={phase !== "pick"} data-testid="shorts-list">
              <legend className="shorts-pick">{t("watch.shorts_pick")}</legend>
              {offer.clips.map((c) => <ClipRow key={c.id} clip={c} on={ticked.includes(c.id)} videoUrl={videoUrl} t={t} onToggle={() => toggle(c.id)} />)}
            </fieldset>
            <div className="shorts-options" role="group" aria-label={t("watch.shorts_title")}>
              <Toggle id="shorts-captions" label={t("watch.shorts_captions")} hint={t("watch.shorts_captions_hint")} on={captions} disabled={phase !== "pick"} onChange={setCaptions} />
              <Toggle id="shorts-titlecard" label={t("watch.shorts_title_card")} hint={t("watch.shorts_title_card_hint")} on={titleCard} disabled={phase !== "pick"} onChange={setTitleCard} />
            </div>
          </>
        )}

        {offer && phase === "pick" && (
          <div className="shorts-foot">
            <button type="button" className="btn btn-primary shorts-make" data-testid="shorts-make" disabled={!n} onClick={() => { setCredits(total); setMsg(""); setPhase(balanceShort ? "short" : "confirm"); }}>
              <span>{t("watch.shorts_make", { n })}</span>{n > 0 && <span className="shorts-price">{t("watch.shorts_clip_credits", { n: total })}</span>}
            </button>
            <p className="shorts-note">{t("watch.shorts_price_note")}</p>
          </div>
        )}
        {offer && phase === "confirm" && (
          <CreditConfirm key={round} credits={credits} title={t("watch.shorts_confirm", { n: credits })} t={t} onStart={() => void go()} onCancel={() => setPhase("pick")}>
            {msg && <p className="reuse-note" role="status">{msg}</p>}
          </CreditConfirm>
        )}
        {offer && phase === "short" && <CreditShort needed={credits || total} balance={offer.balance} t={t} onEdit={() => setPhase("pick")} editLabel={t("watch.reuse_not_now")} body={t("watch.reuse_short_body")} />}
        {phase === "busy" && <p className="reuse-busy" role="status" data-testid="shorts-busy"><Spinner />{t("watch.shorts_starting")}</p>}
        {phase === "started" && (
          <div className="shorts-state is-done" role="status" data-testid="shorts-started">
            <p className="shorts-state-title"><AIcon name="sparkle" size={18} />{t("watch.shorts_started_title", { n: started })}</p>
            <p className="shorts-state-body">{msg || t("watch.shorts_started_body")}</p>
            <div className="cc-actions">
              <button type="button" className="btn btn-line btn-sm" onClick={onClose}>{t("watch.shorts_done")}</button>
              <a className="btn btn-primary btn-sm" href="/generations" data-autofocus>{t("watch.shorts_open_videos")}</a>
            </div>
          </div>
        )}
        {phase === "failed" && (
          <div className="shorts-state" role="alert">
            <p className="shorts-state-body">{msg}</p>
            <div className="cc-actions"><button type="button" className="btn btn-primary btn-sm" onClick={onClose}>{t("gen.close")}</button></div>
          </div>
        )}
      </div>
    </Sheet>
  );
}

function ClipRow({ clip, on, videoUrl, t, onToggle }: { clip: ShortClip; on: boolean; videoUrl: string | null; t: T; onToggle: () => void }) {
  const src = useMemo(() => (videoUrl && clip.previewT !== null ? `${videoUrl.split("#")[0]}#t=${clip.previewT.toFixed(1)}` : null), [videoUrl, clip.previewT]);
  return (
    <label className={`shorts-clip${on ? " is-on" : ""}`} data-id={clip.id}>
      <input type="checkbox" className="shorts-check-input" checked={on} onChange={onToggle} />
      <span className="shorts-thumb" aria-hidden={!src}>
        {src ? <><video className="shorts-thumb-bg" src={src} muted playsInline preload="metadata" aria-hidden="true" tabIndex={-1} /><video src={src} muted playsInline preload="metadata" aria-label={t("watch.shorts_preview", { title: clip.title })} /></> : <AIcon name="scissors" size={20} />}
        <span className="shorts-len">{clock(clip.seconds)}</span>
      </span>
      <span className="shorts-text">
        <span className="shorts-clip-title">{clip.title}</span>
        {clip.why && <span className="shorts-why">{clip.why}</span>}
        <span className="shorts-meta">{t("watch.shorts_clip_meta", { length: clock(clip.seconds), at: clock(clip.startS) })}<span aria-hidden="true"> · </span>{t("watch.shorts_clip_credits", { n: clip.credits })}</span>
      </span>
      <span className="shorts-check" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16"><path d="M5 12.5l4.2 4.2L19 7" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg></span>
    </label>
  );
}

function Toggle({ id, label, hint, on, disabled, onChange }: { id: string; label: string; hint: string; on: boolean; disabled: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="shorts-toggle">
      <span className="shorts-toggle-text"><span id={id}>{label}</span><span className="shorts-toggle-hint">{hint}</span></span>
      <button type="button" role="switch" aria-checked={on} aria-labelledby={id} className="switch" disabled={disabled} onClick={() => onChange(!on)}><span /></button>
    </div>
  );
}
