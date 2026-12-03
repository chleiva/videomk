// R406: "A word or name is wrong" on a finished video (docs/FIX_A_WORD_R406.md). One short sheet: two fields, a note about capitals, the optional "Remember this spelling" switch (off), then a preview of how many
// places change (and what it costs) before the person confirms. The server changes the text everywhere and re-renders only what changed; the earlier version stays (Undo).
import { useEffect, useState } from "react";
import { Sheet, Spinner } from "../ui";
import { FixError, canPreview, confirmFix, placesLine, previewFix, undoFix, validateTerm } from "../../lib/fixWord";
import type { FixPreview } from "../../lib/fixWord";
import { clearSpellings, getSpellings, removeSpelling } from "../../lib/library";
import { useLocale } from "../../lib/useLocale";

type Step = "edit" | "preview" | "done" | "undone";

const ERR: Record<string, string> = {
  fix_word_not_found: "fix.err_not_found", fix_word_too_long: "fix.err_too_long", fix_word_blocked: "fix.err_blocked", fix_word_same: "fix.err_same", fix_word_bad_text: "fix.err_chars",
  fix_word_too_long_text: "fix.err_long", insufficient_credits: "fix.err_credits", edit_quote_required: "fix.err_stale", price_changed: "fix.err_stale",
};

export function errorKey(e: unknown): string {
  if (e instanceof FixError) {
    if (ERR[e.code]) return ERR[e.code];
    if (e.status === 409) return "fix.err_busy";
    if (e.status === 402) return "fix.err_credits";
  }
  return "fix.err_generic";
}

export default function FixWordSheet({ videoId, onClose, onStarted }: { videoId: string; onClose: () => void; onStarted?: () => void }) {
  const { t } = useLocale();
  const [wrong, setWrong] = useState("");
  const [right, setRight] = useState("");
  const [remember, setRemember] = useState(false);   // off unless the person turns it on
  const [step, setStep] = useState<Step>("edit");
  const [prev, setPrev] = useState<FixPreview | null>(null);
  const [rev, setRev] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [mine, setMine] = useState<{ wrong: string; right: string }[]>([]);   // the spellings the person asked us to remember: listed here, deletable
  useEffect(() => { let alive = true; void getSpellings().then((l) => alive && setMine(l)); return () => { alive = false; }; }, []);
  const drop = async (wrong: string) => { if (await removeSpelling(wrong)) setMine((l) => l.filter((x) => x.wrong !== wrong)); };
  const dropAll = async () => { if (await clearSpellings()) setMine([]); };

  const fieldErr = (v: string) => (v.trim() ? validateTerm(v) : null);
  const same = wrong.trim() !== "" && right.trim() !== "" && wrong.trim() === right.trim() ? "fix.err_same" : null;
  const ok = canPreview(wrong, right) && !same;

  async function look() {
    if (!ok || busy) return;
    setBusy(true); setErr(null);
    try { const p = await previewFix(videoId, wrong, right); setPrev(p); setRev(p.rev); setStep("preview"); } catch (e) { setErr(errorKey(e)); } finally { setBusy(false); }
  }
  async function go() {
    if (!prev || busy) return;
    setBusy(true); setErr(null);
    try { const r = await confirmFix(videoId, prev, remember); setRev(r.rev); setSaved(r.remembered); setStep("done"); onStarted?.(); } catch (e) { setErr(errorKey(e)); } finally { setBusy(false); }
  }
  async function undo() {
    if (busy) return;
    setBusy(true); setErr(null);
    try { await undoFix(videoId, rev); setStep("undone"); onStarted?.(); } catch (e) { setErr(errorKey(e)); } finally { setBusy(false); }
  }

  return (
    <Sheet title={t("fix.title")} onClose={onClose}>
      <div className="mt-4 space-y-4">
        {step === "edit" && (
          <>
            <p className="muted">{t("fix.intro")}</p>
            <label className="field-label">{t("fix.wrong_label")}
              <input className="field" autoFocus data-autofocus maxLength={40} lang="und" autoCapitalize="off" autoCorrect="off" spellCheck={false} placeholder={t("fix.wrong_ph")} value={wrong} onChange={(e) => setWrong(e.target.value)} aria-invalid={fieldErr(wrong) ? true : undefined} />
            </label>
            {fieldErr(wrong) && <p className="notice notice-warn" role="alert">{t(fieldErr(wrong)!)}</p>}
            <label className="field-label">{t("fix.right_label")}
              <input className="field" maxLength={40} autoCapitalize="off" autoCorrect="off" spellCheck={false} placeholder={t("fix.right_ph")} value={right} onChange={(e) => setRight(e.target.value)} aria-invalid={fieldErr(right) ? true : undefined} />
            </label>
            {fieldErr(right) && <p className="notice notice-warn" role="alert">{t(fieldErr(right)!)}</p>}
            {same && <p className="notice notice-warn" role="alert">{t(same)}</p>}
            <p className="muted">{t("fix.case_note")}</p>
            <label className="opt-row"><span>{t("fix.remember")}<small className="muted block">{t("fix.remember_note")}</small></span>
              <input type="checkbox" role="switch" className="vm-switch" checked={remember} onChange={(e) => setRemember(e.target.checked)} /></label>
            {mine.length > 0 && (
              <div>
                <p className="muted">{t("fix.spellings_title")}</p>
                <ul className="org-groups">{mine.map((m) => <li key={m.wrong}><span>{m.wrong} → {m.right}</span><button type="button" className="btn btn-line btn-sm" aria-label={t("fix.spellings_delete", { wrong: m.wrong })} onClick={() => void drop(m.wrong)}>×</button></li>)}</ul>
                {mine.length > 1 && <button type="button" className="btn btn-line btn-sm" onClick={() => void dropAll()}>{t("fix.spellings_clear")}</button>}
              </div>
            )}
            {err && <p className="notice notice-warn" role="alert">{t(err)}</p>}
            <div className="dialog-actions">
              <button type="button" className="btn btn-line btn-sm" onClick={onClose}>{t("fix.cancel")}</button>
              <button type="button" className="btn btn-primary btn-sm" disabled={!ok || busy} onClick={() => void look()}>{busy ? <Spinner /> : t("fix.preview")}</button>
            </div>
          </>
        )}
        {step === "preview" && prev && (
          <>
            <p><strong>{prev.wrong}</strong> → <strong>{prev.right}</strong></p>
            <p role="status">{placesLine(prev.total, prev.places, t)}</p>
            {prev.audioKept && <p className="muted">{t("fix.sound_kept")}</p>}
            {!prev.audioKept && prev.revoiceLines > 0 && <p className="muted">{t("fix.voice_lines", { n: prev.revoiceLines })}</p>}
            {!prev.audioKept && prev.revoiceLines === 0 && <p className="muted">{t("fix.voice_kept")}</p>}
            {prev.warnings.includes("dub_not_changed") && <p className="muted">{t("fix.dub_note")}</p>}
            <p>{prev.free ? (prev.freeLeft > 0 ? t("fix.free_left", { n: prev.freeLeft }) : t("fix.free_last")) : t("fix.price", { n: prev.credits })}</p>
            {remember && <p className="muted">{t("fix.remember")}</p>}
            {err && <p className="notice notice-warn" role="alert">{t(err)}</p>}
            <div className="dialog-actions">
              <button type="button" className="btn btn-line btn-sm" disabled={busy} onClick={() => { setStep("edit"); setErr(null); }}>{t("fix.back")}</button>
              <button type="button" className="btn btn-primary btn-sm" disabled={busy} data-autofocus onClick={() => void go()}>{busy ? <Spinner /> : prev.free ? t("fix.confirm") : t("fix.confirm_paid", { n: prev.credits })}</button>
            </div>
          </>
        )}
        {(step === "done" || step === "undone") && (
          <>
            <p role="status">{step === "done" ? t("fix.started") : t("fix.undone")}</p>
            {step === "done" && saved && <p className="muted">{t("fix.saved")}</p>}
            {err && <p className="notice notice-warn" role="alert">{t(err)}</p>}
            <div className="dialog-actions">
              {step === "done" && <button type="button" className="btn btn-line btn-sm" disabled={busy} onClick={() => void undo()}>{busy ? <Spinner /> : t("fix.undo")}</button>}
              <button type="button" className="btn btn-primary btn-sm" data-autofocus onClick={onClose}>{t("create.done")}</button>
            </div>
          </>
        )}
      </div>
    </Sheet>
  );
}
