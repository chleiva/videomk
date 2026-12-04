// R485 (docs/BACKGROUND_PICKER_R485.md): the Background pill beside Look and Characters, and its ONE surface (a popover under the card on wide screens, a bottom sheet on a
// phone): Automatic, the server's backdrops as small pictures in the video's frame shape, and "My own picture" (from this device or from My media). A preview shows how it
// sits behind the chosen character before the video is made. The rules live in lib/backdrop.ts; everything drawn comes from capabilities.
// Keyboard: arrow keys move between the tiles, Space or Enter chooses, Escape closes and gives the focus back to the pill.
import "../../styles/backdrop.css";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AIcon as Icon } from "./icons";
import MediaPicker from "./MediaPicker";
import { AUTO_BACKDROP, CUSTOM, addOwnPicture, labelOf, normalizeBackdrop, ownFromLibrary, previewLayout, saveBackdrop, shownFor, thumbnailFor } from "../../lib/backdrop";
import type { BackdropCaps, BackdropChoice, OwnDeps, OwnResult } from "../../lib/backdrop";
import { directDeps } from "../../lib/uploadDeps";
import { useLocale } from "../../lib/useLocale";

type T = (key: string, params?: Record<string, string | number>) => string;
export interface Presenter { name: string; thumbnail?: string }
export interface BackdropPanelProps {
  caps: BackdropCaps; choice: BackdropChoice; aspect: string; look: string; presenters: Presenter[]; t: T;
  busy?: boolean; problem?: string | null; soft?: boolean;
  onChoose: (id: string) => void; onDevice: () => void; onLibrary: () => void; onRemove: () => void; onDone: () => void;
}

function rove(e: React.KeyboardEvent<HTMLElement>) {
  const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
  if (!step && e.key !== "Home" && e.key !== "End") return;
  const els = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("[data-rove]"));
  if (!els.length) return;
  e.preventDefault();
  const i = els.indexOf(document.activeElement as HTMLElement);
  (e.key === "Home" ? els[0] : e.key === "End" ? els[els.length - 1] : els[(i + step + els.length) % els.length])?.focus();
}
const pct = (n: number) => `${Math.round(n * 100) / 100}%`;

/** How the chosen background looks behind the character, in the video's frame shape. A picture of the creator's own is drawn whole over a blurred copy of itself. */
export function BackdropPreview({ caps, choice, aspect, presenters, t, textOnly }: Pick<BackdropPanelProps, "caps" | "choice" | "aspect" | "presenters" | "t"> & { textOnly?: boolean }) {
  const own = choice.id === CUSTOM ? choice.own : undefined;
  const opt = caps.options.find((o) => o.id === choice.id);
  const src = own?.url ?? (opt ? thumbnailFor(opt, aspect) : undefined);
  const lay = previewLayout(aspect, caps, own);
  const who = presenters[0];
  const name = labelOf(choice, caps, { auto: t("create.bg_auto"), custom: t("create.bg_own") });
  return (
    <figure className="bg-preview" data-testid="bg-preview" data-aspect={aspect}>
      <div className="bg-stage" style={{ aspectRatio: String(Math.round(lay.ratio * 10000) / 10000) }} role="img" aria-label={textOnly ? t("create.bg_preview_alt_text", { name }) : t("create.bg_preview_alt", { name, who: who?.name ?? t("create.bg_preview_who") })}>
        {src && <img className={own ? "bg-fill bg-fill-blur" : "bg-fill"} src={src} alt="" decoding="async" />}
        {own && lay.picture && <img className="bg-whole" data-testid="bg-whole" src={own.url} alt="" decoding="async" style={{ left: pct(lay.picture.left), top: pct(lay.picture.top), width: pct(lay.picture.width), height: pct(lay.picture.height) }} />}
        {!src && <span className="bg-auto" aria-hidden="true"><Icon name="sparkle" size={28} /></span>}
        {/* a look without characters (Real): the picture sits softly behind the text scenes, so the preview shows text on it, never a character that will not be there */}
        {textOnly && src && <span className="bg-veil" data-testid="bg-veil" aria-hidden="true"><span className="bg-text-line" /><span className="bg-text-line" /><span className="bg-text-line" /></span>}
        {!textOnly && lay.board && <span className="bg-board" aria-hidden="true" style={{ left: pct(lay.board.left), top: pct(lay.board.top), width: pct(lay.board.width), height: pct(lay.board.height) }} />}
        {!textOnly && lay.figure && (
          <span className="bg-figure" aria-hidden="true" style={{ left: pct(lay.figure.left), bottom: pct(lay.figure.bottom), height: pct(lay.figure.height) }}>
            {/* the face on a plain body, so the character stands with the feet on the floor row (a face alone floated in the air) */}
            {who?.thumbnail ? <><img src={who.thumbnail} alt="" decoding="async" /><span className="bg-body" /></> : <span className="bg-figure-ph" />}
          </span>
        )}
      </div>
      <figcaption className="look-line">{t("create.bg_preview")}</figcaption>
    </figure>
  );
}

/** The surface itself (no trigger): used by the pill below and drawn on its own in the tests. Selection is shown ONE way: the ring. */
export function BackdropPanel({ caps, choice, aspect, look, presenters, t, busy, problem, soft, onChoose, onDevice, onLibrary, onRemove, onDone }: BackdropPanelProps) {
  const [focus, setFocus] = useState(choice.id);
  const ids = ["auto", ...caps.options.map((o) => o.id), ...(caps.custom ? [CUSTOM] : [])];
  const tab = ids.includes(focus) ? focus : choice.id;
  const shown = shownFor(look);
  const line = shown === "stage" && caps.pickedNote && choice.id !== "auto" && choice.id !== CUSTOM ? caps.pickedNote   // R538: a set's own lines ("Your presenter stands in this room in every scene.")
    : shown === "stage" && caps.pickedNote !== undefined && choice.id === "auto" && caps.auto.note ? caps.auto.note
    : shown === "none" ? t("create.bg_none_whiteboard") : shown === "stage" ? t("create.bg_stage") : shown === "text" ? t("create.bg_text") : caps.note ?? t("create.bg_either");
  const own = choice.id === CUSTOM ? choice.own : undefined;
  const tile = (id: string, label: string, pic: React.ReactNode, note?: string) => {
    const on = choice.id === id;
    return (
      <button key={id} type="button" role="radio" data-rove data-bg={id} aria-checked={on} tabIndex={tab === id ? 0 : -1} className={`bg-tile ${on ? "is-on" : ""}`}
        aria-describedby={note ? `bg-note-${id}` : undefined} onFocus={() => setFocus(id)} onClick={() => onChoose(id)}>
        <span className="bg-pic" data-aspect={aspect}>{pic}</span>
        <span className="bg-name">{label}</span>
        {note && <span className="sr-only" id={`bg-note-${id}`}>{note}</span>}
      </button>
    );
  };
  return (
    <div className="look-panel bg-panel">
      <div className="opts-head"><h2 className="h2" id="bg-title">{caps.title ?? t("create.bg_pill")}</h2><button type="button" className="icon-btn look-close" aria-label={t("gen.close")} onClick={onDone}><Icon name="close" size={20} /></button></div>
      <div className="bg-tiles" role="radiogroup" aria-labelledby="bg-title" aria-describedby="bg-line" onKeyDown={rove}>
        {tile("auto", caps.auto.label ?? t("create.bg_auto"), <span className="look-ph" aria-hidden="true"><Icon name="sparkle" size={22} /></span>, caps.auto.note)}
        {caps.options.map((o) => tile(o.id, o.label, thumbnailFor(o, aspect) ? <img src={thumbnailFor(o, aspect)} alt="" decoding="async" /> : <span className="look-ph" aria-hidden="true" />))}
        {caps.custom && tile(CUSTOM, caps.custom.label ?? t("create.bg_own"), own ? <img src={own.url} alt="" decoding="async" /> : <span className="look-ph" aria-hidden="true"><Icon name="addphoto" size={22} /></span>, caps.custom.note)}
      </div>
      <p className="look-line" id="bg-line">{line}</p>

      {caps.custom && (choice.id === CUSTOM || busy || problem) && (
        <div className="bg-own" role="group" aria-label={caps.custom.label ?? t("create.bg_own")} data-testid="bg-own">
          <div className="bg-own-actions">
            <button type="button" className="btn btn-tonal btn-sm" data-testid="bg-device" disabled={busy} onClick={onDevice}><Icon name="upload" size={16} />{t("create.bg_own_device")}</button>
            <button type="button" className="btn btn-tonal btn-sm" data-testid="bg-library" disabled={busy} onClick={onLibrary}><Icon name="library" size={16} />{t("create.bg_own_library")}</button>
            {own && <button type="button" className="btn btn-sm bg-link" data-testid="bg-remove" onClick={onRemove}><Icon name="trash" size={16} />{t("create.bg_own_remove")}</button>}
          </div>
          <p className="look-line" role="status" aria-live="polite" data-testid="bg-status">
            {busy ? t("create.bg_uploading") : problem ? problem : own ? [t("create.bg_whole"), soft ? t("create.bg_soft") : "", t("create.bg_counts")].filter(Boolean).join(" ") : caps.custom.note ?? t("create.bg_whole")}
          </p>
        </div>
      )}

      {shown !== "none" && choice.id !== "auto" && <BackdropPreview caps={caps} choice={choice} aspect={aspect} presenters={presenters} t={t} textOnly={shown === "text"} />}
    </div>
  );
}

/** What to bring into view when the surface opens or the choice changes: the preview when one is drawn (it is the part that just changed, and the lowest), else the surface. */
export function revealTarget<P extends { querySelector(sel: string): unknown }>(panel: P | null | undefined): P | null {
  return panel ? (panel.querySelector(".bg-preview") as P | null) ?? panel : null;
}

const realDeps = (): OwnDeps => ({
  queue: directDeps(),
  objectUrl: (f) => URL.createObjectURL(f),
  async measure(file) {
    try { const b = await createImageBitmap(file, { imageOrientation: "from-image" }); const size = { w: b.width, h: b.height }; b.close?.(); return size; } catch { return null; }
  },
});

export interface BackdropPickerProps { caps: BackdropCaps; choice: BackdropChoice; aspect: string; look: string; presenters: Presenter[]; onChange: (c: BackdropChoice) => void; deps?: () => OwnDeps }

/** The Background pill and the surface it opens. The pill says the choice; a small picture stands for a backdrop or the creator's own picture. */
export default function BackdropPicker({ caps, choice: raw, aspect, look, presenters, onChange, deps = realDeps }: BackdropPickerProps) {
  const { t } = useLocale();
  const choice = normalizeBackdrop(raw, caps);
  const [open, setOpen] = useState(false);
  const [wantOwn, setWantOwn] = useState(false);   // "My own picture" is chosen but no picture yet: the surface shows where to get one; nothing is sent until there is one
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [soft, setSoft] = useState(false);
  const [lib, setLib] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const id = useId();
  const close = useCallback(() => { setOpen(false); btn.current?.focus(); }, []);
  useEffect(() => {
    if (!open || lib) return;
    const down = (e: MouseEvent | TouchEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("mousedown", down); document.addEventListener("touchstart", down); document.addEventListener("keydown", key, true);
    panel.current?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]')?.focus();
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("touchstart", down); document.removeEventListener("keydown", key, true); };
  }, [open, lib, close]);
  // The surface opens under the card and, once a background is chosen, grows by the preview: on a laptop that is below the window's edge, and in a phone's sheet below its fold.
  // Bring what changed into view (the preview when there is one, else the surface), like the Look surface does.
  const shownId = wantOwn && choice.id !== CUSTOM ? CUSTOM : choice.id;
  useEffect(() => {
    if (!open) return;
    const still = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    revealTarget(panel.current)?.scrollIntoView?.({ block: "nearest", behavior: still ? "auto" : "smooth" });
  }, [open, shownId, aspect, look]);
  const set = (c: BackdropChoice) => { saveBackdrop(c); onChange(c); };
  const settle = (r: OwnResult) => {
    setBusy(false);
    if (r.ok) { setProblem(null); setSoft(r.soft); setWantOwn(false); set({ id: CUSTOM, own: r.own }); return; }
    setProblem(r.reason === "too_small" ? t("create.bg_too_small", { n: caps.custom?.minShortSide ?? 360 }) : r.reason === "unsupported" ? t("create.bg_unsupported") : t("create.bg_failed"));
  };
  const choose = (bid: string) => {
    setProblem(null);
    if (bid === CUSTOM) { if (!choice.own) setWantOwn(true); return; }
    setWantOwn(false);
    set(bid === "auto" ? AUTO_BACKDROP : { id: bid });
  };
  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setBusy(true); setProblem(null);
    settle(await addOwnPicture(f, caps, deps()).catch((): OwnResult => ({ ok: false, reason: "failed" })));
  };
  const remove = () => { setWantOwn(false); setProblem(null); setSoft(false); set(AUTO_BACKDROP); };   // back to Automatic
  const shownChoice: BackdropChoice = wantOwn && choice.id !== CUSTOM ? { id: CUSTOM } : choice;
  const label = labelOf(choice, caps, { auto: t("create.bg_auto"), custom: t("create.bg_own") });
  const opt = caps.options.find((o) => o.id === choice.id);
  const thumb = choice.own?.url ?? (opt ? thumbnailFor(opt, aspect) : undefined);
  return (
    <div className="look-root bg-root" ref={root}>
      <button ref={btn} type="button" className="pill bg-pill" aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? id : undefined} aria-label={t("create.bg_a11y", { name: label })} onClick={() => setOpen((v) => !v)}>
        {thumb ? <img className="bg-pill-pic" src={thumb} alt="" width={22} height={22} decoding="async" /> : <Icon name="image" size={16} className="pill-glyph" />}
        <span className="bg-pill-v">{choice.id === "auto" ? caps.title ?? t("create.bg_pill") : label}</span>
        <Icon name="chevdown" size={16} />
      </button>
      <input ref={file} type="file" accept="image/*" hidden aria-hidden="true" tabIndex={-1} data-testid="bg-file" onChange={onFile} />
      {open && <div className="vm-pop-scrim" aria-hidden="true" onClick={close} />}
      {open && (
        <div id={id} ref={panel} role="dialog" aria-label={caps.title ?? t("create.bg_pill")} className="vm-pop look-pop bg-pop">
          <BackdropPanel caps={caps} choice={shownChoice} aspect={aspect} look={look} presenters={presenters} t={t} busy={busy} problem={problem} soft={soft}
            onChoose={choose} onDevice={() => file.current?.click()} onLibrary={() => setLib(true)} onRemove={remove} onDone={close} />
        </div>
      )}
      {lib && <MediaPicker max={1} onClose={() => setLib(false)} onUse={(picked) => { setLib(false); const p = picked[0]; if (p) settle(ownFromLibrary(p, caps)); }} />}
    </div>
  );
}
