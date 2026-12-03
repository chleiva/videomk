// Settings > Brand (docs/BRAND_KIT.md section 10): one quiet row that opens in place (no sheet on a sheet, no dialog): colour, font, logo, the closing card and its line.
// Nothing is sent until Save; the server checks every field again. The row is absent where the server has no brand kit. Logic in lib/brandKit.ts (tested).
import { useEffect, useId, useRef, useState } from "react";
import { PIcon } from "../PlayerIcons";
import { Button } from "../ui/Button";
import { useToast } from "../ui";
import { base64Of, logoProblem } from "../../lib/settings";
import { DEFAULT_COLOUR, brandProblem, cleanLine, loadBrand, normaliseColour, previewFontFamily, removeBrand, removeBrandLogo, saveBrand, uploadBrandLogo } from "../../lib/brandKit";
import type { BrandSettings as Settings, BrandView } from "../../lib/brandKit";

type T = (key: string, params?: Record<string, string | number>) => string;
const THEME_ORDER = ["midnight", "paper", "sunrise"];

export interface BrandSettingsProps { t: T; initial?: BrandView | null; initialOpen?: boolean }

/** The editor's body: a pure view of the draft (rendered on the server in tests and stills). */
export function BrandEditor({ t, view, draft, hex, busy, confirming, onDraft, onHex, onPickLogo, onDropLogo, onSave, onAskRemove, onRemove, onCancelRemove, fileRef }: {
  t: T; view: BrandView; draft: Settings; hex: string; busy: boolean; confirming: boolean;
  onDraft: (patch: Partial<Settings>) => void; onHex: (v: string) => void; onPickLogo: (f: File | undefined) => void; onDropLogo: () => void;
  onSave: () => void; onAskRemove: () => void; onRemove: () => void; onCancelRemove: () => void; fileRef?: React.RefObject<HTMLInputElement | null>;
}) {
  const id = useId();
  const colour = normaliseColour(draft.colour);
  const problem = brandProblem(draft, view);
  const saved = view.exists && colour === view.settings.colour;
  const font = view.fonts.find((f) => f.id === draft.font);
  const left = view.line_max - Array.from(draft.line).length;
  const tiles = saved && view.preview ? THEME_ORDER.filter((k) => view.preview![k]).map((k) => ({ k, ...view.preview![k] })) : [];
  return (
    <div className="bk" id="brand-editor" data-testid="brand-editor">
      <div className="bk-row">
        <label className="label" htmlFor={`${id}-hex`}>{t("settings.brand.colour")}</label>
        <div className="bk-colour">
          <input type="color" className="bk-swatch-input" aria-label={t("settings.brand.colour_pick")} value={colour ?? DEFAULT_COLOUR} onChange={(e) => { onDraft({ colour: e.target.value }); onHex(e.target.value); }} disabled={busy} />
          <input id={`${id}-hex`} className="field bk-hex" inputMode="text" autoCapitalize="off" autoCorrect="off" spellCheck={false} maxLength={7} placeholder={t("settings.brand.colour_placeholder")} value={hex}
            aria-invalid={!colour || undefined} aria-describedby={!colour ? `${id}-hex-err` : undefined}
            onChange={(e) => { onHex(e.target.value); const n = normaliseColour(e.target.value); onDraft({ colour: n ?? e.target.value }); }} disabled={busy} />
        </div>
        {!colour && <p className="hint bk-err" id={`${id}-hex-err`} role="alert">{t("settings.brand.err_colour")}</p>}
      </div>

      <div className="bk-row">
        <p className="label" id={`${id}-font`}>{t("settings.brand.font")}</p>
        <div className="chips" role="radiogroup" aria-labelledby={`${id}-font`}>
          {view.fonts.map((f) => <button key={f.id} type="button" role="radio" aria-checked={draft.font === f.id} className="chip" style={{ fontFamily: previewFontFamily(f.kind) }} onClick={() => onDraft({ font: f.id })} disabled={busy}>{f.label}</button>)}
        </div>
        <p className="hint">{t("settings.brand.font_hint")}</p>
      </div>

      <div className="bk-row">
        <p className="label">{t("settings.brand.logo")}</p>
        <div className="bk-logo">
          {view.has_logo && view.logo_url && <span className="bk-logo-thumb"><img src={view.logo_url} alt={t("settings.brand.logo_alt")} /></span>}
          <input ref={fileRef} type="file" className="sr-only-vmk" accept={view.logo.types.join(",")} tabIndex={-1} aria-hidden="true" onChange={(e) => { onPickLogo(e.target.files?.[0]); e.target.value = ""; }} />
          <Button variant="tonal" small icon={<PIcon name="image" size={18} />} onClick={() => fileRef?.current?.click()} disabled={busy}>{view.has_logo ? t("settings.wm.replace_logo") : t("settings.wm.choose_logo")}</Button>
          {view.has_logo && <Button variant="line" small onClick={onDropLogo} disabled={busy}>{t("settings.wm.remove_logo")}</Button>}
        </div>
        <p className="hint">{t("settings.brand.logo_hint")}</p>
      </div>

      <div className="bk-row">
        <div className="bk-switch-row">
          <span id={`${id}-card`}>{t("settings.brand.card")}</span>
          <button type="button" role="switch" aria-checked={draft.closing_card} aria-labelledby={`${id}-card`} className="switch" onClick={() => onDraft({ closing_card: !draft.closing_card })} disabled={busy}><span /></button>
        </div>
        <p className="hint">{t("settings.brand.card_hint")}</p>
        {draft.closing_card && (
          <div className="bk-line">
            <label className="label" htmlFor={`${id}-line`}>{t("settings.brand.line")}</label>
            <input id={`${id}-line`} className="field" value={draft.line} placeholder={t("settings.brand.line_placeholder")} aria-describedby={`${id}-line-count`}
              onChange={(e) => onDraft({ line: cleanLine(e.target.value, view.line_max) })} disabled={busy} />
            <p className="hint bk-count" id={`${id}-line-count`}>{t("settings.brand.line_left", { n: Math.max(0, left) })}</p>
          </div>
        )}
      </div>

      {view.corner_logo_available && (
        <div className="bk-row">
          <div className="bk-switch-row">
            <span id={`${id}-corner`}>{t("settings.brand.corner")}</span>
            <button type="button" role="switch" aria-checked={draft.corner_logo} aria-labelledby={`${id}-corner`} className="switch" onClick={() => onDraft({ corner_logo: !draft.corner_logo })} disabled={busy || !view.has_logo}><span /></button>
          </div>
          <p className="hint">{t(view.has_logo ? "settings.brand.corner_hint" : "settings.brand.corner_needs_logo")}</p>
        </div>
      )}

      {tiles.length > 0 && (
        <div className="bk-row" data-testid="brand-preview">
          <p className="label">{t("settings.brand.preview")}</p>
          <div className="bk-tiles" role="img" aria-label={t("settings.brand.preview_alt")}>
            {tiles.map((p) => (
              <span key={p.k} className="bk-tile" style={{ background: p.background }}>
                <span className="bk-tile-title" style={{ color: p.title, fontFamily: previewFontFamily(font?.kind ?? "sans") }}>Aa</span>
                <span className="bk-tile-rule" style={{ background: p.accent }} />
              </span>
            ))}
          </div>
          {tiles.some((p) => p.adjusted) && <p className="hint" data-testid="brand-adjusted">{t("settings.brand.adjusted")}</p>}
        </div>
      )}

      <div className="bk-actions">
        <Button variant="tonal" onClick={onSave} busy={busy} disabled={problem !== null}>{t(view.exists ? "settings.brand.save" : "settings.brand.create")}</Button>
        {view.exists && !confirming && <Button variant="line" onClick={onAskRemove} disabled={busy}>{t("settings.brand.remove")}</Button>}
        {view.exists && confirming && (
          <span className="bk-confirm" role="group" aria-label={t("settings.brand.remove_confirm")}>
            <span className="hint">{t("settings.brand.remove_confirm")}</span>
            <Button variant="danger" small onClick={onRemove} disabled={busy}>{t("settings.brand.remove_yes")}</Button>
            <Button variant="line" small onClick={onCancelRemove} disabled={busy}>{t("settings.brand.remove_no")}</Button>
          </span>
        )}
      </div>
    </div>
  );
}

export default function BrandSettings({ t, initial, initialOpen = false }: BrandSettingsProps) {
  const toast = useToast();
  const [view, setView] = useState<BrandView | null>(initial ?? null);
  const [draft, setDraft] = useState<Settings | null>(initial ? initial.settings : null);
  const [hex, setHex] = useState(initial ? initial.settings.colour : "");
  const [open, setOpen] = useState(initialOpen);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const file = useRef<HTMLInputElement>(null);

  const take = (v: BrandView | null, keepDraft = false) => {
    if (!v) return;
    setView(v);
    if (!keepDraft) { setDraft(v.settings); setHex(v.settings.colour); }
  };
  useEffect(() => { if (initial === undefined) void loadBrand().then((v) => take(v)); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  if (!view || !draft) return null;   // the server has no brand kit (or it is still loading): no row, no gap
  const fail = (message: string) => toast.show(message || t("settings.wm.save_failed"));

  async function save() {
    if (!view || !draft || busy) return;
    setBusy(true);
    const r = await saveBrand({ ...draft, colour: normaliseColour(draft.colour) ?? draft.colour });
    if (r.ok) { take(r.view); toast.show(t("settings.brand.saved")); } else fail(r.message);
    setBusy(false);
  }
  async function remove() {
    if (busy) return;
    setBusy(true);
    const r = await removeBrand();
    if (r.ok) { take(r.view); setConfirming(false); setOpen(false); toast.show(t("settings.brand.removed")); } else fail(r.message);
    setBusy(false);
  }
  async function pickLogo(f: File | undefined) {
    if (!view || !f) return;
    const p = logoProblem(f, view.logo.max_bytes, view.logo.types);
    if (p) { toast.show(t(p === "big" ? "settings.wm.err_big" : p === "type" ? "settings.wm.err_type" : "settings.wm.err_empty")); return; }
    setBusy(true);
    const data = await new Promise<string | null>((resolve) => { const r = new FileReader(); r.onload = () => resolve(base64Of(String(r.result))); r.onerror = () => resolve(null); r.readAsDataURL(f); });
    if (!data) { toast.show(t("settings.wm.err_type")); setBusy(false); return; }
    const r = await uploadBrandLogo(data);
    if (r.ok) take(r.view, true); else fail(r.message);   // the draft the person is editing is kept: only the logo changed
    setBusy(false);
  }
  async function dropLogo() {
    if (busy) return;
    setBusy(true);
    const r = await removeBrandLogo();
    if (r.ok) { take(r.view, true); setDraft((d) => (d ? { ...d, corner_logo: false } : d)); } else fail(r.message);
    setBusy(false);
  }

  const fontLabel = view.fonts.find((f) => f.id === view.settings.font)?.label ?? "";
  return (
    <div className="sgroup" aria-busy={busy || undefined} data-testid="brand-group">
      <button type="button" className="srow" aria-expanded={open} aria-controls="brand-editor" onClick={() => { setOpen((v) => !v); setConfirming(false); }}>
        <span className="row-icon" aria-hidden="true"><PIcon name="edit" size={20} /></span>
        <span className="row-label">{t("settings.brand.title")}</span>
        <span className="row-end bk-summary">
          {view.exists ? <><span className="bk-dot" style={{ background: view.settings.colour }} aria-hidden="true" /><span>{fontLabel}</span></> : <span>{t("settings.brand.set_up")}</span>}
          <span className={`bk-chev${open ? " is-open" : ""}`} aria-hidden="true"><PIcon name="chevron" size={18} /></span>
        </span>
      </button>
      {!open && <p className="srow-note">{t(view.exists ? "settings.brand.note_on" : "settings.brand.note_empty")}</p>}
      {open && <BrandEditor t={t} view={view} draft={draft} hex={hex} busy={busy} confirming={confirming} fileRef={file}
        onDraft={(patch) => setDraft((d) => (d ? { ...d, ...patch } : d))} onHex={setHex} onPickLogo={(f) => void pickLogo(f)} onDropLogo={() => void dropLogo()}
        onSave={() => void save()} onAskRemove={() => setConfirming(true)} onRemove={() => void remove()} onCancelRemove={() => setConfirming(false)} />}
      {toast.node}
    </div>
  );
}
