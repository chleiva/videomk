// Templates on Create (R398, built exactly as the approved prototype docs/templates_prototype/index.html): the quiet "Start from a template" link, the gallery sheet (2 x 3 grid) with the
// template detail (preview slot, what you need, what it sets, Use this template / Cancel), the "Started from" strip with its "Change this" rows and Remove, the dashed slot tiles, the one
// suggestion line and the one notes line. Pure drawing: the Composer owns the state (lib/templates.ts holds every rule). Nothing here renders unless the Composer says templates are offered.
import "../../styles/templates.css";
import { useEffect, useRef, useState } from "react";
import { Sheet } from "../ui";
import { AIcon as Icon } from "./icons";
import { settingRows, soundLine } from "../../lib/templates";
import type { TplItem, TplSlot } from "../../lib/templates";

type T = (key: string, params?: Record<string, string | number>) => string;
const EXP_KEY = "cx2.look.experimental";   // the same word and small tag as every other Experimental label (look tiles, cut-out, polish)

/** The small "Experimental" tag of a template (same pattern as the look tiles: `vs-exp`). */
export function ExpTag({ t, id }: { t: T; id: string }) { return <small className="vs-exp" data-testid={`tpl-exp-${id}`}>{t(EXP_KEY)}</small>; }

/** A placeholder drawing per template id (the real still replaces it when the server has one). Decorative: the name is next to it. */
export function TemplateArt({ item }: { item: TplItem }) {
  const real = item.preview.image && !item.preview.placeholder ? item.preview.image : null;
  if (real) return <img className="tpl-img" src={real} alt="" loading="lazy" />;
  switch (item.id) {
    case "lightboard": return <span className="tpl-art tpl-a-lb" aria-hidden="true"><i className="tpl-lb-head" /><i className="tpl-lb-body" /><b className="tpl-lb-neon" /><b className="tpl-lb-neon tpl-lb-neon2" /></span>;
    case "family_trip": return <span className="tpl-art tpl-a-fam" aria-hidden="true">{[1, 2, 3, 4, 5, 6].map((n) => <i key={n} className={`tpl-fam-${n}`} />)}</span>;
    case "slides": return <span className="tpl-art tpl-a-sl" aria-hidden="true"><span><em /><u /><u /><u className="tpl-short" /></span></span>;
    case "explainer": return <span className="tpl-art tpl-a-ex" aria-hidden="true"><svg viewBox="0 0 160 90" width="80%"><path d="M20 62 C 36 22,58 22,72 50 S 106 70,124 34" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" /><circle cx="132" cy="58" r="10" fill="none" stroke="currentColor" strokeWidth="3" /><path d="M24 76h46" stroke="currentColor" strokeWidth="3" strokeLinecap="round" /></svg></span>;
    case "quick_tips": return <span className="tpl-art tpl-a-tip" aria-hidden="true">{[1, 2, 3].map((n) => <span key={n}>{n}<i /><i className="tpl-short" /></span>)}</span>;
    case "promo": return <span className="tpl-art tpl-a-pro" aria-hidden="true"><span><i /><b /></span></span>;
    default: return <span className="tpl-art tpl-a-gen" aria-hidden="true"><Icon name="sparkle" size={28} /></span>;
  }
}

/** The quiet link on the empty Create. */
export function StartFromLink({ t, onOpen }: { t: T; onOpen: () => void }) {
  return <button type="button" className="tpl-start" data-testid="tpl-start" onClick={onOpen}><Icon name="sparkle" size={18} />{t("tpl.start")}</button>;
}

/** The preview slot of the detail: the 6 s loop when there is one (paused by default under reduced motion, with a pause control), else the still, else the placeholder. */
export function PreviewSlot({ item, t }: { item: TplItem; t: T }) {
  const { loop, image, placeholder } = item.preview;
  const video = useRef<HTMLVideoElement>(null);
  const [calm, setCalm] = useState(false);
  const [playing, setPlaying] = useState(true);
  useEffect(() => {
    const m = typeof matchMedia !== "undefined" ? matchMedia("(prefers-reduced-motion: reduce)") : null;
    if (m?.matches) { setCalm(true); setPlaying(false); }
  }, []);
  const useLoop = !!loop && !placeholder;
  const toggle = () => { const v = video.current; if (!v) return; if (v.paused) { void v.play().catch(() => {}); setPlaying(true); } else { v.pause(); setPlaying(false); } };
  return (
    <div className="tpl-pv" data-testid="tpl-preview" role="group" aria-label={t("tpl.preview_a11y", { name: item.name })}>
      {useLoop ? <video ref={video} className="tpl-img" src={loop!} poster={image ?? undefined} muted loop playsInline autoPlay={!calm} aria-hidden="true" /> : <TemplateArt item={item} />}
      <span className="tpl-badge">{placeholder ? t("tpl.preview_soon") : t("tpl.preview_badge")}</span>
      {useLoop && <button type="button" className="tpl-pause" onClick={toggle}>{playing ? t("tpl.preview_pause") : t("tpl.preview_play")}</button>}
    </div>
  );
}

/** The template detail: preview, promise, what you need, what it sets, an example, Use this template and Cancel. */
export function TemplateDetail({ item, t, aspectName, onUse, onBack, onCancel }: { item: TplItem; t: T; aspectName: (id: string) => string; onUse: () => void; onBack: () => void; onCancel: () => void }) {
  const rows = settingRows(item, t, aspectName);
  return (
    <div className="tpl-detail" data-testid="tpl-detail">
      <button type="button" className="tpl-back" onClick={onBack}><Icon name="left" size={18} />{t("tpl.back")}</button>
      <PreviewSlot item={item} t={t} />
      <p className="tpl-promise">{item.promise}{item.experimental && <> <ExpTag t={t} id={item.id} /></>}</p>
      <h3 className="tpl-h">{t("tpl.you_need")}</h3>
      <ul className="tpl-list" role="list" data-testid="tpl-needs">
        {item.slots.filter((s) => s.kind !== "number").map((s) => <li key={s.id} className="tpl-row"><span><span className="tpl-dot" aria-hidden="true">•</span>{s.label}{!s.required && t("tpl.optional")}</span></li>)}
      </ul>
      {rows.length > 0 && <>
        <h3 className="tpl-h">{t("tpl.it_sets")}</h3>
        <ul className="tpl-list" role="list" data-testid="tpl-sets">{rows.map((r) => <li key={r.field} className="tpl-row"><span>{r.label}</span><span className="tpl-val">{r.value}</span></li>)}</ul>
      </>}
      <p className="tpl-note">{t("tpl.change_note")}</p>
      {item.scaffold && <><h3 className="tpl-h">{t("tpl.example")}</h3><p className="tpl-note tpl-example" data-testid="tpl-example">“{item.scaffold}”</p></>}
      <div className="tpl-actions">
        <button type="button" className="btn btn-primary btn-block" data-testid="tpl-use" onClick={onUse}>{t("tpl.use")}</button>
        <button type="button" className="btn btn-line btn-block" data-testid="tpl-cancel" onClick={onCancel}>{t("tpl.cancel")}</button>
      </div>
    </div>
  );
}

/** The gallery sheet: a 2 x 3 grid of cards (real buttons whose name is the template and its promise), then the detail of the one tapped. */
export function TemplateGallery({ items, t, aspectName, onUse, onClose, startId }: { items: readonly TplItem[]; t: T; aspectName: (id: string) => string; onUse: (item: TplItem) => void; onClose: () => void; startId?: string | null }) {
  const [openId, setOpenId] = useState<string | null>(startId ?? null);
  const item = items.find((i) => i.id === openId) ?? null;
  return (
    <Sheet title={item ? item.name : t("tpl.gallery_title")} onClose={onClose} labelledBy="tpl-title" className="tpl-sheet">
      <div className="tpl-body">
        {item ? <TemplateDetail item={item} t={t} aspectName={aspectName} onUse={() => onUse(item)} onBack={() => setOpenId(null)} onCancel={onClose} /> : (
          <>
            <p className="tpl-note tpl-intro">{t("tpl.gallery_intro")}</p>
            <ul className="tpl-grid" role="list" aria-label={t("tpl.list_a11y")} data-testid="tpl-grid">
              {items.map((i) => (
                <li key={i.id}>
                  <button type="button" className="tpl-card" data-testid={`tpl-card-${i.id}`} onClick={() => setOpenId(i.id)}>
                    <span className="tpl-thumb"><TemplateArt item={i} /></span>
                    <b>{i.name}{i.experimental && <> <ExpTag t={t} id={i.id} /></>}</b>
                    <span className="tpl-sub">{i.promise}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Sheet>
  );
}

/** "Started from Talking head on black [Experimental]  Remove template", then the "Change this" rows (at most three; each opens the settings sheet at its section). */
export function TemplateStrip({ item, t, fieldLabel, onChange, onRemove }: { item: TplItem; t: T; fieldLabel: (field: string) => string; onChange: (field: string) => void; onRemove: () => void }) {
  return (
    <div className="tpl-strip" data-testid="tpl-strip">
      <p className="tpl-started">
        <Icon name="sparkle" size={18} />
        <span>{t("tpl.started_from", { name: item.name })}</span>
        {item.experimental && <ExpTag t={t} id={item.id} />}
        <button type="button" className="tpl-remove" data-testid="tpl-remove" onClick={onRemove}>{t("tpl.remove")}</button>
      </p>
      <p className="tpl-sound" data-testid="tpl-sound">{soundLine(item, t)}</p>
      {item.changeable.length > 0 && (
        <div className="tpl-change" role="group" aria-label={t("tpl.change_this")} data-testid="tpl-change">
          <span className="tpl-change-h">{t("tpl.change_this")}</span>
          {item.changeable.map((f) => <button key={f} type="button" className="tpl-chg" data-testid={`tpl-chg-${f}`} aria-label={t("tpl.change_row_a11y", { field: fieldLabel(f) })} onClick={() => onChange(f)}>{fieldLabel(f)}</button>)}
        </div>
      )}
    </div>
  );
}

/** The dashed tiles for the required things not attached yet ("A video of you talking"): a tap opens the one attach control. */
export function SlotTiles({ slots, t, onAdd }: { slots: readonly TplSlot[]; t: T; onAdd: () => void }) {
  if (!slots.length) return null;
  return (
    <div className="tpl-slots" data-testid="tpl-slots">
      {slots.map((s) => <button key={s.id} type="button" className="tpl-slot" data-testid={`tpl-slot-${s.id}`} aria-label={t("tpl.slot_add", { label: s.label })} onClick={onAdd}><Icon name="addphoto" size={20} /><span>{s.label}</span></button>)}
    </div>
  );
}

/** The one suggestion line above Create: "Looks like a presentation. Use Slides to video?  Use  No thanks". Polite status, never takes focus, applies nothing until Use is tapped. */
export function SuggestionLine({ line, t, onUse, onNo }: { line: string; t: T; onUse: () => void; onNo: () => void }) {
  return (
    <div className="tpl-suggest" role="status" data-testid="tpl-suggest">
      <span>{line}</span>
      <button type="button" className="tpl-sug-use" data-testid="tpl-sug-use" onClick={onUse}>{t("tpl.sug_use")}</button>
      <button type="button" className="tpl-sug-no" data-testid="tpl-sug-no" onClick={onNo}>{t("tpl.sug_no")}</button>
    </div>
  );
}

/** One quiet line (a server note such as template_hard_kept, or what is missing). */
export function TemplateNote({ text, tone = "note", id }: { text: string; tone?: "note" | "block"; id?: string }) {
  return <p className={`tpl-line ${tone === "block" ? "tpl-block" : ""}`} data-testid={tone === "block" ? "tpl-block" : "tpl-notes"} id={id}>{text}</p>;
}
