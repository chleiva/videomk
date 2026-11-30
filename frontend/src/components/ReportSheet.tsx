// "Report this video" (R269 web, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; store review rule 1.2 and Google Play AI-generated content). One question (what is the problem, nothing chosen
// beforehand), an optional line of detail (1000 characters, with a counter), Send, and a thank-you. A failure keeps what was typed and offers Try again. Logic: lib/report.ts and lib/feedback.ts.
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon, Sheet } from "./ui";
import { Button } from "./ui/Button";
import { REPORT_REASONS, REPORT_TEXT_MAX, reportTextLength, sendReport } from "../lib/feedback";
import { canSend, editText, finishSend, initialReport, pickReason, reportErrorKey, startSend } from "../lib/report";
import { useLocale } from "../lib/useLocale";

export default function ReportSheet({ videoId, onClose }: { videoId: string; onClose: () => void }) {
  const { t } = useLocale();
  const [s, setS] = useState(initialReport);
  const box = useRef<HTMLDivElement>(null);
  const sending = s.stage.k === "sending", sent = s.stage.k === "sent";
  const n = reportTextLength(s.text);

  // the Sheet re-subscribes (and moves focus) whenever its onClose changes: keep one identity
  const live = useRef(() => {}); live.current = () => { if (!sending) onClose(); };
  const close = useCallback(() => live.current(), []);

  useEffect(() => { if (sent) box.current?.querySelector<HTMLElement>("[data-thanks]")?.focus(); }, [sent]);

  async function send(e?: React.FormEvent) {
    e?.preventDefault();
    if (!canSend(s)) { box.current?.querySelector<HTMLElement>('input[name="report-reason"]')?.focus(); return; }   // no reason yet: the sentence under the button says so; focus goes to the choices
    setS(startSend(s));
    const r = await sendReport({ videoId, reason: s.reason, text: s.text });
    setS((cur) => finishSend(cur, r));
  }

  return (
    <Sheet title={t("watch.report")} onClose={close} labelledBy="report-title">
      <div ref={box}>
        {sent ? (
          <div className="rep-thanks" role="status" tabIndex={-1} data-thanks="">
            <span className="rep-thanks-mark"><Icon name="check" size={28} /></span>
            <h3>{t("watch.report_thanks_title")}</h3>
            <p>{t("watch.report_thanks_body")}</p>
            <Button variant="primary" onClick={close}>{t("gen.close")}</Button>
          </div>
        ) : (
          <form className="rep" onSubmit={send} noValidate data-testid="report-form">
            <p className="rep-intro">{t("watch.report_intro")}</p>
            <fieldset disabled={sending}>
              <legend>{t("watch.report_why")}</legend>
              {REPORT_REASONS.map((r) => (
                <label key={r} className="rep-opt">
                  <input type="radio" name="report-reason" value={r} checked={s.reason === r} onChange={() => setS((cur) => pickReason(cur, r))} />
                  <span>{t(`watch.report_reason_${r}`)}</span>
                </label>
              ))}
            </fieldset>
            <div>
              <label htmlFor="report-text" className="sr-only-vmk">{t("watch.report_field_label")}</label>
              <textarea id="report-text" className="field" rows={4} maxLength={REPORT_TEXT_MAX} value={s.text} placeholder={t("watch.report_field_hint")} autoComplete="off" disabled={sending}
                aria-describedby="report-count" onChange={(e) => setS((cur) => editText(cur, e.target.value))} />
              <p id="report-count" className="caption rep-count" style={{ textAlign: "right", marginTop: "var(--space-1)" }} aria-live={n >= REPORT_TEXT_MAX ? "polite" : "off"}>{t("feedback.counter", { n, max: REPORT_TEXT_MAX })}</p>
            </div>
            {s.stage.k === "failed" && <div className="notice notice-bad" role="alert"><p>{t(reportErrorKey(s.stage.failure))}</p></div>}
            <Button type="submit" variant="primary" busy={sending} aria-disabled={!canSend(s) && !sending ? true : undefined} aria-describedby={s.reason ? undefined : "report-hint"}>
              {sending ? t("watch.report_sending") : t("watch.report_send")}
            </Button>
            {!s.reason && <p id="report-hint" className="rep-hint">{t("watch.report_pick_hint")}</p>}
          </form>
        )}
      </div>
    </Sheet>
  );
}
